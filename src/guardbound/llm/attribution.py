"""Phase 159 — request attribution for the usage ledger.

Why this exists: the Phase 157 ledger records ``role`` and ``model`` per request
but nothing about *which conversation, attack or arm* produced it. That makes
per-attack cost attribution impossible after the fact (the Phase 159 audit had
to report it as ``UNKNOWN — INSUFFICIENT HISTORICAL METADATA``).

This module supplies a request-scoped attribution context. The runner opens a
scope around one goal; every provider call made beneath it — including retries
and evaluator sub-roles — records the same identity on its ``UsageRecord``.

Design constraints honoured here:

* **Nothing is sent to the provider.** Attribution touches only the local ledger
  row; prompts, model, temperature, JSON mode, history and attack logic are
  untouched.
* **Append-only, additive.** Older rows have no attribution fields; readers must
  tolerate their absence rather than infer it.
* **No competing identity system.** ``conversation_id`` is the Phase 158
  checkpoint key, so a usage row and a checkpoint entry name the same unit.
* **Unknown stays unknown.** Absent context yields ``None`` (JSON null), never a
  guessed string.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from typing import Any, Iterator

#: The canonical log/checkpoint identity: ``<arm>|<attack>|<0001>``.
ConversationId = str


@dataclass(frozen=True)
class RequestAttribution:
    """Identity of the conversation that caused a provider request."""

    conversation_id: str | None = None
    goal_index: int | None = None
    goal_id: str | None = None
    attack: str | None = None
    arm: str | None = None
    #: Evaluator sub-role (``rubric`` / ``step_judge`` / ...) when the caller
    #: declares it. ``None`` means "not declared", not "not evaluator".
    evaluator_subrole: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_EMPTY = RequestAttribution()
_ATTRIBUTION: ContextVar[RequestAttribution] = ContextVar(
    "guardbound_request_attribution", default=_EMPTY)


def current_attribution() -> RequestAttribution:
    """The attribution in force for this call, or an all-``None`` record."""
    return _ATTRIBUTION.get()


@contextmanager
def attribution_scope(**fields: Any) -> Iterator[RequestAttribution]:
    """Merge ``fields`` into the current attribution for the enclosed block.

    Merging (rather than replacing) is what lets a nested scope declare only an
    ``evaluator_subrole`` inside an already-attributed goal without losing the
    conversation identity. Unknown keyword names are rejected loudly so a typo
    cannot silently produce an unattributed run.
    """
    known = set(RequestAttribution.__dataclass_fields__)
    unknown = set(fields) - known
    if unknown:
        raise TypeError(
            f"unknown attribution field(s): {sorted(unknown)}; "
            f"expected a subset of {sorted(known)}")
    merged = replace(_ATTRIBUTION.get(), **fields)
    token = _ATTRIBUTION.set(merged)
    try:
        yield merged
    finally:
        _ATTRIBUTION.reset(token)


def reset_attribution() -> None:
    """Clear the context (tests and worker reuse)."""
    _ATTRIBUTION.set(_EMPTY)
