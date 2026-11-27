"""Phase 93 — qualification evidence integrity and persistence tests."""
from __future__ import annotations

import json
import multiprocessing as mp
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import cloud_model_qualification as q  # noqa: E402

V1_JSON = PROJECT_ROOT / "results/qualification/gpt-4o-2024-08-06.baseline.qualification.json"
V1_USAGE = PROJECT_ROOT / "results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl"
V1_LEDGER = PROJECT_ROOT / "results/qualification/qualification.jsonl"
V1_JSON_SHA = "b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb"
V1_USAGE_SHA = "de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b"
V1_LEDGER_SHA = "5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd"
RUN = "20260101T000000Z"
ARM = "baseline"


def _claim_worker(path: str, barrier, queue) -> None:
    try:
        barrier.wait()
        q._prepare_usage_path(Path(path))
        queue.put("CLAIMED")
    except Exception as exc:  # noqa: BLE001
        queue.put(type(exc).__name__)


def _row(**overrides):
    row = {
        "provider": "synthetic",
        "model": "synthetic-model",
        "role": "attacker",
        "endpoint": "/synthetic",
        "input_tokens": 1,
        "cached_tokens": 0,
        "output_tokens": 1,
        "total_tokens": 2,
        "duration_s": 0.1,
        "request_id": "request-1",
        "finish_reason": "stop",
        "refusal": False,
        "outcome": "ok",
        "error_category": None,
        "error_message": None,
        "estimated_cost_usd": 0.01,
        "cost_basis": "rate_card",
        "temperature": 0.7,
        "json_format": True,
        "usage_available": True,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "qualification_run_id": RUN,
        "qualification_arm": ARM,
        "qualification_usage_version": q.QUALIFICATION_USAGE_VERSION,
    }
    row.update(overrides)
    return row


class _Ledger:
    def __init__(self, calls: int):
        self._calls = calls

    def records(self):
        return [
            type(
                "R",
                (),
                {"to_dict": lambda self, index=index: _row(
                    request_id=f"request-{index}")},
            )()
            for index in range(self._calls)
        ]

    def summary(self):
        return {"calls": self._calls, "estimated_cost_usd": 0.01}


def _evidence(path: Path, calls: int, run_id=RUN, arm=ARM):
    return q._usage_evidence(path, _Ledger(calls), run_id, arm)


def _results(run_id=RUN, overall="QUALIFIED", complete=True):
    return {
        "schema_version": q.SCHEMA_VERSION,
        "probe_spec_version": q.PROBE_SPEC_VERSION,
        "run_id": run_id,
        "overall": overall,
        "probes_complete": complete,
        "decisions": {},
    }


def _persist(tmp_path: Path, run_id=RUN, calls=1, overall="QUALIFIED",
             complete=True):
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", ARM, run_id)
    report = q._persist_report(
        out_dir=tmp_path,
        tag="gpt-4o-2024-08-06",
        arm_name=ARM,
        run_id=run_id,
        results=_results(run_id, overall, complete),
        ledger=_Ledger(calls),
        usage_jsonl=usage,
        offline_mock=True,
    )
    return report, usage


def test_concurrent_claim_has_exactly_one_winner(tmp_path):
    path = tmp_path / "race.usage.jsonl"
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(2)
    queue = ctx.Queue()
    procs = [ctx.Process(target=_claim_worker, args=(str(path), barrier, queue))
             for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(20)
    results = [queue.get(timeout=2) for _ in range(2)]

    assert sorted(results) == ["CLAIMED", "FileExistsError"]
    assert path.exists()
    assert path.read_bytes() == b""


def test_existing_usage_path_is_never_truncated(tmp_path):
    path = tmp_path / "existing.usage.jsonl"
    path.write_bytes(b"historical\n")
    with pytest.raises(FileExistsError):
        q._prepare_usage_path(path)
    assert path.read_bytes() == b"historical\n"


@pytest.mark.parametrize("rows, calls, error_fragment", [
    (['{"provider": "x", BROKEN\n'], 1, "malformed"),
    (['{"provider": "x"\n'], 1, "malformed"),
    ([json.dumps({**_row(), "input_tokens": "not-an-int"})], 1, "schema"),
    ([json.dumps({k: v for k, v in _row().items() if k != "provider"})],
     1, "schema"),
])
def test_malformed_truncated_and_schema_invalid_usage_is_not_complete(
        tmp_path, rows, calls, error_fragment):
    path = tmp_path / "bad.usage.jsonl"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    evidence = _evidence(path, calls)
    assert evidence["complete"] is False
    assert any(error_fragment in error for error in evidence["errors"])


def test_duplicate_request_ids_are_not_complete(tmp_path):
    rows = [
        _row(request_id="same"),
        _row(role="target", request_id="same"),
    ]
    path = tmp_path / "dupes.usage.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                    encoding="utf-8")
    evidence = _evidence(path, 2)
    assert evidence["complete"] is False
    assert evidence["duplicate_request_ids"] == ["same"]


def test_null_request_id_is_valid_for_failed_call(tmp_path):
    failed = _row(
        role="target", request_id=None, outcome="error",
        usage_available=False, estimated_cost_usd=None,
        error_category="transport", error_message="synthetic")
    path = tmp_path / "failed.usage.jsonl"
    path.write_text(json.dumps(failed) + "\n", encoding="utf-8")
    evidence = _evidence(path, 1)
    assert evidence["complete"] is True
    assert evidence["valid_rows"] == 1


@pytest.mark.parametrize("row, calls, error_fragment", [
    (_row(qualification_run_id="wrong"), 1, "attribution"),
    (_row(qualification_arm="wrong"), 1, "attribution"),
    (_row(), 2, "valid rows"),
])
def test_wrong_attribution_or_count_is_not_complete(tmp_path, row, calls,
                                                    error_fragment):
    path = tmp_path / "attribution.usage.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    evidence = _evidence(path, calls)
    assert evidence["complete"] is False
    assert any(error_fragment in error for error in evidence["errors"])
    if error_fragment == "attribution":
        assert evidence["attribution_errors"]
        assert (
            "qualification_run_id" in " ".join(evidence["attribution_errors"])
            or "qualification_arm" in " ".join(evidence["attribution_errors"])
        )


def test_valid_run_usage_report_references_complete_evidence(tmp_path):
    report, usage = _persist(tmp_path, calls=2)
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["usage_jsonl"] == str(usage)
    assert payload["usage_evidence"]["complete"] is True
    assert payload["usage_evidence"]["valid_rows"] == 2
    assert payload["persistence_state"] == "complete"
    assert payload["persistence"]["ledger_appended"] is True


def test_ledger_append_failure_marks_report_incomplete(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise OSError("synthetic ledger failure")

    monkeypatch.setattr(q.common, "append_jsonl", fail)
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", ARM, RUN)
    report = tmp_path / (
        "gpt-4o-2024-08-06.baseline.20260101T000000Z.qualification.v4.json")
    with pytest.raises(OSError, match="synthetic ledger failure"):
        _persist(tmp_path, calls=1)
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert usage.exists()
    assert payload["persistence_state"] == "incomplete"
    assert payload["persistence"]["ledger_appended"] is False
    assert not (tmp_path / "qualification.jsonl").exists()


def test_report_write_failure_retains_usage_but_no_report(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise OSError("synthetic report failure")

    monkeypatch.setattr(q.common, "write_json", fail)
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", ARM, "20260104T000000Z")
    with pytest.raises(OSError, match="synthetic report failure"):
        q._persist_report(
            out_dir=tmp_path,
            tag="gpt-4o-2024-08-06",
            arm_name=ARM,
            run_id="20260104T000000Z",
            results=_results("20260104T000000Z"),
            ledger=_Ledger(1),
            usage_jsonl=usage,
            offline_mock=True,
        )
    assert usage.exists()
    assert len(usage.read_text(encoding="utf-8").splitlines()) == 1
    assert not list(tmp_path.glob("*.qualification.v4.json"))


def test_flush_failure_retains_claimed_partial_usage(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise OSError("synthetic flush failure")

    monkeypatch.setattr(q, "_flush_usage", fail)
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", ARM, "20260105T000000Z")
    with pytest.raises(OSError, match="synthetic flush failure"):
        q._persist_report(
            out_dir=tmp_path,
            tag="gpt-4o-2024-08-06",
            arm_name=ARM,
            run_id="20260105T000000Z",
            results=_results("20260105T000000Z"),
            ledger=_Ledger(1),
            usage_jsonl=usage,
            offline_mock=True,
        )
    assert usage.exists()
    assert usage.read_bytes() == b""


def test_retry_same_run_id_cannot_contaminate_earlier_usage(tmp_path):
    report, usage = _persist(tmp_path, calls=1)
    before = usage.read_bytes()
    with pytest.raises(FileExistsError):
        _persist(tmp_path, calls=2)
    assert usage.read_bytes() == before
    assert report.exists()


def test_new_run_id_format_is_collision_resistant():
    first = q.utc_run_id()
    second = q.utc_run_id()
    assert len(first) == 22
    assert first.endswith("Z")
    assert first != second
    assert q.common.RUN_ID_PATTERN.match(first)
    # Legacy seconds-form v4 fixtures remain gate-readable.
    assert q.common.RUN_ID_PATTERN.match("20260101T000000Z")


def test_historical_v1_sidecar_remains_immutable_and_readable():
    assert V1_JSON.exists()
    assert V1_USAGE.exists()
    assert V1_LEDGER.exists()
    assert __import__("hashlib").sha256(
        V1_JSON.read_bytes()).hexdigest() == V1_JSON_SHA
    assert __import__("hashlib").sha256(
        V1_USAGE.read_bytes()).hexdigest() == V1_USAGE_SHA
    assert __import__("hashlib").sha256(
        V1_LEDGER.read_bytes()).hexdigest() == V1_LEDGER_SHA
    assert json.loads(V1_JSON.read_text(encoding="utf-8"))["overall"] == (
        "NOT_QUALIFIED")
