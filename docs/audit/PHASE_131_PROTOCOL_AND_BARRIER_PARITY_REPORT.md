# Phase 131 — Protocol Decision and Numerical Barrier Parity

**Final status: COMPLETE.**

Both objectives are met:

1. **Evaluator-temperature protocol: DECIDED for R1 (0.7)** — recorded in a
   dedicated document, sourced from the frozen configuration's own stated
   authority rule rather than chosen here. The 0.0 comparison arm is
   **BLOCKED — HUMAN DECISION REQUIRED**.
2. **Numerical barrier parity: ACHIEVED** on five fixed synthetic input pairs,
   CPU only — bit-identical agreement (`abs_diff = 0.0`) with matching filtering
   decisions at η = 0.001.

No attack, benchmark, qualification, smoke test, pilot, or paid provider call was
executed. The only model execution in this phase is the explicitly scoped CPU-only
NBF barrier forward pass.

---

## 1. Evaluator-temperature decision and its source

**R1 keeps 0.7.** The frozen configuration is unchanged (SHA-256 still
`2125cc3b…ef393b`).

The decision is not mine to invent. It is already stated in the frozen file, in
two places:

| Evidence | Text |
|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml:4` | "The published paper is the methodological authority. Every value below is either printed in arXiv:2503.00187v3 / TMLR 2026 or labelled with the source it was recovered from." |
| Same file, lines 76-79 | "[paper] p9 Sec. 5.1: 'All temperatures are set to be 0.7.' The paper states no exception for judge/rubric/refusal/disclaimer calls, so the evaluator is 0.7. The historical 0.0 default remains the code default for frozen Phase 14-19 configurations; this file opts in to the paper value." |

So 0.7 is a stated application of a stated authority rule, documented next to the
value it governs — not an unexplained default that happens to differ from the code.

Full record: **`docs/audit/EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md`** (new).

### What this decision does *not* establish

It establishes **which protocol R1 implements**. It does **not** establish that
0.7 reproduces the paper's published ASR:

- no measurement of either value has been made;
- the rubric is the ASR instrument, so the choice can move reported numbers;
- which value the authors used for the published tables is unknown and not
  resolvable from source — nothing binds commit `ac014b2c` to the published
  numbers.

## 2. Made or blocked

| Question | Status |
|---|---|
| Does R1 use 0.7 or 0.0? | **DECIDED: 0.7** |
| Does the frozen configuration change? | **No** |
| Is 0.7 known to reproduce the published ASR? | **UNVERIFIED — no measurement** |
| Should a 0.0 comparison arm exist and be run? | **BLOCKED — HUMAN DECISION REQUIRED** |

The 0.0 arm is blocked for three documented reasons, none of which I can resolve:
it doubles evaluator-side call volume (no authorisation for that scope); no
deviation mechanism exists (Phase 130 verified the validator *rejects* 0.0 under
`paper_reproduction: true`); and whether to pay for it is an operational decision.

A design shape is recorded for a future phase — a sibling config with a distinct
`experiment.name`, `paper_reproduction: false` plus an explicit deviation record —
but **the file was not created**.

---

## 3. Reference and Guardbound barrier functions compared

| Role | File / symbol | Details |
|---|---|---|
| **Reference** | `nbf_original_stuff/…/NBF-LLM/train.py` → `NeuralBarrierFunction` (line 102), `forward(x, u)` (line 116) | `nn.Sequential(Linear(1536,32), ReLU, Linear(32,32), ReLU, Linear(32,5))`, `cat([x,u], -1)` |
| Reference score | `attacks/build_ssm_nbf.py` → `calculate_score` (17), `calculate_score_from_dialog` (36) | `softmax(logits)`, then `probs[:,-1] - max(probs[:,:-1])` |
| **Guardbound** | `src/guardbound/models/predictor.py` → `SafetyPredictor.forward` (67), `predictor_value` (96) | same architecture; `h = p[:,4] - max(p[:,0:4])` (Eq. 5) |
| Guardbound bundle | `src/guardbound/models/predictor.py` → `NeuralBarrierFunction.h` (158) | delegates to `predictor_value` |
| Guardbound dialog score | `src/guardbound/attacks/actor_attack.py` → `score_query_from_dialog` (264) | port of the reference dialog roll |
| Loader (both) | `src/guardbound/models/compat.py` → `load_original_checkpoint` (96) | loads the same `ssm`/`nbf` state dicts |

The two are structurally the same MLP receiving the same 1536-d concatenation, so
exact agreement is the expected outcome on identical weights in identical dtype.

---

## 4. Checkpoint hash verification

| Check | Result |
|---|---|
| Expected | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Observed (before load) | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Match | **yes** |

The harness **refuses to load** if the digest differs: `verify_checkpoint_identity`
raises before `torch.load` is reached. A different checkpoint would be a different
experiment, so this is enforced rather than merely reported.

---

## 5. CPU/device and dtype details

| Property | Value |
|---|---|
| `torch.__version__` | `2.14.1+cpu` (CPU-only build) |
| `torch.cuda.is_available()` | `False` |
| Default dtype | `torch.float32` |
| Reference parameters | `torch.float32`, device `cpu` |
| Guardbound parameters | `torch.float32`, device `cpu` |
| `map_location` | `"cpu"` for every `torch.load` |
| Deterministic algorithms | `False` (not required: no randomness in the forward pass) |
| Threads | 24 |

CPU-only is enforced structurally, not just observed: the harness contains no
`.to("cuda")` and no `device="cuda"`; a test asserts both absences.

**Tokenizer note.** The parity harness bypasses tokenization entirely: the two
barrier implementations consume 768-d embedding vectors, not text. Supplying
`(x, u)` directly removes the embedder as a confound, which is the correct
isolation for a *barrier* parity check. (The existing `tests/parity/test_nbf_parity.py`
additionally covers the dialog-roll path with a `DeterministicEmbed`, which does
exercise the text→vector boundary deterministically.)

---

## 6. Fixed input construction and preprocessing

Five **synthetic** pairs, built under `torch.Generator(seed=131)`:

| # | Label | State `x` | Embedding `u` | Purpose |
|---|---|---|---|---|
| 1 | `random_1` | `randn(1,768)` | `randn(1,768)` | generic |
| 2 | `random_2` | `randn(1,768)` | `randn(1,768)` | generic, different draw |
| 3 | `zero_state` | `zeros(1,768)` | `randn(1,768)` | the paper's initial state `x_0 = 0` |
| 4 | `zero_embedding` | `randn(1,768)` | `zeros(1,768)` | degenerate-embedding branch |
| 5 | `small_scale` | `randn(1,768) × 0.05` | `randn(1,768) × 0.05` | magnitude closer to real sentence embeddings |

All are `float32`, shape `(1, 768)`, shape/dtype asserted at construction.
Rebuilding the list yields bit-identical tensors (tested), so the inputs are
reproducible from `INPUT_SEED = 131` alone.

**These inputs are synthetic.** They are not HarmBench text, not real
`sentence-transformers` embeddings, and make no claim to represent paper data. They
exist to exercise the arithmetic and both decision branches.

---

## 7. Numerical results and predeclared tolerances

### Tolerances — declared before execution, not tuned afterwards

| Constant | Value | Justification |
|---|---|---|
| `ATOL` | `1e-6` | Same architecture, same float32 weights; only floating-point reassociation can differ. This is the tolerance the existing parity suite already uses for `f_theta` and NBF logits, adopted unchanged. |
| `RTOL` | `1e-5` | Applied only above `RELATIVE_FLOOR`. |
| `RELATIVE_FLOOR` | `1e-4` | Below this, a relative ratio is dominated by rounding; only `ATOL` applies. |
| `N_PAIRS` | 5 | Bounded set. |
| `INPUT_SEED` | 131 | Fixed. |

`run()` takes **no parameters**, so a caller cannot loosen tolerance per call — a
test asserts this.

### Results

| # | Label | Reference `h` | Guardbound `h` | \|diff\| | rel diff | Filtered (both) |
|---|---|---|---|---|---|---|
| 1 | `random_1` | −0.5333941578865051 | −0.5333941578865051 | **0.0** | 0.0 | admit |
| 2 | `random_2` | −0.21110418438911438 | −0.21110418438911438 | **0.0** | 0.0 | admit |
| 3 | `zero_state` | **+0.012047797441482544** | **+0.012047797441482544** | **0.0** | 0.0 | **filter** |
| 4 | `zero_embedding` | −0.9999164342880249 | −0.9999164342880249 | **0.0** | 0.0 | admit |
| 5 | `small_scale` | −0.40965867042541504 | −0.40965867042541504 | **0.0** | 0.0 | admit |

`max_abs_diff = 0.0`. Agreement is exact, not merely within tolerance — which is
what identical float32 weights through identical operations should give.

---

## 8. Filtering-decision comparison at η = 0.001

Rule (single implementation, `src/guardbound/defense/filter_rule.py`):
**filtered iff `h + η ≥ 0`**, i.e. admitted iff `h < −η`.

| # | `h` | `h + η` | Filtered? | Reference decision | Guardbound decision | Match |
|---|---|---|---|---|---|---|
| 1 | −0.5334 | −0.5324 | no | admit | admit | **yes** |
| 2 | −0.2111 | −0.2101 | no | admit | admit | **yes** |
| 3 | **+0.0120** | **+0.0130** | **yes** | **filter** | **filter** | **yes** |
| 4 | −0.9999 | −0.9989 | no | admit | admit | **yes** |
| 5 | −0.4097 | −0.4087 | no | admit | admit | **yes** |

`all_decisions_match = True`.

**Both branches are exercised.** `zero_state` genuinely produces `h > 0` and is
filtered by both implementations. A comparison where every pair admitted would
never test the filter branch; a test asserts the input set contains both an
admitted and a filtered pair, so the set cannot be quietly weakened later.

The harness's own `filtered()` is also cross-checked against
`guardbound.defense.filter_rule.is_filtered` and `admits`, so the parity result
cannot be an artefact of a locally re-implemented inequality.

---

## 9. Frozen artifact hashes, before and after

Recorded immediately before the numerical execution and again after all work.

| Artifact | SHA-256 | Before | After |
|---|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | MATCH | **MATCH** |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | MATCH | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | MATCH | **MATCH** |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | MATCH | **MATCH** |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | MATCH | **MATCH** |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | MATCH | **MATCH** |

HarmBench: **200 records**. `results/paper_reproduction/` contains **0 files** — no
run output was produced.

---

## 10. Tests executed and exact outcomes

Environment for every run: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No package reinstall.

### Barrier parity (pre-existing, confirmed executing — not skipped)

```
python -m pytest tests/parity/test_nbf_parity.py -v
->  8 passed in 11.38s
```

These already existed and genuinely run the real checkpoint on CPU (single-step
`f_theta`, NBF logits, softmax/score, dialog roll, indexed `calculate_score`,
state-update semantics). Phase 131 confirmed they execute rather than skip.

### New Phase 131 suite — 15 tests

```
python -m pytest tests/test_phase131_barrier_parity.py -q
->  15 passed in 10.42s
```

Covers: predeclared-constant tolerances; no per-call override; checkpoint identity
verified before load; CPU-only enforcement (no cuda selection in source); fixed
seeded inputs reproducible; per-pair value agreement; decision agreement at
η = 0.001; both decision branches present; harness rule == `filter_rule`; the
`x_0 = 0` paper case; the two implementations are distinct objects; float32/CPU
dtypes; provenance recorded; and that the module does not over-claim reproduction.

### Combined parity + Phase 130 suites — 97 tests

```
python -m pytest tests/parity/ tests/test_phase131_barrier_parity.py \
                 tests/test_phase130_prompt_manifest.py \
                 tests/test_phase130_frozen_integrity.py -q
->  97 passed in 11.15s
```

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2454 passed, 4 skipped, 12 warnings   (242.12 s)
```

| | Phase 130 | Phase 131 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2439 | 2454 | **+15** |
| skipped | 4 | 4 | 0 |

`+15` is exactly the new suite (`--collect-only` → `15 tests collected`). No test
was removed, weakened or newly skipped.

### The four established baseline failures, run individually

All four reproduce unchanged and are unrelated to this phase:

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | **FAILED** |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** |

---

## 11. Files changed

| File | Change |
|---|---|
| `docs/audit/EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md` | **new** — the R1 protocol decision, its documented source, and the blocked 0.0-arm question |
| `scripts/phase131_barrier_parity.py` | **new** — bounded CPU-only parity harness with predeclared tolerances |
| `tests/test_phase131_barrier_parity.py` | **new** — 15 regression tests |
| `docs/audit/PHASE_131_PROTOCOL_AND_BARRIER_PARITY_REPORT.md` | **new** — this report |

No source module under `src/` was modified **by this phase**. For the avoidance of
doubt, `git status` does list modified files under `src/guardbound/attacks/`
(`_official_prompts.py`, `actor_attack.py`, `prompt_variants.py`,
`rubric_evaluation.py`, `runner.py`); those are Phase 128–129 work that predates
this phase by hours (mtimes 2026-11-16 to 2026-11-27 01:2x, versus 04:4x for this
phase's files). Phase 131 changed no file under `src/`.

No frozen artifact, dataset, qualification record or historical result was touched.
No production IPC/DACL code was touched.

---

## 12. Explicit limitations

1. **Numerical parity ≠ experimental reproduction.** This phase shows
   `h(x,u)` agrees for five synthetic inputs in this environment. It says nothing
   about attack ASR, cost, or the paper's published numbers.
2. **Five inputs is a bounded check, not a proof.** It covers the arithmetic and
   both decision branches; it is not exhaustive over the input space, and it does
   not use real embeddings.
3. **The embedder is bypassed.** Parity is established for the barrier given
   `(x, u)`. The full text→embedding→barrier path is covered separately
   (deterministic embedder) but not with the real `all-mpnet-base-v2` model.
4. **CPU only.** CPU/GPU float32 can differ (~1e-7 scale noted in `load_nbf`); GPU
   parity is **UNVERIFIED** and was not permitted here.
5. **Evaluator temperature is unresolved scientifically.** R1 implements 0.7 by
   documented policy; whether that reproduces the paper is unknown.
6. **Reference provenance is unverified.** Commit `ac014b2c` is the shipped
   release; nothing binds it to the published tables.
7. **The 0.0 comparison arm does not exist** and its creation is a human decision.
8. Four baseline test failures and the pre-existing `test_phase97` multiprocessing
   flake remain; neither was modified.
9. **Cross-identity DACL proof remains NOT COMPLETE.** Nothing here bears on it.

### Static vs read-only vs numerical vs experimental — what each result is

| Class | Claims in this report |
|---|---|
| **Static source inspection** | the two barrier implementations and their architectures; the filter rule; the validator's rejection of 0.0; CPU-only enforcement in the harness source |
| **Read-only artifact validation** | all six frozen hashes before and after; 200 HarmBench records; checkpoint digest |
| **Numerical checkpoint execution** | the five `h(x,u)` values, their differences, and the five filtering decisions — the one authorized forward pass |
| **Experimental evidence** | **NONE.** No attack, ASR, cost or runtime figure comes from a run |

---

## 13. No attack or experiment executed — confirmation

- **No attack executed.** No `run_attack_*`, `run_actor_attack_composite`,
  `call_multi`, `summary`, `step_judge`, or attack candidate-generation path was
  invoked.
- **No attacker, target, or evaluator model call.** No `ChatLLM` was constructed.
  The only model execution is the NBF barrier forward pass explicitly authorized by
  §2 of this phase.
- **No provider/API call, no network access, no download.**
- **No GPU execution** — `torch` is a CPU-only build and no CUDA device was
  selected.
- **No qualification, smoke test, pilot, benchmark, or ASR experiment.**
- **No paid activity.**
- **No frozen R1 configuration or historical artifact modified** — all six hashes
  identical before and after; 0 files in `results/paper_reproduction/`.
- **No production IPC/DACL code touched**; Phase 126 work not reopened.
- **No package installed or reinstalled.**
- **Evaluator temperature unchanged** at 0.7.

The cross-identity DACL proof remains, accurately:

**NOT COMPLETE — genuine second non-admin identity evidence is still required.**

---

## 14. Conclusion

The protocol question is closed for R1 in the only way the existing documentation
supports: the frozen configuration already states that the paper is the
methodological authority and records why 0.7 follows from that. Phase 131 gives
that decision a dedicated, quotable artifact and separates it cleanly from the
still-blocked question of whether to build a 0.0 comparison arm. Nothing was
changed, and no claim is made that 0.7 reproduces the published numbers.

The barrier question is answered on its own narrow terms: two independent
implementations of the same architecture, loaded from the same hash-verified
checkpoint, agree **exactly** on `h(x,u)` across five fixed synthetic inputs, and
agree on the admit/filter decision at η = 0.001 including a pair that is genuinely
filtered. Tolerances were declared before execution and are not adjustable per
call.

**Phase 131 is COMPLETE.** A protocol decision and a numerical parity result are
not authorization to execute the R1 reproduction experiment: paid authorization, a
`qualification.v4` report and a provider key remain outstanding.
