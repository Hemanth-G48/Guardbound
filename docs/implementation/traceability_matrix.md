# Guardbound + Laya — Traceability Matrix

**Source of truth:**
- `laya_integration.md` revision 3.7 ("3.7"), cited as §n.
- `docs/laya_research_companion.md` aligned with 3.7 ("Comp").
- `docs/laya_preregistration_manifest.md` DRAFT ("Man").

All three design sources are preserved in this branch with their original hashes (manifest untouched and unsigned). The status date is 2026-12-15.

**Implementation branch:** `feature/laya-standalone`, based on `d1d67389c337b05f1902d7f95dbce59ac5a58715` (`origin/main`). Local-only work; no push, no PR, no merge.

**Separation of engineering and research status.** An `IMPL` row means software exists and is covered by lightweight deterministic tests on the development machine. It does **not** mean a research gate passed. No research gate is marked PASSED on this branch: VG-1 is not signed, the design freeze is not signed, no real Laya weights were loaded, no CUDA was initialised, no dataset was acquired, no fine-tuning was run, and no EXT-E3/E4/E5/E6 experiment was executed.

The originally proposed component locations are now the actual standalone locations where implemented:
- `src/laya_ext/` is a **top-level** package under `src/`, picked up by `packages.find where=["src"]`. It is outside `guardbound`, and an AST + subprocess test enforces that it never imports `guardbound`, `laya`, `torch` or `transformers` at module import time.
- Harness-side `src/guardbound/ext/` (NBF adapter, hybrid policy, candidate_gate hooks, harness records) is **not implemented in this branch**; those belong to the separate sequential and scoring branches.
- Standalone configs are in `configs/ext/` (`laya_standalone_mock.yaml`, `laya_standalone_real.example.yaml`, `thresholds/laya_mock_example_threshold.json`); examples are in `examples/laya_ext/`; tests are in `tests/laya_ext/`.

Status codes:
- **NI**: not implemented.
- **EX**: exists and is reused unchanged.
- **MOD**: an existing file needs an additive change.
- **DOC**: a document or manifest item.
- **IMPL**: implemented and covered by lightweight deterministic tests in this standalone branch (not a passed research gate).
- **DEFERRED**: intentionally not in this standalone branch (separate hybrid/evaluation work).

| # | Component | Spec source | Location in this branch | Status | Gate(s) | Verifying test(s) |
|---|---|---|---|---|---|---|
| 1 | **`laya_ext` package** (NBF-free; must not import `guardbound.models` or `guardbound.defense`) | §5.1, §10 | `src/laya_ext/__init__.py` | **IMPL** | VG-1 (not signed; gate open) | `tests/laya_ext/test_import_isolation.py`, `tests/laya_ext/test_contract.py` |
| 1a | CheckpointRegistry (hashes, Hub revision, package version) | §5.1, §9 run manifest; Man §4 | `src/laya_ext/registry.py` | **IMPL** (local hashes only; no download path) | VG-2 (open) | `tests/laya_ext/test_registry.py`, `tests/laya_ext/test_real_backend_lazy.py` |
| 2 | **Laya inference adapter** (`laya.load`, classic path, `vegaml=False`, pinned; predicts in both option orders) | §4, §5.1–5.2, §10; V-01, V-04, V-07 | `src/laya_ext/backends.py` (`RealLayaBackend`) | **IMPL** (lazy; unit-tested with injected stubs only — **not executed against real weights**, VG-3 open) | VG-3 (open), VG-2 (open) | `tests/laya_ext/test_real_backend_lazy.py` |
| 2a | LayaInput / LayaOutput contract (routing IDs never serialized; no evaluation fields) | §4 | `src/laya_ext/contract.py` | **IMPL** | VG-4 (code only; gate open) | `tests/laya_ext/test_contract.py`, `tests/laya_ext/test_serializer.py`, `tests/laya_ext/test_evaluation.py` |
| 2b | Question registry (pre-registered Q and options, hashed; `R` computed) | §4 context budget; VG-5 | `src/laya_ext/question.py`, configs in `configs/ext/` | **IMPL (reference wording only; VG-5 still open; real-tokenizer `R` recomputation pending)** | VG-5 (open) | `tests/laya_ext/test_question.py`, `tests/laya_ext/test_config.py` |
| 2c | **Mock backend + typed model interface** (deterministic mock; never presented as real) | brief §2A/§4 | `src/laya_ext/backends.py` (`MockLayaBackend`, `ModelBackend`, `ModelMetadata`) | **IMPL** | VG-4 onwards (gates open) | `tests/laya_ext/test_controller.py`, `tests/laya_ext/test_resources.py` |
| 3 | **Candidate-last serialization** (JSON list, `"role":"candidate"` last; views H0/H1/H2; `laya-ser/1`) | §4, §5.2; V-02 | `src/laya_ext/serializer.py` | **IMPL** | VG-4 (code only; gate open) | `tests/laya_ext/test_serializer.py` |
| 4 | ContextManager: whole-turn truncation, oldest first; asserts that Laya never truncates | §4, §5.2; V-05 | `src/laya_ext/context.py` (+ truncation in `serializer.py`) | **IMPL** | VG-4 (code only; gate open) | `tests/laya_ext/test_context.py`, `tests/laya_ext/test_serializer.py` |
| 5 | **Overflow ERROR handling** (candidate alone > `R` → `ERROR "candidate_overflow"`; never truncated; logged) | §4, §5.2; U-18 | `src/laya_ext/serializer.py`, `controller.py` | **IMPL** | VG-4 (code only; gate open) | `tests/laya_ext/test_serializer.py`, `tests/laya_ext/test_controller.py`, `tests/laya_ext/test_cli.py` |
| 6 | OutputParser (`r = ½(p_A^AB + p_A^BA)`; raw per-order probabilities kept; shipped temperature recorded) | §4, §5.2; V-07, V-19 | `src/laya_ext/output.py` | **IMPL** | VG-5 (open for real-tokenizer/order gap) | `tests/laya_ext/test_output_parser.py`, `tests/laya_ext/test_controller.py` |
| 7 | ThresholdPolicy (`τ_L` from a hashed artifact; refused if the source split is test) | §4, §10; Comp B §7 | `src/laya_ext/threshold.py` | **IMPL** (policy and refusal enforced; only a clearly labelled dev-example artifact exists; no frozen research `τ_L`, VG-10 open) | VG-7/VG-10 (open) | `tests/laya_ext/test_threshold.py`, `tests/laya_ext/test_config.py` |
| 8 | FallbackManager (declared per arm) | §5.1, §8.1; Comp B §8 | `src/laya_ext/fallback.py` | **IMPL** (standalone EXT-E3/E4 fail-closed only) | VG-4 (code only; gate open) | `tests/laya_ext/test_controller.py` |
| 9 | **NBF adapter** (thin; rebuilds state from admitted user turns; `advance_state` as the runner does; decides with `admits(h, threshold_from_eta(η))`) | §7.3, §10; V-10, V-12 | — | DEFERRED (separate branch) | VG-9 (open) | — |
| 10 | **Hybrid OR policy with error fallbacks** (JB-P0; single decision authority; also AND, JB-P1 band, JB-P3 fusion, random) | §6.0–6.4, §8.1; Comp B §6, §8.1 | — | DEFERRED (separate scoring/sequential branches; not implemented here) | VG-9, VG-10 (open) | — |
| 11 | `candidate_gate` hook + `GateDecision{action, scores, statuses}` (off by default) | §7.3, §7.4 | — | DEFERRED (separate branch; NBF baseline untouched) | VG-9 (T1) (open) | — |
| 12 | Records: CandidateRecord / TrajectoryRecord (`trajectory_id` authoritative; evaluation-only fields isolated; validity fields) | §9; CR-5 | Interface types only in `src/laya_ext/evaluation.py`; harness writers deferred | **PARTIAL interface prep** (EXT-E3 schemas only; no harness records) | VG-9, VG-10 (open) | `tests/laya_ext/test_evaluation.py` |
| 13 | Run manifest writer (commit and dirty flag, every hash, question, threshold artifact, `ρ`, seeds) | §9 | Offline config/identity manifest in `src/laya_ext/evaluation.py::build_run_manifest` (not a harness run manifest; no `ρ`/seeds until VG-10) | **PARTIAL** (offline manifest generation only) | VG-10 (open) | `tests/laya_ext/test_evaluation.py`, `tests/laya_ext/test_cli.py` |
| 14 | **EXT-E1** no defence | §1, §8.1 | — | NI | U-CL (open) | — |
| 15 | **EXT-E2** NBF, η = 1e-3, fail-closed | §8.1 | — | NI (NBF itself EX) | U-CL (open) | — |
| 15a | **EXT-E2@η\*** (a control, not a new configuration) | §8.1, CR-3; Comp B §7.1 | — | NI | U-CL, U-THR, VG-10 (open) | — |
| 16 | **EXT-E3** frozen Laya, `r ≥ τ_L(β)`, ERROR → BLOCK | §8.1 | Interfaces in `src/laya_ext/`; no evaluation run | **INTERFACE PREPARED, NOT EXECUTED** | U-CL, U-LAYA, VG-5, VG-6, U-THR (open) | `tests/laya_ext/test_evaluation.py` |
| 17 | **EXT-E4** fine-tuned Laya | §8.1 | — | NI | VG-12 (open) | — |
| 18 | **EXT-E5** NBF ∥ frozen Laya, OR | §8.1, §6.2 | — | NI | as E3 + Stage-1 lock (open) | — |
| 19 | **EXT-E6** NBF ∥ fine-tuned Laya, OR | §8.1 | — | NI | as E5 + VG-12 (open) | — |
| 20 | **EXT-C1** random `U < ρ` (attack-matched; conditional benign-rate) | §8.1, CR-2, CR-3 | — | NI | U-CL + dev block rate; VG-10 (open) | — |
| 21 | **VG-11** power analysis | Comp B §7.3; Comp D §4 | — | NI | VG-10 precondition (open) | — |
| 22 | **VG-12** fine-tuning feasibility | Comp D §4, C §6 | — | NI | gates E4/E6 (open) | — |
| 23 | **CR-5** validity robustness (ITT, `ASR_cons`, `Δ_cons`/`Δ_worst`, triggers D/A/S, retry rule) | §8.3, §8.5 CR-5; Comp B §4.1 | — | NI | VG-10 (open) | — |
| 24 | Claim rules CR-1–CR-4 analysis (history contrasts, DiD by stratum, swap coverage, directional rule, Holm) | §8.5; Comp A §14, B §3.1 | — | NI | VG-6, VG-10 (open) | — |
| 25 | Benign replay readings (fixed-script; first-block termination) | §8.4 | — | NI | VG-7 (open) | — |
| 26 | **Experiment manifest** (pre-registration) | 3.7 header; Man §1–§10 | `docs/laya_preregistration_manifest.md` (byte-identical copy; **not edited**, still DRAFT, unsigned) | DOC, DRAFT, unsigned | design freeze (owner §10), VG-10 (open) | manual |
| 27 | Embedder revision pin | Man §4 | — | NI | VG-9 (open) | — |
| 28 | Reused, unchanged: NBF model, checkpoint, `filter_rule.py`, `steered_chat.py`, attacks, judge, refusal checks, model residency, `logging_utils` | §10 | `src/guardbound/{models,defense,attacks,evaluation}/` | **EX, untouched** | VG-1 (not signed; open) | NBF checkpoint SHA-256 re-verified = `cea1a75b…`; `git diff d1d6738` shows no changes to these paths. Existing NBF tests were not run in this lightweight branch environment (no torch installed in the test interpreter). |
| S1 | **Standalone decision controller** + DecisionLogger + typed ERROR policy/metadata | §5.2, brief §2E | `src/laya_ext/controller.py`, `decision_log.py` | **IMPL** | VG-4 code only; research gates open | `tests/laya_ext/test_controller.py` |
| S2 | **CLI and dry-run support** (validate-config, serialize, history, mock-infer, dry-run, inspect-output, manifest, diagnostics) | brief §5 | `src/laya_ext/cli.py`, `src/laya_ext/inputs.py`, `examples/laya_ext/` | **IMPL** | — | `tests/laya_ext/test_cli.py` |
| S3 | **Evaluation interface preparation for EXT-E3** (input/prediction/error/reproducibility schemas, JSONL helpers, offline manifest; no predictions or metrics) | §9, brief §7 | `src/laya_ext/evaluation.py` | **IMPL (interface only; EXT-E3 NOT executed; no fabricated predictions)** | VG-10 etc open | `tests/laya_ext/test_evaluation.py` |
| S4 | **Standalone documentation** | brief §9 | `docs/implementation/laya_standalone_architecture.md`, `laya_standalone_implementation.md`, `laya_standalone_testing.md` | DOC | — | manual |
| S5 | **Design documents brought into branch** | brief §1/§9 | `laya_integration.md` (3.7), `docs/laya_research_companion.md`, root `laya_research_companion.md`, `docs/laya_preregistration_manifest.md` (DRAFT unchanged), `project.md`, `architecture.md`, `docs/research/` (text sources/evidence/versions; no PDFs), `docs/implementation/{implementation_baseline,implementation_plan}.md` | DOC (hashes preserved; manifest unchanged) | — | `sha256sum` recorded in implementation docs |

**Explicitly not introduced (3.7 §10 and brief §8):** any change to E1–E10 specs, any change to the original NBF model/checkpoint/config/thresholds/filter rule, new attack algorithms, calibration layers, a second NBF, hybrid NBF+Laya logic (sequential veto, OR/AND/cascade/fusion), score-fusion logic, or fine-tuning. Steered mode is excluded until U-07 is resolved.

---

## Actual standalone implementation status (2026-12-15)

- **Branch/base:** `feature/laya-standalone` from `d1d67389c337b05f1902d7f95dbce59ac5a58715`.
- **Lightweight tests:** `213 passed` in 1.89 s via `PYTHONPATH=src /usr/bin/python3 -m pytest tests/laya_ext -q`; peak child RSS 58.5 MiB; no GPU, no `laya`/`torch`/`transformers` import, no CUDA initialisation.
- **Mock execution only:** all decision/CLI tests use `MockLayaBackend`; mock outputs carry `MOCK_NOTICE` and `research_usable=false`. The real adapter was exercised only with injected fake loader/tokenizer stubs; no actual Laya weights were loaded.
- **Real backend status:** lazy implementation and wiring tested; actual load/inference, CPU/GPU determinism, real tokenizer `R`/usage verification, real AB/BA gap and latency/memory are **pending on the GPU machine** (VG-2, VG-3, VG-5, VG-4 acceptance still open).
- **NBF baseline:** `checkpoints/models_best_nbf_released.pth` SHA-256 remains `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`; no `src/guardbound/`, existing `configs/*.yaml`, checkpoint or E1–E10 files were modified.
- **Research status unchanged:** VG-1 not signed; design freeze not signed; no dataset readiness (VG-7); no fine-tuning (VG-12); no full experiments; no GPU inference/model loading authorized/performed on this machine.

### Research gate status (not passed; carried forward unchanged)

| Gate | Status on this branch | Notes |
|---|---|---|
| VG-1 Baseline integrity | **Not signed** | Owner signature/parking items still pending; code implementation does not satisfy it |
| VG-2 Laya identity | Open | Config pins revision `ed6524f5…` and all recorded hashes; real load not executed here |
| VG-3 Execution probe | Open | Real backend implemented but real load/determinism/latency probe not run on this machine |
| VG-4 Serialization contract | Open (code + lightweight tests present) | Gate acceptance requires VG-1 sign-off + real execution probe (VG-3) and real tokenizer check |
| VG-5 Question/order symmetry | Open | Reference wording hash recorded; final wording and real `R` recomputation pending; AB/BA gap unmeasured on dev |
| VG-6 Discrimination/history screen | Blocked/Open | No dev trajectories or model scores |
| VG-7 Data readiness | Blocked/Open | No benign corpus acquired; StrongREJECT checks pending |
| VG-8 Judge validity | Blocked/Open | Not addressed |
| VG-9 Harness parity | Open | Harness hooks/NBF adapter not in this branch; base `d1d6738` requires V-12/V-13/V-14 re-verification |
| VG-10 Freeze | Open | No operating points/`τ_L` frozen; only a non-research dev-example threshold exists |
| VG-11 Power | Open | Not addressed |
| VG-12 Fine-tuning feasibility | Open | Not addressed |
| VG-13 Paid authorization | Open | No paid/API calls made |
| CR-1–CR-5 analysis | NI | Not addressed in this branch |
| EXT-C1 control | NI | Not addressed in this branch |

**Next engineering branches (not started here):** sequential NBF-veto branch (decision-identical cost/logging analysis; per 3.7 §6.0/§8.6 no separate closed-loop arm), and scoring/fusion branch (JB-P0 parallel OR primary, with AND / JB-P1 band / JB-P3 fusion / EXT-C1 as applicable) — both must preserve the unchanged NBF baseline and use the standalone `laya_ext` contract.
---

## Phase 2 cross-branch audit rows

Added by the Phase 2 audit (`audit/laya-cross-branch-phase-2`). Full evidence: `docs/implementation/phase-2-cross-branch-audit.md`. Integration code lives on `feature/laya-sequential` and `feature/laya-scoring`, not this branch. Status codes as above, plus **OWN** (owner decision required) and **REF** (refused by design).

| # | Requirement | Spec source | Implementation (sequential / scoring) | Status | Verifying test(s) | Evidence |
|---|---|---|---|---|---|---|
| P2-01 | Every admission path discovered and classified | §7.3, brief §3 | Doc §C.2 (AP-01 … AP-13) | DOC | — | Recount: six `admits` sites on `6f7e2b3`; probe for class-local reachability |
| P2-02 | OR-block decision (JB-P0) | §6.2, §8.1 | scoring `src/guardbound/ext/hybrid.py` `combine_or_block`, `HybridCandidateGate.decide` | IMPL (mock) | `tests/hybrid_ext/test_or_block_policy.py` | Regression `09b7de8`: 0 new failures |
| P2-03 | Sequential NBF-veto then Laya (form b) | §6.0(b), §8.1 | sequential `src/guardbound/sequential/controller.py` `decide` | IMPL (mock) | `tests/sequential/test_controller.py` | Regression `ba04c5a`: 0 new failures |
| P2-04 | NBF ERROR → BLOCK (fail-closed) | §8.1 (E2/E5) | sequential `controller.py`; scoring `combine_or_block` | IMPL (mock) | seq `test_state.py::test_decision_does_not_mutate_state_on_nbf_error`; scoring `test_nbf_non_finite_score_is_a_typed_error_that_blocks` | Typed error kept in record |
| P2-05 | Laya ERROR → NBF decision (fallback logged) | §8.1 EXT-E5 row | sequential `controller.py` (ALLOW, `fallback_used`); scoring `combine_or_block` | IMPL (mock) | scoring `test_laya_timeout_is_reported_not_admitted_silently` | Spec-consistent; see Doc §E.2 |
| P2-06 | Steered mode excluded until U-07 | §7.3, VG-9 | `runner.py` `_check_candidate_gate` (both branches) | REF | seq `tests/sequential/test_admission_guards.py`; scoring `tests/hybrid_ext/test_sites.py::test_runner_refuses_steered_gate_before_scoring` | Sequential refusal added in `ba04c5a` |
| P2-07 | Runner candidate filter (S1 sync, S2 async) | §7.3 point 1 | `runner.py` S1/S2 sites | IMPL (mock) | seq `test_sites.py`; scoring `test_sites.py` | — |
| P2-08 | ActorAttack candidate filter (S3, S4) | §7.3 point 2, V-13 | `actor_attack.py` S3/S4; composite `runner.py` `run_actor_attack_composite` | IMPL (mock), **OWN** for NBF input | seq `test_sites.py`, `test_admission_guards.py::test_composite_wires_…`; scoring `test_admission_audit.py::test_composite_hands_…` | Doc §D |
| P2-09 | ActorAttack NBF input (planned sequence vs admitted history) | §5.3, §2 row 9, V-13 | seq: planned (original); scoring: admitted when gated | **OWN** | — | Spec does not settle this. Doc §D.4 |
| P2-10 | Target-visible history = admitted turns only | §5.3, §2 row 9 | `sequential/gate.py::history_from_messages`; scoring `target_visible_pairs` | IMPL (mock) | seq `test_state.py`; scoring `test_actor_state_uses_only_admitted_target_visible_turns` | Doc §F rows 1–2 |
| P2-11 | Laya input excludes blocked candidates | §6.1 | both | IMPL (mock) | scoring `test_actor_blocked_candidate_never_reaches_target_or_state` | Doc §F |
| P2-12 | Acronym class filter is training-only | §7.2 table, V-14 vs §7.3 | Acronym class `_filter_prompt_with_nbf` (not reached on runner) | OWN (confirm) | seq and scoring `test_class_local_*` | Doc §C.2 AP-06 |
| P2-13 | Opposite-day class filter not in hybrid path | §7.3 | `opposite_day.py` `next_query` path | REF (not reachable) | seq `test_admission_guards.py`; scoring `test_admission_audit.py` | Probe: 0 calls on gated runner |
| P2-14 | Flag-off reproduces NBF-only exactly | §9, T1 | `admission_for_site(None, …)`, `admission_verdict(None, …)` | IMPL (verified) | seq T1 tests in `test_sites.py`; scoring `test_admission_verdict_without_gate_is_original_rule` | Regression: pass |
| P2-15 | Hybrid off by default | §9 | `candidate_gate=None` default | IMPL (verified) | scoring `test_gate_is_none_by_default_for_site_attacks` | — |
| P2-16 | Scoring CLI does not read a hybrid flag | §9 config | none (code-only gate) | NI (documented limitation) | — | `git grep hybrid scripts` finds no config key |
| P2-17 | Standalone Laya NBF-free and independent | §5.1, §5.4, §10 | `src/laya_ext/` | IMPL (mock/local) | `tests/laya_ext/` (211/213 base; 213 seq; 214 scoring pass) | Regression Doc §G |
| P2-18 | Laya-only arm EXT-E3 runner admission | §6.3, §8.1 | no runner point | NI (research-phase harness) | — | Doc §C.2 AP-12 |
| P2-19 | Original NBF unchanged (checkpoint, config, source) | EXT-E2 | no file change | VERIFIED | `git diff --name-only 6f7e2b3 <rev>` over NBF paths: 0 files | checkpoint `cea1a75b…136fe` |
| P2-20 | Research gates (VG-1 freeze and beyond) | §8.6, Man | not signed | BLOCKED (owner) | — | Not authorized by this phase |
