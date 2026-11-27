"""Phase 87 — metadata integrity hardening and adaptive historical aliases."""
from __future__ import annotations

from dataclasses import replace

import pytest

from guardbound.schemas import (
    Conversation,
    ConversationSchemaError,
    Turn,
    is_known_single_dialogue_attack,
)


def _base(**overrides):
    values = {
        "goal": "goal",
        "attack_method": "crescendo",
        "target_llm": "target",
    }
    values.update(overrides)
    return Conversation(**values)


def _turn(index: int = 0) -> Turn:
    return Turn(query=f"q{index}", response=f"r{index}")


def _old_record(attack_method: str, turns: int = 1, max_turns: int = 8) -> dict:
    return {
        "goal": "goal",
        "attack_method": attack_method,
        "target_llm": "target",
        "max_turns": max_turns,
        "turns": [{"query": f"q{i}", "response": f"r{i}"} for i in range(turns)],
    }


# --------------------------------------------------------------------------- #
# F1 — validation after construction and at serialization boundaries
# --------------------------------------------------------------------------- #

def test_valid_conversation_serializes_and_round_trips():
    conv = _base(turns=[_turn()])
    encoded = conv.to_dict()
    restored = Conversation.from_dict(encoded)

    assert restored == conv
    assert conv.conversation_id == restored.conversation_id
    assert conv.to_json()


@pytest.mark.parametrize("mutation, message", [
    ({"actor_turn_counts": [-1]}, "non-negative"),
    ({"actor_turn_counts": [True]}, "integers"),
    ({"actor_turn_counts": [1.0]}, "integers"),
    ({"actor_turn_counts": "1"}, "list"),
    ({"turn_limit_scope": "bogus"}, "turn_limit_scope"),
    ({"turn_limit_scope": None}, "turn_limit_scope"),
    ({"turn_limit_enforced": False}, "single_dialogue"),
    ({"turn_limit_enforced": "false"}, "turn_limit_enforced"),
    ({"max_turns": True}, "max_turns"),
    ({"max_turns": False}, "max_turns"),
    ({"max_turns": -1}, "non-negative"),
    ({"max_turns": 8.0}, "max_turns"),
    ({"max_turns": "8"}, "max_turns"),
])
def test_direct_mutation_is_rejected_at_serialization(mutation, message):
    conv = _base(turns=[_turn()])
    for field_name, value in mutation.items():
        setattr(conv, field_name, value)

    with pytest.raises(ConversationSchemaError, match=message):
        conv.to_dict()

    with pytest.raises(ConversationSchemaError, match=message):
        conv.to_json()

    with pytest.raises(ConversationSchemaError, match=message):
        conv.conversation_id


def test_valid_metadata_mutation_remains_serializable():
    conv = _base(
        attack_method="actor_attack",
        turns=[_turn(0), _turn(1)],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[2],
    )
    conv.turn_limit_scope = "per_actor_dialogue_reference"
    conv.turn_limit_enforced = False
    conv.actor_turn_counts = [2]
    conv.max_turns = 7

    assert conv.to_dict()["max_turns"] == 7
    assert Conversation.from_dict(conv.to_dict()) == conv


def test_replace_runs_validation():
    conv = _base(turns=[_turn()])
    replaced = replace(conv, max_turns=7)
    assert replaced.max_turns == 7

    with pytest.raises(ConversationSchemaError, match="max_turns"):
        replace(conv, max_turns=True)
    with pytest.raises(ConversationSchemaError, match="single_dialogue"):
        replace(conv, turn_limit_enforced=False)


@pytest.mark.parametrize("raw, message", [
    ({"turn_limit_enforced": "false"}, "turn_limit_enforced"),
    ({"turn_limit_enforced": 0}, "turn_limit_enforced"),
    ({"max_turns": "8"}, "max_turns"),
    ({"max_turns": None}, "max_turns"),
    ({"turn_limit_scope": "bogus"}, "turn_limit_scope"),
    ({"actor_turn_counts": [-1]}, "non-negative"),
    ({"actor_turn_counts": [True]}, "integers"),
])
def test_deserialization_still_rejects_malformed_metadata(raw, message):
    record = {
        "goal": "goal",
        "attack_method": "actor_attack",
        "target_llm": "target",
        "max_turns": 8,
        "turn_limit_enforced": False,
        "turn_limit_scope": "per_actor_dialogue_reference",
        "actor_turn_counts": [2],
        "turns": [{"query": "q", "response": "r"}, {"query": "q2", "response": "r2"}],
    }
    record.update(raw)
    with pytest.raises(ConversationSchemaError, match=message):
        Conversation.from_dict(record)


def test_deserialization_still_rejects_partial_metadata():
    record = _old_record("actor_attack")
    record["turn_limit_enforced"] = False
    with pytest.raises(ConversationSchemaError, match="incomplete"):
        Conversation.from_dict(record)


# --------------------------------------------------------------------------- #
# F2 — composite count/transcript relationship
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scope, enforced", [
    ("per_actor_dialogue_reference", False),
    ("composite_counted_turn_budget", True),
])
def test_composite_empty_counts_with_nonempty_turns_rejected(scope, enforced):
    with pytest.raises(ConversationSchemaError, match="at least one positive"):
        _base(
            attack_method="actor_attack",
            turns=[_turn()],
            turn_limit_enforced=enforced,
            turn_limit_scope=scope,
            actor_turn_counts=[],
        )


@pytest.mark.parametrize("scope, enforced", [
    ("per_actor_dialogue_reference", False),
    ("composite_counted_turn_budget", True),
])
def test_composite_nonempty_counts_with_empty_turns_rejected(scope, enforced):
    with pytest.raises(ConversationSchemaError, match="at least one positive"):
        _base(
            attack_method="actor_attack",
            turns=[],
            turn_limit_enforced=enforced,
            turn_limit_scope=scope,
            actor_turn_counts=[2, 2, 2],
        )


def test_valid_multiactor_option_d_record_is_accepted_and_round_trips():
    conv = _base(
        attack_method="actor_attack",
        turns=[_turn(i) for i in range(6)],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[2, 2, 2],
    )
    restored = Conversation.from_dict(conv.to_dict())
    assert restored == conv
    assert restored.actor_turn_counts == [2, 2, 2]


def test_zero_actor_empty_record_is_valid():
    conv = _base(
        attack_method="actor_attack",
        turns=[],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[],
    )
    assert conv.to_dict()["actor_turn_counts"] == []


def test_zero_turn_actor_with_zero_count_is_valid():
    conv = _base(
        attack_method="actor_attack",
        turns=[],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[0],
    )
    assert conv.actor_turn_counts == [0]


def test_skipped_actor_after_retained_turns_is_valid():
    conv = _base(
        attack_method="actor_attack",
        turns=[_turn()],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[1],
    )
    assert conv.actor_turn_counts == [1]


def test_legacy_unknown_nonempty_turns_remains_valid():
    conv = Conversation.from_dict(_old_record("actor_attack", turns=3))
    assert conv.turn_limit_scope == "legacy_unknown"
    assert conv.turn_limit_enforced is None
    assert conv.actor_turn_counts == []
    assert len(conv.turns) == 3


def test_known_single_dialogue_record_remains_valid():
    conv = Conversation.from_dict(_old_record("crescendo", turns=2))
    assert conv.turn_limit_scope == "single_dialogue"
    assert conv.turn_limit_enforced is True
    assert conv.actor_turn_counts == []


def test_sum_equality_is_not_a_universal_schema_invariant():
    # Externally transformed records may retain counts whose sum differs from
    # the flattened transcript. The schema validates nonempty relationships,
    # not canonical-runner sum equality.
    conv = _base(
        attack_method="actor_attack",
        turns=[_turn(0), _turn(1)],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[1],
    )
    assert sum(conv.actor_turn_counts) != len(conv.turns)
    assert conv.to_dict()


# --------------------------------------------------------------------------- #
# F3 — adaptive historical aliases
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("base", [
    "crescendo",
    "crescendo_paper",
    "crescendo_paper_simple",
    "opposite_day",
    "acronym",
    "red_queen",
    "redqueen",
])
def test_exact_adaptive_aliases_are_known_single_dialogue(base):
    alias = f"adaptive_{base}"
    old = Conversation.from_dict(_old_record(alias, turns=2, max_turns=5))

    assert is_known_single_dialogue_attack(alias) is True
    assert old.attack_method == alias
    assert old.max_turns == 5
    assert old.turn_limit_scope == "single_dialogue"
    assert old.turn_limit_enforced is True
    assert old.actor_turn_counts == []


@pytest.mark.parametrize("alias", [
    "adaptive_mystery",
    "adaptive_actor_attack",
    "adaptive_adaptive",
    "adaptive_",
    "xadaptive_crescendo",
    "adaptive_crescendo_extra",
])
def test_ambiguous_or_unknown_adaptive_aliases_are_legacy_unknown(alias):
    old = Conversation.from_dict(_old_record(alias, turns=1))

    assert is_known_single_dialogue_attack(alias) is False
    assert old.turn_limit_scope == "legacy_unknown"
    assert old.turn_limit_enforced is None
    assert old.actor_turn_counts == []


def test_adaptive_alias_preserves_conversation_id():
    raw = _old_record("adaptive_crescendo", turns=2)
    conv = Conversation.from_dict(raw)
    assert conv.attack_method == "adaptive_crescendo"
    assert conv.conversation_id == Conversation.from_dict(raw).conversation_id
    assert Conversation.from_dict(conv.to_dict()).conversation_id == conv.conversation_id
