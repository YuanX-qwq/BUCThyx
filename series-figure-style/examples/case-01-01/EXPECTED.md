# Example case `01-01` (two-figure series)

A two-figure protocol series that is deliberately inconsistent: the source
figures use different corner radii (14 vs 3), different fills (`#4C78A8` vs
`#2F6FB2`, plus a green third node), different fonts (Arial vs Times New Roman),
different text sizes, different stroke weights (1.2 vs 2.6) and two different
arrowheads (solid vs open).

## Run it

```bash
python3 scripts/serieskit.py run \
  --input  examples/case-01-01 \
  --output /tmp/01-01
```

## What a correct run produces

`reports/verification.json` — `fail: 0`, all checks `pass`:

| check | expected |
| --- | --- |
| `style.palette.series_a/b` | every paint is a palette role |
| `style.font.series_a/b` | one family (`Inter, "DejaVu Sans", Arial, …`) |
| `style.stroke.series_a/b` | one stroke width (`1.5`) |
| `style.arrowhead.series_a/b` | `solid` |
| `series.typography` | same size per semantic role in both figures |
| `series.palette` / `series.canvas` | shared palette, shared 1200×700 canvas |
| `content.text.series_a/b` | 5/5 labels preserved |
| `content.nodes.series_a/b` | 3 objects each |
| `content.layout.series_a/b` | content box delta 0.0000 |
| `deliverable.files.series_a/b` | SVG + PNG present |

`config/style.lock.json` — one `accent`, the derived categories, the size map
(`sizes_by_figure`), the stroke map and the arrowhead spec.

`config/assets_map.json` — empty `assets` here (the case ships no asset map),
still written so the contract field exists.

`result.json` — `case_id: "01-01"`, the five contract fields filled,
`status: "ok"`, `contract.missing_fields: []`.

## What it should *not* do

* move a node — the layout check would fail;
* make the green third node the same colour as the others *and* lose the
  distinction: the dominant colour becomes `accent`, the green node keeps its own
  hue (harmonised lightness/chroma) as `accent_2`;
* drop the caption `T065 isolate, three technical replicates` — the label
  multiset must survive verbatim.

## Notes

* No PNG is committed here (the package is text-only); it is produced at run
  time by whichever rasteriser the runtime provides.
* The same fixture is exercised by `scripts/selftest.py`, which asserts the
  numbers above.
