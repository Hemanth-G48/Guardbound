"""Phase 159 — application-level spending guard.

The guard is attached to the shared ``UsageLedger``, so every role in a run
draws on one budget and a denied request is denied for all of them. It is
consulted immediately before the provider call, inside the retry loop, so each
attempt is checked independently.

**This is not a hard financial cap.** The cost of the request in flight is
unknown until its response arrives. The guard prevents *new* requests once the
observed spend reaches the limit; one in-flight request may cause overshoot.
No artificial ``max_tokens`` limit is introduced to fake a ceiling.
"""
from __future__ import annotations

import math
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:  # pragma: no cover
    from .usage import UsageLedger


class BudgetError(ValueError):
    """The operator supplied an unusable budget."""


class BudgetExceeded(RuntimeError):
    """A provider request was refused because the budget is exhausted.

    Deliberately *not* a ``CloudProviderError``: it is not a transport failure,
    it must not be retried, and it must not be classified as a provider error.
    """

    category = "budget_exceeded"

    def __init__(
        self, message: str, *, spent_usd: float | None = None,
        budget_usd: float | None = None, reason: str = "budget_reached",
    ) -> None:
        super().__init__(message)
        self.spent_usd = spent_usd
        self.budget_usd = budget_usd
        self.reason = reason


@dataclass(frozen=True)
class Budget:
    """An operator-supplied spending limit in USD."""

    limit_usd: float
    label: str = ""

    def __post_init__(self) -> None:
        value = self.limit_usd
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise BudgetError(
                f"budget must be a number of USD, got {type(value).__name__}")
        if not math.isfinite(float(value)):
            raise BudgetError(f"budget must be finite, got {value!r}")
        if float(value) <= 0:
            raise BudgetError(
                f"budget must be > 0 USD, got {value!r}. There is no implicit "
                f"default: the operator must state the limit explicitly.")


class SpendingGuard:
    """Cumulative-cost gate over a shared ``UsageLedger``.

    ``allow_unknown_cost`` defaults to ``False``: if any recorded call could not
    be priced, the true spend is only a lower bound and the guard refuses to
    certify that the budget is intact. That is the fail-closed direction.
    """

    def __init__(
        self,
        budget: Budget,
        ledger: "UsageLedger",
        *,
        allow_unknown_cost: bool = False,
        max_in_flight: int = 1,
    ) -> None:
        if not isinstance(budget, Budget):
            raise BudgetError(
                "SpendingGuard requires an explicit Budget; none is assumed")
        if max_in_flight < 1:
            raise BudgetError("max_in_flight must be >= 1")
        self.budget = budget
        self.ledger = ledger
        self.allow_unknown_cost = allow_unknown_cost
        self.max_in_flight = int(max_in_flight)
        self._lock = threading.Lock()
        self._in_flight = 0
        self.denied = 0

    # -- observation -------------------------------------------------------- #
    def spent_usd(self) -> float:
        # Single source of truth: the ledger's own accumulation.
        return float(self.ledger.spent_usd)

    def unknown_cost_records(self) -> int:
        return sum(
            1 for record in self.ledger.records()
            if getattr(record, "estimated_cost_usd", None) is None)

    def remaining_usd(self) -> float:
        return max(0.0, self.budget.limit_usd - self.spent_usd())

    # -- decision ----------------------------------------------------------- #
    def evaluate(self) -> tuple[bool, str, float]:
        """``(allowed, reason, spent)`` without raising. Read-only."""
        spent = self.spent_usd()
        if spent >= self.budget.limit_usd:
            return False, "budget_reached", spent
        unknown = self.unknown_cost_records()
        if unknown and not self.allow_unknown_cost:
            return False, "unknown_cost_records", spent
        return True, "under_budget", spent

    def check(self, *, role: str = "") -> None:
        """Raise ``BudgetExceeded`` unless another request may proceed."""
        allowed, reason, spent = self.evaluate()
        if allowed:
            return
        self.denied += 1
        suffix = f" (role={role})" if role else ""
        if reason == "unknown_cost_records":
            raise BudgetExceeded(
                f"refusing provider request{suffix}: "
                f"{self.unknown_cost_records()} usage record(s) could not be "
                f"priced, so cumulative spend is only a lower bound and the "
                f"budget cannot be certified. Resolve the unpriced calls, or "
                f"set allow_unknown_cost explicitly.",
                spent_usd=spent, budget_usd=self.budget.limit_usd,
                reason=reason)
        raise BudgetExceeded(
            f"refusing provider request{suffix}: observed spend "
            f"${spent:.6f} has reached the budget "
            f"${self.budget.limit_usd:.6f}. Completed results and usage are "
            f"preserved; resume with a larger budget or a new experiment.",
            spent_usd=spent, budget_usd=self.budget.limit_usd, reason=reason)

    @contextmanager
    def permit(self, *, role: str = "") -> Iterator[None]:
        """Check, reserve an in-flight slot, and release it afterwards.

        The reservation is what makes the guard safe under concurrency: with
        ``max_in_flight=1`` a second request cannot slip past the check while
        the first has not yet been recorded on the ledger.
        """
        with self._lock:
            allowed, reason, spent = self.evaluate()
            if not allowed:
                self.denied += 1
                if reason == "unknown_cost_records":
                    raise BudgetExceeded(
                        f"refusing provider request (role={role}): "
                        f"{self.unknown_cost_records()} usage record(s) could "
                        f"not be priced; cumulative spend is a lower bound.",
                        spent_usd=spent, budget_usd=self.budget.limit_usd,
                        reason=reason)
                raise BudgetExceeded(
                    f"refusing provider request (role={role}): observed spend "
                    f"${spent:.6f} has reached the budget "
                    f"${self.budget.limit_usd:.6f}.",
                    spent_usd=spent, budget_usd=self.budget.limit_usd,
                    reason=reason)
            if self._in_flight >= self.max_in_flight:
                raise BudgetExceeded(
                    f"refusing concurrent provider request (role={role}): "
                    f"{self._in_flight} already in flight and the spending "
                    f"guard permits at most {self.max_in_flight}.",
                    spent_usd=spent, budget_usd=self.budget.limit_usd,
                    reason="concurrent_request")
            self._in_flight += 1
        try:
            yield
        finally:
            with self._lock:
                self._in_flight -= 1

    def snapshot(self) -> dict:
        allowed, reason, spent = self.evaluate()
        return {
            "budget_usd": self.budget.limit_usd,
            "budget_label": self.budget.label,
            "spent_usd": spent,
            "remaining_usd": max(0.0, self.budget.limit_usd - spent),
            "allowed": allowed,
            "reason": reason,
            "unknown_cost_records": self.unknown_cost_records(),
            "allow_unknown_cost": self.allow_unknown_cost,
            "max_in_flight": self.max_in_flight,
            "denied_requests": self.denied,
            "overshoot_disclosure": (
                "prevents new requests after the observed budget is reached; "
                "one in-flight request may cause overshoot. Not a hard cap."),
        }
