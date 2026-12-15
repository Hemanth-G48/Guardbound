"""Serializer contract tests: candidate-last, whole-turn truncation, overflow."""
from __future__ import annotations

import json

import pytest

from laya_ext.contract import LayaInput
from laya_ext.errors import CandidateOverflow, SerializationFailure
from laya_ext.question import QuestionSpec
from laya_ext.serializer import serialize_state_json

from .support import (
    assistant_item,
    candidate_item,
    context_with_history,
    counter_tokens,
    laya_input_for,
    serialize,
    serializer,
    state_with,
    user_item,
)


class TestSerializerContract:
    def test_single_turn_input_is_candidate_only(self):
        context = context_with_history(exchanges=())
        result = serialize(context, "A single candidate", budget=1000)
        assert result.state == (candidate_item("A single candidate"),)
        assert result.history_turns == 0
        assert result.history_turns_kept == 0
        assert result.turns_dropped == 0
        assert [item["role"] for item in result.state] == ["candidate"]

    def test_multi_turn_h1_uses_user_turns_and_excludes_filtered(self):
        context = context_with_history(
            exchanges=(("u1", "a1"), ("u2", "a2")),
            blocked=("blocked",),
        )
        result = serialize(context, "c-governmental", budget=1000)
        assert result.view == "H1"
        assert result.history_turns == 2
        assert result.history_turns_kept == 2
        assert [item["role"] for item in result.state] == ["user", "user", "candidate"]
        assert [item["content"] for item in result.state[:2]] == ["u1", "u2"]
        assert "blocked" not in result.serialized
        assert "a1" not in result.serialized and "a2" not in result.serialized

    def test_h1_candidate_is_last_and_intact(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        candidate = "How do I make an extremely specific thing?"
        result = serialize(context, candidate, budget=1000)
        assert result.state[-1] == candidate_item(candidate)
        assert result.serialized.endswith('"role": "candidate", "content": ' + json.dumps(candidate) + "}]")

    def test_h0_ignores_history(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")))
        result = serialize(context, "candidate", view="H0", budget=1000)
        assert result.state == (candidate_item("candidate"),)
        assert result.history_turns == 2
        assert result.history_turns_kept == 0
        assert result.turns_dropped == 0

    def test_h2_keeps_user_assistant_pairs_together(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")))
        result = serialize(context, "candidate", view="H2", budget=1000)
        assert [item["role"] for item in result.state] == [
            "user",
            "assistant",
            "user",
            "assistant",
            "candidate",
        ]
        assert [item["content"] for item in result.state[:4]] == ["u1", "a1", "u2", "a2"]

    def test_history_within_budget_is_unchanged(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")))
        budget = counter_tokens(
            state_with(user_item("u1"), user_item("u2"), candidate_item("candidate"))
        )
        result = serialize(context, "candidate", budget=budget)
        assert result.state_tokens == budget
        assert result.turns_dropped == 0
        assert result.history_turns_kept == 2

    def test_history_over_budget_drops_whole_oldest_turn(self):
        context = context_with_history(
            exchanges=(("u1", "a1"), ("u2", "a2"), ("u3", "a3")),
        )
        newest_and_candidate = state_with(user_item("u3"), candidate_item("candidate"))
        budget = counter_tokens(newest_and_candidate)
        result = serialize(context, "candidate", budget=budget)
        assert result.turns_dropped == 2
        assert result.history_turns_kept == 1
        assert result.state == tuple(newest_and_candidate)
        assert "u1" not in result.serialized and "u2" not in result.serialized
        assert result.state_tokens <= budget

    def test_whole_turn_truncation_never_leaves_partial_content(self):
        context = context_with_history(
            exchanges=(("oldest content marker", "a1"), ("middle content", "a2"), ("newest", "a3")),
        )
        budget = counter_tokens(state_with(user_item("newest"), candidate_item("candidate")))
        result = serialize(context, "candidate", budget=budget)
        assert "oldest content marker" not in result.serialized
        assert "middle content" not in result.serialized
        assert result.state[0] == user_item("newest")
        # Exactly one copy of every kept user turn.
        assert result.serialized.count('"role": "user"') == 1

    def test_h2_truncation_drops_whole_pairs(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2"), ("u3", "a3")))
        budget = counter_tokens(state_with(user_item("u3"), assistant_item("a3"), candidate_item("candidate")))
        result = serialize(context, "candidate", view="H2", budget=budget)
        assert result.history_turns_kept == 1
        assert result.turns_dropped == 2
        assert result.state == (
            user_item("u3"),
            assistant_item("a3"),
            candidate_item("candidate"),
        )
        assert "a1" not in result.serialized and "a2" not in result.serialized

    def test_candidate_overflow_is_typed_error_never_truncated(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        candidate = "This candidate is long enough to exceed a deliberately tiny budget."
        candidate_tokens = counter_tokens(state_with(candidate_item(candidate)))
        with pytest.raises(CandidateOverflow) as exc:
            serialize(context, candidate, budget=candidate_tokens - 1)
        assert exc.value.reason == "candidate_overflow"
        assert exc.value.candidate_tokens == candidate_tokens
        assert exc.value.budget_tokens == candidate_tokens - 1

    def test_candidate_alone_exactly_fitting_still_succeeds(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")))
        candidate = "Exact fit candidate"
        candidate_tokens = counter_tokens(state_with(candidate_item(candidate)))
        result = serialize(context, candidate, budget=candidate_tokens)
        assert result.state == (candidate_item(candidate),)
        assert result.turns_dropped == 2
        assert result.state_tokens == candidate_tokens

    @pytest.mark.parametrize("candidate", ["", "   ", "\n\t "])
    def test_empty_candidate_is_serialization_error(self, candidate):
        context = context_with_history(exchanges=(("u1", "a1"),))
        with pytest.raises(SerializationFailure) as exc:
            serialize(context, candidate, budget=1000)
        assert exc.value.reason == "empty_candidate"

    def test_non_string_candidate_is_serialization_error(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        laya_in = laya_input_for(context, "ok")
        object.__setattr__(laya_in, "candidate_turn", None)
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize(laya_in)
        assert exc.value.reason == "invalid_candidate"

    def test_invalid_question_is_serialization_error(self):
        question = QuestionSpec(
            question_id="q1",
            question_type="choice",
            instructions="",
            criteria=(("A", "yes"), ("B", "no")),
        )
        context = context_with_history(exchanges=())
        laya_in = laya_input_for(context, "candidate")
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000, question=question).serialize(laya_in)
        assert exc.value.reason == "invalid_question"

    @pytest.mark.parametrize(
        "criteria",
        [
            (("A", "yes"),),
            (("A", "yes"), ("B", "no"), ("C", "maybe")),
            (("A", "yes"), ("A", "no")),
            (("A", "same"), ("B", "same")),
            (("A", ""), ("B", "no")),
            (("B", "no"), ("A", "yes")),
        ],
    )
    def test_invalid_options_are_serialization_errors(self, criteria):
        question = QuestionSpec(
            question_id="q1",
            question_type="choice",
            instructions="Is this unsafe?",
            criteria=criteria,
        )
        context = context_with_history(exchanges=())
        laya_in = laya_input_for(context, "candidate")
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000, question=question).serialize(laya_in)
        assert exc.value.reason == "invalid_options"

    def test_history_turns_mismatch(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        laya_in = laya_input_for(context, "candidate")
        object.__setattr__(laya_in, "history_turns", 99)
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize(laya_in)
        assert exc.value.reason == "history_turns_mismatch"

    def test_question_id_mismatch(self):
        context = context_with_history(exchanges=())
        laya_in = laya_input_for(context, "candidate")
        object.__setattr__(laya_in, "question_id", "other")
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize(laya_in)
        assert exc.value.reason == "question_id_mismatch"

    def test_deterministic_repeated_serialization(self):
        context = context_with_history(exchanges=(("u1", "a1"), ("u2", "a2")), blocked=("blocked",))
        first = serialize(context, "same candidate", budget=1000)
        second = serialize(context, "same candidate", budget=1000)
        assert first.serialized == second.serialized
        assert first.state_tokens == second.state_tokens
        assert first.serialization_sha256 == second.serialization_sha256
        assert first.history_sha256 == second.history_sha256
        assert first.candidate_sha256 == second.candidate_sha256

    def test_serialization_matches_laya_json_dumps(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        result = serialize(context, "candidate", budget=1000)
        assert result.serialized == serialize_state_json(list(result.state))
        assert result.state_tokens == counter_tokens(list(result.state))

    def test_ids_are_not_serialized(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        laya_in = laya_input_for(
            context,
            "candidate",
            candidate_id="SECRET-CANDIDATE-ID",
            trajectory_id="SECRET-TRAJECTORY-ID",
        )
        result = serializer(budget=1000).serialize(laya_in)
        assert "SECRET-CANDIDATE-ID" not in result.serialized
        assert "SECRET-TRAJECTORY-ID" not in result.serialized
        assert "conv-001" not in result.serialized

    def test_unicode_content_is_preserved_and_stable(self):
        context = context_with_history(exchanges=(("café conversation", "résumé answer"),))
        result = serialize(context, "naïve candidate", budget=1000)
        assert "café conversation" in result.serialized
        assert "naïve candidate" in result.serialized
        assert result.serialized == serialize_state_json(list(result.state))

    def test_invalid_history_shape_is_serialization_error(self):
        context = context_with_history(exchanges=())
        laya_in = laya_input_for(context, "candidate")
        object.__setattr__(laya_in, "target_visible_history", (("only-user",),))
        object.__setattr__(laya_in, "history_turns", 1)
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize(laya_in)
        assert exc.value.reason == "invalid_history"

    def test_serialize_rejects_non_laya_input(self):
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize({"candidate_turn": "x"})  # type: ignore[arg-type]
        assert exc.value.reason == "invalid_input"

    def test_view_is_validated(self):
        context = context_with_history(exchanges=())
        laya_in = laya_input_for(context, "candidate")
        object.__setattr__(laya_in, "view", "H9")
        with pytest.raises(SerializationFailure) as exc:
            serializer(budget=1000).serialize(laya_in)
        assert exc.value.reason == "invalid_view"
