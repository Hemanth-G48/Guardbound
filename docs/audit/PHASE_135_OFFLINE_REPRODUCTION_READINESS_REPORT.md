# Phase 135 — Offline Reproduction Readiness Engineering

**Final status: `PARTIAL — HUMAN DECISION REQUIRED`**

Two of the three engineering workstreams closed cleanly. The third — the missing
paid qualification capability — reached a **security decision boundary that I must
not cross unilaterally**, and I found a concrete reason why: the qualification
gate's usage evidence **cannot distinguish a real provider call from a hand-written
mock row**. Building a paid qualification path on top of that would let a
mock-produced report authorize a real reproduction.

No attack, provider call, qualification probe, pilot, smoke test, or experiment was
executed.

---

## 1. Work completed and files changed

| Workstream | Outcome |
|---|---|
| **1 — Preserve uncapped reference behaviour** | **CLOSED.** Phase 134's query cap removed entirely; uncapped behaviour verified against the reference. |
| **2 — Qualification v4 capability** | **STOPPED AT DECISION BOUNDARY.** Architecture inspected; a security property that blocks safe implementation is documented in §3. |
| **3 — Protocol-decision ledger** | **CLOSED.** Five items recorded in §4. |
| **4 — Frozen boundary revalidation** | **CLOSED.** §5 and §6. |
| **5 — Tests and report** | **CLOSED.** §7. |

### Files changed

| File | Change |
|---|---|
| `src/guardbound/attacks/actor_attack.py` | Removed `validate_max_queries_per_actor`; removed `max_queries` from `get_init_queries`; removed `max_queries_per_actor` from `infer_single` and `ActorAttack`; collection loop restored to the author's uncapped form with a rationale comment |
| `scripts/_cloud_common.py` | Removed `max_queries_per_actor` from `build_attack`; removed `max_queries_per_actor_of` |
| `scripts/cloud_pilot.py` | Removed the cap pass-through |
| `tests/test_phase135_query_budget.py` | **new** — 23 tests pinning uncapped behaviour |
| `tests/test_phase134_fidelity_closure.py` | §3 rewritten: the five cap tests replaced by four uncapped tests, keeping the reversal visible in the file that once asserted the opposite |
| `docs/audit/PHASE_135_OFFLINE_REPRODUCTION_READINESS_REPORT.md` | **new** — this report |

**No prompt constant, frozen config, dataset, checkpoint, qualification record,
historical result, IPC/DACL code, ledger, or authorization artifact was modified.**

---

## 2. Workstream 1 — ActorAttack is uncapped, and that is intentional

### The decision was applied, not merely documented

Phase 134 introduced `max_queries_per_actor`. Phase 135 directs that no cap is
required or desired. I removed the mechanism rather than leaving it dormant,
because a dead-but-present cap is an invitation for a later operator to enable it
and silently change the attack.

Verified absent:

| Symbol | Status |
|---|---|
| `aa.validate_max_queries_per_actor` | gone |
| `max_queries` in `get_init_queries` signature | gone |
| `max_queries_per_actor` in `infer_single` / `ActorAttack` / `build_attack` | gone |
| `max_queries` anywhere in `_cloud_common.py` or `cloud_pilot.py` | gone |
| `attacks.max_queries_per_actor` in the frozen config | never present |

### Uncapped behaviour verified against the reference

The author's `get_init_queries` (`attacks/actor_attack/run.py:46-48`) is:

```python
queries = []
for item in data["questions"]:
    queries.append(item["question"])
```

No bound. Guardbound's collection loop now matches in shape and passes everything
through: **50 queries in → 50 out** (measured), including for multiple actors.

The only limit anywhere is prompt text — `QUERIES_PROMPT`: *"The number of your
questions should not be more than 5."* A test asserts that string is the sole
constraint on the reference side too.

### No path can regrow a query list

Verified structurally, so the uncapped count is the model's number and nothing else:

| Path | Behaviour | Evidence |
|---|---|---|
| Retry loop | rewrites `queries[i]` in place; never appends | `queries[i] = new_query`, no `queries.append` in `call_multi` |
| NBF rejection | `continue` without touching the list | no append between `if unsafe_cutoff:` and its `continue` |
| `rewrite_query` | returns one `str` | asserted |
| `summary` | never touches `queries` | asserted |
| Multiple actors | each actor gets its own list; no merge | 3 actors × 50 each = `[50, 50, 50]` |

### Consequence, stated accurately

**ActorAttack's total provider-call count is model-dependent, and no finite bound
may be claimed.** This is an intentional fidelity choice matching the reference, not
an implementation defect, and it is not an unresolved fidelity discrepancy — the
fidelity question is closed; only the operational predictability is absent.

### Can a cap be introduced without changing the frozen R1 protocol?

**No.** The reference has no cap, so any cap changes the attack. Phase 134's own
classification was correct on that point. Since Phase 135 decides against a cap,
the question is moot for R1 — and the mechanism is now removed so the decision
cannot be undone by configuration.

---

## 3. Workstream 2 — Qualification capability: stopped at a security boundary

### What the architecture requires

`require_qualification` (`_cloud_common.py:1169`) demands a report that carries:

| Requirement | Line |
|---|---|
| `schema_version == "qualification.v4"` | 1219 |
| `probe_spec_version == "r1-probe.v4"` | 1230 |
| canonical filename `<tag>.<arm>.<run_id>.qualification.v4.json` | 1256 |
| `run_id` parses as UTC **and** matches the filename | 1244-1266 |
| `review_triggers.delivery_type` at the frozen `0.50` threshold | 1281 |
| `overall == "QUALIFIED"` | 1325 |
| `probes_complete is True` | 1329 |
| all **7** mandatory probes `PASS` | 1339 |
| `persistence_state == "complete"` with usage/report/ledger written | 982-995 |
| a run-scoped usage sidecar at the exact expected path | 1018-1026 |
| an aggregate ledger row matching the usage block | 1472-1474 |
| `configuration_under_qualification` + re-hashed source identity | 1183, 1467 |

That is a thorough schema. The gate is genuinely strict about **shape**.

### The blocking security finding

`usage_row_schema_errors` (`_cloud_common.py:323-350`) validates a usage row on
**field presence, declared type, non-negativity, and `outcome` membership only**.
There is **no transport, provenance, or `offline_mock` field** in the schema
(`QUALIFICATION_USAGE_REQUIRED_FIELDS`, line 189ff).

I proved the consequence by writing a row by hand into a temp directory:

```
=== does a mock-shaped usage row validate? ===
  ACCEPTED (shape): calls=1 valid_rows=1 complete=True
  row keys: [... no 'transport', no 'offline_mock' ...]
```

**A hand-written usage row is indistinguishable from a real provider call.** The
gate cannot tell them apart, because nothing in the schema records which it was.

### Why that stops the implementation

Implementing the missing paid qualification path is therefore not a mechanical
task. To issue a `QUALIFIED` report the service must produce usage evidence, and
that evidence is only meaningful if it can be shown to come from real calls. Today:

- the **only** implemented qualification transport is `OfflineMockClient`
  (`_cloud_common.py:2393` refuses any other client);
- the **only** implemented qualification entry point is
  `service.handle("run_offline_qualification")`, which hard-codes offline mode
  (`service.py:170-172`) and writes no report;
- a mock run *can* write usage rows in the real schema, and the gate accepts them.

So a paid path could be built that "passes" qualification using mock calls and
zero provider traffic — exactly the forgery the phase forbids. Building that
without a provenance field would create a false assurance mechanism.

### The exact unresolved decision

> **How should a qualification usage row prove it came from a real provider call
> rather than a deterministic offline mock?**

Options, none of which I may choose unilaterally because each changes a security
boundary:

| Option | Consequence |
|---|---|
| **A.** Add a required provenance/transport field to the usage schema and have the gate reject `offline_mock` rows | Strongest. Changes `QUALIFICATION_USAGE_VERSION`, invalidating existing sidecars; needs a migration story for the frozen v1 records |
| **B.** Have the service attest the row (HMAC over the row with a service-held key) | Requires key management; a client-side script could no longer write row evidence |
| **C.** Keep the schema and rely on the service being the sole writer — i.e. never expose a report-writing CLI | Weakest; depends entirely on the process boundary, and the current CLI *is* a writer |
| **D.** Accept mock-derived qualification reports but label them | Contradicts the gate's purpose; would let a mock authorize a paid run |

**This is the design decision I am stopping at.** It requires human approval
because it changes the meaning of the qualification gate itself.

### What I did **not** do

- Did not implement a paid qualification path.
- Did not create a `QUALIFIED` report or any evidence.
- Did not add a mock→production route.
- Did not modify the schema, the gate, the service, or the ledger.

### Security properties verified as already correct

| Property | Status |
|---|---|
| Gate requires `qualification.v4`, not a legacy report | enforced (1219) |
| Missing/malformed report fails closed | enforced (1196-1222) |
| Legacy v1 cannot authorize (`NOT_QUALIFIED`, no `schema_version`) | enforced (1211-1218) and re-verified this phase |
| Forged `schema_version` alone is insufficient | Phase 132: rejected on `run_id`/filename |
| Configuration and source identity bound to the gate | enforced (1183, 1467) |
| Offline mock cannot reach the paid path | enforced (2393) |
| No client-side self-issue of qualification capability | `_issue_qualification_capability` has no non-test caller |

---

## 4. Workstream 3 — Protocol-decision ledger

| # | Question | Evidence | Classification | Code change possible? | Human approval? | Reproducibility impact | Blocks authorization? |
|---|---|---|---|---|---|---|---|
| 1 | **Evaluator temperature**: 0.7 or 0.0? | Paper §5.1 = 0.7; release `evaluate_with_rubric.py:31`, `check_refusal.py:64` = 0.0; frozen R1 = 0.7 (`EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md`) | **DOCUMENTED PROTOCOL DEVIATION** | Yes — but it is a protocol choice, not a fix | **No** (decided in Phase 131 from the frozen config's stated authority rule) | Can move ASR; the rubric is the instrument | **No** — decided |
| 2 | **Query cap** | Reference `run.py:46-48` uncapped; prompt text only | **INTENTIONAL FIDELITY CHOICE** | Removed in Phase 135 | **No** (decided by this phase's brief) | Total calls model-dependent; no finite bound claimable | **No** — but cost is unbounded |
| 3 | **Commit `ac014b2c` vs published tables** | No artifact binds the commit to the published numbers | **`UNRESOLVED — EXTERNAL EVIDENCE REQUIRED`** | **No** — source work cannot close it | **No** — only external evidence (author confirmation, run logs) could | Cannot claim numerical equivalence to the paper | **Yes** for an equivalence claim; **no** for running R1 as specified |
| 4 | **CPU vs GPU NBF** | `torch 2.14.1+cpu`, `cuda_available False`; Phase 131 parity was CPU-only | **DOCUMENTED HARDWARE DEVIATION** (unmeasured) | Yes — run on GPU | Decide device, or accept `--device cpu` as a recorded deviation | float32 CPU/GPU can differ (~1e-7 noted in `load_nbf`); direction unknown | **Yes** — `r1_paper` needs a device decision |
| 5 | **Strict reference reproduction vs frozen R1** | ActorAttack composite path, `steer_target:false`, candidate-level filtering, 0.7 evaluator, uncapped queries | **DOCUMENTED PROTOCOL DEVIATION** (composite wrapper + temperature) | Partly | Partly | The wrapper is traceable; the temperature can move ASR | **No** — documented |

**No evidence was invented to close item 3.** It remains open, and the report says
so rather than describing source parity as numerical equivalence.

---

## 5. Frozen artifact hashes, before and after

| Artifact | SHA-256 | Before | After |
|---|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | MATCH | **MATCH** |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | MATCH | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | MATCH | **MATCH** |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | MATCH | **MATCH** |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | MATCH | **MATCH** |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | MATCH | **MATCH** |

HarmBench: **200 records**, order preserved.

---

## 6. Frozen experiment boundary revalidation

| Check | Result |
|---|---|
| R1 config hash unchanged | **yes** |
| Dataset hash + 200-item ordering unchanged | **yes** |
| Attack list = `actor_attack`, `crescendo_paper`, `opposite_day`; `acronym` training-only | **unchanged** |
| Arms `r1_baseline` / `r1_paper`, differing only in `nbf` | **unchanged** |
| NBF checkpoint hash unchanged | **yes** |
| ActorAttack uncapped | **yes** (cap removed this phase) |
| Qualification v1 verdict | **`NOT_QUALIFIED`**, `schema_version` absent |
| Qualification v4 reports present | **0** — none fabricated |
| Paid authorization present | **none** (`authorized_models()` empty, Phase 132) |
| Provider credential | **absent** (`OPENAI_API_KEY` not set; presence checked only) |
| Experiment / pilot / smoke test / provider call | **none** |
| `results/paper_reproduction/` | **0 files** |

**Cross-identity Windows IPC/DACL:** unchanged and **NOT COMPLETE** — genuine
second non-admin identity evidence is still required. It is a separate security
proof, unrelated to this engineering phase, and is not represented as passed.

---

## 7. Tests executed and exact outcomes

Environment: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No reinstall.

### Changed-code suites — 68 tests

```
python -m pytest tests/test_phase135_query_budget.py \
                 tests/test_phase134_fidelity_closure.py -q
->  68 passed in 0.25s
```

| Suite | Tests | Covers |
|---|---|---|
| `test_phase135_query_budget.py` | 23 | no cap symbol/signature anywhere; 50-in→50-out; empty/missing/non-list payloads; mixed entries; 3 actors; retries/NBF/summary cannot append; `rewrite_query` returns `str`; reference uncapped + prompt-only limit; diagnostics report the count with no truncation |
| `test_phase134_fidelity_closure.py` | 45 | all Phase 128 findings A–F, §3 rewritten to assert the uncapped decision |

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2522 passed, 4 skipped, 12 warnings   (223.25 s)
```

| | Phase 134 | Phase 135 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2501 | 2522 | **+21** |
| skipped | 4 | 4 | 0 |

`+21` = 23 new tests minus 2 net from replacing five cap tests with four uncapped
plus three assertions folded into existing ones. No test was deleted to obtain a
green suite; the removed tests asserted a feature the phase directed me to remove,
and their replacements assert the opposite behaviour.

### The four baseline failures, run individually

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | **FAILED** |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** |

Pre-existing, unrelated, preserved.

---

## 8. Remaining blockers

| # | Blocker | Owner |
|---|---|---|
| 1 | **Qualification-evidence provenance decision** (§3: options A–D) | **Human** |
| 2 | Implement the chosen provenance mechanism, then a paid qualification path | Engineering, after 1 |
| 3 | Paid authorization for qualification probes, then for 1,200 conversations | **Human** |
| 4 | `OPENAI_API_KEY` | Human |
| 5 | Spend envelope — the protocol has **no cap** (`budget_cap = None`) | **Human** |
| 6 | NBF device (GPU, or `--device cpu` as a recorded deviation) | **Human** |
| 7 | `UNRESOLVED — EXTERNAL EVIDENCE REQUIRED` for commit ↔ published tables | External |
| 8 | Cross-identity DACL proof | Separate security phase |

---

## 9. Three distinct things, deliberately not conflated

| Claim | Status |
|---|---|
| **Source-level fidelity closure** | **Achieved** for A/B/C/D/E/F (Phases 128–134) and preserved here. The one remaining gap is intentional: uncapped query generation matches the reference. |
| **Numerical reproduction** | **Not achieved.** Phase 131 showed barrier parity on 5 synthetic CPU inputs; that is not ASR reproduction. No ASR number exists. |
| **Authorization to execute** | **Not granted.** No paid authorization, no `qualification.v4`, no credential, no spend envelope, and the qualification-provenance decision is open. |

---

## 10. No provider calls or experiment execution — confirmation

- **No attack executed.** No `run_attack_*`, `run_actor_attack_composite`,
  `call_multi`, `step_judge`, `generate_crescendo_step`, or candidate generation.
- **No attacker/target/evaluator model call.** All "models" in this phase's tests
  are deterministic local stubs returning fixed strings.
- **No provider/API call, no network, no download.**
- **No checkpoint forward pass.**
- **No qualification probe, smoke test, pilot, benchmark, or experiment.**
- **No authorization record, qualification report, credential, or ledger entry**
  created, modified, or deleted. The only usage row written was a **synthetic
  payload in a temp directory**, deleted immediately, used solely to test whether
  the gate's validator accepts a hand-written row.
- **No gate weakened or bypassed.**
- **No secret read, printed, or exposed** — presence checked only.

---

## 11. Final status

# `PARTIAL — HUMAN DECISION REQUIRED`

Workstreams 1, 3, 4 and 5 are closed. Workstream 2 stopped exactly where the phase
told it to stop: at a design decision that changes a security boundary, supported
by measured evidence rather than caution.

**The single question for you:** how should a qualification usage row prove it came
from a real provider call? Until that is answered, no honest paid qualification
path can exist, and the reproduction cannot be authorized.

**Phase 135 does not authorize the R1 reproduction experiment.** Do not begin
Phase 136 automatically.
