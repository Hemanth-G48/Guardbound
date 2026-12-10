# Copyright (c) Guardbound contributors.
"""Paid-client construction authorization (Phases 45-47).

Threat model (explicit)
-----------------------
The repository uses a **trusted in-process code** model:

* repository-owned application code is trusted not to deliberately import and
  misuse internal authorization capabilities;
* public builders and supported scripts must enforce the report/review gate;
* accidental direct construction fails closed;
* offline mock execution must not create a live provider client;
* internal capabilities are implementation details, not security primitives;
* arbitrary hostile Python code in the same process is **outside** the
  protection guarantee.

A Python ``ContextVar``, an underscore-prefixed function, a private module, or
an inspect-stack check cannot prevent arbitrary code in the same process from
deliberately bypassing application policy. If protection against untrusted
in-process code is required, credential access and paid transport must move
behind a separate process/OS-level broker. This module does not claim to be
such a boundary.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Iterator, Mapping

R1_MODEL_IDS = frozenset({"gpt-4o-2024-08-06"})
R1_ROLES = frozenset({"attacker", "target", "evaluator"})

#: Execution-identity modes. ``qualification`` is the historical requirement;
#: ``research`` is the Phase 156 Option C direct local execution path, selected
#: only by an explicit operator flag on the R1 pilot.
AUTHORIZATION_MODE_QUALIFICATION = "qualification"
AUTHORIZATION_MODE_RESEARCH = "research"
AUTHORIZATION_MODES = frozenset({
    AUTHORIZATION_MODE_QUALIFICATION, AUTHORIZATION_MODE_RESEARCH,
})

_SYNC_OWNER = object()
_CAPABILITY_SEAL = object()
_R1_AUTH_SEAL = object()
_GATE_SEAL = object()
_QUALIFICATION_CONSTRUCTION_ACTIVE: ContextVar[
    QualificationConstructionAuthorization | None
] = ContextVar("guardbound_qualification_construction", default=None)


def role_config_sha256(role_cfg: Mapping[str, Any]) -> str:
    """Canonical role-configuration identity used by the gate and leaf.

    Transport objects are not part of the role identity; excluding ``client``
    keeps gate and worker copies hashing the same serializable configuration.
    """
    payload = json.dumps(
        {key: value for key, value in dict(role_cfg).items() if key != "client"},
        sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PaidAuthorizationRequired(RuntimeError):
    """An R1 paid client was constructed without an active authorization scope."""


class _Scope:
    """One authorization scope, owned by one execution context."""

    __slots__ = ("owner", "released")

    def __init__(self, owner: object) -> None:
        self.owner = owner
        self.released = False


# model id -> active scope. ContextVar copies (child tasks / copied contexts)
# keep the same scope object, so the ``released`` flag is shared and the grant
# cannot outlive the builder that opened it.
_ACTIVE: ContextVar[dict[str, _Scope] | None] = ContextVar(
    "guardbound_paid_authorization", default=None)


@dataclass(frozen=True, slots=True)
class QualificationCapability:
    """Explicit harness capability for the qualification-only builder.

    Created only by ``_issue_qualification_capability`` in this module. The
    seal makes accidental construction fail; it is not a cryptographic token
    and does not protect against arbitrary hostile in-process code.
    """

    offline_mock: bool
    confirmed: bool
    _seal: object = field(repr=False, compare=False)
    signature: str = ""
    public_key: str = ""
    nonce: str = ""
    _used: bool = False

    def __post_init__(self) -> None:
        if self._seal is not _CAPABILITY_SEAL:
            raise TypeError(
                "QualificationCapability must be issued by "
                "_issue_qualification_capability"
            )
        if not isinstance(self.offline_mock, bool):
            raise TypeError("offline_mock must be a boolean")
        if not isinstance(self.confirmed, bool):
            raise TypeError("confirmed must be a boolean")
        if not self.offline_mock and not self.confirmed:
            raise ValueError(
                "a live qualification capability requires explicit confirmation"
            )

    def __copy__(self):
        raise TypeError("qualification capabilities are not copyable")

    def __deepcopy__(self, memo):
        raise TypeError("qualification capabilities are not deep-copyable")

    def __reduce__(self):
        raise TypeError("qualification capabilities are not serializable")


@dataclass(frozen=True, slots=True)
class R1ExecutionIdentity:
    """Gate-validated, NON-AUTHORITATIVE execution metadata for one R1 role.

    Phase 120 replaced the signed ``R1ExperimentAuthorization`` with this type.
    It deliberately confers no authority:

    * it carries no signature, no public key, no nonce and no gate seal;
    * it is not consumed, so it cannot be "replayed" — replay protection lives
      with the trusted service, which is the only authority over execution;
    * it cannot reach a provider, because the application refuses to construct a
      frozen-R1 SDK client at all (Phase 119).

    Its only job is to bind the identities the gate validated to a construction
    request so the service and the factories can compare them.
    """

    model: str
    role: str
    config_sha256: str
    role_config_sha256: str
    qualification_report_sha256: str
    review_decision_sha256: str | None
    run_id: str
    report_path: str
    review_path: str | None
    cfg_snapshot: Mapping[str, Any] = field(repr=False, compare=False)
    #: ``"qualification"`` (default, Phase 45/120 behaviour) or ``"research"``
    #: (Phase 156 Option C: direct local execution for the frozen R1 protocol).
    #: Research mode is set only by the R1 pilot when the owner passes
    #: ``--research-execution``; every other construction keeps the default and
    #: therefore the original qualification requirement.
    authorization_mode: str = AUTHORIZATION_MODE_QUALIFICATION

    def __post_init__(self) -> None:
        if not is_r1_model(self.model):
            raise ValueError("R1ExecutionIdentity model must be R1")
        if self.role not in R1_ROLES:
            raise ValueError(
                f"R1ExecutionIdentity role must be one of {sorted(R1_ROLES)}")
        if self.authorization_mode not in AUTHORIZATION_MODES:
            raise ValueError(
                f"authorization_mode must be one of {sorted(AUTHORIZATION_MODES)}")
        required = [
            "config_sha256", "role_config_sha256", "run_id", "report_path",
        ]
        if self.authorization_mode == AUTHORIZATION_MODE_QUALIFICATION:
            # A qualification identity must name the report it came from.
            required.append("qualification_report_sha256")
        for name in required:
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if (self.review_decision_sha256 is not None
                and (not isinstance(self.review_decision_sha256, str)
                     or not self.review_decision_sha256.strip())):
            raise ValueError(
                "review_decision_sha256 must be a non-empty string or None")
        if not isinstance(self.cfg_snapshot, Mapping) or not self.cfg_snapshot:
            raise ValueError("cfg_snapshot must be a non-empty mapping")

@dataclass(frozen=True, slots=True)
class QualificationConstructionAuthorization:
    """Sealed authorization for one qualification-probe client.

    This is intentionally not an experiment authorization. It is accepted only
    by the qualification-harness construction path and the low-level client
    constructor it reaches.
    """

    model: str
    _seal: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _R1_AUTH_SEAL:
            raise TypeError(
                "QualificationConstructionAuthorization must be issued by "
                "the qualification harness")
        if not is_r1_model(self.model):
            raise ValueError(
                "QualificationConstructionAuthorization model must be R1")


@dataclass(frozen=True, slots=True)
class NonR1PaidCapability:
    """Explicit capability for audited non-R1 paid evaluations.

    This is deliberately separate from ``_authorized``/R1 qualification state.
    It cannot be inherited from a qualification capability or from an R1
    execution scope. Construction still requires operator confirmation.
    """

    provider: str
    model: str
    purpose: str
    scope: str
    operator: str | None
    _seal: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _CAPABILITY_SEAL:
            raise TypeError(
                "NonR1PaidCapability must be issued by "
                "_issue_non_r1_paid_capability"
            )
        for name in ("provider", "model", "purpose", "scope"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.operator is not None and not isinstance(self.operator, str):
            raise TypeError("operator must be a string or None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "purpose": self.purpose,
            "scope": self.scope,
            "operator": self.operator,
        }


def _issue_non_r1_paid_capability(
    *,
    provider: str,
    model: str,
    purpose: str,
    scope: str = "separate_paid_evaluation",
    operator: str | None = None,
    confirmed: bool,
) -> NonR1PaidCapability:
    if confirmed is not True:
        raise PaidAuthorizationRequired(
            "non-R1 paid evaluation requires explicit operator confirmation")
    return NonR1PaidCapability(
        provider=provider,
        model=model,
        purpose=purpose,
        scope=scope,
        operator=operator,
        _seal=_CAPABILITY_SEAL,
    )


def require_non_r1_paid_authorization(
    capability: NonR1PaidCapability | None,
    *,
    provider: str,
    model: str,
    purpose: str,
) -> NonR1PaidCapability:
    """Validate a separate paid-evaluation capability before credentials."""
    if not isinstance(purpose, str) or not purpose.strip():
        raise PaidAuthorizationRequired(
            "non-R1 paid construction requires an explicit, non-empty "
            "operation purpose; the purpose is never derived from the "
            "capability")
    if not isinstance(capability, NonR1PaidCapability):
        raise PaidAuthorizationRequired(
            f"non-R1 paid {provider}:{model} requires an explicit "
            f"NonR1PaidCapability issued after operator confirmation")
    expected = (provider, model, purpose)
    actual = (
        capability.provider, capability.model, capability.purpose)
    if actual != expected:
        raise PaidAuthorizationRequired(
            f"non-R1 paid authorization is for {actual!r}, not {expected!r}")
    if capability.scope != "separate_paid_evaluation":
        raise PaidAuthorizationRequired(
            f"non-R1 paid authorization has an invalid scope: "
            f"{capability.scope!r}")
    if is_r1_model(capability.model):
        raise PaidAuthorizationRequired(
            "R1 models must use the R1 qualification gate, not the non-R1 "
            "paid-evaluation capability")
    return capability


def _capability_signing_payload(capability: QualificationCapability) -> bytes:
    return json.dumps({
        "nonce": capability.nonce,
        "offline_mock": capability.offline_mock,
        "confirmed": capability.confirmed,
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _verify_qualification_capability(
    capability: QualificationCapability,
) -> bool:
    """Retired legacy verifier: always fails closed.

    Phase 139 removed self-certification. ``QualificationCapability`` has no
    schema version, issuer identity, subject, operation, scope, or expiry, and
    its former verifier trusted a public key carried inside the capability
    itself. It cannot be made trustworthy in place. Use
    :mod:`guardbound.trust.attestation` with a pinned ``TrustAnchor``; until an
    operator provisions one, no capability is accepted.
    """
    return False


def _issue_qualification_capability(
    *, offline_mock: bool, confirmed: bool
) -> QualificationCapability:
    """Create an unsigned capability object; the harness signs it."""
    return QualificationCapability(
        offline_mock=offline_mock,
        confirmed=confirmed,
        _seal=_CAPABILITY_SEAL,
    )


def _issue_qualification_construction_authorization(
    *, model: str,
) -> QualificationConstructionAuthorization:
    """Create a harness construction token; registration is harness-only."""
    return QualificationConstructionAuthorization(
        model=model,
        _seal=_R1_AUTH_SEAL,
    )


def _register_qualification_construction_authorization(
    authorization: QualificationConstructionAuthorization,
) -> None:
    """Compatibility no-op; qualification tokens do not authorize factories."""
    if not isinstance(authorization, QualificationConstructionAuthorization):
        raise TypeError("expected QualificationConstructionAuthorization")


@contextmanager
def _qualification_construction_scope(
    authorization: QualificationConstructionAuthorization,
) -> Iterator[None]:
    """Harness-only construction context. Not an experiment authorization."""
    if not isinstance(authorization, QualificationConstructionAuthorization):
        raise PaidAuthorizationRequired(
            "qualification construction scope requires a qualification "
            "construction authorization")
    token = _QUALIFICATION_CONSTRUCTION_ACTIVE.set(authorization)
    try:
        yield
    finally:
        _QUALIFICATION_CONSTRUCTION_ACTIVE.reset(token)


def _revalidate_authorization_evidence(
    authorization: R1ExecutionIdentity,
) -> None:
    """Re-run the actual qualification/review evidence at the leaf.

    This deliberately does not trust the authorization's hashes. It re-reads
    the gate's report and review paths, reuses the same qualification/review
    validators, and compares every derived identity to the object.
    """
    from _cloud_common import (  # lazy: avoid package/scripts import cycle
        _r1_authorization_config,
        require_qualification,
        require_review_decision,
        sha256_of,
    )

    experiment_cfg = _r1_authorization_config(
        dict(authorization.cfg_snapshot),
        role=authorization.role,
        model_id=authorization.model,
    )
    block = require_qualification(
        experiment_cfg, authorization.report_path)
    decision = require_review_decision(
        block, authorization.review_path)
    experiment_config = block.get("experiment_config") or {}
    actual_config = (
        experiment_config.get("sha256")
        or experiment_cfg.get("_source_sha256")
        or "exact-r1-model"
    )
    actual_review = (
        sha256_of(authorization.review_path)
        if decision is not None and authorization.review_path else None
    )
    expected = {
        "config_sha256": str(actual_config),
        "qualification_report_sha256": str(block["sha256"]),
        "review_decision_sha256": actual_review,
        "run_id": str(block.get("run_id")),
        "role_config_sha256": role_config_sha256(
            (experiment_cfg.get("models") or {}).get(authorization.role) or {}),
    }
    actual = {
        "config_sha256": authorization.config_sha256,
        "qualification_report_sha256": authorization.qualification_report_sha256,
        "review_decision_sha256": authorization.review_decision_sha256,
        "run_id": authorization.run_id,
        "role_config_sha256": authorization.role_config_sha256,
    }
    if actual != expected:
        raise PaidAuthorizationRequired(
            "R1 experiment authorization evidence no longer matches the "
            f"validated qualification/review evidence: {actual!r} != {expected!r}")


def require_r1_execution_identity(
    identity: R1ExecutionIdentity | None,
    *,
    model: str,
    role: str | None,
    config_sha256: str | None,
    role_config_sha256_expected: str | None,
    report_sha256: str | None,
    review_sha256: str | None,
    run_id: str | None,
) -> R1ExecutionIdentity:
    """Bind a gate-validated identity bundle to a construction request.

    Phase 120: this is an *identity* check, not an authority check. It verifies
    that the caller supplied a fully populated identity and that it agrees with
    the requested model, role, configuration, report, review and run. It grants
    nothing: possessing a matching identity does not permit provider execution,
    which is owned exclusively by the trusted service.
    """
    if not isinstance(identity, R1ExecutionIdentity):
        raise PaidAuthorizationRequired(
            f"R1 model {model!r} requires the gate's validated execution "
            "identity; a bare scope or qualification token is not sufficient")
    if role not in R1_ROLES:
        raise PaidAuthorizationRequired(
            f"R1 construction requires an explicit role in {sorted(R1_ROLES)}")
    if not isinstance(config_sha256, str) or not config_sha256.strip():
        raise PaidAuthorizationRequired(
            "R1 construction requires an explicit expected configuration SHA-256")
    if (not isinstance(role_config_sha256_expected, str)
            or not role_config_sha256_expected.strip()):
        raise PaidAuthorizationRequired(
            "R1 construction requires an explicit role-configuration SHA-256")
    if not isinstance(report_sha256, str) or not report_sha256.strip():
        if identity.authorization_mode != AUTHORIZATION_MODE_RESEARCH:
            raise PaidAuthorizationRequired(
                "R1 construction requires an explicit qualification report "
                "SHA-256")
    if not isinstance(run_id, str) or not run_id.strip():
        raise PaidAuthorizationRequired(
            "R1 construction requires an explicit qualification run id")
    if review_sha256 is not None and (
            not isinstance(review_sha256, str) or not review_sha256.strip()):
        raise PaidAuthorizationRequired(
            "R1 review identity must be a non-empty SHA-256 or None")
    if not is_r1_model(model) or identity.model != model:
        raise PaidAuthorizationRequired(
            f"R1 execution identity is bound to {identity.model!r}, "
            f"not {model!r}")
    if identity.role != role:
        raise PaidAuthorizationRequired(
            f"R1 execution identity is bound to role "
            f"{identity.role!r}, not {role!r}")
    if identity.config_sha256 != config_sha256:
        raise PaidAuthorizationRequired(
            "R1 execution identity is bound to a different "
            "experiment configuration")
    if identity.role_config_sha256 != role_config_sha256_expected:
        raise PaidAuthorizationRequired(
            "R1 execution identity is bound to a different role "
            "configuration")
    if identity.run_id != run_id:
        raise PaidAuthorizationRequired(
            "R1 execution identity is bound to a different run id")

    if identity.authorization_mode == AUTHORIZATION_MODE_RESEARCH:
        # Phase 156 Option C: direct local research execution. There is no
        # qualification report or review decision to compare or re-read, so
        # those checks are skipped — but every model/role/config/run binding
        # above still applies.
        return identity

    if identity.qualification_report_sha256 != report_sha256:
        raise PaidAuthorizationRequired(
            "R1 execution identity is bound to a different "
            "qualification report")
    if identity.review_decision_sha256 != review_sha256:
        raise PaidAuthorizationRequired(
            "R1 execution identity is bound to a different "
            "review decision")
    _revalidate_authorization_evidence(identity)
    return identity


def qualification_construction_active() -> bool:
    """True only inside the dedicated qualification-harness scope."""
    return _QUALIFICATION_CONSTRUCTION_ACTIVE.get() is not None


def qualification_construction_authorization(
) -> QualificationConstructionAuthorization | None:
    """Return the qualification token for the active harness scope, if any."""
    return _QUALIFICATION_CONSTRUCTION_ACTIVE.get()


def require_qualification_construction_authorization(
    authorization: QualificationConstructionAuthorization | None,
    *,
    model: str,
) -> QualificationConstructionAuthorization:
    """Validate the harness-only construction token and active context."""
    if _QUALIFICATION_CONSTRUCTION_ACTIVE.get() is None:
        raise PaidAuthorizationRequired(
            "qualification construction authorization is only valid inside the "
            "dedicated qualification-harness construction scope")
    if not isinstance(authorization, QualificationConstructionAuthorization):
        raise PaidAuthorizationRequired(
            f"R1 qualification construction for {model!r} requires the "
            "qualification-harness construction authorization")
    if not is_r1_model(model) or authorization.model != model:
        raise PaidAuthorizationRequired(
            f"qualification construction authorization is bound to "
            f"{authorization.model!r}, not {model!r}")
    return authorization


def is_r1_model(model_id: Any, cfg: dict[str, Any] | None = None) -> bool:
    """True for the frozen R1 snapshot or a paper-reproduction configuration.

    Detection is intentionally exact: only ``gpt-4o-2024-08-06`` (the frozen
    paper snapshot) or ``paper_reproduction: true``. Aliases such as ``gpt-4o``
    are not silently treated as R1; broadening this rule requires an explicit
    decision and tests.
    """
    if str(model_id or "").strip() in R1_MODEL_IDS:
        return True
    return bool(cfg and cfg.get("paper_reproduction"))


def _current_owner() -> object:
    """The current asyncio task, or the synchronous-owner sentinel."""
    try:
        import asyncio

        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return task if task is not None else _SYNC_OWNER


def require_construction_authorization(
    model_id: Any, cfg: dict[str, Any] | None = None
) -> None:
    """Fail closed if an R1 paid client is constructed outside an active,
    unreleased scope owned by the current execution context."""
    model = str(model_id or "").strip()
    if not is_r1_model(model, cfg):
        return
    scope = (_ACTIVE.get() or {}).get(model)
    if (scope is None or scope.released
            or scope.owner is not _current_owner()):
        raise PaidAuthorizationRequired(
            f"paid construction of R1 model {model!r} requires a validated "
            f"qualification report and review decision; construct it through "
            f"scripts._cloud_common.build_paid_chat_llm / build_paid_role_llm "
            f"or the qualification harness."
        )


@contextmanager
def _authorized(*model_ids: Any) -> Iterator[None]:
    """Internal capability scope.

    The grant is tied to the owning execution context (the current asyncio task
    or the synchronous sentinel) and is released in ``finally``. ContextVar
    copies made by child tasks or ``copy_context().run`` still reference the
    same scope object, so they see ``released=True`` after this builder exits
    and cannot extend the authorization lifetime.
    """
    owner = _current_owner()
    scope = _Scope(owner)
    current = dict(_ACTIVE.get() or {})
    for model_id in model_ids:
        current[str(model_id or "").strip()] = scope
    token = _ACTIVE.set(current)
    try:
        yield
    finally:
        scope.released = True
        _ACTIVE.reset(token)


def authorized_models() -> frozenset[str]:
    """Models authorized for the current execution context (diagnostics/tests)."""
    owner = _current_owner()
    return frozenset(
        model_id
        for model_id, scope in (_ACTIVE.get() or {}).items()
        if not scope.released and scope.owner is owner
    )
