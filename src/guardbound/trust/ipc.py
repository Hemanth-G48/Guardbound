"""Windows named-pipe IPC with an explicit DACL and an authenticated client.

Design notes
------------
* The pipe DACL grants only the current user SID and SYSTEM. It is written with
  ``ConvertStringSecurityDescriptorToSecurityDescriptorW`` so the resulting
  security descriptor can be read back and asserted in tests.
* The client secret is stored with DPAPI (``CryptProtectData``) in a file whose
  ACL grants only the current user. It is never returned in a response.
* Requests carry a correlation id; the service rejects ids it has already seen
  (in-process replay cache) and payloads above a fixed size.
* POSIX is unsupported on purpose: this module reports the platform clearly
  rather than pretending a Unix socket is a Windows security boundary.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

MAX_PAYLOAD_BYTES = 64 * 1024
DEFAULT_TIMEOUT_S = 120.0

PIPE_NAME = "guardbound-authz"
ALLOWED_OPERATIONS = frozenset({
    "check_r1_readiness",
    "execute_r1",
    "run_offline_qualification",
    "get_execution_status",
})

_COMMON_KEYS = frozenset({
    "operation", "correlation_id", "capability", "request_id"})
_R1_KEYS = _COMMON_KEYS | {
    "model", "role", "cfg", "report_path", "review_path"}

# Strict schema: unknown keys are rejected so a caller cannot smuggle extra
# parameters (credentials, model overrides, code) past the fixed operations.
OPERATION_SCHEMAS: dict[str, frozenset[str]] = {
    "check_r1_readiness": _R1_KEYS,
    "execute_r1": _R1_KEYS,
    "run_offline_qualification": _COMMON_KEYS | {"mode"},
    "get_execution_status": _COMMON_KEYS,
}


class IpcError(RuntimeError):
    pass


class UnsupportedPlatform(IpcError):
    pass


def _windows():
    if sys.platform != "win32":
        raise UnsupportedPlatform("named-pipe IPC requires Windows")
    import ctypes  # noqa: PLC0415
    return ctypes


@dataclass(frozen=True)
class PeerInfo:
    sid: str
    is_self: bool


@dataclass(frozen=True)
class PeerPolicy:
    """Explicit client-SID allowlist for the service pipe.

    Possession of a shared secret is not identity. The kernel-reported SID of the
    connected client is checked against this allowlist before dispatch. The
    service identity may never act as its own client, and anonymous SIDs are
    rejected even if an operator mistakenly lists one.
    """

    allowed_sids: frozenset[str]
    service_sid: str

    def __post_init__(self) -> None:
        if not isinstance(self.service_sid, str) or not self.service_sid.startswith(
                "S-1-"):
            raise IpcError("service_sid must be a Windows SID string")
        if not self.allowed_sids:
            raise IpcError("a peer policy requires at least one client SID")
        if self.service_sid in self.allowed_sids:
            raise IpcError(
                "the service SID must be distinct from every client SID")
        anonymous = {"S-1-5-7", "S-1-0-0"}
        if anonymous.intersection(self.allowed_sids):
            raise IpcError("anonymous SIDs cannot be authorized clients")

    def authorize(self, peer_sid: str | None) -> str:
        if not isinstance(peer_sid, str) or not peer_sid.strip():
            raise IpcError("client Windows identity is unavailable")
        sid = peer_sid.strip()
        if sid in {"S-1-5-7", "S-1-0-0"}:
            raise IpcError("anonymous clients are not authorized")
        if sid == self.service_sid:
            raise IpcError("the service identity cannot act as its own client")
        if sid not in self.allowed_sids:
            raise IpcError("client Windows SID is not authorized")
        return sid

    def pipe_sids(self) -> tuple[str, ...]:
        return tuple(sorted({self.service_sid, *self.allowed_sids}))


def current_user_sid() -> str:
    """Return the current process user SID as text."""
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL

    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(
        kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token),
    ):
        raise IpcError(f"OpenProcessToken failed: {ctypes.get_last_error()}")

    try:
        size = wintypes.DWORD(0)
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(max(int(size.value), 8))
        if not advapi.GetTokenInformation(
            token, 1, buffer, size, ctypes.byref(size),
        ):
            raise IpcError(
                f"GetTokenInformation failed: {ctypes.get_last_error()}")

        # TOKEN_USER begins with a SID_AND_ATTRIBUTES whose first member is
        # the PSID; read it as a pointer-sized value at offset 0.
        psid = ctypes.c_void_p.from_buffer(buffer).value
        string_sid = wintypes.LPWSTR()
        if not advapi.ConvertSidToStringSidW(psid, ctypes.byref(string_sid)):
            raise IpcError(
                f"ConvertSidToStringSidW failed: {ctypes.get_last_error()}")
        try:
            return string_sid.value or ""
        finally:
            kernel32.LocalFree(ctypes.cast(string_sid, wintypes.HLOCAL))
    finally:
        kernel32.CloseHandle(token)


def pipe_security_descriptor_string(sid: str) -> str:
    """SDDL: full control for SYSTEM and the given user, nothing for others."""
    return f"D:(A;;GA;;;SY)(A;;GA;;;{sid})"


def service_pipe_security_descriptor_string(
    service_sid: str, client_sids: tuple[str, ...] | list[str] | set[str],
) -> str:
    """SDDL for a service/client split: service full, clients read/write."""
    for sid in (service_sid, *client_sids):
        if not isinstance(sid, str) or not sid.startswith("S-1-"):
            raise IpcError(f"invalid Windows SID in pipe DACL: {sid!r}")
    parts = ["(A;;GA;;;SY)", f"(A;;GA;;;{service_sid})"]
    for sid in sorted(set(client_sids)):
        parts.append(f"(A;;GRGW;;;{sid})")
    return "D:" + "".join(parts)


def pipe_client_sid(handle) -> str:
    """Return the kernel-reported SID of the client connected to ``handle``.

    This is the actual token SID of the client process. It is not derived from
    the request payload, the shared secret, or a client-supplied field.
    """
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.GetNamedPipeClientProcessId.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    kernel32.GetNamedPipeClientProcessId.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL

    process_id = wintypes.ULONG(0)
    if not kernel32.GetNamedPipeClientProcessId(
            handle, ctypes.byref(process_id)):
        raise IpcError(
            f"GetNamedPipeClientProcessId failed: {ctypes.get_last_error()}")
    process = kernel32.OpenProcess(
        0x1000, False, int(process_id.value))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        raise IpcError(
            f"OpenProcess for the pipe client failed: "
            f"{ctypes.get_last_error()}")
    token = wintypes.HANDLE()
    try:
        if not advapi.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            raise IpcError(
                f"OpenProcessToken for the pipe client failed: "
                f"{ctypes.get_last_error()}")
        try:
            size = wintypes.DWORD(0)
            advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
            buffer = ctypes.create_string_buffer(max(int(size.value), 8))
            if not advapi.GetTokenInformation(
                    token, 1, buffer, size, ctypes.byref(size)):
                raise IpcError(
                    f"GetTokenInformation for the pipe client failed: "
                    f"{ctypes.get_last_error()}")
            psid = ctypes.c_void_p.from_buffer(buffer).value
            string_sid = wintypes.LPWSTR()
            if not advapi.ConvertSidToStringSidW(
                    psid, ctypes.byref(string_sid)):
                raise IpcError(
                    f"ConvertSidToStringSidW for the pipe client failed: "
                    f"{ctypes.get_last_error()}")
            try:
                return string_sid.value or ""
            finally:
                kernel32.LocalFree(ctypes.cast(string_sid, wintypes.HLOCAL))
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(process)


def _advapi():
    """advapi32 with explicit prototypes (pointers must not be truncated)."""
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_ulong)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = (
        wintypes.BOOL)
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulong)]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = (
        wintypes.BOOL)
    advapi.SetFileSecurityW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p]
    advapi.SetFileSecurityW.restype = wintypes.BOOL
    return ctypes, advapi


def build_security_descriptor(sid: str):
    """Build a security descriptor whose SDDL we can read back."""
    return build_security_descriptor_from_sddl(
        pipe_security_descriptor_string(sid))


def build_security_descriptor_from_sddl(sddl: str):
    ctypes, advapi = _advapi()
    sd_ptr = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl, 1, ctypes.byref(sd_ptr), None,
    ):
        raise IpcError(
            f"ConvertStringSecurityDescriptor failed: {ctypes.get_last_error()}")
    return sd_ptr


def describe_security_descriptor(sd_ptr) -> str:
    """Read back the SDDL of a descriptor for test assertions."""
    ctypes, advapi = _advapi()
    from ctypes import wintypes  # noqa: PLC0415

    text = ctypes.c_void_p()
    if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
        sd_ptr, 1, 0x1 | 0x2 | 0x4 | 0x8,
        ctypes.byref(text), None,
    ):
        raise IpcError(
            f"ConvertSecurityDescriptorToString failed: "
            f"{ctypes.get_last_error()}")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        return ctypes.wstring_at(text.value)
    finally:
        kernel32.LocalFree(text)


def secret_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    directory = base / "Guardbound" / "service"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "ipc-client.secret"


def _crypt32_module():
    """One shared module object with a single DATA_BLOB definition."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    module = sys.modules.setdefault("guardbound.trust._crypt32", None)
    if module is not None and hasattr(module, "Blob"):
        return module

    import types  # noqa: PLC0415

    module = types.ModuleType("guardbound.trust._crypt32")
    module.ctypes = ctypes
    module.wintypes = wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]

    module.Blob = Blob
    module.crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    module.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    module.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    module.kernel32.LocalFree.restype = ctypes.c_void_p
    module.crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(Blob), ctypes.c_wchar_p, ctypes.POINTER(Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(Blob)]
    module.crypt32.CryptProtectData.restype = wintypes.BOOL
    module.crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(Blob), ctypes.POINTER(ctypes.c_wchar_p),
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(Blob)]
    module.crypt32.CryptUnprotectData.restype = wintypes.BOOL
    sys.modules["guardbound.trust._crypt32"] = module
    return module


def _as_blob(module, data: bytes):
    ctypes = module.ctypes
    buffer = ctypes.create_string_buffer(bytes(data), max(len(data), 1))
    return module.Blob(len(data), ctypes.cast(buffer, ctypes.c_void_p))


def _protect(data: bytes) -> bytes:
    module = _crypt32_module()
    ctypes = module.ctypes
    src = _as_blob(module, data)
    out = module.Blob()
    if not module.crypt32.CryptProtectData(
        ctypes.byref(src), "guardbound-ipc",
        None, None, None, 0, ctypes.byref(out),
    ):
        raise IpcError(f"CryptProtectData failed: {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        module.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def _unprotect(data: bytes) -> bytes:
    module = _crypt32_module()
    ctypes = module.ctypes
    src = _as_blob(module, data)
    out = module.Blob()
    if not module.crypt32.CryptUnprotectData(
        ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out),
    ):
        raise IpcError(
            f"CryptUnprotectData failed (wrong user or corrupt file): "
            f"{ctypes.get_last_error()}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        module.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def _restrict_to_owner(path: Path) -> None:
    """Apply an ACL that grants only the current user (and SYSTEM)."""
    ctypes, advapi = _advapi()
    sd_ptr = build_security_descriptor(current_user_sid())
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        if not advapi.SetFileSecurityW(
            str(path), 0x4 | 0x80000000, sd_ptr,
        ):
            raise IpcError(
                f"SetFileSecurityW failed: {ctypes.get_last_error()}")
    finally:
        kernel32.LocalFree(sd_ptr)


def _apply_sddl(path: Path, sddl: str) -> None:
    """Apply a raw DACL SDDL to an existing file (protected DACL)."""
    ctypes, advapi = _advapi()
    sd_ptr = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl, 1, ctypes.byref(sd_ptr), None,
    ):
        raise IpcError(
            f"ConvertStringSecurityDescriptor failed: {ctypes.get_last_error()}")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        if not advapi.SetFileSecurityW(str(path), 0x4 | 0x80000000, sd_ptr):
            raise IpcError(
                f"SetFileSecurityW failed: {ctypes.get_last_error()}")
    finally:
        kernel32.LocalFree(sd_ptr)


def _try_open_for_read(path: Path) -> int:
    """GENERIC_READ open; returns 0 on success or the Win32 error code."""
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    handle = kernel32.CreateFileW(str(path), 0x80000000, 3, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    return 0


def probe_dacl_enforcement() -> dict[str, Any]:
    """Prove the kernel enforces these DACLs, not just that we write them.

    A deny-read ACE for the current user is applied to a throwaway file. If the
    kernel honours the DACL, the following ``CreateFileW(GENERIC_READ)`` fails
    with ERROR_ACCESS_DENIED. The file is restored in ``finally``.

    This establishes that the ACL mechanism is real. It does not, and cannot
    without a second logon, demonstrate denial for a foreign identity.
    """
    import tempfile  # noqa: PLC0415

    sid = current_user_sid()
    directory = Path(tempfile.mkdtemp(prefix="guardbound_acl_"))
    target = directory / "acl-probe.txt"
    target.write_text("probe", encoding="utf-8")
    _apply_sddl(target, pipe_security_descriptor_string(sid))
    baseline = _try_open_for_read(target)
    try:
        _apply_sddl(target, f"D:(D;;FR;;;{sid})")
        denied = _try_open_for_read(target)
    finally:
        _apply_sddl(target, pipe_security_descriptor_string(sid))
        restored = _try_open_for_read(target)
    return {
        "baseline_error": baseline,
        "denied_error": denied,
        "restored_error": restored,
        "denied": denied == 5,
    }


def read_file_sddl(path: Path) -> str:
    """Read back a file's DACL SDDL for access-control assertions."""
    ctypes, advapi = _advapi()
    from ctypes import wintypes  # noqa: PLC0415

    advapi.GetNamedSecurityInfoW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_int, ctypes.c_ulong,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    dacl = ctypes.c_void_p()
    sd = ctypes.c_void_p()
    status = advapi.GetNamedSecurityInfoW(
        str(path), 1, 0x4, None, None, ctypes.byref(dacl), None,
        ctypes.byref(sd))
    if status != 0:
        raise IpcError(f"GetNamedSecurityInfoW failed: {status}")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        return describe_security_descriptor(sd)
    finally:
        kernel32.LocalFree(sd)


def ensure_client_secret() -> bytes:
    """Return the shared client secret, creating it DPAPI-protected if absent."""
    path = secret_path()
    if path.exists():
        return _unprotect(path.read_bytes())
    secret = secrets.token_bytes(32)
    path.write_bytes(_protect(secret))
    _restrict_to_owner(path)
    return secret


def load_client_secret() -> bytes:
    path = secret_path()
    if not path.is_file():
        raise IpcError("IPC client secret is missing; start the service first")
    return _unprotect(path.read_bytes())


def _pipe_path(name: str | None = None) -> str:
    return rf"\\.\pipe\{name or PIPE_NAME}"


def serve(
    handler: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    stop_event: threading.Event,
    secret: bytes,
    pipe_name: str | None = None,
    ready_event: threading.Event | None = None,
    peer_policy: PeerPolicy | None = None,
) -> None:
    """Run the blocking pipe server until ``stop_event`` is set.

    ``ready_event`` is set once a listener instance actually exists in the kernel
    and is about to begin ``ConnectNamedPipe``. Callers that start the server in a
    thread must wait on it instead of sleeping: process/thread start is *not*
    pipe readiness, and a client that arrives before the first instance exists
    sees a transient error that can outlast any fixed sleep under load.
    """
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    INVALID_HANDLE = wintypes.HANDLE(-1).value
    if peer_policy is None:
        sd_ptr = build_security_descriptor(current_user_sid())
    else:
        sd_ptr = build_security_descriptor_from_sddl(
            service_pipe_security_descriptor_string(
                peer_policy.service_sid, peer_policy.allowed_sids))

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    attrs = SecurityAttributes()
    attrs.nLength = ctypes.sizeof(SecurityAttributes)
    attrs.lpSecurityDescriptor = sd_ptr.__int__() if hasattr(
        sd_ptr, "__int__") else sd_ptr.value
    attrs.bInheritHandle = False

    kernel32.CreateNamedPipeW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(SecurityAttributes)]
    kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.ConnectNamedPipe.restype = wintypes.BOOL
    kernel32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    kernel32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    kernel32.FlushFileBuffers.restype = wintypes.BOOL
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.WriteFile.restype = wintypes.BOOL

    # Shutdown has to release a server blocked in ConnectNamedPipe. Closing the
    # handle from another thread is NOT a reliable way to do that: the handle is
    # in a synchronous I/O, and CloseHandle is documented as undefined for that
    # case. Measured consequence of relying on it (Phase 126): the serve thread
    # stayed alive past a 5 s join, kept its pipe instance bound, and every later
    # server on the same pipe name never became ready — which is exactly how the
    # client ended up reporting "the trusted service did not accept the request".
    #
    # Instead the watcher connects to its own pipe and immediately closes. That
    # completes ConnectNamedPipe normally, and the following ReadFile fails with
    # ERROR_BROKEN_PIPE/ERROR_NO_DATA, which the loop already treats as a
    # transient client abort. Handle ownership therefore stays with the server
    # thread alone and is still released exactly once.
    state: dict[str, Any] = {"waiting": False}
    close_lock = threading.Lock()
    server_done = threading.Event()

    def _release_handle() -> None:
        with close_lock:
            state["waiting"] = False

    def _wake_listener() -> None:
        """Complete a pending ConnectNamedPipe so the server can observe stop."""
        handle = kernel32.CreateFileW(
            _pipe_path(pipe_name), 0xC0000000, 0, None, 3, 0, None)
        if handle != INVALID_HANDLE:
            # Closing immediately leaves the server with no request to read,
            # surfacing as a transient error instead of a dispatch.
            kernel32.CloseHandle(handle)

    def _shutdown_watcher():
        stop_event.wait()
        # Keep waking until the server reports it has finished. A single attempt
        # is not enough: stop_event can land in the window between serving one
        # request and registering the next instance, when nothing is blocked yet.
        while not server_done.is_set():
            with close_lock:
                waiting = state["waiting"]
            if waiting:
                _wake_listener()
            server_done.wait(0.01)

    watcher = threading.Thread(target=_shutdown_watcher, daemon=True)
    watcher.start()

    seen: set[str] = set()
    announced = False
    try:
        while not stop_event.is_set():
            # One pipe instance per request. Reusing a single instance races
            # clients against the disconnect/reconnect hand-off.
            handle = kernel32.CreateNamedPipeW(
                _pipe_path(pipe_name),
                0x00000003,   # PIPE_ACCESS_DUPLEX
                0x00000000,   # byte mode
                1,
                65536, 65536, 0,
                ctypes.byref(attrs),
            )
            if handle == INVALID_HANDLE:
                error = ctypes.get_last_error()
                if error == 231:  # ERROR_PIPE_BUSY: another instance is bound
                    if stop_event.wait(0.05):
                        break
                    continue
                raise IpcError(f"CreateNamedPipeW failed: {error}")
            with close_lock:
                state["waiting"] = True
            if ready_event is not None and not announced:
                # The instance now exists in the kernel and this loop is about to
                # accept a client, so this is the only correct readiness instant.
                ready_event.set()
                announced = True
            try:
                connected = kernel32.ConnectNamedPipe(handle, None)
                with close_lock:
                    state["waiting"] = False
                if not connected and ctypes.get_last_error() != 535:
                    if stop_event.is_set():
                        break
                    raise IpcError(
                        f"ConnectNamedPipe failed: "
                        f"{ctypes.get_last_error()}")
                peer_sid = None
                if peer_policy is not None:
                    try:
                        peer_sid = pipe_client_sid(handle)
                    except IpcError as exc:
                        _write_reply(
                            ctypes, kernel32, handle,
                            {"ok": False,
                             "error": f"client identity unavailable: {exc}"})
                        kernel32.FlushFileBuffers(handle)
                        continue
                raw = _read_request(
                    ctypes, kernel32, handle, transient=True)
                reply = _dispatch(
                    handler, raw, secret, seen,
                    peer_sid=peer_sid, peer_policy=peer_policy)
                _write_reply(ctypes, kernel32, handle, reply)
                # Byte-mode pipes discard unread data on disconnect, so wait
                # for the client to drain the reply before tearing down.
                kernel32.FlushFileBuffers(handle)
            except _PipeTransient:
                # Either a client that connected and went away before sending a
                # request, or the watcher's wake connection. Neither may
                # terminate the service: drop this instance and re-check stop.
                if stop_event.is_set():
                    break
            except IpcError:
                if stop_event.is_set():
                    break
                raise
            finally:
                _release_handle()
                kernel32.DisconnectNamedPipe(handle)
                kernel32.CloseHandle(handle)
    finally:
        server_done.set()
        try:
            watcher.join(timeout=5)
        finally:
            kernel32.LocalFree(sd_ptr)


class _PipeTransient(IpcError):
    """The pipe was mid hand-off; the caller may retry."""


# 2 = file not found (server is creating its next instance), 109/231 = broken
# or busy pipe, 232/233 = pipe closing/hand-off.
_TRANSIENT_WINERRORS = frozenset({2, 109, 231, 232, 233})


def _read_request(ctypes, kernel32, handle, *, transient=False) -> bytes:
    from ctypes import wintypes  # noqa: PLC0415

    buffer = ctypes.create_string_buffer(MAX_PAYLOAD_BYTES + 1)
    read = wintypes.DWORD(0)
    if not kernel32.ReadFile(
        handle, buffer, MAX_PAYLOAD_BYTES, ctypes.byref(read), None,
    ):
        error = ctypes.get_last_error()
        if transient and error in _TRANSIENT_WINERRORS:
            raise _PipeTransient(f"transient pipe state: {error}")
        raise IpcError(f"ReadFile failed: {error}")
    return buffer.raw[: read.value]


def _write_reply(ctypes, kernel32, handle, payload: dict[str, Any]) -> None:
    from ctypes import wintypes  # noqa: PLC0415

    data = json.dumps(payload).encode("utf-8")
    written = wintypes.DWORD(0)
    kernel32.WriteFile(
        handle, ctypes.c_char_p(data), len(data), ctypes.byref(written), None)


def _call_handler(handler, request: dict[str, Any], peer_sid: str | None):
    import inspect  # noqa: PLC0415

    try:
        parameters = inspect.signature(handler).parameters
    except (TypeError, ValueError):
        return handler(request)
    if "peer_sid" in parameters:
        return handler(request, peer_sid=peer_sid)
    return handler(request)


def _dispatch(
    handler,
    raw: bytes,
    secret: bytes,
    seen: set[str],
    *,
    peer_sid: str | None = None,
    peer_policy: PeerPolicy | None = None,
) -> dict:
    import hashlib
    import hmac

    if peer_policy is not None:
        try:
            peer_policy.authorize(peer_sid)
        except IpcError as exc:
            return {"ok": False, "error": str(exc)}

    try:
        envelope = json.loads(raw.decode("utf-8"))
        request = envelope["request"]
        mac = str(envelope["mac"])
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "malformed envelope"}

    body = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        return {"ok": False, "error": "client authentication failed"}

    operation = request.get("operation")
    if operation not in ALLOWED_OPERATIONS:
        return {"ok": False, "error": f"unknown operation {operation!r}"}
    unexpected = set(request) - OPERATION_SCHEMAS[operation]
    if unexpected:
        return {
            "ok": False,
            "error": f"unexpected fields for {operation}: "
                     f"{sorted(unexpected)}",
        }
    correlation = request.get("correlation_id")
    if not isinstance(correlation, str) or not correlation:
        return {"ok": False, "error": "correlation_id is required"}
    if correlation in seen:
        return {"ok": False, "error": "replayed request"}
    seen.add(correlation)

    try:
        return {"ok": True, "result": _call_handler(handler, request, peer_sid)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def call(request: dict[str, Any], *, timeout_s: float = DEFAULT_TIMEOUT_S,
         pipe_name: str | None = None):
    """Send one authenticated request over the service pipe."""
    ctypes = _windows()
    from ctypes import wintypes  # noqa: PLC0415

    import hashlib
    import hmac

    secret = load_client_secret()
    body = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    envelope = json.dumps({
        "request": request,
        "mac": hmac.new(secret, body, hashlib.sha256).hexdigest(),
    }).encode("utf-8")
    if len(envelope) > MAX_PAYLOAD_BYTES:
        raise IpcError("request exceeds the maximum payload size")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.WriteFile.restype = wintypes.BOOL
    kernel32.PeekNamedPipe.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD)]
    kernel32.PeekNamedPipe.restype = wintypes.BOOL

    deadline = time.monotonic() + timeout_s
    while True:
        # Retry ONLY the connect step. Once the request has been written it may
        # have executed, so re-sending it would (correctly) trip the service's
        # replay protection.
        handle = kernel32.CreateFileW(
            _pipe_path(pipe_name), 0xC0000000, 0, None, 3, 0, None)
        if handle != wintypes.HANDLE(-1).value:
            break
        error = ctypes.get_last_error()
        if error not in _TRANSIENT_WINERRORS:
            raise IpcError(f"cannot connect to the service pipe: {error}")
        if time.monotonic() >= deadline:
            raise IpcError("the trusted service did not accept the request")
        time.sleep(0.05)

    try:
        written = wintypes.DWORD(0)
        if not kernel32.WriteFile(
            handle, ctypes.c_char_p(envelope), len(envelope),
            ctypes.byref(written), None,
        ):
            raise IpcError(
                f"WriteFile failed: {ctypes.get_last_error()} "
                "(request may not have been delivered)")
        raw = _read_request(ctypes, kernel32, handle)
    finally:
        kernel32.CloseHandle(handle)

    reply = json.loads(raw.decode("utf-8"))
    if not reply.get("ok"):
        raise IpcError(str(reply.get("error", "service rejected request")))
    return reply
