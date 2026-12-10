"""Qualification v2 evidence production.

This module turns an assembled qualification report plus its in-memory usage
ledger into the signed, chain-bearing evidence the **existing** v4 gate already
requires. It does not re-implement the gate, and it does not invent a schema:
every field name and shape here is taken from
:mod:`guardbound.trust.qualification_provenance`.

Two rules are enforced structurally, not by convention
-----------------------------------------------------
1. **No synthetic qualification.** A report produced under ``offline_mock`` can
   never receive v2 provenance. The gate rejects mock transports anyway, but the
   producer refuses first so a synthetic run cannot even produce a report that
   looks gate-eligible.
2. **No manufactured PASS.** ``probe_evidence`` is derived from the probe
   records and statuses that actually ran. If any mandatory probe is absent or
   failed, provenance is *detached* and the report says so, rather than being
   signed as if it had passed.

Everything cryptographic is delegated to
:mod:`guardbound.trust.attestation` and
:mod:`guardbound.trust.qualification_provenance`.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation
from guardbound.trust import qualification_provenance as qv2

#: Probes that must produce real provider evidence, and probes that are local.
PROVIDER_PROBES = qv2.PROVIDER_REQUIRED_PROBES
LOCAL_PROBES = qv2.LOCAL_PROBES

#: Fields this module adds to a report. Anything else is left untouched.
V2_FIELDS = (
    "issuer_identity",
    "issuer_key_id",
    "service_identity",
    "client_identity",
    "capability_id",
    "capability",
    "issued_at",
    "expires_at",
    "qualification_policy_version",
    "model_identity",
    "probe_evidence",
    "usage_chain_head",
    qv2.REPORT_SIGNATURE_FIELD,
)


class QualificationEvidenceError(RuntimeError):
    """v2 evidence could not be produced truthfully."""


@dataclass(frozen=True)
class AttestationIdentity:
    """The operator identity that signs qualification evidence."""

    private_key: Ed25519PrivateKey
    issuer_identity: str
    key_id: str
    client_identity: str
    validity_hours: float = 24.0

    def __post_init__(self) -> None:
        if not isinstance(self.private_key, Ed25519PrivateKey):
            raise QualificationEvidenceError(
                "private_key must be an Ed25519PrivateKey")
        for name in ("issuer_identity", "key_id", "client_identity"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise QualificationEvidenceError(f"{name} must be non-empty")
        if self.validity_hours <= 0:
            raise QualificationEvidenceError("validity_hours must be positive")

    @classmethod
    def from_anchor(
        cls,
        anchor: attestation.TrustAnchor,
        private_key: Ed25519PrivateKey,
        *,
        client_identity: str,
        validity_hours: float = 24.0,
    ) -> "AttestationIdentity":
        """Bind to a pinned anchor; the derived key must match it."""
        derived = private_key.public_key().public_bytes_raw().hex()
        if derived != anchor.public_key_hex:
            raise QualificationEvidenceError(
                "signing key does not match the pinned trust anchor")
        return cls(
            private_key=private_key,
            issuer_identity=anchor.issuer_identity,
            key_id=anchor.key_id,
            client_identity=client_identity,
            validity_hours=validity_hours,
        )


# --------------------------------------------------------------------------- #
# Usage rows
# --------------------------------------------------------------------------- #

def _record_request_id(record: Any, index: int) -> str:
    """A provider id when one exists, else a stable, clearly-labelled local id.

    A synthesized id is never presented as a provider identifier: the ``local-``
    prefix says exactly what it is.
    """
    existing = getattr(record, "request_id", None)
    if isinstance(existing, str) and existing.strip():
        return existing.strip()
    return f"local-call-{index:05d}"


def build_usage_v2_rows(
    records: Sequence[Any],
    *,
    identity: AttestationIdentity,
    capability_id: str,
    run_id: str,
    arm: str,
    operation: str = qv2.QUALIFICATION_CAPABILITY_OPERATION,
) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    """Sign every ledger record into the v2 sidecar row shape.

    Returns ``(rows, chain_head, totals)`` where ``totals`` is computed from the
    rows themselves so the report cannot disagree with its sidecar.
    """
    signer = UsageChainSigner(
        identity=identity, capability_id=capability_id, run_id=run_id,
        arm=arm, operation=operation)
    rows = signer.sign(records)
    return rows, signer.head, signer.totals()


class UsageChainSigner:
    """Incremental signer for a run-scoped v2 usage chain.

    The producer flushes usage after each probe group, so the chain is extended
    rather than rebuilt. Holding ``head`` and ``index`` here means an early
    flush cannot be re-signed differently by a later one, and a duplicate
    request id is caught across the whole chain rather than per batch.
    """

    def __init__(
        self,
        *,
        identity: AttestationIdentity,
        capability_id: str,
        run_id: str,
        arm: str,
        operation: str = qv2.QUALIFICATION_CAPABILITY_OPERATION,
    ) -> None:
        if not isinstance(capability_id, str) or not capability_id.strip():
            raise QualificationEvidenceError("capability_id is required")
        self.identity = identity
        self.capability_id = capability_id
        self.run_id = run_id
        self.arm = arm
        self.operation = operation
        self.head = attestation.GENESIS_RECORD_HASH
        self.index = 0
        self._seen: set[str] = set()
        self._rows: list[dict[str, Any]] = []

    def sign(self, records: Iterable[Any]) -> list[dict[str, Any]]:
        """Sign the next records and return only the newly-created rows."""
        emitted: list[dict[str, Any]] = []
        for record in records:
            emitted.append(self._sign_one(record))
        return emitted

    def _sign_one(self, record: Any) -> dict[str, Any]:
        index = self.index
        request_id = _record_request_id(record, index)
        if request_id in self._seen:
            raise QualificationEvidenceError(
                f"duplicate provider request id {request_id!r}; the chain "
                "cannot represent two calls as one")
        self._seen.add(request_id)

        timestamp = str(getattr(record, "timestamp", "") or "")
        if not timestamp:
            raise QualificationEvidenceError(
                f"usage row {index} has no timestamp; the record is malformed")
        outcome = str(getattr(record, "outcome", "") or "ok")

        signed = attestation.issue_usage_record(
            self.identity.private_key,
            capability_id=self.capability_id,
            service_identity=self.identity.issuer_identity,
            client_identity=self.identity.client_identity,
            operation=self.operation,
            timestamp=timestamp,
            request_id=request_id,
            result=outcome,
            previous_record_hash=self.head,
            record_id=f"{self.run_id}-usage-{index:05d}",
        )
        self.head = signed.record_hash()
        self.index = index + 1

        raw_cost = getattr(record, "estimated_cost_usd", None)
        # ``build_usage_v2_row`` coerces the estimate with ``float()``, so an
        # unpriced call cannot be passed through it directly. Pass a placeholder
        # and restore ``None``: an unknown cost must never become an exact zero.
        row = qv2.build_usage_v2_row(
            signed,
            run_id=self.run_id,
            arm=self.arm,
            provider=str(getattr(record, "provider", "") or "unknown"),
            model=str(getattr(record, "model", "") or "unknown"),
            role=str(getattr(record, "role", "") or "unassigned"),
            input_tokens=int(getattr(record, "input_tokens", 0) or 0),
            cached_tokens=int(getattr(record, "cached_tokens", 0) or 0),
            output_tokens=int(getattr(record, "output_tokens", 0) or 0),
            total_tokens=int(getattr(record, "total_tokens", 0) or 0),
            duration_s=float(getattr(record, "duration_s", 0.0) or 0.0),
            estimated_cost_usd=(0.0 if raw_cost is None else float(raw_cost)),
            finish_reason=getattr(record, "finish_reason", None),
            refusal=bool(getattr(record, "refusal", False)),
            outcome=outcome,
            transport="provider",
        )
        row["estimated_cost_usd"] = (
            None if raw_cost is None else float(raw_cost))
        row["cost_basis"] = str(
            getattr(record, "cost_basis", "") or "unavailable")
        row["usage_available"] = bool(
            getattr(record, "usage_available", True))
        self._rows.append(row)
        return row

    def totals(self) -> dict[str, Any]:
        """Totals over the whole chain. Unpriced calls are disclosed, not zeroed."""
        unpriced = sum(
            1 for row in self._rows if row["estimated_cost_usd"] is None)
        return {
            "calls": len(self._rows),
            "input_tokens": sum(int(r["input_tokens"]) for r in self._rows),
            "cached_tokens": sum(int(r["cached_tokens"]) for r in self._rows),
            "output_tokens": sum(int(r["output_tokens"]) for r in self._rows),
            "total_tokens": sum(int(r["total_tokens"]) for r in self._rows),
            # Only priced rows contribute; the count of unpriced calls travels
            # alongside so a partial sum is never mistaken for an exact total.
            "estimated_cost_usd": round(sum(
                float(r["estimated_cost_usd"]) for r in self._rows
                if r["estimated_cost_usd"] is not None), 8),
            "unpriced_calls": unpriced,
            "cost_basis": "exact" if unpriced == 0 else "partial_unpriced",
        }

    @property
    def rows(self) -> list[dict[str, Any]]:
        """Every row signed so far, in chain order."""
        return list(self._rows)


# --------------------------------------------------------------------------- #
# Probe evidence
# --------------------------------------------------------------------------- #

def _fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"),
                   default=str).encode("utf-8")
    ).hexdigest()


#: Keys a probe record may carry that mark it as non-production evidence. These
#: are reserved: a real probe collector has no reason to emit them, so rejecting
#: them cannot change authentic provider behaviour.
RESERVED_SYNTHETIC_MARKERS = (
    "synthetic",
    "synthetic_fixture",
    "fabricated",
    "is_synthetic",
    "fixture",
    "test_only",
)

#: Values that mark a record or report as non-production.
RESERVED_SYNTHETIC_TOKENS = ("synthetic", "fabricated", "offline mock", "harness validation")


def _find_synthetic_marker(value: Any, *, path: str = "") -> str | None:
    """Return the first reserved synthetic marker found anywhere in ``value``."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            name = str(key).lower()
            if name in RESERVED_SYNTHETIC_MARKERS:
                return f"{path}.{key}" if path else str(key)
            found = _find_synthetic_marker(item, path=f"{path}.{key}" if path else str(key))
            if found is not None:
                return found
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found = _find_synthetic_marker(item, path=f"{path}[{index}]")
            if found is not None:
                return found
    return None


def build_probe_evidence(
    probes: Mapping[str, Any],
    statuses: Mapping[str, Any],
    *,
    offline_mock: bool,
) -> dict[str, dict[str, Any]]:
    """Derive ``probe_evidence`` from what actually ran.

    Refuses synthetic/production conflation and refuses to describe a probe as
    ``PASS`` when its recorded status is not ``PASS``.
    """
    if offline_mock:
        raise QualificationEvidenceError(
            "offline-mock qualification is harness validation only; it must "
            "never produce gate-eligible v2 evidence")
    evidence: dict[str, dict[str, Any]] = {}
    for name in sorted(qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES):
        status = statuses.get(name)
        if not isinstance(status, Mapping):
            raise QualificationEvidenceError(
                f"mandatory probe {name!r} has no recorded status")
        if status.get("status") != "PASS":
            raise QualificationEvidenceError(
                f"mandatory probe {name!r} status is "
                f"{status.get('status')!r}, not 'PASS'")
        record = probes.get(name)
        if record is None:
            raise QualificationEvidenceError(
                f"mandatory probe {name!r} passed but has no probe record to "
                "cite")
        marker = _find_synthetic_marker(record)
        if marker is not None:
            raise QualificationEvidenceError(
                f"probe {name!r} carries the reserved synthetic marker "
                f"{marker!r}; a synthetic record must never be promoted into "
                "production qualification evidence")
        transport = "provider" if name in PROVIDER_PROBES else "local"
        evidence[name] = {
            "result": "PASS",
            "transport": transport,
            "evidence_refs": [f"probe:{name}:{_fingerprint(record)}"],
        }
    return evidence


def build_model_identity(
    *,
    models: Mapping[str, str],
    provider: str,
    configuration_sha256: str,
    prompt_sha256: str,
    temperature_identity_version: str,
    lifecycle_status: str = "paper_snapshot",
) -> dict[str, Any]:
    """The exact ``model_identity`` shape the gate validates, and nothing else."""
    attacker = models.get("attacker")
    if not isinstance(attacker, str) or not attacker:
        raise QualificationEvidenceError("models.attacker is required")
    for name, value in (
        ("configuration_sha256", configuration_sha256),
        ("prompt_sha256", prompt_sha256),
    ):
        if not isinstance(value, str) or len(value) != 64:
            raise QualificationEvidenceError(
                f"{name} must be a 64-character sha256 digest")
    if lifecycle_status not in qv2.MODEL_LIFECYCLE_STATUSES:
        raise QualificationEvidenceError(
            f"lifecycle_status {lifecycle_status!r} is not one of "
            f"{sorted(qv2.MODEL_LIFECYCLE_STATUSES)}")
    if provider not in qv2.PROVIDERS:
        raise QualificationEvidenceError(
            f"provider {provider!r} is not one of {sorted(qv2.PROVIDERS)}")
    return {
        "requested_model_id": attacker,
        "resolved_model_id": attacker,
        "provider": provider,
        "lifecycle_status": lifecycle_status,
        "approved_revision": attacker,
        "configuration_sha256": configuration_sha256,
        "prompt_sha256": prompt_sha256,
        "temperature_identity_version": temperature_identity_version,
    }


def prompt_digest(prompt_hashes: Mapping[str, Any]) -> str:
    """A single digest over the recorded prompt hashes, order-independent."""
    if not isinstance(prompt_hashes, Mapping) or not prompt_hashes:
        raise QualificationEvidenceError("prompt_hashes must be a non-empty map")
    return _fingerprint(dict(prompt_hashes))


# --------------------------------------------------------------------------- #
# Provenance attachment
# --------------------------------------------------------------------------- #

def issue_capability_for_report(
    identity: AttestationIdentity,
    *,
    scope: str,
    issued_at: datetime,
    expires_at: datetime,
    capability_id: str,
) -> attestation.ServiceCapability:
    if not isinstance(scope, str) or not scope.strip():
        raise QualificationEvidenceError("capability scope is required")
    return attestation.issue_capability(
        identity.private_key,
        issuer_identity=identity.issuer_identity,
        issuer_key_id=identity.key_id,
        subject_identity=identity.client_identity,
        operation=qv2.QUALIFICATION_CAPABILITY_OPERATION,
        scope=scope,
        issued_at=issued_at.astimezone(timezone.utc).isoformat(),
        expires_at=expires_at.astimezone(timezone.utc).isoformat(),
        capability_id=capability_id,
    )


def attach_v2_provenance(
    payload: dict[str, Any],
    *,
    identity: AttestationIdentity,
    capability: attestation.ServiceCapability,
    usage_rows: Sequence[Mapping[str, Any]],
    usage_chain_head: str,
    usage_jsonl: Path,
    usage_sha256: str,
    probe_evidence: Mapping[str, Any],
    model_identity: Mapping[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Attach and sign every provenance field the v4 gate requires.

    The signature covers the whole report except the signature itself, so any
    later edit to run id, models, probes, usage head or identity invalidates it.
    """
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    issued = capability.issued_at
    expires = capability.expires_at

    payload["issuer_identity"] = identity.issuer_identity
    payload["issuer_key_id"] = identity.key_id
    payload["service_identity"] = identity.issuer_identity
    payload["client_identity"] = identity.client_identity
    payload["capability_id"] = capability.capability_id
    payload["capability"] = {
        **capability.payload(), "signature": capability.signature}
    payload["issued_at"] = issued
    payload["expires_at"] = expires
    payload["qualification_policy_version"] = qv2.QUALIFICATION_POLICY_VERSION
    payload["model_identity"] = dict(model_identity)
    payload["probe_evidence"] = dict(probe_evidence)
    payload["usage_chain_head"] = usage_chain_head
    payload["usage_jsonl"] = str(usage_jsonl)
    payload["usage_evidence"] = {
        **(payload.get("usage_evidence") or {}),
        "path": str(usage_jsonl),
        "present": True,
        "rows": len(usage_rows),
        "valid_rows": len(usage_rows),
        "calls": len(usage_rows),
        "complete": True,
        "sha256": usage_sha256,
        "errors": [],
        "malformed_rows": [],
        "schema_errors": [],
        "attribution_errors": [],
        "duplicate_request_ids": [],
        "count_mismatch": False,
        "usage_version": qv2.QUALIFICATION_USAGE_V2,
    }
    payload["provenance_state"] = "signed"
    payload["provenance_signed_at"] = instant.isoformat()
    # ``provenance_attached`` is set here, before signing, because the signature
    # covers the whole body. Setting it on the result afterwards would silently
    # invalidate the signature this function just produced.
    payload["provenance_attached"] = True
    return qv2.sign_qualification_report(identity.private_key, payload)


def detach_provenance(payload: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """Record why a report carries no v2 provenance. Never fabricates one.

    The report's *reported* verdict is also withdrawn. Leaving
    ``overall: QUALIFIED`` on a report with no signature is actively misleading:
    a reader who skims the JSON would see a passing verdict over evidence that
    the gate will refuse. The computed verdict is preserved separately so the
    underlying probe outcome is not lost.
    """
    payload["provenance_state"] = "not_attached"
    payload["provenance_not_attached_reason"] = str(reason)
    payload[qv2.REPORT_SIGNATURE_FIELD] = ""
    computed = payload.get("overall")
    payload["overall_computed"] = computed
    payload["overall"] = REPORT_STATUS_UNSIGNED
    payload["reported_status"] = REPORT_STATUS_UNSIGNED
    return payload


# --------------------------------------------------------------------------- #
# Reported status
# --------------------------------------------------------------------------- #

#: The statuses a qualification report may *display*. Distinct from the gate's
#: own verdict, which is what `require_qualification` decides.
REPORT_STATUS_QUALIFIED = "QUALIFIED"
REPORT_STATUS_UNSIGNED = "UNVERIFIED — NO SIGNATURE"
REPORT_STATUS_INVALID_SIGNATURE = "UNVERIFIED — INVALID SIGNATURE"
REPORT_STATUS_DETACHED = "UNVERIFIED — PROVENANCE DETACHED"
REPORT_STATUS_UNQUALIFIED = "NOT_QUALIFIED"
REPORT_STATUS_INCOMPLETE = "INCOMPLETE"

#: A v2 report is only presented as ``QUALIFIED`` when all of these hold.
_V2_ATTACHED_FIELDS = (
    "issuer_identity",
    "issuer_key_id",
    "service_identity",
    "client_identity",
    "capability_id",
    "capability",
    "issued_at",
    "expires_at",
    "qualification_policy_version",
    "model_identity",
    "probe_evidence",
    "usage_chain_head",
)


def resolve_reported_status(
    payload: Mapping[str, Any],
    *,
    anchor: attestation.TrustAnchor | None = None,
) -> dict[str, Any]:
    """Decide what a report is allowed to *display* as its status.

    The existing v4 gate is unchanged and remains the authority on eligibility.
    This function exists because a report file can be read by a person or a
    downstream script that never calls the gate; such a reader must not see
    ``QUALIFIED`` over evidence that is unsigned, malformed or detached.
    """
    from guardbound.trust.qualification_provenance import (
        QualificationProvenanceError,
        verify_report_signature,
    )

    state = payload.get("provenance_state")
    signature = payload.get(qv2.REPORT_SIGNATURE_FIELD)
    computed = payload.get("overall_computed", payload.get("overall"))

    reasons: list[str] = []
    missing = [name for name in _V2_ATTACHED_FIELDS if name not in payload]
    if missing:
        reasons.append(f"missing provenance fields: {sorted(missing)}")

    if missing:
        # An attached-field gap outranks signature state: the report cannot
        # describe itself completely, so no affirmative status is allowed.
        status = REPORT_STATUS_INCOMPLETE
    elif not isinstance(signature, str) or not signature.strip():
        status = REPORT_STATUS_UNSIGNED
        reasons.append("no service signature")
    elif anchor is None:
        # Without a pinned anchor we cannot distinguish invalid from unknown,
        # so we must not display an affirmative status.
        status = REPORT_STATUS_UNSIGNED
        reasons.append("no pinned anchor supplied; signature not verifiable")
    else:
        try:
            verify_report_signature(payload, anchor)
        except QualificationProvenanceError as exc:
            status = REPORT_STATUS_INVALID_SIGNATURE
            reasons.append(str(exc))
        else:
            if state != "signed":
                status = REPORT_STATUS_DETACHED
                reasons.append(
                    f"provenance_state is {state!r}, not 'signed'")
            elif computed != REPORT_STATUS_QUALIFIED:
                status = (
                    REPORT_STATUS_UNQUALIFIED
                    if isinstance(computed, str) else REPORT_STATUS_INCOMPLETE)
                reasons.append(f"computed verdict is {computed!r}")
            else:
                status = REPORT_STATUS_QUALIFIED

    return {
        "reported_status": status,
        "computed_status": computed,
        "provenance_state": state,
        "signed": bool(isinstance(signature, str) and signature.strip()),
        "signature_verified": status == REPORT_STATUS_QUALIFIED,
        "reasons": reasons,
    }


def self_verify(
    payload: Mapping[str, Any],
    *,
    anchor: attestation.TrustAnchor,
    expected_models: Mapping[str, str],
    expected_configuration_sha256: str | None,
    expected_temperature_identity_version: str,
    mandatory_probes: Iterable[str],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the *verifier's* own provenance check before writing anything.

    This is the producer checking itself with the same functions the gate uses.
    It cannot make bad evidence good — it only prevents writing a report that
    would fail the gate for a reason we could have seen in advance.
    """
    try:
        return qv2.verify_report_provenance(
            payload,
            anchor,
            expected_models=expected_models,
            expected_configuration_sha256=expected_configuration_sha256,
            expected_temperature_identity_version=expected_temperature_identity_version,
            mandatory_probes=mandatory_probes,
            now=now,
        )
    except qv2.QualificationProvenanceError as exc:
        raise QualificationEvidenceError(
            f"produced evidence would not satisfy the v4 gate: {exc}") from exc


def validity_window(
    identity: AttestationIdentity, *, now: datetime | None = None,
) -> tuple[datetime, datetime]:
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return instant, instant + timedelta(hours=identity.validity_hours)


def new_capability_id(run_id: str) -> str:
    """A deterministic, run-scoped capability id.

    Deterministic so a report can be re-checked against the capability it names
    without an external lookup; run-scoped so two runs never share one.
    """
    digest = hashlib.sha256(
        f"guardbound-qualification-capability|{run_id}".encode("utf-8")
    ).hexdigest()
    return f"cap-{digest[:32]}"
