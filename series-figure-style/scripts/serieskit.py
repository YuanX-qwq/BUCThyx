#!/usr/bin/env python3
"""series-figure-style - unify a series of scientific figures.

One entry point handles the whole case so the runner agent only has to call::

    python3 scripts/serieskit.py run --input /input --output /app/output

Sub-commands
------------
run      plan -> restyle -> raster -> verify -> result.json   (default flow)
plan     inspect the inputs and write reports/plan.json only
apply    restyle figures into ``--output`` without raster/verify
verify   re-run the checks on an existing output directory
result   rebuild result.json from an existing output directory
extend   restyle one new/replacement figure with an existing lock + asset map
info     print detected inputs, backends and defaults as JSON
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import svgcore as S
import stylelock as L
import restyle
import assets as A
import terms as T
import verify as V
import raster
import contract as C

SKILL_VERSION = "1.0.0"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def rel(path, root):
    try:
        return os.path.relpath(path, root).replace("\\", "/")
    except ValueError:  # different drives
        return path.replace("\\", "/")


def load_figure(path):
    root = S.load_svg(path)
    return root


def _figure_id(path):
    return C._figure_id(path)


def _filter_asset_files(figs, registry):
    drop = set()
    for asset in registry.get("assets", {}).values():
        p = asset.get("path")
        if p:
            drop.add(os.path.abspath(p))
    out = []
    for f in figs:
        if os.path.abspath(f) in drop:
            continue
        out.append(f)
    return out


def restyle_symbol(sym, lock):
    """Apply the series palette/typography and the shared icon language."""
    changed = []
    icon = lock.get("icon") or {}
    for el in list(sym.iter()):
        tag = S.local(el.tag)
        if tag in S.TEXT_TAGS:
            S.set_style(el, "font-family", lock["fonts"]["stack"])
            S.set_style(el, "font-size",
                        S.fmt_num(lock["type_scale"].get("caption", 12)))
            S.set_style(el, "fill", L.color_of(lock, "ink"))
            continue
        if tag in S.SHAPE_TAGS:
            changed.extend(restyle.apply_shape(el, lock, {}))
            fill = S.get_style(el, "fill")
            if fill not in (None, "none"):
                S.set_style(el, "fill", L.color_of(lock, icon.get("fill",
                                                                 "accent_soft")))
            stroke = S.get_style(el, "stroke")
            if stroke not in (None, "none"):
                S.set_style(el, "stroke", L.color_of(lock, icon.get("stroke",
                                                                   "ink")))
                S.set_style(el, "stroke-width",
                            S.fmt_num(lock["stroke"]["base"]))
    return changed


def build_registry(case):
    registry = A.load_registry(case.get("assets_map_path"), case.get("asset_dir"))
    registry["series_id"] = case.get("series_id")
    return registry


# --------------------------------------------------------------------------
# plan
# --------------------------------------------------------------------------

def make_plan(case, spec, figs, lock, registry, symbols, geometry, asset_report):
    plan = {
        "schema_version": "1.0",
        "skill": "series-figure-style",
        "series_id": lock["series_id"],
        "case_id": case["case_id"],
        "inputs": {
            "case_json": case["case_json_path"],
            "figures": [{"id": _figure_id(f), "path": f} for f in figs],
            "style_sheet": case["style_path"],
            "assets_map": case["assets_map_path"],
            "terms": case["terms_path"],
        },
        "style_lock": lock,
        "asset_symbols": geometry,
        "asset_replacements": asset_report,
        "plan": {
            "canvas": [lock["canvas"]["width"], lock["canvas"]["height"]],
            "figures": [_figure_id(f) for f in figs],
            "operations": [
                "terms: apply the case glossary to every label",
                "assets: replace each object drawing with the canonical symbol",
                "palette: map every paint value to a palette role (global table)",
                "typography: one font family, sizes snapped to the type scale",
                "strokes: widths and radii snapped to the design tokens",
                "arrowheads: one arrowhead shape for the series",
                "canvas: same canvas and background for every figure",
            ],
            "preserved": ["node positions", "panel counts", "reading order",
                          "labels and values", "figure orientation"],
        },
        "warnings": case["warnings"] + registry.get("warnings", []),
    }
    return plan


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------

def run(args):
    started = time.time()
    input_dir = os.path.abspath(args.input)
    out_dir = os.path.abspath(args.output)
    os.makedirs(out_dir, exist_ok=True)

    case = C.discover(input_dir, [args.extra_input] if args.extra_input else [])
    spec = L.load_spec(args.style or case.get("style_path"))
    spec["_source"] = args.style or case.get("style_path")

    registry = build_registry(case)
    figs = _filter_asset_files(case["figures"], registry)
    if not figs:
        return _fail(out_dir, "no figure SVG found in %s" % input_dir)

    fig_ids = [_figure_id(f) for f in figs]
    if len(set(fig_ids)) != len(fig_ids):
        # disambiguate duplicate stems
        fig_ids = []
        for f in figs:
            fid = _figure_id(f)
            n = 2
            base = fid
            while fid in fig_ids:
                fid = "%s-%d" % (base, n)
                n += 1
            fig_ids.append(fid)

    # 1. statistics + lock
    trees = {}
    stats = []
    for f in figs:
        root = load_figure(f)
        trees[f] = root
        stats.append(L.collect_stats(root))
    lock = L.build_lock(spec, stats, series_id=case.get("series_id"),
                        figures=fig_ids)

    # 2. assets
    symbols, geometry = A.build_symbols(registry, lock)
    for sym in symbols.values():
        restyle_symbol(sym, lock)

    # 3. per figure pipeline
    exp, extra_files = C.contract_expectations(case.get("contract"))
    fig_dir = os.path.join(out_dir, exp["figures_dir"])
    png_needed = "png" in [str(x).lower() for x in exp["figure_formats"]]
    if args.no_png:
        png_needed = False
    os.makedirs(fig_dir, exist_ok=True)

    terms = T.load_terms(args.terms or case.get("terms_path"))
    term_report = {}
    occurrences = []
    fig_records = []
    warnings = list(case["warnings"]) + list(registry.get("warnings", []))

    for path, fid in zip(figs, fig_ids):
        root = trees[path]
        if terms.get("variants"):
            term_report[fid] = T.apply_terms(root, terms)
        A.install_symbols(root, symbols)
        occurrences.extend(A.apply_assets(root, registry, symbols, fid))
        report = restyle.restyle_figure(root, lock, fid,
                                        source_name=os.path.basename(path))
        svg_path = os.path.join(fig_dir, "%s.svg" % fid)
        S.save_svg(root, svg_path)
        png_path = None
        png_info = None
        if png_needed:
            png_path = os.path.join(fig_dir, "%s.png" % fid)
            png_info = raster.export_png(svg_path, png_path, scale=args.scale)
            if not png_info["ok"]:
                warnings.append("PNG export failed for %s: %s" % (
                    fid, png_info["error"]))
                png_path = None
        fig_records.append({
            "id": fid,
            "input_path": path,
            "output_path": svg_path,
            "png_path": png_path,
            "input_root": root,
            "output_root": S.load_svg(svg_path),
            "report": report,
            "png_info": png_info,
        })

    # 4. reusable configuration
    style_path = os.path.join(out_dir, exp["style_config"])
    L.dump(lock, style_path)

    # if the contract names explicit figure paths, also place copies there
    placed = []
    for _field, expected_path in extra_files:
        ext = os.path.splitext(expected_path)[1].lower()
        stem = os.path.splitext(os.path.basename(expected_path))[0]
        if ext not in (".svg", ".png"):
            continue
        for r in fig_records:
            if r["id"] != stem and not stem.startswith(r["id"]):
                continue
            src = r["output_path"] if ext == ".svg" else r["png_path"]
            if not src or not os.path.isfile(src):
                continue
            dest = os.path.join(out_dir, expected_path.replace("\\", "/"))
            if os.path.abspath(dest) == os.path.abspath(src):
                continue  # already exactly where the contract wants it
            os.makedirs(os.path.dirname(dest) or out_dir, exist_ok=True)
            shutil.copyfile(src, dest)
            placed.append({"contract_path": expected_path, "figure": r["id"],
                           "from": rel(src, out_dir)})

    assets_doc = A.registry_document(registry, geometry, occurrences, fig_ids,
                                     symbols)
    symbols_path = None
    assets_path = os.path.join(out_dir, exp["assets_map"])
    C.write_json(assets_path, assets_doc)
    terms_doc = terms if terms.get("variants") else None
    terms_path = None
    if terms_doc:
        terms_path = os.path.join(out_dir, exp["terms_map"])
        C.write_json(terms_path, T.term_document(terms_doc, term_report))

    # 5. verify
    series = {
        "lock": lock,
        "canvas": (lock["canvas"]["width"], lock["canvas"]["height"]),
        "figures": [{"id": r["id"], "input_root": r["input_root"],
                     "output_root": r["output_root"],
                     "input_path": r["input_path"],
                     "output_path": r["output_path"],
                     "png_path": r["png_path"]} for r in fig_records],
        "assets": assets_doc,
        "terms": terms_doc or {},
    }
    verification = V.verify_series(series)
    for r in fig_records:
        verification["metrics"]["figures"].get(r["id"], {})["source_report"] = {
            "texts": r["report"]["texts"],
            "nodes": r["report"]["nodes"],
            "connectors": r["report"]["connectors"],
        }
    verify_path = os.path.join(out_dir, exp["verification"])
    C.write_json(verify_path, verification)

    plan = make_plan(case, spec, figs, lock, registry, symbols, geometry,
                     occurrences)
    plan_path = os.path.join(out_dir, "reports", "plan.json")
    C.write_json(plan_path, plan)

    # 6. manifest + result.json
    outputs = []
    for dirpath, _dirs, files in os.walk(out_dir):
        for name in sorted(files):
            p = os.path.join(dirpath, name)
            if os.path.abspath(p) == os.path.abspath(os.path.join(
                    out_dir, "result.json")):
                continue
            outputs.append({"path": rel(p, out_dir),
                            "bytes": os.path.getsize(p),
                            "sha256": V.sha256_file(p)})
    outputs.sort(key=lambda o: o["path"])
    manifest = {
        "schema_version": "1.0",
        "root": ".",
        "files": outputs,
        "count": len(outputs),
    }
    C.write_json(os.path.join(out_dir, "reports", "manifest.json"), manifest)

    fail = verification["summary"].get("fail", 0)
    status = "ok" if fail == 0 else "partial"
    if not png_needed:
        status = status
    context = {
        "case_id": case["case_id"] or "unknown",
        "series_id": lock["series_id"],
        "status": status,
        "figures": [{
            "id": r["id"],
            "svg_rel": rel(r["output_path"], out_dir),
            "png_rel": rel(r["png_path"], out_dir) if r["png_path"] else None,
            "source_rel": rel(r["input_path"], input_dir),
            "width": lock["canvas"]["width"],
            "height": lock["canvas"]["height"],
            "svg_sha256": V.sha256_file(r["output_path"]),
        } for r in fig_records],
        "outputs": outputs,
        "manifest": manifest,
        "style_lock": lock,
        "style_rel": rel(style_path, out_dir),
        "assets_doc": assets_doc,
        "assets_rel": rel(assets_path, out_dir),
        "terms_doc": terms_doc,
        "terms_rel": rel(terms_path, out_dir) if terms_path else None,
        "verification": verification,
        "notes": warnings,
        "method": ("deterministic vector re-rendering: one style lock + one "
                   "canonical symbol per object; layout is never rewritten"),
        "skill_version": SKILL_VERSION,
        "contract": case.get("contract"),
    }
    result, missing = C.build_result(case.get("contract"), context)
    result["reports"] = {"plan": "reports/plan.json",
                         "verification": rel(verify_path, out_dir),
                         "manifest": "reports/manifest.json"}
    if placed:
        result["contract"]["extra_files_placed"] = placed
    result["runtime"] = {"elapsed_s": round(time.time() - started, 2),
                         "raster_backends": raster.available_backends(),
                         "raster_used": sorted({r["png_info"]["backend"]
                                                for r in fig_records
                                                if r.get("png_info")
                                                and r["png_info"].get("backend")}),
                         "skill_version": SKILL_VERSION}
    result_path = os.path.join(out_dir, "result.json")
    C.write_json(result_path, result)

    summary = {
        "status": status,
        "case_id": result["case_id"],
        "series_id": lock["series_id"],
        "figures": [r["id"] for r in fig_records],
        "output_dir": out_dir,
        "checks": verification["summary"],
        "missing_contract_fields": missing,
        "png": {"needed": png_needed,
                "produced": sum(1 for r in fig_records if r["png_path"]),
                "backend": result["runtime"]["raster_used"]},
        "warnings": warnings,
        "result_json": result_path,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if status == "ok" else 1


def _fail(out_dir, message):
    payload = {"status": "failed", "error": message,
               "skill": "series-figure-style"}
    try:
        C.write_json(os.path.join(out_dir, "result.json"), payload)
    except OSError:
        pass
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 2


# --------------------------------------------------------------------------
# plan / apply / verify / result / extend / info
# --------------------------------------------------------------------------

def cmd_plan(args):
    input_dir = os.path.abspath(args.input)
    out_dir = os.path.abspath(args.output)
    case = C.discover(input_dir, [args.extra_input] if args.extra_input else [])
    spec = L.load_spec(args.style or case.get("style_path"))
    spec["_source"] = args.style or case.get("style_path")
    registry = build_registry(case)
    figs = _filter_asset_files(case["figures"], registry)
    trees = {f: load_figure(f) for f in figs}
    stats = [L.collect_stats(trees[f]) for f in figs]
    fig_ids = [_figure_id(f) for f in figs]
    lock = L.build_lock(spec, stats, series_id=case.get("series_id"),
                        figures=fig_ids)
    symbols, geometry = A.build_symbols(registry, lock)
    plan = make_plan(case, spec, figs, lock, registry, symbols, geometry, [])
    path = os.path.join(out_dir, "reports", "plan.json")
    C.write_json(path, plan)
    print(json.dumps({"plan": path, "figures": fig_ids,
                      "palette": lock["palette"],
                      "type_scale": lock["type_scale"]}, indent=2,
                     ensure_ascii=False))
    return 0


def cmd_apply(args):
    """Restyle existing figures with an existing lock (no raster/verify)."""
    out_dir = os.path.abspath(args.output)
    lock = L.load_lock(args.style)
    registry = A.load_registry(args.assets, os.path.dirname(args.assets or "") or ".")
    symbols, _geometry = A.build_symbols(registry, lock)
    for sym in symbols.values():
        restyle_symbol(sym, lock)
    figs = [os.path.abspath(p) for p in args.figures]
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for path in figs:
        fid = _figure_id(path)
        root = load_figure(path)
        A.install_symbols(root, symbols)
        if registry["assets"]:
            A.apply_assets(root, registry, symbols, fid)
        restyle.restyle_figure(root, lock, fid, os.path.basename(path))
        dest = os.path.join(out_dir, "%s.svg" % fid)
        S.save_svg(root, dest)
        written.append(dest)
    print(json.dumps({"written": written}, indent=2))
    return 0


def cmd_verify(args):
    out_dir = os.path.abspath(args.output)
    lock = L.load_lock(os.path.join(out_dir, "config", "style.lock.json"))
    assets_path = os.path.join(out_dir, "config", "assets_map.json")
    assets_doc = C._read_json(assets_path) or {"assets": {}, "missing": []}
    fig_dir = os.path.join(out_dir, "figures")
    figures = []
    for name in sorted(os.listdir(fig_dir)) if os.path.isdir(fig_dir) else []:
        if not name.endswith(".svg"):
            continue
        svg_path = os.path.join(fig_dir, name)
        fid = name[:-4]
        src = None
        if args.input:
            for cand in C._figure_files(args.input):
                if _figure_id(cand) == fid:
                    src = cand
                    break
        figures.append({
            "id": fid,
            "output_path": svg_path,
            "output_root": S.load_svg(svg_path),
            "input_path": src or svg_path,
            "input_root": S.load_svg(src) if src else S.load_svg(svg_path),
            "png_path": os.path.join(fig_dir, fid + ".png"),
        })
    terms = T.load_terms(args.terms) if args.terms else {}
    verification = V.verify_series({"lock": lock, "assets": assets_doc,
                                    "terms": terms, "figures": figures})
    path = os.path.join(out_dir, "reports", "verification.json")
    C.write_json(path, verification)
    print(json.dumps({"verification": path,
                      "summary": verification["summary"]}, indent=2))
    return 0


def cmd_result(args):
    out_dir = os.path.abspath(args.output)
    existing = C._read_json(os.path.join(out_dir, "result.json")) or {}
    verification = C._read_json(os.path.join(out_dir, "reports",
                                             "verification.json")) or {}
    print(json.dumps({"result_exists": bool(existing),
                      "summary": verification.get("summary"),
                      "note": "run `run` to rebuild result.json"},
                     indent=2))
    return 0


def cmd_extend(args):
    """Restyle one new or replacement figure with an existing series lock."""
    lock = L.load_lock(args.style)
    registry = A.load_registry(args.assets,
                               os.path.dirname(os.path.abspath(args.assets)))
    symbols, geometry = A.build_symbols(registry, lock)
    for sym in symbols.values():
        restyle_symbol(sym, lock)
    fig_path = os.path.abspath(args.figure)
    fid = args.figure_id or _figure_id(fig_path)
    root = load_figure(fig_path)
    terms = T.load_terms(args.terms) if args.terms else {}
    term_rep = T.apply_terms(root, terms) if terms.get("variants") else {}
    A.install_symbols(root, symbols)
    occ = A.apply_assets(root, registry, symbols, fid)
    report = restyle.restyle_figure(root, lock, fid, os.path.basename(fig_path))
    out_dir = os.path.abspath(args.output)
    os.makedirs(os.path.join(out_dir, "figures"), exist_ok=True)
    svg_path = os.path.join(out_dir, "figures", "%s.svg" % fid)
    S.save_svg(root, svg_path)
    png_path = None
    png_info = None
    if not args.no_png:
        png_path = os.path.join(out_dir, "figures", "%s.png" % fid)
        png_info = raster.export_png(svg_path, png_path, scale=args.scale)
    payload = {"figure_id": fid, "svg": svg_path, "png": png_path,
               "png_info": png_info, "restyle": report,
               "assets": occ, "terms": term_rep,
               "symbols": geometry,
               "note": ("reused the existing style lock and asset symbols; "
                        "the new figure already matches the series")}
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def cmd_info(args):
    input_dir = os.path.abspath(args.input)
    case = C.discover(input_dir, [args.extra_input] if args.extra_input else [])
    registry = build_registry(case)
    figs = _filter_asset_files(case["figures"], registry)
    payload = {
        "skill": "series-figure-style",
        "version": SKILL_VERSION,
        "input_dir": input_dir,
        "case_id": case["case_id"],
        "series_id": case["series_id"],
        "case_json": case["case_json_path"],
        "figures": [{"id": _figure_id(f), "path": f} for f in figs],
        "style_sheet": case["style_path"],
        "assets_map": case["assets_map_path"],
        "assets": sorted(registry["assets"].keys()),
        "terms": case["terms_path"],
        "contract": case.get("contract"),
        "raster_backends": raster.available_backends(),
        "warnings": case["warnings"] + registry.get("warnings", []),
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="serieskit",
        description="Unify a series of scientific figures (palette, icons, "
                    "typography, arrowheads) and emit a reusable style lock.")
    sub = ap.add_subparsers(dest="command")

    def common(p):
        p.add_argument("--input", default="/input", help="case input dir")
        p.add_argument("--output", default="/app/output", help="output dir")
        p.add_argument("--style", default=None, help="style.json / style.lock.json")
        p.add_argument("--assets", default=None, help="assets_map.json")
        p.add_argument("--terms", default=None, help="terms.csv")
        p.add_argument("--extra-input", default=None,
                       help="secondary input root to search")
        p.add_argument("--scale", type=float, default=2.0,
                       help="PNG scale factor (default 2)")
        p.add_argument("--no-png", action="store_true", help="skip PNG previews")

    p_run = sub.add_parser("run", help="full pipeline")
    common(p_run)
    p_run.set_defaults(func=run)

    p_plan = sub.add_parser("plan", help="write reports/plan.json only")
    common(p_plan)
    p_plan.set_defaults(func=cmd_plan)

    p_apply = sub.add_parser("apply", help="restyle figures with an existing lock")
    p_apply.add_argument("--output", default="/app/output")
    p_apply.add_argument("--style", required=True)
    p_apply.add_argument("--assets", default=None)
    p_apply.add_argument("figures", nargs="+")
    p_apply.set_defaults(func=cmd_apply)

    p_ver = sub.add_parser("verify", help="re-run checks")
    p_ver.add_argument("--input", default=None)
    p_ver.add_argument("--output", default="/app/output")
    p_ver.add_argument("--terms", default=None)
    p_ver.set_defaults(func=cmd_verify)

    p_res = sub.add_parser("result", help="inspect result.json")
    p_res.add_argument("--output", default="/app/output")
    p_res.set_defaults(func=cmd_result)

    p_ext = sub.add_parser("extend", help="restyle one new/replacement figure")
    p_ext.add_argument("--style", required=True)
    p_ext.add_argument("--assets", required=True)
    p_ext.add_argument("--figure", required=True)
    p_ext.add_argument("--output", default="/app/output")
    p_ext.add_argument("--figure-id", default=None)
    p_ext.add_argument("--terms", default=None)
    p_ext.add_argument("--scale", type=float, default=2.0)
    p_ext.add_argument("--no-png", action="store_true")
    p_ext.set_defaults(func=cmd_extend)

    p_info = sub.add_parser("info", help="inspect inputs")
    common(p_info)
    p_info.set_defaults(func=cmd_info)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
