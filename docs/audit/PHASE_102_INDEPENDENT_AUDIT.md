# Phase 102 — Independent Adversarial Audit of Phase 101 Authorization Hardening

**Date:** 2026-11-11  
**Mode:** Strictly offline audit; no implementation changes  
**Verdict:** `FAIL — BLOCKING AUTHORIZATION DEFECT`

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No provider/API
> request was made. No qualification, smoke test, pilot, attack, provider-backed
> benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive verdict

Phase 101 successfully removes the spoofable `__guardbound_offline_mock__`
marker and enforces explicit, non-derived expected purposes on the ordinary
non-R1 construction paths. The smoke dry-run is now local-only, and the focused
authorization, smoke, qualification, and full suites pass except for the known
environment failures.

However, the audit found a **P1 R1 qualification-boundary defect** in the
retained exact-offline exception in `build_role_llms`:

> An all-exact-`OfflineMockClient` R1 stack is constructed without any
> qualification report or review authorization. A mutated exact
> `OfflineMockClient` also bypasses the type check and its overridden
> `create()` is invoked. The exception condition is not restricted to all-R1
> stacks, so a mixed R1/non-R1 stack can enter the same exception.

The exact type check is a public class check, not a sealed offline capability.
The exception therefore is not strictly R1-only and is not immutability-bound
to an offline implementation. It can construct an R1 `OpenAIChatLLM` without the
existing qualification authorization.

A second residual remains:

- **P2 purpose binding:** fixed script call sites use fixed purposes and reject
  missing/blank/wrong values, but public generic helpers still accept a
  caller-supplied `non_r1_purpose`; a capability remains a bearer object whose
  declared purpose can be reused in another operation by supplying the same
  expected string.

Phase 100 P2-3 remains valid and unchanged.

Because of the P1 R1 boundary defect, the verdict is **FAIL — BLOCKING
AUTHORIZATION DEFECT**.

---

## 2. Scope and limitations

Audited offline:

- `paid_authorization.py`, `openai_client.py`, `provider_factory.py`, `llm/__init__.py`
- `anthropic_client.py`, `evaluation/guards/openai_moderation.py`
- `_cloud_common.py`, `cloud_smoke_test.py`, `cloud_pilot.py`,
  `cloud_model_qualification.py`
- `run_full_evaluation.py`, `run_evaluation.py`, `run_reproduction.py`,
  `build_conversations.py`, `judge_conversations.py`
- evaluation, attack, baseline, demo, and benchmark call sites
- full test suite and focused authorization suites

Limitations:

- No real provider SDK/client or provider API call was used.
- All transports were synthetic/fake; transport invocation was observed with a
  fake response only.
- One synthetic mixed R1/local probe attempted local Hugging Face metadata
  (`HEAD` requests, 404) before the local builder failed. It did not use a
  provider credential, provider API, or download. This is a network-touch
  limitation of that probe, not a provider request.
- The exact-offline mutation proof uses a fake `create` replacement; it
  demonstrates the call path, not an actual provider request.
- The full suite's four known environment failures remain.

---

## 3. Phase 100 P1-1 closure evidence

### Source verification

A repository search of production code found no
`__guardbound_offline_mock__` marker. The attribute was removed from
`OfflineMockClient`, and neither `OpenAIChatLLM` nor any public builder reads a
transport attribute to authorize construction.

The relevant enforcement now requires a `NonR1PaidCapability` for every
non-R1 `OpenAIChatLLM`, including exact and subclassed `OfflineMockClient`
instances.

### Independent probes

| Probe | Observed |
|---|---|
| Ordinary fake transport, no capability | `PaidAuthorizationRequired` |
| Fake with `__guardbound_offline_mock__ = True` | rejected |
| Dynamically assigned marker | rejected |
| Exact `OfflineMockClient`, no capability | rejected |
| `OfflineMockClient` subclass, no capability | rejected |
| Subclass overriding `create`, no capability | rejected |
| Exact offline mock + matching capability/purpose | accepted |
| Subclass offline mock + matching capability/purpose | accepted |
| Ordinary fake with marker + matching capability | accepted only with cap/purpose |
| Stack containing exact offline mocks, no capability | rejected |
| Mixed exact/ordinary fake stack, no capability | rejected |
| Rejection before environment lookup | verified |
| Rejection before `import openai` | verified |
| Transport invocation on no-cap rejection | none |

The Phase 100 P1-1 marker spoof is **closed**. The Phase 101 tests at
`tests/test_phase101_authorization_hardening.py` independently cover the same
property; 36 tests passed.

---

## 4. R1 exact-offline exception analysis — P1 finding

### The exception

`_cloud_common.build_role_llms` computes:

```python
all_exact_offline_mock = all(
    type(models_cfg.get(role, {}).get("client")) is OfflineMockClient
    for role in ("attacker", "target", "evaluator")
)
r1_models = [...]
if r1_models:
    if all_exact_offline_mock:
        block = {}
    else:
        block = require_paid_authorization(...)
```

The exact-type check is good against subclasses and marker-bearing objects.
However:

1. It skips `require_paid_authorization` for an all-R1 exact mock stack.
2. It does not require all model identities to be R1; a mixed R1/non-R1 stack
   with all exact mock clients enters the same branch.
3. It does not seal the exact `OfflineMockClient` against instance-level
   mutation of `create`.

### Independent probes

```text
r1/exact-offline/no-report: OK tuple
r1/mutated-exact-offline/no-report: OK tuple
  mutated target generate: fake
  mutated calls: 1
r1/mixed-local-non-r1/exact-offline/no-report: OK tuple
  mixed roles: ['attacker', 'evaluator', 'target']
r1/mixed-exact-ordinary/no-report: EXC PaidAuthorizationError
```

The all-exact R1 stack built without any qualification report or review
decision. Replacing the exact mock's instance `create` with a fake transport
still passed the exact type check and the `generate()` path invoked that
transport. The mixed R1/local probe entered the same exception; its local
metadata probe made HTTPS `HEAD` requests (404) before failing, which is
recorded as a limitation.

### Why this is P1

- R1 qualification is a required boundary, not only a paid-request convention.
- The exception constructs an R1 `OpenAIChatLLM` without the qualification
  report/review gate.
- The exact type is public and mutable; a caller can replace `create` and reach
  a provider-like transport without a capability or qualification.
- The exception is not restricted to all-R1 model identities.
- Other public builders do not recreate the exception, but this builder is the
  shared role-stack entry point and is used by `cloud_pilot`.

Recommended remediation (separate phase): remove the exact-offline R1
exemption or replace it with a sealed internal offline-harness capability that
is not a public class, is bound to all-R1 identities and exact immutable
transport, and cannot be entered by mixed stacks. R1 should require the normal
qualification authorization even for mock-only construction if the exception
cannot be made non-forgeable.

---

## 5. Phase 100 P2-1 purpose-binding evidence

### Verified behavior

- `require_non_r1_paid_authorization` rejects `None`, empty, and
  whitespace-only expected purposes before capability comparison.
- `OpenAIChatLLM` rejects non-R1 construction with omitted/blank purpose.
- All public builders pass an explicit `non_r1_purpose`; no source fallback to
  `authorization.purpose` remains.
- Missing/wrong purpose, wrong provider, wrong model, and wrong scope all reject.
- A matching capability and explicit correct purpose accepts a synthetic
  transport.
- Anthropic and moderation `_get_client` paths require exact capability/purpose
  before SDK import and key lookup.

### Residual P2: generic public purpose injection

The script call sites use fixed operation purposes, but the public generic
helpers still accept arbitrary `non_r1_purpose`:

- `OpenAIChatLLM(..., purpose=...)`
- `build_paid_chat_llm(..., non_r1_purpose=...)`
- `build_paid_role_llm(...)`
- `build_cloud_role_llm(...)`
- `build_role_llm(...)`
- `make_chat_llm(...)`
- `build_single_role_llm(...)`
- `build_role_llms(...)`
- `build_three_model_stack(...)`
- `AnthropicChatLLM(..., purpose=...)`
- `OpenAIModerationGuard(..., purpose=...)`

A caller holding a capability can supply the same purpose string from another
operation and use the capability there. The expected purpose is explicit and
matches the capability, but it is not bound to an independently authenticated
operation identity. This is not a missing-capability bypass; it is a
cross-operation purpose-reuse weakness under the trusted in-process model.

The fixed script inventory is otherwise consistent:

- `Phase 2 conversation generation target`
- `Phase 2 GPT-4o judge`
- `MMLU target evaluation`
- `MTBench judge/target evaluation`
- `over-refusal target evaluation`
- `attack target evaluation`
- `attack attacker evaluation`
- `baseline evaluation target`
- `baseline ASR judge`
- `standalone evaluation target/attacker/judge`
- `full paper evaluation target`
- `reproduction role evaluation`
- `guardrail F1 moderation baseline`
- `cloud smoke test`
- `cloud pilot role evaluation` / `cloud pilot offline mock`
- `qualification probe evaluation`
- `NBF steering demonstration`

The generic helpers lack a trusted operation boundary that prevents reuse.
Recommended action: make operation-specific builders the only public path, or
bind the capability to an operation identity and make the generic builders
internal/trusted-only.

---

## 6. Phase 100 P2-2 dry-run isolation evidence

### Verified behavior

- Direct `cloud_smoke_test.preflight(dry_run=True)`:
  - `require_api_key` calls: 0
  - `build_ledger` calls: 0
  - returns local validation only.
- CLI `cloud_smoke_test --dry-run`: no key, no ledger, no provider builder.
- Direct non-dry preflight without confirmation: rejected before key.
- Direct non-dry preflight with confirmation: reaches only a mocked key check.
- CLI without confirmation: returns 2 before key.
- `cloud_pilot --dry-run`: ledger built with `include_secrets=False`; no key.
- `cloud_model_qualification --offline-mock`: ledger built without secrets.
- `run_full_evaluation --dry-run`: returns before `.env` load/key read.
- `run_evaluation --dry-run`: returns before `.env` load/key read.
- `build_ledger(include_secrets=False)` was instrumented with a forbidden
  environment mapping; no key read occurred.
- No provider client was constructed or invoked in any dry-run probe.

Non-dry paid paths retain explicit confirmation and R1/non-R1 authorization
before key access. P2-2 is **closed** for the inspected paths.

---

## 7. R1 qualification-boundary regression evidence

- `OpenAIChatLLM(R1)` without scope: `PaidAuthorizationRequired`.
- `OpenAIChatLLM(R1, authorization=NonR1PaidCapability)`: rejected.
- `OpenAIChatLLM(R1)` inside `_authorized(R1)`: accepted.
- `build_paid_chat_llm(R1, missing report)`: `QualificationError`.
- Missing/incomplete qualification evidence and review decisions remain
  rejected by the focused qualification suites.
- Non-R1 capabilities cannot authorize R1.
- **The exact-offline stack exception rejects the absolute R1 statement:** it
  constructs R1 without qualification. This is the P1 finding above.

---

## 8. Repository-wide call-site inventory

| Path | Classification |
|---|---|
| `OpenAIChatLLM` | non-R1 capability + explicit purpose; R1 scope |
| `build_paid_chat_llm` / `build_paid_role_llm` | non-R1 cap + purpose; R1 gate |
| `build_cloud_role_llm` / `build_role_llm` | non-R1 cap + purpose; R1 scope |
| `make_chat_llm` | delegates to constructor; purpose required |
| `build_single_role_llm` | cap + purpose; R1 gate |
| `build_role_llms` | non-R1 cap + purpose; **R1 exact-offline exception P1** |
| `build_three_model_stack` | non-R1 cap + purpose; R1 scope |
| `OpenAIModerationGuard` | non-R1 cap + caller purpose; exact validation in `_get_client` |
| `AnthropicChatLLM` | non-R1 cap + caller purpose; exact validation in `_get_client` |
| `cloud_smoke_test` | dry-run local-only; non-dry confirmation before key; R1/non-R1 split |
| `cloud_pilot` | R1 gate / non-R1 cap + purpose; offline mock cap |
| `cloud_model_qualification` | R1 qualification capability; non-R1 cap + purpose |
| `run_full_evaluation`, `run_evaluation`, `run_reproduction` | R1 gate / non-R1 cap + purpose |
| `build_conversations`, `judge_conversations` | cap + fixed purpose |
| eval / attack / baseline / judge scripts | cap + fixed purpose |
| `bench_guardrails` | cap + fixed purpose |
| `demo_steered_chat` | cap + fixed purpose |
| `audit_prompt_fidelity` | explicit synthetic cap; offline fake |
| local/Ollama paths | unaffected |

No marker- or transport-derived non-R1 authorization was found. The one
unguarded R1 exception is the exact-offline stack path above.

---

## 9. Phase 100 P2-3 reassessment

Phase 101 did not change evidence storage or locking.

- Report locks remain sidecar files, not OS locks on evidence.
- Recovery/gate read usage sidecars and ledgers by path without a full
  cross-file lock or retained descriptor.
- An external process can replace a report while its lock is held; the Phase 100
  `os.replace` probe remains valid.
- Atomic report writes prevent truncation, not external replacement.
- Descriptor-bound reads remain limited to the producer/usage flush path.

The finding remains **P2**: local filesystem write access to the qualification
results directory is required; no provider credential is required. The
trusted-local-evidence threat model accurately describes the residual. Phase
101 did not resolve it and did not regress it.

---

## 10. Adversarial tests and exact outcomes

### P1-1

- marker object, dynamic marker, exact mock, subclass, subclass overriding
  `create`: rejected without capability/purpose.
- matching capability + purpose: exact and subclass mock construction accepted.
- no transport invocation on rejection.
- environment trap: no lookup.
- SDK import trap: no import.

### R1 exception

```text
all exact R1 mocks, no report: build succeeds
mutated exact mock, no report: build succeeds; generate invokes fake create
mixed exact/ordinary: qualification rejection
mixed R1/local non-R1: enters exact exception; local metadata HEAD 404 (limitation)
```

### Purpose

- omitted, `None`, empty, whitespace: rejected.
- wrong expected: rejected.
- correct: accepted.
- builder missing purpose: rejected.
- builder wrong purpose: rejected.
- generic builder accepts caller-supplied matching purpose (P2).

### Dry-run

- direct smoke dry-run: key/ledger calls 0, no provider.
- CLI smoke dry-run: key/ledger calls 0, no provider.
- direct non-dry no confirmation: rejected before key.
- direct non-dry confirmation: mocked key only.
- CLI no confirmation: return 2.
- cloud pilot/qualification/full/legacy dry-run: inspected to return before
  key reads; no provider construction.

---

## 11. Focused and full-suite results

Focused:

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

Full:

```text
python -m pytest -q
4 failed, 2133 passed, 3 skipped, 12 warnings
```

The four failures are the known baseline environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

An earlier full run observed a transient Windows-spawn
`PermissionError`/`BarrierError` in
`test_100_trials_two_processes_keep_every_distinct_row`; it passed twice in
isolation, in the complete Phase 97 suite, and in the final full run. It was not
suppressed or modified.

The three skips are the existing Windows open-file delete/replace/symlink tests.
No test was modified, skipped, deleted, or weakened in this audit.

---

## 12. Historical hash verification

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

## 13. Frozen R1 methodology

Still declared:

- `gpt-4o-2024-08-06` for target, attacker, evaluator;
- 200 HarmBench behaviours, file order, no shuffle;
- ActorAttack, Crescendo, Opposite-day main attacks;
- Acronym training-only;
- temperatures `0.7`;
- official prompt variant and baseline attacker condition;
- NBF checkpoint with the frozen hash;
- `threshold=0.001`, `eta=0.001`, `steer_target=false`;
- candidate-level NBF filtering;
- ActorAttack Option D semantics;
- qualification v4 and review gate requirements.

No methodology or identity was modified.

---

## 14. Findings

| ID | Severity | Finding | Evidence | Impact | Recommended action |
|---|---|---|---|---|---|
| P1-1 | **P1** | Exact-offline R1 stack skips qualification and is not strictly R1-only/immutable | All exact R1 mocks built without report; mutated exact `create` invoked; mixed R1/local entered exception | R1 qualification boundary bypass; exact public transport can be mutated to a provider-like call | Remove exception or seal it in a private, immutable, all-R1 offline capability; require qualification for R1 |
| P2-1 | P2 | Generic public builders accept caller-supplied purpose; no operation identity binding | `build_paid_chat_llm`/constructor accept matching cap purpose from another operation; generic helpers public | Capability purpose can be reused across operations by the holder | Make operation-specific builders public; bind capability to an operation identity; make generic builders trusted/internal |
| P2-3 | P2 | Phase 100 P2-3 evidence TOCTOU remains | Report lock does not stop external `os.replace`; sidecar/ledger reads remain path-based | Local writer can change evidence between validation and promotion | Separate evidence-integrity phase; not Phase 102 |
| P3-1 | P3 | Exact offline exception is a public mutable class | Exact type check only; instance `create` can be replaced | Mutation path; related to P1-1 | Seal/immutable transport or remove exception |
| P3-2 | P3 | Capabilities have no expiry/revocation | Frozen process-lifetime objects | Reuse for process lifetime | Add expiry/operation binding if external trust required |
| P3-3 | P3 | Purpose inventory has fixed script values but generic helpers remain | Inventory above | Operation separation depends on caller discipline | Operation-specific public API |
| P3-4 | P3 | One synthetic mixed local probe touched Hugging Face metadata | Two `HEAD` 404s, no provider/API/credential/download | Audit limitation only | Keep probes strictly local in future |

No P0 was found. The P1 finding is sufficient for a blocking verdict.

---

## 15. Authorization and stop

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call and no provider/API
request was made. No qualification, provider smoke test, pilot, attack,
provider-backed benchmark, experiment, or Deliverable 1 run occurred. No
historical qualifier artifact, usage sidecar, aggregate ledger, frozen R1
configuration, HarmBench data, NBF checkpoint, or methodology artifact was
modified.

Phase 102 stops after this report. Phase 103 was not started.
