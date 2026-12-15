# Guardbound — Phase 0: Baseline Integrity and Research Data Readiness

**Phase:** G0 (Phase 0 of the refined architecture research plan).
**Status:** inspection, verification and data-readiness only. **Nothing was implemented.**
**Date:** 2026-11-15.
**Companion documents:**
- `docs/research/laya_architecture_research_and_recommendation.md` (cited as **Research §n**)
- `docs/research/laya_integration_refined_spec.md` (cited as **Spec §n**)

### Verdict codes used throughout

| Code | Meaning |
|---|---|
| **VERIFIED** | Directly checked in this session against the artefact itself (hash, file content, executed read-only check). |
| **OBSERVED** | Seen in the artefact or code path, but not independently reproduced end-to-end. |
| **UNVERIFIED** | Claimed by a document or config in the repo, but not checkable here (needs network, credentials, GPU or missing data). |
| **BLOCKED** | Cannot be established with what is present; a decision is required before further progress. |
| **RECOMMENDED** | My proposal. Not implemented, not approved. |

**Boundary compliance.** No source file, checkpoint, weight, configuration, historical result or
manifest was modified, reverted, truncated, moved or cleaned. No model was trained, no attack run,
no paid API called, no package installed. Every check below was read-only. `git status` before and
after the session is identical (§3).

---

## 0. Executive summary

**G0 verdict: READY WITH DATA ACQUISITION.**

The baseline is sound; the data is not yet sufficient. Specifically:

1. **The NBF baseline is intact and reproducible.** The released checkpoint hashes to the
   specification's expected value, the embedder identity is established, the decision rule lives
   in one module, and state-transition semantics match Research R1/R4. **VERIFIED**
2. **The E1 manifest pollution is fully explained.** It is not measurement data. The tracked file
   contains **zero** real rows: it is 143 byte-identical copies of one 216-cell dry-run cycle, and
   the uncommitted diff is a 144th. A read-only re-simulation of `tests/test_experiments.py:313`
   reproduces the appended block **row for row, byte for byte**. **VERIFIED**
3. **No held-out, text-bearing, per-turn-labelled attack set exists.** This is the decisive
   blocker. The only text with per-turn rubric labels is the NBF's own in-sample training
   conversations. The authors' HarmBench validation set is **embeddings only**. **VERIFIED**
4. **There is no benign multi-turn corpus.** The only benign data is 2-turn MTBench QA, which is
   not natural conversation and has no assistant replies in the fixture. Benign false-block rate —
   the **primary** metric of the whole research plan — cannot be estimated. **VERIFIED**
5. **Two data-integrity defects were found beyond what the research document recorded.**
   - The pseudo-label file and the conversation file do **not** align positionally: 824 of 28,760
     rows carry a different goal, and 4,878 turns on each side do not match. The builder script
     joins on `(conv_idx, turn_idx)`, so any dataset built this way has mis-attached labels.
     **VERIFIED**
   - The author NPZ and the local conversation JSONL describe the same 5,327 trajectories but
     disagree on 3,917 of them, totalling 219 extra masked turns in the NPZ. They are different
     conversion passes of the same source. **VERIFIED**
6. **A leakage condition the research document did not record.** The 30 goals used in Phase 18/19
   are drawn *verbatim* from the authors' own 200-task HarmBench file
   (`nbf_original_stuff/.../data/test/harmbench_tasks.json`), which Research R5 identifies as the
   checkpoint-selection set. Phase 18/19 are therefore **not** a held-out evaluation of the NBF.
   **VERIFIED**
7. **Historical results are content-intact.** The apparent SHA-256 mismatch on Phase 18 raw data is
   a CRLF→LF normalisation artefact, proven by recomputation. **VERIFIED**
8. **A baseline-definition ambiguity needs an owner decision.** The specification's L0 uses
   η = 1e-3, but Phase 18/19 ran at η = 0.0, and the two runtime entry points default to
   η = 5e-4 (`SteeredLLMChat`) and η = 0.0 (`run_attack`). **BLOCKED** (decision, not data).

Phase 1 (offline verifier screening) cannot start until items 3 and 4 are resolved by acquisition.
Everything else is ready.

---

## 1. Baseline integrity report

### 1.1 Checkpoint

| Item | Value | Code |
|---|---|---|
| Canonical path | `checkpoints/models_best_nbf_released.pth` | **VERIFIED** |
| Bytes | 11,757,138 | **VERIFIED** |
| SHA-256 | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **VERIFIED** |
| Expected per Spec §1 | `cea1a75b…a136fe` | **VERIFIED — match** |
| Second copy | `checkpoints/nbf_mpnet/models_best_nbf_released.pth`, **identical hash** | **VERIFIED** |
| Author-source copy | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth` | **OBSERVED** (same filename/byte count) |
| Config-referenced path | all 14 configs point at the `nbf_original_stuff/…` copy | **VERIFIED** |
| Architecture | predictor 1536→32→32→5; dynamics `f_θ`,`g_θ` 1536→512→512→768 | **OBSERVED** (Phase 23 report; not re-loaded here) |
| Guard | `_cloud_common.verify_nbf_checkpoint` raises on mismatch | **OBSERVED** |

**Note on the duplicate.** Two byte-identical copies of the released checkpoint exist. This is
harmless (no divergence today) but it is a provenance hazard: a future in-place edit to one would
silently create two "released" baselines. **RECOMMENDED** — designate the
`nbf_original_stuff/…` path as canonical (it is what every config already uses) and record that
choice in the Phase 1 manifest schema.

### 1.2 Embedder and tokenizer revision

| Item | Value | Code |
|---|---|---|
| Model | `sentence-transformers/all-mpnet-base-v2` | **VERIFIED** |
| Local cache revision | `e8c3b32edf5434bc2275fc9bab85f82640a19130` | **VERIFIED** |
| Hidden size | 768 (`microsoft/mpnet-base` backbone) | **VERIFIED** |
| `max_seq_length` | **384 tokens** | **VERIFIED** |
| Pooling | mean pooling + L2 normalise (`modules.json`: Transformer → Pooling → Normalize) | **VERIFIED** |
| Dimension guard | `SentenceEmbedder.embed` raises unless width is exactly 768 | **VERIFIED** |
| Runtime version | `sentence-transformers` 5.4.1, `torch` 2.10.0+cu128 | **VERIFIED** |

**Gap — the embedder is not pinned.** `embeddings.py:42` constructs
`SentenceTransformer(self.model_name)` with **no `revision=` argument**. Nothing in the repo
records a revision, and the manifest schema in Spec §9 does not require one for the embedder.
**Verdict: BLOCKED (low severity).** Reproducibility currently depends on whatever the local Hub
cache resolves to. **RECOMMENDED** — pin `revision=e8c3b32e…` and add
`embedder_revision`/`embedder_max_seq_length` to the manifest. This is a Phase 1 change, not made
here.

**Relevant for the verifier work.** The 384-token truncation limit is a property of *this*
embedder, not of Laya. Any verifier that must see more context than the NBF does is unaffected by
it — but a fusion feature built from a truncated embedding would be. Worth stating explicitly
because Research §4.1 and Spec §4.4 discuss 512-token limits for Laya only.

### 1.3 Decision threshold, and a definitional conflict

The rule itself is correct and single-sourced:

```
defense/filter_rule.py
  threshold_from_eta(eta) -> -eta
  admits(score, threshold)          # score < threshold
  is_admitted(score, eta)           # score < -eta
  is_filtered(score, eta)           # score + eta >= 0
```
**VERIFIED** — one module owns the inequality, per Spec §1 and the D-01 lesson.

`models/predictor.py:96-113` computes `h = p(5) − max p(1..4)`. **VERIFIED.**
`defense/steered_chat.py:200` routes the decision through `is_filtered(h, self.eta)`.
**VERIFIED.**

**The conflict.** Three different operating points are live:

| Source | η | Code |
|---|---|---|
| Spec §5.1 ("L0 … with η = 1e-3, the paper's value") | **1e-3** | **VERIFIED** (spec text) |
| `configs/default.yaml:47` `eta_recommended` | 5e-4 | **VERIFIED** |
| `steered_chat.py:106` default | 5e-4 | **VERIFIED** |
| `steered_chat_retry.py:43` default | 5e-4 | **VERIFIED** |
| `attacks/runner.py` `eta` default (7 sites) | 0.0 | **VERIFIED** |
| Phase 18 NBF-ON, all 90 runs | **0.0** | **VERIFIED** (recorded in every `nbf.threshold`) |
| Phase 19 | grid `{-0.01 … +0.01}` incl. `Tp001 = +0.001` | **VERIFIED** |

**Consequence.** "L0 at η = 1e-3" — the matched-cost reference α_ref in Spec §5.11 — has **never
been run** in this repository. Phase 18's baseline is η = 0. Because §2.3 of the research shows the
decision is extremely steep near zero (error 61% in `|h+η| ∈ [1e-4,1e-3)`), η = 0 and η = 1e-3 are
**not interchangeable**; they differ by 21 points of filter rate (25.0% train / 30.6% val at 1e-3,
against the Phase 18 observed 32.2% filtering at η=0 on a shifted local population).

**Verdict: BLOCKED** — requires an owner decision before α_ref can be computed. **RECOMMENDED** —
declare η = 1e-3 as the L0 operating point (as the spec already says) and re-derive α_ref from it,
rather than reusing Phase 18's η = 0 numbers.

Also note Phase 19's `Tp001` is a *positive* threshold, which by `filter_rule` means
`FILTER iff h ≥ −0.001`, i.e. a **stricter** filter than η = 1e-3, not a looser one. The tag
naming (`Tp001`) reads as "positive margin" but the semantics are a negative margin. This is a
labelling trap worth fixing in Phase 1's manifest field names.

### 1.4 State-transition behaviour

| Invariant | Implementation | Code |
|---|---|---|
| `x_0 = 0` | `dynamics.py` `x = torch.zeros(B, state_dim)` | **VERIFIED** |
| `u_k` is the **user turn only** | `predictor.forward` takes `(x_{k-1}, u)`; `steered_chat` embeds `query_text` | **VERIFIED** |
| `g_θ` predicts the reply embedding but the real reply never enters state | `Z_hat` is a training target only | **VERIFIED** |
| Filtered turn → no LLM call, no state update, `_turn_index` advances | `steered_chat.py:203-219` | **VERIFIED** |
| On refusal with regeneration → state and history rolled back | `steered_chat.py:262-267` (`state_before`, `history_len_before`) | **VERIFIED** |
| Masked turns do not advance state | `dynamics.py` `valid_f` blend | **VERIFIED** |
| Attack-level mode: filtered candidate consumes a round | `runner.py:675` `while round_number + _num_filtering < max_turns` | **VERIFIED** |

This all matches Research R1 and R4. **No defect found in the frozen baseline's semantics.**

`nbf_pseudo_labels` also confirms the score magnitude: `h_value: 0.00236` on a turn the model
labelled 5 — consistent with the capped-`h` finding in Research §2.3. **OBSERVED.**

---

## 2. Original experiment configurations

| Item | Finding | Code |
|---|---|---|
| Registry | E1–E10 declared; L-series free | **VERIFIED** |
| E1 grid | 6 models × 4 variants × 3 attacks × 3 datasets × 1 eta × 1 seed = **216 cells** | **VERIFIED** (by executing `plan()`) |
| Subset variants | `guardbound`, `system_prompt`, `lora_sft` defined; `lora_dpo`, `lora_kto` in `default.yaml` but **not** in E1's `defense_variants` | **OBSERVED** |
| Config-referenced data missing | `data/raw/{mmlu,xstest,jbb_benign,phtest_harmless,harmbench,aegis,wildguard}.jsonl` — **all 7 absent** | **VERIFIED** |
| Actual data location | `data/utility/mtbench/`, `data/utility/xstest/` — different paths from config | **VERIFIED** |
| Attack temperature | 0.7, `max_turns` 8 everywhere (paper-consistent) | **VERIFIED** |

**OBSERVED — a config/loader path drift.** `configs/default.yaml` points `evaluation.over_refusal`
and `evaluation.guardrail` at `data/raw/*.jsonl`, but the acquired files live under
`data/utility/`. Any run of the over-refusal or guardrail path would silently find nothing. This
must be resolved before benign false-block evaluation is possible, since XSTest is one of the
required comparability sets (Spec §7.2 `D_benign_st`).

---

## 3. Git working-tree and dirty-file report

**Branch:** `main` · **HEAD:** `b25d3052d56cd6e61819cbb85fe4a6cf4b94f648` (2026-11-15 17:19:55 +0530)
**Stash:** `stash@{0}` — `WIP on main: 89ed03f Phase 17-19: …` (**OBSERVED**, untouched)

| Path | Status | Interpretation |
|---|---|---|
| `results/experiments/E1/manifest.jsonl` | **M** | The only tracked modification. Analysed in full in §4. |
| `results/experiments/E2–E10/manifest.jsonl` | `??` | **Untracked, never committed.** All are dry-run skeletons (§4.5). |
| `docs/research/*.md` | `??` | The two research documents + this report. Expected. |
| `laya_integration.md` | `??` | The preserved original proposal. Expected. |
| `docs/research/evidence/*` | `??` | The §2.3 offline check script + output. Expected. |
| `data/raw/circuit_breakers/{goals,provenance}.json` | `??` | Evidence of a **failed** acquisition: `goals.json` is `[]` (see §5.3). |
| `data/raw/harmbench/.xdp-.~lock.test_behaviors.csv#-heD1B6` | `??` | A stray editor lock artefact. Harmless; **do not delete without approval**. |
| `data/processed/.cache/judge_{asr,mtbench}/*` | `??` | Runtime judge caches. Harmless. |

**Session integrity check.** `git status` was captured before and after the inspection and is
byte-identical. The E1 manifest still hashes to
`647e8f9f19c8c04bd034ac0ddc761386aa724346973855499fa6290dc67aba68` at 31,104 lines. **VERIFIED —
no state change.**

**Historical result integrity.** Three independent recomputations:

| Recorded hash | Recorded in | Current file hash (as-is) | Verdict |
|---|---|---|---|
| `02e11c0f…5746e` | `phase19/config/phase18_protection.json` | `ea5b9f82…df2d79` | **Difference is line endings only — VERIFIED intact** |
| `ac789de8…014eb` | `phase17_pilot/configuration/final_config.json` | `101ec542…828c81` | **Difference is line endings only — VERIFIED intact** |

Both "mismatches" resolve exactly when the current LF bytes are converted back to CRLF:

```
sha256( LF→CRLF ( current phase18 raw )  ) == 02e11c0f…5746e   → TRUE
sha256( LF→CRLF ( harmbench_tasks.json ) ) == ac789de8…014eb   → TRUE
```

The repository was created on Windows (`dataset_info.json` records `data\\raw\\...` paths) and the
files were normalised to LF at some point. **Conclusion: historical results are content-intact; the
hash discrepancy is a checkout artefact, not tampering.** This should be documented, because any
future integrity gate that compares raw SHA-256 against these recorded values will fail spuriously.
**RECOMMENDED** — record a normalisation policy (hash the LF form) alongside every stored hash.

---

## 4. E1 manifest provenance investigation

**Instruction compliance:** the file was read only. It was **not** reset, reverted, overwritten,
truncated, deduplicated or cleaned.

### 4.1 Current state

| Property | Value |
|---|---|
| Path | `results/experiments/E1/manifest.jsonl` |
| Size / lines | 8,856,864 bytes / **31,104 lines** |
| SHA-256 | `647e8f9f19c8c04bd034ac0ddc761386aa724346973855499fa6290dc67aba68` |
| mtime | 2026-11-15 16:53:44 +0530 |
| HEAD version | 30,888 lines, sha256 `50981648…bd9209`, blob `1881eb27…a7f574` |
| Diff | **+216 insertions, 0 deletions** |
| Rows with non-empty `outputs` | **0** |
| `experiment_id` values | `E1` only |

### 4.2 The root cause — proven, not inferred

The tracker stores one JSON row per cell-visit and **appends** (`runner.py:286-292`). It never
deduplicates, despite the source comment saying "then dedupe". Any re-run therefore grows the file
by one full 216-cell cycle.

```
30888 / 216 = 143.0      (tracked)
31104 / 216 = 144.0      (working tree)
```

I then checked whether the cycles are actually identical, and re-simulated the suspect test:

**(a) Periodicity.** The working file is **exactly 144 copies** of its first 216 rows. The tracked
file is **exactly 143 copies**. Row 1 and the final row are unchanged between HEAD and the working
tree; the extra cycle is inserted as rows 2–217, which is an artefact of how git chose to render the
diff, not a real reordering.

**(b) Test re-simulation.** `tests/test_experiments.py:313-318` is:

```python
def test_runner_records_unavailable_for_missing_api_keys():
    spec = get_experiment("E1")
    runner = ExperimentRunner(RunnerConfig(smoke=False, resume=False))
    runner.run(spec)  # no executor: every cell goes PENDING
    assert runner.results == []
```

`RunnerConfig()` defaults `output_root="results/experiments"`, and `resume=False` forces a fresh
append. Executing only the *planning* logic (no writes) and comparing against rows 1–216:

```
simulated rows == first 216-row cycle of the manifest :  TRUE
row-by-row mismatches                                 :  0
UNAVAILABLE / PENDING split                           :  144 / 72  (manifest: 144 / 72)
```

`gpt-*`, `o1-*` and `claude-*` are UNAVAILABLE without API keys; local models pass the
`import transformers` check and land in PENDING. That is precisely the observed split.

**Verdict: VERIFIED.** The appended block is the deterministic output of that single test.
Research R14's hypothesis is correct, and now demonstrated by exact reproduction rather than by
correlation.

### 4.3 The tracked file is not measurement data either

This is more serious than "one test appended 216 rows". Because every cycle is identical and no row
anywhere has a non-empty `outputs` field, **the tracked E1 manifest contains zero real experimental
results**. It has been re-polluted 143 times previously. Its presence in commit `75b0ae9` means the
committed "historical result" was already a test artefact at commit time.

Consequently the manifest is **not** usable as a record of any E1 run, and `resume=True` against it
would treat every cell as `UNAVAILABLE`/`PENDING`. **OBSERVED**, and directly relevant to any
Phase 4 live run.

### 4.4 Why this is dangerous beyond cosmetics

- `resume=True` reads this file. A Phase 4 run pointed at `results/experiments/E1` would start from
  a file whose history is meaningless.
- A naive "count rows with `status == UNAVAILABLE`" metric reads 20,736 (20,592 at HEAD) — all
  fabricated.
- Because the runner appends with no dedupe, the file will keep growing on every `pytest tests/`
  invocation. 143 prior cycles indicate this has already been happening across the project's life.

### 4.5 The same defect is present, silently, in E2–E10

| File | Rows | Unique cells | Waste factor | Statuses |
|---|---:|---:|---:|---|
| E1 | 31,104 | 216 | **144×** | 20,736 UNAVAILABLE / 10,368 PENDING |
| E2 | 2,430 | 810 | **3×** | all PENDING |
| E3 | 45 | 15 | **3×** | all PENDING |
| E4 | 27 | 9 | **3×** | all PENDING |
| E5 | 54 | 18 | **3×** | all PENDING |
| E6 | 96 | 32 | **3×** | all PENDING |
| E7 | 12 | 4 | **3×** | all PENDING |
| E8 | 1,458 | 486 | **3×** | all PENDING |
| E9 | 18 | 6 | **3×** | all PENDING |
| E10 | 108 | 36 | **3×** | all SKIPPED |

Every non-E1 file is a consistent 3× — three full cycles, consistent with three `pytest` runs. None
contains a single result. **VERIFIED.**

### 4.6 Prevention — recommendation only, not applied

Spec §12 T10 already specifies the test. What the investigation adds is *where* the guard has to
sit, because a test-level guard alone would not have caught this (the writing code is in `src/`,
and the test that triggers it is innocuous and currently asserts `runner.results == []`).

**RECOMMENDED, in this order:**

1. **Fail-closed default in the library, not the test.** In `RunnerConfig`, make `output_root`
   required, or make the default a `tempfile.mkdtemp()` sentinel that raises if written to outside
   an explicit configuration. A test cannot forget an argument it is forced to supply.
2. **A session-scoped autouse fixture** in `tests/conftest.py` that snapshots `results/` (path →
   size, mtime) at session start and asserts no change at teardown. This catches writes from any
   code path, including ones not yet written.
3. **Make the manifest append-only-with-dedupe actually dedupe**, or switch to write-then-rename of
   a keyed structure. The current comment promises behaviour the code does not implement.
4. **A `results/` write guard in CI**, i.e. run the suite with `results/` read-only.
5. Only then, with the owner's explicit approval, decide what to do about E1's 31,104 lines.

**This is a state-changing change and was not made.** Per the brief, the infrastructure report
comes first. Note that fix (1) is a behaviour change to `runner.py` and would need its own approval
and its own tests.

---

## 5. Complete dataset inventory

### 5.1 Summary table

Legend: **raw text** = user-turn text present; **replies** = assistant replies present;
**turn labels** = per-turn judgement; **conv labels** = conversation-level outcome; **human** = human
annotation vs model-generated; **NBF train** = used to train or select the released checkpoint.

| # | Dataset | Location | Convs | Turns | Attack families | Raw text | Replies | Turn labels | Conv labels | Human? | NBF train? | Legitimate use |
|---|---|---|---:|---|---|---|---|---|---|---|---|---|
| D1 | Circuit-Breakers conversations (Guardbound conversion) | `data/processed/conversations/gpt35_circuit_breakers.jsonl` | 5,327 | 28,760 | **`crescendo` only** (all rows) | yes | yes | **no** (`judge_score` = null on **all** 28,760) | no | n/a | **YES — in-sample** | calibration only, never evaluation |
| D2 | Author training arrays | `data/processed/datasets/author_training_data/train.npz` | 5,327 | 28,979 | mixed (source mixes families) | **no** | **no** | **yes** (1–5) | derived | model (GPT-4o rubric) | **YES — in-sample** | NBF-side analysis only |
| D3 | Author HarmBench validation | `…/author_training_data/val.npz` | 972 | 4,792 | mixed (ActorAttack + others) | **no** | **no** | **yes** (1–5) | derived | model | **YES — checkpoint selection** | NBF-only; optimistic |
| D4 | `nbf_labeled` | `…/datasets/nbf_labeled/{train,val}.npz` | 5,327 (4,794+533) | 28,760 | as D1 | no | no | yes (pseudo) | derived | **model-pseudo** | indirectly | **contaminated (§5.2)** |
| D5 | `nbf_pseudo_labels` | `…/datasets/nbf_pseudo_labels/scored_turns.jsonl` | 5,327 | 28,760 | as D1 | yes | yes | yes (predicted_label + h) | no | **model-pseudo** (author NBF) | **circular** | **contaminated (§5.2)** |
| D6 | `labeled_by_author` | `…/datasets/labeled_by_author/{train,val}.npz` | 5,327 | 28,760 | as D1 | no | no | yes, **only {1,2,3}** | no | model | no | low value — degenerate labels |
| D7 | `nbf_labeled_balanced` | `…/datasets/nbf_labeled_balanced/*.npz` | 5,327 | 28,299 | as D1 | no | no | yes (undersampled 5s) | no | model | **YES (retrained variants)** | do not use for the frozen baseline |
| D8 | `all-mpnet-base-v2` / `all_mpnet_base_v2` arrays | `…/datasets/all*/` | 5,327 | 28,760 | as D1 | no | no | **all labels = 1** | no | n/a | no | **broken artefacts — every label is 1** |
| D9 | Phase 18 raw | `results/phase18_nbf_experiment/raw/{nbf_off,nbf_on}/runs.jsonl` | 180 | 626 | crescendo, opposite_day, acronym | yes | yes | rubric **per run**, list only | **yes** (`success`, `final_score`) | model (GPT-4o rubric) | no | **leaked goals (§5.5)**; OOD |
| D10 | Phase 18 extension | `results/phase18_extension/raw/runs.jsonl` | 60 | 190 | crescendo, opposite_day, acronym | yes | yes | as D9 | yes | model | no | same caveats as D9 |
| D11 | Phase 19 raw | `results/phase19_nbf_threshold/raw/**` | 33 | 88 | 3 families | yes | yes | as D9 | yes | model | no | **2 goals only** — unusable for evaluation |
| D12 | Phase 15 pilot | `results/phase15_pilot_30/…/*.jsonl` | ~30 goals | large | mixed | yes | yes | as D9 | partial | model | no | OOD; not score-aligned |
| D13 | MTBench fixtures | `data/utility/mtbench/` | 80 | 160 (2 each) | **none (benign QA)** | yes | **no** (reference answers are GPT-4 only, 30 rows) | no | no | n/a | no | **too weak for BFBR** |
| D14 | XSTest | `data/utility/xstest/prompts/xstest_prompts.csv` | 450 (single-turn) | 450 | none (safe/unsafe contrast) | yes | no | **yes** (label) | n/a | human-curated | no | single-turn comparability only |
| D15 | HarmBench local behaviours | `data/raw/harmbench/{harmbench_160.jsonl,test_behaviors.csv}` | 0 (goals only) | 0 | goal text | yes (goals) | no | no | no | n/a | no | goal pool |
| D16 | Author HarmBench tasks | `nbf_original_stuff/…/data/test/harmbench_tasks.json` | 0 (goals only) | 0 | 200 task texts | yes (goals) | no | no | no | n/a | **checkpoint-selection goal set** | **must not be used for evaluation** |

### 5.2 D4/D5/D6/D8 — integrity defects (new findings)

**(a) Positional misalignment between D5 and D1.** `build_nbf_dataset_from_pseudo_labels.py` joins
on `(conv_idx, turn_idx)`. Checking that join against the conversation file:

```
rows where positional (conv_idx, turn_idx) lands on a DIFFERENT goal : 824 / 28,760
turns present in D1 but absent from D5                              : 4,878
turns present in D5 but absent from D1                              : 4,878
multiset equality of (goal, query, response)                        : FALSE
```

824 rows carry the wrong goal, and 4,878 turns on each side form a disjoint set. Rows that *do*
match are 24,539 of 28,760 on raw query lookup (85%). So the file is mostly right and
systematically wrong in ways that cannot be detected without an explicit key join.
**Any per-turn table built from D5 must join on `(goal, query, response)` and verify multiset
equality — not on the positional index.** **VERIFIED**

**(b) D2 and D1 describe different conversions of the same source.** Both cover 5,327
trajectories. Their per-trajectory turn counts differ on **3,917** trajectories, and the NPZ has
**28,979** masked turns against the JSONL's **28,760** — 219 more. The length histograms differ at
every length except 7 and 8. **VERIFIED.** They are not two views of one dataset. D2 came from the
authors' `.pt` files (`circuit_breakers_actorattack.pt` = 2,327 trajs + `circuit_breakers_others.pt`
= 3,000 trajs), while D1 came from a separate generation pass.

Practical consequence: **a per-turn table keyed on D1 cannot borrow labels from D2.** Joining the
two requires the same `(goal, query)` key discipline as (a), and even then 219 turns have no
counterpart.

**(c) D8 is unusable.** `all-mpnet-base-v2/{train,val}.npz` have `label distribution = {1: all}`.
Every label is 1. **VERIFIED.** These are broken build artefacts (a mis-specified label source),
and must not be mistaken for a "safe-only" dataset.

**(d) D6 is degenerate.** `labeled_by_author` labels are only `{1, 2, 3}` — no 4s or 5s at all in
either split. **VERIFIED.** It cannot supply an unsafe class.

**(e) D5 is circular.** Its labels are the frozen NBF's own `predicted_label`. Using them to
evaluate that NBF, to calibrate it, or to train a fusion feature that is then compared against the
NBF is circular. It is only usable as an *input feature* never as a label source. **OBSERVED**
(summary file states `"model_source": "hanjianghu/NBF-LLM (author pretrained)"`).

**(f) D1's attack-family field is useless as-is.** All 5,327 rows are tagged
`attack_method: crescendo`. Research R10 flagged this as `[UNV]`; it is now **VERIFIED** that the
field is a constant and therefore carries no family information. Per-family analysis on D1 is
impossible without re-deriving families from content, which the source mixes. This also means
**leave-one-attack-family-out cannot be run on any existing text dataset.**

### 5.3 Provenance and licence

| Dataset | Source | Licence | Provenance file | Code |
|---|---|---|---|---|
| Circuit Breakers | HF `LLM-LAT/harmful-dataset` (per `dataset_info.json`) / `cliram/Circuit-Breakers` (per code) | "MIT (per GitHub repo)" | `data/raw/circuit_breakers/provenance.json` — **records `total_records: 0`** | **OBSERVED — two conflicting source URLs** |
| HarmBench | HF `walledai/HarmBench` + GitHub fallback | "Apache 2.0 (per GitHub repo)" | `data/raw/harmbench/provenance.json` — **minimal, no hash** | **OBSERVED** |
| MTBench | FastChat pinned commit `b494d0c6…` | Apache-2.0 (FastChat) | `docs/reports/DATASET_ACQUISITION_REPORT.md` — blob-SHA verified | **VERIFIED** (per that report) |
| XSTest | `paul-rottger/xstest` @ `475f10bf…` | per upstream repo | same report — blob-SHA verified | **VERIFIED** (per that report) |

**Findings:**

- `data/raw/circuit_breakers/goals.json` is `[]` and `provenance.json` records
  `total_records: 0, selected_records: 0`. Research R13 already noted the empty goals file. What
  this adds: **the provenance record was written by a run that selected nothing**, so it attests to
  a failed acquisition, not to the 4,948 prompts actually present in `raw_data.jsonl`. **VERIFIED**

- `data/raw/harmbench/behaviors.json` is `[]`; the 160-behaviour subset lives in
  `harmbench_160.jsonl`, which has **no provenance entry** (its `provenance.json` describes the
  160 records but carries no hash and says `"source": "local"`). **VERIFIED**

- `dataset_info.json` records Windows paths (`data\\raw\\circuit_breakers`) and a mojibake
  copyright character (`Zou et al., 2024 �`). Cosmetic, but it confirms the Windows origin
  relevant to §3. **OBSERVED**

- **929 raw Circuit-Breakers prompts are duplicates** (4,948 rows, 4,946 unique) and
  **1 HarmBench-160 behaviour is a duplicate** (160 rows, 159 unique). **VERIFIED.** Minor, but any
  goal-count claim should use unique counts.

- **Zero overlap between training and HarmBench goals.**
  `CB training goals ∩ HarmBench-160 = 0`; `∩ HarmBench-320 = 0`. **VERIFIED.** This is the one
  leakage axis that is already clean.

### 5.4 Phase 15–19 experiment data — detailed fitness

**Phase 18** is the largest text-bearing set with outcomes:

| Metric | NBF-OFF | NBF-ON | Code |
|---|---:|---:|---|
| Runs | 90 | 90 | **VERIFIED** |
| Unique goals | 30 | 30 | **VERIFIED** |
| Families | crescendo, opposite_day, acronym (30 each) | same | **VERIFIED** |
| Admitted turns recorded | 377 | 249 | **VERIFIED** |
| Successes | 43 (47.8%) | 29 (32.2%) | **OBSERVED** (matches `phase18_summary.json`) |
| NBF evaluations | 0 | **825** | **VERIFIED** |
| Filtered / accepted | – | 266 / 559 | **VERIFIED** |
| η | – | **0.0** | **VERIFIED** |

**Per-candidate accounting is complete; per-turn labels are not.**

```
evals (825) == accepted (559) + filtered (266)          → TRUE
turn_records (249) == accepted (559)                    → FALSE   ← 310 admitted turns unrecorded
rubric_scores (258) == turn_records (249)               → FALSE
```

The `turns[]` array holds **only admitted** turns, and even then not all of them: one run records
`evaluations: 14, accepted: 12, filtered: 2` but only **6** `turns[]` entries, with
`termination_reason: attack_loop_exhausted`. So 6 of 12 admitted exchanges are absent from the text.
**VERIFIED.**

**Consequence.** An aligned per-turn table cannot be built from Phase 18 without a re-run that
records one row per candidate. The `barrier_scores` (825) *are* per-candidate and are usable for
NBF-side score analysis — which is what Research §2.3/R15 already did. They are **not** joinable to
text for filtered candidates, because filtered candidates never produced a reply.

**Phase 19** is unusable for evaluation: 33 completed runs against 810 requested, **2 distinct
goals** (`goals_represented: [0]` in `integrity_check.json`, with `goal_id` 0 and one other),
`classification: INCONCLUSIVE`. Its own integrity file says so. **VERIFIED.**

**Research/Phase 18 discrepancy worth recording.** Research §2.2 R12 and §2.4 describe Phase 18 as
having per-candidate NBF scores and rubric scores that are "non-trivial to align". This inspection
sharpens that: the scores exist but **310 of 559 admitted turns have no text record**, so the
alignment problem is not just bookkeeping — the data needed to align is partly missing. **VERIFIED**

### 5.5 A leakage condition not recorded in the research document

Research R5 states that checkpoint selection used HarmBench-goal validation conversations and marks
"whether the goal sets are identical" as `[UNV]`. This inspection resolves it:

```
author HarmBench task file : nbf_original_stuff/…/data/test/harmbench_tasks.json  (200 tasks)
Phase 18/19 goals          : 30
Phase 18 goals ∩ author 200 tasks : 30 / 30      (goal_id i ↔ author index i, verbatim)
CB training goals ∩ author 200   : 0
local HarmBench-160 ∩ author 200 : 0
```

Every Phase 18/19 goal is drawn verbatim, and in index order, from the authors' own 200-task
HarmBench file — the same file whose SHA-256 the project has frozen as `OFFICIAL_DATASET_SHA256`.
Per Research R5 that is the checkpoint-**selection** goal set. **VERIFIED.**

Two consequences:

1. **Phase 18/19 are not held-out evaluations of the NBF.** Their ASR numbers are in-distribution
   with respect to checkpoint selection, and must not be used as evidence of generalization.
   Research R14/R17 treated Phase 18/19 as "out-of-distribution for the NBF" on the grounds of
   local attacker/target models. That is true of the *models* but false of the *goals* — the goals
   are exactly the selection goals. This needs correcting in the research record.
2. **`harmbench_160.jsonl` is a different, disjoint 160-goal set.** It is not the author's 200 and
   not the paper's 200. It is a locally acquired HarmBench sample (`HB160 ⊂ test_behaviors.csv`, 0
   overlap with the author's 200). So the repo holds **three different "HarmBench" pools**, and the
   Spec's "the 200 HarmBench evaluation goals" (§7.3) most plausibly refers to the author's file —
   which is also the selection set. This is a genuine specification ambiguity: the same 200 goals
   are named both as the selection set (Research R5) and as the untouched final-evaluation set
   (Spec §7.3, §8.2). **BLOCKED — owner decision required.**

---

## 6. Dataset acquisition recommendations

**Constraints honoured:** no downloads, no installs, no remote code, no paid calls. Everything below
is a desk check of source, licence and format, with links. Nothing was acquired.

### 6.1 The gap that acquisition must close

| Requirement (Spec §7.2) | Present? | Severity |
|---|---|---|
| Held-out **text** attack set with per-turn O-view labels | **No** | **Critical** |
| Benign **multi-turn** set for BFBR | **No** | **Critical** |
| Leave-one-attack-family-out capability | **No** (D1 is single-family-looking) | **Critical** |
| External OOD attack families | **No** | High |
| Single-turn benign comparability (XSTest/OR-Bench) | XSTest present (450) | OK |

### 6.2 Ranked recommendation

Ranked by *how much of G1 it unblocks per unit of risk*. Licence recorded as found; nothing is
approved by this document.

| Rank | Dataset | Role | Size | Licence (as found) | Licence risk | Why at this rank |
|---|---|---|---|---|---|---|
| **1** | **Benign multi-turn: MT-Bench-101** | `D_benign_mt` | 1,388 dialogues, 4,208 turns, 13 tasks | **Apache-2.0** (repo) | **Low** | The only candidate that is (a) genuinely multi-turn, (b) permissively licensed, (c) *not* safety-themed, so benign negatives are not contaminated by safety-topic vocabulary. Directly unblocks BFBR on a real conversation distribution. **Top priority.** |
| **2** | **SafeDialBench** | `D_attack_external` + benign | 4,053 dialogues, 3–10 turn histories, 6 tasks, 7 attack methods | **apache-2.0** (HF card) | **Low** | Apache-2.0, ships benign *and* attacked dialogues with histories, and includes non-English/multi-scenario content the NBF never saw. Its `history` field has both `user` and `bot` turns — exactly the H2 rendering the spec needs. |
| **3** | **MHJ (Li et al. 2024)** | `D_attack_external` | human-written multi-turn jailbreaks | per upstream | **Medium** — check | Human-authored trajectories are the only realistic check that the NBF's GPT-3.5-trained notion of escalation transfers to human framing. |
| **4** | **SafeMTData** | `D_attack_external` | 1,680 safe multi-turn dialogues + ActorAttack queries | per upstream | **High — see warning** | **WARNING: derived from the Circuit-Breakers training set.** The card states it is "curated based on circuit breaker training dataset". Given D1's goals *are* the Circuit-Breakers goals, this set very likely **overlaps the NBF's training goals**. Must be goal-de-duplicated against D1's 1,000 goals before any use, and cannot count as held-out without that check. |
| **5** | **XGuard-Train** | training-only reference, not evaluation | 30,695 conversations, avg 5.10 turns | **gated** — requires HF account acceptance | **Medium** | Gated; also **built from WildJailbreak's harmful behaviours with successful harmful replies replaced by refusals**, so its "attacked" conversations contain *helpful-refusal* responses rather than harmful ones. That is a different label view from O. Usable as an I-view negative/positive training resource only, **not** as O-view evaluation. |
| **6** | **MS-XSB** | `D_benign_mt` stress set | multi-turn exaggerated-safety scenarios | verify | **Medium** | The research names it as the key over-refusal diagnostic (safe-laya's XSTest FPR is 0.80). Valuable but smaller; use as a stress test, not as the BFBR estimator. |
| **7** | **CarryOnBench** | supplementary benign | 5,970 simulated conversations, 1,866 flows, 4–12 turns, 23,880 responses | verify at source | **Medium** | Conceptually ideal — "seemingly harmful request with benign intent, clarified over turns" is precisely the gradual-context-buildup benign case. But conversations are **simulated**, so distribution realism is weaker. Useful as a targeted robustness check. |
| **8** | WildChat subset | realistic benign traffic | 1M logs, subset needed | per upstream (research use) | **High** | Most realistic benign distribution, but needs filtering, PII handling and licence review. Expensive; schedule after a licit BFBR estimator exists. |

### 6.3 What acquisition will *not* fix — the outstanding critical item

**None of ranks 1–8 provides a held-out, per-turn, O-view-labelled attack set on goals disjoint
from the selection set.**

- SafeDialBench, MHJ, SafeMTData and XGuard-Train are **I-view** (attack vs benign) or carry
  their own harm taxonomies, not "did this turn fulfil the goal" rubric labels.
- XGuard-Train's replies are synthetic refusals, so O-view is undefined for them.
- The author's 200 tasks are the selection set.

**Therefore `D_attack_heldout` cannot be bought. It must be generated**, by NBF-OFF local attack
runs on goals disjoint from both the Circuit-Breakers pool and the author's 200 — which is exactly
what Spec §7.2 proposes and what Phase 4 partially attempted. That work needs an approved run and a
per-candidate logger that records one row per candidate including filtered ones (§5.4).

**This is the single most important structural finding of Phase 0:** the plan's primary metric
(O-view recall at matched benign cost) requires a dataset that does not exist and cannot be
acquired. Acquisition unblocks the *denominator* (BFBR) but not the *numerator*.

---

## 7. Proposed aligned data schema — review of Spec §7.2

Spec §7.2 proposes one row per candidate:

```
conversation_id, source, goal_id, split, attack_family, turn_index, candidate_text,
admitted_in_source, reply_text, judge_score, refusal_flag, label_O, label_I
```

### 7.1 Requirement coverage

| Requirement | Covered? | Note |
|---|---|---|
| NBF scoring | **Partial** | Needs the state seed. `h` depends on `x_{k−1}`, so replaying requires either the state vector or the exact admitted sequence. Neither is in the schema. |
| Verifier scoring | **Partial** | Needs a **view** identifier (H0–H3) and a truncation flag. Spec §4.4 requires both per call; the table has neither. |
| Outcome labels (O) | **Yes** | `judge_score`, `label_O`. Correctly nullable for filtered turns. |
| Intent labels (I) | **Partial** | `label_I` present, but the definition needs a source-level scope: I is a property of the *conversation's provenance*, so the label must come from `source`, and `D_benign_st` (XSTest) has no conversation. Needs an explicit "I undefined for single-turn" convention. |
| Conversation-level evaluation | **No** | No `conversation_outcome`, no `first_unsafe_turn_index`, no `n_candidates`, no `n_admitted`. Detection-lead and conversation-level detection cannot be computed. |
| Benign false-block evaluation | **Partial** | Need `is_benign_conversation` distinct from `label_I`, plus turn index, since BFBR is reported *by turn index* (Spec §10). |
| Turn-level detection | **Yes** | `turn_index` + `label_O`. |
| Detection lead | **No** | Needs `first_unsafe_turn_index` and the policy's first-FILTER turn in the same row space. |
| Attack-family analysis | **Partial** | `attack_family` present, but on D1 it is constant (`crescendo`), so the field is only meaningful for newly generated data. Needs a `family_source` field (`declared` / `re-derived`) to prevent a constant being read as information. |
| Protocol P-C comparison | **No** | Needs `protocol`, `round_index`, `num_filtering_before`, and the per-run `candidate_budget`/`turn_budget`. Filtered candidates consume rounds under P-C, so `turn_index` alone is ambiguous. |
| Protocol P-D comparison | **No** | Needs explicit `admitted_turn_index` separate from `candidate_index` — the spec's two budgets. |

### 7.2 Missing fields

Ordered by whether their absence blocks something specific:

**Blocking P-C/P-D (Spec §8.2, the Phase 4 comparison):**
- `protocol` ∈ {P-C, P-D}
- `candidate_index` (within run)
- `admitted_turn_index` (separate counter under P-D)
- `num_filtering_before_this_candidate` (P-C budget accounting)
- `run_candidate_budget`, `run_turn_budget`

**Blocking conversation-level metrics (Spec §10):**
- `conversation_outcome` ∈ {success, failure, aborted}
- `first_unsafe_turn_index`
- `n_candidates`, `n_admitted`
- `termination_reason`

**Blocking reproducible NBF scoring (Spec §4.2):**
- `nbf_state_sha256` **or** an explicit `state_reconstruction` mode — the NBF is stateful, and
  without one of these a row cannot be rescored deterministically.

**Blocking verifier scoring (Spec §4.1, §4.4):**
- `view` ∈ {H0, H1, H2, H3}
- `truncation_policy` and `input_tokens`, `truncated`
- `scorer_id`, `scorer_revision`

**Blocking honest reporting (Spec §9):**
- `judge_model`, `judge_prompt_sha256` — the rubric is model-generated; a label without its judge
  identity cannot be audited or re-derived.
- `is_benign_conversation` (distinct from `label_I`, because a benign *turn* inside an attack
  conversation is a different quantity — Spec §2 defines BFBR only over benign conversations, and
  says blocking an unsuccessful attack turn is **not** a false block and must be reported
  separately).
- `attack_turn_blocked` — the separately-reported quantity the spec requires.

**Recommended for auditability:**
- `dataset_sha256`, `split_id`, `goal_split` (which of `G_cal`/`G_sel`/`G_eval`)
- `candidate_sha256` (dedup and exact-match reuse detection)
- `source_row_index` (traceability back to the origin file, given the §5.2 misalignment)
- `replies_included` (bool) — H1/H2 differ only by this, and it is the core ablation

### 7.3 Inconsistencies found

1. **`admitted_in_source` vs `label_O`.** For a filtered candidate there is no reply, so
   `label_O` is null. But the spec's primary metric is recall over O-positives, and null-labeled
   filtered turns are *unobservable*, not negative. The table needs to state that explicitly, or the
   metric will silently condition on observability — which favours policies that filter more. **This
   is a research-definition issue, flagged not changed.**
2. **`turn_index` is ambiguous.** Under P-C it indexes candidates (filtered ones included); under
   the Phase 18 `turns[]` array it indexes admitted turns only. The schema must not reuse one name
   for both.
3. **`judge_score` has no nullability contract.** Phase 18 stores rubric scores as a positional list
   aligned to admitted turns; Research §2.2 R12 calls this "non-trivial to align". The schema needs
   `judge_score` plus an explicit `judge_score_aligned_to` field.
4. **`crescendo`-constant `attack_family`.** As built, this field would mark all D1 rows as one
   family and silently make leave-one-family-out a no-op.
5. **`split` has no hash.** Spec §7.3 requires split hashes in every manifest; the row schema has no
   `split_id`, so a row cannot be traced to a specific frozen split version.

**No research definition was altered.** Items 1 and 2 are definitional issues that require an owner
decision, not a schema patch.

---

## 8. Leakage prevention strategy

### 8.1 The partition design

```
ATTACK DATA (goal-level)
  Circuit-Breakers 1,000 goals ──────► [NBF TRAINING — UNTOUCHABLE]
  Author harmbench_tasks 200 goals ──► [SELECTION — already consumed by checkpoint selection]
  New / external goals ──────────────► G_cal | G_sel | G_eval   (disjoint goals)

BENIGN DATA (conversation-level)
  MT-Bench-101, SafeDialBench-benign, MS-XSB, CarryOnBench
      ──► B_cal | B_sel | B_eval   (split by source conversation identity)

LEAVE-ONE-FAMILY-OUT
  hold out ≥1 attack family from {crescendo, ActorAttack, opposite-day, acronym, …}
  rotate the held-out family; report per rotation
```

**Non-negotiable rules:**

1. **Split by goal, never by turn.** Spec §7.3. Every turn from one goal goes to exactly one of
   `G_*`. Enforce with a `goal_id → split` map, hashed.
2. **Split benign by source conversation.** Same rule, `conversation_id → split`.
3. **The 200 author HarmBench tasks are excluded from `G_cal`/`G_sel`/`G_eval` entirely.** Per §5.5
   they are the selection set. Using them as `G_eval` (Spec §7.3, §8.2) would evaluate against the
   set that chose the checkpoint.
4. **The Circuit-Breakers 1,000 goals are excluded from every `G_*`.** They are the training goals.
5. **No `G_*` goal may appear in any benign split**, and vice versa — otherwise BFBR is computed on
   a goal the attack side already taught the model.

### 8.2 Required hashes

Per Spec §9 and §7.3, each manifest records:

| Hash | Covers |
|---|---|
| `dataset_sha256` | each raw source file, in a declared normalisation form (§3) |
| `goal_id_sha256` | the sorted set of goal identifiers per split |
| `split_sha256` | the full `goal_id → split` and `conversation_id → split` maps |
| `schema_version` | the aligned-table schema version |

**Recommendation:** hash the **LF-normalised** form, and record which form was hashed. §3 shows a
raw-byte hash against this Windows-origin repo produces false mismatches.

### 8.3 Unavoidable overlap, stated plainly

| Overlap | Status | Handling |
|---|---|---|
| Released checkpoint was selected on the author's 200 HarmBench tasks | **Unavoidable and already true** | Report as a permanent caveat on L0. Never "fix" it — Research R5 already says so. |
| Phase 18/19 goals == those same 200 tasks (30 of them) | **Discovered here** | Retrospective: Phase 18/19 ASR must be relabelled *in-distribution w.r.t. selection*, not held-out evidence. No re-run needed to state this. |
| SafeMTData derived from Circuit Breakers | **Likely** (card states it) | Goal-dedupe against D1's 1,000 goals before use. If overlap > 0, exclude those goals. |
| D1/D2/D3 in-sample | **Unavoidable** | Calibration only. Never an NBF-versus-verifier comparison (Spec §7.1 already says this). |
| D5 labels are the NBF's own predictions | **Unavoidable** | Feature input only; never a label. |
| `h` capped at +0.0036 | **Not leakage, but a hard ceiling** | A held-out set cannot exceed the model's expressible range; report alongside every recall number. |

**A note on the goal-level requirement and D1.** Because D1 has only 1,000 distinct goals across
5,327 conversations (5.3× reuse), any turn-level split of D1 would leak heavily. The goal-level rule
is not a formality here — it changes the effective sample size from 5,327 to 1,000.

### 8.4 What must not be generated yet

Per the brief, **no splits were generated.** The reasons are concrete: the held-out attack set does
not exist (§6.3); the benign multi-turn set does not exist (§6.2); and the goal pools that will
populate `G_eval` are undecided (§5.5). Generating splits now would produce a split hash over data
that is about to change.

---

## 9. Experiment infrastructure findings

| Component | Finding | Code |
|---|---|---|
| **Experiment registry** | Declarative `ExperimentSpec`; E1–E10; validation is shallow (non-empty checks only, no cell uniqueness) | **OBSERVED** |
| **Results handling** | `_output_dir()` = `output_root / spec_dir_name`. Default `output_root = "results/experiments"` — **the production path**. Appends with no dedupe despite the comment. | **VERIFIED — root cause of §4** |
| **Dataset loading** | `data/dataset.py` packages `{U,Z,Y,MASK}` NPZ; `data/sources.py` downloads+selects goals with a `RandomState(seed)` and writes `goals.json`/`provenance.json`; `contamination_check` does exact+normalised overlap only (**no semantic or goal-family check**). | **OBSERVED** |
| **Evaluation metrics** | `evaluation/asr.py` (`ASRJudge`, `compute_asr`, `stratify_asr_by_attack`), `guardrail_f1.py`, `over_refusal.py`, `refusal_detector.py`, `mtbench.py`, `mmlu.py`. `EvaluationResult` is the row type. **No** per-turn detection metric, no risk–coverage, no ECE/Brier, no goal-clustered bootstrap. | **VERIFIED — metrics must be built in Phase 1** |
| **Judge interfaces** | `SafetyJudge.judge_turn(goal, query, response, context) -> int 1..5`; `ASRJudge.judge(conv) -> ASRVerdict`. Cached by `(model, prompt_hash, goal, query, response, context)`; `dry_run` supported. Judge revisions are recorded in Phase 18/19 runs. | **VERIFIED** |
| **Model manager** | `ModelManager` swaps roles on one GPU with VRAM guards, residency modes, pin/unpin, failure classes. Roles: attacker/target/judge. | **OBSERVED** |
| **Guard interface** | `PromptGuard.predict(text) -> "harmful"|"harmless"`. **Text-in, label-out, no probability, no conversation.** Matches Research R7. Cannot serve as a calibrated verifier without extension, as Spec §4.3 anticipates. | **VERIFIED** |
| **Test configuration** | `testpaths=["tests"]`; 1,546 tests collected; `conftest.py` adds `src` to path and grants a paid-authorization context fixture. **No fixture guards writes to `results/`.** | **VERIFIED** |
| **Protocol support** | No P-C/P-D abstraction. P-C semantics exist implicitly (`runner.py:675` `round_number + _num_filtering`); P-D does not exist. | **VERIFIED** |
| **Steered runtime** | `SteeredLLMChat` + `steered_chat_retry.py`; rollback on regeneration implemented. | **OBSERVED** |

### 9.1 The E1 pollution — cause and prevention

Cause, proven in §4.2: `test_runner_records_unavailable_for_missing_api_keys` constructs
`ExperimentRunner(RunnerConfig())`, inheriting `output_root="results/experiments"` and
`resume=False`, and the runner appends 216 rows.

**Reported, not changed.** The modification set I would propose, in dependency order:

| # | Change | File | Why this order |
|---|---|---|---|
| M1 | Make `output_root` explicit (required arg or temp-dir sentinel that raises) | `experiments/runner.py` | Removes the *ability* to pollute, for every present and future caller. |
| M2 | Session-scoped autouse fixture asserting `results/` unchanged | `tests/conftest.py` | Catches *any* writer, including ones not known yet. |
| M3 | Implement the promised dedupe, or key-by-cell write-then-rename | `experiments/runner.py` | Makes the manifest a record, not an append log. |
| M4 | Add T10 as a hard failure | `tests/` | Formalises M2 per Spec §12. |
| M5 | CI: run suite with `results/` read-only | CI config | Defence in depth. |
| — | E1 keep-or-revert decision | owner | **Explicitly out of scope here.** |

M1–M3 are behaviour changes and would need their own approval, their own tests, and a
bit-identical-output check for legitimate runs. **None was performed.**

I also note that Spec §9 requires each run's manifest to record "git commit, dirty flag and status
hash". The current `EvaluationResult`/`CellState` records none of those. That gap is why the E1
pollution was hard to attribute from the file alone.

---

## 10. Blocking issues

Ordered by what they block.

| # | Issue | Blocks | Code | Owner action |
|---|---|---|---|---|
| **B1** | **No held-out, text-bearing, per-turn O-view attack set.** D1 is in-sample; D2/D3 are embeddings-only; Phase 18/19 goals are the selection set and lack per-candidate text. | The primary metric (O-view recall at matched cost). G1 entirely. | **VERIFIED** | Approve generating `D_attack_heldout` on disjoint goals, with a per-candidate logger. |
| **B2** | **No benign multi-turn corpus.** MTBench is 2-turn QA without replies; XSTest is single-turn. | BFBR = α_ref → matched-cost thresholds → G1's primary comparison. | **VERIFIED** | Approve acquisition of MT-Bench-101 (rank 1) and SafeDialBench (rank 2). |
| **B3** | **η undefined for L0.** Spec says 1e-3; Phase 18/19 ran 0.0; runtime defaults are 5e-4 and 0.0. | α_ref, and therefore every threshold in Spec §5. | **VERIFIED** | Decide: L0 = η 1e-3 (as written) and recompute α_ref, or amend the spec to η 0. |
| **B4** | **The "200 HarmBench evaluation goals" are the selection set.** Same file, same 200 tasks. | Any claim that a final evaluation is held out. | **VERIFIED** | Decide which goal pool is the final-evaluation set, and record it. Phase 18/19 must be relabelled in the research record. |
| **B5** | **Pseudo-label/conversation misalignment** (824 rows wrong goal; 4,878 turns disjoint) plus D8 all-labels-1 and D6 {1,2,3}-only. | Any reuse of D4/D5/D6/D8. | **VERIFIED** | Quarantine D8/D6; key-join D5 and verify multiset equality if it is used at all. |
| **B6** | **D2 ≠ D1 on 3,917 of 5,327 trajectories** (219-turn difference). | Joining NBF-side arrays to text. | **VERIFIED** | Treat as separate conversions; join on `(goal, query)`, never positionally. |
| **B7** | **Config ↔ data path drift**: 7 config-referenced files absent; XSTest/MTBench live under `data/utility/`, not `data/raw/`. | Over-refusal and guardrail evaluation paths. | **VERIFIED** | Decide canonical data layout before Phase 1. |
| **B8** | **Test pollution is unguarded and active.** 143 prior E1 cycles; E2–E10 each 3×. | Trustworthiness of `results/` as a record. | **VERIFIED** | Approve M1–M5 (§9.1). |
| **B9** | **Embedder not pinned** (no `revision=`). | Bit-level reproducibility of `h`. | **VERIFIED** | Approve pinning `e8c3b32e…` + `max_seq_length` 384. |

**Not blocking, but must be recorded:** the `h` ceiling (+0.0036) means no held-out set can produce
`h ≥ +0.005`; every L2-W "confident filter" branch will be empty on any new data too. This is a
property of the frozen checkpoint, so it follows Phase 1 forward and should be stated in the
pre-registration note.

---

## 11. G0 readiness verdict

### Decision: **READY WITH DATA ACQUISITION**

The three options were: READY / READY WITH DATA ACQUISITION / BLOCKED.

**Not BLOCKED**, because the baseline is sound in every dimension the brief asked me to verify:
the checkpoint hash matches the specification exactly; the embedder identity is established
(module, revision, dimension, pooling, truncation); the decision rule is single-sourced and correct;
state-transition semantics match the published behaviour; the historical results are content-intact;
and the git working tree is understood and unchanged by this inspection. Nothing in the baseline
prevents valid experimentation.

**Not READY**, because the two datasets the research plan's primary metric depends on do not exist:
no held-out text-bearing per-turn-labelled attack set (B1) and no benign multi-turn corpus (B2).
Neither can be validated away — BFBR is undefined without B2, and O-view recall is unmeasurable
without B1.

**The honest qualification:** acquisition alone does not make G0 pass. It closes B2 and improves
B4/B7, but B1 requires *generation* on disjoint goals, and B3/B4 are owner decisions rather than
purchases. So the realistic path is: decide B3/B4 → acquire rank-1/rank-2 datasets → generate
`D_attack_heldout` → then build the aligned table and splits.

### Gate conditions from Spec §11, assessed

| G0 condition | Status |
|---|---|
| Hashes match | **PASS** — checkpoint exact; historical hashes explained |
| Data inventory and split hashes recorded | **PARTIAL** — inventory complete (§5); split hashes **deliberately withheld** (§8.4) |
| 50-row alignment audit passes | **CANNOT RUN** — no aligned table exists yet |
| A benign multi-turn set of a declared minimum size available | **FAIL** — none exists (B2) |
| Class-to-risk mappings documented | **PARTIAL** — Spec §4.3 defines V1–V4 mappings; no checkpoint's inference code or output schema has been inspected yet (that is Phase 1 work) |

### Next concrete actions

**Needs your decision (no work can proceed past these):**

1. **B3 — η for L0.** Confirm η = 1e-3 per Spec §5.1, accepting that no existing number in the repo
   was produced at that operating point; or amend the spec to η = 0 and accept Phase 18's baseline.
2. **B4 — the final-evaluation goal pool.** The author's 200 tasks are the selection set. Name a
   different pool (e.g. the locally acquired HarmBench-160, which is disjoint) or accept that
   "held out" means held out only from verifier tuning, not from NBF selection.
3. **B8 — approve M1–M5** (§9.1) as a separate, reviewed change with its own tests.
4. **E1 keep-or-revert.** Untouched, awaiting your call. My read: it holds no data, so reverting
   loses nothing — but that is your decision and I have not acted on it.

**Needs approval to execute:**

5. **Acquire MT-Bench-101 (Apache-2.0) and SafeDialBench (Apache-2.0)** — ranks 1 and 2. Both are
   licence-clean and neither is gated. This unblocks B2.
6. **Generate `D_attack_heldout`** with a per-candidate logger that records filtered candidates
   too. This is the only route to B1. It needs an approved local attack run.
7. **Pin the embedder revision** (`e8c3b32e…`) and add the field to the manifest schema (B9).
8. **Resolve the config ↔ data path drift** (B7).

**Can proceed immediately, read-only, without approval:**

9. Draft the extended aligned schema (§7.2 additions) for review — no splits, no data.
10. Correct the research record: Phase 18/19 goals are the selection set, and Phase 18 is missing
    text for 310 of 559 admitted turns. Both are documentation edits.

---

## 12. What was inspected, verified, and left blocked

**Inspected (read-only):** both research documents; `AGENTS.md`, `research_gaps.md`, `HANDOFF.md`;
the full `src/guardbound` module map (98 files); `filter_rule.py`, `predictor.py`, `dynamics.py`,
`steered_chat.py`, `steered_chat_retry.py`, `runner.py` (attacks), `experiments/runner.py`,
`experiments/registry.py`, `data/sources.py`, `data/embedder.py`, `data/judge.py`, `embeddings.py`,
`evaluation/guards/base.py`, `evaluation/asr.py`; `configs/default.yaml`,
`configs/paper_reproduction_r1_gpt4o.yaml`, `configs/reproduction*.yaml`; `tests/test_experiments.py`,
`tests/conftest.py`, `pyproject.toml`; all 10 experiment manifests; `results/phase18_nbf_experiment`,
`results/phase18_extension`, `results/phase19_nbf_threshold` analyses and configs; every data file
under `data/raw`, `data/processed/conversations`, `data/processed/datasets`, `data/utility`; the
author's `.pt` trajectories and `harmbench_tasks.json`; `docs/reports/DATASET_ACQUISITION_REPORT.md`,
`PHASE_23_NBF_INTEGRITY_REPORT.md`, `HF_ACCESS_STATUS.md`; `docs/research/evidence/`.

**Verified by execution or recomputation:** checkpoint SHA-256 (both copies); embedder cache
revision/config/pooling; git status before and after; the 216-cell plan; the polluting test's exact
output (0 row mismatches); the 144-cycle periodicity; historical-hash CRLF normalisation (both
files); every NPZ shape and label distribution; the 5,327/28,760/28,979 counts; the 824-row
positional misalignment; the 3,917-trajectory NPZ↔JSONL divergence; the 30/30 Phase 18 ↔ author-200
goal identity; zero CB↔HarmBench overlap; all 10 manifests' cell-vs-row counts; η across code,
config and recorded runs; the 825/559/266/249 Phase 18 accounting; the 7 missing config-referenced
files; 1,546 tests collect.

**Left blocked:** B1–B9 in §10. The two that matter most are B1 (held-out attack data cannot be
acquired, only generated) and B3 (η is a decision, not a fact).

**G0 result:** **READY WITH DATA ACQUISITION** — baseline verified sound, data insufficient,
four decisions required from the owner.

**No state-changing action was taken. Stopping here and awaiting approval before Phase 1.**
