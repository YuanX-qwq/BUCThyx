# Changelog

## 1.0.0 - 2026-12-13

First complete version, written for Agentic Science Playground `challenge-9562cc8d` (科研数据可视化).

### Engine

- Millimetre scene graph with two backends: SVG (vector, `width`/`height` in mm, `viewBox` in mm,
  `<metadata>` holding the scene) and 300 dpi PNG rendered from the same coordinates.
- Chart primitives: box + strip (jittered points, 1.5 IQR whiskers, labelled extreme values), bar + 95% CI,
  scatter + OLS + mean-response confidence band, correlation heatmap with colour bar, line series labelled
  in place, histogram, stacked bar, sorted count bar.
- Chart selection as a data table (intent x shape -> chart) with the reason for the choice and for every
  rejected alternative; bilingual intent detection.
- Encoding plan written to `result.json`: x, y, colour, shape, facet, palette, overflow notes.
- Cleaning: header units stripped and re-attached to axis titles, sentinels and unparsable tokens to
  missing with per-cell change records, exact duplicate rows counted and removed, decimal commas and
  thousands separators normalised, unit-in-cell reconciled, multi-table left join with match rate.
- Readers: CSV/TSV/JSON/SQLite/XLSX, plus tables embedded in `case.json` (list of objects, dict of columns,
  or raw CSV text) and files referenced from `case.json.inputs`.
- Caption generated from the same statistics that drew the marks; seven required slots.
- 12 quality checks read back from the exported SVG; `--verify` re-derives group means and medians from the
  cleaned table.

### Fixes found by self-testing

- y axis drawn on top with "None" tick labels when the panel range was inverted.
- tick formatter leaking `None` on linear axes.
- bar and box widths expressed in data units, collapsing to black bars at 7 mm.
- PNG stroke widths multiplied by the mm-per-point factor, blurring boxes into blocks.
- 2x2 grid 74 mm tall (18.5 mm per panel), raised to 114 mm.
- duplicated unit in axis titles (`SepalLength (cm) (cm)`).
- two SQLite tables not joined because the key column was classified as numeric, then the dimension table
  dropped for having no numeric column.
- wine case plotted as a scatter because no rule matched two categorical factors.
- group order `cultivar_1 / cultivar_3 / cultivar_2`; now natural sort.
- palette check failing box plots whose colour was redundant (position already encoded the group); palette
  is now registered only when colour carries identity.
- horizontal count bars not checked because `data-axis` was dropped by the SVG writer.
- histogram marks projected through the x axis, giving a 129 mm "error"; bars now declare the value axis.
- a numeric column containing `masked` crashed the histogram; unparsable tokens now become missing with a
  change record.
- inline CSV inside `case.json` was ignored, so a valid case fell back to a single-variable histogram.
- "compare ... distribution" chose distribution; comparison now takes precedence over distribution.
- grayscale palette criterion applied to 5+ series, where no palette can satisfy it; relaxed with a written
  reason and a required second channel.

### Known limits

No paired designs, survival, mixed models, maps, networks, PDF/EPS export; at most 12 matrix variables and
8 legend categories; official Playground datasets for this challenge were empty, so verification used public
and synthetic fixtures.
