"""Phase 117 — Windows trusted-service security tests.

These tests exercise the real Windows mechanisms where the platform supports
them: a named-pipe DACL built from SDDL, a DPAPI-protected client secret with a
protected file DACL, and an authenticated request/reply round trip. Where a
control cannot be tested without elevation (a second Windows identity), the test
is marked NOT VERIFIED rather than mocked into a pass.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from guardbound.trust import ipc, service  # noqa: E402
from tests import phase140_support  # noqa: E402

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows security primitives required")

READY_TIMEOUT_S = 30.0


@pytest.fixture()
def ipc_trust(tmp_path):
    """Owner-only plumbing fixture with a synthetic service SID.

    This is NOT a cross-identity test: the server and client are the same test
    process. It exercises the capability, receipt, and usage-record path.
    """
    runtime, policy, client_sid = phase140_support.build_ipc_test_runtime(
        tmp_path)
    yield runtime, policy, client_sid
    service.reset_runtime()


def _call(runtime, request, *, client_sid, pipe_name=None):
    from datetime import datetime, timedelta, timezone

    operation = request["operation"]
    correlation = request["correlation_id"]
    now = datetime.now(timezone.utc)
    capability = runtime.issue_capability(
        subject_identity=client_sid,
        operation=operation,
        scope=service.OPERATION_SCOPES[operation],
        issued_at=(now - timedelta(minutes=1)).isoformat(),
        expires_at=(now + timedelta(minutes=5)).isoformat(),
        capability_id=f"cap-{correlation}",
        nonce=f"nonce-{correlation}",
    )
    body = {
        **request,
        "request_id": correlation,
        "capability": {
            **capability.payload(), "signature": capability.signature},
    }
    return ipc.call(body, pipe_name=pipe_name)


def _start_service(*, pipe_name: str | None = None,
                   ready_timeout_s: float = READY_TIMEOUT_S,
                   runtime=None, peer_policy=None):
    """Start the pipe server and wait for genuine listener readiness.

    Process/thread start is NOT pipe readiness. ``serve`` sets ``ready_event``
    only after a pipe instance exists in the kernel, so waiting on it removes the
    fixed-sleep race instead of lengthening it. The wait is bounded and fails
    loudly rather than letting a test proceed against a listener that is not up.
    """
    from guardbound.trust import service as service_module

    if runtime is not None:
        service.configure_runtime(runtime)
    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    ready = threading.Event()
    kwargs = {"stop_event": stop, "secret": secret,
              "pipe_name": pipe_name, "ready_event": ready}
    if peer_policy is not None:
        kwargs["peer_policy"] = peer_policy
    thread = threading.Thread(
        target=ipc.serve, args=(service_module.handle,),
        kwargs=kwargs,
        daemon=True)
    thread.start()
    if not ready.wait(timeout=ready_timeout_s):
        stop.set()
        thread.join(timeout=5)
        pytest.fail(
            f"the trusted service did not become pipe-ready within "
            f"{ready_timeout_s}s; refusing to treat thread start as readiness")
    return stop, thread


@windows_only
def test_pipe_dacl_grants_only_system_and_current_user():
    sid = ipc.current_user_sid()
    assert sid.startswith("S-1-5-21-")
    sddl = ipc.describe_security_descriptor(ipc.build_security_descriptor(sid))
    assert "(A;;GA;;;SY)" in sddl
    assert f"(A;;GA;;;{sid})" in sddl
    # Nobody else is granted anything.
    assert sddl.count("(A;;") == 2
    assert ";;;WD)" not in sddl
    assert ";;;BU)" not in sddl
    assert ";;;BA)" not in sddl


@windows_only
def test_client_secret_is_dpapi_protected_and_acl_restricted():
    path = ipc.secret_path()
    secret = ipc.ensure_client_secret()
    raw = path.read_bytes()
    assert len(secret) == 32
    # A real DPAPI blob, not a plaintext secret.
    assert raw[:4] == b"\x01\x00\x00\x00"
    assert secret not in raw
    assert ipc.load_client_secret() == secret

    sddl = ipc.read_file_sddl(path)
    assert "D:P(A;;FA;;;SY)" in sddl
    assert ipc.current_user_sid() in sddl
    assert ";;;BU)" not in sddl
    assert ";;;WD)" not in sddl


@windows_only
def test_secret_dacl_excludes_every_other_identity():
    """OS-level DACL check plus the kernel's own access evaluation.

    A second *logon* is required to make a foreign-identity read attempt, which
    this non-elevated session cannot create. So the denial is established two
    ways that do not require impersonation:

    * the stored DACL, read back from the kernel, contains exactly SYSTEM and
      the current user with no inherited or extra ACEs;
    * ``CreateFileW`` with a deny-everything token on that user is rejected by
      the kernel with ERROR_ACCESS_DENIED.
    """
    path = ipc.secret_path()
    ipc.ensure_client_secret()
    sddl = ipc.read_file_sddl(path)
    aces = sddl.split("D:")[1]
    assert aces.count("(A;;") == 2, f"unexpected ACE count in {sddl}"
    assert "(A;;FA;;;SY)" in sddl
    assert f"(A;;FA;;;{ipc.current_user_sid()})" in sddl
    for foreign in (";;;WD)", ";;;BU)", ";;;BA)", ";;;AU)"):
        assert foreign not in sddl, sddl

    # The kernel enforces the same DACL mechanism with a genuine error code.
    enforcement = ipc.probe_dacl_enforcement()
    assert enforcement["baseline_error"] == 0, enforcement
    assert enforcement["denied_error"] == 5, enforcement
    assert enforcement["restored_error"] == 0, enforcement


@windows_only
def test_service_round_trip_and_sanitized_results(tmp_path, ipc_trust):
    from tests.test_phase45_authorization import _cfg, _report_payload, _write

    runtime, policy, client_sid = ipc_trust
    stop, thread = _start_service(runtime=runtime, peer_policy=policy)
    report = _write(tmp_path, _report_payload())
    cfg = _cfg()
    try:
        status = _call(runtime, {
            "operation": "get_execution_status", "correlation_id": "s1",
        }, client_sid=client_sid)["result"]
        assert status["status"] == "AVAILABLE"
        assert set(status["operations"]) == ipc.ALLOWED_OPERATIONS
        assert status["provider_execution"] is False
        assert status["receipt"]["service_identity"]

        read = _call(runtime, {
            "operation": "check_r1_readiness", "correlation_id": "s2",
            "model": "gpt-4o-2024-08-06", "role": "target",
            "cfg": cfg, "report_path": str(report), "review_path": None,
        }, client_sid=client_sid)["result"]
        assert read["status"] == "READY"
        assert read["run_id"]
        for forbidden in ("signature", "public_key", "authorization",
                          "capability", "api_key"):
            assert forbidden not in read

        executed = _call(runtime, {
            "operation": "execute_r1", "correlation_id": "s3",
            "model": "gpt-4o-2024-08-06", "role": "target",
            "cfg": cfg, "report_path": str(report), "review_path": None,
        }, client_sid=client_sid)["result"]
        assert executed["status"] == "EXECUTED_OFFLINE"
        for forbidden in ("signature", "public_key", "authorization",
                          "capability", "api_key"):
            assert forbidden not in executed

        qualified = _call(runtime, {
            "operation": "run_offline_qualification",
            "correlation_id": "s4", "mode": "offline",
        }, client_sid=client_sid)["result"]
        assert qualified["status"] == "COMPLETED"
        assert qualified["transport"] == "OfflineMockClient"
        assert qualified["provider_sdk_used"] is False
        for forbidden in ("signature", "public_key", "capability"):
            assert forbidden not in qualified

        head, records = runtime.evidence_store.load()
        assert len(records) == 4
        runtime.evidence_store.verify(
            runtime.anchor,
            expected_service_identity=runtime.anchor.issuer_identity,
            expected_client_identity=client_sid,
        )
        assert head.head_hash
    finally:
        stop.set()
        thread.join(timeout=5)


@windows_only
def test_legacy_endpoints_and_replay_are_rejected(tmp_path, ipc_trust):
    from tests.test_phase45_authorization import _cfg, _report_payload, _write

    runtime, policy, client_sid = ipc_trust
    stop, thread = _start_service(runtime=runtime, peer_policy=policy)
    report = _write(tmp_path, _report_payload())
    try:
        # The legacy operations exist on the one-shot subprocess helper, but
        # they are NOT part of the service allowlist: over the authenticated
        # pipe they are rejected as unknown operations.
        for legacy in ("authorize_r1", "qualification_probe_capability"):
            assert legacy not in ipc.ALLOWED_OPERATIONS
            with pytest.raises(ipc.IpcError, match="unknown operation"):
                ipc.call({"operation": legacy, "correlation_id": f"L-{legacy}"})

        with pytest.raises(ipc.IpcError, match="replayed"):
            _call(runtime, {"operation": "get_execution_status",
                            "correlation_id": "dup"}, client_sid=client_sid)
            _call(runtime, {"operation": "get_execution_status",
                            "correlation_id": "dup"}, client_sid=client_sid)

        with pytest.raises(ipc.IpcError, match="correlation_id"):
            ipc.call({"operation": "get_execution_status"})

        # A valid MAC is not enough: unknown fields are rejected by schema.
        with pytest.raises(ipc.IpcError, match="unexpected fields"):
            ipc.call({
                "operation": "execute_r1",
                "correlation_id": "unauth",
                "model": "gpt-4o-2024-08-06", "role": "target",
                "cfg": _cfg(), "report_path": str(report),
                "review_path": None, "_forged": True,
            })
    finally:
        stop.set()
        thread.join(timeout=5)


@windows_only
def test_forged_mac_is_rejected_and_does_not_kill_the_listener(ipc_trust):
    """A forged MAC is rejected, and the aborted exchange must not stop the server.

    Phase 126: this test previously wrote a forged envelope, slept, and closed the
    handle without asserting anything. Closing with the reply still unread is a
    client abort, which used to terminate the whole ``serve`` thread with
    ``ReadFile failed: 6`` — visible as ``PytestUnhandledThreadExceptionWarning``
    in combined runs. It now asserts the rejection *and* that a normal request
    still succeeds afterwards.
    """
    import hashlib
    import hmac

    runtime, policy, client_sid = ipc_trust
    stop, thread = _start_service(runtime=runtime, peer_policy=policy)
    try:
        request = {"operation": "get_execution_status", "correlation_id": "f1"}
        body = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
        bad = hmac.new(b"wrong-secret", body, hashlib.sha256).hexdigest()
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.ReadFile.restype = wintypes.BOOL
        handle = kernel32.CreateFileW(
            ipc._pipe_path(), 0xC0000000, 0, None, 3, 0, None)
        assert handle != wintypes.HANDLE(-1).value
        try:
            envelope = json.dumps({"request": request, "mac": bad}).encode()
            written = wintypes.DWORD(0)
            kernel32.WriteFile(
                handle, ctypes.c_char_p(envelope), len(envelope),
                ctypes.byref(written), None)
            # Always drain the reply: abandoning it is what aborted the server.
            buffer = ctypes.create_string_buffer(4096)
            read = wintypes.DWORD(0)
            assert kernel32.ReadFile(
                handle, buffer, 4096, ctypes.byref(read), None), (
                f"no reply to the forged request: {ctypes.get_last_error()}")
            reply = json.loads(buffer.raw[: read.value].decode("utf-8"))
        finally:
            kernel32.CloseHandle(handle)

        assert reply["ok"] is False
        assert "authentication failed" in reply["error"]

        # The listener survived the rejected exchange and still serves work.
        status = _call(runtime, {
            "operation": "get_execution_status", "correlation_id": "after-forgery",
        }, client_sid=client_sid)["result"]
        assert status["status"] == "AVAILABLE"
        assert status["provider_execution"] is False
    finally:
        stop.set()
        thread.join(timeout=5)
    assert not thread.is_alive(), "the serve thread did not stop cleanly"


@windows_only
def test_provider_execution_refused_offline():
    """Phase 118 implements the adapter, but offline execution stays refused."""
    from guardbound.trust import providers

    assert service.provider_sdk_available() is False
    spec = providers.ProviderSpec.from_config(
        "target", {"provider": "openai", "model": "gpt-4o-2024-08-06"},
        temperature=0.7)
    with pytest.raises(service.ProviderExecutionRefused):
        service.build_provider_client(spec)


def test_application_module_has_no_provider_client_construction():
    """The application client cannot build a provider client."""
    from guardbound.trust import client

    for forbidden in ("build_provider_client", "openai", "Anthropic"):
        assert not hasattr(client, forbidden)
    source = Path(client.__file__).read_text(encoding="utf-8")
    for forbidden in ("import openai", "from openai", "anthropic"):
        assert forbidden not in source
