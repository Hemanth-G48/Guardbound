"""Phase 136 — qualification-provenance threat-model characterization tests.

WHY THESE TESTS ASSERT INSECURITY
---------------------------------
Phase 136 was asked to implement trusted usage provenance. Inspection showed the
current architecture cannot support it: there is no trust anchor. Rather than
implement a weak substitute, these tests *characterize the present state* so the
gap is recorded mechanically and cannot be mistaken for a satisfied property.

Every test whose name starts with ``test_defect_`` asserts that a threat-model row
is currently **unmitigated**. When the approved design is implemented, those tests
will fail: that is intentional, and the failure is the signal to update them to
assert the new guarantee.

Nothing here executes a provider call, a qualification probe, or an attack. The
cryptography is local (Ed25519), the ledger writes go to temp directories, and no
secret is printed.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
from guardbound.llm import paid_authorization as pa  # noqa: E402

crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
Ed25519PrivateKey = crypto.Ed25519PrivateKey


def _usage_row(**overrides) -> dict:
    """A structurally valid qualification usage row (schema-valid, unprovenanced)."""
    row = {
        "provider": "openai",
        "model": "gpt-4o-2024-08-06",
        "role": "attacker",
        "endpoint": "/v1/chat/completions",
        "input_tokens": 10,
        "cached_tokens": 0,
        "output_tokens": 2,
        "total_tokens": 12,
        "duration_s": 0.01,
        "request_id": "synthetic-1",
        "finish_reason": "stop",
        "refusal": False,
        "outcome": "ok",
        "error_category": None,
        "error_message": None,
        "estimated_cost_usd": 0.0,
        "cost_basis": "rate_card",
        "temperature": 0.7,
        "json_format": True,
        "usage_available": True,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "qualification_run_id": "20260101T000000Z",
        "qualification_arm": "baseline",
        "qualification_usage_version": common.QUALIFICATION_USAGE_VERSION,
    }
    row.update(overrides)
    return row


# --------------------------------------------------------------------------- #
# TM-1  Schema validity ≠ provider provenance
# --------------------------------------------------------------------------- #
def test_defect_handwritten_row_satisfies_the_usage_schema():
    """TM-1: a hand-written row is schema-valid with no provenance marker.

    The row is built in a temp directory; nothing is written to results/.
    """
    errors = common.usage_row_schema_errors(_usage_row())
    assert errors == [], f"expected schema-valid, got {errors}"


def test_defect_usage_schema_has_no_transport_field():
    """TM-1: the schema cannot express where a row came from."""
    for absent in ("transport", "offline_mock", "provenance", "attestation"):
        assert absent not in common.QUALIFICATION_USAGE_REQUIRED_FIELDS, absent


def test_defect_handwritten_row_is_accepted_as_complete_evidence():
    """TM-1: a hand-written row validates as complete usage evidence."""
    tmp = Path(tempfile.mkdtemp(prefix="p136_row_"))
    sidecar = tmp / "gpt-4o-2024-08-06.baseline.20260101T000000Z.usage.jsonl"
    sidecar.write_text(json.dumps(_usage_row()) + "\n", encoding="utf-8")
    try:
        evidence = common.read_qualification_usage_evidence(
            sidecar, run_id="20260101T000000Z", arm_name="baseline",
            expected_calls=1)
        assert evidence["complete"] is True
        assert evidence["valid_rows"] == 1
        assert evidence["errors"] == []
    finally:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)


def test_defect_client_can_claim_real_transport_by_adding_a_field():
    """TM-1: 'transport' is not validated, so adding it changes nothing.

    A client-supplied provenance field would be exactly as trustworthy as this.
    """
    row = _usage_row(transport="real_provider")
    assert common.usage_row_schema_errors(row) == [], (
        "an extra field is tolerated, so a client-supplied 'transport' proves "
        "nothing")


# --------------------------------------------------------------------------- #
# TM-2  The capability signature is self-certifying
# --------------------------------------------------------------------------- #
def _forge_capability(offline_mock: bool, confirmed: bool):
    """Build a capability signed by an attacker-generated keypair."""
    key = Ed25519PrivateKey.generate()
    seed = pa.QualificationCapability(
        offline_mock=offline_mock, confirmed=confirmed, _seal=pa._CAPABILITY_SEAL)
    payload = pa._capability_signing_payload(seed)
    return pa.QualificationCapability(
        offline_mock=offline_mock,
        confirmed=confirmed,
        signature=key.sign(payload).hex(),
        public_key=key.public_key().public_bytes_raw().hex(),
        _seal=pa._CAPABILITY_SEAL,
    )


def test_legacy_capability_verifier_is_retired_and_fails_closed():
    """Phase 139: the self-certifying verifier no longer trusts its input."""
    source = Path(pa.__file__).read_text(encoding="utf-8")
    assert "capability.public_key" not in source
    forged = _forge_capability(offline_mock=False, confirmed=True)
    assert pa._verify_qualification_capability(forged) is False


def test_attacker_keypair_capability_is_rejected():
    """TM-2: an attacker-generated keypair cannot validate a capability."""
    forged = _forge_capability(offline_mock=False, confirmed=True)
    assert pa._verify_qualification_capability(forged) is False, (
        "the retired verifier must reject every self-signed capability")


def test_resigned_attacker_claims_are_rejected():
    """TM-2: re-signing after tampering does not make the capability valid."""
    key = Ed25519PrivateKey.generate()
    tampered = pa.QualificationCapability(
        offline_mock=False, confirmed=True, _seal=pa._CAPABILITY_SEAL)
    forged = pa.QualificationCapability(
        offline_mock=False,
        confirmed=True,
        signature=key.sign(
            pa._capability_signing_payload(tampered)).hex(),
        public_key=key.public_key().public_bytes_raw().hex(),
        _seal=pa._CAPABILITY_SEAL,
    )
    assert pa._verify_qualification_capability(forged) is False


def test_worker_no_longer_mints_ephemeral_signing_keys():
    """Phase 140 closed TM-2's worker half."""
    worker = (ROOT / "scripts/authorization_worker.py").read_text(encoding="utf-8")
    assert "Ed25519PrivateKey.generate()" not in worker
    assert "cryptography" not in worker, (
        "the worker must not mint a key no later verifier can identify")


# --------------------------------------------------------------------------- #
# TM-3  The 'service-held' secret is user-scoped, not process-scoped
# --------------------------------------------------------------------------- #
def test_defect_ipc_secret_is_decryptable_by_any_same_user_process():
    """TM-3: DPAPI is scoped to the Windows user, not to the service process.

    Any co-resident process of the operator can unprotect the same blob, so it
    cannot attest service-only action. Skipped where no secret exists.
    """
    from guardbound.trust import ipc

    if not ipc.secret_path().is_file():
        pytest.skip("no IPC secret provisioned in this environment")
    secret = ipc.load_client_secret()   # this process is not the service
    assert isinstance(secret, (bytes, bytearray)) and len(secret) == 32


def test_gate_checks_provenance_fields():
    """Phase 140: the gate now enforces signed provenance."""
    import inspect

    source = inspect.getsource(common.require_qualification)
    assert "verify_report_provenance" in source
    assert "verify_usage_sidecar_v2" in inspect.getsource(common)
    assert "QUALIFICATION_USAGE_VERSION_V2" in inspect.getsource(common)


# --------------------------------------------------------------------------- #
# TM-4  Completeness/eligibility are separate and both currently satisfiable
# --------------------------------------------------------------------------- #
def test_completeness_and_authority_are_distinct_properties():
    """Five properties must not be conflated; this records the taxonomy."""
    from guardbound.trust import qualification_provenance as qv2

    properties = {
        "schema_validity": "usage_row_schema_errors",
        "provider_provenance": "verify_usage_sidecar_v2",
        "service_attestation": "verify_report_provenance",
        "qualification_completeness": "require_qualification",
        "authorization_to_reproduce": "authorized_models",
    }
    assert callable(getattr(qv2, properties["provider_provenance"]))
    assert callable(getattr(qv2, properties["service_attestation"]))
    assert callable(getattr(common, properties["schema_validity"]))
    assert callable(getattr(common, properties["qualification_completeness"]))


def test_legacy_v1_is_retained_and_v2_is_required_by_the_gate():
    """Phase 140 added v2 without redefining v1."""
    assert common.QUALIFICATION_USAGE_VERSION == "qualification-usage.v1"
    assert common.QUALIFICATION_USAGE_VERSION_V2 == "qualification-usage.v2"
    import inspect

    gate_source = inspect.getsource(common._require_run_scoped_usage_evidence)
    assert "QUALIFICATION_USAGE_VERSION_V2" in gate_source


# --------------------------------------------------------------------------- #
# Boundary: this phase granted nothing
# --------------------------------------------------------------------------- #
def test_no_paid_authorization_was_granted():
    """The pytest session holds a test-scoped grant; no real one exists.

    ``tests/conftest.py`` wraps every test in ``_authorized("gpt-4o-2024-08-06")``
    so legacy client-shaping tests can construct a frozen-R1 client. That is an
    in-process context manager with no persistence, so it is not authorization.
    The durable fact is that no authorization record exists on disk.
    """
    import subprocess

    # A FRESH interpreter holds no pytest fixture, so this is the real state.
    probe = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, 'src');"
         "from guardbound.llm.paid_authorization import authorized_models;"
         "print(sorted(authorized_models()))"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )
    assert probe.returncode == 0, probe.stderr
    assert probe.stdout.strip() == "[]", (
        f"a fresh process must hold no paid authorization, got {probe.stdout!r}")


def test_no_v4_report_was_created():
    reports = list((ROOT / "results/qualification").glob("*.v4.json"))
    assert reports == []


def test_offline_mock_cannot_enter_the_paid_qualification_path():
    """The mock refusal is the one provenance property that already holds."""
    import inspect

    source = inspect.getsource(common._build_qualification_role_llm)
    assert "is not OfflineMockClient" in source
    assert "trusted service" in source


def test_frozen_r1_remains_uncapped():
    """Phase 135's decision must not be disturbed by qualification work."""
    from guardbound.attacks import actor_attack as aa

    import inspect

    assert "max_queries" not in inspect.signature(aa.get_init_queries).parameters
    assert not hasattr(aa, "validate_max_queries_per_actor")
