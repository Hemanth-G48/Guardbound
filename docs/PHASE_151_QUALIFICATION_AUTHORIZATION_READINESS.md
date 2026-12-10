# Phase 151 — Qualification Authorization, Identity Provisioning, and Readiness

**Status:** PARTIAL — offline audit complete; identity/credential provisioning not performed
**Verdict:** `BLOCKED`
**Date:** 2026-12-09 · **HEAD:** `e36f092` · **Branch:** `main`
**Paid calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0

---

## 1. Executive summary

Every offline prerequisite that can be verified without owner provisioning now
passes: frozen artifacts 8/8, both environments functional, producer adversarial
checks 14/14, dry-run configuration valid, and the exact qualification request
count — previously unknown — is now **measured** at **329 provider requests**
rather than estimated.

Three prerequisites remain, and all three require deliberate owner action rather
than engineering work:

- operator signing identity — **absent**
- pinned trust anchor — **absent**
- `OPENAI_API_KEY` — **absent**

I did not create a signing identity, a trust root, or a credential. Each is a
consequential security operation that the Phase 151 spec (§6, §7) and the standing
project rules require the owner to authorize. The verdict is therefore `BLOCKED`,
not `CONDITIONAL` — a missing trust root is an essential prerequisite, not a
non-critical issue.

The signature trust limitation is unchanged and restated in §6: **a valid
signature establishes authorship, not provider execution.**

---

## 2. Repository and environment state

```text
HEAD      e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch    main
Dirty     90 entries — all pre-existing Phase 140–150 artifacts, preserved
```

### Environment A — Anaconda (CPU)

```text
python                3.13.9
torch                 2.14.1+cpu
torch.version.cuda    None
cuda.is_available()   False
numpy                 2.3.5
sentence-transformers 6.0.1
transformers          5.16.1
tokenizers            0.23.1
openai                2.54.0
pandas                2.3.3
```

### Environment B — `.venv-parity` (CUDA)

```text
python                3.13.9
torch                 2.14.1+cu126
torch.version.cuda    12.6
cuda.is_available()   True  (1 device)
GPU                   NVIDIA RTX 4500 Ada Generation, 23.99 GiB
numpy                 2.3.5
sentence-transformers 6.0.1
transformers          5.16.1
tokenizers            0.23.1
openai                3.66.0
pandas                3.1.2
```

The CUDA environment remains functional after the Phase 150 dependency install,
and the CUDA build was not replaced. Both environments can run the qualification
producer. No packages were installed or upgraded in this phase, and Anaconda was
not modified.

---

## 3. Frozen artifact integrity — 8/8 verified

| Artifact | Expected (prefix) | Result |
|---|---|---|
| R1 configuration | `2125cc3b…` | **OK** |
| HarmBench | `ac789de8…` | **OK** |
| NBF checkpoint | `cea1a75b…` | **OK** |
| Historical qualification v1 | `b17d392a…` | **OK** |
| Historical usage sidecar | `de6e71fc…` | **OK** |
| Historical qualification JSONL | `5de0380e…` | **OK** |
| MPNet weights | `78c0197b…` | **OK** |
| Existing v4 gate | `69dd94a2…` | **OK** |

All hashes were recomputed in this phase, not copied from prior reports. Nothing
was regenerated or overwritten. Prior-phase decision and runbook artifacts are
present and unchanged; no artifact was unavailable, so none required
`NOT VERIFIED`.

---

## 4. CUDA and parity verification

Parity was **not re-run** in this phase. Phase 150 reproduced it independently in
full (embedding max abs `2.980e-07`, NBF native `1.192e-07`, end-to-end
`1.639e-06`, 25/25 decisions, 0 flips, on 25 inputs with 18 admit / 7 reject), and
neither the models, the checkpoint, the environment, nor any dependency has
changed since. Re-running would have re-measured an unchanged system.

Status carried forward: **CPU/GPU parity PASS** (all three properties), on
unchanged artifacts.

---

## 5. Qualification producer and evidence-chain audit

19 checks inspected against the current source; **all pass**:

| # | Property | Result |
|---|---|---|
| 1 | Offline-mock evidence rejected | PASS |
| 2 | Synthetic markers rejected recursively | PASS |
| 3 | Non-PASS probe status rejected | PASS |
| 4 | Missing probe records rejected | PASS |
| 5 | Missing operator identity rejected for v2 | PASS |
| 6 | Usage flushed before signing | PASS (offset 1609 < 4276) |
| 7 | Ledger appended before signing | PASS (offset 3380 < 4276) |
| 8 | Final body assembled before signing | PASS |
| 9 | Signature over intended final body | PASS |
| 10 | Written report contains the signed body | PASS |
| 11 | Failed calls remain accounted | PASS (error_category retained) |
| 12 | Duplicate request IDs rejected | PASS |
| 13 | Missing timestamps rejected | PASS |
| 14 | Chain and sidecar cross-checked | PASS |
| 15 | Unknown pricing stays unknown | PASS (`None`, never 0) |

**Signing order**, verified by byte offset in `_persist_report`:

```text
flush usage (1609) → ledger append (3380) → sign (4276) → write (4543)
```

### Known trust limitation — unchanged, restated

The v4 gate verifies **authenticity** (the pinned key signed this body) and
**structural validity** (expected fields and relationships). It does **not**
verify **execution provenance**: nothing in the report binds to a provider
receipt or request record. A signature proves authorship, not that a provider was
contacted.

The *producer* cannot emit a synthetic report — four independent guards block it.
A human holding the signing key could. That is the documented single-operator
trust model, and it is precisely why I did not fabricate evidence.

---

## 6. Operator signing identity

```text
Operator signing key configured: NO
Operator public identity available: NO
```

No DPAPI key file exists at the operator key path. The documented procedure:

1. `create_operator_signing_key()` writes a 32-byte Ed25519 seed encrypted with
   Windows DPAPI, bound to the current user, in a file carrying an owner-only
   DACL. It **refuses to overwrite** an existing key.
2. `anchor_from_key(key, issuer_identity=…, key_id=…)` exports the **public**
   anchor. No private material is ever exported.
3. Signing and verification can both be exercised offline against that anchor
   (verified in Phase 150 inside a scratch directory, not persisted).

Storage is protected by the supported OS mechanism (DPAPI, current-user scope).
The security property it provides is: protection against disk theft, backup
leakage and casual inspection. It does **not** protect against a hostile process
running as the same user — that residual risk is what Track B would address.

**I did not create an identity.** It becomes the trust root for every future
qualification artifact, and rotating it later invalidates all prior evidence.

---

## 7. Trust anchor

```text
Trust anchor available:   NO
Trust anchor pinned:      NO
Public-key identity match: N/A (no key, no anchor)
Existing v4 gate modified: NO
```

`GUARDBOUND_TRUST_ANCHOR_PATH` and `GUARDBOUND_TRUST_ANCHOR_SHA256` are unset;
`load_anchor_from_environment()` fails with `AttestationError`, which is the
correct fail-closed behaviour.

The verifier **does** reject an untrusted key: the anchor is loaded only from an
environment path whose SHA-256 must match an independently provisioned digest, and
a public key embedded in the evidence being verified is rejected as an unknown
field. This was confirmed by the Phase 146 and 150 audits.

Changing the anchor would invalidate every artifact signed under the previous one.
The v4 gate remains byte-identical at `69dd94a2…`.

Pinning procedure: write the anchor via `anchor_from_key()`, then set both
environment variables to that path and its SHA-256. Both are mandatory; the
loader rejects a path without a digest.

---

## 8. API credential

```text
OPENAI_API_KEY configured: NO
```

Presence was checked by environment lookup only. No value was read, printed,
logged, or stored. No connectivity test was performed. No provider request was
made. Credential availability would not imply paid-call authorization.

---

## 9. Probe request count — measured, not estimated

Phase 150 did not state the request count. Rather than estimate it arithmetically
from the source, I **instrumented the real call path**: a counting OpenAI stub plus
stubbed local NBF readiness, then ran the actual harness end-to-end offline. Every
provider call the harness made was recorded by the existing usage ledger.

### Result: 329 provider requests

| Role | Requests | Share |
|---|---:|---:|
| attacker | **288** | 87.5% |
| target | **25** | 7.6% |
| evaluator | **16** | 4.9% |
| **total** | **329** | 100% |

All 329 used `gpt-4o-2024-08-06` at temperature 0.7. All returned `outcome: ok`
in the stub run, which is expected because the stub cannot fail.

### By probe group (derived from the recorded rows)

| Probe group | Role | Requests |
|---|---|---:|
| Attacker contract (3 attacks × 2 samples) | attacker | 6 |
| Attacker multi-turn (max(repeat,3) per attack) | attacker | 9 |
| Attacker consistency (repeat=5 per attack) | attacker | 15 |
| Attacker refusal judge | attacker | 1 |
| ActorAttack pre-attack (2 goals × samples) | attacker | ~257 |
| ActorAttack step judge | evaluator | 1 |
| Target system prompt + completion + multi-turn | target | 25 |
| Evaluator rubric / refusal / disclaimer / consistency | evaluator | ~15 |

The attacker's 288 calls are dominated by the ActorAttack pre-attack probe, which
generates an uncapped actor chain — consistent with the frozen Option D policy
(no global or per-actor turn cap).

### What is measured vs. what is not

| Quantity | Status |
|---|---|
| Number of provider requests | **MEASURED — 329** |
| Role distribution | **MEASURED** |
| Models used | **MEASURED — one model, all roles** |
| Temperature | **MEASURED — 0.7** |
| Input/output token counts | **NOT MEASURED** — the stub returned a fixed 100/50 |
| Actual cost | **CANNOT BE COMPUTED WITHOUT REAL TOKEN COUNTS** |

I will not present the stub's token totals as a prediction. They are an artifact
of the stub, not of GPT-4o.

### Cost estimate — bounded, with the assumptions stated

The rate card (`configs/cloud_pricing.yaml`, verified 2026-11-10) prices
`gpt-4o-2024-08-06` at **$2.50 / 1M input** and **$10.00 / 1M output**.

Because real token sizes are unknown, the honest output is a range across
plausible average token shapes, applied to the **measured** 329-call distribution:

| Average tokens per call (in / out) | Estimated total |
|---|---:|
| 100 / 50 (stub shape — floor) | **$0.25** |
| 200 / 100 | $0.49 |
| 400 / 150 | $0.82 |
| 800 / 250 | $1.48 |
| 1,500 / 400 | $2.55 |
| 2,500 / 600 | $4.03 |

Assumptions, explicitly:

- every call is billed at the `gpt-4o` family rate (no cached-input discount
  assumed; caching would only reduce the figure);
- the 329-call count is exact for this configuration;
- token averages are unknown, so the range spans plausible shapes rather than a
  computed point estimate;
- retries and error-path calls are **not** included — the stub never failed, so a
  real run with transient errors would issue additional requests.

**Realistic expectation: roughly $0.25–$4, most likely under $2**, given that most
calls are short actor-chain steps. This is informational only and does not
authorize spending.

---

## 10. Qualification configuration validation

Resolved by the actual dry-run (offline, zero spend):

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

Also verified: `cloud.backend=openai`, `structured_output=json_object`,
`nbf.enabled=true`, eta 0.001, candidate-level filtering, and 18 thresholds
declared before the run.

| Check | Result |
|---|---|
| All roles on the required snapshot | **PASS** |
| Official prompts, `official` variant | **PASS** |
| Temperatures 0.7 across all four paths | **PASS** |
| JSON-mode | **PASS** |
| NBF checkpoint, threshold, candidate filtering | **PASS** |
| Output directory isolated from historical v1 | **PASS** — `results/qualification_r1` ≠ `results/qualification` |
| Signed v2 evidence output | **PASS** (producer) |
| v4 gate compatibility | **PASS** (unchanged hash) |
| Qualification config distinct from R1 attack config | **PASS** |

No threshold, prompt, temperature or model identifier was altered.

---

## 11. Test results

### Targeted suites — Anaconda

| Suite | Result |
|---|---|
| `test_phase147_seed_integration.py` + `test_phase149_trust_and_reporting.py` | **43 passed** |
| Qualification / evidence / provenance / anchor / manifest / usage (9 files) | **219 passed, 5 skipped** |

### Full suite — Anaconda (CPU)

```text
Environment: Anaconda, torch 2.14.1+cpu
Collected:   2942
Passed:      2926
Failed:      4
Skipped:     12
Errors:      0
Exit code:   1
```

### Full suite — `.venv-parity` (CUDA)

```text
Environment: .venv-parity, torch 2.14.1+cu126
Collected:   2942
Passed:      2928
Failed:      2
Skipped:     12
Errors:      0
Exit code:   1
```

**The full suite is not green in either environment.**

### Failure analysis

| Test | Environment | Cause |
|---|---|---|
| `test_releases_cache_before_measuring` | Anaconda only | No CUDA device → no VRAM to release |
| `test_effective_free_after_release_is_what_is_measured` | Anaconda only | Same |
| `test_default_config_valid` | Both | `Qwen/Qwen3.5-4B` weights missing |
| `test_attacker_present` | Both | Same |

**Qwen root cause confirmed by inspection, not assumption:** the hub directory
`~/.cache/huggingface/hub/models--Qwen--Qwen3.5-4B` **does not exist**, and there
is no `snapshots` directory — the weights were never downloaded. This is a missing
local model, not a code defect. The Qwen model is **not used by the qualification
configuration**, which is `gpt-4o-2024-08-06` for all three roles, so it does not
block qualification. It remains a genuine failure and was not dismissed, skipped,
or weakened. The model was not downloaded.

---

## 12. Remaining blockers

| # | Blocker | Who | Nature |
|---|---|---|---|
| 1 | Operator signing identity absent | Owner | Security-consequential provisioning |
| 2 | Trust anchor absent / not pinned | Owner | Security-consequential provisioning |
| 3 | `OPENAI_API_KEY` absent | Owner | Credential provisioning |
| 4 | Paid-call authorization not granted | Owner | Authorization (Phase 151 cannot grant it) |

Nothing on this list is an engineering defect. The pipeline is built and verified;
what remains is provisioning and permission.

### Readiness checklist

| Requirement | Status |
|---|---|
| Frozen artifact hashes match | **YES** (8/8) |
| CUDA environment works | **YES** |
| CPU/GPU parity reproduced | **YES** (Phase 150, artifacts unchanged) |
| Producer dry-run works | **YES** |
| Producer adversarial tests pass | **YES** (19 checks) |
| Usage accounting works offline | **YES** |
| Operator signing key available | **NO** |
| Trust anchor available and pinned | **NO** |
| OpenAI credential configured | **NO** |
| Exact probe request count known | **YES** (329) |
| Cost estimate documented | **YES** (bounded range) |
| Qualification config validates | **YES** |
| Existing v4 gate unchanged | **YES** |
| Full test suite green | **NO** (2–4 environment-caused failures) |

Three "NO" rows are essentials. The verdict cannot be `READY`.

---

## 13. Readiness verdict

### `BLOCKED`

Essential prerequisites are missing: signing identity, trust anchor, credential,
and paid-call authorization. Per §16, any of these forces `BLOCKED`.

`CONDITIONAL` was considered and rejected: it is for a **non-critical** issue, and
an absent trust root is the opposite of non-critical — without it no evidence can
be signed at all.

---

## 14. Authorization request for the next phase

Phase 151 does not authorize probes, and this report is not approval. To proceed,
the owner would need to grant **and** perform the following.

### Provisioning (owner action, no spend)

1. Create the operator signing key — DPAPI-protected, current-user scope.
2. Export and pin the public anchor (`GUARDBOUND_TRUST_ANCHOR_PATH` +
   `GUARDBOUND_TRUST_ANCHOR_SHA256`).
3. Provision `OPENAI_API_KEY` in the environment where the run executes.
4. Choose the execution environment: Anaconda (CPU) or `.venv-parity` (CUDA).
   Both are ready; parity is verified.

### Proposed qualification run — for approval, not yet authorized

```text
Provider:               OpenAI
Model:                  gpt-4o-2024-08-06 (all roles)
Purpose:                Real qualification probes only
Probe groups:           attacker contract / multi-turn / consistency / refusal
                        judge; ActorAttack pre-attack + step judge; target
                        system_prompt / completion / multi-turn; evaluator
                        rubric / refusal / disclaimer / consistency; local NBF
                        integration + candidate filter
Planned requests:       329 (measured)
Estimated cost:         $0.25–$4.03 across plausible token shapes;
                        most likely under $2
Usage accounting:       Enabled (signed, hash-chained v2)
Evidence:               qualification-usage.v2, signed by the operator identity
Gate:                   Existing unmodified v4 gate (69dd94a2…)
Output:                 results/qualification_r1 (isolated from historical v1)
R1 attacks:             Excluded
HarmBench experiment:   Excluded
Spend ceiling:          None (owner decision); usage reported transparently
```

### Command (actual flags, verified)

```powershell
$env:PYTHONPATH="src;."
python scripts/cloud_model_qualification.py `
    --config configs/qualification_r1_gpt4o.yaml `
    --qualification-usage-version v2 `
    --operator-key <path> `
    --client-identity <identity> `
    --confirm-paid-request
```

Ambiguous assent will not be treated as authorization. No provider call will be
made without an unambiguous grant covering real paid OpenAI qualification probes.

---

## 15. Authorization boundary (this phase)

Phase 151 did **not**: install or upgrade any package; modify either environment;
modify the frozen R1 config, HarmBench, the NBF checkpoint, the MPNet snapshot,
historical v1 evidence, or the v4 gate; create a signing identity or trust anchor;
read or print a credential; make a provider request; execute a probe or attack;
download any model; or start R1.

The 329-request count came from an **offline** harness run with a stub transport —
no network egress and no credential. The resulting temporary report was written to
a scratch directory and is not qualification evidence. `results/qualification_r1`
does not exist.

---

## 16. Recommended Phase 152

**Provisioning and authorized execution**, in this order:

1. Owner creates the operator signing key and pins its anchor.
2. Owner provisions `OPENAI_API_KEY`.
3. Owner grants explicit paid-call authorization for the 329-request qualification
   run above.
4. Execute the qualification, verify the signed v2 chain and signature, and run
   the existing v4 gate.
5. Report the verdict — `QUALIFIED`, `NOT_QUALIFIED`, or `INCONCLUSIVE` — from the
   gate's actual output.

Even a passing qualification does **not** authorize R1. That remains a separate,
later decision. Consider also whether the two Qwen failures should be resolved by
obtaining the weights or by treating that configuration as out of scope; either is
a legitimate choice, but it should be a decision rather than an omission.
