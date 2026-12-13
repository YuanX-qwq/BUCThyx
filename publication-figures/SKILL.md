---
name: publication-figures
description: Turn a scientific data table (CSV/TSV/JSON/SQLite/XLSX, optionally several related tables) into a submission-ready figure through an auditable chain - clean, choose chart type with reasons, plan the encoding, write the caption, run 12 machine quality checks, export SVG (vector, millimetre canvas) plus a 300 dpi PNG, and record every decision in result.json / report.md. Use when the request is to plot research data for a paper, report or thesis and the figure must survive review without manual retouching ("画科研图", "出版级图表", "visualise this dataset", "make Figure 1").
---

# Publication figures

One command turns a data table into a figure whose every visual element can be traced back to a row of
the source table, plus the audit trail that lets someone else re-run it.

## When to use

Use it when all of these hold:

- there is a **table of observations** (rows = records, columns = variables), local file or inline;
- the deliverable is a **figure for a paper, report, poster or thesis**, not an interactive dashboard;
- someone may later ask "where did this number / this bar / this error bar come from".

Do not use it for: interactive dashboards, maps, networks, survival curves, structural diagrams,
microscopy image processing, or anything where the data are images rather than numbers. See
`docs/limits.md` for the full exclusion list and what to do instead.

## One command

```bash
python3 /skills/weekly-skill/scripts/figmake.py --input /input --output /app/output
```

- `--input` is a directory holding `case.json` and/or `task.md` plus the data files, or a single data file.
- `--output` is created if missing. Everything the case asked for lands there.
- Add `--width single|double` to force a journal column (single = 85 mm, double = 170 mm); by default the
  width follows the number of panels.
- Add `--verify --output <dir>` afterwards to recompute every plotted summary from the written cleaned table
  and compare it with what the figure claims (returns PASS/FAIL per group mean).

The command is deterministic: same input, same `result.json` (modulo the timestamp) and byte-identical SVG
and PNG. No network access, no third-party Python packages (stdlib + numpy/scipy only, both optional).

## What it writes

| File | Content |
| --- | --- |
| `result.json` | `case_id`, `status`, chart choice + reasons, encoding plan, caption, per-panel statistics, 12 quality checks, change records, joins, input hashes, uncertainty, limits, warnings, `output_contract` echo and `contract_mapping` |
| `figures/fig1.svg` | vector figure, canvas in millimetres, `<metadata>` block with the whole scene graph, each mark carrying `data-value` / `data-var` / `data-stat` / `data-row` / `data-axis` |
| `figures/fig1.png` | 300 dpi raster preview of the same scene (unless no TrueType font is available; then only SVG and a warning) |
| `cleaned_<table>.csv` | the table actually plotted, after unit stripping, missing-value handling and de-duplication |
| `figure_specs.json` | per-panel domain, range, ticks, tick labels, palette, mark count - the machine-readable twin of the drawing |
| `captions.md` | the caption plus the checks it satisfies |
| `report.md` | six sections: why this chart, encoding, caption, quality checks, data handling, reproduction |

`result.json` always echoes every key the case's `output_contract` asked for, and `contract_mapping`
records, for each requested key, which field satisfies it or why it could not be produced.

## How the chart type is chosen

`figplan.RULES` maps (analytic intent x data shape) to one chart plus the reasons for rejecting the
neighbours. The intent is read from the task text (Chinese and English keywords), the shape from the
parsed columns.

| Intent | Shape | Chart | Why (short) |
| --- | --- | --- | --- |
| comparison | numeric by group | box + strip | median/IQR plus raw points; at small n a bare box hides overlap |
| comparison | numeric by group, task asks for means | bar + 95% CI | only when a mean is the quantity of interest; bars start at zero |
| relationship | two numeric | scatter + OLS + 95% band | shows spread, leverage points and the fitted uncertainty |
| multivariate | >= 3 numeric | correlation heatmap | pairwise structure in one frame; variables capped at 12 |
| trend | numeric over date/time | line, series labelled in place | order is the information; a grouped bar would destroy it |
| distribution | one numeric | histogram | shape of one variable, bin width stated |
| composition | parts of a whole | stacked bar | position along a common baseline beats angle or area |
| counts | categorical only | sorted horizontal bar | rank and label stay readable; no colour needed |

Rejected everywhere, with the reason written into `result.json`: pie (angle and area are
misjudged, no zero baseline), radar (area grows with the square of the radius), dual y-axis
(the crossing point is an artefact of two arbitrary scales), 3-D anything, mean-only bars for a
distribution task.

## Encoding policy

- **Position and length first**, colour last: colour never carries a comparison that position could carry.
- Bars start at zero (`zero_baseline` check); points and lines may use a non-zero start but the axis is
  then flagged in `result.json` and the caption.
- Log scale only when the data span >= 2 decades or the task says so; ticks are decade ticks and the
  caption states "log scale".
- Palette is Okabe-Ito, checked for protanopia, deuteranopia, tritanopia and grayscale (CIE76 ΔE >= 8
  between every pair of colours that the reader must tell apart). Beyond four series no palette can hold
  both colour-vision and grayscale separation, so the rule switches to "colour + second channel"
  (marker shape or facet) and says so in `encoding.notes`.
- More than 8 categories do not go into one legend: they are sorted, the tail is grouped, or the panel is
  faceted. The cap lives in `rules/figure_rules.json` (`max_legend`).
- Heatmaps above 12 variables are refused rather than shrunk; cells above 100 are not annotated.

## Annotation and caption policy

The caption is generated, not appended by hand, and is required to contain: what is plotted, per-panel
letters, the sample size (`n = ...`), the units of every axis (or an explicit "no units" / "native scale"),
the definition of any error bar (95% confidence interval of the mean, not SD, not SE - whichever is used
must be named), the statistical test and its statistic, and the uncertainty that remains. A caption that
misses any of these slots fails `caption_complete`.

Extreme values beyond 3 IQR get their value printed next to the point (and the rule is written in the
caption), because an unlabelled outlier invites the reader to guess.

## Readability and export spec

- Canvas: single column 85 mm, double column 170 mm, height computed from the panel grid (never below
  36 mm per row); `canvas_size` check enforces the tolerance.
- Minimum type 5.5 pt, minimum stroke 0.25 pt at final size (`typography`, `stroke_minimum`).
- Fonts: a real TrueType face is embedded into the PNG; the SVG names a stack with CJK fallbacks so
  Chinese labels do not turn into boxes. If no font file is found the PNG step degrades to SVG-only and
  says so in `warnings` instead of silently drawing tofu.
- Vector first: the SVG is the deliverable, the PNG is the preview. Both come from the same scene graph,
  so they cannot drift apart.

## The 12 checks

`svg_parses`, `canvas_size`, `typography`, `stroke_minimum`, `mark_matches_data`, `tick_labels`,
`palette_separable`, `legend_matches_series`, `no_dual_axis`, `zero_baseline`, `caption_complete`,
`export_spec`. Each is computed from the file on disk, not from the in-memory scene: the SVG is parsed
back, every mark's `data-value` is projected through the recorded axis transform, and the residual must be
under 0.6 mm. A failing check is written with the mark id and the deviation, e.g.
`worst 12.75 mm on 'S4'`, so the fix is local. See `docs/checks.md` for the definition and the usual cause
of each failure.

## Status semantics

- `status: "success"` - a figure was produced and all checks passed.
- `status: "failed"` - no figure was produced; `errors` says what was missing (no table, no numeric column,
  unreadable file). A failed run still writes `result.json` with the reason and the list of files it looked at.
- Warnings never mask a failure: skipped inputs, relaxed checks and degraded exports are listed in
  `warnings` and `limits`.

## Limits

No inferential claim beyond what the task asked for; the statistics reported are descriptive plus the
group test the task named (Welch ANOVA / Kruskal-Wallis, with eta-squared or epsilon-squared, or Hedges g
for two groups, each with its 95% CI where defined). Those numbers also fill contract keys such as
`effect_sizes`, `confidence_intervals` and `interpretation`, so the table, the figure and the sentence a
reviewer reads cannot disagree. No paired designs, no survival, no mixed models, no maps. No PDF export
(print the SVG from a vector tool, or convert with `rsvg-convert`). If PIL or a TrueType font is missing,
only the SVG is produced. Details and the reason for each exclusion: `docs/limits.md`.

## Minimal example

```bash
# input/ holds case.json + a dirty CSV; output/ is empty
python3 scripts/figmake.py --input examples/sample_case --output /tmp/out
python3 scripts/figmake.py --verify --output /tmp/out
```

`examples/sample_case/expected_summary.json` records what the run should produce (chart, panel count,
check count, caption slots). It is a synthetic fixture for self-testing, not an official case result.

## Files

```
SKILL.md                 this file
scripts/figmake.py       CLI and orchestration
scripts/figplan.py       chart decision table and encoding plan
scripts/figio.py         readers, cleaning, joins, change records
scripts/charts.py        the chart primitives
scripts/scene.py         millimetre scene graph, SVG and PNG backends
scripts/palette.py       Okabe-Ito, CIE76 dE, CVD simulation, grayscale
scripts/figqc.py         the 12 checks, read back from the SVG
scripts/statlib*.py      group tests, effect sizes, CIs
rules/figure_rules.json  thresholds, column widths, type sizes, policies
docs/                    chart selection, encoding, annotation, export, checks, limits
examples/sample_case/    synthetic fixture with expected summary
```
