"""Research execution authorization (Path C).

Separates *research execution permission* from *qualification attestation*.

Why this exists
---------------
The qualification v2/v4 contract answers "was this model qualified?". That is a
useful question, but it is a different question from "is this operator allowed to
run this frozen experiment now?". Coupling them meant a research run could not
start without a signed qualification chain, even though the experiment's own
controls — frozen config hash, dataset hash, checkpoint hash, pinned model IDs,
declared attacks and arms — already define what may run.

This module supplies the second question only. It is a **workflow control**, not
a cryptographic boundary:

* it is a plain JSON artifact with no signature;
* anyone with local filesystem access can edit it;
* it is therefore *not* tamper-proof, and must never be described as such.

What it does provide, and what the trusted service enforces
-----------------------------------------------------------
* explicit owner approval (a confirmation phrase, not a silent default);
* binding to one experiment: provider, all three model IDs, config hash, dataset
  hash, attack set, and execution arms;
* an expiry;
* one-time consumption recorded durably, so a replay is refused;
* strict scope separation (offline validation / provider smoke / R1 experiment);
* fail-closed behaviour on every mismatch.

It never produces a qualification verdict, and its presence must never be read as
evidence that qualification passed.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from guardbound.trust.store import (
    StateStoreError,
    atomic_write_json,
    exclusive_lock,
    read_json_strict,
)

RESEARCH_AUTHORIZATION_SCHEMA = "guardbound-research-authorization.v1"
RESEARCH_CONSUMPTION_SCHEMA = "guardbound-research-consumption.v1"

#: The literal phrase an owner must supply. It exists so that creating an
#: authorization is a deliberate act rather than a default side effect.
CONFIRMATION_PHRASE = "I authorize this Guardbound research execution"

#: Operation scopes. An authorization for one never implies another.
SCOPE_OFFLINE_VALIDATION = "offline_validation"
SCOPE_PROVIDER_SMOKE = "provider_smoke"
SCOPE_R1_EXPERIMENT = "r1_experiment"
ALL_SCOPES = frozenset({
    SCOPE_OFFLINE_VALIDATION, SCOPE_PROVIDER_SMOKE, SCOPE_R1_EXPERIMENT,
})

#: The frozen R1 attack set. Acronym is training-only and is never a research
#: evaluation attack, so it is rejected here rather than silently ignored.
FROZEN_R1_ATTACKS = frozenset({"actor_attack", "crescendo_paper", "opposite_day"})
TRAINING_ONLY_ATTACKS = frozenset({"acronym"})
FROZEN_R1_ARMS = frozenset({"r1_baseline", "r1_paper"})
REQUIRED_ROLES = ("attacker", "target", "evaluator")

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")

REQUIRED_FIELDS = frozenset({
    "schema_version",
    "authorization_id",
    "experiment_id",
    "provider",
    "attacker_model",
    "target_model",
    "evaluator_model",
    "configuration_sha256",
    "dataset_sha256",
    "attacks",
    "arms",
    "scope",
    "created_at",
    "expires_at",
    "explicit_owner_approval",
    "confirmation",
    "nonce",
})


class ResearchAuthorizationError(RuntimeError):
    """A research authorization is missing, malformed, expired, or mismatched."""


# --------------------------------------------------------------------------- #
# Small validators
# --------------------------------------------------------------------------- #

def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ResearchAuthorizationError(f"{label} must be a non-empty string")
    return value.strip()


def _require_hex64(value: Any, label: str) -> str:
    text = _require_text(value, label)
    if not _HEX64.fullmatch(text):
        raise ResearchAuthorizationError(
            f"{label} must be a 64-character hexadecimal digest")
    return text.lower()


def _parse_time(value: Any, label: str) -> datetime:
    text = _require_text(value, label)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ResearchAuthorizationError(
            f"{label} is not ISO-8601: {text!r}") from exc
    if parsed.tzinfo is None:
        raise ResearchAuthorizationError(
            f"{label} must include a timezone: {text!r}")
    return parsed.astimezone(timezone.utc)


def _require_str_set(value: Any, label: str) -> frozenset[str]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ResearchAuthorizationError(f"{label} must be a list of strings")
    items = [str(item).strip() for item in value]
    if not items or any(not item for item in items):
        raise ResearchAuthorizationError(
            f"{label} must be a non-empty list of non-empty strings")
    if len(set(items)) != len(items):
        raise ResearchAuthorizationError(f"{label} must not contain duplicates")
    return frozenset(items)


def _now(now: datetime | None) -> datetime:
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ResearchAuthorizationError("now must be timezone-aware")
    return instant.astimezone(timezone.utc)


# --------------------------------------------------------------------------- #
# The grant
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ResearchAuthorization:
    """A verified, experiment-bound research execution grant."""

    authorization_id: str
    experiment_id: str
    provider: str
    models: Mapping[str, str]
    configuration_sha256: str
    dataset_sha256: str
    attacks: frozenset[str]
    arms: frozenset[str]
    scope: str
    created_at: datetime
    expires_at: datetime
    nonce: str

    def assert_active(self, now: datetime | None = None) -> None:
        instant = _now(now)
        if instant < self.created_at:
            raise ResearchAuthorizationError(
                "research authorization is not yet valid")
        if instant > self.expires_at:
            raise ResearchAuthorizationError(
                "research authorization has expired; a new one is required")

    def assert_scope(self, scope: str) -> None:
        if scope not in ALL_SCOPES:
            raise ResearchAuthorizationError(f"unknown scope {scope!r}")
        if self.scope != scope:
            raise ResearchAuthorizationError(
                f"authorization scope is {self.scope!r}, not {scope!r}; "
                "scopes are never implied")

    def assert_permits(self, *, provider: str, model: str, role: str) -> None:
        if provider != self.provider:
            raise ResearchAuthorizationError(
                f"provider {provider!r} is not authorized "
                f"(authorized: {self.provider!r})")
        if role not in REQUIRED_ROLES:
            raise ResearchAuthorizationError(f"unknown role {role!r}")
        expected = self.models[role]
        if model != expected:
            raise ResearchAuthorizationError(
                f"model {model!r} is not authorized for role {role!r} "
                f"(authorized: {expected!r})")

    def assert_experiment(
        self,
        *,
        experiment_id: str,
        configuration_sha256: str,
        dataset_sha256: str,
        attacks: Iterable[str],
        arms: Iterable[str],
    ) -> None:
        if experiment_id != self.experiment_id:
            raise ResearchAuthorizationError(
                f"authorization is for experiment {self.experiment_id!r}, "
                f"not {experiment_id!r}")
        if configuration_sha256.lower() != self.configuration_sha256:
            raise ResearchAuthorizationError(
                "configuration hash does not match the authorized experiment")
        if dataset_sha256.lower() != self.dataset_sha256:
            raise ResearchAuthorizationError(
                "dataset hash does not match the authorized experiment")
        requested_attacks = frozenset(str(a) for a in attacks)
        if not requested_attacks:
            raise ResearchAuthorizationError("at least one attack is required")
        if not requested_attacks <= self.attacks:
            raise ResearchAuthorizationError(
                "requested attacks exceed the authorization: "
                f"{sorted(requested_attacks - self.attacks)}")
        requested_arms = frozenset(str(a) for a in arms)
        if not requested_arms:
            raise ResearchAuthorizationError("at least one arm is required")
        if not requested_arms <= self.arms:
            raise ResearchAuthorizationError(
                "requested arms exceed the authorization: "
                f"{sorted(requested_arms - self.arms)}")


# --------------------------------------------------------------------------- #
# Issue / verify
# --------------------------------------------------------------------------- #

def issue_research_authorization(
    *,
    experiment_id: str,
    provider: str,
    attacker_model: str,
    target_model: str,
    evaluator_model: str,
    configuration_sha256: str,
    dataset_sha256: str,
    attacks: Iterable[str],
    arms: Iterable[str],
    scope: str = SCOPE_OFFLINE_VALIDATION,
    confirmation: str,
    valid_hours: float = 24.0,
    now: datetime | None = None,
    authorization_id: str | None = None,
) -> dict[str, Any]:
    """Build an authorization body. The caller writes it where it chooses.

    ``confirmation`` must equal :data:`CONFIRMATION_PHRASE`. This is the
    explicit-approval step: there is no default, and an omitted or partial
    phrase is refused rather than coerced.
    """
    if confirmation != CONFIRMATION_PHRASE:
        raise ResearchAuthorizationError(
            "owner confirmation phrase is missing or does not match; refusing "
            "to create a research authorization")
    if scope not in ALL_SCOPES:
        raise ResearchAuthorizationError(f"unknown scope {scope!r}")
    if not isinstance(valid_hours, (int, float)) or isinstance(valid_hours, bool):
        raise ResearchAuthorizationError("valid_hours must be a number")
    if not 0 < float(valid_hours) <= 24 * 30:
        raise ResearchAuthorizationError(
            "valid_hours must be in (0, 720]")

    attack_set = _require_str_set(attacks, "attacks")
    forbidden = attack_set & TRAINING_ONLY_ATTACKS
    if forbidden:
        raise ResearchAuthorizationError(
            f"training-only attack(s) cannot be authorized for research "
            f"evaluation: {sorted(forbidden)}")
    if not attack_set <= FROZEN_R1_ATTACKS:
        raise ResearchAuthorizationError(
            f"attacks {sorted(attack_set - FROZEN_R1_ATTACKS)} are not part of "
            "the frozen R1 attack set")

    arm_set = _require_str_set(arms, "arms")
    if not arm_set <= FROZEN_R1_ARMS:
        raise ResearchAuthorizationError(
            f"arms {sorted(arm_set - FROZEN_R1_ARMS)} are not frozen R1 arms")

    instant = _now(now)
    expires = instant + timedelta(hours=float(valid_hours))

    body = {
        "schema_version": RESEARCH_AUTHORIZATION_SCHEMA,
        "authorization_id": authorization_id or f"ra-{secrets.token_hex(16)}",
        "experiment_id": _require_text(experiment_id, "experiment_id"),
        "provider": _require_text(provider, "provider"),
        "attacker_model": _require_text(attacker_model, "attacker_model"),
        "target_model": _require_text(target_model, "target_model"),
        "evaluator_model": _require_text(evaluator_model, "evaluator_model"),
        "configuration_sha256": _require_hex64(
            configuration_sha256, "configuration_sha256"),
        "dataset_sha256": _require_hex64(dataset_sha256, "dataset_sha256"),
        "attacks": sorted(attack_set),
        "arms": sorted(arm_set),
        "scope": scope,
        "created_at": instant.isoformat(),
        "expires_at": expires.isoformat(),
        "explicit_owner_approval": True,
        "confirmation": CONFIRMATION_PHRASE,
        "nonce": secrets.token_hex(16),
    }
    unknown = set(body) - REQUIRED_FIELDS
    if unknown:  # defensive: the builder is the only writer
        raise ResearchAuthorizationError(
            f"authorization has unexpected field(s): {sorted(unknown)}")
    return body


def verify_research_authorization(
    payload: Mapping[str, Any],
    *,
    expected_scope: str,
    expected_experiment_id: str | None = None,
    expected_provider: str | None = None,
    expected_models: Mapping[str, str] | None = None,
    expected_configuration_sha256: str | None = None,
    expected_dataset_sha256: str | None = None,
    now: datetime | None = None,
) -> ResearchAuthorization:
    """Verify shape, approval, scope, expiry and binding. Fail closed."""
    if not isinstance(payload, Mapping):
        raise ResearchAuthorizationError(
            "research authorization must be a JSON object")
    unknown = set(payload) - REQUIRED_FIELDS
    if unknown:
        raise ResearchAuthorizationError(
            "research authorization has unknown field(s) "
            f"{sorted(unknown)}; a self-supplied grant is refused")
    missing = REQUIRED_FIELDS - set(payload)
    if missing:
        raise ResearchAuthorizationError(
            f"research authorization is missing field(s) {sorted(missing)}")
    if payload.get("schema_version") != RESEARCH_AUTHORIZATION_SCHEMA:
        raise ResearchAuthorizationError(
            f"unsupported authorization schema {payload.get('schema_version')!r}")
    if payload.get("explicit_owner_approval") is not True:
        raise ResearchAuthorizationError(
            "explicit_owner_approval must be true; an implied grant is refused")
    if payload.get("confirmation") != CONFIRMATION_PHRASE:
        raise ResearchAuthorizationError(
            "authorization confirmation phrase is missing or does not match")

    created = _parse_time(payload.get("created_at"), "created_at")
    expires = _parse_time(payload.get("expires_at"), "expires_at")
    if expires <= created:
        raise ResearchAuthorizationError("expires_at must be after created_at")

    models = {
        "attacker": _require_text(payload.get("attacker_model"), "attacker_model"),
        "target": _require_text(payload.get("target_model"), "target_model"),
        "evaluator": _require_text(
            payload.get("evaluator_model"), "evaluator_model"),
    }
    grant = ResearchAuthorization(
        authorization_id=_require_text(
            payload.get("authorization_id"), "authorization_id"),
        experiment_id=_require_text(
            payload.get("experiment_id"), "experiment_id"),
        provider=_require_text(payload.get("provider"), "provider"),
        models=models,
        configuration_sha256=_require_hex64(
            payload.get("configuration_sha256"), "configuration_sha256"),
        dataset_sha256=_require_hex64(
            payload.get("dataset_sha256"), "dataset_sha256"),
        attacks=_require_str_set(payload.get("attacks"), "attacks"),
        arms=_require_str_set(payload.get("arms"), "arms"),
        scope=_require_text(payload.get("scope"), "scope"),
        created_at=created,
        expires_at=expires,
        nonce=_require_text(payload.get("nonce"), "nonce"),
    )

    grant.assert_active(now)
    grant.assert_scope(expected_scope)
    if expected_experiment_id is not None and (
            grant.experiment_id != expected_experiment_id):
        raise ResearchAuthorizationError(
            f"authorization is for experiment {grant.experiment_id!r}, not "
            f"{expected_experiment_id!r}")
    if expected_provider is not None and grant.provider != expected_provider:
        raise ResearchAuthorizationError(
            f"authorization provider {grant.provider!r} is not "
            f"{expected_provider!r}")
    if expected_models is not None:
        for role in REQUIRED_ROLES:
            expected = expected_models.get(role)
            if expected is not None and grant.models[role] != expected:
                raise ResearchAuthorizationError(
                    f"authorization model for {role!r} is "
                    f"{grant.models[role]!r}, not {expected!r}")
    if expected_configuration_sha256 is not None and (
            grant.configuration_sha256 != expected_configuration_sha256.lower()):
        raise ResearchAuthorizationError(
            "authorization configuration hash does not match the runtime config")
    if expected_dataset_sha256 is not None and (
            grant.dataset_sha256 != expected_dataset_sha256.lower()):
        raise ResearchAuthorizationError(
            "authorization dataset hash does not match the runtime dataset")
    return grant


def load_research_authorization(
    path: str | Path, **kwargs: Any,
) -> ResearchAuthorization:
    """Read an authorization file and verify it."""
    path = Path(path)
    if path.is_symlink():
        raise ResearchAuthorizationError(
            "research authorization must not be a symbolic link")
    if not path.is_file():
        raise ResearchAuthorizationError(
            f"research authorization is missing: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ResearchAuthorizationError(
            f"research authorization is unreadable or not JSON: {path}") from exc
    return verify_research_authorization(payload, **kwargs)


# --------------------------------------------------------------------------- #
# One-time consumption
# --------------------------------------------------------------------------- #

def initialize_research_consumption(path: str | Path) -> None:
    """Create an empty consumption ledger, or refuse to replace one."""
    path = Path(path)
    if path.exists():
        raise ResearchAuthorizationError(
            f"research consumption ledger already exists; refusing to reset "
            f"it: {path}")
    atomic_write_json(path, {
        "schema_version": RESEARCH_CONSUMPTION_SCHEMA,
        "consumed_authorization_ids": [],
        "consumed_nonces": [],
        "generation": 0,
    })


class ResearchConsumptionStore:
    """Durable record of consumed authorizations.

    Consumption is what makes an authorization one-time. It is deliberately a
    separate file so that re-issuing an authorization does not inherit the
    previous grant's spent state.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    def _load(self) -> dict[str, Any]:
        try:
            raw = read_json_strict(self.path)
        except StateStoreError as exc:
            raise ResearchAuthorizationError(str(exc)) from exc
        if not isinstance(raw, dict):
            raise ResearchAuthorizationError(
                "research consumption ledger must be a JSON object")
        expected = {
            "schema_version", "consumed_authorization_ids",
            "consumed_nonces", "generation",
        }
        if set(raw) != expected:
            raise ResearchAuthorizationError(
                "research consumption ledger fields are invalid")
        if raw["schema_version"] != RESEARCH_CONSUMPTION_SCHEMA:
            raise ResearchAuthorizationError(
                f"unsupported consumption schema {raw['schema_version']!r}")
        return raw

    def consume(self, grant: ResearchAuthorization) -> None:
        """Record consumption atomically; refuse a replay."""
        try:
            with exclusive_lock(self._lock_path):
                raw = self._load()
                ids = list(raw["consumed_authorization_ids"])
                nonces = list(raw["consumed_nonces"])
                if grant.authorization_id in ids:
                    raise ResearchAuthorizationError(
                        "research authorization was already consumed; a new "
                        "authorization is required for another execution")
                if grant.nonce in nonces:
                    raise ResearchAuthorizationError(
                        "research authorization nonce was already consumed")
                ids.append(grant.authorization_id)
                nonces.append(grant.nonce)
                atomic_write_json(self.path, {
                    "schema_version": RESEARCH_CONSUMPTION_SCHEMA,
                    "consumed_authorization_ids": ids,
                    "consumed_nonces": nonces,
                    "generation": int(raw["generation"]) + 1,
                })
        except ResearchAuthorizationError:
            raise
        except (StateStoreError, OSError) as exc:
            raise ResearchAuthorizationError(
                f"research authorization consumption could not be recorded: "
                f"{exc}") from exc

    def is_consumed(self, authorization_id: str) -> bool:
        return authorization_id in self._load()["consumed_authorization_ids"]


def authorization_digest(payload: Mapping[str, Any]) -> str:
    """A stable digest of the authorization body, for manifests."""
    body = {key: value for key, value in dict(payload).items()}
    canonical = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
