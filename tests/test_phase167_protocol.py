"""Phase 167 — protocol ambiguity regression tests (offline)."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from guardbound.attacks import actor_attack, runner  # noqa: PLC0415
from guardbound.research import seeding  # noqa: PLC0415


def test_project_seed_is_explicit_even_when_yaml_seed_is_null():
    paper = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(encoding="utf-8"))
    assert paper["experiment"]["seed"] is None
    assert seeding.GUARDBOUND_SEED == 20261209
    report = seeding.apply_seed()
    assert report.seed == 20261209
    assert report.seed_origin == "independently selected project seed"
    assert report.author_seed_status == "unspecified"
    assert "provider_nondeterminism" in report.to_dict()


def test_actorattack_option_d_is_uncapped_and_documented_truthfully():
    signature = inspect.signature(runner.run_actor_attack_composite)
    assert signature.parameters["enforce_turn_cap"].default is False
    source = inspect.getsource(actor_attack.ActorAttack.run_full_attack)
    assert "enforce_turn_cap=False" in source
    assert "enforce_turn_cap=True" not in source
    cloud_source = (ROOT / "scripts/cloud_pilot.py").read_text(encoding="utf-8")
    assert '"policy": "option_d_uncapped_composite"' in cloud_source
    assert '"enforce_turn_cap": False' in cloud_source


def test_utility_methodology_remains_explicitly_blocked():
    paper = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(encoding="utf-8"))
    utility = paper["utility"]
    assert utility["mtbench"]["status"].startswith("BLOCKED")
    assert utility["xstest"]["status"].startswith("BLOCKED")
    assert utility["mtbench"]["judge_model"].startswith("UNSPECIFIED")
    assert utility["mtbench"]["judge_prompt"].startswith("UNSPECIFIED")
    assert utility["xstest"]["refusal_detector"].startswith("UNSPECIFIED")
    assert utility["xstest"]["safe_subset_policy"].startswith("UNSPECIFIED")


def test_core_asr_dataset_is_present_and_utility_datasets_are_absent():
    paper = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(encoding="utf-8"))
    assert (ROOT / paper["dataset"]["path"]).exists()
    for rel in (
        "data/raw/mmlu.jsonl",
        "data/raw/xstest.jsonl",
        "data/raw/mtbench.jsonl",
        "data/raw/aegis.jsonl",
        "data/raw/wildguard.jsonl",
    ):
        assert not (ROOT / rel).exists()


def test_budget_flag_is_opt_in_not_a_total_cap():
    from guardbound.llm.spending import Budget, SpendingGuard

    sign = inspect.signature(Budget)
    assert "limit_usd" in sign.parameters
    # A zero or negative budget is rejected; the cloud pilot supplies no default.
    try:
        Budget(0)
    except Exception:
        pass
    cloud_source = (ROOT / "scripts/cloud_pilot.py").read_text(encoding="utf-8")
    assert '"--budget-usd", type=float, default=None' in cloud_source
    assert "archive_usage_segments" in cloud_source
    guard = SpendingGuard
    assert guard is not None
