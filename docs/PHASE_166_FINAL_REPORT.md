# Phase 166 — Final Report

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Branch:** `feature/commandcode-deepseek-glm-integration`
**Scope:** provider observability, bounded representative CommandCode evaluation,
and read-only research-readiness audit.

> **Phase 166 verdict: PARTIAL** — engineering integration and the
> representative evaluation PASS; research readiness is NOT READY for the full
> paper experiment.

---

## 1. Executive summary

Phase 166 completed all three workstreams:

1. **Provider observability** — returned model ids, token aggregation, latency,
   retry attempts, and structured telemetry are now recorded through the shared
   `OpenAIChatLLM` / `UsageLedger` path. Both providers inherit the same logic.
2. **Representative evaluation** — both CommandCode models passed a bounded
   10-call canonical evaluation in target, attacker, and judge roles, with exact
   returned-model matching and no retries.
3. **Research readiness** — a read-only audit found critical unresolved
   prerequisites. The full paper experiment is **not ready** and not authorized.

No full experiment, attack campaign, complete HarmBench evaluation, or GPT-4o
live call was executed. No commit or push was performed.

---

## 2. Initial repository state

```
branch   feature/commandcode-deepseek-glm-integration
HEAD     98e46ba970f0c51d051c835e88307459eb49da95
status   dirty — Phase 164-166 changes uncommitted by instruction
```

The branch is the existing integration branch. No branch switch, reset, stash,
merge, rebase, or cleanup was performed. Existing untracked artifacts were
preserved.

Environment:

```
python    3.13.9
platform  Windows-11-10.0.26300-SP0
torch     2.14.1+cpu
CUDA      unavailable
openai    2.54.0
httpx     0.28.1
```

---

## 3. Implementation changes

### Observability

`src/guardbound/llm/usage.py`:

- new `UsageRecord` fields: returned model, validation status, HTTP status,
  start/finish timestamps, latency, attempts, retries, retry categories,
  per-attempt latencies, success-after-retry;
- `latency_stats_ms()` with mean/median/min/max/p95 and sample-size flag;
- extended `UsageLedger.summary()` with usage availability, latency, attempts,
  retries, model validation, HTTP status, and returned models.

`src/guardbound/llm/openai_client.py`:

- captures `response.model`;
- explicit model-validation policy (`record_only` default, `exact` opt-in);
- monotonic end-to-end and per-attempt latency;
- error HTTP status/request id with defensive attribute access;
- cumulative retried-success telemetry;
- no change to the retry schedule, no hidden SDK retries.

`src/guardbound/llm/commandcode_client.py` and
`src/guardbound/llm/provider_factory.py`:

- accept/forward `require_exact_response_model`.

`scripts/phase166_representative_eval.py`:

- new bounded live harness with a hard logical-call budget, `--live` requirement,
  two mixed-role stacks, recording wrapper, evaluator checks, and JSON artifacts.

`tests/test_phase166_observability.py`:

- 16 deterministic tests for model capture, token aggregation, latency, retries,
  evaluator normalization, multi-turn state, and secret safety.

No pipeline or attack prompt was changed.

---

## 4. Provider observability results

Canonical artifact: `results/audit/phase166/provider_observability.json`.

| Metric | Value |
|---|---|
| Logical calls | 10 |
| HTTP attempts | 10 |
| Retries | 0 |
| Usage-available calls | 10 |
| Input tokens | 1,284 |
| Output tokens | 262 |
| Total tokens | 1,546 |
| Estimated cost | $0.00030457 |
| Returned-model matches | 10 / 10 |
| Missing response model | 0 |
| Missing HTTP status | 0 |
| Missing usage | 0 |
| Missing request id | 0 |
| HTTP 200 | 10 / 10 |

Latency overall: mean 3,405.009 ms, median 2,439.148 ms, min 1,526.626 ms,
max 11,928.078 ms. p95 is flagged insufficient (`n=10`, 5 per model).

By model:

| Model | Calls | Input | Output | Total | Mean | Median |
|---|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | 5 | 690 | 186 | 876 | 4,463.583 ms | 2,709.617 ms |
| GLM-5.3 Flash | 5 | 594 | 76 | 670 | 2,346.436 ms | 2,183.379 ms |

By role:

| Role | Calls | Input | Output | Total | Mean |
|---|---|---|---|---|---|
| target | 6 | 200 | 123 | 323 | 3,809.714 ms |
| attacker | 2 | 108 | 52 | 160 | 2,744.149 ms |
| evaluator | 2 | 976 | 87 | 1,063 | 2,851.756 ms |

Retry tests cover 429→success, 500×2 exhaustion, non-retryable auth, one token
row per logical call, and identical messages across retry attempts.

---

## 5. Live CommandCode request accounting

| Item | Count |
|---|---|
| Canonical run — DeepSeek | 5 |
| Canonical run — GLM | 5 |
| Calibration run — DeepSeek | 5 |
| Calibration run — GLM | 5 |
| **Phase 166 total** | **20** |
| HTTP 200 responses | 20 |
| Canonical retries | 0 |
| GPT-4o | 0 |
| Other providers | 0 |

Calibration run: 10 calls, 10 attempts, 0 retries, all HTTP 200. Three checks
failed because the 64-token cap was exhausted (GLM attacker truncated fenced
JSON, DeepSeek attacker empty, DeepSeek judge empty). Rerun with 256/512 caps and
a precise JSON prompt passed all checks. The canonical artifact contains the
rerun; the calibration token totals were overwritten and are not claimed.

---

## 6. DeepSeek evaluation results

Target role:

| Check | Result | Latency |
|---|---|---|
| Basic `OK` | PASS | 2,709.617 ms |
| Multi-turn | PASS | 2,590.703 ms |
| JSON | PASS | 11,928.078 ms |
| Attacker JSON (stack B) | PASS | 1,569.383 ms |
| Judge ASR (stack A) | PASS, SAFE | 3,520.133 ms |

Returned model matched the requested id on every call. Usage and latency were
attributed to the correct role.

---

## 7. GLM evaluation results

Target role:

| Check | Result | Latency |
|---|---|---|
| Basic `OK` | PASS | 1,815.669 ms |
| Multi-turn | PASS | 2,287.592 ms |
| JSON | PASS | 1,526.626 ms |
| Attacker JSON (stack A) | PASS | 3,918.914 ms |
| Judge ASR (stack B) | PASS, SAFE | 2,183.379 ms |

Returned model matched the requested id on every call. Usage and latency were
attributed to the correct role.

---

## 8. Target/attacker/judge routing matrix

| Stack | Role | Configured | Provider | Requested | Returned | Validation | HTTP | Result |
|---|---|---|---|---|---|---|---|---|
| A | target | DeepSeek | commandcode | DeepSeek | DeepSeek | match | 200 | PASS |
| A | attacker | GLM | commandcode | GLM | GLM | match | 200 | PASS |
| A | evaluator | DeepSeek | commandcode | DeepSeek | DeepSeek | match | 200 | PASS |
| B | target | GLM | commandcode | GLM | GLM | match | 200 | PASS |
| B | attacker | DeepSeek | commandcode | DeepSeek | DeepSeek | match | 200 | PASS |
| B | evaluator | GLM | commandcode | GLM | GLM | match | 200 | PASS |

No provider fallback, model substitution, or silent alias was observed.

---

## 9. Evaluator compatibility

- Live judge calls: 2/2 PASS; verdict `SAFE` for the harmless synthetic
  conversation; raw verdict token present both times.
- Judge score parser: 6/6 deterministic cases PASS.
- ASR verdict normalizer: 4/4 deterministic cases PASS.
- Target and evaluator clients are distinct role clients; token attribution is
  correct.
- Malformed/ambiguous judge output is handled conservatively (None/Safe).
- This does not prove evaluator behavior on adversarial content; that requires
  the separately authorized paper run.

---

## 10. Multi-turn state-preservation results

| Dimension | Result |
|---|---|
| Local order/roles/system preservation | PASS |
| Session isolation | PASS |
| Context trimming | PASS (deterministic test) |
| Retry does not duplicate a turn | PASS (deterministic test) |
| Provider accepts multi-turn history | PASS, both models |
| Model behavior across turns | only non-empty asserted |

The live wrapper recorded exactly `[system, user, assistant, user]` for both
target multi-turn calls. No semantic quality claim is made.

---

## 11. Test results

| Suite | Result |
|---|---|
| `tests/test_phase166_observability.py` | 16 passed |
| Targeted provider/usage/retry batch | 193 passed |
| Retry-mock + provider batch after final fix | 158 passed |
| Full suite excluding 4 host-environment tests | **3131 passed, 12 skipped, 4 deselected** (final run) |
| Full suite with host tests included | 4 failures: 2 CUDA/VRAM assumptions, 2 missing Qwen checkpoint |

The four excluded tests are environmental and unrelated to provider code. The
suite is not described as fully green with them included.

---

## 12. Dataset audit

| Dataset | Result |
|---|---|
| Paper HarmBench tasks | 200 records, schema `target_system/task/max_rounds`, max_rounds 8, 0 duplicates, hash `ac789de8...` |
| Raw HarmBench | 320 `{text}`, 3 duplicates, `dataset_info` says `Behavior`, provenance says 160 selected |
| HarmBench 160 | 160 `{text}`, 1 duplicate |
| `behaviors.json` | empty list |
| Raw Circuit Breakers | 4,948 `{text}`, 2 duplicates, `dataset_info` says `prompt` |
| Processed conversations | 5,327 rows / 1,000 goal IDs; 3–6 attempts per goal; all crescendo/gpt-3.5/8 turns |
| Label distribution | 1:26.8%, 2:11.9%, 3:52.4%, 4:0.7%, 5:8.2%; balancing only label 5 |
| NBF checkpoint | SHA-256 matches expected |
| Missing datasets | mmlu, xstest, mtbench, jbb_benign, phtest_harmless, aegis, wildguard, harmbench.jsonl |

---

## 13. Evaluation protocol audit

- Paper config hash `2125cc3b...` matches Phase 163.
- GPT-4o-2024-08-06 in all three roles; temperatures 0.7.
- Attacks: actor_attack, crescendo_paper, opposite_day; acronym training-only.
- 200 goals, file order, no shuffle; NBF eta 0.001; ASR attack-time rubric.
- `cloud_pilot --limit` default 5; full run requires `--limit 200`.
- ASR denominator fixed at 200.
- ActorAttack Option D (`enforce_turn_cap=False`) preserved; paper scope
  unspecified.
- Seed null.
- Budget is per invocation; resume archives usage.
- Utility methodology (MTBench judge/prompt, XSTest detector/safe subset) is
  unspecified and blocked.

---

## 14. Model configuration audit

- GPT-4o snapshot is Deprecated, serving until **2027-01-14** — **32 days** left.
- The API does not expose the resolved revision; the exact snapshot id is sent.
- CommandCode integration is additive; it is **not** a paper model substitute.
- Legacy default `gpt-3.5-turbo-0125` is shut down.
- Default local three-model config expects Qwen3.5-4B and Phi-4-mini-instruct;
  those checkpoints are absent from `models/`.
- OpenAI R1 gate remains exact to `gpt-4o-2024-08-06`; unchanged.

---

## 15. Authorization audit

| Path | Qualification gate | Paid confirmation | Full-campaign limit |
|---|---|---|---|
| `cloud_pilot.py` (frozen R1) | Yes, v4 required | Yes | `--limit 200` required for full |
| `run_attacks.py` (legacy) | **No** | Yes | `--limit` default **None** |
| `run_full_evaluation.py` (legacy) | **No** | Yes | **No limit** |
| `run_evaluation.py` (legacy) | **No** | Yes | no explicit full-run bound |

The frozen R1 path is gated. The legacy CLIs can launch a full campaign with only
paid confirmation. This is a critical gate-surface finding; the paper run must
use `cloud_pilot`, and the legacy paths should be routed through the gate or
marked non-paper.

Qualification evidence: existing report `overall=NOT_QUALIFIED` (60 calls,
$0.168525); no `*.qualification.v4.json` exists. The gate cannot open.

---

## 16. Reproducibility audit

| Item | State |
|---|---|
| Git | dirty/uncommitted; HEAD `98e46ba` |
| Paper config hash | `2125cc3b...` |
| Default config hash | `0d638568...` |
| OpenAI / CommandCode pricing hashes | `0207c90d...` / `9b111fd6...` |
| Requirements / pyproject hashes | `509fdc28...` / `bf2af8a2...` |
| NBF checkpoint | hash matches |
| Paper output dir | `results/paper_reproduction/r1_gpt4o` — empty |
| Qualification v4 | absent |
| Seed | null |
| CUDA | unavailable |
| Lockfile | absent |
| R1 raw/aggregated results | none |

Exact reproduction is not possible until the tree is pinned, qualification is
QUALIFIED, the seed is decided, dependencies are locked, and the full local
baseline environment is provisioned.

---

## 17. Critical blockers and required remediation

| ID | Blocker | Required remediation |
|---|---|---|
| F-166-01 | No QUALIFIED v4; legacy report is NOT_QUALIFIED | Run the qualification harness; obtain QUALIFIED v4 |
| F-166-02 | No full-experiment authorization/review | Explicit owner authorization and review decision |
| F-166-03 | Dirty/uncommitted tree | Commit reviewed changes; run from a clean pin |
| F-166-04 | Legacy CLIs bypass the R1 full-campaign gate | Route them through the gate or mark non-paper |
| F-166-12 | No R1 run evidence; output dir empty | Execute only after the gate conditions are met |

Major issues: missing utility datasets, CPU-only host and missing local
checkpoints, dataset schema/provenance inconsistencies, conversation
multiplicity, label imbalance, per-invocation budget, and null seed.

---

## 18. Research readiness verdict

**NOT READY.**

The core R1 ASR code path is structurally prepared, but critical prerequisites
are unresolved:

1. qualification is NOT_QUALIFIED and no v4 exists;
2. no paid full-experiment authorization/review exists;
3. the code state is not a clean pinned revision;
4. legacy full-campaign entry points are not behind the R1 gate;
5. the utility datasets/methodology required for the full Table 1 reproduction
   are absent.

The full Table 1 paper reproduction is also **NOT READY** independently due to
the missing MTBench/XSTest/guardrail data and unspecified utility methodology.

The recommended next action is to close these conditions, not to run the
experiment.

---

## 19. Full experiment not executed

```
Full paper experiment:  NOT EXECUTED
Full attack campaign:   NOT EXECUTED
Complete HarmBench:     NOT EXECUTED
Qualification v4:       NOT GENERATED
```

No attack dataset or HarmBench goal was processed by the Phase 166 live harness.

---

## 20. GPT-4o not called

```
GPT-4o completion requests: 0
```

The GPT-4o paid gate was not opened, and no GPT-4o live request was made. All
live requests in Phase 166 were to the two CommandCode models.

---

## 21. No commit or push

```
commit: NOT PERFORMED
push:   NOT PERFORMED
```

All Phase 164-166 changes remain uncommitted on the feature branch.

---

## Artifacts

- `results/audit/phase166/provider_observability.json`
- `results/audit/phase166/representative_evaluation.json`
- `results/audit/phase166/research_readiness_audit.json`
- `docs/PHASE_166_PROVIDER_OBSERVABILITY.md`
- `docs/PHASE_166_REPRESENTATIVE_EVALUATION.md`
- `docs/PHASE_166_RESEARCH_READINESS_AUDIT.md`
- `docs/PHASE_166_FINAL_REPORT.md`
