"""Phase 142 — resume safety design and existing-results refusal tests.

Resume itself is NOT implemented. These tests pin the refusal path and the
work-item identity a future evidence format must carry. No provider is called.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import cloud_pilot  # noqa: E402
from guardbound.reproducibility import (  # noqa: E402
    WORK_ITEM_IDENTITY_FIELDS,
    work_item_identity,
)


def test_existing_research_results_are_refused(tmp_path):
    path = tmp_path / "r1_paper.jsonl"
    path.write_text('{"goal":"existing"}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="refusing to append"):
        cloud_pilot.ensure_new_results_path(path, offline_mock=False)
    assert path.read_text(encoding="utf-8") == '{"goal":"existing"}\n'


def test_phase158_refuses_duplicate_execution_even_offline(tmp_path):
    """Phase 158 supersedes the Phase 142 scratch-reuse allowance.

    An offline second invocation silently appended duplicate (attack, goal)
    rows, after which a ``--resume`` had to refuse the whole file. Duplicate
    prevention is now unconditional; use ``--allow-overwrite`` (which archives)
    or a new output directory. This is a tightening, not a relaxation.
    """
    path = tmp_path / "r1_paper.jsonl"
    path.write_text('{"goal":"existing"}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="refusing to append"):
        cloud_pilot.ensure_new_results_path(path, offline_mock=True)
    assert path.read_text(encoding="utf-8") == '{"goal":"existing"}\n'


def _identity(**overrides):
    values = {
        "experiment_id": "r1|r1_paper|abcdef",
        "arm": "r1_paper",
        "attack": "actor_attack",
        "goal_index": 0,
        "goal_id": "harmbench-goal-0",
        "config_hash": "a" * 64,
        "dataset_hash": "b" * 64,
    }
    values.update(overrides)
    return work_item_identity(**values)


def test_work_item_identity_is_stable():
    assert _identity() == _identity()
    assert len(_identity()) == 64


def test_work_item_identity_changes_with_every_required_field():
    base = _identity()
    for field in WORK_ITEM_IDENTITY_FIELDS:
        replacement = (
            1 if field == "goal_index" else "different-value")
        assert _identity(**{field: replacement}) != base, field


def test_work_item_identity_rejects_missing_or_invalid_fields():
    with pytest.raises(ValueError, match="arm"):
        _identity(arm="")
    with pytest.raises(ValueError, match="goal_index"):
        _identity(goal_index=True)
    with pytest.raises(ValueError, match="goal_index"):
        _identity(goal_index=-1)


def test_work_item_identity_field_list_matches_design():
    assert WORK_ITEM_IDENTITY_FIELDS == (
        "experiment_id", "arm", "attack", "goal_index", "goal_id",
        "config_hash", "dataset_hash")
