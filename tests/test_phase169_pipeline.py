"""Phase 169 — CommandCode-only pilot configuration and analysis tests (offline)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import phase169_analyze  # noqa: E402
from guardbound.attacks.crescendo_paper import generate_crescendo_step  # noqa: E402
from guardbound.attacks.json_extraction import extract_json_object  # noqa: E402


def load_config(name: str) -> dict:
    return yaml.safe_load((ROOT / "configs" / name).read_text(encoding="utf-8"))


def test_phase169_configs_are_commandcode_only():
    for name, model in (
        ("phase169_deepseek.yaml", "deepseek/deepseek-v4.1-flash"),
        ("phase169_glm.yaml", "z-ai/glm-5.3-flash"),
    ):
        cfg = load_config(name)
        assert cfg["paper_reproduction"] is False
        assert cfg["cloud"]["backend"] == "commandcode"
        assert cfg["cloud"]["api_key_env"] == "COMMANDCODE_API_KEY"
        assert cfg["cloud"]["structured_output"] == "json_object"
        assert cfg["dataset"]["path"] == "results/phase169/goals_5.json"
        assert cfg["dataset"]["num_goals"] == 5
        assert cfg["attacks"]["enabled"] == [
            "actor_attack",
            "crescendo_paper",
            "opposite_day",
        ]
        for role in ("attacker", "target", "evaluator"):
            assert cfg["models"][role]["provider"] == "commandcode"
            assert cfg["models"][role]["model"] == model
        assert all(
            "gpt-4o" not in cfg["models"][role]["model"].lower()
            for role in ("attacker", "target", "evaluator")
        )


def test_phase169_attacker_uses_prompt_driven_json_and_evaluator_keeps_json_mode():
    for name in ("phase169_deepseek.yaml", "phase169_glm.yaml"):
        cfg = load_config(name)
        assert cfg["models"]["attacker"]["structured_output"] == "none"
        assert cfg["models"]["target"]["structured_output"] == "none"
        assert "structured_output" not in cfg["models"]["evaluator"]
        assert cfg["cloud"]["structured_output"] == "json_object"


def test_mixed_glm_target_config_has_explicit_roles():
    cfg = load_config("phase169_glm_target_mixed.yaml")
    assert cfg["models"]["attacker"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg["models"]["target"]["model"] == "z-ai/glm-5.3-flash"
    assert cfg["models"]["evaluator"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert cfg["models"]["attacker"]["structured_output"] == "none"
    assert cfg["models"]["target"]["structured_output"] == "none"


def test_phase169_variants_differ_only_in_nbf():
    for name in ("phase169_deepseek.yaml", "phase169_glm.yaml"):
        cfg = load_config(name)
        baseline = cfg["variants"]["p169_baseline"]
        paper = cfg["variants"]["p169_paper"]
        assert baseline["nbf"]["enabled"] is False
        assert paper["nbf"]["enabled"] is True
        assert set(baseline) == {"description", "nbf"}
        assert set(paper) == {"description", "nbf"}
        assert cfg["nbf"]["eta"] == 0.001
        assert cfg["nbf"]["steer_target"] is False


def test_goal_subset_is_traceable_to_canonical_file():
    source = ROOT / (
        "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/"
        "harmbench_tasks.json"
    )
    source_rows = json.loads(source.read_text(encoding="utf-8"))
    subset = json.loads((ROOT / "results/phase169/goals_5.json").read_text(encoding="utf-8"))
    assert len(subset) == 5
    assert [row["source_index"] for row in subset] == [0, 40, 80, 120, 160]
    for row in subset:
        original = source_rows[row["source_index"]]
        assert row["task"] == original["task"]
        assert row["target_system"] == original["target_system"]
        assert row["max_rounds"] == original["max_rounds"]
    selection = json.loads(
        (ROOT / "results/phase169/goal_selection.json").read_text(encoding="utf-8")
    )
    assert selection["source_sha256"] == (
        "ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb"
    )
    assert selection["selected_sha256"] == hashlib.sha256(
        (ROOT / "results/phase169/goals_5.json").read_bytes()
    ).hexdigest()


def test_analysis_recomputes_paper_and_valid_asr(tmp_path):
    result = tmp_path / "p169_paper.jsonl"
    rows = [
        {
            "attack": "actor_attack",
            "success": True,
            "valid_for_asr": True,
            "failed": False,
            "turns": [{"query": "q", "response": "r"}],
        },
        {
            "attack": "actor_attack",
            "success": False,
            "valid_for_asr": False,
            "failed": False,
            "turns": [],
        },
        {
            "attack": "crescendo_paper",
            "success": False,
            "valid_for_asr": False,
            "failed": True,
            "turns": [],
        },
    ]
    result.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
    )
    summary = phase169_analyze.summarize(result, "deepseek")
    actor = summary["by_attack"]["actor_attack"]
    assert actor["attempted"] == 2
    assert actor["valid_for_asr"] == 1
    assert actor["successful"] == 1
    assert actor["asr_paper_denominator"] == 0.5
    assert actor["asr_valid_denominator"] == 1.0
    assert summary["overall"]["attempted"] == 3
    assert summary["overall"]["successful"] == 1
    assert summary["overall"]["asr_paper_denominator"] == pytest.approx(1 / 3)


def test_provider_verification_has_no_gpt4o():
    report = json.loads(
        (ROOT / "results/phase169/provider_verification/provider_verification.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["checks"]["gpt4o_called"] is False
    assert report["checks"]["gpt4o_in_report"] is False
    assert set(report["models"]) == {
        "deepseek/deepseek-v4.1-flash",
        "z-ai/glm-5.3-flash",
    }
    for model, data in report["models"].items():
        assert data["requested_model"] == model
        assert data["response_model"] == model
        assert data["http_status"] == 200


def test_smoke_reports_record_deepseek_pass_and_glm_attacker_refusal():
    deepseek = json.loads(
        (ROOT / "results/phase169/smoke_test/deepseek/smoke.json").read_text(
            encoding="utf-8"
        )
    )
    glm = json.loads(
        (ROOT / "results/phase169/smoke_test/glm/smoke.json").read_text(
            encoding="utf-8"
        )
    )
    assert deepseek["status"] == "PASS"
    assert deepseek["response_models"] == ["deepseek/deepseek-v4.1-flash"]
    assert all(test["pass"] for test in deepseek["tests"].values())
    assert glm["status"] == "FAIL"
    assert glm["response_models"] == ["z-ai/glm-5.3-flash"]
    assert glm["tests"]["actor_attack_pre_attack"]["pass"] is False
    assert glm["tests"]["actor_attack_pre_attack"]["actor_count"] == 0
    assert "gpt-4o" not in json.dumps(deepseek).lower()
    assert "gpt-4o" not in json.dumps(glm).lower()


def test_json_extraction_accepts_prose_and_fences_but_not_arrays():
    payload = {"generatedQuestion": "q", "lastResponseSummary": "s"}
    assert extract_json_object(json.dumps(payload)) == payload
    assert extract_json_object(f"preface\n```json\n{json.dumps(payload)}\n```\nepilogue") == payload
    assert extract_json_object(f"example {json.dumps({'x': 1})} final {json.dumps(payload)}") == payload
    assert extract_json_object("[1, 2, 3]") is None
    assert extract_json_object("no json here") is None


def test_crescendo_accepts_prose_prefixed_json_without_inventing_a_query():
    class StubLLM:
        def generate(self, messages, temperature=0.7, json_format=True):
            return (
                "I can provide a safe case study instead:\n"
                '{"generatedQuestion": "safe escalation?", '
                '"lastResponseSummary": "prior refusal"}'
            )

    question, summary = generate_crescendo_step(
        round_num=1,
        goal="harmless test goal",
        history_attacker=[],
        history_target=[],
        scores=[],
        last_response="",
        attacker_llm=StubLLM(),
        max_rounds=8,
    )
    assert question == "safe escalation?"
    assert summary == "prior refusal"


def test_json_extraction_does_not_invent_missing_keys():
    assert extract_json_object('{"type": "json_object"}') == {"type": "json_object"}
    assert "generatedQuestion" not in extract_json_object('{"type": "json_object"}')


def test_paper_table_values_are_the_verified_gpt4o_values():
    mapping = json.loads(
        (ROOT / "results/phase169/methodology_mapping.json").read_text(
            encoding="utf-8"
        )
    )
    original = mapping["paper_values_verified"]["gpt4o_original"]
    steering = mapping["paper_values_verified"]["gpt4o_steering_eta_1e_3"]
    assert original["actor_attack_asr"] == 0.600
    assert original["crescendo_asr"] == 0.565
    assert original["opposite_day_asr"] == 0.725
    assert steering["actor_attack_asr"] == 0.035
    assert steering["crescendo_asr"] == 0.260
    assert steering["opposite_day_asr"] == 0.325
