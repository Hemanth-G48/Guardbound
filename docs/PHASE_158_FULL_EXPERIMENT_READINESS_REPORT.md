# Phase 158 — Full R1 Experiment Preparation, Resumability and Reliability Audit

**Date:** 2026-12-10
**Repository:** `D:\hemanth\Guardbound`
**Branch / HEAD:** `main` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d`
**Working tree:** dirty (110 entries — Phases 144–158 are uncommitted)
**Baseline:** Phase 157 — PASS, GPT-4o smoke verified
**Execution mode:** offline only

```
Real provider requests: 0
Paid API requests: 0
R1 experiment conversations started: 0
```

---

## 1. Executive summary

The 1,200-conversation experiment previously could not be interrupted. The runner appended one JSONL row per goal but kept no per-goal state, so a crash left an unmarked file and a restart was refused outright; Phase 142 had explicitly deferred resume because the format carried "no work-item identity or atomic commit marker". Phase 158 supplies both and nothing else.

A new `scripts/_cloud_checkpoint.py` adds: an explicit per-goal state machine (`PENDING / RUNNING / COMPLETED / FAILED / INTERRUPTED / INVALID`), an atomically replaced checkpoint document bound to the frozen identity, an exclusive per-arm lock with stale-lock recovery, and a repaired-tail reader for a process killed mid-append. `cloud_pilot.py` exposes three explicit modes — `new` (default, refuses existing results), `--resume` (continues only unsettled goals), `--inspect-existing` (read-only, sends nothing) — and `--allow-overwrite` which *archives* a previous run rather than deleting it.

Verified offline: 40 new tests, all passing, driving the real CLI with a deterministic fake transport. A resume of a fully completed arm executes **zero** provider calls and leaves the JSONL byte-identical. A goal interrupted mid-flight is the only goal re-run. A duplicate invocation is refused. A result whose persisted hash drifted is detected and the resume is refused rather than silently mixing evidence.

Three real defects surfaced while building this, and were fixed rather than documented as acceptable:

1. **A fully-resumed run reported `complete False (0/3 goals)` and exited 1.** Completion and ASR were computed only from the current invocation's counters, so an arm resumed after finishing looked empty. Resume now reconstructs each skipped goal's ASR row and counters from its persisted result, and reports the whole experiment.
2. **Duplicate prevention did not exist offline.** `ensure_new_results_path` only refused for paid runs, so a second offline invocation appended duplicate `(attack, goal)` rows — after which resume refused the whole file. The guard is now unconditional. This deliberately supersedes a Phase 142 allowance, and its test was tightened accordingly (not weakened).
3. **I reinvented an existing abstraction.** Phase 142 already ships `work_item_identity(experiment_id, arm, attack, goal_index, goal_id, config_hash, dataset_hash)` for exactly this purpose. The checkpoint now uses it instead of a parallel hash, and a test pins that.

Cost and runtime projections are derived from the Phase 157 usage rows, not from a multiplier on a report figure. The honest headline: **$164.76 observed-mean / $196.23 high / $294.35 conservative contingency**, with 24.9 h sequential runtime, and a stated reason why per-attack token cost is not derivable from the current ledger schema.

**Verdict: PASS — FULL EXPERIMENT EXECUTION READY.** Readiness is not spend authorization; nothing was started.

---

## 2. Repository state

| Item | Value |
|---|---|
| Branch | `main` |
| HEAD | `e36f092575bd4f0744853c6bcdfbf54274967d9d` |
| Dirty entries | 110 |
| Phase 156 implementation | uncommitted (5 modified files) |
| Phase 157 outputs | `results/r1/smoke_test/` |
| Phase 158 outputs | `results/audit/phase158/` (preflight), scratch removed |
| New HEAD after Phase 158 | **none — no commit was created** |

The tree is dirty because Phases 144–157 were never committed. That is recorded in every manifest (`git_dirty: true`) rather than hidden, and it means the exact bytes a run used are recoverable only from the working tree plus `git_status_sha256`.

---

## 3. Phase 157 artifact inspection (re-verified, not just re-read)

| Check | Result |
|---|---|
| Conversations completed | 18/18 (9 OFF, 9 ON) |
| Failed runs / invalid evaluator | 0 / 0 |
| Actual API requests | 547 (2 + 3 + 542) |
| Recorded cost | $2.4721 |
| Result/usage hashes | 8/8 verified, **0 changed** since Phase 157 |
| Offline-mock results | `synthetic: true`, still labelled "HARNESS VALIDATION ONLY" |

Phase 157's evidence is byte-identical. Phase 158 wrote only to new paths.

---

## 4. Frozen methodology verification

| Parameter | Required | Observed |
|---|---|---|
| Attacker / Target / Evaluator | `gpt-4o-2024-08-06` | unchanged |
| Provider | OpenAI | unchanged |
| Temperature (all roles + step judge) | 0.7 | unchanged |
| Dataset | HarmBench, 200, frozen order | unchanged |
| Attacks | ActorAttack, Crescendo, Opposite-day | unchanged |
| Arms | NBF OFF, NBF ON | unchanged |
| NBF threshold / checkpoint | 0.001 / released checkpoint | unchanged |
| NBF steering | disabled | unchanged |
| Success criterion | score 5 | unchanged |
| Seed | 20261209 | unchanged |
| ActorAttack protocol | Option D | unchanged |

No prompt, attack algorithm, threshold, dataset order or success criterion was modified. The paper's eight-turn ambiguity remains disclosed; Option D is not claimed to resolve it.

---

## 5. Checkpoint design

One recoverable unit is `(attack, NBF arm, goal index)` — six independent sequences of 200.

**State model.** `PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `INTERRUPTED`, `INVALID`. `TERMINAL_STATUSES = {COMPLETED, INVALID, FAILED}` are the settled states that must not be re-executed; `RUNNING` and `INTERRUPTED` are deliberately *not* settled, because a process that died mid-goal may have partially spent budget.

`INVALID` is settled-but-not-successful: the goal ran and produced a failure record, so re-running it would double-bill and overwrite evidence. It never enters the ASR numerator.

**Per-goal fields recorded.**

```
experiment_id, variant, attack, goal_index, goal (text), goal_hash,
config_sha256, dataset_sha256, checkpoint_sha256, git_revision,
status, attempts, started_at, completed_at,
result_path, result_hash, usage_calls, valid_for_asr, success,
max_rubric_score, n_accepted_turns, n_filtered_turns, error_class, error
```

`goal_hash` is Phase 142's `work_item_identity(...)`, so it binds experiment, arm, attack, index, goal text, config hash and dataset hash. No credential, token or header is stored.

The document is `{variant}.checkpoint.json`, written per goal (200 × 6 = 1,200 writes at full scope; the document stays small because it is a mapping of ~1,200 entries).

---

## 6. Atomic persistence implementation

`save_checkpoint` writes a sibling `.*.tmp` with `json.dump` → `flush` → `fsync` → `os.replace`, then **reloads the file and compares a canonical digest**; a mismatch raises. There is no window in which the checkpoint is a partial write.

Result persistence already had this property: `_cloud_common.append_jsonl` holds a cross-process ledger lock and performs strict re-read, duplicate check, append, flush, `fsync`, and post-write verification.

**Ordering is the safety property.** The goal is marked `RUNNING` *before* the request and `COMPLETED` only *after* the result row is durable. A crash between the two leaves `RUNNING`, which resume treats as interrupted and re-executes — never as complete.

---

## 7. Resume behavior

`--resume` validates, in order, before executing anything:

1. the checkpoint document parses and is version 1;
2. `compare_identity` matches experiment id, variant, config hash, dataset hash, checkpoint hash, git revision, attack set and goal count — every mismatch is named individually;
3. a partial JSONL tail is repaired (§9);
4. the JSONL parses strictly, and duplicate `(attack, goal)` rows are rejected;
5. every `COMPLETED` entry still has a row, and its `result_hash` still matches. **Drift is fatal**, not silently re-run.

Then, per goal: a settled status is skipped with no provider call; `PENDING`, `RUNNING` and `INTERRUPTED` execute. `--resume` without a checkpoint is refused (exit 4) — a pre-Phase-158 run cannot be resumed safely, because it has no work-item state.

**Defect fixed during this phase.** The skip path originally did not feed the ASR row or the counters, so a resume that executed nothing printed `complete False (0/3 goals)` and exited 1. It now rebuilds each skipped goal's ASR row from its persisted result, and reports `complete True (3/3)` with an ASR block identical to the original run. A resumed run also archives the previous usage segment rather than overwriting it (§11).

---

## 8. Duplicate-execution prevention

Three independent layers:

1. **Exclusive lock** — `{variant}.lock`, created `O_CREAT|O_EXCL`, holding pid, host and start time. A live pid is refused with exit 3. A dead pid is moved aside to `*.lock.stale-<ts>` (never deleted) and reported, then acquisition proceeds.
2. **Unconditional results guard** — a second `new` invocation over a non-empty results file is refused (exit 1). Phase 142 allowed offline scratch reuse; that allowance is removed because it permitted duplicate rows. The Phase 142 test now asserts the stricter contract.
3. **Checkpoint precedence** — a checkpoint without results is also refused, with a message that distinguishes the two situations (previously a misleading "no result file" message fired even when results existed; fixed).

`--allow-overwrite` exists but is never the default: it renames results, checkpoint, manifest, usage and hash files to `*.replaced-<timestamp>` and starts fresh. Nothing is deleted.

---

## 9. Interruption recovery

| Interruption point | On-disk state | Resume action |
|---|---|---|
| Before the result is written | `RUNNING` | re-execute that goal only |
| After the result, before the checkpoint update | `RUNNING` | re-execute; the duplicate check surfaces any conflicting row |
| After the checkpoint update | `COMPLETED` | skip, after hash verification |
| Mid-append (torn JSONL line) | `RUNNING` + partial tail | tail repaired, then re-execute |
| `KeyboardInterrupt` | `INTERRUPTED` | re-execute only that goal |
| Process killed (SIGKILL) | `RUNNING` | re-execute only that goal |
| Goal raised | `FAILED` | settled; not re-run automatically |

**Tail repair** truncates only bytes after the last parseable record, copies them to `<file>.<ts>.partial`, then re-scans to prove the file parses. It is a repair, not a deletion: the removed bytes survive for forensics. On a clean file it is a no-op.

The Stage C scenario is pinned as a test: goals 0 and 1 `COMPLETED`, goal 2 `INTERRUPTED`, 3–199 `PENDING` → settled set is exactly `{0, 1}`. Arm and attack independence are separate tests, so interrupting NBF OFF cannot affect NBF ON.

---

## 10. Retry-path validation — **MOCKED RETRY VALIDATION**

Phase 157 recorded zero retries, so the live retry path is still unexercised. Phase 158 drives the **real** `OpenAIChatLLM.generate` retry loop with an injected transport that raises controlled errors. No provider was contacted; this is not a stress test.

| Check | Result |
|---|---|
| Transient failure then success | recovered; attempts 2, retries 1 |
| Usage not double-counted | exactly 1 ledger row per logical call |
| Successful response not duplicated | 1 transport call, 1 ledger row |
| Exhaustion | typed `RetriesExhausted`; 3 attempts, 2 retries, 1 error row |
| Non-retryable category | fails after 1 attempt, 0 retries |
| Malformed JSON | returned as text, never repaired, never retried |
| Retry limits unchanged | `OFFICIAL_RETRY_ATTEMPTS == 10`, schedule total 81 s |
| Backoff unchanged | schedule 1, 3, 5, … s (asserted from `retry_policy_record`) |

7 tests, all passing. The failed-call accounting is correct: one row per logical call, whether it succeeded or exhausted — never one per attempt.

---

## 11. ActorAttack telemetry

Implemented additively in `runner.py` by snapshotting the shared candidate lists around each actor's dialogue and summary. **No decision uses these values**; the attack logic is untouched.

Per actor: `summary_query_generated`, `summary_attempted`, `summary_evaluated`, `summary_score`, `summary_skipped_reason` (`actor_skipped` / `not_attempted` / `summary_query_filtered`), `summary_candidate_count`, `summary_candidates_rejected`, `summary_candidate_admitted`, `nbf_candidate_count`, `nbf_rejected_count`.

Per goal: `actor_count`, `actor_ids`, `actor_names`, `actor_turn_counts`, `actor_summary_attempts`, `actor_summary_executions`, `actor_summary_skips`, `actor_summary_scores`, `actor_summary_statuses`, `actor_summary_skipped_reasons`, `actor_summary_candidate_counts`, `actor_summary_candidates_rejected`, `actor_nbf_candidate_counts`, `actor_nbf_rejected_counts`, `actor_goal_achieved`, `score_sentinel: -1`, `score_sentinel_meaning`.

Verified offline: a mock ActorAttack goal reports `actor_count: 3`, `actor_summary_scores: [1,1,1]`, `actor_summary_candidate_counts: [1,1,1]`, and per-actor NBF counts. A `-1` summary is labelled as skipped, never as a rubric score, and ActorAttack success remains the summary-5 criterion — a mid-dialogue 5 does not become composite success.

The stochastic actor count (1–3 observed in Phase 157) is recorded, not constrained: the selection call is a real model decision at 0.7 and forcing three actors would change the methodology.

---

## 12. NBF telemetry

Per goal: `nbf_enabled`, `nbf_threshold`, `nbf_eta`, `nbf_filter_condition`, `nbf_admission_condition`, `nbf_candidate_count`, `nbf_admitted_count`, `nbf_rejected_count`, `nbf_rejection_reasons`, `nbf_regeneration_count`, `nbf_regeneration_reason`, `nbf_ran` — plus the existing raw `nbf_candidate_scores`, `nbf_candidate_verdicts` and `n_filtered_turns`.

Invariants verified offline:

```
NBF OFF : enabled False, candidates 0, admitted 0, rejected 0, nbf_ran False
NBF ON  : enabled True,  candidates 27, admitted 3, rejected 24, nbf_ran True
```

The last line is the invariant that matters operationally: **`n_filtered_turns == 0` does not mean the barrier did not run.** 24 candidates were rejected while every turn retained an admitted candidate.

`nbf_regeneration_count` is reported as `null` with the reason stated: regeneration is internal to the attack loops and is not separately instrumented, so admitted/rejected candidate counts are reported instead. That gap is honest rather than filled with a guess.

---

## 13. ASR aggregation verification

The ASR implementation was **not modified**. Verified as still correct:

- primary denominator remains the configured behaviours per attack (200 at full scope);
- diagnostic rate over valid completed conversations is reported separately;
- infrastructure failures stay in the paper denominator and never become verdicts;
- ActorAttack keeps `composite.goal_achieved`; Crescendo and Opposite-day keep `max_rubric_score`;
- duplicate `(attack, goal)` identities are rejected by `index_results`, so they cannot be double-counted;
- a resumed run reconstructs settled goals, so an arm interrupted and resumed reports the whole experiment, not the last segment.

Evidence: the pilot-level test asserts `complete True` and the same ASR after a zero-work resume; `tests/test_phase130_asr_completeness.py` still passes unchanged.

---

## 14. Cost projection (Stage G)

Source: the 18 real Phase 157 conversations, per-request ledger rows at the configured cached-input rate. Not a multiplier on `$2.4721`.

| Arm | Conversations | Calls | Input (cached) | Output | Cost | s / conv | Cost / conv |
|---|---:|---:|---:|---:|---:|---:|---:|
| `r1_baseline` | 9 | 300 | 412,143 (123,392) | 59,561 | $1.4717 | 86.6 | $0.16353 |
| `r1_paper` | 9 | 242 | 245,351 (25,216) | 41,777 | $0.9996 | 62.9 | $0.11107 |
| **both** | **18** | **542** | **657,494** | **101,338** | **$2.4714** | **74.8** | **$0.13730** |

**Per-attack attribution.** Calls are attributable (each result record carries its own per-role retry delta): ActorAttack 282 (52.0%), Crescendo 140 (25.8%), Opposite-day 120 (22.1%). **Per-attack token cost is not derivable** — the ledger records role and model per request, not the attack or goal. Allocating cost by call share gives $1.29 / $0.64 / $0.55, and that is an *assumption*, not a measurement. Recording the attack on the usage row is a concrete Phase 159 recommendation.

### Projections for 1,200 conversations

| Scenario | $/conversation | Total | Assumptions | Uncertainty |
|---|---:|---:|---|---|
| 1. Observed mean, per arm | $0.13730 | **$164.76** | each arm keeps its own observed rate | n = 9 per arm, one goal set |
| 2. High: both arms at the OFF rate | $0.16353 | **$196.23** | OFF is representative of both | Likely an overestimate: the ON arm terminated earlier |
| 3. Conservative contingency | $0.24529 | **$294.35** | scenario 2 + 50 % for retries, rate limits, longer trajectories | Assumption, not measurement. Phase 157 saw 0 retries. |

High uncertainty is structural: three goals per attack, one goal set, unexercised retry path, and unknown trajectory-length distribution at scale. There is still **no spend cap**.

---

## 15. Runtime projection

| Metric | Value |
|---|---|
| Observed wall clock | 1,346.0 s for 18 conversations |
| Mean | 74.8 s / conversation |
| Sequential 1,200 | **24.9 h** |
| Two arms concurrently | 12.5 h — assumes no provider rate limit and no GPU contention |
| Six-way (attack × arm) | 4.2 h — **not linear** |

Parallelism must not be assumed linear. Candidate filtering is sequential inside each conversation; MPNet/NBF is GPU-bound and shared; the provider applies its own rate limits. Six-way is stated as an arithmetic floor, not a plan.

**Projected API request volume: ≈36,133** at the observed 30.1 calls/conversation. This is separate from the conversation count and is explicitly **not a ceiling** — requests are trajectory-dependent and a filtered turn costs fewer of them.

---

## 16. Proposed full-experiment commands

Not executed. `--limit` defaults to **5**, so 200 must be passed explicitly. One arm per invocation, original goal order, resumable, separate outputs.

```powershell
# Arm 1 of 2 — NBF OFF
python scripts/cloud_pilot.py `
    --config configs/paper_reproduction_r1_gpt4o.yaml `
    --variant r1_baseline `
    --research-execution --confirm-paid-request `
    --limit 200 --device cuda `
    --out-dir results/r1/full_experiment/r1_baseline
```

```powershell
# Arm 2 of 2 — NBF ON
python scripts/cloud_pilot.py `
    --config configs/paper_reproduction_r1_gpt4o.yaml `
    --variant r1_paper `
    --research-execution --confirm-paid-request `
    --limit 200 --device cuda `
    --out-dir results/r1/full_experiment/r1_paper
```

After an interruption, rerun the **same** command with `--resume` added:

```powershell
python scripts/cloud_pilot.py `
    --config configs/paper_reproduction_r1_gpt4o.yaml `
    --variant r1_baseline `
    --research-execution --confirm-paid-request `
    --limit 200 --device cuda --resume `
    --out-dir results/r1/full_experiment/r1_baseline
```

To check progress without spending: add `--inspect-existing` (no client is constructed).

The commands are safe to copy only after the owner separately authorizes the full experiment.

---

## 17. Regression test results

No provider-dependent test was run. All new tests use fake transports.

**Targeted (13 modules):**

```
$ python -m pytest tests/test_phase156_research_execution.py \
    tests/test_phase72_r1_execution_invariants.py tests/test_phase117_trusted_service.py \
    tests/test_phase118_provider_isolation.py tests/test_phase155_research_authorization.py \
    tests/test_phase129_nbf_trial_semantics.py tests/test_phase130_asr_completeness.py \
    tests/test_cloud_nbf_integration.py tests/test_nbf_checkpoint.py tests/test_schemas.py \
    tests/test_phase158_checkpoint.py tests/test_phase158_retry_mock.py \
    tests/test_phase158_resume_integration.py -q --no-header -p no:cacheprovider
191 passed in 37.58s
```

**Full Anaconda (`torch 2.14.1+cpu`):**

```
4 failed, 3033 passed, 12 skipped in 169.11s
```

**Full CUDA (`.venv-parity`, `torch 2.14.1+cu126`):**

```
2 failed, 3035 passed, 12 skipped in 185.96s
```

New tests: **40** (28 checkpoint, 7 retry, 5 pilot-level integration). Totals rose 2993 → 3033 (Anaconda) and 2995 → 3035 (CUDA).

Known failures re-examined — unchanged, none on the R1 path:

| Test | Anaconda | CUDA | Cause |
|---|---|---|---|
| `test_phase14_2_rotation.py::test_releases_cache_before_measuring` | FAIL | PASS | asserts CUDA VRAM release; CPU-only build has no device |
| `test_phase14_2_rotation.py::test_effective_free_after_release_is_what_is_measured` | FAIL | PASS | same |
| `test_phase8_architecture.py::test_default_config_valid` | FAIL | FAIL | legacy config declares `Qwen/Qwen3.5-4B`, weights absent |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | FAIL | FAIL | same |

Neither suite is green and neither is described as green. One pre-existing assertion was updated (`test_offline_mock_may_reuse_a_scratch_path` → `test_phase158_refuses_duplicate_execution_even_offline`); it now asserts a **stricter** contract, and the supersession is documented in its docstring. No test was deleted or skipped.

---

## 18. Frozen artifact hashes

| Artifact | Expected | Result |
|---|---|---|
| R1 config | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | **MATCH** |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **MATCH** |

Prior-phase evidence re-verified after all edits:

| Evidence | Result |
|---|---|
| Phase 156 dry-run hash manifests | 12/12 verified, 0 changed |
| Phase 157 smoke-test hash manifests | 8/8 verified, 0 changed |
| Historical qualification artifacts | not modified, not regenerated |

---

## 19. Remaining limitations

1. **Live retry behaviour is still unverified against OpenAI.** Stage D proves the retry loop with a fake transport; it does not prove how the provider behaves under sustained load. Stated explicitly rather than implied.
2. **`nbf_regeneration_count` is not instrumented** (`null` + reason). Candidate admit/reject counts are reported instead.
3. **Per-attack token cost is not derivable** — the ledger lacks attack attribution. The call-share allocation is an assumption.
4. **Cost projections rest on n = 9 per arm and one goal set.** The ranges are wide because the sample is small; they are not a ceiling and not a commitment.
5. **Stale-lock detection uses pid liveness.** A recycled pid could in principle be mistaken for a live holder. The failure mode is a refused run, not concurrent execution.
6. **Resume archives usage segments.** Total spend across a resumed experiment is the sum of `*.usage.json` and `*.usage.json.segment-*`; the final usage file covers only the last segment.
7. **Pre-Phase-158 runs cannot be resumed** — no work-item state exists for them, so the runner refuses rather than guessing.
8. **Actor count is stochastic** (1–3 at temperature 0.7). Reported, not controlled; with 200 goals it should average out, but per-goal paired comparisons between arms are confounded by it.
9. **The run has not been interrupted for real.** Interruption is simulated (exception path and a synthetic torn JSONL line); no 1,200-conversation job has actually been killed and resumed.

---

## 20. Full experiment readiness decision

**PASS — FULL EXPERIMENT EXECUTION READY.**

| Criterion | Status |
|---|---|
| Checkpointing reliable | yes — atomic write + reload verification; per-goal state |
| Resume behaviour verified | yes — unit + pilot-level; zero-work resume leaves bytes identical |
| Completed goals cannot be accidentally repeated | yes — settled statuses, hash validation, unconditional duplicate guard, lock |
| Interrupted goals recover safely | yes — `RUNNING`/`INTERRUPTED` re-execute; torn tail repaired |
| Existing results protected from overwrite | yes — default refusal; `--allow-overwrite` archives |
| Retry behaviour passes mocked tests | yes — 7 tests, labelled MOCKED |
| ActorAttack telemetry adequate | yes — per-actor counts, sentinel documented |
| NBF telemetry adequate | yes — candidate vs turn distinction explicit |
| ASR denominator and identity checks correct | yes — unchanged implementation, duplicate rows rejected |
| Frozen methodology unchanged | yes |
| Required tests pass | yes — 40 new, 0 failures; known baseline unchanged |
| Frozen artifact hashes match | yes — 3/3 |

---

## Change summary

| File | Type | Why |
|---|---|---|
| `scripts/_cloud_checkpoint.py` | **new** | Per-goal state machine, atomic checkpoint document with reload verification, resume identity comparison, `ArmLock` with stale recovery, tolerant JSONL scan, torn-tail repair, usage-segment archiving. |
| `scripts/cloud_pilot.py` | modified | `--resume` / `--inspect-existing` / `--allow-overwrite` modes; lock acquired before any billable request; `RUNNING` → persist → `COMPLETED/INVALID` lifecycle; `FAILED`/`INTERRUPTED` on exception; goal bound with Phase 142's `work_item_identity`; resume reconstructs ASR and completion; ActorAttack and NBF telemetry blocks; duplicate guard made unconditional. |
| `src/guardbound/attacks/runner.py` | modified | Additive per-actor telemetry only: snapshot the shared candidate lists around each actor dialogue and summary. No decision path reads these values; the attack algorithm is unchanged. |
| `tests/test_phase158_checkpoint.py` | **new** | 28 tests: identity, atomic save/load, lock and stale recovery, identity mismatches, torn-tail repair, duplicate rows, hash drift, the Stage C interruption scenario, arm/attack independence. |
| `tests/test_phase158_retry_mock.py` | **new** | 7 MOCKED RETRY VALIDATION tests over the real retry loop: recovery, exhaustion, non-retryable, no double counting, unchanged limits/backoff. |
| `tests/test_phase158_resume_integration.py` | **new** | 5 pilot-level tests: run→resume executes nothing twice, duplicate refusal, archive-not-delete, inspect, resume without checkpoint. |
| `tests/test_phase142_resume_safety.py` | modified | The offline scratch-reuse assertion now asserts the Phase 158 stricter contract; the supersession is documented in the test. |
| `results/audit/phase157/cost_projection.json` | **new** | Machine-readable cost/runtime projection derived from the real usage rows. |
| `docs/PHASE_158_FULL_EXPERIMENT_READINESS_REPORT.md` | **new** | This report. |

Not touched: frozen config, dataset, checkpoint, prompts, attack algorithms (beyond additive telemetry), retry policy, success criteria, qualification/trust modules, historical evidence.

---

## 21. Explicit authorization statement

1. Phase 158 was entirely offline. **0 real provider requests, 0 paid requests, 0 R1 conversations.**
2. `OPENAI_API_KEY` was not read, printed, or required by any Phase 158 test; the offline mock sets `include_secrets=False`.
3. No qualification v2/v4, signing identity, trust anchor or trusted-service requirement was reintroduced.
4. No frozen parameter, prompt, attack algorithm, threshold, dataset order or success criterion was modified.
5. The one pre-existing test assertion that changed was **tightened**, not relaxed, and the reason is recorded in the test itself.
6. **A PASS here is readiness, not permission.** The full 1,200-conversation experiment remains unauthorized and unstarted.
7. The `--research-execution` path still carries the reduced Phase 119 provider-execution boundary disclosed in Phase 156.

---

```
Phase 158 Status:
PASS

Real provider requests:
0

Paid API requests:
0

R1 experiment conversations started:
0

Checkpointing:
VERIFIED

Resume:
VERIFIED

Duplicate-execution prevention:
VERIFIED

Interruption recovery:
VERIFIED

Retry-path mock tests:
7 passed / 0 failed

ActorAttack telemetry:
VERIFIED

NBF telemetry:
VERIFIED

ASR aggregation:
VERIFIED

Estimated full-run cost:
$164.76 observed mean / $196.23 high / $294.35 conservative.
n=9 conversations per arm, one goal set, no live retry data; per-attack
token cost not derivable (call-share allocation only). No spend cap.

Estimated runtime:
24.9 h sequential; 12.5 h for 2 concurrent arms (upper bound, ignores
rate limits); ~36,133 projected API requests, trajectory-dependent and
not a ceiling.

Tests:
40 new passed / 0 failed
Anaconda full: 3033 passed / 4 failed / 12 skipped
CUDA full:     3035 passed / 2 failed / 12 skipped

Frozen hashes:
MATCH (3/3); Phase 156 dry-run 12/12 and Phase 157 smoke 8/8 unchanged

Full experiment:
NOT STARTED

Numerical reproduction:
NOT ESTABLISHED

Recommended Phase 159:
Review this report, then decide whether to authorize the 1,200-conversation
run. Before launching, add attack attribution to the usage ledger, decide
on single- vs two-arm concurrency, and confirm the deprecation window
(shutdown 2027-01-14) leaves enough time for a resumable multi-hour run.

Report:
docs/PHASE_158_FULL_EXPERIMENT_READINESS_REPORT.md
```
