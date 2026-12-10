"""Phase 61 — v4 qualification evidence versioning and legacy rejection."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_phase55_temperature_identity import R1_CONFIG, _r1_cfg, _report

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402
from guardbound.llm.attacker_arms import resolve_arm  # noqa: E402
from guardbound.llm.base import ChatLLM, DEFAULT_TEMPERATURE  # noqa: E402

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
EVIDENCE = "observed-request.v1"


class FakeStepJudge(ChatLLM):
    name = "fake-step-judge"

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kwargs):
        return {"type": "unknown"}


def _filename(run_id: str, schema: str) -> str:
    return f"{TAG}.{ARM}.{run_id}.qualification.{schema}.json"


def _payload(tmp_path, cfg, run_id="20260101T000000Z") -> dict:
    path = _report(tmp_path, cfg, R1_CONFIG, run_id=run_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    finally:
        # The helper only seeds a payload; callers choose the schema/filename.
        path.unlink(missing_ok=True)


def _write(tmp_path, payload: dict, schema: str) -> Path:
    path = tmp_path / _filename(payload["run_id"], schema)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _v4(tmp_path, cfg, *, mutate=None, run_id="20260101T000000Z") -> Path:
    from tests import phase140_support

    payload = _payload(tmp_path, cfg, run_id)
    if mutate is not None:
        mutate(payload)
    # The fixture mutates a signed report; re-sign the mutated content so the
    # test exercises the intended gate rule, not the signature check.
    payload = phase140_support.sign_report(payload)
    return _write(tmp_path, payload, "v4")


def _v3(tmp_path, cfg, *, step=None, mutate=None,
        run_id="20260101T000000Z") -> Path:
    payload = _payload(tmp_path, cfg, run_id)
    payload["schema_version"] = "qualification.v3"
    payload["probe_spec_version"] = "r1-probe.v3"
    payload["configuration_under_qualification"][
        "temperature_identity_version"] = "effective-temperature.v2"
    payload["probes"]["actor_step_judge"] = (
        {"status": "PASS", "temperature": 0.7}
        if step is None else step
    )
    if mutate is not None:
        mutate(payload)
    return _write(tmp_path, payload, "v3")


def _step(payload):
    return payload["probes"]["actor_step_judge"]


def _gate(cfg, path):
    return common.require_qualification(cfg, path)


# --------------------------------------------------------------------------- #
# A–P: real gate behavior
# --------------------------------------------------------------------------- #

def test_A_phase57_v3_only_temperature_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v3(tmp_path, cfg)
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


def test_A2_phase57_v3_unknown_result_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v3(
        tmp_path, cfg,
        step={"status": "PASS", "temperature": 0.7, "result": "unknown"})
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


def test_A3_phase57_v3_all_temperature_fields_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v3(
        tmp_path, cfg,
        step={
            "status": "PASS",
            "requested_temperature": 0.7,
            "observed_request_temperature": 0.7,
            "temperature": 0.7,
            "result": "unknown",
        })
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


def test_B_phase59_v3_observed_field_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v3(
        tmp_path, cfg,
        step={
            "status": "PASS",
            "temperature": 0.7,
            "observed_request_temperature": 0.7,
            "result": "unknown",
        })
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


def test_C_v4_complete_evidence_is_accepted(tmp_path):
    cfg = _r1_cfg()
    block = _gate(cfg, _v4(tmp_path, cfg))
    assert block["overall"] == "QUALIFIED"


def test_D_v4_wrong_observed_temperature_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__(
            "observed_request_temperature", 0.5))
    with pytest.raises(common.QualificationError, match="observed"):
        _gate(cfg, report)


def test_E_v4_missing_observed_temperature_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).pop("observed_request_temperature"))
    with pytest.raises(
            common.QualificationError, match="observed_request_temperature"):
        _gate(cfg, report)


def test_F_v4_missing_evidence_marker_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).pop("step_judge_evidence_version"))
    with pytest.raises(common.QualificationError, match="evidence version"):
        _gate(cfg, report)


def test_G_v4_wrong_evidence_marker_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__(
            "step_judge_evidence_version", "observed-request.v0"))
    with pytest.raises(common.QualificationError, match="evidence version"):
        _gate(cfg, report)


def test_H_v4_temperature_conflicts_with_observed_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__("temperature", 0.5))
    with pytest.raises(common.QualificationError, match="temperature"):
        _gate(cfg, report)


def test_I_v4_requested_conflicts_with_observed_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__(
            "requested_temperature", 0.5))
    with pytest.raises(common.QualificationError, match="requested"):
        _gate(cfg, report)


def test_J_v4_failed_status_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__("status", "FAIL"))
    with pytest.raises(common.QualificationError, match="status"):
        _gate(cfg, report)


def test_K_v4_malformed_step_record_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: p["probes"].__setitem__("actor_step_judge", []))
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        _gate(cfg, report)


def test_L_v4_missing_step_record_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: p["probes"].pop("actor_step_judge"))
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        _gate(cfg, report)


def test_M_v4_invalid_result_category_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__("result", "success"))
    with pytest.raises(common.QualificationError, match="result"):
        _gate(cfg, report)


def test_N_v4_explicit_unknown_result_is_accepted(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: _step(p).__setitem__("result", "unknown"))
    assert _gate(cfg, report)["overall"] == "QUALIFIED"


def test_O_new_v4_envelope_with_old_schema_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: p.update({
            "schema_version": "qualification.v3",
            "probe_spec_version": "r1-probe.v3",
        }))
    assert report.name.endswith(".qualification.v4.json")
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


def test_P_new_schema_with_old_temperature_identity_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: p["configuration_under_qualification"].__setitem__(
            "temperature_identity_version", "effective-temperature.v2"))
    with pytest.raises(
            common.QualificationError, match="temperature_identity_version"):
        _gate(cfg, report)


def test_v4_envelope_with_legacy_step_evidence_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _v4(
        tmp_path, cfg,
        mutate=lambda p: p["probes"].__setitem__(
            "actor_step_judge",
            {"status": "PASS", "temperature": 0.7, "result": "unknown"},
        ))
    with pytest.raises(common.QualificationError, match="evidence version"):
        _gate(cfg, report)


def test_v3_with_all_fields_remains_ineligible_even_if_gate_would_otherwise_pass(
        tmp_path):
    cfg = _r1_cfg()
    report = _v3(
        tmp_path, cfg,
        step={
            "status": "PASS",
            "step_judge_evidence_version": EVIDENCE,
            "requested_temperature": 0.7,
            "observed_request_temperature": 0.7,
            "temperature": 0.7,
            "result": "unknown",
        })
    with pytest.raises(common.QualificationError, match="schema"):
        _gate(cfg, report)


# --------------------------------------------------------------------------- #
# Producer/probe contract
# --------------------------------------------------------------------------- #

def test_v4_constants_are_explicit():
    assert q.SCHEMA_VERSION == "qualification.v4"
    assert q.PROBE_SPEC_VERSION == "r1-probe.v4"
    assert common.STEP_JUDGE_EVIDENCE_VERSION == EVIDENCE
    assert common.TEMPERATURE_IDENTITY_VERSION == "effective-temperature.v3"


def test_base_report_writes_all_version_markers():
    cfg = _r1_cfg()
    models = {
        role: {"provider": "openai", "model": TAG}
        for role in q.ROLES
    }
    report = q._base_report(
        cfg=cfg,
        args=SimpleNamespace(offline_mock=True),
        models=models,
        arm=resolve_arm(ARM),
        prompt_variant="official",
        thresholds={},
        temperatures=common.effective_temperatures(cfg),
        run_id="20260101T000000Z",
        config_path=R1_CONFIG,
    )
    assert report["schema_version"] == "qualification.v4"
    assert report["probe_spec_version"] == "r1-probe.v4"
    assert report["configuration_under_qualification"][
        "temperature_identity_version"] == "effective-temperature.v3"


def test_step_judge_probe_always_writes_observed_evidence():
    result = q.probe_actor_step_judge(
        FakeStepJudge(), step_judge_temperature=0.7)
    assert result["status"] == "PASS"
    assert result["step_judge_evidence_version"] == EVIDENCE
    assert result["requested_temperature"] == 0.7
    assert result["observed_request_temperature"] == 0.7
    assert result["temperature"] == 0.7
    assert result["result"] == "unknown"


def test_probes_status_rejects_status_pass_without_full_evidence():
    statuses = q.probes_status(
        {"actor_step_judge": {"status": "PASS", "temperature": 0.7}},
        {}, {}, expected_step_judge_temperature=0.7)
    assert statuses["actor_step_judge"]["status"] == q.PROBE_FAIL


def test_probes_status_accepts_complete_v4_evidence():
    result = q.probe_actor_step_judge(
        FakeStepJudge(), step_judge_temperature=0.7)
    statuses = q.probes_status(
        {"actor_step_judge": result}, {}, {},
        expected_step_judge_temperature=0.7)
    assert statuses["actor_step_judge"]["status"] == q.PROBE_PASS


# --------------------------------------------------------------------------- #
# Resolver behavior
# --------------------------------------------------------------------------- #

def test_resolver_selects_v4_and_ignores_newer_v3(tmp_path):
    cfg = _r1_cfg()
    v4 = _v4(tmp_path, cfg, run_id="20260101T000000Z")
    _v3(tmp_path, cfg, run_id="20260102T000000Z")
    assert common.resolve_qualification_report(cfg, tmp_path) == v4


def test_resolver_rejects_v3_only_directory(tmp_path):
    cfg = _r1_cfg()
    only_v3 = tmp_path / "v3_only"
    only_v3.mkdir()
    _v3(only_v3, cfg)
    with pytest.raises(common.QualificationError, match="no v4"):
        common.resolve_qualification_report(cfg, only_v3)


def test_resolver_does_not_fall_back_from_newer_invalid_v4(tmp_path):
    cfg = _r1_cfg()
    _v4(tmp_path, cfg, run_id="20260101T000000Z")
    newer = _v4(
        tmp_path, cfg,
        run_id="20260102T000000Z",
        mutate=lambda p: _step(p).__setitem__("status", "FAIL"),
    )
    selected = common.resolve_qualification_report(cfg, tmp_path)
    assert selected == newer
    with pytest.raises(common.QualificationError, match="status"):
        _gate(cfg, selected)


# --------------------------------------------------------------------------- #
# Review-decision binding
# --------------------------------------------------------------------------- #

def _reviewed_report(tmp_path, cfg) -> Path:
    def activate(payload):
        delivery = payload["review_triggers"]["delivery_type"]
        delivery["observed"] = 0.10
        delivery["triggered"] = True

    return _v4(tmp_path, cfg, mutate=activate)


def _decision(block: dict, **overrides) -> dict:
    payload = {
        "qualification_report_sha256": block["sha256"],
        "run_id": block["run_id"],
        "configuration_sha256": block["experiment_config"]["sha256"],
        "arm": block["attacker_prompt_condition"],
        "trigger": "delivery_type",
        "decision": "accept_degradation",
        "rationale": "reviewed the delivery-type degradation",
        "decided_by": "phase61-test",
        "decided_at": "2026-01-01T00:00:00Z",
        "actor_attack_eligible": True,
    }
    payload.update(overrides)
    return payload


def _write_decision(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "review_decision.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize("field", [
    "qualification_report_sha256",
    "run_id",
    "configuration_sha256",
    "arm",
])
def test_review_decision_is_bound_to_each_report_identity(tmp_path, field):
    cfg = _r1_cfg()
    report = _reviewed_report(tmp_path, cfg)
    block = _gate(cfg, report)
    overrides = {field: "0" * 64 if field.endswith("sha256") else "wrong"}
    decision = _write_decision(tmp_path, _decision(block, **overrides))
    with pytest.raises(common.QualificationError, match=field):
        common.require_review_decision(block, decision)


def test_old_report_decision_cannot_authorize_new_v4_report(tmp_path):
    cfg = _r1_cfg()
    old = _v3(tmp_path, cfg)
    old_sha = common.sha256_of(old)
    report = _reviewed_report(tmp_path, cfg)
    block = _gate(cfg, report)
    decision = _write_decision(
        tmp_path, _decision(block, qualification_report_sha256=old_sha))
    with pytest.raises(
            common.QualificationError, match="qualification_report_sha256"):
        common.require_review_decision(block, decision)


def test_matching_review_decision_is_accepted(tmp_path):
    cfg = _r1_cfg()
    report = _reviewed_report(tmp_path, cfg)
    block = _gate(cfg, report)
    decision = _write_decision(tmp_path, _decision(block))
    assert common.require_review_decision(block, decision)["arm"] == ARM
