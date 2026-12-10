"""Provider credential handling for a single-operator research run.

Design
------
A provider key is stored **only** as a DPAPI-protected blob in a file whose
DACL grants the current user (and SYSTEM) exclusively. The plaintext exists in
process memory for the duration of a request and is never written to a report,
a manifest, a log line, or an exception message.

``scripts/set_openai_key.ps1`` writes the key to the user-scope environment
(``HKCU\\Environment``), which is readable by the account and by local
administrators and is not encrypted at rest. That is adequate for a convenience
shell but it is *not* the mechanism this module uses, and it is not accepted as
evidence of credential handling in the Phase 144 design.

The key is never returned by ``repr``/``str``: :class:`ProviderSecret` wraps the
bytes and redacts them. Callers that need the plaintext call
:meth:`ProviderSecret.expose` explicitly, and the only production caller is the
provider transport construction site.
"""
from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Environment variable consulted **only** when no DPAPI file is provisioned.
#: It is a transport, not the storage mechanism, and the fact that it was used
#: is recorded so a report can disclose it.
PROVIDER_SECRET_ENV = "GUARDBOUND_PROVIDER_API_KEY"
PROVIDER_SECRET_DIR_ENV = "GUARDBOUND_SECRET_DIR"

MAX_SECRET_BYTES = 4096
_MIN_SECRET_LENGTH = 16


class CredentialError(RuntimeError):
    """A provider credential is missing, unreadable, or malformed."""


@dataclass(frozen=True)
class ProviderSecret:
    """A plaintext provider key with redacted identity.

    ``redacted`` holds a non-reversible description (shape only). ``__repr__``
    and ``__str__`` never expose the value, so an accidental ``print`` or an
    exception that embeds the object cannot leak it.
    """

    provider: str
    source: str
    redacted: str
    _value: bytes

    def __repr__(self) -> str:  # noqa: D105 - deliberate redaction
        return (f"ProviderSecret(provider={self.provider!r}, "
                f"source={self.source!r}, value={self.redacted})")

    __str__ = __repr__

    def __post_init__(self) -> None:
        if not isinstance(self._value, bytes) or not self._value:
            raise CredentialError("provider secret value must be non-empty bytes")

    def expose(self) -> str:
        """Return the plaintext. Call sites must not log or persist it."""
        try:
            return self._value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CredentialError(
                "provider secret is not valid UTF-8") from exc


def describe_provider_secret(secret: ProviderSecret | None) -> str:
    """A safe one-line description: presence, provider and character count."""
    if secret is None:
        return "absent"
    return f"present ({secret.provider}, len={len(secret._value)})"


def _secret_directory() -> Path:
    configured = os.environ.get(PROVIDER_SECRET_DIR_ENV)
    if configured:
        return Path(configured)
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "Guardbound" / "secrets"


def secret_file_path(provider: str = "openai") -> Path:
    """The DPAPI blob path for ``provider``. The name carries no secret."""
    if not isinstance(provider, str) or not provider.strip():
        raise CredentialError("provider must be a non-empty string")
    safe = "".join(ch for ch in provider if ch.isalnum() or ch in "-_")
    if not safe:
        raise CredentialError("provider has no usable filename characters")
    return _secret_directory() / f"{safe}.dpapi"


def _dpapi():
    """Load the DPAPI protect/unprotect pair.

    Reuses the audited primitives in :mod:`guardbound.trust.ipc` rather than
    duplicating the ctypes bindings. On a non-Windows host DPAPI does not exist,
    and this path fails closed instead of silently storing a plaintext key.
    """
    from guardbound.trust import ipc

    ipc._windows()  # raises IpcError on unsupported platforms
    return ipc._protect, ipc._unprotect, ipc._restrict_to_owner


def store_provider_secret(
    value: str, *, provider: str = "openai", path: str | Path | None = None,
) -> Path:
    """DPAPI-protect ``value`` and write it with an owner-only DACL.

    Refuses to overwrite an existing blob: rotating a credential is a deliberate
    operator action, not a side effect of running a command twice.
    """
    if not isinstance(value, str):
        raise CredentialError("provider secret must be a string")
    value = value.strip()
    if len(value) < _MIN_SECRET_LENGTH:
        raise CredentialError(
            "provider secret is implausibly short; refusing to store it")
    if any(ch.isspace() for ch in value):
        raise CredentialError(
            "provider secret contains whitespace; the paste was likely split")
    if len(value.encode("utf-8")) > MAX_SECRET_BYTES:
        raise CredentialError("provider secret is unreasonably large")

    protect, _unprotect, restrict = _dpapi()
    target = Path(path) if path is not None else secret_file_path(provider)
    if target.exists():
        raise CredentialError(
            f"a provider secret already exists at {target}; rotate it "
            "explicitly rather than overwriting it implicitly")
    target.parent.mkdir(parents=True, exist_ok=True)
    blob = protect(value.encode("utf-8"))
    target.write_bytes(blob)
    restrict(target)
    return target


def load_provider_secret(
    *, provider: str = "openai", path: str | Path | None = None,
    allow_environment: bool = False,
) -> ProviderSecret:
    """Load a DPAPI-protected provider key, or raise.

    ``allow_environment`` permits the ``GUARDBOUND_PROVIDER_API_KEY`` transport
    when no DPAPI blob exists. It is off by default so a caller must opt into
    the weaker mechanism, and the returned ``source`` discloses which was used.
    """
    target = Path(path) if path is not None else secret_file_path(provider)
    if target.is_symlink():
        raise CredentialError("provider secret must not be a symbolic link")
    if target.is_file():
        if target.stat().st_size > MAX_SECRET_BYTES:
            raise CredentialError("provider secret blob is unreasonably large")
        _protect, unprotect, _restrict = _dpapi()
        try:
            raw = unprotect(target.read_bytes())
        except Exception as exc:
            raise CredentialError(
                "provider secret could not be decrypted with this identity; "
                "it may have been protected under a different user") from exc
        if not raw or len(raw) > MAX_SECRET_BYTES:
            raise CredentialError("provider secret blob decrypted to an invalid size")
        return ProviderSecret(
            provider=provider,
            source=f"dpapi:{target}",
            redacted=f"present (len={len(raw)})",
            _value=bytes(raw),
        )

    if allow_environment:
        candidate = os.environ.get(PROVIDER_SECRET_ENV)
        if candidate:
            raw = candidate.strip().encode("utf-8")
            if len(raw) >= _MIN_SECRET_LENGTH:
                return ProviderSecret(
                    provider=provider,
                    source=f"environment:{PROVIDER_SECRET_ENV}",
                    redacted=f"present (len={len(raw)})",
                    _value=raw,
                )

    raise CredentialError(
        f"no provider credential is provisioned for {provider!r}; store one "
        "with the DPAPI-backed loader before authorizing a paid run")


def secrets_match(left: bytes, right: bytes) -> bool:
    """Constant-time comparison for any secret equality check."""
    return hmac.compare_digest(bytes(left), bytes(right))


def redaction_targets(mapping: dict[str, Any]) -> tuple[str, ...]:
    """Keys in ``mapping`` whose values must never be serialized verbatim."""
    return tuple(
        str(key) for key in mapping
        if str(key).lower() in {
            "api_key", "apikey", "authorization", "credential", "credentials",
            "password", "secret", "token",
        }
    )
