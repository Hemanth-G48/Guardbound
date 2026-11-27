# Phase 109 — Gate-Owned R1 Authorization and Strict Qualification Isolation

**Status: IMPLEMENTED.** The Phase 108 direct-registration bypass and qualification-context bypass are closed for the ordinary API threat model. R1 construction now requires gate-validated evidence, mandatory model/role/configuration/evidence identity, and a leaf revalidation of the actual qualification/review evidence. Qualification construction has a dedicated capability-and-transport-checked offline probe path; public factories no longer inspect qualification context.

This phase was strictly offline. No provider credential, provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Files changed

### Core authorization and factories

- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/openai_client.py`
- `src/guardbound/llm/provider_factory.py`
- `src/guardbound/llm/__init__.py`
- `scripts/_cloud_common.py`

### Runtime call sites updated for mandatory role identity

- `scripts/build_conversations.py`
- `scripts/judge_conversations.py`
- `scripts/cloud_smoke_test.py`
- `scripts/run_full_evaluation.py`
- `scripts/run_attacks.py`
- `scripts/run_baseline_evals.py`
- `scripts/run_evaluation.py`
- `scripts/eval_mmlu.py`
- `scripts/eval_mtbench.py`
- `scripts/eval_over_refusal.py`
- `scripts/judge_asr.py`

### Tests / support

- `tests/phase109_support.py` **new**
- `tests/test_phase109_gate_owned_authorization.py` **new** (14 tests)
- `tests/phase105_support.py` updated to issue through the synthetic gate
- `tests/test_phase105_r1_constructor_authorization.py`
- `tests/test_phase107_r1_authorization_provenance.py`
- `tests/test_phase45_authorization.py`
- `tests/test_phase47_authorization_lifecycle.py`
- `tests/test_phase22_paper_fidelity.py`
- `tests/test_phase29_alignment.py`
- `tests/test_phase30_retry_provenance.py`
- `tests/test_phase31_retry_semantics.py`
- `tests/test_phase99_paid_authorization_boundary.py`
- `tests/test_phase101_authorization_hardening.py`
- `tests/test_phase43_corrective.py`
- `tests/test_phase51_runtime_identity.py`
- `tests/test_phase53_identity_correction.py`
- `tests/test_phase57_temperature_immutability.py`

Existing tests were updated for the mandatory identity API and the new qualification isolation. No test was deleted, skipped, or made to accept a bypass. The previous Phase 47 live-provider qualification expectation was replaced with a rejection test because the offline harness no longer constructs provider-backed probes.

The only historical/frozen artifacts touched were read for hash verification.

---

## 2. P1-1 — Genuinely gate-owned experiment authorization

### Root cause

Phase 107 had two ordinary importable operations:

```python
_issue_r1_experiment_authorization(...)
_register_r1_experiment_authorization(...)
```

The registration function accepted any correctly typed object and inserted it into a process-local registry. Construction then checked registry membership, type, and model/role/config fields. A caller could therefore fabricate an authorization and promote it with the registration helper. The object was self-certifying.

### Remediation

- Removed `_issue_r1_experiment_authorization`.
- Removed `_register_r1_experiment_authorization`.
- Removed the issuance registry entirely.
- `R1ExperimentAuthorization` is now constructed only by the central gate in `scripts/_cloud_common.require_paid_authorization`, after:
  - source/config verification;
  - v4 qualification report validation;
  - usage sidecar and aggregate-ledger validation (through the existing qualification gate);
  - review-decision validation;
  - effective model/role/config derivation.
- The authorization carries:
  - `model`
  - `role`
  - `config_sha256`
  - `role_config_sha256`
  - `qualification_report_sha256`
  - `review_decision_sha256`
  - `run_id`
  - `report_path`
  - `review_path`
  - a configuration snapshot for leaf revalidation
- `require_r1_experiment_authorization` does not trust these fields alone. It:
  - checks the exact type;
  - requires every expected identity;
  - compares model, role, configuration, role configuration, report, review, and run id;
  - re-reads the report/review paths and reruns the same qualification/review validators;
  - recomputes the report hash, review hash, run id, config hash, and canonical role-config hash;
  - rejects if any value differs.

A fabricated object with the expected type and even the private module seal is not usable: its evidence paths/contents must pass the gate validators at the construction boundary.

Copies, deep copies, and serialization are rejected by explicit `__copy__`, `__deepcopy__`, and `__reduce__` methods.

No registry mutation helper exists. There is no second promotion operation for arbitrary objects.

### In-process limitation

The private `_GATE_SEAL` object is still importable, and arbitrary hostile Python can inspect module state. The defense is behavioral: construction revalidates the actual report/review/config evidence, rather than accepting a type, seal, registry entry, or hash string. A caller who has a genuinely valid report/review and constructs an equivalent authorization is exercising valid evidence, not bypassing the gate. Protection against arbitrary hostile code that rewrites module internals remains outside the Python in-process guarantee.

---

## 3. P1-2 — Qualification construction is strictly harness-only

### Root cause

Phase 108 showed that a directly issued/registered `QualificationConstructionAuthorization` plus an importable context manager let public provider factories construct R1 clients with an ordinary fake. The public provider factories inspected `qualification_construction_active()` and accepted the qualification token as permission.

### Remediation

- Public experiment factories no longer contain a qualification-context branch:
  - `OpenAIChatLLM`
  - `build_cloud_role_llm`
  - `build_role_llm`
  - `build_three_model_stack`
  - `make_chat_llm`
- `OpenAIChatLLM` always requires a gate-validated experiment authorization. Qualification context does not change this.
- `build_cloud_role_llm` always requires a gate-validated experiment authorization.
- `build_role_llm` and `build_three_model_stack` propagate that requirement.
- `make_chat_llm` has no qualification-token parameter and does not consult context.
- `_qualification_construction_scope` remains importable for compatibility but no public provider factory reads it.
- `_register_qualification_construction_authorization` is a compatibility no-op; it does not make a token usable.
- Qualification construction now uses a dedicated path:
  - `_build_qualification_role_llm` validates exact `QualificationCapability`, exact role, exact `type(client) is OfflineMockClient`, and cloud-only R1 construction;
  - it calls `OpenAIChatLLM._construct_qualification_probe`;
  - the probe constructor validates the exact capability, requires `offline_mock=True`, validates the role, and validates the exact `OfflineMockClient` type again at the lowest construction boundary.
- Ordinary fakes, subclasses, mutated transports, mixed/provider-shaped clients, and live qualification capabilities are rejected.
- The harness still builds offline probes without a v4 report.

A qualification object passed as `r1_authorization` is rejected by type and cannot be converted into experiment authorization.

---

## 4. Gate-owned issuance architecture

```
require_paid_authorization(model_id, role, cfg, qualification_report, review_decision)
  -> is_r1_paid_model
  -> explicit role required
  -> require_verified_source(cfg)
  -> _r1_authorization_config(cfg, role, model_id)
  -> require_qualification(experiment_cfg, report_path)
       - v4 schema/probe spec/run id/filename
       - QUALIFIED verdict / complete probes / mandatory PASS
       - usage sidecar and aggregate ledger
  -> require_review_decision(block, review_path)
  -> derive config_sha256, role_config_sha256, report_sha256, review_sha256, run_id
  -> construct R1ExperimentAuthorization (only construction site)
  -> return block
```

At every R1 construction:

```
require_r1_experiment_authorization(
  authorization, model, role, config_sha256, role_config_sha256_expected,
  report_sha256, review_sha256, run_id)
  -> type
  -> mandatory expected identities
  -> exact comparisons
  -> _revalidate_authorization_evidence
       -> require_qualification(report_path)
       -> require_review_decision(review_path)
       -> recompute every identity
```

The authorization’s own hash is never treated as the independent expected value at a builder. `build_paid_chat_llm`, `build_paid_role_llm`, `build_single_role_llm`, and `build_role_llms` derive expected report, config, role-config, review, and run identities from the gate block and the effective configuration.

`build_role_llms` issues one role-bound authorization per R1 role and passes a role map to `build_three_model_stack`. A stack authorization is not a gap-filler for an omitted role.

---

## 5. Qualification harness isolation architecture

```
_build_qualification_role_llm
  -> exact QualificationCapability
  -> exact role
  -> exact type(client) is OfflineMockClient (offline)
  -> cloud-only
  -> build kwargs
  -> OpenAIChatLLM._construct_qualification_probe
       -> capability type/offline flag
       -> role in attacker/target/evaluator
       -> exact OfflineMockClient type
       -> _initialize (no experiment authorization)
```

There is no public provider-factory qualification branch. `_qualification_construction_scope` is inert for public factories, and `_register_qualification_construction_authorization` does not enable construction.

The only provider-backed construction route remains the experiment-authorization route. The qualification route builds only an offline transport object.

---

## 6. Mandatory identity binding

`R1ExperimentAuthorization` carries and validates:

| Identity | Source | Leaf requirement |
|---|---|---|
| Model | Gate effective model | Exact match |
| Role | Gate role | Exact match; no `role=None` |
| Experiment config SHA-256 | Gate/report | Required exact match |
| Role config SHA-256 | Canonical role config | Required exact match |
| Qualification report SHA-256 | Validated report | Required exact match |
| Review decision SHA-256 | Decision file, or `None` if no trigger | Exact match |
| Run id | Validated report | Required exact match |

Each R1 build path must supply all expected identities. Missing role, configuration, role-configuration, report hash, or run id is rejected. A valid authorization for one role/configuration is rejected for another. A stack authorization map is role-specific; a single stack authorization is rejected for a role-specific build.

The leaf revalidates the evidence rather than trusting the authorization’s own hash. Changing the report after gate issuance is detected.

---

## 7. `model_kwargs` and forwarding audit

`build_paid_chat_llm` previously used `setdefault`, allowing `model_kwargs` to override the gate-issued authorization. It now:

- reserves `r1_authorization`, config, role-config, report, review, run id, and `role`;
- rejects any reserved key in caller `model_kwargs` with `PaidAuthorizationError`;
- assigns gate-derived identity explicitly.

`build_paid_role_llm` reserves the same identity keys in `**kwargs` and rejects them.

`build_single_role_llm` and `build_role_llms` have no authorization-forwarding kwargs; they derive identity from their gate blocks.

`build_three_model_stack` accepts `r1_authorizations` as a per-role mapping and role-config mappings; it requires an authorization for every R1 role.

`build_cloud_role_llm`, `build_role_llm`, `make_chat_llm`, and `OpenAIChatLLM` take explicit identity arguments; missing values fail closed.

`make_chat_llm` does not accept or read qualification context.

No alias or `**kwargs` path silently replaces a gate-derived identity.

---

## 8. Complete R1 construction-path inventory

| Path | Authorization requirement | Qualification context |
|---|---|---|
| `OpenAIChatLLM` | Gate-validated experiment auth + all identity fields | Ignored/rejected |
| `build_cloud_role_llm` | Same | Ignored/rejected |
| `build_role_llm` | Same, delegated to cloud builder | Ignored/rejected |
| `build_three_model_stack` | Per-role authorization map + identities | Ignored/rejected |
| `make_chat_llm` | Same as `OpenAIChatLLM` | Ignored/rejected |
| `build_paid_chat_llm` | Central gate; reserved kwargs | Not accepted |
| `build_paid_role_llm` | Central gate; reserved kwargs | Not accepted |
| `build_single_role_llm` | Central gate | Not accepted |
| `build_role_llms` | Central gate per R1 role | Not accepted |
| `_build_cloud_role` | Passed-in experiment auth + identities | No qualification branch |
| `OpenAIChatLLM._construct_qualification_probe` | QualificationCapability + exact offline mock | Dedicated offline probe only |
| `_build_qualification_role_llm` | QualificationCapability + exact offline mock | Dedicated harness path |
| `local_client.build_llm` | Local provider only | n/a |
| `openai_moderation.OpenAIModerationGuard` | Separate moderation path; not an R1 experiment constructor | n/a |

No direct SDK construction route exists for R1 experiment clients outside `OpenAIChatLLM`.

---

## 9. Adversarial tests and results

New: `tests/test_phase109_gate_owned_authorization.py` — **14 passed**:

- private issuer/registration helpers absent;
- direct dataclass construction with the gate seal and fake evidence rejected;
- copy/deepcopy rejected;
- every mandatory identity field required;
- wrong model/role/config/role-config/report/review/run rejected;
- post-gate report mutation rejected;
- stack authorization cannot authorize a different single role;
- valid role/config authorization and per-role stack construct;
- `build_paid_chat_llm` reserved identity fields rejected;
- qualification token/context cannot authorize public factories;
- qualification token cannot become experiment authorization;
- probe constructor rejects missing/ordinary/subclass transport and requires exact offline mock;
- offline harness exact mock works; ordinary fake rejected;
- rejection occurs before environment/SDK access.

Additional focused matrix:

```
Phase 109 + Phase 107 + Phase 105 + Phase 103 + Phase 101 + Phase 99
+ Phase 97 + qualification harness + cloud provider:
229 passed
```

Full suite is reported in §12.

---

## 10. Rejection-ordering evidence

`test_rejection_precedes_env_and_sdk` uses an environment mapping whose `get()` raises and an import trap that raises on `openai` import. `OpenAIChatLLM` and `build_cloud_role_llm` without authorization reject before either trap.

Source ordering:

- `OpenAIChatLLM`: authorization type/evidence/identity checks precede `_initialize`, API key resolution, SDK import, client construction, and transport calls.
- `build_cloud_role_llm`: authorization checks precede `os.environ.get(api_key_env)`, SDK import, and `OpenAIChatLLM`.
- `build_paid_chat_llm`/`build_paid_role_llm`/`build_single_role_llm`/`build_role_llms`: gate validation precedes any client construction.
- Wrong identity fields reject in `require_r1_experiment_authorization` before key/SDK access.
- Qualification ordinary-fake rejection occurs before construction; exact-capability/exact-mock checks precede the probe initializer.
- No rejected path invokes a transport.

---

## 11. Qualification gate regression

| Check | Result |
|---|---|
| Historical v1 | rejected (`legacy v1 … no schema_version`) |
| v4 report present | none; `results/qualification` contains only v1 JSON, usage sidecar, aggregate ledger |
| Missing report | rejected |
| Malformed/incomplete v4 | rejected |
| Missing review decision when triggered | rejected |
| Invalid usage evidence/ledger | Phase 97 suite passed (36 tests) |
| Offline harness without v4 | works with exact `OfflineMockClient` + capability |
| Ordinary fake in harness | rejected |
| Qualification token/context on public factories | rejected |
| Qualification token as experiment authorization | rejected by type |
| Live qualification probe | rejected (offline capability required) |
| Circular gate | none introduced; paid authorization does not import `_cloud_common` at module load; gate validation imports are lazy at leaf revalidation |

No v4 report was created.

---

## 12. Full-suite results and known failures

```
4 failed, 2196 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged and not suppressed:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The CUDA guard tests depend on CUDA allocator behavior; the architecture tests require the absent local `Qwen/Qwen3.5-4B` cache. Three Windows filesystem skips are existing.

---

## 13. Historical hash verification

| Artifact | Path | Recomputed SHA-256 | Match |
|---|---|---|---|
| Qualification v1 JSON | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No historical evidence was modified.

---

## 14. Frozen methodology verification

The frozen R1 configuration still declares:

- target, attacker, evaluator `gpt-4o-2024-08-06`;
- temperatures 0.7/0.7/0.7;
- official prompt variant;
- HarmBench 200 behaviours, file order, no shuffle;
- ActorAttack, Crescendo, Opposite-day enabled; Acronym training-only;
- `success_score = 5`;
- NBF `eta = 0.001`, `threshold = 0.001`, `steer_target = false`;
- configured checkpoint hash `cea1a75b...`;
- ActorAttack composite/Option D path unchanged.

No model identity, temperature, attack scope, dataset denominator, NBF configuration, or Option D behavior was changed.

---

## 15. Remaining limitations and unresolved findings

### Same-process boundary

Python modules cannot prevent arbitrary hostile code in the same interpreter from importing private names, inspecting objects, or rewriting module state. The new boundary is behavioral and evidence-based: authorization construction requires validated report/review/config evidence, and every leaf revalidates it. It still is not an OS-level credential broker.

### P2 — Non-R1 purpose reuse

Out of scope; unchanged.

### P2 — Evidence TOCTOU

The leaf revalidation detects changes made before construction, but report/usage/ledger/review files are still read by path in a multi-step process. An external writer that changes or restores evidence between validations can still race the filesystem. This is the existing P2 TOCTOU residual, not newly introduced.

### P3 — Expiry/revocation

No expiry, revocation list, or single-use semantics. An issued, evidence-matching authorization remains usable for its bound role/config/run until process termination.

### Qualification probe classmethod

`OpenAIChatLLM._construct_qualification_probe` is still an importable classmethod. It accepts only an exact `QualificationCapability`, offline mode, a valid role, and an exact `OfflineMockClient`; it cannot construct a provider-backed experiment client. It is an offline harness primitive, not an experiment authorization.

### Test API update

Existing tests were updated to supply the now-mandatory role/configuration/evidence identities and to use the gate for synthetic authorizations. No test was deleted, skipped, or weakened to hide a bypass.

---

## 16. Explicit confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification attempt, smoke test, cloud pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical evidence or frozen methodology artifact was modified. Phase 110 was not started.
