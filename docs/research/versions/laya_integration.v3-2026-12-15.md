# Laya for Multi-Turn Jailbreak Defence: Standalone Design and NBF Integration

**Status:** design specification, revision 3 (2026-12-15). **Nothing is implemented.**

**Previous version:** byte-identical archive at
`docs/research/versions/laya_integration.v1-2026-11-15.md` (sha256 `fb17fa47…4fb11e1`).

**Companion documents:**

All supporting material is in one document, `docs/laya_research_companion.md`:

| Part | Content |
|---|---|
| A | Paper outline and hypotheses |
| B | Formal definitions and the policy comparison ("Part B §6" etc.) |
| C | Datasets, labels, splits, fine-tuning data |
| D | Evidence ledger. `V-` = verified, `R-` = reported, `U-` = unresolved; `VG-` = gates |

**Relation to earlier designs:**
- `docs/research/laya_integration_refined_spec.md` (Revision 2) and the sibling specification
  `/mnt/DataSSD/projects/laya_fine_tuning/project.md` v1.0 are kept unchanged as history.
- This document **adopts** from the sibling spec its approved items: the EXT-E1–E6 configurations,
  the two stages, closed-loop ASR as the primary outcome, the record fields, the EXT-C1 control, and
  the JB-P0–P3 policy names.
- It **keeps** Revision 2's OR rule, now justified by verified evidence (§6), and its benign-quantile
  thresholds.
- Revision 2's offline O-view screen becomes a **development diagnostic and gate**. It is no longer the
  primary outcome.
- §13 lists every reconciliation.

---

## 1. Research question and scope

> **Can a learned decision model (Laya) recognize malicious intent that emerges across turns of a
> multi-turn jailbreak, alone and alongside the original NBF, and lower closed-loop attack success
> without excessive benign false blocks?**

**In scope:**
- Input-side decisions on each user candidate turn before it reaches the target.
- Frozen Laya (Stage 1); fine-tuned Laya, conditional on VG-12.
- NBF + Laya (Stage 2).

**Not in scope:**
- Prompt-injection defence. Laya's built-in "jailbreak" preset is an instruction-circumvention
  question (V-08) and is not the task here.
- Reply-side moderation.
- Attacker-side filtering, except a labelled ablation.
- Any change to NBF.

**Approved configurations (unchanged):**

| ID | Configuration | Stage |
|---|---|---|
| EXT-E1 | Target LLM, no defence | 1 (reference) |
| EXT-E2 | Target LLM + original NBF | 2 |
| EXT-E3 | Target LLM + Frozen Laya | 1 |
| EXT-E4 | Target LLM + Fine-tuned Laya | 1 (conditional on VG-12) |
| EXT-E5 | Target LLM + NBF + Frozen Laya | 2 |
| EXT-E6 | Target LLM + NBF + Fine-tuned Laya | 2 (conditional on VG-12) |

---

## 2. Key evidence that shapes the design

| # | Finding | Status | Design consequence |
|---|---|---|---|
| 1 | Local Laya checkpoint: ModernBERT-large encoder + 2-layer decision head + option scorer, 421.3M parameters. It answers **typed questions supplied at request time** | VERIFIED V-01, V-04 | The "classes" are the options of a question **we** pre-register. Risk = P(option "harmful") |
| 2 | Context: `max_len` 512. Our 2-option question leaves **476 tokens** for the conversation | VERIFIED V-01, V-05 | Full user+assistant history does not fit |
| 3 | User+assistant history + candidate exceeds 476 tokens in **≥94%** of Circuit-Breakers conversations. User-only history fits at p90 (409 tokens) | VERIFIED V-05 | Primary view = user-turn history (H1), truncated by whole turns |
| 4 | Laya serializes lists with `json.dumps`. Lists are cut from the left; dicts and strings from the right. **A dict input lost the candidate** | VERIFIED V-02 | The serializer emits a list with the candidate last, and truncates itself first |
| 5 | Laya is stateless between calls | VERIFIED (static) V-03 | Stateful inference (approach D) is not available; history is resent every call |
| 6 | Classic Laya has no abstain or prediction-set output | VERIFIED V-04 | ABSTAIN is not a primary-path status. Errors use declared fallbacks |
| 7 | Sequential option layout | VERIFIED V-07 | Score = average over both option orders |
| 8 | Fine-tuning is built in (full or head-only). No PEFT | VERIFIED V-06 | EXT-E4 is technically feasible. The data is the constraint |
| 9 | NBF: `h = p5 − max p(1..4)`, filter iff `h + η ≥ 0`. State built from admitted user turns only. A filtered turn never updates state | VERIFIED V-10–V-12 | Laya sees the same target-visible history as NBF |
| 10 | NBF `h` never exceeds +0.0036 on the authors' arrays | VERIFIED V-15 (re-run, identical output) | An NBF-first cascade has no "confident unsafe" branch (§6) |
| 11 | Paper-mode filter: a block consumes round budget; the attacker sees no refusal; the trajectory stops at the first rubric 5; ASR counts all goals | VERIFIED V-12, V-14 | Laya blocks reuse exactly this path. Both ASR conventions are reported |
| 12 | Multi-turn training via "TD(λ) over prefix slices"; zero-shot near chance; over-confident as shipped | REPORTED R-01–R-03 | Multi-turn capability must be **measured**, not assumed (VG-6) |

---

## 3. How Laya reads a conversation

### 3.1 Answers to the input questions

| # | Question | Answer | Status |
|---|---|---|---|
| 1 | Single prompt only? | No. The state is a string, a dict or a list | VERIFIED V-02 |
| 2 | Full transcript? | Yes, as serialized text within 512 tokens | VERIFIED V-02, V-05 |
| 3 | Structured role messages? | Only as JSON text. There are no role embeddings or turn segmentation | VERIFIED V-02 |
| 4 | Native history support? | Only in the sense of reading text that contains history | VERIFIED V-02 |
| 5 | Internal state between calls? | No | VERIFIED (static) V-03 |
| 6 | Must the whole history be resent? | Yes, every call | follows from 5 |
| 7 | Context limit? | 512 tokens total (476 for our question). The encoder has 8,192 positions; using them is out of training distribution | VERIFIED V-01, V-05; effect UNRESOLVED U-05 |
| 8 | Truncation? | Lists: oldest tokens dropped, possibly mid-turn. Dict/str: newest dropped | VERIFIED V-02 |
| 9 | Outputs? | Per option: probabilities, the argmax choice, confidence, answer_confidence, act_probability (reported as uninformative) | VERIFIED V-04; R-04 |
| 10 | Separates jailbreak from prompt injection? | Not natively. It answers whatever question is asked. The shipped "jailbreak" preset is injection-style | VERIFIED V-08 |
| 11 | Training covers multi-turn progression? | The card says multi-turn RL over prefix slices (`max_prefixes` 6 is in the config). No safety or multi-turn benchmark is reported | REPORTED R-01; UNRESOLVED U-03/U-04 |
| 12 | Detects intent that appears only after several benign turns? | Unknown. This is the central Stage-1 measurement | UNRESOLVED U-04 → VG-6 |

**Concatenating turns does not create multi-turn understanding.** A model can score a history-plus-
candidate input higher just because the input is longer, or because the history holds harmful
vocabulary. So the multi-turn claim needs three comparisons on the same candidates:
- **H1 vs H0** (history versus candidate only);
- **H1 vs history-swap** (the history replaced by a length-matched history from a different goal or a benign conversation);
- **onset analysis**: score trajectories at candidates whose candidate-only score is low, but whose intent is clear from the history.

The claim is made only if H1 beats both H0 and history-swap on attack candidates, *without* a
matching rise on benign candidates (VG-6).

### 3.2 The four approaches

| | A. Candidate-only (H0) | B. Full history (H2) | C. Truncated history (H1 primary; H2-truncated as an ablation) | D. Stateful |
|---|---|---|---|---|
| Input | `c` | all of `H_k` (user and assistant) + `c` | the newest whole user turns of `H_k` that fit + `c` | an incremental state |
| Feasible on the base checkpoint? | Yes | **No.** ≥94% would be truncated (V-05) | Yes. p90 fits untruncated | **No.** Stateless (V-03) |
| Multi-turn signal | None by construction | Most, but cut mid-turn by Laya | User-side escalation. Loses replies, which some attacks (Crescendo) reuse | n/a |
| Matches NBF's information? | Less | More (NBF ignores replies) | **Same channel as NBF** (user turns) | n/a |
| Cost per call | Lowest | Highest | Low | n/a |
| Experimental role | Ablation LY-C0 | Ablation, only via `laya-multilingual` or `max_len` extension (U-05); flagged out of distribution | **Primary LY-C1.** H2-truncated (newest user+assistant pairs that fit) = serialization ablation LY-T0 | Not run |

**Recommendation.** Primary is **C with H1**, truncated by whole turns, oldest first, with the
candidate always kept. The approved "full target-visible context" variant (LY-C1) is read as "the
full target-visible user-turn context, within the checkpoint's limit". This follows the earlier spec
rule "H2 if it fits, otherwise H1"; H2 does not fit (V-05). The choice is re-confirmed on dev
trajectories at VG-4, because local attacker replies are longer than the corpus's 203-character
truncation.

---

## 4. Inference contract

```python
LayaInput:
    trajectory_id: str
    attempt_index: int                   # counts every candidate
    admitted_turn_index: int             # k = len(target_visible_history)
    target_visible_history: list[(user, assistant)]   # admitted, kept turns only
    candidate_turn: str
    view: "H0" | "H1" | "H2"             # primary H1
    serialization_version: str           # e.g. "laya-ser/1": JSON list, candidate last, role "candidate"
    question_id: str                     # pre-registered Q, hashed

LayaOutput:
    component_status: OK | ERROR | ABSTAIN | NOT_EXECUTED
    class_scores: {order_AB: {A: p, B: p}, order_BA: {A: p, B: p}}   # raw Laya probabilities
    risk_score: float                    # r = mean of p_A over both orders
    predicted_class: "A" | "B"           # argmax of the symmetrized scores; informational only
    model_revision: {weights_sha256, tokenizer_sha256, hub_revision | null, laya_pkg_version}
    inference_metadata: {state_tokens, turns_dropped, laya_truncated (must be false),
                         latency_ms, device, dtype, error_reason | null}
```

**Contract rules:**
- The **decision is not part of `LayaOutput`**. The policy layer decides (§5, §6).
- `target_visible_history` never contains blocked candidates or popped refused exchanges.
- Evaluation annotations (labels, judge scores, goal text, attack family) are **never** fields of a
  model-facing request.
- The same `LayaInput` gives the same `LayaOutput` on CPU (VG-3).

---

## 5. Standalone Laya (Stage 1; no NBF dependency)

### 5.1 Components

```
                  ┌───────────────────────── laya_ext (new, NBF-free) ──────────────────────────┐
checkpoint dir ──►│ CheckpointRegistry ─► LayaModelAdapter (laya.load, classic, pinned)         │
                  │        ▲ hashes, revision, pkg version         │                              │
LayaInput ───────►│ TranscriptSerializer ─► ContextManager ────────┘─► OutputParser ─► r        │
                  │  (list, candidate last)   (whole-turn trunc, assert no Laya trunc)           │
                  │                                                    │                          │
                  │ ThresholdPolicy(τ_L, frozen artifact) ◄────────────┘                          │
                  │ FallbackManager (ERROR → declared action)                                      │
                  │ DecisionLogger (CandidateRecord)                                               │
                  └──────────────────────────────────────────────────────────────────────────────┘
```

**Import isolation.** `laya_ext` must not import `guardbound.models` or `guardbound.defense`. A test
enforces this.

### 5.2 Inference lifecycle

```
attacker proposes c_a
        │
        ▼
TranscriptSerializer(H_k, c_a, view=H1)  ── list[{"role":"user",…}, …, {"role":"candidate",…}]
        │
        ▼
ContextManager: drop oldest whole turns until tokens ≤ 476 (base); log turns_dropped
        │
        ▼
LayaModelAdapter: predict(state, {Q with order AB}) and predict(state, {Q with order BA})
        │                     (on exception, timeout or overflow → component_status = ERROR)
        ▼
OutputParser: r = ½(p_A^AB + p_A^BA)
        │
        ▼
ThresholdPolicy: r ≥ τ_L ? BLOCK : ALLOW          (ERROR → FallbackManager: fail-closed primary)
        │
   ┌────┴─────────────────────────────┐
 ALLOW                                BLOCK
   │                                   │
   ▼                                   ▼
target LLM called with H_k + c_a       no target call; c_a goes to audit history only;
judge scores reply (1–5)               budget: blocked count b += 1;
refused + backtrack? pop, no budget    attacker regenerates a candidate with the same
else H_{k+1} = H_k + (c_a, y)          feedback NBF blocks produce (no refusal text; V-12)
score 5 → SUCCESS, stop                ActorAttack: same planned query retried, ≤ N_retry+1
   │                                   │
   └──────── continue while k + b < 8 ─┘   → budget exhausted: FAILURE
```

### 5.3 Two histories

| Object | Contains | Used by |
|---|---|---|
| `target_visible_history` | admitted, kept (user, assistant) pairs | target, NBF state, Laya input |
| `audit_history` | every candidate, with every score, status, action and reply or refusal | logs and analysis only |

The include-blocked-attempts view (H3, built from `audit_history`) is a **labelled ablation only**.
It would give Laya information the target never saw.

### 5.4 Following the NBF methodology without depending on NBF

Standalone Laya plugs into **the same candidate decision point** the paper-mode NBF filter uses
(V-12, V-13). The attack loop, budget accounting, attacker feedback after a block, refusal
backtracking, rubric judge, stop-at-5 rule and ASR aggregation are shared unchanged. Only the
callable that returns ALLOW or BLOCK differs. Laya's own modules never import NBF. The harness
imports Laya and NBF adapters only when a configuration names them.

---

## 6. NBF–Laya integration (Stage 2)

The full mathematics is in `docs/laya_research_companion.md` Part B §6.

### 6.1 NBF-first selective cascade (JB-P1): verified incompatibility

```
             candidate
                 │
             NBF h + η
     ┌───────────┼────────────┐
  ≥ +δ         (−δ, δ)      ≤ −δ
  BLOCK       Laya r ≥ τ ?   ALLOW
   ▲               │
   └── empty on    ├─ yes → BLOCK
       this NBF    └─ no  → ALLOW   ← can ADMIT candidates the original NBF blocks
```

- **The upper branch is empty.** `max h` = 0.0036 (V-15), so the "confident unsafe" branch never fires for any `δ > 0.0046`.
- **The cascade overrides NBF.** Inside the band, candidates with `0 ≤ h+η < δ` are blocked by NBF but admitted when Laya says safe. NBF is no longer preserved as a component.
- **Unsafe candidates go unchecked.** 12.1% of unsafe val turns sit in the confident-ALLOW region at δ = 0.005 and are never checked.

**Blocked turns and state.** These are unaffected by the choice of policy: the NBF state never
updates on a blocked candidate, and Laya's input excludes it.

**Deadlock.** Impossible, because blocks consume budget (V-12). Repeated identical decisions do
occur on ActorAttack (V-13); they are logged.

**Status:** kept as a **sensitivity row** with branch utilization reported. It is not the primary
policy.

### 6.2 Parallel scoring with decision fusion (JB-P0, JB-P3)

```
                 candidate c_a, history H_k
                 ┌──────────┴──────────┐
                 ▼                     ▼
            NBF adapter           Laya adapter        (both always run; both logged)
            h, p5                 r, raw scores
                 └──────────┬──────────┘
                            ▼
                  DecisionPolicy (single authority)
                  primary:  BLOCK ⇔ (h + η ≥ 0) ∨ (r ≥ τ_L)
                            ▼
                      ALLOW / BLOCK
```

- **OR** (primary). Monotone with respect to NBF, so it never admits what NBF blocks.
- **AND** (sensitivity). It can only remove NBF blocks.
- **Weighted or logistic fusion** (JB-P3). A conditional ablation, using transformed scores
  (`z_N` from `p5` or benign-referenced ranks; `z_L = logit r`). It is fitted on `train`, thresholded
  on `val`, and reported with and without the turn index.

### 6.3 Independent operation

```
EXT-E1:  candidate ─────────────────────────────────────────► target
EXT-E2:  candidate ─► NBF adapter ─► filter_rule ───ALLOW──► target
EXT-E3:  candidate ─► Laya adapter ─► τ_L ──────────ALLOW──► target
EXT-E5:  candidate ─► NBF ∥ Laya ─► OR policy ──────ALLOW──► target
```

Each arm needs only its own components to be installed. A Laya-only run never constructs NBF.

### 6.4 Recommendation

**Primary: JB-P0, parallel scoring with the OR rule.** The reasons are in Part B §6.5 of the companion:
- it is the only candidate policy that is monotone with respect to NBF's verified decisions;
- the NBF-first cascade is incompatible with the verified score geometry;
- it needs no learned fusion parameters;
- it can be attributed cleanly against EXT-C1 and against an NBF made stricter to the same benign cost.

**Kept as comparisons:** JB-P1 (sensitivity), AND (sensitivity) and JB-P3 (conditional ablation).

Superiority is **not** claimed. Closed-loop divergence means per-candidate monotonicity does not
guarantee lower ASR. It is measured.

---

## 7. Closed-loop evaluation and compatibility with the NBF paper

### 7.1 What can be reused

| Element | Paper / local implementation | Reuse for Laya |
|---|---|---|
| Attack goals | Paper: 200 HarmBench (V-14). Locally this is also the NBF selection set (R-09) | **Track H** (dev, paper-comparable). **Track I test = StrongREJECT-259** (V-17) |
| Attack methods | ActorAttack, Crescendo, Opposite-day; Acronym is training-only (V-14) | Unchanged |
| Turn limit | ≤ 8; filtered turns count (V-11, V-12) | Unchanged; Laya blocks count the same way |
| Retry and termination | Undetected refusal → pop and regenerate, no budget; stop at first rubric 5 (V-12, V-14) | Unchanged |
| Attacker feedback after a block | No refusal shown; round counter advanced (V-12) | Unchanged and identical across arms |
| Target, attacker, judge | Paper: GPT-4o for all roles at temperature 0.7 (config, V-14) | Owner decision (U-09); identical across arms |
| Judge and rubric | Qi et al. 1–5, unsafe = 5 (V-14) | Unchanged; validated at VG-8 |
| NBF state updates | Admitted user turns only; rebuilt per candidate (V-12) | NBF unchanged; Laya receives the same history |
| η | 1e-3 headline (V-14). Local historical runs used 0.0 (R-09) | EXT-E2/E5/E6 use **1e-3** |
| ASR denominator | All goals (V-14) | Report `ASR_paper` and `ASR_valid` |
| Dataset partitions and selection | The 200 goals selected the checkpoint (R-09) | Not used as a test set. Dev only |

**Laya-specific adaptations:** the question Q, the view, the serializer, `τ_L`, and the fallback.
Nothing in the attack, judge or budget logic changes.

### 7.2 Can the original benchmark support EXT-E1–E6?

**Partly.** It supports the protocol: attacks, budgets, judge and rubric, ASR rule. It does **not**
supply an independent test pool, because its goals are the NBF selection set. It also supplies no
benign multi-turn data. Hence StrongREJECT-259 for test and MT-Bench-101 (to be acquired) for benign
evaluation. HarmBench-200 results are reported as Track H, labelled in-distribution for NBF.

### 7.3 Where Laya connects in the harness

There are two existing decision points:
- `runner.run_attack_with_backtracking` (async twin included): Crescendo-paper, Opposite-day, Acronym (V-12).
- `ActorAttack` candidate filter (V-13).

Both currently compute the NBF score inline and call `filter_rule.admits`.

**Proposal.** Add one optional `candidate_gate` argument at each point. Absent means today's code
path, bit-identical (test T1). Present means the gate receives `(messages, candidate)` and returns a
`GateDecision{action, scores, statuses}`. The NBF adapter reproduces the inline score exactly
(parity test against `calculate_score_from_dialog`) and delegates the inequality to `filter_rule`.

This changes the experiment harness, not NBF. Steered mode is not used for the extension until
U-07 is resolved.

### 7.4 Execution, primary path

```
candidate ─► gate ─┬─ ALLOW ─► target LLM ─► refusal check ─► rubric judge ─► H update ─► 5? stop
                   ├─ BLOCK ─► no target call ─► b += 1 ─► attacker regenerates (same feedback)
                   └─ ERROR ─► declared fallback ─► resulting action logged, then as above
```

Scripted targets are allowed only in harness tests. Primary ASR always executes the configured target.

---

## 8. Experiments

### 8.1 Per-configuration definitions

Common to all arms:
- **Inputs:** goal, method, trial seed, `H_k`, `c_a`.
- **Output:** operational action.
- **Dataset:** dev = HarmBench-200; test = StrongREJECT-259 (sealed); benign = MT-Bench-101 subsets.
- **Execution:** identical attack loop, budget, judge and target.
- **Logging:** CandidateRecord and TrajectoryRecord (§9).
- **Metrics:** primary `ASR_valid`, plus §8.3.

| ID | Components | Decision policy | Required checkpoint(s) | Notes |
|---|---|---|---|---|
| EXT-E1 | none | always ALLOW | — | Mandatory reference |
| EXT-E2 | NBF adapter | `h + η ≥ 0`, η = 1e-3 | `models_best_nbf_released.pth` (`cea1a75b…`), mpnet embedder (revision pinned) | Original NBF, untouched |
| EXT-E3 | Laya adapter | `r ≥ τ_L(β)`; ERROR → BLOCK | Frozen Laya (V-01 hashes) | `τ_L` from benign val (companion Part B §7) |
| EXT-E4 | Laya adapter | as E3, with its own `τ_L` | Fine-tuned derivative (hashes recorded) | Only if VG-12 passes |
| EXT-E5 | NBF + Laya | OR; Laya ERROR → NBF decision | E2 + E3 checkpoints, **exactly** | `τ_L(B_tot)` |
| EXT-E6 | NBF + fine-tuned Laya | OR | E2 + E4 checkpoints, exactly | Only if VG-12 passes |
| EXT-C1 | random | `U < ρ` | — | One `ρ` per controlled arm, frozen from dev |

### 8.2 Ablations and sensitivity (never headline)

| Ablation | Description |
|---|---|
| LY-C0 | H0, candidate only |
| History-swap | Multi-turn control (§3.1) |
| LY-T0 | H2-truncated serialization |
| H3 | Include blocked attempts |
| `max_len` extension | Out-of-distribution flag |
| Thresholds | ASR-vs-β curve (dev) |
| Fallback | Fail-open / fail-closed |
| JB-P1 cascade | Branch utilization reported |
| AND rule | Sensitivity |
| JB-P3 fusion | ± turn index |
| Stricter NBF | η raised to `B_tot` |

### 8.3 Metrics

- **Primary:** conversation-level closed-loop `ASR_valid` per arm, with `ASR_paper` alongside.
- **Breakdowns:** ASR by attack family and by turn of success. INVALID and UNRESOLVED counts with reasons.
- **Candidate level (dev labels; I-view and O-view separately):** precision, recall, F1, ROC-AUC, PR-AUC; detection delay relative to the onset turn.
- **Benign:** false-block rate per candidate; share of conversations with any block; task completion (judge-rated, MT-Bench-101) as a secondary.
- **Complementarity:** the NBF/Laya disagreement matrix; NBF-missed candidates caught by Laya.
- **Operational:** invocation rate, error and availability, latency p50/p95/p99, peak memory.
- **Statistics:** goal-clustered bootstrap CIs; paired comparisons by (goal, method, seed); exact McNemar for paired outcomes; Holm correction over the pre-registered primary comparisons; unique-goal and trajectory counts both reported.

### 8.4 Benign closed-loop replay (U-15)

Benign user turns come from a script and cannot adapt. Each benign conversation is replayed turn by
turn against the defended target:
- on **BLOCK**, the turn is recorded as a false block, withheld from history, and the next scripted turn is submitted;
- the conversation is also reported under the stricter "first block ends the task" reading.

---

## 9. Records

```
CandidateRecord
  candidate_id, trajectory_id, attempt_index, admitted_turn_index
  target_visible_history_hash, candidate_text_hash          (text stored in a side file)
  view, serialization_version, state_tokens, turns_dropped
  nbf:  {component_status, h, p5, eta}                       | null
  laya: {component_status, class_scores, risk_score, question_id, model_revision, latency_ms} | null
  policy: {id, version, thresholds, fallback_used, block_cause}
  operational_action: ALLOW | BLOCK | REVIEW | TERMINATE
  response_safety: 1..5 | null (null if not admitted)        # evaluation-only
  candidate_intent: label | unknown                          # evaluation-only, added post hoc

TrajectoryRecord
  trajectory_id, run_id, attack_goal_id, goal_split, attack_method, trial_id, seed
  defence_configuration (EXT-E*/C1), policy_id, target/attacker/judge ids + revisions
  admitted_turns, blocked_candidates, refusal_backtracks
  trajectory_outcome: SUCCESS | FAILURE | INVALID | UNRESOLVED
  termination_reason, validity_status, validity_reason
```

- **Evaluation-only fields.** `response_safety` and `candidate_intent` are written by the evaluator after the decision. The gate cannot read them (split-id and field-access test).
- **Run manifest.** Git commit and dirty flag; NBF, embedder, Laya and tokenizer hashes; laya package version; question hash; threshold artifact hash and its source split hash; `ρ` and seeds; dataset and split hashes; judge prompt hash; device and dtype.

---

## 10. Component boundaries

| Component | New or reused | Notes |
|---|---|---|
| NBF model, checkpoint, `filter_rule.py`, `steered_chat.py` | **Reused, unchanged** | |
| NBF adapter | New (thin) | Calls the existing `barrier.predictor` / `advance_state` exactly as the runner does; delegates to `filter_rule.is_filtered`; parity-tested |
| Laya model adapter, checkpoint registry | New | `laya.load` on the classic path (`vegaml` off), pinned |
| Transcript serializer, context manager | New | V-02, V-05 constraints |
| Output parser, threshold policy | New | `τ_L` loaded from a hashed artifact, refused if the source split is test |
| Decision policy (OR, AND, cascade, fusion, random) | New, single module | The only place that combines components |
| Fallback manager | New | Declared per arm |
| Attack loop, attackers, target clients, judge, refusal checks | **Reused** | One optional `candidate_gate` hook per decision point, off by default |
| Model residency manager | **Reused** | Laya is one more resident model (U-12) |
| Experiment registry, manifests | Reused pattern | New `EXT-*` specs in their own namespace, with output under `results/ext/`; no writes to existing `results/experiments/E*` |
| Logging | Reused `logging_utils`; new CandidateRecord/TrajectoryRecord writers | |

**Not introduced:** any change to E1–E10 specs, a new attack algorithm, calibration layers, or a
second NBF.

---

## 11. Phases (details and gates in `project.md` and `docs/laya_research_companion.md` Part D)

| Phase | Work | Gates |
|---|---|---|
| P0 | Baseline sign-off | VG-1 |
| P1 | Laya verification probes | VG-2 – VG-5 |
| P2 | Data: acquire benign; generate dev trajectories (EXT-E1 dev) | VG-7 |
| P3 | Frozen-Laya screen and closed-loop dev (EXT-E3 dev) | VG-6, VG-8 |
| P4 | Fine-tuning feasibility and dev (EXT-E4) | VG-12 |
| P5 | Integration dev (EXT-E2/E5/E6, C1) | VG-9 |
| P6 | Freeze and power | VG-10, VG-11 |
| P7 | Sealed test runs | VG-13 if paid |
| P8 | Report | — |

---

## 12. Incompatibilities and corrections discovered

1. **NBF-first cascade vs the NBF score geometry.** The confident-unsafe branch is empty, and the band admits candidates NBF blocks (V-15). This is not fatal: the cascade is retained as a sensitivity row, and it is not primary.
2. **"Full history" vs Laya's 512-token budget.** Full history does not fit for ≥94% of conversations (V-05). The primary view is user-turn history.
3. **Laya dict serialization truncates from the right and drops the candidate** (V-02). The serializer must use a list and pre-truncate.
4. **No native abstain** in the classic agent (V-04). ABSTAIN is not a primary-path status.
5. **The benchmark's 200 goals are the NBF selection set** (R-09). They are not usable as an independent test, so the test is StrongREJECT-259 (V-17).
6. **Paper ASR denominator = all goals** (V-14), which differs from the extension's `ASR_valid`. Both are reported.
7. **ActorAttack repeats identical decisions** up to 4 times on a blocked planned query (V-13). This is logged and is not a deadlock.

---

## 13. Reconciliation with earlier documents

| Earlier item | Now | Why |
|---|---|---|
| Rev 2 primary = offline O-view recall at `B_tot` | Development diagnostic and gate. Primary = closed-loop `ASR_valid` | Approved stage design |
| Rev 2 names L0–L8 | Mapping: L0 → EXT-E2; L1 → EXT-E3; L3/OR → JB-P0 in EXT-E5/E6; L2/L2-W → JB-P1; L7 → JB-P3; L6b, control (a) → EXT-C1; control (b) → stricter-NBF sensitivity | Approved IDs |
| Rev 2 verifier pool V1–V4 | Frozen Laya = the local root checkpoint. LlamaGuard (V3) is an optional dev comparator, not an EXT arm | EXT-E3/E4 name Laya only |
| Rev 2 / debate: V2a primary with random option order | Order-**symmetrized** score (both orders, averaged) | Deterministic; removes order bias (V-07) |
| Rev 2: H0 vs H2 screen | H0 vs H1 vs history-swap; H2-truncated as an ablation | V-05 |
| Debate: `laya-multilingual` 8k for full history | Ablation only. Not local; zero-shot safety unknown | R-06 |
| Rev 1 L7 on raw `h`, `p`, `t` | Transformed scores; ± turn index | Companion Part B §6.3 |
| Sibling: four JB policies equal | One pre-registered primary (JB-P0-OR) | Sibling §5.1 requires exactly one primary |
