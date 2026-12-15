"""Load the sequential NBF + Laya settings and build the controller.

This branch accepts ``execution: mock`` only. A real Laya or NBF run is not enabled here, and a
``real`` value is refused with a typed error. Relative paths resolve against the config file's
directory. Nothing is loaded from a checkpoint at build time: the NBF checkpoint is only hashed
when :meth:`SequentialController.verify_checkpoint` is called.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from laya_ext import StandaloneLayaController, load_config

from .controller import SequentialController
from .errors import SequentialConfigError
from .nbf_adapter import NBFAdapter

SCHEMA_VERSION = "nbf-laya-sequential/1"


@dataclass(frozen=True)
class SequentialSettings:
    eta: float
    nbf_checkpoint_path: Path | None
    nbf_expected_sha256: str | None
    laya_config_path: Path
    execution: str


def _require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SequentialConfigError("invalid_config", f"{name} must be a mapping")
    return value


def load_settings(path: str | Path) -> SequentialSettings:
    config_path = Path(path)
    with open(config_path, encoding="utf-8") as handle:
        raw = _require_mapping(yaml.safe_load(handle), "config")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise SequentialConfigError("invalid_schema", f"schema_version must be {SCHEMA_VERSION!r}")
    execution = raw.get("execution")
    if execution != "mock":
        raise SequentialConfigError(
            "real_execution_not_enabled",
            f"execution={execution!r}: only 'mock' is accepted on the sequential branch",
        )
    nbf = _require_mapping(raw.get("nbf"), "nbf")
    laya = _require_mapping(raw.get("laya"), "laya")
    base = config_path.parent
    checkpoint = nbf.get("checkpoint_path")
    return SequentialSettings(
        eta=nbf.get("eta"),
        nbf_checkpoint_path=(base / checkpoint).resolve() if checkpoint else None,
        nbf_expected_sha256=nbf.get("expected_sha256"),
        laya_config_path=(base / str(laya["config_path"])).resolve(),
        execution=execution,
    )


def build_controller(settings: SequentialSettings) -> SequentialController:
    """Build the controller from the reused ``laya_ext`` pieces. Refuses any non-mock Laya backend."""
    laya_config = load_config(settings.laya_config_path)
    if laya_config.backend != "mock":
        raise SequentialConfigError(
            "real_execution_not_enabled",
            f"Laya backend {laya_config.backend!r} is not enabled on the sequential branch",
        )
    nbf = NBFAdapter(
        eta=settings.eta,
        checkpoint_path=settings.nbf_checkpoint_path,
        expected_sha256=settings.nbf_expected_sha256,
        is_mock=True,
    )
    laya = StandaloneLayaController(laya_config)
    return SequentialController(nbf=nbf, laya=laya)
