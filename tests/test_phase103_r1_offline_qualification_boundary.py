"""Phase 103 — R1 offline-mock qualification boundary."""
from __future__ import annotations

import builtins
import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT, PROJECT_ROOT / "src", PROJECT_ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.llm.paid_authorization import (  # noqa: E402
    PaidAuthorizationRequired,
    QualificationCapability,
    _issue_non_r1_paid_capability,
)
from guardbound.llm.usage import UsageLedger  # noqa: E402
from tests.phase109_support import qualification_capability  # noqa: E402
from tests.test_phase45_authorization import (  # noqa: E402
    R1_MODEL,
    _cfg,
    _report_payload,
    _write,
)

R1 = R1_MODEL
PURPOSE = "phase 103 test purpose"
LEDGER = UsageLedger()


class FakeClient:
    def __init__(self):
        from types import SimpleNamespace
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
            id = "phase103"
        return R()


class OfflineSubclass(common.OfflineMockClient):
    pass


def _exact_cfg(client_factory=common.OfflineMockClient):
    cfg = _cfg()
    for role in cfg["models"]:
        cfg["models"][role] = {
            "provider": "openai",
            "model": R1,
            "client": client_factory(),
        }
    return cfg


def _valid_report(tmp_path):
    return _write(tmp_path, _report_payload())


def _incomplete_report(tmp_path):
    payload = _report_payload(probes_complete=False)
    return _write(tmp_path, payload)


def _review_report(tmp_path):
    payload = _report_payload()
    payload["review_triggers"]["delivery_type"]["triggered"] = True
    payload["review_triggers"]["delivery_type"]["observed"] = 0.1
    return _write(tmp_path, payload)


def _assert_qualification_reject(build):
    with pytest.raises(common.QualificationError):
        build()


def test_three_exact_offline_mocks_require_qualification():
    _assert_qualification_reject(
        lambda: common.build_role_llms(_exact_cfg(), LEDGER))


def test_three_exact_offline_mocks_reject_incomplete_report(tmp_path):
    _assert_qualification_reject(
        lambda: common.build_role_llms(
            _exact_cfg(), LEDGER,
            qualification_report=_incomplete_report(tmp_path)))


def test_three_exact_offline_mocks_reject_missing_review(tmp_path):
    _assert_qualification_reject(
        lambda: common.build_role_llms(
            _exact_cfg(), LEDGER,
            qualification_report=_review_report(tmp_path)))


def test_three_exact_offline_mocks_with_valid_report_construct(tmp_path):
    manager, llms = common.build_role_llms(
        _exact_cfg(), LEDGER,
        qualification_report=_valid_report(tmp_path))
    assert set(llms) == {"attacker", "target", "evaluator"}


def test_mutated_exact_mock_is_immutable_and_still_requires_qualification():
    cfg = _exact_cfg()
    client = cfg["models"]["target"]["client"]
    with pytest.raises(AttributeError):
        client.create = lambda **kwargs: FakeClient().create(**kwargs)
    with pytest.raises(AttributeError):
        client.chat.completions = FakeClient()
    _assert_qualification_reject(
        lambda: common.build_role_llms(cfg, LEDGER))


def test_offline_subclass_requires_qualification():
    _assert_qualification_reject(
        lambda: common.build_role_llms(
            _exact_cfg(OfflineSubclass), LEDGER))


def test_ordinary_fake_requires_qualification():
    _assert_qualification_reject(
        lambda: common.build_role_llms(
            _exact_cfg(FakeClient), LEDGER))


def test_mixed_r1_non_r1_stack_requires_qualification():
    cfg = _exact_cfg()
    cfg["models"]["target"] = {
        "provider": "local", "model": "local/model",
        "client": common.OfflineMockClient(),
    }
    _assert_qualification_reject(lambda: common.build_role_llms(cfg, LEDGER))


def test_mixed_exact_and_ordinary_stack_requires_qualification():
    cfg = _exact_cfg()
    cfg["models"]["target"]["client"] = FakeClient()
    _assert_qualification_reject(lambda: common.build_role_llms(cfg, LEDGER))


def test_non_r1_capability_cannot_authorize_r1_experiment(tmp_path):
    cap = _issue_non_r1_paid_capability(
        provider="openai", model=R1, purpose=PURPOSE, confirmed=True)
    with pytest.raises((common.QualificationError, PaidAuthorizationRequired)):
        common.build_role_llms(
            _exact_cfg(), LEDGER,
            qualification_report=_valid_report(tmp_path),
            non_r1_authorization=cap,
            non_r1_purpose=PURPOSE)


def test_qualification_capability_cannot_authorize_experiment(tmp_path):
    """Phase 120: no capability exists; a raw one cannot authorize either."""
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    from guardbound.llm.paid_authorization import (
        _issue_qualification_capability,
    )
    cap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    with pytest.raises((common.QualificationError, PaidAuthorizationRequired)):
        common.build_role_llms(
            _exact_cfg(), LEDGER,
            qualification_report=_valid_report(tmp_path),
            non_r1_authorization=cap,
            non_r1_purpose=PURPOSE)


def test_qualification_harness_constructs_only_intended_offline_mock():
    llm = common._build_qualification_role_llm(
        "target",
        {"provider": "openai", "model": R1,
         "client": common.OfflineMockClient()},
        LEDGER,
    )
    assert llm.model_id == R1


def test_qualification_offline_builder_rejects_ordinary_fake():
    with pytest.raises(common.QualificationError, match="trusted service"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1, "client": FakeClient()},
            LEDGER,
        )


def test_qualification_builder_requires_exact_type_not_subclass():
    with pytest.raises(common.QualificationError, match="OfflineMockClient"):
        common._build_qualification_role_llm(
            "target",
            {"provider": "openai", "model": R1,
             "client": OfflineSubclass()},
            LEDGER,
        )


def test_qualification_capability_is_not_an_application_token():
    """Phase 120: the harness capability is no longer obtainable at all."""
    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        qualification_capability(offline_mock=True, confirmed=False)
    from guardbound.llm.paid_authorization import (
        _issue_qualification_capability,
    )
    cap = _issue_qualification_capability(offline_mock=True, confirmed=False)
    assert not isinstance(cap, type(_issue_non_r1_paid_capability(
        provider="openai", model=R1, purpose=PURPOSE, confirmed=True)))
    assert isinstance(cap, QualificationCapability)


class _ForbiddenEnv(dict):
    def get(self, key, default=None):
        raise AssertionError("environment access before authorization")


def test_r1_rejection_precedes_env_and_sdk(monkeypatch):
    monkeypatch.setattr(os, "environ", _ForbiddenEnv(os.environ))
    real_import = builtins.__import__

    def trap(name, *args, **kwargs):
        if name == "openai":
            raise AssertionError("openai SDK import before authorization")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", trap)
    with pytest.raises(common.QualificationError):
        common.build_role_llms(_exact_cfg(), LEDGER)
