"""Phase 139 — pinned trust-anchor, capability, and signed-usage tests.

These are deterministic offline tests. They use ephemeral Ed25519 keys and
temporary anchor/evidence files only. No provider, qualification probe, attack,
or network operation is performed.

A passing test here means the *code contract* works. It does not prove that a
Windows service identity, protected anchor provisioning, or cross-identity
isolation exists in this deployment.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: E402
    Ed25519PrivateKey,
)

from guardbound.trust import attestation  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
ISSUED = (NOW - timedelta(hours=1)).isoformat()
EXPIRES = (NOW + timedelta(hours=1)).isoformat()


def _key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def _anchor_payload(
    key: Ed25519PrivateKey, *, issuer: str = "guardbound-svc",
    key_id: str = "issuer-2026-01",
) -> dict:
    return {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": issuer,
        "key_id": key_id,
        "public_key": key.public_key().public_bytes_raw().hex(),
    }


def _write_anchor(tmp_path: Path, payload: dict, name: str = "anchor.json"):
    path = tmp_path / name
    raw = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def _anchor(tmp_path: Path, key: Ed25519PrivateKey, **kwargs):
    payload = _anchor_payload(key, **kwargs)
    path, digest = _write_anchor(tmp_path, payload)
    return attestation.load_trust_anchor(
        path, expected_sha256=digest, expected_key_id=payload["key_id"],
        expected_issuer=payload["issuer_identity"], now=NOW)


def _capability(
    service_key: Ed25519PrivateKey,
    anchor: attestation.TrustAnchor,
    *,
    subject: str = "client-1",
    operation: str = "qualification:run",
    scope: str = "r1",
    issued_at: str = ISSUED,
    expires_at: str = EXPIRES,
    capability_id: str = "cap-1",
    nonce: str = "nonce-1",
):
    return attestation.issue_capability(
        service_key,
        issuer_identity=anchor.issuer_identity,
        issuer_key_id=anchor.key_id,
        subject_identity=subject,
        operation=operation,
        scope=scope,
        issued_at=issued_at,
        expires_at=expires_at,
        capability_id=capability_id,
        nonce=nonce,
    )


def _verify(capability, anchor, **overrides):
    kwargs = {
        "subject_identity": "client-1",
        "operation": "qualification:run",
        "scope": "r1",
        "now": NOW,
    }
    kwargs.update(overrides)
    return attestation.verify_capability(capability, anchor, **kwargs)


# --------------------------------------------------------------------------- #
# Trust anchor
# --------------------------------------------------------------------------- #

def test_pinned_anchor_loads_only_with_the_expected_digest(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    assert anchor.issuer_identity == "guardbound-svc"
    assert anchor.key_id == "issuer-2026-01"
    assert anchor.anchor_sha256
    assert anchor.public_key_hex == service.public_key().public_bytes_raw().hex()


def test_anchor_substitution_is_rejected_by_the_pinned_digest(tmp_path):
    first = _key()
    second = _key()
    payload = _anchor_payload(first)
    _path, first_digest = _write_anchor(tmp_path, payload, "first.json")
    attacker_payload = _anchor_payload(second, key_id="attacker-key")
    attacker_path, _attacker_digest = _write_anchor(
        tmp_path, attacker_payload, "attacker.json")
    with pytest.raises(attestation.AttestationError, match="SHA-256"):
        attestation.load_trust_anchor(
            attacker_path, expected_sha256=first_digest, now=NOW)


def test_anchor_with_unknown_schema_or_field_is_rejected(tmp_path):
    key = _key()
    payload = _anchor_payload(key)
    payload["schema_version"] = "guardbound-trust-anchor.v0"
    path, digest = _write_anchor(tmp_path, payload, "bad-schema.json")
    with pytest.raises(attestation.AttestationError, match="schema"):
        attestation.load_trust_anchor(path, expected_sha256=digest, now=NOW)

    payload = _anchor_payload(key)
    payload["extra"] = True
    path2, digest2 = _write_anchor(tmp_path, payload, "bad-field.json")
    with pytest.raises(attestation.AttestationError, match="unknown field"):
        attestation.load_trust_anchor(path2, expected_sha256=digest2, now=NOW)


def test_default_anchor_path_is_not_silently_trusted(monkeypatch, tmp_path):
    monkeypatch.setattr(
        attestation, "default_trust_anchor_path", lambda: tmp_path / "absent.json")
    path = attestation.default_trust_anchor_path()
    with pytest.raises(attestation.AttestationError, match="missing"):
        attestation.load_trust_anchor(path, expected_sha256="0" * 64, now=NOW)


# --------------------------------------------------------------------------- #
# Capabilities
# --------------------------------------------------------------------------- #

def test_service_signed_capability_is_accepted(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    cap = _capability(service, anchor)
    verified = _verify(cap, anchor, seen_nonces=set())
    assert verified.capability_id == "cap-1"


def test_attacker_keypair_capability_is_rejected(tmp_path):
    service = _key()
    attacker = _key()
    anchor = _anchor(tmp_path, service)
    forged = _capability(attacker, anchor)
    with pytest.raises(attestation.AttestationError, match="signature"):
        _verify(forged, anchor)


def test_wrong_issuer_or_key_id_is_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    cap = _capability(service, anchor)
    forged = dataclasses.replace(cap, issuer_identity="other-service")
    with pytest.raises(attestation.AttestationError, match="issuer"):
        _verify(forged, anchor)
    forged = dataclasses.replace(cap, issuer_key_id="other-key")
    with pytest.raises(attestation.AttestationError, match="key id"):
        _verify(forged, anchor)


def test_expired_not_yet_valid_and_unknown_schema_are_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    expired = _capability(
        service, anchor,
        issued_at=(NOW - timedelta(hours=2)).isoformat(),
        expires_at=(NOW - timedelta(hours=1)).isoformat())
    with pytest.raises(attestation.AttestationError, match="expired"):
        _verify(expired, anchor)
    future = _capability(
        service, anchor,
        issued_at=(NOW + timedelta(hours=1)).isoformat(),
        expires_at=(NOW + timedelta(hours=2)).isoformat())
    with pytest.raises(attestation.AttestationError, match="not yet valid"):
        _verify(future, anchor)
    cap = _capability(service, anchor)
    unknown = dataclasses.replace(cap, schema_version="unknown.v9")
    with pytest.raises(attestation.AttestationError, match="schema"):
        _verify(unknown, anchor)


def test_subject_operation_and_scope_are_bound(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    cap = _capability(service, anchor)
    with pytest.raises(attestation.AttestationError, match="subject"):
        _verify(cap, anchor, subject_identity="client-2")
    with pytest.raises(attestation.AttestationError, match="operation"):
        _verify(cap, anchor, operation="qualification:other")
    with pytest.raises(attestation.AttestationError, match="scope"):
        _verify(cap, anchor, scope="other")


def test_replayed_nonce_and_revoked_ids_are_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    cap = _capability(service, anchor)
    seen: set[str] = set()
    _verify(cap, anchor, seen_nonces=seen)
    with pytest.raises(attestation.AttestationError, match="nonce"):
        _verify(cap, anchor, seen_nonces=seen)
    with pytest.raises(attestation.AttestationError, match="revoked"):
        _verify(cap, anchor, revoked_capability_ids={"cap-1"})
    with pytest.raises(attestation.AttestationError, match="revoked"):
        _verify(cap, anchor, revoked_key_ids={"issuer-2026-01"})


def test_unsigned_or_unknown_capability_fields_are_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    cap = _capability(service, anchor)
    unsigned = dataclasses.replace(cap, signature="")
    with pytest.raises(attestation.AttestationError, match="signature"):
        _verify(unsigned, anchor)
    payload = cap.payload()
    payload["unexpected"] = True
    with pytest.raises(attestation.AttestationError, match="unknown field"):
        attestation.ServiceCapability.from_dict(payload)


# --------------------------------------------------------------------------- #
# Signed usage evidence
# --------------------------------------------------------------------------- #

def _chain(service, anchor, *, count=3):
    records = []
    previous = attestation.GENESIS_RECORD_HASH
    for index in range(count):
        record = attestation.issue_usage_record(
            service,
            capability_id="cap-1",
            service_identity=anchor.issuer_identity,
            client_identity="client-1",
            operation="qualification:run",
            timestamp=(NOW + timedelta(seconds=index)).isoformat(),
            request_id=f"req-{index}",
            result="ok",
            previous_record_hash=previous,
            record_id=f"record-{index}",
        )
        records.append(record)
        previous = record.record_hash()
    return records, previous


def _verify_chain(records, anchor, *, head=None, **overrides):
    kwargs = {
        "expected_service_identity": anchor.issuer_identity,
        "expected_client_identity": "client-1",
        "expected_capability_id": "cap-1",
    }
    kwargs.update(overrides)
    if head is not None:
        kwargs["expected_head_hash"] = head
    return attestation.verify_usage_chain(records, anchor, **kwargs)


def test_service_signed_usage_chain_is_accepted(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    records, head = _chain(service, anchor)
    result = _verify_chain(records, anchor, head=head)
    assert result["records"] == 3
    assert result["head"] == head


def test_usage_record_modification_is_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    records, head = _chain(service, anchor)
    tampered = list(records)
    tampered[1] = dataclasses.replace(tampered[1], result="tampered")
    with pytest.raises(attestation.AttestationError, match="signature"):
        _verify_chain(tampered, anchor, head=head)


def test_usage_deletion_reordering_and_truncation_are_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    records, head = _chain(service, anchor)
    with pytest.raises(attestation.AttestationError, match="previous-record"):
        _verify_chain([records[0], records[2]], anchor, head=head)
    with pytest.raises(attestation.AttestationError, match="previous-record"):
        _verify_chain([records[0], records[2], records[1]], anchor, head=head)
    with pytest.raises(attestation.AttestationError, match="head"):
        _verify_chain(records[:2], anchor, head=head)


def test_duplicate_request_id_is_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    records, _head = _chain(service, anchor, count=2)
    duplicate = dataclasses.replace(records[1], request_id=records[0].request_id)
    # Re-sign the duplicate so the only failure is the duplicate request id.
    service_signature = service.sign(duplicate.canonical_payload()).hex()
    duplicate = dataclasses.replace(duplicate, signature=service_signature)
    with pytest.raises(attestation.AttestationError, match="duplicate request"):
        _verify_chain([records[0], duplicate], anchor)


def test_usage_signed_by_attacker_is_rejected(tmp_path):
    service = _key()
    attacker = _key()
    anchor = _anchor(tmp_path, service)
    records, head = _chain(service, anchor)
    forged = list(records)
    forged[1] = attestation.issue_usage_record(
        attacker,
        capability_id="cap-1",
        service_identity=anchor.issuer_identity,
        client_identity="client-1",
        operation="qualification:run",
        timestamp=(NOW + timedelta(seconds=1)).isoformat(),
        request_id="req-1",
        result="forged",
        previous_record_hash=records[0].record_hash(),
        record_id="record-1",
    )
    with pytest.raises(attestation.AttestationError, match="signature"):
        _verify_chain(forged, anchor, head=head)


def test_wrong_service_identity_is_rejected(tmp_path):
    service = _key()
    anchor = _anchor(tmp_path, service)
    records, _head = _chain(service, anchor)
    forged = dataclasses.replace(records[0], service_identity="other-service")
    forged = dataclasses.replace(
        forged, signature=service.sign(forged.canonical_payload()).hex())
    with pytest.raises(attestation.AttestationError, match="service identity"):
        _verify_chain([forged], anchor)
