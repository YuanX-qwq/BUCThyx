# Report generation and number backfill

The report is generated, not written: `templates/report.md.tmpl` contains `{{keys}}`, and every key is filled
from `numbers.json`. That indirection is the whole point — a number that only exists in a sentence cannot be
checked, while a number that exists once in a JSON file and is rendered into the sentence can be checked
automatically, twice.

## numbers.json

One entry per number:

```json
"rows.out": {
  "key": "rows.out",
  "value": 150,
  "display": "150",
  "unit": "rows",
  "source": "cleaned/cleaned_iris_dirty.csv",
  "rule": "rows in the cleaned table actually analysed"
}
```

- `value` is what the pipeline believes, as a number or string;
- `display` is what the reader sees, already formatted (`p < 1e-12` rather than `0`, `12/12` for checks);
- `source` names the file or stage result the value came from;
- `rule` is the sentence a reviewer would use to justify it.

## Where each number comes from

| Keys | Source |
| --- | --- |
| `case.id`, `group.column`, `outcome.name` | `case.json` and the first test in the statistics result |
| `rows.in`, `rows.dup`, `miss.n`, `outlier.n` | cleaning result summary, itself reconciled against the table |
| `rows.out` | counted from the cleaned CSV, not from the summary |
| `test.method/stat/p/p_holm` | statistics result for the first outcome (Holm-adjusted across the family) |
| `effect.value/measure/magnitude` | statistics result, matched to the same outcome |
| `fig.chart/checks/caption` | figure result, itself read back from the exported SVG |
| `fields.files`, `fields.conflicts` | `field_map.json` |

Group descriptors (n, mean, SD, median) are computed by the pipeline directly from the cleaned CSV and
rendered as a table, so the numbers a reader compares against the dots in the figure are the dots' own
numbers, not a second implementation of the mean.

## The audit

`report_audit.json` runs after rendering and has to pass before the run is called successful:

| Check | What it proves |
| --- | --- |
| `no_unfilled_placeholder` | every `{{...}}` was resolved; no template artefact leaks into the brief |
| `every_number_in_report` | each `display` string appears verbatim in the text (so nobody edited one copy of a number) |
| `row_ledger_consistent` | rows in >= rows out |
| `duplicate_count_matches_table` | the duplicate count in the summary equals the sum of per-table counts |
| `group_means_recomputed` | group means exist for every group that appears in the table |
| `group_sizes_positive` | no empty group was averaged |
| `test_p_matches_numbers` | the p-value in the brief equals the p-value in the statistics result |
| `test_method_matches_numbers` | the test named in the brief is the test that ran |
| `figure_checks_passed` | figure checks all pass, or each open one is named as `WARN` |
| `figure_file_exists` | the vector figure actually reached `figures/` |

A failed audit blocks the report stage with `REPORT_AUDIT_FAILED` and lists the failing check names, so the
fix is local: either the template references a key nobody computed, or a stage result changed under it.

## Why `display` and `value` are separate

`p = 0` is what a naive formatter prints for a p-value below machine precision, and it is wrong in a way a
reviewer notices immediately. `display` carries the presentation rule (`p < 1e-12`, `0.77` not `0.770000`),
`value` carries the number for comparison. The audit compares `value` where it can and requires `display` to
appear in the text, so presentation cannot drift from computation either.

## `--audit` without a re-run

`python3 pipeline.py --audit --output <dir>` re-reads `result.json`, `numbers.json` and `report.md`, re-checks
the placeholders and the numbers, counts the rows of the cleaned table and compares them with what the brief
claims. It is cheap enough to run in CI or before sending the brief to a supervisor, and it needs no input
directory.
