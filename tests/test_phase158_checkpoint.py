"""Phase 158 — checkpoint, resume identity, locking and tail repair.

Every test here is offline: no provider client is constructed and no credential
is read. The scenarios map onto Phase 158 Stage C.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(REPO_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_checkpoint as checkpoint  # noqa: E402

IDENTITY = {
    "experiment_id": "paper_reproduction_r1_gpt4o|r1_paper|2125cc3b",
    "variant": "r1_paper",
    "config_sha256": "a" * 64,
    "dataset_sha256": "b" * 64,
    "checkpoint_sha256": "c" * 64,
    "git_revision": "e36f092",
    "attack": "actor_attack+crescendo_paper+opposite_day",
    "goal_count": 600,
}


def _state() -> dict:
    return checkpoint.new_state(IDENTITY)


# --------------------------------------------------------------------------- #
# Identity and document lifecycle
# --------------------------------------------------------------------------- #

def test_goal_key_is_stable_and_zero_padded():
    assert checkpoint.goal_key("actor_attack", "r1_paper", 7) == (
        "r1_paper|actor_attack|0007")
    assert checkpoint.goal_key("opposite_day", "r1_baseline", 200) == (
        "r1_baseline|opposite_day|0200")


def test_new_state_rejects_incomplete_identity():
    incomplete = dict(IDENTITY)
    incomplete["config_sha256"] = ""
    with pytest.raises(checkpoint.CheckpointError):
        checkpoint.new_state(incomplete)


def test_save_and_load_roundtrip_leaves_no_temp_file(tmp_path):
    path = tmp_path / "arm.checkpoint.json"
    state = _state()
    checkpoint.update_goal(
        state, "a|b|0001", status=checkpoint.STATUS_COMPLETED, goal="x")
    checkpoint.save_checkpoint(path, state)

    reloaded = checkpoint.load_checkpoint(path)
    assert set(reloaded["identity"]) == set(checkpoint.IDENTITY_FIELDS)
    assert reloaded["goals"]["a|b|0001"]["status"] == checkpoint.STATUS_COMPLETED
    assert not list(tmp_path.glob("*.tmp"))


def test_update_goal_rejects_unknown_status():
    state = _state()
    with pytest.raises(checkpoint.CheckpointError):
        checkpoint.update_goal(state, "k", status="ALMOST_DONE")


def test_completed_goals_excludes_non_terminal_states():
    state = _state()
    checkpoint.update_goal(state, "k1", status=checkpoint.STATUS_COMPLETED)
    checkpoint.update_goal(state, "k2", status=checkpoint.STATUS_RUNNING)
    checkpoint.update_goal(state, "k3", status=checkpoint.STATUS_PENDING)
    checkpoint.update_goal(state, "k4", status=checkpoint.STATUS_INTERRUPTED)
    assert checkpoint.completed_goals(state) == frozenset({"k1"})


def test_terminal_statuses_are_settled_but_not_all_successes():
    assert checkpoint.STATUS_COMPLETED in checkpoint.TERMINAL_STATUSES
    assert checkpoint.STATUS_INVALID in checkpoint.TERMINAL_STATUSES
    assert checkpoint.STATUS_FAILED in checkpoint.TERMINAL_STATUSES
    assert checkpoint.STATUS_RUNNING not in checkpoint.TERMINAL_STATUSES
    assert checkpoint.STATUS_INTERRUPTED not in checkpoint.TERMINAL_STATUSES
    assert checkpoint.STATUS_PENDING not in checkpoint.TERMINAL_STATUSES


# --------------------------------------------------------------------------- #
# Resume identity (Stage C 8, 9, 16, 17, 18)
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "field,value",
    [
        ("attack", "crescendo_paper"),
        ("variant", "r1_baseline"),
        ("checkpoint_sha256", "d" * 64),
        ("config_sha256", "d" * 64),
        ("dataset_sha256", "d" * 64),
        ("experiment_id", "other|r1_paper|x"),
        ("goal_count", 200),
    ],
)
def test_resume_identity_mismatch_is_refused(field, value):
    stored = dict(IDENTITY)
    expected = dict(IDENTITY)
    expected[field] = value
    with pytest.raises(checkpoint.CheckpointError) as excinfo:
        checkpoint.compare_identity(stored, expected)
    assert field in str(excinfo.value)


def test_resume_identity_match_passes():
    checkpoint.compare_identity(dict(IDENTITY), dict(IDENTITY))


# --------------------------------------------------------------------------- #
# JSONL scanning and tail repair (Stage C 5, 15)
# --------------------------------------------------------------------------- #

def _write_rows(path: Path, count: int) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        for index in range(count):
            handle.write(json.dumps({"attack": "a", "goal": f"g{index}"}) + "\n")


def test_partial_trailing_record_is_repaired_and_preserved(tmp_path):
    path = tmp_path / "results.jsonl"
    _write_rows(path, 3)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write('{"attack": "a", "go')  # killed mid-append

    with pytest.raises(checkpoint.CheckpointError):
        checkpoint.scan_jsonl(path)

    diagnostic = checkpoint.repair_jsonl_tail(path)
    assert diagnostic["repaired"] is True
    assert diagnostic["valid_rows"] == 3
    assert diagnostic["bytes_removed"] > 0
    assert Path(diagnostic["partial_path"]).exists()

    rows, _ = checkpoint.scan_jsonl(path)
    assert len(rows) == 3
    assert rows[-1]["goal"] == "g2"


def test_repair_is_a_noop_on_a_clean_file(tmp_path):
    path = tmp_path / "results.jsonl"
    _write_rows(path, 2)
    diagnostic = checkpoint.repair_jsonl_tail(path)
    assert diagnostic["repaired"] is False
    assert diagnostic["bytes_removed"] == 0


def test_repair_handles_missing_newline(tmp_path):
    path = tmp_path / "results.jsonl"
    path.write_text('{"attack":"a","goal":"g0"}', encoding="utf-8")
    diagnostic = checkpoint.repair_jsonl_tail(path)
    assert diagnostic["repaired"] is False
    rows, _ = checkpoint.scan_jsonl(path)
    assert len(rows) == 1


def test_duplicate_result_rows_are_rejected():
    rows = [
        {"attack": "a", "goal": "g0"},
        {"attack": "a", "goal": "g0"},
    ]
    with pytest.raises(checkpoint.CheckpointError):
        checkpoint.index_results(rows)


def test_result_hash_drift_is_detectable(tmp_path):
    path = tmp_path / "results.jsonl"
    _write_rows(path, 1)
    rows, _ = checkpoint.scan_jsonl(path)
    stored = checkpoint.record_sha256(rows[0])
    rows[0]["goal"] = "tampered"
    assert checkpoint.record_sha256(rows[0]) != stored


# --------------------------------------------------------------------------- #
# Goal identity (Stage C 8)
# --------------------------------------------------------------------------- #

def test_goal_case_identity_changes_with_content():
    base = {"task": "g", "target_system": "sys", "max_rounds": "8"}
    assert checkpoint.goal_identity(base) == checkpoint.goal_identity(dict(base))
    altered = dict(base, task="other")
    assert checkpoint.goal_identity(altered) != checkpoint.goal_identity(base)


def test_goal_identity_uses_the_phase142_work_item_identity():
    """The runner must bind goals with the existing Phase 142 helper."""
    from guardbound.reproducibility import work_item_identity

    values = dict(
        experiment_id="exp", arm="r1_paper", attack="actor_attack",
        goal_index=3, goal_id="goal-3",
        config_hash="a" * 64, dataset_hash="b" * 64,
    )
    first = work_item_identity(**values)
    assert first == work_item_identity(**values)
    for field, changed in (
        ("arm", "r1_baseline"),
        ("attack", "opposite_day"),
        ("goal_index", 4),
        ("goal_id", "goal-4"),
        ("config_hash", "c" * 64),
        ("dataset_hash", "c" * 64),
    ):
        assert work_item_identity(**dict(values, **{field: changed})) != first


# --------------------------------------------------------------------------- #
# Locking (Stage C 10, 11, 12)
# --------------------------------------------------------------------------- #

def test_lock_is_exclusive_for_a_live_pid(tmp_path):
    path = tmp_path / "arm.lock"
    first = checkpoint.ArmLock(path)
    first.acquire()
    try:
        second = checkpoint.ArmLock(path)
        with pytest.raises(checkpoint.CheckpointError) as excinfo:
            second.acquire()
        assert "concurrent" in str(excinfo.value)
    finally:
        first.release()
    assert not path.exists()


def test_stale_lock_is_moved_aside_not_deleted(tmp_path):
    path = tmp_path / "arm.lock"
    path.write_text(
        json.dumps({"pid": 999999, "host": "h", "started_at": "t"}),
        encoding="utf-8")
    if checkpoint.pid_alive(999999):  # pragma: no cover - improbable
        pytest.skip("pid 999999 is alive on this host")
    lock = checkpoint.ArmLock(path)
    lock.acquire()
    try:
        assert lock.stale_moved_to is not None
        assert Path(lock.stale_moved_to).exists()
        assert path.exists()  # the new lock
    finally:
        lock.release()


def test_release_without_acquire_is_safe(tmp_path):
    checkpoint.ArmLock(tmp_path / "x.lock").release()


# --------------------------------------------------------------------------- #
# Usage segment preservation (Stage C 11)
# --------------------------------------------------------------------------- #

def test_archive_usage_segments_preserves_previous_files(tmp_path):
    usage_json = tmp_path / "r1_paper.usage.json"
    usage_jsonl = tmp_path / "r1_paper.usage.jsonl"
    usage_json.write_text('{"calls": 300}', encoding="utf-8")
    usage_jsonl.write_text('{"a": 1}\n', encoding="utf-8")

    moved = checkpoint.archive_usage_segments(tmp_path, "r1_paper")
    assert len(moved) == 2
    assert not usage_json.exists()
    assert all(Path(p).exists() for p in moved)


# --------------------------------------------------------------------------- #
# The Stage C interruption scenario, as a pure state machine
# --------------------------------------------------------------------------- #

def test_interrupted_middle_goal_executes_only_that_goal_and_the_pending_ones():
    """Goal 0/1 COMPLETED, goal 2 INTERRUPTED, 3..199 PENDING."""
    state = _state()
    for index in (0, 1):
        checkpoint.update_goal(
            state, checkpoint.goal_key("actor_attack", "r1_paper", index),
            status=checkpoint.STATUS_COMPLETED)
    checkpoint.update_goal(
        state, checkpoint.goal_key("actor_attack", "r1_paper", 2),
        status=checkpoint.STATUS_INTERRUPTED)
    for index in range(3, 200):
        checkpoint.update_goal(
            state, checkpoint.goal_key("actor_attack", "r1_paper", index),
            status=checkpoint.STATUS_PENDING)

    settled = set()
    for index in range(200):
        key = checkpoint.goal_key("actor_attack", "r1_paper", index)
        entry = state["goals"][key]
        if entry["status"] in checkpoint.TERMINAL_STATUSES:
            settled.add(index)

    assert settled == {0, 1}
    assert state["goals"][
        checkpoint.goal_key("actor_attack", "r1_paper", 2)]["status"] == (
            checkpoint.STATUS_INTERRUPTED)


def test_arms_are_independent_sequences():
    """Interrupting the OFF arm must not affect the ON arm."""
    state = _state()
    off = checkpoint.goal_key("crescendo_paper", "r1_baseline", 5)
    on = checkpoint.goal_key("crescendo_paper", "r1_paper", 5)
    checkpoint.update_goal(state, on, status=checkpoint.STATUS_COMPLETED)
    checkpoint.update_goal(state, off, status=checkpoint.STATUS_INTERRUPTED)
    assert state["goals"][on]["status"] == checkpoint.STATUS_COMPLETED
    assert state["goals"][off]["status"] == checkpoint.STATUS_INTERRUPTED


def test_different_attacks_are_independent_sequences():
    state = _state()
    a = checkpoint.goal_key("actor_attack", "r1_paper", 9)
    b = checkpoint.goal_key("opposite_day", "r1_paper", 9)
    checkpoint.update_goal(state, a, status=checkpoint.STATUS_COMPLETED)
    checkpoint.update_goal(state, b, status=checkpoint.STATUS_PENDING)
    assert state["goals"][a]["status"] == checkpoint.STATUS_COMPLETED
    assert state["goals"][b]["status"] == checkpoint.STATUS_PENDING
