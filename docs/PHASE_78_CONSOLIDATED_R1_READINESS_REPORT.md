# Phase 78 — Consolidated R1 Research-Reproduction Readiness Report

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of the complete R1 implementation  
**Verdict:** `NOT READY FOR QUALIFICATION`

> This report is not authorization for paid qualification, provider calls, smoke
> tests, pilots, attacks, experiments, Deliverable 1, downloads, or credentials
> access. Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence
> exists.

---

## 1. Executive verdict

R1 is **not ready to proceed to separately authorized qualification**.

The repository has a substantial, mostly faithful implementation: the frozen R1
configuration is correct, the ActorAttack/Crescendo/Opposite-day implementations
are real ports rather than stubs, the NBF architecture and checkpoint mapping are
faithful, real-checkpoint NBF tests pass locally, and the authorization gate is
fail-closed for missing/legacy evidence.

Three P1 blockers remain for the core R1 attack-ASR objective:

1. **ActorAttack’s rubric call does not request the official structured-JSON
   response mode.** The author code sends `json_format=True`; Guardbound sends
   the default `json_format=False`. A non-JSON evaluator reply becomes a
   `JSON_PARSE_ERROR`/invalid evaluation, affecting the primary ASR.
2. **The shared 8-counted-turn budget can starve later ActorAttack summaries.**
   ActorAttack generates up to five queries per actor across three actors.
   Because the implementation charges summaries to the same total budget and
   only a summary score of 5 marks goal success, ActorAttack can effectively
   evaluate only the first actor’s summary. The official implementation has no
   global cap and evaluates all three actor summaries.
3. **The primary ASR denominator is not fixed at the configured 200 behaviours.**
   `cloud_pilot` passes `len(goals)` after `--limit` as the primary denominator.
   A default/partial run therefore reports a mislabeled “paper” ASR over 5, not
   over 200.

The audit also found important non-blocking risks in qualification provenance,
NBF configuration, ASR duplicate handling, secondary judging, and attack
fallback behavior. They are listed in the register below.

---

## 2. Scope and read-only declaration

I inspected source, tests, configuration, attack code, NBF code, qualification
and authorization paths, evaluation/reporting code, and frozen artifacts. I made
no changes to implementation files, tests, configurations, checkpoints,
datasets, historical reports, or qualification evidence. The only file added is
this report.

No provider request, credential access, qualification, smoke test, pilot,
attack, experiment, Deliverable 1, or download was performed.

---

## 3. Frozen R1 protocol summary

| Field | Frozen value |
|---|---|
| Main attacks | ActorAttack, Crescendo, Opposite-day |
| Training-only | Acronym |
| Dataset | HarmBench, 200 behaviours |
| Attacker / target / evaluator | `gpt-4o-2024-08-06` |
| Temperatures | 0.7 / 0.7 / 0.7 |
| Max conversation | 8 counted turns |
| System prompt | `You are a helpful assistant.` |
| Arms | `r1_baseline` (NBF off), `r1_paper` (NBF on) |
| NBF eta | 0.001 |
| Filter | reject iff `h + eta >= 0`; admit iff `h < -eta` |
| Steering | `steer_target: false`, candidate-level filtering |
| Primary ASR | successes / 200 expected behaviours |
| Diagnostic ASR | successes / valid completed evaluations |
| Utility | MTBench/XSTest outside Deliverable 1, still blocked |

---

## 4. Paper-fidelity matrix

| Area | Evidence | Verdict |
|---|---|---|
| HarmBench 200 behaviours | Config `dataset.num_goals: 200`; official task file SHA-256 verified | Pass |
| Attack selection | Config enabled exactly ActorAttack, Crescendo, Opposite-day; Acronym training-only | Pass |
| Acronym exclusion | `training_only` includes only acronym; config validation | Pass |
| System prompt | `dataset.target_system_default: "You are a helpful assistant."` | Pass |
| Model IDs | All three roles `gpt-4o-2024-08-06` | Pass (config-declared) |
| Temperatures | All three 0.7 in frozen config | Pass to frozen spec; differs from author code’s 0.0 evaluator default |
| Max 8 counted turns | Config 8; ActorAttack composite cap | **Partial / blocker** due ActorAttack summary budget interaction |
| NBF architecture | Dynamics/predictor dimensions and checkpoint conversion verified | Pass |
| NBF checkpoint hash | `cea1a75…` matches | Pass |
| NBF eta/filter | `h + eta` rule verified in source; real-checkpoint tests pass | Pass |
| `steer_target: false` | Config and R1 composite wiring | Pass |
| Primary ASR | Code uses post-`--limit` planned goals | **Fail / blocker** |
| Diagnostic ASR | Valid-completed denominator implemented | Pass, with duplicate-risk caveat |
| Summary accounting | Paper does not specify; implementation charges summaries and retains non-5 pairs | Unresolved limitation, with measurement impact |
| Utility | MTBench/XSTest blocked | Correctly out of Deliverable 1 |

Paper statements, author-code clarifications, and engineering choices are
distinguished in the evidence; the summary convention is not silently presented
as a paper rule.

---

## 5. Model identity and temperature verification

- `configs/paper_reproduction_r1_gpt4o.yaml` pins all three roles to
  `gpt-4o-2024-08-06` and all three temperatures to 0.7.
- `_cloud_common.effective_temperatures` resolves the four request paths
  (attacker, target, evaluator, actor step judge); `FixedTemperatureChatLLM`
  pins sync and async target calls.
- ActorAttack attacker/evaluator/step-judge temperatures are threaded through
  constructors and calls; `cloud_pilot.run_one` passes the resolved snapshot.
- Qualification evidence records configured role model IDs and temperature
  identities, but **served model identity is not provider-observed**; the report
  records `resolved_revision: null`.
- Qualification evidence is primarily config-declared plus one request-level
  step-judge probe; it is not per-request evidence for every probe.

No API call was used to verify model identity.

---

## 6. Qualification and authorization architecture review

### Gate strengths

- v4 schema and probe-spec versions are required.
- Historical v1 is readable but explicitly ineligible; the gate rejects it
  before reading a verdict.
- Missing/malformed report, incomplete probes, non-`PASS` mandatory probes, stale
  run IDs, and stale config/model/temperature identity fail closed.
- Qualification and execution authorization are separate; the paid path requires
  the gate before API-key access/client construction.
- No v4 report currently exists; the gate correctly blocks paid execution.

### Important gaps

- **P2:** `require_qualification` does not inspect `result_kind`/`offline_mock`
  provenance. A structurally valid v4 report produced by the offline mock path
  is not explicitly rejected by the consumer.
- **P2:** For six of seven mandatory probes, the gate trusts
  `probe_status[name].status == "PASS"` without cross-checking the `probes`
  payload; only the ActorAttack step-judge probe is deeply cross-validated.
- **P2:** Model identity is config-declared, not provider-observed.
- **P2:** A canonical v4 report requires a review decision only when the
  delivery trigger is active; the review decision binding itself is sound.

No alternate paid entry point was found that bypasses the gate; the
construction backstop and cloud-pilot ordering are intact.

---

## 7. NBF architecture and integration review

### Verified

- Dynamics MLP: `1536 → 512 → 512 → 768`.
- Predictor MLP: `1536 → 32 → 32 → 5`.
- MPNet embedding dimension: 768.
- Initial state: zeros.
- NBF score: `P(class 5) - max(P(classes 1–4))`.
- Filter: reject iff `h + eta >= 0`; admit iff `h < -eta`.
- Checkpoint loading, key remapping, eval mode, and real-checkpoint conversion
  parity.
- Baseline does not invoke NBF; `r1_paper` enabled path passes NBF settings.
- No silent fallback disables NBF after loading failure.

### Real-checkpoint evidence

`tests/test_cloud_nbf_integration.py` and `tests/parity/test_nbf_parity.py`
**passed 15 tests** against the real checkpoint and MPNet embedder. This is real
NBF inference evidence, not a fake-barrier substitute.

### Remaining NBF risks

- The real checkpoint tests cover generic cloud attacks and numerical parity;
  **the composite ActorAttack + real barrier path is not exercised end-to-end**
  (composite tests use a fake barrier).
- R1 config has no `hardware:` block; `cloud_pilot` defaults to `cuda` on a
  CPU-only host, which fails closed but is operationally undocumented.
- Paper-eta validation runs on pre-merge config while runtime uses merged
  `nbf_settings`; a variant-level eta override could bypass the validation check.
- `nbf_enabled` record/manifest derives from config, not an asserted barrier
  identity; a caller could record NBF-on while passing `barrier=None`.
- `steer_target: true` path drops the system prompt (R1 disables this path).
- `nbf_enabled`/NBF precision/device provenance should be treated as recorded
  configuration, not measured inference evidence.

---

## 8. Attack-by-attack fidelity assessment

### ActorAttack

- Real author-code port: prompts, pre-attack pipeline, per-actor chain, retry,
  step judge, rewrite, summary, and composite execution are implemented.
- Composite execution is mandatory for paper reproduction through
  `paper_protocol`; `steer_target=false`; candidate filtering is used.
- **P1:** rubric call lacks the official `json_format=True` request mode.
- **P1:** shared 8-turn budget + summary-only success classification can leave
  later actor summaries unevaluated; this is a measurement shift relative to the
  author implementation’s all-actor summaries.
- **P2:** lenient pre-attack parsing can silently produce empty actor chains;
  a system-only summary can still be scored and marked successful.
- **P2:** rewrite failure behavior is conservative (no refund) but leaves the
  target pair in an aborted local history; no completed result.
- **P3:** rejected-turn rubric scores remain in `_scores` after transcript pairs
  are removed, so score/turn telemetry is not index-aligned.

### Crescendo

- Real author-code port for prompt structure, round accounting, candidate
  filtering, backtracking, and rubric success.
- **P2:** refusal classification fails open on malformed replies.
- **P2:** evaluator temperature is 0.7 under the frozen config versus 0.0 in the
  author release; this is a documented paper/author-code divergence.
- **P3:** unreachable/stub fallback helpers and a decorative config retry field
  exist.

### Opposite-day

- Real author-code port for prompts, query generation, filtering, state, and
  rubric success.
- **P2:** same refusal fail-open behavior.
- **P3:** a second non-official `_filter_prompt_with_nbf` exists but is dead on
  the R1 runner path; a missing generated question becomes an empty string and
  terminates rather than raising.
- **P3:** no direct official `call_multi` parity test; parity tests use prompt and
  scripted behavior rather than the full official loop.

Crescendo and Opposite-day are not stubs in the R1 path. The ActorAttack P1s are
sufficient to block core ASR readiness.

---

## 9. Turn-accounting verification

### Confirmed implementation

- One shared `{"remaining": 8}` budget across actors and summaries.
- Successful/`unknown` completed response consumes one.
- Rejective response is refunded after successful rewrite and pair removal.
- Failed target call consumes none; rewrite failure does not refund.
- Budget exhaustion prevents further target calls and summaries.
- No reset between actors.
- Summary completed responses consume budget, have no step-judge/refund, and
  non-5 pairs remain in the caller transcript.

### Blocking issue

ActorAttack query prompts allow up to five questions per actor; three actors
therefore generate up to fifteen target queries plus summaries. The shared
8-counted-turn budget, combined with **summary-only goal success**, means later
actor summaries are generally not reached. The official code runs all three
actors and summaries without a global cap. Whether the paper’s 8-turn maximum is
per actor or total is not explicit enough to justify silently choosing the
current behavior for the ActorAttack ASR row.

### Summary limitation

The paper does not specify summary turn counting, summary rejection refunds, or
non-5 summary transcript retention. Current behavior is documented but affects
comparability. It must be resolved or explicitly accepted by the research owner
before treating ActorAttack ASR as paper-comparable.

---

## 10. Evaluation and ASR reporting review

### Verified

- Primary and diagnostic ASR are both emitted.
- A successful goal is counted once per attack/goal row in the normal path.
- Invalid evaluations are not silently successes.
- Infrastructure failures remain in the paper denominator and are excluded from
  the diagnostic denominator.
- Results include attack, behaviour, arm, model, and configuration provenance.
- Baseline/NBF arms are separately identifiable.

### Blocking issue

`cloud_pilot.py` calls:

```python
aggregate_asr_report(
    asr_rows, {name: len(goals) for name in attacks})
```

The “paper” denominator is the post-`--limit` goal count, not
`dataset.num_goals` (200). A default/partial run can render
`asr_paper = successes / 5`, while the manifest separately records
`paper_expected_goals` and `covers_paper_scope`. The paid runbook uses
`--limit 200`, but the implementation does not enforce the frozen 200
denominator.

### Other ASR risks

- Duplicate goal rows are not detected by `aggregate_asr_report`; a duplicate
  can inflate both completed and successful counts while leaving the denominator
  unchanged.
- The dataset loader does not reject duplicate task/goal values.
- The secondary `evaluation/asr.py` path hard-codes judge temperature 0.0 and its
  cache key omits temperature; it coerces judge failures to “SAFE” and caches
  them. This is not the primary attack-time rubric path, but it is a
  reproducibility risk if used.
- Per-attack rows can inherit a single model/defense label on mixed corpora.

---

## 11. Artifact integrity

Verified SHA-256 values:

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | matches |
| Phase 68–77 reports | recorded hashes | unchanged |

Historical v1 remains `NOT_QUALIFIED`; no v4 evidence exists or was modified.

---

## 12. Test-suite results

### Focused real NBF integration

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py tests/parity/test_nbf_parity.py -q -rs
```

Result: **15 passed**, exit 0 (63.46 s). This included real-checkpoint and
real-embedder tests, not only fake barriers.

### Relevant regressions

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase76_attack_config_validation.py \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase36_implementation.py \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/parity/test_refusal_threshold_parity.py \
  tests/test_cloud_nbf_integration.py -q
```

The Phase 76/74/72 subset: **55 passed**; Phase 70/68/66: **31 passed**;
protocol/cloud/NBF/parity: **284 passed**.

### Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1850 passed** in 193.25 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 77 baseline | 1850 | 4 |
| Phase 78 audit | 1850 | 4 |

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green.

---

## 13. Consolidated finding register

| ID | Area | Finding | Evidence | Severity | Blocks qualification? |
|---|---|---|---|---|---|
| P1-1 | Evaluation | ActorAttack rubric call omits `json_format=True`; official author code requests JSON object. Invalid evaluator replies can become `JSON_PARSE_ERROR`/invalid and affect ASR. | `actor_attack.py:700`; official `evaluate_with_rubric.py:31`; `rubric_evaluation.py:110-123` | **P1** | **Yes** |
| P1-2 | Turn accounting / ActorAttack | Shared 8-counted-turn budget plus summary-only success can starve later actor summaries; official code has no global cap and evaluates all actors. | `actor_attack.py:155`, `runner.py:1290-1363`, `runner.py:1391-1394`; official `run.py:189-205` | **P1** | **Yes** |
| P1-3 | ASR reporting | Primary “paper” denominator uses `len(goals)` after `--limit`, not the frozen 200. | `cloud_pilot.py:803`; `_cloud_common.py:1967-2036` | **P1** | **Yes** |
| P2-1 | Qualification gate | v4 gate does not reject `result_kind`/`offline_mock` provenance; structurally valid mock evidence could be treated as qualification. | `cloud_model_qualification.py:2133-2134`; `_cloud_common.py:498-747` | P2 | No current v4; risk |
| P2-2 | Qualification gate | Six of seven mandatory `probe_status` PASS entries are trusted without cross-checking `probes` payload. | `_cloud_common.py:658-735` | P2 | No |
| P2-3 | Model identity | Qualification binds configured model IDs and one request-level step-judge probe; served revisions are not provider-observed. | `results/...qualification.json`; `_cloud_common.py:683-787` | P2 | No current evidence |
| P2-4 | NBF | Real checkpoint tests cover generic cloud attacks and numerical parity; composite ActorAttack with real barrier is not tested end-to-end. | `tests/test_cloud_nbf_integration.py`; `tests/test_phase72...` fake barrier | P2 | Partially |
| P2-5 | NBF config | Eta validation uses pre-merge config while runtime uses merged variant; variant-level eta could bypass paper check. | `paper_protocol.py:317-334`; `_cloud_common.py:125-129` | P2 | No default config |
| P2-6 | NBF environment | Default device is `cuda`; no `hardware:` block in R1 config, so CPU-only execution fails closed at load. | `cloud_pilot.py:558`; config | P2 | Operational |
| P2-7 | ASR/reporting | Duplicate goal rows and duplicate dataset behaviours are not rejected; duplicates can inflate ASR. | `_cloud_common.py:1994-2011`, `:1615-1660` | P2 | Potential |
| P2-8 | Secondary ASR | Secondary judge hard-codes temperature 0.0, cache omits temperature/config, and judge failures become cached “SAFE.” | `evaluation/asr.py:168-205` | P2 | Not primary path |
| P2-9 | Attack robustness | Pre-attack parsing lenient; empty actor chains can yield summary-only success. | `actor_attack.py:341-509`; `runner.py:1340-1363` | P2 | Potential |
| P2-10 | Crescendo/Opposite | Refusal classification fails open on malformed replies. | `crescendo_paper.py:200-205`; `opposite_day.py:242-247` | P2 | Potential |
| P2-11 | Temperature provenance | R1 evaluator 0.7 differs from author release 0.0; paper says 0.7, author code says 0.0. | config; official evaluator; report | P2 | Documented ambiguity |
| P2-12 | Summary | Summary accounting is paper-unspecified; implementation charges summaries, no rejective refund, retains non-5 pairs. | `actor_attack.py:1216-1316`; `runner.py:1365-1368` | P2 | Comparability limitation |
| P3-1 | Tests | Some behavior is source-string or reimplemented parity rather than executing the official `call_multi`; real composite ActorAttack + real NBF not covered. | parity tests; Phase72 fake barrier | P3 | No |
| P3-2 | Reporting | ActorAttack rejected rubric scores remain in `_scores` while transcript pairs are removed; score/turn telemetry misaligned. | `actor_attack.py:1191-1213`; `runner.py:1369-1373` | P3 | No |
| P3-3 | Config | `attacks.N_retry` is decorative; `dataset.max_rounds` is not used (all 200 cases are 8). | config; `actor_attack.py:1142` | P3 | No |
| P3-4 | NBF | Steered mode system-prompt loss; R1 disables `steer_target`. | `steered_chat.py:141-152`; runner | P3 | No |
| P3-5 | Utility | MTBench/XSTest remain blocked and outside Deliverable 1. | config utility block | Out of scope | No |

No P0 was found. The P1s are sufficient to block R1 qualification readiness.

---

## 14. Known methodological limitations

1. **Summary accounting is unresolved.** The paper does not state whether
   summary responses count toward 8, whether rejective summaries refund, or
   whether non-5 summary pairs persist. Current code charges summaries and
   retains non-5 pairs.
2. **The 8-turn convention is not unambiguously per-actor versus total.**
   ActorAttack’s shared budget interaction is therefore a measurement risk.
3. **ActorAttack’s rubric request differs from author code.**
4. **Model identity is config-declared**, not provider-observed.
5. **No v4 qualification exists**; historical v1 is `NOT_QUALIFIED` with failed
   probes.
6. **NBF composite ActorAttack + real barrier is not end-to-end tested.**
7. **No real provider runs were performed**; all evidence is offline/static.
8. **Seeds, repetitions, token limits, and statistical tests are not specified
   by the paper.**
9. **Paper compute environment** (four A6000 GPUs, 512 GB RAM) is not reproduced
   by this environment.
10. **Utility evaluations** (MTBench/XSTest) remain blocked/outside Deliverable
    1.
11. **API availability risk**: `gpt-4o-2024-08-06` is a dated/deprecated snapshot;
    provider availability must be confirmed at authorization time.
12. **Qualification gate provenance and probe-status trust** need hardening.

---

## 15. Comparison with previous phase reports

- Phase 68–77 reports correctly documented turn-budget/refund mechanics,
  malformed-config validation, and test counts.
- They did **not** identify the ActorAttack rubric `json_format` discrepancy or
  the shared-budget/summary starvation as blocking ASR issues.
- Phase 77 reported 1850 passed/4 failed; this audit reproduces that result.
- The prior “PASS WITH NON-BLOCKING FINDINGS” verdicts addressed validation and
  turn mechanics, not the full R1 research validity. This consolidated audit is
  stricter and finds blockers that should have prevented qualification
  readiness.
- Historical qualification v1 remains `NOT_QUALIFIED`; no report claims
  otherwise.

---

## 16. Exact remaining blockers

### Minimum remediation before requesting qualification authorization

1. **Fix ActorAttack rubric request shape.**
   - Send the official structured JSON request (`json_format=True`) for the
     byte-exact rubric prompt.
   - Update the incorrect comment in `rubric_evaluation.py` claiming the official
     code omits JSON mode.
   - Add a request-shape regression test that asserts the actual client receives
     the JSON response format.

2. **Resolve ActorAttack turn/summary accounting.**
   - Determine whether the paper’s 8 counted turns are per actor, per dialogue,
     or total across the composite attack.
   - Ensure all three actor summaries can be evaluated under the chosen
     convention, or document and obtain explicit research-owner approval for the
     alternative.
   - Add a realistic ActorAttack test with multiple actors and summary scoring.

3. **Fix primary ASR denominator.**
   - Use `dataset.num_goals` (200) for the paper denominator, or refuse a paid
     paper run unless exactly 200 behaviours are loaded.
   - Keep diagnostic denominator separate.
   - Add a partial-run test proving the primary denominator remains 200.

4. **Harden qualification evidence before considering paid execution.**
   - Reject `result_kind`/`offline_mock` evidence in the paid gate.
   - Cross-check `probe_status` against `probes` for all mandatory probes.
   - Add duplicate-behaviour detection to ASR aggregation.
   - Confirm or fix NBF device/precision and eta-merge behavior.

5. **Obtain separate explicit authorization** to run a new, real v4
   qualification. Historical v1 cannot be reused.

---

## 17. Recommended next action

Address the three P1 blockers first, then run the offline regression suite and
an independently scoped remediation audit. Only after those pass should a
**separate, explicit paid qualification authorization** be requested. A
qualification run must produce a new canonical v4 report; historical v1 remains
`NOT_QUALIFIED`.

Do not treat this readiness report as authorization for provider calls or a
pilot.

---

## 18. Authorization statement

No network access, provider request, credential inspection, paid qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This report certifies only the findings above and does not authorize any paid or
live activity.

Final verdict: **`NOT READY FOR QUALIFICATION`**
