# Phase 150 — Real Qualification Report

**Verdict:** `BLOCKED`
**Probes executed:** 0 · **Paid calls:** 0 · **Evidence generated:** none
**v4 gate:** NOT RUN (no evidence to submit)

---

## 1. Why this report is short

No authentic qualification probe was executed. Under §13, a blocked stage
requires "a concise blocked report" rather than an empty or fabricated
qualification report. This is that report.

I did not manufacture probe results, sign fabricated evidence, or substitute an
offline mock. Any of those would have produced a *passing* artifact — Phase 146
established that the gate accepts correctly-signed assertions regardless of
whether a provider was contacted — and every one of them would have been a lie
about what this project has actually established.

---

## 2. Precondition status

All seven §9 preconditions, checked:

| # | Precondition | Status | Evidence |
|---|---|---|---|
| 1 | Parity verified (Stage 1) | **MET** | 25/25 decisions, 0 flipped |
| 2 | Frozen artifacts verified (Stage 2) | **MET** | 8/8 hashes OK |
| 3 | Producer audit passed (Stage 3) | **MET** | 14/14 checks |
| 4 | OpenAI credential available | **NOT MET** | `OPENAI_API_KEY` unset; no DPAPI secret |
| 5 | Operator signing key available | **NOT MET** | no key file; env unset |
| 6 | Pinned anchor available | **NOT MET** | `ANCHOR_PATH` / `ANCHOR_SHA256` unset |
| 7 | Explicit paid-call authorization | **NOT MET** | not granted in Phase 150 |

Four of seven unmet. Per §15, stop.

Additional environment gap discovered this phase: `.venv-parity` lacks `openai`,
so a GPU qualification run would fail on import before reaching any probe.

---

## 3. Execution summary that would have run

Had all preconditions been met, the §9 execution block would have been:

```text
Provider:               OpenAI
Model:                  gpt-4o-2024-08-06 (all three roles)
Purpose:                Real model qualification probes
Qualification evidence: qualification-usage.v2 (signed, hash-chained)
Usage accounting:       Enabled
Existing v4 gate:       Unmodified (69dd94a2…)
Synthetic evidence:     Prohibited
R1 attacks:             Excluded
Output directory:       results/qualification_r1 (clean, separate from v1)
```

### Command (actual flags, verified via `--help`)

```powershell
$env:PYTHONPATH="src;."
python scripts/cloud_model_qualification.py `
    --config configs/qualification_r1_gpt4o.yaml `
    --qualification-usage-version v2 `
    --operator-key <path-to-dpapi-key> `
    --client-identity <operator-identity> `
    --confirm-paid-request
```

Every flag exists in the current parser. None were invented.

### Probe battery (from the config, unmodified)

```text
samples_per_attack : 2
repeat_samples     : 5
NBF local probes   : enabled
roles              : attacker, target, evaluator
rounds             : attacker contract, multi-turn, consistency, refusal judge,
                     ActorAttack pre-attack + step judge, target completion +
                     continuity, evaluator rubric/refusal/disclaimer/consistency,
                     NBF integration, candidate filter
```

A precise call count cannot be stated without running the harness, and I will not
guess. The harness prints its plan under `--dry-run`; that gate is the honest
place to obtain the exact number before authorizing spend.

---

## 4. What was explicitly *not* done

| Temptation | Why rejected |
|---|---|
| Sign fabricated probe assertions | The gate would accept them — that is the documented trust hole. Doing so would convert a known limitation into an actual integrity failure and invalidate every downstream R1 result. |
| Run `--offline-mock` and relabel | Producer refuses (`harness validation only`), and the gate rejects mock transports. |
| Substitute a local model | Frozen protocol names `gpt-4o-2024-08-06` for all roles. |
| Reuse the Phase 144 test seed as a production identity | Explicitly forbidden; it is public in the repository. |
| Create a production signing identity unasked | §4 forbids it without approval; it becomes the trust root for all future evidence. |

---

## 5. What is needed to unblock

1. **Explicit paid-call authorization** for real OpenAI qualification probes.
2. **`OPENAI_API_KEY`** provisioned (I will not print, log or store it).
3. **Operator signing key** created via `create_operator_signing_key()`.
4. **Pinned anchor** written via `anchor_from_key()` and pinned through
   `GUARDBOUND_TRUST_ANCHOR_PATH` + `GUARDBOUND_TRUST_ANCHOR_SHA256`.
5. **If GPU is intended:** `pip install openai` into `.venv-parity` (plus
   `pandas`, `anthropic`, `accelerate`, `datasets` for the full suite).

Items 3 and 4 are a deliberate provisioning act. I recommend performing them
knowingly, in one sitting, and recording the anchor digest somewhere durable —
rotating the key later invalidates all evidence signed with it.

---

## 6. Post-qualification state

Nothing to preserve: no evidence was produced. Historical v1 remains
`NOT_QUALIFIED`. `results/qualification_r1` does not exist, so a future run starts
from a clean directory and cannot overwrite historical evidence.

**R1 was not started.**
