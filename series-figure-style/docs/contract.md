# Input / output contract

`serieskit.py` is written to survive the differences between cases: the same
code path runs whether the case ships two figures or five, with or without an
asset map or a glossary. This document records exactly what is read, what is
written and how each contract shape is interpreted.

## Inputs

### `case.json`

Only a few keys matter; all are optional.

```json
{
  "case_id": "01-03",
  "series_id": "lab-od600-workflow",
  "inputs": {
    "series_dir": "inputs/series",
    "style": "inputs/series/style.json",
    "assets_map": "inputs/series/assets_map.json",
    "terms": "inputs/series/terms.csv"
  },
  "figures": ["series_a", "series_b"],
  "output_contract": {
    "figures_dir": "figures",
    "figure_formats": ["svg", "png"],
    "style_config": "config/style.lock.json",
    "assets_map": "config/assets_map.json",
    "required_result_fields": ["case_id", "series_id", "figures",
                               "style_config", "assets_map", "verification"]
  }
}
```

Discovery order when a key is absent: `figures` → `inputs.series_dir` →
`inputs/series` → `series/` → `figures/` → any `*.svg` under `/input`.
Asset SVGs listed in the asset map are excluded from the figure list.

### `style.json`

Canonical form (all keys optional):

```json
{
  "series_id": "lab-od600-workflow",
  "canvas": {"width": 1200, "height": 700},
  "palette": {"ink": "#12263A", "ink_muted": "#55677A", "surface": "#FFFFFF",
              "panel": "#F4F7FA", "rule": "#D5DEE6", "accent": "#1F6FB2",
              "accent_soft": "#DCE8F4", "signal": "#C8553D"},
  "fonts": {"family": "Inter", "stack": "Inter, DejaVu Sans, Arial, sans-serif",
            "weights": {"regular": 400, "bold": 600}},
  "type_scale": {"title": 26, "subtitle": 18, "label": 15, "caption": 12,
                 "micro": 10},
  "stroke_width": 1.5,
  "radius": 10,
  "arrowhead": "solid"
}
```

Accepted variants: `palette` as a list of hex values (first chromatic entry
becomes `accent`, later ones `accent_2..`), `font_family` / `fontFamily` /
`fonts.family`, `type_scale` / `font_sizes` (dict or list or single number),
`stroke` as a number or `{base, width}`, `radius` / `corner_radius` / `rx`,
`arrowhead` as a string or `{style}`. Anything missing falls back to
`resources/style.default.json`.

### `assets_map.json`

Normalised internal shape (what `assets.load_registry` produces):

```
{"assets": {"sample_tube": {"file": "sample_tube.svg", "label": "Sample tube",
                            "aliases": ["tube"], "expected": {"series_a": 1}}}}
```

Accepted containers: `assets`, `mapping`, `objects`, `bindings`, `items`,
`stages`, `asset_map`, `registry`; a bare `{key: spec}` document is also
accepted, as is a list of specs with `id`/`name`. Per asset: `file`/`svg`/
`path`/`src`, `label`/`name`, `aliases`/`synonyms`, `stages`/`counts`/`usage`
(count per figure, or a list of figure ids).

### `terms.csv`

Any of:

```
canonical,variants,note
OD600,"OD 600;OD-600;optical density at 600 nm",unitless absorbance at 600 nm
```

```
term,aliases
OD600,OD 600|OD-600
```

```
preferred;deprecated
OD600;OD 600
```

Variants split on `;` or `|` (and ` / `). Replacement is case-insensitive and
token-bounded; a label that is *exactly* a variant also takes the canonical
casing, a variant inside a sentence keeps the sentence's casing.

## Outputs

```
figures/<figure_id>.svg     always
figures/<figure_id>.png     when the contract lists png
config/style.lock.json      always
config/assets_map.json      always
config/term_map.json        when a glossary was supplied
reports/plan.json           detection + intended operations
reports/verification.json   checks
reports/manifest.json       every artefact: path, bytes, sha256
result.json                 case_id + contract fields
```

`style.lock.json` and `assets_map.json` are deliberately self-describing: the
asset map embeds the canonical `<symbol>` markup, so a later `extend` run only
needs those two files.

## `output_contract` handling

`contract.contract_expectations` interprets:

* a **list** → the required `result.json` field names;
* a **dict** with `required_result_fields` / `required_fields` / `fields`
  (list or dict) → the required field names;
* `figures_dir`, `figure_formats`/`formats`, `style_config`, `assets_map`,
  `terms_map`, `verification` → where artefacts go;
* any other string value that looks like a file path → recorded under
  `result.json.contract.extra_files` so nothing silently disappears.

Each required field is filled from the produced artefacts through an alias table
(`figures`, `figure_files`, `style`, `style_config`, `assets`, `assets_map`,
`verification`, `checks`, `qa`, `summary`, `metrics`, `terms`, `outputs`,
`artifacts`, `files`, `notes`, `limitations`, `method`, `manifest`, `status`).
A field that cannot be derived is written as `null` and listed in
`contract.missing_fields` — visible instead of fabricated.

## Exit codes

| code | meaning |
| --- | --- |
| 0 | run complete, every check passed |
| 1 | run complete, at least one check failed → `status: partial` |
| 2 | no figure found → `result.json` contains the error |
