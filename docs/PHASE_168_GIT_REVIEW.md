# Phase 168 — Git Reconciliation and Reproducibility Review

**Date:** 2026-12-13
**Status:** **COMPLETE (inventory and review)** — reproducibility prepared, not established
**Artifact:** `results/audit/phase168/git_reconciliation.json`

---

## 1. Actual state

| Item | Value |
|---|---|
| Branch | `feature/commandcode-deepseek-glm-integration` |
| HEAD | `98e46ba970f0c51d051c835e88307459eb49da95` |
| Expected baseline | same |
| Staged | 0 |
| Modified tracked | 24 |
| Untracked | 34 (before Phase 168 artifacts) |
| Deleted | 0 |
| Working tree | **dirty** |
| `git diff --check` | clean (exit 0; CRLF warnings only) |

The Phase 167 report recorded different dirty-tree counts at different snapshots.
The current inventory is authoritative for Phase 168.

## 2. Classification

| Class | Count | Notes |
|---|---|---|
| Source change | 15 modified + 5 new scripts + 1 new client | Provider, gates, dataset writer, ActorAttack doc |
| Test | 7 new test modules before Phase 168 | Provider, observability, authorization, manifest, dataset, protocol |
| Documentation | 2 new provider docs + 6 Phase 164–167 docs | All required for the integration/audit record |
| Configuration | 2 modified + 2 new | Provider presets, `.env.example`, pricing, constraints |
| Generated audit artifact | 4 Phase 164–167 directories | Must be committed with the reports |
| Temporary | 0 in the repository | Phase 168 scratch work is outside the tree |
| Secret / credential | 0 | No live key in any tracked or untracked project file |
| Unrelated user change | 0 identified | Every dirty path maps to Phase 164–167 work |

The full file-level inventory, including Phase 168 additions, is in
`results/audit/phase168/git_reconciliation.json`.

## 3. Review findings

1. **No duplicate provider implementation.** `CommandCodeChatLLM` subclasses the
   existing `OpenAIChatLLM` and reuses its retry schedule, typed errors, usage
   ledger, JSON parsing and redaction. No second retry/usage stack was added.
2. **GPT-4o behavior preserved.** The OpenAI client changes add provider-identity
   hooks and telemetry; the GPT-4o gate is untouched and still fails closed.
   Provider tests and the full suite cover the regression.
3. **Authorization is CLI-level by design.** Phase 167 wired fail-closed guards
   into every legacy attack/evaluation entry point. Direct function calls rely on
   the existing client-layer qualification gate. This was deliberate: adding
   direct-function guards broke the authorization-identity tests and was removed.
   No known full-R1 bypass remains.
4. **Dataset metadata writer fixed.** `download_datasets.py` now records
   `record_field="text"` and uses one writer, so the metadata cannot drift from
   the on-disk schema again.
5. **No secret leakage found.** The scan found only placeholders (`...`,
   `YOUR_API_KEY`), empty assignments, and synthetic/dummy test keys. No live
   OpenAI, CommandCode or signing key is present in the tree.
6. **No unintended config drift.** The paper config hash still matches Phase 163
   (`2125cc3b...`). The qualification config hash is recorded in the preflight.
7. **Untracked required files.** The CommandCode client, smoke test, key scripts,
   provider pricing, Phase 164–167 docs/audits, constraints file, manifest script,
   representative-eval script and all new tests are required and currently
   untracked. They must be committed for a reproducible revision.
8. **Documentation gap.** `configs/qualification_r1_gpt4o.yaml` documents the free
   dry-run/offline-mock commands but not the v2 signing flags required by the
   v4 gate. Phase 168 records the exact real command; the config comment should be
   updated before the paid run.
9. **CRLF warnings only.** `git diff --check` passes. The warnings are line-ending
   normalization notices, not content errors.
10. **No commit or push.** The tree remains dirty. Reproducibility is prepared but
    not established until a reviewed commit is made with authorization.

## 4. Recommended commit grouping

Do not commit yet. When authorized, use this order:

### Group 1 — CommandCode provider integration (Phases 164–165)

- `src/guardbound/llm/commandcode_client.py`
- `src/guardbound/llm/provider_factory.py`
- `src/guardbound/llm/__init__.py`
- `configs/commandcode_pricing.yaml`
- `configs/default.yaml`
- `.env.example`, `.gitignore`
- `scripts/commandcode_smoke_test.py`
- `scripts/set_commandcode_key.*`, `scripts/load_commandcode_key.*`
- `tests/test_commandcode_provider.py`
- `docs/COMMANDCODE_INTEGRATION.md`, `docs/COMMANDCODE_KEY_SETUP.md`
- Phase 164/165 reports and `results/audit/phase164`, `phase165`
- `README.md` provider section

### Group 2 — Provider observability and representative evaluation (Phase 166)

- `src/guardbound/llm/openai_client.py` (provider hooks + telemetry)
- `src/guardbound/llm/usage.py`
- `scripts/phase166_representative_eval.py`
- `tests/test_phase166_observability.py`
- Phase 166 reports and `results/audit/phase166`

`openai_client.py` spans provider hooks and telemetry. If a clean split is
required, stage the Phase 164 hunks and Phase 166 hunks separately; otherwise
commit the file once with a message covering both.

### Group 3 — Execution gates, reproducibility and dataset provenance (Phase 167)

- `scripts/_cloud_common.py`
- `scripts/build_conversations.py`, `run_all.py`, `run_attacks.py`,
  `run_baseline_evals.py`, `run_evaluation.py`, `run_experiments.py`,
  `run_full_evaluation.py`, `run_paper_experiment.py`, `run_reproduction.py`
- `scripts/eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`,
  `judge_conversations.py`
- `scripts/download_datasets.py`
- `src/guardbound/attacks/actor_attack.py`
- `scripts/phase167_experiment_manifest.py`
- `requirements/constraints-phase167.txt`
- `tests/test_phase167_*.py`
- Phase 167 reports and `results/audit/phase167`

### Group 4 — Phase 168 protocol and qualification preparation

- `docs/PHASE_168_*.md`
- `results/audit/phase168/*.json`
- `tests/test_phase168_protocol.py`

## 5. Pre-commit checks

1. Run `python -m pytest tests/ -q` with the four host-environment tests
   deselected; record exact counts.
2. Re-run `git diff --check` and the secret scan.
3. Verify the paper config hash and qualification config hash.
4. Regenerate the experiment manifest and confirm the seed/identity block.
5. Confirm no `results/qualification_r1/` v4 artifact exists (qualification v4
   has not been executed).
6. Commit only after explicit authorization; record the resulting commit hash.
7. Re-run the initial-state capture after the commit so the pinned revision is
   reproducible.

## 6. Reproducibility status

**PREPARED, NOT ESTABLISHED.** The tree contains everything needed for a pinned
revision, but the revision does not exist yet. The HEAD is known (`98e46ba`) and
the paper config hash matches Phase 163, but the 58 dirty entries mean an
experiment launched from the working tree would not be reproducible.

## 7. No commit or push

No commit, push, reset, stash, clean or overwrite was performed in Phase 168.
