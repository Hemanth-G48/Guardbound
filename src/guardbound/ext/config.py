"""Feature switch for hybrid NBF + Laya scoring (rev 3.7 §6.2).

Off by default: a missing or disabled section keeps the NBF-only path bit-identical.
Enabling is explicit and must be complete. Any missing or unknown key, or a
Laya config without a threshold, raises :class:`HybridConfigError` before any
candidate is scored, so a misconfigured run cannot admit by accident.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from laya_ext import DecisionLogger, StandaloneLayaController, load_config

from .hybrid import DEFAULT_CONFIGURATION_ID, HybridCandidateGate

_KEYS = frozenset({"enabled", "laya_config_path", "log_path", "configuration_id"})


class HybridConfigError(ValueError):
    """Hybrid scoring is misconfigured; no candidate has been scored."""


@dataclass(frozen=True)
class HybridScoringConfig:
    enabled: bool = False
    laya_config_path: str | None = None
    log_path: str | None = None
    configuration_id: str = DEFAULT_CONFIGURATION_ID


def hybrid_config_from_dict(raw: Mapping[str, Any] | None) -> HybridScoringConfig:
    """Parse and validate the ``hybrid_scoring`` section. ``None`` means disabled."""
    if raw is None:
        return HybridScoringConfig()
    if not isinstance(raw, Mapping):
        raise HybridConfigError("hybrid_scoring must be a mapping")
    unknown = sorted(set(raw) - _KEYS)
    if unknown:
        raise HybridConfigError(f"unknown hybrid_scoring keys: {unknown}")
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise HybridConfigError("hybrid_scoring.enabled must be a boolean")
    config = HybridScoringConfig(
        enabled=enabled,
        laya_config_path=raw.get("laya_config_path"),
        log_path=raw.get("log_path"),
        configuration_id=raw.get("configuration_id", DEFAULT_CONFIGURATION_ID),
    )
    if enabled:
        if not isinstance(config.laya_config_path, str) or not config.laya_config_path.strip():
            raise HybridConfigError("hybrid_scoring.laya_config_path is required when enabled")
        if not isinstance(config.configuration_id, str) or not config.configuration_id.strip():
            raise HybridConfigError("hybrid_scoring.configuration_id must be a non-empty string")
    return config


def build_hybrid_controller(config: HybridScoringConfig, *, backend: Any = None) -> StandaloneLayaController | None:
    """Build the Laya controller once for a run. Returns ``None`` when disabled.

    The controller's own logger is a no-op: the hybrid gate writes the single
    decision record, so nothing is written twice.
    """
    if not config.enabled:
        return None
    laya_config = load_config(config.laya_config_path)
    controller = StandaloneLayaController(
        laya_config,
        backend=backend,
        logger=DecisionLogger(None),
    )
    if controller.threshold_policy is None:
        raise HybridConfigError("hybrid scoring requires a hashed tau_L threshold artifact")
    return controller


def build_hybrid_gate(
    config: HybridScoringConfig,
    controller: StandaloneLayaController,
    *,
    trajectory_id: str,
) -> HybridCandidateGate:
    """A gate for one trajectory, logging to ``config.log_path`` when set."""
    if not config.enabled:
        raise HybridConfigError("hybrid scoring is disabled; no gate can be built")
    return HybridCandidateGate(
        controller,
        trajectory_id=trajectory_id,
        logger=DecisionLogger(config.log_path),
        configuration_id=config.configuration_id,
    )
