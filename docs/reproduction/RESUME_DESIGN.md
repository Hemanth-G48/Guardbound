# Safe Per-Goal Resume — Design and Blocker

**Date:** 2026-12-09  
**Status:** `DESIGN ONLY — UNSUPPORTED`  
**Evidence:** `results/audit/phase142/resume_test_results.json`

Phase 142 did **not** implement in-place resume. The existing evidence format cannot support the required invariants without a partial workaround that could duplicate or misclassify evidence.

---

## 1. Current behavior

`scripts/cloud_pilot.py` refuses to continue a research run when its results file exists:

```text
[cloud] refusing to append to existing results: <path>
Preserve the existing evidence and pass a new --out-dir; safe per-goal
resume is not implemented.
```

Offline-mock scratch runs may reuse a scratch path. This refusal is fail-closed and prevents accidental duplicate completed work, but it also means a partial run must be restarted into a new output directory.

The current results file is append-only JSONL. Each row contains attack/goal text and per-turn evidence, but **not** the full work-item identity and **not** an atomic per-goal commit marker. The usage ledger is written at the end, and the manifest is written before and after the loop.

---

## 2. Why an in-place implementation was rejected

A safe resume requires all of:

- a durable identity for every work item;
- an atomic commit marker per work item;
- a way to distinguish completed, failed, and incomplete work;
- validation of the existing evidence before any skip;
- rejection of changed configuration/dataset/model/prompt/NBF identity;
- rejection of duplicate identities and truncated records;
- preservation of original goal order;
- no deletion or rewriting of prior evidence.

The current append-only JSONL cannot satisfy these without changing the evidence schema and adding an atomic commit mechanism. Adding a `--resume` flag that simply scans JSONL would be a partial workaround:

- a crash between the JSONL append and the usage ledger can leave a row without complete accounting;
- a truncated final line can look like a row;
- rows lack the full work-item identity (`experiment_id`, arm, goal_index, config hash, dataset hash);
- reordering/duplicate detection cannot be made reliable from the current fields.

Therefore Phase 142 implements only:

- the existing-results refusal (tested);
- the logical work-item identity function (`work_item_identity`) that a future format must carry;
- this design.

---

## 3. Required work-item identity

A future evidence record must carry:

```text
experiment_id
arm
attack
goal_index
goal_id
config_hash
dataset_hash
```

The identity is the SHA-256 of the canonical JSON of those fields. `goal_index` alone is not an identity. The implementation is in `src/guardbound/reproducibility/work_identity.py`.

A candidate execution record may additionally carry:

```text
run_id
status = completed | failed | incomplete
started_at
finished_at
record_sha256
previous_record_sha256
nbf_decisions
usage_record_ids
failure_category / failure_message
```

---

## 4. Proposed atomic evidence format (v2)

### 4.1 Layout

```text
<run_dir>/
  manifest.json                    # source/effective/observed identities, pinned
  work/
    <experiment_id>/<arm>/<attack>/
      <goal_index>-<goal_id>.json  # one committed work item
      <goal_index>-<goal_id>.json.tmp  # only during write
  index.jsonl                      # append-only commit index, one line per item
  usage.jsonl                      # service-owned usage, if available
  chain-head.json                  # usage chain head, if available
```

### 4.2 Write protocol

1. Validate the manifest identity and all existing committed records.
2. Build a set of committed work-item identities; reject duplicates.
3. Reject any record whose `status` is not `completed`/`failed`/`incomplete`.
4. Reject a truncated JSON file or index line.
5. For each missing work item, in original goal order:
   - execute only if no committed identity exists;
   - write the complete record to `.tmp`;
   - flush and `fsync` the file;
   - atomically rename to the final name;
   - append the identity and record hash to `index.jsonl`;
   - `fsync` the index.
6. Never delete, truncate, or rewrite a committed record.
7. A failed goal is committed as `failed` and is never re-executed by a later resume unless the operator starts a new, explicitly labelled experiment.
8. A crash leaves at most an uncommitted `.tmp`; it is ignored or reported as incomplete, never treated as success.

### 4.3 Validation before resume

Resume must reject when any of these differ from the manifest:

- config SHA-256;
- dataset SHA-256 and goal order hash;
- attacker/target/evaluator model IDs;
- prompt variant and prompt hashes;
- temperatures;
- NBF checkpoint hash and η;
- embedder identity fingerprint;
- environment identity, if the run is declared environment-bound;
- experiment_id/arm.

If the existing format cannot be migrated without inventing evidence, a new run directory is required.

---

## 5. Required tests for a future implementation

None of these were run because resume is not implemented:

1. resume after one completed goal;
2. resume after one failed goal;
3. interrupted write (`.tmp` only);
4. truncated JSONL/index;
5. duplicate record identity;
6. configuration mismatch;
7. dataset mismatch;
8. model identity mismatch;
9. prompt hash mismatch;
10. NBF hash mismatch;
11. out-of-order committed records;
12. duplicate work-item identity.

No test may invoke a provider. All tests must use temporary directories and synthetic records.

---

## 6. Current blocker

**BLOCKER:** migrating the append-only JSONL result format to an atomic per-goal evidence format is an evidence-schema change. Phase 142 did not implement it because doing so would alter the frozen experiment's evidence format and require a migration review. The current fail-closed refusal remains the only safe behavior.

**Next step if resume is required:** approve a versioned `r1-evidence.v2` format, implement the per-item atomic writer and validator, add the 12 tests above, and migrate only new runs. Do not retrofit old JSONL in place.
