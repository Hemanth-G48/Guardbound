# Phase 113 — Remediate Authorization and Qualification Provenance Bypasses

**Status: IMPLEMENTED.**

Phase 113 replaces the mutable provenance registries with signed, identity-bound authorization and capability objects, removes the ordinary registry-insertion bypass, adds a required harness session to capability issuance, and preserves the immutable offline transport and all mandatory identity/evidence checks.

The system remains a process-local boundary. The signing keys, signing payload helpers, and the qualification session object are still importable module state; a determined caller that reconstructs HMAC operations or passes the private session can defeat these checks. That is documented as a residual same-process limitation, not claimed as an OS boundary.

No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Executive summary

| Phase 112 finding | Phase 113 result |
|---|---|
| Direct insertion into `_GATE_ISSUED_AUTHORIZATIONS` made caller auth usable | **registry removed**; authorization requires a valid gate HMAC signature bound to its identity and evidence |
| Direct insertion into `_HARNESS_ISSUED_CAPABILITIES` made caller capability usable | **registry removed**; capability requires a valid harness HMAC signature |
| `_qualification_capability()` callable outside harness | **requires the harness session**; direct call without it fails |
| Ordinary instance mutation of `OfflineMockClient` | still blocked |
| Class-level monkeypatch | remains outside the declared instance threat model (P2) |
| Public experiment factories accept qualification context | still reject |
| Mandatory identity/evidence checks | preserved |
| Full suite | **2214 passed, 4 known failures, 3 skipped** |

### Phase 112 repros now rejected

```
direct unsigned auth → OpenAI: REJECTED (not gate-issued)
direct fake-signature auth → cloud: REJECTED
direct _qualification_capability() without session: REJECTED (TypeError)
direct sealed capability → build: REJECTED (not harness-issued)
mock.chat / completions / create / _executor assignment: AttributeError
```

---

## 2. Root causes addressed

### P1-1 — mutable authorization registry

The Phase 112 authority was the ordinary dictionary `_GATE_ISSUED_AUTHORIZATIONS`. A caller could insert a directly constructed, internally valid authorization and every leaf path accepted it.

### P1-2 — mutable qualification registry / direct capability issuance

`_HARNESS_ISSUED_CAPABILITIES` was an ordinary mutable dict, and `_qualification_capability()` was an importable function that recorded and returned a usable capability without a harness execution context.

### P2 — class-level transport replacement

Phase 111 protected ordinary instance attributes but not class-level `OfflineMockClient._execute` replacement. This remains a P2 outside the ordinary instance-mutation guarantee.

---

## 3. Authorization issuance architecture

### No provenance registry

`_GATE_ISSUED_AUTHORIZATIONS` is removed. There is no module-level mutable authorization registry, no registration helper, and no independent R1 issuer.

### Signed, identity-bound authorization

`R1ExperimentAuthorization` gains a `signature` field. The gate signs a canonical payload containing:

- object identity (`id(authorization)`);
- model;
- role;
- experiment configuration SHA-256;
- canonical role configuration SHA-256;
- qualification report SHA-256;
- review decision SHA-256;
- run id;
- report path and review path.

The gate signs only after the actual v4 report, usage evidence, aggregate ledger, review decision, source/config, model, role, and run identity validate.

`require_r1_experiment_authorization` requires:

1. exact type;
2. valid HMAC signature;
3. mandatory expected model, role, experiment config, role config, report, review, and run identity;
4. exact value matches;
5. leaf revalidation of report/review/config evidence.

The signature includes the object id. A copied, deep-copied, serialized, deserialized, or reconstructed object has a different id and fails. Direct construction with valid synthetic evidence has an empty or fake signature and fails. Direct construction without a seal also fails.

The signing key and payload helper are module-level. This is a residual **P2** hardening limitation: an in-process caller that imports the private key and reconstructs the HMAC can forge a signature. It is not a public signer or registration function.

### Before/after

| Operation | Before Phase 113 | After Phase 113 |
|---|---|---|
| Direct dataclass + `_GATE_SEAL` | accepted if registry inserted | **rejected** (no valid signature) |
| Direct dataclass with fake signature | not applicable | **rejected** |
| Copy / deepcopy | rejected | rejected |
| Gate-issued auth | accepted | accepted |
| Cross-role/config reuse | rejected | rejected |
| Report/review mutation | rejected at leaf | rejected at leaf |

---

## 4. Qualification capability architecture

### No capability registry

`_HARNESS_ISSUED_CAPABILITIES` is removed. There is no mutable capability registry or registration helper.

### Session-gated, signed capability

`_qualification_capability` now requires `harness_session` and compares it to the harness-owned process token. It creates an unsigned capability, then attaches a signature bound to the capability identity (`id`) and its offline/confirmed flags.

`_build_qualification_role_llm` and `OpenAIChatLLM._construct_qualification_probe` verify the HMAC signature. Direct construction with the imported `_CAPABILITY_SEAL` has no signature and is rejected. `_issue_qualification_capability` alone returns an unsigned object and is rejected.

The qualification capability:

- does not authorize public experiment factories;
- does not authorize a provider-backed R1 experiment path;
- requires an exact immutable `OfflineMockClient`;
- requires an allowed role;
- remains usable offline without a v4 report;
- is not a one-time token; reuse within the qualification path remains possible (P2).

The harness session object is module-level/importable. A caller that imports it and calls `_qualification_capability` can obtain a signed capability. This is the same-process provenance limitation documented in §12; no public API returns it.

---

## 5. Offline transport immutability

`OfflineMockClient` remains slot-based with read-only properties:

- `chat` is a read-only `_OfflineChat`;
- `chat.completions` is a read-only `_OfflineCompletions`;
- `create` cannot be assigned on the instance;
- `_executor` is sealed;
- `seen_requests` is a tuple;
- constructor kwargs cannot inject a callback.

`OpenAIChatLLM._construct_qualification_probe` retains its locked `_qualification_client`, and `_get_client()` returns that locked probe client rather than a mutable `_client`.

Class-level replacement of `_execute` remains possible and executes; this is classified as **P2** outside the ordinary instance-mutation guarantee.

---

## 6. Exact files/functions changed

- `src/guardbound/llm/paid_authorization.py`
  - removed `_GATE_ISSUED_AUTHORIZATIONS` and `_HARNESS_ISSUED_CAPABILITIES`;
  - added `_GATE_SIGNING_KEY`, `_CAPABILITY_SIGNING_KEY`;
  - added authorization/capability signing payloads and verification;
  - added `signature` fields and copy/serialization rejection;
  - removed registry authority from `require_r1_experiment_authorization`;
  - added session-gated `_qualification_capability` in `_cloud_common`.
- `src/guardbound/llm/openai_client.py`
  - verifies capability signature;
  - retains immutable probe transport lock and locked `_get_client()`.
- `scripts/_cloud_common.py`
  - gate signs authorization after full validation;
  - capability issuance signs only with the harness session;
  - capability builder verifies signature;
  - immutable offline transport remains.
- `scripts/cloud_model_qualification.py`
  - passes the harness session to capability issuance.
- `tests/test_phase111_gate_provenance.py`
  - added registry-absence, no-session, unsigned/fake-signature tests.
- Existing test adapters in `tests/test_phase47_authorization_lifecycle.py`,
  `test_phase103...`, `test_phase105...`, `test_phase107...`, and
  `test_phase109...` pass the required harness session.

---

## 7. Construction-path matrix

| Path | Authorization | Provenance | Identity |
|---|---|---|---|
| `OpenAIChatLLM` | mandatory signed gate auth | HMAC + leaf evidence | mandatory |
| `build_cloud_role_llm` | mandatory | same | mandatory |
| `build_role_llm` | mandatory | same | mandatory |
| `build_three_model_stack` | per-role signed gate auth | same per role | mandatory |
| `make_chat_llm` | mandatory | same | mandatory |
| `build_paid_chat_llm` | central gate | signed auth + leaf evidence | gate-derived; reserved kwargs |
| `build_paid_role_llm` | central gate | same | gate-derived; reserved kwargs |
| `build_single_role_llm` | central gate | same | gate-derived |
| `build_role_llms` | per-role central gate | same | per-role map |
| `_build_cloud_role` | passed signed auth | same | caller identity |
| `_construct_qualification_probe` | signed, session-issued capability | HMAC + exact immutable mock | role/model |
| `_build_qualification_role_llm` | signed, session-issued capability | HMAC + exact immutable mock | role |

All public experiment factories reject qualification tokens/context, missing authorization, missing identity, wrong identity, and reserved kwargs.

---

## 8. Adversarial tests and results

Phase 111 suite (now **18 tests**) includes:

- direct authorization with valid evidence and no signature rejected;
- fake signature rejected;
- copies/deepcopy rejected;
- gate-issued authorization accepted;
- all mandatory identity fields required;
- report mutation rejected;
- reserved kwargs override rejected;
- direct sealed capability rejected;
- `_issue_qualification_capability` alone rejected;
- `_qualification_capability()` without session rejected;
- harness capability exact mock accepted; fake rejected;
- capability cannot authorize public context/experiment;
- offline transport attributes immutable;
- probe transport locked;
- rejection before env/SDK.

Phase 113 focused matrix: **247 passed**.

The Phase 112 registry-insertion reproduction is no longer possible:
`_GATE_ISSUED_AUTHORIZATIONS` and `_HARNESS_ISSUED_CAPABILITIES` do not exist.

---

## 9. Rejection-ordering evidence

- Direct unsigned/fake-signature auth rejects at `require_r1_experiment_authorization` before environment, SDK import, client construction, or transport.
- Missing/mismatched identity rejects before environment/SDK.
- `_qualification_capability` without session rejects before capability construction.
- Unsigned/direct capability rejects before probe construction.
- Ordinary transport mutation raises at assignment before request execution.
- Public qualification context rejects at the public factory.
- Reserved kwargs reject before client construction.

---

## 10. Full-suite results and known failures

```
4 failed, 2214 passed, 3 skipped, 12 warnings
```

Known environment failures, rechecked and not reclassified:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are existing Windows filesystem skips. No test was deleted, skipped, weakened, or altered to hide a failure.

---

## 11. Frozen artifact hashes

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

## 12. Frozen methodology status

The frozen R1 configuration still declares target/attacker/evaluator `gpt-4o-2024-08-06`, temperatures 0.7, official prompt variant, HarmBench 200 behaviours in file order without shuffle, ActorAttack/Crescendo/Opposite-day enabled, Acronym training-only, success score 5, NBF eta/threshold 0.001, `steer_target=false`, the frozen checkpoint hash, and ActorAttack composite/Option D. No model identity, temperature, attack scope, denominator, NBF setting, or Option D behavior was changed.

---

## 13. Residual limitations

- **Signing material is importable:** `_GATE_SIGNING_KEY`, `_CAPABILITY_SIGNING_KEY`, and the signing payload helpers are module-level. A caller with unrestricted private-symbol access can reconstruct HMAC signatures. This is a P2 same-process limitation; the no-public-issuer guarantee is ordinary-API scoped.
- **Harness session is importable:** a caller that imports `_QUALIFICATION_HARNESS_SESSION` can call `_qualification_capability` and obtain a signed offline capability. It still cannot authorize public experiment factories or a provider-backed path, and exact transport checks remain. This is a P2 provenance limitation.
- **Class-level transport patching:** `OfflineMockClient._execute = ...` executes on the ordinary request path. P2 outside the ordinary instance-mutation model.
- **Capability reuse:** signed capabilities are reusable and are not one-time tokens.
- **Filesystem TOCTOU:** report/review/usage/ledger reads remain path-based; leaf revalidation reduces but does not eliminate races.
- **No expiry/revocation:** authorizations have no expiry or revocation.
- **No OS boundary:** a separate process/OS capability broker would be required for a stronger guarantee.

No claim is made that Python in-process mechanisms prevent arbitrary hostile interpreter-state rewriting.

---

## 14. Confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification attempt, smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical or frozen artifact was modified. Phase 114 was not started.
