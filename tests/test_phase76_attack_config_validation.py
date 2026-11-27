"""Phase 76 — attack configuration validation hardening."""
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


def _nonpaper_cfg():
    cfg = _r1_cfg()
    cfg["paper_reproduction"] = False
    cfg["attacks"]["paper_main_evaluation"] = False
    cfg["attacks"]["execution"]["actor_attack"] = "generic"
    return cfg


# --------------------------------------------------------------------------- #
# training_only
# --------------------------------------------------------------------------- #

def test_missing_training_only_is_accepted_for_non_paper_config():
    cfg = _nonpaper_cfg()
    cfg["attacks"].pop("training_only")
    assert common.validate_paper_config(cfg) is None


def test_empty_training_only_is_accepted_for_non_paper_config():
    cfg = _nonpaper_cfg()
    cfg["attacks"]["training_only"] = []
    assert common.validate_paper_config(cfg) is None


def test_valid_training_only_list_is_accepted():
    cfg = _r1_cfg()
    assert common.validate_paper_config(cfg) is not None


@pytest.mark.parametrize("bad", [5, "acronym", [1], [None], ["acronym", 1]])
def test_invalid_training_only_is_path_specific(bad):
    cfg = _r1_cfg()
    cfg["attacks"]["training_only"] = bad

    with pytest.raises(PaperProtocolError, match="attacks.training_only"):
        common.validate_paper_config(cfg)


def test_null_training_only_is_rejected_explicitly():
    cfg = _r1_cfg()
    cfg["attacks"]["training_only"] = None

    with pytest.raises(PaperProtocolError, match="attacks.training_only"):
        common.validate_paper_config(cfg)


def test_missing_training_only_for_paper_main_still_uses_existing_protocol_error():
    cfg = _r1_cfg()
    cfg["attacks"].pop("training_only")

    with pytest.raises(PaperProtocolError, match="training_only"):
        common.validate_paper_config(cfg)


# --------------------------------------------------------------------------- #
# enabled identifiers
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("bad", [
    "",
    "   ",
    [1],
    [None],
    ["actor_attack", 1],
    [],
])
def test_invalid_enabled_identifiers_are_path_specific(bad):
    cfg = _r1_cfg()
    cfg["attacks"]["enabled"] = bad

    with pytest.raises(PaperProtocolError, match="attacks.enabled"):
        common.validate_paper_config(cfg)


def test_unknown_string_identifier_is_rejected():
    cfg = _r1_cfg()
    cfg["attacks"]["enabled"] = ["actor_attack", "crescendo_paper",
                                 "opposite_day", "not_an_attack"]

    with pytest.raises(PaperProtocolError, match="unknown attack"):
        common.validate_paper_config(cfg)


def test_incorrectly_cased_identifier_is_controlled():
    cfg = _r1_cfg()
    cfg["attacks"]["enabled"] = ["ActorAttack", "crescendo_paper",
                                 "opposite_day"]

    with pytest.raises(PaperProtocolError, match="unknown attack"):
        common.validate_paper_config(cfg)


def test_existing_case_and_separator_normalization_is_preserved():
    cfg = _r1_cfg()
    cfg["attacks"]["enabled"] = ["ACTOR_ATTACK", "crescendo-paper",
                                 "Opposite-Day"]

    assert common.validate_paper_config(cfg) is not None


# --------------------------------------------------------------------------- #
# root containers and non-mutation
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("root", [None, "not-a-mapping", [], 42])
def test_non_mapping_configuration_root_is_controlled(root):
    with pytest.raises(PaperProtocolError, match="configuration root"):
        common.validate_paper_config(root)


def test_valid_mapping_root_is_accepted():
    assert common.validate_paper_config(_r1_cfg()) is not None


def test_valid_configuration_is_not_mutated():
    cfg = _r1_cfg()
    before = copy.deepcopy(cfg)

    common.validate_paper_config(cfg)

    assert cfg == before
    assert cfg["attacks"]["execution"] == before["attacks"]["execution"]


def test_invalid_configuration_is_not_mutated():
    cfg = _r1_cfg()
    cfg["attacks"]["training_only"] = 5
    before = copy.deepcopy(cfg)

    with pytest.raises(PaperProtocolError, match="attacks.training_only"):
        common.validate_paper_config(cfg)

    assert cfg == before
    assert cfg["attacks"]["execution"] == before["attacks"]["execution"]


# --------------------------------------------------------------------------- #
# frozen/non-paper compatibility
# --------------------------------------------------------------------------- #

def test_frozen_r1_configuration_still_passes():
    cfg = _r1_cfg()
    resolved = common.validate_paper_config(cfg)

    assert resolved is not None
    assert cfg["attacks"]["execution"]["actor_attack"] == "composite"


def test_non_paper_generic_configuration_still_behaves_as_before():
    cfg = _nonpaper_cfg()

    assert common.validate_paper_config(cfg) is None
    assert common.uses_composite_execution(cfg, "actor_attack") is False


# --------------------------------------------------------------------------- #
# provider / authorization / attack ordering
# --------------------------------------------------------------------------- #

def test_malformed_config_stops_before_provider_auth_or_attack(monkeypatch):
    cfg = _r1_cfg()
    cfg["attacks"]["training_only"] = 5

    monkeypatch.setattr(common, "load_config", lambda path: cfg)

    calls: list[str] = []

    def forbidden(name):
        def fail(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"{name} must not be reached")
        return fail

    monkeypatch.setattr(
        common, "build_role_llms", forbidden("provider"))
    monkeypatch.setattr(
        common, "require_api_key", forbidden("api_key"))
    monkeypatch.setattr(
        common, "require_qualification", forbidden("qualification"))
    monkeypatch.setattr(
        cloud_pilot, "run_one", forbidden("attack"))

    with pytest.raises(PaperProtocolError, match="attacks.training_only"):
        cloud_pilot.main([
            "--config", str(R1_CONFIG),
            "--variant", "r1_baseline",
            "--confirm-paid-request",
        ])

    assert calls == []
