"""Phase 99 — low-level paid authorization and smoke-preflight enforcement."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.phase99_support import openai_capability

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
PURPOSE = "test OpenAI fake client"
FAKE = object()


def _cap(model=MODEL, purpose=PURPOSE, scope="separate_paid_evaluation"):
    return _issue_non_r1_paid_capability(
        provider="openai", model=model, purpose=purpose,
        scope=scope, confirmed=True)


def _role_cfg(model=MODEL):
    return {"provider": "openai", "model": model, "client": FAKE}


class _Ledger:
    def records(self):
        return []

    def summary(self):
        return {"calls": 0, "estimated_cost_usd": 0.0}


# --------------------------------------------------------------------------- #
# Constructor boundary
# --------------------------------------------------------------------------- #

def test_non_r1_direct_constructor_without_capability_rejects():
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FAKE)


@pytest.mark.parametrize("capability,expected_purpose", [
    (_cap(purpose="other purpose"), PURPOSE),
    (_cap(model="gpt-4o-mini"), PURPOSE),
    (_cap(scope="wrong-scope"), PURPOSE),
])
def test_non_r1_constructor_rejects_mismatched_capability(
        capability, expected_purpose):
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(
            MODEL, client=FAKE, authorization=capability,
            purpose=expected_purpose)


def test_non_r1_constructor_accepts_matching_capability():
    capability = _cap()
    llm = OpenAIChatLLM(
        MODEL, client=FAKE, authorization=capability,
        purpose=capability.purpose)
    assert isinstance(llm, OpenAIChatLLM)


def test_non_r1_constructor_rejects_wrong_provider():
    capability = _cap()
    with pytest.raises(PaidAuthorizationRequired):
        # The public constructor always expects provider=openai; a capability
        # for another provider cannot match it.
        wrong = _issue_non_r1_paid_capability(
            provider="anthropic", model=MODEL, purpose=PURPOSE,
            confirmed=True)
        OpenAIChatLLM(
            MODEL, client=FAKE, authorization=wrong,
            purpose=PURPOSE)


def test_non_r1_capability_cannot_authorize_r1_constructor():
    capability = _cap(model=R1)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FAKE, authorization=capability)


def test_r1_constructor_still_requires_r1_identity():
    from tests.phase109_support import gate_identities

    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(R1, client=FAKE)
    with pytest.raises(PaidAuthorizationRequired):
        with _authorized(R1):
            OpenAIChatLLM(R1, client=FAKE)
    llm = OpenAIChatLLM(
        R1, client=FAKE, **gate_identities(include_role=True))
    assert isinstance(llm, OpenAIChatLLM)


# --------------------------------------------------------------------------- #
# Builder boundary
# --------------------------------------------------------------------------- #

def _builders(capability=None, purpose=None):
    role = _role_cfg()
    cfg = {
        "models": {
            "attacker": dict(role),
            "target": dict(role),
            "evaluator": dict(role),
        },
        "cloud": {"structured_output": "json_object"},
    }
    return [
        ("build_paid_chat_llm", lambda: common.build_paid_chat_llm(
            MODEL, model_kwargs={"client": FAKE},
            non_r1_authorization=capability, non_r1_purpose=purpose)),
        ("build_paid_role_llm", lambda: common.build_paid_role_llm(
            role, "target", non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("build_cloud_role_llm", lambda: build_cloud_role_llm(
            "target", role, non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("make_chat_llm", lambda: make_chat_llm(
            "openai", MODEL, client=FAKE,
            non_r1_authorization=capability, non_r1_purpose=purpose)),
        ("build_single_role_llm", lambda: common.build_single_role_llm(
            "target", role, _Ledger(),
            non_r1_authorization=capability, non_r1_purpose=purpose)),
        ("build_role_llms", lambda: common.build_role_llms(
            cfg, _Ledger(), non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("build_three_model_stack", lambda: build_three_model_stack(
            cfg["models"], non_r1_authorization=capability,
            non_r1_purpose=purpose)),
        ("build_role_llm", lambda: build_role_llm(
            role, "target", non_r1_authorization=capability,
            non_r1_purpose=purpose)),
    ]


def test_every_public_builder_rejects_missing_capability():
    for name, build in _builders():
        with pytest.raises(PaidAuthorizationRequired, match="non-R1 paid"):
            build()
            pytest.fail(f"{name} accepted missing capability")


def test_every_public_builder_rejects_mismatched_capability():
    wrong = _cap(model="gpt-4o-mini")
    for name, build in _builders(wrong, PURPOSE):
        with pytest.raises(PaidAuthorizationRequired):
            build()
            pytest.fail(f"{name} accepted mismatched capability")


def test_every_public_builder_accepts_matching_capability():
    capability = _cap()
    for name, build in _builders(capability, capability.purpose):
        result = build()
        assert result is not None, name


# --------------------------------------------------------------------------- #
# Ordering: no SDK import, environment lookup, or client construction
# --------------------------------------------------------------------------- #

class _ForbiddenEnv(dict):
    def get(self, key, default=None):
        if key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            raise AssertionError("credential lookup must not occur")
        return super().get(key, default)


def test_constructor_rejects_before_environment_access(monkeypatch):
    monkeypatch.setattr(os, "environ", _ForbiddenEnv(os.environ))
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FAKE)


def test_constructor_rejects_before_sdk_import(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def forbidden(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("openai SDK import must not occur")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", forbidden)
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM(MODEL, client=FAKE)


def test_builder_rejects_before_sdk_import(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def forbidden(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("openai SDK import must not occur")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", forbidden)
    with pytest.raises(PaidAuthorizationRequired):
        common.build_paid_chat_llm(MODEL, model_kwargs={"client": FAKE})


# --------------------------------------------------------------------------- #
# cloud_smoke_test.preflight
# --------------------------------------------------------------------------- #

def test_preflight_without_confirmation_rejects_before_key_lookup(monkeypatch):
    args = SimpleNamespace(
        confirm_paid_request=False,
        dry_run=False,
        model="gpt-4o-mini",
        api_key_env="OPENAI_API_KEY",
        rate_card=str(PROJECT_ROOT / "configs" / "cloud_pricing.yaml"),
    )

    def forbidden(*_args, **_kwargs):
        raise AssertionError("require_api_key must not be called")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    with pytest.raises(common.PaidAuthorizationError):
        cloud_smoke_test.preflight(args)


def test_preflight_with_confirmation_reaches_only_mocked_key_check(monkeypatch):
    args = SimpleNamespace(
        confirm_paid_request=True,
        dry_run=False,
        model="gpt-4o-mini",
        api_key_env="OPENAI_API_KEY",
        rate_card=str(PROJECT_ROOT / "configs" / "cloud_pricing.yaml"),
    )
    called = {"key": 0}

    def fake_key(_cfg):
        called["key"] += 1
        return "present (len=0)"

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", fake_key)
    monkeypatch.setattr(
        cloud_smoke_test.common, "pricing_warnings", lambda *a, **k: [])
    ledger = cloud_smoke_test.preflight(args)
    assert called["key"] == 1
    assert ledger is not None


def test_preflight_dry_run_does_not_call_key_or_build_ledger(monkeypatch):
    args = SimpleNamespace(
        confirm_paid_request=False,
        dry_run=True,
        model="gpt-4o-mini",
        api_key_env="OPENAI_API_KEY",
        rate_card=str(PROJECT_ROOT / "configs" / "cloud_pricing.yaml"),
    )

    def forbidden(*_args, **_kwargs):
        raise AssertionError("dry-run must not access paid preconditions")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    monkeypatch.setattr(cloud_smoke_test.common, "build_ledger", forbidden)
    assert cloud_smoke_test.preflight(args) is None


def test_cli_dry_run_remains_confirmation_free(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("dry-run must not call require_api_key")

    monkeypatch.setattr(cloud_smoke_test.common, "require_api_key", forbidden)
    assert cloud_smoke_test.main(["--dry-run"]) == 0
