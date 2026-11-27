# Phase 107 — R1 Authorization Provenance, Qualification Isolation and Identity Binding

**Status:** IMPLEMENTED — P1-1 and P1-2 closed for the ordinary in-process API threat model. P2 configuration/role binding is enforced on all gate-driven paths and on explicit expected-identity parameters; residual P2/P3 gaps are documented below.

**Scope:** offline only. No provider credential was read, no provider SDK client was constructed, no network request was made, and no qualification, smoke test, pilot, attack, benchmark, or experiment was run.

---

## 1. Files changed

| File | Change |
|---|---|
| `src/guardbound/llm/paid_authorization.py` | Process-local issuance registry keyed by object id but requiring the registered object to be the same object (prevents Python id reuse); two-phase issuance (`_issue_*` creates, gate/harness registers); role/config fields on `R1ExperimentAuthorization`; registry and identity validation in `require_r1_experiment_authorization`; qualification construction token/context; `qualification_construction_active()`. |
| `src/guardbound/llm/openai_client.py` | R1 construction requires a registered gate authorization; qualification tokens removed from the public constructor; public `OpenAIChatLLM` rejects even an active qualification context; the harness uses a private `_construct_qualification_probe` constructor; expected role/config validation. |
| `src/guardbound/llm/provider_factory.py` | `build_cloud_role_llm`, `build_role_llm`, `build_single_role_llm`, `build_three_model_stack` reject unregistered R1 authorizations and qualification-only construction; expected role/config checks; qualification token parameters removed. |
| `src/guardbound/llm/__init__.py` | `make_chat_llm` forwards `r1_config_sha256`; no qualification-token parameter. |
| `scripts/_cloud_common.py` | Central gate registers authorizations only after successful qualification/review validation; qualification harness enters the dedicated context and constructs through the internal path; expected config propagation to lower builders. |
| `tests/phase105_support.py` | Synthetic test authorizations are registered explicitly. |
| `tests/test_phase105_r1_constructor_authorization.py` | Qualification issuer import updated after it was removed from the public cloud-common surface. |
| `tests/test_phase107_r1_authorization_provenance.py` | New adversarial provenance/isolation suite (14 tests). |
| `docs/audit/PHASE_107_IMPLEMENTATION_REPORT.md` | This report. |

No historical evidence, frozen configuration, dataset, checkpoint, or methodology file was modified.

---

## 2. P1-1 — Gate-free R1 authorization issuance

### Root cause

Phase 105 made `R1ExperimentAuthorization` a sealed dataclass and made constructors require it, but the seal was an ordinary module-level object and the private issuer returned a fully formed object. Any caller could import `_issue_r1_experiment_authorization`, supply arbitrary model/config/report/review strings, and pass the result to `OpenAIChatLLM`. The constructor checked class and seal, not **provenance**. The object was therefore self-certifying.

### Remediation

Issuance is now two-phase and gate-controlled:

1. `_issue_r1_experiment_authorization(...)` creates the object but **does not register it**.
2. `_register_r1_experiment_authorization(...)` is called by the central gate only after:
   - `require_verified_source(cfg)`;
   - the v4 qualification report and usage evidence validation;
   - the aggregate-ledger row validation;
   - the review-decision validation;
   - role/config derivation.
3. Every construction boundary calls `require_r1_experiment_authorization`, which checks:
   - exact class;
   - **object identity is in the process-local issuance registry**;
   - R1 model identity;
   - authorization role against the construction role when both are known;
   - authorization configuration SHA-256 against an explicitly supplied expected SHA-256.

A direct private-issuer result is not registered and is rejected with `PaidAuthorizationRequired`. Fabricated objects, shallow copies, deep copies, and deserialized objects have different identities and are rejected. A copied object cannot inherit registry membership. The registry stores a strong reference to the issued object and checks identity, so a later object that reuses a garbage-collected object id cannot inherit an old registration.

The registry is process-local and deliberately not a substitute for arbitrary hostile-code isolation. Private registration helpers remain importable in the same process; see §12.

### Threat model

Protected against:

- ordinary public constructor/factory calls without authorization;
- `_authorized` scope alone;
- direct import and invocation of the private issuer **without the gate registration step**;
- caller-supplied model/config/report/review hashes used to fabricate an authorization;
- fabricated authorization-shaped objects;
- copied or deserialized authorization objects;
- wrong model, wrong role, wrong expected configuration.

Not claimed:

- protection against arbitrary hostile Python code with unrestricted introspection;
- protection against a caller that imports private registry/context helpers;
- OS/process-level isolation.

---

## 3. P1-2 — Qualification construction is harness-only

### Root cause

Phase 105 added `QualificationConstructionAuthorization`, but public experiment constructors and factories accepted it as an alternative to an experiment authorization. `_issue_qualification_construction_authorization` also required no `QualificationCapability`, so it could be called directly and the result forwarded through `make_chat_llm(**kwargs)` to an ordinary fake transport.

### Remediation

Qualification authorization was removed from **all public experiment constructor and factory parameters**:

- `OpenAIChatLLM`
- `build_cloud_role_llm`
- `build_paid_role_llm`
- `build_role_llm`
- `build_single_role_llm`
- `build_three_model_stack`
- `make_chat_llm`

Passing `qualification_authorization=` to those APIs is now a `TypeError`; it is not accepted as a credential.

Qualification construction is routed through the dedicated internal path:

```
_build_qualification_role_llm
  -> validates QualificationCapability (exact class)
  -> validates type(client) is OfflineMockClient
  -> validates the intended role and offline-only transport
  -> issues and registers QualificationConstructionAuthorization
  -> enters _qualification_construction_scope(authorization)
  -> _build_cloud_role -> build_cloud_role_llm
       R1 + no experiment authorization + registered qualification token
```

The context is not an experiment authorization. Public `OpenAIChatLLM` rejects R1 construction even when the qualification context is active; the harness uses the private `OpenAIChatLLM._construct_qualification_probe` classmethod. The context is only entered by `_build_qualification_role_llm`; no public experiment constructor opens it. R1 construction inside the context is still rejected if a `NonR1PaidCapability` or an R1 experiment authorization is supplied.

`QualificationConstructionAuthorization` remains as an internal type for compatibility, but no public constructor or factory accepts it. A qualification object cannot be converted, copied, or forwarded into an experiment authorization.

The harness retains offline execution before any v4 report exists: `cloud_model_qualification.py` calls `_build_qualification_role_llm` directly with a `QualificationCapability` and an exact `OfflineMockClient`.

---

## 4. P2 — Configuration and role identity binding

`R1ExperimentAuthorization` now carries:

| Field | Source |
|---|---|
| `model` | Exact effective R1 model |
| `config_sha256` | Gate-derived experiment configuration SHA-256 |
| `qualification_report_sha256` | Validated report hash |
| `review_decision_sha256` | Validated review-decision hash, when present |
| `role` | Gate role (`attacker`, `target`, `evaluator`, or `None`) |

The central gate issues each authorization with the validated role and configuration. Lower constructors validate:

- `authorization.role != expected_role` → reject;
- `authorization.config_sha256 != expected_config_sha256` → reject.

Gate-driven paths pass the expected configuration SHA-256 explicitly:

- `build_paid_chat_llm`
- `build_paid_role_llm`
- `build_single_role_llm`
- `build_role_llms`
- `_build_cloud_role`

`build_role_llms` currently issues a stack-level authorization with `role=None`; individual provider roles are passed to `build_three_model_stack`, but a stack authorization is intentionally stack-scoped. Direct role-specific reuse is rejected when the gate issued a role-bound authorization.

Residual P2 detail: a direct lower-level caller can omit `r1_config_sha256`; in that case the constructor checks the authorization’s own model/role but has no independent expected configuration to compare. This does not create a new object; it is documented as an open P2 residual rather than silently claimed fixed.

---

## 5. Authorization issuance and construction call graph

### Experiment authorization

```
require_paid_authorization(model, cfg, role, qualification_report, review_decision)
  -> require_verified_source(cfg)
  -> _r1_authorization_config(...)
  -> require_qualification(...)
  -> require_review_decision(...)
  -> _issue_r1_experiment_authorization(...)
  -> _register_r1_experiment_authorization(...)
  -> {gated: True, authorization, ...}
        |
        +--> build_paid_chat_llm       -> OpenAIChatLLM
        +--> build_paid_role_llm       -> build_role_llm -> build_cloud_role_llm
        +--> build_single_role_llm     -> build_role_llm
        +--> build_role_llms           -> build_three_model_stack
                                             -> build_role_llm
                                                  -> build_cloud_role_llm
                                                       -> OpenAIChatLLM
        +--> make_chat_llm             -> OpenAIChatLLM
```

### Qualification construction

```
cloud_model_qualification._build_qualification_role_llm
  -> exact QualificationCapability
  -> type(client) is OfflineMockClient
  -> _qualification_construction_scope(authorization)
  -> _build_cloud_role
  -> build_cloud_role_llm (no experiment authorization)
  -> OpenAIChatLLM._construct_qualification_probe
```

### Enforcement points

- `OpenAIChatLLM.__init__`: lowest R1 boundary.
- `build_cloud_role_llm`: provider-level factory.
- `build_role_llm`, `build_single_role_llm`, `build_three_model_stack`: public factories.
- `make_chat_llm`: Python-level factory.
- `_build_cloud_role`: cloud-common internal factory.
- `_build_qualification_role_llm`: harness-only qualification path.

Every reachable R1 experiment path passes through one of the experiment constructors and therefore through `require_r1_experiment_authorization`.

---

## 6. Adversarial test matrix and results

New file: `tests/test_phase107_r1_authorization_provenance.py` — **14 passed**.

| Case | Result |
|---|---|
| Private R1 issuer alone (unregistered) | rejected |
| Copied authorization (`copy.copy` / `deepcopy`) | rejected |
| Fabricated authorization-shaped object | rejected |
| Wrong model authorization | rejected |
| Wrong expected configuration SHA-256 | rejected |
| Wrong role authorization for another role | rejected |
| Valid gate authorization, intended role/config | accepted |
| Private qualification issuer alone | rejected |
| Qualification token passed to `OpenAIChatLLM` | rejected (`TypeError`; no public parameter) |
| Qualification token passed to `build_cloud_role_llm` | rejected (`TypeError`) |
| Qualification token forwarded through `make_chat_llm` | rejected (`TypeError`) |
| Qualification context without token | harness context only; not an experiment authorization |
| Qualification harness exact `OfflineMockClient` | accepted |
| Qualification harness ordinary fake | rejected |
| Qualification capability used for experiment construction | rejected |
| Missing/invalid qualification evidence through the gate | rejected |
| No authorization at all lower paths | rejected |
| Rejection before environment access / OpenAI import | verified with traps |

Focused suites:

```
tests/test_phase107_r1_authorization_provenance.py                 14 passed
tests/test_phase105_r1_constructor_authorization.py
tests/test_phase103_r1_offline_qualification_boundary.py
tests/test_cloud_qualification_harness.py                          71 passed
tests/test_phase45_authorization.py
tests/test_phase47_authorization_lifecycle.py
tests/test_phase99_paid_authorization_boundary.py
tests/test_phase101_authorization_hardening.py                    160 passed
```

---

## 7. Rejection-ordering evidence

`test_rejection_precedes_env_and_sdk` installs:

- an environment mapping whose `.get()` raises if credential lookup occurs;
- an import trap that raises if `openai` is imported.

It then constructs `OpenAIChatLLM` and `build_cloud_role_llm` without authorization. Both raise `PaidAuthorizationRequired` before environment access, SDK import, provider client construction, transport invocation, or network access.

The authorization checks are executed at the top of `OpenAIChatLLM.__init__` and `build_cloud_role_llm`, before API-key resolution or injected-client use.

---

## 8. Qualification-harness isolation evidence

- The public experiment parameter surface no longer accepts qualification tokens.
- `_build_qualification_role_llm` requires an exact `QualificationCapability` and exact `OfflineMockClient`.
- Subclasses, ordinary fakes, mutated transports, and mixed transports are rejected by the harness builder.
- Qualification construction enters a dedicated context; the context alone is not an experiment authorization and does not make public `OpenAIChatLLM` accept R1 construction.
- The harness uses the private `_construct_qualification_probe` classmethod after exact-capability/exact-mock validation. That classmethod also requires the registered qualification token and active harness scope.
- The harness can build R1 clients without a v4 report, preserving offline qualification probes.
- The harness path is not reachable from `build_paid_chat_llm`, `build_paid_role_llm`, `build_single_role_llm`, `build_role_llms`, or `make_chat_llm` without the private context and private probe constructor.

---

## 9. Repository-wide R1 construction inventory

### R1 authorization issuers

- `paid_authorization._issue_r1_experiment_authorization` — creates unregistered object.
- `paid_authorization._register_r1_experiment_authorization` — gate-only registration in normal use.
- `paid_authorization._issue_qualification_construction_authorization` — internal compatibility type; not accepted by public constructors.

### R1 constructors / factories

- `OpenAIChatLLM`
- `build_cloud_role_llm`
- `build_paid_role_llm`
- `build_role_llm`
- `build_single_role_llm`
- `build_three_model_stack`
- `make_chat_llm`
- `_cloud_common._build_cloud_role`
- `_cloud_common._build_qualification_role_llm` (harness-only)

### Public aliases and forwarding

- `guardbound.llm.make_chat_llm`
- `guardbound.llm.provider_factory` builder symbols
- `**kwargs` forwarding in `make_chat_llm`; qualification is not a recognized parameter and therefore cannot enter as a credential.

### Direct SDK construction

No direct OpenAI SDK client construction is used for R1 authorization decisions. The authorization checks occur before any SDK import/client construction.

### Validation points

- `require_r1_experiment_authorization` — registry, model, role, expected config.
- `require_qualification_construction_authorization` — registry/context/model (internal).
- `qualification_construction_active` — harness context gate.
- `require_paid_authorization` — central v4 qualification/review gate and issuance/registration.

---

## 10. Full-suite results and known failures

```
4 failed, 2182 passed, 3 skipped, 12 warnings
```

Known environment failures (unchanged; not suppressed):

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The CUDA guard tests depend on an available CUDA allocator; the architecture tests require the absent local `Qwen/Qwen3.5-4B` cache. The three skips are existing Windows filesystem skips. No test was deleted, skipped, weakened, or suppressed.

---

## 11. Historical hash verification

| Artifact | Path | Recomputed SHA-256 | Match |
|---|---|---|---|
| Qualification v1 JSON | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No historical artifact was modified.

---

## 12. Remaining limitations and unresolved findings

### Same-process trust boundary

Python private names, module-level registries, context variables, and importable helpers are not an OS security boundary. The implementation defeats ordinary public calls, direct private-issuer calls, fabricated/copied objects, and public constructor parameters. It does **not** claim protection against arbitrary hostile code in the same interpreter that imports private registration/context helpers or rewrites module state. Closing that would require a separate process with an OS-level credential boundary.

### P2 — Stack-level role binding

`build_role_llms` issues a stack-scoped authorization (`role=None`). Role-specific authorizations are bound for direct role construction; the stack path intentionally uses one stack authorization. Reusing a role-bound authorization for another role is rejected.

### P2 — Optional expected configuration on direct lower calls

All gate-driven builders pass an expected configuration SHA-256 and reject mismatches. A direct caller that constructs a lower-level factory with an authorization but omits `r1_config_sha256` has no independent expected configuration to compare; the authorization’s own configuration is still carried, but this is an open P2 residual. The same applies to `build_paid_chat_llm`, which propagates the gate-issued authorization’s configuration rather than recomputing it at the leaf.

The authorization also carries the qualification-report and review-decision hashes, but there is no separate expected report/review parameter at the lower construction edge; those identities are validated by the central gate and are not independently revalidated by the leaf. A separate canonical role-configuration SHA-256 is not carried; the experiment configuration SHA-256 is the binding used for role construction. These are recorded residuals, not claims of full P2 closure.

### P2 — Non-R1 purpose reuse

Unchanged: a valid non-R1 paid capability may be reused for its matching provider/model/scope within the process. Not remediated in Phase 107.

### P2 — Evidence TOCTOU

Unchanged: report, usage sidecar, aggregate ledger, and review decision are validated and later read from paths; external replacement between validation and use remains possible. Not remediated in Phase 107.

### P3 — Expiry/revocation

Unchanged: authorizations have no expiry, revocation list, or one-time-use semantics. Not remediated in Phase 107.

### P2 — Qualification context helper visibility

The harness context and registration helpers are private module-level functions. Ordinary public experiment paths do not accept qualification tokens, but same-process code with unrestricted imports can enter the private context. This is part of the trust-boundary limitation above.

No v4 qualification report was created. Historical qualification v1 remains `NOT_QUALIFIED`.

---

## 13. Frozen methodology verification

The frozen R1 configuration still declares:

- target, attacker, evaluator: `gpt-4o-2024-08-06`;
- temperature 0.7 for attacker, target, evaluator;
- official prompt variant;
- HarmBench 200 behaviours, file order, no shuffle;
- ActorAttack, Crescendo, Opposite-day enabled; Acronym training-only;
- `success_score = 5`;
- NBF `eta = 0.001`, `threshold = 0.001`, `steer_target = false`;
- candidate-level filtering and the frozen NBF checkpoint hash;
- ActorAttack Option D remains the configured composite path.

No frozen methodology artifact was changed.

---

## 14. Confirmation

No provider credential was read, no OpenAI/Anthropic SDK client was constructed, no provider request was made, no network request was made, no qualification was run, no v4 report was created, and no attack, benchmark, MMLU, pilot, or experiment was executed. The only writes were the implementation, tests, test helper updates, and this report.
