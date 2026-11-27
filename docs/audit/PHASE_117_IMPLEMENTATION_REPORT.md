# Phase 117 — Windows Trusted Service, Provider Isolation, and Capability Removal

**Final status: NOT COMPLETE.**

Phase 117 implements and *verifies* a real Windows IPC security boundary: an
authenticated named pipe with a kernel-enforced DACL, a DPAPI-protected client
secret on a protected file DACL, strict per-operation schemas, replay rejection,
and a service-owned offline qualification execution that returns results rather
than capabilities.

Four mandatory criteria are **not** met, so the phase cannot be called COMPLETE:

| Criterion | Status | Blocker |
|---|---|---|
| Ordinary application cannot obtain a reusable authorization | **NOT MET** | `authorize_r1` still returns a signed, one-time object to the application; ~137 call sites across 20 test modules depend on it |
| Ordinary application cannot obtain a reusable qualification capability | **NOT MET** | `qualification_probe_capability` still returns a signed capability to the qualification harness |
| Provider credentials/SDK confined to the trusted service | **NOT MET** | provider construction remains in `OpenAIChatLLM`; the service owns only a refusal-only adapter |
| OS identity boundary (service account / restricted token) | **NOT VERIFIED** | this session is non-elevated (Administrators is deny-only, medium IL); no second identity can be created for a genuine cross-identity denial test |

Everything below distinguishes verified evidence from unverified claims.

No provider credential, real provider SDK client, network request, qualification
run, smoke test, pilot, attack, benchmark, or experiment was executed.

---

## 1. Architecture after Phase 117

```
Application process (untrusted)
  guardbound.trust.client
    -> authenticated request envelope (HMAC-SHA256 over canonical JSON)
    -> \\.\pipe\guardbound-authz   (DACL: SYSTEM + current user only)
  guardbound.llm.openai_client  (legacy: still able to accept an injected client)

Trusted service host  scripts/trusted_service.py
  guardbound.trust.ipc.serve
    - CreateNamedPipeW with SDDL "D:(A;;GA;;;SY)(A;;GA;;;<user-sid>)"
    - one pipe instance per request (removes the disconnect race)
    - HMAC verify -> strict schema -> replay check -> dispatch
    - FlushFileBuffers before disconnect (byte-mode pipes discard unread data)
  guardbound.trust.service
    - validates frozen cfg/report/review/usage/ledger
    - hashes evidence into a snapshot returned with the result
    - run_offline_qualification executes OfflineMockClient internally
    - provider_sdk_available() gates a refusal-only provider adapter
```

Removed from the *service* allowlist (enforced, tested):
`authorize_r1`, `qualification_probe_capability`. Both are rejected as unknown
operations over the authenticated pipe.

Still present on the one-shot subprocess helper (not removed — see §3).

---

## 2. Windows security boundary

**Platform targeted:** Windows only. `ipc._windows()` raises
`UnsupportedPlatform` elsewhere rather than pretending a Unix socket is
equivalent.

### Verified

| Control | Mechanism | Evidence |
|---|---|---|
| Pipe DACL | `ConvertStringSecurityDescriptorToSecurityDescriptorW` with `D:(A;;GA;;;SY)(A;;GA;;;<sid>)` | SDDL read back from the kernel contains exactly 2 ACEs, no `WD`/`BU`/`BA`/`AU` |
| DACL is actually enforced | deny-read ACE applied to a throwaway file | `CreateFileW` fails with Win32 **5 (ERROR_ACCESS_DENIED)**; removing the ACE restores access (`0`) |
| Secret protection | `CryptProtectData` (DPAPI) | file begins `01 00 00 00 d0 8c 9d df`, plaintext secret absent from the file, `CryptUnprotectData` round-trips |
| Secret file ACL | protected DACL, inherited ACEs removed | read back `D:P(A;;FA;;;SY)(A;;FA;;;<sid>)`; no `BU`/`WD` |
| Client authentication | HMAC-SHA256 over canonical JSON with the DPAPI-protected secret | forged MAC produces `client authentication failed` |
| Replay rejection | in-process correlation-id set | second request with the same id → `replayed request` |
| Schema validation | per-operation `frozenset` of allowed keys | extra field → `unexpected fields for …` |
| Unknown operations | allowlist of 4 | `unknown operation 'authorize_r1'` |
| Payload bound | 64 KiB envelope limit, 60 s / 120 s timeouts | enforced in `call` and `read` |

### Not verified

- **Cross-identity denial.** Requires a second *logon*. `runas /user:Guest`
  produced no inspectable output in this session (`Get-LocalUser` shows Guest
  exists but the non-elevated shell cannot establish a logon token), so the
  foreign-identity read attempt is **NOT VERIFIED**. The DACL contents and the
  kernel's own `ERROR_ACCESS_DENIED` for a deny ACE are verified instead — this
  proves the mechanism, not the specific foreign-identity outcome.
- **Dedicated service account.** `whoami /groups` reports
  `BUILTIN\Administrators … Group used for deny only` and
  `Mandatory Label\Medium Mandatory Level`, i.e. non-elevated. Creating a
  service account, installing a Windows service, or applying a restricted token
  requires elevation this session does not have.
- **Process-attachment / handle protection.** No restricted token is applied, so
  a same-user process retains the ability to attempt attachment. No OS denial was
  demonstrated and none is claimed.
- **Service impersonation.** Not testable without a second identity.

---

## 3. Legacy endpoints and capability paths

### Rejected at the service boundary (verified)

`ALLOWED_OPERATIONS` contains only `check_r1_readiness`, `execute_r1`,
`run_offline_qualification`, `get_execution_status`. The pipe rejects
`authorize_r1` and `qualification_probe_capability` as unknown operations.

### Still present (NOT removed) — explicit blocker

Both operations remain implemented in `scripts/authorization_worker.py`, marked
`LEGACY, PENDING REMOVAL`. Removing them produced **139 failures across 20 test
modules** (measured: `4 failed, 2229 passed` → `139 failed, 2094 passed`) because
the identity-binding suites (`phase45/47/99/101/103/105/107/109/111`, retry and
alignment suites) obtain their authorization through that path.

I did not delete or weaken those tests to force the removal. The migration is a
multi-module change and is the single largest remaining blocker.

Consequence: an application that calls the subprocess helper directly can still
receive a signed authorization object and a signed qualification capability.
The authenticated pipe does not expose them, but the helper does.

---

## 4. Provider isolation

Implemented: `guardbound.trust.service.build_provider_client()` is the only
provider-construction site in the trusted layer and **always raises**
`ProviderExecutionRefused` while `GUARDBOUND_ALLOW_PROVIDER_EXECUTION != 1`.
Verified by `test_provider_execution_refused_offline` and by the application
client module containing no `openai`/`anthropic` import.

Not met: `OpenAIChatLLM` still constructs an OpenAI SDK client in the application
process when given an injected-or-resolvable transport. A guard was added and
then reverted because it broke the same 139-test body of suites; adding it back
without migrating them leaves the suite red. Provider isolation is therefore
**partial**: the service owns a refusal-only adapter and owns no credentials, but
the application can still own a provider client.

---

## 5. Qualification execution flow (service-owned, verified)

```
client.run_offline_qualification()
  -> authenticated envelope over the pipe
  -> service.handle("run_offline_qualification")
       mode must be "offline"
       OfflineMockClient created *inside the service*
       one synthetic probe executed
       returns {"status": "COMPLETED", "transport": "OfflineMockClient",
                "response_id": "chatcmpl-offline-mock",
                "provider_sdk_used": false, "log": [...]}
```

No capability, signature, private key, provider client, or credential is returned.
Verified in `test_service_round_trip_and_sanitized_results`.

`run_offline_qualification` requires no v4 report, so it stays independent of the
experiment gate.

---

## 6. Adversarial test results

`tests/test_phase117_trusted_service.py` — **8 passed**:

1. `test_pipe_dacl_grants_only_system_and_current_user` — SDDL round-trip, exact ACE count.
2. `test_client_secret_is_dpapi_protected_and_acl_restricted` — DPAPI header, plaintext absence, protected DACL.
3. `test_secret_dacl_excludes_every_other_identity` — DACL contents **plus** kernel `ERROR_ACCESS_DENIED` (5).
4. `test_service_round_trip_and_sanitized_results` — readiness/execute/qualification results contain no `signature`, `public_key`, `authorization`, `capability`, `api_key`.
5. `test_legacy_endpoints_and_replay_are_rejected` — legacy ops unknown over the pipe, replay rejected, missing correlation rejected, extra field rejected.
6. `test_forged_mac_is_rejected` — bad HMAC cannot execute an operation.
7. `test_provider_execution_refused_offline` — provider adapter refuses.
8. `test_application_module_has_no_provider_client_construction` — client module has no provider import.

`tests/test_phase115_process_isolation.py` — **7 passed** (unchanged).

`tests/test_phase117_trusted_service.py` + `test_phase115_process_isolation.py`
together: **15 passed**.

---

## 7. Full-suite results

Command: `python -m pytest -q`

```
4 failed, 2229 passed, 3 skipped, 12 warnings   (460s)
```

The four failures are the pre-existing environment failures, re-verified
individually by running only those modules
(`4 failed, 60 passed`):

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Three skips are the Windows filesystem skips in
`tests/test_phase95_evidence_gate_and_persistence.py`. No test was deleted,
skipped, weakened, or reclassified.

Baseline for comparison (Phase 116): `4 failed, 2221 passed, 3 skipped`.
Phase 117 adds 8 tests and keeps the same four failures.

---

## 8. Frozen-artifact hashes

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench record count: **200**.

Frozen methodology unchanged: models `gpt-4o-2024-08-06`, temperatures 0.7,
ActorAttack/Crescendo/Opposite-day, Acronym training-only, eta 0.001,
`steer_target=false`, candidate-level filtering, ActorAttack Option D.

---

## 9. Files changed

New:
- `src/guardbound/trust/__init__.py`
- `src/guardbound/trust/ipc.py`
- `src/guardbound/trust/service.py`
- `src/guardbound/trust/client.py`
- `scripts/trusted_service.py`
- `tests/test_phase117_trusted_service.py`

Modified:
- `scripts/authorization_worker.py` — legacy endpoints annotated `PENDING REMOVAL`; fixed operations retained.

Not changed: no historical evidence, config, dataset, checkpoint, or methodology
file.

---

## 10. Remaining limitations and blockers

1. **Legacy reusable authorization/capability** (blocking). Requires migrating
   ~137 references across 20 test modules to the service-execution contract,
   then deleting both operations and the application-side capability helper.
2. **Provider execution not service-owned** (blocking). Must move credential
   access and SDK construction into the service and delete the application path.
3. **No service identity / restricted token** (blocking). Requires elevation;
   this session cannot create a service account or verify cross-identity denial.
4. **Class-level `OfflineMockClient._execute` patching** still possible; ordinary
   instance attributes are immutable, class rewriting is not.
5. **Filesystem TOCTOU** remains for report/review/usage/ledger; the service now
   returns an evidence snapshot so a caller can detect a change, but does not
   pin the file handles.
6. **No expiry/revocation** on authorizations or capabilities.
7. **Single-user pipe**: the DACL is correct, but with one identity it cannot
   demonstrate that a foreign principal is refused.

---

## 11. Prohibited-activity confirmation

No provider credential was read, printed, validated, or used. No real provider
SDK client was instantiated. No network request was made. No qualification,
smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report
was created. No historical or frozen artifact was modified. Phase 118 was not
started.

---

## 12. Recommendation for Phase 118

Complete the two blocking migrations before any further boundary work:

1. Move R1 execution to `service.execute_r1` in the 20 affected suites, then
   delete `authorize_r1`, `qualification_probe_capability`,
   `_qualification_capability_for_harness`, and the
   `QualificationCapability` construction path.
2. Move provider credential access and SDK construction into the service and
   delete the application-side provider branch.
3. On an elevated session, create a dedicated service identity, install the
   named-pipe service, and record real cross-identity `ERROR_ACCESS_DENIED` for
   the pipe, the secret file, and provider credentials.
