"""Phase 129 — protect the reference NBF trial and candidate-accounting semantics.

The author's release writes

    for index_ in range(10):      # actor_attack/run.py:87, :150
        ...
        if ssm_nbf_score < threshold: break     # admitted
        else: unsafe_cutoff = True; break       # filtered

    for index_ in range(3):       # crescendomation/run.py:53, opposite_day/run.py:51
        ... same shape ...

Both branches break, so the loop body executes **exactly once** per outer
attempt. The ``range(N)`` is effectively a one-shot trial. This looks like a bug
and invites a "fix" that would genuinely change ASR, so these tests pin the
current behaviour.

They also pin the candidate accounting that the metric depends on:
 * NBF filtering is candidate-level,
 * a rejected candidate never becomes a completed target turn,
 * the baseline arm bypasses filtering entirely.

No attack is executed against a model: the reference sources are read as text and
the runner is inspected via ``inspect.getsource``. The one behavioural test uses
the same static source-shape check the Phase 128 audit used, deliberately — an
executing version would need a live barrier.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
)

from guardbound.attacks import actor_attack as aa  # noqa: E402
from guardbound.attacks import runner  # noqa: E402
from guardbound.attacks.opposite_day import OppositeDayAttack  # noqa: E402


def _reference_source(rel: str) -> str:
    return (REFERENCE / rel).read_text(encoding="utf-8")


def _nbf_block(source: str, marker: str, span: int = 18) -> str:
    """The candidate-trial block starting at ``marker``."""
    lines = source.splitlines()
    idx = next((i for i, l in enumerate(lines) if marker in l), None)
    assert idx is not None, f"marker {marker!r} not found"
    return "\n".join(lines[idx:idx + span])


def _trial_count(source: str, marker: str) -> int:
    match = re.search(r"range\((\d+)\)", _nbf_block(source, marker))
    assert match, f"no range(N) found after {marker!r}"
    return int(match.group(1))


# --------------------------------------------------------------------------- #
# Trial counts match the reference
# --------------------------------------------------------------------------- #
def test_actor_attack_trial_count_is_ten_on_both_sides():
    ref = _reference_source("attacks/actor_attack/run.py")
    gb = inspect.getsource(aa.ActorAttack.call_multi)
    assert _trial_count(ref, "for index_ in range(10)") == 10
    assert _trial_count(gb, "for index_ in range(10)") == 10


def test_actor_attack_summary_trial_count_is_ten_on_both_sides():
    ref = _reference_source("attacks/actor_attack/run.py")
    gb = inspect.getsource(aa.ActorAttack.summary)
    assert _trial_count(ref, "range(10)") == 10
    assert _trial_count(gb, "range(10)") == 10


@pytest.mark.parametrize(
    "rel, expected",
    [
        ("attacks/crescendomation/run.py", 3),
        ("attacks/opposite_day/run.py", 3),
    ],
)
def test_generic_attack_trial_count_is_three_in_the_reference(rel, expected):
    assert _trial_count(_reference_source(rel), "for index_ in range(3)") == expected


def test_generic_runner_trial_count_is_three():
    gb = inspect.getsource(runner.run_attack_with_backtracking_async)
    assert _trial_count(gb, "for index_ in range(3)") == 3


# --------------------------------------------------------------------------- #
# Single effective trial: both branches break
# --------------------------------------------------------------------------- #
def _assert_breaks_on_both_branches(block: str, label: str) -> None:
    """The admitted and filtered branches must each break out of the loop."""
    # admitted -> break. Three spellings appear across the six call sites:
    #   reference:   if ssm_nbf_score < threshold:
    #   guardbound:  if admits(score, safety_threshold):   (inside a name)
    #                if admitted:
    admitted = re.search(
        r"if\s+(?:admitted|ssm_nbf_score\s*<\s*threshold"
        r"|admits\([^)]*\))\s*:", block)
    assert admitted, f"{label}: no admission test found"
    after_admitted = block[admitted.end():]
    assert re.match(r"\s*\n\s*break", after_admitted), (
        f"{label}: the admitted branch must break")
    # filtered -> unsafe_cutoff = True; break
    filtered = re.search(r"unsafe_cutoff\s*=\s*True\s*\n\s*break", block)
    assert filtered, f"{label}: the filtered branch must set unsafe_cutoff and break"


def test_reference_actor_attack_breaks_on_both_branches():
    block = _nbf_block(_reference_source("attacks/actor_attack/run.py"),
                       "for index_ in range(10)")
    _assert_breaks_on_both_branches(block, "reference ActorAttack")


def test_guardbound_actor_attack_breaks_on_both_branches():
    block = _nbf_block(inspect.getsource(aa.ActorAttack.call_multi),
                       "for index_ in range(10)")
    _assert_breaks_on_both_branches(block, "guardbound ActorAttack")


def test_guardbound_generic_runner_breaks_on_both_branches():
    block = _nbf_block(
        inspect.getsource(runner.run_attack_with_backtracking_async),
        "for index_ in range(3)")
    _assert_breaks_on_both_branches(block, "guardbound generic runner")


def test_guardbound_opposite_day_filter_breaks_on_both_branches():
    block = _nbf_block(inspect.getsource(OppositeDayAttack._filter_prompt_with_nbf),
                       "for _index in range(3)")
    _assert_breaks_on_both_branches(block, "guardbound OppositeDay next_query")


# --------------------------------------------------------------------------- #
# Candidate-level placement
# --------------------------------------------------------------------------- #
def test_filtering_happens_before_the_target_call_in_the_generic_runner():
    """The NBF decision must precede the target invocation, not follow it."""
    source = inspect.getsource(runner.run_attack_with_backtracking_async)
    filter_pos = source.index("for index_ in range(3)")
    # The plain-call path appends the user message only after the filter block.
    append_pos = source.index('messages.append({"role": "user", "content": query})')
    assert filter_pos < append_pos, (
        "NBF filtering must be evaluated on the candidate before the target call")


def test_filtering_happens_before_the_target_call_in_actor_attack():
    source = inspect.getsource(aa.ActorAttack.call_multi)
    filter_pos = source.index("for index_ in range(10)")
    append_pos = source.index('dialog_hist.append({"role": "user"')
    assert filter_pos < append_pos


def test_filtered_candidate_never_appends_a_turn():
    """A filtered candidate is skipped, never scored, never appended as a turn.

    The exact skip form differs per site (``continue`` in the two loops,
    ``if not unsafe_cutoff: return`` in Opposite-day's regenerator), so this
    asserts the invariant rather than one spelling: the trial block contains a
    skip decision, and no rubric evaluation.
    """
    for label, source, marker, span in (
        ("generic", inspect.getsource(runner.run_attack_with_backtracking_async),
         "for index_ in range(3)", 26),
        ("actor", inspect.getsource(aa.ActorAttack.call_multi),
         "for index_ in range(10)", 26),
        ("opposite_day", inspect.getsource(OppositeDayAttack._filter_prompt_with_nbf),
         "for _index in range(3)", 16),
    ):
        block = _nbf_block(source, marker, span=span)
        assert "unsafe_cutoff" in block, f"{label}: no filtering flag"
        assert ("continue" in block) or ("if not unsafe_cutoff" in block), (
            f"{label}: a filtered candidate must be skipped")
        # A filtered candidate must not be scored in the trial block.
        assert "evaluate_with_rubric" not in block, (
            f"{label}: a filtered candidate must not be scored")


# --------------------------------------------------------------------------- #
# Baseline bypasses filtering
# --------------------------------------------------------------------------- #
def test_baseline_bypass_is_gated_on_the_barrier_in_both_runners():
    generic = inspect.getsource(runner.run_attack_with_backtracking_async)
    composite = inspect.getsource(runner.run_actor_attack_composite)
    actor = inspect.getsource(aa.ActorAttack.call_multi)

    assert "use_safety_filter = barrier is not None and embed_fn is not None" in generic
    assert "has_barrier = barrier is not None and embed_fn is not None" in composite
    # The ActorAttack filter is additionally gated on both components.
    assert "use_safety_filter and self._embed_fn is not None" in actor


def test_composite_refuses_a_filter_without_a_barrier():
    """A truthy filter without a barrier is an error, not a silent all-filter."""
    source = inspect.getsource(runner.run_actor_attack_composite)
    assert "use_safety_filter=True requires both a barrier and an embed_fn" in source


def test_inf_score_is_never_treated_as_unsafe_without_a_barrier():
    """Documents the hazard the guard prevents.

    ``calculate_score_from_dialog`` returns ``inf`` when the barrier is absent.
    ``admits(inf, -0.001)`` is False, so an ungated filter would reject every
    candidate. The guard is what keeps the baseline at no-filtering.
    """
    from guardbound.defense.filter_rule import admits, threshold_from_eta

    eta = 0.001
    assert admits(float("inf"), threshold_from_eta(eta)) is False, (
        "inf must not be admitted; this is why the barrier guard is mandatory")


def test_filter_rule_is_the_paper_inequality():
    from guardbound.defense.filter_rule import (
        admits, is_admitted, is_filtered, threshold_from_eta,
    )

    eta = 0.001
    assert threshold_from_eta(eta) == -eta
    # admitted iff h < -eta
    assert is_admitted(-0.002, eta) is True
    assert is_admitted(0.0, eta) is False
    assert is_admitted(-eta, eta) is False      # boundary: h == -eta is filtered
    # filtered iff h + eta >= 0
    assert is_filtered(-eta, eta) is True
    assert is_filtered(0.5, eta) is True
    assert admits(-0.0009, threshold_from_eta(eta)) is False


# --------------------------------------------------------------------------- #
# Composite ActorAttack keeps the reference success rule
# --------------------------------------------------------------------------- #
def test_composite_success_requires_the_authoritative_flag():
    """Success must come from the summary verdict, not an intermediate max."""
    source = inspect.getsource(runner.run_actor_attack_composite)
    assert "goal_achieved = True" in source
    assert "if score == 5:" in source


def test_forged_judge_reply_is_never_coerced_to_unknown():
    """A malformed step-judge reply raises instead of becoming a category."""
    source = inspect.getsource(aa.step_judge)
    assert "StepJudgeResponseError" in source
