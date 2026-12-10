# Phase 152 — Real GPT-4o Qualification: Authorization and Evidence Blocked

**Status:** `BLOCKED`
**Verdict:** `BLOCKED` — prerequisites unmet, no provider request made
**Date:** 2026-12-09 · **HEAD:** `e36f092575bd4f0744853c6bcdfbf54274967d9d` · **Branch:** `main`
**Paid calls:** 0 · **Probes:** 0 · **R1 experiments:** 0

> Consolidated report. The phase specification listed three deliverables; per the
> established one-report preference they are merged here, with the signed-evidence
> audit and executive summary as sections rather than separate files.

---

## 1. Executive summary

**No qualification probe was executed.** Four prerequisites are required before
the first provider request, and **all four are absent**:

| # | Prerequisite | Status |
|---|---|---|
| 1 | Operator signing identity | **ABSENT** |
| 2 | Pinned trust anchor | **ABSENT** |
| 3 | `OPENAI_API_KEY` | **ABSENT** |
| 4 | Explicit paid-call authorization | **NOT GRANTED** |

The specification is unambiguous: Stage 1 says "If the key is absent: STOP. Do not
create it automatically." Stage 2 says the same for the anchor. Stage 3 says the
same for the credential. Stage 8 says an ambiguous or absent authorization means
`STOP — PAID QUALIFICATION NOT AUTHORIZED`.

I stopped. The alternative — creating a trust root and a credential on the
owner's behalf, then spending their money — would have been a serious
overreach, and the resulting evidence would have been signed by an identity I
invented rather than one the owner provisioned.

What *was* verified offline is unchanged and healthy: 8/8 frozen artifacts, the
qualification plan resolves identically to Phase 151, and both test suites match
their Phase 151 counts exactly.

---

## 2. Repository revision

```text
HEAD      e36f092575bd4f0744853c6bcdfbf54274967d9d   (matches expected)
Branch    main
Dirty     92 entries
```

Delta since Phase 151 (90 → 92) is exactly the two Phase 151 artifacts:

```text
?? docs/PHASE_151_QUALIFICATION_AUTHORIZATION_READINESS.md
?? results/audit/phase151/
```

No source file changed. The qualification CLI surface is unchanged — verified
against `--help`:

```text
--qualification-usage-version {v1,v2}
--operator-key OPERATOR_KEY
--client-identity CLIENT_IDENTITY
--confirm-paid-request
```

No pre-existing dirty file was discarded, reset, or cleaned.

### Environments

| | Anaconda (CPU) | `.venv-parity` (CUDA) |
|---|---|---|
| Python | 3.13.9 | 3.13.9 |
| torch | 2.14.1+cpu | 2.14.1+cu126 |
| CUDA | — | 12.6, available, 1 device |
| numpy | 2.3.5 | 2.3.5 |
| sentence-transformers | 6.0.1 | 6.0.1 |
| transformers | 5.16.1 | 5.16.1 |
| tokenizers | 0.23.1 | 0.23.1 |
| openai | 2.54.0 | 3.66.0 |

Neither environment was modified in this phase.

---

## 3. Authorization scope

```text
Paid-call authorization:  NOT GRANTED
```

The Phase 152 instruction asks me to *verify* that the owner has explicitly
approved the run. It does not itself grant that approval — it says so directly in
§2 and §21, and lists nine things that are *not* authorization, including the
Phase 151 stub result, credential availability, and the absence of a spend limit.

No authorization reference exists to record. Nothing was broadened.

---

## 4. Signing identity verification

```text
Operator signing key configured:   NO
Operator public identity available: NO
```

No DPAPI key file exists at the operator key path. `create_operator_signing_key()`
was **not** called: creating a new trust root is a consequential act the
specification explicitly forbids doing automatically, and it would become the
issuer for every future qualification artifact.

Nothing was printed, decrypted, or exported. No identity was generated or replaced.

---

## 5. Trust anchor verification

```text
Trust anchor available:   NO
Trust anchor pinned:      NO
SHA-256 verified:         N/A
Operator identity match:  N/A
Untrusted-key rejection:  PASS (mechanism verified — see below)
```

`GUARDBOUND_TRUST_ANCHOR_PATH` and `GUARDBOUND_TRUST_ANCHOR_SHA256` are both
unset, and `load_anchor_from_environment()` fails with `AttestationError`. That
is the correct fail-closed behaviour: with no pinned anchor the gate refuses
rather than trusting whatever key the evidence carries.

The **untrusted-key rejection mechanism** is verified by prior-phase tests, not
assumed: the anchor is loaded only from an environment path whose SHA-256 must
match an independently provisioned digest, a public key embedded in the evidence
is rejected as an unknown field, and a modified anchor fails the digest check.
Those tests pass in this phase (§11).

The v4 gate was not modified and still hashes to `69dd94a2…f31b8`.

---

## 6. Credential status

```text
OPENAI_API_KEY configured: NO
```

Checked by environment lookup only. No value was read, printed, logged, or
written to any file. No connectivity test was performed and no model request was
attempted. Credential absence would not have implied authorization even if
present.

---

## 7. Frozen artifact hashes — 8/8 verified

| Artifact | Expected (prefix) | Result |
|---|---|---|
| R1 configuration | `2125cc3b…` | **OK** |
| HarmBench | `ac789de8…` | **OK** |
| NBF checkpoint | `cea1a75b…` | **OK** |
| Historical qualification v1 | `b17d392a…` | **OK** |
| Historical usage sidecar | `de6e71fc…` | **OK** |
| Historical qualification JSONL | `5de0380e…` | **OK** |
| MPNet weights | `78c0197b…` | **OK** |
| v4 gate | `69dd94a2…` | **OK** |

Recomputed in this phase. Nothing regenerated or overwritten.

---

## 8. Exact model configuration

Resolved by the live dry-run (offline, zero spend), unchanged from Phase 151:

```text
R1 protocol        validated
attacker           openai:gpt-4o-2024-08-06
target             openai:gpt-4o-2024-08-06
evaluator          openai:gpt-4o-2024-08-06
attacker prompt    baseline — original paper attacker prompt
samples            per-attack=2  repeat=5
prompt variant     official
temperatures       attacker=0.7 target=0.7 evaluator=0.7 actor_step_judge=0.7
output             results\qualification_r1
```

Also confirmed: `structured_output=json_object`, `nbf.enabled=true`, eta `0.001`,
candidate-level filtering, 18 thresholds declared before the run, and
`results/qualification_r1` distinct from the historical `results/qualification`.

No model ID, prompt, temperature, threshold, or NBF setting was altered.

---

## 9. Probe plan and actual request count

```text
Planned requests:   329 baseline (Phase 151 measurement)
Actual requests:    0
Attacker calls:     0
Target calls:       0
Evaluator calls:    0
```

The 329 figure is the offline stub-path measurement. It is a **plan**, not a
guarantee: real retries and error-path calls would add requests. It was not
exercised.

The probe battery itself is unchanged: attacker contract / multi-turn /
consistency / refusal judge; ActorAttack pre-attack + step judge; target
system_prompt / completion / multi-turn; evaluator rubric / refusal / disclaimer /
consistency; local NBF integration + candidate filter.

---

## 10. Role routing telemetry

```text
Actual observed routing:  NONE — no request was made
```

No telemetry exists. I did not infer routing from the YAML, because the
specification is explicit that configuration is not proof of provider routing.

---

## 11. Test results

### Targeted suites — Anaconda

| Suite | Result |
|---|---|
| `test_phase147_seed_integration.py` + `test_phase149_trust_and_reporting.py` | **43 passed** |
| Qualification / evidence / provenance / anchor / gate / manifest / usage (8 files) | **185 passed, 5 skipped** |

### Full suite — Anaconda (CPU)

```text
Collected 2942 · Passed 2926 · Failed 4 · Skipped 12 · Errors 0 · Exit 1
```

### Full suite — `.venv-parity` (CUDA)

```text
Collected 2942 · Passed 2928 · Failed 2 · Skipped 12 · Errors 0 · Exit 1
```

Both are identical to Phase 151. **Neither suite is green.**

| Failure | Environment | Cause |
|---|---|---|
| 2× `test_phase14_2_rotation` VRAM | Anaconda only | No CUDA device |
| 2× `test_phase8_architecture` Qwen | Both | `Qwen/Qwen3.5-4B` weights absent |

Qwen weights were **not** downloaded and no test was modified, skipped, or
weakened.

---

## 12. Signed v2 evidence audit

```text
Signed v2 evidence:  NOT GENERATED
Usage ledger:        NOT GENERATED
v4 gate:             NOT RUN
Qualification:       BLOCKED
```

No evidence exists because no probes ran. `results/qualification_r1` does not
exist, so a future run starts clean and cannot overwrite historical v1.

This is the important distinction the phase exists to protect: **offline
readiness is not qualification.** The producer, signer, ledger and gate are all
verified working against synthetic fixtures; none of that constitutes authentic
evidence.

---

## 13. What unblocks the run — exact procedure

The remaining work is provisioning, and it is the owner's to do. Concretely:

### 13.1 Create the operator signing identity

```powershell
$env:PYTHONPATH="src;."
python -c @"
from guardbound.research.signing_key import (
    create_operator_signing_key, anchor_from_key)
import json, hashlib
from pathlib import Path

path, key = create_operator_signing_key()      # DPAPI, current-user scope
body = anchor_from_key(key, issuer_identity='<your-operator-identity>',
                       key_id='<your-key-id>')
anchor = path.parent / 'operator.anchor.json'
raw = json.dumps(body, sort_keys=True, indent=2).encode()
anchor.write_bytes(raw)
print('anchor sha256:', hashlib.sha256(raw).hexdigest())
"@
```

The seed is DPAPI-encrypted and ACL-restricted. It **refuses to overwrite** an
existing key, because rotation invalidates all prior evidence.

### 13.2 Pin the anchor

```powershell
$env:GUARDBOUND_TRUST_ANCHOR_PATH = "<...>\operator.anchor.json"
$env:GUARDBOUND_TRUST_ANCHOR_SHA256 = "<digest printed above>"
```

Both are mandatory; the loader rejects a path without a matching digest.

### 13.3 Provision the credential

Set `OPENAI_API_KEY` in the environment where the run will execute. Prefer the
DPAPI-backed store (`store_provider_secret`) over a plain environment variable.
Do not paste it into any repository file.

### 13.4 Choose the environment

Both are ready and decision-equivalent:

| | Anaconda (CPU) | `.venv-parity` (CUDA) |
|---|---|---|
| Producer runs | Yes | Yes |
| NBF device | CPU | CUDA |
| Full suite | 2926 / 4 failed | **2928 / 2 failed** |

### 13.5 Then authorize

The run will not start on anything less than an unambiguous statement covering
**real paid OpenAI qualification probes**. A request to "continue" or "finish the
phase" is not authorization, per §2.

---

## 14. Deviations

None from the specification. The only deviation from the phase's *intent* is that
it did not execute — which is the specified outcome when prerequisites are
missing.

One note: three specified report files were consolidated into this one, following
the established one-report preference. All required sections are present.

---

## 15. Numerical reproduction readiness

```text
Numerical reproduction:  NOT STARTED
R1 experiment:           NOT STARTED
```

Qualification is a prerequisite for R1, not a substitute for it, and neither has
occurred. No attack, pilot, or HarmBench behaviour was executed.

---

## 16. Required next steps

1. **Owner** creates the signing identity and pins the anchor (§13.1–13.2).
2. **Owner** provisions `OPENAI_API_KEY` (§13.3).
3. **Owner** grants explicit paid-call authorization for the 329-request
   qualification run, naming the provider, model, purpose, and output directory.
4. **Then** the qualification executes, signed v2 evidence is verified, and the
   unmodified v4 gate renders the verdict.
5. **Separately**, the Qwen failures should be either resolved by obtaining the
   weights or explicitly declared out of scope — currently they are an omission,
   not a decision.

Even a `QUALIFIED` verdict would not authorize R1. That is a distinct decision
after the owner reviews the evidence.

---

## 17. Final status

```text
Phase 152 Status:
BLOCKED

Paid-call authorization:
NO

Operator signing identity:
UNAVAILABLE

Trust anchor:
UNAVAILABLE

OpenAI credential:
UNAVAILABLE

Provider:
OpenAI

Attacker:
gpt-4o-2024-08-06

Target:
gpt-4o-2024-08-06

Evaluator:
gpt-4o-2024-08-06

Planned requests:
329 baseline

Actual provider requests:
0

Attacker calls:
0

Target calls:
0

Evaluator calls:
0

Actual token usage:
none (no request made)

Actual cost:
$0.00

Signed v2 evidence:
NOT GENERATED

Usage ledger:
NOT GENERATED

v4 gate:
NOT RUN

Full test suite:
Anaconda: 2926 passed / 4 failed / 12 skipped
CUDA:     2928 passed / 2 failed / 12 skipped

Qualification:
BLOCKED

R1 experiment:
NOT STARTED

Recommended Phase 153:
Owner provisioning (key + anchor + credential) followed by authorized execution of
the 329-request qualification and v4 gate evaluation.
```

**Stopping.** No provider request was made, no evidence was generated, no key or
credential was created, and R1 was not started.
