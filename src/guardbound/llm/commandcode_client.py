"""CommandCode Provider API backend (OpenAI Chat Completions wire).

Verified against the official CommandCode Provider API documentation on
2026-12-13:

* Base URL: ``https://api.commandcode.ai/provider/v1``
* Chat endpoint: ``POST /v1/chat/completions`` (OpenAI Chat Completions schema)
* Authentication: ``Authorization: Bearer <COMMANDCODE_API_KEY>``
* Live model catalog: ``GET /v1/models``
* Verified model ids (with ``/chat/completions`` in ``supported_endpoints``):
    - ``deepseek/deepseek-v4.1-flash``  (DeepSeek V4.1 Flash, 1,000,000 ctx)
    - ``z-ai/glm-5.3-flash``            (GLM-5.3 Flash, 1,048,576 ctx)

Design notes
------------
This client is a thin subclass of :class:`OpenAIChatLLM`: the request shape,
bounded retry loop, typed error taxonomy, usage ledger and response extraction
are shared, so the two providers cannot drift apart silently. Only provider
identity and CommandCode-specific defaults differ.

* **No OpenAI paid-authorization gate.** The Phase 45/99 capability model
  authorizes OpenAI API spending. CommandCode bills its own account, so its
  roles are intentionally not wrapped in that gate; GPT-4o's gate is untouched.
* **No ``response_format`` by default.** The Prompt subjects in this repository
  explicitly request JSON when they need it, and the upstream model support for
  ``response_format`` is not documented per model. The default therefore sends
  no format field (maximum compatibility); ``structured_output="json_object"``
  or ``"json_schema"`` remains available as an explicit opt-in.
* **Bounded retries.** Three attempts with a 2 s / 4 s backoff. Authentication,
  permission, invalid-request, context-length and content-filter failures are
  never retried (shared ``NON_RETRYABLE_CATEGORIES``).
* **Credential environment.** ``COMMANDCODE_API_KEY`` is the primary variable;
  the official CLI/CI variable ``COMMAND_CODE_API_KEY`` is accepted as a
  fallback. Neither value is ever logged or echoed.
"""
from __future__ import annotations

import os
from typing import Any, Sequence

from ..logging_utils import get_logger
from .cloud_errors import describe_api_key
from .openai_client import (
    STRUCTURED_OUTPUT_JSON_OBJECT,
    STRUCTURED_OUTPUT_JSON_SCHEMA,
    STRUCTURED_OUTPUT_MODES,
    STRUCTURED_OUTPUT_NONE,
    OpenAIChatLLM,
)

logger = get_logger(__name__)

COMMANDCODE_PROVIDER_NAME = "commandcode"
COMMANDCODE_DISPLAY_NAME = "CommandCode"

COMMANDCODE_BASE_URL = "https://api.commandcode.ai/provider/v1"
COMMANDCODE_CHAT_COMPLETIONS_ENDPOINT = "/provider/v1/chat/completions"

COMMANDCODE_API_KEY_ENV = "COMMANDCODE_API_KEY"
COMMANDCODE_API_KEY_ENV_FALLBACKS = ("COMMAND_CODE_API_KEY",)
COMMANDCODE_BASE_URL_ENV = "COMMANDCODE_BASE_URL"
COMMANDCODE_DEEPSEEK_MODEL_ENV = "COMMANDCODE_DEEPSEEK_MODEL"
COMMANDCODE_GLM_MODEL_ENV = "COMMANDCODE_GLM_MODEL"

#: Official ids, verified from https://api.commandcode.ai/provider/v1/models.
COMMANDCODE_DEEPSEEK_MODEL_ID = "deepseek/deepseek-v4.1-flash"
COMMANDCODE_GLM_MODEL_ID = "z-ai/glm-5.3-flash"
COMMANDCODE_VERIFIED_MODELS: dict[str, dict[str, Any]] = {
    COMMANDCODE_DEEPSEEK_MODEL_ID: {
        "name": "DeepSeek V4.1 Flash (latest)",
        "context_length": 1_000_000,
        "supported_endpoints": ("/chat/completions", "/responses", "/messages"),
    },
    COMMANDCODE_GLM_MODEL_ID: {
        "name": "GLM-5.3 Flash",
        "context_length": 1_048_576,
        "supported_endpoints": ("/chat/completions", "/messages"),
    },
}

COMMANDCODE_PROVIDER_ALIASES = (
    "commandcode",
    "command-code",
    "command_code",
    "cmd",
)

#: Conservative default: no output cap, matching the repository's GPT-4o path.
COMMANDCODE_TIMEOUT_S = 120.0
COMMANDCODE_RETRY_ATTEMPTS = 3
COMMANDCODE_RETRY_BACKOFF_SECONDS: tuple[float, ...] = (2.0, 4.0)
COMMANDCODE_STRUCTURED_OUTPUT_DEFAULT = STRUCTURED_OUTPUT_NONE


# --------------------------------------------------------------------------- #
# Configuration helpers
# --------------------------------------------------------------------------- #

def commandcode_base_url() -> str:
    """The configured API root, without a trailing slash."""
    return (os.environ.get(COMMANDCODE_BASE_URL_ENV) or COMMANDCODE_BASE_URL).rstrip("/")


def commandcode_model_defaults() -> dict[str, str]:
    """Default model ids for each requested model, honouring env overrides."""
    return {
        "deepseek": (
            os.environ.get(COMMANDCODE_DEEPSEEK_MODEL_ENV)
            or COMMANDCODE_DEEPSEEK_MODEL_ID
        ),
        "glm": (
            os.environ.get(COMMANDCODE_GLM_MODEL_ENV)
            or COMMANDCODE_GLM_MODEL_ID
        ),
    }


def commandcode_model_ids() -> tuple[str, ...]:
    """The model ids this installation routes to CommandCode."""
    ids = list(COMMANDCODE_VERIFIED_MODELS)
    ids.extend(commandcode_model_defaults().values())
    return tuple(dict.fromkeys(ids))


def is_commandcode_model(model_id: Any) -> bool:
    """True when a model id is explicitly routed to the CommandCode provider.

    Exact matching keeps unrelated ``vendor/model`` ids from being captured by
    a broad prefix rule. Env overrides extend the set without a code change.
    """
    if not isinstance(model_id, str):
        return False
    return model_id.strip() in set(commandcode_model_ids())


def is_commandcode_provider(provider: Any) -> bool:
    """True for the accepted spellings of the CommandCode provider name."""
    return (
        isinstance(provider, str)
        and provider.strip().lower() in COMMANDCODE_PROVIDER_ALIASES
    )


def commandcode_key_status() -> dict[str, Any]:
    """Credential presence for reports, containing no part of the key."""
    primary = os.environ.get(COMMANDCODE_API_KEY_ENV)
    fallback = os.environ.get(COMMANDCODE_API_KEY_ENV_FALLBACKS[0])
    active = COMMANDCODE_API_KEY_ENV if primary else (
        COMMANDCODE_API_KEY_ENV_FALLBACKS[0] if fallback else None
    )
    return {
        "env": active,
        "status": describe_api_key(primary or fallback),
        "configured": bool(primary or fallback),
    }


class CommandCodeChatLLM(OpenAIChatLLM):
    """``ChatLLM`` backed by the CommandCode Provider API.

    Parameters mirror :class:`OpenAIChatLLM`. The key is read from
    ``api_key_env`` first and then from ``api_key_env_fallbacks``.
    """

    name = COMMANDCODE_PROVIDER_NAME
    provider_name = COMMANDCODE_PROVIDER_NAME
    display_name = COMMANDCODE_DISPLAY_NAME
    endpoint = COMMANDCODE_CHAT_COMPLETIONS_ENDPOINT
    retry_policy_name = "commandcode_bounded_retry"
    retry_policy_version = "commandcode-2026-12"

    def __init__(
        self,
        model_id: str,
        api_key_env: str = COMMANDCODE_API_KEY_ENV,
        *,
        api_key_env_fallbacks: Sequence[str] | None = None,
        base_url: str | None = None,
        timeout_s: float | None = None,
        max_output_tokens: int | None = None,
        top_p: float | None = None,
        structured_output: str | None = None,
        json_schema: dict[str, Any] | None = None,
        json_schema_name: str = "guardbound_output",
        role: str = "",
        ledger=None,
        client: Any | None = None,
        api_key: str | None = None,
        supports_temperature: bool | None = True,
        require_exact_response_model: bool = False,
        retry_attempts: int = COMMANDCODE_RETRY_ATTEMPTS,
        retry_backoff: Sequence[float] | None = None,
        sleep_fn=None,
    ) -> None:
        if not model_id:
            raise ValueError("model_id is required for CommandCodeChatLLM")

        mode = (structured_output or COMMANDCODE_STRUCTURED_OUTPUT_DEFAULT).strip().lower()
        if mode not in STRUCTURED_OUTPUT_MODES:
            raise ValueError(
                f"unsupported structured_output {structured_output!r}; "
                f"supported: {list(STRUCTURED_OUTPUT_MODES)}"
            )
        if mode == STRUCTURED_OUTPUT_JSON_SCHEMA and not json_schema:
            raise ValueError(
                "structured_output='json_schema' requires json_schema"
            )

        self.api_key_env = api_key_env
        self.api_key_env_fallbacks = tuple(
            api_key_env_fallbacks
            if api_key_env_fallbacks is not None
            else COMMANDCODE_API_KEY_ENV_FALLBACKS
        )

        # The shared client's qualification/R1 fields are irrelevant here, but
        # they must exist because the shared ``generate`` path consults them.
        object.__setattr__(self, "_qualification_probe", False)
        object.__setattr__(self, "_qualification_client", None)
        object.__setattr__(self, "_qualification_lock", False)
        object.__setattr__(self, "_r1_authorization_mode", None)
        self._paid_authorization = None
        self._paid_purpose = None

        self._initialize(
            model_id=model_id,
            api_key_env=api_key_env,
            base_url=base_url or commandcode_base_url(),
            timeout_s=(
                COMMANDCODE_TIMEOUT_S if timeout_s is None else timeout_s
            ),
            max_output_tokens=max_output_tokens,
            top_p=top_p,
            structured_output=mode,
            json_schema=json_schema,
            json_schema_name=json_schema_name,
            role=role,
            ledger=ledger,
            client=client,
            api_key=api_key,
            supports_temperature=supports_temperature,
            require_exact_response_model=require_exact_response_model,
            retry_attempts=retry_attempts,
            retry_backoff=(
                COMMANDCODE_RETRY_BACKOFF_SECONDS
                if retry_backoff is None
                else retry_backoff
            ),
            sleep_fn=sleep_fn,
        )
        if model_id not in COMMANDCODE_VERIFIED_MODELS:
            logger.warning(
                "%s model %r is not in the verified catalog snapshot; the "
                "request will be sent with that id exactly as configured",
                self.display_name, model_id,
            )

    # -- credentials ---------------------------------------------------- #

    def _resolve_api_key(self) -> str | None:
        if self._explicit_api_key:
            return self._explicit_api_key
        for env_name in (self.api_key_env, *self.api_key_env_fallbacks):
            if not env_name:
                continue
            value = os.environ.get(env_name)
            if value:
                return value
        return None

    def _missing_api_key_message(self) -> str:
        names = " or ".join(
            name for name in (self.api_key_env, *self.api_key_env_fallbacks) if name
        )
        return (
            f"{names} is not set, so the {self.display_name} provider cannot "
            f"authenticate ({commandcode_key_status()['status']}). Create a key "
            f"at https://commandcode.ai/studio/ and export it as "
            f"{COMMANDCODE_API_KEY_ENV}, or set the role to the local provider."
        )

    # -- request shaping ------------------------------------------------ #

    def _response_format(self, json_format: bool) -> dict[str, Any] | None:
        """Send a format field only when it was explicitly opted into.

        Default ``structured_output="none"`` means no ``response_format`` at
        all. ``json_object`` / ``json_schema`` are opt-in and only sent for
        ``json_format=True``; unlike the OpenAI path we do not request
        ``{"type": "text"}`` for plain generation, because the CommandCode
        gateway documents the OpenAI schema but not per-model text-format
        support.
        """
        if self.structured_output == STRUCTURED_OUTPUT_NONE:
            return None
        if not json_format:
            return None
        if self.structured_output == STRUCTURED_OUTPUT_JSON_SCHEMA:
            return {
                "type": "json_schema",
                "json_schema": {
                    "name": self.json_schema_name,
                    "strict": True,
                    "schema": self.json_schema,
                },
            }
        if self.structured_output == STRUCTURED_OUTPUT_JSON_OBJECT:
            return {"type": "json_object"}
        return None

    def parameter_map(self, json_format: bool = False) -> dict[str, Any]:
        response_format = self._response_format(json_format)
        return {
            "temperature": (
                "temperature" if self.supports_temperature else "omitted"
            ),
            "top_p": "top_p" if self.top_p is not None else "unset",
            "max_new_tokens": (
                "max_tokens" if self.max_output_tokens is not None
                else "unset (no output cap)"
            ),
            "json_format": (
                response_format["type"] if response_format else "omitted"
            ),
            "messages": "messages",
        }

    def __repr__(self) -> str:
        return (
            f"CommandCodeChatLLM(model_id={self.model_id!r}, "
            f"role={self.role!r}, structured_output={self.structured_output!r})"
        )
