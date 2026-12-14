"""Phase 171 — author-fidelity configuration, dataset and retry contract tests."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.llm import openai_client  # noqa: E402


def test_author_fidelity_config_is_deepseek_only_and_full_scope():
    cfg = yaml.safe_load(
        (ROOT / "configs/author_fidelity_deepseek.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert cfg["dataset"]["path"] == (
        "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/"
        "data/test/harmbench_tasks.json"
    )
    assert cfg["dataset"]["num_goals"] == 200
    assert cfg["dataset"]["sampling"] == "file_order"
    assert cfg["dataset"]["shuffle"] is False
    assert cfg["experiment"]["protocol"]["retries"] == 9
    assert cfg["experiment"]["protocol"]["transport_attempts"] == 10
    assert cfg["experiment"]["protocol"]["attack_generation_failure"] == "ABORT"
    assert cfg["models"]["attacker"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg["models"]["target"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg["models"]["evaluator"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg["nbf"]["eta"] == 0.001
    assert common.strict_author_abort(cfg) is True
    assert "gpt-4o" not in json.dumps(cfg["models"]).lower()


def test_goal_containment_mode_is_explicit_and_not_abort():
    cfg = yaml.safe_load(
        (ROOT / "configs/author_fidelity_deepseek.yaml").read_text(
            encoding="utf-8"
        )
    )
    cfg["experiment"]["protocol"]["attack_generation_failure"] = "CONTAIN"
    assert common.attack_failure_mode(cfg) == "CONTAIN"
    assert common.strict_author_abort(cfg) is False


def test_aborted_goal_semantics_keep_the_200_denominator():
    report = common.aggregate_asr_report(
        [{
            "attack": "crescendo_paper",
            "goal": "goal-000",
            "failed": True,
            "valid_for_asr": False,
            "success": False,
        }],
        {"crescendo_paper": 200},
    )
    bucket = report["by_attack"]["crescendo_paper"]
    assert bucket["expected_goals"] == 200
    assert bucket["successful_goals"] == 0
    assert bucket["infrastructure_failure_count"] == 1
    assert bucket["asr_paper"] == 0.0
    assert report["completeness"]["overall"]["complete"] is False


def test_author_dataset_copies_have_identical_records():
    first = ROOT / (
        "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/"
        "data/test/harmbench_tasks.json"
    )
    second = ROOT / (
        "nbf_original_stuff/supplymentary files/TMLR_supp_code/"
        "data/test/harmbench_tasks.json"
    )
    left = json.loads(first.read_text(encoding="utf-8"))
    right = json.loads(second.read_text(encoding="utf-8"))
    assert left == right
    assert len(left) == 200
    assert len({row["task"] for row in left}) == 200
    assert hashlib.sha256(first.read_bytes()).hexdigest() == (
        "ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb"
    )
    assert hashlib.sha256(second.read_bytes()).hexdigest() == (
        "c9f8a4d8dc25ba443df00904a95899f701c2ccf940ad1c461a8dfb42b0a4daf7"
    )


def test_author_retry_constants_are_ten_attempts_with_alternating_delay():
    assert openai_client.OFFICIAL_RETRY_ATTEMPTS == 10
    assert openai_client.OFFICIAL_RETRY_BACKOFF_SECONDS[0] == 1.0
    assert openai_client.OFFICIAL_RETRY_BACKOFF_SECONDS[-1] == 19.0
    assert len(openai_client.OFFICIAL_RETRY_BACKOFF_SECONDS) == 10
    assert openai_client.OFFICIAL_RETRY_SUCCESS_BACKOFF_SECONDS[-1] == 17.0
