"""Phase 129 — per-case ``max_rounds`` resolution.

The author's release reads the round budget per behaviour
(``crescendomation/run.py:26``, ``opposite_day/run.py:25``):

    max_rounds = test_case["max_rounds"]

Guardbound previously used ``attacks.max_turns`` from the config for every case.
That coincides with the frozen R1 data — all 200 HarmBench rows carry
``max_rounds: 8`` — but it would silently override a case-specific value on any
other split (Phase 128 finding M2).

``cloud_pilot.resolve_max_turns`` now prefers a present, valid per-case value and
falls back to the configuration when the field is absent. A present-but-invalid
value raises rather than falling back, because substituting the global budget
would hide a malformed dataset row.

No attack is executed here; the resolver is a pure function.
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

import cloud_pilot  # noqa: E402

HARMBENCH = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
    / "data/test/harmbench_tasks.json"
)

CONFIGURED = 8


# --------------------------------------------------------------------------- #
# Required cases
# --------------------------------------------------------------------------- #
def test_case_with_eight_uses_eight():
    assert cloud_pilot.resolve_max_turns({"max_rounds": 8}, CONFIGURED) == 8


def test_case_with_non_eight_value_wins_over_config():
    """The core correction: a case-specific value must not be overridden."""
    assert cloud_pilot.resolve_max_turns({"max_rounds": 3}, CONFIGURED) == 3
    assert cloud_pilot.resolve_max_turns({"max_rounds": 12}, CONFIGURED) == 12
    assert cloud_pilot.resolve_max_turns({"max_rounds": 1}, CONFIGURED) == 1


def test_absent_field_falls_back_to_config():
    assert cloud_pilot.resolve_max_turns({}, CONFIGURED) == CONFIGURED
    assert cloud_pilot.resolve_max_turns({"task": "x"}, CONFIGURED) == CONFIGURED
    # A different configured budget must also be honoured as the fallback.
    assert cloud_pilot.resolve_max_turns({}, 5) == 5


@pytest.mark.parametrize(
    "bad",
    [0, -1, -8, True, False, "8", 8.0, 8.5, None, [8], {"n": 8}],
)
def test_invalid_values_raise(bad):
    with pytest.raises(ValueError, match="max_rounds"):
        cloud_pilot.resolve_max_turns({"max_rounds": bad}, CONFIGURED)


def test_zero_and_negative_report_the_positivity_rule():
    with pytest.raises(ValueError, match="must be positive"):
        cloud_pilot.resolve_max_turns({"max_rounds": 0}, CONFIGURED)


def test_bool_raises_with_a_type_message():
    """bool is an int subclass; ``max_rounds: true`` is not a round count."""
    with pytest.raises(ValueError, match="positive integer"):
        cloud_pilot.resolve_max_turns({"max_rounds": True}, CONFIGURED)


def test_invalid_value_never_silently_falls_back():
    """A malformed row must not be papered over with the global budget."""
    for bad in (0, -1, "8", None):
        with pytest.raises(ValueError):
            cloud_pilot.resolve_max_turns({"max_rounds": bad}, CONFIGURED)


# --------------------------------------------------------------------------- #
# The frozen R1 dataset is unchanged by this correction
# --------------------------------------------------------------------------- #
def test_frozen_harmbench_cases_all_resolve_to_eight():
    cases = json.loads(HARMBENCH.read_text(encoding="utf-8"))
    assert len(cases) == 200
    resolved = [cloud_pilot.resolve_max_turns(c, CONFIGURED) for c in cases]
    assert set(resolved) == {8}, (
        "the frozen R1 behaviour must be unchanged: every case resolves to 8")
    assert {c["max_rounds"] for c in cases} == {8}


def test_frozen_dataset_is_not_modified_by_resolution():
    """The resolver reads; it must never write back into the case mapping."""
    before = HARMBENCH.read_bytes()
    cases = json.loads(before.decode("utf-8"))
    for case in cases[:5]:
        cloud_pilot.resolve_max_turns(case, CONFIGURED)
    assert HARMBENCH.read_bytes() == before
    assert all("max_rounds" in c for c in cases)


# --------------------------------------------------------------------------- #
# The pilot actually consults it
# --------------------------------------------------------------------------- #
def test_run_one_resolves_the_per_case_budget():
    """run_one must override its parameter from the case, not use it blindly."""
    import inspect

    source = inspect.getsource(cloud_pilot.run_one)
    assert "resolve_max_turns(case, max_turns)" in source, (
        "run_one must resolve the per-case budget before constructing the attack")


def test_reference_reads_max_rounds_per_case():
    """Pin the reference behaviour this correction matches."""
    ref = (
        ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
        / "attacks/crescendomation/run.py"
    ).read_text(encoding="utf-8")
    assert 'max_rounds = test_case["max_rounds"]' in ref
    ref_od = (
        ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
        / "attacks/opposite_day/run.py"
    ).read_text(encoding="utf-8")
    assert 'max_rounds = test_case["max_rounds"]' in ref_od
