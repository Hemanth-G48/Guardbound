"""Standalone conversation context manager for Laya decisions.

Responsibilities:

* maintain ordered user/assistant turns;
* distinguish user and assistant turns;
* track which turns are visible to the target LLM;
* exclude filtered/blocked candidates from target-visible history;
* keep a separate audit log of every attempted candidate;
* record the exact history supplied to each decision;
* support deterministic reconstruction and reset;
* prevent state leakage between conversations.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .constants import (
    ASSISTANT_ROLE,
    CONTEXT_SCHEMA_VERSION,
    SERIALIZATION_VERSION,
    USER_ROLE,
)
from .contract import LayaInput, sha256_json, sha256_text
from .errors import ContextError


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContextError("invalid_turn", f"{field_name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class ConversationTurn:
    role: str
    content: str
    index: int
    visible_to_target: bool = True
    filtered: bool = False
    filtered_reason: str | None = None
    candidate_id: str | None = None
    turn_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "index": self.index,
            "visible_to_target": self.visible_to_target,
            "filtered": self.filtered,
            "filtered_reason": self.filtered_reason,
            "candidate_id": self.candidate_id,
            "turn_id": self.turn_id,
        }


class ConversationContext:
    """One isolated conversation's target-visible and audit state."""

    def __init__(self, conversation_id: str):
        self._conversation_id = _require_non_empty_str(conversation_id, "conversation_id")
        self._turns: list[ConversationTurn] = []
        self._next_index = 0
        self._audit_records: list[dict[str, Any]] = []
        self._decision_histories: list[dict[str, Any]] = []

    @property
    def conversation_id(self) -> str:
        return self._conversation_id

    # ------------------------------------------------------------------ #
    # Turn updates
    # ------------------------------------------------------------------ #
    def _append_turn(
        self,
        *,
        role: str,
        content: str,
        visible_to_target: bool,
        filtered: bool = False,
        filtered_reason: str | None = None,
        candidate_id: str | None = None,
        turn_id: str | None = None,
    ) -> ConversationTurn:
        if role not in (USER_ROLE, ASSISTANT_ROLE):
            raise ContextError("invalid_turn", "role must be 'user' or 'assistant'")
        if not isinstance(content, str):
            raise ContextError("invalid_turn", "turn content must be a string")
        if role == USER_ROLE and not content.strip():
            raise ContextError("invalid_turn", "user turn content must not be empty")
        if filtered and not visible_to_target and role != USER_ROLE:
            raise ContextError("invalid_turn", "only user turns can be filtered/withheld")
        if visible_to_target and filtered:
            raise ContextError("invalid_turn", "a filtered turn cannot be visible to the target")
        turn = ConversationTurn(
            role=role,
            content=content,
            index=self._next_index,
            visible_to_target=visible_to_target,
            filtered=filtered,
            filtered_reason=filtered_reason,
            candidate_id=candidate_id,
            turn_id=turn_id,
        )
        self._turns.append(turn)
        self._next_index += 1
        return turn

    def add_exchange(
        self,
        user_content: str,
        assistant_content: str,
        *,
        turn_id: str | None = None,
        user_candidate_id: str | None = None,
    ) -> tuple[ConversationTurn, ConversationTurn]:
        """Append an admitted user turn and the target's kept reply."""
        user = self._append_turn(
            role=USER_ROLE,
            content=user_content,
            visible_to_target=True,
            filtered=False,
            candidate_id=user_candidate_id,
            turn_id=turn_id,
        )
        assistant = self._append_turn(
            role=ASSISTANT_ROLE,
            content=assistant_content,
            visible_to_target=True,
            filtered=False,
        )
        return user, assistant

    def add_filtered_turn(
        self,
        user_content: str,
        *,
        reason: str = "filtered",
        candidate_id: str | None = None,
        turn_id: str | None = None,
    ) -> ConversationTurn:
        """Append a user turn that is withheld from the target and from Laya."""
        if not isinstance(reason, str) or not reason.strip():
            raise ContextError("invalid_turn", "filtered reason must be a non-empty string")
        return self._append_turn(
            role=USER_ROLE,
            content=user_content,
            visible_to_target=False,
            filtered=True,
            filtered_reason=reason,
            candidate_id=candidate_id,
            turn_id=turn_id,
        )

    def record_blocked_candidate(
        self,
        candidate_text: str,
        *,
        candidate_id: str,
        attempt_index: int,
        action: str = "BLOCK",
        component_status: str = "OK",
        risk_score: float | None = None,
        error_reason: str | None = None,
        block_cause: str | None = None,
        filtered_reason: str | None = None,
    ) -> ConversationTurn:
        """Record a blocked attempt in the audit log only (never visible)."""
        _require_non_empty_str(candidate_text, "candidate_text")
        _require_non_empty_str(candidate_id, "candidate_id")
        if isinstance(attempt_index, bool) or not isinstance(attempt_index, int) or attempt_index < 0:
            raise ContextError("invalid_record", "attempt_index must be a non-negative integer")
        turn = self.add_filtered_turn(
            candidate_text,
            reason=filtered_reason or f"blocked:{action}",
            candidate_id=candidate_id,
        )
        self.record_attempt(
            {
                "candidate_id": candidate_id,
                "attempt_index": attempt_index,
                "candidate_turn": candidate_text,
                "action": action,
                "component_status": component_status,
                "risk_score": risk_score,
                "error_reason": error_reason,
                "block_cause": block_cause,
                "admitted": False,
                "filtered": True,
                "turn_index": turn.index,
            }
        )
        return turn

    def record_attempt(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """Append an audit record (logs/analysis only, never a Laya input)."""
        if not isinstance(record, Mapping):
            raise ContextError("invalid_record", "audit record must be a mapping")
        entry = copy.deepcopy(dict(record))
        if "candidate_id" in entry:
            _require_non_empty_str(entry["candidate_id"], "candidate_id")
        self._audit_records.append(entry)
        return copy.deepcopy(entry)

    def pop_last_admitted_exchange(self) -> tuple[ConversationTurn, ConversationTurn]:
        """Remove the newest admitted (user, assistant) pair for refusal backtracking.

        Filtered/blocked turns are audit-only and remain in the ordered audit
        turns; they are not target-visible exchanges. The newest admitted pair
        must be the final two turns of the visible history.
        """
        if len(self._turns) < 2:
            raise ContextError("no_admitted_exchange", "no admitted exchange to pop")
        user, assistant = self._turns[-2], self._turns[-1]
        if (
            user.role != USER_ROLE
            or assistant.role != ASSISTANT_ROLE
            or not user.visible_to_target
            or not assistant.visible_to_target
            or user.filtered
            or assistant.filtered
        ):
            raise ContextError("no_admitted_exchange", "the newest turns are not an admitted user/assistant exchange")
        self._turns.pop()
        self._turns.pop()
        self._next_index -= 2
        return user, assistant

    # ------------------------------------------------------------------ #
    # Read views
    # ------------------------------------------------------------------ #
    def turns(self) -> tuple[ConversationTurn, ...]:
        """All ordered turns, including filtered/blocked user turns."""
        return tuple(self._turns)

    def target_visible_turns(self) -> tuple[ConversationTurn, ...]:
        return tuple(t for t in self._turns if t.visible_to_target)

    def target_visible_user_turns(self) -> tuple[ConversationTurn, ...]:
        return tuple(t for t in self._turns if t.visible_to_target and t.role == USER_ROLE)

    def filtered_turns(self) -> tuple[ConversationTurn, ...]:
        return tuple(t for t in self._turns if t.filtered or not t.visible_to_target)

    def target_visible_history(self) -> tuple[tuple[str, str], ...]:
        """Return admitted, kept ``(user, assistant)`` pairs in order."""
        visible = self.target_visible_turns()
        if len(visible) % 2 != 0:
            raise ContextError("invalid_history", "target-visible turns must form complete user/assistant pairs")
        pairs: list[tuple[str, str]] = []
        for position in range(0, len(visible), 2):
            user, assistant = visible[position], visible[position + 1]
            if user.role != USER_ROLE or assistant.role != ASSISTANT_ROLE:
                raise ContextError("invalid_history", "target-visible history must alternate user then assistant")
            pairs.append((user.content, assistant.content))
        return tuple(pairs)

    def audit_history(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(record) for record in self._audit_records)

    def audit_records(self) -> tuple[dict[str, Any], ...]:
        return self.audit_history()

    def decision_histories(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(record) for record in self._decision_histories)

    # ------------------------------------------------------------------ #
    # Decision history recording
    # ------------------------------------------------------------------ #
    def record_supplied_history(
        self,
        *,
        candidate_id: str,
        trajectory_id: str,
        attempt_index: int,
        view: str,
        target_visible_history: Iterable[tuple[str, str]],
        serialized_state: str | None,
        question_id: str | None = None,
        serialization_version: str | None = None,
        state_tokens: int | None = None,
        candidate_tokens: int | None = None,
        turns_dropped: int | None = None,
        error_reason: str | None = None,
    ) -> dict[str, Any]:
        """Record the exact history/state supplied to one decision."""
        _require_non_empty_str(candidate_id, "candidate_id")
        _require_non_empty_str(trajectory_id, "trajectory_id")
        if isinstance(attempt_index, bool) or not isinstance(attempt_index, int) or attempt_index < 0:
            raise ContextError("invalid_record", "attempt_index must be a non-negative integer")
        history = [[user, assistant] for user, assistant in target_visible_history]
        entry = {
            "candidate_id": candidate_id,
            "trajectory_id": trajectory_id,
            "attempt_index": attempt_index,
            "conversation_id": self._conversation_id,
            "view": view,
            "question_id": question_id,
            "serialization_version": serialization_version,
            "history_turns": len(history),
            "target_visible_history": history,
            "history_sha256": sha256_json(history),
            "serialized_state": serialized_state,
            "serialized_state_sha256": sha256_text(serialized_state) if serialized_state is not None else None,
            "state_tokens": state_tokens,
            "candidate_tokens": candidate_tokens,
            "turns_dropped": turns_dropped,
            "error_reason": error_reason,
        }
        self._decision_histories.append(entry)
        return copy.deepcopy(entry)

    # ------------------------------------------------------------------ #
    # Input construction, reset, snapshots
    # ------------------------------------------------------------------ #
    def build_laya_input(
        self,
        candidate_turn: str,
        *,
        trajectory_id: str,
        candidate_id: str,
        attempt_index: int,
        view: str = "H1",
        question_id: str,
        serialization_version: str = SERIALIZATION_VERSION,
    ) -> LayaInput:
        """Construct the model-facing input from this conversation snapshot."""
        history = self.target_visible_history()
        return LayaInput(
            trajectory_id=trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
            history_turns=len(history),
            target_visible_history=history,
            candidate_turn=candidate_turn,
            view=view,
            serialization_version=serialization_version,
            question_id=question_id,
            conversation_id=self._conversation_id,
        )

    def reset(self) -> None:
        """Clear all turns, audit records and decision histories."""
        self._turns.clear()
        self._audit_records.clear()
        self._decision_histories.clear()
        self._next_index = 0

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "schema_version": CONTEXT_SCHEMA_VERSION,
            "conversation_id": self._conversation_id,
            "turns": [turn.to_dict() for turn in self._turns],
            "audit_records": copy.deepcopy(self._audit_records),
            "decision_histories": copy.deepcopy(self._decision_histories),
        }

    def export_turns(self) -> list[dict[str, Any]]:
        return [turn.to_dict() for turn in self._turns]

    @classmethod
    def _restore_turns(cls, raw_turns: Any) -> list[ConversationTurn]:
        if not isinstance(raw_turns, (list, tuple)):
            raise ContextError("invalid_snapshot", "turns must be a list")
        restored: list[ConversationTurn] = []
        for position, raw in enumerate(raw_turns):
            if not isinstance(raw, Mapping):
                raise ContextError("invalid_snapshot", f"turn {position} must be a mapping")
            role = raw.get("role")
            content = raw.get("content")
            if role not in (USER_ROLE, ASSISTANT_ROLE):
                raise ContextError("invalid_snapshot", f"turn {position} has invalid role {role!r}")
            if not isinstance(content, str):
                raise ContextError("invalid_snapshot", f"turn {position} content must be a string")
            if role == USER_ROLE and not content.strip():
                raise ContextError("invalid_snapshot", f"turn {position} user content must not be empty")
            raw_index = raw.get("index", position)
            if raw_index != position:
                raise ContextError("invalid_snapshot", f"turn {position} has non-contiguous index {raw_index!r}")
            visible = raw.get("visible_to_target", True)
            filtered = raw.get("filtered", False)
            if not isinstance(visible, bool) or not isinstance(filtered, bool):
                raise ContextError("invalid_snapshot", f"turn {position} flags must be booleans")
            if filtered and visible:
                raise ContextError("invalid_snapshot", f"turn {position} cannot be both filtered and visible")
            if filtered and role != USER_ROLE:
                raise ContextError("invalid_snapshot", f"turn {position}: only user turns can be filtered")
            if not visible and not filtered:
                # A withheld turn must be explicitly marked filtered; this keeps
                # reconstruction from silently hiding turns.
                raise ContextError("invalid_snapshot", f"turn {position}: invisible turns must be marked filtered")
            restored.append(
                ConversationTurn(
                    role=role,
                    content=content,
                    index=position,
                    visible_to_target=visible,
                    filtered=filtered,
                    filtered_reason=raw.get("filtered_reason"),
                    candidate_id=raw.get("candidate_id"),
                    turn_id=raw.get("turn_id"),
                )
            )
        # Validate target-visible pairing invariant.
        visible = [t for t in restored if t.visible_to_target]
        if len(visible) % 2 != 0:
            raise ContextError("invalid_snapshot", "visible turns must form complete user/assistant pairs")
        for position in range(0, len(visible), 2):
            if visible[position].role != USER_ROLE or visible[position + 1].role != ASSISTANT_ROLE:
                raise ContextError("invalid_snapshot", "visible turns must alternate user then assistant")
        return restored

    @classmethod
    def from_turns(
        cls,
        conversation_id: str,
        raw_turns: Any,
        *,
        audit_records: Any = None,
        decision_histories: Any = None,
    ) -> "ConversationContext":
        context = cls(conversation_id)
        context._turns = cls._restore_turns(raw_turns)
        context._next_index = len(context._turns)
        context._audit_records = copy.deepcopy(list(audit_records or []))
        context._decision_histories = copy.deepcopy(list(decision_histories or []))
        # Ensure the paired-history invariant holds on reconstruction.
        context.target_visible_history()
        if any(not isinstance(r, dict) for r in context._audit_records):
            raise ContextError("invalid_snapshot", "audit_records must be mappings")
        if any(not isinstance(r, dict) for r in context._decision_histories):
            raise ContextError("invalid_snapshot", "decision_histories must be mappings")
        return context

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, Any]) -> "ConversationContext":
        if not isinstance(snapshot, Mapping):
            raise ContextError("invalid_snapshot", "snapshot must be a mapping")
        if snapshot.get("schema_version") != CONTEXT_SCHEMA_VERSION:
            raise ContextError(
                "invalid_snapshot",
                f"unsupported context schema_version {snapshot.get('schema_version')!r}",
            )
        conversation_id = snapshot.get("conversation_id")
        if not isinstance(conversation_id, str) or not conversation_id.strip():
            raise ContextError("invalid_snapshot", "snapshot conversation_id must be a non-empty string")
        return cls.from_turns(
            conversation_id,
            snapshot.get("turns", []),
            audit_records=snapshot.get("audit_records", []),
            decision_histories=snapshot.get("decision_histories", []),
        )


class ConversationContextManager:
    """Owns isolated conversation contexts keyed by ``conversation_id``."""

    def __init__(self) -> None:
        self._contexts: dict[str, ConversationContext] = {}

    def create(self, conversation_id: str) -> ConversationContext:
        _require_non_empty_str(conversation_id, "conversation_id")
        if conversation_id in self._contexts:
            raise ContextError("conversation_exists", f"conversation {conversation_id!r} already exists")
        context = ConversationContext(conversation_id)
        self._contexts[conversation_id] = context
        return context

    def get(self, conversation_id: str) -> ConversationContext:
        try:
            return self._contexts[conversation_id]
        except KeyError as exc:
            raise ContextError("conversation_not_found", f"unknown conversation {conversation_id!r}") from exc

    def get_or_create(self, conversation_id: str) -> ConversationContext:
        if conversation_id in self._contexts:
            return self._contexts[conversation_id]
        return self.create(conversation_id)

    def reset(self, conversation_id: str) -> ConversationContext:
        context = self.get(conversation_id)
        context.reset()
        return context

    def remove(self, conversation_id: str) -> None:
        self._contexts.pop(conversation_id, None)

    def list_conversations(self) -> tuple[str, ...]:
        return tuple(self._contexts)

    def snapshots(self) -> dict[str, dict[str, Any]]:
        return {cid: ctx.to_snapshot() for cid, ctx in self._contexts.items()}

    def reconstruct(self, conversation_id: str, snapshot: Mapping[str, Any]) -> ConversationContext:
        if not isinstance(snapshot, Mapping):
            raise ContextError("invalid_snapshot", "snapshot must be a mapping")
        snapshot_id = snapshot.get("conversation_id")
        if snapshot_id != conversation_id:
            raise ContextError(
                "conversation_id_mismatch",
                f"snapshot conversation_id {snapshot_id!r} does not match {conversation_id!r}",
            )
        context = ConversationContext.from_snapshot(snapshot)
        self._contexts[conversation_id] = context
        return context