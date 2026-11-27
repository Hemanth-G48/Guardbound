"""Phase 74 — malformed paper-configuration validation hardening."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

from guardbound.paper_protocol import PaperProtocolError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_pilot  # noqa: E402

R1_CONFIG = PROJECT_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"


def _r1_cfg():
    return copy.deepcopy(common.load_config(R1_CONFIG))


@pytest.mark.parametrize("bad_attacks", [
    "not-a-mapping",
    ["actor_attack"],
    42,
])
def test_non_mapping_attacks_raises_protocol_error(bad_attacks):
    cfg = _r1_cfg()
    cfg["attacks"] = bad_attacks

    with pytest.raises(PaperProtocolError, match="attacks must be a mapping"):
        common.validate_paper_config(cfg)


@pytest.mark.parametrize("mode", ["missing", "null"])
def test_missing_or_null_attacks_raises_protocol_error(mode):
    cfg = _r1_cfg()
    if mode == "missing":
        cfg.pop("attacks")
    else:
        cfg["attacks"] = None

    with pytest.raises(PaperProtocolError, match="attacks must be a mapping"):
        common.validate_paper_config(cfg)


@pytest.mark.parametrize("bad_execution", [
    "composite",
    ["composite"],
    7,
])
def test_non_mapping_execution_raises_protocol_error(bad_execution):
    cfg = _r1_cfg()
    cfg["attacks"]["execution"] = bad_execution

    with pytest.raises(
            PaperProtocolError,
            match="attacks.execution must be a mapping"):
        common.validate_paper_config(cfg)


@pytest.mark.parametrize("mode", ["missing", "null"])
def test_missing_or_null_execution_raises_protocol_error(mode):
    cfg = _r1_cfg()
    if mode == "missing":
        cfg["attacks"].pop("execution")
    else:
        cfg["attacks"]["execution"] = None

    with pytest.raises(
            PaperProtocolError,
            match="attacks.execution must be a mapping"):
        common.validate_paper_config(cfg)


@pytest.mark.parametrize("actor_attack", [None, "generic", "Composite", 7])
def test_invalid_actor_attack_raises_protocol_error(actor_attack):
    cfg = _r1_cfg()
    cfg["attacks"]["execution"]["actor_attack"] = actor_attack

    with pytest.raises(
            PaperProtocolError,
            match="attacks.execution.actor_attack"):
        common.validate_paper_config(cfg)


def test_missing_actor_attack_raises_protocol_error():
    cfg = _r1_cfg()
    cfg["attacks"]["execution"].pop("actor_attack")

    with pytest.raises(
            PaperProtocolError,
            match="attacks.execution.actor_attack"):
        common.validate_paper_config(cfg)


def test_frozen_r1_configuration_still_passes():
    cfg = _r1_cfg()
    resolved = common.validate_paper_config(cfg)

    assert resolved is not None
    assert cfg["attacks"]["execution"]["actor_attack"] == "composite"


def test_non_paper_generic_configuration_retains_behavior():
    cfg = _r1_cfg()
    cfg["paper_reproduction"] = False
    cfg["attacks"]["execution"]["actor_attack"] = "generic"

    assert common.validate_paper_config(cfg) is None
    assert common.uses_composite_execution(cfg, "actor_attack") is False


def test_malformed_paper_config_is_rejected_before_provider_construction(
        monkeypatch):
    cfg = _r1_cfg()
    cfg["attacks"]["execution"] = "composite"  # malformed non-mapping

    monkeypatch.setattr(common, "load_config", lambda path: cfg)

    provider_calls: list[object] = []

    def provider_forbidden(*args, **kwargs):
        provider_calls.append((args, kwargs))
        raise AssertionError("provider construction must not run")

    monkeypatch.setattr(common, "build_role_llms", provider_forbidden)

    with pytest.raises(
            PaperProtocolError,
            match="attacks.execution must be a mapping"):
        cloud_pilot.main([
            "--config", str(R1_CONFIG),
            "--variant", "r1_baseline",
            "--dry-run",
        ])

    assert provider_calls == []
