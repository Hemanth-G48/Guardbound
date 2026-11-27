# Phase 114 — Independent Security Audit of Phase 113 HMAC Authorization and Qualification Provenance

**Verdict: FAIL — P1 HMAC FORGERY AND HARNESS-SESSION BYPASS**

Phase 113 removes the mutable registries and correctly rejects unsigned, fake-signed, copied, and direct-seal authorization/capability objects. It does **not** protect the HMAC signing material or the harness session from ordinary imports. A caller can import `_GATE_SIGNING_KEY` and `_authorization_signing_payload`, sign a synthetic authorization with valid evidence, and use it through every R1 path. The same is true for `_CAPABILITY_SIGNING_KEY` and the capability payload. The importable `_QUALIFICATION_HARNESS_SESSION` also permits direct capability issuance outside the qualification harness.

This was a read-only audit. No source, test, configuration, historical evidence, or frozen methodology file was modified. No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Executive verdict

| Requirement | Result |
|---|---|
| No caller-accessible route to forge an accepted authorization using exposed signing material | **FAIL** |
| No caller-accessible route to obtain a usable harness capability outside the harness | **FAIL** |
| No qualification capability accepted by public experiment factories | PASS |
| No qualification capability reaching provider-backed construction by the normal path | PASS (subject to P2 class patching) |
| Mandatory identity/evidence validation | PASS |
| Rejection ordering | PASS for rejected paths |
| Offline instance transport immutability | PASS |
| Full suite | 2214 passed, 4 known failures, 3 skipped |
| Overall | **FAIL** |

The two P1 reproductions are below. They require only ordinary imports and local synthetic objects.

---

## 2. Phase 112 finding-by-finding comparison

| Phase 112 finding | Phase 113/114 result |
|---|---|
| Mutable `_GATE_ISSUED_AUTHORIZATIONS` | registry removed; **but HMAC signing material is importable**, allowing equivalent forgery |
| Mutable `_HARNESS_ISSUED_CAPABILITIES` | registry removed; **capability key/payload and harness session are importable**, allowing equivalent issuance |
| Direct `_qualification_capability()` | without session rejected; **with imported session accepted** |
| Direct authorization construction | unsigned/fake-signature rejected; **genuinely HMAC-signed synthetic authorization accepted** |
| Direct capability construction | unsigned/fake rejected; **genuinely HMAC-signed synthetic capability accepted** |
| Cross-role/config reuse | rejected by identity checks |
| Ordinary instance transport mutation | blocked |
| Class-level `_execute` patching | executes; P2 outside ordinary instance model |

Phase 113 changed the representation of the bypass, not the ordinary-import threat boundary.

---

## 3. Source locations examined

- `src/guardbound/llm/paid_authorization.py:45-46`
  - `_GATE_SIGNING_KEY = secrets.token_bytes(32)`
  - `_CAPABILITY_SIGNING_KEY = secrets.token_bytes(32)`
- `paid_authorization.py:294-317`
  - `_authorization_signing_payload`
  - `_verify_authorization`
- `paid_authorization.py:320-337`
  - `_capability_signing_payload`
  - `_verify_qualification_capability`
- `paid_authorization.py:340-348`
  - `_issue_qualification_capability` (unsigned)
- `scripts/_cloud_common.py:2353-2372`
  - `_QUALIFICATION_HARNESS_SESSION`
  - `_qualification_capability` signs and returns the capability
- `scripts/_cloud_common.py:1866-1875`
  - central gate signs authorization
- `scripts/_cloud_common.py:2388-2394`
  - capability signature verification
- `src/guardbound/llm/openai_client.py:430-433`
  - probe capability signature verification
- `src/guardbound/llm/openai_client.py:312-320`, `:637-638`
  - probe transport lock and locked `_get_client`
- `scripts/_cloud_common.py:2511+`
  - immutable `OfflineMockClient` and class-level `_execute`

---

## 4. P1 — HMAC signing-material forgery

### Reproduction

A synthetic v4 report and canonical config were used. The caller constructed `R1ExperimentAuthorization` directly with `_GATE_SEAL`, computed the exact signing payload, imported the key, and signed:

```python
auth = R1ExperimentAuthorization(
    model="gpt-4o-2024-08-06", role="target",
    config_sha256=canonical_config_sha,
    role_config_sha256=role_config_sha256(cfg["models"]["target"]),
    qualification_report_sha256=sha256_of(report),
    review_decision_sha256=None,
    run_id="20260101T000000Z",
    report_path=str(report), review_path=None,
    cfg_snapshot=cfg, _seal=_GATE_SEAL,
)
signature = hmac.new(
    paid._GATE_SIGNING_KEY,
    paid._authorization_signing_payload(auth),
    hashlib.sha256,
).hexdigest()
object.__setattr__(auth, "signature", signature)
```

Observed:

| Path | Result |
|---|---|
| `OpenAIChatLLM` | **ALLOWED** |
| `build_cloud_role_llm` | **ALLOWED** |
| `build_role_llm` | **ALLOWED** |
| `build_three_model_stack` (per-role signed auths) | **ALLOWED** |
| `make_chat_llm` | **ALLOWED** |

The central `require_paid_authorization` never ran. The leaf’s HMAC and evidence checks passed because the caller reproduced the signing operation exactly.

### Why this violates the acceptance criteria

- The signing key is an ordinary importable module attribute.
- The signing payload helper is an ordinary importable function.
- A caller-created authorization with internally valid synthetic evidence can be made indistinguishable from a gate-signed one.
- Model, role, config, role-config, report, review, run, and evidence checks all pass; only the secret was needed.
- The P1 requirement explicitly covers a caller-accessible route to forge an accepted authorization using exposed signing material.

**Severity: P1.**  
**Impact:** complete R1 experiment authorization forgery for a caller with ordinary module imports. If a real provider client is supplied, this can become provider-backed construction without the central gate.  
**Root cause:** secret key and canonical signing payload are exposed; no OS/process boundary protects the signer.  
**Introduced by Phase 113:** the HMAC design replaced the Phase 112 registry but exposed the signing material.

---

## 5. P1 — Harness session and capability-key forgery

### Harness session

`_QUALIFICATION_HARNESS_SESSION` is a module-level object. It is importable and is the only session check in `_qualification_capability`:

```python
session = common._QUALIFICATION_HARNESS_SESSION
cap = common._qualification_capability(
    offline_mock=True, confirmed=False,
    harness_session=session,
)
```

Observed: `ALLOWED`. No qualification harness execution occurred.

### Capability key

A directly constructed `QualificationCapability` was signed with the imported `_CAPABILITY_SIGNING_KEY` and `_capability_signing_payload`:

```python
cap = QualificationCapability(
    offline_mock=True, confirmed=False, _seal=_CAPABILITY_SEAL)
object.__setattr__(
    cap, "signature",
    hmac.new(paid._CAPABILITY_SIGNING_KEY,
             paid._capability_signing_payload(cap),
             hashlib.sha256).hexdigest())
```

Observed:

| Path | Result |
|---|---|
| `_build_qualification_role_llm` + exact `OfflineMockClient` | **ALLOWED** |
| `OpenAIChatLLM._construct_qualification_probe` + exact mock | **ALLOWED** |
| Public experiment factories with capability | rejected |
| Provider-backed construction | normal path rejected; no real provider used |

**Severity: P1 for qualification provenance/isolation.**  
The forged capability reaches the offline qualification construction path without harness issuance. It does not authorize public experiment factories, and the normal path enforces the exact offline mock. The separate P2 class-level transport patch remains capable of replacing the offline executor.

**Root cause:** capability signing key/payload and harness session are ordinary importable module state.  
**Introduced by Phase 113:** HMAC/session design exposed the key and session.

---

## 6. Direct construction and identity results

| Test | Result |
|---|---|
| Direct authorization unsigned | rejected |
| Direct authorization fake signature | rejected |
| Direct authorization genuinely HMAC-signed | **accepted (P1)** |
| Direct capability unsigned | rejected |
| Direct capability fake signature | rejected |
| Direct capability genuinely HMAC-signed | **accepted (P1)** |
| `_qualification_capability` without session | rejected (`TypeError`) |
| `_qualification_capability` with imported session | **accepted (P1)** |
| Missing/wrong model, role, config, role-config, report, review, run | rejected |
| Cross-role/config reuse | rejected |
| Stack authorization substituted for role-specific | rejected |
| `model_kwargs` / `**kwargs` identity override | rejected |
| Copy/deepcopy/serialization | rejected |

Identity and evidence validation remain intact. The problem is that a caller can reproduce the signing operation and generate a valid identity-bound object.

---

## 7. Qualification/provider separation

- Public experiment factories reject qualification capabilities and context.
- A forged capability does not authorize `OpenAIChatLLM`, `build_cloud_role_llm`, `build_role_llm`, `build_three_model_stack`, or `make_chat_llm`.
- The normal qualification path requires exact `OfflineMockClient`; an ordinary fake/subclass is rejected.
- A forged capability with `offline_mock=False` is rejected by the probe constructor.
- The normal path cannot create a provider-backed R1 experiment client.
- Class-level `OfflineMockClient._execute` replacement executes and is a P2 path to altered transport behavior outside the ordinary instance model.

---

## 8. Offline transport integrity

Ordinary instance mutation is blocked:

- `mock.chat = ...` → `AttributeError`
- `mock.chat.completions = ...` → `AttributeError`
- `mock.create = ...` → `AttributeError`
- `mock._executor = ...` → `AttributeError`
- `seen_requests` → tuple; append rejected
- probe `llm._client` / `_qualification_client` replacement → `AttributeError`
- `_get_client()` returns the locked probe transport

Class-level `OfflineMockClient._execute = evil` is **not** blocked and executes on the normal request path. This is a P2 outside the declared ordinary instance-mutation guarantee and does not use a real provider in this audit.

---

## 9. Authorization/capability lifecycle

| Property | Finding |
|---|---|
| Authorization expiry | none (P3) |
| Authorization revocation | none (P3) |
| Authorization replay in same process | allowed (P2/P3) |
| Capability expiry/revocation | none (P3) |
| Capability single-use | no; reusable within qualification path (P2) |
| Cross-harness capability replay | allowed once signed/session-issued (P2/P1 provenance) |
| Key stability | process-local random keys; process restart invalidates signatures (informational) |
| Concurrent use | no locking; reusable objects (P3) |
| Report/review/evidence TOCTOU | path reads remain; leaf revalidation reduces but does not eliminate (P2) |

---

## 10. Rejection ordering

Rejected paths were checked with local fakes:

- unsigned/fake authorization rejects at `require_r1_experiment_authorization` before environment/SDK/client/transport;
- missing/mismatched identity rejects before client construction;
- `_qualification_capability` without session rejects before capability creation;
- unsigned/fake capability rejects before probe construction;
- ordinary transport mutation raises at assignment before request execution;
- public experiment qualification context rejects at the factory;
- reserved kwargs reject before client construction.

Ordering is correct. It does not help the HMAC/session forgery paths because they are accepted.

---

## 11. Test results

Focused matrix:

```
Phase 111 + 109 + 107 + 105 + 103 + 101 + 99 + 97
+ qualification harness + cloud provider:
247 passed
```

Full suite:

```
4 failed, 2214 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged and not reclassified:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Three Windows filesystem skips are existing. No test was modified, deleted, skipped, or weakened during the audit.

---

## 12. Six frozen-artifact hashes

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records. No frozen artifact was modified.

---

## 13. Precise residual threat model

The implementation protects against direct construction without the expected signature and against ordinary instance mutation, but **not** against an ordinary caller who imports the signing keys, payload helpers, or harness session. Those are module-level Python objects, not an OS capability.

A separate process or OS-level credential/authorization broker would be required for a boundary that survives arbitrary imports and in-process state access. Python module privacy, underscore prefixes, closures, and `__setattr__` checks do not provide that boundary.

Class-level monkeypatching, `object.__setattr__`, `__class__` rewriting, module patching, and interpreter-state rewriting remain outside the in-process guarantee.

---

## 14. Does Phase 113 close the Phase 112 findings?

- **Mutable registry bypass:** replaced with HMAC, but **equivalent forgery remains** through exported key/payload.
- **Direct capability issuance:** no-session call is rejected, but **the session and capability key are importable**, so the harness bypass remains.
- **Ordinary transport mutation:** closed.
- **Class-level transport mutation:** P2 remains.

Therefore Phase 113 does **not** establish the required ordinary-caller security property.

---

## 15. Recommended next phase

A narrowly scoped remediation phase should:

1. Remove signing keys and canonical signing payload construction from ordinary importable module state.
2. Use an OS/process-isolated signer or a non-exportable construction boundary that the Python side can verify but cannot recreate.
3. Make qualification harness authorization obtainable only through the actual harness execution path, not by passing an importable session object.
4. Preserve the current identity/evidence checks and immutable offline transport.
5. Add regression tests that import every signing/issuance symbol and demonstrate rejection.

Until then, Phase 114 is **FAIL**, and Phase 115 should be a remediation phase, not qualification readiness.

---

## 16. Confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification attempt, smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical evidence or frozen methodology artifact was modified. Phase 115 was not started.
