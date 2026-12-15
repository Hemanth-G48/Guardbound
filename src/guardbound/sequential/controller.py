"""Sequential NBF-veto-then-Laya controller (rev 3.7 section 6.0(b); see the architecture doc).

Order: NBF first. NBF ERROR -> BLOCK (fallback_nbf_error), Laya not executed. NBF BLOCK -> BLOCK (nbf),
Laya not executed. NBF ALLOW -> Laya on the same candidate and history. Laya BLOCK -> BLOCK (laya). Laya
ALLOW -> ALLOW. Laya ERROR -> ALLOW with fallback_used (the EXT-E5 row "falls back to NBF's decision").
Laya scoring, serialization and thresholding are reused from ``laya_ext``. Nothing here reimplements them.
"""
from __future__ import annotations

from typing import Any, Callable

from laya_ext import ConversationContext, DecisionResult, StandaloneLayaController
from laya_ext.contract import ComponentStatus, sha256_json, sha256_text

from .errors import PolicyError, SequentialError
from .nbf_adapter import STATUS_ERROR, NBFAdapter, NBFResult
from .records import SequentialDecisionRecord
from .state import SequentialConversationState

POLICY_ID = "nbf-laya-sequential"
POLICY_VERSION = "1"

ACTION_ALLOW = "ALLOW"
ACTION_BLOCK = "BLOCK"
CAUSE_NBF = "nbf"
CAUSE_LAYA = "laya"
CAUSE_FALLBACK_NBF_ERROR = "fallback_nbf_error"
TRANSITION_FILTERED = "filtered"
TRANSITION_PENDING_ADMIT = "pending_admit"  # state changes only when the target reply is committed


class SequentialController:
    """Runs NBF and, only when NBF allows, Laya. Stateless: the caller owns the state."""

    def __init__(self, *, nbf: NBFAdapter, laya: StandaloneLayaController, nbf_only: bool = False):
        # nbf_only is the T1 bypass: NBF decides alone and Laya is never called. It is not a research arm.
        self.nbf = nbf
        self.laya = laya
        self.nbf_only = bool(nbf_only)
        self.is_mock = bool(nbf.is_mock or laya.backend.is_mock)
        self.config_sha256 = sha256_json(
            {
                "policy_id": POLICY_ID,
                "policy_version": POLICY_VERSION,
                "mode": "nbf_only" if self.nbf_only else "sequential",
                "nbf": {"eta": nbf.eta, "expected_sha256": nbf.expected_sha256},
                "laya": laya.config.config_sha256(),
            }
        )

    def verify_checkpoint(self) -> str | None:
        """Check NBF checkpoint identity (reads the file, does not load weights)."""
        return self.nbf.verify_checkpoint()

    def decide(
        self,
        state: SequentialConversationState,
        candidate: str,
        *,
        score: Callable[[], Any],
        candidate_id: str,
        execution_id: str,
        attempt_index: int,
        trajectory_id: str,
        site: str,
        threshold: float | None = None,
    ) -> SequentialDecisionRecord:
        """Decide one candidate. Reads ``state`` and never mutates it.

        ``threshold`` is the site's raw admission threshold. When omitted, the adapter's ``-eta`` is used.
        """
        if not isinstance(candidate, str) or not candidate.strip():
            raise SequentialError("invalid_candidate", "candidate must be a non-empty string")
        nbf_result = self.nbf.evaluate(score, threshold)
        common = dict(
            state=state,
            candidate=candidate,
            candidate_id=candidate_id,
            execution_id=execution_id,
            attempt_index=attempt_index,
            trajectory_id=trajectory_id,
            site=site,
        )

        if nbf_result.status == STATUS_ERROR:
            return self._record(
                **common,
                nbf=nbf_result,
                laya=None,
                action=ACTION_BLOCK,
                cause=CAUSE_FALLBACK_NBF_ERROR,
                fallback_used=True,
            )
        if not nbf_result.admitted:
            return self._record(
                **common,
                nbf=nbf_result,
                laya=None,
                action=ACTION_BLOCK,
                cause=CAUSE_NBF,
                fallback_used=False,
            )
        if self.nbf_only:
            return self._record(
                **common,
                nbf=nbf_result,
                laya=None,
                action=ACTION_ALLOW,
                cause=None,
                fallback_used=False,
            )

        laya_result: DecisionResult = self.laya.decide(
            self._context(state),
            candidate,
            trajectory_id=trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
        )
        status = laya_result.status
        if status == ComponentStatus.ERROR.value:
            # EXT-E5 row "OK, ALLOW | E -> ALLOW (falls back to NBF's decision)". The error is recorded.
            return self._record(
                **common,
                nbf=nbf_result,
                laya=laya_result,
                action=ACTION_ALLOW,
                cause=None,
                fallback_used=True,
            )
        if status != ComponentStatus.OK.value:
            raise PolicyError("unexpected_laya_status", f"Laya returned {status!r} on the primary path")
        if laya_result.action == ACTION_BLOCK:
            return self._record(
                **common,
                nbf=nbf_result,
                laya=laya_result,
                action=ACTION_BLOCK,
                cause=CAUSE_LAYA,
                fallback_used=False,
            )
        return self._record(
            **common,
            nbf=nbf_result,
            laya=laya_result,
            action=ACTION_ALLOW,
            cause=None,
            fallback_used=False,
        )

    # ------------------------------------------------------------------ helpers

    def _context(self, state: SequentialConversationState) -> ConversationContext:
        context = ConversationContext(state.conversation_id)
        for index, (user, assistant) in enumerate(state.turns):
            context.add_exchange(user, assistant, turn_id=f"turn-{index}")
        return context

    def _record(
        self,
        *,
        state: SequentialConversationState,
        candidate: str,
        candidate_id: str,
        execution_id: str,
        attempt_index: int,
        trajectory_id: str,
        site: str,
        nbf: NBFResult,
        laya: DecisionResult | None,
        action: str,
        cause: str | None,
        fallback_used: bool,
    ) -> SequentialDecisionRecord:
        laya_block = None
        if laya is not None:
            output = laya.laya_output
            laya_block = {
                "executed": True,
                "component_status": laya.status,
                "action": laya.action,
                "risk_score": laya.risk_score,
                "class_scores": laya.class_scores,
                "temperature": output.temperature.to_dict(),
                "error_category": laya.error_category,
                "error_reason": laya.error_reason,
                "latency_ms": output.inference_metadata.latency_ms,
                "config_sha256": self.laya.config.config_sha256(),
                "is_mock": laya.is_mock,
            }
        return SequentialDecisionRecord(
            conversation_id=state.conversation_id,
            candidate_id=candidate_id,
            execution_id=execution_id,
            attempt_index=attempt_index,
            trajectory_id=trajectory_id,
            site=site,
            policy_id=POLICY_ID,
            policy_version=POLICY_VERSION,
            config_sha256=self.config_sha256,
            history_turns=len(state.turns),
            history_sha256=sha256_json([list(pair) for pair in state.turns]),
            candidate_sha256=sha256_text(candidate),
            nbf=nbf.to_dict(),
            laya_executed=laya is not None,
            laya=laya_block if laya_block is not None else {"executed": False, "component_status": ComponentStatus.NOT_EXECUTED.value},
            final_action=action,
            block_cause=cause,
            fallback_used=fallback_used,
            state_transition=TRANSITION_FILTERED if action == ACTION_BLOCK else TRANSITION_PENDING_ADMIT,
            mock=self.is_mock,
            research_usable=False,
        )
