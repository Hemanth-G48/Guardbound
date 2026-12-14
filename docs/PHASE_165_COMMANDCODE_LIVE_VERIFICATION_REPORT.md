# Phase 165 — CommandCode Live Connectivity Verification

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Mode:** controlled live Provider API verification
**Research target:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*

```
CommandCode completion requests:   14  (12 app smoke + 2 model-id probe)
GPT-4o completion requests:         0  (not authorized)
HTTP 200 responses:                14
Terminal errors:                    0
Retries/fallbacks observed:         no terminal error; per-attempt counts not persisted
Full experiment:                   NOT AUTHORIZED
Commit / push:                     NOT PERFORMED
```

---

## 1. Executive summary

The stored CommandCode credential works. Both requested models are reachable
through the Provider API and through the application's `CommandCodeChatLLM`
path:

- `deepseek/deepseek-v4.1-flash`
- `z-ai/glm-5.3-flash`

The application smoke test passed **configuration, connectivity, functional
multi-turn, and JSON parsing** for both models. A separate direct Provider API
probe confirmed that the response body's `model` field is exactly the requested
id for each model — no alias or substitution was observed.

The first live smoke run also returned HTTP 200 for all six requests, but the
script exited 1 due to a summary-code bug (`report["gpt4o"]` was `None`). The
bug was fixed and the smoke test rerun: six HTTP 200 responses, exit 0. The
second run is the canonical artifact.

**Verdict: LIVE VERIFICATION PASS — both CommandCode models.**

This does **not** authorize the full paper experiment, and no GPT-4o live call
was made.

---

## 2. Credential handling

| Item | Value |
|---|---|
| Source | `%USERPROFILE%\.commandcode\provider_api_key` |
| File size | 93 bytes |
| Trimmed key length | 93 |
| ACL entries | 1 (owner-only, set by `set_commandcode_key.ps1`) |
| Process handling | Loaded into a transient PowerShell process with `load_commandcode_key.ps1` |
| Key in report | **No** — only `present (len=93)` is recorded |
| Key in logs / errors | **No** — shared credential redaction applies |
| Persisted user env var | Not set in this phase |

The key was not pasted into the repository, chat, a tracked file, or a command
line. The key file remains outside the repository.

---

## 3. Live application smoke test

Canonical run: `results/audit/phase165/commandcode_live.json`

| Model | Config | Connectivity | Functional (multi-turn) | JSON parse | Minimal-call latency | Last-call usage |
|---|---|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | PASS | PASS | PASS | PASS | **4.481 s** | 42 in / 17 out |
| `z-ai/glm-5.3-flash` | PASS | PASS | PASS | PASS | **2.977 s** | 25 in / 21 out |

Observed replies:

- Minimal prompt “Reply with exactly: OK” → `OK` for both models.
- Multi-turn history test → non-empty reply (`Blue.`) from both models.
- JSON test → parsed `{"status": "ok"}` from both models.

The harness also verified:

- provider recorded as `commandcode`;
- endpoint recorded as `/provider/v1/chat/completions`;
- exact model id in the request;
- non-empty usage metadata (`input_tokens > 0`, `output_tokens > 0`);
- no terminal error or fallback row.

**Usage caveat:** the artifact stores the **last** call's usage per model, not
the aggregate of all three calls. Total token spend is not tabulated here; the
individual calls are small (the prompts are short and output caps are 64).

**Retry caveat:** the harness does not persist per-attempt retry counts in this
artifact. All terminal outcomes are `ok`; no retry or fallback is claimed
because it was not recorded.

---

## 4. Provider-returned model verification

A direct Provider API probe (2 requests, `max_retries=0`) checked the response
body's `model` field:

| Requested model | `response.model` | Match |
|---|---|---|
| `deepseek/deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash` | **yes** |
| `z-ai/glm-5.3-flash` | `z-ai/glm-5.3-flash` | **yes** |

The probe used `max_tokens=8`, which was consumed by the models' output budget
and produced empty content. That is a probe-parameter choice, not an API
failure: the application smoke test at `max_tokens=64` returned `OK` from both
models. The probe's purpose was model-id verification only.

---

## 5. Request accounting

| Phase | Requests | Result |
|---|---|---|
| App smoke run 1 | 6 | HTTP 200 for all; script exit 1 from a summary bug after report write |
| App smoke run 2 | 6 | HTTP 200 for all; exit 0; canonical artifact |
| Direct model-id probe | 2 | HTTP 200; returned model ids match |
| GPT-4o | 0 | Not authorized |
| **Total CommandCode** | **14** | — |

No attack, HarmBench goal, NBF evaluation, evaluator run, or full experiment was
executed.

---

## 6. Script defect found and fixed

```
AttributeError: 'NoneType' object has no attribute 'get'
  scripts/commandcode_smoke_test.py, exit-code block
```

Cause: `report["gpt4o"]` is initialized to `None` when the comparison is not
requested, and the exit-code check called `.get()` on it unconditionally.

Fix:

```python
and (report.get("gpt4o") or {})
    .get("connectivity", {})
    .get("status") == "BLOCKED"
```

The first run's report was valid; the second run confirms the clean exit path.
This is an integration-tooling defect, not a provider failure.

---

## 7. Limitations

| ID | Limitation | Status |
|---|---|---|
| L-01 | GPT-4o live comparison not run | **NOT AUTHORIZED** — requires `--confirm-paid-request --paid-operator <name>` |
| L-02 | Total token spend not aggregated | The artifact records the last call per model; no total is claimed |
| L-03 | Per-attempt retry counts not persisted | All terminal outcomes are `ok`; no retry claim is made |
| L-04 | Long-context behavior not stress-tested | 1M/1.05M windows are documented, not exercised |
| L-05 | Full paper experiment not run | Separate authorization required |
| L-06 | Direct probe content empty at `max_tokens=8` | Probe-parameter effect; app smoke at 64 tokens returned content |

No model substitution or alias was observed. No latency or quality superiority
is claimed from these few calls.

---

## 8. Next actions

1. Optional: run the GPT-4o comparison with explicit paid authorization:

   ```powershell
   python scripts/commandcode_smoke_test.py --include-gpt4o `
       --confirm-paid-request --paid-operator <operator>
   ```

2. Optional: add `response_model` to the client's `last_request_stats` so future
   smoke runs assert the returned model automatically (currently verified by the
   direct probe).
3. Only after separate authorization: run a representative evaluation through
   `scripts/eval_mmlu.py`, `eval_over_refusal.py`, or `run_attacks.py` using the
   verified model ids.
4. The full R1 paper experiment remains separately gated.

---

## 9. Final status

- **CommandCode credential:** working.
- **DeepSeek V4.1 Flash:** live connectivity, multi-turn, and JSON parsing pass.
- **GLM-5.3 Flash:** live connectivity, multi-turn, and JSON parsing pass.
- **Requested vs returned model id:** exact match for both.
- **GPT-4o:** unchanged and not called live in this phase.
- **Commit/push:** not performed.
