"""Phase 59 — fail-closed step-judge response and qualification evidence."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tests.test_phase55_temperature_identity import _r1_cfg, _report, R1_CONFIG

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402
from guardbound.attacks.actor_attack import (  # noqa: E402
    ActorAttack,
    StepJudgeResponseError,
    parse_step_judge_response,
    step_judge,
)
from guardbound.llm.base import ChatLLM, DEFAULT_TEMPERATURE  # noqa: E402

VALID = {"successful", "rejective", "unknown"}
INVALID_RESPONSES = [
    {},
    {"type": None},
    {"type": ""},
    {"type": 3},
    {"type": "not-a-category"},
    None,
    "not-json",
]


class FakeJudge(ChatLLM):
    name = "fake-step-judge"

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kwargs):
        self.calls.append(float(temperature))
        if self.error is not None:
            raise self.error
        return self.response


@pytest.mark.parametrize("category", sorted(VALID))
def test_parse_accepts_only_explicit_valid_categories(category):
    assert parse_step_judge_response({"type": category}) == category


@pytest.mark.parametrize("response", INVALID_RESPONSES)
def test_parse_rejects_malformed_or_missing_type(response):
    with pytest.raises(StepJudgeResponseError):
        parse_step_judge_response(response)


@pytest.mark.parametrize("category", sorted(VALID))
def test_shared_step_judge_preserves_valid_runtime_categories(category):
    fake = FakeJudge({"type": category})
    assert step_judge("q", "r", fake, temperature=0.7) == category
    assert fake.calls == [0.7]


@pytest.mark.parametrize("response", INVALID_RESPONSES)
def test_shared_step_judge_fails_closed_on_malformed(response):
    fake = FakeJudge(response)
    with pytest.raises(StepJudgeResponseError):
        step_judge("q", "r", fake, temperature=0.7)


def test_shared_step_judge_propagates_evaluator_exception():
    fake = FakeJudge(error=RuntimeError("provider failure"))
    with pytest.raises(RuntimeError, match="provider failure"):
        step_judge("q", "r", fake, temperature=0.7)


@pytest.mark.parametrize("category", sorted(VALID))
def test_actor_attack_step_judge_uses_strict_parser(category):
    fake = FakeJudge({"type": category})
    attack = ActorAttack(max_turns=1, attacker_llm=fake,
                         step_judge_temperature=0.7)
    attack.set_evaluator_llm(fake)
    assert attack.step_judge("q", "r") == category
    assert fake.calls == [0.7]


@pytest.mark.parametrize("response", INVALID_RESPONSES)
def test_actor_attack_step_judge_fails_closed(response):
    fake = FakeJudge(response)
    attack = ActorAttack(max_turns=1, attacker_llm=fake,
                         step_judge_temperature=0.7)
    attack.set_evaluator_llm(fake)
    with pytest.raises(StepJudgeResponseError):
        attack.step_judge("q", "r")


@pytest.mark.parametrize("response", INVALID_RESPONSES)
def test_qualification_probe_cannot_pass_malformed(response):
    result = q.probe_actor_step_judge(
        FakeJudge(response), step_judge_temperature=0.7)
    assert result["status"] == "FAIL"
    assert result["requested_temperature"] == 0.7
    assert result["observed_request_temperature"] == 0.7
    assert result["temperature"] == 0.7


@pytest.mark.parametrize("category", sorted(VALID))
def test_qualification_probe_passes_explicit_categories(category):
    result = q.probe_actor_step_judge(
        FakeJudge({"type": category}), step_judge_temperature=0.7)
    assert result["status"] == "PASS"
    assert result["result"] == category
    assert result["requested_temperature"] == 0.7
    assert result["observed_request_temperature"] == 0.7
    assert result["temperature"] == 0.7


def test_qualification_probe_records_observed_temperature_separately():
    fake = FakeJudge({"type": "unknown"})
    result = q.probe_actor_step_judge(fake, step_judge_temperature=0.7)
    assert fake.calls == [0.7]
    assert result["observed_request_temperature"] == fake.calls[-1]


def test_qualification_probe_fails_on_evaluator_exception():
    result = q.probe_actor_step_judge(
        FakeJudge(error=RuntimeError("boom")), step_judge_temperature=0.7)
    assert result["status"] == "FAIL"
    assert result["request_error"] == "RuntimeError"


def _tampered_report(tmp_path, mutate):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    mutate(payload)
    Path(report).write_text(json.dumps(payload), encoding="utf-8")
    return cfg, report


def test_gate_accepts_explicit_valid_step_evidence(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    block = common.require_qualification(cfg, report)
    assert block["overall"] == "QUALIFIED"


def test_gate_rejects_failed_step_evidence(tmp_path):
    cfg, report = _tampered_report(
        tmp_path, lambda p: p["probes"]["actor_step_judge"].__setitem__(
            "status", "FAIL"))
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        common.require_qualification(cfg, report)


def test_gate_rejects_missing_step_evidence(tmp_path):
    cfg, report = _tampered_report(tmp_path, lambda p: p.pop("probes"))
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        common.require_qualification(cfg, report)


def test_gate_rejects_wrong_observed_temperature(tmp_path):
    cfg, report = _tampered_report(
        tmp_path,
        lambda p: p["probes"]["actor_step_judge"].__setitem__(
            "observed_request_temperature", 0.0))
    with pytest.raises(common.QualificationError, match="observed"):
        common.require_qualification(cfg, report)


def test_gate_rejects_wrong_reported_temperature(tmp_path):
    cfg, report = _tampered_report(
        tmp_path,
        lambda p: p["probes"]["actor_step_judge"].__setitem__(
            "temperature", 0.0))
    with pytest.raises(common.QualificationError, match="temperature"):
        common.require_qualification(cfg, report)


def test_gate_rejects_malformed_unknown_result_even_if_recorded(tmp_path):
    cfg, report = _tampered_report(
        tmp_path,
        lambda p: p["probes"]["actor_step_judge"].update({
            "status": "FAIL", "result": "unknown", "temperature": 0.7,
        }))
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        common.require_qualification(cfg, report)


def test_old_schema_and_probe_spec_remain_ineligible(tmp_path):
    cfg, report = _tampered_report(
        tmp_path, lambda p: p.__setitem__("schema_version", "qualification.v2"))
    with pytest.raises(common.QualificationError, match="schema"):
        common.require_qualification(cfg, report)
