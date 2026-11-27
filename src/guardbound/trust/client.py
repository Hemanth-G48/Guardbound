"""Client for the trusted service.

The application sends authenticated requests and receives sanitized results. It
never receives a capability, an authorization signature, a provider client, or a
credential. There is no code path in this module that can construct a provider
client.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from guardbound.trust import ipc  # noqa: E402


class ServiceError(RuntimeError):
    pass


def _send(operation: str, **fields: Any) -> dict[str, Any]:
    request = {
        "operation": operation,
        "correlation_id": secrets.token_hex(16),
        **fields,
    }
    try:
        reply = ipc.call(request)
    except ipc.IpcError as exc:
        raise ServiceError(str(exc)) from exc
    return reply["result"]


def check_r1_readiness(
    *, model: str, role: str, cfg: dict[str, Any],
    report_path: str, review_path: str | None,
) -> dict[str, Any]:
    return _send(
        "check_r1_readiness", model=model, role=role, cfg=cfg,
        report_path=report_path, review_path=review_path)


def execute_r1(
    *, model: str, role: str, cfg: dict[str, Any],
    report_path: str, review_path: str | None,
) -> dict[str, Any]:
    return _send(
        "execute_r1", model=model, role=role, cfg=cfg,
        report_path=report_path, review_path=review_path)


def run_offline_qualification() -> dict[str, Any]:
    return _send("run_offline_qualification", mode="offline")


def get_execution_status() -> dict[str, Any]:
    return _send("get_execution_status")
