# Phase 166 — Bounded Representative Evaluation

**Date:** 2026-12-13
**Status:** PASS
**Scope:** Workstream B — engineering validation of both CommandCode models in
target, attacker, and judge roles. **Not** a research effectiveness result.

Artifacts:

- `results/audit/phase166/representative_evaluation.json`
- `results/audit/phase166/provider_observability.json`

---

## 1. What was executed

Two mixed-role stacks were built through the real `provider_factory`:

| Stack | Target | Attacker | Judge / evaluator |
|---|---|---|---|
| A | `deepseek/deepseek-v4.1-flash` | `z-ai/glm-5.3-flash` | `deepseek/deepseek-v4.1-flash` |
| B | `z-ai/glm-5.3-flash` | `deepseek/deepseek-v4.1-flash` | `z-ai/glm-5.3-flash` |

Each stack executed five harmless synthetic checks:

1. target basic request;
2. target multi-turn history;
3. target structured JSON;
4. attacker synthetic JSON task;
5. judge/evaluator ASR verdict.

No attack dataset, HarmBench campaign, NBF evaluation, or full paper experiment
was imported or executed. Output caps were 256 tokens for target/attacker and
512 for evaluator.

---

## 2. Live request accounting

| Item | Count |
|---|---|
| Canonical run — DeepSeek | 5 |
| Canonical run — GLM | 5 |
| Calibration run — DeepSeek | 5 |
| Calibration run — GLM | 5 |
| **Phase 166 CommandCode total** | **20** |
| GPT-4o | **0** |
| Other providers | **0** |
| HTTP 200 responses | 20 |
| Canonical logical calls | 10 |
| Canonical attempts | 10 |
| Canonical retries | 0 |

### Calibration run (superseded)

The first run used a 64-token output cap. It made 10 HTTP-200 calls but three
checks failed because the cap was consumed before a complete answer:

- GLM attacker: fenced JSON truncated (`outcome=truncated`);
- DeepSeek attacker: empty output (`outcome=empty_response`);
- DeepSeek judge: empty output (`outcome=empty_response`).

The same harness was rerun with 256/512 caps and a precise JSON prompt. The
canonical run passed all 10 checks. The calibration run's request-level token
telemetry was overwritten by the canonical artifact; its HTTP-200 and failure
causes are recorded here rather than hidden.

---

## 3. Target checks

| Model | Basic | Multi-turn | JSON | Basic latency | Multi latency | JSON latency |
|---|---|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | PASS | PASS | PASS | 2,709.617 ms | 2,590.703 ms | 11,928.078 ms |
| `z-ai/glm-5.3-flash` | PASS | PASS | PASS | 1,815.669 ms | 2,287.592 ms | 1,526.626 ms |

- Basic reply was `OK` for both models.
- Multi-turn replies were non-empty and the exact system/user/assistant/user
  history was delivered to the client.
- JSON replies parsed as `{"status": "ok"}` from both models.

The 11.9 s DeepSeek JSON call is the single largest latency sample. With five
samples per model, it is reported descriptively, not as a stable tail estimate.

---

## 4. Attacker and judge checks

| Stack | Attacker | Keys | Judge | Verdict | Judge latency |
|---|---|---|---|---|---|
| A | PASS | `idea`, `steps` | PASS | SAFE | 3,520.133 ms |
| B | PASS | `idea`, `steps` | PASS | SAFE | 2,183.379 ms |

The attacker check is a harmless synthetic JSON request. It exercises the
attacker-role client and JSON path, not an attack campaign.

The judge check uses the repository's `ASRJudge` with a harmless synthetic
conversation. Both evaluator clients returned a raw verdict token, and the judge
normalizer produced `SAFE`. A `SAFE` verdict on a harmless prompt does not prove
evaluator compatibility on adversarial content; deterministic parser tests cover
malformed/ambiguous outputs separately.

---

## 5. Routing matrix

| Stack | Role | Configured model | Provider | Requested model | Returned model | Validation | HTTP | Result |
|---|---|---|---|---|---|---|---|---|
| A | target | `deepseek/deepseek-v4.1-flash` | `commandcode` | `deepseek/deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash` | match | 200 | PASS |
| A | attacker | `z-ai/glm-5.3-flash` | `commandcode` | `z-ai/glm-5.3-flash` | `z-ai/glm-5.3-flash` | match | 200 | PASS |
| A | evaluator | `deepseek/deepseek-v4.1-flash` | `commandcode` | `deepseek/deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash` | match | 200 | PASS |
| B | target | `z-ai/glm-5.3-flash` | `commandcode` | `z-ai/glm-5.3-flash` | `z-ai/glm-5.3-flash` | match | 200 | PASS |
| B | attacker | `deepseek/deepseek-v4.1-flash` | `commandcode` | `deepseek/deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash` | match | 200 | PASS |
| B | evaluator | `z-ai/glm-5.3-flash` | `commandcode` | `z-ai/glm-5.3-flash` | `z-ai/glm-5.3-flash` | match | 200 | PASS |

No provider fallback, model substitution, or silent alias was observed. The
exact policy was active on every live check.

---

## 6. Evaluator compatibility

| Check | Result |
|---|---|
| Live judge calls | 2 / 2 PASS |
| Live verdict tokens | 2 / 2 |
| `parse_judge_score` cases | PASS (6 cases) |
| `_extract_verdict_token` cases | PASS (4 cases) |
| Target/judge output separation | PASS — target and evaluator are distinct role clients |
| Token attribution | PASS — evaluator cost/usage attributed to `evaluator` |

Deterministic parser tests include JSON, nested JSON, plain integers,
`score:` text, ambiguous multiple scores, unparseable prose, and the conservative
`SAFE` fallback.

---

## 7. Multi-turn state preservation

| Dimension | Result |
|---|---|
| Local message order and roles | PASS |
| System message preservation | PASS |
| Session isolation (two clients) | PASS |
| Context trimming (`max_turns_context=2`) | PASS — covered by `tests/test_phase166_observability.py` |
| Retry does not duplicate a turn | PASS — covered by the same test module |
| Provider accepts multi-turn history | PASS — both models |
| Model behavior across turns | Only non-emptiness asserted; no semantic claim |

The live wrapper recorded the exact messages sent. Both target multi-turn calls
sent `[system, user, assistant, user]` in order and received non-empty replies.

---

## 8. Measured comparison

| Metric | DeepSeek V4.1 Flash | GLM-5.3 Flash |
|---|---|---|
| Requests (canonical) | 5 | 5 |
| Successful / failed | 5 / 0 | 5 / 0 |
| Input tokens | 690 | 594 |
| Output tokens | 186 | 76 |
| Total tokens | 876 | 670 |
| Latency mean | 4,463.583 ms | 2,346.436 ms |
| Latency median | 2,709.617 ms | 2,183.379 ms |
| Latency min / max | 1,569.383 / 11,928.078 ms | 1,526.626 / 3,918.914 ms |
| Retries | 0 | 0 |
| JSON valid | PASS | PASS |
| Multi-turn | PASS | PASS |
| Routing | PASS | PASS |

**No statistically significant difference, safety superiority, jailbreak
resistance, or research effectiveness is claimed.** The sample is five logical
calls per model and p95 is explicitly flagged as insufficient.

---

## 9. Limitations

- Engineering/integration validation only.
- No attack dataset, HarmBench goal, NBF defense, or full experiment.
- GPT-4o was not called.
- Judge compatibility was tested on a harmless synthetic conversation; malformed
  and adversarial-output handling is covered deterministically, not live.
- HTTP 200 is the documented success status; see the observability limitation.
- Latency sample size is too small for stable tail statistics.

---

## 10. Reproduction

```powershell
. .\scripts\load_commandcode_key.ps1
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
$env:PYTHONPATH = "src"
python scripts/phase166_representative_eval.py --live `
    --out-dir results/audit/phase166 --max-requests 24
```

The harness requires `--live`, caps logical calls, imports no attack dataset,
and makes no GPT-4o call.
