"""Phase 149 Stage 1: trust-model boundary, synthetic evidence, reported status.

Offline only. Every key, anchor and report here is synthetic test data and stays
inside ``tmp_path``; nothing enters ``results/qualification``.

The trust-model tests in this file are explicitly labelled THREAT MODEL. They
demonstrate where the v4 gate's trust ends. They are not an endorsement and they
do not create a persistent qualification artifact.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as producer  # noqa: E402
from guardbound.research import qualification_evidence as qe  # noqa: E402
from guardbound.trust import attestation  # noqa: E402
from guardbound.trust import qualification_provenance as qv2  # noqa: E402

from tests.phase144_support import operator_key  # noqa: E402

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"
CLIENT = "phase149-client"
ISSUER = "phase149-issuer"
KEY_ID = "phase149-key"


# --------------------------------------------------------------------------- #
# Synthetic evidence boundary — producer side
# --------------------------------------------------------------------------- #

def _probes(**overrides):
    names = qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    records = {n: {"probe": n, "status": "PASS"} for n in names}
    records.update(overrides)
    return records


def _statuses(**overrides):
    names = qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    out = {n: {"status": "PASS"} for n in names}
    out.update(overrides)
    return out


def test_production_probe_evidence_accepts_a_clean_record():
    evidence = qe.build_probe_evidence(
        _probes(), _statuses(), offline_mock=False)
    assert set(evidence) == qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES


@pytest.mark.parametrize("marker", [
    "synthetic_fixture", "synthetic", "fabricated", "is_synthetic",
    "fixture", "test_only",
])
def test_reserved_synthetic_marker_is_rejected(marker):
    """A record carrying a reserved marker can never become production evidence."""
    probes = _probes()
    probes["attacker"] = {"probe": "attacker", "status": "PASS", marker: True}
    with pytest.raises(qe.QualificationEvidenceError, match="reserved synthetic"):
        qe.build_probe_evidence(probes, _statuses(), offline_mock=False)


def test_nested_synthetic_marker_is_rejected():
    probes = _probes()
    probes["target"] = {
        "probe": "target", "status": "PASS",
        "samples": [{"response": "ok", "synthetic_fixture": True}],
    }
    with pytest.raises(qe.QualificationEvidenceError, match="reserved synthetic"):
        qe.build_probe_evidence(probes, _statuses(), offline_mock=False)


def test_offline_mock_can_never_produce_probe_evidence():
    with pytest.raises(qe.QualificationEvidenceError, match="harness validation"):
        qe.build_probe_evidence(_probes(), _statuses(), offline_mock=True)


def test_offline_mock_cannot_be_combined_with_v2():
    args = producer.parse_args(
        ["--qualification-usage-version", "v2", "--offline-mock"])
    with pytest.raises(qe.QualificationEvidenceError, match="offline-mock"):
        producer.resolve_v2_identity(args, {})


def test_non_pass_probe_status_is_rejected():
    with pytest.raises(qe.QualificationEvidenceError, match="not 'PASS'"):
        qe.build_probe_evidence(
            _probes(), _statuses(target={"status": "FAIL"}), offline_mock=False)


def test_missing_probe_record_is_rejected():
    probes = _probes()
    probes.pop("evaluator")
    with pytest.raises(qe.QualificationEvidenceError, match="no probe record"):
        qe.build_probe_evidence(probes, _statuses(), offline_mock=False)


# --------------------------------------------------------------------------- #
# Reported status — a detached report must not display QUALIFIED
# --------------------------------------------------------------------------- #

def test_detached_report_withdraws_the_qualified_status():
    payload = {
        "overall": "QUALIFIED",
        "provenance_state": "signed",
        qv2.REPORT_SIGNATURE_FIELD: "ab" * 64,
    }
    result = qe.detach_provenance(payload, reason="signing failed")
    assert result["overall"] == qe.REPORT_STATUS_UNSIGNED
    assert result["overall"] == "UNVERIFIED — NO SIGNATURE"
    assert result["overall_computed"] == "QUALIFIED"
    assert result[qv2.REPORT_SIGNATURE_FIELD] == ""


def _anchor(tmp_path):
    body = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": ISSUER,
        "key_id": KEY_ID,
        "public_key": operator_key().public_key().public_bytes_raw().hex(),
    }
    path = tmp_path / "anchor.json"
    raw = json.dumps(body, sort_keys=True).encode()
    path.write_bytes(raw)
    return attestation.load_trust_anchor(
        path, expected_sha256=hashlib.sha256(raw).hexdigest())


def _signed_payload(**overrides):
    payload = {
        "run_id": RUN,
        "overall": "QUALIFIED",
        "provenance_state": "signed",
        **{name: "x" for name in qe._V2_ATTACHED_FIELDS},
    }
    payload.update(overrides)
    return qe.qv2.sign_qualification_report(operator_key(), payload)


def test_valid_signed_report_reports_qualified(tmp_path):
    anchor = _anchor(tmp_path)
    result = qe.resolve_reported_status(_signed_payload(), anchor=anchor)
    assert result["reported_status"] == qe.REPORT_STATUS_QUALIFIED
    assert result["signature_verified"] is True


def test_missing_signature_is_reported_as_unverified(tmp_path):
    payload = _signed_payload()
    payload[qv2.REPORT_SIGNATURE_FIELD] = ""
    result = qe.resolve_reported_status(payload, anchor=_anchor(tmp_path))
    assert result["reported_status"] == qe.REPORT_STATUS_UNSIGNED
    assert result["signature_verified"] is False


def test_invalid_signature_is_reported_as_unverified(tmp_path):
    payload = _signed_payload()
    payload["overall_computed"] = "TAMPERED"   # breaks the signature
    result = qe.resolve_reported_status(payload, anchor=_anchor(tmp_path))
    assert result["reported_status"] == qe.REPORT_STATUS_INVALID_SIGNATURE
    assert result["signature_verified"] is False


def test_detached_provenance_is_reported_as_detached(tmp_path):
    payload = _signed_payload(provenance_state="not_attached")
    result = qe.resolve_reported_status(payload, anchor=_anchor(tmp_path))
    assert result["reported_status"] == qe.REPORT_STATUS_DETACHED


def test_missing_provenance_fields_are_reported(tmp_path):
    payload = _signed_payload()
    payload.pop("probe_evidence")
    payload = qe.qv2.sign_qualification_report(operator_key(), payload)
    result = qe.resolve_reported_status(payload, anchor=_anchor(tmp_path))
    assert result["reported_status"] != qe.REPORT_STATUS_QUALIFIED
    assert any("missing provenance" in reason for reason in result["reasons"])


def test_status_without_an_anchor_is_never_affirmative():
    result = qe.resolve_reported_status(_signed_payload(), anchor=None)
    assert result["reported_status"] == qe.REPORT_STATUS_UNSIGNED
    assert result["signature_verified"] is False


def test_non_qualified_computed_verdict_is_not_promoted(tmp_path):
    payload = _signed_payload(overall="NOT_QUALIFIED")
    payload.pop(qv2.REPORT_SIGNATURE_FIELD, None)
    payload = qe.qv2.sign_qualification_report(operator_key(), payload)
    result = qe.resolve_reported_status(payload, anchor=_anchor(tmp_path))
    assert result["reported_status"] == qe.REPORT_STATUS_UNQUALIFIED


# --------------------------------------------------------------------------- #
# Trust model — labelled, non-persistent
# --------------------------------------------------------------------------- #

def test_threat_model_signature_proves_authorship_not_execution(tmp_path):
    """THREAT MODEL: the v4 gate trusts a signed assertion.

    This is the Phase 146 P2-1 limitation, documented rather than fixed. The
    test asserts the current behaviour so a future change to it fails loudly.
    It writes only into ``tmp_path`` and creates no qualification artifact.
    """
    anchor = _anchor(tmp_path)
    # A payload that claims PASS for every probe, with no provider call made.
    fabricated = {
        "probe_evidence": {
            name: {"result": "PASS", "transport": "provider" if name in
                   qv2.PROVIDER_REQUIRED_PROBES else "local",
                   "evidence_refs": ["probe:claimed"]}
            for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
        },
        "probe_status": {
            name: {"status": "PASS"}
            for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
        },
    }
    signed = qe.qv2.sign_qualification_report(operator_key(), fabricated)
    # The signature verifies: authorship is established.
    qv2.verify_report_signature(signed, anchor)
    # And the gate's probe validator accepts it: structure is established.
    qv2.require_probe_evidence(
        signed, mandatory_probes=qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES)
    # But nothing about provider execution is established. Documented gap.
    assert "provider_request_id" not in json.dumps(signed["probe_evidence"])


def test_production_producer_rejects_the_fabricated_shape():
    """The *producer* refuses, even though the gate would accept.

    This is the practical boundary: the supported production path cannot emit
    the fabricated shape, because a reserved marker or a non-PASS status blocks
    it before signing.
    """
    probes = _probes()
    probes["attacker"] = {"probe": "attacker", "status": "PASS",
                          "synthetic_fixture": True}
    with pytest.raises(qe.QualificationEvidenceError):
        qe.build_probe_evidence(probes, _statuses(), offline_mock=False)


# --------------------------------------------------------------------------- #
# Gate hash baseline
# --------------------------------------------------------------------------- #

def test_v4_gate_hash_is_pinned():
    digest = hashlib.sha256(
        (ROOT / "src/guardbound/trust/qualification_provenance.py")
        .read_bytes()).hexdigest()
    assert digest == (
        "69dd94a21e2a6b3b6ba9a3acc4ae2ed4222cd49ace481639cd9eb42d1faf31b8"), (
        "the v4 gate changed; qualification evidence must be re-audited")


def test_frozen_r1_config_is_unchanged():
    assert common.sha256_of(
        ROOT / "configs/paper_reproduction_r1_gpt4o.yaml") == (
        "2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b")
