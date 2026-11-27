"""Phase 63 — producer-side qualification evidence hardening."""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

import pytest

from tests.test_phase55_temperature_identity import R1_CONFIG, _report, _r1_cfg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402
import run_reproduction  # noqa: E402
from guardbound.llm.base import ChatLLM, DEFAULT_TEMPERATURE  # noqa: E402

SINGLE_CONFIG = PROJECT_ROOT / "configs" / "reproduction.yaml"
EXPECTED = 0.7


class FakeStepJudge(ChatLLM):
    name = "phase63-fake-step-judge"

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kwargs):
        return {"type": "unknown"}


def step(**overrides):
    value = {
        "probe": "actor_step_judge",
        "probe_spec": q.PROBE_SPECS["actor_step_judge"],
        "mandatory": True,
        "status": "PASS",
        "step_judge_evidence_version": "observed-request.v1",
        "requested_temperature": EXPECTED,
        "observed_request_temperature": EXPECTED,
        "temperature": EXPECTED,
        "result": "unknown",
    }
    value.update(overrides)
    return value


def statuses_for(value, expected=EXPECTED):
    return q.probes_status(
        {"actor_step_judge": value}, {}, {},
        expected_step_judge_temperature=expected)


def all_decisions(state=q.QUALIFIED):
    return {role: {"decision": state} for role in q.DECISION_ROLES}


def all_statuses(state=q.PROBE_PASS):
    return {name: {"status": state} for name in q.MANDATORY_PROBE_NAMES}


# --------------------------------------------------------------------------- #
# A. Producer temperature matrix
# --------------------------------------------------------------------------- #

TEMPERATURE_VALUES = [
    ("missing", "MISSING"),
    ("none", None),
    ("true", True),
    ("false", False),
    ("string", "0.7"),
    ("nan", float("nan")),
    ("positive_infinity", float("inf")),
    ("negative_infinity", float("-inf")),
    ("below_range", -0.1),
    ("above_range", 2.1),
    ("wrong_r1_0_5", 0.5),
    ("correct_0_7", EXPECTED),
]


@pytest.mark.parametrize("field", [
    "requested_temperature",
    "observed_request_temperature",
    "temperature",
])
@pytest.mark.parametrize("label,value", TEMPERATURE_VALUES)
def test_temperature_matrix_cannot_pass_invalid_evidence(field, label, value):
    record = step()
    if value == "MISSING":
        record.pop(field)
    else:
        record[field] = value

    correct = label == "correct_0_7"
    assert q._step_judge_evidence_complete(record, EXPECTED) is correct

    statuses = statuses_for(record)
    assert statuses["actor_step_judge"]["status"] == (
        q.PROBE_PASS if correct else q.PROBE_FAIL)
    assert q.probes_complete(statuses) is False
    assert q.final_decision(all_decisions(), statuses) != q.QUALIFIED


def test_malformed_status_cannot_pass():
    record = step(status="FAIL")
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_FAIL


def test_expected_temperature_must_match_evidence():
    assert q._step_judge_evidence_complete(
        step(requested_temperature=0.5, observed_request_temperature=0.5,
             temperature=0.5), 0.5) is True
    assert q._step_judge_evidence_complete(
        step(requested_temperature=0.5, observed_request_temperature=0.5,
             temperature=0.5), EXPECTED) is False


# --------------------------------------------------------------------------- #
# B. Non-R1 compatibility
# --------------------------------------------------------------------------- #

def test_non_r1_uses_configured_effective_step_temperature_not_r1_constant():
    cfg = run_reproduction.load_config(str(SINGLE_CONFIG))
    temps = common.effective_temperatures(cfg)
    assert temps["evaluator"] == 0.0
    assert temps["actor_step_judge"] == EXPECTED

    cfg2 = copy.deepcopy(cfg)
    cfg2["actor_step_judge_temperature"] = 0.5
    temps2 = common.effective_temperatures(cfg2)
    assert temps2["evaluator"] == 0.0
    assert temps2["actor_step_judge"] == 0.5

    record = step(
        requested_temperature=0.5,
        observed_request_temperature=0.5,
        temperature=0.5,
    )
    assert q._step_judge_evidence_complete(
        record, temps2["actor_step_judge"]) is True
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(
        record, expected=temps2["actor_step_judge"]
    )["actor_step_judge"]["status"] == q.PROBE_PASS
    assert statuses_for(record, expected=EXPECTED)[
        "actor_step_judge"]["status"] == q.PROBE_FAIL


# --------------------------------------------------------------------------- #
# C. Evidence structure and malformed record types
# --------------------------------------------------------------------------- #

def test_missing_evidence_marker_fails():
    record = step()
    record.pop("step_judge_evidence_version")
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_FAIL


def test_wrong_evidence_marker_fails():
    record = step(step_judge_evidence_version="observed-request.v0")
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_FAIL


@pytest.mark.parametrize("field", [
    "requested_temperature",
    "observed_request_temperature",
    "temperature",
])
def test_each_missing_temperature_field_fails(field):
    record = step()
    record.pop(field)
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_FAIL


def test_invalid_result_category_fails():
    record = step(result="success")
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_FAIL


@pytest.mark.parametrize("record", [
    None,
    [],
    ["not", "a", "mapping"],
    "not-a-mapping",
    1,
    True,
])
def test_present_malformed_record_is_failed_not_unexecuted(record):
    assert q._step_judge_evidence_complete(record, EXPECTED) is False
    statuses = statuses_for(record)
    assert statuses["actor_step_judge"]["status"] == q.PROBE_FAIL
    assert statuses["actor_step_judge"]["status"] != q.PROBE_NOT_EXECUTED
    assert q.probes_complete(statuses) is False
    assert q.final_decision(all_decisions(), statuses) != q.QUALIFIED


def test_absent_record_is_not_executed_and_cannot_pass():
    statuses = q.probes_status({}, {}, {}, expected_step_judge_temperature=EXPECTED)
    assert statuses["actor_step_judge"]["status"] == q.PROBE_NOT_EXECUTED
    assert q.probes_complete(statuses) is False
    assert q.final_decision(all_decisions(), statuses) != q.QUALIFIED


def test_valid_explicit_unknown_is_accepted():
    record = step(result="unknown")
    assert q._step_judge_evidence_complete(record, EXPECTED) is True
    assert statuses_for(record)["actor_step_judge"]["status"] == q.PROBE_PASS


# --------------------------------------------------------------------------- #
# D. Malformed qualification containers
# --------------------------------------------------------------------------- #

CONTAINERS = (
    "probes",
    "configuration_under_qualification",
    "experiment_config",
)
MALFORMED = (
    ("missing", "MISSING"),
    ("null", None),
    ("empty_list", []),
    ("nonempty_list", ["x"]),
    ("string", "x"),
    ("integer", 1),
    ("boolean", True),
)


@pytest.mark.parametrize("container", CONTAINERS)
@pytest.mark.parametrize("label,value", MALFORMED)
def test_malformed_container_raises_qualification_error(
        tmp_path, container, label, value):
    cfg = _r1_cfg()
    case_dir = tmp_path / f"{container}-{label}"
    case_dir.mkdir()
    report = _report(case_dir, cfg, R1_CONFIG)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    if value == "MISSING":
        payload.pop(container)
    else:
        payload[container] = value
    Path(report).write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(common.QualificationError):
        common.require_qualification(cfg, report)


@pytest.mark.parametrize("container", CONTAINERS)
def test_valid_container_mapping_still_passes(tmp_path, container):
    cfg = _r1_cfg()
    case_dir = tmp_path / f"{container}-valid"
    case_dir.mkdir()
    report = _report(case_dir, cfg, R1_CONFIG)
    block = common.require_qualification(cfg, report)
    assert block["overall"] == "QUALIFIED"


# --------------------------------------------------------------------------- #
# E. final_decision contract
# --------------------------------------------------------------------------- #

def test_final_decision_all_roles_present_and_passing():
    assert q.final_decision(
        all_decisions(), all_statuses()) == q.QUALIFIED


def test_final_decision_one_missing_role_is_insufficient():
    decisions = all_decisions()
    decisions.pop("target")
    assert q.final_decision(
        decisions, all_statuses()) == q.INSUFFICIENT_DATA


def test_final_decision_empty_decisions_is_insufficient():
    assert q.final_decision(
        {}, all_statuses()) == q.INSUFFICIENT_DATA


def test_final_decision_one_explicit_failure_is_not_qualified():
    decisions = all_decisions()
    decisions["attacker"] = {"decision": q.NOT_QUALIFIED}
    assert q.final_decision(
        decisions, all_statuses()) == q.NOT_QUALIFIED


def test_final_decision_missing_probe_evidence_is_not_qualified():
    statuses = all_statuses()
    statuses.pop("target")
    assert q.final_decision(
        all_decisions(), statuses) == q.NOT_QUALIFIED


def test_final_decision_incomplete_probe_is_insufficient():
    statuses = all_statuses()
    statuses["target"] = {"status": q.PROBE_INSUFFICIENT}
    assert q.final_decision(
        all_decisions(), statuses) == q.INSUFFICIENT_DATA


def test_final_decision_local_partial_contract_is_explicit():
    local_decisions = {"local": {"decision": q.QUALIFIED}}
    local_required = ("nbf_integration", "candidate_filter")
    local_statuses = {
        "nbf_integration": {"status": q.PROBE_PASS},
        "candidate_filter": {"status": q.PROBE_PASS},
    }
    assert q.final_decision(
        local_decisions, local_statuses, required=local_required,
        required_decisions=(q.LOCAL_ROLE,)) == q.QUALIFIED
    assert q.final_decision(
        local_decisions, local_statuses, required=local_required
    ) == q.INSUFFICIENT_DATA


def test_final_decision_rejects_malformed_decision_record():
    decisions = all_decisions()
    decisions["target"] = "not-a-mapping"
    assert q.final_decision(
        decisions, all_statuses()) == q.INSUFFICIENT_DATA


# --------------------------------------------------------------------------- #
# F. Version-label and historical regressions
# --------------------------------------------------------------------------- #

def test_no_active_stale_v3_labels():
    text = (PROJECT_ROOT / "scripts" / "_cloud_common.py").read_text(
        encoding="utf-8")
    assert "QUALIFIED v3 report" not in text
    assert "current v3 report" not in text
    assert q.PROBE_SPECS["actor_step_judge"] == "actor_step_judge.v4"
    result = q.probe_actor_step_judge(
        FakeStepJudge(), step_judge_temperature=EXPECTED)
    assert result["probe_spec"] == "actor_step_judge.v4"


def test_historical_v3_evidence_remains_ineligible(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    payload["schema_version"] = "qualification.v3"
    payload["probe_spec_version"] = "r1-probe.v3"
    payload["configuration_under_qualification"][
        "temperature_identity_version"] = "effective-temperature.v2"
    legacy = tmp_path / "gpt-4o-2024-08-06.baseline.20260101T000000Z.qualification.v3.json"
    legacy.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="schema"):
        common.require_qualification(cfg, legacy)
