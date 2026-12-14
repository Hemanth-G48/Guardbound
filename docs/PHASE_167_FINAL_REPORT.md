# Phase 167 — Final Report

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Branch:** `feature/commandcode-deepseek-glm-integration`
**Mode:** autonomous remediation, offline verification, read-only readiness audit

> **Phase 167 verdict: PARTIAL**
>
> Engineering gate hardening, reproducibility artifacts, dataset metadata repair and
> protocol audit are complete. The scientific experiment remains **NOT READY**
> because qualification v4 is absent/NOT_QUALIFIED, full-experiment authorization
> is absent, and the working tree is not a clean pinned revision.

---

## 1. Executive summary

Phase 167 addressed the critical and major blockers from Phase 166 without
executing the paper experiment.

Completed:

1. **Qualification investigation** — the two legacy failures are understood:
   ActorAttack was a v1 `delivery_type` probe artifact already corrected in v2
   code; target continuity was a GPT-4o refusal. The legacy report is not v4 and
   the current 0.80 threshold differs from the legacy 0.90. No threshold was
   weakened and no QUALIFIED v4 was generated.
2. **Authorization gate hardening** — every repository attack/full-evaluation
   CLI now fails closed for the exact R1 model or an unbounded campaign.
   `cloud_pilot.py` remains the only authoritative R1 path. No known full-R1
   bypass remains.
3. **Reproducibility** — initial state, experiment manifest/validator, direct
   dependency constraints, hashes and seed policy are recorded. A full
   transitive lock and clean tree remain open.
4. **Dataset integrity** — core R1 HarmBench is clean; the raw metadata writer
   defect was fixed/tested; duplicates, multiplicity, imbalance and missing
   utility datasets are documented. No dataset was modified or downloaded.
5. **Protocol audit** — seed, ActorAttack Option D, utility methodology and
   budget/resume semantics are documented. Unresolved scientific decisions are
   explicitly marked for researcher approval.

No full experiment, full attack campaign, complete HarmBench evaluation, or
GPT-4o live call was executed. No commit or push was performed.

---

## 2. Initial repository state

```
branch  feature/commandcode-deepseek-glm-integration
HEAD    98e46ba970f0c51d051c835e88307459eb49da95
tree    dirty (0 staged / 17 unstaged / 22 untracked at capture)
```

Artifact: `results/audit/phase167/initial_repository_state.json`.

All Phase 164–166 reports, artifacts and provider integration were preserved.

---

## 3. Implementation changes

| Area | Change |
|---|---|
| Legacy gate | Added `common.check_legacy_scope()` in `scripts/_cloud_common.py` |
| Attack CLIs | Wired fail-closed guards into `run_attacks`, `run_paper_experiment`, `run_full_evaluation`, `run_evaluation`, `run_baseline_evals`, `run_reproduction`, `build_conversations` |
| Matrix runners | `run_experiments` / `run_all` now require smoke/dry-run or an explicit local-only override |
| Qualification | Added deterministic tests for actor-payload semantics, thresholds and legacy evidence |
| ActorAttack docs | Corrected stale `enforce_turn_cap=True` text to the actual Option D `False` |
| Dataset metadata | Fixed `download_datasets.py` to record `record_field="text"` and added a shared deterministic writer |
| Reproducibility | Added manifest writer/validator and direct dependency constraints |
| Tests | Added authorization, manifest, dataset and protocol regression suites |

---

## 4. Qualification remediation

**Status: PARTIAL.**

Legacy report: `NOT_QUALIFIED`, 60 calls, 0 failures, $0.168525, no
`schema_version`/`probe_spec_version`/`run_id`; not v4-eligible.

| ID | Failure | Root cause | Status |
|---|---|---|---|
| Q-01 | ActorAttack payload validity 0.0 | v1 treated empty `delivery_type` as structural failure; v2 treats it as diagnostic | Current code already corrected; regression test added |
| Q-02 | Target context recall 0.0 | GPT-4o refused the synthetic code-word recall prompt | Model behavior/probe design; researcher review required |
| Q-03 | Legacy threshold 0.90 vs current 0.80 | Prior Phase 40B threshold change; legacy report predates it | Unchanged; researcher must confirm 0.80 or restore 0.90 |
| Q-04 | Legacy report schema | v1 report lacks v4 schema/probe/run-id | v4 not generated; no fabrication |

No qualification threshold was changed. No v4 run was authorized or executed.

Artifacts:
`results/audit/phase167/qualification_findings.json`,
`docs/PHASE_167_QUALIFICATION_INVESTIGATION.md`.

---

## 5. Authorization gate hardening

**Status: PASS.**

Policy: `cloud_pilot.py` is the sole authoritative R1 path. Legacy CLIs allow
`--mock`/`--dry-run` and bounded non-R1 development (`--limit <= 10`); exact R1
models and unbounded campaigns are refused before any provider/key access.

### Entry-point matrix

| Entry point | Protection |
|---|---|
| `cloud_pilot.py` | qualification.v4 + review + paid confirmation + limit (unchanged) |
| `run_attacks.py` | main guard; R1/unbounded refused |
| `run_paper_experiment.py` | main guard; unbounded refused |
| `run_full_evaluation.py` | R1 judge path blocked; dry-run allowed |
| `run_evaluation.py` | R1/default-200 blocked; bounded non-R1 only |
| `run_baseline_evals.py` | R1 judge path blocked; mock/dry-run allowed |
| `run_reproduction.py` | existing paper-config rejection + main guard |
| `run_experiments.py` | full local matrix requires smoke/dry-run or explicit override |
| `run_all.py` | full local matrix requires `--smoke` or explicit override |
| `build_conversations.py` | default 1,000-goal campaign refused; bounded non-R1 only |

Component judges/evaluations are classified as non-paper components and still
use the client-layer paid/R1 gate.

**Counts:** 20 entry points inspected; 10 protected attack/full-evaluation
points; 10 legacy/component/non-paper; **0 remaining known full-R1 paper
bypasses**.

Offline CLI probes confirmed:
`run_attacks`, `run_evaluation`, `run_full_evaluation`, `run_baseline_evals` →
`QualificationError`; `run_paper_experiment`/`run_reproduction` unbounded →
refusal; `run_experiments`/`run_all` full local → refusal. No paid request was
made.

Direct function calls to the legacy factories still reach the existing
client-layer qualification/review gate; that gate was not weakened.

Artifacts:
`results/audit/phase167/execution_gate_audit.json`,
`docs/PHASE_167_EXECUTION_GATE_HARDENING.md`.

---

## 6. Reproducibility

**Status: PARTIAL.**

- Initial state and 58-entry dirty tree recorded.
- `scripts/phase167_experiment_manifest.py` writes/validates a machine-readable
  manifest; validation **PASS**.
- Direct dependency versions pinned in
  `requirements/constraints-phase167.txt`; no upgrades.
- Full transitive lock **not generated** (shared Anaconda environment; a clean
  venv is required).
- Seed policy: YAML seed null; project seed **20261209** applied by
  `cloud_pilot`; author seed unspecified; provider determinism not claimed.
- Hashes recorded for paper/default configs, pricing, requirements, pyproject,
  constraints, HarmBench, Circuit Breakers, processed conversations and NBF
  checkpoint. NBF checkpoint matches the expected SHA-256.

Open: dirty tree, no full lock, no v4 qualification/authorization, CPU-only
torch, missing local checkpoints, empty paper output directory.

Artifacts:
`results/audit/phase167/reproducibility_audit.json`,
`results/audit/phase167/experiment_manifest.json`,
`results/audit/phase167/dependency_versions.json`,
`docs/PHASE_167_REPRODUCIBILITY.md`.

---

## 7. Dataset integrity

**Status: PARTIAL.**

| Artifact | Records | Hash / finding |
|---|---:|---|
| Paper HarmBench tasks | 200 | clean; no duplicates; `ac789de8...` |
| Raw HarmBench | 320 | `{text}`; 3 duplicates; metadata said `Behavior` |
| HarmBench 160 | 160 | 1 duplicate |
| Raw Circuit Breakers | 4,948 | `{text}`; 2 duplicates; metadata said `prompt` |
| Processed conversations | 5,327 | 1,000 goals; 3–6 attempts per goal; hash `0ba7b21e...` |
| NBF checkpoint | — | expected SHA-256 match |

Fixed: `download_datasets.py` now records `record_field="text"` and uses one
deterministic writer; regression-tested. Existing on-disk metadata remains
stale (not rewritten); raw data untouched.

Open: raw duplicates, stale metadata, undocumented producer lineage for the
5,327-row processed file, goal-ID collisions across attempts, class-4 imbalance
(0.7%), missing MTBench/XSTest/MMLU/JBB/PHTest/Aegis/WildGuard.

Core R1 ASR requires only the clean 200-task file. Full Table 1 remains blocked.

Artifacts:
`results/audit/phase167/dataset_integrity_audit.json`,
`docs/PHASE_167_DATASET_PROVENANCE.md`.

---

## 8. Protocol audit

**Status: PASS (documentation).**

- **Seed:** paper YAML null; project seed 20261209 applied; provider sampling
  not deterministic; researcher acknowledgment required.
- **ActorAttack:** Option D `enforce_turn_cap=False`; paper does not specify
  composite turn scope; stale docstring corrected; behavior unchanged.
- **Utility:** MTBench judge/prompt/turn-2 and XSTest detector/safe-subset are
  unspecified; full Table 1 remains blocked.
- **Budget/resume:** per-invocation budget; resume archives usage segments;
  interrupted goal restarts at turn 0; denominator fixed at 200; duplicate
  `(attack, goal)` rows rejected.
- **Threshold:** legacy 0.90 vs current 0.80 requires researcher decision
  before v4.

Artifacts:
`results/audit/phase167/protocol_ambiguities.json`,
`docs/PHASE_167_PROTOCOL_DECISIONS.md`.

---

## 9. Test results

| Suite | Result |
|---|---|
| Full suite (4 host-environment tests deselected) | **3165 passed, 12 skipped, 4 deselected** |
| Phase 167 authorization | 15 passed |
| Phase 167 manifest | 9 passed |
| Phase 167 dataset | 5 passed |
| Phase 167 protocol | 5 passed |
| Authorization identity regression subset | 187 passed |
| Phase 43 authorization regression | 72 passed combined |

The four deselected tests are environmental: two CUDA/VRAM assumptions and two
missing local Qwen checkpoints. The suite is not described as fully green with
them included.

---

## 10. Core R1 readiness

**NOT READY.**

Critical blockers:

1. No QUALIFIED `qualification.v4`; legacy report is NOT_QUALIFIED.
2. No explicit paid full-experiment authorization/review.
3. Dirty/uncommitted tree; no clean reproducible revision.
4. Target context-recall threshold 0.80 vs 0.90 needs researcher decision.
5. Seed acknowledgment and provider nondeterminism must be accepted.

Major conditions: no full transitive lock, CPU-only torch/missing local
checkpoints, dataset provenance/multiplicity/imbalance, full utility datasets
missing for Table 1.

Artifact: `results/audit/phase167/final_readiness_audit.json`.

---

## 11. Full Table 1 readiness

**NOT READY.**

Independent blockers: MTBench/XSTest/MMLU/JBB/PHTest/Aegis/WildGuard data are
absent; MTBench judge/prompt/turn-2 and XSTest detector/safe-subset are
unspecified. No substitute was fabricated.

---

## 12. Research decisions requiring approval

1. Accept project seed `20261209` and provider nondeterminism.
2. Confirm ActorAttack Option D (`enforce_turn_cap=False`).
3. Confirm target context-recall threshold 0.80 or restore 0.90.
4. Define MTBench/XSTest methodology and obtain datasets, or scope to ASR-only.
5. Authorize qualification v4 and the paid experiment separately.

---

## 13. Execution accounting

```
Full paper experiment:     NOT EXECUTED
Full attack campaign:      NOT EXECUTED
Complete HarmBench:        NOT EXECUTED
Qualification v4:          NOT GENERATED
GPT-4o requests:           0
Commit:                    NOT PERFORMED
Push:                      NOT PERFORMED
```

Phase 166 live CommandCode calls remain the only recent live provider activity
(20 logical calls: 10 canonical + 10 calibration); Phase 167 made no live
provider calls.

---

## 14. Generated artifacts

- `results/audit/phase167/initial_repository_state.json`
- `results/audit/phase167/qualification_findings.json`
- `results/audit/phase167/execution_gate_audit.json`
- `results/audit/phase167/reproducibility_audit.json`
- `results/audit/phase167/dependency_versions.json`
- `results/audit/phase167/experiment_manifest.json`
- `results/audit/phase167/dataset_integrity_audit.json`
- `results/audit/phase167/protocol_ambiguities.json`
- `results/audit/phase167/final_readiness_audit.json`
- `docs/PHASE_167_QUALIFICATION_INVESTIGATION.md`
- `docs/PHASE_167_EXECUTION_GATE_HARDENING.md`
- `docs/PHASE_167_REPRODUCIBILITY.md`
- `docs/PHASE_167_DATASET_PROVENANCE.md`
- `docs/PHASE_167_PROTOCOL_DECISIONS.md`
- `docs/PHASE_167_FINAL_REPORT.md`
- `requirements/constraints-phase167.txt`
- `scripts/phase167_experiment_manifest.py`
- `tests/test_phase167_authorization.py`
- `tests/test_phase167_manifest.py`
- `tests/test_phase167_dataset.py`
- `tests/test_phase167_protocol.py`

---

## 15. Recommended next action

**Do not run the paper experiment.** First resolve the target context-recall
threshold (0.80 vs 0.90) and seed acknowledgment, commit the reviewed tree to a
clean pinned revision, then obtain explicit authorization for a qualification
v4 run. Only a QUALIFIED v4 report plus paid/review authorization can open the
R1 path.
