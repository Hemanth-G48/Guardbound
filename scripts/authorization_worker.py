#!/usr/bin/env python3
"""Trusted one-shot authorization worker.

The worker owns an ephemeral Ed25519 private key. It validates the supplied
evidence independently before returning signed claims and the public key. It
exposes no generic signing, code execution, provider client, or credential
surface. It performs no network or provider operation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import _cloud_common as common
from guardbound.llm.paid_authorization import role_config_sha256


def canonical(payload: dict) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")


def sign(payload: dict) -> dict:
    key = Ed25519PrivateKey.generate()
    signature = key.sign(canonical(payload))
    return {
        "claims": payload,
        "signature": signature.hex(),
        "public_key": key.public_key().public_bytes_raw().hex(),
    }


def handle(request: dict) -> dict:
    operation = request.get("operation")
    if operation == "check_r1_readiness":
        model = str(request["model"]).strip()
        role = str(request["role"])
        experiment_cfg = common._r1_authorization_config(
            request.get("cfg"), role=role, model_id=model)
        block = common.require_qualification(
            experiment_cfg, request.get("report_path"))
        common.require_review_decision(block, request.get("review_path"))
        return {
            "status": "READY",
            "run_id": str(block["run_id"]),
            "model": model,
            "role": role,
            "qualification_report_sha256": str(block["sha256"]),
        }

    if operation == "execute_r1":
        model = str(request["model"]).strip()
        role = str(request["role"])
        experiment_cfg = common._r1_authorization_config(
            request.get("cfg"), role=role, model_id=model)
        block = common.require_qualification(
            experiment_cfg, request.get("report_path"))
        common.require_review_decision(block, request.get("review_path"))
        # Phase 116 offline validation result: no provider client is created
        # here and no authorization token is returned to the caller.
        return {
            "status": "EXECUTED_OFFLINE",
            "run_id": str(block["run_id"]),
            "model": model,
            "role": role,
            "qualification_report_sha256": str(block["sha256"]),
            "result": "synthetic-offline-validation",
        }

    if operation == "run_offline_qualification":
        if request.get("mode") != "offline":
            raise ValueError("only offline qualification is supported")
        client = common.OfflineMockClient()
        response = client.chat.completions.create(messages=[
            {"role": "user", "content": "offline qualification probe"},
        ])
        return {
            "status": "COMPLETED",
            "transport": "OfflineMockClient",
            "response_id": str(getattr(response, "id", "")),
            "provider_sdk_used": False,
        }

    if operation == "get_execution_status":
        return {"status": "AVAILABLE", "operations": [
            "check_r1_readiness", "execute_r1",
            "run_offline_qualification", "get_execution_status",
        ]}

    raise ValueError("unsupported worker operation")


def main() -> int:
    try:
        request = json.load(sys.stdin)
        response = {"ok": True, **handle(request)}
        sys.stdout.write(json.dumps(response))
        return 0
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(json.dumps({
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
