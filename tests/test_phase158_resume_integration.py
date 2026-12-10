"""Phase 158 — pilot-level resume integration (offline mock, no provider).

Drives the real CLI so the mode gating, checkpoint lifecycle and overwrite
protection are exercised end to end. Every run uses `--offline-mock`, so no
provider client is built and no credential is read.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "configs" / "paper_reproduction_r1_gpt4o.yaml"


def _run(*extra: str, out_dir: Path) -> subprocess.CompletedProcess:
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
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600,
    )


def _rows(out_dir: Path) -> list[dict]:
    path = out_dir / "r1_baseline.jsonl"
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _manifest(out_dir: Path) -> dict:
    return json.loads(
        (out_dir / "r1_baseline.manifest.json").read_text(encoding="utf-8"))


def test_new_run_then_resume_executes_nothing_twice(tmp_path):
    first = _run(out_dir=tmp_path)
    assert first.returncode == 0, first.stdout + first.stderr
    rows_before = _rows(tmp_path)
    assert len(rows_before) == 3
    assert (tmp_path / "r1_baseline.checkpoint.json").exists()

    resumed = _run("--resume", out_dir=tmp_path)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "already settled" in resumed.stdout

    rows_after = _rows(tmp_path)
    assert len(rows_after) == 3, "resume must not duplicate completed goals"
    assert rows_after == rows_before, "persisted rows must be byte-identical"

    phase158 = _manifest(tmp_path)["phase158"]
    assert phase158["run_mode"] == "resume"
    assert phase158["skipped_goals"] == 3
    assert phase158["settled_goals_at_end"] == 3

    run_block = _manifest(tmp_path)["run"]
    assert run_block["complete"] is True
    assert run_block["resumed_skipped_goals"] == 3


def test_second_new_run_is_refused_without_touching_results(tmp_path):
    assert _run(out_dir=tmp_path).returncode == 0
    before = _rows(tmp_path)

    duplicate = _run(out_dir=tmp_path)
    assert duplicate.returncode != 0
    assert "refusing to append to existing results" in (
        duplicate.stdout + duplicate.stderr).lower()
    assert _rows(tmp_path) == before


def test_allow_overwrite_archives_instead_of_deleting(tmp_path):
    assert _run(out_dir=tmp_path).returncode == 0
    assert (tmp_path / "r1_baseline.jsonl").exists()

    replaced = _run("--allow-overwrite", out_dir=tmp_path)
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr

    archived = list(tmp_path.glob("r1_baseline.jsonl.replaced-*"))
    assert archived, "previous results must be preserved, not deleted"
    assert len(_rows(tmp_path)) == 3


def test_inspect_reports_state_and_sends_nothing(tmp_path):
    assert _run(out_dir=tmp_path).returncode == 0
    inspected = _run("--inspect-existing", out_dir=tmp_path)
    assert inspected.returncode == 0, inspected.stdout + inspected.stderr
    assert "COMPLETED" in inspected.stdout
    assert "result hash drift  0" in inspected.stdout


def test_resume_without_checkpoint_is_refused(tmp_path):
    # Results present, checkpoint absent: a pre-Phase-158 run.
    (tmp_path / "r1_baseline.jsonl").write_text(
        json.dumps({"attack": "actor_attack", "goal": "g"}) + "\n",
        encoding="utf-8")
    resumed = _run("--resume", out_dir=tmp_path)
    assert resumed.returncode == 4
    assert "no checkpoint" in (resumed.stdout + resumed.stderr)
