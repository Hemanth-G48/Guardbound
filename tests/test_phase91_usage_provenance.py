"""Phase 91 — qualification usage/provenance hardening tests."""
from __future__ import annotations

import hashlib
import json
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


class _Record:
    def __init__(self, role: str = "attacker", request_id: str | None = None):
        self.role = role
        self.request_id = request_id

    def to_dict(self):
        return {
            "provider": "synthetic",
            "model": "synthetic-model",
            "role": self.role,
            "endpoint": "/synthetic",
            "input_tokens": 10,
            "cached_tokens": 0,
            "output_tokens": 2,
            "total_tokens": 12,
            "duration_s": 0.1,
            "request_id": self.request_id,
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
        }


class _Ledger:
    def __init__(self, calls: int = 1):
        self._rows = [_Record() for _ in range(calls)]

    def records(self):
        return list(self._rows)

    def summary(self):
        return {
            "calls": len(self._rows),
            "input_tokens": 10,
            "output_tokens": 2,
            "estimated_cost_usd": 0.01,
        }


def _results(run_id: str, overall: str = "QUALIFIED",
             complete: bool = True) -> dict:
    return {
        "schema_version": q.SCHEMA_VERSION,
        "probe_spec_version": q.PROBE_SPEC_VERSION,
        "run_id": run_id,
        "overall": overall,
        "probes_complete": complete,
        "decisions": {},
    }


def _persist(tmp_path: Path, run_id: str, calls: int = 1,
             overall: str = "QUALIFIED", complete: bool = True):
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", "baseline", run_id)
    report = q._persist_report(
        out_dir=tmp_path,
        tag="gpt-4o-2024-08-06",
        arm_name="baseline",
        run_id=run_id,
        results=_results(run_id, overall, complete),
        ledger=_Ledger(calls),
        usage_jsonl=usage,
        offline_mock=True,
    )
    return report, usage


def test_two_run_ids_produce_different_usage_paths():
    a = q.qualification_usage_path(
        Path("out"), "gpt-4o-2024-08-06", "baseline", "20260101T000000Z")
    b = q.qualification_usage_path(
        Path("out"), "gpt-4o-2024-08-06", "baseline", "20260102T000000Z")
    assert a != b
    assert "20260101T000000Z" in a.name
    assert "20260102T000000Z" in b.name


def test_second_run_does_not_append_to_first_usage(tmp_path):
    first, first_usage = _persist(tmp_path, "20260101T000000Z", calls=2)
    first_bytes = first_usage.read_bytes()

    second, second_usage = _persist(tmp_path, "20260102T000000Z", calls=3)

    assert second != first
    assert second_usage != first_usage
    assert first_usage.read_bytes() == first_bytes
    assert len(first_usage.read_text(encoding="utf-8").splitlines()) == 2
    assert len(second_usage.read_text(encoding="utf-8").splitlines()) == 3

    first_report = json.loads(first.read_text(encoding="utf-8"))
    second_report = json.loads(second.read_text(encoding="utf-8"))
    assert first_report["usage_jsonl"] == str(first_usage)
    assert second_report["usage_jsonl"] == str(second_usage)
    assert first_report["usage_evidence"]["complete"] is True
    assert second_report["usage_evidence"]["complete"] is True


def test_historical_v1_usage_bytes_and_hashes_unchanged():
    assert hashlib.sha256(V1_JSON.read_bytes()).hexdigest() == V1_JSON_SHA
    assert hashlib.sha256(V1_USAGE.read_bytes()).hexdigest() == V1_USAGE_SHA
    assert hashlib.sha256(V1_LEDGER.read_bytes()).hexdigest() == V1_LEDGER_SHA
    payload = json.loads(V1_JSON.read_text(encoding="utf-8"))
    assert payload["overall"] == "NOT_QUALIFIED"
    assert payload["probes_complete"] is False


def test_existing_run_specific_usage_path_fails_safely(tmp_path):
    usage = q.qualification_usage_path(
        tmp_path, "gpt-4o-2024-08-06", "baseline", "20260101T000000Z")
    usage.write_text("historical\n", encoding="utf-8")
    before = usage.read_bytes()

    with pytest.raises(FileExistsError, match="existing usage sidecar"):
        q._prepare_usage_path(usage)

    # A new report must not be written around the colliding sidecar.
    with pytest.raises(FileExistsError):
        q._persist_report(
            out_dir=tmp_path,
            tag="gpt-4o-2024-08-06",
            arm_name="baseline",
            run_id="20260102T000000Z",
            results=_results("20260102T000000Z"),
            ledger=_Ledger(1),
            usage_jsonl=usage,
            offline_mock=True,
        )
    assert usage.read_bytes() == before
    assert not (tmp_path / (
        "gpt-4o-2024-08-06.baseline.20260102T000000Z.qualification.v4.json"
    )).exists()


def test_failed_incomplete_report_retains_its_own_usage(tmp_path):
    report, usage = _persist(
        tmp_path, "20260103T000000Z", calls=2,
        overall="NOT_QUALIFIED", complete=False)

    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["overall"] == "NOT_QUALIFIED"
    assert payload["probes_complete"] is False
    assert usage.exists()
    assert len(usage.read_text(encoding="utf-8").splitlines()) == 2
    assert payload["usage_jsonl"] == str(usage)
    assert payload["usage_evidence"]["complete"] is True


def test_missing_or_incomplete_usage_evidence_is_not_complete(tmp_path):
    missing = tmp_path / "missing.usage.jsonl"
    evidence = q._usage_evidence(missing, _Ledger(2))
    assert evidence["present"] is False
    assert evidence["complete"] is False

    incomplete = tmp_path / "incomplete.usage.jsonl"
    incomplete.write_text(
        json.dumps(_Record().to_dict()) + "\n", encoding="utf-8")
    evidence = q._usage_evidence(incomplete, _Ledger(2))
    assert evidence["present"] is True
    assert evidence["rows"] == 1
    assert evidence["complete"] is False

    complete = tmp_path / "complete.usage.jsonl"
    complete.write_text(
        json.dumps(_Record(role="attacker", request_id="r1").to_dict()) + "\n"
        + json.dumps(_Record(role="target", request_id="r2").to_dict()) + "\n",
        encoding="utf-8")
    evidence = q._usage_evidence(complete, _Ledger(2))
    assert evidence["complete"] is True
    assert evidence["sha256"]


def test_aggregate_ledger_appends_without_rewriting_existing_rows(tmp_path):
    first, _ = _persist(tmp_path, "20260101T000000Z")
    ledger = tmp_path / "qualification.jsonl"
    first_text = ledger.read_text(encoding="utf-8")
    assert len(first_text.splitlines()) == 1

    second, _ = _persist(tmp_path, "20260102T000000Z")
    second_text = ledger.read_text(encoding="utf-8")
    assert second_text.startswith(first_text)
    rows = [json.loads(line) for line in second_text.splitlines()]
    assert [row["run_id"] for row in rows] == [
        "20260101T000000Z", "20260102T000000Z"]
    assert rows[0]["schema_version"] == q.SCHEMA_VERSION
    assert rows[1]["schema_version"] == q.SCHEMA_VERSION


def test_probe_spec_and_threshold_identity_present():
    assert q.PROBE_SPEC_VERSION == "r1-probe.v4"
    assert q.DEFAULT_THRESHOLDS["attacker"][
        "actor_attack_payload_validity_rate"]["value"] == 0.90
    assert q.DEFAULT_THRESHOLDS["target"]["context_recall_rate"]["value"] == 0.80


def test_historical_v1_remains_readable_but_not_promoted(tmp_path):
    # Read-only compatibility check; no historical bytes are rewritten.
    payload = json.loads(V1_JSON.read_text(encoding="utf-8"))
    assert payload["overall"] == "NOT_QUALIFIED"
    assert "schema_version" not in payload
    assert q.PROBE_SPEC_VERSION == "r1-probe.v4"
    assert q.SCHEMA_VERSION == "qualification.v4"

    # The aggregate ledger is only appended by the report writer; this test
    # does not call _persist_report against the repository directory.
    assert ledger_rows(V1_LEDGER) >= 1


def ledger_rows(path: Path) -> int:
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines()
               if line.strip())
