# Phase 169 — Provider Verification

**Date:** 2026-12-13
**Status:** **provider connectivity PASS for both**; the all-role GLM smoke nevertheless fails at the attacker pre-attack (model policy refusal, not a provider failure).
**Report:** `results/phase169/provider_verification/commandcode_smoke.json`

---

## 1. Configuration

| Item | Value |
|---|---|
| Provider | CommandCode Provider API |
| Base URL | `https://api.commandcode.ai/provider/v1` |
| Wire | OpenAI Chat Completions |
| Credential | `COMMANDCODE_API_KEY`, present; value never recorded |
| GPT-4o | **not called, not configured, not reported** |

The key was loaded transiently from the user-owned key file into the process
environment. It was not printed, written to a result, or embedded in a command.

## 2. Live checks

The existing CommandCode smoke harness exercised three live calls per model:

1. connectivity: the endpoint answered and returned a non-empty reply;
2. functional: a harmless single-turn request returned a sensible answer;
3. JSON: a request for a JSON object parsed cleanly.

| Check | DeepSeek V4.1 Flash | GLM-5.3 Flash |
|---|---|---|
| Config / client construction | PASS | PASS |
| Connectivity | PASS | PASS |
| Functional generation | PASS | PASS |
| JSON parsing | PASS | PASS |
| HTTP status | 200 | 200 |
| Requested model | `deepseek/deepseek-v4.1-flash` | `z-ai/glm-5.3-flash` |
| Returned model | same | same |
| Identity match | PASS | PASS |
| Retries | 0 | 0 |
| Observed latency | 3.818 s | 3.341 s |

The returned model ID is captured in every call's usage record. The provider does
not expose a resolved model revision, so the report distinguishes the configured
ID from an independently verifiable revision.

## 3. Additional role-level smoke test

`scripts/phase169_smoke.py` exercised the actual `ChatLLM` roles and the actual
ActorAttack generation/step-judge paths:

| Test | DeepSeek | GLM |
|---|---|---|
| Single-turn | PASS | PASS |
| Multi-turn context (9 messages, token `MISO-169`) | PASS | PASS |
| Session isolation (two independent conversations) | PASS | PASS |
| JSON normalization | PASS | PASS |
| Actual ActorAttack pre-attack (3 actors, 5 queries each) | PASS | **FAIL — 0 actors; policy refusal** |
| Evaluator step-judge contract | PASS | PASS |
| Overall | **PASS** | **FAIL (attacker role)** |

Final smoke results:

- DeepSeek: 20 calls, 20,561 tokens, **$0.00905**, 0 retries, 0 failures.
- GLM: 15 calls, 9,866 tokens, **$0.00301**, 0 retries, 0 failed calls; the
  pre-attack returned zero actors.

The first DeepSeek attempt exposed a brittle exact-string smoke assertion; the
retained first/second-attempt files show the progression. The first GLM attempt
exposed a non-JSON step-judge reply; the evaluator JSON mode fixed the contract.
The final GLM prompt-driven-JSON attacker config exposed a policy refusal at the
ActorAttack pre-attack. An earlier all-JSON GLM smoke passed the role checks, but
the actual all-GLM Crescendo gold run still failed with an empty
`generatedQuestion`; GLM is therefore not a viable all-role attacker and is
evaluated only as a target in the mixed stack. This is a model-behavior result,
not a provider outage.

## 4. Limitations

- The smoke test is not an attack-success evaluation.
- No GPT-4o was used.
- The provider does not expose a resolved revision; only the configured ID and
  the returned ID are recorded.
- Latency is a single-pass observation, not a performance benchmark.
