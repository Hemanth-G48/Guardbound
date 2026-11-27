# Phase 125 — Operator Handoff: Cross-Identity IPC DACL Proof

**Security proof status: NOT COMPLETE.**

Nothing in this document, and nothing in Phase 125, proves that the Guardbound pipe
DACL denies a foreign Windows identity. Conditions B and C have **never executed**
in this repository's history: every environment available so far has lacked a
genuine second non-admin logon. Phase 124 is NOT COMPLETE and neither is this proof.

What Phase 125 provides is a deterministic, auditable **procedure** plus a
machine-readable **evidence format** that cannot report an expected value as an
observed one. An authorised operator must execute the procedure below and produce
the observed sequence `0 / 5 / 0`. Until then the property remains unproven.

**Do not mark Phase 124 or the cross-identity proof complete on the basis of this
document.** It is a preparation artifact.

---

## 0. What is being proven, and why three conditions

The claim under test:

> *A genuine, distinct, non-administrative Windows principal is denied a connection
> to the production Guardbound named pipe, and that denial is caused by the pipe
> DACL rather than by a blanket refusal of the principal.*

A single `ERROR_ACCESS_DENIED` (5) cannot establish this. Phase 123 measured exactly
that trap: the `ANONYMOUS LOGON` token (`S-1-5-7`) returns 5 **even against a DACL
that explicitly grants it full control**, including `D:(A;;FA;;;WD)` (Everyone,
full). The denial is a property of the principal, not of the ACE set, so it is
worthless as DACL evidence. That warning is preserved verbatim in
`scripts/verify_cross_identity_ipc.py`.

Hence three conditions, all required:

| # | Identity | DACL | Required Win32 result | What it establishes |
|---|---|---|---|---|
| **A** | pipe owner | production | `0` (connect succeeds) | the pipe and DACL work at all |
| **B** | foreign non-admin | production | `5` (access denied) | the foreign principal is refused |
| **C** | foreign non-admin | **TEST-ONLY** DACL granting *that exact SID* | `0` (connect succeeds) | the refusal in B is caused by the ACE set, not the principal |

C is the causality control. Without C, a `5` in B is not attributable to the DACL.
C uses a TEST-ONLY DACL and must never be confused with production configuration,
which is why the evidence format labels the DACL class per condition and rejects
condition C recorded as `production`.

The required sequence is **`0 / 5 / 0`**, in that order.

---

## 1. Required environment and operator privileges

| Requirement | Detail |
|---|---|
| OS | Windows 10/11 or Windows Server, x64 |
| Python | 3.10+ on `PATH` as `python` (3.13 measured here) |
| Shell | **Elevated** Windows PowerShell for §2 only |
| Rights to create a local account | Administrator, used **once**, in §2 |
| Full path to the repo | No spaces are assumed anywhere below; quote if yours has any |
| Validation | `python -c "import sys; print(sys.version)"` |

Two distinct Windows identities are involved and they must not be the same SID:

- **Owner** — the account that runs the pipe server and Condition A.
- **Foreign** — the dedicated non-admin account created in §2 for B and C.

This agent cannot supply either. It has no elevation (Administrators is deny-only,
medium integrity) and must never receive, request or store a password.

### Verified per-run, not assumed

Before every condition the operator records:

```powershell
$env:KMP_DUPLICATE_LIB_OK = "TRUE"    # this machine loads two OpenMP runtimes
whoami /user        # SID of the identity running the command
whoami /groups      # must NOT contain "Mandatory Label\High Mandatory Level"
```

A run whose `whoami /user` SID matches the owner SID is **same-identity** and is
not evidence for B or C. The evidence validator rejects this case explicitly.

---

## 2. Account setup (elevated, one time)

**The password is entered interactively and never appears in a script, a command
line, a log, a report, or this agent's context.** `net user <name> *` prompts on
the console; the `*` is what keeps it off the command line and out of history.

```powershell
# Elevated PowerShell. Choose your own password at the prompts.
# It is typed twice, is not echoed, and is not recorded anywhere.
net user guardbound-foreign * /add /comment:"Guardbound Phase 125 foreign IPC principal"

# Non-admin by construction: add to Users ONLY. Never to Administrators.
net localgroup Users guardbound-foreign /add
```

### Mandatory verification (read-only, supported API)

```powershell
.\scripts\verify_foreign_account.ps1 -Name guardbound-foreign -Out C:\p125\account.json
```

Exit codes: `0` = verified non-admin and enabled; `3` = the account is an
administrator or is disabled (a **stop condition**); `2` = the account is missing
or could not be inspected.

This script is read-only and uses `Get-LocalUser` / `Get-LocalGroupMember` from the
supported LocalAccounts module. It deliberately does **not** use the deprecated
`wmic useraccount` nor parse the localised text of `net user`, both of which break
across Windows versions and display languages. It emits:

```json
{
  "name": "MACHINE\\guardbound-foreign",
  "sid": "S-1-5-21-...-1001",
  "is_admin": false,
  "groups": ["Users"],
  "source": "Get-LocalUser + Get-LocalGroupMember (LocalAccounts module)",
  "enabled": true,
  "verified_utc": "2026-01-01T00:00:00Z"
}
```

Record the SID. It is needed verbatim for Condition C and it must be a real
`S-1-5-21-...` local account SID.

### Stop conditions — do not continue

Stop and report **NOT EXECUTED** if any of these hold:

- `verify_foreign_account.ps1` exits `3` (administrator or disabled).
- The SID is a well-known SID (`S-1-5-7` anonymous, `S-1-5-18` SYSTEM,
  `S-1-5-19`, `S-1-5-20`) rather than `S-1-5-21-...`.
- You cannot log on as the account (wrong password, logon right denied, policy
  restriction).
- The account SID equals the pipe owner's SID.

**Do not** substitute the anonymous token, an existing user's credentials, a
service account, or an elevated token for the foreign identity. Each is either the
Phase 123 confound or a different claim than the one under test.

---

## 3. Credential handling (non-negotiable)

The foreign-side process must be started by a Windows-supported logon mechanism
that prompts **outside** this repository and outside the agent's process:

```powershell
runas /user:guardbound-foreign "cmd /c <command>"
```

`runas` prompts for the password in its own console. The password is:

- never passed to `cross_identity_client.py` (it has no credential argument and
  no `getpass` import — pinned by a test),
- never written to the evidence fragments, the JSON package, or any log,
- never typed into this agent's conversation.

If `runas` cannot establish the identity, **stop**. Do not work around it.

---

## 4. Exact execution order

Run each condition as an isolated three-step sequence: **start server → wait for
readiness → connect**. Never reuse a pipe name, never run two conditions against
one server, and never use a sleep in place of the readiness marker.

`$sid` below is the SID recorded in §2. `$out` is your evidence directory.

```powershell
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
$out  = "C:\p125\evidence"
$sid  = "S-1-5-21-XXXXXXXXXX-XXXXXXXXXX-XXXXXXXXXX-1001"   # from §2
New-Item -ItemType Directory -Force -Path "$out\fragments" | Out-Null

# Readiness waits are bounded so a failed server start cannot hang the operator.
function Wait-Ready([string]$Path, [int]$Seconds = 60) {
    $end = (Get-Date).AddSeconds($Seconds)
    while (-not (Test-Path $Path) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 100 }
    if (-not (Test-Path $Path)) {
        throw "server did not become ready within $Seconds s; stop and record the condition as NOT EXECUTED"
    }
}
```

### Condition A — owner vs production DACL (expected `0`)

```powershell
$srv = Start-Process python -ArgumentList `
    'scripts\verify_cross_identity_ipc.py','--serve-once','--pipe','p125a','--condition','A','--connect-timeout-s','60','--ready-file',"$out\a_ready.json",'--out',"$out\fragments\a_server.json" `
    -PassThru -RedirectStandardOutput "$out\a_server.log" -RedirectStandardError "$out\a_server.err"

# Wait for readiness — NOT a fixed sleep.
Wait-Ready "$out\a_ready.json" 60

python scripts\cross_identity_client.py --pipe p125a --condition A --out "$out\fragments\a_client.json"
"client_exit=$LASTEXITCODE"
$srv.WaitForExit()
# NOTE: with -RedirectStandardOutput, PowerShell 5.1 reports $srv.ExitCode as
# empty even after WaitForExit (measured). The fragment the server wrote is the
# authoritative record, and it is what `assemble` consumes:
Get-Content "$out\fragments\a_server.json"
Get-Content "$out\a_server.log"
```

`Start-Process` takes the arguments as an array; keep each `-ArgumentList` item on
one logical line as above. A backtick inside the array is a continuation, so do not
split a single argument (such as a path) across lines.

**Server result is taken from the fragment, not from `$srv.ExitCode`.** Measured on
this machine: with `-RedirectStandardOutput`, `$srv.ExitCode` prints empty even
though the process exited, while the fragment's `exit_code` is correct. The
fragment is what `assemble` consumes, so it is the authoritative record.

### Condition B — foreign vs production DACL (expected `5`)

```powershell
$srv = Start-Process python -ArgumentList `
    'scripts\verify_cross_identity_ipc.py','--serve-once','--pipe','p125b','--condition','B','--connect-timeout-s','120','--ready-file',"$out\b_ready.json",'--out',"$out\fragments\b_server.json" `
    -PassThru -RedirectStandardOutput "$out\b_server.log" -RedirectStandardError "$out\b_server.err"

Wait-Ready "$out\b_ready.json" 60

# Foreign identity. runas prompts for the password itself.
runas /user:guardbound-foreign "cmd /c python D:\hemanth\Guardbound\scripts\cross_identity_client.py --pipe p125b --condition B --out C:\p125\evidence\fragments\b_client.json > C:\p125\evidence\b_client.log 2>&1"

# Bounded wait for the client fragment. If it never appears the condition is
# NOT EXECUTED — do not proceed to assemble it as a result.
$deadline = (Get-Date).AddSeconds(180)
while (-not (Test-Path "$out\fragments\b_client.json") -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 200 }
if (-not (Test-Path "$out\fragments\b_client.json")) { "B CLIENT FRAGMENT MISSING -> condition B is NOT EXECUTED" }
$srv.WaitForExit()
Get-Content "$out\fragments\b_client.json" -ErrorAction SilentlyContinue
Get-Content "$out\fragments\b_server.json"
```

The server's bounded wait is what makes this deterministic: a client that can never
connect produces `outcome=timeout` (`connect_error=1460`) and a recorded result
instead of a hung process. A timed-out server is itself informative — if the client
also failed to run, the condition is **NOT EXECUTED**, not a denial.

Use absolute paths inside the `runas` command string. Its quoting is `cmd /c`
parsing, so relative paths resolve against an unpredictable working directory.

### Condition C — foreign vs TEST-ONLY grant DACL (expected `0`)

```powershell
$srv = Start-Process python -ArgumentList `
    'scripts\verify_cross_identity_ipc.py','--serve-once','--pipe','p125c','--grant-sid',$sid,'--condition','C','--connect-timeout-s','120','--ready-file',"$out\c_ready.json",'--out',"$out\fragments\c_server.json" `
    -PassThru -RedirectStandardOutput "$out\c_server.log" -RedirectStandardError "$out\c_server.err"

Wait-Ready "$out\c_ready.json" 60

runas /user:guardbound-foreign "cmd /c python D:\hemanth\Guardbound\scripts\cross_identity_client.py --pipe p125c --condition C --out C:\p125\evidence\fragments\c_client.json > C:\p125\evidence\c_client.log 2>&1"

# Bounded wait for the client fragment. Missing -> NOT EXECUTED, not a result.
$deadline = (Get-Date).AddSeconds(180)
while (-not (Test-Path "$out\fragments\c_client.json") -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 200 }
if (-not (Test-Path "$out\fragments\c_client.json")) { "C CLIENT FRAGMENT MISSING -> condition C is NOT EXECUTED" }
$srv.WaitForExit()
Get-Content "$out\fragments\c_client.json" -ErrorAction SilentlyContinue
Get-Content "$out\fragments\c_server.json"
```

`--grant-sid` builds the **TEST-ONLY** DACL
`D:(A;;FA;;;SY)(A;;FA;;;{sid})` and the server prints `[TEST-ONLY grant <sid>]`.
That label is how a reviewer distinguishes C from production runs. This DACL is a
measurement instrument only; it is never a service configuration and the production
DACL in `src/guardbound/trust/ipc.py` is unchanged.

---

## 5. Evidence packaging and review

```powershell
python scripts\cross_identity_evidence.py assemble `
    --fragments "$out\fragments" `
    --foreign-account "C:\p125\account.json" `
    --client-script scripts\cross_identity_client.py `
    --out "$out\evidence.json"

python scripts\cross_identity_evidence.py verify --file "$out\evidence.json"
```

`verify` exit codes: `0` PASS · `2` INCOMPLETE · `3` INVALID or CONFOUNDED ·
`4` FAIL (all conditions observed, a Win32 error disagreed).

It prints a table distinguishing the observed value from the required value:

```
| # | Role | DACL | Status | Observed Win32 | Required | Outcome |
| A | owner | production | observed | 0 | 0 | MATCH |
| B | foreign | production | observed | 5 | 5 | MATCH |
| C | foreign | test_only_grant | observed | 0 | 0 | MATCH |
verdict: **PASS**
observed sequence: `0 / 5 / 0`
required sequence: `0 / 5 / 0`
```

### What each record contains

Per condition: condition id, `status`, `executed`, timestamp; pipe name; server
result (exit code, captured output, `accepted_connection`, live kernel DACL,
`ready_utc`, `finished_utc`); client result (exit code, captured output, actual
Win32 error, client script digest); principal name and SID; owner SID; account
group/privilege verification; and the DACL class (`production` vs
`test_only_grant`).

### What the format refuses to do

- **No field exists for an expected value.** Expectations live only in
  `CONDITION_SPECS` in code. A record containing `expected_win32_error` is
  rejected as invalid rather than ignored.
- **`not_executed` may carry no observation at all.** Populating `pipe_name`,
  `win32_error`, `accepted_connection`, `accepted` account data or a DACL on a
  non-executed condition is a validation error. A missing result can never be
  back-filled.
- **Only one path reaches PASS:** all three conditions `observed`, valid, each
  matching its required error, with distinct pipe names, a shared foreign
  principal and a shared client digest.
- **Confounds are labelled, not laundered:** anonymous/SYSTEM/service SIDs,
  foreign SID equal to owner SID, `is_admin: true`, a client that does not attest
  its own membership, a client digest differing from the repository copy, or a
  missing server/client half all force `invalid_confounded`.
- **Ordering is enforced.** A client timestamp before `ready_utc` is rejected —
  otherwise `ERROR_FILE_NOT_FOUND` (2) from a not-yet-created pipe could be
  mistaken for a denial. (The Phase 117 suite reproduces exactly this race under
  load because it uses a fixed sleep.)
- **A record that fails validation cannot claim `observed`.** The assembler
  downgrades it, so an incomplete capture is visible rather than plausible.

### Review procedure

1. `verify` must report `PASS` with sequence `0 / 5 / 0`. Anything else is not a
   proof; report the verdict verbatim.
2. Read each `live_kernel_dacl`: A and B must be exactly `SY` + owner; C must be
   `SY` + the foreign SID. Any `WD` / `BU` / `AU` / `S-1-1-0` is invalid.
3. Confirm the three `pipe_name` values differ.
4. Confirm B and C share `principal_sid`, `principal_name` and
   `client.script_sha256`.
5. Confirm the foreign SID is a real `S-1-5-21-...` account and matches
   `account.json`.
6. Confirm each client's `is_administrator` is `false`.

---

## 6. Expected versus observed

| Condition | Expected | Observed (fill in) | Verdict |
|---|---|---|---|
| A | `0` | | |
| B | `5` | | |
| C | `0` | | |
| Sequence | `0 / 5 / 0` | | |

**Leave unexecuted rows blank. Do not write the expected value into the observed
column.** That substitution is precisely the failure this format exists to prevent.

Current state of this repository — recorded honestly:

| Condition | Status |
|---|---|
| A | observed in earlier phases against the live kernel object (`0`); re-run by the operator as step 1 |
| B | **NOT EXECUTED** — no genuine second non-admin logon available |
| C | **NOT EXECUTED** — same reason |

The cross-identity proof is therefore **NOT COMPLETE**.

---

## 7. Cleanup

```powershell
# Elevated. Removes the dedicated principal created in §2.
net user guardbound-foreign /delete
Remove-Item -Recurse -Force C:\p125
```

Cleanup is the operator's action. This agent created no account and must not delete
one. Retain `evidence.json` and the raw logs if the result is to be archived; they
contain no secrets.

---

## 8. Final checklist

Tick every box before claiming the proof. Any unticked box means **NOT COMPLETE**.

- [ ] Dedicated account created with an interactive password; password never in a
      script, argument, log, report or agent context.
- [ ] `verify_foreign_account.ps1` exit `0`; SID is `S-1-5-21-...`.
- [ ] `is_admin` is `false` and Administrators is absent from `groups`.
- [ ] Condition A executed on a fresh pipe — observed `0`.
- [ ] Condition B executed on a fresh pipe — observed `5`.
- [ ] Condition C executed on a fresh pipe with `--grant-sid <that SID>` —
      observed `0`.
- [ ] B and C used the same foreign principal and the same client script.
- [ ] Live kernel DACL captured for all three; C labelled `test_only_grant`.
- [ ] `verify` printed `verdict: PASS` with sequence `0 / 5 / 0`.
- [ ] Production DACL unchanged; `src/guardbound/trust/ipc.py` unmodified.

**Required final state: `0 / 5 / 0`.**

If you cannot establish a genuine non-admin identity, stop at §2, record Conditions
B and C as **NOT EXECUTED**, and leave the proof **NOT COMPLETE**. That is the
correct and expected outcome — a fabricated or substituted result is far worse than
an honest gap.

---

## 9. Files referenced

| File | Role |
|---|---|
| `scripts/verify_cross_identity_ipc.py` | server harness: production / TEST-ONLY DACL, live kernel DACL, bounded wait, readiness marker, evidence fragment |
| `scripts/cross_identity_client.py` | client: self-attests token SID and admin membership, performs the real `CreateFileW`, records the actual Win32 error |
| `scripts/cross_identity_evidence.py` | evidence format, assembler, validator, `verify` CLI |
| `scripts/verify_foreign_account.ps1` | read-only account verification via the LocalAccounts module |
| `tests/test_phase125_cross_identity_evidence.py` | regression tests for evidence integrity, labelling, incomplete runs |
| `src/guardbound/trust/ipc.py` | production DACL source — **unchanged** |
