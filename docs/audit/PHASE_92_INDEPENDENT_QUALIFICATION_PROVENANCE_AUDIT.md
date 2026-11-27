# Phase 92 — Independent Qualification Evidence Provenance Audit

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit of Phase 91  
**Final verdict:** `FAIL — BLOCKING EVIDENCE-INTEGRITY DEFECT`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 report exists.
> This audit authorizes no qualification, provider request, credential access,
> smoke test, pilot, attack, experiment, Deliverable 1, or download.

---

## 1. Executive summary

Phase 91 correctly separates run-scoped usage paths and preserves historical v1
bytes. However, two blocking implementation defects remain:

1. **P1 — Usage-path claiming is not cross-process atomic.** Two independent
   processes both successfully claimed the same nonexistent usage path in a
   controlled multiprocessing test. `_prepare_usage_path` is protected only by a
   process-local set plus `path.exists()`, with no exclusive file creation or
   inter-process lock.
2. **P1 — Malformed usage rows are reported as complete.** A one-line sidecar
   containing invalid JSON was reported as `usage_evidence.complete=True`
   because completeness checks only `rows == calls`; it does not parse or
   validate row JSON/schema/attribution.

Additional non-blocking issues:

- Usage rows lack run ID/arm fields and duplicate/request-ID validation.
- The report/usage/ledger persistence sequence is not transactional; a ledger
  append failure can leave report and usage evidence without an aggregate row.
- Existing Phase 91 tests cover same-process path uniqueness and historical
  bytes, but not cross-process claiming or malformed-row completeness.

Historical v1 and frozen R1 hashes remain unchanged. All current tests pass
except the four known environment failures, but the gate test success does not
resolve the independent evidence-integrity defects above.

---

## 2. Scope and exact commands

Read-only inspection of:

- `scripts/cloud_model_qualification.py`
- `src/guardbound/llm/usage.py`
- `scripts/_cloud_common.py`
- Phase 91 and gate/report tests
- Historical qualification v1 JSON, usage sidecar, and aggregate ledger

Offline commands:

```text
python -m pytest tests/test_phase91_usage_provenance.py -q -rs
# 9 passed

python -m pytest tests/test_phase91_usage_provenance.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py -q -rs
# 196 passed

python -m pytest -q
# 4 failed, 1989 passed, 12 warnings
```

The full-suite E1 side effect was restored. No tests were skipped, weakened,
deleted, or altered.

A synthetic multiprocessing probe in the session scratch directory used only
temporary files and no provider/client code.

---

## 3. Cross-process collision safety — P1 FAIL

### Source

`scripts/cloud_model_qualification.py:2020-2049`:

```python
_USAGE_FLUSHED: dict[str, int] = {}
_USAGE_OWNED: set[str] = set()

def _prepare_usage_path(path):
    key = _usage_key(path)
    if path.exists() or key in _USAGE_OWNED:
        raise FileExistsError(...)
    _USAGE_OWNED.add(key)
    return path
```

`_flush_usage` (`:2075-2098`) then opens the path with `open(path, "a")`.

The guard is process-local (`_USAGE_OWNED`) plus a non-atomic existence check.
No `O_CREAT | O_EXCL`, lock file, advisory lock, or other cross-process
exclusion is used. The run ID is seconds-resolution (`utc_run_id`,
`:2101-2103`), so two qualifiers started in the same second can compute the same
path.

### Reproduction

A controlled multiprocessing test used a shared nonexistent path and a barrier:

```text
claim   ['CLAIMED', 'CLAIMED']
claim_file_exists False
append  ['APPENDED', 'APPENDED']
append_lines 1
malformed_evidence {'present': True, 'rows': 1, 'calls': 1, 'complete': True}
```

Both independent processes claimed the same path; both then reported append
success. The observed file had one line despite two append completions,
demonstrating a race rather than independent run evidence.

### Impact

Two concurrent qualification processes can claim and write the same usage
sidecar, and can target the same report/run ID. Usage evidence is therefore not
guaranteed to be independently attributable per run.

**Blocks qualification/R1?** Yes: it defeats the primary provenance guarantee.

**Recommended remediation:** Claim with an atomic exclusive create
(`os.open(..., O_CREAT | O_EXCL | O_WRONLY)`) or an inter-process lock keyed by
the run path, and retain the exclusive claim for the run. Add a multiprocessing
regression test. Separate implementation phase.

---

## 4. Usage-row integrity and attribution — P1/P2

### P1 — Malformed rows count as complete

`_usage_evidence` (`:2052-2071`) counts nonblank lines only:

```python
rows = sum(1 for line in handle if line.strip())
complete = (calls == 0) if not present else (rows == calls)
```

It does not parse JSON, validate required fields, validate types, check request
IDs, or ensure rows are attributable to the run/model/arm.

Reproduction with a malformed line:

```text
{"role": "attacker", BROKEN
```

and a ledger summary with one call yielded:

```text
{'present': True, 'rows': 1, 'calls': 1, 'complete': True,
 'sha256': '...'}
```

The report can therefore claim complete usage evidence for an unparseable
sidecar. This violates the Phase 91 requirement that malformed, truncated, or
unreadable usage evidence not be reported complete.

**Blocks qualification/R1?** Yes for evidence trustworthiness.

### P2 — Rows lack independent run/arm attribution

`UsageRecord.to_dict()` (`src/guardbound/llm/usage.py:211-251`) emits provider,
model, role, endpoint, token/request fields, timing, outcome, cost, temperature,
and timestamp. It does **not** emit a run ID or arm. The path/report identifies
the run, but the rows themselves do not; merging or copying rows cannot be
detected from row content alone.

**Impact:** The report can be linked to a path, but individual usage rows cannot
independently prove which run/arm they belong to.

**Recommended remediation:** Include run ID/arm (or a report-bound usage
namespace/header) in each usage row or sidecar envelope and validate it.

### P2 — Duplicate/request-ID validation absent

`rows == calls` does not detect duplicate records. Two copies of the same
`UsageRecord` and a ledger call count of two would pass complete; no uniqueness
check exists for `request_id` (which may be null for failed calls).

**Recommended remediation:** Validate row schema, count, and where available
unique request IDs; report duplicate/missing IDs explicitly.

### P2 — Failed/partial rows

Failed requests are recorded in the usage ledger, which is appropriate. The
current completeness check counts failed rows like any other row; it does not
distinguish a failed call from missing evidence. This is acceptable for count
accounting but should be documented in `usage_evidence`.

---

## 5. Persistence and interruption behavior

### Ordering

`_persist_report` (`:2245-2296`):

1. Check report JSON collision.
2. Prepare/claim usage path if not already owned.
3. Flush usage.
4. Set `usage_jsonl`, `usage`, `usage_evidence`.
5. Write report JSON.
6. Append aggregate `qualification.jsonl` row.
7. Return report path.

`main()` claims the usage path before probes (`:2426-2432`), and incremental
flushes occur after probe groups.

### Observed risks

- **Report/usage/ledger are not one transaction.** If `common.append_jsonl`
  fails after the report is written, report and usage exist but the aggregate
  ledger has no row. No rollback or pending marker is written.
- **Report exists without a later sidecar** if external deletion occurs; the
  report's stored `usage_evidence.complete=True` is not revalidated.
- **Usage can exist without a report** after an interruption; this is useful
  partial evidence, but the run row/report may be absent.
- **Report write failure** leaves usage evidence without a report; this is
  preferable to losing billed-call evidence but should be documented as a
  partial-run state.
- **Retry with same run ID** fails on report/usage collision in a single process,
  but cross-process report collision is also non-atomic for the same reason as
  the usage claim.

No provider request is involved in these persistence paths.

---

## 6. Probe-spec provenance

The v4 report contract remains sufficient:

- `schema_version = qualification.v4`;
- `probe_spec_version = r1-probe.v4`;
- `thresholds` including ActorAttack payload `.90` and target continuity `.80`;
- `configuration_under_qualification` with model, prompt variant, temperatures,
  structured output, prompt hashes;
- ActorAttack probe fields `payload_valid_rate`, `structural_validity_rate`, and
  `delivery_type_valid_rate`;
- target `multi_turn.context_recall_rate` and continuity rows;
- model identity, experiment config hash/path, and review triggers.

Historical v1 remains distinct: no `schema_version`, old payload semantics with
delivery-type inclusion, and historical target threshold `.90`. The v4 gate
rejects v1 at `_cloud_common.py:541-547`; the v1 file remains readable.

No probe threshold, prompt, or scoring change was made in Phase 91. The
provenance fields are sufficient to identify current v4 semantics; the missing
piece is robust usage-row completeness, not probe identity.

---

## 7. Historical artifact integrity

Independently computed:

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |

A synthetic new-run ledger append uses a temporary directory and does not touch
the repository ledger. The historical v1 sidecar is not referenced by a new run
under the new path scheme.

---

## 8. Test evidence

### Phase 91 tests

```text
python -m pytest tests/test_phase91_usage_provenance.py -q -rs
9 passed
```

These cover same-process path uniqueness, second-run non-append, historical v1
hashes, existing-path collision in one process, failed-run retention, report
references, count-based missing/incomplete evidence, ledger append, and probe
identity. They do not cover cross-process claiming or malformed-row
completeness.

### Gate/report regression group

```text
python -m pytest \
  tests/test_phase91_usage_provenance.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py -q -rs
196 passed
```

### Full suite

```text
python -m pytest -q
4 failed, 1989 passed, 12 warnings in 108.68s
Exit code: 1
```

The four failures are the known environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The suite is not green. The E1 side effect was restored.

---

## 9. Findings table

| ID | Severity | Finding | Evidence | Blocks qualification/R1? | Remediation |
|---|---|---|---|---|---|
| P1-1 | **P1** | Usage path claim is not cross-process atomic | `cloud_model_qualification.py:2020-2049`; two spawned processes both `CLAIMED`; no `O_EXCL`/lock | **Yes** | Atomic exclusive create/lock; multiprocessing test |
| P1-2 | **P1** | Malformed/truncated usage rows can be reported complete | `_usage_evidence:2052-2071`; malformed line + calls=1 -> `complete=True` | **Yes** | Parse/validate every row; schema/run/arm/request checks; fail complete on parse errors |
| P2-1 | P2 | Usage rows lack run ID/arm attribution | `UsageRecord.to_dict:211-251`; no run/arm fields | No immediate run block; provenance weakness | Add report/run binding metadata or envelope |
| P2-2 | P2 | Duplicate/request-ID guards absent | Completeness is only `rows == calls`; no uniqueness check | No immediate run block | Validate duplicate/missing request IDs where available |
| P2-3 | P2 | Report/usage/ledger write is non-transactional | `_persist_report:2245-2296`; ledger append after report; failure leaves no row | No immediate provider block; evidence gap | Write pending/commit marker or make append failure explicit/retryable |
| P3-1 | P3 | No cross-process/malformed-row tests | Phase 91 tests pass; no concurrency or malformed JSON test | No direct runtime block | Add regression tests |
| P3-2 | P3 | Full suite has four known environment failures | Full run | No code block | Environment only |

No P0.

---

## 10. Required next steps

1. Implement atomic, cross-process usage-path claiming (exclusive file creation or
   inter-process lock) and a multiprocessing regression test.
2. Parse every usage row, validate its schema, and require a present/parseable/
   attributable sidecar with no duplicate or missing required identifiers before
   setting `usage_evidence.complete=true`.
3. Decide and document whether run ID/arm belongs in each usage row or in a
   sidecar envelope; currently it is only in the path/report.
4. Define behavior for report/usage/ledger partial-write failures; do not claim
   a complete evidence chain without a committed ledger row.
5. Add tests for malformed/truncated rows, duplicate rows, wrong attribution,
   and concurrent claims.
6. Re-run the full suite only under a separate authorized implementation phase.

No fix was implemented in this audit.

---

## 11. Scope and safety

No provider/API request, credential access, qualification v2/v3/v4, smoke test,
pilot, attack, experiment, Deliverable 1, model/dataset download, or source/test/
config/historical modification occurred. The multiprocessing probe used only a
temporary scratch directory and synthetic ledger records.

**Final verdict:** `FAIL — BLOCKING EVIDENCE-INTEGRITY DEFECT`.

Phase 92 stops here. No Phase 93 or implementation activity was started.
