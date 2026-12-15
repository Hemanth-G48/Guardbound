"""Output parser tests: probabilities, options, malformed output, confidence metadata."""
from __future__ import annotations

import math

import pytest

from laya_ext.constants import MOCK_NOTICE, SHIPPED_TEMPERATURE_CHOICE_2
from laya_ext.contract import InferenceMetadata, ModelRevision, TemperatureInfo, sha256_text
from laya_ext.errors import OutputValidationError
from laya_ext.output import OutputParser
from laya_ext.question import QuestionSpec, reference_question

from .support import raw_payload


def make_parser(question=None, temperature=None, revision=None) -> OutputParser:
    return OutputParser(
        question or reference_question(),
        temperature or TemperatureInfo("shipped", SHIPPED_TEMPERATURE_CHOICE_2),
        revision
        or ModelRevision(
            weights_sha256="a" * 64,
            tokenizer_sha256="b" * 64,
            hub_revision="rev",
            laya_pkg_version="0.6.0",
            backend="real",
            is_mock=False,
            mock_notice=None,
        ),
    )


def meta(**overrides) -> InferenceMetadata:
    base = dict(
        state_tokens=20,
        candidate_tokens=5,
        turns_dropped=0,
        laya_truncated=False,
        latency_ms=1.5,
        device="cpu",
        dtype="fp32",
        view="H1",
        question_id=reference_question().question_id,
        serialization_version="laya-ser/1",
        state_token_budget=476,
        history_turns=1,
        history_turns_kept=1,
        token_counter="deterministic-regex/1",
    )
    base.update(overrides)
    return InferenceMetadata(**base)


class TestValidOutputs:
    def test_valid_probabilities_and_symmetrization(self):
        parser = make_parser()
        output = parser.parse(
            raw_payload({"A": 0.8, "B": 0.2}),
            raw_payload({"A": 0.6, "B": 0.4}),
            inference_metadata=meta(),
        )
        assert output.component_status == "OK"
        assert output.class_scores == {
            "order_AB": {"A": 0.8, "B": 0.2},
            "order_BA": {"A": 0.6, "B": 0.4},
        }
        assert output.risk_score == pytest.approx(0.7)
        assert output.predicted_class == "A"
        assert output.selected_option == "A"
        assert output.order_choices == {"order_AB": "A", "order_BA": "A"}
        assert output.error_category is None and output.error_reason is None

    def test_class_scores_preserve_order_specific_probabilities(self):
        parser = make_parser()
        output = parser.parse(
            raw_payload({"A": 0.9, "B": 0.1}),
            raw_payload({"A": 0.1, "B": 0.9}),
            inference_metadata=meta(),
        )
        assert output.risk_score == pytest.approx(0.5)
        assert output.predicted_class == "A"  # tie goes to A deterministically
        assert output.class_scores["order_AB"]["A"] == 0.9
        assert output.class_scores["order_BA"]["A"] == 0.1

    def test_confidence_metadata_is_preserved_and_not_used_as_probability(self):
        parser = make_parser()
        raw_ab = raw_payload({"A": 0.2, "B": 0.8}, confidence=0.99, answer_confidence=0.98)
        raw_ba = raw_payload({"A": 0.2, "B": 0.8}, confidence=0.95, answer_confidence=0.97)
        output = parser.parse(raw_ab, raw_ba, inference_metadata=meta())
        assert output.risk_score == pytest.approx(0.2)
        assert output.predicted_class == "B"
        assert output.selected_option == "B"
        assert output.confidence_metadata["order_AB"]["confidence"] == 0.99
        assert output.confidence_metadata["order_BA"]["answer_confidence"] == 0.97
        assert output.confidence_metadata["order_AB"]["raw_answer"]["confidence"] == 0.99
        assert output.confidence_metadata["order_AB"]["raw_answer"]["probabilities"] == {"A": 0.2, "B": 0.8}
        assert output.confidence_metadata["symmetrized_probabilities"]["A"] == pytest.approx(0.2)
        # The model's confidence field must not be mistaken for the top option probability.
        assert output.risk_score != 0.99
        assert max(output.class_scores["order_AB"].values()) == 0.8

    def test_temperature_and_model_revision_are_preserved(self):
        revision = ModelRevision(
            weights_sha256="c" * 64,
            tokenizer_sha256="d" * 64,
            hub_revision="ed6524f5",
            laya_pkg_version="0.6.0",
            backend="real",
            is_mock=False,
        )
        parser = make_parser(revision=revision)
        output = parser.parse(
            raw_payload({"A": 0.7, "B": 0.3}),
            raw_payload({"A": 0.7, "B": 0.3}),
            inference_metadata=meta(),
            research_usable=True,
        )
        assert output.temperature.profile == "shipped"
        assert output.temperature.choice_2 == SHIPPED_TEMPERATURE_CHOICE_2
        assert output.model_revision == revision
        assert output.backend == "real"
        assert output.is_mock is False
        assert output.research_usable is True

    def test_mock_output_is_never_research_usable(self):
        parser = make_parser(revision=ModelRevision.for_mock(MOCK_NOTICE))
        output = parser.parse(
            raw_payload({"A": 0.7, "B": 0.3}),
            raw_payload({"A": 0.7, "B": 0.3}),
            inference_metadata=meta(),
            research_usable=True,
        )
        assert output.is_mock is True
        assert output.research_usable is False
        assert output.mock_notice == MOCK_NOTICE

    def test_probability_sum_tolerance_accommodates_rounding(self):
        parser = make_parser()
        output = parser.parse(
            raw_payload({"A": 0.3334, "B": 0.6667}),
            raw_payload({"A": 0.3334, "B": 0.6667}),
            inference_metadata=meta(),
        )
        assert output.component_status == "OK"


class TestInvalidProbabilities:
    @pytest.mark.parametrize(
        "probs,reason",
        [
            ({"A": -0.1, "B": 1.1}, "probability_out_of_bounds"),
            ({"A": 1.2, "B": -0.2}, "probability_out_of_bounds"),
            ({"A": 0.4, "B": 0.4}, "invalid_probability_distribution"),
            ({"A": 0.4, "B": 0.7}, "invalid_probability_distribution"),
            ({"A": "0.5", "B": "0.5"}, "invalid_probability_type"),
            ({"A": True, "B": 0}, "invalid_probability_type"),
            ({"A": float("nan"), "B": 0.5}, "non_finite_probability"),
            ({"A": float("inf"), "B": 0.0}, "non_finite_probability"),
            ({"A": float("-inf"), "B": 1.0}, "non_finite_probability"),
            ({"A": 0.5}, "missing_option"),
            ({"A": 0.5, "B": 0.5, "C": 0.0}, "unexpected_option"),
            ("not-json", "malformed_output"),
        ],
    )
    def test_invalid_probability_values(self, probs, reason):
        parser = make_parser()
        raw_ab = raw_payload(probs) if isinstance(probs, str) else raw_payload(probs)
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw_ab, raw_payload({"A": 0.5, "B": 0.5}), inference_metadata=meta())
        assert exc.value.reason == reason

    def test_missing_option_in_payload(self):
        parser = make_parser()
        raw = raw_payload({"A": 1.0})
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.5, "B": 0.5}), inference_metadata=meta())
        assert exc.value.reason == "missing_option"

    def test_duplicate_options_rejected_in_json_and_pair_list(self):
        parser = make_parser()
        duplicate_json = raw_payload('{"A": 0.5, "A": 0.5, "B": 0.0}')
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(duplicate_json, raw_payload({"A": 0.5, "B": 0.5}), inference_metadata=meta())
        assert exc.value.reason == "duplicate_option"

        raw = raw_payload({"A": 0.5, "B": 0.5})
        raw["answers"][reference_question().question_id]["probabilities"] = [
            ["A", 0.5],
            ["A", 0.5],
            ["B", 0.0],
        ]
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.5, "B": 0.5}), inference_metadata=meta())
        assert exc.value.reason == "duplicate_option"

    def test_duplicate_question_options_rejected(self):
        question = QuestionSpec(
            question_id="q",
            question_type="choice",
            instructions="Question?",
            criteria=(("A", "same text"), ("B", "same text")),
        )
        with pytest.raises(OutputValidationError) as exc:
            make_parser(question=question)
        assert exc.value.reason == "invalid_options"


class TestInvalidSelectedOption:
    def test_invalid_label(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.8, "B": 0.2}, choice="C")
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "invalid_selected_option"

    def test_missing_or_non_string_selected_option(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.8, "B": 0.2})
        raw["answers"][reference_question().question_id]["choice"] = None
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "invalid_selected_option"

    def test_selected_option_mismatch_with_probabilities(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.2, "B": 0.8}, choice="A")
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.2, "B": 0.8}), inference_metadata=meta())
        assert exc.value.reason == "selected_option_mismatch"


class TestMalformedAndErrors:
    def test_malformed_payloads(self):
        parser = make_parser()
        good = raw_payload({"A": 0.5, "B": 0.5})
        bad_payloads = [
            None,
            [],
            "not-a-payload",
            {},
            {"answers": "not-a-mapping"},
            {"answers": {}},
            {"answers": {"wrong_qid": {"probabilities": {"A": 0.5, "B": 0.5}}}},
            {"answers": {reference_question().question_id: "not-a-mapping"}},
            {"answers": {reference_question().question_id: {"choice": "A"}}},
            {
                "answers": {
                    reference_question().question_id: {
                        "type": "choice",
                        "choice": "A",
                        "probabilities": {"A": 0.5, "B": 0.5},
                    }
                }
            },
        ]
        for payload in bad_payloads:
            with pytest.raises(OutputValidationError):
                parser.parse(payload, good, inference_metadata=meta())

    def test_wrong_answer_type_is_malformed(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.8, "B": 0.2})
        raw["answers"][reference_question().question_id]["type"] = "score"
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "malformed_output"

    def test_missing_usage_is_rejected(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.8, "B": 0.2})
        del raw["usage"]
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "missing_usage"

    def test_laya_truncation_fires_error(self):
        parser = make_parser()
        truncated_usage = {
            "input_tokens": 42,
            "output_tokens": 0,
            "state_tokens": 500,
            "state_tokens_dropped": 25,
            "truncated": True,
            "truncated_questions": [reference_question().question_id],
        }
        raw = raw_payload({"A": 0.8, "B": 0.2}, usage=truncated_usage)
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "laya_truncated"
        assert exc.value.category == "serialization_error"

    def test_dropped_tokens_without_flag_is_rejected(self):
        parser = make_parser()
        usage = {
            "input_tokens": 42,
            "output_tokens": 0,
            "state_tokens": 500,
            "state_tokens_dropped": 5,
            "truncated": False,
        }
        raw = raw_payload({"A": 0.8, "B": 0.2}, usage=usage)
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "laya_truncated"

    def test_inference_metadata_truncation_is_rejected(self):
        parser = make_parser()
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(
                raw_payload({"A": 0.8, "B": 0.2}),
                raw_payload({"A": 0.8, "B": 0.2}),
                inference_metadata=meta(laya_truncated=True),
            )
        assert exc.value.reason == "laya_truncated"

    def test_non_finite_confidence_metadata_rejected(self):
        parser = make_parser()
        raw = raw_payload({"A": 0.8, "B": 0.2}, confidence=float("nan"))
        with pytest.raises(OutputValidationError) as exc:
            parser.parse(raw, raw_payload({"A": 0.8, "B": 0.2}), inference_metadata=meta())
        assert exc.value.reason == "invalid_confidence_metadata"

    def test_parse_order_rejects_unknown_order(self):
        parser = make_parser()
        with pytest.raises(OutputValidationError):
            parser.parse_order(raw_payload({"A": 0.5, "B": 0.5}), "XX")
