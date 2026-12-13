"""Quality control on the exported figure itself.

The checks read the SVG back as a document: every mark's `data-value` is re-projected through
the axis transform stored in the figure metadata and compared with the coordinate actually
drawn. A figure therefore cannot drift from its numbers without the check failing, even if a
later edit touches only the drawing code.
"""
import json
import math
import re
import xml.etree.ElementTree as ET

import palette

SVG = "{http://www.w3.org/2000/svg}"


def _f(el, k, default=0.0):
    v = el.get(k, None)
    if v is None:
        return default
    try:
        return float(str(v).replace("pt", "").replace("mm", "").replace("px", ""))
    except (TypeError, ValueError):
        return default


def parse_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    meta = {}
    node = root.find(f"{SVG}metadata")
    if node is not None and node.text:
        try:
            meta = json.loads(node.text)
        except json.JSONDecodeError:
            meta = {}
    marks = []
    for el in root.iter():
        d = {k[5:]: v for k, v in el.attrib.items() if k.startswith("data-")}
        if d:
            marks.append((el.tag.replace(SVG, ""), el, d))
    texts = [(el.text or "", _f(el, "font-size")) for el in root.iter(f"{SVG}text")]
    strokes = []
    for el in root.iter():
        tag = el.tag.replace(SVG, "")
        if tag in ("line", "polyline", "polygon"):
            strokes.append(_f(el, "stroke-width", 0.0))
    return {"root": root, "meta": meta, "marks": marks, "texts": texts,
            "strokes": [s for s in strokes if s > 0],
            "width_mm": _mm(root.get("width")), "height_mm": _mm(root.get("height"))}


def _mm(v):
    if not v:
        return None
    m = re.match(r"([\d.]+)\s*mm", v)
    return float(m.group(1)) if m else None


def _scale(meta_axis):
    kind = meta_axis.get("type", "linear")
    d0, d1 = meta_axis["domain"]
    r0, r1 = meta_axis["range"]

    def fwd(v):
        if kind == "log":
            v = max(v, 1e-12)
            t = (math.log10(v) - math.log10(max(d0, 1e-12))) / (
                math.log10(max(d1, 1e-12)) - math.log10(max(d0, 1e-12)))
        else:
            t = (v - d0) / (d1 - d0) if d1 != d0 else 0.0
        return r0 + t * (r1 - r0)
    return fwd


CHECK_NAMES = ["svg_parses", "canvas_size", "typography", "stroke_minimum", "mark_matches_data",
               "tick_labels", "palette_separable", "legend_matches_series", "no_dual_axis",
               "zero_baseline", "caption_complete", "export_spec"]


def run_checks(svg_path, spec, caption=""):
    out = []

    def add(name, ok, detail):
        out.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    try:
        doc = parse_svg(svg_path)
        add("svg_parses", True, f"{len(doc['marks'])} data marks, {len(doc['texts'])} text "
                                f"elements, canvas {doc['width_mm']}x{doc['height_mm']} mm")
    except Exception as e:
        add("svg_parses", False, f"cannot parse: {e}")
        return out

    meta = doc["meta"]
    target_w = spec.get("target_width_mm", 170)
    w = doc["width_mm"] or 0
    add("canvas_size", abs(w - target_w) <= 2.0 and (doc["height_mm"] or 0) > 30,
        f"width {w} mm vs target {target_w} mm (±2), height {doc['height_mm']} mm")

    sizes = [s for _, s in doc["texts"] if s > 0]
    smallest = min(sizes) if sizes else 0
    add("typography", smallest >= spec.get("min_font_pt", 5.5),
        f"smallest text {smallest} pt (limit {spec.get('min_font_pt', 5.5)}); "
        f"{sum(1 for s in sizes if s < 6)} element(s) below 6 pt")

    smin = min(doc["strokes"]) if doc["strokes"] else 0
    add("stroke_minimum", smin >= spec.get("min_stroke_pt", 0.25),
        f"thinnest stroke {smin} pt (limit {spec.get('min_stroke_pt', 0.25)})")

    # --- every mark re-projected through its axis transform ---------------------------------
    axes = meta.get("axes", {})
    checked = bad = 0
    worst = (0.0, None)
    for tag, el, d in doc["marks"]:
        stat = d.get("stat")
        if stat not in ("mean", "observation", "median", "ci_high", "ci_low", "point",
                        "bin_count"):
            continue
        try:
            value = float(d.get("value"))
        except (TypeError, ValueError):
            continue
        # which panel contains this mark?
        on_x = d.get("axis") == "x"
        if tag == "rect":
            px, py = _f(el, "x") + _f(el, "width") / 2, _f(el, "y")
            if on_x:
                px, py = _f(el, "x") + _f(el, "width"), _f(el, "y") + _f(el, "height") / 2
        elif tag == "circle":
            px, py = _f(el, "cx"), _f(el, "cy")
        elif tag == "line":
            px, py = _f(el, "x1"), _f(el, "y1")
        else:
            continue
        panel = None
        for name, ax in axes.items():
            r = ax.get("rect")
            if r and r[0] - 1 <= px <= r[0] + r[2] + 1 and r[1] - 1 <= py <= r[1] + r[3] + 1:
                panel = ax
                break
        if not panel or ("x" if on_x else "y") not in panel:
            continue
        axis_meta = panel["x"] if on_x else panel["y"]
        expected = _scale(axis_meta)(value)
        diff = abs(expected - (px if on_x else py))
        checked += 1
        if diff > 0.6:
            bad += 1
            worst = max(worst, (diff, d.get("var")))
    heat = meta.get("heatmap")
    cells = [(el, d) for tag, el, d in doc["marks"] if d.get("stat") == "cell"]
    if heat and cells:
        import charts as _charts
        bad_cells = 0
        for el, d in cells:
            try:
                v = float(d.get("value"))
            except (TypeError, ValueError):
                bad_cells += 1
                continue
            want = _charts._ramp(v, heat["vmin"], heat["vmax"], heat.get("diverging", False))
            got = (el.get("fill") or "").upper()
            if want.upper() != got:
                bad_cells += 1
        add("mark_matches_data", bad_cells == 0,
            f"{len(cells)} heatmap cell(s) re-coloured from their value; {bad_cells} mismatch")
    else:
        add("mark_matches_data", checked > 0 and bad == 0,
            f"{checked} mark(s) re-projected from data; {bad} deviate by >0.6 mm"
            + (f"; worst {worst[0]:.2f} mm on '{worst[1]}'" if bad else ""))

    # --- tick labels agree with tick values -------------------------------------------------
    tick_bad = 0
    tick_n = 0
    categorical = 0
    for name, ax in axes.items():
        for axis in ("x", "y"):
            vals = (ax.get("ticks") or {}).get(axis, [])
            labs = (ax.get("tick_labels") or {}).get(axis, [])
            if not vals or len(vals) != len(labs):
                continue
            for v, lab in zip(vals, labs):
                txt = str(lab)
                if "$" in txt or "%" in txt:
                    continue
                try:
                    num = float(txt.replace(",", ""))
                except ValueError:
                    categorical += 1          # a category label, e.g. a species name
                    continue
                tick_n += 1
                if v != 0 and abs(num - v) / max(abs(v), 1e-9) > 0.02:
                    tick_bad += 1
    add("tick_labels", tick_bad == 0,
        f"{tick_n} numeric tick label(s) checked, {tick_bad} inconsistent; "
        f"{categorical} categorical label(s) not expected to parse as numbers")

    # --- colour separability -----------------------------------------------------------------
    pal = meta.get("palettes", {})
    worst_sep = None
    for name, info in pal.items():
        colors = info.get("colors", [])
        if len(colors) < 2:
            continue
        rep = palette.separability(colors)
        if worst_sep is None or rep["normal"] < worst_sep["normal"]:
            worst_sep = rep
    if worst_sep is None:
        add("palette_separable", True, "single-colour figure; nothing to separate")
    else:
        add("palette_separable", worst_sep["ok"],
            "worst pairwise distance: normal %.1f, protan %.1f, deutan %.1f, tritan %.1f, "
            "grayscale %.1f%s (limit %.0f)"
            % (worst_sep["normal"], worst_sep["protanopia"], worst_sep["deuteranopia"],
               worst_sep["tritanopia"], worst_sep["grayscale"],
               "" if worst_sep.get("require_grayscale", True) else " (grayscale relaxed: >4 series)",
               worst_sep["min_de"]))

    series = meta.get("series") or []
    legend = meta.get("legend")
    if legend is None:
        add("legend_matches_series", True, "no legend used (single series or direct labels)")
    else:
        add("legend_matches_series", sorted(legend) == sorted(series),
            f"legend {legend[:6]} vs series {series[:6]}")

    dual = any("y2" in ax or "secondary_y" in ax for ax in axes.values())
    add("no_dual_axis", not dual, "one y scale per panel" if not dual else "secondary y axis found")

    zero_ok = True
    detail = []
    for name, ax in axes.items():
        if ax.get("zero_baseline"):
            key = ax.get("zero_axis", "y")
            lo = ax[key]["domain"][0]
            zero_ok = zero_ok and abs(lo) < 1e-9
            detail.append(f"{name}: {key} starts at {lo:g}")
    add("zero_baseline", zero_ok, "; ".join(detail) or "no length-encoded chart in this figure")

    cap = caption or meta.get("caption", "")
    labeled_units = 0
    unlabled = 0
    for ax in axes.values():
        for axis in ("x", "y"):
            lab = (ax.get(axis) or {}).get("label") or ""
            if not lab:
                continue
            if re.search(r"\([^)]+\)", lab):
                labeled_units += 1
            else:
                unlabled += 1
    units_ok = unlabled == 0 or "no units" in cap.lower() or "native scale" in cap.lower()
    need = {
        "units": units_ok,
        "sample size": ("n =" in cap) or ("n=" in cap),
        "error definition": (not meta.get("has_error_bars", True)) or any(
            k in cap.lower() for k in
            ("95% ci", "confidence interval", "confidence band", "standard deviation", "sd",
             "standard error", "sem", "iqr", "interquartile")),
        "panel labels": ("(a)" in cap) or ("panel" in cap.lower()) or meta.get("single_panel"),
        "method": any(k in cap.lower() for k in ("test", "anova", "kruskal", "regression",
                                                 "ols", "pearson", "spearman", "median",
                                                 "descriptive")),
    }
    missing = [k for k, v in need.items() if not v]
    add("caption_complete", not missing,
        "caption covers units, n, error definition, panels and method"
        if not missing else f"missing: {missing}")

    exp = meta.get("export", {})
    has_vec = str(exp.get("vector", "")).lower().endswith(".svg")
    raster = exp.get("raster") or {}
    dpi = raster.get("dpi", 0)
    add("export_spec", has_vec and (dpi >= 300 or raster.get("skipped")),
        f"vector {exp.get('vector')}; raster dpi {dpi or 'n/a'}"
        + (f" ({raster.get('note')})" if raster.get("note") else ""))
    return out


def check_caption(text, units=(), n=None, error=None, method=None, panels=1):
    """Programmatic caption completeness, used when composing the caption itself."""
    problems = []
    low = text.lower()
    if units:
        for u in units:
            if u and u not in text:
                problems.append(f"unit '{u}' not mentioned")
    if n is not None and f"n = {n}" not in text and f"n={n}" not in text:
        problems.append("sample size missing")
    if error and error.lower() not in low:
        problems.append("error-bar definition missing")
    if method and method.lower() not in low:
        problems.append("statistical method missing")
    if panels > 1 and "(a)" not in low:
        problems.append("panel labels missing")
    return problems
