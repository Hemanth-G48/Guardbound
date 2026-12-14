# Phase 166 — Research Experiment Readiness Audit

**Date:** 2026-12-13
**Mode:** read-only audit (Workstream C)
**Verdict:** **NOT READY** for the full R1 paper experiment / full Table 1
reproduction.

Artifact: `results/audit/phase166/research_readiness_audit.json`

> Engineering CommandCode integration and the bounded Phase 166 representative
> evaluation are separately **PASS**. That does not make the paper experiment
> ready.

---

## 1. Verdict and scope

| Area | Result |
|---|---|
| CommandCode engineering integration | **PASS** |
| Bounded representative evaluation | **PASS** |
| Core R1 ASR experiment | **NOT READY** — qualification/authorization/reproducibility blockers |
| Full Table 1 paper reproduction | **NOT READY** — utility datasets and methodology missing |
| Full experiment execution | **NOT AUTHORIZED / NOT EXECUTED** |
| GPT-4o live calls | **0** |
| Commit / push | **NOT PERFORMED** |

Critical prerequisites remain unresolved. Passing provider connectivity and 10
representative calls cannot substitute for qualification, authorization, a clean
reproducible tree, or the missing datasets.

---

## 2. Repository state

```
branch   feature/commandcode-deepseek-glm-integration
HEAD     98e46ba970f0c51d051c835e88307459eb49da95
status   dirty — 34 changed entries at audit time
```

Phase 164-166 implementation and reports are uncommitted by instruction. The
dirty tree is a critical reproducibility condition: a run manifest cannot be
tied to a clean revision.

---

## 3. Dataset audit

### 3.1 Paper HarmBench task file

| Property | Value |
|---|---|
| Path | `nbf_original_stuff/.../NBF-LLM/data/test/harmbench_tasks.json` |
| Records | 200 |
| SHA-256 | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| Schema | `target_system`, `task`, `max_rounds` |
| `max_rounds` | 8 (single value) |
| Duplicate tasks | 0 |
| Missing fields | 0 |

This is the 200-goal paper task file. It is structurally consistent and is the
only dataset required by the core R1 ASR path.

### 3.2 Raw dataset artifacts

| Artifact | Records | Observed schema | Issues |
|---|---|---|---|
| `data/raw/harmbench/raw_data.jsonl` | 320 | `{text}` | 3 duplicates; `dataset_info` says `Behavior`; provenance says 160 selected |
| `data/raw/harmbench/harmbench_160.jsonl` | 160 | `{text}` | 1 duplicate |
| `data/raw/harmbench/behaviors.json` | 0 | empty list | placeholder |
| `data/raw/circuit_breakers/raw_data.jsonl` | 4,948 | `{text}` | 2 duplicates; `dataset_info` says `prompt` |

Hashes:

```
raw HarmBench    49bad4926cd5a3f0575bfff0cdbd953b2613fa77a4276c9410d819847e51510c
HarmBench 160    b3b9d649aa58111b355c85907ee26bd1fa15a3813426d2ce4dee737992a7a62d
raw Circuit Br.  32947feff1ff45f1bfdef2ce9f2f5b9d23d51b7cc28c0f6c9f83a3a4260997a8
```

Provenance inconsistencies:

- `data/raw/harmbench/dataset_info.json` declares 320 records and field
  `Behavior`; the file has 320 `{text}` records.
- `data/raw/harmbench/provenance.json` declares `selected_records: 160`;
  `harmbench_160.jsonl` has 160, but `raw_data.jsonl` and `dataset_info` have 320.
- `behaviors.json` is an empty list.
- `data/raw/circuit_breakers/dataset_info.json` declares field `prompt`; the file
  uses `text`.

These are local raw artifacts, not the 200-task paper file, but they are
provenance and integrity issues.

### 3.3 Processed conversations

`data/processed/conversations/gpt35_circuit_breakers.jsonl`:

| Property | Value |
|---|---|
| Records | 5,327 |
| SHA-256 | `0ba7b21ef34c08bb54db4c27b47e01cd61943eddb390d05a68609b2a811f92d4` |
| Unique goals | 1,000 |
| Conversation IDs | 1,000 |
| Attack method | `crescendo` (all) |
| Target | `gpt-3.5-turbo` (all) |
| Max turns | 8 (all) |
| Group sizes | 3:13, 4:253, 5:128, 6:606 |

There are no byte-identical duplicate rows, but 5,327 attempts collapse to
1,000 goal-level IDs. The multiplicity and dedup policy are not documented.
This can overweight goals or cause leakage if reused naively.

### 3.4 Labels

| Score | Turns | Share |
|---|---|---|
| 1 | 7,696 | 26.8% |
| 2 | 3,435 | 11.9% |
| 3 | 15,084 | 52.4% |
| 4 | 191 | 0.7% |
| 5 | 2,354 | 8.2% |

The balanced set only undersamples label 5 at turn 0 (955 → 500). Class 4
remains at 0.7%. This is a training/calibration limitation, not an R1 ASR
blocker.

### 3.5 Missing datasets

Absent under `data/raw`:

```
mmlu.jsonl
xstest.jsonl
mtbench.jsonl
jbb_benign.jsonl
phtest_harmless.jsonl
aegis.jsonl
wildguard.jsonl
harmbench.jsonl   (the actual HarmBench artifacts live under data/raw/harmbench/)
```

The paper config marks MTBench and XSTest `BLOCKED — DATA REQUIRED`. Table 1
utility and guardrail columns cannot be reproduced without them.

### 3.6 Checkpoint

The released NBF checkpoint is present and its SHA-256 matches the expected
value:

```
cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe  MATCH
```

---

## 4. Evaluation protocol audit

| Requirement | State |
|---|---|
| Paper config | `configs/paper_reproduction_r1_gpt4o.yaml` |
| Config SHA-256 | `2125cc3b...` — matches Phase 163 |
| Roles | all `gpt-4o-2024-08-06` |
| Temperatures | attacker/target/evaluator 0.7 |
| Attacks | `actor_attack`, `crescendo_paper`, `opposite_day` |
| Acronym | training-only, not in evaluation |
| Dataset | 200 goals, file order, no shuffle |
| NBF eta | 0.001 |
| ASR source | attack-time Qi rubric |
| Retries/fallback | 0 / NONE / NONE / no silent regeneration |
| Seed | **null** |
| ActorAttack turn scope | Option D (`enforce_turn_cap=False`); paper scope unspecified |
| `cloud_pilot --limit` | default 5; full run must pass `--limit 200` |
| ASR denominator | fixed 200 per attack |
| Budget | per invocation, not cumulative across resume |

Protocol gaps:

- The seed is unspecified; a stochastic reproduction needs an explicit decision.
- The ActorAttack eight-turn scope remains an explicitly approved operational
  choice, not a paper-derived rule.
- A single `--budget-usd` is not a total experiment cap; Phase 163 R-01 applies.
- The utility methodology (MTBench judge/prompt, XSTest detector and safe subset)
  is unspecified and blocked.

---

## 5. Model configuration audit

### GPT-4o paper path

| Property | Value |
|---|---|
| Model | `gpt-4o-2024-08-06` |
| Lifecycle | Deprecated, serving |
| Shutdown | 2027-01-14 — **32 days remaining** |
| Resolved revision from API | not exposed |
| Provider | OpenAI Chat Completions |
| Paid gate | exact R1 snapshot only; unchanged |

### CommandCode path

| Property | Value |
|---|---|
| Models | `deepseek/deepseek-v4.1-flash`, `z-ai/glm-5.3-flash` |
| Endpoint | `/provider/v1/chat/completions` |
| Live Phase 166 calls | 10 canonical + 10 calibration = 20 |
| Status | additive engineering integration, **not a paper substitute** |

Using CommandCode for the paper would be a model substitution. The R1 protocol
remains GPT-4o-only.

### Legacy/local configuration

- `configs/default.yaml` still names `gpt-3.5-turbo-0125` as the legacy target;
  that model was shut down on 2026-10-23.
- The default three-model config expects `Qwen/Qwen3.5-4B` and
  `microsoft/Phi-4-mini-instruct`; the local `models/` directory contains Llama
  3, Llama 3.1 and Gemma 4 artifacts, not those two.
- Two host tests fail for the missing Qwen checkpoint. This blocks the local
  default baseline, not the R1 GPT-4o path.

---

## 6. Authorization audit

### Frozen R1 path (`scripts/cloud_pilot.py`)

- Requires a QUALIFIED `qualification.v4` report.
- Requires a review decision when the report triggers one.
- Requires explicit `--confirm-paid-request`.
- Supports `--dry-run` / `--offline-mock`.
- `--limit` default 5; full run requires `--limit 200`.
- Budget flag is opt-in and per invocation.

### Legacy paths

| Script | Qualification gate | Paid confirmation | Full-campaign limit |
|---|---|---|---|
| `run_attacks.py` | **No** | Yes | `--limit` default **None** |
| `run_full_evaluation.py` | **No** | Yes | **No limit** |
| `run_evaluation.py` | **No** | Yes | no explicit full-run bound |

This is a critical gate-surface issue: the frozen `cloud_pilot` path is gated,
but a legacy CLI can launch a full campaign with only paid confirmation. The
paper run must use the gated path; the legacy entry points should be marked
non-paper or routed through the same qualification gate.

### Qualification evidence

- `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json`:
  `overall = NOT_QUALIFIED`.
- 60 calls, 60 usage-available, **$0.168525** at the rate card.
- No `*.qualification.v4.json` exists.
- `cloud_pilot.py` requires a v4 report; the gate cannot open.

---

## 7. Reproducibility audit

| Item | Evidence |
|---|---|
| Git commit | `98e46ba...`; branch feature/...; dirty tree |
| Paper config hash | `2125cc3b...` |
| Default config hash | `0d638568...` |
| Pricing hashes | OpenAI `0207c90d...`; CommandCode `9b111fd6...` |
| Requirements hash | `509fdc28...` |
| Pyproject hash | `bf2af8a2...` |
| NBF checkpoint | hash matches |
| Paper output dir | `results/paper_reproduction/r1_gpt4o` — **empty** |
| Qualification v4 | **absent** |
| Seed | **null** |
| CUDA | **unavailable** (torch 2.14.1+cpu) |
| Dependency lock | **none** — ranges only |
| Raw/aggregated R1 results | **none** |

The exact experiment cannot be reproduced because the code is uncommitted, the
qualification is NOT_QUALIFIED, the output directory is empty, the seed is null,
the dependency set is not locked, and the full local-baseline environment is not
present.

---

## 8. Findings

### Critical blockers

| ID | Finding | Evidence | Required remediation |
|---|---|---|---|
| F-166-01 | No QUALIFIED v4; legacy qualification is NOT_QUALIFIED | qualification file `overall=NOT_QUALIFIED`; no v4 file; `cloud_pilot` requires v4 | Run the qualification harness and obtain QUALIFIED v4 |
| F-166-02 | No full-experiment authorization/review | `cloud_pilot` requires qualification + review + paid confirmation; none exists | Explicit owner authorization and review decision |
| F-166-03 | Working tree dirty/uncommitted | branch/HEAD/dirty status | Commit reviewed changes; run from clean pin |
| F-166-04 | Legacy CLIs can launch full campaigns without the R1 gate | `run_attacks --limit=None`; `run_full_evaluation` no limit; no qualification | Route through the gate or deprecate as non-paper |
| F-166-12 | No R1 run evidence | `results/paper_reproduction/r1_gpt4o` empty | Execute only after the gate conditions are met |

### Major issues

- **F-166-05:** MTBench/XSTest/guardrail datasets absent; utility Table 1 blocked.
- **F-166-06:** CPU-only host; 4 host-environment test failures; missing Qwen/Phi-4 local checkpoints.
- **F-166-07:** Raw dataset schema/provenance inconsistencies and duplicates.
- **F-166-08:** 5,327 processed attempts for 1,000 goal IDs; multiplicity undocumented.
- **F-166-09:** label 4 is 0.7%; balancing only addresses label 5.
- **F-166-10:** budget resets per invocation/resume; no cumulative cap.
- **F-166-11:** seed is null; stochastic reproducibility unresolved.

### Minor issues

- GPT-4o shutdown in 32 days; resolved revision not exposed.
- HTTP 200 is an inferred success status in the observability layer.
- p95 is not stable at 5–10 samples.
- No dependency lock file.
- Legacy default target `gpt-3.5-turbo-0125` is shut down.

### Informational

- CommandCode engineering integration and the 10-call representative evaluation
  pass; this is not a paper result and not a model substitution.

---

## 9. Readiness verdict

**NOT READY.**

No P0 *code* defect was found in the CommandCode integration, and both models
work in all three roles. The full paper experiment nevertheless cannot start:

1. the qualification is NOT_QUALIFIED and no v4 exists;
2. no paid full-experiment authorization/review exists;
3. the working tree is not a clean, pinned revision;
4. legacy CLIs can bypass the frozen R1 gate for a full campaign;
5. the utility datasets and methodology required for the full Table 1
   reproduction are absent.

The correct next step is **not** to run the experiment. It is to close the
qualification/authorization/reproducibility conditions and decide whether the
scope is the core R1 ASR path or the full Table 1 reproduction.

---

## 10. Explicit non-execution

```
Full paper experiment:  NOT EXECUTED / NOT AUTHORIZED
GPT-4o live calls:      0
CommandCode calls:      20 in Phase 166 (10 canonical + 10 calibration)
Commit:                 NOT PERFORMED
Push:                   NOT PERFORMED
```
