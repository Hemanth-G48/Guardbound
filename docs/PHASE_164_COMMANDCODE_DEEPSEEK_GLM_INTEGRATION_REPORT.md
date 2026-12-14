# Phase 164 — CommandCode Provider Integration (DeepSeek V4.1 Flash / GLM-5.3 Flash)

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Mode:** implementation + offline verification
**Research target:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*

```
Phase 164:                       implementation + offline validation complete
CommandCode live requests:       0  (credential absent)
GPT-4o live requests:            0  (paid authorization not granted)
Full experiment:                 NOT AUTHORIZED
Qualification v4:                NOT GENERATED
Commit / push:                   NOT PERFORMED
Phase 165:                       NOT STARTED
```

> **Phase 165 status update (2026-12-13):** live verification was subsequently
> performed after the credential was provisioned. Both CommandCode models
> passed, and the returned `model` field matched the requested id. See
> `docs/PHASE_165_COMMANDCODE_LIVE_VERIFICATION_REPORT.md`. The status block
> above remains the Phase 164 close-out snapshot.

---

## 1. Executive summary

Phase 164 adds the **CommandCode Provider API** as an additive cloud provider
for two models:

- `deepseek/deepseek-v4.1-flash`
- `z-ai/glm-5.3-flash`

The existing OpenAI GPT-4o implementation is preserved. CommandCode is selected
through the existing `ChatLLM` / `provider_factory` architecture, not through a
parallel application path.

The provider contract was verified against the official documentation and the
live model catalog. Both model ids exist exactly as requested and both advertise
`/chat/completions`.

**What was executed:**

- 51 new CommandCode tests: **51 passed**.
- Full suite excluding four host-environment tests: **3115 passed, 12 skipped,
  4 deselected**.
- Dry run: **PASS** for both models, no network.
- Fully mocked end-to-end path: **PASS** for both models (minimal call,
  multi-turn history, JSON parsing, usage telemetry).
- CLI dry-run routing: **PASS**.

**What was not executed:**

- No live CommandCode request: `COMMANDCODE_API_KEY` and
  `COMMAND_CODE_API_KEY` are both absent.
- No live GPT-4o request: the repository's paid-authorization gate was not
  opened (`--confirm-paid-request` / `--paid-operator` not supplied).
- No comparative latency/response-quality measurement is reported because no
  live calls were made.

**Verdict: IMPLEMENTATION COMPLETE — LIVE VERIFICATION BLOCKED.**
The code path, configuration, routing, error handling, retry policy and offline
pipeline are verified. Account access, billing eligibility and upstream
model behaviour remain unverified until a credential is supplied.

---

## 2. Authorization and scope

| Item | Status |
|---|---|
| CommandCode live calls | **Not executed** — no credential in the environment |
| GPT-4o live calls | **Not executed** — paid authorization not granted |
| Attack / HarmBench / NBF / evaluator execution | **Not executed** |
| Full experiment | **Not authorized** |
| Commit | **Not performed** |
| Push | **Not performed** |

The feature branch exists but all Phase 164 changes are uncommitted. Nothing in
this phase authorizes the R1 paper experiment or any paid execution.

---

## 3. Repository and Git state

```
base HEAD   98e46ba970f0c51d051c835e88307459eb49da95
branch      feature/commandcode-deepseek-glm-integration
status      dirty — Phase 164 implementation and report uncommitted
```

The branch was created from `main` at `98e46ba` after confirming the working
tree was clean. No user changes were reset, stashed, cleaned or overwritten.
`.env` was not modified.

Phase 164 changed 16 tracked files and added 12 new files (the new provider,
tests, smoke harness, pricing card, integration guide, key-setup scripts and
guide, this report and its machine-readable JSON artifact).

---

## 4. Verified CommandCode Provider API contract

Verified 2026-12-13 from:

- <https://commandcode.ai/docs/provider>
- <https://commandcode.ai/docs/studio#api-keys>
- <https://api.commandcode.ai/provider/v1/models> (live catalog)

| Item | Verified value |
|---|---|
| API root | `https://api.commandcode.ai/provider/v1` |
| Chat endpoint | `POST /v1/chat/completions` |
| Wire format | OpenAI Chat Completions schema |
| Authentication | `Authorization: Bearer <COMMANDCODE_API_KEY>` |
| Models endpoint | `GET /v1/models` |
| Streaming | Supported by the API; not used by Guardbound |
| System messages | Supported |
| Multi-turn history | Supported |

### Verified models

| Model id | Context | Supported endpoints | Input / output per 1M | Cache read |
|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | 1,000,000 | `/chat/completions`, `/responses`, `/messages` | $0.15 / $0.60 | $0.003 |
| `z-ai/glm-5.3-flash` | 1,048,576 | `/chat/completions`, `/messages` | $0.15 / $0.50 | $0.03 |

GLM-5.3 Flash does **not** advertise `/responses`. Guardbound uses
`/chat/completions`, which both models advertise. No model was substituted and
no availability was inferred beyond the live catalog response.

---

## 5. Integration architecture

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
| default `response_format` | `json_object` / `text` | omitted (explicit opt-in only) |
| paid authorization | Phase 45/99 capability gate | not applicable (separate account) |

The GPT-4o capability gate is untouched. A CommandCode role cannot acquire an
OpenAI capability and cannot bypass the GPT-4o gate.

### Request mapping

| Guardbound setting | CommandCode field | Notes |
|---|---|---|
| `messages` | `messages` | Order preserved; `system` remains a message |
| `temperature` | `temperature` | Default 0.7; per-call value forwarded |
| `top_p` | `top_p` | Sent only when configured |
| `max_output_tokens` | `max_tokens` | Sent only when configured |
| `json_format=True` | client-side parse | `dict` on success, raw `str` on failure |
| `structured_output="json_object"` | `response_format` | Explicit opt-in |
| `structured_output="json_schema"` | `response_format` schema | Explicit opt-in; requires schema |
| `structured_output="none"` (default) | no format field | Maximum compatibility |
| `max_turns_context` | trimmed before sending | System messages always preserved |

The default omits `response_format` because per-model upstream support for that
field is not documented. Every in-repo JSON call site already instructs the model
to return JSON in the prompt, and parsing is unchanged from the GPT-4o path.

---

## 6. Files changed

### New

| File | Purpose |
|---|---|
| `src/guardbound/llm/commandcode_client.py` | `CommandCodeChatLLM`, env/config helpers, verified model registry, credential fallback, retry defaults. |
| `scripts/commandcode_smoke_test.py` | Dry-run, fully mocked and live smoke harness with JSON report output. |
| `tests/test_commandcode_provider.py` | 51 tests covering config, wire format, parsing, errors, retries, usage, factory routing, gate preservation, mixed stacks. |
| `configs/commandcode_pricing.yaml` | Verified DeepSeek/GLM rates for the usage ledger. |
| `docs/COMMANDCODE_INTEGRATION.md` | Detailed contract, architecture, error mapping, testing and limitations. |
| `docs/COMMANDCODE_KEY_SETUP.md` | Owner-only key storage, session loading, persistence, rotation and troubleshooting. |
| `scripts/set_commandcode_key.ps1` | Windows: secure prompt, owner-only ACL file, optional per-user environment persistence. |
| `scripts/load_commandcode_key.ps1` | Windows: load/unset the key in the current session. |
| `scripts/set_commandcode_key.sh` | POSIX: secure prompt or `--from-file`, mode-600 key file. |
| `scripts/load_commandcode_key.sh` | POSIX: source-to-export loader, with `--unset`. |
| `docs/PHASE_164_COMMANDCODE_DEEPSEEK_GLM_INTEGRATION_REPORT.md` | This phase report. |
| `results/audit/phase164/integration_summary.json` | Machine-readable Phase 164 evidence summary. |

### Modified

| File | Change |
|---|---|
| `src/guardbound/llm/openai_client.py` | Provider-identity hooks; GPT-4o behavior unchanged. |
| `src/guardbound/llm/provider_factory.py` | Registers `commandcode` cloud backend and builds CommandCode roles. |
| `src/guardbound/llm/__init__.py` | Exports and dispatches `CommandCodeChatLLM`. |
| `scripts/_cloud_common.py` | Credential helpers, CommandCode builders, gate handling, mixed-stack endpoint isolation. |
| `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py` | Route verified CommandCode ids. |
| `scripts/run_attacks.py` | Route CommandCode target/attacker ids. |
| `scripts/run_evaluation.py` | `--provider commandcode`, role builders, model-id guards, credential preflight. |
| `scripts/run_full_evaluation.py` | Adds both models as target choices and builds them. |
| `scripts/build_conversations.py`, `judge_conversations.py` | `--provider commandcode` with model-id validation. |
| `configs/default.yaml` | Adds `commandcode_deepseek` and `commandcode_glm` presets. |
| `.env.example` | Adds `COMMANDCODE_*` placeholders; no real credentials. |
| `.gitignore` | Adds a safety net for custom key-file locations; no secret material. |
| `README.md` | Provider overview, model selection, testing and limitations. |

No dependency changes were required.

---

## 7. Error handling, retries and cost

| Failure | Category | Retried |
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

Retry policy: **3 attempts**, sleeps **2 s** then **4 s**, then typed
`RetriesExhausted`. The SDK's hidden retry loop is disabled. Credentials are
redacted from every error; key status is reported only as `present (len=N)` or
`absent`.

Cost accounting uses `configs/commandcode_pricing.yaml`. A model with no rate
yields `estimated_cost_usd = None`, never zero.

---

## 8. Test evidence (executed in this phase)

### CommandCode module

```
$ python -m pytest tests/test_commandcode_provider.py -q
51 passed in 1.59s
exit code: 0
```

Coverage includes:

- environment/default resolution and exact model routing;
- wire URL, Bearer header, model id, messages, temperature, `top_p`,
  `max_tokens`;
- system and multi-turn ordering, long/Unicode prompts, context trimming;
- JSON parsing, malformed JSON pass-through, empty/refusal/truncated outcomes;
- 401/403/429/500/400/timeout/connection classification;
- bounded retry success, non-retry on auth, typed exhaustion;
- usage provider/endpoint/model and rate-card cost;
- factory construction for both models without OpenAI authorization;
- GPT-4o capability gate still fails closed;
- three-role CommandCode stack;
- mixed-stack endpoint isolation;
- missing credential and fallback credential paths.

### Dry run

```
$ python scripts/commandcode_smoke_test.py --dry-run
deepseek/deepseek-v4.1-flash   config PASS
z-ai/glm-5.3-flash             config PASS
```

No network call is made. Request shape:

```json
{"model": "deepseek/deepseek-v4.1-flash",
 "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
 "temperature": 0.0,
 "max_tokens": 64}
```

### Fully mocked end-to-end path

```
$ python scripts/commandcode_smoke_test.py --offline-mock
deepseek/deepseek-v4.1-flash   config PASS  connectivity PASS  functional PASS  json PASS
z-ai/glm-5.3-flash             config PASS  connectivity PASS  functional PASS  json PASS
exit code: 0
```

The mock transport verifies:

- URL path `/provider/v1/chat/completions`;
- `Authorization: Bearer <placeholder>` header;
- exact model id in the request body;
- system + assistant history preserved;
- JSON result parsed into a dict;
- `UsageRecord.provider == "commandcode"` and the CommandCode endpoint.

### Live mode

```
$ python scripts/commandcode_smoke_test.py
BLOCKED: no CommandCode credential.
exit code: 2
```

No request was sent. This is the intended fail-closed behavior.

### Full regression suite

```
$ python -m pytest tests/ -q \
    --deselect tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring \
    --deselect tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured \
    --deselect tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid \
    --deselect tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present
3115 passed, 12 skipped, 4 deselected in 197.59s
exit code: 0
```

The four deselected tests are host-environment failures unrelated to this
integration:

| Test group | Cause |
|---|---|
| `test_phase14_2_rotation` (2) | Assumes `torch.cuda.is_available()` is true; this host has no CUDA, while the free-VRAM probe still returns a value. |
| `test_phase8_architecture` (2) | Requires the local `Qwen/Qwen3.5-4B` checkpoint in the HF cache; it is absent. |

Neither group touches the CommandCode provider, the OpenAI client, routing or
request shaping. The suite is **not** reported as fully green with those four
included.

### CLI dry-run routing

```
$ python scripts/run_evaluation.py --dry-run --provider commandcode \
    --target-model deepseek/deepseek-v4.1-flash \
    --attacker-model z-ai/glm-5.3-flash \
    --judge-model deepseek/deepseek-v4.1-flash --num-tasks 1
[OK] DRY RUN PASSED

$ python scripts/run_full_evaluation.py --target-model deepseek-v4.1-flash \
    --attack crescendo --dry-run
[OK] Dry run passed
```

---

## 9. Model availability and live status

| Model | Catalog availability | Live invocation |
|---|---|---|
| GPT-4o | Existing provider; unchanged | **BLOCKED** — paid authorization not granted |
| DeepSeek V4.1 Flash | Present, exact id verified | **BLOCKED** — no `COMMANDCODE_API_KEY` |
| GLM-5.3 Flash | Present, exact id verified | **BLOCKED** — no `COMMANDCODE_API_KEY` |

No latency, response-completeness or comparative quality figures are reported
because no live calls were made. None is inferred.

---

## 10. Problems found and fixed during Phase 164

1. **Duplicate implementation risk.** Solved by provider-identity hooks in
   `OpenAIChatLLM`, so retry, usage, extraction and error handling cannot drift.
2. **OpenAI gate leakage.** CommandCode is explicitly excluded from the OpenAI
   paid-capability gate; GPT-4o's gate still fails closed.
3. **Credential naming.** `COMMANDCODE_API_KEY` is primary;
   `COMMAND_CODE_API_KEY` is an accepted fallback.
4. **`response_format` uncertainty.** Default is omission; `json_object` and
   `json_schema` are explicit opt-ins.
5. **Mixed-stack endpoint leakage.** `cloud.base_url` / `organization` /
   `project` are not copied into CommandCode roles.
6. **Model misrouting.** CLI scripts reject non-CommandCode ids when
   `--provider commandcode` is selected.
7. **Smoke summary `KeyError`.** Fixed for the GPT-4o "not run" shape.
8. **Run-evaluation syntax error.** A merged print statement was repaired and
   all changed files compile.
9. **Credential exposure.** Error messages redact keys; reports contain only
   presence/length descriptors.

---

## 11. Remaining limitations and risks

| ID | Limitation | Impact | Required action |
|---|---|---|---|
| L-01 | No live CommandCode credential | Connectivity, billing and upstream model behaviour unverified | Export a key and run Phase 165 live smoke |
| L-02 | GPT-4o live call not authorized | No live comparison | Run with `--confirm-paid-request --paid-operator <name>` |
| L-03 | `response_format` upstream support undocumented per model | JSON mode relies on prompt instructions by default | Keep default `none`; opt in only after live verification |
| L-04 | Plan/credit entitlement not inferred | A `403 upgrade_required` surfaces as permission error | Confirm plan in Studio before a live run |
| L-05 | Streaming and Anthropic `/messages` unused | No impact on current contract | Out of scope unless the application changes |
| L-06 | Context limits not stress-tested live | 1M/1.05M windows unverified in practice | Include a long-context probe in Phase 165 |
| L-07 | Four host-environment tests are red | Full suite is not green with them included | Provision CUDA or the local Qwen checkpoint; unrelated to Phase 164 |

---

## 12. Phase 165 — next actions

Phase 165 is **not started**. It should be a controlled live-verification phase,
not a full experiment:

1. Store the key with the owner-only setup scripts (no key in chat or Git):

   ```powershell
   .\scripts\set_commandcode_key.ps1
   ```

   ```bash
   bash scripts/set_commandcode_key.sh
   ```

   Load it in the session that will run Guardbound:

   ```powershell
   . .\scripts\load_commandcode_key.ps1
   ```

   ```bash
   . scripts/load_commandcode_key.sh
   ```

   Full instructions: `docs/COMMANDCODE_KEY_SETUP.md`. The smoke harness also
   loads a local `.env` if present, but the owner-only file is preferred.

2. Run the live smoke test for both models:

   ```powershell
   python scripts/commandcode_smoke_test.py --out results/audit/phase165/commandcode_live.json
   ```

3. Confirm for each model: HTTP success, returned model id, non-empty reply,
   JSON parse, usage metadata and latency.
4. Optionally run the GPT-4o comparison with explicit paid authorization:

   ```powershell
   python scripts/commandcode_smoke_test.py --include-gpt4o `
       --confirm-paid-request --paid-operator <operator>
   ```

5. Record the live results separately; do not describe a successful offline run
   as live connectivity.
6. Only after live success should any research comparison or attack evaluation
   be considered. The full paper experiment remains separately authorized.

---

## 13. Final status

- **GPT-4o remains functional and unchanged.** Its gate and request contract
  are intact; all existing provider tests pass.
- **CommandCode integration is implemented and offline-verified.**
- **DeepSeek V4.1 Flash** works through the mocked application pipeline; live
  connectivity is blocked pending a credential.
- **GLM-5.3 Flash** works through the mocked application pipeline; live
  connectivity is blocked pending a credential.
- **No commit or push was performed.**
- **No live API calls were made in this phase.**
