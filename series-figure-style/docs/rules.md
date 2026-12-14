# Style rules

Every rule below is implemented in `scripts/stylelock.py` (decisions) and
`scripts/restyle.py` (application). Thresholds are given so a reviewer can
predict what the skill will do without running it.

## 1. Palette

Colours are classified in CIELAB.

| colour | class | role |
| --- | --- | --- |
| chroma < 16, or L < 22, or L > 92 | structural / neutral | by lightness: `surface` (L≥96), `panel` (78–92), `rule` (52–78), `ink_muted` (22–52), `ink` (<22) |
| chroma ≥ 16 and 24 ≤ L ≤ 82 | categorical | see below |
| chroma ≥ 16 but L < 24 or L > 82 | tint/shade of a category | mapped to the nearest categorical role (never claims a new role) |

Categorical assignment, in order:

1. The **dominant mid-tone fill** of each figure becomes `accent`. This is what
   makes the main objects of all figures share one colour even when the sources
   disagreed.
2. Other **categorical fills** claim a distinct role inside their own figure,
   nearest hue first — but only when they cover at least **35%** of that
   figure's chromatic fill area. A smaller patch of off-palette colour is
   treated as drift and unified with `accent`, so sibling figures that differ
   only by one stray colour end up identical. If the sheet has no free role
   left, a new `accent_n` is created with the source hue but the accent's
   lightness and chroma (`_harmonise`), so the extension still looks like the
   same design system.
3. Chromatic **strokes and text** take the nearest existing role; they never
   create a role (a dark navy outline is `ink`, not a new category).
4. `signal` is reserved for explicitly flagged warnings
   (`error|warn|alert|critical|fail` in class/id/data-role) and is never
   assigned automatically.

Text colour is role-based, not source-based, so every figure's titles, labels
and captions match:

| text role | colour |
| --- | --- |
| title, subtitle | `ink` |
| label | `ink`, or `surface` when the text sits on a fill with contrast ≥ 2.6 against white |
| caption, micro | `ink_muted` |
| explicit warning | `signal` |

Gradients are flattened to their first stop; filters, masks used as effects and
shadows are dropped (flat vector language); `fill-opacity`/`stroke-opacity` are
folded into the colour's alpha.

## 2. Typography

* One family for the whole series: `fonts.stack` (the sheet's family followed by
  `DejaVu Sans, Arial, Helvetica, sans-serif` so any renderer finds something).
  Mono is kept for code-like labels.
* Sizes: each figure's distinct sizes are ranked; the ranks map onto the ladder

  | levels | ladder (small → large) |
  | --- | --- |
  | 1 | label |
  | 2 | label, title |
  | 3 | caption, label, title |
  | 4 | caption, label, subtitle, title |
  | 5 | micro, caption, label, subtitle, title |

  A figure's largest text is therefore the series title and its smallest is the
  caption, which keeps hierarchy comparable across independently set figures.
* Weight: titles and subtitles are `fonts.weights.bold` (600) regardless of the
  source; body text keeps its source emphasis mapped to 400/500/600.
* Letter spacing, text decoration and any inline font overrides are removed.

## 3. Strokes and shapes

* Every stroke width collapses to `stroke.base`, except widths below
  `0.62 × base` which become `stroke.hairline` (grid rules, dividers).
* `stroke-linecap` and `stroke-linejoin` are `round` on everything that has a
  stroke — connectors stop looking like they were drawn by different tools.
* Rounded rectangles use `radius.node`, clamped to `min(width, height) / 2`.
  Square corners (`rx` absent or 0) are kept: a bar is allowed to be square.
* Opacity effects, filters and gradient paint are flattened as in §1.

## 4. Arrowheads

All markers are rewritten to a single canonical shape (default `solid`
triangle, or `open`/`chevron`/`bar` from the style sheet), in the colour of the
connector's stroke, with `markerUnits="strokeWidth"`, `refX=9`, `refY=5`,
`orient="auto"`. One arrowhead for the whole series also means one visual
weight for every connector.

## 5. Icons and asset objects

* Each asset SVG becomes one `<symbol>` whose `viewBox` is its **content box**
  (2% padding), so placing it with `<use x y width height>` reproduces the
  original object's position and size exactly.
* The symbol id is `asset-<slug>` and is shared by every figure, hence the same
  object can only ever be drawn one way.
* Icon language: fills → `icon.fill` (`accent_soft`), strokes → `icon.stroke`
  (`ink`) at `stroke.base`. Line-art assets stay line art.
* Placement uses `<use>` inside the original group, which keeps the group's
  transform, the neighbouring caption and the reading order.

## 6. Canvas and metadata

* `width`/`height`/`viewBox` are normalised to the series canvas. If the source
  aspect differs, the content is wrapped in one scaled group (uniform scale,
  centred) — positions inside are never re-laid-out.
* A full-bleed background rectangle in `surface` is ensured, so every figure has
  the same paper.
* Each figure gets `data-skill`, `data-series-id`, `data-style-lock`,
  `data-figure-id`, `data-source`, a `<title>`/`<desc>` provenance note, and
  semantic `data-role` attributes (`background`, `shape`, `connector`, `icon`,
  `text:title`, `text:label`, …) plus `data-color-role` / `data-radius-role`.
  This is what makes a later edit land in the same system.

## 7. Layout is immutable

The restyle pass never writes `x`, `y`, `cx`, `cy`, `d`, `transform` of content
groups, never re-orders panels and never changes a node count. The verifier
enforces this: the normalised content box may not drift more than 2%.
