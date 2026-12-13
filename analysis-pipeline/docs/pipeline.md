# The stage contract

Every run is five stages, executed in order, each one reading only what the previous step wrote. The
contract is what makes a run auditable: a stage is successful only if it produced its declared outputs,
and it is skipped only if both its inputs and its code are unchanged.

## Stage record

`stages/<n>_<name>.json` is written for every stage, including skipped and failed ones:

| Field | Meaning |
| --- | --- |
| `stage`, `index` | name and position |
| `status` | `running` -> `success` / `partial` / `skipped` / `failed` |
| `input_signature` | `sha256(input tree) - sha256(code + template + vendor)`, truncated |
| `outputs` | absolute paths of the files this stage guarantees |
| `metrics` | the numbers that stage is responsible for (rows in/out, tests, checks) |
| `duration_s` | wall clock, so a slow stage is visible |
| `error` | on failure: `{code, message, stage, detail}` with the engine's stderr tail |
| `finished_at` | UTC timestamp |

`run_log.jsonl` is append-only: `stage_start`, `engine_call` (script, args, exit code, seconds),
`engine_partial`, `stage_success`, `stage_skipped`, `stage_failed`, `stage_end`. It is the first place to
look when a run behaved differently from the last one.

## What each stage owns

| Stage | Reads | Writes | Cannot proceed without |
| --- | --- | --- | --- |
| ingest | input dir + `case.json` | `field_map.json`, `_work/00_extract/*.csv` | at least one table with at least one row |
| clean | extract dir + `case.json` | `_work/01_clean/result.json`, `cleaned_*.csv` | a readable canonical table |
| analyse | cleaned CSVs + `case.json` | `_work/02_stats/result.json` | a numeric column |
| figure | same as analyse | `_work/03_figures/result.json`, `fig1.svg/png` | a numeric column |
| report | the three result.json files + cleaned CSV | `report.md`, `numbers.json`, `report_audit.json` | audit passes |

Only `report` may write into `--output` for the human: everything else lands in `_work/` and is then copied
to `cleaned/`, `figures/`, `evidence/` as evidence.

## Signatures and resume

The signature has two halves:

- **input half**: every file under `--input`, sorted, with size and sha256;
- **code half**: `pipeline.py`, `templates/`, `vendor/`, same treatment.

A stage is skipped on `--resume` when the recorded status is `success`, the signature matches, and every
recorded output still exists. Consequences worth knowing:

- editing the report template re-runs the report (and nothing else) because the code half changed;
- editing `pipeline.py` re-runs everything, by design: a changed orchestrator invalidates the ledger;
- a stage that ended `partial` is re-attempted on the next run instead of being trusted;
- a failed stage is always re-attempted; its downstream stages were never written.

`--only` and `--start-from` bypass the order for development. They still write stage records, so a manual
run leaves the same evidence as an automatic one.

## Exit codes

`0` success or partial (a deliverable exists and says what is open), `2` failed (no deliverable of the
requested kind), `1` reserved for `--audit` failing. The stdout JSON is the same shape in all three cases:
`case_id`, `status`, per-stage status and metrics, and the summary block.

## Why a canonical CSV per table

Multi-source input otherwise makes each engine implement its own reader, and the numbers diverge by which
reader ran. Ingest writes every table once, as UTF-8 CSV with a single delimiter; cleaning, analysis and
figure stages read only those bytes. The original encodings, delimiters and hashes stay in `field_map.json`
so the conversion itself is auditable, and SQLite/XLSX/CSV inputs all reach the statistics stage through
exactly one code path.
