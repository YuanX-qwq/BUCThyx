# CHANGELOG

## 1.0.0

First version of the orchestrator. Five stages, one ledger, one numbers file.

### Added

- `pipeline.py`: `ingest / clean / analyse / figure / report` with per-stage records (`stages/<n>_*.json`),
  append-only `run_log.jsonl`, merged `result.json`, typed error codes, `--resume`, `--only`, `--start-from`,
  `--audit`, `--fail-at`.
- Ingest materialises one canonical UTF-8 CSV per table (CSV/TSV, SQLite every table, XLSX every sheet, inline
  tables in `case.json`) and builds `field_map.json` with units, inferred types, conflicts and join keys.
- Report backfill: `numbers.json` (value/display/unit/source/rule) + `templates/report.md.tmpl` (20 placeholders)
  + `report_audit.json` (10 checks), so the brief cannot drift from the statistics.
- `--audit` re-checks an existing output without an input directory.
- Partial results kept and declared: a stage that produced usable output with an open check becomes `partial`,
  the check is quoted in `uncertainty`, and the run exits `0` while saying what is open.

### Fixed in the vendored engines

- `vendor/figs/figmake.py`: `levene_bf` returns a tuple, the omnibus path called `.get` on it — crashed on
  tables with unequal group variances; now handles both shapes.
- `vendor/figs/figmake.py` + `figqc`: crowded tick labels on mixed-magnitude axes are reported as a `WARN`
  rather than aborting the export.

### Changed

- Exit code for `partial` runs is `0` (a deliverable exists); only hard failures return `2`. Previously any
  non-`success` status returned `2`, which made a usable-but-flagged run indistinguishable from a crash.
- `report_audit.json` no longer carries `generated_at`, so two runs on the same input produce byte-identical
  audit files along with `report.md`, `numbers.json` and `field_map.json`.
- The report template no longer writes `p = ` by hand; the display rule lives in the number.

### Verified

- 12 fixtures: 10 `success`, 1 `partial` (mixed-unit tick labels), 2 hard failures (`NO_ROWS`, `NO_TABLE`).
- Recovery drill on the concrete fixture: forced failure at `figure` (`INJECTED_FAILURE`), then `--resume`
  skips `ingest`/`clean`/`analyse`, re-runs `figure`/`report`, ends `success`, `--audit` PASS.
- Determinism: two runs, identical sha256 for `report.md`, `numbers.json`, `field_map.json`,
  `report_audit.json`.
- 20 000-row table: full chain in ~20 s.
