"""Phase 97 — ledger serialization, recovery consistency, paid authorization."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.phase95_support import attach_usage_evidence
from tests.test_phase36_implementation import _pilot_cfg, _qualified_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT, PROJECT_ROOT / "src", PROJECT_ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    PaidAuthorizationRequired,
    _issue_non_r1_paid_capability,
    require_non_r1_paid_authorization,
)
from guardbound.evaluation.guards.openai_moderation import (  # noqa: E402
    OpenAIModerationGuard,
)
from guardbound.llm.anthropic_client import AnthropicChatLLM  # noqa: E402

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"
PERMISSION = "test unpaid synthetic"


class _Record:
    def __init__(self, index: int = 0):
        self.index = index

    def to_dict(self):
        return {
            "provider": "synthetic", "model": TAG, "role": "attacker",
            "endpoint": "/synthetic", "input_tokens": 1, "cached_tokens": 0,
            "output_tokens": 1, "total_tokens": 2, "duration_s": 0.01,
            "request_id": f"request-{self.index}", "finish_reason": "stop",
            "refusal": False, "outcome": "ok",
            "error_category": None, "error_message": None,
            "estimated_cost_usd": 0.0, "cost_basis": "rate_card",
            "temperature": 0.7, "json_format": True,
            "usage_available": True,
            "timestamp": "2026-01-01T00:00:00+00:00",
        }


class _Ledger:
    def __init__(self, calls: int = 1):
        self.calls = calls

    def records(self):
        return [_Record(i) for i in range(self.calls)]

    def summary(self):
        return {"calls": self.calls, "estimated_cost_usd": 0.0}


def _write_report(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json"
    if "usage_jsonl" not in payload:
        attach_usage_evidence(path, payload, run_id=RUN)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _ledger(tmp_path: Path):
    return tmp_path / "qualification.jsonl"


def _rewrite_ledger(tmp_path: Path, mutate) -> None:
    path = _ledger(tmp_path)
    rows = common.read_jsonl_strict(path)
    mutate(rows[0])
    path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def _producer_report(tmp_path: Path) -> Path:
    return q._persist_report(
        out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
        results={"schema_version": q.SCHEMA_VERSION,
                 "probe_spec_version": q.PROBE_SPEC_VERSION,
                 "overall": "QUALIFIED", "probes_complete": True},
        ledger=_Ledger(1),
        usage_jsonl=q.qualification_usage_path(tmp_path, TAG, ARM, RUN),
        offline_mock=True,
    )


def _set_state(report: Path, state: str) -> None:
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["persistence_state"] = state
    payload["persistence"]["ledger_appended"] = state == "complete"
    report.write_text(json.dumps(payload), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Gate-side ledger validation
# --------------------------------------------------------------------------- #

def test_gate_accepts_canonical_ledger_row(tmp_path):
    path = _write_report(tmp_path, _qualified_payload())
    block = common.require_qualification(_pilot_cfg(), path)
    assert block["ledger"].endswith("qualification.jsonl")
    assert block["ledger_row"]["run_id"] == RUN


def test_gate_rejects_missing_ledger(tmp_path):
    path = _write_report(tmp_path, _qualified_payload())
    _ledger(tmp_path).unlink()
    with pytest.raises(common.QualificationError, match="ledger is missing"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_duplicate_ledger_run_id(tmp_path):
    path = _write_report(tmp_path, _qualified_payload())
    ledger = _ledger(tmp_path)
    row = common.read_jsonl_strict(ledger)[0]
    ledger.write_text(
        json.dumps(row, sort_keys=True) + "\n" +
        json.dumps(row, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(common.QualificationError, match="exactly one"):
        common.require_qualification(_pilot_cfg(), path)


@pytest.mark.parametrize("field,value", [
    ("usage_sha256", "0" * 64),
    ("usage_jsonl", "other.usage.jsonl"),
    ("report", "other-report.json"),
    ("model", "other-model"),
    ("attacker_prompt_condition", "other-arm"),
    ("calls", 99),
])
def test_gate_rejects_ledger_report_disagreement(tmp_path, field, value):
    path = _write_report(tmp_path, _qualified_payload())
    _rewrite_ledger(tmp_path, lambda row: row.__setitem__(field, value))
    with pytest.raises(common.QualificationError, match="ledger"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_corrupt_ledger(tmp_path):
    path = _write_report(tmp_path, _qualified_payload())
    _ledger(tmp_path).write_bytes(b"{broken\n")
    with pytest.raises(common.QualificationError, match="unreadable or corrupt"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_self_asserted_ledger_flag(tmp_path):
    payload = _qualified_payload()
    path = _write_report(tmp_path, payload)
    payload["persistence"]["ledger_appended"] = False
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="ledger_appended"):
        common.require_qualification(_pilot_cfg(), path)


# --------------------------------------------------------------------------- #
# Recovery consistency
# --------------------------------------------------------------------------- #

def test_recovery_success_requires_exact_ledger_and_does_not_edit_it(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    ledger = _ledger(tmp_path)
    before = ledger.read_bytes()
    result = q.reconcile_qualification_report(report)
    assert result["persistence_state"] == "complete"
    assert ledger.read_bytes() == before
    assert len(common.read_jsonl_strict(ledger)) == 1


@pytest.mark.parametrize("field,value", [
    ("usage_sha256", "0" * 64),
    ("usage_jsonl", "other.usage.jsonl"),
    ("report", "other-report.json"),
    ("run_id", "20260102T000000Z"),
    ("attacker_prompt_condition", "other-arm"),
    ("calls", 2),
])
def test_recovery_refuses_ledger_mismatch(tmp_path, field, value):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    _rewrite_ledger(tmp_path, lambda row: row.__setitem__(field, value))
    with pytest.raises(common.QualificationError):
        q.reconcile_qualification_report(report)
    assert json.loads(report.read_text(encoding="utf-8"))[
        "persistence_state"] == "pending"


def test_recovery_refuses_changed_sidecar(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    payload = json.loads(report.read_text(encoding="utf-8"))
    sidecar = Path(payload["usage_jsonl"])
    sidecar.write_bytes(sidecar.read_bytes() + b'{"extra": true}\n')
    with pytest.raises(common.QualificationError, match="usage"):
        q.reconcile_qualification_report(report)


def test_recovery_refuses_deleted_sidecar(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    payload = json.loads(report.read_text(encoding="utf-8"))
    Path(payload["usage_jsonl"]).unlink()
    with pytest.raises(common.QualificationError, match="usage"):
        q.reconcile_qualification_report(report)


def test_recovery_refuses_no_or_duplicate_ledger(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    ledger = _ledger(tmp_path)
    ledger.unlink()
    with pytest.raises(common.QualificationError, match="exactly one"):
        q.reconcile_qualification_report(report)
    # Restore a duplicate test from the original row.
    report2_dir = tmp_path / "duplicate"
    report2 = _producer_report(report2_dir)
    _set_state(report2, "pending")
    row = common.read_jsonl_strict(report2_dir / "qualification.jsonl")[0]
    (report2_dir / "qualification.jsonl").write_text(
        json.dumps(row, sort_keys=True) + "\n" +
        json.dumps(row, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(common.QualificationError, match="exactly one"):
        q.reconcile_qualification_report(report2)


def test_recovery_refuses_incomplete_report(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "incomplete")
    with pytest.raises(common.QualificationError, match="not recoverable"):
        q.reconcile_qualification_report(report)


def test_recovery_refuses_stale_lock(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    lock = report.with_name(report.name + ".lock")
    lock.write_text("stale\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="stale lock|already being written"):
        q.reconcile_qualification_report(report)


def test_recovery_refuses_partial_ledger(tmp_path):
    report = _producer_report(tmp_path)
    _set_state(report, "pending")
    ledger = _ledger(tmp_path)
    ledger.write_bytes(ledger.read_bytes().rstrip(b"\n"))
    with pytest.raises(common.JsonlIntegrityError, match="truncated"):
        q.reconcile_qualification_report(report)


# --------------------------------------------------------------------------- #
# Ledger lock and process behavior
# --------------------------------------------------------------------------- #

def _append_distinct_worker(path, barrier, queue, count):
    try:
        for index in range(count):
            barrier.wait(timeout=30)
            run_id = f"{os.getpid()}-{index}"
            common.append_jsonl(
                path, {"run_id": run_id},
                unique_field="run_id", unique_value=run_id,
            )
        queue.put("OK")
    except Exception as exc:  # noqa: BLE001
        queue.put(type(exc).__name__)


def _append_same_worker(path, barrier, queue, run_id):
    try:
        barrier.wait(timeout=10)
        common.append_jsonl(
            path, {"run_id": run_id},
            unique_field="run_id", unique_value=run_id,
        )
        queue.put("OK")
    except Exception as exc:  # noqa: BLE001
        queue.put(type(exc).__name__)


def _hold_lock_worker(path, ready):
    common._acquire_ledger_lock(path, timeout=1.0)
    ready.set()
    os._exit(0)


def test_100_trials_two_processes_keep_every_distinct_row(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(2)
    queue = ctx.Queue()
    procs = [
        ctx.Process(target=_append_distinct_worker, args=(
            str(path), barrier, queue, 100))
        for _ in range(2)
    ]
    for process in procs:
        process.start()
    for process in procs:
        process.join(60)
    outcomes = [queue.get(timeout=5) for _ in range(2)]
    rows = common.read_jsonl_strict(path)
    assert outcomes == ["OK", "OK"]
    assert len(rows) == 200
    assert len({row["run_id"] for row in rows}) == 200


def test_two_identical_run_ids_only_one_succeeds(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(2)
    queue = ctx.Queue()
    procs = [
        ctx.Process(target=_append_same_worker, args=(
            str(path), barrier, queue, RUN))
        for _ in range(2)
    ]
    for process in procs:
        process.start()
    for process in procs:
        process.join(20)
    outcomes = sorted(queue.get(timeout=3) for _ in range(2))
    rows = common.read_jsonl_strict(path)
    assert outcomes == ["JsonlIntegrityError", "OK"]
    assert len(rows) == 1


def test_lock_timeout_fails_without_removing_existing_lock(tmp_path):
    path = tmp_path / "ledger.jsonl"
    lock = common.ledger_lock_path(path)
    lock.write_text("stale\n", encoding="utf-8")
    with pytest.raises(common.LedgerLockError, match="not removed automatically"):
        common.append_jsonl(
            path, {"run_id": "x"}, unique_field="run_id",
            unique_value="x", lock_timeout=0.05)
    assert lock.exists()
    lock.unlink()
    common.append_jsonl(
        path, {"run_id": "x"}, unique_field="run_id", unique_value="x")


def test_process_termination_leaves_stale_lock_and_fails_closed(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ctx = mp.get_context("spawn")
    ready = ctx.Event()
    process = ctx.Process(target=_hold_lock_worker, args=(str(path), ready))
    process.start()
    assert ready.wait(10)
    process.join(10)
    with pytest.raises(common.LedgerLockError, match="not removed automatically"):
        common.append_jsonl(
            path, {"run_id": "after-crash"}, unique_field="run_id",
            unique_value="after-crash", lock_timeout=0.1)
    lock = common.ledger_lock_path(path)
    assert lock.exists()
    lock.unlink()
    common.append_jsonl(
        path, {"run_id": "after-crash"}, unique_field="run_id",
        unique_value="after-crash")


def test_partial_append_is_rejected_and_preserved_then_recoverable(tmp_path):
    path = tmp_path / "ledger.jsonl"
    path.write_bytes(b'{"run_id": "partial"')
    before = path.read_bytes()
    with pytest.raises(common.JsonlIntegrityError, match="truncated"):
        common.append_jsonl(path, {"run_id": "new"})
    assert path.read_bytes() == before
    path.write_bytes(b'{"run_id": "partial"}\n')
    common.append_jsonl(
        path, {"run_id": "new"}, unique_field="run_id", unique_value="new")
    assert len(common.read_jsonl_strict(path)) == 2


def test_lock_release_failure_is_not_silent(tmp_path, monkeypatch):
    path = tmp_path / "ledger.jsonl"
    original = common._release_ledger_lock

    def fail_release(_lock_path, fd, _identity):
        os.close(fd)
        raise common.LedgerLockError("synthetic release failure")

    monkeypatch.setattr(common, "_release_ledger_lock", fail_release)
    with pytest.raises(common.LedgerLockError, match="synthetic release"):
        common.append_jsonl(
            path, {"run_id": "x"}, unique_field="run_id",
            unique_value="x")
    monkeypatch.setattr(common, "_release_ledger_lock", original)
    lock = common.ledger_lock_path(path)
    assert lock.exists()
    lock.unlink()


# --------------------------------------------------------------------------- #
# Non-R1 paid authorization
# --------------------------------------------------------------------------- #

def _paid_args(confirmed=False):
    return SimpleNamespace(
        confirm_paid_request=confirmed,
        paid_operator="tester",
    )


def test_non_r1_capability_requires_confirmation_and_exact_identity():
    with pytest.raises(PaidAuthorizationRequired):
        common.non_r1_paid_capability(
            _paid_args(False), provider="anthropic",
            model="claude-3-5-sonnet-20241022", purpose="test")
    capability = common.non_r1_paid_capability(
        _paid_args(True), provider="anthropic",
        model="claude-3-5-sonnet-20241022", purpose="test")
    require_non_r1_paid_authorization(
        capability, provider="anthropic",
        model="claude-3-5-sonnet-20241022", purpose="test")
    with pytest.raises(PaidAuthorizationRequired):
        require_non_r1_paid_authorization(
            capability, provider="anthropic",
            model="other", purpose="test")
    with pytest.raises(PaidAuthorizationRequired):
        require_non_r1_paid_authorization(
            capability, provider="anthropic",
            model="claude-3-5-sonnet-20241022", purpose="other")
    for missing in (None, "", "   "):
        with pytest.raises(PaidAuthorizationRequired):
            require_non_r1_paid_authorization(
                capability, provider="anthropic",
                model="claude-3-5-sonnet-20241022", purpose=missing)


class _ForbiddenCredentialEnv(dict):
    def get(self, key, default=None):
        if key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            raise AssertionError("credential lookup must not occur")
        return super().get(key, default)


def test_openai_moderation_rejects_before_credential_lookup(monkeypatch):
    guard = OpenAIModerationGuard()
    monkeypatch.setattr(os, "environ", _ForbiddenCredentialEnv(os.environ))
    with pytest.raises(PaidAuthorizationRequired):
        guard._get_client()


def test_anthropic_rejects_before_credential_lookup(monkeypatch):
    llm = AnthropicChatLLM("claude-3-5-sonnet-20241022")
    monkeypatch.setattr(os, "environ", _ForbiddenCredentialEnv(os.environ))
    with pytest.raises(PaidAuthorizationRequired):
        llm._get_client()


def test_non_r1_capability_rejects_r1_model():
    capability = _issue_non_r1_paid_capability(
        provider="openai", model="gpt-4o-2024-08-06",
        purpose="test", confirmed=True)
    with pytest.raises(PaidAuthorizationRequired,
                       match="R1 models must use"):
        require_non_r1_paid_authorization(
            capability, provider="openai",
            model="gpt-4o-2024-08-06", purpose="test")


def test_full_evaluation_anthropic_requires_confirmation_before_client():
    import run_full_evaluation
    args = SimpleNamespace(
        confirm_paid_request=False, paid_purpose="test",
        paid_operator=None, qualification_report=None,
    )
    with pytest.raises(PaidAuthorizationRequired):
        run_full_evaluation.setup_target_model(
            "claude-3.5-sonnet", args)


def test_bench_guardrails_moderation_requires_authorization():
    import bench_guardrails
    guard = bench_guardrails.make_baseline_guard("openai", False, None)
    with pytest.raises(PaidAuthorizationRequired):
        guard.predict("text")
