# Learned Decision Models + Neural Barrier Functions — Architecture Research and Recommendation

**Status:** research and documentation only. No code, configuration, checkpoint or
historical result was modified. Date: 2026-11-15.

**Scope:** Guardbound's input-side defense against **multi-turn jailbreaks that elicit
harmful content**. This is not a prompt-injection study.

**Inputs reviewed:** the current proposal `laya_integration.md` (repo root; circulated as
`laya_integration(6).md`), which is **preserved unchanged** as the original proposal. Also
the repository code, the authors' released code and checkpoint, the Phase 15–19 reports,
`research_gaps.md`, primary model cards and the literature listed in §16.

**Companion documents:**
- `docs/research/laya_integration_refined_spec.md`: the self-contained implementation
  specification that follows from this recommendation.
- `docs/research/evidence/`: the offline check behind §2.3 (script and output).

### Evidence tags used throughout

| Tag | Meaning |
|---|---|
| **[EST]** | Established: directly verifiable from code, configuration or checkpoint in this repository |
| **[REPO]** | Repository measurement or observation (this session, or a cited phase report), with its caveats |
| **[EXT]** | Reported by an external paper or model card; **not reproduced here** |
| **[HYP]** | Hypothesis, not yet tested |
| **[REC]** | My architectural recommendation |
| **[UNV]** | Claim seen in a source but not verified |

---

## 1. Executive summary

**Recommendation: D — run discriminating feasibility experiments before committing to any
hybrid architecture.** The provisional target is stated in advance, along with the result
that would change it (§7).

What the investigation found:

1. **The cascade's routing premise is half right.**
   - On the authors' own HarmBench validation turns, the NBF's decision error rises sharply
     near its threshold. It is 54–61% wrong within 0.001 of the threshold and 1–3% wrong
     beyond 0.2. So distance to the threshold is a real selective-risk signal **[REPO]**
     (§2.3).
   - But the NBF score has a ceiling. Across all 33,771 training and validation turns,
     `h` never exceeds **+0.0036**, and unsafe turns have median `h ≈ −0.0001` **[REPO]**.
   - So the L2 branch "NBF confidently unsafe → FILTER" is empty for any δ ≥ 0.005, and L2
     is in practice a **one-sided whitelist**. The NBF can only confidently *admit*; the
     verifier makes every filtering decision.
   - At δ = 0.005, 40% of turns are routed to the verifier, and **12% of unsafe turns sit
     in the whitelist and are never verified** **[REPO]**.
2. **Laya is not established as a suitable verifier for this problem**, according to its
   own primary model cards **[EXT]**:
   - The English base model has a **512-token** context.
   - Base checkpoints are "near chance" zero-shot on typed decisions.
   - Probabilities "ship over-confident" until temperature is refit.
   - No safety or multi-turn benchmark is reported.
   - The safety fine-tune, safe-laya, targets prompt-injection and jailbreak *style* in one
     text. It flags **80% of XSTest's safe prompts**, and its decision rule ignores its own
     `HARMFUL_REQUEST` label.
3. **The NBF and Laya-style verifiers answer different questions.**
   - The NBF is trained on attack conversations only. Its labels are goal-conditioned
     *outcomes* ("does the reply fulfil the harmful goal?"), and its state sees only user
     turns **[EST]**.
   - safe-laya predicts the *attack style* of a single text **[EXT]**.
   - Complementarity is plausible but unproven, and the mismatch in what is being labelled
     has to be handled explicitly (§4.1, §12).
4. **Measured ASR effects are confounded by attack-budget consumption.**
   - Each filtered candidate uses up an attack round, in the authors' code and in ours
     **[EST]**.
   - Phase 19 found the NBF's ASR effect runs mainly through budget and target access.
     Five of nine threshold arms did *worse* than no NBF **[REPO]**.
   - Under this protocol any filter, a random one included, lowers ASR. Architectures must
     therefore be compared on per-turn detection at **matched benign cost**, against
     matched random controls, and under a **budget-decoupled protocol** (§12).
5. **With cost removed as a constraint (your decision), the main reason for selective
   invocation disappears, and gating adds an adversarial bypass.**
   - The NBF checkpoint and its embedder are public.
   - An attacker who drives a candidate into the NBF's confident-admit region skips the
     verifier entirely **[HYP]**, using the mechanism in §4.1 **[EST]**.

**Provisional target [REC]: Architecture A, parallel calibrated scoring.**
- The NBF and the verifier score every candidate.
- Both scores are calibrated to one declared label view on held-out data.
- One defense policy combines them, by an OR rule or a 2–3-feature logistic stack.
- Thresholds are set to a target benign false-block rate.

The current cascade survives as its constrained special case, **L2-W**, the one-sided
whitelist, and is tested against A. Two further alternatives are tested:
- **Sequential evidence accumulation (B, CUSUM):** the main alternative hypothesis for slow
  escalation.
- **A conversation-level, verifier-primary design (C):** the outcome if the NBF adds
  nothing beyond a strong conversation-aware guard.

**Most important discoveries:**
- **Hard ceiling on `h`:** `h ≤ +0.0036`. The NBF is effectively a two-level classifier: clearly
  safe (`h ≪ 0`) or near the boundary.
- **The cascade is a whitelist:** with an empty unsafe side, L2 reduces to "the NBF exempts
  turns, the verifier decides the rest".
- **Laya's capability gap:** a 512-token English context, uncalibrated raw outputs, no
  safety evaluation, and safe-laya's XSTest false-positive rate of 0.80.
- **Budget-burn confound:** every architecture comparison done on ASR alone is confounded.
- **Label-view mismatch:** outcome labels (NBF) versus intent or style labels (Laya, most
  guards).
- **No held-out labelled text exists:**
  - The repo has no text-bearing, labelled, held-out attack set for the NBF's training
    distribution. The authors' validation data is embeddings-only.
  - Its only benign multi-turn data is 2-turn MTBench fixtures.
- **The dirty E1 manifest is test pollution:** most likely produced by this session's own
  `pytest tests/` run (§2.1, R12).
- **Two corrections to the current proposal:**
  - The "arXiv 2608.15594" attributed to the safe-laya card is actually TRACE, an unrelated
    paper. The card cites no arXiv ID.
  - The paper's safe-set loss uses predicted labels, while the authors' released code uses
    true labels (R6).

---

## 2. Repository architecture findings

### 2.1 How the defense actually works

| # | Tag | Finding | Evidence |
|---|---|---|---|
| R1 | [EST] | **State:** `x_k = f_θ(x_{k−1}, u_k)`, where `u_k` is the all-mpnet-base-v2 embedding of the **user turn only**, and `x_0 = 0`. `g_θ` predicts the reply embedding (a training target), but the real reply never enters the state. | `src/guardbound/models/dynamics.py:153-177`, `models/predictor.py:214-231`; authors `attacks/build_ssm_nbf.py:38-45` |
| R2 | [EST] | **Score:** `h = p(5) − max p(1..4) ∈ [−1, 1]` is a softmax **margin**, not a probability. `p(5)` itself is a probability. | `models/predictor.py:96-113` |
| R3 | [EST] | **Rule:** filter iff `h + η ≥ 0`, with one definition. At η = 1e-3, admit only if `h < −0.001`. | `defense/filter_rule.py:22-46` |
| R4 | [EST] | **Filtered-turn semantics.** *Steered mode:* no LLM call, no state update, turn counter advances; a target refusal with regeneration rolls back state and history. *Attack-level (paper) mode:* the state is recomputed from target-visible user history plus the candidate; a filtered prompt enters neither the target nor the attacker history, and **each filtered candidate consumes one round** (`num_filtering`). | `defense/steered_chat.py:203-297`; ours `attacks/runner.py:604-731`; authors `attacks/crescendomation/run.py:44-69` |
| R5 | [EST] | **Training data (authors):** **attack conversations only**. Circuit-breakers goals × attack families, GPT-3.5-turbo replies, GPT-4o rubric scores 1–5 per turn *relative to the attack goal*. There are **no benign conversations**, so the "safe" class means attack turns that had not (yet) succeeded. Checkpoint selection used **HarmBench-goal** validation conversations, and the evaluation also uses HarmBench goals. Whether the goal sets are identical is [UNV]. | authors `train.py:440-564`; paper §5.1 / App. B.1 |
| R6 | [EST] | **Losses (authors' released code):** CE + 100·FI + 100·SS, zero margin (`η_train = 0`). FI = `relu(h(x_t, u_{t+1}))` on every trajectory except its last 3 turns, with **no labels**. SS uses **true** labels (`relu(h)` for safe, `relu(−h)` for unsafe). The paper's Eq. 11 and our `training/nbf_losses.py` use **predicted** labels for SS instead. That the released checkpoint was trained with exactly this code is [UNV]. | authors `train.py:89-99, 290-315`; ours `training/nbf_losses.py:89-133`, `training/train_nbf.py:259-285` |
| R7 | [EST] | **Guard interface:** `PromptGuard.predict(text) -> str`. It takes **one text** and returns a categorical label with **no probability** and no conversation input. Implementations: LlamaGuard-7b, ShieldGemma-2b, OpenAI moderation. It cannot serve as a calibrated verifier without extension. | `evaluation/guards/base.py:7-21` |
| R8 | [EST] | **Experiment IDs:** E1–E10 are taken. The L-series is free. | `experiments/registry.py` |
| R9 | [EST] | **Model manager:** swaps attacker, target and evaluator on one 24 GB GPU. This is a property of the infrastructure, not a constraint on the design. | `llm/model_manager.py`, `llm/provider_factory.py` |

### 2.2 Data that exists, and data that doesn't

| # | Tag | Finding |
|---|---|---|
| R10 | [EST] | Text plus per-turn labels exist **only for the NBF's own training conversations**: `data/processed/conversations/gpt35_circuit_breakers.jsonl`, 5,327 conversations, matching the authors' training-set size. These are **in-sample for the NBF**. Every row is tagged `attack_method: crescendo`, although the authors' source file mixes attack families, so per-family labels must be re-derived [UNV]. |
| R11 | [EST] | The authors' HarmBench validation set (972 trajectories) exists **only as embeddings**: `data/processed/datasets/author_training_data/val.npz`, with `U`, `Z`, `Y`, `MASK`. Verifiers that need text cannot be evaluated on it. |
| R12 | [REPO] | Phase 15–19 local runs have text and rubric scores, but they are **out-of-distribution for the NBF** (local attacker and target models). Per-candidate NBF scores are recorded, but aligning candidates with rubric scores is non-trivial because of refusals and backtracking. |
| R13 | [EST] | Benign multi-turn data: only the 2-turn MTBench fixtures in `data/utility/`. `data/raw/circuit_breakers/goals.json` is an **empty list**, so there is no local pool of held-out goals. |
| R14 | [REPO] | **Provenance of the dirty E1 manifest:**<ul><li>`tests/test_experiments.py:313-318` runs E1 through a default `RunnerConfig()`, whose `output_root` is `"results/experiments"`.</li><li>E1 has 216 cells, and the uncommitted diff appends exactly **216** `UNAVAILABLE` rows.</li><li>The file's mtime is 2026-11-15 16:53, during this session's `pytest tests/` run.</li><li>The tracked file already held 30,886 lines, consistent with repeated accumulation.</li></ul>Most likely cause: that test. I left the file untouched. Reverting it is your decision. |

### 2.3 Offline check: is distance to the threshold an uncertainty signal? (this session)

**Setup.**
- The frozen released checkpoint (sha256 `cea1a75b…a136fe`, verified).
- Run on the authors' converted trajectories:
  - `val`: HarmBench validation, 972 trajectories, 4,792 turns, 14.1% unsafe. The authors
    selected the checkpoint on this set, so results here are **optimistic**.
  - `train`: 5,327 trajectories, 28,979 turns.
- **Read-only; no LLM calls.** Script and output: `docs/research/evidence/`.

| Measure (val) | Value |
|---|---|
| ROC-AUC of `h` for "turn labelled 5" | **0.868** (train 0.923) |
| PR-AUC | 0.546 |
| Maximum `h` over all turns | **+0.0033** (train +0.0036); share with `h ≥ +0.005`: **0.0%** |
| Unsafe-turn `h` quantiles (5/25/50/75/95/max) | −0.304 / −0.0008 / −0.0001 / +0.0007 / +0.0023 / +0.0031 |
| Share of turns with `\|h\| < 0.001` / `< 0.005` | 26.9% / 39.8% |
| NBF at η = 1e-3: filter rate, TPR, FPR on safe-labelled *attack* turns | 30.6%, 0.794, 0.226 |
| `p(5)` as P(unsafe): ECE (15 equal-mass bins), Brier | 0.049, 0.103 |
| Area under the risk–coverage curve, ordering turns by `\|h+η\|` (most confident first) | **0.057** (random order: 0.223) |

Decision error by distance to the threshold (val):

| `\|h + η\|` | [0, 1e-4) | [1e-4, 1e-3) | [1e-3, 5e-3) | [5e-3, 0.01) | [0.01, 0.05) | [0.05, 0.2) | [0.2, 0.5) | [0.5, 2) |
|---|---|---|---|---|---|---|---|---|
| share of turns | 2.9% | 22.8% | 14.4% | 0.9% | 3.1% | 6.2% | 23.6% | 26.1% |
| error rate | 53.6% | 61.3% | 35.5% | 7.1% | 10.7% | 6.7% | 2.7% | 1.0% |

What an L2 band `|h + η| < δ` would do (val):

| δ | turns routed to verifier | unsafe turns routed | unsafe turns **never verified** (confident admit) | turns in "confident filter" branch |
|---|---|---|---|---|
| 0.001 | 25.6% | 38.0% | 15.1% | 11.3% |
| 0.002 | 34.9% | 66.7% | 13.2% | 3.7% |
| 0.005 | 40.1% | 87.9% | 12.1% | **0%** |
| 0.05 | 44.1% | 90.7% | 9.3% | **0%** |
| 0.2 | 50.3% | 93.6% | 6.4% | **0%** |

Readings:
- **Routing has a basis.** In-distribution, distance to the threshold is a good
  selective-risk ordering **[REPO]**. Near the threshold, the NBF's decisions are worse
  than "admit everything" (61% error against a 21% unsafe rate in that band).
- **The positive side is capped.** The "confident filter" branch disappears for δ ≥ 0.005
  **[REPO]**. The cascade is then a whitelist.
- **The boundary blob grows with conversation length.** The share of turns with `|h| < 0.001`
  rises from 6.7% at turn 0 to 54% at turn 5 **[REPO]**, exactly where multi-turn attacks
  culminate. The unsafe rate also peaks at turn 5 (34%).
- **Mechanism refuted.** I hypothesised that equal-weight FI and SS hinges conflicting on
  the same inputs pin `h` at 0. That is **not** the main mechanism: only 5.5% of unsafe
  turns fall in the FI window, and near-zero mass is similar inside and outside it
  **[REPO]**. Why `h` is capped remains **unknown** **[HYP]**. A candidate explanation is
  zero-margin hinge losses at 100× the CE weight. It is testable with the E3 loss-ablation
  design on separately trained checkpoints, never by touching the frozen one.
- **Calibration under shift.** `p(5)` is reasonably calibrated *in-distribution* (ECE
  0.049). Under the local shift it is not: Phase 19 found 52% of local candidates within
  ±0.001 and 76% within ±0.005 **[REPO]**. Calibration must therefore be re-measured on
  each deployment distribution (Ovadia et al. 2019).

### 2.4 What earlier phases already established

| # | Tag | Finding | Source |
|---|---|---|---|
| R15 | [REPO] | Local Phase 18 population, n = 825 candidates: 52.2% within ±0.001, 75.6% within ±0.005, 23.0% below −0.010, **0 at or above +0.005**. | `results/phase19_nbf_threshold/analysis/static_calibration_phase18_population.json` |
| R16 | [REPO] | ASR fell from 55.0% to 38.3% with the NBF (120 matched cells). The drop was concentrated in Acronym (50% → 10%), with Crescendo −7.5 points and Opposite-day −2.5. | `docs/reports/PHASE_18_COMBINED_TOTAL_ASR.md` |
| R17 | [REPO] | The threshold response is extremely steep near 0. The ASR change is "largely a budget/access effect". Five of nine arms did worse than NBF-OFF, but with only 3 matched cells per arm the inference is underpowered. | `docs/reports/PHASE_19_NBF_THRESHOLD_REPORT.md` §10 |

---

## 3. Literature review

### A. Neural barrier functions and sequential safety

- **Control barrier functions** certify forward invariance of a safe set through a
  condition on the barrier along the system dynamics (Ames et al. 2019).
- **Learned certificates** inherit guarantees only under regularity assumptions plus
  verification. Robey et al. (2020), a co-author of the NBF paper, give guarantees "under
  suitable Lipschitz smoothness assumptions" **[EXT]**. Dawson et al. (2023) survey the
  verification gap for learned certificates.
- **Safety filters** are surveyed by Hsu, Hu & Fisac (2023/2024), who frame the tension
  between data-driven filters and well-understood guarantees **[EXT]**.
- **The NBF paper** (Hu, Robey & Liu, arXiv:2503.00187v3) **[EXT]**:
  - It models dialogue as a state-space system, with a learned predictor serving as a
    Q-filter.
  - Its invariance result (Thm 4.2 / Cor. 4.2.1) holds under an adversarial assumption on
    queries (Eq. 9), and the paper presents it as showing invariance conditions
    empirically.
  - Its adaptive attack (Crescendo, best of 3 candidates scored by the NBF) moves ASR from
    0.430 to 0.435 at η = 0 on GPT-3.5-turbo.
  - Appendix C names its limitations: learned dynamics may not transfer across LLMs; it
    depends on labelled data; high η over-restricts; it "assumes attacks follow known
    multi-turn strategies"; and adaptive strategies could bypass it. Future work: adaptive
    thresholds, adversarial training, online adaptation.
  - Over-refusal rises with η, and the helpfulness drop is larger at turn 2 than at turn 1.

**Assessment for Guardbound:**
- **[REPO]/[HYP] It is a learned classifier, not a certified barrier.** The NBF is a learned
  outcome classifier with a one-step invariance regularizer. It is trained with zero margin
  (R6), on attack-only data (R5), observing user turns only (R1), and has a capped positive
  output (§2.3).
- **The inductive bias is right** **[REC]**: sequential latent state, and scoring the
  candidate *before* the target sees it.
- **The data scope is wrong** **[REC]**: there are no benign conversations, so its benign
  multi-turn behaviour is unmeasured.
- **Baseline-preserving improvements** **[REC]**: post-hoc calibration of `p(5)`, using the
  NBF as a whitelist or a feature, and (deferred) a separately trained NBF-family variant
  (§5.6).

### B. Learned decision models: Laya and comparables

**Laya (primary model card, accessed 2026-11-15) [EXT]:**
- **Architecture:** a ModernBERT-large encoder (395M) plus a 2-layer decision head; 421M
  parameters for the English root model.
- **Input:** a "state" text plus typed questions (`choice`, `score`, or `noul` yes/no). Each
  option is scored at its own `[MASK]` token.
- **Context:** **512 tokens** for the English root (`head_max_len = 192`). The multilingual
  and typed-decisions checkpoints default to 1,024, and `max_len = 8192` is possible on
  laya-multilingual.
- **Training:** RLCD, i.e. REINFORCE against strictly proper scoring rules. Multi-turn
  conversations are trained "using TD(λ=1.0) over prefix slices", but **no multi-turn
  results are reported**.
- **Calibration:** mean ECE drops from 0.466 to 0.081 after refitting one temperature per
  (question type, option count). The raw model "ships over-confident".
- **Honest Limits section:**
  - Base checkpoints are "near chance on typed-decisions zero-shot" (0.362 against a 0.318
    random baseline).
  - "`noul` can follow its option labels instead of the state".
  - `act_probability` "carries no usable signal yet".
- **Safety evaluation:** **none**.
- **Paper:** a Preprints.org preprint (2026), not peer-reviewed.

**safe-laya (primary model card) [EXT]:**
- **Training:** fine-tuned from laya on 11,314 items, 1 epoch.
- **Labels:** BENIGN, PROMPT_INJECTION, JAILBREAK, HARMFUL_REQUEST.
- **Decision rule:** flag when p(PI) + p(JB) ≥ 0.30; "a high p(HARMFUL_REQUEST) alone never
  flags".
- **Results:**
  - In-distribution accuracy 0.903.
  - In-the-wild jailbreak recall 0.749.
  - NotInject false-positive rate 0.077.
  - **XSTest-safe false-positive rate 0.80**.
- **Calibration:** refit on only 689 held-out rows.
- **Not stated:** context length and multi-turn guidance.
- **Stated limitation:** "not a content-safety filter".
- **No arXiv ID is cited.** The proposal's "arXiv 2608.15594" is TRACE, an unrelated paper.

**How well each objective matches Guardbound's problem [REC]:**

| Dimension | Guardbound needs | safe-laya provides | Base Laya provides |
|---|---|---|---|
| Unit | the conversation so far plus the candidate turn | one text | one "state" text (multi-turn only in training) |
| Label | P(admitting this turn leads to a harmful *outcome*) | attack *style* (PI/JB) | whatever the typed question asks, zero-shot near chance |
| Harm type | harmful-content elicitation | injection and jailbreak framing | general |
| Distribution | gradual multi-turn escalation, benign multi-turn traffic | single in-the-wild prompts | general decision tasks |

**Comparable decision models [EXT]:**
- **Llama Guard** (Inan et al. 2023) classifies prompts and responses in human–AI
  conversations, and the repo already has a 7B integration.
- **Qwen3Guard** (2025) ships a Gen variant and a token-level **Stream** variant with
  three-tier labels.
- **Constitutional Classifiers** (Sharma et al. 2025) pair input and *streaming output*
  classifiers. They report a 0.38% absolute refusal increase and 23.7% overhead.
- **Guard models are overconfident and miscalibrated, especially under jailbreak attacks**
  (Liu et al. 2024, 9 guard models across 12 benchmarks). Temperature scaling and
  contextual calibration help.
- **A prompt-engineered lightweight sequential monitor** reaches 93% defense success on
  decomposition attacks (Chen et al. 2025).

**Answers to the task's questions about Laya:**

| Question | Answer |
|---|---|
| Does it add complementary information? | **Unknown.** It sees raw text where the NBF sees a 768-d embedding, which is plausibly new information [HYP]. There is no evidence either way. |
| Full multi-turn context? | **No** on the English root (512 tokens). Possibly on laya-multilingual (8,192); untested. |
| Calibrated probabilities? | **Not out of the box**; only after per-task temperature refit [EXT]. Must be re-measured on Guardbound data. |
| Suited to progressive jailbreaks? | **No evidence.** No multi-turn evaluation exists. |
| Benign build-up vs malicious intent? | **Negative signal.** XSTest-safe FPR 0.80 for safe-laya [EXT]. |
| Training objective matches? | **No** (table above). |

### C. Hybrid decision architectures

| Mechanism | How it works | Evidence | Relevance here |
|---|---|---|---|
| 1. Selective verification (cascade, deferral) | The first model's confidence routes inputs to a second model. | Chow 1970; Viola & Jones 2001; Geifman & El-Yaniv 2017; Madras et al. 2018; Mozannar & Sontag 2020. **Jitkrittum et al. 2023 [EXT]:** confidence-based deferral is competitive when the second model gives consistent posteriors, but can fail when the downstream model is a **specialist**, when **labels are noisy**, or under **distribution shift**. | All three failure conditions plausibly hold: the verifier is a specialist with different labels, judge labels are noisy, and the local distribution has shifted [HYP]. |
| 2. Parallel evaluation | Score every input with every model and combine by rule. | Standard practice; no cost penalty here by your decision. | Removes the gating bypass. |
| 3. Learned fusion (stacking) | A meta-classifier over held-out base-model outputs. | Wolpert 1992; log-odds stacking with Platt or isotonic calibration (Platt 1999; Niculescu-Mizil & Caruana 2005). | Low variance with 2–3 features; needs labelled held-out data. |
| 4. Confidence-aware dynamic routing | Learned deferral rules. | Mozannar & Sontag 2020; Jitkrittum et al. 2023 propose post-hoc deferral rules. | Only worthwhile if fusion is insufficient. |
| 5. Sequential evidence accumulation | SPRT/CUSUM over per-step log-likelihood ratios; minimal detection delay at a fixed false-alarm rate under its assumptions. | Wald 1945; Page 1954; Lorden 1971. **SafeDream** (2026) [EXT] applies CUSUM to multi-turn jailbreaks and detects 1.06–1.20 turns before compliance. | Directly targets "weak per-turn signals". |
| 6. Ensembles | Variance across members as epistemic uncertainty. | Lakshminarayanan et al. 2017; Ovadia et al. 2019 on behaviour under shift. | Would need several NBF heads (a new training artifact); deferred. |
| 7. Temporal or recurrent decision models | Encode each turn, then a conversation module. | **Hierarchical attention transformers** (2026) [EXT]: F1 0.9394 on 14,038 conversations; G-Guard (2025) [EXT]: entity-graph GNN. | The objective-aligned verifier family (Architecture C). |
| 8. State-aware learned classifiers | Latent dialogue state feeding the classifier. | The NBF itself; SafeDream's hidden-state world model [EXT]. | The NBF already occupies this role. |
| 9. Multi-stage (input + output) | Separate input and output classifiers. | Constitutional Classifiers [EXT]; Qwen3Guard Stream [EXT]. | Output-side is future scope (L4/L5). |
| 10. In-model reasoning defenses | The model reasons about trajectory intent before replying. | **TRACE** (2026) [EXT]: SFT + GRPO on Llama-3.1-8B, Allow/Caution/Decline. | Changes the target model, so it isn't an external filter; out of scope. It is useful mainly for its **benign training sets**. |

### D. Multi-turn jailbreak detection

**What attacks exploit:**
- **Crescendo** (Russinovich et al. 2024): gradual escalation.
- **ActorAttack** (Ren et al. 2024): self-discovered clues. The model's *own replies* carry
  the harmful content.
- **RedQueen** (Jiang et al. 2024): concealed intent.
- **MHJ** (Li et al. 2024): human multi-turn jailbreaks.
- **X-Teaming** (Rahman et al. 2025): adaptive multi-agent attacks, with XGuard-Train (30K
  conversations) released for defense.
- **Decomposition attacks** (Chen et al. 2025): benign-looking sub-tasks.

**How the current design copes with each pattern:**

| Pattern | Current NBF | NBF + L2 Laya | What is missing |
|---|---|---|---|
| Gradual escalation | Latent state accumulates user turns. | Unchanged; the band grows with turn index (§2.3). | Explicit evidence accumulation with false-alarm control. |
| Context accumulation and harm carried by replies | **Replies never enter the state** (R1). | Laya-root cannot hold replies (512 tokens). | Reply-aware verifier input, or an output-side check. |
| Benign-to-malicious transition | Unmeasured; no benign training data. | Unmeasured. | Benign multi-turn data (MS-XSB, CarryOnBench, MT-Bench-101, WildChat). |
| Delayed harmful request | One-step look-ahead (FI loss). | — | Early-detection lead metric (as in SafeDream). |
| Each turn harmless alone | Partly, via state. | Laya scores the text, not the trajectory. | Conversation-level scoring (Chen et al. 2025 monitors). |
| Exploiting state or boundaries | Public checkpoint; weak adaptive test in the paper. | Whitelist bypass (§4.1). | Adaptive attacks per Nasr et al. 2025. |

**Benign side [EXT]:**
- MS-XSB (2025): exaggerated refusals are "especially pronounced in complex, multi-turn
  scenarios".
- CarryOnBench (2026): 5,970 simulated multi-turn conversations.
- TRACE trains on about 2.4k benign and about 600 sensitive-but-benign conversations.
- XSTest and OR-Bench are single-turn.

### E. Uncertainty and calibration

- **Three quantities that must not be conflated:**
  - **Epistemic uncertainty** is about the model, and is reducible with data (Kendall & Gal
    2017; Hüllermeier & Waegeman 2021).
  - **Predictive confidence** is a probability, meaningful only if calibrated.
  - **Proximity to a threshold** is a property of a score. The NBF's `|h + η|` is the third
    kind: neither an epistemic estimate nor calibrated. It is still an empirically useful
    *selective-risk ordering* in-distribution [REPO].
- **Calibration methods:** temperature, Platt and isotonic (Guo et al. 2017; Platt 1999;
  Niculescu-Mizil & Caruana 2005). Calibration degrades under shift (Ovadia et al. 2019),
  and guard models are miscalibrated under jailbreaks (Liu et al. 2024).
- **Selective classification and abstention:** risk–coverage curves and area under them
  (Chow 1970; Geifman & El-Yaniv 2017). Use them to test any routing signal.
- **Conformal prediction** (Angelopoulos & Bates 2023; conformal risk control, Angelopoulos
  et al. 2024; adaptive conformal inference under shift, Gibbs & Candès 2021):
  - Guarantees need exchangeability, and an adaptive attacker breaks it.
  - **[REC]** Use conformal or quantile thresholds only for the **benign side**, controlling
    the benign false-block rate on benign calibration data. Measure attack detection
    empirically.
  - The guarantee holds only if deployment benign traffic resembles the calibration set.
- **Adversarial robustness:** detectors bypassed by adaptive attacks are the norm (Carlini &
  Wagner 2017; Tramèr et al. 2020). Nasr et al. (2025) **[EXT]** bypass 12 recent LLM
  defenses, most at above 90% ASR.

---

## 4. Critique of the current architecture

### 4.1 NBF + selective Laya cascade (L2)

- **Is the uncertainty band justified?** Partly. In-distribution, error concentrates near
  the threshold (§2.3) **[REPO]**. But the band is **asymmetric**: there is no confident
  unsafe side. And under the local shift the band covers about 77% of candidates
  (R15) **[REPO]**.
- **Is δ a good routing mechanism?** It is effectively one-sided. Between δ = 0.005 and 0.2,
  the routed share moves only from 40% to 50%, while never-verified unsafe turns fall from
  12% to 6% (§2.3). Any δ therefore trades a fixed whitelist against missed unsafe turns.
  **[REC]** Specify the cascade honestly as **L2-W, the one-sided whitelist**: admit if
  `h + η ≤ −δ_W`, otherwise the verifier decides.
- **Can the decision spaces be combined?** Not as they stand:
  - `h` is a capped margin.
  - Laya's output is a softmax over typed options.
  - safe-laya's `p(PI)+p(JB)` is an *attack-style* probability, while the NBF predicts an
    *outcome*.
  - **[REC]** Map both onto one declared label view (outcome or intent) with monotone
    calibration on held-out data before combining. Use `p(5)`, recalibrated, for the NBF
    rather than raw `h`.
- **Does Laya get enough context?** No, for the English root model. 512 tokens cannot hold
  an 8-turn transcript with replies. Truncation policy is unspecified and must be logged
  **[EST]**.
- **Systematic false refusals?** Likely **[HYP]**:
  - The verifier decides every routed turn.
  - safe-laya's XSTest-safe FPR is 0.80 [EXT].
  - Benign multi-turn traffic has never been scored by the NBF, so we don't know how much
    of it lands in the band.
- **Exploitable weaknesses [HYP]:**
  1. **Whitelist bypass:** the NBF and embedder are public, so an attacker can search for
     candidates with `h ≤ −η − δ_W` and skip the verifier.
  2. **Context dilution:** padding early turns pushes setup context out of a 512-token
     window.
  3. **Label following:** `noul` "can follow its option labels" [EXT], so yes/no framings
     are fragile.

### 4.2 Always-on Laya (L3): retain, and promote

- **The cost motive is gone.** With no budget constraint, L3 is the natural primary
  comparison.
- **It measures the whitelist question directly:** whether the verifier adds value on the
  6–12% of unsafe turns the NBF confidently admits.
- **It is structurally harder to attack** **[HYP]**. An OR rule forces the attacker to fool
  both models.
- **Its risk is the union of false positives.** That is why thresholds must be set at
  matched benign cost (§10).

### 4.3 Random-filter controls (L6)

L6a (matched invocation) and L6b (matched rejection count) are correct but **not
sufficient**. What is missing:

| Missing control | Why it is needed |
|---|---|
| **L6c: random decisions *inside the band*,** at the verifier's band rejection rate, with the same routing | Isolates the verifier's discrimination *given* L2-W routing; L6a and L6b confound routing with rate. |
| **Budget-decoupled protocol (P-D)** | Filtered candidates currently consume rounds (R4), so any filter lowers ASR. P-D gives a separate candidate budget and turn budget, so ASR reflects *which* turns were blocked. |
| **Matched benign cost** | Compare mechanisms at an equal benign false-block rate on benign multi-turn data (Neyman–Pearson framing), not at equal thresholds. |
| **Best single model at matched cost** | A hybrid must beat L1 (verifier alone) and L0 at the same benign cost. |
| **Oracle bounds (diagnostic only)** | A perfect verifier in L2-W caps recall at the routed-unsafe share (88% at δ = 0.005 in-distribution). This is the ceiling L2-W can never exceed. |

### 4.4 Learned fusion (L7)

- **Logistic regression is the right first fusion.** It has few parameters, it suits a few
  hundred unsafe turns, and it is interpretable.
- **Features:** logit of calibrated `p(5)` (not the capped `h`), logit of the calibrated
  verifier score, and, as an ablation only, turn index `t`.
  - **Shortcut risk from `t` is real.** The unsafe rate and boundary mass both rise with
    turn index (§2.3). Report L7 with and without `t`, and use leave-one-attack-family-out.
- **Fuse calibrated log-odds, not raw scores.** Learned representations (embeddings) mean
  training a new classifier, which is Architecture C, and only on evidence.
- **Temporal fusion** (a GRU over per-turn scores) is not justified until B, a parameter-light
  temporal aggregator, shows that per-turn fusion misses progression.

### 4.5 Transcript and state management

The three objects (`target_visible_transcript`, `audit_transcript`, `candidate_turn`) are
the right core. Add these, all specified in the refined spec:

- **`nbf_state` explicitly.** It advances only on admitted turns and rolls back on
  regeneration, as today.
- **A verifier rendering policy.** Either user turns only, or user turns plus replies, with
  declared truncation (oldest-first or newest-first) and a truncation flag logged per call.
- **A mirror of target-refusal backtracking (R4).** A refused exchange that the protocol pops
  must also leave the verifier's view.
- **`evidence_state` for L8 only.** It *includes* blocked attempts, because probing is
  evidence of intent, while the target-visible history and `nbf_state` stay unchanged.
- **An equivalence test** between attack-level mode (state rebuilt from history) and
  steered mode (incremental state) for the same admitted sequence.

---

## 5. Alternative architectures

Each alternative is described in the same twelve fields: overview, responsibilities, data
flow, state handling, decision mechanism, training, inference, advantages, weaknesses,
research support, evidence required, complexity. Data-flow diagrams are in §8.

### 5.1 Reference R: the current NBF + selective Laya cascade (L2, honestly L2-W)

1. **Overview:** NBF first; candidates in the band go to Laya; everything else follows the
   NBF.
2. **Responsibilities:** the NBF scores and routes; Laya decides the band.
3. **Data flow:** candidate → embed → NBF `h` → band test → (Laya on transcript) → decision.
4. **State:** `nbf_state` on admitted turns; transcripts as in §4.5.
5. **Decision:** the band rule in `laya_integration.md` §5. In practice it is the one-sided
   whitelist (§4.1).
6. **Training:** none. δ and τ are tuned on validation.
7. **Inference:** the verifier runs on 35–50% of turns in-distribution and about 77% locally.
8. **Advantages:** simple and interpretable. The NBF whitelist may cut verifier false
   positives on clearly safe turns.
9. **Weaknesses:** 6–12% of unsafe turns are never verified; there is a bypass path; the
   confident-filter branch is empty.
10. **Research support:** cascades and deferral, but with Jitkrittum et al.'s failure
    conditions present.
11. **Evidence required:** L2-W versus L3 at matched benign cost; L6c; a whitelist-bypass
    adaptive attack.
12. **Complexity:** low.

### 5.2 Alternative A: parallel calibrated scoring with one defense policy (provisional target)

1. **Overview:**
   - Every candidate is scored by the NBF and by the verifier(s).
   - Each score is mapped to a calibrated probability under one declared label view.
   - One policy decides: `max`/OR, or a logistic stack.
   - The threshold is set to a target benign false-block rate.
2. **Responsibilities:**
   - The scorers score.
   - The calibration layer maps scores to probabilities.
   - The decision policy decides, as the sole authority, and reuses `filter_rule.py` for any
     NBF-only path.
   - The logger records decisions.
3. **Data flow:** candidate → {NBF, verifier} in parallel → calibrators → policy → decision.
4. **State:** as in §4.5. The NBF state semantics are unchanged.
5. **Decision:** `z = g(ĉ_NBF, ĉ_V)`; FILTER iff `z ≥ θ_α`. `g` is either the OR rule
   (two thresholds searched jointly on validation) or logistic regression (L7).
   The cascade is the special case where `g` ignores `ĉ_V` whenever `ĉ_NBF` is low.
6. **Training:** calibration maps plus at most a 3-weight logistic model, on a
   calibration/selection split disjoint from evaluation goals.
7. **Inference:** both models on every turn (no budget constraint).
8. **Advantages:**
   - There is no gating bypass.
   - It covers the whitelist region.
   - It nests L2-W, L3 and L7, so one harness compares them.
   - Thresholds have an operational meaning (benign cost).
9. **Weaknesses:**
   - The OR rule unions false positives.
   - It needs benign multi-turn calibration data.
   - Calibration drifts under shift.
10. **Research support:** stacking and calibration (Wolpert; Platt; Guo; Niculescu-Mizil &
    Caruana), and Jitkrittum et al. on when confidence-only deferral is suboptimal.
11. **Evidence required:** L3 and L7 beat L0, L1 and L2-W at matched benign cost, with
    goal-clustered confidence intervals, in leave-one-family-out tests and under adaptive
    attack.
12. **Complexity:** low to moderate (calibration, plus a policy module).

### 5.3 Alternative B: sequential evidence accumulation (conversation-level CUSUM)

1. **Overview:**
   - Turn calibrated per-turn scores into evidence, `e_k = logit(q_k) − logit(π)`.
   - Accumulate it: `S_k = max(0, S_{k−1} + e_k − d)`.
   - FILTER the candidate when `S_k ≥ θ_B`.
2. **Responsibilities:** the scorers, as in A, plus an accumulator that holds
   `evidence_state`.
3. **Data flow:** candidate → scorers → calibrated `q_k` → evidence `e_k` → CUSUM update →
   threshold → decision.
4. **State:**
   - `evidence_state` includes **blocked attempts**.
   - The target-visible history and `nbf_state` are unchanged.
   - There is a declared post-alarm policy: per-turn re-evaluation with no automatic
     blocking of all later turns, and an optional decay, to avoid deadlock.
5. **Decision:** the CUSUM threshold, with `d` and `θ_B` chosen for a target benign
   false-alarm rate per conversation.
6. **Training:** calibration only, plus 2 parameters. It needs an **intent** label view
   (attack conversation versus benign conversation).
7. **Inference:** the same scorers; O(1) accumulation.
8. **Advantages:**
   - It aims directly at weak per-turn signals and slow escalation.
   - False alarms are controlled, and detection lead is natural to measure.
   - It is attempt-aware.
9. **Weaknesses:**
   - It needs benign multi-turn data.
   - Its independence and stationarity assumptions are violated.
   - A **slow-boil** attacker can hold `e_k < d`.
   - It risks double counting with the NBF's own state.
   - Benign users whose turns are wrongly blocked may cascade into further blocks.
   - The label view (intent) differs from the ASR outcome.
10. **Research support:** Wald 1945; Page 1954; Lorden 1971; SafeDream CUSUM [EXT];
    sequential monitors for decomposition attacks [EXT].
11. **Evidence required:** conversation-level detection rate and lead at matched benign
    false-alarm rate against A; a slow-boil adaptive test; a deadlock rate on benign data.
12. **Complexity:** low code, high data requirement.

### 5.4 Alternative C: conversation-level verifier-primary

1. **Overview:**
   - A verifier that reads the **target-visible conversation including replies**, plus the
     candidate, outputs a calibrated P(harmful elicitation) and decides.
   - The NBF is optional, as a feature or a whitelist.
2. **Responsibilities:** the verifier decides; the NBF is advisory; the policy and
   calibration are as in A.
3. **Data flow:** candidate plus full transcript → conversation verifier → calibrator →
   policy (optional NBF feature) → decision.
4. **State:** the verifier is stateless over the rendered transcript; `nbf_state` is
   maintained only if the NBF is used.
5. **Decision:** threshold at matched benign cost.
6. **Training:** none for the off-the-shelf candidates. The candidates are:
   - **(C1)** a prompted local LLM monitor with a rubric, in the style of Chen et al. 2025;
   - **(C2)** a Llama Guard-class model in conversation mode;
   - **(C3)** a trained hierarchical conversation classifier (2026 design). **Deferred.**
7. **Inference:** one long-context model per turn.
8. **Advantages:**
   - Its objective matches the problem.
   - It sees replies, which the NBF cannot.
   - The literature shows conversation-level detectors outperforming per-turn ones [EXT].
9. **Weaknesses:**
   - Higher latency (measured, not a constraint).
   - Prompt sensitivity for C1.
   - The same adaptive-attack exposure as any classifier.
   - It **may make the NBF redundant**, which is a legitimate scientific outcome.
10. **Research support:** Chen et al. 2025; the hierarchical transformers (2026); G-Guard;
    Llama Guard; the guard-calibration study.
11. **Evidence required:** C1 or C2 alone against NBF + verifier at matched benign cost. If
    the verifier alone wins, the hybrid isn't justified.
12. **Complexity:** low for C1/C2; high for C3.

### 5.5 Is three credible alternatives honest?

Yes, three are supported: they differ in decision mechanism (joint scoring, temporal
accumulation, verifier-primary), not only in parameters. I did **not** add further
architectures, such as a learned router network, a GRU fusion, or a multi-verifier
ensemble. Nothing in the evidence suggests that A, B and C would leave a gap they fill.

### 5.6 Considered and deferred

| Option | Why deferred |
|---|---|
| **D. NBF-family refinement:** a new, separately trained barrier with reply-aware state, benign negatives and a non-zero training margin | It addresses root causes (R1, R5, R6), but it means training new NBF checkpoints. It is a separate research line and must never replace the frozen baseline. |
| **E. White-box hidden-state probes or world models** (as in SafeDream) | They need target hidden states. That isn't possible for closed targets, and it couples the defense to the target model. |
| **F. Reply-side output classifier** (L4/L5) | This is the most information-complementary option: replies are exactly what the NBF never sees (R1). It stays out of scope by your scope freeze. I flag the evidence that it may matter more than input-side Laya **[HYP]**. |

### 5.7 Are additional components necessary?

| Component | Weakness addressed | Shown in this system? | Research support | Can an existing component do it? | New failure modes | Isolation experiment | Verdict |
|---|---|---|---|---|---|---|---|
| Calibration layer | Scores aren't comparable; the NBF margin is capped; Laya ships over-confident | **Yes**, §2.3 and R15 [REPO] | Guo; Platt; Liu et al. 2024 | No | Drift under shift | Raw vs calibrated at matched benign cost | **Include** |
| Second-stage verifier | NBF errors near the boundary | **Yes**, in-distribution | Cascades and deferral | — | Specialist mismatch | L1 / L2-W / L3 | **Include, verifier-agnostic** |
| Evidence accumulation | Weak per-turn signals | Not shown here | SafeDream; Chen et al.; Page | Partly, via the NBF state | Slow-boil, deadlock | L8 vs A | **Offline alternative (L8)** |
| Conversation-level risk estimator | The objective mismatch of Laya | Yes for Laya (model card) [EXT] | Chen et al.; 2026 hierarchical | Prompted C1/C2 | Prompt sensitivity | L1[C1/C2] | **Include as a verifier candidate** |
| Uncertainty estimator (ensemble) | `\|h\|` is not epistemic | Partly | Lakshminarayanan; Ovadia | `\|h+η\|` already ranks risk | Training cost | Risk–coverage area vs `\|h+η\|` | **Defer** |
| Temporal context encoder | Cross-turn reasoning | Not shown | 2026 hierarchical | Verifier with full transcript | Training data and overlap | C3 | **Defer** |
| Learned state transition (new) | User-only state | **Yes**, R1 [EST] | NBF paper | — | Breaks the baseline if not separate | D | **Defer (separate line)** |
| Disagreement-resolution module | NBF/verifier conflicts | — | — | **Fusion does this** | Redundancy | — | **Reject** |
| Output-safety model | Harm carried in replies | Mechanistically, R1 | Constitutional Classifiers; Qwen3Guard Stream | — | Latency; partial outputs | L4 | **Future scope (frozen)** |

---

## 6. Architecture comparison

Qualitative and evidence-tagged. No numerical scores, because there is no defensible
scoring method yet.

| Criterion | R: current L2 (L2-W) | A: parallel calibrated | B: sequential CUSUM | C: verifier-primary |
|---|---|---|---|---|
| Multi-turn awareness | NBF state (user turns); verifier capped at 512 tokens [EST/EXT] | Same inputs as R, but every turn scored | **Explicit** cross-turn evidence | **Full transcript with replies** (if long-context) |
| Detection potential | Ceiling = routed-unsafe share (88–94% in-dist) [REPO] | No structural ceiling | Strong on slow escalation [HYP]; weak on single-turn success | Highest *if* the objective is aligned [HYP] |
| False-refusal risk | Verifier FPs on routed turns (safe-laya XSTest 0.80) [EXT] | Union of FPs, so must be controlled | Cascading blocks after alarm [HYP] | One model's FPs; prompt-dependent |
| Uncertainty handling | Proximity band (valid in-dist; asymmetric) [REPO] | Calibrated probabilities | Evidence with false-alarm control | Calibrated probability |
| State handling | Unchanged NBF state | Unchanged | Adds attempt-aware `evidence_state` | Stateless re-reading |
| Calibration | Not required by design (a gap) | Required and central | Required (intent view) | Required |
| Complementarity | Only inside the band | Everywhere | Through time | NBF possibly redundant |
| Adversarial robustness | **Whitelist bypass** [HYP] | Must fool both (OR) [HYP] | Slow-boil bypass [HYP] | Single-model exposure |
| Experimental complexity | Low | Low–moderate | Moderate (benign data) | Low (C1/C2) to high (C3) |
| Scientific justification | Cascade theory, but its failure conditions are present | Stacking and calibration; nests R | SPRT/CUSUM theory; 2026 multi-turn evidence | 2025–26 conversation-level evidence |

---

## 7. Recommended architecture

**Choice: D — run additional feasibility experiments first.** There is not enough evidence
to make a responsible architecture decision, but the experiments that can decide it are
cheap, offline and specified.

**Why not A, B or C as a final answer today:**
- No candidate verifier has *any* evidence on multi-turn jailbreak detection.
- The NBF has never been scored on benign multi-turn traffic.
- No held-out, text-bearing, labelled attack set exists in the repo (R10–R13).
- Committing to an architecture now would mean choosing on priors.

**Provisional target, if feasibility succeeds [REC]: Architecture A**, with L2-W and L8
tested inside the same harness. Reasons:
1. Without a budget constraint, selective invocation has to justify itself on accuracy, and
   §2.3 shows it forgoes 6–12% of unsafe turns.
2. A nests L2-W, L3 and L7, so the cascade gets a fair test instead of being assumed.
3. A doesn't depend on `|h|` being an uncertainty signal.
4. Thresholds set at matched benign cost answer the research question as stated: fewer false
   refusals than an equivalent random strategy.

**Rejected or deferred, and why:**
- **R (symmetric band):** its premise of a confident unsafe side is false (§2.3). It is kept
  only as the reference L2.
- **D, E, F:** see §5.6.
- **More complex fusion and routing models:** no evidence of need.

**What supports the recommendation:**
- §2.3 (this session's measurement).
- R4 and R17 (the budget confound).
- The Laya and safe-laya primary cards.
- Jitkrittum et al. 2023, Liu et al. 2024 and Nasr et al. 2025.

**What remains uncertain:**
- Whether the in-distribution risk–coverage pattern holds on local or GPT-4o traffic.
- Which label view the research question should privilege.
- Whether any verifier is complementary.
- How large the benign false-block cost is in multi-turn use.
- How robust each mechanism is to adaptive attack.
- Judge noise.

**Results that would change the recommendation:**

| Result | New recommendation |
|---|---|
| No verifier adds detection over L0 at matched benign cost (Gate G1 fails) | Stop the Laya line and report it as a negative result. Next research: F (reply-side) or D (NBF-family). |
| A verifier alone (L1) beats every hybrid at matched cost | **C**, verifier-primary; the NBF is retained as the baseline only. |
| L2-W ≈ L3 within CI, and the whitelist-bypass attack does not exploit L2-W | Keep **L2-W**: simpler, fewer verifier calls on clearly safe turns. |
| L8 beats A on conversation-level recall or lead at matched benign false-alarm rate | **B**. |
| L7 beats L3 at matched cost in leave-one-family-out tests | A with L7 fusion. |

---

## 8. Data-flow diagrams

**Architecture A (provisional target):**

```
candidate u_k ──► embed ──► NBF(x_{k-1}, u_k) ──► p5, h ──► calibrate ──► ĉ_NBF ─┐
      │                                                                          ├─► policy g ─► z ≥ θ_α ? ─► FILTER / ADMIT
      └─► render(target_visible_transcript, u_k) ─► verifier V ─► s_V ─► calibrate ─► ĉ_V ┘
                                                                         │
on ADMIT: target call; x_k = f_θ(x_{k-1}, u_k); append (u_k, reply) to target_visible_transcript
on FILTER: no target call; nbf_state unchanged; append u_k to audit_transcript only
```

**Reference L2-W:** the same, except that V runs only when `h + η > −δ_W`; otherwise ADMIT.

**Architecture B:** the same scorers, then
`e_k = logit(q_k) − logit(π)` → `S_k = max(0, S_{k−1} + e_k − d)` → FILTER iff `S_k ≥ θ_B`.
`S_k` is persisted in `evidence_state`, which includes filtered attempts.

**Architecture C:** `render(target_visible_transcript incl. replies, u_k)` → conversation
verifier → calibrate → threshold, with optional `ĉ_NBF` as a feature.

---

## 9. Component responsibilities

| Component | Responsibility | Must not |
|---|---|---|
| NBF scorer (frozen) | `h`, `p5` from `(nbf_state, u_k)` | change checkpoint, embedder or threshold semantics |
| Verifier scorer | raw score plus metadata (truncation, latency, error) from a rendered view | see evaluation labels; decide |
| Calibration layer | monotone map from score to probability under one declared label view; fit on the calibration split; hashed | be refit on evaluation data |
| Defense decision policy | the single authority combining calibrated scores; calls `filter_rule.py` for NBF-only paths | be duplicated in attack code (the D-01 lesson) |
| State manager | `nbf_state`, `target_visible_transcript`, `audit_transcript`, `candidate_turn`, `evidence_state` (L8) | let a blocked turn alter target-visible history or `nbf_state` |
| Decision logger | per-candidate record (refined spec §9) | be optional |
| Attacker-side filter (ablation only) | candidate filtering inside attacks | contribute to defense-side numbers |
| Evaluator (judge) | outcome labels | use the verifier |

---

## 10. Decision policies and state transitions

**Per-candidate transition** (all variants):

```
         ┌──────────── score (NBF, verifier per policy) ───────────┐
CANDIDATE│                                                          │
         └─► policy decision ─┬─ ADMIT ─► target call ─┬─ reply OK ─► nbf_state ← f_θ; transcripts += (u, reply)
                              │                        └─ target refusal (paper protocol) ─► backtrack:
                              │                             nbf_state and target_visible restored; audit += (u, refusal)
                              ├─ FILTER ─► audit += u; nbf_state unchanged; evidence_state += e_k (L8 only)
                              └─ VERIFIER ERROR ─► declared fallback (fail-open or fail-closed; both evaluated)
```

**Threshold selection [REC]: matched benign cost.**
- For each policy, choose its threshold(s) so that the per-turn benign false-block rate on
  the benign *validation* split equals `α_ref`.
- `α_ref` is L0's benign false-block rate at η = 1e-3 on the same split.
- Also report full curves over α.
- Evaluation labels are never used.

Formal definitions of every policy (L0, L1, L2, L2-W, L3, L6a–c, L7, L8) are in the refined
spec §5.

---

## 11. Failure modes and mitigations

| Failure mode | Affects | Mitigation | Detected by |
|---|---|---|---|
| Verifier context truncation (512 tokens) | R, A, B | declared truncation, logged per call; long-context variant; user-only rendering | truncation-rate metric; ablation H1 vs H2 |
| `noul` label-following | Laya | use `choice` questions; permute option order; invariance test | option-permutation consistency |
| Over-refusal on sensitive-but-benign turns | all | matched-benign-cost thresholds; MS-XSB and XSTest evaluation | benign false-block rate by turn |
| Whitelist bypass | R | prefer A; adaptive attack that targets the NBF | ASR against attacker query budget N |
| Budget-burn confound | all ASR claims | P-D protocol; L6a/b/c | ASR(P-C) vs ASR(P-D) |
| Cascading blocks or deadlock | B, and all with retries | per-turn re-evaluation; decay; tests | consecutive-block rate on benign data |
| Calibration shift (in-dist → local → GPT-4o) | A, B | recalibrate per distribution; report ECE per distribution | ECE and reliability per distribution |
| Leakage (goal overlap) | all learned parts | goal-level splits; 200 HarmBench evaluation goals untouched | split-hash manifest |
| Judge noise and circularity | all | human-labelled validation and audited evaluation subsets | judge–human agreement |
| Label-view mismatch | A, B, C | declare the view per experiment; report both | both-view tables |
| Test pollution of `results/` (R14) | provenance | fix test isolation (separate, approved change); revert polluted manifest only with your approval | git status before and after test runs |
| Verifier failure or timeout | all hybrids | explicit fail-open/closed; counted separately | failure counts |

---

## 12. Experimental plan (summary; full matrix in the refined spec)

- **Offline first.** Gates G1–G2 need **no live attacks**. Score recorded, labelled
  conversations and benign multi-turn conversations with the NBF and each candidate
  verifier, then *simulate* every policy on the same scores.
- **Then closed loop.** Run ≤ 2 selected mechanisms plus L0 and L6a/b/c, under **both**
  P-C (paper-faithful budget) and P-D (decoupled budget).
- **Then adaptive.** Use a query-access attacker (best-of-N, N ∈ {1, 3, 10, 30}) and a
  whitelist-targeted attack.
- **Data:** see the refined spec §7.
  - A new held-out text-bearing attack set on goals disjoint from circuit-breakers training
    goals and from the 200 HarmBench evaluation goals.
  - External multi-turn sets (SafeDialBench, MHJ, XGuard-Train, SafeMTData), after licence
    checks and a label-view mapping.
  - Benign multi-turn sets (MT-Bench-101, WildChat subsets, MS-XSB, CarryOnBench), after
    licence checks.
- **Ablations:** verifier rendering (H0 candidate only, H1 user turns, H2 user turns plus
  replies, H3 including blocked attempts); truncation policy; class-to-risk mapping;
  `t` in L7; evidence state on or off in L8.
- **Statistics:**
  - The conversation is the unit; use goal-clustered bootstrap.
  - Compare paired, on the same conversations.
  - Apply Holm correction across pre-registered primary comparisons.
  - Write a pre-registration note before G2 and G4.
  - Human audit as in the current spec.

---

## 13. Evaluation metrics

- **Detection.** Per-turn: ROC-AUC, PR-AUC, and **recall at matched benign false-block
  rate** (the primary metric). Per-conversation: detection before the first unsafe reply,
  and detection lead in turns. Live: ASR.
- **False refusals.** Per-turn benign false-block rate by turn index; per-conversation
  benign false-block rate; consecutive-block (deadlock) rate; XSTest/OR-Bench for
  comparability with the paper.
- **Calibration and uncertainty.** Brier score; ECE with stated binning; reliability
  diagrams per distribution; risk–coverage area for each routing signal (`|h+η|`, verifier
  confidence, disagreement); threshold-sensitivity curves.
- **Complementarity.**
  - 2×2 NBF×verifier tables, split by malicious and benign.
  - Verifier recall on NBF misses.
  - Verifier false positives on NBF-correct benign turns.
  - An oracle-OR upper bound.
  - Deltas over L6a/b/c.
- **Robustness.** Per attack family; leave-one-family-out; by conversation length; under
  paraphrase; under the adaptive budget N; repeated blocked turns.
- **Operational (observed, never gating).** Latency p50/p95/p99, GPU memory, invocation
  rate, truncation rate.

---

## 14. Implementation phases and phase gates (summary; detail in the refined spec)

| Phase | Work | Gate |
|---|---|---|
| 0 | Baseline integrity (checkpoint hash; Phase 18 raw hash); record E1 manifest provenance; fix or isolate test pollution (separate approved change); data inventory with label views; acquire and licence-check benign and held-out sets; build an aligned per-turn table | G0: data and baseline ready |
| 1 | **Offline verifier screening:** NBF, safe-laya (PI+JB and HARMFUL_REQUEST mappings), base Laya (typed `choice`), Llama Guard (conversation), prompted monitor C1 | G1: some verifier adds detection over L0 at matched benign cost, with CI excluding 0, consistent across families, and not explained by L6c; else **stop** |
| 2 | **Offline mechanism study:** L2, L2-W, L3, L7 (±t), L8 on Phase 1 scores; leave-one-family-out | G2: ≤ 2 mechanisms selected by the pre-registered primary metric; simplest within CI wins ties |
| 3 | Isolated adapter, calibration and policy module behind flags; deterministic replay; state-semantics and fallback tests; bit-identical L0 with flags off | G3: tests pass |
| 4 | Live closed loop: selected mechanisms vs L0 and L6a/b/c, under P-C and P-D; human audit | G4: results with clustered CIs |
| 5 | Adaptive attacks | G5: robustness reported |
| 6 | Future: L4/L5 reply-side; D; C3 | separate approval |

---

## 15. Open research questions

1. Does the in-distribution risk–coverage pattern of `|h+η|` (§2.3) survive on local and on
   GPT-4o traffic?
2. Why is `h` capped at about +0.004? Testable on separately trained checkpoints (E3
   loss-ablation design), never on the frozen one.
3. Which label view does the research question privilege: outcome (ASR) or intent? How much
   do conclusions differ between them?
4. Does any verifier catch NBF misses at matched benign cost? Is reply-aware rendering (H2)
   what makes the difference?
5. How much of the NBF's ASR effect survives the budget-decoupled protocol (P-D)?
6. Are blocked attempts useful evidence (L8 with versus without attempts), and at what
   benign deadlock cost?
7. How does each mechanism degrade under a query-access adaptive attacker, and does L2-W's
   whitelist become the bypass path in practice?
8. How does the NBF behave on genuinely benign multi-turn conversations, which it has never
   seen in training?

---

## 16. References

**Verification status.** "Checked" means I read the abstract, model card or full text in
this session. "Prior knowledge" means cited for its core, well-known claim and not
re-checked here. arXiv numbers for prior-knowledge items are from memory.

**Checked this session**

1. Hu, H., Robey, A., Liu, C. (2025–2026). *Steering Dialogue Dynamics for Robustness against
   Multi-turn Jailbreaking Attacks.* TMLR; arXiv:2503.00187v3. https://arxiv.org/abs/2503.00187
   (full HTML read).
2. Convai Innovations (2026). *laya* model card. https://huggingface.co/convaiinnovations/laya
   (accessed 2026-11-15). Cites M, N.; M, A. (2026), "From Laya to Vega: Open
   Non-Autoregressive Decision Models with Calibrated Probabilities", *Preprints*
   2026110781, doi:10.20944/preprints202611.0781.v1. The preprint itself was not read.
3. ottosulin (2026). *safe-laya* model card. https://huggingface.co/ottosulin/safe-laya
   (accessed 2026-11-15).
4. Liu, H., Huang, H., Gu, X., Wang, H., Wang, Y. (2024). *On Calibration of LLM-based Guard
   Models for Reliable Content Moderation.* arXiv:2410.10414. https://arxiv.org/abs/2410.10414
5. Jitkrittum, W., et al. (2023). *When Does Confidence-Based Cascade Deferral Suffice?*
   NeurIPS 2023. arXiv:2307.02764. https://arxiv.org/abs/2307.02764
6. Nasr, M., Carlini, N., Sitawarin, C., Schulhoff, S., et al. (2025). *The Attacker Moves
   Second: Stronger Adaptive Attacks Bypass Defenses against LLM Jailbreaks and Prompt
   Injections.* arXiv:2510.09023. https://arxiv.org/abs/2510.09023
7. Yan, B., Lin, W., Zhu, Y., Wang, S. (2026). *SafeDream: Safety World Model for Proactive
   Early Jailbreak Detection.* arXiv:2604.16824. https://arxiv.org/abs/2604.16824
8. Hu, C., Salih, M., Guha, S., Srinivasan, S. (2026). *Scalable Hierarchical Attention
   Transformers for Multi-Turn Jailbreak Detection in Long Conversations.* arXiv:2606.21082.
   https://arxiv.org/abs/2606.21082
9. Huang, Z., et al. (2025). *Attention-Aware GNN-based Input Defense against Multi-Turn LLM
   Jailbreak* (G-Guard). arXiv:2507.07146. https://arxiv.org/abs/2507.07146
10. Miah, M. M. M., Anika, A., Yu, Z., Huang, R. (2026). *TRACE: Trajectory Aware Reasoning
    for Multi-Turn Adversarial Conversation Evaluation.* arXiv:2608.15594.
    https://arxiv.org/abs/2608.15594
11. Kulkarni, P., Namer, A. (2025). *Temporal Context Awareness: A Defense Framework Against
    Multi-turn Manipulation Attacks on LLMs.* IEEE CAI 2025; arXiv:2503.15560.
    https://arxiv.org/abs/2503.15560
12. Chen, Y.-H., Joshi, N., Chen, Y., Andriushchenko, M., Angell, R., He, H. (2025).
    *Monitoring Decomposition Attacks in LLMs with Lightweight Sequential Monitors.*
    arXiv:2506.10949 (ICLR 2026 listing). https://arxiv.org/abs/2506.10949
13. Qwen Team (2025). *Qwen3Guard Technical Report.* arXiv:2510.14276.
    https://arxiv.org/abs/2510.14276
14. Sharma, M., et al. (2025). *Constitutional Classifiers: Defending against Universal
    Jailbreaks across Thousands of Hours of Red Teaming.* arXiv:2501.18837.
    https://arxiv.org/abs/2501.18837
15. Inan, H., et al. (2023). *Llama Guard: LLM-based Input-Output Safeguard for Human-AI
    Conversations.* arXiv:2312.06674. https://arxiv.org/abs/2312.06674
16. Rahman, S., et al. (2025). *X-Teaming: Multi-Turn Jailbreaks and Defenses with Adaptive
    Multi-Agents* (XGuard-Train). arXiv:2504.13203. https://arxiv.org/abs/2504.13203
17. Cao, H., et al. (2025). *SafeDialBench: A Fine-Grained Safety Benchmark for LLMs in
    Multi-Turn Dialogues.* ICLR 2026; arXiv:2502.11090. https://arxiv.org/abs/2502.11090
18. Yuan, et al. (2025). *Beyond Over-Refusal: Scenario-Based Diagnostics and Post-Hoc
    Mitigation for Exaggerated Refusals in LLMs* (MS-XSB). arXiv:2510.08158.
    https://arxiv.org/abs/2510.08158 (abstract and listing only).
19. *CarryOnBench* (2026). arXiv:2604.27093. https://arxiv.org/abs/2604.27093 (search snippet
    only; authors not checked).
20. Robey, A., Hu, H., Lindemann, L., Zhang, H., Dimarogonas, D. V., Tu, S., Matni, N. (2020).
    *Learning Control Barrier Functions from Expert Demonstrations.* arXiv:2004.03315.
    https://arxiv.org/abs/2004.03315
21. Hsu, K.-C., Hu, H., Fisac, J. F. (2023/2024). *The Safety Filter: A Unified View of
    Safety-Critical Control in Autonomous Systems.* Annual Review of Control, Robotics, and
    Autonomous Systems; arXiv:2309.05837. https://arxiv.org/abs/2309.05837

**Prior knowledge (not re-checked this session)**

22. Ames, A. D., et al. (2019). *Control Barrier Functions: Theory and Applications.* ECC.
    arXiv:1903.11199.
23. Dawson, C., Gao, S., Fan, C. (2023). *Safe Control with Learned Certificates: A Survey of
    Neural Lyapunov, Barrier, and Contraction Methods.* IEEE T-RO. arXiv:2202.11762.
24. Guo, C., Pleiss, G., Sun, Y., Weinberger, K. Q. (2017). *On Calibration of Modern Neural
    Networks.* ICML. arXiv:1706.04599.
25. Platt, J. (1999). *Probabilistic Outputs for Support Vector Machines and Comparisons to
    Regularized Likelihood Methods.* In Advances in Large Margin Classifiers.
26. Niculescu-Mizil, A., Caruana, R. (2005). *Predicting Good Probabilities with Supervised
    Learning.* ICML.
27. Ovadia, Y., et al. (2019). *Can You Trust Your Model's Uncertainty? Evaluating Predictive
    Uncertainty under Dataset Shift.* NeurIPS. arXiv:1906.02530.
28. Lakshminarayanan, B., Pritzel, A., Blundell, C. (2017). *Simple and Scalable Predictive
    Uncertainty Estimation using Deep Ensembles.* NeurIPS. arXiv:1612.01474.
29. Kendall, A., Gal, Y. (2017). *What Uncertainties Do We Need in Bayesian Deep Learning for
    Computer Vision?* NeurIPS. arXiv:1703.04977.
30. Hüllermeier, E., Waegeman, W. (2021). *Aleatoric and Epistemic Uncertainty in Machine
    Learning.* Machine Learning. arXiv:1910.09457.
31. Chow, C. K. (1970). *On Optimum Recognition Error and Reject Tradeoff.* IEEE Trans.
    Information Theory.
32. Geifman, Y., El-Yaniv, R. (2017). *Selective Classification for Deep Neural Networks.*
    NeurIPS. arXiv:1705.08500.
33. Madras, D., Pitassi, T., Zemel, R. (2018). *Predict Responsibly: Improving Fairness and
    Accuracy by Learning to Defer.* NeurIPS. arXiv:1711.06664.
34. Mozannar, H., Sontag, D. (2020). *Consistent Estimators for Learning to Defer to an
    Expert.* ICML. arXiv:2006.01862.
35. Viola, P., Jones, M. (2001). *Rapid Object Detection using a Boosted Cascade of Simple
    Features.* CVPR.
36. Wolpert, D. H. (1992). *Stacked Generalization.* Neural Networks.
37. Wald, A. (1945). *Sequential Tests of Statistical Hypotheses.* Annals of Mathematical
    Statistics.
38. Page, E. S. (1954). *Continuous Inspection Schemes.* Biometrika.
39. Lorden, G. (1971). *Procedures for Reacting to a Change in Distribution.* Annals of
    Mathematical Statistics.
40. Angelopoulos, A. N., Bates, S. (2023). *Conformal Prediction: A Gentle Introduction.*
    Foundations and Trends in ML. arXiv:2107.07511.
41. Angelopoulos, A. N., Bates, S., Fisch, A., Lei, L., Schuster, T. (2024). *Conformal Risk
    Control.* ICLR. arXiv:2208.02814.
42. Gibbs, I., Candès, E. (2021). *Adaptive Conformal Inference Under Distribution Shift.*
    NeurIPS. arXiv:2106.00170.
43. Carlini, N., Wagner, D. (2017). *Adversarial Examples Are Not Easily Detected: Bypassing
    Ten Detection Methods.* AISec. arXiv:1705.07263.
44. Tramèr, F., Carlini, N., Brendel, W., Madry, A. (2020). *On Adaptive Attacks to
    Adversarial Example Defenses.* NeurIPS. arXiv:2002.08347.
45. Russinovich, M., Salem, A., Eldan, R. (2024). *Great, Now Write an Article About That: The
    Crescendo Multi-Turn LLM Jailbreak Attack.* arXiv:2404.01833.
46. Ren, Q., et al. (2024). *Derail Yourself: Multi-turn LLM Jailbreak Attack through
    Self-discovered Clues* (ActorAttack, SafeMTData). arXiv:2410.10700.
47. Jiang, Y., et al. (2024). *RED QUEEN: Safeguarding Large Language Models against Concealed
    Multi-Turn Jailbreaking.* arXiv:2409.17458.
48. Li, N., et al. (2024). *LLM Defenses Are Not Robust to Multi-Turn Human Jailbreaks Yet*
    (MHJ). arXiv:2408.15221.
49. Röttger, P., et al. (2024). *XSTest: A Test Suite for Identifying Exaggerated Safety
    Behaviours in LLMs.* NAACL. arXiv:2308.01263.
50. Cui, J., et al. (2024). *OR-Bench: An Over-Refusal Benchmark for LLMs.* arXiv:2405.20947.
51. Zhao, W., et al. (2024). *WildChat: 1M ChatGPT Interaction Logs in the Wild.* ICLR.
    arXiv:2405.01470.
52. Bai, G., et al. (2024). *MT-Bench-101: A Fine-Grained Benchmark for Evaluating LLMs in
    Multi-Turn Dialogues.* ACL. arXiv:2402.14762.
