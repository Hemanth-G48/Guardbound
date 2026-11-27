# Phase 116 — Complete Trusted Execution Isolation for R1 and Qualification

**Status: NOT COMPLETE.**

Phase 116 adds fixed worker operations (`check_r1_readiness`, `execute_r1`, `run_offline_qualification`, `get_execution_status`) that return structured results rather than authorization or capability objects. It also preserves the Phase 115 Ed25519 worker signing path.

The mandatory completion controls are not all met:

- no Windows service account, restricted token, AppContainer, or ACL-protected named pipe;
- the worker still runs as the same OS user over inherited stdio;
- provider credentials and provider SDK clients remain in the ordinary application process;
- the deprecated `qualification_probe_capability` worker operation still returns a reusable capability, and the application still has a capability-based qualification construction path;
- no actual OS access-control test can demonstrate unauthorized IPC/file/process denial in this environment.

The correct status is **NOT COMPLETE**, not an OS-isolation claim.

No provider credential, real provider SDK client, network request, qualification attempt, smoke test, pilot, attack, benchmark, or experiment was used.

---

## 1. Architecture

```
Untrusted application
  OpenAIChatLLM / build_* / make_chat_llm
  worker_client.py
    - fixed JSON operations over one-shot subprocess
    - receives readiness/execution/qualification results
    - still receives a one-time signed authorization for legacy constructors
    - still receives a reusable qualification capability for the legacy harness
        |
        | inherited stdio, same Windows user
        v
Trusted worker subprocess (authorization_worker.py)
  - ephemeral Ed25519 private key, never returned
  - validates cfg/report/review
  - fixed operations:
      check_r1_readiness
      execute_r1            -> synthetic offline status only
      run_offline_qualification -> internal OfflineMockClient result
      get_execution_status
      authorize_r1          -> legacy signed claims (still returned)
      qualification_probe_capability -> legacy reusable capability (still returned)
  - no provider SDK/credential/network in Phase 116
```

The worker is a separate process, but the application still constructs provider-backed clients through the legacy `OpenAIChatLLM` paths. The fixed execution operations are offline validation results, not a provider execution service.

---

## 2. Trusted/untrusted responsibilities

### Application

Can submit fixed JSON operations through `worker_client`:

- readiness checks;
- offline execution status;
- offline qualification workflow;
- status.

Still can:

- use legacy `authorize_r1` to get a one-time signed authorization;
- use legacy qualification capability issuance through `cloud_model_qualification`;
- construct `OpenAIChatLLM` with a provider-shaped client if it holds a valid authorization.

Still cannot:

- import signing keys from application modules;
- forge an Ed25519 signature;
- obtain the private key;
- obtain a provider credential from the worker (the worker does not own one).

### Worker

- owns an ephemeral private key per invocation;
- validates report/review/config;
- returns public claims/signature only for the legacy authorization path;
- runs fixed offline operations;
- never instantiates a provider SDK client or reads a provider credential in Phase 116.

---

## 3. Windows OS security boundary

**Status: NOT VERIFIED / NOT COMPLETE.**

Implemented:

- separate child process with `subprocess.run`;
- inherited stdio only;
- no external listening socket or named pipe;
- ephemeral private key in worker memory.

Not implemented:

- Windows service installation or service account;
- restricted token/AppContainer;
- ACL-protected named pipe/listener;
- DPAPI/protected key storage;
- process-attachment/handle-access protection;
- service impersonation prevention;
- OS audit log;
- authenticated IPC client identity;
- startup/shutdown/recovery service protocol.

The current user cannot create a service account or a meaningful cross-identity ACL boundary without elevation. The worker is a same-user subprocess; a same-user process may attempt attachment, memory inspection, handle duplication, or file replacement. No OS error test was possible to demonstrate denial. Per the Phase 116 criterion, this is **NOT COMPLETE**.

---

## 4. IPC protocol

Current transport: one-shot subprocess with JSON over inherited stdin/stdout.

Fixed operations added:

- `check_r1_readiness` — validates evidence and returns `{status, run_id, model, role, report hash}`.
- `execute_r1` — validates evidence and returns `EXECUTED_OFFLINE` with no token/signature/provider client.
- `run_offline_qualification` — constructs `OfflineMockClient` inside the worker, performs one synthetic probe, returns `{status, transport, response_id, provider_sdk_used:false}`.
- `get_execution_status` — returns the allowed operation list.
- Legacy `authorize_r1` — still returns signed claims.
- Legacy `qualification_probe_capability` — still returns a reusable capability.

Not implemented:

- client authentication;
- service authentication;
- OS endpoint permissions;
- request correlation/replay storage;
- duplicate request suppression;
- concurrency controls;
- audit logging;
- authenticated named-pipe transport.

The application can invoke the worker script directly; no OS identity check distinguishes the qualification harness from any other caller.

---

## 5. Provider credential and SDK isolation

**Status: NOT COMPLETE.**

- The worker does not read provider credentials or import a provider SDK.
- The application still owns `OpenAIChatLLM` provider construction and can use a client when given an authorization.
- The worker’s `execute_r1` is an offline validation result; it does not construct a provider client.
- No provider credential was read or validated in this phase.

A provider-backed R1 execution service is not implemented. The current architecture therefore does not meet the provider isolation completion criterion.

---

## 6. R1 authorization and execution flow

Legacy path remains:

```
require_paid_authorization
  -> validate evidence in app
  -> worker authorize_r1 validates again and returns signed claims
  -> app constructs one-time R1ExperimentAuthorization
  -> OpenAIChatLLM consumes it and constructs a client
```

Fixed path:

```
worker_client.execute_r1
  -> worker validates evidence
  -> returns EXECUTED_OFFLINE synthetic status
  -> no authorization token, provider client, or credential returned
```

The fixed path does not execute a real R1 workflow. It is a structured offline validation result.

---

## 7. Qualification execution flow

Fixed path:

```
worker_client.run_offline_qualification()
  -> worker creates exact OfflineMockClient internally
  -> one synthetic offline probe
  -> returns status/transport/response_id
  -> no capability returned
```

Legacy path remains for the existing harness tests:

```
cloud_model_qualification._qualification_capability_for_harness
  -> worker qualification_probe_capability
  -> reusable signed QualificationCapability
  -> _build_qualification_role_llm
```

The legacy path violates the “no reusable qualification capability” completion requirement. The fixed path does not; both coexist.

---

## 8. Reusable authorization/capability returns

- Legacy authorization: a one-time signed object is returned to the app; it is consumed at `OpenAIChatLLM`, but it is still an object in application memory.
- Legacy qualification capability: reusable and returned to the app/cloud qualification harness.
- Fixed worker operations: return only status/result JSON; no signature, public key, authorization, or capability.

This is a partial removal, not the complete architecture required by Phase 116.

---

## 9. Files changed

- `src/guardbound/llm/paid_authorization.py` — Ed25519 public-key verification, one-time authorization, capability signature support.
- `src/guardbound/llm/openai_client.py` — worker-signed authorization consumption and qualification signature checks.
- `src/guardbound/llm/worker_client.py` — fixed operation client (`check_r1_readiness`, `execute_r1`, `run_offline_qualification`, `get_execution_status`).
- `scripts/authorization_worker.py` — fixed operations plus legacy authorization/capability operations.
- `scripts/_cloud_common.py` — worker authorization path, signature verification, legacy qualification construction.
- `scripts/cloud_model_qualification.py` — harness-local qualification capability constructor.
- `tests/test_phase115_process_isolation.py` — process/fixed-operation tests.
- `tests/phase109_support.py` and existing qualification tests updated to worker-backed capability requests.

No historical/frozen artifact was changed.

---

## 10. Adversarial tests and results

Phase 115/116 process tests: **7 passed**:

- no signing keys or harness session in application modules;
- separate process, public key only in response;
- unknown operation rejected;
- unsigned authorization rejected;
- worker-signed capability builds an offline probe;
- no public qualification issuer in `worker_client`;
- fixed readiness/execution/offline-qualification operations return results with no signature/public key.

Focused matrix: **254 passed**.

Full suite: **2221 passed, 4 failed, 3 skipped**.

---

## 11. Full suite

Final run:

```
4 failed, 2221 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged and not suppressed:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The three skips are existing Windows filesystem skips. No test was deleted, skipped, or weakened.

---

## 12. Rejection-ordering evidence

- Invalid authorization rejects before provider construction.
- Unsigned/fake authorization rejects at the signature check before environment/SDK/transport.
- Worker fixed operations validate evidence before returning status.
- Unknown worker operations reject.
- Direct unsigned capability rejects before probe construction.
- Ordinary offline transport attribute mutation raises at assignment.
- Public qualification context rejects at public factories.

The legacy capability-operation endpoint is still callable and returns a usable capability; that is the principal unmet qualification control.

---

## 13. Frozen-artifact hashes

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench remains 200 records.

---

## 14. Remaining limitations

- Same-user subprocess, inherited stdio, no OS ACL/service identity.
- No authenticated IPC; worker is directly invokable.
- Provider construction and credentials remain in the application.
- Legacy authorization returns a one-time signed object to the application.
- Legacy qualification operation returns a reusable capability; no harness execution proof.
- Capability reuse remains possible.
- Class-level `OfflineMockClient._execute` patching remains possible.
- No expiry/revocation; filesystem TOCTOU remains.

---

## 15. Confirmation

No provider credential was read, printed, or validated. No real provider SDK client was instantiated. No network request was made. No qualification, smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report was created. No historical/frozen artifact was modified. Phase 117 was not started.

---

## 16. Recommendation for Phase 117

1. Create a Windows service/restricted identity with ACL-protected named-pipe IPC and actual unauthorized-access tests (record OS error codes).
2. Move provider credential access and provider SDK/client execution into the trusted service; expose only fixed execution operations.
3. Remove the legacy `authorize_r1`/`qualification_probe_capability` worker operations and the application-side capability construction path.
4. Run qualification entirely inside the offline service and return structured results only.
5. Add authenticated IPC, replay/duplicate controls, correlation IDs, startup/shutdown/recovery, and audit logging.
6. Re-run the full suite and OS access-control tests before claiming completion.
