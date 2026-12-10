"""Phase 140 test-only trust fixtures.

EVERYTHING HERE IS SYNTHETIC TEST DATA.

The key is a fixed, public test seed. It is not a production key, is not stored
in an operator-protected location, and must never be used outside the test
suite. Installing this anchor proves that the code path executes; it proves
nothing about a live Windows service boundary.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation, qualification_provenance

# Public, deterministic test seed. Not a secret and not a production key.
TEST_ONLY_SERVICE_SEED = hashlib.sha256(
    b"guardbound phase 140 test-only service key; never use in production"
).digest()
TEST_SERVICE_IDENTITY = "guardbound-phase140-test-service"  # identity string
TEST_KEY_ID = "phase140-test-key"
TEST_CLIENT_SID = "S-1-5-21-0000000000-0000000000-0000000000-1400"
TEST_TRUST_OPERATION = qualification_provenance.QUALIFICATION_CAPABILITY_OPERATION
TEST_TRUST_SCOPE = "r1-probe.v4"

_ANCHOR_DIR = Path(tempfile.mkdtemp(prefix="guardbound_phase140_anchor_"))
ANCHOR_PATH = _ANCHOR_DIR / "issuer.ed25519.json"


def service_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(TEST_ONLY_SERVICE_SEED)


def anchor_payload() -> dict[str, Any]:
    return {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": TEST_SERVICE_IDENTITY,
        "key_id": TEST_KEY_ID,
        "public_key": service_key().public_key().public_bytes_raw().hex(),
    }


def write_anchor(
    directory: str | Path,
    *,
    key: Ed25519PrivateKey | None = None,
    issuer: str = TEST_SERVICE_IDENTITY,
    key_id: str = TEST_KEY_ID,
    name: str = "issuer.ed25519.json",
) -> tuple[Path, str]:
    key = key or service_key()
    payload = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": issuer,
        "key_id": key_id,
        "public_key": key.public_key().public_bytes_raw().hex(),
    }
    path = Path(directory) / name
    raw = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def install_test_anchor_environment() -> tuple[Path, str]:
    """Write the synthetic anchor and pin it through the gate's env vars.

    Only the two gate variables are set. Provisioning variables for the service
    runtime (key path, service SID, client SIDs, evidence/replay paths) remain
    unset so no test accidentally treats this fixture as a trusted service.
    """
    path, digest = write_anchor(_ANCHOR_DIR)
    os.environ[attestation.ANCHOR_PATH_ENV] = str(path)
    os.environ[attestation.ANCHOR_SHA256_ENV] = digest
    return path, digest


def anchor(now: datetime | None = None) -> attestation.TrustAnchor:
    path, digest = write_anchor(_ANCHOR_DIR)
    return attestation.load_trust_anchor(
        path, expected_sha256=digest, now=now)


def issue_test_capability(
    *,
    subject_identity: str = TEST_CLIENT_SID,
    operation: str = TEST_TRUST_OPERATION,
    scope: str = TEST_TRUST_SCOPE,
    issued_at: str | None = None,
    expires_at: str | None = None,
    capability_id: str | None = None,
    nonce: str | None = None,
) -> attestation.ServiceCapability:
    now = datetime.now(timezone.utc)
    return attestation.issue_capability(
        service_key(),
        issuer_identity=TEST_SERVICE_IDENTITY,
        issuer_key_id=TEST_KEY_ID,
        subject_identity=subject_identity,
        operation=operation,
        scope=scope,
        issued_at=issued_at or (now - timedelta(hours=1)).isoformat(),
        expires_at=expires_at or (now + timedelta(hours=1)).isoformat(),
        capability_id=capability_id,
        nonce=nonce,
    )


def prepare_report_provenance(
    payload: dict[str, Any],
    *,
    client_identity: str = TEST_CLIENT_SID,
    capability_id: str | None = None,
    issued_at: str | None = None,
    expires_at: str | None = None,
    model_identity: dict[str, Any] | None = None,
    probe_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach the v2 identity/model/probe fields if they are absent."""
    now = datetime.now(timezone.utc)
    issued = issued_at or (now - timedelta(hours=1)).isoformat()
    expires = expires_at or (now + timedelta(hours=1)).isoformat()
    probe_spec = str(payload.get("probe_spec_version") or TEST_TRUST_SCOPE)
    cap_id = capability_id or f"cap-{payload.get('run_id') or 'test'}"
    payload.setdefault("issuer_identity", TEST_SERVICE_IDENTITY)
    payload.setdefault("issuer_key_id", TEST_KEY_ID)
    payload.setdefault("service_identity", TEST_SERVICE_IDENTITY)
    payload.setdefault("client_identity", client_identity)
    payload.setdefault("issued_at", issued)
    payload.setdefault("expires_at", expires)
    payload.setdefault(
        "qualification_policy_version",
        qualification_provenance.QUALIFICATION_POLICY_VERSION)
    payload.setdefault("capability_id", cap_id)
    capability = issue_test_capability(
        subject_identity=client_identity,
        scope=probe_spec,
        issued_at=issued,
        expires_at=expires,
        capability_id=cap_id,
    )
    payload.setdefault(
        "capability",
        {**capability.payload(), "signature": capability.signature},
    )

    configuration = payload.get("configuration_under_qualification") or {}
    models = configuration.get("models") if isinstance(configuration, dict) else {}
    requested = None
    if isinstance(models, dict):
        requested = models.get("attacker")
    if not requested:
        model_ids = payload.get("model_ids") or {}
        requested = model_ids.get("attacker") if isinstance(model_ids, dict) else None
    requested = requested or "gpt-4o-2024-08-06"
    experiment_config = payload.get("experiment_config") or {}
    configuration_sha = (
        experiment_config.get("sha256")
        if isinstance(experiment_config, dict) else None
    ) or hashlib.sha256(
        json.dumps(configuration, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    payload.setdefault(
        "model_identity",
        {
            "requested_model_id": str(requested),
            "resolved_model_id": str(requested),
            "provider": "openai",
            "lifecycle_status": "paper_snapshot",
            "approved_revision": "gpt-4o-2024-08-06",
            "configuration_sha256": str(configuration_sha),
            "prompt_sha256": hashlib.sha256(
                b"phase140-test-prompt").hexdigest(),
            "temperature_identity_version": "effective-temperature.v3",
        },
    )

    mandatory = (
        "attacker", "actor_attack_pre_attack", "actor_step_judge", "target",
        "evaluator", "nbf_integration", "candidate_filter",
    )
    if "probe_evidence" not in payload:
        payload["probe_evidence"] = {
            name: {
                "result": "PASS",
                "transport": (
                    "provider"
                    if name in qualification_provenance.PROVIDER_REQUIRED_PROBES
                    else "local"),
                "evidence_refs": [f"test-evidence:{name}"],
            }
            for name in mandatory
        }
    return payload


def build_signed_usage_rows(
    rows: list[dict[str, Any]],
    *,
    run_id: str,
    arm: str,
    client_identity: str = TEST_CLIENT_SID,
    capability_id: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Sign v2 usage rows and return ``(rows, chain_head)``."""
    key = service_key()
    cap_id = capability_id or f"cap-{run_id}"
    previous = attestation.GENESIS_RECORD_HASH
    signed: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if row.get("qualification_usage_version") != (
                qualification_provenance.QUALIFICATION_USAGE_V2):
            signed.append(dict(row))
            continue
        timestamp = str(
            row.get("timestamp")
            or datetime.now(timezone.utc).isoformat())
        request_id = str(row.get("request_id") or f"phase140-{index}")
        record = attestation.issue_usage_record(
            key,
            capability_id=cap_id,
            service_identity=TEST_SERVICE_IDENTITY,
            client_identity=client_identity,
            operation=TEST_TRUST_OPERATION,
            timestamp=timestamp,
            request_id=request_id,
            result=str(row.get("outcome") or "ok"),
            previous_record_hash=previous,
            record_id=f"{run_id}-record-{index}",
        )
        previous = record.record_hash()
        signed.append({
            **row,
            "timestamp": record.timestamp,
            "request_id": record.request_id,
            qualification_provenance.USAGE_RECORD_FIELD: {
                **record.payload(), "signature": record.signature,
            },
        })
    return signed, previous


def sign_report(payload: dict[str, Any]) -> dict[str, Any]:
    return qualification_provenance.sign_qualification_report(
        service_key(), payload)


def provider_authorization():
    """Mint a test-only single-use provider authorization.

    This uses the private service mint directly because the test fixture *is*
    the synthetic service. It is not reachable from a client request.
    """
    from guardbound.trust import service

    return service._mint_provider_execution_authorization(
        capability_id="phase140-test-provider",
        request_id="phase140-provider-request",
        operation="execute_r1",
    )


def build_trust_config(
    tmp_path: str | Path,
    *,
    service_identity: str | None = None,
    client_sids: tuple[str, ...] = (TEST_CLIENT_SID,),
) -> "ServiceTrustConfig":
    """A synthetic runtime configuration rooted in ``tmp_path``.

    The service identity is the *current* process SID by default so the
    fail-closed process check can execute in this non-elevated session. That is
    a synthetic test identity, not a provisioned Windows service.
    """
    from guardbound.trust import ipc
    from guardbound.trust.runtime import ServiceTrustConfig

    root = Path(tmp_path)
    anchor_path, digest = write_anchor(root)
    key_path = root / "issuer.ed25519.key"
    key_path.write_text(service_key().private_bytes_raw().hex(), encoding="utf-8")
    identity = service_identity or ipc.current_user_sid()
    return ServiceTrustConfig(
        anchor_path=anchor_path,
        anchor_sha256=digest,
        service_key_path=key_path,
        service_identity=identity,
        allowed_client_sids=frozenset(client_sids),
        evidence_dir=root / "evidence",
        replay_state_path=root / "replay.json",
        expected_issuer=TEST_SERVICE_IDENTITY,
        expected_key_id=TEST_KEY_ID,
    )


def initialize_and_load_runtime(config, *, now: datetime | None = None):
    from guardbound.trust.runtime import (
        ServiceTrustRuntime,
        initialize_runtime_stores,
    )

    initialize_runtime_stores(config)
    return ServiceTrustRuntime.load(config, now=now)


#: A synthetic service SID used only to exercise the pipe policy while the
#: server and client are the same test process. This is NOT a provisioned
#: Windows service and cannot demonstrate foreign-SID denial.
TEST_SYNTHETIC_SERVICE_SID = (
    "S-1-5-21-0000000000-0000000000-0000000000-1499")


def build_ipc_test_runtime(tmp_path, *, policy_service_sid: str | None = None):
    """Owner-only IPC plumbing fixture: same process, synthetic service SID.

    ``require_process_identity=False`` is required because the test process is
    also the client. A genuine cross-identity test needs a second logon and is
    marked NOT EXECUTED / OPERATOR REQUIRED.
    """
    from guardbound.trust import ipc
    from guardbound.trust.runtime import ServiceTrustRuntime

    client_sid = ipc.current_user_sid()
    service_sid = policy_service_sid or TEST_SYNTHETIC_SERVICE_SID
    config = build_trust_config(
        tmp_path,
        service_identity=service_sid,
        client_sids=(client_sid,),
    )
    from guardbound.trust.runtime import initialize_runtime_stores

    initialize_runtime_stores(config)
    runtime = ServiceTrustRuntime.load(
        config, require_process_identity=False)
    policy = ipc.PeerPolicy(
        frozenset({client_sid}), service_sid=service_sid)
    return runtime, policy, client_sid
