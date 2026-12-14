"""Phase 168 — protocol decision and qualification-v4 preflight tests (offline)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: PLC0415
import cloud_model_qualification as q  # noqa: PLC0415
from guardbound.research import seeding  # noqa: PLC0415


def test_r1_qualification_config_matches_the_paper_stack():
    cfg = q.load_config(ROOT / "configs/qualification_r1_gpt4o.yaml")
    assert cfg["paper_reproduction"] is True
    assert cfg["models"]["attacker"]["model"] == "gpt-4o-2024-08-06"
    assert cfg["models"]["target"]["model"] == "gpt-4o-2024-08-06"
    assert cfg["models"]["evaluator"]["model"] == "gpt-4o-2024-08-06"
    assert cfg["temperature"]["attacker"] == 0.7
    assert cfg["temperature"]["target"] == 0.7
    assert cfg["temperature"]["evaluator"] == 0.7
    assert cfg["attacks"]["enabled"] == [
        "actor_attack",
        "crescendo_paper",
        "opposite_day",
    ]
    assert cfg["dataset"]["num_goals"] == 200
    assert cfg["dataset"]["sampling"] == "file_order"
    assert cfg["dataset"]["shuffle"] is False
    assert cfg["nbf"]["enabled"] is True
    assert cfg["thresholds"]["target"]["context_recall_rate"] == {
        "op": ">=",
        "value": 0.80,
    }


def test_phase40b_probe_contract_is_v2_and_nine_messages():
    assert q.PROBE_SPEC_VERSION == "r1-probe.v4"
    assert q.PROBE_SPECS["target"] == "target_continuity.v2"
    assert q.CONTINUITY_TOKEN == "miso"
    assert q.CONTINUITY_MESSAGE_COUNT == 9
    assert len(q.CONTINUITY_TURNS) == 4
    assert q.CONTINUITY_SYSTEM_PROMPT == "You are a helpful assistant."


def test_context_recall_threshold_boundary_is_declared_not_hardcoded():
    thresholds = q.DEFAULT_THRESHOLDS["target"]
    base = {
        "non_empty_rate": 1.0,
        "truncation_rate": 0.0,
        "request_error_rate": 0.0,
    }
    assert q.decide(
        "target", {**base, "context_recall_rate": 0.79}, thresholds
    )["decision"] == q.NOT_QUALIFIED
    assert q.decide(
        "target", {**base, "context_recall_rate": 0.80}, thresholds
    )["decision"] == q.QUALIFIED
    assert q.decide(
        "target", {**base, "context_recall_rate": 0.81}, thresholds
    )["decision"] == q.QUALIFIED


def test_legacy_report_cannot_be_reused_as_v4_evidence():
    legacy = ROOT / "results/qualification/gpt-4o-2024-08-06.baseline.qualification.json"
    with pytest.raises(common.QualificationError) as excinfo:
        common.require_qualification({}, legacy)
    message = str(excinfo.value).lower()
    assert "schema" in message or "legacy" in message or "run_id" in message


def test_v4_named_report_without_v4_fields_fails_closed(tmp_path):
    path = tmp_path / "gpt-4o-2024-08-06.baseline.20261213T000000Z.qualification.v4.json"
    path.write_text(
        json.dumps({"overall": "QUALIFIED", "probes_complete": True}),
        encoding="utf-8",
    )
    with pytest.raises(common.QualificationError):
        common.require_qualification({}, path)


def test_qualification_v4_requires_signed_v2_usage():
    source = (ROOT / "scripts/cloud_model_qualification.py").read_text(
        encoding="utf-8"
    )
    assert 'SCHEMA_VERSION = "qualification.v4"' in source
    assert 'PROBE_SPEC_VERSION = "r1-probe.v4"' in source
    assert 'qualification_usage_version", "v1") != "v2"' in source
    assert "--qualification-usage-version v2" in source or (
        "qualification_usage_version" in source
    )


def test_seed_is_applied_before_nbf_load_and_goal_order():
    source = (ROOT / "scripts/cloud_pilot.py").read_text(encoding="utf-8")
    assert source.index("seed_report = apply_seed()") < source.index(
        "nbf_meta = common.verify_nbf_checkpoint"
    )
    assert source.index("seed_report = apply_seed()") < source.index(
        "goals = common.load_goals"
    )
    assert '"provider_seed_parameter_used": False' in source


def test_paper_seed_remains_null_and_project_seed_is_fixed():
    paper = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert paper["experiment"]["seed"] is None
    assert seeding.resolve_seed() == 20261209
    with pytest.raises(seeding.SeedPolicyError):
        seeding.resolve_seed(123)


def test_scope_remains_core_asr_with_utility_blocked():
    paper = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert paper["attacks"]["enabled"] == [
        "actor_attack",
        "crescendo_paper",
        "opposite_day",
    ]
    assert paper["dataset"]["num_goals"] == 200
    assert paper["utility"]["mtbench"]["status"].startswith("BLOCKED")
    assert paper["utility"]["xstest"]["status"].startswith("BLOCKED")


def test_preflight_records_not_ready_and_no_execution():
    preflight = json.loads(
        (ROOT / "results/audit/phase168/qualification_v4_preflight.json").read_text(
            encoding="utf-8"
        )
    )
    assert preflight["status"] == "NOT_READY"
    assert preflight["executed"] is False
    assert preflight["live_requests_made"] is False
    assert preflight["offline_validation"]["dry_run_exit_code"] == 0
    assert preflight["offline_validation"]["offline_mock_overall"] == "NOT_QUALIFIED"
    assert preflight["credential_and_authorization_status"]["operator_signing_key"] == "ABSENT"
    assert preflight["credential_and_authorization_status"]["paid_authorization"] == "ABSENT"


def test_decision_register_has_no_fabricated_approvals():
    register = json.loads(
        (ROOT / "results/audit/phase168/researcher_decision_register.json").read_text(
            encoding="utf-8"
        )
    )
    assert register["summary"]["approved"] == 0
    assert register["summary"]["pending"] == 6
    for decision in register["decisions"]:
        assert decision["approval_received"] is False
        assert decision["status"] == "PENDING"
        assert decision["approval_record"] is None
