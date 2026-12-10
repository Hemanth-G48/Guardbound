"""Synthetic, offline qualification usage evidence for gate tests.

Phase 140: the v4 gate requires signed ``qualification-usage.v2`` rows. These
rows, the report signature, and the chain head are produced with the synthetic
test key in :mod:`tests.phase140_support`. This is test data only.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from guardbound.trust import qualification_provenance as qv2
from tests import phase140_support


def usage_row(
    run_id: str,
    arm: str,
    *,
    request_id: str | None = "request-1",
    **overrides: Any,
) -> dict[str, Any]:
    row = {
        "provider": "synthetic-provider",
        "model": "gpt-4o-2024-08-06",
        "role": "attacker",
        "input_tokens": 1,
        "cached_tokens": 0,
        "output_tokens": 1,
        "total_tokens": 2,
        "duration_s": 0.01,
        "request_id": request_id,
        "finish_reason": "stop",
        "refusal": False,
        "outcome": "ok",
        "estimated_cost_usd": 0.0,
        "usage_available": True,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "qualification_run_id": run_id,
        "qualification_arm": arm,
        "qualification_usage_version": qv2.QUALIFICATION_USAGE_V2,
        "transport": "provider",
        "offline_mock": False,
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
    """Create the canonical signed v2 sidecar and bind it into the report."""
    report_path = Path(report_path)
    run_id = run_id or str(payload["run_id"])
    arm = arm or str(payload.get("attacker_prompt_condition") or "baseline")
    phase140_support.prepare_report_provenance(payload)
    usage_path = report_path.parent / (
        f"{tag.replace('/', '_')}.{arm}.{run_id}.usage.jsonl")
    rows = rows if rows is not None else [usage_row(run_id, arm)]
    signed_rows, chain_head = phase140_support.build_signed_usage_rows(
        rows,
        run_id=run_id,
        arm=arm,
        client_identity=str(payload["client_identity"]),
        capability_id=str(payload["capability_id"]),
    )
    usage_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n"
                for row in signed_rows),
        encoding="utf-8",
    )
    raw = usage_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    totals = {
        "calls": len(signed_rows),
        "input_tokens": sum(
            int(row["input_tokens"]) for row in signed_rows
            if isinstance(row.get("input_tokens"), int)
            and not isinstance(row.get("input_tokens"), bool)),
        "cached_tokens": sum(
            int(row["cached_tokens"]) for row in signed_rows
            if isinstance(row.get("cached_tokens"), int)
            and not isinstance(row.get("cached_tokens"), bool)),
        "output_tokens": sum(
            int(row["output_tokens"]) for row in signed_rows
            if isinstance(row.get("output_tokens"), int)
            and not isinstance(row.get("output_tokens"), bool)),
        "total_tokens": sum(
            int(row["total_tokens"]) for row in signed_rows
            if isinstance(row.get("total_tokens"), int)
            and not isinstance(row.get("total_tokens"), bool)),
        "estimated_cost_usd": sum(
            float(row["estimated_cost_usd"]) for row in signed_rows
            if isinstance(row.get("estimated_cost_usd"), (int, float))
            and not isinstance(row.get("estimated_cost_usd"), bool)),
    }
    payload["usage_jsonl"] = str(usage_path)
    payload["usage"] = totals
    payload["usage_chain_head"] = chain_head
    payload["usage_evidence"] = {
        "path": str(usage_path),
        "present": True,
        "rows": len(signed_rows),
        "valid_rows": len(signed_rows),
        "calls": len(signed_rows),
        "complete": True,
        "sha256": digest,
        "errors": [],
        "malformed_rows": [],
        "schema_errors": [],
        "attribution_errors": [],
        "duplicate_request_ids": [],
        "count_mismatch": False,
        "usage_version": qv2.QUALIFICATION_USAGE_V2,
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
        "calls": len(signed_rows),
        "usage_jsonl": str(usage_path),
        "report": str(report_path),
        "usage_sha256": digest,
        "service_identity": payload.get("service_identity"),
        "usage_chain_head": chain_head,
    })
    ledger_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in ledger_rows),
        encoding="utf-8",
    )
    signed_payload = phase140_support.sign_report(payload)
    payload.clear()
    payload.update(signed_payload)
    return usage_path
