"""Low-level, fail-closed persistence helpers for service-owned state.

These helpers do not make any trust decision. They exist so replay state and the
signed evidence chain are written atomically and read back strictly. A missing,
malformed or locked state file is always an error; there is no fallback to an
empty state.
"""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

MAX_STATE_BYTES = 16 * 1024 * 1024


class StateStoreError(RuntimeError):
    """A service-owned state file is missing, corrupt, locked or unwritable."""


def read_bytes_strict(path: str | Path, *, max_bytes: int = MAX_STATE_BYTES) -> bytes:
    path = Path(path)
    if path.is_symlink():
        raise StateStoreError(f"state file must not be a symbolic link: {path}")
    if not path.is_file():
        raise StateStoreError(f"state file is missing: {path}")
    size = path.stat().st_size
    if size > max_bytes:
        raise StateStoreError(f"state file is unreasonably large: {path}")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise StateStoreError(f"state file is unreadable: {path}: {exc}") from exc


def read_json_strict(path: str | Path) -> Any:
    raw = read_bytes_strict(path)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StateStoreError(f"state file is not valid UTF-8 JSON: {path}") from exc


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def _fsync_directory(directory: Path) -> None:
    if os.name == "nt":
        return
    try:
        fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    """Write ``data`` to ``path`` atomically and durably."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        _fsync_directory(path.parent)
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: str | Path, value: Any) -> None:
    atomic_write_bytes(path, canonical_json_bytes(value) + b"\n")


def append_line_durable(path: str | Path, data: bytes) -> None:
    """Append one complete line and fsync it before returning."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


@contextmanager
def exclusive_lock(path: str | Path) -> Iterator[None]:
    """Create an exclusive lock sidecar or fail closed.

    The service is the only writer for its state; a pre-existing lock means a
    previous writer crashed or another process is active. Neither is silently
    ignored.
    """
    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise StateStoreError(
            f"service state is locked: {lock_path}. Verify no service writer "
            "is running, preserve the state, then remove the stale lock "
            "explicitly.") from exc
    try:
        os.write(fd, json.dumps({"pid": os.getpid()}).encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        yield
    finally:
        try:
            lock_path.unlink()
        except OSError as exc:
            raise StateStoreError(
                f"failed to remove service state lock {lock_path}: {exc}") from exc


def strict_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSONL file whose every line must be a complete JSON object."""
    path = Path(path)
    if not path.is_file():
        raise StateStoreError(f"JSONL state file is missing: {path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise StateStoreError(f"JSONL state file is unreadable: {path}: {exc}") from exc
    if raw and not raw.endswith(b"\n"):
        raise StateStoreError(
            f"JSONL state file has a truncated final row: {path}")
    rows: list[dict[str, Any]] = []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StateStoreError(f"JSONL state file is not UTF-8: {path}") from exc
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise StateStoreError(f"JSONL state file has a blank line {line_number}: {path}")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise StateStoreError(
                f"JSONL state file has invalid JSON at line {line_number}: "
                f"{path}: {exc}") from exc
        if not isinstance(row, dict):
            raise StateStoreError(
                f"JSONL state file line {line_number} is not an object: {path}")
        rows.append(row)
    return rows
