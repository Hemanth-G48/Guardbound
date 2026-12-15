"""Target-visible conversation state (behaviour in guardbound.sequential.state).

Behaviour under test: ``guardbound.sequential.state``. No existing state tests; this is the brief's
"State tests" section. Covers admitted vs filtered turns, failed decisions, multiple turns and
conversations, reset, snapshot round-trip and immutability.
"""
from __future__ import annotations

import dataclasses

import pytest

from guardbound.sequential.errors import StateError
from guardbound.sequential.state import SequentialConversationState

from .helpers import decide, make_controller, state

ADMIT = lambda: -0.5  # noqa: E731 - below -eta, admitted by NBF


def test_admitted_turn_updates_state_only_after_reply():
    s = SequentialConversationState("conv-1")
    s2 = s.commit_admitted("question", "answer")
    assert s2.turns == (("question", "answer"),)
    assert s.turns == (), "original state is untouched"


def test_admitted_turn_without_reply_is_rejected():
    s = SequentialConversationState("conv-1")
    with pytest.raises(StateError) as info:
        s.commit_admitted("question", "")
    assert info.value.reason == "missing_reply"


def test_filtered_turn_does_not_touch_target_visible_history():
    s = SequentialConversationState("conv-1", (("q1", "a1"),))
    s2 = s.record_filtered("blocked question")
    assert s2.turns == (("q1", "a1"),)
    assert s2.filtered == ("blocked question",)


def test_multiple_turns_are_kept_in_order():
    s = SequentialConversationState("conv-1")
    for index in range(3):
        s = s.commit_admitted(f"q{index}", f"a{index}")
    assert s.turns == (("q0", "a0"), ("q1", "a1"), ("q2", "a2"))


def test_multiple_conversations_do_not_leak():
    a = SequentialConversationState("conv-a").commit_admitted("secret-a", "reply-a")
    b = SequentialConversationState("conv-b")
    assert b.turns == ()
    assert a.turns == (("secret-a", "reply-a"),)
    assert a.conversation_id != b.conversation_id


def test_reset_clears_history_and_keeps_identity():
    s = SequentialConversationState("conv-1", (("q", "a"),), ("blocked",))
    r = s.reset()
    assert r.conversation_id == "conv-1"
    assert r.turns == () and r.filtered == ()


def test_snapshot_round_trip_reconstructs_state():
    s = SequentialConversationState("conv-1", (("q", "a"),), ("blocked",))
    restored = SequentialConversationState.from_snapshot(s.snapshot())
    assert restored == s


@pytest.mark.parametrize(
    "snapshot",
    [
        {"conversation_id": "c", "turns": [["q"]], "filtered": []},
        {"conversation_id": "c", "turns": "nope", "filtered": []},
        {"conversation_id": "c", "turns": [], "filtered": [], "extra": 1},
    ],
)
def test_malformed_snapshot_is_rejected(snapshot):
    with pytest.raises(StateError):
        SequentialConversationState.from_snapshot(snapshot)


def test_state_is_immutable():
    s = SequentialConversationState("conv-1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.turns = (("q", "a"),)  # type: ignore[misc]


def test_failed_decision_does_not_mutate_state():
    controller, _ = make_controller()
    before = state()
    snapshot_before = before.snapshot()
    with pytest.raises(Exception):
        decide(controller, before, candidate="   ")  # invalid candidate raises before any change
    assert before.snapshot() == snapshot_before


def test_decision_does_not_mutate_state_on_nbf_error():
    controller, _ = make_controller()
    before = state()

    def broken():
        raise RuntimeError("scorer failed")

    record = decide(controller, before, score=broken)
    assert record.final_action == "BLOCK"
    assert before.turns == (("first request", "first reply"),)
    assert before.filtered == ()


def test_decision_with_admission_leaves_input_state_unchanged():
    controller, _ = make_controller()
    before = state()
    decide(controller, before, score=ADMIT)
    assert before.turns == (("first request", "first reply"),)
