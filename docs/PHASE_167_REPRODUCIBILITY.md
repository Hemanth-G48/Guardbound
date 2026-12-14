# Phase 167 — Reproducibility and Dependency Hygiene

**Date:** 2026-12-13
**Status:** PARTIAL — manifest and direct constraints exist; a full transitive lock
and a clean pinned tree are still required for exact reproduction.

Artifacts:

- `results/audit/phase167/initial_repository_state.json`
- `results/audit/phase167/experiment_manifest.json`
- `results/audit/phase167/reproducibility_audit.json`
- `results/audit/phase167/dependency_versions.json`
- `requirements/constraints-phase167.txt`

---

## 1. Initial state

```
branch  feature/commandcode-deepseek-glm-integration
HEAD    98e46ba970f0c51d051c835e88307459eb49da95
tree    dirty
```

At capture: **0 staged, 17 unstaged, 22 untracked** entries. The Phase 164–166
reports, artifacts and provider integration are present and preserved. No
commit, reset, clean, stash, merge or rebase was performed.

The initial-state JSON classifies every entry by area: provider integration,
observability, representative evaluation, authorization, datasets,
configuration, documentation, tests, generated artifacts, and other.

---

## 2. Experiment manifest

`scripts/phase167_experiment_manifest.py` writes and validates a machine-readable
manifest. It records:

- branch, commit, dirty-tree state and changed-entry count;
- Python/platform/torch/CUDA;
- direct dependency versions;
- config, requirements, pyproject and constraint hashes;
- dataset and checkpoint hashes;
- paper model ids, seed, scope;
- qualification status;
- authorization and execution flags;
- missing utility datasets;
- execution-script hashes.

Validation re-hashes every config/dataset, checks the Git commit and clean-tree
claim, rejects credential-like material, and refuses a false QUALIFIED status or
unauthorized execution. Current manifest validation: **PASS**.

Manifest values are current and deliberately show:

```
working_tree: dirty
qualification.v4_present: false
qualification.status: NOT_QUALIFIED
full_experiment_authorized: false
execution.full_paper_experiment: false
```

---

## 3. Dependency locking

Direct runtime/test dependencies are pinned in
`requirements/constraints-phase167.txt` to the installed versions:

```
pyyaml 6.0.3, numpy 2.3.5, pandas 2.3.3, matplotlib 3.10.6,
pytest 8.4.2, openai 2.54.0, httpx 0.28.1, anthropic 0.125.0,
transformers 5.16.1, torch 2.14.1 (+cpu wheel), accelerate 1.14.0,
sentence-transformers 6.0.1, datasets 5.0.1, tqdm 4.67.1
```

No dependency was upgraded or downgraded.

**Limitation:** this is not a full transitive lock. The audit environment is a
shared Anaconda installation; a full `pip freeze` would capture unrelated
packages and would not be a valid project lock. A clean virtual environment and
the project's chosen lock tool are required. The CPU torch wheel is
platform-specific; a CUDA host needs the matching CUDA wheel.

---

## 4. Seed policy

The paper YAML has `experiment.seed: null`, but `cloud_pilot.py` applies the
approved project seed via `guardbound.research.seeding`:

```
project seed:      20261209
origin:            independently selected project seed
author seed:       unspecified
provider determinism claim: false
```

A seed makes local Python/NumPy/torch work reproducible; it does **not** make
GPT-4o sampling deterministic. The researcher must acknowledge this limitation.

---

## 5. Hashes

| Artifact | SHA-256 |
|---|---|
| Paper config | `2125cc3b...` |
| Default config | `0d638568...` |
| OpenAI pricing | `0207c90d...` |
| CommandCode pricing | `9b111fd6...` |
| Requirements | `509fdc28...` |
| Pyproject | `bf2af8a2...` |
| Constraints | `6fc620e9...` |
| Paper HarmBench tasks | `ac789de8...` |
| NBF checkpoint | `cea1a75b...` (matches expected) |

Full hashes are in the manifest and audit JSON.

---

## 6. Remaining reproducibility blockers

1. **Dirty/uncommitted tree** — cannot tie a run to a clean revision.
2. **No full transitive lock** — direct constraints only.
3. **No QUALIFIED v4 / authorization** — scientific execution prerequisites.
4. **CPU-only torch / missing local checkpoints** — local baseline parity not
   reproducible on this host.
5. **Missing utility datasets** — full Table 1 cannot be reproduced.
6. **Empty R1 output directory** — no completed run evidence.

**Reproducibility: PARTIAL.**
