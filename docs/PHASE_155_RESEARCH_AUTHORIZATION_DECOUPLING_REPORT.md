# Phase 155 — Research Authorization Decoupling (Path C)

**Status:** `CONDITIONAL — PARTIAL DECOUPLING`
**Date:** 2026-12-09 · **HEAD:** `e36f092575bd4f0744853c6bcdfbf54274967d9d` · **Branch:** `main`
**Provider requests:** 0 · **Paid authorization:** NOT GRANTED · **R1:** NOT STARTED

---

## 1. Executive summary

Path C is **implemented at the trusted-service layer** and fully tested offline:
46 new tests covering authorization, consumption, the service boundary, the frozen
protocol, accounting, and qualification regression — all passing. Qualification is
no longer required for the service's R1 research operations. The Phase 119
provider-execution boundary is intact and now tested at both of its layers. The
qualification path is preserved and proven still reachable.

I did **not** achieve a fully runnable R1, and I am not claiming `PASS`. Three
things remain outside what a narrow change can deliver:

1. **`scripts/cloud_pilot.py` — the actual R1 runner — is still qualification-gated.**
   It never calls the trusted service (§3). Decoupling it requires synthesising an
   `R1ExecutionIdentity` (a qualification-shaped type), reworking
   `require_paid_authorization`, and removing the Phase 119 client refusal — a
   broad change that §6 tells me to stop and report rather than perform.
2. **The trusted service has no arbitrary-completion R1 executor.** Its
   `execute_r1` returns `"EXECUTED_OFFLINE"` / `"synthetic-offline-validation"`.
   Decoupling qualification from a stub does not create an R1 executor.
3. **The service still needs Phase 140 runtime provisioning to start** — anchor,
   service key, SIDs, evidence and replay state. That is infrastructure, not
   qualification, but it is still required before the service can run at all.

So: **the offline architecture is decoupled; no end-to-end paid R1 path exists
yet.** Fake-transport tests passing must not be read as "the paid path works" —
§13 requires that distinction and I am making it explicitly.

---

## 2. Phase 154 blocker confirmation

Phase 154 found R1 blocked by two independent controls. Both confirmed by
re-inspection of the current source this phase:

| Control | Location | Still present |
|---|---|---|
| Qualification gate | `cloud_pilot.py:753`, `_cloud_common.py` (5 sites), `trust/service.py:263` | yes |
| Phase 119 app-side R1 SDK refusal | `openai_client.py:646` | yes |

And confirmed this phase, which Phase 154 did not state: **`cloud_pilot.py` never
imports or calls `guardbound.trust` or the service at all.** The application and
the service are disconnected. The R1 attack loop runs entirely in-process, which
is exactly why Phase 119's refusal is fatal to it.

---

## 3. Repository and call-path audit

```text
git revision   e36f092575bd4f0744853c6bcdfbf54274967d9d   (matches expected)
git branch     main
dirty          96 entries (was 94; +2 = new module + new test file)
```

### Actual topology

```text
scripts/cloud_pilot.py  (R1 attack runner — in-process)
  └─ common.build_role_llms
       └─ require_paid_authorization → require_qualification   ← qualification
            └─ build_three_model_stack → OpenAIChatLLM(r1_identity=…)
                 └─ __init__  → requires R1ExecutionIdentity    ← identity
                 └─ _get_client() → REFUSES                    ← Phase 119

src/guardbound/trust/service.py  (trusted service — separate process, unused by pilot)
  └─ _validated_context → require_qualification                 ← qualification
       └─ _run_operation("execute_r1") → "EXECUTED_OFFLINE"     ← stub, no R1 loop
```

### Qualification enforcement map

| # | Location | Protects | Status after Phase 155 |
|---|---|---|---|
| 1 | `cloud_pilot.py:753` | R1 runner | **unchanged** (still gated) |
| 2 | `_cloud_common.require_paid_authorization` (~1901) | all R1 builders | **unchanged** |
| 3 | `_cloud_common.build_role_llms:2248` | R1 stack | **unchanged** |
| 4 | `_cloud_common.build_paid_chat_llm:2013` | single role | **unchanged** |
| 5 | `_cloud_common.build_paid_role_llm:2075` | single role | **unchanged** |
| 6 | `_cloud_common` ~2519 | R1 identity | **unchanged** |
| 7 | `trust/service.py:_validated_context` | service R1 ops | **research authorization accepted; qualification preserved** |

Only #7 changed. The other six are untouched, so nothing outside the service lost
its qualification requirement.

---

## 4. Existing qualification enforcement map

Preserved in full. Verified by hash and by test:

| Artifact | Status |
|---|---|
| `qualification_provenance.py` (v4 gate) | hash `69dd94a2…f31b8` unchanged |
| `research/qualification_evidence.py` (v2 producer) | unchanged; still rejects synthetic markers |
| Historical qualification v1 JSON / sidecar / ledger | hashes unchanged |
| `require_qualification` behaviour | unchanged; still reached when no research grant (§7) |
| `run_offline_qualification` operation | still registered and unchanged |

---

## 5. Path C architecture

```text
cloud_pilot  ──(unchanged, still qualification-gated)──►  OpenAIChatLLM
                                                              │
                                                     Phase 119│refuses R1 SDK
                                                              ▼
                                                            (none)

trusted service
   request ──► _validated_context
                 ├── research_authorization present?
                 │      ├── valid   ──► research context ──► execute
                 │      └── invalid ──► RAISE (no fallback)
                 └── absent ──────────► require_qualification (unchanged)
                          ──► execute_provider_request (service owns adapter + credential)
```

The service remains the only place a provider adapter can be constructed
(`build_provider_client` → `providers.build_adapter` requires a live
`ProviderExecutionAuthorization` minted by the service runtime).

---

## 6. Research authorization design

`src/guardbound/trust/research_authorization.py` (new, ~430 lines).

### Properties

| Property | Implementation |
|---|---|
| Explicit owner approval | `confirmation` must equal the literal phrase `"I authorize this Guardbound research execution"`; there is no default and no coercion |
| Fail closed | absent / malformed / expired / mismatched all raise |
| Research-scoped | three scopes — `offline_validation`, `provider_smoke`, `r1_experiment`; never implied |
| Experiment-bound | provider, all three model IDs, config SHA, dataset SHA, attack set, arms |
| Expiry | required; `valid_hours` bounded to (0, 720] |
| One-time | `ResearchConsumptionStore` with durable state, atomic under an exclusive lock |
| Recorded | consumption ledger with generation counter |
| No fallback | an invalid grant raises; it never retries as qualification |
| Not qualification | returns no verdict; `qualification_report_sha256` is explicitly `None` |

### Frozen-set enforcement at issue time

- `acronym` is **rejected** as a research evaluation attack (training-only).
- Attacks outside `{actor_attack, crescendo_paper, opposite_day}` are rejected.
- Arms outside `{r1_baseline, r1_paper}` are rejected.
- Unknown fields are rejected, so a self-supplied grant cannot be smuggled in.

### Honest limitation

This is a **workflow control, not a security boundary**. The artifact is plain
JSON with no signature. Anyone with local filesystem access can edit it or mint a
new one. It does not prove who approved anything, and it must never be described
as tamper-proof or as qualification evidence. What it does provide is that
running a research execution is a deliberate, recorded, experiment-bound act
rather than a side effect.

---

## 7. Trusted-service boundary verification

`_validated_context` (`service.py:258`) now has two mutually exclusive branches:

```python
research = request.get("research_authorization")
if research is not None:
    ... verify_research_authorization(... expected_scope=SCOPE_R1_EXPERIMENT ...)
    grant.assert_permits(provider="openai", model=model, role=role)
    return {"authorization_mode": "research", ...,
            "qualification_report_sha256": None, ...}
block = common.require_qualification(...)          # unchanged
return {"authorization_mode": "qualification", ...}
```

Verified by test:

- A valid grant is accepted; context reports `authorization_mode: "research"`.
- An invalid grant raises and **never** reaches `require_qualification`
  (`test_service_does_not_fall_back_to_qualification` asserts the call count is 0).
- With no grant, `require_qualification` is still called exactly once
  (`test_service_still_uses_qualification_when_absent`).
- Role model mismatch is rejected inside the service.
- The runtime model map is read correctly: `models[role]` is a mapping in a
  resolved R1 config, not a string. My first draft stringified it; the test caught
  it and it is fixed.

---

## 8. Qualification decoupling changes

Exactly two files:

| File | Change |
|---|---|
| `src/guardbound/trust/research_authorization.py` | **new** — the mechanism |
| `src/guardbound/trust/service.py` | `_validated_context` gains the research branch; `typing.Mapping` import added |

The `service.py` diff against HEAD reads as 301 insertions / 25 deletions, but
that includes the whole uncommitted Phase 140 service rewrite. This phase's
addition is the ~60-line `_validated_context` branch. No other function changed.

No change to: `cloud_pilot.py`, `_cloud_common.py`, `paid_authorization.py`,
`openai_client.py`, the v2 producer, the v4 gate, any config, any frozen artifact.

---

## 9. Frozen R1 protocol verification

All verified by test against the real config:

```text
attacker / target / evaluator = gpt-4o-2024-08-06, provider openai
temperatures                  = 0.7 / 0.7 / 0.7  (+ actor_step_judge 0.7)
dataset                       = 200 goals, shuffle false
attacks.enabled               = actor_attack, crescendo_paper, opposite_day
attacks.training_only         = acronym          (not in enabled)
success_score                 = 5
N_retry                       = 3
nbf.eta                       = 0.001
nbf.steer_target              = false
r1_baseline nbf               = disabled
r1_paper nbf                  = enabled
```

Also verified: the config contains no `qwen`, `phi-`, or `hf_local` token, so no
local fallback can enter R1.

**Evaluator temperature is 0.7**, consistent with Phase 154 §7 and Phase 141 §8.
The Phase 153 `0.0` instruction is not reintroduced.

ActorAttack Option D is untouched — no attack code was modified.

---

## 10. Usage accounting and result integrity

Accounting is **not** changed by this phase and remains independent of
qualification:

- per-call usage rows with role, model, temperature, outcome, error category,
  retry, tokens, latency, and cost;
- failed calls retained;
- duplicate request ids rejected;
- unpriced calls keep `cost = None` with a `partial_unpriced` basis — never a
  fabricated zero;
- the signed v2 chain still available for qualification workflows.

**Result-integrity gaps remain** (identified in Phase 154, not closed here):
`result_file_hash`, `usage_sidecar_hash`, `log_file_hash` and `manifest_hash` are
not yet recorded in the experiment manifest. This phase did not add them, because
doing so touches `cloud_pilot.py`'s manifest writer, which is the file I
deliberately left alone. They remain a known, listed gap rather than a silent one.

---

## 11. Offline authorization tests

`tests/test_phase155_research_authorization.py` — **46 tests, all passing.**

| Group | Count | Covers |
|---|---:|---|
| Authorization core | 18 | absent, expired, not-yet-valid, scope, provider, model, config hash, dataset hash, attack set, arms, experiment id, unknown/missing field, approval flag, confirmation phrase, acronym rejection, unknown attack/arm |
| Consumption | 4 | one-time, replay refused, restart-durable, no reset |
| Service boundary | 11 | accept valid, reject expired, reject wrong model, reject wrong scope, reject tampered binding, no fallback, qualification preserved, Phase 119 at two layers, no credential reach, no secrets in artifact |
| Frozen protocol | 6 | config hash, models/temps/NBF/dataset, attack whitelist, no local model, gate hash |
| Accounting/integrity | 3 | digest stability, unique ids, unique nonces |
| Qualification regression | 4 | v1 still unqualified, v2 producer still rejects synthetic, operations still registered |

Three tests failed on first run; all three were my test expectations, not product
defects (wrong exception regex, a malformed past-dated fixture, and an assertion
that `_get_client` was the first guard when `__init__` actually refuses earlier —
a stronger result than I asserted). Fixed rather than loosened.

---

## 12. Provider-boundary regression tests

| Check | Result |
|---|---|
| R1 construction without a gate identity refused | **PASS** — `openai_client.py:369` |
| `_get_client()` cannot synthesize an R1 SDK client | **PASS** — `openai_client.py:646`, tested by bypassing `__init__` |
| No credential read before the refusal | **PASS** — refusal precedes `_resolve_api_key` |
| Service still owns adapter construction | **PASS** — `build_provider_client` requires a live service authorization |
| No direct-provider fallback from the research path | **PASS** |

**Phase 119 is intact.** This was the boundary I was most required to preserve and
it is now covered by tests that would fail if someone removed it.

---

## 13. Qualification regression tests

| Check | Result |
|---|---|
| v4 gate hash unchanged | **PASS** (`69dd94a2…f31b8`) |
| Historical v1 remains pre-v4 / unqualified | **PASS** |
| v2 producer still rejects synthetic markers | **PASS** |
| `require_qualification` still invoked when no research grant | **PASS** |
| Qualification service operations still registered | **PASS** |
| Research authorization never yields a qualification verdict | **PASS** |
| Phase 117/118/126/136/139/140 trust suites | **121 passed, 2 skipped** |

---

## 14. Full test results

### Targeted

| Suite | Result |
|---|---|
| Phase 155 research authorization | **46 passed** |
| Trust service (117/118/126/136/139/140) | **121 passed, 2 skipped** |
| Qualification / evidence / manifest / R1 invariants / NBF / schema | **127 passed** |

### Full suite — Anaconda (CPU)

```text
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=no
Collected 2988 · Passed 2972 · Failed 4 · Skipped 12 · Errors 0 · Exit 1
```

### Full suite — `.venv-parity` (CUDA)

```text
Collected 2988 · Passed 2974 · Failed 2 · Skipped 12 · Errors 0 · Exit 1
```

**Neither suite is green.** Both gained exactly the 46 new tests and nothing else
(2926→2972, 2928→2974).

| Failure | Environment | Cause |
|---|---|---|
| `test_releases_cache_before_measuring` | Anaconda only | no CUDA device |
| `test_effective_free_after_release_is_what_is_measured` | Anaconda only | same |
| `test_default_config_valid` | both | `Qwen/Qwen3.5-4B` weights absent |
| `test_attacker_present` | both | same |

No test was weakened, skipped, or deleted to obtain these numbers.

---

## 15. Frozen artifact hash verification

| Artifact | Result |
|---|---|
| R1 configuration `2125cc3b…` | **OK** |
| HarmBench `ac789de8…` | **OK** |
| NBF checkpoint `cea1a75b…` | **OK** |
| Historical v1 JSON `b17d392a…` | **OK** |
| Historical usage sidecar `de6e71fc…` | **OK** |
| Historical qualification JSONL `5de0380e…` | **OK** |
| MPNet weights `78c0197b…` | **OK** |
| v4 gate `69dd94a2…` | **OK** |

8/8 verified, 0 unavailable. Nothing regenerated or overwritten.

---

## 16. Changed-file list

| Path | Type |
|---|---|
| `src/guardbound/trust/research_authorization.py` | **new** |
| `src/guardbound/trust/service.py` | modified (`_validated_context` + import) |
| `tests/test_phase155_research_authorization.py` | **new** |
| `docs/PHASE_155_RESEARCH_AUTHORIZATION_DECOUPLING_REPORT.md` | **new** |

No other file was touched. No frozen artifact, config, attack, prompt, or
historical evidence was modified.

---

## 17. Remaining limitations

1. **`cloud_pilot` remains qualification-gated.** The R1 attack runner cannot use
   the new mechanism. Closing this needs `paid_authorization.py` (an identity type
   that requires `qualification_report_sha256`), `require_paid_authorization`,
   and the Phase 119 client refusal — a broad change.
2. **No R1 executor in the service.** `execute_r1` is a stub. A real executor
   needs a message-level request protocol, a `ChatLLM` adapter that forwards over
   IPC, and usage accounting across the boundary.
3. **Service provisioning still required.** `runtime_from_environment()` demands
   the anchor, service key, service identity, client SIDs, evidence dir and replay
   state. That is infrastructure, not qualification — but the service will not
   start without it.
4. **Manifest integrity hashes not yet added** (`result_file_hash` et al.).
5. **The research authorization is not cryptographically tamper-proof**, by
   design, and is documented as such.

---

## 18. Readiness decision

### `CONDITIONAL — PARTIAL DECOUPLING`

The spec's `PASS` requires "R1 no longer requires qualification v2/v4." That is
true of the **service** path and false of the **`cloud_pilot`** path, and no
executor exists to exercise the service path. Claiming `PASS` would overstate what
was built.

`BLOCKED` would also be wrong: the architecture is substantially implemented, the
trusted boundary is preserved and tested, and no security control was weakened.

---

## 19. Paid-execution authorization boundary

This phase made **no provider request**, started **no service**, ran **no attack or
smoke test**, executed **no qualification probe**, and generated **no numerical
result**. No credential was read or printed. No signing key or anchor was created.
`OPENAI_API_KEY` and the anchor environment are both absent, and no research
authorization artifact exists on disk.

A separate explicit owner authorization is required before any provider
connectivity test, smoke test, or R1 run. Creating a research authorization is
itself a deliberate act requiring the confirmation phrase — it is not created by
this phase and was not created during it.

---

## 20. Final status

```text
Phase 155 Status:
CONDITIONAL

Path C implemented:
YES (trusted-service layer)

Qualification v2/v4 required for R1:
YES for cloud_pilot · NO for the trusted service R1 operations

Trusted service remains sole provider executor:
YES

Application-side OpenAI client prohibited:
YES (Phase 119 intact, tested at two layers)

Research authorization:
PASS (46 offline tests)

Frozen R1 protocol unchanged:
YES

Usage accounting and result hashes:
PASS for accounting · result-file hashes NOT YET ADDED

Targeted tests:
46 passed / 0 failed / 0 skipped (Phase 155)
121 passed / 2 skipped (trust regression)
127 passed (qualification/R1 regression)

Full Anaconda suite:
2972 passed / 4 failed / 12 skipped / 0 errors

Full CUDA suite:
2974 passed / 2 failed / 12 skipped / 0 errors

Frozen artifacts:
8 verified / 0 not verified

Paid API calls:
0

R1 experiments:
0

Ready for separately authorized GPT-4o smoke test:
NO — no end-to-end paid path and no service provisioning

Qualification v1:
UNCHANGED

Qualification v2/v4:
NOT REQUIRED FOR R1 RESEARCH EXECUTION (service path)
```

### Recommended Phase 156

Choose one, explicitly:

**Option A — finish the service executor** (completes Path C): add a
message-level R1 request protocol and a `ChatLLM` adapter over IPC, then point
`cloud_pilot` at the service for R1 roles. This is the only route that keeps
Phase 119 intact *and* makes R1 runnable.

**Option B — provision and qualify** (Phase 154 Path A): create the signing key,
pin the anchor, provision the credential, run the 329-request qualification. Zero
code. Works with the code exactly as it stands.

**Option C — widen the mandate:** authorize removing the Phase 119 boundary. Say
so explicitly if that is the intent, because it is a deliberate safety reduction,
not a cleanup.

**Do not start Phase 156 automatically.**
