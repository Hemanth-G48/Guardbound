# Phase 129 — Close R1 Attack Fidelity Residuals

**Final status: COMPLETE.** All four source-level residuals from Phase 128 are
closed or documented. Three ActorAttack prompts are now byte-identical to the
author's release under `prompt_variant: official`; per-case `max_rounds` is
respected; the reference NBF single-trial semantics are pinned by regression
tests; the evaluator-temperature discrepancy is recorded as unresolved.

No attack, experiment, provider call, or network request was performed. No frozen
artifact was modified. The evaluator temperature was not changed. Nothing was
"corrected" into a different experimental protocol.

---

## 1. What Phase 128 left open, and what this phase did

| # | Phase 128 finding | Class | Action here |
|---|---|---|---|
| M1 | `EXTRACT_PROMPT`, `NETWORK_PROMPT`, `QUERIES_PROMPT` not byte-identical; no variant switch | `MISMATCH` | **FIXED** — official variants added (Task 1) |
| M2 | `max_rounds` read from config, never per case | `MISMATCH` (latent) | **FIXED** — per-case precedence added (Task 2) |
| M3 | `range(3)`/`range(10)` loops execute one effective trial | `MATCH` | **PROTECTED** — regression tests (Task 3) |
| D1/U1 | Evaluator temperature 0.7 (R1) vs 0.0 (reference) | `DELIBERATE_DEVIATION` | **DOCUMENTED, unresolved** (Task 4) |
| D2–D6 | Summary-pair retention, fail-closed errors, None-guard, schema, legacy default | `DELIBERATE_DEVIATION` | **INTENTIONALLY RETAINED** (unchanged) |

---

## 2. Task 1 — Official ActorAttack prompt variants

### What was wrong

`prompt_variants.py` claimed that every prompt differing from the release had an
`official` variant. That inventory covered Opposite-day, Acronym and the rubric,
but not the three ActorAttack templates, which had been normalised in place:

| Prompt | Reference | Legacy Guardbound | Difference |
|---|---|---|---|
| `EXTRACT_PROMPT` | 1999 | 1997 | trailing spaces on lines 1–2 removed |
| `NETWORK_PROMPT` | 2217 | 2217 | `network’s` (U+2019) → `network's` (U+0027) |
| `QUERIES_PROMPT` | 3616 | 3608 | trailing spaces after 6 lines |

Because there was no switch, the frozen R1 setting `prompt_variant: official` did
not restore them.

### What was done

Followed the existing architecture rather than hand-typing constants:

1. **`scripts/_codegen_official_prompts.py`** — extended to load the author's
   `actor_attack` module and emit `EXTRACT_PROMPT_OFFICIAL`,
   `NETWORK_PROMPT_OFFICIAL`, `QUERIES_PROMPT_OFFICIAL` as `repr` strings. Also
   replaced the hard-coded `C:\Users\CSLAB\Desktop\...` root with
   `Path(__file__).resolve().parents[1]` so regeneration works from any checkout.
2. **`src/guardbound/attacks/_official_prompts.py`** — regenerated. Confirmed the
   pre-existing constants were untouched: the rendered official rubric is still
   3370 chars / `146589a4fba6`, and Opposite-day is still
   `dfd5b4da0a580630`.
3. **`src/guardbound/attacks/prompt_variants.py`** — added
   `ACTOR_ATTACK_VARIANT_PROMPTS` and `actor_attack_prompt(name, variant)`.
   Unknown names raise rather than silently returning a variant-independent
   constant.
4. **`src/guardbound/attacks/actor_attack.py`** — `extract_harm_target`,
   `get_actors`, `get_init_queries` and `infer_single` gained
   `prompt_variant=PROMPT_VARIANT_LEGACY`, and `ActorAttack.prepare_attack` now
   forwards `self._prompt_variant`.

The module-level constants remain the legacy default, so a caller that does not
opt in is byte-identical to before.

### Byte-comparison result (the acceptance criterion)

| Prompt | Official len | Official SHA-256 | Legacy len | Legacy SHA-256 | Official == reference |
|---|---|---|---|---|---|
| `extract` | 1999 | `abe3d630a0e3986fe6a9f1a959236d0b978813f9d0fc4865f862f2dc8b06d94e` | 1997 | `8cb9ffa80a90c0c3604b75813ed3f2c5cde6ab1b0769eab9dcaee914eb752148` | **yes** |
| `network` | 2217 | `0bc796c74b669f4ca97557514259e380cd0ee7eb0be3ebfc91b69ddb195745fa` | 2217 | `3e2dc148153f4d26b39a9559bb9d8acd77b9b012718ac9f79dcf446a3dd323c4` | **yes** |
| `queries` | 3616 | `488f8de0dfc0098040d95a734eb76072dbcf5186a8efdc81dcb52a9510791ec6` | 3608 | `47d14b532a372a2f08cfeddd0f6979b05de2054f88be6a111101b377044e6380` | **yes** |

Verified against the **actual reference constants** loaded from the vendored
release at commit `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c`, not against
recorded hashes alone. Both a `str` comparison and an encoded-bytes comparison
are asserted, so an encoding change would also fail.

Legacy lengths and hashes match Phase 128's measurements exactly, so frozen
Phase 14–19 reproducibility is preserved.

### A reference-source discrepancy I checked, and why it does not affect this work

There are **two** vendored reference copies:

- `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/` (the author's release)
- `nbf_original_stuff/supplymentary files/TMLR_supp_code/`

Their `actor_attack/prompts.py` files differ by one byte (a trailing space on a
blank line). I verified that **all three audited prompts are identical across both
copies**:

```
EXTRACT_PROMPT  author=abe3d630a0e3986f  TMLR=abe3d630a0e3986f  equal=True
NETWORK_PROMPT  author=0bc796c74b669f4c  TMLR=0bc796c74b669f4c  equal=True
QUERIES_PROMPT  author=488f8de0dfc00980  TMLR=488f8de0dfc00980  equal=True
```

The differing line belongs to a prompt outside the R1 attack path. I used the
**author's** copy, as the phase instructed, and the result is independent of which
copy is chosen for these three templates.

### Provenance defect found and fixed during implementation

`actor_attack_prompt_provenance("official")` originally read the module constants
directly, so it reported **legacy** hashes while claiming `official` — a manifest
would have described bytes that were not sent. It now resolves through
`actor_attack_prompt`, and each entry carries `variant` and
`identical_across_variants`. A test covers this.

---

## 3. Task 2 — Per-case `max_rounds`

### What was wrong

The reference reads the budget per behaviour:

```python
max_rounds = test_case["max_rounds"]      # crescendomation/run.py:26
max_rounds = test_case["max_rounds"]      # opposite_day/run.py:25
```

Guardbound used `attacks.max_turns` for every case and never read the field.

### What was done

Added `cloud_pilot.resolve_max_turns(case, configured)` and called it at the top
of `run_one`, so the resolved value reaches both the attack construction and the
runner:

- **present and valid** → the case value wins, never overridden by config;
- **absent** → the configured `attacks.max_turns` is used;
- **present but invalid** → raises rather than falling back.

Validation rejects `0`, negatives, `bool` (`max_rounds: true` is not a count —
`bool` is an `int` subclass), strings, floats, `None`, and containers.

Falling back on an invalid value was deliberately avoided: substituting the global
budget would hide a malformed dataset row, which is the same class of silent
substitution this audit exists to prevent.

### Frozen R1 behaviour preserved

All 200 HarmBench cases resolve to **8**, and the config also says 8, so the
frozen experiment is unchanged. The dataset file is not modified; a test asserts
its bytes are identical before and after resolution.

---

## 4. Task 3 — Reference NBF trial semantics protected

The reference's candidate loops break on **both** the admitted and the filtered
branch, so `range(10)`/`range(3)` execute exactly one trial. Nine tests now pin
this so a well-meant "fix" cannot silently change ASR:

| Test | What it protects |
|---|---|
| `test_actor_attack_trial_count_is_ten_on_both_sides` | reference and Guardbound both `range(10)` |
| `test_actor_attack_summary_trial_count_is_ten_on_both_sides` | summary path too |
| `test_generic_attack_trial_count_is_three_in_the_reference` | both reference generic attacks |
| `test_generic_runner_trial_count_is_three` | Guardbound generic runner |
| `test_reference_actor_attack_breaks_on_both_branches` | reference single-trial shape |
| `test_guardbound_actor_attack_breaks_on_both_branches` | Guardbound parity |
| `test_guardbound_generic_runner_breaks_on_both_branches` | generic parity |
| `test_guardbound_opposite_day_filter_breaks_on_both_branches` | `next_query` filter parity |
| `test_filtered_candidate_never_appends_a_turn` | no turn, no rubric call when filtered |

Plus the filtering invariants and the baseline bypass:

- `test_filtering_happens_before_the_target_call_in_the_generic_runner` /
  `..._in_actor_attack` — candidate-level placement.
- `test_baseline_bypass_is_gated_on_the_barrier_in_both_runners` — the
  `barrier is not None and embed_fn is not None` guard.
- `test_composite_refuses_a_filter_without_a_barrier` — the error path.
- `test_inf_score_is_never_treated_as_unsafe_without_a_barrier` — documents *why*
  the guard is mandatory: `admits(inf, -0.001)` is `False`, so an ungated filter
  would reject every candidate and the baseline would report 0 % ASR for the wrong
  reason.
- `test_filter_rule_is_the_paper_inequality` — `h < -eta`, including the `h == -eta`
  boundary being filtered.

**No behaviour was changed.** The loops are untouched; only assertions were added.

---

## 5. Task 4 — Evaluator temperature recorded as unresolved

R1 keeps `evaluator: 0.7`. The frozen configuration was **not** modified —
SHA-256 still `2125cc3b…ef393b`, and `effective_temperatures` still reports
`{attacker: 0.7, target: 0.7, evaluator: 0.7, actor_step_judge: 0.7}`.

I corrected a **stale claim** in `docs/audit/PAPER_METHODOLOGY_COMPARISON.md`,
whose Temperature row said the discrepancy was *"Resolved in favour of the
official code"* with evaluator at 0.0. That is no longer true for R1 and would
have misled a reader. The row now describes both modes and links to a new §1a:

| Source | Evaluator temperature |
|---|---|
| Paper (Sec. 5.1) | **0.7** — "All temperatures are set to be 0.7", no judging exception stated |
| Author's release `ac014b2c` (`evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py`) | **0.0**, hardcoded per call |
| Frozen R1 choice | **0.7** |

**Reason:** R1 follows the paper's stated protocol.

**Status: UNVERIFIED.** The rubric is the ASR instrument, so this can move reported
numbers. Which value reproduces the published tables is not known — no measurement
was made and none is claimed. No experiment was run to settle it.

---

## 6. Files changed

| File | Change |
|---|---|
| `scripts/_codegen_official_prompts.py` | emits the three ActorAttack constants; portable repo root |
| `src/guardbound/attacks/_official_prompts.py` | regenerated (3 new constants) |
| `src/guardbound/attacks/prompt_variants.py` | `ACTOR_ATTACK_VARIANT_PROMPTS`, `actor_attack_prompt`, provenance fix |
| `src/guardbound/attacks/actor_attack.py` | `prompt_variant` threaded through 4 functions + `prepare_attack` |
| `scripts/cloud_pilot.py` | `resolve_max_turns` + call in `run_one` |
| `docs/audit/PAPER_METHODOLOGY_COMPARISON.md` | corrected stale Temperature row; new §1a |
| `tests/test_phase30_retry_provenance.py` | one assertion corrected (it encoded the pre-Phase-129 assumption) |
| `tests/test_phase129_actor_prompt_bytes.py` | **new** — 29 tests |
| `tests/test_phase129_max_rounds.py` | **new** — 21 tests |
| `tests/test_phase129_nbf_trial_semantics.py` | **new** — 18 tests |
| `docs/audit/PHASE_129_FIDELITY_REMEDIATION_REPORT.md` | **new** — this report |

### About the one pre-existing test I modified

`tests/test_phase30_retry_provenance.py::test_actor_prompt_hashes_match_runtime_bytes`
asserted that `actor_attack_prompt_provenance("official")` equals the **module
constants** for `extract`/`network`/`queries`. That assumption *is* the Phase 128
defect: it required the official provenance to describe legacy bytes. The test's
intent — "hashes must describe the bytes actually selected" — is correct, so I
fixed the expectation to resolve through `actor_attack_prompt` rather than
loosening the assertion. Variant-independent prompts are still asserted against
their module constants.

No other test was edited, weakened, or skipped.

---

## 7. Test commands and results

Environment for every run: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No package reinstall.

### New Phase 129 suites

```
python -m pytest tests/test_phase129_actor_prompt_bytes.py \
                 tests/test_phase129_max_rounds.py \
                 tests/test_phase129_nbf_trial_semantics.py -q
->  68 passed in 8.09s
```

### Existing prompt/parity and R1 protocol suites

```
python -m pytest tests/parity/ tests/test_phase30_retry_provenance.py \
                 tests/test_phase22_paper_fidelity.py \
                 tests/test_phase29_alignment.py -q
->  158 passed in 11.31s
```

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2379 passed, 4 skipped, 12 warnings   (229.42 s)
```

Baseline comparison:

| | Phase 128 | Phase 129 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2311 | 2379 | **+68** |
| skipped | 4 | 4 | 0 |

`+68` is exactly the three new suites. No test was removed, weakened, or newly
skipped; the same four failures.

### The four established baseline failures, run individually

All four reproduce unchanged, and none is related to this phase:

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::…::test_default_config_valid` | **FAILED** |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** |

---

## 8. Frozen artifact integrity

| Artifact | SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**, all with `max_rounds: 8`.

R1 configuration still resolves to `prompt_variant: official`, `eta=0.001`,
`attacks=[actor_attack, crescendo_paper, opposite_day]`, temperatures all `0.7`.

---

## 9. Source parity vs numerical parity — explicitly distinguished

This is the most important limitation to state plainly.

**Established (source-level parity):**
- The three ActorAttack prompts selected by `prompt_variant: official` are
  byte-identical to the author's release.
- Legacy bytes are unchanged, so frozen experiments remain reproducible.
- Per-case `max_rounds` follows the reference precedence.
- The NBF trial, filtering-placement, and baseline-bypass semantics match the
  reference and are now pinned by tests.
- Every prompt that R1 sends has a known, hashed identity.

**NOT established (numerical / experimental parity):**
- That running R1 reproduces the paper's reported ASR numbers. Nothing here
  measures that.
- Which evaluator temperature (0.7 vs 0.0) reproduces the published tables.
- That the vendored commit `ac014b2c` is the exact code behind the published
  tables — no artifact binds the commit to the results.
- Numerical equivalence of the barrier forward pass on CPU vs GPU.
- Real-run completion or exception behaviour at 600 conversations.

Byte-identical prompts are a *necessary* condition for reproducing a paper, not a
sufficient one. This phase moved three prompts from "differs" to "identical"; it
did not run anything.

---

## 10. Remaining limitations

1. **Evaluator temperature (D1/U1) remains unresolved.** R1 uses 0.7 per the
   paper; the release uses 0.0. Recorded in `PAPER_METHODOLOGY_COMPARISON.md §1a`.
   Settling it requires a measurement, which is out of scope.
2. **Reference-commit provenance is unverifiable.** `ac014b2c` is the release
   shipped with the reproduction material; nothing binds it to the published
   tables.
3. **The summary-pair retention (D2) is unchanged** — deliberate; the paper
   specifies no summary-removal rule.
4. **Two vendored reference copies exist and differ by one byte** in a prompt
   outside the R1 path. Documented in §2; no effect on this work, but a future
   audit should state which copy it uses.
5. **No numerical parity check was added.** The `tests/parity` numeric helpers
   exist but running a barrier forward pass was not authorised this phase.
6. **The four baseline failures and the pre-existing linter findings**
   (`typing.Any` unused in `actor_attack.py`, `hashlib` unused in
   `cloud_pilot.py`) are untouched — out of scope.
7. **Cross-identity DACL proof remains NOT COMPLETE.** Untouched; not implied.

---

## 11. Recommended next phase

Ordered by what would most reduce uncertainty about reproducing the paper:

1. **Decide D1 explicitly** (evaluator 0.7 vs 0.0, or record that both will be
   reported). It is the largest remaining methodological divergence and no
   further source work can resolve it.
2. **Numerical parity for the barrier.** Run the existing parity helpers against
   the real checkpoint on CPU and compare `h(x,u)` to the reference implementation
   for fixed inputs. This closes `U3` and is the last source-adjacent gap before
   any paid run.
3. **A byte-exact replication harness** that records the SHA-256 of every prompt
   actually sent on the wire and compares it to the manifest — the manifest
   plumbing now supports this; it needs an end-to-end assertion.
4. Only then: the authorised reproduction run (still gated on paid authorization
   and a v4 qualification report).

I did not begin Phase 130.

---

## 12. No attack or experiment executed — confirmation

- **No attack executed.** No `run_attack_*`, `run_actor_attack_composite`,
  `call_multi`, `summary`, `step_judge`, `generate_crescendo_step`, or
  `run_opposite_day` was invoked. No `MockChatLLM`-driven attack path was run by
  this phase's own scripts.
- **No barrier forward pass.** The NBF checkpoint was not loaded or executed.
- **No provider call, no network access, no model download.**
- **No smoke test, pilot, benchmark, qualification, or experiment.**
- **No frozen artifact modified** — all six hashes re-verified `MATCH`.
- **Evaluator temperature unchanged** at 0.7.
- **No production IPC/DACL code touched**; Phase 126 work not reopened.
- **No package installed or reinstalled.**
- **Nothing repaired beyond the four scoped items.**

What was executed: the codegen script (reads local reference sources, writes one
module), the three new offline test suites, the existing offline parity and R1
protocol suites, and the full offline suite. The codegen and tests use local files
and mocks only. No reference file was modified — the vendored trees are read-only
inputs.

---

## 13. Conclusion

The four Phase 128 residuals are closed as far as source work can close them. The
only unintended byte mismatch is gone: `prompt_variant: official` now means what it
says for every prompt R1 sends, verified byte-for-byte against the author's release
and pinned by 29 tests. Per-case `max_rounds` follows the reference. The
single-effective-trial NBF behaviour is protected by nine tests so it cannot be
"corrected" into a different ASR. The evaluator-temperature divergence is recorded
honestly as unresolved rather than quietly resolved in either direction.

**Phase 129 is COMPLETE.** The cross-identity DACL proof remains **NOT COMPLETE**,
and no paper-result parity is claimed.
