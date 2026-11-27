"""Phase 101 — offline transport identity, purpose binding, and preflight."""
from __future__ import annotations

import builtins
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT, PROJECT_ROOT / "src", PROJECT_ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
import cloud_smoke_test  # noqa: E402
from guardbound.llm import make_chat_llm  # noqa: E402
from guardbound.llm.openai_client import OpenAIChatLLM  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    PaidAuthorizationRequired,
    _authorized,
    _issue_non_r1_paid_capability,
)
from guardbound.llm.provider_factory import (  # noqa: E402
    build_cloud_role_llm,
    build_role_llm,
    build_three_model_stack,
)

MODEL = "gpt-3.5-turbo-0125"
R1 = "gpt-4o-2024-08-06"
PURPOSE = "phase 101 operation purpose"
OTHER = "different operation purpose"


class FakeCompletions:
    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        class M:
            content = "offline"
        class C:
            message = M()
        class R:
            choices = [C()]
            usage = None
            id = "phase101"
        return R()


class FakeClient:
    def __init__(self):
        self.completions = FakeCompletions()
        self.chat = SimpleNamespace(completions=self.completions)


class MarkerClient(FakeClient):
    __guardbound_offline_mock__ = True


class OfflineSubclass(common.OfflineMockClient):
    pass


class _Ledger:
    def records(self):
        return []

    def summary(self):
        return {"calls": 0, "estimated_cost_usd": 0.0}


def _cap(model=MODEL, purpose=PURPOSE, scope="separate_paid_evaluation"):
    return _issue_non_r1_paid_capability(
        provider="openai", model=model, purpose=purpose,
        scope=scope, confirmed=True)


def _role(model=MODEL, client=None):
    return {"provider": "openai", "model": model,
            "client": client if client is not None else FakeClient()}


def _cfg(model=MODEL, client=None):
    return {
        "models": {
            role: _role(model, client) for role in
            ("attacker", "target", "evaluator")
        },
        "cloud": {"structured_output": "json_object"},
    }


def _builders(capability=None, purpose=PURPOSE):
    role = _role()
    cfg = _cfg()
    return [
        ("paid-chat", lambda: common.build_paid_chat_llm(
            MODEL, model_kwargs={"client": role["client"]},
            non_r1_authorization=capability, non_r1_purpose=purpose)),
        ("paid-role", lambda: common.build_paid_role_llm(
            role, "target", non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("cloud", lambda: build_cloud_role_llm(
            "target", role, non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("make", lambda: make_chat_llm(
            "openai", MODEL, client=role["client"],
            non_r1_authorization=capability, non_r1_purpose=purpose)),
        ("single", lambda: common.build_single_role_llm(
            "target", role, _Ledger(), non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("stack", lambda: common.build_role_llms(
            cfg, _Ledger(), non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("three", lambda: build_three_model_stack(
            cfg["models"], non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("role", lambda: build_role_llm(
            role, "target", non_r1_authorization=capability,
            non_r1_purpose=purpose)),
    ]


# --------------------------------------------------------------------------- #
# P1: no transport-based exemption
# --------------------------------------------------------------------------- #

def test_marker_attribute_is_not_an_authorization_exemption():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=MarkerClient())


def test_dynamic_marker_is_not_an_authorization_exemption():
    client = FakeClient()
    client.__guardbound_offline_mock__ = True
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=client)


def test_exact_offline_mock_requires_capability():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=common.OfflineMockClient())


def test_offline_mock_subclass_requires_capability():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=OfflineSubclass())


def test_ordinary_fake_requires_capability():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FakeClient())


def test_matching_capability_allows_exact_offline_mock():
    llm = OpenAIChatLLM(
        MODEL, client=common.OfflineMockClient(),
        authorization=_cap(), purpose=PURPOSE)
    assert isinstance(llm, OpenAIChatLLM)


@pytest.mark.parametrize("capability", [
    _cap(model="gpt-4o-mini"),
    _cap(purpose=OTHER),
    _cap(scope="wrong"),
    _issue_non_r1_paid_capability(
        provider="anthropic", model=MODEL, purpose=PURPOSE, confirmed=True),
])
def test_wrong_capability_components_reject(capability):
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            MODEL, client=common.OfflineMockClient(),
            authorization=capability, purpose=PURPOSE)


def test_non_r1_capability_cannot_authorize_r1():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FakeClient(), authorization=_cap(model=R1))


def test_r1_requires_its_own_authorization():
    from tests.phase109_support import gate_identities

    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FakeClient())
    with pytest.raises(PaidAuthorizationRequired):
        with _authorized(R1):
            OpenAIChatLLM(R1, client=FakeClient())
    assert isinstance(
        OpenAIChatLLM(
            R1, client=FakeClient(),
            **gate_identities(include_role=True)),
        OpenAIChatLLM)


def test_every_builder_rejects_transport_marker_without_capability():
    role = _role(client=MarkerClient())
    cfg = _cfg(client=MarkerClient())
    cases = [
        lambda: build_cloud_role_llm("target", role),
        lambda: build_role_llm(role, "target"),
        lambda: make_chat_llm("openai", MODEL, client=MarkerClient()),
        lambda: build_three_model_stack(cfg["models"]),
        lambda: common.build_role_llms(cfg, _Ledger()),
    ]
    for build in cases:
        with pytest.raises(PaidAuthorizationRequired):
            build()


def test_offline_mock_stack_and_three_model_path_require_capability():
    offline_cfg = _cfg(client=common.OfflineMockClient())
    with pytest.raises(PaidAuthorizationRequired):
        common.build_role_llms(offline_cfg, _Ledger())
    with pytest.raises(PaidAuthorizationRequired):
        build_three_model_stack(offline_cfg["models"])
    cap = _cap(purpose="offline batch purpose")
    assert common.build_role_llms(
        offline_cfg, _Ledger(), non_r1_authorization=cap,
        non_r1_purpose="offline batch purpose") is not None
    assert build_three_model_stack(
        offline_cfg["models"], non_r1_authorization=cap,
        non_r1_purpose="offline batch purpose") is not None


def test_public_builders_reject_exact_offline_mock_without_capability():
    role = _role(client=common.OfflineMockClient())
    cases = [
        lambda: common.build_paid_chat_llm(
            MODEL, model_kwargs={"client": common.OfflineMockClient()}),
        lambda: common.build_paid_role_llm(role, "target"),
        lambda: build_cloud_role_llm("target", role),
        lambda: make_chat_llm(
            "openai", MODEL, client=common.OfflineMockClient()),
        lambda: common.build_single_role_llm("target", role, _Ledger()),
        lambda: build_role_llm(role, "target"),
    ]
    for build in cases:
        with pytest.raises(PaidAuthorizationRequired):
            build()


def test_every_builder_rejects_missing_and_wrong_capability():
    for _name, build in _builders(None, PURPOSE):
        with pytest.raises(PaidAuthorizationRequired):
            build()
    for _name, build in _builders(_cap(purpose=OTHER), PURPOSE):
        with pytest.raises(PaidAuthorizationRequired):
            build()


def test_every_builder_accepts_matching_capability():
    capability = _cap()
    for name, build in _builders(capability, PURPOSE):
        assert build() is not None, name


# --------------------------------------------------------------------------- #
# P2: explicit purpose binding
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("purpose", [None, "", "   "])
def test_direct_constructor_requires_explicit_purpose(purpose):
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            MODEL, client=FakeClient(), authorization=_cap(),
            purpose=purpose)


def test_omitted_purpose_does_not_fall_back_to_capability():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FakeClient(), authorization=_cap())


def test_wrong_explicit_purpose_rejects_even_with_capability():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            MODEL, client=FakeClient(), authorization=_cap(purpose=PURPOSE),
            purpose=OTHER)


def test_same_capability_purpose_is_not_cross_operation_authorization():
    # A capability issued for PURPOSE cannot authorize OTHER unless the caller
    # supplies a matching, independently declared purpose.
    with pytest.raises(PaidAuthorizationRequired):
        common.build_paid_chat_llm(
            MODEL, model_kwargs={"client": FakeClient()},
            non_r1_authorization=_cap(purpose=PURPOSE),
            non_r1_purpose=OTHER)


def test_correct_explicit_purpose_accepts():
    assert common.build_paid_chat_llm(
        MODEL, model_kwargs={"client": FakeClient()},
        non_r1_authorization=_cap(),
        non_r1_purpose=PURPOSE) is not None


@pytest.mark.parametrize("purpose", [None, "", "   "])
def test_builders_require_explicit_purpose(purpose):
    for _name, build in _builders(_cap(), purpose):
        with pytest.raises(PaidAuthorizationRequired):
            build()


def test_no_builder_uses_authorization_purpose_as_default():
    capability = _cap(purpose=OTHER)
    for name, build in _builders(capability, None):
        with pytest.raises(PaidAuthorizationRequired):
            build()
    # The constructor itself also rejects the omitted purpose.
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FakeClient(), authorization=capability)


# --------------------------------------------------------------------------- #
# Ordering and R1
# --------------------------------------------------------------------------- #

class _EnvTrap(dict):
    def get(self, key, default=None):
        raise AssertionError("environment lookup before authorization")


def test_rejection_precedes_environment_lookup(monkeypatch):
    monkeypatch.setattr(os, "environ", _EnvTrap(os.environ))
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FakeClient())


def test_rejection_precedes_sdk_import(monkeypatch):
    real_import = builtins.__import__

    def trap(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("SDK import before authorization")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", trap)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FakeClient())
    with pytest.raises(PaidAuthorizationRequired):
        common.build_paid_chat_llm(MODEL, model_kwargs={"client": FakeClient()})


def test_r1_path_remains_qualification_gated(tmp_path):
    with pytest.raises(common.QualificationError):
        common.build_paid_chat_llm(
            R1, args=SimpleNamespace(
                qualification_report=str(tmp_path / "missing.json"),
                review_decision=None),
            model_kwargs={"client": FakeClient()})


# --------------------------------------------------------------------------- #
# Dry-run and direct preflight
# --------------------------------------------------------------------------- #

def _preflight_args(dry_run=False, confirm=False):
    return SimpleNamespace(
        confirm_paid_request=confirm,
        dry_run=dry_run,
        model=MODEL,
        api_key_env="OPENAI_API_KEY",
        rate_card=str(PROJECT_ROOT / "configs" / "cloud_pricing.yaml"),
    )


def test_direct_dry_run_never_reads_key_or_builds_ledger(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("dry-run accessed paid preconditions")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    monkeypatch.setattr(cloud_smoke_test.common, "build_ledger", forbidden)
    assert cloud_smoke_test.preflight(_preflight_args(dry_run=True)) is None


def test_direct_non_dry_without_confirmation_rejects_before_key(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("key lookup before confirmation")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    with pytest.raises(common.PaidAuthorizationError):
        cloud_smoke_test.preflight(_preflight_args(dry_run=False, confirm=False))


def test_direct_non_dry_with_confirmation_reaches_mocked_key(monkeypatch):
    calls = {"key": 0}

    def fake_key(_cfg):
        calls["key"] += 1
        return "present (len=0)"

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", fake_key)
    monkeypatch.setattr(
        cloud_smoke_test.common, "pricing_warnings", lambda *a, **k: [])
    ledger = cloud_smoke_test.preflight(
        _preflight_args(dry_run=False, confirm=True))
    assert calls["key"] == 1
    assert ledger is not None


def test_cli_dry_run_never_reads_key_or_builds_client(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("dry-run accessed paid state")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    monkeypatch.setattr(cloud_smoke_test.common, "build_ledger", forbidden)
    monkeypatch.setattr(cloud_smoke_test.common, "build_paid_chat_llm", forbidden)
    assert cloud_smoke_test.main(["--dry-run"]) == 0


def test_cli_without_confirmation_rejects_before_key(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("key lookup before confirmation")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    assert cloud_smoke_test.main([]) == 2
