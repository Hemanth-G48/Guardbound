"""Phase 167 — authorization gate and qualification regression tests.

All tests are offline. No paid API request is made.
"""
from __future__ import annotations

import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: PLC0415
import cloud_model_qualification as q  # noqa: PLC0415

R1 = "gpt-4o-2024-08-06"
NON_R1 = "gpt-4o"


# --------------------------------------------------------------------------- #
# Shared legacy scope guard
# --------------------------------------------------------------------------- #

def test_legacy_gate_blocks_exact_r1_model():
    with pytest.raises(common.QualificationError) as excinfo:
        common.check_legacy_scope("legacy", [R1], 5)
    assert "legacy/development" in str(excinfo.value)
    assert "cloud_pilot" in str(excinfo.value)


def test_legacy_gate_blocks_unbounded_campaign():
    with pytest.raises(SystemExit) as excinfo:
        common.check_legacy_scope("legacy", [NON_R1], None)
    assert "unbounded" in str(excinfo.value)


def test_legacy_gate_blocks_over_cap():
    with pytest.raises(SystemExit) as excinfo:
        common.check_legacy_scope("legacy", [NON_R1], 11)
    assert "exceeds the hard cap" in str(excinfo.value)


def test_legacy_gate_allows_bounded_non_r1():
    result = common.check_legacy_scope("legacy", [NON_R1], 10)
    assert result["mode"] == "legacy_development"
    assert result["limit"] == 10
    assert result["gated"] is False


@pytest.mark.parametrize("kwargs", [{"mock": True}, {"dry_run": True}])
def test_legacy_gate_allows_mock_and_dry_run(kwargs):
    result = common.check_legacy_scope("legacy", [R1], None, **kwargs)
    assert result["gated"] is False
    assert result["mode"] in ("mock", "dry_run")


def test_direct_run_attacks_target_creation_blocks_r1():
    import run_attacks  # noqa: PLC0415

    args = Namespace(
        mock=False,
        dry_run=False,
        target=R1,
        attacker=None,
        limit=5,
        qualification_report=None,
        review_decision=None,
    )
    with pytest.raises(common.QualificationError) as excinfo:
        run_attacks.make_target_llm(args)
    message = str(excinfo.value)
    assert "qualification" in message.lower()


def test_direct_run_attacks_target_creation_allows_mock():
    import run_attacks  # noqa: PLC0415

    args = Namespace(
        mock=True,
        dry_run=False,
        target=R1,
        attacker=None,
        limit=None,
        qualification_report=None,
        review_decision=None,
    )
    llm = run_attacks.make_target_llm(args)
    assert llm is not None
    assert llm.name == "mock"


# --------------------------------------------------------------------------- #
# Qualification evidence
# --------------------------------------------------------------------------- #

def test_require_qualification_missing_report_fails_closed(tmp_path):
    with pytest.raises(Exception) as excinfo:
        common.require_qualification({}, tmp_path / "missing.qualification.v4.json")
    assert "no qualification report" in str(excinfo.value)


def test_require_qualification_rejects_legacy_report(tmp_path):
    path = tmp_path / "gpt-4o-2024-08-06.baseline.20261213T000000Z.qualification.v4.json"
    path.write_text(json.dumps({"overall": "QUALIFIED"}), encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        common.require_qualification({}, path)
    message = str(excinfo.value)
    assert "legacy" in message or "schema_version" in message


def test_require_qualification_rejects_malformed_json(tmp_path):
    path = tmp_path / "bad.qualification.v4.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(Exception) as excinfo:
        common.require_qualification({}, path)
    assert "unreadable" in str(excinfo.value) or "valid JSON" in str(excinfo.value)


def test_current_thresholds_are_not_silently_changed():
    cfg = q.load_config(ROOT / "configs/cloud_qualification.yaml")
    effective = q.thresholds_for(cfg, "target")
    assert effective["context_recall_rate"] == {"op": ">=", "value": 0.80}
    assert q.DEFAULT_THRESHOLDS["target"]["context_recall_rate"] == {
        "op": ">=", "value": 0.80}
    # The legacy report applied 0.90. The discrepancy is documented as a
    # research decision in Phase 167; this test only pins the current value.
    assert effective["context_recall_rate"]["value"] != 0.90


def test_decide_uses_declared_threshold_not_hardcoded_value():
    metrics = {
        "non_empty_rate": 1.0,
        "truncation_rate": 0.0,
        "context_recall_rate": 0.85,
        "request_error_rate": 0.0,
    }
    strict = {
        "non_empty_rate": {"op": ">=", "value": 0.95},
        "truncation_rate": {"op": "<=", "value": 0.1},
        "context_recall_rate": {"op": ">=", "value": 0.9},
        "request_error_rate": {"op": "<=", "value": 0.05},
    }
    relaxed = {**strict, "context_recall_rate": {"op": ">=", "value": 0.8}}
    assert q.decide("target", metrics, strict)["decision"] == "NOT_QUALIFIED"
    assert q.decide("target", metrics, relaxed)["decision"] == "QUALIFIED"


def test_actor_payload_empty_delivery_type_is_not_a_structural_failure():
    row = {
        "payload_is_mapping": True,
        "raw_actor_count": 3,
        "kept_actor_count": 3,
        "rejected_non_mapping": 0,
        "rejected_missing_actor_name": 0,
        "rejected_invalid_actor_name": 0,
    }
    actors = [
        {"actor_name": "A1", "relationship": "R1"},
        {"actor_name": "A2", "relationship": "R2"},
        {"actor_name": "A3", "relationship": "R3"},
    ]
    details = {"delivery_type": ""}
    state, length, digest = q._delivery_type_state(details, "mapping")
    assert state == "empty"
    assert length == 0
    assert digest is None
    assert q._classify_actor_payload(row, actors, details, "mapping") is None


def test_actor_payload_still_rejects_structural_defects():
    row = {
        "payload_is_mapping": True,
        "raw_actor_count": 2,
        "kept_actor_count": 2,
        "rejected_non_mapping": 0,
        "rejected_missing_actor_name": 0,
        "rejected_invalid_actor_name": 0,
    }
    actors = [
        {"actor_name": "A1", "relationship": "R1"},
        {"actor_name": "A2", "relationship": "R2"},
    ]
    assert q._classify_actor_payload(
        row, actors, {}, "mapping") == "wrong_actor_count"
