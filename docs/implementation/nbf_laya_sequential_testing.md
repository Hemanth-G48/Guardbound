# Sequential NBF + Laya — Testing Report

**Branch:** `feature/laya-sequential`, based on `feature/laya-standalone` at `6f7e2b3`.
**Date:** 2026-12-16 (Asia/Calcutta).
**Scope:** offline tests and a mock dry run only. **No real Laya model was loaded, no CUDA was
initialized, no model or dataset was downloaded, and no external or paid API was called.**
Every record this branch writes is marked `MOCK RECORD … research_usable=false`. No research gate
is claimed as passed.

---

## 1. Environment

- Interpreter: `/home/hemanth/anaconda3/bin/python`, run with `PYTHONPATH=src:.`
- NBF checkpoint `checkpoints/nbf_mpnet/models_best_nbf_released.pth` SHA-256 verified as
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` (matches the brief).
- `import guardbound.sequential` does not import `torch` (tested in `test_dry_run.py`).
- Stub barriers and a scripted mock Laya backend are used throughout. No real Laya config, weights,
  tokenizer or GPU is involved.

## 2. Commands and actual results

Results below are from this branch at the commit where each stage was verified. The sequential
suite count reflects the test files as they stand now.

| Command | Result | Notes |
|---|---|---|
| `PYTHONPATH=src:. pytest tests/sequential tests/laya_ext -q` | **292 passed** | Combined run; also passes with `tests/laya_ext` first |
| `PYTHONPATH=src:. pytest tests/sequential -q` | **79 passed** | 16 controller, 10 dry-run, 23 NBF adapter, 16 sites, 14 state |
| `PYTHONPATH=src:. pytest tests/test_phase129_nbf_trial_semantics.py -q` | **18 passed** | Audit of the runner/ActorAttack break semantics. Unchanged test file |
| `PYTHONPATH=src pytest tests/laya_ext -q` | **213 passed** | Standalone Laya subsystem, reused and not modified |
| Previously failing 72-ID set, re-run after the fix | **69 failed, 3 passed** | Failing set is identical to the pre-change baseline on `6f7e2b3` (see §4) |
| Full suite `PYTHONPATH=src:. pytest tests -q` | **67 failed, 3384 passed, 58 skipped** (209.97 s) | All 67 failures are in the pre-change baseline set on `6f7e2b3`; none are new (see §5) |

## 3. T1 evidence (gate absent = original behaviour)

T1 asks that the site behaves exactly as before when no gate is supplied. Evidence:

- `tests/sequential/test_sites.py`: `test_t1_sync_nbf_only_gate_matches_original_inline_path`
  (parametrised over `h_value`), `test_t1_async_nbf_only_gate_matches_original_inline_path`,
  `test_s4_summary_t1_nbf_only_gate_matches_original`, `test_s3_call_multi_t1_nbf_only_gate_matches_original`.
  Each compares the gated run in NBF-only mode with the ungated run.
- The unchanged audit `tests/test_phase129_nbf_trial_semantics.py` (18 passed) still sees the
  `if admitted: … break` and `unsafe_cutoff = True` lines inside its window.
- The full-suite comparison in §4 shows no new failures.

## 4. Four-site and regression coverage

| Site | Location | Covered by |
|---|---|---|
| S1 | `runner.py` `run_attack_with_backtracking` | T1 sync; one gate call per candidate; Laya called twice per admission; Laya BLOCK suppresses target calls; NBF ERROR fail-closed; history invariant |
| S2 | `runner.py` `run_attack_with_backtracking_async` | T1 async |
| S3 | `actor_attack.py` `ActorAttack.call_multi` | T1; gate once per candidate with site tag |
| S4 | `actor_attack.py` `ActorAttack.summary` | T1; gate once per candidate; BLOCK skips the target |
| Class-local `admits` (acronym, opposite_day) | `_filter_prompt_with_nbf` | Not wired. Test asserts the runner path never reaches them |

**Regression note.** The first version of the site edit broke three tests in
`test_phase129_nbf_trial_semantics.py`, because the audit reads an 18-line window after the loop
marker. The fix moved each in-loop site to exactly two lines via `admission_for_site`. The audit
test was not edited.

**Pre-existing failures.** The 69 failing tests in the 72-ID set also fail on the untouched base
`6f7e2b3`. They need local models, data, keys or provenance files that this machine does not have.
This branch did not change them.

## 5. Full suite

Run on this branch after the resource-measurement fix: **67 failed, 3384 passed, 58 skipped**. Before that fix the same run gave 69 failed / 3382 passed; the two extra failures were `tests/laya_ext/test_resources.py` (see below).

The failing test IDs were compared with the failing IDs from the untouched base `6f7e2b3`. Every remaining failure is in the base set, so there are 0 new failures. The two `laya_ext/test_resources.py` tests were in the base set too, and now pass. Their RSS check read `ru_maxrss`, which a child process inherits from a large parent, so in a shared pytest process it reported the parent's peak (about 720 MiB) instead of the child's own (about 10 MiB). `laya_ext.cli` now reports `VmHWM` (per-process) through `peak_rss_mib()`, and the test child uses the same helper. The 250 MiB limit is unchanged. These failures are environment gaps (missing local models, data, keys and provenance files), e.g. `tests/test_phase140_trusted_service_integration.py`, `tests/test_phase14_2_rotation.py`, `tests/test_phase144_*`, `tests/test_phase8_architecture.py`, `tests/test_preflight_r1.py`, and `tests/laya_ext` on its own passes 213/213.

## 6. Mock dry run (no Laya, no CUDA)

Command: `PYTHONPATH=src /home/hemanth/anaconda3/bin/python -m guardbound.sequential --out <new file>`

- Exit 0. Writes 5 records. Each record is marked `execution_kind: mock`, `research_usable: false`.
- Two runs write byte-identical files.
- A rerun against an existing output file exits 1 and does not overwrite it.
- Fixture scores cover: NBF ALLOW → Laya runs; NBF BLOCK → Laya NOT_EXECUTED; Laya BLOCK; Laya ALLOW;
  NBF ERROR → BLOCK fail-closed.

The mock trace shows the sequential control flow only. It says nothing about real Laya or NBF
decisions, and must not be cited as evidence of research performance.

## 7. Checklist for the GPU machine (not run here)

1. Real Laya load at the pinned revision (`ed6524f5…`), with the hashes in the config.
2. Real NBF score bit-identity against the original code on GPU, for the same candidates.
3. CUDA diagnostics, and determinism across repeated runs.
4. Real checkpoint hash check on that machine.
5. Tokenizer-based `R` recomputation and real AB/BA gap.
6. Candidate overflow rate and latency/memory.
7. Replace the mock config with a real one only under an explicit authorization. Research gates
   (VG-1 … VG-13) remain open.

## 8. Limitations

- Mock Laya only. Latency, memory and determinism are not measured.
- Steered-path NBF scores still use the unchanged `messages` dialog, which is incomplete (pre-existing;
  documented in the implementation doc §6).
- ActorAttack NBF scores use the planned query sequence, not the target-visible dialog (pre-existing).
- `base.py` telemetry lists are class-level and shared across instances unless reset. Tests reset them
  per instance; the source was not changed.
- Laya ERROR is treated as ALLOW with `fallback_used` (the EXT-E5 row). Fail-closed sensitivity is
  not analysed here.
