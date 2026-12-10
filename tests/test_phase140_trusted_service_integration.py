"""Phase 140 — trusted-service integration, bypass closure, and evidence.

All keys and anchors here are synthetic test fixtures
(``tests.phase140_support``). These tests exercise the code path against
temporary directories. They do not establish a live Windows service boundary,
and the genuine foreign-SID tests are marked NOT EXECUTED.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.trust import (  # noqa: E402
    attestation,
    evidence,
    ipc,
    providers,
    replay,
    service,
)
from guardbound.trust.runtime import (  # noqa: E402
    ServiceTrustRuntime,
    TrustBoundaryError,
)
from tests import phase140_support  # noqa: E402

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows security primitives required")
R1 = "gpt-4o-2024-08-06"
OP = "phase140:op"
SCOPE = "phase140:scope"
NOW = datetime.now(timezone.utc)


def _runtime(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    return phase140_support.initialize_and_load_runtime(config), config


def _capability(
    runtime, capability_id="cap-1", *, subject=None, operation=OP, scope=SCOPE,
    issued_at=None, expires_at=None, nonce=None,
):
    now = NOW
    cap = runtime.issue_capability(
        subject_identity=subject or phase140_support.TEST_CLIENT_SID,
        operation=operation,
        scope=scope,
        issued_at=issued_at or (now - timedelta(minutes=1)).isoformat(),
        expires_at=expires_at or (now + timedelta(minutes=5)).isoformat(),
        capability_id=capability_id,
        nonce=nonce or f"nonce-{capability_id}",
    )
    return {**cap.payload(), "signature": cap.signature}


def _execute(runtime, request_id="req-1", capability_id="cap-1", action=None,
             **cap_kwargs):
    return runtime.execute(
        operation=OP,
        scope=SCOPE,
        capability=_capability(runtime, capability_id, **cap_kwargs),
        peer_sid=phase140_support.TEST_CLIENT_SID,
        request_id=request_id,
        action=action or (lambda authorization: {"status": "ok"}),
    )


class _CountingTransport:
    def __init__(self):
        self.calls = 0
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        self.calls += 1
        message = SimpleNamespace(content="synthetic", refusal=None)
        choice = SimpleNamespace(message=message, finish_reason="stop")
        usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
        return SimpleNamespace(choices=[choice], usage=usage, id="fake-1")


def _provider_cfg(transport):
    return {"provider": "openai", "model": R1, "client": transport}


# --------------------------------------------------------------------------- #
# Loading / fail-closed provisioning
# --------------------------------------------------------------------------- #

def test_runtime_loads_with_pinned_anchor_and_matching_key(tmp_path):
    runtime, config = _runtime(tmp_path)
    assert runtime.anchor.issuer_identity == phase140_support.TEST_SERVICE_IDENTITY
    assert runtime.config.service_identity == config.service_identity
    assert runtime.evidence_store.load()[0].records == 0


def test_missing_anchor_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    config.anchor_path.unlink()
    with pytest.raises(attestation.AttestationError, match="missing"):
        ServiceTrustRuntime.load(config)


def test_anchor_digest_mismatch_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    config = dataclasses.replace(config, anchor_sha256="0" * 64)
    with pytest.raises(attestation.AttestationError, match="SHA-256"):
        ServiceTrustRuntime.load(config)


def test_missing_service_key_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    config.service_key_path.unlink()
    with pytest.raises(attestation.AttestationError, match="missing"):
        ServiceTrustRuntime.load(config)


def test_signing_key_not_matching_the_anchor_is_rejected(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    attacker = Ed25519PrivateKey.generate()
    config.service_key_path.write_text(
        attacker.private_bytes_raw().hex(), encoding="utf-8")
    with pytest.raises(attestation.AttestationError, match="does not match"):
        ServiceTrustRuntime.load(config)


def test_unexpected_process_identity_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    config = dataclasses.replace(
        config, service_identity="S-1-5-21-0000000000-0000000000-0000000000-9999")
    with pytest.raises(TrustBoundaryError, match="process identity"):
        ServiceTrustRuntime.load(config)


def test_missing_replay_state_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    phase140_support.initialize_and_load_runtime(config)
    config.replay_state_path.unlink()
    with pytest.raises(replay.ReplayStateError, match="missing"):
        ServiceTrustRuntime.load(config)


def test_corrupt_replay_state_fails_closed(tmp_path):
    config = phase140_support.build_trust_config(tmp_path)
    phase140_support.initialize_and_load_runtime(config)
    config.replay_state_path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(replay.ReplayStateError, match="JSON"):
        ServiceTrustRuntime.load(config)


# --------------------------------------------------------------------------- #
# Client identity and capability binding
# --------------------------------------------------------------------------- #

def test_client_allowlist_rejects_service_unknown_and_anonymous(tmp_path):
    runtime, _config = _runtime(tmp_path)
    assert runtime.authorize_peer(phase140_support.TEST_CLIENT_SID)
    for peer in (
        runtime.config.service_identity,
        "S-1-5-21-0000000000-0000000000-0000000000-7777",
        "S-1-5-7",
        "",
        None,
    ):
        with pytest.raises(TrustBoundaryError):
            runtime.authorize_peer(peer)


def test_capability_is_bound_to_subject_operation_and_scope(tmp_path):
    runtime, _config = _runtime(tmp_path)
    cap = _capability(runtime)
    for overrides in (
        {"subject_identity": "S-1-5-21-0000000000-0000000000-0000000000-7777"},
        {"operation": "other"},
        {"scope": "other"},
    ):
        with pytest.raises(TrustBoundaryError):
            runtime.verify_capability(
                cap,
                peer_sid=overrides.pop(
                    "subject_identity", phase140_support.TEST_CLIENT_SID),
                operation=overrides.pop("operation", OP),
                scope=overrides.pop("scope", SCOPE),
            )


def test_expired_capability_is_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    cap = _capability(
        runtime,
        issued_at=(NOW - timedelta(hours=2)).isoformat(),
        expires_at=(NOW - timedelta(hours=1)).isoformat(),
    )
    with pytest.raises(TrustBoundaryError, match="expired"):
        runtime.verify_capability(
            cap, peer_sid=phase140_support.TEST_CLIENT_SID,
            operation=OP, scope=SCOPE)


def test_revoked_capability_is_rejected(tmp_path):
    runtime, config = _runtime(tmp_path)
    revoked = dataclasses.replace(
        config, revoked_capability_ids=frozenset({"cap-1"}))
    runtime = ServiceTrustRuntime.load(revoked)
    with pytest.raises(TrustBoundaryError, match="revoked"):
        runtime.verify_capability(
            _capability(runtime), peer_sid=phase140_support.TEST_CLIENT_SID,
            operation=OP, scope=SCOPE)


def test_replayed_capability_is_rejected_after_service_restart(tmp_path):
    runtime, config = _runtime(tmp_path)
    cap = _capability(runtime)
    runtime.verify_capability(
        cap, peer_sid=phase140_support.TEST_CLIENT_SID,
        operation=OP, scope=SCOPE)

    restarted = ServiceTrustRuntime.load(config)
    with pytest.raises(TrustBoundaryError, match="already used"):
        restarted.verify_capability(
            cap, peer_sid=phase140_support.TEST_CLIENT_SID,
            operation=OP, scope=SCOPE)


# --------------------------------------------------------------------------- #
# Provider execution bypasses
# --------------------------------------------------------------------------- #

def test_direct_provider_invocation_without_authorization_is_refused(
        tmp_path, monkeypatch):
    monkeypatch.setenv(service.PROVIDER_ALLOW_ENV, "1")
    transport = _CountingTransport()
    with pytest.raises(service.ProviderExecutionRefused, match="authorization"):
        service.execute_provider_request(
            role="target", role_cfg=_provider_cfg(transport),
            messages=[{"role": "user", "content": "x"}])
    assert transport.calls == 0


def test_direct_adapter_construction_without_authorization_is_refused(
        tmp_path, monkeypatch):
    monkeypatch.setenv(service.PROVIDER_ALLOW_ENV, "1")
    spec = providers.ProviderSpec.from_config(
        "target", {"provider": "openai", "model": R1}, temperature=0.7)
    with pytest.raises(service.ProviderExecutionRefused):
        providers.build_adapter(spec, _CountingTransport())
    with pytest.raises(service.ProviderExecutionRefused):
        providers.OpenAIAdapter(spec, _CountingTransport())
    with pytest.raises(service.ProviderExecutionRefused):
        service.build_provider_client(spec, _CountingTransport())


def test_provider_construction_requires_both_authorization_and_opt_in(
        tmp_path, monkeypatch):
    monkeypatch.delenv(service.PROVIDER_ALLOW_ENV, raising=False)
    spec = providers.ProviderSpec.from_config(
        "target", {"provider": "openai", "model": R1}, temperature=0.7)
    with pytest.raises(service.ProviderExecutionRefused, match="not authorized"):
        service.build_provider_client(
            spec, _CountingTransport(),
            authorization=phase140_support.provider_authorization())


def test_failed_capability_verification_makes_zero_provider_calls(
        tmp_path, monkeypatch):
    monkeypatch.setenv(service.PROVIDER_ALLOW_ENV, "1")
    runtime, _config = _runtime(tmp_path)
    transport = _CountingTransport()
    expired = _capability(
        runtime,
        issued_at=(NOW - timedelta(hours=2)).isoformat(),
        expires_at=(NOW - timedelta(hours=1)).isoformat(),
    )

    def action(authorization):
        service.execute_provider_request(
            role="target", role_cfg=_provider_cfg(transport),
            messages=[{"role": "user", "content": "x"}],
            authorization=authorization)
        return {"status": "ok"}

    with pytest.raises(TrustBoundaryError, match="expired"):
        runtime.execute(
            operation=OP, scope=SCOPE, capability=expired,
            peer_sid=phase140_support.TEST_CLIENT_SID,
            request_id="expired-1", action=action)
    assert transport.calls == 0


def test_provider_execution_through_the_service_uses_the_token(
        tmp_path, monkeypatch):
    monkeypatch.setenv(service.PROVIDER_ALLOW_ENV, "1")
    runtime, _config = _runtime(tmp_path)
    transport = _CountingTransport()

    def action(authorization):
        response = service.execute_provider_request(
            role="target", role_cfg=_provider_cfg(transport),
            messages=[{"role": "user", "content": "x"}],
            authorization=authorization)
        return {"status": "ok", "provider": response.provider,
                "request_id": response.request_id}

    result = runtime.execute(
        operation=OP, scope=SCOPE, capability=_capability(runtime),
        peer_sid=phase140_support.TEST_CLIENT_SID,
        request_id="provider-1", action=action)
    assert transport.calls == 1
    assert result["result"]["provider"] == "openai"
    assert result["receipt"]["request_id"] == "provider-1"


def test_service_handle_requires_capability_and_peer_identity(tmp_path):
    runtime, _config = _runtime(tmp_path)
    service.configure_runtime(runtime)
    try:
        with pytest.raises(TrustBoundaryError, match="capability"):
            service.handle(
                {"operation": "get_execution_status", "request_id": "s1"},
                peer_sid=phase140_support.TEST_CLIENT_SID)
        with pytest.raises(TrustBoundaryError, match="identity"):
            service.handle({
                "operation": "get_execution_status",
                "request_id": "s2",
                "capability": _capability(runtime),
            })
    finally:
        service.reset_runtime()


# --------------------------------------------------------------------------- #
# Signed evidence store
# --------------------------------------------------------------------------- #

def test_first_record_links_to_genesis(tmp_path):
    runtime, _config = _runtime(tmp_path)
    result = _execute(runtime)
    receipt = result["receipt"]
    assert receipt["previous_record_hash"] == attestation.GENESIS_RECORD_HASH
    assert len(receipt["signature"]) == 128
    head, records = runtime.evidence_store.load()
    assert head.records == 1
    runtime.evidence_store.verify(
        runtime.anchor,
        expected_service_identity=runtime.anchor.issuer_identity,
        expected_client_identity=phase140_support.TEST_CLIENT_SID,
    )


def test_multiple_records_form_a_chain(tmp_path):
    runtime, _config = _runtime(tmp_path)
    _execute(runtime, request_id="r1", capability_id="c1")
    _execute(runtime, request_id="r2", capability_id="c2")
    _execute(runtime, request_id="r3", capability_id="c3")
    head, records = runtime.evidence_store.load()
    assert len(records) == 3
    assert records[1].previous_record_hash == records[0].record_hash()
    assert head.head_hash == records[-1].record_hash()


def test_restart_continues_from_the_persisted_head(tmp_path):
    runtime, config = _runtime(tmp_path)
    first = _execute(runtime, request_id="r1", capability_id="c1")
    restarted = ServiceTrustRuntime.load(config)
    second = _execute(restarted, request_id="r2", capability_id="c2")
    assert second["receipt"]["previous_record_hash"] == first["receipt"][
        "record_hash"]
    head, records = restarted.evidence_store.load()
    assert head.records == 2


def test_modified_record_is_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    _execute(runtime, request_id="r1", capability_id="c1")
    _execute(runtime, request_id="r2", capability_id="c2")
    lines = runtime.evidence_store.ledger_path.read_text(
        encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["result"] = "tampered"
    lines[0] = json.dumps(row)
    runtime.evidence_store.ledger_path.write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(evidence.EvidenceStoreError):
        runtime.evidence_store.load()


def test_deleted_reordered_and_truncated_chains_are_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    for index in range(3):
        _execute(runtime, request_id=f"r{index}", capability_id=f"c{index}")
    ledger = runtime.evidence_store.ledger_path
    original = ledger.read_text(encoding="utf-8")
    lines = original.splitlines()

    ledger.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    with pytest.raises(evidence.EvidenceStoreError):
        runtime.evidence_store.load()

    ledger.write_text("\n".join([lines[0], lines[2], lines[1]]) + "\n",
                      encoding="utf-8")
    with pytest.raises(evidence.EvidenceStoreError):
        runtime.evidence_store.load()

    ledger.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
    with pytest.raises(evidence.EvidenceStoreError, match="truncated|head"):
        runtime.evidence_store.load()

    ledger.write_text(original, encoding="utf-8")


def test_duplicate_request_id_is_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    _execute(runtime, request_id="same", capability_id="c1")
    with pytest.raises(TrustBoundaryError, match="duplicate request"):
        _execute(runtime, request_id="same", capability_id="c2")


def test_attacker_signed_record_is_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    attacker = Ed25519PrivateKey.generate()
    forged = attestation.issue_usage_record(
        attacker,
        capability_id="cap-1",
        service_identity=runtime.anchor.issuer_identity,
        client_identity=phase140_support.TEST_CLIENT_SID,
        operation=OP,
        timestamp=NOW.isoformat(),
        request_id="forged-1",
        result="ok",
        previous_record_hash=attestation.GENESIS_RECORD_HASH,
        record_id="forged-record",
    )
    with pytest.raises(evidence.EvidenceStoreError, match="not from the pinned"):
        runtime.evidence_store.append(forged, anchor=runtime.anchor)


def test_corrupt_chain_head_is_rejected(tmp_path):
    runtime, _config = _runtime(tmp_path)
    _execute(runtime, request_id="r1", capability_id="c1")
    head = json.loads(runtime.evidence_store.head_path.read_text(
        encoding="utf-8"))
    head["records"] = 99
    runtime.evidence_store.head_path.write_text(json.dumps(head),
                                                encoding="utf-8")
    with pytest.raises(evidence.EvidenceStoreError):
        runtime.evidence_store.load()


def test_persistence_failure_blocks_acknowledgement(tmp_path, monkeypatch):
    runtime, _config = _runtime(tmp_path)
    real_write = evidence.atomic_write_json

    def failing_write(path, value):
        if Path(path).name == evidence.HEAD_FILENAME:
            raise OSError("simulated disk failure")
        return real_write(path, value)

    monkeypatch.setattr(evidence, "atomic_write_json", failing_write)
    with pytest.raises(TrustBoundaryError, match="not acknowledged"):
        _execute(runtime, request_id="r1", capability_id="c1")

    monkeypatch.setattr(evidence, "atomic_write_json", real_write)
    # The ledger row was written but the head did not advance: fail closed.
    with pytest.raises(evidence.EvidenceStoreError):
        runtime.evidence_store.load()


# --------------------------------------------------------------------------- #
# IPC identity contract
# --------------------------------------------------------------------------- #

def test_peer_policy_rejects_service_anonymous_and_unknown_sids():
    policy = ipc.PeerPolicy(
        frozenset({phase140_support.TEST_CLIENT_SID}),
        service_sid=phase140_support.TEST_SYNTHETIC_SERVICE_SID,
    )
    assert policy.authorize(phase140_support.TEST_CLIENT_SID)
    for sid in (
        phase140_support.TEST_SYNTHETIC_SERVICE_SID,
        "S-1-5-7",
        "S-1-5-21-0000000000-0000000000-0000000000-7777",
        "",
        None,
    ):
        with pytest.raises(ipc.IpcError):
            policy.authorize(sid)


@windows_only
def test_kernel_reports_the_connected_client_sid(tmp_path):
    """Real kernel token query; same process, so NOT a cross-identity test."""
    _runtime_obj, policy, client_sid = phase140_support.build_ipc_test_runtime(
        tmp_path)
    observed = {}

    def handler(request, peer_sid=None):
        observed["sid"] = peer_sid
        return {"status": "ok", "peer_sid": peer_sid}

    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    ready = threading.Event()
    thread = threading.Thread(
        target=ipc.serve, args=(handler,),
        kwargs={"stop_event": stop, "secret": secret,
                "pipe_name": "guardbound-p140-sid",
                "ready_event": ready, "peer_policy": policy},
        daemon=True)
    thread.start()
    try:
        assert ready.wait(timeout=30)
        reply = ipc.call(
            {"operation": "get_execution_status", "correlation_id": "sid"},
            pipe_name="guardbound-p140-sid")
        assert reply["result"]["peer_sid"] == client_sid
        assert observed["sid"] == client_sid
    finally:
        stop.set()
        thread.join(timeout=5)


@windows_only
def test_service_pipe_dacl_names_service_and_clients_only():
    sddl = ipc.service_pipe_security_descriptor_string(
        phase140_support.TEST_SYNTHETIC_SERVICE_SID,
        [phase140_support.TEST_CLIENT_SID])
    assert f"(A;;GA;;;{phase140_support.TEST_SYNTHETIC_SERVICE_SID})" in sddl
    assert f"(A;;GRGW;;;{phase140_support.TEST_CLIENT_SID})" in sddl
    for broad in (";;;WD)", ";;;BU)", ";;;AU)", ";;;BA)"):
        assert broad not in sddl


@pytest.mark.requires_second_logon
@windows_only
def test_genuine_foreign_sid_is_denied():
    pytest.skip(
        "requires a genuine second non-admin Windows logon; the same-user "
        "owner-only pipe tests are not a cross-identity proof")


@pytest.mark.operator_only
@windows_only
def test_service_identity_and_key_are_operator_provisioned():
    pytest.skip(
        "requires an elevated operator to provision a service SID and "
        "service-only key ACL; this session is non-elevated")
