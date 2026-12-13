# Limits and exclusions

Written so a reader can decide in advance whether this skill fits, and so a failed case is attributable to a
stated boundary rather than to a mystery.

## Data shapes it handles

- one table, or several tables joined on a shared key column (the join and its match rate are recorded);
- CSV, TSV, JSON (list of objects or dict of columns), SQLite (every table scanned, related ones joined),
  XLSX (first sheet with a header row);
- encodings UTF-8, UTF-8-BOM, GB18030, and a Latin-1 last resort; the choice is recorded per file;
- numeric columns detectable through thousands separators, unit suffixes, `n.d.`/`NA`/`-`/`-999` sentinels.

## What it will not do

| Not supported | Why | What to do instead |
| --- | --- | --- |
| pie, radar, 3-D, dual axis, word cloud | each one's failure mode is invisible in the rendered image | position/length encodings, facets |
| paired / repeated-measures designs | the group tests here assume independent groups | a model with a subject term, outside this skill |
| survival, dose-response, mixed models | different inferential machinery | dedicated R/Python packages |
| maps, networks, phylogenies | not a table-of-observations problem | domain tools |
| interactive or animated output | the deliverable is a static journal figure | a dashboard tool |
| PDF/EPS export | no vector writer in the stdlib | convert the SVG (`rsvg-convert -f pdf`, Illustrator) |
| >12 variables in one matrix | cells fall below the readable marker size | select variables by hypothesis, or facet |
| >8 legend categories in one panel | legend becomes a lookup table | sort, group the tail, or facet |
| images as data | the pipeline is numeric | image analysis tools |

## Statistics reported

Descriptive: n, mean, SD, median, IQR, min/max, missing count, de-duplicated count. Group inference: Welch
ANOVA or Kruskal-Wallis as chosen by normality and variance checks, with eta-squared or epsilon-squared and
the 95% CI of each group mean. Nothing else is claimed; `uncertainty` lists what the figure cannot settle
(grouping not tested, association not causation, a relaxed check) and `limits` lists what was skipped.

## Environment degradation

- No PIL -> SVG only, `export_spec` records `raster: none` and `warnings` says so.
- No TrueType font -> PNG skipped rather than drawn with a bitmap fallback (which would corrupt glyph shapes).
- No numpy/scipy -> the pure-Python statistical fallbacks are used; results are identical to 1e-9, verified
  against SciPy on the bundled fixtures.
- No network at any point; the skill never fetches data or fonts.

## Honest scope statement

This is a figure-production skill with a machine-checkable chain, not a statistics package and not a
typesetting system. It guarantees that what is drawn matches the table and that the caption matches the
drawing. It cannot guarantee that the *right* test was chosen for a design it was not told about, that the
data are free of selection bias, or that a journal's house style (font, abbreviation list) is satisfied -
those remain human decisions, and the `limits` / `uncertainty` blocks exist to make them visible.
