# Decision log: how a test gets chosen, and what is written down

The skill never reports a p-value without the reason it was produced by that test. Each
outcome gets a row in the assumption table and an entry in `result.json.assumption_checks`.

## Order of decisions

1. **Is there a grouping variable?** From the data dictionary (`role: group`), else the column
   with the smallest number of levels among low-cardinality columns, else a table key shared
   with a lookup table. If none, the run falls back to correlation / regression and says so.
2. **Paired or independent?** A subject/ID column with two repeated measurements, or a
   before/after column pair named in the dictionary, sets paired. Otherwise independent.
3. **n per group.** Any group with n < 2 cannot enter a test; the outcome is reported as
   descriptive-only with the reason.
4. **Normality** per group, D'Agostino-Pearson, α = 0.05, only at n ≥ 8. A single failing group
   is enough to move the contrast to its rank counterpart — the test is about the whole set of
   groups, not the average.
5. **Variance homogeneity** (independent, normal case only), Brown-Forsythe Levene, α = 0.05.
   Failing it with 2 groups → Welch t; with k groups → Welch ANOVA.
6. **Multiplicity family.** All outcomes sharing the grouping variable form one Holm family;
   each outcome's pairwise post-hoc set forms another.
7. **Effect size** is chosen by design, not by result: g for 2 groups, η²/ω² for ANOVA, ε² for
   Kruskal-Wallis, rank-biserial/AUC for rank tests, d_z for paired, Cramér's V for tables.
8. **Sensitivity** re-runs the primary contrast without flagged outliers. If the test changes
   under that re-run, both rows are printed with their method names — the reader sees that the
   conclusion depends on the test choice as well as on the data.

## Example: the bundled dirty Iris table (151 data rows, 3 species)

| outcome | normality p per group | Levene p | decision | reported test |
|-|-|-|-|-|
| SepalLength | 0.959 / 2.2e-16 / 0.624 | 0.189 | one group non-normal | Kruskal-Wallis H = 114.45, ε² = 0.770 [0.721, 0.822] |
| SepalWidth | 0.079 / 0.0087 / 0.744 | 0.446 | one group non-normal | Kruskal-Wallis H = 66.51, ε² = 0.442 [0.334, 0.557] |
| PetalLength | 0.285 / 0.896 / 0.128 | 0.067 | all normal, variances compatible | one-way ANOVA F = 2322.34, η² = 0.970 [0.963, 0.977] |
| PetalWidth | 0.333 / <1e-16 / 0.197 | 0.476 | extreme value drives non-normality | Kruskal-Wallis H = 128.86, ε² = 0.869 [0.834, 0.891] |

Note the third row: the ANOVA is used because the diagnostics actually support it, not because
ANOVA is the default. Note the first row: a normal-looking setosa group does not rescue the
other two.

## What is deliberately not done

- No "test for everything and report the smallest p".
- No switching from Welch to Student after seeing that Student gives a smaller p.
- No transformation (log, rank) applied silently; transformations would have to be reported as
  a separate analysis, and the skill does not do them.
- No outlier removal in the primary analysis. The sensitivity table exists so the reader can
  see the difference, not so the skill can pick the nicer number.
- No post-hoc test when the omnibus test is not significant; the pairwise table is then marked
  as exploratory and unadjusted, or omitted.
- No p-value for a contrast whose n is below the configured minimum (default 3 per group);
  the report says "not estimable" instead.

## Reproducing a decision

`tests.csv` has one row per contrast: `outcome, method, statistic, df, p_value, p_adjusted, n,
effect_name, effect, ci_low, ci_high, decision_reason`. `result.json.assumption_checks`
carries the normality and Levene p-values that drove the branch. Given the same input and
`rules/analysis_rules.json`, the same branch is taken.
