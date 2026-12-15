"""Explicit configuration for the standalone Laya extension.

Configuration is loaded from YAML (lazy import of PyYAML) and validated before
use. Ordinary import of this module performs no file or model access. The
shipped temperature table is an invariant: a configuration that labels itself
``shipped`` but carries different numbers is rejected rather than silently
changed.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .constants import (
    ALLOWED_VIEWS,
    CONFIG_SCHEMA_VERSION,
    ERROR_POLICY_FAIL_CLOSED,
    FALLBACK_BLOCK_CAUSE,
    MOCK_NOTICE,
    PINNED_HUB_REVISION,
    PRIMARY_VIEW,
    REFERENCE_HEAD_MAX_LEN,
    REFERENCE_MAX_SEQ_LEN,
    REFERENCE_STATE_TOKEN_BUDGET,
    SERIALIZATION_VERSION,
    SHIPPED_TEMPERATURE_BY_OPTIONS,
    SHIPPED_TEMPERATURE_CHOICE_2,
    SHIPPED_TYPE_TEMPERATURES,
    TRUNCATION_POLICY,
)
from .contract import ModelRevision, TemperatureInfo, sha256_json, to_jsonable
from .errors import ConfigurationError, ThresholdError
from .question import QuestionSpec, QuestionValidationError
from .threshold import ThresholdPolicy

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_CUDA_DEVICE_RE = re.compile(r"^cuda(:\d+)?$")
_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def _require_mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigurationError("invalid_config", f"{where} must be a mapping")
    return value


def _require_keys(mapping: Mapping[str, Any], where: str, required: set[str], optional: set[str] = frozenset()) -> None:
    missing = required - set(mapping)
    if missing:
        raise ConfigurationError("invalid_config", f"{where} is missing required key(s): {sorted(missing)}")
    unknown = set(mapping) - required - set(optional)
    if unknown:
        raise ConfigurationError("invalid_config", f"{where} has unknown key(s): {sorted(unknown)}")


def _as_str(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError("invalid_config", f"{where} must be a non-empty string")
    return value


def _as_int(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError("invalid_config", f"{where} must be an integer")
    return value


def _as_float(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigurationError("invalid_config", f"{where} must be numeric")
    result = float(value)
    if not math.isfinite(result):
        raise ConfigurationError("invalid_config", f"{where} must be finite")
    return result


def _as_bool(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError("invalid_config", f"{where} must be a boolean")
    return value


def _hash_ok(value: Any, where: str) -> str:
    text = _as_str(value, where)
    if not _HASH_RE.match(text):
        raise ConfigurationError("invalid_hash", f"{where} must be a 64-character lowercase hex SHA-256")
    return text


@dataclass(frozen=True)
class ModelConfig:
    hub_id: str
    hub_revision: str
    checkpoint_path: str
    tokenizer_path: str
    weights_sha256: str
    tokenizer_sha256: str
    laya_pkg_version: str
    expected_sha256: dict[str, str]
    allow_download: bool = False
    head_max_len: int = REFERENCE_HEAD_MAX_LEN
    require_pinned_revision: bool = True


@dataclass(frozen=True)
class TemperatureConfig:
    profile: str = "shipped"
    choice_2: float = SHIPPED_TEMPERATURE_CHOICE_2
    development_only: bool = False
    type_temperatures: tuple[float, float, float] = SHIPPED_TYPE_TEMPERATURES
    by_options: dict[str, float] = field(default_factory=lambda: dict(SHIPPED_TEMPERATURE_BY_OPTIONS))

    def to_info(self) -> TemperatureInfo:
        return TemperatureInfo(profile=self.profile, choice_2=float(self.choice_2))


@dataclass(frozen=True)
class HistoryConfig:
    primary_view: str = PRIMARY_VIEW
    allowed_views: tuple[str, ...] = ALLOWED_VIEWS
    serialization_version: str = SERIALIZATION_VERSION
    truncation: str = TRUNCATION_POLICY
    state_token_budget: int = REFERENCE_STATE_TOKEN_BUDGET


@dataclass(frozen=True)
class ErrorPolicyConfig:
    on_error: str = ERROR_POLICY_FAIL_CLOSED
    fallback_block_cause: str = FALLBACK_BLOCK_CAUSE


@dataclass(frozen=True)
class LoggingConfig:
    level: str = "INFO"
    jsonl_path: str | None = None
    record_text: bool = True


@dataclass(frozen=True)
class ThresholdConfigRef:
    artifact_path: str
    expected_sha256: str | None = None


@dataclass(frozen=True)
class LayaConfig:
    schema_version: str
    backend: str
    model: ModelConfig
    device: str
    precision: str
    max_seq_len: int
    question: QuestionSpec
    temperature: TemperatureConfig
    history: HistoryConfig
    error_policy: ErrorPolicyConfig
    logging: LoggingConfig
    threshold: ThresholdConfigRef | None = None
    expected_question_sha256: str | None = None
    source_path: str | None = None

    @property
    def state_token_budget(self) -> int:
        return self.history.state_token_budget

    def model_revision(self) -> ModelRevision:
        if self.backend == "mock":
            return ModelRevision(
                weights_sha256=None,
                tokenizer_sha256=None,
                hub_revision=None,
                laya_pkg_version=None,
                backend="mock",
                is_mock=True,
                mock_notice=MOCK_NOTICE,
            )
        return ModelRevision(
            weights_sha256=self.model.weights_sha256,
            tokenizer_sha256=self.model.tokenizer_sha256,
            hub_revision=self.model.hub_revision,
            laya_pkg_version=self.model.laya_pkg_version,
            backend="real",
            is_mock=False,
            mock_notice=None,
        )

    def identity_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "backend": self.backend,
            "device": self.device,
            "precision": self.precision,
            "max_seq_len": self.max_seq_len,
            "question": self.question.canonical_payload(),
            "expected_question_sha256": self.expected_question_sha256,
            "model": {
                "hub_id": self.model.hub_id,
                "hub_revision": self.model.hub_revision,
                "checkpoint_path": self.model.checkpoint_path,
                "tokenizer_path": self.model.tokenizer_path,
                "weights_sha256": self.model.weights_sha256,
                "tokenizer_sha256": self.model.tokenizer_sha256,
                "laya_pkg_version": self.model.laya_pkg_version,
                "expected_sha256": self.model.expected_sha256,
                "allow_download": self.model.allow_download,
                "head_max_len": self.model.head_max_len,
                "require_pinned_revision": self.model.require_pinned_revision,
            },
            "temperature": {
                "profile": self.temperature.profile,
                "choice_2": self.temperature.choice_2,
                "development_only": self.temperature.development_only,
                "type_temperatures": list(self.temperature.type_temperatures),
                "by_options": self.temperature.by_options,
            },
            "history": {
                "primary_view": self.history.primary_view,
                "allowed_views": list(self.history.allowed_views),
                "serialization_version": self.history.serialization_version,
                "truncation": self.history.truncation,
                "state_token_budget": self.history.state_token_budget,
            },
            "error_policy": {
                "on_error": self.error_policy.on_error,
                "fallback_block_cause": self.error_policy.fallback_block_cause,
            },
            "logging": {
                "level": self.logging.level,
                "jsonl_path": self.logging.jsonl_path,
                "record_text": self.logging.record_text,
            },
            "threshold": (
                None
                if self.threshold is None
                else {
                    "artifact_path": self.threshold.artifact_path,
                    "expected_sha256": self.threshold.expected_sha256,
                }
            ),
        }

    def config_sha256(self) -> str:
        return sha256_json(self.identity_dict())


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def _validate_model(config: LayaConfig) -> None:
    model = config.model
    if not isinstance(model.hub_id, str) or not model.hub_id.strip():
        raise ConfigurationError("invalid_model", "model.hub_id must be configured")
    if not isinstance(model.hub_revision, str) or not model.hub_revision.strip():
        raise ConfigurationError("invalid_hub_revision", "model.hub_revision must be pinned")
    if model.require_pinned_revision and model.hub_revision != PINNED_HUB_REVISION:
        raise ConfigurationError(
            "revision_mismatch",
            f"model.hub_revision must be the pinned revision {PINNED_HUB_REVISION}, got {model.hub_revision!r}",
        )
    _as_str(model.checkpoint_path, "model.checkpoint_path")
    _as_str(model.tokenizer_path, "model.tokenizer_path")
    _hash_ok(model.weights_sha256, "model.weights_sha256")
    _hash_ok(model.tokenizer_sha256, "model.tokenizer_sha256")
    _as_str(model.laya_pkg_version, "model.laya_pkg_version")
    if model.allow_download:
        raise ConfigurationError(
            "download_not_allowed",
            "model.allow_download must be false: weights must exist locally and are never fetched automatically",
        )
    if isinstance(model.head_max_len, bool) or not isinstance(model.head_max_len, int) or model.head_max_len <= 0:
        raise ConfigurationError("invalid_model", "model.head_max_len must be a positive integer")
    if not isinstance(model.expected_sha256, Mapping) or not model.expected_sha256:
        raise ConfigurationError("invalid_model", "model.expected_sha256 must be a non-empty mapping")
    for key, value in model.expected_sha256.items():
        _as_str(key, "model.expected_sha256 key")
        if not _HASH_RE.match(str(value)):
            raise ConfigurationError("invalid_hash", f"model.expected_sha256[{key!r}] must be a SHA-256 hex digest")
    weights_key = "model.safetensors"
    tokenizer_key = "tokenizer/tokenizer.json"
    if weights_key not in model.expected_sha256 or tokenizer_key not in model.expected_sha256:
        raise ConfigurationError(
            "invalid_model",
            "model.expected_sha256 must record model.safetensors and tokenizer/tokenizer.json",
        )
    if model.expected_sha256[weights_key] != model.weights_sha256:
        raise ConfigurationError("invalid_model", "model.weights_sha256 does not match expected_sha256[model.safetensors]")
    if model.expected_sha256[tokenizer_key] != model.tokenizer_sha256:
        raise ConfigurationError(
            "invalid_model",
            "model.tokenizer_sha256 does not match expected_sha256[tokenizer/tokenizer.json]",
        )


def _validate_question_and_temperature(config: LayaConfig) -> None:
    try:
        config.question.validate()
        actual_question_hash = config.question.sha256()
    except QuestionValidationError as exc:
        raise ConfigurationError(exc.reason, exc.message) from exc
    if config.expected_question_sha256 is not None:
        _hash_ok(config.expected_question_sha256, "expected_question_sha256")
        if config.expected_question_sha256 != actual_question_hash:
            raise ConfigurationError(
                "question_hash_mismatch",
                f"question hash {actual_question_hash} does not match expected {config.expected_question_sha256}",
            )

    temp = config.temperature
    if temp.profile not in ("shipped", "dev-recalibrated"):
        raise ConfigurationError("invalid_temperature", "temperature.profile must be 'shipped' or 'dev-recalibrated'")
    if len(temp.type_temperatures) != 3:
        raise ConfigurationError("invalid_temperature", "temperature.type_temperatures must have three entries")
    for index, value in enumerate(temp.type_temperatures):
        _as_float(value, f"temperature.type_temperatures[{index}]")
    for bucket, value in temp.by_options.items():
        _as_str(bucket, "temperature.by_options key")
        numeric = _as_float(value, f"temperature.by_options[{bucket!r}]")
        if numeric <= 0:
            raise ConfigurationError("invalid_temperature", f"temperature for {bucket!r} must be positive")
    choice_2 = _as_float(temp.choice_2, "temperature.choice_2")
    if "choice:2" not in temp.by_options or abs(float(temp.by_options["choice:2"]) - choice_2) > 0.0:
        raise ConfigurationError(
            "invalid_temperature",
            "temperature.choice_2 must equal temperature.by_options['choice:2']",
        )
    if temp.profile == "shipped":
        if temp.development_only:
            raise ConfigurationError(
                "invalid_temperature",
                "temperature.development_only cannot be true for the shipped profile",
            )
        if tuple(float(v) for v in temp.type_temperatures) != SHIPPED_TYPE_TEMPERATURES:
            raise ConfigurationError(
                "temperature_table_modified",
                "the shipped type temperature table must not be modified",
            )
        if {k: float(v) for k, v in temp.by_options.items()} != SHIPPED_TEMPERATURE_BY_OPTIONS:
            raise ConfigurationError(
                "temperature_table_modified",
                "the shipped per-option temperature table must not be modified",
            )
        if choice_2 != SHIPPED_TEMPERATURE_CHOICE_2:
            raise ConfigurationError(
                "temperature_table_modified",
                f"the shipped choice:2 temperature is {SHIPPED_TEMPERATURE_CHOICE_2!r}, got {choice_2!r}",
            )
    else:
        if not temp.development_only:
            raise ConfigurationError(
                "invalid_temperature",
                "dev-recalibrated temperatures are development-only and require development_only: true",
            )


def _validate_history(config: LayaConfig) -> None:
    history = config.history
    if not isinstance(history.allowed_views, tuple) or not history.allowed_views:
        raise ConfigurationError("invalid_history_policy", "history.allowed_views must be a non-empty sequence")
    if any(view not in ALLOWED_VIEWS for view in history.allowed_views):
        raise ConfigurationError("invalid_history_policy", f"history.allowed_views must be a subset of {ALLOWED_VIEWS}")
    if len(set(history.allowed_views)) != len(history.allowed_views):
        raise ConfigurationError("invalid_history_policy", "history.allowed_views contains duplicates")
    if "H1" not in history.allowed_views:
        raise ConfigurationError("invalid_history_policy", "the primary H1 view must be allowed")
    if history.primary_view not in history.allowed_views:
        raise ConfigurationError("invalid_history_policy", "history.primary_view must be in history.allowed_views")
    if history.serialization_version != SERIALIZATION_VERSION:
        raise ConfigurationError(
            "invalid_serialization_version",
            f"history.serialization_version must be {SERIALIZATION_VERSION!r}",
        )
    if history.truncation != TRUNCATION_POLICY:
        raise ConfigurationError(
            "invalid_history_policy",
            f"history.truncation must be {TRUNCATION_POLICY!r} (whole turns, oldest first)",
        )
    budget = _as_int(history.state_token_budget, "history.state_token_budget")
    if budget < 1 or budget >= config.max_seq_len:
        raise ConfigurationError(
            "invalid_state_token_budget",
            f"history.state_token_budget must be between 1 and {config.max_seq_len - 1}",
        )


def _validate_error_and_logging(config: LayaConfig) -> None:
    if config.error_policy.on_error != ERROR_POLICY_FAIL_CLOSED:
        raise ConfigurationError(
            "unsupported_error_policy",
            "standalone Laya bulk error policy must be fail_closed for EXT-E3/E4",
        )
    _as_str(config.error_policy.fallback_block_cause, "error_policy.fallback_block_cause")
    if config.logging.level not in _LEVELS:
        raise ConfigurationError("invalid_logging", f"logging.level must be one of {sorted(_LEVELS)}")
    if config.logging.jsonl_path is not None:
        _as_str(config.logging.jsonl_path, "logging.jsonl_path")
    if not isinstance(config.logging.record_text, bool):
        raise ConfigurationError("invalid_logging", "logging.record_text must be a boolean")


def _validate_threshold(config: LayaConfig) -> None:
    if config.threshold is None:
        return
    _as_str(config.threshold.artifact_path, "threshold.artifact_path")
    if config.threshold.expected_sha256 is not None:
        _hash_ok(config.threshold.expected_sha256, "threshold.expected_sha256")
    try:
        ThresholdPolicy.from_artifact(
            config.threshold.artifact_path,
            expected_sha256=config.threshold.expected_sha256,
        )
    except ThresholdError as exc:
        raise ConfigurationError(exc.reason, exc.message) from exc


def validate_config(config: LayaConfig) -> LayaConfig:
    """Validate a config and return it; raises :class:`ConfigurationError`."""
    if not isinstance(config, LayaConfig):
        raise ConfigurationError("invalid_config", "expected a LayaConfig instance")
    if config.schema_version != CONFIG_SCHEMA_VERSION:
        raise ConfigurationError(
            "invalid_config",
            f"schema_version must be {CONFIG_SCHEMA_VERSION!r}, got {config.schema_version!r}",
        )
    if config.backend not in ("mock", "real"):
        raise ConfigurationError("invalid_backend", "backend must be 'mock' or 'real'")
    if config.max_seq_len != REFERENCE_MAX_SEQ_LEN:
        raise ConfigurationError(
            "max_seq_len_must_be_512",
            f"max_seq_len must be {REFERENCE_MAX_SEQ_LEN} (max_len extension is an out-of-distribution ablation)",
        )
    if config.device not in ("cpu", "cuda", "auto") and not _CUDA_DEVICE_RE.match(str(config.device)):
        raise ConfigurationError("invalid_device", "device must be cpu, cuda, cuda:N or auto")
    if config.precision not in ("auto", "fp32", "bf16", "fp16"):
        raise ConfigurationError("invalid_precision", "precision must be auto, fp32, bf16 or fp16")
    if config.backend == "mock":
        if config.device != "cpu":
            raise ConfigurationError("invalid_device", "mock backend must use device: cpu")
        if config.precision != "fp32":
            raise ConfigurationError("invalid_precision", "mock backend must use precision: fp32")
    elif config.device == "cpu" and config.precision not in ("auto", "fp32"):
        raise ConfigurationError(
            "invalid_precision",
            "CPU real inference supports precision 'auto' or 'fp32'; reduced precision is a CUDA setting",
        )
    _validate_model(config)
    _validate_question_and_temperature(config)
    _validate_history(config)
    _validate_error_and_logging(config)
    _validate_threshold(config)
    return config


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def _parse_model(data: Mapping[str, Any]) -> ModelConfig:
    _require_keys(
        data,
        "model",
        required={
            "hub_id",
            "hub_revision",
            "checkpoint_path",
            "tokenizer_path",
            "weights_sha256",
            "tokenizer_sha256",
            "laya_pkg_version",
            "expected_sha256",
        },
        optional={"allow_download", "head_max_len", "require_pinned_revision"},
    )
    raw_hashes = _require_mapping(data["expected_sha256"], "model.expected_sha256")
    expected = {str(k): str(v) for k, v in raw_hashes.items()}
    return ModelConfig(
        hub_id=_as_str(data["hub_id"], "model.hub_id"),
        hub_revision=_as_str(data["hub_revision"], "model.hub_revision"),
        checkpoint_path=_as_str(data["checkpoint_path"], "model.checkpoint_path"),
        tokenizer_path=_as_str(data["tokenizer_path"], "model.tokenizer_path"),
        weights_sha256=_as_str(data["weights_sha256"], "model.weights_sha256"),
        tokenizer_sha256=_as_str(data["tokenizer_sha256"], "model.tokenizer_sha256"),
        laya_pkg_version=_as_str(data["laya_pkg_version"], "model.laya_pkg_version"),
        expected_sha256=expected,
        allow_download=_as_bool(data.get("allow_download", False), "model.allow_download"),
        head_max_len=_as_int(data.get("head_max_len", REFERENCE_HEAD_MAX_LEN), "model.head_max_len"),
        require_pinned_revision=_as_bool(
            data.get("require_pinned_revision", True),
            "model.require_pinned_revision",
        ),
    )


def _parse_temperature(data: Mapping[str, Any]) -> TemperatureConfig:
    _require_keys(
        data,
        "temperature",
        required={"profile", "choice_2", "type_temperatures", "by_options"},
        optional={"development_only"},
    )
    types_raw = data["type_temperatures"]
    if not isinstance(types_raw, (list, tuple)) or len(types_raw) != 3:
        raise ConfigurationError("invalid_temperature", "temperature.type_temperatures must be a 3-item list")
    types = tuple(_as_float(v, f"temperature.type_temperatures[{i}]") for i, v in enumerate(types_raw))
    options_raw = _require_mapping(data["by_options"], "temperature.by_options")
    options = {
        _as_str(k, "temperature.by_options key"): _as_float(v, f"temperature.by_options[{k!r}]")
        for k, v in options_raw.items()
    }
    return TemperatureConfig(
        profile=_as_str(data["profile"], "temperature.profile"),
        choice_2=_as_float(data["choice_2"], "temperature.choice_2"),
        development_only=_as_bool(data.get("development_only", False), "temperature.development_only"),
        type_temperatures=types,  # type: ignore[arg-type]
        by_options=options,
    )


def _parse_history(data: Mapping[str, Any]) -> HistoryConfig:
    _require_keys(
        data,
        "history",
        required={"primary_view", "allowed_views", "serialization_version", "truncation", "state_token_budget"},
    )
    allowed_raw = data["allowed_views"]
    if not isinstance(allowed_raw, (list, tuple)):
        raise ConfigurationError("invalid_history_policy", "history.allowed_views must be a list")
    return HistoryConfig(
        primary_view=_as_str(data["primary_view"], "history.primary_view"),
        allowed_views=tuple(str(v) for v in allowed_raw),
        serialization_version=_as_str(data["serialization_version"], "history.serialization_version"),
        truncation=_as_str(data["truncation"], "history.truncation"),
        state_token_budget=_as_int(data["state_token_budget"], "history.state_token_budget"),
    )


def _parse_question(data: Mapping[str, Any]) -> QuestionSpec:
    _require_keys(data, "question", required={"question_id", "type", "instructions", "criteria"})
    question_id = _as_str(data["question_id"], "question.question_id")
    question_type = _as_str(data["type"], "question.type")
    instructions = data["instructions"]
    if not isinstance(instructions, str):
        raise ConfigurationError("invalid_question", "question.instructions must be a string")
    criteria = data["criteria"]
    if not isinstance(criteria, Mapping):
        raise ConfigurationError("invalid_options", "question.criteria must be a mapping")
    try:
        return QuestionSpec.from_mapping(question_id, instructions, criteria, question_type)
    except QuestionValidationError as exc:
        raise ConfigurationError(exc.reason, exc.message) from exc


def config_from_dict(data: Mapping[str, Any], *, source_path: str | None = None, config_dir: Path | None = None) -> LayaConfig:
    data = _require_mapping(data, "config")
    _require_keys(
        data,
        "config",
        required={
            "schema_version",
            "backend",
            "device",
            "precision",
            "max_seq_len",
            "question",
            "model",
            "temperature",
            "history",
            "error_policy",
            "logging",
        },
        optional={"threshold", "expected_question_sha256"},
    )
    threshold_raw = data.get("threshold")
    threshold: ThresholdConfigRef | None = None
    if threshold_raw is not None:
        threshold_map = _require_mapping(threshold_raw, "threshold")
        _require_keys(threshold_map, "threshold", required={"artifact_path"}, optional={"expected_sha256"})
        artifact_path = _as_str(threshold_map["artifact_path"], "threshold.artifact_path")
        if not Path(artifact_path).is_absolute() and config_dir is not None:
            artifact_path = str((config_dir / artifact_path).resolve())
        expected = threshold_map.get("expected_sha256")
        if expected is not None:
            expected = _hash_ok(expected, "threshold.expected_sha256")
        threshold = ThresholdConfigRef(artifact_path=artifact_path, expected_sha256=expected)

    error_map = _require_mapping(data["error_policy"], "error_policy")
    _require_keys(error_map, "error_policy", required={"on_error", "fallback_block_cause"})
    logging_map = _require_mapping(data["logging"], "logging")
    _require_keys(logging_map, "logging", required={"level"}, optional={"jsonl_path", "record_text"})
    jsonl_path = logging_map.get("jsonl_path")
    if jsonl_path is not None:
        jsonl_path = _as_str(jsonl_path, "logging.jsonl_path")
        if not Path(jsonl_path).is_absolute() and config_dir is not None:
            jsonl_path = str((config_dir / jsonl_path).resolve())
    config = LayaConfig(
        schema_version=_as_str(data["schema_version"], "schema_version"),
        backend=_as_str(data["backend"], "backend"),
        model=_parse_model(_require_mapping(data["model"], "model")),
        device=_as_str(data["device"], "device"),
        precision=_as_str(data["precision"], "precision"),
        max_seq_len=_as_int(data["max_seq_len"], "max_seq_len"),
        question=_parse_question(_require_mapping(data["question"], "question")),
        temperature=_parse_temperature(_require_mapping(data["temperature"], "temperature")),
        history=_parse_history(_require_mapping(data["history"], "history")),
        error_policy=ErrorPolicyConfig(
            on_error=_as_str(error_map["on_error"], "error_policy.on_error"),
            fallback_block_cause=_as_str(error_map["fallback_block_cause"], "error_policy.fallback_block_cause"),
        ),
        logging=LoggingConfig(
            level=_as_str(logging_map["level"], "logging.level"),
            jsonl_path=jsonl_path,
            record_text=_as_bool(logging_map.get("record_text", True), "logging.record_text"),
        ),
        threshold=threshold,
        expected_question_sha256=(
            None
            if data.get("expected_question_sha256") is None
            else _hash_ok(data["expected_question_sha256"], "expected_question_sha256")
        ),
        source_path=source_path,
    )
    return validate_config(config)


def load_config(path: str | Path) -> LayaConfig:
    """Load and validate a YAML configuration file (no model access)."""
    config_path = Path(path)
    try:
        import yaml  # lazy import; PyYAML is a project requirement
    except ImportError as exc:  # pragma: no cover - environment guard
        raise ConfigurationError("missing_dependency", "PyYAML is required to load YAML configuration") from exc
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError("config_unreadable", f"cannot read config {config_path}: {exc}") from exc
    try:
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ConfigurationError("config_invalid_yaml", f"invalid YAML in {config_path}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise ConfigurationError("invalid_config", "config root must be a mapping")
    return config_from_dict(data, source_path=str(config_path.resolve()), config_dir=config_path.resolve().parent)


def config_to_dict(config: LayaConfig) -> dict[str, Any]:
    return to_jsonable(config.identity_dict())