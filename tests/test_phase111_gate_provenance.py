"""Phase 111 — gate provenance and immutable qualification transport."""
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
    QualificationCapability,
    R1ExecutionIdentity,
    _CAPABILITY_SEAL,
    _GATE_SEAL,
    _issue_qualification_capability,
    _qualification_construction_scope,
    _issue_qualification_construction_authorization,
    role_config_sha256,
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
    _cfg,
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
        raise AssertionError("transport must not execute")


def role_cfg(client=None):
    return {"provider": "openai", "model": R1, "client": client or Fake()}


def direct_auth(tmp_path):
    cfg = _cfg()
    report = _write(tmp_path, _report_payload())
    return R1ExecutionIdentity(
        model=R1,
        role="target",
        config_sha256=cfg["_source_sha256"],
        role_config_sha256=role_config_sha256(cfg["models"]["target"]),
        qualification_report_sha256=common.sha256_of(report),
        review_decision_sha256=None,
        run_id="20260101T000000Z",
        report_path=str(report),
        review_path=None,
        cfg_snapshot=cfg,
    )


# --------------------------------------------------------------------------- #
# Gate provenance
# --------------------------------------------------------------------------- #

def test_direct_dataclass_with_valid_evidence_grants_no_execution(tmp_path):
    """Phase 120: a self-fabricated identity is metadata, never authority."""
    auth = direct_auth(tmp_path)
    llm = OpenAIChatLLM(R1, client=Fake(), **identity_for(auth, include_role=True))
    # A pre-supplied offline transport is returned unchanged (Phase 119 keeps
    # injected transports working for offline tests)...
    assert llm._get_client() is not None
    # ...but with no transport supplied, the application cannot build one.
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(
            R1, **identity_for(auth, include_role=True))._get_client()


def test_registry_attributes_are_absent():
    assert not hasattr(paid, "_GATE_ISSUED_AUTHORIZATIONS")
    assert not hasattr(paid, "_HARNESS_ISSUED_CAPABILITIES")


def test_qualification_capability_issuance_is_removed():
    """Phase 120: no capability is issued by any application path."""
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    assert not hasattr(paid, "_issue_qualification_capability_for_harness")


def test_identity_has_no_signature_and_cannot_authorize(tmp_path):
    auth = direct_auth(tmp_path)
    for field in ("signature", "public_key", "nonce", "_seal", "_used"):
        assert not hasattr(auth, field)
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(R1, **identity_for(auth, include_role=True))._get_client()


def test_capability_object_cannot_be_used_as_identity():
    """Phase 120: the capability type cannot stand in for gate identity."""
    cap = QualificationCapability(
        offline_mock=True, confirmed=False, _seal=_CAPABILITY_SEAL)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            R1, client=Fake(), r1_identity=cap, role="target",
            r1_config_sha256="a" * 64, r1_role_config_sha256="b" * 64,
            r1_report_sha256="c" * 64, r1_run_id="20260101T000000Z")


def test_identity_rejects_absent_or_forged_seal_parameter():
    """Phase 120: the seal parameter no longer exists at all."""
    with pytest.raises(TypeError):
        R1ExecutionIdentity(
            model=R1, role="target", config_sha256="x",
            role_config_sha256="x", qualification_report_sha256="x",
            review_decision_sha256=None, run_id="20260101T000000Z",
            report_path="x", review_path=None, cfg_snapshot={"x": 1},
            _seal=object(),
        )
    # Invalid field content is still rejected at construction.
    with pytest.raises(ValueError):
        R1ExecutionIdentity(
            model=R1, role="not-a-role", config_sha256="x",
            role_config_sha256="x", qualification_report_sha256="x",
            review_decision_sha256=None, run_id="20260101T000000Z",
            report_path="x", review_path=None, cfg_snapshot={"x": 1},
        )


def test_gate_issued_identity_is_accepted_and_copies_grant_nothing():
    auth = gate_authorization()
    assert OpenAIChatLLM(
        R1, client=Fake(), **identity_for(auth, include_role=True)) is not None
    # Phase 120: copying is harmless because the object carries no authority.
    clone = copy.deepcopy(auth)
    assert clone == auth
    for field in ("signature", "public_key", "_seal"):
        assert not hasattr(clone, field)
    with pytest.raises(PaidAuthorizationRequired, match="trusted service"):
        OpenAIChatLLM(R1, **identity_for(clone, include_role=True))._get_client()


def test_gate_issued_authorization_identity_is_mandatory(tmp_path):
    auth = gate_authorization()
    base = identity_for(auth, include_role=True)
    for key in ("r1_config_sha256", "r1_role_config_sha256",
                "r1_report_sha256", "r1_run_id"):
        broken = dict(base)
        broken.pop(key)
        with pytest.raises(PaidAuthorizationRequired):
            OpenAIChatLLM(R1, client=Fake(), **broken)


def test_report_mutation_after_gate_rejects(tmp_path):
    report = _write(tmp_path, _report_payload())
    auth = common.require_paid_authorization(
        R1, role="target", qualification_report=report)["execution_identity"]
    report.write_text("{not-json", encoding="utf-8")
    with pytest.raises((PaidAuthorizationRequired, common.QualificationError)):
        OpenAIChatLLM(R1, client=Fake(), **identity_for(auth, include_role=True))


def test_build_paid_chat_reserved_identity_override_rejects(tmp_path):
    args = SimpleNamespace(
        qualification_report=str(_write(tmp_path, _report_payload())),
        review_decision=None,
    )
    auth = gate_authorization()
    with pytest.raises(common.PaidAuthorizationError):
        common.build_paid_chat_llm(
            R1, args=args, role="target",
            model_kwargs={"client": Fake(), "r1_identity": auth})


# --------------------------------------------------------------------------- #
# Qualification capability provenance
# --------------------------------------------------------------------------- #

def test_capability_object_with_seal_cannot_reach_the_harness_builder():
    """Phase 120: the builder takes no capability; only the exact mock passes."""
    cap = QualificationCapability(
        offline_mock=True, confirmed=False, _seal=_CAPABILITY_SEAL)
    params = inspect.signature(
        common._build_qualification_role_llm).parameters
    assert "capability" not in params
    # The offline mock is accepted with no capability whatsoever.
    llm = common._build_qualification_role_llm(
        "target",
        {"provider": "openai", "model": R1,
         "client": common.OfflineMockClient()},
        object())
    assert llm.model_id == R1
    # A real transport is refused regardless of which capability is offered.
    with pytest.raises(common.QualificationError, match="trusted service"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1, "client": Fake()},
            object())
    assert cap.offline_mock is True


def test_private_capability_issuer_is_not_harness_authority():
    cap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    # Holding a raw capability does not unlock paid construction.
    with pytest.raises(common.QualificationError, match="trusted service"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1, "client": Fake()},
            object())
    assert cap is not None


def test_harness_builder_constructs_only_exact_mock():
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


def test_capability_cannot_authorize_experiment_or_public_context():
    """Phase 120: no capability exists, and the harness scope is not authority."""
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    qauth = _issue_qualification_construction_authorization(model=R1)
    with _qualification_construction_scope(qauth):
        with pytest.raises(PaidAuthorizationRequired):
            build_cloud_role_llm("target", role_cfg())


# --------------------------------------------------------------------------- #
# Immutable transport
# --------------------------------------------------------------------------- #

def test_offline_mock_transport_attributes_cannot_be_replaced():
    mock = common.OfflineMockClient()
    with pytest.raises(AttributeError):
        mock.chat = Fake()
    with pytest.raises(AttributeError):
        mock.chat.completions = Fake()
    with pytest.raises(AttributeError):
        mock.create = lambda **kwargs: Fake().create(**kwargs)
    with pytest.raises(AttributeError):
        mock._executor = lambda *args: None
    assert isinstance(mock.seen_requests, tuple)
    with pytest.raises(AttributeError):
        mock.seen_requests.append({})


def test_probe_transport_is_locked_after_construction():
    mock = common.OfflineMockClient()
    llm = OpenAIChatLLM._construct_qualification_probe(
        model_id=R1, role="target", client=mock)
    with pytest.raises(AttributeError):
        llm._client = Fake()
    with pytest.raises(AttributeError):
        llm._qualification_client = Fake()
    assert llm._get_client() is mock


def test_mutated_exact_mock_cannot_reach_probe_construction():
    mock = common.OfflineMockClient()
    with pytest.raises(AttributeError):
        mock.chat.completions = Fake()
    # Unmutated exact mock remains the only accepted transport.
    assert OpenAIChatLLM._construct_qualification_probe(
        model_id=R1, role="target", client=mock).model_id == R1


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
