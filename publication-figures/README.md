# publication-figures

A Skill that turns a research data table into a submission-ready figure, with the whole chain checked by
machine: clean -> choose chart type with written reasons -> plan the encoding -> generate the caption ->
12 quality checks read back from the exported file -> SVG (mm canvas) + 300 dpi PNG -> `result.json` /
`report.md` audit trail.

Built for the Agentic Science Playground topic **科研数据可视化** (challenge-9562cc8d).

## Why it exists

The usual failure of a plotting agent is not an ugly figure - it is a figure that looks fine and is wrong:
a pie for unordered categories, a time series as grouped bars, a truncated axis that doubles a difference,
a palette that collapses in grayscale, error bars with no stated definition, a PNG at 96 dpi, and no record
of how the data were cleaned. Every one of those defects survives a visual inspection. This skill makes each
of them a **check with a numeric threshold**, computed from the exported file rather than from the drawing
code, and prints the verdict into `result.json`.

## Quick start

```bash
python3 scripts/figmake.py --input examples/sample_case --output /tmp/out
python3 scripts/figmake.py --verify --output /tmp/out   # recompute means from the cleaned table
```

Input: a directory containing `case.json` and/or `task.md` plus CSV/TSV/JSON/SQLite/XLSX files.
Output: figure, cleaned table, specs, captions, report, `result.json`.

Requirements: Python 3.9+. No third-party packages required; `numpy`/`scipy` are used when present, and
`PIL` only for the PNG preview (without it the run emits SVG only and says so).

## What is checked

`svg_parses`, `canvas_size`, `typography`, `stroke_minimum`, `mark_matches_data`, `tick_labels`,
`palette_separable`, `legend_matches_series`, `no_dual_axis`, `zero_baseline`, `caption_complete`,
`export_spec`. The interesting one is `mark_matches_data`: every mark in the SVG carries its source value,
and the check re-projects that value through the recorded axis transform, demanding agreement within 0.6 mm.
See `docs/checks.md`.

## Evidence (local, reproducible)

| Fixture | Shape | Chart chosen | Checks |
| --- | --- | --- | --- |
| iris, dirty (152 rows) | numeric by 3 groups | box + strip, 2x2 | 12/12 |
| wine (SQLite, 2 tables joined) | numeric by cultivar | box + strip, 4 panels | 12/12 |
| concrete (1030 rows, 198 complete pairs) | numeric pair | scatter + OLS + 95% band | 12/12 |
| 9-variable matrix | many numeric | correlation heatmap | 12/12 |
| 2 sites x 6 days | time series | line, labelled in place | 12/12 |
| 20k rows | numeric by group | box + strip | 12/12, 4.8 s |
| categorical only | counts | sorted horizontal bar | 12/12 |
| GB18030 Chinese headers | numeric by group | box + strip | 12/12 |
| duplicate rows | numeric by group | box + strip | 12/12 |
| inline CSV inside `case.json` | numeric by 3 groups | box + strip | 12/12 |
| one variable, shape question | single numeric | histogram | 12/12 |
| empty case | - | refused, `status: failed` with reason | - |

Determinism: two runs of the same input produce byte-identical `fig1.svg` and `fig1.png` and an identical
`result.json` apart from the timestamp. Palette: Okabe-Ito holds min ΔE 26.3 (protan), 15.1 (deutan),
14.2 (tritan) on five colours, where the default tab10 cycle reaches 5.8 / 14.0 / 1.1 in grayscale.

## Layout

```
SKILL.md                 the Skill contract (frontmatter, one command, policies)
scripts/                 engine: figmake, figplan, figio, charts, scene, palette, figqc, statlib
rules/figure_rules.json  thresholds and journal presets
docs/                    chart-selection, encoding, annotation, export, checks, limits
examples/sample_case/    synthetic fixture + expected summary (not an official result)
```

## Boundaries

No pie/radar/3-D/dual-axis, no paired or survival designs, no maps or networks, no PDF export, at most 12
variables per matrix and 8 legend categories per panel. Full list and the reasoning: `docs/limits.md`.

## License

MIT for the code; the fixtures are synthetic and carry no third-party data.
