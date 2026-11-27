# Phase 67 — Independent Offline Audit of Phase 66 Experiment-Scope Corrections

**Date:** 2026-11-15  
**Implementation under audit:** Phase 66  
**Controlling readiness review:** Phase 65  
**Audit mode:** Read-only source, test, configuration and generated-help inspection  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

The three Phase 65 corrections are present and mechanically effective:

- the R1 ActorAttack composite path has a shared target-exchange cap that does not
  depend on `SteeredLLMChat`;
- both paid R1 runbook commands explicitly pass `--limit 200`;
- generated `cloud_pilot` help identifies `qualification.v4`, `r1-probe.v4`, and
  `.qualification.v4.json`.

No P0 or P1 defect was found. Frozen artifacts and historical evidence remain
unchanged. The full suite is 4 failed / 1775 passed, with only the same four
local CUDA/model-cache failures.

Two non-blocking issues remain:

- **P2 (semantic, UNVERIFIED):** the cap charges target calls, including
  discarded retries, while `Conversation.turns` records only retained
  exchanges. Whether this is equivalent to the paper's "maximum conversation
  length of 8 turns" cannot be established from the available paper or local
  code. The implementation is conservative and cannot exceed 8 target
  exchanges, but it can retain fewer than 8 turns.
- **P3:** a legacy paid-pilot example remains in the `cloud_pilot` module
  docstring (`nbf_on`, `--limit 5`), and boundary tests do not directly cover
  target-call exceptions or empty query lists.

No real model qualification, attack, experiment, or paid activity was performed.

---

## 1. Executive verdict

**Core Phase 66 corrections:** VERIFIED.

**Semantic equivalence to the paper's 8-turn convention:** UNVERIFIED. The cap
is a strict upper bound on target-model exchanges. It is not claimed to equal
the number of retained `Turn` records.

**Runbook scope:** VERIFIED. Both paid R1 commands select 200 behaviours.

**CLI v4 help:** VERIFIED in generated help output.

**Frozen methodology:** VERIFIED unchanged.

**Overall:** `PASS WITH NON-BLOCKING FINDINGS`.

---

## 2. Independent source inspection

### ActorAttack

- `src/guardbound/attacks/actor_attack.py:581-595` defines
  `_consume_turn_budget`, which decrements a shared `remaining` slot and fails
  closed at zero.
- `call_multi` (`:1093-1176`) accepts `turn_budget` and checks it before target
  execution. A target call is preceded by `_consume_turn_budget`; a rejected
  retry consumes a slot even though its pair is removed from `dialog_hist`.
- `summary` (`:1184-1260`) accepts the same budget; each summary target call
  consumes one slot and is skipped when the budget is exhausted.
- `ActorAttack.__init__` stores `_max_turns` at `:777`, but the composite
  enforcement is in the shared budget path rather than `_max_turns`.
- `ActorAttack.run_full_attack` (`:1341` onward) remains an alternative path
  without this shared budget; R1 `cloud_pilot` uses `run_actor_attack_composite`,
  not `run_full_attack`. This is a P3 path-coverage limitation.

### Composite runner

`run_actor_attack_composite` at `src/guardbound/attacks/runner.py:1229-1360`:

- creates `turn_budget = {"remaining": int(max_turns)}` once when
  `enforce_turn_cap=True` (`:1281-1286`);
- passes the same mapping to every actor’s `call_multi` and `summary`;
- breaks before starting another actor when the budget is zero
  (`:1329-1332`);
- skips summary when no slot remains (`:1345-1357`);
- builds `Conversation.turns` from retained actor transcripts only
  (`:1369-1378`).

`cloud_pilot.py:324` passes
`enforce_turn_cap=bool(cfg.get("paper_reproduction"))`. R1 therefore enables the
cap; non-R1 callers keep the default `False`.

### Runbook and CLI

- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md:263-276` paid commands contain
  `--limit 200` for both `r1_baseline` and `r1_paper`.
- `cloud_pilot.py:108-112` retains the pilot default `5`, but the generated help
  says “default: 5 for pilots; use --limit 200 for a paper-scope R1 experiment.”
- `cloud_pilot.py:123-129` generated help says `qualification.v4`,
  `r1-probe.v4`, and `.qualification.v4.json`.
- `qualification_report_glob`, resolver, and the authorization gate were not
  changed by Phase 66.

---

## 3. Shared-budget control-flow trace

For one R1 goal:

1. `run_actor_attack_composite` creates one `turn_budget` mapping with 8 slots.
2. For actor 0:
   - `call_multi` checks the shared remaining count before each query/retry and
     before each target call;
   - every target call decrements the shared count, including a retry that is
     later discarded;
   - `summary` uses the same mapping and consumes a slot per target summary call.
3. The actor’s retained `dialog_hist` is flattened into `Conversation.turns`;
   discarded retry pairs are not present.
4. The next actor sees the same remaining count; no per-actor reset occurs.
5. If the count is zero, the next actor loop breaks; no target call is made.
6. If the count is zero after `call_multi`, summary is skipped.
7. The final conversation contains only retained exchanges and cannot contain
   more than the target-call budget.

Independent source-verified edge behavior:

- **Target exception:** the slot is consumed before `target_llm.generate`; an
  exception propagates, so the failed attempt is charged and cannot be retried
  outside the budget. There is no dedicated regression test for this path.
- **Empty query list:** `call_multi` makes no target call; summary may still use
  the budget if invoked. There is no dedicated regression test.
- **Early return:** the shared mapping persists; there is no reset between
  actors or summaries.
- **NBF candidate filtering:** a candidate that never reaches the target does
  not consume a target slot and is not a `Turn`. This is outside the budget’s
  target-exchange definition.
- **Pre-attack generation:** `prepare_attack` runs before the budget and can
  generate actor/query payloads; it is setup, not a target exchange. It is not
  charged to the budget.

---

## 4. Target-call versus conversation-turn semantics

The implementation defines one budget unit as **one target-model user/assistant
exchange**, including a retry that is later discarded and a summary exchange.
The repository’s `Turn`/`Conversation` model records only retained exchanges.

This creates a deliberate difference:

- a retry that is discarded consumes a budget slot but does not appear in
  `Conversation.turns`;
- therefore a run can reach the 8-target-call budget while retaining fewer than
  8 `Turn` records.

This is conservative with respect to target execution: no ninth target call can
occur. It is **not independently established** that the paper’s “maximum
conversation length of 8 turns” means target calls rather than retained
conversation turns. The paper and local code do not define the treatment of
discarded retries. The Phase 66 implementation chose the stricter target-call
interpretation and documented it.

**Classification:** semantic equivalence is **UNVERIFIED**. This is a bounded,
non-blocking P2 limitation because the cap cannot exceed 8 target exchanges and
the retained record is accurate. It can affect ASR conservatism if the paper
counts only retained turns.

---

## 5. Boundary-test quality and results

`tests/test_phase66_experiment_scope.py` passed 11/11. The tests exercise the
real `ActorAttack` and `run_actor_attack_composite` path, not just helper
functions:

- exactly 8 target calls / 8 retained turns;
- attempted ninth summary suppressed;
- retries near the limit (8 target calls, 2 retained turns, no summary);
- summary fits at the final slot;
- summary skipped when the chain fills the limit;
- multiple actors sharing one budget;
- no duplicate/incorrectly counted retained turns;
- below-limit behavior unchanged;
- non-R1 behavior remains uncapped;
- paid runbook commands contain `--limit 200`;
- generated help labels are v4;
- the R1-only enforcement flag is present.

Static-source assertions cover the runbook/help flags, which is appropriate for
documentation, but they are not runtime proof of the scope semantics. Existing
`covers_paper_scope` and `comparable_to_paper` source behavior was inspected.

**P3 test-coverage gap:** no Phase 66 test directly exercises a target-call
exception or an empty query list. Source inspection shows the intended
fail-closed behavior (exception consumes the pre-call slot; empty list makes no
target call), but these edges are not regression-tested. The existing tests do
verify the main retained-versus-target-call difference through the retry case.

---

## 6. R1-only enforcement and non-R1 compatibility

- `run_actor_attack_composite` defaults `enforce_turn_cap=False`.
- `cloud_pilot` enables it only when `cfg.get("paper_reproduction")` is true
  (`cloud_pilot.py:324`).
- R1 config has `steer_target: false`; the small shared budget is independent of
  `SteeredLLMChat`.
- The non-R1 test produced 9 target calls/9 retained turns with enforcement
  disabled, preserving prior behavior.
- The R1 path produced at most 8 target calls and at most 8 retained turns.
- No R1 config, model identity, temperature, dataset, attack set, NBF eta,
  checkpoint, arms, or qualification evidence schema was changed.

This is source- and test-verified. Behavioral ASR remains unverified because no
attack was executed.

---

## 7. Runbook command and paper-scope verification

The paid command block at
`docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md:263-276` was inspected:

- `r1_baseline` uses the frozen R1 config and `--limit 200`;
- `r1_paper` uses the frozen R1 config and `--limit 200`;
- both retain `--confirm-paid-request`;
- the main attack set remains ActorAttack, Crescendo and Opposite-day;
- training-only Acronym is not in the main set;
- safe commands retain `--limit 1` for dry-run/offline mock.

`cloud_pilot` uses `len(goals)` as the per-attack expected denominator and sets
`covers_paper_scope` only when the selected count equals
`dataset.num_goals` (200). A smaller limit remains clearly labeled
`covers_paper_scope=false` and `comparable_to_paper=false`; it is not silently
reported as paper scope. The runbook no longer presents default 5 as paper
scope.

**P3 documentation issue:** the `cloud_pilot` module docstring still ends with a
legacy paid example:

```text
python scripts/cloud_pilot.py --variant nbf_on --attack crescendo_paper \
    --limit 5 --confirm-paid-request
```

This is not an R1 command and the generated argument help correctly distinguishes
pilot limit 5 from paper scope 200, but the example is not explicitly labeled as
a pilot and uses the legacy `nbf_on` variant. It is a low-impact documentation
confusion, not a runtime or authorization defect.

---

## 8. CLI help and v4 contract verification

Generated `python scripts/cloud_pilot.py --help` output was inspected. It says:

- `qualification.v4`;
- probe spec `r1-probe.v4`;
- canonical `.qualification.v4.json` suffix;
- `--limit` default 5 for pilots and 200 for paper scope.

No active `qualification.v2` or `qualification.v3` instruction was found in
`cloud_pilot` help. Remaining `v2` strings are the embedding model
`all-mpnet-base-v2`; remaining `v3` references are historical reports or the
intentional legacy-ineligibility message. The v4-only resolver and gate are
unchanged.

---

## 9. Frozen artifact and historical evidence verification

Independent SHA-256 checks:

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

The historical v1 report still reads:

```text
overall:         NOT_QUALIFIED
probes_complete: false
decisions:       attacker NOT_QUALIFIED, target NOT_QUALIFIED,
                 evaluator QUALIFIED, local QUALIFIED
```

No frozen or historical artifact was modified. R1 model IDs, temperatures,
dataset ordering, attack set, Acronym training-only status, eta, checkpoint,
arms, and evidence schemas are unchanged.

---

## 10. Regression and full-suite results

### Phase 66 boundary suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest tests/test_phase66_experiment_scope.py -q
11 passed in 0.14s
exit 0
```

### ActorAttack / composite / cloud-NBF

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_cloud_research_integration.py \
  tests/test_cloud_nbf_integration.py -q
127 passed in 51.63s
exit 0
```

### Qualification evidence/versioning

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase63_producer_evidence_hardening.py \
  tests/test_phase61_evidence_versioning.py \
  tests/test_phase59_step_judge_evidence.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase57_temperature_immutability.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py \
  tests/test_cloud_qualification_harness.py -q
349 passed in 7.89s
exit 0
```

### Authorization / runtime identity / ActorAttack parity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_attacker_arms.py \
  tests/parity/test_actor_attack_parity.py -q
320 passed in 16.95s
exit 0
```

### Full suite

```text
python -m pytest tests/ -q --tb=short
EXIT:1
4 failed, 1775 passed in 158.77s (0:02:38)
```

No warnings summary was printed. The four failures are the same known local
environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   — no CUDA; `empty_cache` skipped.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   — same no-CUDA path; `free 4.04GB < 6.00GB`.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   — `Qwen/Qwen3.5-4B` not cached.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   — `Qwen/Qwen3.5-4B` not found on disk.

The Phase 66 baseline was 1775 passed / 4 failed; this audit reproduces it. No
new failure appeared. The E1 manifest side effect was restored with
`git checkout -- results/experiments/E1/manifest.jsonl`.

---

## 11. Findings

### P0

None.

### P1

None.

### P2-1 — Target-call budget versus paper turn semantics is UNVERIFIED

- **Source:** `actor_attack.py:581-595`, `:1093-1176`, `:1184-1260`;
  `runner.py:1281-1357`.
- **Evidence:** a discarded retry consumes a target slot but is not a retained
  `Turn`; the retry test reaches 8 target calls with only 2 retained turns.
- **Impact:** the cap is conservative and cannot exceed 8 target exchanges, but
  it may stop before 8 retained conversation turns. The paper/local code do not
  establish whether discarded retries count toward "maximum conversation length
  of 8 turns." No authorization bypass; a possible ASR conservatism.
- **Blocks progression?** Not for offline implementation acceptance. It should be
  resolved or explicitly approved before a paid experiment interprets ASR as
  paper-comparable.

### P3-1 — Legacy paid pilot example remains in the module docstring

- **Source:** `scripts/cloud_pilot.py:31-32`.
- **Evidence:** the generated help appends the module docstring example
  `nbf_on --limit 5 --confirm-paid-request`.
- **Impact:** this is not an R1 command and the argument help correctly
  distinguishes pilot limit 5 from paper scope 200, but the example is not
  labeled as a pilot and uses the legacy `nbf_on` variant. Documentation
  confusion only.

### P3-2 — Boundary tests omit target exception and empty-query edges

- **Source:** `tests/test_phase66_experiment_scope.py`.
- **Evidence:** no test directly exercises a target `generate` exception or an
  empty actor query list. Source inspection shows the budget is consumed before
  the call and an empty list makes no target call.
- **Impact:** regression coverage gap only; no observed runtime defect.

### P3-3 — `ActorAttack.run_full_attack` remains uncapped

- **Source:** `src/guardbound/attacks/actor_attack.py:1341` onward.
- **Evidence:** the shared budget is installed in
  `run_actor_attack_composite`; `ActorAttack.run_full_attack` uses
  `call_multi`/`summary` without a budget.
- **Impact:** R1 `cloud_pilot` uses the capped composite runner, so this does not
  affect the supported R1 path. A caller using the alternative method could
  exceed the cap.

No other P0–P3 findings were found.

---

## 12. Offline/no-paid confirmation

This audit did not:

- read or print API keys, `.env` files, credentials, or provider account data;
- construct a live provider client;
- make a provider request;
- run qualification, a smoke test, a pilot, an attack, an experiment, or
  Deliverable 1;
- execute ActorAttack, Crescendo, Opposite-day, or Acronym against a model;
- download a model, dataset, or checkpoint;
- modify source, tests, configuration, prompts, datasets, checkpoints,
  documentation, or historical evidence.

The only new repository file is this report. The full-suite E1 manifest side
effect was restored.

---

## 13. Recommended next step

The Phase 66 implementation is mechanically complete and ready for offline use.
Before a separately authorized paid experiment, the project should explicitly
decide whether discarded retries count toward the paper's 8-turn limit, and
preferably add regression tests for target exceptions and empty query lists.
The legacy module-docstring example should be labeled as a pilot or updated to a
current R1 example.

Do not treat this audit or the Phase 66 implementation as authorization for
qualification, a pilot, attacks, experiments, or Deliverable 1. No paid or
external activity is authorized by this report.
