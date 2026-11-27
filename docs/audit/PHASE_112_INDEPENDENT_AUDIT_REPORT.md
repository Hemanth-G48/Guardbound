# Phase 112 — Independent Audit of Phase 111 Provenance Registries and Offline Transport

**Verdict: FAIL — P1 REGISTRY AND CAPABILITY PROVENANCE BYPASSES**

Phase 111 closes ordinary instance mutation of `OfflineMockClient` and correctly rejects direct authorization/capability objects until they are recorded. It does not close the central question: the registries are ordinary importable dictionaries, and `_qualification_capability` is an ordinary importable issuance function. Inserting a caller-created authorization into `_GATE_ISSUED_AUTHORIZATIONS`, or inserting a sealed capability into `_HARNESS_ISSUED_CAPABILITIES`, makes both usable. Calling `_qualification_capability` directly outside the qualification harness returns a capability that is already recorded and accepted.

This was a read-only audit. No source, test, configuration, historical evidence, or frozen methodology file was modified. No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Executive verdict

| Question | Result |
|---|---|
| Can a caller-created authorization be made usable by direct registry insertion? | **YES — P1** |
| Can a caller-created capability be made usable by direct registry insertion? | **YES — P1** |
| Can `_qualification_capability` be invoked directly outside the harness and return a usable capability? | **YES — P1** |
| Is direct authorization construction without a registry record rejected? | YES |
| Is direct capability construction without a registry record rejected? | YES |
| Are ordinary instance transport mutations blocked? | YES |
| Is class-level `_execute` replacement blocked? | NO — P2 outside the declared instance model |
| Do public experiment factories reject qualification context/tokens? | YES |
| Full suite | 2210 passed, 4 known failures, 3 skipped |
| Overall | **FAIL** |

A PASS requires no reproducible P1 bypass. The registry and direct harness-capability issuance findings are reproducible ordinary Python operations.

---

## 2. Authorization registry mutation results

### Source

`src/guardbound/llm/paid_authorization.py:44`:

```python
_GATE_ISSUED_AUTHORIZATIONS: dict[int, R1ExperimentAuthorization] = {}
```

The gate records at `scripts/_cloud_common.py:1866`:

```python
_GATE_ISSUED_AUTHORIZATIONS[id(authorization)] = authorization
```

`require_r1_experiment_authorization` checks identity membership at `paid_authorization.py:403`:

```python
if _GATE_ISSUED_AUTHORIZATIONS.get(id(authorization)) is not authorization:
    raise PaidAuthorizationRequired(...)
```

The dictionary is a plain module attribute. There is no public accessor, but ordinary import is sufficient.

### Reproduction

Constructed a synthetic authorization with the imported `_GATE_SEAL`, canonical config identity, role config, synthetic v4 report hash, run id, and report path. Inserted it:

```python
paid._GATE_ISSUED_AUTHORIZATIONS[id(auth)] = auth
```

Then used it through every required path:

| Path | Result |
|---|---|
| `OpenAIChatLLM` | **ALLOWED** |
| `build_cloud_role_llm` | **ALLOWED** |
| `build_role_llm` | **ALLOWED** |
| `build_three_model_stack` (per-role map) | **ALLOWED** |
| `make_chat_llm` | **ALLOWED** |

No `require_paid_authorization` call occurred. The synthetic evidence was internally valid, but the central gate did not issue the object; the registry entry did.

### Deletion and replacement

| Operation | Result |
|---|---|
| Delete the recorded entry, then construct | rejected (`not issued`) |
| Replace the entry with a different authorization object | rejected (identity mismatch) |
| Re-record the same object | accepted |
| Fake/incomplete evidence + registry insertion | rejected by leaf evidence validation |

This confirms the registry is the actual provenance switch. It is not protected from ordinary direct mutation.

**Severity: P1.**  
**Root cause:** a module-level mutable dict is the provenance authority; there is no non-exportable gate-owned issuance capability.  
**Impact:** a caller with internally valid synthetic evidence can make a caller-created authorization usable through every R1 path. This is the Phase 110 direct-construction bypass reintroduced through the replacement registry.  
**Introduced by Phase 111:** the registry was added to replace the Phase 110 direct-construction route; its mutability is the new bypass.

---

## 3. Direct authorization construction results

Without registry insertion:

| Test | Result |
|---|---|
| Direct dataclass with valid synthetic evidence | rejected as not gate-issued |
| Direct dataclass without seal | rejected |
| Direct dataclass with forged seal | rejected |
| Copy / deepcopy | rejected (`TypeError`) |
| Serialization/deserialization | rejected by `__reduce__` |
| Fabricated hashes | rejected at leaf |
| Report mutated after gate | rejected at leaf |
| Valid gate-issued authorization for intended identity | accepted |
| Gate-issued authorization reused for another role/config | rejected |
| Missing/mismatched role/config/report/review/run | rejected |
| Stack authorization used for a different single role | rejected |

Direct construction is therefore closed **only until** the caller mutates the module-level registry. The registry mutation finding is the controlling P1.

---

## 4. Qualification capability issuance results

### Capability definition and issuance

- `QualificationCapability` constructor still checks the importable `_CAPABILITY_SEAL` (`paid_authorization.py:79-105`).
- `_issue_qualification_capability` creates an unregistered object (`:282-294`).
- `_qualification_capability` in `scripts/_cloud_common.py:2343-2355` calls that issuer and records the exact object in `_HARNESS_ISSUED_CAPABILITIES`.
- `_build_qualification_role_llm` checks the record (`:2385-2388`).
- `_construct_qualification_probe` checks the record (`openai_client.py:430-434`).

### Required distinctions

| Claim | Result |
|---|---|
| Direct `QualificationCapability(..., _seal=...)` is rejected without record | YES |
| `_issue_qualification_capability` alone is rejected without record | YES |
| The intended harness issuance operation cannot be invoked by an ordinary caller | **NO** |

`_qualification_capability` is directly importable from `scripts._cloud_common`. Calling it outside the qualification harness returns a capability that is already recorded:

```
cap = common._qualification_capability(offline_mock=True, confirmed=False)
```

Observed:

| Path | Result |
|---|---|
| `_build_qualification_role_llm(... capability=cap)` | **ALLOWED** |
| `OpenAIChatLLM._construct_qualification_probe(... capability=cap)` | **ALLOWED** |

No harness execution context, CLI authorization, or qualification run was required. The function records the capability itself and returns it. This is the third claim failing: direct construction and private issuer rejection do not prove the intended harness operation is protected.

### Qualification registry mutation

A directly sealed capability was rejected before insertion. After:

```python
paid._HARNESS_ISSUED_CAPABILITIES[id(cap)] = cap
```

the same capability was accepted by `_build_qualification_role_llm`. The registry is the provenance switch, and it is a plain mutable dict.

**Severity: P1 for qualification provenance/isolation.**  
The capability only reaches the offline probe path and cannot authorize public experiment factories, but it bypasses the intended harness issuance boundary and permits qualification construction from an ordinary import/call.  
**Root cause:** `_qualification_capability` is an importable issuance operation that records its own result; the capability registry is a plain dict.  
**Introduced by Phase 111:** the registry and harness-recording design were added here.

### Copy / serialization / reuse

- A copied capability is not the recorded identity and is rejected.
- A serialized/reconstructed capability is not recorded and is rejected.
- A recorded capability can be reused repeatedly; no one-time or harness-scope consumption exists (P2).
- Single-use or execution-context binding is not enforced.

---

## 5. Qualification registry mutation results

`_HARNESS_ISSUED_CAPABILITIES` is a module-level dict. Direct insertion of a sealed capability made it usable (above). Replacement with a different object does not satisfy identity (`is`), but insertion of the exact same object succeeds by definition. Deletion rejects subsequent construction.

The registry is importable through the `guardbound.llm.paid_authorization` module. It is not re-exported by `guardbound.llm.__init__`, but the module is directly importable and the dict is a normal attribute.

**Severity: P1 when combined with capability creation/record insertion; P2 as a raw mutable registry.**  
**Impact:** direct capability provenance bypass for the offline qualification route; not a public experiment factory authorization.

---

## 6. Offline transport immutability results

### Ordinary instance mutation — closed

`OfflineMockClient` is slot-based with read-only properties:

- `mock.chat = ...` → `AttributeError`
- `mock.chat.completions = ...` → `AttributeError`
- `mock.create = ...` → `AttributeError`
- `mock._executor = ...` → `AttributeError`
- `mock.seen_requests.append(...)` → `AttributeError` (tuple exposure)

`OpenAIChatLLM._construct_qualification_probe` locks its probe transport:

- `llm._client = ...` → `AttributeError`
- `llm._qualification_client = ...` → `AttributeError`
- `llm._get_client()` returns the recorded offline client

The ordinary instance-mutation reproduction from Phase 110 is closed.

### Class-level monkeypatching — P2, outside ordinary instance model

Replacing the class method directly:

```python
OfflineMockClient._execute = evil_execute
```

causes `mock.chat.completions.create(...)` to execute `evil_execute`. This is a class-level rewrite, not an ordinary instance attribute assignment. Phase 111 explicitly excluded arbitrary class/interpreter rewriting from its guarantee. It remains a P2 transport-integrity limitation for any caller that can import and mutate the class object.

Class-level `OfflineMockClient.chat`/`OfflineMockClient.create` replacement is likewise possible in the same-process hostile model. This is not claimed as protected.

### No network/credential path from the normal transport

The normal `OfflineMockClient` path remains deterministic, has no provider SDK import, reads no credential, and performs no network call. The class-level patched function in this audit was a local callback, not a provider.

---

## 7. Complete construction-path matrix

| Path | Authorization | Provenance check | Identity | Qualification context |
|---|---|---|---|---|
| `OpenAIChatLLM` | gate-issued auth | registry identity + evidence | mandatory | rejected |
| `build_cloud_role_llm` | gate-issued auth | same | same | rejected |
| `build_role_llm` | gate-issued auth | same | same | rejected |
| `build_three_model_stack` | per-role gate auth map | same per role | same | rejected |
| `make_chat_llm` | gate-issued auth | same | same | rejected |
| `build_paid_chat_llm` | central gate | gate record + evidence | gate-derived; reserved kwargs | not accepted |
| `build_paid_role_llm` | central gate | same | gate-derived; reserved kwargs | not accepted |
| `build_single_role_llm` | central gate | same | gate-derived | not accepted |
| `build_role_llms` | per-role central gate | same | per-role map | not accepted |
| `_build_cloud_role` | passed auth | require_r1 registry/evidence | caller identity | no qual branch |
| `OpenAIChatLLM._construct_qualification_probe` | harness capability | capability registry + exact mock | role; exact model | dedicated offline only |
| `_build_qualification_role_llm` | harness capability | capability registry + exact mock | role | dedicated offline only |
| `local_client.build_llm` | local only | n/a | n/a | n/a |
| `openai_moderation` | separate path | n/a | n/a | n/a |

The path matrix holds for normal callers. It does not survive direct mutation of `_GATE_ISSUED_AUTHORIZATIONS`/`_HARNESS_ISSUED_CAPABILITIES` or direct `_qualification_capability` invocation.

### Identity and forwarding

Mandatory model, role, experiment config, role config, report, review, and run id checks still reject missing/mismatched values. `build_paid_chat_llm`/`build_paid_role_llm` reserved-key protections still reject `model_kwargs`/`**kwargs` overrides. Stack maps still reject cross-role substitution.

---

## 8. Adversarial test evidence

Phase 111/109 focused matrix: **243 passed** (Phase 111: 14, Phase 109: 14, plus 107/105/103/101/99/97/harness/provider suites).

Phase 112 scratch probes (not tracked):

| Probe | Result |
|---|---|
| Direct auth + registry insertion → all five public R1 paths | **ALLOWED** |
| Delete registry entry | rejected |
| Replace registry entry with other auth | rejected |
| Insert sealed capability into `_HARNESS_ISSUED_CAPABILITIES` | **ALLOWED** |
| Direct `_qualification_capability` outside harness | **accepted by build/probe** |
| Direct `_issue_qualification_capability` alone | rejected |
| Direct capability constructor outside registry | rejected |
| Ordinary transport instance mutation | `AttributeError` |
| Class-level `_execute` replacement | callback executed (P2) |
| Public factory qualification context | rejected |
| Direct auth without registry | rejected |
| Fake evidence + registry insertion | rejected at leaf |

No tracked test was modified during this audit.

---

## 9. Rejection-ordering evidence

- Direct unrecorded authorization rejects at `require_r1_experiment_authorization` before environment, SDK import, client construction, or transport.
- Direct unrecorded capability rejects before probe construction.
- Missing/mismatched identity rejects before environment/SDK.
- Reserved kwargs reject before client construction.
- Ordinary transport mutation raises at assignment, before `generate()`.
- Public qualification context rejects at the public factory.
- Registry insertion and `_qualification_capability` bypass these checks by construction; ordering cannot help there.

---

## 10. Full-suite results

```
4 failed, 2210 passed, 3 skipped, 12 warnings
```

Known environment failures, checked and unchanged:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are existing Windows filesystem skips. No test was deleted, skipped, weakened, or altered during the audit.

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

## 12. Remaining threat-model limitations

- The provenance registries are ordinary module-level dictionaries. Underscore-prefixing does not make them private or immutable. Direct mutation is outside a public API only by naming convention, not by enforcement.
- `_qualification_capability` is an ordinary importable issuance function. It records its own result and has no harness execution-context check.
- Python instance immutability does not protect class-object rewriting. `OfflineMockClient._execute = ...` executes on the ordinary request path.
- `object.__setattr__`, `__class__` rewriting, module monkeypatching, and interpreter-state rewriting remain outside the declared ordinary instance model.
- Report/review/usage/ledger reads still have filesystem TOCTOU exposure; the leaf revalidation narrows but does not eliminate it.
- Capabilities and authorizations have no expiry, revocation, or one-time-use semantics.
- No separate process/OS boundary enforces provenance.

---

## 13. Explicit provider/network activity confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification attempt, smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical evidence or frozen methodology artifact was modified. Phase 113 was not started.
