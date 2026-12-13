# Annotation and caption

A caption has to work as a standalone unit: a reader who sees the figure and the caption, torn out of the
paper, must be able to say what was measured, on how many units, in what units, with what the error bars
are, and what test produced the p-values. The generator fills seven slots and `caption_complete` refuses a
caption with an empty slot.

## The seven slots

1. **What is plotted** - "Distribution of PetalLength ... across species groups", naming the variables and
   the grouping, in the order the panels appear.
2. **Panel letters** - `(a) ... (b) ...`, one clause per panel, each naming its outcome and its grouping.
   A single-panel figure omits the letters instead of writing a lone "(a)".
3. **Sample size** - total records and per-group n, e.g. `n = 150 records; n = 49, 50, 50 per group`.
   After de-duplication this is the number actually plotted, not the number in the raw file.
4. **Units** - each axis title carries its unit in parentheses; when a variable is dimensionless the
   caption says "no units" or "native scale" explicitly, because silence reads as an oversight.
5. **Error / spread definition** - "boxes show median and IQR, whiskers extend to 1.5 x IQR, each dot is one
   observation" or "error bars are the 95% confidence interval of the mean (not SD, not SE)". Bars without
   a stated error definition fail the check.
6. **Method and statistic** - the test, the statistic and the p-value per panel, plus the effect size when
   the task asked for a comparison: `one-way ANOVA F = 2322.34, eta-squared = 0.970`.
7. **Remaining uncertainty** - the caption or `uncertainty` block states what the figure cannot settle:
   grouping not tested for, association not causation, an outlier kept and labelled, a relaxed check.

## In-figure annotation rules

- Extreme values beyond 3 x IQR are labelled with their value next to the point, and the rule appears in
  the caption. An unlabelled outlier invites the reader to guess whether it is real or a typo.
- Series in a line chart are labelled at their right end instead of a legend when there are few enough
  series that the labels do not collide; the label carries the series name, colour is redundant.
- Correlation cells carry their value when the grid is small, so no reader has to sample a colour ramp by eye.
- Axis titles carry units; tick labels carry the number only, and use a plain minus sign that cannot be
  confused with the colour-bar tick marks.
- No title inside the canvas. Journals typeset titles; a title in the artwork duplicates the caption and
  gets clipped at column width.

## Why the caption is generated

A hand-written caption drifts from the figure the moment a panel is reordered or a filter changes. Here the
caption is built from the same `statistics` block that drew the marks, so `n`, the test name, the statistic
and the units cannot disagree with the image. `captions.md` stores the final text next to the list of slots
it satisfies, which is also the audit record.
