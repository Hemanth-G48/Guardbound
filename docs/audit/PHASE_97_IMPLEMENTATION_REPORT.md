# Phase 97 — Ledger Concurrency, Recovery Integrity and Paid Authorization Remediation

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing only  
**Status:** `COMPLETE — P1 FINDINGS REMEDIATED; P2/P3 RESIDUALS DOCUMENTED`

> No provider credential was read, no provider request was made, and no
> qualification, smoke test, pilot, attack, experiment, Deliverable 1 run, or
> download occurred. Historical evidence and frozen methodology remain intact.

---

## 1. Summary

Phase 97 closes the three Phase 96 P1 findings:

1. **Aggregate-ledger serialization:** `append_jsonl` now holds a
   cross-process lock across strict re-read, duplicate-key checking, append,
   flush, fsync, and verification. Two distinct run IDs survive; identical run
   IDs cannot both succeed.
2. **Recovery consistency:** `reconcile_qualification_report` holds the report
   lock, re-reads report and ledger, revalidates the usage sidecar, and compares
   every binding field. Mismatched usage paths/hashes, report paths, run IDs,
   arms, models, schemas, probe specs, verdicts, completion flags, and counts
   are rejected. `incomplete` reports are not promoted.
3. **Paid-provider boundaries:** OpenAI Moderation and Anthropic now require a
   sealed `NonR1PaidCapability` issued only after explicit operator
   confirmation. R1 paths remain on `require_qualification`; non-R1 paths cannot
   inherit R1 state.

The authorization gate now independently requires a canonical aggregate-ledger
row, and the producer sets `ledger_appended=true` only after the append has been
verified under the lock.

---

## 2. Files changed

### Core

| File | Change |
|---|---|
| `scripts/_cloud_common.py` | Ledger lock, locked append/verification, shared row/report comparator, gate-side ledger validation, non-R1 CLI/capability helpers |
| `scripts/cloud_model_qualification.py` | Producer passes unique `run_id`; exact append verification before `ledger_appended`; recovery held under report lock and compares full ledger row; report-lock cleanup preserves original exceptions |
| `src/guardbound/llm/paid_authorization.py` | `NonR1PaidCapability`, sealed issuance, exact provider/model/purpose validation, R1 rejection |
| `src/guardbound/llm/anthropic_client.py` | Authorization before SDK import/key lookup; exact purpose propagation |
| `src/guardbound/evaluation/guards/openai_moderation.py` | Authorization before SDK import/key lookup; exact purpose propagation |

### Paid entry points and CLI boundaries

- `scripts/bench_guardrails.py` — non-R1 confirmation/capability before guard construction; purpose propagation.
- `scripts/run_evaluation.py` — all cloud roles authorized before `.env`/key access; uses centralized paid builder.
- `scripts/run_full_evaluation.py` — non-R1 confirmation; authorization before `.env`; Anthropic capability/purpose.
- `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`,
  `run_attacks.py`, `run_baseline_evals.py`, `judge_asr.py` — non-R1
  confirmation/capability; Anthropic constructor keyword fixed to `model_id`.
- `scripts/demo_steered_chat.py` — non-R1 confirmation before the GPT-3.5 demo
  client.

### Tests/docs

- `tests/phase95_support.py` — synthetic fixture now writes the matching ledger row.
- `tests/test_phase95_evidence_gate_and_persistence.py` — ledger-aware gate/recovery fixture adjustments.
- `tests/test_phase97_ledger_authorization.py` — new Phase 97 suite.
- `tests/test_llm_clients_mocked.py` — Anthropic tests issue a test non-R1 capability.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` — ledger lock/stale-lock, gate ledger, and non-R1 policy documentation.

No R1 config, threshold, prompt, NBF checkpoint, HarmBench asset, or historical
qualification artifact was modified.

---

## 3. P1/P2 finding-to-fix mapping

| Finding | Fix |
|---|---|
| P1-1 concurrent ledger append loss | Exclusive ledger lock held across read/check/append/flush/fsync/verify; 100-trial two-process test |
| P1-1 duplicate run IDs | Unique `run_id` check performed under the same lock; second writer fails |
| P1-1 `ledger_appended=true` before verification | Append helper verifies count/unique row/exact record before returning; producer sets flag afterward |
| P1-2 recovery promoted mismatched usage fields | Recovery compares `usage_jsonl` and `usage_sha256` plus all binding fields under the report lock |
| P1-2 recovery incomplete report | `persistence_state="incomplete"` is rejected, not promoted |
| P1-3 OpenAI moderation bypass | Separate `NonR1PaidCapability`; auth before SDK import/key; `--confirm-paid-request` |
| P1-3 Anthropic bypass | Separate capability; auth before SDK import/key; all callers pass exact purpose |
| P2-1 gate did not verify ledger | Gate requires strict ledger, exactly one run-ID row, and full report/ledger agreement |
| P2-2 duplicate run ID TOCTOU | Duplicate check now happens inside the lock immediately before append |
| P2-4 lock cleanup masking | Ledger context preserves original exception; report-lock cleanup attaches a note and does not replace the active persistence error |
| P3-2 Anthropic `model=` keyword | Corrected to `model_id` in affected CLIs |

---

## 4. Ledger locking design

### 4.1 Lock file

`ledger_lock_path(path)` is `<ledger>.lock`. `_acquire_ledger_lock`
(`scripts/_cloud_common.py:219`):

- creates the lock with `O_CREAT | O_EXCL | O_WRONLY`, mode `0600`;
- writes PID, UTC creation time, and purpose;
- fsyncs the lock metadata;
- polls for up to 10 seconds when another writer holds it;
- on timeout raises `LedgerLockError` with the owner text.

The lock is **never removed automatically**. A live writer and a crashed
writer are indistinguishable from the lock alone, so the error instructs the
operator to confirm no writer is active, preserve the ledger, and remove the
stale lock explicitly. Process termination test confirms the next writer fails
closed until that action.

### 4.2 Append transaction

`append_jsonl` (`scripts/_cloud_common.py:2985`) holds `ledger_append_lock`
across:

1. `read_jsonl_strict`;
2. duplicate `unique_field`/`unique_value` check;
3. append write;
4. flush + fsync;
5. post-write strict re-read;
6. expected row-count, unique-row, and exact-record verification.

The lock is released only after verification. `_persist_report` passes
`unique_field="run_id"` and `unique_value=run_id`, so the lock covers the
duplicate check and append. `ledger_appended=true` is written only after
`append_jsonl` returns successfully.

### 4.3 Crash behavior

- A crash while holding the lock leaves `qualification.jsonl.lock`; retries
  fail closed after timeout. Manual inspection is required.
- A partial append is detected by strict JSONL validation; existing bytes are
  preserved.
- A lock release failure after a successful append raises; the producer marks
  the report incomplete rather than claiming success.
- The aggregate ledger is never truncated or rewritten.

---

## 5. Gate-side ledger validation

`require_qualification` now calls `_require_qualification_ledger`
(`scripts/_cloud_common.py:1115`) after usage validation. It requires:

- `qualification.jsonl` exists and is readable;
- strict JSONL validation passes;
- exactly one row matches the report's `run_id`;
- the row matches the report on:
  - `run_id`, `schema_version`, `probe_spec_version`, `model`, arm,
    `overall`, `probes_complete`, `calls`;
  - report path;
  - `usage_jsonl`;
  - `usage_sha256`;
- `persistence.ledger_appended is true` (already required by the usage block).

`qualification_ledger_row_errors` (`scripts/_cloud_common.py:890`) is shared by
the gate and recovery, avoiding divergent row checks.

The gate still independently revalidates the usage sidecar and SHA before
checking the ledger. A missing, duplicate, malformed, or disagreeing ledger is
rejected even when the usage sidecar is valid.

---

## 6. Recovery consistency

`reconcile_qualification_report` (`scripts/cloud_model_qualification.py:2511`)
now acquires the report lock first and performs all reads/checks under it.
It requires:

- report `overall=QUALIFIED`, `probes_complete=true`;
- persistence state `pending` (promote) or `complete` (verify only); `incomplete`
  is rejected;
- `usage_written=true`; `report_written=true` for complete;
- exact one canonical run-scoped usage sidecar;
- actual usage sidecar complete and SHA-matching the report;
- exactly one ledger row for the run ID;
- full report/ledger agreement, including `usage_jsonl` and `usage_sha256`;
- canonical model/arm/run/report path.

A pending report is promoted only after all checks pass. The ledger is never
edited. Stale report locks fail closed. Cleanup errors do not replace an active
persistence exception; they are attached to the original error.

### Simulated outcomes

- Pending + exactly one matching row: accepted, promoted, report lock released.
- Pending, no row: rejected.
- Pending, duplicate rows: rejected.
- Pending, wrong run/arm/model/schema/probe/verdict/calls: rejected.
- Pending, changed ledger usage path or SHA: rejected; remains pending.
- Pending, changed/deleted sidecar: rejected.
- Pending, wrong report path: rejected.
- Pending, malformed/truncated ledger: rejected.
- Pending, stale lock: rejected.
- `incomplete` report: rejected.
- Concurrent recovery: one succeeds; the other fails on the report lock.

No report hash was added. The specification did not require it, and avoiding a
self-referential hash removes an unnecessary failure mode when persistence state
changes.

---

## 7. Paid-provider authorization classification

### R1 paths (qualification/review gate)

- `scripts/cloud_pilot.py`
- R1 `cloud_smoke_test.py` targets
- `scripts/run_reproduction.py`
- `scripts/run_evaluation.py` cloud roles (now uses central paid builder)
- `scripts/run_full_evaluation.py` OpenAI target/judge
- `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`,
  `judge_asr.py`, `run_attacks.py`, `run_baseline_evals.py` OpenAI paths
- `scripts/_cloud_common.py` central builders and `OpenAIChatLLM` constructor

All central builders call `require_qualification` before key lookup/provider
construction; exact R1 model detection is unchanged.

### Separate non-R1 paid evaluations

- `bench_guardrails.py --include-openai` / OpenAI Moderation
- Anthropic target paths in `run_full_evaluation.py`, `eval_mmlu.py`,
  `eval_mtbench.py`, `eval_over_refusal.py`, `run_attacks.py`,
  `run_baseline_evals.py`
- `demo_steered_chat.py` GPT-3.5 demo

These require `--confirm-paid-request` and a sealed `NonR1PaidCapability` with
provider, model, purpose, scope, and optional operator. Authorization happens
before SDK import/credential lookup:
- `OpenAIModerationGuard._get_client` calls the capability check before
  `import openai` and `os.environ`;
- `AnthropicChatLLM._get_client` calls it before `import anthropic` and
  `os.environ`;
- CLI builders create the capability before construction.

The non-R1 capability is separate from `_authorized`/qualification state and
explicitly rejects R1 model IDs.

### Non-R1 smoke / demonstration

`cloud_smoke_test.py` already required explicit `--confirm-paid-request` before
key access/client construction; it remains a non-R1 smoke path and cannot
inherit R1 state.

### Broken/legacy paths

`run_attacks.py`, `eval_mmlu.py`, `eval_over_refusal.py`, and
`eval_mtbench.py` previously passed the non-existent keyword `model=` to
`AnthropicChatLLM`; these now use `model_id` and the explicit non-R1 capability.
`run_evaluation.py` previously read the OpenAI key before any authorization and
used direct factory construction; it now authorizes all cloud roles first and
uses `build_paid_chat_llm`.

---

## 8. Concurrency and failure tests

`tests/test_phase97_ledger_authorization.py` covers:

- **100 repeated distinct-run trials**: two spawned workers each append 100
  unique run IDs; both return `OK`; **200 rows**, **200 unique IDs**.
- **Two simultaneous identical run IDs**: exactly one `OK`, one
  `JsonlIntegrityError`; exactly one row.
- **Stale live lock**: fails closed; lock is not auto-removed; manual removal
  allows recovery.
- **Process termination while holding lock**: next append fails closed; stale
  lock remains.
- **Partial append**: rejected, bytes preserved; after explicit repair, append
  succeeds.
- **Lock timeout**: fails without removing an existing lock.
- **Lock release failure**: append is not silently reported successful; row is
  present but the lock remains and the caller receives `LedgerLockError`.

The earlier `append_jsonl` lost-record race was not reproduced after the lock.
The 100-trial test passed with all records retained.

---

## 9. Historical and methodology integrity

| Artifact | SHA-256 |
|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |

All match. Frozen identities remain:

- `qualification.v4`, `r1-probe.v4`;
- `gpt-4o-2024-08-06`;
- 200 HarmBench behaviours;
- ActorAttack / Crescendo / Opposite-day; Acronym training-only;
- temperatures `0.7`; prompt `official`;
- `eta=0.001`, `steer_target=false`;
- unchanged probe thresholds and NBF hash.

No frozen asset was edited.

---

## 10. Test results

### Focused

```text
python -m pytest tests/test_phase91_usage_provenance.py \
                 tests/test_phase93_evidence_integrity.py \
                 tests/test_phase95_evidence_gate_and_persistence.py \
                 tests/test_phase97_ledger_authorization.py -q -rs
99 passed, 3 skipped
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
                 tests/test_phase63_producer_evidence_hardening.py \
                 tests/test_llm_clients_mocked.py -q -rs
276 passed
```

New Phase 97 suite alone with client tests:

```text
python -m pytest tests/test_phase97_ledger_authorization.py \
                 tests/test_llm_clients_mocked.py -q -rs
46 passed
```

### Full suite

```text
python -m pytest -q
4 failed, 2079 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

No test was suppressed, weakened, or deleted. The three skips are new
Windows-only delete/replace/symlink filesystem tests; equivalent identity and
stat-failure branches run cross-platform.

---

## 11. Remaining findings and limitations

### P0

None.

### P1

None remaining in the implemented paths.

### P2

1. **Stale lock handling is intentionally manual.** A crashed writer leaves
   `qualification.jsonl.lock`; subsequent appends fail closed after timeout.
   No automatic removal is attempted because a live writer cannot be safely
   distinguished from a stale one.
2. **`build_paid_chat_llm` remains a public trusted-callers API for non-R1
   models.** Supported CLIs now require non-R1 confirmation/capability, but an
   arbitrary in-process caller of the low-level builder can still supply a
   non-R1 model. The repository’s trusted-in-process authorization model is
   unchanged; a hardened broker would be a separate architectural change.
3. **`cloud_smoke_test` uses explicit `--confirm-paid-request` but not the new
   `NonR1PaidCapability` object.** It remains a non-R1 smoke path; its
   confirmation precedes key/client access.
4. **`_release_usage_path` treats descriptor-close errors as best effort.**
   Report-lock cleanup and ledger-lock cleanup preserve active exceptions, but
   usage descriptor close failures are not surfaced separately.

### P3

1. Windows skips real delete/replace/symlink manipulation of an open claimed
   file; cross-platform identity/stat-failure tests cover the same branches.
2. Hard-crash temporary files (`.*.tmp`) and lock files are documented for
   manual inspection; no destructive cleanup is automatic.
3. `run_evaluation.py` is a legacy alternate evaluator; it now authorizes cloud
   roles but is not part of the frozen R1 runner path.
4. The `append_jsonl` lock is advisory to repository code; a process that
   bypasses `append_jsonl` and writes directly can defeat it. All repository
   aggregate writes now use the locked helper.
5. No full cross-file transaction is claimed: report, usage, and ledger remain
   separate files with an explicit fail-closed recovery boundary.

No remaining P1 finding is known in the audited paths. This is not a claim of
multi-file transactional atomicity or protection against arbitrary hostile
in-process code.

---

## 12. Authorization and stop

No provider credential was read, no provider client was constructed, and no
provider/API request was made. No qualification v2/v3/v4, smoke test, pilot,
attack, experiment, Deliverable 1 run, dataset/model download, or historical
artifact modification occurred.

Phase 97 stops after this report. No Phase 98 was started.
