# Reusing the style lock

The point of the lock is that "unify" happens once and "add another figure"
happens later without re-deciding anything.

## Add a new figure to an existing series

```bash
python3 scripts/serieskit.py extend \
  --style  /app/output/config/style.lock.json \
  --assets /app/output/config/assets_map.json \
  --figure /input/inputs/series/series_d.svg \
  --figure-id series_d \
  --output /app/output
```

What happens:

1. the existing lock supplies palette roles, type ladder, stroke, radius,
   arrowhead and canvas — no new decisions;
2. the asset map supplies the canonical `<symbol>` markup (embedded, so the
   original asset files are not needed);
3. new objects are matched by `id`/`data-asset`/label; colours that the lock has
   never seen are snapped to the nearest role and appended to
   `style.lock.json.maps.colors` (the lock learns, deterministically);
4. the figure is written to `figures/<figure-id>.svg` (+ PNG) and the caller can
   append it to the series.

## Replace a figure

Render with the same `--figure-id` and overwrite the file. Because the lock is
unchanged, the replacement is visually identical to its siblings.

## Version a series

Keep `config/style.lock.json` under version control. Any later change to
`palette`, `type_scale`, `stroke`, `radius` or `arrowhead` re-renders the whole
series coherently:

```bash
python3 scripts/serieskit.py apply \
  --style config/style.lock.json \
  --assets config/assets_map.json \
  --output figures/ \
  inputs/series/*.svg
```

(`apply` is the restyle-only pass: no raster, no verification, no result.json —
useful while iterating.)

## Hand the lock to another tool

`style.lock.json` is plain JSON:

* `palette` – role → hex (feed straight into a matplotlib/seaborn theme);
* `type_scale` – role → px;
* `stroke` / `radius` / `arrowhead` – design tokens;
* `maps.colors` – every source colour seen so far → role (an audit trail and a
  deterministic cache);
* `rules` – the human-readable version of the same decisions.

`assets_map.json` is also plain JSON: per object it carries the source file and
hash, the canonical `<symbol>` markup, its geometry hash, and every placement
(`figure, x, y, w, h, how`). That is enough to rebuild the series in another
renderer without re-deriving the mapping.
