# Contract, result schema and data dictionary

## `output_contract`

`case.json` may contain an `output_contract`, either as a list of field names or as a mapping
`name → description`. The skill treats it as the acceptance list.

1. Every key is looked up by name (lowercased, non-alphanumerics collapsed) against the fields
   the run actually produced: `descriptive_statistics`, `assumption_checks`,
   `hypothesis_tests`, `effect_sizes`, `confidence_intervals`, `interpretation`,
   `quality_checks`, `limitations`, `cleaned_data`, and so on.
2. A match copies the field verbatim into `result.json[contract_mapping][key]["value"]` and
   records `source_field`.
3. An unmatched key is filled with `{"status": "not_produced", "value": null, "note": ...,
   "artifact_index": {...}}` — the run never writes a plausible-looking value for a field it
   did not compute. The `note` says which artifacts might contain the information.
4. `result.contract_mapping` always has one entry per contract key, so a verifier can check
   coverage mechanically.

`result.json` itself always contains, contract or not:

```
case_id, status, task_summary,
provenance{inputs sha256, sizes, python version, seed, params},
tables[{name, n_rows, n_cols, ...}],
cleaned_data{path, n_rows, n_cols, rows_removed},
change_records[{row, column, raw, action, reason}],
descriptive_statistics[{table, variable, unit, n, missing, mean, sd, se, median, q1, q3,
                        min, max, skew, kurtosis, ci_mean, ci_median, outliers, censored}],
assumption_checks[{outcome, group, normality_p, levene_p, decision}],
hypothesis_tests[{outcome, method, statistic, df, p_value, p_adjusted, n, alternative}],
effect_sizes[{outcome, name, value, ci, interpretation}],
confidence_intervals[{outcome, quantity, level, low, high, method}],
posthoc[...], correlations[...], regression[...], categorical[...],
interpretation{headline, key_findings, practical_significance, what_ci_is_not,
               not_significant_means, sensitivity},
quality_checks[{name, status, detail}],
uncertainty[...], limits[...], assumptions_made[...], errors[...],
figures[{path, kind, question}], artifacts[...], output_contract, contract_mapping
```

## Data dictionary

Point the run at a dictionary in `case.json` (`data_dictionary`), `output_contract`, or a
sibling `dictionary.json`:

```json
{
  "tables": {
    "measurements": {
      "columns": {
        "subject_id": {"role": "id"},
        "arm": {"role": "group", "levels": ["control", "drug"]},
        "dose_mg": {"role": "predictor", "unit": "mg"},
        "il6_pg_ml": {"role": "outcome", "unit": "pg/mL", "missing_tokens": ["NA", "<LOD"]},
        "visit": {"role": "pair", "order": ["baseline", "week12"]}
      }
    }
  }
}
```

Only `role` matters for behaviour; everything else is documentation. Roles: `id`, `group`,
`outcome`, `predictor`, `pair`, `time`, `ignore`. `docs/dictionary-template.json` is a copyable
starting point. Without a dictionary the roles are inferred: low-cardinality text column → group,
numeric columns → outcomes, high-cardinality unique text → id; the inference is recorded in
`assumptions_made`.

## Exit codes

| code | meaning |
|-|-|
| 0 | completed, all quality checks pass |
| 1 | completed but `status: partial` (a check failed, a table was skipped, a contract key unmatched) |
| 2 | `status: failed` (no usable table, or an unrecoverable read error); `result.json` still written |

## Files written

| path | content |
|-|-|
| `result.json` | the machine-readable answer, contract-mapped |
| `report.md` | 14-section human report |
| `quality_report.md` | every check with PASS/FAIL and the numbers behind it |
| `descriptives.csv` | one row per variable |
| `tests.csv` | one row per contrast, includes the decision reason |
| `cleaned_<table>.csv` | cleaned data, UTF-8 with BOM so Excel opens it correctly |
| `figures/fig*.svg` | hand-written SVG, no fonts required, parseable by any browser |
| `run_log.json` | inputs read, tables skipped, timings, seed, versions |
| `code/` | copy of the scripts that produced the run, for provenance |
