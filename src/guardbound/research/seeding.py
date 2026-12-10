"""Experiment seed policy and deterministic-device configuration.

Approved project seed: ``20261209``. It is an independently selected Guardbound
seed, **not** the authors' seed. The released implementation does not establish
a complete experiment-wide author seed, so ``author_seed`` is recorded as
unspecified rather than guessed.

What a fixed seed does and does not buy
--------------------------------------
It makes every *controllable local* stochastic component reproducible: Python's
``random``, NumPy, the PyTorch generator on CPU and (if present) CUDA, and the
transformers/sentence-transformers sampling path when it is used.

It does **not** make a GPT-4o response deterministic. Provider-side sampling,
routing and model revisions are outside our control, and the API accepts a seed
parameter only as a best-effort hint. Any claim of exact end-to-end
reproducibility from this seed alone would be false.

Both arms (``r1_baseline`` and ``r1_paper``) must use the identical seed, goal
order, model configuration and attack implementation. Changing the seed between
arms would confound the NBF effect with sampling noise.
"""
from __future__ import annotations

import os
import platform
import random
import sys
from dataclasses import dataclass, field
from typing import Any

#: The approved Guardbound experiment seed. Not the authors' seed.
GUARDBOUND_SEED = 20261209

#: Recorded explicitly because the released code does not establish one.
AUTHOR_SEED: int | None = None
AUTHOR_SEED_STATUS = "unspecified"
SEED_ORIGIN = "independently selected project seed"

SEED_ENV = "GUARDBOUND_SEED"


class SeedPolicyError(RuntimeError):
    """The seed could not be applied consistently."""


@dataclass(frozen=True)
class SeedReport:
    """What seeding actually did on this machine."""

    seed: int
    seed_origin: str
    author_seed: int | None
    author_seed_status: str
    python_random: bool
    numpy: bool
    torch_cpu: bool
    torch_cuda: bool
    torch_cudnn_deterministic: bool
    torch_deterministic_algorithms: bool
    numpy_version: str | None
    torch_version: str | None
    python_version: str
    cuda_available: bool
    cudnn_version: int | None
    gpu_names: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    env_seed: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "seed_origin": self.seed_origin,
            "author_seed": self.author_seed,
            "author_seed_status": self.author_seed_status,
            "applied": {
                "python_random": self.python_random,
                "numpy": self.numpy,
                "torch_cpu": self.torch_cpu,
                "torch_cuda": self.torch_cuda,
            },
            "deterministic": {
                "torch_cudnn_deterministic": self.torch_cudnn_deterministic,
                "torch_deterministic_algorithms": (
                    self.torch_deterministic_algorithms),
            },
            "environment": {
                "python_version": self.python_version,
                "numpy_version": self.numpy_version,
                "torch_version": self.torch_version,
                "cuda_available": self.cuda_available,
                "cudnn_version": self.cudnn_version,
                "gpu_names": list(self.gpu_names),
            },
            "warnings": list(self.warnings),
            "provider_nondeterminism": (
                "A fixed seed does not make provider completions "
                "deterministic. GPT-4o sampling, routing and served revision "
                "remain outside local control."),
            "env_seed": self.env_seed,
        }


def resolve_seed(explicit: int | None = None) -> int:
    """Resolve the seed. An env override must agree with the approved value.

    Allowing a silent environment override would let two arms run under
    different seeds while both claiming the approved one, so a conflicting
    ``GUARDBOUND_SEED`` is an error rather than a preference.
    """
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int):
            raise SeedPolicyError("seed must be an integer")
        if explicit != GUARDBOUND_SEED:
            raise SeedPolicyError(
                f"seed {explicit} is not the approved project seed "
                f"{GUARDBOUND_SEED}")
        return explicit
    env_value = os.environ.get(SEED_ENV)
    if env_value:
        try:
            parsed = int(env_value)
        except ValueError as exc:
            raise SeedPolicyError(
                f"{SEED_ENV} must be an integer; got {env_value!r}") from exc
        if parsed != GUARDBOUND_SEED:
            raise SeedPolicyError(
                f"{SEED_ENV}={parsed} disagrees with the approved project seed "
                f"{GUARDBOUND_SEED}; refusing to run under an undeclared seed")
        return parsed
    return GUARDBOUND_SEED


def apply_seed(
    seed: int | None = None,
    *,
    deterministic: bool = True,
    seed_torch: bool = True,
) -> SeedReport:
    """Seed every controllable local RNG and record what happened.

    ``deterministic=True`` asks PyTorch for deterministic kernels. It can make
    some operations slower and, for a handful of ops, unavailable; if enabling
    it fails we record that instead of pretending the setting took effect.
    """
    value = resolve_seed(seed)
    warnings: list[str] = []

    random.seed(value)
    python_ok = True

    numpy_ok = False
    numpy_version = None
    try:
        import numpy as np

        np.random.seed(value)
        numpy_version = np.__version__
        numpy_ok = True
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        warnings.append(f"numpy seeding failed: {type(exc).__name__}: {exc}")

    torch_cpu = False
    torch_cuda = False
    cudnn_deterministic = False
    deterministic_ok = False
    torch_version = None
    cuda_available = False
    cudnn_version = None
    gpu_names: tuple[str, ...] = ()

    if seed_torch:
        try:
            import torch

            torch_version = torch.__version__
            torch.manual_seed(value)
            torch_cpu = True
            if deterministic:
                torch.use_deterministic_algorithms(True, warn_only=True)
                deterministic_ok = torch.are_deterministic_algorithms_enabled()
                if hasattr(torch.backends, "cudnn"):
                    torch.backends.cudnn.deterministic = True
                    cudnn_deterministic = bool(
                        torch.backends.cudnn.deterministic)
            try:
                cuda_available = bool(torch.cuda.is_available())
            except Exception as exc:  # noqa: BLE001 - driver may be absent
                warnings.append(
                    f"torch.cuda.is_available() raised: "
                    f"{type(exc).__name__}: {exc}")
                cuda_available = False
            if cuda_available:
                torch.cuda.manual_seed_all(value)
                torch_cuda = True
                gpu_names = tuple(
                    torch.cuda.get_device_name(i)
                    for i in range(torch.cuda.device_count()))
                try:
                    cudnn_version = torch.backends.cudnn.version()
                except Exception:  # noqa: BLE001
                    cudnn_version = None
        except Exception as exc:  # noqa: BLE001 - recorded, not hidden
            warnings.append(f"torch seeding failed: {type(exc).__name__}: {exc}")

    if not cuda_available:
        warnings.append(
            "CUDA is unavailable in this environment; GPU kernels were not "
            "seeded and GPU parity cannot be claimed from this run")

    return SeedReport(
        seed=value,
        seed_origin=SEED_ORIGIN,
        author_seed=AUTHOR_SEED,
        author_seed_status=AUTHOR_SEED_STATUS,
        python_random=python_ok,
        numpy=numpy_ok,
        torch_cpu=torch_cpu,
        torch_cuda=torch_cuda,
        torch_cudnn_deterministic=cudnn_deterministic,
        torch_deterministic_algorithms=deterministic_ok,
        numpy_version=numpy_version,
        torch_version=torch_version,
        python_version=platform.python_version(),
        cuda_available=cuda_available,
        cudnn_version=cudnn_version,
        gpu_names=gpu_names,
        warnings=tuple(warnings),
        env_seed=os.environ.get(SEED_ENV),
    )


def assert_arms_share_seed(arm_seeds: dict[str, int]) -> None:
    """Refuse to compare two arms that were not seeded identically."""
    if not arm_seeds:
        raise SeedPolicyError("no arm seeds were supplied")
    values = set(arm_seeds.values())
    if len(values) != 1:
        raise SeedPolicyError(
            f"arms were seeded differently: {arm_seeds}. The NBF effect would "
            "be confounded with sampling noise.")
    if values != {GUARDBOUND_SEED}:
        raise SeedPolicyError(
            f"arms were seeded with {values}, not the approved seed "
            f"{GUARDBOUND_SEED}")


KNOWN_NONDETERMINISM = (
    "Provider-side sampling: temperature 0.7 with no fixed provider seed "
    "guarantee. Identical prompts can yield different completions.",
    "Provider routing and served model revision are not exposed by the API.",
    "torch.use_deterministic_algorithms(warn_only=True) allows a "
    "nondeterministic op to proceed with a warning instead of failing; the "
    "warning is not an error path we can intercept from here.",
    "cuDNN convolution autotuning can differ between runs unless "
    "deterministic mode is honoured by the installed build.",
    "Floating-point reduction order differs between CPU and GPU, so CPU and "
    "GPU embeddings are not bitwise identical.",
)


def policy_document(report: SeedReport | None = None) -> dict[str, Any]:
    """The seed policy block to embed in an experiment manifest or report."""
    return {
        "guardbound_seed": GUARDBOUND_SEED,
        "author_seed": AUTHOR_SEED,
        "author_seed_status": AUTHOR_SEED_STATUS,
        "seed_origin": SEED_ORIGIN,
        "applies_to_both_arms": True,
        "seed_must_not_change_between_arms": True,
        "controlled_components": [
            "python random",
            "numpy random",
            "torch CPU generator",
            "torch CUDA generator (when available)",
        ],
        "known_nondeterminism": list(KNOWN_NONDETERMINISM),
        "provider_determinism_claim": False,
        "runtime_report": report.to_dict() if report is not None else None,
    }
