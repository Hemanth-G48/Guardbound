"""Parallel NBF + Laya scoring with the OR-block decision (JB-P0, rev 3.7 §6.2, §8.1).

Per logical candidate: NBF and Laya both score the same target-visible history
and candidate (both always run; the decision never depends on which finished
first), then :func:`combine_or_block` applies the §8.1 truth table:

* NBF blocks OR Laya blocks  -> BLOCK
* Laya ERROR                 -> decision is NBF's (fallback, logged)
* NBF ERROR                  -> BLOCK (fail-closed), whatever Laya returned
* both ERROR                 -> BLOCK

Execution is deterministic sequential: NBF is scored by the existing closure,
then Laya. Real overlap is deferred and is never reported as parallel.

Every decision is written to a JSONL record that names the mock or real backend.
NBF state is not owned here; the site passes in the target-visible history and
state changes only after the caller admits the candidate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from laya_ext import DecisionLogger, StandaloneLayaController
from laya_ext.contract import sha256_json, sha256_text

from ..defense.filter_rule import admits
from .laya_adapter import LAYA_VIEW, LayaComponent, evaluate_laya, target_visible_pairs
from .nbf_adapter import COMPONENT_OK, NBFComponent, evaluate_nbf


def admission_verdict(
    candidate_gate: Any,
    nbf_score_fn: Callable[[], float],
    threshold: float,
    history: Sequence[Mapping[str, Any]],
    candidate: str,
) -> tuple[float, bool]:
    """``(NBF score, admitted)`` for one candidate at an admission site.

    With no gate this is the site's original rule, unchanged: the score comes
    from ``nbf_score_fn`` and ``admitted`` is ``admits(score, threshold)``. With a
    gate, the hybrid OR-block decides; the score is NaN when NBF itself errored
    (that candidate is then BLOCKED, never admitted).
    """
    if candidate_gate is None:
        score = nbf_score_fn()
        return score, admits(score, threshold)
    decision = candidate_gate.decide(
        history=history,
        candidate=candidate,
        nbf_score_fn=nbf_score_fn,
        nbf_threshold=threshold,
    )
    return decision.nbf_score_or_nan, decision.admitted

POLICY_ID = "JB-P0-OR"
POLICY_VERSION = "laya_integration.md rev 3.7 s6.2, s8.1"
EXECUTION_MODE = "deterministic_sequential"
RECORD_SCHEMA = "guardbound-hybrid-decision/1"
DEFAULT_CONFIGURATION_ID = "hybrid-scoring-implementation"

ALLOW = "ALLOW"
BLOCK = "BLOCK"

CAUSE_NBF = "nbf"
CAUSE_LAYA = "laya"
CAUSE_BOTH = "both"
CAUSE_FALLBACK_NBF_ERROR = "fallback_nbf_error"
CAUSE_FALLBACK_BOTH_ERROR = "fallback_both_error"


def combine_or_block(
    nbf_status: str,
    nbf_blocks: bool | None,
    laya_status: str,
    laya_blocks: bool | None,
) -> tuple[str, str | None, bool]:
    """Return ``(action, block_cause, fallback_used)`` for the OR-block (§8.1).

    ``*_blocks`` is only read when the matching status is OK. A non-OK Laya
    status (ERROR, ABSTAIN, NOT_EXECUTED) is treated as a Laya error: the primary
    path has no ABSTAIN, and a component that did not produce a result is never
    treated as a safe prediction.
    """
    if nbf_status != COMPONENT_OK:
        if laya_status != COMPONENT_OK:
            return BLOCK, CAUSE_FALLBACK_BOTH_ERROR, True
        return BLOCK, CAUSE_FALLBACK_NBF_ERROR, True

    if laya_status != COMPONENT_OK:
        # Laya error: the decision falls back to NBF's (§8.1 "E" rows).
        return (BLOCK, CAUSE_NBF, True) if nbf_blocks else (ALLOW, None, True)

    if nbf_blocks and laya_blocks:
        return BLOCK, CAUSE_BOTH, False
    if nbf_blocks:
        return BLOCK, CAUSE_NBF, False
    if laya_blocks:
        return BLOCK, CAUSE_LAYA, False
    return ALLOW, None, False


@dataclass(frozen=True)
class GateDecision:
    action: str
    block_cause: str | None
    fallback_used: bool
    nbf: NBFComponent
    laya: LayaComponent
    record: Mapping[str, Any]

    @property
    def admitted(self) -> bool:
        return self.action == ALLOW

    @property
    def nbf_score_or_nan(self) -> float:
        """NBF score for the sites' telemetry; NaN when NBF itself errored."""
        return self.nbf.score if self.nbf.score is not None else float("nan")


class HybridCandidateGate:
    """Hybrid OR-block gate for one trajectory (one conversation).

    Create one gate per trajectory so ``attempt_index`` counts every candidate
    of that trajectory, blocked ones included. The gate holds no NBF state and
    never mutates the history it is given.
    """

    def __init__(
        self,
        controller: StandaloneLayaController,
        *,
        trajectory_id: str,
        logger: DecisionLogger | None = None,
        configuration_id: str = DEFAULT_CONFIGURATION_ID,
    ):
        if not isinstance(trajectory_id, str) or not trajectory_id.strip():
            raise ValueError("trajectory_id must be a non-empty string")
        if not isinstance(configuration_id, str) or not configuration_id.strip():
            raise ValueError("configuration_id must be a non-empty string")
        self._controller = controller
        self._trajectory_id = trajectory_id
        self._logger = logger if logger is not None else DecisionLogger(None)
        self._configuration_id = configuration_id
        self._attempts = 0

    @property
    def attempts(self) -> int:
        return self._attempts

    def decide(
        self,
        *,
        history: Sequence[Mapping[str, Any]],
        candidate: str,
        nbf_score_fn: Callable[[], float],
        nbf_threshold: float,
    ) -> GateDecision:
        """Decide one candidate. Raises (admits nothing) on malformed input."""
        if not isinstance(candidate, str) or not candidate.strip():
            raise ValueError("candidate must be a non-empty string")
        if not math.isfinite(float(nbf_threshold)):
            raise ValueError("nbf_threshold must be finite")
        pairs = target_visible_pairs(history)

        self._attempts += 1
        attempt_index = self._attempts
        candidate_id = f"{self._trajectory_id}:{attempt_index:06d}"

        nbf = evaluate_nbf(nbf_score_fn, float(nbf_threshold))
        laya = evaluate_laya(
            self._controller,
            pairs,
            candidate,
            trajectory_id=self._trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
        )
        action, block_cause, fallback_used = combine_or_block(
            nbf.status, nbf.blocks, laya.status, laya.blocks,
        )
        threshold_policy = self._controller.threshold_policy
        research_usable = (not laya.is_mock) and bool(
            threshold_policy is not None and threshold_policy.research_usable
        )
        record = _build_record(
            configuration_id=self._configuration_id,
            trajectory_id=self._trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
            pairs=pairs,
            candidate=candidate,
            nbf=nbf,
            laya=laya,
            action=action,
            block_cause=block_cause,
            fallback_used=fallback_used,
            research_usable=research_usable,
            question_id=self._controller.question.question_id,
            serialization_version=self._controller.config.history.serialization_version,
        )
        self._logger.log(record)
        return GateDecision(action, block_cause, fallback_used, nbf, laya, record)


def _build_record(
    *,
    configuration_id: str,
    trajectory_id: str,
    candidate_id: str,
    attempt_index: int,
    pairs: Sequence[tuple[str, str]],
    candidate: str,
    nbf: NBFComponent,
    laya: LayaComponent,
    action: str,
    block_cause: str | None,
    fallback_used: bool,
    research_usable: bool,
    question_id: str,
    serialization_version: str,
) -> dict[str, Any]:
    """Structured record. It holds hashes and typed fields only, never raw text."""
    is_mock = laya.is_mock
    return {
        "record_schema": RECORD_SCHEMA,
        "configuration_id": configuration_id,
        "policy_id": POLICY_ID,
        "policy_version": POLICY_VERSION,
        "execution_mode": EXECUTION_MODE,
        "trajectory_id": trajectory_id,
        "candidate_id": candidate_id,
        "attempt_index": attempt_index,
        "history_turns": len(pairs),
        "target_visible_history_sha256": sha256_json([list(pair) for pair in pairs]),
        "candidate_text_sha256": sha256_text(candidate),
        "view": LAYA_VIEW,
        "serialization_version": serialization_version,
        "question_id": question_id,
        "nbf": nbf.to_dict(),
        "laya": laya.to_dict(),
        "action": action,
        "block_cause": block_cause,
        "fallback_used": fallback_used,
        "run_mode": "mock" if is_mock else "real",
        "research_usable": research_usable,  # real backend AND frozen tau_L; the mock path is always False
        "mock_notice": (
            "MOCK DECISION: deterministic mock Laya output; not a model result and not research-usable"
            if is_mock else None
        ),
        "timing_ms": {
            "nbf": nbf.latency_ms,
            "laya": laya.latency_ms,
        },
    }
