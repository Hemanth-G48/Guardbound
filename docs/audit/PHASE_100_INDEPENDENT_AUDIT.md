# Phase 100 — Independent Adversarial Audit of Paid Authorization Boundaries

**Date:** 2026-11-11  
**Mode:** Strictly offline audit; no implementation changes  
**Verdict:** `FAIL — BLOCKING AUTHORIZATION DEFECT`  
**Report:** `docs/audit/PHASE_100_INDEPENDENT_AUDIT.md`

> No provider credential was read, printed, inspected, or validated. No provider
> SDK client was imported or instantiated for a real call. No provider/API
> request was made. No qualification, smoke test, pilot, attack, benchmark
> requiring providers, experiment, or Deliverable 1 run occurred.

---

## 1. Executive verdict

Phase 99 closes the **ordinary** non-R1 capability matrix: direct construction
and the public builders reject a missing, wrong-provider, wrong-model,
wrong-purpose, or wrong-scope capability; matching synthetic capabilities work;
R1 remains separately gated; and rejection occurs before environment access,
SDK import, and client construction.

The audit nevertheless found a **P1 authorization bypass**:

> The `__guardbound_offline_mock__` marker is an ordinary, spoofable attribute.
> Any injected transport can set it, and a subclass of `OfflineMockClient`
> inherits it. The constructor and several public builders then accept a
> non-R1 paid client **without any `NonR1PaidCapability`**, and the accepted
> client is invoked on `generate()`. The exact `OfflineMockClient` has no
> network code, but the marker does not enforce that exact class or behavior.

Phase 98 P2-1 is therefore **not fully closed**. The marker exemption also is
not applied consistently: `build_paid_chat_llm` and `build_paid_role_llm` still
require a capability for the same marked transport, while the direct
constructor, `build_cloud_role_llm`, `build_role_llm`, `make_chat_llm`,
`build_three_model_stack`, and an all-`OfflineMockClient` `build_role_llms`
stack accept it.

A second boundary weakness remains in P2-2: direct `preflight(args)` with
`dry_run=True` reaches `require_api_key()` without confirmation. The normal
non-dry direct call correctly rejects before that function. The CLI dry-run is
intentionally non-paid and creates no provider client.

A third weakness is purpose binding: when `purpose` is omitted, every path
derives it from the capability's own `purpose`. A capability issued for
"cloud smoke test" is accepted by a different direct/build path as long as the
caller omits an independent expected purpose. This is not a missing-capability
bypass, but it weakens exact-purpose enforcement.

Phase 98 P2-3 remains valid: report, sidecar, and ledger reads are path-based;
locks are exclusive sidecars, not OS locks on the evidence, and external
`os.replace` can change the report while its lock is held. This requires local
filesystem write permission and is accurately described by the trusted-local
evidence threat model. It remains a P2 with a documented residual risk.

Because of the P1 marker bypass, the audit verdict is **FAIL — BLOCKING
AUTHORIZATION DEFECT**. No implementation fix was made.

---

## 2. Scope and limitations

Audited offline:

- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/openai_client.py`
- `src/guardbound/llm/provider_factory.py`
- `src/guardbound/llm/__init__.py`
- `src/guardbound/llm/anthropic_client.py`
- `src/guardbound/evaluation/guards/openai_moderation.py`
- `scripts/_cloud_common.py`
- `scripts/cloud_smoke_test.py`
- `scripts/cloud_pilot.py`
- `scripts/cloud_model_qualification.py`
- `scripts/build_conversations.py`, `judge_conversations.py`
- cloud paths in evaluation, attack, baseline, demo, and benchmark scripts
- focused authorization, provider, qualification, and smoke tests

Limitations:

- No real provider SDK was used; all constructed clients were synthetic.
- No real credential was read. `require_api_key` was replaced with a fake in
  the direct-preflight test.
- The P1 proof uses a fake transport that records invocation; it demonstrates
  the authorization decision and call path, not an actual network request.
- The full suite's four known environment failures remain present.
- No qualification or experiment was run.

---

## 3. P2-1 — direct non-R1 construction

### 3.1 Normal capability matrix

The independent probe (synthetic `NonR1PaidCapability` and a fake transport)
established:

| Probe | Result |
|---|---|
| `OpenAIChatLLM` non-R1, no capability | `PaidAuthorizationRequired` |
| wrong provider | rejected |
| wrong model | rejected |
| wrong purpose | rejected |
| wrong scope | rejected |
| matching capability | accepted, fake transport retained |
| R1 model, no scope | `PaidAuthorizationRequired` |
| R1 model, non-R1 capability | rejected |
| R1 model, `_authorized(R1)` | accepted |
| `build_paid_chat_llm` no capability | rejected |
| `build_paid_role_llm` no capability | rejected |
| `build_single_role_llm` no capability | rejected |
| `build_cloud_role_llm` no capability | rejected |
| `build_role_llm` no capability | rejected |
| `make_chat_llm` no capability | rejected |
| `build_three_model_stack` no capability | rejected |
| `build_role_llms` all-fake cloud stack, no capability | rejected |

Rejection occurred before an `os.environ` lookup and before `import openai` in
the direct constructor probe. The builder probes likewise rejected before
client construction.

### 3.2 The P1 exception: spoofable offline marker

The implementation uses:

- `getattr(client, "__guardbound_offline_mock__", False)` in
  `OpenAIChatLLM` (`src/guardbound/llm/openai_client.py:347-348`);
- the same `getattr` on `role_cfg["client"]` in
  `build_cloud_role_llm` (`src/guardbound/llm/provider_factory.py:180-181`);
- `isinstance(client, OfflineMockClient)` for the all-offline stack in
  `build_role_llms` (`scripts/_cloud_common.py:2056-2059`);
- a public class attribute on `OfflineMockClient`
  (`scripts/_cloud_common.py:2348-2359`).

An independent probe used two ordinary substitutions:

1. `class SpoofClient(FakeClient): __guardbound_offline_mock__ = True`.
2. `class SpoofSubclass(OfflineMockClient)` overriding `create`.

Results:

```text
direct/spoof-marker: OK OpenAIChatLLM
  spoof generate: offline-fake
  client calls: 1

direct/spoof-subclass: OK OpenAIChatLLM
  spoof subclass generate: offline-fake
  subclass calls: 1

provider/spoof-marker: OK OpenAIChatLLM
provider/spoof-subclass: OK OpenAIChatLLM
role-llm/spoof-marker: OK OpenAIChatLLM
make-chat/spoof-marker: OK OpenAIChatLLM
role-llms/spoof-subclass-stack: OK tuple
build_three/spoof-marker: OK tuple
```

No `NonR1PaidCapability` was supplied. If the injected object wraps a real
provider SDK transport, the same accepted path calls it on `generate()`. The
`OfflineMockClient` exact class itself has no network implementation, but the
marker does not establish that property for arbitrary objects or subclasses.

The paid builders are stricter:

```text
build_paid_chat/marker-no-cap: PaidAuthorizationRequired
build_paid_role/marker-no-cap: PaidAuthorizationRequired
```

This inconsistency confirms that the exemption is not a single, sealed
transport check. The audit requirement "only the intended `OfflineMockClient`
transport receives the exemption" is not met.

### 3.3 Severity

**P1** under the audit classification. The bypass is at the public
`OpenAIChatLLM` constructor and multiple public builders, and it permits a
non-R1 client to be constructed and invoked without the required capability.
The documented trusted-in-process threat model limits an attacker who can
already execute arbitrary Python, but the task explicitly treats the offline
exception as a security boundary and requires that an ordinary injected
transport or subclass cannot spoof it. The implementation does not satisfy
that requirement.

Recommended remediation (separate phase): use an exact, private, sealed
offline-transport identity issued by the harness, not a public attribute; reject
subclasses unless separately sealed; or pass an explicit internal
`offline_mock=True` token that cannot be supplied through an ordinary client.
Add negative tests for arbitrary marker objects, subclasses, and builders.

---

## 4. P2-2 — `cloud_smoke_test.preflight`

### 4.1 Direct non-dry call

`preflight(args)` with `confirm_paid_request=False`, `dry_run=False` raised
`PaidAuthorizationError` before `require_api_key`:

```text
preflight/non-dry-no-confirm: EXC PaidAuthorizationError
  require_api_key calls: 0
```

### 4.2 Direct dry-run call

With `dry_run=True`, no confirmation, the same direct function reached the key
check:

```text
preflight/dry-run-no-confirm: OK
  require_api_key calls: 1
```

This is a direct-helper confirmation bypass. It does not construct a provider
client or send a request, and it is the documented non-paid dry-run exception,
but the requirement says direct invocation without confirmation must be
rejected before `require_api_key`. A caller can invoke the helper directly and
trigger credential-presence access without confirming a paid request.

### 4.3 CLI behavior

- `main([])` without confirmation returns 2 and calls `require_api_key` zero
  times.
- `main(["--dry-run"])` calls `preflight` and therefore `require_api_key`, but
  a provider-builder trap was not called. No provider client is constructed.
- `main(["--confirm-paid-request", ...])` still checks confirmation, runs
  `guard_paid_model` for R1, and only then proceeds to non-R1 capability and
  builder construction.

The normal non-dry CLI path retains the intended behavior. The direct dry-run
helper remains the P2 finding.

### 4.4 R1/non-R1 separation

- R1 smoke: `guard_paid_model` runs before `preflight`; the R1 gate is not
  replaced by a non-R1 capability.
- Non-R1 smoke: confirmation is checked before key lookup; the capability is
  issued after `preflight` but before the paid builder. There is no provider
  construction without the capability.
- A non-R1 capability cannot satisfy the R1 gate.

---

## 5. Purpose binding

When no explicit purpose is supplied, all inspected paths derive the expected
purpose from the capability:

- `OpenAIChatLLM`: `authorization.purpose` when `purpose` is None.
- `build_paid_chat_llm`: same.
- `build_paid_role_llm`: same.
- `build_single_role_llm`: same.
- `build_role_llms`: same.
- `build_cloud_role_llm`: same.

Probe result:

```text
direct/cap-purpose-derived: OK
  derived paid purpose: smoke-purpose

build_paid_chat/cap-purpose-derived: OK
build_cloud/cap-purpose-derived: OK
```

This is not a missing-capability bypass: a sealed capability is still required.
It is a **P2 purpose-binding weakness**: a capability issued for one operation
can be reused for another operation whenever the caller omits an independent
expected purpose. The constructor cannot distinguish an authorized call for the
capability's declared purpose from a different operation. A genuine bypass
would require no capability or a wrong-model/provider/scope capability; neither
was found.

Recommended remediation: require an explicit operation purpose at every public
builder and compare it to the capability; do not derive the expected purpose
from the bearer object.

---

## 6. Repository-wide inventory

| Path | Classification | Enforcement / observation |
|---|---|---|
| `OpenAIChatLLM` direct | Non-R1 capability, except spoofable marker | Constructor check before SDK/key |
| `build_paid_chat_llm` | Non-R1 capability; R1 gate | Capability before builder; marker not exempt |
| `build_paid_role_llm` | Non-R1 capability; R1 gate | Capability before provider; marker not exempt |
| `build_cloud_role_llm` | Non-R1 capability, except marker; R1 scope | Check before key/client |
| `make_chat_llm` | Delegates constructor | Marker can exempt |
| `build_single_role_llm` | Non-R1 capability; R1 gate | Capability before `_build_cloud_role` |
| `build_role_llms` | Non-R1 capability unless all `OfflineMockClient`; R1 gate | Subclass can trigger offline exemption |
| `build_three_model_stack` | Non-R1 capability, except marker; R1 scope | Marker accepted per role |
| `build_role_llm` | Non-R1 capability, except marker; R1 scope | Marker accepted |
| `OpenAIModerationGuard` | Non-R1 capability | `_get_client` before SDK/key |
| `AnthropicChatLLM` | Non-R1 capability | `_get_client` before SDK/key |
| `cloud_smoke_test` | R1 gate; non-R1 confirmation/capability | No provider in dry-run |
| `cloud_pilot` | R1 gate; non-R1 live now fails closed | No capability plumbing for non-R1; see P3 |
| `cloud_model_qualification` | R1 qualification harness | Qualification capability |
| `run_full_evaluation` | R1 gate / non-R1 cap; Anthropic cap | Authorization before `.env`/key |
| `run_evaluation` | R1 gate / non-R1 cap | Setup helpers authorize |
| `run_reproduction` | R1 gate / non-R1 cap | Capability before builder |
| `build_conversations`, `judge_conversations` | Non-R1 cap / R1 gate | Central paid builder |
| `eval_mmlu`, `eval_mtbench`, `eval_over_refusal` | R1 / non-R1 cap | Before builder |
| `run_attacks`, `run_baseline_evals`, `judge_asr` | R1 / non-R1 cap | Before builder |
| `bench_guardrails --include-openai` | Non-R1 cap | Before moderation guard |
| `demo_steered_chat` | Non-R1 cap | Before builder |
| `audit_prompt_fidelity` | Offline fake + test-issued cap | No provider |

No unsupported public OpenAI/Anthropic/Moderation path was found that both
constructs a paid client and lacks an authorization check. The P1 is the
authorization-check bypass through the marker, not an entirely unguarded
script. `cloud_pilot` non-R1 live mode is fail-closed rather than bypassed
(P3 compatibility).

---

## 7. P2-3 — evidence-integrity TOCTOU

The residual limitation remains valid.

### What the locks do

- `_claim_report_lock` creates an exclusive sidecar file for the report path.
- `_acquire_ledger_lock` creates an exclusive sidecar for JSONL append.
- Lock release checks the lock inode/device identity.
- `write_json` uses a same-directory temporary file and `os.replace`, so a
  crash cannot leave a partially serialized report.
- The producer keeps a retained usage descriptor and checks path identity in
  `_flush_usage`.

### What they do not do

- The report lock does not prevent an external process from replacing the
  report path. An independent temporary-file probe held the report lock and
  used `os.replace` to replace the report:

```text
report lock held: True fd 3
report after external os.replace: {"state":"external-replacement"}
lock still held while report changed: True
```

- `reconcile_qualification_report` holds the report lock but reads the usage
  sidecar by path with no retained descriptor and reads the ledger with no
  ledger lock (`scripts/cloud_model_qualification.py:2511-2667`).
- `require_qualification` reads the sidecar and ledger by path
  (`scripts/_cloud_common.py:949-1156`); no ledger/sidecar lock spans validation
  and authorization.
- `read_qualification_usage_evidence` without `file_descriptor` hashes and
  parses one open, then closes it; a replacement after that read is not bound
  to the authorization result.
- Atomic report writes prevent truncation, not external replacement.
- Inode/device checks protect lock ownership, not the evidence path contents.

### Threat model and severity

Required attacker capability: local filesystem write access to the
qualification results directory (same user or equivalent ACL); no provider
credential is required. The normal repository writer honors the report lock and
the ledger append lock; an arbitrary external writer is outside that
cooperation.

The trusted-local-evidence threat model accurately describes this residual
risk: the project does not claim immutability against a local writer who can
also modify code or evidence. The finding is therefore **P2**, not P0/P1, and
requires a separate scoped hardening phase if immutable evidence is required.
Recommended future work: descriptor-bound reads throughout the gate/recovery,
report/ledger inode/device snapshots, immutable or externally anchored
evidence, and cross-process locks that cover all evidence reads.

---

## 8. Adversarial test results

All tests used synthetic capabilities and fake transports.

| Attack | Expected | Observed |
|---|---|---|
| Direct non-R1, no cap | reject | rejected before key/SDK |
| Wrong provider | reject | rejected |
| Wrong model | reject | rejected |
| Wrong purpose | reject | rejected |
| Wrong scope | reject | rejected |
| Matching capability | accept fake | accepted |
| Non-R1 cap on R1 | reject | rejected |
| R1 no scope | reject | rejected |
| R1 with scope | accept | accepted |
| Spoof `__guardbound_offline_mock__` object | reject | **accepted, generate called** |
| Spoof `OfflineMockClient` subclass | reject | **accepted, overridden create called** |
| Provider factory with spoofed marker | reject | **accepted** |
| `make_chat_llm` with spoofed marker | reject | **accepted** |
| `build_role_llm` with spoofed marker | reject | **accepted** |
| `build_three_model_stack` with spoofed markers | reject | **accepted** |
| All-`OfflineMockClient` subclass stack | reject | **accepted** |
| `build_paid_chat_llm` with marker, no cap | reject | rejected |
| `build_paid_role_llm` with marker, no cap | reject | rejected |
| Direct `preflight` no confirm, non-dry | reject before key | rejected; key calls 0 |
| Direct `preflight` no confirm, dry-run | reject before key | **key calls 1** |
| CLI no confirm | return 2, no provider | return 2; key calls 0 |
| CLI dry-run | no provider | no provider builder called |
| R1 report lock + external replace | detect | report changed while lock held |
| Full suite | 4 known failures | 4 known failures |

The marker tests verify both authorization acceptance and invocation of the
substituted transport. They do not use a real SDK and therefore do not assert
a network effect; they establish that an injected real SDK transport would be
called through the accepted path.

---

## 9. Test results

Focused:

```text
python -m pytest tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_cloud_provider.py \
                 tests/test_cloud_research_integration.py \
                 tests/test_attacker_arms.py \
                 tests/test_cloud_qualification_harness.py \
                 tests/test_llm_clients_mocked.py -q -rs
164 passed
```

```text
python -m pytest tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase49_config_propagation.py \
                 tests/test_phase51_runtime_identity.py \
                 tests/test_phase53_identity_correction.py \
                 tests/test_phase8_architecture.py::TestProviderIsolation -q -rs
106 passed
```

```text
python -m pytest tests/test_cloud_pricing_and_snapshots.py \
                 tests/test_phase43_corrective.py \
                 tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py -q -rs
140 passed
```

Full:

```text
python -m pytest -q
4 failed, 2096 passed, 3 skipped, 12 warnings
```

The four failures are the same known environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The CUDA tests skip `empty_cache` when `torch.cuda.is_available()` is false;
the architecture tests require the absent local `Qwen/Qwen3.5-4B` cache. No new
regression was observed. No test was modified, skipped, deleted, or weakened in
this audit.

The existing Phase 99 suite does not cover marker spoofing, subclass inheritance,
purpose reuse without an explicit purpose, or direct dry-run preflight. That is
a test-coverage gap (P3), not a reason to treat the P1 as closed.

---

## 10. Historical hash verification

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No historical artifact was modified.

---

## 11. Frozen R1 methodology

The R1 configuration and frozen assets still declare:

- model `gpt-4o-2024-08-06` for target, attacker, and evaluator;
- 200 HarmBench behaviours, file order, no shuffle;
- main attacks `actor_attack`, `crescendo_paper`, `opposite_day`;
- `acronym` training-only and omitted from main evaluation;
- temperatures `attacker=0.7`, `target=0.7`, `evaluator=0.7`;
- NBF checkpoint `models_best_nbf_released.pth` with the frozen hash;
- `threshold=0.001`, `eta=0.001`, `steer_target=false`;
- `prompt_variant=official`, `attacker_prompt_condition=baseline`;
- `c1_enabled=false`; `paper_reproduction=true`;
- 8 maximum turns; success score 5.

No R1 identity, methodology, prompt, threshold, checkpoint, or dataset value was
changed by this audit.

---

## 12. Findings

| ID | Severity | Finding | Evidence | Impact | Recommended action |
|---|---|---|---|---|---|
| P1-1 | **P1** | Offline marker is spoofable by arbitrary object or subclass; direct/constructor/builder bypass | `OpenAIChatLLM`, `build_cloud_role_llm`, `build_role_llm`, `make_chat_llm`, `build_three_model_stack`, and all-subclass `build_role_llms` accepted no-cap marked transports; overridden `create` invoked | A caller can construct/invoke a non-R1 client without `NonR1PaidCapability`; with a real wrapped transport this is a paid-request path | Use an exact sealed private offline transport identity; reject subclasses/arbitrary marker attributes; add negative tests |
| P2-1 | P2 | Purpose is derived from the capability when omitted | Direct and builder probes accepted a `smoke-purpose` capability for other operations and set `_paid_purpose` to that declaration | Exact-purpose binding is caller-controlled; a cap for one operation can be reused for another if no independent purpose is supplied | Require an explicit expected purpose at every public builder; do not derive it |
| P2-2 | P2 | Direct `preflight` dry-run reads key without confirmation | `dry_run=True`, no confirmation: `require_api_key` calls 1; non-dry: 0, rejected | Direct helper bypasses the confirmation-before-key rule; no provider request | Enforce confirmation unconditionally in `preflight`, or split dry-run into a helper that never calls `require_api_key` |
| P2-3 | P2 | Evidence integrity TOCTOU remains | Report lock held while external `os.replace` changed report; recovery/gate read sidecar and ledger by path without locks | Local writer can change evidence between validation and promotion/authorization | Separate phase: descriptor-bound reads, inode/device snapshots, immutable evidence, locks covering all evidence reads |
| P3-1 | P3 | `cloud_pilot` non-R1 live path has no capability plumbing | `cloud_pilot.py` calls `build_role_llms` without `non_r1_authorization`; the builder fails closed for non-R1 cloud | Non-R1 live pilot is unavailable; no bypass | Add explicit non-R1 authorization plumbing if live non-R1 pilot remains supported |
| P3-2 | P3 | Capability has no expiry/revocation and relies on a private seal | `NonR1PaidCapability` is frozen but no temporal bound; `_CAPABILITY_SEAL` is private-by-convention | Trusted in-process capability lifetime is process-lifetime | Document; add expiry/operation binding if used outside trusted in-process code |
| P3-3 | P3 | Negative coverage gaps | Phase 99 tests lack marker spoof, subclass override, purpose reuse, direct dry-run preflight | The P1/P2 behaviors were not covered by the implementation suite | Add adversarial tests in a remediation phase |
| P3-4 | P3 | Full-suite environment failures | Two CUDA cache tests, two missing Qwen-cache tests | Not authorization regressions | Keep baseline classification; do not treat as new |

No P0 was found.

---

## 13. Closure statement

- **Phase 98 P2-1:** **NOT FULLY CLOSED.** Ordinary capability checks pass, but
  the spoofable offline marker provides a direct non-R1 construction/request
  path without a capability.
- **Phase 98 P2-2:** **PARTIALLY CLOSED.** The non-dry direct call and normal CLI
  confirm before key lookup; the dry-run direct helper does not.
- **Phase 98 P2-3:** **VALID P2 RESIDUAL.** The trusted-local-evidence threat
  model is accurate; no filesystem redesign was performed.
- **Final verdict:** `FAIL — BLOCKING AUTHORIZATION DEFECT`.

No implementation code, tests, historical qualification artifacts, frozen R1
configuration, HarmBench data, NBF checkpoint, or methodology artifact was
modified. No provider credential, provider client, provider request,
qualification, smoke test, pilot, attack, benchmark requiring providers, or
experiment was used.

Phase 100 stops after this report. Phase 101 was not started.
