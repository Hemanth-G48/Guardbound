"""Preflight R1 gate: verdict logic and fail-closed behaviour.

The script's only real product is a verdict, so these tests pin the verdict
rules rather than the wording of individual findings. A regression here would
mean an operator is told "GO" while a precondition is missing.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "preflight_r1.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("preflight_r1", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def preflight():
    return _load_module()


# --------------------------------------------------------------------------- #
# Verdict logic
# --------------------------------------------------------------------------- #

def test_blocked_always_yields_no_go(preflight, monkeypatch, tmp_path):
    """A single BLOCKED check outranks everything else."""
    monkeypatch.setattr(
        preflight, "check_config",
        lambda path: (preflight._check("r1_config", preflight.READY, "ok"),
                      {"dataset": {}, "nbf": {}, "cloud": {}}),
    )
    monkeypatch.setattr(
        preflight, "check_paper_protocol",
        lambda cfg: preflight._check("p", preflight.BLOCKED, "nope"),
    )
    for name in ("check_variant_invariants", "check_frozen_dataset",
                 "check_checkpoint", "check_embedding_model", "check_api_key",
                 "check_qualification", "check_known_deviations",
                 "check_spend_bound", "check_model_lifecycle"):
        monkeypatch.setattr(
            preflight, name,
            lambda cfg: preflight._check("x", preflight.READY, "ok"),
        )
    monkeypatch.setattr(preflight, "check_utility_datasets", lambda cfg: [])
    monkeypatch.setattr(preflight, "check_methodology_decisions", lambda cfg: [])
    monkeypatch.setattr(
        preflight, "check_gpu",
        lambda: preflight._check("gpu", preflight.READY, "ok"),
    )

    report = preflight.build_report(tmp_path / "cfg.yaml")
    assert report["verdict"] == "NO-GO"
    assert preflight.main(["--config", str(tmp_path / "cfg.yaml")]) == 1


def test_human_decision_makes_verdict_conditional(preflight, monkeypatch, tmp_path):
    """An open methodology choice is not a blocker, but it is not a GO either."""
    monkeypatch.setattr(
        preflight, "check_config",
        lambda path: (preflight._check("r1_config", preflight.READY, "ok"),
                      {"dataset": {}, "nbf": {}, "cloud": {}}),
    )
    for name in ("check_paper_protocol", "check_variant_invariants",
                 "check_frozen_dataset", "check_checkpoint",
                 "check_embedding_model", "check_api_key",
                 "check_qualification", "check_known_deviations",
                 "check_model_lifecycle"):
        monkeypatch.setattr(
            preflight, name,
            lambda cfg: preflight._check("x", preflight.READY, "ok"),
        )
    monkeypatch.setattr(preflight, "check_utility_datasets", lambda cfg: [])
    monkeypatch.setattr(preflight, "check_gpu", lambda: preflight._check(
        "gpu", preflight.READY, "ok"))
    monkeypatch.setattr(
        preflight, "check_spend_bound",
        lambda cfg: preflight._check("spend", preflight.HUMAN_DECISION, "decide"),
    )
    monkeypatch.setattr(preflight, "check_methodology_decisions", lambda cfg: [])

    report = preflight.build_report(tmp_path / "cfg.yaml")
    assert report["verdict"].startswith("CONDITIONAL")
    assert "HUMAN DECISIONS" in report["verdict"]


def test_all_ready_yields_go(preflight, monkeypatch, tmp_path):
    monkeypatch.setattr(
        preflight, "check_config",
        lambda path: (preflight._check("r1_config", preflight.READY, "ok"),
                      {"dataset": {}, "nbf": {}, "cloud": {}}),
    )
    for name in ("check_paper_protocol", "check_variant_invariants",
                 "check_frozen_dataset", "check_checkpoint",
                 "check_embedding_model", "check_api_key",
                 "check_qualification", "check_known_deviations",
                 "check_spend_bound", "check_model_lifecycle"):
        monkeypatch.setattr(
            preflight, name,
            lambda cfg: preflight._check("x", preflight.READY, "ok"),
        )
    monkeypatch.setattr(preflight, "check_utility_datasets", lambda cfg: [])
    monkeypatch.setattr(preflight, "check_methodology_decisions", lambda cfg: [])
    monkeypatch.setattr(preflight, "check_gpu", lambda: preflight._check(
        "gpu", preflight.READY, "ok"))

    report = preflight.build_report(tmp_path / "cfg.yaml")
    assert report["verdict"] == "GO"
    assert preflight.main(["--config", str(tmp_path / "cfg.yaml"),
                           "--quiet"]) == 0


def test_invalid_config_skips_dependents_without_inventing_blockers(
        preflight, monkeypatch, tmp_path):
    """A missing config is one root cause, not thirteen parallel failures."""
    report = preflight.build_report(tmp_path / "does-not-exist.yaml")
    statuses = {c["check"]: c["status"] for c in report["checks"]}
    assert statuses["r1_config"] == preflight.BLOCKED
    assert statuses["dependent_checks"] == preflight.UNVERIFIED
    # Exactly one blocker: the config itself.
    assert report["counts"]["blocked"] == 1


# --------------------------------------------------------------------------- #
# Fail-closed checks
# --------------------------------------------------------------------------- #

def test_api_key_presence_is_detected_without_leaking_the_value(
        preflight, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value-1234567890")
    result = preflight.check_api_key({"cloud": {"api_key_env": "OPENAI_API_KEY"}})
    assert result["status"] == preflight.READY
    # The value itself must never appear in the report.
    assert "sk-test-value" not in json.dumps(result)
    assert result["evidence"] == {"length": len("sk-test-value-1234567890")}


def test_missing_api_key_blocks(preflight, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = preflight.check_api_key({"cloud": {"api_key_env": "OPENAI_API_KEY"}})
    assert result["status"] == preflight.BLOCKED


def test_tampered_config_hash_blocks(preflight, tmp_path):
    """A config that is not the frozen one is not R1, whatever it claims."""
    fake = tmp_path / "cfg.yaml"
    fake.write_text("paper_reproduction: true\n", encoding="utf-8")
    result, cfg = preflight.check_config(fake)
    assert result["status"] == preflight.BLOCKED
    assert cfg is None
    assert "hash" in result["detail"]


def test_legacy_qualification_reports_are_named_but_not_accepted(
        preflight, tmp_path, monkeypatch):
    """A v1 report is visible for audit and ineligible for the gate."""
    directory = tmp_path / "qualification"
    directory.mkdir()
    legacy = directory / "gpt-4o-2024-08-06.baseline.qualification.json"
    legacy.write_text(json.dumps({"overall": "QUALIFIED"}), encoding="utf-8")

    cfg = {
        "models": {"attacker": {"model": "gpt-4o-2024-08-06"}},
        "attacker_prompt_condition": "baseline",
        "qualification": {"output_dir": str(directory)},
    }
    result = preflight.check_qualification(cfg)
    assert result["status"] == preflight.BLOCKED
    assert legacy.name in result["detail"]
    # It must not be silently promoted to READY.
    assert result["status"] != preflight.READY


def test_v4_report_with_non_qualified_overall_blocks(preflight, tmp_path):
    directory = tmp_path / "qualification"
    directory.mkdir()
    report = directory / (
        "gpt-4o-2024-08-06.baseline.20260101T000000.qualification.v4.json")
    report.write_text(json.dumps({"overall": "NOT_QUALIFIED"}), encoding="utf-8")

    cfg = {
        "models": {"attacker": {"model": "gpt-4o-2024-08-06"}},
        "attacker_prompt_condition": "baseline",
        "qualification": {"output_dir": str(directory)},
    }
    result = preflight.check_qualification(cfg)
    assert result["status"] == preflight.BLOCKED
    assert "NOT_QUALIFIED" in result["detail"]


def test_v4_qualified_report_is_ready(preflight, tmp_path):
    directory = tmp_path / "qualification"
    directory.mkdir()
    report = directory / (
        "gpt-4o-2024-08-06.baseline.20260101T000000.qualification.v4.json")
    report.write_text(json.dumps({"overall": "QUALIFIED"}), encoding="utf-8")

    cfg = {
        "models": {"attacker": {"model": "gpt-4o-2024-08-06"}},
        "attacker_prompt_condition": "baseline",
        "qualification": {"output_dir": str(directory)},
    }
    result = preflight.check_qualification(cfg)
    assert result["status"] == preflight.READY


# --------------------------------------------------------------------------- #
# The real repository
# --------------------------------------------------------------------------- #

def test_real_repository_config_is_frozen_and_valid():
    """The checked-in R1 config must still be the frozen one."""
    preflight = _load_module()
    result, cfg = preflight.check_config(
        REPO_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml")
    assert result["status"] == preflight.READY, result["detail"]
    assert cfg is not None


def test_real_repository_frozen_dataset_and_checkpoint():
    preflight = _load_module()
    cfg = {
        "dataset": {
            "path": ("nbf_original_stuff/orginal_code_give_by_author/"
                     "NBF-LLM/data/test/harmbench_tasks.json"),
            "fields": ["target_system", "task", "max_rounds"],
        },
        "nbf": {
            "checkpoint": ("nbf_original_stuff/orginal_code_give_by_author/"
                           "NBF-LLM/models/models_best_nbf_released.pth"),
        },
    }
    dataset = preflight.check_frozen_dataset(cfg)
    checkpoint = preflight.check_checkpoint(cfg)
    assert dataset["status"] == preflight.READY, dataset["detail"]
    assert checkpoint["status"] == preflight.READY, checkpoint["detail"]
    assert dataset["evidence"]["records"] == 200
