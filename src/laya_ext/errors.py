"""Typed exception hierarchy for the standalone Laya extension.

Failures are classified at the boundary where they happen and then mapped to a
``LayaOutput``/``DecisionResult`` error category by the controller.  The
distinction matters: a serialization failure, an invalid model output, a model
failure and a resource failure are different events even though the standalone
fail-closed policy turns all of them into a fallback BLOCK.
"""
from __future__ import annotations


class LayaError(Exception):
    """Base class for all typed Laya extension errors."""

    default_reason = "laya_error"

    def __init__(self, reason: str | None = None, message: str | None = None):
        self.reason = reason or self.default_reason
        self.message = message or self.reason
        super().__init__(self.message)

    def to_dict(self) -> dict[str, str]:
        return {
            "error_type": type(self).__name__,
            "reason": self.reason,
            "message": self.message,
        }


class ConfigurationError(LayaError):
    default_reason = "configuration_error"


class InputValidationError(LayaError):
    default_reason = "invalid_input"


class ContextError(LayaError):
    default_reason = "context_error"


class SerializationFailure(LayaError):
    """Input could not be serialized under the Laya contract."""

    default_reason = "serialization_failed"
    category = "serialization_error"

    def __init__(self, reason: str | None = None, message: str | None = None, **details):
        self.details = details
        super().__init__(reason, message)


class CandidateOverflow(SerializationFailure):
    """The candidate alone, in its wrapper, exceeds the state token budget."""

    default_reason = "candidate_overflow"

    def __init__(self, candidate_tokens: int, budget_tokens: int, message: str | None = None):
        super().__init__(
            "candidate_overflow",
            message
            or (
                f"candidate requires {candidate_tokens} tokens in its wrapper, "
                f"which exceeds the state budget of {budget_tokens}; "
                "the candidate is never truncated"
            ),
            candidate_tokens=candidate_tokens,
            budget_tokens=budget_tokens,
        )
        self.candidate_tokens = candidate_tokens
        self.budget_tokens = budget_tokens


class OutputValidationError(LayaError):
    """The model output payload failed contract validation."""

    default_reason = "invalid_output"

    def __init__(
        self,
        reason: str | None = None,
        message: str | None = None,
        *,
        category: str = "invalid_output",
    ):
        self.category = category
        super().__init__(reason, message)


class ModelFailure(LayaError):
    """The model backend failed to load or execute."""

    default_reason = "model_error"


class ModelTimeout(ModelFailure):
    default_reason = "model_timeout"


class ResourceFailure(LayaError):
    """Memory/device resource exhaustion (never a safe prediction)."""

    default_reason = "resource_exhausted"


class ThresholdError(LayaError):
    default_reason = "threshold_error"
