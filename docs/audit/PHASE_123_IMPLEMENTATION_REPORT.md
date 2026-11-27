# Phase 123 — Execute and Close the Windows Cross-Identity IPC Denial Proof

**Final status: NOT COMPLETE.**

A real `ERROR_ACCESS_DENIED` (5) was observed under a distinct SID, but a
**negative control disproved the attribution**: the same principal is denied even
when the DACL explicitly grants it. The denial is therefore not caused by the pipe
DACL, so the cross-identity property remains unproven. I am not reporting the
apparent `5` as success.

No account was created, no password was requested, used, printed or stored, and no
elevation was attempted. No provider credential, SDK client, network request,
qualification run, smoke test, pilot, attack, benchmark or experiment was involved.
No frozen artifact was modified. Phase 124 was not started.

---

## 1. Harness inspection (Phase 122 tool, unchanged in behaviour)

`scripts/verify_cross_identity_ipc.py` was inspected against the phase checklist:

| Requirement | Result |
|---|---|
| Uses the real named-pipe API | yes — `CreateNamedPipeW` / `CreateFileW` / `ConnectNamedPipe` |
| Reads the DACL from the live kernel handle | yes — `GetSecurityInfo(handle, SE_KERNEL_OBJECT, …)` |
| Does not simulate access denial | yes — no mock, no stubbed error |
| Handles/stores no password | yes — no credential parameter anywhere |
| Does not modify the production DACL | yes — reads `ipc.pipe_security_descriptor_string` |
| Reports the actual Win32 error from `CreateFileW` | yes — returns `ctypes.get_last_error()` |

One mode was added this phase (`--try-connect-anonymous`) strictly for the
experiment in §4. `src/guardbound/trust/ipc.py` was **not** modified.

---

## 2. Actual Windows identity configuration

```
User Name : desktop-pvcrpvt\cslab
SID       : S-1-5-21-3691691326-71277510-3489473018-1002
Integrity : Medium (S-1-16-8192)
Groups    : BUILTIN\Administrators -> deny only
            Local account and member of Administrators -> deny only
Privileges: SeChangeNotifyPrivilege only
```

Elevation: **unavailable**. `net user guardbound-foreign` and
`net user guardbound-svc` both return "user name could not be found", so no
dedicated test principal exists and none could be created without an enabled
Administrator token.

| Role | SID | Used |
|---|---|---|
| Pipe owner / authorized client | `S-1-5-21-…-1002` | yes |
| Foreign principal | `S-1-5-7` (`ANONYMOUS LOGON`) | yes, via thread-token impersonation |
| Dedicated local non-admin account | — | **none available** |

---

## 3. Server, DACL, and the two connection attempts

Server created in its own process with exactly the production DACL; both clients
were separate processes against the **same** pipe `p123-xident-proof`:

```
server               : serving pipe 'p123-xident-proof'
                       dacl=D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
server               : client_connected=True connect_error=0
foreign_exit         : 5
foreign              : foreign_sid=S-1-5-7
foreign              : error=5
authorized_exit      : 0
authorized           : error=0
```

Live DACL on the kernel object: **two ACEs only**, `LocalSystem` and the owning
user. No `Everyone` (`S-1-1-0`), no `Users` (`S-1-5-32-545`), no
`Authenticated Users` (`S-1-5-11`).

The server accepted exactly one connection — the authorized one — so the foreign
attempt never reached the server and no HMAC or schema check was involved in its
rejection.

---

## 4. Negative control — why the `5` above is NOT evidence

If the denial came from the DACL, then a DACL that grants the foreign SID must
*allow* it. That was tested directly:

```
live_dacl[prod    ] : D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
live_dacl[grant   ] : D:(A;;FA;;;SY)(A;;FA;;;AN)                 # grants S-1-5-7
live_dacl[every   ] : D:(A;;FA;;;WD)                             # Everyone, full
live_dacl[nulldacl] : D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;…-1002)(A;;FR;;;WD)(A;;FR;;;AN)

owner_vs_prod    : 0
owner_vs_grant   : 5      # owner *not* granted here -> denied
owner_vs_every   : 0
owner_vs_null    : 0

anon_vs_prod     : 5      # not granted
anon_vs_grant    : 5      # GRANTED, still denied  <-- confound
anon_vs_every    : 5      # Everyone full access, still denied  <-- confound
anon_vs_null     : 5      # default DACL grants AN FILE_READ, still denied
```

`AN` is `ANONYMOUS LOGON`. The live DACLs confirm the pipes really received the
ACEs I intended, so this is not a DACL-application bug.

**Conclusion:** the `ANONYMOUS LOGON` token is denied by this pipe regardless of
its ACE set. The `error=5` in §3 is therefore explained by the principal, not by
the DACL. Presenting it as a DACL proof would be false.

### What the control *does* establish

`owner_vs_prod = 0` while `owner_vs_grant = 5` shows the kernel does enforce the
ACE set: the same principal is allowed when granted and denied when omitted. That
is genuine kernel-boundary DACL enforcement — but it is **same-identity**, which is
exactly what Phase 122 already had. It does not satisfy the cross-identity
requirement.

I have recorded this confound in the harness docstring and in
`cmd_try_connect_anonymous` so a later phase cannot mistake `error=5` there for
proof.

---

## 5. Required results vs. observed

| Principal | Required | Observed | Verdict |
|---|---|---|---|
| Distinct non-admin SID (`S-1-5-7`) | 5 | 5 | **not attributable to the DACL** |
| Authorized SID (`…-1002`) | 0 | 0 | verified |
| DACL causality control | must differ from 5 | 5 | **failed** |

Denial at the kernel boundary is verified only for the *authorized* principal's
inverse case (§4), not for a foreign principal.

---

## 6. Existing IPC controls preserved

Kernel-enforced pipe DACL; DPAPI-protected client secret; client-file DACL; HMAC
request authentication; strict operation schemas; payload limits; replay rejection;
fixed service allowlist; service-side authorization consumption; lock-guarded
listener ownership; idle shutdown; `ERROR_PIPE_BUSY` handling; exactly-once handle
closure. `ipc.py` unchanged. No unrestricted operation, command execution or
generic deserialization added.

---

## 7. Regression results

### IPC + focused security suites

```
phase115 + phase117 + phase118 + phase105/107/109/111 + phase45/47
147 passed
```

### Full suite

```
4 failed, 2247 passed, 3 skipped, 12 warnings   (201 s)
```

Identical to the Phase 122 baseline `4 failed, 2247 passed, 3 skipped`;
2254 collected, no test added, removed, skipped or weakened.

### Four known environment failures, run individually

All four reproduce unchanged:

- `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` — FAILED
- `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` — FAILED
- `test_phase8_architecture.py::…::test_default_config_valid` — FAILED
- `test_phase8_architecture.py::…::test_attacker_present` — FAILED

No new failure was classified as environmental.

---

## 8. Frozen-artifact integrity

| Artifact | SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**.

---

## 9. Exact missing capability

To close this phase, an operator with an **elevated** shell must:

1. Create a dedicated non-admin principal (interactive password, never on the
   command line):

   ```powershell
   net user guardbound-foreign * /add
   net localgroup Users guardbound-foreign /add
   ```

2. Start the server with the production DACL:

   ```powershell
   python scripts\verify_cross_identity_ipc.py --serve-once --pipe p123x
   ```

3. Run the **authorized** attempt (expects `error=0`):

   ```powershell
   python scripts\verify_cross_identity_ipc.py --try-connect --pipe p123x
   ```

4. Run the **foreign** attempt under that account (expects `error=5`):

   ```powershell
   runas /user:guardbound-foreign "cmd /c python scripts\verify_cross_identity_ipc.py --try-connect --pipe p123x > foreign.txt 2>&1"
   type foreign.txt
   ```

5. **Mandatory causality control.** Repeat step 4 against a pipe whose DACL grants
   that account's SID. The attempt must then return `error=0`. Without this step the
   result is not attributable to the DACL — that is precisely what failed here.

Phase 123 can only be marked COMPLETE when steps 3–5 give `0`, `5`, `0`
respectively.

Remaining limitation carried forward: the dedicated Windows *service* identity is
likewise unverified for the same reason.

---

## 10. Files changed

- `scripts/verify_cross_identity_ipc.py` — added `--try-connect-anonymous` plus
  explicit confound warnings and the three-condition proof rule.
- `docs/audit/PHASE_123_IMPLEMENTATION_REPORT.md` — this report.
