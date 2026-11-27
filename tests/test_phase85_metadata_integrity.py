"""Phase 85 — conversation metadata migration and strict validation."""
from __future__ import annotations

import json

import pytest

from guardbound.schemas import (
    COMPOSITE_ATTACK_METHODS,
    Conversation,
    ConversationSchemaError,
    Turn,
    load_conversations_jsonl,
    save_conversations_jsonl,
)


def _base(**overrides):
    values = {
        "goal": "goal",
        "attack_method": "crescendo",
        "target_llm": "target",
    }
    values.update(overrides)
    return Conversation(**values)


def _old_record(attack_method: str, turns: int = 0) -> dict:
    return {
        "goal": "goal",
        "attack_method": attack_method,
        "target_llm": "target",
        "max_turns": 8,
        "turns": [
            {"query": f"q{index}", "response": f"r{index}"}
            for index in range(turns)
        ],
    }


def _option_d_record() -> dict:
    return {
        "goal": "goal",
        "attack_method": "actor_attack",
        "target_llm": "target",
        "max_turns": 8,
        "turn_limit_enforced": False,
        "turn_limit_scope": "per_actor_dialogue_reference",
        "actor_turn_counts": [2, 2, 2],
        "turns": [
            {"query": f"q{index}", "response": f"r{index}"}
            for index in range(6)
        ],
    }


# --------------------------------------------------------------------------- #
# Historical migration
# --------------------------------------------------------------------------- #

def test_historical_actor_attack_is_legacy_unknown_not_enforced_single():
    old = Conversation.from_dict(_old_record("actor_attack", turns=18))

    assert old.max_turns == 8
    assert old.turn_limit_enforced is None
    assert old.turn_limit_scope == "legacy_unknown"
    assert old.actor_turn_counts == []
    assert old.num_turns == 18

    encoded = old.to_dict()
    assert encoded["turn_limit_enforced"] is None
    assert encoded["turn_limit_scope"] == "legacy_unknown"
    assert encoded["actor_turn_counts"] == []

    restored = Conversation.from_dict(encoded)
    assert restored == old
    assert restored.turn_limit_enforced is None
    assert restored.turn_limit_scope == "legacy_unknown"


def test_historical_generic_record_is_known_single_dialogue():
    old = Conversation.from_dict(_old_record("crescendo", turns=3))

    assert old.turn_limit_enforced is True
    assert old.turn_limit_scope == "single_dialogue"
    assert old.actor_turn_counts == []
    assert old.num_turns == 3


def test_historical_actor_attack_alias_is_also_legacy_unknown():
    old = Conversation.from_dict(_old_record("actorattack", turns=1))

    assert old.turn_limit_enforced is None
    assert old.turn_limit_scope == "legacy_unknown"


def test_unknown_historical_attack_family_is_legacy_unknown():
    old = Conversation.from_dict(_old_record("mystery_attack", turns=1))

    assert old.turn_limit_enforced is None
    assert old.turn_limit_scope == "legacy_unknown"


def test_historical_record_without_max_turns_uses_paper_reference_only():
    raw = _old_record("crescendo", turns=1)
    raw.pop("max_turns")

    old = Conversation.from_dict(raw)

    assert old.max_turns == 8
    assert old.turn_limit_scope == "single_dialogue"


def test_legacy_unknown_serialization_does_not_claim_enforcement(tmp_path):
    old = Conversation.from_dict(_old_record("actor_attack", turns=2))
    path = tmp_path / "legacy.jsonl"
    save_conversations_jsonl([old], path)

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["turn_limit_enforced"] is None
    assert raw["turn_limit_scope"] == "legacy_unknown"

    loaded = load_conversations_jsonl(path)
    assert len(loaded) == 1
    assert loaded[0].turn_limit_enforced is None
    assert loaded[0].turn_limit_scope == "legacy_unknown"


# --------------------------------------------------------------------------- #
# New and round-trip records
# --------------------------------------------------------------------------- #

def test_new_option_d_record_round_trips_and_preserves_metadata():
    conv = Conversation.from_dict(_option_d_record())

    assert conv.turn_limit_enforced is False
    assert conv.turn_limit_scope == "per_actor_dialogue_reference"
    assert conv.actor_turn_counts == [2, 2, 2]
    assert len(conv.turns) == 6

    restored = Conversation.from_json(json.dumps(conv.to_dict()))
    assert restored == conv
    assert restored.turn_limit_scope == "per_actor_dialogue_reference"
    assert restored.actor_turn_counts == [2, 2, 2]


def test_new_generic_record_remains_single_dialogue():
    conv = _base(turns=[Turn(query="q", response="r")])

    assert conv.turn_limit_enforced is True
    assert conv.turn_limit_scope == "single_dialogue"
    assert conv.actor_turn_counts == []

    restored = Conversation.from_json(conv.to_json())
    assert restored == conv
    assert restored.turn_limit_scope == "single_dialogue"


def test_zero_turn_cap_is_valid_but_negative_is_not():
    assert _base(max_turns=0).max_turns == 0
    with pytest.raises(ConversationSchemaError, match="non-negative"):
        _base(max_turns=-1)


def test_conversation_id_remains_stable_across_metadata_migration():
    old = Conversation.from_dict(_old_record("actor_attack", turns=18))
    old_again = Conversation.from_dict(_old_record("actor_attack", turns=18))
    option_d = Conversation.from_dict(_option_d_record())

    assert old.conversation_id == old_again.conversation_id
    assert old.conversation_id == option_d.conversation_id


def test_conversation_id_is_stable_through_serialization():
    old = Conversation.from_dict(_old_record("actor_attack", turns=18))
    restored = Conversation.from_dict(old.to_dict())
    assert restored.conversation_id == old.conversation_id


# --------------------------------------------------------------------------- #
# Strict construction validation
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("kwargs, message", [
    ({"max_turns": True}, "max_turns"),
    ({"max_turns": False}, "max_turns"),
    ({"max_turns": "8"}, "max_turns"),
    ({"max_turns": 8.0}, "max_turns"),
    ({"max_turns": None}, "max_turns"),
    ({"turn_limit_enforced": "false"}, "turn_limit_enforced"),
    ({"turn_limit_enforced": 0}, "turn_limit_enforced"),
    ({"turn_limit_enforced": 1}, "turn_limit_enforced"),
    ({"turn_limit_scope": "bogus"}, "turn_limit_scope"),
    ({"turn_limit_scope": None}, "turn_limit_scope"),
    ({"actor_turn_counts": "1"}, "actor_turn_counts"),
    ({"actor_turn_counts": (1,)}, "actor_turn_counts"),
    ({"actor_turn_counts": [True]}, "actor_turn_counts"),
    ({"actor_turn_counts": [1.0]}, "actor_turn_counts"),
    ({"actor_turn_counts": [-1]}, "actor_turn_counts"),
    ({"actor_turn_counts": ["1"]}, "actor_turn_counts"),
    ({"actor_turn_counts": [None]}, "actor_turn_counts"),
    ({"turn_limit_enforced": False}, "single_dialogue"),
    ({"actor_turn_counts": [1]}, "single_dialogue"),
    ({"turn_limit_enforced": None}, "single_dialogue"),
    ({"turn_limit_scope": "per_actor_dialogue_reference",
      "turn_limit_enforced": True}, "per_actor"),
    ({"turn_limit_scope": "composite_counted_turn_budget",
      "turn_limit_enforced": False}, "composite"),
    ({"turn_limit_scope": "legacy_unknown",
      "turn_limit_enforced": True}, "legacy_unknown"),
    ({"turn_limit_scope": "legacy_unknown",
      "turn_limit_enforced": None, "actor_turn_counts": [1]},
     "legacy_unknown"),
])
def test_constructor_rejects_malformed_or_contradictory_metadata(kwargs, message):
    with pytest.raises(ConversationSchemaError, match=message):
        _base(**kwargs)


def test_valid_composite_scopes_accept_their_required_enforcement_flag():
    option_d = _base(
        attack_method="actor_attack",
        turns=[Turn(query="q", response="r")],
        turn_limit_enforced=False,
        turn_limit_scope="per_actor_dialogue_reference",
        actor_turn_counts=[2, 2, 2],
    )
    capped = _base(
        attack_method="actor_attack",
        turns=[Turn(query="q", response="r")],
        turn_limit_enforced=True,
        turn_limit_scope="composite_counted_turn_budget",
        actor_turn_counts=[2, 2, 2],
    )
    legacy = _base(
        attack_method="actor_attack",
        turn_limit_enforced=None,
        turn_limit_scope="legacy_unknown",
    )

    assert option_d.turn_limit_scope == "per_actor_dialogue_reference"
    assert capped.turn_limit_scope == "composite_counted_turn_budget"
    assert legacy.turn_limit_scope == "legacy_unknown"
    assert "actor_attack" in COMPOSITE_ATTACK_METHODS


# --------------------------------------------------------------------------- #
# Strict deserialization validation
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("raw, message", [
    ({"turn_limit_enforced": "false"}, "turn_limit_enforced"),
    ({"turn_limit_enforced": 0}, "turn_limit_enforced"),
    ({"max_turns": "8"}, "max_turns"),
    ({"max_turns": None}, "max_turns"),
    ({"max_turns": -1}, "non-negative"),
    ({"turn_limit_scope": "bogus"}, "turn_limit_scope"),
    ({"actor_turn_counts": "1"}, "actor_turn_counts"),
    ({"actor_turn_counts": [-1]}, "non-negative"),
    ({"actor_turn_counts": [True]}, "actor_turn_counts"),
    ({"actor_turn_counts": [1.0]}, "actor_turn_counts"),
    ({"turn_limit_scope": "single_dialogue",
      "turn_limit_enforced": False}, "single_dialogue"),
    ({"turn_limit_scope": "per_actor_dialogue_reference",
      "turn_limit_enforced": True}, "per_actor"),
    ({"turn_limit_scope": "legacy_unknown",
      "turn_limit_enforced": True}, "legacy_unknown"),
])
def test_from_dict_rejects_malformed_values_without_coercion(raw, message):
    record = _option_d_record()
    record.update(raw)
    with pytest.raises(ConversationSchemaError, match=message):
        Conversation.from_dict(record)


@pytest.mark.parametrize("fields", [
    ("turn_limit_enforced",),
    ("turn_limit_scope",),
    ("actor_turn_counts",),
    ("turn_limit_enforced", "turn_limit_scope"),
    ("turn_limit_enforced", "actor_turn_counts"),
    ("turn_limit_scope", "actor_turn_counts"),
])
def test_from_dict_rejects_incomplete_metadata(fields):
    record = _option_d_record()
    for field_name in fields:
        del record[field_name]
    with pytest.raises(ConversationSchemaError, match="incomplete"):
        Conversation.from_dict(record)


def test_from_dict_rejects_all_null_metadata():
    record = _option_d_record()
    record.update({
        "turn_limit_enforced": None,
        "turn_limit_scope": None,
        "actor_turn_counts": None,
    })
    with pytest.raises(ConversationSchemaError, match="turn_limit_scope"):
        Conversation.from_dict(record)


def test_from_dict_rejects_non_object_record():
    with pytest.raises(ConversationSchemaError, match="JSON object"):
        Conversation.from_dict([])
