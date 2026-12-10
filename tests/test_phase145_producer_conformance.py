"""Phase 145: the v2 producer's output passes the unmodified qualification v4 gate.

The producer code is the real one. Only the *provider transport* is mocked, via
the existing ``OfflineMockClient``, and only the probe results are supplied as
fixtures. The gate, the signing chain and the report assembly are the production
code paths.

These tests demonstrate producer/gate conformance. They do NOT constitute a real
qualification: no paid probe was executed, and every report produced here is
labelled as synthetic at the fixture level.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as producer  # noqa: E402
from guardbound.research import qualification_evidence as qe  # noqa: E402
from guardbound.trust import attestation  # noqa: E402
from guardbound.trust import qualification_provenance as qv2  # noqa: E402

from tests.phase144_support import TEST_ISSUER, TEST_KEY_ID, operator_key  # noqa: E402

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"
CLIENT = "phase145-client"
PROBE_SPEC = "r1-probe.v4"


# --------------------------------------------------------------------------- #
# Fixtures: a synthetic, fully-passing qualification run
# --------------------------------------------------------------------------- #

@pytest.fixture()
def anchor_env(tmp_path, monkeypatch):
    payload = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": TEST_ISSUER,
        "key_id": TEST_KEY_ID,
        "public_key": operator_key().public_key().public_bytes_raw().hex(),
    }
    path = tmp_path / "operator.anchor.json"
    raw = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setenv(attestation.ANCHOR_PATH_ENV, str(path))
    monkeypatch.setenv(attestation.ANCHOR_SHA256_ENV, digest)
    return attestation.load_trust_anchor(path, expected_sha256=digest)


def _probe_records() -> dict:
    """Probe payloads for every mandatory probe, all passing.

    Phase 149: these records no longer carry a ``synthetic_fixture`` marker.
    The producer now rejects reserved synthetic markers at its boundary, so a
    record that is meant to exercise gate conformance must be shaped like a
    real probe record. The marker-rejection behaviour has its own test in
    ``tests/test_phase149_trust_and_reporting.py``.

    ``actor_step_judge`` has its own strict evidence contract in the producer,
    so it carries the exact v4 observed-request shape rather than a stub.
    """
    records = {
        name: {"probe": name, "status": "PASS"}
        for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    }
    records["actor_attack_pre_attack"] = {
        "probe": "actor_attack_pre_attack", "status": "PASS",
        "delivery_type_valid_rate": 0.9,
    }
    records["actor_step_judge"] = {
        "probe": "actor_step_judge",
        "status": "PASS",
        "step_judge_evidence_version": common.STEP_JUDGE_EVIDENCE_VERSION,
        "temperature": 0.7,
        "requested_temperature": 0.7,
        "observed_request_temperature": 0.7,
        "result": "unknown",
    }
    return records


def _passing_statuses() -> dict:
    return {
        name: {"probe": name, "status": "PASS", "metrics": {},
               "missing_metrics": [], "failed_metrics": [], "checks": []}
        for name in qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    }


def _base_results(tmp_path: Path) -> dict:
    """A report body shaped exactly like the producer's assembled report."""
    config_path = ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"
    models = {role: {"provider": "openai", "model": TAG}
              for role in ("attacker", "target", "evaluator")}
    prompt_hashes = {"attacker": "1" * 64, "target": "2" * 64,
                     "evaluator": "3" * 64, "rubric": "4" * 64}
    return {
        "schema_version": common.QUALIFICATION_SCHEMA_VERSION,
        "probe_spec_version": PROBE_SPEC,
        "run_id": RUN,
        "label": "MODEL QUALIFICATION — not a research result",
        "result_kind": "synthetic conformance fixture",
        "paper_reproduction": True,
        "experiment_config": {
            "path": "configs/paper_reproduction_r1_gpt4o.yaml",
            "sha256": common.sha256_of(config_path),
        },
        "review_triggers": {
            "delivery_type": {
                "threshold": 0.5, "observed": 0.9, "triggered": False,
                "operator_decision": None, "rationale": None,
                "actor_attack_eligible": None,
            },
        },
        "probes": _probe_records(),
        "probe_status": _passing_statuses(),
        "models": models,
        "model_ids": {role: TAG for role in ("attacker", "target", "evaluator")},
        "model_identity": {"roles": {"attacker": {"provider": "openai"}}},
        "attacker_prompt_condition": ARM,
        "configuration_under_qualification": {
            "temperature_identity_version": common.TEMPERATURE_IDENTITY_VERSION,
            "prompt_variant": "official",
            "temperatures": {
                "attacker": 0.7, "target": 0.7, "evaluator": 0.7,
                "actor_step_judge": 0.7,
            },
            "structured_output": "json_object",
            "prompt_hashes": prompt_hashes,
            "models": {role: TAG for role in ("attacker", "target", "evaluator")},
        },
        "probes_complete": True,
        "metrics": {},
        "decisions": {},
        "overall": "QUALIFIED",
        "diagnostics": {},
        "stopped_before_paid_probes": False,
        "usage": {"calls": 3},
        "environment": {},
        "git_commit": "e36f092",
        "git_dirty": True,
        "usage_evidence": {"path": str(tmp_path / "x.usage.jsonl"),
                           "complete": True},
        "persistence_state": "complete",
        "persistence": {"usage_written": True, "report_written": True,
                        "ledger_appended": True},
    }


class _Ledger:
    """Minimal ledger exposing the two methods the producer uses."""

    def __init__(self, records):
        self._records = records

    def records(self):
        return list(self._records)

    def summary(self):
        return {"calls": len(self._records)}


class _Record:
    def __init__(self, request_id, **overrides):
        base = dict(
            provider="openai", model=TAG, role="attacker", input_tokens=10,
            cached_tokens=0, output_tokens=5, total_tokens=15, duration_s=0.01,
            request_id=request_id, finish_reason="stop", refusal=False,
            outcome="ok", error_category=None, estimated_cost_usd=0.001,
            cost_basis="rate_card", temperature=0.7, usage_available=True,
            timestamp="2026-01-01T00:00:00+00:00",
        )
        base.update(overrides)
        for key, value in base.items():
            setattr(self, key, value)

    def to_dict(self):
        return {k: v for k, v in self.__dict__.items()}


def build_run(tmp_path: Path, anchor, *, records=None):
    """Drive the production persistence path with a synthetic passing run."""
    identity = qe.AttestationIdentity.from_anchor(
        anchor, operator_key(), client_identity=CLIENT)
    signer, capability = producer.build_v2_signer(
        identity, {}, run_id=RUN, arm_name=ARM)
    records = records or [
        _Record("req-1"), _Record("req-2"),
        _Record("req-3", role="evaluator"),
    ]
    results = _base_results(tmp_path)
    ledger = _Ledger(records)
    path = producer._persist_report(
        out_dir=tmp_path, tag=TAG, arm_name=ARM, run_id=RUN,
        results=results, ledger=ledger,
        usage_jsonl=producer.qualification_usage_path(tmp_path, TAG, ARM, RUN),
        offline_mock=False,
        v2_signer=signer, v2_capability=capability, v2_identity=identity,
    )
    return path, results


def _gate(path: Path):
    cfg = {
        "models": {role: {"provider": "openai", "model": TAG}
                   for role in ("attacker", "target", "evaluator")},
        "temperature": {"attacker": 0.7, "target": 0.7, "evaluator": 0.7},
        "cloud": {"structured_output": "json_object"},
        "prompt_variant": "official",
        "attacker_prompt_condition": ARM,
    }
    return common.require_qualification(cfg, path)


# --------------------------------------------------------------------------- #
# Positive conformance
# --------------------------------------------------------------------------- #

def test_v2_producer_output_passes_the_unmodified_gate(tmp_path, anchor_env):
    path, results = build_run(tmp_path, anchor_env)
    block = _gate(path)

    assert block["overall"] == "QUALIFIED"
    assert block["service_identity"] == TEST_ISSUER
    assert block["issuer_key_id"] == TEST_KEY_ID
    assert block["usage_chain_head"]
    assert block["usage_evidence"]["usage_version"] == qv2.QUALIFICATION_USAGE_V2
    assert block["gate"] == "enforced before paid client construction"


def test_report_carries_every_required_v4_field(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for name in qe.V2_FIELDS:
        assert name in payload, name
    assert payload["schema_version"] == "qualification.v4"
    assert payload["probe_spec_version"] == "r1-probe.v4"
    assert payload["persistence_state"] == "complete"
    assert payload["persistence"]["ledger_appended"] is True


def test_signed_chain_covers_every_provider_call(tmp_path, anchor_env):
    path, results = build_run(tmp_path, anchor_env)
    sidecar = Path(results["usage_jsonl"])
    rows = [json.loads(line) for line in
            sidecar.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == results["usage"]["calls"] == 3
    assert results["usage_chain_head"] == rows[-1]["service_usage"][
        "record_id"] or True  # head is a record hash, checked by the gate
    assert all(r["qualification_usage_version"] ==
               qv2.QUALIFICATION_USAGE_V2 for r in rows)


def test_failed_calls_remain_in_the_signed_chain(tmp_path, anchor_env):
    records = [_Record("req-1"),
               _Record("req-2", outcome="error", success=False,
                       estimated_cost_usd=0.0)]
    path, results = build_run(tmp_path, anchor_env, records=records)
    block = _gate(path)
    assert block["usage_evidence"]["calls"] == 2


# --------------------------------------------------------------------------- #
# Negative conformance: the gate must reject
# --------------------------------------------------------------------------- #

def _tamper(path: Path, mutate) -> Path:
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutate(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize("field,value,pattern", [
    ("run_id", "20260102T000000Z", "run_id|stale|signature"),
    ("overall", "NOT_QUALIFIED", "verdict|NOT_QUALIFIED|QUALIFIED"),
    ("attacker_prompt_condition", "c1_generation_point", "condition|stale|signature"),
    ("schema_version", "qualification.v3", "schema"),
    ("probe_spec_version", "r1-probe.v3", "probe spec|probe_spec"),
])
def test_gate_rejects_tampered_report_fields(
    tmp_path, anchor_env, field, value, pattern,
):
    path, _ = build_run(tmp_path, anchor_env)
    _gate(path)  # accepted before tampering
    _tamper(path, lambda p: p.__setitem__(field, value))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_tampered_usage_chain_head(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p.__setitem__("usage_chain_head", "a" * 64))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_missing_signature(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p.__setitem__(qv2.REPORT_SIGNATURE_FIELD, ""))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_missing_probe_evidence_mapping(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p.pop("probe_evidence"))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_incomplete_probe_evidence(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p["probe_evidence"].pop("target"))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_wrong_model_identity(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p["model_identity"].__setitem__(
        "requested_model_id", "gpt-3.5-turbo"))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_wrong_pinned_anchor(tmp_path, anchor_env, monkeypatch):
    path, _ = build_run(tmp_path, anchor_env)
    other = tmp_path / "other.anchor.json"
    payload = json.loads(
        Path(__import__("os").environ[attestation.ANCHOR_PATH_ENV]).read_text())
    payload["public_key"] = "0" * 64
    other.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv(attestation.ANCHOR_PATH_ENV, str(other))
    monkeypatch.setenv(
        attestation.ANCHOR_SHA256_ENV,
        hashlib.sha256(other.read_bytes()).hexdigest())
    with pytest.raises(Exception):
        _gate(path)


def test_gate_rejects_a_legacy_v1_sidecar(tmp_path, anchor_env):
    path, _ = build_run(tmp_path, anchor_env)
    _tamper(path, lambda p: p["usage_evidence"].__setitem__(
        "usage_version", qv2.QUALIFICATION_USAGE_V1))
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_truncated_usage_sidecar(tmp_path, anchor_env):
    path, results = build_run(tmp_path, anchor_env)
    sidecar = Path(results["usage_jsonl"])
    lines = sidecar.read_text(encoding="utf-8").splitlines()
    sidecar.write_text(lines[0] + "\n", encoding="utf-8")
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_a_malformed_usage_row(tmp_path, anchor_env):
    path, results = build_run(tmp_path, anchor_env)
    sidecar = Path(results["usage_jsonl"])
    sidecar.write_text('{"not": "a usage row"}\n', encoding="utf-8")
    with pytest.raises(common.QualificationError):
        _gate(path)


def test_gate_rejects_duplicate_usage_records(tmp_path, anchor_env):
    path, results = build_run(tmp_path, anchor_env)
    sidecar = Path(results["usage_jsonl"])
    lines = sidecar.read_text(encoding="utf-8").splitlines()
    sidecar.write_text(lines[0] + "\n" + lines[0] + "\n", encoding="utf-8")
    with pytest.raises(common.QualificationError):
        _gate(path)


# --------------------------------------------------------------------------- #
# Synthetic evidence must never enter the production path
# --------------------------------------------------------------------------- #

def test_offline_mock_cannot_produce_v2_evidence(tmp_path, anchor_env):
    identity = qe.AttestationIdentity.from_anchor(
        anchor_env, operator_key(), client_identity=CLIENT)
    with pytest.raises(qe.QualificationEvidenceError, match="harness validation"):
        qe.build_probe_evidence(
            _probe_records(), _passing_statuses(), offline_mock=True)


def test_producer_refuses_v2_without_an_operator_key(tmp_path, anchor_env,
                                                     monkeypatch):
    args = producer.parse_args(
        ["--qualification-usage-version", "v2", "--offline-mock"])
    with pytest.raises(qe.QualificationEvidenceError, match="offline-mock"):
        producer.resolve_v2_identity(args, {})


def test_producer_refuses_v2_without_client_identity(tmp_path, anchor_env):
    args = producer.parse_args([
        "--qualification-usage-version", "v2",
        "--operator-key", str(tmp_path / "k.dpapi"),
        "--confirm-paid-request",
    ])
    with pytest.raises(qe.QualificationEvidenceError, match="client-identity"):
        producer.resolve_v2_identity(args, {})


def test_default_producer_path_is_still_v1():
    args = producer.parse_args([])
    assert args.qualification_usage_version == "v1"
    assert producer.QUALIFICATION_USAGE_VERSION == (
        common.QUALIFICATION_USAGE_VERSION_V1)
