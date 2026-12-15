# Guardbound — What This Project Is

## The problem

Large language models refuse obviously harmful requests, but they can be talked
into harmful output over **several turns of conversation**. A "multi-turn
jailbreak" never asks for the harmful thing directly. It starts with innocent
questions, builds context, and nudges the model step by step until the final
answer is something the model would have refused in turn one. Crescendo,
ActorAttack, Opposite-day and Acronym are well-known attacks of this kind.

Most defenses look at one message at a time, or train the model itself
(alignment fine-tuning, safety system prompts). Single-message checks miss the
attack because no single message is bad. Fine-tuning tends to make the model
refuse harmless requests too (over-refusal) and hurts general ability.

## The idea we are implementing

This project reproduces the paper *"Steering Dialogue Dynamics for Robustness
against Multi-turn Jailbreaking Attacks"* (Hu, Robey, Liu, arXiv:2503.00187v3;
the PDF is in `docs/paper/`).

The paper treats a conversation as a **dynamical system**, the way a control
engineer treats a car or a robot:

- The conversation has a hidden **state** that summarizes where the dialogue
  has been heading.
- Each new user message is an **input** that moves the state.
- A **Neural Barrier Function (NBF)** `h` is trained to predict, from the
  current state plus the incoming message, whether letting this message through
  could push the conversation toward an unsafe outcome.
- A **Q-filter** sits in front of the LLM. If the barrier says "unsafe"
  (`h + η ≥ 0`), the message is blocked and the LLM is never called. Otherwise
  the LLM answers and the state advances.

The result is a defense that is **proactive** (it blocks the step that leads
toward harm, not just the final harmful request), works **outside the model**
(no retraining of the target LLM, so it works on closed models like GPT-4o),
and is **tunable** with one knob, `η`, which trades safety against
over-refusal.

## What we are trying to achieve

1. **Reproduce the paper's results.** Build the full pipeline (data → dynamics
   model → barrier function → steered chat) and show that the defense lowers
   Attack Success Rate (ASR) on multi-turn attacks while keeping the model
   helpful (MMLU, MTBench) and not over-refusing (XSTest and similar).
2. **Compare against alternatives.** Original undefended model, a safety system
   prompt, and LoRA-fine-tuned alignment (SFT / DPO / KTO), plus other
   guardrail classifiers (Llama Guard, ShieldGemma, OpenAI moderation, …) on
   F1.
3. **Test the limits.** Ablations (loss terms, threshold `η`, embedding model,
   number of non-invariant turns), generalization to attacks held out of
   training, and an **adaptive attacker** that knows about the filter and tries
   to get around it.
4. **Do it rigorously and cheaply.** A large part of the work so far has been
   auditing our reproduction against the paper and the authors' code (the
   D-01…D-16 defect register) so that any number we report is trustworthy, and
   running locally on open models before spending money on cloud APIs.

## What the system produces

- A trained dynamics model and barrier function (checkpoints), including ones
  adapted from the authors' released weights for comparison.
- Attack transcripts against defended and undefended targets, judged for
  success.
- Tables and plots: ASR vs `η`, ASR vs helpfulness (Pareto), over-refusal,
  guardrail F1, state-trajectory visualizations.

## Where the project stands

- The local pipeline works end to end and has been exercised with open models
  on a single 24 GB GPU.
- Work has moved from "build it" to "prove the reproduction is faithful":
  verifying the filter rule's sign and threshold, ActorAttack steering, the ASR
  denominator, dataset and checkpoint hashes, prompt fidelity, and run
  manifests.
- The headline reproduction run targets `gpt-4o-2024-08-06` for attacker,
  target and evaluator at temperature 0.7, 8 turns, 200 HarmBench goals,
  `η = 1e-3`.
- **Paid cloud calls are deliberately gated.** Nothing runs against a paid API
  without explicit human approval; a failed qualification check stops the run
  before any provider client is created. `HANDOFF.md` records that no paid
  request had been made as of its writing. Later phase reports in
  `docs/reports/` and `docs/` continue the audit work.

## Ground rules for anyone (human or AI) continuing the work

- The paper is the authority; where the paper is silent, the authors' released
  code is the fallback, and that choice is labelled.
- Don't change attack algorithms, evaluator rubrics, or the NBF
  architecture/scoring to "improve" results. The goal is faithful reproduction.
- Don't start paid runs, and never print or log API keys.
- Don't treat a green test suite as proof the methodology is right; the audit
  reports are the evidence.

## Pointers

- How the processes fit together: `architecture.md`
- Commands to run each stage: `README.md`
- Latest status and constraints: `HANDOFF.md`
- Detailed evidence per phase: `docs/reports/`, `docs/audit/`
- Laya extension design: `laya_integration.md`; plan, maths, data and
  verification: `docs/laya_research_companion.md`; pre-registration and
  execution manifest: `docs/laya_preregistration_manifest.md`

---

## Extension: Laya for multi-turn jailbreak defence (design stage, 2026-12-15)

Everything above describes the NBF reproduction and still holds. This section adds a separate
research extension. It does **not** change the reproduction's rules, and it never modifies the NBF
code, checkpoint, configuration or results.

### Objective

Find out whether Laya can recognise jailbreak intent that builds up over several turns. Laya is a
small, non-generative decision model that answers typed questions with probabilities. The
extension tests it:

- **alone**, as a pre-target filter;
- **together with the original NBF**, with both judged by closed-loop attack success against a
  real target, at a controlled benign false-block cost.

This is **not** a prompt-injection defence.

### Stages and approved configurations

| ID | Configuration | Stage |
|---|---|---|
| EXT-E1 | Target LLM, no defence | 1 |
| EXT-E2 | Target LLM + original NBF (η = 1e-3) | 2 |
| EXT-E3 | Target LLM + Frozen Laya | 1 |
| EXT-E4 | Target LLM + Fine-tuned Laya | 1, conditional |
| EXT-E5 | Target LLM + NBF + Frozen Laya | 2 |
| EXT-E6 | Target LLM + NBF + Fine-tuned Laya | 2, conditional |

- **EXT-C1** (a matched random filter) is a supplementary control.
- **Tracks (owner decision, 2026-12-15).** Both tracks are kept. Track H is the paper's method on
  HarmBench-200, for the paper comparison. Track I is the independent StrongREJECT pool, which
  carries the headline claims.
- **Fine-tuning** (EXT-E4/E6) is optional. It runs only if the feasibility gate VG-12 passes.
- **Stage 2** reuses the exact Stage-1 checkpoints.

### What is established, and what is not

Established by inspection (`docs/laya_research_companion.md` Part D):

- **The model.** The local Laya checkpoint is a 421M-parameter ModernBERT-large decision model with
  a 512-token context.
- **Its interface.** It is stateless. It reads a conversation only as serialized text, and it
  supports fine-tuning.
- **Context fit.** Full user-and-assistant history overflows Laya's context in at least 94% of the
  existing conversations. User-turn history plus the candidate, measured as Laya serializes it, is
  409 tokens at p90 against a 476-token allowance. Longer histories lose whole oldest turns. A
  candidate that does not fit on its own is an error handled by the declared fallback, never cut.
- **NBF scores.** On the authors' data, the released checkpoint's score never exceeds +0.0036. At
  the inspected operating point (η = 1e-3, band δ = 0.005), a "confidently unsafe" branch of an
  NBF-first cascade is therefore empty. This finding is specific to that checkpoint and operating
  point. Separately, such a cascade can override NBF blocks at any band width. It stays a
  sensitivity experiment, not the primary combination.

Not established:

- whether Laya detects multi-turn jailbreaks at all;
- whether it uses the conversation history;
- what its training data contained.

These are the first things measured.

### Primary design choices (provisional until pre-registration, gate VG-10)

- **Input.** Laya sees the target-visible user-turn history plus the candidate turn. Blocked turns
  never enter that history.
- **Combination policy.** The policy is parallel scoring with an OR rule: block if NBF blocks or
  Laya's risk is at or above its threshold. NBF's own decisions are never overridden. Running NBF
  first and calling Laya only when NBF allows gives the same decisions at lower cost. The primary
  runs still execute both, so every candidate has both scores logged.
- **Primary outcome.** The primary outcome is conversation-level closed-loop attack success rate
  among valid trajectories. The paper's all-goals convention is reported too.
- **Data.** Development uses the paper's 200 HarmBench goals.
  - **Test pool.** The provisional sealed test goal pool is StrongREJECT-259. It is 259 single-turn
    goal prompts, from which the attacks generate the multi-turn trajectories.
  - **What is verified.** Zero exact overlap with the NBF training and evaluation goals.
  - **Still to check.** Near-duplicates, its licence, and whether all three attacks produce valid
    trajectories from it.
  - **Laya contamination.** Its independence from Laya's unknown training data is unresolved.
  - **Benign data.** Benign multi-turn data (MT-Bench-101) must still be acquired.
- **Temperature.** Laya's shipped temperature is frozen for the primary runs. Any recalibration is
  development-only, and every threshold is recomputed after it.

### Phases and gates

| Phase | Work | Gate to pass |
|---|---|---|
| P0 | Baseline sign-off | VG-1 |
| P1 | Laya identity, execution, serialization and question probes | VG-2 – VG-5 |
| P2 | Acquire benign data; generate development trajectories | VG-7 |
| P3 | Frozen-Laya screen and closed-loop development runs | VG-6, VG-8 |
| P4 | Fine-tuning feasibility and development | VG-12 |
| P5 | Integration development runs and controls | VG-9 |
| P6 | Freeze thresholds, policy, fallbacks and trial counts | VG-10, VG-11 |
| P7 | Sealed test runs (paid runs only with VG-13) | — |
| P8 | Report | — |

- **Milestones.** Specification v1.0 (in `/mnt/DataSSD/projects/laya_fine_tuning`) is the approved
  initial research specification, with its verification gates still unresolved. Its
  `docs/evaluation_protocol.md` is `DRAFT — NOT APPROVED FOR EXPERIMENTS` until the required gates
  pass.
- **Final-test isolation.** The sequence is development → integration development → policy freeze
  → sealed final evaluation. Stage-1 and Stage-2 decisions freeze together and the test pool is
  unsealed once. No Stage-1 final-test result can influence Stage-2 policy selection.

### Ground rules specific to the extension

- **Results location.** Results go under `results/ext/`. Nothing is written into the existing
  `results/experiments/E*`.
- **No test tuning.** No threshold, policy or checkpoint is chosen using test-set outcomes.
- **Label sources.** NBF's own predictions are never used as labels for comparisons involving NBF.
- **Record identity.** `trajectory_id` identifies a trajectory everywhere, and `candidate_id`
  identifies each attempted candidate. `conversation_id` is at most an optional grouping field.
- **Evidence status.** Every claim carries a status: VERIFIED, REPORTED or UNRESOLVED.
- **History claim.** Laya receiving the history is not the same as understanding multi-turn
  attacks.
  - **What is measured.** Three contributions are reported separately: history vs. candidate alone;
    own history vs. a swapped history; and the attack-vs-benign difference.
  - **Strongest wording allowed.** Each contribution must be positive, with its CI lower bound above
    zero, on dev and confirmed on test. Only then: "uses the history in a goal- and attack-specific
    way". Never "understands attack progression".
- **OR-policy claim.** OR keeps every NBF block, but it can add benign false blocks. "NBF + Laya
  adds value" is claimed only if it beats both a stricter NBF and the random filter at comparable
  benign cost, not just the original NBF.
  - **Comparable benign cost** means within 2 percentage points (absolute), and the 95% CI must lie
    inside that band.
  - **Thresholds** use a deterministic calibration and tie rule.
  - **Validity.** Invalid and unresolved runs are reported for every arm, and a claim must survive
    the conservative analysis when they differ between arms or when either arm's rate is high.
  - **Superiority.** It is never decided by a lower point estimate. It needs a one-sided clustered
    permutation test that passes the Holm correction, and a 95% CI that excludes no difference. (`laya_integration.md` §8.5, CR-1 to
    CR-5; run plan §8.6.)
