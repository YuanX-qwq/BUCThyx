# Checks

`reports/verification.json` is written on every run (and can be regenerated with
`python3 scripts/serieskit.py verify --input /input --output /app/output`).

```json
{
  "summary": {"pass": 23, "warn": 0, "fail": 0, "total": 23},
  "checks": [
    {"id": "style.palette.series_a", "title": "...", "status": "pass",
     "detail": "all paint values are palette roles"}
  ],
  "metrics": {"figures": {"series_a": {"colors": {}, "fonts": {}, "...": 0}}}
}
```

## Status semantics

| status | meaning | what to do |
| --- | --- | --- |
| `pass` | the property holds under a mechanical test | nothing |
| `warn` | true but worth a human look (e.g. an asset specified in the map was not found in one figure, or a label only exists in the output) | explain in `result.json.notes`, or fix the source |
| `fail` | a requirement is violated | fix the cause (see below), re-run |

## The checks

### Style conformance (per figure)

| id | passes when |
| --- | --- |
| `style.palette.<fig>` | every `fill`/`stroke` value is one of the lock's palette colours |
| `style.font.<fig>` | the only family is `fonts.stack`'s first name and every size is a ladder value |
| `style.stroke.<fig>` | every stroke width is `hairline` or `base`, every radius is `node`/`chip`/0 |
| `style.arrowhead.<fig>` | every marker uses the series arrowhead style |

### Series consistency

| id | passes when |
| --- | --- |
| `series.typography` | one font family, and each semantic text role (`text:title`, `text:label`, …) has exactly one size across all figures |
| `series.palette` | the union of colours is inside the palette |
| `series.canvas` | every figure's `viewBox` equals the series canvas |

### Content preservation

| id | passes when |
| --- | --- |
| `content.text.<fig>` | every label of the source figure (after the permitted glossary normalisation) appears in the output |
| `content.text.extra.<fig>` | (warn only) no label exists only in the output |
| `content.nodes.<fig>` | the number of filled non-background rectangles does not decrease |
| `content.layout.<fig>` | the normalised content bounding box moves ≤ 2% |

### Assets and terminology

| id | passes when |
| --- | --- |
| `assets.placed.<asset>` | the asset is placed at least as often as the map expects, and at least once |
| `assets.identity` | every asset has a geometry hash (one canonical definition) |
| `assets.missing` | (warn only) the map expects an asset in a figure where it was not found |
| `terms.canonical` | no output label changes when the glossary is applied again |

### Deliverables

| id | passes when |
| --- | --- |
| `deliverable.files.<fig>` | the SVG exists and is > 200 bytes; the PNG exists when required |

## Failure playbook

* **`style.palette` / `style.font` fail** — a paint or size escaped the lock.
  Most often a hand edit after the run. Re-run `run` instead of patching the SVG.
* **`content.text` fail** — a label disappeared. Restore it; the restyle pass
  only rewrites presentation attributes, so the loss came from an edit or from an
  asset replacement that swallowed a text node (the replacement code keeps text
  children, so check the source markup).
* **`content.nodes` fail** — a filled rectangle was removed or lost its fill.
* **`content.layout` fail** — content moved or the canvas scaling was applied
  twice. Check for a manual `transform` edit.
* **`assets.placed` fail** — the object drawing has no bindable id. Add
  `id="<asset-id>"` or `data-asset="<asset-id>"` to its group, re-run. Do not
  paste a second drawing next to it.
* **`terms.canonical` fail** — a variant survived, usually because it is part of
  a longer word (token boundaries protect identifiers). Extend the glossary
  variant or fix the label by hand.

## What is *not* checked

Aesthetic judgement, journal-specific conventions, colour-blind safety of the
chosen sheet, and raster content. The checks prove consistency, preservation and
deliverability — not taste.
