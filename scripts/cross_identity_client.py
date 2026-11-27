"""Phase 125 — identity-attesting pipe client for the cross-identity proof.

Run this **as the principal under test**, in that principal's own logon session:

    runas /user:guardbound-foreign "cmd /c python C:\\path\\cross_identity_client.py --pipe p125a --out C:\\path\\a_client.json > C:\\path\\a_client.log 2>&1"

Design constraints (deliberate, not incidental)
-----------------------------------------------
* **No password handling of any kind.** This script neither prompts for nor
  accepts a credential; authentication happens in ``runas`` (or an equivalent
  supported logon/impersonation mechanism chosen by the operator), outside this
  process and outside the repository.
* **Standalone.** Only the standard library is imported, so it runs under an
  account that cannot import the ``guardbound`` package.
* **Self-attesting.** It reports the SID and account name the *kernel* says it is
  running as (``OpenProcessToken`` + ``TokenUser``), not an environment variable
  the caller could set. It also reports whether that token is a member of
  Administrators (``CheckTokenMembership``), so a run under an administrator can
  never be filed as a non-admin run.
* **Records only what it measured.** The Win32 error comes from
  ``CreateFileW``'s ``GetLastError``; nothing is defaulted, and no expected value
  appears anywhere in this file.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
ERROR_SUCCESS = 0
TOKEN_QUERY = 0x0008
TOKEN_USER_CLASS = 1
SECURITY_MAX_SID_SIZE = 68
DOMAIN_ALIAS_RID_ADMINS = 0x00000220  # BUILTIN\Administrators


def utc_now() -> str:
    # Milliseconds, not seconds: the evidence validator checks that this client
    # started at or after the server's readiness instant.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    return kernel32


def _advapi():
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi.LookupAccountSidW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_wchar_p,
        ctypes.POINTER(wintypes.DWORD), ctypes.c_wchar_p,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.c_int)]
    advapi.LookupAccountSidW.restype = wintypes.BOOL
    advapi.CreateWellKnownSid.argtypes = [
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD)]
    advapi.CreateWellKnownSid.restype = wintypes.BOOL
    advapi.CheckTokenMembership.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)]
    advapi.CheckTokenMembership.restype = wintypes.BOOL
    return advapi


class _Token:
    """An open process token that always closes."""

    def __init__(self) -> None:
        self.kernel32 = _kernel32()
        self.advapi = _advapi()
        self.handle = wintypes.HANDLE()
        if not self.advapi.OpenProcessToken(
                self.kernel32.GetCurrentProcess(), TOKEN_QUERY,
                ctypes.byref(self.handle)):
            raise OSError(
                f"OpenProcessToken failed: {ctypes.get_last_error()}")

    def __enter__(self) -> "_Token":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.kernel32.CloseHandle(self.handle)

    def user_sid_ptr(self) -> tuple[ctypes.c_void_p, ctypes.Array]:
        """Return the token SID pointer *and* the buffer that owns it.

        The buffer must stay alive for as long as the pointer is used; returning
        the pointer alone would hand out a reference into freed memory.
        """
        size = wintypes.DWORD(0)
        self.advapi.GetTokenInformation(
            self.handle, TOKEN_USER_CLASS, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(max(int(size.value), 8))
        if not self.advapi.GetTokenInformation(
                self.handle, TOKEN_USER_CLASS, buffer, size,
                ctypes.byref(size)):
            raise OSError(
                f"GetTokenInformation(TokenUser) failed: "
                f"{ctypes.get_last_error()}")
        # TOKEN_USER begins with SID_AND_ATTRIBUTES { PSID Sid; DWORD Attributes }
        return ctypes.c_void_p.from_buffer(buffer).value, buffer

    def sid_string(self, psid: ctypes.c_void_p) -> str:
        text = ctypes.c_wchar_p()
        if not self.advapi.ConvertSidToStringSidW(
                psid, ctypes.byref(text)):
            raise OSError(
                f"ConvertSidToStringSidW failed: {ctypes.get_last_error()}")
        try:
            return text.value or ""
        finally:
            self.kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))

    def identity(self) -> tuple[str, str]:
        psid, _buffer = self.user_sid_ptr()
        sid = self.sid_string(psid)
        name_buf = ctypes.create_unicode_buffer(256)
        domain_buf = ctypes.create_unicode_buffer(256)
        name_len = wintypes.DWORD(256)
        domain_len = wintypes.DWORD(256)
        use = ctypes.c_int(0)
        if self.advapi.LookupAccountSidW(
                None, psid, name_buf, ctypes.byref(name_len),
                domain_buf, ctypes.byref(domain_len), ctypes.byref(use)):
            name = f"{domain_buf.value}\\{name_buf.value}"
        else:
            # 1332 == ERROR_NONE_MAPPED: the SID resolves to no account name.
            # Record the SID as the name rather than inventing one; the SID is
            # the authoritative identity and is reported separately anyway.
            name = sid
        return name, sid

    def is_administrator(self) -> bool:
        sid_buf = ctypes.create_string_buffer(SECURITY_MAX_SID_SIZE)
        size = wintypes.DWORD(SECURITY_MAX_SID_SIZE)
        if not self.advapi.CreateWellKnownSid(
                26, None, sid_buf, ctypes.byref(size)):
            # WinBuiltinAdministratorsSid == 26
            raise OSError(
                f"CreateWellKnownSid failed: {ctypes.get_last_error()}")
        member = wintypes.BOOL(False)
        if not self.advapi.CheckTokenMembership(
                None, sid_buf, ctypes.byref(member)):
            raise OSError(
                f"CheckTokenMembership failed: {ctypes.get_last_error()}")
        return bool(member.value)


def try_connect(pipe: str) -> int:
    """Real ``CreateFileW`` against the pipe; the observed Win32 error."""
    kernel32 = _kernel32()
    handle = kernel32.CreateFileW(
        rf"\\.\pipe\{pipe}", GENERIC_READ | GENERIC_WRITE, 0, None,
        OPEN_EXISTING, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    return ERROR_SUCCESS


def win32_error_text(code: int) -> str:
    try:
        return ctypes.FormatError(code).strip()
    except OSError:
        return "<no message>"


def script_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipe", default=None,
                        help="pipe name to connect to (without \\\\.\\pipe\\)")
    parser.add_argument("--self-check", action="store_true",
                        help="report identity only; do not attempt a connection")
    parser.add_argument("--out", default=None,
                        help="write the JSON fragment to this path")
    parser.add_argument("--condition", default=None,
                        help="condition label (A/B/C) for the fragment")
    args = parser.parse_args(argv)

    if not args.self_check and not args.pipe:
        parser.error("--pipe is required unless --self-check is given")

    with _Token() as token:
        name, sid = token.identity()
        is_admin = token.is_administrator()

    fragment: dict[str, object] = {
        "kind": "client",
        "condition": (args.condition or "").upper() or None,
        "pipe": args.pipe,
        "timestamp_utc": utc_now(),
        "principal_name": name,
        "principal_sid": sid,
        "is_admin": is_admin,
        "script_sha256": script_sha256(),
        "python": sys.version.split()[0],
        "pid": None,
    }
    try:
        fragment["pid"] = __import__("os").getpid()
    except Exception:  # noqa: BLE001 - pid is diagnostic only
        pass

    print(f"principal_name={name}")
    print(f"principal_sid={sid}")
    print(f"is_administrator={str(is_admin).lower()}")
    print(f"script_sha256={fragment['script_sha256']}")

    # Record the exact lines this process printed, so the evidence carries the
    # captured output itself rather than a path someone has to resolve later.
    lines = [
        f"principal_name={name}",
        f"principal_sid={sid}",
        f"is_administrator={str(is_admin).lower()}",
        f"script_sha256={fragment['script_sha256']}",
    ]

    if args.self_check:
        fragment["exit_code"] = 0
        fragment["output"] = lines
        if args.out:
            _write(Path(args.out), fragment)
        return 0

    error = try_connect(args.pipe)
    print(f"pipe={args.pipe}")
    print(f"error={error}")
    print(f"error_text={win32_error_text(error)}")
    fragment["win32_error"] = error
    fragment["error_text"] = win32_error_text(error)
    fragment["output"] = lines + [
        f"pipe={args.pipe}",
        f"error={error}",
        f"error_text={win32_error_text(error)}",
    ]
    exit_code = 0 if error == ERROR_SUCCESS else error
    fragment["exit_code"] = exit_code
    if args.out:
        _write(Path(args.out), fragment)
    return exit_code


def _write(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
