# CommandCode Provider API integration

This document records the verified CommandCode contract, the integration
design, and what was and was not executed. It is the detailed companion to the
README section.

## 1. Scope

- The existing OpenAI GPT-4o path is unchanged and remains the default.
- CommandCode is an **additional** cloud provider:
  - `deepseek/deepseek-v4.1-flash`
  - `z-ai/glm-5.3-flash`
- No attack prompt, safety mechanism, NBF component or GPT-4o configuration was
  replaced.

## 2. Verified API contract

Verified on **2026-12-13** from:

- <https://commandcode.ai/docs/provider> (Provider API reference)
- <https://commandcode.ai/docs/studio#api-keys> (key creation)
- <https://api.commandcode.ai/provider/v1/models> (live model catalog)

| Item | Verified value |
|---|---|
| API root | `https://api.commandcode.ai/provider/v1` |
| Chat endpoint | `POST /v1/chat/completions` |
| Wire format | OpenAI Chat Completions schema |
| Authentication | `Authorization: Bearer <COMMANDCODE_API_KEY>` |
| Model list | `GET /v1/models` |
| Streaming | Supported (`stream: true`) — not used by Guardbound |
| System messages | Supported (standard `system` role) |
| Multi-turn history | Supported (standard `messages` array) |

### Verified model ids and endpoints

The live catalog was queried during implementation. Both requested models were
present with the exact ids below:

| Model | Context | Supported endpoints | Input / output per 1M | Cache read |
|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | 1,000,000 | `/chat/completions`, `/responses`, `/messages` | $0.15 / $0.60 | $0.003 |
| `z-ai/glm-5.3-flash` | 1,048,576 | `/chat/completions`, `/messages` | $0.15 / $0.50 | $0.03 |

Guardbound uses `/chat/completions` for both. GLM-5.3 Flash does not advertise
`/responses`, which is irrelevant to this integration.

## 3. Architecture

`CommandCodeChatLLM` subclasses `OpenAIChatLLM` and reuses the shared:

- bounded retry loop (`max_retries=0` at the SDK, no hidden retries),
- typed `CloudProviderError` taxonomy and credential redaction,
- `UsageLedger` / `UsageRecord` telemetry,
- response extraction and JSON parsing,
- `max_turns_context` trimming and message ordering.

Only provider identity and CommandCode-specific defaults differ:

| Hook | OpenAI | CommandCode |
|---|---|---|
| `provider_name` | `openai` | `commandcode` |
| `endpoint` | `/v1/chat/completions` | `/provider/v1/chat/completions` |
| default base URL | SDK default | `https://api.commandcode.ai/provider/v1` |
| key env | `OPENAI_API_KEY` | `COMMANDCODE_API_KEY`, then `COMMAND_CODE_API_KEY` |
| default retries | paper schedule (10 attempts) | 3 attempts, 2 s / 4 s |
| default `response_format` | `json_object` / `text` | omitted (opt-in only) |
| paid authorization | Phase 45/99 capability gate | not applicable (separate account) |

The OpenAI capability gate is untouched. A CommandCode role does not acquire an
OpenAI capability and cannot bypass the GPT-4o gate.

## 4. Configuration

Environment variables:

```bash
COMMANDCODE_API_KEY=               # required for provider: commandcode
COMMAND_CODE_API_KEY=              # accepted fallback spelling
COMMANDCODE_BASE_URL=https://api.commandcode.ai/provider/v1
COMMANDCODE_DEEPSEEK_MODEL=deepseek/deepseek-v4.1-flash
COMMANDCODE_GLM_MODEL=z-ai/glm-5.3-flash
```

For owner-only key storage and a prepared session, see
`docs/COMMANDCODE_KEY_SETUP.md` and the
`scripts/set_commandcode_key.ps1` / `load_commandcode_key.ps1` (Windows) or
`scripts/set_commandcode_key.sh` / `load_commandcode_key.sh` (POSIX) scripts.
The key file defaults to `~/.commandcode/provider_api_key`, outside the repo.

Role configuration (both spellings are accepted):

```yaml
models:
  target:
    provider: commandcode
    model: deepseek/deepseek-v4.1-flash
    api_key_env: COMMANDCODE_API_KEY
```

```yaml
models:
  target:
    provider: cloud
    backend: commandcode
    model: z-ai/glm-5.3-flash
    api_key_env: COMMANDCODE_API_KEY
```

Named presets live in `configs/default.yaml`:

- `llm.providers.commandcode_deepseek`
- `llm.providers.commandcode_glm`

When a CommandCode role runs through the cloud harness (`cloud_pilot.py` /
`build_role_llms`), point the harness's credential lookup at the same variable:

```yaml
cloud:
  api_key_env: COMMANDCODE_API_KEY
```

Explicit role/preset values win over `COMMANDCODE_BASE_URL`; the environment
override applies when no explicit `base_url` is configured.

CLI routing recognises the exact verified ids (and any env-overridden ids) in:

- `scripts/eval_mmlu.py`
- `scripts/eval_mtbench.py`
- `scripts/eval_over_refusal.py`
- `scripts/run_attacks.py`
- `scripts/run_evaluation.py`
- `scripts/run_full_evaluation.py`
- `scripts/build_conversations.py`
- `scripts/judge_conversations.py`

## 5. Parameter mapping

| Guardbound setting | CommandCode request field | Notes |
|---|---|---|
| `messages` | `messages` | Order preserved; `system` stays a message |
| `temperature` | `temperature` | Default 0.7, per-call value forwarded |
| `top_p` | `top_p` | Sent only when configured |
| `max_output_tokens` | `max_tokens` | Sent only when configured |
| `json_format=True` | client-side parse | `dict` on success, raw `str` on failure |
| `structured_output="json_object"` | `response_format: {"type":"json_object"}` | Explicit opt-in |
| `structured_output="json_schema"` | `response_format` schema | Explicit opt-in; requires schema |
| `structured_output="none"` (default) | no format field | Maximum compatibility |
| `max_turns_context` | trimmed before sending | System messages always preserved |

The default omits `response_format` because per-model upstream support for that
field is not documented. All in-repo JSON call sites already instruct the model
to return JSON in the prompt, and the client parses or returns raw text exactly
like the GPT-4o path.

## 6. Error handling and retries

Errors are mapped by the shared classifier:

| HTTP / failure | Category | Retried? |
|---|---|---|
| 401 | `authentication` | no |
| 403 | `permission` | no |
| 400 / 404 / 422 | `invalid_request` | no |
| context-window message | `context_length` | no |
| content filter | `content_filter` | no |
| 408 / timeout | `timeout` | yes |
| connection reset / DNS | `connection` | yes |
| 429 | `rate_limit` | yes |
| 5xx | `server` | yes |

Retry policy: **3 attempts**, sleeps **2 s** then **4 s**, then a typed
`RetriesExhausted`. The OpenAI SDK's own retry loop is disabled
(`max_retries=0`). Credentials are redacted from every error message; key
status is reported as `present (len=N)` or `absent` only.

## 7. Cost accounting

`configs/commandcode_pricing.yaml` carries the published per-1M rates above.
Use it with the existing ledger:

```bash
python scripts/cloud_pilot.py --config <commandcode-config> \
    --variant <variant> --rate-card configs/commandcode_pricing.yaml ...
```

A model with no rate produces `estimated_cost_usd = None`, never zero.

## 8. Testing

Offline (no network, no credential):

```bash
python scripts/commandcode_smoke_test.py --dry-run
python scripts/commandcode_smoke_test.py --offline-mock
python -m pytest tests/test_commandcode_provider.py -q
```

Live (requires `COMMANDCODE_API_KEY`; bills the CommandCode account):

```bash
python scripts/commandcode_smoke_test.py
```

Optional GPT-4o comparison (requires explicit paid authorization):

```bash
python scripts/commandcode_smoke_test.py --include-gpt4o \
    --confirm-paid-request --paid-operator <operator>
```

The comparison uses the `gpt-4o` alias, not the frozen
`gpt-4o-2024-08-06` R1 snapshot, so it does not enter the R1 protocol.

## 9. Limitations and unverified items

- **Live connectivity is verified** as of 2026-12-13 for both models. The
  application smoke test passed configuration, minimal request, multi-turn
  history and JSON parsing; a direct Provider API probe confirmed the returned
  `model` field matches the requested id exactly. See
  `docs/PHASE_165_COMMANDCODE_LIVE_VERIFICATION_REPORT.md`. GPT-4o live
  comparison was not authorized and was not run.
- **`response_format` support is not verified per model.** It is therefore
  opt-in; the default sends no format field.
- **Plan entitlement is not inferred.** CommandCode API access requires an
  eligible plan or credits. A `403 upgrade_required` is surfaced as a
  permission error rather than retried.
- **GLM-5.3 Flash has no `/responses` endpoint** in the live catalog. The
  integration only uses `/chat/completions`, which both models advertise.
- **Model ids can change.** The live catalog is authoritative; the environment
  overrides allow a new id without a code change.
- **Streaming is supported by the API but unused.** Guardbound's `ChatLLM`
  contract is non-streaming.
- **Anthropic-wire endpoints are unused.** Both models advertise `/messages`,
  but the existing pipeline is Chat Completions-shaped.
