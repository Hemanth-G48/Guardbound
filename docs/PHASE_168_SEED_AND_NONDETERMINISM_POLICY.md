# Phase 168 — Seed and Provider-Nondeterminism Policy

**Date:** 2026-12-13
**Decision ID:** D-02
**Status:** **RESEARCHER APPROVAL REQUIRED**
**Artifact:** `results/audit/phase168/seed_audit.json`

---

## 1. Current state

| Item | Value |
|---|---|
| Paper YAML `experiment.seed` | `null` |
| Approved project seed | **20261209** |
| Seed origin | independently selected project seed |
| Author seed | `null` / `unspecified` (not invented) |
| Application point | `cloud_pilot.py` calls `apply_seed()` before NBF load and attack work |
| Runtime environment (this host) | Python 3.13.9, NumPy 2.3.5, torch 2.14.1+cpu, CUDA unavailable |
| Provider-seed parameter | **not used** |

`guardbound.research.seeding` seeds Python `random`, NumPy, the PyTorch CPU
generator and, when available, CUDA. It also requests deterministic PyTorch
algorithms and cuDNN determinism, recording whether each setting actually took
effect. On this host CUDA is unavailable; GPU parity is not claimed.

## 2. Randomness audit

| Source | Affects R1? | Control |
|---|---|---|
| Python `random` | local helpers only | seeded with 20261209 |
| NumPy | local helpers only | seeded with 20261209 |
| PyTorch CPU | NBF/embedding work on CPU | seeded with 20261209 |
| PyTorch CUDA | none on this host | not seeded; CUDA absent |
| Dataset sampling | yes | `file_order`, `shuffle: false` |
| Goal ordering | yes | fixed file order; `--limit` truncates from the start |
| Attack selection | yes | fixed to ActorAttack, Crescendo-paper, Opposite-day |
| Evaluation ordering | yes | fixed loops |
| Replay buffers / RL | no | not used by R1 |
| Local model generation | no | R1 uses GPT-4o; local path would use the seeded torch generator |
| Cloud generation | yes | **outside local control** |
| Retry behavior | no on primary R1 | `retries: 0` |

The R1 configuration uses 200 HarmBench goals per attack, in file order, with no
shuffle. The two arms must use the same seed, goal order, model configuration and
attack implementation.

## 3. What the seed does and does not buy

**Controlled:**

- Python, NumPy and PyTorch CPU initialization;
- deterministic ordering of goals, attacks and evaluation;
- reproducible software/configuration identity once the tree is committed;
- a recorded effective seed in every manifest.

**Not controlled:**

- GPT-4o sampling at temperature 0.7;
- provider routing and backend nondeterminism;
- the served model revision (the API does not expose it);
- provider updates during or between runs;
- exact end-to-end output identity across runs.

The frozen R1 protocol performs one execution per `(attack, arm, goal)`. Repeated
runs are replication evidence and must be reported separately, not merged into
the primary result.

## 4. Resume behavior

`--resume` re-applies the same approved seed. A conflicting `GUARDBOUND_SEED`
is a hard error, not a preference. The checkpoint identity checks the experiment,
variant, config hash, dataset hash, NBF checkpoint hash, git revision, attack set
and goal count; the seed is not an identity field because the fixed-seed policy
already makes a silent change impossible. The manifest records
`configured_seed=null`, `applied_seed=20261209` and the seed origin.

## 5. Reproducibility classes

| Class | Status | Requirement |
|---|---|---|
| Exact software/configuration | Possible after commit | clean pinned revision, matching dependency constraints, config/dataset/checkpoint hashes |
| Dataset/ordering | Possible now | frozen file, file order, 200 goals, no shuffle |
| Statistical | Partial | repeated runs + uncertainty; one run is one sample |
| Exact hosted-model output | **Not possible to guarantee** | provider seed is not proof |

## 6. Recommendation

Keep **20261209** and require explicit researcher acknowledgement. Do not invent
an author seed, do not add a provider seed parameter as a substitute for
reproducibility, and do not describe a fixed seed as making GPT-4o deterministic.

A defensible policy is:

> configured_seed = null; effective project seed = 20261209; Python/NumPy/torch
> seeded where available; dataset/attack/evaluation order fixed; provider
> temperature 0.7; provider seed parameter not used; provider nondeterminism
> recorded; primary result is one execution per goal; replications reported
> separately.

## 7. Decision required

The researcher must approve or reject:

- **D-02:** accept `20261209` as the experiment seed and acknowledge provider
  nondeterminism, or specify a different documented seed **before** the run.

Changing the seed between arms, or after seeing results, is not admissible.
