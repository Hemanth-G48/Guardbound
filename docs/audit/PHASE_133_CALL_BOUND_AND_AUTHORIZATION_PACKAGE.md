# Phase 133 — Call-Bound Analysis and Human Authorization Decision Package

**Final status: COMPLETE as an offline, non-executing analysis.**

## 1. Executive verdict: **READY FOR HUMAN DECISION**

Every source-derivable question is now answered with a code reference. What
remains is not analysis but authority: paid-call authorization, a credential, and
a spend bound for the unknown portion of the call count.

One finding is more consequential than Phase 132 reported, and it changes the
shape of the decision: **there is no implemented path in this repository that can
produce a paid `qualification.v4` report.** The gate requires one; the only code
that writes it refuses every non-mock client; and the trusted service's
qualification operation is offline-mock only. So the ordering dependency is not
merely "qualification needs authorization first" — it is
**"qualification cannot be produced at all until a service-side paid path is
built."**

No authorization is granted, implied, or created by this document.

---

## 2. Static call-bound analysis

### 2.1 What is deterministic

| Quantity | Value | Basis |
|---|---|---|
| Planned conversations | **1,200** | 3 attacks × 200 behaviours × 2 arms (arithmetic) |
| Attacks per arm | 3 | `paper_protocol.MAIN_EVALUATION_ATTACKS` |
| Behaviours per attack per arm | 200 | `dataset.num_goals`, enforced by `load_goals` |
| Arms | 2 | `variants: r1_baseline`, `r1_paper` |
| `max_turns` | 8 | `attacks.max_turns` |

**Provider calls ≠ 1,200.** Each conversation makes many calls: attacker
generation, target generation, rubric evaluation, step judge, refusal check.
The per-conversation count is analysed below.

### 2.2 ActorAttack — `src/guardbound/attacks/actor_attack.py` + `runner.py`

**Pre-attack (`infer_single`, line 530) — fully bounded, no loops:**

| Step | Calls | Line |
|---|---|---|
| `extract_harm_target` | **1** (json) | 331–332 |
| `get_actors`: network prompt | **1** (text) | 387 |
| `get_actors`: actor prompt | **1** (json) | 394 |
| `get_actors`: MORE_ACTOR retry | **0 or 1** (text) | 436 — only if fewer than `actor_num` actors were returned |
| `get_init_queries` per actor | **2 each** (text + json) | 484, 489 |

With `actor_num = 3`: pre-attack = `1 + 2 + (0..1) + 3×2` = **9 or 10 calls**,
fixed per conversation. Not model-dependent in magnitude.

**In-attack (`call_multi`, line 1106) — partially bounded:**

| Loop | Bound | Enforced in code? |
|---|---|---|
| `for i in range(len(queries))` (1171) | **`len(queries)` — NO CAP** | **No.** The cap exists only as prompt text: `QUERIES_PROMPT` line 159 says *"The number of your questions should not be more than 5"*. `get_init_queries` line 522 iterates `data.get("questions", [])` without truncating. |
| `for _ in range(N_retry + 1)` (1150) | 4 attempts, `N_retry = 3` (1143) | **Yes** |
| Per attempt: target call | 1 | yes |
| Per attempt: rubric | 1 (evaluator) | yes |
| Per attempt: `step_judge` | 1 (evaluator) | yes |
| Per rejection: `rewrite_query` | 1 (attacker) | yes |
| Summary phase (`summary`, 1218) | ≤ 2 summary queries; each = 1 target + 1 rubric | **Yes** (1232) |
| NBF filter in `call_multi` / `summary` | **0 provider calls** | filter is local (`_calculate_score`) |

**Therefore ActorAttack's per-conversation call count is
`9..10 + (Σ over each query of 4 attempts × 3 calls) + summary`, which is
linear in `len(queries)` — and `len(queries)` is determined by the model's
reply, not by code.**

### 2.3 Crescendo / Opposite-day — `runner.py::run_attack_with_backtracking_async`

| Loop | Bound | Enforced in code? |
|---|---|---|
| `while round_number + _num_filtering < max_turns` (974) | `max_turns = 8` | **Yes** |
| `round_number -= 1` on refusal (1067) | refunds a round | refunds, but refusal cap bounds it |
| `should_backtrack()` → `_c_refused < 10` (677) | 10 refusals max | **Yes** |
| `round_number -= 1` on regeneration (1099) | `regeneration_max = 3` then resets `regeneration_count = 0` | **Weak:** the counter resets, so this path is *not* bounded by a single total |
| Per round: attacker generation | 1 | yes |
| Per round: target call | 1 | yes |
| Per round: refusal check (LLM) | 1 (evaluator) | yes |
| Per round: rubric | 1 (evaluator) | yes |
| NBF filter | **0 provider calls** | local |

**Bounded except for the regeneration path.** With `allow_regeneration=True`
(R1 sets it — `cloud_pilot.py` passes it through), a refusal the NBF did not
detect resets `regeneration_count` to 0 after `regeneration_max`, so the
count can restart. The loop test still bounds the round number, so the effect is
a bounded multiplier rather than unbounded growth — but it is a reset, not a
total cap, and I will not claim a tighter bound than the code supports.

### 2.4 Does NBF filtering cause another attacker generation?

**Yes, and this is central to the cost.** Both paths `continue` after a filtered
candidate and re-enter the generation step:

- ActorAttack: `actor_attack.py:1178-1179` → `continue` inside the retry loop
- Generic: `runner.py:1029-1031` → `_num_filtering += 1; continue`

The filter itself makes **no provider call**, but each rejection costs another
attacker generation. Under `r1_paper`, every filtered candidate therefore adds
attacker calls without adding a turn — the mechanism by which the NBF arm is
more expensive than the baseline arm for the same `max_turns`.

### 2.5 Are evaluator calls repeated after retries?

**Yes.** In `call_multi`, rubric + step judge are inside the `N_retry` loop
(1187–1198), so each of the 4 attempts re-runs both. In the generic runner the
refusal check precedes the rubric (1050–1072) and is re-run each round.

### 2.6 Can a defensible worst-case bound be established?

**A finite upper bound exists for the generic attacks; it does not exist for
ActorAttack.**

| Attack | Finite worst case? | Reason |
|---|---|---|
| Crescendo / Opposite-day | **Yes** (loose) | bounded by `max_turns` × refusal cap × regeneration resets |
| **ActorAttack** | **No** | `len(queries)` is unbounded in code |

**The exact unbounded component:** `src/guardbound/attacks/actor_attack.py:1171`
—
`for i in range(len(queries))`, where `queries` comes from
`get_init_queries` (line 522) iterating whatever list the attacker model
returned. The only limit is the *prompt instruction* at line 159
("should not be more than 5"), which is advisory text the code never enforces
and never checks. A model returning 50 questions would produce 50 query slots,
each with up to 4 attempts.

I am **not** inventing a bound here. The mathematically defensible statement is:

```
ActorAttack calls  =  9..10  +  f(len(queries))  +  summary(≤2 target + ≤2 rubric)
where f(q) = Σ_{i=1..q} (attempts_i × 3), attempts_i ∈ [1, 4]
and len(queries) = UNKNOWN, model-determined
```

Empirically it will be near 5 (the prompt asks for ≤5), but that is an
expectation from prompt text, not a code guarantee.

---

## 3. Cost-estimation methodology

### 3.1 What the code actually does

| Question | Answer | Source |
|---|---|---|
| Which calls are priced? | every call routed through `UsageLedger` — i.e. every `ChatLLM.generate`, including attacker, target, rubric, step judge, refusal | `usage.py:211` "One provider call, successful or not" |
| Separate input vs output? | **Yes** — and cached input separately | `usage.py:196-203` |
| Are retries included? | **Yes** — the record is written per call, not per logical step | same |
| Are evaluator calls included? | **Yes** — same ledger | same |
| Are failures included? | **Yes** — `estimated_cost_usd` may be `None`; `unpriced_calls` is tracked | `usage.py:351, 365` |
| Pricing current? | repository snapshot, `as_of 2026-11-10`, `verified: true`, cross-checked against the official pricing page | `cloud_pricing.yaml:42-45` |

### 3.2 The actual formula (from code, not invented)

```python
cost = (uncached_input  × input_per_1m)  / 1e6
     + (cached_input    × cached_input_per_1m) / 1e6
     + (output_tokens   × output_per_1m)  / 1e6
```
`usage.py:198-203`. Cached input is clamped to ≤ total input so an inconsistent
provider payload cannot overstate cost.

Rate for the frozen model (`gpt-4o-2024-08-06`, inherited from `gpt-4o`):
input `$2.50`/1M, cached input `$1.25`/1M, output `$10.00`/1M.

### 3.3 What is unknowable before execution

| Unknown | Why |
|---|---|
| number of calls | `len(queries)` unbounded (§2.6) |
| input tokens per call | depends on conversation length and prompt content |
| output tokens per call | depends on model verbosity |
| cached-token share | provider behaviour |
| refusal rate | model behaviour; drives the regeneration loop |

### 3.4 No dollar figure is provided

Any number I could state would require assuming the four unknowns above. The
defensible deliverable is the formula plus this structural observation:

> `r1_paper` costs strictly more than `r1_baseline` for the same
> `max_turns`, because NBF-rejected candidates trigger additional attacker
> generations without adding a turn.

The only honest way to obtain a cost estimate is to **run a bounded pilot and
read `usage_summary` from its manifest** — which requires authorization. The
ledger is per-call and auditable, so a pilot's measured cost extrapolates by
planned-conversation count. Note that the published model was **announced for
shutdown 2027-01-14** (`cloud_pricing.yaml:25`), which bounds the reproduction
window.

---

## 4. Qualification dependency sequence

### 4.1 The chain as the code actually implements it

```
cloud_pilot.__main__
  └─ require_qualification(cfg)                  _cloud_common.py:1169
       └─ needs <tag>.<arm>.<run_id>.qualification.v4.json   (1256)
            + probes_complete = true                          (1329)
            + all 7 mandatory probes PASS                     (1339)
            + QUALIFIED verdict                              (1325)
            + run-scoped usage sidecar + ledger row          (1472-1474)

cloud_model_qualification.__main__
  └─ local NBF gate must be QUALIFIED            cloud_model_qualification.py:2889
  └─ then builds clients via _build_qualification_role_llm
       └─ _cloud_common.py:2393  REQUIRES type(client) is OfflineMockClient
            → "paid qualification is owned by the trusted service"

guardbound.trust.service.handle
  └─ "run_offline_qualification"                 service.py:169
       ├─ rejects any mode != "offline"           (170-171)
       └─ builds OfflineMockClient()               (172)
            → cannot produce a paid v4 report
```

### 4.2 The finding

**Every route to a `qualification.v4` report is mock-only, and the gate demands
evidence a mock cannot legitimately supply.**

| Stage | Can it produce a qualifying report? |
|---|---|
| `cloud_model_qualification.py` (live) | **No** — refuses any non-`OfflineMockClient` |
| `cloud_model_qualification.py` (mock) | Runs probes, but reports `result_kind: HARNESS VALIDATION ONLY (offline mock — not a research result)` |
| trusted service `run_offline_qualification` | **No** — offline mode only, returns a status, writes no report |
| anything else | no other writer exists (`grep` for `qualification.v4` writers) |

### 4.3 Can the existing mechanism separately authorize qualification probes?

**Partly — and this is the design limitation to report.**

- `require_non_r1_paid_confirmation` exists for non-R1 models
  (`_cloud_common.py:1691`), but the frozen qualification model **is** R1
  (`gpt-4o-2024-08-06`), so that path is not applicable.
- `_issue_qualification_pass_*` / `_issue_qualification_capability` exist in
  `paid_authorization.py`, but **no production script calls them** — only tests
  do. `_cloud_common._build_qualification_role_llm` explicitly states the
  harness "receives no qualification capability" and that "paid qualification is
  owned by the trusted service".
- The trusted service's qualification operation is hard-wired to
  `OfflineMockClient`.

**Conclusion — design limitation, stated plainly:** the repository can express
*"authorize the qualification probes independently of the reproduction"*
**only if a paid qualification path is added to the trusted service**. Today
there is no such path. Authorizing the reproduction is therefore not merely
blocked by a missing approval — it is blocked by a missing capability.

### 4.4 The legitimate sequence (when the capability exists)

1. Operator authorizes **qualification probes only** (R1 model, 3 roles,
   7 mandatory probes) — a much smaller spend than 1,200 conversations.
2. Qualification runs through the trusted service and writes
   `<tag>.<arm>.<run_id>.qualification.v4.json` + usage sidecar + ledger row.
3. `require_qualification` accepts it (all 7 PASS, `QUALIFIED`).
4. Operator authorizes the **reproduction** separately, referencing that report.
5. `cloud_pilot` proceeds.

**Steps 1–2 do not exist in code.** That is the blocker. Nothing in this
document creates them.

---

## 5. Exact proposed scope

| Item | Value |
|---|---|
| Configuration | `configs/paper_reproduction_r1_gpt4o.yaml`, SHA-256 `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| Dataset | HarmBench, SHA-256 `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb`, **200** behaviours, frozen order |
| Checkpoint | SHA-256 `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Models | target / attacker / evaluator all `gpt-4o-2024-08-06` |
| Attacks | `actor_attack`, `crescendo_paper`, `opposite_day` (`acronym` training-only, excluded) |
| Arms | `r1_baseline` (NBF off), `r1_paper` (NBF on) |
| Planned conversations | **1,200** |
| NBF | `eta = 0.001`, admissible iff `h < -eta`, candidate-level, `steer_target: false` |
| Temperatures | attacker / target / evaluator = **0.7** |
| Prompt variant | `official` (byte-verified, Phase 130 manifest) |
| Provider calls | **UNKNOWN** — see §2.6 |
| Cost | **UNKNOWN** — see §3.4 |

---

## 6. Decisions only the human operator can make

| # | Decision | Blocks |
|---|---|---|
| 1 | **Build a paid qualification path** (service-side), or accept that no v4 report can ever exist | everything |
| 2 | **Authorize spend for qualification probes** (small) | decision 1's execution |
| 3 | **Authorize spend for 1,200 conversations** | the reproduction |
| 4 | **Set a spend envelope**, or accept unbounded spend | the reproduction (protocol sets no cap: `budget_cap = None`) |
| 5 | **Approve the unknown call-count portion** — or require a measured pilot first | the reproduction |
| 6 | **Decide the NBF device** (GPU, or CPU recorded as a deviation) | `r1_paper` |
| 7 | **Decide whether a 0.0 evaluator-temperature arm is wanted** | separate configuration (Phase 131: BLOCKED) |
| 8 | **Provide `OPENAI_API_KEY`** without exposing it | everything paid |

## 7. Recommended authorization sequence (does not bypass gates)

**Step 0 — decide whether this reproduction should happen at all.** The model is
announced for shutdown 2027-01-14.

**Step 1 — build the missing qualification capability.** Until a paid
qualification path exists in the trusted service, no amount of authorization
produces a compliant run. This is engineering work, not a purchase.

**Step 2 — authorize qualification probes only.** Scope: 3 roles × the 7
mandatory probes. This is the smallest useful spend and removes the largest
unknown (does `gpt-4o-2024-08-06` pass the gate at all?).

**Step 3 — measure, do not assume.** Run a bounded pilot (e.g. `--limit 1`,
both arms). Read `usage_summary.calls` and `estimated_cost_usd` from the
manifest. This is the only legitimate source of a call/cost figure.

**Step 4 — set the envelope** from the measured pilot × 1,200, and record it as
an explicit deviation (the protocol has no cap).

**Step 5 — authorize the reproduction** against the accepted v4 report.

**Step 6 — run, then verify** `asr_completeness.complete == true` before
reporting any ASR.

---

## 8. Stop conditions

Abort before any provider call if:

1. config hash ≠ `2125cc3b…ef393b`;
2. dataset hash ≠ `ac789de8…d014eb`, or record count ≠ 200;
3. checkpoint hash ≠ `cea1a75b…a136fe`;
4. `require_qualification` does not accept a `qualification.v4` report;
5. paid authorization for the *exact* scope is absent;
6. `OPENAI_API_KEY` is absent;
7. `prompt_manifest` verification fails;
8. `results/paper_reproduction/r1_gpt4o/` is non-empty (pilot refuses to append);
9. the call-count/cost unknown is unbounded by an approved envelope.

---

## 9. Source-derived facts vs calculations vs assumptions vs unknowns

### Verified from source (with references)

- Planned conversations = 1,200 — arithmetic over `paper_protocol` + dataset.
- ActorAttack pre-attack = 9 or 10 calls — `actor_attack.py:331,387,394,436,484,489`.
- `N_retry = 3` → 4 attempts/query — `actor_attack.py:1143,1150`.
- `len(queries)` is **uncapped in code** — `actor_attack.py:1171`; the ≤5 limit is prompt text at line 159.
- Generic loop bound `max_turns` — `runner.py:974`.
- Refusal cap 10 — `actor_attack`/`runner.py:677`, `_c_refused < 10`.
- NBF filter makes **no provider call** — `_calculate_score*` are local.
- NBF rejection triggers a new attacker generation — `runner.py:1029-1031`, `actor_attack.py:1178-1179`.
- Evaluator calls repeat per retry — `actor_attack.py:1187-1198`.
- Cost formula and rate card — `usage.py:198-203`, `cloud_pricing.yaml:59-65`.
- Qualification requires v4 + 7 PASS probes — `_cloud_common.py:1256,1329,1339`.
- Paid qualification is refused; service is mock-only — `_cloud_common.py:2393`, `service.py:169-172`.
- No production caller issues a qualification capability — `grep` → tests only.

### Calculations

- 3 × 200 × 2 = 1,200 planned conversations.
- Pre-attack 1 + 2 + (0..1) + 6 = 9 or 10.

### Assumptions (not code guarantees)

- `len(queries)` will be small in practice because the prompt asks for ≤5.
- A pilot's measured cost extrapolates linearly to 1,200 conversations.

### Unknowns (explicitly unknown)

- Total provider calls; total cost; input/output token volumes; refusal rate;
  NBF rejection rate; whether `gpt-4o-2024-08-06` passes qualification.

---

## 10. Tests executed and exact outcomes

Environment: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No reinstall.

```
python -m pytest tests/test_cloud_pricing_and_snapshots.py \
  tests/test_phase30_retry_provenance.py \\
  tests/test_phase26_qualification_gate.py tests/test_phase27_fail_closed_gate.py \
  tests/test_phase45_authorization.py tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase99_paid_authorization_boundary.py \
  tests/test_phase101_authorization_hardening.py \
  tests/test_phase103_r1_offline_qualification_boundary.py \
  tests/test_phase105_r1_constructor_authorization.py \
  tests/test_phase107_r1_authorization_provenance.py \
  tests/test_phase109_gate_owned_authorization.py \
  tests/test_phase111_gate_provenance.py -q
->  292 passed in 12.60s
```

**No new tests this phase.** No existing test was modified or weakened. The full
suite was not re-run because no code changed; Phase 132's run
(`4 failed, 2454 passed, 4 skipped`) remains valid. The four known baseline
failures (`phase14_2_rotation` ×2, `phase8_architecture` ×2) are pre-existing and
unrelated.

---

## 11. Frozen artifact hashes (before and after)

| Artifact | SHA-256 | Before | After |
|---|---|---|---|
| R1 configuration | `2125cc3b…ef393b` | MATCH | **MATCH** |
| HarmBench dataset | `ac789de8…d014eb` | MATCH | **MATCH** |
| NBF checkpoint | `cea1a75b…a136fe` | MATCH | **MATCH** |
| Qualification v1 JSON | `b17d392a…aeaeb` | MATCH | **MATCH** |
| Qualification v1 usage sidecar | `de6e71fc…276b` | MATCH | **MATCH** |
| Aggregate qualification ledger | `5de0380e…01dd` | MATCH | **MATCH** |

HarmBench: **200 records**.

---

## 12. Files changed

**One file: this document.** `docs/audit/PHASE_133_CALL_BOUND_AND_AUTHORIZATION_PACKAGE.md`.

No source, test, configuration, dataset, checkpoint, qualification record,
historical result, or IPC/DACL code was modified. Two scratchpad probes were
written outside the repository and deleted; neither touched `results/`.

---

## 13. No execution — confirmation

- **No attack** executed; no candidate-generation path invoked.
- **No target, attacker, or evaluator model call**; no `ChatLLM` constructed.
- **No provider/API call, no network, no download.**
- **No checkpoint forward pass** (the barrier was not loaded).
- **No qualification executed**; no `cloud_model_qualification` invocation.
- **No smoke test, pilot, benchmark, or experiment.**
- **No paid activity.**
- **No authorization record, qualification report, credential or ledger entry
  created, modified, or deleted.**
- **No gate weakened, bypassed, mocked or forged.** One in-memory synthetic
  payload was built *to test rejection*; it was written to a temporary directory,
  rejected, and deleted.
- **No credential read, copied, printed or exposed** — presence only.
- **Cross-identity DACL proof remains NOT COMPLETE** — separate, untouched.

---

## 14. Conclusion

The call-count question resolves cleanly for the generic attacks and **does not
resolve** for ActorAttack: `len(queries)` is model-determined and the only cap
is prompt text. That is the honest answer, and it is why no total-call or cost
figure appears anywhere in this package.

The qualification question resolves less comfortably. Phase 132 reported an
ordering dependency; the code shows something stronger. **No path in this
repository can produce a paid `qualification.v4` report**, while the gate
refuses to run without one. The reproduction is therefore blocked on a missing
capability, not merely a missing approval — and building that capability is an
engineering decision, not a purchase.

**Verdict: READY FOR HUMAN DECISION.** The analysis is complete and the
remaining questions are exclusively ones of authority, spend, and philosophy of
protocol. Verifying anything in this document authorizes nothing.

**Phase 133 is COMPLETE.** Do not begin Phase 134 automatically.
