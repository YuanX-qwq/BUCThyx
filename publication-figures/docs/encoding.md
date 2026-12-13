# Encoding

Encoding is decided before anything is drawn and written into `result.json` (`encoding`), so the mapping
from data to visual channel can be audited without reading the code.

## Channel order

1. **Position on a common scale** - comparisons, trends, anything the reader must quantify.
2. **Length from a shared baseline** - part-to-whole, counts.
3. **Colour hue** - identity only, never magnitude, never the only carrier of a comparison.
4. **Shape** - a second identity channel when colour is already used (marker shape per series).
5. **Facet** - the escape hatch when categories exceed the legend budget; a facet keeps every panel on
   the same scale, a second y-axis does not.

Size (area) and angle are not used. Area exaggerates, and angle cannot be read back to a value.

## Colour

The palette is Okabe-Ito, a colour-vision-deficiency-safe qualitative set. Each assignment is checked:

- colours are converted sRGB -> CIELAB, and every pair that the reader must tell apart is measured with
  CIE76 ΔE;
- the same pair is measured again through three simulated dichromacies (Brettel 1997 matrices for
  protanopia, deuteranopia, tritanopia) and in grayscale (L\* difference);
- the minimum pairwise distance across the applicable modes must reach **8** (`palette_separable`).

Measured on the first five colours: Okabe-Ito min ΔE = 26.3 protan, 15.1 deutan, 14.2 tritan; the default
cycle of the most common Python plotting stack (tab10) reaches only 5.8 under protanopia and 1.1 in
grayscale, which is why "it looks fine on my screen" is not a check.

Grayscale separation cannot be held beyond four series by any palette; the rule then requires a second
channel (marker shape) or a facet, and the check reports `grayscale relaxed: >4 series` rather than
pretending the figure is print-safe.

Sequential data use a perceptually ordered ramp (viridis-like); diverging data use a ramp with a neutral
midpoint at zero and symmetric limits (e.g. -1..1 for a correlation).

## Axes

- **Bars start at zero.** `zero_baseline` fails otherwise; the only exception is a bar whose axis is
  explicitly declared `zero_axis: false` and whose caption states the truncation.
- **Log scale** is chosen automatically when the data span >= 2 decades, or when the task says log; ticks
  become decade ticks and the caption states "log scale". A log axis is never silently drawn as linear.
- **Units** come from the header (`PetalLength (cm)`) or from the data dictionary, are stripped from the
  column name and re-attached to the axis title as `PetalLength (cm)`; `m3` is normalised to `m³`.
- **No dual y-axis.** If two quantities with different units must be shown, they get two panels sharing the
  x axis.

## Categories and legends

`max_legend` is 8. Above that the categories are sorted by the outcome, the tail is collapsed into "other"
with its count stated, or the figure is faceted. Colour is never the only difference between series: the
legend in the SVG is generated from the same series list that drew the marks, and `legend_matches_series`
compares the two sets.

## Heatmaps

Up to 12 variables, square cells, the colour bar labelled with its statistic, and every cell annotated
when the grid is at most 100 cells (values at 5.5 pt, the minimum type size). The variable order is the
dictionary order, not clustered: clustering would reorder the labels and invite a grouping claim the data
have not been tested for. A correlation matrix also sets `diverging`, symmetric limits and the note
"association, not causation" in the caption.

## Encoding is recorded, not implied

`encoding` in `result.json` lists x, y, colour, shape, facet, size, the palette name and any notes about
overflow or relaxation. If a channel is `null`, nothing encodes it - a reviewer can check that colour is
not doing work that position already does.
