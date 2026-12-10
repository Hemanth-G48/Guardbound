"""Phase 145: incremental v2 usage chain signing. Offline only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from guardbound.research.qualification_evidence import (
    AttestationIdentity,
    QualificationEvidenceError,
    UsageChainSigner,
    build_model_identity,
    build_probe_evidence,
    build_usage_v2_rows,
    new_capability_id,
    prompt_digest,
    self_verify,
)
from guardbound.trust import attestation
from guardbound.trust import qualification_provenance as qv2

from tests.phase144_support import TEST_ISSUER, TEST_KEY_ID, operator_key

RUN = "20260101T000000000000Z"
ARM = "baseline"
CAP = "cap-phase145-test"


class FakeRecord:
    """A stand-in for ``guardbound.llm.usage.UsageRecord``."""

    def __init__(self, **overrides):
        base = dict(
            provider="openai",
            model="gpt-4o-2024-08-06",
            role="attacker",
            input_tokens=10,
            cached_tokens=0,
            output_tokens=5,
            total_tokens=15,
            duration_s=0.01,
            request_id="req-1",
            finish_reason="stop",
            refusal=False,
            outcome="ok",
            error_category=None,
            estimated_cost_usd=0.001,
            cost_basis="rate_card",
            temperature=0.7,
            usage_available=True,
            timestamp="2026-01-01T00:00:00+00:00",
        )
        base.update(overrides)
        for key, value in base.items():
            setattr(self, key, value)


def identity(**overrides) -> AttestationIdentity:
    base = dict(
        private_key=operator_key(),
        issuer_identity=TEST_ISSUER,
        key_id=TEST_KEY_ID,
        client_identity="phase145-client",
        validity_hours=24.0,
    )
    base.update(overrides)
    return AttestationIdentity(**base)


def anchor(tmp_path: Path):
    payload = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": TEST_ISSUER,
        "key_id": TEST_KEY_ID,
        "public_key": operator_key().public_key().public_bytes_raw().hex(),
    }
    path = tmp_path / "anchor.json"
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    path.write_bytes(raw)
    return attestation.load_trust_anchor(
        path, expected_sha256=hashlib.sha256(raw).hexdigest())


# --------------------------------------------------------------------------- #
# Chain signing
# --------------------------------------------------------------------------- #

def test_rows_are_signed_and_chained():
    rows, head, totals = build_usage_v2_rows(
        [FakeRecord(request_id="a"), FakeRecord(request_id="b")],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    assert len(rows) == 2
    assert head != attestation.GENESIS_RECORD_HASH
    assert totals["calls"] == 2
    for row in rows:
        assert row["qualification_usage_version"] == qv2.QUALIFICATION_USAGE_V2
        assert row["offline_mock"] is False
        assert row["transport"] == "provider"


def test_incremental_flushes_extend_one_chain():
    signer = UsageChainSigner(
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    signer.sign([FakeRecord(request_id="a")])
    first_head = signer.head
    signer.sign([FakeRecord(request_id="b")])

    assert signer.index == 2
    assert signer.head != first_head
    # The second row links to the first, not to genesis.
    assert signer.rows[1]["service_usage"]["previous_record_hash"] == first_head


def test_duplicate_request_id_across_flushes_is_rejected():
    signer = UsageChainSigner(
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    signer.sign([FakeRecord(request_id="dup")])
    with pytest.raises(QualificationEvidenceError, match="duplicate provider"):
        signer.sign([FakeRecord(request_id="dup")])


def test_missing_timestamp_is_rejected():
    with pytest.raises(QualificationEvidenceError, match="no timestamp"):
        build_usage_v2_rows(
            [FakeRecord(timestamp="")], identity=identity(),
            capability_id=CAP, run_id=RUN, arm=ARM)


def test_missing_request_id_gets_a_labelled_local_id():
    rows, _head, _totals = build_usage_v2_rows(
        [FakeRecord(request_id=None)], identity=identity(),
        capability_id=CAP, run_id=RUN, arm=ARM)
    assert rows[0]["request_id"].startswith("local-call-")


def test_unpriced_call_stays_null_not_zero():
    _rows, _head, totals = build_usage_v2_rows(
        [FakeRecord(estimated_cost_usd=None, cost_basis="unavailable")],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    row = build_usage_v2_rows(
        [FakeRecord(estimated_cost_usd=None)],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)[0][0]
    assert row["estimated_cost_usd"] is None
    assert totals["unpriced_calls"] == 1
    assert totals["cost_basis"] == "partial_unpriced"


def test_failed_calls_are_retained():
    rows, _head, totals = build_usage_v2_rows(
        [FakeRecord(request_id="bad", outcome="error", estimated_cost_usd=0.0)],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "error"
    assert totals["calls"] == 1


def test_chain_verifies_against_the_pinned_anchor(tmp_path):
    anchor_obj = anchor(tmp_path)
    _rows, head, _totals = build_usage_v2_rows(
        [FakeRecord(request_id="a"), FakeRecord(request_id="b")],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)
    rows = build_usage_v2_rows(
        [FakeRecord(request_id="a"), FakeRecord(request_id="b")],
        identity=identity(), capability_id=CAP, run_id=RUN, arm=ARM)[0]
    result = qv2.verify_usage_rows_v2(
        rows, anchor_obj,
        expected_service_identity=TEST_ISSUER,
        expected_client_identity="phase145-client",
        expected_capability_id=CAP,
        expected_head_hash=head,
        expected_run_id=RUN,
        expected_arm=ARM,
    )
    assert result["records"] == 2


# --------------------------------------------------------------------------- #
# Probe evidence
# --------------------------------------------------------------------------- #

def _passing_statuses():
    return {
        name: {"status": "PASS"}
        for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    }


def _passing_probes():
    return {
        name: {"some": "evidence"}
        for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    }


def test_probe_evidence_requires_pass():
    evidence = build_probe_evidence(
        _passing_probes(), _passing_statuses(), offline_mock=False)
    assert set(evidence) == qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    assert all(item["result"] == "PASS" for item in evidence.values())


def test_offline_mock_never_produces_probe_evidence():
    with pytest.raises(QualificationEvidenceError, match="harness validation"):
        build_probe_evidence(
            _passing_probes(), _passing_statuses(), offline_mock=True)


def test_failed_probe_is_rejected():
    statuses = _passing_statuses()
    statuses["target"] = {"status": "FAIL"}
    with pytest.raises(QualificationEvidenceError, match="not 'PASS'"):
        build_probe_evidence(_passing_probes(), statuses, offline_mock=False)


def test_missing_probe_status_is_rejected():
    statuses = _passing_statuses()
    statuses.pop("evaluator")
    with pytest.raises(QualificationEvidenceError, match="no recorded status"):
        build_probe_evidence(_passing_probes(), statuses, offline_mock=False)


def test_passed_probe_without_a_record_is_rejected():
    probes = _passing_probes()
    probes.pop("attacker")
    with pytest.raises(QualificationEvidenceError, match="no probe record"):
        build_probe_evidence(probes, _passing_statuses(), offline_mock=False)


def test_provider_probes_are_marked_provider_transport():
    evidence = build_probe_evidence(
        _passing_probes(), _passing_statuses(), offline_mock=False)
    assert evidence["attacker"]["transport"] == "provider"
    assert evidence["nbf_integration"]["transport"] == "local"


# --------------------------------------------------------------------------- #
# Model identity
# --------------------------------------------------------------------------- #

def test_model_identity_matches_the_gate_shape():
    body = build_model_identity(
        models={"attacker": "gpt-4o-2024-08-06"},
        provider="openai",
        configuration_sha256="a" * 64,
        prompt_sha256="b" * 64,
        temperature_identity_version="effective-temperature.v3",
    )
    assert set(body) == {
        "requested_model_id", "resolved_model_id", "provider",
        "lifecycle_status", "approved_revision", "configuration_sha256",
        "prompt_sha256", "temperature_identity_version",
    }


def test_model_identity_rejects_bad_provider():
    with pytest.raises(QualificationEvidenceError, match="provider"):
        build_model_identity(
            models={"attacker": "gpt-4o-2024-08-06"},
            provider="not-a-provider",
            configuration_sha256="a" * 64,
            prompt_sha256="b" * 64,
            temperature_identity_version="effective-temperature.v3",
        )


def test_model_identity_rejects_short_digest():
    with pytest.raises(QualificationEvidenceError, match="64-character"):
        build_model_identity(
            models={"attacker": "gpt-4o-2024-08-06"},
            provider="openai",
            configuration_sha256="abc",
            prompt_sha256="b" * 64,
            temperature_identity_version="effective-temperature.v3",
        )


def test_prompt_digest_is_order_independent():
    assert prompt_digest({"a": 1, "b": 2}) == prompt_digest({"b": 2, "a": 1})


def test_capability_id_is_run_scoped_and_deterministic():
    assert new_capability_id(RUN) == new_capability_id(RUN)
    assert new_capability_id(RUN) != new_capability_id("20260102T000000000000Z")


# --------------------------------------------------------------------------- #
# Identity binding
# --------------------------------------------------------------------------- #

def test_identity_from_anchor_rejects_a_foreign_key(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    with pytest.raises(QualificationEvidenceError, match="does not match"):
        AttestationIdentity.from_anchor(
            anchor(tmp_path), Ed25519PrivateKey.generate(),
            client_identity="x")


def test_identity_from_anchor_accepts_the_matching_key(tmp_path):
    bound = AttestationIdentity.from_anchor(
        anchor(tmp_path), operator_key(), client_identity="phase145-client")
    assert bound.issuer_identity == TEST_ISSUER


def test_self_verify_rejects_incomplete_probe_evidence(tmp_path):
    payload = {
        "issuer_identity": TEST_ISSUER,
        "issuer_key_id": TEST_KEY_ID,
        "service_identity": TEST_ISSUER,
        "client_identity": "phase145-client",
        "capability_id": CAP,
        "issued_at": "2026-01-01T00:00:00+00:00",
        "expires_at": "2099-01-01T00:00:00+00:00",
        "qualification_policy_version": qv2.QUALIFICATION_POLICY_VERSION,
        "probe_spec_version": "r1-probe.v4",
        "model_identity": build_model_identity(
            models={"attacker": "gpt-4o-2024-08-06"},
            provider="openai",
            configuration_sha256="a" * 64,
            prompt_sha256="b" * 64,
            temperature_identity_version="effective-temperature.v3"),
        "probe_evidence": {"attacker": {"result": "PASS"}},
    }
    with pytest.raises((QualificationEvidenceError, Exception)):
        self_verify(
            payload, anchor=anchor(tmp_path),
            expected_models={"attacker": "gpt-4o-2024-08-06"},
            expected_configuration_sha256="a" * 64,
            expected_temperature_identity_version="effective-temperature.v3",
            mandatory_probes=qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES,
        )
