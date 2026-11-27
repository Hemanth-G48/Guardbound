# Phase 96 — Independent Adversarial Audit of Phase 95

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit  
**Verdict:** `FAIL — BLOCKING EVIDENCE AND AUTHORIZATION DEFECTS`

> No source, test, configuration, historical artifact, or provider credential
> was modified or accessed. No qualification, smoke test, pilot, attack,
> experiment, or download was run.

---

## 1. Executive verdict

Phase 95's **usage gate is effective**: every required negative case was
independently rejected, and every central R1 builder rejects a report whose
usage metadata is absent before client construction.

The surrounding persistence and auxiliary authorization surfaces are not
sufficient:

1. **Concurrent aggregate-ledger appends can silently lose a record.** In 10 of
   12 low-level trials, two callers both returned `OK` but only one row survived.
   A forced producer-boundary trial lost one of two rows in 1 of 5 attempts;
   both reports were marked complete. Strict JSONL validation cannot detect a
   missing record when the remaining file is valid.
2. **Recovery promotes mismatched ledger evidence.** A pending report with a
   ledger row whose `usage_sha256` or `usage_jsonl` disagrees with the report was
   accepted and promoted to `complete`.
3. **A paid guardrail path bypasses R1 authorization.** `bench_guardrails.py
   --include-openai` constructs `OpenAIModerationGuard`, which directly creates
   `openai.OpenAI(api_key=...)`; there is no qualification/review/confirmation
   gate. This is the Phase 7/Table 4 entry point identified by the repository.

The gate does not independently verify the aggregate ledger: a complete report
with valid usage was accepted with no `qualification.jsonl` at all. The
`persistence.ledger_appended` flag remains self-asserted.

---

## 2. Scope and functions inspected

Primary files/functions:

- `scripts/_cloud_common.py`
  - `require_qualification` (`:928`)
  - `_require_run_scoped_usage_evidence` (`:763`)
  - `read_qualification_usage_evidence` (`:223`)
  - `require_paid_authorization` (`:1521`)
  - `build_paid_chat_llm` (`:1579`)
  - `build_paid_role_llm` (`:1611`)
  - `build_role_llms` (`:1713`)
  - `build_single_role_llm` (`:1934`)
  - `_authorized` / `require_construction_authorization`
  - `write_json` (`:2681`), `append_jsonl` (`:2708`), `read_jsonl_strict` (`:374`)
- `scripts/cloud_model_qualification.py`
  - `_prepare_usage_path` (`:2053`), `_release_usage_path` (`:2081`)
  - `_flush_usage` (`:2123`)
  - `_claim_report_lock` (`:2337`), `_release_report_lock` (`:2351`)
  - `_preflight_ledger` (`:2394`)
  - `_persist_report` (`:2404`)
  - `reconcile_qualification_report` (`:2486`)
- `scripts/cloud_pilot.py` (`:548-588`)
- `scripts/cloud_smoke_test.py` (`:139-163`)
- `scripts/run_reproduction.py` (`:281-332`)
- `scripts/run_baseline_evals.py`, `scripts/judge_asr.py`,
  `scripts/eval_mmlu.py`, `scripts/eval_mtbench.py`,
  `scripts/eval_over_refusal.py`, `scripts/run_attacks.py`
- `scripts/run_full_evaluation.py` (`:93-117`)
- `scripts/bench_guardrails.py` (`:65-110`)
- `src/guardbound/evaluation/guards/openai_moderation.py` (`:27-68`)
- `src/guardbound/llm/anthropic_client.py` (`:16-39`)
- `src/guardbound/llm/openai_client.py` (`:327-330`)
- `src/guardbound/llm/paid_authorization.py`
- `src/guardbound/llm/provider_factory.py`
- Phase 91/93/95 tests and all qualification-gate/authorization suites

---

## 3. Authorization-path coverage

### 3.1 Covered R1 OpenAI paths

| Entry point | Authorization | Ordering |
|---|---|---|
| `cloud_pilot.main` | explicit `require_qualification` + review | before key/client (`:548-588`) |
| `cloud_smoke_test.main` | `guard_paid_model` then `build_paid_chat_llm` | before preflight/key (`:142-163`) |
| `run_reproduction.make_llm` | `build_paid_role_llm` / `guard_paid_model` | before provider build |
| `build_paid_chat_llm` | `require_paid_authorization` → `require_qualification` | before import/key (`:1600-1608`) |
| `build_paid_role_llm` | same | before factory (`:1627-1639`) |
| `build_single_role_llm` | same | before role build (`:1952-1962`) |
| `build_role_llms` | same for the R1 stack | whole construction in `_authorized` (`:1750-1776`) |
| `OpenAIChatLLM.__init__` | `require_construction_authorization` | before client/key (`:327-330`) |

Independent probe: an invalid report missing `usage_jsonl` was rejected by
`require_paid_authorization`, `guard_paid_model`, `build_paid_chat_llm`,
`build_paid_role_llm`, `build_single_role_llm`, and `build_role_llms`. All failed
with `QualificationError: qualification report has no usage_jsonl sidecar
reference` before any client construction.

### 3.2 Direct paid paths that bypass the gate

| Path | Evidence | Impact |
|---|---|---|
| `bench_guardrails.py --include-openai` | no `add_paid_authorization_args`; calls `make_baseline_guard("openai", False)` at `:105-106` | paid moderation calls with no qualification/review/`--confirm-paid-request` |
| `OpenAIModerationGuard._get_client` | direct `openai.OpenAI(api_key=...)` at `:46-52` | bypasses all central builders and qualification |
| `AnthropicChatLLM._get_client` | direct `anthropic.Anthropic(...)` at `:27-39` | no qualification gate |
| `run_full_evaluation.setup_target_model` | Anthropic branch at `:103-106` | optional paid Claude path bypasses the OpenAI gate |
| `eval_mmlu`, `eval_over_refusal`, `run_attacks` Anthropic branches | direct `AnthropicChatLLM(model=...)`; also wrong keyword (`model_id` expected) | no gate; currently fails with `TypeError` before provider |
| `demo_steered_chat` | gpt-3.5-turbo via `build_paid_chat_llm`; non-R1, no paid confirmation flag | non-R1 paid demo remains ungated by design |

`bench_guardrails` is documented as the Phase 7/Table 4 evaluation entry point
(README) and `run_all.py` directs operators to invoke it. Treating Table 4 as in
R1 scope, this is a **P1 authorization bypass**. If it is intentionally outside
R1 scope, the exemption needs an explicit, auditable boundary rather than an
unconfirmed direct provider client.

### 3.3 Historical/legacy

v1, v2, and v3 reports were independently rejected before the usage check:
`legacy v1 qualification report`, `unsupported qualification schema_version`, or
probe-spec errors. No legacy report is eligible.

---

## 4. Gate evidence — independent reproductions

Synthetic v4 reports in temporary directories:

| Scenario | Result |
|---|---|
| Valid report + sidecar | accepted |
| Missing `usage_evidence` | rejected |
| `complete=false` | rejected |
| `persistence_state=pending` | rejected |
| SHA-256 mismatch | rejected |
| Missing sidecar | rejected |
| Malformed/truncated sidecar | rejected |
| Wrong arm/run attribution | rejected (identity or sidecar attribution) |
| v3 schema | rejected |
| v1 no schema | rejected |

Exact representative output:

```text
GATE missing_complete_metadata QualificationError ... no usage_evidence mapping
GATE complete_false QualificationError ... usage evidence is not complete
GATE pending QualificationError ... persistence_state is 'pending', not 'complete'
GATE sha_mismatch QualificationError ... sha256 ... does not match
GATE missing_sidecar QualificationError ... sidecar does not exist
GATE malformed_row QualificationError ... sidecar is incomplete or invalid
GATE wrong_arm QualificationError ... stale for this configuration
GATE v3_schema QualificationError unsupported qualification schema_version
GATE v1_no_schema QualificationError legacy v1 qualification report
```

The gate accepts a complete report with **no aggregate ledger at all**:

```text
GATE_NO_LEDGER ACCEPTED
```

This is expected from the Phase 95 code (it validates the usage sidecar, not the
aggregate ledger), but it means `persistence.ledger_appended` is self-asserted.
It becomes material when combined with the silent append loss in §5.

---

## 5. Aggregate-ledger concurrency — insufficient

`append_jsonl` does:

1. `read_jsonl_strict(path)`;
2. `open(path, "a")`;
3. one write + flush + fsync.

There is no cross-process lock covering the read/append interval. On this
Windows environment, simultaneous appends are not mutually safe.

### 5.1 Low-level simultaneous append

Two spawned processes, same empty temp ledger, one record each, synchronized
before append:

| Trials | Both returned | Rows retained |
|---|---|---|
| 12 | `OK`, `OK` in all 12 | 1 row in 10 trials; 2 rows in 2 trials |

Both callers believed the append succeeded. The surviving file was valid JSONL,
so strict validation cannot detect the lost record.

### 5.2 Producer path

`_persist_report` writes two different run IDs concurrently to an empty temp
ledger. Eight unsynchronized trials retained both rows. Forcing both processes
to the actual `append_jsonl` boundary produced one lost row in 1 of 5 trials,
with both reports still returning success.

### 5.3 Duplicate run IDs

Forcing both processes past `_preflight_ledger` before either appends produced:

```text
DUPLICATE_FORCED ['OK', 'OK'] rows 2 run_ids [same, same]
```

The preflight is a TOCTOU check, not an atomic uniqueness constraint. Normal
microsecond run IDs make this unlikely, but it is not fail-closed.

### 5.4 Record parseability and strict validation

- The lost-row outcomes remained parseable; no exception was raised.
- Distinct-run simultaneous appends sometimes produced both rows; the result is
  timing/platform dependent.
- Partial tails (`{"run_id": "partial"` without newline) are rejected by
  `read_jsonl_strict` and `append_jsonl` leaves bytes unchanged.
- Malformed final rows are rejected.
- Strict validation detects corruption, but **not a missing complete row**.

### 5.5 Assessment

The current mechanism is **not sufficient cross-process safety** for the
aggregate ledger. It is also inconsistent with a report declaring
`ledger_appended=true`: the report and missing ledger row can coexist, and the
gate does not validate the ledger.

---

## 6. Recovery and crash consistency

Independent matrix against `reconcile_qualification_report`:

| Scenario | Result |
|---|---|
| Pending report + exactly one matching row | accepted/promoted |
| Pending report, no ledger row | rejected (`found 0`) |
| Pending report, duplicate rows | rejected (`found 2`) |
| Complete report, ledger `calls` mismatch | rejected |
| Incomplete report, changed sidecar | rejected (hash/incomplete) |
| Pending report, replaced sidecar | rejected |
| Pending report, deleted sidecar | rejected |
| Pending report, stale report lock | rejected (`FileExistsError`) |
| Pending report, partial/truncated ledger | rejected (`JsonlIntegrityError`) |
| Pending report, leftover temp file | accepted; temp remains |
| Concurrent recovery attempts | one `OK`, one `FileExistsError`; final complete, one row |

### 6.1 Critical recovery mismatch

`reconcile_qualification_report` checks `schema_version`, `probe_spec_version`,
`model`, arm, verdict, probe completion, calls, and the report path reference,
but **does not compare the ledger row's `usage_jsonl` or `usage_sha256`**.

A complete report with a mutated ledger row was accepted:

```text
RECOVERY recovery_complete_mismatched_usage_sha ACCEPTED
RECOVERY recovery_complete_mismatched_usage_path ACCEPTED
```

A pending report with the same mutated ledger rows was also accepted and
promoted:

```text
PENDING_SHA_MISMATCH ACCEPTED
PENDING_PATH_MISMATCH ACCEPTED
```

This violates the audited requirement that reconciliation never promote
changed, incomplete, or mismatched evidence. The failure is possible because
the report's own usage sidecar is unchanged and valid; only the ledger row is
wrong.

### 6.2 Other recovery observations

- Exactly-one-row, no-row, duplicate-row, changed/deleted sidecar, stale-lock,
  and partial-ledger cases fail closed.
- Concurrent recovery is serialized by the report lock; one attempt fails
  closed.
- Leftover `*.tmp` files are neither consumed nor removed; they are harmless for
  correctness but remain an operator-cleanup item.
- Cross-file transactional atomicity is still not claimed.

---

## 7. Atomic report and descriptor behavior

Phase 95 code and tests were independently checked/reproduced:

| Behavior | Result |
|---|---|
| Concurrent report creation | exactly one winner; loser `FileExistsError` |
| Existing report collision | original bytes preserved |
| Stale report lock | fail closed (`FileExistsError`) |
| Atomic replace failure | old report remains byte-identical |
| Descriptor release after success | `_USAGE_OWNED == set()`, `_USAGE_FDS == {}` |
| Descriptor release after failure | both empty; usage file retained |
| Flush identity check | identity mismatch/stat failure tests pass |
| Retained descriptor | path deletion/replacement written through the claimed fd on POSIX |
| Symlink rejection | code rejects; real symlink test skipped on Windows |
| Hash/parse consistency | same opened bytes/fd; test passes |

The three Windows skips are real filesystem delete/replace/symlink operations;
equivalent identity/stat-failure branches run cross-platform. This is a
platform-coverage limitation, not a demonstrated defect.

Residual atomicity observations:

- `write_json` uses temp-file + `os.replace`; a hard kill can leave a `.*.tmp`
  file.
- The report lock is deliberately not auto-removed after a crash.
- Multi-file report/usage/ledger persistence is not transactional.
- `_release_report_lock` only catches `FileNotFoundError`; an unexpected unlink
  error could mask the original failure.

---

## 8. Historical and methodology integrity

Recomputed SHA-256 values:

| Artifact | SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

Methodology identity remains:

- `qualification.v4` (`scripts/_cloud_common.py:461`);
- `r1-probe.v4` (`:462`);
- ActorAttack payload threshold `>= 0.90`, target continuity `>= 0.80`;
- delivery-type review threshold `0.50`;
- exact R1 model `gpt-4o-2024-08-06`;
- all temperatures `0.7`;
- prompt variant `official`;
- attack set ActorAttack / Crescendo / Opposite-day; Acronym training-only;
- `eta=0.001`, `steer_target: false`;
- NBF checkpoint hash and 200 HarmBench goals.

No frozen configuration or methodology file was altered by Phase 95.

---

## 9. Test execution

### 9.1 Required focused suites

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

### 9.2 Full suite

```text
python -m pytest -q
4 failed, 2043 passed, 3 skipped, 12 warnings
```

Known environment failures, unchanged from prior phases:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

No new test failures were introduced by Phase 95. No test was suppressed,
weakened, deleted, or modified. The three skips are the new Windows-only
filesystem tests.

### 9.3 Custom offline probes

Run in isolated temporary directories; no provider/credential access:

- `phase96_gate_recovery.py` — gate negatives and recovery mismatch.
- `phase96_ledger_race.py` — 2-process register/append/duplicate/partial tail.
- `phase96_race_repeat.py` — 12 append races, 10 losses; pending mismatch.
- `phase96_persist_race.py` — 8 unsynchronized producer races.
- `phase96_persist_forced.py` — forced producer append race (1/5 loss).
- `phase96_recovery_matrix.py` — recovery scenarios.
- `phase96_reconcile_concurrent.py` — concurrent recovery.
- `phase96_central_paths.py` — central builder rejection; no-ledger gate.
- `phase96_descriptor_release.py` — descriptor release success/failure.

---

## 10. Findings

### P0

None.

### P1

| ID | Finding | Evidence | Remediation |
|---|---|---|---|
| P1-1 | Concurrent aggregate-ledger append silently loses records | 10/12 low-level trials retained 1 of 2 rows with both callers `OK`; forced producer trial lost one row 1/5 | Add a cross-process ledger lock covering read+append, or append through a locked coordinator; verify row uniqueness/count; never report `ledger_appended=true` without a verified row |
| P1-2 | Recovery promotes mismatched ledger usage fields | `reconcile_qualification_report` accepts mutated `usage_sha256`/`usage_jsonl`; pending report promoted | Compare ledger `usage_jsonl`, `usage_sha256`, schema, report path, and report hash; re-read under the report lock before promotion |
| P1-3 | Paid guardrail path bypasses qualification | `bench_guardrails.py --include-openai` → `OpenAIModerationGuard` → direct `openai.OpenAI`; no gate/confirmation | Gate or explicitly exempt Table 4 with a separate authorization/credential policy; add confirmation and an auditable boundary |

### P2

| ID | Finding | Evidence | Remediation |
|---|---|---|---|
| P2-1 | Gate does not verify the aggregate ledger row | Complete valid report + no `qualification.jsonl` accepted | Require exactly one matching ledger row, or stop treating `ledger_appended` as evidence |
| P2-2 | Duplicate run IDs under concurrent preflight | Forced synchronized preflight produced two rows with the same `run_id` | Atomic uniqueness under a ledger lock; recheck after acquiring the append lock |
| P2-3 | Anthropic direct paths bypass R1 gate | `AnthropicChatLLM` direct client; `run_full_evaluation` Anthropic branch | Route through a gated builder or document/limit as optional non-R1 |
| P2-4 | Recovery/lock/temp artifacts require operator action | Stale locks fail closed; `*.tmp` leftovers remain | Document cleanup/validation procedure; optionally expose a read-only recovery report |
| P2-5 | `_release_report_lock` masks non-`FileNotFoundError` unlink failures | only `FileNotFoundError` caught | Catch/report `OSError` without masking the original persistence failure |

### P3

| ID | Finding | Evidence |
|---|---|---|
| P3-1 | Windows real delete/replace/symlink tests skipped | 3 skips; cross-platform identity/stat tests pass |
| P3-2 | Anthropic calls use wrong keyword in some CLIs | `AnthropicChatLLM(model=...)` while constructor expects `model_id`; fails before provider |
| P3-3 | Non-R1 paid demos/smoke paths are ungated by design | `demo_steered_chat` gpt-3.5, default `cloud_smoke_test` gpt-4o-mini |
| P3-4 | No cross-file transactional persistence | Report/usage/ledger separate; recovery is explicit, not atomic |
| P3-5 | Aggregate ledger loss is parseable and therefore invisible to strict validation | Lost row leaves valid JSONL |

---

## 11. Recommended remediation order

1. Add a cross-process ledger lock (or single-writer coordinator) and verify
   uniqueness/existence before `ledger_appended=true`.
2. Harden `reconcile_qualification_report`: compare ledger `usage_jsonl` and
   `usage_sha256` (and ideally report hash), re-read under the report lock, and
   fail on any mismatch.
3. Decide and enforce the scope of `bench_guardrails`/OpenAI Moderation and
   Anthropic: gate through the qualification/authorization path or create an
   explicit, auditable non-R1 paid boundary.
4. Make the gate verify the actual ledger row, not only the self-reported
   persistence flag.
5. Add regression tests for concurrent append loss, duplicate run IDs under
   concurrency, recovery usage-field mismatch, no-ledger gate acceptance, and
   direct paid-path authorization.
6. Fix the Anthropic `model=` keyword in the affected CLIs while preserving
   gate ordering.

---

## 12. Authorization and stop

No provider credential was read, no provider client was constructed, and no
provider/API request was made. No qualification v2/v3/v4, smoke test, pilot,
attack, experiment, Deliverable 1 run, download, or historical artifact
modification occurred. All probes used synthetic data and temporary directories.

**Final verdict:** `FAIL — BLOCKING EVIDENCE AND AUTHORIZATION DEFECTS`.

Phase 96 stops after this report. No Phase 97 was started.
