"""Conversation context manager tests: ordering, visibility, isolation, reconstruction."""
from __future__ import annotations

import pytest

from laya_ext.context import ConversationContext, ConversationContextManager
from laya_ext.errors import ContextError

from .support import candidate_item, context_with_history, counter_tokens, serialize, state_with, user_item


class TestConversationContext:
    def test_ordered_turns_and_roles(self):
        context = ConversationContext("conv-1")
        context.add_exchange("u1", "a1")
        context.add_exchange("u2", "a2")
        turns = context.turns()
        assert [turn.role for turn in turns] == ["user", "assistant", "user", "assistant"]
        assert [turn.index for turn in turns] == [0, 1, 2, 3]
        assert [turn.content for turn in turns] == ["u1", "a1", "u2", "a2"]
        assert all(turn.visible_to_target for turn in turns)

    def test_filtered_turn_is_ordered_but_not_target_visible(self):
        context = ConversationContext("conv-1")
        context.add_exchange("u1", "a1")
        filtered = context.add_filtered_turn("blocked candidate", reason="blocked:BLOCK")
        context.add_exchange("u2", "a2")
        assert filtered.index == 2
        assert filtered.visible_to_target is False
        assert filtered.filtered is True
        assert context.target_visible_history() == (("u1", "a1"), ("u2", "a2"))
        assert [t.content for t in context.target_visible_user_turns()] == ["u1", "u2"]
        assert [t.content for t in context.filtered_turns()] == ["blocked candidate"]
        assert [t.content for t in context.turns()] == ["u1", "a1", "blocked candidate", "u2", "a2"]

    def test_record_blocked_candidate_never_enters_visible_history(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        context.record_blocked_candidate(
            "blocked attempt",
            candidate_id="cand-block",
            attempt_index=2,
            action="BLOCK",
            component_status="ERROR",
            error_reason="model_error",
            block_cause="fallback_laya_error",
        )
        assert context.target_visible_history() == (("u1", "a1"),)
        audit = context.audit_history()
        assert len(audit) == 1
        assert audit[0]["candidate_id"] == "cand-block"
        assert audit[0]["admitted"] is False
        assert audit[0]["component_status"] == "ERROR"
        assert context.turns()[-1].filtered is True

    def test_pop_last_admitted_exchange(self):
        context = ConversationContext("conv-1")
        context.add_exchange("u1", "a1")
        context.add_exchange("u2", "a2")
        popped = context.pop_last_admitted_exchange()
        assert [turn.content for turn in popped] == ["u2", "a2"]
        assert context.target_visible_history() == (("u1", "a1"),)
        context.add_exchange("u3", "a3")
        assert [turn.index for turn in context.turns()] == [0, 1, 2, 3]
        assert context.target_visible_history() == (("u1", "a1"), ("u3", "a3"))

    def test_pop_without_exchange_raises(self):
        context = ConversationContext("conv-1")
        with pytest.raises(ContextError):
            context.pop_last_admitted_exchange()

    def test_reset_clears_all_state(self):
        context = context_with_history(exchanges=(("u1", "a1"),), blocked=("blocked",))
        context.record_supplied_history(
            candidate_id="cand-1",
            trajectory_id="traj-1",
            attempt_index=1,
            view="H1",
            target_visible_history=context.target_visible_history(),
            serialized_state="[]",
        )
        context.reset()
        assert context.turns() == ()
        assert context.audit_history() == ()
        assert context.decision_histories() == ()
        assert context.target_visible_history() == ()
        context.add_exchange("u-new", "a-new")
        assert context.turns()[0].index == 0

    def test_decision_history_records_exact_supplied_state(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        result = serialize(context, "candidate", budget=1000)
        record = context.record_supplied_history(
            candidate_id="cand-1",
            trajectory_id="traj-1",
            attempt_index=3,
            view="H1",
            target_visible_history=context.target_visible_history(),
            serialized_state=result.serialized,
            state_tokens=result.state_tokens,
            candidate_tokens=result.candidate_tokens,
            turns_dropped=result.turns_dropped,
        )
        assert record["serialized_state"] == result.serialized
        assert record["history_turns"] == 1
        assert record["target_visible_history"] == [["u1", "a1"]]
        assert record["state_tokens"] == result.state_tokens
        assert context.decision_histories()[0]["candidate_id"] == "cand-1"

    def test_snapshot_round_trip(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")), blocked=("blocked",))
        context.record_attempt({"candidate_id": "cand-0", "attempt_index": 1, "action": "ALLOW"})
        snapshot = context.to_snapshot()
        restored = ConversationContext.from_snapshot(snapshot)
        assert restored.conversation_id == context.conversation_id
        assert restored.to_snapshot() == snapshot
        assert restored.target_visible_history() == (("u1", "a1"), ("u2", "a2"))

    def test_snapshot_rejects_invalid_visible_pairing(self):
        context = ConversationContext("conv-1")
        context.add_exchange("u1", "a1")
        snapshot = context.to_snapshot()
        snapshot["turns"] = snapshot["turns"][:1]  # orphan user turn
        with pytest.raises(ContextError):
            ConversationContext.from_snapshot(snapshot)

    def test_snapshot_rejects_filtered_assistant(self):
        context = ConversationContext("conv-1")
        context.add_exchange("u1", "a1")
        snapshot = context.to_snapshot()
        snapshot["turns"][1]["filtered"] = True
        snapshot["turns"][1]["visible_to_target"] = False
        with pytest.raises(ContextError):
            ConversationContext.from_snapshot(snapshot)

    def test_deterministic_history_truncation_through_serializer(self):
        context = context_with_history(
            exchanges=(("u1", "a1"), ("u2", "a2"), ("u3", "a3")),
        )
        budget = counter_tokens(
            state_with(
                user_item("u2"),
                user_item("u3"),
                candidate_item("candidate"),
            )
        )
        first = serialize(context, "candidate", budget=budget)
        second = serialize(context, "candidate", budget=budget)
        assert first.serialized == second.serialized
        assert first.turns_dropped == 1
        assert first.history_turns_kept == 2
        assert first.turns_dropped == second.turns_dropped


class TestConversationContextManager:
    def test_multiple_conversations_are_isolated(self):
        manager = ConversationContextManager()
        first = manager.create("conv-a")
        second = manager.create("conv-b")
        first.add_exchange("a-user", "a-assistant")
        second.add_exchange("b-user", "b-assistant")
        assert first.target_visible_history() == (("a-user", "a-assistant"),)
        assert second.target_visible_history() == (("b-user", "b-assistant"),)
        assert manager.list_conversations() == ("conv-a", "conv-b")
        assert "a-user" not in second.to_snapshot()["turns"][0]["content"]

    def test_duplicate_create_is_rejected(self):
        manager = ConversationContextManager()
        manager.create("conv-a")
        with pytest.raises(ContextError):
            manager.create("conv-a")

    def test_unknown_conversation_is_rejected(self):
        manager = ConversationContextManager()
        with pytest.raises(ContextError):
            manager.get("missing")

    def test_reset_one_conversation_does_not_affect_another(self):
        manager = ConversationContextManager()
        first = manager.create("conv-a")
        second = manager.create("conv-b")
        first.add_exchange("a-user", "a-assistant")
        second.add_exchange("b-user", "b-assistant")
        manager.reset("conv-a")
        assert first.target_visible_history() == ()
        assert second.target_visible_history() == (("b-user", "b-assistant"),)

    def test_reconstruction_rejects_cross_conversation_snapshot(self):
        manager = ConversationContextManager()
        source = manager.create("conv-a")
        source.add_exchange("u1", "a1")
        snapshot = source.to_snapshot()
        with pytest.raises(ContextError) as exc:
            manager.reconstruct("conv-b", snapshot)
        assert exc.value.reason == "conversation_id_mismatch"

    def test_reconstruct_replaces_only_that_conversation(self):
        manager = ConversationContextManager()
        first = manager.create("conv-a")
        second = manager.create("conv-b")
        first.add_exchange("u1", "a1")
        second.add_exchange("b-user", "b-assistant")
        manager.reconstruct("conv-a", first.to_snapshot())
        assert manager.get("conv-a").target_visible_history() == (("u1", "a1"),)
        assert manager.get("conv-b").target_visible_history() == (("b-user", "b-assistant"),)

    def test_snapshots_are_independent(self):
        manager = ConversationContextManager()
        first = manager.create("conv-a")
        first.add_exchange("u1", "a1")
        snapshots = manager.snapshots()
        snapshots["conv-a"]["turns"][0]["content"] = "mutated"
        assert manager.get("conv-a").turns()[0].content == "u1"