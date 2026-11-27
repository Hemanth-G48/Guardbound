# Phase 105 — Enforce Qualification Authorization at Every R1 Construction Boundary

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing  
**Verdict:** `COMPLETE — PHASE 102 P1 REMEDIATED`

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No network or
> provider/API request was made. No qualification, provider smoke test, pilot,
> attack, provider-backed benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive summary

Phase 105 closes the Phase 104 lower-level R1 qualification bypass.

A new sealed `R1ExperimentAuthorization` is issued only after the central
qualification report and review gate succeeds. It is bound to the R1 model and
the report/configuration identity and is required at the actual
`OpenAIChatLLM` construction boundary and all lower-level factory boundaries.

`_authorized` alone no longer authorizes R1 construction. Direct callers can no
longer use an importable scope flag, a fake transport, a capability
substitution, or a model name to construct an R1 client.

Offline qualification remains possible through a distinct sealed
`QualificationConstructionAuthorization` issued only by the qualification
harness. It is not accepted by experiment-role builders.

The full suite is **2168 passed, 4 failed, 3 skipped, 12 warnings**. The four
failures are the known CUDA/missing-Qwen-cache environment failures.

---

## 2. Root cause

Phase 104 showed that `OpenAIChatLLM`, `build_cloud_role_llm`,
`build_role_llm`, `build_three_model_stack`, and `make_chat_llm` accepted R1
construction under `_authorized("gpt-4o-2024-08-06")` without a qualification
report. `_authorized` is an importable `ContextVar` scope flag, not proof of
qualification. The central builders rejected, but direct lower-level callers
could bypass them.

---

## 3. Files changed

| File | Change |
|---|---|
| `src/guardbound/llm/paid_authorization.py` | Added sealed `R1ExperimentAuthorization` and `QualificationConstructionAuthorization`, concrete validators, and private issuers |
| `src/guardbound/llm/openai_client.py` | R1 construction requires an experiment or qualification-harness authorization; `_authorized` alone rejects |
| `src/guardbound/llm/provider_factory.py` | R1 factories require authorization; experiment and qualification authorization paths are distinct |
| `src/guardbound/llm/__init__.py` | `make_chat_llm` accepts and forwards R1 experiment authorization |
| `scripts/_cloud_common.py` | Gate issues R1 authorization after report/review; all central builders and role stacks forward it; qualification harness issues its separate authorization |
| `tests/phase105_support.py` | Test-only synthetic sealed R1 authorizations for legacy payload/retry tests |
| `tests/test_phase105_r1_constructor_authorization.py` | New 19-test direct/lower-level authorization suite |
| Existing R1 tests | Updated to supply explicit synthetic authorization rather than relying on `_authorized` |

No historical evidence, frozen configuration, HarmBench data, NBF checkpoint,
or methodology artifact was modified.

---

## 4. Authorization design and trust boundary

### Experiment authorization

`R1ExperimentAuthorization` is a frozen sealed object containing:

- exact R1 model;
- configuration SHA-256;
- qualification report SHA-256;
- optional review decision SHA-256;
- private seal.

It is issued by `_issue_r1_experiment_authorization` only from
`require_paid_authorization` after:

1. the source/config identity is verified;
2. the v4 qualification report is accepted;
3. the report's usage evidence and aggregate-ledger row are validated;
4. the review decision is checked when triggered.

`require_r1_experiment_authorization` rejects any non-instance, wrong model, or
unsealed object before key lookup or client construction.

### Qualification construction authorization

`QualificationConstructionAuthorization` is a distinct sealed object issued
only by `_build_qualification_role_llm` after checking the qualification
harness's `QualificationCapability`. It is accepted only by the
qualification-harness construction path and the low-level client constructor it
reaches. It is not accepted by `build_role_llms`, `build_paid_chat_llm`,
`build_paid_role_llm`, `build_single_role_llm`, `build_role_llm`,
`build_three_model_stack`, or `make_chat_llm` as an experiment authorization.

### Trust boundary

Python in-process security is limited. Arbitrary code can import private
issuers or mutate objects. This implementation prevents accidental/direct
construction through the normal public APIs and removes the previously
demonstrated lower-level path. It does not claim protection against arbitrary
hostile in-process code.

---

## 5. Secured construction matrix

| Entry point | R1 behavior |
|---|---|
| `OpenAIChatLLM` | Requires sealed experiment or qualification-harness authorization; `_authorized` alone rejects |
| `build_cloud_role_llm` | Requires one of the two sealed authorizations; non-R1 capability rejected |
| `build_role_llm` | Requires experiment authorization at the cloud boundary |
| `build_three_model_stack` | Requires experiment authorization for R1 roles |
| `make_chat_llm` | Forwards R1 experiment authorization to constructor |
| `build_paid_chat_llm` | Gate issues and forwards experiment authorization |
| `build_paid_role_llm` | Gate issues and forwards experiment authorization |
| `build_single_role_llm` | Gate issues and forwards experiment authorization |
| `build_role_llms` | Gate issues one authorization and forwards it to the stack |
| `_build_qualification_role_llm` | Uses distinct qualification construction authorization |
| `_authorized` | Scope flag only; no R1 construction authorization |

### Direct lower-level probes

With `_authorized(R1)` alone:

- `OpenAIChatLLM`: rejected.
- `build_cloud_role_llm`: rejected.
- `build_role_llm`: rejected.
- `build_three_model_stack`: rejected.
- `make_chat_llm`: rejected.

With a valid gate-issued `R1ExperimentAuthorization`, all intended paths
construct with fake transports.

The gated builders (`build_paid_chat_llm`, `build_paid_role_llm`,
`build_single_role_llm`, `build_role_llms`) continue to reject missing reports
before authorization issuance.

---

## 6. Qualification harness separation

- `_build_qualification_role_llm` still runs before a v4 report exists.
- Offline qualification requires exact `OfflineMockClient`; ordinary fakes and
  subclasses reject.
- A `QualificationCapability` is not accepted by experiment builders.
- A qualification construction authorization is not an
  `R1ExperimentAuthorization`.
- The experiment gate still requires a qualified v4 report and review decision.
- No circular qualification requirement was introduced.
- Existing qualification harness tests pass, including non-R1 offline
  qualification through the existing non-R1 capability path.

---

## 7. Adversarial tests

`tests/test_phase105_r1_constructor_authorization.py`: **19 passed**.

- Direct R1 without authorization rejects.
- R1 under `_authorized` alone rejects.
- Every lower-level factory rejects without authorization.
- Fabricated authorization rejects.
- Wrong model authorization rejects.
- Missing, incomplete, malformed, mismatched-model, mismatched-config,
  incomplete-usage, and missing-review evidence does not issue authorization.
- `QualificationCapability` is not experiment authorization.
- `NonR1PaidCapability` is not R1 authorization.
- Qualification construction authorization is a distinct type.
- Exact mock, mutated exact mock, subclass, ordinary fake all require
  authorization.
- Mixed stack without authorization rejects.
- Rejection precedes environment lookup and SDK import.
- Valid gate-issued authorization permits intended fake-transport construction
  through the direct and lower-level paths.

Phase 103 boundary suite remains green: **16 passed**.

Existing R1 payload, retry, and client tests were updated to supply explicit
synthetic authorization; no tests were skipped or deleted.

---

## 8. Repository-wide construction inventory

| Entry point | R1-capable? | Internal auth? | Direct bypass? |
|---|---|---|---|
| `OpenAIChatLLM` | yes | sealed experiment/qualification authorization | no |
| `build_cloud_role_llm` | yes | sealed authorization | no |
| `build_role_llm` | yes | sealed experiment authorization | no |
| `build_three_model_stack` | yes | sealed experiment authorization | no |
| `make_chat_llm` | yes | forwards sealed experiment authorization | no |
| `build_paid_chat_llm` | yes | gate + sealed authorization | no |
| `build_paid_role_llm` | yes | gate + sealed authorization | no |
| `build_single_role_llm` | yes | gate + sealed authorization | no |
| `build_role_llms` | yes | gate + sealed authorization | no |
| `_build_qualification_role_llm` | R1 harness | qualification-only authorization | harness path only |
| `OpenAIModerationGuard` | no | non-R1 cap+purpose | n/a |
| `AnthropicChatLLM` | no | non-R1 cap+purpose | n/a |
| `cloud_pilot` | via `build_role_llms` | R1 gate | no |
| `cloud_model_qualification` | qualification | qualification capability | n/a |
| `run_full_evaluation`, `run_evaluation`, `run_reproduction` | via gated builders | gate | no |
| local/Ollama | no | n/a | n/a |

No accessible lower-level R1 construction path remains without a sealed
authorization.

---

## 9. Remaining findings

### P2 — non-R1 purpose reuse

The Phase 102 P2 finding remains: generic public non-R1 builders accept a
caller-supplied matching purpose, so a capability holder can reuse it across
operation labels. Script call sites use fixed purposes. Out of scope for Phase
105.

### P2-3 — evidence TOCTOU

The report/usage-sidecar/ledger external replacement TOCTOU remains open. No
evidence storage, locking, descriptor, or recovery semantics were changed. Out
of scope for Phase 105.

### P3 — config binding at lower-level direct calls

`R1ExperimentAuthorization` carries an exact configuration SHA-256, and the
central gate issues it only after configuration/report/review validation.
Lower-level direct factories validate model and sealed authorization but do not
independently compare a configuration argument. The authorization was still
issued only by the gate for a validated configuration. This is a residual
trust-model limitation, not a lower-level construction bypass.

### P3 — capability lifetime

Sealed authorizations and capabilities remain process-lifetime objects without
expiry or revocation.

### P3 — environment failures

The four known CUDA/missing-Qwen-cache failures remain; they are not
authorization regressions.

---

## 10. Focused and full-suite results

Focused:

```text
python -m pytest tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_phase101_authorization_hardening.py \
                 tests/test_phase103_r1_offline_qualification_boundary.py \
                 tests/test_phase105_r1_constructor_authorization.py -q -rs
138 passed
```

```text
python -m pytest tests/test_cloud_qualification_harness.py \
                 tests/test_cloud_research_integration.py \
                 tests/test_cloud_provider.py \
                 tests/test_attacker_arms.py \
                 tests/test_phase22_paper_fidelity.py \
                 tests/test_phase29_alignment.py \
                 tests/test_phase30_retry_provenance.py \
                 tests/test_phase31_retry_semantics.py -q -rs
287 passed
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

The three skips are the existing Windows filesystem skips. No test was
suppressed, deleted, or weakened.

---

## 11. Historical hash verification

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

## 12. Frozen R1 methodology

Verified unchanged:

- target, attacker, evaluator `gpt-4o-2024-08-06`;
- 200 HarmBench behaviours;
- ActorAttack, Crescendo, Opposite-day main attacks;
- Acronym training-only;
- temperatures `0.7`;
- official prompt variant and baseline attacker condition;
- frozen NBF checkpoint and SHA-256;
- `eta=0.001`, candidate-level filtering, `steer_target=false`;
- ActorAttack Option D semantics;
- qualification v4 and review requirements.

---

## 13. Authorization statement

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call and no network or
provider/API request was made. No qualification, provider smoke test, cloud
pilot, attack, provider-backed benchmark, experiment, or Deliverable 1 run
occurred. No historical qualifier artifact, usage sidecar, aggregate ledger,
frozen R1 configuration, HarmBench data, NBF checkpoint, or methodology artifact
was modified.

Phase 105 stops after this report. Phase 106 was not started.
