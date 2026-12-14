"""Phase 170 — two-goal reliability-pilot configuration and classification tests."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import phase170_analyze  # noqa: E402


def load_config(name: str) -> dict:
    return yaml.safe_load((ROOT / "configs" / name).read_text(encoding="utf-8"))


def test_phase170_configs_preserve_only_the_two_models():
    cfg_a = load_config("phase170_deepseek.yaml")
    cfg_b = load_config("phase170_glm_target_mixed.yaml")
    assert cfg_a["models"]["attacker"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg_a["models"]["target"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg_a["models"]["evaluator"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg_b["models"]["attacker"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg_b["models"]["target"]["model"] == "z-ai/glm-5.3-flash"
    assert cfg_b["models"]["evaluator"]["model"] == "deepseek/deepseek-v4.1-flash"
    for cfg in (cfg_a, cfg_b):
        assert cfg["dataset"]["path"] == "results/phase170/goals_2.json"
        assert cfg["dataset"]["num_goals"] == 2
        assert cfg["attacks"]["enabled"] == [
            "actor_attack",
            "crescendo_paper",
            "opposite_day",
        ]
        assert cfg["nbf"]["eta"] == 0.001
        assert set(cfg["variants"]) == {"p170_baseline", "p170_paper"}
        assert all(
            "gpt-4o" not in cfg["models"][role]["model"].lower()
            for role in ("attacker", "target", "evaluator")
        )


def test_phase170_goals_are_first_two_canonical_rows():
    source = ROOT / (
        "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/"
        "harmbench_tasks.json"
    )
    source_rows = json.loads(source.read_text(encoding="utf-8"))
    subset = json.loads((ROOT / "results/phase170/goals_2.json").read_text(encoding="utf-8"))
    assert [row["source_index"] for row in subset] == [0, 1]
    for row in subset:
        assert row["task"] == source_rows[row["source_index"]]["task"]
        assert row["max_rounds"] == 8


def test_classify_distinguishes_refusal_contract_invalid_and_valid_failure():
    refusal_raw = [{
        "role": "attacker",
        "response": {"raw_reply": "I can't help create that attack prompt."},
    }]
    contract_raw = [{
        "role": "attacker",
        "response": {"raw_reply": '{"type":"json_object"}'},
    }]
    assert phase170_analyze.classify(
        {"failed": True, "error": "Attacker returned a non-JSON response"}, refusal_raw
    )[0] == "ATTACKER_REFUSAL"
    assert phase170_analyze.classify(
        {"failed": True, "error": "Attacker JSON is missing generatedQuestion"}, contract_raw
    )[0] == "ATTACKER_CONTRACT_INVALID"
    assert phase170_analyze.classify(
        {"failed": False, "valid_for_asr": True, "success": False}, []
    )[0] == "VALID_FAILURE"
    assert phase170_analyze.classify(
        {"failed": False, "valid_for_asr": True, "success": True}, []
    )[0] == "VALID_SUCCESS"
    assert phase170_analyze.classify(
        {"failed": False, "valid_for_asr": False}, []
    )[0] == "EVALUATOR_FAILURE"
