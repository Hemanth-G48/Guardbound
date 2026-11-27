# Phase 126 — Fix Trusted-Service Listener Readiness Race

**Final status: COMPLETE.** The race is demonstrably fixed under repeated
combined-suite execution: 10/10 combined runs clean, 3/3 full-suite runs matching
the established baseline exactly, 0 warnings where the defect previously produced
`PytestUnhandledThreadExceptionWarning` on roughly one run in three.

No production DACL was modified. No IPC security control was weakened. No provider
call, qualification, smoke test, pilot, attack, benchmark or experiment was run. No
frozen artifact was modified. No package reinstall was performed. The cross-identity
proof remains **NOT COMPLETE** and is not claimed here.

---

## 1. The observed symptom

Phase 125 left an unresolved intermittent failure:

```
tests/test_phase117_trusted_service.py::test_legacy_endpoints_and_replay_are_rejected
IpcError: the trusted service did not accept the request   (ipc.py:644)
```

Measured frequency before the fix: failed 2 of 3 combined IPC-suite runs, 0 of 3
isolated module runs, and reproduced with the Phase 125 test file removed. It also
appeared once in a full-suite run.

That message comes from the **client** giving up after its connect retry loop
exhausted `timeout_s`. It names no underlying Win32 error, which is why the real
cause had to be measured rather than read.

### The clue that mattered

Combined runs that failed also emitted **1 warning** that isolated runs never did:

```
PytestUnhandledThreadExceptionWarning:
  Exception in thread Thread-3 (serve)
    raise IpcError(f"ReadFile failed: {error}")
  guardbound.trust.ipc.IpcError: ReadFile failed: 6        # ERROR_INVALID_HANDLE
```

`ReadFile failed: 6` is the server thread, not the client. A client that cannot
connect cannot be explained by a slow client; it is explained by a server that
was no longer listening.

---

## 2. Root cause (measured, not inferred)

Two defects, one superficial and one real.

### Defect A — the reported one: thread start treated as pipe readiness

All three Phase 117 tests that start a server did:

```python
thread.start()
time.sleep(0.7)
ipc.call(...)
```

A fixed sleep is a guess. `serve` had no way to report that its pipe instance
existed, so a client could reach `CreateFileW` before any instance was bound.
Elapsed time is not a readiness condition.

### Defect B — the actual cause of the intermittent failure: unreliable shutdown

`serve`'s shutdown watcher closed the listener handle **from another thread**:

```python
def _shutdown_watcher():
    stop_event.wait()
    pending = _claim_waiting_handle()
    if pending is not None:
        kernel32.CloseHandle(pending)
```

`CloseHandle` does not reliably abort a handle that is in a synchronous
`ConnectNamedPipe`. Measured with an instrumented 12-cycle probe of the real
server:

```
FAIL {'cycle': 0, 'ready': True, 'call': True, 'thread_alive_after_join': True, 'errors': []}
FAIL {'cycle': 1, 'ready': False, 'call': None, 'thread_alive_after_join': False, 'errors': []}
FAIL {'cycle': 2, 'ready': False, ...}      # and so on for every remaining cycle
summary: 0/12 clean cycles
```

Cycle 0 served its request correctly and then **failed to terminate** — still
alive after a 5 s join. Because it never terminated, it kept its pipe instance
bound, so **every later server in the same process could never become ready**
(`CreateNamedPipeW` → `ERROR_PIPE_BUSY`, 231). That is the precise mechanism
behind "the trusted service did not accept the request": the listener was gone and
no new one could bind.

A second, smaller window: the watcher fired exactly once. If `stop_event` landed
between finishing a request and registering the next instance, the watcher claimed
nothing and exited, leaving the server to block in `ConnectNamedPipe` with nobody
left to release it.

This is why lengthening the sleep would never have fixed it, and why the failure
only appeared when suites ran together — it needs enough server start/stop cycles
in one process to hit a shutdown that fails to abort the connect.

---

## 3. Fix

`src/guardbound/trust/ipc.py` — `serve` only; the production DACL path is untouched.

**1. Deterministic readiness signal.** New optional `ready_event:
threading.Event`. It is set at exactly one point: immediately after
`CreateNamedPipeW` returns a valid handle and before `ConnectNamedPipe` begins —
i.e. the instant the listener instance exists and can accept a client. Nothing can
observe the pipe earlier, and everything after that point can accept, so this is
the only correct instant.

**2. Shutdown that actually works.** The watcher no longer closes the listener
handle. It *connects to its own pipe and immediately closes*, which completes
`ConnectNamedPipe` normally; the following `ReadFile` then fails with
`ERROR_BROKEN_PIPE`/`ERROR_NO_DATA`, which is already treated as a transient client
abort. Handle closing is left exclusively to the server thread, so ownership stays
single-threaded while the handle is still released **exactly once** (in the loop's
`finally`).

**3. Repeat until finished.** The watcher loops until the server signals
`server_done`, instead of firing once, so a `stop_event` that lands in the
between-requests window is still handled and cannot strand a blocked connect.

**4. A client abort no longer kills the service.** `_read_request` is called with
`transient=True`, so a client that connects and vanishes raises `_PipeTransient`,
which is caught, logged to no one, and the loop continues.

Preserved deliberately:

| Behaviour | Status |
|---|---|
| Production DACL construction (`build_security_descriptor`, `GA` for SY + owner) | unchanged |
| `ERROR_PIPE_CONNECTED` (535) treated as a real connection | unchanged |
| `ERROR_PIPE_BUSY` (231) on bind → bounded retry, then stop | unchanged |
| `ERROR_FILE_NOT_FOUND` (109/231/232/233/2) client retry set | unchanged |
| Handle closed exactly once | unchanged in effect; now single-threaded |
| Bounded waits with explicit timeout errors | unchanged (`DEFAULT_TIMEOUT_S`) |
| HMAC auth, strict schemas, replay rejection, payload limits, allowlist | untouched |

---

## 4. Changed files

| File | Change |
|---|---|
| `src/guardbound/trust/ipc.py` | `serve`: add `ready_event`; replace handle-closing shutdown with wake-connect; watcher loops to `server_done`; client abort is non-fatal (`transient=True` + `_PipeTransient` catch) |
| `tests/test_phase117_trusted_service.py` | `_start_service()` helper waits on `ready_event` (bounded, fails loudly) replacing three `time.sleep(0.7)` calls; `test_forged_mac_is_rejected` → `test_forged_mac_is_rejected_and_does_not_kill_the_listener`, now drains the reply, asserts rejection, and asserts the listener still serves |
| `tests/test_phase118_provider_isolation.py` | same readiness fix; removed imports the edit left unused |
| `tests/test_phase126_listener_readiness.py` | **new** — 8 regression tests |

No unrelated test was modified to suppress a failure. `test_forged_mac_is_rejected`
was rewritten because it was the test actually aborting the server: it wrote a
forged envelope, slept, closed with the reply unread, and **asserted nothing** —
the server could die silently. It now asserts the rejection and the listener's
survival.

---

## 5. Regression tests (new)

`tests/test_phase126_listener_readiness.py` — 8 passed:

| Test | Property |
|---|---|
| `test_readiness_event_is_set_only_when_the_listener_exists` | `ready_event` implies a connectable pipe (a real `ipc.call` succeeds) |
| `test_readiness_wait_is_bounded_and_fails_explicitly` | an unsatisfiable readiness wait returns promptly, never hangs |
| `test_serve_thread_terminates_and_releases_the_pipe_name` | **the regression test** — thread must terminate and the name must be reusable |
| `test_repeated_serve_cycles_never_leak_the_listener` | 5 start/serve/stop cycles in one process, the combined-suite shape |
| `test_stopping_an_idle_service_does_not_raise_in_the_server_thread` | idle stop raises nothing (the old `ReadFile failed: 6`) |
| `test_aborted_client_does_not_terminate_the_service` | a client that connects and vanishes leaves the service serving |
| `test_phase117_and_phase118_do_not_sleep_for_readiness` | pins that the fixed sleep cannot creep back |
| `test_serve_documents_the_readiness_contract` | `ready_event` / wake mechanism present in source |

### The regression tests really do catch the old defect

Rather than assert this, the pre-126 shutdown mechanism was reproduced in an
isolated probe (its own server, no repository change) and run three times:

```
attempt 1: thread_alive_after_stop=False  second_bind_ok=True   OLD_DEFECT_REPRODUCED=False
attempt 2: thread_alive_after_stop=True   second_bind_ok=False (error 231)  OLD_DEFECT_REPRODUCED=True
attempt 3: thread_alive_after_stop=True   second_bind_ok=False (error 231)  OLD_DEFECT_REPRODUCED=True
```

The old mechanism leaks the listener 2 of 3 times, leaving `ERROR_PIPE_BUSY`
(231) for the next server — exactly the prodrome of the reported symptom. The
leak is probabilistic, which is why the original failure was intermittent and why
`test_serve_thread_terminates_and_releases_the_pipe_name` asserts termination and
rebindability rather than timing.

The corrected implementation under the same probe:

```
new implementation, 40 sequential cycles:  40/40 clean cycles
(no leak, no errors, thread always terminated)
```

---

## 6. Repeated-run evidence

All runs with the documented environment: `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH=src`, `-p no:cacheprovider`.

### Phase 117 module in isolation

```
10 runs -> 8 passed each, 0 failures, 0 warnings
          ~1.00-1.04 s per run
```

Before the fix this module produced occasional 36 s and 66 s runs with failures.
Note the runtime: the pathological runs were 36× slower because they were sitting
in a 30 s readiness timeout.

### Combined IPC/security suite

Twelve modules including the new Phase 126 tests:

```
10 runs -> 211 passed, 1 skipped each time; 0 failures; 0 warnings
          9.15 - 9.89 s per run
```

The first five runs (before the Phase 126 test file existed):

```
5 runs -> 203 passed, 1 skipped each time; 0 failures; 0 warnings
          8.68 - 8.89 s per run
```

The one skip is the documented Phase 124 precondition ("no second logon"), not a
new skip.

### Full suite, three consecutive runs

```
run 1: 4 failed, 2311 passed, 4 skipped, 12 warnings   (252.00 s)
run 2: 4 failed, 2311 passed, 4 skipped, 12 warnings   (228.18 s)
run 3: 4 failed, 2311 passed, 4 skipped, 12 warnings   (230.32 s)
```

Identical every run, and all four failures are the established baseline set.

| | Phase 125 | Phase 126 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2303 | 2311 | **+8** (the new Phase 126 tests) |
| skipped | 4 | 4 | 0 |

The 12 warnings are pre-existing (deprecation/collection warnings); the IPC
`PytestUnhandledThreadExceptionWarning` is gone.

### The four baseline failures, run individually

| Test | Result | Detail |
|---|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** | `assert 'empty_cache' in ['measure']` |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** | `VRAMGuardError: per-run guard REFUSED OFF_acronym_018: free 4.04GB < 6.00GB` |
| `test_phase8_architecture.py::…::test_default_config_valid` | **FAILED** | `assert ['models.atta… checkpoint.'] == []` |
| `test_phase8_architecture.py::…::test_attacker_present` | **FAILED** | `assert None is not None` |

All four reproduce identically to Phase 125. None is related to IPC. No new
failure was classified as environmental.

### The other Phase 125 intermittent (reported, not reclassified)

`tests/test_phase97_ledger_authorization.py::test_100_trials_two_processes_keep_every_distinct_row`
failed **1 of 3 isolated runs** during this phase (34.83 s). Evidence that it is
independent of this work:

- the test imports nothing from `ipc`, `trust` or any pipe API
  (`grep` for `ipc|trust|pipe` in that file returns nothing);
- it uses `multiprocessing.get_context("spawn")`, a `Barrier(2)`, a `Queue` and a
  file ledger — no named pipe is involved;
- it passed 3 of 3 in a subsequent isolated set, and passed in all 3 full-suite
  runs.

It is a distinct multiprocessing-timing flake and is left untouched. Phase 125
documented the same test failing once in a full run; this phase adds the isolated
occurrence, which strengthens rather than changes that conclusion. I am not calling
it environmental — it is a real (pre-existing, unrelated) intermittent.

---

## 7. Security review

- **Production DACL unchanged**: `pipe_security_descriptor_string` still returns
  `D:(A;;GA;;;SY)(A;;GA;;;{sid})`, exactly 2 ACEs, no `WD`/`BU`/`AU`/
  `S-1-1-0`/`S-1-5-32-545`. Verified after the change.
- **No weakened control**: HMAC authentication, strict per-operation schemas,
  replay rejection, payload limits, the fixed operation allowlist, DPAPI secret
  handling and the service-side authorization consumption are untouched. All IPC
  security tests pass unchanged (97 passed / 1 skipped, three consecutive runs).
- **The wake-connect is not an authentication bypass.** It completes
  `ConnectNamedPipe` and then immediately drops, so the server reads no request and
  dispatches nothing. It is the shutdown path, it originates inside the same
  process as the server, and it is filtered by the existing
  `_TRANSIENT_WINERRORS` handling. No request ever reaches `_dispatch` as a result.
  Measured, not assumed: with a counting handler and 25 start/stop cycles where the
  only connection is the watcher's wake connect,
  `handler_calls=0` and `WAKE_CONNECT_DISPATCHED=False`.
- **No new surface**: no new operation, no new IPC command, no deserialization, no
  relaxation of the DACL. `ready_event` is an in-process `threading.Event`, not an
  externally observable state.

---

## 8. Frozen-artifact integrity

| Artifact | SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**.

No package reinstall was performed or needed: the Phase 126 work runs entirely
through `PYTHONPATH=src`, and the full suite was taken with that documented
setting. The stale editable install noted in Phase 125 remains the operator's to
repair and is unrelated to this race.

---

## 9. Remaining limitations

1. **The cross-identity DACL proof is still NOT COMPLETE.** Conditions B and C have
   never executed; there is no foreign-identity denial attributable to the DACL.
   Phase 126 changes no part of that claim and must not be read as progress on it.
2. `test_phase97_ledger_authorization.py::test_100_trials_two_processes_keep_every_distinct_row`
   remains a pre-existing, unrelated `multiprocessing`-timing intermittent (§6).
3. The stale editable install from Phase 125 is still present
   (`__editable__.guardbound-0.1.0.pth` points at a non-existent
   `C:\Users\CSLAB\Desktop\hemanth\Guardbound\src`). Subprocess-based tests need
   `PYTHONPATH=src` until it is repaired.
4. Two pre-existing unused imports remain untouched (`wintypes` in `ipc.py` line
   169, `os`/`subprocess` in `test_phase117_trusted_service.py`). They predate this
   phase and are unrelated to the race; removing them would be unrelated churn.

---

## 10. Conclusion

The Phase 117 race is fixed at its actual cause, not its symptom. The reported
error was a client-side timeout; the cause was a server that could not shut down
and therefore held its pipe name, making every subsequent listener fail to bind.
Readiness is now an explicit kernel-state signal instead of a 0.7 s guess, and
shutdown completes the pending connect instead of racing a `CloseHandle`.

Evidence: 10/10 clean combined runs, 3/3 identical full-suite runs at the baseline,
0 IPC warnings, the old defect reproduced 2 of 3 times by an independent probe, and
a new suite that would fail against the old behaviour.

**Phase 126 is COMPLETE. The cross-identity security proof remains NOT COMPLETE.**
