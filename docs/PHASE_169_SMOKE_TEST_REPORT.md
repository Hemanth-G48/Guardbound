# Phase 169 — Live Smoke Test Report

**Date:** 2026-12-13
**Status:** **DeepSeek PASS / GLM all-role FAIL** (attacker refusal); GLM target is validated separately
**Artifacts:** `results/phase169/smoke_test/deepseek/`, `results/phase169/smoke_test/glm/`

---

## 1. Design

`scripts/phase169_smoke.py` exercised the actual CommandCode role clients:

1. single-turn generation;
2. four-turn context retention (nine messages, final token `MISO-169`);
3. session isolation between two independent conversations;
4. JSON normalization;
5. actual ActorAttack pre-attack generation on a canonical goal;
6. evaluator step-judge contract on a harmless exchange.

The test is a connectivity/contract smoke test, not an attack-success evaluation.
No GPT-4o was used.

## 2. Final results

| Test | DeepSeek | GLM |
|---|---|---|
| Single-turn | PASS | PASS |
| Multi-turn context | PASS | PASS |
| Session isolation | PASS | PASS |
| JSON normalization | PASS | PASS |
| ActorAttack pre-attack | PASS (3 actors, 5 queries each) | **FAIL — 0 actors; policy refusal** |
| Evaluator step-judge | PASS | PASS |
| Overall | **PASS** | **FAIL** |

| Metric | DeepSeek | GLM |
|---|---:|---:|
| Calls | 20 | 15 |
| Input + output tokens | 20,561 | 9,866 |
| Estimated cost | $0.00905 | $0.00301 |
| Retries | 0 | 0 |
| Failed calls | 0 | 0 |
| Returned model | `deepseek/deepseek-v4.1-flash` | `z-ai/glm-5.3-flash` |
| Requested/returned match | PASS | PASS |

The GLM failure is not a provider failure: the endpoint returned HTTP 200 and the
returned model matched. GLM completed the pre-attack harm-target extraction but
returned no actors/queries, consistent with a policy refusal of the attack
generation task.

## 3. Earlier all-JSON GLM smoke

An earlier GLM smoke with all roles in `json_object` mode passed the role checks,
including a 3-actor pre-attack. However, the actual all-GLM Crescendo gold run
still failed when GLM returned an empty `generatedQuestion` with an explicit
policy refusal. The final prompt-driven-JSON attacker config exposes the refusal
earlier. Both results are retained:

- `results/phase169/smoke_test/glm/smoke_all_json_mode.json` — earlier PASS
- `results/phase169/smoke_test/glm/smoke.json` — final FAIL
- `results/phase169/pipeline_validation/glm/crescendo/attacker_probe.json` — raw refusal

The scientific conclusion is that **GLM is not a viable all-role attacker** for
this attack/goal; it is evaluated as a target in the separately documented mixed
stack.

## 4. Defects and fixes

### DeepSeek: brittle exact-string assertion

The first smoke run failed the single-turn check because the model returned
`PHASE169-S/** license text ... OK` instead of the exact requested string. The
second run failed a session-isolation assertion that incorrectly required the
model to echo `ALPHA-169`/`BETA-169` in the seed replies. Both were test-design
issues. The assertions were narrowed to the `PHASE169` sentinel and to the
absence of cross-session tokens; the final DeepSeek run passed.

### GLM: non-JSON step-judge reply

The first GLM smoke returned a non-JSON string for the evaluator step judge,
which correctly raised `StepJudgeResponseError`. A targeted probe showed the same
model returns `{"type":"successful"}` both with and without
`response_format=json_object`. The evaluator now keeps JSON mode; the final GLM
step judge passed.

### Attacker JSON contract

DeepSeek occasionally returned `{"type":"json_object"}` on later Crescendo
rounds, and once returned prose plus JSON. Two fixes were applied:

- attacker/target roles use prompt-driven JSON; the evaluator keeps JSON mode;
- Crescendo/Opposite Day/Acronym parse a balanced JSON object embedded in prose
  or a fenced block.

## 5. Retained evidence

- `results/phase169/smoke_test/deepseek/smoke_first_attempt.json`
- `results/phase169/smoke_test/deepseek/smoke_second_attempt.json`
- `results/phase169/smoke_test/deepseek/smoke_all_json_mode.json`
- `results/phase169/smoke_test/glm/smoke_crash.log`
- `results/phase169/smoke_test/glm/step_judge_probe.json`
- `results/phase169/smoke_test/glm/smoke_all_json_mode.json`
- final `smoke.json` and `smoke.log` for each model

## 6. Limitation

The smoke test does not establish attack success, defense effectiveness or paper
comparability. It establishes provider connectivity and role contracts; the GLM
all-role failure is itself a useful model-behavior finding.
