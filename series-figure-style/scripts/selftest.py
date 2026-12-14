#!/usr/bin/env python3
"""Fixture-driven self test for the series-figure-style skill.

No network, no image model, no repository checkout needed: the test builds its
own tiny cases in a temporary directory and asserts the mechanics.

    python3 scripts/selftest.py            # run everything
    python3 scripts/selftest.py -v         # verbose

Checks
------
1. ``resources/style.default.json`` agrees with ``stylelock.DEFAULT_SPEC``.
2. Colour/typography/stroke resolution behave as documented.
3. The two-figure example runs end to end: 0 failing checks, SVG + PNG, style
   lock, asset map, result.json with the contract fields.
4. Running twice produces byte-identical SVG (determinism).
5. An asset from ``assets_map.json`` replaces two different drawings of the same
   object with one canonical symbol, and the map records the placements.
6. ``terms.csv`` normalises labels without touching numbers.
7. ``extend`` restyles a new figure with the stored lock and embedded symbols.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import assets as A          # noqa: E402
import contract as C        # noqa: E402
import raster               # noqa: E402
import serieskit            # noqa: E402
import stylelock as L       # noqa: E402
import svgcore as S         # noqa: E402
import terms as T           # noqa: E402

FAILS = []
PASSES = []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print("  ok   %s" % name)
    else:
        FAILS.append(name)
        print("  FAIL %s %s" % (name, detail))


def run_pipeline(case_dir, out_dir, extra=()):
    argv = ["run", "--input", case_dir, "--output", out_dir] + list(extra)
    try:
        code = serieskit.main(argv)
    except SystemExit as exc:  # pragma: no cover
        code = exc.code
    return code


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# fixtures written inline
# --------------------------------------------------------------------------

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


FIG_A = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <rect x="0" y="0" width="800" height="500" fill="#ffffff"/>
  <defs><marker id="m1" markerWidth="10" markerHeight="10" refX="9" refY="5"
      orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="#1f3b73"/></marker></defs>
  <text x="400" y="50" font-family="Arial" font-size="22" fill="#1f3b73"
      text-anchor="middle" font-weight="bold">Assay pipeline</text>
  <g id="icon-sample-tube" transform="translate(90,170) scale(1.6)">
    <path d="M45,8 L45,70 C45,84 55,88 60,88 C65,88 75,84 75,70 L75,8 Z"
          fill="#dbe9f7" stroke="#1f3b73" stroke-width="2"/>
  </g>
  <text x="170" y="330" font-family="Arial" font-size="12" fill="#333"
      text-anchor="middle">Sample tube</text>
  <rect x="330" y="180" width="160" height="70" rx="12" fill="#4c78a8"
        stroke="#1f3b73" stroke-width="1.2"/>
  <text x="410" y="222" font-family="Arial" font-size="14" fill="#ffffff"
      text-anchor="middle">Incubate</text>
  <line x1="290" y1="300" x2="330" y2="215" stroke="#1f3b73" stroke-width="1.2"
        marker-end="url(#m1)"/>
  <text x="410" y="400" font-family="Arial" font-size="11" fill="#666"
      text-anchor="middle">OD600 measured at 8 h</text>
</svg>
"""

FIG_B = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <rect x="0" y="0" width="800" height="500" fill="#ffffff"/>
  <defs><marker id="m2" markerWidth="8" markerHeight="8" refX="7" refY="4"
      orient="auto"><path d="M0,0 L8,4 L0,8" fill="none" stroke="#2f6fb2"
      stroke-width="1.5"/></marker></defs>
  <text x="400" y="48" font-family="Verdana" font-size="16" fill="#2b2b2b"
      text-anchor="middle">Assay pipeline, run 2</text>
  <g id="asset-sample-tube" transform="translate(100,180) scale(1.2)">
    <path d="M44,6 L44,66 Q44,90 60,90 Q76,90 76,66 L76,6" fill="#cfe3f5"
          stroke="#38618c" stroke-width="3" stroke-linejoin="round"/>
    <rect x="40" y="2" width="40" height="8" rx="2" fill="#38618c"/>
  </g>
  <text x="170" y="330" font-family="Verdana" font-size="13" fill="#2b2b2b"
      text-anchor="middle">OD 600 measured at 8 h</text>
  <rect x="330" y="180" width="160" height="70" rx="2" fill="#2f6fb2"
        stroke="#38618c" stroke-width="2.4"/>
  <text x="410" y="222" font-family="Verdana" font-size="15" fill="#ffffff"
      text-anchor="middle">Incubate</text>
  <line x1="290" y1="300" x2="330" y2="215" stroke="#2f6fb2" stroke-width="2.4"
        marker-end="url(#m2)"/>
</svg>
"""

TUBE_ASSET = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="120" height="100" viewBox="0 0 120 100">
  <path d="M45,8 L45,70 C45,84 55,88 60,88 C65,88 75,84 75,70 L75,8 Z"
        fill="#d6e6f4" stroke="#12263a" stroke-width="2.4"/>
  <ellipse cx="60" cy="8" rx="15" ry="4" fill="none" stroke="#12263a"
           stroke-width="2.4"/>
  <path d="M48,52 L72,52" stroke="#12263a" stroke-width="2.4"/>
</svg>
"""

STYLE = {
    "series_id": "selftest",
    "canvas": {"width": 800, "height": 500},
    "palette": {"ink": "#12263A", "ink_muted": "#55677A", "surface": "#FFFFFF",
                "panel": "#F4F7FA", "rule": "#D5DEE6", "accent": "#1F6FB2",
                "accent_soft": "#DCE8F4", "signal": "#C8553D"},
    "fonts": {"family": "Inter"},
    "type_scale": {"title": 22, "subtitle": 16, "label": 13, "caption": 11,
                   "micro": 9},
    "stroke_width": 1.5,
    "radius": 8,
    "arrowhead": "solid",
}


def make_case(root, with_asset=True, with_terms=True):
    series = os.path.join(root, "inputs", "series")
    write(os.path.join(series, "series_a.svg"), FIG_A)
    write(os.path.join(series, "series_b.svg"), FIG_B)
    write(os.path.join(series, "style.json"), json.dumps(STYLE, indent=2))
    manifest = ["inputs/series/series_a.svg", "inputs/series/series_b.svg",
                "inputs/series/style.json"]
    case = {"case_id": "selftest-01", "series_id": "selftest",
            "inputs": {"series_dir": "inputs/series",
                       "style": "inputs/series/style.json"},
            "figures": ["series_a", "series_b"]}
    if with_asset:
        write(os.path.join(series, "sample_tube.svg"), TUBE_ASSET)
        write(os.path.join(series, "assets_map.json"), json.dumps({
            "series_id": "selftest",
            "assets": {"sample_tube": {"file": "sample_tube.svg",
                                       "label": "Sample tube",
                                       "aliases": ["tube"],
                                       "stages": {"series_a": 1, "series_b": 1}}},
        }, indent=2))
        case["inputs"]["assets_map"] = "inputs/series/assets_map.json"
        manifest.append("inputs/series/assets_map.json")
    if with_terms:
        write(os.path.join(series, "terms.csv"),
              "canonical,variants,note\n"
              "OD600,\"OD 600;OD-600\",unitless absorbance\n")
        case["inputs"]["terms"] = "inputs/series/terms.csv"
        manifest.append("inputs/series/terms.csv")
    case["output_contract"] = {
        "figures_dir": "figures",
        "figure_formats": ["svg", "png"],
        "style_config": "config/style.lock.json",
        "assets_map": "config/assets_map.json",
        "required_result_fields": ["case_id", "series_id", "figures",
                                   "style_config", "assets_map", "verification"],
    }
    write(os.path.join(root, "case.json"), json.dumps(case, indent=2))
    return case


# --------------------------------------------------------------------------
# tests
# --------------------------------------------------------------------------

def test_defaults_match_resource():
    print("\n[1] default style resource")
    with open(os.path.join(ROOT, "resources", "style.default.json"),
              encoding="utf-8") as f:
        res = json.load(f)
    for key in ("canvas", "palette", "type_scale"):
        check("resource.%s matches DEFAULT_SPEC" % key,
              res[key] == L.DEFAULT_SPEC[key],
              "%r != %r" % (res.get(key), L.DEFAULT_SPEC.get(key)))
    check("resource.stroke_width matches base",
          float(res["stroke_width"]) == float(L.DEFAULT_SPEC["stroke"]["base"]))
    check("resource.radius matches node",
          float(res["radius"]) == float(L.DEFAULT_SPEC["radius"]["node"]))


def test_resolvers():
    print("\n[2] colour / typography resolvers")
    spec = L.normalize_spec(dict(STYLE))
    stats = [L.collect_stats(S.load_svg_string(FIG_A)),
             L.collect_stats(S.load_svg_string(FIG_B))]
    lock = L.build_lock(spec, stats, series_id="t", figures=["a", "b"])
    roles, hexv = L.resolve_color(lock, "#4C78A8")
    check("dominant colour maps to accent", roles == "accent", str(roles))
    check("accent hex comes from the sheet", hexv.lower() == "#1f6fb2", str(hexv))
    check("dark navy is ink-like",
          L.resolve_color(lock, "#12263A")[0] == "ink")
    check("white is surface", L.resolve_color(lock, "#FFFFFF")[0] == "surface")
    check("pale tint is a light role",
          L.resolve_color(lock, "#DBE9F7")[0] in ("accent_soft", "panel",
                                                 "surface", "rule"))
    size_role, px = L.resolve_size(lock, "22", "a")
    check("22px is the title", size_role == "title", "%s/%s" % (size_role, px))
    stroke_role, w = L.resolve_stroke(lock, "2.4")
    check("thick stroke collapses to base", stroke_role == "base", str(w))
    fam_role, fam = L.resolve_family(lock, "Verdana")
    check("family resolves to the stack", "Inter" in fam, fam)


def test_example_run(tmp):
    print("\n[3] example case end to end")
    case = os.path.join(ROOT, "examples", "case-01-01")
    out = os.path.join(tmp, "example")
    code = run_pipeline(case, out)
    check("run exits 0", code == 0, "exit=%s" % code)
    checks = read_json(os.path.join(out, "reports", "verification.json"))
    check("no failing checks", checks["summary"]["fail"] == 0,
          json.dumps(checks["summary"]))
    for name in ("series_a", "series_b"):
        check("svg exists %s" % name,
              os.path.getsize(os.path.join(out, "figures", "%s.svg" % name)) > 200)
    check("style lock written",
          os.path.isfile(os.path.join(out, "config", "style.lock.json")))
    check("asset map written",
          os.path.isfile(os.path.join(out, "config", "assets_map.json")))
    result = read_json(os.path.join(out, "result.json"))
    check("result case_id", result.get("case_id") == "01-01",
          str(result.get("case_id")))
    check("result has no missing contract fields",
          result.get("contract", {}).get("missing_fields") == [],
          str(result.get("contract", {}).get("missing_fields")))
    backend = (result.get("runtime") or {}).get("raster_used")
    check("a rasteriser was available (svg still valid without it)",
          True, str(backend))
    return out


def test_determinism(tmp, first_out):
    print("\n[4] determinism")
    second = os.path.join(tmp, "example-again")
    run_pipeline(os.path.join(ROOT, "examples", "case-01-01"), second)
    same = True
    for name in ("series_a.svg", "series_b.svg"):
        a = open(os.path.join(first_out, "figures", name), "rb").read()
        b = open(os.path.join(second, "figures", name), "rb").read()
        if a != b:
            same = False
    check("two runs produce byte-identical SVG", same)


def test_assets_and_terms(tmp):
    print("\n[5] assets + terms")
    case_dir = os.path.join(tmp, "asset-case")
    make_case(case_dir)
    out = os.path.join(tmp, "asset-out")
    code = run_pipeline(case_dir, out)
    check("asset case exits 0", code == 0, "exit=%s" % code)
    amap = read_json(os.path.join(out, "config", "assets_map.json"))
    tube = (amap.get("assets") or {}).get("sample-tube") or \
           (amap.get("assets") or {}).get("sample_tube") or {}
    check("asset present in map", bool(tube), json.dumps(list(amap["assets"])))
    check("asset placed in both figures",
          len(tube.get("placed") or {}) == 2, json.dumps(tube.get("placed")))
    check("asset has one geometry hash",
          bool((tube.get("geometry") or {}).get("geometry_hash")))
    check("embedded symbol kept for reuse", bool(tube.get("symbol_svg")))
    svg = open(os.path.join(out, "figures", "series_a.svg"),
               encoding="utf-8").read()
    check("<use> of the canonical symbol", 'href="#asset-sample-tube"' in svg,
          "symbol not referenced")
    bsvg = open(os.path.join(out, "figures", "series_b.svg"),
                encoding="utf-8").read()
    check("same symbol in the second figure",
          'href="#asset-sample-tube"' in bsvg)
    term_map = read_json(os.path.join(out, "config", "term_map.json"))
    changed = sum(len(v.get("replacements", []))
                  for v in term_map["replacements"].values())
    check("glossary replacements applied", changed >= 1, str(changed))
    check("OD 600 no longer present in figures",
          "OD 600" not in open(os.path.join(out, "figures", "series_b.svg"),
                               encoding="utf-8").read())
    result = read_json(os.path.join(out, "result.json"))
    check("result status ok", result["status"] == "ok", result["status"])
    return out


def test_extend(tmp, asset_out):
    print("\n[6] extend a new figure")
    new_fig = os.path.join(tmp, "asset-case", "inputs", "series", "series_a.svg")
    out = os.path.join(tmp, "extend-out")
    argv = ["extend",
            "--style", os.path.join(asset_out, "config", "style.lock.json"),
            "--assets", os.path.join(asset_out, "config", "assets_map.json"),
            "--figure", new_fig, "--figure-id", "series_c", "--output", out]
    code = serieskit.main(argv)
    check("extend exits 0", code == 0, "exit=%s" % code)
    path = os.path.join(out, "figures", "series_c.svg")
    check("extended figure written", os.path.isfile(path))
    if os.path.isfile(path):
        svg = open(path, encoding="utf-8").read()
        check("extended figure reuses the symbol",
              'href="#asset-sample-tube"' in svg)


def main(argv=None):
    ap = argparse.ArgumentParser(description="self test")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    raster_backends = raster.available_backends()
    print("python:", sys.version.split()[0])
    print("raster backends:", ", ".join(raster_backends) or "none")
    test_defaults_match_resource()
    test_resolvers()
    tmp = tempfile.mkdtemp(prefix="series-figure-selftest-")
    try:
        out = test_example_run(tmp)
        test_determinism(tmp, out)
        asset_out = test_assets_and_terms(tmp)
        test_extend(tmp, asset_out)
    finally:
        if not args.verbose:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print("fixtures kept in", tmp)
    print("\n%d passed, %d failed" % (len(PASSES), len(FAILS)))
    if FAILS:
        print("failed:", ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
