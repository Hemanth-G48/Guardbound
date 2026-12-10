"""Phase 140 — v4 qualification provenance enforcement.

The fixtures are synthetic v4 reports signed with the public test key in
``tests.phase140_support``. No paid probe, provider call, or real qualification
report is produced. These tests establish the gate's behaviour, not that a
trusted qualification run occurred.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
from guardbound.trust import attestation  # noqa: E402
from guardbound.trust import qualification_provenance as qv2  # noqa: E402
from tests import phase140_support  # noqa: E402
from tests.phase95_support import attach_usage_evidence, usage_row  # noqa: E402
from tests.test_phase36_implementation import (  # noqa: E402
    _pilot_cfg,
    _qualified_payload,
)

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"


def _path(tmp_path: Path) -> Path:
    return tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json"


def _valid_report(tmp_path: Path, *, payload=None, rows=None):
    payload = payload or _qualified_payload()
    path = _path(tmp_path)
    attach_usage_evidence(
        path, payload, run_id=RUN, arm=ARM, tag=TAG, rows=rows)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path, payload


def _rewrite(tmp_path: Path, payload: dict, *, sign=True) -> Path:
    path = _path(tmp_path)
    if sign:
        payload = phase140_support.sign_report(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _gate(path: Path):
    return common.require_qualification(_pilot_cfg(), path)


# --------------------------------------------------------------------------- #
# Positive control
# --------------------------------------------------------------------------- #

def test_signed_v2_report_is_accepted(tmp_path):
    path, _payload = _valid_report(tmp_path)
    block = _gate(path)
    assert block["overall"] == "QUALIFIED"
    assert block["service_identity"] == phase140_support.TEST_SERVICE_IDENTITY
    assert block["issuer_key_id"] == phase140_support.TEST_KEY_ID
    assert block["usage_chain_head"]
    assert block["provenance"]["identity"]["capability_id"]
    assert block["usage_evidence"]["usage_version"] == (
        qv2.QUALIFICATION_USAGE_V2)


# --------------------------------------------------------------------------- #
# Legacy / missing provenance
# --------------------------------------------------------------------------- #

def test_legacy_v1_report_is_rejected(tmp_path):
    path = tmp_path / f"{TAG}.{ARM}.qualification.json"
    path.write_text(json.dumps({"overall": "QUALIFIED"}), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="legacy v1"):
        _gate(path)


def test_legacy_v1_usage_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["usage_evidence"]["usage_version"] = (
        qv2.QUALIFICATION_USAGE_V1)
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="v1|v2|signed"):
        _gate(path)


def test_missing_service_signature_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload.pop("service_signature")
    _rewrite(tmp_path, payload, sign=False)
    with pytest.raises(common.QualificationError, match="signature"):
        _gate(path)


def test_missing_capability_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload.pop("capability")
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="capability"):
        _gate(path)


def test_missing_chain_head_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload.pop("usage_chain_head")
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="chain|invalid"):
        _gate(path)


def test_missing_probe_evidence_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload.pop("probe_evidence")
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="probe_evidence"):
        _gate(path)


def test_incomplete_mandatory_probe_set_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["probe_evidence"].pop("candidate_filter")
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="probe"):
        _gate(path)


# --------------------------------------------------------------------------- #
# Signatures, identity, and keys
# --------------------------------------------------------------------------- #

def test_attacker_signed_report_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    attacker = Ed25519PrivateKey.generate()
    payload = qv2.sign_qualification_report(attacker, payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="signature"):
        _gate(path)


def test_attacker_signed_usage_record_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    attacker = Ed25519PrivateKey.generate()
    record = payload["usage_evidence"]
    # Rewrite the first row's signed record with an attacker signature.
    usage_path = Path(payload["usage_jsonl"])
    rows = [json.loads(line) for line in usage_path.read_text(
        encoding="utf-8").splitlines()]
    original = attestation.ServiceUsageRecord.from_dict(
        rows[0][qv2.USAGE_RECORD_FIELD])
    forged = attestation.issue_usage_record(
        attacker,
        capability_id=original.capability_id,
        service_identity=original.service_identity,
        client_identity=original.client_identity,
        operation=original.operation,
        timestamp=original.timestamp,
        request_id=original.request_id,
        result=original.result,
        previous_record_hash=original.previous_record_hash,
        record_id=original.record_id,
    )
    rows[0][qv2.USAGE_RECORD_FIELD] = {
        **forged.payload(), "signature": forged.signature}
    raw = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    usage_path.write_text(raw, encoding="utf-8")
    payload["usage_evidence"]["sha256"] = hashlib.sha256(
        usage_path.read_bytes()).hexdigest()
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="signature|invalid"):
        _gate(path)


def test_invalid_service_identity_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["service_identity"] = "attacker-service"
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="service identity|invalid"):
        _gate(path)


def test_expired_capability_is_rejected(tmp_path):
    payload = _qualified_payload()
    phase140_support.prepare_report_provenance(payload)
    now = datetime.now(timezone.utc)
    expired = phase140_support.issue_test_capability(
        subject_identity=payload["client_identity"],
        scope=payload["probe_spec_version"],
        issued_at=(now - timedelta(hours=2)).isoformat(),
        expires_at=(now - timedelta(hours=1)).isoformat(),
        capability_id="expired-cap",
    )
    payload["capability_id"] = expired.capability_id
    payload["capability"] = {
        **expired.payload(), "signature": expired.signature}
    path, payload = _valid_report(tmp_path, payload=payload)
    with pytest.raises(common.QualificationError, match="expired"):
        _gate(path)


def test_expired_report_is_rejected(tmp_path):
    payload = _qualified_payload()
    now = datetime.now(timezone.utc)
    payload["issued_at"] = (now - timedelta(hours=3)).isoformat()
    payload["expires_at"] = (now - timedelta(hours=2)).isoformat()
    path, _payload = _valid_report(tmp_path, payload=payload)
    with pytest.raises(common.QualificationError, match="expired"):
        _gate(path)


def test_missing_anchor_is_rejected(tmp_path, monkeypatch):
    path, _payload = _valid_report(tmp_path)
    monkeypatch.delenv(attestation.ANCHOR_PATH_ENV, raising=False)
    monkeypatch.delenv(attestation.ANCHOR_SHA256_ENV, raising=False)
    with pytest.raises(common.QualificationError, match="anchor"):
        _gate(path)


def test_anchor_digest_mismatch_is_rejected(tmp_path, monkeypatch):
    path, _payload = _valid_report(tmp_path)
    monkeypatch.setenv(attestation.ANCHOR_SHA256_ENV, "0" * 64)
    with pytest.raises(common.QualificationError, match="SHA-256"):
        _gate(path)


# --------------------------------------------------------------------------- #
# Model identity / probes / usage
# --------------------------------------------------------------------------- #

def test_model_identity_mismatch_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["model_identity"]["configuration_sha256"] = "0" * 64
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="configuration_sha256"):
        _gate(path)


def test_mock_transport_is_rejected(tmp_path):
    payload = _qualified_payload()
    row = usage_row(RUN, ARM, transport="offline_mock")
    path, _payload = _valid_report(tmp_path, payload=payload, rows=[row])
    with pytest.raises(
            common.QualificationError, match="transport|mock|invalid"):
        _gate(path)


def test_duplicate_request_ids_are_rejected(tmp_path):
    payload = _qualified_payload()
    rows = [
        usage_row(RUN, ARM, request_id="same"),
        usage_row(RUN, ARM, request_id="same"),
    ]
    path, _payload = _valid_report(tmp_path, payload=payload, rows=rows)
    with pytest.raises(common.QualificationError, match="duplicate|invalid"):
        _gate(path)


def test_mismatched_sidecar_hash_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["usage_evidence"]["sha256"] = "0" * 64
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="sha256"):
        _gate(path)


def test_usage_totals_mismatch_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["usage"]["total_tokens"] += 1
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="total_tokens"):
        _gate(path)


def test_report_tamper_after_signing_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    payload["operator_note"] = "added after the service signed the report"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="signature"):
        _gate(path)


def test_unsigned_usage_row_is_rejected(tmp_path):
    path, payload = _valid_report(tmp_path)
    usage_path = Path(payload["usage_jsonl"])
    rows = [json.loads(line) for line in usage_path.read_text(
        encoding="utf-8").splitlines()]
    rows[0][qv2.USAGE_RECORD_FIELD].pop("signature")
    usage_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8")
    payload["usage_evidence"]["sha256"] = hashlib.sha256(
        usage_path.read_bytes()).hexdigest()
    _rewrite(tmp_path, payload)
    with pytest.raises(common.QualificationError, match="signature|invalid"):
        _gate(path)


def test_no_v4_report_was_produced_in_this_phase():
    reports = list((ROOT / "results/qualification").glob("*.v4.json"))
    assert reports == []
