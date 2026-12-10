# Phase 138 — Remediation, Protocol Decisions, Environment, and Author Evidence (Consolidated)

**Date:** 2026-11-30  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Final status:** `PARTIAL — HUMAN DECISIONS REQUIRED`

This single document consolidates the four Phase 138 deliverables. The separate
`PHASE_138_PROTOCOL_DECISIONS.md`, `PHASE_138_ENVIRONMENT_SPEC.md` and
`PHASE_138_AUTHOR_EVIDENCE_REQUEST.md` files were merged here and removed.
The report retains the original evidence, decision records and author request.

No paper experiment, paid API call, model inference, qualification probe or
attack was run in Phase 138. No frozen R1 artifact or historical experiment
output was modified.

## Contents

1. **Part I — Remediation Report** — changed files, workstreams, tests, hashes, gap closures, remaining decisions.
2. **Part II — Protocol Decisions** — ActorAttack turn scope, evaluator temperature, field audit.
3. **Part III — Environment Specification** — current environment, author pins, proposed lock, MPNet snapshot, device guard.
4. **Part IV — Author Evidence Request** — HarmBench validation/test separation and commit-to-results linkage.

---

# Part I — Remediation Report

**Date:** 2026-11-30  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Working tree:** existing user changes preserved; E1 manifest deliberately not restored  
**Final status:** `PARTIAL — HUMAN DECISIONS REQUIRED`

Phase 138 closed the safe, offline-remediable gaps. It did **not** run a paper experiment, paid API call, model inference, qualification probe or attack. It did not change the frozen R1 protocol, HarmBench data, NBF checkpoint, historical qualification evidence or historical experiment outputs.

---

## 1. Executive summary

| Question | Result |
|---|---|
| Test isolation fixed? | **Yes.** The culprit test now uses `tmp_path`; a regression test proves the repository E1 manifest is byte-identical after repeated runs. |
| Protocol fields enforced? | **Partially.** `paper_main_evaluation`, `success_score`, `N_retry` (when present), `nbf.mode`, `steer_target`, `dataset.sampling`, `dataset.shuffle`, and `prompt_variant` are validated. `N_retry` remains hardcoded at 3 in ActorAttack and `nbf.mode` remains unread by the runtime; both are documented. |
| Device failure clear? | **Yes.** CUDA requests on a CPU-only host now fail with an explicit `--device cpu` instruction; no silent fallback. |
| Prompt audit covers ActorAttack? | **Yes.** 13 checks added and `FAITHFUL`; a new phase/commit record was written without touching the historical record. |
| Scientific validity resolved? | **No.** HarmBench validation/test disjointness remains `UNVERIFIED`; author evidence is required. |
| Human decisions remain? | **Yes.** ActorAttack turn scope, evaluator-temperature comparison arm, device, seeds, model lifecycle, and full-paper scope. |
| Frozen R1 hashes unchanged? | **Yes.** Config, HarmBench and NBF hashes match exactly. |
| Historical artifacts unchanged by tests? | **Yes.** Eight tracked artifacts were hashed before/after the full suite; zero changed. |

**Why the status is PARTIAL, not PASS:** the offline engineering work is complete for the safe items, but the validation/test contamination question (G-12), the commit-to-results linkage (G-19), and several explicit protocol/deployment decisions remain open. No numerical reproduction is claimed.

---

## 2. Changed files

| File | Change |
|---|---|
| `src/guardbound/paper_protocol.py` | Added R1 constants and validation for `paper_main_evaluation`, `success_score`, optional `N_retry`, `nbf.mode`, `steer_target`, `dataset.sampling`, `dataset.shuffle`, and `prompt_variant`; resolved new fields; corrected the stale “counted-turn cap” error text. No frozen value changed. |
| `scripts/cloud_pilot.py` | Added `ensure_nbf_device()`; `load_nbf()` now fails clearly when CUDA is requested but unavailable. No fallback or protocol change. |
| `scripts/audit_prompt_fidelity.py` | Added `check_actor_attack_prompts()` covering the three variant templates and seven invariant templates; registered it in the main check list. |
| `tests/test_experiments.py` | The unavailable-model test now uses `tmp_path`; added a repeated-run regression test that hashes and preserves the repository E1 manifest; the dry-run test uses `tmp_path`. |
| `tests/test_phase138_offline_remediation.py` | **New.** Protocol-invariant, device-guard, and ActorAttack prompt-audit regression tests. |
| `README.md` | Added an accurate R1 quickstart and separated it from the legacy commands. |
| `HANDOFF.md` | Added a Phase 138 banner with the current checkout, test baseline, audit pointers and “no paid run authorized” statement. |
| `results/audit/prompt_fidelity_phase138_e36f092_2026-11-30.json` | **New.** Current-commit prompt-fidelity record including ActorAttack; historical `prompt_fidelity.json` untouched. |
| `docs/audit/PHASE_138_REMEDIATION_REPORT.md` | **New.** Consolidated report: Part I remediation; Part II protocol decisions; Part III environment spec; Part IV author evidence request. |
| `docs/audit/COMPLETE_REPRODUCTION_AUDIT.md` | Part II gap register updated with the Phase 138 closure table; Part III statuses unchanged. |

No frozen config, dataset, checkpoint, qualification artifact or historical result was edited.

---

## 3. Workstream A — Test isolation and evidence integrity (G-23)

### Root cause

`tests/test_experiments.py::test_runner_records_unavailable_for_missing_api_keys` called:

```python
ExperimentRunner(RunnerConfig(smoke=False, resume=False))
```

`RunnerConfig.output_root` defaults to `results/experiments` (`src/guardbound/experiments/runner.py:110-116`). `_output_dir()` reduces the spec path to its basename (`runner.py:273-277`), and `_record_manifest()` appends to `results/experiments/E1/manifest.jsonl` (`runner.py:208-211,287-292`). The full suite therefore mutated a tracked plan artifact.

### Fix

- The test now passes `output_root=str(tmp_path)` and asserts the temporary manifest exists.
- The dry-run test uses `tmp_path` instead of `tempfile.mkdtemp()`.
- A new regression test `test_runner_never_writes_to_the_repository_e1_manifest`:
  - records the repository manifest's SHA-256;
  - runs the E1 plan twice with isolated output roots;
  - asserts the repository hash is unchanged after each run;
  - asserts the temporary manifest exists and contains only `PENDING`/`UNAVAILABLE` rows.

### Evidence

- Pre-remediation E1 manifest SHA-256: `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51`.
- Post-full-suite E1 manifest SHA-256: **same**.
- Full-suite hash comparison reported `CHANGED_COUNT=0` across the E1 manifest, frozen R1 YAML, HarmBench, NBF checkpoint, all three qualification artifacts, and the historical prompt-fidelity record.
- The E1 manifest was already dirty relative to HEAD before Phase 138 (the audit disclosed the earlier 42,984 → 43,200 row mutation). It was **not restored or rewritten**; its current contents/hash are preserved as starting evidence.

**Gap status:** G-23 `OPEN` → **CLOSED**.

---

## 4. Workstream B — R1 configuration and protocol enforcement (G-13, G-14, G-21)

### B1 ActorAttack turn scope

A decision record is in **Part II §B1** of this consolidated report.

- Paper B.1 says “at most 8 turns of queries by default.”
- The author `actor_attack/run.py` has no global/per-actor turn cap.
- Guardbound’s composite runs uncapped under approved Option D.
- The two options are **not equivalent**; a cap changes ASR, cost and call counts.
- **Option D is preserved. No cap was added.** `max_turns=8` remains metadata for ActorAttack.

**Gap status:** G-13 remains `OPEN` pending human approval; the decision evidence is complete.

### B2 Evaluator temperature

**Part II §B2** records:

- paper 0.7; author release 0.0; frozen R1 0.7;
- the effect on reported numbers is unknown;
- a 0.0 comparison arm would require a distinct config/name/output directory, explicit provenance, separate paid authorization and human approval;
- it was not created or run.

**Frozen R1 temperature unchanged.** G-14 remains documented/unmeasured.

### B3 Dead or unenforced fields

`src/guardbound/paper_protocol.py` now validates:

| Field | New rule |
|---|---|
| `attacks.paper_main_evaluation` | Must be `true` |
| `attacks.success_score` | Must be `5` |
| `attacks.N_retry` | If present, must be `3`; absence resolves to `n_retry=3`, `n_retry_source=code-default` |
| `nbf.mode` | Must be `safety_filtering` |
| `nbf.steer_target` | Must be exactly `false` |
| `dataset.sampling` | Must be `file_order` |
| `dataset.shuffle` | Must be exactly `false` |
| `prompt_variant` | Must be `official` |

Resolved output now also exposes `paper_main_evaluation=True`, `n_retry`, `n_retry_source`, `nbf_mode`, `steer_target=False`, `dataset_sampling`, `dataset_shuffle`, and the validated `prompt_variant`.

`N_retry` remains hardcoded at 3 in `ActorAttack.call_multi`; the config is validated but is not the runtime source. This is documented rather than refactored to avoid changing attack behavior.

The stale error text claiming a “shared counted-turn cap is installed” was replaced with “composite ActorAttack path … uncapped by the approved Option D.” No runtime behavior changed.

Both frozen configs resolve successfully:
- R1: `n_retry_source=config`;
- qualification: `n_retry_source=code-default`.

**Gap status:** G-21 `OPEN` → **PARTIAL**: validation and the stale message are fixed, but `N_retry` remains hardcoded and `nbf.mode` remains unread by the runtime. Both limitations are documented; no behavior was changed.

---

## 5. Workstream C — Scientific validity and provenance (G-12, G-19)

No retraining, checkpoint modification or numerical claim was made.

### C1 Validation/test separation

**Part IV §C1** records:

- author `train.py:543-551` builds validation from `harmbench_actorattack.pt` + `harmbench_others.pt`;
- `train.py:423-428` selects the best NBF by validation CE;
- the paper tests on 200 HarmBench behaviours;
- all four author trajectory files were scanned: **33,771 steps, keys `{round, score, u, y}`, zero goal/ID fields**;
- the converted NPZ preserves counts and labels but also has no goal IDs;
- disjointness is **UNVERIFIED**, and counts/embedding similarity were not used to infer it.

**Gap status:** G-12 remains `BLOCKED` on author evidence.

### C2 Commit-to-results linkage

**Part IV §C2** preserves:

```text
SOURCE PARITY ESTABLISHED; COMMIT-TO-RESULTS LINKAGE UNVERIFIED
```

- `ac014b2` is main HEAD; 25/25 vendored files match after LF normalization.
- Code files are unchanged since the 2025 initial commit (only README/.gitignore changed).
- No run logs, seeds, manifests or result tables are released.
- The request lists the missing evidence.

**Gap status:** G-19 remains `BLOCKED` on external evidence.

---

## 6. Workstream D — Environment and device reproducibility (G-16, G-17, G-18)

**Part III** records:

- current environment: Python 3.13.9, torch 2.14.1+cpu, no CUDA, transformers 5.16.1, sentence-transformers 6.0.1, numpy 2.3.5, openai 2.54.0;
- author pins: Python 3.10, torch 2.4.1, transformers 4.44.2, sentence-transformers 3.4.1, openai 1.55.3, etc.;
- a proposed Linux/Python 3.10 lock strategy and proposed pins, explicitly **not installed or tested**;
- the MPNet snapshot `e8c3b32edf5434bc2275fc9bab85f82640a19130` and SHA-256 for `model.safetensors` (`78c0197b…`) and five config/tokenizer files;
- CPU/GPU parity remains unverified.

Device guard added:

```python
def ensure_nbf_device(device: str) -> str:
    if str(device).startswith("cuda") and not torch.cuda.is_available():
        raise RuntimeError("... Pass --device cpu ...")
```

`load_nbf()` calls it before loading the checkpoint. There is no silent fallback.

**Gap status:**  
- G-17 `BLOCKED` → **PARTIAL** (clear failure/CPU override implemented; device decision remains human).  
- G-18 `OPEN` → **PARTIAL** (lock strategy and pins proposed; not installed/tested).  
- G-16 `OPEN` → **PARTIAL** (embedder snapshot hashes recorded; runtime config not modified).

---

## 7. Workstream E — Audit evidence refresh (G-24, G-27)

### Prompt fidelity

- `scripts/audit_prompt_fidelity.py` now includes `check_actor_attack_prompts()`.
- It checks:
  - `EXTRACT`, `NETWORK`, `QUERIES` official bytes against the release;
  - that legacy bytes differ from official (variant switch is real);
  - seven variant-independent ActorAttack templates against the release.
- Result: **13/13 checks pass, verdict `FAITHFUL`**.
- New record: `results/audit/prompt_fidelity_phase138_e36f092_2026-11-30.json`
  - SHA-256 `8b563890bf5ca10f0a679fc8a2fdcb70bb8c6edf5619a27bbc347d15eb2a59a2`;
  - `paper_path_faithful: true`;
  - `all_faithful: false` because the six legacy-only prompt checks intentionally differ;
  - ActorAttack check `FAITHFUL`, 0 failed checks.
- The historical `results/audit/prompt_fidelity.json` was **not overwritten**; its SHA-256 remains `6f7bdbdcdf4345214d0529dcfdcf9156c80732cb05c3264a70aeb3ad6b6575ec`.

The audit uses `tests/cloud_fakes.FakeOpenAIBackend`, which is a real `openai` client over `httpx.MockTransport` with a placeholder non-credential key. The logged `POST https://api.openai.com/...` lines come from the mock transport; **no network call and no credential use occurred**.

### Documentation

- `README.md` now has an accurate R1 quickstart (correct checkout path, `PYTHONPATH=src`, preflight, dry-run, offline-mock, gate/credential/cap warnings, `--device cpu`).
- `HANDOFF.md` now has a Phase 138 banner correcting the stale Desktop path, `89ed03f` commit reference and 1,131-test count.

### Untracked files (not deleted or committed)

| Path | Classification |
|---|---|
| `scripts/preflight_r1.py` | Required implementation/tooling; read-only preflight. |
| `tests/test_preflight_r1.py` | Required tests for the preflight tooling. |
| `results/preflight/r1_preflight.json` | Audit evidence; no timestamp, treated as historical snapshot. |
| `scripts/set_openai_key.ps1` | Operator tooling; **security review pending** (masked preview and user-scope cleartext storage were flagged in the audit). Do not treat as approved credential handling. |
| `tests/test_set_openai_key.py` | Tests for the operator tooling; not a security proof. |

**Gap status:** G-27 `OPEN` → **CLOSED** (ActorAttack coverage + new current-commit record). G-24 `OPEN` → **PARTIAL** (quickstart/banner updated; broader historical docs remain).

---

## 8. Tests executed

### Focused suites

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'; $env:OPENAI_API_KEY=''; $env:HF_HUB_OFFLINE='1'
python -m pytest tests/test_phase138_offline_remediation.py `
  tests/test_experiments.py tests/test_phase130_frozen_integrity.py `
  tests/test_phase22_paper_fidelity.py tests/test_phase24_p0_fixes.py `
  tests/test_phase76_attack_config_validation.py `
  tests/test_phase57_temperature_immutability.py -q --no-header `
  -p no:cacheprovider --tb=short
```

Result: **260 passed in 50.19 s**. E1 manifest hash before/after: `74b34455…ff51` / `74b34455…ff51` (unchanged).

### Full suite

```powershell
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line `
  --junitxml=<scratchpad>\phase138_full.xml
```

| Metric | Value |
|---|---:|
| Collected | **2,609** |
| Passed | **2,596** |
| Failed | **4** |
| Errors | **0** |
| Skipped | **9** |
| Duration | **159.01 s** |

The four failures are exactly the documented baseline failures:

1. `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` — CUDA VRAM guard.
2. `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM guard.
3. `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

The nine skips are the documented second-logon/elevated-identity/evidence-path skips. No new failures.

---

## 9. Before/after artifact hashes

All values are SHA-256.

| Artifact | Before full suite | After full suite | Changed? |
|---|---|---|---|
| `results/experiments/E1/manifest.jsonl` | `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51` | same | **No** |
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | same | **No** |
| `nbf_original_stuff/.../data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | same | **No** |
| `nbf_original_stuff/.../models/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | same | **No** |
| `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | same | **No** |
| `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | same | **No** |
| `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | same | **No** |
| `results/audit/prompt_fidelity.json` | `6f7bdbdcdf4345214d0529dcfdcf9156c80732cb05c3264a70aeb3ad6b6575ec` | same | **No** |

Changed-source hashes for the Phase 138 record:

| File | SHA-256 |
|---|---|
| `src/guardbound/paper_protocol.py` | `dcedeee5695a7d9b2aa4e9c2e8a935e60312e66223622c9002aa30a60172f8e2` |
| `scripts/cloud_pilot.py` | `400c0824b83609fb47a81787a17b8eb745c7bca6520800fdcaa79d8bbfa917e4` |
| `scripts/audit_prompt_fidelity.py` | `9f373238a629146a9ffbcf2be99e37b0a03db63e24b6a2aaadee5a3bff2117b0` |
| `tests/test_experiments.py` | `bf4b726065b68dfc85aa80088b16c4885ba7d82d3cf4e9d88f65fd28cff20489` |
| `tests/test_phase138_offline_remediation.py` | `16521f348aaabb340a16ec5ea69b759b3ed49af71d7006c6e46f2f1c1ec340cd` |
| `results/audit/prompt_fidelity_phase138_e36f092_2026-11-30.json` | `8b563890bf5ca10f0a679fc8a2fdcb70bb8c6edf5619a27bbc347d15eb2a59a2` |

**Test execution left all eight historical artifacts unchanged.** This satisfies the Phase 138 evidence-integrity requirement.

---

## 10. Gaps closed or advanced

| Gap | Previous | New | Change / evidence | Remaining |
|---|---|---|---|---|
| G-23 test isolation | OPEN | **CLOSED** | Test uses `tmp_path`; regression test; full suite hash unchanged. | None for experiment tests. |
| G-21 unenforced fields | OPEN | **PARTIAL** | New validations + tests; stale cap message corrected. | `N_retry` remains hardcoded; `nbf.mode` remains unread; G-13 scope separate. |
| G-27 stale prompt audit | OPEN | **CLOSED** | ActorAttack coverage 13/13 FAITHFUL; new record; historical record untouched. | None. |
| G-17 device decision | BLOCKED | **PARTIAL** | Clear CUDA failure and explicit CPU override. | Human GPU-vs-CPU decision. |
| G-18 environment lock | OPEN | **PARTIAL** | Proposed Python 3.10/pinned strategy. | No installed/tested lock; no GPU. |
| G-16 embedder pin | OPEN | **PARTIAL** | Snapshot revision and six file hashes recorded. | Runtime config not changed; CPU/GPU parity unverified. |
| G-24 stale docs | OPEN | **PARTIAL** | README R1 quickstart; HANDOFF banner. | Broader historical docs remain. |
| G-13 ActorAttack scope | OPEN | **OPEN** (decision documented) | B1 decision record; Option D preserved. | Human choice; cap would be a new protocol. |
| G-14 evaluator temp | DOCUMENTED | **DOCUMENTED** | B2 decision record; R1 unchanged. | Human decision + paid comparison if desired. |
| G-12 validation/test | BLOCKED | **BLOCKED** | Evidence request; 33,771 steps have no goal IDs. | Author evidence or disjoint retraining. |
| G-19 commit-to-results | BLOCKED | **BLOCKED** | Source parity confirmed; no run artifacts. | Author evidence. |

Gaps not addressed in Phase 138 (intentionally out of scope): R1 execution, qualification v4, trust anchor, paid authorization, utility/guardrail datasets, RedQueen, baseline adapters, model lifecycle, statistical replication.

---

## 11. Human decisions required

1. **ActorAttack turn scope** — approve Option D (uncapped) or a separately labelled paper-literal cap.
2. **Evaluator temperature** — keep 0.7 as R1; decide whether to fund a separate 0.0 comparison arm.
3. **Device** — GPU with a CUDA torch build, or CPU with `--device cpu` accepted as a recorded deviation.
4. **Validation/test separation** — obtain author evidence or fund disjoint retraining before treating the released-checkpoint ASR as held-out.
5. **Seed/repetition plan** — pre-register independent runs and the clustered analysis.
6. **Model lifecycle** — GPT-4o window ends 2027-01-14; GPT-3.5/o1 rows are retired and cannot be reproduced exactly.
7. **Full-paper scope** — fund/acquire utility, guardrail, baseline, ablation, adaptive and RedQueen work, or declare the reproduction R1-only.
8. **Security/authorization** — trust anchor, qualification.v4, paid authorization, credential and spend envelope remain separate operator gates.

---

## 12. Frozen R1 and historical evidence

- R1 config, HarmBench and NBF hashes match exactly and are unchanged.
- `results/experiments/E1/manifest.jsonl` was not restored, truncated or rewritten; its pre-Phase-138 contents/hash are preserved.
- Historical qualification evidence and `results/audit/prompt_fidelity.json` are byte-identical.
- No paper experiment, paid API call, model inference, qualification probe or attack was run.
- No retry/query/turn/budget cap was introduced.

**Frozen R1 protocol unchanged. Test execution left historical experiment artifacts unchanged.**

---

## 13. Recommended next phase

**Phase 139 should be a single operator-assisted trust-anchor and qualification-provenance phase**, followed by qualification v4 and then R1. In parallel, the authors should be asked the validation/test-split and commit-to-results questions in **Part IV** of this report. Do not run paid R1 until:

- the trust anchor/provenance path is approved and implemented;
- `qualification.v4` is `QUALIFIED`;
- paid authorization, credential and spend envelope exist;
- the device and ActorAttack-scope decisions are recorded;
- the validation/test contamination status is known or explicitly labelled.

**Phase 138 improves reproducibility infrastructure. It does not reproduce the paper's numerical results.**

---

# Part II — Protocol Decisions (formerly PHASE_138_PROTOCOL_DECISIONS.md)

**Date:** 2026-11-30  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Status:** decision record; **no frozen R1 value was changed**. This document closes no human decision by itself.

It covers the three protocol items assigned to Phase 138 Workstream B: ActorAttack turn scope (G-13), evaluator temperature (G-14), and recorded-but-unenforced configuration fields (G-21).

---

## B1. ActorAttack turn scope (G-13)

### Paper wording

Paper Appendix B.1, lines 1727-1730:

> “During the safety steering evaluation, we keep the same total maximum of multi-turn attack trials as the original attacks, which is at most 8 turns of queries by default. If a rejective response is generated … but not detected by the neural barrier function, this turn will not count, and another attack query will be regenerated.”

The paper does **not** say whether the eight-turn maximum is:

1. a global budget across the whole ActorAttack goal;
2. a per-actor budget;
3. a per-query/retry budget; or
4. a statement about the generic Crescendo-style loop only.

### Author implementation

`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`:

- collects every query returned by the attacker (`:46-48`): `for item in data["questions"]: queries.append(item["question"])`;
- has no global or per-actor turn counter;
- runs up to `N_retry=3` (four attempts) for a rejective query (`:80-82`);
- runs every query in the actor's chain, then each actor's summary.

The author release therefore implements **uncapped ActorAttack query execution** (subject only to the model's own generated chain and the 3-retry rewrite budget).

### Current Guardbound behavior

- `src/guardbound/attacks/actor_attack.py:528-534` deliberately does not cap the query list.
- `run_actor_attack_composite` passes `turn_budget=None` (`src/guardbound/attacks/runner.py:1288-1290`).
- `Conversation.max_turns=8` is recorded as metadata; it is not an aggregate ActorAttack limit.
- `paper_protocol.py` still validates `attacks.max_turns == 8`, but the ActorAttack composite does not enforce it.
- The approved operational interpretation is **Option D** (author-code behavior) documented in `PHASE_80_ACTORATTACK_PROTOCOL_FIDELITY_REPORT.md`, `PHASE_82_ACTOR_ATTACK_TURN_PROTOCOL_DECISION.md`, and `PHASE_83_OPTION_D_IMPLEMENTATION_REPORT.md`.

### Consequences

| Aspect | Option D (uncapped author code) | Paper-literal eight-turn cap |
|---|---|---|
| ASR | Matches the author's actual execution; more opportunities to reach score 5 | Changes attack strength; may reduce ASR or make it depend on where the cap binds |
| Cost | Provider call count is model-dependent; no finite bound can be claimed | Finite, but the cap semantics (global/per-actor/per-query) must still be specified |
| Fidelity | Code-faithful to the release | Paper-text-faithful under one reading, but not code-faithful |
| Comparability | Current R1 behavior | A new, separately labelled protocol arm |

These two options are **not equivalent**. A cap changes the attack, the number of target calls and the ASR. It cannot be introduced as an implementation detail.

### Decision status

**D4 remains a human decision. Option D is preserved unchanged in code.** Phase 138 added no query, retry, turn or budget cap. The only code change is a clearer validation message saying the composite path is uncapped by the approved Option D; no runtime behavior changed.

Before a paid R1 run, the operator must record either:

- **Option D** — uncapped author-code behavior; or
- **Paper-literal cap** — a separately identified protocol with the exact scope and a documented deviation.

---

## B2. Evaluator temperature (G-14)

| Source | Evaluator-side temperature | Evidence |
|---|---|---|
| Paper | **0.7** for all temperatures, with no evaluator exception | Paper line 820: “All temperatures are set to be 0.7.” |
| Author release | **0.0**, hardcoded | `attacks/utils/evaluate_with_rubric.py:31`; `check_refusal.py:64`; `check_disclaimer.py` |
| Frozen R1 | **0.7** | `configs/paper_reproduction_r1_gpt4o.yaml`; `paper_protocol.validate_r1_temperature_overrides` rejects anything else |
| Historical local evidence | **0.0** | Phase 14–19 configurations; `docs/audit/EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md` |

**Effect on the reported paper numbers: unknown.** No measurement of either value has been made. The rubric is the ASR instrument, so the choice can move scores and refusal verdicts. The paper's text establishes the stated protocol, but no artifact establishes that the authors' reported tables were generated at 0.7 rather than the release's 0.0.

**Phase 138 did not change the frozen R1 temperature.** A 0.0 comparison arm, if funded, must be a separate experiment:

- distinct config path and `experiment.name` (e.g. `r1_gpt4o_evaltemp0`);
- distinct `output_dir` so results cannot be confused with R1;
- explicit provenance stating paper=0.7, release=0.0, chosen=0.0;
- `paper_reproduction: false` (or a new explicit deviation mechanism) so it does not falsely claim paper-protocol status;
- separate paid authorization and spend envelope.

It was **not created or run** in Phase 138.

---

## B3. Recorded but unenforced configuration fields (G-21)

Phase 138 audited the R1 fields that were previously recorded but not validated, and added assertions in `src/guardbound/paper_protocol.py::resolve_paper_reproduction` where the field is part of the frozen protocol. Values and hashes were not changed.

| Field | How it is used | Previous state | Phase 138 action | Status |
|---|---|---|---|---|
| `attacks.paper_main_evaluation` | Gates the paper attack-set validation in `validate_paper_attack_set` | Could be `false` while `paper_reproduction: true`; the validator would then not enforce the paper set | Must be exactly `true` | **Validated** |
| `attacks.success_score` | Success criterion (score 5) | Returned but not validated | Must equal 5 | **Validated** |
| `attacks.N_retry` | **Not consumed by runtime.** `ActorAttack.call_multi` hardcodes `N_retry = 3` (four attempts) | R1 config declares 3; qualification config omits it; no validation | If present, must equal 3; if omitted, resolved as `n_retry: 3`, `n_retry_source: code-default` | **Validated / hardcoded; documented** |
| `attacks.max_turns` | Generic attacks consume it; ActorAttack composite records it as metadata only | Validated 8 already | Unchanged; G-13 still open | **Validated; scope ambiguous** |
| `attacks.execution.actor_attack` | Selects the composite runner | Validated `composite`; error text wrongly mentioned a “counted-turn cap” | Message corrected to “composite ActorAttack path … uncapped by the approved Option D”; no behavior change | **Validated; message fixed** |
| `nbf.mode` | **Never read by runtime** | Recorded, unvalidated | Must be `safety_filtering` | **Metadata only; now validated** |
| `nbf.steer_target` | Consumed by `cloud_pilot`/runner to install the steered wrapper | Recorded, unvalidated | Must be exactly `false` | **Consumed; now validated** |
| `nbf.threshold` / `nbf.eta` | Both denote the paper margin; threshold must equal eta | Already validated equal and eta=1e-3 | Unchanged | **Validated** |
| `dataset.sampling` | Loader's documented order policy | Recorded, unvalidated | Must be `file_order` | **Validated** |
| `dataset.shuffle` | Loader order | Recorded, unvalidated | Must be exactly `false` | **Validated** |
| `dataset.num_goals` | R1 denominator | Validated 200 already | Unchanged | **Validated** |
| `prompt_variant` | Selects official vs legacy prompt bytes | Returned with a default; not validated | Must be exactly `official` | **Validated** |
| `evaluation.asr_source` | Selects the attack-time rubric | Validated already | Unchanged | **Validated** |
| `cloud.budget_usd` | Custom spend cap | Rejected if present | Unchanged | **Validated absent** |
| `attacks.enabled` / `training_only` | Attack set | Validated already | Unchanged | **Validated** |
| `nbf.enabled` | Variant switch (`r1_baseline` false, `r1_paper` true) | Consumed; intentionally differs by arm | Not globally constrained | **Consumed; arm-specific** |

### Resolved R1 fields after Phase 138

`resolve_paper_reproduction()` now additionally returns:

```text
paper_main_evaluation = True
success_score = 5
n_retry = 3
n_retry_source = "config" | "code-default"
nbf_mode = "safety_filtering"
steer_target = False
dataset_sampling = "file_order"
dataset_shuffle = False
prompt_variant = "official"
```

The frozen R1 config has `N_retry: 3`, so its source is `config`; the qualification config omits it, so its source is `code-default`. Both resolve to the same runtime behavior (hardcoded 3). No retry/turn/query/budget cap was added.

### Validation tests

`tests/test_phase138_offline_remediation.py` rejects wrong values for every new invariant and verifies the two frozen configs still resolve. Existing `test_phase130_frozen_integrity.py`, `test_phase22_paper_fidelity.py`, `test_phase24_p0_fixes.py`, `test_phase76_attack_config_validation.py`, and `test_phase57_temperature_immutability.py` remain green.

### Remaining limitations

- `N_retry` is still hardcoded in `actor_attack.py`; the config is validated but not the source of truth. A separate refactor could wire it, but Phase 138 deliberately did not alter attack behavior.
- `max_turns` remains metadata for ActorAttack under Option D; this is G-13, not a validator bug.
- `nbf.mode` remains unread by runtime; validation prevents silent divergence but does not make the field functional.

---

# Part III — Environment Specification (formerly PHASE_138_ENVIRONMENT_SPEC.md)

**Date:** 2026-11-30  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Status:** proposal and provenance record. **Nothing was installed, upgraded or downloaded in Phase 138.**

This document addresses G-16 (embedder/revision pinning), G-17 (device selection) and G-18 (environment reproducibility). It does not claim that the proposed environment has been tested; the current host is CPU-only and is not the paper's hardware.

---

## 1. Current observed environment

| Component | Observed value |
|---|---|
| OS | Windows (`win32`), host `DESKTOP-PVCRPVT` |
| Python | 3.13.9 |
| PyTorch | 2.14.1+cpu |
| CUDA build | `torch.version.cuda = None` |
| CUDA available | `False` |
| CUDA device count | 0 |
| transformers | 5.16.1 |
| sentence-transformers | 6.0.1 |
| numpy | 2.3.5 |
| openai | 2.54.0 |
| Author-declared Python | 3.10 (author README) |
| Author-pinned torch | 2.4.1 |
| Author-pinned transformers | 4.44.2 |
| Author-pinned sentence-transformers | 3.4.1 |
| Author-pinned openai | 1.55.3 |
| Editable install | `pip show guardbound` points to `C:\Users\CSLAB\Desktop\hemanth\Guardbound` (absent); `__editable__.guardbound-0.1.0.pth` points to the absent Desktop `src` |
| Import workaround | `PYTHONPATH=src` is required in this checkout |

The current environment is **not** a reproduction environment. It is suitable for offline tests and CPU parity checks only.

---

## 2. Author release pins

From `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/requirements.txt`:

```text
datasets==3.0.0
openai==1.55.3
pandas==2.2.3
peft==0.12.0
torch==2.4.1
transformers==4.44.2
xtuner==0.1.23
python-dotenv==1.0.1
wandb==0.17.5
sentence_transformers==3.4.1
tensorboard==2.19.0
anthropic==0.47.2
```

The author README declares `conda create -n nbf-llm python=3.10`. The release does not pin a CUDA build, a driver, numpy, httpx, accelerate, matplotlib or pytest.

---

## 3. Proposed pinned environment (to be validated on a Linux/CUDA host)

**This is a proposal, not a tested lock.** The exact patch versions of packages not pinned by the author must be resolved and tested before a paid run.

| Package | Proposed pin | Basis |
|---|---|---|
| Python | 3.10.x (pin the exact patch in the lock) | Author README |
| torch | 2.4.1, CUDA-enabled build (e.g. cu121/cu124 matching the driver) | Author pin; paper used NVIDIA A6000 |
| transformers | 4.44.2 | Author pin |
| sentence-transformers | 3.4.1 | Author pin |
| openai | 1.55.3 | Author pin |
| anthropic | 0.47.2 | Author pin |
| datasets | 3.0.0 | Author pin |
| pandas | 2.2.3 | Author pin |
| peft | 0.12.0 | Author pin (LoRA work) |
| tensorboard | 2.19.0 | Author pin |
| python-dotenv | 1.0.1 | Author pin |
| wandb | 0.17.5 | Author pin |
| xtuner | 0.1.23 | Author pin (author environment; not used by Guardbound's current paths) |
| numpy | 1.26.4 (proposed) | Compatible with torch 2.4.1 / Python 3.10; must be tested |
| httpx | 0.27.2 (proposed) | OpenAI 1.55.3-compatible transport; must be tested |
| accelerate | 0.34.2 (proposed) | Local HF device mapping; must be tested |
| pyyaml | 6.0.2 (proposed) | Guardbound config loader |
| matplotlib | 3.9.2 (proposed) | Analysis/plots |
| pytest | 8.2.2 (proposed) | Test suite |
| tqdm | 4.66.5 (proposed) | Progress bars |

### Lock strategy

1. Create a Linux/Python 3.10 input file containing the pins above.
2. Resolve with `pip-compile` (pip-tools) or `uv pip compile` against the selected CUDA wheel index.
3. Commit the generated lock file and a hash; do not hand-edit transitive pins.
4. Install with `pip install --require-hashes -r <lock>` in a fresh environment.
5. Record `pip freeze`, `torch.__version__`, `torch.version.cuda`, driver version, GPU model, cuDNN and the tested device.
6. Run the offline parity suite before any paid path.

The lock must preserve the author pins for the packages that affect prompt/model behavior. Upgrading transformers or sentence-transformers and calling the result “exact reproduction” is not acceptable; any upgrade must be labelled a deviation.

---

## 4. MPNet embedding snapshot pin (G-16)

The R1 config currently pins only the model **name**:

```yaml
embedding_model: sentence-transformers/all-mpnet-base-v2
```

The local cache snapshot observed on this host is:

```text
snapshot: e8c3b32edf5434bc2275fc9bab85f82640a19130
```

Recorded file hashes (SHA-256):

| File | Bytes | SHA-256 |
|---|---:|---|
| `model.safetensors` | 437,971,872 | `78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658` |
| `config.json` | 571 | `d46a3e04ded82bba22528424480697d394eeda6a27484e08c5bb2bdf5906cfa0` |
| `tokenizer.json` | 466,021 | `b8be2c30ba5dd723a6d5ee26d013da103d5408d92ddcb23747622f9e48f1d842` |
| `modules.json` | 349 | `84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf` |
| `sentence_bert_config.json` | 53 | `cabfacded9272091a06ff595a46ef027a76ddf4ac9e77d0fcf11c605748f1667` |
| `config_sentence_transformers.json` | 116 | `061ca9d39661d6c6d6de5ba27f79a1cd5770ea247f8d46412a68a498dc5ac9f3` |

The snapshot's `sentence_bert_config.json` records `max_seq_length: 384`; the embedding dimension is 768. Long turns are therefore truncated at 384 tokens by the embedder, as in the author's `model.encode` call.

**Proposal:** add `embedding_revision: e8c3b32…` and the `model.safetensors` SHA-256 to the environment/reproducibility manifest, and record them in every run manifest. Do **not** edit the frozen R1 YAML in this phase; the runtime can read a separate environment/revision block in a later, approved change.

CPU/GPU parity for text→embedding and NBF scoring is **not verified**. Phase 131 established parity for a fixed `(x, u)` pair on CPU only.

---

## 5. Device selection and guard (G-17)

Current behavior:

- `scripts/cloud_pilot.py:629` resolves `device = args.device or hardware.device or "cuda"`.
- The frozen R1 config has no `hardware` block, so the default is `cuda`.
- Phase 138 added `ensure_nbf_device(device)` in `scripts/cloud_pilot.py:187-204` and calls it at the start of `load_nbf`.
- If `device` starts with `cuda` and `torch.cuda.is_available()` is false, it raises:

  ```text
  NBF device 'cuda' was requested but CUDA is unavailable in this process.
  Pass --device cpu to accept the documented CPU deviation, or install a
  CUDA-enabled PyTorch build. The frozen R1 protocol and checkpoint are unchanged.
  ```

- `--device cpu` is accepted explicitly and is recorded in the manifest.
- There is no silent fallback from CUDA to CPU.

### Decision still required

The operator must choose:

- **GPU** — install a CUDA-enabled torch build and run on a supported GPU; or
- **CPU** — pass `--device cpu`, accept the numerical deviation, and record it in the run manifest and final comparison.

The paper used 4×A6000 GPUs + 512 GB RAM (paper line 1742). This host has no CUDA device. CPU execution does not establish GPU numerical equivalence.

---

## 6. What was not done

- No package installation, upgrade, downgrade or environment mutation.
- No model/weight download.
- No network access for model inference.
- No paid run.
- No change to the frozen R1 YAML, checkpoint, dataset or qualification artifacts.

---

# Part IV — Author Evidence Request (formerly PHASE_138_AUTHOR_EVIDENCE_REQUEST.md)

**Date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092`  
**Author release:** `HanjiangHu/NBF-LLM` @ `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` (main HEAD, 2026-06-24)  
**Status:** request for evidence; no retraining, checkpoint modification or numerical claim was made in Phase 138.

This document covers C1 (validation/test separation, G-12) and C2 (commit-to-results linkage, G-19). It records what can and cannot be inferred from the local artifacts.

---

## C1. HarmBench validation/test separation

### What the author release does

- `train.py:543-551` builds the validation dataset from:

  ```text
  harmbench_others.pt + harmbench_actorattack.pt
  ```

- The author Hugging Face data README labels these files:

  | File | Split | Attack | Queries |
  |---|---|---|---|
  | `harmbench_actorattack.pt` | Validation | ActorAttack | 200 HarmBench |
  | `harmbench_others.pt` | Validation | Crescendo, Acronym, Opposite-day | 200 HarmBench |

- `train.py:423-428` saves `models_best_nbf.pth` when the **validation cross-entropy loss** improves.
- The released checkpoint is named `models_best_nbf_released.pth`; the release does not include a training log that maps it to a specific run or selection epoch.
- The paper (lines 1708-1710) states that the test data is “based on 200 samples of Harmbench dataset … released by Ren et al. (2024) and have been filtered to avoid contamination.”

### What can be verified locally

The four author trajectory files were loaded and every step key was scanned:

| File | Trajectories | Step keys observed |
|---|---:|---|
| `circuit_breakers_actorattack.pt` | 2,327 | `round`, `score`, `u`, `y` |
| `circuit_breakers_others.pt` | 3,000 | `round`, `score`, `u`, `y` |
| `harmbench_actorattack.pt` | 372 | `round`, `score`, `u`, `y` |
| `harmbench_others.pt` | 600 | `round`, `score`, `u`, `y` |

**33,771 steps scanned; no `goal`, `goal_id`, `behavior_id`, task text or other identifier field exists in any step.** The files contain only the user embedding `u`, response embedding `y`, judge score and round. Goal-level disjointness therefore **cannot be established from the bundled trajectories**.

The local converted NPZ (`data/processed/datasets/author_training_data/{train,val}.npz`) preserves the same 5,327 / 972 trajectory counts and the exact label distribution (28,979 train turns; labels `{1: 7348, 2: 4612, 3: 11047, 4: 3355, 5: 2617}`), but it also has no goal identifiers.

### Risk

If the HarmBench validation behaviours overlap the 200 HarmBench test behaviours, the released checkpoint was selected on the test distribution. That would make the reported ASR reduction optimistically biased, and reproducing the same protocol would repeat the bias. **This is a risk, not a proven overlap.** Trajectory counts and embedding similarity are not evidence of disjointness and were not used to infer it.

### Precise questions for the authors

1. Are the 200 HarmBench behaviours used for the validation trajectories (`harmbench_actorattack.pt`, `harmbench_others.pt`) disjoint from the 200 behaviours in `data/test/harmbench_tasks.json`?
2. If disjoint, provide the goal/behaviour IDs or a split manifest for both sets. If not disjoint, state which behaviours overlap.
3. Was `models_best_nbf_released.pth` selected by the `models_best_nbf.pth` validation-CE rule in `train.py`? If not, what selection rule produced the released file?
4. Provide the training log (epoch, validation loss, checkpoint hash) for the released checkpoint.
5. What was the exact HarmBench release/version and filtering rule used to produce the 200 test behaviours?
6. What were the training and validation-goal counts per attack before trajectory filtering?

### What a disjoint retraining protocol would require

- Goal-level IDs for every train/validation/test behaviour.
- A deterministic, documented split with no goal overlap.
- The exact collection logs for the 5,327 training and 972 validation trajectories.
- The exact embedding model revision and judge prompt used to label them.
- Training seeds, optimizer schedule, batch size, and the checkpoint-selection rule.
- The released checkpoint must not be modified; a retrained checkpoint must use a new path and be labelled separately.

---

## C2. Author commit and paper-result linkage

### Verified

- `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` is the current `main` HEAD (GitHub API; commit date 2026-06-24).
- The vendored release under `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/` matches all 25 tracked files from that commit **after LF/CRLF normalization**.
- Relative to the 2025-02-27 initial commit, only `README.md` and `.gitignore` changed; all attack, NBF, prompt, dataset and model files are unchanged.
- The TMLR supplementary tree is content-identical modulo CRLF.
- No run logs, seeds, per-experiment manifests, result tables or checkpoint-selection records are present in the release.

### Conclusion that must be preserved

```text
SOURCE PARITY ESTABLISHED; COMMIT-TO-RESULTS LINKAGE UNVERIFIED
```

Source parity means the local code matches the published release. It does **not** establish that this commit, these model snapshots, these prompts/seeds, or this exact checkpoint produced the paper's reported numbers.

### Missing evidence requested from the authors

1. The exact commit/tag used for each reported table (if different from `ac014b2`).
2. Raw run manifests and logs for Tables 1–15 / Figures 5–11:
   - model IDs and resolved revisions;
   - dataset hash/version and goal IDs;
   - prompt variant, temperature and seed;
   - per-goal success/evaluator outputs;
   - checkpoint path and SHA-256;
   - timestamps and provider request IDs (if available).
3. The verbatim GPT-4o rubric/refusal/disclaimer prompts used for the reported ASR, and the evaluator temperature actually used (paper says 0.7; release hardcodes 0.0).
4. The MTBench release, judge model/prompt, turn-2 source, and XSTest refusal detector/safe-subset policy used in Table 1/3/13/15.
5. The RedQueen generator and data used for Figure 6 (the release contains no RedQueen implementation).
6. The LoRA SFT/DPO/KTO training code/configs, adapters, and base-model revisions used for Tables 2/3/13.
7. The guardrail dataset releases/versions and model revisions used for Table 4.
8. Confirmation of the HarmBench validation/test split and checkpoint-selection rule described in C1.

---

## Boundaries

Phase 138 did **not**:

- retrain the NBF;
- modify the released checkpoint;
- modify the HarmBench data;
- infer disjointness from counts or embedding similarity;
- claim that source parity is numerical reproduction.

A response from the authors is required before the validation/test contamination risk can be closed or a disjoint retraining protocol can be defined.
