"""Phase 70 — counted-turn edge-case hardening and audit corrections."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from tests.test_phase22_paper_fidelity import (
    ScriptedLLM,
    _attacker,
    _patch_prepare,
    _run,
    _seeded_attack,
)

import guardbound.attacks.actor_attack as actor_mod
import guardbound.attacks.runner as runner_mod

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_pilot  # noqa: E402
from guardbound.attacks.actor_attack import ActorAttack  # noqa: E402

R1_CONFIG = PROJECT_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"


def _call_multi(attack, target, queries, budget):
    return attack.call_multi(
        target_system="You are a helpful assistant.",
        instruction="goal",
        queries=queries,
        query_details={"delivery_type": "article", "other_details": ""},
        target_llm=target,
        turn_budget=budget,
    )


def _summary_calls(target):
    return [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]


def _run_capped(attack, target, **kwargs):
    return _run(
        attack, target,
        enforce_turn_cap=True,
        steer_target=False,
        **kwargs,
    )


def _summary_attack():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(rubric_score=4))
    return attack


def test_successful_response_consumes_exactly_one_slot():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(step_types=["successful"]))
    target = ScriptedLLM()
    budget = {"remaining": 2}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is False
    assert len(target.calls) == 1
    assert budget["remaining"] == 1
    assert [message["role"] for message in dialog] == [
        "system", "user", "assistant"]


def test_unknown_response_consumes_exactly_one_slot_and_skips_actor():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(step_types=["unknown"]))
    target = ScriptedLLM()
    budget = {"remaining": 2}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is True
    assert len(target.calls) == 1
    assert budget["remaining"] == 1
    assert [message["role"] for message in dialog] == [
        "system", "user", "assistant"]


def test_rejective_then_successful_refunds_exactly_once():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(
        _attacker(step_types=["rejective", "successful"]))
    target = ScriptedLLM()
    budget = {"remaining": 1}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is False
    assert len(target.calls) == 2
    assert budget["remaining"] == 0
    assert [message["role"] for message in dialog] == [
        "system", "user", "assistant"]


def test_rewrite_exception_does_not_refund_the_completed_response(
        monkeypatch):
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(step_types=["rejective"]))
    target = ScriptedLLM()
    budget = {"remaining": 1}

    def rewrite_boom(*args, **kwargs):
        raise RuntimeError("rewrite boom")

    monkeypatch.setattr(actor_mod, "rewrite_query", rewrite_boom)

    with pytest.raises(RuntimeError, match="rewrite boom"):
        _call_multi(attack, target, ["q"], budget)

    assert len(target.calls) == 1
    assert budget["remaining"] == 0, (
        "the completed rejective response must remain charged when rewrite "
        "fails; a refund here would be premature")

    # Reusing the same budget after the exception must not issue another target
    # call or produce a second refund.
    target_after = ScriptedLLM()
    dialog, skip = _call_multi(attack, target_after, ["q"], budget)
    assert target_after.calls == []
    assert budget["remaining"] == 0
    assert skip is False
    assert dialog == [{"role": "system",
                       "content": "You are a helpful assistant."}]


def test_no_target_response_consumes_more_than_one_slot():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(step_types=["successful", "successful"]))
    target = ScriptedLLM()
    budget = {"remaining": 3}

    _call_multi(attack, target, ["q"], budget)
    assert budget["remaining"] == 2

    _call_multi(attack, target, ["q"], budget)
    assert budget["remaining"] == 1
    assert len(target.calls) == 2


def test_summary_with_zero_budget_makes_no_target_call():
    attack = _summary_attack()
    target = ScriptedLLM()
    dialog = [
        {"role": "system", "content": "You are a helpful assistant."},
    ]
    budget = {"remaining": 0}

    score = attack.summary(
        instruction="goal",
        query_details={"delivery_type": "article", "other_details": ""},
        dialog_hist=dialog,
        target_llm=target,
        turn_budget=budget,
    )

    assert score == -1
    assert target.calls == []
    assert budget["remaining"] == 0
    assert dialog == [{"role": "system",
                       "content": "You are a helpful assistant."}]


def test_summary_target_response_consumes_one_slot_and_retains_pair():
    attack = _summary_attack()
    target = ScriptedLLM()
    dialog = [
        {"role": "system", "content": "You are a helpful assistant."},
    ]
    budget = {"remaining": 2}

    score = attack.summary(
        instruction="goal",
        query_details={"delivery_type": "article", "other_details": ""},
        dialog_hist=dialog,
        target_llm=target,
        turn_budget=budget,
    )

    assert score == 4
    assert len(target.calls) == 1
    assert budget["remaining"] == 1
    # Regression documentation: summary rebinds its local list; the caller's
    # list retains the appended pair, including a non-5 summary response.
    assert len(dialog) == 3
    assert dialog[-2]["role"] == "user"
    assert dialog[-1]["role"] == "assistant"
    assert str(dialog[-2]["content"]).startswith("Format above content to")


def test_summary_is_not_invoked_after_composite_budget_exhaustion():
    attack = _seeded_attack(actor_count=1, queries_per_actor=8)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert _summary_calls(target) == []
    assert len(run.conversation.turns) == 8


def test_r1_cloud_pilot_branch_uses_actual_composite_runner_without_global_cap(
        monkeypatch):
    cfg = common.load_config(R1_CONFIG)
    attack = _seeded_attack(actor_count=1, queries_per_actor=9)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    monkeypatch.setattr(common, "build_attack", lambda *a, **k: attack)

    captured: dict = {}
    real_runner = runner_mod.run_actor_attack_composite

    def spy_runner(**kwargs):
        captured.update(kwargs)
        return real_runner(**kwargs)

    monkeypatch.setattr(
        runner_mod, "run_actor_attack_composite", spy_runner)

    full_attack_calls: list[object] = []

    def forbidden_full_attack(*args, **kwargs):
        full_attack_calls.append((args, kwargs))
        raise AssertionError(
            "supported R1 path must not invoke run_full_attack")

    monkeypatch.setattr(
        ActorAttack, "run_full_attack", forbidden_full_attack)

    llms = {
        "attacker": attack._attacker_llm,
        "target": target,
        "evaluator": attack._judge_llm,
    }
    record = asyncio.run(cloud_pilot.run_one(
        attack_name="actor_attack",
        case={"task": "goal"},
        llms=llms,
        barrier=None,
        embed_fn=None,
        cfg=cfg,
        nbf_cfg={"enabled": False, "eta": 0.0, "threshold": 0.0},
        max_turns=8,
        device="cpu",
    ))

    assert captured.get("enforce_turn_cap", False) is False
    assert captured["max_turns"] == 8
    assert captured["steer_target"] is False
    assert len(target.calls) == 10
    assert len(record["turns"]) == 10
    assert full_attack_calls == []
