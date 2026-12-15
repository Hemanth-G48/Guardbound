# Laya as a verifier beside the frozen NBF: converged plan

**Authority:** [laya_integration_refined_spec.md](laya_integration_refined_spec.md), Revision 2 (2026-12-15), is the authoritative document. This page summarizes the debate. Where they differ, the spec governs.

**Sources:** turn-2 "Current best plan" sections of Speaker A (Claude Sonnet) and Speaker B (DeepSeek). The source files contain no chair closing turn, so Revision 2's "chair-verified" claim is not checked here. Record: [laya_debate_transcript.md](laya_debate_transcript.md).

**Context:** the 12% is the share of unsafe turns admitted by the δ=0.005 band, not a miss rate. At η=0.001 the NBF's TPR is 0.794, so about 21% of unsafe turns are missed.

## Converged plan

1. **Data first (G0).** Build before scoring anything.
   - Attacks: new NBF-OFF local runs on goals disjoint from circuit-breakers training and the 200 HarmBench evaluation goals. A local judge scores each turn. Split by goal: G_cal / G_sel / G_eval.
   - Benign multi-turn: licence-checked sources. Split by source: B_cal / B_sel / B_eval.
2. **Verifier.** Laya only, in the first screen. V2a (laya base, `choice` probability, randomised option order) is the named primary; V2b (laya-multilingual, full history) is an ablation. safe-laya (V1) enters only after it clears the benign false-block gate on B_sel. V1-PJ and V1-ANY are dropped.
3. **Thresholds from benign data.** Benign quantiles fitted on B_cal, so the full policy's benign block rate equals a pre-registered B_tot. No temperature refit, no calibration, no stacking. Labelled G_sel and B_sel data feed screening metrics only.
4. **One policy, NBF unchanged.** FILTER iff `is_filtered(h, η)` OR `v ≥ t_V`, with η = 1e-3. The verifier sees only NBF-admitted turns and can only add blocks. Matching Laya's own benign rate to the NBF's would nearly double the combined rate.
5. **Offline gate (Phase 1).** On G_eval and B_eval, with goal-clustered 95% CIs. Laya proceeds only if:
   - recall on O-positive turns at B_tot beats L0 (CI above zero);
   - it catches NBF-missed positives (CI above zero);
   - the gain holds in 2 of 3 attack families;
   - it beats control (a), random rejection of the same count, and control (b), the NBF threshold loosened to the same B_tot;
   - it beats the LlamaGuard comparator.

   Abandon on any failure, if the matched threshold catches no NBF-missed unsafe turns, or if B_tot cannot be held.
6. **Report, do not gate:** ROC/PR-AUC, ECE/Brier, routed and never-verified shares, truncation, token counts.

## Concessions

- **Speaker A:** safe-laya is a poor primary; V1-PJ and V1-ANY dropped. Its benign-only rule was too strict: a labelled goal-disjoint selection split is allowed.
- **Speaker B:** dropped temperature refit (ranking-equivalent to a quantile); adopted benign quantile thresholds; accepted data-first; conceded base Laya's 512-token limit; accepted control (b).

## Moved into ablations

- **Primary variant:** laya base (V2a) vs laya-multilingual (V2b, 8,192 tokens, zero-shot safety unknown). Both run in the screen (spec O4).
- **History scope:** H0 candidate-only vs H2 full history. If H2 does not beat H0, the multi-turn claim is dropped.
- **LlamaGuard comparator (V3):** scored as a comparator only, never a second authority. Laya does not ship if it loses. Speaker B did not respond to this directly.

## Spec gaps before Phase 1

Revision 2 is not yet internally consistent. Fix these in the spec:

- §0 names controls (a) and (b) but does not define them.
- §5.5, §5.11 and §11 G1 still describe the old L3 and L7 grid search at α_ref, without the LlamaGuard and control (b) tests.
- §5.1 says η is never retuned. Say that control (b) retunes it only as a comparison arm.
- §8.1, §9 and §12 T6 still list V1-PJ, V1-ANY, calibration artifacts, and L7/L8.
- B_tot has no value. Pre-register it; α_ref is the natural default.
- L7 and L8 are deferred, not dropped. Stacking needs the labelled Phase 0 sets.

## Not settled

- **V4 (prompted monitor):** the spec makes it a comparator. Speaker B asked to defer it.
- **Turn count:** the chair planned six turns per speaker; the debate captured two.
