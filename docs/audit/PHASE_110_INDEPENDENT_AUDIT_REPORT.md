# Phase 110 — Independent Adversarial Audit of Phase 109 Authorization Boundaries

**Verdict: FAIL — P1 DIRECT-CONSTRUCTION AND QUALIFICATION-TRANSPORT BYPASSES**

Phase 109 does close the Phase 108 public-factory qualification-context bypass: public factories reject qualification tokens and context, and the normal experiment path requires mandatory evidence and identity. It does **not** establish genuinely gate-owned authorization. A caller can construct `R1ExperimentAuthorization` directly with the imported `_GATE_SEAL` and synthetic but internally valid evidence, and use it through `OpenAIChatLLM` or `build_cloud_role_llm` without `require_paid_authorization` ever running. Separately, the qualification probe checks `type(client) is OfflineMockClient` but does not freeze the transport: a mutated exact `OfflineMockClient` is accepted, and its replaced completions object executes.

This was an offline, read-only audit. No source, test, configuration, historical evidence, or frozen methodology file was modified. No provider credential, SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Executive verdict

| Area | Result |
|---|---|
| Phase 108 public-factory qualification-context bypass | **Closed** |
| Phase 108 direct registration-helper bypass | **Closed** (issuer/registry/register removed) |
| Genuine gate-owned R1 authorization | **FAIL** — direct dataclass construction with valid evidence is usable without the gate |
| Mandatory model/role/config/report/review/run binding | **Holds** for tested paths |
| Public qualification isolation | **Holds** — public factories reject token/context |
| Qualification transport integrity | **FAIL** — exact `OfflineMockClient` type is mutable; replaced transport executes |
| Overall | **FAIL — P1** |

The two findings below are reproducible without provider access or credentials.

---

## 2. Phase 108 P1-1 closure verification

### What Phase 109 removed correctly

- `_issue_r1_experiment_authorization` is absent.
- `_register_r1_experiment_authorization` is absent.
- `_ISSUED_R1_AUTHORIZATIONS` and the registry are absent.
- Authorization is constructed in `scripts/_cloud_common.py:1851` after the central gate’s report/usage/ledger/review checks.
- `require_r1_experiment_authorization` requires mandatory expected model, role, config, role-config, report, review, and run identities.
- `_revalidate_authorization_evidence` re-reads report/review paths and recomputes report hash, review hash, run id, config hash, and role-config hash.
- Post-gate report mutation is detected.
- Copies, deep copies, and serialization raise `TypeError`.
- The old direct-registration exploit no longer exists.

These are real improvements over Phases 107–108.

### Reproduced P1 — direct authorization construction with valid evidence

`R1ExperimentAuthorization` remains an ordinary public dataclass constructor. Its only provenance check is:

```python
if self._seal is not _GATE_SEAL:
    raise TypeError(...)
```

`_GATE_SEAL` is an importable module attribute. The constructor does not invoke `require_paid_authorization` or any gate-owned issuance operation. The leaf revalidation later validates evidence, but that is **evidence-bound authorization**, not proof that the central gate issued the object.

Reproduction used a synthetic v4 report from the test fixture, a valid configuration snapshot, correct config/report/run/role hashes, and the imported seal:

```python
auth = R1ExperimentAuthorization(
    model="gpt-4o-2024-08-06",
    role="target",
    config_sha256=canonical_config_sha,
    role_config_sha256=role_config_sha256(cfg["models"]["target"]),
    qualification_report_sha256=sha256_of(report),
    review_decision_sha256=None,
    run_id="20260101T000000Z",
    report_path=str(report),
    review_path=None,
    cfg_snapshot=cfg,
    _seal=_GATE_SEAL,
)
```

Observed:

| Path | `require_paid_authorization` called? | Result |
|---|---|---|
| Direct auth → `OpenAIChatLLM` | **No** | **ALLOWED** |
| Direct auth → `build_cloud_role_llm` | **No** | **ALLOWED** |
| Fabricated evidence | No | rejected at leaf |
| Report mutated after construction | No | rejected at leaf |

The direct object is usable because the leaf reruns the qualification/review validators. That makes it evidence-equivalent, but it is **not gate-owned**. The explicit Phase 110 requirement asks whether authorization can be constructed and used without invoking `require_paid_authorization`; the answer is **yes**.

**Severity: P1 — gate-provenance bypass.**  
**File/lines:** `src/guardbound/llm/paid_authorization.py:102-158` (public dataclass/seal), `:321-441` (leaf evidence validation), `scripts/_cloud_common.py:1851-1863` (the genuine gate construction site).  
**Root cause:** the constructor is public and gate ownership is enforced only by a module-level seal, not a non-exportable issuance operation.  
**Impact:** a caller with valid or synthetically valid evidence bypasses the central gate entry point. It also makes future gate-only checks easy to miss from the direct path. It does not bypass the current report/review semantic checks because those are duplicated at the leaf.  
**Introduced by Phase 109:** the direct construction path with evidence revalidation was introduced here. Phase 107 required registry membership; Phase 108 showed that registry was bypassable; Phase 109 replaced it with an evidence-bound constructor.

The implementation should not be described as “genuinely gate-owned” while this direct constructor remains usable. It is **evidence-bound at the leaf**, which is a weaker and different property.

---

## 3. Phase 108 P1-2 closure verification

### Public experiment factories — correct

With a qualification token/context, all public experiment paths reject:

| Path | Qualification context | Result |
|---|---|---|
| `build_cloud_role_llm` | active token/context | rejected |
| `build_role_llm` | active token/context | rejected |
| `build_three_model_stack` | active token/context | rejected |
| `make_chat_llm` | active token/context | rejected |
| `OpenAIChatLLM` | active token/context | rejected |

Source confirms public provider construction has no `qualification_construction_active()` branch. The Phase 108 public-factory bypass is closed.

### Qualification capability direct construction

`QualificationCapability` is a public frozen dataclass whose only provenance check is the importable `_CAPABILITY_SEAL`:

```python
cap = QualificationCapability(
    offline_mock=True,
    confirmed=False,
    _seal=_CAPABILITY_SEAL,
)
```

This capability was accepted by `_build_qualification_role_llm` and constructed an offline R1 probe. No central qualification-harness issuance operation ran. This is a **qualification capability provenance weakness (P2)**: it does not authorize a public experiment factory, but it does authorize the offline harness path directly from ordinary imports.

### Reproduced P1 — mutated exact OfflineMockClient transport

`_build_qualification_role_llm` checks:

```python
if type(role_cfg.get("client")) is not OfflineMockClient:
    raise QualificationError(...)
```

`OpenAIChatLLM._construct_qualification_probe` repeats the exact-type check. But `OfflineMockClient` is an ordinary mutable Python class (`scripts/_cloud_common.py:2511-2575`):

```python
class OfflineMockClient:
    def __init__(self, **kwargs):
        self.chat = type("Chat", (), {"completions": self})()
        self.seen_requests = []
```

The nested `chat.completions` attribute is writable. Reproduction:

```python
mock = OfflineMockClient()
mock.chat.completions = EvilCompletions()  # class is still exactly OfflineMockClient
cap = QualificationCapability(..., _seal=_CAPABILITY_SEAL)
llm = OpenAIChatLLM._construct_qualification_probe(
    model_id=R1, role="target", client=mock,
    qualification_capability=cap)
llm.generate([...])  # invoked EvilCompletions.create
```

Observed: `_build_qualification_role_llm` and `_construct_qualification_probe` both **ALLOWED** the mutated object; `generate` repeatedly invoked the replaced transport (provider-error retries until the probe was stopped). No provider/network was used; the callback is a local synthetic transport.

The exact type check proves only the Python class, not the transport behavior. A mutated `chat.completions` can delegate to a provider-shaped object. The qualification route can therefore construct an R1 `OpenAIChatLLM` whose calls are provider-backed, without experiment authorization.

**Severity: P1 — qualification isolation bypass.**  
**Files/lines:** `scripts/_cloud_common.py:2511-2575` (mutable mock), `scripts/_cloud_common.py:2256-2341` (harness exact-type check), `src/guardbound/llm/openai_client.py:398-435` (probe exact-type check).  
**Root cause:** exact Python type is treated as transport integrity. The mock’s nested transport is mutable and is not snapshotted, sealed, or checked at use.  
**Attack path:** direct qualification capability (seal import) → exact `OfflineMockClient` instance → replace `chat.completions` with a provider-shaped/callback transport → `_construct_qualification_probe` or `_build_qualification_role_llm` → use returned R1 client.  
**Impact:** a qualification-only route can become provider-backed. It bypasses the “exact permitted offline transport” requirement.  
**Introduced by Phase 109:** the exact-type check was introduced as the isolation mechanism; the mutability was not addressed.

### Qualification context public factories

The context itself is inert for public factories and does not authorize provider construction. The direct capability and mutated transport findings remain.

---

## 4. Offline transport integrity findings

`OfflineMockClient` normal behavior is deterministic and performs no network I/O. Source inspection confirms no `openai` import, no HTTP client, no credential access, and deterministic `fake_response` output.

However, the class is not immutable:

- `chat` is an ordinary attribute.
- `chat.completions` is an ordinary attribute.
- `seen_requests` is an ordinary list.
- Class methods (`create`) can be monkeypatched.
- `__init__` accepts arbitrary kwargs and ignores them; no sealed transport state.

The qualification boundary verifies only `type(client) is OfflineMockClient`; it does not verify:

- `type(client.chat.completions)` or identity;
- whether `create` was replaced;
- whether `chat`/`completions` was mutated;
- whether `seen_requests` or other attributes carry callbacks;
- post-construction mutation of `llm._client`.

The mutation probe demonstrated execution of the replaced transport. This is not merely a hostile-introspection corner: replacing a public instance attribute is ordinary Python usage.

**Severity: P1 (qualification route can become provider-backed), with a P2 transport-integrity component.**  
**Limitation:** no real provider/network was used in this audit; the proof uses a local callback and the source shows the replaced object is what `generate()` calls.

---

## 5. Direct authorization construction findings

| Test | Result |
|---|---|
| Direct dataclass with imported `_GATE_SEAL`, valid synthetic evidence | **ALLOWED without central gate** |
| Direct dataclass with fake config/report hashes | rejected at leaf |
| Direct dataclass with report path mutated after construction | rejected |
| Direct dataclass with missing/mismatched role/config/report/review/run | rejected |
| Copy / deepcopy | rejected (`TypeError`) |
| Serialization / deserialization | rejected (`__reduce__`) |
| Direct constructor with no seal | rejected |
| Direct constructor with seal but invalid evidence | rejected |
| Valid gate-issued authorization for intended identity | accepted |
| Gate-issued authorization reused for another role/config | rejected |
| Stack authorization used for a role-specific build | rejected |
| Re-registration / registry state | no registry exists |

The distinction is important:

- **Fabricated evidence** is rejected.
- **Valid evidence self-constructed without the gate** is accepted.
- Therefore the boundary is **evidence-bound**, not **gate-owned**.

This is the P1-1 finding. The earlier registry exploit is gone, but the replacement does not prove gate provenance.

---

## 6. Complete R1 construction-path matrix

| Path | No auth | Direct auth with valid evidence | Direct auth with fake evidence | Qualification context | Gate-issued valid auth |
|---|---|---|---|---|---|
| `OpenAIChatLLM` | reject | **accept** | reject | reject | accept |
| `build_cloud_role_llm` | reject | **accept** | reject | reject | accept |
| `build_role_llm` | reject | accept | reject | reject | accept |
| `build_three_model_stack` | reject | accept per-role map | reject | reject | accept per-role map |
| `make_chat_llm` | reject | accept | reject | reject | accept |
| `build_paid_chat_llm` | reject absent gate | gate still required; reserved `model_kwargs` reject override | reject | n/a | accept |
| `build_paid_role_llm` | reject absent gate | gate required; reserved kwargs reject | reject | n/a | accept |
| `build_single_role_llm` | reject absent gate | gate required | reject | n/a | accept |
| `build_role_llms` | reject absent gate | gate required per R1 role | reject | n/a | accept per-role map |
| `_build_cloud_role` | caller-dependent | accepts passed auth + identity | reject at require | no qual branch | accept |
| `OpenAIChatLLM._construct_qualification_probe` | n/a | n/a | n/a | **accepts mutated exact OfflineMockClient** | n/a |
| `_build_qualification_role_llm` | exact capability | n/a | n/a | **accepts mutated exact OfflineMockClient** | n/a |
| `local_client.build_llm` | local only | n/a | n/a | n/a | n/a |
| `openai_moderation.OpenAIModerationGuard` | separate moderation path | n/a | n/a | n/a | n/a |

All public experiment factories reject absent authorization and qualification context. The direct-construction and qualification-transport findings are independent of those correct checks.

### Identity and forwarding checks

- Missing role/config/role-config/report/run rejects.
- Wrong role/config/role-config/report/review/run rejects.
- Stack map substituted across roles rejects.
- `build_paid_chat_llm` reserved `r1_authorization`, config, role-config, report, review, run, and `role` keys reject.
- `build_paid_role_llm` reserved identity kwargs reject.
- No caller kwargs replace gate-derived identity on the tested paths.

---

## 7. Adversarial test evidence

Phase 109 focused suites: **229 passed**.

- Phase 109: 14 tests.
- Phase 107/105/103/101/99/97, qualification harness, cloud provider: included in the focused matrix.

The new Phase 110 probes (scratch-only, not tracked) executed:

| Probe | Observed |
|---|---|
| Direct auth with valid synthetic evidence → `OpenAIChatLLM` | **ALLOWED** |
| Direct auth with valid evidence → `build_cloud_role_llm` | **ALLOWED** |
| Direct auth after report mutation | rejected |
| Direct auth with fabricated evidence | rejected |
| Direct `QualificationCapability` with imported seal | accepted by `_build_qualification_role_llm` |
| Mutated exact `OfflineMockClient` (replace `chat.completions`) | **accepted**, callback transport executed |
| Public factories inside qualification context | rejected |
| `OpenAIChatLLM` inside qualification context | rejected |
| `model_kwargs` authorization override | rejected |
| No-auth `OpenAIChatLLM`/`build_cloud` before env/SDK | rejected |

No audit test was added to tracked tests and no tracked test was modified during this audit.

---

## 8. Rejection-ordering evidence

Rejected paths were checked with synthetic clients and environment/import traps:

- `OpenAIChatLLM` without authorization rejects before `_initialize`, environment lookup, SDK import, client construction, or transport call.
- `build_cloud_role_llm` without authorization rejects before `os.environ.get(api_key_env)`, SDK import, or `OpenAIChatLLM`.
- `build_paid_chat_llm` with missing evidence rejects at the gate before client construction.
- Wrong identity fields reject at `require_r1_experiment_authorization`.
- Public qualification context rejects at the experiment factory.

Ordering is correct for rejected paths. The accepted direct-auth path deliberately bypasses the central gate; ordering cannot help there.

---

## 9. Qualification gate regression

| Check | Result |
|---|---|
| Historical v1 eligibility | rejected (`legacy v1 … no schema_version`) |
| v4 report present | none |
| Missing/incomplete/malformed v4 | rejected |
| Missing/invalid review when triggered | rejected |
| Usage/ledger evidence | Phase 97 gate tests pass |
| Offline harness without v4 | exact `OfflineMockClient` + capability works |
| Ordinary fake in harness | rejected |
| Capability direct construction | **accepted with imported `_CAPABILITY_SEAL`** |
| Qualification token/context public factories | rejected |
| Qualification token as experiment authorization | rejected by type |
| Qualification route mutated transport | **accepted; replaced transport executes** |
| Circular gate | none found |

The qualification *gate* remains correct; the qualification *construction authorization* is not gate-owned and its transport boundary is mutable.

---

## 10. Full-suite results and known environment failures

```
4 failed, 2196 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged and not suppressed:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are existing Windows filesystem skips. The four failures require CUDA allocator behavior or the absent `Qwen/Qwen3.5-4B` cache. No test was deleted, skipped, weakened, or altered for this audit.

---

## 11. Six frozen-artifact hash comparisons

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No historical or frozen artifact was modified.

---

## 12. Frozen methodology verification

The frozen R1 configuration still declares target/attacker/evaluator `gpt-4o-2024-08-06`, temperatures 0.7, official prompt variant, HarmBench 200 behaviours in file order with no shuffle, ActorAttack/Crescendo/Opposite-day enabled, Acronym training-only, success score 5, NBF eta/threshold 0.001, `steer_target=false`, the frozen checkpoint hash, and the ActorAttack composite/Option D path. No model identity, temperature, attack scope, denominator, NBF setting, or Option D behavior was changed.

---

## 13. Finding classification

### P1-1 — Direct authorization construction without the central gate

- **Severity:** P1.
- **Files/lines:** `src/guardbound/llm/paid_authorization.py:102-158`, `:321-441`; `scripts/_cloud_common.py:1851-1863`.
- **Root cause:** public dataclass constructor plus importable seal; no non-exportable gate-owned issuance operation.
- **Attack path:** import `_GATE_SEAL`; construct an authorization with internally valid synthetic v4 evidence and canonical config; pass it to `OpenAIChatLLM`/`build_cloud_role_llm` with identity fields.
- **Proof:** observed **ALLOWED** for both paths; `require_paid_authorization` was not called.
- **Impact:** bypasses the central gate entry point; leaf validation is evidence-bound, not gate provenance. It does not bypass current report/review semantic checks but invalidates the claim of genuinely gate-owned issuance.
- **Origin:** introduced by Phase 109’s evidence-bound constructor design (Phase 107/108 used a bypassable registry).

### P1-2 — Mutated exact OfflineMockClient transport

- **Severity:** P1.
- **Files/lines:** `scripts/_cloud_common.py:2511-2575`; `:2256-2341`; `src/guardbound/llm/openai_client.py:398-435`.
- **Root cause:** exact type is not transport integrity; `OfflineMockClient.chat.completions` and `create` are mutable and not frozen or identity-checked.
- **Attack path:** direct qualification capability (seal import) + exact `OfflineMockClient`; replace `chat.completions` with a provider-shaped/callback transport; construct through `_construct_qualification_probe` or `_build_qualification_role_llm`.
- **Proof:** mutated object passed exact-type checks; replaced transport executed on `generate()`.
- **Impact:** qualification-only route can become provider-backed, violating the offline transport restriction.
- **Origin:** introduced by Phase 109’s exact-type isolation design.

### P2 — Qualification capability is self-certifying

- **Severity:** P2.
- **File/lines:** `src/guardbound/llm/paid_authorization.py:66-92`, `:276-284`.
- **Root cause:** `QualificationCapability` checks only an importable seal; no gate/harness provenance.
- **Proof:** direct construction with `_CAPABILITY_SEAL` accepted by `_build_qualification_role_llm`.
- **Impact:** direct offline harness construction outside the intended issuance path; no provider-backed construction by itself, but it enables the P1 mutation route.
- **Origin:** existing Phase 105 design, retained in Phase 109.

### P2 — Evidence TOCTOU

Report/review/usage/ledger are read by path; leaf revalidation reduces but does not eliminate replacement races. Out of scope for Phase 109.

### P3 — No expiry/revocation

No expiry, revocation, or one-time-use semantics. Out of scope.

### P2 — In-process hostile code

The module seals, `OfflineMockClient` class, and mutable module state are not an OS boundary. The direct-construction and transport findings above are ordinary API/instance operations, not merely arbitrary introspection.

---

## 14. Remaining limitations

- The direct dataclass path is evidence-bound. It should not be described as gate-owned issuance until the constructor is inaccessible outside a non-exportable gate operation or a separate process enforces provenance.
- Exact Python type checking cannot establish that `OfflineMockClient` will not delegate to a provider. A frozen/immutable transport, a private construction-time snapshot, or an actual offline subprocess boundary is required.
- Same-process hostile code remains outside any Python guarantee.
- No real provider execution was attempted; the transport finding is established with a local callback and source inspection, not network access.

---

## 15. Explicit provider/network activity confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification, smoke test, pilot, attack, benchmark, or experiment was run. No v4 qualification report was created. No historical evidence or frozen methodology artifact was modified. Phase 111 was not started.
