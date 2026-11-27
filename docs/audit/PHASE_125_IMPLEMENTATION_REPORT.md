# Phase 125 — Prepare the Operator-Run Cross-Identity IPC Proof

**Final status: COMPLETE as an operator-handoff preparation phase.
The security proof itself remains NOT COMPLETE.**

Phase 124 is NOT COMPLETE and stays that way. No genuine second non-admin logon
exists in this environment, so Conditions B and C were **not executed** and the
required sequence `0 / 5 / 0` was not produced. This phase improves the
**procedure and the evidence capture**; it does not claim the proof.

No account was created, modified or deleted. No password was requested, entered,
printed or stored. No privilege escalation was attempted. No provider credential,
SDK client, network request, qualification run, smoke test, pilot, attack,
benchmark or experiment was involved. No frozen artifact or historical
qualification record was modified. Phase 126 was not started.

---

## 1. Baseline inspection

| Item | Finding |
|---|---|
| `scripts/verify_cross_identity_ipc.py` | real `CreateNamedPipeW` / `CreateFileW`; live DACL via `GetSecurityInfo(handle, SE_KERNEL_OBJECT, …)`; no mocks |
| `tests/test_phase124_cross_identity_harness.py` | 6 passed, 1 documented skip — unchanged |
| `docs/audit/PHASE_124_IMPLEMENTATION_REPORT.md` | B and C not executed; three-condition rule stated |
| `src/guardbound/trust/ipc.py` | **unchanged**; `pipe_security_descriptor_string` still `D:(A;;GA;;;SY)(A;;GA;;;{sid})` |

Preserved verbatim: the Phase 123 anonymous-token confound warning in the module
docstring and in `cmd_try_connect_anonymous`, and the Phase 124 three-condition
requirement. No unavailable account-creation attempt was repeated and anonymous
impersonation was not used as a substitute.

---

## 2. Defects found in the Phase 122-124 procedure (and fixed here)

The Phase 124 guidance was unsafe to execute. Each defect is a real way to record
a wrong result, not a style issue.

| # | Defect | Consequence | Fix |
|---|---|---|---|
| 1 | Server waited in an **unbounded** `ConnectNamedPipe` | Condition B has no client that can connect → the run hangs forever and never records a result | Overlapped handle + `--connect-timeout-s`; timeout is recorded as `outcome=timeout` with `ERROR_TIMEOUT` (1460) |
| 2 | Client was started after a **fixed sleep** | Client can arrive before the pipe exists → `ERROR_FILE_NOT_FOUND` (2), indistinguishable from a denial | `--ready-file` written *after* the pipe exists and *before* the wait; the validator rejects a client timestamp earlier than `ready_utc` |
| 3 | Evidence was **free-form console text** | An expected value can be presented as an observed one; nothing is machine-checkable | Strict JSON record per condition; unknown keys rejected; no field exists for an expectation |
| 4 | Account checked via **`wmic useraccount`** / localised `net user` text | Deprecated and display-language dependent | `verify_foreign_account.ps1` uses `Get-LocalUser` / `Get-LocalGroupMember` (LocalAccounts) |
| 5 | Client identity was **not attested** by the client itself | A run under an administrator, or the wrong account, could be filed as the non-admin run | `cross_identity_client.py` reads `TokenUser` and `CheckTokenMembership(Administrators)` from its own token |
| 6 | No check that the **foreign client binary** was the reviewed one | A modified client could "produce" any error code | Client records its own SHA-256; `assemble --client-script` requires a match |
| 7 | Production vs TEST-ONLY DACL distinguished only by prose | Condition C could be misfiled as production evidence | `dacl_class` is a validated field; C is rejected if recorded as `production` |
| 8 | Same pipe reuse / same-principal drift possible | Results not comparable across conditions | Unique pipe names enforced; B and C must share principal SID, principal name and client digest |
| 9 | Procedure relied on **`$srv.ExitCode`** after `Start-Process -RedirectStandardOutput` | PowerShell 5.1 reports it as **empty** even after `WaitForExit` (measured), so the server result would be silently missing | Server exit code is read from the fragment the server writes, which is what `assemble` consumes; the handoff documents this explicitly |
| 10 | Readiness and client-fragment waits were **unbounded loops** | A failed server start or a `runas` failure hangs the operator indefinitely | `Wait-Ready` throws after a timeout and the client-fragment waits are bounded with an explicit NOT EXECUTED outcome |

Defect 2 is not hypothetical. `tests/test_phase117_trusted_service.py` fails
intermittently **only** when suites run together, with exactly this signature:
`IpcError: the trusted service did not accept the request` because
`CreateFileW` ran before the listener was up (measured: 2 failures in 3 combined
runs, 0 in 5 isolated runs). That is the same class of race the readiness marker
now makes impossible to record.

---

## 3. Harness changes (additive; production DACL untouched)

`scripts/verify_cross_identity_ipc.py`:

- `create_pipe` / `create_pipe_with_sddl` gained `overlapped=False` (opt-in only).
- `_overlapped_connect(handle, timeout_s)` — bounded `ConnectNamedPipe`
  returning `(accepted, last_error, outcome)`. Distinguishes
  `connected` / `timeout` / `error`, and treats `ERROR_PIPE_CONNECTED` (535) as a
  genuine connection.
- `cmd_serve_once(..., timeout_s, ready_file, out, condition)` — emits a
  readiness marker, records the live kernel DACL, `ready_utc`, `finished_utc`,
  captured output and exit code.
- CLI: `--connect-timeout-s`, `--ready-file`, `--out`, `--condition`.
- The **only** DACL used by `--serve-once` without `--grant-sid` is
  `ipc.build_security_descriptor(current_user_sid())` — the production descriptor.
  `pipe_security_descriptor_string` was not modified.

`src/guardbound/trust/ipc.py` was **not modified**, established three ways rather
than by assertion:

- content hash `9e96ebaee54f395ba945042b987ea184e3f0165070f847735a8d92c4ffd55da9`,
  identical to the file inspected at the start of this phase;
- file mtime `2026-11-22T19:50:01`, three days before this session;
- no occurrence of any Phase 125 identifier in the file.

(The file is untracked in git, which is why `git status` shows `??` rather than
nothing. That is a pre-existing repository condition, not a Phase 125 change.)

The descriptor source still reads `D:(A;;GA;;;SY)(A;;GA;;;{sid})`, measured live
as `D:(A;;FA;;;SY)(A;;FA;;;…-1002)` — the kernel's normalisation of `GA` → `FA`.

TEST-ONLY construction stays isolated: `grant_sddl(sid)` produces
`D:(A;;FA;;;SY)(A;;FA;;;{sid})`, grants exactly one named SID, and is reachable
only through `--grant-sid` / `create_pipe_with_sddl`. Every server prints
`[TEST-ONLY grant <sid>]`. **No condition grants Everyone, Users,
Authenticated Users or any other broad principal** — pinned by tests.

---

## 4. New files

| File | Purpose |
|---|---|
| `scripts/cross_identity_evidence.py` | Evidence format, assembler, validator, `verify` CLI |
| `scripts/cross_identity_client.py` | Standalone (stdlib-only) client that self-attests its token SID and admin membership and records the real Win32 error |
| `scripts/verify_foreign_account.ps1` | Read-only account verification via the LocalAccounts module |
| `tests/test_phase125_cross_identity_evidence.py` | 50 regression tests |
| `docs/audit/PHASE_125_OPERATOR_HANDOFF.md` | Operator procedure |

### Evidence schema — `guardbound.cross_identity.evidence/v1`

Per condition: `condition`, `status`, `executed`, `timestamp_utc`, `pipe_name`,
`dacl_class`, `principal_name`, `principal_sid`, `owner_sid`, `account`
(name/sid/is_admin/groups/source), `server` (exit code, captured output,
`accepted_connection`, `live_kernel_dacl`, `ready_utc`, `finished_utc`), `client`
(exit code, captured output, `win32_error`, `script_sha256`), `notes`.

Statuses: `observed` · `not_executed` · `invalid_confounded`.

**How the format prevents expected-from-observed substitution:**

1. There is **no expectation field**. `CONDITION_SPECS` holds the required error
   codes in code; they are reported separately as `required_win32_error` next to
   `observed_win32_error`. Unknown keys are rejected — a record containing
   `expected_win32_error` is invalid, not ignored.
2. `not_executed` **must be empty**: any populated observation field, account
   field or DACL is a validation error. A missing result cannot be back-filled.
3. `observed` requires every observation, a `S-1-5-21-…` foreign SID, `is_admin`
   explicitly `false`, a matching account SID, and a client digest matching the
   repository copy.
4. A record that fails validation **cannot keep `observed`** — `assemble`
   downgrades it to `invalid_confounded` with the reasons, so an incomplete
   capture is visible rather than plausible.
5. `PASS` requires all three `observed`, valid, matching, with distinct pipes, a
   shared foreign principal and a shared client digest. Otherwise the verdict is
   `INCOMPLETE` (anything missing), `CONFOUNDED`, `INVALID` or `FAIL`. The
   `sequence` string prints `NOT EXECUTED` for a missing condition.

Rejected as confounded/invalid: anonymous `S-1-5-7`, SYSTEM/LocalService/
NetworkService, Everyone, Administrators, foreign SID equal to owner SID,
`is_admin: true`, missing admin attestation, digest mismatch, missing
server/client half, pipe mismatch, reused pipe name, client timestamp before
`ready_utc`, broad principal in any DACL, production DACL containing the foreign
SID, TEST-ONLY DACL not containing it.

---

## 5. Condition A — observed result, from the live kernel object

Executed this phase with the final code, one real server and one real client, over
`\\.\pipe\p125a-evidence`:

```
server : serving pipe 'p125a-evidence' [production DACL]
         dacl=D:(A;;FA;;;SY)(A;;FA;;;S-1-5-21-…-1002)
         client_connected=True connect_error=0 outcome=connected
client : principal_name=DESKTOP-PVCRPVT\CSLAB
         principal_sid=S-1-5-21-…-1002
         is_administrator=false
         error=0  error_text=The operation completed successfully.
ordering: ready=22:46:48.218  client=22:46:48.383  finished=22:46:48.385
```

Assembled and verified:

```
| # | Role | DACL | Status | Observed Win32 | Required | Outcome |
| A | owner | production | observed | 0 | 0 | MATCH |
| B | foreign | production | not_executed | NOT EXECUTED | 5 | NOT_EXECUTED |
| C | foreign | test_only_grant | not_executed | NOT EXECUTED | 0 | NOT_EXECUTED |

verdict: **INCOMPLETE**
observed sequence: `0 / NOT EXECUTED / NOT EXECUTED`
required sequence: `0 / 5 / 0`
```

`verify` exits `2` and names both missing conditions. It did **not** report
`PASS`, and B/C carry no fabricated value. The package contains exactly two
schema-level problems, both being the honest absence of B and C. Stored at
`results/phase125_ipc_evidence/`.

### Also measured, and explicitly NOT evidence

- A production-DACL server with no client was run to prove the bounded wait
  terminates: `client_connected=False connect_error=1460 outcome=timeout`. The
  fragments were **deleted**, not filed: they were a transport check, not a
  foreign-identity observation.
- A `--grant-sid` server with no client printed
  `[TEST-ONLY grant S-1-5-21-1-2-3-1001]` and timed out identically. Confirms the
  TEST-ONLY path is labelled and also bounded. Not filed.
- `verify_foreign_account.ps1` against the existing `CSLAB` account returned
  `is_admin: true` and exit `3` — the stop path works. It created nothing.
- `cross_identity_evidence.py template` produced
  `NOT EXECUTED / NOT EXECUTED / NOT EXECUTED` with verdict `INCOMPLETE` on
  `verify`, confirming the empty-state path invents nothing.

### Handoff rehearsal

The §4 Condition A block was executed **verbatim as documented** in the handoff —
including the `Wait-Ready` helper — and produced
`client_exit=0`, `server_fragment_exit_code=0`,
`server_accepted_connection=True`, `ready=22:48:49.351`, `finished=22:48:49.518`,
followed by `assemble` → `verify` reporting `INCOMPLETE` with
`0 / NOT EXECUTED / NOT EXECUTED`. `Wait-Ready` was also confirmed to **throw**
after its timeout rather than hang. The procedure is therefore executable as
written, not merely plausible on paper.

---

## 6. Regression results

### New focused harness tests

```
tests/test_phase125_cross_identity_evidence.py  ->  50 passed
```

Coverage: no expectation field exists; expectation keys rejected; unknown block
keys rejected; default records are `not_executed` and empty; a non-executed
condition cannot claim a Win32 error, a connection, or an account; incomplete
package never yields a sequence or `PASS`; anonymous/SYSTEM and owner-equal SIDs
rejected; `is_admin: true` rejected; missing attestation rejected; tampered client
digest rejected; `invalid_confounded` requires a reason; condition C cannot be
relabelled production and vice versa; TEST-ONLY DACL must grant the foreign SID;
production DACL must not; broad principals rejected; SDDL aliases resolved
(`AN` → `S-1-5-7`); pipe reuse rejected; B/C principal and client-digest
consistency enforced; only `0 / 5 / 0` reaches `PASS`; wrong error fails;
sub-second ordering inversion detected; early client producing error `2` is
caught; complete fragments validate with zero problems; full capture reaches
`PASS` (format capability only — synthetic, asserted as such); fragment
incompleteness and pipe mismatch invalid; harness exposes bounded server and
evidence options; anonymous confound warning preserved; client handles no
credential and attests its own token.

The Phase 124 harness tests are unchanged: `6 passed, 1 skipped` (the skip is the
documented "no second logon" precondition).

### Focused IPC and security suites

```
phase125 + phase124 + phase115 + phase117 + phase118
phase105 + phase107 + phase109 + phase111 + phase45 + phase47
194 passed, 1 skipped   (one run);  195 passed, 1 skipped   (two runs)
```

The single intermittent failure is the pre-existing Phase 117 readiness race:

```
tests/test_phase117_trusted_service.py::test_legacy_endpoints_and_replay_are_rejected
IpcError: the trusted service did not accept the request   (src/guardbound/trust/ipc.py:644)
```

Measured, not assumed: it fails **2 of 3** combined runs and **0 of 5** isolated
runs, and it reproduces **with my phase 125 test file removed entirely**
(2 of 3 runs in that configuration). It is therefore independent of this phase's
changes; it is the same fixed-sleep race described in §2 defect 2. I did not
modify `ipc.py` or that test to mask it, and I am not claiming it as fixed.

### Full suite

```
4 failed, 2303 passed, 4 skipped, 13 warnings   (261 s)
```

Against the Phase 124 baseline `4 failed, 2253 passed, 4 skipped`:

| | Phase 124 | Phase 125 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2253 | 2303 | **+50** |
| skipped | 4 | 4 | 0 |

The +50 is exactly the new Phase 125 tests (`--collect-only` reports
`50 tests collected`). No test was removed, weakened or newly skipped. The same
4 failures, matching the baseline.

### Two pre-existing intermittent failures observed across repeat full runs

Two additional tests fail *sometimes* in full-suite runs and never in isolation.
Both are pre-existing timing tests that reference **no** Phase 125 file. Reported
here because they are not the 4 known failures, and I am not reclassifying either
as environmental without evidence.

| Test | Full-suite behaviour | Isolated behaviour | Root cause (read from the test) |
|---|---|---|---|
| `test_phase117_trusted_service.py::test_legacy_endpoints_and_replay_are_rejected` | failed 1 of 3 full runs; failed **2 of 3** combined IPC-suite runs and 2 of 3 with the Phase 125 test file removed | 0 of 3 isolated runs (whole module 8 passed; the single test 2 of 2) | `time.sleep(0.7)` (lines 104/160/205) instead of a readiness wait; the client can reach `CreateFileW` before the listener binds → `IpcError: the trusted service did not accept the request` |
| `test_phase97_ledger_authorization.py::test_100_trials_two_processes_keep_every_distinct_row` | failed 1 of 2 subsequent full runs | 0 of 4 runs | `multiprocessing` barriers with fixed timeouts (`barrier.wait(timeout=…)`, `queue.get(timeout=5)`) under heavy machine load |

Measured full-suite results across three runs after all Phase 125 changes:

```
run 1: 4 failed, 2303 passed, 4 skipped   (261 s)   <- matches baseline
run 2: 5 failed, 2302 passed, 4 skipped   (178 s)   <- + phase117
run 3: 5 failed, 2302 passed, 4 skipped   (278 s)   <- + phase97
```

Run-to-run, `passed + failed` is constant at **2307** collected-and-run with
`4 skipped`, and the *set* of failures is always the 4 known ones plus at most one
of the two intermittents above. Neither intermittent can be caused by this phase:
`test_phase117` reproduces its failure with the Phase 125 test file **deleted**
(§6 focused suites), and `test_phase97` passes 4 of 4 in isolation. Both should be
fixed under their own phase; I did not touch either test or `ipc.py` to mask them.

### The four known failures, run individually

All four reproduce identically:

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` | **FAILED** — `assert 'empty_cache' in ['measure']` |
| `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | **FAILED** — `assert ['models.atta… checkpoint.'] == []` |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** — `assert None is not None` |

No new failure was classified as environmental.

### One environment defect found and evidenced (not caused by this phase)

Without `PYTHONPATH=src`, subprocess-based tests fail because the editable install
is stale: `site-packages/__editable__.guardbound-0.1.0.pth` points at
`C:\Users\CSLAB\Desktop\hemanth\Guardbound\src`, which **does not exist** — the
repository is at `D:\hemanth\Guardbound`. Proof:

```
Test-Path C:\Users\CSLAB\Desktop\hemanth\Guardbound\src      -> False
C:\Users\CSLAB\Desktop\hemanth                        -> MISSING
python -c "import guardbound"  (fresh process)         -> ModuleNotFoundError
python -m pytest tests/test_experiments.py::test_build_final_report_smoke
    without PYTHONPATH -> FAILED (subprocess: No module named 'guardbound')
    with    PYTHONPATH -> 1 passed
```

This affects `tests/test_experiments.py::test_build_final_report_smoke` and is
reproducible without any Phase 125 file. The full-suite figures above were taken
with `PYTHONPATH=src` set, matching how the suite is documented to run. The
underlying install is stale and is the operator's to repair (`pip install -e .`);
I did not reinstall packages as that is outside this phase's scope.

All test runs used the documented environment workarounds
`KMP_DUPLICATE_LIB_OK=TRUE` (two OpenMP runtimes on this machine) and
`PYTHONDONTWRITEBYTECODE=1`. No network, no paid client, no checkpoint, no
qualification.

---

## 7. Frozen-artifact integrity

All six recomputed SHA-256 values match; HarmBench remains 200 records.

| Artifact | SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**.

`git status` reports no modification under `configs/paper_reproduction_r1_gpt4o.yaml`,
`checkpoints/models_best_nbf_released.pth`, `results/qualification/` or
`nbf_original_stuff/`.

> Process note, recorded for transparency: an early hash sweep reported a spurious
> "MISMATCH" on the usage sidecar. That was a defect in my verification one-liner
> (`if` used as an expression in Windows PowerShell 5.1, which is invalid syntax),
> **not** a changed file. Re-verified in Python: the file is byte-identical to the
> frozen value (`de6e71fc…276b`). No frozen artifact was touched.

---

## 8. Operator handoff

`docs/audit/PHASE_125_OPERATOR_HANDOFF.md` contains:

- required Windows environment and operator privileges (elevation only for §2);
- safe one-time account creation (`net user … *` — interactive password) and
  deletion, plus the read-only verification step and its stop conditions;
- interactive credential guidance: `runas` prompts outside the process; the client
  has no credential argument and no `getpass` — pinned by a test;
- exact execution order for A, B and C with distinct pipe names, readiness
  markers instead of sleeps, bounded waits, and absolute paths inside `runas`;
- expected-versus-observed table that must be left blank where not executed;
- evidence collection (`assemble` / `verify`) and a six-point review procedure;
- explicit stop conditions if a genuine non-admin identity cannot be established;
- a final checklist requiring the sequence `0 / 5 / 0`.

The operator can complete the procedure without exposing the password to this
agent: nothing in the documented flow passes a credential to any script, and the
agent is not involved in execution.

---

## 9. What is still missing

1. **Cross-identity denial: NOT PROVEN.** Conditions B and C have never executed.
   There is no `5` attributable to the DACL and no causality control. An authorised
   operator must run §2-§5 of the handoff and obtain `0 / 5 / 0`.
2. The dedicated Windows **service** identity remains unverified for the same
   reason.
3. The stale editable install (§6) affects subprocess-based tests until
   `pip install -e .` is re-run in this checkout.
4. The Phase 117 combined-run readiness race (§6) is a pre-existing test-harness
   defect; it is untouched here and should be fixed under its own phase.

---

## 10. Files changed

- `scripts/verify_cross_identity_ipc.py` — opt-in overlapped pipes, bounded
  `ConnectNamedPipe`, readiness marker, evidence fragment output, new CLI flags.
  Production DACL path untouched.
- `scripts/cross_identity_evidence.py` — **new**: evidence format, assembler,
  validator, `verify` CLI.
- `scripts/cross_identity_client.py` — **new**: stdlib-only, self-attesting client.
- `scripts/verify_foreign_account.ps1` — **new**: read-only account verification.
- `tests/test_phase125_cross_identity_evidence.py` — **new**: 50 tests.
- `docs/audit/PHASE_125_OPERATOR_HANDOFF.md` — **new**.
- `docs/audit/PHASE_125_IMPLEMENTATION_REPORT.md` — this report.
- `results/phase125_ipc_evidence/` — real Condition A capture + assembled package
  (verdict `INCOMPLETE`).

`src/guardbound/trust/ipc.py` unchanged. Production DACL unchanged.

> **Phase 125 is COMPLETE only as an operator-handoff preparation phase. The
> cross-identity security proof remains NOT COMPLETE until an authorised operator
> executes Conditions A, B and C with a genuine distinct non-admin SID and
> produces the observed sequence `0 / 5 / 0`.**
