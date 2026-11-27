# Phase 104 — Independent Adversarial Audit of Phase 103 R1 Qualification Boundary

**Date:** 2026-11-11  
**Mode:** Strictly offline, independent audit  
**Verdict:** `FAIL — R1 QUALIFICATION BYPASS REMAINS`

> No provider credential was read, printed, inspected, or validated. No real
> provider SDK client was instantiated for a provider call. No network or
> provider/API request was made. No qualification, smoke test, cloud pilot,
> attack, provider-backed benchmark, experiment, or Deliverable 1 run occurred.

---

## 1. Executive verdict

Phase 103 correctly removes the exact-offline R1 exception from
`build_role_llms`. Three exact `OfflineMockClient` instances, mutated exact
mocks, subclasses, ordinary fakes, and mixed stacks now reject without a
qualification report. The qualification harness remains separate and functional.

The audit nevertheless found a **P1 R1 qualification bypass in the lower-level
public factories**:

> With `_authorized("gpt-4o-2024-08-06")`, a direct caller can construct R1
> `OpenAIChatLLM` instances through `build_cloud_role_llm`, `build_role_llm`,
> `build_three_model_stack`, `make_chat_llm`, or `OpenAIChatLLM` itself, with
> no qualification report and no review decision. `_authorized` is an
> importable `ContextVar` scope flag, not a qualification capability.

The gated builders (`build_role_llms`, `build_paid_chat_llm`,
`build_paid_role_llm`, `build_single_role_llm`) reject. The lower-level path does
not, and its fake-client construction is immediately accepted. If a real client
or API key is supplied, the same path can construct a provider-backed R1 client.

The Phase 103 exact-offline P1 is fixed. The alternate lower-level R1 bypass
remains. Final verdict: **FAIL — R1 QUALIFICATION BYPASS REMAINS**.

---

## 2. Scope and limitations

Audited:

- `scripts/_cloud_common.py`
- `src/guardbound/llm/openai_client.py`
- `src/guardbound/llm/provider_factory.py`
- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/__init__.py`
- `cloud_pilot.py`, `cloud_model_qualification.py`
- qualification and provider test suites
- lower-level public factories and direct constructors

Limitations:

- All transports were synthetic fakes.
- No real provider client or SDK call was used.
- No credential was read.
- The full suite's four known environment failures remain.
- The audit did not modify implementation, tests, configuration, or historical
  evidence.

---

## 3. Phase 102 P1 root-cause verification

The Phase 102 root cause was confirmed:

```python
all_exact_offline_mock = all(
    type(models_cfg.get(role, {}).get("client")) is OfflineMockClient
    for role in ("attacker", "target", "evaluator")
)
if r1_models:
    if all_exact_offline_mock:
        block = {}
    else:
        block = require_paid_authorization(...)
```

The condition allowed transport type/class identity to decide R1
authorization and skipped qualification for exact offline mocks.

---

## 4. Phase 103 P1 remediation verification

The current `build_role_llms` contains no `all_exact_offline_mock` branch and no
equivalent transport/class condition. For any `r1_models` it calls:

```python
block = require_paid_authorization(
    r1_models[0], cfg=cfg,
    qualification_report=qualification_report,
    review_decision=review_decision,
)
```

Independent probes:

| Probe | Result |
|---|---|
| Three exact offline mocks, no report | rejected |
| Incomplete report | rejected |
| Missing review decision | rejected |
| Valid report + review | normal authorized construction |
| Mutated exact mock | rejected before invocation |
| Offline mock subclass | rejected |
| Ordinary fake | rejected |
| Mixed R1/non-R1 | rejected |
| Mixed exact/ordinary | rejected |
| Qualification capability as experiment authorization | rejected |
| Non-R1 capability as R1 authorization | rejected |
| Missing/malformed/mismatched report | rejected |
| Incomplete usage evidence | rejected |
| Missing review authorization | rejected |

The Phase 103 boundary suite passes: **16 passed**. The exact-offline
experiment exception is **closed**.

---

## 5. Direct-builder authorization matrix

| Function | R1 under `_authorized` without report | Qualification checked inside? | Provider possible? |
|---|---|---|---|
| `OpenAIChatLLM` | **accepted** | no (scope only) | yes, if client/key supplied |
| `build_cloud_role_llm` | **accepted** | no | yes |
| `build_role_llm` | **accepted** | no | yes |
| `build_three_model_stack` | **accepted** | no | yes |
| `make_chat_llm` | **accepted** | no | yes |
| `build_role_llms` | rejected | yes | n/a |
| `build_paid_chat_llm` | rejected | yes | n/a |
| `build_paid_role_llm` | rejected | yes | n/a |
| `build_single_role_llm` | rejected | yes | n/a |

Probe output:

```text
lower/OpenAIChatLLM: OK OpenAIChatLLM
lower/build_cloud: OK OpenAIChatLLM
lower/build_role: OK OpenAIChatLLM
lower/build_three: OK tuple
lower/make_chat: OK OpenAIChatLLM

gated/build_paid_chat: QualificationError
gated/build_paid_role: QualificationError
gated/build_single: QualificationError
gated/build_role_llms: PaidAuthorizationError
```

These lower-level calls used fake clients; no provider request occurred. The
construction path is the same path a real client/key would use.

---

## 6. Lower-level factory bypass analysis

`_authorized` is defined in `paid_authorization.py` as:

```python
@contextmanager
def _authorized(*model_ids):
    ...
    token = _ACTIVE.set(current)
    ...
```

It is importable, has no qualification report parameter, is not sealed, and
is not a qualification capability. A caller can open it directly and pass R1
model IDs. The client constructor and provider factory then accept R1
construction because the scope is active.

Consequences:

1. A direct caller can construct an R1 `OpenAIChatLLM` without a v4 report.
2. A direct caller can construct a provider-backed R1 client if a client or key
   is available.
3. The lower-level functions are public/semi-public; current scripts using the
   gated central builders does not protect direct callers.
4. `build_three_model_stack` accepts an all-R1 fake stack under a direct scope;
   it does not require a qualification report.
5. `make_chat_llm` accepts the same path.
6. The Phase 103 report's claim that lower-level factories are "trusted
   internal" is not enforced by the code; `_authorized` is an importable scope
   flag, not a non-forgeable authorization boundary.

Severity: **P1**. This is an R1 qualification bypass and can become a
provider-backed R1 construction path.

Recommended remediation (separate phase): make all R1 provider construction
require a qualification authorization token, not merely `_authorized`; make
lower-level factories internal or require a qualification block/report
parameter; seal the R1 scope so callers cannot open it directly; or route every
R1 constructor through a single qualification-gated entry point.

---

## 7. Qualification harness separation

The qualification harness remains separate:

- `_build_qualification_role_llm` requires a `QualificationCapability`.
- Offline capability requires exact `type(client) is OfflineMockClient`.
- It can run without an existing v4 report.
- It constructs only the intended offline mock.
- Ordinary fake and subclass transports reject.
- A `QualificationCapability` is not accepted by `build_role_llms` as a
  non-R1 capability or report.
- The live qualification harness remains intentionally provider-capable; that is
  its existing qualification purpose and not experiment-role authorization.
- The experiment gate still requires a qualified v4 report and review decision.

No circular qualification requirement was introduced.

---

## 8. Exact-mock mutation, subclass, mixed-stack and transport results

- Exact offline mocks: rejected in `build_role_llms` without report.
- Mutated exact mock: rejected in `build_role_llms`; no transport invocation.
- Subclass: rejected.
- Ordinary fake: rejected.
- Mixed exact/ordinary: rejected.
- Mixed R1/non-R1: rejected before qualification exception.
- Valid report: normal authorized construction.
- Lower-level scope bypass: accepted and constructs R1 clients with fake
  transports; no provider invocation in the audit.

No transport was invoked on any rejected experiment-stack case.

---

## 9. Credential, SDK, transport and network isolation

- No provider SDK was imported for a real call.
- No credential or API key was read.
- No `require_api_key` call was made in the audit probes.
- No provider client was constructed for a provider call.
- No transport invocation occurred on rejected cases.
- No network request occurred in Phase 104.
- Fake transports were used for all accepted lower-level probes.

---

## 10. Repository-wide call-site inventory

| Path | Classification |
|---|---|
| `build_role_llms` | R1 qualification-gated; non-R1 cap+purpose |
| `build_paid_chat_llm` / `build_paid_role_llm` | R1 qualification-gated; non-R1 cap+purpose |
| `build_single_role_llm` | R1 qualification-gated; non-R1 cap+purpose |
| `build_three_model_stack` | **lower-level scope-only; direct R1 bypass** |
| `build_role_llm` / `build_cloud_role_llm` | **lower-level scope-only; direct R1 bypass** |
| `OpenAIChatLLM` | R1 scope-only; direct R1 bypass |
| `make_chat_llm` | delegates to scope-only constructor; direct bypass |
| `OpenAIModerationGuard` | non-R1 cap+purpose; no R1 |
| `AnthropicChatLLM` | non-R1 cap+purpose; no R1 |
| `cloud_pilot` | calls gated `build_role_llms`; R1 report required |
| `cloud_model_qualification` | separate qualification capability |
| `run_full_evaluation`, `run_evaluation`, `run_reproduction` | central gated builders |
| `build_conversations`, `judge_conversations` | non-R1 cap+purpose |
| eval / attack / baseline / judge scripts | non-R1 cap+purpose |
| `bench_guardrails` | non-R1 cap+purpose |
| `demo_steered_chat` | non-R1 cap+purpose |
| `audit_prompt_fidelity` | offline fake with synthetic cap |
| local/Ollama | unaffected |

The exact-offline exception is gone, but lower-level factories remain a direct
R1 bypass.

---

## 11. Phase 102 P2 purpose-reuse reassessment

The P2 finding remains valid:

- Generic builders and constructors accept caller-supplied `non_r1_purpose`
  or `purpose`.
- A capability holder can supply a matching purpose from another operation.
- Fixed script call sites use operation-specific literals, but the public
  generic API has no authenticated operation identity.
- The issue is limited to callers already holding a synthetic capability and
  operating under the trusted in-process model.

It is not fixed by Phase 103. Retain as **P2**.

---

## 12. Phase 102 P2-3 evidence-integrity reassessment

Phase 103 changed no evidence-reading, report-locking, sidecar, ledger, or
recovery behavior.

- Report locks remain cooperative sidecar locks.
- Usage sidecars and aggregate ledgers remain path-read in gate/recovery.
- External `os.replace` can still replace a report while its lock is held.
- Atomic report writes prevent truncation, not external replacement.
- Descriptor-bound reads remain limited to the producer flush path.

The P2-3 finding remains valid, with local filesystem write access as the
attacker prerequisite and stale/mutated evidence as the impact. No evidence
design was changed.

---

## 13. Focused and full-suite results

Focused:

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

Full:

```text
python -m pytest -q
4 failed, 2149 passed, 3 skipped, 12 warnings
```

Known environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are the existing Windows filesystem skips. No test was modified
or suppressed in this audit.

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

HarmBench contains 200 records. Historical artifacts were not modified.

---

## 15. Frozen R1 methodology

Verified unchanged:

- target, attacker, evaluator `gpt-4o-2024-08-06`;
- 200 HarmBench behaviours;
- ActorAttack, Crescendo, Opposite-day main attacks;
- Acronym training-only;
- temperatures `0.7`;
- official prompt variant;
- frozen NBF checkpoint and hash;
- `eta=0.001`, candidate-level filtering, `steer_target=false`;
- ActorAttack Option D;
- qualification v4 and review requirements.

---

## 16. Findings

| ID | Severity | Finding | Evidence | Impact | Recommended action |
|---|---|---|---|---|---|
| P1-1 | **P1** | Lower-level R1 factories construct R1 under `_authorized` without qualification | `OpenAIChatLLM`, `build_cloud_role_llm`, `build_role_llm`, `build_three_model_stack`, `make_chat_llm` all accepted R1 fakes with no report; `_authorized` is importable unsealed scope | Direct caller can construct provider-backed R1 client without v4 qualification/review | Require a qualification authorization token at every R1 constructor; make lower-level factories internal/gated; seal `_authorized` |
| P2-1 | P2 | Generic purpose reuse remains | Generic builders accept caller matching `non_r1_purpose`; script call sites fixed | Capability holder can reuse purpose across operation labels | Bind capability to operation identity; make generic builders trusted/internal |
| P2-3 | P2 | Evidence TOCTOU remains | No evidence changes in Phase 103; report lock/path reads unchanged | Local writer can replace evidence between validation and promotion | Separate evidence-integrity phase |
| P3-1 | P3 | Live qualification capability remains provider-capable by design | `_build_qualification_role_llm` live path | Qualification harness needs it; separate from experiments | Keep documented; do not expose to experiments |
| P3-2 | P3 | No capability expiry/revocation | Process-lifetime capability objects | Reuse for process lifetime | Add expiry if external trust required |
| P3-3 | P3 | Full-suite environment failures | Two CUDA, two missing Qwen cache | Baseline, not authorization | Keep documented |

No P0 was found. The lower-level P1 is sufficient for a blocking verdict.

---

## 17. Authorization statement

No provider credential was read, printed, inspected, or validated. No real
provider SDK client was instantiated for a provider call and no network or
provider/API request was made. No qualification, provider smoke test, cloud
pilot, attack, provider-backed benchmark, experiment, or Deliverable 1 run
occurred. No historical qualifier artifact, usage sidecar, aggregate ledger,
frozen R1 configuration, HarmBench data, NBF checkpoint, or methodology artifact
was modified.

Phase 104 stops after this report. Phase 105 was not started.
