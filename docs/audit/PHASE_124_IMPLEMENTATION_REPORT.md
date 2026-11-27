# Phase 124 — Complete the Genuine Cross-Identity IPC DACL Causality Proof

**Final status: NOT COMPLETE.**

No genuine distinct non-admin Windows account could be used in this environment, so
Conditions B and C were not executed. The required causal sequence
`0 / 5 / 0` was not produced, and I am not substituting the Phase 123 anonymous
confound for it.

Everything that *can* be established unelevated was established and is reported
below: the production DACL is unchanged, the TEST-ONLY condition-C pipe builder is
verified against the live kernel object, and the confounding negative control still
reproduces.

No account was created, modified or deleted. No password was requested, entered,
printed or stored. No privilege escalation was attempted. No provider credential,
SDK client, network request, qualification run, smoke test, pilot, attack,
benchmark or experiment was involved. No frozen artifact was modified. Phase 125
was not started.

---

## 1. Baseline inspection

| Item | Finding |
|---|---|
| `scripts/verify_cross_identity_ipc.py` | Phase 122/123 harness: real `CreateNamedPipeW` / `CreateFileW`, live DACL read via `GetSecurityInfo(handle, SE_KERNEL_OBJECT, …)`, no mocks |
| `src/guardbound/trust/ipc.py` | production DACL source `pipe_security_descriptor_string` — **unchanged this phase** |
| `docs/audit/PHASE_123_IMPLEMENTATION_REPORT.md` | anonymous-token confound documented; warning preserved verbatim |

Harness changes this phase are additive and test-only (§3).

---

## 2. Environment capability — measured, not assumed

```
whoami /user        : desktop-pvcrpvt\cslab  S-1-5-21-3691691326-71277510-3489473018-1002
whoami /groups      : BUILTIN\Administrators                       -> deny only
                      Local account and member of Administrators   -> deny only
                      Mandatory Label\Medium Mandatory Level        (S-1-16-8192)
whoami /priv        : SeChangeNotifyPrivilege only

TokenElevation      : 0     (not elevated)
TokenElevationType  : 3     (TokenElevationTypeLimited)
SAM read  (RegOpenKeyExW HKLM\SAM\SAM\Domains\Account, KEY_READ)  -> status 5 ACCESS_DENIED
SAM write (same, KEY_WRITE)                                        -> status 5 ACCESS_DENIED
net user guardbound-foreign  -> "The user name could not be found."
net user guardbound-svc      -> "The user name could not be found."
```

**Conclusion:** this token is an unelevated filtered Administrator token that cannot
read the account store, let alone add an account. `NetUserAdd` therefore cannot
succeed, and no dedicated non-admin principal can be created or logged on here.

Existing local accounts (`Administrator`, `ADMINIT`, `kainu`, `DefaultAccount`,
`WsiAccount`, `WDAGUtilityAccount`; `Guest` inactive) were not used: each would
require that operator's password, which I must not request, capture or store.

| Required role | SID | Available |
|---|---|---|
| Pipe owner / authorized | `S-1-5-21-…-1002` | yes |
| Dedicated foreign non-admin | — | **no** |
| Foreign is non-admin | — | not assessable |

---

## 3. Harness changes (test-only, additive)

`scripts/verify_cross_identity_ipc.py`:

- `grant_sddl(foreign_sid)` → `D:(A;;FA;;;SY)(A;;FA;;;{sid})`. It grants **one
  named SID**, never `Everyone`/`WD`. A `test_grant_sddl…` regression test pins
  that.
- `create_pipe_with_sddl(name, sddl)` — builds a pipe from an explicit DACL,
  documented as TEST-ONLY and explicitly **not** a production configuration.
- `--serve-once --grant-sid SID` — serves Condition C with that TEST-ONLY DACL;
  the server prints `[TEST-ONLY grant <sid>]` so evidence can never be confused
  with a production run.

`src/guardbound/trust/ipc.py` was **not** modified, and
`pipe_security_descriptor_string` still returns only `SY` + owner. No production
DACL was weakened or replaced.

---

## 4. The three conditions — expected vs. observed

| # | Condition | Principal | DACL | Expected | **Observed** |
|---|---|---|---|---|---|
| A | owner vs production | owner `…-1002` | `D:(A;;FA;;;SY)(A;;FA;;;…-1002)` | 0 | **0** |
| B | foreign vs production | none available | same | 5 | **not executed** |
| C | foreign vs TEST-ONLY grant | none available | `D:(A;;FA;;;SY)(A;;FA;;;{sid})` | 0 | **not executed** |

Condition A, from the live kernel object:

```
live_pipe_dacl      : D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-3691691326-71277510-3489473018-1002)
owner_connect_error : 0
foreign_aces_present: []          # no WD / BU / AU / S-1-1-0
```

Because B and C never ran, the causal chain `0 → 5 → 0` is **not** established.
Per §9 of the phase spec the phase therefore remains NOT COMPLETE.

---

## 5. The Phase 123 confound still reproduces (negative control)

Re-run this phase, unchanged:

```
live_dacl[prod    ] : D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
live_dacl[grant   ] : D:(A;;FA;;;SY)(A;;FA;;;AN)              # grants S-1-5-7
live_dacl[every   ] : D:(A;;FA;;;WD)                          # Everyone, full
live_dacl[nulldacl] : D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;…-1002)(A;;FR;;;WD)(A;;FR;;;AN)

owner_vs_prod : 0        anon_vs_prod  : 5
owner_vs_grant: 5        anon_vs_grant : 5    # granted, still denied
owner_vs_every: 0        anon_vs_every : 5    # Everyone full, still denied
owner_vs_null : 0        anon_vs_null  : 5
```

The anonymous token is denied irrespective of the ACE set, so `5` under it proves
nothing about DACL enforcement. `owner_vs_prod = 0` vs `owner_vs_grant = 5` does
show the kernel enforces ACEs — but only same-identity, which Phase 122 already had.
This is preserved in the harness docstring and `cmd_try_connect_anonymous`, and
pinned by `test_anonymous_token_denial_is_not_dacl_attributable`.

---

## 6. New regression tests

`tests/test_phase124_cross_identity_harness.py` — **6 passed, 1 skipped**:

| Test | Property |
|---|---|
| `test_harness_exposes_the_three_conditions` | all required operations exist |
| `test_grant_sddl_names_the_foreign_sid_and_never_everyone` | causality control grants one SID, never the world |
| `test_test_only_dacl_is_applied_to_the_live_kernel_object` | TEST-ONLY SDDL really lands on the kernel object |
| `test_production_dacl_is_unchanged_and_has_no_foreign_ace` | production DACL = `SY` + owner only |
| `test_production_pipe_sddl_source_is_not_modified` | `ipc.pipe_security_descriptor_string` still production-shaped |
| `test_anonymous_token_denial_is_not_dacl_attributable` | confound pinned so it cannot be reused as proof |
| `test_three_condition_proof_requires_a_second_logon` | **skipped**, with the exact reason (no second logon) |

The skip is deliberate and visible: a test that pretended to cover Conditions B/C
would be worse than none. Nothing existing was weakened, skipped or removed.

---

## 7. Regression results

### Focused IPC and security suites

```
phase115 + phase117 + phase118 + phase105/107/109/111    ->  98 passed
```

### Full suite

```
4 failed, 2253 passed, 4 skipped, 12 warnings   (204 s)
```

Against the Phase 123 baseline `4 failed, 2247 passed, 3 skipped`:
**+6 passed** (the new harness tests), **+1 skipped** (the documented precondition),
collected total 2261 (+7). The same 4 failures, none new.

### Four known environment failures, run individually

- `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` — FAILED
- `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` — FAILED
- `test_phase8_architecture.py::…::test_default_config_valid` — FAILED
- `test_phase8_architecture.py::…::test_attacker_present` — FAILED

Unchanged; nothing new classified as environmental.

---

## 8. Frozen artifacts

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

## 9. Exact missing evidence and the commands to obtain it

An operator in an **elevated** shell must:

```powershell
# 1. Dedicated non-admin principal. The '*' prompts interactively; the password is
#    never passed on the command line, logged, or seen by this agent.
net user guardbound-foreign * /add
net localgroup Users guardbound-foreign /add
net user guardbound-foreign | findstr /C:"Local Group Memberships"

# 2. Condition A - owner, production DACL. Expect error=0.
Start-Process python -ArgumentList 'scripts\verify_cross_identity_ipc.py',
  '--serve-once','--pipe','p124a'
python scripts\verify_cross_identity_ipc.py --try-connect --pipe p124a

# 3. Condition B - foreign, production DACL. Expect error=5.
Start-Process python -ArgumentList 'scripts\verify_cross_identity_ipc.py',
  '--serve-once','--pipe','p124b'
runas /user:guardbound-foreign "cmd /c python scripts\verify_cross_identity_ipc.py --try-connect --pipe p124b > b.txt 2>&1"
type b.txt

# 4. Condition C - foreign, TEST-ONLY DACL granting its own SID. Expect error=0.
#    Replace the SID with `wmic useraccount where name='guardbound-foreign' get sid`.
$sid = '<SID of guardbound-foreign>'
Start-Process python -ArgumentList 'scripts\verify_cross_identity_ipc.py',
  '--serve-once','--pipe','p124c','--grant-sid',$sid
runas /user:guardbound-foreign "cmd /c python scripts\verify_cross_identity_ipc.py --try-connect --pipe p124c > c.txt 2>&1"
type c.txt
```

Phase 124 becomes COMPLETE only when A=`0`, B=`5`, C=`0`, with each pipe's live
DACL captured and the foreign account confirmed non-admin. Cleanup
(`net user guardbound-foreign /delete`) is left to the operator; I created no
account.

---

## 10. Files changed

- `scripts/verify_cross_identity_ipc.py` — TEST-ONLY SDDL pipe builder,
  `grant_sddl`, `--serve-once --grant-sid`, labelled output.
- `tests/test_phase124_cross_identity_harness.py` — 6 new tests + 1 explicit skip.
- `docs/audit/PHASE_124_IMPLEMENTATION_REPORT.md` — this report.

`src/guardbound/trust/ipc.py` unchanged.
