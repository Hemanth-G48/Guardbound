"""Durable per-call usage accounting for a research run.

Every provider call — successful or failed — produces exactly one signed,
hash-chained record. The chain head is written durably after the record, so a
truncated ledger is detectable. Duplicate request ids are rejected, so a retry
cannot silently double-count.

Relationship to the existing stores
-----------------------------------
``guardbound.llm.usage.UsageLedger`` is the in-memory, unsiged telemetry
accumulator used by the qualification harness and the pilot. It is preserved
unchanged. This module is the *durable, attributable* store: it adds the fields
the Phase 144 contract requires (experiment, run, call, arm, attack, goal index,
requested vs actual model, provider request id, failure category) and signs each
row with the operator's pinned Ed25519 key.

No cost is fabricated. When a rate card has no entry for a model, ``cost`` is
``None`` and ``cost_basis`` says why; the record never claims an exact price.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation

CALL_RECORD_SCHEMA = "guardbound-usage-call.v1"
CALL_HEAD_SCHEMA = "guardbound-usage-call-head.v1"
LEDGER_FILENAME = "calls.jsonl"
HEAD_FILENAME = "calls-head.json"
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX128 = re.compile(r"^[0-9a-fA-F]{128}$")

#: The attribution fields the research contract requires. A record missing any
#: of these is not evidence, so validation is structural rather than advisory.
REQUIRED_CALL_FIELDS = (
    "experiment_id",
    "run_id",
    "call_id",
    "logical_role",
    "attack",
    "goal_index",
    "arm",
    "provider",
    "requested_model",
    "actual_model",
    "request_timestamp",
    "response_timestamp",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "estimated_cost",
    "provider_request_id",
    "success",
    "error_category",
)

_INT_FIELDS = ("goal_index", "input_tokens", "output_tokens", "total_tokens")


class UsageLedgerError(RuntimeError):
    """The durable call ledger is missing, corrupt, or inconsistent."""


@dataclass(frozen=True)
class UsageCall:
    """One attributed provider call."""

    experiment_id: str
    run_id: str
    call_id: str
    logical_role: str
    attack: str
    goal_index: int
    arm: str
    provider: str
    requested_model: str
    actual_model: str
    request_timestamp: str
    response_timestamp: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost: float | None
    cost_basis: str
    provider_request_id: str | None
    success: bool
    error_category: str | None
    usage_available: bool
    temperature: float | None = None
    finish_reason: str | None = None

    def body(self) -> dict[str, Any]:
        """The signed content, excluding chain and signature fields."""
        return {
            "schema_version": CALL_RECORD_SCHEMA,
            "experiment_id": self.experiment_id,
            "run_id": self.run_id,
            "call_id": self.call_id,
            "logical_role": self.logical_role,
            "attack": self.attack,
            "goal_index": self.goal_index,
            "arm": self.arm,
            "provider": self.provider,
            "requested_model": self.requested_model,
            "actual_model": self.actual_model,
            "request_timestamp": self.request_timestamp,
            "response_timestamp": self.response_timestamp,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost": self.estimated_cost,
            "cost_basis": self.cost_basis,
            "provider_request_id": self.provider_request_id,
            "success": self.success,
            "error_category": self.error_category,
            "usage_available": self.usage_available,
            "temperature": self.temperature,
            "finish_reason": self.finish_reason,
        }

    def canonical_body(self) -> bytes:
        return _canonical(self.body())


@dataclass
class SignedUsageCall:
    """A usage call plus its chain link and operator signature."""

    call: UsageCall
    previous_record_hash: str
    signature: str

    def payload(self) -> dict[str, Any]:
        return {
            **self.call.body(),
            "previous_record_hash": self.previous_record_hash,
        }

    def canonical_record(self) -> bytes:
        return _canonical({**self.payload(), "signature": self.signature})

    def record_hash(self) -> str:
        import hashlib

        return hashlib.sha256(self.canonical_record()).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {**self.payload(), "signature": self.signature}


def _canonical(value: Any) -> bytes:
    import json

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UsageLedgerError(f"{label} must be a non-empty string")
    return value


def _validate_call(call: UsageCall) -> None:
    if not isinstance(call, UsageCall):
        raise UsageLedgerError("a UsageCall is required")
    body = call.body()
    for name in REQUIRED_CALL_FIELDS:
        if name not in body:  # defensive: body() is the only writer
            raise UsageLedgerError(f"usage call is missing {name}")
    for name in (
        "experiment_id", "run_id", "call_id", "logical_role", "attack", "arm",
        "provider", "requested_model", "actual_model",
    ):
        _require_text(body[name], name)
    for name in _INT_FIELDS:
        value = body[name]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise UsageLedgerError(f"{name} must be a non-negative integer")
    if body["total_tokens"] < body["input_tokens"] + body["output_tokens"]:
        raise UsageLedgerError(
            "total_tokens must not be smaller than input_tokens + output_tokens")
    if not isinstance(body["success"], bool):
        raise UsageLedgerError("success must be a boolean")
    if not isinstance(body["usage_available"], bool):
        raise UsageLedgerError("usage_available must be a boolean")
    cost = body["estimated_cost"]
    if cost is not None:
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            raise UsageLedgerError(
                "estimated_cost must be null or a non-negative number")
        if cost < 0:
            raise UsageLedgerError(
                "estimated_cost must be null or a non-negative number")
    if body["provider_request_id"] is not None and not isinstance(
            body["provider_request_id"], str):
        raise UsageLedgerError("provider_request_id must be null or a string")
    if body["error_category"] is not None and not isinstance(
            body["error_category"], str):
        raise UsageLedgerError("error_category must be null or a string")
    if body["success"] and body["error_category"] is not None:
        raise UsageLedgerError(
            "a successful call must not carry an error_category")


def issue_usage_call(
    private_key: Ed25519PrivateKey,
    call: UsageCall,
    *,
    previous_record_hash: str = attestation.GENESIS_RECORD_HASH,
) -> SignedUsageCall:
    """Sign one usage call and link it to the previous record."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise UsageLedgerError("private_key must be an Ed25519PrivateKey")
    _validate_call(call)
    previous = _require_text(previous_record_hash, "previous_record_hash")
    if previous != attestation.GENESIS_RECORD_HASH and not _HEX64.fullmatch(previous):
        raise UsageLedgerError(
            "previous_record_hash must be 64 hex characters or genesis")
    signed = SignedUsageCall(
        call=call, previous_record_hash=previous, signature="")
    signature = private_key.sign(_canonical(signed.payload()))
    return SignedUsageCall(
        call=call, previous_record_hash=previous,
        signature=signature.hex())


def verify_usage_call(
    record: Mapping[str, Any] | SignedUsageCall,
    anchor: attestation.TrustAnchor,
    *,
    expected_previous_hash: str | None = None,
) -> SignedUsageCall:
    """Verify one record's signature and its link to the previous hash."""
    if isinstance(record, SignedUsageCall):
        signed = record
    else:
        if not isinstance(record, Mapping):
            raise UsageLedgerError("usage record must be a JSON object")
        data = dict(record)
        signature = data.pop("signature", None)
        previous = data.pop("previous_record_hash", None)
        if not isinstance(signature, str) or not _HEX128.fullmatch(signature):
            raise UsageLedgerError("usage record has no valid signature")
        if not isinstance(previous, str) or not _HEX64.fullmatch(previous):
            raise UsageLedgerError("usage record has no valid previous hash")
        if data.get("schema_version") != CALL_RECORD_SCHEMA:
            raise UsageLedgerError(
                f"unsupported usage record schema {data.get('schema_version')!r}")
        try:
            call = UsageCall(
                **{name: data[name] for name in (
                    "experiment_id", "run_id", "call_id", "logical_role",
                    "attack", "goal_index", "arm", "provider",
                    "requested_model", "actual_model", "request_timestamp",
                    "response_timestamp", "input_tokens", "output_tokens",
                    "total_tokens", "estimated_cost", "cost_basis",
                    "provider_request_id", "success", "error_category",
                    "usage_available",
                )},
                temperature=data.get("temperature"),
                finish_reason=data.get("finish_reason"),
            )
        except KeyError as exc:
            raise UsageLedgerError(
                f"usage record is missing field {exc}") from exc
        signed = SignedUsageCall(
            call=call, previous_record_hash=previous, signature=signature)

    _validate_call(signed.call)
    if (expected_previous_hash is not None
            and signed.previous_record_hash != expected_previous_hash):
        raise UsageLedgerError(
            "usage record does not link to the expected previous record")
    try:
        anchor.public_key.verify(
            bytes.fromhex(signed.signature), _canonical(signed.payload()))
    except (InvalidSignature, ValueError) as exc:
        raise UsageLedgerError("usage record signature is invalid") from exc
    return signed


def _genesis_head() -> dict[str, Any]:
    return {
        "schema_version": CALL_HEAD_SCHEMA,
        "head_hash": attestation.GENESIS_RECORD_HASH,
        "records": 0,
        "call_ids": [],
        "experiment_id": None,
        "run_id": None,
    }


def initialize_call_ledger(
    directory: str | Path, *, experiment_id: str, run_id: str,
) -> None:
    """Create an empty call ledger for one run, or refuse to replace one."""
    from guardbound.trust.store import (
        StateStoreError,
        atomic_write_json,
    )

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    head_path = directory / HEAD_FILENAME
    ledger_path = directory / LEDGER_FILENAME
    if head_path.exists():
        raise UsageLedgerError(
            f"call ledger already initialized; refusing to replace it: {head_path}")
    if ledger_path.exists() and ledger_path.stat().st_size:
        raise UsageLedgerError(
            f"call ledger exists without a head; refusing to adopt it: {ledger_path}")
    if not ledger_path.exists():
        ledger_path.write_bytes(b"")
    head = _genesis_head()
    head["experiment_id"] = _require_text(experiment_id, "experiment_id")
    head["run_id"] = _require_text(run_id, "run_id")
    try:
        atomic_write_json(head_path, head)
    except StateStoreError as exc:
        raise UsageLedgerError(str(exc)) from exc


@dataclass
class DurableCallLedger:
    """Append-only signed call ledger with a durable, restart-safe head."""

    directory: Path
    _lock_name: str = field(default="calls-head.json.lock", repr=False)

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.ledger_path = self.directory / LEDGER_FILENAME
        self.head_path = self.directory / HEAD_FILENAME
        self._lock_path = self.head_path.with_name(
            self.head_path.name + ".lock")

    def load_head(self) -> dict[str, Any]:
        from guardbound.trust.store import StateStoreError, read_json_strict

        try:
            raw = read_json_strict(self.head_path)
        except StateStoreError as exc:
            raise UsageLedgerError(str(exc)) from exc
        if not isinstance(raw, dict):
            raise UsageLedgerError("call head must be a JSON object")
        expected = set(_genesis_head())
        if set(raw) != expected:
            raise UsageLedgerError(
                "call head fields are invalid "
                f"(missing={sorted(expected - set(raw))}, "
                f"unknown={sorted(set(raw) - expected)})")
        if raw["schema_version"] != CALL_HEAD_SCHEMA:
            raise UsageLedgerError(
                f"unsupported call head schema {raw['schema_version']!r}")
        if not isinstance(raw["head_hash"], str) or not _HEX64.fullmatch(
                raw["head_hash"]):
            raise UsageLedgerError("call head hash is invalid")
        if isinstance(raw["records"], bool) or not isinstance(
                raw["records"], int) or raw["records"] < 0:
            raise UsageLedgerError("call head record count is invalid")
        if not isinstance(raw["call_ids"], list) or not all(
                isinstance(item, str) and item for item in raw["call_ids"]):
            raise UsageLedgerError("call head call ids are invalid")
        if len(set(raw["call_ids"])) != len(raw["call_ids"]):
            raise UsageLedgerError("call head contains duplicate call ids")
        return raw

    def head_hash(self) -> str:
        return str(self.load_head()["head_hash"])

    def load_records(self) -> list[dict[str, Any]]:
        from guardbound.trust.store import StateStoreError, strict_jsonl

        try:
            return strict_jsonl(self.ledger_path)
        except StateStoreError as exc:
            raise UsageLedgerError(str(exc)) from exc

    def append(
        self,
        private_key: Ed25519PrivateKey,
        call: UsageCall,
        *,
        anchor: attestation.TrustAnchor | None = None,
    ) -> SignedUsageCall:
        """Sign, verify, persist, and advance the head atomically."""
        from guardbound.trust.store import (
            StateStoreError,
            append_line_durable,
            atomic_write_json,
            exclusive_lock,
        )

        with exclusive_lock(self._lock_path):
            head = self.load_head()
            if head["experiment_id"] is not None and (
                    call.experiment_id != head["experiment_id"]):
                raise UsageLedgerError(
                    "usage call belongs to a different experiment than this "
                    "ledger")
            if head["run_id"] is not None and call.run_id != head["run_id"]:
                raise UsageLedgerError(
                    "usage call belongs to a different run than this ledger")
            if call.call_id in head["call_ids"]:
                raise UsageLedgerError(
                    f"duplicate call id {call.call_id!r}; a retried call must "
                    "use a new id and be accounted separately")
            signed = issue_usage_call(
                private_key, call, previous_record_hash=head["head_hash"])
            if anchor is not None:
                verify_usage_call(
                    signed, anchor,
                    expected_previous_hash=head["head_hash"])
            line = _canonical(signed.to_dict()) + b"\n"
            try:
                append_line_durable(self.ledger_path, line)
                updated = {
                    "schema_version": CALL_HEAD_SCHEMA,
                    "head_hash": signed.record_hash(),
                    "records": int(head["records"]) + 1,
                    "call_ids": [*head["call_ids"], call.call_id],
                    "experiment_id": head["experiment_id"],
                    "run_id": head["run_id"],
                }
                atomic_write_json(self.head_path, updated)
            except StateStoreError as exc:
                raise UsageLedgerError(str(exc)) from exc
            return signed

    def verify(
        self, anchor: attestation.TrustAnchor,
    ) -> dict[str, Any]:
        """Verify the whole chain, including the durable head."""
        head = self.load_head()
        rows = self.load_records()
        if len(rows) != head["records"]:
            raise UsageLedgerError(
                f"call ledger has {len(rows)} record(s) but the head says "
                f"{head['records']}: truncated or extended ledger")
        previous = attestation.GENESIS_RECORD_HASH
        call_ids: list[str] = []
        for index, row in enumerate(rows):
            signed = verify_usage_call(
                row, anchor, expected_previous_hash=previous)
            if signed.call.call_id in call_ids:
                raise UsageLedgerError(
                    f"record {index}: duplicate call id {signed.call.call_id!r}")
            call_ids.append(signed.call.call_id)
            previous = signed.record_hash()
        if previous != head["head_hash"]:
            raise UsageLedgerError(
                "call chain head does not match the durable head file")
        if call_ids != head["call_ids"]:
            raise UsageLedgerError("call ids do not match the durable head")
        return {
            "records": len(rows),
            "head": previous,
            "calls": len(rows),
            "failed_calls": sum(
                1 for row in rows if not row.get("success", False)),
            "usage_unavailable_calls": sum(
                1 for row in rows if not row.get("usage_available", True)),
        }

    def totals(self) -> dict[str, Any]:
        """Aggregate the ledger without claiming an exact cost when unpriced."""
        rows = self.load_records()
        priced = [row for row in rows if row.get("estimated_cost") is not None]
        unpriced = len(rows) - len(priced)
        return {
            "calls": len(rows),
            "failed_calls": sum(1 for row in rows if not row.get("success")),
            "usage_unavailable_calls": sum(
                1 for row in rows if not row.get("usage_available", True)),
            "input_tokens": sum(int(row.get("input_tokens", 0)) for row in rows),
            "output_tokens": sum(int(row.get("output_tokens", 0)) for row in rows),
            "total_tokens": sum(int(row.get("total_tokens", 0)) for row in rows),
            "estimated_cost_usd": (
                round(sum(float(row["estimated_cost"]) for row in priced), 8)
                if unpriced == 0 else None),
            "priced_calls": len(priced),
            "unpriced_calls": unpriced,
            "cost_basis": (
                "rate_card" if priced and unpriced == 0 else "partial_or_unavailable"),
        }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
