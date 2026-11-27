# Phase 93 — Qualification Evidence Integrity Remediation Report

**Date:** 2026-11-11  
**Mode:** Offline implementation and testing  
**Result:** `PHASE 93 COMPLETE — TARGETED REMEDIATIONS VERIFIED`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 report exists.
> No provider/API request, credential access, qualification, smoke test, pilot,
> attack, experiment, Deliverable 1, or download occurred.

---

## 1. Executive summary

Phase 93 resolves the Phase 92 P1/P2 evidence-integrity findings:

- Usage-path ownership now uses atomic `O_CREAT | O_EXCL` file creation. A
  multiprocessing test confirms exactly one of two synchronized workers claims a
  nonexistent path; the other gets `FileExistsError`.
- Usage evidence now parses each row, validates the canonical `UsageRecord`
  schema and types, verifies run/arm/version attribution, detects duplicate
  non-null request IDs, and fails completeness on malformed/truncated rows,
  schema errors, attribution errors, duplicates, unreadable files, or count
  mismatches.
- Each qualification usage row is bound to the run ID, arm, and a versioned
  `qualification-usage.v1` marker.
- Persistence now records explicit `pending`, `complete`, or `incomplete` state.
  Aggregate-ledger append failure leaves the report explicitly incomplete; it is
  never silently treated as complete.
- New production run IDs use microsecond resolution; legacy seconds-form v4
  reports remain gate-readable.
- Historical v1 JSON, usage sidecar, and aggregate ledger remain byte-identical.

### Findings status

| Phase 92 finding | Disposition |
|---|---|
| P1-1 non-atomic path claim | **FIXED**: O_EXCL atomic claim; one-winner multiprocessing test |
| P1-2 malformed rows reported complete | **FIXED**: JSON/schema/attribution/count/duplicate validation |
| P2-1 missing run/arm attribution | **FIXED**: per-row run/arm/version metadata |
| P2-2 duplicate request records | **FIXED**: duplicate non-null request-ID detection |
| P2-3 non-transactional persistence | **FIXED to explicit-state semantics**: pending/complete/incomplete; ledger failure remains recoverable/incomplete |

Remaining items are documented P3 limitations, not unresolved P0/P1/P2 findings.

---

## 2. Atomic usage-path ownership

### Design

`scripts/cloud_model_qualification.py`:

- `_prepare_usage_path` creates the path with
  `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)`.
- Only the process that creates the file claims it. Any other process receives
  `FileExistsError`.
- The empty claimed file intentionally persists if a process is interrupted, so
  a retry with the same run ID cannot silently reuse incomplete evidence.
- `_flush_usage` appends only to an already-claimed path; if a claimed path
  disappears before flush, it fails closed.
- Run IDs for new production runs use `%Y%m%dT%H%M%S%fZ` (microseconds), reducing
  seconds-resolution collisions. Legacy `%Y%m%dT%H%M%SZ` remains accepted by
  the v4 gate for existing fixtures/reports.

### Multiprocessing evidence

`tests/test_phase93_evidence_integrity.py::test_concurrent_claim_has_exactly_one_winner`
uses two spawned workers, a barrier, and one nonexistent shared path. Result:

```text
sorted(results) == ["CLAIMED", "FileExistsError"]
path exists and is empty
```

No provider/client was used. This is the required exactly-one-winner behavior.

---

## 3. Strict usage-row validation

`_usage_evidence` now collects:

- total nonblank `rows`;
- `valid_rows`;
- malformed/truncated line numbers;
- schema errors;
- attribution errors;
- duplicate non-null request IDs;
- count mismatch;
- parse/read errors;
- SHA-256 of the sidecar.

It validates the canonical fields from `UsageRecord`
(`src/guardbound/llm/usage.py:211-251`): provider, model, role, endpoint, token
counts, duration, request/finish/error fields, outcome, cost, temperature,
JSON/availability flags, and timestamp. It does not invent fields outside that
dataclass.

Completeness requires a present, readable sidecar, exact valid-row/call equality,
no malformed/schema/attribution/duplicate errors, and exact one row per call.
Malformed/truncated JSON, missing fields, invalid types, wrong run/arm, duplicate
request IDs, and count mismatches are all `complete=false`.

Failed calls remain valid evidence when structurally valid; null request IDs are
allowed and are not treated as duplicates.

---

## 4. Run/arm attribution

`_flush_usage` writes each qualification usage row with:

```text
qualification_run_id
qualification_arm
qualification_usage_version = "qualification-usage.v1"
```

`_persist_report` passes the report's run ID and arm into the flush and evidence
validator. `_usage_evidence` rejects wrong-run, wrong-arm, or wrong-version rows
when expected identity is supplied.

The canonical `UsageRecord` dataclass is unchanged; the extra qualification fields
are qualification-sidecar metadata. Historical v1 usage rows lack these fields
and remain readable as historical evidence; they are not validated or rewritten
by the new-run writer.

---

## 5. Persistence state machine and failure behavior

`_persist_report` now writes:

- `persistence_state`: `pending`, `complete`, or `incomplete`;
- `persistence.usage_written`;
- `persistence.report_written`;
- `persistence.ledger_appended`.

Sequence:

1. Check report collision.
2. Claim usage path atomically.
3. Flush usage.
4. Build usage summary/evidence.
5. Write report as `pending`.
6. Append aggregate ledger row.
7. On success, rewrite report state to `complete`.
8. On ledger append exception, rewrite report state to `incomplete` and re-raise.

If the initial report write fails, no report exists but usage is retained. If the
ledger append fails, report and usage exist but are explicitly incomplete. If a
process is interrupted between steps, the persisted state is pending/incomplete
rather than falsely complete. Retry with the same report/usage identity fails on
the existing report/usage path; no overwrite or contamination occurs.

A fully transactional multi-file commit is not claimed. States are explicit,
recoverable, and fail closed.

---

## 6. Regression tests

New `tests/test_phase93_evidence_integrity.py` — **18 passed**:

- concurrent claim exactly one winner;
- existing path is not truncated;
- malformed JSON;
- truncated JSON;
- missing required field;
- invalid field type;
- duplicate request IDs;
- null request ID for a failed call;
- wrong run ID;
- wrong arm;
- valid failed-request record;
- row/call count mismatch;
- valid report reference;
- usage flush failure;
- report write failure;
- aggregate ledger append failure;
- interrupted/partial usage retention;
- retry/collision behavior;
- microsecond run IDs and legacy compatibility;
- historical v1 hash/readability checks.

Additional focused results:

```text
python -m pytest tests/test_phase93_evidence_integrity.py -q -rs
18 passed

python -m pytest tests/test_phase93_evidence_integrity.py \
  tests/test_phase91_usage_provenance.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_cloud_qualification_harness.py \
  tests/test_phase36_implementation.py -q -rs
187 passed

python -m pytest tests/test_phase38_hardening.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase61_evidence_versioning.py \
  tests/test_phase59_step_judge_evidence.py \
  tests/test_phase63_producer_evidence_hardening.py -q -rs
251 passed
```

Full suite:

```text
python -m pytest -q
4 failed, 2007 passed, 12 warnings
```

The four failures remain the known environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The suite is not green. No tests were skipped, weakened, deleted, or altered.

---

## 7. Historical artifact integrity

Independently computed before/after:

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |

The aggregate ledger remains intentionally append-only for future runs; a future
legitimate append changes its hash and is not historical corruption. No historical
file was rewritten during Phase 93. All write-oriented tests used temporary
directories.

---

## 8. Files changed and added

### Modified

- `scripts/cloud_model_qualification.py`
  - O_EXCL atomic claim and ownership file;
  - strict usage validation/attribution/duplicate/count logic;
  - microsecond run IDs;
  - pending/complete/incomplete persistence state.
- `scripts/_cloud_common.py`
  - accept microsecond and legacy seconds run IDs in report/review validation.
- `tests/test_phase91_usage_provenance.py`
  - canonical synthetic usage rows for the stricter schema; assertions preserved.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`
  - run ID format, run-scoped usage evidence, attribution and persistence state.

### Added

- `tests/test_phase93_evidence_integrity.py`
- `docs/audit/PHASE_93_QUALIFICATION_EVIDENCE_INTEGRITY_REMEDIATION_REPORT.md`

No frozen R1 or historical qualification file was modified.

---

## 9. Remaining limitations

- **P3:** The final report-state rewrite is not transactionally atomic with the
  ledger append. A crash between ledger append and final state rewrite leaves a
  pending report plus ledger row; the state is explicit and recoverable, but not
  a single atomic commit.
- **P3:** Run IDs are microsecond-based plus atomic path ownership; this is
  collision-resistant but not a UUID. The atomic claim still guards identical
  IDs.
- **P3:** The canonical `UsageRecord` schema remains unchanged; qualification-only
  run/arm/version fields are sidecar metadata.
- **P3:** Historical v1 sidecars lack the new metadata and remain readable but
  are not validated by the new-run evidence validator.
- **P3:** The full suite retains four known environment failures and is not
  green.
- **P3:** No v4 report exists; qualification remains separately unauthorized.

No P0/P1/P2 finding remains from the Phase 92 remediation scope.

---

## 10. Authorization and stop

No provider/API request, credential access, qualification v2/v3/v4, smoke test,
pilot, attack experiment, Deliverable 1, model/dataset download, or historical
artifact modification occurred.

Historical qualification v1 remains `NOT_QUALIFIED`. Phase 93 stops here. No
Phase 94 was started.
