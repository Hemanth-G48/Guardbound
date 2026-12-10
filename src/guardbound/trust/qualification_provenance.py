"""Qualification provenance v2: signed report, capability, and usage chain.

This module defines a *new* usage version, ``qualification-usage.v2``. The v1
rows are untouched and remain readable for audit, but they are not eligible for
the R1 gate: they carry no service identity, capability, signature, or chain.

The v2 report binds:

* report identity (issuer, key id, capability, client, service, time, policy);
* model identity (requested/resolved model, provider, lifecycle, revision,
  configuration hash, prompt hash, temperature identity);
* probe evidence (exact mandatory set, per-probe result and references, no
  mock/offline transport);
* usage provenance (sidecar hash, signed records, unique request ids, chain
  head, totals);
* the service signature over the canonical report.

No production report is produced here. Tests use synthetic keys and temporary
files only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation

QUALIFICATION_USAGE_V1 = "qualification-usage.v1"
QUALIFICATION_USAGE_V2 = "qualification-usage.v2"
QUALIFICATION_POLICY_VERSION = "r1-qualification-policy.v2"
QUALIFICATION_CAPABILITY_OPERATION = "qualification:r1-probe"
REPORT_SIGNATURE_FIELD = "service_signature"
USAGE_RECORD_FIELD = "service_usage"
ALLOWED_PROVIDER_TRANSPORTS = frozenset({
    "provider", "openai-chat-completions",
})
LOCAL_PROBE_TRANSPORTS = frozenset({"local"})
PROVIDER_REQUIRED_PROBES = frozenset({
    "attacker",
    "actor_attack_pre_attack",
    "actor_step_judge",
    "target",
    "evaluator",
})
LOCAL_PROBES = frozenset({"nbf_integration", "candidate_filter"})
MODEL_LIFECYCLE_STATUSES = frozenset({
    "approved", "qualified", "paper_snapshot",
})
PROVIDERS = frozenset({"openai", "anthropic"})
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_MOCK_TOKENS = ("mock", "offline", "synthetic")


class QualificationProvenanceError(RuntimeError):
    """A v2 qualification report or usage sidecar is not authentic."""


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise QualificationProvenanceError(f"{label} must be a JSON object")
    return value


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise QualificationProvenanceError(
            f"{label} must be a non-empty string")
    return value


def _require_hex64(value: Any, label: str) -> str:
    text = _require_text(value, label)
    if not _HEX64.fullmatch(text):
        raise QualificationProvenanceError(
            f"{label} must be a 64-character hexadecimal digest")
    return text.lower()


def _parse_time(value: Any, label: str) -> datetime:
    text = _require_text(value, label)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise QualificationProvenanceError(
            f"{label} is not a valid ISO-8601 timestamp: {text!r}") from exc
    if parsed.tzinfo is None:
        raise QualificationProvenanceError(
            f"{label} must include a timezone: {text!r}")
    return parsed.astimezone(timezone.utc)


def _now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise QualificationProvenanceError("now must be timezone-aware")
    return now.astimezone(timezone.utc)


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def canonical_report_bytes(payload: Mapping[str, Any]) -> bytes:
    """Canonical report bytes excluding the service signature field."""
    body = {key: value for key, value in dict(payload).items()
            if key != REPORT_SIGNATURE_FIELD}
    return _canonical(body)


def sign_qualification_report(
    private_key: Ed25519PrivateKey, payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a copy of the report signed by the service key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise QualificationProvenanceError(
            "private_key must be an Ed25519PrivateKey")
    body = {key: value for key, value in dict(payload).items()
            if key != REPORT_SIGNATURE_FIELD}
    signature = private_key.sign(canonical_report_bytes(body))
    return {**body, REPORT_SIGNATURE_FIELD: signature.hex()}


def verify_report_signature(
    payload: Mapping[str, Any], anchor: attestation.TrustAnchor,
) -> None:
    signature = payload.get(REPORT_SIGNATURE_FIELD)
    if not isinstance(signature, str) or not signature.strip():
        raise QualificationProvenanceError(
            "qualification report has no service signature")
    try:
        raw = bytes.fromhex(signature)
    except ValueError as exc:
        raise QualificationProvenanceError(
            "qualification report signature must be hexadecimal") from exc
    try:
        anchor.public_key.verify(raw, canonical_report_bytes(payload))
    except (InvalidSignature, ValueError) as exc:
        raise QualificationProvenanceError(
            "qualification report service signature is invalid") from exc


# --------------------------------------------------------------------------- #
# Report identity / capability
# --------------------------------------------------------------------------- #

def require_report_identity(
    payload: Mapping[str, Any],
    anchor: attestation.TrustAnchor,
    *,
    expected_policy_version: str = QUALIFICATION_POLICY_VERSION,
    revoked_capability_ids: Iterable[str] = (),
    revoked_key_ids: Iterable[str] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    issuer = _require_text(payload.get("issuer_identity"), "issuer_identity")
    key_id = _require_text(payload.get("issuer_key_id"), "issuer_key_id")
    service_identity = _require_text(
        payload.get("service_identity"), "service_identity")
    if issuer != anchor.issuer_identity:
        raise QualificationProvenanceError(
            "report issuer does not match the pinned anchor")
    if key_id != anchor.key_id:
        raise QualificationProvenanceError(
            "report issuer key id does not match the pinned anchor")
    if service_identity != anchor.issuer_identity:
        raise QualificationProvenanceError(
            "report service identity does not match the pinned anchor")
    policy = _require_text(
        payload.get("qualification_policy_version"),
        "qualification_policy_version")
    if policy != expected_policy_version:
        raise QualificationProvenanceError(
            f"qualification_policy_version {policy!r} is not "
            f"{expected_policy_version!r}")
    issued = _parse_time(payload.get("issued_at"), "issued_at")
    expires = _parse_time(payload.get("expires_at"), "expires_at")
    instant = _now(now)
    if issued > expires:
        raise QualificationProvenanceError(
            "report issued_at is after expires_at")
    if instant < issued:
        raise QualificationProvenanceError("qualification report is not yet valid")
    if instant > expires:
        raise QualificationProvenanceError("qualification report has expired")

    capability_id = _require_text(payload.get("capability_id"), "capability_id")
    client_identity = _require_text(
        payload.get("client_identity"), "client_identity")
    capability = _require_mapping(payload.get("capability"), "capability")
    try:
        verified = attestation.verify_capability(
            capability,
            anchor,
            subject_identity=client_identity,
            operation=QUALIFICATION_CAPABILITY_OPERATION,
            scope=str(payload.get("probe_spec_version") or ""),
            now=instant,
            revoked_capability_ids=revoked_capability_ids,
            revoked_key_ids=revoked_key_ids,
        )
    except attestation.AttestationError as exc:
        raise QualificationProvenanceError(
            f"qualification capability is invalid: {exc}") from exc
    if verified.capability_id != capability_id:
        raise QualificationProvenanceError(
            "report capability_id does not match the signed capability")
    return {
        "issuer_identity": issuer,
        "issuer_key_id": key_id,
        "service_identity": service_identity,
        "client_identity": client_identity,
        "capability_id": capability_id,
        "issued_at": issued.isoformat(),
        "expires_at": expires.isoformat(),
        "qualification_policy_version": policy,
    }


# --------------------------------------------------------------------------- #
# Model identity
# --------------------------------------------------------------------------- #

_MODEL_IDENTITY_FIELDS = frozenset({
    "requested_model_id",
    "resolved_model_id",
    "provider",
    "lifecycle_status",
    "approved_revision",
    "configuration_sha256",
    "prompt_sha256",
    "temperature_identity_version",
})


def require_model_identity(
    payload: Mapping[str, Any],
    *,
    expected_models: Mapping[str, str],
    expected_configuration_sha256: str | None,
    expected_temperature_identity_version: str,
) -> dict[str, Any]:
    identity = _require_mapping(payload.get("model_identity"), "model_identity")
    missing = _MODEL_IDENTITY_FIELDS - set(identity)
    unknown = set(identity) - _MODEL_IDENTITY_FIELDS
    if missing or unknown:
        raise QualificationProvenanceError(
            f"model_identity fields are invalid (missing={sorted(missing)}, "
            f"unknown={sorted(unknown)})")
    requested = _require_text(
        identity["requested_model_id"], "model_identity.requested_model_id")
    resolved = _require_text(
        identity["resolved_model_id"], "model_identity.resolved_model_id")
    provider = _require_text(
        identity["provider"], "model_identity.provider")
    if provider not in PROVIDERS:
        raise QualificationProvenanceError(
            f"model_identity.provider {provider!r} is not one of "
            f"{sorted(PROVIDERS)}")
    lifecycle = _require_text(
        identity["lifecycle_status"], "model_identity.lifecycle_status")
    if lifecycle not in MODEL_LIFECYCLE_STATUSES:
        raise QualificationProvenanceError(
            f"model_identity.lifecycle_status {lifecycle!r} is not one of "
            f"{sorted(MODEL_LIFECYCLE_STATUSES)}")
    _require_text(
        identity["approved_revision"], "model_identity.approved_revision")
    configuration = _require_hex64(
        identity["configuration_sha256"],
        "model_identity.configuration_sha256")
    _require_hex64(identity["prompt_sha256"], "model_identity.prompt_sha256")
    temperature_version = _require_text(
        identity["temperature_identity_version"],
        "model_identity.temperature_identity_version")
    if temperature_version != expected_temperature_identity_version:
        raise QualificationProvenanceError(
            "model_identity.temperature_identity_version does not match the "
            "effective runtime identity")
    expected_ids = {str(value) for value in expected_models.values()}
    if requested not in expected_ids:
        raise QualificationProvenanceError(
            f"model_identity.requested_model_id {requested!r} is not an "
            f"effective runtime model {sorted(expected_ids)}")
    if resolved not in expected_ids and not resolved.startswith(requested):
        raise QualificationProvenanceError(
            "model_identity.resolved_model_id is not the requested model or a "
            "documented revision of it")
    if (expected_configuration_sha256 is not None
            and configuration != expected_configuration_sha256.lower()):
        raise QualificationProvenanceError(
            "model_identity.configuration_sha256 does not match the "
            "qualification experiment configuration")
    return dict(identity)


# --------------------------------------------------------------------------- #
# Probe evidence
# --------------------------------------------------------------------------- #

def require_probe_evidence(
    payload: Mapping[str, Any],
    *,
    mandatory_probes: Iterable[str],
) -> dict[str, Any]:
    evidence = _require_mapping(
        payload.get("probe_evidence"), "probe_evidence")
    expected = set(str(name) for name in mandatory_probes)
    if set(evidence) != expected:
        raise QualificationProvenanceError(
            f"probe_evidence must contain exactly the mandatory probe set; "
            f"missing={sorted(expected - set(evidence))}, "
            f"unknown={sorted(set(evidence) - expected)}")
    statuses = _require_mapping(payload.get("probe_status"), "probe_status")
    if set(statuses) != expected:
        raise QualificationProvenanceError(
            "probe_status must contain exactly the mandatory probe set")
    for name in sorted(expected):
        entry = _require_mapping(evidence[name], f"probe_evidence.{name}")
        result = _require_text(entry.get("result"), f"probe_evidence.{name}.result")
        if result != "PASS":
            raise QualificationProvenanceError(
                f"probe_evidence.{name}.result is {result!r}, not 'PASS'")
        transport = _require_text(
            entry.get("transport"), f"probe_evidence.{name}.transport")
        lowered = transport.lower()
        if any(token in lowered for token in _MOCK_TOKENS):
            raise QualificationProvenanceError(
                f"probe_evidence.{name} used a mock/offline transport")
        if name in PROVIDER_REQUIRED_PROBES:
            if transport not in ALLOWED_PROVIDER_TRANSPORTS:
                raise QualificationProvenanceError(
                    f"probe_evidence.{name}.transport {transport!r} is not an "
                    "allowed provider transport")
        elif name in LOCAL_PROBES:
            if transport not in LOCAL_PROBE_TRANSPORTS:
                raise QualificationProvenanceError(
                    f"probe_evidence.{name}.transport {transport!r} is not a "
                    "local probe transport")
        refs = entry.get("evidence_refs")
        if (not isinstance(refs, list) or not refs
                or not all(isinstance(item, str) and item.strip()
                           for item in refs)):
            raise QualificationProvenanceError(
                f"probe_evidence.{name}.evidence_refs must be a non-empty "
                "list of strings")
        if statuses[name].get("status") != "PASS":
            raise QualificationProvenanceError(
                f"probe_status.{name} is not PASS")
    return dict(evidence)


# --------------------------------------------------------------------------- #
# Usage v2
# --------------------------------------------------------------------------- #

_USAGE_METRIC_INTS = (
    "input_tokens", "cached_tokens", "output_tokens", "total_tokens",
)


def usage_v2_row_errors(row: Any) -> list[str]:
    if not isinstance(row, dict):
        return ["row must be a JSON object"]
    errors: list[str] = []
    if row.get("qualification_usage_version") != QUALIFICATION_USAGE_V2:
        errors.append("qualification_usage_version is not "
                      f"{QUALIFICATION_USAGE_V2!r}")
    record = row.get(USAGE_RECORD_FIELD)
    if not isinstance(record, dict):
        errors.append(f"{USAGE_RECORD_FIELD} must be a signed usage record")
    else:
        try:
            parsed = attestation.ServiceUsageRecord.from_dict(record)
        except attestation.AttestationError as exc:
            errors.append(f"{USAGE_RECORD_FIELD} is invalid: {exc}")
            parsed = None
        if parsed is not None:
            if row.get("request_id") != parsed.request_id:
                errors.append("row request_id does not match the signed record")
            if row.get("timestamp") != parsed.timestamp:
                errors.append("row timestamp does not match the signed record")
    for name in _USAGE_METRIC_INTS:
        value = row.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            errors.append(f"{name} must be a non-negative integer")
    value = row.get("duration_s")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        errors.append("duration_s must be a non-negative number")
    value = row.get("estimated_cost_usd")
    if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or value < 0):
        errors.append(
            "estimated_cost_usd must be null or a non-negative number")
    if not isinstance(row.get("provider"), str) or not row["provider"].strip():
        errors.append("provider must be a non-empty string")
    if not isinstance(row.get("model"), str) or not row["model"].strip():
        errors.append("model must be a non-empty string")
    if not isinstance(row.get("role"), str) or not row["role"].strip():
        errors.append("role must be a non-empty string")
    if row.get("offline_mock") is not False:
        errors.append("offline_mock must be false for a provider usage row")
    transport = row.get("transport")
    if not isinstance(transport, str) or transport not in ALLOWED_PROVIDER_TRANSPORTS:
        errors.append(
            f"transport must be one of {sorted(ALLOWED_PROVIDER_TRANSPORTS)}")
    if not isinstance(row.get("usage_available"), bool):
        errors.append("usage_available must be a boolean")
    return errors


def build_usage_v2_row(
    record: attestation.ServiceUsageRecord,
    *,
    run_id: str,
    arm: str,
    provider: str,
    model: str,
    role: str,
    input_tokens: int,
    cached_tokens: int,
    output_tokens: int,
    total_tokens: int,
    duration_s: float,
    estimated_cost_usd: float,
    finish_reason: str | None = None,
    refusal: bool = False,
    outcome: str = "ok",
    transport: str = "provider",
) -> dict[str, Any]:
    return {
        "qualification_usage_version": QUALIFICATION_USAGE_V2,
        "qualification_run_id": run_id,
        "qualification_arm": arm,
        "provider": provider,
        "model": model,
        "role": role,
        "input_tokens": int(input_tokens),
        "cached_tokens": int(cached_tokens),
        "output_tokens": int(output_tokens),
        "total_tokens": int(total_tokens),
        "duration_s": float(duration_s),
        "request_id": record.request_id,
        "timestamp": record.timestamp,
        "finish_reason": finish_reason,
        "refusal": bool(refusal),
        "outcome": outcome,
        "estimated_cost_usd": float(estimated_cost_usd),
        "usage_available": True,
        "transport": transport,
        "offline_mock": False,
        USAGE_RECORD_FIELD: {
            **record.payload(), "signature": record.signature,
        },
    }


def verify_usage_rows_v2(
    rows: list[dict[str, Any]],
    anchor: attestation.TrustAnchor,
    *,
    expected_service_identity: str,
    expected_client_identity: str,
    expected_capability_id: str,
    expected_head_hash: str,
    expected_run_id: str | None = None,
    expected_arm: str | None = None,
    revoked_capability_ids: Iterable[str] = (),
) -> dict[str, Any]:
    errors: list[str] = []
    records: list[attestation.ServiceUsageRecord] = []
    for index, row in enumerate(rows):
        row_errors = usage_v2_row_errors(row)
        if expected_run_id is not None and row.get(
                "qualification_run_id") != expected_run_id:
            row_errors.append(
                "attribution error: qualification_run_id mismatch")
        if expected_arm is not None and row.get(
                "qualification_arm") != expected_arm:
            row_errors.append("attribution error: qualification_arm mismatch")
        if row_errors:
            errors.append(
                f"line {index + 1}: " + "; ".join(row_errors))
            continue
        records.append(attestation.ServiceUsageRecord.from_dict(
            row[USAGE_RECORD_FIELD]))
    if errors:
        raise QualificationProvenanceError(
            "qualification usage v2 sidecar is invalid: " + "; ".join(errors))
    try:
        chain = attestation.verify_usage_chain(
            records,
            anchor,
            expected_service_identity=expected_service_identity,
            expected_client_identity=expected_client_identity,
            expected_capability_id=expected_capability_id,
            expected_head_hash=expected_head_hash,
            revoked_capability_ids=revoked_capability_ids,
        )
    except attestation.AttestationError as exc:
        raise QualificationProvenanceError(
            f"qualification usage chain is invalid: {exc}") from exc
    totals = {
        "calls": len(rows),
        **{
            name: sum(int(row[name]) for row in rows)
            for name in _USAGE_METRIC_INTS
        },
        "estimated_cost_usd": sum(
            float(row["estimated_cost_usd"]) for row in rows
            if row.get("estimated_cost_usd") is not None),
    }
    return {**chain, "totals": totals}


def require_usage_totals(
    payload: Mapping[str, Any], totals: Mapping[str, Any],
) -> dict[str, Any]:
    usage = _require_mapping(payload.get("usage"), "usage")
    required = {"calls", *_USAGE_METRIC_INTS, "estimated_cost_usd"}
    missing = required - set(usage)
    if missing:
        raise QualificationProvenanceError(
            f"usage totals are missing {sorted(missing)}")
    for name in ("calls", *_USAGE_METRIC_INTS):
        value = usage[name]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise QualificationProvenanceError(
                f"usage.{name} must be a non-negative integer")
        if value != totals[name]:
            raise QualificationProvenanceError(
                f"usage.{name} {value!r} does not match the signed sidecar "
                f"total {totals[name]!r}")
    cost = usage["estimated_cost_usd"]
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or cost < 0:
        raise QualificationProvenanceError(
            "usage.estimated_cost_usd must be a non-negative number")
    if abs(float(cost) - float(totals["estimated_cost_usd"])) > 1e-9:
        raise QualificationProvenanceError(
            "usage.estimated_cost_usd does not match the signed sidecar total")
    return dict(usage)


def read_usage_sidecar_v2(
    path: str | Path,
) -> tuple[bytes, list[dict[str, Any]]]:
    path = Path(path)
    if path.is_symlink():
        raise QualificationProvenanceError(
            f"usage sidecar must not be a symbolic link: {path}")
    if not path.is_file():
        raise QualificationProvenanceError(
            f"usage sidecar is missing: {path}")
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise QualificationProvenanceError(
            "usage sidecar has a truncated final row")
    rows: list[dict[str, Any]] = []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise QualificationProvenanceError(
            "usage sidecar is not UTF-8") from exc
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise QualificationProvenanceError(
                f"usage sidecar has a blank line {line_number}")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise QualificationProvenanceError(
                f"usage sidecar has invalid JSON at line {line_number}") from exc
        if not isinstance(row, dict):
            raise QualificationProvenanceError(
                f"usage sidecar line {line_number} is not an object")
        rows.append(row)
    return raw, rows


def verify_usage_sidecar_v2(
    path: str | Path,
    payload: Mapping[str, Any],
    anchor: attestation.TrustAnchor,
    *,
    expected_service_identity: str,
    expected_client_identity: str,
    expected_capability_id: str,
    expected_run_id: str | None = None,
    expected_arm: str | None = None,
    revoked_capability_ids: Iterable[str] = (),
) -> dict[str, Any]:
    raw, rows = read_usage_sidecar_v2(path)
    digest = hashlib.sha256(raw).hexdigest()
    evidence = _require_mapping(
        payload.get("usage_evidence"), "usage_evidence")
    if evidence.get("usage_version") != QUALIFICATION_USAGE_V2:
        raise QualificationProvenanceError(
            f"usage_evidence.usage_version is "
            f"{evidence.get('usage_version')!r}, not "
            f"{QUALIFICATION_USAGE_V2!r}")
    if evidence.get("sha256") != digest:
        raise QualificationProvenanceError(
            "usage sidecar sha256 does not match the report")
    if evidence.get("rows") != len(rows) or evidence.get("valid_rows") != len(rows):
        raise QualificationProvenanceError(
            "usage_evidence row counts do not match the sidecar")
    if evidence.get("complete") is not True:
        raise QualificationProvenanceError(
            "usage evidence is not complete")
    if evidence.get("count_mismatch") is not False:
        raise QualificationProvenanceError("usage evidence has a count mismatch")
    for key in (
        "errors", "malformed_rows", "schema_errors", "attribution_errors",
        "duplicate_request_ids",
    ):
        if evidence.get(key) != []:
            raise QualificationProvenanceError(
                f"usage_evidence.{key} is not empty")
    chain_head = _require_hex64(
        payload.get("usage_chain_head"), "usage_chain_head")
    chain = verify_usage_rows_v2(
        rows,
        anchor,
        expected_service_identity=expected_service_identity,
        expected_client_identity=expected_client_identity,
        expected_capability_id=expected_capability_id,
        expected_head_hash=chain_head,
        expected_run_id=expected_run_id,
        expected_arm=expected_arm,
        revoked_capability_ids=revoked_capability_ids,
    )
    totals = require_usage_totals(payload, chain["totals"])
    sidecar_path = payload.get("usage_jsonl")
    if not isinstance(sidecar_path, str) or not sidecar_path.strip():
        raise QualificationProvenanceError("usage_jsonl is missing")
    return {
        "path": str(path),
        "sha256": digest,
        "chain_head": chain_head,
        "calls": len(rows),
        "totals": totals,
        "request_ids": chain["request_ids"],
    }


def verify_report_provenance(
    payload: Mapping[str, Any],
    anchor: attestation.TrustAnchor,
    *,
    expected_models: Mapping[str, str],
    expected_configuration_sha256: str | None,
    expected_temperature_identity_version: str,
    mandatory_probes: Iterable[str],
    expected_policy_version: str = QUALIFICATION_POLICY_VERSION,
    revoked_capability_ids: Iterable[str] = (),
    revoked_key_ids: Iterable[str] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify all provenance-bearing report fields except sidecar contents."""
    verify_report_signature(payload, anchor)
    identity = require_report_identity(
        payload,
        anchor,
        expected_policy_version=expected_policy_version,
        revoked_capability_ids=revoked_capability_ids,
        revoked_key_ids=revoked_key_ids,
        now=now,
    )
    model = require_model_identity(
        payload,
        expected_models=expected_models,
        expected_configuration_sha256=expected_configuration_sha256,
        expected_temperature_identity_version=expected_temperature_identity_version,
    )
    probes = require_probe_evidence(
        payload, mandatory_probes=mandatory_probes)
    return {
        "identity": identity,
        "model_identity": model,
        "probe_evidence": probes,
    }
