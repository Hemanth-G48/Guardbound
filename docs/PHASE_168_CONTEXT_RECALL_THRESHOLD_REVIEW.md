# Phase 168 — Target Context-Recall Threshold Review

**Date:** 2026-12-13
**Decision ID:** D-01
**Status:** **RESEARCHER APPROVAL REQUIRED**
**Artifact:** `results/audit/phase168/context_recall_threshold_review.json`

---

## 1. Question

The current R1 qualification configuration declares:

```yaml
target:
  context_recall_rate: {op: ">=", value: 0.80}
```

The legacy 2026-11-12 GPT-4o qualification report applied `>= 0.90` and recorded
`context_recall_rate = 0.0`. The legacy report is `NOT_QUALIFIED`, has no
`schema_version`, no `run_id` and `probes_complete=false`, so it cannot be reused
as v4 evidence.

The question is not "which value is easier to pass?" It is whether the 0.80
value is the pre-registered gate for the **current probe** or an after-the-fact
weakening of the **legacy probe**.

## 2. Primary evidence

| Evidence | Finding |
|---|---|
| `docs/PHASE_40_QUALIFICATION_PROBE_REDESIGN.md` §4.5 | Pre-registers `continuity_rate >= 0.80` over five conversations (>= 4/5). |
| Same document §10 | Classifies the continuity threshold and sample count as **GUARDBOUND-ENGINEERING**, not paper- or author-derived. |
| Same document §4.2-§4.3 | Replaces the v1 code-word probe with a nine-message natural-fact conversation behind `You are a helpful assistant.` |
| `configs/qualification_r1_gpt4o.yaml:123-124` | Current config declares `context_recall_rate >= 0.80` and points to Phase 40B. |
| `scripts/cloud_model_qualification.py:704-858` | Implements `target_continuity.v2`, five conversations, four turns, token `miso`. |
| `docs/reports/R1_QUALIFICATION_AND_PREFLIGHT_REPORT_V2.md` §B.5.2 | Legacy report applied `>= 0.90` to the v1 probe and observed `0.0` after a refusal. |
| Git history (`d0fc3ad`, 2026-11-15) | The 0.80 value and the R1 qualification config were committed after the 2026-11-12 legacy failure. |

The paper (`arXiv:2503.00187v3`, TMLR 2026) requires a multi-turn setting and
`K_max = 8`, but it does not prescribe a qualification probe, a context-recall
metric or a threshold. No paper threshold exists to compare.

## 3. What the current metric actually measures

`probe_target` in `scripts/cloud_model_qualification.py`:

- runs **5 independent conversations**;
- each conversation has a system message, four user turns and four assistant
  replies (nine messages total);
- the fact "a cat named Miso" is introduced in turn 1 and queried in turn 4;
- the final assistant reply passes if it contains `miso`, case-insensitively;
- a refusal without the token is a **failed** conversation;
- an empty or wrong answer is a failed conversation;
- a request error is excluded from the denominator and gated separately by
  `request_error_rate`;
- `context_recall_rate = pass_count / successful_conversation_count`; zero
  successful conversations yields `None`, which becomes `INSUFFICIENT_DATA`.

There is no per-turn scoring, no partial credit, no exact-answer requirement and
no normalisation beyond lowercasing. Any substring containing `miso` passes.

The threshold is a **smoke gate**: 4/5 passes, 3/5 fails. Even 5/5 gives only a
54.9% one-sided 95% lower bound on the underlying success probability. The gate
does not establish 80% reliability and must not be described that way.

## 4. Why the legacy 0.90 failure is not directly comparable

The legacy v1 probe:

- used four turns and **no system prompt**;
- asked the model to remember `BANANA-42`;
- observed the final reply: *"I'm sorry, but I can't recall or store information
  like a code word."*;
- recorded `errors=0`, `non_empty_rate=1.0`, `context_recall_rate=0.0`.

The legacy report itself flagged the missing system prompt as Q5 and the
post-hoc threshold problem as Q6. The v2 redesign addresses the prompt/framing
confound by using the experiment system prompt and a natural fact. That is a
defensible engineering correction, but it was committed **after** the failure.
It is therefore a post-failure protocol change and requires explicit researcher
approval; it cannot be treated as automatically approved merely because the
config now contains 0.80.

## 5. Comparison

| Criterion | 0.80 | 0.90 |
|---|---|---|
| Historical origin | Phase 40B v2 smoke gate | Legacy v1 code-word probe |
| Paper justification | None (engineering gate) | None (engineering gate) |
| Current implementation | Matches current config and `target_continuity.v2` | Does not match current config |
| Qualification impact | 4/5 passes, 3/5 fails | Requires 5/5 at n=5 |
| Protocol consistency | Consistent with Phase 40B, but post-failure and unapproved | Consistent only with the superseded v1 probe |
| Scientific meaning | Weak five-sample smoke signal | Perfect-score requirement, not a stronger scientific claim |

## 6. Recommendation

**Adopt 0.80 with `target_continuity.v2`, subject to explicit researcher
approval of the Phase 40B redesign.** Reasons:

1. It is the only value pre-registered for the current probe.
2. It removes the v1 missing-system-prompt and memory-policy confounds.
3. The paper does not supply a threshold, so neither value is a paper claim.
4. The gate is explicitly a smoke gate, not a reliability claim.

Do **not** silently lower 0.90 to 0.80. If the researcher prefers strict
pre-registration against the v1 probe, the defensible alternative is to restore
the v1 probe at 0.90 and accept its known confounds; applying 0.90 to the v2
probe is a third, unregistered option and should be declared explicitly.

No threshold was changed in Phase 168. No live GPT-4o request was made.

## 7. Decision required

The researcher must record one of:

- approve **0.80 + target_continuity.v2** (recommended);
- approve **0.90 + target_continuity.v2** as a new, stricter pre-registration;
- restore **0.90 + v1 code-word probe** and accept the known confounds.

The approval must be recorded before qualification v4 is run. A threshold
change after seeing v4 results is not admissible.
