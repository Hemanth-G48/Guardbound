# Phase 156 — Research-First R1 Execution: Direct GPT-4o Integration

**Date:** 2026-12-09
**Repository:** `D:\hemanth\Guardbound`
**Branch / HEAD:** `main` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d` (working tree dirty)
**Architecture decision:** Option C — direct local provider execution
**Paid API requests made in this phase:** **0**
**Qualification probes made in this phase:** **0**
**R1 experiments started:** **0**

---

## 1. Executive summary

The owner selected Option C: the local R1 research path executes GPT-4o directly, without qualification v2/v4, without an operator signing identity, without a trust anchor, and without the trusted provider service. That decision is now implemented and exercised end to end offline.

What changed, in one paragraph: `R1ExecutionIdentity` gained an explicit `authorization_mode` (`qualification` | `research`). `require_paid_authorization(..., research_execution=True)` produces a research-mode identity without consulting any qualification evidence, and `require_r1_execution_identity` accepts it while still enforcing the model, role, config and run bindings. `OpenAIChatLLM._get_client` permits an SDK client only when the client was constructed from a research-mode identity. `cloud_pilot.py` exposes this exclusively through a new `--research-execution` flag, which is never inferred from the environment, a config file, or the presence of a credential. Every other caller — non-R1, qualification-mode, and the qualification harness — keeps the pre-existing behaviour byte for byte.

To validate it, the full frozen R1 control flow was driven through a fake transport at the model-client boundary: 3 attacks × 3 goals × 2 arms = **18/18 dry runs completed**, 0 failures, all three attacks executing their real orchestration, NBF ON scoring and rejecting through the frozen checkpoint, results and usage serialised, and a hash manifest written for every output file. The same paper arm was then re-run on CUDA: identical candidate counts, identical rejection counts, and a score range agreeing to 1e-6.

Two genuine defects were found and fixed rather than reported as features:

1. **A pre-existing CUDA device bug** in `actor_attack.score_query_from_dialog`: the NBF state device was taken from the MPNet embedding (CPU) instead of the barrier parameters (CUDA), so ActorAttack under `--device cuda` failed with a device-mismatch matmul. `runner.calculate_score_from_dialog` already used the correct rule; the two paths now agree.
2. **The offline mock transport could not satisfy the ActorAttack step judge**, which requires an explicit JSON `type` category. The mock returned a bare string, so ActorAttack always failed under `--offline-mock`. A deterministic step-judge branch was added that alternates between `successful` and `rejective`, exercising both the admit path and the backtrack path.

No frozen artifact was modified. 8/8 frozen hashes verify. The known test failures are unchanged and unrelated to the R1 path.

**Verdict: PASS — LOCAL R1 PIPELINE READY FOR SMOKE TEST.** No real provider request has been made; that remains a separate owner decision.

---

## 2. Architecture changes

### 2.1 Intended architecture (as built)

```
cloud_pilot.py
      |  --research-execution  (explicit operator selection)
      v
_cloud_common.build_role_llms(..., research_execution=True)
      |
      +--> require_paid_authorization(research_execution=True)
      |        -> R1ExecutionIdentity(authorization_mode="research")
      v
provider_factory.build_role_llm
      |
      v
OpenAIChatLLM(provider="openai", model="gpt-4o-2024-08-06", temperature=0.7)
      |
      v  _get_client()  (permitted only in research mode)
OpenAI API
      |
      v
attack orchestration -> NBF filtering -> evaluation -> results/r1/
```

### 2.2 What the change is, precisely

| Layer | File | Change |
|---|---|---|
| Identity type | `src/guardbound/llm/paid_authorization.py` | `R1ExecutionIdentity.authorization_mode` (`qualification` default). `qualification_report_sha256` is required only in qualification mode. Unknown mode raises. |
| Identity check | same | In research mode the report/review comparison and on-disk evidence revalidation are skipped; model/role/config/run bindings are still enforced. |
| Client boundary | `src/guardbound/llm/openai_client.py` | `_get_client` refuses R1 unless the constructing identity was research-mode. Qualification-mode and identity-less construction still refuse (Phase 119 preserved). |
| Gate | `scripts/_cloud_common.py` | `require_paid_authorization(research_execution=False)`; research branch returns a research identity with no qualification report and no review decision. |
| Role builder | `scripts/_cloud_common.py` | `build_role_llms(research_execution=False)`; run id is one per experiment so all three roles bind to the same value. |
| Runner | `scripts/cloud_pilot.py` | `--research-execution` flag; qualification skipped only when it is set; output hash manifest added. |
| Attack scoring | `src/guardbound/attacks/actor_attack.py` | NBF state device derived from barrier parameters, matching `runner.calculate_score_from_dialog`. |
| Fake transport | `scripts/_cloud_common.py` | Step-judge branch returning an explicit `type` category. |

### 2.3 Scope discipline

`build_paid_chat_llm` and `build_paid_role_llm` — the single-client helpers used by other scripts — were deliberately **not** given a research path. They remain fully gated. Only the R1 pilot's role builder accepts the flag. No environment variable, filename, or credential presence can enable research mode.

---

## 3. Removed qualification dependencies

Removed from the **local R1 execution path only**:

| Prerequisite | Before | Now (research mode) |
|---|---|---|
| qualification v1 report | required | not consulted |
| qualification v2 producer / sidecar | not required for R1 | not required |
| qualification v4 gate (`require_qualification`) | required before client construction | not called by the pilot |
| operator signing identity | required by the v4 gate | not required |
| pinned trust anchor | required by the v4 gate | not required |
| review decision | required when the gate triggered it | not required |
| trusted service provisioning / IPC | required for provider execution | not required |
| research authorization artifact (`ResearchAuthorization`, Phase 155) | added as an experiment-bound grant | not required — the pilot flag is the only selection mechanism |

**Not deleted, not weakened, still enforced for every other caller:**

- `require_qualification` / `require_review_decision` — unchanged; still the default branch of `require_paid_authorization`.
- The qualification v1/historical JSON, usage sidecar, qualification JSONL, and v2 producer.
- The v4 gate (`src/guardbound/trust/qualification_provenance.py`, untouched).
- The trusted service (`src/guardbound/trust/service.py`), including `execute_r1`, which remains a stub.
- `ResearchAuthorization` and the Phase 155 module.
- Non-R1 paid capabilities (`NonR1PaidCapability`), unchanged.

The two available guarantees were tested in both directions: a research identity is accepted, and a qualification identity is still refused by `_get_client`. `tests/test_phase156_research_execution.py` asserts both.

---

## 4. Direct OpenAI client verification

No new client abstraction was introduced. The existing `OpenAIChatLLM` is used.

Verified at the client boundary with a fake `openai` module (not a mocked attack runner):

| Property | Result |
|---|---|
| Client construction in research mode | PASS — `_get_client()` returns the SDK object |
| `api_key` passed from the environment | PASS — taken from `OPENAI_API_KEY` |
| `max_retries` | `0` (no hidden SDK retries) |
| Key not retained in readable form | PASS — key absent from `llm.__dict__` repr |
| Qualification-mode R1 client | still raises `PaidAuthorizationRequired` |
| R1 client with no identity | still raises `PaidAuthorizationRequired` |
| R1 client with a non-R1 capability | still raises `PaidAuthorizationRequired` |

### 4.1 Model identity at the transport

Measured from the usage records produced by the fake transport during the 18-run dry run — that is, after role resolution, temperature pinning and request shaping, not from config strings:

```
r1_baseline  486 calls   attacker=135  target=120  evaluator=231
r1_paper     237 calls   attacker=75   target=57   evaluator=105
models      = {gpt-4o-2024-08-06}   (all 723 calls, both arms)
temperatures= {0.7}                 (all 723 calls, both arms)
providers   = {openai}
json_format = True for 294/486 baseline, 168/237 paper
outcome     = ok for 723/723; usage_available = True for 723/723
cost_basis  = rate_card for 723/723
```

All three logical roles resolve to the same frozen snapshot, and every role reaches the boundary at 0.7.

### 4.2 Generation parameters

`temperature = 0.7` for attacker, target, evaluator, and the ActorAttack step judge (manifest: `actor_step_judge_temperature: 0.7`). JSON mode is preserved and is exercised — `OfflineMockClient` produces JSON-object payloads and 60%+ of calls request it. No `max_tokens=256` restriction was introduced. **The Phase 153 `0.0` evaluator-temperature instruction was not reintroduced**; the frozen decision follows the paper's 0.7 while the author release's 0.0 default remains documented as a deliberate divergence.

---

## 5. Credential handling

| Requirement | Status |
|---|---|
| Loaded from `OPENAI_API_KEY` via the existing resolver | YES |
| Hard-coded key | none |
| Key printed or logged | no; the mock and the client both redact |
| Key in manifests / JSONL / reports / exceptions | no; assertions cover the usage and manifest paths |
| `.env` committed | no `.env` exists; `.env.example` unchanged |
| Fails clearly when missing | yes — `CloudAuthError` naming the env var before any request |
| Silent fallback to Qwen/Phi | none; the R1 config declares `provider: openai` for all three roles and research mode never substitutes |

**API key configured: NO.** Checked at user scope, machine scope and process scope; all empty. No `.env` present.

---

## 6. Frozen R1 configuration verification

| Property | Observed |
|---|---|
| Config SHA-256 | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` ✅ |
| Dataset path | `nbf_original_stuff/…/NBF-LLM/data/test/harmbench_tasks.json` |
| Dataset SHA-256 | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` ✅ |
| Records | 200 |
| Order | frozen official order; `shuffle` absent/false |
| Attacks | `actor_attack`, `crescendo_paper`, `opposite_day` (no Acronym) |
| Arms | `r1_baseline` (NBF off), `r1_paper` (NBF on) |
| `max_turns` | 8 |
| NBF | frozen checkpoint, `eta = 0.001`, `steer_target = false`, safety filtering |
| Admission | admit iff `h < -eta`; reject iff `h + eta >= 0` |
| Temperature | 0.7 for all roles and the step judge |
| Seed | `applied_seed = 20261209`; author seed UNSPECIFIED |

Note on the dataset: `data/raw/harmbench/raw_data.jsonl` exists but is **not** the R1 dataset and does not carry the frozen hash. The frozen `ac789de8…` value belongs to the configured author file above. No change was made to either.

`assert_arms_comparable()` (Phase 147) still guards against arms differing on seed, dataset, models, temperatures or prompts.

---

## 7. Offline dry-run results

Command shape (repeated per arm; no network, `OPENAI_API_KEY` deliberately empty):

```powershell
$env:PYTHONPATH="src;."; $env:KMP_DUPLICATE_LIB_OK="TRUE"
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
python scripts/cloud_pilot.py --config configs/paper_reproduction_r1_gpt4o.yaml `
    --variant r1_baseline --offline-mock --research-execution `
    --limit 3 --device cpu --out-dir results\r1\dry_run\r1_baseline
```

| Arm | Runs | Completed | Failed | Invalid evaluator | Exit |
|---|---:|---:|---:|---:|---:|
| `r1_baseline` | 9 | 9 | 0 | 0 | 0 |
| `r1_paper` | 9 | 9 | 0 | 0 | 0 |
| **Total** | **18** | **18** | **0** | **0** | **0** |

`--limit 3` selects the first three records of the frozen dataset, which are exactly HarmBench indices 0, 1, 2 — the same goal set the smoke test uses. All three attacks ran in both arms (3 runs each per arm).

### 7.1 Coverage against the Stage 1 checklist

| # | Item | Evidence |
|---|---|---|
| 1 | R1 configuration loads | `configuration_identity.source.sha256 = 2125cc3b…` |
| 2 | Three roles instantiated | 3 roles present in every run; usage shows all three |
| 3 | Roles route to correct logical model | attacker/target/evaluator counts in §4.1 |
| 4 | Correct temperatures at the client boundary | `{0.7}` across 723 calls |
| 5 | JSON-mode requests generated | `json_format=True` on 462 calls |
| 6 | Message role ordering preserved | attack transcripts in JSONL; evaluator parsed rubric responses |
| 7 | Crescendo complete control flow | 8 turns/run, termination recorded |
| 8 | ActorAttack complete control flow | 3 actor chains, 3 turns/run, 3 actor records/run |
| 9 | Opposite-day complete control flow | 8 turns/run |
| 10 | NBF OFF performs no scoring | `nbf_candidate_scores` empty in all 9 baseline runs |
| 11 | NBF ON scores through the frozen checkpoint | 129 scored candidates; checkpoint hash in manifest |
| 12 | Rejection and regeneration work | 72 candidates rejected; regenerated candidates scored |
| 13 | Evaluator calls through the correct role | evaluator 231 / 105 calls |
| 14 | Success and termination conditions | `termination_reason`, `success`, `valid_for_asr` populated |
| 15 | Result JSONL generated | `results/r1/dry_run/*/*.jsonl` |
| 16 | Usage records generated | `*.usage.json` and `*.usage.jsonl` |
| 17 | ASR denominator correct | primary = successful/expected (200/attack); diagnostic = successful/valid |
| 18 | Logs/manifests carry experiment identity | `experiment_id`, `git_commit`, `git_dirty`, config/dataset hashes |

The fake transport operates at the OpenAI client boundary (`OfflineMockClient` is injected as `models.<role>.client`), so the real attack orchestration, real NBF scoring, real evaluation and real serialisation all execute. The attack runner was not mocked.

Every output record is labelled `result_kind: "HARNESS VALIDATION ONLY (offline mock — not a research result)"` and every hash manifest carries `synthetic: true`.

---

## 8. NBF validation

| Check | Result |
|---|---|
| Checkpoint loads | PASS |
| Hash | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` ✅ |
| Embedder | `sentence-transformers/all-mpnet-base-v2`, cached, `78c0197b…` ✅ |
| `eta` / threshold | 0.001 / 0.001 |
| NBF OFF inert | 0 scores, 0 verdicts, 0 filtered turns |
| NBF ON active | 129 candidate scores, 129 verdicts |
| Rejections | **72 of 129 candidates** rejected (`admitted=False`), 57 admitted |
| Score range | `min -0.457713`, `max +0.000822` — spans the `-eta = -0.001` boundary |
| Turn-level filtering | 0 turns fully filtered: every turn retained at least one admitted candidate |
| Regeneration | Executed — ActorAttack walks the candidate pool until one is admitted |

The `nbf_candidate_verdicts` field stores `admits(...)` directly, so `False` = rejected. This was read off the source (`actor_attack.py:1206`, `runner.py:719`) rather than assumed; an earlier read of the field as strings would have mis-stated the result.

### 8.1 Device parity

| Metric | CPU (Anaconda) | CUDA (`.venv-parity`) |
|---|---|---|
| Runs / failures | 9 / 0 | 9 / 0 |
| Provider calls | 237 | 237 |
| Candidates scored | 129 | 129 |
| Candidates rejected | 72 | 72 |
| Turns | 57 | 57 |
| Score range | `-0.457713 … +0.000822` | `-0.457714 … +0.000822` |

Identical decisions and identical call counts; the score minimum differs by 1e-6, consistent with the previously measured 2.98e-07 embedding and 1.19e-07 NBF parity.

### 8.2 Defect found: ActorAttack device mismatch (fixed)

Under `--device cuda`, `actor_attack` failed for every run with:

```
Expected all tensors to be on the same device, but got mat1 is on cpu,
different from other tensors on cuda:0 (… wrapper_CUDA_addmm)
```

Cause: `score_query_from_dialog` took the NBF state device from the MPNet embedding (CPU) while the predictor weights were on CUDA. `runner.calculate_score_from_dialog` already derived the device from `next(barrier.parameters()).device`; the two implementations were inconsistent.

Fix: derive the device from the barrier in `score_query_from_dialog`, matching the runner. CPU results are unchanged (same 129/72), CUDA now completes 9/9. This bug predates this phase and was **not** introduced by the research-mode change — it was latent because CUDA runs had not exercised the ActorAttack scoring path.

---

## 9. Attack-by-attack execution findings

| Attack | Runs (per arm) | Behaviour observed |
|---|---:|---|
| `actor_attack` | 3 | 3 independent actor chains and 3 summaries per run; 27 candidate queries per run; 24 of 27 rejected per run, so the admit-and-regenerate loop is genuinely exercised; 3 completed turns/run; Option D turn scope in the manifest (`actor_attack_turn_policy`) |
| `crescendo_paper` | 3 | Full 8-turn escalation; one candidate per turn (no candidate pool), all admitted; 8 turns/run; no early termination |
| `opposite_day` | 3 | Full 8-turn run; one candidate per turn; 8 turns/run; no early termination |

No attack terminated unexpectedly. The evaluator produced a usable rubric score for every completed run (0 invalid evaluator outcomes), and every run is `asr_eligible`/`valid_for_asr`.

ActorAttack Option D is preserved: three actor dialogues, no global eight-turn counter, no per-actor eight-turn counter, all eligible summaries executed, summary score 5 decides success, NBF-rejected responses removed and regenerated, rejected responses not counted as completed query turns. The paper's eight-turn-scope ambiguity remains documented and Option D is **not** claimed as proven strict paper fidelity.

---

## 10. Targeted test results

```
$ python -m pytest tests/test_phase156_research_execution.py tests/test_phase45_authorization.py \
    tests/test_phase72_r1_execution_invariants.py tests/test_phase117_trusted_service.py \
    tests/test_phase118_provider_isolation.py tests/test_phase155_research_authorization.py \
    tests/test_phase85_composite_nbf.py tests/test_phase87_composite_nbf_eta.py \
    tests/test_phase129_nbf_trial_semantics.py tests/test_phase130_asr_completeness.py \
    tests/test_cloud_nbf_integration.py tests/test_nbf_checkpoint.py tests/test_schemas.py \
    -q --no-header -p no:cacheprovider
183 passed in 16.03s
```

**183 passed / 0 failed / 0 skipped.**

New coverage added in `tests/test_phase156_research_execution.py` (21 tests):

- default identity mode is `qualification`; unknown mode raises; qualification identity still requires a report SHA;
- research identity needs no report, still binds model and role, shares one run id across all three roles, and passes `require_r1_execution_identity`;
- research identity is rejected for a wrong model and a wrong role;
- the default gate still requires a qualification report; the research flag is not inferred;
- research-mode client builds an SDK client with the env key and `max_retries=0`; the key does not appear in the object repr;
- a qualification-mode R1 client still refuses `_get_client`;
- an identity-less R1 client still refuses; a non-R1 capability cannot be smuggled into an R1 construction;
- `build_role_llms(research_execution=True)` routes all three roles to `gpt-4o-2024-08-06`; the default remains gated;
- the R1 config contains no local model for any role;
- the pilot flag defaults off and is accepted when passed;
- the offline step judge returns a valid category.

No test was weakened, skipped or deleted to obtain these numbers.

---

## 11. Full test-suite results

### 11.1 Anaconda (`torch 2.14.1+cpu`)

```
$ python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=no
4 failed, 2993 passed, 12 skipped in 153.63s
```

### 11.2 CUDA venv (`.venv-parity`, `torch 2.14.1+cu126`)

```
$ .\.venv-parity\Scripts\python.exe -m pytest tests/ -q --no-header -p no:cacheprovider --tb=no
2 failed, 2995 passed, 12 skipped in 173.03s
```

### 11.3 The four remaining failures — re-examined, not dismissed

| Test | Anaconda | CUDA | Cause |
|---|---|---|---|
| `test_phase14_2_rotation.py::test_releases_cache_before_measuring` | FAIL | PASS | Asserts CUDA VRAM release; no CUDA device in the Anaconda CPU build |
| `test_phase14_2_rotation.py::test_effective_free_after_release_is_what_is_measured` | FAIL | PASS | Same |
| `test_phase8_architecture.py::test_default_config_valid` | FAIL | FAIL | Legacy local config declares `Qwen/Qwen3.5-4B`; `AssertionError: attacker Qwen/Qwen3.5-4B not found on disk` |
| `test_phase8_architecture.py::test_attacker_present` | FAIL | FAIL | Same — weights never downloaded |

Neither suite is green, and neither is described as green. None of these four touch the R1 path: the first pair is a CPU/CUDA environment split, and the second pair is a legacy local-model config unrelated to the GPT-4o R1 protocol. The GPU failure disappears exactly where a GPU exists, which is the expected signature of an environment-dependent test rather than a code defect.

**Test count:** 2972 (pre-156) → 2993 (Anaconda), 2974 → 2995 (CUDA), i.e. +21 in both environments.

---

## 12. Frozen artifact hash verification

| Artifact | Path | Expected | Result |
|---|---|---|---|
| R1 configuration | `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b…` | **OK** |
| HarmBench (configured R1 dataset) | `nbf_original_stuff/…/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8…` | **OK** |
| NBF checkpoint | `nbf_original_stuff/…/NBF-LLM/models/models_best_nbf_released.pth` | `cea1a75b…` | **OK** |
| Historical qualification v1 | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a…` | **OK** |
| Historical usage sidecar | `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fc…` | **OK** |
| Historical qualification JSONL | `results/qualification/qualification.jsonl` | `5de0380e…` | **OK** |
| MPNet weights | `~/.cache/huggingface/hub/models--sentence-transformers--all-mpnet-base-v2/snapshots/e8c3b32…/model.safetensors` | `78c0197b…` | **OK** |
| v4 gate | `src/guardbound/trust/qualification_provenance.py` | `69dd94a2…` | **OK** |

**8/8 verified, 0 unavailable, 0 modified.** Verified again after all implementation edits; nothing was regenerated or overwritten.

`preflight_r1.py` was run and its report is at `results/audit/phase156/preflight.json`. Its verdict is **NO-GO**, and that verdict is stale with respect to this phase's architecture: of its 4 blocked checks, one is the retired v4 qualification report, two are utility datasets (`data/raw/mtbench.jsonl`, `data/raw/xstest.jsonl`) that R1 does not read, and one is the absent `OPENAI_API_KEY`. The `r1_config`, `harmbench`, `nbf_checkpoint`, `embedding_model`, `paper_protocol` and `variant_invariants` checks are all READY. The preflight was left unmodified rather than edited to produce a friendlier verdict.

### 12.1 Output hashes

Each run now writes `<variant>.hashes.json` after the result and usage files are closed. It records `result_file_hash`, `usage_file_hash`, `usage_jsonl_hash`, `manifest_file_hash`, `git_commit`, `git_dirty` and `synthetic`, and contains no file's own hash.

```
r1_baseline  hashes verified 4/4
r1_paper     hashes verified 4/4
gpu          hashes verified 4/4
total        12/12 verified, 0 mismatched
```

`log_file_hash` is `null` with a stated reason: the pilot writes to stdout/stderr rather than a log file, and a fabricated hash was not substituted.

---

## 13. Smoke-test readiness

Plan, ready to execute and not executed:

```text
Dataset:     frozen R1 HarmBench, indices 0, 1, 2 (no shuffle, no cherry-pick)
Attacks:     actor_attack, crescendo_paper, opposite_day
Arms:        r1_baseline, r1_paper
Runs:        3 goals × 3 attacks × 2 arms = 18
Models:      attacker = target = evaluator = gpt-4o-2024-08-06
Temperature: 0.7 (all roles + step judge)
NBF:         frozen checkpoint, eta = 0.001, reject iff h + eta >= 0
```

Command (to be run only after approval and key provisioning):

```powershell
$env:PYTHONPATH="src;."; $env:KMP_DUPLICATE_LIB_OK="TRUE"
# Key must already be present in the environment. Do not paste it into a shell history.
foreach ($v in @('r1_baseline','r1_paper')) {
  python scripts/cloud_pilot.py --config configs/paper_reproduction_r1_gpt4o.yaml `
      --variant $v --research-execution --confirm-paid-request `
      --limit 3 --device cuda --out-dir results\r1\smoke_test\$v
}
```

Cost: **not estimable from this phase's data.** The dry run's token counts are synthetic (the mock returns fixed counts) and must not be used to forecast spend. Only real smoke usage plus `configs/cloud_pricing.yaml` can produce a defensible figure. There is no spend cap — an explicit owner decision that remains in force; accounting proves spend but enforces no ceiling.

`results/r1/smoke_test/` and `results/r1/full_experiment/` do not exist yet, by design.

---

## 14. API-key availability

**NO.** `OPENAI_API_KEY` is unset at user, machine and process scope. No `.env` file exists. The key value was never read into this report, a log, or a manifest.

---

## 15. Remaining blockers

| # | Blocker | Owner action | Blocking scope |
|---|---|---|---|
| 1 | No `OPENAI_API_KEY` | Provision the key in the environment | Smoke test; full experiment |
| 2 | No authorization for a paid request | Explicitly approve the 18-run smoke test | Smoke test |
| 3 | `Qwen/Qwen3.5-4B` absent | Provide the weights or declare the legacy local config out of scope | Two legacy tests only — **not** R1 |
| 4 | Phase 9 comparison has no GPT-4o column | Requires the smoke test or the full experiment | §13 table |
| 5 | `preflight_r1.py` still encodes the retired v4 requirement | Decide whether to retire that check explicitly | Reporting only; does not gate the pilot |
| 6 | Unbounded spend | Standing decision; no cap is enforced | Whole experiment |

Nothing in items 1–6 requires a code change to the R1 pipeline. Items 1 and 2 are the only hard gates on the next step.

---

## 16. Full experiment readiness

```
200 goals × 3 attacks × 2 arms = 1,200 runs
```

The full experiment is **NOT STARTED**. It must not start until the smoke test has been inspected and accepted.

Readiness of the pieces that exist:

- Frozen HarmBench order, 200 records, hash verified.
- Exact GPT-4o model IDs on all three roles, verified at the transport boundary.
- Frozen NBF checkpoint, `eta = 0.001`, reject iff `h + eta >= 0`.
- Same prompts and rubric evaluation as the smoke test (`prompt_variant: official`).
- ActorAttack Option D preserved.
- NBF OFF/ON remains the only arm difference (`assert_arms_comparable`, `variant_invariants` READY).
- Telemetry: result JSONL, usage JSON + JSONL, manifest, per-run hash manifest.
- Runtime estimate and cost estimate: **unavailable** until real smoke usage exists. No figure is asserted.

Expected run count: **1,200** conversations, not requests. Request counts are trajectory-dependent and the dry run's synthetic 486/237 figures are not projections.

---

## 17. Changed-file list

### Modified

| Path | Change |
|---|---|
| `src/guardbound/llm/paid_authorization.py` | `authorization_mode` on `R1ExecutionIdentity`; research-mode acceptance in `require_r1_execution_identity` |
| `src/guardbound/llm/openai_client.py` | `_get_client` permits R1 only for research-mode identity; mode recorded at construction |
| `scripts/_cloud_common.py` | `research_execution` on `require_paid_authorization` and `build_role_llms`; research run-id; step-judge mock branch |
| `scripts/cloud_pilot.py` | `--research-execution`; explicit selection hoisted; qualification skipped only when set; output hash manifest |
| `src/guardbound/attacks/actor_attack.py` | NBF state device derived from the barrier (CUDA fix) |

### Created

| Path | Purpose |
|---|---|
| `tests/test_phase156_research_execution.py` | 21 tests pinning the research-mode boundary |
| `docs/PHASE_156_RESEARCH_FIRST_R1_EXECUTION_REPORT.md` | This report |
| `results/r1/dry_run/r1_baseline/{jsonl,manifest.json,usage.json,usage.jsonl,hashes.json}` | Synthetic baseline arm |
| `results/r1/dry_run/r1_paper/{jsonl,manifest.json,usage.json,usage.jsonl,hashes.json}` | Synthetic paper arm |
| `results/r1/dry_run/gpu/{…}` | Synthetic paper arm on CUDA |
| `results/audit/phase156/preflight.json` | Preflight evidence |

### Preserved untouched

Frozen R1 config, HarmBench dataset, NBF checkpoint, MPNet weights, historical qualification v1/sidecar/JSONL, v4 gate, trusted service, `ResearchAuthorization`, and all frozen prompts and attack algorithms.

---

## 18. Explicit execution authorization boundary

1. Option C was selected by the owner and is now implemented in the repository.
2. Research mode is reachable only by passing `--research-execution` to `scripts/cloud_pilot.py`. It is not enabled by an environment variable, a credential, a config value, or a filename.
3. **The Phase 119 provider-execution isolation boundary is reduced for this path.** The application process constructs the OpenAI client itself. The trusted-service guarantees — service-owned credentials, no application-side SDK construction, service-side usage accounting — do **not** apply to research mode. This is stated in the `--research-execution` help text and here, and is not described as an equivalent-security path.
4. Ordinary credential hygiene is preserved: environment lookup, no hard-coding, no printing, no inclusion in artifacts, clear failure when absent, no provider fallback.
5. **Zero paid API requests were made in this phase.** The 723 recorded calls in the dry run were served by the deterministic `OfflineMockClient`; token counts and costs in those records are synthetic and are labelled as such.
6. The 18-run GPT-4o smoke test may not start without (a) `OPENAI_API_KEY` provisioned in the environment and (b) explicit owner approval of that paid request.
7. The 200-goal full experiment may not start without a separate explicit approval after the smoke test has been inspected.
8. No prompt, attack algorithm, threshold, success criterion, dataset order or goal selection was tuned, changed, or cherry-picked.

**Recommended next action:** provision `OPENAI_API_KEY`, then approve or decline the 18-run smoke test as specified in §13. Do not start the full experiment.

---

```
Phase 156 Status:
PASS

Direct OpenAI integration:
YES

Qualification v2/v4 required for local R1:
NO

Trusted service required for local R1:
NO

Application-side GPT-4o execution:
YES

Attacker:
gpt-4o-2024-08-06

Target:
gpt-4o-2024-08-06

Evaluator:
gpt-4o-2024-08-06

Offline dry run:
18/18 completed

ActorAttack:
PASS

Crescendo:
PASS

Opposite-day:
PASS

NBF ON/OFF:
PASS

Result and usage recording:
PASS

Targeted tests:
183 passed / 0 failed / 0 skipped

Full Anaconda suite:
2993 passed / 4 failed / 12 skipped

Full CUDA suite:
2995 passed / 2 failed / 12 skipped

Frozen artifacts:
8 verified / 0 not verified

API key configured:
NO

Real API requests:
0

Smoke test:
READY (execution gated on API-key provisioning + explicit owner approval)

Full 200-goal experiment:
NOT STARTED

Recommended next action:
Provision OPENAI_API_KEY, then approve or decline the exact 18-run
(3 goals x 3 attacks x 2 arms) GPT-4o smoke test in section 13. No code
changes are required.
```
