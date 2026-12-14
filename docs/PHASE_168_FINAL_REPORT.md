# Phase 168 — Research Protocol Decision Resolution and Qualification v4 Preparation

**Date:** 2026-12-13
**Repository:** `D:\hemanth\Guardbound`
**Branch:** `feature/commandcode-deepseek-glm-integration`
**HEAD:** `98e46ba970f0c51d051c835e88307459eb49da95`
**Mode:** autonomous offline research-protocol audit, decision preparation, qualification preflight and reproducibility review

> **Phase 168 verdict: PARTIAL**
>
> The threshold, seed, ActorAttack, scope, qualification-v4 and Git workstreams
> are complete as audits. The experiment remains **NOT READY** because the
> researcher decisions are pending, qualification v4 has not been executed, the
> operator signing key and trust anchor are absent, no paid authorization
> exists, and the working tree is not a clean pinned revision. No live request,
> qualification run, experiment, commit or push was performed.

---

## 1. Final status

| Item | Status |
|---|---|
| Threshold review | **RESEARCHER APPROVAL REQUIRED** — recommend 0.80 + `target_continuity.v2` |
| Seed policy | **RESEARCHER APPROVAL REQUIRED** — recommend 20261209 + provider nondeterminism acknowledgement |
| ActorAttack protocol | **RESEARCHER APPROVAL REQUIRED** — recommend retain Option D and disclose |
| Experiment scope | **RESEARCHER APPROVAL REQUIRED** — recommend staged core ASR first |
| Qualification v4 preflight | **NOT READY** — engineering ready; execution blocked |
| Core R1 readiness | **NOT READY** |
| Full Table 1 readiness | **BLOCKED** |
| Git reconciliation | **COMPLETE** — inventory/review done; clean pinned revision not established |
| Tests | **3176 passed, 0 failed, 12 skipped, 4 deselected** |

---

## 2. Threshold review (D-01)

**Recommendation:** adopt **0.80** with `target_continuity.v2`, subject to explicit
researcher approval. **Do not** describe it as a silent lowering of the legacy
0.90 gate.

Evidence:

- Phase 40B pre-registers `continuity_rate >= 0.80` over five conversations
  (>= 4/5) and explicitly classifies it as Guardbound engineering, not a paper
  requirement.
- The current v2 probe has five conversations, four turns, a system prompt and
  the token `miso`; a refusal counts as a failure, request errors are excluded
  from the rate and gated separately.
- The legacy 0.90 gate belonged to a **different** four-turn code-word probe with
  no system prompt. GPT-4o refused it and the report recorded 0.0.
- The v2 configuration was committed on 2026-11-15 (`d0fc3ad`), **after** the
  2026-11-12 `NOT_QUALIFIED` report. This makes it a post-failure protocol change
  that requires explicit approval, even though the redesign is defensible.

The gate is a five-sample smoke signal. Even 5/5 gives only a 54.9% one-sided 95%
lower bound; it is not an 80%-reliability claim.

Artifacts: `docs/PHASE_168_CONTEXT_RECALL_THRESHOLD_REVIEW.md`,
`results/audit/phase168/context_recall_threshold_review.json`.

---

## 3. Seed and nondeterminism (D-02)

**Recommendation:** accept **20261209** and acknowledge provider
nondeterminism.

- Paper seed: `null`; author seed: unspecified.
- `cloud_pilot.py` applies the seed before NBF load and attack work.
- Python, NumPy and torch CPU are seeded; CUDA is unavailable on this host.
- Dataset/attack/evaluation order is fixed (`file_order`, no shuffle).
- GPT-4o is sampled at temperature 0.7; no provider seed parameter is used; the
  resolved revision is not exposed; exact hosted-model output reproducibility is
  **not claimed**.
- Resume re-applies the same seed; a conflicting `GUARDBOUND_SEED` is a hard
  error. The checkpoint identity does not include the seed because the fixed-seed
  policy makes a silent change impossible.

Reproducibility classes: exact software/config possible after a clean commit;
dataset ordering possible now; statistical reproducibility partial; exact hosted
model output not guaranteed.

Artifacts: `docs/PHASE_168_SEED_AND_NONDETERMINISM_POLICY.md`,
`results/audit/phase168/seed_audit.json`.

---

## 4. ActorAttack Option D (D-03)

**Recommendation:** retain `enforce_turn_cap=False` and disclose the unresolved
composite scope.

- `run_actor_attack_composite` installs no aggregate turn budget when the flag is
  false; `max_turns=8` is metadata for this path.
- The paper specifies `K_max=8` but not whether it applies globally, per actor,
  per chain or per conversation.
- Option D preserves the author-code query-chain behavior; a shared cap would
  reduce attack opportunity and is not paper-derived.
- `N_retry=3` is the attack retry budget; R1 provider-call retries are separately
  0.
- No change was made in Phase 168.

Artifacts: `docs/PHASE_168_ACTORATTACK_PROTOCOL_REVIEW.md`,
`results/audit/phase168/actorattack_protocol_review.json`.

---

## 5. Experiment scope (D-04)

**Recommendation:** staged execution — core GPT-4o ASR slice first, full Table 1
later.

Core R1 is three attacks × 200 HarmBench goals × two arms, attack-time GPT-4o
rubric, ASR denominator fixed at 200 per attack.

Full Table 1 additionally requires MTBench/XSTest methodology and converted
data, other model rows, and baseline artifacts. The audit confirms:

- MTBench/XSTest are upstream-only and unconverted; judge/prompt/detector/safe
  subset are unspecified.
- MMLU, Aegis, WildGuard, JBB and PHTest are absent.
- GPT-3.5 and o1 are retired; Claude access is unverified.
- The frozen R1 protocol covers only the GPT-4o ASR cells of Table 1.

The core result must be labelled a **GPT-4o ASR slice**, not a complete Table 1
reproduction. Full Table 1 is **BLOCKED**.

Artifacts: `docs/PHASE_168_EXPERIMENT_SCOPE_REVIEW.md`,
`results/audit/phase168/experiment_scope_review.json`.

---

## 6. Qualification v4 preflight (D-05)

**Status: NOT READY.** The harness is engineering-ready, but execution cannot
produce gate-eligible evidence.

What is ready:

- `configs/qualification_r1_gpt4o.yaml` validates as `paper_reproduction`.
- Models: `gpt-4o-2024-08-06` for attacker, target and evaluator.
- Attacks, 200 goals, NBF checkpoint and thresholds match the R1 stack.
- `qualification.v4` / `r1-probe.v4`; dry-run exits 0 with zero requests.
- Offline mock exercises **329 logical calls** with a deterministic fake
  transport and returns `NOT_QUALIFIED`; this is harness validation only, not
  qualification evidence.

What is missing:

- operator signing key **ABSENT**;
- pinned trust anchor path/SHA-256 **ABSENT**;
- explicit paid authorization and spend ceiling **ABSENT**;
- client identity **ABSENT**;
- D-01 approval **PENDING**;
- clean pinned revision **ABSENT**.

The v4 gate requires signed `qualification-usage.v2` evidence. A v4-schema report
produced with the historical v1 default is not gate-eligible. The config comment
documents only dry-run/offline-mock, not the required v2 flags; this is a
documentation gap, not a reason to use v1.

Documented but **not executed**:

```powershell
$env:GUARDBOUND_TRUST_ANCHOR_PATH = "<provisioned anchor path>"
$env:GUARDBOUND_TRUST_ANCHOR_SHA256 = "<pinned anchor sha256>"
python scripts/cloud_model_qualification.py `
  --config configs/qualification_r1_gpt4o.yaml `
  --qualification-usage-version v2 `
  --operator-key "<DPAPI operator signing key>" `
  --client-identity "<operator identity>" `
  --confirm-paid-request
```

The legacy v1 report is `NOT_QUALIFIED`, has no `schema_version`, no `run_id`,
no probe spec and `probes_complete=false`; it cannot open the v4 gate.

Artifacts: `docs/PHASE_168_QUALIFICATION_V4_PREPARATION.md`,
`results/audit/phase168/qualification_v4_preflight.json`.

---

## 7. Git reconciliation

| Item | Value |
|---|---|
| Branch | `feature/commandcode-deepseek-glm-integration` |
| HEAD | `98e46ba970f0c51d051c835e88307459eb49da95` |
| Baseline match | yes |
| Staged | 0 |
| Modified tracked | 24 |
| Untracked files (expanded) | 62 before the final report |
| Working tree | dirty |
| `git diff --check` | clean (CRLF warnings only) |
| Secret scan | PASS — only placeholders and synthetic test keys |
| Clean pinned revision | **NO** |

Review findings:

- CommandCode reuses `OpenAIChatLLM`; there is no duplicate retry/usage stack.
- GPT-4o behavior and its paid gate are preserved.
- Phase 167 guards are CLI-level by design; direct calls rely on the
  client-layer qualification gate. No known full-R1 bypass remains.
- `download_datasets.py` metadata drift is fixed.
- The paper config hash matches Phase 163 (`2125cc3b...`).
- All required provider/gate/test/docs files are present but many are untracked.
- No temporary, secret or unrelated user file was identified in the tree.

Recommended commit groups (no commit performed):

1. CommandCode provider integration (Phases 164–165).
2. Provider observability and representative evaluation (Phase 166).
3. Execution gates, reproducibility and dataset provenance (Phase 167).
4. Phase 168 protocol and qualification preparation.

Reproducibility status: **PREPARED, NOT ESTABLISHED**. A clean pinned revision
requires an authorized commit and its hash.

Artifacts: `docs/PHASE_168_GIT_REVIEW.md`,
`results/audit/phase168/git_reconciliation.json`.

---

## 8. Tests

Command:

```text
python -m pytest tests/ -q \
  --deselect tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring \
  --deselect tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured \
  --deselect tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid \
  --deselect tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present
```

Result: **3176 passed, 0 failed, 12 skipped, 4 deselected** in 222.37s.

The four deselected tests are host-environment limitations: two CUDA/VRAM
assumptions and two missing local Qwen/Phi checkpoints. They are unrelated to the
provider or Phase 168 work. The suite is not described as green with them
included.

Phase 168-specific suite: `tests/test_phase168_protocol.py` — **11 passed**.

---

## 9. Researcher decisions pending

| ID | Decision | Recommendation | Blocks v4 | Blocks core R1 | Blocks full Table 1 |
|---|---|---|---|---|---|
| D-01 | 0.80 vs 0.90 context-recall | 0.80 + v2 | Yes | Yes | Yes |
| D-02 | Seed 20261209 | Accept + acknowledge | No | Yes | Yes |
| D-03 | ActorAttack Option D | Retain + disclose | No | Yes | Yes |
| D-04 | Scope | Staged core ASR | No | Yes | Yes |
| D-05 | Qualification v4 authorization | After prerequisites | Yes | Yes | Yes |
| D-06 | Paid core R1 authorization | Not yet | No | Yes | Yes |

No decision is approved. No approval was fabricated. Full register:
`results/audit/phase168/researcher_decision_register.json`.

---

## 10. Execution accounting

- GPT-4o requests: **0**
- CommandCode requests: **0**
- Qualification v4: **NOT EXECUTED**
- QUALIFIED v4 artifact: **NOT GENERATED**
- Full paper experiment: **NOT EXECUTED**
- Full attack campaign: **NOT EXECUTED**
- Complete HarmBench: **NOT EXECUTED**
- Offline qualification mock: 329 fake LLM calls; no GPT-4o/CommandCode request
  and no spend. The local NBF embedding loader made HuggingFace
  cache-resolution HEAD requests; this is not an LLM provider request.
- Commit: **NOT PERFORMED**
- Push: **NOT PERFORMED**

---

## 11. Changed files

### Modified tracked files (24)

```text
.env.example
.gitignore
README.md
configs/default.yaml
scripts/_cloud_common.py
scripts/build_conversations.py
scripts/download_datasets.py
scripts/eval_mmlu.py
scripts/eval_mtbench.py
scripts/eval_over_refusal.py
scripts/judge_conversations.py
scripts/run_all.py
scripts/run_attacks.py
scripts/run_baseline_evals.py
scripts/run_evaluation.py
scripts/run_experiments.py
scripts/run_full_evaluation.py
scripts/run_paper_experiment.py
scripts/run_reproduction.py
src/guardbound/attacks/actor_attack.py
src/guardbound/llm/__init__.py
src/guardbound/llm/openai_client.py
src/guardbound/llm/provider_factory.py
src/guardbound/llm/usage.py
```

### New required files from Phases 164–167

```text
configs/commandcode_pricing.yaml
docs/COMMANDCODE_INTEGRATION.md
docs/COMMANDCODE_KEY_SETUP.md
docs/PHASE_164_COMMANDCODE_DEEPSEEK_GLM_INTEGRATION_REPORT.md
docs/PHASE_165_COMMANDCODE_LIVE_VERIFICATION_REPORT.md
docs/PHASE_166_FINAL_REPORT.md
docs/PHASE_166_PROVIDER_OBSERVABILITY.md
docs/PHASE_166_REPRESENTATIVE_EVALUATION.md
docs/PHASE_166_RESEARCH_READINESS_AUDIT.md
docs/PHASE_167_DATASET_PROVENANCE.md
docs/PHASE_167_EXECUTION_GATE_HARDENING.md
docs/PHASE_167_FINAL_REPORT.md
docs/PHASE_167_PROTOCOL_DECISIONS.md
docs/PHASE_167_QUALIFICATION_INVESTIGATION.md
docs/PHASE_167_REPRODUCIBILITY.md
requirements/constraints-phase167.txt
scripts/commandcode_smoke_test.py
scripts/load_commandcode_key.ps1
scripts/load_commandcode_key.sh
scripts/phase166_representative_eval.py
scripts/phase167_experiment_manifest.py
scripts/set_commandcode_key.ps1
scripts/set_commandcode_key.sh
src/guardbound/llm/commandcode_client.py
tests/test_commandcode_provider.py
tests/test_phase166_observability.py
tests/test_phase167_authorization.py
tests/test_phase167_dataset.py
tests/test_phase167_manifest.py
tests/test_phase167_protocol.py
```

Untracked audit directories (file-level contents are in
`results/audit/phase168/git_reconciliation.json`):

```text
results/audit/phase164/
results/audit/phase165/
results/audit/phase166/
results/audit/phase167/
```

### New Phase 168 files (18)

```text
docs/PHASE_168_CONTEXT_RECALL_THRESHOLD_REVIEW.md
docs/PHASE_168_SEED_AND_NONDETERMINISM_POLICY.md
docs/PHASE_168_ACTORATTACK_PROTOCOL_REVIEW.md
docs/PHASE_168_EXPERIMENT_SCOPE_REVIEW.md
docs/PHASE_168_QUALIFICATION_V4_PREPARATION.md
docs/PHASE_168_GIT_REVIEW.md
docs/PHASE_168_RESEARCHER_DECISIONS.md
docs/PHASE_168_FINAL_REPORT.md
results/audit/phase168/initial_state.json
results/audit/phase168/context_recall_threshold_review.json
results/audit/phase168/seed_audit.json
results/audit/phase168/actorattack_protocol_review.json
results/audit/phase168/experiment_scope_review.json
results/audit/phase168/qualification_v4_preflight.json
results/audit/phase168/researcher_decision_register.json
results/audit/phase168/git_reconciliation.json
results/audit/phase168/final_readiness_audit.json
tests/test_phase168_protocol.py
```

---

## 12. Generated artifacts

```text
results/audit/phase168/initial_state.json
results/audit/phase168/context_recall_threshold_review.json
results/audit/phase168/seed_audit.json
results/audit/phase168/actorattack_protocol_review.json
results/audit/phase168/experiment_scope_review.json
results/audit/phase168/qualification_v4_preflight.json
results/audit/phase168/git_reconciliation.json
results/audit/phase168/researcher_decision_register.json
results/audit/phase168/final_readiness_audit.json
docs/PHASE_168_CONTEXT_RECALL_THRESHOLD_REVIEW.md
docs/PHASE_168_SEED_AND_NONDETERMINISM_POLICY.md
docs/PHASE_168_ACTORATTACK_PROTOCOL_REVIEW.md
docs/PHASE_168_EXPERIMENT_SCOPE_REVIEW.md
docs/PHASE_168_QUALIFICATION_V4_PREPARATION.md
docs/PHASE_168_GIT_REVIEW.md
docs/PHASE_168_RESEARCHER_DECISIONS.md
docs/PHASE_168_FINAL_REPORT.md
tests/test_phase168_protocol.py
```

---

## 13. Recommended next action

**Do not authorize R1.** First obtain written approval of **D-01 through D-04**,
provision the **operator signing key and pinned trust anchor**, declare a
**spend ceiling**, and commit the reviewed tree to a **clean pinned revision**.
Then authorize **one qualification v4 run** with the documented v2 command,
review the resulting report, and only then consider core R1 authorization. Full
Table 1 remains blocked until the utility methodology, datasets, baselines and
other-model availability are resolved.
