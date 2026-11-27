# Phase 106 — Independent Adversarial Audit of Phase 105 R1 Constructor Authorization

**Date:** 2026-11-19  
**Mode:** Strictly offline, read-only independent audit  
**Verdict:** `FAIL — NEW AUTHORIZATION DEFECT`

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No network or
> provider/API request was made. No qualification, smoke test, cloud pilot,
> attack, provider-backed benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive verdict

Phase 105 successfully closes the Phase 104 no-authorization lower-level
bypass. `OpenAIChatLLM`, `build_cloud_role_llm`, `build_role_llm`,
`build_three_model_stack`, and `make_chat_llm` reject without a sealed R1
authorization, even under `_authorized`.

However, the audit found two new **P1 authorization defects** in the Phase 105
authorization mechanism:

1. **The private R1 issuer is importable and callable without the qualification
   gate.** A caller can call `_issue_r1_experiment_authorization` directly with
   arbitrary model/config/report hashes. The resulting object is accepted by
   `OpenAIChatLLM` and the lower-level factories.
2. **`QualificationConstructionAuthorization` is not restricted at the
   constructor boundary.** A caller can call
   `_issue_qualification_construction_authorization` directly without a
   `QualificationCapability`, then pass the result to `OpenAIChatLLM` or
   `build_cloud_role_llm`, or to `make_chat_llm` through `**kwargs`. An ordinary
   fake transport is accepted; no exact mock, role, or qualification-harness
   context is enforced there.

In addition, a valid gate-issued authorization carries a configuration hash but
lower-level factories do not compare it at use. A valid authorization can be
reused for another R1 role/config with the same model.

The Phase 104 no-auth bypass is closed; the authorization object is not yet a
gate-only capability. The final verdict is **FAIL — NEW AUTHORIZATION DEFECT**.

---

## 2. Scope and limitations

Audited:

- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/openai_client.py`
- `src/guardbound/llm/provider_factory.py`
- `src/guardbound/llm/__init__.py`
- `scripts/_cloud_common.py`
- cloud qualification, pilot, and experiment entry points
- direct builders and aliases

Limitations:

- All transports were synthetic fakes.
- No real provider SDK call, credential, network request, or experiment.
- The Python in-process trust boundary is explicit: arbitrary hostile code can
  import private names. This audit tests whether **ordinary direct imports and
  public constructor parameters** can bypass the gate; it does not claim an
  OS-level security boundary.
- The full suite retains the four known environment failures.

---

## 3. Phase 104 P1 root-cause closure assessment

Phase 104 found lower-level R1 construction under `_authorized` with no
qualification. Phase 105 now requires an authorization object at the actual
constructor and factories.

Independent result:

| Scenario | Result |
|---|---|
| `OpenAIChatLLM` R1, no auth | rejected |
| `OpenAIChatLLM` R1, `_authorized` only | rejected |
| `build_cloud_role_llm` R1, no auth | rejected |
| `build_role_llm` R1, no auth | rejected |
| `build_three_model_stack` R1, no auth | rejected |
| `make_chat_llm` R1, no auth | rejected |
| `build_paid_chat_llm` R1, missing report | rejected before auth issuance |
| `build_paid_role_llm` R1, missing report | rejected |
| `build_single_role_llm` R1, missing report | rejected |
| `build_role_llms` R1, missing report | rejected |

The Phase 104 no-auth bypass is **closed**. `_authorized` no longer influences
R1 construction.

---

## 4. R1 authorization design verification — P1 defects

### 4.1 Direct private issuer

`_issue_r1_experiment_authorization` is defined in
`paid_authorization.py` and is importable by an ordinary caller. It accepts
caller-supplied model, config hash, report hash, and review hash. It does not
call the qualification gate, read a report, or check a review decision.

Independent probe:

```text
forged = _issue_r1_experiment_authorization(
    model="gpt-4o-2024-08-06",
    config_sha256="forged-config",
    qualification_report_sha256="forged-report",
    review_decision_sha256=None,
)
OpenAIChatLLM(R1, client=FakeClient(), r1_authorization=forged)
```

Result: **accepted**. No qualification/review validation occurred.

The `R1ExperimentAuthorization` seal is a private module object, but the
issuer and seal are importable. This is an issuance bypass, not merely a
construction-scope flag.

### 4.2 Qualification construction authorization

`_issue_qualification_construction_authorization` does not require a
`QualificationCapability`. A direct caller can construct an R1
`QualificationConstructionAuthorization`, then:

```text
OpenAIChatLLM(R1, client=FakeClient(),
              qualification_authorization=qual_auth)
build_cloud_role_llm("target", role_cfg,
                     qualification_authorization=qual_auth)
make_chat_llm("openai", R1, client=FakeClient(),
              qualification_authorization=qual_auth)
```

All three were **accepted**. The constructor/factory does not require:
- a qualification harness context;
- a `QualificationCapability`;
- the intended exact `OfflineMockClient`;
- the qualification role/probe identity.

An ordinary `FakeClient` was accepted. This is an alternate R1 construction
route without experiment qualification.

### 4.3 Seal and fabricated/copied objects

- `R1ExperimentAuthorization` type checks and model checks work for normal
  fabricated objects.
- The private seal and issuer are importable; a locally minted authorization
  passes the seal check.
- A copied valid authorization is accepted as a bearer object; no attempt is
  made to bind it to a role or one construction.
- `QualificationCapability` itself is not accepted by experiment builders, but
  the separate qualification construction authorization is.

### 4.4 `_authorized` / `_ACTIVE`

`_authorized` and `_ACTIVE` remain importable scope machinery. They no longer
satisfy R1 construction, which is correct. They are not the bypass path; the
private issuer/seal and qualification construction authorization are.

---

## 5. Direct-construction adversarial matrix

| Entry point | No auth | `_authorized` | Fabricated | Private-issuer forged | Wrong model | Qual capability | Non-R1 cap | Qual construction auth | Valid gate auth |
|---|---|---|---|---|---|---|---|---|---|
| `OpenAIChatLLM` | reject | reject | reject | **accept** | reject | reject | reject | **accept** | accept |
| `build_cloud_role_llm` | reject | reject | reject | **accept** | reject | reject | reject | **accept** | accept |
| `build_role_llm` | reject | reject | reject | **accept** | reject | reject | reject | reject/no parameter | accept |
| `build_three_model_stack` | reject | reject | reject | **accept** | reject | reject | reject | reject/no parameter | accept |
| `make_chat_llm` | reject | reject | reject | **accept** | reject | reject | reject | **accept via kwargs** | accept |
| `build_paid_chat_llm` | reject | n/a | reject | gate rejects missing report | reject | reject | reject | reject | accept with report |
| `build_paid_role_llm` | reject | n/a | reject | gate rejects missing report | reject | reject | reject | reject | accept with report |
| `build_single_role_llm` | reject | n/a | reject | gate rejects missing report | reject | reject | reject | reject | accept with report |
| `build_role_llms` | reject | n/a | reject | gate rejects missing report | reject | reject | reject | reject | accept with report |

The table distinguishes the Phase 104 no-auth property (fixed) from the
Phase 105 issuer/qualification-authorization properties (not fixed).

---

## 6. Qualification harness isolation

Verified:

- `_build_qualification_role_llm` can construct offline qualification clients
  without an existing v4 report.
- Offline capability requires exact `type(client) is OfflineMockClient`; ordinary
  fakes and subclasses reject in that path.
- `QualificationCapability` is not accepted by `build_role_llms`.
- A qualification construction authorization is not an
  `R1ExperimentAuthorization`.
- The experiment gate still requires a v4 report and review decision.
- No circular qualification requirement was introduced.
- Qualification tests pass.

Failure: the qualification construction authorization can be minted without a
qualification capability and accepted directly by the public constructor and
lower-level provider factory. The **issuer** and **constructor boundary** do not
enforce the harness-only restriction.

---

## 7. Configuration and identity binding

A valid gate-issued authorization carried config SHA-256
`2125cc3b...` (the R1 configuration) and was accepted when used to construct a
different R1 role (`evaluator`) with a separate role config.

The constructors check:
- authorization type;
- exact model.

They do not check:
- expected configuration SHA-256;
- role identity;
- experiment/run identity;
- report identity at use;
- review identity at use.

Therefore a valid authorization can be reused across R1 roles/configs with the
same model. This is a **P2 configuration/identity-binding weakness**, not the
P1 no-auth bypass.

---

## 8. Qualification gate regression

- Qualification v1 remains ineligible.
- No v4 report was created or assumed.
- Missing/incomplete/malformed/mismatched reports reject.
- Missing review decision rejects.
- Invalid usage evidence rejects.
- Non-R1 capability and `QualificationCapability` do not authorize R1
  experiments.
- Offline qualification runs separately and does not require the report it
  produces.
- Qualification harness tests pass.

---

## 9. Repository-wide construction inventory

| Entry point | R1 capable | Auth enforced internally | Qualification auth accepted | Direct bypass possible | Evidence |
|---|---|---|---|---|---|
| `OpenAIChatLLM` | yes | sealed type/model | **yes** | **yes via forged/qual auth** | probes |
| `build_cloud_role_llm` | yes | sealed type/model | **yes** | **yes via forged/qual auth** | probes |
| `build_role_llm` | yes | sealed experiment auth | no | no with valid type | probes |
| `build_three_model_stack` | yes | sealed experiment auth | no | no with valid type | probes |
| `make_chat_llm` | yes | sealed experiment auth | **yes via kwargs** | **yes via qual kwargs** | probes |
| `build_paid_chat_llm` | yes | gate + sealed auth | no | no without gate | tests |
| `build_paid_role_llm` | yes | gate + sealed auth | no | no without gate | tests |
| `build_single_role_llm` | yes | gate + sealed auth | no | no without gate | tests |
| `build_role_llms` | yes | gate + sealed auth | no | no without gate | tests |
| `_build_qualification_role_llm` | R1 harness | qualification cap + exact mock | harness only | direct private issuer possible | inspection/probes |
| `_authorized` | no | scope only | n/a | no longer R1 auth | probes |
| direct OpenAI SDK | yes | none in repository wrapper | n/a | outside repository API | inspection |

No direct OpenAI SDK construction exists in the repository apart from the
wrapped client. The remaining bypass is through the authorization API itself.

---

## 10. Credential / SDK / transport ordering

For rejected no-authorization calls:

- no API key read;
- no `openai` SDK import;
- no provider client construction;
- no transport invocation;
- no network.

Verified with environment and import traps in the Phase 105 suite and Phase 106
probes. For forged/qualification-authorization accepted calls, no provider was
called because fake transports were supplied; the construction path is the same
one a real client/key would use.

---

## 11. P2/P3 reassessment

### P2 purpose reuse

Still valid. Generic non-R1 builders accept a caller-supplied matching
`non_r1_purpose`; a capability holder can reuse the purpose across operation
labels. Script call sites use fixed literals, but the public generic API lacks
an authenticated operation identity.

### P2-3 evidence TOCTOU

Still valid. No evidence storage or locking was changed:
- report locks remain sidecar/cooperative;
- sidecar and ledger reads remain path-based;
- external `os.replace` can replace a report while its lock is held;
- atomic writes prevent truncation, not replacement.

### P3 configuration binding

The Phase 105 P3 limitation is concrete: a valid authorization can be reused
for a different role/config with the same model. Classify as **P2**, not merely
P3, because it weakens experiment identity binding. It does not bypass
qualification entirely.

### P3 capability lifetime

Authorization and capability objects remain process-lifetime without expiry or
revocation.

---

## 12. Focused and full-suite results

Focused:

```text
python -m pytest tests/test_phase105_r1_constructor_authorization.py \
                 tests/test_phase103_r1_offline_qualification_boundary.py \
                 tests/test_phase101_authorization_hardening.py \
                 tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_phase97_ledger_authorization.py \
                 tests/test_cloud_qualification_harness.py \
                 tests/test_cloud_provider.py \
                 tests/test_cloud_research_integration.py -q -rs
235 passed
```

```text
python -m pytest tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase22_paper_fidelity.py \
                 tests/test_phase29_alignment.py \
                 tests/test_phase30_retry_provenance.py \
                 tests/test_phase31_retry_semantics.py \
                 tests/test_phase8_architecture.py::TestProviderIsolation -q -rs
204 passed
```

Full:

```text
python -m pytest -q
4 failed, 2168 passed, 3 skipped, 12 warnings
```

Known environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are existing Windows filesystem skips. No test was modified,
suppressed, or deleted.

---

## 13. Historical hash verification

| Artifact | SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. Historical artifacts were not modified.

---

## 14. Frozen R1 methodology

Verified unchanged:

- target, attacker, evaluator `gpt-4o-2024-08-06`;
- 200 HarmBench behaviours;
- ActorAttack, Crescendo, Opposite-day main attacks;
- Acronym training-only;
- temperatures `0.7`;
- official prompt variant and baseline attacker condition;
- frozen NBF checkpoint and SHA-256;
- `eta=0.001`, candidate-level filtering, `steer_target=false`;
- ActorAttack Option D;
- qualification v4 and review requirements.

---

## 15. Findings

| ID | Severity | Finding | Evidence | Impact | Recommended action |
|---|---|---|---|---|---|
| P1-1 | **P1** | Private R1 issuer can mint gate-free authorizations | `_issue_r1_experiment_authorization` importable/callable; forged config/report accepted by `OpenAIChatLLM` | R1 construction without qualification/review | Make issuance impossible from ordinary callers; use non-exported gate-owned token or OS/process boundary |
| P1-2 | **P1** | Qualification construction authorization can be minted without a capability and used at public constructor/factory | `_issue_qualification_construction_authorization` no cap; accepted by `OpenAIChatLLM`, `build_cloud_role_llm`, `make_chat_llm` with fake | Alternate R1 construction route without experiment authorization | Require harness capability + exact mock + role at constructor; separate internal builder; never accept qual auth in public constructors |
| P2-1 | P2 | Configuration/role identity is not checked at use | Valid gate auth reused for different R1 role/config accepted | Cross-config/role reuse of authorization | Bind and check config/role at every construction boundary |
| P2-2 | P2 | Generic non-R1 purpose reuse remains | Generic builders accept matching caller purpose | Cross-operation purpose reuse | Bind capabilities to operation identity |
| P2-3 | P2 | Evidence TOCTOU remains | No evidence changes | Local writer can replace evidence between validation/use | Separate evidence-integrity phase |
| P3-1 | P3 | No authorization expiry/revocation | Process-lifetime objects | Reuse for process lifetime | Add expiry/revocation if needed |
| P3-2 | P3 | Full-suite environment failures | Two CUDA, two missing Qwen cache | Baseline, not authorization | Keep documented |

No P0 was found. The two P1 findings are sufficient for a blocking verdict.

---

## 16. Safety and authorization statement

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call and no network or
provider/API request was made. No qualification, provider smoke test, cloud
pilot, attack, provider-backed benchmark, experiment, or Deliverable 1 run
occurred. No historical qualifier artifact, usage sidecar, aggregate ledger,
frozen R1 configuration, HarmBench data, NBF checkpoint, or methodology artifact
was modified.

Phase 106 stops after this report. Phase 107 was not started.
