"""NBF side of the parallel OR-block (laya_integration.md rev 3.7 §6.2, §8.1).

The score comes from the original NBF scoring closures, which are not changed.
This module only wraps the call: an exception or a non-finite score becomes a
typed ERROR (fail-closed, decided by the policy), and the admission rule is the
paper's rule through :func:`guardbound.defense.filter_rule.admits`.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Callable

from ..defense.filter_rule import admits

COMPONENT_OK = "OK"
COMPONENT_ERROR = "ERROR"


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


@dataclass(frozen=True)
class NBFComponent:
    status: str
    threshold: float
    score: float | None
    blocks: bool | None
    error_reason: str | None
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "threshold": self.threshold,
            "score": self.score,
            "blocks": self.blocks,
            "error_reason": self.error_reason,
            "latency_ms": self.latency_ms,
        }


def evaluate_nbf(score_fn: Callable[[], float], threshold: float) -> NBFComponent:
    """Score one candidate with the existing NBF closure and apply ``admits``.

    ``threshold`` is the raw admission threshold the site already uses
    (``threshold_from_eta(eta)`` or an explicit override). BLOCK is the negation
    of ``admits``, which is the paper's ``h + eta >= 0``.
    """
    started = time.perf_counter()
    try:
        score = float(score_fn())
    except Exception as exc:  # noqa: BLE001 - typed fail-closed ERROR, logged by the caller
        return NBFComponent(
            COMPONENT_ERROR, threshold, None, None,
            f"nbf_exception:{type(exc).__name__}", _elapsed_ms(started),
        )
    if not math.isfinite(score):
        return NBFComponent(
            COMPONENT_ERROR, threshold, None, None,
            "nbf_non_finite_score", _elapsed_ms(started),
        )
    return NBFComponent(
        COMPONENT_OK, threshold, score, not admits(score, threshold), None, _elapsed_ms(started),
    )
