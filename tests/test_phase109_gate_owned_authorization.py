"""Phase 109 — gate-owned R1 authorization and strict qualification isolation."""
from __future__ import annotations

import builtins
import copy
import inspect
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
import guardbound.llm.paid_authorization as paid  # noqa: E402
from guardbound.llm import make_chat_llm  # noqa: E402
from guardbound.llm.openai_client import OpenAIChatLLM  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    PaidAuthorizationRequired,
    R1ExecutionIdentity,
    _GATE_SEAL,
    _issue_qualification_construction_authorization,
    _qualification_construction_scope,
)
from guardbound.llm.provider_factory import (  # noqa: E402
    build_cloud_role_llm,
    build_role_llm,
    build_three_model_stack,
)
from tests.phase109_support import (  # noqa: E402
    gate_authorization,
    gate_identities,
    identity_for,
    qualification_capability,
    stack_identities,
)
from tests.test_phase45_authorization import (  # noqa: E402
    R1_MODEL,
    _report_payload,
    _write,
)

R1 = R1_MODEL


class Fake:
    def __init__(self):
        self.calls = 0
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        self.calls += 1
        raise AssertionError("transport must not be invoked by construction")


def role_cfg(client=None):
    return {"provider": "openai", "model": R1, "client": client or Fake()}


def stack_cfg(client=None):
    return {role: role_cfg(client) for role in ("attacker", "target", "evaluator")}


def args_for(tmp_path):
    return SimpleNamespace(
        qualification_report=str(_write(tmp_path, _report_payload())),
        review_decision=None,
    )


# --------------------------------------------------------------------------- #
# Gate ownership
# --------------------------------------------------------------------------- #

def test_private_issuer_and_registration_helpers_do_not_exist():
    assert not hasattr(paid, "_issue_r1_experiment_authorization")
    assert not hasattr(paid, "_register_r1_experiment_authorization")
    assert not hasattr(paid, "_ISSUED_R1_AUTHORIZATIONS")


def test_direct_dataclass_with_gate_seal_is_not_usable(tmp_path):
    report = _write(tmp_path, _report_payload())
    forged = R1ExecutionIdentity(
        model=R1,
        role="target",
        config_sha256="f" * 64,
        role_config_sha256="f" * 64,
        qualification_report_sha256="f" * 64,
        review_decision_sha256=None,
        run_id="20260101T000000Z",
        report_path=str(report),
        review_path=None,
        cfg_snapshot={"models": {"target": {"model": R1}}},
    )
    with pytest.raises((PaidAuthorizationRequired, common.PaidAuthorizationError)):
        OpenAIChatLLM(R1, client=Fake(), **identity_for(forged, include_role=True))


def test_identity_object_carries_no_authority(tmp_path):
    """Phase 120: the identity carries no signature, seal or authority.

    Copying is harmless precisely because there is nothing to copy that grants
    anything, and the application still cannot construct a provider client.
    """
    identity = gate_authorization()
    for forbidden in ("signature", "public_key", "nonce", "_seal", "_used"):
        assert not hasattr(identity, forbidden)
    copied = copy.copy(identity)
    assert copied == identity
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(R1, **identity_for(identity, include_role=True))._get_client()


def test_gate_authorization_requires_all_identity_fields(tmp_path):
    auth = gate_authorization()
    base = identity_for(auth, include_role=True)
    required = (
        "r1_config_sha256", "r1_role_config_sha256", "r1_report_sha256",
        "r1_run_id",
    )
    for key in required:
        broken = dict(base)
        broken.pop(key)
        with pytest.raises(PaidAuthorizationRequired):
            OpenAIChatLLM(R1, client=Fake(), **broken)


def test_wrong_identity_rejects(tmp_path):
    auth = gate_authorization()
    base = identity_for(auth, include_role=True)
    for key, value in (
        ("r1_config_sha256", "0" * 64),
        ("r1_role_config_sha256", "0" * 64),
        ("r1_report_sha256", "0" * 64),
        ("r1_run_id", "20260101T000001Z"),
        ("r1_review_sha256", "0" * 64),
        ("role", "evaluator"),
    ):
        broken = dict(base)
        broken[key] = value
        with pytest.raises(PaidAuthorizationRequired):
            OpenAIChatLLM(R1, client=Fake(), **broken)


def test_report_mutation_after_gate_rejects(tmp_path):
    report = _write(tmp_path, _report_payload())
    auth = common.require_paid_authorization(
        R1, role="target", qualification_report=report)["execution_identity"]
    report.write_text("{not-valid-json", encoding="utf-8")
    with pytest.raises((PaidAuthorizationRequired, common.QualificationError)):
        OpenAIChatLLM(R1, client=Fake(), **identity_for(auth, include_role=True))


def test_stack_authorization_is_not_a_single_role_authorization():
    values = stack_identities()
    # A role-specific build with the stack authorization must reject.
    with pytest.raises(PaidAuthorizationRequired):
        build_cloud_role_llm(
            "target", role_cfg(),
            r1_identity=values["r1_identities"]["attacker"],
            r1_config_sha256=values["r1_config_sha256"],
            r1_role_config_sha256=values["r1_role_config_sha256_by_role"]["attacker"],
            r1_report_sha256=values["r1_report_sha256"],
            r1_review_sha256=values["r1_review_sha256"],
            r1_run_id=values["r1_run_id"])


def test_valid_gate_authorization_and_stack_construct():
    assert build_cloud_role_llm("target", role_cfg(), **gate_identities()) is not None
    assert build_role_llm(role_cfg(), "target", **gate_identities()) is not None
    assert build_three_model_stack(stack_cfg(), **stack_identities()) is not None
    assert make_chat_llm(
        "openai", R1, client=Fake(), **gate_identities(include_role=True)) is not None


def test_build_paid_chat_reserves_identity_fields(tmp_path):
    args = args_for(tmp_path)
    forged = gate_authorization()
    with pytest.raises(common.PaidAuthorizationError):
        common.build_paid_chat_llm(
            R1, args=args, role="target",
            model_kwargs={
                "client": Fake(),
                "r1_identity": forged,
                "r1_config_sha256": forged.config_sha256,
            })
    with pytest.raises(common.PaidAuthorizationError):
        common.build_paid_chat_llm(
            R1, args=args, role="target",
            model_kwargs={"client": Fake(), "role": "evaluator"})


# --------------------------------------------------------------------------- #
# Qualification isolation
# --------------------------------------------------------------------------- #

def test_qualification_token_and_context_do_not_authorize_public_factories():
    qauth = _issue_qualification_construction_authorization(model=R1)
    with _qualification_construction_scope(qauth):
        for build in (
            lambda: build_cloud_role_llm("target", role_cfg()),
            lambda: build_role_llm(role_cfg(), "target"),
            lambda: build_three_model_stack(stack_cfg()),
            lambda: make_chat_llm("openai", R1, client=Fake()),
            lambda: OpenAIChatLLM(R1, client=Fake()),
        ):
            with pytest.raises((PaidAuthorizationRequired, TypeError)):
                build()


def test_qualification_token_cannot_be_an_experiment_authorization():
    qauth = _issue_qualification_construction_authorization(model=R1)
    base = gate_identities(include_role=True)
    base["r1_identity"] = qauth
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=Fake(), **base)


def test_probe_constructor_requires_offline_mock_and_no_capability():
    """Phase 120: no capability parameter exists; probes are offline-mock only."""
    params = inspect.signature(
        OpenAIChatLLM._construct_qualification_probe).parameters
    assert "qualification_capability" not in params, (
        "the probe constructor must not accept a qualification capability")
    # A real-looking transport is refused.
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM._construct_qualification_probe(
            model_id=R1, role="target", client=Fake())
    exact = common.OfflineMockClient()
    llm = OpenAIChatLLM._construct_qualification_probe(
        model_id=R1, role="target", client=exact)
    assert llm.model_id == R1
    class Sub(common.OfflineMockClient):
        pass
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM._construct_qualification_probe(
            model_id=R1, role="target", client=Sub())


def test_qualification_harness_exact_mock_still_works():
    llm = common._build_qualification_role_llm(
        "target",
        {"provider": "openai", "model": R1,
         "client": common.OfflineMockClient()},
        object())
    assert llm.model_id == R1
    # Paid qualification is service-owned and refuses app-side construction.
    with pytest.raises(common.QualificationError, match="trusted service"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1, "client": Fake()},
            object())


# --------------------------------------------------------------------------- #
# Rejection ordering
# --------------------------------------------------------------------------- #

class _ForbiddenEnv(dict):
    def get(self, key, default=None):
        raise AssertionError("environment access before authorization")


def test_rejection_precedes_env_and_sdk(monkeypatch):
    monkeypatch.setattr(os, "environ", _ForbiddenEnv(os.environ))
    real_import = builtins.__import__

    def trap(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("OpenAI import before authorization")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", trap)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=Fake())
    with pytest.raises(PaidAuthorizationRequired):
        build_cloud_role_llm("target", role_cfg())
