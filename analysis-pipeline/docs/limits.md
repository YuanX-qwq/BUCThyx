# Limits and non-applicable cases

Stated up front, because a tool that guesses at a design it does not understand produces a confident wrong
answer, and a figure that hides a design flaw is worse than no figure.

## Designs it will not analyse correctly

| Design | Why not | What happens instead |
| --- | --- | --- |
| paired / repeated measures | the pipeline has no subject key and treats rows as independent | reported as an assumption violation if `case.json` declares a pairing the data cannot supply; do not read the p-value as paired |
| blocked / split-plot | group comparison ignores blocking structure | between-group tests are still computed, and the report says the design was reduced to independent groups |
| survival / time-to-event | no censoring support | `SCHEMA`/assay columns are described, not modelled |
| dose-response / regression with covariates | one primary comparison per outcome; no model selection | descriptives and a group test only |
| causal claims | no randomisation, no adjustment | the report says "association" and never "effect of" |

## Statistics it does not do

- **No multiple imputation.** Missing values are marked and excluded pairwise; the count is in the ledger and
  the loss is visible, but the estimates are not corrected for it.
- **No outlier deletion.** Outliers are flagged (robust rule) and kept; a reader can see which points moved the
  mean. Deleting them silently is the failure this pipeline is built to avoid.
- **No correction across separate outcome families.** Holm is applied within one outcome's group tests; treat
  different outcomes as separate questions, and say so.
- **No equivalence or non-inferiority testing.** A non-significant result is reported as "no evidence of a
  difference", never as "no difference".

## Assumptions worth checking before believing a p-value

Normality (Shapiro, with the small-sample caveat that it is underpowered below ~20 and over-sensitive above
~200), variance homogeneity (Levene; Welch is used when it fails, so the reported test may differ between two
outcomes in the same table), independence (cannot be tested from the data - it comes from how the data was
collected), and group sizes (a group with n < 3 yields no test, and the report says so).

## Figures

Millimetre canvas, embedded fonts, vector + 300 dpi preview, colour-blind-safe palette checked in grey. What
it will not do: multi-panel layouts beyond the four chosen comparisons, journal-specific templates (Elsevier /
Nature / IEEE column widths are configurable constants, not validated against a style file), 3-D anything,
dual axes (deliberately unsupported: two y-scales invite false crossings), or image post-processing.

## Inputs

One primary table per run is the intended case; several tables are supported, but the analysis picks the table
with the most numeric columns and reports the others descriptively. Files must be CSV/TSV/SQLite/XLSX —
Parquet, SAS, Stata and HDF5 are not read (no third-party dependency by design). Very wide tables (hundreds of
columns) are analysed on their first numeric columns only; the choice is recorded.

## Reproducibility boundary

Byte-identical output holds for the same input bytes, the same code and the same Python minor version, because
floating-point formatting and hash ordering can differ across versions. `provenance` in `result.json` records
the Python version and the code hash so a mismatch is diagnosable rather than mysterious.

## Not a substitute for

Domain judgement about whether the comparison is meaningful at all; a statistician, for anything with a
non-trivial design; and a human read of the figure before submission. The pipeline is built so that read is
fast and informed, not so that it can be skipped.
