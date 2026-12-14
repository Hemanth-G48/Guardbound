"""Phase 173 milestone monitor tests (no provider calls)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import phase173_progress as monitor  # noqa: E402


def _fixture(tmp_path: Path, *, count: int = 50, omit_last: bool = False,
             aborted: bool = False) -> Path:
    base = tmp_path
    (base / "experiment_start.json").write_text(json.dumps({
        "started_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    }), encoding="utf-8")
    out = base / "runs/p173_baseline/actor_attack"
    out.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    checkpoint = {
        "checkpoint_version": 1,
        "created_at": (now - timedelta(hours=1)).isoformat(),
        "updated_at": now.isoformat(),
        "identity": {},
        "goals": {},
    }
    rows = []
    raw = []
    for index in range(1, count + 1):
        goal = f"goal-{index:03d}"
        if aborted:
            row = {
                "attack": "actor_attack", "goal": goal,
                "variant": "p173_baseline", "failed": True, "aborted": True,
                "outcome_category": "goal_aborted", "valid_for_asr": False,
                "success": False, "error_class": "AttackGenerationError",
                "error": "unusable attacker response",
            }
            status = "FAILED"
        else:
            row = {
                "attack": "actor_attack", "goal": goal,
                "variant": "p173_baseline", "failed": False,
                "valid_for_asr": True, "success": index % 2 == 0,
                "outcome_category": "valid_completed",
            }
            status = "COMPLETED"
        digest = monitor.record_sha256(row)
        started = now - timedelta(minutes=60 - index * 0.5)
        completed = started + timedelta(minutes=1)
        checkpoint["goals"][f"p173_baseline|actor_attack|{index:04d}"] = {
            "status": status, "attack": "actor_attack", "goal": goal,
            "goal_index": index, "variant": "p173_baseline",
            "started_at": started.isoformat(),
            "completed_at": completed.isoformat(), "result_hash": digest,
            "valid_for_asr": not aborted, "success": row.get("success", False),
        }
        if not (omit_last and index == count):
            rows.append(row)
        raw.append({
            "timestamp": completed.isoformat(), "role": "attacker",
            "attribution": {
                "conversation_id": f"p173_baseline|actor_attack|{index:04d}",
                "goal_index": index, "goal_id": "x",
                "attack": "actor_attack", "arm": "p173_baseline",
            },
            "usage": {
                "input_tokens": 100, "output_tokens": 20, "cached_tokens": 10,
                "total_tokens": 120, "usage_available": True,
            },
            "request": {"messages": [{"role": "user", "content": "x"}]},
            "response": {"http_status": 200, "outcome": "ok"},
            "error": None,
        })
    (out / "p173_baseline.checkpoint.json").write_text(
        json.dumps(checkpoint, indent=2), encoding="utf-8")
    (out / "p173_baseline.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    (out / "raw_responses.jsonl").write_text(
        "\n".join(json.dumps(row) for row in raw) + "\n", encoding="utf-8")
    return base


def test_milestone_is_written_once_and_counts_aborted(tmp_path, capsys):
    base = _fixture(tmp_path, count=50, aborted=True)
    state = monitor.load_state(base)
    code, report = monitor.run_once(base, state)
    assert code == 1
    assert report["overall_progress"]["terminal_cases"] == 50
    assert report["aborted"]["total"] == 50
    assert report["valid_completed"]["total"] == 0
    assert report["checkpoint_integrity"] == "PASS"
    assert report["raw_log_integrity"] == "PASS"
    assert (base / "progress/progress_0050.json").exists()
    assert (base / "progress/progress_0050.md").exists()

    code2, report2 = monitor.run_once(base, state)
    assert code2 == 1
    assert report2["overall_progress"]["terminal_cases"] == 50
    assert state["reported_milestones"] == [50]
    assert not (base / "progress/STOP").exists()


def test_missing_result_stops_scheduling_without_a_milestone(tmp_path):
    base = _fixture(tmp_path, count=50, omit_last=True)
    code, report = monitor.run_once(base, monitor.load_state(base))
    assert code == 2
    assert report["checkpoint_integrity"] == "FAIL"
    assert (base / "progress/STOP").exists()
    assert not (base / "progress/progress_0050.json").exists()
    assert any("no persisted result row" in item
               for item in report["checkpoint_errors"])


def test_raw_log_head_change_is_an_integrity_failure(tmp_path):
    base = _fixture(tmp_path, count=1)
    raw_path = base / "runs/p173_baseline/actor_attack/raw_responses.jsonl"
    rows = [json.loads(line) for line in raw_path.read_text(
        encoding="utf-8").splitlines() if line.strip()]
    rows[0]["padding"] = "x" * 5000
    raw_path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    state = monitor.load_state(base)
    code, _ = monitor.run_once(base, state)
    assert code == 1
    original = raw_path.read_text(encoding="utf-8")
    raw_path.write_text(original.replace("attacker", "tampered"), encoding="utf-8")
    code, report = monitor.run_once(base, state)
    assert code == 2
    assert report["raw_log_integrity"] == "FAIL"
    assert any("head changed" in item for item in report["raw_log_errors"])
