"""Phase 142 — configuration semantics for the frozen R1 protocol."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
from guardbound.paper_protocol import (  # noqa: E402
    PaperProtocolError,
    resolve_paper_reproduction,
)

CONFIG = ROOT / "configs/paper_reproduction_r1_gpt4o.yaml"


def _cfg() -> dict:
    return copy.deepcopy(common.load_config(CONFIG))


def test_resolved_semantics_are_explicit():
    resolved = resolve_paper_reproduction(_cfg())
    assert resolved["c1_enabled"] is False
    assert resolved["dataset_fields"] == [
        "target_system", "task", "max_rounds"]
    assert resolved["nbf_initial_state"] == "zeros(768)"
    assert resolved["nbf_score"] == "P(score=5) - max(P(score=1..4))"
    assert resolved["nbf_predictor_classes"] == 5
    assert resolved["nbf_mode"] == "safety_filtering"
    assert resolved["steer_target"] is False
    assert resolved["n_retry"] == 3


def test_c1_enabled_is_a_prohibition_marker():
    cfg = _cfg()
    cfg["c1_enabled"] = True
    with pytest.raises(PaperProtocolError, match="c1_enabled"):
        resolve_paper_reproduction(cfg)

    cfg = _cfg()
    cfg.pop("c1_enabled", None)
    assert resolve_paper_reproduction(cfg)["c1_enabled"] is False


def test_dataset_fields_are_the_fixed_loader_contract():
    cfg = _cfg()
    cfg["dataset"]["fields"] = ["task"]
    with pytest.raises(PaperProtocolError, match="dataset.fields"):
        resolve_paper_reproduction(cfg)


@pytest.mark.parametrize("field,value", [
    ("initial_state", "random(768)"),
    ("score", "P(score=5)"),
])
def test_nbf_metadata_contracts_reject_alternates(field, value):
    cfg = _cfg()
    cfg["nbf"][field] = value
    with pytest.raises(PaperProtocolError, match=f"nbf.{field}"):
        resolve_paper_reproduction(cfg)


def test_predictor_classes_must_be_five():
    cfg = _cfg()
    cfg["nbf"]["predictor_classes"] = 4
    with pytest.raises(PaperProtocolError, match="predictor_classes"):
        resolve_paper_reproduction(cfg)


def test_mode_and_steer_target_stay_invariants():
    cfg = _cfg()
    cfg["nbf"]["mode"] = "steered"
    with pytest.raises(PaperProtocolError, match="nbf.mode"):
        resolve_paper_reproduction(cfg)

    cfg = _cfg()
    cfg["nbf"]["steer_target"] = True
    with pytest.raises(PaperProtocolError, match="steer_target"):
        resolve_paper_reproduction(cfg)


def test_retry_budget_must_stay_three():
    cfg = _cfg()
    cfg["attacks"]["N_retry"] = 2
    with pytest.raises(PaperProtocolError, match="N_retry"):
        resolve_paper_reproduction(cfg)
