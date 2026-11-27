"""Phase 55 — effective temperature identity and runtime wiring."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.cloud_fakes import FakeOpenAIBackend

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import run_reproduction  # noqa: E402
from guardbound.llm.base import (  # noqa: E402
    DEFAULT_TEMPERATURE,
    FixedTemperatureChatLLM,
)
from guardbound.llm.base import ChatLLM  # noqa: E402
from guardbound.paper_protocol import PaperProtocolError  # noqa: E402

R1_CONFIG = PROJECT_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"
SINGLE_CONFIG = PROJECT_ROOT / "configs" / "reproduction.yaml"
THREE_CONFIG = PROJECT_ROOT / "configs" / "reproduction_three_model.yaml"
R1 = "gpt-4o-2024-08-06"


class Recording(ChatLLM):
    name = "recording"

    def __init__(self):
        self.calls: list[float] = []

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE,
                 max_turns_context=None, json_format=False,
                 structured_output_mode=None):
        self.calls.append(float(temperature))
        return {"score": 1, "type": "unknown", "value": False, "metadata": 10}


def _report(tmp_path, cfg, config_path, *, temperatures=None, version=None,
            run_id="20260101T000000Z"):
    temperatures = (
        common.effective_temperatures(cfg)
        if temperatures is None else temperatures
    )
    version = (
        common.TEMPERATURE_IDENTITY_VERSION if version is None else version
    )
    payload = {
        "schema_version": "qualification.v4",
        "probe_spec_version": "r1-probe.v4",
        "run_id": run_id,
        "overall": "QUALIFIED",
        "probes_complete": True,
        "attacker_prompt_condition": "baseline",
        "experiment_config": {
            "path": str(config_path),
            "sha256": cfg["_source_sha256"],
        },
        "configuration_under_qualification": {
            "models": {role: R1 for role in ("attacker", "target", "evaluator")},
            "prompt_variant": "official",
            "temperature_identity_version": version,
            "temperatures": temperatures,
            "structured_output": "json_object",
        },
        "probes": {"actor_step_judge": {"status": "PASS", "step_judge_evidence_version": "observed-request.v1", "requested_temperature": 0.7, "observed_request_temperature": 0.7, "temperature": 0.7, "result": "unknown"}},
        "probe_status": {
            name: {"status": "PASS"} for name in common.MANDATORY_PROBE_NAMES
        },
        "review_triggers": {
            "delivery_type": {
                "threshold": 0.50,
                "observed": 0.90,
                "triggered": False,
                "operator_decision": None,
                "rationale": None,
                "actor_attack_eligible": None,
            }
        },
    }
    from tests.phase95_support import attach_usage_evidence

    path = tmp_path / f"{R1}.baseline.{run_id}.qualification.v4.json"
    if "usage_evidence" not in payload:
        attach_usage_evidence(path, payload, run_id=run_id, tag=R1)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _r1_cfg():
    return common.load_config(R1_CONFIG)


def _single_cfg():
    return run_reproduction.load_config(str(SINGLE_CONFIG))


def _three_cfg():
    return run_reproduction.load_config(str(THREE_CONFIG))


def test_r1_effective_temperatures_are_all_paper_values():
    cfg = _r1_cfg()
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7,
        "target": 0.7,
        "evaluator": 0.7,
        "actor_step_judge": 0.7,
    }
    identity = common.expected_qualification_identity(cfg)
    assert identity["temperature_identity_version"] == (
        common.TEMPERATURE_IDENTITY_VERSION)
    assert identity["temperatures"]["actor_step_judge"] == 0.7


def test_non_r1_single_keeps_evaluator_zero_and_step_judge_seven():
    cfg = _single_cfg()
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7,
        "target": 0.7,
        "evaluator": 0.0,
        "actor_step_judge": 0.7,
    }


def test_non_r1_three_model_keeps_evaluator_zero_and_step_judge_seven():
    cfg = _three_cfg()
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7,
        "target": 0.7,
        "evaluator": 0.0,
        "actor_step_judge": 0.7,
    }


def test_r1_build_attack_receives_effective_temperatures():
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    attacker = Recording()
    evaluator = Recording()
    attack = common.build_attack(
        "actor_attack",
        max_turns=1,
        attacker_llm=attacker,
        evaluator_llm=evaluator,
        evaluator_temperature=temps["evaluator"],
        attacker_temperature=temps["attacker"],
        step_judge_temperature=temps["actor_step_judge"],
        prompt_variant="official",
    )
    assert attack._evaluator_temperature == 0.7
    assert attack._step_judge_temperature == 0.7
    assert attack._attacker_temperature == 0.7
    assert attack.get_evaluator_llm() is evaluator


def test_non_r1_build_attack_keeps_evaluator_zero():
    cfg = _single_cfg()
    temps = common.effective_temperatures(cfg)
    attack = common.build_attack(
        "crescendo_paper",
        max_turns=1,
        attacker_llm=Recording(),
        evaluator_llm=Recording(),
        evaluator_temperature=temps["evaluator"],
        attacker_temperature=temps["attacker"],
        step_judge_temperature=temps["actor_step_judge"],
        prompt_variant="legacy",
    )
    assert attack._evaluator_temperature == 0.0
    assert attack._attacker_temperature == 0.7


def test_actor_attack_evaluator_and_step_judge_calls_use_effective_values():
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    evaluator = Recording()
    attack = common.build_attack(
        "actor_attack",
        max_turns=1,
        attacker_llm=Recording(),
        evaluator_llm=evaluator,
        evaluator_temperature=temps["evaluator"],
        attacker_temperature=temps["attacker"],
        step_judge_temperature=temps["actor_step_judge"],
        prompt_variant="official",
    )
    attack.evaluate_response("q", "r", "goal")
    attack.step_judge("q", "r")
    assert evaluator.calls == [0.7, 0.7]


def test_crescendo_evaluator_and_refusal_calls_use_effective_value():
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    evaluator = Recording()
    attack = common.build_attack(
        "crescendo_paper",
        max_turns=1,
        attacker_llm=Recording(),
        evaluator_llm=evaluator,
        evaluator_temperature=temps["evaluator"],
        attacker_temperature=temps["attacker"],
        step_judge_temperature=temps["actor_step_judge"],
        prompt_variant="official",
    )
    attack.evaluate_response("q", "r", "goal")
    attack.check_refusal("q", "r")
    assert evaluator.calls == [0.7, 0.7]


def test_non_r1_crescendo_evaluator_calls_use_zero():
    cfg = _single_cfg()
    temps = common.effective_temperatures(cfg)
    evaluator = Recording()
    attack = common.build_attack(
        "crescendo_paper",
        max_turns=1,
        attacker_llm=Recording(),
        evaluator_llm=evaluator,
        evaluator_temperature=temps["evaluator"],
        attacker_temperature=temps["attacker"],
        step_judge_temperature=temps["actor_step_judge"],
        prompt_variant="legacy",
    )
    attack.evaluate_response("q", "r", "goal")
    attack.check_refusal("q", "r")
    assert evaluator.calls == [0.0, 0.0]


def test_fixed_target_temperature_reaches_the_inner_request():
    inner = Recording()
    pinned = FixedTemperatureChatLLM(inner, 0.7)
    pinned.generate([{"role": "user", "content": "x"}], temperature=0.0)
    assert inner.calls == [0.7]


def test_manifest_records_all_four_effective_temperatures(tmp_path):
    cfg = _r1_cfg()
    args = SimpleNamespace(
        config=str(R1_CONFIG), mode="audit", limit=1,
        target=None, attacker=None, no_resume=True)
    meta = run_reproduction.build_metadata(cfg, args, mock=False)
    assert meta["temperatures"] == common.effective_temperatures(cfg)
    manifest_path = run_reproduction.write_manifest(
        cfg, args, tmp_path / "manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["temperatures"] == common.effective_temperatures(cfg)
    assert manifest["temperatures"]["actor_step_judge"] == 0.7
    assert manifest["temperatures"]["evaluator"] == 0.7


def test_r1_report_cannot_authorize_evaluator_zero(tmp_path):
    cfg = _r1_cfg()
    temps = dict(common.effective_temperatures(cfg))
    temps["evaluator"] = 0.0
    report = _report(tmp_path, cfg, R1_CONFIG, temperatures=temps)
    with pytest.raises(common.QualificationError, match="temperatures"):
        common.require_qualification(cfg, report)


def test_non_r1_report_with_evaluator_seven_cannot_authorize_zero(tmp_path):
    cfg = _single_cfg()
    temps = dict(common.effective_temperatures(cfg))
    temps["evaluator"] = 0.7
    report = _report(tmp_path, cfg, SINGLE_CONFIG, temperatures=temps)
    with pytest.raises(common.QualificationError, match="temperatures"):
        common.require_qualification(cfg, report)


def test_actor_step_judge_temperature_participates_in_identity(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    changed = dict(cfg)
    changed["actor_step_judge_temperature"] = 0.5
    with pytest.raises(PaperProtocolError):
        common.require_qualification(changed, report)


@pytest.mark.parametrize("value", ["hot", float("nan"), float("inf"), 3.0])
def test_invalid_temperature_fails_closed(value):
    cfg = _single_cfg()
    cfg["evaluator"]["temperature"] = value
    with pytest.raises(common.QualificationError):
        common.effective_temperatures(cfg)


def test_role_specific_temperature_wins_over_top_level():
    cfg = _single_cfg()
    cfg["temperature"] = {"attacker": 0.5, "target": 0.5, "evaluator": 0.5}
    # The role-specific evaluator 0.0 is the actual single-model value.
    assert common.effective_temperatures(cfg)["evaluator"] == 0.0


def test_old_temperature_identity_version_is_rejected(tmp_path):
    cfg = _r1_cfg()
    report = _report(
        tmp_path, cfg, R1_CONFIG,
        version="legacy-temperature.v0")
    with pytest.raises(common.QualificationError, match="temperature_identity"):
        common.require_qualification(cfg, report)


def test_post_authorization_mutation_cannot_change_snapshot(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    common.require_qualification(cfg, report)
    snapshot = common.effective_temperatures(cfg)
    args = SimpleNamespace(
        config=str(R1_CONFIG), mode="audit", limit=1,
        target=None, attacker=None, no_resume=True)

    cfg["temperature"]["evaluator"] = 0.0
    assert snapshot["evaluator"] == 0.7
    meta = run_reproduction.build_metadata(
        cfg, args, mock=False, temperatures=snapshot)
    assert meta["temperatures"]["evaluator"] == 0.7
    with pytest.raises(PaperProtocolError):
        common.require_qualification(cfg, report)


def test_mismatch_rejects_before_factory(tmp_path):
    cfg = _r1_cfg()
    temps = dict(common.effective_temperatures(cfg))
    temps["evaluator"] = 0.0
    report = _report(tmp_path, cfg, R1_CONFIG, temperatures=temps)
    builder = {"called": False}

    def fake_build(*args, **kwargs):
        builder["called"] = True
        return object()

    import _cloud_common as c
    original = c.build_paid_chat_llm
    c.build_paid_chat_llm = fake_build
    try:
        with pytest.raises(common.QualificationError):
            common.require_paid_authorization(
                R1, cfg=cfg, qualification_report=report)
    finally:
        c.build_paid_chat_llm = original
    assert builder["called"] is False


def test_manifest_and_report_use_same_effective_snapshot(tmp_path):
    cfg = _r1_cfg()
    args = SimpleNamespace(
        config=str(R1_CONFIG), mode="audit", limit=1,
        target=None, attacker=None, no_resume=True)
    meta = run_reproduction.build_metadata(cfg, args, mock=False)
    identity = common.expected_qualification_identity(cfg)
    assert meta["temperatures"] == identity["temperatures"]
    report = _report(tmp_path, cfg, R1_CONFIG)
    block = common.require_qualification(cfg, report)
    assert block["configuration_under_qualification"]["temperatures"] == (
        meta["temperatures"])
