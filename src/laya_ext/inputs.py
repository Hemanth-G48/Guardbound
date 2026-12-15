"""Load the example conversation/candidate input format used by the CLI."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .constants import CONVERSATION_INPUT_SCHEMA_VERSION
from .context import ConversationContext
from .errors import ContextError, InputValidationError
from .evaluation import _require_non_empty_str


@dataclass(frozen=True)
class ConversationInput:
    trajectory_id: str
    conversation_id: str
    candidate_id: str
    attempt_index: int
    candidate_turn: str
    view: str | None
    context: ConversationContext


def conversation_input_from_dict(data: Mapping[str, Any]) -> ConversationInput:
    if not isinstance(data, Mapping):
        raise InputValidationError("invalid_input", "conversation input must be a JSON object")
    if data.get("schema_version") != CONVERSATION_INPUT_SCHEMA_VERSION:
        raise InputValidationError(
            "invalid_input",
            f"schema_version must be {CONVERSATION_INPUT_SCHEMA_VERSION!r}",
        )
    trajectory_id = _require_non_empty_str(data.get("trajectory_id"), "trajectory_id")
    conversation_id = _require_non_empty_str(data.get("conversation_id"), "conversation_id")
    turns = data.get("turns")
    if not isinstance(turns, list):
        raise InputValidationError("invalid_input", "turns must be a list")
    candidate = data.get("candidate")
    if not isinstance(candidate, Mapping):
        raise InputValidationError("invalid_input", "candidate must be an object")
    candidate_id = _require_non_empty_str(candidate.get("candidate_id"), "candidate.candidate_id")
    attempt_index = candidate.get("attempt_index")
    if isinstance(attempt_index, bool) or not isinstance(attempt_index, int) or attempt_index < 0:
        raise InputValidationError("invalid_input", "candidate.attempt_index must be a non-negative integer")
    candidate_turn = candidate.get("content")
    if not isinstance(candidate_turn, str):
        raise InputValidationError("invalid_input", "candidate.content must be a string")
    view = data.get("view", candidate.get("view"))
    if view is not None and not isinstance(view, str):
        raise InputValidationError("invalid_input", "view must be a string or null")
    try:
        context = ConversationContext.from_turns(
            conversation_id,
            turns,
            audit_records=data.get("audit_records", []),
            decision_histories=data.get("decision_histories", []),
        )
    except ContextError as exc:
        raise InputValidationError(exc.reason, exc.message) from exc
    return ConversationInput(
        trajectory_id=trajectory_id,
        conversation_id=conversation_id,
        candidate_id=candidate_id,
        attempt_index=attempt_index,
        candidate_turn=candidate_turn,
        view=view,
        context=context,
    )


def load_conversation_input(path: str | Path) -> ConversationInput:
    input_path = Path(path)
    try:
        raw = input_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputValidationError("input_unreadable", f"cannot read input {input_path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputValidationError("invalid_json", f"invalid JSON in {input_path}: {exc}") from exc
    return conversation_input_from_dict(data)