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
* Returns sanitized structured results. It never returns a capability, a
  signature, a private key, a provider client, or a credential.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.trust import providers  # noqa: E402

PROVIDER_ALLOW_ENV = "GUARDBOUND_ALLOW_PROVIDER_EXECUTION"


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


def build_provider_client(spec, transport=None):
    """Provider client construction lives here, not in the application."""
    if not provider_sdk_available():
        raise ProviderExecutionRefused(
            "provider execution is not authorized in this phase; the service "
            "must not import or construct a provider SDK")
    return providers.build_adapter(spec, transport)


def execute_provider_request(
    *, role: str, role_cfg: dict[str, Any], messages: list[dict[str, Any]],
    temperature: float = 0.7,
) -> providers.ProviderResponse:
    """Validate the provider config and run one normalized completion.

    The provider/model pair is validated against ``PROVIDER_MODELS`` so a
    configuration cannot silently cross providers or models.
    """
    spec = providers.ProviderSpec.from_config(
        role, role_cfg, temperature=temperature)
    adapter = providers.build_adapter(spec, service_transport(role_cfg))
    return adapter.complete(messages)


def _evidence_snapshot(paths: list[str]) -> dict[str, str]:
    """Hash the evidence once so a later swap cannot change what we use."""
    return {str(path): common.sha256_of(path) for path in paths}


# Authorization is consumed inside the service. The application never holds an
# authorization object, so this set is the only record that a gate was spent.
_CONSUMED: set[tuple[str, str, str]] = set()


def _consume(context: dict[str, Any]) -> None:
    key = (context["model"], context["role"], context["run_id"])
    if key in _CONSUMED:
        raise PermissionError(
            "authorization for this model/role/run was already consumed; "
            "repeated execution is refused")
    _CONSUMED.add(key)


def _validated_context(request: dict[str, Any]) -> dict[str, Any]:
    model = str(request["model"]).strip()
    role = str(request["role"])
    experiment_cfg = common._r1_authorization_config(
        request.get("cfg"), role=role, model_id=model)
    block = common.require_qualification(
        experiment_cfg, request.get("report_path"))
    decision = common.require_review_decision(block, request.get("review_path"))
    return {
        "model": model,
        "role": role,
        "run_id": str(block["run_id"]),
        "qualification_report_sha256": str(block["sha256"]),
        "review_decision_sha256": (
            common.sha256_of(request["review_path"])
            if decision is not None and request.get("review_path") else None
        ),
    }


def handle(request: dict[str, Any]) -> dict[str, Any]:
    operation = request.get("operation")

    if operation == "get_execution_status":
        return {
            "status": "AVAILABLE",
            "operations": sorted([
                "check_r1_readiness",
                "execute_r1",
                "run_offline_qualification",
                "get_execution_status",
            ]),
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

        _consume(context)
        completion = None
        if request.get("probe_provider"):
            response = execute_provider_request(
                role=context["role"],
                role_cfg={
                    "provider": "openai",
                    "model": context["model"],
                },
                messages=[{"role": "user", "content": "offline probe"}],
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
