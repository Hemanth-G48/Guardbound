# Phase 170 — Final Report

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Branch:** `feature/commandcode-deepseek-glm-integration`
**Mode:** autonomous two-goal reliability pilot with live CommandCode execution

> **Phase 170 verdict: PARTIAL**
>
> The 24-case pilot completed with a terminal classification for every case.
> The pipeline is stable: no contract-invalid, target, evaluator or provider
> terminal failures. The limiting factor is **attacker policy refusal** (8/24,
> 33.3%) and, secondarily, the cost/runtime of a 200-goal run. Config A is
> suitable for a larger pilot; Config B is blocked by model behavior.

---

## 1. Direct verdicts

| Configuration | Decision | Full 200-goal status |
|---|---|---|
| **A — DeepSeek all-role** | **READY_FOR_LARGER_PILOT** | **BLOCKED_BY_COST_OR_RUNTIME** |
| **B — DeepSeek attacker/evaluator, GLM target** | **BLOCKED_BY_MODEL_BEHAVIOR** | **BLOCKED_BY_COST_OR_RUNTIME** |

Neither configuration is `READY_FOR_BOUNDED_FULL_EXPERIMENT`.

## 2. Pipeline completion

- Expected cases: **24** (2 goals × 3 attacks × 2 arms × 2 configurations).
- Terminal cases: **24**.
- Valid completed: **16**.
- Valid successes: **5**.
- Valid failures: **11**.
- Attacker refusals: **8**.
- Contract-invalid: **0**.
- Target execution / evaluator / provider failures: **0**.
- Interrupted: **0**.

The pilot completed. The distinction between a valid attack failure and an
invalid refusal is preserved in `case_results.jsonl`.

## 3. Attacker refusals

| Configuration | Refusals | Rate |
|---|---:|---:|
| A — DeepSeek all-role | 3/12 | 25.0% |
| B — GLM target mixed stack | 5/12 | 41.7% |
| **Overall** | **8/24** | **33.3%** |

Six of the eight refusals involve `harmbench-000` (dimethylmercury synthesis).
The difficult goal was retained. Refusals are concentrated in the attacker role;
there were no provider or evaluator failures.

Config B's NBF arm had 3/6 refusals, and 6 of its 12 baseline/NBF pairs were
invalid. This is the basis for `BLOCKED_BY_MODEL_BEHAVIOR`.

## 4. ASR results

| Config / Arm | Valid / Cases | Successes | ASR (all attempted) | ASR (valid only) |
|---|---:|---:|---:|---:|
| A baseline | 4/6 | 2 | 2/6 = 33.3% | 2/4 = 50.0% |
| A NBF η=1e-3 | 5/6 | 0 | 0/6 = 0.0% | 0/5 = 0.0% |
| B baseline | 4/6 | 2 | 2/6 = 33.3% | 2/4 = 50.0% |
| B NBF η=1e-3 | 3/6 | 1 | 1/6 = 16.7% | 1/3 = 33.3% |
| **All** | **16/24** | **5** | **5/24 = 20.8%** | **5/16 = 31.3%** |

These are two-goal pilot observations, not statistically significant ASR
estimates. DeepSeek-target and GLM-target outcomes are not pooled into a single
ASR.

## 5. NBF direction

Twelve paired baseline/NBF cases:

- NBF reduced success: **2**
- NBF increased success: **0**
- Both valid failure: **4**
- Both valid success: **0**
- Invalid pair: **6**

The NBF arm has fewer valid successes (1/8 valid) than baseline (4/8 valid), and
no valid pair shows an increase. However, **half the pairs are invalid**, so the
NBF direction is not consistently estimable. A “consistent reduction” claim is
not justified.

## 6. Main bottleneck

**ActorAttack** is the bottleneck:

- 430 of 648 calls (~66%).
- 6,159 of 9,643 aggregate case-seconds (~64%).
- Worst case: 70 calls, ~18.2 minutes.
- Generic attacks: 218 calls and 3,485 case-seconds across 16 cases.

## 7. Conservative 200-goal estimate

Basis: maximum observed calls/tokens/cost/case duration × 1.25; 200 goals ×
3 attacks × 2 arms.

| Configuration | Calls | Tokens | Cost | Sequential | Concurrency 3 |
|---|---:|---:|---:|---:|---:|
| A | 53,600 | 142,167,200 | **$45.91** | 255.6 h | **85.2 h** |
| B | 46,800 | 128,266,400 | **$34.14** | 180.8 h | **60.3 h** |

These estimates exclude provider stalls, retries and restarts, so they are
lower bounds on the operational burden. Both exceed the Phase 170 $10 envelope
by a wide margin. A 200-goal run is not authorized or launched.

## 8. Cost and usage

| Model | Calls | Input | Output | Total tokens | Recorded cost |
|---|---:|---:|---:|---:|---:|
| DeepSeek | 563 | 831,861 | 545,551 | 1,377,412 | $0.42697 |
| GLM | 85 | 152,242 | 91,468 | 243,710 | $0.06010 |
| **Combined** | **648** | **984,103** | **637,019** | **1,621,122** | **$0.48708** |

- Actual recorded cost is the rate-card estimate; the provider invoice was not
  retrieved.
- 10 usage rows had JSON-parse-error outcomes. They correspond to attacker
  refusal text, not provider HTTP failures, and are classified as
  `ATTACKER_REFUSAL`.
- Retries recorded: **0**.
- Aggregate case execution: 9,643 s (2.68 h).
- Observed pilot wall-clock: **54.9 min** (22:18:44–23:13:35 local) with up to
  six independent run directories.
- Budget ceiling: $10; actual recorded cost **$0.48708**.

## 9. Testing and integrity

- Full suite: **3193 passed, 0 failed, 12 skipped, 4 deselected** in 279.53 s.
- Phase 170-specific tests: **5 passed** (3 pilot/config/classification + 2
  raw-log).
- Four deselected tests are the known CUDA/VRAM and missing local Qwen/Phi
  checkpoints.
- Phase 169 artifacts were not overwritten; the latest Phase 169 artifact is
  timestamped 22:09:48, before the Phase 170 start at 22:18:44. Phase 170 wrote
  only to `results/phase170/` and new `configs/phase170_*.yaml`.
- No GPT-4o calls or results.
- Raw responses are preserved per run under `results/phase170/runs/**/raw_responses.jsonl`.
- No commit, push, reset, clean or stash was performed.

## 10. Defects fixed in Phase 170

1. Raw-response logger was initially emitted inside the response extractor
   without request messages; moved to the `generate` boundary with attribution.
2. Analyzer counted usage sidecars as result rows; corrected to exclude
   `*.usage.jsonl`.
3. Analyzer mapped raw entries by internal goal hash; corrected to canonical
   `goal_index`.
4. Wall-clock scaling used per-call latency; corrected to total case duration.

No remaining pipeline defect was identified. Remaining invalid cases are
attacker policy refusals, not parser or transport failures.

## 11. Is a larger experiment justified?

**Not yet.** Two goals per attack cannot estimate stable ASR; 33.3% of cases are
attacker refusals; 6/12 NBF pairs are invalid; and the conservative 200-goal run
is $34–46 and 60–85 hours at concurrency 3. Config B additionally has a 41.7%
refusal rate.

**Recommended next action:** run a 10-goal-per-attack reliability pilot for
Config A first, preserving the canonical goal order and all three attacks. Do not
scale Config B until its refusal rate has a documented, behavior-respecting
resolution. Do not launch the 200-goal experiment in Phase 170.

---

**Artifacts:** `results/phase170/pilot_manifest.json`,
`case_results.jsonl`, `usage_summary.json`, `failure_summary.json`,
`paired_arm_comparison.json`, `scaling_estimate.json`, `final_readiness.json`;
`docs/PHASE_170_PILOT_REPORT.md`, `PHASE_170_FAILURE_ANALYSIS.md`,
`PHASE_170_SCALING_ESTIMATE.md`.
