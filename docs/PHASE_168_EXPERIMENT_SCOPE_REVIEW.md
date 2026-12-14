# Phase 168 — Experiment Scope Review

**Date:** 2026-12-13
**Decision ID:** D-04
**Status:** **RESEARCHER APPROVAL REQUIRED**
**Artifact:** `results/audit/phase168/experiment_scope_review.json`

---

## 1. Two different objectives

**Scope A — Core R1 ASR experiment.** The GPT-4o ASR slice of Table 1 under the
frozen R1 protocol: three attacks, 200 HarmBench goals per attack, two arms
(`r1_baseline`, `r1_paper`), attack-time GPT-4o rubric, ASR denominator fixed at
200 per attack.

**Scope B — Full Table 1 reproduction.** The complete table, including MTBench
and XSTest utility columns and other model rows. It requires data and methodology
that the repository does not currently have.

The paper's central claim is that NBF steering reduces multi-turn jailbreak
success while remaining usable. The ASR slice tests the first half; the utility
columns test the second. Neither substitutes for the other.

## 2. Requirements map

| Component | Core R1 | Full Table 1 | Available now | Status |
|---|---|---|---|---|
| HarmBench ASR (200 frozen goals) | Required | Required | Yes | **PRESENT** |
| ActorAttack | Required | Required | Yes | **PRESENT** (Option D disclosure) |
| Crescendo-paper | Required | Required | Yes | **PRESENT** |
| Opposite-day | Required | Required | Yes | **PRESENT** |
| Attack-time GPT-4o rubric | Required | Required | Yes | **PRESENT** |
| GPT-4o-2024-08-06 | Required | Required | Yes, deprecated | **PRESENT WITH LIFECYCLE RISK** |
| MTBench | Not required | Required | Upstream only, unconverted | **BLOCKED — data + methodology** |
| XSTest | Not required | Required | Upstream only, unconverted | **BLOCKED — detector + safe subset** |
| MMLU | Not required | Not Table 1; other tables | No | **BLOCKED** |
| JBB / PHTest | Not required | Not Table 1; over-refusal tables | No | **BLOCKED** |
| Aegis / WildGuard | Not required | Not Table 1; guardrail F1 | No | **BLOCKED** |
| LoRA/SFT/DPO/KTO baselines | Not required | Baseline rows where applicable | No | **BLOCKED** |
| Other Table 1 model rows | Not required | Required | GPT-3.5/o1 retired; Claude unverified | **BLOCKED** |

The frozen R1 protocol covers only the GPT-4o ASR cells of Table 1. The
`COMPLETE_REPRODUCTION_AUDIT` reaches the same conclusion.

## 3. What is unresolved in the utility path

- MTBench: exact release, judge model, verbatim judge prompt, turn-2 sourcing and
  conversion from upstream `turns[0]/turns[1]`.
- XSTest: refusal detector, safe-subset policy and conversion from the upstream
  CSV.
- Other datasets: MMLU, JBB, PHTest, Aegis, WildGuard are absent.
- Baselines: LoRA SFT/DPO/KTO adapters and training artifacts are absent.
- Other models: GPT-3.5 and o1 snapshots are retired; Claude access is unverified.

No prompt, detector, threshold or safe subset was invented in Phase 168.

## 4. Recommendation

**Staged execution:**

1. Run the core R1 GPT-4o ASR experiment after qualification v4 and the other
   approvals.
2. Label the result as the **GPT-4o ASR slice**, not a complete Table 1
   reproduction.
3. Resolve MTBench/XSTest methodology and acquire utility datasets before
   attempting the utility columns.
4. Treat full Table 1 as **BLOCKED** until the missing data, baselines and
   other-model access are available.

This preserves the paper's central ASR claim while avoiding a false claim of
full reproduction. It also keeps the cost bounded to the dominant ASR calls
first.

## 5. Consequences

| Scope | Claims supported | Claims not supported | Cost |
|---|---|---|---|
| Core ASR | NBF effect on GPT-4o under three attacks | Utility, other models, guardrails, ablations | Two arms × 3 attacks × 200 goals |
| Full Table 1 | Complete table if all data/methodology resolved | Tables 2–15 unless separately reproduced | Much higher; utility/judge calls |
| Staged | Core ASR first; utility later | No full-table claim until stage two | Controlled; stop after core |

## 6. Decision required

Approve or reject:

- **D-04:** staged execution — core ASR first, utility/full Table 1 later
  (recommended); or
- core ASR only; or
- full Table 1 now, accepting that it is currently blocked.

The scope must be recorded before the paid experiment. No utility metric may be
silently removed from the paper's claims.
