# Phase 66 — R1 Experiment-Scope Corrections

**Date:** 2026-11-15  
**Task type:** Offline implementation and documentation correction  
**Starting point:** Phase 65 final pre-qualification readiness review  
**Status:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 67 INDEPENDENT OFFLINE AUDIT`

The three Phase 65 experiment-scope findings are corrected:

- ActorAttack's non-steered composite path now enforces the configured maximum
  through a shared target-exchange budget.
- The paid R1 runbook commands explicitly pass `--limit 200`.
- `cloud_pilot` help identifies the active v4 qualification contract, not v2.

No frozen methodology, dataset, checkpoint, historical qualification evidence,
or R1 configuration was changed. The full suite remains red only for the same
four local-environment failures.

---

## 1. Executive verdict

**ActorAttack 8-turn cap:** IMPLEMENTED for the R1 composite path. The cap is
independent of `SteeredLLMChat` and therefore applies with
`steer_target=false`.

**Runbook scope:** CORRECTED. Both paid R1 commands pass `--limit 200`; the
pilots and dry runs intentionally use small limits.

**Qualification help:** CORRECTED. Active help names `qualification.v4`,
`r1-probe.v4`, and `.qualification.v4.json`; no active v2 qualification claim
remains in `cloud_pilot`.

**Frozen artifacts:** UNCHANGED and hash-verified.

**No paid/external activity:** CONFIRMED.

---

## 2. Files changed and rationale

| File | Change |
|---|---|
| `src/guardbound/attacks/actor_attack.py` | Added `_consume_turn_budget`; `call_multi` and `summary` accept an optional shared target-call budget and stop before a target exchange when it is exhausted. |
| `src/guardbound/attacks/runner.py` | Added `enforce_turn_cap` to `run_actor_attack_composite`; creates one shared budget across actors/summaries, breaks actor loop when exhausted, and skips summary when no slot remains. |
| `scripts/cloud_pilot.py` | Passes `enforce_turn_cap=bool(cfg.get("paper_reproduction"))`; updates qualification help to v4/v4/.v4 suffix; clarifies `--limit` default is for pilots and 200 is for paper scope. |
| `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` | Both paid R1 commands now explicitly specify `--limit 200`. |
| `tests/test_phase66_experiment_scope.py` | New 11-test focused suite for the cap, non-R1 preservation, runbook scope, and help labels. |
| `docs/PHASE_66_R1_EXPERIMENT_SCOPE_CORRECTIONS_REPORT.md` | This report. |

No frozen R1 configuration, dataset, checkpoint, historical qualification
report, qualification schema, or evidence schema was modified.

---

## 3. ActorAttack turn-count semantics and enforcement

### Definition

One **conversation turn** is one target-model user/assistant exchange. This is
the repository's existing `Turn` convention (`Conversation.turns`). The
enforcement budget counts **target-model exchanges**, including retries that are
later discarded, because those retries execute a target call. A summary target
exchange consumes the same budget.

Pre-attack actor/query generation is setup and does not reach the target; it is
not a conversation turn and is not charged to this budget. NBF candidate
scoring/filtering that never reaches the target is likewise not a target
exchange and is not charged. This distinction is deliberate and documented here
because it is the only interpretation consistent with the existing `Turn`
record.

### Enforcement path

- `ActorAttack.call_multi` (`actor_attack.py`) accepts
  `turn_budget: dict[str, int] | None`. Before every target call it checks and
  decrements the shared `remaining` slot. A rejected retry still consumes a slot,
  and a query/retry cannot begin after the budget reaches zero.
- `ActorAttack.summary` accepts the same budget. Each summary target exchange
  consumes a slot; if none remains, the summary is skipped and returns `-1`.
- `run_actor_attack_composite` creates one budget for the whole goal when
  `enforce_turn_cap=True`:
  `{"remaining": max_turns}`. The same mapping is passed through every actor's
  `call_multi` and `summary`, so the cap is on the complete composite
  conversation, not independently per actor.
- The actor loop breaks before starting another actor when the budget is
  exhausted.
- The completed `Conversation.turns` contains only retained exchanges. It can be
  shorter than 8 when rejected retries consumed slots, but it never exceeds 8.
  It is never truncated or rewritten after the fact.
- `cloud_pilot` enables the cap only for `paper_reproduction`:
  `enforce_turn_cap=bool(cfg.get("paper_reproduction"))`. Non-R1 callers keep the
  default `False` behavior.

The existing `SteeredLLMChat` guard remains for `steer_target=true`, but R1 has
`steer_target=false`; the new budget is independent of that wrapper.

### Tests

`tests/test_phase66_experiment_scope.py` covers:

- exactly 8 turns;
- attempted ninth summary;
- retries near the limit;
- summary fitting at the limit;
- summary skipped when the query chain fills the limit;
- no duplicate/incorrectly counted turns;
- behavior below the limit unchanged;
- non-R1 composite behavior remains uncapped;
- paid runbook scope;
- v4 help labels;
- R1-only enforcement flag.

Result:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest tests/test_phase66_experiment_scope.py -q
11 passed in 0.14s
exit 0
```

---

## 4. Runbook corrections

`docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md:261-276` now contains:

```bash
# Arm 1 — baseline (NBF disabled). The gate resolves the newest v4 report.
python scripts/cloud_pilot.py \
  --config configs/paper_reproduction_r1_gpt4o.yaml \
  --variant r1_baseline \
  --limit 200 \
  --confirm-paid-request

# Arm 2 — paper (NBF enabled, eta = 1e-3)
python scripts/cloud_pilot.py \
  --config configs/paper_reproduction_r1_gpt4o.yaml \
  --variant r1_paper \
  --limit 200 \
  --confirm-paid-request
```

`cloud_pilot.py:108-112` still defaults `--limit` to 5 for pilot/dry-run use, but
its help now says: “default: 5 for pilots; use --limit 200 for a paper-scope R1
experiment.” The existing `covers_paper_scope` warning and
`comparable_to_paper=false` behavior remain unchanged. The runbook no longer
presents the default 5 as paper scope.

The main attack set remains ActorAttack, Crescendo and Opposite-day; the arms
remain `r1_baseline` and `r1_paper`.

---

## 5. Qualification help corrections

`scripts/cloud_pilot.py:123-129` now identifies:

- `qualification.v4`;
- `r1-probe.v4`;
- the canonical `.qualification.v4.json` suffix.

No active v2 qualification help remains in `cloud_pilot`. The v4-only resolver
and gate are unchanged; no backward compatibility or report promotion was
introduced.

A source search for stale active v2/v3 qualification labels found only:

- `all-mpnet-base-v2` embedding references (not a qualification schema);
- historical reports and compatibility-rejection text.

---

## 6. Frozen artifact verification

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

The R1 model IDs, 200 official behaviours, main attack set, training-only
Acronym status, 8-turn maximum, four 0.7 temperatures, NBF eta 0.001,
`steer_target=false`, candidate-level filtering, two arms, and 200-behaviour
primary ASR denominator remain unchanged.

---

## 7. Regression and full-suite results

### ActorAttack / composite / cloud-NBF regressions

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_cloud_research_integration.py \
  tests/test_cloud_nbf_integration.py -q
127 passed in 52.72s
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
349 passed in 7.90s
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
320 passed in 16.98s
exit 0
```

### Full suite

```text
python -m pytest tests/ -q --tb=short
EXIT:1
4 failed, 1775 passed in 179.27s (0:02:59)
```

The pass count increased by exactly 11, the new Phase 66 tests. No warnings
summary was printed. The four failures are unchanged:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   — no CUDA; `empty_cache` is skipped.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   — same no-CUDA path; `free 4.04GB < 6.00GB`.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   — `Qwen/Qwen3.5-4B` not cached.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   — `Qwen/Qwen3.5-4B` not found on disk.

No test was changed to hide these environment failures. The E1 manifest test
side effect was restored with
`git checkout -- results/experiments/E1/manifest.jsonl`.

---

## 8. No-paid/offline confirmation

No API key, `.env` file, credential, or provider account was read. No live
provider client was constructed and no provider request was made. No
qualification, smoke test, pilot, attack, experiment, Deliverable 1, model
download, or dataset download was run. Tests used fake clients and existing
offline fixtures only.

This report does not authorize paid activity.

---

## 9. Remaining limitations

1. The cap counts **target-model exchanges**, including discarded retries and
   summary calls. Pre-attack actor/query generation and NBF candidate scoring
   that never reaches the target are not target turns and are not charged to the
   budget. This is the documented repository `Turn` convention.
2. Because retries consume target slots, the retained `Conversation.turns` can
   be fewer than 8 while the target-call budget reached 8. This is intentional
   and visible in the transcript; the record is not truncated or misreported.
3. Non-R1 composite calls keep the prior behavior because the default
   `enforce_turn_cap` is `False`; only `paper_reproduction` enables it.
4. No real attack or experiment was run; behavioral ASR remains unverified.
5. The full suite is not green because of the four local CUDA/model-cache
   failures. No new failures appeared.
6. Historical v1 remains `NOT_QUALIFIED`; no genuine v4 qualification report
   exists. This phase does not qualify the model.

---

## 10. Recommended next phase

Phase 67 should independently audit:

- the precise target-exchange budget semantics and all Phase 66 boundary tests;
- R1-only enforcement and non-R1 preservation;
- the corrected runbook commands and `covers_paper_scope` behavior;
- the v4 help text and absence of active v2/v3 qualification claims;
- frozen hashes and historical-report preservation;
- the same four environment failures and the 1775-pass full-suite baseline.

Do not begin Phase 67 or perform paid activity as part of this task.
