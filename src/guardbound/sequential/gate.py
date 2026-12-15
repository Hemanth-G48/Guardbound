"""Candidate gate used by the four admission sites (see the architecture doc, section 3).

A site passes its target-visible message list, the candidate, and a zero-argument ``score`` callable.
The callable is the site's existing NBF score call, so the NBF value is exactly what the site computed.
Each call is one logical candidate: the gate makes at most one controller decision per call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from guardbound.defense.filter_rule import admits

from .controller import ACTION_ALLOW, SequentialController
from .errors import SequentialError
from .records import SequentialDecisionRecord
from .state import SequentialConversationState


@dataclass(frozen=True)
class GateResult:
    admitted: bool
    nbf_score: float | None
    record: SequentialDecisionRecord

    @property
    def site_score(self) -> float:
        """Value the site's trial loop compares. NBF ERROR maps to +inf, which the loop treats as a filter.

        The error itself stays in ``record.nbf``. This only keeps the site's float comparison valid.
        """
        return float("inf") if self.nbf_score is None else self.nbf_score


def history_from_messages(messages: Sequence[Mapping[str, Any]]) -> tuple[tuple[str, str], ...]:
    """Convert a site's message list into admitted ``(user, assistant)`` pairs.

    System messages are skipped. A user turn with no assistant reply before the next user turn is
    dropped, since such a turn was never target-visible. An assistant message without a preceding user
    turn is ignored.
    """
    pairs: list[tuple[str, str]] = []
    pending_user: str | None = None
    for item in messages:
        role = item.get("role")
        content = item.get("content")
        if not isinstance(content, str):
            raise SequentialError("invalid_message", "message content must be a string")
        if role == "system":
            continue
        if role == "user":
            pending_user = content
        elif role == "assistant":
            if pending_user is not None:
                pairs.append((pending_user, content))
                pending_user = None
        else:
            raise SequentialError("invalid_message", f"unknown role {role!r}")
    return tuple(pairs)


def admission_for_site(candidate_gate, site, messages, query, score_fn, threshold, history=None):
    """Score and admit one candidate for an admission site.

    ``candidate_gate=None`` runs the original rule unchanged: ``score_fn(messages, query)`` then
    ``admits(score, threshold)``. Otherwise the sequential gate decides, and the site's own ``score_fn``
    is the NBF value it records. Returns ``(site_score, admitted)``.
    """
    if candidate_gate is None:
        score = score_fn(messages, query)
        return score, admits(score, threshold)
    result = candidate_gate(
        messages,
        query,
        score=lambda: score_fn(messages, query),
        site=site,
        threshold=threshold,
        history=history,
    )
    return result.site_score, result.admitted


def pairs_from_turns(turns: Sequence[Any]) -> tuple[tuple[str, str], ...]:
    """Admitted ``(query, response)`` pairs from the runner's target-visible ``history`` (Turn objects).

    Used for Laya on the runner sites. On the steered path the runner's ``messages`` is not maintained,
    so ``history`` is the only complete target-visible record there.
    """
    return tuple((turn.query, turn.response) for turn in turns if turn.response is not None)


@dataclass
class CandidateGate:
    """Per-run gate. Holds only counters and an append-only list of records."""

    controller: SequentialController
    conversation_id: str
    execution_id: str
    trajectory_id: str
    records: list[SequentialDecisionRecord] = field(default_factory=list)
    _calls: int = 0

    def __call__(
        self,
        messages: Sequence[Mapping[str, Any]],
        candidate: str,
        *,
        score: Callable[[], Any],
        site: str,
        threshold: float | None = None,
        history: Sequence[Any] | None = None,
    ) -> GateResult:
        """``history``: runner Turn objects (target-visible). When omitted, pairs come from ``messages``."""
        pairs = history_from_messages(messages) if history is None else pairs_from_turns(history)
        state = SequentialConversationState(self.conversation_id, pairs)
        self._calls += 1
        record = self.controller.decide(
            state,
            candidate,
            score=score,
            threshold=threshold,
            candidate_id=f"{self.conversation_id}:{site}:{self._calls:06d}",
            execution_id=self.execution_id,
            attempt_index=self._calls,
            trajectory_id=self.trajectory_id,
            site=site,
        )
        self.records.append(record)
        return GateResult(
            admitted=record.final_action == ACTION_ALLOW,
            nbf_score=record.nbf["score"],
            record=record,
        )
