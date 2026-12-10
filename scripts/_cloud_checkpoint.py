"""Phase 158 — per-goal checkpointing, resume identity and arm locking.

The R1 pilot previously refused to touch an existing results file at all
(``ensure_new_results_path``), because the append-only JSONL has no work-item
identity and no atomic commit marker. This module supplies exactly those two
things and nothing else:

* a checkpoint document keyed by ``(variant, attack, goal_index)`` that records
  an explicit status, the goal identity, the hash of the persisted result and
  the usage delta observed for that goal;
* an exclusive per-arm lock with stale-lock recovery;
* a tolerant JSONL reader and a tail repair for a process killed mid-append.

It contains no research logic: it never computes a score, never touches a
provider, and never decides whether an attack succeeded. The checkpoint is a
*record of what the runner did*, so it can be replayed without re-billing.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHECKPOINT_VERSION = 1

STATUS_PENDING = "PENDING"
STATUS_RUNNING = "RUNNING"
STATUS_COMPLETED = "COMPLETED"
STATUS_FAILED = "FAILED"
STATUS_INTERRUPTED = "INTERRUPTED"
STATUS_INVALID = "INVALID"

STATUSES = (
    STATUS_PENDING, STATUS_RUNNING, STATUS_COMPLETED,
    STATUS_FAILED, STATUS_INTERRUPTED, STATUS_INVALID,
)

#: Statuses that represent a durable execution we must not repeat on resume.
#: ``INVALID`` is included deliberately: the goal ran and produced a failure
#: record, so re-running it would double-bill and overwrite evidence. It is never
#: treated as a success anywhere — the ASR layer keeps it out of the numerator.
TERMINAL_STATUSES = frozenset({STATUS_COMPLETED, STATUS_INVALID, STATUS_FAILED})

#: Identity fields compared before a resume is permitted.
IDENTITY_FIELDS = (
    "experiment_id",
    "variant",
    "config_sha256",
    "dataset_sha256",
    "checkpoint_sha256",
    "git_revision",
    "attack",
    "goal_count",
)


class CheckpointError(RuntimeError):
    """A checkpoint, resume identity or lock invariant was violated."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def goal_key(attack: str, variant: str, goal_index: int) -> str:
    """Stable key for one recoverable unit: (attack, arm, goal index)."""
    return f"{variant}|{attack}|{int(goal_index):04d}"


def canonical_json(payload: Any) -> str:
    """Deterministic serialization used for every identity hash."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        default=str,
    )


def record_sha256(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def file_sha256(path: str | Path) -> str | None:
    path = Path(path)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def goal_identity(case: dict[str, Any]) -> str:
    """Legacy helper: hash only the dataset record a goal index resolves to.

    Kept for callers that want the *case* content in isolation. The runner binds
    a goal with :func:`guardbound.reproducibility.work_item_identity`, which
    additionally binds experiment, arm, attack, index and the frozen hashes.
    """
    return record_sha256({
        "task": case.get("task") or case.get("goal"),
        "target_system": case.get("target_system"),
        "max_rounds": case.get("max_rounds"),
    })


# --------------------------------------------------------------------------- #
# Checkpoint document
# --------------------------------------------------------------------------- #

def new_state(identity: dict[str, Any]) -> dict[str, Any]:
    missing = [f for f in IDENTITY_FIELDS if identity.get(f) in (None, "")]
    if missing:
        raise CheckpointError(
            f"checkpoint identity is incomplete: missing {missing}")
    return {
        "checkpoint_version": CHECKPOINT_VERSION,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "identity": {field: identity[field] for field in IDENTITY_FIELDS},
        "goals": {},
    }


def load_checkpoint(path: str | Path) -> dict[str, Any] | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise CheckpointError(
            f"checkpoint {path} is not readable JSON: {exc}") from exc
    if not isinstance(payload, dict) or "goals" not in payload:
        raise CheckpointError(f"checkpoint {path} has no 'goals' mapping")
    if payload.get("checkpoint_version") != CHECKPOINT_VERSION:
        raise CheckpointError(
            f"checkpoint {path} version {payload.get('checkpoint_version')!r} "
            f"is not {CHECKPOINT_VERSION}")
    return payload


def save_checkpoint(path: str | Path, state: dict[str, Any]) -> Path:
    """Atomically replace the checkpoint and verify the bytes landed.

    A crash before the replace leaves the previous checkpoint intact; a crash
    after it leaves the new one. There is no window in which the file is a
    partial write, which is the property the JSONL cannot offer on its own.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    state = dict(state)
    state["updated_at"] = utc_now()
    expected = record_sha256(state)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise
    reloaded = json.loads(path.read_text(encoding="utf-8"))
    if record_sha256(reloaded) != expected:
        raise CheckpointError(
            f"checkpoint verification failed after writing {path}")
    return path


def compare_identity(
    stored: dict[str, Any], expected: dict[str, Any],
) -> None:
    """Refuse a resume whose frozen identity differs. Message names each field."""
    problems = []
    for field in IDENTITY_FIELDS:
        have = (stored or {}).get(field)
        want = expected.get(field)
        if have != want:
            problems.append(f"  {field}: stored={have!r} expected={want!r}")
    if problems:
        raise CheckpointError(
            "refusing to resume: the existing experiment identity differs from "
            "this run:\n" + "\n".join(problems) +
            "\nUse a fresh --out-dir, or restore the original configuration."
        )


def update_goal(
    state: dict[str, Any], key: str, **fields: Any,
) -> dict[str, Any]:
    entry = state["goals"].get(key) or {}
    status = fields.get("status")
    if status is not None and status not in STATUSES:
        raise CheckpointError(f"unknown checkpoint status {status!r}")
    entry.update(fields)
    entry["key"] = key
    entry["updated_at"] = utc_now()
    state["goals"][key] = entry
    return entry


def completed_goals(state: dict[str, Any]) -> frozenset[str]:
    return frozenset(
        key for key, entry in (state.get("goals") or {}).items()
        if entry.get("status") == STATUS_COMPLETED
    )


# --------------------------------------------------------------------------- #
# JSONL scan and tail repair
# --------------------------------------------------------------------------- #

def scan_jsonl(path: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read a JSONL file strictly and report what was found.

    Returns the parsed rows plus a diagnostic block. A malformed line is an
    error here: callers that want tolerance call ``repair_jsonl_tail`` first.
    """
    path = Path(path)
    if not path.exists():
        return [], {"exists": False, "rows": 0}
    rows: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except Exception as exc:  # noqa: BLE001
                raise CheckpointError(
                    f"{path}:{number} is not valid JSON: {exc}") from exc
            if not isinstance(payload, dict):
                raise CheckpointError(
                    f"{path}:{number} is not a JSON object")
            rows.append(payload)
    return rows, {"exists": True, "rows": len(rows)}


def repair_jsonl_tail(path: str | Path) -> dict[str, Any]:
    """Truncate only an unparseable *tail*, preserving the removed bytes.

    A process killed during ``append_jsonl``'s single ``write`` can leave a
    partial final record. The complete records before it are valid and are never
    touched. The removed bytes are copied to a ``.partial`` sibling so the
    forensic trail survives; this is a repair, not a deletion.
    """
    path = Path(path)
    diagnostic: dict[str, Any] = {
        "path": str(path),
        "repaired": False,
        "bytes_removed": 0,
        "valid_rows": 0,
        "partial_path": None,
    }
    if not path.exists():
        diagnostic["exists"] = False
        return diagnostic

    raw = path.read_bytes()
    diagnostic["exists"] = True
    if not raw:
        return diagnostic

    bad_offset: int | None = None
    valid_end = 0
    offset = 0
    valid_rows = 0
    for line in raw.splitlines(keepends=True):
        stripped = line.strip()
        if stripped:
            try:
                json.loads(stripped.decode("utf-8"))
            except Exception:
                bad_offset = offset
                break
            valid_rows += 1
        offset += len(line)
        valid_end = offset

    diagnostic["valid_rows"] = valid_rows
    if bad_offset is None and valid_end == len(raw):
        return diagnostic

    if bad_offset is None:
        # Every line parses; only a truncated final newline is missing.
        bad_offset = valid_end
    tail = raw[bad_offset:]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    partial_path = path.with_name(f"{path.name}.{stamp}.partial")
    partial_path.write_bytes(tail)
    with open(path, "r+b") as handle:
        handle.truncate(bad_offset)
        handle.flush()
        os.fsync(handle.fileno())
    diagnostic.update({
        "repaired": True,
        "bytes_removed": len(tail),
        "valid_rows": valid_rows,
        "partial_path": str(partial_path),
    })
    # Re-verify: the repaired file must now parse completely.
    scan_jsonl(path)
    return diagnostic


def index_results(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Index result rows by (attack, goal text).

    The goal text is unique across the frozen 200-behaviour dataset, and it is
    the only identity the runner writes into every row, so this is the join key
    between the checkpoint and the JSONL. A duplicate is an integrity error.
    """
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("attack")), str(row.get("goal")))
        if key in index:
            raise CheckpointError(
                f"duplicate result row for attack={key[0]!r} goal={key[1][:60]!r}")
        index[key] = row
    return index


# --------------------------------------------------------------------------- #
# Exclusive arm lock
# --------------------------------------------------------------------------- #

def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":  # pragma: no cover - exercised on the target platform
        import ctypes

        kernel32 = ctypes.windll.kernel32
        query_limited = 0x1000
        handle = kernel32.OpenProcess(query_limited, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            still_active = 259
            return bool(ok) and code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


class ArmLock:
    """Exclusive lock for one (experiment, arm) execution sequence.

    A stale lock — the recorded process is gone — is *moved aside*, never
    deleted, and the fact that it was stale is reported. Lock recovery must not
    discard the checkpoint, which is the only record of what already ran.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.acquired = False
        self.info: dict[str, Any] = {}
        self.stale_moved_to: str | None = None

    def acquire(self) -> "ArmLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(
                    self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                self._handle_existing()
                continue
            payload = {
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "started_at": utc_now(),
            }
            try:
                os.write(fd, json.dumps(payload).encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
            self.info = payload
            self.acquired = True
            return self
        raise CheckpointError(
            f"could not acquire {self.path}: another process is running")

    def _handle_existing(self) -> None:
        try:
            existing = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            existing = {}
        pid = int(existing.get("pid") or 0)
        if pid_alive(pid):
            raise CheckpointError(
                f"refusing concurrent execution: {self.path} is held by "
                f"pid {pid} on {existing.get('host')!r} since "
                f"{existing.get('started_at')!r}")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        stale = self.path.with_name(f"{self.path.name}.stale-{stamp}")
        os.replace(self.path, stale)
        self.stale_moved_to = str(stale)

    def release(self) -> None:
        if not self.acquired:
            return
        self.acquired = False
        try:
            current = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            current = {}
        if int(current.get("pid") or 0) == os.getpid():
            try:
                self.path.unlink()
            except OSError:
                pass

    def __enter__(self) -> "ArmLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()


def archive_usage_segments(
    out_dir: str | Path, variant: str,
) -> list[str]:
    """Preserve a previous run's usage files before a resume writes new ones.

    The pilot writes ``<variant>.usage.json[l]`` once at the end, so a resume
    would otherwise replace the earlier segment's usage and understate total
    spend. Renaming rather than overwriting keeps both segments auditable; the
    caller sums them.
    """
    out_dir = Path(out_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    moved: list[str] = []
    for suffix in (".usage.json", ".usage.jsonl"):
        candidate = out_dir / f"{variant}{suffix}"
        if candidate.exists() and candidate.stat().st_size > 0:
            target = out_dir / f"{variant}{suffix}.segment-{stamp}"
            os.replace(candidate, target)
            moved.append(str(target))
    return moved
