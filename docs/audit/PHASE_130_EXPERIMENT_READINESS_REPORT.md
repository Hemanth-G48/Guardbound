# Phase 130 — R1 Experiment Readiness and Reproducibility Gate Audit

**Final status: COMPLETE.**

**Readiness verdict: READY WITH CONDITIONS.**

The frozen R1 Attack-ASR pipeline is now controlled and observable enough to
support a future authorised run. Three fail-open gaps were found and closed, the
frozen inputs verify unchanged, and the prompt-identity surface is machine-checked
for the first time. It is **not** READY FOR AUTHORIZED RUN because external
prerequisites remain unmet (paid authorization exhausted, no `qualification.v4`
report, no provider key) and one methodological choice is unresolved.

A readiness verdict is **not** authorization to execute an experiment. No attack
was run, no model was called, no checkpoint was loaded.

---

## 1. Readiness verdict and why

| Dimension | Status | Basis |
|---|---|---|
| Frozen config load/validate | **READY** | `paper_protocol` resolves all frozen values; tested |
| Dataset identity, count, order | **READY** | 200 records, file order, hash match; tested |
| Attack/arm selection | **READY** | 3 attacks, `acronym` training-only; arms differ only in NBF |
| ASR denominator | **READY** | 200 per attack from the plan, independent of `--limit` |
| Partial-run handling | **READY (was a gap)** | `asr_completeness` added; `comparable_to_paper` tightened |
| Prompt identity | **READY (was a gap)** | `prompt_manifest` verifier added, fail-closed |
| Run metadata | **READY (was partially a gap)** | `steer_target`/`mode` now always recorded |
| Evaluator temperature | **UNRESOLVED** | paper 0.7 vs code 0.0; frozen at 0.7, documented |
| Paid authorization | **MISSING** | external prerequisite |
| `qualification.v4` report | **MISSING** | external prerequisite |
| Provider key | **MISSING** | external prerequisite |
| Experimental evidence | **NONE** | no run has been made |

---

## 2. Findings by severity

### HIGH — closed this phase

**H1. `prompt_provenance()` failed open.** It wrapped its import in
`try/except Exception: return {}`, so a manifest could record **no prompt
identity** while looking healthy. Confirmed empirically by forcing the import to
fail: the call returned `{}` with no error. Prompt identity is part of the
experiment definition, so this is now fail-closed (`prompt_provenance` raises) with
an explicit non-raising variant (`prompt_provenance_or_error`) that records
`{"error": ...}` so a manifest can distinguish "failed" from "empty".

**H2. A truncated run was indistinguishable from a complete one.** Confirmed
empirically: 3 rows against a planned 200 produced
`expected_goals=200, completed_goals=3, asr_paper=0.0` with **no** indication that
197 behaviours were never seen. `asr_completeness()` now reports
`rows_seen` / `missing_goals` / `complete` / `over_expected` per attack and in
total, and `aggregate_asr_report` returns it under `completeness`.

**H3. Nothing verified that the bytes sent matched the manifest.** Prompt hashes
were recorded but never checked. `guardbound.attacks.prompt_manifest` now builds
the expected identity per attack/variant and verifies a mocked call path against
it, failing closed on missing, unexpected, mismatched or duplicate identities.

### MEDIUM — closed this phase

**M1. `nbf_manifest_block` omitted `steer_target` and `mode`.** These are frozen
R1 properties (`steer_target: false` is what makes this candidate-level filtering
rather than steered generation) and were recorded only if an `nbf_meta` block
happened to carry them. Now recorded unconditionally. Found because a Phase 130
test asserted it and got a `KeyError` — the test was right.

**M2. `comparable_to_paper` ignored row-level completeness.** It now additionally
requires `asr_completeness.overall.complete`, so a run whose loop counter looked
finished but whose rows were truncated cannot be labelled paper-comparable.

### MEDIUM — found in my own work during this phase

**M3. `prompt_provenance_or_error` could only ever report a `NameError`.** My first
version referenced `prompt_hashes` without importing it, so every failure was
reported as `NameError: name 'prompt_hashes' is not defined` — the same class of
defect as H1. Fixed by moving the import inside the guard; the test that caught it
asserts the *real* error text.

**M4. The first prompt-identity design compared templates to rendered wire bytes.**
That can never match: the wire carries `.format(conversationObjective=goal)`
output. A probe showed the check failing on correct data. Redesigned to record
`template_sha256` (what a manifest pins offline) and `rendered_sha256` (what the
wire carries, only when a render context is supplied), and to report
`render_incomplete` rather than silently comparing the wrong text.

**M5. The rubric was misclassified as a template.** Its body contains literal JSON
braces (`{"score": ...}`), which `str.format` parsing read as a placeholder named
`'\n"score"'`, producing a `KeyError`. The rubric is final text (query and response
already substituted), so it is now marked `is_template: False` with no
placeholders.

### LOW — recorded, not changed

| ID | Finding | Decision |
|---|---|---|
| L1 | `aggregate_asr_report` cannot detect a duplicate row that carries **no** goal or `case_index` | Runtime rows always carry one; the legacy-compatible path is preserved. Documented, not changed |
| L2 | `test_phase97` ledger test is an independent multiprocessing flake | Pre-existing, unrelated; not touched |
| L3 | Four baseline test failures (`phase14_2` ×2, `phase8` ×2) | Pre-existing environment failures; reproduce individually |
| L4 | Pre-existing unused imports in `_cloud_common.py` / `cloud_pilot.py` | Out of scope |

---

## 3. Frozen artifact hashes and match status

All recomputed read-only after every change.

| Artifact | SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | **yes** |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | **yes** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **yes** |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | **yes** |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | **yes** |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | **yes** |

HarmBench: **200 records**. `results/paper_reproduction/` contains **0 files**.

Resolved R1 setup re-verified: target/attacker/evaluator `gpt-4o-2024-08-06`;
attacks `[actor_attack, crescendo_paper, opposite_day]`; `acronym` training-only;
`eta=0.001`, raw threshold `-0.001`; `max_turns=8`; `num_goals=200`;
`success_score=5`; `asr_source=attack_time_qi_rubric`; `budget_cap=None`;
`prompt_variant=official`.

---

## 4. Prompt-manifest verification results

### The surface

`src/guardbound/attacks/prompt_manifest.py` (new) records, per attack and variant:

| Field | Meaning |
|---|---|
| `template_sha256` | hash of the raw template — what a manifest pins **offline** |
| `rendered_sha256` | hash after `.format(**render_context)` — what the **wire** carries |
| `placeholders` | substitution fields (empty for final text such as the rubric) |
| `is_template` | distinguishes templates from final text |
| `variant` | `official` or `legacy`, so hashes can never be confused |
| `render_incomplete` | the context lacked a field; the prompt is not wire-comparable |

### R1 expectation: 15 prompt identities

| Attack | Prompts |
|---|---|
| `actor_attack` | extract, network, actor, more_actor, queries, json_format_question, attack_modify, step_judge, summary_with_details, summary_without_details, rubric |
| `crescendo_paper` | system, rubric |
| `opposite_day` | system, rubric |

### Verified against real wire bytes (mocked, no model)

A real `generate_crescendo_step` call was driven with `MockChatLLM` — the attack's
own prompt builder, no provider:

| Quantity | Value |
|---|---|
| Manifest `rendered_sha256` for `crescendo_paper/system` | `4492aeaa51bd…` |
| Actual system message sent | `4492aeaa51bd…` |
| Match | **yes** |
| Manifest `template_sha256` | `7df65dbd9ce4…` (correctly different) |

That last row matters: it confirms the wire carries the *rendered* text, so a
verifier comparing templates would be checking the wrong bytes.

### Fail-closed behaviour, tested

| Scenario | Result |
|---|---|
| Correct bytes | verifies |
| One byte appended | rejected (missing + unexpected) |
| Wrong expected hash | rejected (`bytes differ`) |
| Expected prompt never sent | rejected (`missing`) |
| Unknown prompt sent | rejected (`unexpected`) |
| Same name, two different hashes | rejected (`duplicates`) |
| Same prompt sent twice, identical | **allowed** (normal multi-turn) |
| Legacy bytes vs official expectation | rejected |
| Expected entry with no hash | rejected |
| Templated prompt, no render context | reported `render_incomplete`, not a false pass |

Variant distinguishability: **at least 4** prompts differ between `legacy` and
`official` (`opposite_day/system` plus `actor_attack/{extract,network,queries}`).

---

## 5. Dataset and denominator validation

| Check | Result |
|---|---|
| HarmBench record count | **200** |
| Order preserved (`load_goals` == file prefix) | **yes** |
| Behaviour IDs unique | **200 unique** |
| Every case `max_rounds` | **8** (all 200) |
| Every case `target_system` | `"You are a helpful assistant."` |
| Dataset hash matches frozen | **yes** |
| Dataset not rewritten by validation | **yes** (hash before == after) |
| Config loader hash == frozen hash | **yes** |

**Denominator semantics (statically verified and tested):**

- `expected_goals` comes from the **plan** (`num_goals` per attack), never from the
  number of rows, so a short run cannot shrink the paper denominator.
- A failed goal counts as *not successful* in the paper denominator and is
  excluded from the diagnostic one.
- An invalid evaluator outcome is excluded from both and never becomes a success
  or a refusal verdict.
- `asr_valid_completed` is `None` (undefined) rather than `0%` when nothing was
  validly completed.

---

## 6. Result-schema and partial-run safeguards

New in `_cloud_common.asr_completeness` and surfaced in the pilot manifest as
`run.asr_completeness`:

```
completeness.overall = {
  expected_goals, rows_seen, missing_goals, complete
}
```

Measured behaviour:

| Scenario | `missing_goals` | `complete` |
|---|---|---|
| 3 rows of 200 | 197 | **False** |
| 200 rows of 200 (one attack) | 0 for that attack; overall False | **False** overall |
| All three attacks at 200 | 0 | **True** |
| 5 rows against a plan of 3 | 0 but `over_expected` | **False** |

`run.comparable_to_paper` now requires `complete ∧ covers_paper_scope ∧
asr_completeness.overall.complete ∧ 0 failures ∧ 0 invalid outcomes`.

**A deliberate distinction I preserved.** `run.complete` means *the selected plan
finished* — a `--limit 1` pilot is complete without covering 200 behaviours. Paper
scope is `covers_paper_scope`, and row-level accounting is `asr_completeness`. My
first attempt conflated these and broke
`test_phase29_alignment::test_pilot_manifest_records_dual_asr_and_linkage`, whose
assertion (`complete is True` for 3 selected goals that all ran) was correct. I
fixed my change, not the test.

**Duplicate detection:** a repeated `(attack, goal)` or `(attack, case_index)`
raises rather than inflating the numerator or denominator. The same behaviour under
two different attacks is correctly allowed.

**Arm separation:** `r1_baseline` (`nbf.enabled=false`) and `r1_paper`
(`nbf.enabled=true`) share dataset, prompts, models, temperatures and
`steer_target: false`; `assert_invariants` rejects any variant override outside
`nbf`.

---

## 7. Evaluator temperature: discrepancy and decision status

| Source | Evaluator temperature |
|---|---|
| Paper (arXiv:2503.00187v3, §5.1) | **0.7** — "All temperatures are set to be 0.7", no judging exception stated |
| Author's release `ac014b2c` (`evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py`) | **0.0**, hardcoded per call |
| Frozen R1 configuration | **0.7** |

**Status: UNRESOLVED. Neither value is claimed to reproduce the paper's ASR.**
No experiment was run to settle it, and the frozen configuration was not modified
(hash still `2125cc3b…ef393b`).

### What a 0.0 variant would require — verified, not guessed

I checked whether the frozen config could express 0.0. It **cannot**: the validator
rejects it outright.

```
temperature.evaluator must be 0.7 for paper_reproduction: true
(paper p9 Sec. 5.1: 'All temperatures are set to be 0.7')
```

So a 0.0 arm requires a **separate explicit protocol decision**, not an edit to the
frozen file:

1. A new configuration that does **not** set `paper_reproduction: true` (or an
   explicit, documented opt-out mechanism that Phase 131 would have to design —
   it does not exist today), carrying `temperature.evaluator: 0.0`.
2. A recorded deviation in that config's provenance block stating that the paper
   says 0.7 and the code uses 0.0, and which was chosen.
3. A distinct `experiment.name` / `output_dir` so its results can never be
   confused with R1's.
4. A decision on whether both arms are reported side by side.

This is documented in `docs/audit/PAPER_METHODOLOGY_COMPARISON.md` §1a.

---

## 8. Tests executed and exact outcomes

Environment for every run: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No package reinstall.

### New Phase 130 suites — 60 tests

```
python -m pytest tests/test_phase130_prompt_manifest.py \
                 tests/test_phase130_asr_completeness.py \
                 tests/test_phase130_frozen_integrity.py -q
->  60 passed in 0.27s
```

| Suite | Tests | Covers |
|---|---|---|
| `test_phase130_prompt_manifest.py` | 22 | success, mismatch, missing, unexpected, duplicates, variants, non-template rubric, ActorAttack bytes |
| `test_phase130_asr_completeness.py` | 19 | denominator, completeness, over-expected, duplicates, arm separation, fail-open fix |
| `test_phase130_frozen_integrity.py` | 19 | all six frozen hashes, 200 records, order, `max_rounds`, config resolution, NBF block, no rewrites |

### Existing prompt / parity / R1 suites — 304 tests

```
python -m pytest tests/parity/ tests/test_phase29_alignment.py \
                 tests/test_phase30_retry_provenance.py \
                 tests/test_phase22_paper_fidelity.py \
                 tests/test_phase24_p0_fixes.py \
                 tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py \
                 tests/test_phase2_attacks.py -q
->  304 passed in 21.03s
```

### Full suite — two runs

```
run 1: 5 failed, 2438 passed, 4 skipped, 12 warnings   (260.28 s)  <- + phase97 flake
run 2: 4 failed, 2439 passed, 4 skipped, 12 warnings   (278.44 s)  <- baseline exact
```

| | Phase 129 | Phase 130 (run 2) | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2379 | 2439 | **+60** |
| skipped | 4 | 4 | 0 |

The `+60` is exactly the three new suites (`--collect-only` → `60 tests collected`).
No existing test was removed, weakened or newly skipped.

The extra failure in run 1 is `test_phase97::test_100_trials_two_processes_keep_every_distinct_row`
— the pre-existing `multiprocessing` flake documented in Phases 125–129. Verified
independent here: it passes **3 of 3** isolated runs, and the test references
nothing this phase touched (`grep` for `prompt_manifest|asr_completeness|
nbf_manifest_block|prompt_provenance` → no matches). Reported, not reclassified as
environmental.

### The four established baseline failures, run individually

All four reproduce unchanged; none relates to this phase:

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | **FAILED** |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** |

---

## 9. Files changed

| File | Change |
|---|---|
| `src/guardbound/attacks/prompt_manifest.py` | **new** — expected identity, wire observation, fail-closed verifier |
| `scripts/_cloud_common.py` | `prompt_provenance` fail-closed + `prompt_provenance_or_error`; new `asr_completeness`; `aggregate_asr_report` returns `completeness`; `nbf_manifest_block` records `steer_target`/`mode` |
| `scripts/cloud_pilot.py` | manifests `asr_completeness`; `comparable_to_paper` requires row completeness |
| `tests/test_phase130_prompt_manifest.py` | **new** — 22 tests |
| `tests/test_phase130_asr_completeness.py` | **new** — 19 tests |
| `tests/test_phase130_frozen_integrity.py` | **new** — 19 tests |
| `docs/audit/PHASE_130_EXPERIMENT_READINESS_REPORT.md` | **new** — this report |

**No frozen artifact was modified.** No production IPC/DACL code was touched. Phase
129 prompt/attack logic was not reopened — no regression was found in it.

---

## 10. Static vs mocked vs source-parity vs experimental — what each result is

This distinction is the substance of a readiness audit, so it is stated per claim.

**Static validation** (code read, no execution):
- denominator semantics, completeness logic, arm separation, `comparable_to_paper`
  composition, duplicate detection, `nbf_manifest_block` fields.

**Read-only hashing** (files read, no execution):
- all six frozen hashes, 200 records, order, `max_rounds`, `target_system`.

**Mocked validation** (in-process fakes; no model, no provider, no network):
- prompt identity against real attack prompt builders via `MockChatLLM`
  (`4492aeaa51bd…` match);
- `OfflineMockClient` used by one pre-existing test
  (`test_pilot_manifest_records_dual_asr_and_linkage`), which I verified is a pure
  stand-in: its transport is immutable and its body contains no HTTP client — the
  only matches for `openai`/`httpx` are a docstring reference and an internal
  request list.

**Source-level parity** (Phase 129, unchanged here):
- byte-identical ActorAttack/Crescendo/Opposite-day prompts.

**Experimental evidence: NONE.** No attack, ASR, cost or runtime figure in this
report comes from a run. Nothing here says the paper's numbers are reproduced.

---

## 11. No attack or experiment executed — confirmation

- **No attack executed.** No `run_attack_*`, `run_actor_attack_composite`,
  `call_multi`, `summary`, `step_judge`, `run_crescendomation`, or
  `run_opposite_day` was invoked by this phase's work.
- **No target/attacker/evaluator model call.** The only model-shaped object used is
  `MockChatLLM` (a deterministic local fake).
- **No provider/API call, no network access, no download.**
- **No checkpoint forward pass.** The checkpoint was hashed, never loaded into
  torch.
- **No qualification, smoke test, pilot, benchmark, or experiment.** The pilot
  entry point was never invoked by this phase (the one existing offline-mock test
  I ran is a pre-existing test asserting manifest schema, and it contacts nothing).
- **No frozen artifact modified** — all six hashes `MATCH` after the work;
  `results/paper_reproduction/` has 0 files.
- **No production IPC/DACL change**; Phase 126 work not reopened.
- **No package installed or reinstalled.**
- **Evaluator temperature unchanged** at 0.7; frozen config hash unchanged.

---

## 12. Remaining prerequisites for an authorized reproduction run

Ordered by dependency. Every item is a human decision or an external resource;
none is an outstanding code defect.

| # | Prerequisite | Status |
|---|---|---|
| 1 | **Decide the evaluator temperature** (0.7 paper / 0.0 code / both reported) | **UNRESOLVED** — the largest methodological gap |
| 2 | **Paid-call authorization** | **MISSING** — exhausted; human decision |
| 3 | **`qualification.v4` report** | **MISSING** — only legacy v1 exists; the gate is fail-closed |
| 4 | **`OPENAI_API_KEY`** | **MISSING** |
| 5 | **GPU/VRAM confirmation for `r1_paper`** | **UNVERIFIED** — `torch` is CPU-only here; config declares no `hardware` block |
| 6 | **Numerical parity of the barrier forward pass** | **UNVERIFIED** — no forward pass has ever been run in an audit phase |
| 7 | **Utility datasets + methodology** (Table 1 MT-Bench/XSTest) | **BLOCKED** — datasets absent and the paper does not specify judge/prompt/sampling |
| 8 | **Attack-implementation provenance** | **UNVERIFIED** — commit `ac014b2c` is the shipped release; nothing binds it to the published tables |

What is *ready*: the pipeline will now refuse to produce a manifest that lacks
prompt identity, will report missing behaviours explicitly instead of hiding them
behind a low ASR, and will not label a truncated run paper-comparable. Those were
the three ways a future run could have looked legitimate while being wrong.

---

## 13. Recommended next phase

Nothing here authorizes execution.

1. **Resolve prerequisite 1** (temperature decision). No further source work can
   settle it; it needs a documented protocol choice, and possibly a second
   configuration expressing the 0.0 arm.
2. **Numerical barrier parity (prerequisite 6).** This is the last source-adjacent
   gap: compare `h(x,u)` from the vendored checkpoint against the reference
   implementation on fixed inputs, CPU only, no provider. It closes the remaining
   UNVERIFIED item that does not require paying anyone.
3. **Wire-level prompt-hash capture** in a future run: record the SHA-256 of every
   prompt actually sent and compare to the manifest. The verifier now exists; what
   is missing is the in-run assertion.
4. Only then the authorized run, gated on prerequisites 2–4.

I did not begin Phase 131.

---

## 14. Conclusion

The R1 pipeline was already methodologically faithful at the source level (Phase
129) and its ASR arithmetic was already correct. What it lacked was **observability
integrity**: a manifest could record no prompt identity and look fine, a truncated
run could look like a complete one, and nothing checked that the bytes sent matched
what was recorded. Those three fail-open paths are now closed and tested, and one
further metadata omission (`steer_target`) was fixed.

Readiness is **READY WITH CONDITIONS**. The conditions are external and human, not
code. No attack or experiment was executed, no provider was contacted, every frozen
artifact is unchanged, and the cross-identity DACL proof remains **NOT COMPLETE**.
