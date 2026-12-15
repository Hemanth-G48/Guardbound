"""Independent adapter over the existing NBF decision rule.

The NBF score is computed by a caller-supplied zero-argument function, which is the
site's existing ``calculate_score_from_dialog`` (or ``_calculate_score``) call. This module
only classifies that result, applies :func:`guardbound.defense.filter_rule.admits`, and checks
checkpoint identity. It does not reimplement the NBF algorithm, and it never writes to NBF state.
"""
from __future__ import annotations

import dataclasses
import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from guardbound.defense.filter_rule import admits, threshold_from_eta

from .errors import CheckpointIdentityError, SequentialConfigError

# Identity of the released NBF checkpoint that EXT-E2/E5 must use (rev 3.7 section 8.1).
NBF_CHECKPOINT_SHA256 = "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"

STATUS_OK = "OK"
STATUS_ERROR = "ERROR"
ERROR_MODEL = "nbf_model_error"
ERROR_RESOURCE = "nbf_resource_error"
ERROR_INVALID_OUTPUT = "nbf_invalid_output"


@dataclass(frozen=True)
class NBFResult:
    """Typed NBF decision for one candidate. ``admitted`` is ``None`` when the status is ERROR."""

    status: str
    score: float | None
    admitted: bool | None
    eta: float
    threshold: float
    error_reason: str | None
    checkpoint_sha256: str | None
    is_mock: bool

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def sha256_file(path: str | Path, chunk_size: int = 1 << 20) -> str:
    """Stream a file and return its lowercase SHA-256 hex digest."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


class NBFAdapter:
    """Wraps the existing NBF rule. Holds only eta, checkpoint identity and the mock flag."""

    def __init__(
        self,
        *,
        eta: float,
        checkpoint_path: str | Path | None,
        expected_sha256: str | None,
        is_mock: bool,
    ):
        if isinstance(eta, bool) or not isinstance(eta, (int, float)) or not math.isfinite(eta) or eta < 0:
            raise SequentialConfigError("invalid_eta", f"eta must be a finite non-negative number, got {eta!r}")
        if expected_sha256 is not None and (
            not isinstance(expected_sha256, str)
            or len(expected_sha256) != 64
            or any(ch not in "0123456789abcdef" for ch in expected_sha256)
        ):
            raise SequentialConfigError("invalid_sha256", "expected_sha256 must be 64 lowercase hex characters")
        self.eta = float(eta)
        self.threshold = threshold_from_eta(self.eta)  # -eta, the raw admission threshold
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self.expected_sha256 = expected_sha256
        self.is_mock = bool(is_mock)

    def verify_checkpoint(self) -> str | None:
        """Check the checkpoint file's SHA-256 against the expected value.

        Reads the file only. It does not load weights. Returns the observed digest, or ``None``
        when no checkpoint path is configured.
        """
        if self.checkpoint_path is None:
            return None
        if not self.checkpoint_path.is_file():
            raise CheckpointIdentityError("checkpoint_missing", f"no file at {self.checkpoint_path}")
        observed = sha256_file(self.checkpoint_path)
        if self.expected_sha256 is not None and observed != self.expected_sha256:
            raise CheckpointIdentityError(
                "checkpoint_sha256_mismatch",
                f"{self.checkpoint_path} has sha256 {observed}, expected {self.expected_sha256}",
            )
        return observed

    def evaluate(self, score: Callable[[], Any], threshold: float | None = None) -> NBFResult:
        """Run the injected score function and classify the outcome.

        Exceptions become ERROR results and keep their type and message in ``error_reason``. They
        are not swallowed. ``+inf`` is a valid score (the original code uses it when no filter is
        installed), so it yields BLOCK as before. NaN and non-numeric values are ERROR.
        """
        # The site's raw threshold wins over eta, so a site override is honoured exactly.
        effective = self.threshold if threshold is None else float(threshold)
        if math.isnan(effective) or math.isinf(effective):
            raise SequentialConfigError("invalid_threshold", "threshold must be finite")
        identity = self.checkpoint_path is not None and self.expected_sha256 is not None
        checkpoint_sha = self.expected_sha256 if identity else None
        try:
            raw = score()
        except MemoryError as exc:
            return self._error(ERROR_RESOURCE, f"MemoryError: {exc}", checkpoint_sha, threshold)
        except Exception as exc:  # any scorer failure is a component ERROR, recorded with its cause
            return self._error(ERROR_MODEL, f"{type(exc).__name__}: {exc}", checkpoint_sha, threshold)
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            return self._error(ERROR_INVALID_OUTPUT, f"{type(raw).__name__}: {exc}", checkpoint_sha, threshold)
        if math.isnan(value):
            return self._error(ERROR_INVALID_OUTPUT, "score is NaN", checkpoint_sha, threshold)
        admitted = admits(value, effective)
        return NBFResult(
            status=STATUS_OK,
            score=value,
            admitted=admitted,
            eta=self.eta,
            threshold=effective,
            error_reason=None,
            checkpoint_sha256=checkpoint_sha,
            is_mock=self.is_mock,
        )

    def _error(self, reason: str, detail: str, checkpoint_sha: str | None, threshold: float | None = None) -> NBFResult:
        return NBFResult(
            status=STATUS_ERROR,
            score=None,
            admitted=None,
            eta=self.eta,
            threshold=self.threshold if threshold is None else float(threshold),
            error_reason=f"{reason}: {detail}",
            checkpoint_sha256=checkpoint_sha,
            is_mock=self.is_mock,
        )
