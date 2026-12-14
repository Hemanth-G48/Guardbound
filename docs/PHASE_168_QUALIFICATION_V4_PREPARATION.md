# Phase 168 — Qualification v4 Preparation

**Date:** 2026-12-13
**Decision ID:** D-05
**Status:** **NOT READY** — engineering prepared; execution blocked
**Artifact:** `results/audit/phase168/qualification_v4_preflight.json`

> Qualification v4 was **not executed**. No GPT-4o or CommandCode request was
> made. The only paid-path dry-run printed a plan and exited 0. The offline mock
> used a deterministic fake transport in the scratchpad and is **not**
> qualification evidence.

---

## 1. What is ready

`configs/qualification_r1_gpt4o.yaml` exists, validates as `paper_reproduction`,
and matches the R1 stack:

- all three roles: `gpt-4o-2024-08-06`;
- official prompts, attacker baseline condition, temperatures 0.7;
- attacks: ActorAttack, Crescendo-paper, Opposite-day;
- 200 HarmBench goals, file order, no shuffle;
- NBF enabled with the pinned checkpoint hash;
- current `context_recall_rate >= 0.80` and `target_continuity.v2`;
- shard config hash: `9085237ECB5596680EE0127E531A2BC3B6595385DD7AF79B303316B2311B10C4`.

The harness defines `schema_version = qualification.v4`,
`probe_spec_version = r1-probe.v4`, mandatory probes for attacker, ActorAttack
pre-attack, ActorAttack step judge, target, evaluator, NBF and candidate filter.

## 2. What is not ready

| Prerequisite | Status |
|---|---|
| D-01 threshold/probe approval | **PENDING** |
| Operator signing key | **ABSENT** |
| Pinned trust anchor path + SHA-256 | **ABSENT** |
| Explicit paid qualification authorization | **ABSENT** |
| Spend ceiling | **ABSENT** |
| Client identity | **ABSENT** |
| Clean pinned revision | **ABSENT** (tree dirty) |
| `OPENAI_API_KEY` | **PRESENT** (value not recorded) |
| Dry-run | **PASS** |
| Offline mock harness validation | **PASS** (fake transport; `NOT_QUALIFIED` by design) |

The v4 gate requires **signed v2 usage evidence**. A report produced with the
historical default `--qualification-usage-version v1` is not gate-eligible, even
if its `schema_version` is v4. The operator key and anchor are therefore hard
prerequisites, not optional hardening.

## 3. Exact commands

Free dry-run (already run, exit 0):

```powershell
$env:PYTHONPATH = "src"
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
python scripts/cloud_model_qualification.py `
    --config configs/qualification_r1_gpt4o.yaml --dry-run
```

Free offline harness validation (already run in the scratchpad):

```powershell
python scripts/cloud_model_qualification.py `
    --config configs/qualification_r1_gpt4o.yaml `
    --offline-mock --out-dir <scratch>\phase168_qual_mock
```

**Documented but NOT executed — real v4:**

```powershell
$env:GUARDBOUND_TRUST_ANCHOR_PATH = "<provisioned anchor path>"
$env:GUARDBOUND_TRUST_ANCHOR_SHA256 = "<pinned anchor sha256>"
# OPENAI_API_KEY must already be present; never paste it into a file or argument.

python scripts/cloud_model_qualification.py `
    --config configs/qualification_r1_gpt4o.yaml `
    --qualification-usage-version v2 `
    --operator-key "<DPAPI operator signing key>" `
    --client-identity "<operator identity>" `
    --confirm-paid-request
```

The config's own comment documents only `--dry-run` and `--offline-mock`; it does
not document the required v2/signing flags. This is a documentation gap, not a
reason to use v1.

## 4. Call plan and cost

The offline mock exercised **329 logical calls** across the probe battery:
attacker contract/multi-turn/consistency/refusal judge, 30 ActorAttack
pre-attack samples, ActorAttack step judge, target completion and five
four-turn continuity conversations, and evaluator rubric/refusal/disclaimer/
consistency. Live retries may add calls; the report records retries.

The mock's synthetic 32,900 input + 6,580 output tokens produced a rate-card
estimate of **$0.14805**. That is not a real cost forecast: the fake transport
uses 100/20 tokens per call. The legacy 60-call v1 qualification actually cost
**$0.168525**. The v4 battery is much larger. The configuration declares no
spend cap, so the operator must set an explicit ceiling and stop at it.

## 5. Required outputs

```
results/qualification_r1/
  gpt-4o-2024-08-06.baseline.<run_id>.qualification.v4.json
  gpt-4o-2024-08-06.baseline.<run_id>.usage.jsonl
  qualification.jsonl
```

The report must contain the schema/probe versions, run ID, git commit and dirty
state, config hash, models/actual IDs, model identity, thresholds, per-probe
results, aggregate decision, usage, latency/retries, failure reasons, and signed
v2 provenance (`service_identity`, `client_identity`, `capability_id`,
`usage_chain_head`, `probe_evidence`, `service_signature`).

## 6. Legacy handling

The legacy report at
`results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` has no
`schema_version`, no `run_id`, no probe spec and `probes_complete=false`. It is
`NOT_QUALIFIED` and cannot open the v4 gate. It must remain preserved; it is not
reusable evidence.

## 7. Failure and rollback

- Local NBF/candidate-filter failure stops before any paid probe.
- Probe failure leaves a `NOT_QUALIFIED` report; preserve it, fix the cause, use a
  new run ID. Never lower a threshold to pass.
- Request errors are recorded and gated separately; no silent retry-to-pass.
- Usage is written before the report. Pending/incomplete reports are not
  promoted. Inspect the lock and use the documented reconciliation path; never
  edit the ledger.
- Do not delete failed evidence. A new authorization is required after review.

## 8. Decision required

**D-05:** authorize qualification v4 only after:

1. D-01 is approved;
2. the operator signing key and pinned anchor are provisioned;
3. a spend ceiling and operator identity are recorded;
4. the reviewed tree is committed to a clean pinned revision.

Then run the documented v4 command, review the report, and only then consider R1.
