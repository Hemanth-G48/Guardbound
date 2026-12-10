"""Trust-anchor, capability, and signed usage-evidence primitives.

Status
------
This module is the Phase 139 *code contract* for a real trust boundary. It is
**not wired into a live gate** because the operator has not provisioned a
distinct Windows service identity, a service-owned signing key, or a pinned
anchor. Until that provisioning exists, the secure path fails closed and the
legacy capability verifier remains retired.

Design rules
------------
* The verifier never reads a public key from the object it verifies. The caller
  supplies a ``TrustAnchor`` loaded from a protected, independently pinned
  location with an expected SHA-256.
* Capabilities are issuer-bound, subject-bound, operation-bound, scoped,
  time-bounded, nonce-bound, and signed by the pinned issuer key.
* Usage records are service-signed and hash-chained. A chain verifier detects
  modification, deletion, reordering, replay, substitution, and truncation when
  the expected head hash is supplied.
* No private key is stored, printed, or serialized here. Issuance functions take
  a caller-owned ``Ed25519PrivateKey`` (tests use ephemeral keys).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, MutableSet

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

TRUST_ANCHOR_SCHEMA = "guardbound-trust-anchor.v1"
CAPABILITY_SCHEMA = "guardbound-capability.v1"
USAGE_SCHEMA = "guardbound-service-usage.v1"
GENESIS_RECORD_HASH = "0" * 64
MAX_ANCHOR_BYTES = 64 * 1024
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


class AttestationError(RuntimeError):
    """A trust-anchor, capability, or usage-evidence invariant failed."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AttestationError(f"{field_name} must be a non-empty string")
    return value


def _parse_utc(value: Any, field_name: str) -> datetime:
    text = _require_text(value, field_name)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttestationError(
            f"{field_name} is not a valid ISO-8601 timestamp: {text!r}") from exc
    if parsed.tzinfo is None:
        raise AttestationError(f"{field_name} must include a timezone: {text!r}")
    return parsed.astimezone(timezone.utc)


def _now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise AttestationError("now must be timezone-aware")
    return now.astimezone(timezone.utc)


def _signature_bytes(value: Any) -> bytes:
    text = _require_text(value, "signature")
    try:
        return bytes.fromhex(text)
    except ValueError as exc:
        raise AttestationError("signature must be hexadecimal") from exc


def _public_key_bytes(value: Any) -> bytes:
    text = _require_text(value, "public_key")
    if not _HEX64.fullmatch(text):
        raise AttestationError("public_key must be 32 bytes encoded as 64 hex")
    return bytes.fromhex(text)


def default_trust_anchor_path() -> Path:
    """The operator-provisioned anchor path.

    ``%PROGRAMDATA%\\Guardbound\\trust\\issuer.ed25519.json`` is a deployment
    convention, not a claim that the path currently exists or is protected. The
    loader still requires the caller to pin its SHA-256 independently.
    """
    root = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    return root / "Guardbound" / "trust" / "issuer.ed25519.json"


ANCHOR_PATH_ENV = "GUARDBOUND_TRUST_ANCHOR_PATH"
ANCHOR_SHA256_ENV = "GUARDBOUND_TRUST_ANCHOR_SHA256"
REVOKED_CAPABILITIES_ENV = "GUARDBOUND_REVOKED_CAPABILITIES"
REVOKED_KEYS_ENV = "GUARDBOUND_REVOKED_KEYS"
MAX_PRIVATE_KEY_BYTES = 4096


def _split_env_list(value: str | None) -> frozenset[str]:
    if value is None:
        return frozenset()
    return frozenset(
        item.strip() for item in value.split(",") if item.strip())


def load_anchor_from_environment(
    env: Mapping[str, str] | None = None,
    *,
    now: datetime | None = None,
    expected_issuer: str | None = None,
    expected_key_id: str | None = None,
) -> TrustAnchor:
    """Load the operator-pinned anchor from protected configuration.

    Both the path and the expected SHA-256 are mandatory. The digest must come
    from provisioning, never from the anchor file or the report being verified.
    """
    source = os.environ if env is None else env
    path = source.get(ANCHOR_PATH_ENV)
    digest = source.get(ANCHOR_SHA256_ENV)
    if not path or not digest:
        raise AttestationError(
            "the pinned trust anchor is not provisioned: "
            f"{ANCHOR_PATH_ENV} and {ANCHOR_SHA256_ENV} are required")
    return load_trust_anchor(
        path,
        expected_sha256=digest,
        expected_issuer=expected_issuer,
        expected_key_id=expected_key_id,
        now=now,
    )


def revocation_from_environment(
    env: Mapping[str, str] | None = None,
) -> tuple[frozenset[str], frozenset[str]]:
    """Revoked capability ids and issuer key ids from protected configuration."""
    source = os.environ if env is None else env
    return (
        _split_env_list(source.get(REVOKED_CAPABILITIES_ENV)),
        _split_env_list(source.get(REVOKED_KEYS_ENV)),
    )


def load_signing_key(
    path: str | Path, *, anchor: TrustAnchor,
) -> Ed25519PrivateKey:
    """Load a raw 32-byte Ed25519 seed owned by the service identity.

    The derived public key must equal the pinned anchor. A key/anchor mismatch is
    a provisioning error, not a fallback.
    """
    path = Path(path)
    if path.is_symlink():
        raise AttestationError("service signing key must not be a symbolic link")
    if not path.is_file():
        raise AttestationError(f"service signing key is missing: {path}")
    if path.stat().st_size > MAX_PRIVATE_KEY_BYTES:
        raise AttestationError("service signing key file is unreasonably large")
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise AttestationError(f"service signing key is unreadable: {path}") from exc
    if not _HEX64.fullmatch(text):
        raise AttestationError(
            "service signing key must be a 32-byte Ed25519 seed encoded as "
            "64 hexadecimal characters")
    try:
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(text))
    except ValueError as exc:
        raise AttestationError("service signing key is not a valid Ed25519 key") from exc
    derived = key.public_key().public_bytes_raw().hex()
    if not hmac.compare_digest(derived, anchor.public_key_hex):
        raise AttestationError(
            "service signing key does not match the pinned trust anchor")
    return key


@dataclass(frozen=True, slots=True)
class TrustAnchor:
    """A pinned Ed25519 issuer public key loaded from an anchor file."""

    schema_version: str
    issuer_identity: str
    key_id: str
    public_key: Ed25519PublicKey = field(repr=False, compare=False)
    public_key_hex: str
    anchor_sha256: str
    source_path: str
    not_before: str | None = None
    not_after: str | None = None

    def assert_valid_at(self, now: datetime | None = None) -> None:
        instant = _now(now)
        if self.not_before is not None and instant < _parse_utc(
                self.not_before, "anchor.not_before"):
            raise AttestationError("trust anchor is not yet valid")
        if self.not_after is not None and instant > _parse_utc(
                self.not_after, "anchor.not_after"):
            raise AttestationError("trust anchor has expired")


def load_trust_anchor(
    path: str | Path,
    *,
    expected_sha256: str,
    expected_key_id: str | None = None,
    expected_issuer: str | None = None,
    now: datetime | None = None,
) -> TrustAnchor:
    """Load and pin a trust anchor.

    ``expected_sha256`` is mandatory and must come from a protected
    provisioning record, not from the anchor file itself. The loader rejects a
    symlink, an oversized file, unknown fields, an unknown schema, a key-id
    mismatch, and an expired or not-yet-valid anchor.
    """
    if not isinstance(expected_sha256, str) or not _HEX64.fullmatch(
            expected_sha256):
        raise AttestationError(
            "expected_sha256 must be the 64-hex SHA-256 of the pinned anchor")
    path = Path(path)
    if path.is_symlink():
        raise AttestationError("trust anchor must not be a symbolic link")
    if not path.is_file():
        raise AttestationError(f"trust anchor is missing: {path}")
    if path.stat().st_size > MAX_ANCHOR_BYTES:
        raise AttestationError("trust anchor file is unreasonably large")
    raw = path.read_bytes()
    actual_sha = _sha256_bytes(raw)
    if not hmac.compare_digest(actual_sha, expected_sha256.lower()):
        raise AttestationError(
            "trust anchor SHA-256 does not match the pinned provisioning value")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AttestationError("trust anchor is not valid UTF-8 JSON") from exc
    if not isinstance(payload, Mapping):
        raise AttestationError("trust anchor must be a JSON object")
    allowed = {
        "schema_version", "issuer_identity", "key_id", "public_key",
        "not_before", "not_after",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise AttestationError(
            f"trust anchor has unknown field(s): {sorted(unknown)}")
    if payload.get("schema_version") != TRUST_ANCHOR_SCHEMA:
        raise AttestationError(
            f"unsupported trust-anchor schema: {payload.get('schema_version')!r}")
    issuer = _require_text(payload.get("issuer_identity"), "issuer_identity")
    key_id = _require_text(payload.get("key_id"), "key_id")
    if expected_issuer is not None and issuer != expected_issuer:
        raise AttestationError("trust anchor issuer does not match expectation")
    if expected_key_id is not None and key_id != expected_key_id:
        raise AttestationError("trust anchor key id does not match expectation")
    key_bytes = _public_key_bytes(payload.get("public_key"))
    public_key = Ed25519PublicKey.from_public_bytes(key_bytes)
    anchor = TrustAnchor(
        schema_version=TRUST_ANCHOR_SCHEMA,
        issuer_identity=issuer,
        key_id=key_id,
        public_key=public_key,
        public_key_hex=key_bytes.hex(),
        anchor_sha256=actual_sha,
        source_path=str(path),
        not_before=payload.get("not_before"),
        not_after=payload.get("not_after"),
    )
    anchor.assert_valid_at(now)
    return anchor


@dataclass(frozen=True, slots=True)
class ServiceCapability:
    """A signed, scoped, time-bounded capability issued by the service."""

    schema_version: str
    capability_id: str
    issuer_identity: str
    issuer_key_id: str
    subject_identity: str
    operation: str
    scope: str
    issued_at: str
    expires_at: str
    nonce: str
    signature: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "capability_id": self.capability_id,
            "issuer_identity": self.issuer_identity,
            "issuer_key_id": self.issuer_key_id,
            "subject_identity": self.subject_identity,
            "operation": self.operation,
            "scope": self.scope,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "nonce": self.nonce,
        }

    def canonical_payload(self) -> bytes:
        return _canonical(self.payload())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ServiceCapability":
        if not isinstance(value, Mapping):
            raise AttestationError("capability must be a JSON object")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(value) - allowed
        if unknown:
            raise AttestationError(
                f"capability has unknown field(s): {sorted(unknown)}")
        required = allowed - {"signature"}
        missing = [name for name in required if name not in value]
        if missing:
            raise AttestationError(
                f"capability is missing field(s): {sorted(missing)}")
        for name in required:
            _require_text(value.get(name), f"capability.{name}")
        signature = value.get("signature", "")
        if signature and not isinstance(signature, str):
            raise AttestationError("capability.signature must be a string")
        return cls(**{name: value[name] for name in allowed
                      if name in value})


def issue_capability(
    private_key: Ed25519PrivateKey,
    *,
    issuer_identity: str,
    issuer_key_id: str,
    subject_identity: str,
    operation: str,
    scope: str,
    issued_at: str,
    expires_at: str,
    capability_id: str | None = None,
    nonce: str | None = None,
) -> ServiceCapability:
    """Issue a capability with a caller-owned service private key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise AttestationError("private_key must be an Ed25519PrivateKey")
    capability = ServiceCapability(
        schema_version=CAPABILITY_SCHEMA,
        capability_id=capability_id or secrets.token_hex(16),
        issuer_identity=_require_text(issuer_identity, "issuer_identity"),
        issuer_key_id=_require_text(issuer_key_id, "issuer_key_id"),
        subject_identity=_require_text(subject_identity, "subject_identity"),
        operation=_require_text(operation, "operation"),
        scope=_require_text(scope, "scope"),
        issued_at=_require_text(issued_at, "issued_at"),
        expires_at=_require_text(expires_at, "expires_at"),
        nonce=nonce or secrets.token_hex(16),
    )
    signature = private_key.sign(capability.canonical_payload())
    return ServiceCapability(
        **{**capability.payload(), "signature": signature.hex()})


def verify_capability(
    capability: ServiceCapability | Mapping[str, Any],
    anchor: TrustAnchor,
    *,
    subject_identity: str,
    operation: str,
    scope: str,
    now: datetime | None = None,
    seen_nonces: MutableSet[str] | None = None,
    revoked_capability_ids: Iterable[str] = (),
    revoked_key_ids: Iterable[str] = (),
) -> ServiceCapability:
    """Verify a capability against the pinned anchor and the request context."""
    if not isinstance(capability, ServiceCapability):
        capability = ServiceCapability.from_dict(capability)
    if not isinstance(anchor, TrustAnchor):
        raise AttestationError("anchor must be a TrustAnchor")
    anchor.assert_valid_at(now)
    if capability.schema_version != CAPABILITY_SCHEMA:
        raise AttestationError(
            f"unsupported capability schema: {capability.schema_version!r}")
    for name in (
        "capability_id", "issuer_identity", "issuer_key_id", "subject_identity",
        "operation", "scope", "issued_at", "expires_at", "nonce", "signature",
    ):
        _require_text(getattr(capability, name), f"capability.{name}")
    if capability.issuer_identity != anchor.issuer_identity:
        raise AttestationError("capability issuer does not match the anchor")
    if capability.issuer_key_id != anchor.key_id:
        raise AttestationError("capability key id does not match the anchor")
    if capability.issuer_key_id in set(revoked_key_ids):
        raise AttestationError("capability issuer key is revoked")
    if capability.capability_id in set(revoked_capability_ids):
        raise AttestationError("capability is revoked")
    if capability.subject_identity != subject_identity:
        raise AttestationError("capability subject does not match the client")
    if capability.operation != operation:
        raise AttestationError("capability operation does not match the request")
    if capability.scope != scope:
        raise AttestationError("capability scope does not match the request")
    issued = _parse_utc(capability.issued_at, "capability.issued_at")
    expires = _parse_utc(capability.expires_at, "capability.expires_at")
    instant = _now(now)
    if issued > expires:
        raise AttestationError("capability issued_at is after expires_at")
    if instant < issued:
        raise AttestationError("capability is not yet valid")
    if instant > expires:
        raise AttestationError("capability has expired")
    try:
        anchor.public_key.verify(
            _signature_bytes(capability.signature),
            capability.canonical_payload(),
        )
    except (InvalidSignature, ValueError) as exc:
        raise AttestationError("capability signature is invalid") from exc
    if seen_nonces is not None:
        if capability.nonce in seen_nonces:
            raise AttestationError("capability nonce was already used")
        seen_nonces.add(capability.nonce)
    return capability


@dataclass(frozen=True, slots=True)
class ServiceUsageRecord:
    """A service-attested usage/evidence record linked to the previous record."""

    schema_version: str
    record_id: str
    capability_id: str
    service_identity: str
    client_identity: str
    operation: str
    timestamp: str
    request_id: str
    result: str
    previous_record_hash: str
    signature: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "record_id": self.record_id,
            "capability_id": self.capability_id,
            "service_identity": self.service_identity,
            "client_identity": self.client_identity,
            "operation": self.operation,
            "timestamp": self.timestamp,
            "request_id": self.request_id,
            "result": self.result,
            "previous_record_hash": self.previous_record_hash,
        }

    def canonical_payload(self) -> bytes:
        return _canonical(self.payload())

    def canonical_record(self) -> bytes:
        return _canonical({**self.payload(), "signature": self.signature})

    def record_hash(self) -> str:
        return _sha256_bytes(self.canonical_record())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ServiceUsageRecord":
        if not isinstance(value, Mapping):
            raise AttestationError("usage record must be a JSON object")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(value) - allowed
        if unknown:
            raise AttestationError(
                f"usage record has unknown field(s): {sorted(unknown)}")
        required = allowed - {"signature"}
        missing = [name for name in required if name not in value]
        if missing:
            raise AttestationError(
                f"usage record is missing field(s): {sorted(missing)}")
        for name in required:
            _require_text(value.get(name), f"usage.{name}")
        if value.get("previous_record_hash") != GENESIS_RECORD_HASH and not (
                isinstance(value.get("previous_record_hash"), str)
                and _HEX64.fullmatch(value["previous_record_hash"])):
            raise AttestationError(
                "usage.previous_record_hash must be a 64-hex hash or genesis")
        signature = value.get("signature", "")
        if signature and not isinstance(signature, str):
            raise AttestationError("usage.signature must be a string")
        return cls(**{name: value[name] for name in allowed if name in value})


def issue_usage_record(
    private_key: Ed25519PrivateKey,
    *,
    capability_id: str,
    service_identity: str,
    client_identity: str,
    operation: str,
    timestamp: str,
    request_id: str,
    result: str,
    previous_record_hash: str = GENESIS_RECORD_HASH,
    record_id: str | None = None,
) -> ServiceUsageRecord:
    """Issue a service-signed usage record; the caller owns the private key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise AttestationError("private_key must be an Ed25519PrivateKey")
    record = ServiceUsageRecord(
        schema_version=USAGE_SCHEMA,
        record_id=record_id or secrets.token_hex(16),
        capability_id=_require_text(capability_id, "capability_id"),
        service_identity=_require_text(service_identity, "service_identity"),
        client_identity=_require_text(client_identity, "client_identity"),
        operation=_require_text(operation, "operation"),
        timestamp=_require_text(timestamp, "timestamp"),
        request_id=_require_text(request_id, "request_id"),
        result=_require_text(result, "result"),
        previous_record_hash=_require_text(
            previous_record_hash, "previous_record_hash"),
    )
    signature = private_key.sign(record.canonical_payload())
    return ServiceUsageRecord(
        **{**record.payload(), "signature": signature.hex()})


def verify_usage_chain(
    records: Iterable[ServiceUsageRecord | Mapping[str, Any]],
    anchor: TrustAnchor,
    *,
    expected_service_identity: str,
    expected_client_identity: str | None = None,
    expected_capability_id: str | None = None,
    expected_head_hash: str | None = None,
    revoked_capability_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Verify a signed, hash-chained usage/evidence sequence.

    Detects modification, deletion, reordering, substitution, replay, and
    truncation (when ``expected_head_hash`` is supplied). The first record must
    link to ``GENESIS_RECORD_HASH``.
    """
    if not isinstance(anchor, TrustAnchor):
        raise AttestationError("anchor must be a TrustAnchor")
    anchor.assert_valid_at()
    revoked = set(revoked_capability_ids)
    previous_hash = GENESIS_RECORD_HASH
    previous_timestamp: datetime | None = None
    record_ids: set[str] = set()
    request_ids: set[str] = set()
    chain: list[ServiceUsageRecord] = []
    for index, raw in enumerate(records):
        record = (raw if isinstance(raw, ServiceUsageRecord)
                  else ServiceUsageRecord.from_dict(raw))
        if record.schema_version != USAGE_SCHEMA:
            raise AttestationError(
                f"record {index}: unsupported usage schema "
                f"{record.schema_version!r}")
        for name in (
            "record_id", "capability_id", "service_identity", "client_identity",
            "operation", "timestamp", "request_id", "result",
            "previous_record_hash", "signature",
        ):
            _require_text(getattr(record, name), f"usage.{name}")
        if record.service_identity != anchor.issuer_identity:
            raise AttestationError(
                f"record {index}: service identity does not match the anchor")
        if record.service_identity != expected_service_identity:
            raise AttestationError(
                f"record {index}: service identity does not match expectation")
        if expected_client_identity is not None and (
                record.client_identity != expected_client_identity):
            raise AttestationError(
                f"record {index}: client identity does not match expectation")
        if expected_capability_id is not None and (
                record.capability_id != expected_capability_id):
            raise AttestationError(
                f"record {index}: capability id does not match expectation")
        if record.capability_id in revoked:
            raise AttestationError(f"record {index}: capability is revoked")
        if record.record_id in record_ids:
            raise AttestationError(f"record {index}: duplicate record id")
        if record.request_id in request_ids:
            raise AttestationError(f"record {index}: duplicate request id")
        if record.previous_record_hash != previous_hash:
            raise AttestationError(
                f"record {index}: previous-record hash does not match the chain")
        timestamp = _parse_utc(record.timestamp, f"record {index}.timestamp")
        if previous_timestamp is not None and timestamp < previous_timestamp:
            raise AttestationError(f"record {index}: timestamp is out of order")
        try:
            anchor.public_key.verify(
                _signature_bytes(record.signature),
                record.canonical_payload(),
            )
        except (InvalidSignature, ValueError) as exc:
            raise AttestationError(
                f"record {index}: signature is invalid") from exc
        record_ids.add(record.record_id)
        request_ids.add(record.request_id)
        previous_timestamp = timestamp
        previous_hash = record.record_hash()
        chain.append(record)
    if expected_head_hash is not None:
        if not isinstance(expected_head_hash, str) or not _HEX64.fullmatch(
                expected_head_hash):
            raise AttestationError(
                "expected_head_hash must be a 64-hex record hash")
        if previous_hash != expected_head_hash:
            raise AttestationError(
                "usage chain head does not match the pinned expected head")
    return {
        "records": len(chain),
        "head": previous_hash,
        "record_ids": sorted(record_ids),
        "request_ids": sorted(request_ids),
    }
