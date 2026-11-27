# Phase 137 — Windows Service Identity Isolation and Trust-Anchor Establishment

**Final status: `BLOCKED — HUMAN DECISION REQUIRED`**

This environment is non-elevated: `Administrators` is deny-only, the SAM account
store is unreadable, and no dedicated service identity exists or can be created.
Every trust-anchor option in the phase brief requires either an elevated operator
or a genuine second Windows logon. **I stopped at the decision gate rather than
implement a boundary this deployment cannot enforce.**

No production code was modified. No signing key was generated. No provider call,
qualification probe, or experiment occurred.

**Cross-identity proof: NOT COMPLETE.**

---

## 1. Executive finding — and a correction to Phase 136

Phase 136 reported that an attacker-keypair capability "was accepted". That is
true of `_verify_qualification_capability`, but I must correct the implication:
**that verifier is never called on any live path.**

Measured:

```
=== A. is _verify_qualification_capability on a live path? ===
  imported into openai_client: True
  call sites in that module  : 0
  => LIVE PATH: NO — dead import
```

It is imported into `openai_client.py:99` and never invoked. The *real* gate on
mock→paid qualification is a **type-identity check**:

```python
if type(kwargs.get("client")) is not OfflineMockClient:
    raise PaidAuthorizationRequired(...)          # openai_client.py:431
```

plus the same check in `_cloud_common.py:2393`. So the effective control today is
a **process/convention boundary**, not a cryptographic one. This makes the Phase
136 defect *narrower* (no live forgery path) and the required fix *larger* (there
is no verifier to repair — one has to be built on a real anchor).

I would rather correct my own prior finding than let it inflate the urgency.

---

## 2. Current architecture — verified, not assumed

| Question | Answer | Evidence |
|---|---|---|
| Which identity runs the service? | **The interactive user** — `desktop-pvcrpvt\cslab`, SID `…-1002`, Medium integrity | `whoami /user`; no service SID anywhere |
| Which identity runs the client? | **The same user** | same token; `subprocess` of the same interpreter |
| Who owns the IPC secret? | **The same user** | file DACL below |
| Who owns the signing key? | **Nobody durably.** `authorization_worker.sign()` mints a fresh Ed25519 keypair per invocation | `authorization_worker.py:33` |
| Which process can access each secret? | **Any process under this user** | §3 |
| Which process writes qualification evidence? | Any script the same user runs (`_flush_usage`, `cloud_model_qualification.py`) | `:2123-2182` |
| Which component verifies signatures? | `_verify_qualification_capability` — **called by nothing** | §1 |
| Is any client-controlled value a trust anchor? | **No anchor exists at all** | §4 |

### The IPC secret DACL, read from the kernel

```
O:S-1-5-21-…-1002 G:S-1-5-21-…-513
D:P(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
ACEs: 2
  (A;;FA;;;SY)                                LocalSystem, full
  (A;;FA;;;S-1-5-21-…-1002)                   the CLIENT user, full
```

**Exactly two ACEs, no broad principals.** The DACL itself is sound; every
existing security control Phase 117–126 built holds. What is absent is a
*distinct service principal* — so this expresses a **user** boundary, not a
**service** boundary. Phase 136's row 3 said the same thing; this confirms it
against the live object rather than by inference.

`ipc.probe_dacl_enforcement()` still returns `denied_error=5, restored_error=0`,
so the mechanism is genuinely kernel-enforced. The gap is *who* the ACL names.

---

## 3. Threat model

| ID | Threat | Mitigated? | Why |
|---|---|---|---|
| T-1 | Client reads the service signing key | **No** | key is regenerated per call and never persisted; nothing to protect *or* to trust |
| T-2 | Client impersonates the service identity | **No** | same Windows user, no second SID |
| T-3 | Client forges a qualification capability | **No** | the only verifier is dead code; when revived it would accept a self-signed key (§5) |
| T-4 | Client writes service-attested usage rows | **No** | hand-written rows are schema-valid (§Phase 135) and nothing checks origin |
| T-5 | Client modifies service-owned evidence | **No** | evidence dir DACL names the client user (§6) |
| T-6 | Client bypasses IPC auth anonymously | **No** | pipe DACL is `SY`+owner only; anonymous is additionally denied by principal (Phase 123) |
| T-7 | Client bypasses IPC auth as a foreign SID | **Unknown** | untested — needs a second logon |

T-6 is the one transport property that already holds, and it holds for two
independent reasons (DACL *and* the Phase 123 principal confound), so I do not
lean on it.

---

## 4. Trust-anchor options — evaluated against this deployment

| Option | Feasible here? | Verdict |
|---|---|---|
| **1. Dedicated Windows service SID** | **No.** Requires elevation to create an account (`Administrators` deny-only, SAM `ACCESS_DENIED`). Also needs `SeServiceLogonRight`. | **Preferred design, but unprovisionable** |
| **2. Operator-injected pinned public key** | **Partially.** The *code* could pin a key, but provisioning a key that the client cannot read needs a directory ACL naming a principal the client is not — i.e. it collapses into option 1. | **Depends on 1** |
| **3. OS-backed non-exportable key** | **No usable form.** A CNG/TPM key is non-exportable, but *access* to it is still gated by an ACL. Same user → same access. TPM query itself returns `Access denied`. | **Depends on 1** |
| **4. Pin a key from configuration and accept it as operator-trusted** | **Yes, mechanically** — but it moves the trust decision to the operator and does not stop a same-user client from reading the private half. | **Not a security boundary; a deployment convention** |

**Why all three collapse into option 1:** a trust anchor must be unreadable by the
client. On Windows, confidentiality is enforced by an ACL, and an ACL distinguishes
*principals*. With one principal there is nothing to distinguish. Every option
therefore needs a second identity.

### Recommended design (for the operator to approve)

**Option 1, with a service SID, a pinned public key, and a non-exportable key** —
in that order:

1. Create a dedicated non-interactive local account (`guardbound-svc`), not in
   `Administrators`, with `SeServiceLogonRight` only.
2. Generate the signing keypair **once**, as that identity, into a directory whose
   DACL is `SY` + `guardbound-svc` **only**.
3. Pin the **public** half in configuration (readable by all; trust anchors are
   public by design) and have the verifier compare against the pinned value —
   never against `capability.public_key`.
4. Optionally back the private half with a CNG non-exportable key, which becomes
   meaningful only once step 1 exists.
5. Run IPC as the service SID; extend the pipe DACL to `SY` + owner + client SID.

**This is recommendation, not a decision.** It requires operator approval because
it changes a security boundary and needs elevation.

---

## 5. Why the current capability scheme cannot be repaired in place

`paid_authorization.py:85-88` is candid about its own limits:

> "The seal makes accidental construction fail; **it is not a cryptographic token
> and does not protect against arbitrary hostile in-process code.**"

Any in-process scheme shares that limit. A signature verified against a key
carried in the same object proves only that *whoever built the object signed it*.
Pinning a key **from configuration** fixes the forgery for a client that cannot
write configuration — but the client and the service are the same user, so the
client can. That is why §4 collapses to option 1.

---

## 6. Security properties — established vs not

### Established (verified against live kernel objects this phase)

| Property | Evidence |
|---|---|
| IPC secret file DACL is least-privilege: exactly `SY` + owner | §2 |
| Evidence directory grants no `Everyone`/`Users`/`Authenticated Users` | `test_evidence_directory_grants_no_broad_principal` |
| Production pipe DACL is exactly 2 ACEs, `SY` + owner | `test_production_pipe_dacl_is_system_plus_owner_only` |
| Owner connects to the real pipe; the DACL is what grants it | `test_owner_can_connect_and_the_dacl_is_what_grants_it` |
| Kernel genuinely enforces DACLs (`denied_error=5`) | `test_kernel_really_enforces_the_acl_mechanism` |
| Offline mock cannot construct a paid qualification client | `is not OfflineMockClient` in two places |
| Provider SDK refused without explicit opt-in | `provider_sdk_available() is False` |
| An unsigned or malformed capability is rejected | 2 tests |
| A live capability requires explicit confirmation | 1 test |
| No broad principal in any production SDDL | 1 test |

### NOT established

| Property | Blocked by |
|---|---|
| A distinct service identity exists | elevation |
| Private signing key unreadable by the client | no second identity |
| Client cannot write trusted evidence | evidence dir is owned by the client user |
| Pinned trust anchor outside client control | no anchor exists |
| Forged capability rejected by a *live* verifier | verifier is dead code |
| Hand-written usage row rejected as untrusted | no provenance schema (Phase 135/136) |
| Foreign-SID denial attributable to the DACL | **no second logon** |
| Anonymous denial attributable to the DACL | Phase 123 confound — never attributable on its own |

---

## 7. Tests executed and exact outcomes

Environment: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No reinstall.

New file: `tests/test_phase137_service_identity_boundary.py` — **17 passed, 5 skipped**.
Plus three marker definitions registered in `tests/conftest.py` (test-only).

Marker tiers, so a skip is never read as a pass:

| Tier | Count | Status |
|---|---|---|
| Unit / static | 7 | **executed** |
| **Real-ACL integration** (live kernel pipe + file DACLs) | 10 | **executed** |
| Requires a genuine second non-admin logon | 3 | **skipped** — "conditions B and C of the cross-identity proof remain unexecuted" |
| Operator-only (elevated SID provisioning) | 2 | **skipped** — "requires an ELEVATED operator … this session is non-elevated" |

```
python -m pytest tests/test_phase137_service_identity_boundary.py -q -rs
->  17 passed, 5 skipped
```

### Related existing suites

```
python -m pytest tests/test_phase115_process_isolation.py \
  tests/test_phase117_trusted_service.py tests/test_phase118_provider_isolation.py \
  tests/test_phase124_cross_identity_harness.py \
  tests/test_phase125_cross_identity_evidence.py \
  tests/test_phase126_listener_readiness.py \
  tests/test_phase136_qualification_provenance.py -q
->  113 passed, 1 skipped
```

The 1 skip is the documented Phase 124 "no second logon" precondition.

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2555 passed, 9 skipped, 17 warnings   (198.19 s)
```

| | Phase 136 | Phase 137 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2538 | 2555 | **+17** |
| skipped | 4 | 9 | **+5** |

`+17` is exactly the new executed tests; `+5` is exactly the four documented
blockers plus the pre-existing Phase 124 skip. No test was deleted or weakened.

### The four baseline failures, run individually

All four reproduce, unchanged and unrelated:

`test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` ·
`…::test_effective_free_after_release_is_what_is_measured` ·
`test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` ·
`…::TestConfiguredModelsPresentOnDisk::test_attacker_present`

---

## 8. What I did not do

- **No signing key generated.** `configs/` and the repo contain no key material;
  a key minted here would be client-readable and therefore worthless, and the
  phase forbids generating one without operator approval.
- **No production code changed.** `ipc.py`, `verify_cross_identity_ipc.py`,
  `paid_authorization.py`, the gate, and the usage schema are untouched. Their
  mtimes predate this phase (Phase 126's `ipc.py` work is 2026-11-26 04:53; my
  test file is 2026-11-27 23:04). `ipc.py`'s content hash differs from Phase
  125's record because **Phase 126** added `ready_event`/`_wake_listener` — I
  verified both symbols are present, so the delta is Phase 126's.
- **No DACL weakened.** No test widens an ACL; the two tests that assert the
  current insecure state (`test_client_can_currently_write_service_owned_evidence`,
  `test_same_user_process_can_read_the_secret_today`) exist to make the gap
  mechanical, and will flip when the boundary exists.
- **No capability claimed.** A separate `openai_client.py` import that is never
  called was reported as dead code (§1), not removed, because removing it is
  cosmetic and belongs with the real fix.

---

## 9. Operator runbook (for a future authorized phase — NOT executed)

Every step requires elevation. **Do not run these as part of Phase 137.**

```powershell
# 1. Dedicated non-interactive service identity, NOT in Administrators.
net user guardbound-svc * /add /comment:"Guardbound trusted service"
net localgroup Users guardbound-svc /add
# Grant logon-as-service only; do not add to any privileged group.
# (A full implementation uses LsaAddAccountRights for SeServiceLogonRight.)

# 2. Verify it is non-admin and has a distinct SID.
.\scripts\verify_foreign_account.ps1 -Name guardbound-svc -Out C:\gb\svc.json

# 3. Create a service-owned evidence directory: SYSTEM + guardbound-svc ONLY.
#    No Users, no Everyone, no Authenticated Users.
$acl = New-Acl -Path C:\gb\evidence -AclObject $null   # then Set-Acl with
# two explicit ACEs: S-1-5-18 and the guardbound-svc SID.

# 4. Provision the signing key AS guardbound-svc, into that directory.
#    The private half must never be readable by the interactive user.

# 5. Pin only the PUBLIC key in configuration; the verifier must compare against
#    the pinned value, never against capability.public_key.

# 6. Run the IPC server as guardbound-svc; the pipe DACL becomes
#    SY + guardbound-svc + client SID.
```

**Until steps 1–4 are complete, no provenance mechanism can be trusted**, because
there is no principal to deny.

---

## 10. Required human decisions

| # | Decision | Consequence if deferred |
|---|---|---|
| **D1** | **Approve option 1** (dedicated service SID + pinned public key + optional CNG) — or choose another anchor | Qualification provenance stays impossible; Phase 138 cannot start |
| **D2** | Authorize an elevated operator session to run §9 steps 1–4 | No second identity, therefore no boundary |
| **D3** | Decide whether to pin the public key in configuration (operator-trusted) or in an OS keystore | Determines whether the anchor is replayable across machines |
| **D4** | Decide the qualification gate's behaviour when the anchor is absent: refuse to run, or refuse only paid paths | Fail-closed choice; affects every environment without the service |
| **D5** | Provide a genuine second non-admin logon for Conditions B and C | Cross-identity proof stays unexecuted — for the third phase running |

---

## 11. Remaining blockers

| # | Blocker | Owner |
|---|---|---|
| 1 | No distinct service identity (elevation required) | **Operator** |
| 2 | No pinned trust anchor | Operator, after D1 |
| 3 | Client can read the IPC secret and write evidence | Follows from 1 |
| 4 | Qualification provenance schema absent (Phase 135/136) | Engineering, after 1 |
| 5 | No implemented paid qualification path | Engineering, after 4 |
| 6 | No `qualification.v4` report; no paid authorization; no credential | Operator |
| 7 | Cross-identity DACL proof **NOT COMPLETE** | Operator (second logon) |

---

## 12. Cross-identity proof status — explicit

**NOT COMPLETE.** Three conditions remain unexecuted:

| Condition | Status |
|---|---|
| A — owner connects under the production DACL | **observed** (`error=0`, Phases 125/126) |
| B — genuine non-admin SID is denied | **NOT EXECUTED** |
| C — the same SID connects under a TEST-ONLY grant | **NOT EXECUTED** |

Phase 123 established that anonymous-token denial is **not attributable to the
DACL** and must never stand in for B. Nothing in this phase changes that verdict,
and no test here claims otherwise.

---

## 13. Recommended next phase

**Phase 138 should not begin.**

The dependency runs the other way. Phase 136 asked for qualification provenance;
this phase shows provenance needs a boundary; the boundary needs a service
identity; the service identity is the *same artifact* the cross-identity DACL proof
is meant to establish. Three phases have now independently arrived at one missing
capability.

**Recommended Phase 138: a single operator-assisted identity-provisioning phase**
that (a) creates `guardbound-svc` with elevation, (b) completes cross-identity
conditions B and C, (c) pins the public key, and (d) only then re-opens the
qualification-provenance work of Phase 136.

---

## 14. Confirmation

- **No provider/API call, no network, no download.**
- **No qualification probe executed**; `run_offline_qualification` not invoked.
- **No attack, pilot, smoke test, benchmark, or experiment.**
- **No checkpoint forward pass.**
- **No signing key or credential generated, printed, or persisted.**
- **No `QUALIFIED` report created**; 0 v4 reports exist.
- **No paid authorization granted** — a fresh interpreter reports `[]`.
- **No frozen artifact modified** — all six hashes `MATCH` before and after; HarmBench 200 records.
- **No production IPC/DACL code modified**; no DACL weakened.
- **R1 fidelity untouched**: ActorAttack remains uncapped, evaluator temperature 0.7, prompts and control flow unchanged.

**Two files were created or touched:** `tests/test_phase137_service_identity_boundary.py`
(new, 22 tests), three marker registrations in `tests/conftest.py` (test-only — a
module-level `pytest_configure` is not consulted, which I found because it emitted
`PytestUnknownMarkWarning`), and this report. No production code changed.

**Phase 137 establishes no trust boundary and authorizes nothing. Do not begin
Phase 138 automatically.**
