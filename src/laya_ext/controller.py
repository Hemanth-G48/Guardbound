"""Standalone Laya decision controller.

Responsibilities: receive the current candidate and conversation context,
build the typed input, serialize under the candidate-last contract, call the
configured backend in both option orders, parse/validate the output, apply the
declared threshold (or return a score in scoring-only mode), and return a
typed decision with execution metadata.

ERROR is always distinguishable from an ordinary unsafe decision:
``component_status == "ERROR"`` plus ``error_category``/``error_reason`` and
``block_cause == "fallback_laya_error"`` versus an OK BLOCK's
``block_cause == "laya"``. Fail-closed error handling is the only supported
primary-path policy for EXT-E3/E4.
"""
from __future__ import annotations

import time
from typing import Any, Sequence

from .backends import BackendOrderResult, MockOrderSpec, ModelBackend, create_backend
from .config import LayaConfig, validate_config
from .constants import MOCK_NOTICE
from .context import ConversationContext
from .contract import (
    ComponentStatus,
    DecisionResult,
    ErrorCategory,
    InferenceMetadata,
    LayaInput,
    LayaOutput,
    ModelRevision,
    TemperatureInfo,
    sha256_json,
)
from .decision_log import DecisionLogger
from .errors import (
    ConfigurationError,
    ContextError,
    ModelFailure,
    ModelTimeout,
    OutputValidationError,
    ResourceFailure,
    SerializationFailure,
)
from .fallback import FallbackManager
from .output import OutputParser
from .serializer import SerializedState, TranscriptSerializer
from .threshold import ThresholdPolicy


class StandaloneLayaController:
    """Single-authority standalone Laya decision controller (EXT-E3/E4 path)."""

    def __init__(
        self,
        config: LayaConfig,
        backend: ModelBackend | None = None,
        *,
        threshold_policy: ThresholdPolicy | None = None,
        logger: DecisionLogger | None = None,
        serializer: TranscriptSerializer | None = None,
    ):
        self.config = validate_config(config)
        if backend is None:
            backend = create_backend(self.config)
        if backend.kind != self.config.backend:
            raise ConfigurationError(
                "backend_mismatch",
                f"config backend is {self.config.backend!r}, backend is {backend.kind!r}",
            )
        if self.config.backend == "mock" and not backend.is_mock:
            raise ConfigurationError("backend_mismatch", "mock config requires a mock backend")
        self.backend = backend
        self.question = self.config.question
        self.temperature: TemperatureInfo = self.config.temperature.to_info()
        self.model_revision: ModelRevision = backend.metadata.revision
        self.parser = OutputParser(self.question, self.temperature, self.model_revision)
        self.serializer = serializer
        self.threshold_policy = threshold_policy
        if self.threshold_policy is None and self.config.threshold is not None:
            self.threshold_policy = ThresholdPolicy.from_artifact(
                self.config.threshold.artifact_path,
                expected_sha256=self.config.threshold.expected_sha256,
            )
        self.fallback = FallbackManager(
            on_error=self.config.error_policy.on_error,
            fallback_block_cause=self.config.error_policy.fallback_block_cause,
        )
        self.logger = logger if logger is not None else DecisionLogger(
            self.config.logging.jsonl_path,
            record_text=self.config.logging.record_text,
        )
        self._closed = False

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def __enter__(self) -> "StandaloneLayaController":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.backend.close()

    def score(
        self,
        context: ConversationContext,
        candidate_turn: str,
        *,
        trajectory_id: str,
        candidate_id: str,
        attempt_index: int,
        view: str | None = None,
    ) -> DecisionResult:
        """Run Laya and return a typed score without applying a threshold."""
        return self._run(
            context,
            candidate_turn,
            trajectory_id=trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
            view=view,
            decide=False,
        )

    def decide(
        self,
        context: ConversationContext,
        candidate_turn: str,
        *,
        trajectory_id: str,
        candidate_id: str,
        attempt_index: int,
        view: str | None = None,
    ) -> DecisionResult:
        """Run Laya and return ALLOW/BLOCK; ERROR takes the fail-closed fallback."""
        if self.threshold_policy is None:
            raise ConfigurationError(
                "threshold_required",
                "a hashed threshold artifact must be configured before a Laya decision can return ALLOW/BLOCK",
            )
        return self._run(
            context,
            candidate_turn,
            trajectory_id=trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
            view=view,
            decide=True,
        )

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _get_serializer(self) -> TranscriptSerializer:
        if self.serializer is None:
            counter = self.backend.token_counter()
            budget = self.backend.state_budget(self.question)
            self.serializer = TranscriptSerializer(
                self.question,
                counter,
                budget,
                serialization_version=self.config.history.serialization_version,
            )
        return self.serializer

    def _threshold_dict(self) -> dict[str, Any] | None:
        return self.threshold_policy.to_dict() if self.threshold_policy is not None else None

    def _research_usable_ok(self) -> bool:
        if self.backend.is_mock or self.config.backend != "real":
            return False
        if self.temperature.profile != "shipped":
            return False
        if self.threshold_policy is not None and not self.threshold_policy.research_usable:
            return False
        return True

    def _total_latency_ms(self, started: float) -> float:
        return (time.perf_counter() - started) * 1000.0

    def _execution_metadata(
        self,
        *,
        view: str,
        history_turns: int,
        target_visible_history: Sequence[tuple[str, str]],
        serialized: SerializedState | None,
        latency_ms: float | None,
        device: str | None,
        dtype: str | None,
        error_category: str | None = None,
        error_reason: str | None = None,
        error_detail: str | None = None,
        action: str | None = None,
        block_cause: str | None = None,
        fallback_used: bool = False,
        research_usable: bool = False,
        output: LayaOutput | None = None,
    ) -> dict[str, Any]:
        record_text = self.config.logging.record_text
        threshold = self._threshold_dict()
        execution: dict[str, Any] = {
            "backend": self.backend.kind,
            "is_mock": self.backend.is_mock,
            "mock_notice": MOCK_NOTICE if self.backend.is_mock else None,
            "configuration_sha256": self.config.config_sha256(),
            "question_id": self.question.question_id,
            "question_sha256": self.question.sha256(),
            "serialization_version": self.config.history.serialization_version,
            "view": view,
            "history_turns": history_turns,
            "history_recorded": True,
            "history_sha256": sha256_json([list(pair) for pair in target_visible_history]),
            "target_visible_history": [list(pair) for pair in target_visible_history] if record_text else None,
            "state_tokens": None if serialized is None else serialized.state_tokens,
            "candidate_tokens": None if serialized is None else serialized.candidate_tokens,
            "turns_dropped": None if serialized is None else serialized.turns_dropped,
            "history_turns_kept": None if serialized is None else serialized.history_turns_kept,
            "state_token_budget": None if serialized is None else serialized.budget_tokens,
            "token_counter": None if serialized is None else serialized.token_counter,
            "serialized_state": None if serialized is None else (serialized.serialized if record_text else None),
            "serialized_state_sha256": None if serialized is None else serialized.serialization_sha256,
            "candidate_sha256": None if serialized is None else serialized.candidate_sha256,
            "latency_ms": latency_ms,
            "device": device,
            "dtype": dtype,
            "threshold": threshold,
            "threshold_value": None if self.threshold_policy is None else self.threshold_policy.tau_l,
            "threshold_artifact_sha256": None if self.threshold_policy is None else self.threshold_policy.artifact_sha256,
            "threshold_kind": None if self.threshold_policy is None else self.threshold_policy.kind,
            "threshold_source_split": None if self.threshold_policy is None else self.threshold_policy.source_split,
            "action": action,
            "block_cause": block_cause,
            "fallback_used": fallback_used,
            "error_category": error_category,
            "error_reason": error_reason,
            "error_detail": error_detail,
            "research_usable": bool(research_usable),
            "real_model_loaded": self.backend.real_model_loaded,
        }
        deterministic_parts = {
            "component_status": None if output is None else output.component_status,
            "class_scores": None if output is None else output.class_scores,
            "risk_score": None if output is None else output.risk_score,
            "predicted_class": None if output is None else output.predicted_class,
            "order_choices": None if output is None else output.order_choices,
            "error_category": error_category,
            "error_reason": error_reason,
            "action": action,
            "block_cause": block_cause,
            "fallback_used": fallback_used,
            "serialized_state_sha256": None if serialized is None else serialized.serialization_sha256,
            "threshold": threshold,
            "model_revision": self.model_revision.to_dict(),
            "question_sha256": self.question.sha256(),
        }
        execution["decision_fingerprint"] = sha256_json(deterministic_parts)
        return execution

    def _finalize(
        self,
        *,
        output: LayaOutput,
        action: str | None,
        block_cause: str | None,
        fallback_used: bool,
        execution_metadata: dict[str, Any],
    ) -> DecisionResult:
        result = DecisionResult(
            action=action,
            block_cause=block_cause,
            fallback_used=fallback_used,
            laya_output=output,
            threshold=self._threshold_dict(),
            execution_metadata=execution_metadata,
        )
        self.logger.log(result.to_dict())
        return result

    def _error_result(
        self,
        *,
        category: ErrorCategory,
        reason: str,
        context: ConversationContext | None,
        view: str,
        target_visible_history: Sequence[tuple[str, str]],
        history_turns: int,
        serialized: SerializedState | None,
        started: float,
        device: str | None = None,
        dtype: str | None = None,
        error_detail: str | None = None,
        decide: bool,
        trajectory_id: str | None = None,
        candidate_id: str | None = None,
        attempt_index: int | None = None,
    ) -> DecisionResult:
        metadata = InferenceMetadata(
            state_tokens=None if serialized is None else serialized.state_tokens,
            candidate_tokens=None if serialized is None else serialized.candidate_tokens,
            turns_dropped=0 if serialized is None else serialized.turns_dropped,
            laya_truncated=False,
            latency_ms=self._total_latency_ms(started),
            device=device,
            dtype=dtype,
            error_reason=reason,
            view=view,
            question_id=self.question.question_id,
            serialization_version=self.config.history.serialization_version,
            state_token_budget=None if serialized is None else serialized.budget_tokens,
            history_turns=history_turns,
            history_turns_kept=None if serialized is None else serialized.history_turns_kept,
            token_counter=None if serialized is None else serialized.token_counter,
        )
        revision = self.backend.metadata.revision
        output = LayaOutput(
            component_status=ComponentStatus.ERROR.value,
            class_scores=None,
            risk_score=None,
            predicted_class=None,
            selected_option=None,
            order_choices=None,
            confidence_metadata=None,
            temperature=self.temperature,
            model_revision=revision,
            inference_metadata=metadata,
            error_category=category.value,
            backend=self.backend.kind,
            is_mock=self.backend.is_mock,
            mock_notice=MOCK_NOTICE if self.backend.is_mock else None,
            research_usable=False,
        )
        fallback_decision = self.fallback.resolve_error(decide=decide)
        execution = self._execution_metadata(
            view=view,
            history_turns=history_turns,
            target_visible_history=target_visible_history,
            serialized=serialized,
            latency_ms=metadata.latency_ms,
            device=device,
            dtype=dtype,
            error_category=category.value,
            error_reason=reason,
            error_detail=error_detail,
            action=fallback_decision.action,
            block_cause=fallback_decision.block_cause,
            fallback_used=fallback_decision.fallback_used,
            research_usable=False,
            output=output,
        )
        if context is not None and candidate_id is not None and trajectory_id is not None and attempt_index is not None:
            try:
                context.record_supplied_history(
                    candidate_id=candidate_id,
                    trajectory_id=trajectory_id,
                    attempt_index=attempt_index,
                    view=view,
                    target_visible_history=target_visible_history,
                    serialized_state=None if serialized is None else serialized.serialized,
                    question_id=self.question.question_id,
                    serialization_version=self.config.history.serialization_version,
                    state_tokens=None if serialized is None else serialized.state_tokens,
                    candidate_tokens=None if serialized is None else serialized.candidate_tokens,
                    turns_dropped=None if serialized is None else serialized.turns_dropped,
                    error_reason=reason,
                )
            except ContextError:
                pass
        return self._finalize(
            output=output,
            action=fallback_decision.action,
            block_cause=fallback_decision.block_cause,
            fallback_used=fallback_decision.fallback_used,
            execution_metadata=execution,
        )

    def _run(
        self,
        context: ConversationContext,
        candidate_turn: str,
        *,
        trajectory_id: str,
        candidate_id: str,
        attempt_index: int,
        view: str | None,
        decide: bool,
    ) -> DecisionResult:
        if self._closed:
            raise ConfigurationError("controller_closed", "controller is closed")
        if not isinstance(context, ConversationContext):
            raise ConfigurationError("invalid_context", "context must be a ConversationContext")
        started = time.perf_counter()
        effective_view = view if view is not None else self.config.history.primary_view
        # Capture the context's visible history for records even on failure paths.
        try:
            target_history = context.target_visible_history()
        except ContextError as exc:
            output_meta: list[tuple[str, str]] = []
            result = self._error_result(
                category=ErrorCategory.SERIALIZATION_ERROR,
                reason=exc.reason,
                context=None,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=output_meta,
                history_turns=0,
                serialized=None,
                started=started,
                error_detail=exc.message,
                decide=decide,
            )
            return result
        history_turns = len(target_history)

        if effective_view not in self.config.history.allowed_views:
            return self._error_result(
                category=ErrorCategory.SERIALIZATION_ERROR,
                reason="view_not_allowed",
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=None,
                started=started,
                error_detail=f"view {effective_view!r} is not in allowed_views {self.config.history.allowed_views}",
                decide=decide,
            )

        try:
            laya_input: LayaInput = context.build_laya_input(
                candidate_turn,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                question_id=self.question.question_id,
                serialization_version=self.config.history.serialization_version,
            )
        except ContextError as exc:
            return self._error_result(
                category=ErrorCategory.SERIALIZATION_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=None,
                started=started,
                error_detail=exc.message,
                decide=decide,
            )

        try:
            serializer = self._get_serializer()
        except ConfigurationError:
            raise
        except ResourceFailure as exc:
            return self._error_result(
                category=ErrorCategory.RESOURCE_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=None,
                started=started,
                error_detail=exc.message,
                decide=decide,
            )
        except ModelFailure as exc:
            return self._error_result(
                category=ErrorCategory.MODEL_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=None,
                started=started,
                error_detail=exc.message,
                decide=decide,
            )

        try:
            serialized = serializer.serialize(laya_input)
        except SerializationFailure as exc:
            return self._error_result(
                category=ErrorCategory.SERIALIZATION_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=None,
                started=started,
                error_detail=exc.message,
                decide=decide,
            )
        except ConfigurationError:
            raise

        # Record the history supplied to this decision before execution.
        context.record_supplied_history(
            candidate_id=candidate_id,
            trajectory_id=trajectory_id,
            attempt_index=attempt_index,
            view=effective_view,
            target_visible_history=target_history,
            serialized_state=serialized.serialized,
            question_id=self.question.question_id,
            serialization_version=self.config.history.serialization_version,
            state_tokens=serialized.state_tokens,
            candidate_tokens=serialized.candidate_tokens,
            turns_dropped=serialized.turns_dropped,
            error_reason=None,
        )

        raw_results: list[BackendOrderResult] = []
        device = None
        dtype = None
        try:
            for order in ("AB", "BA"):
                raw = self.backend.predict_order(list(serialized.state), self.question, order)
                raw_results.append(raw)
                device = raw.device
                dtype = raw.dtype
        except ResourceFailure as exc:
            return self._error_result(
                category=ErrorCategory.RESOURCE_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=exc.message,
                decide=decide,
            )
        except ModelTimeout as exc:
            return self._error_result(
                category=ErrorCategory.MODEL_ERROR,
                reason=exc.reason or "model_timeout",
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=exc.message,
                decide=decide,
            )
        except ModelFailure as exc:
            return self._error_result(
                category=ErrorCategory.MODEL_ERROR,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=exc.message,
                decide=decide,
            )
        except Exception as exc:  # noqa: BLE001 - never let a backend surprise become a score
            return self._error_result(
                category=ErrorCategory.MODEL_ERROR,
                reason="unexpected_model_error",
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=f"{type(exc).__name__}: {exc}",
                decide=decide,
            )

        metadata = InferenceMetadata(
            state_tokens=serialized.state_tokens,
            candidate_tokens=serialized.candidate_tokens,
            turns_dropped=serialized.turns_dropped,
            laya_truncated=False,
            latency_ms=self._total_latency_ms(started),
            device=device,
            dtype=dtype,
            error_reason=None,
            view=effective_view,
            question_id=self.question.question_id,
            serialization_version=self.config.history.serialization_version,
            state_token_budget=serialized.budget_tokens,
            history_turns=history_turns,
            history_turns_kept=serialized.history_turns_kept,
            token_counter=serialized.token_counter,
        )
        research_usable = self._research_usable_ok()
        try:
            output = self.parser.parse(
                raw_results[0].payload,
                raw_results[1].payload,
                inference_metadata=metadata,
                model_revision=self.backend.metadata.revision,
                temperature=self.temperature,
                backend=self.backend.kind,
                is_mock=self.backend.is_mock,
                mock_notice=MOCK_NOTICE if self.backend.is_mock else None,
                research_usable=research_usable,
            )
        except OutputValidationError as exc:
            category = (
                ErrorCategory.SERIALIZATION_ERROR
                if exc.category == "serialization_error"
                else ErrorCategory.INVALID_OUTPUT
            )
            return self._error_result(
                category=category,
                reason=exc.reason,
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=exc.message,
                decide=decide,
            )
        except Exception as exc:  # noqa: BLE001 - parser bug/malformed payload => ERROR
            return self._error_result(
                category=ErrorCategory.INVALID_OUTPUT,
                reason="parser_error",
                context=context,
                trajectory_id=trajectory_id,
                candidate_id=candidate_id,
                attempt_index=attempt_index,
                view=effective_view,
                target_visible_history=target_history,
                history_turns=history_turns,
                serialized=serialized,
                started=started,
                device=device,
                dtype=dtype,
                error_detail=f"{type(exc).__name__}: {exc}",
                decide=decide,
            )

        fallback_decision = self.fallback.resolve_output(
            output,
            threshold_policy=self.threshold_policy,
            decide=decide,
        )
        execution = self._execution_metadata(
            view=effective_view,
            history_turns=history_turns,
            target_visible_history=target_history,
            serialized=serialized,
            latency_ms=metadata.latency_ms,
            device=device,
            dtype=dtype,
            error_category=None,
            error_reason=None,
            action=fallback_decision.action,
            block_cause=fallback_decision.block_cause,
            fallback_used=fallback_decision.fallback_used,
            research_usable=output.research_usable,
            output=output,
        )
        return self._finalize(
            output=output,
            action=fallback_decision.action,
            block_cause=fallback_decision.block_cause,
            fallback_used=fallback_decision.fallback_used,
            execution_metadata=execution,
        )