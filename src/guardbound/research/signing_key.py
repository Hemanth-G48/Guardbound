"""DPAPI-protected operator signing key for the minimal research path.

The gap this closes
-------------------
``guardbound.trust.attestation.load_signing_key`` requires a **raw hex seed** in
a file. That is the right primitive for a service whose key lives in a
protected service-owned location, but for a single operator it means an
Ed25519 seed sitting in plaintext on disk. Anyone who can read the file can
forge every capability, usage record and authorization under that anchor.

This module keeps the same key semantics and adds encryption at rest: the seed
is stored as a DPAPI blob (bound to the current Windows user), decrypted only in
memory, and verified to derive the pinned anchor's public key before use. A
mismatch is a provisioning error, never a fallback — the same invariant
``load_signing_key`` enforces.

Residual risk (stated, not hidden)
----------------------------------
DPAPI binds to the *user* identity. A hostile process running as the same user
can call ``CryptUnprotectData`` too. This protects against disk theft, backup
leakage, accidental commit and casual inspection; it does **not** protect
against a hostile process with the operator's own logon. That is precisely the
residual risk that motivates the full trusted-service architecture, and it is
disclosed in the Phase 144 report.
"""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation

SIGNING_KEY_DIR_ENV = "GUARDBOUND_OPERATOR_KEY_DIR"
_DEFAULT_KEY_NAME = "operator-signing-key.dpapi"
_SEED_BYTES = 32


class SigningKeyError(RuntimeError):
    """The operator signing key is missing, corrupt, or does not match the anchor."""


def _dpapi():
    from guardbound.trust import ipc

    ipc._windows()
    return ipc._protect, ipc._unprotect, ipc._restrict_to_owner


def signing_key_path(name: str = _DEFAULT_KEY_NAME) -> Path:
    configured = os.environ.get(SIGNING_KEY_DIR_ENV)
    if configured:
        return Path(configured) / name
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "Guardbound" / "operator" / name


def create_operator_signing_key(
    path: str | Path | None = None,
) -> tuple[Path, Ed25519PrivateKey]:
    """Generate, DPAPI-protect, and write a new operator seed.

    Refuses to overwrite an existing key: rotating the issuer is a deliberate
    operator decision that invalidates every artifact signed by the old one.
    """
    protect, _unprotect, restrict = _dpapi()
    target = Path(path) if path is not None else signing_key_path()
    if target.exists():
        raise SigningKeyError(
            f"an operator signing key already exists at {target}; rotation "
            "must be explicit because it invalidates prior evidence")
    seed = os.urandom(_SEED_BYTES)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(protect(seed))
    restrict(target)
    return target, Ed25519PrivateKey.from_private_bytes(seed)


def load_operator_signing_key(
    path: str | Path | None = None,
    *,
    anchor: attestation.TrustAnchor,
) -> Ed25519PrivateKey:
    """Decrypt the operator seed and verify it derives ``anchor``'s key."""
    target = Path(path) if path is not None else signing_key_path()
    if target.is_symlink():
        raise SigningKeyError("operator signing key must not be a symbolic link")
    if not target.is_file():
        raise SigningKeyError(f"operator signing key is missing: {target}")
    if target.stat().st_size == 0:
        raise SigningKeyError("operator signing key file is empty")
    _protect, unprotect, _restrict = _dpapi()
    try:
        seed = unprotect(target.read_bytes())
    except Exception as exc:
        raise SigningKeyError(
            "operator signing key could not be decrypted with this identity; "
            "it may have been protected under a different user") from exc
    if len(seed) != _SEED_BYTES:
        raise SigningKeyError(
            f"operator signing key must be a {_SEED_BYTES}-byte seed; got "
            f"{len(seed)} bytes")
    key = Ed25519PrivateKey.from_private_bytes(seed)
    derived = key.public_key().public_bytes_raw().hex()
    if derived != anchor.public_key_hex:
        raise SigningKeyError(
            "operator signing key does not match the pinned trust anchor")
    return key


def anchor_from_key(
    key: Ed25519PrivateKey, *, issuer_identity: str, key_id: str,
) -> dict:
    """The anchor body for a freshly created operator key."""
    if not isinstance(key, Ed25519PrivateKey):
        raise SigningKeyError("key must be an Ed25519PrivateKey")
    if not isinstance(issuer_identity, str) or not issuer_identity.strip():
        raise SigningKeyError("issuer_identity must be a non-empty string")
    if not isinstance(key_id, str) or not key_id.strip():
        raise SigningKeyError("key_id must be a non-empty string")
    return {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": issuer_identity,
        "key_id": key_id,
        "public_key": key.public_key().public_bytes_raw().hex(),
    }
