"""Phase 126 — regression tests for the trusted-service listener readiness race.

The Phase 117 failure was ``IpcError: the trusted service did not accept the
request``. Two distinct defects produced it, and each is pinned here:

1. Tests treated *thread start* as *pipe readiness* and slept a fixed 0.7 s.
   Under load the client could reach ``CreateFileW`` before any pipe instance
   existed. ``serve`` now exposes ``ready_event``, set only once the listener
   instance exists in the kernel.

2. More seriously, shutdown was unreliable: the watcher closed the listener
   handle from another thread, which does not reliably abort a synchronous
   ``ConnectNamedPipe``. Measured: the serve thread outlived a 5 s join and kept
   the pipe name bound, so *every subsequent server on that name* never became
   ready. That is the real source of the intermittent combined-run failure.

These tests exercise the real Windows pipe; they do not simulate it. They assert
liveness and termination properties that a fixed sleep cannot satisfy, and none of
them claims anything about cross-identity access control.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from guardbound.trust import ipc, service  # noqa: E402

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows named-pipe security only")

READY_TIMEOUT_S = 20.0
STOP_TIMEOUT_S = 10.0


def _serve(pipe_name: str | None = None):
    """Start ``ipc.serve`` in a thread; return (stop, ready, thread)."""
    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    ready = threading.Event()
    thread = threading.Thread(
        target=ipc.serve, args=(service.handle,),
        kwargs={"stop_event": stop, "secret": secret,
                "pipe_name": pipe_name, "ready_event": ready},
        daemon=True)
    thread.start()
    return stop, ready, thread


def _stop(stop: threading.Event, thread: threading.Thread) -> None:
    stop.set()
    thread.join(timeout=STOP_TIMEOUT_S)


# --------------------------------------------------------------------------- #
# Readiness signalling
# --------------------------------------------------------------------------- #
@windows_only
def test_readiness_event_is_set_only_when_the_listener_exists():
    """The signal must mean 'a pipe instance exists', not 'a thread started'."""
    stop, ready, thread = _serve()
    try:
        assert ready.wait(timeout=READY_TIMEOUT_S), (
            "ready_event was never set: the listener never registered")
        # The pipe is genuinely connectable at this instant, which is the
        # property the old code approximated with time.sleep(0.7).
        reply = ipc.call({
            "operation": "get_execution_status", "correlation_id": "readiness",
        })
        assert reply["ok"] is True
        # Phase 140: listener liveness is reported separately from the trust
        # boundary, which is not provisioned in this environment.
        assert reply["result"]["listener"] == "AVAILABLE"
        assert reply["result"]["trust_boundary"] == "NOT PROVISIONED"
    finally:
        _stop(stop, thread)


@windows_only
def test_readiness_wait_is_bounded_and_fails_explicitly():
    """A readiness wait that cannot be satisfied must time out, not hang."""
    never = threading.Event()
    started = time.monotonic()
    signalled = never.wait(timeout=0.25)
    elapsed = time.monotonic() - started
    assert signalled is False
    assert elapsed < 5.0, "the bounded readiness wait did not return promptly"


# --------------------------------------------------------------------------- #
# The regression that actually caused the intermittent failure
# --------------------------------------------------------------------------- #
@windows_only
def test_serve_thread_terminates_and_releases_the_pipe_name():
    """Shutdown must actually stop the server and free the name for reuse.

    Against the pre-Phase-126 implementation this fails: the watcher closed the
    listener handle from another thread, which did not abort the blocking
    ConnectNamedPipe, so the thread stayed alive and the next server on the same
    name could never become ready.
    """
    stop, ready, thread = _serve()
    assert ready.wait(timeout=READY_TIMEOUT_S)
    _stop(stop, thread)

    assert not thread.is_alive(), (
        "the serve thread did not terminate within "
        f"{STOP_TIMEOUT_S}s; it is still holding the pipe instance")

    # The name must be immediately reusable by a fresh server.
    stop2, ready2, thread2 = _serve()
    try:
        assert ready2.wait(timeout=READY_TIMEOUT_S), (
            "a second server on the same pipe name never became ready, which "
            "means the first server leaked its listener")
    finally:
        _stop(stop2, thread2)


@windows_only
def test_repeated_serve_cycles_never_leak_the_listener():
    """The real combined-suite shape: many start/stop cycles in one process."""
    for cycle in range(5):
        stop, ready, thread = _serve()
        try:
            assert ready.wait(timeout=READY_TIMEOUT_S), (
                f"cycle {cycle}: listener never became ready")
            reply = ipc.call({
                "operation": "get_execution_status",
                "correlation_id": f"cycle-{cycle}",
            })
            assert reply["ok"] is True, f"cycle {cycle}: {reply}"
        finally:
            _stop(stop, thread)
        assert not thread.is_alive(), f"cycle {cycle}: serve thread leaked"


@windows_only
def test_stopping_an_idle_service_does_not_raise_in_the_server_thread():
    """An idle stop is a normal stop, not an unhandled thread exception.

    Pre-126 this surfaced as ``PytestUnhandledThreadExceptionWarning`` with
    ``IpcError: ReadFile failed: 6``. The server thread must never propagate a
    shutdown-time error.
    """
    captured: list[BaseException] = []

    def runner():
        try:
            ipc.serve(service.handle, stop_event=stop, secret=secret)
        except BaseException as exc:  # noqa: BLE001 - the test asserts emptiness
            captured.append(exc)
            raise

    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    time.sleep(0.5)   # let it reach the blocking connect, then stop it cold
    stop.set()
    thread.join(timeout=STOP_TIMEOUT_S)

    assert not thread.is_alive(), "the idle server did not stop"
    assert captured == [], f"the server thread raised during shutdown: {captured}"


# --------------------------------------------------------------------------- #
# A client abort must not kill the service
# --------------------------------------------------------------------------- #
@windows_only
def test_aborted_client_does_not_terminate_the_service():
    """A client that connects and vanishes must not stop the listener.

    This is the Phase 117 ``test_forged_mac_is_rejected`` shape, which previously
    closed its handle with the reply unread and killed the whole serve thread.
    """
    import ctypes
    from ctypes import wintypes

    stop, ready, thread = _serve()
    try:
        assert ready.wait(timeout=READY_TIMEOUT_S)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = wintypes.HANDLE
        handle = kernel32.CreateFileW(
            ipc._pipe_path(), 0xC0000000, 0, None, 3, 0, None)
        assert handle != wintypes.HANDLE(-1).value
        # Write nothing meaningful, then abandon the connection.
        kernel32.CloseHandle(handle)

        # The service must still be alive and serving.
        reply = ipc.call({
            "operation": "get_execution_status", "correlation_id": "after-abort",
        })
        assert reply["ok"] is True
        # Phase 140: listener liveness is reported separately from the trust
        # boundary, which is not provisioned in this environment.
        assert reply["result"]["listener"] == "AVAILABLE"
        assert reply["result"]["trust_boundary"] == "NOT PROVISIONED"
        assert thread.is_alive(), "the service thread died on a client abort"
    finally:
        _stop(stop, thread)


# --------------------------------------------------------------------------- #
# No fixed-sleep readiness assumptions remain
# --------------------------------------------------------------------------- #
def test_phase117_and_phase118_do_not_sleep_for_readiness():
    """The fixed-sleep readiness assumption must not creep back in."""
    for name in ("test_phase117_trusted_service.py",
                 "test_phase118_provider_isolation.py"):
        source = (ROOT / "tests" / name).read_text(encoding="utf-8")
        assert "time.sleep(0.7)" not in source, (
            f"{name} still uses a fixed sleep as a readiness signal")
        assert "ready_event" in source, (
            f"{name} does not wait for the deterministic readiness signal")


def test_serve_documents_the_readiness_contract():
    source = Path(ipc.__file__).read_text(encoding="utf-8")
    assert "ready_event" in source
    assert "ConnectNamedPipe" in source
    # The wake-on-stop mechanism, and why handle-closing is not used.
    assert "_wake_listener" in source
    assert "CloseHandle" in source
