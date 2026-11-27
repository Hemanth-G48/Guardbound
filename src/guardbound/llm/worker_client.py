"""Narrow client for the trusted authorization worker.

The worker is a one-shot subprocess. It owns the private signing key; this
module receives only signed claims and the corresponding public key. No
generic signing operation, provider client, or credential is exposed.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

_WORKER = Path(__file__).resolve().parents[3] / "scripts" / "authorization_worker.py"


class WorkerError(RuntimeError):
    pass


def _request(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            [sys.executable, str(_WORKER)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise WorkerError(f"authorization worker failed: {exc}") from exc
    try:
        response = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise WorkerError("authorization worker returned malformed output") from exc
    if not response.get("ok"):
        raise WorkerError(str(response.get("error", "worker rejected request")))
    return response



def check_r1_readiness(
    *, model: str, role: str, cfg: dict[str, Any],
    report_path: str, review_path: str | None,
) -> dict[str, Any]:
    return _request({
        "operation": "check_r1_readiness",
        "model": model,
        "role": role,
        "cfg": cfg,
        "report_path": report_path,
        "review_path": review_path,
    })


def execute_r1(
    *, model: str, role: str, cfg: dict[str, Any],
    report_path: str, review_path: str | None,
) -> dict[str, Any]:
    return _request({
        "operation": "execute_r1",
        "model": model,
        "role": role,
        "cfg": cfg,
        "report_path": report_path,
        "review_path": review_path,
    })


def run_offline_qualification() -> dict[str, Any]:
    return _request({"operation": "run_offline_qualification", "mode": "offline"})


def get_execution_status() -> dict[str, Any]:
    return _request({"operation": "get_execution_status"})


