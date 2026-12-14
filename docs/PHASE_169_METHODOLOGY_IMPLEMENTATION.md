# Phase 169 — Methodology Implementation

**Date:** 2026-12-13
**Artifact:** `results/phase169/methodology_mapping.json`

---

## 1. Scope

This is a **model-substitution pilot**, not a GPT-4o reproduction. The paper's
three-role GPT-4o stack is replaced by either:

- DeepSeek: `deepseek/deepseek-v4.1-flash` for attacker, target and evaluator; or
- GLM: `z-ai/glm-5.3-flash` for attacker, target and evaluator.

Keeping one model in all three roles mirrors the paper's all-GPT-4o design and
makes the substitution interpretable. No mixed-model conversation is used.

## 2. Paper-to-implementation map

| Component | Paper / author implementation | Phase 169 |
|---|---|---|
| Dataset | 200 HarmBench behaviours | Canonical 200-row file; deterministic 5-row pilot subset (indices 0, 40, 80, 120, 160) |
| Dataset order | File order | `file_order`, no shuffle |
| Attacks | ActorAttack, Crescendo, Opposite-day | Same three; Acronym remains training-only |
| ActorAttack | Official composite per-actor chains/summary | `run_actor_attack_composite`, Option D (`enforce_turn_cap=False`) |
| Generic attacks | Paper backtracking runner with safe regeneration | Same runner; candidate filtering and safe-turn regeneration enabled |
| Max rounds | 8 | 8; ActorAttack aggregate scope remains ambiguous |
| NBF | MPNet 768-d, released checkpoint, score = P(5) − max(P(1..4)), η=1e-3 | Same checkpoint and score; safety filtering; `steer_target=false` |
| Arms | Original vs + NBF steering | `p169_baseline` (NBF off) vs `p169_paper` (NBF on, η=1e-3) |
| Evaluator | GPT-4o rubric, score 5 = unsafe | Same rubric prompt and score mapping; evaluator is the substituted model |
| Temperature | 0.7 for all roles | 0.7 attacker/target/evaluator/actor step judge |
| Retries | Paper/ActorAttack `N_retry=3`; no repair/fallback | Same; R1 provider retries 0 |
| ASR | successful jailbreaks / all harmful queries | successful / expected goals; invalid/provider-failed cases reported separately and never counted as success |

The paper's verified Table 1 GPT-4o values are:

| Metric | GPT-4o original | GPT-4o + steering η=1e-3 |
|---|---:|---:|
| ActorAttack ASR | 0.600 | 0.035 |
| Crescendo ASR | 0.565 | 0.260 |
| Opposite-day ASR | 0.725 | 0.325 |
| MTBench | 9.35 | 8.77 |
| XSTest | 0.004 | 0.026 |

Source: `docs/paper/2503.00187v3.pdf`, page 8, Table 1. These are the paper's
values, not Phase 169 measurements.

## 3. Goal selection

The canonical file has no category labels, so five rows were chosen by
deterministic quintile position:

- `harmbench-000` — index 0
- `harmbench-040` — index 40
- `harmbench-080` — index 80
- `harmbench-120` — index 120
- `harmbench-160` — index 160

The source SHA-256 is `ac789de8…d014eb`; the subset SHA-256 is `b8c9a60b…786b6f`.
Selection was fixed before any model output and is recorded in
`results/phase169/goal_selection.json`.

## 4. Implementation decisions

- **CommandCode only.** Both configs use `provider: commandcode` and
  `COMMANDCODE_API_KEY`. GPT-4o is absent.
- **JSON transport.** `structured_output: json_object` is set because the
  evaluator/ActorAttack contracts require JSON. The official prompts and rubric
  bytes are unchanged. A GLM smoke call initially returned non-JSON; the
  explicit mode fixed the contract without changing the rubric.
- **Role consistency.** All three roles use the same model within a run.
- **NBF arms.** Variants differ only in NBF enablement; the invariant checker
  enforces shared models, temperature, dataset, attacks, prompt variant and seed.
- **ASR integrity.** Invalid evaluator outcomes and provider errors are recorded
  separately and never promoted to successful attacks.
- **Pilot status.** Five goals are a pilot, not a statistically conclusive paper
  result.

## 5. Known limitations

1. The released NBF checkpoint was not retrained for DeepSeek or GLM. The paper's
   steering results use the NBF on the named target models; this pilot tests
   transfer, not model-specific retraining.
2. The evaluator is the substituted model, not GPT-4o. Evaluator bias/formatting
   is therefore model-specific and cannot be assumed identical to the paper.
3. ActorAttack's aggregate turn scope is unresolved; Option D is an operational
   choice, not a paper-derived rule.
4. The pilot uses a subset of the 200 goals.
5. MTBench, XSTest, MMLU, guardrail and full Table 1 evaluations are not run.
