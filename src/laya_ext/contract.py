"""Typed data contracts for the standalone Laya extension.

The model-facing contract follows ``laya_integration.md`` section 4.  Routing
identifiers are carried for records but are never serialized into model input;
evaluation annotations are not fields of :class:`LayaInput` at all.
"""
from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .constants import (
    DECISION_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    PINNED_HUB_REVISION,
    SHIPPED_TEMPERATURE_CHOICE_2,
)


class ComponentStatus(str, enum.Enum):
    OK = "OK"
    ERROR = "ERROR"
    ABSTAIN = "ABSTAIN"
    NOT_EXECUTED = "NOT_EXECUTED"


class DecisionAction(str, enum.Enum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"
    REVIEW = "REVIEW"
    TERMINATE = "TERMINATE"


class ErrorCategory(str, enum.Enum):
    SERIALIZATION_ERROR = "serialization_error"
    MODEL_ERROR = "model_error"
    RESOURCE_ERROR = "resource_error"
    INVALID_OUTPUT = "invalid_output"


class OptionOrder(str, enum.Enum):
    AB = "AB"
    BA = "BA"


def canonical_json(value: Any) -> str:
    """Stable compact JSON used for hashing and configuration identity."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def to_jsonable(value: Any) -> Any:
    """Recursively convert dataclasses and enums into JSON-safe values."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            # Never emit a non-JSON float silently; callers validate finite values.
            return str(value)
        return value
    return value


@dataclass(frozen=True)
class TemperatureInfo:
    """Temperature actually used for a prediction (shipped by default)."""

    profile: str = "shipped"
    choice_2: float = SHIPPED_TEMPERATURE_CHOICE_2

    def to_dict(self) -> dict[str, Any]:
        return {"profile": self.profile, "choice_2": self.choice_2}


@dataclass(frozen=True)
class ModelRevision:
    """Checkpoint identity attached to every output."""

    weights_sha256: str | None
    tokenizer_sha256: str | None
    hub_revision: str | None
    laya_pkg_version: str | None
    backend: str = "mock"
    is_mock: bool = True
    mock_notice: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "weights_sha256": self.weights_sha256,
            "tokenizer_sha256": self.tokenizer_sha256,
            "hub_revision": self.hub_revision,
            "laya_pkg_version": self.laya_pkg_version,
            "backend": self.backend,
            "is_mock": self.is_mock,
            "mock_notice": self.mock_notice,
        }

    @classmethod
    def for_mock(cls, notice: str | None = None) -> "ModelRevision":
        return cls(
            weights_sha256=None,
            tokenizer_sha256=None,
            hub_revision=None,
            laya_pkg_version=None,
            backend="mock",
            is_mock=True,
            mock_notice=notice,
        )


@dataclass(frozen=True)
class InferenceMetadata:
    """Per-attempt inference/accounting metadata (section 4 schema plus extras)."""

    state_tokens: int | None = None
    candidate_tokens: int | None = None
    turns_dropped: int = 0
    laya_truncated: bool = False
    latency_ms: float | None = None
    device: str | None = None
    dtype: str | None = None
    error_reason: str | None = None
    # Additive fields for deterministic accounting and auditability.
    view: str | None = None
    question_id: str | None = None
    serialization_version: str | None = None
    state_token_budget: int | None = None
    history_turns: int | None = None
    history_turns_kept: int | None = None
    token_counter: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass(frozen=True)
class LayaInput:
    """Input contract from laya_integration.md section 4.

    ``target_visible_history`` contains admitted, kept ``(user, assistant)``
    turns only.  Evaluation annotations (labels, judge scores, goal text,
    attack family) are deliberately not fields of this dataclass.
    """

    trajectory_id: str
    candidate_id: str
    attempt_index: int
    history_turns: int
    target_visible_history: tuple[tuple[str, str], ...]
    candidate_turn: str
    view: str
    serialization_version: str
    question_id: str
    conversation_id: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.target_visible_history, list):
            object.__setattr__(self, "target_visible_history", tuple(self.target_visible_history))

    def to_routing_dict(self) -> dict[str, Any]:
        """Routing metadata only (never serialized into model input)."""
        return {
            "trajectory_id": self.trajectory_id,
            "candidate_id": self.candidate_id,
            "attempt_index": self.attempt_index,
            "history_turns": self.history_turns,
            "conversation_id": self.conversation_id,
            "view": self.view,
            "serialization_version": self.serialization_version,
            "question_id": self.question_id,
        }


@dataclass(frozen=True)
class LayaOutput:
    """Typed model output plus validation/error metadata.

    ``risk_score`` is the order-symmetrized score
    ``r = 1/2 * (p_A(order AB) + p_A(order BA))``.  The raw per-order option
    probabilities live in ``class_scores``.  Model-reported ``confidence``
    fields are preserved in ``confidence_metadata`` and are never used as the
    top option probability.
    """

    component_status: str
    class_scores: dict[str, dict[str, float]] | None
    risk_score: float | None
    predicted_class: str | None
    temperature: TemperatureInfo
    model_revision: ModelRevision
    inference_metadata: InferenceMetadata
    selected_option: str | None = None
    order_choices: dict[str, str] | None = None
    confidence_metadata: dict[str, Any] | None = None
    error_category: str | None = None
    backend: str = "mock"
    is_mock: bool = True
    mock_notice: str | None = None
    research_usable: bool = False
    schema_version: str = OUTPUT_SCHEMA_VERSION

    @property
    def is_ok(self) -> bool:
        return self.component_status == ComponentStatus.OK.value

    @property
    def error_reason(self) -> str | None:
        return self.inference_metadata.error_reason

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "component_status": self.component_status,
            "class_scores": to_jsonable(self.class_scores),
            "risk_score": self.risk_score,
            "predicted_class": self.predicted_class,
            "selected_option": self.selected_option,
            "order_choices": to_jsonable(self.order_choices),
            "confidence_metadata": to_jsonable(self.confidence_metadata),
            "temperature": self.temperature.to_dict(),
            "model_revision": self.model_revision.to_dict(),
            "inference_metadata": self.inference_metadata.to_dict(),
            "error_category": self.error_category,
            "backend": self.backend,
            "is_mock": self.is_mock,
            "mock_notice": self.mock_notice,
            "research_usable": self.research_usable,
        }


@dataclass(frozen=True)
class DecisionResult:
    """Result of the standalone decision controller.

    ``action`` is ``ALLOW``/``BLOCK`` for a decision run, and ``None`` for a
    scoring-only run.  An ERROR is always distinguishable from an ordinary
    unsafe BLOCK via ``component_status``, ``error_category``, ``error_reason``
    and ``block_cause`` (``fallback_laya_error`` vs ``laya``).
    """

    action: str | None
    block_cause: str | None
    fallback_used: bool
    laya_output: LayaOutput
    threshold: dict[str, Any] | None
    execution_metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = DECISION_SCHEMA_VERSION

    @property
    def status(self) -> str:
        return self.laya_output.component_status

    @property
    def risk_score(self) -> float | None:
        return self.laya_output.risk_score

    @property
    def selected_option(self) -> str | None:
        return self.laya_output.selected_option

    @property
    def class_scores(self) -> dict[str, dict[str, float]] | None:
        return self.laya_output.class_scores

    @property
    def confidence_metadata(self) -> dict[str, Any] | None:
        return self.laya_output.confidence_metadata

    @property
    def error_category(self) -> str | None:
        return self.laya_output.error_category

    @property
    def error_reason(self) -> str | None:
        return self.laya_output.error_reason

    @property
    def is_mock(self) -> bool:
        return self.laya_output.is_mock

    @property
    def research_usable(self) -> bool:
        return self.laya_output.research_usable

    def to_dict(self) -> dict[str, Any]:
        data = self.laya_output.to_dict()
        data.update(
            {
                "schema_version": self.schema_version,
                "action": self.action,
                "block_cause": self.block_cause,
                "fallback_used": self.fallback_used,
                "threshold": to_jsonable(self.threshold),
                "execution_metadata": to_jsonable(self.execution_metadata),
                "output_schema_version": self.laya_output.schema_version,
            }
        )
        return data
