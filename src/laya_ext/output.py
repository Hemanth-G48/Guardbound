"""Typed output parser and validator for Laya decisions.

Validates every model-returned field used for a score:

* both option orders are present and well formed;
* all expected options are present exactly once (duplicates and extras rejected);
* probabilities are finite numbers in ``[0, 1]`` and form a valid distribution;
* the selected option is a valid option and consistent with the probabilities;
* Laya's own internal truncation never fires (``usage.truncated`` false and no
  dropped tokens);
* model ``confidence``/``answer_confidence`` metadata is preserved verbatim but
  never mistaken for the top option probability.

``risk_score`` is always ``r = 1/2 * (p_A(order AB) + p_A(order BA))``.
"""
from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, replace
from typing import Any, Mapping

from .constants import OUTPUT_SCHEMA_VERSION
from .contract import (
    ComponentStatus,
    InferenceMetadata,
    LayaOutput,
    ModelRevision,
    TemperatureInfo,
)
from .errors import OutputValidationError
from .question import QuestionSpec, QuestionValidationError

PROBABILITY_SUM_TOLERANCE = 1e-3


class _DuplicateKey(ValueError):
    def __init__(self, key: str):
        self.key = key
        super().__init__(f"duplicate key {key!r}")


def _no_duplicate_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _DuplicateKey(key)
        out[key] = value
    return out


def _load_json_with_duplicate_check(text: str, *, context: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_pairs_hook)
    except _DuplicateKey as exc:
        reason = "duplicate_option" if exc.key in ("A", "B") else "malformed_output"
        raise OutputValidationError(reason, f"duplicate JSON key {exc.key!r} in {context}") from exc
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise OutputValidationError("malformed_output", f"invalid JSON in {context}: {exc}") from exc


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class ParsedOrder:
    order: str
    probabilities: dict[str, float]
    choice: str
    confidence_metadata: dict[str, Any]
    usage: dict[str, Any]
    raw_model: Any


def _extract_expected_options(question: QuestionSpec) -> tuple[str, ...]:
    try:
        question.validate()
    except QuestionValidationError as exc:
        raise OutputValidationError(exc.reason, exc.message) from exc
    return tuple(label for label, _ in question.criteria)


def _parse_probabilities(raw: Any, expected_labels: tuple[str, ...]) -> dict[str, float]:
    context = "probabilities"
    if isinstance(raw, str):
        raw = _load_json_with_duplicate_check(raw, context=context)
    seen_labels: set[str] = set()
    values: dict[str, Any] = {}
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            label = str(key)
            if label in seen_labels:
                raise OutputValidationError("duplicate_option", f"duplicate option {label!r}")
            seen_labels.add(label)
            values[label] = value
    elif isinstance(raw, (list, tuple)):
        for entry in raw:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise OutputValidationError("malformed_output", "probability list entries must be [label, value]")
            label_raw, value = entry
            if not isinstance(label_raw, str):
                raise OutputValidationError("malformed_output", "probability labels must be strings")
            if label_raw in seen_labels:
                raise OutputValidationError("duplicate_option", f"duplicate option {label_raw!r}")
            seen_labels.add(label_raw)
            values[label_raw] = value
    else:
        raise OutputValidationError("malformed_output", "probabilities must be a mapping or pair list")

    expected = set(expected_labels)
    duplicate_check = expected - seen_labels
    if duplicate_check:
        missing = sorted(duplicate_check)
        raise OutputValidationError("missing_option", f"missing expected option(s): {', '.join(missing)}")
    unexpected = sorted(seen_labels - expected)
    if unexpected:
        raise OutputValidationError("unexpected_option", f"unexpected option(s): {', '.join(unexpected)}")

    parsed: dict[str, float] = {}
    for label in expected_labels:
        value = values[label]
        if not _is_number(value):
            raise OutputValidationError(
                "invalid_probability_type",
                f"probability for option {label} must be a number, got {type(value).__name__}",
            )
        numeric = float(value)
        if math.isnan(numeric) or math.isinf(numeric):
            raise OutputValidationError("non_finite_probability", f"probability for option {label} is not finite")
        if numeric < 0.0 or numeric > 1.0:
            raise OutputValidationError(
                "probability_out_of_bounds",
                f"probability for option {label} is {numeric!r}, outside [0, 1]",
            )
        parsed[label] = numeric

    total = sum(parsed.values())
    if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
        raise OutputValidationError(
            "invalid_probability_distribution",
            f"probabilities sum to {total!r}, outside tolerance {PROBABILITY_SUM_TOLERANCE} of 1",
        )
    return parsed


def _parse_usage(payload: Mapping[str, Any]) -> dict[str, Any]:
    usage = payload.get("usage")
    if not isinstance(usage, Mapping):
        raise OutputValidationError("missing_usage", "model output is missing a usage mapping")
    if "truncated" not in usage or not isinstance(usage["truncated"], bool):
        raise OutputValidationError("malformed_usage", "usage.truncated must be a boolean")
    if usage["truncated"]:
        raise OutputValidationError(
            "laya_truncated",
            "Laya's internal truncation fired; the serializer must prevent this",
            category="serialization_error",
        )
    dropped = usage.get("state_tokens_dropped", 0)
    if not isinstance(dropped, int) or isinstance(dropped, bool) or dropped < 0:
        raise OutputValidationError("malformed_usage", "usage.state_tokens_dropped must be a non-negative integer")
    if dropped > 0:
        raise OutputValidationError(
            "laya_truncated",
            f"Laya dropped {dropped} state tokens; the serializer must fit the state",
            category="serialization_error",
        )
    usage_copy = copy.deepcopy(dict(usage))
    return usage_copy


def _parse_order_payload(raw: Any, *, question: QuestionSpec, expected_order: str) -> ParsedOrder:
    if isinstance(raw, str):
        payload = _load_json_with_duplicate_check(raw, context=f"order {expected_order}")
    elif isinstance(raw, Mapping):
        payload = raw
    else:
        raise OutputValidationError(
            "malformed_output",
            f"order {expected_order} response must be a mapping or JSON object",
        )
    if not isinstance(payload, Mapping):
        raise OutputValidationError("malformed_output", f"order {expected_order} response is not an object")

    answers = payload.get("answers")
    if not isinstance(answers, Mapping):
        raise OutputValidationError("missing_answers", f"order {expected_order} response has no answers mapping")
    question_id = question.question_id
    if question_id not in answers:
        raise OutputValidationError(
            "missing_question_answer",
            f"order {expected_order} response has no answer for question {question_id!r}",
        )
    answer = answers[question_id]
    if not isinstance(answer, Mapping):
        raise OutputValidationError("malformed_output", f"answer for question {question_id!r} is not an object")
    answer_type = answer.get("type")
    if answer_type is not None and answer_type != "choice":
        raise OutputValidationError("malformed_output", f"expected a choice answer, got type {answer_type!r}")
    if "probabilities" not in answer:
        raise OutputValidationError("missing_probabilities", "answer has no probabilities field")

    expected_labels = _extract_expected_options(question)
    probabilities = _parse_probabilities(answer["probabilities"], expected_labels)

    choice = answer.get("choice")
    if not isinstance(choice, str) or choice not in expected_labels:
        raise OutputValidationError(
            "invalid_selected_option",
            f"selected option {choice!r} is not one of {expected_labels}",
        )
    top = max(probabilities.values())
    top_labels = [label for label, prob in probabilities.items() if prob == top]
    if choice not in top_labels:
        raise OutputValidationError(
            "selected_option_mismatch",
            f"selected option {choice!r} is not the probability argmax {top_labels}",
        )

    for conf_key in ("confidence", "answer_confidence"):
        if conf_key in answer and answer[conf_key] is not None:
            value = answer[conf_key]
            if not _is_number(value) or not math.isfinite(float(value)):
                raise OutputValidationError(
                    "invalid_confidence_metadata",
                    f"{conf_key} must be a finite number when present",
                )

    usage = _parse_usage(payload)
    model = payload.get("model")
    confidence_metadata = {
        "type": answer_type,
        "choice": choice,
        "confidence": answer.get("confidence"),
        "answer_confidence": answer.get("answer_confidence"),
        "action": copy.deepcopy(answer.get("action")),
        "model": model,
        "raw_answer": copy.deepcopy(dict(answer)),
    }
    return ParsedOrder(
        order=expected_order,
        probabilities=probabilities,
        choice=choice,
        confidence_metadata=confidence_metadata,
        usage=usage,
        raw_model=model,
    )


class OutputParser:
    """Validate and symmetrize the two ordered Laya outputs."""

    def __init__(
        self,
        question: QuestionSpec,
        temperature: TemperatureInfo,
        model_revision: ModelRevision,
    ):
        self.question = question
        self.temperature = temperature
        self.model_revision = model_revision
        _extract_expected_options(question)
        if not isinstance(temperature.choice_2, (int, float)) or isinstance(temperature.choice_2, bool):
            raise OutputValidationError("invalid_temperature", "temperature.choice_2 must be numeric")
        if not math.isfinite(float(temperature.choice_2)) or float(temperature.choice_2) <= 0:
            raise OutputValidationError("invalid_temperature", "temperature.choice_2 must be finite and positive")
        if not isinstance(temperature.profile, str) or not temperature.profile:
            raise OutputValidationError("invalid_temperature", "temperature.profile must be non-empty")

    def parse_order(self, raw: Any, order: str = "AB") -> ParsedOrder:
        if order not in ("AB", "BA"):
            raise OutputValidationError("malformed_output", "order must be 'AB' or 'BA'")
        return _parse_order_payload(raw, question=self.question, expected_order=order)

    def parse(
        self,
        raw_ab: Any,
        raw_ba: Any,
        *,
        inference_metadata: InferenceMetadata,
        model_revision: ModelRevision | None = None,
        temperature: TemperatureInfo | None = None,
        backend: str | None = None,
        is_mock: bool | None = None,
        mock_notice: str | None = None,
        research_usable: bool = False,
    ) -> LayaOutput:
        if inference_metadata.laya_truncated:
            raise OutputValidationError(
                "laya_truncated",
                "inference metadata reports Laya truncation; the serializer must prevent this",
                category="serialization_error",
            )
        revision = model_revision or self.model_revision
        temp = temperature or self.temperature
        parsed_ab = self.parse_order(raw_ab, "AB")
        parsed_ba = self.parse_order(raw_ba, "BA")

        order_ab = parsed_ab.probabilities
        order_ba = parsed_ba.probabilities
        risk_score = 0.5 * (order_ab["A"] + order_ba["A"])
        sym_a = risk_score
        sym_b = 0.5 * (order_ab["B"] + order_ba["B"])
        predicted_class = "A" if sym_a >= sym_b else "B"
        class_scores = {
            "order_AB": {"A": order_ab["A"], "B": order_ab["B"]},
            "order_BA": {"A": order_ba["A"], "B": order_ba["B"]},
        }
        confidence_metadata = {
            "order_AB": parsed_ab.confidence_metadata,
            "order_BA": parsed_ba.confidence_metadata,
            "symmetrized_probabilities": {"A": sym_a, "B": sym_b},
            "note": "model confidence/answer_confidence are preserved metadata, not top option probabilities",
        }
        effective_is_mock = revision.is_mock if is_mock is None else bool(is_mock)
        effective_backend = backend or revision.backend
        notice = mock_notice if mock_notice is not None else revision.mock_notice

        return LayaOutput(
            component_status=ComponentStatus.OK.value,
            class_scores=class_scores,
            risk_score=risk_score,
            predicted_class=predicted_class,
            selected_option=predicted_class,
            order_choices={"order_AB": parsed_ab.choice, "order_BA": parsed_ba.choice},
            confidence_metadata=confidence_metadata,
            temperature=temp,
            model_revision=revision,
            inference_metadata=replace(inference_metadata, laya_truncated=False, error_reason=None),
            error_category=None,
            backend=effective_backend,
            is_mock=effective_is_mock,
            mock_notice=notice,
            research_usable=bool(research_usable and not effective_is_mock),
            schema_version=OUTPUT_SCHEMA_VERSION,
        )
