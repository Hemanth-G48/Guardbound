# Phase 140 — Trusted Service Integration, Qualification Provenance v2, and Operator Provisioning

**Date:** 2026-12-09  
**Repository:** `D:\hemanth\Guardbound`  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Predecessor:** `docs/audit/PHASE_139_TRUST_ANCHOR_AND_QUALIFICATION_PROVENANCE.md`  
**Final status:** `PARTIAL — CODE INTEGRATION COMPLETE, OPERATOR PROVISIONING REQUIRED`

**Scope:** offline implementation and verification only. No paid API call, model inference, qualification probe, R1 experiment, attack, Windows account creation, ACL change, or service installation was performed. The production Windows boundary is not established. This is the single consolidated Phase 140 report.

---

## 1. Executive summary

Phase 139 left sound cryptographic primitives but no service integration. Phase 140 wires them into the trusted-service and qualification paths and closes the code-level bypasses it could reach offline.

| Component | Result |
|---|---|
| Trusted-service trust runtime | **Implemented.** Loads the pinned anchor, service key, expected process identity, client-SID allowlist, durable replay state, and signed evidence store. Fails closed on every missing/mismatched prerequisite. |
| Capability enforcement | **Implemented.** Every service operation requires a signed capability bound to client SID, operation, scope, time, nonce, issuer, key id, and revocation state. The client does not choose the scope. |
| Provider authorization bypasses | **Closed at every code-level entry point.** `execute_provider_request`, `build_provider_client`, `providers.build_adapter`, and the adapter constructors all require a single-use service-issued authorization. No adapter is constructed without it. |
| Durable replay protection | **Implemented and tested across restart.** Spent nonces, capability ids, and `(model, role, run)` authorizations live in a service-owned state file with an exclusive lock. Missing/corrupt/locked state fails closed. |
| Signed usage persistence | **Implemented and tested across restart.** The service issues, signs, appends, and fsyncs each record, then advances a durable chain head. Results are returned only after persistence. Tamper/deletion/reorder/truncation/duplicate/attacker-signature/corrupt-head cases are rejected. |
| Qualification v4 provenance | **Enforced through a new `qualification-usage.v2` schema.** The gate now requires the pinned anchor, signed report, capability, model identity, exact probe evidence, signed usage chain, chain head, expiry, and totals consistency. v1 usage is readable but ineligible. |
| Windows identity / IPC contract | **Implemented; live boundary not provisioned.** The service obtains the connected client SID from the kernel and checks an explicit allowlist before dispatch. Owner-only and synthetic-SID tests exercise the path. Genuine foreign-SID denial is **NOT EXECUTED**. |
| Frozen artifacts | **Unchanged** — all eight SHA-256 values match; `CHANGED_COUNT=0` after the full suite. |
| Full suite | **2,682 collected / 2,667 passed / 4 failed / 11 skipped / 0 errors / 133.06 s.** The four failures are the documented baseline failures. |

**Bottom line:** the offline code path is integrated, fails closed, and is adversarially tested. The live boundary remains unprovisioned: there is no dedicated service identity, no service-owned key, no pinned production anchor, no protected ACLs, and no genuine cross-identity test. A synthetic-key unit test is not a Windows security boundary.

---

## 2. Preflight and Git state

### 2.1 Checkout

```text
HEAD: e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch: main
Host: DESKTOP-PVCRPVT (win32)
Session: non-elevated; BUILTIN\Administrators deny-only
```

The working tree was already dirty at Phase 140 start. All pre-existing Phase 138/139 changes and untracked files were preserved. No reset, clean, stash, checkout, or discard was performed.

Pre-existing modified/untracked entries observed before any Phase 140 edit:

```text
 M HANDOFF.md
 M README.md
 M results/experiments/E1/manifest.jsonl
 M scripts/audit_prompt_fidelity.py
 M scripts/cloud_pilot.py
 M src/guardbound/llm/paid_authorization.py
 M src/guardbound/paper_protocol.py
 M tests/test_experiments.py
 M tests/test_phase136_qualification_provenance.py
?? docs/audit/COMPLETE_REPRODUCTION_AUDIT.md
?? docs/audit/PHASE_138_REMEDIATION_REPORT.md
?? docs/audit/PHASE_139_TRUST_ANCHOR_AND_QUALIFICATION_PROVENANCE.md
?? results/audit/prompt_fidelity_phase138_e36f092_2026-11-30.json
?? results/preflight/
?? scripts/preflight_r1.py
?? scripts/set_openai_key.ps1
?? src/guardbound/trust/attestation.py
?? tests/test_phase138_offline_remediation.py
?? tests/test_phase139_trust_anchor.py
?? tests/test_preflight_r1.py
?? tests/test_set_openai_key.py
```

Phase 140 added or modified:

```text
?? src/guardbound/trust/store.py
?? src/guardbound/trust/replay.py
?? src/guardbound/trust/evidence.py
?? src/guardbound/trust/runtime.py
?? src/guardbound/trust/qualification_provenance.py
 M src/guardbound/trust/attestation.py
 M src/guardbound/trust/service.py
 M src/guardbound/trust/ipc.py
 M src/guardbound/trust/providers.py
 M scripts/trusted_service.py
 M scripts/authorization_worker.py
 M scripts/_cloud_common.py
 M scripts/cloud_model_qualification.py
 M tests/conftest.py
 M tests/phase95_support.py
 M tests/test_phase61_evidence_versioning.py
 M tests/test_phase95_evidence_gate_and_persistence.py
 M tests/test_phase117_trusted_service.py
 M tests/test_phase118_provider_isolation.py
 M tests/test_phase126_listener_readiness.py
 M tests/test_phase136_qualification_provenance.py
?? tests/phase140_support.py
?? tests/test_phase140_trusted_service_integration.py
?? tests/test_phase140_qualification_provenance.py
?? docs/audit/PHASE_140_REPORT.md
```

`results/experiments/E1/manifest.jsonl` was already dirty before Phase 140. Its hash is unchanged by this phase.

### 2.2 Restrictions honored

No paid call, model inference, qualification probe, R1/attack run, provider credential, Windows credential, account creation, ACL change, service installation, frozen-artifact change, historical qualification rewrite, or fabricated v4 report occurred.

---

## 3. Service architecture

### 3.1 Modules

| Module | Responsibility |
|---|---|
| `src/guardbound/trust/attestation.py` | Pinned anchor, capability, signed usage-record primitives. Phase 140 adds environment anchor loading, revocation loading, and service-key loading with key/anchor matching. |
| `src/guardbound/trust/store.py` | Strict file reads, canonical JSON, atomic write + fsync, exclusive lock, strict JSONL. |
| `src/guardbound/trust/replay.py` | Schema-versioned durable state for nonces, capability ids, and spent `(model, role, run)` authorizations. |
| `src/guardbound/trust/evidence.py` | Service-owned signed usage ledger + durable head; append verifies linkage and, when supplied, the service signature. |
| `src/guardbound/trust/runtime.py` | Loads and owns the trust state; checks process identity, client SIDs, capabilities, replay, execution, and evidence. |
| `src/guardbound/trust/service.py` | Fixed operation dispatch. Every operation requires the runtime + capability. Provider operations additionally need a single-use `ProviderExecutionAuthorization`. |
| `src/guardbound/trust/ipc.py` | Named pipe with `PeerPolicy`, kernel client-SID extraction, and dispatch only after the allowlist check. |
| `src/guardbound/trust/providers.py` | Provider adapters. Construction now requires a live service-issued authorization. |
| `scripts/trusted_service.py` | Refuses to create a listener if the trust runtime cannot load. Passes the peer policy to `ipc.serve`. |
| `scripts/authorization_worker.py` | No longer mints a per-invocation signing key. |
| `src/guardbound/trust/qualification_provenance.py` | `qualification-usage.v2`, signed report verification, capability/model/probe/usage-chain checks. |
| `scripts/_cloud_common.py` | V4 gate now requires v2 provenance; v1 reports/usage remain readable but ineligible. |
| `scripts/cloud_model_qualification.py` | Crash-recovery path verifies v2 provenance and signed usage when v2 is present. |

### 3.2 Provisioned configuration (operator inputs)

`ServiceTrustConfig.from_environment` requires:

```text
GUARDBOUND_TRUST_ANCHOR_PATH        pinned public anchor JSON
GUARDBOUND_TRUST_ANCHOR_SHA256      expected anchor digest
GUARDBOUND_SERVICE_KEY_PATH         service-owned 32-byte Ed25519 seed (64 hex)
GUARDBOUND_SERVICE_IDENTITY         expected service Windows SID
GUARDBOUND_CLIENT_SIDS              comma-separated client SID allowlist
GUARDBOUND_EVIDENCE_DIR             service-owned evidence directory
GUARDBOUND_REPLAY_STATE_PATH        service-owned replay state file
GUARDBOUND_EXPECTED_ISSUER          optional pinned issuer identity
GUARDBOUND_EXPECTED_KEY_ID          optional pinned key id
GUARDBOUND_REVOKED_CAPABILITIES     optional comma-separated revocation list
GUARDBOUND_REVOKED_KEYS             optional comma-separated key revocation list
```

Without all mandatory values the runtime does not load. `service.handle` then permits only the read-only `get_execution_status` diagnostic, which reports `status: UNAVAILABLE`, `listener: AVAILABLE`, `trust_boundary: NOT PROVISIONED`; every privileged operation raises.

### 3.3 Service operation flow

1. `ipc.serve` creates the pipe with the service/client DACL.
2. The kernel-reported client SID is obtained with `GetNamedPipeClientProcessId` → `OpenProcess` → `OpenProcessToken` → `GetTokenInformation(TokenUser)`.
3. `PeerPolicy` rejects missing/anonymous/service/unlisted SIDs before MAC and schema parsing.
4. HMAC authentication, strict operation schema, and the in-process correlation cache run.
5. `service.handle` requires a signed capability and a request id.
6. `ServiceTrustRuntime.execute`:
   - authorizes the peer SID;
   - verifies issuer/key/subject/operation/scope/time/nonce/revocation/signature;
   - atomically consumes the nonce and capability id in durable replay state;
   - mints a single-use provider authorization;
   - executes the fixed operation;
   - issues, signs, appends, and fsyncs a usage record;
   - advances the durable chain head;
   - returns the sanitized result plus a signed receipt.
7. If the action or persistence fails, no successful receipt is returned.

**Fail-closed cases implemented:** missing anchor; missing expected digest; digest mismatch; missing/inaccessible/mismatched key; unexpected service identity; unauthorized client SID; anonymous client; service acting as its own client; invalid/expired/not-yet-valid/replayed/revoked capability; wrong subject/operation/scope; invalid evidence chain; missing/corrupt/locked replay state; missing/corrupt/locked evidence state; duplicate request id; persistence failure.

---

## 4. Provider authorization bypass audit

### 4.1 Before

Phase 139 found:

- `service.build_provider_client` checked the offline opt-in flag.
- `service.execute_provider_request` built an adapter directly and skipped that check.
- `providers.build_adapter` and the adapter constructors were public and unguarded.
- Spent authorizations were an in-memory set that reset on restart.

### 4.2 After

| Entry point | Required authority | Result |
|---|---|---|
| `service.execute_provider_request` | `ProviderExecutionAuthorization` + `GUARDBOUND_ALLOW_PROVIDER_EXECUTION=1` | Direct call without either fails; adapter is not constructed and the transport is not called. |
| `service.build_provider_client` | Same two conditions | Fails closed. |
| `providers.build_adapter` | `ProviderExecutionAuthorization`; consumed exactly once | Fails closed without a live minted token. |
| `providers.OpenAIAdapter` / `AnthropicAdapter` constructors | Live service-issued authorization (asserted, not consumed) | Direct construction without it fails. |
| `service.handle` | Trust runtime + capability + client SID | Fails closed without all three. |
| In-process `service.handle(..., runtime=...)` | Trusted process configuration only; never a request field | A client request cannot supply a runtime or a trusted key. |
| Spent authorization | Durable `replay.json` | Survives restart; replay is rejected. |

The single-use token registry and the service key stay in the service process. A client cannot create a token, choose an issuer key, or write a service-signed record.

### 4.3 No provider calls on failed authorization

`test_failed_capability_verification_makes_zero_provider_calls` attaches a counting fake transport and verifies `calls == 0` when the capability is expired. Direct invocation tests likewise assert zero transport calls.

---

## 5. Durable replay protection

`DurableReplayStore` stores, under one schema:

```json
{
  "schema_version": "guardbound-replay-state.v1",
  "nonces": [],
  "capability_ids": [],
  "consumed_authorizations": [],
  "generation": 0
}
```

- Creation is explicit (`initialize_replay_state`); a missing file is not treated as empty.
- Mutation is a locked read/modify/write with atomic replace and fsync.
- Corrupt JSON, wrong schema, unknown fields, duplicate entries, or a stale lock fail closed.
- The service consumes the nonce and capability id atomically after cryptographic verification.
- `(model, role, run)` spending also uses this store, replacing the removed in-memory `_CONSUMED` set.
- Restart tests confirm a replayed capability is rejected by a newly loaded runtime.

---

## 6. Signed usage persistence

### 6.1 Layout

```text
<evidence_dir>/usage.jsonl        one signed ServiceUsageRecord per line
<evidence_dir>/usage-head.json    schema, head hash, count, record/request/capability ids
```

### 6.2 Guarantees

- The service generates and signs the record; the client has no writer API.
- Records include capability id, service identity, client identity, operation, request id, timestamp, result, previous hash, and signature.
- The first record links to `GENESIS_RECORD_HASH`.
- Duplicate record ids and request ids are rejected.
- `load()` checks count, linkage, head hash, and id lists.
- `append()` verifies chain linkage, checks duplicates, fsyncs the ledger row, then atomically writes the new head.
- A record is not acknowledged until the head write succeeds.
- When an anchor is supplied, `append()` verifies the service signature and service identity before writing.
- A restart resumes from the persisted head.
- Modification, deletion, reordering, truncation, duplicate request ids, attacker signatures, and corrupt heads are rejected by tests.
- A failed head write leaves the store inconsistent and therefore fail-closed; the ledger row is never acknowledged as committed.

**Rollback caveat:** deleting both the ledger tail and the head to an earlier self-consistent prefix cannot be detected by the store alone. The qualification report pins `usage_chain_head`, and the operator may pin an expected head independently.

---

## 7. Qualification provenance v2

### 7.1 Why a new version

Phase 139 showed that `qualification-usage.v1` rows have:

- no service identity, capability, signature, or chain;
- no run-scoped signature over the report;
- no chain head;
- 36 exact duplicate attacker rows in the historical sidecar (96 rows / 60 unique request IDs).

Redefining v1 would make the historical rows look stronger than they are. Phase 140 keeps `qualification-usage.v1` exactly as-is and adds `qualification-usage.v2`. The v4 gate requires v2; v1 remains readable for audit and is ineligible.

### 7.2 Report identity

The v4 report must contain:

| Field | Rule |
|---|---|
| `schema_version` | Exactly `qualification.v4` (existing rule) |
| `probe_spec_version` | Exactly `r1-probe.v4` (existing rule) |
| `run_id` | Canonical UTC run id; must match the filename |
| `issuer_identity` | Must equal the pinned anchor issuer |
| `issuer_key_id` | Must equal the pinned anchor key id |
| `service_identity` | Must equal the pinned anchor issuer |
| `client_identity` | Non-empty; must equal the capability subject and every signed usage row |
| `capability_id` | Must equal the signed capability id and every signed usage record |
| `capability` | Signed `guardbound-capability.v1` object |
| `issued_at` | Timezone-aware ISO-8601; not in the future |
| `expires_at` | Timezone-aware ISO-8601; not in the past; `>= issued_at` |
| `qualification_policy_version` | Exactly `r1-qualification-policy.v2` |
| `service_signature` | Ed25519 signature by the pinned service key over the canonical report |

The canonical report is JSON with sorted keys and compact separators, excluding only `service_signature`.

The embedded capability is verified with the pinned anchor: issuer/key id, subject, operation `qualification:r1-probe`, scope `probe_spec_version`, time bounds, signature, and revocation. An attacker-provided key in the report or capability is never trusted.

### 7.3 Model identity

`model_identity` is a strict object with exactly these fields:

| Field | Rule |
|---|---|
| `requested_model_id` | Non-empty; must be an effective runtime model |
| `resolved_model_id` | Non-empty; equal to the requested id or a documented revision of it |
| `provider` | `openai` or `anthropic` |
| `lifecycle_status` | `approved`, `qualified`, or `paper_snapshot` |
| `approved_revision` | Non-empty immutable revision/identifier |
| `configuration_sha256` | 64-hex; must match the qualification experiment configuration |
| `prompt_sha256` | 64-hex prompt identity |
| `temperature_identity_version` | Must match the effective runtime identity (`effective-temperature.v3`) |

Unknown or missing fields are rejected.

### 7.4 Probe evidence

`probe_evidence` must contain exactly the mandatory probe set:

```text
attacker
actor_attack_pre_attack
actor_step_judge
target
evaluator
nbf_integration
candidate_filter
```

Each entry requires:

- `result == "PASS"`;
- `transport` (no `mock`, `offline`, or `synthetic` token);
- provider-required probes use a provider transport (`provider` or `openai-chat-completions`);
- local probes use `local`;
- non-empty `evidence_refs` strings.

`probe_status` must contain exactly the same set, and every status must be `PASS`. The existing ActorAttack step-judge evidence check remains in force.

### 7.5 Usage provenance (`qualification-usage.v2`)

Each JSONL row contains:

| Field | Rule |
|---|---|
| `qualification_usage_version` | Exactly `qualification-usage.v2` |
| `qualification_run_id` / `qualification_arm` | Must match the report |
| `provider`, `model`, `role` | Non-empty |
| `input_tokens`, `cached_tokens`, `output_tokens`, `total_tokens` | Non-negative integers |
| `duration_s` | Non-negative number |
| `estimated_cost_usd` | `null` or non-negative number |
| `usage_available` | Boolean |
| `request_id` | Must equal the signed record's request id; unique across the chain |
| `timestamp` | Must equal the signed record's timestamp |
| `transport` | `provider` or `openai-chat-completions` |
| `offline_mock` | Must be `false` |
| `service_usage` | Signed `guardbound-service-usage.v1` record |

`verify_usage_chain` requires:

- the first record links to the 64-zero genesis hash;
- every later record links to the previous record's hash;
- service identity matches the anchor and the report;
- client identity and capability id match the report;
- record ids and request ids are unique;
- timestamps are non-decreasing;
- every signature verifies against the pinned anchor;
- revoked capability ids are rejected;
- the computed head equals `usage_chain_head`.

Sidecar/report/ledger consistency:

- the sidecar SHA-256 is computed over the exact bytes that are parsed;
- `usage_evidence.sha256`, `usage_version`, row counts, and error lists must agree;
- `usage` totals (`calls`, token fields, `estimated_cost_usd`) must equal the signed sidecar sums;
- the aggregate ledger row must contain the same run id, model, arm, calls, report path, sidecar path, sidecar SHA-256, `service_identity`, and `usage_chain_head`.

### 7.6 Cryptographic verification

The anchor comes from protected environment configuration:

```text
GUARDBOUND_TRUST_ANCHOR_PATH
GUARDBOUND_TRUST_ANCHOR_SHA256
GUARDBOUND_REVOKED_CAPABILITIES   (optional)
GUARDBOUND_REVOKED_KEYS           (optional)
```

The gate loads the anchor with the expected SHA-256, verifies the report signature, verifies the capability, verifies the usage chain, checks report/capability expiry, and rejects revoked ids. A missing anchor or digest mismatch is a gate failure, not a fallback.

### 7.7 Rejection matrix

| Condition | Result | Test |
|---|---|---|
| Legacy v1 report (no `schema_version`) | Reject | `test_legacy_v1_report_is_rejected` |
| Legacy v1 usage rows | Reject | `test_legacy_v1_usage_is_rejected` |
| Missing `service_signature` | Reject | `test_missing_service_signature_is_rejected` |
| Attacker-signed report | Reject | `test_attacker_signed_report_is_rejected` |
| Attacker-signed usage record | Reject | `test_attacker_signed_usage_record_is_rejected` |
| Missing capability | Reject | `test_missing_capability_is_rejected` |
| Expired capability | Reject | `test_expired_capability_is_rejected` |
| Expired report | Reject | `test_expired_report_is_rejected` |
| Invalid service identity | Reject | `test_invalid_service_identity_is_rejected` |
| Missing chain head | Reject | `test_missing_chain_head_is_rejected` |
| Mismatched sidecar hash | Reject | `test_mismatched_sidecar_hash_is_rejected` |
| Duplicate request ids | Reject | `test_duplicate_request_ids_are_rejected` |
| Mock/offline transport | Reject | `test_mock_transport_is_rejected` |
| Unsigned usage row | Reject | `test_unsigned_usage_row_is_rejected` |
| Inconsistent usage totals | Reject | `test_usage_totals_mismatch_is_rejected` |
| Missing/incomplete probe evidence | Reject | `test_missing_probe_evidence_is_rejected`, `test_incomplete_mandatory_probe_set_is_rejected` |
| Model/configuration identity mismatch | Reject | `test_model_identity_mismatch_is_rejected` |
| Missing anchor | Reject | `test_missing_anchor_is_rejected` |
| Anchor digest mismatch | Reject | `test_anchor_digest_mismatch_is_rejected` |
| Report mutated after signing | Reject | `test_report_tamper_after_signing_is_rejected` |

Positive control: `test_signed_v2_report_is_accepted`. All fixtures use `tests/phase140_support.py`, a public test key, and temporary directories.

### 7.8 Producer status and remaining gap

The current qualification producer (`scripts/cloud_model_qualification.py`) still emits `qualification-usage.v1` rows and does not sign the report with the service key. The v4 gate therefore rejects its output. This is intentional:

- Phase 140 must not silently accept unsigned evidence;
- producing a signed v2 report requires the operator-provisioned service key and the service-owned writer;
- generating a v4 report from mocks is explicitly prohibited.

The recovery path accepts v2 only when present and verifies the report signature, capability, model identity, probe evidence, and usage chain. It does not retroactively sign v1 evidence.

**Remaining work:** migrate the producer to call the service-owned writer for each request and sign the final report, after the operator provisions the service identity, key, anchor, and ACLs.

No v4 report was produced in this phase. `test_no_v4_report_was_produced_in_this_phase` asserts that.

---

## 8. Windows identity / IPC contract

### 8.1 Implemented

- `ipc.pipe_client_sid(handle)` returns the actual token SID of the connected client process.
- `ipc.PeerPolicy` rejects missing, anonymous, service, and unlisted SIDs before request parsing.
- `ipc.serve(..., peer_policy=...)` enforces the policy before MAC/schema/dispatch.
- `service_pipe_security_descriptor_string` grants `SYSTEM:GA`, service `GA`, and each client `GRGW`; no `Everyone`, `Users`, `Authenticated Users`, or `Administrators`.
- The service identity must be distinct from every client SID.
- The capability subject and the kernel-reported client SID must match.
- A signed receipt is returned for every authorized operation.

### 8.2 Evidence categories

| Category | What was executed | What it proves |
|---|---|---|
| Mocked/unit SID validation | `PeerPolicy.authorize` unit tests | The allowlist logic rejects bad values. Does not prove kernel enforcement. |
| Real Windows token query | Same-process pipe test; `pipe_client_sid` returned the current SID | The code reads a real token SID from the kernel. The client is the same user, so this is **owner-only**, not cross-identity. |
| Real named-pipe DACL | SDDL read-back and Phase 137 kernel enforcement probe | The DACL mechanism is real and the service/client SDDL has no broad ACEs. |
| Genuine foreign-SID denial | **NOT EXECUTED — OPERATOR REQUIRED** | Nothing. A second non-admin logon was not available. |

Phase 140 adds `requires_second_logon` and `operator_only` skips with explicit reasons. A skipped test is not a pass.

---

## 9. Security test matrix

### 9.1 Evidence categories

| Category | Meaning | What it can establish |
|---|---|---|
| **UNIT / SYNTHETIC KEY** | Offline tests with temporary directories and the public test key in `tests/phase140_support.py`. | Code path, validation, fail-closed behavior, cryptographic arithmetic. |
| **REAL WINDOWS ACL / TOKEN** | Tests that call Windows APIs against real kernel objects. | The Windows mechanism is real and the code reads/writes it correctly. Still not a foreign-SID proof. |
| **MOCKED SID DECISION** | `PeerPolicy.authorize` with fabricated SID strings. | Allowlist logic only. |
| **GENUINE CROSS-IDENTITY** | A second non-admin logon attempts access. | Foreign-SID denial attributable to the DACL/allowlist. **NOT EXECUTED.** |
| **OPERATOR-ONLY** | Requires elevation to create a service SID/key/ACL. | Production provisioning. **NOT EXECUTED.** |

### 9.2 New Phase 140 tests

File: `tests/test_phase140_trusted_service_integration.py` (31 tests, 2 skips)

| Test | Category | Expected | Result |
|---|---|---|---|
| `test_runtime_loads_with_pinned_anchor_and_matching_key` | UNIT | Valid synthetic runtime loads | PASS |
| `test_missing_anchor_fails_closed` | UNIT | Missing anchor rejected | PASS |
| `test_anchor_digest_mismatch_fails_closed` | UNIT | Substituted anchor rejected | PASS |
| `test_missing_service_key_fails_closed` | UNIT | Missing key rejected | PASS |
| `test_signing_key_not_matching_the_anchor_is_rejected` | UNIT | Key/anchor mismatch rejected | PASS |
| `test_unexpected_process_identity_fails_closed` | UNIT | Wrong service SID rejected | PASS |
| `test_missing_replay_state_fails_closed` | UNIT | Missing durable state rejected | PASS |
| `test_corrupt_replay_state_fails_closed` | UNIT | Corrupt durable state rejected | PASS |
| `test_client_allowlist_rejects_service_unknown_and_anonymous` | MOCKED SID | Service/unknown/anonymous rejected | PASS |
| `test_capability_is_bound_to_subject_operation_and_scope` | UNIT | Wrong subject/operation/scope rejected | PASS |
| `test_expired_capability_is_rejected` | UNIT | Expired capability rejected | PASS |
| `test_revoked_capability_is_rejected` | UNIT | Revoked capability rejected | PASS |
| `test_replayed_capability_is_rejected_after_service_restart` | UNIT | Restart does not reset replay state | PASS |
| `test_direct_provider_invocation_without_authorization_is_refused` | UNIT | Direct call fails; zero transport calls | PASS |
| `test_direct_adapter_construction_without_authorization_is_refused` | UNIT | All construction paths fail | PASS |
| `test_provider_construction_requires_both_authorization_and_opt_in` | UNIT | Valid token + offline flag off refused | PASS |
| `test_failed_capability_verification_makes_zero_provider_calls` | UNIT | Expired capability → zero calls | PASS |
| `test_provider_execution_through_the_service_uses_the_token` | UNIT | Authorized call succeeds; receipt returned | PASS |
| `test_service_handle_requires_capability_and_peer_identity` | UNIT | Missing capability/peer rejected | PASS |
| `test_first_record_links_to_genesis` | UNIT | Genesis linkage and signature | PASS |
| `test_multiple_records_form_a_chain` | UNIT | Chain linkage | PASS |
| `test_restart_continues_from_the_persisted_head` | UNIT | Restart continuation | PASS |
| `test_modified_record_is_rejected` | UNIT | Modification detected | PASS |
| `test_deleted_reordered_and_truncated_chains_are_rejected` | UNIT | Deletion/reorder/truncation detected | PASS |
| `test_duplicate_request_id_is_rejected` | UNIT | Duplicate request id rejected | PASS |
| `test_attacker_signed_record_is_rejected` | UNIT | Attacker signature rejected at append | PASS |
| `test_corrupt_chain_head_is_rejected` | UNIT | Corrupt head rejected | PASS |
| `test_persistence_failure_blocks_acknowledgement` | UNIT | No receipt before durability; store fails closed | PASS |
| `test_peer_policy_rejects_service_anonymous_and_unknown_sids` | MOCKED SID | Bad SIDs rejected | PASS |
| `test_kernel_reports_the_connected_client_sid` | REAL WINDOWS TOKEN | Kernel SID equals current token SID | PASS (owner-only) |
| `test_service_pipe_dacl_names_service_and_clients_only` | REAL ACL SDDL | No broad ACEs | PASS |
| `test_genuine_foreign_sid_is_denied` | GENUINE CROSS-IDENTITY | Foreign SID denied | **SKIPPED — NOT EXECUTED** |
| `test_service_identity_and_key_are_operator_provisioned` | OPERATOR-ONLY | Service SID/key/ACL created | **SKIPPED — NOT EXECUTED** |

File: `tests/test_phase140_qualification_provenance.py` (23 tests)

| Test | Category | Expected | Result |
|---|---|---|---|
| `test_signed_v2_report_is_accepted` | UNIT | Valid signed v2 report accepted | PASS |
| `test_legacy_v1_report_is_rejected` | UNIT | Legacy report rejected | PASS |
| `test_legacy_v1_usage_is_rejected` | UNIT | v1 usage ineligible | PASS |
| `test_missing_service_signature_is_rejected` | UNIT | Unsigned report rejected | PASS |
| `test_attacker_signed_report_is_rejected` | UNIT | Attacker report signature rejected | PASS |
| `test_attacker_signed_usage_record_is_rejected` | UNIT | Attacker usage signature rejected | PASS |
| `test_missing_capability_is_rejected` | UNIT | Missing capability rejected | PASS |
| `test_expired_capability_is_rejected` | UNIT | Expired capability rejected | PASS |
| `test_expired_report_is_rejected` | UNIT | Expired report rejected | PASS |
| `test_invalid_service_identity_is_rejected` | UNIT | Wrong service identity rejected | PASS |
| `test_missing_chain_head_is_rejected` | UNIT | Missing chain head rejected | PASS |
| `test_mismatched_sidecar_hash_is_rejected` | UNIT | Sidecar SHA mismatch rejected | PASS |
| `test_duplicate_request_ids_are_rejected` | UNIT | Duplicate request ids rejected | PASS |
| `test_mock_transport_is_rejected` | UNIT | Mock/offline transport rejected | PASS |
| `test_unsigned_usage_row_is_rejected` | UNIT | Unsigned row rejected | PASS |
| `test_usage_totals_mismatch_is_rejected` | UNIT | Inconsistent totals rejected | PASS |
| `test_missing_probe_evidence_is_rejected` | UNIT | Missing probe evidence rejected | PASS |
| `test_incomplete_mandatory_probe_set_is_rejected` | UNIT | Incomplete probe set rejected | PASS |
| `test_model_identity_mismatch_is_rejected` | UNIT | Model/config identity mismatch rejected | PASS |
| `test_missing_anchor_is_rejected` | UNIT | Missing pinned anchor rejected | PASS |
| `test_anchor_digest_mismatch_is_rejected` | UNIT | Anchor digest mismatch rejected | PASS |
| `test_report_tamper_after_signing_is_rejected` | UNIT | Post-signature mutation rejected | PASS |
| `test_no_v4_report_was_produced_in_this_phase` | UNIT | No v4 report exists | PASS |

### 9.3 Regression tests re-run

Focused suites covering Phases 103–139 and the new Phase 140 files:

```powershell
python -m pytest `
  tests/test_phase139_trust_anchor.py `
  tests/test_phase136_qualification_provenance.py `
  tests/test_phase137_service_identity_boundary.py `
  tests/test_phase103_r1_offline_qualification_boundary.py `
  tests/test_phase105_r1_constructor_authorization.py `
  tests/test_phase107_r1_authorization_provenance.py `
  tests/test_phase111_gate_provenance.py `
  tests/test_phase117_trusted_service.py `
  tests/test_phase118_provider_isolation.py `
  tests/test_phase126_listener_readiness.py `
  tests/test_phase140_trusted_service_integration.py `
  tests/test_phase140_qualification_provenance.py -q
```

Result: all focused tests pass except the explicit cross-identity/operator skips.

Updated characterization tests:

- Phase 136 worker-key test now asserts the ephemeral key is gone.
- Phase 136 gate test now asserts provenance is checked.
- Phase 136 v2 test now asserts v1 is retained and v2 is gate-required.
- Phase 61 fixtures re-sign mutated reports so the intended gate rule is tested.
- Phase 95 producer test now expects the unsigned v1 producer output to be rejected.
- Phase 117/118 use the synthetic runtime/capability path; they remain plumbing tests, not cross-identity proofs.

### 9.4 Full suite

| Metric | Value |
|---|---:|
| Collected | 2,682 |
| Passed | 2,667 |
| Failed | 4 |
| Skipped | 11 |
| Errors | 0 |
| Duration | 133.06 s |

The 4 failures are the documented baseline failures:

1. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — CUDA VRAM.
2. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM.
3. `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

The 11 skips:

- 4 × `requires_second_logon` (3 Phase 137 conditions B/C + 1 Phase 140 foreign-SID).
- 3 × `operator_only` (2 Phase 137 service provisioning + 1 Phase 140 service/key provisioning).
- 1 × Phase 124 second-logon precondition.
- 3 × Phase 95 symlink/deleted/replacement evidence conditions.

The Phase 140 additions are 2 of the 11; the other 9 are baseline skips.

### 9.5 Tests that must not be misread

| Artifact | Correct reading |
|---|---|
| Synthetic anchor in `tests/phase140_support.py` | A public test key. Not a deployment. Not a production anchor. |
| `test_kernel_reports_the_connected_client_sid` | The token query is real, but the client is the same process/user. Owner-only control. |
| `test_service_pipe_dacl_names_service_and_clients_only` | SDDL construction/read-back. Not foreign-SID denial. |
| `test_peer_policy_rejects_...` | Mocked SID logic. Not kernel enforcement. |
| `test_no_v4_report_was_produced_in_this_phase` | Confirms no fabricated qualification evidence. |
| Phase 117 IPC round trip | Synthetic service SID with `require_process_identity=False`; owner-only plumbing. |
| Phase 140 skips | NOT EXECUTED. A skip is not a pass. |

### 9.6 Properties established offline

- Untrusted/substituted anchor rejected by the pinned digest.
- Attacker signing key rejected for capabilities, usage records, and reports.
- Client cannot choose the issuer key or create service-signed evidence.
- Provider execution requires a verified capability and a single-use service token.
- Capability replay is rejected after service restart.
- Missing/expired/revoked/wrong-subject/operation/scope capabilities are rejected.
- Signed usage chain detects modification, deletion, reordering, truncation, duplicate request ids, attacker signatures, and corrupt heads.
- Persistence failure prevents acknowledgement.
- Qualification v4 rejects unsigned/unprovenanced v1 or v2 evidence, mismatched hashes, duplicate request ids, expired capabilities/reports, mock transport, and missing/invalid identities.

### 9.7 Properties NOT established

- A live dedicated Windows service identity.
- A service-only private key and protected ACLs.
- A pinned production anchor in protected configuration.
- Genuine foreign-SID denial.
- Durable replay protection against an attacker who can write the replay state (the operator ACL is required).
- Evidence-store rollback resistance beyond the pinned chain head.
- Qualification v4 execution. No v4 report exists; the producer is not migrated.

---

## 10. Operator provisioning runbook

**Audience:** a human Windows administrator with local elevation.  
**Status:** review document. **No command below was executed by Phase 140.** Do not run on a shared production host without a change ticket and rollback window. Never put a password, private key, or credential in a command line, file, ticket, chat, or repository. Replace `<SERVICE_SID>`, `<CLIENT_SID>`, `<SERVICE_ACCOUNT>` with values resolved on the target host.

**Evidence labels:** **ORDINARY** (safe read-only inspection), **ELEVATED** (administrator token, changes machine state), **APPROVAL** (named operator/security approval required), **SECOND LOGON** (genuine second non-admin logon; a same-user process is not a substitute).

### Step 1 — Approve the architecture and custody model

- **Identity:** security owner + service owner. **Elevation:** decision only. **Category:** APPROVAL.
- **Decision:** dedicated service identity distinct from every client; service-owned Ed25519 key; pinned public anchor with protected SHA-256; protected evidence/replay directories; client-SID authorization; key rotation/revocation ownership.
- **Expected:** signed change record naming the service account, key custodian, verifier identity, rollback owner.
- **Verification:** change record exists and matches steps 2–16.
- **Rollback:** none (decision record).

### Step 2 — Select the service identity

- **Identity:** security owner. **Elevation:** no to select, ELEVATED to create. **Category:** APPROVAL + ELEVATED.
- **Preferred:** virtual service account `NT SERVICE\GuardboundSvc` (no interactive password). **Alternative:** dedicated local standard account `guardbound-svc`, no interactive logon, only `SeServiceLogonRight`.
- **Do not use:** administrator account, client account, `CSLAB`, `kainu`, `ADMINIT`, or any interactive user.
- **Expected:** service SID distinct from every client SID.
- **Verify:**

```powershell
whoami /user
Get-LocalUser | Select-Object Name,Enabled,Description
(Get-LocalUser -Name 'guardbound-svc' -ErrorAction SilentlyContinue).SID.Value
sc.exe showsid GuardboundSvc   # after service registration
```

- **Rollback:** delete the account/service only after stopping the service and preserving evidence.

### Step 3 — Install the service and recovery configuration

- **Identity:** administrator. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.

```powershell
$svc = 'GuardboundSvc'
$bin = 'C:\ProgramData\Guardbound\bin\guardbound-service.exe'
New-Service -Name $svc -BinaryPathName $bin -StartupType Automatic `
  -DisplayName 'Guardbound Trusted Service' `
  -Description 'Guardbound trusted R1 service (offline phase; no provider without authorization)'
sc.exe failure $svc reset= 86400 actions= restart/5000/restart/30000/restart/60000
sc.exe qfailure $svc
sc.exe config $svc obj= "NT SERVICE\GuardboundSvc"
```

- **Expected:** registered, automatic, recovery configured, **not started** until steps 4–11 are complete.
- **Verify:** `sc.exe qc $svc` and `sc.exe qfailure $svc`.
- **Rollback:** `sc.exe stop $svc; sc.exe delete $svc`. Do not delete evidence directories.

### Step 4 — Generate the service-only private key

- **Identity:** the service identity only. Never the client user. **Elevation:** provisioning context must write the service-owned directory. **Category:** APPROVAL + ELEVATED.

```powershell
$trust = 'C:\ProgramData\Guardbound\trust'
New-Item -ItemType Directory -Force -Path $trust | Out-Null
```

Run the following **as the service identity** (for example a temporary scheduled task with `-User "NT SERVICE\GuardboundSvc" -LogonType ServiceAccount`, or an interactive logon as the dedicated standard account with a credential entered at the prompt and never recorded):

```powershell
@'
from pathlib import Path
import hashlib, json, os
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

trust = Path(r"C:\ProgramData\Guardbound\trust")
key = Ed25519PrivateKey.generate()
(trust / "issuer.ed25519.key").write_text(
    key.private_bytes_raw().hex(), encoding="utf-8")
anchor = {
    "schema_version": "guardbound-trust-anchor.v1",
    "issuer_identity": os.environ["GUARDBOUND_SERVICE_IDENTITY"],
    "key_id": os.environ["GUARDBOUND_KEY_ID"],
    "public_key": key.public_key().public_bytes_raw().hex(),
}
raw = json.dumps(anchor, sort_keys=True, indent=2).encode("utf-8")
(trust / "issuer.ed25519.json").write_bytes(raw)
print("anchor_sha256=" + hashlib.sha256(raw).hexdigest())
'@ | python -
```

- **Expected:** key (64 hex chars) and anchor exist; only the anchor digest is printed.
- **Verify:** `Get-Item ...issuer.ed25519.key, ...issuer.ed25519.json | Select-Object FullName,Length,LastWriteTime`.
- **Rollback:** stop the service, preserve files, revoke the key id, follow step 16. Do not overwrite a key that may have signed evidence.

### Step 5 — Record the pinned anchor digest

- **Identity:** administrator/security owner. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.
- **Action:** write the digest to `C:\ProgramData\Guardbound\trust\anchor.sha256`, readable by the verifier and writable only by SYSTEM/service/administrator recovery; **not** writable by the client.
- **Expected:** exactly one 64-hex digest matching `Get-FileHash issuer.ed25519.json`.
- **Verify:**

```powershell
Get-Content C:\ProgramData\Guardbound\trust\anchor.sha256
(Get-FileHash C:\ProgramData\Guardbound\trust\issuer.ed25519.json -Algorithm SHA256).Hash.ToLower()
```

- **Rollback:** restore the previous protected record; never point it at an unverified anchor.

### Step 6 — Configure the service and verifier environment

- **Identity:** administrator. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.
- **Action:** set protected machine configuration for the service and verifier:

```text
GUARDBOUND_TRUST_ANCHOR_PATH=C:\ProgramData\Guardbound\trust\issuer.ed25519.json
GUARDBOUND_TRUST_ANCHOR_SHA256=<64-hex digest>
GUARDBOUND_SERVICE_KEY_PATH=C:\ProgramData\Guardbound\trust\issuer.ed25519.key
GUARDBOUND_SERVICE_IDENTITY=<SERVICE_SID>
GUARDBOUND_CLIENT_SIDS=<CLIENT_SID>[,<OTHER_CLIENT_SID>...]
GUARDBOUND_EVIDENCE_DIR=C:\ProgramData\Guardbound\evidence
GUARDBOUND_REPLAY_STATE_PATH=C:\ProgramData\Guardbound\state\replay.json
GUARDBOUND_EXPECTED_ISSUER=<service issuer identity>
GUARDBOUND_EXPECTED_KEY_ID=<key id>
```

If the verifier runs as the client identity, machine configuration is not sufficient: the client can often read-and-replace user-scoped configuration. Run the verifier under a separate verifier identity or a protected service. This is a deployment prerequisite, not a code property.

- **Expected:** service and verifier resolve the same anchor path/digest; the client cannot write them.
- **Verify (as service identity):** `[Environment]::GetEnvironmentVariable('GUARDBOUND_TRUST_ANCHOR_SHA256','Machine')`.
- **Rollback:** restore previous machine configuration; stop the service first.

### Step 7 — Protect the private-key ACL

- **Identity:** administrator. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.

```powershell
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.key /inheritance:r
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.key /grant:r "SYSTEM:(F)"
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.key /grant:r "<SERVICE_ACCOUNT>:(F)"
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.key
```

- **Expected:** exactly SYSTEM + service account. No `Everyone`, `Users`, `Authenticated Users`, `Administrators`, or client SID.
- **Verify (as client):** `Get-Content ...issuer.ed25519.key -ErrorAction Stop` must fail with access denied. Do not print the key.
- **Rollback:** restore the previous ACL. Never broaden the ACL to fix an access error; fix the service identity.

### Step 8 — Protect the public-anchor ACL

- **Identity:** administrator. **Elevation:** ELEVATED. **Category:** ELEVATED.

```powershell
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.json /inheritance:r
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.json /grant:r "SYSTEM:(F)"
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.json /grant:r "<SERVICE_ACCOUNT>:(F)"
icacls C:\ProgramData\Guardbound\trust\issuer.ed25519.json /grant:r "<CLIENT_ACCOUNT>:(R)"
```

- **Expected:** client reads the anchor; cannot replace it or the digest record.
- **Verify:** `icacls` read-back; client write attempt must fail.
- **Rollback:** restore the previous ACL; do not grant client write access.

### Step 9 — Protect the evidence and replay directories

- **Identity:** administrator. **Elevation:** ELEVATED. **Category:** ELEVATED.

```powershell
New-Item -ItemType Directory -Force -Path C:\ProgramData\Guardbound\evidence | Out-Null
New-Item -ItemType Directory -Force -Path C:\ProgramData\Guardbound\state | Out-Null
icacls C:\ProgramData\Guardbound\evidence /inheritance:r
icacls C:\ProgramData\Guardbound\evidence /grant:r "SYSTEM:(OI)(CI)(F)"
icacls C:\ProgramData\Guardbound\evidence /grant:r "<SERVICE_ACCOUNT>:(OI)(CI)(F)"
icacls C:\ProgramData\Guardbound\state /inheritance:r
icacls C:\ProgramData\Guardbound\state /grant:r "SYSTEM:(OI)(CI)(F)"
icacls C:\ProgramData\Guardbound\state /grant:r "<SERVICE_ACCOUNT>:(OI)(CI)(F)"
```

- **Expected:** client has no write access; do not put evidence inside the repository.
- **Verify (as client):** create a probe file; expect access denied.
- **Rollback:** restore previous ACLs; preserve all evidence files.

### Step 10 — Configure the named-pipe DACL and client-SID allowlist

- **Identity:** administrator. **Elevation:** ELEVATED for configuration; ordinary for inspection. **Category:** ELEVATED.
- **Action:** set `GUARDBOUND_CLIENT_SIDS` to exact client SIDs. The service derives `SYSTEM:GA`, service `GA`, client `GRGW`; no broad principals. No group-SID shortcuts, no anonymous, no SYSTEM client.
- **Expected:** live DACL contains only SYSTEM, service, named clients; kernel SID outside the allowlist is rejected.
- **Verify (owner-only control):** `python scripts\verify_cross_identity_ipc.py --probe`. This does **not** prove foreign-SID denial.
- **Rollback:** restore previous allowlist/configuration and restart the service.

### Step 11 — Start the service and verify fail-closed behavior

- **Identity:** administrator to start; ordinary to query. **Elevation:** ELEVATED. **Category:** ELEVATED.

```powershell
sc.exe start GuardboundSvc
sc.exe query GuardboundSvc
```

- **Expected:** service starts only with complete trust configuration; `trusted_service.py` exits clearly if the runtime cannot load; request without a signed capability is rejected; non-allowlisted SID is rejected before parsing; provider operation without service authorization makes zero provider calls.
- **Verify:** service log tail; run the status query and a negative capability test.
- **Rollback:** `sc.exe stop GuardboundSvc`; correct configuration; preserve logs/evidence.

### Step 12 — Genuine cross-identity test (second non-admin account)

- **Identity:** administrator to set up; **SECOND LOGON** to execute. **Elevation:** ELEVATED to create the test account; ordinary in the second session. **Category:** APPROVAL + SECOND LOGON.
- **Deny path:** from the second account, attempt a privileged operation; expect access denied / SID not authorized; record actual client SID and server rejection.
- **Control path:** temporarily add that SID to a **test-only** allowlist, restart, repeat; expect capability verification to be reached. Remove the temporary entry immediately.
- **Expected:** denial attributable to the allowlist; the control shows the only change was the allowlist.
- **Verify:** preserve server/client fragments with SIDs, timestamps, command lines (no credentials).
- **Rollback:** remove the temporary allowlist entry, restart; delete the test account only with approval.

A same-user process, anonymous token, or owner-only pipe test is **not** a cross-identity test.

### Step 13 — Service restart and replay-protection test

- **Identity:** administrator + test client. **Elevation:** ELEVATED to restart. **Category:** ELEVATED + test.
- **Action:** issue a short-lived capability, execute one operation, record the receipt/usage record, restart, replay the same capability.
- **Expected:** rejection (`nonce already used` / `capability already consumed`), no new usage record, no provider call; chain head continues from the pre-restart head.
- **Verify:** `python -m pytest tests/test_phase140_trusted_service_integration.py -q` for the code-level restart test; the live test uses the provisioned service.
- **Rollback:** preserve replay state and evidence; do not delete them to reset a rejection.

### Step 14 — Signed usage-chain verification

- **Identity:** verifier identity. **Elevation:** ordinary if it can read evidence; ELEVATED otherwise. **Category:** ELEVATED (read access).

```powershell
@'
import os
from guardbound.trust import attestation
from guardbound.trust.evidence import SignedEvidenceStore

anchor = attestation.load_anchor_from_environment()
store = SignedEvidenceStore(os.environ["GUARDBOUND_EVIDENCE_DIR"])
result = store.verify(
    anchor,
    expected_service_identity=anchor.issuer_identity,
    expected_client_identity=os.environ["GUARDBOUND_VERIFIER_CLIENT_SID"],
)
print(result)
'@ | python -
```

- **Expected:** chain verifies; head matches the report's `usage_chain_head` and the operator's expected-head record.
- **Rollback:** do not edit the ledger/head. Preserve failures as evidence of compromise or corruption.

### Step 15 — Rotate or revoke a key

- **Identity:** security owner + administrator. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.
- **Action:** stop the service; add the old key id to `GUARDBOUND_REVOKED_KEYS` (and compromised capability ids to `GUARDBOUND_REVOKED_CAPABILITIES`); generate a new key/anchor with a new key id; provision the new anchor/digest; restart; verify old capabilities/records fail revocation; preserve the old key per retention policy; do not delete evidence.
- **Expected:** new records use the new key id; old capabilities/records fail.
- **Rollback:** restore the previous configuration only if the new key is not yet used. Once new evidence exists, do not roll back; preserve both anchors during the transition.

### Step 16 — Rollback and recovery

- **Identity:** administrator + security owner. **Elevation:** ELEVATED. **Category:** APPROVAL + ELEVATED.
- **Order:**
  1. stop the service;
  2. preserve evidence, replay state, logs, public anchor (never delete evidence);
  3. restore the previous known-good configuration (anchor path/digest, service identity, client SIDs, evidence/replay paths);
  4. if the key is compromised, revoke the key id and capability ids and rotate; do not claim old evidence is trusted;
  5. restore ACLs from the change record; no broad ACE shortcuts;
  6. administrative recovery access must be documented and temporary; remove the temporary ACE after recovery;
  7. delete a test account only with approval; delete the service only after evidence preservation;
  8. re-run steps 11–14.
- **Expected:** the service fails closed rather than running with a partial trust configuration.
- **Verify:** `sc.exe query`, `icacls` read-back, `verify_cross_identity_ipc.py --probe`, signed-chain verifier.

---

## 11. Frozen-artifact hashes

Before and after the full suite; **`CHANGED_COUNT=0`**.

| Artifact | SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | UNCHANGED |
| Official HarmBench test file | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | UNCHANGED |
| Released NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | UNCHANGED |
| `results/experiments/E1/manifest.jsonl` | `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51` | UNCHANGED |
| Historical qualification JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | UNCHANGED |
| Historical qualification usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | UNCHANGED |
| Historical qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | UNCHANGED |
| Historical prompt-fidelity evidence | `8b563890bf5ca10f0a679fc8a2fdcb70bb8c6edf5619a27bbc347d15eb2a59a2` | UNCHANGED |

The prompt-fidelity hash differs from the Phase 139 brief's transcription (`…9d2dcf…`); the file, `Get-FileHash`, and the Phase 138 record agree on `8b563890…`. The file was not modified.

---

## 12. Remaining operator actions

These are required before the production boundary can be claimed. None were performed.

1. Approve the dedicated service identity + service-owned key + pinned public anchor architecture.
2. Provision `NT SERVICE\GuardboundSvc` or a dedicated non-admin local account; grant only `SeServiceLogonRight`; install the service with recovery.
3. Generate the service key **as the service identity** at `%PROGRAMDATA%\Guardbound\trust\issuer.ed25519.key`; ACL `SYSTEM:F` + service SID:F only.
4. Provision the public anchor and pin its SHA-256 in protected configuration; ACL `SYSTEM:F` + service:F + client:R.
5. Protect `%PROGRAMDATA%\Guardbound\evidence` and the replay state; client must not write them.
6. Configure the pipe DACL for SYSTEM + service + client only; no broad principals.
7. Add the client SID allowlist to protected configuration.
8. Run a genuine cross-identity test with a second non-admin logon; record actual SIDs and server/client evidence.
9. Run the restart/replay and signed-chain verification against the provisioned service.
10. Migrate the qualification producer to the service-owned signed v2 writer, then run an authorized qualification v4 probe set. The current producer still emits v1 and is rejected by the gate.

---

## 13. Explicit limitations

- **No dedicated service identity exists.** This session is non-elevated; no service account, service, key, anchor, or protected ACL was created.
- **No production trust anchor exists.** The test suite installs a synthetic, public test anchor in a temporary directory. It is not a deployment.
- **No genuine cross-identity test ran.** Owner-only and synthetic-SID tests exercise the code path but do not prove foreign-SID denial.
- **The IPC secret remains same-user readable.** The service now also checks the kernel client SID, but the DPAPI secret is still bearer material; possession is not identity.
- **The qualification producer is not migrated.** It writes v1 rows; the v4 gate correctly rejects them. Migrating the producer requires the service-owned writer and the provisioned key.
- **The evidence store is not itself protected by an OS ACL here.** The operator must provision the ACLs. Rollback of the entire store to an earlier self-consistent prefix is detectable only via the pinned head in the report/operator configuration.
- **Arbitrary hostile in-process Python code remains outside the code-level guarantee.** The service token registry and private key are protected against request-level and ordinary bypasses, not against code that already runs inside the trusted process.
- **No paid qualification or R1 run was attempted.** Historical v1 qualification evidence remains unauthenticatable and `NOT_QUALIFIED`.
- **Unit tests are not a Windows security boundary.** The synthetic-key tests establish code behavior, not deployment security.

---

## 14. Final status

### `PARTIAL — CODE INTEGRATION COMPLETE, OPERATOR PROVISIONING REQUIRED`

The offline service, authorization, persistence, and qualification-gate integrations are implemented and tested. The live Windows trust boundary is not provisioned, and the genuine cross-identity tests were not executed. No paid call, qualification probe, R1 experiment, or attack was performed.
