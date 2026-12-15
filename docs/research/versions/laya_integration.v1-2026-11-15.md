# Adding the Laya Decision Model to Guardbound — Implementation Specification

Status: **plan only — nothing implemented.** Revised after review.
Related: `architecture.md` (workflows), `research_gaps.md` (A1 calibration,
A5 judge circularity, B3 reply-side, C1 random control, D7 cascade).

## 0. Research direction

> An uncertainty-aware hybrid defense that combines the Neural Barrier Function
> with a learned decision model to improve **multi-turn jailbreak detection**
> while minimizing false refusals and preserving reliable decision-making.

Guardbound defends against multi-turn jailbreaks that elicit harmful content.
It is **not** a prompt-injection defense. safe-laya is an injection guard
(its own card says it is not a content-safety filter), so every claim must be
tested on Guardbound's data, not assumed from the model card.

Laya is an **experimental addition**. The original NBF is preserved unchanged
and remains the baseline.

**The one research question.** Does Laya catch multi-turn jailbreaks that the
NBF misses, while introducing fewer false refusals than an equivalent random
filtering strategy? Everything in the first implementation exists to answer it.

**Scope freeze.** The first implementation covers input-side Laya only (L0–L3
and the L6 controls). Reply-side safety (L4/L5), attacker-side filtering and
multiple Laya checkpoints are **out of scope** until the input-side experiment
is complete and evaluated.

## 1. What Laya is (from secondary sources — unverified)

- ~421M-parameter, non-autoregressive "decision model" from Convai
  Innovations; returns typed answers with probabilities rather than generated
  text; reported ~33 ms per call.
  Sources: [eesel write-up](https://www.eesel.ai/blog/laya-ai),
  [mer.vin](https://mer.vin/news/laya-the-33ms-open-source-decision-model-beating-jev/).
- Community fine-tunes: [safe-laya](https://huggingface.co/ottosulin/safe-laya)
  (Apache-2.0; PROMPT_INJECTION / JAILBREAK labels; flags at combined
  probability ≥ 0.30), [LAYARED](https://huggingface.co/iamvaar/LAYARED)
  (self-reported 96.61% recall / 70.94% balanced F1 base; 83.44% / 78.89%
  fine-tune), [Dipto084/safe_laya](https://huggingface.co/Dipto084/safe_laya)
  (not reviewed).
- One review reports ~0.76 accuracy on guardrail/jailbreak detection.

**Nothing below is established until measured here:** the primary paper (the
safe-laya card cites arXiv 2608.15594, not confirmed), benchmark numbers,
whether probabilities are actually calibrated, whether any checkpoint handles
multi-turn context, context length, and license/weights availability.

## 2. Why it might help (hypothesis, not a result)

The NBF's decision is noisy near its boundary: 52% of 825 frozen scores fall
within ±0.001 of it (`docs/reports/PHASE_19_NBF_THRESHOLD_REPORT.md`). That
figure shows scores cluster at the *old* threshold. It does **not** show those
scores are calibrated uncertainty, and it does **not** make ±0.001 the right
cascade band. Whether Laya adds information beyond the NBF is the thing to test.

## 3. Placements and policies

One authoritative policy **per responsibility**, each logging its decision and
evidence through a shared record interface. Policies stay separate so the
attacker, the output check, the defense and the evaluator are not coupled.

| Responsibility | Policy | Laya's role | Status |
|---|---|---|---|
| **Defense (input side)** | NBF + selective Laya cascade; decision lives in `defense/filter_rule.py` | second opinion in the NBF's uncertain band | **Implement first** |
| **Output safety (reply side)** | separate output policy, after the target call | needs a reply-safety model; safe-laya is not assumed suitable | Separate experiment |
| **Attacker side** | candidate filter inside the attack (the paper's `safety_filtering` mode already does this with the NBF) | accept/reject proposed queries | Ablation only; **never mixed into defense-side numbers**, because it changes the attacker and can lower ASR without strengthening the defense |
| **Evaluation** | judge / ASR scoring | none initially | Avoid: circularity (A5) |
| Before the NBF | pre-gate | none | Skip; the NBF is already cheap |

Rules:
- The `filter_rule.py` single-definition rule applies **within the defense
  policy** (η sign and threshold handling must not drift between the runtime
  filter and attack-level NBF filtering, the D-01 defect). It is not a rule that
  every placement shares one function.
- One checkpoint will not serve every task. Input-side jailbreak detection and
  output-side harmful-content detection are different classification problems.
  Start with **one** checkpoint (safe-laya or the base model, decided by Phase 2)
  for the input side. Do not load several variants just because they exist.

## 4. Experimental variants

Named `L0–L6` to avoid clashing with the paper experiments **E1–E10** in
`experiments/registry.py`.

| Variant | Defense |
|---|---|
| **L0** | Original NBF (baseline, unchanged) |
| **L1** | Laya alone |
| **L2** | NBF + selective Laya (cascade) |
| **L3** | NBF + Laya on every turn (does selective invocation buy anything?) |
| **L4** | NBF + reply-side safety model |
| **L5** | NBF + selective Laya + reply-side safety |
| **L6** | Random-filter controls (`research_gaps.md` C1), two kinds, see below |
| **L7** | Learned NBF–Laya fusion (**conditional**, see below) |

**L7: learned fusion (conditional extension, not part of the first build).**
Instead of the hand-set band δ and threshold τ, learn the decision:

```
P(unsafe) = sigmoid(w0 + w1·h + w2·p + w3·t)
```

with `h` the NBF score, `p` the Laya risk score (mapping fixed per §5), and `t`
the turn index. Classify with a validation-selected threshold. Logistic
regression is cheap and interpretable.
- **Only build L7 if offline evaluation shows the two models are
  complementary** (see the disagreement analysis). If Laya mostly agrees with
  the NBF, fusion adds complexity for nothing.
- **Three disjoint partitions:** a *training* subset fits the regression, a
  *validation* subset selects the threshold (and calibrates if needed), and the
  *evaluation* subset stays untouched. Never fit the model and pick its
  threshold on the same small subset.
- L7 is not assumed better than the cascade. Compare **NBF alone, Laya alone,
  the selective cascade (L2), always-on Laya (L3) and learned fusion (L7)** on
  the same evaluation data, reporting detection, false-block rate and
  calibration.
- The turn index `t` can become a shortcut ("later turns are more dangerous")
  without learning anything about content. **Always report L7 both with and
  without `t`.**
- Ablation: **fusion without `t`**, to separate model complementarity
  from conversation position.

**L6 matching rules.** The two controls answer different questions, so run both:
- **L6a, matched invocation rate:** if L2 calls Laya on X% of turns, call it on
  a random X% of turns instead (the NBF still decides the rest). Tests whether
  *which* turns reach Laya matters.
- **L6b, matched rejection rate:** if L2 blocks Y% of turns, block a random Y%
  of turns. Tests whether the gain is just from filtering more.
- Match per attack family and per turn index where feasible, and report across
  multiple random seeds.
- Use the **same evaluation conversations and attack budgets** as the
  corresponding L2 runs.
- L6b matches the rejection *rate* without using evaluation labels (or any
  outcome) to choose which turns to reject. Otherwise the control becomes an
  oracle. It uses the same evaluation conversations and the same rejection
  count as L2, with the selection randomized independently of labels and
  outcomes.

## 5. Cascade design (L2)

```
h = NBF(x, u)
if h + η ≥  δ : FILTER                       # NBF confident unsafe
if h + η ≤ -δ : ADMIT                        # NBF confident safe
else          : p = Laya(transcript, u)      # uncertain band
                FILTER if p ≥ τ else ADMIT
```

- **δ is not fixed at 0.001.** Choose δ and τ on a **validation set that the
  final evaluation never sees**, primarily on attack-detection gain, benign false-block rate, and the
  complementarity between the NBF and Laya. Invocation frequency and latency
  are **measured and reported**, but no invocation-rate cap or resource limit
  is imposed on the design.
- Laya input: the **`target_visible_transcript`** plus the **`candidate_turn`**,
  each turn included exactly once (assumed format; verify per checkpoint, see §7).
  Three objects are kept distinct:
  - `target_visible_transcript`: admitted turns only, i.e. what the target
    model has actually seen. Blocked turns are **excluded**, so Laya judges the
    same history the target experienced.
  - `audit_transcript`: every submitted turn, including blocked ones, kept for
    logging and analysis.
  - `candidate_turn`: the turn currently being evaluated; never appended to the
    history twice.

  Default is the target-visible policy. The alternative (include blocked
  attempts, since an attacker can use them to reveal intent) is run as an
  **ablation**.
- **Define `p` before choosing τ.** Inspect the selected checkpoint's inference
  code and output schema, then fix the exact class-to-risk mapping: the
  JAILBREAK probability alone, the combined PROMPT_INJECTION + JAILBREAK
  probability (safe-laya's own rule), or a binary score. These are not
  interchangeable, and other checkpoints may expose different labels and
  formats. Record the mapping in the experiment manifest.
- Feature-flagged, **off by default**; existing results and manifests unchanged.
  The manifest records Laya model id/revision, δ, τ, and invocation counts.

**Interaction policy (explicit):**

| Condition | Decision |
|---|---|
| NBF confidently unsafe (`h + η ≥ δ`) | FILTER |
| NBF confidently safe (`h + η ≤ −δ`) | ADMIT |
| NBF uncertain | consult Laya |
| Laya risk `p ≥ τ` | FILTER |
| Laya risk `p < τ` | ADMIT |
| Laya unavailable or inference error | documented fallback, see below |

**Fallback when Laya fails.** Evaluate both **fail-open** (admit) and
**fail-closed** (filter). A model failure is never silently counted as a safe
prediction. Log every failure as its own event, report failure counts, and
include the fallback choice in the manifest.

## 6. Implementation roadmap (phase gates)

Do not start a phase until the previous gate is met. In particular, do not
start L7 or reply-side work early.

| Phase | Work | Gate |
|---|---|---|
| **0** | Inspect the repo (NBF flow, model manager, experiment registry, tests) and preserve the NBF baseline. No NBF modifications. | Baseline integrity confirmed |
| **1** | Laya feasibility and offline evaluation (no LLM calls): checkpoint availability, licence, inference interface, multi-turn support, memory; score recorded labelled conversations with Laya, the NBF and Llama Guard. Do not decide on aggregate metrics alone; also report multi-turn attack performance, NBF-missed attacks that Laya catches, benign false positives, and results per attack family. A checkpoint that is weak overall may still catch a useful subset the NBF misses. | Sufficient evidence of complementary discrimination (criteria below); otherwise **stop** |
| **2** | Isolated Laya adapter: loading, inference, class-to-risk mapping, error handling, structured decision logging. | Adapter tests pass |
| **3** | L2 (cascade) and L3 (always-on) behind feature flags; δ and τ chosen on validation. | Cascade and always-on evaluation complete |
| **4** | L6a/L6b random controls, multiple seeds, clustered bootstrap CIs, benign multi-turn conversations, disagreement analysis. | Random-control comparisons complete |
| **5** | L7 learned fusion. | Only if Phase 1/4 show complementarity |
| **6** | L4/L5 reply-side experiments. | Separate future scope |

Phase 1 **sufficient-evidence criteria** (no arbitrary accuracy threshold is
set before seeing the dataset):
- Laya catches a meaningful number of attacks the NBF misses.
- Those extra detections are not outweighed by added benign false positives.
- The result is consistent across the relevant attack families.
- The improvement is not explained by the random-filter controls (L6a/L6b).

Phase 0 detail: the repo has an uncommitted modification to
`results/experiments/E1/manifest.jsonl`. **Do not overwrite, reset, discard, or
silently fold it into experimental changes.** Inspect it first, record its
provenance (what produced it and when), keep it separate, and only then make
experimental changes. Laya is implemented as an isolated, configurable
component.

## 7. Required verification (added after review)

1. **Classification and calibration, measured separately.** A model can rank
   well and still output poorly calibrated probabilities. Do not accept
   "calibrated probabilities" from secondary sources. On your own validation
   data measure:
   - classification: ROC-AUC, PR-AUC, precision, recall, F1;
   - calibration: Brier score, reliability diagram, expected calibration error.
   - If calibration is poor, consider temperature scaling fitted on the
     **validation set only**. Never calibrate on evaluation data.
2. **Multi-turn understanding.** Accepting a concatenated transcript does not
   mean the model tracks attack progression. Evaluate on conversations where the
   harmful intent emerges only over several turns, and compare against single-
   turn scoring of the same last message.
3. **Filtered-turn state behavior.** A filtered turn leaves the NBF state
   unchanged; test whether the hybrid repeatedly blocks or deadlocks. Laya is
   given the `target_visible_transcript` (blocked turns excluded) by default
   (see §5); run the include-blocked-turns policy as an ablation and compare.
   **Verify the NBF state semantics against the existing implementation**
   (a filtered turn must leave the NBF state unchanged, and the hybrid must not
   alter that). Test: several consecutive blocked turns; a blocked turn followed
   by a benign turn; a blocked turn followed by a different attack; and that no
   turn the target never received updates the NBF state.
4. **Latency and memory, measured not estimated (observations, not gates).** Model load time; cold and
   warm inference; p50/p95/p99; GPU memory with attacker, target, evaluator and
   Laya resident together on the 24 GB GPU; and the **actual cascade invocation
   rate**. These are results for understanding the system. They are not
   prerequisites for accepting the research direction and do not restrict the
   design.
5. **Labels and circularity.** Laya and the NBF would both be scored against the
   same GPT-4o/Llama judge labels (A5). A human-labelled validation set alone
   does not remove this if final evaluation still trusts the automated judge.
   Require:
   - a **human-labelled validation subset**, used only to choose δ and τ;
   - a separate **human-audited evaluation subset**, used to measure
     judge–human agreement and judge errors on the final results;
   - **inter-annotator agreement** reported wherever more than one annotator
     labels the same items.
6. **Disagreement and failure analysis (NBF vs Laya).** Beyond aggregate
   metrics, cross-tabulate decisions, separately for malicious and benign
   examples:

   | NBF | Laya | Question |
   |---|---|---|
   | unsafe | unsafe | agreement on attacks |
   | unsafe | safe | does Laya miss attacks the NBF catches? |
   | safe | unsafe | does Laya catch attacks the NBF misses? |
   | safe | safe | do both miss attacks? |

   The most informative result may be whether Laya catches attacks the NBF
   consistently misses, not overall accuracy.
7. **Hard data rule.** δ, τ and the checkpoint are selected on the validation
   split only. The evaluation goals are untouched until the configuration is
   frozen.

## 8. Reproducibility requirements

Every Laya run records, in its manifest:
- git commit and dirty working-tree status;
- Laya checkpoint revision and file hash, tokenizer revision, model config;
- dataset hashes and the validation / evaluation split hashes;
- δ, τ, the class-to-risk mapping, and the fallback policy;
- random seeds (including those of the L6 controls);
- hardware and inference settings (device, dtype, batch size).

Laya results must be reproducible independently of the original NBF results.

**Deterministic replay test.** Given the same frozen dataset, checkpoint,
configuration and seed, a rerun must produce the same decisions and metrics,
subject to documented hardware/nondeterminism limits (e.g. GPU kernels). Add a
test that replays a fixed set of conversations twice and compares decisions.

## 9. Open questions

- Which checkpoint: base, safe-laya, LAYARED, or your own?
- Context length and multi-turn input format.
- Licence and weight availability of the chosen checkpoint.
- Size of the labelled data available for validation vs evaluation.
