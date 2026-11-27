# Phase 95 — Qualification Gate Evidence Enforcement and Persistence Hardening

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing only  
**Status:** `COMPLETE — P1 EVIDENCE GATE CLOSED; P2 PERSISTENCE HARDENED`

> Historical qualification v1 remains `NOT_QUALIFIED`. No v2/v3/v4
> qualification was run. No provider/API request, credential access, smoke
> test, pilot, attack experiment, Deliverable 1 run, or download occurred.

---

## 1. Summary

Phase 94 found that the experiment gate accepted a report whose usage sidecar
was missing and whose `persistence_state` was `incomplete`. Phase 95 closes that
gap and hardens the producer around it:

- `require_qualification` now reopens and independently revalidates the usage
  sidecar instead of trusting `usage_evidence.complete`.
- Usage writes go through the file descriptor claimed by `O_CREAT | O_EXCL`;
  replacement, deletion, and symlink substitution fail closed.
- Reports are reserved with an exclusive lock and serialized through a
  temporary file plus atomic replace.
- The aggregate ledger is validated before append; truncated, malformed, and
  duplicate-run-id ledgers fail closed.
- A pending report with one ledger row can be reconciled by run ID without
  editing or duplicating the ledger.

The four known environment failures remain. The full suite is **not green**.

---

## 2. Files changed

| File | Purpose |
|---|---|
| `scripts/_cloud_common.py` | Shared canonical usage validator; gate-side usage/SHA/persistence enforcement; atomic JSON writer; strict JSONL reader/appender |
| `scripts/cloud_model_qualification.py` | Retained usage descriptor; execution-identity checks; report lock; atomic persistence; ledger preflight; run-ID recovery |
| `tests/phase95_support.py` | New test-only synthetic sidecar/report fixture builder |
| `tests/test_phase95_evidence_gate_and_persistence.py` | New Phase 95 regression suite |
| `tests/test_phase36_implementation.py`, `test_phase38_hardening.py`, `test_phase41_probe_redesign.py`, `test_phase43_corrective.py`, `test_phase45_authorization.py`, `test_phase47_authorization_lifecycle.py`, `test_phase51_runtime_identity.py`, `test_phase53_identity_correction.py`, `test_phase55_temperature_identity.py` | Existing synthetic gate fixtures now create genuine sidecars instead of omitting usage evidence |
| `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` | Documents gate requirements, report lock, ledger fail-closed behavior, and recovery procedure |

No frozen R1 config, HarmBench asset, NBF checkpoint, probe threshold, or
historical qualification artifact was modified.

---

## 3. P1 — gate-side usage evidence enforcement

### 3.1 Shared validator

`scripts/_cloud_common.py:193` now owns `usage_row_schema_errors`, the canonical
row contract matching `UsageRecord` (`src/guardbound/llm/usage.py:212`).

`read_qualification_usage_evidence` (`scripts/_cloud_common.py:223`):

- opens the sidecar once and hashes the exact bytes it parses;
- accepts an optional retained descriptor, so producer reads use the claimed
  file object rather than reopening a path;
- rejects symlink sidecars;
- requires a trailing newline on non-empty evidence;
- counts blank lines as ignored, rows as nonblank records;
- validates required fields, types, non-negative counts, duration, and outcome;
- validates run, arm, and `qualification-usage.v1` attribution;
- rejects duplicate non-null request IDs;
- requires valid rows = expected calls;
- returns malformed/schema/attribution/duplicate/count details and SHA-256.

### 3.2 Gate enforcement

`_require_run_scoped_usage_evidence` (`scripts/_cloud_common.py:763`) is called
by `require_qualification` at `scripts/_cloud_common.py:928`. It rejects unless:

- `usage_jsonl`, `usage_evidence`, and `usage` are present with the correct
  types;
- `usage.calls` is a non-negative integer;
- `persistence_state == "complete"`;
- `usage_written`, `report_written`, and `ledger_appended` are all `true`;
- the sidecar is the canonical
  `<tag>.<arm>.<run_id>.usage.jsonl` in the report directory;
- `usage_evidence.path` exactly matches `usage_jsonl`;
- `usage_evidence.complete is True`, `present is True`, and the usage version is
  `qualification-usage.v1`;
- metadata `rows`, `valid_rows`, and `calls` equal `usage.calls`;
- `count_mismatch is False` and all error/duplicate lists are empty;
- the recorded SHA-256 is a 64-hex digest;
- the actual sidecar exists, is complete, has the same SHA, has rows == valid
  rows == calls, and has no malformed/schema/attribution/duplicate errors.

`usage_evidence.complete` is therefore descriptive only. The gate independently
reads and validates the sidecar.

Historical v1 (no `schema_version`) and v2/v3 reports are still rejected before
any usage check. No legacy report is accepted as current evidence.

### 3.3 Before / after

| Condition | Phase 94 behavior | Phase 95 behavior |
|---|---|---|
| Missing sidecar, metadata says complete | Gate accepted | Gate rejects |
| `usage_evidence.complete=false` | Accepted if other fields passed | Rejected |
| `persistence_state="incomplete"` | Accepted | Rejected |
| SHA metadata changed | Accepted | Rejected against actual bytes |
| Malformed/truncated JSONL | Accepted if metadata said complete | Rejected |
| Wrong run/arm/version | Accepted if metadata said complete | Rejected |
| Count mismatch/duplicate IDs | Not gate-revalidated | Rejected |

---

## 4. P2 — usage-file ownership through flush

`_prepare_usage_path` (`scripts/cloud_model_qualification.py:2053`) still claims
with `O_CREAT | O_EXCL`, but now opens `O_RDWR` and retains the descriptor in
`_USAGE_FDS`. `_release_usage_path` closes it after report persistence.

`_flush_usage` (`:2123`) writes through that descriptor with `os.write` and only
advances `_USAGE_FLUSHED` after a complete write + `fsync`. Before every flush it:

- rejects a symlink path;
- stats the path and the retained descriptor;
- requires equal `(st_dev, st_ino)`;
- fails closed if the path disappeared or names another file.

`_usage_evidence` passes the retained descriptor into
`read_qualification_usage_evidence`, so the SHA and parsed rows refer to the
claimed open file. Gate-side reads also hash/parse one opened byte stream.

Residual platform note: Windows does not allow unlinking/replacing a file held
open by this process. The three real-delete/replace/symlink tests are skipped
there; cross-platform tests inject identity mismatch and stat failure to exercise
the same fail-closed branches. On POSIX the real filesystem tests run.

---

## 5. P2 — atomic report persistence

`write_json` (`scripts/_cloud_common.py:2681`) now:

1. creates a temporary file in the destination directory;
2. serializes, flushes, and `fsync`s it;
3. `os.replace`s it over the destination;
4. removes the temporary file on failure.

A crash before replace leaves the previous report intact. It cannot truncate an
existing report.

`_persist_report` (`scripts/cloud_model_qualification.py:2404`):

- claims `<report>.lock` with `O_CREAT | O_EXCL`; a stale/active lock fails
  closed;
- checks the report path again after acquiring the lock;
- writes a pending report atomically;
- appends one ledger row;
- rewrites the complete report atomically;
- removes the lock in `finally`;
- releases the claimed usage descriptor in `finally`.

The lock prevents two processes from claiming the same report path. An existing
report is never overwritten. Tests cover existing report, stale lock, two
concurrent processes, atomic replace failure, and final-rewrite failure.

---

## 6. P2 — aggregate-ledger integrity

`read_jsonl_strict` (`scripts/_cloud_common.py:374`) rejects:

- a non-empty file whose final record lacks a newline;
- invalid UTF-8;
- blank lines;
- invalid JSON;
- non-object rows.

`append_jsonl` (`scripts/_cloud_common.py:2708`) validates the existing ledger
before writing, then appends one serialized line with flush + `fsync`. It never
repairs, truncates, or rewrites existing bytes.

`_preflight_ledger` (`scripts/cloud_model_qualification.py:2394`) runs before the
report is written and refuses a duplicate `run_id`. Ledger rows now include
`report` and `usage_sha256` in addition to the existing run/model/arm/calls
fields.

### Recovery

`reconcile_qualification_report` (`scripts/cloud_model_qualification.py:2486`)
is the supported post-crash path:

- requires exactly one ledger row for the report's `run_id`;
- checks schema/probe/model/arm/verdict/calls and the report path reference;
- requires the canonical run-scoped sidecar and complete usage evidence;
- requires the recorded SHA to match;
- refuses a missing/duplicate/corrupt ledger;
- never edits the ledger;
- promotes only `pending`/`incomplete` reports, under a fresh report lock;
- returns an already-complete report only after the same checks.

A stale report lock must be inspected and removed by the operator first,
documented in the runbook.

---

## 7. Crash-boundary matrix

| Boundary | Durable state | Authorization behavior | Recovery |
|---|---|---|---|
| After claim, before first flush | Empty claimed sidecar, no report | Retry sees EEXIST; no report | Inspect/retain; start a new run ID; do not reuse |
| After usage flush, before pending report | Complete/partial sidecar; no report; no ledger | Gate has no report; retry sees claim collision | No report to promote; preserve sidecar |
| After pending report, before ledger append | Pending report; stale lock; no ledger row | Gate rejects `persistence_state` | Recovery refuses missing row; operator inspects |
| During ledger append | Pending report; truncated/malformed ledger tail | Strict read fails closed | Preserve bytes; do not append; manual inspection |
| After ledger append, before final report rewrite | Pending report; one ledger row; stale lock | Gate rejects pending state | Remove stale lock after inspection; run reconcile |
| During final atomic rewrite | Pending report or complete report, never partial JSON | Gate validates whichever state is visible | Reconcile only if pending + one matching row |
| After complete | Complete report + ledger + sidecar | Gate revalidates sidecar at authorization | None |

This is **not** a multi-file transaction. The implementation provides an
explicit fail-closed state machine and one reconciliation path; it does not
claim cross-file atomicity.

---

## 8. Probe-spec and compatibility

Unchanged:

- `qualification.v4`;
- `r1-probe.v4`;
- ActorAttack structural payload-validity and delivery-type diagnostic
  semantics;
- target-continuity threshold `0.80`;
- refusal handling;
- model/arm/temperature/prompt/config identity;
- frozen R1 config, HarmBench, and NBF checkpoint.

Preserved:

- v1 JSON/usage sidecar/ledger byte-for-byte;
- v1 readable but ineligible;
- legacy seconds-resolution run IDs accepted;
- microsecond run IDs accepted for new reports.

Gate usage validation is additive; no probe threshold or prompt changed.

---

## 9. Historical SHA-256 verification

| Artifact | Expected / observed |
|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |

All match.

---

## 10. Tests

### 10.1 Exact commands and results

```text
python -m pytest tests/test_phase91_usage_provenance.py \
                 tests/test_phase93_evidence_integrity.py \
                 tests/test_phase95_evidence_gate_and_persistence.py -q -rs
63 passed, 3 skipped
```

```text
python -m pytest tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py \
                 tests/test_phase36_implementation.py \
                 tests/test_phase38_hardening.py \
                 tests/test_phase41_probe_redesign.py \
                 tests/test_phase43_corrective.py \
                 tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_cloud_qualification_harness.py -q -rs
297 passed
```

```text
python -m pytest tests/test_phase51_runtime_identity.py \
                 tests/test_phase53_identity_correction.py \
                 tests/test_phase55_temperature_identity.py \
                 tests/test_phase57_temperature_immutability.py \
                 tests/test_phase59_step_judge_evidence.py \
                 tests/test_phase61_evidence_versioning.py \
                 tests/test_phase63_producer_evidence_hardening.py -q -rs
266 passed
```

```text
python -m pytest -q
4 failed, 2043 passed, 3 skipped, 12 warnings
```

The three skips are new Windows-only real filesystem operations
(delete/replace/symlink of an open claimed file). Equivalent identity and
stat-failure branches run cross-platform. No existing test was skipped,
weakened, or removed.

### 10.2 Known environment failures

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

These are the same CUDA-availability and missing-local-Qwen-cache failures
present before Phase 95. The full suite is not green.

### 10.3 New Phase 95 coverage

`tests/test_phase95_evidence_gate_and_persistence.py` covers:

- gate acceptance for a producer-written report and for a synthetic valid report;
- missing sidecar, `complete=false`, pending/incomplete persistence, missing or
  false persistence flags;
- SHA mismatch, wrong run/arm, schema/version errors, malformed/truncated JSONL;
- duplicate request IDs, count mismatch, missing usage metadata, noncanonical
  sidecar path;
- failed calls with null request IDs;
- descriptor deletion, replacement, symlink, identity mismatch, stat failure;
- SHA/parsed-byte agreement;
- atomic replace failure preserving an existing report;
- existing report and stale report lock;
- two-process report creation with exactly one winner;
- final rewrite failure followed by run-ID reconciliation without ledger change;
- truncated/malformed ledger tails, corrupt-ledger preflight, duplicate run ID;
- missing/duplicate-ledger recovery rejection.

---

## 11. Remaining findings and limitations

### P0

None.

### P1

None remaining in the implemented gate path.

### P2

1. **No cross-file transaction.** Usage, report, and ledger remain separate
   operations. The state machine is explicit and fail closed, but it is not
   atomic across files.
2. **Ledger appends for different run IDs are not serialized by a separate
   ledger lock.** Each append is one line and validates existing content, but
   concurrent writers can still race. Same-run collisions are prevented earlier
   by the report lock and duplicate-run-id preflight.
3. **Stale report locks require operator action.** This is intentional; the
   implementation will not silently delete a lock that may represent a live or
   crashed writer.
4. **Temporary files can survive a hard crash.** `write_json` removes them on
   caught failures; a process kill can leave `.*.tmp`, which should be inspected,
   not blindly deleted.

### P3

1. Windows skips the three real delete/replace/symlink tests because the OS
   prevents manipulating an open claimed file. Cross-platform identity/stat
   simulations cover the same branches.
2. Unexpected extra usage fields are accepted; required fields, types,
   attribution, and counts are enforced.
3. Recovery validates the single run-ID row and key report/scenario fields; it is
   not a full reimplementation of every ledger business rule.
4. Report-file SHA is computed after parsing for the gate's own return value; the
   usage sidecar is the evidence rehashed and parsed from one byte stream.

No qualification or experiment is authorized by this implementation. A future
v4 qualification remains a separate paid, explicitly authorized operation.

---

## 12. Authorization and stop

No provider/API request, credential inspection, qualification v2/v3/v4, smoke
test, pilot, attack experiment, Deliverable 1 run, dataset/model download, or
historical artifact modification occurred.

Phase 95 stops after this report. No Phase 96 was started.
