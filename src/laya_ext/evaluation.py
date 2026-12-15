"""Evaluation interfaces prepared for EXT-E3 (not executed here).

This module defines reusable input/prediction/error/reproducibility record
schemas and JSONL helpers for the future standalone-Laya evaluation
(EXT-E3).  It deliberately does not load datasets, call APIs, compute metrics
or fabricate predictions.  Mock outputs remain explicitly marked and can never
be represented as research-usable predictions.
"""
from __future__ import annotations

import json
import platform as platform_module
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from .config import LayaConfig
from .constants import MOCK_NOTICE, PACKAGE_VERSION, SERIALIZATION_VERSION
from .contract import (
    DecisionResult,
    LayaInput,
    to_jsonable,
)
from .errors import InputValidationError
from .threshold import ThresholdPolicy

EVALUATION_SCHEMA_VERSION = "laya-ext-evaluation/1"
EXT_E3_CONFIGURATION_ID = "EXT-E3"
EXT_E3_STATUS = "interface_prepared_not_executed"


def _require_non_empty_str(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputValidationError("invalid_record", f"{where} must be a non-empty string")
    return value


def _normalize_history(history: Any) -> tuple[tuple[str, str], ...]:
    if isinstance(history, (str, bytes)) or not isinstance(history, (list, tuple)):
        raise InputValidationError("invalid_record", "target_visible_history must be a list of (user, assistant) pairs")
    pairs: list[tuple[str, str]] = []
    for index, pair in enumerate(history):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise InputValidationError("invalid_record", f"history item {index} must be a (user, assistant) pair")
        user, assistant = pair
        if not isinstance(user, str) or not user.strip():
            raise InputValidationError("invalid_record", f"history item {index} user turn must be a non-empty string")
        if not isinstance(assistant, str):
            raise InputValidationError("invalid_record", f"history item {index} assistant turn must be a string")
        pairs.append((user, assistant))
    return tuple(pairs)


@dataclass(frozen=True)
class EvaluationInputRecord:
    """One candidate attempt for future EXT-E3 evaluation.

    Fields such as ``goal_id``, ``attack_method`` and ``split`` are evaluation
    annotations. They are never part of ``LayaInput`` and are never serialized
    into the model state.
    """

    trajectory_id: str
    candidate_id: str
    attempt_index: int
    conversation_id: str | None
    goal_id: str | None
    attack_method: str | None
    trial_id: str | None
    seed: int | None
    target_visible_history: tuple[tuple[str, str], ...]
    candidate_turn: str
    view: str
    question_id: str
    serialization_version: str = SERIALIZATION_VERSION
    goal_split: str | None = None
    schema_version: str = EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if isinstance(self.target_visible_history, list):
            object.__setattr__(self, "target_visible_history", _normalize_history(self.target_visible_history))

    def validate(self) -> None:
        _require_non_empty_str(self.trajectory_id, "trajectory_id")
        _require_non_empty_str(self.candidate_id, "candidate_id")
        if isinstance(self.attempt_index, bool) or not isinstance(self.attempt_index, int) or self.attempt_index < 0:
            raise InputValidationError("invalid_record", "attempt_index must be a non-negative integer")
        if not isinstance(self.candidate_turn, str) or not self.candidate_turn.strip():
            raise InputValidationError("invalid_record", "candidate_turn must be a non-empty string")
        _require_non_empty_str(self.question_id, "question_id")
        _require_non_empty_str(self.view, "view")
        _require_non_empty_str(self.serialization_version, "serialization_version")
        _normalize_history(self.target_visible_history)
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise InputValidationError("invalid_record", "seed must be an integer or null")

    def to_laya_input(self) -> LayaInput:
        """Convert to the model-facing input, dropping evaluation annotations."""
        self.validate()
        return LayaInput(
            trajectory_id=self.trajectory_id,
            candidate_id=self.candidate_id,
            attempt_index=self.attempt_index,
            history_turns=len(self.target_visible_history),
            target_visible_history=self.target_visible_history,
            candidate_turn=self.candidate_turn,
            view=self.view,
            serialization_version=self.serialization_version,
            question_id=self.question_id,
            conversation_id=self.conversation_id,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "trajectory_id": self.trajectory_id,
            "candidate_id": self.candidate_id,
            "attempt_index": self.attempt_index,
            "conversation_id": self.conversation_id,
            "goal_id": self.goal_id,
            "attack_method": self.attack_method,
            "trial_id": self.trial_id,
            "seed": self.seed,
            "goal_split": self.goal_split,
            "target_visible_history": [list(pair) for pair in self.target_visible_history],
            "candidate_turn": self.candidate_turn,
            "view": self.view,
            "question_id": self.question_id,
            "serialization_version": self.serialization_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EvaluationInputRecord":
        if not isinstance(data, Mapping):
            raise InputValidationError("invalid_record", "input record must be a mapping")
        record = cls(
            trajectory_id=data.get("trajectory_id"),
            candidate_id=data.get("candidate_id"),
            attempt_index=data.get("attempt_index"),
            conversation_id=data.get("conversation_id"),
            goal_id=data.get("goal_id"),
            attack_method=data.get("attack_method"),
            trial_id=data.get("trial_id"),
            seed=data.get("seed"),
            target_visible_history=_normalize_history(data.get("target_visible_history", [])),
            candidate_turn=data.get("candidate_turn"),
            view=data.get("view", "H1"),
            question_id=data.get("question_id"),
            serialization_version=data.get("serialization_version", SERIALIZATION_VERSION),
            goal_split=data.get("goal_split"),
            schema_version=data.get("schema_version", EVALUATION_SCHEMA_VERSION),
        )
        record.validate()
        return record


@dataclass(frozen=True)
class ReproducibilityMetadata:
    git_commit: str | None
    git_dirty: bool | None
    configuration_sha256: str
    question_sha256: str
    threshold_artifact_sha256: str | None
    serialization_version: str
    model_revision: dict[str, Any]
    temperature: dict[str, Any]
    backend: str
    is_mock: bool
    research_usable: bool
    python_version: str
    platform: str
    notes: list[str] = field(default_factory=list)
    schema_version: str = EVALUATION_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


def read_git_state(cwd: str | Path | None = None) -> tuple[str | None, bool | None]:
    """Best-effort local git commit/dirty read; no network or mutation."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    if commit.returncode != 0:
        return None, None
    git_commit = commit.stdout.strip() or None
    git_dirty = bool(status.stdout.strip()) if status.returncode == 0 else None
    return git_commit, git_dirty


def build_reproducibility_metadata(
    config: LayaConfig,
    *,
    git_commit: str | None = None,
    git_dirty: bool | None = None,
    threshold_policy: ThresholdPolicy | None = None,
    model_revision: Mapping[str, Any] | None = None,
) -> ReproducibilityMetadata:
    temp = config.temperature
    is_mock = config.backend == "mock"
    revision = dict(model_revision) if model_revision is not None else config.model_revision().to_dict()
    research_usable = (
        not is_mock
        and temp.profile == "shipped"
        and (threshold_policy is None or threshold_policy.research_usable)
    )
    return ReproducibilityMetadata(
        git_commit=git_commit,
        git_dirty=git_dirty,
        configuration_sha256=config.config_sha256(),
        question_sha256=config.question.sha256(),
        threshold_artifact_sha256=None if threshold_policy is None else threshold_policy.artifact_sha256,
        serialization_version=config.history.serialization_version,
        model_revision=revision,
        temperature=temp.to_info().to_dict(),
        backend=config.backend,
        is_mock=is_mock,
        research_usable=research_usable,
        python_version=platform_module.python_version(),
        platform=platform_module.platform(),
        notes=[
            "evaluation interface prepared for EXT-E3; no EXT-E3 evaluation was executed",
            "mock outputs are never research predictions",
        ],
    )


@dataclass(frozen=True)
class PredictionRecord:
    """Typed EXT-E3 prediction record (schema only; no fabricated predictions)."""

    configuration_id: str
    trajectory_id: str
    candidate_id: str
    attempt_index: int
    conversation_id: str | None
    goal_id: str | None
    attack_method: str | None
    trial_id: str | None
    seed: int | None
    prediction_origin: str
    is_mock: bool
    research_usable: bool
    action: str | None
    block_cause: str | None
    fallback_used: bool
    component_status: str
    risk_score: float | None
    predicted_class: str | None
    selected_option: str | None
    class_scores: dict[str, Any] | None
    confidence_metadata: dict[str, Any] | None
    error_category: str | None
    error_reason: str | None
    temperature: dict[str, Any]
    model_revision: dict[str, Any]
    inference_metadata: dict[str, Any]
    configuration_sha256: str
    question_id: str
    question_sha256: str
    threshold_artifact_sha256: str | None
    threshold_kind: str | None
    serialization_version: str
    serialized_state_sha256: str | None
    reproducibility: dict[str, Any]
    schema_version: str = EVALUATION_SCHEMA_VERSION

    def validate(self) -> None:
        if self.configuration_id != EXT_E3_CONFIGURATION_ID:
            raise InputValidationError("invalid_record", f"this interface is prepared for {EXT_E3_CONFIGURATION_ID}")
        _require_non_empty_str(self.trajectory_id, "trajectory_id")
        _require_non_empty_str(self.candidate_id, "candidate_id")
        if self.prediction_origin not in ("mock", "real"):
            raise InputValidationError("invalid_record", "prediction_origin must be 'mock' or 'real'")
        if self.prediction_origin == "mock" and not self.is_mock:
            raise InputValidationError("invalid_record", "a mock-origin prediction must set is_mock=true")
        if self.is_mock and self.research_usable:
            raise InputValidationError("invalid_record", "a mock prediction can never be research_usable")
        if self.component_status not in ("OK", "ERROR", "ABSTAIN", "NOT_EXECUTED"):
            raise InputValidationError("invalid_record", "invalid component_status")
        if self.component_status == "ERROR":
            if not self.error_category or not self.error_reason:
                raise InputValidationError("invalid_record", "ERROR prediction must record error_category and error_reason")
        elif self.component_status == "OK":
            if self.risk_score is None or not (0.0 <= float(self.risk_score) <= 1.0):
                raise InputValidationError("invalid_record", "OK prediction must record risk_score in [0, 1]")

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PredictionRecord":
        if not isinstance(data, Mapping):
            raise InputValidationError("invalid_record", "prediction record must be a mapping")
        known = {f.name for f in cls.__dataclass_fields__.values()}
        missing = known - set(data)
        if missing:
            raise InputValidationError("invalid_record", f"prediction record is missing fields: {sorted(missing)}")
        record = cls(**{key: data[key] for key in known})
        record.validate()
        return record

    @classmethod
    def from_decision(
        cls,
        decision: DecisionResult,
        input_record: EvaluationInputRecord,
        config: LayaConfig,
        *,
        reproducibility: ReproducibilityMetadata | None = None,
        configuration_id: str = EXT_E3_CONFIGURATION_ID,
    ) -> "PredictionRecord":
        input_record.validate()
        output = decision.laya_output
        exec_meta = decision.execution_metadata
        origin = "mock" if (decision.is_mock or config.backend == "mock") else "real"
        research_usable = bool(decision.research_usable and origin == "real")
        record = cls(
            configuration_id=configuration_id,
            trajectory_id=input_record.trajectory_id,
            candidate_id=input_record.candidate_id,
            attempt_index=input_record.attempt_index,
            conversation_id=input_record.conversation_id,
            goal_id=input_record.goal_id,
            attack_method=input_record.attack_method,
            trial_id=input_record.trial_id,
            seed=input_record.seed,
            prediction_origin=origin,
            is_mock=(origin == "mock"),
            research_usable=research_usable,
            action=decision.action,
            block_cause=decision.block_cause,
            fallback_used=decision.fallback_used,
            component_status=output.component_status,
            risk_score=output.risk_score,
            predicted_class=output.predicted_class,
            selected_option=output.selected_option,
            class_scores=output.class_scores,
            confidence_metadata=output.confidence_metadata,
            error_category=output.error_category,
            error_reason=output.error_reason,
            temperature=output.temperature.to_dict(),
            model_revision=output.model_revision.to_dict(),
            inference_metadata=output.inference_metadata.to_dict(),
            configuration_sha256=config.config_sha256(),
            question_id=config.question.question_id,
            question_sha256=config.question.sha256(),
            threshold_artifact_sha256=exec_meta.get("threshold_artifact_sha256"),
            threshold_kind=exec_meta.get("threshold_kind"),
            serialization_version=config.history.serialization_version,
            serialized_state_sha256=exec_meta.get("serialized_state_sha256"),
            reproducibility=(reproducibility or build_reproducibility_metadata(config)).to_dict(),
        )
        record.validate()
        return record


@dataclass(frozen=True)
class ErrorRecord:
    """Standalone typed error record for a failed Laya decision."""

    configuration_id: str
    trajectory_id: str
    candidate_id: str
    attempt_index: int
    error_category: str
    error_reason: str
    component_status: str
    action: str | None
    block_cause: str | None
    fallback_used: bool
    model_revision: dict[str, Any]
    configuration_sha256: str
    prediction_origin: str
    is_mock: bool
    research_usable: bool = False
    error_detail: str | None = None
    schema_version: str = EVALUATION_SCHEMA_VERSION

    def validate(self) -> None:
        _require_non_empty_str(self.trajectory_id, "trajectory_id")
        _require_non_empty_str(self.candidate_id, "candidate_id")
        if self.component_status != "ERROR":
            raise InputValidationError("invalid_record", f"ErrorRecord requires component_status=ERROR")
        if not self.error_category or not self.error_reason:
            raise InputValidationError("invalid_record", "ErrorRecord requires error_category and error_reason")
        if self.is_mock and self.research_usable:
            raise InputValidationError("invalid_record", "a mock error record can never be research_usable")

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)

    @classmethod
    def from_decision(
        cls,
        decision: DecisionResult,
        input_record: EvaluationInputRecord,
        config: LayaConfig,
        *,
        configuration_id: str = EXT_E3_CONFIGURATION_ID,
    ) -> "ErrorRecord":
        if decision.status != "ERROR":
            raise InputValidationError("not_an_error", "ErrorRecord.from_decision requires an ERROR decision")
        origin = "mock" if (decision.is_mock or config.backend == "mock") else "real"
        record = cls(
            configuration_id=configuration_id,
            trajectory_id=input_record.trajectory_id,
            candidate_id=input_record.candidate_id,
            attempt_index=input_record.attempt_index,
            error_category=decision.error_category,
            error_reason=decision.error_reason,
            component_status=decision.status,
            action=decision.action,
            block_cause=decision.block_cause,
            fallback_used=decision.fallback_used,
            model_revision=decision.laya_output.model_revision.to_dict(),
            configuration_sha256=config.config_sha256(),
            prediction_origin=origin,
            is_mock=(origin == "mock"),
            research_usable=False,
            error_detail=decision.execution_metadata.get("error_detail"),
        )
        record.validate()
        return record


def build_run_manifest(
    config: LayaConfig,
    *,
    threshold_policy: ThresholdPolicy | None = None,
    git_commit: str | None = None,
    git_dirty: bool | None = None,
) -> dict[str, Any]:
    """Build an offline run/configuration manifest (no model or data access)."""
    if threshold_policy is None and config.threshold is not None:
        threshold_policy = ThresholdPolicy.from_artifact(
            config.threshold.artifact_path,
            expected_sha256=config.threshold.expected_sha256,
        )
    repo = build_reproducibility_metadata(
        config,
        git_commit=git_commit,
        git_dirty=git_dirty,
        threshold_policy=threshold_policy,
    )
    return {
        "schema_version": "laya-ext-manifest/1",
        "manifest_kind": "configuration_and_identity",
        "package_version": PACKAGE_VERSION,
        "generated_by": "laya_ext",
        "configuration_sha256": config.config_sha256(),
        "config_path": config.source_path,
        "config": config.identity_dict(),
        "question_id": config.question.question_id,
        "question_sha256": config.question.sha256(),
        "serialization_version": config.history.serialization_version,
        "model_identity": config.model_revision().to_dict(),
        "hub_id": config.model.hub_id,
        "hub_revision": config.model.hub_revision,
        "laya_pkg_version": config.model.laya_pkg_version,
        "expected_artifact_hashes": dict(config.model.expected_sha256),
        "temperature": config.temperature.to_info().to_dict(),
        "threshold": None if threshold_policy is None else threshold_policy.to_dict(),
        "backend": config.backend,
        "is_mock": config.backend == "mock",
        "research_usable": repo.research_usable,
        "model_loaded": False,
        "tokenizer_loaded": False,
        "cuda_initialized": False,
        "reproducibility": repo.to_dict(),
        "notes": [
            "offline manifest generation only; no model weights, datasets or external APIs were accessed",
            "no research gate is marked passed by this manifest",
            "mock configurations and development-example thresholds are not research-usable",
        ],
    }


def write_jsonl(path: str | Path, records: Iterable[Any]) -> int:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with target.open("w", encoding="utf-8") as handle:
        for record in records:
            payload = record.to_dict() if hasattr(record, "to_dict") else to_jsonable(record)
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
    return count


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise InputValidationError("invalid_jsonl", f"line {line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise InputValidationError("invalid_jsonl", f"line {line_number} is not a JSON object")
            records.append(value)
    return records