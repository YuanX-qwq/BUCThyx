---
name: analysis-pipeline
description: Run a complete multi-step analysis from a folder of raw research material to a lab-meeting brief - inventory and field alignment, cleaning with a row-count ledger, assumption-checked statistics, a publication-grade figure, and a report whose every number is backfilled from one numbers file and audited against the cleaned table. Use when the request is "analyze this dataset end to end", "clean it, test it, plot it and write it up", or when a result must be reproducible stage by stage and resumable after a failure.
---

# analysis-pipeline

Five stages, one command, one ledger. The point is not that a script can compute a mean; it is that the
row count, the test, the figure and the sentence in the report all come from the same bytes, and that
someone else can stop the run halfway, resume it, and audit any single stage.

## When to use

Use it when the deliverable is an **analysis of a table** rather than a program:

- raw CSV/TSV/SQLite/XLSX files (one or several, related or not) plus a question;
- the request is end-to-end: clean, check assumptions, test, plot, write up;
- someone will ask later "how many rows did you drop, which test, and which numbers are in the report".

Not for: interactive dashboards, image or signal processing, survival/paired/mixed models, causal
inference, or a manuscript with journal formatting (`docs/limits.md`).

## One command

```bash
python3 /skills/weekly-skill/pipeline.py --input /input --output /app/output
```

Optional, and worth knowing:

```bash
--resume                 # continue: stages whose inputs and code hash are unchanged are skipped
--only ingest,report     # run a subset
--start-from figure      # rerun from a stage onwards
--audit                  # re-check report numbers against numbers.json and the cleaned table
--fail-at figure         # recovery drill: force a stage to fail, then --resume
```

Python 3.9+, standard library only. The three engines under `vendor/` are bundled; no pip install, no
network, no font download.

## The five stages

| # | Stage | What it does | What it leaves behind |
| --- | --- | --- | --- |
| 1 | `ingest` | inventories every file (size, sha256, encoding, delimiter), reads CSV/TSV/SQLite/XLSX and tables embedded in `case.json`, and rewrites **one canonical UTF-8 CSV per table**; maps every field (raw header → canonical name, unit, inferred type, missing share) and records cross-table conflicts and join-key candidates | `field_map.json`, `stages/01_ingest.json`, `_work/00_extract/*.csv` |
| 2 | `clean` | duplicates (whole row only), missing tokens and sentinels → missing and flagged, robust outlier flags, unit/format normalisation, per-cell change records | `_work/01_clean/`, row ledger |
| 3 | `analyse` | normality and variance checks per group, then Welch/Student/paired t, Mann-Whitney, ANOVA/Welch ANOVA or Kruskal-Wallis; effect sizes with intervals; Holm correction across outcomes | `_work/02_stats/result.json` |
| 4 | `figure` | chart selected from intent × data shape, caption generated from the same statistics, 12 checks read back from the exported SVG, millimetre canvas + 300 dpi preview | `figures/fig1.svg`, `figures/fig1.png` |
| 5 | `report` | builds `numbers.json` (one entry per number: value, display, unit, source, rule), renders the brief from the template, then **audits**: no unfilled placeholder, every number appears verbatim, row ledger consistent, group means recomputed, test p and method match, figure checks pass | `report.md`, `numbers.json`, `report_audit.json` |

Every stage writes `stages/<n>_<name>.json`: status, input signature, outputs with sizes, metrics,
duration, and on failure an error `code`, `message` and `detail` (including the engine's stderr tail).
`run_log.jsonl` records every engine invocation with its arguments, exit code and duration.

## Inputs

`--input` is a directory:

- `case.json` (optional but recommended): `case_id`, `task`, `output_contract`, `data_dictionary`,
  `group_column`, and optionally inline tables (`tables`, `data`, `csv`);
- `task.md` (optional): used as the question text when `case.json` has none;
- data files: `.csv`, `.tsv`, `.sqlite`/`.db` (every table), `.xlsx` (every sheet), any depth.

## Outputs

`--output` receives `result.json` (case_id, status, stage list with metrics, field alignment summary,
cleaning ledger, analysis blocks, figure, contract mapping, checks, uncertainty, limits, artifacts,
provenance), `report.md`, `numbers.json`, `report_audit.json`, `field_map.json`, `run_log.jsonl`,
`stages/*.json`, `cleaned/*.csv`, `figures/fig1.{svg,png}`, `evidence/*` (each engine's own result and
quality report).

`result.json` echoes every key of `case.json`'s `output_contract` and says which stage satisfied it, or
that it was not produced.

## Failure, partial results, recovery

- **Hard failures** stop the chain with a typed code: `INPUT_MISSING`, `NO_TABLE`, `NO_ROWS`,
  `SCHEMA_MISMATCH`, `ENGINE_FAILED`, `REPORT_AUDIT_FAILED`. Earlier stage outputs stay on disk.
- **Partial** results (an engine that produced a figure but one check fails) are kept, marked `partial`,
  and the open check is quoted in `quality_checks` and `uncertainty` instead of being hidden.
- **Resume** skips a stage only when its input hash *and* the code/template hash match its recorded run;
  changing the template or the engine re-runs the affected stages. `--fail-at` exists so this can be
  demonstrated rather than claimed.
- Re-running with the same input and code produces byte-identical `report.md`, `numbers.json` and
  `field_map.json`.

## Reading order for a reviewer

1. `report.md` — the brief.
2. `numbers.json` — where each number came from and by which rule.
3. `report_audit.json` — the checks that tie the brief to the tables.
4. `stages/*.json` — what each stage did, how long it took, what it produced.
5. `field_map.json` — what the columns actually were before anyone cleaned them.

## Minimal example

```bash
python3 pipeline.py --input examples/sample_case --output /tmp/pipe
python3 pipeline.py --audit --output /tmp/pipe
```

`examples/sample_case/expected_summary.json` lists what a healthy run produces for that fixture. It is a
synthetic fixture for self-testing, **not** an official case result.

## Limits

No paired/blocked/survival designs, no mixed models, no causal claims, no manuscript typesetting; one
primary analysis per table. Cleaning never imputes and never deletes outliers. Full list with reasons:
`docs/limits.md`.
