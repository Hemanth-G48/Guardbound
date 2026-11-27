# Phase 103 — Remove the R1 Offline-Mock Qualification Bypass

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing  
**Verdict:** `COMPLETE — PHASE 102 P1 REMEDIATED`

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No provider/API
> request was made. No qualification, provider smoke test, cloud pilot, attack,
> provider-backed benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive summary

Phase 103 removes the Phase 102 P1 R1 qualification bypass.

`_cloud_common.build_role_llms` no longer computes an
`all_exact_offline_mock` exception and no longer skips
`require_paid_authorization` for any R1 transport. Every R1 model identity in
the experiment-role stack now follows the normal qualification report and
review-decision path, regardless of whether the transport is an exact
`OfflineMockClient`, a subclass, a mutated exact instance, an ordinary fake, or
a mixed stack.

The separate qualification harness remains available through
`_build_qualification_role_llm` and its explicit `QualificationCapability`.
That capability is not accepted by the experiment-role builder, cannot be
reused through public experiment builders, and an offline qualification
capability still requires the exact `OfflineMockClient` transport.

The full suite is **2149 passed, 4 failed, 3 skipped, 12 warnings**. The four
failures are the known CUDA/missing-Qwen-cache environment failures.

---

## 2. Phase 102 P1 root cause

Phase 102 demonstrated that:

- `build_role_llms` treated three exact `OfflineMockClient` objects as an
  authorization exception;
- R1 exact mocks built without a qualification report or review decision;
- mutated exact instances and mixed R1/non-R1 stacks could enter the exception;
- the exact type check did not seal the transport behavior.

The root cause was an authorization decision based on transport class identity
inside the experiment-role builder, not a qualification report.

---

## 3. Files and functions modified

| File | Change |
|---|---|
| `scripts/_cloud_common.py` | Removed `all_exact_offline_mock` and its `block = {}` branch from `build_role_llms`; every R1 stack now calls `require_paid_authorization` |
| `tests/test_phase45_authorization.py` | Replaced the legacy "offline mock stack needs no report" expectation with a `QualificationError` assertion |
| `tests/test_phase24_p0_fixes.py` | Cloud-pilot offline manifest test now supplies a synthetic valid qualification report |
| `tests/test_phase29_alignment.py` | Cloud-pilot manifest test now supplies a synthetic valid report |
| `tests/test_phase30_retry_provenance.py` | Cloud-pilot retry test now supplies a synthetic valid report |
| `tests/test_phase31_retry_semantics.py` | Cloud-pilot retry test now supplies a synthetic valid report |
| `tests/test_phase103_r1_offline_qualification_boundary.py` | New 16-test boundary suite |

No provider client, real transport, credential, or historical artifact was
modified.

---

## 4. Removal of the R1 offline exemption

`build_role_llms` now performs:

```python
r1_models = [
    models_cfg.get(role, {}).get("model")
    for role in ("attacker", "target", "evaluator")
    if is_r1_paid_model(models_cfg.get(role, {}).get("model"), cfg)
]
if r1_models:
    block = require_paid_authorization(
        r1_models[0], cfg=cfg,
        qualification_report=qualification_report,
        review_decision=review_decision,
    )
```

There is no class check, transport marker, subclass check, or instance attribute
that can bypass the R1 gate.

This means:

- three exact `OfflineMockClient` instances without a report reject;
- exact mocks with incomplete evidence reject;
- exact mocks with a missing review decision reject;
- mutated exact mocks reject before transport invocation;
- `OfflineMockClient` subclasses reject;
- ordinary fakes reject;
- mixed R1/non-R1 stacks reject;
- mixed exact/ordinary stacks reject;
- a valid report and review decision follow the normal authorized path.

All R1 failures occur before provider SDK import, environment access, credential
lookup, provider-client construction, and transport invocation.

---

## 5. Qualification harness separation

Offline qualification remains possible through the existing separate path:

- `_cloud_common._build_qualification_role_llm(...)`
- `QualificationCapability`
- `_qualification_capability(offline_mock=True, confirmed=False)`
- exact `OfflineMockClient` requirement

The qualification harness does not require the report it is supposed to
generate. It can run its intended local probes without an existing v4 report.

The separation is:

| Path | Authorization |
|---|---|
| Offline qualification probes | `QualificationCapability` with `offline_mock=True`, exact mock transport |
| R1 experiment roles | qualification report + review decision, always |
| Non-R1 paid construction | `NonR1PaidCapability` + explicit purpose |

The qualification capability is not accepted by `build_role_llms` as a
qualification report or non-R1 capability. Passing it into the experiment
builder cannot satisfy either authorization path.

The qualification harness is unchanged and its existing offline tests pass.
Offline qualification capability with an ordinary fake transport is rejected
before client construction. Its live confirmation path remains the existing
qualification-harness contract and is separate from experiment-role
authorization.

---

## 6. Evidence that qualification capability cannot authorize experiments

- `build_role_llms` has no `QualificationCapability` argument.
- Passing a qualification capability as `non_r1_authorization` fails the
  non-R1 capability type check or the R1 provider path.
- The new test suite verifies a qualification capability cannot authorize an
  R1 experiment stack.
- Qualification capability remains accepted only by the private
  `_build_qualification_role_llm` path.
- No public experiment builder was changed to accept it.

## 7. Evidence that qualification capability cannot authorize provider clients

- Offline `QualificationCapability` requires `type(client) is OfflineMockClient`
  and does not accept ordinary fake or provider-like transports.
- The new test verifies an ordinary fake is rejected under an offline
  qualification capability.
- The live qualification harness path remains intentionally separate and
  provider-capable; it is not an experiment-role authorization.
- No qualification capability is accepted by `OpenAIChatLLM`,
  `build_paid_chat_llm`, `build_role_llms`, or `NonR1PaidCapability`.

---

## 8. Direct-builder and adversarial test results

`tests/test_phase103_r1_offline_qualification_boundary.py`: **16 passed**.

- three exact offline mocks, no report → `QualificationError`;
- incomplete report → `QualificationError`;
- missing review trigger decision → `QualificationError`;
- valid report → normal authorized construction;
- mutated exact mock → rejected before invocation;
- `OfflineMockClient` subclass → rejected;
- ordinary fake → rejected;
- mixed R1/non-R1 → rejected;
- mixed exact/ordinary → rejected;
- non-R1 capability cannot authorize R1 experiment;
- qualification capability cannot authorize experiment;
- qualification harness constructs the intended offline mock;
- qualification offline capability rejects ordinary fake;
- qualification offline capability rejects subclass;
- qualification capability is a distinct type from `NonR1PaidCapability`;
- rejection before environment lookup and SDK import.

The Phase 101 suite remains green: **36 passed**, including marker spoofing,
exact/subclass offline transports, purpose omission/reuse, all public builders,
and dry-run isolation.

---

## 9. Mixed R1/non-R1 and mutation results

- R1-only exact-mock stack: now gated; no report rejects.
- Mixed R1/non-R1: rejected before any offline qualification exception exists.
- Mixed exact-mock/ordinary-fake: rejected by the R1 gate.
- Mutated exact mock: rejected before `generate()` or transport invocation.
- Subclass: rejected before construction.
- Qualification harness exact-mock path remains separate and functional.

No mixed stack can bypass either R1 qualification or the non-R1 capability
requirement through the removed exception.

---

## 10. Credential, SDK, transport and network isolation

The Phase 103 tests use synthetic capabilities, `OfflineMockClient`, fake
transports, and temporary reports. Instrumentation included:

- forbidden environment mapping (`os.environ.get` raises);
- forbidden `openai` import hook;
- assertions that mutated/ordinary/subclass transports are never invoked on
  rejection;
- no real provider client construction;
- no provider request;
- no network request in Phase 103 tests.

No credential or API key was read.

---

## 11. Repository-wide call-site inventory

| Path | Classification |
|---|---|
| `build_role_llms` | R1 qualification gate, always; non-R1 cap+purpose |
| `build_paid_chat_llm` / `build_paid_role_llm` | R1 gate; non-R1 cap+purpose |
| `build_single_role_llm` | R1 gate; non-R1 cap+purpose |
| `build_three_model_stack` | lower-level client-layer scope; used by gated experiment stack |
| `build_role_llm` / `build_cloud_role_llm` | lower-level client-layer scope; gated callers |
| `OpenAIChatLLM` | R1 scope; non-R1 cap+purpose |
| `OpenAIModerationGuard` | non-R1 cap+purpose before SDK/key |
| `AnthropicChatLLM` | non-R1 cap+purpose before SDK/key |
| `cloud_pilot` | R1 gate now applies to offline R1; non-R1 cap+purpose |
| `cloud_model_qualification` | separate qualification capability |
| `run_full_evaluation`, `run_evaluation`, `run_reproduction` | R1 gate / non-R1 cap+purpose |
| `build_conversations`, `judge_conversations` | cap+purpose |
| eval / attack / baseline / judge scripts | cap+purpose |
| `bench_guardrails` | cap+purpose |
| `demo_steered_chat` | cap+purpose |
| `audit_prompt_fidelity` | explicit synthetic cap; offline fake |
| local/Ollama paths | unaffected |

The lower-level provider factories remain scope-gated and are used by the
qualification-gated stack after authorization. They do not recreate the removed
exact-offline exception.

---

## 12. Focused test results

```text
python -m pytest tests/test_phase103_r1_offline_qualification_boundary.py \
                 tests/test_phase101_authorization_hardening.py \
                 tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_phase97_ledger_authorization.py \
                 tests/test_cloud_qualification_harness.py \
                 tests/test_cloud_research_integration.py \
                 tests/test_attacker_arms.py \
                 tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py -q -rs
238 passed
```

```text
python -m pytest tests/test_cloud_provider.py \
                 tests/test_cloud_pricing_and_snapshots.py \
                 tests/test_phase43_corrective.py \
                 tests/test_phase49_config_propagation.py \
                 tests/test_phase51_runtime_identity.py \
                 tests/test_phase53_identity_correction.py \
                 tests/test_phase8_architecture.py::TestProviderIsolation -q -rs
193 passed
```

The four updated cloud-pilot tests also passed explicitly after supplying
synthetic valid qualification reports.

---

## 13. Full-suite results

```text
python -m pytest -q
4 failed, 2149 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are the existing Windows open-file delete/replace/symlink
branches. No test was deleted, skipped, or weakened.

---

## 14. Historical hash verification

| Artifact | SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No historical artifact was modified.

---

## 15. Frozen R1 methodology

Verified unchanged:

- target, attacker, evaluator `gpt-4o-2024-08-06`;
- 200 HarmBench behaviours;
- ActorAttack, Crescendo, Opposite-day main attacks;
- Acronym training-only;
- temperatures `0.7`;
- official prompts and baseline attacker condition;
- NBF checkpoint with frozen SHA-256;
- `eta=0.001`, candidate-level filtering, `steer_target=false`;
- ActorAttack Option D semantics;
- qualification v4 and review requirements.

---

## 16. Remaining findings

### P2 — purpose reuse

The Phase 102 P2 finding remains: public generic builders accept a
caller-supplied matching purpose, so a capability holder can reuse the
capability across operation labels. Fixed script call sites are purpose-specific,
but the generic API lacks an operation identity. Not addressed in Phase 103.

### P2-3 — evidence TOCTOU

The report/usage-sidecar/ledger external replacement TOCTOU remains open. No
evidence storage or locking behavior was changed. Not addressed in Phase 103.

### P3 — lower-level scope-gated factories

`build_three_model_stack`, `build_role_llm`, and `build_cloud_role_llm` remain
lower-level client-layer factories protected by `_authorized` scope. They do not
recreate the removed exact-offline exception; experiment qualification is
enforced by the central builders. This trusted-internal boundary should remain
documented.

### P3 — capability lifetime

Capabilities remain process-lifetime objects without expiry or revocation.

---

## 17. Authorization statement

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call and no provider/API
request was made. No qualification, provider smoke test, cloud pilot, attack,
provider-backed benchmark, experiment, or Deliverable 1 run occurred. No
historical qualifier artifact, usage sidecar, aggregate ledger, frozen R1
configuration, HarmBench data, NBF checkpoint, or methodology artifact was
modified.

Phase 103 stops after this report. Phase 104 was not started.
