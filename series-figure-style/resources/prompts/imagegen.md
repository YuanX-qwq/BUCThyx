# Prompt template: image-model fallback

Use this **only** when §9 of `SKILL.md` applies: a source figure is raster, or
the case explicitly requires a generatively rendered raster image. Do not use it
to redraw a figure that already exists as vector — the vector pass is
deterministic and content-safe, pixel generation is not.

Fill the placeholders from `config/style.lock.json` and
`config/assets_map.json` (they contain the exact hex values and the object
list). Keep the numbering; the constraints matter more than the wording.

---

You are restyling one figure so it matches an existing figure series. Do not
invent, add, remove or reinterpret any scientific content.

**Canvas** {CANVAS_W}×{CANVAS_H} px, margin {MARGIN} px, pure white background.

**Objects to draw** (exact count, exact labels, exact values):

| # | object | drawing rule | label (verbatim) | count |
|---|--------|--------------|------------------|-------|
| 1 | {OBJECT_1} | {CANONICAL_DESCRIPTION_1} | {LABEL_1} | {N_1} |
| 2 | {OBJECT_2} | {CANONICAL_DESCRIPTION_2} | {LABEL_2} | {N_2} |

**Palette** (use these exact values, nothing else):
- background {SURFACE}, panels {PANEL}, rules {RULE}
- primary object fill {ACCENT}, its outline {INK}
- secondary object fill {ACCENT_SOFT}
- text {INK} for titles and labels, {INK_MUTED} for captions
- warnings only, if present in the source: {SIGNAL}

**Typography**: one family, {FONT_STACK}. Sizes: title {TITLE} px, subtitle
{SUBTITLE} px, label {LABEL} px, caption {CAPTION} px. Titles weight 600,
everything else 400.

**Line work**: strokes {STROKE_BASE} px, round caps and joins, arrowheads
{ARROWHEAD_STYLE} and identical for every connector. Corner radius
{RADIUS_NODE} px on all rounded boxes.

**Layout**: keep the source figure's node positions, reading order, orientation
and panel count. Reproduce the arrows exactly: same start and end objects, same
direction. Do not add legends, logos, watermarks, texture, gradients, shadows,
glow, 3D or photographic elements.

**Deliverable**: a flat vector-style image at the canvas size above, sharp at
2× zoom, no text clipping, no overlapping labels, no decorative elements beyond
those listed.

---

After generating:

1. Compare it with the rest of the series side by side; reject and retry if the
   palette, type sizes or arrowheads drift.
2. Save as `figures/<figure_id>.png` (and keep an `.svg` placeholder only if the
   case allows it — otherwise leave the raster as the figure).
3. Add to `result.json.notes`: `"<figure_id>: model-generated raster, not
   mechanically verified"` and mention it in `reports/verification.json` as a
   `warn` check, so the reviewer knows.

Never present a model-generated figure as if it had passed the mechanical
checks.
