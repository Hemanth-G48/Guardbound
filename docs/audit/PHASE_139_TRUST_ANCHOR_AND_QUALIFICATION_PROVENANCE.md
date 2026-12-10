# Phase 139 — Operator-Assisted Trust Anchor, Windows Identity Isolation, and Qualification Provenance

**Date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound`  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Phase 138 predecessor:** `docs/audit/PHASE_138_REMEDIATION_REPORT.md` (consolidated)  
**Final status:** `BLOCKED — SECURITY PROPERTY NOT ESTABLISHED`

**Immediate cause:** no operator-approved trust anchor or dedicated Windows service identity exists. The code contract is implemented and tested, but the live boundary is not provisioned. The current IPC secret remains same-user readable, the qualification evidence directories grant write access to `Authenticated Users`, and historical qualification evidence is unauthenticated. No paid call, model inference, qualification probe, R1 run, or attack was performed.

---

## 1. Executive summary

### 1.1 Component results

| Component | Result |
|---|---|
| Trust-anchor architecture | **Designed; not approved/provisioned.** A dedicated service identity + service-owned Ed25519 key + pinned public anchor is the recommended architecture. No `guardbound-svc` account, service, private key, or anchor exists. |
| Trust-anchor code contract | **Implemented and unit-tested.** `src/guardbound/trust/attestation.py` requires a pinned anchor SHA-256, verifies issuer/key/subject/operation/scope/time/nonce/revocation, and provides service-signed hash-chained usage records. |
| Legacy self-certifying verifier | **Retired.** `src/guardbound/llm/paid_authorization.py:294-306` now always returns `False`; it no longer reads `capability.public_key`. The type remains only for historical tests/compatibility. |
| Windows service identity | **Blocked.** Host is non-elevated (`CSLAB`, SID `…-1002`, Administrators deny-only); `guardbound-svc` does not exist. |
| Private-key ownership/ACL | **Not established.** No signing key exists. The IPC client secret is DPAPI-protected but decryptable by the same user (`len=32`); its DACL is `SYSTEM + CSLAB` only, with no service SID. |
| IPC authentication | **Same-user shared-secret HMAC, not a service boundary.** `ipc.py:603-617,642-655` authenticates possession of a user-scoped secret; it does not verify the client SID or a service identity. |
| Cross-identity Windows tests | **Not executed.** Only `CSLAB` has an active console session. `kainu` is an enabled non-admin account but has no provided logon/credential; `ADMINIT` is an administrator. The three second-logon tests and two operator-only tests skip. |
| Capability forgery resistance | **Code contract passes; production not live.** 17 adversarial unit tests reject attacker keys, wrong issuer/key/subject/scope, expiry, replay, revocation, malformed/unknown schemas. |
| Usage/evidence forgery resistance | **Code contract passes for the new signed chain; production not live.** No service writer exists; historical v1 usage remains unsigned and writable. |
| Historical qualification evidence | **Unauthenticatable.** v1 is `NOT_QUALIFIED`; 96 sidecar rows / 60 unique request IDs; 36 exact duplicate attacker rows; unique-ID totals match the report, all-row totals double tokens/spend. No capability, service identity, signature, chain, run/arm/version fields. |
| Qualification v4 | **Not produced.** 0 `*.v4.json` files; the v4 gate rejects the historical v1 report as legacy. Design/readiness only; `NOT EXECUTED`. |
| Frozen artifacts | **Unchanged.** All eight expected SHA-256 values match; `CHANGED_COUNT=0` after the full suite. |
| Full suite | **2,626 collected / 2,613 passed / 4 failed / 9 skipped / 0 errors / 141.56 s.** The four failures are the documented baseline failures. |

### 1.2 Bottom line

The repository now contains a **sound code contract** for a trust anchor, capabilities, and signed usage evidence, and the old self-certifying capability verifier has been retired. That is not a deployed security boundary. The client still runs as the same Windows user as the service host, can decrypt the IPC secret, and can write the evidence directories. The trust anchor and service identity require an elevated operator and a human key-custody/provisioning decision. No boundary is claimed.

---

## 2. Repository baseline and working-tree state

### 2.1 Checkout

```text
HEAD: e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch: main
Host: DESKTOP-PVCRPVT
OS: Windows (win32)
```

The working tree was already dirty at Phase 139 start. Existing Phase 138 changes and untracked files were preserved; no reset, clean, or discard was performed.

Pre-existing/modified at start and end:

```text
 M HANDOFF.md
 M README.md
 M results/experiments/E1/manifest.jsonl
 M scripts/audit_prompt_fidelity.py
 M scripts/cloud_pilot.py
 M src/guardbound/paper_protocol.py
 M tests/test_experiments.py
?? docs/audit/COMPLETE_REPRODUCTION_AUDIT.md
?? docs/audit/PHASE_138_REMEDIATION_REPORT.md
?? results/audit/prompt_fidelity_phase138_e36f092_2026-11-30.json
?? results/preflight/
?? scripts/preflight_r1.py
?? scripts/set_openai_key.ps1
?? tests/test_phase138_offline_remediation.py
?? tests/test_preflight_r1.py
?? tests/test_set_openai_key.py
```

Phase 139 added/changed:

```text
?? src/guardbound/trust/attestation.py
 M src/guardbound/llm/paid_authorization.py
?? tests/test_phase139_trust_anchor.py
 M tests/test_phase136_qualification_provenance.py
?? docs/audit/PHASE_139_TRUST_ANCHOR_AND_QUALIFICATION_PROVENANCE.md
```

### 2.2 Phase 138 conclusions preserved

- G-23 test isolation: closed.
- G-27 ActorAttack prompt audit: closed.
- G-21: partial (`N_retry` hardcoded; `nbf.mode` runtime-unread).
- G-12 HarmBench validation/test disjointness: unverified.
- G-19 commit-to-results linkage: unverified.
- CPU/GPU parity: unverified.
- ActorAttack turn-scope and evaluator-temperature decisions: documented, not changed.
- Frozen R1 artifacts and historical evidence: unchanged.
- Phase 138 test baseline: 2,609 collected / 2,596 passed / 4 failed / 9 skipped. Phase 139 adds 17 tests: **2,626 / 2,613 / 4 / 9**.

The Phase 138 report is the consolidated file; the separate `REPRODUCTION_GAP_REGISTER.md`, `REPRODUCTION_READINESS_MATRIX.md`, `PAPER_RESULT_TRACEABILITY.md`, and `REPRODUCTION_EXECUTION_PLAN.md` paths are not present as separate files in this checkout. Their content is retained in `docs/audit/COMPLETE_REPRODUCTION_AUDIT.md`.

### 2.3 Restrictions honored

No paid API call, model inference, qualification probe, R1/attack experiment, external provider contact, frozen artifact change, historical evidence rewrite, fabricated qualification report, or ACL weakening occurred.

---

## 3. Threat model

### 3.1 Assets

- Service signing private key (does not exist yet).
- Pinned issuer public anchor (does not exist yet).
- Qualification/usage evidence and the service attestation chain.
- IPC authentication secret and named-pipe endpoint.
- Provider credential (not present).
- Frozen R1 artifacts and historical qualification records.

### 3.2 Adversaries and trust assumptions

- **Ordinary client/operator process:** same Windows user, trusted application code, but not trusted to read service secrets or write service evidence.
- **Foreign Windows identity:** a different non-admin SID, must not access privileged IPC operations.
- **Anonymous/unauthenticated process:** must be denied, but anonymous-token denial is not a DACL proof (Phase 123 confound).
- **Same-user hostile process:** structurally indistinguishable from the client without a separate service identity. The current `paid_authorization.py` docstring already states that arbitrary hostile in-process code is outside its guarantee.
- **Forged evidence author:** can write JSON, run Python, and replace any file the client can write.

### 3.3 Threat table

| ID | Threat | Current status | Evidence |
|---|---|---|---|
| T1 | Client reads service signing private key | **NOT MITIGATED — no key exists.** The only protected secret is the IPC HMAC secret; this process decrypts it (`len=32`). | `ipc.py:383-398`; `load_client_secret()` from a non-service process |
| T2 | Client replaces trusted public anchor | **NOT MITIGATED — no anchor exists.** Default path `C:\ProgramData\Guardbound\trust\issuer.ed25519.json` is absent; design requires protected provisioning. | `attestation.py:107-116`; filesystem probe |
| T3 | Client forges a capability | **CODE CONTRACT PASS; production blocked.** Legacy verifier retired; new verifier rejects attacker keypairs and invalid fields, but no live gate uses it. | `paid_authorization.py:294-306`; `attestation.py:302-363`; 17 tests |
| T4 | Client fabricates usage evidence | **NOT MITIGATED in production.** Historical v1 schema has no service identity, capability, signature, or hash chain. New signed schema exists only in code. | `_cloud_common.py:179-201,323-350`; usage rows below |
| T5 | Client modifies issued evidence | **NOT MITIGATED in production.** `results/qualification` grants `Authenticated Users:(M)`; no signed production evidence exists. New chain verifier detects tampering/deletion/reordering/truncation in unit tests. | `icacls results\qualification`; `attestation.py:465-556` |
| T6 | Foreign SID accesses privileged IPC | **NOT EXECUTED.** Pipe DACL is `SYSTEM + CSLAB`; no foreign logon test. | `verify_cross_identity_ipc.py --probe`; `quser` |
| T7 | Client impersonates service identity | **NOT MITIGATED — no service identity exists.** Same Windows user; no separate SID. | `whoami`; `guardbound-svc` absent |
| T8 | Same-user process authenticates to IPC with the shared secret | **NOT MITIGATED.** HMAC secret is DPAPI user-scoped and decryptable by this process; no client-SID check. | `ipc.py:238-268,603-617`; `same_user_decrypt_len 32` |

---

## 4. Trust-anchor architecture decision

### 4.1 Options evaluated

| Option | Feasible on this host? | Does it establish the required boundary? | Verdict |
|---|---|---|---|
| **A. Dedicated Windows service identity + service-owned Ed25519 key + pinned public anchor** | **No, not without elevation.** `guardbound-svc` does not exist; session is non-elevated and Administrators is deny-only. | **Yes** if provisioned with a service-only private-key ACL, pinned public anchor, and client SID authorization. | **Recommended; operator approval required.** |
| **B. Operator-injected pinned public key in a protected location** | Only after a protected ACL exists. Today no anchor path exists and the client can write repo/evidence paths. | **Only if** the anchor path is writable only by SYSTEM/service, not by the client; otherwise the client can replace the anchor and config. | **Provisioning mechanism for A; not a boundary by itself.** |
| **C. CNG/TPM-backed non-exportable private key** | TPM query is **Access denied**; CNG providers are present (`Microsoft Software Key Storage Provider`, `Microsoft Platform Crypto Provider`), but no key/cert exists. | Could improve private-key custody **after** A exists; not usable now and not a substitute for a service identity. | **Not selected in this phase.** |

### 4.2 Host capability evidence

- `whoami /user`: `desktop-pvcrpvt\cslab`, SID `S-1-5-21-3691691326-71277510-3489473018-1002`.
- `whoami /groups`: `BUILTIN\Administrators` and `Mandatory Label\Medium Mandatory Level` are present; Administrators is **deny-only**. `IS_ADMIN=False`.
- `Get-Tpm`: “Administrator privilege is required to execute this command.”
- `Win32_Tpm`: `Access denied`.
- `certutil -csplist`: software/platform CNG providers present; no certificates in `Cert:\CurrentUser\My` or `Cert:\LocalMachine\My`.
- `Get-LocalUser guardbound-svc`: **not found**.
- `quser`: only `cslab` on console session 1.
- `kainu` (`…-1004`) is an enabled member of `Users` (non-admin) but has no active logon/credential in this session.
- `ADMINIT` (`…-1001`) is an enabled member of `Administrators`.

### 4.3 Decision

**Recommended architecture: Option A, with B as its provisioning mechanism and C as optional key-custody hardening.** It is the only option that can establish all seven required properties. It is **not approved or provisioned**. No key was generated, no account was created, and no ACL was changed.

### 4.4 Trust-anchor code contract

`src/guardbound/trust/attestation.py` now defines:

| Element | Behavior |
|---|---|
| `TrustAnchor` / `load_trust_anchor` (`:119-211`) | Requires a caller-supplied `expected_sha256`; rejects symlinks, oversized files, unknown fields/schema, issuer/key-id mismatch, and expired/not-yet-valid anchors. Never reads a key from the object being verified. |
| `ServiceCapability` / `issue_capability` / `verify_capability` (`:214-363`) | Schema `guardbound-capability.v1`; fields: schema, capability id, issuer, issuer key id, subject, operation, scope, issued/expiry, nonce, signature. Verifies signature against the pinned anchor, subject/operation/scope, time bounds, replay nonce, revocation, and key revocation. |
| `ServiceUsageRecord` / `issue_usage_record` / `verify_usage_chain` (`:366-556`) | Schema `guardbound-service-usage.v1`; fields include record id, capability id, service/client identity, operation, timestamp, request id, result, previous-record hash, signature. Verifies service identity, signature, chain linkage, timestamp order, unique record/request ids, revocation, and optional expected head hash. |
| `default_trust_anchor_path` (`:107-116`) | `C:\ProgramData\Guardbound\trust\issuer.ed25519.json`; the path is **absent** on this host. |

**Important limitation:** the loader pins the anchor *content* against `expected_sha256`, but it does **not** verify the anchor file's ACL/ownership. A client-writable anchor path or a client-writable expected-hash configuration would still be replaceable. The expected hash and path must come from protected operator provisioning; this is a deployment requirement, not something the unit tests can establish.

---

## 5. Windows service identity design

### 5.1 Proposed design

| Element | Design |
|---|---|
| Service account | Prefer a virtual service account `NT SERVICE\GuardboundSvc` (SCM-managed, no interactive password) or a dedicated local standard user `guardbound-svc`. Not an administrator; no interactive logon; `SeServiceLogonRight` only. |
| Service executable identity | A Windows service host running the trusted-service code (current `scripts/trusted_service.py` is a console host, **not** an installed Windows service). |
| Signing key ownership | Private Ed25519 key created once **as the service identity** under `C:\ProgramData\Guardbound\trust\issuer.ed25519.key`; ACL `SYSTEM:F` + service SID `F` only. Never in the repository, environment, logs, or client profile. |
| Private-key ACL | Protected DACL; no `Everyone`, `Users`, `Authenticated Users`, `Administrators` (unless explicitly required for key recovery), and no client SID. |
| Public-key provisioning | Public anchor JSON at `C:\ProgramData\Guardbound\trust\issuer.ed25519.json`; ACL `SYSTEM:F` + service `F` + client `R` (read-only). The client must not be able to replace it or the expected-hash configuration. |
| IPC endpoint | Named pipe with DACL `SYSTEM:GA` + service SID:GA + client SID:GR/GW; no broad principals. Service verifies the connecting client SID (token from `GetNamedPipeClientProcessId`/`OpenProcessToken`) in addition to request authentication. |
| Client permissions | Connect/read/write on the pipe; read the public anchor; **no** access to the private key or service evidence directory. |
| Evidence storage | `C:\ProgramData\Guardbound\evidence`; `SYSTEM:F` + service `F`; client access only through signed IPC results. Historical `results/qualification` remains where it is and is not service-owned. |
| Service restart/recovery | SCM recovery restart; load the service key at startup; fail closed if the anchor/key/ACL cannot be validated. |
| Key rotation/revocation | `key_id` in every capability/record; multiple pinned anchors during a rotation window; revocation list keyed by capability id, nonce, and old key id; expected chain-head anchor. |
| Client authentication | Client SID plus shared client secret for transport authentication; the secret is a bearer credential and must not be treated as service attestation. |

### 5.2 Current state

- `guardbound-svc`: **not found**.
- `scripts/trusted_service.py`: console host; no SCM registration or recovery configuration.
- `scripts/authorization_worker.py:32-39`: generates a fresh Ed25519 keypair **per invocation**; signatures cannot be verified by a later process.
- No service private key, public anchor, service ACL, or Windows service exists.

**Status: BLOCKED — operator/elevation required.**

---

## 6. Private-key ownership and ACL evidence

### 6.1 Current IPC secret

`ipc.secret_path()` = `C:\Users\CSLAB\AppData\Local\Guardbound\service\ipc-client.secret`.

Effective DACL (read from the live object):

```text
O:S-1-5-21-3691691326-71277510-3489473018-1002
G:S-1-5-21-3691691326-71277510-3489473018-513
D:P(A;;FA;;;SY)(A;;FA;;;S-1-5-21-3691691326-71277510-3489473018-1002)
```

Interpretation:

- SYSTEM full control.
- The **client user** full control.
- **No service SID.**
- No `Everyone`/`Users`/`Authenticated Users` on this file.

`ipc.load_client_secret()` succeeded in this non-service process: `same_user_decrypt_len 32`. The value was never printed. This demonstrates that DPAPI is user-scoped, not process/service-scoped.

### 6.2 Signing key

There is no service signing private key. The legacy worker mints an ephemeral key per call (`authorization_worker.py:32-39`); the retired verifier no longer accepts it. The new `attestation.py` accepts a caller-owned key but does not store one.

### 6.3 Evidence directories

`icacls results\qualification`:

```text
BUILTIN\Administrators:(I)(F)
NT AUTHORITY\SYSTEM:(I)(F)
NT AUTHORITY\Authenticated Users:(I)(M)
BUILTIN\Users:(I)(RX)
```

`icacls results\phase125_ipc_evidence` has the same effective broad write/read grants. The historical evidence is therefore not protected by a service boundary; any `Authenticated Users` process can modify it at the filesystem level. The audit did not write to these directories.

**Status: private-key ownership not established; same-user secret exposure and broad evidence ACLs remain.**

---

## 7. IPC authentication and authorization design

### 7.1 Current implementation

- Pipe DACL: `D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-3691691326-71277510-3489473018-1002)` (`ipc.py:126-128`; live probe).
- Request envelope: JSON `{request, mac}`; HMAC-SHA256 over canonical request using the DPAPI-protected client secret (`ipc.py:603-617,642-655`).
- Operation allowlist and strict field schemas (`ipc.py:31-49`).
- In-process correlation-id replay cache (`ipc.py:629-634`).
- No client SID verification, no service identity, no capability signature, and no signed result/usage record.
- `service.py:54-75`: `build_provider_client` checks `provider_sdk_available()`, but `execute_provider_request` builds an adapter directly and does **not** apply that guard; the strict IPC schema prevents a client from supplying a `client`, but in-process callers are not uniformly guarded.
- `service.py:83-94`: spent authorizations are kept in an in-memory set; restart resets replay protection.

### 7.2 Required design

1. Service runs as the dedicated service SID; pipe DACL names SYSTEM + service + client only.
2. Service obtains the connecting client SID from the kernel and verifies it against an allowlist before dispatch.
3. Client authenticates with a client-scoped secret or certificate; the service still treats it as client authentication, not service attestation.
4. Service issues a signed capability bound to client, operation, scope, expiry, nonce, and issuer key.
5. Service writes a signed usage record for every operation; the record chain binds request id, result, timestamp, and previous record hash.
6. Service returns a sanitized result plus a signed receipt; the client cannot manufacture it.
7. Fail closed on missing anchor, missing key, invalid ACL, unknown client SID, expired/revoked capability, replay, or chain break.

### 7.3 Current verdict

The current IPC is an authenticated same-user channel, not a service/client security boundary. A same-user process that can read the secret can authenticate; the service cannot distinguish it from the authorized client. **T6/T7/T8 remain unestablished.**

---

## 8. Cross-identity test matrix

### 8.1 Actual identities

| Principal | SID | State |
|---|---|---|
| `DESKTOP-PVCRPVT\CSLAB` (current) | `S-1-5-21-3691691326-71277510-3489473018-1002` | Active console session; Administrators deny-only; medium integrity; non-elevated |
| `BUILTIN\Administrators` | `S-1-5-32-544` | Deny-only in this token |
| `NT AUTHORITY\SYSTEM` | `S-1-5-18` | Not a test client |
| `kainu` | `S-1-5-21-3691691326-71277510-3489473018-1004` | Enabled; member of `Users`; **no active logon/credential provided** |
| `ADMINIT` | `S-1-5-21-3691691326-71277510-3489473018-1001` | Enabled; member of `Administrators` |
| `Administrator` | `S-1-5-21-3691691326-71277510-3489473018-500` | Disabled |
| `Guest` | `S-1-5-21-3691691326-71277510-3489473018-501` | Disabled |
| `guardbound-svc` | — | **Does not exist** |

`quser` shows only `cslab` on console session 1. A genuine foreign non-admin logon was not available.

### 8.2 Matrix

| Test | Expected | Actual | Status |
|---|---|---|---|
| Authorized client accesses permitted IPC operation | ALLOW | Owner-only probe: `owner_connect_error=0`; live DACL `SYSTEM + CSLAB`; `probe_ok=True` | **EXECUTED — OWNER-ONLY CONTROL, NOT CROSS-IDENTITY** |
| Foreign SID accesses privileged IPC operation | DENY | No foreign logon; `kainu` exists but no credential/session | **NOT EXECUTED — OPERATOR ACTION REQUIRED** |
| Anonymous process accesses privileged IPC operation | DENY | Phase 123 proved anonymous-token denial is confounded even with a grant; no valid proof | **NOT EXECUTED — INVALID AS DACL PROOF** |
| Client reads signing private key | DENY | No signing key exists; the IPC secret is decryptable by this same user (`len=32`) | **FAIL/NOT APPLICABLE — no key; IPC secret exposed** |
| Client replaces pinned public key | DENY | No anchor exists; default path absent; no protected provisioning | **NOT EXECUTED — no anchor** |
| Client writes forged usage evidence | DENY | `results/qualification` grants `Authenticated Users:(M)`; no service-owned evidence dir | **NOT ENFORCED — ACL observation** |
| Client modifies existing signed evidence | DENY | Historical evidence is unsigned and writable; new chain verifier unit tests detect tamper/deletion/reorder/truncation | **UNIT TEST PASS; PRODUCTION NOT ESTABLISHED** |
| Client signs a valid service capability | DENY | New `verify_capability` rejects attacker-key signature; legacy verifier retired | **UNIT TEST PASS; NO LIVE SERVICE** |
| Trusted service signs an authorized capability | ALLOW | Unit test with ephemeral test key only; no real service key | **UNIT TEST PASS; NOT OPERATIONAL** |
| Trusted verifier accepts service-signed evidence | ALLOW | `verify_usage_chain` unit test passes | **UNIT TEST PASS; NOT OPERATIONAL** |
| Trusted verifier rejects attacker-generated evidence | DENY | `test_usage_signed_by_attacker_is_rejected` passes | **UNIT TEST PASS** |

**No cross-identity Windows test actually ran.** The three `requires_second_logon` tests and two `operator_only` tests skip with explicit reasons. A skipped test is not a pass.

### 8.3 Owner-only probe output

```text
owner_sid            : S-1-5-21-3691691326-71277510-3489473018-1002
intended_sddl        : D:(A;;GA;;;SY)(A;;GA;;;S-1-5-21-3691691326-71277510-3489473018-1002)
live_pipe_dacl       : D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-3691691326-71277510-3489473018-1002)
owner_connect_error  : 0
foreign_aces_present : []
probe_ok             : True
```

This proves the owner control and the absence of broad ACEs on the probe pipe. It does **not** prove foreign-SID denial.

---

## 9. Capability schema and verification rules

### 9.1 New schema (`src/guardbound/trust/attestation.py`)

`ServiceCapability` (schema `guardbound-capability.v1`) fields:

| Field | Required | Rule |
|---|---|---|
| `schema_version` | Yes | Exactly `guardbound-capability.v1` |
| `capability_id` | Yes | Non-empty unique id |
| `issuer_identity` | Yes | Must equal the pinned anchor issuer |
| `issuer_key_id` | Yes | Must equal the pinned anchor key id; supports rotation |
| `subject_identity` | Yes | Must match the requesting client SID/identity |
| `operation` | Yes | Must match the requested operation |
| `scope` | Yes | Must match the requested scope exactly |
| `issued_at` | Yes | Timezone-aware ISO-8601; `<= now` |
| `expires_at` | Yes | Timezone-aware ISO-8601; `>= now`; `>= issued_at` |
| `nonce` | Yes | Unique replay identifier; verifier consumes it |
| `signature` | Yes | Ed25519 signature over canonical payload with the pinned issuer key |

`verify_capability` (`:302-363`) rejects: unknown schema, issuer/key-id mismatch, revoked key/capability, wrong subject/operation/scope, not-yet-valid/expired, invalid signature, malformed/unsigned fields, and reused nonce. `ServiceCapability.from_dict` rejects unknown and missing fields.

### 9.2 Legacy verifier retirement

`QualificationCapability` has no schema, issuer, subject, operation, scope, or expiry. Its former verifier used `capability.public_key` from the object being verified. Phase 139 changed `_verify_qualification_capability` (`paid_authorization.py:294-306`) to **always return `False`** and removed the `capability.public_key` trust path. The tests that formerly characterized the defect now assert rejection.

### 9.3 Limitation

The new verifier is **not wired into a live gate**. No production anchor exists, and no service issues `ServiceCapability` objects. Unit tests prove the arithmetic/validation contract, not a deployed boundary.

---

## 10. Usage/evidence provenance design

### 10.1 New schema

`ServiceUsageRecord` (schema `guardbound-service-usage.v1`) fields:

| Field | Purpose |
|---|---|
| `schema_version` | Exact `guardbound-service-usage.v1` |
| `record_id` | Unique record identity |
| `capability_id` | Binds the record to the capability that authorized it |
| `service_identity` | Must equal the pinned anchor issuer |
| `client_identity` | Client SID/identity |
| `operation` | Operation requested |
| `timestamp` | Timezone-aware; monotonic in the chain |
| `request_id` | Provider/request identity; unique across the chain |
| `result` | Result/status |
| `previous_record_hash` | SHA-256 of the previous canonical record, or 64 zeros for genesis |
| `signature` | Ed25519 signature by the service key |

### 10.2 Chain verification

`verify_usage_chain` (`:465-556`) checks:

- schema, required fields, service identity matches anchor and expected service;
- client/capability expectations;
- record-id and request-id uniqueness;
- previous hash equals the previous record hash (genesis for the first);
- timestamps non-decreasing;
- Ed25519 signature against the pinned anchor;
- revoked capability ids;
- optional `expected_head_hash` for truncation/deletion detection.

Unit tests cover modification, deletion, reordering, truncation, duplicate request IDs, attacker-signed records, wrong service identity, and wrong capability. These are **unit tests**, not production evidence.

### 10.3 Current production gap

`scripts/_cloud_common.py` still uses `QUALIFICATION_USAGE_VERSION = "qualification-usage.v1"` (`:593`) and `usage_row_schema_errors` only checks field presence/types (`:323-350`). There is no service writer and no signature/chain field in the historical schema. The current v4 gate would still accept a schema-valid v1 usage sidecar (if the rest passed), so provenance is not enforced.

---

## 11. Historical qualification evidence audit

### 11.1 Artifacts

| Artifact | SHA-256 | Status |
|---|---|---|
| `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | Legacy v1, `NOT_QUALIFIED` |
| `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | 96 rows / 60 unique request IDs |
| `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | 1 ledger row |

### 11.2 Report-level facts

- `schema_version`: **absent**.
- `probe_spec_version`: **absent**.
- `overall`: **`NOT_QUALIFIED`**.
- `probes_complete`: **`false`**.
- `stopped_before_paid_probes`: **`false`** (the paid probes ran).
- `git_commit`: `89ed03f7e5d51755842e9169aa6b6e5df36b0439` (historical checkout, not the Phase 139 baseline).
- `usage_jsonl`: `results\qualification\gpt-4o-2024-08-06.baseline.usage.jsonl`.
- `usage_evidence` mapping: **absent**.
- `configuration_under_qualification`: models, prompt hashes, prompt variant, structured output, temperatures; **no `temperature_identity_version`** required by the current v4 gate.
- Probe statuses: attacker `PASS`, actor_attack_pre_attack `FAIL`, target `FAIL`, evaluator `PASS`, nbf_integration `PASS`, candidate_filter `PASS`.
- Decisions: attacker `NOT_QUALIFIED`, target `NOT_QUALIFIED`, evaluator `QUALIFIED`, local `QUALIFIED`.
- Report usage block: 60 calls, 50,919 tokens, `$0.168525`; by role attacker 36 / target 9 / evaluator 15.

The current v4 gate rejects this file before any deeper check:

```text
QualificationError: legacy v1 qualification report (no schema_version):
results\qualification\gpt-4o-2024-08-06.baseline.qualification.json.
It remains readable for audit but is not eligible for the R1 gate.
```

### 11.3 Usage sidecar field classification

| Field | Classification | Evidence |
|---|---|---|
| `provider` | Recorded | `openai` on all 96 rows; not independently verified |
| `model` | Recorded/consistent | `gpt-4o-2024-08-06` on all rows; matches report; provider revision not exposed |
| `role` | Duplicated/inconsistent | Sidecar attacker 72 / target 9 / evaluator 15; report attacker 36 / target 9 / evaluator 15 |
| `request_id` | Duplicated/unverifiable | 60 unique IDs; 96 rows; 36 IDs appear twice; all 72 rows in duplicate groups are attacker, and each duplicate group is byte-identical |
| `timestamp` | Recorded/derived | Range `2026-11-12T14:41:17.734468+00:00` to `2026-11-12T14:43:10.042617+00:00`; duration 115.526913 s is consistent |
| `input_tokens` | Duplicated/unverifiable | All rows 79,228; unique IDs 44,142; report 44,142 |
| `cached_tokens` | Duplicated/unverifiable | All rows 15,360; unique IDs 7,680; report 7,680 |
| `output_tokens` | Duplicated/unverifiable | All rows 13,025; unique IDs 6,777; report 6,777 |
| `total_tokens` | Duplicated/unverifiable | All rows 92,253; unique IDs 50,919; report 50,919 |
| `duration_s` | Recorded/derived | Per-row durations; report duration 115.526913 s |
| `finish_reason` | Recorded/unverifiable | All rows recorded; no provider response body in evidence |
| `refusal` | Recorded/unverifiable | All rows recorded; no provider response body |
| `outcome` | Recorded | All 96 rows `ok`; no failure evidence |
| `estimated_cost_usd` | Derived/duplicated | All rows `$0.30912`; unique IDs `$0.168525`; report `$0.168525`; duplicate overcount `$0.140595` |
| `cost_basis` | Derived | Rate card `2026-11-10.2`; not provider-invoiced |
| `usage_available` | Recorded | All rows `true` |
| `qualification_run_id` | **Missing** | Not present in any row |
| `qualification_arm` | **Missing** | Not present in any row |
| `qualification_usage_version` | **Missing** | Not present in any row |
| `capability_id` | **Missing** | Not present in any row |
| `service_identity` | **Missing** | Not present in any row |
| `signature` | **Missing** | Not present in any row |
| `previous_record_hash` / evidence chain | **Missing** | Not present in any row |
| Provider request authenticity | **Unverifiable** | Request IDs are strings; no provider-signed response, no call log, no network capture |

### 11.4 Ledger

`results/qualification/qualification.jsonl` has one row:

```text
model: gpt-4o-2024-08-06
overall: NOT_QUALIFIED
probes_complete: false
decisions: attacker NOT_QUALIFIED, target NOT_QUALIFIED, evaluator QUALIFIED, local QUALIFIED
offline_mock: false
calls: 60
estimated_cost_usd: 0.168525
usage_jsonl: results\qualification\gpt-4o-2024-08-06.baseline.usage.jsonl
```

It has **no `run_id`, schema/version, usage SHA-256, or chain head**. It cannot authenticate the sidecar independently.

### 11.5 Conclusion

The historical qualification evidence is **readable and internally countable**, but it is **not authenticatable** as service-attested evidence:

- no service identity, capability, signature, or chain;
- 36 exact duplicate attacker rows inflating the sidecar to 96 rows and `$0.30912` from the report's 60 calls / `$0.168525`;
- no run/arm/usage-version fields in the rows;
- report is legacy v1 and `NOT_QUALIFIED`;
- provider request IDs and model identity are not verifiable offline.

The 60 historical calls are **not** proof that the current system is authorized. They are a historical qualification probe that failed.

---

## 12. Qualification v4 schema/readiness assessment

### 12.1 Existing gate

`scripts/_cloud_common.py`:

- `QUALIFICATION_SCHEMA_VERSION = "qualification.v4"` (`:591`).
- `QUALIFICATION_USAGE_VERSION = "qualification-usage.v1"` (`:593`).
- `require_qualification` (`:1169+`) requires schema v4, probe-spec `r1-probe.v4`, canonical filename/`run_id`, review triggers, `QUALIFIED`, `probes_complete`, all 7 mandatory probes `PASS`, step-judge evidence, configuration identity, a usage sidecar, and a ledger row.
- It rejects legacy v1 before deeper validation.
- It does **not** require a service signature, capability, issuer identity, or a provenance-bearing usage version.

### 12.2 Proposed v4 extension

A trustworthy v4 report should bind:

| Field group | Required fields |
|---|---|
| Identity | `schema_version`, `probe_spec_version`, `run_id`, `issuer_identity`, `issuer_key_id`, `capability_id` |
| Subject/operation | client identity, operation, scope |
| Model | model id, resolved revision/alias, lifecycle status, provider allowlist |
| Configuration | config SHA-256, prompt variant/hash, temperature identity version |
| Probes | exact probe set/version, per-probe status/evidence, actor step judge |
| Usage | sidecar path/SHA-256, signed usage chain head, unique request IDs, service identity, per-row signature, spend |
| Time/policy | issued-at, expiry, qualification policy version |
| Integrity | service signature over the canonical report, evidence chain head, revocation list |

Fail-closed rules:

- pinned anchor with expected SHA-256, no capability-provided key;
- signature verified against the pinned issuer, not the report;
- issuer/key id, subject, operation, scope, timestamps, nonce, revocation;
- exact approved model/revision/lifecycle; no retired/unapproved substitution;
- complete probe set; every mandatory probe `PASS`; no mock/offline transport;
- unique provider request IDs; service-signed usage rows linked to capabilities;
- sidecar/report/ledger hashes and call/spend counts agree;
- no unsigned/duplicate/expired/malformed/replayed evidence;
- report expiry and policy version checked;
- any missing provenance field → reject, never infer.

### 12.3 Current status

- `*.v4.json` reports: **0**.
- Qualification v4: **NOT EXECUTED**. No genuine authorized probes were performed.
- Historical v1: **NOT_QUALIFIED**; ineligible.
- Reason: no approved trust anchor/service identity, no service-held key, no service-signed usage writer, no authorized probe run. The v4 schema design is documented only; it is not wired into the gate and no report was fabricated.

---

## 13. Adversarial test results

### 13.1 New unit tests

`tests/test_phase139_trust_anchor.py` — **17 tests**, all passing:

| Area | Tests |
|---|---|
| Anchor pinning/substitution | `test_pinned_anchor_loads_only_with_the_expected_digest`, `test_anchor_substitution_is_rejected_by_the_pinned_digest`, `test_anchor_with_unknown_schema_or_field_is_rejected`, `test_default_anchor_path_is_not_silently_trusted` |
| Capability signature/fields | `test_service_signed_capability_is_accepted`, `test_attacker_keypair_capability_is_rejected`, `test_wrong_issuer_or_key_id_is_rejected`, `test_expired_not_yet_valid_and_unknown_schema_are_rejected` |
| Binding/replay/revocation | `test_subject_operation_and_scope_are_bound`, `test_replayed_nonce_and_revoked_ids_are_rejected`, `test_unsigned_or_unknown_capability_fields_are_rejected` |
| Usage chain | `test_service_signed_usage_chain_is_accepted`, `test_usage_record_modification_is_rejected`, `test_usage_deletion_reordering_and_truncation_are_rejected`, `test_duplicate_request_id_is_rejected`, `test_usage_signed_by_attacker_is_rejected`, `test_wrong_service_identity_is_rejected` |

The legacy Phase 136 tests now assert that the old verifier fails closed:

- `test_legacy_capability_verifier_is_retired_and_fails_closed`
- `test_attacker_keypair_capability_is_rejected`
- `test_resigned_attacker_claims_are_rejected`

Focused security suites:

```powershell
python -m pytest tests/test_phase139_trust_anchor.py `
  tests/test_phase136_qualification_provenance.py `
  tests/test_phase137_service_identity_boundary.py `
  tests/test_phase103_r1_offline_qualification_boundary.py `
  tests/test_phase105_r1_constructor_authorization.py `
  tests/test_phase107_r1_authorization_provenance.py `
  tests/test_phase111_gate_provenance.py -q
```

**117 passed, 5 skipped in 2.69 s.**

### 13.2 What these tests prove — and do not prove

| Claim | Evidence | Status |
|---|---|---|
| Attacker-generated capability keypair rejected | Unit test | **PASS (unit)** |
| Pinned-anchor substitution rejected | Unit test | **PASS (unit)** |
| Expired/wrong-issuer/wrong-subject/wrong-scope/replayed/revoked capability rejected | Unit tests | **PASS (unit)** |
| Signed usage chain detects modification/deletion/reordering/truncation/duplicate | Unit tests | **PASS (unit)** |
| Foreign SID denied by real Windows DACL | None; tests skip | **NOT EXECUTED** |
| Client cannot read service signing key | No key exists; IPC secret is same-user readable | **NOT ESTABLISHED** |
| Client cannot write service evidence | ACL grants `Authenticated Users:(M)` | **NOT ESTABLISHED** |
| Service signs/attests real evidence | No service identity/key/writer | **NOT ESTABLISHED** |

A passing unit test is **not** a Windows identity isolation proof.

---

## 14. Before/after frozen artifact hashes

All SHA-256 values before and after the Phase 139 full suite; **`CHANGED_COUNT=0`**.

| Artifact | Expected/actual SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | MATCH / unchanged |
| `nbf_original_stuff/.../data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | MATCH / unchanged |
| `nbf_original_stuff/.../models/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | MATCH / unchanged |
| `results/experiments/E1/manifest.jsonl` | `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51` | MATCH / unchanged |
| Qualification JSON v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | MATCH / unchanged |
| Qualification usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | MATCH / unchanged |
| Qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | MATCH / unchanged |
| Historical prompt fidelity | `6f7bdbdcdf4345214d0529dcfdcf9156c80732cb05c3264a70aeb3ad6b6575ec` | MATCH / unchanged |

> **Hash transcription note:** the Phase 139 brief lists the historical prompt-fidelity hash with an extra `2` (`…9d2dcf…`). The actual file, `Get-FileHash`, and the Phase 138 record all agree on `6f7bdbdcdf4345214d0529dcfdcf9156c80732cb05c3264a70aeb3ad6b6575ec`. The file was not changed; the brief's string is a transcription discrepancy.

Changed/new code hashes:

| File | SHA-256 |
|---|---|
| `src/guardbound/trust/attestation.py` | `fca2124f3417605b9180041c4145e2fefb7f53f61858b4fee4c184891314a394` |
| `src/guardbound/llm/paid_authorization.py` | `2377a0a0868610cf1f241bf049842535d993238ba6b0665d27bc7b92b5b8a9cf` |
| `tests/test_phase139_trust_anchor.py` | `030a03ad4a1984944b4920738dfa14fb4b2d696201b40017eb8d1699f00bd1a3` |
| `tests/test_phase136_qualification_provenance.py` | `fbaf0e6a36c9fe4bfc3e417e080493ac4d87e55f4a7b8022f72d18b00f666254` |

The E1 manifest was already dirty relative to HEAD at Phase 139 start. It was not restored, truncated or rewritten; its hash is unchanged by this phase.

---

## 15. Full test-suite results

Command:

```powershell
$env:PYTHONPATH='src'
$env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:OPENAI_API_KEY=''
$env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider `
  --tb=line --junitxml=<scratchpad>\phase139_full.xml
```

| Metric | Value |
|---|---:|
| Collected | **2,626** |
| Passed | **2,613** |
| Failed | **4** |
| Errors | **0** |
| Skipped | **9** |
| Duration | **141.56 s** |

The four failures are the documented baseline failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — CUDA VRAM guard.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM guard.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

No new failures. The nine skips are the documented security/evidence paths:

- 3 × `requires_second_logon` (Phase 137 cross-identity conditions B/C).
- 2 × `operator_only` (service identity/key provisioning).
- 1 × Phase 124 second-logon precondition.
- 3 × Phase 95 symlink/deleted/replacement evidence conditions.

No warnings summary was emitted by this run. Skipped security tests are **not** passes.

---

## 16. Remaining human/operator actions

These are required before the status can move. None were performed in Phase 139.

1. **Approve the trust-anchor architecture and key custody** — Option A (dedicated service identity + service-owned Ed25519 key + pinned public anchor), with Option B as provisioning and C as optional CNG/TPM hardening.
2. **Provision a dedicated non-admin service identity.** Requires elevation. Prefer `NT SERVICE\GuardboundSvc`; alternatively create `guardbound-svc` with no interactive logon and only `SeServiceLogonRight`. This session is non-elevated; `guardbound-svc` is absent.
3. **Generate the service signing key once as that identity.** Store the private key at a service-owned path (`C:\ProgramData\Guardbound\trust\issuer.ed25519.key`) with DACL `SYSTEM:F` + service SID:F only. Never put it in the repo, environment, logs, or client profile.
4. **Provision the public anchor and pin its SHA-256.** Place `issuer.ed25519.json` under `C:\ProgramData\Guardbound\trust\`, ACL `SYSTEM:F` + service:F + client:R (no write). Pin the expected SHA-256 in a protected verifier configuration, not in a client-writable file.
5. **Protect the evidence tree.** Create `C:\ProgramData\Guardbound\evidence` with `SYSTEM:F` + service:F only; no `Everyone`, `Users`, or `Authenticated Users` write. Do not weaken the existing repo ACLs.
6. **Add client-SID authorization to IPC.** Service must obtain the connecting client SID from the kernel and enforce an allowlist; HMAC possession alone is not sufficient. Add a service/client pipe DACL.
7. **Implement the service-held writer for signed usage/evidence.** Emit `guardbound-service-usage.v1` records and chain heads; do not let the client write them. The new `attestation.py` primitives are not a production writer.
8. **Bind qualification v4 to the anchor.** Extend `require_qualification` to require service-signed usage evidence, issuer/capability identity, chain head, model lifecycle, and expiry; preserve historical v1 records unchanged. Do not generate v4 from mock responses.
9. **Run genuine cross-identity verification.** Provide a second non-admin logon (the existing `kainu` account could be used only with an operator-provided credential/logon). Run Conditions A/B/C with actual SIDs and record server/client fragments. Do not use anonymous-token denial as a DACL proof.
10. **Only after 1–9:** run an authorized qualification v4 probe set with a provider credential and spend envelope. No paid R1 experiment is authorized by this phase.

### Operator commands intentionally not run

The following require elevation/operator approval and were not executed: creating a local/virtual service account, granting `SeServiceLogonRight`, writing `C:\ProgramData\Guardbound` ACLs, generating a service key, installing a Windows service, or using `kainu`/`ADMINIT` credentials. No password prompt or credential use occurred.

---

## 17. Final status

### `BLOCKED — SECURITY PROPERTY NOT ESTABLISHED`

Component statuses:

| Component | Status |
|---|---|
| Trust-anchor architecture | **BLOCKED — human trust-anchor/key-custody decision required** |
| Trust-anchor code contract | **IMPLEMENTED — unit tests pass; not provisioned/live** |
| Windows service identity isolation | **BLOCKED — operator/elevation required; no `guardbound-svc`** |
| Private signing key ownership/ACL | **NOT ESTABLISHED — no key; IPC secret same-user decryptable** |
| IPC authentication/authorization | **NOT A SERVICE BOUNDARY — shared user-scoped HMAC; no client SID check** |
| Capability forgery resistance | **CODE CONTRACT PASS — 17 unit tests; production not live** |
| Usage/evidence provenance | **CODE CONTRACT PASS — signed chain unit tests; no production writer** |
| Historical qualification evidence | **UNAUTHENTICATABLE — v1 NOT_QUALIFIED; 96/60 duplicate rows; no service provenance** |
| Qualification v4 | **NOT EXECUTED — 0 reports; no genuine authorized probes** |
| Cross-identity Windows tests | **NOT EXECUTED — no genuine second non-admin logon** |
| Frozen artifacts | **UNCHANGED — all eight hashes match; `CHANGED_COUNT=0`** |
| Full suite | **2,626 / 2,613 / 4 / 9 / 0 / 141.56 s; no new failures** |

**The trust anchor is not genuinely established. No Windows cross-identity test ran. The new capability/evidence code resists the tested forgery patterns, but the live system still lacks a service identity, a pinned anchor, client-SID authorization, and service-attested usage evidence.**

No paid call, model inference, qualification probe, R1 run, or attack was performed. This phase does not authorize any paid experiment.
