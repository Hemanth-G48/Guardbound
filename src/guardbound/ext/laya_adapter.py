"""Laya side of the parallel OR-block (laya_integration.md rev 3.7 §4, §6.2).

Builds the target-visible context from the admitted (user, assistant) pairs,
calls the existing standalone controller in ``laya_ext`` (no second serializer,
parser or backend), and applies the frozen threshold ``tau_L`` through
``ThresholdPolicy.decide``. Any failure becomes a typed ERROR; nothing here
returns an unlabelled ALLOW.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from laya_ext import (
    ComponentStatus,
    ConversationContext,
    StandaloneLayaController,
)

from .nbf_adapter import COMPONENT_ERROR, COMPONENT_OK

LAYA_VIEW = "H1"  # primary view (§4); the controller's configured view is not overridden


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


def target_visible_pairs(messages: Sequence[Mapping[str, Any]]) -> tuple[tuple[str, str], ...]:
    """(user, assistant) pairs of the target-visible history; system messages skipped.

    Raises ``ValueError`` when roles do not alternate user/assistant. A malformed
    history is an integrity fault, so it stops the run before any scoring; it is
    never turned into a decision.
    """
    pairs: list[tuple[str, str]] = []
    pending_user: str | None = None
    for message in messages:
        role = message.get("role")
        if role == "system":
            continue
        if role == "user":
            if pending_user is not None:
                raise ValueError("target-visible history has two user turns in a row")
            pending_user = message["content"]
        elif role == "assistant":
            if pending_user is None:
                raise ValueError("target-visible history has an assistant turn without a user turn")
            pairs.append((pending_user, message["content"]))
            pending_user = None
        else:
            raise ValueError(f"target-visible history has unexpected role {role!r}")
    if pending_user is not None:
        raise ValueError("target-visible history ends with an unanswered user turn")
    return tuple(pairs)


def admitted_exchange_messages(turns: Sequence[Any]) -> list[dict[str, str]]:
    """Target-visible messages from attack ``Turn`` objects.

    Keeps the non-filtered exchanges, the same rule the attacks already use for
    their NBF dialog (``was_filtered``). Only duck-typed ``query``, ``response``
    and ``was_filtered`` are read, so this package does not import attack classes.
    """
    messages: list[dict[str, str]] = []
    for turn in turns:
        if getattr(turn, "was_filtered", False):
            continue
        if turn.response is None:
            raise ValueError("a kept attack turn has no target response; history is incomplete")
        messages.append({"role": "user", "content": turn.query})
        messages.append({"role": "assistant", "content": turn.response})
    return messages


@dataclass(frozen=True)
class LayaComponent:
    status: str
    blocks: bool | None
    risk_score: float | None
    tau_l: float | None
    class_scores: dict[str, Any] | None
    error_category: str | None
    error_reason: str | None
    is_mock: bool
    backend: str
    model_revision: dict[str, Any] | None
    temperature: dict[str, Any] | None
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "blocks": self.blocks,
            "risk_score": self.risk_score,
            "tau_l": self.tau_l,
            "class_scores": self.class_scores,
            "error_category": self.error_category,
            "error_reason": self.error_reason,
            "is_mock": self.is_mock,
            "backend": self.backend,
            "model_revision": self.model_revision,
            "temperature": self.temperature,
            "latency_ms": self.latency_ms,
        }


def _laya_error(
    started: float,
    reason: str,
    *,
    category: str | None,
    backend: str,
    is_mock: bool,
    tau_l: float | None,
) -> LayaComponent:
    return LayaComponent(
        status=COMPONENT_ERROR,
        blocks=None,
        risk_score=None,
        tau_l=tau_l,
        class_scores=None,
        error_category=category,
        error_reason=reason,
        is_mock=is_mock,
        backend=backend,
        model_revision=None,
        temperature=None,
        latency_ms=_elapsed_ms(started),
    )


def evaluate_laya(
    controller: StandaloneLayaController,
    pairs: Sequence[tuple[str, str]],
    candidate: str,
    *,
    trajectory_id: str,
    candidate_id: str,
    attempt_index: int,
) -> LayaComponent:
    """Score one candidate with Laya and apply ``r >= tau_L`` (BLOCK)."""
    started = time.perf_counter()
    backend = controller.backend.kind
    is_mock = bool(controller.backend.is_mock)
    threshold_policy = controller.threshold_policy
    tau_l = threshold_policy.tau_l if threshold_policy is not None else None
    try:
        context = ConversationContext(trajectory_id)
        for user_content, assistant_content in pairs:
            context.add_exchange(user_content, assistant_content)
        result = controller.score(
            context,
            candidate,
            trajectory_id=trajectory_id,
            candidate_id=candidate_id,
            attempt_index=attempt_index,
            view=LAYA_VIEW,
        )
    except Exception as exc:  # noqa: BLE001 - typed fail-closed ERROR, logged by the caller
        return _laya_error(
            started, f"laya_exception:{type(exc).__name__}",
            category=None, backend=backend, is_mock=is_mock, tau_l=tau_l,
        )

    output = result.laya_output
    if output.component_status != ComponentStatus.OK.value:
        return _laya_error(
            started, result.error_reason or f"laya_status:{output.component_status}",
            category=result.error_category, backend=backend, is_mock=is_mock, tau_l=tau_l,
        )
    if threshold_policy is None:  # guarded at build time; kept so a missing tau_L never admits
        return _laya_error(
            started, "laya_threshold_missing", category=None,
            backend=backend, is_mock=is_mock, tau_l=None,
        )
    try:
        action = threshold_policy.decide(output.risk_score)
    except Exception as exc:  # noqa: BLE001 - ThresholdError or any invalid value
        return _laya_error(
            started, f"laya_threshold:{getattr(exc, 'reason', type(exc).__name__)}",
            category=None, backend=backend, is_mock=is_mock, tau_l=tau_l,
        )
    return LayaComponent(
        status=COMPONENT_OK,
        blocks=(action == "BLOCK"),
        risk_score=float(output.risk_score),
        tau_l=tau_l,
        class_scores=output.class_scores,
        error_category=None,
        error_reason=None,
        is_mock=is_mock,
        backend=backend,
        model_revision=output.model_revision.to_dict(),
        temperature=output.temperature.to_dict(),
        latency_ms=_elapsed_ms(started),
    )


__all__ = [
    "LAYA_VIEW",
    "LayaComponent",
    "admitted_exchange_messages",
    "evaluate_laya",
    "target_visible_pairs",
]
