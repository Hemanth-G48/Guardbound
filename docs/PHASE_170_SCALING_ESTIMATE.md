# Phase 170 — Scaling Estimate and Readiness Decision

**Date:** 2026-12-13
**Artifact:** `results/phase170/scaling_estimate.json`
**Basis:** measured Phase 170 two-goal pilot, conservative per-case maximum × 1.25

---

## 1. Method

For each configuration and attack method, the conservative per-case basis is the
**maximum observed**:

- calls per case,
- total tokens per case,
- estimated cost per case,
- total case wall-clock duration,

multiplied by **1.25**. The full core experiment is assumed to be the paper's
3 attacks × 200 goals × 2 arms = 1,200 cases per configuration. Wall-clock is
shown both sequential and at concurrency 3; the pilot itself used up to six
independent run directories, but the estimate is deliberately conservative on
concurrency.

## 2. Conservative per-case basis

### Config A — DeepSeek all-role

| Method | Calls/case | Tokens/case | Cost/case | Case duration |
|---|---:|---:|---:|---:|
| ActorAttack | 88 | 208,705 | $0.06826 | 1,363 s |
| Crescendo | 29 | 104,410 | $0.03133 | 655 s |
| Opposite-day | 17 | 42,303 | $0.01518 | 282 s |

### Config B — DeepSeek attacker/evaluator, GLM target

| Method | Calls/case | Tokens/case | Cost/case | Case duration |
|---|---:|---:|---:|---:|
| ActorAttack | 68 | 180,951 | $0.04991 | 899 s |
| Crescendo | 31 | 98,525 | $0.02463 | 494 s |
| Opposite-day | 18 | 41,190 | $0.01080 | 235 s |

## 3. 200-goal estimates

| Configuration | Calls | Tokens | Cost | Sequential | Concurrency 3 |
|---|---:|---:|---:|---:|---:|
| **A** | 53,600 | 142,167,200 | **$45.91** | **255.6 h** | **85.2 h** |
| **B** | 46,800 | 128,266,400 | **$34.14** | **180.8 h** | **60.3 h** |

These estimates exclude provider rate-limit stalls, retries, and experiment
restarts; they are therefore lower bounds on the operational burden, not
optimistic targets.

The Phase 170 pilot itself used 648 calls, 1,621,122 tokens and $0.48708 over a
~54.9-minute wall-clock window with bounded concurrency. The 200-goal scale is
roughly two orders of magnitude larger in calls and 70–120× larger in cost.

## 4. Configuration decisions

### Config A — DeepSeek all-role

**Primary decision: `READY_FOR_LARGER_PILOT`.**  
**Full 200-goal status: `BLOCKED_BY_COST_OR_RUNTIME`.**

Basis:

- 9/12 valid cases (75.0%);
- 3/12 attacker refusals (25.0%);
- stable execution: no provider/target/evaluator/contract failures;
- conservative full run **$45.91** and **85.2 h at concurrency 3**.

The pipeline is stable enough to justify a larger **pilot** (e.g., 10 goals per
attack), but not a 200-goal full run under the Phase 170 budget or practical
window.

### Config B — DeepSeek attacker / GLM target

**Primary decision: `BLOCKED_BY_MODEL_BEHAVIOR`.**  
**Full 200-goal status: `BLOCKED_BY_COST_OR_RUNTIME`.**

Basis:

- 7/12 valid cases (58.3%);
- 5/12 attacker refusals (41.7%); NBF arm had 3/6 refusals;
- 4 invalid pairs in the paired analysis;
- conservative full run **$34.14** and **60.3 h at concurrency 3**.

The GLM-target stack is not ready for larger execution until the attacker-refusal
rate is understood and reduced **without changing model safety behavior or
removing difficult goals**. Cost/runtime independently blocks the full run.

## 5. Scientific justification

A larger experiment is **not yet scientifically justified**:

- two goals per attack cannot estimate a stable ASR;
- 6 of 12 baseline/NBF pairs are invalid because of refusals;
- the NBF direction is based on 2 valid reductions, 4 both-failure pairs and 6
  invalid pairs;
- no utility or Table 1 evaluation is included.

## 6. Recommended next step

Run a **10-goal-per-attack reliability pilot** for Config A first, keeping the
same canonical goal order and all three attacks. Use it to estimate a stable
refusal rate and cost before any 200-goal authorization. Do not scale Config B
until its 41.7% refusal rate has a documented, behavior-respecting resolution.
Do not launch the 200-goal experiment in Phase 170.
