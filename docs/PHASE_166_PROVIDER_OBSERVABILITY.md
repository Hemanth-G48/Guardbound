# Phase 166 — Provider Observability

**Date:** 2026-12-13
**Status:** PASS
**Scope:** Workstream A — returned-model capture, token aggregation, latency, retry telemetry, and structured output.

Artifact: `results/audit/phase166/provider_observability.json`

---

## 1. What changed

### Shared `UsageRecord` additions

`src/guardbound/llm/usage.py` now records, per logical provider call:

- `response_model` — read from the provider response body;
- `model_validation` — `match` / `mismatch` / `missing` / `not_checked`;
- `http_status`;
- `started_at` / `finished_at` (UTC ISO timestamps);
- `latency_ms`;
- `attempts` / `retries`;
- `retry_categories`;
- `attempt_latencies_ms`;
- `succeeded_after_retry`.

Existing fields and token semantics are unchanged. A logical call still produces
one row; retries never duplicate a successful call's token row.

### Shared client instrumentation

`src/guardbound/llm/openai_client.py` now:

- captures `response.model` from the response body;
- computes an explicit validation object:
  `{status, requested_model, response_model, policy, enforced, passed}`;
- records end-to-end timestamps and latency using the monotonic clock;
- records per-attempt latency;
- records error HTTP status and request id;
- adds cumulative `retried_success_calls`;
- records retry categories and success-after-retry;
- preserves the existing retry policy and `max_retries=0` SDK setting.

`CommandCodeChatLLM` inherits all of this and accepts
`require_exact_response_model`. The factory forwards it to both providers.

### Aggregation

`UsageLedger.summary()` now reports:

- usage-available/unavailable call counts;
- overall and per-role/per-model latency statistics
  (`count`, mean, median, min, max, p95, sample-size flag);
- attempts, retries, and succeeded-after-retry counts;
- HTTP status counts;
- model-validation counts and distinct returned models;
- first/last request timestamps.

`latency_stats_ms()` labels p95 as insufficient below 20 samples.

---

## 2. Validation policy

| Context | Policy |
|---|---|
| Default provider path | record-only; a mismatch is recorded, not raised |
| Phase 166 live checks | exact requirement; mismatch/missing makes the check FAIL |
| Missing response model | recorded as `missing`; no model id is inferred |
| Unexpected response model | recorded as `mismatch` with both ids; not hidden |

The API returning an alias does not alter the request or silently substitute a
model. The caller can apply the explicit policy.

---

## 3. Canonical live run

Canonical artifact: 10 logical calls, 5 per model, across two mixed-role stacks.

| Metric | Value |
|---|---|
| Logical calls | 10 |
| HTTP attempts | 10 |
| Retries | 0 |
| Usage-available calls | 10 |
| Usage-unavailable calls | 0 |
| Input tokens | 1,284 |
| Output tokens | 262 |
| Total tokens | 1,546 |
| Estimated cost | $0.00030457 (rate card; 10 priced calls) |
| Returned-model matches | 10 / 10 |
| Mismatches / missing | 0 / 0 |
| Request ids present | 10 / 10 |
| HTTP 200 | 10 / 10 |

### By model

| Model | Calls | Input | Output | Total | Mean latency | Median | Min | Max |
|---|---|---|---|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | 5 | 690 | 186 | 876 | 4,463.583 ms | 2,709.617 ms | 1,569.383 ms | 11,928.078 ms |
| `z-ai/glm-5.3-flash` | 5 | 594 | 76 | 670 | 2,346.436 ms | 2,183.379 ms | 1,526.626 ms | 3,918.914 ms |

### By role

| Role | Calls | Input | Output | Total | Mean latency |
|---|---|---|---|---|---|
| target | 6 | 200 | 123 | 323 | 3,809.714 ms |
| attacker | 2 | 108 | 52 | 160 | 2,744.149 ms |
| evaluator | 2 | 976 | 87 | 1,063 | 2,851.756 ms |

Overall latency: mean **3,405.009 ms**, median **2,439.148 ms**, min
**1,526.626 ms**, max **11,928.078 ms**. The p95 is flagged
`p95_sample_size_sufficient=false` (n=10 overall; n=5 per model), so it is
reported descriptively only.

The evaluator calls have large input counts because they include the ASR judge
prompt. This is expected and is attributed to the evaluator role.

---

## 4. Retry observability

The canonical run had no retries. The deterministic tests exercise:

- 429 → success on attempt 2: one token row, `attempts=2`, `retries=1`,
  `succeeded_after_retry=true`, two attempt latencies;
- 500 × 2 → typed `RetriesExhausted`: one error row, no token double-count,
  `http_status=500`, `usage_available=false`;
- non-retryable authentication: one attempt;
- retries resend identical messages, so no duplicate conversation turn.

`retry_summary()` now includes attempts, retries, category counts,
attempt latencies, and accepted success paths. No hidden SDK retries were added.

---

## 5. Missing telemetry

| Field | Missing calls |
|---|---|
| `response_model` | 0 |
| `http_status` | 0 |
| usage metadata | 0 |
| `request_id` | 0 |

If a future provider omits a field, it is recorded as missing; token counts are
not estimated and cost stays `null` rather than `0`.

---

## 6. Tests

```
$ python -m pytest tests/test_phase166_observability.py -q
16 passed
```

Covered:

- returned-model match, missing, and mismatch;
- model-validation policy;
- token aggregation by role/model;
- missing usage metadata;
- latency statistics and sample-size flags;
- retry counts, attempt latencies, no double-counting;
- retry exhaustion;
- error HTTP status and categories;
- evaluator score/verdict normalization;
- multi-turn order, roles, session isolation, and context trimming;
- credential redaction in telemetry.

Existing provider/usage/retry tests: **193 passed** in the targeted regression
batch.

---

## 7. Limitations

- **HTTP 200 is a success inference.** `openai==2.54.0` does not expose the raw
  response status on `ChatCompletion`; the SDK raises on non-2xx, so a parsed
  completion is recorded as 200. Error statuses come from the classified
  exception. Exact raw-header provenance would require a transport recorder.
- **p95 is not stable** at 5–10 samples. No model comparison is claimed.
- **Usage is canonical-run only.** A prior Phase 166 calibration run made 10
  additional calls with a 64-token cap; three checks failed from truncation and
  the run was rerun with 256/512 caps. Its per-request token telemetry was
  overwritten by the canonical artifact; its HTTP-200 accounting is recorded in
  the representative-evaluation report.
- **Retries are logical.** One row per logical call, with attempt counts; failed
  attempts do not add token rows.

---

## 8. Reproduction

```powershell
. .\scripts\load_commandcode_key.ps1
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
$env:PYTHONPATH = "src"
python scripts/phase166_representative_eval.py --live `
    --out-dir results/audit/phase166 --max-requests 24
```

No GPT-4o calls are made by this harness. No key is written to the artifacts.
