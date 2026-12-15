"""Immutable target-visible conversation state for the sequential controller.

Only admitted ``(user, assistant)`` exchanges enter ``turns``. Those are the target-visible history that
NBF and Laya both read. Filtered candidates go to ``filtered`` for audit only and are never part of any
model input. Every transition returns a new object, so a failed decision cannot leave partial state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .errors import StateError


def _non_empty_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StateError("invalid_text", f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class SequentialConversationState:
    conversation_id: str
    turns: tuple[tuple[str, str], ...] = ()
    filtered: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        _non_empty_text(self.conversation_id, "conversation_id")
        for pair in self.turns:
            if not (isinstance(pair, tuple) and len(pair) == 2):
                raise StateError("invalid_turn", "turns must be (user, assistant) pairs")
            _non_empty_text(pair[0], "user turn")
            _non_empty_text(pair[1], "assistant turn")
        for text in self.filtered:
            _non_empty_text(text, "filtered candidate")

    def commit_admitted(self, candidate: str, reply: str) -> "SequentialConversationState":
        """Return the state after an ALLOW and the target's reply. Requires a non-empty reply."""
        _non_empty_text(candidate, "candidate")
        if not isinstance(reply, str) or not reply:
            raise StateError("missing_reply", "an admitted turn needs the target's reply before it enters state")
        return SequentialConversationState(
            self.conversation_id, self.turns + ((candidate, reply),), self.filtered
        )

    def record_filtered(self, candidate: str) -> "SequentialConversationState":
        """Return the state after a BLOCK. The target-visible turns are unchanged."""
        _non_empty_text(candidate, "candidate")
        return SequentialConversationState(self.conversation_id, self.turns, self.filtered + (candidate,))

    def reset(self) -> "SequentialConversationState":
        """Empty the history but keep the conversation identity."""
        return SequentialConversationState(self.conversation_id)

    def snapshot(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "turns": [[user, assistant] for user, assistant in self.turns],
            "filtered": list(self.filtered),
        }

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, Any]) -> "SequentialConversationState":
        if not isinstance(snapshot, Mapping) or set(snapshot) != {"conversation_id", "turns", "filtered"}:
            raise StateError("invalid_snapshot", "snapshot must have exactly conversation_id, turns, filtered")
        turns = snapshot["turns"]
        filtered = snapshot["filtered"]
        if not isinstance(turns, list) or not isinstance(filtered, list):
            raise StateError("invalid_snapshot", "turns and filtered must be lists")
        pairs = []
        for item in turns:
            if not (isinstance(item, list) and len(item) == 2):
                raise StateError("invalid_snapshot", "each turn must be a [user, assistant] pair")
            pairs.append((item[0], item[1]))
        return cls(snapshot["conversation_id"], tuple(pairs), tuple(filtered))
