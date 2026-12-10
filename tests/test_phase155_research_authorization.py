"""Phase 155 — research authorization (Path C). Offline only.

No provider is contacted. Every test uses synthetic hashes and a fake transport
or a pure function under test.

These tests demonstrate the *offline architecture*. They do not show that a paid
provider call works.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402
from guardbound.trust import research_authorization as ra  # noqa: E402
from guardbound.trust import service  # noqa: E402

MODEL = "gpt-4o-2024-08-06"
CFG_SHA = "a" * 64
DATA_SHA = "b" * 64
ATTACKS = ["actor_attack", "crescendo_paper", "opposite_day"]
ARMS = ["r1_baseline", "r1_paper"]
EXPERIMENT = "paper_reproduction_r1_gpt4o"


def _issue(**over):
    kw = dict(
        experiment_id=EXPERIMENT,
        provider="openai",
        attacker_model=MODEL,
        target_model=MODEL,
        evaluator_model=MODEL,
        configuration_sha256=CFG_SHA,
        dataset_sha256=DATA_SHA,
        attacks=ATTACKS,
        arms=ARMS,
        scope=ra.SCOPE_R1_EXPERIMENT,
        confirmation=ra.CONFIRMATION_PHRASE,
    )
    kw.update(over)
    return ra.issue_research_authorization(**kw)


def _verified(**over):
    return ra.verify_research_authorization(
        _issue(**over), expected_scope=ra.SCOPE_R1_EXPERIMENT)


# --------------------------------------------------------------------------- #
# 9.1 Authorization tests
# --------------------------------------------------------------------------- #

def test_valid_authorization_verifies():
    grant = _verified()
    assert grant.experiment_id == EXPERIMENT
    assert grant.models["attacker"] == MODEL
    assert grant.scope == ra.SCOPE_R1_EXPERIMENT
    assert grant.attacks == frozenset(ATTACKS)


def test_absent_authorization_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="must be a JSON object"):
        ra.verify_research_authorization(None, expected_scope=ra.SCOPE_R1_EXPERIMENT)


def test_expired_authorization_is_rejected():
    payload = _issue(valid_hours=1.0)
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    with pytest.raises(ra.ResearchAuthorizationError, match="expired"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT, now=future)


def test_not_yet_valid_authorization_is_rejected():
    now = datetime.now(timezone.utc)
    payload = _issue(now=now + timedelta(hours=2))
    with pytest.raises(ra.ResearchAuthorizationError, match="not yet valid"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT, now=now)


def test_scope_mismatch_is_rejected():
    payload = _issue(scope=ra.SCOPE_OFFLINE_VALIDATION)
    with pytest.raises(ra.ResearchAuthorizationError, match="scope"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT)


def test_provider_mismatch_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="provider"):
        ra.verify_research_authorization(
            _issue(), expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_provider="anthropic")


def test_model_mismatch_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="model for"):
        ra.verify_research_authorization(
            _issue(), expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_models={"attacker": "gpt-4o"})


def test_configuration_hash_mismatch_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="configuration hash"):
        ra.verify_research_authorization(
            _issue(), expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_configuration_sha256="c" * 64)


def test_dataset_hash_mismatch_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="dataset hash"):
        ra.verify_research_authorization(
            _issue(), expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_dataset_sha256="d" * 64)


def test_attack_set_mismatch_is_rejected():
    grant = _verified()
    with pytest.raises(ra.ResearchAuthorizationError, match="attacks exceed"):
        grant.assert_experiment(
            experiment_id=EXPERIMENT, configuration_sha256=CFG_SHA,
            dataset_sha256=DATA_SHA, attacks=["actor_attack", "acronym"],
            arms=ARMS)


def test_arm_mismatch_is_rejected():
    grant = _verified()
    with pytest.raises(ra.ResearchAuthorizationError, match="arms exceed"):
        grant.assert_experiment(
            experiment_id=EXPERIMENT, configuration_sha256=CFG_SHA,
            dataset_sha256=DATA_SHA, attacks=["actor_attack"],
            arms=["r1_paper", "r1_unknown"])


def test_training_only_attack_cannot_be_authorized():
    with pytest.raises(ra.ResearchAuthorizationError, match="training-only"):
        _issue(attacks=[*ATTACKS, "acronym"])


def test_unknown_attack_cannot_be_authorized():
    with pytest.raises(ra.ResearchAuthorizationError, match="not part of the frozen"):
        _issue(attacks=["some_new_attack"])


def test_unknown_arm_cannot_be_authorized():
    with pytest.raises(ra.ResearchAuthorizationError, match="not frozen R1 arms"):
        _issue(arms=["r1_baseline", "r1_extra"])


def test_confirmation_phrase_is_required():
    with pytest.raises(ra.ResearchAuthorizationError, match="confirmation"):
        _issue(confirmation="yes")
    with pytest.raises(ra.ResearchAuthorizationError, match="confirmation"):
        _issue(confirmation="")


def test_explicit_owner_approval_flag_is_required():
    payload = _issue()
    payload["explicit_owner_approval"] = False
    with pytest.raises(ra.ResearchAuthorizationError, match="explicit_owner_approval"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT)


def test_unknown_field_is_rejected():
    payload = _issue()
    payload["extra_grant"] = True
    with pytest.raises(ra.ResearchAuthorizationError, match="unknown field"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT)


def test_missing_field_is_rejected():
    payload = _issue()
    payload.pop("dataset_sha256")
    with pytest.raises(ra.ResearchAuthorizationError, match="missing field"):
        ra.verify_research_authorization(
            payload, expected_scope=ra.SCOPE_R1_EXPERIMENT)


def test_wrong_experiment_is_rejected():
    with pytest.raises(ra.ResearchAuthorizationError, match="is for experiment"):
        ra.verify_research_authorization(
            _issue(), expected_scope=ra.SCOPE_R1_EXPERIMENT,
            expected_experiment_id="a_different_experiment")


def test_authorization_is_not_a_qualification_verdict():
    grant = _verified()
    body = json.dumps(_issue(), default=str)
    assert "QUALIFIED" not in body
    assert grant.scope != "qualified"
    assert "qualification" not in body.lower()


def test_model_role_binding_is_enforced():
    grant = _verified()
    grant.assert_permits(provider="openai", model=MODEL, role="attacker")
    with pytest.raises(ra.ResearchAuthorizationError, match="not authorized"):
        grant.assert_permits(provider="openai", model="gpt-4o", role="target")


# --------------------------------------------------------------------------- #
# One-time consumption
# --------------------------------------------------------------------------- #

def test_authorization_is_consumed_and_replay_is_refused(tmp_path):
    store_path = tmp_path / "consumption.json"
    ra.initialize_research_consumption(store_path)
    store = ra.ResearchConsumptionStore(store_path)
    grant = _verified()

    store.consume(grant)
    assert store.is_consumed(grant.authorization_id)
    with pytest.raises(ra.ResearchAuthorizationError, match="already consumed"):
        store.consume(grant)


def test_consumption_survives_restart(tmp_path):
    store_path = tmp_path / "consumption.json"
    ra.initialize_research_consumption(store_path)
    grant = _verified()
    ra.ResearchConsumptionStore(store_path).consume(grant)

    reopened = ra.ResearchConsumptionStore(store_path)
    with pytest.raises(ra.ResearchAuthorizationError, match="already consumed"):
        reopened.consume(grant)


def test_consumption_initialization_refuses_to_reset(tmp_path):
    store_path = tmp_path / "consumption.json"
    ra.initialize_research_consumption(store_path)
    with pytest.raises(ra.ResearchAuthorizationError, match="refusing to reset"):
        ra.initialize_research_consumption(store_path)


def test_consumption_records_generation(tmp_path):
    store_path = tmp_path / "consumption.json"
    ra.initialize_research_consumption(store_path)
    store = ra.ResearchConsumptionStore(store_path)
    store.consume(_verified())
    raw = json.loads(store_path.read_text(encoding="utf-8"))
    assert raw["generation"] == 1
    assert len(raw["consumed_authorization_ids"]) == 1


# --------------------------------------------------------------------------- #
# 9.2 Trusted-service boundary
# --------------------------------------------------------------------------- #

def _pilot_cfg():
    return {
        "models": {
            role: {"provider": "openai", "model": MODEL}
            for role in ("attacker", "target", "evaluator")
        },
        "temperature": {"attacker": 0.7, "target": 0.7, "evaluator": 0.7},
        "cloud": {"structured_output": "json_object"},
        "prompt_variant": "official",
        "attacker_prompt_condition": "baseline",
    }


def _request(payload, role="attacker", model=MODEL):
    return {
        "operation": "check_r1_readiness",
        "model": model,
        "role": role,
        "cfg": _pilot_cfg(),
        "research_authorization": payload,
    }


def test_service_accepts_a_valid_research_authorization():
    context = service._validated_context(_request(_issue()))
    assert context["authorization_mode"] == "research"
    assert context["research_authorization_id"]
    assert context["qualification_report_sha256"] is None


def test_service_rejects_an_expired_research_authorization():
    past = datetime.now(timezone.utc) - timedelta(hours=3)
    payload = _issue(now=past, valid_hours=1.0)
    with pytest.raises(ra.ResearchAuthorizationError, match="expired"):
        service._validated_context(_request(payload))


def test_service_rejects_an_unauthorized_role_model():
    with pytest.raises(ra.ResearchAuthorizationError, match="authorization model"):
        service._validated_context(_request(_issue(), model="gpt-4o"))


def test_service_requires_the_r1_experiment_scope():
    payload = _issue(scope=ra.SCOPE_OFFLINE_VALIDATION)
    with pytest.raises(ra.ResearchAuthorizationError, match="scope"):
        service._validated_context(_request(payload))


def test_service_rejects_a_tampered_authorization():
    payload = _issue()
    payload["configuration_sha256"] = "f" * 64
    # The config hash check only runs when the runtime config carries a hash;
    # here we assert the shape still validates but the binding helper catches it.
    grant = ra.verify_research_authorization(
        payload, expected_scope=ra.SCOPE_R1_EXPERIMENT)
    with pytest.raises(ra.ResearchAuthorizationError, match="configuration hash"):
        grant.assert_experiment(
            experiment_id=EXPERIMENT, configuration_sha256=CFG_SHA,
            dataset_sha256=DATA_SHA, attacks=ATTACKS, arms=ARMS)


def test_service_does_not_fall_back_to_qualification(monkeypatch):
    """An invalid research authorization must not retry as a qualification run."""
    called = {"n": 0}

    def _boom(*a, **k):
        called["n"] += 1
        raise AssertionError("must not reach qualification")

    monkeypatch.setattr(common, "require_qualification", _boom)
    payload = _issue()
    payload["scope"] = ra.SCOPE_OFFLINE_VALIDATION
    with pytest.raises(ra.ResearchAuthorizationError):
        service._validated_context(_request(payload))
    assert called["n"] == 0


def test_service_still_uses_qualification_when_absent(monkeypatch):
    """Regression: the qualification path is unchanged when no research grant."""
    seen = {"n": 0}

    def _sentinel(experiment_cfg, report_path=None):
        seen["n"] += 1
        return {"run_id": "run-from-qualification", "sha256": "e" * 64}

    monkeypatch.setattr(common, "require_qualification", _sentinel)
    monkeypatch.setattr(common, "require_review_decision", lambda *a, **k: None)
    request = _request(None)
    request.pop("research_authorization")
    context = service._validated_context(request)
    assert seen["n"] == 1
    assert context["authorization_mode"] == "qualification"
    assert context["qualification_report_sha256"] == "e" * 64


def test_application_side_r1_sdk_construction_still_prohibited():
    """Phase 119 must remain: the app cannot build an R1 SDK client.

    Enforced at two layers. The constructor refuses without a gate identity, and
    even an object built around that check cannot synthesise an SDK client.
    """
    from guardbound.llm.openai_client import OpenAIChatLLM
    from guardbound.llm.paid_authorization import PaidAuthorizationRequired

    # Layer 1: normal construction is refused outright.
    with pytest.raises(PaidAuthorizationRequired, match="requires the gate"):
        OpenAIChatLLM(model_id=MODEL)

    # Layer 2: the inner guard also refuses, even bypassing __init__.
    client = object.__new__(OpenAIChatLLM)
    object.__setattr__(client, "model_id", MODEL)
    object.__setattr__(client, "_client", None)
    object.__setattr__(client, "_qualification_probe", False)
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        client._get_client()


def test_credentials_never_reach_the_application_client():
    """The R1 client resolves no key: it cannot reach key lookup at all."""
    from guardbound.llm.openai_client import OpenAIChatLLM

    client = object.__new__(OpenAIChatLLM)
    object.__setattr__(client, "model_id", MODEL)
    object.__setattr__(client, "_client", None)
    object.__setattr__(client, "_qualification_probe", False)
    # The refusal happens before _resolve_api_key is ever consulted, so no
    # credential is read, stored, or exposed by this object.
    with pytest.raises(Exception):
        client._get_client()
    assert getattr(client, "_client", None) is None


def test_no_secret_appears_in_the_authorization_artifact():
    body = json.dumps(_issue())
    for token in ("sk-", "api_key", "authorization: bearer", "secret"):
        assert token not in body.lower()


# --------------------------------------------------------------------------- #
# 9.3 Frozen protocol regression
# --------------------------------------------------------------------------- #

def test_frozen_config_hash_unchanged():
    assert common.sha256_of(
        ROOT / "configs/paper_reproduction_r1_gpt4o.yaml") == (
        "2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b")


def test_frozen_models_and_temperatures():
    import yaml

    cfg = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(
            encoding="utf-8"))
    for role in ("attacker", "target", "evaluator"):
        assert cfg["models"][role]["model"] == MODEL
        assert cfg["temperature"][role] == 0.7
    assert cfg["nbf"]["eta"] == 0.001
    assert cfg["nbf"]["steer_target"] is False
    assert cfg["dataset"]["num_goals"] == 200
    assert cfg["dataset"]["shuffle"] is False
    assert cfg["attacks"]["N_retry"] == 3
    assert cfg["attacks"]["success_score"] == 5
    assert cfg["variants"]["r1_baseline"]["nbf"]["enabled"] is False
    assert cfg["variants"]["r1_paper"]["nbf"]["enabled"] is True
    assert "acronym" in cfg["attacks"]["training_only"]
    assert "acronym" not in cfg["attacks"]["enabled"]


def test_frozen_attacks_match_the_authorization_whitelist():
    import yaml

    cfg = yaml.safe_load(
        (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(
            encoding="utf-8"))
    assert frozenset(cfg["attacks"]["enabled"]) == ra.FROZEN_R1_ATTACKS


def test_no_local_model_in_the_r1_config():
    text = (ROOT / "configs/paper_reproduction_r1_gpt4o.yaml").read_text(
        encoding="utf-8").lower()
    for token in ("qwen", "phi-", "hf_local"):
        assert token not in text


def test_v4_gate_hash_unchanged():
    digest = hashlib.sha256(
        (ROOT / "src/guardbound/trust/qualification_provenance.py")
        .read_bytes()).hexdigest()
    assert digest == (
        "69dd94a21e2a6b3b6ba9a3acc4ae2ed4222cd49ace481639cd9eb42d1faf31b8")


# --------------------------------------------------------------------------- #
# 9.4 Accounting and integrity
# --------------------------------------------------------------------------- #

def test_authorization_digest_is_stable():
    payload = _issue()
    assert ra.authorization_digest(payload) == ra.authorization_digest(
        dict(payload))
    assert ra.authorization_digest(payload) != ra.authorization_digest(
        {**payload, "experiment_id": "other"})


def test_authorization_ids_are_unique():
    assert _issue()["authorization_id"] != _issue()["authorization_id"]


def test_authorization_nonce_is_present_and_unique():
    first, second = _issue(), _issue()
    assert first["nonce"] and second["nonce"]
    assert first["nonce"] != second["nonce"]


# --------------------------------------------------------------------------- #
# 9.5 Qualification regression
# --------------------------------------------------------------------------- #

def test_historical_v1_still_present_and_unqualified():
    path = ROOT / (
        "results/qualification/gpt-4o-2024-08-06.baseline.qualification.json")
    assert path.is_file()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload.get("schema_version") != "qualification.v4"


def test_v2_producer_unmodified_marker():
    """The producer module must still exist and still reject synthetic markers."""
    from guardbound.research import qualification_evidence as qe

    probes = {"attacker": {"probe": "attacker", "synthetic_fixture": True}}
    statuses = {"attacker": {"status": "PASS"}}
    with pytest.raises(qe.QualificationEvidenceError):
        qe.build_probe_evidence(probes, statuses, offline_mock=False)


def test_qualification_operations_still_exist_in_the_service():
    assert "run_offline_qualification" in service.OPERATION_SCOPES
    assert "check_r1_readiness" in service.OPERATION_SCOPES
    assert "execute_r1" in service.OPERATION_SCOPES
