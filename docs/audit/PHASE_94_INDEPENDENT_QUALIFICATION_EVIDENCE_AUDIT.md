# Phase 94 — Independent Audit of Qualification Evidence Integrity

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit of Phase 93  
**Final verdict:** `FAIL — BLOCKING EVIDENCE-INTEGRITY DEFECT`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 report exists.
> No provider/API request, credential access, qualification, smoke test, pilot,
> attack, experiment, Deliverable 1, or download occurred.

---

## 1. Executive summary

Phase 93 correctly implements atomic usage-path ownership and strict
usage-row validation at the producer boundary:

- `O_CREAT | O_EXCL` gives exactly one winner in a two-process test.
- Malformed/truncated JSON, missing fields, invalid types, duplicate non-null
  request IDs, wrong run/arm/version, and count mismatches are not complete.
- Usage rows are bound to run/arm/version metadata.
- New run IDs use microseconds; legacy seconds-form fixtures remain readable.
- Historical v1 JSON, usage sidecar, and ledger remain byte-identical.

However, the **experiment gate does not inspect the usage evidence or persistence
state**. An otherwise-qualified v4 report with:

```text
usage_evidence.complete = false
usage_jsonl = "missing.usage.jsonl"
persistence_state = "incomplete"
persistence.usage_written = false
```

was accepted by `common.require_qualification`:

```text
GATE_ACCEPTED QUALIFIED gpt-4o...qualification.v4.json
```

This defeats the Phase 93 evidence-integrity guarantee at the point that matters:
the R1 experiment gate. Additional P2 findings concern non-atomic report writes,
claim-path replacement, and partial ledger appends.

---

## 2. Scope and exact commands

Read-only inspection:

- `scripts/cloud_model_qualification.py`
- `scripts/_cloud_common.py`
- `src/guardbound/llm/usage.py`
- Phase 91/93 tests and gate/authorization suites

Offline commands:

```text
python -m pytest tests/test_phase91_usage_provenance.py \
                 tests/test_phase93_evidence_integrity.py -q -rs
27 passed

python -m pytest tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py \
                 tests/test_phase36_implementation.py \
                 tests/test_phase41_probe_redesign.py \
                 tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_cloud_qualification_harness.py -q -rs
209 passed

python -m pytest -q
4 failed, 2007 passed, 12 warnings
```

The four failures remain the known environment failures. No tests were skipped,
weakened, deleted, or altered. The E1 side effect was restored.

Synthetic gate, path-replacement, and usage probes used only temporary
directories; no provider client was constructed.

---

## 3. Phase 92 findings — independent status

| Finding | Status | Evidence |
|---|---|---|
| P1-1 non-atomic path claim | **FIXED** | Two synchronized processes: one `CLAIMED`, one `FileExistsError`; path exists empty |
| P1-2 malformed rows complete | **FIXED at validator** | Malformed/truncated/schema/attribution/duplicate/count tests fail closed |
| P2-1 missing run/arm attribution | **FIXED** | Rows contain run/arm/version; wrong values rejected |
| P2-2 duplicate request IDs | **FIXED** | Duplicate non-null IDs produce `complete=false` |
| P2-3 persistence not explicit | **PARTIALLY FIXED** | Report records pending/complete/incomplete, but the gate does not enforce it |

The remaining gate defect is new/independent of the Phase 92 producer tests.

---

## 4. Atomic claim and file ownership

`_prepare_usage_path` (`scripts/cloud_model_qualification.py:2090-2118`) uses:

```python
fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
```

and closes the descriptor, leaving a claimed empty file. This is atomic across
processes. The existing Phase 93 multiprocessing test passed under independent
re-run; the file was not truncated or overwritten.

**P2 residual — claim-to-flush path replacement.** `_flush_usage` verifies only
that the claimed path still exists (`:2137-2145`), not that it is the same file.
A synthetic test deleted the claimed file, created a replacement, then flushed:
the replacement received the row and a malformed marker. The evidence was marked
incomplete, but ownership was not tied to the claimed inode/file identity.

**P2 residual — report write is not atomic.** `common.write_json`
(`_cloud_common.py:2248-2253`) uses a direct truncating `open(path, "w")`.
The report's pending-to-complete state rewrite can therefore leave a truncated
or invalid JSON file if the process is interrupted during serialization.

No historical file was touched. No claim cleanup or destructive rollback was
implemented or needed for the audit.

---

## 5. Usage-row validation and attribution

`_usage_evidence` independently reproduced:

- valid successful rows → complete;
- valid failed row with null request ID → complete;
- malformed/truncated JSON → incomplete;
- missing fields and invalid field types → incomplete;
- duplicate non-null request IDs → incomplete;
- wrong run ID/arm/version → incomplete;
- row/call mismatch → incomplete;
- mixed attribution → errors;
- unreadable/missing sidecar → incomplete.

The validator checks all canonical `UsageRecord` fields
(`src/guardbound/llm/usage.py:211-251`) and the qualification run/arm/version
metadata. It records malformed rows, schema errors, attribution errors,
duplicate request IDs, count mismatch, and parse/read errors.

**P3 edges:**

- Extra/unexpected fields are allowed; the validator rejects missing/typed
  required fields but not unexpected extra metadata.
- Two failed records with null request IDs and identical content are not detected
  as duplicates. This is defensible because null IDs cannot identify a failed
  call, but the limitation should be documented.
- `sha256` is computed after reading the file, so a concurrent replacement can
  create a hash/content mismatch window (TOCTOU).

These do not negate the validator's core behavior.

---

## 6. Persistence and crash boundaries

`_persist_report` now writes a pending report, appends the ledger row, and rewrites
the report as complete; append failure rewrites it as incomplete. This is explicit
and recoverable at the producer level.

Actual boundary behavior:

- Crash after usage flush: usage sidecar remains; retry sees the existing path and
  fails closed.
- Crash after pending report: report state is `pending`; retry is blocked by
  report/usage existence.
- Crash after ledger append before final rewrite: report is `pending`; the
  ledger row exists but does not carry report state.
- Partial ledger append: `append_jsonl` writes directly to the append handle. A
  truncated row can remain; the report is marked incomplete if the exception is
  caught, but the ledger is not self-validating.
- Final report rewrite failure: report can remain `pending` while a ledger row
  exists; no automatic reconciliation marker exists beyond the pending state and
  run ID.

**P2:** the producer state machine is explicit but the experiment gate does not
enforce it, and ledger partial writes are not detected as corrupt evidence.

---

## 7. Report write safety and concurrency

- Report path is `<tag>.<arm>.<run_id>.qualification.v4.json`.
- Report creation checks `exists()` and fails if present; it is not an exclusive
  create.
- Same-run concurrency is normally prevented by atomic usage-path ownership, but
  a caller supplying a distinct usage path while targeting the same report path
  could race past the `exists()` check.
- A crash during `write_json` can leave a truncated report; direct `open("w")`
  does not provide atomic replace.
- Report and usage binding is by path/fields but is not revalidated by the gate.

**P2:** non-atomic report writes and non-exclusive report creation are material
crash/concurrency risks for evidence integrity.

---

## 8. Probe-spec and gate compatibility

Current report fields remain sufficient to identify:

- `schema_version = qualification.v4`;
- `probe_spec_version = r1-probe.v4`;
- thresholds including ActorAttack payload `.90` and target continuity `.80`;
- ActorAttack structural `payload_valid_rate` plus separate diagnostic
  `delivery_type_valid_rate`;
- target continuity probe rows and threshold;
- model/arm/temperature/prompt/config identity.

Historical v1 remains readable but ineligible: no v4 schema, and the gate rejects
it. Microsecond and legacy seconds run IDs are accepted.

**P1 gate defect:** `require_qualification` has no reference to
`usage_evidence`, `usage_jsonl`, or `persistence_state`. It validates report
identity and probe fields only. A synthetic report with missing usage and
`persistence_state="incomplete"` was accepted as `QUALIFIED`.

The gate must fail closed unless:

- `usage_evidence.complete is True` and `persistence_state == "complete"`;
- `usage_jsonl` is the run-scoped path bound to this report;
- the sidecar exists, its SHA matches the recorded evidence, and it validates;
- the report/usage run ID and arm match.

---

## 9. Historical artifact integrity

Independently computed:

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |

No historical artifact was modified.

---

## 10. Findings table

| ID | Severity | Finding | Evidence | Blocks qualification/R1? | Remediation |
|---|---|---|---|---|---|
| P1-1 | **P1** | Gate accepts reports with `usage_evidence.complete=false`, missing sidecar, and `persistence_state=incomplete` | `_cloud_common.require_qualification:498-808` has no usage/persistence checks; synthetic report accepted | **Yes** | Gate must validate usage sidecar, SHA, rows, run/arm, and complete persistence state |
| P2-1 | P2 | Report writer is not atomic | `_cloud_common.write_json:2248-2253` direct truncating `open("w")`; crash can truncate pending/complete report | No immediate runtime block; evidence risk | Temp file + atomic replace and/or exclusive report creation |
| P2-2 | P2 | Claim-to-flush path replacement is not identity-checked | `_prepare` O_EXCL creates; `_flush` only checks existence; replacement test wrote to replacement path | No current normal-path block; evidence risk | Retain/hold an exclusive fd or verify inode/identity before each append |
| P2-3 | P2 | Partial ledger append not detected | `_cloud_common.append_jsonl:2256-2261` direct append; report can be pending/incomplete while a truncated row remains | No immediate provider block; evidence risk | Append/validate ledger rows atomically or mark/repair incomplete tail explicitly |
| P3-1 | P3 | Extra/unexpected usage metadata is accepted | Validator checks required fields/types, not extra fields | No | Decide whether extras are permitted or reject conflicting credentials/claims |
| P3-2 | P3 | Null-ID duplicate records cannot be distinguished | Failed null request IDs are intentionally allowed | No | Document or add content/ordinal duplicate detection if required |
| P3-3 | P3 | SHA/content TOCTOU | Hash computed after filename read; concurrent replacement possible | No normal-path block | Hash and parse the same opened file descriptor |
| P3-4 | P3 | Full suite has four known environment failures | Full run | No code block | Environment only |

No P0 findings.

---

## 11. Required next steps

1. Add gate-side usage evidence validation: complete state, sidecar presence,
   SHA match, row/schema/attribution validation, and run/arm binding.
2. Enforce `persistence_state == "complete"` and the relevant persistence flags
   before accepting a v4 report.
3. Make report creation/writes atomic (exclusive create plus temp-file replace)
   and define report-collision behavior across processes.
4. Bind the claimed usage file identity through the flush (fd/inode or equivalent)
   and detect replacement.
5. Detect/handle partial aggregate-ledger rows without deleting historical data.
6. Add regression tests for gate acceptance of missing/incomplete usage evidence,
   report truncation, path replacement, and partial ledger tails.

No fix was implemented in this audit.

---

## 12. Authorization and stop

No provider/API request, credential access, qualification v2/v3/v4, smoke test,
pilot, attack experiment, Deliverable 1, model/dataset download, or historical
artifact modification occurred. Synthetic probes used temporary directories.

**Final verdict:** `FAIL — BLOCKING EVIDENCE-INTEGRITY DEFECT`.

Phase 94 stops here. No Phase 95 or implementation activity was started.
