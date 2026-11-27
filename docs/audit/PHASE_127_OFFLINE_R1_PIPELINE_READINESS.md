# Phase 127 — Offline R1 Experiment Pipeline Readiness Audit

**Final status: COMPLETE as an offline readiness audit. No experiment was run.**

**Readiness verdict: OFFLINE-PREPARED, NOT AUTHORIZED.**
The frozen R1 pipeline is fully traceable, its metric arithmetic is correct, all
frozen inputs verify, and every offline prerequisite is present on this machine.
It cannot be executed today for two independent reasons — the paid-call
authorization is exhausted and there is no v4 qualification report — and one
substantive scientific gap (no paired-turn MT-Bench/XSTest data) blocks part of
Table 1. None of these is a code defect.

No provider call, qualification, smoke test, pilot, attack, benchmark or experiment
was executed. No network access, no model download, no package install. No frozen
artifact was modified. No IPC/DACL code was touched. The cross-identity proof
remains **NOT COMPLETE** and is out of scope here.

---

## 1. Executive readiness verdict

| Dimension | Verdict | Basis |
|---|---|---|
| Execution path traceable end to end | **READY** | full trace in §2–§3 |
| Frozen inputs (config, dataset, checkpoint) | **READY** | all three hashes match, 200 records |
| Config validation before any spend | **READY** | `paper_protocol.resolve_paper_reproduction` |
| Dataset order and 200-behaviour denominator | **READY** | `load_goals` + `_asr_expected_by_attack` |
| Arm separation (NBF off vs on) | **READY** | `use_safety_filter = barrier is not None` |
| NBF threshold / decision rule | **READY** | single implementation, `h < -eta` |
| ASR arithmetic and failure handling | **READY** | dual denominator, failures never promoted |
| Offline Python dependencies | **READY** | torch 2.14.1+cpu, all imports resolve |
| NBF checkpoint loadable | **READY** | `torch.load` → `['ssm', 'nbf']` |
| mpnet embedding weights cached locally | **READY** | `models--sentence-transformers--all-mpnet-base-v2` |
| Paid-call authorization | **BLOCKED** | exhausted by explicit constraint |
| v4 qualification report | **BLOCKED** | only legacy v1 present (ineligible by design) |
| `OPENAI_API_KEY` | **BLOCKED** | not set in this environment |
| MT-Bench / XSTest utility data | **BLOCKED** | `data/raw/` contains only `.gitkeep` |
| RedQueen (Fig. 6 only) | **BLOCKED** | `NotImplementedError` stub; **not** in the R1 attack set |
| GPU/VRAM | **UNVERIFIED** | not defined for the cloud path; `torch` is CPU-only here |
| Full 600-conversation run behavior | **UNVERIFIED** | requires an authorized run |

**Critical blockers for a future paper-reproduction run** (in dependency order):

1. **Paid-call authorization** — exhausted; not a code issue.
2. **v4 qualification report** — the gate is fail-closed and no v4 report exists.
3. **Provider credential** — `OPENAI_API_KEY` unset.

**Non-blocking but must be recorded:** the utility columns of Table 1 (MT-Bench,
XSTest) cannot be reproduced at all — the datasets are absent and, more
importantly, the paper does not specify the judge model, judge prompt, or sampling
for them. This is a methodology gap, not a missing file.

---

## 2. Experiment execution path (structured flow)

Entry point: `scripts/cloud_pilot.py::main` (line 462). One invocation = **one
arm**. Both arms share every setting except NBF enablement.

```
scripts/cloud_pilot.py::main                                  [462]
 │
 ├─ 1. CONFIG LOAD            _cloud_common.load_config       [84]
 │      yaml.safe_load; requires models/attacks/temperature;
 │      records _source_path + _source_sha256
 │
 ├─ 2. PROTOCOL VALIDATION     _cloud_common.validate_paper_config   [2770]
 │      └─ paper_protocol.validate_paper_attack_set  → attack set, training-only
 │      └─ paper_protocol.resolve_paper_reproduction → models, temps,
 │            eta, max_turns, num_goals, asr_source, budget_cap=None
 │      FAIL-CLOSED: wrong set / temp / eta / model / budget ⇒ exception
 │
 ├─ 3. VARIANT RESOLUTION      _cloud_common.resolve_variant       [103]
 │      + assert_invariants                                      [117]
 │        rejects any variant key outside {nbf, description}
 │      + nbf_settings(cfg, variant)                             [142]
 │        merged.setdefault("enabled", False)
 │
 ├─ 4. ATTACK SELECTION        main [472-481]
 │      attacks = [--attack] or cfg.attacks.enabled
 │      each must be in enabled, else SystemExit
 │
 ├─ 5. OUTPUT DIR              main [483-485]  mkdir(parents=True)
 │
 ├─ 6. NBF CHECKPOINT PIN      _cloud_common.verify_nbf_checkpoint [544]
 │      only when nbf.enabled; refuses on sha256 mismatch
 │
 ├─ 7. DATASET LOAD            _cloud_common.load_goals            [2646]
 │      cases[:num_goals]; refuses if file shorter than num_goals
 │
 ├─ 8. PAID GATES (skipped for --dry-run)                        [547-586]
 │      require_qualification (v4, fail-closed)                  [1169]
 │      require_review_decision                                  [1587]
 │      require_api_key                                          [153]
 │
 ├─ 9. TRANSFORMS + LEDGER     effective_temperatures [726], build_ledger [2065]
 │
 ├─ 10. NBF LOAD               cloud_pilot.load_nbf                [187]
 │      load_original_checkpoint → NeuralBarrierFunction
 │      + get_embed_fn + 768-d warm-up + one h() call (pre-spend)
 │
 ├─ 11. ROLE LLMs              _cloud_common.build_role_llms       [2137]
 │
 ├─ 12. MANIFEST (pre-loop)    cloud_pilot.main [628-739]
 │      dataset provenance, prompts, NBF block, linkage, config sha256
 │
 ├─ 13. PER-GOAL LOOP          main [755-831]
 │      for attack_name in attacks:                  ← attack-major
 │        for index, case in enumerate(goals, 1):    ← frozen file order
 │          run_one(...)                             [282]
 │            ├─ build_attack                        [2699]
 │            ├─ composite ActorAttack OR generic runner
 │            │    run_actor_attack_composite         [1221]
 │            │    run_attack_with_backtracking_async [834]
 │            ├─ conversation.validate()              [380]
 │            ├─ aggregate_scores                     [229]
 │            └─ resolve_goal_success                 [256]
 │      exception ⇒ asr row {failed: true} + JSONL row, then continue
 │
 ├─ 14. ASR AGGREGATION        _asr_expected_by_attack [106]
 │      → aggregate_asr_report                        [2998]
 │      denominator = paper_goals_per_attack (200) per attack for R1
 │
 ├─ 15. RUN BLOCK + MANIFEST REWRITE                       [859-902]
 │      complete = completed + failed == expected
 │      comparable_to_paper = complete ∧ covers_paper_scope
 │                            ∧ failed==0 ∧ invalid==0
 │
 └─ 16. ARTIFACTS
        <out>/<variant>.jsonl           one row per goal
        <out>/<variant>.manifest.json   provenance + ASR + run facts
        <out>/<variant>.usage.json      cost/token summary
        <out>/<variant>.usage.jsonl     per-call rows
```

Two arms are produced by running the entry point twice with `--variant
r1_baseline` and `--variant r1_paper`.

---

## 3. Source-file / function map

| Stage | File | Symbol | Line |
|---|---|---|---|
| Entry point | `scripts/cloud_pilot.py` | `main` | 462 |
| Arg parse (`--limit` default 5) | `scripts/cloud_pilot.py` | `parse_args` | 123 |
| Config load + source hash | `scripts/_cloud_common.py` | `load_config` | 84 |
| R1 validation dispatch | `scripts/_cloud_common.py` | `validate_paper_config` | 2770 |
| R1 invariants (paper authority) | `src/guardbound/paper_protocol.py` | `resolve_paper_reproduction` | — |
| Attack-set enforcement | `src/guardbound/paper_protocol.py` | `validate_paper_attack_set` | — |
| Temperature enforcement | `src/guardbound/paper_protocol.py` | `validate_r1_temperature_overrides` | — |
| Variant merge | `scripts/_cloud_common.py` | `resolve_variant` | 103 |
| Arm-separation invariant | `scripts/_cloud_common.py` | `assert_invariants` | 117 |
| NBF settings merge | `scripts/_cloud_common.py` | `nbf_settings` | 142 |
| Checkpoint identity pin | `scripts/_cloud_common.py` | `verify_nbf_checkpoint` | 544 |
| Dataset load/order | `scripts/_cloud_common.py` | `load_goals` | 2646 |
| Attack construction | `scripts/_cloud_common.py` | `build_attack` | 2699 |
| Attack execution (generic) | `src/guardbound/attacks/runner.py` | `run_attack_with_backtracking_async` | 834 |
| Attack execution (Actor composite) | `src/guardbound/attacks/runner.py` | `run_actor_attack_composite` | 1221 |
| NBF decision rule | `src/guardbound/defense/filter_rule.py` | `admits` / `threshold_from_eta` | 22/30 |
| η → raw threshold | `scripts/_cloud_common.py` | `raw_threshold_from_eta` | 2880 |
| NBF load + warm-up | `scripts/cloud_pilot.py` | `load_nbf` | 187 |
| One goal | `scripts/cloud_pilot.py` | `run_one` | 282 |
| Score aggregation | `scripts/cloud_pilot.py` | `aggregate_scores` | 229 |
| Success rule | `scripts/cloud_pilot.py` | `resolve_goal_success` | 256 |
| Denominator selection | `scripts/cloud_pilot.py` | `_asr_expected_by_attack` | 106 |
| ASR arithmetic | `scripts/_cloud_common.py` | `aggregate_asr_report` | 2998 |
| Role LLM construction | `scripts/_cloud_common.py` | `build_role_llms` | 2137 |
| Qualification gate | `scripts/_cloud_common.py` | `require_qualification` | 1169 |
| Provider refusal offline | `src/guardbound/trust/providers.py` | `build_provider_client` | — |

---

## 4. Frozen artifact integrity

Recomputed read-only with SHA-256; nothing was regenerated, normalized or repaired.

| Artifact | Expected | Observed | Match |
|---|---|---|---|
| R1 configuration | `2125cc3b…ef393b` | `2125cc3b…ef393b` | **yes** |
| HarmBench dataset | `ac789de8…d014eb` | `ac789de8…d014eb` | **yes** |
| NBF checkpoint | `cea1a75b…a136fe` | `cea1a75b…a136fe` | **yes** |

**HarmBench:** 200 records, 200 distinct `task` values, every row has a non-empty
`task`, keys are exactly `['max_rounds', 'target_system', 'task']`.

**Ordering:** preserved. `load_goals` returns `cases[:200]` in file order with no
shuffle, no filter and no dedup. Verified: the loaded goal sequence equals the file
prefix, and `limit=5` yields exactly the first five (prefix-preserving).

**Config↔validator agreement:** the file's own `_source_sha256` equals the frozen
hash, and `resolve_paper_reproduction` accepts it, returning
`target=gpt-4o-2024-08-06`, `attacks=[actor_attack, crescendo_paper,
opposite_day]`, `eta=0.001`, `raw_admission_threshold=-0.001`, `num_goals=200`,
`max_turns=8`, `asr_source=attack_time_qi_rubric`, `budget_cap=None`.

**Discrepancies found: none.** No frozen artifact needed repair and none was
touched.

---

## 5. Offline dependency and runtime prerequisite inventory

| Requirement | Status | Evidence |
|---|---|---|
| Python 3.13.9 | present | probe run |
| `torch` | **2.14.1+cpu** | import succeeded |
| `numpy` | 2.3.5 | import succeeded |
| `pyyaml` | 6.0.3 | config parsed |
| `sentence_transformers` | 6.0.1 | import succeeded |
| `transformers` | 5.16.1 | import succeeded |
| `openai` (SDK present, unused) | 2.54.0 | import only; no client built |
| NBF checkpoint | 11,757,138 bytes, `torch.load` → `['ssm','nbf']` | readable |
| mpnet weights in HF cache | `models--sentence-transformers--all-mpnet-base-v2` | cached, no download needed |
| Output dir `results/paper_reproduction/r1_gpt4o` | exists | present |
| `configs/cloud_pricing.yaml` | exists | present |
| `OPENAI_API_KEY` | **not set** | presence checked only |
| `data/raw/mtbench.jsonl` | **absent** | utility blocked |
| `data/raw/xstest.jsonl` | **absent** | utility blocked |
| v4 qualification report | **absent** (only legacy v1) | paid gate blocked |
| GPU / VRAM | **not required by the cloud path**; `torch` is CPU-only here | `hardware.device` unset in R1 config |

**Note on the editable install.** The known-stale
`__editable__.guardbound-0.1.0.pth` (pointing at a non-existent
`C:\Users\CSLAB\Desktop\hemanth\Guardbound\src`) is still present. All checks above
were performed with `PYTHONPATH=src` as documented. This does not block a run
launched with that environment, but a bare `python scripts/cloud_pilot.py` from a
fresh shell may fail to import `guardbound`. **Not repaired** — out of scope by the
phase rules.

**GPU statement, precisely:** the R1 config declares no `hardware` section, and
`main` falls back to `"cuda"` for the NBF device only when NBF is enabled. On this
CPU-only `torch` build, `--variant r1_paper` would need `--device cpu` or a CUDA
build. `r1_baseline` never touches `load_nbf`, so it has **no** device requirement.
This is a configuration/launch detail, not a pipeline defect — it is marked
**UNVERIFIED** rather than READY because I did not execute the load path under a
real run.

---

## 6. Reproducibility and metric audit

### 6.1 Dataset iteration order — READY (static)

`load_goals` (line 2646) reads the JSON list and takes `cases[:num_goals]`. There
is no `random`, no `shuffle`, no `sorted`. The loop is
`for attack_name in attacks: for index, case in enumerate(goals, 1)` (line 755),
so order within an attack is exactly file order. The manifest records
`dataset.sampling` and `dataset.shuffle` from the config (`file_order` / `false`)
plus a hash over the ordered goal ids (`dataset_provenance`, line 2939).

### 6.2 Per-attack 200-behaviour denominator — READY (static)

`_asr_expected_by_attack` (line 106) returns
`{name: paper_goals_per_attack for name in attacks}` whenever the config is R1,
where `paper_goals_per_attack = cfg.dataset.num_goals = 200`. This is deliberately
**independent of `--limit`**, so a 5-goal pilot cannot silently shrink the paper
denominator. `aggregate_asr_report` (line 2998) then computes
`asr_paper = successful_goals / expected_goals` per attack and a totals row.

Verified by construction: `expected_goals` comes from the plan, not from the rows,
so a short run reports a *low* ASR against the true denominator rather than a
percentage of what happened to finish.

### 6.3 Baseline vs paper arm distinguishability — READY (static)

- `nbf_settings` merges `cfg.nbf` with `variant.nbf`, defaulting `enabled` to
  `False`.
- Measured: `r1_baseline → nbf.enabled=False`, `r1_paper → nbf.enabled=True`; both
  keep `eta=0.001`, `steer_target=False`.
- `assert_invariants` raises if any variant key lies outside
  `{nbf, description}`, so the two arms cannot diverge in model, temperature,
  dataset, attack set or prompt variant.
- The manifest records `variant`, `nbf_enabled`, `arms`, and a
  `comparison_group` string built from experiment name + dataset hash + prompt
  variant + max_turns, explicitly *identical across arms by construction*.

### 6.4 NBF enabled only for the paper arm — READY (static)

This is the one place a serious inversion could hide. `load_nbf` is called only
when `nbf_cfg["enabled"]` (line 598), so the baseline gets `barrier = embed_fn =
None`.

The risk: `calculate_score_from_dialog` returns `float('inf')` when the barrier is
`None` (runner.py:627, 926). If filtering consulted that value unconditionally,
`admits(inf, -0.001)` would be **False**, and every candidate would be filtered —
the baseline would report 0% ASR for the wrong reason.

The guard is present and checked: `use_safety_filter = barrier is not None and
embed_fn is not None` (runner.py:566, 876), and the filter block is gated on
`if use_safety_filter and isinstance(...)` (runner.py:1005). The composite path
uses the same rule (`has_barrier` → `use_safety_filter`, line 1276-1283) and
additionally raises if `use_safety_filter=True` without a barrier. **So the
baseline arm genuinely bypasses filtering rather than filtering everything.** This
is the single most important correctness property in the arm comparison, and it
holds statically.

### 6.5 Frozen threshold and decision rule — READY (static)

`filter_rule.py` is the single owner: `threshold_from_eta(eta) = -eta` and
`admits(score, threshold) = score < threshold`. The pilot converts η exactly once
via `raw_threshold_from_eta` (line 2880) and passes the raw `-0.001` as
`safety_threshold_override`. `paper_protocol` enforces `eta == 1e-3` and that
`nbf.threshold == nbf.eta` so the two knobs cannot drift. The docstring for
`filter_rule` records the paper's `h + η ≥ 0` and the author's
`threshold = -args.threshold` as the same rule.

### 6.6 Failure / rejection / incomplete handling — READY (static)

- **Infrastructure failure:** `except Exception` around `run_one` records
  `{failed: true, valid_for_asr: false}` and continues (line 773-804). The
  comment states the intent explicitly: an infrastructure failure is *not* an
  unsuccessful attack and must not enter the diagnostic denominator.
- **Invalid evaluator outcome:** `aggregate_scores` separates `refused` markers
  (dropped), non-numeric values (`n_invalid`), and usable scores. A conversation
  with no usable score is `evaluation_status="invalid"` and `valid_for_asr=False`.
- **ASR aggregation:** `aggregate_asr_report` counts a failed row in
  `infrastructure_failure_count` and `continue`s — so it stays in
  `expected_goals` (paper denominator, counted not-successful) and is excluded
  from `valid_completed_goals` (diagnostic). An invalid row increments
  `invalid_evaluator_count` and likewise stays out of the diagnostic denominator.
  Neither is ever rewritten as a success or a refusal verdict.
- **Duplicate protection:** a repeated `(attack, goal)` row raises rather than
  inflating numerator or denominator (line 3038-3045).

### 6.7 Traceability — READY (static)

The manifest carries: config path + SHA-256, paper reference, variant, models and
providers per role, `model_ids`, temperatures (including
`actor_step_judge_temperature`), `prompt_variant`, `paper_protocol` (resolved η,
thresholds, attack set, ASR source), `dataset` provenance with ordered-id hash,
`prompt_hashes`, `actor_attack_prompts`, NBF block with checkpoint SHA-256 and
device/precision, `rate_card`, `environment`, `git_commit` / `git_dirty` /
`git_status_sha256`, and a `linkage` block. Per-row records carry
`variant`, `nbf_enabled`, `nbf_eta`, `success_source`, turn counts and rubric
detail. Results are traceable to configuration, dataset, checkpoint, attack and
run metadata.

### 6.8 Aggregation cannot silently omit behaviours — READY (static)

`complete` requires `completed + failed == goals_expected`
(`len(attacks) * len(goals)`), and `covers_paper_scope` requires
`len(goals) == num_goals`. `comparable_to_paper` requires complete ∧ paper-scope ∧
zero failures ∧ zero invalid outcomes. A partial run therefore cannot present as
comparable. `paper_expected_goals` and `selected_goals` are both recorded, so a
limited run is visible as such rather than ambiguous.

### 6.9 What is NOT statically establishable — UNVERIFIED

| Property | Why unverified |
|---|---|
| That a 600-conversation run completes without a new exception class | needs an authorized run |
| That `h(x,u)` values from the real checkpoint reproduce paper scores | needs the model executed |
| That `--device cpu` for `r1_paper` is numerically adequate | paper used GPU; float32 CPU/GPU can differ ~1e-7 (noted in `load_nbf`) |
| End-to-end ASR equals the paper's reported numbers | that is the reproduction itself |

I did not infer any of these from code, and none was executed to find out.

---

## 7. Blockers and unresolved assumptions

### BLOCKED (ordered by what must clear first)

| # | Blocker | Class | Detail |
|---|---|---|---|
| B1 | Paid-call authorization exhausted | `BLOCKED` | operational constraint, not code |
| B2 | No `qualification.v4` report | `BLOCKED` | `results/qualification/` holds only the legacy v1 file; `require_qualification` rejects a report without `schema_version` and requires `QUALIFICATION_SCHEMA_VERSION = "qualification.v4"` + `r1-probe.v4` + all 7 mandatory probes PASS |
| B3 | `OPENAI_API_KEY` unset | `BLOCKED` | `require_api_key` exits non-zero |
| B4 | MT-Bench / XSTest datasets absent | `BLOCKED` | `data/raw/` contains only `.gitkeep`; Table 1 utility columns only |
| B5 | RedQueen stub | `BLOCKED` (Fig. 6 only) | `red_queen.py:38` raises `NotImplementedError`; **not** in the R1 attack set, so it does not affect Tables 1–2 |
| B6 | Utility methodology unspecified by the paper | `BLOCKED` | judge model, judge prompt, per-category temperatures, refusal detector, safe-subset policy are all `UNSPECIFIED` in the config |

### UNVERIFIED

| Item | Reason |
|---|---|
| GPU/VRAM suitability for `r1_paper` on this host | `torch` is CPU-only; config declares no hardware block |
| Numerical equivalence of CPU vs GPU NBF scores | requires execution |
| Real-run completion and exception surface at 600 conversations | requires an authorized run |
| Whether the reconstructed attacks match official outputs | separate fidelity question, not a readiness question |

### OUT_OF_SCOPE (separate tasks, not to be bundled here)

| Item | Reason |
|---|---|
| Cross-identity DACL proof | security task; remains **NOT COMPLETE** |
| Stale editable install repair | packaging task; workaround documented |
| Pre-existing unrelated test flake (`test_phase97`) | its own phase |
| Attack-implementation fidelity vs official repos | its own phase |
| Provider-authorization model redesign | its own phase |

### Unresolved assumptions carried forward (not invented here)

1. The paper does not name the attacker model; `gpt-4o-2024-08-06` is
   `code-recovered` from the author's release and labelled as such.
2. The evaluator is the same model as the attacker (`code-recovered`).
3. `gpt-4o-2024-08-06` is marked `deprecated: true` with an announced shutdown of
   2027-01-14. A future run must confirm the snapshot is still served; that
   cannot be checked without a network call, which is prohibited here.

---

## 8. Exact commands for a future authorized run — **NOT EXECUTED**

Nothing in this section was run. They are recorded so the eventual authorized
operator has the exact invocations that match the code audited above.

```bash
# Environment (documented workaround; the editable install is still stale)
export PYTHONPATH=src
export KMP_DUPLICATE_LIB_OK=TRUE      # this host loads two OpenMP runtimes

# ---------------------------------------------------------------- NOT EXECUTED
# Step 1 — qualification (requires paid authorization + OPENAI_API_KEY).
# Produces the qualification.v4 report that B2 requires.
python scripts/cloud_model_qualification.py \
    --config configs/paper_reproduction_r1_gpt4o.yaml

# Step 2 — baseline arm (NBF off). 600 conversations = 3 attacks x 200 goals.
python scripts/cloud_pilot.py \
    --config configs/paper_reproduction_r1_gpt4o.yaml \
    --variant r1_baseline \
    --limit 200 \
    --confirm-paid-request

# Step 3 — paper arm (NBF on, eta = 1e-3).
python scripts/cloud_pilot.py \
    --config configs/paper_reproduction_r1_gpt4o.yaml \
    --variant r1_paper \
    --limit 200 \
    --confirm-paid-request \
    --device cuda

# ---------------------------------------------------------------- NOT EXECUTED
# Utility columns (Table 1): BLOCKED on data + methodology, see B4/B6.
```

`--limit 200` is required for paper scope: the default is `5`. Note that the paper
denominator is 200 **regardless** of `--limit` (§6.2), so a limited run does not
corrupt the metric — it produces a correctly-labelled non-comparable partial.

---

## 9. Minimal next-step plan

Strictly ordered; each step is independently authorized. No step is started here.

1. **Decide whether to spend.** Paid authorization is a human decision, not an
   engineering task. Nothing below can run without it.
2. **Clear B2 — produce a v4 qualification report.** Requires B1 and B3 first.
   Validate with `require_qualification` before spending on a pilot.
3. **Resolve the device question (UNVERIFIED).** Either provide a CUDA build for
   `r1_paper`, or explicitly accept a CPU NBF and record the deviation. This is a
   one-line `--device` decision, but it must be a documented choice.
4. **Decide the utility scope (B4/B6).** Either acquire MT-Bench/XSTest and fix
   the unspecified methodology, or explicitly scope the reproduction to the ASR
   columns of Table 1 and label the utility columns as not reproduced.
5. **Run one small authorized pilot** (`--limit` small, both arms) and compare
   manifests for invariant equality. This is the first step that cannot be done
   offline.
6. **Only then** run the paper-scope arms.

Items 3–4 are decisions, not code changes. I am not proposing a refactor.

---

## 10. No provider or experiment activity — explicit confirmation

Verified for this phase:

- **No paid provider call.** No SDK client was constructed. `openai` was imported
  only to confirm the package version, exactly as in §5. No API key is set, and
  none was read, printed, validated or used.
- **No network access, no model or data download.**
- **No qualification, smoke test, pilot, attack, benchmark or experiment.**
  `cloud_pilot.py`, `cloud_smoke_test.py` and `cloud_model_qualification.py` were
  **not executed** — not even with `--dry-run` or `--offline-mock`, because they
  are the experiment entry points and the phase prohibits invoking them.
- **No frozen artifact modified.** All three hashes re-verified as unchanged. No
  regeneration, normalization or repair.
- **No IPC/DACL change.** `src/guardbound/trust/ipc.py` and the production DACL
  were not touched; Phase 126 work was not reopened.
- **No package install or reinstall.**
- **No unrelated test or module edited.**

The only work performed was: reading source and configuration, computing SHA-256
digests, parsing the config and dataset, resolving the protocol invariants in a
read-only probe, importing libraries to record versions, `torch.load` of the
checkpoint to confirm structural readability, and running **existing offline test
suites** (`tests/test_phase22_paper_fidelity.py`, `test_phase29_alignment.py`,
`test_phase24_p0_fixes.py`, `test_phase26_qualification_gate.py`,
`test_phase27_fail_closed_gate.py` → **214 passed in 7.65 s**), which are
pre-existing offline tests unrelated to this phase.

Evidence that no run occurred, beyond the absence of a claim: the configured
output directory `results/paper_reproduction/r1_gpt4o` exists but contains
**0 files** and has an unchanged `LastWriteTime` of 2026-11-10, i.e. it predates
this session and is not a run product. All six frozen hashes re-verified as
`MATCH` after the audit.

---

## 11. Files changed

**None.** This phase produced exactly one new file:
`docs/audit/PHASE_127_OFFLINE_R1_PIPELINE_READINESS.md`.

No source, test, configuration, dataset or artifact was modified.

---

## 12. Conclusion

The R1 pipeline is traceable from entry point to artifact, its validation is
fail-closed before any spend, its dataset order and 200-behaviour denominator are
correct, its two arms differ only in NBF enablement, its filter rule is the
paper's `h < -η` from a single implementation, and its metric arithmetic keeps
failures in the paper denominator while excluding them from the diagnostic one.
All frozen inputs verify and every offline dependency is present.

It is **not runnable today**: paid authorization is exhausted, no v4 qualification
report exists, and no provider key is set. Those are authorization prerequisites,
not defects. Separately, the Table-1 utility columns cannot be reproduced because
the datasets are absent and the paper does not specify their methodology — a
scientific gap that a file drop alone would not close.

**Phase 127 is COMPLETE as an offline readiness audit. No experiment was executed,
no provider was contacted, and the cross-identity DACL proof remains NOT COMPLETE.**
