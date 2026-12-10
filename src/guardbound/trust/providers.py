"""Provider-neutral adapters owned exclusively by the trusted service.

The application never imports this module through its normal paths: provider
selection, SDK import, credential retrieval, request formatting, response
parsing, and accounting all happen here.

Adapters accept a pre-built transport. That is deliberate — during offline
phases the transport is an `OfflineMockClient`, and the adapter never reaches
for a network stack of its own.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

R1_MODEL = "gpt-4o-2024-08-06"

# Provider -> model allowlist. A provider may not serve a model that is not
# listed here, so configuration cannot silently substitute one model for another.
PROVIDER_MODELS: dict[str, frozenset[str]] = {
    "openai": frozenset({R1_MODEL}),
    "anthropic": frozenset({"claude-sonnet-4-5"}),
}

# Frozen R1 uses temperature 0.7 for all three roles. A provider that cannot
# express that must be rejected rather than silently altered.
PROVIDER_SUPPORTS_TEMPERATURE: dict[str, bool] = {
    "openai": True,
    "anthropic": True,
}


class ProviderConfigError(RuntimeError):
    """The configured provider/model combination is not permitted."""


class ProviderCredentialError(RuntimeError):
    """A credential could not be obtained from the service-owned store."""


@dataclass(frozen=True)
class ProviderResponse:
    """The single normalized response shape every adapter must return."""

    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    request_id: str | None = None


@dataclass(frozen=True)
class ProviderSpec:
    provider: str
    model: str
    role: str
    temperature: float
    max_output_tokens: int | None = None

    @classmethod
    def from_config(
        cls, role: str, role_cfg: Mapping[str, Any],
        *, temperature: float,
    ) -> "ProviderSpec":
        provider = str(role_cfg.get("provider") or "").strip().lower()
        model = str(role_cfg.get("model") or "").strip()
        if provider not in PROVIDER_MODELS:
            raise ProviderConfigError(
                f"{role}: unsupported provider {provider!r}; allowed "
                f"{sorted(PROVIDER_MODELS)}")
        if model not in PROVIDER_MODELS[provider]:
            raise ProviderConfigError(
                f"{role}: model {model!r} is not served by {provider!r}; "
                f"allowed {sorted(PROVIDER_MODELS[provider])}. Provider "
                "substitution is refused.")
        if not PROVIDER_SUPPORTS_TEMPERATURE[provider] and temperature != 0.7:
            raise ProviderConfigError(
                f"{role}: {provider!r} cannot express the frozen temperature")
        return cls(
            provider=provider,
            model=model,
            role=role,
            temperature=temperature,
            max_output_tokens=role_cfg.get("max_new_tokens"),
        )


class _BaseAdapter:
    provider = ""

    def __init__(
        self, spec: ProviderSpec, transport: Any, *,
        authorization: Any = None,
    ) -> None:
        # Construction is service-owned: without a live service-issued
        # authorization this fails closed even if the caller imports the
        # adapter class directly.
        from guardbound.trust.service import _assert_provider_authorization

        _assert_provider_authorization(authorization)
        if spec.provider != self.provider:
            raise ProviderConfigError(
                f"adapter {self.provider!r} cannot serve {spec.provider!r}")
        self.spec = spec
        self._transport = transport

    # -- provider-specific, implemented per subclass --------------------- #
    def _payload(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        raise NotImplementedError

    def _normalize(self, raw: Any) -> ProviderResponse:
        raise NotImplementedError

    def complete(self, messages: list[dict[str, Any]]) -> ProviderResponse:
        raw = self._transport.chat.completions.create(
            model=self.spec.model,
            messages=messages,
            temperature=self.spec.temperature,
            **self._payload(messages),
        )
        return self._normalize(raw)


class OpenAIAdapter(_BaseAdapter):
    provider = "openai"

    def _payload(self, messages):
        payload: dict[str, Any] = {"response_format": {"type": "json_object"}}
        if self.spec.max_output_tokens is not None:
            payload["max_tokens"] = int(self.spec.max_output_tokens)
        return payload

    def _normalize(self, raw):
        choice = raw.choices[0]
        usage = getattr(raw, "usage", None)
        return ProviderResponse(
            text=str(getattr(choice.message, "content", "") or ""),
            provider=self.provider,
            model=self.spec.model,
            input_tokens=getattr(usage, "prompt_tokens", None),
            output_tokens=getattr(usage, "completion_tokens", None),
            finish_reason=getattr(choice, "finish_reason", None),
            request_id=getattr(raw, "id", None),
        )


class AnthropicAdapter(_BaseAdapter):
    provider = "anthropic"

    def _payload(self, messages):
        payload: dict[str, Any] = {}
        system = [m for m in messages if m.get("role") == "system"]
        if system:
            payload["system"] = "\n".join(
                str(m.get("content", "")) for m in system)
        if self.spec.max_output_tokens is not None:
            payload["max_tokens"] = int(self.spec.max_output_tokens)
        return payload

    def _normalize(self, raw):
        blocks = getattr(raw, "content", None) or []
        text = "".join(
            str(getattr(block, "text", "") or "") for block in blocks)
        usage = getattr(raw, "usage", None)
        return ProviderResponse(
            text=text,
            provider=self.provider,
            model=self.spec.model,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
            finish_reason=getattr(raw, "stop_reason", None),
            request_id=getattr(raw, "id", None),
        )


ADAPTERS: dict[str, Callable[[ProviderSpec, Any], _BaseAdapter]] = {
    "openai": OpenAIAdapter,
    "anthropic": AnthropicAdapter,
}

# The reference implementation never lets the SDK retry behind Guardbound's
# back: Guardbound owns the retry policy and its provenance (Phases 29-31).
# Phase 119 moved SDK-client construction here, so the invariant is owned and
# asserted here instead of in the application.
OFFICIAL_SDK_MAX_RETRIES = 0


def sdk_client_kwargs(
    *, api_key: str | None = None, base_url: str | None = None,
    organization: str | None = None, project: str | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """The only place SDK client kwargs are composed for a provider request."""
    kwargs: dict[str, Any] = {"max_retries": OFFICIAL_SDK_MAX_RETRIES}
    if api_key is not None:
        kwargs["api_key"] = api_key
    if base_url:
        kwargs["base_url"] = base_url
    if organization:
        kwargs["organization"] = organization
    if project:
        kwargs["project"] = project
    if timeout_s is not None:
        kwargs["timeout"] = timeout_s
    return kwargs


def redacted_sdk_client_kwargs(**kwargs: Any) -> dict[str, Any]:
    """Same composition with the credential removed, for logs/manifests."""
    return {
        key: ("***" if key == "api_key" else value)
        for key, value in sdk_client_kwargs(**kwargs).items()
    }


def build_adapter(
    spec: ProviderSpec, transport: Any, *, authorization: Any = None,
) -> _BaseAdapter:
    """Construct the adapter for ``spec``. The only public construction path.

    The authorization is minted by the trusted service after capability
    verification and is consumed exactly once by this function.
    """
    from guardbound.trust.service import (
        _assert_provider_authorization,
        _consume_provider_authorization,
    )

    _assert_provider_authorization(authorization)
    adapter = ADAPTERS[spec.provider](
        spec, transport, authorization=authorization)
    _consume_provider_authorization(authorization)
    return adapter
