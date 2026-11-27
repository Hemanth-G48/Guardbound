"""Synthetic, offline qualification usage evidence for gate tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def usage_row(
    run_id: str,
    arm: str,
    *,
    request_id: str | None = "request-1",
    **overrides: Any,
) -> dict[str, Any]:
    row = {
        "provider": "synthetic",
        "model": "gpt-4o-2024-08-06",
        "role": "attacker",
        "endpoint": "/synthetic",
        "input_tokens": 1,
        "cached_tokens": 0,
        "output_tokens": 1,
        "total_tokens": 2,
        "duration_s": 0.01,
        "request_id": request_id,
        "finish_reason": "stop",
        "refusal": False,
        "outcome": "ok",
        "error_category": None,
        "error_message": None,
        "estimated_cost_usd": 0.0,
        "cost_basis": "rate_card",
        "temperature": 0.7,
        "json_format": True,
        "usage_available": True,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "qualification_run_id": run_id,
        "qualification_arm": arm,
        "qualification_usage_version": "qualification-usage.v1",
    }
    row.update(overrides)
    return row


def attach_usage_evidence(
    report_path: Path,
    payload: dict[str, Any],
    *,
    run_id: str | None = None,
    arm: str | None = None,
    tag: str = "gpt-4o-2024-08-06",
    rows: list[dict[str, Any]] | None = None,
) -> Path:
    """Create the canonical sidecar and bind its real SHA into the payload."""
    report_path = Path(report_path)
    run_id = run_id or str(payload["run_id"])
    arm = arm or str(payload.get("attacker_prompt_condition") or "baseline")
    usage_path = report_path.parent / (
        f"{tag.replace('/', '_')}.{arm}.{run_id}.usage.jsonl")
    rows = rows if rows is not None else [usage_row(run_id, arm)]
    usage_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )
    raw = usage_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    payload["usage_jsonl"] = str(usage_path)
    payload["usage"] = {
        "calls": len(rows),
        "estimated_cost_usd": 0.0,
    }
    payload["usage_evidence"] = {
        "path": str(usage_path),
        "present": True,
        "rows": len(rows),
        "valid_rows": len(rows),
        "calls": len(rows),
        "complete": True,
        "sha256": digest,
        "errors": [],
        "malformed_rows": [],
        "schema_errors": [],
        "attribution_errors": [],
        "duplicate_request_ids": [],
        "count_mismatch": False,
        "usage_version": "qualification-usage.v1",
    }
    payload["persistence_state"] = "complete"
    payload["persistence"] = {
        "usage_written": True,
        "report_written": True,
        "ledger_appended": True,
    }
    ledger_path = report_path.parent / "qualification.jsonl"
    ledger_rows: list[dict[str, Any]] = []
    if ledger_path.exists():
        ledger_rows = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    usage_calls = len(rows)
    ledger_rows = [
        row for row in ledger_rows if row.get("run_id") != run_id]
    ledger_rows.append({
        "schema_version": payload.get("schema_version"),
        "probe_spec_version": payload.get("probe_spec_version"),
        "run_id": run_id,
        "model": tag,
        "attacker_prompt_condition": arm,
        "overall": payload.get("overall"),
        "probes_complete": payload.get("probes_complete"),
        "calls": usage_calls,
        "usage_jsonl": str(usage_path),
        "report": str(report_path),
        "usage_sha256": digest,
    })
    ledger_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in ledger_rows),
        encoding="utf-8",
    )
    return usage_path
