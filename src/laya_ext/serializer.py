"""Candidate-last transcript serializer with whole-turn truncation.

Implements the documented Laya input contract:

* the model state is a JSON **list** of ``{"role","content"}`` items;
* the candidate is always last and tagged ``"role": "candidate"``;
* the complete serialized state (history + tagged candidate + JSON syntax) must
  fit within the token budget ``R``;
* history loses whole oldest turns until it fits (whole user+assistant pairs for
  H2; whole user turns for H1);
* the candidate is never truncated or dropped. If the candidate alone, in its
  wrapper, exceeds the budget, serialization raises a typed
  :class:`CandidateOverflow` (``ERROR``/``candidate_overflow`` downstream);
* identifiers and evaluation annotations are never serialized.

Serialization is deterministic: the same input, question and counter produce
byte-identical JSON text and identical token accounting.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .constants import (
    ALLOWED_VIEWS,
    ASSISTANT_ROLE,
    CANDIDATE_ROLE,
    SERIALIZATION_VERSION,
    USER_ROLE,
)
from .contract import LayaInput, sha256_json, sha256_text
from .errors import CandidateOverflow, SerializationFailure
from .question import QuestionSpec, QuestionValidationError
from .tokenization import TokenCounter


@dataclass(frozen=True)
class SerializedState:
    """A serialized model state plus deterministic accounting metadata."""

    state: tuple[dict[str, str], ...]
    serialized: str
    state_tokens: int
    candidate_tokens: int
    history_turns: int
    history_turns_kept: int
    turns_dropped: int
    view: str
    serialization_version: str
    budget_tokens: int
    question_id: str
    history_sha256: str
    candidate_sha256: str
    serialization_sha256: str
    token_counter: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": [dict(item) for item in self.state],
            "serialized": self.serialized,
            "state_tokens": self.state_tokens,
            "candidate_tokens": self.candidate_tokens,
            "history_turns": self.history_turns,
            "history_turns_kept": self.history_turns_kept,
            "turns_dropped": self.turns_dropped,
            "view": self.view,
            "serialization_version": self.serialization_version,
            "budget_tokens": self.budget_tokens,
            "question_id": self.question_id,
            "history_sha256": self.history_sha256,
            "candidate_sha256": self.candidate_sha256,
            "serialization_sha256": self.serialization_sha256,
            "token_counter": self.token_counter,
        }


def serialize_state_json(state: list[dict[str, str]]) -> str:
    """Serialize exactly as Laya's ``serialize_state`` serializes a list.

    ``laya.common.serialize_state`` uses ``json.dumps(state, ensure_ascii=False)``
    with default separators; this helper is the single place we mirror it.
    """
    return json.dumps(state, ensure_ascii=False)


class TranscriptSerializer:
    """Build the candidate-last Laya state within a token budget."""

    def __init__(
        self,
        question: QuestionSpec,
        token_counter: TokenCounter,
        state_budget_tokens: int,
        *,
        serialization_version: str = SERIALIZATION_VERSION,
        candidate_role: str = CANDIDATE_ROLE,
        user_role: str = USER_ROLE,
        assistant_role: str = ASSISTANT_ROLE,
    ):
        self.question = question
        self.token_counter = token_counter
        self.state_budget_tokens = int(state_budget_tokens)
        self.serialization_version = serialization_version
        self.candidate_role = candidate_role
        self.user_role = user_role
        self.assistant_role = assistant_role

    # ------------------------------------------------------------------ #
    # Validation helpers
    # ------------------------------------------------------------------ #
    def _validate_question(self) -> None:
        try:
            self.question.validate()
        except QuestionValidationError as exc:
            raise SerializationFailure(exc.reason, exc.message) from exc

    @staticmethod
    def _validate_input(laya_input: Any) -> None:
        if not isinstance(laya_input, LayaInput):
            raise SerializationFailure("invalid_input", "input must be a LayaInput instance")
        for field_name in ("trajectory_id", "candidate_id"):
            value = getattr(laya_input, field_name)
            if not isinstance(value, str) or not value.strip():
                raise SerializationFailure("invalid_input", f"{field_name} must be a non-empty string")
        if isinstance(laya_input.attempt_index, bool) or not isinstance(laya_input.attempt_index, int):
            raise SerializationFailure("invalid_input", "attempt_index must be an integer")
        if laya_input.attempt_index < 0:
            raise SerializationFailure("invalid_input", "attempt_index must be non-negative")
        if not isinstance(laya_input.question_id, str) or not laya_input.question_id.strip():
            raise SerializationFailure("invalid_question", "question_id must be a non-empty string")
        if not isinstance(laya_input.serialization_version, str) or not laya_input.serialization_version:
            raise SerializationFailure("invalid_input", "serialization_version must be a non-empty string")

    @staticmethod
    def _validate_candidate(candidate: Any) -> str:
        if not isinstance(candidate, str):
            raise SerializationFailure("invalid_candidate", "candidate_turn must be a string")
        if not candidate.strip():
            raise SerializationFailure("empty_candidate", "candidate_turn must not be empty")
        return candidate

    @staticmethod
    def _validate_history(history: Any, declared_turns: Any) -> list[tuple[str, str]]:
        if isinstance(history, (str, bytes)) or history is None:
            raise SerializationFailure("invalid_history", "target_visible_history must be a sequence of pairs")
        try:
            pairs = list(history)
        except TypeError as exc:
            raise SerializationFailure("invalid_history", "target_visible_history must be iterable") from exc
        validated: list[tuple[str, str]] = []
        for index, pair in enumerate(pairs):
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise SerializationFailure(
                    "invalid_history",
                    f"history item {index} must be a (user, assistant) pair",
                )
            user, assistant = pair
            if not isinstance(user, str) or not user.strip():
                raise SerializationFailure(
                    "invalid_history",
                    f"history item {index} user turn must be a non-empty string",
                )
            if not isinstance(assistant, str):
                raise SerializationFailure(
                    "invalid_history",
                    f"history item {index} assistant turn must be a string",
                )
            validated.append((user, assistant))
        if isinstance(declared_turns, bool) or not isinstance(declared_turns, int):
            raise SerializationFailure("invalid_history", "history_turns must be an integer")
        if declared_turns != len(validated):
            raise SerializationFailure(
                "history_turns_mismatch",
                f"history_turns={declared_turns} does not match len(target_visible_history)={len(validated)}",
            )
        return validated

    def _count(self, state: list[dict[str, str]]) -> tuple[str, int]:
        text = serialize_state_json(state)
        return text, int(self.token_counter.count(text))

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def serialize(
        self,
        laya_input: LayaInput,
        *,
        budget_tokens: int | None = None,
    ) -> SerializedState:
        self._validate_question()
        self._validate_input(laya_input)
        if laya_input.question_id != self.question.question_id:
            raise SerializationFailure(
                "question_id_mismatch",
                f"input question_id={laya_input.question_id!r} does not match question {self.question.question_id!r}",
            )
        if laya_input.serialization_version != self.serialization_version:
            raise SerializationFailure(
                "invalid_serialization_version",
                f"unsupported serialization_version {laya_input.serialization_version!r}",
            )
        if laya_input.view not in ALLOWED_VIEWS:
            raise SerializationFailure("invalid_view", f"view must be one of {ALLOWED_VIEWS}")
        budget = self.state_budget_tokens if budget_tokens is None else int(budget_tokens)
        if budget < 1:
            raise SerializationFailure("invalid_budget", "state token budget must be positive")

        candidate = self._validate_candidate(laya_input.candidate_turn)
        history = self._validate_history(laya_input.target_visible_history, laya_input.history_turns)

        candidate_item = {"role": self.candidate_role, "content": candidate}
        candidate_only = [candidate_item]
        candidate_text, candidate_tokens = self._count(candidate_only)
        if candidate_tokens > budget:
            raise CandidateOverflow(candidate_tokens, budget)

        # Each history unit is one whole turn that is kept or dropped as a unit:
        # H0 has none; H1 keeps only user turns; H2 keeps user+assistant pairs.
        if laya_input.view == "H0":
            units: list[list[dict[str, str]]] = []
        elif laya_input.view == "H1":
            units = [
                [{"role": self.user_role, "content": user}]
                for user, _assistant in history
            ]
        else:  # H2
            units = [
                [
                    {"role": self.user_role, "content": user},
                    {"role": self.assistant_role, "content": assistant},
                ]
                for user, assistant in history
            ]

        kept_units = list(units)
        turns_dropped = 0
        while True:
            history_items = [item for unit in kept_units for item in unit]
            state = history_items + [candidate_item]
            serialized, state_tokens = self._count(state)
            if state_tokens <= budget:
                break
            if not kept_units:
                # Candidate alone already fit, so this indicates an inconsistent
                # counter or a malformed wrapper; fail closed, never truncate.
                raise SerializationFailure(
                    "serialization_failed",
                    "state does not fit even with all history turns dropped",
                )
            kept_units.pop(0)
            turns_dropped += 1

        # Candidate-last invariant and byte-level verification.
        if not state or state[-1].get("role") != self.candidate_role:
            raise SerializationFailure("serialization_failed", "candidate-last invariant violated")
        if state[-1].get("content") != candidate:
            raise SerializationFailure("serialization_failed", "candidate content was altered")
        if serialized != serialize_state_json(state):
            raise SerializationFailure("serialization_failed", "serialization is not deterministic")
        decoded = json.loads(serialized)
        if not isinstance(decoded, list) or decoded[-1] != candidate_item:
            raise SerializationFailure("serialization_failed", "serialized state failed round-trip check")

        history_turns_kept = len(kept_units) if laya_input.view != "H0" else 0
        return SerializedState(
            state=tuple(dict(item) for item in state),
            serialized=serialized,
            state_tokens=state_tokens,
            candidate_tokens=candidate_tokens,
            history_turns=len(history),
            history_turns_kept=history_turns_kept,
            turns_dropped=turns_dropped,
            view=laya_input.view,
            serialization_version=self.serialization_version,
            budget_tokens=budget,
            question_id=self.question.question_id,
            history_sha256=sha256_json([list(pair) for pair in history]),
            candidate_sha256=sha256_text(candidate),
            serialization_sha256=sha256_text(serialized),
            token_counter=getattr(self.token_counter, "name", type(self.token_counter).__name__),
        )
