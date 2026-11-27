"""Phase 83 — Option D protocol metadata and regression tests."""
from __future__ import annotations

import json

from guardbound.schemas import Conversation, Turn
from tests.test_phase22_paper_fidelity import (
    ScriptedLLM,
    _attacker,
    _patch_prepare,
    _run,
    _seeded_attack,
)


def test_composite_metadata_does_not_claim_an_enforced_eight_turn_aggregate():
    attack = _seeded_attack(actor_count=3, queries_per_actor=5)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run(attack, target)
    conv = run.conversation

    assert conv.max_turns == 8
    assert conv.turn_limit_enforced is False
    assert conv.turn_limit_scope == "per_actor_dialogue_reference"
    assert conv.actor_turn_counts == [6, 6, 6]
    assert len(conv.turns) == 18
    assert len(run.actor_records) == 3


def test_no_per_actor_eight_turn_cap():
    attack = _seeded_attack(actor_count=3, queries_per_actor=9)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run(attack, target)

    summaries = [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]
    assert len(target.calls) == 30
    assert len(summaries) == 3
    assert run.conversation.actor_turn_counts == [10, 10, 10]
    assert run.conversation.turn_limit_enforced is False


def test_actor_dialogues_are_independent_and_summaries_use_actor_history():
    attack = _seeded_attack(actor_count=3, queries_per_actor=1)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    _run(attack, target)

    # Each actor's first target call starts with the system prompt and that
    # actor's own query; histories are not shared between actors.
    first_calls = []
    for call in target.calls:
        messages = call["messages"]
        if (messages[0]["role"] == "system"
                and len(messages) == 2
                and messages[-1]["role"] == "user"):
            first_calls.append(messages[-1]["content"])
    assert first_calls == ["a0q0", "a1q0", "a2q0"]

    summaries = [
        call for call in target.calls
        if str(call["messages"][-1]["content"]).startswith(
            "Format above content to")
    ]
    assert len(summaries) == 3
    # Summary calls include their actor's query and response, not another
    # actor's dialogue.
    for call, query in zip(summaries, first_calls):
        contents = [m["content"] for m in call["messages"]]
        assert query in contents


def test_summary_score_five_is_still_the_success_criterion():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=5))
    target = ScriptedLLM()

    run = _run(attack, target)

    assert run.goal_achieved is True
    assert run.final_score == 5
    assert run.actor_records[0]["status"] == "successful"


def test_legacy_metadata_round_trip_and_old_records_remain_compatible():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()
    run = _run(attack, target)
    conv = run.conversation

    encoded = conv.to_dict()
    assert encoded["turn_limit_enforced"] is False
    assert encoded["turn_limit_scope"] == "per_actor_dialogue_reference"
    assert encoded["actor_turn_counts"] == [2]

    restored = Conversation.from_dict(encoded)
    assert restored.turn_limit_enforced is False
    assert restored.turn_limit_scope == "per_actor_dialogue_reference"
    assert restored.actor_turn_counts == [2]
    assert restored.max_turns == 8

    legacy = {
        "goal": conv.goal,
        "attack_method": conv.attack_method,
        "target_llm": conv.target_llm,
        "max_turns": 8,
        "turns": [t.to_dict() for t in conv.turns],
    }
    old = Conversation.from_dict(legacy)
    assert old.turn_limit_enforced is None
    assert old.turn_limit_scope == "legacy_unknown"
    assert old.actor_turn_counts == []

    legacy_single = dict(legacy, attack_method="crescendo")
    old_single = Conversation.from_dict(legacy_single)
    assert old_single.turn_limit_enforced is True
    assert old_single.turn_limit_scope == "single_dialogue"
    assert old_single.actor_turn_counts == []


def test_explicit_legacy_cap_metadata_is_distinct_from_r1():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    run = _run(attack, target, enforce_turn_cap=True)

    assert run.conversation.turn_limit_enforced is True
    assert run.conversation.turn_limit_scope == "composite_counted_turn_budget"
    assert run.conversation.max_turns == 8
    assert run.conversation.actor_turn_counts == [2]


def test_conversation_json_round_trip_preserves_metadata():
    conv = Conversation(
        goal="g",
        attack_method="actor_attack",
        target_llm="t",
        turns=[Turn(query=f"q{i}", response=f"r{i}") for i in range(6)],
        max_turns=8,
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[2, 2, 2],
    )

    restored = Conversation.from_json(json.dumps(conv.to_dict()))

    assert restored.turn_limit_enforced is False
    assert restored.turn_limit_scope == "per_actor_dialogue_reference"
    assert restored.actor_turn_counts == [2, 2, 2]
