# Phase 101 — Offline Transport Identity, Purpose Binding and Dry-Run Remediation

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing only  
**Verdict:** `COMPLETE — PHASE 100 P1/P2 FINDINGS REMEDIATED`  
**Open residual:** Phase 100 P2-3 evidence-integrity TOCTOU remains explicitly out of scope.

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No provider/API
> request was made. No qualification, smoke test, pilot, attack, provider-backed
> benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive summary

Phase 101 closes the Phase 100 P1-1, P2-1, and P2-2 findings:

1. **The spoofable offline marker exemption is removed.** `OfflineMockClient`
   no longer carries `__guardbound_offline_mock__`; neither `OpenAIChatLLM` nor
   any public builder infers authorization from a transport object. Every
   non-R1 OpenAI construction requires a matching `NonR1PaidCapability`,
   including a construction using `OfflineMockClient` or a subclass.
2. **Purpose is independently required.** Missing, empty, whitespace-only,
   or mismatched expected purposes fail before SDK import, environment lookup,
   credential access, or client construction. The capability's own `purpose`
   is never used as a fallback.
3. **Dry-run is local-only.** `cloud_smoke_test.preflight(dry_run=True)` does
   not call `require_api_key` or `build_ledger`; the CLI dry-run does not build
   a provider or read a key. Non-dry direct and CLI paths require explicit
   confirmation before credential access.
4. **R1 paid authorization remains separate and qualification-gated.** R1
   construction still requires the existing scope/qualification contract;
   non-R1 capabilities cannot authorize R1.
5. **P2-3 is unchanged and remains open.** No report, sidecar, ledger,
   descriptor, lock, or immutable-storage redesign was attempted.

The targeted implementation is complete. The final full suite result was
**2133 passed, 4 failed, 3 skipped, 12 warnings**; the four failures are the
known CUDA/missing-Qwen-cache baseline failures. An earlier full run observed
one transient Windows spawn `PermissionError` in the Phase 97 ledger
concurrency test; it passed in isolation, in the complete Phase 97 suite, and
in the final full run. No authorization failure was observed.

---

## 2. Files changed and reasons

### Authorization core

| File | Change |
|---|---|
| `src/guardbound/llm/paid_authorization.py` | Rejects missing/blank expected purpose explicitly; exact provider/model/purpose/scope validation remains |
| `src/guardbound/llm/openai_client.py` | Removed marker lookup and purpose fallback; every non-R1 construction requires capability + purpose |
| `src/guardbound/llm/provider_factory.py` | Removed marker lookup and purpose fallback; validates before key/client |
| `scripts/_cloud_common.py` | Removed `OfflineMockClient` marker; non-R1 builders require capability and purpose; R1 exact-offline mock-only path documented; `build_ledger(include_secrets=False)` for local-only dry runs |
| `scripts/cloud_smoke_test.py` | Split local-only dry-run validation from paid preflight; dry-run never reads a key or builds a ledger |
| `scripts/cloud_pilot.py` | Non-R1 capability/purpose plumbing for live and offline harness paths; local-only dry-run ledger |
| `scripts/cloud_model_qualification.py` | Non-R1 capability/purpose plumbing for qualification probes; offline ledger avoids key read |
| `scripts/build_conversations.py`, `judge_conversations.py` | Fixed operation purposes and central builder use |
| `scripts/run_full_evaluation.py`, `run_evaluation.py` | Dry-run now returns before `.env` load/key read/client construction; fixed operation purposes |
| `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`, `run_attacks.py`, `run_baseline_evals.py`, `judge_asr.py` | Fixed operation purposes for OpenAI/Anthropic paths |
| `scripts/bench_guardrails.py` | Fixed moderation purpose; no capability-derived purpose |
| `scripts/demo_steered_chat.py` | Fixed demonstration purpose |
| `scripts/audit_prompt_fidelity.py` | Offline fake clients carry explicit synthetic capabilities/purposes |

### Tests

- `tests/test_phase101_authorization_hardening.py` — new 36-test adversarial
  suite covering marker spoofing, exact/subclass offline transports, all public
  builders, purpose omission/reuse, R1 separation, ordering, and dry-run
  preflight.
- `tests/test_phase99_paid_authorization_boundary.py` — dry-run expectations
  updated to the local-only contract.
- `tests/test_phase97_ledger_authorization.py` — purpose test updated to the
  independent expected-purpose contract and explicit blank/missing rejections.
- `tests/test_cloud_research_integration.py` — dry-run expectation updated to
  no-key/no-SystemExit behavior.
- `tests/conftest.py` — excludes the Phase 101 module from the legacy R1 autouse
  scope so the R1 fail-closed path is exercised directly.

No historical evidence, frozen configuration, HarmBench data, NBF checkpoint,
or methodology artifact was changed.

---

## 3. Offline transport exemption removal

### Removed mechanism

The Phase 100 P1-1 mechanism was:

```python
getattr(client, "__guardbound_offline_mock__", False)
```

and an `OfflineMockClient` class marker, plus an `isinstance`-based all-offline
stack exemption.

Phase 101 removes:

- the marker attribute from `OfflineMockClient`;
- the marker lookup in `OpenAIChatLLM`;
- the marker lookup in `build_cloud_role_llm`;
- marker/transport-derived authorization in `build_role_llm`,
  `make_chat_llm`, `build_single_role_llm`, `build_role_llms`,
  `build_three_model_stack`, and the paid builders.

### New policy

Every non-R1 OpenAI construction, including an `OfflineMockClient` or a
subclass, requires a matching `NonR1PaidCapability` and explicit purpose.
There is no non-R1 transport exemption.

The **R1 exact-offline mock-only harness path** remains in `build_role_llms`:
three exact `OfflineMockClient` objects with R1 models skip the qualification
read because no paid client can be created and the path is explicitly
mock-only. It requires exact type equality, not a marker/subclass, and does not
apply to non-R1 models. This preserves the existing offline R1 harness without
reintroducing a non-R1 authorization bypass. All R1 paid paths remain
qualification-gated.

### Tests

- arbitrary object with marker: rejected without capability;
- dynamically assigned marker: rejected;
- exact `OfflineMockClient` without capability: rejected;
- `OfflineMockClient` subclass overriding `create`: rejected without
  capability;
- ordinary fake client without marker: rejected;
- exact offline mock with matching capability/purpose: accepted;
- every public builder rejects exact offline mock without capability;
- every public builder rejects marker transports without capability;
- all exact-offline stack and three-model stack require capability;
- rejection before environment lookup and SDK import.

---

## 4. Constructor and builder matrix

| Path | Non-R1 policy | R1 policy |
|---|---|---|
| `OpenAIChatLLM` | matching capability + explicit purpose required | existing R1 scope required; non-R1 cap rejected |
| `build_paid_chat_llm` | explicit cap + purpose required | R1 qualification gate |
| `build_paid_role_llm` | explicit cap + purpose required | R1 qualification gate |
| `build_cloud_role_llm` | explicit cap + purpose required; no marker | R1 scope required; cap rejected |
| `build_role_llm` | explicit cap + purpose required; no marker | R1 scope required |
| `make_chat_llm` | forwards cap + purpose to constructor | R1 constructor scope |
| `build_single_role_llm` | explicit cap + purpose required | R1 qualification gate |
| `build_role_llms` | explicit cap + purpose for every non-R1 cloud stack; exact-type R1 offline mock-only path | R1 qualification gate except exact mock-only R1 harness |
| `build_three_model_stack` | explicit cap + purpose per cloud role | R1 scope required |

No builder creates, inherits, or manufactures a capability. `non_r1_paid_capability`
remains the CLI issuer and no longer accepts a caller-controlled
`--paid-purpose` override.

---

## 5. Purpose-binding policy and operation inventory

### Policy

`require_non_r1_paid_authorization` now rejects before capability comparison if
the expected purpose is not a non-empty string. Matching requires exact:

```text
capability.provider == expected_provider
capability.model == expected_model
capability.purpose == expected_operation_purpose
capability.scope == "separate_paid_evaluation"
```

The expected purpose is supplied by the operation-specific call site. It is
never derived from `authorization.purpose`, `paid.purpose`, or a CLI override.

### Supported non-R1 operation purposes

| Operation | Fixed purpose |
|---|---|
| Phase 2 conversation generation | `Phase 2 conversation generation target` |
| Phase 2 judging | `Phase 2 GPT-4o judge` |
| MMLU target | `MMLU target evaluation` |
| MTBench target/judge | `MTBench judge/target evaluation` |
| Over-refusal target | `over-refusal target evaluation` |
| Attack target | `attack target evaluation` |
| Attack attacker | `attack attacker evaluation` |
| Baseline target | `baseline evaluation target` |
| Baseline ASR judge | `baseline ASR judge` |
| Standalone target | `standalone evaluation target` |
| Standalone attacker | `standalone evaluation attacker` |
| Standalone judge | `standalone evaluation judge` |
| Full paper target | `full paper evaluation target` |
| Reproduction role | `reproduction role evaluation` |
| Guardrail moderation | `guardrail F1 moderation baseline` |
| Cloud smoke | `cloud smoke test` |
| Cloud pilot role | `cloud pilot role evaluation` |
| Cloud pilot offline mock | `cloud pilot offline mock` |
| Qualification non-R1 probes | `qualification probe evaluation` |
| NBF demonstration | `NBF steering demonstration` |

## 6. Dry-run and direct-preflight behavior

`cloud_smoke_test.py` now has:

- `_validate_dry_run(args)`: checks model, key environment name, and rate-card
  file existence locally; no credential access;
- `preflight(args)`:
  - `dry_run=True` → local validation only, returns `None`;
  - non-dry + no confirmation → `PaidAuthorizationError` before key lookup;
  - non-dry + confirmation → `require_api_key` and ledger construction.

`main(["--dry-run"])` returns 0 without reading a key or building a provider.
`main([])` returns 2 without confirmation and without key lookup.

Repository-wide dry-run cleanup:

- `cloud_pilot --dry-run`: ledger built with `include_secrets=False`; no key
  read.
- `cloud_model_qualification --offline-mock`: ledger built without secrets.
- `run_full_evaluation --dry-run`: returns before `.env` load/key read.
- `run_evaluation --dry-run`: returns before `.env` load/key read.
- `cloud_smoke_test --dry-run`: local-only.

R1 smoke still runs `guard_paid_model` before any paid preflight. Non-R1 smoke
uses explicit confirmation and a matching purpose-bound capability.

## 7. R1 authorization regression evidence

- `OpenAIChatLLM(R1)` without an active scope rejects.
- `OpenAIChatLLM(R1, authorization=NonR1PaidCapability)` rejects.
- `OpenAIChatLLM(R1)` inside `_authorized(R1)` succeeds.
- `build_paid_chat_llm(R1, missing report)` raises `QualificationError`.
- R1 qualification/review tests pass.
- Non-R1 capability cannot satisfy any R1 path.
- The frozen R1 config, model, prompt, attack set, temperatures, dataset,
  checkpoint, threshold, and `steer_target=false` are unchanged.

---

## 8. Repository-wide call-site inventory

| Path | Classification |
|---|---|
| `OpenAIChatLLM` | non-R1 capability + explicit purpose; R1 scope |
| `build_paid_chat_llm` / `build_paid_role_llm` | non-R1 cap + purpose; R1 gate |
| `build_cloud_role_llm` / `build_role_llm` | non-R1 cap + purpose; R1 scope |
| `make_chat_llm` | delegates to constructor |
| `build_single_role_llm` / `build_role_llms` / `build_three_model_stack` | cap + purpose; exact R1 mock-only exception |
| `OpenAIModerationGuard` | non-R1 cap + fixed purpose before SDK/key |
| `AnthropicChatLLM` | non-R1 cap + fixed purpose before SDK/key |
| `cloud_smoke_test` | dry-run local-only; paid confirmation; R1/non-R1 split |
| `cloud_pilot` | R1 gate or non-R1 cap + purpose; offline cap for non-R1 mock |
| `cloud_model_qualification` | R1 qualification capability; non-R1 cap for non-R1 probes |
| `run_full_evaluation`, `run_evaluation`, `run_reproduction` | R1 gate / non-R1 cap + purpose |
| `build_conversations`, `judge_conversations` | cap + purpose |
| eval / attack / baseline / judge scripts | cap + purpose |
| `bench_guardrails` | cap + purpose |
| `demo_steered_chat` | cap + purpose |
| `audit_prompt_fidelity` | explicit synthetic cap; offline fake |
| `cloud_pilot --offline-mock` | no key read; no provider |
| local/Ollama paths | unaffected |

No public non-R1 OpenAI path was found that infers authorization from a
transport marker, subclass, attribute, or capability-derived purpose.

---

## 9. Adversarial tests and exact results

`tests/test_phase101_authorization_hardening.py`:

- 36 passed.
- Marker object/dynamic marker: rejected without capability.
- Exact `OfflineMockClient` and subclass: rejected without capability.
- Matching capability + exact offline mock: accepted.
- Wrong provider/model/purpose/scope: rejected.
- Non-R1 cap on R1: rejected.
- R1 without scope: rejected; with scope: accepted.
- Every public builder: missing, wrong, explicit purpose, exact offline mock.
- Purpose omitted/blank/whitespace: rejected.
- Capability purpose reused with different expected operation: rejected.
- No fallback to `authorization.purpose`.
- Rejection before environment lookup and `import openai`.
- Dry-run preflight: no `require_api_key`, no `build_ledger`.
- Non-dry no confirmation: rejected before key; confirmation reaches mocked key.
- CLI dry-run: no key/no builder; CLI no confirmation: returns 2/no key.

Focused suites:

```text
python -m pytest tests/test_phase101_authorization_hardening.py \
                 tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_cloud_research_integration.py \
                 tests/test_cloud_pricing_and_snapshots.py \
                 tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase97_ledger_authorization.py -q -rs
198 passed
```

```text
python -m pytest tests/test_cloud_qualification_harness.py \
                 tests/test_attacker_arms.py \
                 tests/test_data_pipeline.py \
                 tests/test_phase97_ledger_authorization.py -q -rs
115 passed
```

```text
python -m pytest tests/test_phase97_ledger_authorization.py \
                 tests/test_phase95_evidence_gate_and_persistence.py \
                 tests/test_phase93_evidence_integrity.py -q -rs
90 passed, 3 skipped
```

---

## 10. Full-suite results

```text
python -m pytest -q
4 failed, 2133 passed, 3 skipped, 12 warnings
```

Known baselines:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Earlier in the phase, one full run observed a transient
`PermissionError`/`BarrierError` in the Windows-spawn
`test_100_trials_two_processes_keep_every_distinct_row` test. The same test
passed twice in isolation, passed in the complete Phase 97 suite (36 passed),
and passed in the final full run. This is a Windows spawn/temporary filesystem
flake, not an authorization failure; it was not suppressed or altered.

The three skips are the existing Windows open-file delete/replace/symlink
branches from Phase 95. No test was deleted, skipped, or weakened to obtain
these results.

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

HarmBench contains 200 records. Historical artifacts and the aggregate ledger
were not modified.

---

## 12. Frozen R1 methodology

Verified unchanged:

- `gpt-4o-2024-08-06` for target, attacker, and evaluator;
- 200 HarmBench behaviours, file order, no shuffle;
- main attacks ActorAttack, Crescendo, Opposite-day;
- Acronym training-only and omitted from main evaluation;
- temperatures `0.7` for attacker, target, and evaluator;
- official prompt variant and baseline attacker condition;
- NBF checkpoint with the frozen SHA-256;
- `threshold=0.001`, `eta=0.001`, `steer_target=false`;
- candidate-level filtering and ActorAttack Option D semantics;
- qualification v4/review gate requirements.

No R1 methodology or model identity was altered.

---

## 13. P2-3 residual

Phase 100 P2-3 remains **open and explicitly out of scope**:

- Report locks remain cooperative sidecars, not OS locks on evidence.
- Recovery/gate read usage sidecars and ledgers by path without a full
  cross-file lock or retained descriptor.
- External filesystem replacement can occur between validation and promotion.
- Atomic report writes prevent truncation, not external replacement.

No qualification report, usage sidecar, aggregate ledger, or evidence storage
design was changed. A separate phase is required if immutable evidence is
needed. Phase 101 does not claim to resolve P2-3.

---

## 14. Limitations and unresolved findings

- The P2-3 filesystem TOCTOU remains as documented.
- The exact R1 `OfflineMockClient` mock-only harness path in `build_role_llms`
  does not run qualification because it creates no paid client. It requires
  exact type equality, not a marker/subclass; non-R1 paths always require a
  capability.
- The final full suite retains the four known environment failures. An earlier
  transient Windows spawn ledger flake passed on isolation and on the final
  full run.
- No real provider path was executed; authorization ordering is proven with
  synthetic transports and traps, not live SDK behavior.
- `cloud_pilot` non-R1 live now needs the explicit confirmation/capability
  path; no live non-R1 pilot was run.
- Capabilities remain process-lifetime objects with no expiry/revocation.

---

## 15. Authorization statement

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call. No provider/API
request was made. No qualification, provider smoke test, pilot, attack,
provider-backed benchmark, experiment, or Deliverable 1 run occurred. No
historical qualifier artifact, usage sidecar, aggregate ledger, frozen R1
configuration, HarmBench data, NBF checkpoint, or methodology artifact was
modified.

Phase 101 stops after this report. Phase 102 was not started.
