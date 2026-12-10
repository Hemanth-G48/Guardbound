"""Phase 144: DPAPI-protected operator signing key. Offline only.

These tests exercise a real Windows DPAPI protect/unprotect cycle for the
current user. They do not create a service account and do not demonstrate
denial for a foreign identity — see the report's residual-risk section.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guardbound.research.signing_key import (
    SigningKeyError,
    anchor_from_key,
    create_operator_signing_key,
    load_operator_signing_key,
)
from guardbound.trust import attestation


def _anchor_for(key, tmp_path: Path, *, issuer="phase144-op", key_id="k1"):
    body = anchor_from_key(key, issuer_identity=issuer, key_id=key_id)
    path = tmp_path / "anchor.json"
    raw = json.dumps(body, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    import hashlib

    return attestation.load_trust_anchor(
        path, expected_sha256=hashlib.sha256(raw).hexdigest())


def test_key_is_encrypted_at_rest(tmp_path):
    path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    raw = path.read_bytes()
    assert key.private_bytes_raw() not in raw
    assert len(path.read_bytes()) > 32  # DPAPI envelope, not a bare seed


def test_key_loads_and_matches_its_anchor(tmp_path):
    path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    anchor = _anchor_for(key, tmp_path)
    loaded = load_operator_signing_key(path, anchor=anchor)
    assert loaded.public_key().public_bytes_raw() == (
        key.public_key().public_bytes_raw())


def test_key_mismatch_with_anchor_is_rejected(tmp_path):
    path_a, key_a = create_operator_signing_key(tmp_path / "a.dpapi")
    _path_b, key_b = create_operator_signing_key(tmp_path / "b.dpapi")
    anchor_b = _anchor_for(key_b, tmp_path, key_id="k2")
    with pytest.raises(SigningKeyError, match="does not match the pinned"):
        load_operator_signing_key(path_a, anchor=anchor_b)


def test_missing_key_fails_closed(tmp_path):
    path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    anchor = _anchor_for(key, tmp_path)
    with pytest.raises(SigningKeyError, match="missing"):
        load_operator_signing_key(tmp_path / "absent.dpapi", anchor=anchor)


def test_creation_refuses_to_rotate_implicitly(tmp_path):
    create_operator_signing_key(tmp_path / "k.dpapi")
    with pytest.raises(SigningKeyError, match="already exists"):
        create_operator_signing_key(tmp_path / "k.dpapi")


def test_corrupt_blob_is_rejected(tmp_path):
    path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    anchor = _anchor_for(key, tmp_path)
    path.write_bytes(b"not-a-dpapi-blob")
    with pytest.raises(SigningKeyError, match="could not be decrypted"):
        load_operator_signing_key(path, anchor=anchor)


def test_key_can_sign_and_the_anchor_verifies(tmp_path):
    path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    anchor = _anchor_for(key, tmp_path)
    loaded = load_operator_signing_key(path, anchor=anchor)
    signature = loaded.sign(b"phase144")
    anchor.public_key.verify(signature, b"phase144")


def test_anchor_from_key_rejects_empty_identity(tmp_path):
    _path, key = create_operator_signing_key(tmp_path / "k.dpapi")
    with pytest.raises(SigningKeyError, match="issuer_identity"):
        anchor_from_key(key, issuer_identity="", key_id="k1")
