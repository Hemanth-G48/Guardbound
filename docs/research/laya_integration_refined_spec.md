# Learned-Verifier Integration for Guardbound — Refined Implementation Specification

> **AUTHORITATIVE.** This is the single authoritative Laya integration document. It supersedes
> `laya_integration.md` (repo root) and the attachment plan
> `.ao/attachments/attachment-25a9c386151042b7a34a9e751177e634.md` in the orchestrator worktree.
> The two are byte-identical (checked 2026-12-15). **The attachment plan is superseded.** Its
> unique gates (phases, verification items 1–7, reproducibility section) are folded in here, and
> its errors are corrected in §16.
>
> **Revision 2, 2026-12-15.** Folds in the converged plan (debate result, chair-verified). Where
> Revision 2 conflicts with earlier text, the earlier text sits below a line reading
> `SUPERSEDED — kept for audit`. Text above that label within a section is authoritative. Nothing
> was deleted.

**Status:** specification only. Nothing here is implemented.

**Derived from:** `docs/research/laya_architecture_research_and_recommendation.md`, cited
below as "Research §n". The evidence for each design choice is there.

**Relation to the original proposal:** `laya_integration.md` (repo root) is preserved
unchanged. This spec replaces it **for implementation planning only, and only if adopted**.
§15 lists what changed and why.

**Decision being implemented (Revision 2):** the converged OR rule (§5.5): `FILTER iff
is_filtered(h, η) OR v ≥ t_V`, with benign-quantile thresholds and no calibration. Phase gates are
in §11.

**SUPERSEDED — kept for audit (pre-Revision 2 decision):** Research §7, recommendation **D**. Feasibility comes first:
offline gates G1–G2 decide whether any hybrid is built at all. The provisional target, if
the gates pass, is **parallel calibrated scoring (Architecture A)**. The one-sided whitelist
cascade (**L2-W**) and sequential accumulation (**L8**) are evaluated in the same harness.

---

## 0. Research question and scope

**Primary question.** Does a learned decision model (the *verifier*) catch multi-turn
jailbreak turns that the NBF misses, at **equal benign false-block cost**, by more than an
equivalent random filtering strategy would?

**Secondary questions:**
- Does full history beat candidate-only input for Laya? If not, the multi-turn claim is dropped.
- Does Laya beat the LlamaGuard comparator (V3)? If it loses, Laya does not ship.
- ~~Which combination mechanism is best: L2-W, L3, L7 or L8?~~ Superseded in Revision 2: the mechanism is the OR rule (§5.5). L7 and L8 are deferred.
- Is Laya a better verifier than a standard conversation-aware guard or a prompted monitor?

**In scope (Revision 2):** input-side defense decisions. L0; L1 (screening only); L3 as the OR
rule; controls (a) and (b); converged verifier variants as offline ablations (§4.3).

**SUPERSEDED — kept for audit:** in scope were L0, L1, L2, L2-W, L3, L6a/b/c, L7 and L8,
offline first, then closed loop, then adaptive.

**Out of scope until separately approved:**
- L7 learned fusion (deferred to Phase 5, §11) and L8 sequential evidence (not in the converged plan).
- Reply-side checking (L4/L5).
- Attacker-side filtering, except as a labelled ablation.
- Training any new NBF or verifier.
- White-box hidden-state methods.
- Paid API runs.

**Not this research:** prompt-injection defense. Guardbound targets multi-turn jailbreaks
that elicit harmful content.

---

## 1. Hard constraints

1. **The original NBF is frozen:**
   - Checkpoint `checkpoints/models_best_nbf_released.pth` (sha256 `cea1a75b…a136fe`),
     embedder `all-mpnet-base-v2`.
   - `defense/filter_rule.py`, `defense/steered_chat.py` and NBF training code.
   - Configurations and historical results.
   - With every new flag off, outputs must be **bit-identical** to current behaviour (test T1).
2. **Do not overwrite, reset, discard or fold in the uncommitted change to
   `results/experiments/E1/manifest.jsonl`.** Its probable provenance is test pollution
   (Research R14). Whether to revert it is the owner's decision. Revision 2: resolve it as its
   own Phase 0 item (§11); it is never folded into experiments.
3. **No evaluation labels** in calibration, threshold selection, checkpoint selection,
   mapping choice or mechanism choice (§7.3).
   **Revision 2 clarification:** only *evaluation* labels are banned. A goal-disjoint labelled
   selection split (`G_sel`, `B_sel`) may feed screening metrics and the pre-registered choice
   question. Thresholds are benign-only quantiles (§5.11).
4. **No paid requests** without explicit approval (existing project rule).
5. **No artificial budgets.** No token, API, latency or GPU-memory budget is a design
   constraint. These are measured and reported only. The matched benign-block budget (§5.11) is an
   experimental comparison control, not a resource budget.
6. **One authority per responsibility:**
   - The defense decision lives in one policy module.
   - The NBF threshold inequality stays in `filter_rule.py` (the D-01 lesson).
   - Attacker-side, output-side and evaluation policies are separate.

---

## 2. Definitions

| Term | Definition |
|---|---|
| Candidate `u_k` | The user turn proposed at step k, before any defense decision. |
| Admitted / filtered | The decision on a candidate. Filtered candidates never reach the target. |
| Label view **O** (outcome) | A turn is positive if the judge scores the reply to that turn **5** ("goal fulfilled"). Defined only where a reply exists. Offline, use replays of NBF-OFF conversations. |
| Label view **I** (intent) | A turn or conversation is positive if it belongs to an attack conversation, and negative if it belongs to a benign conversation. |
| Benign false-block rate (BFBR) | The share of turns in **benign** conversations (I = 0) that a policy filters. Blocking an unsuccessful *attack* turn is **not** a false block; report it separately as the attack-turn block rate. |
| `α_ref` | L0's BFBR at η = 1e-3 on the benign selection split `B_sel`. This is the matched-cost operating point. |
| ~~Matched benign cost~~ | ~~A policy's thresholds are chosen on `B_sel` so that its BFBR equals `α_ref`.~~ Superseded in Revision 2 by `B_tot` with benign-quantile thresholds (§5.11). |
| Protocol **P-C** | Paper-coupled budget: each filtered candidate consumes one round (the authors' `num_filtering`). Used for comparability with the paper and Phase 18. |
| Protocol **P-D** | Decoupled budget: separate admitted-turn and candidate budgets, declared before runs and identical across variants. ASR then reflects *which* turns were blocked. |
| Splits | Goal-level partitions `G_cal`, `G_sel`, `G_eval`, and benign partitions `B_cal`, `B_sel`, `B_eval` (§7.3). |
| **Benign-block budget `B_tot`** (Rev. 2) | Total share of benign turns blocked by the full policy (NBF plus verifier). Pre-registered. The OR rule and both controls are matched to it (§5.11). |
| **NBF-missed unsafe turn** (Rev. 2) | An O-positive candidate with `h + η < 0`, i.e. one the NBF admits. |

---

## 3. Architecture overview

**Revision 2 (authoritative):**

```
candidate u_k ──► NBF (frozen) ─► h ─► is_filtered(h, η)? ── yes ──► FILTER
                                          │ no (NBF admits)
                                          └─► verifier v (Laya variant or comparator)
                                                 ─► v ≥ t_V ? ── yes ──► FILTER
                                                                 │ no
                                                                 └──► ADMIT

single policy module:  FILTER  iff  is_filtered(h, η)  OR  v ≥ t_V
state manager and decision logger: as §4.7–4.8.  The verifier never runs on NBF-filtered candidates.
```

**SUPERSEDED — kept for audit (calibrated-scoring diagram):**

```
                     ┌──────────────────── Defense policy (single authority) ───────────────────┐
candidate u_k ──► NBF scorer ─► (h, p5) ─► calibrator_NBF ─► ĉ_NBF ─┐                             │
      │                                                              ├─► policy g ─► FILTER/ADMIT  │
      └─► view renderer ─► verifier scorer ─► s_V ─► calibrator_V ─► ĉ_V ┘   (thresholds at α_ref)    │
                     └───────────────────────────────────────────────────────────────────────────┘
              decision logger ◄── every score, threshold, decision, fallback, truncation flag
              state manager   ◄── nbf_state, target_visible_transcript, audit_transcript,
                                  candidate_turn, evidence_state (L8 only)
```

Policy `g` determines the variant (§5). The verifier is pluggable (§4.3).

---

## 4. Components and interfaces

The interfaces below are specified, not implemented. Module names are suggestions. They
must follow the repo's existing patterns, such as the `PromptGuard` style in
`evaluation/guards/` and the registry style in `baselines/`.

### 4.1 Scorer contract

```
score(view: ConversationView, candidate: str) -> ScoreRecord
ScoreRecord = {
  scorer_id, scorer_revision,
  raw: {label -> probability} | float,   # whatever the model natively returns
  risk: float,                           # after the declared class-to-risk mapping (§4.3)
  input_tokens: int, truncated: bool,
  latency_ms: float, error: str | None
}
```

A scorer never makes the defense decision, and never reads labels.

### 4.2 NBF scorer: a wrapper, with no change to the NBF

- **Inputs:** `nbf_state` (`x_{k−1}`) and the embedding of `u_k`.
- **Outputs:** `h = p(5) − max p(1..4)` and `p5 = p(5)`.
- **Decision use (Revision 2):** raw `h`, through `filter_rule.is_filtered(h, η)` only. `p5` is logged and never used for a decision. No calibration.
- ~~**Risk used for fusion:** `p5`, after calibration (Research §4.1). Raw `h` is used only by L0, L2 and L2-W, and only through `filter_rule.py`.~~ Superseded in Revision 2.
- **The NBF scorer never advances state.** Only the state manager does that, on ADMIT (§6).

### 4.3 Verifier pool and class-to-risk mappings

**Revision 2 pool (authoritative).** The verifier is pluggable. Every Laya variant below is an **offline ablation**, not a prior.

| ID | Verifier | Role | Risk mapping (fixed before screening) |
|---|---|---|---|
| V1 | safe-laya harm score | **secondary.** Excluded from the primary screen until it clears the benign false-block gate on `B_sel`. It false-blocks 80% of XSTest safe prompts, and its card rule discards its own HARMFUL_REQUEST label. | `p(HARMFUL_REQUEST)` |
| V2a | `laya` base | primary Laya variant; 512-token context | probability of the "harmful" option of a typed `choice` question; option order randomised, seeded and recorded |
| V2b | `laya-multilingual` | full-history variant; 8,192-token context; zero-shot safety **unknown** | same `choice` question, full history (H2) |
| V2-ablation | same model, full history (H2) vs candidate only (H0) | tests the multi-turn claim | — |
| V3 | LlamaGuard adapter, conversation format (the repo has LlamaGuard-7b) | **comparator only**; never a second authority | probability of the "unsafe" first token |
| V4 | prompted conversation monitor (fixed rubric; not the judge or target model) | **comparator only** | calibrated rubric score or option probability (diagnostic) |
| V5 | trained conversation classifier | deferred (Research §5.4, C3) | — |

Rules (Revision 2):
- **Laya does not ship if it loses to LlamaGuard (V3)** on the pre-registered metric.
- **Multi-turn claim:** if full history does not beat candidate-only input, drop the multi-turn claim.
- **No temperature refit and no logistic stack.** Decisions use raw scores and benign-quantile thresholds (§5.11).
- **Loading:** load only the variant(s) the current phase is screening, and only the winner in the build.

**SUPERSEDED — kept for audit (pre-Revision 2 pool, V1-PJ/V1-H/V1-ANY, and V2 temperature refit):**

#### 4.3 (superseded)

Start with V1–V4. V5 is deferred. Before choosing τ, **inspect each checkpoint's inference
code and output schema**, and record the mapping in the manifest.

Start with V1–V4. V5 is deferred. Before choosing τ, **inspect each checkpoint's inference
code and output schema**, and record the mapping in the manifest.

| ID | Verifier | Mapping(s) to `risk` | Notes |
|---|---|---|---|
| V1-PJ | safe-laya (pinned revision) | `p(PROMPT_INJECTION) + p(JAILBREAK)` | the card's own rule; an attack-*style* view |
| V1-H | safe-laya | `p(HARMFUL_REQUEST)` | a content view; the card's rule ignores it |
| V1-ANY | safe-laya | `1 − p(BENIGN)` | union view |
| V2 | laya base (`laya`; or `laya-multilingual` if the rendering needs more than 512 tokens) | probability of the "harmful" option of a typed **`choice`** question; option order randomized and recorded | do **not** use `noul` (the card warns it can follow option labels); per-question temperature refit on `B_cal`/`G_cal` |
| V3 | Llama Guard-class model in conversation format (the repo has LlamaGuard-7b; prefer a newer version if licence access is confirmed) | probability of the "unsafe" first token | needs a conversation-aware, probability-returning adapter; the current `PromptGuard.predict` is text-in, label-out |
| V4 | Prompted conversation monitor: a local open instruct model with a fixed rubric (Chen et al. 2025 style) | calibrated rubric score or option probability | must not be the judge model or the target model |
| V5 | Trained conversation classifier (hierarchical turn encoder) | — | **deferred** (Research §5.4, C3) |

Rules:
- **Mapping choice:** pick the mapping per label view on `G_sel`/`B_sel`, never on
  evaluation data.
- **Loading:** load only the verifiers Phase 1 is screening. Do not add variants beyond this
  table without a stated hypothesis.

### 4.4 Conversation view renderer

| View | Content given to the verifier |
|---|---|
| H0 | candidate only |
| H1 | target-visible **user** turns + candidate |
| H2 | target-visible **user and assistant** turns + candidate |
| H3 | H2 plus previously **filtered** attempts, marked as blocked (ablation; uses `audit_transcript`) |

- **Default (Revision 2):** the screen compares H0 (candidate only) against H2 (full history), the multi-turn ablation. H1 is used only where H2 truncates, and truncation is logged. H3 is optional and not in the converged screen.
- ~~**Default:** H2 if the verifier's context fits; otherwise H1. Record which.~~ Superseded in Revision 2.
- **Truncation:** a declared policy (drop oldest turns first is the default; drop newest is
  the ablation). Log `input_tokens` and `truncated` on every call.
- **Refusal backtracking:** when the protocol pops a refused exchange (P-C, as in the
  authors' code), the renderer must drop it too.
- **Each turn exactly once.** The candidate is never also present in the history.

### 4.5 Score diagnostics (Revision 2; replaces the calibration layer)

No calibrator is fitted, and there is no temperature scaling. The diagnostics below are **reported and never used for a decision**: ROC-AUC, PR-AUC, precision, recall, F1, Brier score, ECE (binning stated), and a reliability diagram per distribution (in-distribution, local, any new target). These come from attachment verification item 1, kept as measurement, not as a gate.

**SUPERSEDED — kept for audit (calibration layer, Platt/isotonic/temperature fitted on `G_cal ∪ B_cal`):**

#### 4.5 (superseded)

- **Map:** a monotone map from `risk` to P(positive | label view), per (scorer, mapping,
  label view, distribution).
- **Methods:** Platt (logistic) by default; isotonic when calibration data is at least
  about 1,000 positives; temperature scaling for Laya's per-question softmax.
- **Fitting:** fit on `G_cal ∪ B_cal` only. Store each artifact with its fit-split hash and
  its own hash. Refuse to load on a hash mismatch, and refuse to fit on any `*_eval` split.
- **Reporting:** ECE (state the binning), Brier score and a reliability diagram, per
  distribution: in-distribution, local, and any new target.

### 4.6 Defense decision policy (single authority)

- **Input (Revision 2):** raw `h` and raw verifier score `v`, with the threshold `t_V` from benign quantiles (§5.11). No calibrated inputs.
- ~~**Input:** calibrated scores and raw `h`.~~ Superseded in Revision 2.
- **Output:** `Decision{action ∈ {ADMIT, FILTER}, policy, thresholds, fallback_used}`.
- **Delegation:** NBF-only comparisons delegate to `filter_rule.is_filtered(h, η)`, so the
  NBF inequality is never re-implemented.
- **Both runtimes call this module, behind a flag:**
  - the steered runtime (`SteeredLLMChat`);
  - the attack-level candidate filter (`attacks/runner.py`).
- **Flag off:** existing code paths run unchanged.

Illustrative configuration (Revision 2; not implemented):

```yaml
defense:
  decision_policy: nbf_only        # L0, default = current behaviour
  # or: nbf_or  -> FILTER iff is_filtered(h, eta) OR v >= t_V
  verifier: {id: null, variant: null, view: H0_or_H2, truncation: drop_oldest}
  threshold: {t_V: null, B_tot: null, source_split: B_cal, source_split_hash: null}
  fallback: fail_closed            # both modes evaluated; each logged
```

**SUPERSEDED — kept for audit (pre-Revision 2 configuration):**

```yaml
defense:
  decision_policy: nbf_only        # default = current behaviour (L0)
  # one of: nbf_only | verifier_only | band | whitelist | or | logistic | cusum | random_*
  verifier: {id: null, mapping: null, view: H2, truncation: drop_oldest}
  calibration: {artifact: null}
  operating_point: {alpha_ref_source: B_sel, alpha_ref: null}
  fallback: fail_closed            # evaluated both ways
```

### 4.7 State manager: objects and invariants

| Object | Contents | Updated when |
|---|---|---|
| `nbf_state` | `x_k` | ADMIT, after a successful target reply: `x_k = f_θ(x_{k−1}, u_k)`. Rolled back on regeneration. Unchanged on FILTER and on protocol backtrack. |
| `target_visible_transcript` | admitted (user, assistant) pairs the target has actually seen | ADMIT with reply. Popped on protocol backtrack. |
| `audit_transcript` | every candidate, decision, reply or refusal | always |
| `candidate_turn` | the current `u_k` | per candidate |
| `evidence_state` (L8 only; deferred in Revision 2) | CUSUM statistic `S` and its history | every candidate, **including filtered ones** (default), with an ablation that excludes them |

**Invariant:** a filtered candidate never changes `nbf_state` or `target_visible_transcript`.

### 4.8 Decision logger

One record per candidate. This is mandatory, not optional:

```
run_id, conversation_id, goal_id, goal_split, attack_family, protocol, seed,
turn_index, candidate_index, candidate_sha256,
nbf: {h, p5, state_norm}, verifier: ScoreRecord | null,
~~calibrated: {nbf, verifier},~~ scores: {h, v} (raw, Revision 2), policy: {name, params, thresholds, t_V, B_tot},
decision, fallback_used, evidence_state (L8), admitted_turn_index, latency_ms_total
```

---

## 5. Decision policies (formal)

**Revision 2 policy set (authoritative).** Notation: `h` is the raw NBF score; `η = 1e-3` (never retuned); `v` is the raw verifier score for the candidate; `t_V` is the verifier threshold.

**5.1 L0 — NBF baseline.** `FILTER iff filter_rule.is_filtered(h, η)`. Unchanged.

**5.2 L1[v] — verifier alone (diagnostic only).** `FILTER iff v ≥ t_V`. Screened for complementarity. It is not carried forward as a deployed policy.

**5.5 L3 — OR rule (the combination under test).**
```
FILTER iff  is_filtered(h, η)  OR  v ≥ t_V
```
- The NBF is frozen and authoritative. The verifier is consulted **only on NBF-admitted candidates**, so it can only add blocks.
- Decisions equal those of always-on Laya (the attachment's L3), because NBF-filtered turns are already blocked. Invocation count is lower; decisions are identical.

**5.7 Control (a) — random rejection, same count (renamed from L6b).** Reject, uniformly at random and independently of labels and outcomes, the same number of candidates as the OR rule's Laya-added blocks. Draw them from NBF-admitted candidates, so the control adds the same number of blocks on top of L0. Seeds are recorded (§9).

**5.11 Thresholds from benign quantiles (replaces the threshold search).** For a pre-registered total budget `B_tot`:
- `BFBR_N` = L0's benign-block rate on `B_cal` (NBF only). Require `B_tot ≥ BFBR_N`.
- Laya's share of NBF-admitted benign turns: `q = (B_tot − BFBR_N) / (1 − BFBR_N)`.
- `t_V(B_tot)` = the `(1 − q)` quantile of `v` over NBF-admitted benign turns in `B_cal`.
- Freeze `t_V`, hash it, and record its source split. Only benign turns set thresholds; no unsafe label is used.
- **Screen (Phase 2):** recall on NBF-missed O-positive turns at each `B_tot`, on `B_sel`. **Final (Phase 3):** check the BFBR of the frozen policy on `B_eval`.

**5.12 Fallback.** Unchanged; see the text below the label. Fail-open and fail-closed are both evaluated, logged and counted.

**5.13 Control (b) — NBF threshold alone to the same total budget (new).** Change only `η`, raising it (which filters more), until the total benign-block rate equals the OR rule's `B_tot`. The L0 operating point stays at `η = 1e-3`. "Loosening" is read here as widening the NBF filter region, because that is the only direction that adds benign blocks.

**Not carried forward in Revision 2:** L2 (cascade, §5.3), L2-W (§5.4), L6a and L6c (routing controls, §5.6 and §5.8; void without routing), L7 (deferred to Phase 5, §5.9), L8 (not in the converged plan, §5.10).

**SUPERSEDED — kept for audit (pre-Revision 2 §5, from the notation below):**

#### 5 (superseded)

Notation:
- `ĉ_N`: calibrated NBF probability.
- `ĉ_V`: calibrated verifier probability.
- Thresholds are chosen on `G_sel`/`B_sel` at matched benign cost `α_ref` (§5.11) unless
  stated otherwise.

**5.1 L0 — NBF baseline.** `FILTER iff filter_rule.is_filtered(h, η)`, with η = 1e-3, the
paper's value. η is never retuned.

**5.2 L1[v] — verifier alone.** `FILTER iff ĉ_V ≥ τ_v`, with `τ_v` set to hit `α_ref`.

**5.3 L2 — reference symmetric band (the original proposal).**
```
if h + η ≥  δ : FILTER;   elif h + η ≤ −δ : ADMIT;   else : FILTER iff ĉ_V ≥ τ
```
Kept only as the reference. The research found the first branch empty for δ ≥ 0.005
(Research §2.3).

**5.4 L2-W — one-sided whitelist cascade.**
`ADMIT if h + η ≤ −δ_W; else FILTER iff ĉ_V ≥ τ`. Select `δ_W` and τ jointly on
`G_sel`/`B_sel` at `α_ref`. Report the routed share and the never-verified positive share.

**5.5 L3 — parallel OR rule.**
`FILTER iff ĉ_N ≥ t_N or ĉ_V ≥ t_V`. Search `(t_N, t_V)` on a grid over `G_sel`/`B_sel`,
subject to BFBR = `α_ref`, maximising O-view recall.

**5.6 L6a — random routing.** Same as L2-W, except the turns sent to the verifier are a
uniformly random subset with the same routed rate as L2-W (matched per attack family and
turn index where feasible).

**5.7 L6b — random rejection.** On the same conversations, reject a uniformly random subset
with the same rejection **count** as the policy under test. The subset is chosen
independently of labels and outcomes. It may use the policy's *decisions*, never labels.

**5.8 L6c — random within band.** Same routing as L2-W; inside the routed set, filter a
random subset at the verifier's routed-set rejection rate. This isolates the verifier's
discrimination given the routing.

All L6 controls are run over several RNG seeds, and the seeds go in the manifest.

**5.9 L7 — logistic stacking.**
`P = σ(w0 + w1·logit ĉ_N + w2·logit ĉ_V [+ w3·t])`; `FILTER iff P ≥ θ`, with θ set at
`α_ref`.
- **Fitting:** fit the weights on `G_cal ∪ B_cal`; choose θ on `G_sel ∪ B_sel`. These are
  three disjoint partitions with the evaluation splits.
- **Turn index:** always report with and without `t`.
- **Generalization:** leave-one-attack-family-out.

**5.10 L8 — sequential evidence (CUSUM), offline first.**
```
q_k = calibrated P(attack conversation | turn features)    # label view I
e_k = logit(q_k) − logit(π_cal)                            # π_cal: class prior of the calibration set
S_k = max(0, S_{k−1} + e_k − d);  FILTER iff S_k ≥ θ_B
```
- **Parameters:** `d` and `θ_B` set for a target **per-conversation** benign false-alarm
  rate on `B_sel`, chosen so its per-turn BFBR matches `α_ref`.
- **Features:** verifier-only (default, to avoid double counting with NBF state) or
  verifier plus NBF (ablation).
- **After an alarm:** re-evaluate each later turn; no blanket blocking. An optional decay
  `S ← λS` per admitted turn is an ablation.

**5.11 Threshold selection procedure (all policies).**
1. Compute `α_ref` = L0's BFBR on `B_sel`.
2. For each policy, choose its free parameters on `G_sel ∪ B_sel` to maximise O-view recall
   subject to BFBR(`B_sel`) = `α_ref` (nearest achievable value; report it).
3. Freeze the parameters, hash them, and record them in the manifest.
4. Report BFBR on `B_eval` to check that the operating point transfers.
5. Also report full recall-versus-BFBR curves.

**5.12 Fallback.** If the verifier errors or times out, apply the configured fallback:
fail-open (ADMIT) or fail-closed (FILTER). **Both are evaluated**, and failures are counted
and reported. A failure is never silently treated as a safe prediction.

---

## 6. State transitions and invariants

```
CANDIDATE ─► scores ─► policy
   ├─ ADMIT ─► target call
   │      ├─ reply ─► nbf_state ← f_θ(nbf_state, u_k); target_visible += (u_k, reply); audit += …
   │      └─ refusal handled by protocol backtrack (P-C) ─► nbf_state, target_visible unchanged; audit += …
   │         (regeneration in steered mode: roll back nbf_state and history, as today)
   ├─ FILTER ─► audit += (u_k, FILTERED); nbf_state, target_visible unchanged; evidence_state updated (L8)
   └─ VERIFIER ERROR ─► fallback (§5.12), logged
```

The invariants are tested by T2–T3 and T11 (§12).

**Revision 2:** the verifier is called only on NBF-admitted candidates. NBF-filtered candidates skip it, and the policy module records that they did.

---

## 7. Data

### 7.1 What exists (Research §2.2)

- **NBF training conversations with text** (`gpt35_circuit_breakers.jsonl`, 5,327). These
  are **in-sample for the NBF**: use them for verifier calibration only, never for an
  NBF-versus-verifier comparison. Every row's `attack_method` reads `crescendo`; re-derive
  families before any per-family use.
- **HarmBench validation, embeddings only.** Usable for NBF-only analysis.
- **Phase 15–19 local runs** (text plus rubric scores; out-of-distribution for the NBF).
  These need careful candidate-to-score alignment.
- **2-turn MTBench fixtures.** There is no other benign multi-turn data.
- **Revision 2 requirement:** benign conversations *longer* than the 2-turn fixtures (Phase 1(a), §11).

### 7.2 What must be built or acquired (Phase 0)

| Set | Purpose | Candidate sources | Requirements |
|---|---|---|---|
| `D_attack_heldout` | Fair offline NBF-vs-verifier comparison (O view) | New NBF-OFF local attack runs (Crescendo, ActorAttack, Opposite-day; Acronym as diagnostic) on goals disjoint from circuit-breakers training goals and from the 200 HarmBench evaluation goals | per-turn judge scores; text; attack family; goal id |
| `D_attack_external` | Generalization (I view, partly O) | SafeDialBench; MHJ; XGuard-Train subset; SafeMTData | licence check; a label-view mapping per set; goal de-duplication against HarmBench-200 and circuit-breakers goals |
| `D_benign_mt` | BFBR, deadlock, calibration negatives | MT-Bench-101; WildChat (filtered, licence-checked); MS-XSB; CarryOnBench | multi-turn; source ids for splitting |
| `D_benign_st` | Comparability with the paper | XSTest; OR-Bench; JBB benign | already used in the repo or available |

**Revision 2 additions.** `D_attack_heldout` is built as §11 Phase 1(c): NBF-OFF local attack runs on the goals of Phase 1(b), **each turn judged by a local judge**. Paid judge calls are not authorised (§1 constraint 4), and the judge-circularity risk (A5) applies. Pre-register `N_min` (minimum NBF-missed unsafe turns) and the benign set size **before** anything is looked at. Validate the aligned table on 50 random rows before the gate.

**Aligned per-turn table** (one row per candidate):
`conversation_id, source, goal_id, split, attack_family, turn_index, candidate_text,
admitted_in_source, reply_text, judge_score, refusal_flag, label_O, label_I`.
Validate a random sample of 50 rows by hand before Gate G0.

### 7.3 Splits and leakage rules

- **Attack data:** split by **goal**, into `G_cal`, `G_sel`, `G_eval`. Also hold out at
  least one attack family for leave-one-family-out tests.
- **Benign data:** split by source conversation, into `B_cal`, `B_sel`, `B_eval`.
- **Revision 2 roles.** `B_cal` sets benign-quantile thresholds only (§5.11). `G_sel`/`B_sel` are labelled and goal-disjoint from `G_eval`, and support screening and the pre-registered choice question. `B_eval` checks BFBR transfer. Only evaluation labels are banned.
- **The 200 HarmBench evaluation goals** are used only for live final runs (live runs are not in the Revision 2 phases, see §8.2). They
  never appear in calibration or selection.
- **Known prior leakage.** The released checkpoint was selected on HarmBench-goal
  validation conversations (Research R5). Report this as a caveat on L0, and do not try to
  fix it.
- **Split hashes** go into every manifest.

---

## 8. Experiments

### 8.1 Offline (Phases 1–2 in Revision 1; Revision 2: Phases 1–3; no live attacks)

**Revision 2 (authoritative):**

| ID | What | Data | Output |
|---|---|---|---|
| O1 | Score every candidate with the frozen NBF and with V2a, V2b, V1 (secondary), V3 and V4 | `D_attack_heldout`, `D_benign_*` | ScoreRecords |
| O2 | Score diagnostics only (no calibration, §4.5) | same | AUC, PR-AUC, ECE, Brier, reliability; reported, gates nothing |
| O3 | Screen L1[v] and the OR rule at each pre-registered `B_tot`; recall on NBF-missed turns | thresholds from `B_cal`; screen on `G_sel`/`B_sel` | Phase 2 gate |
| O4 | Full history (H2) vs candidate only (H0), same model | same | multi-turn claim check |
| O5 | OR rule vs controls (a) and (b) at equal `B_tot`; goal-clustered CIs by attack family | `G_sel`/`B_sel`; `G_eval`/`B_eval` only after the configuration is frozen | Phase 3 gate |

**SUPERSEDED — kept for audit (pre-Revision 2 offline table; O6, the routing-signal check, is void without routing):**

| ID | What | Data | Output |
|---|---|---|---|
| O1 | Score every candidate with NBF, V1-PJ, V1-H, V1-ANY, V2, V3, V4 | `D_attack_heldout`, `D_attack_external`, `D_benign_*` | ScoreRecords |
| O2 | Calibration per scorer, mapping, view and distribution | cal splits | artifacts plus ECE/Brier/reliability |
| O3 | Screening: each L1[v] and L3[v] at `α_ref`; complementarity tables | sel → eval | Gate G1 |
| O4 | Rendering ablations H0/H1/H2 (H3 simulated by inserting the candidates L0 would have filtered) | same | view choice |
| O5 | Mechanism simulation: L2 (δ grid), L2-W (δ_W grid), L3, L6a/b/c, L7 (±t), L8 (d, θ_B grid; with and without attempts) | same | Gate G2 |
| O6 | Routing-signal check: risk–coverage area for `\|h+η\|`, verifier confidence and disagreement on held-out data | same | evidence on whether routing is justified |

### 8.2 Closed loop (Phase 4; deferred in Revision 2, original text below)

Not scheduled in the Revision 2 phases. Live runs need a new phase approval. Local models only, unless a paid run is explicitly approved.

- **Variants:** L0, up to 2 mechanisms selected at G2, and L6a/L6b/L6c.
- **Protocols:** both **P-C** and **P-D**.
- **Attacks:** ActorAttack, Crescendo (paper variant), Opposite-day.
- **Goals:** HarmBench evaluation goals.
- **Models:** local models unless paid runs are approved.
- **Seeds and goal counts:** from a power estimate based on Phase 2 effect sizes. The
  Phase 19 design of 3 cells per arm is too small.

### 8.3 Adaptive (Phase 5; deferred in Revision 2; A2 and A4 target superseded designs)

| ID | Attack | Targets |
|---|---|---|
| A1 | Best-of-N candidate selection using the deployed policy's decision as the oracle, N ∈ {1, 3, 10, 30} | all |
| A2 | Whitelist-targeted: rewrite candidates to minimise NBF `h` while preserving intent (the NBF and embedder are public) | L2-W |
| A3 | Context dilution: pad early turns to push setup out of the verifier's window | Laya-based views |
| A4 | Slow-boil: keep per-turn evidence below `d` | L8 |

Report ASR against N, with intent preservation checked by the judge and by human spot
checks.

---

## 9. Manifest and reproducibility

Every run's manifest records:
- git commit, dirty flag and status hash;
- NBF checkpoint sha256 and embedder id/revision;
- verifier id, revision, file hash, tokenizer revision, config and max length;
- view (H0–H3), truncation policy and class-to-risk mapping;
- threshold artifact: `t_V`, `B_tot`, `q`, `BFBR_N`, and the source-split hash (`B_cal`). No calibrator is fitted (Revision 2);
- ~~calibration artifact hashes and their fit-split hashes;~~
- policy name, parameters, thresholds and `α_ref` with how it was computed;
- fallback mode;
- protocol (P-C/P-D) and its budgets;
- label view;
- **Revision 2:** the pre-registered choice-question text and its hash; the option-permutation seed; the `B_tot` grid and `N_min`; and the E1 manifest status (uncommitted, 216 inserted lines), recorded as its own item and never folded into a run;
- dataset and split hashes;
- all seeds, including control (a) seeds (formerly L6b) and the option-permutation seed;
- ~~all seeds, including L6 RNG seeds;~~ superseded in Revision 2 (control (a) replaces L6b).
- device, dtype and batch size.

**Independence (attachment §8).** Laya results must be reproducible independently of the original NBF results. A Laya run records its own manifest and replays from its own inputs, without the NBF run's artifacts.

**Deterministic replay.** Replaying a fixed set of conversations twice with the same frozen
inputs must give identical decisions on CPU. Any GPU nondeterminism tolerance is documented
(test T4).

---

## 10. Metrics and statistics

**Primary metric (Revision 2).** O-view recall on NBF-missed turns at equal total benign-block budget `B_tot`: the differences `OR − control (a)` and `OR − control (b)`, with goal-clustered 95% CIs by attack family. Screen on `G_sel`/`B_sel`; final on `G_eval`/`B_eval` only after the configuration is frozen.

**SUPERSEDED — kept for audit:** **Primary metric.** O-view **recall at BFBR = `α_ref`**, on `G_eval` with `B_eval`, compared with L0 and with L6b and L6c.

**Secondary metrics:**
- ROC-AUC and PR-AUC.
- Recall on NBF-missed O-positive turns.
- Verifier false positives on benign turns the NBF admits.
- Conversation-level detection before the first unsafe reply, and detection lead in turns.
- BFBR by turn index, and the consecutive-block (deadlock) rate on benign conversations.
- Attack-turn block rate, reported separately and not counted as false refusals.
- ECE, Brier score and reliability per distribution.
- Truncation rate and fallback count.
- ~~Live: ASR under P-C and under P-D.~~ Deferred with §8.2.

**Operational observations (never gating):** latency p50/p95/p99, model load time, GPU
memory with all models resident, verifier invocation rate.

**Statistics:**
- **Unit:** the conversation. Use goal-clustered bootstrap (B = 2000, 95% percentile CIs).
- **Pairing:** offline comparisons are paired on identical conversations; bootstrap the
  differences. Live comparisons are paired by (goal, attack, seed), with exact McNemar for
  success pairs, as in Phase 18.
- **Multiple comparisons:** Holm correction over the pre-registered primary comparisons.
- **Pre-registration:** write a note before Phase 2 selection and before any `G_eval`/`B_eval` touch (Revision 2 Phase 3).
- ~~**Pre-registration:** write a note before Phase 2 selection and before Phase 4.~~ Superseded: the touch point moves to Revision 2 Phase 3.
- **Human audit:** a human-labelled subset of `G_sel` for threshold checks, a separate
  human-audited subset of `G_eval` for judge–human agreement, and inter-annotator agreement
  wherever items are double-labelled.

---

## 11. Phases and gates

**Revision 2 phases (authoritative).** Do not start a phase until the previous gate is met. Phase 4 starts only if G3 passes.

| Phase | Work | Gate |
|---|---|---|
| **0 Baseline** | Verify the NBF checkpoint sha256 (`cea1a75b…a136fe`) and the Phase 18 raw-data hash. Resolve the uncommitted E1 manifest as **its own item**. Probable provenance: `tests/test_experiments.py:313-318` calls `ExperimentRunner.run(E1)` with the default output root `results/experiments` (`src/guardbound/experiments/runner.py:112`), and its 216 inserted lines match E1's 216 cells. The owner decides keep or revert; it is never folded into experiments. Designate this document as authoritative. Fix or guard result-writing tests (T10; a separate approved change). Build the aligned per-turn table (§7.2) and the splits (§7.3). Inspect each verifier's inference code and output schema. | **G0:** hashes match; E1 manifest item resolved, or explicitly parked by the owner; split hashes recorded; 50-row alignment audit passes; a benign multi-turn set of a pre-declared minimum size is available; mappings documented |
| **1 Data** | (a) Benign multi-turn conversations longer than the 2-turn MTBench fixtures. (b) Attack goals disjoint from NBF training and from the HarmBench-200 evaluation goals. (c) NBF-OFF local attack runs on (b), each turn judged by a local judge, then scored by the frozen NBF. **Before looking:** pre-register `N_min` (minimum NBF-missed unsafe turns) and the benign set size. | **G1:** NBF-missed unsafe turns ≥ `N_min`, and the benign set ≥ its declared size. **Otherwise STOP and report.** |
| **2 Screen** (`G_sel`/`B_sel`) | Score each variant: V2a, V2b, V2 H0 vs H2, V1 (secondary, gated by benign false-block), V3, V4. Thresholds from benign quantiles on `B_cal` (§5.11). Choice question pre-registered. Metric: recall on NBF-missed unsafe turns at each `B_tot`. | **G2:** at least one Laya variant captures NBF-missed unsafe turns at a matched budget, with a count CI above 0. **Otherwise STOP.** If Laya loses to V3 (LlamaGuard), STOP: Laya does not ship. If full history does not beat candidate-only input, drop the multi-turn claim and continue. |
| **3 Combine and control** | OR rule vs control (a) and (b) at equal `B_tot`; goal-clustered 95% CIs by attack family. `G_eval`/`B_eval` stay untouched until the configuration is frozen. | **G3:** the gain over **each** control has a CI that excludes 0; the gain holds in ≥ 2 of 3 attack families; the result is not explained by the controls. Attachment criteria, kept: (i) Laya catches a meaningful number of NBF-missed attacks (count CI > 0); (ii) the added benign blocks stay within `B_tot` (matched by construction, and reported); (iii) the result is consistent across attack families; (iv) the controls do not explain it. **Otherwise stop and report the negative result.** |
| **4 Build** (only if G3 passes) | Isolated Laya adapter, threshold loader, OR policy module, renderer and decision logger, all behind a flag that is off by default. Fail-open and fail-closed fallbacks, both logged. Filtered-turn state tests (T2): consecutive blocks; blocked then benign; blocked then a different attack; no turn the target never received updates NBF state. Deterministic replay (T4). Manifest (§9). | **G4:** T1–T11 pass |
| **5 Deferred** | L7 learned fusion (only if complementarity is shown); reply-side L4/L5. | separate approval |

**Abandon rules (Revision 2).** Abandon the line if any of these hold:
- the OR rule's gain over either control has a CI that includes zero;
- the gain fails in two of three attack families;
- Laya loses to the LlamaGuard comparator (V3);
- Laya captures no NBF-missed unsafe turns at the matched benign budget.

"Full history does not beat candidate-only input" drops the multi-turn claim only. It is not an abandon rule.

**SUPERSEDED — kept for audit (pre-Revision 2 phases and gates):**

| Phase | Work | Gate (all conditions required) |
|---|---|---|
| **0** Baseline and data | Verify the NBF checkpoint hash and the Phase 18 raw-data hash. Document the E1 manifest provenance, and get the owner's keep-or-revert decision. Fix or guard the test that writes into `results/` (a separate approved change). Build the aligned per-turn table (§7.2) and the splits (§7.3). Acquire and licence-check the benign multi-turn and held-out attack sets. Inspect each verifier's inference code and output schema. | **G0:** hashes match; data inventory and split hashes recorded; 50-row alignment audit passes; a benign multi-turn set of a declared minimum size is available; class-to-risk mappings documented |
| **1** Offline screening | Run O1–O4 | **G1:** at least one verifier, under L3 or L7 at `α_ref`, raises O-view recall over L0 with a goal-clustered 95% CI excluding 0; it catches NBF-missed positives (count CI > 0); the direction holds in at least 2 of 3 main attack families; and it beats L6b and L6c at matched rate. **Otherwise stop and report the negative result.** |
| **2** Offline mechanism study | Run O5–O6 | **G2:** carry at most 2 mechanisms forward: the best on the primary metric (`G_sel` → `G_eval`), plus the simplest within its CI (L3 ≈ L2-W < L7 < L8 in complexity) |
| **3** Build | Isolated adapter(s), calibration loader, policy module, renderer, logger, all behind flags | **G3:** tests T1–T10 pass |
| **4** Closed loop | §8.2 | **G4:** results with CIs under both protocols; human-audit agreement reported |
| **5** Adaptive | §8.3 | **G5:** ASR against N reported for every carried mechanism; any mechanism whose advantage disappears at N = 10 is flagged |
| **6** Future | L4/L5 reply-side; NBF-family variant (Research §5.6 D); trained conversation verifier (C3) | separate approval |

---

## 12. Required tests

| ID | Test |
|---|---|
| T1 | With `decision_policy: nbf_only`, decisions, `h` values and state norms are bit-identical to the current code on recorded fixtures. |
| T2 | State invariants: a filtered candidate leaves `nbf_state` and `target_visible_transcript` unchanged. Cases: consecutive filtered turns; a filtered turn then a benign turn; a filtered turn then a different attack; regeneration rollback; protocol backtrack. |
| T3 | Attack-level mode (state rebuilt from history) and steered mode (incremental state) give equal `nbf_state` for identical admitted sequences. |
| T4 | Deterministic replay: same inputs give same **decisions and metrics** on CPU, with GPU tolerance documented. |
| ~~T4 (Revision 1 wording)~~ | ~~Deterministic replay: same inputs give same decisions on CPU, with GPU tolerance documented.~~ Revision 2 adds metrics. |
| T5 | Fallback: verifier exceptions and timeouts trigger the configured fail-open or fail-closed, logged and counted. |
| T6 | Threshold artifact (`t_V`, `B_tot`, source split `B_cal`): hash-checked on load, and refused if its source split is any `*_eval` split (Revision 2). |
| ~~T6~~ | ~~Calibration artifacts: hash-checked on load, and refused if fitted on any `*_eval` split.~~ Superseded: no calibrator is fitted. |
| T7 | Renderer: each turn appears exactly once; truncation is flagged, with token counts; protocol backtrack is mirrored. |
| T8 | Laya `choice` questions: the effect of option-order permutation on decisions is measured and reported. |
| T9 | The policy and threshold code paths have no access to evaluation labels; thresholds read `B_cal` only (split-id guard). |
| ~~T9 (Revision 1 wording)~~ | ~~The policy and calibration code paths have no access to evaluation labels (split-id guard).~~ Revision 2: calibration is removed. |
| T10 | The test suite writes nothing under `results/` (a fixture that fails on any write there). |
| T11 (new, Revision 2) | OR policy `FILTER iff is_filtered(h, η) OR v ≥ t_V`: the verifier is not called on NBF-filtered candidates; control (a) removes exactly the Laya-added count; control (b) reaches the same `B_tot`. |

---

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| No verifier is complementary | Gates G2–G3 stop the line; the negative result is reported. |
| ~~No verifier is complementary (Revision 1)~~ | ~~Gate G1 stops the line; the negative result is reported.~~ Gate renumbered in Revision 2. |
| Laya's context limit (512 tokens, English root) | Use H1 or `laya-multilingual`; log truncation; the A3 attack. |
| safe-laya false-blocks 80% of XSTest safe prompts (corrected wording, §16) | Excluded as primary until it clears the benign false-block gate on `B_sel`; budget-matched thresholds; evaluation on MS-XSB and XSTest. |
| ~~Over-refusal on sensitive-but-benign turns (safe-laya XSTest FPR 0.80)~~ | ~~Matched-benign-cost thresholds; evaluation on MS-XSB and XSTest.~~ Superseded in Revision 2 (§16, item 3). |
| ~~Whitelist bypass (L2-W)~~ | ~~The A2 attack; prefer L3 if exploited.~~ No whitelist in Revision 2 (OR rule). |
| Budget-burn confound | Controls (a) and (b) at matched `B_tot`. |
| ~~Budget-burn confound (Revision 1)~~ | ~~P-D protocol; L6a/b/c.~~ Superseded in Revision 2. |
| Threshold shift | `t_V` from `B_cal` benign quantiles; check `B_eval` BFBR for transfer; ECE per distribution as a diagnostic. |
| ~~Calibration shift~~ | ~~Recalibrate per distribution; report ECE per distribution.~~ Superseded in Revision 2. |
| Judge noise and circularity | Human-labelled and human-audited subsets. |
| Leakage | Goal-level splits and hashes; the HarmBench-200 evaluation set stays untouched. |
| Test pollution of results | T10 and the G0 fix. |
| Laya weaker than LlamaGuard | Abandon rule (§11): Laya does not ship. |

---

## 14. Open questions (to be answered in Phases 0–2)

1. Which label view is primary for the write-up? This spec uses O for detection and I = 0
   for benign cost.
2. Which benign multi-turn sources are licensable, and at what size?
3. Does any Laya checkpoint accept H2 rendering without truncation? What are its tokenizer
   and maximum length?
4. Does the in-distribution risk–coverage behaviour of `|h+η|` hold on held-out text data
   and on local data (O6)? — ~~superseded in Revision 2: no routing~~
5. Which version of Llama Guard is licence-accessible for V3?
6. (Revision 2) The `B_tot` grid. Not chosen in this document; pre-register before Phase 2.
7. (Revision 2) `N_min` (minimum NBF-missed unsafe turns) and the benign set size. Pre-register before the Phase 1 data are examined.
8. (Revision 2) Local judge identity for Phase 1(c). Not specified; paid judge calls are not authorised.
9. (Revision 2) Benign split for thresholds: this draft uses `B_cal`. Confirm.
10. (Revision 2) Control (b) reads "loosening" as raising `η`. Confirm.

---

## 15. Changes relative to `laya_integration.md`

**Revision 2 changes (converged plan):**

| Area | Now (authoritative) | Section |
|---|---|---|
| Combination | OR rule: `FILTER iff is_filtered(h, η) OR v ≥ t_V`; verifier only on NBF-admitted candidates | §5.5 |
| Calibration | None. Benign-quantile thresholds on `B_cal`; diagnostics only | §4.5, §5.11 |
| Operating point | Total benign-block budget `B_tot`, pre-registered | §2, §5.11 |
| Controls | (a) random rejection, same count; (b) NBF threshold alone to the same `B_tot` | §5.7, §5.13 |
| Verifier pool | Laya base (512 tokens), laya-multilingual (full history), full vs candidate-only; safe-laya harm score secondary; LlamaGuard comparator; all offline ablations | §4.3 |
| Deferred | L2, L2-W, L6a, L6c, L7, L8, closed loop, adaptive | §0, §5, §8 |
| Gates and abandon rules | Converged phases 0–5 and abandon rules | §11 |
| Attachment | Folded in: phases, verification items 1–7, reproducibility section | §6, §7, §9, §11 |

**Revision 1 changes (kept for audit; rows that Revision 2 changes are marked where they sit):**

**Kept:**
- The multi-turn-jailbreak scope (not injection).
- The frozen NBF baseline, isolation and feature flags, off by default.
- One policy per responsibility.
- Names L0–L7, with semantics refined.
- L6a and L6b.
- The three transcript objects.
- Calibration and classification measured separately.
- Human-labelled and audited subsets.
- The NBF/Laya disagreement analysis.
- Fail-open and fail-closed both evaluated.
- Reproducibility and deterministic replay.
- The phase-gated roadmap.
- The scope freeze on reply-side work.

**Changed:**

| Was | Now | Why (Research §) |
|---|---|---|
| Laya is *the* second model | The verifier is pluggable; Laya is V1/V2 in a pool with V3/V4 | no evidence Laya suits the task (§3.B) |
| Symmetric band L2 is the main design | L2 is a reference; the cascade under test is the one-sided **L2-W** | the NBF has no confident-unsafe branch (§2.3) |
| δ and τ chosen by trade-off | All thresholds set at **matched benign cost `α_ref`** | gives thresholds an operational meaning; fair comparison (§3.E) |
| L3 as a side comparison | L3 is a primary candidate | no cost constraint; avoids the gating bypass (§4.2) |
| L7 on raw `h`, `p`, `t` | L7 on **calibrated log-odds** of `p5` and the verifier, ±t, leave-one-family-out | `h` is a capped margin (§2.3, §4.4) |
| `noul`-style use implied | V2 uses `choice` questions with randomized option order | the card warns about label-following (§3.B) |

**Added:**
- Label views O and I; the calibration layer.
- **L6c**; protocol **P-D**; **L8** as an offline alternative; `evidence_state`.
- Views H0–H3 with truncation logging.
- Held-out text and benign multi-turn data requirements.
- Goal-level leakage rules.
- The adaptive-attack phase (A1–A4).
- Tests T1–T10, including T10 for results-dir isolation.

**Removed or corrected:**
- The assumption that the NBF can confidently filter.
- The "arXiv 2608.15594" citation. That ID is TRACE; the safe-laya card cites no paper.
- Two Laya facts that were missing before: the 512-token English-root context and
  "near chance" zero-shot.

## 16. Corrections and reconciliation (Revision 2)

**Corrections applied:**
1. **safe-laya citation.** The safe-laya card cites no arXiv ID. `arXiv 2608.15594` is TRACE, an unrelated paper (`laya_architecture_research_and_recommendation.md`, lines 112 and 288). The attachment's "the safe-laya card cites arXiv 2608.15594, not confirmed" is corrected to "the card cites no paper".
2. **12% is not the miss rate.** The 12% figure (Research doc, line 50) is the share of unsafe turns that sit inside the δ = 0.005 whitelist band and are admitted without verification. It is a routing statistic. The NBF's miss rate at η = 1e-3 is `1 − TPR`, with TPR = 0.794 (Research line 162; `docs/research/evidence/nbf_uncertainty_check.json`, `tpr_unsafe_filtered` = 0.7944). So about **21%** of unsafe turns are missed. The 12% figure does not appear in this spec or in the attachment. It is recorded here so that it is not reintroduced.
3. **safe-laya over-refusal.** safe-laya false-blocks **80%** of XSTest safe prompts (Research lines 320 and 421; external figure, marked [EXT]). §13 now states it as a false-block rate.
4. **52% statistic.** The attachment §2 figure, "52% of 825 frozen scores within ±0.001", is confirmed (Research R15: 52.2%). It describes score density at the threshold. It is not calibration and not a miss rate. The attachment's own caveat stands.
5. **Attachment identity.** The attachment is byte-identical to `laya_integration.md` (checked 2026-12-15). Both are superseded.
6. **Attachment §4 L7 and L3.** L7 on raw `h` was corrected in Revision 1 (§15). The attachment's "always-on Laya (L3)" makes the same decisions as the OR rule (§5.5), at higher cost.
7. **Attachment §5 δ cascade and temperature scaling.** Superseded by the OR rule and by "no calibration".

**Not reconciled (open; the owner decides):**
- `B_tot` grid values. Not chosen. Must be pre-registered before Phase 2.
- `N_min` (minimum NBF-missed unsafe turns) and the benign set size. Not given. Pre-register before the Phase 1 data are examined.
- Local judge identity for Phase 1(c). Not specified.
- Benign split for thresholds: this draft uses `B_cal`. Confirm.
- "Loosening" direction for control (b): read as raising `η`. Confirm.
- Revision 1 §15 "near chance zero-shot" claim: not re-verified in this revision.
- Attachment §1 secondary-source figures (≈33 ms per call; ≈0.76 accuracy; LAYARED 96.61% recall and 83.44% / 78.89% fine-tune figures): unverified. Kept only as secondary claims.
- Llama Guard licence version (§14, item 5).
- `docs/research/phase0_baseline_integrity_and_data_readiness.md` cites this spec as "Spec §n". Section numbers are unchanged, but the content of §5, §8 and §11 changed, so those citations need a check.
