# analysis-pipeline

A five-stage skill for getting from a folder of raw research material to a lab-meeting brief whose every
number can be traced: inventory and field alignment, cleaning with a row ledger, assumption-checked statistics,
a publication-grade figure, and a report that is *generated* from one `numbers.json` and then audited.

```
ingest -> clean -> analyse -> figure -> report
```

```bash
python3 pipeline.py --input /input --output /app/output
```

Python 3.9+, standard library only; the cleaning, statistics and figure engines are bundled under `vendor/`.
No network, no pip install, no font download.

## Why it is built this way

Each engine already existed and each was good at one thing; the failure mode of the whole chain was that the
engines disagreed about what the data was. Three decisions follow from that:

1. **One canonical table.** Ingest rewrites every CSV/TSV/SQLite/XLSX into one UTF-8 CSV per table, so the
   cleaning, statistics and figure stages read the same bytes. The original encoding, delimiter and hash stay in
   `field_map.json`.
2. **A ledger, not a log line.** Each stage writes `stages/<n>_*.json` with status, signature, outputs, metrics,
   duration and typed error. `result.json` merges them; `run_log.jsonl` records every engine call.
3. **One source per number.** `numbers.json` holds value + display + unit + source + rule for every figure
   quoted in `report.md`, and `report_audit.json` proves the sentence and the file agree.

## What a run produces

| File | What it is for |
| --- | --- |
| `report.md` | the brief: conclusion, data and scope, cleaning ledger, field alignment, group table, tests, figure, uncertainty, reproduction |
| `numbers.json` | where each number came from and by which rule |
| `report_audit.json` | 10 checks tying the brief to `numbers.json` and the cleaned table |
| `field_map.json` | every column: raw header, canonical name, unit, type, conflicts, join keys |
| `result.json` | merged machine-readable result, contract mapping, checks, limits |
| `stages/*.json` | per-stage record, including skipped and failed |
| `run_log.jsonl` | every engine invocation with arguments, exit code, duration |
| `cleaned/*.csv` | the table actually analysed |
| `figures/fig1.svg`, `.png` | vector + 300 dpi preview |
| `evidence/*` | each engine's own result and quality report |

## Flags

`--resume` continues after a failure, skipping stages whose input *and* code hash are unchanged; `--only`,
`--start-from` for development; `--audit` re-checks an existing output without re-running; `--fail-at <stage>`
injects a failure so recovery can be demonstrated instead of claimed.

## Self-test

```bash
python3 tools/run_all.py --python python3     # 12 fixtures: 10 success, 1 partial, 2 hard failures
```

Covers CSV with duplicates/missing/outliers, an SQLite database with two tables, GB18030 headers, a table
embedded in `case.json`, a 20 000-row table, a 5-row table, a mixed-unit table, header-only and zero-byte files.

## Docs

- `docs/pipeline.md` — stage contract, ledger, signature and resume semantics, exit codes
- `docs/field-alignment.md` — canonicalisation, conflict taxonomy, join keys
- `docs/report.md` — `numbers.json` schema, backfill, the audit
- `docs/failures.md` — error codes, partial results, the recovery drill
- `docs/limits.md` — designs and statistics it will not do, and why

## Provenance

Built for the Agentic Science Playground task "多步骤数据分析 Agent" (`agent-6aefb2fd`). The three engines under
`vendor/` come from the same author's earlier skills in this series (cleaning, statistics, figures) and are
vendored unchanged except for the two fixes noted in `CHANGELOG.md`.
