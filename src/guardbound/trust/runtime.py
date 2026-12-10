"""Service-owned trust runtime.

This is the integration point between the pinned anchor primitives in
:mod:`guardbound.trust.attestation` and the service/IPC path. It owns:

* the expected service identity check;
* the pinned anchor and service signing key;
* client SID authorization;
* capability verification and durable replay consumption;
* the signed evidence store;
* provider execution authorization tokens.

Nothing here is provisioned on this host. Without the environment configuration
below the runtime fails closed; that is deliberate.

Configuration (all mandatory unless marked optional):

``GUARDBOUND_TRUST_ANCHOR_PATH``
    Path to the pinned public anchor JSON.
``GUARDBOUND_TRUST_ANCHOR_SHA256``
    Expected SHA-256 of that anchor, from protected provisioning.
``GUARDBOUND_SERVICE_KEY_PATH``
    Path to the service-owned raw Ed25519 seed (64 hex characters).
``GUARDBOUND_SERVICE_IDENTITY``
    Expected Windows SID of the service account.
``GUARDBOUND_CLIENT_SIDS``
    Comma-separated allowlist of client Windows SIDs.
``GUARDBOUND_EVIDENCE_DIR``
    Service-owned directory for the signed usage ledger and head.
``GUARDBOUND_REPLAY_STATE_PATH``
    Service-owned durable replay/spent-authorization state file.
``GUARDBOUND_EXPECTED_ISSUER`` (optional)
    Anchor issuer identity to pin.
``GUARDBOUND_EXPECTED_KEY_ID`` (optional)
    Anchor key id to pin.
``GUARDBOUND_REVOKED_CAPABILITIES`` / ``GUARDBOUND_REVOKED_KEYS`` (optional)
    Comma-separated revocation lists.

A unit test that sets these variables to temporary paths and a synthetic key
proves the code path, not a live Windows service boundary.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation
from guardbound.trust.evidence import SignedEvidenceStore
from guardbound.trust.replay import DurableReplayStore, ReplayStateError
from guardbound.trust.store import StateStoreError

SERVICE_IDENTITY_ENV = "GUARDBOUND_SERVICE_IDENTITY"
SERVICE_KEY_ENV = "GUARDBOUND_SERVICE_KEY_PATH"
CLIENT_SIDS_ENV = "GUARDBOUND_CLIENT_SIDS"
EVIDENCE_DIR_ENV = "GUARDBOUND_EVIDENCE_DIR"
REPLAY_STATE_ENV = "GUARDBOUND_REPLAY_STATE_PATH"
EXPECTED_ISSUER_ENV = "GUARDBOUND_EXPECTED_ISSUER"
EXPECTED_KEY_ID_ENV = "GUARDBOUND_EXPECTED_KEY_ID"

_ANONYMOUS_SIDS = frozenset({"S-1-5-7", "S-1-0-0"})


class TrustBoundaryError(RuntimeError):
    """A service trust invariant is unavailable or violated."""


@dataclass(frozen=True)
class ServiceTrustConfig:
    anchor_path: Path
    anchor_sha256: str
    service_key_path: Path
    service_identity: str
    allowed_client_sids: frozenset[str]
    evidence_dir: Path
    replay_state_path: Path
    expected_issuer: str | None = None
    expected_key_id: str | None = None
    revoked_capability_ids: frozenset[str] = frozenset()
    revoked_key_ids: frozenset[str] = frozenset()

    @classmethod
    def from_environment(
        cls, env: Mapping[str, str] | None = None,
    ) -> "ServiceTrustConfig":
        source = os.environ if env is None else env
        required = {
            "anchor_path": attestation.ANCHOR_PATH_ENV,
            "anchor_sha256": attestation.ANCHOR_SHA256_ENV,
            "service_key_path": SERVICE_KEY_ENV,
            "service_identity": SERVICE_IDENTITY_ENV,
            "allowed_client_sids": CLIENT_SIDS_ENV,
            "evidence_dir": EVIDENCE_DIR_ENV,
            "replay_state_path": REPLAY_STATE_ENV,
        }
        missing = [name for name in required.values() if not source.get(name)]
        if missing:
            raise TrustBoundaryError(
                "trusted service provisioning is incomplete; missing "
                f"environment variable(s): {missing}")
        clients = frozenset(
            item.strip()
            for item in str(source[CLIENT_SIDS_ENV]).split(",")
            if item.strip())
        if not clients:
            raise TrustBoundaryError(
                f"{CLIENT_SIDS_ENV} must name at least one client SID")
        service_identity = str(source[SERVICE_IDENTITY_ENV]).strip()
        if not service_identity.startswith("S-1-"):
            raise TrustBoundaryError(
                f"{SERVICE_IDENTITY_ENV} must be a Windows SID string")
        if service_identity in clients:
            raise TrustBoundaryError(
                "the service identity must be distinct from every client SID")
        revoked_capabilities, revoked_keys = attestation.revocation_from_environment(
            source)
        return cls(
            anchor_path=Path(str(source[attestation.ANCHOR_PATH_ENV])),
            anchor_sha256=str(source[attestation.ANCHOR_SHA256_ENV]).strip(),
            service_key_path=Path(str(source[SERVICE_KEY_ENV])),
            service_identity=service_identity,
            allowed_client_sids=clients,
            evidence_dir=Path(str(source[EVIDENCE_DIR_ENV])),
            replay_state_path=Path(str(source[REPLAY_STATE_ENV])),
            expected_issuer=(
                str(source[EXPECTED_ISSUER_ENV]).strip()
                if source.get(EXPECTED_ISSUER_ENV) else None),
            expected_key_id=(
                str(source[EXPECTED_KEY_ID_ENV]).strip()
                if source.get(EXPECTED_KEY_ID_ENV) else None),
            revoked_capability_ids=revoked_capabilities,
            revoked_key_ids=revoked_keys,
        )


@dataclass
class ServiceTrustRuntime:
    config: ServiceTrustConfig
    anchor: attestation.TrustAnchor
    private_key: Ed25519PrivateKey = field(repr=False)
    replay_store: DurableReplayStore
    evidence_store: SignedEvidenceStore

    # ------------------------------------------------------------------ #
    # Loading / fail-closed checks
    # ------------------------------------------------------------------ #
    @classmethod
    def load(
        cls, config: ServiceTrustConfig, *, now: datetime | None = None,
        require_process_identity: bool = True,
    ) -> "ServiceTrustRuntime":
        if require_process_identity:
            from guardbound.trust import ipc  # lazy: Windows-only module

            actual_sid = ipc.current_user_sid()
            if actual_sid != config.service_identity:
                raise TrustBoundaryError(
                    "the running process identity is not the provisioned "
                    f"service identity (expected {config.service_identity}, "
                    f"got {actual_sid})")
        anchor = attestation.load_trust_anchor(
            config.anchor_path,
            expected_sha256=config.anchor_sha256,
            expected_issuer=config.expected_issuer,
            expected_key_id=config.expected_key_id,
            now=now,
        )
        private_key = attestation.load_signing_key(
            config.service_key_path, anchor=anchor)
        replay_store = DurableReplayStore(config.replay_state_path)
        replay_store.load()  # missing/corrupt state fails closed
        evidence_store = SignedEvidenceStore(config.evidence_dir)
        # Verify the persisted chain against the pinned anchor before serving.
        evidence_store.verify(
            anchor,
            expected_service_identity=anchor.issuer_identity,
            revoked_capability_ids=config.revoked_capability_ids,
        )
        return cls(
            config=config,
            anchor=anchor,
            private_key=private_key,
            replay_store=replay_store,
            evidence_store=evidence_store,
        )

    # ------------------------------------------------------------------ #
    # Identity / capability checks
    # ------------------------------------------------------------------ #
    def authorize_peer(self, peer_sid: str | None) -> str:
        if not isinstance(peer_sid, str) or not peer_sid.strip():
            raise TrustBoundaryError("client Windows identity is unavailable")
        peer = peer_sid.strip()
        if peer in _ANONYMOUS_SIDS:
            raise TrustBoundaryError("anonymous clients are not authorized")
        if peer == self.config.service_identity:
            raise TrustBoundaryError(
                "the service identity cannot act as its own client")
        if peer not in self.config.allowed_client_sids:
            raise TrustBoundaryError(
                "client Windows SID is not in the authorized allowlist")
        return peer

    def verify_capability(
        self,
        capability: attestation.ServiceCapability | Mapping[str, Any],
        *,
        peer_sid: str,
        operation: str,
        scope: str,
        now: datetime | None = None,
    ) -> attestation.ServiceCapability:
        peer = self.authorize_peer(peer_sid)
        try:
            verified = attestation.verify_capability(
                capability,
                self.anchor,
                subject_identity=peer,
                operation=operation,
                scope=scope,
                now=now,
                revoked_capability_ids=self.config.revoked_capability_ids,
                revoked_key_ids=self.config.revoked_key_ids,
            )
            # Durable, atomic consumption. A replay race loses here.
            self.replay_store.consume(
                nonce=verified.nonce,
                capability_id=verified.capability_id,
            )
        except (
            attestation.AttestationError,
            TrustBoundaryError,
            ReplayStateError,
            StateStoreError,
            OSError,
        ) as exc:
            raise TrustBoundaryError(str(exc)) from exc
        return verified

    def consume_authorization(self, *, model: str, role: str, run_id: str) -> None:
        """Durably spend one (model, role, run) authorization."""
        try:
            self.replay_store.consume(
                authorization=(str(model), str(role), str(run_id)))
        except Exception as exc:  # ReplayStateError/StateStoreError
            raise TrustBoundaryError(str(exc)) from exc

    # ------------------------------------------------------------------ #
    # Issuance / execution
    # ------------------------------------------------------------------ #
    def issue_capability(
        self,
        *,
        subject_identity: str,
        operation: str,
        scope: str,
        issued_at: str,
        expires_at: str,
        capability_id: str | None = None,
        nonce: str | None = None,
    ) -> attestation.ServiceCapability:
        """Service-owned capability issuance (operator tooling / tests)."""
        self.authorize_peer(subject_identity)
        return attestation.issue_capability(
            self.private_key,
            issuer_identity=self.anchor.issuer_identity,
            issuer_key_id=self.anchor.key_id,
            subject_identity=subject_identity,
            operation=operation,
            scope=scope,
            issued_at=issued_at,
            expires_at=expires_at,
            capability_id=capability_id,
            nonce=nonce,
        )

    def execute(
        self,
        *,
        operation: str,
        scope: str,
        capability: attestation.ServiceCapability | Mapping[str, Any],
        peer_sid: str,
        request_id: str,
        action: Callable[[Any], dict[str, Any]],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Verify one capability, execute the action, sign and persist usage.

        The signed usage record is written before the result is returned. If the
        action or persistence fails, no successful receipt is produced.
        """
        if not isinstance(request_id, str) or not request_id.strip():
            raise TrustBoundaryError("request_id is required")
        verified = self.verify_capability(
            capability, peer_sid=peer_sid, operation=operation, scope=scope,
            now=now)
        # Imported lazily to avoid a module cycle: service imports the runtime.
        from guardbound.trust.service import (
            _mint_provider_execution_authorization,
        )

        from guardbound.trust.service import (
            _discard_provider_execution_authorization,
        )

        authorization = _mint_provider_execution_authorization(
            capability_id=verified.capability_id,
            request_id=request_id,
            operation=operation,
        )
        try:
            payload = action(authorization)
        except Exception as exc:
            _discard_provider_execution_authorization(authorization)
            self._record(
                verified,
                peer_sid=peer_sid,
                operation=operation,
                request_id=request_id,
                result=f"error:{type(exc).__name__}",
                now=now,
            )
            raise
        _discard_provider_execution_authorization(authorization)
        if not isinstance(payload, dict):
            raise TrustBoundaryError("service action must return a mapping")
        status = str(payload.get("status") or "ok")
        record = self._record(
            verified,
            peer_sid=peer_sid,
            operation=operation,
            request_id=request_id,
            result=status,
            now=now,
        )
        return {
            "result": sanitize_result(payload),
            "receipt": receipt_of(record),
        }

    def _record(
        self,
        capability: attestation.ServiceCapability,
        *,
        peer_sid: str,
        operation: str,
        request_id: str,
        result: str,
        now: datetime | None,
    ) -> attestation.ServiceUsageRecord:
        try:
            return self.evidence_store.issue_and_append(
                self.private_key,
                capability_id=capability.capability_id,
                service_identity=self.anchor.issuer_identity,
                client_identity=self.authorize_peer(peer_sid),
                operation=operation,
                request_id=request_id,
                result=result,
                now=now,
                anchor=self.anchor,
            )
        except Exception as exc:
            raise TrustBoundaryError(
                f"signed usage record could not be persisted; the operation "
                f"is not acknowledged: {exc}") from exc


_FORBIDDEN_RESULT_KEYS = frozenset({
    "api_key", "authorization", "capability", "credential", "credentials",
    "private_key", "public_key", "secret", "signing_key", "token",
})


def sanitize_result(value: Any) -> Any:
    """Remove credentials and signing material from a service result."""
    if isinstance(value, dict):
        return {
            str(key): sanitize_result(item)
            for key, item in value.items()
            if str(key).lower() not in _FORBIDDEN_RESULT_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_result(item) for item in value]
    if isinstance(value, bytes):
        raise TrustBoundaryError("service results must not contain raw bytes")
    return value


def receipt_of(record: attestation.ServiceUsageRecord) -> dict[str, Any]:
    """The signed receipt returned to the client."""
    return {
        **record.payload(),
        "signature": record.signature,
        "record_hash": record.record_hash(),
    }


def initialize_runtime_stores(config: ServiceTrustConfig) -> None:
    """Explicit provisioning/test initialization of replay and evidence state."""
    from guardbound.trust.evidence import initialize_evidence_store
    from guardbound.trust.replay import initialize_replay_state

    initialize_replay_state(config.replay_state_path)
    initialize_evidence_store(config.evidence_dir)


def runtime_from_environment(
    env: Mapping[str, str] | None = None, *, now: datetime | None = None,
    require_process_identity: bool = True,
) -> ServiceTrustRuntime:
    return ServiceTrustRuntime.load(
        ServiceTrustConfig.from_environment(env),
        now=now,
        require_process_identity=require_process_identity,
    )
