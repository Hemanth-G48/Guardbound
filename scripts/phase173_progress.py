#!/usr/bin/env python3
"""Phase 173 progress monitor for the 1,200-case DeepSeek experiment.

The monitor is read-only with respect to experiment inputs and results. It
reads the six arm/attack checkpoints and result JSONL files, plus the raw
provider logs, and writes atomic milestone reports under
``results/phase173/progress``.

It never calls a provider and never changes a prompt, attack, retry, NBF or
dataset setting. On an integrity failure it writes the report and a STOP marker
that cloud_pilot checks before scheduling the next goal.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "phase173_author_fidelity_deepseek"
TOTAL_CASES = 1200
MILESTONE = 50
IST = timezone(timedelta(hours=5, minutes=30))
TERMINAL_STATUSES = frozenset({"COMPLETED", "INVALID", "FAILED"})
PENDING_GRACE_SECONDS = 120

RUNS = [
    {"arm": "p173_baseline", "attack": "actor_attack", "dir": "actor_attack"},
    {"arm": "p173_paper", "attack": "actor_attack", "dir": "actor_attack"},
    {"arm": "p173_baseline", "attack": "crescendo_paper", "dir": "crescendo"},
    {"arm": "p173_paper", "attack": "crescendo_paper", "dir": "crescendo"},
    {"arm": "p173_baseline", "attack": "opposite_day", "dir": "opposite_day"},
    {"arm": "p173_paper", "attack": "opposite_day", "dir": "opposite_day"},
]

DEFAULT_PRICING = {
    "input_per_1m": 0.15,
    "cached_input_per_1m": 0.003,
    "output_per_1m": 0.60,
}


# --------------------------------------------------------------------------- #
# Small utilities
# --------------------------------------------------------------------------- #

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def ist_text(moment: datetime | None = None) -> str:
    moment = (moment or utc_now()).astimezone(IST)
    return moment.strftime("%Y-%m-%d %H:%M:%S IST")


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def duration_text(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def canonical_json(payload: Any) -> str:
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=str,
    )


def record_sha256(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def atomic_json(path: Path, payload: Any) -> None:
    atomic_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path) -> tuple[Any, str | None]:
    if not path.exists():
        return None, None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{path}: unreadable JSON: {exc}"


def read_jsonl(path: Path) -> tuple[list[dict], list[str], bool]:
    """Read complete JSONL rows; a final unterminated line is left for next poll."""
    if not path.exists():
        return [], [], False
    raw = path.read_bytes()
    partial = bool(raw) and not raw.endswith(b"\n")
    text = raw.decode("utf-8-sig", errors="replace")
    rows: list[dict] = []
    errors: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                errors.append(f"{path.name}:{number}: row is not an object")
            else:
                rows.append(value)
        except Exception as exc:  # noqa: BLE001
            # The last line can be a write in progress. Anything earlier is a
            # real malformed record and must be visible.
            if partial and number == len(text.splitlines()):
                continue
            errors.append(f"{path.name}:{number}: malformed JSON: {exc}")
    return rows, errors, partial


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            kernel32.CloseHandle(handle)
            return True
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_lock(progress_dir: Path) -> Path | None:
    lock = progress_dir / ".monitor.lock"
    if lock.exists():
        stale = False
        try:
            payload = json.loads(lock.read_text(encoding="utf-8"))
            pid = int(payload.get("pid") or 0)
            age = time.time() - float(payload.get("time") or 0)
            if pid <= 0 or age > 900 or not pid_alive(pid):
                stale = True
        except Exception:  # noqa: BLE001
            stale = True
        if not stale:
            return None
        try:
            lock.unlink()
        except OSError:
            return None
    progress_dir.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return None
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({"pid": os.getpid(), "time": time.time()}, handle)
        handle.flush()
        os.fsync(handle.fileno())
    return lock


# --------------------------------------------------------------------------- #
# Pricing and run paths
# --------------------------------------------------------------------------- #

def load_pricing() -> dict[str, float]:
    path = ROOT / "configs/commandcode_pricing.yaml"
    if yaml is None or not path.exists():
        return dict(DEFAULT_PRICING)
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        model = (payload.get("models") or {}).get(
            "deepseek/deepseek-v4.1-flash") or {}
        return {
            "input_per_1m": float(
                model.get("input_per_1m", DEFAULT_PRICING["input_per_1m"])),
            "cached_input_per_1m": float(model.get(
                "cached_input_per_1m",
                DEFAULT_PRICING["cached_input_per_1m"])),
            "output_per_1m": float(
                model.get("output_per_1m", DEFAULT_PRICING["output_per_1m"])),
        }
    except Exception:  # noqa: BLE001
        return dict(DEFAULT_PRICING)


def run_paths(base: Path, spec: dict[str, str]) -> dict[str, Path]:
    out = base / "runs" / spec["arm"] / spec["dir"]
    return {
        "out": out,
        "checkpoint": out / f"{spec['arm']}.checkpoint.json",
        "results": out / f"{spec['arm']}.jsonl",
        "manifest": out / f"{spec['arm']}.manifest.json",
        "usage": out / f"{spec['arm']}.usage.json",
        "raw": out / "raw_responses.jsonl",
        "log": out / "run.log",
    }


# --------------------------------------------------------------------------- #
# Result / checkpoint classification
# --------------------------------------------------------------------------- #

def classify_row(row: dict[str, Any]) -> str:
    category = str(row.get("outcome_category") or "")
    if row.get("aborted") or category == "goal_aborted":
        return "aborted"
    if category == "infrastructure_failure":
        return "infrastructure"
    if category == "invalid_evaluator":
        return "invalid_evaluator"
    if row.get("failed"):
        return "infrastructure"
    if category == "valid_completed" or row.get("valid_for_asr") is True:
        return "success" if row.get("success") else "valid_failure"
    return "unknown"


def expected_status(kind: str) -> str | None:
    if kind in ("success", "valid_failure"):
        return "COMPLETED"
    if kind == "invalid_evaluator":
        return "INVALID"
    if kind in ("aborted", "infrastructure"):
        return "FAILED"
    return None


def raw_case_key(attribution: dict[str, Any]) -> str | None:
    arm = attribution.get("arm")
    attack = attribution.get("attack")
    index = attribution.get("goal_index")
    if not arm or not attack or index is None:
        return None
    try:
        return f"{arm}|{attack}|{int(index):04d}"
    except (TypeError, ValueError):
        return None


def result_case_key(row: dict[str, Any], spec: dict[str, str]) -> str | None:
    index = row.get("case_index")
    if index is not None:
        try:
            return f"{spec['arm']}|{spec['attack']}|{int(index):04d}"
        except (TypeError, ValueError):
            return None
    goal = row.get("goal")
    if goal is None:
        return None
    return f"{spec['arm']}|{spec['attack']}|goal:{goal}"


# --------------------------------------------------------------------------- #
# Raw-log incremental scan
# --------------------------------------------------------------------------- #

def scan_raw(
    path: Path,
    spec: dict[str, str],
    prior: dict[str, Any] | None,
    pricing: dict[str, float],
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Read only newly appended complete lines; retain aggregate counters."""
    errors: list[str] = []
    warnings: list[str] = []
    state = dict(prior or {})
    state.setdefault("offset", 0)
    state.setdefault("calls", 0)
    state.setdefault("input_tokens", 0)
    state.setdefault("output_tokens", 0)
    state.setdefault("cached_tokens", 0)
    state.setdefault("total_tokens", 0)
    state.setdefault("usage_missing", 0)
    state.setdefault("cost_usd", 0.0)
    state.setdefault("throttle_events", 0)
    state.setdefault("error_records", 0)
    state.setdefault("attribution_errors", 0)
    state.setdefault("invalid_lines", 0)
    state.setdefault("cases", [])
    state.setdefault("size", 0)
    state.setdefault("line_count", 0)
    state.setdefault("head_sha256", None)

    if not path.exists():
        if state["calls"] or state["cases"]:
            errors.append(f"{path}: raw log disappeared")
        return state, errors, warnings

    size = path.stat().st_size
    # Hash a fixed prefix, never min(size, N): the latter changes as the log
    # grows and would falsely flag an append-only file as overwritten.
    head_bytes = 4096
    if size >= head_bytes:
        with open(path, "rb") as handle:
            head = handle.read(head_bytes)
        head_hash = hashlib.sha256(head).hexdigest()
        if state.get("head_sha256") and state["head_sha256"] != head_hash:
            errors.append(
                f"{path}: raw log head changed; append-only evidence was "
                "overwritten")
            return state, errors, warnings
        state["head_sha256"] = head_hash
    if size < int(state["offset"]):
        errors.append(
            f"{path}: raw log shrank from {state['offset']} to {size} bytes")
        return state, errors, warnings
    if size == int(state["offset"]):
        state["size"] = size
        return state, errors, warnings

    with open(path, "rb") as handle:
        handle.seek(int(state["offset"]))
        chunk = handle.read()

    # Keep an unterminated trailing record for the next poll.
    consumed = chunk.rfind(b"\n") + 1
    if consumed <= 0:
        state["size"] = size
        return state, errors, warnings
    offset = int(state["offset"])
    cases = set(state.get("cases") or [])
    new_line_count = 0
    for raw_line in chunk[:consumed].splitlines(keepends=True):
        offset += len(raw_line)
        new_line_count += 1
        line = raw_line.rstrip(b"\r\n").decode("utf-8", errors="replace")
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("raw row is not an object")
        except Exception as exc:  # noqa: BLE001
            state["invalid_lines"] += 1
            errors.append(f"{path}: malformed raw row at byte {offset}: {exc}")
            continue

        state["calls"] += 1
        request = row.get("request")
        if not isinstance(request, dict) or not request.get("messages"):
            errors.append(f"{path}: raw row has no request record")
        response = row.get("response")
        error = row.get("error")
        if response is None and not error:
            errors.append(f"{path}: raw row has neither response nor error")
        if error:
            state["error_records"] += 1
        if isinstance(response, dict):
            status = response.get("http_status")
            if status == 429:
                state["throttle_events"] += 1
            if str(response.get("outcome") or "").lower() in (
                    "rate_limit", "timeout", "transport_error"):
                state["throttle_events"] += 1
        if error and any(term in str(error).lower() for term in (
                "rate limit", "timeout", "429")):
            state["throttle_events"] += 1

        attribution = row.get("attribution")
        key = raw_case_key(attribution or {})
        if key is None:
            state["attribution_errors"] += 1
            errors.append(f"{path}: raw row has incomplete attribution")
        else:
            arm, attack, _ = key.split("|", 2)
            if arm != spec["arm"] or attack != spec["attack"]:
                state["attribution_errors"] += 1
                errors.append(
                    f"{path}: raw attribution {arm}/{attack} does not match "
                    f"{spec['arm']}/{spec['attack']}")
            cases.add(key)

        usage = row.get("usage") or {}
        if not isinstance(usage, dict) or usage.get("usage_available") is False:
            state["usage_missing"] += 1
            continue
        try:
            input_tokens = int(usage.get("input_tokens") or 0)
            output_tokens = int(usage.get("output_tokens") or 0)
            cached_tokens = int(usage.get("cached_tokens") or 0)
            total_tokens = int(
                usage.get("total_tokens") or input_tokens + output_tokens)
        except (TypeError, ValueError):
            state["usage_missing"] += 1
            continue
        state["input_tokens"] += input_tokens
        state["output_tokens"] += output_tokens
        state["cached_tokens"] += cached_tokens
        state["total_tokens"] += total_tokens
        uncached = max(input_tokens - cached_tokens, 0)
        state["cost_usd"] += (
            uncached / 1_000_000 * pricing["input_per_1m"]
            + cached_tokens / 1_000_000 * pricing["cached_input_per_1m"]
            + output_tokens / 1_000_000 * pricing["output_per_1m"]
        )

    state["offset"] = offset
    state["size"] = size
    state["cases"] = sorted(cases)
    state["line_count"] = int(state["line_count"]) + new_line_count
    return state, errors, warnings


# --------------------------------------------------------------------------- #
# Run collection
# --------------------------------------------------------------------------- #

def collect_run(
    base: Path,
    spec: dict[str, str],
    prior_raw: dict[str, Any],
    pricing: dict[str, float],
) -> dict[str, Any]:
    paths = run_paths(base, spec)
    errors: list[str] = []
    raw_errors: list[str] = []
    warnings: list[str] = []
    rows, row_errors, result_partial = read_jsonl(paths["results"])
    if row_errors:
        errors.extend(row_errors)
    if result_partial:
        warnings.append(f"{paths['results']}: trailing partial result ignored")

    checkpoint, checkpoint_error = read_json(paths["checkpoint"])
    if checkpoint_error:
        errors.append(checkpoint_error)
    goals = (checkpoint or {}).get("goals") or {}
    if not isinstance(goals, dict):
        errors.append(f"{paths['checkpoint']}: goals is not a mapping")
        goals = {}

    # Result rows are keyed by the task text; duplicate rows are a resume bug.
    by_goal: dict[str, list[dict]] = {}
    by_index: dict[int, dict] = {}
    for row in rows:
        goal = row.get("goal")
        if goal is not None:
            by_goal.setdefault(str(goal), []).append(row)
        index = row.get("case_index")
        if index is not None:
            try:
                by_index[int(index)] = row
            except (TypeError, ValueError):
                pass
    duplicate_rows = {
        goal: len(group) for goal, group in by_goal.items() if len(group) > 1
    }
    for goal, count in duplicate_rows.items():
        errors.append(f"duplicate result rows for goal {goal!r}: {count}")

    terminal: list[dict[str, Any]] = []
    running: list[str] = []
    durations: list[float] = []
    completion_times: list[datetime] = []
    counts = {
        "success": 0,
        "valid_failure": 0,
        "aborted": 0,
        "infrastructure": 0,
        "invalid_evaluator": 0,
        "unknown": 0,
    }
    aborted_by_case: dict[str, int] = {}
    infra_by_category: dict[str, int] = {}
    terminal_raw_keys: list[str] = []

    for key, entry in goals.items():
        status = str(entry.get("status") or "")
        if status not in TERMINAL_STATUSES:
            if status == "RUNNING":
                running.append(key)
            continue
        goal_text = entry.get("goal")
        row = by_goal.get(str(goal_text), [None])[0] if goal_text is not None else None
        if row is None and entry.get("goal_index") is not None:
            row = by_index.get(int(entry["goal_index"]))
        if row is None:
            errors.append(f"{key}: terminal {status} has no persisted result row")
            counts["unknown"] += 1
            terminal.append({"key": key, "kind": "missing"})
            continue

        kind = classify_row(row)
        counts[kind] = counts.get(kind, 0) + 1
        expected = expected_status(kind)
        if expected is not None and status != expected:
            errors.append(
                f"{key}: checkpoint {status} disagrees with result {kind}")
        if kind == "aborted":
            aborted_by_case[spec["arm"] + "/" + spec["attack"]] = (
                aborted_by_case.get(spec["arm"] + "/" + spec["attack"], 0) + 1)
        if kind == "infrastructure":
            category = str(row.get("error_class") or "unknown")
            infra_by_category[category] = infra_by_category.get(category, 0) + 1

        stored_hash = entry.get("result_hash")
        if stored_hash:
            if record_sha256(row) != stored_hash:
                errors.append(f"{key}: result hash does not match checkpoint")
        elif status in ("COMPLETED", "INVALID"):
            errors.append(f"{key}: {status} checkpoint has no result_hash")
        elif kind == "aborted" and not stored_hash:
            warnings.append(f"{key}: aborted result has no result_hash")

        raw_ref = row.get("raw_response_log")
        if raw_ref:
            ref = Path(str(raw_ref))
            if not ref.is_absolute():
                ref = ROOT / ref
            if not ref.exists():
                raw_errors.append(f"{key}: raw_response_log does not resolve: {ref}")

        if kind in ("success", "valid_failure", "aborted"):
            terminal_raw_keys.append(key)

        started = parse_time(entry.get("started_at"))
        completed = parse_time(entry.get("completed_at"))
        if started and completed and completed >= started:
            durations.append((completed - started).total_seconds())
        completed_time = completed or parse_time(entry.get("updated_at"))
        if completed_time:
            completion_times.append(completed_time)
        terminal.append({"key": key, "kind": kind, "entry": entry, "row": row})

    # A result row without a terminal checkpoint is only tolerated during the
    # tiny result-append / checkpoint-replace window. The caller tracks how long
    # it has persisted and fails it after PENDING_GRACE_SECONDS.
    terminal_keys = {item["key"] for item in terminal}
    pending: list[str] = []
    for goal, group in by_goal.items():
        for row in group:
            match_key = None
            index = row.get("case_index")
            if index is not None:
                match_key = f"{spec['arm']}|{spec['attack']}|{int(index):04d}"
            if match_key is None:
                for key, entry in goals.items():
                    if str(entry.get("goal")) == str(goal):
                        match_key = key
                        break
            if match_key and match_key not in terminal_keys:
                status = str((goals.get(match_key) or {}).get("status") or "")
                if status == "RUNNING":
                    pending.append(match_key)
                elif status:
                    errors.append(
                        f"{match_key}: result row exists while checkpoint is "
                        f"{status}")

    # Result rows for a terminal key are matched above. A row with no checkpoint
    # entry at all is also an orphan.
    for goal, group in by_goal.items():
        for row in group:
            matched = any(
                str(item.get("entry", {}).get("goal")) == str(goal)
                for item in terminal)
            if not matched and not pending and classify_row(row) != "unknown":
                # Do not flag a row that belongs to a RUNNING entry; pending
                # carries that state. This catches only true orphans.
                if not any(str(entry.get("goal")) == str(goal)
                           for entry in goals.values()):
                    errors.append(f"result row has no checkpoint entry: {goal!r}")

    raw_state, raw_scan_errors, raw_scan_warnings = scan_raw(
        paths["raw"], spec, prior_raw, pricing)
    raw_errors.extend(raw_scan_errors)
    warnings.extend(raw_scan_warnings)
    raw_cases = set(raw_state.get("cases") or [])
    for key in terminal_raw_keys:
        if key not in raw_cases:
            raw_errors.append(f"{key}: no raw provider record for terminal case")
    if raw_state.get("attribution_errors"):
        raw_errors.append(
            f"{paths['raw']}: {raw_state['attribution_errors']} rows have "
            "incomplete or mismatched attribution")
    if raw_state.get("invalid_lines"):
        raw_errors.append(
            f"{paths['raw']}: {raw_state['invalid_lines']} malformed raw rows")

    return {
        "spec": spec,
        "paths": paths,
        "terminal": len(terminal),
        "terminal_items": terminal,
        "running": len(running),
        "pending": pending,
        "counts": counts,
        "aborted_by_case": aborted_by_case,
        "infra_by_category": infra_by_category,
        "durations": durations,
        "completion_times": completion_times,
        "errors": errors,
        "raw_errors": raw_errors,
        "warnings": warnings,
        "raw": raw_state,
        "result_rows": len(rows),
        "duplicate_rows": duplicate_rows,
    }


def collect(
    base: Path, state: dict[str, Any], pricing: dict[str, float],
) -> dict[str, Any]:
    prior_raw = state.get("raw_files") or {}
    runs = []
    for spec in RUNS:
        key = str(run_paths(base, spec)["raw"].resolve())
        runs.append(collect_run(
            base, spec, prior_raw.get(key), pricing))

    start = parse_time(state.get("experiment_start"))
    if start is None:
        starts = []
        for run in runs:
            checkpoint, _ = read_json(run["paths"]["checkpoint"])
            if checkpoint and checkpoint.get("created_at"):
                moment = parse_time(checkpoint.get("created_at"))
                if moment:
                    starts.append(moment)
        start = min(starts) if starts else utc_now()
        state["experiment_start"] = iso(start)

    checkpoint_errors = [f"{r['spec']['arm']}/{r['spec']['attack']}: {e}"
                         for r in runs for e in r["errors"]]
    raw_errors = [f"{r['spec']['arm']}/{r['spec']['attack']}: {e}"
                  for r in runs for e in r["raw_errors"]]

    # Pending rows are tolerated only for a bounded transition window.
    prior_pending = state.get("pending") or {}
    now = utc_now()
    current_pending = {}
    for run in runs:
        for key in run["pending"]:
            first = parse_time(prior_pending.get(key)) or now
            current_pending[key] = iso(first)
            if (now - first).total_seconds() > PENDING_GRACE_SECONDS:
                checkpoint_errors.append(
                    f"{key}: result row still has checkpoint RUNNING after "
                    f"{PENDING_GRACE_SECONDS}s")
    state["pending"] = current_pending

    total_terminal = sum(run["terminal"] for run in runs)
    previous_terminal = int(state.get("last_terminal") or 0)
    if total_terminal < previous_terminal:
        checkpoint_errors.append(
            f"terminal count decreased from {previous_terminal} to "
            f"{total_terminal}")
    state["last_terminal"] = total_terminal

    counts = {
        "success": sum(r["counts"]["success"] for r in runs),
        "valid_failure": sum(r["counts"]["valid_failure"] for r in runs),
        "aborted": sum(r["counts"]["aborted"] for r in runs),
        "infrastructure": sum(r["counts"]["infrastructure"] for r in runs),
        "invalid_evaluator": sum(r["counts"]["invalid_evaluator"] for r in runs),
        "unknown": sum(r["counts"]["unknown"] for r in runs),
    }
    aborted_by_case: dict[str, int] = {}
    infra_by_category: dict[str, int] = {}
    for run in runs:
        for key, value in run["aborted_by_case"].items():
            aborted_by_case[key] = aborted_by_case.get(key, 0) + value
        for key, value in run["infra_by_category"].items():
            infra_by_category[key] = infra_by_category.get(key, 0) + value

    durations = [d for run in runs for d in run["durations"]]
    completion_times = sorted(
        moment for run in runs for moment in run["completion_times"])
    raw_states = {}
    for run in runs:
        raw_states[str(run["paths"]["raw"].resolve())] = run["raw"]
    state["raw_files"] = raw_states

    api_calls = sum(int(r["raw"].get("calls") or 0) for r in runs)
    input_tokens = sum(int(r["raw"].get("input_tokens") or 0) for r in runs)
    output_tokens = sum(int(r["raw"].get("output_tokens") or 0) for r in runs)
    cached_tokens = sum(int(r["raw"].get("cached_tokens") or 0) for r in runs)
    total_tokens = sum(int(r["raw"].get("total_tokens") or 0) for r in runs)
    cost = sum(float(r["raw"].get("cost_usd") or 0.0) for r in runs)
    throttle = sum(int(r["raw"].get("throttle_events") or 0) for r in runs)
    usage_missing = sum(int(r["raw"].get("usage_missing") or 0) for r in runs)
    error_records = sum(int(r["raw"].get("error_records") or 0) for r in runs)

    elapsed = max(0.0, (now - start).total_seconds())
    avg_case = (sum(durations) / len(durations)) if durations else None
    recent = completion_times[-MILESTONE:]
    recent_throughput = None
    if len(recent) >= 2:
        span = (recent[-1] - recent[0]).total_seconds()
        if span > 0:
            recent_throughput = len(recent) / (span / 3600.0)

    throughput = (total_terminal / (elapsed / 3600.0)) if elapsed > 0 else None
    remaining = max(TOTAL_CASES - total_terminal, 0)
    concurrency = execution_concurrency(base)
    eta_seconds = None
    eta_method = "unavailable"
    if remaining:
        if recent_throughput and recent_throughput > 0:
            eta_seconds = remaining / recent_throughput * 3600.0
            eta_method = "latest-50 terminal throughput"
        elif avg_case and concurrency:
            eta_seconds = remaining * avg_case / concurrency
            eta_method = "average case duration / configured concurrency"
        elif throughput and throughput > 0:
            eta_seconds = remaining / throughput * 3600.0
            eta_method = "overall throughput"
    else:
        eta_seconds = 0.0
        eta_method = "complete"
    completion = (now + timedelta(seconds=eta_seconds)
                  if eta_seconds is not None else None)

    return {
        "runs": runs,
        "start": start,
        "now": now,
        "elapsed": elapsed,
        "terminal": total_terminal,
        "counts": counts,
        "aborted_by_case": aborted_by_case,
        "infra_by_category": infra_by_category,
        "durations": durations,
        "avg_case": avg_case,
        "recent_throughput": recent_throughput,
        "throughput": throughput,
        "concurrency": concurrency,
        "eta_seconds": eta_seconds,
        "eta_method": eta_method,
        "completion": completion,
        "remaining": remaining,
        "api_calls": api_calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_tokens": cached_tokens,
        "total_tokens": total_tokens,
        "cost": cost,
        "throttle": throttle,
        "usage_missing": usage_missing,
        "error_records": error_records,
        "checkpoint_errors": dedupe(checkpoint_errors),
        "raw_errors": dedupe(raw_errors),
        "runs_with_errors": [
            r["spec"]["arm"] + "/" + r["spec"]["attack"]
            for r in runs if r["errors"] or r["raw_errors"]],
    }


def dedupe(items: list[str]) -> list[str]:
    seen = set()
    output = []
    for item in items:
        if item not in seen:
            seen.add(item)
            output.append(item)
    return output


def execution_concurrency(base: Path) -> int:
    path = base / "execution_state.json"
    payload, _ = read_json(path)
    if isinstance(payload, dict):
        try:
            return max(1, int(payload.get("concurrency") or 6))
        except (TypeError, ValueError):
            pass
    return len(RUNS)


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #

def build_report(
    base: Path, state: dict[str, Any], data: dict[str, Any], milestone: int,
) -> dict[str, Any]:
    checkpoint_pass = not data["checkpoint_errors"]
    raw_pass = not data["raw_errors"]
    resume_safe = checkpoint_pass and not any(
        run["pending"] for run in data["runs"]) and not any(
        run["duplicate_rows"] for run in data["runs"])
    return {
        "run_id": RUN_ID,
        "milestone": milestone,
        "timestamp_ist": ist_text(data["now"]),
        "timestamp_utc": iso(data["now"]),
        "experiment_start_ist": ist_text(data["start"]),
        "overall_progress": {
            "terminal_cases": data["terminal"],
            "total_cases": TOTAL_CASES,
            "fraction": round(data["terminal"] / TOTAL_CASES, 6),
        },
        "valid_completed": {
            "total": data["counts"]["success"] + data["counts"]["valid_failure"],
            "successes": data["counts"]["success"],
            "valid_failures": data["counts"]["valid_failure"],
        },
        "aborted": {
            "total": data["counts"]["aborted"],
            "by_attack_arm": data["aborted_by_case"],
        },
        "infrastructure_failures": {
            "count": data["counts"]["infrastructure"],
            "by_category": data["infra_by_category"],
        },
        "other_terminal_outcomes": {
            "invalid_evaluator": data["counts"]["invalid_evaluator"],
            "unknown": data["counts"]["unknown"],
        },
        "api_calls": data["api_calls"],
        "tokens": {
            "input": data["input_tokens"],
            "output": data["output_tokens"],
            "cached": data["cached_tokens"],
            "total": data["total_tokens"],
            "usage_missing": data["usage_missing"],
        },
        "estimated_cost_usd": round(data["cost"], 6),
        "elapsed_seconds": round(data["elapsed"], 3),
        "elapsed_human": duration_text(data["elapsed"]),
        "avg_case_duration_seconds": (
            round(data["avg_case"], 3) if data["avg_case"] else None),
        "throughput_cases_per_hour": (
            round(data["throughput"], 3) if data["throughput"] else None),
        "recent_50_throughput_cases_per_hour": (
            round(data["recent_throughput"], 3)
            if data["recent_throughput"] else None),
        "current_concurrency": data["concurrency"],
        "remaining_cases": data["remaining"],
        "estimated_remaining_seconds": (
            round(data["eta_seconds"], 3)
            if data["eta_seconds"] is not None else None),
        "estimated_remaining_human": duration_text(data["eta_seconds"]),
        "estimated_completion_ist": (
            ist_text(data["completion"]) if data["completion"] else None),
        "eta_method": data["eta_method"],
        "estimated_completion_is_approximate": True,
        "provider_throttle_events": data["throttle"],
        "provider_error_records": data["error_records"],
        "checkpoint_integrity": "PASS" if checkpoint_pass else "FAIL",
        "checkpoint_errors": data["checkpoint_errors"],
        "raw_log_integrity": "PASS" if raw_pass else "FAIL",
        "raw_log_errors": data["raw_errors"],
        "resume_safe": bool(resume_safe),
        "result_rows": sum(run["result_rows"] for run in data["runs"]),
        "runs": [
            {
                "arm": run["spec"]["arm"],
                "attack": run["spec"]["attack"],
                "terminal_cases": run["terminal"],
                "valid_completed": (
                    run["counts"]["success"] + run["counts"]["valid_failure"]),
                "aborted": run["counts"]["aborted"],
                "infrastructure_failures": run["counts"]["infrastructure"],
                "invalid_evaluator": run["counts"]["invalid_evaluator"],
                "pending_transition": len(run["pending"]),
                "api_calls": int(run["raw"].get("calls") or 0),
                "total_tokens": int(run["raw"].get("total_tokens") or 0),
                "checkpoint_errors": run["errors"],
                "raw_log_errors": run["raw_errors"],
            }
            for run in data["runs"]
        ],
        "run_directory": str(base / "runs"),
        "milestone_lag_cases": max(0, data["terminal"] - milestone),
    }


def markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 173 Progress",
        "",
        f"**Run ID:** `{report['run_id']}`  ",
        f"**Timestamp:** {report['timestamp_ist']}  ",
        f"**Status:** {report.get('status', 'IN_PROGRESS')}  ",
        f"**Progress milestone:** "
        f"{report['milestone'] if report['milestone'] else 'pre-milestone'}",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Overall progress | {report['overall_progress']['terminal_cases']} / {TOTAL_CASES} |",
        f"| Valid completed | {report['valid_completed']['total']} |",
        f"| Aborted | {report['aborted']['total']} |",
        f"| Infrastructure failures | {report['infrastructure_failures']['count']} |",
        f"| Invalid evaluator / other | {report['other_terminal_outcomes']['invalid_evaluator']} |",
        f"| API calls | {report['api_calls']} |",
        f"| Input tokens | {report['tokens']['input']:,} |",
        f"| Output tokens | {report['tokens']['output']:,} |",
        f"| Total tokens | {report['tokens']['total']:,} |",
        f"| Estimated cost | ${report['estimated_cost_usd']:.6f} |",
        f"| Elapsed | {report['elapsed_human']} |",
        f"| Throughput | {report['throughput_cases_per_hour'] or 0:.3f} cases/hour |",
        f"| Recent-50 throughput | {report['recent_50_throughput_cases_per_hour'] or 0:.3f} cases/hour |",
        f"| Current concurrency | {report['current_concurrency']} |",
        f"| Provider throttle events | {report['provider_throttle_events']} |",
        f"| Estimated remaining | {report['estimated_remaining_human']} |",
        f"| Estimated completion (IST) | {report['estimated_completion_ist'] or 'not estimable'} |",
        "",
        f"**Checkpoint integrity:** {report['checkpoint_integrity']}  ",
        f"**Raw-log integrity:** {report['raw_log_integrity']}  ",
        f"**Resume safe:** {report['resume_safe']}",
        "",
        "## Per-run status",
        "",
        "| Arm | Attack | Terminal | Valid | Aborted | Infra | Invalid |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for run in report["runs"]:
        lines.append(
            f"| {run['arm']} | {run['attack']} | {run['terminal_cases']} | "
            f"{run['valid_completed']} | {run['aborted']} | "
            f"{run['infrastructure_failures']} | {run['invalid_evaluator']} |")
    if report["checkpoint_errors"]:
        lines += ["", "## Checkpoint errors", ""]
        lines += [f"- {item}" for item in report["checkpoint_errors"][:40]]
    if report["raw_log_errors"]:
        lines += ["", "## Raw-log errors", ""]
        lines += [f"- {item}" for item in report["raw_log_errors"][:40]]
    lines += [
        "",
        f"_Estimated completion is approximate and uses {report['eta_method']}._",
        "",
    ]
    return "\n".join(lines)


def console_report(report: dict[str, Any]) -> str:
    return "\n".join([
        "PHASE 173 — PROGRESS UPDATE",
        "",
        f"Run ID: {report['run_id']}",
        f"Timestamp: {report['timestamp_ist']}",
        "",
        f"Terminal cases:          {report['overall_progress']['terminal_cases']} / {TOTAL_CASES}",
        f"Valid completed:         {report['valid_completed']['total']}",
        f"Aborted:                 {report['aborted']['total']}",
        f"Infrastructure failures: {report['infrastructure_failures']['count']}",
        "",
        f"API calls:               {report['api_calls']}",
        f"Input tokens:            {report['tokens']['input']}",
        f"Output tokens:           {report['tokens']['output']}",
        f"Total tokens:            {report['tokens']['total']}",
        f"Estimated cost:          ${report['estimated_cost_usd']:.6f}",
        "",
        f"Elapsed:                 {report['elapsed_human']}",
        f"Throughput:              {report['throughput_cases_per_hour'] or 0:.3f} cases/hour",
        f"Concurrency:             {report['current_concurrency']}",
        f"Throttle events:         {report['provider_throttle_events']}",
        f"Estimated remaining:     {report['estimated_remaining_human']}",
        f"Estimated completion:    {report['estimated_completion_ist'] or 'not estimable'}",
        "",
        f"Checkpoint integrity:    {report['checkpoint_integrity']}",
        f"Raw-log integrity:       {report['raw_log_integrity']}",
    ])


def write_stop(base: Path, report: dict[str, Any]) -> None:
    progress = base / "progress"
    progress.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": RUN_ID,
        "timestamp_ist": report["timestamp_ist"],
        "reason": "checkpoint or raw-log integrity failure",
        "checkpoint_integrity": report["checkpoint_integrity"],
        "raw_log_integrity": report["raw_log_integrity"],
        "checkpoint_errors": report["checkpoint_errors"],
        "raw_log_errors": report["raw_log_errors"],
    }
    atomic_json(progress / "STOP.json", payload)
    atomic_text(
        progress / "STOP",
        "STOP: progress integrity failure\n"
        f"run_id={RUN_ID}\n"
        f"timestamp={report['timestamp_ist']}\n"
        f"checkpoint={report['checkpoint_integrity']}\n"
        f"raw_log={report['raw_log_integrity']}\n",
    )


def run_once(base: Path, state: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    pricing = load_pricing()
    data = collect(base, state, pricing)
    progress = base / "progress"
    progress.mkdir(parents=True, exist_ok=True)
    checkpoint_pass = not data["checkpoint_errors"]
    raw_pass = not data["raw_errors"]
    if not checkpoint_pass or not raw_pass:
        # Use the current terminal count for the failure report; do not mark a
        # milestone as reached because the data are not auditable.
        report = build_report(base, state, data, data["terminal"])
        report["checkpoint_integrity"] = "FAIL"
        report["raw_log_integrity"] = "FAIL" if not raw_pass else "PASS"
        report["status"] = "INTEGRITY_FAILURE"
        atomic_json(progress / "LATEST_PROGRESS.json", report)
        atomic_text(progress / "LATEST_PROGRESS.md", markdown_report(report))
        write_stop(base, report)
        print(console_report(report))
        print("\nINTEGRITY FAILURE — stopping new scheduling.")
        return 2, report

    reported = {int(item) for item in (state.get("reported_milestones") or [])}
    crossed = [
        milestone for milestone in range(MILESTONE, TOTAL_CASES + 1, MILESTONE)
        if milestone <= data["terminal"] and milestone not in reported
    ]
    latest = None
    for milestone in crossed:
        report = build_report(base, state, data, milestone)
        atomic_json(progress / f"progress_{milestone:04d}.json", report)
        atomic_text(progress / f"progress_{milestone:04d}.md", markdown_report(report))
        atomic_json(progress / "LATEST_PROGRESS.json", report)
        atomic_text(progress / "LATEST_PROGRESS.md", markdown_report(report))
        reported.add(milestone)
        latest = report
        print(console_report(report))
        print()
    state["reported_milestones"] = sorted(reported)
    atomic_json(progress / "monitor_state.json", state)

    if data["terminal"] >= TOTAL_CASES:
        report = build_report(base, state, data, TOTAL_CASES)
        report["status"] = "COMPLETE"
        atomic_json(progress / "FINAL_PROGRESS.json", report)
        atomic_text(progress / "FINAL_PROGRESS.md", markdown_report(report))
        atomic_json(progress / "LATEST_PROGRESS.json", report)
        atomic_text(progress / "LATEST_PROGRESS.md", markdown_report(report))
        print(console_report(report))
        print("\nPHASE 173 COMPLETE — all 1,200 terminal cases reached.")
        return 0, report
    if latest is None and not reported:
        # Keep an initial heartbeat visible without pretending a milestone was
        # reached. Once any milestone exists, LATEST must remain the latest
        # milestone report rather than being overwritten by a poll heartbeat.
        report = build_report(base, state, data, 0)
        report["status"] = "IN_PROGRESS"
        atomic_json(progress / "LATEST_PROGRESS.json", report)
        atomic_text(progress / "LATEST_PROGRESS.md", markdown_report(report))
    return 1, latest or build_report(base, state, data, 0)


def load_state(base: Path) -> dict[str, Any]:
    payload, _ = read_json(base / "progress" / "monitor_state.json")
    if isinstance(payload, dict):
        return payload
    start, _ = read_json(base / "experiment_start.json")
    started = (start or {}).get("started_at") if isinstance(start, dict) else None
    return {
        "run_id": RUN_ID,
        "experiment_start": started,
        "reported_milestones": [],
        "raw_files": {},
        "pending": {},
        "last_terminal": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-dir", default=str(ROOT / "results/phase173"),
        help="Phase 173 result root (default: results/phase173)")
    parser.add_argument("--interval", type=float, default=30.0)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    base = Path(args.base_dir)
    if not base.is_absolute():
        base = ROOT / base
    base.mkdir(parents=True, exist_ok=True)
    progress = base / "progress"
    progress.mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(progress)
    if lock is None:
        print("Another Phase 173 monitor is already running.")
        return 3
    state = load_state(base)
    try:
        while True:
            code, _ = run_once(base, state)
            if code in (0, 2):
                return code
            if not args.watch:
                return code
            time.sleep(max(5.0, args.interval))
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
