"""Phase 107 — gate provenance, qualification isolation, identity binding."""
from __future__ import annotations

import builtins
import copy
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
from guardbound.llm import make_chat_llm  # noqa: E402
from guardbound.llm.openai_client import OpenAIChatLLM  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    PaidAuthorizationRequired,
    R1ExecutionIdentity,
    _issue_qualification_construction_authorization,
    _qualification_construction_scope,
    _register_qualification_construction_authorization,
)
from guardbound.llm.provider_factory import (  # noqa: E402
    build_cloud_role_llm,
    build_role_llm,
    build_three_model_stack,
)
from tests.phase109_support import qualification_capability  # noqa: E402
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
        class M:
            content = "fake"
            refusal = None
        class C:
            message = M()
            finish_reason = "stop"
        class R:
            choices = [C()]
            usage = None
            id = "phase107"
        return R()


def role_cfg(client=None):
    return {"provider": "openai", "model": R1,
            "client": client or Fake()}


def stack_cfg(client=None):
    return {
        "models": {
            role: role_cfg(client) for role in
            ("attacker", "target", "evaluator")
        },
        "attacker_prompt_condition": "baseline",
    }


def gate_auth(tmp_path, role="target"):
    report = _write(tmp_path, _report_payload())
    block = common.require_paid_authorization(
        R1, role=role, qualification_report=report)
    return block["execution_identity"], report


# --------------------------------------------------------------------------- #
# P1-1 provenance
# --------------------------------------------------------------------------- #

def test_private_issuer_helper_is_removed():
    import guardbound.llm.paid_authorization as paid
    assert not hasattr(paid, "_issue_r1_experiment_authorization")
    assert not hasattr(paid, "_register_r1_experiment_authorization")


def test_copied_or_fabricated_authorization_rejects(tmp_path):
    from tests.phase109_support import identity_for

    auth, _ = gate_auth(tmp_path)
    # Phase 120: copying grants nothing, and a foreign object is not identity.
    assert copy.deepcopy(auth) == auth
    assert copy.copy(auth) == auth
    for field in ("signature", "public_key", "_seal"):
        assert not hasattr(auth, field)
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(
            R1, **identity_for(auth, include_role=True))._get_client()
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=Fake(),
                      r1_identity=SimpleNamespace(model=R1))


def test_wrong_model_authorization_rejects(tmp_path):
    from tests.phase109_support import identity_for
    auth, _ = gate_auth(tmp_path)
    identities = identity_for(auth, include_role=True)
    identities["r1_identity"] = SimpleNamespace(model=R1 + " ")
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=Fake(), **identities)


def test_wrong_configuration_expected_rejects(tmp_path):
    from tests.phase109_support import identity_for
    auth, _ = gate_auth(tmp_path)
    identities = identity_for(auth)
    identities["r1_config_sha256"] = "0" * 64
    with pytest.raises(PaidAuthorizationRequired):
        build_cloud_role_llm(
            "target", role_cfg(), **identities)


def test_wrong_role_authorization_rejects(tmp_path):
    from tests.phase109_support import identity_for
    auth, _ = gate_auth(tmp_path, role="target")
    identities = identity_for(auth)
    with pytest.raises(PaidAuthorizationRequired):
        build_cloud_role_llm(
            "evaluator", role_cfg(), **identities)


def test_valid_role_and_config_authorization_accepts(tmp_path):
    from tests.phase109_support import identity_for
    auth, _ = gate_auth(tmp_path, role="target")
    llm = build_cloud_role_llm(
        "target", role_cfg(), **identity_for(auth))
    assert llm.model_id == R1


# --------------------------------------------------------------------------- #
# P1-2 qualification isolation
# --------------------------------------------------------------------------- #

def test_qualification_authorization_is_not_a_public_constructor_parameter():
    qauth = _issue_qualification_construction_authorization(model=R1)
    cases = [
        lambda: OpenAIChatLLM(
            R1, client=Fake(), qualification_authorization=qauth),
        lambda: build_cloud_role_llm(
            "target", role_cfg(), qualification_authorization=qauth),
        lambda: make_chat_llm(
            "openai", R1, client=Fake(),
            qualification_authorization=qauth),
    ]
    for build in cases:
        with pytest.raises(TypeError):
            build()


def test_qualification_context_is_harness_only():
    qauth = _issue_qualification_construction_authorization(model=R1)
    _register_qualification_construction_authorization(qauth)
    # The public constructor does not accept a qualification token.
    with pytest.raises(TypeError):
        OpenAIChatLLM(
            R1, client=Fake(), qualification_authorization=qauth)
    # A bare harness context does not make the public constructor an
    # experiment authorization; the harness uses a private probe constructor.
    with pytest.raises(TypeError):
        with _qualification_construction_scope():
            pass
    with _qualification_construction_scope(qauth):
        with pytest.raises(PaidAuthorizationRequired):
            OpenAIChatLLM(R1, client=Fake())


def test_qualification_harness_requires_exact_mock():
    llm = common._build_qualification_role_llm(
        "target",
        {"provider": "openai", "model": R1,
         "client": common.OfflineMockClient()},
        object())
    assert llm.model_id == R1
    with pytest.raises(common.QualificationError, match="trusted service"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1, "client": Fake()},
            object())


def test_qualification_capability_cannot_authorize_experiment(tmp_path):
    report = _write(tmp_path, _report_payload())
    # Phase 120: no capability can even be obtained.
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    # Nor can a raw capability object stand in for non-R1 authority.
    from guardbound.llm.paid_authorization import (
        _issue_qualification_capability,
    )
    cap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    with pytest.raises((common.QualificationError, PaidAuthorizationRequired)):
        common.build_role_llms(
            stack_cfg(), object(), qualification_report=report,
            non_r1_authorization=cap, non_r1_purpose="test")


# --------------------------------------------------------------------------- #
# Gate validity and mixed/no-auth
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("report_factory", [
    lambda p: p / "missing.json",
    lambda p: _write(p, _report_payload(probes_complete=False)),
])
def test_invalid_gate_evidence_does_not_issue_authorization(tmp_path, report_factory):
    report = report_factory(tmp_path)
    with pytest.raises(common.QualificationError):
        common.require_paid_authorization(
            R1, role="target", qualification_report=report)


def test_lower_paths_reject_without_authorization():
    cases = [
        lambda: OpenAIChatLLM(R1, client=Fake()),
        lambda: build_cloud_role_llm("target", role_cfg()),
        lambda: build_role_llm(role_cfg(), "target"),
        lambda: build_three_model_stack(stack_cfg()["models"]),
        lambda: make_chat_llm("openai", R1, client=Fake()),
    ]
    for build in cases:
        with pytest.raises(PaidAuthorizationRequired):
            build()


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
