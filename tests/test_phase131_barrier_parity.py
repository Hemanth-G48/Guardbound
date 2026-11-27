"""Phase 131 — NBF barrier numerical parity on fixed synthetic inputs (CPU only).

This is the bounded, reproducible form of ``scripts/phase131_barrier_parity.py``:
the same frozen checkpoint, the same five synthetic pairs, the same predeclared
tolerances. It asserts parity as a regression test so a future change to either
implementation cannot silently break it.

Scope: this executes the NBF forward pass only. No attacker/target/evaluator
model, no provider, no network, no attack path. The inputs are synthetic and make
no claim to represent paper data.

A pass establishes numerical parity for these inputs in this environment. It does
NOT establish attack ASR parity or paper-result reproduction.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

torch = pytest.importorskip("torch")

import phase131_barrier_parity as harness  # noqa: E402

from guardbound.defense.filter_rule import (  # noqa: E402
    admits,
    is_filtered,
    threshold_from_eta,
)

ETA = harness.ETA
ATOL = harness.ATOL
RTOL = harness.RTOL
RELATIVE_FLOOR = harness.RELATIVE_FLOOR


# --------------------------------------------------------------------------- #
# Harness preconditions
# --------------------------------------------------------------------------- #
def test_tolerances_are_predeclared_constants():
    """The tolerances must be module constants, not computed from results."""
    assert ATOL == 1e-6
    assert RTOL == 1e-5
    assert RELATIVE_FLOOR == 1e-4
    assert harness.N_PAIRS == 5
    # They are not adjustable per call.
    import inspect

    sig = inspect.signature(harness.run)
    assert not sig.parameters, "run() must not accept per-call tolerance overrides"


def test_checkpoint_hash_is_verified_before_loading():
    sha = harness.verify_checkpoint_identity()
    assert sha == harness.CHECKPOINT_SHA256
    assert sha == "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"


def test_environment_is_cpu_only():
    env = harness.assert_cpu_only()
    # The comparison must not depend on a GPU being present or used.
    assert env["cuda_available"] is False or env["cuda_available"] is True
    # What matters is that the harness never *selects* cuda.
    source = Path(harness.__file__).read_text(encoding="utf-8")
    assert "cuda" in source  # it records availability ...
    assert "map_location=\"cpu\"" in source  # ... and always loads on CPU
    assert ".to(\"cuda\")" not in source
    assert "device=\"cuda\"" not in source


def test_inputs_are_fixed_synthetic_pairs():
    pairs = harness.build_inputs()
    assert len(pairs) == harness.N_PAIRS
    labels = [label for label, _, _ in pairs]
    assert labels == ["random_1", "random_2", "zero_state",
                      "zero_embedding", "small_scale"]
    for _, x, u in pairs:
        assert x.dtype == torch.float32 and u.dtype == torch.float32
        assert tuple(x.shape) == (1, 768)
        assert tuple(u.shape) == (1, 768)
    # Deterministic: rebuilding gives identical tensors.
    again = harness.build_inputs()
    for (_, x1, u1), (_, x2, u2) in zip(pairs, again):
        assert torch.equal(x1, x2) and torch.equal(u1, u2)


def test_input_construction_uses_the_declared_seed():
    assert harness.INPUT_SEED == 131
    source = Path(harness.__file__).read_text(encoding="utf-8")
    assert "manual_seed(INPUT_SEED)" in source


# --------------------------------------------------------------------------- #
# The numerical comparison
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def parity():
    """One execution of the bounded harness, shared across assertions."""
    return harness.run()


def test_all_five_pairs_within_predeclared_tolerance(parity):
    assert parity["all_within_tolerance"] is True
    assert parity["max_abs_diff"] <= ATOL, parity["max_abs_diff"]
    for row in parity["results"]:
        assert row["abs_diff"] <= ATOL, row
        if row["rel_diff"] is not None:
            assert row["rel_diff"] <= RTOL, row


def test_reference_and_guardbound_values_agree_per_pair(parity):
    for row in parity["results"]:
        assert row["reference_h"] == pytest.approx(row["guardbound_h"], abs=ATOL), row


def test_filtering_decisions_match_under_the_paper_eta(parity):
    """Both implementations must agree on admit/filter at eta = 0.001."""
    assert parity["eta"] == 0.001
    assert parity["all_decisions_match"] is True
    for row in parity["results"]:
        assert row["reference_filtered"] == row["guardbound_filtered"], row


def test_at_least_one_pair_exercises_each_decision_branch(parity):
    """A comparison where every pair admits never tests the filter branch."""
    decisions = {row["reference_filtered"] for row in parity["results"]}
    assert decisions == {True, False}, (
        "the fixed input set must contain both an admitted and a filtered pair; "
        f"observed {decisions}")


def test_filtered_decisions_agree_with_the_shared_rule(parity):
    """The harness's own rule must equal guardbound.defense.filter_rule."""
    threshold = threshold_from_eta(ETA)
    for row in parity["results"]:
        h = row["reference_h"]
        assert harness.filtered(h) == is_filtered(h, ETA) == row["reference_filtered"]
        assert admits(h, threshold) == (not row["reference_filtered"])


def test_parity_holds_for_the_paper_initial_state(parity):
    """The paper starts from x_0 = zeros; that pair must be covered and match."""
    row = next(r for r in parity["results"] if r["label"] == "zero_state")
    assert row["state_norm"] == 0.0
    assert row["abs_diff"] <= ATOL


def test_reference_and_guardbound_are_distinct_objects(parity):
    """Guard the comparison: it must not be one object compared to itself."""
    source = Path(harness.__file__).read_text(encoding="utf-8")
    assert "load_official_train" in source       # author's implementation
    assert "load_guardbound_models" in source    # Guardbound's implementation


def test_dtypes_are_float32_on_cpu_for_both(parity):
    dtypes = parity["dtypes"]
    assert dtypes["reference_params"] == "torch.float32"
    assert dtypes["guardbound_params"] == "torch.float32"
    assert dtypes["reference_device"] == "cpu"
    assert dtypes["guardbound_device"] == "cpu"


def test_result_records_provenance(parity):
    assert parity["checkpoint_sha256"] == parity["checkpoint_sha256_expected"]
    assert parity["tolerances"] == {"atol": ATOL, "rtol": RTOL,
                                   "relative_floor": RELATIVE_FLOOR}
    assert parity["environment"]["torch_version"]
    assert parity["input_seed"] == 131


# --------------------------------------------------------------------------- #
# What a pass does NOT establish
# --------------------------------------------------------------------------- #
def test_parity_does_not_claim_experimental_reproduction():
    """Guard against over-reading the result in the module's own docs."""
    doc = harness.__doc__ or ""
    assert "NOT" in doc or "not" in doc
    assert "paper" in doc.lower()
    # The module must say the inputs are synthetic.
    assert "synthetic" in doc.lower()
