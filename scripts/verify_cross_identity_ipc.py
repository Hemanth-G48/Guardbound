"""Phase 122 — Windows cross-identity named-pipe denial harness.

This script exists so a *genuinely distinct* Windows principal can be tested
against the real Guardbound pipe DACL. It never handles, prompts for, prints or
stores a password: the operator starts the foreign side with ``runas`` (which
prompts interactively) or under a service account.

Independent operations, each run in its own process:

  1. ``--serve-once --pipe NAME``
        Creates the pipe with exactly the DACL ``ipc.serve`` uses and waits for
        one client. Prints whether a connection arrived.

  2. ``--try-connect --pipe NAME``
        Attempts a real ``CreateFileW`` on the pipe and prints the Win32 error
        code. Run this as the identity under test.

  3. ``--try-connect-anonymous --pipe NAME``
        Same real ``CreateFileW``, but first swaps the thread token to
        ``ANONYMOUS LOGON`` (``S-1-5-7``) via ``ImpersonateAnonymousToken``.

        WARNING — measured in Phase 123, do NOT read this as a DACL proof.
        This token is denied (error 5) by the pipe even when the DACL explicitly
        grants it: ``D:(A;;FA;;;WD)`` (Everyone, full access) also returned 5, as
        did the default DACL which grants ``AN`` FILE_READ. Because the denial is
        independent of the ACE set, ``error=5`` here says nothing about DACL
        enforcement. This mode is kept only so the confound stays reproducible.

  4. ``--probe``
        Unelevated self-check: reads the live DACL from the kernel object,
        asserts its ACE set, and confirms the owning identity can connect.

A cross-identity denial is only proven when ``--try-connect`` under a real
logged-on foreign principal prints ``error=5`` (ERROR_ACCESS_DENIED), the same
command under the owning identity prints ``error=0``, **and** a control pipe whose
DACL grants that foreign SID does *not* return 5. The third condition is what
separates DACL enforcement from a blanket denial of the principal.

For a *genuine* foreign principal the third condition must succeed, so the foreign
client is started by a supported logon mechanism (``runas`` or an operator-run
second session). ``--try-connect-anonymous`` is never that mechanism: the
anonymous token is denied no matter what the DACL contains (Phase 123).

Phase 125 additions (evidence capture only, no security change)
--------------------------------------------------------------
* ``--connect-timeout-s`` bounds the server's wait with an overlapped
  ``ConnectNamedPipe``. Condition B has no client that can reach the pipe, so an
  unbounded wait would hang instead of terminating with a recorded result.
* ``--ready-file`` writes a marker *after* the pipe exists and before the connect
  wait begins, so the operator can prove the server was ready first instead of
  guessing with a sleep.
* ``--out``/``--condition`` write a machine-readable fragment of what this process
  actually observed. The fragment has no field for an expected value.

This is an operator-driven verification tool. It is intentionally not wired into
pytest: a skipped test would look like coverage while proving nothing.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
SE_KERNEL_OBJECT = 6
DACL_SECURITY_INFORMATION = 0x00000004
ERROR_ACCESS_DENIED = 5
ERROR_SUCCESS = 0
ERROR_IO_PENDING = 997
ERROR_PIPE_CONNECTED = 535
ERROR_TIMEOUT = 1460
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
PIPE_ACCESS_DUPLEX = 0x00000003
PIPE_UNLIMITED_INSTANCES = 255
# The server must never block forever: Condition B is precisely the case where no
# client can reach the pipe. FILE_FLAG_OVERLAPPED lets ConnectNamedPipe be bounded
# by a wait on its event.
FILE_FLAG_OVERLAPPED = 0x40000000
DEFAULT_CONNECT_TIMEOUT_S = 60.0


def _mods():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.CreateNamedPipeW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.ConnectNamedPipe.restype = wintypes.BOOL
    kernel32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    kernel32.DisconnectNamedPipe.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    advapi.GetSecurityInfo.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetSecurityInfo.restype = wintypes.DWORD
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulong)]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = (
        wintypes.BOOL)
    return kernel32, advapi


class _Attrs(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD),
                ("lpSecurityDescriptor", ctypes.c_void_p),
                ("bInheritHandle", wintypes.BOOL)]


def _trust_api():
    from guardbound.trust import ipc

    return ipc


def pipe_sddl() -> str:
    ipc = _trust_api()
    return ipc.pipe_security_descriptor_string(ipc.current_user_sid())


def sddl_ptr(sddl: str):
    """Build a security descriptor from an explicit SDDL string."""
    _, advapi = _mods()
    ptr = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, 1, ctypes.byref(ptr), None):
        raise SystemExit(f"SDDL conversion failed: {ctypes.get_last_error()}")
    return ptr


def create_pipe(name: str, *, overlapped: bool = False):
    """Create the pipe with exactly the DACL the service uses."""
    ipc = _trust_api()
    kernel32, _ = _mods()
    sd = ipc.build_security_descriptor(ipc.current_user_sid())
    attrs = _Attrs()
    attrs.nLength = ctypes.sizeof(_Attrs)
    attrs.lpSecurityDescriptor = sd.value
    flags = PIPE_ACCESS_DUPLEX | (FILE_FLAG_OVERLAPPED if overlapped else 0)
    handle = kernel32.CreateNamedPipeW(
        rf"\\.\pipe\{name}", flags, 0,
        PIPE_UNLIMITED_INSTANCES, 65536, 65536, 0, ctypes.byref(attrs))
    if handle == wintypes.HANDLE(-1).value:
        raise SystemExit(f"CreateNamedPipeW failed: {ctypes.get_last_error()}")
    return handle


def create_pipe_with_sddl(name: str, sddl: str, *, overlapped: bool = False):
    """TEST-ONLY: create a pipe with an explicit DACL.

    Used solely for the Phase 124 Condition C causality control, to prove that a
    denial under the production DACL is caused by the ACE set rather than by a
    blanket refusal of the principal. This is never a production configuration.
    """
    kernel32, _ = _mods()
    sd = sddl_ptr(sddl)
    attrs = _Attrs()
    attrs.nLength = ctypes.sizeof(_Attrs)
    attrs.lpSecurityDescriptor = sd.value
    flags = PIPE_ACCESS_DUPLEX | (FILE_FLAG_OVERLAPPED if overlapped else 0)
    handle = kernel32.CreateNamedPipeW(
        rf"\\.\pipe\{name}", flags, 0,
        PIPE_UNLIMITED_INSTANCES, 65536, 65536, 0, ctypes.byref(attrs))
    if handle == wintypes.HANDLE(-1).value:
        raise SystemExit(f"CreateNamedPipeW failed: {ctypes.get_last_error()}")
    return handle


def grant_sddl(foreign_sid: str) -> str:
    """TEST-ONLY SDDL granting one foreign SID full access to a probe pipe."""
    return f"D:(A;;FA;;;SY)(A;;FA;;;{foreign_sid})"


def live_dacl(handle) -> str:
    kernel32, advapi = _mods()
    sd = ctypes.c_void_p()
    status = advapi.GetSecurityInfo(
        handle, SE_KERNEL_OBJECT, DACL_SECURITY_INFORMATION,
        None, None, None, None, ctypes.byref(sd))
    if status != ERROR_SUCCESS:
        raise SystemExit(f"GetSecurityInfo failed: {status}")
    out = ctypes.c_void_p()
    if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            sd, 1, DACL_SECURITY_INFORMATION, ctypes.byref(out), None):
        raise SystemExit(f"SDDL conversion failed: {ctypes.get_last_error()}")
    text = ctypes.wstring_at(out)
    kernel32.LocalFree(out)
    kernel32.LocalFree(sd)
    return text


def try_connect(name: str) -> int:
    kernel32, _ = _mods()
    handle = kernel32.CreateFileW(
        rf"\\.\pipe\{name}", GENERIC_READ | GENERIC_WRITE, 0, None,
        OPEN_EXISTING, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    return ERROR_SUCCESS


def cmd_probe() -> int:
    ipc = _trust_api()
    handle = create_pipe("guardbound-p122-probe")
    try:
        dacl = live_dacl(handle)
        connect_error = try_connect("guardbound-p122-probe")
        owner = ipc.current_user_sid()
        print(f"owner_sid            : {owner}")
        print(f"intended_sddl        : {pipe_sddl()}")
        print(f"live_pipe_dacl       : {dacl}")
        print(f"owner_connect_error  : {connect_error}")
        foreign = ("S-1-1-0", "S-1-5-32-545", "S-1-5-11", "WD", "AU", "BU")
        leaked = [sid for sid in foreign if sid in dacl]
        print(f"foreign_aces_present : {leaked}")
        ok = connect_error == ERROR_SUCCESS and not leaked
        print(f"probe_ok             : {ok}")
        return 0 if ok else 1
    finally:
        _mods()[0].CloseHandle(handle)


def _utc_now() -> str:
    # Milliseconds, not seconds: the evidence validator requires the client to
    # have started at or after this readiness instant, and second granularity
    # would make a sub-second ordering inversion indistinguishable.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _write_fragment(path: str | None, payload: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _overlapped_connect(handle, timeout_s: float) -> tuple[bool, int, str]:
    """Bounded ``ConnectNamedPipe`` on an overlapped handle.

    Returns ``(accepted, last_error, outcome)`` where ``outcome`` is one of
    ``connected`` / ``timeout`` / ``error``. An unbounded wait is unusable for
    Condition B: the whole point of B is that no client can reach the pipe, so
    the server must terminate with a recorded result instead of hanging.
    """
    from ctypes import wintypes  # noqa: PLC0415

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    kernel32.CreateEventW.argtypes = [
        ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, ctypes.c_wchar_p]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.ConnectNamedPipe.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
    kernel32.ConnectNamedPipe.restype = wintypes.BOOL
    kernel32.GetOverlappedResult.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(OVERLAPPED),
        ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    kernel32.GetOverlappedResult.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CancelIoEx.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
    kernel32.CancelIoEx.restype = wintypes.BOOL

    event = kernel32.CreateEventW(None, True, False, None)
    if event == wintypes.HANDLE(-1).value:
        return False, ctypes.get_last_error(), "error"
    overlapped = OVERLAPPED()
    overlapped.hEvent = event
    try:
        ok = kernel32.ConnectNamedPipe(handle, ctypes.byref(overlapped))
        if ok:
            return True, ERROR_SUCCESS, "connected"
        error = ctypes.get_last_error()
        if error == ERROR_PIPE_CONNECTED:
            # A client arrived before ConnectNamedPipe; the connection is real.
            return True, ERROR_PIPE_CONNECTED, "connected"
        if error != ERROR_IO_PENDING:
            return False, error, "error"
        wait = kernel32.WaitForSingleObject(
            event, int(max(timeout_s, 0.0) * 1000))
        if wait == WAIT_TIMEOUT:
            kernel32.CancelIoEx(handle, ctypes.byref(overlapped))
            return False, ERROR_TIMEOUT, "timeout"
        transferred = wintypes.DWORD(0)
        if kernel32.GetOverlappedResult(
                handle, ctypes.byref(overlapped),
                ctypes.byref(transferred), False):
            return True, ERROR_SUCCESS, "connected"
        return False, ctypes.get_last_error(), "error"
    finally:
        kernel32.CloseHandle(event)


def cmd_serve_once(
    name: str,
    grant_sid: str | None = None,
    *,
    timeout_s: float = DEFAULT_CONNECT_TIMEOUT_S,
    ready_file: str | None = None,
    out: str | None = None,
    condition: str | None = None,
) -> int:
    kernel32, _ = _mods()
    if grant_sid:
        # TEST-ONLY DACL (Phase 124 Condition C). Never a production config.
        dacl_class = "test_only_grant"
        handle = create_pipe_with_sddl(
            name, grant_sddl(grant_sid), overlapped=True)
        label = f"TEST-ONLY grant {grant_sid}"
    else:
        dacl_class = "production"
        handle = create_pipe(name, overlapped=True)
        label = "production DACL"
    fragment: dict = {
        "kind": "server",
        "condition": (condition or "").upper() or None,
        "pipe": name,
        "dacl_class": dacl_class,
        "grant_sid": grant_sid,
        "timeout_s": timeout_s,
        "timestamp_utc": _utc_now(),
        "owner_sid": _trust_api().current_user_sid(),
    }
    accepted = False
    lines: list[str] = []
    try:
        dacl = live_dacl(handle)
        line = f"serving pipe {name!r} [{label}] dacl={dacl}"
        print(line, flush=True)
        lines.append(line)
        fragment["live_kernel_dacl"] = dacl

        # The pipe object exists and its DACL is readable: only now is the server
        # genuinely ready. The marker lets the operator order the client attempt
        # after readiness without a sleeping guess.
        fragment["ready_utc"] = _utc_now()
        _write_fragment(ready_file, {
            "ready": True, "pipe": name, "dacl_class": dacl_class,
            "timestamp_utc": fragment["ready_utc"],
        })

        accepted, error, outcome = _overlapped_connect(handle, timeout_s)
        fragment.update({
            "connect_error": error,
            "connect_outcome": outcome,
            "accepted_connection": accepted,
        })
        line = (f"client_connected={accepted} connect_error={error} "
                f"outcome={outcome}")
        print(line, flush=True)
        lines.append(line)
        return 0 if accepted else 2
    finally:
        fragment["exit_code"] = 0 if accepted else 2
        fragment["finished_utc"] = _utc_now()
        fragment["output"] = lines
        _write_fragment(out, fragment)
        kernel32.DisconnectNamedPipe(handle)
        kernel32.CloseHandle(handle)


def _thread_sid() -> str:
    """The SID the current thread actually acts as (from its token)."""
    kernel32, advapi = _mods()
    TOKEN_QUERY = 0x0008
    kernel32.OpenThreadToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
        ctypes.POINTER(wintypes.HANDLE)]
    kernel32.OpenThreadToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.GetCurrentThread.restype = wintypes.HANDLE

    token = wintypes.HANDLE()
    if not kernel32.OpenThreadToken(
            kernel32.GetCurrentThread(), TOKEN_QUERY, True,
            ctypes.byref(token)):
        return f"<no thread token: {ctypes.get_last_error()}>"
    try:
        size = wintypes.DWORD(0)
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(
                token, 1, buf, size.value, ctypes.byref(size)):
            return f"<token query failed: {ctypes.get_last_error()}>"
        # TOKEN_USER begins with a SID_AND_ATTRIBUTES: { PSID Sid; DWORD Attr }
        sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        text = ctypes.c_wchar_p()
        if not advapi.ConvertSidToStringSidW(
                ctypes.c_void_p(sid), ctypes.byref(text)):
            return f"<SID conversion failed: {ctypes.get_last_error()}>"
        value = text.value
        kernel32.LocalFree(text)
        return value
    finally:
        kernel32.CloseHandle(token)


def cmd_try_connect_anonymous(name: str) -> int:
    """Attempt a real connection while acting as ANONYMOUS LOGON.

    WARNING: measured in Phase 123 — this principal is denied by the pipe even
    when the DACL grants it (checked against a control pipe whose DACL was
    ``D:(A;;FA;;;WD)``, which still returned 5). A single 5 here therefore does
    not attribute the denial to the DACL. Retained to reproduce the confound.
    """
    kernel32, advapi = _mods()
    advapi.ImpersonateAnonymousToken.argtypes = [wintypes.HANDLE]
    advapi.ImpersonateAnonymousToken.restype = wintypes.BOOL
    advapi.RevertToSelf.restype = wintypes.BOOL
    kernel32.GetCurrentThread.restype = wintypes.HANDLE

    print(f"before_impersonation_sid={_thread_sid()}")
    if not advapi.ImpersonateAnonymousToken(kernel32.GetCurrentThread()):
        print(f"impersonation_failed error={ctypes.get_last_error()}")
        return 3
    try:
        print(f"foreign_sid={_thread_sid()}")
        error = try_connect(name)
        print(f"error={error}")
        return 0 if error == ERROR_SUCCESS else error
    finally:
        advapi.RevertToSelf()
        print(f"after_revert_sid={_thread_sid()}")


def cmd_try_connect(name: str) -> int:
    """Minimal diagnostic connect as the current identity.

    Deliberately does not emit an evidence fragment: ``cross_identity_client.py``
    is the single evidence-producing client, so all three conditions are captured
    by one attested code path instead of two that could diverge.
    """
    error = try_connect(name)
    print(f"error={error}")
    return 0 if error == ERROR_SUCCESS else error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--probe", action="store_true")
    group.add_argument("--serve-once", action="store_true")
    group.add_argument("--try-connect", action="store_true")
    group.add_argument("--try-connect-anonymous", action="store_true")
    parser.add_argument("--pipe", default="guardbound-p122-xident")
    parser.add_argument(
        "--grant-sid", default=None,
        help="TEST-ONLY: serve with a DACL that explicitly grants this SID "
             "(Phase 124 Condition C causality control)")
    parser.add_argument(
        "--connect-timeout-s", type=float, default=DEFAULT_CONNECT_TIMEOUT_S,
        help="bound on the server's wait for a client (default %(default)s s); "
             "Condition B has no client that can connect, so the wait must be "
             "bounded or the run cannot terminate")
    parser.add_argument(
        "--ready-file", default=None,
        help="write a readiness marker after the pipe exists and before the "
             "connect wait begins")
    parser.add_argument(
        "--out", default=None,
        help="write the observed server result as a JSON fragment")
    parser.add_argument(
        "--condition", default=None,
        help="condition label (A/B/C) recorded in the fragment")
    args = parser.parse_args(argv)

    if args.probe:
        return cmd_probe()
    if args.serve_once:
        return cmd_serve_once(
            args.pipe, args.grant_sid,
            timeout_s=args.connect_timeout_s,
            ready_file=args.ready_file,
            out=args.out,
            condition=args.condition,
        )
    if args.try_connect_anonymous:
        return cmd_try_connect_anonymous(args.pipe)
    return cmd_try_connect(args.pipe)


if __name__ == "__main__":
    raise SystemExit(main())
