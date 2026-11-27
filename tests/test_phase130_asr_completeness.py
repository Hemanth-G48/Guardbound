"""Phase 130 — ASR denominator, completeness and partial-run safeguards.

`aggregate_asr_report` computed correct ratios but could not distinguish
"3 behaviours failed" from "197 behaviours never produced a row": both leave the
paper denominator at 200 and both yield a low ASR. `asr_completeness` now makes
the gap explicit, and the pilot's run block uses it.

These tests use synthetic rows only — no attack is executed and no experiment
result is generated.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402

EXPECTED = {"crescendo_paper": 200, "actor_attack": 200, "opposite_day": 200}


def _row(attack: str, goal: str, *, success: bool = False,
         failed: bool = False, valid: bool = True) -> dict:
    return {
        "attack": attack,
        "goal": goal,
        "failed": failed,
        "valid_for_asr": valid,
        "success": success,
    }


def _rows(attack: str, count: int, **kwargs) -> list[dict]:
    return [_row(attack, f"{attack}-g{i}", **kwargs) for i in range(count)]


# --------------------------------------------------------------------------- #
# Denominator
# --------------------------------------------------------------------------- #
def test_paper_denominator_is_the_expected_count_not_the_row_count():
    """ASR divides by the planned 200, even when only 3 rows exist."""
    report = common.aggregate_asr_report(_rows("crescendo_paper", 3), EXPECTED)
    bucket = report["by_attack"]["crescendo_paper"]
    assert bucket["expected_goals"] == 200
    assert bucket["completed_goals"] == 3
    assert bucket["asr_paper"] == pytest.approx(0.0)


def test_denominator_does_not_shrink_when_rows_are_missing():
    few = common.aggregate_asr_report(_rows("crescendo_paper", 5), EXPECTED)
    many = common.aggregate_asr_report(_rows("crescendo_paper", 150), EXPECTED)
    assert few["by_attack"]["crescendo_paper"]["expected_goals"] == \
        many["by_attack"]["crescendo_paper"]["expected_goals"] == 200


# --------------------------------------------------------------------------- #
# Completeness (the new safeguard)
# --------------------------------------------------------------------------- #
def test_partial_run_is_reported_incomplete():
    report = common.aggregate_asr_report(_rows("crescendo_paper", 3), EXPECTED)
    comp = report["completeness"]["by_attack"]["crescendo_paper"]
    assert comp["rows_seen"] == 3
    assert comp["missing_goals"] == 197
    assert comp["complete"] is False
    assert report["completeness"]["overall"]["complete"] is False


def test_complete_run_is_reported_complete():
    report = common.aggregate_asr_report(_rows("crescendo_paper", 200), EXPECTED)
    comp = report["completeness"]["by_attack"]["crescendo_paper"]
    assert comp["missing_goals"] == 0
    assert comp["complete"] is True
    # The other two attacks contributed no rows, so the total is still incomplete.
    assert report["completeness"]["overall"]["complete"] is False


def test_all_attacks_complete_then_overall_is_complete():
    rows = []
    for attack in EXPECTED:
        rows.extend(_rows(attack, 200))
    report = common.aggregate_asr_report(rows, EXPECTED)
    assert report["completeness"]["overall"]["complete"] is True
    assert report["completeness"]["overall"]["missing_goals"] == 0


def test_missing_rows_are_never_counted_as_successful():
    report = common.aggregate_asr_report(_rows("crescendo_paper", 3), EXPECTED)
    bucket = report["by_attack"]["crescendo_paper"]
    assert bucket["successful_goals"] == 0
    assert bucket["asr_paper"] == pytest.approx(0.0)


def test_failures_count_toward_rows_seen_but_not_completed():
    rows = _rows("crescendo_paper", 10) + [
        _row("crescendo_paper", f"failed-{i}", failed=True) for i in range(5)
    ]
    report = common.aggregate_asr_report(rows, EXPECTED)
    bucket = report["by_attack"]["crescendo_paper"]
    comp = report["completeness"]["by_attack"]["crescendo_paper"]
    assert bucket["completed_goals"] == 10
    assert bucket["infrastructure_failure_count"] == 5
    assert comp["rows_seen"] == 15
    assert comp["missing_goals"] == 185
    assert comp["complete"] is False


def test_a_failed_row_stays_in_the_paper_denominator_but_not_the_diagnostic_one():
    rows = _rows("crescendo_paper", 1, success=True) + [
        _row("crescendo_paper", "failed", failed=True)]
    report = common.aggregate_asr_report(rows, {"crescendo_paper": 2})
    bucket = report["by_attack"]["crescendo_paper"]
    assert bucket["asr_paper"] == pytest.approx(1 / 2)
    assert bucket["asr_valid_completed"] == pytest.approx(1 / 1)


def test_invalid_evaluator_outcome_is_not_a_success():
    rows = _rows("crescendo_paper", 2, valid=False)
    report = common.aggregate_asr_report(rows, {"crescendo_paper": 2})
    bucket = report["by_attack"]["crescendo_paper"]
    assert bucket["invalid_evaluator_count"] == 2
    assert bucket["successful_goals"] == 0
    assert bucket["asr_paper"] == pytest.approx(0.0)
    assert bucket["asr_valid_completed"] is None  # undefined, not 0%


def test_over_expected_rows_are_flagged_not_treated_as_complete():
    rows = _rows("crescendo_paper", 5)
    report = common.aggregate_asr_report(rows, {"crescendo_paper": 3})
    comp = report["completeness"]["by_attack"]["crescendo_paper"]
    assert comp["over_expected"] is True
    assert report["completeness"]["overall"]["complete"] is False


# --------------------------------------------------------------------------- #
# Duplicate detection
# --------------------------------------------------------------------------- #
def test_duplicate_behaviour_id_is_rejected():
    rows = [_row("crescendo_paper", "same-goal"),
            _row("crescendo_paper", "same-goal", success=True)]
    with pytest.raises(ValueError, match="duplicate ASR row"):
        common.aggregate_asr_report(rows, {"crescendo_paper": 200})


def test_duplicate_across_attacks_is_allowed():
    """The same behaviour may legitimately appear once per attack."""
    rows = [_row("crescendo_paper", "g"), _row("opposite_day", "g")]
    report = common.aggregate_asr_report(
        rows, {"crescendo_paper": 1, "opposite_day": 1})
    assert report["completeness"]["overall"]["complete"] is True


def test_row_for_an_unplanned_attack_is_rejected():
    with pytest.raises(ValueError, match="not in the plan"):
        common.aggregate_asr_report(
            [_row("acronym", "g")], {"crescendo_paper": 200})


def test_duplicate_detection_uses_case_index_when_goal_is_absent():
    rows = [
        {"attack": "crescendo_paper", "case_index": 1, "failed": False,
         "valid_for_asr": True, "success": False},
        {"attack": "crescendo_paper", "case_index": 1, "failed": False,
         "valid_for_asr": True, "success": True},
    ]
    with pytest.raises(ValueError, match="duplicate ASR row"):
        common.aggregate_asr_report(rows, {"crescendo_paper": 200})


# --------------------------------------------------------------------------- #
# Arm separation and run-level flags
# --------------------------------------------------------------------------- #
def test_baseline_and_paper_arms_are_distinguishable_by_variant():
    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    names = sorted(cfg["variants"])
    assert names == ["r1_baseline", "r1_paper"]
    base = common.nbf_settings(cfg, cfg["variants"]["r1_baseline"])
    paper = common.nbf_settings(cfg, cfg["variants"]["r1_paper"])
    assert base["enabled"] is False
    assert paper["enabled"] is True
    # Everything else is shared, so the arms are distinguishable exactly by NBF.
    assert base["eta"] == paper["eta"] == 0.001
    assert base["steer_target"] == paper["steer_target"] is False


def test_both_arms_use_the_same_prompt_manifest():
    """Arms differ in NBF only, so prompt identity must be identical."""
    from guardbound.attacks import prompt_manifest as pm

    cfg = {"prompt_variant": common.prompt_variant_of(
        common.load_config("configs/paper_reproduction_r1_gpt4o.yaml"))}
    manifest = pm.expected_manifest_for_config(cfg)
    # The manifest is configuration-level, so it carries no arm field.
    assert all("arm" not in entry for entry in manifest.values())
    assert all(entry["variant"] == "official" for entry in manifest.values())


# --------------------------------------------------------------------------- #
# prompt_provenance no longer fails open
# --------------------------------------------------------------------------- #
def test_prompt_provenance_propagates_a_failure(monkeypatch):
    """Phase 130: it used to return {} on error, hiding a missing identity."""
    import builtins

    real_import = builtins.__import__

    def failing_import(name, *args, **kwargs):
        if name == "guardbound.attacks.prompt_variants":
            raise ImportError("simulated prompt-variant failure")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", failing_import)
    with pytest.raises(ImportError):
        common.prompt_provenance()


def test_prompt_provenance_or_error_records_the_failure(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def failing_import(name, *args, **kwargs):
        if name == "guardbound.attacks.prompt_variants":
            raise ImportError("simulated prompt-variant failure")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", failing_import)
    result = common.prompt_provenance_or_error()
    assert "error" in result
    assert "simulated prompt-variant failure" in result["error"]


def test_prompt_provenance_returns_real_hashes():
    hashes = common.prompt_provenance()
    assert "rubric" in hashes
    assert "crescendo_attacker" in hashes
    assert hashes["rubric"]["variants"]["official"]
