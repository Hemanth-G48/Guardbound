"""Phase 68 — paper turn semantics and residual hardening."""
from __future__ import annotations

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

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _run_capped(attack, target, **kwargs):
    return _run(
        attack, target,
        enforce_turn_cap=True,
        steer_target=False,
        **kwargs,
    )


def _summary_calls(target):
    return [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]


def _call_multi(attack, target, queries, budget):
    return attack.call_multi(
        target_system="You are a helpful assistant.",
        instruction="goal",
        queries=queries,
        query_details={"delivery_type": "article", "other_details": ""},
        target_llm=target,
        turn_budget=budget,
    )


def test_rejective_retry_does_not_consume_a_counted_turn():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(
        _attacker(
            rubric_score=4,
            step_types=["rejective", "rejective", "successful"],
        )
    )
    target = ScriptedLLM()
    budget = {"remaining": 1}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is False
    assert len(target.calls) == 3
    assert budget["remaining"] == 0
    assert [m["role"] for m in dialog] == ["system", "user", "assistant"]


def test_target_exception_does_not_consume_budget_or_retry():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(rubric_score=4))

    def boom(kind, messages, temperature):
        raise RuntimeError("target boom")

    failing = ScriptedLLM(boom)
    budget = {"remaining": 1}
    with pytest.raises(RuntimeError, match="target boom"):
        _call_multi(attack, failing, ["q"], budget)

    assert len(failing.calls) == 1
    assert budget["remaining"] == 1

    # The same shared budget survives the exception and is consumed only by a
    # completed, non-rejective turn.
    target = ScriptedLLM()
    dialog, skip = _call_multi(attack, target, ["q"], budget)
    assert skip is False
    assert len(target.calls) == 1
    assert budget["remaining"] == 0
    assert dialog[-1]["role"] == "assistant"


def test_zero_budget_prevents_any_target_call():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()
    budget = {"remaining": 0}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is False
    assert target.calls == []
    assert budget["remaining"] == 0
    assert dialog == [{"role": "system",
                       "content": "You are a helpful assistant."}]


def test_empty_query_list_leaves_budget_untouched():
    attack = _seeded_attack(actor_count=1, queries_per_actor=0)
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()
    budget = {"remaining": 8}

    dialog, skip = _call_multi(attack, target, [], budget)

    assert skip is False
    assert target.calls == []
    assert budget["remaining"] == 8
    assert dialog == [{"role": "system",
                       "content": "You are a helpful assistant."}]


def test_empty_query_list_can_still_be_summarized():
    attack = _seeded_attack(actor_count=1, queries_per_actor=0)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 1
    assert len(_summary_calls(target)) == 1
    assert len(run.conversation.turns) == 1
    assert run.actor_records[0]["turns"] == 1


def test_empty_query_list_with_zero_budget_has_no_summary():
    attack = _seeded_attack(actor_count=1, queries_per_actor=0)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target, max_turns=0)

    assert target.calls == []
    assert _summary_calls(target) == []
    assert run.conversation.turns == []
    assert run.actor_records == []


def test_exhausted_budget_stops_before_next_actor():
    attack = _seeded_attack(actor_count=3, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert len(run.conversation.turns) == 8
    assert [r["turns"] for r in run.actor_records] == [3, 3, 2]
    assert len(run.actor_records) == 3


def test_budget_is_not_reset_and_fourth_actor_is_never_entered():
    attack = _seeded_attack(actor_count=4, queries_per_actor=6)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert len(run.conversation.turns) == 8
    assert [r["turns"] for r in run.actor_records] == [7, 1]
    assert len(run.actor_records) == 2


def test_summary_is_not_called_after_eight_counted_turns():
    attack = _seeded_attack(actor_count=1, queries_per_actor=8)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert _summary_calls(target) == []
    assert len(run.conversation.turns) == 8


def test_module_docstring_no_longer_shows_legacy_paid_pilot():
    text = (PROJECT_ROOT / "scripts" / "cloud_pilot.py").read_text(
        encoding="utf-8")
    assert "nbf_on" not in text
    assert "--limit 5 --confirm-paid-request" not in text
    assert "--variant r1_baseline --limit 200 --confirm-paid-request" in text
    assert "--variant r1_paper --limit 200 --confirm-paid-request" in text


def test_run_full_attack_is_documented_as_uncapped_legacy_path():
    text = (PROJECT_ROOT / "src" / "guardbound" / "attacks" /
            "actor_attack.py").read_text(encoding="utf-8")
    assert "legacy/parity path" in text
    assert "does **not** install the shared R1" in text
    assert "run_actor_attack_composite" in text
