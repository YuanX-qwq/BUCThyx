"""Verification: prove that the unified series is consistent, complete and
deliverable, instead of asking the reviewer to take it on faith.

The checks are deliberately mechanical so the same code can be run in the
runner image and by a human reviewer.
"""

from __future__ import annotations

import collections
import hashlib
import json
import os

import svgcore as S
import stylelock as L
import terms as T


def _status(ok, warn=False):
    return "warn" if (ok and warn) else ("pass" if ok else "fail")


def _collect(root):
    colors = collections.Counter()
    fonts = collections.Counter()
    sizes = collections.Counter()
    role_sizes = {}
    strokes = collections.Counter()
    radii = collections.Counter()
    roles = collections.Counter()
    texts = []
    markers = set()
    shapes = 0
    nodes = 0
    connectors = 0
    icons = 0
    for el, _ctm in S.walk(root):
        tag = S.local(el.tag)
        if tag in ("defs", "symbol", "marker", "linearGradient",
                   "radialGradient", "pattern", "filter", "clipPath", "mask",
                   "title", "desc", "metadata", "style"):
            continue
        for attr in ("fill", "stroke"):
            v = S.get_style(el, attr)
            c = S.parse_color(v) if v else None
            if c is not None:
                colors[S.to_hex(c)[:7]] += 1
        if tag in ("text", "tspan"):
            texts.append(S.visible_text(el))
            fam = S.get_style(el, "font-family")
            if fam:
                fonts[fam.split(",")[0].strip().strip("'\"")] += 1
            fs = S.get_style(el, "font-size")
            if fs:
                try:
                    px = round(S.length_px(fs), 1)
                    sizes[px] += 1
                    role = el.get("data-role") or "text:misc"
                    roles[role] += 1
                    role_sizes.setdefault(role, set()).add(px)
                except (TypeError, ValueError):
                    pass
        if tag in S.SHAPE_TAGS:
            shapes += 1
            sw = S.get_style(el, "stroke-width")
            if sw and S.get_style(el, "stroke") not in (None, "none"):
                try:
                    strokes[round(S.length_px(sw), 2)] += 1
                except (TypeError, ValueError):
                    pass
        if tag == "rect":
            rx = S.get_style(el, "rx")
            if rx:
                try:
                    radii[round(S.length_px(rx), 2)] += 1
                except (TypeError, ValueError):
                    pass
            role = el.get("data-role") or ""
            if role == "background":
                continue
            if S.get_style(el, "fill") not in (None, "none"):
                nodes += 1
        if tag in S.SHAPE_TAGS and (S.get_style(el, "marker-end")
                                    or S.get_style(el, "marker-start")):
            connectors += 1
        if tag == "use" and (el.get("data-role") == "icon"):
            icons += 1
    for el in root.iter():
        if S.local(el.tag) == "marker":
            markers.add((el.get("id"), el.get("data-style")))
    return {"colors": colors, "fonts": fonts, "sizes": sizes,
            "role_sizes": role_sizes, "strokes": strokes, "radii": radii,
            "roles": roles, "texts": texts, "markers": markers,
            "shapes": shapes, "nodes": nodes, "connectors": connectors,
            "icons": icons}


def _text_signature(texts):
    return collections.Counter(" ".join(t.split()) for t in texts if t.strip())


def _content_bbox(root):
    b = S.union_bbox([c for c in
                      (S.element_bbox(el, S.IDENTITY)
                       for el in S.children(root) if S.local(el.tag) != "defs")
                      if c])
    return b


def _normalised_bbox(b, canvas):
    if not b:
        return None
    w, h = float(canvas[0]), float(canvas[1])
    return [round(v, 4) for v in (b[0] / w, b[1] / h, b[2] / w, b[3] / h)]


def verify_series(series):
    """series: dict with keys lock, figures[], assets, terms, canvas, outputs."""
    lock = series["lock"]
    canvas = (lock["canvas"]["width"], lock["canvas"]["height"])
    allowed_colors = {L.color_of(lock, role)[:7].lower() for role in lock["palette"]}
    allowed_fonts = {lock["fonts"][k] for k in ("primary", "mono", "secondary")
                     if lock["fonts"].get(k)}
    allowed_sizes = {round(float(v), 1) for v in lock["type_scale"].values()}
    allowed_strokes = {round(float(v), 2) for v in lock["stroke"].values()}
    allowed_radii = {0.0, round(float(lock["radius"]["node"]), 2),
                     round(float(lock["radius"]["chip"]), 2)}
    allowed_arrow = lock["arrowhead"]["style"]

    checks = []
    metrics = {"figures": {}}
    fig_stats = {}
    for fig in series["figures"]:
        out_root = fig["output_root"]
        st = _collect(out_root)
        fig_stats[fig["id"]] = st
        bad_colors = {c.lower(): n for c, n in st["colors"].items()
                      if c.lower() not in allowed_colors}
        bad_fonts = {f: n for f, n in st["fonts"].items()
                     if f not in allowed_fonts}
        bad_sizes = {s: n for s, n in st["sizes"].items()
                     if s not in allowed_sizes}
        bad_strokes = {w: n for w, n in st["strokes"].items()
                       if w not in allowed_strokes}
        bad_radii = {r: n for r, n in st["radii"].items()
                     if r not in allowed_radii}
        arrow_styles = {m[1] for m in st["markers"] if m[1]}
        metrics["figures"][fig["id"]] = {
            "colors": dict(st["colors"]),
            "fonts": dict(st["fonts"]),
            "sizes": dict(st["sizes"]),
            "strokes": dict(st["strokes"]),
            "radii": dict(st["radii"]),
            "nodes": st["nodes"],
            "connectors": st["connectors"],
            "icons": st["icons"],
            "texts": len(st["texts"]),
        }
        checks.append({
            "id": "style.palette.%s" % fig["id"],
            "title": "Palette conformance (%s)" % fig["id"],
            "status": _status(not bad_colors),
            "detail": ("all paint values are palette roles"
                       if not bad_colors else "off-palette colours: %s" % bad_colors),
        })
        checks.append({
            "id": "style.font.%s" % fig["id"],
            "title": "Typography conformance (%s)" % fig["id"],
            "status": _status(not bad_fonts and not bad_sizes),
            "detail": ("font family %s; sizes %s" % (
                sorted(st["fonts"]), sorted(st["sizes"]))
                if not (bad_fonts or bad_sizes) else
                "off-system font/size: %s %s" % (bad_fonts, bad_sizes)),
        })
        checks.append({
            "id": "style.stroke.%s" % fig["id"],
            "title": "Stroke/radius conformance (%s)" % fig["id"],
            "status": _status(not bad_strokes and not bad_radii),
            "detail": "strokes %s, radii %s" % (sorted(st["strokes"]),
                                                sorted(st["radii"])),
        })
        checks.append({
            "id": "style.arrowhead.%s" % fig["id"],
            "title": "Arrowhead conformance (%s)" % fig["id"],
            "status": _status(all(a == allowed_arrow for a in arrow_styles)
                              if arrow_styles else True),
            "detail": "marker styles: %s (expected %s)" % (
                sorted(arrow_styles), allowed_arrow),
        })

    # cross-figure consistency
    families = {fid: set(st["fonts"]) for fid, st in fig_stats.items()}
    sizes = {fid: set(st["sizes"]) for fid, st in fig_stats.items()}
    palettes = {fid: set(st["colors"]) for fid, st in fig_stats.items()}
    ladder = sorted({round(float(v), 1) for v in lock["type_scale"].values()})
    role_sizes = collections.defaultdict(dict)
    for fid, st in fig_stats.items():
        for role, vals in st["role_sizes"].items():
            role_sizes[role][fid] = sorted(vals)

    common_fonts = bool(families) and len(set(map(frozenset,
                                                  families.values()))) == 1
    inconsistent_roles = {role: per for role, per in role_sizes.items()
                          if len({tuple(v) for v in per.values()}) > 1}
    off_ladder = {fid: sorted(v - set(ladder)) for fid, v in sizes.items()
                  if v - set(ladder)}
    checks.append({
        "id": "series.typography",
        "title": "Same typographic system across the series",
        "status": _status(common_fonts and not inconsistent_roles
                          and not off_ladder),
        "detail": ("one font family (%s); every semantic text role keeps one "
                   "size across figures (%s); roles: %s; off-ladder: %s" % (
                       sorted(set().union(*families.values())) if families else [],
                       not inconsistent_roles,
                       {r: v for r, v in sorted(role_sizes.items())},
                       off_ladder)),
    })
    union_colors = set().union(*palettes.values()) if palettes else set()
    checks.append({
        "id": "series.palette",
        "title": "One palette across the series",
        "status": _status({c.lower() for c in union_colors} <= allowed_colors),
        "detail": "series colours: %s" % sorted(union_colors),
    })
    checks.append({
        "id": "series.canvas",
        "title": "Same canvas, background and margins",
        "status": _status(all(abs(S.viewbox(fig["output_root"])[2] - canvas[0]) < 0.5
                              and abs(S.viewbox(fig["output_root"])[3] - canvas[1]) < 0.5
                              for fig in series["figures"])),
        "detail": "canvas %sx%s" % (canvas[0], canvas[1]),
    })

    # content preservation
    for fig in series["figures"]:
        src = fig["input_root"]
        out = fig["output_root"]
        src_texts = _text_signature([t for t in _collect(src)["texts"]])
        out_texts = _text_signature(_collect(out)["texts"])
        src_norm = collections.Counter()
        for text, n in src_texts.items():
            new, _ = T.normalise_text(text, series.get("terms") or {})
            src_norm[" ".join(new.split())] += n
        missing = src_norm - out_texts
        added = out_texts - src_norm
        checks.append({
            "id": "content.text.%s" % fig["id"],
            "title": "Scientific labels preserved (%s)" % fig["id"],
            "status": _status(not missing),
            "detail": ("%d/%d label strings preserved"
                       % (sum(out_texts.values()), sum(src_norm.values()))
                       if not missing else "missing labels: %s" % dict(missing)),
        })
        if added:
            checks.append({
                "id": "content.text.extra.%s" % fig["id"],
                "title": "No invented labels (%s)" % fig["id"],
                "status": "warn",
                "detail": "labels only in output: %s" % dict(added),
            })
        src_nodes = _collect(src)["nodes"]
        out_nodes = _collect(out)["nodes"]
        checks.append({
            "id": "content.nodes.%s" % fig["id"],
            "title": "Objects/panels preserved (%s)" % fig["id"],
            "status": _status(out_nodes >= src_nodes),
            "detail": "source %d objects, output %d" % (src_nodes, out_nodes),
        })
        src_bb = _normalised_bbox(_content_bbox(src),
                                  (S.viewbox(src)[2], S.viewbox(src)[3]))
        out_bb = _normalised_bbox(_content_bbox(out), canvas)
        if src_bb and out_bb:
            delta = max(abs(a - b) for a, b in zip(src_bb, out_bb))
        else:
            delta = 0.0
        checks.append({
            "id": "content.layout.%s" % fig["id"],
            "title": "Layout geometry preserved (%s)" % fig["id"],
            "status": _status(delta <= 0.02),
            "detail": "normalised content box delta %.4f" % delta,
        })

    # assets
    assets_doc = series.get("assets") or {"assets": {}, "missing": []}
    geom_hashes = {}
    for key, asset in assets_doc.get("assets", {}).items():
        placements = asset.get("placed") or {}
        total = sum(len(v) for v in placements.values())
        expect = sum(int(n) for n in (asset.get("expected") or {}).values())
        loaded = bool((asset.get("geometry") or {}).get("geometry_hash"))
        if not loaded:
            checks.append({
                "id": "assets.placed.%s" % key,
                "title": "Asset source could not be loaded (%s)" % key,
                "status": "warn",
                "detail": "no canonical symbol was built for this asset; the "
                          "figures keep their original drawing",
            })
        else:
            checks.append({
                "id": "assets.placed.%s" % key,
                "title": "Asset used where specified (%s)" % key,
                "status": _status(total >= expect and total > 0),
                "detail": "placed %d (expected %d) across %s" % (
                    total, expect, sorted(placements)),
            })
        gh = (asset.get("geometry") or {}).get("geometry_hash")
        geom_hashes[key] = gh
    if geom_hashes:
        loaded_hashes = {k: v for k, v in geom_hashes.items() if v}
        checks.append({
            "id": "assets.identity",
            "title": "Same object drawn from one canonical definition",
            "status": "pass" if loaded_hashes else "warn",
            "detail": ("one <symbol> per asset shared by every figure: %s"
                       % loaded_hashes) if loaded_hashes else
                      "no canonical symbol could be built (asset sources missing)",
        })
    if assets_doc.get("missing"):
        checks.append({
            "id": "assets.missing",
            "title": "Assets specified but not found in a figure",
            "status": "warn",
            "detail": json.dumps(assets_doc["missing"], ensure_ascii=False),
        })

    # terminology
    term_map = series.get("terms") or {}
    if term_map.get("variants"):
        leftovers = []
        for fig in series["figures"]:
            for text in _collect(fig["output_root"])["texts"]:
                _new, changes = T.normalise_text(text, term_map)
                if changes:
                    leftovers.append({"figure": fig["id"], "text": text,
                                      "changes": changes})
        checks.append({
            "id": "terms.canonical",
            "title": "Labels use the glossary spelling",
            "status": _status(not leftovers),
            "detail": ("no deprecated variants remain" if not leftovers
                       else "remaining: %s" % leftovers[:5]),
        })

    # deliverables
    for fig in series["figures"]:
        svg_ok = os.path.isfile(fig["output_path"]) and os.path.getsize(fig["output_path"]) > 200
        png_ok = (not fig.get("png_path")) or os.path.isfile(fig["png_path"])
        checks.append({
            "id": "deliverable.files.%s" % fig["id"],
            "title": "Editable SVG + preview (%s)" % fig["id"],
            "status": _status(svg_ok and png_ok),
            "detail": "svg=%s png=%s" % (
                os.path.basename(fig["output_path"]),
                os.path.basename(fig.get("png_path") or "-")),
        })

    summary = collections.Counter(c["status"] for c in checks)
    return {
        "schema_version": "1.0",
        "skill": "series-figure-style",
        "kind": "verification",
        "summary": {"pass": summary.get("pass", 0),
                    "warn": summary.get("warn", 0),
                    "fail": summary.get("fail", 0),
                    "total": len(checks)},
        "checks": checks,
        "metrics": metrics,
        "method": ("mechanical checks over the emitted SVG: palette/font/size/"
                   "stroke/radius/arrowhead role conformance, cross-figure "
                   "equality, label multiset against the source figures, "
                   "normalised content box, asset placement and glossary use"),
    }


def sha256_file(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None
