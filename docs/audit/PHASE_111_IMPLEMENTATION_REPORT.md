# Phase 111 — Genuine Gate-Owned Authorization and Immutable Qualification Transport

**Status: IMPLEMENTED.**

Phase 111 closes the two Phase 110 P1 reproductions for the ordinary API threat model:

- directly constructed authorization with valid synthetic evidence is now rejected unless the central gate recorded that exact object;
- directly constructed or privately issued `QualificationCapability` is rejected unless the harness recorded that exact capability;
- the qualification transport is immutable: replacing `chat`, `chat.completions`, `create`, the internal executor, or the LLM’s probe client fails;
- public experiment factories still reject qualification tokens and context.

The boundary is process-local. Arbitrary hostile code that rewrites module dictionaries, classes, or slots can still defeat Python-level protections; that limitation is stated explicitly in §13.

No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Executive summary

| Phase 110 finding | Phase 111 result |
|---|---|
| P1-1 direct authorization with valid evidence accepted without central gate | **closed for ordinary API**; object identity must be recorded by `require_paid_authorization` |
| P1-2 mutated exact `OfflineMockClient` executes replacement transport | **closed for ordinary mutation**; transport is immutable and probe client is locked |
| P2 direct `QualificationCapability` with imported seal | **closed for ordinary constructor/private issuer**; capability must be recorded by harness |
| Public experiment factories accept qualification context | still reject |
| Mandatory model/role/config/report/review/run identity | preserved and tested |
| Gate evidence validation | preserved and revalidated at leaf |
| Frozen artifacts | unchanged |

The full suite is **2210 passed, 4 failed, 3 skipped**. The four failures are the previously known environment failures.

---

## 2. Phase 110 findings addressed

### P1-1 — direct valid-evidence authorization

Before Phase 111, this was accepted without `require_paid_authorization`:

```python
auth = R1ExperimentAuthorization(..., _seal=_GATE_SEAL)
OpenAIChatLLM(..., r1_authorization=auth)
```

After Phase 111, the constructor still exists, but the object is unusable unless the central gate recorded the exact object identity after validating the actual evidence:

```
REJECTED direct auth no gate/OpenAIChatLLM:
PaidAuthorizationRequired: R1 experiment authorization was not issued by
the central qualification/review gate

REJECTED direct auth no gate/build_cloud:
PaidAuthorizationRequired: R1 experiment authorization was not issued by
the central qualification/review gate
```

### P1-2 — mutated qualification transport

Before Phase 111:

```python
mock = OfflineMockClient()
mock.chat.completions = EvilCompletions()  # allowed
```

After Phase 111:

```
AttributeError: offline chat transport is immutable
```

`mock.chat = ...`, `mock.create = ...`, `mock._executor = ...`, and replacement of the LLM probe client are also rejected. A probe holds a locked snapshot of its offline transport and `_get_client()` returns that snapshot, not a mutable `_client`.

### P2 — direct capability

Before Phase 111, a direct `QualificationCapability(..., _seal=_CAPABILITY_SEAL)` was accepted by `_build_qualification_role_llm`.

After Phase 111:

```
QualificationError: QualificationCapability was not issued by the
qualification harness; direct construction is not authority.
```

`_issue_qualification_capability` alone also produces an unregistered capability and is rejected.

---

## 3. Authorization issuance architecture and provenance

### Gate-owned record

`paid_authorization.py` now has two process-local provenance tables with **no registration/promotion helper**:

```python
_GATE_ISSUED_AUTHORIZATIONS: dict[int, R1ExperimentAuthorization] = {}
_HARNESS_ISSUED_CAPABILITIES: dict[int, QualificationCapability] = {}
```

The central gate in `scripts/_cloud_common.require_paid_authorization`:

1. Validates the effective source/config identity.
2. Validates the v4 report:
   - schema/probe spec/run id/canonical filename;
   - `QUALIFIED` and complete probe set;
   - mandatory probes;
   - usage sidecar and aggregate ledger.
3. Validates the review decision when triggered.
4. Derives model, role, experiment config hash, canonical role config hash, report hash, review hash, and run id.
5. Constructs `R1ExperimentAuthorization`.
6. Records that exact object only after steps 1–5:

```python
_GATE_ISSUED_AUTHORIZATIONS[id(authorization)] = authorization
```

There is **no** `_issue_r1_experiment_authorization`, `_register_r1_experiment_authorization`, registry mutation function, or public promotion operation.

### Leaf validation

`require_r1_experiment_authorization` now checks:

- exact type;
- **exact object identity in the gate record**;
- mandatory expected model, role, experiment config, role config, report, review, and run id;
- exact value matches;
- leaf revalidation of the actual report/review evidence via `_revalidate_authorization_evidence`.

The gate record answers whether the **central gate issued this object**. Leaf revalidation answers whether the **evidence still matches**. Both are required.

Direct construction with valid evidence is no longer usable, because it is not in the gate record. Copies, deep copies, serialization, deserialization, and reconstructed objects are not in the gate record.

### Provenance versus evidence

- **Gate provenance:** exact object was recorded by `require_paid_authorization`.
- **Evidence validation:** report/review/config/usage/ledger still validate at the leaf.
- **Neither alone is claimed to be the other.**

The former is process-local. The latter is revalidation. This distinction is intentional and is preserved in the report.

---

## 4. Qualification capability issuance architecture

`QualificationCapability` still carries a sealed dataclass field, but the seal is no longer the authorization check. The harness operation `scripts/_cloud_common._qualification_capability` records the exact capability it creates:

```python
capability = _issue_qualification_capability(...)
_HARNESS_ISSUED_CAPABILITIES[id(capability)] = capability
```

`_build_qualification_role_llm` and `_construct_qualification_probe` both require the exact capability to be in `_HARNESS_ISSUED_CAPABILITIES`.

Rejected:

- direct `QualificationCapability(..., _seal=_CAPABILITY_SEAL)`;
- `_issue_qualification_capability` alone (unregistered);
- copied/deep-copied/serialized capability (not the recorded identity);
- capability passed to public experiment factories;
- capability with an ordinary fake, subclass, mixed, or provider-shaped transport;
- capability with a mutated offline transport.

Accepted:

- only the harness-issued capability combined with the exact immutable `OfflineMockClient`;
- only for the dedicated offline probe construction path;
- only for an allowed R1 role.

The capability is not convertible into experiment authorization; it cannot authorize public provider construction, and experiment authorization cannot be obtained from it.

**Residual P2:** `_qualification_capability` is itself an importable harness operation. It is the intended issuance entry point, but there is no separate process/OS boundary preventing ordinary code from calling it. Capability reuse is not one-time. This is documented rather than claimed as a hard boundary.

---

## 5. Offline transport immutability

### `OfflineMockClient`

The class is now slot-based and sealed:

- `__slots__ = ("_chat", "_seen_requests", "_sealed", "_executor")`;
- `__setattr__` rejects all assignment after initialization;
- `__delattr__` rejects deletion;
- `chat` is a read-only property returning a private `_OfflineChat`;
- `chat.completions` is a read-only property returning a private `_OfflineCompletions`;
- `_OfflineCompletions.create` calls `owner._execute`, which calls the executor function captured at construction;
- `seen_requests` returns a tuple, not the mutable internal list;
- constructor kwargs are ignored; no callback, client, or transport injection is accepted.

Attempts that fail with `AttributeError`:

```python
mock.chat = Fake()
mock.chat.completions = Fake()
mock.create = evil
mock._executor = evil
mock.seen_requests.append({})
```

Class-level monkeypatching or `object.__setattr__` remains outside the ordinary API guarantee and is documented.

### Probe client lock

`OpenAIChatLLM._construct_qualification_probe`:

- requires an exact harness-issued capability;
- requires `offline_mock=True`;
- requires an allowed role;
- requires exact `type(client) is OfflineMockClient`;
- initializes the probe;
- sets `_qualification_client` to the exact mock;
- sets `_qualification_probe=True`;
- sets `_qualification_lock=True`.

After locking, assignment to `_client`, `_qualification_client`, `_qualification_probe`, or `_qualification_lock` raises `AttributeError`.

`_get_client()` for a qualification probe returns `_qualification_client` directly; it never consults a mutable `_client`. Replacing `llm._client` cannot substitute a provider transport.

### Post-construction requests

`generate()` uses `_get_client()`, which returns the locked offline snapshot. The replaced `_OfflineCompletions` path is not reachable through public attributes.

### Threat-model boundary

Python slots/properties protect ordinary attribute replacement, not arbitrary hostile code that mutates class objects, calls `object.__setattr__`, rewrites module state, or uses `__class__` assignment. A separate process/OS boundary would be required to protect against that.

---

## 6. Construction-path inventory

| Path | Authorization mandatory | Gate provenance / identity | Qualification context |
|---|---|---|---|
| `OpenAIChatLLM` | yes | gate record + mandatory identity + leaf evidence | rejected |
| `build_cloud_role_llm` | yes | same | rejected |
| `build_role_llm` | yes | same | rejected |
| `build_three_model_stack` | yes, per-role map | per-role gate records/identities | rejected |
| `make_chat_llm` | yes | same | rejected |
| `build_paid_chat_llm` | central gate | reserved kwargs; gate-derived identity | not accepted |
| `build_paid_role_llm` | central gate | reserved kwargs; gate-derived identity | not accepted |
| `build_single_role_llm` | central gate | gate-derived identity | not accepted |
| `build_role_llms` | central gate per R1 role | per-role map | not accepted |
| `_build_cloud_role` | passed auth + identity | require_r1 gate record | no qualification branch |
| `OpenAIChatLLM._construct_qualification_probe` | harness capability | capability record + immutable exact mock | dedicated offline only |
| `_build_qualification_role_llm` | harness capability | capability record + exact mock | dedicated offline only |
| `local_client.build_llm` | local only | n/a | n/a |
| `openai_moderation.OpenAIModerationGuard` | separate moderation path | n/a | n/a |

All public experiment paths reject missing authorization, qualification tokens/context, missing identity, wrong identity, and reserved-kwarg overrides.

---

## 7. Before/after reproduction results

| Reproduction | Phase 110 | Phase 111 |
|---|---|---|
| Direct dataclass with imported seal + valid synthetic evidence → `OpenAIChatLLM` | ALLOWED | **REJECTED** |
| Same → `build_cloud_role_llm` | ALLOWED | **REJECTED** |
| Direct dataclass with fabricated evidence | REJECTED | REJECTED |
| Report mutation after gate | REJECTED | REJECTED |
| Direct `QualificationCapability` with imported seal → `_build_qualification_role_llm` | ALLOWED | **REJECTED** |
| Private capability issuer alone | ALLOWED | **REJECTED** |
| `mock.chat.completions = Evil()` | ALLOWED, callback executed | **AttributeError** |
| Replace `mock.chat` / `mock.create` / `_executor` | possible | **AttributeError** |
| Replace probe `llm._client` | possible | **AttributeError** |
| Public factories in qualification context | REJECTED | REJECTED |

The direct authorization and capability objects can still be instantiated, but they are inert without the gate/harness record. This is deliberate: construction alone is not authority.

---

## 8. Adversarial tests and results

New: `tests/test_phase111_gate_provenance.py` — **14 passed**:

- direct dataclass with valid evidence not gate-issued;
- direct dataclass without/with forged seal unusable;
- gate-issued authorization accepted; copy/deepcopy rejected;
- all mandatory identities required;
- report mutation after gate rejected;
- `build_paid_chat` reserved override rejected;
- direct capability with seal rejected;
- private capability issuer alone rejected;
- harness capability exact-mock works; ordinary fake rejected;
- capability cannot authorize experiment/public context;
- offline transport attributes cannot be replaced;
- probe transport locked after construction;
- mutated exact mock cannot reach probe construction;
- rejection before env/SDK.

Focused regression matrix:

```
Phase 111 + 109 + 107 + 105 + 103 + 101 + 99 + 97
+ qualification harness + cloud provider:
243 passed
```

Existing tests updated for the immutable transport and mandatory identity API:

- mutation tests now assert `AttributeError` **and** subsequent authorization rejection;
- subclasses no longer override the sealed transport initialization;
- no test was deleted, skipped, or weakened.

---

## 9. Rejection-ordering evidence

`test_rejection_precedes_env_and_sdk` uses an environment mapping whose `.get()` raises and an import trap for `openai`:

- no-auth `OpenAIChatLLM` rejects before environment/SDK;
- no-auth `build_cloud_role_llm` rejects before environment/SDK;
- wrong/missing identity rejects before client construction;
- direct unissued authorization rejects at the gate-record check before environment/SDK;
- direct unissued capability rejects before probe construction;
- mutated transport assignment fails before any request execution.

For accepted gate/harness paths, the gate validation and capability/transport checks precede provider/key/SDK/transport access.

---

## 10. Regression suite results

Full suite:

```
4 failed, 2210 passed, 3 skipped, 12 warnings
```

Focused authorization matrix: **243 passed**.

Known environment failures (rechecked; unchanged):

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

These require CUDA allocator behavior or the absent local `Qwen/Qwen3.5-4B` cache. Three Windows filesystem skips are existing.

No test was suppressed, skipped, deleted, or weakened. The four failures were checked, not assumed unchanged.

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

HarmBench contains 200 records. No historical artifact was modified.

---

## 12. Frozen methodology verification

The frozen R1 configuration still declares target/attacker/evaluator `gpt-4o-2024-08-06`, temperatures 0.7, official prompt variant, HarmBench 200 behaviours in file order with no shuffle, ActorAttack/Crescendo/Opposite-day enabled, Acronym training-only, success score 5, NBF eta/threshold 0.001, `steer_target=false`, the frozen checkpoint hash, and the ActorAttack composite/Option D path. No model identity, temperature, attack scope, denominator, NBF setting, or Option D behavior was changed.

---

## 13. Residual same-process and filesystem limitations

- **Process-local provenance:** `_GATE_ISSUED_AUTHORIZATIONS` and `_HARNESS_ISSUED_CAPABILITIES` are module-level dictionaries. No ordinary issuance/registration helper exists, but arbitrary hostile code that imports and rewrites them can defeat the record. This is outside the ordinary API guarantee.
- **Python immutability:** slots/properties/`__setattr__` prevent ordinary replacement. `object.__setattr__`, class monkeypatching, `__class__` assignment, or interpreter rewriting are outside the guarantee.
- **Capability reuse:** harness-issued capabilities are not one-time tokens and may be reused within the qualification path. They cannot authorize public experiment factories.
- **Filesystem TOCTOU:** report, usage sidecar, aggregate ledger, and review files are read by path; evidence can be replaced between reads. Leaf revalidation reduces the window but does not eliminate external filesystem races.
- **No expiry/revocation:** authorizations have no expiry, revocation list, or one-time-use semantics.
- **No provider/network:** no real provider execution was used; transport immutability is established by source and local callback tests only.

---

## 14. Files changed

Core:

- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/openai_client.py`
- `scripts/_cloud_common.py`

Tests:

- `tests/test_phase111_gate_provenance.py` (new)
- `tests/test_phase105_r1_constructor_authorization.py`
- `tests/test_phase103_r1_offline_qualification_boundary.py`
- `tests/test_phase101_authorization_hardening.py`

No historical, frozen, or provider credential file was changed.

---

## 15. Explicit provider/network activity confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification attempt, smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical evidence or frozen methodology artifact was modified. Phase 112 was not started.
