# series-figure-style

A reusable skill that turns a loose set of scientific figures into one coherent
series: **one canonical drawing per object**, one palette, one type scale, one
stroke weight, one arrowhead — while every label, value, node, panel and
position is preserved. It also keeps the series extensible: new or replacement
figures are restyled from the stored lock and the embedded asset symbols.

Built for the Agentic Science Playground challenge **G01 科研绘图·系列图的素材与风格统一**
(`challenge-c6011c12`).

## Quick start

```bash
python3 scripts/serieskit.py run --input /input --output /app/output
```

`/app/output` then contains:

```
figures/<id>.svg            editable, self-contained vector
figures/<id>.png            preview (when the case asks for it)
config/style.lock.json      the reusable style system
config/assets_map.json      object → canonical symbol, placements, geometry
config/term_map.json        glossary applied (when a term list was given)
reports/plan.json           what was detected and what will change
reports/verification.json   mechanical checks (pass / warn / fail)
reports/manifest.json       every artefact with size + sha256
result.json                 case_id + every output_contract field
```

Other commands:

```bash
python3 scripts/serieskit.py info    --input /input              # inspect inputs
python3 scripts/serieskit.py plan    --input /input --output /tmp # decisions only
python3 scripts/serieskit.py verify  --input /input --output /app/output
python3 scripts/serieskit.py extend  --style config/style.lock.json \
        --assets config/assets_map.json --figure new.svg --output /app/output
python3 scripts/selftest.py                                      # 36 assertions
```

Requirements: Python 3.8+ and the standard library. PNG export tries
cairosvg → rsvg-convert → Inkscape → ImageMagick → headless Chrome → a built-in
Pillow renderer; SVG is always delivered even when no rasteriser exists.

## What it guarantees

* **Objects**: every object listed in `assets_map.json` is drawn from exactly one
  `<symbol>` in every figure (same geometry hash, placements recorded), so the
  same object cannot be drawn two different ways again.
* **Style**: palette, font family, the five-step type ladder, stroke weights,
  corner radius, arrowhead shape and canvas are identical across the series.
* **Content**: labels, values, node counts, panel counts, reading order and
  positions are untouched; the verifier compares label multisets, object counts
  and the normalised content box (≤2% drift).
* **Reuse**: `style.lock.json` + `assets_map.json` are self-contained (the map
  embeds the styled `<symbol>`), so later figures join the series with no new
  decisions.
* **Honesty**: checks are mechanical and reported; anything that could not be
  done is written into `result.json.notes` instead of being papered over.

## Layout

```
SKILL.md                 entry point (what the runner agent reads)
SUBMISSION.md            task / design / evidence write-up
docs/                    contract, rules, checks, limits, reuse
scripts/                 serieskit + stylelock, assets, terms, restyle,
                         verify, raster, contract, svgcore, selftest
resources/               default style sheet, palettes, image-model prompt
schemas/                 JSON schemas for the emitted files
examples/case-01-01/     a two-figure sample case with expected results
```

## Verification evidence

See `SUBMISSION.md` §好效果 for the runs that were actually executed: four
reconstructed cases (2, 3, 2 + assets, 2 + glossary) each with `fail: 0`,
byte-identical output across repeated runs, canonical-asset reuse across
figures, glossary normalisation, and `extend` reuse. `scripts/selftest.py`
packages those assertions (36 checks) so a reviewer can re-run them in one
command.
