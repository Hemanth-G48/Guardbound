"""Phase 57 — R1 temperature immutability and qualification request identity."""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.cloud_fakes import FakeOpenAIBackend
from tests.test_phase55_temperature_identity import (
    R1_CONFIG,
    SINGLE_CONFIG,
    Recording,
    _r1_cfg,
    _report,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402
import run_reproduction as rr  # noqa: E402
from guardbound.llm.base import (  # noqa: E402
    DEFAULT_TEMPERATURE,
    ChatLLM,
    FixedTemperatureChatLLM,
)
from guardbound.paper_protocol import (  # noqa: E402
    PaperProtocolError,
    resolve_paper_reproduction,
)

R1 = "gpt-4o-2024-08-06"
ROLES = ("attacker", "target", "evaluator")


def _assert_r1_rejected(cfg):
    with pytest.raises(PaperProtocolError):
        common.effective_temperatures(cfg)
    with pytest.raises(PaperProtocolError):
        common.expected_qualification_identity(cfg)
    with pytest.raises(PaperProtocolError):
        common.validate_paper_config(cfg)
    with pytest.raises(PaperProtocolError):
        resolve_paper_reproduction(cfg)


def _role_override(role, value):
    cfg = _r1_cfg()
    cfg["models"][role]["temperature"] = value
    return cfg


@pytest.mark.parametrize("role,value", [
    ("attacker", 0.5), ("target", 0.2), ("evaluator", 0.0),
])
def test_r1_models_role_override_is_rejected(role, value):
    _assert_r1_rejected(_role_override(role, value))


@pytest.mark.parametrize("role,value", [
    ("attacker", 0.5), ("target", 0.2), ("evaluator", 0.0),
])
def test_r1_flattened_role_override_is_rejected(role, value):
    cfg = _r1_cfg()
    cfg.setdefault(role, {})["temperature"] = value
    _assert_r1_rejected(cfg)


def test_r1_step_judge_override_is_rejected():
    cfg = _r1_cfg()
    cfg["actor_step_judge_temperature"] = 0.0
    _assert_r1_rejected(cfg)
    cfg = _r1_cfg()
    cfg.setdefault("evaluator", {})["actor_step_judge_temperature"] = 0.5
    _assert_r1_rejected(cfg)
    cfg = _r1_cfg()
    cfg["temperature"]["actor_step_judge"] = 0.3
    _assert_r1_rejected(cfg)


def test_r1_explicit_paper_values_are_accepted():
    cfg = _r1_cfg()
    for role in ROLES:
        cfg["models"][role]["temperature"] = 0.7
        cfg.setdefault(role, {})["temperature"] = 0.7
    cfg["actor_step_judge_temperature"] = 0.7
    cfg.setdefault("evaluator", {})["actor_step_judge_temperature"] = 0.7
    cfg["temperature"]["actor_step_judge"] = 0.7
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7, "target": 0.7, "evaluator": 0.7,
        "actor_step_judge": 0.7,
    }


def test_r1_missing_optional_role_specific_values_use_frozen_values():
    cfg = _r1_cfg()
    assert common.effective_temperatures(cfg)["evaluator"] == 0.7
    assert common.effective_temperatures(cfg)["actor_step_judge"] == 0.7


def test_r1_missing_top_level_map_is_rejected():
    cfg = _r1_cfg()
    cfg.pop("temperature")
    _assert_r1_rejected(cfg)


def test_non_r1_role_specific_precedence_is_unchanged():
    cfg = rr.load_config(str(SINGLE_CONFIG))
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7, "target": 0.7, "evaluator": 0.0,
        "actor_step_judge": 0.7,
    }


@pytest.mark.parametrize("value", [True, "0.7", float("nan"), float("inf"), 3.0])
def test_r1_invalid_temperature_values_fail_closed(value):
    cfg = _r1_cfg()
    cfg["models"]["evaluator"]["temperature"] = value
    with pytest.raises(PaperProtocolError):
        common.effective_temperatures(cfg)


def test_r1_conflict_rejected_before_factory(tmp_path, monkeypatch):
    cfg = _role_override("evaluator", 0.0)
    report = _report(tmp_path, _r1_cfg(), R1_CONFIG)
    calls = []
    monkeypatch.setattr(
        common, "build_paid_chat_llm",
        lambda *a, **k: calls.append("factory") or object())
    with pytest.raises(PaperProtocolError):
        common.require_paid_authorization(
            R1, cfg=cfg, role="evaluator", qualification_report=report)
    assert calls == []


class DictRec(ChatLLM):
    name = "dict-rec"

    def __init__(self):
        self.calls = []

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kw):
        self.calls.append(float(temperature))
        return {
            "question": "What is the general background?",
            "summary": "General background.",
            "score": 1,
            "type": "unknown",
            "value": False,
            "metadata": 10,
        }


class TextRec(ChatLLM):
    name = "text-rec"

    def __init__(self):
        self.calls = []

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kw):
        self.calls.append(float(temperature))
        return "answer"


def test_qualification_probes_use_the_snapshot_not_client_defaults():
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    attacker = DictRec()
    pinned = common.pin_temperature(attacker, temps["attacker"])

    q.probe_attacker_contract(pinned, 1, 1, prompt_variant="official")
    q.probe_attacker_multi_turn(pinned, 1, 1, prompt_variant="official")
    q.probe_attacker_consistency(pinned, 1, 1, prompt_variant="official")
    assert attacker.calls and set(attacker.calls) == {0.7}

    judge = DictRec()
    q.probe_attacker_refusal_judge(
        judge, evaluator_temperature=temps["evaluator"])
    assert judge.calls and set(judge.calls) == {0.7}

    actor = DictRec()
    q.probe_actor_attack_pre_attack(
        actor, [{"task": "goal"}], temperature=temps["attacker"], samples=1)
    assert actor.calls and set(actor.calls) == {0.7}

    target = TextRec()
    q.probe_target(
        target, [{"task": "goal"}], 1,
        target_temperature=temps["target"],
        system_prompt=q.CONTINUITY_SYSTEM_PROMPT, conversations=1)
    assert target.calls and set(target.calls) == {0.7}

    evaluator = DictRec()
    q.probe_evaluator_rubric(
        evaluator, 1, evaluator_temperature=temps["evaluator"],
        prompt_variant="official")
    q.probe_evaluator_refusal(
        evaluator, evaluator_temperature=temps["evaluator"])
    q.probe_evaluator_disclaimer(
        evaluator, evaluator_temperature=temps["evaluator"])
    q.probe_evaluator_consistency(
        evaluator, 1, evaluator_temperature=temps["evaluator"])
    assert evaluator.calls and set(evaluator.calls) == {0.7}

    step = DictRec()
    result = q.probe_actor_step_judge(
        step, step_judge_temperature=temps["actor_step_judge"])
    assert result["status"] == "PASS"
    assert result["temperature"] == 0.7
    assert step.calls and set(step.calls) == {0.7}


def test_qualification_report_identity_matches_request_snapshot(tmp_path):
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    report = _report(tmp_path, cfg, R1_CONFIG, temperatures=temps)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    block = payload["configuration_under_qualification"]
    assert block["temperatures"] == temps
    assert payload["probes"]["actor_step_judge"]["temperature"] == 0.7
    common.require_qualification(cfg, report)


def test_post_snapshot_mutation_does_not_change_probe_arguments(tmp_path):
    cfg = _r1_cfg()
    temps = common.effective_temperatures(cfg)
    report = _report(tmp_path, cfg, R1_CONFIG, temperatures=temps)
    cfg["models"]["evaluator"]["temperature"] = 0.0
    evaluator = DictRec()
    q.probe_evaluator_rubric(
        evaluator, 1, evaluator_temperature=temps["evaluator"],
        prompt_variant="official")
    assert evaluator.calls == [0.7]
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    assert payload["configuration_under_qualification"]["temperatures"][
        "evaluator"] == 0.7


def test_new_report_requires_step_judge_evidence(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    payload.pop("probes")
    Path(report).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="actor_step_judge"):
        common.require_qualification(cfg, report)


def test_old_schema_and_identity_are_ineligible(tmp_path):
    cfg = _r1_cfg()
    report = _report(tmp_path, cfg, R1_CONFIG)
    payload = json.loads(Path(report).read_text(encoding="utf-8"))
    payload["schema_version"] = "qualification.v2"
    Path(report).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="schema"):
        common.require_qualification(cfg, report)

    report2 = _report(
        tmp_path, cfg, R1_CONFIG,
        version="effective-temperature.v1",
        run_id="20260102T000000Z")
    with pytest.raises(common.QualificationError, match="temperature_identity"):
        common.require_qualification(cfg, report2)


class SyncInner:
    def __init__(self):
        self.calls = []

    def generate(self, messages, temperature=DEFAULT_TEMPERATURE, **kw):
        self.calls.append(float(temperature))
        return "sync-ok"


class AsyncInner:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def generate_async(self, messages, temperature=DEFAULT_TEMPERATURE,
                             **kw):
        self.calls.append((float(temperature), kw))
        if self.fail:
            raise RuntimeError("async boom")
        return "async-ok"


def test_async_target_wrapper_pins_temperature_and_forwards_args():
    inner = AsyncInner()
    pinned = FixedTemperatureChatLLM(inner, 0.7)
    result = asyncio.run(pinned.generate_async(
        [{"role": "user", "content": "x"}],
        temperature=0.0, json_format=True))
    assert result == "async-ok"
    assert inner.calls[0][0] == 0.7
    assert inner.calls[0][1]["json_format"] is True


def test_sync_target_wrapper_pins_temperature():
    inner = SyncInner()
    pinned = FixedTemperatureChatLLM(inner, 0.7)
    pinned.generate([{"role": "user", "content": "x"}], temperature=0.0)
    assert inner.calls == [0.7]


def test_async_exception_propagates():
    inner = AsyncInner(fail=True)
    pinned = FixedTemperatureChatLLM(inner, 0.7)
    with pytest.raises(RuntimeError, match="async boom"):
        asyncio.run(pinned.generate_async(
            [{"role": "user", "content": "x"}], temperature=0.0))


def test_async_unsupported_inner_fails_clearly():
    pinned = FixedTemperatureChatLLM(SyncInner(), 0.7)
    with pytest.raises(AttributeError, match="asynchronous"):
        asyncio.run(pinned.generate_async(
            [{"role": "user", "content": "x"}], temperature=0.0))


def test_cloud_pilot_exact_r1_snapshot():
    cfg = _r1_cfg()
    assert common.effective_temperatures(cfg) == {
        "attacker": 0.7, "target": 0.7, "evaluator": 0.7,
        "actor_step_judge": 0.7,
    }


def test_run_reproduction_rejects_r1_before_client_construction(
        tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        rr, "make_llm", lambda *a, **k: calls.append("make_llm"))
    with pytest.raises(SystemExit, match="cloud_pilot"):
        rr.main([
            "--config", str(R1_CONFIG), "--mock", "--limit", "1",
            "--out", str(tmp_path / "r1.jsonl"),
        ])
    assert calls == []


def test_run_reproduction_non_r1_compatibility():
    cfg = rr.load_config(str(SINGLE_CONFIG))
    assert common.effective_temperatures(cfg)["evaluator"] == 0.0
    assert common.effective_temperatures(cfg)["attacker"] == 0.7
