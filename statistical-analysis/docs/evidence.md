# Evidence: what the skill adds, and what was checked

All numbers below come from files in this repository (`work/dev/`, `work_out/`). Nothing is
estimated for the write-up.

## A/B on the same dirty table

`work/dev/baseline_naive.py` is a one-pass baseline: read the CSV, drop every row containing an
empty cell, treat unparseable numbers as 0, compare the first two groups with a normal-approximated
t-test, call p < 0.05 significant. It is what an unassisted agent produces in one shot; it is not
a strawman that ignores the data, it just never asks whether its choices are valid.

| | baseline | skill |
|-|-|-|
| rows used | 101 of 152 (every row with any blank dropped) | 150 of 152 (2 exact duplicates removed, missing counted per variable) |
| `sample_id` | treated as an outcome variable | recognised as an identifier, excluded |
| PetalLength, setosa | mean −18.11 (the −999 sentinel divided by n) | mean 1.506 (sentinel read as missing) |
| PetalLength, setosa vs versicolor | p = 0.256 → "not significant" | p < 1e-16, η² = 0.970 |
| groups compared | 2 of 3 (virginica silently dropped) | 3, with Holm-adjusted post-hoc pairs |
| effect size | none | Hedges g / η² / ε² with 95% intervals |
| assumption checks | none | normality per group, Brown-Forsythe Levene, logged decision |
| missing / censored / outliers | silently zeroed or dropped | counted, flagged, never imputed; sensitivity re-run |
| SQLite input | cannot read it | reads tables, joins a lookup table on a shared key |
| no grouping column | crashes with a KeyError | falls back to regression and says why |

The single most important line is the fourth: on this file the baseline reverses the strongest
effect in the data set, because one sentinel cell moved a group mean by 19.6 cm. A reader of the
baseline table would conclude that petal length does not separate setosa — the opposite of the
truth. This is the failure mode the skill exists to prevent, and it is why sentinel handling,
complete-case accounting and assumption checks are not optional extras.

## Numerical cross-check against SciPy

`scripts/crosscheck.py` generates random designs, runs both implementations, and reports the
largest absolute difference per statistic. 30 repetitions: every statistic within 2e-6, most
within 1e-12. Covered: `normaltest`, `levene(center="median")`, Welch / Student / paired t,
Mann-Whitney U, Wilcoxon signed-rank, Kruskal-Wallis, one-way and Welch ANOVA, Pearson,
Spearman, χ² (with and without Yates), Fisher exact, OLS slope/intercept/R². The raw output is
`docs/crosscheck-report.txt`.

Shapiro-Wilk is deliberately absent: a hand-written W disagreed with reference implementations in
the second decimal, which is enough to flip a decision near α. The skill uses D'Agostino-Pearson
K², which it reproduces to 4e-16, and states the substitution in every report.

## Fixture matrix

| fixture | what it exercises | outcome |
|-|-|-|
| `examples/sample_case` | dirty CSV, 3 groups, duplicates, sentinel, units, decimal comma | 150/152 rows kept, 4 outcomes tested, 4 figures, 20/20 checks PASS |
| `examples/stress/concrete` | 200-row regression case, no grouping variable | primary = regression, 8 slope tests, 2 figures, 20/20 PASS |
| `examples/stress/sqlite` | two tables, grouping variable in one and outcomes in the other | auto-join (`match_rate` 1.0), 60 rows, 28 tests, 4 figures, 25/25 PASS |
| `examples/stress/inline` | tables embedded in `case.json` | table name recovered, 1 test, 3 figures |
| `examples/stress/empty`, `header_only` | no data at all | `status: failed`, explicit error, no fabricated numbers |
| `examples/stress/tiny` | n = 2 / 1 / all-missing groups | "not estimable", no crash, reason logged |
| `examples/stress/mixed_units` | mg and µg in one column | column excluded, `mixed_units_in_cells` recorded |
| `examples/stress/gb18030` | Chinese headers in GB18030 | decoded correctly, group comparison completed |
| `examples/stress/big` | 20 000 rows | 13.1 s end to end, bootstrap scaled down, no timeout |

## Determinism

Two runs on the same input produce byte-identical `cleaned_*.csv` and `tests.csv`, and
`result.json` identical after removing the timestamp and byte-count fields. Seed 20240101 is
written into `result.json.provenance.seed` and `run_log.json`.

## Self-verification

`--verify` reloads the written `cleaned_*.csv`, recomputes mean and median per variable, and
compares with the values in `result.json` (tolerance 1e-6 relative). Every run in `work_out/`
passes; a deliberately corrupted copy fails with the variable name and both values.
