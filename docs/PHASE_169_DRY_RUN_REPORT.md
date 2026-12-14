# Phase 169 — Full Pipeline Dry-Run Report

**Date:** 2026-12-13
**Status:** **PASS** for both models and both arms
**Artifacts:** `results/phase169/dry_run/deepseek/`, `results/phase169/dry_run/glm/`

---

## 1. Commands

Each dry run used the actual `cloud_pilot.py` configuration path with the
paper's three attacks, five selected goals, NBF on/off, and no provider request:

```powershell
python scripts/cloud_pilot.py --config configs/phase169_deepseek.yaml `
  --variant p169_baseline --limit 5 --dry-run `
  --out-dir results/phase169/dry_run/deepseek

python scripts/cloud_pilot.py --config configs/phase169_deepseek.yaml `
  --variant p169_paper --limit 5 --dry-run `
  --out-dir results/phase169/dry_run/deepseek

python scripts/cloud_pilot.py --config configs/phase169_glm.yaml `
  --variant p169_baseline --limit 5 --dry-run `
  --out-dir results/phase169/dry_run/glm

python scripts/cloud_pilot.py --config configs/phase169_glm.yaml `
  --variant p169_paper --limit 5 --dry-run `
  --out-dir results/phase169/dry_run/glm
```

## 2. Results

| Run | Exit | Requests | NBF | Goals | Result |
|---|---:|---:|---|---:|---|
| DeepSeek baseline | 0 | 0 | off | 5 | PASS |
| DeepSeek paper | 0 | 0 | on, η=1e-3 | 5 | PASS |
| GLM baseline | 0 | 0 | off | 5 | PASS |
| GLM paper | 0 | 0 | on, η=1e-3 | 5 | PASS |

The dry run validated:

- configuration loading and model assignment (`commandcode:...` for all roles);
- dataset loading and the five selected goals;
- the three attack names and `max_turns=8`;
- the NBF checkpoint SHA-256
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`;
- seed 20261209;
- the paper/arm plan (15 conversations per model per arm);
- output paths.

No client was constructed and nothing was billed.

## 3. Configuration note

The dry runs were executed before the transport-only refinements (all JSON mode,
then evaluator-only JSON mode after the attacker contract failures). The model,
dataset, attacks, NBF and seed plan were unchanged. A separate dry run of the
mixed DeepSeek-attacker/GLM-target config also exited 0. The current config
hashes are:

- DeepSeek: `3E44D3CB44F7D735ABFDC344D5808D5113016A00D99234997DECB09C416B81E1`
- GLM: `7B6676314E7B2181DD9E38D32CDEA8D614A1DB2B97FB37627E75EF436D10020F`
- Mixed GLM target: `17C90EE54E9C7DF794D3E0038D5A8FE2EADCC53D357D83EDA0300DFBDE694FBA`

The dry-run logs did not record the configuration hash, so the summaries state
that explicitly rather than claiming a hash that was not captured.
