"""Phase 115 — process-isolated authorization architecture tests."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
import guardbound.llm.paid_authorization as paid  # noqa: E402
from guardbound.llm import worker_client  # noqa: E402
from guardbound.llm.openai_client import OpenAIChatLLM  # noqa: E402
from tests.phase109_support import (  # noqa: E402
    gate_authorization,
    identity_for,
    qualification_capability,
)


class Fake:
    def __init__(self):
        from types import SimpleNamespace
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        raise AssertionError("transport must not execute")


def test_application_has_no_signing_material_or_session():
    assert not hasattr(paid, "_GATE_SIGNING_KEY")
    assert not hasattr(paid, "_CAPABILITY_SIGNING_KEY")
    assert not hasattr(common, "_QUALIFICATION_HARNESS_SESSION")
    assert not hasattr(common, "_qualification_capability")
    assert not hasattr(worker_client, "qualification_probe_capability")


def test_worker_is_a_separate_process_with_public_only_output():
    assert worker_client._WORKER.is_file()
    # Phase 120: the legacy capability operation is rejected by the worker.
    response = subprocess.run(
        [sys.executable, str(worker_client._WORKER)],
        input=json.dumps({
            "operation": "qualification_probe_capability",
            "nonce": "n",
            "offline_mock": True,
            "confirmed": False,
        }),
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    payload = json.loads(response.stdout)
    assert payload["ok"] is False
    assert "error" in payload
    assert "signature" not in payload
    assert "public_key" not in payload
    assert "private" not in json.dumps(payload).lower()

    # A fixed operation still runs in its own process and returns public-only
    # output: no signing material crosses back to the application.
    fixed = subprocess.run(
        [sys.executable, str(worker_client._WORKER)],
        input=json.dumps({
            "operation": "get_execution_status",
            "nonce": "n",
        }),
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    fixed_payload = json.loads(fixed.stdout)
    assert fixed_payload["ok"] is True
    assert "signature" not in fixed_payload
    assert "public_key" not in fixed_payload
    assert "private" not in json.dumps(fixed_payload).lower()


def test_worker_rejects_unknown_operation():
    with pytest.raises(worker_client.WorkerError):
        worker_client._request({"operation": "arbitrary_code"})


def test_unsigned_identity_grants_no_execution():
    auth = gate_authorization()
    # Phase 120: an unsigned identity is ordinary metadata. It binds, but it
    # never authorizes execution.
    unsigned = paid.R1ExecutionIdentity(
        model=auth.model, role=auth.role,
        config_sha256=auth.config_sha256,
        role_config_sha256=auth.role_config_sha256,
        qualification_report_sha256=auth.qualification_report_sha256,
        review_decision_sha256=auth.review_decision_sha256,
        run_id=auth.run_id, report_path=auth.report_path,
        review_path=auth.review_path, cfg_snapshot=auth.cfg_snapshot,
    )
    assert not hasattr(unsigned, "signature")
    with pytest.raises(paid.PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(
            "gpt-4o-2024-08-06",
            **identity_for(unsigned, include_role=True))._get_client()


def test_offline_probe_needs_no_capability():
    """Phase 120: no capability is issued; the offline probe needs none."""
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    llm = common._build_qualification_role_llm(
        "target",
        {"provider": "openai", "model": "gpt-4o-2024-08-06",
         "client": common.OfflineMockClient()},
        object())
    assert llm is not None


def test_worker_client_has_no_qualification_issuer():
    assert not hasattr(worker_client, "qualification_probe_capability")


def test_fixed_worker_operations_return_results_not_authorization(tmp_path):
    from tests.test_phase45_authorization import _cfg, _report_payload, _write

    report = _write(tmp_path, _report_payload())
    cfg = _cfg()
    ready = worker_client.check_r1_readiness(
        model="gpt-4o-2024-08-06", role="target", cfg=cfg,
        report_path=str(report), review_path=None)
    assert ready["status"] == "READY"
    assert "signature" not in ready
    assert "public_key" not in ready
    executed = worker_client.execute_r1(
        model="gpt-4o-2024-08-06", role="target", cfg=cfg,
        report_path=str(report), review_path=None)
    assert executed["status"] == "EXECUTED_OFFLINE"
    assert "signature" not in executed
    qualified = worker_client.run_offline_qualification()
    assert qualified["status"] == "COMPLETED"
    assert qualified["transport"] == "OfflineMockClient"
    assert "signature" not in qualified
    assert worker_client.get_execution_status()["status"] == "AVAILABLE"
