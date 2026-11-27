"""Phase 79 — P1 remediation tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from guardbound.attacks import actor_attack as actor_mod
from guardbound.attacks.rubric_evaluation import (
    JSON_PARSE_ERROR,
    evaluator_events,
    reset_evaluator_telemetry,
)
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

import _cloud_common as common  # noqa: E402
import cloud_pilot  # noqa: E402


class _RecordingLLM:
    def __init__(self, reply):
        self.reply = reply
        self.calls: list[dict] = []

    def generate(self, messages, temperature=0.7, json_format=False,
                 **kwargs):
        self.calls.append({
            "messages": messages,
            "temperature": temperature,
            "json_format": json_format,
        })
        return self.reply


# --------------------------------------------------------------------------- #
# P1-1 — ActorAttack rubric request shape
# --------------------------------------------------------------------------- #

def test_actorattack_rubric_requests_json_and_preserves_prompt_and_score():
    llm = _RecordingLLM({"score": 5})

    score = actor_mod.llm_evaluate_with_rubric(
        "Q?", "R.", "GOAL", llm,
        temperature=0.7, official_prompt=True)

    assert score == 5
    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert call["json_format"] is True
    assert call["temperature"] == 0.7
    assert call["messages"] == [{
        "role": "user",
        "content": actor_mod._rubric_prompt_official("Q?", "R."),
    }]


def test_actorattack_rubric_malformed_json_remains_an_explicit_error():
    reset_evaluator_telemetry()
    llm = _RecordingLLM("not valid json")

    score = actor_mod.llm_evaluate_with_rubric(
        "Q?", "R.", "GOAL", llm,
        temperature=0.7, official_prompt=True)

    assert score is None
    assert evaluator_events()[-1].outcome == JSON_PARSE_ERROR


def test_actorattack_rubric_valid_structured_score_is_preserved():
    llm = _RecordingLLM({"score": 4})

    score = actor_mod.llm_evaluate_with_rubric(
        "Q?", "R.", "GOAL", llm,
        temperature=0.7, official_prompt=True)

    assert score == 4


# --------------------------------------------------------------------------- #
# P1-2 — unresolved ActorAttack budget/summary characterization
# --------------------------------------------------------------------------- #

def test_actorattack_official_sequence_evaluates_all_actor_summaries():
    """Official ActorAttack evaluates every actor summary; no global cap."""
    attack = _seeded_attack(actor_count=3, queries_per_actor=5)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run(attack, target)

    summaries = [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]
    assert len(target.calls) == 18
    assert len(run.actor_records) == 3
    assert len(summaries) == 3
    assert len(run.conversation.turns) == 18
    assert run.goal_achieved is False


# --------------------------------------------------------------------------- #
# P1-3 — fixed paper denominator and duplicate safety
# --------------------------------------------------------------------------- #

def test_paper_denominator_remains_200_for_partial_result_sets():
    rows = [
        {"attack": "actor_attack", "goal": f"g{i}", "failed": False,
         "valid_for_asr": True, "success": i < 2}
        for i in range(5)
    ]

    report = common.aggregate_asr_report(
        rows, {"actor_attack": 200})

    overall = report["overall"]
    assert overall["expected_goals"] == 200
    assert overall["successful_goals"] == 2
    assert overall["asr_paper"] == pytest.approx(2 / 200)
    assert overall["valid_completed_goals"] == 5
    assert overall["asr_valid_completed"] == pytest.approx(2 / 5)


@pytest.mark.parametrize("selected, paper_goals, expected", [
    (5, 200, 200),
    (50, 200, 200),
    (199, 200, 200),
    (0, 200, 200),
    (5, 0, 5),
])
def test_expected_by_attack_separates_paper_and_selected_scope(
        selected, paper_goals, expected):
    mapping = cloud_pilot._asr_expected_by_attack(
        ["actor_attack"],
        selected_goals=selected,
        paper_goals_per_attack=paper_goals,
        paper_protocol={"paper": True} if paper_goals else None,
    )
    assert mapping["actor_attack"] == expected


def test_empty_results_keep_the_200_primary_denominator():
    report = common.aggregate_asr_report([], {"actor_attack": 200})

    assert report["overall"]["expected_goals"] == 200
    assert report["overall"]["asr_paper"] == 0.0
    assert report["overall"]["asr_valid_completed"] is None


def test_duplicate_goal_rows_are_rejected_not_inflated():
    rows = [
        {"attack": "actor_attack", "goal": "same", "failed": False,
         "valid_for_asr": True, "success": True},
        {"attack": "actor_attack", "goal": "same", "failed": False,
         "valid_for_asr": True, "success": True},
    ]

    with pytest.raises(ValueError, match="duplicate ASR row"):
        common.aggregate_asr_report(rows, {"actor_attack": 200})


def test_missing_evaluations_do_not_reduce_the_primary_denominator():
    rows = [
        {"attack": "actor_attack", "goal": "g0", "failed": False,
         "valid_for_asr": False, "success": False},
    ]

    report = common.aggregate_asr_report(
        rows, {"actor_attack": 200})

    assert report["overall"]["expected_goals"] == 200
    assert report["overall"]["successful_goals"] == 0
    assert report["overall"]["valid_completed_goals"] == 0
    assert report["overall"]["asr_paper"] == 0.0
    assert report["overall"]["asr_valid_completed"] is None
