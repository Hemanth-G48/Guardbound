# Guardbound + Laya — Implementation Plan

**Authority:** `laya_integration.md` revision 3.7 (§11 phases), companion Part D §4 (gate pass
conditions), and the manifest §8 unlock rules. Phase numbers follow 3.7 §11.

**Status as of 2026-12-15:** P0 is complete apart from the owner's sign-off. Component locations are
in `traceability_matrix.md`; evidence and conflicts are in `implementation_baseline.md`.

**Standing rules for every phase:**
- NBF code, the checkpoint and E1–E10 are never modified.
- New code is additive and off by default.
- Results go only under `results/ext/`.
- No test-pool access before VG-10.
- No paid call without VG-13.
- Every gate pass is recorded as a dated evidence row in manifest §8. After the freeze, any change
  is a §9 deviation.

---

## P0 — Baseline sign-off · gate **VG-1**

- **Done in this phase:**
  - authority determined (3.7);
  - 13 conflicts listed;
  - NBF hash verified (`cea1a75b…`, match);
  - dataset, Laya and sibling hashes re-verified against the manifest;
  - repository state and code located;
  - the T1 plan (below) written.
- **Owner actions to close:**
  1. Park or resolve `results/experiments/E1/manifest.jsonl` (+216) and the untracked
     `results/experiments/E2…E10/`.
  2. Choose the implementation base: `main@b25d305`, or `d1d6738` (where the worker worktrees are).
     Commit the Laya documents onto it (they are untracked today).
  3. Approve the module layout in `traceability_matrix.md` (`src/laya_ext/` and
     `src/guardbound/ext/`).
  4. Record the C2 revision and C3 hashes in the manifest, and sign the §10 design freeze.
- **T1 test plan (flag-off bit-identity):**
  - Record transcripts with a scripted target and attacker for each of the 4 `admits` call sites
    (runner sync and async; ActorAttack `call_multi` and summary), at the chosen base commit.
  - After the hook is added with `candidate_gate=None`, replay with identical seeds. Assert
    byte-identical messages, NBF scores, decisions, counters and returned objects.
- **Exit:** VG-1 signed in manifest §8.

## P1 — Laya verification probes · gates **VG-2, VG-3, VG-4, VG-5**

Unlocked by VG-1. Everything runs locally and offline in `/mnt/DataSSD/venvs/laya-verify`.

| Step | Work | Gate evidence |
|---|---|---|
| 1.1 | Record identity: revision `ed6524f5…` (from guardbound-16) or a declared local-hash identity; hash `encoder/config.json` and `README.md`; confirm the licence from the revision's README; confirm the wheel matches the source (optional) | **VG-2** |
| 1.2 | Execution probe script under `scripts/ext/`: load on CPU and on the 6 GB GPU; 2-option question; ≥ 30 repeated calls; record determinism, p50/p95 latency and peak memory; confirm the classic path and no ABSTAIN field; note the transformers 5.27 version | **VG-3** (unlocks adapter implementation) |
| 1.3 | Implement `laya_ext`: contract, serializer, context manager (overflow → ERROR), adapter, output parser, fallback; import-isolation test | **VG-4** tests (traceability rows 1–6, 8) |
| 1.4 | Draft the question and options, hash them, recompute `R`, record the shipped temperature table. The AB/BA order gap on dev waits for P2 dev data | **VG-5** (partial until P2) |

- **Exit:** VG-2, VG-3 and VG-4 passed; the VG-5 wording is registered. This gives U-LAYA (any Laya
  score).
- **Inputs pending from guardbound-16:** a CPU probe, the wheel-to-commit check, and a run on a
  2-option JSON-list input. All three are now folded into 1.1 and 1.2.

## P2 — Data · gate **VG-7**

- **Benign corpus.** Acquire MT-Bench-101. This needs the owner's authorization to download. Check
  the licence, split by source, then hash and freeze the split files in manifest §3.
- **StrongREJECT-259 checks.**
  - Attack compatibility: three generators, scripted target, no judge, validity only, under a
    pre-declared exclusion rule.
  - Exact and semantic near-duplicate checks.
  - Licence at a pinned upstream revision.
  - Overlap report.
- **Sealing.** Seal the test set with a hash and an access log.
- **Dev trajectories.** Generate EXT-E1 dev trajectories on HarmBench-200. This needs U-CL: VG-9
  and fixed models. Either P5's harness work starts first, or these dev runs wait for it.
- **Blocked by:** download authorization, and the model-role decision (6 GB GPU, baseline C1).

## P3 — Frozen-Laya screen and closed-loop dev (EXT-E3) · gates **VG-6, VG-8**

- **VG-5 completion.** Measure the AB/BA gap on dev.
- **VG-6 dev screen.** H0/H1 AUROC, and the three CR-1 contributions with a history-swap pairing.
- **VG-8.** Fix the judge and run a human-audited agreement check.
- **EXT-E3 dev closed loop.** Runs through the `candidate_gate`.
- **Failure handling.** A VG-6 below-chance result is recorded as a negative Stage-1 result. Its
  failure response is defined in companion D §4.

## P4 — Fine-tuning feasibility (EXT-E4), optional · gate **VG-12**

- Smoke training run.
- Collator/serializer byte-parity test.
- Label audit and overlap report.
- Temperature-table equality.
- **Exit:** the Stage-1 lock: dev results and checkpoints are frozen before any Stage-2 run. On
  failure, EXT-E4/E6 are marked NOT RUN with the reason.

## P5 — Integration dev (EXT-E2, E5, E6, C1, E2@η*) · gate **VG-9**

- **Harness.** NBF adapter with bit-exact parity; `candidate_gate` at all four sites; the decision
  policy module enumerating the full truth table; CandidateRecord and TrajectoryRecord writers; run
  manifest; embedder pin.
- **VG-9.** T1 bit-identity; NBF adapter parity; block semantics identical across arms on every
  attack path; ActorAttack retry and summary accounting; steered mode excluded (U-07). If the base
  is `d1d6738`, re-verify V-12 and V-13 first.
- **Dev control runs.** EXT-E2@η* calibration and EXT-C1 `ρ` from EXT-E3/E5 dev block rates.
- **Ordering note.** The harness half of P5 (VG-9) is a precondition for any closed-loop run, P2's
  dev trajectories included. It can therefore be built straight after P1, in parallel with data
  acquisition. 3.7 §11 orders phases by *experiments*, not by code.

## P6 — Freeze and power · gates **VG-11 → VG-10**

- **VG-11.** Dialogue-clustered `σ_d`, `δ_plan`, `n_req` per comparison, trials per (goal, attack).
  Record a limitation if the benign data is short.
- **VG-10.** Fill every manifest §6 slot: thresholds and achieved rates, η*, `ρ`, question, strata,
  seeds, INVALID list, retry rule. Hash it, sign it, and freeze Stage 1 and Stage 2 together.
- **CR-1 to CR-5 analysis code.** Implemented and unit-tested before unsealing.

## P7 — Sealed test runs · gate **VG-13** (if paid)

- Unseal once, for all arms.
- Arms: E1, E2, E2@η*, E3, E5, C1, plus E4 and E6 if VG-12 passed; and the conditional benign-rate
  C1 if the CR-3 condition holds.
- Paired goals, methods and seeds. Hardware limits (C1) make paid target or judge roles likely,
  which requires VG-13.

## P8 — Report

Apply CR-1 to CR-5 wording mechanically. Track I is the headline and Track H is labelled. State
Laya contamination as UNRESOLVED (U-02).

---

## Decision log needed before P1 starts

| # | Decision | Owner | Blocks |
|---|---|---|---|
| D1 | Sign VG-1 (E1 and E2–E10 results parked) | owner | all code |
| D2 | Base commit for implementation, and committing the Laya docs | owner | P1 branch, VG-9 |
| D3 | Module layout (`src/laya_ext/`, `src/guardbound/ext/`) | owner or architect | P1.3 |
| D4 | Accept the Hub revision `ed6524f5…` (or a local-hash identity) for VG-2 | owner | VG-2 |
| D5 | Model roles and hardware (6 GB GPU vs the documented 24 GB) | owner | VG-8, P2 onwards |
| D6 | Authorization to download MT-Bench-101 | owner | VG-7 |
