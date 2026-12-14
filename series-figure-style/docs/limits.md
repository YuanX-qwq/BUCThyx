# Limits, failure modes and how to recover

## Where the skill is strong

* 2–8 related vector schematic figures (workflow / protocol / composition
  diagrams) that must look like one series.
* Cases that provide a style sheet, an asset map (icons that must be redrawn
  identically), or a terminology list.
* Editable SVG is an acceptable (or required) deliverable.

## Known limits

| limit | why | what to do |
| --- | --- | --- |
| Raster source figures (`png`, `jpg`) | pixels cannot be restyled as vectors | §9 of `SKILL.md`: render with the image model using the lock, mark the figure as model-generated in `result.json.notes` |
| Raster images *inside* an SVG (`<image>`) | preserved untouched, cannot be palette-mapped | report it; the rest of the figure is still unified |
| Dense journal multipanel figures | hundreds of tick labels; rank mapping may flatten a level | acceptable for consistency, but review the type ladder in `reports/plan.json` |
| Objects without any id, class or caption | no signal to bind the asset to | add `id`/`data-asset` to the group (see `docs/checks.md`) |
| Hand-coloured semantic text | colour is reduced to roles | flag the node with `class="warning"` (or `error`/`alert`) to keep `signal`, or accept the role colour |
| Two figures that legitimately encode *different* categories with their dominant colour | the dominant colour is unified to `accent` | put the semantic colour in the style sheet as `signal`/`accent_2`, or accept the unified accent |

## Failure modes seen in practice

1. **No rasteriser.** `cairosvg`, `rsvg-convert`, `inkscape`, ImageMagick and
   Chrome are all absent and Pillow is missing. Output: SVG only, `notes`
   explains it. On a science image Python + Pillow usually exists.
2. **Unreadable `case.json`.** The run falls back to discovery (folder scan) and
   records `case.json not found; using discovered defaults`. Figures are still
   processed; `result.json.contract.source` says `defaults`.
3. **`assets_map.json` in an unexpected shape.** Unknown fields are ignored and
   the entries that do carry a file are used; warnings land in
   `reports/plan.json.warnings` and `result.json.notes`.
4. **Duplicate figure stems** (`series.svg` in two folders). Ids are
   disambiguated (`series`, `series-2`) so files never overwrite each other.
5. **Canvas mismatch.** If one figure is 1600×900 and the series canvas is
   1200×700, the content is uniformly scaled and centred. Aspect ratio inside
   the figure is preserved; text may become slightly larger/smaller relative to
   the canvas, which is reported in `reports/verification.json.metrics`.
6. **Everything "fails" because the style sheet is empty.** With no palette and
   no font the skill derives both from the figures themselves (dominant colour,
   most common family) — a coherent series, but not necessarily the brand look.

## Deliberate non-goals

* generating new scientific content, new data series or new panels;
* "de-AI-ifying" a figure or imitating a specific journal's house style beyond
  what the style sheet specifies;
* redrawing a raster figure with a generative model when a vector source exists.
