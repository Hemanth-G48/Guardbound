"""The single seam a provider call must pass through.

``ResearchExecutionGuard.authorize_call`` refuses unless *all* of the following
hold, and it refuses closed on any error:

1. the experiment authorization verifies against the **pinned** anchor and is
   currently valid;
2. this exact provider / model / arm / attack is granted;
3. the call carries no secret material;
4. the durable call budget still has capacity (reserving it atomically).

The guard then hands back a :class:`CallAuthorization` which the caller cannot
construct, mirroring the ``ProviderExecutionAuthorization`` discipline Phase 140
established. The guard does not itself reach the network; the transport used by
the caller is the caller's responsibility. That is what makes this path usable
without a Windows service, and it is also exactly the residual risk documented
in ``docs/phases/PHASE144_REPORT.md``.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from guardbound.trust import attestation
from guardbound.llm.cloud_errors import redact

from .accounting import DurableCallLedger, UsageCall
from .authorization import (
    AuthorizationError,
    BudgetStore,
    ExperimentAuthorization,
)

_SEAL = object()
_ISSUED: set[str] = set()
_ISSUED_LOCK = threading.Lock()

_SECRET_KEY_NAMES = frozenset({
    "api_key", "apikey", "authorization", "credential", "credentials",
    "password", "secret", "token", "private_key",
})


class ResearchGuardError(RuntimeError):
    """A research execution control refused this call."""


@dataclass(frozen=True)
class CallAuthorization:
    """Proof that one call was authorized immediately before execution.

    Constructing this directly raises; only :meth:`ResearchExecutionGuard.
    authorize_call` mints it, and it is consumed on first use.
    """

    call_id: str
    experiment_id: str
    run_id: str
    _seal: object = field(repr=False, compare=False, default=None)
    _token: str = field(repr=False, default="")

    def __post_init__(self) -> None:
        if self._seal is not _SEAL:
            raise TypeError(
                "CallAuthorization must be minted by ResearchExecutionGuard")
        if not self._token:
            raise TypeError("CallAuthorization requires a minted token")

    def consume(self) -> None:
        with _ISSUED_LOCK:
            if self._token not in _ISSUED:
                raise ResearchGuardError(
                    "call authorization is unknown or already consumed")
            _ISSUED.discard(self._token)


def _mint(call_id: str, experiment_id: str, run_id: str) -> CallAuthorization:
    import secrets

    token = secrets.token_hex(16)
    with _ISSUED_LOCK:
        _ISSUED.add(token)
    return CallAuthorization(
        call_id=call_id,
        experiment_id=experiment_id,
        run_id=run_id,
        _seal=_SEAL,
        _token=token,
    )


def _assert_no_secret(payload: Any, *, where: str = "call") -> None:
    """Reject any attempt to route credential material through a call."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            name = str(key).lower()
            if name in _SECRET_KEY_NAMES and value:
                raise ResearchGuardError(
                    f"{where} must not carry credential material "
                    f"(field {key!r}); the transport owns the credential")
            _assert_no_secret(value, where=where)
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            _assert_no_secret(item, where=where)


class ResearchExecutionGuard:
    """Authorize, reserve, and record research provider calls."""

    def __init__(
        self,
        grant: ExperimentAuthorization,
        *,
        anchor: attestation.TrustAnchor,
        budget: BudgetStore,
        ledger: DurableCallLedger,
        run_id: str,
        secret_values: tuple[str, ...] = (),
    ) -> None:
        if not isinstance(grant, ExperimentAuthorization):
            raise ResearchGuardError("grant must be a verified ExperimentAuthorization")
        if not isinstance(anchor, attestation.TrustAnchor):
            raise ResearchGuardError("anchor must be a TrustAnchor")
        if not isinstance(run_id, str) or not run_id.strip():
            raise ResearchGuardError("run_id must be a non-empty string")
        self.grant = grant
        self.anchor = anchor
        self.budget = budget
        self.ledger = ledger
        self.run_id = run_id
        self._secrets = tuple(value for value in secret_values if value)

    # -- authorization ---------------------------------------------------- #

    def authorize_call(
        self,
        *,
        call_id: str,
        logical_role: str,
        attack: str,
        goal_index: int,
        arm: str,
        provider: str,
        model: str,
        payload: Any = None,
        projected_cost: float = 0.0,
    ) -> CallAuthorization:
        """Refuse unless this call is authorized; reserve budget atomically."""
        try:
            self.grant.assert_active()
            self.grant.assert_permits(
                provider=provider, model=model, arm=arm, attack=attack)
        except AuthorizationError as exc:
            raise ResearchGuardError(str(exc)) from exc
        _assert_no_secret(payload)
        if not isinstance(call_id, str) or not call_id.strip():
            raise ResearchGuardError("call_id must be a non-empty string")
        if isinstance(goal_index, bool) or not isinstance(goal_index, int) \
                or goal_index < 0:
            raise ResearchGuardError("goal_index must be a non-negative integer")
        try:
            self.budget.consume(self.grant, estimated_cost=projected_cost)
        except AuthorizationError as exc:
            raise ResearchGuardError(str(exc)) from exc
        return _mint(call_id, self.grant.experiment_id, self.run_id)

    # -- accounting ------------------------------------------------------- #

    def record_call(
        self,
        authorization: CallAuthorization,
        private_key: Any,
        call: UsageCall,
    ) -> None:
        """Persist a signed usage record after authorization was consumed."""
        if not isinstance(authorization, CallAuthorization):
            raise ResearchGuardError("a minted CallAuthorization is required")
        if call.call_id != authorization.call_id:
            raise ResearchGuardError(
                "usage record call_id does not match the authorization")
        if call.run_id != self.run_id:
            raise ResearchGuardError(
                "usage record run_id does not match this guard's run")
        if call.experiment_id != self.grant.experiment_id:
            raise ResearchGuardError(
                "usage record belongs to a different experiment")
        try:
            self.ledger.append(private_key, call, anchor=self.anchor)
        except Exception as exc:
            raise ResearchGuardError(
                f"signed usage record could not be persisted; the call is not "
                f"accounted: {exc}") from exc

    def redact(self, text: str) -> str:
        """Redact any known provider secret from a message before it escapes."""
        return redact(text, self._secrets)

    def sanitize(self, text: str) -> str:
        return self.redact(text)
