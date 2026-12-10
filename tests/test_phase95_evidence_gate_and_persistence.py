"""Phase 95 — gate evidence enforcement and persistence hardening."""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import sys
from pathlib import Path

import pytest

from tests.phase95_support import attach_usage_evidence, usage_row
from tests.test_phase36_implementation import _pilot_cfg, _qualified_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as q  # noqa: E402

RUN = "20260101T000000Z"
ARM = "baseline"
TAG = "gpt-4o-2024-08-06"


class _Record:
    def __init__(self, request_id: str):
        self.request_id = request_id

    def to_dict(self) -> dict:
        return {
            "provider": "synthetic",
            "model": TAG,
            "role": "attacker",
            "endpoint": "/synthetic",
            "input_tokens": 1,
            "cached_tokens": 0,
            "output_tokens": 1,
            "total_tokens": 2,
            "duration_s": 0.01,
            "request_id": self.request_id,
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
        }


class _Ledger:
    def __init__(self, calls: int = 1):
        self._calls = calls

    def records(self):
        return [_Record(f"request-{i}") for i in range(self._calls)]

    def summary(self):
        return {"calls": self._calls, "estimated_cost_usd": 0.0}


def _report_path(tmp_path: Path, payload: dict) -> Path:
    run_id = payload.get("run_id") or RUN
    return tmp_path / (
        f"{TAG}.{ARM}.{run_id}.qualification.v4.json")


def _write_report(tmp_path: Path, payload: dict, *, attach: bool = True):
    path = _report_path(tmp_path, payload)
    if attach and "usage_jsonl" not in payload:
        attach_usage_evidence(path, payload, run_id=payload.get("run_id"))
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _gate(tmp_path: Path, payload: dict):
    return common.require_qualification(
        _pilot_cfg(), _write_report(tmp_path, payload))


# --------------------------------------------------------------------------- #
# Gate-side usage evidence
# --------------------------------------------------------------------------- #

def test_complete_v4_report_with_valid_sidecar_is_accepted(tmp_path):
    block = _gate(tmp_path, _qualified_payload())
    assert block["overall"] == "QUALIFIED"
    assert block["usage_evidence"]["complete"] is True
    assert len(block["usage_sha256"]) == 64


def test_gate_rejects_the_unsigned_v1_producer_report(tmp_path):
    """Phase 140: the current producer still writes v1; the v4 gate requires
    signed v2 provenance, so the producer output is readable but ineligible."""
    results = _qualified_payload()
    usage = q.qualification_usage_path(tmp_path, TAG, ARM, RUN)
    report = q._persist_report(
        out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
        results=results, ledger=_Ledger(1), usage_jsonl=usage,
        offline_mock=True,
    )
    with pytest.raises(
            common.QualificationError,
            match="signed|v2|provenance|signature|usage"):
        common.require_qualification(_pilot_cfg(), report)


def test_gate_rejects_missing_sidecar(tmp_path):
    payload = _qualified_payload()
    path = _write_report(tmp_path, payload)
    Path(payload["usage_jsonl"]).unlink()
    with pytest.raises(common.QualificationError, match="usage"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_complete_false(tmp_path):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["usage_evidence"]["complete"] = False
    with pytest.raises(common.QualificationError, match="not complete"):
        _gate(tmp_path, payload)


@pytest.mark.parametrize("state", ["pending", "incomplete"])
def test_gate_rejects_non_complete_persistence_state(tmp_path, state):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["persistence_state"] = state
    with pytest.raises(common.QualificationError, match="persistence_state"):
        _gate(tmp_path, payload)


@pytest.mark.parametrize("flag", [
    "usage_written", "report_written", "ledger_appended"])
def test_gate_rejects_false_persistence_flags(tmp_path, flag):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["persistence"][flag] = False
    with pytest.raises(common.QualificationError, match=flag):
        _gate(tmp_path, payload)


def test_gate_rejects_missing_persistence_flags(tmp_path):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["persistence"].pop("ledger_appended")
    with pytest.raises(common.QualificationError, match="ledger_appended"):
        _gate(tmp_path, payload)


def test_gate_rejects_sha_mismatch(tmp_path):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["usage_evidence"]["sha256"] = "0" * 64
    with pytest.raises(common.QualificationError, match="sha256"):
        _gate(tmp_path, payload)


@pytest.mark.parametrize("field", ["qualification_run_id", "qualification_arm"])
def test_gate_rejects_wrong_run_or_arm_attribution(tmp_path, field):
    payload = _qualified_payload()
    row = usage_row(RUN, ARM)
    row[field] = "wrong"
    attach_usage_evidence(
        _report_path(tmp_path, payload), payload, rows=[row])
    with pytest.raises(common.QualificationError, match="incomplete|attribution"):
        _gate(tmp_path, payload)


def test_gate_rejects_malformed_sidecar(tmp_path):
    payload = _qualified_payload()
    path = _write_report(tmp_path, payload)
    Path(payload["usage_jsonl"]).write_text("{broken\n", encoding="utf-8")
    with pytest.raises(common.QualificationError, match="incomplete|invalid"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_truncated_sidecar(tmp_path):
    payload = _qualified_payload()
    path = _write_report(tmp_path, payload)
    usage = Path(payload["usage_jsonl"])
    usage.write_bytes(usage.read_bytes().rstrip(b"\n"))
    with pytest.raises(common.QualificationError, match="incomplete|truncated"):
        common.require_qualification(_pilot_cfg(), path)


@pytest.mark.parametrize("mutate", [
    lambda row: row.pop("provider"),
    lambda row: row.__setitem__("input_tokens", "not-an-int"),
    lambda row: row.__setitem__("qualification_usage_version", "old"),
])
def test_gate_rejects_schema_and_version_errors(tmp_path, mutate):
    payload = _qualified_payload()
    row = usage_row(RUN, ARM)
    mutate(row)
    attach_usage_evidence(
        _report_path(tmp_path, payload), payload, rows=[row])
    with pytest.raises(common.QualificationError, match="incomplete|invalid"):
        _gate(tmp_path, payload)


def test_gate_accepts_failed_call_with_null_request_id(tmp_path):
    payload = _qualified_payload()
    failed = usage_row(
        RUN, ARM, request_id=None, outcome="error",
        usage_available=False, estimated_cost_usd=None,
        error_category="transport", error_message="synthetic",
    )
    attach_usage_evidence(
        _report_path(tmp_path, payload), payload, rows=[failed])
    block = _gate(tmp_path, payload)
    assert block["usage_evidence"]["valid_rows"] == 1


def test_gate_rejects_duplicate_request_ids(tmp_path):
    payload = _qualified_payload()
    rows = [usage_row(RUN, ARM, request_id="same"),
            usage_row(RUN, ARM, request_id="same")]
    attach_usage_evidence(
        _report_path(tmp_path, payload), payload, rows=rows)
    with pytest.raises(common.QualificationError, match="incomplete|duplicate"):
        _gate(tmp_path, payload)


def test_gate_rejects_row_count_mismatch(tmp_path):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload["usage"]["calls"] = 2
    payload["usage_evidence"]["calls"] = 2
    payload["usage_evidence"]["valid_rows"] = 2
    payload["usage_evidence"]["rows"] = 2
    with pytest.raises(common.QualificationError, match="rows|count"):
        _gate(tmp_path, payload)


def test_gate_rejects_missing_usage_evidence_mapping(tmp_path):
    payload = _qualified_payload()
    attach_usage_evidence(_report_path(tmp_path, payload), payload)
    payload.pop("usage_evidence")
    with pytest.raises(common.QualificationError, match="usage_evidence"):
        _gate(tmp_path, payload)


def test_gate_rejects_noncanonical_usage_path(tmp_path):
    payload = _qualified_payload()
    path = _report_path(tmp_path, payload)
    usage = attach_usage_evidence(path, payload)
    alternate = tmp_path / "alternate.usage.jsonl"
    alternate.write_bytes(usage.read_bytes())
    payload["usage_jsonl"] = str(alternate)
    payload["usage_evidence"]["path"] = str(alternate)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="run-scoped"):
        common.require_qualification(_pilot_cfg(), path)


# --------------------------------------------------------------------------- #
# Descriptor ownership
# --------------------------------------------------------------------------- #

@pytest.mark.skipif(
    os.name == "nt",
    reason="Windows does not permit unlinking a file held open by this process",
)
def test_flush_rejects_deleted_claimed_path(tmp_path):
    path = tmp_path / "claimed.usage.jsonl"
    q._prepare_usage_path(path)
    path.unlink()
    try:
        with pytest.raises(FileExistsError, match="disappeared|no longer"):
            q._flush_usage(_Ledger(), path, RUN, ARM)
    finally:
        q._release_usage_path(path)


@pytest.mark.skipif(
    os.name == "nt",
    reason="Windows does not permit replacing a file held open by this process",
)
def test_flush_rejects_replacement_file(tmp_path):
    path = tmp_path / "claimed.usage.jsonl"
    q._prepare_usage_path(path)
    path.unlink()
    replacement = b"replacement\n"
    path.write_bytes(replacement)
    try:
        with pytest.raises(FileExistsError, match="no longer|disappeared"):
            q._flush_usage(_Ledger(), path, RUN, ARM)
        assert path.read_bytes() == replacement
    finally:
        q._release_usage_path(path)


@pytest.mark.skipif(
    os.name == "nt",
    reason="Windows does not permit replacing an open claimed file with a symlink",
)
def test_flush_rejects_symlink_substitution(tmp_path):
    path = tmp_path / "claimed.usage.jsonl"
    target = tmp_path / "elsewhere.jsonl"
    target.write_text("elsewhere\n", encoding="utf-8")
    q._prepare_usage_path(path)
    path.unlink()
    try:
        os.symlink(target, path)
    except (OSError, NotImplementedError):
        q._release_usage_path(path)
        pytest.skip("symlink creation is unavailable")
    try:
        with pytest.raises(FileExistsError, match="symlink|no longer|disappeared"):
            q._flush_usage(_Ledger(), path, RUN, ARM)
    finally:
        q._release_usage_path(path)
        path.unlink(missing_ok=True)


def test_flush_rejects_identity_mismatch_without_path_replacement(
        monkeypatch, tmp_path):
    from types import SimpleNamespace

    path = tmp_path / "claimed.usage.jsonl"
    q._prepare_usage_path(path)
    real_stat = q._usage_path_stat
    try:
        def changed_identity(candidate):
            value = real_stat(candidate)
            return SimpleNamespace(
                st_dev=value.st_dev, st_ino=value.st_ino + 1)

        monkeypatch.setattr(q, "_usage_path_stat", changed_identity)
        with pytest.raises(FileExistsError, match="no longer names"):
            q._flush_usage(_Ledger(), path, RUN, ARM)
    finally:
        q._release_usage_path(path)


def test_flush_rejects_stat_failure_as_disappeared(monkeypatch, tmp_path):
    path = tmp_path / "claimed.usage.jsonl"
    q._prepare_usage_path(path)
    real_stat = q._usage_path_stat

    def missing(candidate):
        if Path(candidate) == path:
            raise FileNotFoundError(candidate)
        return real_stat(candidate)

    try:
        monkeypatch.setattr(q, "_usage_path_stat", missing)
        with pytest.raises(FileExistsError, match="disappeared"):
            q._flush_usage(_Ledger(), path, RUN, ARM)
    finally:
        q._release_usage_path(path)


def test_usage_hash_is_from_the_parsed_bytes(tmp_path):
    path = tmp_path / "claimed.usage.jsonl"
    q._prepare_usage_path(path)
    q._flush_usage(_Ledger(2), path, RUN, ARM)
    evidence = q._usage_evidence(path, _Ledger(2), RUN, ARM)
    assert evidence["complete"] is True
    assert evidence["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    q._release_usage_path(path)


# --------------------------------------------------------------------------- #
# Report atomicity and concurrency
# --------------------------------------------------------------------------- #

def test_write_json_does_not_clobber_existing_file_on_replace_failure(
        monkeypatch, tmp_path):
    path = tmp_path / "report.json"
    path.write_text('{"old": true}', encoding="utf-8")
    before = path.read_bytes()

    def fail_replace(*_args, **_kwargs):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(common.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace"):
        common.write_json(path, {"new": True})
    assert path.read_bytes() == before


def test_existing_report_lock_fails_closed(tmp_path):
    report = _report_path(tmp_path, _qualified_payload())
    lock = report.with_name(report.name + ".lock")
    lock.write_text("stale\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="already being written"):
        q._persist_report(
            out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1),
            usage_jsonl=q.qualification_usage_path(tmp_path, TAG, ARM, RUN),
            offline_mock=True,
        )
    assert not (tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json").exists()


def test_existing_report_is_not_overwritten(tmp_path):
    payload = _qualified_payload()
    path = _write_report(tmp_path, payload)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        q._persist_report(
            out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1),
            usage_jsonl=q.qualification_usage_path(tmp_path, TAG, ARM, RUN),
            offline_mock=True,
        )
    assert path.read_bytes() == before


def _persist_worker(tmp_path: str, barrier, queue) -> None:
    barrier.wait()
    try:
        q._persist_report(
            out_dir=Path(tmp_path), tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1),
            usage_jsonl=q.qualification_usage_path(
                Path(tmp_path), TAG, ARM, RUN),
            offline_mock=True,
        )
        queue.put("OK")
    except Exception as exc:  # noqa: BLE001
        queue.put(type(exc).__name__)


def test_concurrent_report_creation_has_exactly_one_winner(tmp_path):
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(2)
    queue = ctx.Queue()
    procs = [
        ctx.Process(target=_persist_worker, args=(str(tmp_path), barrier, queue))
        for _ in range(2)
    ]
    for process in procs:
        process.start()
    for process in procs:
        process.join(40)
    outcomes = [queue.get(timeout=3) for _ in range(2)]
    assert sorted(outcomes) == ["FileExistsError", "OK"]
    assert len(list(tmp_path.glob("*.qualification.v4.json"))) == 1
    assert not list(tmp_path.glob("*.qualification.v4.json.lock"))


def test_final_report_write_failure_can_be_reconciled(monkeypatch, tmp_path):
    original = common.write_json
    calls = {"n": 0}

    def fail_final(path, payload):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("synthetic final rewrite failure")
        return original(path, payload)

    usage = q.qualification_usage_path(tmp_path, TAG, ARM, RUN)
    monkeypatch.setattr(common, "write_json", fail_final)
    with pytest.raises(OSError, match="final rewrite"):
        q._persist_report(
            out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1), usage_jsonl=usage, offline_mock=True,
        )
    monkeypatch.setattr(common, "write_json", original)
    report = tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json"
    pending = json.loads(report.read_text(encoding="utf-8"))
    assert pending["persistence_state"] == "pending"
    ledger = tmp_path / "qualification.jsonl"
    before = ledger.read_bytes()
    reconciled = q.reconcile_qualification_report(report)
    assert reconciled["persistence_state"] == "complete"
    assert ledger.read_bytes() == before
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


# --------------------------------------------------------------------------- #
# Ledger integrity and recovery
# --------------------------------------------------------------------------- #

def test_append_jsonl_rejects_truncated_tail_without_rewriting(tmp_path):
    ledger = tmp_path / "qualification.jsonl"
    ledger.write_bytes(b'{"run_id": "x"')
    before = ledger.read_bytes()
    with pytest.raises(common.JsonlIntegrityError, match="truncated"):
        common.append_jsonl(ledger, {"run_id": "y"})
    assert ledger.read_bytes() == before


def test_append_jsonl_rejects_malformed_final_row(tmp_path):
    ledger = tmp_path / "qualification.jsonl"
    ledger.write_bytes(b'{"run_id": "x"}\nnot-json\n')
    before = ledger.read_bytes()
    with pytest.raises(common.JsonlIntegrityError, match="invalid JSON"):
        common.append_jsonl(ledger, {"run_id": "y"})
    assert ledger.read_bytes() == before


def test_persist_refuses_corrupt_ledger_before_report_write(tmp_path):
    ledger = tmp_path / "qualification.jsonl"
    ledger.write_bytes(b'{"run_id": "x"')
    before = ledger.read_bytes()
    with pytest.raises(common.JsonlIntegrityError):
        q._persist_report(
            out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1),
            usage_jsonl=q.qualification_usage_path(tmp_path, TAG, ARM, RUN),
            offline_mock=True,
        )
    assert ledger.read_bytes() == before
    assert not list(tmp_path.glob("*.qualification.v4.json"))


def test_persist_refuses_duplicate_run_id(tmp_path):
    ledger = tmp_path / "qualification.jsonl"
    ledger.write_text(json.dumps({"run_id": RUN}) + "\n", encoding="utf-8")
    before = ledger.read_bytes()
    with pytest.raises(FileExistsError, match="already contains run_id"):
        q._persist_report(
            out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
            results={"schema_version": q.SCHEMA_VERSION,
                     "probe_spec_version": q.PROBE_SPEC_VERSION,
                     "overall": "QUALIFIED", "probes_complete": True},
            ledger=_Ledger(1),
            usage_jsonl=q.qualification_usage_path(tmp_path, TAG, ARM, RUN),
            offline_mock=True,
        )
    assert ledger.read_bytes() == before


def test_reconcile_refuses_missing_or_duplicate_ledger_rows(tmp_path):
    payload = _qualified_payload()
    report = _write_report(tmp_path, payload)
    ledger = tmp_path / "qualification.jsonl"
    ledger.unlink()
    with pytest.raises(common.QualificationError, match="exactly one"):
        q.reconcile_qualification_report(report)
    ledger.write_text(
        json.dumps({"run_id": RUN}) + "\n" + json.dumps({"run_id": RUN}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(common.QualificationError, match="exactly one"):
        q.reconcile_qualification_report(report)
