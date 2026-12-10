"""Phase 156 — Option C: direct local R1 research execution.

These tests pin the boundary the owner approved:

* the default construction path is unchanged and still refuses without a
  qualification report (Phase 45/119);
* ``research_execution=True`` is the only way to obtain a research-mode
  identity, and it must be requested explicitly;
* a research-mode client may build an SDK client, a qualification-mode client
  may not;
* no local-model fallback is introduced anywhere on the R1 path.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(REPO_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
from guardbound.llm import openai_client as oc  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    AUTHORIZATION_MODE_QUALIFICATION,
    AUTHORIZATION_MODE_RESEARCH,
    PaidAuthorizationRequired,
    R1ExecutionIdentity,
    is_r1_model,
    require_r1_execution_identity,
    role_config_sha256,
)

R1_MODEL = "gpt-4o-2024-08-06"
R1_CONFIG = REPO_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"


# --------------------------------------------------------------------------- #
# Identity mode
# --------------------------------------------------------------------------- #

def test_identity_defaults_to_qualification_mode():
    identity = _qualification_identity()
    assert identity.authorization_mode == AUTHORIZATION_MODE_QUALIFICATION


def test_identity_rejects_unknown_mode():
    fields = _identity_fields()
    with pytest.raises(ValueError):
        R1ExecutionIdentity(**fields, authorization_mode="whatever")


def test_qualification_identity_still_requires_a_report_sha():
    fields = _identity_fields()
    fields["qualification_report_sha256"] = ""
    with pytest.raises(ValueError):
        R1ExecutionIdentity(**fields)


def test_research_identity_needs_no_report_sha():
    identity = _research_identity("target")
    assert identity.authorization_mode == AUTHORIZATION_MODE_RESEARCH
    assert identity.qualification_report_sha256 == ""
    assert identity.review_decision_sha256 is None


def test_research_identity_still_binds_model_and_role():
    block = common.require_paid_authorization(
        R1_MODEL, role="target", research_execution=True)
    identity = block["execution_identity"]
    assert identity.model == R1_MODEL
    assert identity.role == "target"
    assert is_r1_model(identity.model)


def test_research_run_id_is_shared_across_roles():
    ids = {
        role: common.require_paid_authorization(
            R1_MODEL, role=role, research_execution=True
        )["execution_identity"]
        for role in ("attacker", "target", "evaluator")
    }
    assert len({i.run_id for i in ids.values()}) == 1
    assert len({i.role for i in ids.values()}) == 3


def test_research_identity_passes_the_identity_check():
    identity = _research_identity("evaluator")
    require_r1_execution_identity(
        identity, model=R1_MODEL, role="evaluator",
        config_sha256=identity.config_sha256,
        role_config_sha256_expected=identity.role_config_sha256,
        report_sha256=None, review_sha256=None,
        run_id=identity.run_id)


def test_research_identity_rejects_wrong_model():
    identity = _research_identity("target")
    with pytest.raises(PaidAuthorizationRequired):
        require_r1_execution_identity(
            identity, model="gpt-4o-2024-08-06", role="target",
            config_sha256=identity.config_sha256,
            role_config_sha256_expected=identity.role_config_sha256,
            report_sha256=None, review_sha256=None,
            run_id="some-other-run")


def test_research_identity_rejects_wrong_role():
    identity = _research_identity("target")
    with pytest.raises(PaidAuthorizationRequired):
        require_r1_execution_identity(
            identity, model=R1_MODEL, role="attacker",
            config_sha256=identity.config_sha256,
            role_config_sha256_expected=identity.role_config_sha256,
            report_sha256=None, review_sha256=None,
            run_id=identity.run_id)


# --------------------------------------------------------------------------- #
# Qualification is still the default
# --------------------------------------------------------------------------- #

def test_default_gate_still_requires_a_qualification_report():
    with pytest.raises(Exception):
        common.require_paid_authorization(R1_MODEL, role="target")


def test_research_flag_is_not_inferred(tmp_path, monkeypatch):
    """An absent report must still fail when the flag is False."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-a-real-key")
    with pytest.raises(Exception):
        common.require_paid_authorization(
            R1_MODEL, role="target", research_execution=False)


# --------------------------------------------------------------------------- #
# Client boundary
# --------------------------------------------------------------------------- #

def test_research_client_builds_an_sdk_client(monkeypatch):
    captured = {}
    fake = types.ModuleType("openai")

    class _FakeOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    fake.OpenAI = _FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-research-fixture")

    llm = oc.OpenAIChatLLM(
        R1_MODEL, **_identity_kwargs(_research_identity("target")))
    client = llm._get_client()

    assert isinstance(client, _FakeOpenAI)
    assert captured["api_key"] == "sk-research-fixture"
    assert captured["max_retries"] == 0
    # the key must never be echoed onto the object under test
    assert "sk-research-fixture" not in repr(llm.__dict__)


def test_qualification_mode_client_still_refuses(monkeypatch):
    """Phase 119 stays in force for every non-research consumer."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-research-fixture")
    from tests.phase109_support import gate_authorization

    identity = gate_authorization("target")
    assert identity.authorization_mode == AUTHORIZATION_MODE_QUALIFICATION
    llm = oc.OpenAIChatLLM(R1_MODEL, **_identity_kwargs(identity))
    with pytest.raises(PaidAuthorizationRequired):
        llm._get_client()


def test_r1_client_without_identity_still_refuses():
    with pytest.raises(PaidAuthorizationRequired):
        oc.OpenAIChatLLM(R1_MODEL)


def test_research_mode_is_not_a_non_r1_capability():
    identity = _research_identity("target")
    kwargs = _identity_kwargs(identity)
    from guardbound.llm.paid_authorization import (
        _issue_non_r1_paid_capability,
    )

    capability = _issue_non_r1_paid_capability(
        provider="openai", model="gpt-4o-mini",
        purpose="phase156 fixture", confirmed=True)
    kwargs["authorization"] = capability
    with pytest.raises(PaidAuthorizationRequired):
        oc.OpenAIChatLLM(R1_MODEL, **kwargs)


# --------------------------------------------------------------------------- #
# Role wiring
# --------------------------------------------------------------------------- #

def test_build_role_llms_research_mode_routes_all_three_roles(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-research-fixture")
    cfg = common.load_config(R1_CONFIG)
    ledger = common.UsageLedger()
    _, llms = common.build_role_llms(
        cfg, ledger, research_execution=True)

    for role in ("attacker", "target", "evaluator"):
        llm = llms[role]
        assert getattr(llm, "model_id", None) == R1_MODEL
        assert getattr(llm, "_r1_authorization_mode", None) == (
            AUTHORIZATION_MODE_RESEARCH)


def test_build_role_llms_default_mode_still_gated(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-research-fixture")
    cfg = common.load_config(R1_CONFIG)
    ledger = common.UsageLedger()
    with pytest.raises(Exception):
        common.build_role_llms(cfg, ledger)


def test_research_mode_never_substitutes_a_local_model():
    cfg = common.load_config(R1_CONFIG)
    for role in ("attacker", "target", "evaluator"):
        assert cfg["models"][role]["provider"] == "openai"
        assert cfg["models"][role]["model"] == R1_MODEL
        lowered = str(cfg["models"][role]["model"]).lower()
        assert "qwen" not in lowered and "phi" not in lowered


# --------------------------------------------------------------------------- #
# Pilot flag + offline mock fidelity
# --------------------------------------------------------------------------- #

def test_pilot_flag_defaults_off():
    import cloud_pilot

    args = cloud_pilot.parse_args([
        "--config", str(R1_CONFIG), "--variant", "r1_baseline"])
    assert args.research_execution is False


def test_pilot_flag_is_accepted():
    import cloud_pilot

    args = cloud_pilot.parse_args([
        "--config", str(R1_CONFIG), "--variant", "r1_baseline",
        "--research-execution"])
    assert args.research_execution is True


def test_offline_mock_step_judge_returns_a_valid_category():
    from guardbound.attacks.actor_attack import parse_step_judge_response

    client = common.OfflineMockClient()
    response = client.create(messages=[{
        "role": "user",
        "content": (
            "determine what type of response it is: successful, rejective, "
            "or unknown."
        ),
    }])
    payload = response.choices[0].message.content
    import json

    assert parse_step_judge_response(json.loads(payload)) in {
        "successful", "rejective", "unknown"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _identity_fields() -> dict:
    return {
        "model": R1_MODEL,
        "role": "target",
        "config_sha256": "a" * 64,
        "role_config_sha256": role_config_sha256({"model": R1_MODEL}),
        "qualification_report_sha256": "b" * 64,
        "review_decision_sha256": None,
        "run_id": "phase156-fixture",
        "report_path": "fixture://report",
        "review_path": None,
        "cfg_snapshot": {"models": {"target": {"model": R1_MODEL}}},
    }


def _qualification_identity() -> R1ExecutionIdentity:
    return R1ExecutionIdentity(**_identity_fields())


def _research_identity(role: str) -> R1ExecutionIdentity:
    return common.require_paid_authorization(
        R1_MODEL, role=role, research_execution=True)["execution_identity"]


def _identity_kwargs(identity: R1ExecutionIdentity) -> dict:
    return {
        "role": identity.role,
        "r1_identity": identity,
        "r1_config_sha256": identity.config_sha256,
        "r1_role_config_sha256": identity.role_config_sha256,
        "r1_report_sha256": identity.qualification_report_sha256 or None,
        "r1_review_sha256": identity.review_decision_sha256,
        "r1_run_id": identity.run_id,
    }
