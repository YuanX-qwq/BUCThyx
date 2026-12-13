---
name: research-stats
description: Design-driven statistical analysis and reporting for research tables. Use when a task asks to describe a dataset, compare groups, test a difference, report effect sizes or confidence intervals, check normality/variance assumptions, handle missing values, outliers or duplicates, or explain what a statistical result means and does not mean. Reads CSV/TSV/JSON/SQLite/XLSX exports plus the case's data dictionary and output contract, then writes a cleaned table, a full statistical report, figures, quality checks and a machine-readable result.json. 触发词：统计分析与结果解读、描述统计、组间差异、显著性检验、效应量、置信区间、缺失值、异常值、重复记录、结果解释。
---

# Research statistics: analyse, then say what the numbers can support

One command turns a messy research table into a reproducible analysis:

```bash
python3 /skills/weekly-skill/scripts/analyze.py --input /input --output /app/output
python3 /skills/weekly-skill/scripts/analyze.py --verify --output /app/output
```

Pure Python 3 standard library. No pandas, numpy, scipy, matplotlib or R needed. Optional
`openpyxl` is used only if an `.xlsx` file is present. Everything is deterministic: fixed
bootstrap seed, no network, no clock-dependent numbers except the run timestamp.

## When to use it

Use it when the request involves any of: descriptive statistics, group comparison, t-test /
ANOVA / Mann-Whitney / Kruskal-Wallis / chi-square, paired before-after data, correlation,
regression, effect size, confidence interval, assumption checks, missing-value handling,
outlier flags, duplicate records, or "can I put this in the report".

Do **not** use it for: sample-size calculation, survival or mixed-effects models, causal
inference from observational data, meta-analysis, or image/signal processing. It reports those
as out of scope instead of faking them.

## What happens in the run

1. **Input discovery.** Reads `/input/case.json` (task, data dictionary, `output_contract`,
   optional inline tables), then every `.csv/.tsv/.txt/.json/.db/.sqlite/.xlsx` under `/input`.
   SQLite databases are read table by table; two tables sharing a key column (by value overlap)
   are left-joined into a derived table so the grouping variable is not lost.
2. **Cleaning with a change log.** Header normalisation, unit extraction from the header
   (`mg/L`, `MPa`, …), numeric coercion (thousands separators, decimal commas, full-width
   digits, scientific notation, unit suffixes), missing-token recognition (`NA`, `n.d.`, `NM`,
   `ND`, `<LOD`, `-999` sentinels), exact-duplicate removal, key-conflict resolution (first
   record kept, conflicting fields listed), outlier flagging (1.5×IQR and modified z). Every
   cell that changed is recorded with row, raw value, action and reason.
3. **Description.** n, missing, censored, mean, SD, SE, CV, median, Q1/Q3, min/max, skewness,
   excess kurtosis, 95% CI of the mean (t) and of the median (bootstrap). Censored values are
   counted, never imputed and never treated as zero.
4. **Design-driven inference.** Normality (D'Agostino-Pearson K², or "not assessable" at n<8) →
   variance homogeneity (Brown-Forsythe Levene) → paired or independent → 2 or k groups. The
   chosen test, the diagnostics that drove it, and the rejected alternative are all recorded.
5. **Effect size + interval for every contrast.** Hedges g, η²/ω², ε², rank-biserial r, AUC,
   Cramér's V, R², each with a 95% interval where one is estimable.
6. **Multiplicity.** Holm-Bonferroni within each family: all outcomes tested against one
   grouping variable, and each outcome's post-hoc pair set.
7. **Sensitivity.** The primary contrast is re-run with flagged outliers excluded, so a
   conclusion that hinges on three extreme cells is visible.
8. **Reporting.** `report.md` (human), `result.json` (machine, contract-mapped), `tests.csv`,
   `descriptives.csv`, `cleaned_*.csv`, `figures/*.svg`, `quality_report.md`, `run_log.json`.

## Test-selection rules (the part that is usually got wrong)

| Design | Diagnostics | Test | Effect size |
|-|-|-|-|
| 2 independent groups | both groups compatible with normality, n≥8 each | Welch t (variance not assumed equal) | Hedges g + mean-difference CI |
| 2 independent groups | any group non-normal, or n<8 | Mann-Whitney U (tie + continuity corrected) | rank-biserial r, AUC, Hodges-Lehmann shift |
| 3+ independent groups | all normal, variances compatible | one-way ANOVA | η² (bootstrap CI), ω² |
| 3+ independent groups | all normal, variances differ | Welch ANOVA | η², ω² |
| 3+ independent groups | any group non-normal | Kruskal-Wallis | ε² (bootstrap CI) |
| Paired / before-after | differences compatible with normality | paired t | d_z, mean-difference CI |
| Paired / before-after | differences non-normal | Wilcoxon signed-rank | matched-pairs rank-biserial |
| 2 categorical variables | expected counts ≥5 | Pearson χ² (Yates for 2×2) | Cramér's V (bootstrap CI) |
| 2 categorical variables | 2×2 with expected <5 | Fisher exact | odds ratio |
| Two numeric variables | — | Pearson r (Fisher-z CI) and Spearman ρ side by side | r², ρ |
| Numeric outcome + predictor | — | OLS slope with t interval, residual diagnostics | R², adjusted R², RMSE |

Rules of thumb that are deliberately **not** applied: no automatic "p<0.05 so use
nonparametric"; no dropping outliers to make a test significant; no switching tests after
seeing the p-value. The diagnostics, the decision and the consequence are logged.

## Missing, outlier and duplicate policy

- Missing and sentinel cells become missing. They are **never** replaced by 0, mean, median or
  a model prediction. Complete-case n is reported per variable.
- `<LOD` / `<LOQ` values keep their boundary value in the cleaned table and are excluded from
  means; the report says so. Treating them as 0 or LOD/2 would change the centre.
- Outliers are flagged by two independent rules and **kept** in the primary analysis. Removal
  only happens in the sensitivity analysis, and both rows are shown.
- Exact duplicate rows are removed and counted. Rows sharing an ID are resolved by keeping the
  first and listing the conflicting fields; values are never averaged.

## Output contract

`result.json` always carries `case_id`, `status`, `output_contract`, `contract_mapping`,
`descriptive_statistics`, `assumption_checks`, `hypothesis_tests`, `effect_sizes`,
`confidence_intervals`, `interpretation`, `quality_checks`, `uncertainty`, `limits`,
`assumptions_made`, `change_records`, `provenance` (input SHA-256, versions, seed),
`cleaned_data`, `figures`, `artifacts`.

If the case defines `output_contract` keys, each key is mapped by name to the matching field
and copied verbatim; unrecognised keys get the artifact index plus an explicit note that no
value was invented. The mapping table is in `contract_mapping`.

If the case has no contract, `result.json` still contains every field above and `limits` says
that no contract was found.

## Failure handling

- Unreadable or empty file → that table is skipped with the reason in `run_log.json`; the rest
  of the run continues and `status` becomes `partial`.
- No usable table at all → `result.json` with `status: failed` and the error list, exit code 2.
- Group with n<2, zero variance, all-missing column, mixed units inside one column, n too small
  for a test → the contrast is skipped or downgraded with a written reason, never silently
  computed.
- A failed quality check (row accounting, CI containing its estimate, p in [0,1], artifact
  present, figure parseable) sets `status: partial` and names the check.

## Determinism and budgets

Fixed seed 20240101, bootstrap B=2000 scaled down for large n (never below 200), no network,
no random test order. Re-running on the same input reproduces `result.json` except the
timestamp. 20 000 rows × 5 columns runs in about 13 s; the 3-case budget (900 s) is ample.
`--verify` recomputes the headline descriptives from the written `cleaned_*.csv` and fails
loudly on drift.

## Limits (also written into every report)

Observational data only: group differences are associations, not causal effects. No mixed
models, survival analysis, weighting or repeated-measures models. Normality tests are
underpowered at small n and overpowered at large n; the decision also uses n. Rank tests are
read as location shifts only when shapes are similar. Units come from the header; a wrong unit
in the header cannot be detected from the data. Effect-size intervals use large-sample or
bootstrap approximations, not exact noncentral distributions.

## Minimal example

```bash
python3 scripts/analyze.py --input examples/sample_case/input --output /tmp/out
python3 scripts/analyze.py --verify --output /tmp/out
```

Expected: 152 raw rows → 150 clean (2 exact duplicates), 4 numeric variables, grouping variable
`species` with 3 levels, Kruskal-Wallis / ANOVA per variable, Hedges g or ε² with intervals,
4 SVG figures, all quality checks PASS. The bundled `examples/sample_case/expected/` holds
excerpts only and is labelled as a synthetic demo, not a formal case answer.
