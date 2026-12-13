# Failures, partial results and recovery

A pipeline that only works on clean input is a demo. This one distinguishes "I cannot do this" from "I did it
with an open question", writes both down, and can be stopped and resumed without losing the earlier stages.

## Error codes

| Code | Raised by | Meaning | What to do |
| --- | --- | --- | --- |
| `INPUT_MISSING` | ingest | `--input` does not exist or is empty | point it at the folder that holds `case.json` or the tables |
| `NO_TABLE` | ingest | files are readable but nothing parses as a table (0 bytes, binary, wrong CSV) | check the file, or drop it from the input |
| `NO_ROWS` | ingest | tables parse but every one is header-only | the export is empty; fix upstream |
| `ENGINE_FAILED` | clean/analyse/figure | the stage engine exited non-zero without a usable result | read `error.detail` (stderr tail) and `evidence/<stage>_result.json` |
| `REPORT_AUDIT_FAILED` | report | a rendered number disagrees with its source, or a placeholder is unfilled | read `report_audit.json`, fix the template or the stage that feeds it |
| `UNEXPECTED` | orchestrator | an exception nobody typed | the traceback is in `error.detail`; the stage is not marked done |
| `INJECTED_FAILURE` | `--fail-at` | deliberate drill | used only to demonstrate recovery |

Codes are stable strings, not message text: a caller can branch on them.

## Partial is a first-class status

An engine can return a result that is usable but incomplete — the canonical case is a figure that was
exported while one readability check (a crowded tick label) still fails. The orchestrator does not throw that
away:

- the stage is recorded `partial`, its outputs are kept and copied to `evidence/`/`figures/`;
- the failing check is quoted in `quality_checks` and listed in `uncertainty`;
- the audit downgrades `figure_checks_passed` to `WARN` naming the check;
- the run's status becomes `partial` and the process exits `0`, because a deliverable exists and it says what
  is open.

A partial stage is *not* skipped on `--resume`: open problems get re-attempted, not trusted.

## Recovery drill

```bash
python3 pipeline.py --input <case> --output <out> --fail-at figure   # status failed, INJECTED_FAILURE
python3 pipeline.py --input <case> --output <out> --resume           # ingest/clean/analyse skipped
```

What to look for in the second run: `stage_skipped` lines in `run_log.jsonl`, `skipped` statuses in
`result.json.stages` with the original metrics preserved, and a fresh `stages/04_figure.json` that says
`success`. The earlier deliverables (`cleaned/`, `field_map.json`) are untouched — they were never deleted.

## What is deliberately not recovered

- **No silent retry.** A failed engine call is reported, not repeated with different arguments; a retry that
  changes the method behind the reader's back is worse than a failure.
- **No partial-row repair.** A row that fails type conversion is flagged in the cleaning ledger, not patched.
- **No resume across changed input.** Changing a data file changes the input half of the signature and every
  stage re-runs; a ledger that mixes two inputs is not a ledger.

## Debugging by hand

1. `run_log.jsonl` last lines — which engine, which arguments, which exit code, how long.
2. `stages/<n>_*.json` for that stage — metrics written before the failure, and `error.detail`.
3. `evidence/<stage>_result.json` — the engine's own view, including its own checks.
4. Re-run only that stage: `--only figure --output <out>` (or `--start-from figure`) and watch it.
