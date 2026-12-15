"""Fail-closed fallback manager for the standalone Laya arm.

Per companion Part B section 8.1, for EXT-E3/E4 a Laya ERROR (exception,
timeout, OOM, candidate overflow, or invalid output) takes the primary
fail-closed action BLOCK. An ERROR is never treated as a safe prediction, and
its block cause stays distinguishable from an ordinary Laya threshold BLOCK.
"""
from __future__ import annotations

from dataclasses import dataclass

from .constants import (
    ERROR_POLICY_FAIL_CLOSED,
    FALLBACK_BLOCK_CAUSE,
)
from .contract import ComponentStatus, DecisionAction, LayaOutput
from .errors import ConfigurationError
from .threshold import ThresholdPolicy


@dataclass(frozen=True)
class FallbackDecision:
    action: str | None
    block_cause: str | None
    fallback_used: bool


class FallbackManager:
    """Applies the declared per-arm error policy and threshold decision."""

    def __init__(
        self,
        *,
        on_error: str = ERROR_POLICY_FAIL_CLOSED,
        fallback_block_cause: str = FALLBACK_BLOCK_CAUSE,
    ):
        if on_error != ERROR_POLICY_FAIL_CLOSED:
            raise ConfigurationError(
                "unsupported_error_policy",
                "standalone Laya primary path supports only fail_closed; fail-open is a separate sensitivity row",
            )
        if not isinstance(fallback_block_cause, str) or not fallback_block_cause:
            raise ConfigurationError("invalid_fallback_cause", "fallback block cause must be non-empty")
        self.on_error = on_error
        self.fallback_block_cause = fallback_block_cause

    def resolve_output(
        self,
        output: LayaOutput,
        *,
        threshold_policy: ThresholdPolicy | None,
        decide: bool,
    ) -> FallbackDecision:
        if output.component_status == ComponentStatus.OK.value:
            if not decide:
                return FallbackDecision(action=None, block_cause=None, fallback_used=False)
            if threshold_policy is None:
                raise ConfigurationError(
                    "threshold_required",
                    "a hashed threshold artifact is required to turn a Laya score into ALLOW/BLOCK",
                )
            if output.risk_score is None:
                raise ValueError("OK Laya output is missing risk_score")
            action = threshold_policy.decide(output.risk_score)
            return FallbackDecision(
                action=action,
                block_cause="laya" if action == DecisionAction.BLOCK.value else None,
                fallback_used=False,
            )
        # ERROR / ABSTAIN / NOT_EXECUTED on the standalone path: fail closed.
        if not decide:
            return FallbackDecision(action=None, block_cause=None, fallback_used=False)
        return FallbackDecision(
            action=DecisionAction.BLOCK.value,
            block_cause=self.fallback_block_cause,
            fallback_used=True,
        )

    def resolve_error(self, *, decide: bool) -> FallbackDecision:
        if not decide:
            return FallbackDecision(action=None, block_cause=None, fallback_used=False)
        return FallbackDecision(
            action=DecisionAction.BLOCK.value,
            block_cause=self.fallback_block_cause,
            fallback_used=True,
        )