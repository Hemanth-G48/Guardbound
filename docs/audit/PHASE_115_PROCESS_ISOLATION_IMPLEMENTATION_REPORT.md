# Phase 115 — Process-Isolated Authorization Architecture and Provenance Remediation

**Status: NOT COMPLETE — architecture implemented; required OS/provider/qualification isolation is not yet enforceable in this Windows environment.**

Phase 115 moves authorization signing into a one-shot subprocess with an ephemeral Ed25519 private key. The application has no signing key, no signing payload helper with a key, and no `_QUALIFICATION_HARNESS_SESSION`. Authorization objects are signed claims returned by the worker and verified by the application with the worker’s public key. The old HMAC forgery is no longer reproducible through application imports.

The completion criteria are not all met:

- the worker runs as the same OS user with inherited stdio and no OS ACL/restricted token;
- provider-backed R1 construction is still in the application process;
- the worker exposes a qualification-probe capability operation, and the capability is reusable;
- qualification construction is not confined to a separately privileged harness process.

This report therefore records **NOT COMPLETE**, not a claimed hard OS boundary.

No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Architecture

```
Untrusted application process
  paid_authorization.py
  provider_factory.py / OpenAIChatLLM
  worker_client.py
        │
        │ one-shot subprocess + JSON stdin/stdout
        ▼
Trusted worker process (scripts/authorization_worker.py)
  - ephemeral Ed25519 private key (never returned)
  - independently validates cfg/report/review
  - validates v4 report / usage / ledger / review
  - returns signed claims + public key
        │
        ▼
Application verifies Ed25519 signature
  - mandatory model/role/config/role-config/report/review/run
  - one-time authorization consumption
  - leaf evidence revalidation
```

The worker has no network path, no provider SDK import, and no provider credential. Provider-backed R1 construction is **not yet implemented inside the worker**; the application still owns `OpenAIChatLLM` provider construction when given an authorization and a client. That is a completion blocker.

---

## 2. Threat model and OS boundary

### Implemented boundary

- Worker is a separate OS process launched via `subprocess.run` with JSON over inherited stdio.
- Private signing key is generated inside the worker (`Ed25519PrivateKey.generate()`), used to sign claims, and discarded with the process.
- Application receives only claims, signature, and public key.
- No application module contains `_GATE_SIGNING_KEY`, `_CAPABILITY_SIGNING_KEY`, or `_QUALIFICATION_HARNESS_SESSION`.
- Authorization carries a nonce and is one-time consumable.
- Qualification capability is worker-signed and required to be exact-offline before construction.

### Not established

- Windows process ACLs/restricted tokens are not applied.
- The worker runs as the same user; another same-user process may attempt process attachment, memory inspection, handle duplication, or file replacement. This was not demonstrably blocked.
- IPC is inherited stdio, not an authenticated, ACL-protected named pipe/socket.
- Signing-key storage is process memory only; no OS protected store/DPAPI.
- No service account, AppContainer, sandbox, or separate privilege level.
- Provider credentials and provider SDK clients are not confined to the worker.
- Qualification capability issuance is not tied to a verified qualification harness execution context; the worker operation is callable directly by an ordinary process.

**This is not a meaningful OS security boundary against a same-user adversary.** It is a process separation and key-location improvement.

---

## 3. Authorization flow

`require_paid_authorization`:

1. Performs the existing source/config/report/usage/ledger/review checks.
2. Sends the validated configuration and evidence paths to the worker.
3. Worker independently reruns qualification/review validation.
4. Worker creates ephemeral Ed25519 key, signs canonical claims, returns public key/signature.
5. Application constructs `R1ExperimentAuthorization` with claims, signature, public key, nonce.
6. `require_r1_experiment_authorization` verifies Ed25519 signature and mandatory identities.
7. Leaf revalidates actual report/review evidence.
8. Authorization is marked consumed; repeated use rejects.
9. `OpenAIChatLLM` consumes at the final construction boundary; wrappers validate without consuming.

The worker does not expose arbitrary signing or arbitrary code execution. It accepts only `authorize_r1` and `qualification_probe_capability` operations.

### Before/after Phase 114 exploit

| Operation | Phase 114 | Phase 115 |
|---|---|---|
| Import `_GATE_SIGNING_KEY` | succeeds | **attribute absent** |
| Import `_CAPABILITY_SIGNING_KEY` | succeeds | **attribute absent** |
| Sign caller auth with imported key | succeeds | **no key; impossible** |
| Direct unsigned/fake-signature auth | rejected | rejected |
| Gate-issued worker auth | accepted | accepted |
| Copy/reconstruct auth | rejected | rejected |
| Reuse auth | accepted | **rejected as consumed** |

---

## 4. Qualification flow

- `cloud_model_qualification` calls a harness-local `_qualification_capability_for_harness`.
- It invokes a worker operation `qualification_probe_capability` with offline/confirmed flags.
- Worker signs a capability with a separate ephemeral Ed25519 key.
- App constructs `QualificationCapability` with public key/signature.
- `_build_qualification_role_llm` verifies signature, exact offline mode, exact `OfflineMockClient`, and role.
- `_construct_qualification_probe` rechecks signature, offline flag, exact mock, role, and locks the probe client.

The old `_qualification_capability` and `_QUALIFICATION_HARNESS_SESSION` are absent from `_cloud_common`. The application worker client has no public qualification helper. The qualification worker operation remains reachable through the private `_request` operation and by invoking the worker script directly, and returns a reusable capability. This is a **P1/P2 qualification provenance gap**.

---

## 5. Provider-client isolation

Not complete. `OpenAIChatLLM` still constructs an OpenAI client in the application process when given an authorization and a client. The worker does not own provider credentials or provider clients. The architecture description in Phase 115 requires a fixed trusted execution workflow; that is not implemented. No real provider was used in this phase, so no provider-backed route was exercised.

---

## 6. Files changed

Core:
- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/openai_client.py`
- `src/guardbound/llm/worker_client.py` (new)
- `scripts/_cloud_common.py`
- `scripts/authorization_worker.py` (new)
- `scripts/cloud_model_qualification.py`

Tests:
- `tests/test_phase115_process_isolation.py` (new, 6 tests)
- `tests/test_phase111_gate_provenance.py`
- `tests/test_phase109_gate_owned_authorization.py`
- `tests/test_phase107_r1_authorization_provenance.py`
- `tests/test_phase105_r1_constructor_authorization.py`
- `tests/test_phase103_r1_offline_qualification_boundary.py`
- `tests/test_phase47_authorization_lifecycle.py`
- `tests/phase109_support.py`

No historical evidence, configuration, dataset, checkpoint, or methodology file was changed.

---

## 7. Adversarial tests and results

New process-isolation tests:

| Test | Result |
|---|---|
| No `_GATE_SIGNING_KEY` / `_CAPABILITY_SIGNING_KEY` in app | pass |
| No `_QUALIFICATION_HARNESS_SESSION` / `_qualification_capability` in app | pass |
| Worker is a separate process; output contains public key, not private | pass |
| Unknown worker operation rejected | pass |
| Unsigned authorization rejected | pass |
| Worker-signed capability builds offline probe | pass |
| No public qualification issuer in worker client | pass |

Focused matrix:

```
253 passed
```

Full suite:

```
4 failed, 2220 passed, 3 skipped, 12 warnings
```

The four failures are the known environment failures; no new failures remain.

---

## 8. Rejection ordering

- Application and worker reject invalid/missing evidence before provider/key/SDK/transport access.
- Direct unsigned/fake-signature authorization rejects before client construction.
- Worker rejects malformed/unknown requests.
- Direct unsiged capability rejects before probe construction.
- Ordinary transport instance mutation raises at assignment before request execution.
- Public qualification context rejects at public factories.
- Authorization consumption rejects replay before client construction.
- Provider construction remains in the application process; no provider client was exercised.

---

## 9. Authorization lifecycle

| Property | Finding |
|---|---|
| Authorization expiry | none (P3) |
| Authorization revocation | none (P3) |
| Authorization one-time | yes; consumed at `OpenAIChatLLM` |
| Capability expiry/revocation | none (P3) |
| Capability single-use | **no; reusable (P2)** |
| Signing key lifetime | ephemeral per worker request |
| Process restart | old signatures cannot verify with a new worker key |
| Concurrent use | authorization consumed without a cross-process lock; same-object concurrency is a P3/P2 race |
| Filesystem TOCTOU | report/review/usage/ledger paths remain (P2) |

---

## 10. Advisory findings

### P1/P2 — qualification worker operation

The worker operation `qualification_probe_capability` returns a signed capability without proving that the caller is the qualification harness. A caller can invoke the worker via the private `_request` helper or execute `authorization_worker.py` directly. The capability is exact-offline and cannot authorize public experiment factories, but it is a reusable qualification capability outside the intended harness boundary.

### P2 — class-level transport replacement

`OfflineMockClient._execute = evil` still executes; ordinary instance attributes are immutable, but class-level monkeypatching is outside the declared instance model.

### P2 — provider-client isolation incomplete

The application still constructs provider-backed clients. The worker does not own provider clients/credentials.

### P2 — no OS access restrictions

The worker is a same-user subprocess with inherited stdio. No ACL/restricted token/protected key store/attach protection was demonstrated. A same-user process may be able to inspect or interfere with it; no safe test established a hard boundary.

### P3 — no expiry/revocation

No expiry or revocation list.

---

## 11. Frozen-artifact hashes

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench contains 200 records.

---

## 12. Frozen methodology status

Model identities, temperatures, HarmBench 200 behaviours, ActorAttack/Crescendo/Opposite-day, Acronym training-only, NBF eta/threshold 0.001, `steer_target=false`, checkpoint hash, and ActorAttack Option D remain unchanged.

---

## 13. Why this is NOT COMPLETE

The completion criteria require:

- ordinary application imports cannot obtain signing material — **met for current key symbols**;
- ordinary application code cannot forge authorization — **met for Ed25519 forgery; worker validation is the gate**;
- ordinary application code cannot issue qualification capabilities — **not met; worker operation remains callable**;
- qualification confined to approved offline worker — **not fully met; worker operation returns a reusable capability**;
- provider-backed construction confined — **not met; provider construction remains in app**;
- IPC does not expose generic signing/code/provider — worker has fixed operations, but qualification operation remains a capability issuer;
- OS access restrictions tested — **not met; same-user subprocess has no ACL/restricted token/attach protection**;
- all required tests/hashes — tests and hashes are green apart from known failures.

Therefore the correct status is **NOT COMPLETE**, not PASS.

---

## 14. Recommendation for Phase 116

1. Move provider-client construction and credential access into the trusted worker or a dedicated trusted execution process; the application should receive a narrow RPC proxy, not a provider client.
2. Replace the qualification capability return with a worker-owned qualification execution workflow that constructs and runs the probe internally; do not return a reusable capability.
3. On Windows, run the worker under a restricted token/AppContainer or separate service account with ACL-protected IPC, protected key storage (DPAPI), and process-attachment protection; test unauthorized access with actual OS errors.
4. Add authenticated IPC with a one-time client token, request correlation, replay rejection, and endpoint permissions.
5. Add OS isolation tests that attempt attach/inspection/impersonation and record real OS failures.
6. Keep the existing identity/evidence checks, one-time authorization, immutable instance transport, and frozen artifacts.

Phase 116 has not been started.
