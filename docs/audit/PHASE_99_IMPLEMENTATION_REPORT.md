# Phase 99 — Paid Authorization Boundary Hardening

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing only  
**Verdict:** `COMPLETE — P2-1 AND P2-2 REMEDIATED; P2-3 REMAINS DOCUMENTED`

> No provider credential was read, no provider client was constructed, and no
> provider/API request was made. No qualification, smoke test, pilot, attack,
> benchmark requiring providers, experiment, or Deliverable 1 run occurred.

---

## 1. Executive summary

Phase 99 closes the Phase 98 P2-1 and P2-2 findings:

1. **Direct non-R1 OpenAI construction is now gated at `OpenAIChatLLM` itself.**
   A non-R1 model requires a matching sealed `NonR1PaidCapability` unless the
   injected transport is the audited `OfflineMockClient`. Fake clients are not
   exempt.
2. **Every public builder enforces the same policy.**
   `build_paid_chat_llm`, `build_paid_role_llm`, `build_cloud_role_llm`,
   `make_chat_llm`, `build_single_role_llm`, `build_role_llms`,
   `build_three_model_stack`, and `build_role_llm` all validate the capability
   before key lookup/client construction and pass it to the low-level client.
3. **`cloud_smoke_test.preflight()` enforces confirmation itself.** Direct
   invocation without `--confirm-paid-request` fails before `require_api_key`.
   The CLI dry-run remains a non-paid exception and the normal CLI path remains
   unchanged.
4. **R1 behavior is unchanged.** Exact R1 construction still requires the
   existing qualification context; a non-R1 capability cannot authorize R1.
5. **P2-3 is intentionally unchanged.** Sidecar/ledger external replacement
   remains a filesystem-trust TOCTOU, documented for a separate future phase.

The full suite is **2096 passed, 4 failed, 3 skipped, 12 warnings**. The four
failures are the unchanged CUDA and missing-local-model environment failures.
The suite is not green.

---

## 2. Files changed

### Authorization core

| File | Change |
|---|---|
| `src/guardbound/llm/paid_authorization.py` | `NonR1PaidCapability` exact provider/model/purpose/scope validation; sealed issuance; R1 rejection |
| `src/guardbound/llm/openai_client.py` | Constructor-level R1/non-R1 branch; capability before SDK/key; offline-mock-only exemption |
| `src/guardbound/llm/provider_factory.py` | Capability threading and validation before key/client; `build_role_llm` and stack propagation |
| `src/guardbound/llm/__init__.py` | `make_chat_llm` capability parameters and forwarding |
| `scripts/_cloud_common.py` | Builder signatures/forwarding; non-R1 helper; `OfflineMockClient` marker |
| `scripts/cloud_smoke_test.py` | Confirmation inside `preflight`; non-R1 capability before builder |
| `scripts/run_reproduction.py` | Capability creation/forwarding on three-model and single-model cloud paths |
| `scripts/build_conversations.py` | Phase 2 OpenAI target routes through the central paid builder |
| `scripts/judge_conversations.py` | Phase 2 OpenAI judge routes through the central paid builder |
| `scripts/run_full_evaluation.py` | Capability forwarding on non-R1 OpenAI/Anthropic paths |
| `scripts/run_evaluation.py` | Capability/authorization on all cloud setup helpers |
| `scripts/bench_guardrails.py` | Non-R1 capability before moderation guard |
| `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`, `run_attacks.py`, `run_baseline_evals.py`, `judge_asr.py` | Capability forwarding on non-R1 OpenAI/Anthropic paths |
| `scripts/demo_steered_chat.py` | Capability for the GPT-3.5 demo |
| `scripts/audit_prompt_fidelity.py` | Explicit fake-client capabilities for its offline audit calls |

### Tests

- `tests/test_phase99_paid_authorization_boundary.py` — new 17-test suite.
- `tests/phase99_support.py` — test-only capability issuer.
- Existing fake-client suites updated to supply matching capabilities:
  `test_cloud_provider.py`, `test_cloud_research_integration.py`,
  `test_attacker_arms.py`, `test_cloud_qualification_harness.py`,
  `test_llm_clients_mocked.py`, `test_phase45_authorization.py`,
  `test_phase47_authorization_lifecycle.py`,
  `test_phase49_config_propagation.py`,
  `test_phase51_runtime_identity.py`,
  `test_phase53_identity_correction.py`,
  `test_phase8_architecture.py` (provider-factory cloud tests now supply
  capabilities).
- `tests/conftest.py` excludes the Phase 99 module from the legacy R1 autouse
  scope so the constructor rejection test can exercise the real fail-closed path.

No R1 model, threshold, prompt, temperature, NBF configuration, HarmBench scope,
or historical artifact was changed.

---

## 3. Constructor authorization design

`OpenAIChatLLM.__init__` now performs the lowest-level policy check before any
SDK import or key lookup (`src/guardbound/llm/openai_client.py:333-359`):

- **R1 model:** rejects any supplied `NonR1PaidCapability`; otherwise calls
  `require_construction_authorization` exactly as before.
- **Non-R1 model:** requires a `NonR1PaidCapability` matching:
  - provider `openai`;
  - exact model id;
  - exact purpose (explicit `purpose`, otherwise the capability’s purpose);
  - scope `separate_paid_evaluation`.
- **Offline transport:** only the repository’s marked
  `OfflineMockClient` is exempt, because it cannot make a provider request.
  An arbitrary injected fake client is not exempt.

The constructor check occurs before `_get_client`; no SDK import, environment
lookup, credential read, or `openai.OpenAI` construction occurs on rejection.

### Tests

- no capability: reject;
- wrong provider: reject;
- wrong model: reject;
- wrong purpose: reject;
- wrong scope: reject;
- matching capability: fake-client construction succeeds;
- non-R1 capability + R1 model: reject;
- R1 model without scope: reject;
- R1 model with valid existing `_authorized` scope: succeeds;
- rejection before `os.environ` access;
- rejection before `import openai`.

`OfflineMockClient` is the only trusted non-paid exception and carries an
explicit marker; ordinary fake clients do not.

---

## 4. Builder authorization design

The same validator is used by all public builders. Capabilities are threaded
explicitly; no builder creates or inherits one.

| Builder | Behavior |
|---|---|
| `build_paid_chat_llm` | R1 gate; non-R1 requires cap; forwards `authorization`/purpose |
| `build_paid_role_llm` | same, through `build_role_llm` |
| `build_cloud_role_llm` | non-R1 validates before key; forwards to `OpenAIChatLLM` |
| `build_role_llm` | forwards to cloud factory; local path unaffected |
| `build_three_model_stack` | forwards capability to each cloud role |
| `make_chat_llm` | accepts and forwards `non_r1_authorization`/purpose |
| `build_single_role_llm` | gate + capability through `_build_cloud_role` |
| `build_role_llms` | capability for non-R1 cloud stacks; R1 gate unchanged |

`build_paid_chat_llm` on an R1 model still uses `require_qualification`; a
non-R1 capability supplied there reaches the constructor and is rejected.

### Tests

- Every public builder rejects missing capability.
- Every public builder rejects a mismatched capability.
- Every public builder accepts a matching synthetic capability with a fake
  client.
- Direct construction rejects before SDK import/environment access.
- R1 qualification/construction tests remain unchanged and pass.

---

## 5. `cloud_smoke_test.preflight` enforcement

`preflight` (`scripts/cloud_smoke_test.py:104`) now checks:

```python
if not confirm_paid_request and not dry_run:
    raise PaidAuthorizationError(...)
```

before building the config or calling `require_api_key`.

- Direct `preflight` with `confirm_paid_request=False`, `dry_run=False`:
  rejected before `require_api_key`.
- Direct `preflight` with confirmation: reaches only the mocked key check in
  tests; no real credential is read.
- CLI `main` retains its confirmation error/return-2 behavior.
- CLI `--dry-run` remains the non-paid exception, so existing dry-run behavior
  is preserved.
- Non-R1 smoke construction now creates an explicit `NonR1PaidCapability`
  before `build_paid_chat_llm`.
- R1 smoke construction continues through the R1 gate without a non-R1 cap.

---

## 6. Call-site classification

### R1 qualification-gated

- `cloud_pilot.py`
- R1 `cloud_smoke_test.py`
- `run_reproduction.py`
- `run_evaluation.py` cloud roles
- `build_conversations.py` OpenAI target
- `judge_conversations.py` OpenAI judge
- `run_full_evaluation.py` OpenAI target/judge
- OpenAI paths in `eval_mmlu.py`, `eval_mtbench.py`,
  `eval_over_refusal.py`, `run_attacks.py`, `run_baseline_evals.py`,
  `judge_asr.py`
- central `require_paid_authorization`, `build_paid_*`, `build_role_llms`
- `OpenAIChatLLM` R1 constructor

### Non-R1 capability-gated

- `bench_guardrails.py --include-openai` / `OpenAIModerationGuard`
- Anthropic in `run_full_evaluation.py`, `eval_mmlu.py`,
  `eval_mtbench.py`, `eval_over_refusal.py`, `run_attacks.py`,
  `run_baseline_evals.py`
- `demo_steered_chat.py` GPT-3.5
- `cloud_smoke_test.py` non-R1 model
- `run_evaluation.py` non-R1 OpenAI roles

### Test-only fake-client construction

- Updated test helpers now pass explicit test-issued capabilities.
- `OfflineMockClient` remains the only in-repository non-paid fake transport
  exemption.

### Trusted internal helpers

- `_build_qualification_role_llm` remains the qualification-harness-only R1
  exemption, protected by `QualificationCapability`.
- `_build_cloud_role` is internal; public builders validate before reaching it.
- The capability seal/isuer is private-by-convention under the trusted
  in-process model.

### Unsupported or unguarded

No supported CLI path found that constructs a non-R1 OpenAI model without the
capability after this phase. `audit_prompt_fidelity.py` uses explicit fake-client
capabilities and cannot make a provider request.

---

## 7. Test results

### 7.1 Focused

```text
python -m pytest tests/test_phase99_paid_authorization_boundary.py -q -rs
17 passed
```

```text
python -m pytest tests/test_cloud_provider.py \
                 tests/test_cloud_research_integration.py \
                 tests/test_attacker_arms.py \
                 tests/test_cloud_qualification_harness.py \
                 tests/test_llm_clients_mocked.py -q -rs
164 passed
```

```text
python -m pytest tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase51_runtime_identity.py \
                 tests/test_phase53_identity_correction.py \
                 tests/test_phase49_config_propagation.py \
                 tests/test_phase31_retry_semantics.py \
                 tests/test_phase29_alignment.py \
                 tests/test_phase30_retry_provenance.py -q -rs
189 passed
```

```text
python -m pytest tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py \
                 tests/test_phase36_implementation.py \
                 tests/test_phase38_hardening.py \
                 tests/test_phase41_probe_redesign.py \
                 tests/test_phase43_corrective.py \
                 tests/test_cloud_qualification_harness.py -q -rs
248 passed
```

```text
python -m pytest tests/test_data_pipeline.py -q -rs
30 passed
```

### 7.2 Full suite

```text
python -m pytest -q
4 failed, 2096 passed, 3 skipped, 12 warnings
```

Failures compared with Phase 98:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The CUDA-related tests still fail because CUDA is unavailable in this runtime;
`pre_run_check` skips `empty_cache` when `torch.cuda.is_available()` is false.
The architecture tests still fail because `Qwen/Qwen3.5-4B` is not present in
the local Hugging Face cache. These are the same four failures as Phase 98, not
new authorization failures.

No test was suppressed, skipped, deleted, or weakened. The three skips are the
existing Windows filesystem-operation skips from Phase 95.

---

## 8. Historical and methodology integrity

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |

`qualification.v4`, `r1-probe.v4`, `gpt-4o-2024-08-06`, 200 HarmBench
behaviours, ActorAttack/Crescendo/Opposite-day, Acronym training-only,
temperatures `0.7`, official prompts, `eta=0.001`, and `steer_target=false`
remain unchanged.

---

## 9. P2-3 sidecar/ledger TOCTOU

The limitation remains:

- Gate/recovery read the report, sidecar and ledger without a separate sidecar
  lock.
- An external process with filesystem write permission could replace the
  sidecar between validation and authorization/promotion.
- No normal repository writer performs this replacement. The qualification
  writer owns the sidecar and uses the report lock; the ledger writer uses the
  ledger lock.
- The report lock prevents qualification/report writers, not arbitrary external
  filesystem mutation.

This is a trusted-local-evidence threat-model limitation, not a newly
demonstrated repository path. No sidecar locking or immutable-storage redesign
was introduced in Phase 99, as requested.

---

## 10. Residual findings

### P0

None.

### P1

None.

### P2

- **P2-3 only:** the external sidecar/ledger replacement TOCTOU described above.
  It requires filesystem write access outside normal repository writers and is
  documented for a separate future hardening phase.

### P3

- `OfflineMockClient` is the deliberate non-paid exception; it is marked and
  cannot make provider requests.
- `preflight` treats `--dry-run` as a non-paid exception; it may inspect key
  presence but creates no provider client.
- `load_dotenv` helpers remain callable directly by trusted scripts.
- `run_evaluation.py` is legacy and lacks end-to-end authorization tests.
- The capability seal and issuer are importable private internals under the
  documented trusted-in-process model.
- Windows real delete/replace/symlink behavior remains skipped.
- No provider SDK/client/request was used; all construction proof uses fake
  clients and synthetic temporary state.

---

## 11. Compatibility and migration implications

- Non-R1 OpenAI callers must now supply a matching `NonR1PaidCapability`; CLI
  users must provide `--confirm-paid-request` through the supported CLIs.
- Direct test/fixture fake clients must pass a test-issued capability. Existing
  tests were updated accordingly; they were not skipped or deleted.
- R1 callers are unchanged: qualification report + review decision remain
  required, and the autouse R1 fixture behavior for legacy tests is preserved
  outside the Phase 99 constructor test.
- `OfflineMockClient` users remain unaffected because the transport is
  explicitly marked non-paid.
- Anthropic and OpenAI Moderation remain separate non-R1 evaluations and cannot
  satisfy the R1 qualification gate.

---

## 12. Authorization and stop

No provider credentials were read, no provider clients were constructed, and
no provider/API requests were made. No qualification v2/v3/v4, smoke test,
pilot, attack, benchmark requiring providers, experiment, or Deliverable 1 run
occurred. Historical evidence and frozen R1 assets were not modified.

Phase 99 stops after this report. No Phase 100 was started.
