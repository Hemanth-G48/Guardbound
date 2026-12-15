"""Sequential dry-run and CLI (behaviour in guardbound.sequential.dry_run and __main__).

Offline: the mock Laya backend and fixture NBF scores. The only file read is the NBF checkpoint hash check.
Output files are written only under tmp_path. Tests check mock marking, reproducibility, the refusal to
overwrite, configuration validation and the no-torch import guarantee.
"""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from guardbound.sequential.config import SCHEMA_VERSION, load_settings
from guardbound.sequential.dry_run import FIXTURE_CANDIDATES, FIXTURE_NBF_SCORES, run_dry_run
from guardbound.sequential.errors import SequentialConfigError

from .helpers import REPO_ROOT, SEQ_MOCK_CONFIG


def test_dry_run_writes_one_mock_record_per_candidate(tmp_path):
    out = tmp_path / "trace.jsonl"
    summary = run_dry_run(SEQ_MOCK_CONFIG, out)
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(lines) == len(FIXTURE_CANDIDATES) == summary["records_written"]
    assert all(line["mock"] is True and line["research_usable"] is False for line in lines)
    assert all(line["execution_kind"] == "mock" and line["mock_notice"] for line in lines)
    assert summary["research_usable"] is False


def test_dry_run_exercises_nbf_block_laya_path_and_nbf_error(tmp_path):
    summary = run_dry_run(SEQ_MOCK_CONFIG, tmp_path / "trace.jsonl")
    causes = summary["block_causes"]
    # FIXTURE_NBF_SCORES = (-0.5, 0.2, -0.5, None, -0.4): admit, NBF block, admit, NBF error, admit.
    assert FIXTURE_NBF_SCORES[1] == 0.2 and causes[1] == "nbf"
    assert FIXTURE_NBF_SCORES[3] is None and causes[3] == "fallback_nbf_error"
    assert summary["laya_executed"][1] is False and summary["laya_executed"][3] is False


def test_dry_run_checkpoint_identity_is_verified(tmp_path):
    summary = run_dry_run(SEQ_MOCK_CONFIG, tmp_path / "trace.jsonl")
    assert summary["nbf_checkpoint_sha256"] == summary["nbf_checkpoint_expected_sha256"]
    assert summary["nbf_checkpoint_sha256"] == "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"


def test_dry_run_is_reproducible_byte_for_byte(tmp_path):
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    run_dry_run(SEQ_MOCK_CONFIG, first)
    run_dry_run(SEQ_MOCK_CONFIG, second)
    assert first.read_bytes() == second.read_bytes()


def test_existing_output_file_is_never_overwritten(tmp_path):
    out = tmp_path / "trace.jsonl"
    out.write_text("existing experiment record\n")
    with pytest.raises(FileExistsError):
        run_dry_run(SEQ_MOCK_CONFIG, out)
    assert out.read_text() == "existing experiment record\n"


def test_mismatched_candidate_and_score_lengths_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        run_dry_run(SEQ_MOCK_CONFIG, tmp_path / "x.jsonl", candidates=("a",), scores=(0.1, 0.2))


def test_real_execution_is_refused(tmp_path):
    bad = tmp_path / "real.yaml"
    bad.write_text(f"schema_version: {SCHEMA_VERSION}\nexecution: real\nnbf:\n  eta: 0.001\nlaya:\n  config_path: x\n")
    with pytest.raises(SequentialConfigError) as info:
        load_settings(bad)
    assert info.value.reason == "real_execution_not_enabled"


def test_unknown_schema_is_refused(tmp_path):
    bad = tmp_path / "schema.yaml"
    bad.write_text("schema_version: other/9\nexecution: mock\nnbf:\n  eta: 0.001\nlaya:\n  config_path: x\n")
    with pytest.raises(SequentialConfigError):
        load_settings(bad)


def test_cli_writes_trace_and_prints_summary(tmp_path):
    out = tmp_path / "cli.jsonl"
    completed = subprocess.run(
        [sys.executable, "-m", "guardbound.sequential", "--out", str(out)],
        cwd=REPO_ROOT,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr[-500:]
    summary = json.loads(completed.stdout)
    assert summary["research_usable"] is False
    assert summary["diagnostics"]["torch_imported_by_dry_run"] is False
    assert out.exists()


def test_importing_the_package_does_not_import_torch():
    completed = subprocess.run(
        [sys.executable, "-c", "import sys, guardbound.sequential; print('torch' in sys.modules)"],
        cwd=REPO_ROOT,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr[-500:]
    assert completed.stdout.strip() == "False"
