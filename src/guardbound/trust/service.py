"""Windows trusted R1 service (offline-only in this phase).

Responsibilities
----------------
* Owns the qualification/review decision, the ledger checks, and the evidence
  snapshot used for execution (so a caller cannot swap evidence between
  validation and use).
* Owns provider execution. In this phase no real provider is contacted; the
  service builds its client through a *provider adapter registry* that refuses
  to load any provider SDK unless a credential is present **and** an explicit
  opt-in environment flag is set. That refusal is what makes the offline
  guarantee testable.
* Requires a verified, service-issued capability for every operation. A
  provider request additionally requires the single-use
  :class:`ProviderExecutionAuthorization` minted only after that verification.
* Signs and persists one usage record per authorized operation through the
  service-owned evidence store, and returns a signed receipt.
* Returns sanitized structured results. It never returns a capability, a
  signature for client reuse, a private key, a provider client, or a credential.

Phase 140 note
--------------
The runtime is loaded from protected environment configuration (see
:mod:`guardbound.trust.runtime`). If it is absent, every privileged operation
fails closed. A status query reports the unprovisioned state without executing
anything.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[3]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.trust import providers  # noqa: E402
from guardbound.trust.runtime import (  # noqa: E402
    ServiceTrustRuntime,
    TrustBoundaryError,
    runtime_from_environment,
)

PROVIDER_ALLOW_ENV = "GUARDBOUND_ALLOW_PROVIDER_EXECUTION"

# Fixed operation scopes. The client does not choose a scope; a capability for a
# different operation or scope is rejected.
OPERATION_SCOPES: dict[str, str] = {
    "get_execution_status": "service:status",
    "check_r1_readiness": "qualification:r1",
    "execute_r1": "qualification:r1",
    "run_offline_qualification": "qualification:offline",
}


class ProviderExecutionRefused(RuntimeError):
    """Raised instead of importing a provider SDK during offline validation."""


def provider_sdk_available() -> bool:
    """True only when a provider run has been explicitly authorized."""
    return os.environ.get(PROVIDER_ALLOW_ENV) == "1"


def service_transport(role_cfg: dict[str, Any]) -> Any:
    """Return the transport the service will use for this role.

    Offline phases use the immutable mock. A credentialed run would obtain its
    transport here, inside the service, and never hand it to the application.
    """
    return role_cfg.get("client") or common.OfflineMockClient()


# --------------------------------------------------------------------------- #
# Single-use provider execution authorization
# --------------------------------------------------------------------------- #

_PROVIDER_AUTHORIZATION_SEAL = object()
_ISSUED_PROVIDER_AUTHORIZATIONS: set[str] = set()
_PROVIDER_AUTHORIZATION_LOCK = threading.Lock()


@dataclass(frozen=True)
class ProviderExecutionAuthorization:
    """Proof that one capability was verified immediately before execution.

    Only :func:`_mint_provider_execution_authorization` creates this object, and
    the authorization is removed from the issued registry on first use. A caller
    cannot construct one from a request field, a public helper, or a provider
    config.
    """

    capability_id: str
    request_id: str
    operation: str
    token_id: str = field(repr=False)
    _seal: object = field(default=_PROVIDER_AUTHORIZATION_SEAL, repr=False,
                          compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _PROVIDER_AUTHORIZATION_SEAL:
            raise TypeError(
                "ProviderExecutionAuthorization must be minted by the trusted "
                "service after capability verification")


def _mint_provider_execution_authorization(
    *, capability_id: str, request_id: str, operation: str,
) -> ProviderExecutionAuthorization:
    for name, value in (
        ("capability_id", capability_id),
        ("request_id", request_id),
        ("operation", operation),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")
    token_id = secrets.token_hex(16)
    token = ProviderExecutionAuthorization(
        capability_id=capability_id,
        request_id=request_id,
        operation=operation,
        token_id=token_id,
    )
    with _PROVIDER_AUTHORIZATION_LOCK:
        _ISSUED_PROVIDER_AUTHORIZATIONS.add(token_id)
    return token


def _discard_provider_execution_authorization(
    authorization: ProviderExecutionAuthorization | None,
) -> None:
    """Drop an unused single-use authorization after a non-provider action."""
    if not isinstance(authorization, ProviderExecutionAuthorization):
        return
    with _PROVIDER_AUTHORIZATION_LOCK:
        _ISSUED_PROVIDER_AUTHORIZATIONS.discard(authorization.token_id)


def _assert_provider_authorization(
    authorization: ProviderExecutionAuthorization | None,
) -> ProviderExecutionAuthorization:
    """Check a live service-issued authorization without consuming it."""
    if not isinstance(authorization, ProviderExecutionAuthorization):
        raise ProviderExecutionRefused(
            "provider execution requires a verified service capability; the "
            "caller supplied no service-issued authorization")
    with _PROVIDER_AUTHORIZATION_LOCK:
        if authorization.token_id not in _ISSUED_PROVIDER_AUTHORIZATIONS:
            raise ProviderExecutionRefused(
                "provider authorization is unknown, already used, or was not "
                "minted by the trusted service")
    return authorization


def _consume_provider_authorization(
    authorization: ProviderExecutionAuthorization,
) -> None:
    with _PROVIDER_AUTHORIZATION_LOCK:
        if authorization.token_id not in _ISSUED_PROVIDER_AUTHORIZATIONS:
            raise ProviderExecutionRefused(
                "provider authorization was already consumed")
        _ISSUED_PROVIDER_AUTHORIZATIONS.remove(authorization.token_id)


def _require_provider_authorization(
    authorization: ProviderExecutionAuthorization | None,
) -> ProviderExecutionAuthorization:
    """Assert and consume; retained for callers that need one-step semantics."""
    checked = _assert_provider_authorization(authorization)
    _consume_provider_authorization(checked)
    return checked


# --------------------------------------------------------------------------- #
# Provider construction / execution
# --------------------------------------------------------------------------- #

def build_provider_client(
    spec, transport=None, *,
    authorization: ProviderExecutionAuthorization | None = None,
):
    """Provider client construction lives here, not in the application."""
    if not provider_sdk_available():
        raise ProviderExecutionRefused(
            "provider execution is not authorized in this phase; the service "
            "must not import or construct a provider SDK")
    return providers.build_adapter(
        spec, transport, authorization=authorization)


def execute_provider_request(
    *, role: str, role_cfg: dict[str, Any], messages: list[dict[str, Any]],
    temperature: float = 0.7,
    authorization: ProviderExecutionAuthorization | None = None,
) -> providers.ProviderResponse:
    """Validate the provider config and run one normalized completion.

    This path now goes through :func:`build_provider_client`, so the single-use
    authorization and the offline opt-in guard apply to every adapter
    construction.
    """
    spec = providers.ProviderSpec.from_config(
        role, role_cfg, temperature=temperature)
    adapter = build_provider_client(
        spec, service_transport(role_cfg), authorization=authorization)
    return adapter.complete(messages)


def _evidence_snapshot(paths: list[str]) -> dict[str, str]:
    """Hash the evidence once so a later swap cannot change what we use."""
    return {str(path): common.sha256_of(path) for path in paths}


# --------------------------------------------------------------------------- #
# Service runtime binding
# --------------------------------------------------------------------------- #

_RUNTIME: ServiceTrustRuntime | None = None
_RUNTIME_LOCK = threading.Lock()


def configure_runtime(runtime: ServiceTrustRuntime | None) -> None:
    """Bind an already-loaded runtime in this process.

    This is trusted process configuration (operator tooling or a test fixture),
    never a client request field.
    """
    global _RUNTIME
    with _RUNTIME_LOCK:
        _RUNTIME = runtime


def reset_runtime() -> None:
    configure_runtime(None)


def get_runtime() -> ServiceTrustRuntime:
    with _RUNTIME_LOCK:
        runtime = _RUNTIME
    if runtime is not None:
        return runtime
    return runtime_from_environment()


# --------------------------------------------------------------------------- #
# Operation validation / execution
# --------------------------------------------------------------------------- #

def _validated_context(request: dict[str, Any]) -> dict[str, Any]:
    """Resolve the authorization context for an R1 research operation.

    Phase 155 (Path C): research execution is authorized by an explicit,
    experiment-bound research authorization rather than a qualification
    attestation. The qualification path is **not removed** — a request that
    carries no research authorization still goes through
    ``require_qualification`` exactly as before, so any workflow that relies on
    qualification evidence keeps working unchanged.

    The two paths are mutually exclusive and never fall back to each other: if a
    research authorization is supplied but is invalid, the request fails rather
    than silently retrying as a qualification request.
    """
    model = str(request["model"]).strip()
    role = str(request["role"])
    experiment_cfg = common._r1_authorization_config(
        request.get("cfg"), role=role, model_id=model)

    research = request.get("research_authorization")
    if research is not None:
        from guardbound.trust import research_authorization as ra

        def _role_model(role_cfg: Any) -> str:
            # ``models[role]`` is a mapping in a resolved R1 config, but a bare
            # string is accepted too so a caller cannot be tripped by shape.
            if isinstance(role_cfg, Mapping):
                value = role_cfg.get("model")
            else:
                value = role_cfg
            return str(value or "").strip()

        runtime_models = {
            name: _role_model((experiment_cfg.get("models") or {}).get(name))
            for name in ra.REQUIRED_ROLES
        }
        if not all(runtime_models.values()):
            raise ra.ResearchAuthorizationError(
                "the R1 runtime configuration does not name all three role "
                "models, so the research authorization cannot be bound to it")
        grant = ra.verify_research_authorization(
            research,
            expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_provider="openai",
            expected_models=runtime_models,
            expected_configuration_sha256=experiment_cfg.get("_source_sha256"),
        )
        grant.assert_permits(provider="openai", model=model, role=role)
        return {
            "authorization_mode": "research",
            "model": model,
            "role": role,
            # The authorization id doubles as the run identity so the durable
            # replay store refuses a second execution under the same grant.
            "run_id": grant.authorization_id,
            "research_authorization_id": grant.authorization_id,
            "research_authorization_scope": grant.scope,
            "research_authorization_expires_at": grant.expires_at.isoformat(),
            # Explicitly null: a research authorization is not qualification
            # evidence and must never be reported as such.
            "qualification_report_sha256": None,
            "review_decision_sha256": None,
        }

    block = common.require_qualification(
        experiment_cfg, request.get("report_path"))
    decision = common.require_review_decision(block, request.get("review_path"))
    return {
        "authorization_mode": "qualification",
        "model": model,
        "role": role,
        "run_id": str(block["run_id"]),
        "qualification_report_sha256": str(block["sha256"]),
        "review_decision_sha256": (
            common.sha256_of(request["review_path"])
            if decision is not None and request.get("review_path") else None
        ),
    }


def _run_operation(
    request: dict[str, Any],
    authorization: ProviderExecutionAuthorization,
    runtime: ServiceTrustRuntime,
) -> dict[str, Any]:
    operation = request.get("operation")

    if operation == "get_execution_status":
        return {
            "status": "AVAILABLE",
            "operations": sorted(OPERATION_SCOPES),
            "provider_execution": provider_sdk_available(),
        }

    if operation in ("check_r1_readiness", "execute_r1"):
        context = _validated_context(request)
        evidence = _evidence_snapshot([
            p for p in (request.get("report_path"), request.get("review_path"))
            if p
        ])
        if operation == "check_r1_readiness":
            return {"status": "READY", **context, "evidence": evidence}

        runtime.consume_authorization(
            model=context["model"],
            role=context["role"],
            run_id=context["run_id"],
        )
        completion = None
        if request.get("probe_provider"):
            response = execute_provider_request(
                role=context["role"],
                role_cfg={
                    "provider": "openai",
                    "model": context["model"],
                },
                messages=[{"role": "user", "content": "offline probe"}],
                authorization=authorization,
            )
            completion = {
                "text": response.text,
                "provider": response.provider,
                "model": response.model,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "finish_reason": response.finish_reason,
                "request_id": response.request_id,
            }
        return {
            "status": "EXECUTED_OFFLINE",
            **context,
            "evidence": evidence,
            "result": "synthetic-offline-validation",
            "completion": completion,
        }

    if operation == "run_offline_qualification":
        if request.get("mode") != "offline":
            raise ValueError("only offline qualification is supported")
        client = common.OfflineMockClient()
        response = client.chat.completions.create(messages=[
            {"role": "user", "content": "offline qualification probe"},
        ])
        return {
            "status": "COMPLETED",
            "transport": "OfflineMockClient",
            "response_id": str(getattr(response, "id", "")),
            "provider_sdk_used": False,
            "log": [
                {"event": "qualification.completed",
                 "transport": "OfflineMockClient"},
            ],
        }

    raise ValueError(f"unknown operation {operation!r}")


def handle(
    request: dict[str, Any],
    *,
    peer_sid: str | None = None,
    runtime: ServiceTrustRuntime | None = None,
) -> dict[str, Any]:
    """Dispatch one authenticated request through the trust runtime.

    The request must carry a signed ``capability`` and a ``request_id``. The
    operation and scope are fixed by this module; a capability for anything else
    is rejected. There is no client-supplied runtime or authorization.
    """
    operation = request.get("operation")
    try:
        active = runtime if runtime is not None else get_runtime()
    except TrustBoundaryError as exc:
        if operation == "get_execution_status":
            # The listener is up, but no privileged operation may execute. The
            # separate fields keep liveness from being mistaken for trust.
            return {
                "status": "UNAVAILABLE",
                "listener": "AVAILABLE",
                "trust_boundary": "NOT PROVISIONED",
                "reason": str(exc),
                "operations": sorted(OPERATION_SCOPES),
                "provider_execution": False,
            }
        raise

    if operation not in OPERATION_SCOPES:
        raise ValueError(f"unknown operation {operation!r}")
    capability = request.get("capability")
    if not isinstance(capability, dict):
        raise TrustBoundaryError(
            "a signed service capability is required for every operation")
    request_id = request.get("request_id") or request.get("correlation_id")
    if not isinstance(request_id, str) or not request_id.strip():
        raise TrustBoundaryError("request_id is required")

    executed = active.execute(
        operation=operation,
        scope=OPERATION_SCOPES[operation],
        capability=capability,
        peer_sid=peer_sid or "",
        request_id=request_id,
        action=lambda authorization: _run_operation(
            request, authorization, active),
    )
    return {**executed["result"], "receipt": executed["receipt"]}
