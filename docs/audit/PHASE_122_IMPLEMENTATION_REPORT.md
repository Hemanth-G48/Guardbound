# Phase 122 — Windows Cross-Identity IPC Denial Proof

**Final status: NOT COMPLETE.**

The pipe DACL and the authorized-identity path are verified against the live kernel
object. **The foreign-identity connection attempt was not performed**, so the
cross-identity denial property is **not verified** and is not claimed.

Required capability is absent in this session: it is non-elevated
(`Administrators` is deny-only, medium integrity), and exercising a genuinely
distinct principal requires either that account's password or elevation. Per the
phase instructions I did not fabricate the identity, did not simulate the denial
with a mock, and did not weaken the DACL.

No provider credential was read, printed, validated or used. No real provider SDK
client was instantiated. No network request, qualification run, smoke test, pilot,
attack, benchmark or experiment was executed. No v4 report was created. No frozen
artifact was modified. Phase 123 was not started.

---

## 1. Environment and identity configuration actually used

```
User Name   : desktop-pvcrpvt\cslab
SID         : S-1-5-21-3691691326-71277510-3489473018-1002
Integrity   : Mandatory Label\Medium Mandatory Level (S-1-16-8192)
Groups      : BUILTIN\Administrators              -> Group used for deny only
              NT AUTHORITY\Local account and member of Administrators -> deny only
              BUILTIN\Users                       -> enabled
              NT AUTHORITY\Authenticated Users    -> enabled
Privileges  : SeChangeNotifyPrivilege (Bypass traverse checking) -> the only one
```

Elevation: **not available**. Only `SeChangeNotifyPrivilege` is enabled, so account
creation, token duplication for another user, and `SeSecurityPrivilege` work are all
unavailable.

| Role | Principal | Status |
|---|---|---|
| Expected service identity | `desktop-pvcrpvt\cslab` (current) | used |
| Expected authorized client | same SID `…-1002` | verified (connect succeeds) |
| Expected unauthorized foreign principal | any other local SID | **not exercised** |

Local accounts that exist and would be suitable foreign principals (listed
read-only, no modification): `Administrator`, `ADMINIT`, `kainu`,
`DefaultAccount`, `WsiAccount`, `WDAGUtilityAccount`, `Guest` (**inactive**,
`Account active: No`). None can be logged on without its password.

---

## 2. Actual pipe DACL — read from the kernel object, not inferred

`GetNamedSecurityInfoW` cannot address a pipe path: it returns **161**
(`ERROR_BAD_PATHNAME`). The descriptor was therefore read from the live handle with
`GetSecurityInfo(handle, SE_KERNEL_OBJECT, DACL_SECURITY_INFORMATION)`.

```
intended SDDL (from pipe_security_descriptor_string):
  D:(A;;GA;;;SY)(A;;GA;;;S-1-5-21-3691691326-71277510-3489473018-1002)

live DACL on the kernel pipe object:
  D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-3691691326-71277510-3489473018-1002)
```

`GA` is normalised by the kernel to `FA` (FILE_ALL_ACCESS) for the object. The
effective DACL contains **exactly two ACEs**: `LocalSystem` and the owning user.

Foreign well-known SIDs checked against the live DACL — all absent:

| SID | Principal | Present |
|---|---|---|
| `S-1-1-0` | Everyone | no |
| `S-1-5-32-545` | BUILTIN\Users | no |
| `S-1-5-11` | Authenticated Users | no |

This is a structural fact about the real object, not a claim that a foreign
connection was attempted.

---

## 3. Authorized-identity connection result (verified)

Full serve/connect round trip through the new harness:

```
server_exit   : 0
server_output : serving pipe 'p122-driver'
                dacl=D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
                | client_connected=True connect_error=0
client_exit   : 0
client_output : error=0
```

`--probe` output:

```
owner_sid            : S-1-5-21-3691691326-71277510-3489473018-1002
live_pipe_dacl       : D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
owner_connect_error  : 0
foreign_aces_present : []
probe_ok             : True
```

---

## 4. Foreign-identity connection result — NOT PERFORMED

`error=5` (`ERROR_ACCESS_DENIED`) was **not** observed, because no foreign process
was ever started. Blocking conditions:

- Logging on as `kainu`, `ADMINIT`, `WsiAccount`, etc. requires that account's
  password. I will not ask for, use, print or store a password.
- Creating a dedicated low-privilege account requires elevation, which is
  unavailable (`net user … /add` needs an enabled Administrator token).
- Duplicating another user's token requires `SeDebugPrivilege`, also unavailable.

Two supporting attempts were made and are reported as **inconclusive, not as
evidence**:

1. `AuthzInitializeResourceManager(0, …)` → **1314** `ERROR_PRIVILEGE_NOT_HELD`.
2. With `AUTHZ_RM_FLAG_NO_CENTRAL_ACCESS_POLICIES` the resource manager initialised,
   but `AuthzAccessCheck` returned **87** `ERROR_INVALID_PARAMETER` for every SID
   tried (`kainu`, `Guest`, `Administrator`, `WsiAccount`). The ctypes binding for
   that call was not correct, and an access-check is in any case **not** the
   connection test this phase requires. I am not presenting it as a denial result.

---

## 5. Kernel denial vs. application authentication — kept separate

| Layer | Mechanism | Verified this phase |
|---|---|---|
| Kernel access control | pipe DACL (2 ACEs, no foreign SIDs) | DACL verified; **denial not exercised** |
| Application authentication | HMAC over request + shared DPAPI-protected secret | covered by existing Phase 117 tests (forged MAC rejected) |
| Request schema | per-operation allowlist + strict field sets | covered (unknown ops, unexpected fields rejected) |
| Replay | per-server correlation-id set | covered (replay rejected) |

A successful HMAC rejection is **not** evidence of DACL denial, and the reverse.
The cross-identity property remains unproven at the kernel boundary.

---

## 6. Existing IPC controls preserved (no regression)

Kernel-enforced pipe DACL; DPAPI-protected client secret; client-file DACL; HMAC
request authentication; strict per-operation schemas; payload limits; replay
rejection; fixed operation allowlist; service-side authorization consumption;
lock-guarded listener-handle ownership; correct idle shutdown; safe
`ERROR_PIPE_BUSY` handling; exactly-once handle closure.

Changes this phase are additive only: one new operator tool,
`scripts/verify_cross_identity_ipc.py`. `ipc.py` was **not** modified. No
unrestricted pipe operation, command execution or generic deserialization was added.

---

## 7. Deliverable harness

`scripts/verify_cross_identity_ipc.py` — three subcommands, each a separate process:

```
# 1. Unelevated self-check (runs here)
python scripts\verify_cross_identity_ipc.py --probe

# 2. Server side, using exactly the service DACL
python scripts\verify_cross_identity_ipc.py --serve-once --pipe p122x

# 3. Real CreateFileW attempt; run as the principal under test
python scripts\verify_cross_identity_ipc.py --try-connect --pipe p122x
```

The tool never handles credentials; the foreign side is started with `runas`, which
prompts interactively and keeps the password out of this process.

### Exact privileged setup required to close this phase

Run in an **elevated** PowerShell (Administrator enabled):

```powershell
# Dedicated foreign principal, deliberately NOT an administrator.
net user guardbound-foreign "" /add /comment:"Phase 122 foreign IPC principal"
net localgroup Users guardbound-foreign /add

# Optional dedicated service principal.
net user guardbound-svc "" /add /comment:"Phase 122 service principal"
```

Then capture both sides (server first, then foreign, then owner):

```powershell
Start-Process python -ArgumentList 'scripts\verify_cross_identity_ipc.py','--serve-once','--pipe','p122x'

# Foreign: expects error=5 (ERROR_ACCESS_DENIED)
runas /user:guardbound-foreign "cmd /c python scripts\verify_cross_identity_ipc.py --try-connect --pipe p122x > foreign.txt 2>&1"
Get-Content foreign.txt

# Owner: expects error=0
python scripts\verify_cross_identity_ipc.py --try-connect --pipe p122x
```

Phase 122 may only be marked COMPLETE once `foreign.txt` shows `error=5` **and** the
owner run shows `error=0` against the same pipe instance.

Removing the accounts afterwards (`net user guardbound-foreign /delete`) is left to
the operator; I did not create or modify any account.

---

## 8. Regression results

### Focused IPC and security suites

```
phase115 + phase117 + phase118
phase109 + phase111 + phase107 + phase105
98 passed
```

### Full suite

```
4 failed, 2247 passed, 3 skipped, 12 warnings   (207 s)
```

Compared with the Phase 121 baseline `4 failed, 2247 passed, 3 skipped`:
**identical**. Total collected stays 2254 — no test was added, removed, skipped or
weakened. The harness is deliberately **not** a pytest test: a skipped test would
imply coverage that does not exist.

### Four known environment failures, run individually

All four reproduce, unchanged:

- `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` — FAILED
- `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` — FAILED
- `test_phase8_architecture.py::…::test_default_config_valid` — FAILED
- `test_phase8_architecture.py::…::test_attacker_present` — FAILED

No new failure was classified as environmental.

---

## 9. Frozen-artifact integrity

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**.

---

## 10. What remains

1. **Cross-identity denial: NOT VERIFIED.** Needs an elevated session to create a
   dedicated non-admin account, then a `runas` connect attempt that must return
   Win32 **5**. Exact commands in §7.
2. Dedicated Windows **service** identity (running the pipe server as a service
   account) remains unverified for the same reason.
3. The `AuthzAccessCheck` binding is unresolved (error 87). It is supplementary and
   must not be substituted for the connection test.

Everything else in the Phase 117–121 IPC boundary is unchanged and passing.

---

## 11. Files changed

- `scripts/verify_cross_identity_ipc.py` — new operator harness (probe / serve-once /
  try-connect); no credential handling.
- `docs/audit/PHASE_122_IMPLEMENTATION_REPORT.md` — this report.
