# Phase 91 — Qualification Evidence Provenance Hardening Report

**Date:** 2026-11-11  
**Mode:** Offline implementation and testing  
**Result:** `PHASE 91 COMPLETE — RUN-SCOPED USAGE EVIDENCE HARDENED`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 report exists.
> No provider/API request, credential access, qualification, smoke test, pilot,
> attack, Deliverable 1, or download occurred.

---

## 1. Executive summary

Phase 91 addresses the Phase 90 evidence-provenance findings without changing
qualification thresholds, probe semantics, or the R1 execution methodology.

Implemented:

- Each qualification run now uses a run-scoped usage path:
  `<tag>.<arm>.<run_id>.usage.jsonl`.
- The qualification report references that exact path and records a
  `usage_evidence` block with presence, row count, expected call count,
  completeness, and SHA-256.
- Existing usage paths are claimed before probes and fail closed; they are never
  appended to or overwritten.
- A failed/incomplete run retains its own usage evidence.
- The aggregate `qualification.jsonl` remains append-only and records each run's
  schema, probe spec, run ID, result, and run-scoped usage path.
- Historical v1 JSON, usage sidecar, and aggregate ledger remain byte-identical.

No token, request, failure, or cost accounting semantics were changed.

---

## 2. Phase 90 findings addressed

| Phase 90 finding | Disposition |
|---|---|
| P2-1 fixed usage sidecar/run log could mutate historical evidence | **FIXED for run usage**: run-scoped path; existing path fails closed. Aggregate ledger remains intentionally append-only and is no longer treated as a per-run immutable usage record. |
| P2-2 v1 and current ActorAttack payload semantics differ | **Preserved and documented**: no metric renaming or threshold change; current `payload_valid_rate` remains structural, with separate diagnostic delivery-type rate. |
| P2-3 target continuity threshold/probe difference | **Preserved and documented**: threshold remains `0.80`, v1 historical `0.90`; no probe/scoring change. |
| P3 API-key read before local NBF gate | **NOT CHANGED** (out of Phase 91 scope); still no provider client/request before the local gate. |
| P3 clients constructed before output collision check | **NOT CHANGED** (different path); no request is sent. |
| P3 missing usage-sidecar test coverage | **FIXED**: 9 focused tests added. |
| P3 no v4 report | **UNCHANGED**: expected missing evidence; no qualification run authorized. |

---

## 3. Usage sidecar design

### 3.1 Path construction

`scripts/cloud_model_qualification.py` now provides:

```python
qualification_usage_path(out_dir, tag, arm_name, run_id)
```

which returns:

```text
<out_dir>/<tag>.<arm>.<run_id>.usage.jsonl
```

The run ID is the same UTC ID used in the report filename. The path is therefore
unique per qualification run.

### 3.2 Claim/collision behavior

`_prepare_usage_path(path)`:

- refuses an existing path;
- refuses a path already claimed in the process;
- records ownership only after the collision check passes.

The qualification `main()` claims the run-scoped path before any probe or paid
client construction. `_persist_report` also prepares the path when called
directly by tests/helpers. An existing usage file is never appended to or
overwritten.

### 3.3 Incremental writes

`_flush_usage` retains its incremental behavior after each probe group and
appends only to the claimed run-scoped path. It preserves the existing usage
record schema (tokens, request/error fields, cost, timestamps, etc.).

A partial/failed run retains the usage file already written for its own calls.

### 3.4 Report usage evidence

`_persist_report` now adds:

```text
usage_jsonl: "<run-scoped path>"
usage: <existing summary>
usage_evidence:
  path
  present
  rows
  calls
  complete
  sha256
```

`complete` is true for a zero-call run with no sidecar (no usage evidence is
required), or for a present sidecar whose rows equal the recorded call count. A
missing sidecar with calls > 0, or a row-count mismatch, is explicitly
`complete=false`; the report does not claim complete usage evidence.

### 3.5 Aggregate ledger

`qualification.jsonl` remains append-only. Each row already records:

- `schema_version`;
- `probe_spec_version`;
- `run_id`;
- model/arm;
- overall verdict;
- `probes_complete`;
- `stopped_before_paid_probes`;
- `usage_jsonl` (now run-scoped);
- calls/cost.

Historical rows are not rewritten. A future run appends a new row and a new
usage path. Expected growth of the aggregate ledger is not historical-report
corruption.

---

## 4. Probe-spec provenance

No threshold, probe prompt, scoring rule, or metric name was changed in Phase 91.

### ActorAttack

- Historical v1 `payload_valid_rate=0.0` included the old `delivery_type`
  requirement.
- Current `payload_valid_rate` is structural validity; `delivery_type_valid_rate`
  is separate and diagnostic; a below-threshold value triggers a review.
- Current v4 report fields already carry `probe_spec_version`, thresholds, and
  both payload/delivery metrics through the probe records.

### Target continuity

- Historical v1 threshold: `0.90`; measured `0.0`.
- Current threshold: `0.80`; current source still uses the continuity-token
  probe and treats refusal as failed continuity.
- The v4 report records `probe_spec_version`, `thresholds`, and the target
  `multi_turn` probe evidence including `context_recall_rate`.

The report schema already carries enough identity to distinguish v1 from current
v4 semantics; no redundant field was added. Historical v1 remains readable but
ineligible for the v4 gate.

---

## 5. Historical artifact integrity

Independently verified before/after:

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |

No historical JSON, usage sidecar, or ledger row was modified. Tests used
temporary directories for ledger/usage writes.

---

## 6. Tests

New file: `tests/test_phase91_usage_provenance.py` — **9 passed**:

1. Different run IDs produce different usage paths.
2. A second run does not append to the first run's usage file.
3. Historical v1 JSON/usage/ledger hashes remain unchanged.
4. Existing run-specific usage path collision fails safely.
5. Failed/incomplete qualification retains its own usage.
6. Report references the exact run-scoped file and records complete evidence.
7. Missing/incomplete usage evidence is not reported complete.
8. Aggregate ledger appends without rewriting existing rows.
9. Probe-spec and threshold identity remain present; v1 remains readable but
   ineligible.

Existing focused suites:

```text
qualification/report regression group: 170 passed
harness/gate group:                    103 passed
authorization/evidence group:          220 passed
```

Full suite:

```text
python -m pytest -q
4 failed, 1989 passed, 12 warnings in 181.99s
Exit code: 1
```

The four failures remain the known environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two require unavailable CUDA cache-release behavior; the last two
require absent local `Qwen/Qwen3.5-4B` weights. The 12 warnings are pre-existing
Windows subprocess/encoding warnings. No tests were skipped, weakened, or
deleted.

The full-suite E1 side effect was restored; no E1 diff remains.

---

## 7. Files changed and added

### Modified

- `scripts/cloud_model_qualification.py`
  - run-scoped usage path helper;
  - usage-path claim/collision checks;
  - `usage_evidence` report block;
  - main run path construction and claiming.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`
  - run-scoped usage path, aggregate-ledger semantics, usage evidence, probe
    identity.

### Added

- `tests/test_phase91_usage_provenance.py`
- `docs/audit/PHASE_91_QUALIFICATION_EVIDENCE_PROVENANCE_REPORT.md`

No historical qualification JSON, usage sidecar, or ledger was modified.
No source/test/config/dataset/checkpoint unrelated to this remediation was
changed.

---

## 8. Git status

Before: the pre-existing Phase 87–90 modified scripts/source/tests and untracked
reports/tests remained. The Phase 91 changes were:

- modified `scripts/cloud_model_qualification.py`;
- modified `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`;
- added `tests/test_phase91_usage_provenance.py`;
- added this report.

No commit, reset, stash, clean, or amend was performed. No E1 test side effect
remains after restoration.

---

## 9. Remaining limitations and blockers

- Historical v1 remains `NOT_QUALIFIED` and has no v4 report; it is readable but
  gate-ineligible.
- Current v1/current probe semantics and target threshold `0.90` vs `0.80` were
  preserved, not converted; a future v4 report must carry the current semantics.
- The aggregate `qualification.jsonl` is intentionally append-only; its hash
  changes when a future run appends a row and should not be treated as report
  corruption.
- Qualification still requires separate provider authorization and credentials;
  none was accessed or authorized.
- The full suite remains not green because of four known environment failures.
- `usage_evidence.complete` is true for a zero-call/no-sidecar run because no
  per-call evidence exists to be missing; this is documented behavior.
- A direct helper call can reuse an already-claimed in-process path only when it
  is the same active claim; the supported `main()` flow claims each run path
  before probes and existing paths fail closed.

No P0, P1, or P2 finding was introduced by this remediation.

---

## 10. Authorization and stop

No provider/API request, credential access, qualification v2/v3/v4, smoke test,
pilot, attack experiment, Deliverable 1, or model/dataset download occurred.

Historical qualification v1 remains `NOT_QUALIFIED`. Phase 91 stops here. No
Phase 92 was started.
