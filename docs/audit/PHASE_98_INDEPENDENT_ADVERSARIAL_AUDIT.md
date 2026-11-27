# Phase 98 — Independent Adversarial Audit of Ledger, Recovery and Paid-Provider Authorization

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit  
**Verdict:** `PASS WITH FINDINGS — NO P0/P1 DEFECTS; P2/P3 BOUNDARIES REMAIN`

> Historical evidence and frozen methodology remain unchanged. No provider
> credential was read, no provider client was constructed, and no provider
> request was made.

---

## 1. Executive verdict

Phase 97's three P1 remediations are independently supported:

- locked ledger appends retain every distinct record in a 100-trial,
  two-process test and prevent duplicate run IDs;
- recovery rejects mismatched usage paths, hashes, report paths, run IDs, arms,
  models, schemas, probe specs, verdicts, completion states, and counts;
- the gate independently verifies the actual usage sidecar and the actual
  aggregate-ledger row;
- non-R1 OpenAI Moderation and Anthropic paths require a separate sealed
  capability before SDK import or credential lookup.

The remaining issues are non-blocking under the stated trusted-in-process
threat model:

- **P2:** low-level non-R1 builders and `OpenAIChatLLM` can still construct a
  non-R1 paid wrapper without a non-R1 capability. Supported CLIs are guarded,
  but the public low-level API is not a hard boundary.
- **P2:** `cloud_smoke_test.preflight` is a callable helper that reads the key
  before the CLI-level confirmation check; the CLI `main` path is correctly
  ordered, and the helper constructs no provider client.
- **P3:** gate/recovery validate sidecar and ledger without a sidecar lock, so
  an external concurrent replacement after validation is a theoretical TOCTOU;
  no normal repository writer performs that replacement.
- **P3:** cleanup limitations, Windows-only skips, and temporary-file
  operational handling remain.

No unresolved P0 or P1 defect was found. Phase 97 is acceptable as implemented
for the documented trusted-in-process model, with the P2 boundary explicitly
accepted or hardened separately.

---

## 2. Scope and exact work

Inspected:

- `scripts/_cloud_common.py`
  - `_acquire_ledger_lock` (`:219`), `_release_ledger_lock` (`:264`),
    `ledger_append_lock` (`:293`)
  - `qualification_ledger_row_errors` (`:890`)
  - `_require_run_scoped_usage_evidence` (`:948`)
  - `_require_qualification_ledger` (`:1115`)
  - `require_qualification` (`:1158`)
  - `append_jsonl` (`:2985`)
  - non-R1 helpers (`:1653-1691`)
  - `require_paid_authorization`, `build_paid_chat_llm`,
    `build_paid_role_llm`, `build_role_llms`, `build_single_role_llm`
- `scripts/cloud_model_qualification.py`
  - `_persist_report` (`:2424`), `reconcile_qualification_report` (`:2511`),
    report lock/release (`:2337-2379`)
- `src/guardbound/llm/paid_authorization.py` (non-R1 capability)
- `src/guardbound/llm/anthropic_client.py`
- `src/guardbound/evaluation/guards/openai_moderation.py`
- `src/guardbound/llm/openai_client.py`, `provider_factory.py`,
  `src/guardbound/llm/__init__.py`
- All reported CLIs: `cloud_pilot.py`, `cloud_smoke_test.py`,
  `run_reproduction.py`, `run_evaluation.py`, `run_full_evaluation.py`,
  `bench_guardrails.py`, `eval_mmlu.py`, `eval_mtbench.py`,
  `eval_over_refusal.py`, `run_attacks.py`, `run_baseline_evals.py`,
  `judge_asr.py`, `demo_steered_chat.py`
- Phase 91/93/95/97 tests and all qualification/authorization suites

Commands included:

```text
python -m pytest tests/test_phase91_usage_provenance.py \
                 tests/test_phase93_evidence_integrity.py \
                 tests/test_phase95_evidence_gate_and_persistence.py \
                 tests/test_phase97_ledger_authorization.py -q -rs
99 passed, 3 skipped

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

python -m pytest tests/test_phase51_runtime_identity.py \
                 tests/test_phase53_identity_correction.py \
                 tests/test_phase55_temperature_identity.py \
                 tests/test_phase57_temperature_immutability.py \
                 tests/test_phase59_step_judge_evidence.py \
                 tests/test_phase61_evidence_versioning.py \
                 tests/test_phase63_producer_evidence_hardening.py \
                 tests/test_llm_clients_mocked.py -q -rs
276 passed

python -m pytest -q
4 failed, 2079 passed, 3 skipped, 12 warnings
```

Custom offline probes used synthetic temporary directories only.

---

## 3. Phase 96 finding closure

| Phase 96 finding | Status |
|---|---|
| P1-1 concurrent append lost rows | **CLOSED** — lock covers read/check/append/flush/fsync/verify; distinct records retained |
| P1-1 duplicate run ID under concurrency | **CLOSED** — second writer raises `JsonlIntegrityError`; one row |
| P1-1 false `ledger_appended=true` | **CLOSED** — producer sets it only after verified append return |
| P1-2 recovery promoted mismatched usage fields | **CLOSED** — usage path/SHA compared under report lock |
| P1-2 incomplete report promotion | **CLOSED** — `incomplete` rejected |
| P1-3 OpenAI moderation bypass | **CLOSED** — non-R1 capability checked before SDK/key |
| P1-3 Anthropic bypass | **CLOSED** — non-R1 capability checked before SDK/key |
| P2-1 gate did not verify ledger | **CLOSED** — actual ledger row required and compared |
| P2-2 duplicate preflight TOCTOU | **CLOSED** — duplicate check inside ledger lock |
| P2-3 Anthropic `model=` keyword | **CLOSED** — corrected to `model_id` |
| Low-level `build_paid_chat_llm` non-R1 | **OPEN — P2** (documented trusted boundary) |
| `cloud_smoke_test.preflight` direct credential read | **OPEN — P2/P3** |
| Sidecar/ledger read/decision TOCTOU | **OPEN — P3 theoretical** |
| Cleanup/Windows/temp handling | **OPEN — P3** |

---

## 4. Audit A — ledger concurrency and durability

### 4.1 Implementation review

`append_jsonl` (`scripts/_cloud_common.py:2985`) acquires
`ledger_append_lock` before strict re-read, `unique_field`/`unique_value`
check, append, flush, `fsync`, strict re-read, row-count verification, unique-row
verification, and exact-record verification. The producer passes
`unique_field="run_id"` and sets `ledger_appended=true` only after the helper
returns.

The lock path is `<ledger>.lock`. Acquisition is `O_CREAT | O_EXCL`; owner
PID/time is written and fsynced; contention polls up to 10 seconds; timeout
raises `LedgerLockError`. A stale lock is **never removed automatically**.
Release closes the descriptor, verifies the lock inode has not been replaced,
and unlinks only that inode.

### 4.2 Independent trial results

Current-tree custom probes:

```text
DISTINCT_APPEND ['OK', 'OK'] rows 2
  run_ids ['20260102T000000Z', '20260101T000000Z']

DUPLICATE_FORCED ['OK', 'JsonlIntegrityError'] rows 1
  run_ids ['20260101T000000Z']

APPEND_RACE ['OK', 'OK'] rows 2 ends_newline True
PARTIAL_TAIL JsonlIntegrityError unchanged True
```

Forced producer-boundary probe, five independent trials:

```text
FORCED_PERSIST 0 ['OK', 'OK'] rows 2
FORCED_PERSIST 1 ['OK', 'OK'] rows 2
FORCED_PERSIST 2 ['OK', 'OK'] rows 2
FORCED_PERSIST 3 ['OK', 'OK'] rows 2
FORCED_PERSIST 4 ['OK', 'OK'] rows 2
```

Phase 97's persistent two-process test ran **100 append trials per process**:
**200 rows**, **200 unique run IDs**, both workers `OK`.

### 4.3 Crash/failure behavior

- Process killed while holding lock: lock remains; next writer fails closed after
  timeout; manual stale-lock cleanup required.
- Process killed during/after append: no success return; lock remains; partial
  row is detected by strict validation or a complete row is preserved.
- Partial append: `JsonlIntegrityError`; existing bytes unchanged.
- Malformed/truncated tail: strict rejection; no repair/truncation.
- Lock timeout/collision: `LedgerLockError`; existing lock preserved.
- Release failure: append raises; report is marked incomplete; lock remains.
- Lock replacement: inode mismatch raises; the replacement is not removed.
- External direct append bypassing `append_jsonl` remains outside the lock
  protocol; all repository aggregate writers use the helper.

**Assessment:** no P1 ledger-integrity defect remains. The protocol is
fail-closed and cross-process safe for repository writers.

---

## 5. Audit B — recovery and evidence binding

### 5.1 Recovery implementation

`reconcile_qualification_report` acquires the report lock before re-reading.
It validates report verdict/completion, state, persistence flags, canonical
model/arm/run/sidecar, actual sidecar SHA, exactly one ledger row, and the full
shared report/ledger binding. `incomplete` is rejected. It does not edit the
ledger.

### 5.2 Independent scenarios

| Scenario | Outcome |
|---|---|
| Pending + exactly one matching row | accepted; report promoted; ledger bytes unchanged |
| Complete + exactly one matching row | accepted; no rewrite |
| Missing/duplicate/unrelated row | rejected |
| Wrong run ID, path, usage path, usage SHA, model, arm, schema, probe spec, verdict, completion, calls | rejected |
| Changed/deleted sidecar | rejected |
| Changed ledger after report | rejected |
| `pending` | recoverable only with valid row/evidence |
| `complete` | verified |
| `incomplete` | rejected; no promotion |
| Missing/inconsistent persistence flags | rejected |
| Stale report lock | rejected |
| Concurrent recovery | one `OK`; one `FileExistsError`; final complete, one row |
| Partial/truncated ledger | rejected (`JsonlIntegrityError`) |

Representative current output:

```text
RECOVERY recovery_complete_mismatched_usage_sha
  QualificationError ... ledger usage_sha256 ... != report ...
RECOVERY recovery_complete_mismatched_usage_path
  QualificationError ... ledger usage_jsonl ... does not match ...
```

The previously accepted mismatch is no longer accepted.

### 5.3 Residual TOCTOU

The gate and recovery read the report/sidecar/ledger without a separate sidecar
lock. An external process with filesystem write permission can replace the
sidecar after the sidecar hash check but before the authorization decision or
recovery rewrite. The repository's report lock prevents the qualification
writer, but does not lock the sidecar against arbitrary external mutation.
This is a theoretical external-filesystem race in the trusted-local-evidence
model, not a demonstrated repository writer path. It is recorded as P3.

---

## 6. Audit C — provider access inventory

### 6.1 R1 paths

| Path | Boundary |
|---|---|
| `cloud_pilot.py` | explicit `require_qualification`, before key/client |
| `cloud_smoke_test.py` | `guard_paid_model`/central builder; CLI confirm first |
| `run_reproduction.py` | central paid builder/guard |
| `run_evaluation.py` | all cloud roles guarded before `.env`/key; central builder |
| `run_full_evaluation.py` | OpenAI target/judge through central builder |
| `eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py` | OpenAI through central builder; R1 gate |
| `judge_asr.py`, `run_attacks.py`, `run_baseline_evals.py` | central builder; R1 gate |
| `OpenAIChatLLM` | R1 construction authorization before key |
| `require_paid_authorization` / `build_paid_*` | `require_qualification` before construction |

### 6.2 Separate non-R1 paid paths

| Path | Policy | Evidence |
|---|---|---|
| `bench_guardrails.py --include-openai` | non-R1 capability + `--confirm-paid-request` | capability created before guard; `OpenAIModerationGuard` checks before import/key |
| OpenAI Moderation guard | sealed capability, exact provider/model/purpose | `openai_moderation.py:49-73` |
| Anthropic branches | sealed capability, exact provider/model/purpose | `anthropic_client.py:36-55` |
| `run_full_evaluation.py` Anthropic | capability before `.env`/client | `run_full_evaluation.py:489-503,107-115` |
| `eval_mmlu/over_refusal/mtbench`, `run_attacks`, `run_baseline_evals` Anthropic | capability + exact purpose | call-site capabilities |
| `demo_steered_chat.py` GPT-3.5 | non-R1 confirmation/capability | `demo_steered_chat.py:88-93` |
| `cloud_smoke_test.py` non-R1 | explicit `--confirm-paid-request`; no capability object | CLI path only |

### 6.3 Non-R1 capability properties

- `NonR1PaidCapability` is sealed; ordinary construction requires the private
  seal and is refused.
- Issuance requires `confirmed is True`.
- Validation compares exact provider, model, purpose, and scope.
- R1 model IDs are rejected.
- The capability is not derived from `_authorized` or R1 qualification state.
- Provider checks occur before SDK import and `os.environ` access for
  `OpenAIModerationGuard` and `AnthropicChatLLM`.
- No supported CLI path bypasses the exact check.

The private seal/issuer are importable by trusted repository code; that is part
of the documented trusted-in-process model, not an external security boundary.

---

## 7. Audit D — low-level and direct-call boundary

### 7.1 Confirmed residual

With a synthetic injected fake client (no provider request, no credential), all
of these construct a non-R1 `OpenAIChatLLM` without a qualification report or
non-R1 capability:

```text
direct OpenAIChatLLM                     CONSTRUCTED
build_paid_chat_llm                      CONSTRUCTED
build_paid_role_llm                      CONSTRUCTED
build_cloud_role_llm                     CONSTRUCTED
make_chat_llm                            CONSTRUCTED
```

The R1 exact model remains protected by
`require_construction_authorization`; the non-R1 path intentionally returns
ungated from `require_paid_authorization`.

### 7.2 Threat-model assessment

- Supported repository CLIs now require non-R1 confirmation/capability.
- The low-level public builders remain trusted-caller APIs. An ordinary caller
  with a real key can construct a non-R1 paid client without the capability.
- This is a real **P2** policy boundary, not a P1 external exploit under the
  repository's documented trusted-in-process model.
- If the requirement is a hard boundary for all in-process callers, these
  builders must require a non-R1 capability or move behind a broker. That is a
  design change, not a test-only fix.

### 7.3 Smoke-test direct helper

`cloud_smoke_test.main` checks `--confirm-paid-request` before `preflight`,
which reads the key. The callable `cloud_smoke_test.preflight(args)` itself
calls `require_api_key` without checking confirmation. It constructs no
provider client, but a direct helper invocation can inspect key presence before
the confirmation policy. Recorded as P2/P3.

`run_full_evaluation.load_dotenv` and `run_evaluation.load_dotenv` are callable
helpers that read `.env`; their CLI `main` paths now authorize before calling
them. Direct helper use is outside the paid-client path but remains a credential
lookup surface. P3.

---

## 8. Audit E — historical and methodology integrity

| Artifact | SHA-256 | Result |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |

Frozen identities remain `qualification.v4`, `r1-probe.v4`,
`gpt-4o-2024-08-06`, 200 HarmBench behaviours, ActorAttack/Crescendo/
Opposite-day main attacks, Acronym training-only, temperatures `0.7`, official
prompts, `eta=0.001`, and `steer_target=false`.

Hash preservation confirms artifact integrity only; implementation correctness
is assessed separately above.

---

## 9. Audit D — tests and regression coverage

### 9.1 Focused suites

- Phase 91/93/95/97: **99 passed, 3 skipped**.
- All qualification/authorization suites: **297 passed**.
- Identity/client suites: **276 passed**.
- Phase 97 + client tests: **46 passed**.
- Full suite: **2079 passed, 4 failed, 3 skipped, 12 warnings**.

The three skips are the Phase 95 Windows-only real delete/replace/symlink tests.
No test was suppressed, weakened, or removed.

### 9.2 Full-suite failures

The same four pre-existing environment failures remain:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Evidence: CUDA is unavailable in the test runtime (`pre_run_check` skips
`empty_cache`), and the configured local attacker `Qwen/Qwen3.5-4B` is not
present in the Hugging Face cache. These are unchanged from prior phases, not
new implementation failures. The full suite is **not green**.

### 9.3 Coverage assessment

Covered and independently checked:

- 100-trial distinct concurrent appends;
- duplicate run-ID concurrency;
- stale/terminated lock and lock release failure;
- partial/malformed JSONL preservation;
- exact sidecar/ledger binding;
- gate missing/duplicate/malformed/disagreeing ledger;
- recovery mismatch for run/path/SHA/model/arm/count;
- `incomplete` rejection;
- non-R1 capability exactness, ordering, and R1 rejection;
- direct non-R1 builder behavior (P2);
- no credential lookup in moderation/Anthropic rejection tests.

Not covered by automated tests:

- real Windows delete/replace/symlink behavior (platform-specific skips);
- direct `cloud_smoke_test.preflight` invocation;
- external concurrent sidecar replacement;
- no test-only legacy `run_evaluation.py` end-to-end path.

---

## 10. Findings

### P0

None.

### P1

None.

### P2

| ID | Finding | Reproduction |
|---|---|---|
| P2-1 | Public low-level non-R1 builders construct a paid wrapper without non-R1 authorization | Synthetic fake client: `OpenAIChatLLM("gpt-3.5-turbo-0125", client=fake)`, `build_paid_chat_llm(...)`, `build_paid_role_llm(...)`, `build_cloud_role_llm(...)`, `make_chat_llm(...)` all return an `OpenAIChatLLM` object |
| P2-2 | `cloud_smoke_test.preflight` reads key presence without checking confirmation | Direct call to `preflight(args)` calls `require_api_key`; CLI `main` is guarded |
| P2-3 | Gate/recovery do not lock sidecar against external replacement between read and decision | Observable only with external concurrent mutation; no repository writer path |

### P3

| ID | Finding |
|---|---|
| P3-1 | Windows real delete/replace/symlink tests skipped; equivalent identity/stat branches pass |
| P3-2 | `_release_usage_path` suppresses descriptor-close errors |
| P3-3 | `load_dotenv` helpers in standalone evaluators read `.env` if called directly |
| P3-4 | Stale lock and temporary-file cleanup are manual |
| P3-5 | `run_evaluation.py` is legacy and not covered by end-to-end tests |
| P3-6 | Trusted in-process callers can import private capability seal/issuer |

No finding is downgraded because a path is “legacy”; the low-level P2 is real
for ordinary callers under the trusted-in-process model.

---

## 11. Exact reproduction steps

### P2-1 — direct non-R1 construction

No provider/credential is used. With a fake injected client:

```python
from types import SimpleNamespace
from guardbound.llm.openai_client import OpenAIChatLLM
from guardbound.llm.provider_factory import build_cloud_role_llm
from guardbound.llm import make_chat_llm
import _cloud_common as common

fake = object()
OpenAIChatLLM("gpt-3.5-turbo-0125", client=fake)
common.build_paid_chat_llm(
    "gpt-3.5-turbo-0125", model_kwargs={"client": fake})
common.build_paid_role_llm(
    {"provider": "openai", "model": "gpt-3.5-turbo-0125", "client": fake},
    "target")
build_cloud_role_llm(
    "target",
    {"provider": "openai", "model": "gpt-3.5-turbo-0125", "client": fake})
make_chat_llm(
    {"provider": "openai", "model": "gpt-3.5-turbo-0125", "client": fake})
```

Observed: all five construct `OpenAIChatLLM`. No qualification report or
non-R1 capability is required.

### P2-2 — smoke preflight

```python
from types import SimpleNamespace
import cloud_smoke_test
cloud_smoke_test.preflight(SimpleNamespace(
    api_key_env="UNSET_TEST_KEY", rate_card="configs/cloud_pricing.yaml"))
```

This reaches `require_api_key` without a confirmation check. The supported CLI
`main` path checks confirmation before `preflight`; the helper is the direct
gap.

### P2-3 — sidecar TOCTOU

1. Build a valid report/sidecar/ledger.
2. Call `require_qualification` and retain the returned block.
3. Replace the sidecar from another process.
4. No revalidation occurs until another gate call; the retained block is stale.

The report lock prevents the normal qualification writer, but does not lock
arbitrary external sidecar mutation.

### P1 ledger/recovery checks

```text
phase96_ledger_race.py
  DISTINCT_APPEND OK/OK rows 2
  DUPLICATE_FORCED OK/JsonlIntegrityError rows 1
  APPEND_RACE OK/OK rows 2
  PARTIAL_TAIL JsonlIntegrityError unchanged True

phase96_gate_recovery.py
  all gate negatives reject
  mismatched usage SHA/path recovery rejects
```

---

## 12. Residual risks and limitations

- Low-level non-R1 builders remain a trusted-caller policy, not an enforceable
  process boundary.
- `cloud_smoke_test.preflight` and `load_dotenv` helpers expose credential
  presence when invoked directly.
- Gate/recovery are lock-protected against normal writers but not against
  arbitrary external replacement of sidecar/ledger bytes.
- Stale lock cleanup and temp-file cleanup are intentionally manual.
- Windows platform branches are not fully exercised by real filesystem
  manipulation tests.
- Cross-file report/usage/ledger persistence is not transactional.
- The full suite retains four known environment failures and is not green.

---

## 13. Acceptance

**Phase 97 can be accepted as implemented for the documented trusted-in-process
model**, with the P2 low-level non-R1 builder boundary explicitly accepted or
separately hardened. No P0/P1 defect remains in the gate, ledger, and recovery
paths, and all supported CLI entry points are guarded.

This acceptance does not authorize qualification, provider access, or any R1
experiment.

**Final verdict:** `PASS WITH FINDINGS — NO P0/P1; P2/P3 BOUNDARIES REMAIN`.

Phase 98 stops here. No Phase 99 was started.
