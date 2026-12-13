# Limits, failure modes and what the skill refuses to do

## What a result from this skill can and cannot say

- It describes **the table it was given**. Two tables from the same study can disagree because
  of inclusion criteria, not because of biology.
- Group differences are **associations**. Nothing here identifies a causal effect; no
  randomisation, no adjustment for confounding beyond what the caller puts in the model.
- A 95% interval is about **the estimate** (a mean, a difference, a correlation), not about where
  95% of individuals fall, and not a posterior probability.
- A non-significant test means "the data are compatible with no difference at this sample size".
  It does not mean the groups are equivalent; the interval shows how large a difference is still
  compatible with the data.
- Effect-size benchmarks (small/medium/large) are conventions from Cohen's fields of study. They
  are printed as labels, and the report says the meaningful threshold has to come from the domain.

## Statistical limits

| area | limit | what the report does |
|-|-|-|
| normality at small n | D'Agostino-Pearson needs n ≥ 8 and has little power below ~20 | rank test by default, decision labelled "n too small to assess" |
| normality at large n | tests detect trivial departures at n > 5 000 | decision also looks at skew/kurtosis magnitude and n, and says so |
| variance homogeneity | Levene is sensitive to unequal shapes, not only unequal spreads | median-centred, and only used to pick Welch vs Student |
| rank tests | a significant rank test is a location/shape difference, not a mean difference | reported as a shift, with the Hodges-Lehmann estimate |
| multiple comparisons | Holm controls the family-wise error within the declared families | unadjusted p kept next to adjusted p; correlation sweep marked exploratory |
| post-hoc | pairwise tests after a non-significant omnibus are not licensed | they are omitted or clearly marked exploratory |
| bootstrap intervals | percentile intervals are approximate; skewed statistics need BCa | method named in every interval; skipped above the configured n with a note |
| effect-size intervals | large-sample approximations, not exact noncentral distributions | flagged as approximate |
| censored values | `<LOD` handled by exclusion from means, not by a censored-data model | count reported; a Tobit model is out of scope |
| repeated measures | no mixed models; only a single before/after pair per subject | multi-timepoint data is analysed as independent and the report warns |
| survival, counts, proportions | no Cox, no Poisson/negative binomial, no proportion tests beyond χ² | refused with a reason instead of approximated |
| units | taken from the header; a wrong header unit cannot be detected | unit printed in every table; caller must confirm |
| causal claims | none | limits section in every report says so |

## Failure modes and what happens

| situation | behaviour | status |
|-|-|-|
| file unreadable / empty | skipped, reason in `run_log.json`, other tables continue | `partial` |
| no usable table | `result.json` with errors, nothing invented | `failed` (exit 2) |
| duplicate IDs with conflicting values | first record kept, conflicts listed in `change_records` | completed |
| column with mixed units | excluded from analysis, `mixed_units_in_cells` issue | completed, `partial` if it was the only outcome |
| group with n < 2 or zero variance | contrast skipped with a reason; descriptives still reported | completed |
| all values missing in a column | column reported as empty, not analysed | completed |
| contract key not recognised | explicit `not_produced` entry, never a guess | `partial` |
| quality check fails (row accounting, CI containing estimate, p outside [0,1], missing artifact, unparseable SVG) | check named, status downgraded | `partial` |
| non-UTF-8 input | tries UTF-8-SIG, UTF-8, GB18030; records which one worked | completed |

## What the skill does not do

Sample-size or power calculation, meta-analysis, survival analysis, mixed-effects or GEE models,
multiple imputation, propensity weighting, causal graphs, machine-learning prediction, image or
signal processing, and any analysis that requires the raw individual-level data to leave the
machine. Those requests get a written "out of scope" rather than a plausible-looking number.

## Human confirmation points

Every report ends with a short list: confirm the unit and assay scale of the outcome, confirm
whether flagged extremes are data-entry errors, confirm the meaningful-difference threshold, and
confirm that the grouping variable means what its label says. These are the decisions the data
cannot make.
