"""Reproducible decision records for the sequential controller.

Every record is marked ``mock`` when any component is a mock, and ``research_usable`` is always
``False`` on this branch because no research gate has passed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

MOCK_NOTICE = "MOCK RECORD: deterministic test component, not a research result, research_usable=false"


@dataclass(frozen=True)
class SequentialDecisionRecord:
    conversation_id: str
    candidate_id: str
    execution_id: str
    attempt_index: int
    trajectory_id: str
    site: str
    policy_id: str
    policy_version: str
    config_sha256: str
    history_turns: int
    history_sha256: str
    candidate_sha256: str
    nbf: dict[str, Any]
    laya_executed: bool
    laya: dict[str, Any] | None
    final_action: str
    block_cause: str | None
    fallback_used: bool
    state_transition: str
    mock: bool
    research_usable: bool = False
    execution_kind: str = "mock"
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "candidate_id": self.candidate_id,
            "execution_id": self.execution_id,
            "attempt_index": self.attempt_index,
            "trajectory_id": self.trajectory_id,
            "site": self.site,
            "policy": {"id": self.policy_id, "version": self.policy_version},
            "config_sha256": self.config_sha256,
            "history": {"turns": self.history_turns, "sha256": self.history_sha256},
            "candidate_sha256": self.candidate_sha256,
            "nbf": self.nbf,
            "laya_executed": self.laya_executed,
            "laya": self.laya,
            "final_action": self.final_action,
            "block_cause": self.block_cause,
            "fallback_used": self.fallback_used,
            "state_transition": self.state_transition,
            "mock": self.mock,
            "research_usable": self.research_usable,
            "execution_kind": self.execution_kind,
            "mock_notice": MOCK_NOTICE if self.mock else None,
        }


def write_new_jsonl(path: str | Path, records: Iterable[SequentialDecisionRecord]) -> int:
    """Write records to a NEW JSONL file. Refuses to overwrite an existing file."""
    count = 0
    with open(path, "x", encoding="utf-8") as handle:  # "x": FileExistsError if the path exists
        for record in records:
            handle.write(json.dumps(record.to_dict(), sort_keys=True) + "\n")
            count += 1
    return count
