# Export specification

The deliverable is a **vector** figure with a millimetre-true canvas, plus a raster preview rendered from
the *same scene graph* so the two cannot disagree. Everything below is enforced by `canvas_size`,
`typography`, `stroke_minimum` and `export_spec`.

## Canvas

| Preset | Width | Height | Use |
| --- | --- | --- | --- |
| single | 85 mm | computed, >= 36 mm per panel row | one-column figure |
| double | 170 mm | computed | two-column figure, 2x2 or wider |

Height is computed from the panel grid: `14 + rows*36 + (rows-1)*14 + 16` mm, i.e. a 2x2 grid is 114 mm
tall. Panels below 36 mm force the layout to grow rather than shrink the type.

The SVG declares `width="85mm"` / `height="114mm"` with a `viewBox` in millimetres, so opening it in a
vector editor gives the physical size directly - no "scale to fit" step where line weights get resampled.

## Type and stroke

- Minimum type 5.5 pt at final size (tick labels 5.6-6 pt, axis titles 7 pt, panel letters 8 pt bold).
- Minimum stroke 0.25 pt (axes 0.5 pt, ticks 0.5 pt, marks 0.35-0.6 pt).
- These are checked against the *rendered* geometry, not the requested constants, so a figure scaled down
  after layout fails loudly.

## Raster

300 dpi PNG, `px(pt) = pt * dpi / 72`, drawn from the same coordinates as the SVG. The font actually used
is named in `export_spec` (e.g. `arial.ttf`), which is also the font embedding evidence: a reviewer can see
which face produced the glyphs.

Font resolution order: Arial -> Segoe UI -> DejaVu Sans -> Liberation Sans -> Noto Sans CJK; the SVG names a
stack with CJK fallbacks, so Chinese labels degrade to a real CJK face instead of tofu boxes. If no TrueType
face is found at all, the run emits SVG only, and `export_spec` plus `warnings` say so - a missing preview
is reported, never faked.

## Journal hygiene

- No title inside the artwork (the caption carries it).
- White background, no transparency, no drop shadows, no gradients on marks.
- Colour bar has its own tick marks and a label with the statistic; the bar is separated from the plot by a
  fixed 2 mm gap so its tick marks cannot be read as negative axis labels.
- Every glyph is either in the embedded face or in the declared fallback stack; special characters are
  limited to `x` for multiplication, `-` for minus, `µ`, `°`, `³`, and CJK.

## Post-export checklist (for a human, 30 seconds)

1. Open the SVG at 100% - is any tick label clipped by the canvas edge?
2. Print to grayscale - can the series still be told apart (or does the caption say shape carries identity)?
3. Zoom to a single panel - is any annotation smaller than the body text?
4. Compare `captions.md` with the image - does every number in the caption appear in the figure?

If a journal demands PDF or EPS, convert the SVG with `rsvg-convert -f pdf` or open it in Illustrator and
save; do not rasterise and re-embed.
