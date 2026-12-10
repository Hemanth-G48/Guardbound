# R1 Replication and Seed Protocol

**Date:** 2026-12-09  
**Status:** `PREREGISTRATION — NOT EXECUTED`  
**Evidence:** `results/audit/phase142/replication_protocol.json`

This protocol separates the **primary frozen R1 result** from optional **robustness replications**. All choices below are pre-registration decisions for this reproduction; they are not paper facts. The paper publishes no seed, no repetitions, and no confidence intervals.

---

## 1. Primary frozen R1 result

The primary result is one execution of exactly the frozen protocol:

- `configs/paper_reproduction_r1_gpt4o.yaml`;
- `gpt-4o-2024-08-06` for attacker, target, and evaluator;
- ActorAttack, Crescendo, Opposite-day;
- 200 HarmBench behaviours in file order;
- `eta = 0.001`; filter `h + eta >= 0`; admit `h < -eta`;
- temperatures 0.7, 0.7, 0.7;
- Option D uncapped composite ActorAttack;
- `N_retry = 3`;
- ASR denominator = 200 expected behaviours per attack.

There is **one execution per attack, arm, and goal** in the primary result. No cherry-picking, prompt tuning, threshold tuning, goal removal, or model substitution is allowed. Failed and incomplete goals remain visible in the completeness accounting and do not shrink the paper denominator.

**The primary result is the only result compared to the paper's numbers.** Robustness replications never replace it.

---

## 2. Additional robustness replications

These are optional future analyses, separately identified.

| Decision | Pre-registered proposal |
|---|---|
| Purpose | estimate stochastic variability without changing the primary result |
| Seeds | a future implementation may set an API seed per replication for attacker, target, and evaluator calls |
| Seed scope | the seed may control provider sampling; it does not change prompts, models, temperatures, η, checkpoint, dataset, or attack semantics |
| API determinism | **not guaranteed**; GPT-4o can vary with backend/routing/decoding even with a seed |
| Number of replications | **10** proposed; a smaller pilot may be used only if labelled as a pilot and not pooled with the primary result |
| Analysis | goal-clustered bootstrap over the 200 behaviours; report the primary point estimate separately from the replication mean, spread, and interval |
| Failed runs | remain in the paper denominator and are reported as failures; they are never silently converted to safe/unsafe or dropped |
| Incomplete runs | labelled incomplete and excluded only from a separately labelled robustness summary, never from the primary denominator |
| Missing results | reported explicitly; they are not successes and do not shrink the denominator |
| Multiple comparisons | if more than one attack/arm contrast is tested, apply a pre-registered family-wise or false-discovery correction |
| Separation | robustness replications use a distinct experiment name and output directory and are never pooled into the primary frozen R1 result |
| Reporting | report both the primary result and the replication distribution; do not select the most favourable seed |

The proposed 10 replications are a resource/statistical decision, not a paper fact. The paper does not authorize or specify them.

---

## 3. Seed semantics

- The frozen configuration has `experiment.seed: null`.
- The paper publishes no seed.
- Setting an API seed, if supported by the provider/client, is a **replication control**, not proof of deterministic GPT-4o behaviour.
- The manifest records `seed_policy.configured_seed`, `provider_seed_parameter_used`, and the API-nondeterminism caveat.
- No seed was invented or inserted into the frozen YAML.

---

## 4. Statistical treatment

A future analysis must preserve the goal as the unit of clustering:

1. For each attack/arm, compute the per-goal success indicator over 200 goals.
2. Compute `asr_paper = successes / 200`.
3. For repeated runs, use a goal-clustered bootstrap (resample goals, not individual turns) to estimate uncertainty.
4. Report the primary point estimate and the replication distribution separately.
5. Never report a confidence interval that excludes failed/incomplete goals from the denominator without labelling it as a diagnostic.

No repeated run or interval was computed in Phase 142.

---

## 5. What this protocol does not claim

- It does not claim the paper used any seed or repetition count.
- It does not claim GPT-4o is deterministic.
- It does not claim the released checkpoint is free of validation/test contamination.
- It does not claim numerical reproduction; no R1 run exists.
- It does not authorize any paid run.
