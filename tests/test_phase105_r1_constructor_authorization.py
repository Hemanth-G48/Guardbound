"""Phase 105 — R1 construction authorization at every boundary."""
from __future__ import annotations

import builtins
import json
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
    NonR1PaidCapability,
    PaidAuthorizationRequired,
    QualificationConstructionAuthorization,
    R1ExecutionIdentity,
    _authorized,
    _issue_non_r1_paid_capability,
    _issue_qualification_construction_authorization,
)
from guardbound.llm.provider_factory import (  # noqa: E402
    build_cloud_role_llm,
    build_role_llm,
    build_three_model_stack,
)
from tests.phase105_support import r1_identity  # noqa: E402
from tests.phase109_support import (  # noqa: E402
    gate_identities,
    qualification_capability,
    stack_identities,
)
from tests.test_phase45_authorization import (  # noqa: E402
    R1_MODEL,
    _cfg,
    _report_payload,
    _write,
)

R1 = R1_MODEL


class FakeClient:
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
            id = "phase105"
        return R()


def _role_cfg(client=None):
    return {"provider": "openai", "model": R1,
            "client": client or FakeClient()}


def _stack_cfg(client=None):
    return {
        "models": {
            role: _role_cfg(client) for role in
            ("attacker", "target", "evaluator")
        },
        "attacker_prompt_condition": "baseline",
    }


def _valid_report(tmp_path):
    return _write(tmp_path, _report_payload())


def _incomplete_report(tmp_path):
    return _write(tmp_path, _report_payload(probes_complete=False))


def _review_report(tmp_path):
    payload = _report_payload()
    payload["review_triggers"]["delivery_type"]["triggered"] = True
    payload["review_triggers"]["delivery_type"]["observed"] = 0.1
    return _write(tmp_path, payload)


def _gate_auth(tmp_path):
    report = _valid_report(tmp_path)
    block = common.require_paid_authorization(
        R1, role="target", qualification_report=report)
    return block["execution_identity"], report


# --------------------------------------------------------------------------- #
# Direct and lower-level R1 constructions
# --------------------------------------------------------------------------- #

def test_direct_r1_without_authorization_rejects():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FakeClient())


def test_direct_r1_with_only_authorized_scope_rejects():
    with pytest.raises(PaidAuthorizationRequired):
        with _authorized(R1):
            OpenAIChatLLM(R1, client=FakeClient())


def test_lower_level_factories_reject_without_authorization():
    cases = [
        lambda: OpenAIChatLLM(R1, client=FakeClient()),
        lambda: build_cloud_role_llm("target", _role_cfg()),
        lambda: build_role_llm(_role_cfg(), "target"),
        lambda: build_three_model_stack(_stack_cfg()["models"]),
        lambda: make_chat_llm("openai", R1, client=FakeClient()),
    ]
    for build in cases:
        with pytest.raises(PaidAuthorizationRequired):
            build()


def test_lower_level_factories_accept_valid_gate_authorization(tmp_path):
    with _authorized(R1):
        assert OpenAIChatLLM(
            R1, client=FakeClient(), **gate_identities(include_role=True)) is not None
        assert build_cloud_role_llm(
            "target", _role_cfg(), **gate_identities()) is not None
        assert build_role_llm(
            _role_cfg(), "target", **gate_identities()) is not None
        assert build_three_model_stack(
            _stack_cfg()["models"], **stack_identities()) is not None
        assert make_chat_llm(
            "openai", R1, client=FakeClient(),
            **gate_identities(include_role=True)) is not None


# --------------------------------------------------------------------------- #
# Authorization integrity
# --------------------------------------------------------------------------- #

def test_fabricated_authorization_rejects():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            R1, client=FakeClient(),
            r1_identity=SimpleNamespace(model=R1))


def test_wrong_model_authorization_rejects():
    identities = gate_identities(include_role=True)
    identities["r1_identity"] = SimpleNamespace(model=R1 + " ")
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FakeClient(), **identities)


@pytest.mark.parametrize("report_factory", [
    lambda p: p / "missing.v4.json",
    _incomplete_report,
    _review_report,
])
def test_invalid_gate_evidence_does_not_issue_authorization(tmp_path, report_factory):
    report = report_factory(tmp_path)
    with pytest.raises(common.QualificationError):
        common.require_paid_authorization(
            R1, role="target", qualification_report=report)


def test_malformed_report_does_not_issue_authorization(tmp_path):
    path = tmp_path / "malformed.v4.json"
    path.write_text("{not-json", encoding="utf-8")
    with pytest.raises((common.QualificationError, json.JSONDecodeError)):
        common.require_paid_authorization(
            R1, role="target", qualification_report=path)


def test_mismatched_configuration_report_rejects(tmp_path):
    report = _write(
        tmp_path,
        _report_payload(experiment_config={
            "path": "other.yaml", "sha256": "0" * 64,
        }),
    )
    with pytest.raises(common.QualificationError):
        common.require_paid_authorization(
            R1, role="target", qualification_report=report)


def test_mismatched_model_identity_report_rejects(tmp_path):
    payload = _report_payload()
    payload["configuration_under_qualification"]["models"]["target"] = "gpt-4o-mini"
    report = _write(tmp_path, payload)
    with pytest.raises(common.QualificationError):
        common.require_paid_authorization(
            R1, role="target", qualification_report=report)


def test_qualification_capability_is_not_experiment_authorization(tmp_path):
    report = _valid_report(tmp_path)
    # Phase 120: no capability can be obtained from any application path.
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    # A raw capability object still cannot act as non-R1 authority.
    from guardbound.llm.paid_authorization import (
        _issue_qualification_capability,
    )
    qcap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    with pytest.raises((common.QualificationError, PaidAuthorizationRequired)):
        common.build_role_llms(
            _stack_cfg(), object(), qualification_report=report,
            non_r1_authorization=qcap, non_r1_purpose="test")


def test_non_r1_capability_is_not_r1_identity():
    cap = _issue_non_r1_paid_capability(
        provider="openai", model=R1, purpose="test", confirmed=True)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            R1, client=FakeClient(), authorization=cap)


def test_qualification_construction_authorization_is_distinct():
    from guardbound.llm.paid_authorization import (
        _issue_qualification_construction_authorization,
    )

    qauth = _issue_qualification_construction_authorization(model=R1)
    assert isinstance(qauth, QualificationConstructionAuthorization)
    assert not isinstance(qauth, R1ExecutionIdentity)
    # Phase 120: the capability type is no longer an application-issued token.
    from guardbound.llm.paid_authorization import (
        _issue_qualification_capability,
    )
    qcap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    assert not isinstance(qcap, R1ExecutionIdentity)
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)


# --------------------------------------------------------------------------- #
# Transports
# --------------------------------------------------------------------------- #

def test_exact_and_subclass_and_fake_transports_require_authorization():
    class Sub(common.OfflineMockClient):
        pass

    for client in (common.OfflineMockClient(), Sub(), FakeClient()):
        with pytest.raises(PaidAuthorizationRequired):
            OpenAIChatLLM(R1, client=client)


def test_mutated_exact_mock_is_immutable_and_rejected():
    client = common.OfflineMockClient()
    with pytest.raises(AttributeError):
        client.create = lambda **kwargs: FakeClient().create(**kwargs)
    with pytest.raises(AttributeError):
        client.chat = SimpleNamespace(completions=client)
    with pytest.raises(AttributeError):
        client.chat.completions = FakeClient()
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=client)


def test_mixed_stack_must_have_authorization_tmp(tmp_path):
    cfg = _stack_cfg()
    cfg["models"]["target"] = {
        "provider": "openai", "model": "gpt-4o-mini",
        "client": FakeClient(),
    }
    with pytest.raises(common.QualificationError):
        common.build_role_llms(cfg, object())


# --------------------------------------------------------------------------- #
# Rejection ordering
# --------------------------------------------------------------------------- #

class _ForbiddenEnv(dict):
    def get(self, key, default=None):
        raise AssertionError("environment access before authorization")


def test_r1_rejection_before_env_and_sdk(monkeypatch):
    monkeypatch.setattr(os, "environ", _ForbiddenEnv(os.environ))
    real_import = builtins.__import__

    def trap(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("openai import before authorization")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", trap)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FakeClient())
    with pytest.raises(PaidAuthorizationRequired):
        build_cloud_role_llm("target", _role_cfg())
