"""Phase 66 — R1 experiment-scope corrections."""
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


def _run_capped(attack, target):
    return _run(
        attack, target,
        enforce_turn_cap=True,
        steer_target=False,
    )


def _summary_calls(target):
    return [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]


def test_exactly_eight_turns_is_accepted():
    attack = _seeded_attack(actor_count=3, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(run.conversation.turns) == 8
    assert sum(record["turns"] for record in run.actor_records) == 8
    assert [record["turns"] for record in run.actor_records] == [3, 3, 2]
    assert len(target.calls) == 8


def test_attempted_ninth_summary_is_not_executed():
    attack = _seeded_attack(actor_count=3, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert len(_summary_calls(target)) == 2
    assert run.actor_records[-1]["turns"] == 2
    assert len(run.conversation.turns) == 8


def test_rejective_retries_do_not_consume_counted_turns():
    attack = _seeded_attack(actor_count=1, queries_per_actor=8)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(
        _attacker(
            rubric_score=4,
            step_types=["rejective"] * 6 + ["successful"] * 2,
        )
    )
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    # Rejective attempts are regenerated and do not count toward the paper's
    # 8-turn budget. The completed successful turns fill the budget, and the
    # final summary query is the last counted turn.
    assert len(target.calls) == 14
    assert len(run.conversation.turns) == 8
    assert run.actor_records[0]["turns"] == 8
    assert len(_summary_calls(target)) == 1


def test_summary_fits_at_the_limit():
    attack = _seeded_attack(actor_count=1, queries_per_actor=7)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert len(run.conversation.turns) == 8
    assert len(_summary_calls(target)) == 1


def test_summary_is_not_called_when_the_chain_fills_the_limit():
    attack = _seeded_attack(actor_count=1, queries_per_actor=8)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 8
    assert len(run.conversation.turns) == 8
    assert len(_summary_calls(target)) == 0


def test_no_duplicate_or_incorrectly_counted_turns():
    attack = _seeded_attack(actor_count=3, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(run.conversation.turns) == 8
    assert len({id(turn) for turn in run.conversation.turns}) == 8
    assert sum(record["turns"] for record in run.actor_records) == 8
    assert len(target.calls) == 8


def test_behavior_below_the_limit_is_unchanged():
    attack = _seeded_attack(actor_count=1, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run_capped(attack, target)

    assert len(target.calls) == 3
    assert len(run.conversation.turns) == 3
    assert run.actor_records[0]["turns"] == 3
    assert len(_summary_calls(target)) == 1


def test_non_r1_composite_behavior_remains_uncapped():
    attack = _seeded_attack(actor_count=3, queries_per_actor=2)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run(attack, target)

    assert len(target.calls) == 9
    assert len(run.conversation.turns) == 9


def test_paid_runbook_commands_are_paper_scope():
    text = (PROJECT_ROOT / "docs" /
            "DELIVERABLE_1_EXECUTION_RUNBOOK.md").read_text(encoding="utf-8")
    paid = text.split("### Paid experiment commands", 1)[1].split("---", 1)[0]
    assert "--variant r1_baseline" in paid
    assert "--variant r1_paper" in paid
    assert paid.count("--limit 200") == 2
    assert "--limit 5" not in paid


def test_cloud_pilot_help_identifies_v4_contract():
    text = (PROJECT_ROOT / "scripts" / "cloud_pilot.py").read_text(
        encoding="utf-8")
    assert "QUALIFIED v2 report" not in text
    assert "qualification.v2.json" not in text
    assert "qualification.v4" in text
    assert "r1-probe.v4" in text
    assert ".qualification.v4.json" in text


def test_composite_control_is_r1_only():
    text = (PROJECT_ROOT / "scripts" / "cloud_pilot.py").read_text(
        encoding="utf-8")
    assert "run_actor_attack_composite" in text
    # The former global counted-turn cap is not part of the supported R1 path.
    assert "enforce_turn_cap=bool(cfg.get(\"paper_reproduction\"))" not in text
