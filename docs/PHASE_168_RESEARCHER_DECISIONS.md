# Phase 168 — Researcher Decision Register

**Date:** 2026-12-13
**Artifact:** `results/audit/phase168/researcher_decision_register.json`

> **No decision is approved.** This document records what the researcher must
> decide. Recommendations are evidence-based, not approvals.

---

## 1. Status

| Decision | Question | Recommended | Blocks v4 | Blocks core R1 | Blocks full Table 1 |
|---|---|---|---|---|---|
| **D-01** | 0.80 or 0.90 context-recall gate? | **0.80 + `target_continuity.v2`** | Yes | Yes | Yes |
| **D-02** | Accept seed 20261209? | **Accept + acknowledge provider nondeterminism** | No | Yes | Yes |
| **D-03** | ActorAttack Option D? | **Retain `enforce_turn_cap=False` + disclose** | No | Yes | Yes |
| **D-04** | Core ASR, full Table 1, or staged? | **Staged: core ASR first** | No | Yes | Yes |
| **D-05** | Authorize qualification v4? | **After D-01 + provisioning + clean revision** | Yes | Yes | Yes |
| **D-06** | Authorize paid core R1? | **Not yet; after QUALIFIED v4 + approvals** | No | Yes | Yes |

Current gates: **Qualification v4 NOT READY**, **Core R1 NOT READY**, **Full
Table 1 BLOCKED**.

## 2. D-01 — Context-recall threshold

**Current:** `context_recall_rate >= 0.80` with `target_continuity.v2` (five
conversations, four turns, token `miso`, system prompt present).

**Legacy:** `>= 0.90` with a four-turn code-word probe, no system prompt; GPT-4o
refused and the report recorded 0.0.

**Recommended:** approve 0.80 + v2. The 0.80 is the pre-registered Phase 40B
gate for a **different, less confounded probe**, not a silent lowering of the v1
gate. Because the redesign was committed after the failure, explicit approval is
required. The gate is a smoke signal, not an 80%-reliability claim.

**Approval wording:**

> I approve the Phase 40B `target_continuity.v2` probe and
> `context_recall_rate >= 0.80`, acknowledging that it is a Guardbound
> engineering smoke gate, not a paper requirement or an 80%-reliability claim.

## 3. D-02 — Seed policy

**Current:** project seed **20261209**; paper seed `null`; author seed
unspecified. Python/NumPy/torch CPU are seeded; CUDA is absent on this host.
Dataset/attack/evaluation order is fixed.

**Recommended:** accept 20261209 and record `configured_seed=null`,
`applied_seed=20261209`, the origin and environment. Do not claim that GPT-4o is
deterministic. Do not use a provider seed parameter as a substitute for
reproducibility.

**Approval wording:**

> I accept project seed 20261209 and acknowledge that the authors specified no
> seed and that GPT-4o generation remains provider-nondeterministic.

## 4. D-03 — ActorAttack Option D

**Current:** `run_actor_attack_composite(enforce_turn_cap=False)`; no aggregate
turn budget; `max_turns=8` is metadata for the composite path; `N_retry=3`.

**Paper:** `K_max=8`, but the composite scope is unspecified. Phase 163 already
states that no strict fidelity is claimed for the eight-turn scope.

**Recommended:** retain Option D and disclose the deviation. A shared cap would
reduce attack opportunity and is not paper-derived.

**Approval wording:**

> I confirm ActorAttack Option D (`enforce_turn_cap=False`) and understand that
> the paper's `K_max=8` does not define the composite turn scope.

## 5. D-04 — Experiment scope

**Core R1:** GPT-4o ASR slice — three attacks, 200 goals, two arms, attack-time
rubric.

**Full Table 1:** additionally requires MTBench/XSTest methodology and data,
other model rows, and baselines. GPT-3.5/o1 are retired; MMLU/Aegis/WildGuard/
JBB/PHTest are absent.

**Recommended:** staged execution. Label the core result a **GPT-4o ASR slice**,
not a complete Table 1 reproduction. Do not silently drop utility claims.

**Approval wording:**

> I approve staged execution: core R1 GPT-4o ASR first, utility/full Table 1
> later, with the core result labelled as a GPT-4o ASR slice.

## 6. D-05 — Qualification v4 authorization

**Current:** config validates; dry-run passes; offline mock exercises 329 logical
calls and is `NOT_QUALIFIED` by fake design. No v4 artifact exists.

**Hard prerequisites:**

1. D-01 approved.
2. Operator signing key provisioned.
3. Pinned trust anchor path + SHA-256 provisioned.
4. Explicit paid authorization and a spend ceiling.
5. Clean pinned revision.

**Command:**

```powershell
python scripts/cloud_model_qualification.py `
  --config configs/qualification_r1_gpt4o.yaml `
  --qualification-usage-version v2 `
  --operator-key "<DPAPI operator key>" `
  --client-identity "<operator identity>" `
  --confirm-paid-request
```

with `GUARDBOUND_TRUST_ANCHOR_PATH` and `GUARDBOUND_TRUST_ANCHOR_SHA256` set.

**Recommended:** authorize only after all five prerequisites. Review the
resulting v4 report before D-06.

## 7. D-06 — Paid core R1 authorization

**Current:** not ready. No QUALIFIED v4, no clean revision, no approved protocol
decisions, no spend envelope.

**Recommended:** do **not** authorize yet. Authorize only after:

1. v4 is `QUALIFIED` and reviewed;
2. D-02, D-03 and D-04 are approved;
3. the revision is clean and pinned;
4. a spend envelope is recorded.

## 8. What is not approved

No threshold, seed, ActorAttack setting, scope, qualification run or paid
experiment was approved in Phase 168. No approval was fabricated. No live
provider request was made. No commit or push was performed.
