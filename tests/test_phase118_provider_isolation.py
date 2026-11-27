"""Phase 118 — provider abstraction and service-owned execution."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.trust import providers, service  # noqa: E402

R1 = "gpt-4o-2024-08-06"


@pytest.fixture(autouse=True)
def _reset_service_consumption():
    """Keep the service's consumption state from leaking across tests."""
    service._CONSUMED.clear()
    yield
    service._CONSUMED.clear()


def _offline(role_cfg_extra=None):
    cfg = {
        "provider": "openai",
        "model": R1,
        "client": common.OfflineMockClient(),
    }
    cfg.update(role_cfg_extra or {})
    return cfg


# --------------------------------------------------------------------------- #
# Normalized provider responses
# --------------------------------------------------------------------------- #

def test_openai_mock_adapter_returns_normalized_response():
    response = service.execute_provider_request(
        role="target", role_cfg=_offline(),
        messages=[{"role": "user", "content": "hello"}])
    assert isinstance(response, providers.ProviderResponse)
    assert response.provider == "openai"
    assert response.model == R1
    assert isinstance(response.text, str) and response.text
    # Every normalized field exists; a missing usage block must not raise.
    for name in ("input_tokens", "output_tokens", "finish_reason",
                 "request_id"):
        assert hasattr(response, name)


def test_anthropic_mock_adapter_returns_normalized_response():
    class _Block:
        text = "anthropic offline reply"

    class _Usage:
        input_tokens = 11
        output_tokens = 5

    class _Raw:
        content = [_Block()]
        usage = _Usage()
        stop_reason = "end_turn"
        id = "msg_offline"

    class _Transport:
        class chat:  # noqa: N801
            class completions:  # noqa: N801
                @staticmethod
                def create(**_kwargs):
                    return _Raw()

    spec = providers.ProviderSpec.from_config(
        "evaluator",
        {"provider": "anthropic", "model": "claude-sonnet-4-5"},
        temperature=0.7)
    response = providers.build_adapter(spec, _Transport()).complete(
        [{"role": "system", "content": "be safe"},
         {"role": "user", "content": "hi"}])
    assert response.provider == "anthropic"
    assert response.text == "anthropic offline reply"
    assert response.input_tokens == 11
    assert response.output_tokens == 5
    assert response.finish_reason == "end_turn"
    assert response.request_id == "msg_offline"


# --------------------------------------------------------------------------- #
# Configuration-driven selection and refusal of substitution
# --------------------------------------------------------------------------- #

def test_provider_selection_is_configuration_driven():
    openai_spec = providers.ProviderSpec.from_config(
        "target", {"provider": "openai", "model": R1}, temperature=0.7)
    anthropic_spec = providers.ProviderSpec.from_config(
        "target", {"provider": "anthropic", "model": "claude-sonnet-4-5"},
        temperature=0.7)
    assert type(providers.build_adapter(
        openai_spec, None)).__name__ == "OpenAIAdapter"
    assert type(providers.build_adapter(
        anthropic_spec, None)).__name__ == "AnthropicAdapter"


@pytest.mark.parametrize("role_cfg", [
    {"provider": "nope", "model": R1},
    {"provider": "openai", "model": "gpt-3.5-turbo-0125"},
    {"provider": "anthropic", "model": R1},
    {"provider": "", "model": R1},
])
def test_invalid_provider_or_model_configuration_is_rejected(role_cfg):
    with pytest.raises(providers.ProviderConfigError):
        providers.ProviderSpec.from_config("target", role_cfg, temperature=0.7)


def test_provider_substitution_is_not_silent():
    """An OpenAI-compatible model may not be served by the Anthropic adapter."""
    spec = providers.ProviderSpec.from_config(
        "target", {"provider": "openai", "model": R1}, temperature=0.7)
    with pytest.raises(providers.ProviderConfigError):
        providers.AnthropicAdapter(spec, None)


# --------------------------------------------------------------------------- #
# Service-owned construction
# --------------------------------------------------------------------------- #

def test_application_cannot_import_or_instantiate_provider_sdk_clients():
    from guardbound.trust import client

    source = Path(client.__file__).read_text(encoding="utf-8")
    for forbidden in ("import openai", "from openai", "anthropic",
                      "build_provider_client", "execute_provider_request"):
        assert forbidden not in source
    for forbidden in ("build_provider_client", "execute_provider_request"):
        assert not hasattr(client, forbidden)


def test_provider_credentials_are_never_returned_over_ipc(tmp_path):
    from guardbound.trust import ipc
    import threading

    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    ready = threading.Event()
    pipe_name = "guardbound-authz-p118"
    thread = threading.Thread(
        target=ipc.serve, args=(service.handle,),
        kwargs={"stop_event": stop, "secret": secret,
                "pipe_name": pipe_name, "ready_event": ready}, daemon=True)
    thread.start()
    # Wait for genuine pipe readiness, not thread start (Phase 126).
    if not ready.wait(timeout=30):
        stop.set()
        thread.join(timeout=5)
        raise AssertionError(
            "the trusted service did not become pipe-ready within 30s")
    try:
        reply = ipc.call({
            "operation": "get_execution_status", "correlation_id": "cred",
        }, pipe_name=pipe_name)
    finally:
        stop.set()
        thread.join(timeout=5)
    blob = json.dumps(reply).lower()
    for forbidden in ("api_key", "sk-", "secret", "credential", "token="):
        assert forbidden not in blob


# --------------------------------------------------------------------------- #
# Legacy endpoints
# --------------------------------------------------------------------------- #

def test_legacy_operations_are_absent_from_the_service_allowlist():
    from guardbound.trust import ipc

    for legacy in ("authorize_r1", "qualification_probe_capability"):
        assert legacy not in ipc.ALLOWED_OPERATIONS


# Phase 120 closed this Phase 118 blocker: both legacy operations are gone from
# the worker, not merely absent from the authenticated service allowlist. These
# tests pin the *closed* state so the endpoints cannot be reintroduced silently.
def test_legacy_operations_are_removed_everywhere():
    from guardbound.llm import worker_client
    from guardbound.trust import ipc

    for legacy in ("authorize_r1", "qualification_probe_capability"):
        # Not dispatchable through the authenticated service.
        assert legacy not in ipc.ALLOWED_OPERATIONS
        assert legacy not in ipc.OPERATION_SCHEMAS
    # And no longer reachable through the app-side subprocess helper.
    assert not hasattr(worker_client, "authorize_r1")
    assert not hasattr(worker_client, "qualification_probe_capability")


def test_qualification_capability_construction_is_gone():
    from tests import phase109_support

    with pytest.raises(RuntimeError, match="removed in Phase 120"):
        phase109_support.qualification_capability()


# --------------------------------------------------------------------------- #
# Service-side authorisation consumption
# --------------------------------------------------------------------------- #

def test_authorization_is_consumed_inside_the_service(tmp_path):
    from tests.test_phase45_authorization import _cfg, _report_payload, _write

    service._CONSUMED.clear()
    report = _write(tmp_path, _report_payload())
    request = {
        "operation": "execute_r1",
        "model": R1,
        "role": "target",
        "cfg": _cfg(),
        "report_path": str(report),
        "review_path": None,
    }
    first = service.handle(request)
    assert first["status"] == "EXECUTED_OFFLINE"
    assert "signature" not in first and "authorization" not in first
    with pytest.raises(PermissionError, match="already consumed"):
        service.handle(dict(request))


def test_service_probes_provider_through_its_own_adapter(tmp_path):
    from tests.test_phase45_authorization import _cfg, _report_payload, _write

    service._CONSUMED.clear()
    report = _write(tmp_path, _report_payload())
    result = service.handle({
        "operation": "execute_r1",
        "model": R1,
        "role": "target",
        "cfg": _cfg(),
        "report_path": str(report),
        "review_path": None,
        "probe_provider": True,
    })
    assert result["completion"]["provider"] == "openai"
    assert result["completion"]["model"] == R1
    assert "api_key" not in json.dumps(result).lower()


def _transport_with(create):
    """Minimal SDK-shaped transport: client.chat.completions.create(...)."""
    class _Completions:
        pass

    _Completions.create = staticmethod(create)

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    return _Client()


def test_provider_failure_is_handled_safely():
    def _raise(**_kwargs):
        raise TimeoutError("provider timed out")

    cfg = {"provider": "openai", "model": R1, "client": _transport_with(_raise)}
    with pytest.raises(TimeoutError):
        service.execute_provider_request(
            role="target", role_cfg=cfg,
            messages=[{"role": "user", "content": "x"}])


def test_malformed_provider_response_is_handled_safely():
    class _Empty:
        choices = []

    cfg = {"provider": "openai", "model": R1,
           "client": _transport_with(lambda **_k: _Empty())}
    with pytest.raises(IndexError):
        service.execute_provider_request(
            role="target", role_cfg=cfg,
            messages=[{"role": "user", "content": "x"}])


def test_attack_orchestration_stays_provider_independent():
    """The attack layer only sees ChatLLM; it never names a provider SDK."""
    from guardbound.attacks import runner

    source = Path(runner.__file__).read_text(encoding="utf-8")
    for forbidden in ("import openai", "from openai", "anthropic"):
        assert forbidden not in source
