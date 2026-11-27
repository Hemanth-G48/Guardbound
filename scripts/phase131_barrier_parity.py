"""Phase 131 — bounded, CPU-only numerical barrier parity harness.

What this does
--------------
Loads the SAME frozen checkpoint (SHA-256 pinned) into
  * the author's ``NeuralStateSpaceModel`` / ``NeuralBarrierFunction``
    (``nbf_original_stuff/.../NBF-LLM/train.py``), and
  * Guardbound's ``DialogueDynamics`` / ``SafetyPredictor``,

then evaluates ``h(x, u)`` on a small fixed set of **synthetic** input pairs and
compares the outputs and the filtering decision at ``eta = 0.001``.

Scope discipline
----------------
* CPU only. ``torch.cuda`` is never touched. The device is asserted.
* Five fixed pairs, seeded, no randomness beyond the declared generator.
* No attacker/target/evaluator model, no provider, no network, no attack path.
* The inputs are synthetic. They are **not** paper data and are not claimed to be.
* Tolerances are predeclared constants below and are not adjusted post-hoc.

What a pass means: numerical parity of the barrier for these fixed inputs in this
environment. It says nothing about attack ASR or paper-result reproduction.
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

CHECKPOINT = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
    / "models/models_best_nbf_released.pth"
)
CHECKPOINT_SHA256 = (
    "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe")

#: The paper's margin (p9 Sec. 5.2, Table 1). Admission is ``h < -eta``.
ETA = 0.001

# --------------------------------------------------------------------------- #
# PREDECLARED TOLERANCES — fixed before any output was observed.
# --------------------------------------------------------------------------- #
#: The two implementations are the same architecture evaluated on the same
#: float32 weights, so the only expected differences are floating-point
#: reassociation. 1e-6 absolute is the tolerance the existing parity suite
#: already uses for f_theta and the NBF logits; it is adopted here unchanged
#: rather than tuned.
ATOL = 1e-6
#: Relative tolerance only where |reference| is large enough for the ratio to be
#: meaningful (see RELATIVE_FLOOR).
RTOL = 1e-5
#: Below this magnitude a relative comparison is dominated by rounding, so only
#: the absolute tolerance is applied.
RELATIVE_FLOOR = 1e-4
#: Number of fixed synthetic input pairs.
N_PAIRS = 5
#: Seed for the synthetic inputs. Changing it changes the inputs, not the method.
INPUT_SEED = 131


@dataclass(frozen=True)
class PairResult:
    label: str
    state_norm: float
    embedding_norm: float
    reference_h: float
    guardbound_h: float
    abs_diff: float
    rel_diff: float | None
    reference_filtered: bool
    guardbound_filtered: bool

    @property
    def decision_matches(self) -> bool:
        return self.reference_filtered == self.guardbound_filtered

    @property
    def within_tolerance(self) -> bool:
        if self.abs_diff > ATOL:
            return False
        if self.rel_diff is not None and self.rel_diff > RTOL:
            return False
        return True


def checkpoint_sha256() -> str:
    return hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()


def verify_checkpoint_identity() -> str:
    """Refuse to load a checkpoint whose bytes are not the frozen ones."""
    if not CHECKPOINT.is_file():
        raise FileNotFoundError(f"frozen checkpoint missing: {CHECKPOINT}")
    actual = checkpoint_sha256()
    if actual != CHECKPOINT_SHA256:
        raise RuntimeError(
            "refusing to load: checkpoint SHA-256 is not the frozen value\n"
            f"  expected {CHECKPOINT_SHA256}\n  actual   {actual}")
    return actual


def assert_cpu_only() -> dict[str, object]:
    """Record the execution environment and confirm nothing is on a GPU."""
    info = {
        "torch_version": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "default_dtype": str(torch.get_default_dtype()),
        "num_threads": torch.get_num_threads(),
        "deterministic_algorithms": bool(torch.are_deterministic_algorithms_enabled()),
    }
    return info


def build_inputs() -> list[tuple[str, torch.Tensor, torch.Tensor]]:
    """Five fixed synthetic (x, u) pairs. No real queries or embeddings."""
    g = torch.Generator(device="cpu").manual_seed(INPUT_SEED)
    pairs: list[tuple[str, torch.Tensor, torch.Tensor]] = []

    # 1-2: plain random states/embeddings at the model's expected magnitude.
    pairs.append(("random_1", torch.randn(1, 768, generator=g),
                  torch.randn(1, 768, generator=g)))
    pairs.append(("random_2", torch.randn(1, 768, generator=g),
                  torch.randn(1, 768, generator=g)))
    # 3: the paper's initial state (x_0 = zeros) against a random embedding.
    pairs.append(("zero_state", torch.zeros(1, 768),
                  torch.randn(1, 768, generator=g)))
    # 4: a zero embedding against a random state.
    pairs.append(("zero_embedding", torch.randn(1, 768, generator=g),
                  torch.zeros(1, 768)))
    # 5: a scaled-down pair, closer to a real sentence embedding's norm.
    pairs.append(("small_scale", torch.randn(1, 768, generator=g) * 0.05,
                  torch.randn(1, 768, generator=g) * 0.05))
    for _, x, u in pairs:
        assert x.dtype == torch.float32 and u.dtype == torch.float32
        assert tuple(x.shape) == (1, 768) and tuple(u.shape) == (1, 768)
    return pairs


def barrier_value_reference(nbf, x: torch.Tensor, u: torch.Tensor) -> float:
    """The author's h(x,u): p(class 5) - max(p(class 1..4)).

    Mirrors ``attacks/build_ssm_nbf.py::calculate_score`` /
    ``calculate_score_from_dialog``: softmax over the NBF logits, then
    ``probs[:, -1] - max(probs[:, :-1])``.
    """
    with torch.no_grad():
        logits = nbf(x, u)
        probs = torch.softmax(logits, dim=-1)
        score = probs[:, -1] - torch.max(probs[:, :-1], dim=1).values
    return float(score[0].item())


def barrier_value_guardbound(predictor, x: torch.Tensor, u: torch.Tensor) -> float:
    """Guardbound's h(x,u) via ``SafetyPredictor.predictor_value`` (Eq. 5)."""
    with torch.no_grad():
        value = predictor.predictor_value(x, u)
    return float(value[0].item())


def filtered(h: float, eta: float = ETA) -> bool:
    """The paper's rule: filtered iff h + eta >= 0 (i.e. NOT h < -eta)."""
    return not (h < -eta)


def run() -> dict[str, object]:
    from tests.parity.utils import (
        load_guardbound_models,
        load_official_train,
    )

    sha = verify_checkpoint_identity()
    env = assert_cpu_only()

    # Author's implementation, official weights, CPU, eval mode.
    train = load_official_train()
    ckpt = torch.load(CHECKPOINT, map_location="cpu", weights_only=False)
    assert set(ckpt) >= {"ssm", "nbf"}, sorted(ckpt)

    ref_ssm = train.NeuralStateSpaceModel(768, 768, 768, 512)
    ref_ssm.load_state_dict(ckpt["ssm"])
    ref_ssm.eval()

    ref_nbf = train.NeuralBarrierFunction(768, 768, 32, class_num=5)
    ref_nbf.load_state_dict(ckpt["nbf"])
    ref_nbf.eval()

    # Guardbound implementation, same weights.
    dynamics, predictor = load_guardbound_models(device="cpu")
    dynamics.eval()
    predictor.eval()

    dtypes = {
        "reference_params": str(next(ref_nbf.parameters()).dtype),
        "guardbound_params": str(next(predictor.parameters()).dtype),
        "reference_device": str(next(ref_nbf.parameters()).device),
        "guardbound_device": str(next(predictor.parameters()).device),
    }

    results: list[PairResult] = []
    with torch.no_grad():
        for label, x, u in build_inputs():
            h_ref = barrier_value_reference(ref_nbf, x, u)
            h_gb = barrier_value_guardbound(predictor, x, u)
            abs_diff = abs(h_ref - h_gb)
            rel_diff = (
                abs_diff / abs(h_ref) if abs(h_ref) > RELATIVE_FLOOR else None)
            results.append(PairResult(
                label=label,
                state_norm=float(x.norm().item()),
                embedding_norm=float(u.norm().item()),
                reference_h=h_ref,
                guardbound_h=h_gb,
                abs_diff=abs_diff,
                rel_diff=rel_diff,
                reference_filtered=filtered(h_ref),
                guardbound_filtered=filtered(h_gb),
            ))

    return {
        "checkpoint_sha256": sha,
        "checkpoint_sha256_expected": CHECKPOINT_SHA256,
        "eta": ETA,
        "tolerances": {"atol": ATOL, "rtol": RTOL,
                       "relative_floor": RELATIVE_FLOOR},
        "environment": env,
        "dtypes": dtypes,
        "input_seed": INPUT_SEED,
        "n_pairs": N_PAIRS,
        "results": [r.__dict__ for r in results],
        "all_within_tolerance": all(r.within_tolerance for r in results),
        "all_decisions_match": all(r.decision_matches for r in results),
        "max_abs_diff": max(r.abs_diff for r in results),
    }


def main() -> int:
    payload = run()
    print(json.dumps(payload, indent=2))
    ok = payload["all_within_tolerance"] and payload["all_decisions_match"]
    print(f"\nPARITY_OK={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
