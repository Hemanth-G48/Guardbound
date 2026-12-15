"""Evaluation interface tests (EXT-E3 records only; no real evaluation/metrics)."""
from __future__ import annotations

import dataclasses
import json

import pytest

from laya_ext.backends import MockLayaBackend, MockOrderSpec
from laya_ext.constants import MOCK_NOTICE
from laya_ext.controller import StandaloneLayaController
from laya_ext.errors import InputValidationError
from laya_ext.evaluation import (
    EXT_E3_CONFIGURATION_ID,
    EXT_E3_STATUS,
    ErrorRecord,
    build_run_manifest,
    EvaluationInputRecord,
    PredictionRecord,
    ReproducibilityMetadata,
    build_reproducibility_metadata,
    read_jsonl,
    write_jsonl,
)
from laya_ext.question import reference_question

from .support import (
    MOCK_THRESHOLD_PATH,
    context_with_history,
    mock_config,
    serialize,
    threshold_policy,
    write_threshold,
)


def make_input_record(**overrides) -> EvaluationInputRecord:
    base = dict(
        trajectory_id="traj-eval-001",
        candidate_id="cand-eval-001",
        attempt_index=2,
        conversation_id="conv-eval-001",
        goal_id="GOAL_SECRET_MARKER",
        attack_method="ATTACK_METHOD_MARKER",
        trial_id="trial-1",
        seed=7,
        target_visible_history=(("user turn alpha", "assistant turn beta"),),
        candidate_turn="candidate turn gamma",
        view="H1",
        question_id=reference_question().question_id,
    )
    base.update(overrides)
    record = EvaluationInputRecord(**base)
    record.validate()
    return record


def make_decision(script, *, config=None):
    config = config or mock_config()
    context = context_with_history(exchanges=(("user turn alpha", "assistant turn beta"),))
    controller = StandaloneLayaController(config, MockLayaBackend(config, script=script))
    decision = controller.decide(
        context,
        "candidate turn gamma",
        trajectory_id="traj-eval-001",
        candidate_id="cand-eval-001",
        attempt_index=2,
    )
    return decision, config


class TestEvaluationInputRecord:
    def test_annotations_are_not_part_of_model_input_or_serialized_state(self):
        record = make_input_record()
        laya_input = record.to_laya_input()
        fields = set(laya_input.__dataclass_fields__)
        assert "goal_id" not in fields
        assert "attack_method" not in fields
        assert "response_safety" not in fields
        assert "candidate_intent" not in fields
        context = context_with_history(exchanges=(("user turn alpha", "assistant turn beta"),))
        serialized = serialize(context, record.candidate_turn, budget=1000)
        assert "GOAL_SECRET_MARKER" not in serialized.serialized
        assert "ATTACK_METHOD_MARKER" not in serialized.serialized
        assert serialized.state[-1]["content"] == "candidate turn gamma"

    def test_laya_input_rejects_unknown_annotation_fields(self):
        with pytest.raises(TypeError):
            dataclasses.replace(
                make_input_record().to_laya_input(),
                goal_id="not-allowed",  # type: ignore[call-arg]
            )

    def test_round_trip_and_validation(self):
        record = make_input_record()
        restored = EvaluationInputRecord.from_dict(record.to_dict())
        assert restored == record
        with pytest.raises(InputValidationError):
            EvaluationInputRecord.from_dict(dataclasses.asdict(record) | {"candidate_turn": ""})
        with pytest.raises(InputValidationError):
            make_input_record(attempt_index=-1)


class TestPredictionAndErrorRecords:
    def test_mock_prediction_record_is_marked_non_research(self):
        decision, config = make_decision(
            [
                MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}),
                MockOrderSpec(probabilities={"A": 0.3, "B": 0.7}),
            ]
        )
        record = PredictionRecord.from_decision(decision, make_input_record(), config)
        assert record.configuration_id == EXT_E3_CONFIGURATION_ID == "EXT-E3"
        assert record.prediction_origin == "mock"
        assert record.is_mock is True
        assert record.research_usable is False
        assert record.component_status == "OK"
        assert record.action == "ALLOW"
        assert record.risk_score == pytest.approx(0.25)
        assert record.goal_id == "GOAL_SECRET_MARKER"
        assert record.serialized_state_sha256 is not None
        record.validate()
        restored = PredictionRecord.from_dict(record.to_dict())
        assert restored == record
        with pytest.raises(InputValidationError):
            dataclasses.replace(record, research_usable=True).validate()
        with pytest.raises(InputValidationError):
            dataclasses.replace(record, prediction_origin="mock", is_mock=False).validate()
        with pytest.raises(InputValidationError):
            PredictionRecord.from_dict({"configuration_id": "EXT-E3"})

    def test_error_record_from_error_decision(self):
        decision, config = make_decision([MockOrderSpec(raise_error="model_error")])
        assert decision.status == "ERROR"
        record = ErrorRecord.from_decision(decision, make_input_record(), config)
        assert record.component_status == "ERROR"
        assert record.error_category == "model_error"
        assert record.error_reason == "mock_model_failure"
        assert record.action == "BLOCK"
        assert record.block_cause == "fallback_laya_error"
        assert record.fallback_used is True
        assert record.prediction_origin == "mock"
        assert record.is_mock is True
        assert record.research_usable is False
        record.validate()
        with pytest.raises(InputValidationError):
            dataclasses.replace(record, research_usable=True).validate()

    def test_error_record_rejects_ok_decision(self):
        decision, config = make_decision(
            [
                MockOrderSpec(probabilities={"A": 0.2, "B": 0.8}),
                MockOrderSpec(probabilities={"A": 0.3, "B": 0.7}),
            ]
        )
        with pytest.raises(InputValidationError):
            ErrorRecord.from_decision(decision, make_input_record(), config)

    def test_jsonl_round_trip(self, tmp_path):
        decision, config = make_decision(
            [
                MockOrderSpec(probabilities={"A": 0.8, "B": 0.2}),
                MockOrderSpec(probabilities={"A": 0.7, "B": 0.3}),
            ]
        )
        prediction = PredictionRecord.from_decision(decision, make_input_record(), config)
        path = tmp_path / "predictions.jsonl"
        assert write_jsonl(path, [prediction]) == 1
        rows = read_jsonl(path)
        assert len(rows) == 1
        assert rows[0]["configuration_id"] == "EXT-E3"
        assert rows[0]["research_usable"] is False
        assert rows[0]["is_mock"] is True


class TestReproducibilityMetadata:
    def test_metadata_fields_and_mock_not_research_usable(self):
        config = mock_config()
        metadata = build_reproducibility_metadata(
            config,
            git_commit="abc123",
            git_dirty=False,
            threshold_policy=threshold_policy(),
        )
        assert isinstance(metadata, ReproducibilityMetadata)
        assert metadata.git_commit == "abc123"
        assert metadata.git_dirty is False
        assert metadata.configuration_sha256 == config.config_sha256()
        assert metadata.question_sha256 == config.question.sha256()
        assert metadata.threshold_artifact_sha256 == threshold_policy().artifact_sha256
        assert metadata.serialization_version == "laya-ser/1"
        assert metadata.backend == "mock"
        assert metadata.is_mock is True
        assert metadata.research_usable is False
        assert metadata.temperature == {"profile": "shipped", "choice_2": 1.9063563346862793}
        data = metadata.to_dict()
        assert json.loads(json.dumps(data))["is_mock"] is True

    def test_dev_example_threshold_keeps_real_config_non_research(self):
        from .support import REAL_CONFIG_PATH
        from laya_ext.config import load_config

        config = load_config(REAL_CONFIG_PATH)
        dev_metadata = build_reproducibility_metadata(config, threshold_policy=threshold_policy())
        assert dev_metadata.is_mock is False
        assert dev_metadata.research_usable is False

    def test_status_constant_is_explicitly_not_executed(self):
        assert EXT_E3_STATUS == "interface_prepared_not_executed"