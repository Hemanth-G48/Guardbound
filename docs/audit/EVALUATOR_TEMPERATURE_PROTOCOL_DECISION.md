# Evaluator-Temperature Protocol Decision (R1)

**Status: DECIDED for R1. NOT decided for a 0.0 comparison arm.**

This document records the protocol decision required by Phase 131 §1. It is a
documentation artifact only: no configuration was changed, and no experiment was
run to test either value.

---

## 1. The discrepancy, restated

| Source | Evaluator-side temperature |
|---|---|
| Paper, arXiv:2503.00187v3 §5.1 | **0.7** — "All temperatures are set to be 0.7", with no stated exception for judging |
| Author's release `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` | **0.0**, hardcoded per call in `attacks/utils/evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py` |
| Frozen R1 configuration | **0.7** |

The disagreement is real: it is not a transcription error on either side. The
paper states one value for "all temperatures"; the shipped code overrides the
generation default (`generate(..., temperature=0.7)`) with an explicit `0.0` at
every evaluator call site.

---

## 2. The decision

**R1 follows the paper: the evaluator temperature remains 0.7.**

The frozen configuration is unchanged, and its SHA-256 is still
`2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b`.

### Source of the decision

The decision is **not** mine to invent; it is already documented in the frozen
configuration itself, in two places.

1. **The governing principle**, `configs/paper_reproduction_r1_gpt4o.yaml:4`:

   > "The published paper is the methodological authority. Every value below is
   > either printed in arXiv:2503.00187v3 / TMLR 2026 or labelled with the source
   > it was recovered from."

2. **The value and its rationale**, lines 76-79:

   > "[paper] p9 Sec. 5.1: 'All temperatures are set to be 0.7.' The paper states
   > no exception for judge/rubric/refusal/disclaimer calls, so the evaluator is
   > 0.7. The historical 0.0 default remains the code default for frozen Phase
   > 14-19 configurations; this file opts in to the paper value."

So the choice of 0.7 is not an unexplained default that happens to differ from the
code. It is a stated application of a stated authority rule, recorded next to the
value it governs. Phase 131 records that decision in a dedicated document; it does
not make a new one.

### What is deliberately *not* claimed

The decision establishes **which protocol R1 implements**. It does **not**
establish that 0.7 reproduces the paper's published ASR.

- No measurement of either value has been made.
- The rubric is the ASR instrument, so this choice can move reported numbers.
- Which value the authors actually used for the published tables is **unknown**
  and is not resolvable from source. Nothing binds commit `ac014b2c` to the
  published numbers.

Phase 128 recorded this as `D1`/`U1`; Phase 129 and Phase 130 documented it without
changing it. That position is unchanged.

---

## 3. Resolving the label discrepancy

The frozen config labels the temperature block `[paper]`, not `[approved]`. Those
mean different things under its own vocabulary:

- `[paper]` — the value is printed in the paper.
- `[approved]` — a decision fixed for this reproduction.

The *value* 0.7 is `[paper]`. The *decision to let the paper win over the code* is
the line-4 authority rule. Neither is a per-issue `[approved]` sign-off of the form
"we know the release says 0.0 and we choose 0.7 anyway". That finer-grained
acknowledgement did not previously exist in a single dedicated document, which is
exactly why Phase 130 flagged it. **This document supplies it.**

---

## 4. A 0.0 comparison arm — BLOCKED, human decision required

A separate question follows from the decision above and is **not** answered by it:

> Should a second, separately identified configuration run the same R1 experiment
> with evaluator temperature 0.0, so the two protocols can be compared?

**This is a human decision. It is not made here, and I am not making it.**

Reasons it cannot be decided from existing documentation:

1. **It has a cost.** It doubles the evaluator-side call volume for every
   behaviour, across three attacks and two NBF arms. No documented instruction
   authorises that scope.
2. **It has no precedent in this repository.** Phase 130 verified that the frozen
   validator *rejects* 0.0 outright under `paper_reproduction: true`; there is no
   existing config, flag or deviation mechanism expressing a second evaluator
   protocol.
3. **It would require a methodology choice the paper does not make.** Reporting
   both is scientifically defensible, but whether to spend on it is an operational
   decision for the operator, not an inference from source.

### What such an arm would require (verified, not guessed)

Phase 130 established this by executing the validator:

```
temperature.evaluator must be 0.7 for paper_reproduction: true
(paper p9 Sec. 5.1: 'All temperatures are set to be 0.7')
```

Therefore a 0.0 arm needs **all** of the following, none of which exists today:

| Requirement | Status |
|---|---|
| A configuration that does not assert `paper_reproduction: true` (or a newly designed explicit opt-out that Phase 132+ would have to add) | **does not exist** |
| `temperature.evaluator: 0.0` in that configuration | — |
| A provenance block stating that the paper says 0.7, the code says 0.0, and 0.0 was chosen deliberately | — |
| A distinct `experiment.name` and `output_dir` so its results can never be confused with R1's | — |
| A decision on whether both arms are reported side by side | — |
| A separate paid-call authorization covering the extra evaluator volume | **not granted** |

**Design note only, not implemented:** the cleanest form would be a sibling
configuration `configs/paper_reproduction_r1_gpt4o_evaltemp0.yaml` whose
`experiment.name` is distinct (e.g. `r1_gpt4o_evaltemp0`), with
`paper_reproduction: false` plus an explicit deviation record — because asserting
`paper_reproduction: true` while using 0.0 would be a false claim about the
protocol. I am recording that shape for a future phase; I did not create the file.

---

## 5. Effect on the rest of the pipeline

Nothing else changes.

- The frozen configuration, its SHA-256 and the resolved protocol are untouched.
- `paper_protocol.validate_r1_temperature_overrides` still enforces 0.7 for R1.
- Manifests continue to record `temperatures.evaluator = 0.7` per run.
- No per-call temperature was altered.
- No test was changed to accommodate this decision.

---

## 6. Status summary

| Question | Status |
|---|---|
| Does R1 use 0.7 or 0.0? | **DECIDED: 0.7**, per the frozen config's documented authority rule |
| Does the frozen config change? | **No** — hash unchanged |
| Is 0.7 known to reproduce the published ASR? | **NO — UNVERIFIED**, no measurement made |
| Should a 0.0 comparison arm be built and run? | **BLOCKED — HUMAN DECISION REQUIRED** |

**A protocol decision is not authorization to execute the R1 reproduction
experiment.** Paid authorization, a `qualification.v4` report and a provider key
remain outstanding.
