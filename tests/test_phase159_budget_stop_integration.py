"""Phase 159 — budget-stop and resume integration (offline mock only).

Proves that a budget stop is graceful, resumable and does not duplicate work,
using the real CLI and the Phase 158 checkpoint.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "configs" / "paper_reproduction_r1_gpt4o.yaml"


def _run(out_dir: Path, *extra: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{REPO}{os.pathsep}{REPO / 'src'}"
    env["KMP_DUPLICATE_LIB_OK"] = "TRUE"
    env["HF_HUB_OFFLINE"] = "1"
    env.pop("OPENAI_API_KEY", None)
    return subprocess.run(
        [sys.executable, str(REPO / "scripts" / "cloud_pilot.py"),
         "--config", str(CONFIG), "--variant", "r1_baseline",
         "--offline-mock", "--research-execution", "--limit", "1",
         "--device", "cpu", "--out-dir", str(out_dir), *extra],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=900,
    )


def _rows(out_dir: Path) -> list[dict]:
    path = out_dir / "r1_baseline.jsonl"
    if not path.exists():
        return []          # a budget stop before the first goal writes nothing
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _checkpoint(out_dir: Path) -> dict:
    return json.loads(
        (out_dir / "r1_baseline.checkpoint.json").read_text(encoding="utf-8"))


def _manifest(out_dir: Path) -> dict:
    return json.loads(
        (out_dir / "r1_baseline.manifest.json").read_text(encoding="utf-8"))


def test_budget_stop_is_graceful_and_resumable(tmp_path):
    stopped = _run(tmp_path, "--budget-usd", "0.001")
    assert stopped.returncode == 7, stopped.stdout + stopped.stderr
    assert "BUDGET STOP" in stopped.stdout

    states = [e["status"] for e in _checkpoint(tmp_path)["goals"].values()]
    assert states == ["INTERRUPTED"], "no goal may be marked COMPLETED"
    assert len(_rows(tmp_path)) == 0

    phase159 = _manifest(tmp_path)["phase159"]
    assert phase159["budget_stopped"] is True
    assert phase159["hard_cap_claimed"] is False
    assert phase159["spending_guard"]["budget_usd"] == 0.001
    assert phase159["spending_guard"]["spent_usd"] > 0.001, "one-request overshoot"

    # Resume with a budget that cannot bind: the interrupted goal re-runs and
    # the remaining goals execute, with no duplicate rows.
    resumed = _run(tmp_path, "--resume", "--budget-usd", "1000", "--limit", "1")
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    rows = _rows(tmp_path)
    assert len(rows) == 3, f"expected one row per goal, got {len(rows)}"
    keys = [(r["attack"], r["goal"]) for r in rows]
    assert len(keys) == len(set(keys)), "duplicate result rows after resume"
    assert all(e["status"] == "COMPLETED"
               for e in _checkpoint(tmp_path)["goals"].values())


def test_budget_does_not_block_a_fully_completed_resume(tmp_path):
    assert _run(tmp_path).returncode == 0
    rows_before = _rows(tmp_path)

    # A budget far below the already-incurred spend must not rewrite or repeat
    # anything: no request is attempted, so the guard is never consulted.
    resumed = _run(tmp_path, "--resume", "--budget-usd", "0.0001")
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert _rows(tmp_path) == rows_before
    assert _manifest(tmp_path)["phase158"]["skipped_goals"] == 3


def test_no_budget_preserves_the_previous_behaviour(tmp_path):
    completed = _run(tmp_path)
    assert completed.returncode == 0
    phase159 = _manifest(tmp_path)["phase159"]
    assert phase159["spending_guard"] is None, "no budget => no guard"
    assert phase159["budget_stopped"] is False
