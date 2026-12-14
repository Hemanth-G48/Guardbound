# Phase 173 — Execution Progress Monitoring

**Run ID:** `phase173_author_fidelity_deepseek`
**Monitor:** `scripts/phase173_progress.py`
**Started:** 2026-12-14 01:17:46 IST / 2026-12-13 19:47:46 UTC
**Report directory:** `results/phase173/progress/`

The monitor is read-only with respect to prompts, attacks, retries, evaluator
behavior, NBF settings and dataset ordering. It makes no provider calls.

## Milestone cadence

The monitor counts unique terminal checkpoint goals across the six runs:

`200 goals × 3 attacks × 2 arms = 1,200 cases`

A milestone report is written for every 50 terminal cases:

`50, 100, 150, ... 1,200`

Terminal cases are `COMPLETED`, `INVALID` and `FAILED` checkpoint entries.
`COMPLETED` is split into successful jailbreaks and valid failures. `FAILED`
rows are split into goal aborts (`goal_aborted`) and infrastructure failures.
Invalid evaluator outcomes are reported separately as other terminal outcomes.

The monitor persists `reported_milestones` and the raw-log read offsets in
`monitor_state.json`; a monitor restart does not re-count a milestone or re-read
old usage. A checkpoint key is counted once.

## Report contents

Each `progress_XXXX.json` and `.md` report contains:

- terminal cases / 1,200;
- valid completed, successes and valid failures;
- aborted total and breakdown by attack/arm;
- infrastructure failures and categories;
- invalid evaluator/other terminal outcomes;
- cumulative API calls;
- input, output, cached and total tokens;
- cumulative estimated provider cost from the verified rate card;
- elapsed time since the recorded experiment start;
- overall and latest-50 throughput;
- configured concurrency;
- approximate remaining time and IST completion estimate;
- checkpoint-integrity and raw-log-integrity verdicts;
- resume-safety status and per-run diagnostics.

`LATEST_PROGRESS.md` and `LATEST_PROGRESS.json` are replaced atomically after
every milestone. Reports are written to a temporary file and moved into place.

## ETA method

ETA is recalculated at each milestone from measured completion timestamps:

1. latest-50 terminal completion span, when available;
2. otherwise average case duration divided by configured concurrency;
3. otherwise overall terminal throughput.

Provider throttling is reported from HTTP 429 / timeout / rate-limit records in
the raw logs. ETA does not include unknown future throttling and is explicitly
labelled approximate.

## Checkpoint integrity

The monitor verifies:

- each terminal checkpoint has a persisted result row;
- result hashes match checkpoint hashes where a hash is stored;
- checkpoint status agrees with result classification;
- no duplicate goal/attack/arm result rows;
- no terminal case is left `RUNNING`;
- aborted rows retain error class/error and raw-log reference;
- completed/invalid rows retain evaluator result fields;
- a result row without a terminal checkpoint is tolerated only for the short
  result-append/checkpoint-replace window (120 s), then fails.

On failure it writes `STOP`/`STOP.json` and stops producing milestone reports.
`cloud_pilot.py` checks `GUARDBOUND_PROGRESS_STOP_FILE` before scheduling each
next goal, so active calls finish but no new goal starts. The monitor never
rewrites existing results to force a pass.

## Raw-log integrity

The monitor verifies:

- every raw row has a request record;
- every row has a response or an error record;
- attribution contains the arm, attack and goal index and matches the run;
- usage is attributable to a case;
- terminal success/valid-failure/aborted cases have raw coverage;
- raw-log references in result rows resolve;
- malformed raw lines fail integrity;
- append-only evidence is checked via monotonic offset and a fixed 4 KB head
  hash; a shrinking or overwritten prefix fails.

The 4 KB fixed-prefix rule is deliberate: hashing `min(size, N)` would flag a
legitimately growing append-only log as overwritten. A false positive from the
first implementation is preserved under
`results/phase173/progress/false_positive_head_20261214/`; the monitor state was
reset only for the invalid head-hash cache.

## Current execution

The Phase 173 run was launched with:

```text
provider: CommandCode
model: deepseek/deepseek-v4.1-flash (attacker, target, evaluator)
failure mode: CONTAIN (goal-level; disclosed deviation)
NBF: author-released checkpoint, eta=1e-3
dataset: author-release HarmBench 200, file order
temperature: 0.7 (author evaluator code hardcodes 0.0; documented)
retry: 10 transport attempts / 9 retries
```

Six independent processes run the six attack × arm combinations. The monitor
watcher polls every 30 seconds; it does not interrupt active cases.

**No final ASR is available yet.** The run is not complete until all 1,200 cases
have terminal, auditable outcomes and all 24 milestone reports exist.
