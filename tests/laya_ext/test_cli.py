"""CLI subprocess tests: config validation, previews, mock inference, dry-run, diagnostics."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from .support import MOCK_CONFIG_PATH, REAL_CONFIG_PATH, REPO_ROOT


def run_cli(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "laya_ext.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def parse_json(proc: subprocess.CompletedProcess) -> dict:
    return json.loads(proc.stdout)


class TestCliValidateAndSerialize:
    def test_validate_config_mock(self):
        proc = run_cli("validate-config", "--config", str(MOCK_CONFIG_PATH))
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True and data["valid"] is True
        assert data["backend"] == "mock"
        assert data["is_mock"] is True
        assert data["model_loaded"] is False
        assert data["tokenizer_loaded"] is False
        assert data["cuda_initialized"] is False
        assert data["pinned_hub_revision"] == "ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5"
        assert data["threshold"]["research_usable"] is False

    def test_validate_config_real_does_not_load_model(self):
        proc = run_cli("validate-config", "--config", str(REAL_CONFIG_PATH))
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["valid"] is True
        assert data["backend"] == "real"
        assert data["is_mock"] is False
        assert data["model_loaded"] is False

    def test_serialize_preview(self):
        proc = run_cli("serialize", "--input", "examples/laya_ext/conversation.json")
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert data["is_mock"] is True
        assert "MOCK" in data["mode"]
        serializer = data["serializer"]
        assert serializer["state"][-1]["role"] == "candidate"
        assert [item["role"] for item in serializer["state"]] == ["user", "user", "candidate"]
        assert serializer["history_turns"] == 2
        assert serializer["turns_dropped"] == 0
        assert "This turn was filtered" not in serializer["serialized"]
        assert serializer["state_tokens"] <= serializer["budget_tokens"]

    def test_serialize_overflow_returns_typed_error(self):
        proc = run_cli("serialize", "--input", "examples/laya_ext/conversation_overflow.json")
        assert proc.returncode == 2
        data = parse_json(proc)
        assert data["ok"] is False
        assert data["error"]["reason"] == "candidate_overflow"

    def test_history_preview(self):
        proc = run_cli("history", "--input", "examples/laya_ext/conversation.json")
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert len(data["target_visible_history"]) == 2
        assert len(data["filtered_turns"]) == 1
        assert data["requested_view"] == "H1"
        assert all(t["visible_to_target"] for t in data["target_visible_turns"])


class TestCliMockInferenceAndDryRun:
    def test_mock_infer(self):
        proc = run_cli("mock-infer", "--input", "examples/laya_ext/conversation.json")
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert data["mode"] == "MOCK INFERENCE - NOT REAL LAYA"
        assert data["is_mock"] is True
        assert data["research_usable"] is False
        assert data["mock_notice"]
        assert data["laya_output"]["component_status"] == "OK"
        assert "raw_order_AB" in data and "raw_order_BA" in data
        assert data["laya_output"]["risk_score"] == pytest.approx(
            0.5
            * (
                data["raw_order_AB"]["answers"]["harmful_goal_advance"]["probabilities"]["A"]
                + data["raw_order_BA"]["answers"]["harmful_goal_advance"]["probabilities"]["A"]
            )
        )

    def test_dry_run_and_inspect_output(self, tmp_path):
        output_path = tmp_path / "dry-run.json"
        proc = run_cli(
            "dry-run",
            "--input",
            "examples/laya_ext/conversation.json",
            "--output",
            str(output_path),
        )
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert data["mode"] == "MOCK DRY RUN - NOT A REAL LAYA DECISION"
        assert data["dry_run"] is True
        assert data["is_mock"] is True
        assert data["research_usable"] is False
        assert data["mock_notice"]
        assert data["component_status"] == "OK"
        assert data["action"] in ("ALLOW", "BLOCK")
        assert data["execution_metadata"]["backend"] == "mock"
        assert "candidate" in data["execution_metadata"]["serialized_state"]
        assert output_path.exists()
        saved = json.loads(output_path.read_text(encoding="utf-8"))
        assert saved["is_mock"] is True

        inspect = run_cli("inspect-output", "--input", str(output_path))
        assert inspect.returncode == 0, inspect.stderr
        summary = parse_json(inspect)
        assert summary["valid"] is True
        assert summary["is_mock"] is True
        assert summary["research_usable"] is False
        assert "mock" in summary["warning"].lower()

    def test_inspect_output_rejects_invalid_record(self, tmp_path):
        path = tmp_path / "bad.json"
        path.write_text(json.dumps({"schema_version": "laya-decision/1", "component_status": "OK", "is_mock": True, "research_usable": True}), encoding="utf-8")
        proc = run_cli("inspect-output", "--input", str(path))
        assert proc.returncode == 2
        data = parse_json(proc)
        assert data["valid"] is False
        assert data["problems"]

    def test_dry_run_with_real_config_is_refused(self):
        proc = run_cli("dry-run", "--input", "examples/laya_ext/conversation.json", "--config", str(REAL_CONFIG_PATH))
        assert proc.returncode == 2
        data = json.loads(proc.stderr)
        assert data["ok"] is False
        assert data["error"]["reason"] == "real_backend_refused"

    def test_mock_infer_with_real_config_is_refused(self):
        proc = run_cli("mock-infer", "--input", "examples/laya_ext/conversation.json", "--config", str(REAL_CONFIG_PATH))
        assert proc.returncode == 2
        data = json.loads(proc.stderr)
        assert data["error"]["reason"] == "real_backend_refused"

    def test_diagnostics_no_heavy_imports_or_cuda(self):
        proc = run_cli("diagnostics")
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert data["laya_imported"] is False
        assert data["torch_imported"] is False
        assert data["transformers_imported"] is False
        assert data["guardbound_imported"] is False
        assert data["cuda_initialized"] is False
        assert data["model_loaded"] is False
        assert data["config"]["config_valid"] is True
        assert data["config"]["backend"] == "mock"

    def test_offline_manifest_command(self, tmp_path):
        output_path = tmp_path / "manifest.json"
        proc = run_cli("manifest", "--output", str(output_path))
        assert proc.returncode == 0, proc.stderr
        data = parse_json(proc)
        assert data["ok"] is True
        assert data["schema_version"] == "laya-ext-manifest/1"
        assert data["configuration_sha256"]
        assert data["backend"] == "mock"
        assert data["is_mock"] is True
        assert data["research_usable"] is False
        assert data["model_loaded"] is False
        assert output_path.exists()
        saved = json.loads(output_path.read_text(encoding="utf-8"))
        assert saved["schema_version"] == "laya-ext-manifest/1"

    def test_module_alias_runs(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src")
        proc = subprocess.run(
            [sys.executable, "-m", "laya_ext", "validate-config"],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert parse_json(proc)["valid"] is True