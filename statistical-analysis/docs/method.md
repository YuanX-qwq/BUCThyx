# Method notes

Everything below is implemented in `scripts/statlib.py` (distributions, descriptives,
normality, Levene), `scripts/statlib_tests.py` (tests, effect sizes, resampling, OLS) and
`scripts/pipeline.py` (cleaning, decision logic). `scripts/crosscheck.py` compares the numbers
with SciPy on random data; the last run is in `docs/crosscheck-report.txt`.

## Distributions

Normal CDF via `erf`; normal quantile via Acklam's rational approximation (|rel. err| < 1.2e-9);
Student t CDF through the regularised incomplete beta (continued fraction, Numerical Recipes
§6.4); F and χ² tails from the same beta / incomplete-gamma routines; t quantiles by bisection
on the CDF (monotone, no series truncation). These are the only special functions needed.

## Normality

D'Agostino-Pearson omnibus K²: skewness and kurtosis are each standardised with the
Anscombe-Glynn / D'Agostino transformations, the two z-scores are squared and summed, and the
sum is referred to χ² with 2 df. Requires n ≥ 8. It matches `scipy.stats.normaltest` to 4e-16
on random samples of n = 8…400.

Why not Shapiro-Wilk: a hand-written W needs Royston's weight table and endpoint polynomials,
and small deviations in those weights move W by ~0.02, which changes p-values near the
threshold. Rather than ship a number that disagrees with every reference implementation, the
skill uses a test it can reproduce exactly, and says so in the report. At n < 8 no normality
test has useful power, so the decision defaults to the rank-based test instead of pretending.

## Variance homogeneity

Brown-Forsythe Levene: absolute deviations from each group median, one-way ANOVA on those
deviations. Median centring makes it robust to skew, unlike the mean-centred original. It
matches `scipy.stats.levene(center="median")` to 3e-15.

## Tests

- Welch t: difference of means over the Welch standard error, Welch-Satterthwaite df,
  two-sided p from the t CDF; CI on the difference uses the same df.
- Student t: pooled variance, n1+n2-2 df, used only when the equality of variances is
  supported *and* the design calls for it.
- Paired t: on within-pair differences, n-1 df.
- Mann-Whitney U: mid-ranks, tie-corrected variance `n1n2/12 · ((N+1) − Σ(t³−t)/(N(N−1)))`,
  continuity correction 0.5, normal approximation. Reports U, AUC = U/(n1n2) and
  rank-biserial r = 2U/(n1n2) − 1.
- Hodges-Lehmann shift: median of all pairwise differences. Exact enumeration up to 200 000
  pairs; above that the same quantity is found by bisection on the Mann-Whitney counting
  function (60 iterations, O((n1+n2) log n) each), so 7 000 × 7 000 does not materialise 49 M
  differences.
- Wilcoxon signed-rank: zeros dropped, mid-ranks on |d|, tie-corrected variance, continuity
  correction, normal approximation; matched-pairs rank-biserial = 4W⁺/(n(n+1)) − 1.
- One-way ANOVA: standard sums of squares; η² = SSB/SST, ω² = (SSB − (k−1)MSW)/(SST + MSW).
- Welch ANOVA: weight w_i = n_i/s_i², F = Σw(m−m̄)²/(k−1) divided by the Welch correction,
  df from the same λ.
- Kruskal-Wallis: tie-corrected H, χ² with k−1 df, ε² = (H − k + 1)/(n − k).
- χ²: Pearson statistic on the contingency table, Yates continuity correction for 2×2,
  Cramér's V = √(χ²/(n·min(r−1,c−1))). Fisher exact for 2×2 when the smallest expected count
  is below 5, two-sided by summing tables no more likely than the observed one.
- Pearson r with Fisher-z CI; Spearman ρ with t-approximation p and Fisher-z CI on ρ
  (approximate, flagged as such).
- OLS: slope/intercept with residual df, t interval on the slope, R², adjusted R², residual
  RMSE, residual normality check. Multiple OLS by normal equations with a Gauss-Jordan inverse;
  a singular design returns an explicit collinearity error instead of arbitrary coefficients.

## Effect sizes and intervals

| quantity | estimator | interval |
|-|-|-|
| standardised mean difference | Hedges g = d·J, J = 1 − 3/(4(n1+n2) − 9) | normal approximation with var = (n1+n2)/(n1n2) + g²/(2(n1+n2)) |
| mean difference | Welch | t interval, Welch df |
| median difference | Hodges-Lehmann | percentile bootstrap (omitted above n=5000, stated) |
| ANOVA explained variance | η², ω² | percentile bootstrap within groups (omitted above n=3000, stated) |
| rank explained variance | ε² | percentile bootstrap within groups |
| association (categorical) | Cramér's V | percentile bootstrap over cell counts |
| linear association | r, ρ | Fisher z |
| regression | slope, R² | t interval; R² reported with residual RMSE |

Intervals are 95%, two-sided. None of them is a prediction interval for individuals; the
report says this explicitly.

## Multiplicity

Holm-Bonferroni, applied twice per table: once across all outcomes tested against the same
grouping variable, once within each outcome's post-hoc pair set. Unadjusted p is kept next to
the adjusted p so a reader can see what changed. The correlation sweep is explicitly labelled
exploratory and not adjusted.

## Resampling

`random.Random(seed)` with seed 20240101, percentile intervals at 2.5/97.5, B = 2000 scaled by
`max(200, 400000/n)` so runtime stays bounded, and skipped with a written note above the size
limits in the table. Same input, same seed, same output.

## References

- Royston, P. (1995). Remark AS R94: a remark on Algorithm AS 181, the W-test for normality.
- D'Agostino, R. et al. (1990). A suggestion for using powerful and informative tests of normality.
- Anscombe & Glynn (1983). Distribution of the kurtosis statistic for normal samples.
- Welch, B. L. (1951). On the comparison of several mean values: an alternative approach.
- Hollander & Wolfe (1999). Nonparametric Statistical Methods (HL estimator, rank-biserial).
- Hedges, L. V. (1981). Distribution theory for Glass's estimator of effect size.
- Holm, S. (1979). A simple sequentially rejective multiple test procedure.
- Cohen, J. (1988). Statistical Power Analysis (benchmark magnitudes, used only as labels).
