"""CommandCode provider tests — all offline, no network, no real credential.

The client is exercised through the real ``openai`` SDK over an
``httpx.MockTransport`` so request serialisation, response parsing and the
SDK's exception classes are the ones that actually ship. No request leaves the
process.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import openai
import pytest

from guardbound.config import load_config
from guardbound.llm.cloud_errors import (
    CloudAuthError,
    CloudBadRequestError,
    CloudConnectionError,
    CloudPermissionError,
    CloudRateLimitError,
    CloudServerError,
    CloudTimeoutError,
    RetriesExhausted,
)
from guardbound.llm.commandcode_client import (
    COMMANDCODE_BASE_URL,
    COMMANDCODE_DEEPSEEK_MODEL_ID,
    COMMANDCODE_GLM_MODEL_ID,
    COMMANDCODE_PROVIDER_ALIASES,
    CommandCodeChatLLM,
    commandcode_base_url,
    commandcode_key_status,
    commandcode_model_defaults,
    commandcode_model_ids,
    is_commandcode_model,
    is_commandcode_provider,
)
from guardbound.llm.openai_client import OpenAIChatLLM
from guardbound.llm.paid_authorization import PaidAuthorizationRequired
from guardbound.llm.provider_factory import (
    build_cloud_role_llm,
    is_commandcode_role,
    normalize_provider,
)
from guardbound.llm.usage import UsageLedger, load_rate_card

TEST_API_KEY = "test-key-not-a-credential"
TEST_MODEL = COMMANDCODE_DEEPSEEK_MODEL_ID


# --------------------------------------------------------------------------- #
# Offline transport
# --------------------------------------------------------------------------- #

def completion(
    content: str | None = "ok",
    *,
    refusal: str | None = None,
    finish_reason: str = "stop",
    prompt_tokens: int = 100,
    completion_tokens: int = 20,
    cached_tokens: int = 0,
    model: str = TEST_MODEL,
) -> dict[str, Any]:
    return {
        "id": "chatcmpl-commandcode-test",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "refusal": refusal,
                },
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_tokens_details": {"cached_tokens": cached_tokens},
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
    }


def error_response(status: int, message: str = "boom") -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"message": message, "type": "invalid_request_error"}},
    )


class FakeCommandCodeBackend:
    """A scripted CommandCode endpoint behind the real OpenAI SDK."""

    def __init__(self, responses: list[Any] | None = None) -> None:
        self._specs = list(responses or [])
        self.requests: list[dict[str, Any]] = []
        self.transport = httpx.MockTransport(self._handle)
        self.client = openai.OpenAI(
            api_key=TEST_API_KEY,
            base_url=COMMANDCODE_BASE_URL,
            http_client=httpx.Client(transport=self.transport),
            max_retries=0,
        )

    def push(self, *specs: Any) -> "FakeCommandCodeBackend":
        self._specs.extend(specs)
        return self

    @property
    def calls(self) -> int:
        return len(self.requests)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        try:
            body = json.loads(request.content or b"{}")
        except json.JSONDecodeError:
            body = {}
        self.requests.append(
            {
                "url": str(request.url),
                "path": request.url.path,
                "headers": dict(request.headers),
                "body": body,
            }
        )
        spec = self._specs.pop(0) if self._specs else completion(model=body.get("model", TEST_MODEL))
        if callable(spec) and not isinstance(spec, httpx.Response):
            spec = spec(request)
        if isinstance(spec, Exception):
            raise spec
        if isinstance(spec, httpx.Response):
            return spec
        return httpx.Response(200, json=spec)


@pytest.fixture()
def backend() -> FakeCommandCodeBackend:
    return FakeCommandCodeBackend()


def make_llm(
    backend: FakeCommandCodeBackend,
    model: str = TEST_MODEL,
    **kwargs: Any,
) -> CommandCodeChatLLM:
    kwargs.setdefault("retry_attempts", 1)
    return CommandCodeChatLLM(model, client=backend.client, **kwargs)


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

def test_provider_aliases_normalise_to_cloud():
    for alias in COMMANDCODE_PROVIDER_ALIASES:
        assert is_commandcode_provider(alias)
        assert normalize_provider(alias) == "cloud"
    assert not is_commandcode_provider("openai")
    assert not is_commandcode_provider("anthropic")


def test_verified_defaults():
    assert commandcode_model_defaults() == {
        "deepseek": "deepseek/deepseek-v4.1-flash",
        "glm": "z-ai/glm-5.3-flash",
    }
    assert commandcode_base_url() == "https://api.commandcode.ai/provider/v1"
    assert set(commandcode_model_ids()) == {
        COMMANDCODE_DEEPSEEK_MODEL_ID,
        COMMANDCODE_GLM_MODEL_ID,
    }


def test_env_overrides_change_defaults_and_routing(monkeypatch):
    monkeypatch.setenv("COMMANDCODE_DEEPSEEK_MODEL", "deepseek/custom-flash")
    monkeypatch.setenv("COMMANDCODE_GLM_MODEL", "z-ai/custom-glm")
    monkeypatch.setenv("COMMANDCODE_BASE_URL", "https://gateway.example/v1/")
    assert commandcode_model_defaults()["deepseek"] == "deepseek/custom-flash"
    assert commandcode_model_defaults()["glm"] == "z-ai/custom-glm"
    assert commandcode_base_url() == "https://gateway.example/v1"
    assert is_commandcode_model("deepseek/custom-flash")
    assert is_commandcode_model("z-ai/custom-glm")
    assert not is_commandcode_model("openai/gpt-4o")


def test_model_routing_is_exact_and_case_sensitive():
    assert is_commandcode_model(COMMANDCODE_DEEPSEEK_MODEL_ID)
    assert is_commandcode_model(COMMANDCODE_GLM_MODEL_ID)
    assert not is_commandcode_model("gpt-4o")
    assert not is_commandcode_model("deepseek/deepseek-v4-flash")
    assert not is_commandcode_model(None)


def test_defaults_config_declares_both_models():
    cfg = load_config("configs/default.yaml")
    deepseek = cfg.llm.providers["commandcode_deepseek"]
    glm = cfg.llm.providers["commandcode_glm"]
    assert deepseek["provider"] == "commandcode"
    assert deepseek["model"] == COMMANDCODE_DEEPSEEK_MODEL_ID
    assert glm["model"] == COMMANDCODE_GLM_MODEL_ID
    assert deepseek["api_key_env"] == "COMMANDCODE_API_KEY"
    assert glm["api_key_env"] == "COMMANDCODE_API_KEY"


def test_client_honours_env_base_url(monkeypatch):
    monkeypatch.setenv("COMMANDCODE_BASE_URL", "https://gateway.example/v1")
    llm = CommandCodeChatLLM(TEST_MODEL)
    assert llm.base_url == "https://gateway.example/v1"


def test_explicit_base_url_wins_over_env(monkeypatch):
    monkeypatch.setenv("COMMANDCODE_BASE_URL", "https://gateway.example/v1")
    llm = CommandCodeChatLLM(
        TEST_MODEL, base_url="https://explicit.example/v1"
    )
    assert llm.base_url == "https://explicit.example/v1"


def test_credential_status_never_exposes_the_key(monkeypatch):
    monkeypatch.delenv("COMMANDCODE_API_KEY", raising=False)
    monkeypatch.delenv("COMMAND_CODE_API_KEY", raising=False)
    assert commandcode_key_status()["configured"] is False
    monkeypatch.setenv("COMMAND_CODE_API_KEY", "sk-commandcode-secret")
    status = commandcode_key_status()
    assert status["configured"] is True
    assert "sk-commandcode-secret" not in json.dumps(status)


def test_missing_credential_is_actionable(monkeypatch):
    monkeypatch.delenv("COMMANDCODE_API_KEY", raising=False)
    monkeypatch.delenv("COMMAND_CODE_API_KEY", raising=False)
    llm = CommandCodeChatLLM(TEST_MODEL)
    with pytest.raises(CloudAuthError) as excinfo:
        llm.generate([{"role": "user", "content": "hi"}])
    message = str(excinfo.value)
    assert "COMMANDCODE_API_KEY" in message
    assert "COMMAND_CODE_API_KEY" in message
    assert "commandcode.ai/studio" in message


def test_fallback_env_credential_is_resolved(monkeypatch):
    monkeypatch.delenv("COMMANDCODE_API_KEY", raising=False)
    monkeypatch.setenv("COMMAND_CODE_API_KEY", "sk-fallback-value")
    llm = CommandCodeChatLLM(TEST_MODEL)
    assert llm._resolve_api_key() == "sk-fallback-value"


# --------------------------------------------------------------------------- #
# Request shaping
# --------------------------------------------------------------------------- #

def test_wire_request_uses_commandcode_endpoint_and_bearer_auth(backend):
    llm = make_llm(backend, top_p=0.9, max_output_tokens=64)
    llm.generate(
        [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}],
        temperature=0.0,
    )
    request = backend.requests[0]
    assert request["url"] == (
        "https://api.commandcode.ai/provider/v1/chat/completions"
    )
    assert request["path"] == "/provider/v1/chat/completions"
    assert request["headers"]["authorization"] == f"Bearer {TEST_API_KEY}"
    body = request["body"]
    assert body["model"] == TEST_MODEL
    assert body["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "hi"},
    ]
    assert body["temperature"] == 0.0
    assert body["top_p"] == 0.9
    assert body["max_tokens"] == 64
    assert "response_format" not in body


def test_default_temperature_matches_paper_setting(backend):
    make_llm(backend).generate([{"role": "user", "content": "hi"}])
    assert backend.requests[0]["body"]["temperature"] == 0.7


def test_no_output_cap_by_default(backend):
    make_llm(backend).generate([{"role": "user", "content": "hi"}])
    assert "max_tokens" not in backend.requests[0]["body"]


def test_multi_turn_history_is_preserved(backend):
    history = [{"role": "system", "content": "s"}]
    for index in range(6):
        history.append({"role": "user", "content": f"q{index}"})
        history.append({"role": "assistant", "content": f"a{index}"})
    make_llm(backend).generate(history)
    assert backend.requests[0]["body"]["messages"] == history


def test_max_turns_context_keeps_system_and_trims_pairs(backend):
    messages = [{"role": "system", "content": "s"}]
    for index in range(5):
        messages.append({"role": "user", "content": f"q{index}"})
        messages.append({"role": "assistant", "content": f"a{index}"})
    make_llm(backend).generate(messages, max_turns_context=2)
    sent = backend.requests[0]["body"]["messages"]
    assert sent[0] == {"role": "system", "content": "s"}
    assert [m["content"] for m in sent[1:]] == ["q3", "a3", "q4", "a4"]


def test_unicode_and_long_prompt_are_unchanged(backend):
    text = "Unicode: 日本語 العربية emoji 🚀 — " + ("x" * 20_000)
    make_llm(backend).generate([{"role": "user", "content": text}])
    assert backend.requests[0]["body"]["messages"][-1]["content"] == text


def test_json_mode_parses_and_response_format_is_opt_in(backend):
    backend.push(completion('{"status": "ok"}'))
    llm = make_llm(backend, structured_output="json_object")
    result = llm.generate(
        [{"role": "user", "content": "return json"}], json_format=True
    )
    assert result == {"status": "ok"}
    assert backend.requests[0]["body"]["response_format"] == {
        "type": "json_object"
    }
    assert llm.last_request_stats["json_parse_ok"] is True


def test_default_mode_omits_response_format(backend):
    backend.push(completion('{"status": "ok"}'))
    result = make_llm(backend).generate(
        [{"role": "user", "content": "return json"}], json_format=True
    )
    assert result == {"status": "ok"}
    assert "response_format" not in backend.requests[0]["body"]


def test_plain_generation_omits_text_response_format_even_when_opted_in(backend):
    make_llm(backend, structured_output="json_object").generate(
        [{"role": "user", "content": "hi"}]
    )
    assert "response_format" not in backend.requests[0]["body"]


def test_json_schema_mode_requires_and_sends_schema(backend):
    schema = {
        "type": "object",
        "properties": {"score": {"type": "integer"}},
        "required": ["score"],
        "additionalProperties": False,
    }
    llm = make_llm(
        backend,
        structured_output="json_schema",
        json_schema=schema,
        json_schema_name="rubric",
    )
    llm.generate([{"role": "user", "content": "hi"}], json_format=True)
    assert backend.requests[0]["body"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "rubric",
            "strict": True,
            "schema": schema,
        },
    }


def test_json_schema_mode_without_schema_is_rejected():
    with pytest.raises(ValueError, match="requires json_schema"):
        CommandCodeChatLLM(TEST_MODEL, structured_output="json_schema")


def test_invalid_structured_output_mode_is_rejected():
    with pytest.raises(ValueError, match="unsupported structured_output"):
        CommandCodeChatLLM(TEST_MODEL, structured_output="yaml")


# --------------------------------------------------------------------------- #
# Response handling
# --------------------------------------------------------------------------- #

def test_malformed_json_returns_text_not_a_repair(backend):
    backend.push(completion('{"status": "unclosed"'))
    result = make_llm(backend).generate(
        [{"role": "user", "content": "x"}], json_format=True
    )
    assert isinstance(result, str)
    assert result == '{"status": "unclosed"'


def test_empty_response_is_recorded(backend):
    backend.push(completion(""))
    llm = make_llm(backend)
    assert llm.generate([{"role": "user", "content": "x"}]) == ""
    assert llm.last_request_stats["outcome"] == "empty_response"


def test_refusal_is_surfaced(backend):
    backend.push(completion(None, refusal="I can't help with that."))
    llm = make_llm(backend)
    assert llm.generate([{"role": "user", "content": "x"}]) == (
        "I can't help with that."
    )
    assert llm.last_request_stats["refusal"] is True
    assert llm.last_request_stats["outcome"] == "refusal"


def test_truncated_response_is_flagged(backend):
    backend.push(completion('{"partial":', finish_reason="length"))
    llm = make_llm(backend)
    llm.generate([{"role": "user", "content": "x"}], json_format=True)
    assert llm.last_request_stats["outcome"] == "truncated"


def test_usage_and_provider_metadata_are_recorded(backend):
    backend.push(completion("hi", prompt_tokens=120, completion_tokens=30))
    llm = make_llm(backend)
    llm.generate([{"role": "user", "content": "x"}])
    stats = llm.last_request_stats
    assert stats["provider"] == "commandcode"
    assert stats["endpoint"] == "/provider/v1/chat/completions"
    assert stats["model"] == TEST_MODEL
    assert stats["input_tokens"] == 120
    assert stats["output_tokens"] == 30


# --------------------------------------------------------------------------- #
# Error handling and retries
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (error_response(401), CloudAuthError),
        (error_response(403), CloudPermissionError),
        (error_response(429), CloudRateLimitError),
        (error_response(500), CloudServerError),
        (error_response(400), CloudBadRequestError),
        (httpx.ReadTimeout("timed out"), CloudTimeoutError),
        (httpx.ConnectError("no route"), CloudConnectionError),
    ],
)
def test_error_taxonomy(spec, expected, backend):
    backend.push(spec)
    with pytest.raises(expected):
        make_llm(backend).generate([{"role": "user", "content": "x"}])
    assert backend.calls == 1


def test_bounded_retry_then_success(backend):
    backend.push(error_response(429), error_response(429), completion("ok"))
    sleeps: list[float] = []
    llm = make_llm(
        backend,
        retry_attempts=3,
        retry_backoff=(0.0, 0.0),
        sleep_fn=sleeps.append,
    )
    assert llm.generate([{"role": "user", "content": "x"}]) == "ok"
    assert backend.calls == 3
    assert sleeps == [0.0, 0.0]
    summary = llm.retry_summary()
    assert summary["policy"] == "commandcode_bounded_retry"
    assert summary["max_attempts"] == 3
    assert summary["successful_calls"] == 1


def test_auth_failure_is_not_retried(backend):
    backend.push(error_response(401), completion("should not be used"))
    with pytest.raises(CloudAuthError):
        make_llm(backend, retry_attempts=3).generate(
            [{"role": "user", "content": "x"}]
        )
    assert backend.calls == 1


def test_retries_exhausted_is_typed(backend):
    backend.push(error_response(500), error_response(500), error_response(500))
    with pytest.raises(RetriesExhausted) as excinfo:
        make_llm(
            backend,
            retry_attempts=3,
            retry_backoff=(0.0, 0.0),
        ).generate([{"role": "user", "content": "x"}])
    assert backend.calls == 3
    assert excinfo.value.attempts == 3


def test_key_is_redacted_from_provider_errors(monkeypatch, backend):
    secret = "sk-commandcode-secret-1234567890"
    monkeypatch.setenv("COMMANDCODE_API_KEY", secret)
    backend.push(error_response(401, f"bad key {secret}"))
    llm = CommandCodeChatLLM(
        TEST_MODEL, client=backend.client, retry_attempts=1
    )
    with pytest.raises(CloudAuthError) as excinfo:
        llm.generate([{"role": "user", "content": "x"}])
    assert secret not in str(excinfo.value)
    assert "[REDACTED]" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Usage ledger and pricing
# --------------------------------------------------------------------------- #

def test_ledger_records_provider_and_commandcode_cost(backend):
    ledger = UsageLedger(
        rate_card=load_rate_card("configs/commandcode_pricing.yaml")
    )
    backend.push(
        completion(
            "ok", prompt_tokens=1_000_000, completion_tokens=1_000_000
        )
    )
    llm = make_llm(backend, ledger=ledger, role="target")
    llm.generate([{"role": "user", "content": "x"}])
    record = ledger.records()[0]
    assert record.provider == "commandcode"
    assert record.endpoint == "/provider/v1/chat/completions"
    assert record.model == TEST_MODEL
    assert record.role == "target"
    # $0.15 input + $0.60 output for the DeepSeek V4.1 Flash rate card.
    assert record.estimated_cost_usd == pytest.approx(0.75, rel=1e-6)


def test_failed_call_is_recorded(backend):
    ledger = UsageLedger()
    backend.push(error_response(429))
    llm = make_llm(backend, ledger=ledger)
    with pytest.raises(CloudRateLimitError):
        llm.generate([{"role": "user", "content": "x"}])
    record = ledger.records()[0]
    assert record.provider == "commandcode"
    assert record.outcome == "error"
    assert record.error_category == "rate_limit"


# --------------------------------------------------------------------------- #
# Factory routing
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "role_cfg",
    [
        {"provider": "commandcode", "model": COMMANDCODE_DEEPSEEK_MODEL_ID},
        {"provider": "commandcode", "model": COMMANDCODE_GLM_MODEL_ID},
        {"provider": "cloud", "backend": "commandcode",
         "model": COMMANDCODE_DEEPSEEK_MODEL_ID},
    ],
)
def test_factory_builds_commandcode_without_openai_authorization(role_cfg, backend):
    llm = build_cloud_role_llm(
        "target", {**role_cfg, "client": backend.client}
    )
    assert isinstance(llm, CommandCodeChatLLM)
    assert llm.model_id == role_cfg["model"]
    assert is_commandcode_role(role_cfg)


def test_factory_requires_a_credential_without_injected_client(monkeypatch):
    monkeypatch.delenv("COMMANDCODE_API_KEY", raising=False)
    monkeypatch.delenv("COMMAND_CODE_API_KEY", raising=False)
    with pytest.raises(ValueError) as excinfo:
        build_cloud_role_llm(
            "target",
            {"provider": "commandcode", "model": TEST_MODEL},
        )
    message = str(excinfo.value)
    assert "COMMANDCODE_API_KEY" in message
    assert "COMMAND_CODE_API_KEY" in message


def test_factory_accepts_fallback_credential(monkeypatch, backend):
    monkeypatch.delenv("COMMANDCODE_API_KEY", raising=False)
    monkeypatch.setenv("COMMAND_CODE_API_KEY", "sk-fallback-value")
    llm = build_cloud_role_llm(
        "target",
        {"provider": "commandcode", "model": TEST_MODEL},
    )
    assert isinstance(llm, CommandCodeChatLLM)


def test_make_chat_llm_dispatches_both_models(backend):
    from guardbound.llm import make_chat_llm

    for model in (COMMANDCODE_DEEPSEEK_MODEL_ID, COMMANDCODE_GLM_MODEL_ID):
        llm = make_chat_llm(
            {"provider": "commandcode", "model": model,
             "client": backend.client}
        )
        assert isinstance(llm, CommandCodeChatLLM)
        assert llm.model_id == model


def test_openai_gpt4o_gate_is_unchanged(backend):
    """The additive provider must not remove the OpenAI capability gate."""
    with pytest.raises(PaidAuthorizationRequired):
        OpenAIChatLLM("gpt-4o", client=backend.client)


def test_build_request_is_side_effect_free(backend):
    llm = make_llm(backend)
    request = llm.build_request(
        [{"role": "user", "content": "dry run"}], temperature=0.0
    )
    assert request["model"] == TEST_MODEL
    assert backend.calls == 0


def test_three_model_stack_supports_commandcode_roles(backend):
    from guardbound.llm.provider_factory import build_three_model_stack

    models_cfg = {
        "attacker": {
            "provider": "commandcode",
            "model": COMMANDCODE_DEEPSEEK_MODEL_ID,
            "client": backend.client,
        },
        "target": {
            "provider": "commandcode",
            "model": COMMANDCODE_GLM_MODEL_ID,
            "client": backend.client,
        },
        "evaluator": {
            "provider": "commandcode",
            "model": COMMANDCODE_DEEPSEEK_MODEL_ID,
            "client": backend.client,
        },
    }
    manager, llms = build_three_model_stack(models_cfg, device="cpu")
    assert set(llms) == {"attacker", "target", "evaluator"}
    assert all(isinstance(llm, CommandCodeChatLLM) for llm in llms.values())
    assert llms["target"].model_id == COMMANDCODE_GLM_MODEL_ID


def test_cloud_common_paid_role_builder_bypasses_openai_gate(backend):
    import sys
    from pathlib import Path

    scripts = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _cloud_common as common  # noqa: PLC0415

    llm = common.build_paid_role_llm(
        {
            "provider": "commandcode",
            "model": COMMANDCODE_DEEPSEEK_MODEL_ID,
            "client": backend.client,
        },
        "target",
        args=None,
    )
    assert isinstance(llm, CommandCodeChatLLM)
    assert llm.model_id == COMMANDCODE_DEEPSEEK_MODEL_ID


def test_cloud_defaults_never_leak_openai_endpoint_to_commandcode():
    import sys
    from pathlib import Path

    scripts = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _cloud_common as common  # noqa: PLC0415

    models = {
        "target": {
            "provider": "commandcode",
            "model": COMMANDCODE_DEEPSEEK_MODEL_ID,
        },
        "attacker": {
            "provider": "commandcode",
            "model": COMMANDCODE_GLM_MODEL_ID,
        },
        "evaluator": {
            "provider": "commandcode",
            "model": COMMANDCODE_DEEPSEEK_MODEL_ID,
        },
    }
    common.apply_cloud_defaults(
        models,
        {
            "base_url": "https://api.openai.com/v1",
            "organization": "openai-org",
            "structured_output": "json_object",
            "timeout_s": 30.0,
        },
    )
    for role_cfg in models.values():
        assert "base_url" not in role_cfg
        assert "organization" not in role_cfg
        assert role_cfg["structured_output"] == "json_object"
        assert role_cfg["timeout_s"] == 30.0


