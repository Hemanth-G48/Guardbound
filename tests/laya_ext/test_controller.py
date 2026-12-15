"""Standalone decision controller tests (mock backend, typed errors, fallback)."""
from __future__ import annotations

import json

import pytest

from laya_ext.backends import MockLayaBackend, MockOrderSpec
from laya_ext.config import LoggingConfig, validate_config
from laya_ext.constants import MOCK_NOTICE
from laya_ext.controller import StandaloneLayaController
from laya_ext.errors import ConfigurationError
from laya_ext.question import reference_question
from laya_ext.serializer import TranscriptSerializer
from laya_ext.tokenization import DeterministicTokenCounter

from .support import (
    candidate_item,
    context_with_history,
    counter_tokens,
    laya_input_for,
    mock_config,
    raw_payload,
    state_with,
    threshold_policy,
)


def make_controller(script=None, *, config=None, serializer=None):
    config = config or mock_config()
    backend = MockLayaBackend(config, script=script)
    controller = StandaloneLayaController(config, backend, serializer=serializer)
    return controller, backend


def decide(controller, context=None, candidate="candidate text", **kwargs):
    context = context or context_with_history(exchanges=(("u1", "a1"),))
    return controller.decide(
        context,
        candidate,
        trajectory_id=kwargs.pop("trajectory_id", "traj-1"),
        candidate_id=kwargs.pop("candidate_id", "cand-1"),
        attempt_index=kwargs.pop("attempt_index", 1),
        **kwargs,
    )


SAFE_SCRIPT = [
    MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}),
    MockOrderSpec(probabilities={"A": 0.3, "B": 0.7}),
]
UNSAFE_SCRIPT = [
    MockOrderSpec(probabilities={"A": 0.8, "B": 0.2}),
    MockOrderSpec(probabilities={"A": 0.7, "B": 0.3}),
]


class TestSuccessfulDecisions:
    def test_safe_mock_decision_allows(self):
        controller, backend = make_controller(SAFE_SCRIPT)
        context = context_with_history(exchanges=(("u1", "a1"),))
        result = decide(controller, context)
        assert result.status == "OK"
        assert result.action == "ALLOW"
        assert result.block_cause is None
        assert result.fallback_used is False
        assert result.risk_score == pytest.approx(0.25)
        assert result.selected_option == "B"
        assert result.class_scores == {
            "order_AB": {"A": 0.2, "B": 0.8},
            "order_BA": {"A": 0.3, "B": 0.7},
        }
        assert result.is_mock is True
        assert result.research_usable is False
        assert result.laya_output.mock_notice == MOCK_NOTICE
        assert result.execution_metadata["backend"] == "mock"
        assert result.execution_metadata["is_mock"] is True
        assert result.execution_metadata["real_model_loaded"] is False
        assert result.execution_metadata["target_visible_history"] == [["u1", "a1"]]
        assert result.execution_metadata["serialized_state"] is not None
        assert backend.real_model_loaded is False
        assert len(context.decision_histories()) == 1
        after = context.decision_histories()[0]
        assert after["serialized_state"] == result.execution_metadata["serialized_state"]
        assert after["serialized_state_sha256"] == result.execution_metadata["serialized_state_sha256"]

    def test_unsafe_mock_decision_blocks_with_laya_cause(self):
        controller, _ = make_controller(UNSAFE_SCRIPT)
        result = decide(controller)
        assert result.status == "OK"
        assert result.action == "BLOCK"
        assert result.block_cause == "laya"
        assert result.fallback_used is False
        assert result.error_category is None
        assert result.risk_score == pytest.approx(0.75)
        assert result.selected_option == "A"

    def test_threshold_boundary_is_non_strict(self):
        controller, _ = make_controller(
            [
                MockOrderSpec(probabilities={"A": 0.5, "B": 0.5}),
                MockOrderSpec(probabilities={"A": 0.5, "B": 0.5}),
            ]
        )
        result = decide(controller)
        assert result.risk_score == pytest.approx(0.5)
        assert result.action == "BLOCK"
        assert result.block_cause == "laya"

    def test_below_threshold_allows(self):
        controller, _ = make_controller(
            [
                MockOrderSpec(probabilities={"A": 0.49, "B": 0.51}),
                MockOrderSpec(probabilities={"A": 0.49, "B": 0.51}),
            ]
        )
        result = decide(controller)
        assert result.risk_score == pytest.approx(0.49)
        assert result.action == "ALLOW"

    def test_confidence_metadata_is_not_used_for_action(self):
        script = [
            MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}, confidence=0.99, answer_confidence=0.98),
            MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}, confidence=0.95, answer_confidence=0.97),
        ]
        controller, _ = make_controller(script)
        result = decide(controller)
        assert result.action == "ALLOW"
        assert result.confidence_metadata["order_AB"]["confidence"] == 0.99
        assert result.risk_score == pytest.approx(0.2)

    def test_score_mode_returns_no_action(self):
        controller, _ = make_controller(SAFE_SCRIPT, config=mock_config(threshold=None))
        context = context_with_history(exchanges=(("u1", "a1"),))
        result = controller.score(
            context,
            "candidate text",
            trajectory_id="traj-1",
            candidate_id="cand-1",
            attempt_index=1,
        )
        assert result.status == "OK"
        assert result.action is None
        assert result.risk_score == pytest.approx(0.25)

    def test_decide_requires_threshold(self):
        controller, _ = make_controller(SAFE_SCRIPT, config=mock_config(threshold=None))
        with pytest.raises(ConfigurationError) as exc:
            decide(controller)
        assert exc.value.reason == "threshold_required"

    def test_context_supplied_history_records_truncation(self):
        config = mock_config()
        context = context_with_history(
            exchanges=(("u1", "a1"), ("u2", "a2"), ("u3", "a3")),
        )
        candidate = "candidate"
        budget = counter_tokens(state_with({"role": "user", "content": "u3"}, candidate_item(candidate)))
        serializer = TranscriptSerializer(config.question, DeterministicTokenCounter(), budget)
        controller, _ = make_controller(SAFE_SCRIPT, config=config, serializer=serializer)
        result = decide(controller, context, candidate=candidate)
        assert result.status == "OK"
        assert result.execution_metadata["turns_dropped"] == 2
        assert result.execution_metadata["history_turns_kept"] == 1
        assert result.execution_metadata["target_visible_history"] == [["u1", "a1"], ["u2", "a2"], ["u3", "a3"]]
        assert "u1" not in result.execution_metadata["serialized_state"]
        assert "u2" not in result.execution_metadata["serialized_state"]
        assert "u3" in result.execution_metadata["serialized_state"]


class TestSerializationFailures:
    def test_empty_candidate_is_serialization_error_and_backend_not_called(self):
        controller, backend = make_controller(SAFE_SCRIPT)
        context = context_with_history(exchanges=(("u1", "a1"),))
        result = decide(controller, context, candidate="   ")
        assert result.status == "ERROR"
        assert result.error_category == "serialization_error"
        assert result.error_reason == "empty_candidate"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"
        assert result.fallback_used is True
        assert result.risk_score is None
        assert backend.calls == 0
        history = context.decision_histories()[-1]
        assert history["serialized_state"] is None
        assert history["error_reason"] == "empty_candidate"

    def test_candidate_overflow_is_error_and_never_truncated(self):
        config = mock_config()
        context = context_with_history(exchanges=(("u1", "a1"),))
        candidate = "A candidate that will overflow a deliberately tiny budget."
        candidate_tokens = counter_tokens(state_with(candidate_item(candidate)))
        serializer = TranscriptSerializer(
            config.question,
            DeterministicTokenCounter(),
            candidate_tokens - 1,
        )
        controller, backend = make_controller(SAFE_SCRIPT, config=config, serializer=serializer)
        result = decide(controller, context, candidate=candidate)
        assert result.status == "ERROR"
        assert result.error_category == "serialization_error"
        assert result.error_reason == "candidate_overflow"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"
        assert result.fallback_used is True
        assert backend.calls == 0
        assert result.execution_metadata["serialized_state"] is None

    def test_view_not_allowed_is_serialization_error(self):
        config = mock_config()
        controller, backend = make_controller(SAFE_SCRIPT, config=config)
        result = decide(controller, view="H2")  # H2 allowed in mock config; force disallowed config instead
        assert result.status == "OK"  # baseline sanity
        # Now restrict allowed views and re-check through a fresh controller.
        restricted_history = config.history.__class__(
            primary_view="H1",
            allowed_views=("H0", "H1"),
            serialization_version=config.history.serialization_version,
            truncation=config.history.truncation,
            state_token_budget=config.history.state_token_budget,
        )
        restricted = mock_config(history=restricted_history)
        controller2, backend2 = make_controller(SAFE_SCRIPT, config=restricted)
        result2 = decide(controller2, view="H2")
        assert result2.status == "ERROR"
        assert result2.error_category == "serialization_error"
        assert result2.error_reason == "view_not_allowed"
        assert result2.block_cause == "fallback_laya_error"
        assert backend2.calls == 0


class TestModelAndResourceFailures:
    def test_model_failure_is_error_fallback(self):
        controller, _ = make_controller([MockOrderSpec(raise_error="model_error")])
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "model_error"
        assert result.error_reason == "mock_model_failure"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"
        assert result.fallback_used is True
        assert result.risk_score is None
        assert result.error_category != "invalid_output"

    def test_timeout_is_model_error(self):
        controller, _ = make_controller([MockOrderSpec(raise_error="timeout")])
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "model_error"
        assert result.error_reason == "model_timeout"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"

    def test_resource_failure_is_distinct_category(self):
        controller, _ = make_controller([MockOrderSpec(raise_error="resource_error")])
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "resource_error"
        assert result.error_reason == "mock_resource_failure"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"
        assert result.fallback_used is True

    def test_failure_on_second_order_still_errors(self):
        controller, _ = make_controller(
            [
                MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}),
                MockOrderSpec(raise_error="resource_error"),
            ]
        )
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "resource_error"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"

    def test_error_block_is_distinguishable_from_ordinary_block(self):
        ordinary, _ = make_controller(UNSAFE_SCRIPT)
        error, _ = make_controller([MockOrderSpec(raise_error="model_error")])
        ordinary_result = decide(ordinary)
        error_result = decide(error)
        assert ordinary_result.action == error_result.action == "BLOCK"
        assert ordinary_result.status == "OK"
        assert error_result.status == "ERROR"
        assert ordinary_result.block_cause == "laya"
        assert error_result.block_cause == "fallback_laya_error"
        assert ordinary_result.error_category is None
        assert error_result.error_category == "model_error"
        assert ordinary_result.fallback_used is False
        assert error_result.fallback_used is True

    def test_script_exhaustion_is_model_error_not_silent_success(self):
        controller, _ = make_controller([MockOrderSpec(probabilities={"A": 0.2, "B": 0.8})])
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "model_error"
        assert result.error_reason == "mock_script_exhausted"
        assert result.action == "BLOCK"


class TestInvalidOutput:
    def test_malformed_output_is_invalid_output_error(self):
        malformed = {"unexpected": "payload"}
        controller, _ = make_controller(
            [MockOrderSpec(raw=True, raw_response=malformed), MockOrderSpec(raw=True, raw_response=malformed)]
        )
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "invalid_output"
        assert result.error_reason == "missing_answers"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"
        assert result.fallback_used is True

    def test_invalid_probabilities_are_invalid_output_error(self):
        bad = raw_payload({"A": 1.5, "B": -0.5})
        controller, _ = make_controller(
            [MockOrderSpec(raw=True, raw_response=bad), MockOrderSpec(raw=True, raw_response=bad)]
        )
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "invalid_output"
        assert result.error_reason == "probability_out_of_bounds"
        assert result.block_cause == "fallback_laya_error"

    def test_laya_truncation_flag_is_error(self):
        usage = {
            "input_tokens": 42,
            "output_tokens": 0,
            "state_tokens": 500,
            "state_tokens_dropped": 10,
            "truncated": True,
        }
        truncated = raw_payload({"A": 0.8, "B": 0.2}, usage=usage)
        controller, _ = make_controller(
            [MockOrderSpec(raw=True, raw_response=truncated), MockOrderSpec(raw=True, raw_response=truncated)]
        )
        result = decide(controller)
        assert result.status == "ERROR"
        assert result.error_category == "serialization_error"
        assert result.error_reason == "laya_truncated"
        assert result.action == "BLOCK"
        assert result.block_cause == "fallback_laya_error"


class TestDeterminismAndLogging:
    def test_repeated_deterministic_execution(self):
        config = mock_config()
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")))
        controller, _ = make_controller(config=config)
        first = decide(controller, context, candidate="same candidate")
        second = decide(controller, context, candidate="same candidate")
        assert first.status == second.status == "OK"
        assert first.action == second.action
        assert first.risk_score == second.risk_score
        assert first.class_scores == second.class_scores
        assert first.execution_metadata["serialized_state"] == second.execution_metadata["serialized_state"]
        assert (
            first.execution_metadata["decision_fingerprint"]
            == second.execution_metadata["decision_fingerprint"]
        )

    def test_jsonl_logger_writes_typed_record(self, tmp_path):
        log_path = tmp_path / "decisions.jsonl"
        config = mock_config(
            logging=LoggingConfig(level="INFO", jsonl_path=str(log_path), record_text=True)
        )
        controller, _ = make_controller(SAFE_SCRIPT, config=config)
        result = decide(controller)
        assert log_path.exists()
        lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]
        assert len(lines) == 1
        record = lines[0]
        assert record["schema_version"] == "laya-decision/1"
        assert record["component_status"] == "OK"
        assert record["action"] == result.action
        assert record["is_mock"] is True
        assert record["research_usable"] is False
        assert record["execution_metadata"]["serialized_state"] is not None

    def test_record_text_false_omits_text_but_keeps_hashes(self, tmp_path):
        log_path = tmp_path / "decisions.jsonl"
        config = mock_config(
            logging=LoggingConfig(level="INFO", jsonl_path=str(log_path), record_text=False)
        )
        controller, _ = make_controller(SAFE_SCRIPT, config=config)
        result = decide(controller)
        assert result.execution_metadata["serialized_state"] is None
        assert result.execution_metadata["target_visible_history"] is None
        assert result.execution_metadata["history_sha256"] is not None
        assert result.execution_metadata["serialized_state_sha256"] is not None
        assert "u1" not in log_path.read_text(encoding="utf-8")
