"""Service-owned signed usage evidence with a durable hash chain.

The client never writes here. The service signs every record with its pinned
Ed25519 key, appends it to the ledger, and only then advances the durable chain
head. A missing or inconsistent head stops the service; a record is never
acknowledged before both the ledger row and the head are durable.

Rollback of the *entire* store (ledger plus head) cannot be detected by the
store alone. The qualification report and the operator's expected-head
configuration pin the head independently; verification accepts an
``expected_head_hash`` for exactly that reason.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.trust import attestation
from guardbound.trust.store import (
    StateStoreError,
    append_line_durable,
    atomic_write_json,
    canonical_json_bytes,
    exclusive_lock,
    read_json_strict,
    strict_jsonl,
)

EVIDENCE_HEAD_SCHEMA = "guardbound-evidence-head.v1"
LEDGER_FILENAME = "usage.jsonl"
HEAD_FILENAME = "usage-head.json"


class EvidenceStoreError(StateStoreError):
    """The service-owned evidence store is missing, corrupt, or unwritable."""


@dataclass(frozen=True)
class EvidenceHead:
    schema_version: str
    head_hash: str
    records: int
    record_ids: tuple[str, ...]
    request_ids: tuple[str, ...]
    capability_ids: tuple[str, ...]


def _genesis_head() -> dict[str, Any]:
    return {
        "schema_version": EVIDENCE_HEAD_SCHEMA,
        "head_hash": attestation.GENESIS_RECORD_HASH,
        "records": 0,
        "record_ids": [],
        "request_ids": [],
        "capability_ids": [],
    }


def _validate_head(value: Any, path: Path) -> EvidenceHead:
    if not isinstance(value, dict):
        raise EvidenceStoreError(f"evidence head must be a JSON object: {path}")
    expected = set(_genesis_head())
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown or missing:
        raise EvidenceStoreError(
            f"evidence head fields are invalid (missing={sorted(missing)}, "
            f"unknown={sorted(unknown)}): {path}")
    if value.get("schema_version") != EVIDENCE_HEAD_SCHEMA:
        raise EvidenceStoreError(
            f"unsupported evidence head schema {value.get('schema_version')!r}: "
            f"{path}")
    head_hash = value.get("head_hash")
    if not isinstance(head_hash, str) or not attestation._HEX64.fullmatch(head_hash):
        raise EvidenceStoreError(f"evidence head hash is invalid: {path}")
    records = value.get("records")
    if isinstance(records, bool) or not isinstance(records, int) or records < 0:
        raise EvidenceStoreError(f"evidence head record count is invalid: {path}")
    parsed_lists: dict[str, tuple[str, ...]] = {}
    for key in ("record_ids", "request_ids", "capability_ids"):
        items = value.get(key)
        if not isinstance(items, list) or not all(
                isinstance(item, str) and item for item in items):
            raise EvidenceStoreError(f"evidence head {key} is invalid: {path}")
        if len(set(items)) != len(items):
            raise EvidenceStoreError(
                f"evidence head {key} contains duplicates: {path}")
        parsed_lists[key] = tuple(items)
    return EvidenceHead(
        schema_version=EVIDENCE_HEAD_SCHEMA,
        head_hash=head_hash,
        records=records,
        record_ids=parsed_lists["record_ids"],
        request_ids=parsed_lists["request_ids"],
        capability_ids=parsed_lists["capability_ids"],
    )


def initialize_evidence_store(directory: str | Path) -> EvidenceHead:
    """Create an empty service-owned evidence store explicitly."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    head_path = directory / HEAD_FILENAME
    ledger_path = directory / LEDGER_FILENAME
    if head_path.exists():
        raise EvidenceStoreError(
            f"evidence store already initialized; refusing to replace it: "
            f"{head_path}")
    if ledger_path.exists() and ledger_path.stat().st_size:
        raise EvidenceStoreError(
            f"evidence ledger exists without a head; refusing to adopt it: "
            f"{ledger_path}")
    if not ledger_path.exists():
        ledger_path.write_bytes(b"")
    head = _genesis_head()
    atomic_write_json(head_path, head)
    return _validate_head(head, head_path)


class SignedEvidenceStore:
    """Append-only, service-signed usage ledger with a durable head."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.ledger_path = self.directory / LEDGER_FILENAME
        self.head_path = self.directory / HEAD_FILENAME
        self._lock_path = self.head_path.with_name(self.head_path.name + ".lock")

    def load_head(self) -> EvidenceHead:
        return _validate_head(read_json_strict(self.head_path), self.head_path)

    def load_records(self) -> list[attestation.ServiceUsageRecord]:
        rows = strict_jsonl(self.ledger_path)
        records: list[attestation.ServiceUsageRecord] = []
        for index, row in enumerate(rows):
            try:
                records.append(attestation.ServiceUsageRecord.from_dict(row))
            except attestation.AttestationError as exc:
                raise EvidenceStoreError(
                    f"evidence ledger row {index} is invalid: {exc}") from exc
        return records

    def load(self) -> tuple[EvidenceHead, list[attestation.ServiceUsageRecord]]:
        head = self.load_head()
        records = self.load_records()
        if len(records) != head.records:
            raise EvidenceStoreError(
                f"evidence ledger has {len(records)} record(s) but the durable "
                f"head says {head.records}: truncated or extended ledger")
        previous = attestation.GENESIS_RECORD_HASH
        record_ids: list[str] = []
        request_ids: list[str] = []
        capability_ids: list[str] = []
        for index, record in enumerate(records):
            if record.previous_record_hash != previous:
                raise EvidenceStoreError(
                    f"evidence ledger row {index} does not link to the previous "
                    "record")
            previous = record.record_hash()
            record_ids.append(record.record_id)
            request_ids.append(record.request_id)
            capability_ids.append(record.capability_id)
        if previous != head.head_hash:
            raise EvidenceStoreError(
                "evidence chain head does not match the durable head file")
        if tuple(record_ids) != head.record_ids:
            raise EvidenceStoreError("evidence record ids do not match the head")
        if tuple(request_ids) != head.request_ids:
            raise EvidenceStoreError("evidence request ids do not match the head")
        if tuple(dict.fromkeys(capability_ids)) != head.capability_ids:
            raise EvidenceStoreError(
                "evidence capability ids do not match the head")
        return head, records

    def head_hash(self) -> str:
        return self.load_head().head_hash

    def verify(
        self,
        anchor: attestation.TrustAnchor,
        *,
        expected_service_identity: str,
        expected_client_identity: str | None = None,
        expected_capability_id: str | None = None,
        expected_head_hash: str | None = None,
        revoked_capability_ids: Iterable[str] = (),
    ) -> dict[str, Any]:
        head, records = self.load()
        if expected_head_hash is not None and expected_head_hash != head.head_hash:
            raise EvidenceStoreError(
                "evidence store head does not match the expected pinned head")
        try:
            return attestation.verify_usage_chain(
                records,
                anchor,
                expected_service_identity=expected_service_identity,
                expected_client_identity=expected_client_identity,
                expected_capability_id=expected_capability_id,
                expected_head_hash=head.head_hash,
                revoked_capability_ids=revoked_capability_ids,
            )
        except attestation.AttestationError as exc:
            raise EvidenceStoreError(f"evidence chain verification failed: {exc}") from exc

    def append(
        self,
        record: attestation.ServiceUsageRecord,
        *,
        anchor: attestation.TrustAnchor | None = None,
    ) -> str:
        """Persist a signed record and advance the head, or raise.

        When ``anchor`` is supplied, the record's service signature and service
        identity are verified before anything is written.
        """
        if not isinstance(record, attestation.ServiceUsageRecord):
            raise EvidenceStoreError("append requires a ServiceUsageRecord")
        try:
            signature = bytes.fromhex(record.signature or "")
        except ValueError as exc:
            raise EvidenceStoreError(
                "append requires a hexadecimal Ed25519 signature") from exc
        if len(signature) != 64:
            raise EvidenceStoreError("append requires a signed record")
        if anchor is not None:
            if record.service_identity != anchor.issuer_identity:
                raise EvidenceStoreError(
                    "record service identity does not match the pinned anchor")
            try:
                anchor.public_key.verify(
                    signature, record.canonical_payload())
            except Exception as exc:  # InvalidSignature
                raise EvidenceStoreError(
                    "record signature is not from the pinned service key") from exc
        with exclusive_lock(self._lock_path):
            head, records = self.load()
            if record.previous_record_hash != head.head_hash:
                raise EvidenceStoreError(
                    "record does not link to the current durable chain head")
            if record.request_id in head.request_ids:
                raise EvidenceStoreError("duplicate request id")
            if record.record_id in head.record_ids:
                raise EvidenceStoreError("duplicate record id")
            if any(record.record_id == item.record_id for item in records):
                raise EvidenceStoreError("duplicate record id")
            line = canonical_json_bytes(
                {**record.payload(), "signature": record.signature}) + b"\n"
            append_line_durable(self.ledger_path, line)
            updated = {
                "schema_version": EVIDENCE_HEAD_SCHEMA,
                "head_hash": record.record_hash(),
                "records": head.records + 1,
                "record_ids": [*head.record_ids, record.record_id],
                "request_ids": [*head.request_ids, record.request_id],
                "capability_ids": list(dict.fromkeys(
                    [*head.capability_ids, record.capability_id])),
            }
            atomic_write_json(self.head_path, updated)
            return record.record_hash()

    def issue_and_append(
        self,
        private_key: Ed25519PrivateKey,
        *,
        capability_id: str,
        service_identity: str,
        client_identity: str,
        operation: str,
        request_id: str,
        result: str,
        now: datetime | None = None,
        record_id: str | None = None,
        anchor: attestation.TrustAnchor | None = None,
    ) -> attestation.ServiceUsageRecord:
        instant = now or datetime.now(timezone.utc)
        if instant.tzinfo is None:
            raise EvidenceStoreError("usage timestamp must be timezone-aware")
        record = attestation.issue_usage_record(
            private_key,
            capability_id=capability_id,
            service_identity=service_identity,
            client_identity=client_identity,
            operation=operation,
            timestamp=instant.astimezone(timezone.utc).isoformat(),
            request_id=request_id,
            result=result,
            previous_record_hash=self.head_hash(),
            record_id=record_id,
        )
        self.append(record, anchor=anchor)
        return record
