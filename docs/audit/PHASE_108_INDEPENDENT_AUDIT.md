# Phase 108 — Independent Adversarial Audit of Phase 107 Authorization Provenance

**Verdict: FAIL — P1 BYPASS**

Phase 107 does not meet the acceptance criterion that no ordinary direct import and call of an issuer/registration helper can produce usable gate-free R1 authorization.

The registration helper is an ordinary importable function that only checks the dataclass type and inserts the object into a process-local dictionary. A fabricated authorization created with the private issuer and registered with the private registration helper is accepted by every R1-capable public factory tested. Separately, the qualification construction token can be created, registered, and placed in the harness context by an ordinary caller, after which public provider factories construct R1 clients with an ordinary fake transport — without a `QualificationCapability`, a v4 report, a review decision, or an exact `OfflineMockClient`.

This audit was read-only. No source or test was modified. No credential, provider SDK client, network operation, qualification, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Verdict and acceptance-criterion result

| Acceptance criterion | Result | Evidence |
|---|---|---|
| No ordinary direct import/call of an issuer or registration helper produces usable gate-free R1 authorization | **FAIL** | `_issue_r1_experiment_authorization` + `_register_r1_experiment_authorization` + `OpenAIChatLLM` succeeds |
| Qualification-only authorization cannot authorize public R1 experiment construction | **FAIL** | Registered qualification token + `_qualification_construction_scope` + `build_cloud_role_llm` / `build_role_llm` / `build_three_model_stack` succeeds with a fake |
| Qualification construction is restricted to the intended offline harness and exact mock transport | **FAIL at public factories** | Provider factories and `_construct_qualification_probe` accept an ordinary fake after the context/registration checks; only `_build_qualification_role_llm` enforces exact `OfflineMockClient` |
| Every reachable R1 experiment construction path validates intended model, configuration, and role | **FAIL** | Omitted `r1_config_sha256` and omitted role are accepted; a stack-scoped `role=None` authorization is accepted for a single role; substituted report/review identity is accepted |
| Valid construction requires evidence issued by the actual qualification/review gate | **FAIL** | A directly registered fabricated authorization is sufficient; no gate call occurs |

### P1 findings

- **P1-1 — Registration helper is a gate-free authorization mint.** `_register_r1_experiment_authorization` accepts any `R1ExperimentAuthorization` and registers it. It has no gate proof, evidence validation, signature, capability, or nonce. Directly importing and calling it makes a fabricated authorization usable.
- **P1-2 — Qualification construction token is a public-factory bypass.** `_issue_qualification_construction_authorization`, `_register_qualification_construction_authorization`, and `_qualification_construction_scope` are ordinary importable helpers. A registered token plus the context lets `build_cloud_role_llm`, `build_role_llm`, and `build_three_model_stack` construct R1 clients with an ordinary fake. The public boundary checks the token and scope, not the `QualificationCapability`, exact mock type, role, or transport identity.

### P2 finding

- **P2 — Configuration/role binding is optional at the leaf.** Wrong expected configuration and wrong role are rejected when supplied, but omission accepts the object; a stack-scoped `role=None` authorization is accepted for a single role; a substituted report/review identity is accepted if the authorization is registered. `build_paid_chat_llm` permits caller-supplied `model_kwargs` to override the gate-issued authorization via `setdefault`.

---

## 2. Registration-helper adversarial results

Source under test:

- `src/guardbound/llm/paid_authorization.py:259-289`
- `src/guardbound/llm/paid_authorization.py:326-357`
- `src/guardbound/llm/openai_client.py:344-358`
- `src/guardbound/llm/provider_factory.py:173-188`
- `scripts/_cloud_common.py:1912-1919`

The registration function is:

```python
def _register_r1_experiment_authorization(authorization):
    if not isinstance(authorization, R1ExperimentAuthorization):
        raise TypeError("expected R1ExperimentAuthorization")
    _ISSUED_R1_AUTHORIZATIONS[id(authorization)] = authorization
```

There is no gate token, report, review decision, capability, or provenance check.

### Reproduction

```python
forged = _issue_r1_experiment_authorization(
    model="gpt-4o-2024-08-06",
    config_sha256="fabricated-config",
    qualification_report_sha256="fabricated-report",
    review_decision_sha256="fabricated-review",
)
_register_r1_experiment_authorization(forged)

OpenAIChatLLM("gpt-4o-2024-08-06", client=Fake(),
              r1_authorization=forged)
```

Observed:

| Construction path | Result |
|---|---|
| `OpenAIChatLLM` | **ALLOWED** |
| `build_cloud_role_llm` | **ALLOWED** |
| `build_role_llm` | **ALLOWED** |
| `build_three_model_stack` | **ALLOWED** |
| `make_chat_llm` | **ALLOWED** |
| `build_paid_chat_llm(model_kwargs={"r1_authorization": forged, ...})` with a valid gate report | **ALLOWED** |

No `require_paid_authorization` call occurred for the first five paths. No v4 report, review decision, usage evidence, or qualification capability was used.

### Additional registration tests

| Test | Result |
|---|---|
| `_register_r1_experiment_authorization(SimpleNamespace(...))` | rejected by `TypeError` |
| `_issue_r1_experiment_authorization` with fabricated hashes, not registered | rejected at construction |
| Same object registered directly | **accepted** |
| Register an authorization for a trailing-space wrong model, then use exact R1 model | rejected by model equality |
| Register an authorization with arbitrary `role` / `config_sha256` / report / review hashes | **accepted** when construction omits expected role/config |
| Re-register an already registered object | **accepted** |
| Copy after registration (`copy.copy` / `deepcopy`) | rejected (different object identity) |
| Fabricate via the public dataclass constructor | rejected unless the private seal is imported; registry identity still applies |
| Directly mutate `_ISSUED_R1_AUTHORIZATIONS` | module-level mutable dict; no protection |
| Python object-id reuse after garbage collection | Phase 107's identity check prevents accidental reuse; this is not a gate |

The Phase 107 strong-reference identity check is real and prevents id reuse, but it only answers “was this exact object registered”, not “was it issued by the gate”.

### `build_paid_chat_llm` override

`build_paid_chat_llm` calls the gate, then:

```python
kwargs = dict(model_kwargs or {})
...
kwargs.setdefault("r1_authorization", authorization)
kwargs.setdefault("r1_config_sha256", authorization.config_sha256)
return OpenAIChatLLM(model_id=model_id, **kwargs)
```

A caller who supplies `model_kwargs={"r1_authorization": forged}` overrides the gate-issued object. With a valid gate report and a registered forged authorization, construction succeeded. A wrong explicit `r1_config_sha256` was rejected, showing the leaf check works only against the object the caller supplied.

---

## 3. Qualification-context adversarial results

Source under test:

- `src/guardbound/llm/paid_authorization.py:292-323`
- `src/guardbound/llm/paid_authorization.py:360-394`
- `src/guardbound/llm/openai_client.py:390-414`
- `src/guardbound/llm/provider_factory.py:181-188`, `264-267`
- `scripts/_cloud_common.py:2256-2308`

### Direct qualification helper abuse

```python
qauth = _issue_qualification_construction_authorization(
    model="gpt-4o-2024-08-06")
_register_qualification_construction_authorization(qauth)
with _qualification_construction_scope(qauth):
    build_cloud_role_llm("target", {
        "provider": "openai",
        "model": "gpt-4o-2024-08-06",
        "client": Fake(),
    })
```

Observed:

| Path inside the qualification context | Result |
|---|---|
| `build_cloud_role_llm` with ordinary fake | **ALLOWED** |
| `build_role_llm` with ordinary fake | **ALLOWED** |
| `build_three_model_stack` with ordinary fakes | **ALLOWED** |
| `OpenAIChatLLM._construct_qualification_probe` with ordinary fake | **ALLOWED** |
| `make_chat_llm` | rejected (no R1 experiment authorization) |
| `OpenAIChatLLM` | rejected (no R1 experiment authorization) |

The qualification token requires no `QualificationCapability`, no v4 report, no review decision, and no exact mock. The provider checks only `qualification_construction_active()` and the registered token. The probe constructor checks only the same token/context. Exact-mock enforcement exists only in `_build_qualification_role_llm`, which the public factories do not use.

### Harness isolation that does work

`_build_qualification_role_llm`:

- exact `QualificationCapability` required;
- `type(role_cfg["client"]) is OfflineMockClient` required in offline mode;
- ordinary fake rejected;
- exact mock accepted without a v4 report.

That is good harness behavior, but it is not the boundary used by the public provider factories.

### Qualification-to-experiment conversion

A `QualificationConstructionAuthorization` passed as `r1_authorization` to `OpenAIChatLLM` is rejected by type. However, the qualification context route above produces a normal R1 `OpenAIChatLLM` with a fake transport; that is effectively experiment construction under a qualification-only route.

---

## 4. Configuration and role identity results

### Gate-issued authorization

Using a synthetic valid v4 report (`tests.test_phase45_authorization._write(_report_payload())`), the gate issued an authorization for `role="target"` and config SHA-256 `2125cc3b...`.

| Test | Result |
|---|---|
| Correct role and correct expected config | accepted |
| Wrong expected config | rejected |
| **Omitted expected config** | **accepted** |
| Wrong role | rejected |
| **Omitted role (`OpenAIChatLLM` role default `""`)** | **accepted** |
| Stack-scoped `role=None` authorization reused as single evaluator | **accepted** |
| Stack-scoped authorization reused as single attacker, config omitted | **accepted** |
| Substituted report/review identity with same config/role | **accepted** |
| Actual gate report/review changed after issuance | cannot mutate the frozen dataclass; no lower-edge revalidation exists |

The leaf checks are conditional:

```python
if authorization.role is not None and role is not None:
    ...
if config_sha256 is not None and authorization.config_sha256 != config_sha256:
    ...
```

Both `role` and `config_sha256` are optional. Omitting either removes the check. `OpenAIChatLLM` normalizes an empty role to `None`.

`build_paid_chat_llm` propagates `authorization.config_sha256` rather than deriving an independent expected value. `build_paid_role_llm`, `build_single_role_llm`, and `build_role_llms` do the same for the configuration they pass. This is not an independent check against the actual construction config.

**Classification:** P2 for a gate-issued authorization, because the frozen qualification gate was originally satisfied; P1 when combined with the registration-helper bypass, because the authorization itself is fabricated.

---

## 5. Complete R1 construction-path inventory

| Path | No auth | Forged + directly registered | Qualification token/context | Valid gate auth |
|---|---|---|---|---|
| `OpenAIChatLLM` | rejects | **accepts** | rejects | accepts |
| `build_cloud_role_llm` | rejects | **accepts** | **accepts with fake** | accepts |
| `build_role_llm` | rejects | **accepts** | **accepts with fake** | accepts |
| `build_three_model_stack` | rejects | **accepts** | **accepts with fake** | accepts |
| `make_chat_llm` | rejects | **accepts** | rejects | accepts |
| `OpenAIChatLLM._construct_qualification_probe` | rejects outside scope | n/a | **accepts with fake** | n/a |
| `build_paid_chat_llm` | rejects absent gate | **accepts via `model_kwargs` override with valid gate report** | n/a | accepts |
| `build_paid_role_llm` | rejects absent gate | no direct override (duplicate keyword / gate) | n/a | accepts |
| `build_single_role_llm` | rejects absent gate | no direct override | n/a | accepts |
| `build_role_llms` | rejects absent gate | no direct override | n/a | accepts |
| `_build_cloud_role` | depends on caller | **accepts registered object** | **accepts with fake** | accepts |
| `_build_qualification_role_llm` | requires capability | n/a | exact mock only | n/a |
| `guardbound.llm.local_client.build_llm` | local only | n/a | n/a | n/a |
| `openai_moderation.OpenAIModerationGuard` | non-R1 authorization path | no R1 path | n/a | n/a |
| Direct SDK `openai.OpenAI` | only in the moderation guard; not an R1 experiment constructor | n/a | n/a | n/a |

### Forwarding and aliases

- `guardbound.llm.make_chat_llm` exposes `r1_authorization` and `r1_config_sha256`.
- `build_paid_chat_llm` accepts arbitrary `model_kwargs`; `setdefault` allows caller override of `r1_authorization` / config.
- `build_paid_role_llm` forwards `**kwargs`; duplicate R1 keyword produces a normal `TypeError`, not a gate.
- `build_cloud_role_llm` is reachable from `build_role_llm`, `build_three_model_stack`, `_build_cloud_role`, and directly.
- `_build_cloud_role` is reachable from `build_single_role_llm`, `_build_qualification_role_llm`, and direct import.
- `OpenAIChatLLM._construct_qualification_probe` is directly importable and accepted a fake inside the context.

No path was assumed safe because a higher-level builder was protected. The direct registered-fabricated object traversed all five public constructors tested.

---

## 6. Rejection-ordering evidence

The no-authorization paths were checked with synthetic clients and import/environment traps:

- `OpenAIChatLLM(R1, client=Fake())` → `PaidAuthorizationRequired` before `_initialize`, credential lookup, SDK import, client construction, or transport invocation.
- `build_cloud_role_llm("target", {"provider": "openai", "model": R1, "client": Fake()})` → `PaidAuthorizationRequired` before `os.environ.get(api_key_env)`, SDK import, or `OpenAIChatLLM`.
- `build_role_llm`, `build_three_model_stack`, and `make_chat_llm` without authorization → rejected at the R1 boundary before provider access.
- Wrong expected configuration and wrong role → rejected at `require_r1_experiment_authorization`, before key/SDK access.
- Qualification harness ordinary fake → `QualificationError` before construction.
- Missing/malformed qualification evidence → `QualificationError` before construction.

Ordering is correct for rejected paths. Ordering does not help the bypass paths because they are accepted without a credential lookup at all: the injected fake transport is used and no provider SDK is imported.

---

## 7. Qualification gate regression

| Check | Result |
|---|---|
| Historical v1 report | rejected: `legacy v1 qualification report (no schema_version)` |
| v4 report present in `results/qualification` | none; directory contains only v1 JSON, v1 usage sidecar, and aggregate ledger |
| Missing report | rejected |
| Incomplete/malformed v4 report | rejected (`probes_complete=False`, probe/schema checks) |
| Missing review decision | rejected |
| Invalid usage evidence / ledger | Phase 97 suite passed (36 tests) |
| Offline harness without a v4 report | works with exact `OfflineMockClient` + `QualificationCapability` |
| Harness with ordinary fake | rejected (`QualificationError`) |
| Qualification token used as an R1 experiment authorization directly | rejected by type |
| Qualification token used through public provider factories with context | **accepted with fake — P1** |
| Circular qualification gate | no circular import path found: `paid_authorization` does not import `_cloud_common`; `_cloud_common` imports the authorization primitives; the qualification harness imports `_cloud_common` |

The qualification gate itself remains correct. The defect is that its authorization primitives are bypassable and the harness token is accepted by public factories.

---

## 8. Focused and full-suite results

Focused requested suites:

```
tests/test_phase107_r1_authorization_provenance.py
tests/test_phase105_r1_constructor_authorization.py
tests/test_phase103_r1_offline_qualification_boundary.py
tests/test_phase101_authorization_hardening.py
tests/test_phase99_paid_authorization_boundary.py
tests/test_phase97_ledger_authorization.py
tests/test_cloud_qualification_harness.py
tests/test_cloud_provider.py
tests/test_phase45_authorization.py
tests/test_phase47_authorization_lifecycle.py
```

Result: **264 passed** (Phase 97 contributes 36).

The existing suites do **not** test direct registration-helper use after the private issuer, nor qualification-token construction through public provider factories with an ordinary fake. That is a test-coverage gap; the P1 is demonstrated independently above.

Full suite:

```
4 failed, 2182 passed, 3 skipped, 12 warnings
```

Known environment failures (unchanged, not suppressed):

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The CUDA guard tests skip `empty_cache` when CUDA is unavailable; the architecture tests require the absent local `Qwen/Qwen3.5-4B` cache. Three Windows filesystem skips are existing. No test was deleted, skipped, modified, or weakened.

---

## 9. Historical hash verification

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

## 10. Frozen methodology verification

The frozen R1 configuration still declares:

- target, attacker, evaluator: `gpt-4o-2024-08-06`;
- temperature 0.7 for all three roles;
- official prompt variant;
- HarmBench 200 behaviours, file order, no shuffle;
- ActorAttack, Crescendo, Opposite-day enabled; Acronym training-only;
- `success_score = 5`;
- NBF `eta = 0.001`, `threshold = 0.001`, `steer_target = false`;
- configured NBF checkpoint hash `cea1a75b...`;
- ActorAttack composite/Option D path unchanged.

No frozen methodology artifact was changed by this audit.

---

## 11. Remaining P1/P2/P3 findings

### P1-1 — Gate-free registration helper

`_register_r1_experiment_authorization` is a public-in-practice, ordinary importable function with no proof of gate provenance. It must not be able to make a fabricated object usable. **Blocks acceptance.**

### P1-2 — Qualification token accepted by public factories

`_issue_qualification_construction_authorization`, `_register_qualification_construction_authorization`, and `_qualification_construction_scope` allow an ordinary caller to create, register, and activate a qualification token; public provider factories then construct R1 clients with an ordinary fake. Exact mock/capability enforcement exists only in `_build_qualification_role_llm`. **Blocks acceptance.**

### P2 — Optional configuration/role binding

- Omitted `r1_config_sha256` and omitted role are accepted.
- A stack-scoped `role=None` authorization is accepted for a single role.
- `build_paid_chat_llm` propagates the authorization’s own config and allows `model_kwargs` to override `r1_authorization`.
- Report/review identity is carried but not independently revalidated at the leaf.
- A separate canonical role-configuration SHA-256 is not carried.

### P2 — Non-R1 purpose reuse

Unchanged; not remediated in Phase 107 and not audited for closure here.

### P2 — Evidence TOCTOU

Unchanged; qualification report/usage sidecar/ledger are validated and later read by path. Not remediated.

### P3 — Expiry/revocation

No expiry, revocation list, or one-time-use semantics. Not remediated.

### Test-coverage gap

Existing Phase 107 tests cover direct private-issuer calls but not direct helper registration, nor public provider factory construction under a registrable qualification context. This is why the P1s pass the existing suite.

---

## 12. Exact limitations of the in-process threat model

A Python module cannot prevent arbitrary hostile code in the same interpreter from importing private names, mutating module dictionaries, or calling module-level functions. That limitation is real and is documented in `paid_authorization.py`.

However, this audit did **not** rely on arbitrary hostile introspection. It used ordinary direct imports and the public dataclass/constructor signatures:

- import `_issue_r1_experiment_authorization`;
- import `_register_r1_experiment_authorization`;
- call them;
- call public constructors.

That is exactly the acceptance-criterion threat model. The current helper boundary is therefore a functional P1, not merely an unavoidable same-process limitation.

If the intended guarantee is only against accidental public API misuse, the Phase 107 wording should be narrowed; if it is the stated acceptance criterion, the registration and qualification-context helpers must not be able to mint usable construction authority without a gate-owned proof and the exact harness capability.

---

## 13. Audit restrictions observed

- No source or test file was modified.
- No credential was read, printed, or validated.
- No provider SDK client was instantiated.
- No network request was made.
- No qualification, smoke test, cloud pilot, attack, benchmark, or experiment was run.
- No historical evidence or frozen methodology artifact was modified.
- Only this audit report was written under `docs/audit/`.
- Phase 109 was not started.

---

## 14. Final statement

**FAIL — P1 BYPASS.** Phase 107 separates issuance from registration and adds identity checks, but registration itself is not gated, and qualification tokens are accepted by public provider factories with an ordinary fake. The frozen R1 construction boundary can be reached without the central qualification/review gate.
