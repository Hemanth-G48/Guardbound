"""Explicit, signed, expiring experiment authorization.

Why this exists
---------------
The frozen R1 protocol must not be run because a process happened to start.
An operator states, in advance and in writing, exactly which experiment, arms,
attacks, models, call budget and spend ceiling are authorized. That artifact is
signed with the same pinned anchor key the qualification v4 gate already
verifies, so the run's authorization and its evidence share one trust root.

This module does **not** invent a cryptographic protocol. It composes the
existing ``guardbound.trust.attestation`` primitives:

* an Ed25519 signature over a canonical JSON body (``_canonical``), and
* the operator-pinned ``TrustAnchor`` loader for verification.

The signature is verified against an anchor supplied from protected
configuration. A public key carried inside the authorization is never trusted —
that is self-certification and is rejected structurally (unknown fields).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation

EXPERIMENT_AUTHORIZATION_SCHEMA = "guardbound-experiment-authorization.v1"
BUDGET_SCHEMA = "guardbound-experiment-budget.v1"
SIGNATURE_FIELD = "operator_signature"
#: 32-byte digests and 64-byte Ed25519 signatures are different widths; using
#: the digest pattern for a signature rejects every valid signature.
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX128 = re.compile(r"^[0-9a-fA-F]{128}$")

#: Every field an authorization must carry. Unknown fields are rejected so a
#: caller cannot smuggle a self-supplied verification key or an extra grant.
AUTHORIZATION_FIELDS = frozenset({
    "schema_version",
    "experiment_id",
    "authorized_provider",
    "authorized_models",
    "authorized_arms",
    "authorized_attacks",
    "maximum_api_calls",
    "maximum_spend",
    "authorization_expiry",
    "operator_identity",
    "authorization_timestamp",
    "issuer_identity",
    "issuer_key_id",
})


class AuthorizationError(RuntimeError):
    """An experiment authorization or budget invariant failed."""


# --------------------------------------------------------------------------- #
# Canonical form
# --------------------------------------------------------------------------- #

def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def canonical_authorization_bytes(payload: Mapping[str, Any]) -> bytes:
    """Canonical bytes of the authorization, excluding its signature."""
    body = {key: value for key, value in dict(payload).items()
            if key != SIGNATURE_FIELD}
    return _canonical(body)


def authorization_digest(payload: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical signed body; a stable authorization identity."""
    return hashlib.sha256(canonical_authorization_bytes(payload)).hexdigest()


def _parse_time(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise AuthorizationError(f"{label} must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuthorizationError(f"{label} is not ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None:
        raise AuthorizationError(f"{label} must carry a timezone: {value!r}")
    return parsed.astimezone(timezone.utc)


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AuthorizationError(f"{label} must be a non-empty string")
    return value.strip()


def _require_str_set(value: Any, label: str) -> frozenset[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise AuthorizationError(f"{label} must be a list of strings")
    items = list(value)
    if not items:
        raise AuthorizationError(f"{label} must not be empty")
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise AuthorizationError(f"{label} must contain non-empty strings")
    lowered = [item.strip() for item in items]
    if len(set(lowered)) != len(lowered):
        raise AuthorizationError(f"{label} must not contain duplicates")
    return frozenset(lowered)


def _require_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AuthorizationError(f"{label} must be a number")
    number = float(value)
    if number < 0 or number != number or number in (float("inf"), float("-inf")):
        raise AuthorizationError(f"{label} must be finite and non-negative")
    return number


# --------------------------------------------------------------------------- #
# Authorization
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ExperimentAuthorization:
    """A verified, operator-signed statement of what may run."""

    experiment_id: str
    provider: str
    models: frozenset[str]
    arms: frozenset[str]
    attacks: frozenset[str]
    maximum_api_calls: int
    maximum_spend: float
    expires_at: datetime
    operator_identity: str
    issued_at: datetime
    issuer_identity: str
    issuer_key_id: str
    digest: str

    def assert_active(self, now: datetime | None = None) -> None:
        instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if instant < self.issued_at:
            raise AuthorizationError(
                "experiment authorization is not yet valid")
        if instant > self.expires_at:
            raise AuthorizationError(
                "experiment authorization has expired; a new signed "
                "authorization is required")

    def assert_permits(
        self, *, provider: str, model: str, arm: str, attack: str,
    ) -> None:
        """Fail closed unless this exact provider/model/arm/attack is granted."""
        if provider != self.provider:
            raise AuthorizationError(
                f"provider {provider!r} is not authorized "
                f"(authorized: {sorted(self.models) and self.provider!r})")
        if model not in self.models:
            raise AuthorizationError(
                f"model {model!r} is not authorized for this experiment "
                f"(authorized: {sorted(self.models)})")
        if arm not in self.arms:
            raise AuthorizationError(
                f"arm {arm!r} is not authorized (authorized: {sorted(self.arms)})")
        if attack not in self.attacks:
            raise AuthorizationError(
                f"attack {attack!r} is not authorized "
                f"(authorized: {sorted(self.attacks)})")

    def assert_same_experiment(self, experiment_id: str) -> None:
        if experiment_id != self.experiment_id:
            raise AuthorizationError(
                f"evidence belongs to experiment {experiment_id!r}, not the "
                f"authorized experiment {self.experiment_id!r}")


def build_authorization_payload(
    *,
    experiment_id: str,
    authorized_provider: str,
    authorized_models: Iterable[str],
    authorized_arms: Iterable[str],
    authorized_attacks: Iterable[str],
    maximum_api_calls: int,
    maximum_spend: float,
    authorization_expiry: str,
    operator_identity: str,
    authorization_timestamp: str,
    issuer_identity: str,
    issuer_key_id: str,
) -> dict[str, Any]:
    """Assemble the unsigned authorization body with strict validation."""
    if isinstance(maximum_api_calls, bool) or not isinstance(maximum_api_calls, int):
        raise AuthorizationError("maximum_api_calls must be an integer")
    if maximum_api_calls <= 0:
        raise AuthorizationError("maximum_api_calls must be positive")
    issued = _parse_time(authorization_timestamp, "authorization_timestamp")
    expires = _parse_time(authorization_expiry, "authorization_expiry")
    if expires <= issued:
        raise AuthorizationError(
            "authorization_expiry must be after authorization_timestamp")
    payload = {
        "schema_version": EXPERIMENT_AUTHORIZATION_SCHEMA,
        "experiment_id": _require_text(experiment_id, "experiment_id"),
        "authorized_provider": _require_text(
            authorized_provider, "authorized_provider"),
        "authorized_models": sorted(
            _require_str_set(authorized_models, "authorized_models")),
        "authorized_arms": sorted(
            _require_str_set(authorized_arms, "authorized_arms")),
        "authorized_attacks": sorted(
            _require_str_set(authorized_attacks, "authorized_attacks")),
        "maximum_api_calls": maximum_api_calls,
        "maximum_spend": _require_number(maximum_spend, "maximum_spend"),
        "authorization_expiry": expires.isoformat(),
        "operator_identity": _require_text(
            operator_identity, "operator_identity"),
        "authorization_timestamp": issued.isoformat(),
        "issuer_identity": _require_text(issuer_identity, "issuer_identity"),
        "issuer_key_id": _require_text(issuer_key_id, "issuer_key_id"),
    }
    unknown = set(payload) - AUTHORIZATION_FIELDS
    if unknown:  # defensive: the builder below is the only writer
        raise AuthorizationError(
            f"authorization has unexpected field(s): {sorted(unknown)}")
    return payload


def issue_experiment_authorization(
    private_key: Ed25519PrivateKey, **kwargs: Any,
) -> dict[str, Any]:
    """Sign an authorization with the operator's pinned Ed25519 key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise AuthorizationError("private_key must be an Ed25519PrivateKey")
    payload = build_authorization_payload(**kwargs)
    signature = private_key.sign(canonical_authorization_bytes(payload))
    return {**payload, SIGNATURE_FIELD: signature.hex()}


def _validate_shape(payload: Mapping[str, Any]) -> None:
    if not isinstance(payload, Mapping):
        raise AuthorizationError("experiment authorization must be a JSON object")
    unknown = set(payload) - (AUTHORIZATION_FIELDS | {SIGNATURE_FIELD})
    if unknown:
        raise AuthorizationError(
            "experiment authorization has unknown field(s) "
            f"{sorted(unknown)}; a self-supplied key or extra grant is refused")
    missing = AUTHORIZATION_FIELDS - set(payload)
    if missing:
        raise AuthorizationError(
            f"experiment authorization is missing field(s) {sorted(missing)}")
    if payload.get("schema_version") != EXPERIMENT_AUTHORIZATION_SCHEMA:
        raise AuthorizationError(
            "unsupported experiment authorization schema "
            f"{payload.get('schema_version')!r}")


def verify_experiment_authorization(
    payload: Mapping[str, Any],
    anchor: attestation.TrustAnchor,
    *,
    now: datetime | None = None,
    expected_experiment_id: str | None = None,
    revoked_key_ids: Iterable[str] = (),
) -> ExperimentAuthorization:
    """Verify signature, issuer binding, expiry and shape; return the grant."""
    _validate_shape(payload)
    if not isinstance(anchor, attestation.TrustAnchor):
        raise AuthorizationError("anchor must be a TrustAnchor")

    signature_text = payload.get(SIGNATURE_FIELD)
    if not isinstance(signature_text, str) or not _HEX128.fullmatch(signature_text):
        raise AuthorizationError(
            "experiment authorization has no valid operator signature")
    issuer = _require_text(payload["issuer_identity"], "issuer_identity")
    key_id = _require_text(payload["issuer_key_id"], "issuer_key_id")
    if issuer != anchor.issuer_identity:
        raise AuthorizationError(
            "authorization issuer does not match the pinned anchor")
    if key_id != anchor.key_id:
        raise AuthorizationError(
            "authorization key id does not match the pinned anchor")
    if key_id in set(revoked_key_ids):
        raise AuthorizationError("authorization issuer key is revoked")

    try:
        anchor.public_key.verify(
            bytes.fromhex(signature_text),
            canonical_authorization_bytes(payload),
        )
    except (InvalidSignature, ValueError) as exc:
        raise AuthorizationError(
            "experiment authorization signature is invalid") from exc

    issued = _parse_time(
        payload["authorization_timestamp"], "authorization_timestamp")
    expires = _parse_time(payload["authorization_expiry"], "authorization_expiry")
    if expires <= issued:
        raise AuthorizationError(
            "authorization_expiry must be after authorization_timestamp")

    calls = payload["maximum_api_calls"]
    if isinstance(calls, bool) or not isinstance(calls, int) or calls <= 0:
        raise AuthorizationError("maximum_api_calls must be a positive integer")

    experiment_id = _require_text(payload["experiment_id"], "experiment_id")
    if (expected_experiment_id is not None
            and experiment_id != expected_experiment_id):
        raise AuthorizationError(
            f"authorization is for experiment {experiment_id!r}, not "
            f"{expected_experiment_id!r}")

    grant = ExperimentAuthorization(
        experiment_id=experiment_id,
        provider=_require_text(
            payload["authorized_provider"], "authorized_provider"),
        models=_require_str_set(payload["authorized_models"], "authorized_models"),
        arms=_require_str_set(payload["authorized_arms"], "authorized_arms"),
        attacks=_require_str_set(payload["authorized_attacks"], "authorized_attacks"),
        maximum_api_calls=calls,
        maximum_spend=_require_number(payload["maximum_spend"], "maximum_spend"),
        expires_at=expires,
        operator_identity=_require_text(
            payload["operator_identity"], "operator_identity"),
        issued_at=issued,
        issuer_identity=issuer,
        issuer_key_id=key_id,
        digest=authorization_digest(payload),
    )
    grant.assert_active(now)
    return grant


def load_experiment_authorization(
    path: str | Path,
    anchor: attestation.TrustAnchor,
    **kwargs: Any,
) -> ExperimentAuthorization:
    """Read an authorization file and verify it."""
    path = Path(path)
    if path.is_symlink():
        raise AuthorizationError("authorization file must not be a symbolic link")
    if not path.is_file():
        raise AuthorizationError(f"experiment authorization is missing: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthorizationError(
            f"experiment authorization is unreadable or not JSON: {path}") from exc
    return verify_experiment_authorization(payload, anchor, **kwargs)


# --------------------------------------------------------------------------- #
# Durable budget
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ExperimentBudget:
    """Durable consumption counters for one authorization digest."""

    authorization_digest: str
    calls_consumed: int
    spend_consumed: float
    generation: int


def initialize_budget(path: str | Path, digest: str) -> None:
    """Create the budget file for one authorization digest, or refuse."""
    from guardbound.trust.store import atomic_write_json

    if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
        raise AuthorizationError("authorization digest must be 64 hex characters")
    path = Path(path)
    if path.exists():
        raise AuthorizationError(
            f"a budget already exists at {path}; refusing to reset it. A "
            "restart must not restore spent calls.")
    atomic_write_json(path, {
        "schema_version": BUDGET_SCHEMA,
        "authorization_digest": digest.lower(),
        "calls_consumed": 0,
        "spend_consumed": 0.0,
        "generation": 0,
    })


class BudgetStore:
    """Atomic read/modify/write budget that survives process restarts.

    The budget is keyed to the authorization digest, so a *different*
    authorization (a re-issued grant) starts from its own zero — while the same
    authorization can never be reset by restarting the process.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    def load(self) -> ExperimentBudget:
        from guardbound.trust.store import StateStoreError, read_json_strict

        try:
            raw = read_json_strict(self.path)
        except StateStoreError as exc:
            raise AuthorizationError(str(exc)) from exc
        if not isinstance(raw, dict):
            raise AuthorizationError("budget must be a JSON object")
        expected = {
            "schema_version", "authorization_digest", "calls_consumed",
            "spend_consumed", "generation",
        }
        if set(raw) != expected:
            raise AuthorizationError(
                "budget fields are invalid "
                f"(missing={sorted(expected - set(raw))}, "
                f"unknown={sorted(set(raw) - expected)})")
        if raw["schema_version"] != BUDGET_SCHEMA:
            raise AuthorizationError(
                f"unsupported budget schema {raw['schema_version']!r}")
        calls = raw["calls_consumed"]
        if isinstance(calls, bool) or not isinstance(calls, int) or calls < 0:
            raise AuthorizationError("budget calls_consumed is invalid")
        return ExperimentBudget(
            authorization_digest=_require_text(
                raw["authorization_digest"], "authorization_digest"),
            calls_consumed=calls,
            spend_consumed=_require_number(
                raw["spend_consumed"], "spend_consumed"),
            generation=int(raw["generation"]),
        )

    def consume(
        self, grant: ExperimentAuthorization, *,
        estimated_cost: float = 0.0,
    ) -> ExperimentBudget:
        """Reserve one call (and its projected cost) or raise."""
        from guardbound.trust.store import (
            StateStoreError,
            atomic_write_json,
            exclusive_lock,
        )

        cost = _require_number(estimated_cost, "estimated_cost")
        with exclusive_lock(self._lock_path):
            current = self.load()
            if current.authorization_digest != grant.digest:
                raise AuthorizationError(
                    "budget belongs to a different experiment authorization; "
                    "spent calls may not be carried across authorizations")
            if current.calls_consumed + 1 > grant.maximum_api_calls:
                raise AuthorizationError(
                    "authorized call budget is exhausted "
                    f"({current.calls_consumed}/{grant.maximum_api_calls})")
            projected = round(current.spend_consumed + cost, 8)
            if projected > grant.maximum_spend + 1e-9:
                raise AuthorizationError(
                    "authorized spend ceiling would be exceeded "
                    f"(${projected:.6f} > ${grant.maximum_spend:.6f})")
            updated = {
                "schema_version": BUDGET_SCHEMA,
                "authorization_digest": current.authorization_digest,
                "calls_consumed": current.calls_consumed + 1,
                "spend_consumed": projected,
                "generation": current.generation + 1,
            }
            try:
                atomic_write_json(self.path, updated)
            except StateStoreError as exc:
                raise AuthorizationError(str(exc)) from exc
            return ExperimentBudget(
                authorization_digest=current.authorization_digest,
                calls_consumed=updated["calls_consumed"],
                spend_consumed=projected,
                generation=updated["generation"],
            )
