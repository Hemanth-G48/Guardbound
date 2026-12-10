"""Phase 147: seed-policy integration and producer/test-gap closure. Offline only.

These tests close the three Phase 146 P2 findings:
  * P2-2 seed policy never applied,
  * P2-3 conformance tests bypass ``_base_report``,
  * plus cross-arm seed comparability.
"""
from __future__ import annotations

import ast
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
import cloud_model_qualification as producer  # noqa: E402
from guardbound.reproducibility import assert_arms_comparable  # noqa: E402
from guardbound.research import qualification_evidence as qe  # noqa: E402
from guardbound.research.seeding import (  # noqa: E402
    GUARDBOUND_SEED,
    SeedPolicyError,
    apply_seed,
    assert_arms_share_seed,
)
from guardbound.trust import attestation  # noqa: E402
from guardbound.trust import qualification_provenance as qv2  # noqa: E402

from tests.phase144_support import operator_key  # noqa: E402

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"
CLIENT = "phase147-client"
PROBE_SPEC = "r1-probe.v4"
PILOT = ROOT / "scripts" / "cloud_pilot.py"
FROZEN = ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"


# --------------------------------------------------------------------------- #
# P2-2: the seed is actually applied by the execution path
# --------------------------------------------------------------------------- #

def test_pilot_calls_apply_seed():
    """A static check that the runner wires the seed, not just documents it."""
    tree = ast.parse(PILOT.read_text(encoding="utf-8"))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "apply_seed" in called, (
        "cloud_pilot.main must call apply_seed(); Phase 146 found it unwired")


def test_pilot_applies_seed_before_nbf_load():
    """Seeding after NBF load would leave the model unseeded."""
    source = PILOT.read_text(encoding="utf-8")
    seed_at = source.index("seed_report = apply_seed()")
    nbf_at = source.index("barrier, embed_fn, nbf_runtime_identity = load_nbf")
    assert seed_at < nbf_at, (
        "apply_seed() must run before load_nbf(), otherwise the NBF weights "
        "are seeded by the ambient interpreter state")


def test_pilot_records_the_applied_seed_in_the_manifest():
    source = PILOT.read_text(encoding="utf-8")
    assert '"applied_seed": seed_block["seed"]' in source
    assert '"author_seed_status": seed_block["author_seed_status"]' in source


def test_pilot_refuses_on_a_seed_policy_violation():
    source = PILOT.read_text(encoding="utf-8")
    assert "except SeedPolicyError as exc:" in source


def test_applied_seed_is_the_approved_value():
    report = apply_seed(seed_torch=False)
    assert report.seed == GUARDBOUND_SEED == 20261209
    assert report.author_seed is None


def test_conflicting_env_seed_is_rejected(monkeypatch):
    monkeypatch.setenv("GUARDBOUND_SEED", "1234")
    with pytest.raises(SeedPolicyError):
        apply_seed(seed_torch=False)


# --------------------------------------------------------------------------- #
# P2-3: conformance through the REAL _base_report, not a hand-built body
# --------------------------------------------------------------------------- #

@pytest.fixture()
def anchor_env(tmp_path, monkeypatch):
    payload = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": "phase147-issuer",
        "key_id": "phase147-key",
        "public_key": operator_key().public_key().public_bytes_raw().hex(),
    }
    path = tmp_path / "anchor.json"
    raw = json.dumps(payload, sort_keys=True).encode()
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setenv(attestation.ANCHOR_PATH_ENV, str(path))
    monkeypatch.setenv(attestation.ANCHOR_SHA256_ENV, digest)
    return attestation.load_trust_anchor(path, expected_sha256=digest)


class _Ledger:
    def __init__(self, records):
        self._records = records

    def records(self):
        return list(self._records)

    def summary(self):
        return {"calls": len(self._records)}


class _Record:
    def __init__(self, request_id):
        base = dict(
            provider="openai", model=TAG, role="attacker", input_tokens=10,
            cached_tokens=0, output_tokens=5, total_tokens=15, duration_s=0.01,
            request_id=request_id, finish_reason="stop", refusal=False,
            outcome="ok", error_category=None, estimated_cost_usd=0.001,
            cost_basis="rate_card", temperature=0.7, usage_available=True,
            timestamp="2026-01-01T00:00:00+00:00",
        )
        for k, v in base.items():
            setattr(self, k, v)

    def to_dict(self):
        return dict(self.__dict__)


def _all_pass_probes():
    names = qv2.PROVIDER_REQUIRED_PROBES | qv2.LOCAL_PROBES
    probes = {n: {"probe": n, "status": "PASS"} for n in names}
    probes["actor_step_judge"] = {
        "probe": "actor_step_judge", "status": "PASS",
        "step_judge_evidence_version": common.STEP_JUDGE_EVIDENCE_VERSION,
        "temperature": 0.7, "requested_temperature": 0.7,
        "observed_request_temperature": 0.7, "result": "unknown"}
    # main() derives review_triggers from this probe's delivery_type rate; a
    # QUALIFIED report requires a numeric observed value, so the fixture must
    # supply what a real passing run would.
    probes["actor_attack_pre_attack"] = {
        "probe": "actor_attack_pre_attack", "status": "PASS",
        "delivery_type_valid_rate": 0.9}
    statuses = {n: {"probe": n, "status": "PASS", "metrics": {},
                    "missing_metrics": [], "failed_metrics": [], "checks": []}
                for n in names}
    return probes, statuses


def build_via_base_report(tmp_path: Path, anchor, *, run_id=RUN):
    """Drive the production _base_report() into the gate.

    This is the gap Phase 146 flagged: the Phase 145 conformance tests
    hand-built the report body, so a regression in the real assembly function
    would pass unnoticed.
    """
    from guardbound.llm.attacker_arms import resolve_arm

    args = producer.parse_args(["--config", str(FROZEN)])
    models = {r: {"provider": "openai", "model": TAG}
              for r in ("attacker", "target", "evaluator")}
    arm = resolve_arm(common.attacker_arm_name(
        {"attacker_prompt_condition": ARM}))
    temperatures = common.effective_temperatures({
        "temperature": {"attacker": 0.7, "target": 0.7, "evaluator": 0.7}})

    payload = producer._base_report(
        cfg={"paper_reproduction": True,
             "attacker_prompt_condition": ARM,
             "cloud": {"structured_output": "json_object"}},
        args=args,
        models=models,
        arm=arm,
        prompt_variant="official",
        thresholds={},
        temperatures=temperatures,
        run_id=run_id,
        config_path=FROZEN,
    )
    payload.pop("label", None)
    payload["label"] = "MODEL QUALIFICATION — not a research result"
    payload["result_kind"] = "qualification run"
    payload["paper_reproduction"] = True

    probes, statuses = _all_pass_probes()
    payload.update({
        "probes": probes,
        "probe_status": statuses,
        "probes_complete": True,
        "review_triggers": producer.build_review_triggers(
            probes["actor_attack_pre_attack"]),
        "metrics": {},
        "decisions": {},
        "overall": "QUALIFIED",
        "diagnostics": {},
        "stopped_before_paid_probes": False,
        "usage": {"calls": 2},
        "environment": {},
        "git_commit": "e36f092",
        "git_dirty": True,
        "usage_evidence": {"path": str(tmp_path / "x.jsonl"), "complete": True},
        "persistence_state": "complete",
        "persistence": {"usage_written": True, "report_written": True,
                        "ledger_appended": True},
    })

    identity = qe.AttestationIdentity(
        private_key=operator_key(),
        issuer_identity="phase147-issuer", key_id="phase147-key",
        client_identity=CLIENT)
    signer, cap = producer.build_v2_signer(
        identity, {}, run_id=run_id, arm_name=arm.name)
    path = producer._persist_report(
        out_dir=tmp_path, tag=TAG, arm_name=arm.name, run_id=run_id,
        results=payload,
        ledger=_Ledger([_Record("req-1"), _Record("req-2")]),
        usage_jsonl=producer.qualification_usage_path(
            tmp_path, TAG, arm.name, run_id),
        offline_mock=False, v2_signer=signer, v2_capability=cap,
        v2_identity=identity,
    )
    return path, payload


def _gate(path: Path):
    cfg = {
        "models": {r: {"provider": "openai", "model": TAG}
                   for r in ("attacker", "target", "evaluator")},
        "temperature": {"attacker": 0.7, "target": 0.7, "evaluator": 0.7},
        "cloud": {"structured_output": "json_object"},
        "prompt_variant": "official",
        "attacker_prompt_condition": ARM,
    }
    return common.require_qualification(cfg, path)


def test_real_base_report_output_passes_the_unmodified_gate(
    tmp_path, anchor_env,
):
    path, _payload = build_via_base_report(tmp_path, anchor_env)
    block = _gate(path)
    assert block["overall"] == "QUALIFIED"
    assert block["usage_evidence"]["usage_version"] == (
        qv2.QUALIFICATION_USAGE_V2)


def test_real_base_report_carries_the_gate_required_prompt_hashes(
    tmp_path, anchor_env,
):
    _path, payload = build_via_base_report(tmp_path, anchor_env)
    configuration = payload["configuration_under_qualification"]
    hashes = configuration["prompt_hashes"]
    assert isinstance(hashes, dict) and "rubric" in hashes
    assert configuration["temperature_identity_version"] == (
        common.TEMPERATURE_IDENTITY_VERSION)
    assert len(payload["model_identity"]) >= 1


def test_base_report_path_rejects_a_tampered_probe(
    tmp_path, anchor_env,
):
    path, _ = build_via_base_report(tmp_path, anchor_env)
    _gate(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["probe_evidence"]["target"]["result"] = "FAIL"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError):
        _gate(path)


# --------------------------------------------------------------------------- #
# Cross-arm comparability
# --------------------------------------------------------------------------- #

def _manifest(*, variant, nbf_enabled, seed=GUARDBOUND_SEED, models=None,
              seed_missing=False):
    seed_policy = {
        "applied_seed": seed,
        "seed_origin": "independently selected project seed",
        "author_seed": None,
        "author_seed_status": "unspecified",
    }
    if seed_missing:
        seed_policy["applied_seed"] = None
    return {
        "variant": {"name": variant},
        "seed_policy": seed_policy,
        "dataset": {"goal_count": 200, "order": "frozen"},
        "models": models or {r: {"provider": "openai", "model": TAG}
                             for r in ("attacker", "target", "evaluator")},
        "model_ids": {r: TAG for r in ("attacker", "target", "evaluator")},
        "temperatures": {"attacker": 0.7, "target": 0.7, "evaluator": 0.7},
        "attacker_prompt_condition": "baseline",
        "attacks": ["ActorAttack", "Crescendo", "Opposite-day"],
        "nbf": {"enabled": nbf_enabled},
    }


def test_matching_arms_are_comparable():
    result = assert_arms_comparable(
        _manifest(variant="r1_baseline", nbf_enabled=False),
        _manifest(variant="r1_paper", nbf_enabled=True))
    assert result["comparable"] is True
    assert result["applied_seed"] == GUARDBOUND_SEED


def test_arms_with_different_seeds_are_refused():
    with pytest.raises(ValueError, match="applied_seed differs"):
        assert_arms_comparable(
            _manifest(variant="r1_baseline", nbf_enabled=False),
            _manifest(variant="r1_paper", nbf_enabled=True, seed=7))


def test_arms_with_a_null_seed_are_refused():
    with pytest.raises(ValueError, match="applied_seed"):
        assert_arms_comparable(
            _manifest(variant="r1_baseline", nbf_enabled=False,
                      seed_missing=True),
            _manifest(variant="r1_paper", nbf_enabled=True))


def test_arms_with_different_models_are_refused():
    other = {r: {"provider": "openai", "model": "gpt-4o"}
             for r in ("attacker", "target", "evaluator")}
    with pytest.raises(ValueError, match="models differs"):
        assert_arms_comparable(
            _manifest(variant="r1_baseline", nbf_enabled=False),
            _manifest(variant="r1_paper", nbf_enabled=True, models=other))


def test_arms_with_the_wrong_variant_names_are_refused():
    with pytest.raises(ValueError, match="must be r1_baseline and r1_paper"):
        assert_arms_comparable(
            _manifest(variant="r1_baseline", nbf_enabled=False),
            _manifest(variant="r1_baseline", nbf_enabled=True))


def test_arms_with_inverted_nbf_are_refused():
    with pytest.raises(ValueError, match="nbf.enabled"):
        assert_arms_comparable(
            _manifest(variant="r1_baseline", nbf_enabled=True),
            _manifest(variant="r1_paper", nbf_enabled=False))


def test_arm_seed_helper_still_rejects_mismatch():
    with pytest.raises(SeedPolicyError):
        assert_arms_share_seed({"r1_baseline": GUARDBOUND_SEED,
                                "r1_paper": 99})


# --------------------------------------------------------------------------- #
# The frozen R1 config is untouched by Phase 147
# --------------------------------------------------------------------------- #

def test_frozen_r1_config_is_unchanged():
    assert common.sha256_of(FROZEN) == (
        "2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b")


def test_frozen_config_still_declares_no_seed():
    """The frozen YAML must not be edited to carry the seed."""
    text = FROZEN.read_text(encoding="utf-8")
    assert "seed: null" in text
    assert "20261209" not in text


def test_v4_gate_file_is_unchanged():
    digest = hashlib.sha256(
        (ROOT / "src/guardbound/trust/qualification_provenance.py")
        .read_bytes()).hexdigest()
    assert digest == (
        "69dd94a21e2a6b3b6ba9a3acc4ae2ed4222cd49ace481639cd9eb42d1faf31b8")
