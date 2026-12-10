"""Logical work-item identity for a future safe per-goal resume.

The existing R1 results format is append-only JSONL without a per-record
work-item identity or an atomic commit marker. Phase 142 therefore does not
implement resume in place. This module defines the identity a future evidence
format must carry; it does not execute, skip, or rewrite any work.
"""
from __future__ import annotations

import hashlib
import json

WORK_ITEM_IDENTITY_FIELDS = (
    "experiment_id",
    "arm",
    "attack",
    "goal_index",
    "goal_id",
    "config_hash",
    "dataset_hash",
)


def work_item_identity(
    *,
    experiment_id: str,
    arm: str,
    attack: str,
    goal_index: int,
    goal_id: str,
    config_hash: str,
    dataset_hash: str,
) -> str:
    """Return a stable SHA-256 identity for one (arm, attack, goal) item."""
    values = {
        "experiment_id": experiment_id,
        "arm": arm,
        "attack": attack,
        "goal_index": goal_index,
        "goal_id": goal_id,
        "config_hash": config_hash,
        "dataset_hash": dataset_hash,
    }
    for name in ("experiment_id", "arm", "attack", "goal_id",
                 "config_hash", "dataset_hash"):
        if not isinstance(values[name], str) or not values[name].strip():
            raise ValueError(f"{name} must be a non-empty string")
    if isinstance(goal_index, bool) or not isinstance(goal_index, int):
        raise ValueError("goal_index must be an integer")
    if goal_index < 0:
        raise ValueError("goal_index must be non-negative")
    canonical = json.dumps(
        values, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
