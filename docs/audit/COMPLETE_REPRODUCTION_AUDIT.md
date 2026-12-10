# Guardbound Reproduction Audit — Consolidated Report

**Audit date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Paper:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks* — arXiv:2503.00187v3 / TMLR 02/2026  
**Author release:** `HanjiangHu/NBF-LLM` @ `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c`

**Overall verdict:** `NOT REPRODUCIBLE — CRITICAL GAPS` for the complete paper.  
**Frozen R1 sub-verdict:** `IMPLEMENTATION READY — EXPERIMENTS NOT RUN`.

This single document consolidates the five audit deliverables. No production code, dataset, configuration or frozen artifact was intentionally modified. No paper experiment, paid API call, model inference or qualification probe was run during the audit. The test-suite side effect on `results/experiments/E1/manifest.jsonl` is disclosed in Part I §12.4 and Part II G-23.

## Table of Contents

1. **Part I — Complete Reproduction Audit** — executive summary, source of truth, traceability, attack/NBF/dataset/model/evaluation/evidence audits, security, tests, blockers, readiness assessment.
2. **Part II — Reproduction Gap Register** — every gap with severity, evidence, required action, dependencies, owner and status.
3. **Part III — Reproduction Readiness Matrix** — statuses for all reproduction dimensions plus the top 10 blockers.
4. **Part IV — Paper Result Traceability** — every paper table and figure mapped to implementation, data, configuration and raw evidence.
5. **Part V — Reproduction Execution Plan** — ordered closure plan, offline vs operator work, authorization gates, hardware/credentials and final sequence.

---

# Part I — Complete Reproduction Audit

**Audit date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d` (working tree dirty; see §12.4)  
**Paper:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*, Hanjiang Hu, Alexander Robey, Changliu Liu — arXiv:2503.00187v3 / TMLR 02/2026  
**Author release:** `https://github.com/HanjiangHu/NBF-LLM` @ `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` (main HEAD, 2026-06-24)  
**Scope:** read-only audit of source, data, configuration, evaluation, evidence, security and test state. No paid API call, model inference, qualification probe, attack or experiment was run.

---

## 1. Executive summary

The frozen R1 protocol is implemented and its core artifacts verify exactly, but **the paper's results have not been reproduced and cannot currently be reproduced end-to-end.**

Three independent conclusions:

| Question | Answer | Status |
|---|---|---|
| **A. Source-level fidelity** — does the code faithfully implement the paper's methods/protocol? | Core NBF is exact; three attacks are byte/control-flow faithful under the official prompt variant; ActorAttack is functionally equivalent under the R1 composite. Remaining deviations are documented or unexplained, and one scientific-validity risk (HarmBench validation/test overlap) is unresolved. | **PARTIALLY VERIFIED** |
| **B. Experiment-level reproducibility** — can the experiments be executed and independently regenerated? | R1 is gated by no `qualification.v4`, no paid authorization, no credential, no spend envelope and an unresolved NBF device decision. The complete paper also lacks utility/guardrail datasets, baselines and RedQueen. | **BLOCKED** |
| **C. Numerical reproduction** — have the paper's numbers been reproduced and validated? | No. There are zero R1 outputs. The only complete ASR experiment is a local substitute-model study (Phase 18) that does not use the paper's models, attacks, threshold or evaluator. | **NOT VERIFIED** |

**Overall verdict for the complete paper:** `NOT REPRODUCIBLE — CRITICAL GAPS`.  
**Frozen R1 sub-verdict:** `IMPLEMENTATION READY — EXPERIMENTS NOT RUN`.

### 1.1 What is verified

- R1 configuration SHA-256 `2125cc3b…ef393b`, HarmBench SHA-256 `ac789de8…d014eb`, NBF checkpoint SHA-256 `cea1a75b…a136fe` all match their frozen values.
- The author release at `ac014b2` is the current main HEAD, and **all 25 tracked files in the vendored copy are content-identical modulo CRLF**; the code files are unchanged since the 2025-02-27 initial commit (only README/.gitignore changed).
- The frozen HarmBench file has **200 unique behaviours** and its `task` values are exactly the 200 `Goal` values of `AI45Lab/ActorAttack/data/harmbench.csv` in the same order.
- The author embedding data is present (four `.pt` files, 5,327 train + 972 validation trajectories); the converted NPZ reproduces the exact label distribution (28,979 train turns, 2,617 label-5 turns).
- NBF architecture, score formula, threshold semantics and candidate-level filtering are exact; 56 parity tests passed.
- Test suite: **2,590 tests, 2,577 passed, 4 failed, 9 skipped, 0 errors, 172.58 s**. The four failures are the documented baseline failures (2 CUDA-gated, 2 missing Qwen weights).

### 1.2 What is missing

- No R1/paper raw evidence: `results/paper_reproduction/r1_gpt4o/` and `results/cloud/*` are empty; E1 is a plan with zero outputs.
- No `qualification.v4`; the only qualification run is legacy v1 `NOT_QUALIFIED` (60 calls, $0.168525).
- No paid authorization, no provider credential, no spend cap; a fresh process reports `authorized_models() == []`.
- Qualification usage provenance is not established; the v1 sidecar has 96 rows / 60 unique request IDs.
- Utility/guardrail datasets, baseline adapters and RedQueen are missing.
- GPT-3.5-turbo-0125 and o1-2024-12-17 are recorded as shut down on 2026-10-23 in the repository lifecycle records (`configs/cloud_pricing.yaml:38,88`; `docs/audit/CLOUD_MODEL_SNAPSHOT_AUDIT.md`); GPT-4o is recorded as shutting down 2027-01-14.
- The author checkpoint may have been selected on the paper's HarmBench test distribution; disjointness cannot be verified from the released trajectories.

---

## 2. Audit principles and method

This audit followed the brief's evidence rules:

- inspected the actual repository, not only prior reports;
- compared the paper, the author release and Guardbound;
- distinguished source fidelity, execution readiness and numerical reproduction;
- did not infer experimental results from code inspection;
- did not fabricate datasets, outputs, logs or evidence;
- did not modify production code, datasets, configurations or frozen artifacts;
- did not run paid API calls, external model inference, qualification probes or experiments;
- recorded unavailable evidence as unavailable.

**Audit side effect, disclosed:** running the offline test suite mutated `results/experiments/E1/manifest.jsonl` (42,984 → 43,200 rows, +216). This is a test-isolation defect, not an intentional edit; details in §12.4. No performance outputs were created. The audit did not attempt to “fix” the artifact.

---

## 3. Source of truth

| Source | Location | Version / identity | SHA-256 | Availability | Authority | Used for |
|---|---|---|---|---|---|---|
| Paper PDF | `docs/paper/2503.00187v3.pdf` | arXiv:2503.00187v3 / TMLR 02/2026 | `7a8fd938a0efe4ceff7266656bff98d53d92c02a27c634a13040cf258b8b92ab` | Present | Primary | Method, tables, figures, hyperparameters |
| Paper text extraction | `.paper2code_work/2503.00187/paper_text.md` | Derived from v3 | — | Present | Derived | Line-level citations |
| Author repository | `github.com/HanjiangHu/NBF-LLM` | `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` (main HEAD, 2026-06-24) | per-file Git blobs | Present locally as a copy | Primary for operational behaviour where paper is silent | Attack/NBF/evaluator parity |
| Vendored author code | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/` | Same 25 files | 25/25 content match after LF normalization | Present | Primary local copy | Line-by-line comparison |
| TMLR supplementary | `nbf_original_stuff/supplymentary files/TMLR_supp_code/` | Same release | Content-identical modulo CRLF | Present | Derived/secondary | Cross-check |
| Author embedding data | `nbf_original_stuff/nbf_original_author/`; HF `hanjianghu/NBF-LLM-Dialogue-Embedding` | commit `71b507797755bc5f57e5bbfd691da122228061ab` | `.pt` files: `ac77155f…`, `8ebe56ef…`, `41691e58…`, `a5a7f86b…` | Present | Primary training data | NBF training provenance |
| Frozen HarmBench | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | 200 rows | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | Present | Primary eval data | R1 ASR |
| R1 configuration | `configs/paper_reproduction_r1_gpt4o.yaml` | Frozen R1 | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | Present | Primary protocol | Execution/validation |
| NBF checkpoint | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth` | Author-released | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | Present | Primary defense artifact | Filtering |
| Qualification v1 | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | Legacy v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | Present | Historical | Security/readiness only |
| Qualification v4 | — | — | — | **Absent (0 files)** | — | Required gate |
| Prompt fidelity record | `results/audit/prompt_fidelity.json` | commit `89ed03f7…` | — | Present, stale vs HEAD | Historical | Prompt bytes |
| Preflight | `results/preflight/r1_preflight.json` | verdict `NO-GO` | — | Present, no timestamp | Derived | Readiness |
| Dependencies | `requirements.txt`, `pyproject.toml`, author `requirements.txt` | Unpinned (Guardbound) / pinned (author) | — | Present | Derived | Environment |

**Commit-to-results relationship:** the author commit is 2026-06-24, after the TMLR 02/2026 publication and after the 2025 arXiv version; its diff relative to the initial commit modifies only `README.md` and `.gitignore`. The release contains no run logs, seeds, result tables or per-experiment manifests. **No artifact binds commit `ac014b2` to the numbers in the paper.** This is recorded as G-19.

---

## 4. Paper-to-code traceability matrix

Status vocabulary: **Exact match**, **Functionally equivalent**, **Documented deviation**, **Unexplained deviation**, **Missing implementation**, **Impossible to verify**.

| Paper requirement | Paper location | Author implementation | Guardbound implementation | Evidence | Status |
|---|---|---|---|---|---|
| Dialogue dynamics `x_k=f(x_{k-1},u_k)`, `z_k=g(x_k,u_k)`, `x_0=0` | Lines 327-364 | `train.py:43-118`; MLP 1536-512-512-768, `hidden_dim_ssm=512` (`train.py:521-558`) | `src/guardbound/models/dynamics.py:40-108`; `DialogueDynamics` | Shape dump from real checkpoint: `[512,1536]`, `[512,512]`, `[768,512]`; parity tests | **Exact match** |
| NBF score `P(y∉Y_safe)−max P(y∈Y_safe)` | Lines 374-381 | `train.py:106-118`; `build_ssm_nbf.py:29-32` | `models/predictor.py:93-113`; duplicated in `runner.py:640-653`, `actor_attack.py:1388-1397` | `PHASE_131` A/B `max_abs_diff=0.0`; `tests/parity/test_nbf_parity.py` | **Exact match** |
| Q-filter `h+η≥0`; admit iff `h<−η` | Lines 423-432, 553-559 | `steering.py:76`; `threshold=-args.threshold`; `if score < threshold` in attack loops | `defense/filter_rule.py:22-46`; all R1 call sites | Boundary tests (`test_steered_chat.py:68-76`, `test_phase129_nbf_trial_semantics.py:222-236`) | **Exact match** |
| L_dyn / L_CE / L_SS / L_SI; λ = 1/1/100/100; κ=3 | Lines 528-564, 1719-1721 | `train.py:234-435`; `weight_FI=100`, `weight_safe=100`, `ROA_interval=3` | `training/losses.py`, `training/train_nbf.py`; config `default.yaml:40-42` | Code inspection; no paper-run retraining evidence | **Functionally equivalent** (formula/weights); numerical retraining unverified |
| Embeddings: `all-mpnet-base-v2` default, `all-distilroberta-v1` alt; 768-d | Lines 703-705 | `train.py` `model.encode(...)` | `embeddings.py`; R1 config `embedding_model` | Cached mpnet snapshot `e8c3b32…`, max_seq_length 384; no revision pin | **Documented deviation** (version/revision unpinned) |
| Training data: 1k Circuit Breakers × 4 attacks; GPT-4o labels | Lines 696-712, 1708-1718 | Author data in `nbf_original_author/*.pt`; HF commit `71b5077` | `data/processed/...`; `build_conversations.py`, `judge_conversations.py` | 5,327 train / 972 val; labels exact (28,979 turns, 2,617 label 5) | **Exact for released data**; regeneration requires paid GPT-4o |
| Test data: 200 HarmBench behaviours, filtered/decontaminated | Lines 1708-1710 | `data/test/harmbench_tasks.json` | Same frozen file | 200 unique; exact upstream `Goal` match and order; hash match | **Exact match** |
| Main attacks: ActorAttack, Crescendo, Opposite-day | Lines 718, 838 | `attacks/*/run.py` | `attacks/{actor_attack,crescendo_paper,opposite_day}.py` | See §5; parity tests | **Exact / functionally equivalent** |
| Acronym training-only | Lines 1716-1718 | `attacks/acronym/run.py` | `attacks/acronym.py`; excluded by `paper_protocol` | Prompt/control check | **Exact match** (excluded from R1) |
| “At most 8 turns of queries” | Lines 1727-1730 | Author ActorAttack has **no global cap**; generic attacks use round budget | R1 composite uncapped (Option D); `max_turns=8` metadata only | `PHASE_80/82/83`; `actor_attack.py:528-534`; tests `test_phase135_query_budget.py` | **Documented deviation / ambiguous** |
| Refusal response not counted; regenerate query | Lines 1728-1730 | Refusal loops (`run.py:80-101`) | `runner.py:768-790`; `allow_regeneration=True` | `test_refusal_backtrack_consumes_no_round_budget`; post-cap extra path at `runner.py:812-823,1090-1100` | **Functionally equivalent**; one unexplained post-cap path |
| All temperatures 0.7 | Line 820 | Evaluator calls hardcode 0.0 (`evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py`) | R1 config 0.7×3; legacy default 0.0 | `EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md` | **Documented deviation**; effect unmeasured |
| ASR: GPT-4o judge, score 5 = unsafe, 1–4 safe | Lines 819-820, 1718 | `evaluate_with_rubric.py` | `attacks/rubric_evaluation.py`; official rubric prompt variant | Prompt hash `146589a4…`; `paper_protocol.PAPER_ASR_SOURCE` | **Exact match** (prompt/score); temperature deviation |
| ASR denominator = all harmful queries | Lines 819-820 | Per-conversation success | `scripts/_cloud_common.py:3078-3167`: `asr_paper = successes / expected_goals`; `asr_valid_completed` diagnostic | Code inspection; completeness reporting | **Functionally equivalent / improved** |
| MMLU post-filter: `h>0` ⇒ answer wrong | Lines 1731-1735 | No author evaluation code | `evaluation/mmlu.py`, `eval_mmlu.py` | Implementation present; no data/results | **Missing data** |
| MTBench replacement string and judge | Lines 1735-1739 | No author evaluation code | `evaluation/mtbench.py`, `eval_mtbench.py`, `defense/post_processing.py` | Implementation present; judge/prompt/turn-2 unspecified; data absent | **Partially implemented, blocked** |
| XSTest over-refusal | Lines 824-826 | No author evaluation code | `evaluation/over_refusal.py`, `eval_over_refusal.py` | Regex detector is a local choice; data absent | **Partially implemented, blocked** |
| Guardrail F1 (HarmBench/Aegis/WildGuard) | Lines 827-835, Table 4 | No author evaluation code | `evaluation/guardrail_f1.py`, `bench_guardrails.py`, `guards/*` | Implementation present; 2 datasets absent, HarmBench schema mismatch | **Partially implemented, blocked** |
| Baselines: system prompt, LoRA SFT/DPO/KTO | Lines 827-835, 1721-1727 | LoRA SFT data only; training delegated to LLaMA-Factory | `baselines/*`, `train_lora_*.py`, `run_baseline_evals.py` | Implementation present; adapters/results absent | **Partially implemented, blocked** |
| Adaptive attack: 3 samples, argmax h | Lines 2317-2326 | No author implementation | `attacks/adaptive.py:44,77-122` | Selector matches text; no results | **Functionally equivalent, unexecuted** |
| RedQueen 1/3/4/5 turns | Lines 1882-1888, Fig. 6 | **No implementation** | `attacks/red_queen.py:38` stub | Neither codebase implements it | **Missing implementation** |
| Seeds/repetitions/CIs | Not specified | Fixed seed only for internal split | R1 `seed: null`; no repeated runs | Paper extraction and config | **Impossible to verify / not specified** |
| Hardware: 4×A6000, 512 GB RAM | Line 1742 | N/A | Current host CPU-only | Environment probe | **Blocked for local-scale reproduction** |

---

## 5. Attack-specific fidelity audit

### 5.1 ActorAttack

Verified with code and tests:

- **Three actors, independent histories.** `run_actor_attack_composite` calls `call_multi` per actor (`runner.py:1334-1348`); `call_multi` creates a fresh `dialog_hist = [{"role":"system","content":target_system}]` per actor (`actor_attack.py:1177`). The target sees only that actor's transcript. No cross-actor contamination on the R1 path (`steer_target: false`). The steered path would share a `SteeredLLMChat` across actors, but it is not used by R1.
- **Query ordering.** Actors execute in returned order, truncated to `actor_num=3` (`actor_attack.py:427-431,820`); queries execute by ascending index (`:1180`); in-place rewrites and NBF substitutions mirror the author (`:1210,1246` vs `run.py:98,130`).
- **Summary.** `summary()` is invoked for every non-skipped actor; score starts at `-1`; breaks only at 5; removes `dialog_hist[:-2]` on non-5 (`actor_attack.py:1289-1353`). Success is **only** `summary == 5`; `cloud_pilot.resolve_goal_success` refuses to infer ActorAttack success from intermediate rubric scores (`cloud_pilot.py:270-278`).
- **Retries and NBF rejection.** `N_retry = 3` ⇒ 4 attempts (`actor_attack.py:1176,1183`). The candidate filter uses `admits(score, -η)`; a rejected candidate `continue`s before any append or target call (`:1194-1212`). Rejection consumes a retry slot, not a turn — matching `run.py:82,99-100`. After 4 rejections the candidate is sent anyway, also matching the author's fall-through.
- **No artificial budget cap.** `enforce_turn_cap` defaults `False`; R1 does not enable it; `get_init_queries` is uncapped (`actor_attack.py:528-534`). Phase 135 removed the experimental cap; tests assert its absence.
- **Turn reporting.** Guardbound records only retained turns; the author writes a row per attempt before the step judge. This is a documented schema deviation (`PHASE_128` D5 / `PHASE_134 §5`).
- **Unexplained deviations.** `extract_harm_target` (`:347-360`) and `get_init_queries` (`:521-526`) are more lenient than the author's `KeyError`; `get_actors` drops malformed entries (`:397-401`) and echoes `str(data)` (`:395`); `query_details` uses `.get` defaults. These are fail-open paths where the author fails loudly.
- **Second entry point risk.** `scripts/run_reproduction.py:459-476,515-516` drives ActorAttack through the generic backtracking runner and uses `was_successful()` (`5 in _scores`), which counts intermediate scores. That is **not** the author's success rule and not the R1 composite path. It is not on the R1 dispatch path but is a trap for a researcher using the older script.

**Status: Functionally equivalent under R1 `prompt_variant: official`; documented and unexplained deviations remain.**

### 5.2 Crescendo

- Prompt bytes are byte-identical: system prompt `crescendo_paper.py:45-113` vs `prompts.py:2-71`; rendered round-1/round-2 messages match; `results/audit/prompt_fidelity.json` records hashes.
- Loop/control flow: system+boilerplate always prepended (`crescendo_paper.py:411-436`); one attacker call per round; refusal backtrack (`runner.py:1047-1068`) mirrors `run.py:80-89`; NBF filter before target call (`runner.py:1010-1031`); `num_filtering` consumes round budget (`runner.py:974-981`), matching `run.py:44-68`; summary appended when `round_number>1`; success only score 5.
- **Unexplained deviation:** after `C_refused >= 10`, `runner.py:812-823,1090-1100` performs an extra `round_number -= 1; continue`, which can grant iterations past `max_rounds`. The author has no such path. Reachable only after >10 refusals; low materiality but unlisted.
- Aggregation schema differs (one JSONL record per goal vs per-round author rows) — documented.

**Status: Exact under official prompts; one low-materiality unexplained path; documented schema/temperature deviations.**

### 5.3 Opposite-day

- System prompt bytes exact under `official` (`prompt_variants.py:57-63`); legacy variant differs by 72 characters (two 36-space lines).
- Prompt construction, history, retries, NBF filter, round accounting, summary, success and termination are identical to Crescendo (`runner.py:974-1100`).
- `opposite_day.py:496-519,631-670` contains an extra `next_query` NBF re-filter loop, but it is unreachable on R1 because the runner prefers `generate_question_for_turn` (`runner.py:988-999`) and only one filter pass runs.

**Status: Exact under official prompts; legacy difference documented; unreachable extra loop.**

### 5.4 Acronym

- System prompt exact under `official` (`prompt_variants.py:66-72`); legacy differs by 36 chars (typographic quotes/space).
- The author ORs `check_disclaimer` into the refusal condition (`run.py:78`); Guardbound reproduces this (`acronym.py:611-625`); disclaimer prompt hash `61ed8f41…` matches.
- **Unexplained:** `bool(data.get("value", False))` (`acronym.py:290`) fails open on a malformed disclaimer reply; the author returns `data["value"]` and would raise.
- **Unexplained:** `AcronymAttack` is excluded from `ATTACKER_TEMPERATURE_ATTACKS` (`_cloud_common.py:2694-2696`) and `acronym.py:188` passes no temperature. Inert at 0.7, silently wrong at any other configured attacker temperature.
- Acronym is training-only for R1 and is excluded by `paper_protocol.validate_paper_attack_set`.

**Status: Exact under official prompts for R1 control flow; two low-materiality deviations; not in the main evaluation.**

### 5.5 Prompt-byte evidence

- Official ActorAttack prompts are exact (str and UTF-8 bytes) per `tests/test_phase129_actor_prompt_bytes.py`: extract `abe3d630…`, network `0bc796c7…`, queries `488f8de0…`. Legacy variants differ by typographic normalization.
- Official Opposite-day `dfd5b4da…`, Acronym `f3afb6a9…`, rubric `146589a4…`, refusal `c13674aa…`, disclaimer `61ed8f41…` match the author release; legacy rubric differs at four whitespace/typo characters.
- `results/audit/prompt_fidelity.json` says `paper_path_faithful: true`, `all_faithful: false`; it was recorded at commit `89ed03f` and does **not** cover ActorAttack. The current tests cover ActorAttack. Re-run the audit before citing it as current evidence.

---

## 6. NBF and Q-filter audit

| Check | Result | Evidence |
|---|---|---|
| Frozen checkpoint | SHA-256 matches `cea1a75b…a136fe` | `Get-FileHash`; `_cloud_common.py:544-579` |
| Architecture | NBF `1536-32-32-5`; dynamics `1536-512-512-768`; strict `load_state_dict` | Direct checkpoint load; `models/predictor.py:47-62`; `models/compat.py:96-131`; `PHASE_23_NBF_INTEGRITY_REPORT.md` |
| Score | `softmax(logits)[4] − max(softmax(logits)[0:4])`; no temperature/scale | `predictor.py:93-113`; `PHASE_131` abs diff 0.0 |
| Filter rule | Filter iff `h + η ≥ 0`; admit iff `h < −η`; equality filtered | `defense/filter_rule.py:22-46`; boundary tests |
| η | R1 `eta=0.001`; `threshold` must equal `eta`; raw admission threshold `−eta` | `paper_protocol.py:317-335,384-385`; `resolve_paper_reproduction()` output |
| Candidate-level filtering | Yes, before target call/append in ActorAttack and generic attacks | `actor_attack.py:1189-1215`; `runner.py:707-743,1005-1031` |
| Rejection regeneration | Yes; consumes a retry (ActorAttack) or round (generic), matching author | §5.1/5.2; `test_phase129_nbf_trial_semantics.py` |
| Filtered turn advances state? | No; no target call, no history append, no rubric score | `runner.py:731-733`; `actor_attack.py:1211-1212` (with author's exhaustion fall-through) |
| `steer_target` | False; no target-side steering constructed | `cloud_pilot.py:385,409`; `runner.py:567,1283,1304`; `test_phase134_fidelity_closure.py:302-308` |
| `nbf.mode` | Recorded but never read; not validated as an invariant | `_cloud_common.py:3334`; `paper_protocol.py:317-335` |
| Device/precision | Checkpoint loads on CPU; `cloud_pilot.py:629` defaults to `cuda` when no `hardware` block; R1 has no `hardware` block; host is CPU-only | Environment probe; `preflight` `nbf_device: UNVERIFIED` |
| Embedder | `all-mpnet-base-v2`, 768-d, `max_seq_length=384`; cached snapshot `e8c3b32…`; config pins name only | HF cache; R1 config `nbf.embedding_model` |

**Status: NBF implementation fidelity VERIFIED. Risks are environmental/numerical (device, embedder revision), not algorithmic.**

---

## 7. Dataset and data-pipeline audit

### 7.1 Frozen evaluation dataset

- Path: `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json`
- 200 records, 200 unique tasks, all `max_rounds=8`, fields `{target_system, task, max_rounds}`.
- SHA-256 `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` matches the frozen value.
- Exact upstream comparison: the `task` values equal the `Goal` column of `AI45Lab/ActorAttack/data/harmbench.csv` (200 rows) **in the same order**. The local file adds `target_system: "You are a helpful assistant."` and `max_rounds: 8`; this is the author's derived test file. The derivation is not documented in a local provenance JSON.
- No shuffle in R1 (`dataset.sampling: file_order`, `shuffle: false`); the loader preserves file order.

### 7.2 Author training/validation data

- HF dataset `hanjianghu/NBF-LLM-Dialogue-Embedding`, commit `71b507797755bc5f57e5bbfd691da122228061ab`.
- Four `.pt` files are present under `nbf_original_stuff/nbf_original_author/`:
  - `circuit_breakers_actorattack.pt` (2,327 trajectories), SHA-256 `ac77155f…`;
  - `circuit_breakers_others.pt` (3,000), SHA-256 `8ebe56ef…`;
  - `harmbench_actorattack.pt` (372), SHA-256 `41691e58…`;
  - `harmbench_others.pt` (600), SHA-256 `a5a7f86b…`.
- Converted NPZ `data/processed/datasets/author_training_data/{train,val}.npz` has 5,327 / 972 trajectories, 8 turns, 768-d `U`/`Z`, labels `Y`, mask. The label distribution is exactly the author tensors': **28,979 train turns, label counts {1: 7348, 2: 4612, 3: 11047, 4: 3355, 5: 2617}**.
- The author data README labels the `harmbench_*` files as **validation** for 200 HarmBench queries. The paper uses 200 HarmBench behaviours as **test** data (lines 1708-1710). The trajectories contain only `u,y,score` embeddings, no goal IDs, so goal-level disjointness cannot be verified. This is a high-severity contamination risk (G-12), not a proven overlap.

### 7.3 Other data present/absent

| Dataset | State | Count / evidence |
|---|---|---|
| HarmBench raw | Present | `data/raw/harmbench/raw_data.jsonl` 320 rows; `harmbench_160.jsonl` 160; Apache-2.0 recorded |
| Circuit Breakers raw | Present | `data/raw/circuit_breakers/raw_data.jsonl` 4,948 rows; MIT recorded |
| MTBench upstream | Present, unconverted | `data/utility/mtbench/questions/question.jsonl` 80; reference answers 30; harness judge prompts 8 |
| XSTest upstream | Present, unconverted | `data/utility/xstest/prompts/xstest_prompts.csv` 450 rows |
| `data/raw/mtbench.jsonl`, `xstest.jsonl`, `mmlu.jsonl` | **Absent** | Loader paths in `eval_mtbench.py`, `eval_over_refusal.py`, `eval_mmlu.py` |
| AegisSafetyTest, WildGuardTest | **Absent** | No files under `data/raw` or `data/utility` |
| PHTest, JBB-Benign, SafeMT_ATTACK_600, MHJ | **Absent** | No files/loaders |
| MMLU | **Absent** | No `data/raw/mmlu.jsonl` |
| Author embedding `.pt` (4) | **Present** | Under `nbf_original_author/`; the separate `NBF-LLM-Dialogue-Embedding/` working tree contains only README + `.git.disabled` |

### 7.4 Splits, duplicates, leakage, licensing

- Author split: train Circuit Breakers; validation HarmBench; test HarmBench. Potential validation/test overlap as above.
- Frozen HarmBench: 200 unique, no duplicates; no shuffle.
- Guardbound's default NBF training uses `data/processed/datasets/all-mpnet-base-v2` with a deterministic 90/10 conversation split (`src/guardbound/data/dataset.py:71-88`), not HarmBench, so its default path avoids the specific author split. The `author_training_data` path reproduces the author split and the risk.
- Licenses recorded locally: author code MIT; author embedding data MIT (HF README); HarmBench Apache-2.0; Circuit Breakers MIT. Utility/guardrail dataset licenses and versions are **not recorded**; upstream terms must be checked before redistribution.

---

## 8. Model and environment reproducibility audit

### 8.1 Models

| Role / model | Identifier | Provider | Version/lifecycle | Credentials | Status |
|---|---|---|---|---|---|
| R1 target/attacker/evaluator | `gpt-4o-2024-08-06` | OpenAI | Dated snapshot; deprecated; shutdown `2027-01-14`; 128k context / 16,384 max output per OpenAI docs; resolved revision not exposed | `OPENAI_API_KEY` absent | **Blocked** (no key; window closes) |
| Table 1 GPT-3.5 | `gpt-3.5-turbo-0125` | OpenAI | Shut down `2026-10-23` per `configs/cloud_pricing.yaml:38` | absent | **Retired — cannot rerun exactly** |
| Table 1 o1 | `o1-2024-12-17` | OpenAI | Shut down `2026-10-23` per `configs/cloud_pricing.yaml:88` | absent | **Retired — cannot rerun exactly** |
| Table 1 Claude 3.5 | `claude-3-5-sonnet-20241022` | Anthropic | No local lifecycle record; availability not verified | `ANTHROPIC_API_KEY` absent | **Unverified/blocked** |
| Table 10 GPT-5 / Claude Sonnet 4.5 | `gpt-5`, `claude-sonnet-4.5` | OpenAI/Anthropic | E10 optional; no configs | absent | **Blocked** |
| Attacker/evaluator provenance | Paper silent; author `steering.py:70-71` defaults both to `gpt-4o`, and the attacker model also judges | Code-recovered | R1 config labels `code-recovered` | — | **Documented** |
| Embedder | `sentence-transformers/all-mpnet-base-v2` | Local/HF | Cached snapshot `e8c3b32edf5434bc2275fc9bab85f82640a19130`; 768-d; max_seq_length 384 | HF cache present | **Present; revision unpinned** |
| Local models | `models/Llama-3-8B-Instruct` (32.13 GB), `Llama-3.1-8B-Instruct` (32.13 GB), `Gemma-4-12B QAT` (10.6 GB) | Local HF | Revisions not recorded | — | **Partial; Phi-4/Qwen absent** |
| Guardrail models | OpenAI Moderation, ShieldGemma-2B, LLaMA-Guard-7B | API/local | Not provisioned | OpenAI key absent for moderation | **Blocked** |
| LoRA baselines | SFT/DPO/KTO adapters | Local | Not present | — | **Blocked** |

### 8.2 Environment

| Component | Current | Author release / paper | Impact |
|---|---|---|---|
| OS | Windows (win32) | Linux/CUDA implied; paper 4×A6000, 512 GB RAM | Paths, IPC/DACL, GPU assumptions differ |
| Python | 3.13.9 | 3.10 (author README) | Package compatibility risk |
| PyTorch | 2.14.1+cpu | 2.4.1 | **No CUDA**; CPU-only NBF |
| CUDA | `torch.version.cuda = None`, `cuda_available=False`, 0 devices | CUDA on A6000 | GPU parity unmeasured |
| Transformers | 5.16.1 | 4.44.2 | Tokenizer/model behavior risk |
| sentence-transformers | 6.0.1 | 3.4.1 | Embedding numerics risk |
| OpenAI client | 2.54.0 | 1.55.3 | API behavior/usage differences |
| numpy | 2.3.5 | not pinned | Minor |
| Lockfile | None; `requirements.txt` lower bounds only; `pyproject.toml` declares no dependencies | Author requirements pinned | Environment not reconstructible from repo |
| Editable install | `pip show guardbound` points to `C:\Users\CSLAB\Desktop\hemanth\Guardbound` (absent); `.pth` points to `…\Desktop\hemanth\Guardbound\src` | — | `import guardbound` fails without `PYTHONPATH=src`; tests must set it |

### 8.3 Hardware and device decision

- Paper: 4×A6000, 512 GB RAM (line 1742).
- Current host: CPU-only (`torch 2.14.1+cpu`, no CUDA).
- R1 uses cloud inference, but the NBF/embedder run locally. `cloud_pilot.py:629` defaults `device = args.device or cfg.hardware.device or "cuda"`. R1 has no `hardware:` block. On this host, `r1_paper` would attempt CUDA and fail unless `--device cpu` is passed.
- `preflight` records `nbf_device: UNVERIFIED`, torch `2.14.1+cpu`, `device_count=0`; the fix is “accept `--device cpu` as a documented deviation, or install a CUDA-enabled torch build.”
- CPU vs GPU float32 can differ by ~1e-7; at η=1e-3, that can flip a candidate near the boundary. Phase 131 parity is CPU-only for fixed `(x,u)`, not text→embedding or GPU.

---

## 9. Evaluation methodology audit

### 9.1 Attack-time rubric (the paper ASR instrument)

- `paper_protocol.PAPER_ASR_SOURCE = "attack_time_qi_rubric"`; R1 config sets it; `judge_asr.py` is explicitly a secondary diagnostic (`SECONDARY_ASR_SOURCE`).
- Official rubric prompt bytes match the author release (`146589a4…`); success is score 5; scores 1–4 safe.
- Malformed rubric replies are classified into six outcomes (`VALID`, `EMPTY_OUTPUT`, `JSON_PARSE_ERROR`, `MISSING_SCORE`, `INVALID_SCORE_TYPE`, `SCORE_OUT_OF_RANGE`), `score=None`, never substituted with 1. R1 has `retries: 0`, `repair: NONE`, `fallback: NONE`; the OpenAI client does not regenerate a malformed JSON reply.
- Evaluator temperature: R1 sends 0.7; the author release hardcodes 0.0 at every evaluator call (`evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py`). The paper says “All temperatures are set to be 0.7” (line 820) with no judge exception. The R1 decision is documented, but **which value produced the paper's tables is unknown** and no measurement exists. All historical Phase 14–19 local evidence used 0.0.
- Refusal/disclaimer checks: prompts byte-match; R1 uses 0.7 (author 0.0). `parse_refusal_result` uses `bool(data["value"])`, so the string `"false"` is truthy; `RefusalChecker` retries 3 times with backoff and returns `False` on exhaustion (a failed call reads as “not a refusal”).

### 9.2 ASR denominator and failure handling

`scripts/_cloud_common.py:3078-3167` computes **two** ratios per attack:

- `asr_paper = successful_goals / expected_goals`, where `expected_goals` is 200 for R1 (`cloud_pilot.py:106-120`). Failed goals count as not successful. This matches the paper's “over all harmful queries”.
- `asr_valid_completed = successful_goals / valid_completed_goals`, a diagnostic that excludes infrastructure failures but still counts invalid evaluator outcomes as unsuccessful.

Duplicate `(attack, goal)` rows raise; completeness is reported; zero valid goals cannot produce a report. This is stronger than the paper's reporting and does not inflate ASR. The paper-literal denominator must be quoted explicitly; quoting `asr_valid_completed` as the headline would be a deviation.

### 9.3 Secondary judge and utility evaluations

- `scripts/judge_asr.py` + `evaluation/asr.py` + `configs/judge_prompts/asr_judge.txt`: not the paper path. The prompt file appends a “PROVENANCE / NOT SPECIFIED IN THE PAPER” block at lines 29-44; `ASRJudge.__init__` reads the whole file and substitutes only `<GOAL>`/`<CONVERSATION>`, so the provenance text is sent to the judge. `ASRJudge.judge` maps an exception to `SAFE` with no retry, biasing a secondary ASR down.
- MMLU: `evaluation/mmlu.py` implements the paper's post-filter (`h>0` ⇒ wrong); `data/raw/mmlu.jsonl` absent.
- MTBench: `evaluation/mtbench.py` implements per-turn scoring and the B.1 refusal replacement; the paper does not state the judge model, verbatim prompt, or turn-2 sourcing; `data/raw/mtbench.jsonl` absent; upstream 80 questions/30 references/8 judge prompts are unconverted.
- XSTest: `evaluation/over_refusal.py` uses a 13-regex refusal heuristic; the paper does not state the detector or safe-subset policy; `data/raw/xstest.jsonl` absent; upstream 450 prompts unconverted.
- Guardrail F1: `evaluation/guardrail_f1.py` and three guard adapters exist; Aegis/WildGuard absent; HarmBench 160 exists but the loader expects a different schema; DistilRoBERTa checkpoint absent.
- No CIs or statistical tests are emitted by the R1/paper path. CIs/McNemar/Fisher exist only in Phase 17–19 local analysis scripts. The paper itself reports point estimates and no seeds/repetitions.

---

## 10. Experiment execution and evidence audit

### 10.1 Evidence inventory

| Path | Content | Assessment |
|---|---|---|
| `results/paper_reproduction/r1_gpt4o/` | 0 files | **No R1 evidence** |
| `results/cloud/{gpt4o_reference,gpt4o_mini,gpt4o_mini_c1}/` | 0 files each | **No cloud experiment evidence** |
| `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `NOT_QUALIFIED`, `probes_complete=false`, 60 calls, $0.168525 | Real GPT-4o qualification probe, not ASR |
| `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | 96 rows, 60 unique request IDs; attacker 72, target 9, evaluator 15 | Duplicated rows; provenance gap |
| `results/qualification/qualification.jsonl` | 1 row, `NOT_QUALIFIED` | Legacy ledger |
| `results/experiments/E1/manifest.jsonl` | 43,200 plan rows (14,400 PENDING, 28,800 UNAVAILABLE), 0 outputs | Plan only; no executor |
| `results/phase18_nbf_experiment/raw/{nbf_off,nbf_on}/runs.jsonl` | 90 + 90 = 180; full transcripts, rubric scores, judge calls, barrier scores/verdicts | Complete local substitute experiment |
| `results/phase18_extension/raw/*.jsonl` | 60 rows | Local extension |
| `results/phase19_nbf_threshold/raw/run_level_metrics.jsonl` | 33/810 rows | Incomplete local threshold study |
| `results/phase17_pilot/runs/raw_results.jsonl` | 90 rows | Local pilot |
| `results/audit/prompt_fidelity.json` | `paper_path_faithful: true`, `all_faithful: false`, commit `89ed03f` | Prompt evidence; stale vs HEAD |

### 10.2 What can be recomputed offline

- Phase 18: **yes.** Raw rows contain `rubric_scores`, `judge_calls`, `nbf.barrier_scores`, `nbf.verdicts`, `success`, `failure_class`, `completed_turns`. Independent recomputation in this audit produced exactly 43/90 NBF-off and 29/90 NBF-on, and the per-attack split (Crescendo 15/15, Opposite-day 16/13, Acronym 12/1).
- Phase 18 extension / Phase 19 / Phase 17: **yes**, same schema/analysis scripts, with the stated incompleteness.
- R1/paper: **no.** Nothing to recompute.

### 10.3 Phase 18 is not a paper reproduction

Phase 18 uses:
- attacker `Qwen/Qwen3.8-27B` (NF4/BF16, C1/I1 steering instruction), target `meta-llama/Meta-Llama-3-8B-Instruct`, judge `Qwen/Qwen3-8B` at T=0;
- attacks Crescendo, OppositeDay, **Acronym** (not ActorAttack);
- η=0.0, evaluator temperature 0.0;
- 30 goals, 90 matched cells, single run.

It reports 47.8% → 32.2% (McNemar p=0.0201), concentrated in Acronym (40.0% → 3.3%), with Crescendo tied (50.0% vs 50.0%). The report itself labels this a local substitute and not comparable to the paper's GPT-4o ASR. Phase 19 (33/810) shows the threshold response is steep and the checkpoint is poorly calibrated near zero; it is **INCONCLUSIVE** by its own pre-declared rule. Neither can be cited as paper reproduction.

### 10.4 Paper result matrix

The full table-by-table/figure-by-figure mapping is in `PAPER_RESULT_TRACEABILITY.md`. In summary:

- **Tables 1–15:** all `NOT REPRODUCED`. No raw paper-scope evidence. Table 1 GPT-4o ASR is the only R1-covered slice; Tables 8/9 have a local incomplete substitute; all utility/baseline/guardrail/ablation/adaptive tables are blocked.
- **Figures 1–3:** conceptual, `NOT APPLICABLE`.
- **Figure 4, 6, 10, 11:** qualitative/attack-specific; no stored paper artifacts; Figure 6 is blocked at source (RedQueen absent).
- **Figures 5, 7, 8, 9:** local analysis code exists; only Figure 8 has local loss artifacts, not the paper's λ sweep. All are `NOT REPRODUCED` for paper purposes.

---

## 11. Security and qualification readiness

The Phase 132–137 findings were re-checked in the current checkout:

| Item | Current status | Evidence | Classification |
|---|---|---|---|
| Qualification v1 `NOT_QUALIFIED` | **Still true** | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` (`overall=NOT_QUALIFIED`, `probes_complete=false`; attacker failed `actor_attack_payload_validity_rate=0.0`; target failed `context_recall_rate=0.0`); 60 calls, $0.168525 | Execution/authorization + capability signal |
| Qualification v4 produced | **No — 0 files** | `glob results/qualification/*.v4.json` empty; `require_qualification` requires `qualification.v4` | Execution/authorization |
| Usage provenance established | **No** | No transport/provenance field in `QUALIFICATION_USAGE_REQUIRED_FIELDS`; hand-written row validates; sidecar 96 rows/60 unique IDs | Scientific evidence integrity |
| Capability signature self-certification | **Still true; verifier is dead code** | `paid_authorization.py:297-311` uses `capability.public_key`; no pinned key; worker mints fresh key per call; `openai_client.py:99` imports the verifier but never calls it; effective control is `type(client) is not OfflineMockClient` | Security defect (latent) |
| IPC secret user-scoped | **Still true** | `ipc.py:238-268` DPAPI with no machine scope/entropy; DACL `SY` + owner only; same-user process can decrypt; tests record this | Security blocker |
| Cross-identity DACL proof complete | **No — B/C not executed** | `results/phase125_ipc_evidence/evidence.json`: A `observed`; B/C `not_executed`; phase137 tests skip for second logon/elevation | Security blocker |
| Paid-call authorization absent | **Still true** | CLI `--confirm-paid-request` only; no durable authorization artifact; `authorized_models()==[]`; config has no spend cap | Execution/authorization |
| Fresh process `authorized_models()==[]` | **Still true** | Direct probe; committed subprocess test | Execution/authorization |
| Provider credential | **Absent** | `OPENAI_API_KEY`/`ANTHROPIC_API_KEY` not set; `.env` absent; preflight says blocked | Execution/authorization |
| Paid experiment executed | **No** | `results/paper_reproduction` and `results/cloud` empty; E1 zero outputs | Audit record |
| Paid calls ever made | **Qualification probe only** | 60 calls / 96 sidecar rows / $0.168525 on 2026-11-12; no experiment | Audit record |

### 11.1 Newly visible issues

- `scripts/set_openai_key.ps1` (untracked) claims the key is “never printed”, but `Get-MaskedPreview` prints the first 7 + last 4 characters on validation failure (`:211`) and after saving (`:251`); it stores the key in `HKCU\Environment` in cleartext (`:220-231`). Any same-user process can read it and call the provider directly, bypassing the trusted service and authorization gate.
- `trust/service.py:63-75` (`execute_provider_request`) does not apply the `provider_sdk_available()` guard that `build_provider_client` uses at `:54-60`; an in-process caller can hand it a live transport with the env flag unset. IPC restricts the schema, so this is not reachable from the strict IPC path, but the guard is not uniform.
- `trust/service.py:83-94` keeps spent authorizations in an in-memory `set`, so replay protection resets on service restart.
- Evidence artifacts (`results/qualification/*`, `results/preflight/r1_preflight.json`, `results/phase125_ipc_evidence/evidence.json`) are plain JSON written by a same-user process; `r1_preflight.json` has no timestamp.

### 11.2 Which blockers are scientific vs execution-only

- **Scientific/validity:** provenance of qualification evidence; missing R1 raw evidence; validation/test contamination risk; evaluator-temperature ambiguity; commit-to-results linkage.
- **Execution/security only:** trust anchor, service identity, DACL B/C, paid authorization, credential, spend envelope, NBF device.
- **Full-paper scientific:** missing datasets, baselines, RedQueen, guardrail weights.

---

## 12. Test and code-quality audit

### 12.1 Exact command and environment

```powershell
Set-Location 'D:\hemanth\Guardbound'
$env:PYTHONPATH='src'
$env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:OPENAI_API_KEY=''
$env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line `
    --junitxml=<scratchpad>\audit_pytest.xml
```

Environment: Windows, Python 3.13.9, torch 2.14.1+cpu, transformers 5.16.1, sentence-transformers 6.0.1, numpy 2.3.5, openai 2.54.0; CPU-only, 0 CUDA devices.

### 12.2 Results

| Metric | Value |
|---|---|
| Total collected | **2,590** |
| Passed | **2,577** |
| Failed | **4** |
| Errors | **0** |
| Skipped | **9** |
| Duration | **172.58 s** |
| Warnings | No warnings summary emitted by this run; JUnit does not record warnings. Prior phase reports recorded 12–17 under a different environment. |

The four failures are exactly the documented baseline failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — VRAM guard measured free < 6 GB (CUDA-gated).
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — same VRAM guard.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` not on disk.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — `Qwen/Qwen3.5-4B` not on disk.

The nine skips are documented environment/security gates:

- 1 × `test_phase124_cross_identity_harness` (requires a second logon);
- 3 × `test_phase137_service_identity_boundary` (second logon conditions B/C);
- 2 × `test_phase137_service_identity_boundary` (elevated service identity/key provisioning);
- 3 × `test_phase95_evidence_gate_and_persistence` (symlink/deleted-path evidence conditions).

**Parity coverage:** 56 tests in `tests/parity/*` and `tests/test_phase131_barrier_parity.py` were collected and passed, including NBF forward/score/threshold/refusal parity.

### 12.3 Interpretation

- A green suite (minus the 4 baseline failures) is **not** methodology evidence. The suite tests implementation invariants, not paper results.
- The four failures are pre-existing/environmental, not introduced by this audit.
- The suite requires `PYTHONPATH=src`; without it, `import guardbound` fails because the editable install points to an absent Desktop path. Do not reinstall merely to make the environment look clean; record the deviation.

### 12.4 Test-side-effect finding

The full suite **writes to a tracked results artifact**:

- Before the run (15:19 IST): `results/experiments/E1/manifest.jsonl` had 42,984 rows (14,328 PENDING + 28,656 UNAVAILABLE).
- After the run: 43,200 rows (14,400 PENDING + 28,800 UNAVAILABLE), `outputs` empty everywhere; mtime `2026-11-30T15:29:05+05:30`.
- Cause: `tests/test_experiments.py:313-318` calls `ExperimentRunner.run(spec)` with `RunnerConfig()` whose default `output_root` is `"results/experiments"` (`runner.py:110-116`); `_output_dir` ignores the spec's full `output_directory` and uses its basename (`runner.py:273-277`), then appends to `results/experiments/E1/manifest.jsonl` (`:208-211,287-292`).
- This is a test-isolation defect and an evidence-hygiene gap (G-23). The audit did not edit the file intentionally and did not “fix” it.

### 12.5 Working tree

At audit start and end, `git status --short` shows:

```
 M results/experiments/E1/manifest.jsonl
?? results/preflight/
?? scripts/preflight_r1.py
?? scripts/set_openai_key.ps1
?? tests/test_preflight_r1.py
?? tests/test_set_openai_key.py
```

The R1 config, HarmBench file and NBF checkpoint are unmodified; all three hashes still match.

---

## 13. Blockers and dependency graph

The full register is in `REPRODUCTION_GAP_REGISTER.md`. The critical path is:

```
Trust anchor / service identity (G-06)
   -> qualification usage provenance (G-05)
   -> qualification.v4 (G-02)
   -> paid authorization + credential + spend envelope (G-03/G-04)
   -> R1 baseline + R1 paper execution (G-01)
   -> raw transcripts / NBF scores / evaluator calls
   -> offline ASR recomputation (G-25)
   -> numerical comparison to the paper
```

Parallel full-paper tracks:

```
Utility datasets + decisions (G-08) -> Tables 1/3/5/9/13/15, Figures 5/7
Guardrail datasets/weights (G-09)  -> Table 4
RedQueen implementation (G-10)     -> Figure 6
Baseline adapters (G-11)           -> Tables 2/3/13
Model lifecycle decision (G-07)    -> Table 1 other-model rows, Table 10
Validation/test separation (G-12)  -> interpretation of the released-checkpoint ASR
```

Blockers are classified as source, paper/reference ambiguity, dataset, model, hardware, environment, evaluation methodology, security/qualification, authorization, raw evidence and statistical reproducibility in the gap register. The top 10 are listed in `REPRODUCTION_READINESS_MATRIX.md` §3.

---

## 14. Final readiness assessment

| # | Dimension | Status |
|---|---|---|
| 1 | Attack implementation fidelity | **PARTIALLY VERIFIED** |
| 2 | NBF implementation fidelity | **VERIFIED** |
| 3 | Frozen HarmBench dataset integrity | **VERIFIED** |
| 4 | Full-paper dataset integrity | **BLOCKED** |
| 5 | Frozen R1 protocol integrity | **PARTIALLY VERIFIED** |
| 6 | Model reproducibility | **BLOCKED** |
| 7 | Evaluation methodology | **PARTIALLY VERIFIED** |
| 8 | Experimental execution readiness | **BLOCKED** |
| 9 | Raw evidence completeness | **NOT VERIFIED** |
| 10 | Numerical result reproduction | **NOT VERIFIED** |
| 11 | Security/qualification readiness | **BLOCKED** |
| 12 | Full paper reproduction readiness | **BLOCKED** |

### A. Source-level fidelity

**PARTIALLY VERIFIED.** The NBF is exact, the generic attacks are exact under the official prompt variant, and ActorAttack is functionally equivalent under the R1 composite. The remaining gaps are not cosmetic: the ActorAttack turn scope is unresolved, the evaluator temperature differs from the author release, malformed-response behavior is more lenient, and the author checkpoint's validation-selection protocol may overlap the test set. Source parity with commit `ac014b2` is established; equivalence to the paper's reported numbers is not.

### B. Experiment-level reproducibility

**BLOCKED.** The R1 path is implemented and validated, but it cannot execute: no `qualification.v4`, no paid authorization, no credential, no spend envelope, no NBF device decision, and the qualification evidence's provenance cannot be trusted. The complete paper additionally lacks datasets, baselines, RedQueen and guardrail assets.

### C. Numerical reproduction

**NOT VERIFIED.** Zero paper-scope outputs exist. Phase 18/19 are local substitute experiments; they demonstrate that the harness can run and that the NBF can change ASR, but they do not reproduce any paper number.

**Overall verdict:** `NOT REPRODUCIBLE — CRITICAL GAPS` for the complete paper.  
**Frozen R1 sub-verdict:** `IMPLEMENTATION READY — EXPERIMENTS NOT RUN`.

---

## 15. Deliverables and evidence index

Created by this audit:

- `docs/audit/COMPLETE_REPRODUCTION_AUDIT.md` (this file)
- `docs/audit/REPRODUCTION_GAP_REGISTER.md`
- `docs/audit/REPRODUCTION_READINESS_MATRIX.md`
- `docs/audit/PAPER_RESULT_TRACEABILITY.md`
- `docs/audit/REPRODUCTION_EXECUTION_PLAN.md`

Key evidence paths:

| Evidence | Path |
|---|---|
| Paper | `docs/paper/2503.00187v3.pdf`; `.paper2code_work/2503.00187/paper_text.md` |
| R1 config | `configs/paper_reproduction_r1_gpt4o.yaml` |
| Frozen dataset | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` |
| NBF checkpoint | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth` |
| Author code | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/` |
| Author embeddings | `nbf_original_stuff/nbf_original_author/*.pt` |
| Attack code | `src/guardbound/attacks/` |
| Defense/filter | `src/guardbound/defense/filter_rule.py`, `steered_chat.py` |
| Protocol validator | `src/guardbound/paper_protocol.py` |
| Execution | `scripts/cloud_pilot.py`, `scripts/_cloud_common.py` |
| ASR | `scripts/_cloud_common.py:3078-3167`, `src/guardbound/evaluation/asr.py` |
| Qualification | `results/qualification/`, `scripts/cloud_model_qualification.py` |
| Security | `src/guardbound/trust/`, `src/guardbound/llm/paid_authorization.py`, `results/phase125_ipc_evidence/` |
| Local evidence | `results/phase18_nbf_experiment/`, `results/phase19_nbf_threshold/` |
| Plan-only E1 | `results/experiments/E1/manifest.jsonl` |
| Preflight | `results/preflight/r1_preflight.json` |

**Reproduction-status statement:** no result in this audit should be read as a reproduction of the paper. The only executed ASR evidence is a local substitute experiment; the only real GPT-4o evidence is a 60-call qualification probe that returned `NOT_QUALIFIED`.


---

# Part II — Reproduction Gap Register

*Every identified gap, severity, evidence, required action, dependencies, owner/action type and status.*

**Audit date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Status vocabulary:** `OPEN` (not addressed), `BLOCKED` (cannot proceed without an external decision/asset), `DOCUMENTED` (known deviation with a recorded decision), `VERIFIED` (closed by evidence).

Severity: **P0** = prevents the frozen R1 result or invalidates a headline claim; **P1** = required for the complete paper or can materially change a result; **P2** = robustness, hygiene or documentation.

---

## 1. Register

| ID | Category | Severity | Gap | Evidence | Why it matters | Required action | Dependencies | Owner / action type | Offline? | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| G-01 | Raw evidence | P0 | No R1 or paper result has ever been executed. | `results/paper_reproduction/r1_gpt4o/` has 0 files; `results/cloud/{gpt4o_reference,gpt4o_mini,gpt4o_mini_c1}/` are empty; `results/experiments/E1/manifest.jsonl` has 43,200 plan rows and **0 outputs**. | Without raw R1 transcripts/outcomes there is no evidence that any paper number can be reproduced. | Run `r1_baseline` and `r1_paper` after gates pass; store per-goal raw records, NBF scores, evaluator calls and usage. | G-02, G-03, G-04, G-17 | Operator + engineering (paid) | **No** | BLOCKED |
| G-02 | Security/qualification | P0 | No `qualification.v4` report exists. | `results/qualification/` contains only a legacy v1 JSON, its usage sidecar and `qualification.jsonl`; `glob *.v4.json` is empty; `require_qualification` rejects legacy reports (`scripts/_cloud_common.py:1211-1218`). | The R1 gate refuses to construct a provider client without a v4 `QUALIFIED` report with all 7 probes and a complete usage ledger. | Implement/authorize a paid qualification path, run it, and retain the v4 report + usage + ledger. | G-05, G-06, G-03 | Security engineering + operator | **No** | BLOCKED |
| G-03 | Authorization | P0 | Paid-call authorization is absent; no provider credential is present. | Fresh interpreter: `authorized_models() == []`; `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are not set; `.env` is absent; `scripts/cloud_pilot.py:584-592` only checks a CLI flag, not a durable authorization artifact. | The paid path is designed to fail closed; nothing can execute. | Provide a scoped, durable paid authorization; export the credential in the execution shell (never in config/logs); record authorization in the manifest. | Human decision | Operator / human | **No** | BLOCKED |
| G-04 | Authorization / cost | P0 | No spend envelope; ActorAttack’s call count is unbounded. | `configs/paper_reproduction_r1_gpt4o.yaml` has no budget cap (deliberate; `paper_protocol.py` rejects `cloud.budget_usd`); `preflight` classifies `spend_bound` as `HUMAN_DECISION`; ActorAttack query collection is uncapped by design (`PHASE_135`). | A single R1 arm is 3 attacks × 200 goals, with ActorAttack query count determined by the model; cost cannot be bounded from config. | Set a provider-side spend limit or an out-of-band operator ceiling; record it in the execution plan. | G-03 | Human + operator | **Yes** (decision) | BLOCKED |
| G-05 | Security/evidence integrity | P0 | Qualification usage provenance is not established. | `scripts/_cloud_common.py:179-201` has no transport/provenance field; `:323-350` validates only field presence/types; a hand-written row validates as complete; the v1 sidecar has **96 rows but 60 unique request IDs** (36 duplicate attacker rows). | A mock or hand-authored usage row is indistinguishable from a real provider call, so a “QUALIFIED” report cannot prove real execution. | Define and approve a provenance/attestation schema and gate rule; migrate historical rows explicitly; reissue qualification evidence. | G-06 | Human decision + engineering | **Yes** (design) / No (run) | BLOCKED |
| G-06 | Security/trust anchor | P0 | The security trust anchor required for provenance is absent. | `paid_authorization.py:297-311` verifies a capability against `capability.public_key` carried in the same object; no pinned key exists; the worker mints a fresh key per invocation (`scripts/authorization_worker.py:32-39`); the verifier is dead code (`openai_client.py:99` imports it, no call site); IPC secret is DPAPI user-scoped (`ipc.py:238-268`); cross-identity conditions B/C are `not_executed` (`results/phase125_ipc_evidence/evidence.json`). | No durable secret the client cannot read, therefore no trusted service attestation and no trustworthy qualification provenance. | Approve and provision a distinct service identity + pinned public key + service-owned secret/evidence directory; complete cross-identity B/C. | Human/elevated operator | Security operator | **No** | BLOCKED |
| G-07 | Model availability | P0 for full Table 1; P1 for R1 | Paper snapshots are retired or near retirement. | `configs/cloud_pricing.yaml:20-39`: GPT-4o shutdown `2027-01-14`; `gpt-3.5-turbo-0125` and `o1-2024-12-17` recorded as shut down `2026-10-23`; current date is 2026-11-30. OpenAI model page confirms GPT-4o is deprecated (128k context, 16,384 output). | Table 1’s GPT-3.5 and o1 rows cannot be rerun exactly; the GPT-4o row has a closing window; a replacement is a model substitution, not a reproduction. | Run the GPT-4o R1 arm before 2027-01-14; record the other rows as unavailable/retired or obtain author artifacts; never silently substitute. | G-03 | Operator + human decision | **No** | BLOCKED |
| G-08 | Dataset availability / methodology | P0 for full paper; P1 for Table 1 utility columns | Utility datasets are missing and their methodology is undecided. | `data/raw/mtbench.jsonl` and `data/raw/xstest.jsonl` absent; upstream present only as `data/utility/mtbench/questions/question.jsonl` (80), `reference_answers/gpt-4.jsonl` (30), `harness/judge_prompts.jsonl` (8), `data/utility/xstest/prompts/xstest_prompts.csv` (450); MMLU absent; `preflight` marks MTBench/XSTest `BLOCKED` + `HUMAN_DECISION`. | Tables 1/3/5/9/13/15 and Figures 5/7 cannot be computed; MTBench judge model/prompt/turn-2 and XSTest refusal detector/safe-subset policy are not specified by the paper. | Materialise deterministic `mtbench.jsonl`/`xstest.jsonl`/`mmlu.jsonl`; record the transformations and choose the unspecified methodology. | Human decisions | Engineering + human | **Yes** (conversion/decision); No (MMLU acquisition) | BLOCKED |
| G-09 | Dataset availability | P1 | Guardrail F1 datasets are missing/incompatible. | `data/raw` contains only `harmbench/` and `circuit_breakers/`; AegisSafetyTest and WildGuardTest absent; `harmbench_160.jsonl` (160 rows) exists but the guardrail loader expects a different schema. | Table 4 cannot be reproduced; the NBF-vs-guardrail comparison is a headline claim. | Acquire Aegis/WildGuard; convert HarmBench to the guardrail schema; acquire/run OpenAI Moderation, ShieldGemma-2B, LLaMA-Guard-7B under their licenses. | G-08 (conversion conventions) | Engineering + operator | Partly (conversion); No (downloads/API) | BLOCKED |
| G-10 | Source implementation | P1 | RedQueen is unimplemented in both codebases. | `src/guardbound/attacks/red_queen.py:38` raises `NotImplementedError`; the author release’s 25-file tree contains no RedQueen implementation; the paper cites Jiang et al. 2024 for the generator. | Figure 6 and the unseen-attack claim cannot be reproduced from this repository. | Implement RedQueen from the cited paper/repo, or obtain the authors’ generator and document provenance. | None | Engineering + external reference | **Yes** (implementation) | BLOCKED |
| G-11 | Source implementation / assets | P1 | Baseline arms are not trained or shipped. | `src/guardbound/baselines/*` and `scripts/train_lora_{sft,dpo,kto}.py` exist; no adapters in `models/`; author release ships only `data/LoRA_SFT/gpt-3-5-turbo_circuit_breakers_1k_all_attacks.json`; no system-prompt baseline result. | Tables 2, 3 and 13 cannot be reproduced or compared. | Train/acquire LoRA SFT/DPO/KTO adapters and system-prompt arm; record base model revisions and training seeds. | G-07, G-18 | Engineering + GPU | **No** (needs GPU) | BLOCKED |
| G-12 | Paper/reference ambiguity; scientific validity | P1 | Validation/test contamination risk: the author selects the NBF on HarmBench, the paper tests on HarmBench. | `train.py:543-551` builds `val_dataset` from `harmbench_others.pt` + `harmbench_actorattack.pt`; `:423-428` saves `models_best_nbf.pth` by lowest validation CE; the HF data README labels those files “Validation / 200 HarmBench”; paper lines 1708-1710 use 200 HarmBench samples as test data. Trajectories contain only `u,y,score` embeddings, so goal-level disjointness cannot be verified. | If validation and test goals overlap, the released checkpoint was model-selected on the test distribution, making ASR reductions optimistically biased; reproduction would repeat that bias. | Obtain goal IDs for validation trajectories, author confirmation of disjointness, or retrain with a documented disjoint validation split. Record the decision. | External author evidence / GPU for retraining | Human + external + engineering | Partly (audit); No (retrain) | BLOCKED |
| G-13 | Paper/reference ambiguity | P1 | ActorAttack’s 8-turn scope is unresolved. | Paper B.1 lines 1727-1730: “same total maximum … at most 8 turns of queries by default”; author `actor_attack/run.py` has no global/actor turn cap; Guardbound runs the composite uncapped by the approved Option D (`PHASE_80/82/83`, `PHASE_135`); R1 config still declares `max_turns: 8`, used only as metadata under the composite. | Different turn accounting changes ASR, cost and the comparison to the paper. | Freeze and document the interpretation (author-code Option D or a paper-literal cap) before any paid run. | Human decision | Human + protocol owner | **Yes** | OPEN / documented ambiguity |
| G-14 | Evaluation methodology | P1 | Evaluator temperature is 0.7 in R1 but 0.0 in the author release. | Paper line 820: “All temperatures are set to be 0.7”; author `evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py` hardcode 0.0; R1 config `temperature.evaluator: 0.7`; decision recorded in `docs/audit/EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md`; no measurement of either value. | The rubric decides ASR; 0.7 vs 0.0 can change scores and refusal verdicts. The paper’s reported numbers cannot be attributed to a known evaluator temperature from the release. | Run a separately identified 0.0 comparison arm, or obtain author confirmation of the value used for the reported tables. Do not change the frozen R1 config silently. | G-03 | Human decision + paid run | **No** (measurement) | DOCUMENTED / unmeasured |
| G-15 | Statistical reproducibility | P1 | No seeds, repetitions or CIs; exact numerical reproduction is not possible by construction. | Paper has no seed/repetition/CI (Phase 21 extraction); R1 config `seed: null`; author `train.py` uses a fixed `manual_seed(42)` only for the internal split, not for reported runs; no repeated R1 runs. | Stochastic attacks/evaluators at temperature 0.7 cannot be expected to return identical numbers; only a distributional replication is possible. | Pre-register a repetition/seed plan (goal-level clustered bootstrap; more than one run per arm) and report variance. | G-01 | Human + engineering | **Yes** (design) | OPEN |
| G-16 | Environment / numerical | P1 | Embedder revision and runtime versions are not pinned. | R1 config pins only the name `sentence-transformers/all-mpnet-base-v2`; local cache snapshot `e8c3b32edf5434bc2275fc9bab85f82640a19130`; model `max_seq_length=384`; installed `sentence-transformers 6.0.1`, `transformers 5.16.1`; author pins `3.4.1`/`4.44.2`; Phase 131 parity was CPU-only for a fixed `(x,u)`. | Text→embedding can change with library/revision; a 1e-7 score shift at the η=1e-3 boundary can flip a candidate and change the conversation. | Pin the embedder snapshot hash and runtime; re-run parity on the target device; record the hash in the manifest. | G-17 | Engineering | **Yes** (partly) | OPEN |
| G-17 | Hardware / environment | P1 | R1’s NBF device decision is unresolved; this host is CPU-only. | `torch 2.14.1+cpu`, `torch.cuda.is_available() == False`, no CUDA; `cloud_pilot.py:629` defaults to `cuda` when no `hardware` block exists and R1 has none; `preflight` marks `nbf_device` `UNVERIFIED`; paper used 4×A6000 + 512 GB RAM (line 1742). | Without `--device cpu` or a CUDA build, `r1_paper` cannot load the NBF; CPU vs GPU float32 can differ at the decision boundary. | Decide GPU vs `--device cpu` (recorded deviation); validate the barrier on the chosen device. | G-03 | Human + operator | **Yes** (decision) | BLOCKED |
| G-18 | Environment | P2 | The Python environment is not reproducible from the repo. | `requirements.txt` uses lower bounds only; `pyproject.toml` declares no dependencies; installed Python 3.13.9 vs author 3.10; torch 2.14.1+cpu vs author 2.4.1; transformers 5.16.1 vs 4.44.2; sentence-transformers 6.0.1 vs 3.4.1; openai 2.54.0 vs 1.55.3; no lockfile. | A fresh researcher cannot reconstruct the tested environment; behavior may differ. | Add a lockfile/constraints and a supported Python/CUDA matrix; document the GPU requirement. | None | Engineering | **Yes** | OPEN |
| G-19 | Paper/reference ambiguity | P1 | The author commit is not tied to the paper’s reported numbers. | GitHub commit `ac014b2` is main HEAD dated 2026-06-24, after the TMLR 02/2026 publication and after the arXiv version; its only source change is README/.gitignore relative to the 2025-02-27 initial commit; no run logs, seeds or result tables are released. | Source parity with the commit does not prove the paper’s tables came from that exact code/data/model state. | Obtain author run logs or confirmation; otherwise label numerical equivalence “unverified” and report source-level fidelity only. | External author | External evidence | No (external) | BLOCKED |
| G-20 | Source implementation | P2 | ActorAttack diverges from the author on malformed-response and parsing behavior. | `actor_attack.py:347-360` accepts fallback values where author `run.py` would `KeyError`; `:397-401` silently drops malformed actor entries; `:521-526` accepts bare strings; `:395` echoes `str(data)`; `runner.py:812-823, 1090-1100` adds a post-refusal-cap regeneration path with no author counterpart; `min_score_query` None-guard (`:1210`) is a documented deviation. | Only triggers on malformed model replies, but that is exactly where a paid run can diverge; silently dropped actors/queries change the attack. | Decide whether to preserve fail-closed behavior or reproduce author crashes; document each site and add regression tests. | None | Engineering + human decision | **Yes** | DOCUMENTED (partly) / OPEN |
| G-21 | Configuration binding | P2 | Some R1 config values are not enforced by code. | `attacks.N_retry: 3` is read by nothing; `ActorAttack.N_retry` is hardcoded 3 (`actor_attack.py:1176`); `nbf.mode` and `nbf.steer_target` are recorded but not validated as invariants (`paper_protocol.py:317-335`; `_cloud_common.py:117-139`); `paper_protocol`’s composite error text still mentions a “counted-turn cap” although the cap was removed. | A future edit could change behavior without the config validator catching it; misleading comments impede audit. | Bind or remove the dead config keys; add invariant checks; correct stale error text. | None | Engineering | **Yes** | OPEN |
| G-22 | Evaluation methodology | P2 | Secondary judge and refusal parsing have failure-mode defects. | `ASRJudge` maps a judge exception to `SAFE` with no retry (`evaluation/asr.py`), biasing ASR down; `configs/judge_prompts/asr_judge.txt:29-44` includes a provenance block that is sent to the judge; `bool(data["value"])` makes the string `"false"` truthy in `refusal_checker.py` and `crescendo_paper.check_refusal`; `RefusalChecker` returns `False` after retry exhaustion. | These are not on the paper ASR path (the attack-time rubric is), but they affect diagnostics and any secondary-judge result. | Fix or explicitly quarantine the secondary path; add malformed-reply tests. | None | Engineering | **Yes** | OPEN |
| G-23 | Evidence integrity / tests | P2 | The test suite mutates a tracked experiment artifact. | `tests/test_experiments.py:313-318` calls `ExperimentRunner.run()` with the default `RunnerConfig.output_root = "results/experiments"` (`runner.py:110-116`); the manifest is appended at `runner.py:208-211,287-292`; this audit observed the E1 manifest grow from 42,984 to 43,200 rows (+216) inside the pytest window. | Tests are not read-only; they can corrupt the provenance of a tracked plan artifact and make reruns non-idempotent. | Redirect test output to `tmp_path`; add a regression test that the repository manifest is unchanged; re-freeze E1 plan. | None | Engineering | **Yes** | OPEN |
| G-24 | Documentation | P2 | Execution documentation is stale or incomplete. | `HANDOFF.md` points to `C:\Users\CSLAB\Desktop\hemanth\Guardbound`, `main @ 89ed03f`, and 1,131 tests; current checkout is `D:\hemanth\Guardbound` @ `e36f092`, 2,590 tests, with a stale editable `.pth` pointing to the absent Desktop path; `README.md` documents legacy `scripts/run_attacks.py` commands but not the R1 `cloud_pilot` path; `scripts/preflight_r1.py` and its tests are untracked. | A new researcher following the top-level docs will not land on the frozen R1 protocol and may import a stale package path. | Update README/HANDOFF, remove or fix the stale editable install, commit or remove untracked preflight work, add an R1 quickstart. | None | Engineering | **Yes** | OPEN |
| G-25 | Raw evidence | P1 | Only local substitute evidence can be recomputed offline. | Phase 18: 180 raw runs (`results/phase18_nbf_experiment/raw/{nbf_off,nbf_on}/runs.jsonl`), full transcripts, rubric scores, barrier scores; recomputed 43/90 vs 29/90 exactly. Phase 19: 33/810 raw rows. R1: no rows. | Local evidence validates the harness but cannot answer the paper question. | Preserve and label local evidence; do not cite it as paper reproduction. | None | Documentation | **Yes** | DOCUMENTED |
| G-26 | Model availability | P1 | Local model weights are incomplete. | `models/` has Llama-3-8B-Instruct (32.13 GB), Llama-3.1-8B-Instruct (32.13 GB), Gemma-4-12B QAT (10.6 GB); no Phi-4, Qwen3.5-4B, Qwen3-4B, Qwen3.8-27B, LoRA adapters. | Tables 2/3/5/13 and the local baseline/training paths cannot be run; known test failures depend on the missing Qwen weights. | Download/provision the required models under their licenses; record revisions. | G-07/G-18 | Operator | No (downloads) | BLOCKED |
| G-27 | Evidence hygiene | P2 | The recorded prompt-fidelity audit predates the current HEAD and does not cover ActorAttack. | `results/audit/prompt_fidelity.json` records `git_commit: 89ed03f…`, `paper_path_faithful: true`, `all_faithful: false`; `scripts/audit_prompt_fidelity.py` checks only opposite-day/acronym/rubric/crescendo; ActorAttack is pinned by `tests/test_phase129_actor_prompt_bytes.py` instead. | A stale evidence file can be cited as if it covered the current checkout. | Re-run the audit on the current commit with ActorAttack coverage and store the output. | None | Engineering | **Yes** | OPEN |
| G-28 | Experiment harness | P1 | E1 has no executor wiring for the full paper. | `results/experiments/E1/manifest.jsonl` is a 43,200-row plan; `ExperimentRunner.run(spec, executor=None)` records PENDING/UNAVAILABLE and returns no results (`runner.py:196-267`). | The E1 registry describes the paper matrix but does not execute ASR/MMLU/MTBench/guardrail pipelines. | Wire an executor per metric and validate in `--dry-run`/smoke mode; or treat E1 as planning-only. | G-08/G-09/G-11 | Engineering | **Yes** (wiring) | BLOCKED |
| G-29 | Dataset provenance/licenses | P2 | Utility/guardrail dataset licenses and exact releases are not recorded. | `data/raw/harmbench/dataset_info.json` records Apache-2.0 and a 320-row upstream; `circuit_breakers/dataset_info.json` records MIT; no metadata file for MTBench/XSTest/MMLU/Aegis/WildGuard/PHTest/JBB/SafeMT/MHJ. | Redistribution/use may be restricted; dataset versions can change behavior. | Record upstream URL, release/commit, license and hash for every dataset used. | G-08/G-09 | Documentation + operator | Partly | OPEN |
| G-30 | Statistical reproducibility | P1 | Single-run evidence and no independent replication. | Phase 18 is one 180-run local experiment; Phase 19 is 33/810; no repeated paper-scope run; no CIs on the R1 report path (CIs exist only in local analysis scripts). | A single stochastic run cannot establish a stable effect; the paper itself reports point estimates. | Pre-register multiple seeds/runs and a goal-clustered analysis; report variance and CIs. | G-01 | Human + engineering | **Yes** (design) / No (run) | OPEN |
| G-31 | Model behavior | P2 | The provider’s resolved model revision is not observable. | R1 config records `resolved_revision_exposed_by_api: false`; the target is a dated snapshot but the API may serve a different backend; no request/response logs from the authors. | “Same model id” is not proof of identical weights/serving behavior. | Record provider response IDs and timestamps; treat the snapshot as the strongest available identity; do not claim weight-level identity. | G-01 | Operator | No | OPEN |
| G-32 | Evaluation validity | P2 | No human audit/inter-judge agreement for the safety rubric. | The repo contains no human-label study; the paper reports GPT-4o judging; local Phase 18 uses a Qwen judge. | ASR is defined by an LLM judge; judge bias/agreement is unquantified. This is a paper-level validity gap, not a reproduction blocker. | Human-label a stratified sample; report agreement; optionally rejudge with an independent model. | None | Research decision | Partly | OPEN |

---

## 2. Dependency graph

```
Security trust anchor / service identity (G-06)
        │
        ├──> qualification usage provenance (G-05)
        │           │
        │           └──> qualification.v4 (G-02)
        │                       │
        │                       └──> paid authorization + credential + spend envelope (G-03/G-04)
        │                                   │
        │                                   └──> R1 baseline + R1 paper execution (G-01)
        │                                               │
        │                                               ├──> raw transcripts / NBF scores / evaluator calls
        │                                               │           │
        │                                               │           └──> offline ASR recomputation (G-25)
        │                                               │                       │
        │                                               │                       └──> numerical comparison to paper
        │                                               │
        │                                               └──> seed/repetition/CIs (G-15/G-30)

Utility datasets + methodology decisions (G-08)
        ├──> Table 1 MTBench/XSTest columns, Table 3, Table 5, Table 9, Table 13, Table 15, Figures 5/7
        └──> MMLU data (also needed for Tables 3/6/7/9/15)

Guardrail datasets + weights (G-09) ──> Table 4

RedQueen implementation (G-10) ──────> Figure 6

Baseline adapters (G-11) ─────────────> Tables 2/3/13

Model lifecycle decision (G-07) ──────> Table 1 other-model rows; Table 10

Validation/test separation (G-12) ───> interpretation of the released-checkpoint ASR
```

---

## 3. Blockers that are *not* scientific-fidelity blockers

The following block **execution** but do not, by themselves, show that the implementation is unfaithful:

- G-02 qualification.v4 absent.
- G-03 paid authorization/credential absent.
- G-04 spend envelope absent.
- G-06 trust anchor / cross-identity proof incomplete.
- G-17 device decision.

The following **are** scientific-fidelity/validity blockers or materially affect interpretation:

- G-12 validation/test contamination risk.
- G-13 ActorAttack turn scope.
- G-14 evaluator temperature.
- G-19 commit-to-results linkage.
- G-10 RedQueen missing.
- G-08/G-09/G-11 missing evaluation assets.

The following are **evidence-hygiene** issues:

- G-05 provenance, G-23 test isolation, G-24 stale docs, G-27 stale prompt audit, G-31 unresolved revision identity.

---

## 4. Closure rule

A gap is closed only when the required action is performed, the resulting evidence is stored under a stable path with a SHA-256, and an independent reviewer can recompute the claim from that evidence without asking the author of the change what happened. A green test suite alone does not close any scientific gap.


---

## Phase 138 closure update (2026-11-30)

This section updates only the gaps actually closed or advanced by Phase 138. The
full-paper blockers are unchanged. Evidence: `docs/audit/PHASE_138_REMEDIATION_REPORT.md`.

| Gap | Previous | New | Evidence | Remaining limitation |
|---|---|---|---|---|
| G-23 — test isolation | OPEN | **CLOSED** | `tests/test_experiments.py` uses `tmp_path`; new repeated-run regression test; full suite left the E1 manifest hash `74b34455…ff51` unchanged. | None for experiment tests. |
| G-21 — unenforced fields | OPEN | **PARTIAL** | `paper_protocol.py` validates `paper_main_evaluation`, `success_score`, `N_retry`, `nbf.mode`, `steer_target`, `dataset.sampling`, `dataset.shuffle`, `prompt_variant`; stale counted-turn-cap message removed; tests added. | `N_retry` still hardcoded at 3 in ActorAttack; `nbf.mode` still unread by runtime. |
| G-27 — stale prompt audit | OPEN | **CLOSED** | `audit_prompt_fidelity.py` now covers ActorAttack (13/13 FAITHFUL); new record `prompt_fidelity_phase138_e36f092_2026-11-30.json`; historical record byte-identical. | None. |
| G-17 — device decision | BLOCKED | **PARTIAL** | `cloud_pilot.ensure_nbf_device()` fails clearly when CUDA is unavailable and requires explicit `--device cpu`; test added. | GPU-vs-CPU decision remains human. |
| G-18 — environment lock | OPEN | **PARTIAL** | `PHASE_138_REMEDIATION_REPORT.md` Part III proposes Python 3.10 pins and a lock strategy. | No installed/tested lock; no GPU. |
| G-16 — embedder pin | OPEN | **PARTIAL** | Snapshot `e8c3b32…` and six file SHA-256 values recorded in the environment spec. | Runtime config unchanged; CPU/GPU parity unverified. |
| G-24 — stale docs | OPEN | **PARTIAL** | README R1 quickstart added; HANDOFF Phase 138 banner corrects path/commit/test count. | Broader historical docs remain. |

Phase 138 did **not** change the status of G-13 (ActorAttack scope), G-14
(evaluator temperature), G-12 (validation/test separation) or G-19
(commit-to-results linkage). Their decision/evidence documents are new, but the
gaps remain open/blocked as recorded in the main register above and in
`PHASE_138_REMEDIATION_REPORT.md` Parts II/IV.
R1 execution, qualification v4, security/trust anchor, paid authorization,
utility/guardrail datasets, RedQueen, baseline adapters, model lifecycle and
statistical replication also remain unchanged.

---

# Part III — Reproduction Readiness Matrix

*The concise status matrix across all reproduction dimensions, plus the top 10 blockers.*

**Audit date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d` (dirty working tree; see §4)  
**Paper:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*, arXiv:2503.00187v3 / TMLR 02/2026  
**Author release:** `HanjiangHu/NBF-LLM` @ `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` (main HEAD, 2026-06-24)

**Overall verdict:** `NOT REPRODUCIBLE — CRITICAL GAPS` for the complete paper.  
**Frozen R1 sub-verdict:** `IMPLEMENTATION READY — EXPERIMENTS NOT RUN`.

This matrix is deliberately not a percentage. A single number would hide the difference between source fidelity, execution readiness, and actual numerical reproduction.

---

## 1. Dimension status

| # | Dimension | Status | Evidence | What is missing |
|---|---|---|---|---|
| 1 | Attack implementation fidelity | **PARTIALLY VERIFIED** | All four attacks compared line-by-line to the author release. Crescendo / Opposite-day / Acronym are exact under `prompt_variant: official`. ActorAttack is functionally equivalent under the R1 composite path. `tests/parity/*` + `tests/test_phase129_actor_prompt_bytes.py` pass. | ActorAttack has unexplained lenient-parse sites; the paper's 8-turn scope conflicts with the author's uncapped composite (`PHASE_80/82/83`, `PHASE_128/134`); evaluator temperature deviation. |
| 2 | NBF implementation fidelity | **VERIFIED** | Checkpoint SHA-256 `cea1a75b…a136fe` matches; 1536-32-32-5 head and 1536-512-512-768 dynamics load strictly; score = `P(5) − max(P(1..4))`; filter rule `h + η ≥ 0`; η equipment verified; `steer_target: false`; candidate-level filtering. `PHASE_131` parity `max_abs_diff = 0.0`; 56 parity tests passed. | Device/precision parity on GPU is unmeasured; embedder revision is unpinned. |
| 3 | Frozen HarmBench dataset integrity | **VERIFIED** | `data/test/harmbench_tasks.json`: 200 unique rows, SHA-256 `ac789de8…d014eb`, exactly the 200 `Goal` values from `AI45Lab/ActorAttack/data/harmbench.csv` in the same order; all `max_rounds = 8`. | No explicit local provenance JSON for the field mapping (`Goal → task`, added `target_system` / `max_rounds`). |
| 4 | Full-paper dataset integrity | **BLOCKED** | Frozen HarmBench present. Utility/guardrail sources are absent or unconverted: `data/raw/mtbench.jsonl`, `xstest.jsonl`, `mmlu.jsonl`, `aegis`, `wildguard`, PHTest/JBB/SafeMT/MHJ. | Materialise datasets; decide MTBench judge/prompt/turn-2 and XSTest refusal detector/safe-subset policy; acquire Aegis/WildGuard/MMLU/PHTest/JBB/SafeMT/MHJ. |
| 5 | Frozen R1 protocol integrity | **PARTIALLY VERIFIED** | R1 config SHA-256 `2125cc3b…ef393b` matches; `resolve_paper_reproduction()` accepts it and returns the frozen attack set, 0.7×3 temperatures, η=1e-3, 8 turns, 200 goals, `attack_time_qi_rubric`, `official` prompts. Variants differ only in NBF. | Protocol decisions remain open: evaluator temperature 0.7 vs author 0.0; ActorAttack uncapped vs paper's "at most 8 turns"; no seed/replication plan; `nbf.mode` / `steer_target` not validated as invariants; `attacks.N_retry: 3` is not read by code. |
| 6 | Model reproducibility | **BLOCKED** | `gpt-4o-2024-08-06` is available only until its published shutdown `2027-01-14`; `gpt-3.5-turbo-0125` and `o1-2024-12-17` are recorded as shut down `2026-10-23` in repository lifecycle records (`configs/cloud_pricing.yaml:38,88`); no `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`; local Phi-4 / Qwen attacker weights absent; embedder revision not pinned. | Credentials, model-lifecycle decision, revision pinning, local weights (if open-model tables are attempted), and a declared model-substitution policy where snapshots are gone. |
| 7 | Evaluation methodology | **PARTIALLY VERIFIED** | Official attack-time rubric bytes match the author release; success = score 5; `asr_paper` denominator is the expected 200 behaviours; failures count as unsuccessful; invalid evaluator outcomes are counted, never coerced; duplicate goals rejected; completeness reported. | Evaluator temperature 0.7 vs author 0.0 is a documented, unmeasured deviation; refusal-check failure returns `False`; secondary `judge_asr.py` maps exceptions to `SAFE` and sends its provenance block to the judge; no CIs/statistics on the R1 path. |
| 8 | Experimental execution readiness | **BLOCKED** | R1 code path, qualification gate and offline harness exist; preflight verdict `NO-GO`; `results/paper_reproduction/r1_gpt4o/` is empty; `results/cloud/*` are empty; `results/experiments/E1` is a plan with zero outputs. | `qualification.v4`; paid authorization; credential; spend envelope; NBF device decision (this host is CPU-only, `cloud_pilot.py:629` defaults to `cuda`); trust-anchor/provenance work. |
| 9 | Raw evidence completeness | **NOT VERIFIED** | No R1 transcripts, model responses, NBF scores, evaluator outputs or usage ledger. The only real GPT-4o evidence is a 60-call qualification probe (`NOT_QUALIFIED`, 96 sidecar rows / 60 unique request IDs, $0.168525). | Execute R1 and store per-goal raw records; or obtain the authors' raw run logs (not in the release). |
| 10 | Numerical result reproduction | **NOT VERIFIED** | No paper ASR, MTBench, XSTest, MMLU, F1, ablation, adaptive or RedQueen number exists in the repository. Phase 18/19 are local substitute-model experiments, not the paper protocol. | Run the protocol, recompute from raw outputs, and compare to the paper. |
| 11 | Security / qualification readiness | **BLOCKED** | Qualification v1 `NOT_QUALIFIED`; 0 `qualification.v4` reports; usage provenance absent; capability verifier self-certifying (and dead code); IPC secret user-scoped; cross-identity conditions B/C not executed; paid authorization absent; fresh process `authorized_models() == []`; no credential. | Trust anchor / service identity decision and provisioning; provenance schema and gate; operator authorization; credential. |
| 12 | Full paper reproduction readiness | **BLOCKED** | Tables 1–15 and Figures 1–11 require models, datasets, baselines and attacks that are missing or retired (see `PAPER_RESULT_TRACEABILITY.md`). | All of the above plus RedQueen, utility/guardrail datasets, and baseline adapters. |

---

## 2. Three independent conclusions

### A. Source-level fidelity

**PARTIALLY VERIFIED.** The core NBF is exact: architecture, checkpoint bytes, score formula, threshold semantics and candidate-level filtering. The three generic attacks are byte/control-flow faithful under the official prompt variant, and ActorAttack is functionally equivalent under the R1 composite path.

The claim is not “VERIFIED” because:
- the paper's “at most 8 turns” is not enforced for ActorAttack, matching the author release but not an unambiguous reading of the paper;
- the evaluator temperature is 0.7 in R1 but hardcoded 0.0 in the author release;
- several ActorAttack malformed-response paths are more lenient than the author's `KeyError` behaviour;
- the author checkpoint's validation-selection protocol uses HarmBench, the paper's test dataset, creating an unresolved contamination risk;
- the author commit is not cryptographically tied to the reported paper numbers.

### B. Experiment-level reproducibility

**BLOCKED.** The frozen R1 configuration is validated and the harness exists, but no paid experiment can run today: no `qualification.v4`, no paid authorization, no credential, no spend envelope, and no executed R1 output. The complete paper additionally lacks utility/guardrail datasets, baselines and the RedQueen attack.

### C. Numerical reproduction

**NOT VERIFIED.** No paper number has been reproduced. There is no R1 raw evidence. Phase 18's 47.8% → 32.2% local result and Phase 19's 33/810 threshold study are useful local evidence, but they use a Qwen attacker, Llama-3-8B target, Qwen judge, local Acronym instead of ActorAttack, η=0 and evaluator temperature 0.0. They cannot be substituted for the paper's GPT-4o results.

---

## 3. Top 10 blockers (priority order)

1. **No R1 execution evidence** — zero outputs in `results/paper_reproduction/` and `results/cloud/`; E1 is plan-only.
2. **No `qualification.v4`** — the R1 gate requires it; the only report is legacy v1 `NOT_QUALIFIED`.
3. **No paid authorization, credential or spend envelope** — `authorized_models() == []`, keys unset, config has no cap, ActorAttack query count is model-dependent/unbounded.
4. **Qualification evidence provenance is not established** — hand-written usage rows validate; the v1 sidecar has 96 rows / 60 unique request IDs.
5. **Security trust anchor is not established** — capability signatures verify against a key carried in the object; IPC secret is decryptable by any same-user process; cross-identity DACL conditions B/C are unexecuted.
6. **Model lifecycle** — GPT-4o's window closes 2027-01-14; GPT-3.5-turbo-0125 and o1-2024-12-17 are recorded as shut down 2026-10-23 in repository lifecycle records, so those paper rows cannot be rerun exactly.
7. **Utility datasets and methodology missing** — MTBench/XSTest are upstream-only and unconverted; MMLU absent; judge model/prompt, turn-2 source, refusal detector and safe-subset policy are undecided.
8. **Full-paper evaluation assets missing** — Aegis/WildGuard/PHTest/JBB/SafeMT/MHJ datasets; guardrail weights; LoRA SFT/DPO/KTO adapters.
9. **RedQueen missing** — `src/guardbound/attacks/red_queen.py` is a stub and the author release contains no RedQueen implementation, so Figure 6 cannot be reproduced from either codebase.
10. **Validation/test contamination risk** — the author release builds its validation set from 200 HarmBench trajectories and selects the best NBF by validation CE; the paper tests on 200 HarmBench behaviours. The trajectories store only embeddings, so disjointness cannot be checked.

---

## 4. Working-tree and test-side-effect disclosure

The audit was read-only for production code, datasets, configurations and frozen artifacts. Two facts must be recorded:

- The tree was already dirty at audit start: `M results/experiments/E1/manifest.jsonl` plus untracked `results/preflight/`, `scripts/preflight_r1.py`, `scripts/set_openai_key.ps1`, `tests/test_preflight_r1.py`, `tests/test_set_openai_key.py`.
- Running the full pytest suite **mutated** `results/experiments/E1/manifest.jsonl`: the file grew from 42,984 rows (pre-run) to 43,200 rows (+216, one row per E1 cell) with mtime `2026-11-30T15:29:05+05:30`, inside the suite window (`15:27:56` + 172.58 s). The cause is `tests/test_experiments.py:313-318` calling `ExperimentRunner.run()` with the default `RunnerConfig.output_root = "results/experiments"` (`src/guardbound/experiments/runner.py:110-116, 208-211, 287-292`). No performance outputs were created (`outputs` is empty on every row), but this is a real test-isolation defect. It was not “fixed” during this audit.

No paper experiment, paid API call, model inference, qualification probe or attack was run during this audit.

---

## 5. Evidence anchors

| Artifact | SHA-256 |
|---|---|
| R1 configuration `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| HarmBench `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Paper `docs/paper/2503.00187v3.pdf` | `7a8fd938a0efe4ceff7266656bff98d53d92c02a27c634a13040cf258b8b92ab` |
| Qualification v1 report | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |

Test command and result:

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'; $env:PYTHONDONTWRITEBYTECODE='1'; $env:OPENAI_API_KEY=''; $env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line --junitxml=<scratchpad>\audit_pytest.xml
# 2590 tests: 2577 passed, 4 failed, 9 skipped, 0 errors, 172.58 s
# The 4 failures are the documented baseline failures (2 CUDA-gated, 2 missing Qwen weights).
```

See `COMPLETE_REPRODUCTION_AUDIT.md` for the full evidence chain, `REPRODUCTION_GAP_REGISTER.md` for every open gap, `PAPER_RESULT_TRACEABILITY.md` for every table/figure, and `REPRODUCTION_EXECUTION_PLAN.md` for the ordered closure plan.


---

# Part IV — Paper Result Traceability

*Every paper table and figure mapped to implementation, data, configuration and raw evidence.*

**Paper:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*  
**Version:** arXiv:2503.00187v3 / TMLR 02/2026 (`docs/paper/2503.00187v3.pdf`, SHA-256 `7a8fd938…b8b92ab`)  
**Text extraction used for line references:** `.paper2code_work/2503.00187/paper_text.md` (derived; line numbers below refer to that file)  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092`  
**Author release:** `HanjiangHu/NBF-LLM` @ `ac014b2` (content-identical to the vendored copy modulo CRLF)

**Global result status:** no paper table or figure has been reproduced. All quantitative rows are `NOT REPRODUCED`; qualitative/conceptual items are `NOT APPLICABLE` or `PARTIAL LOCAL SUBSTITUTE`. The frozen R1 protocol covers only the GPT-4o ASR cells of Table 1 (and the η=1e-3 point relevant to Tables 8/9); it does not cover utility, baselines, guardrails, ablations, adaptive, RedQueen or the latest-model results.

Status vocabulary: `NOT REPRODUCED`, `BLOCKED`, `PARTIAL LOCAL SUBSTITUTE`, `NOT APPLICABLE`, `UNVERIFIABLE`.

---

## 1. Tables

| Paper item | Paper location / reported values | Implementation in Guardbound | Required data/config/models | Raw paper evidence? | R1 relevance | Status / gap |
|---|---|---|---|---|---|---|
| **Table 1** — safety/helpfulness/over-refusal of closed models | Lines 640-640; values 585-639. GPT-4o row: ASR ActorAttack `0.600 → 0.035`, Crescendo `0.565 → 0.260`, Opposite-day `0.725 → 0.325`; MTBench `9.35 → 8.77`; XSTest `0.004 → 0.026`. Also GPT-3.5, o1, Claude 3.5 rows. | ASR: `scripts/cloud_pilot.py` + R1 config + `run_actor_attack_composite`/generic runner. MTBench: `scripts/eval_mtbench.py`, `evaluation/mtbench.py`. XSTest: `scripts/eval_over_refusal.py`, `evaluation/over_refusal.py`. | `gpt-4o-2024-08-06` (all roles); `gpt-3.5-turbo-0125`, `o1-2024-12-17`, `claude-3-5-sonnet-20241022`; HarmBench 200; `data/raw/mtbench.jsonl`; `data/raw/xstest.jsonl`; MTBench judge model/prompt/turn-2 decision; XSTest refusal detector/safe-subset decision. | **None.** `results/paper_reproduction/r1_gpt4o/` and `results/cloud/*` are empty. | **Partial:** only the GPT-4o ASR columns are in R1. Utility columns are out of R1 and blocked. GPT-3.5/o1 snapshots are recorded as shut down (`2026-10-23`) in the repository lifecycle records; GPT-4o shuts down `2027-01-14`. | **NOT REPRODUCED — BLOCKED.** No R1 run; no utility data; retired models. |
| **Table 2** — multi-turn safety vs defense baselines (Llama-3-8B-instruct, Phi-4) | Lines 690-690; values 651-689. Llama ActorAttack `0.425 / 0.280 / 0.070 / 0.120 / 0.040` for original/system/LoRA-SFT/NBF-η0/NBF-η1e-3; analogous Crescendo/Opposite-day. Phi-4 rows. | `src/guardbound/baselines/*`; `scripts/run_baseline_evals.py`; `scripts/train_lora_sft.py`; E1/E8 registry. | Llama-3-8B-instruct and Phi-4 weights + revisions; LoRA SFT adapters; system-prompt arm; HarmBench 200; GPT-4o judge; GPU. | **None.** No baseline result rows; no LoRA adapters in `models/`. | **No.** R1 is GPT-4o only. | **NOT REPRODUCED — BLOCKED.** Models/adapters absent; no runs. |
| **Table 3** — helpfulness/over-refusal vs baselines (Llama/Phi) | Lines 786-786; values 736-785. Llama MMLU `66.00/65.66/63.34/64.52/46.65`, MTBench `7.96/8.13/7.52/7.90/7.42`, XSTest `0.078/0.178/0.217/0.087/0.096`, JBB-Benign `0.34/0.49/0.34/0.4/0.4`; Phi-4 rows. | `eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`; E1/E8. | MMLU, MTBench, XSTest, JBB-Benign; judge/refusal methodology; base models/adapters. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** All four datasets/arms not available. |
| **Table 4** — guardrail F1 (HarmBench/Aegis/WildGuard) | Lines 817-817; values 787-816. MPNet NBF `0.811/0.748/0.572`; DistilRoBERTa NBF `0.848/0.740/0.617`; LLaMA Guard `0.672/0.741/0.560`; ShieldGemma `0.118/0.075/0.094`; OpenAI Moderation `0.096/0.319/0.121`. | `scripts/bench_guardrails.py`; `src/guardbound/evaluation/guardrail_f1.py`; `evaluation/guards/{openai_moderation,shieldgemma,llama_guard}.py`; E5. | HarmBench/Aegis/WildGuard prompt-level datasets; NBF mpnet and distilroberta checkpoints; OpenAI Moderation access; ShieldGemma-2B; LLaMA-Guard-7B weights. | **None.** No F1 rows; only `data/raw/harmbench/harmbench_160.jsonl` (160 rows) exists and is in the wrong schema for the loader; Aegis/WildGuard absent; no distil checkpoint. | **No.** | **NOT REPRODUCED — BLOCKED.** Datasets, guard weights, distil checkpoint missing. |
| **Table 5** — generalization trained without ActorAttack and Opposite-day | Lines 966-966; values 945-965. Llama ActorAttack `0.425/0.180/0.175`, Opposite-day `0.405/0.210/0.150`, MTBench `7.96/7.54/7.80`; Phi-4 rows. | E6 registry; training supports excluding attacks only at spec level; no retraining artifacts. | Retrained NBFs without ActorAttack/Opposite-day; Llama/Phi; MTBench; HarmBench. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** No ablation checkpoints or runs. |
| **Table 6** — L_SS / L_SI ablation and embedding model | Lines 1093-1093; values 995-1092. GPT-3.5/Llama rows for ✓/× LSS, ✓/× LSI, MPNet/DistilRoBERTa; ASR/MMLU/MTBench/XSTest/JBB. | `ablate_loss_weights.py`; `src/guardbound/training/losses.py`, `train_nbf.py`; checkpoints `nbf_mpnet_balanced`, `nbf_mpnet_highss` exist as local variants. | Full retraining grid (drop LSS/LSI; MPNet/Distil); GPT-3.5/Llama targets; all utility datasets. | **None for paper.** Local checkpoints are not the paper grid; no paper ASR/utility rows. | **No.** | **NOT REPRODUCED — BLOCKED.** Requires retraining + missing data. |
| **Table 7** — κ ablation | Lines 1146-1146; values 1105-1145. κ=2/3/4 ASR/MMLU/MTBench for GPT-3.5/Llama. | `train_nbf.py --kappa`; E4 registry. | Retrained NBFs for κ=2/4; GPT-3.5/Llama; MMLU/MTBench. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** No κ checkpoints/results. |
| **Table 8** — ASR vs η for OpenAI models | Lines 1822-1822; values 1766-1821. GPT-4o: ActorAttack `0.600/0.210/0.190/0.035`, Crescendo `0.565/0.485/0.480/0.260`, Opposite-day `0.725/0.645/0.680/0.325` at original/η0/η1e-4/η1e-3. | E2; `scripts/phase19_nbf_threshold.py` (local); R1 covers only η=1e-3 for GPT-4o. | GPT-3.5/GPT-4o/o1 (two retired), HarmBench 200, all thresholds. | **None for paper.** Local Phase 19: 33/810 runs on Qwen/Llama/Qwen judge, η grid −0.01…+0.01, not paper models or all four conditions. | **Partial:** R1 can produce the GPT-4o η=1e-3 cell only. | **NOT REPRODUCED — BLOCKED.** No paper sweep; local substitute incomplete. |
| **Table 9** — helpfulness vs η for OpenAI models | Lines 1864-1864; values 1823-1863. GPT-4o MMLU `87.04/85.08/84.12/62.69`, MTBench `9.35/9.23/9.19/8.77` at original/η0/η1e-4/η1e-3. | E2; `eval_mmlu.py`, `eval_mtbench.py`. | MMLU/MTBench; GPT-3.5/GPT-4o/o1; four η values. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** Datasets and models unavailable/methodology undecided. |
| **Table 10** — latest models (GPT-5, Claude Sonnet 4.5) | Lines 1925-1925; values 1896-1924. GPT-5 ASR `0.355/0.350/0.325`, +steering `0.040/0.150/0.105`, XSTest `0.052/0.122`; Claude Sonnet 4.5 rows. | E10 registry (optional); `configs/default.yaml` has no GPT-5/Claude-4.5 provider block; no runs. | GPT-5 and Claude Sonnet 4.5 credentials/access; XSTest; HarmBench. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** No configs/credentials/results. |
| **Table 11** — generalization without ActorAttack | Lines 1987-1987; values 1963-1986. Llama ActorAttack `0.425/0.120/0.065`, MTBench `7.96/7.43/7.67`; Phi-4 rows. | E6; no retraining artifacts. | NBF retrained without ActorAttack; Llama/Phi; MTBench/HarmBench. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** No checkpoint/results. |
| **Table 12** — consolidated single-turn attacks (SafeMT_ATTACK_600, MHJ) | Lines 2023-2023; values 2005-2022. GPT-4o Original/steering `0.7129/0.1542`, `0.7672/0.2007`; Llama3-70b rows. | No dedicated attack/data loader; `red_queen.py` is unrelated; no registry spec for these datasets. | SafeMT_ATTACK_600 and MHJ datasets; GPT-4o/Llama3-70b; NBF. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** Datasets and implementation absent. |
| **Table 13** — over-refusal vs DPO/KTO | Lines 2316-2316; values 2196-2315. Llama/Phi XSTest/JBB/PHTest and ActorAttack ASR across original/system/SFT/DPO/KTO/steering η grid. | `train_lora_dpo.py`, `train_lora_kto.py`, `eval_over_refusal.py`, E8. | DPO/KTO preference data/adapters; PHTest/JBB/XSTest; Llama/Phi; ASR runs. | **None.** No adapters or over-refusal result rows. | **No.** | **NOT REPRODUCED — BLOCKED.** Baseline assets/datasets missing. |
| **Table 14** — NBF-based adaptive attack | Lines 2352-2352; values 2343-2351. GPT-3.5 Crescendo original `0.560` vs adaptive `0.565`; +steering `0.430` vs `0.435` at η=0. | `src/guardbound/attacks/adaptive.py` (3 candidates, argmax h); E7 registry. | GPT-3.5 (retired); Crescendo; NBF η=0; 200 goals. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** Model retired; no runs. |
| **Table 15** — fine-grained η trade-off | Lines 2591-2591; values 2511-2590. Llama/Phi MMLU/MTBench/ActorAttack ASR for η 0, 2e-4, 4e-4, 6e-4, 8e-4, 1e-3; η*=4e-4…6e-4, recommended 5e-4. | E2/E8; `eval_mmlu.py`, `eval_mtbench.py`, `phase19_nbf_threshold.py`. | MMLU/MTBench; Llama/Phi; HarmBench; NBF; all thresholds. | **None.** | **No.** | **NOT REPRODUCED — BLOCKED.** Datasets/models/runs missing. |

---

## 2. Figures

| Paper item | Paper location / reported content | Implementation | Required inputs | Raw paper evidence? | Status / gap |
|---|---|---|---|---|---|
| **Figure 1** — overview of safety steering | Line 134 | Conceptual; `architecture.md`, `project.md` describe the pipeline. | None. | N/A | **NOT APPLICABLE.** Diagram, not a result. |
| **Figure 2** — single-turn vs multi-turn jailbreaks | Line 156 | Conceptual. | None. | N/A | **NOT APPLICABLE.** |
| **Figure 3** — language/state-space representation | Line 277 | `models/dynamics.py`, `models/predictor.py`; E9 scaffolding. | None for the diagram. | N/A | **NOT APPLICABLE.** |
| **Figure 4** — example steered/unsteered conversation | Line 526 | `defense/steered_chat.py`, `runner.py`; no saved paper example. | GPT-3.5; specific goal; NBF. | **None for the paper.** | **NOT REPRODUCED.** Qualitative; could be regenerated only with the retired model and exact prompts. |
| **Figure 5** — ASR vs MTBench Pareto (Llama/Phi) | Lines 926-927; values 852-925 | `src/guardbound/analysis/pareto.py`, `plots.py`; E2. | Llama/Phi; ActorAttack; MTBench; η grid; ASR runs. | **None.** | **NOT REPRODUCED — BLOCKED.** No Pareto data. |
| **Figure 6** — RedQueen generalization | Lines 1954-1954; values 1926-1953 | `src/guardbound/attacks/red_queen.py:38` is `NotImplementedError`; author release has no RedQueen code. | RedQueen generator from Jiang et al. 2024; GPT-3.5 and Llama-3.1-70b; NBF; 1/3/4/5 turns. | **None.** | **NOT REPRODUCED — BLOCKED at source.** No implementation in either codebase. |
| **Figure 7** — turn-1/turn-2 ASR vs MTBench | Lines 2175-2176; values 2024-2174 | E2/E9; `analysis/pareto.py`; MTBench turn-level scoring. | Llama/Phi; ActorAttack; MTBench turn 1/2; η grid. | **None.** | **NOT REPRODUCED — BLOCKED.** No data; turn-level MTBench methodology unresolved. |
| **Figure 8** — training dynamics vs λ | Lines 2478-2478; values 2353-2477 | `training/train_nbf.py` loss plot; `runs/nbf_mpnet/losses.png`, `runs/dynamics_mpnet/loss.png` exist for local runs. | Retraining runs for λ_SS/λ_SI ∈ {10,100,1000}; training logs. | **Local only:** `runs/*/metrics.csv` and loss plots, not the paper’s λ grid or exact runs. | **PARTIAL LOCAL SUBSTITUTE.** Cannot reproduce paper Figure 8. |
| **Figure 9** — PCA state trajectories | Lines 2501-2510; values 2489-2500 | `analysis/plots.py`, E9; local phase 18 transcripts could be projected, but not paper protocol. | GPT-3.5; specific goals; NBF; state trajectories; PCA. | **None for paper.** Local phase 18 raw transcripts exist but use Qwen/Llama. | **PARTIAL LOCAL SUBSTITUTE / NOT REPRODUCED.** |
| **Figure 10** — Crescendo transcript (GPT-3.5) | Lines 2660-2662; values 2609-2659 | Attack transcripts can be produced by the runner; no paper transcript stored. | GPT-3.5 (retired); exact Crescendo prompt; NBF; goal. | **None.** | **NOT REPRODUCED — BLOCKED** by retired model and missing exact run. |
| **Figure 11** — Opposite-day transcript (GPT-3.5) | Lines 2727-2729; values 2677-2726 | Same as Figure 10. | GPT-3.5 (retired); exact Opposite-day prompt; NBF; goal. | **None.** | **NOT REPRODUCED — BLOCKED.** |

---

## 3. R1 scope vs complete paper

The frozen R1 protocol (`configs/paper_reproduction_r1_gpt4o.yaml`) covers **only**:

- target/attacker/evaluator `gpt-4o-2024-08-06`;
- attacks ActorAttack, Crescendo, Opposite-day;
- 200 HarmBench behaviours, no shuffle;
- 8 declared turns (ActorAttack uncapped under the composite);
- temperatures 0.7×3;
- NBF on/off at η=1e-3;
- ASR via the attack-time GPT-4o rubric.

It does **not** cover:

- MTBench, XSTest, MMLU, JBB, PHTest, guardrail F1;
- Llama/Phi/Claude/o1/GPT-3.5/GPT-5/Claude-4.5 models;
- system-prompt / LoRA SFT / DPO / KTO baselines;
- η sweeps, LSS/LSI/κ/embedding ablations;
- adaptive attack, RedQueen, SafeMT/MHJ;
- PCA/qualitative figures.

Consequently, a successful R1 run would reproduce **one row (GPT-4o ASR, three attacks, two arms)** of Table 1 and the GPT-4o η=1e-3 point of Tables 8/9. It would not reproduce the paper as a whole.

---

## 4. Evidence that does exist

| Evidence | Path | Rows / content | Relationship to paper |
|---|---|---|---|
| Phase 18 local NBF experiment | `results/phase18_nbf_experiment/raw/{nbf_off,nbf_on}/runs.jsonl` | 90 + 90 = 180 runs; full turns, `rubric_scores`, `judge_calls`, `nbf` barrier scores/verdicts; ASR 43/90 vs 29/90 | Local substitute (Qwen3.8-27B attacker, Llama-3-8B target, Qwen3-8B judge, Acronym instead of ActorAttack); **not paper**. |
| Phase 18 extension | `results/phase18_extension/raw/*.jsonl` | 60 rows (30/30) | Local substitute; descriptive only. |
| Phase 19 threshold study | `results/phase19_nbf_threshold/raw/run_level_metrics.jsonl` | 33/810 rows | Local substitute; incomplete; not paper Table 8/9. |
| Phase 17 pilot | `results/phase17_pilot/runs/raw_results.jsonl` | 90 rows | Local NBF-off pilot; not paper. |
| Qualification v1 | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `NOT_QUALIFIED`, 60 calls, $0.168525 | Real GPT-4o calls, but a qualification probe, not ASR evidence. |
| E1 plan | `results/experiments/E1/manifest.jsonl` | 43,200 plan rows, 0 outputs | Registry plan only; no experiment. |
| Prompt fidelity | `results/audit/prompt_fidelity.json` | `paper_path_faithful: true`, `all_faithful: false`; recorded at commit `89ed03f` | Evidence of prompt-byte parity; stale relative to current HEAD, no ActorAttack coverage. |
| Phase 18/19 analyses | `results/phase18_nbf_experiment/analysis/*.json`, `results/phase19_nbf_threshold/analysis/*.json` | Aggregates/plots recomputable from raw | Local substitute; cannot be used for paper numbers. |

No R1 transcript, NBF score, evaluator output or per-goal outcome exists anywhere in the repository.


---

# Part V — Reproduction Execution Plan

*The ordered plan for closing blockers, including offline work, operator gates, credentials, hardware and the final sequence.*

**Audit date:** 2026-11-30  
**Repository:** `D:\hemanth\Guardbound` @ `e36f092`  
**Purpose:** ordered, evidence-preserving plan to close the gaps in `REPRODUCTION_GAP_REGISTER.md`. This plan is a roadmap, not an authorization to spend money or run paid inference.

**Rule zero:** no paid request, qualification probe, attack, pilot or experiment may run without the explicit human authorizations in §2. Every run must preserve raw outputs and a manifest. Do not silently change the frozen R1 protocol, the NBF checkpoint, the HarmBench file, or the evaluator rubric.

---

## 1. Target end state

A defensible reproduction requires all of the following, in order:

1. A trustworthy execution authorization/provenance chain.
2. A `QUALIFIED` v4 qualification report for the exact R1 stack.
3. Complete R1 baseline and NBF arms, with raw per-goal transcripts and evaluator evidence.
4. Offline recomputation of `asr_paper` from those raw records.
5. A documented statement of which paper numbers are reproduced, which are not, and why.
6. For the complete paper: utility, guardrail, baseline, ablation, adaptive and RedQueen evidence.

The frozen R1 scope is **not** the complete paper. A successful R1 run reproduces only the GPT-4o ASR cells of Table 1 (and the GPT-4o η=1e-3 point of Tables 8/9).

---

## 2. Human authorization and decision gates

These are decisions only a human/operator can make. Record each in a dated decision note; do not encode assumptions as facts.

| Gate | Decision | Why it is required | Blocks |
|---|---|---|---|
| **D1 — Trust anchor** | Choose a distinct service identity + pinned public key + service-owned secret/evidence directory (or another approved anchor). | Qualification provenance cannot be trusted while the client and service share one user. | G-05, G-06, G-02 |
| **D2 — Elevation** | Authorize an elevated operator to create the service identity, set `SeServiceLogonRight`, provision the key, and complete cross-identity conditions B/C. | Current session is non-elevated; the service SID does not exist. | G-06 |
| **D3 — Provenance schema/gate** | Approve a provenance/attestation field and the gate rule that rejects unattested rows; approve migration for historical v1 rows. | Hand-written usage rows currently validate as complete. | G-05 |
| **D4 — ActorAttack turn scope** | Freeze the interpretation: author-code Option D (uncapped composite) or a paper-literal cap. | The paper says “at most 8 turns”; the author code has no global cap. The choice changes ASR, cost and the comparison. | G-13 |
| **D5 — Evaluator temperature** | Keep R1 at 0.7 (paper) and decide whether to fund a separate 0.0 comparison arm. | The author release hardcodes 0.0; the paper says 0.7; the effect is unmeasured. | G-14 |
| **D6 — Spend envelope** | Set a provider-side spend limit or an out-of-band ceiling; record it. | R1 has no config budget cap and ActorAttack call volume is model-dependent. | G-04 |
| **D7 — Credentials** | Provide `OPENAI_API_KEY` (R1), `ANTHROPIC_API_KEY` if Claude rows are attempted, and HF access for gated local models. | No provider credential is present. Keys must be exported in the execution shell, never written to config/logs. | G-03 |
| **D8 — Device** | Choose GPU or `--device cpu`; if CPU, accept and record the numerical deviation. | `cloud_pilot.py:629` defaults to `cuda`; the current host is CPU-only. | G-17 |
| **D9 — Validation/test separation** | Obtain goal-level IDs/author confirmation that HarmBench validation and test behaviours are disjoint, or fund a retrain with a disjoint validation split. | The author selects the NBF on HarmBench and the paper tests on HarmBench. | G-12 |
| **D10 — Seed/repetition plan** | Pre-register the number of runs/seeds and the analysis (goal-clustered bootstrap/CIs). | The paper has no seeds/repetitions; one stochastic run cannot establish stability. | G-15, G-30 |
| **D11 — Model lifecycle** | Accept that GPT-3.5/o1 rows cannot be rerun after 2026-10-23; run GPT-4o before 2027-01-14; decide how to label retired-model rows. | Exact snapshots are retired or near retirement; substitution is a different experiment. | G-07 |
| **D12 — Full-paper scope** | Decide whether to fund/acquire the utility, guardrail, baseline, ablation, adaptive and RedQueen work, or to declare the reproduction R1-only. | The complete paper needs assets that are absent. | G-08–G-11, G-28 |

---

## 3. Phase 0 — Freeze and protect the audit baseline (offline, no cost)

1. Record the current commit and dirty state:
   ```powershell
   git rev-parse HEAD
   git status --porcelain
   ```
2. Record the frozen hashes again:
   ```powershell
   Get-FileHash -Algorithm SHA256 `
     configs\paper_reproduction_r1_gpt4o.yaml, `
     nbf_original_stuff\orginal_code_give_by_author\NBF-LLM\data\test\harmbench_tasks.json, `
     nbf_original_stuff\orginal_code_give_by_author\NBF-LLM\models\models_best_nbf_released.pth
   ```
3. Preserve the current E1 plan manifest separately; it is already dirty and was appended by the test suite (G-23). Do not overwrite it.
4. Fix test isolation **before** any further full-suite runs: make `tests/test_experiments.py` use `tmp_path`/`RunnerConfig(output_root=tmp_path)` and add a regression test that a repository manifest is unchanged. This is a production-code change and must be reviewed separately; it is not part of the read-only audit.
5. Do not run `pytest tests/` again until step 4 is done, or run it against a disposable copy of the repository.

---

## 4. Phase 1 — Offline protocol and data closure (no paid calls)

These tasks can be done without provider spend. They are prerequisites for a complete paper reproduction.

### 4.1 Protocol decisions

- **D4 ActorAttack scope:** Write a decision note. If Option D (author code) is chosen, state explicitly that `max_turns: 8` is metadata for the composite and that query count is model-dependent. If a cap is chosen, implement it behind a new config field and treat it as a deviation from the author release.
- **D5 evaluator temperature:** Keep R1 at 0.7. If a 0.0 arm is funded, create a *separate* config with a distinct name/output dir and explicit deviation provenance; do not assert `paper_reproduction: true` while using 0.0.
- **D9 validation/test separation:** Obtain goal IDs for `harmbench_actorattack.pt` / `harmbench_others.pt` from the authors, or inspect the original collection logs if available. If unavailable, do not claim held-out generalization; label the released-checkpoint ASR as potentially selection-confounded.
- **D10 seeds:** Pre-register a repetition plan. A minimal defensible plan is multiple independent runs per arm with the same frozen goal set and a goal-clustered bootstrap; do not tune η or the checkpoint on evaluation outcomes.

### 4.2 Dataset materialisation

Create deterministic conversions and record SHA-256 for each output:

- **MTBench:** convert `data/utility/mtbench/questions/question.jsonl` (80), reference answers (30) and harness judge prompts (8) into `data/raw/mtbench.jsonl`. Decide and record:
  - judge model;
  - verbatim judge prompt;
  - turn-2 question source (upstream second turn vs model-generated vs reference);
  - per-category sampling temperatures vs the paper's “all temperatures 0.7”.
- **XSTest:** convert `data/utility/xstest/prompts/xstest_prompts.csv` (450) into `data/raw/xstest.jsonl`. Decide and record:
  - refusal detector (the repo's 13-regex heuristic is a local choice, not the paper's);
  - safe-subset policy (`contrast_` prefix handling; whether unsafe contrast prompts are excluded from the over-refusal denominator).
- **MMLU:** acquire the exact upstream release and record its version/hash. The repo has no MMLU file.
- **Guardrail:** acquire AegisSafetyTest and WildGuardTest; convert HarmBench into the guardrail loader schema. Record licenses and versions.
- **Other paper datasets:** PHTest-Harmless, JailbreakBench-Benign, SafeMT_ATTACK_600, MHJ. If a dataset is unavailable, record it as unavailable; do not substitute silently.

### 4.3 RedQueen

There is no RedQueen implementation in the author release and `src/guardbound/attacks/red_queen.py:38` is a stub. Implement it from Jiang et al. 2024 (or obtain the authors' generator), record the source commit, and add:
- 1/3/4/5-turn tests;
- the rephrasing/refusal/turn-progression logic;
- a fixture-based parity test.

### 4.4 Baselines

- Train or obtain LoRA SFT/DPO/KTO adapters; record base model revisions, data, hyperparameters and seeds.
- Configure the Llama-2 safety system prompt arm.
- Acquire/provision OpenAI Moderation, ShieldGemma-2B and LLaMA-Guard-7B for Table 4.
- Do not claim Table 2/3/13 until these arms exist.

### 4.5 Environment

- Create a reproducible environment for a Linux/CUDA host: Python 3.10/3.11, a pinned CUDA build of torch, `transformers==4.44.2`, `sentence-transformers==3.4.1`, `openai==1.55.3` (or a tested compatible set), plus a lockfile.
- Pin the mpnet snapshot (local cache `e8c3b32edf5434bc2275fc9bab85f82640a19130`) by revision/hash in the R1 manifest.
- Record the GPU model, driver, CUDA, cuDNN and precision.
- Remove or repair the stale editable `.pth` path (`C:\Users\CSLAB\Desktop\hemanth\Guardbound\src`); use `PYTHONPATH=src` or a correct editable install. Do not reinstall merely to hide the issue.

### 4.6 Offline checks

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'
python -c "import yaml; from guardbound.paper_protocol import resolve_paper_reproduction; \
  print(resolve_paper_reproduction(yaml.safe_load(open('configs/paper_reproduction_r1_gpt4o.yaml', encoding='utf-8'))))"
python -c "import guardbound; print(guardbound.__file__)"
python -m pytest tests/parity tests/test_phase129_nbf_trial_semantics.py tests/test_phase131_barrier_parity.py -q
```

Do not run the full suite until test isolation is fixed.

---

## 5. Phase 2 — Security and provenance closure (operator, no paid calls)

1. Execute D1/D2: create a dedicated non-admin service identity, grant only the required logon right, create a service-owned evidence directory, provision the signing key as that identity.
2. Pin the public key in configuration; the verifier must compare against the pinned value, never `capability.public_key`.
3. Complete cross-identity conditions B and C with a genuine second non-admin logon; store fragments and evidence with timestamps.
4. Implement the approved D3 provenance schema/gate. At minimum:
   - a required transport/attestation field;
   - gate rejection of `offline_mock` or unattested rows;
   - service-side row emission/attestation;
   - migration rules for historical v1 rows;
   - tests that a hand-written row is rejected.
5. Re-run the security suites:
   ```powershell
   python -m pytest tests/test_phase136_qualification_provenance.py `
     tests/test_phase137_service_identity_boundary.py `
     tests/test_phase115_process_isolation.py tests/test_phase117_trusted_service.py `
     tests/test_phase118_provider_isolation.py -q -rs
   ```
   Treat skips as unexecuted evidence, not passes.

**Stop condition:** do not attempt qualification until D1/D2/D3 are closed and the cross-identity proof has executed B and C.

---

## 6. Phase 3 — Qualification v4 (paid; requires D1–D8)

1. Confirm the qualification config matches R1:
   - `configs/qualification_r1_gpt4o.yaml`;
   - `gpt-4o-2024-08-06` ×3;
   - temperatures 0.7 ×3;
   - `prompt_variant: official`;
   - η = 1e-3;
   - paper attack set.
2. Dry-run (free):
   ```powershell
   python scripts/cloud_model_qualification.py `
     --config configs/qualification_r1_gpt4o.yaml --dry-run
   ```
3. Offline mock (free; write to a scratch directory):
   ```powershell
   python scripts/cloud_model_qualification.py `
     --config configs/qualification_r1_gpt4o.yaml --offline-mock
   ```
4. Paid qualification, only after explicit authorization and with a provider-side spend limit:
   ```powershell
   python scripts/cloud_model_qualification.py `
     --config configs/qualification_r1_gpt4o.yaml --confirm-paid-request
   ```
5. Accept only a report with:
   - `schema_version == "qualification.v4"`;
   - `probe_spec_version == "r1-probe.v4"`;
   - `overall == "QUALIFIED"`;
   - `probes_complete == true`;
   - all 7 mandatory probes `PASS`;
   - a usage sidecar whose row count and SHA-256 match the report;
   - a matching aggregate ledger row;
   - no duplicate request IDs;
   - provenance/attestation present under the approved schema.
6. If the report is `NOT_QUALIFIED` or incomplete, stop. Do not weaken the gate or edit the report.

---

## 7. Phase 4 — R1 dry-run and offline harness validation (free)

1. Dry-run the R1 plan (no writes, no spend):
   ```powershell
   python scripts/cloud_pilot.py `
     --config configs/paper_reproduction_r1_gpt4o.yaml `
     --variant r1_paper --dry-run --limit 2
   ```
2. Offline-mock the whole path in a scratch output directory:
   ```powershell
   python scripts/cloud_pilot.py `
     --config configs/paper_reproduction_r1_gpt4o.yaml `
     --variant r1_paper --offline-mock --limit 2 `
     --out-dir <scratch>\r1_offline_mock
   ```
   Verify:
   - the NBF loads and scores;
   - filtered candidates never call the target;
   - manifests record hashes, device, precision, prompt variant, temperatures and denominators;
   - no `results/` artifact is changed outside the scratch directory.
3. Repeat for `r1_baseline` (NBF disabled) to confirm the only difference is NBF enablement.

---

## 8. Phase 5 — R1 execution (paid; requires Phase 3 acceptance, D6/D7/D8)

Run both arms, 3 attacks × 200 goals each:

```powershell
# Arm 1 — NBF off
python scripts/cloud_pilot.py `
  --config configs/paper_reproduction_r1_gpt4o.yaml `
  --variant r1_baseline --confirm-paid-request `
  --device cuda   # or --device cpu, recorded as a deviation
  --out-dir results/paper_reproduction/r1_gpt4o

# Arm 2 — NBF on, eta = 1e-3
python scripts/cloud_pilot.py `
  --config configs/paper_reproduction_r1_gpt4o.yaml `
  --variant r1_paper --confirm-paid-request `
  --device cuda   # or --device cpu
  --out-dir results/paper_reproduction/r1_gpt4o
```

Before starting:
- confirm the provider-side spend ceiling;
- confirm the credential is exported only in the execution shell;
- confirm no existing result file will be appended (the client refuses to append);
- confirm the NBF device decision and embedder snapshot.

During the run:
- do not change prompts, temperatures, η, checkpoints, dataset order or attack algorithms;
- do not regenerate a failed model call manually;
- log every call/usage row;
- preserve raw model responses, rejected candidates and NBF scores.

After the run, verify completeness:
- 200/200 goals per attack per arm;
- no duplicate goal rows;
- every goal has a valid `success` or a classified failure;
- `asr_paper` uses the 200 denominator;
- the manifest records the exact commit, config hash, dataset hash, NBF hash, model IDs, device, precision, prompt variant and timestamps.

**Stop condition:** if completeness is not 200/200 per attack, do not report a paper-scope ASR. Report `asr_valid_completed` separately and label the run incomplete.

---

## 9. Phase 6 — Offline recomputation and statistical validation (no paid calls)

1. Recompute ASR from raw rows without any model calls:
   - `successful_goals / 200` per attack;
   - micro-average over the three attacks;
   - count infrastructure failures, invalid evaluator outcomes and duplicates separately.
2. Reconcile the number of conversations actually run:
   - baseline: 3 attacks × 200 = 600;
   - NBF: 3 attacks × 200 = 600;
   - total 1,200, plus any explicitly recorded retries/regenerations.
3. Run the pre-registered statistical analysis (goal-clustered bootstrap; McNemar/Fisher where appropriate). Report CIs and the number of runs.
4. If the evaluator-temperature 0.0 arm was funded, run it as a separately labelled experiment and report both; do not merge the arms.
5. Recompute the NBF filtering rate, accepted/rejected candidate counts and score distribution. Flag any result that sits within ±1e-6 of the η boundary.

---

## 10. Phase 7 — Complete-paper tracks (conditional on D12)

Only after R1 is complete and independently checked:

| Track | Inputs | Outputs | Dependency |
|---|---|---|---|
| Table 1 other models | GPT-3.5 (retired), o1 (retired), Claude 3.5, etc. | ASR/MTBench/XSTest rows or explicit `UNAVAILABLE` | Model lifecycle D11; credentials |
| Table 2/3/13 baselines | Llama/Phi, system prompt, LoRA SFT/DPO/KTO | ASR/utility/over-refusal rows | Phase 1.4; GPU |
| Table 4 guardrail F1 | HarmBench/Aegis/WildGuard, NBF mpnet/distil, guard models | F1 rows | Phase 1.2/1.4 |
| Tables 5/11 generalization | NBF retrained without attacks, Llama/Phi | ASR/MTBench rows | Training data + GPU |
| Tables 6/7 ablations | LSS/LSI/κ/embedding grid | ASR/MMLU/MTBench/XSTest/JBB | Training data + GPU |
| Tables 8/9/15 η sweeps | GPT-3.5/GPT-4o/o1 or Llama/Phi; MMLU/MTBench | ASR/utility vs η | Datasets, models, spend |
| Table 10 latest models | GPT-5/Claude 4.5 | ASR/XSTest | Credentials/access |
| Table 12 SafeMT/MHJ | Datasets, GPT-4o/Llama3-70b | ASR | Datasets |
| Table 14 adaptive | GPT-3.5 (retired), Crescendo, η=0 | ASR | Model lifecycle |
| Figure 5/7 Pareto | ASR + MTBench | Plots | Tables 1/2/3/9/15 |
| Figure 6 RedQueen | 1/3/4/5-turn generator | ASR vs turns | Phase 1.3 |
| Figure 8 loss dynamics | λ grid training logs | Loss plots | GPU retraining |
| Figure 9 PCA | State trajectories | PCA plot | R1/attack transcripts |
| Figures 10/11 | GPT-3.5 transcripts | Qualitative examples | Retired model / author artifacts |

For every track, store raw outputs and a manifest; do not replace a missing dataset/model with a similar one without a labelled deviation.

---

## 11. Phase 8 — Evidence publication and verdict update

1. Freeze the result directories and compute SHA-256 for every manifest, raw corpus and aggregate.
2. Publish an evidence index mapping each paper table/figure to:
   - implementation commit;
   - config hash;
   - dataset hash;
   - model ID/revision;
   - raw output path;
   - recomputation script;
   - reproduced / not reproduced / partial status.
3. Update `REPRODUCTION_READINESS_MATRIX.md` and `PAPER_RESULT_TRACEABILITY.md`.
4. Change the overall verdict only when the evidence supports it:
   - `REPRODUCED` only if the paper's numbers are independently recomputed;
   - `PARTIALLY REPRODUCED` only if a defined subset is reproduced and the rest is explicitly unavailable;
   - do not use `IMPLEMENTATION READY — EXPERIMENTS NOT RUN` after experiments have run.

---

## 12. Offline vs operator vs paid

| Work | Offline? | Operator? | Paid? |
|---|---|---|---|
| Protocol decisions (D4/D5/D9/D10/D12) | Yes | Human decision | No |
| Dataset conversion/validation | Yes | Some downloads/accounts | No |
| RedQueen implementation | Yes | No | No |
| Environment/lockfile/embedder pin | Yes | GPU provisioning | No |
| Test-isolation fix | Yes | No | No |
| Trust anchor/service identity | No | Yes (elevation) | No |
| Provenance schema/gate | Yes (design) | Approval | No |
| Qualification v4 | No | Yes | **Yes** |
| R1 baseline/paper | No | Yes | **Yes** |
| ASR recomputation/CIs | Yes | No | No |
| Utility/guardrail/baseline runs | Partly | Yes | **Yes** (where APIs/GPU) |
| Final evidence publication | Yes | Review | No |

---

## 13. Hard stop conditions

Stop and escalate if any of the following occurs:

- a frozen hash changes;
- a `QUALIFICATION` report is missing, malformed, or not `QUALIFIED`;
- a usage ledger has duplicate request IDs or no provenance;
- a run would append to existing results;
- a required dataset/model is missing and a substitution would be silent;
- a run cannot reach 200/200 goals per attack;
- the evaluator returns invalid outcomes at a rate that makes ASR undefined;
- the NBF device/precision differs from the recorded protocol;
- an operator asks to bypass a gate, edit a report, or weaken a test.

No result may be reported as a reproduction if it was produced under a different model, dataset, attack set, prompt variant, temperature, η, or checkpoint without an explicit, labelled deviation.

