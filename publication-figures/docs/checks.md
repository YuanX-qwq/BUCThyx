# The twelve checks

Every check runs on the files that were written, not on the in-memory scene. A check that cannot run is
reported as `FAIL` with a reason, never skipped silently. `result.json` carries the check list with a
detail string, and any failure names the offending mark or slot.

| # | Check | What it proves | Typical failure and fix |
| --- | --- | --- | --- |
| 1 | `svg_parses` | the file is well-formed XML that an arbitrary consumer can open | unescaped `&` or a stray `<` in a label -> escape at write time |
| 2 | `canvas_size` | width matches the declared column preset within 0.6 mm, height >= the panel minimum | a panel grown past the canvas -> recompute height |
| 3 | `typography` | no text below 5.5 pt after scaling; no text outside the canvas | a long category label -> shorten or wrap |
| 4 | `stroke_minimum` | no stroke below 0.25 pt | hairline grid at 0.1 pt -> raise to 0.25 |
| 5 | `mark_matches_data` | each mark carries `data-value`, is re-projected through the recorded axis transform, and lands within **0.6 mm** of where the data put it | a bar built from a mean while the axis is log -> build from the transform, not from pixels |
| 6 | `tick_labels` | every numeric tick has a label that parses and is monotonic; category ticks are counted, not failed | a tick formatted through a `None` formatter prints "None" -> pass the formatter only on log axes |
| 7 | `palette_separable` | minimum pairwise ΔE >= 8 under normal vision, three dichromacies, and grayscale (grayscale required up to 4 series) | tab10 red/green at 5.8 -> switch to Okabe-Ito |
| 8 | `legend_matches_series` | the legend entries are exactly the series that were drawn | a stale legend after filtering one group -> rebuild from the series list |
| 9 | `no_dual_axis` | the figure does not contain two y scales | a request for "both units on one plot" -> two panels |
| 10 | `zero_baseline` | bar length starts at 0 on the value axis (x for horizontal bars) | a truncated axis that doubles the apparent difference |
| 11 | `caption_complete` | the caption has all seven slots: what, panels, n, units, error definition, method, uncertainty | "error bars: SD" missing -> generate from `statistics` |
| 12 | `export_spec` | vector present, raster at >= 300 dpi from the same scene, font named or degradation reported | no font on the box -> SVG-only plus a warning |

## Why read back from the file

A drawing library happily produces a "correct" scene that the exporter then mangles: a clip path that cuts
a panel, a transform that flips a scale, a text anchor that pushes a label off-canvas. Check 5 is the one
that catches all of these, because it does not trust the scene - it reads `data-value` from each mark in the
SVG, applies the axis transform recorded in `<metadata>`, and compares with the drawn position. The
tolerance is 0.6 mm, about two line widths at 300 dpi, which is larger than rounding but far below any
visual error a reader could see.

`--verify` closes the other half of the loop: it re-reads `cleaned_*.csv`, recomputes every group mean
reported in `statistics`, and compares value and n. It covers four shapes: group summaries (mean and n per
group), a single-variable median, a regression (Pearson r between the two plotted columns), and a
correlation matrix (every pair in the first three off-diagonals of each row). Status is `PASS`, `FAIL`, or
`not_applicable` when the figure carries nothing recomputable (a line chart or a count bar) - in that case
the marks are still covered by `mark_matches_data`, and the tool says so instead of claiming a pass.
Figure-vs-table and table-vs-claim are then both covered.

## Interpreting a failure

`result.json` keeps `status` at `success` only if all twelve pass. A single failure means the figure is
still written (so a human can look at it) but `status` becomes `failed` for that run and the failing check
is quoted in `report.md`. The philosophy: a figure with a known defect is worse than no figure only if the
defect is hidden; here it is printed.
