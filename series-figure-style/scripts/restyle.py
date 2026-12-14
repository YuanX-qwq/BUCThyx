"""Apply one style lock to individual figures.

The restyle pass never moves content: it only rewrites paint, typography,
stroke geometry and arrowheads, plus it injects the shared defs (arrowheads,
asset symbols) and records roles as ``data-role`` attributes so later edits
can be made in the same system.
"""

from __future__ import annotations

import collections
import copy
import hashlib
import math
import re

import svgcore as S
import stylelock as L

ROLE_KEYWORDS = (
    ("title", ("title", "heading", "headline", "h1", "figure-title")),
    ("subtitle", ("subtitle", "subhead", "kicker", "tagline")),
    ("caption", ("caption", "note", "footnote", "source", "legend",
                 "annotation", "axis", "tick", "small")),
    ("micro", ("micro", "fine", "unit", "sup")),
    ("label", ("label", "node", "tag", "chip", "value", "text")),
)


def _classify_text(el, size_role, inside_node):
    for attr in ("data-role", "class", "id", "aria-label"):
        raw = (el.get(attr) or "").lower()
        if not raw:
            continue
        for role, keys in ROLE_KEYWORDS:
            if any(k in raw for k in keys):
                return role
    if size_role in ("title", "subtitle", "micro", "caption"):
        return size_role
    if inside_node:
        return "label"
    return "label" if size_role == "label" else size_role


def _explicit_signal(el):
    raw = " ".join((el.get(a) or "") for a in ("class", "id", "data-role")).lower()
    return any(k in raw for k in ("error", "warn", "alert", "critical", "fail"))


def _shape_area(b):
    return max(1.0, (b[2] - b[0]) * (b[3] - b[1]))


def _contains(outer, inner, tol=0.5):
    return (outer[0] - tol <= inner[0] and outer[1] - tol <= inner[1]
            and outer[2] + tol >= inner[2] and outer[3] + tol >= inner[3])


def _first_stop_color(grad):
    for el in grad.iter():
        if S.local(el.tag) in ("stop", "stop-color"):
            c = S.parse_color(S.get_style(el, "stop-color")
                              or S.get_style(el, "stop-colour"))
            if c:
                return c
            c = S.parse_color(el.get("stop-color"))
            if c:
                return c
    return None


def build_gradient_map(root):
    out = {}
    for el in root.iter():
        if S.local(el.tag) in ("linearGradient", "radialGradient", "pattern"):
            ident = el.get("id")
            if not ident:
                continue
            c = _first_stop_color(el)
            if c is not None:
                out[ident] = S.to_hex(c)
            elif S.local(el.tag) == "pattern":
                out[ident] = None
    return out


def canonical_arrow_path(style):
    if style == "open":
        return "M1,0 L9,5 L1,10"
    if style == "chevron":
        return "M2,1 L8,5 L2,9"
    if style == "bar":
        return "M8,0 L10,0 L10,10 L8,10 Z"
    return "M0,0 L10,5 L0,10 Z"


def _rewrite_marker(marker, lock, gradient_map):
    style = lock["arrowhead"]["style"]
    color_role = None
    fill_v = S.get_style(marker, "fill")
    stroke_v = S.get_style(marker, "stroke")
    probe = fill_v if (fill_v and fill_v != "none") else stroke_v
    if probe:
        color_role, _ = L.resolve_color(lock, probe)
    color_role = color_role or "ink"
    color = L.color_of(lock, color_role)
    for child in list(marker):
        marker.remove(child)
    path = S.new("path")
    path.set("d", canonical_arrow_path(style))
    if style in ("solid", "bar"):
        path.set("fill", color)
        path.set("stroke", "none")
    else:
        path.set("fill", "none")
        path.set("stroke", color)
        path.set("stroke-width", "1.6")
        path.set("stroke-linecap", "round")
        path.set("stroke-linejoin", "round")
    marker.append(path)
    for k, v in (("markerWidth", "10"), ("markerHeight", "10"), ("refX", "9"),
                 ("refY", "5"), ("orient", "auto"), ("markerUnits", "strokeWidth")):
        marker.set(k, v)
    for k in ("fill", "stroke", "style"):
        marker.attrib.pop(k, None)
    marker.set("data-role", "arrowhead")
    marker.set("data-style", style)
    return color_role


def apply_colors(el, lock, gradient_map, role_hint=None):
    """Rewrite fill / stroke / stop-color to palette roles."""
    changed = []
    for attr in ("fill", "stroke", "stop-color"):
        v = S.get_style(el, attr)
        if v is None:
            continue
        low = v.strip().lower()
        if low.startswith("url("):
            ident = re.search(r"url\(#([^)]+)\)", v)
            hx = gradient_map.get(ident.group(1)) if ident else None
            if hx:
                role, hexv = L.resolve_color(lock, hx)
                if hexv:
                    S.set_style(el, attr, hexv)
                    changed.append((attr, hx, role))
            continue
        if low in ("none", "transparent"):
            continue
        if low in ("currentcolor", "inherit"):
            role = role_hint or "ink"
            S.set_style(el, attr, L.color_of(lock, role))
            changed.append((attr, low, role))
            continue
        role, hexv = L.resolve_color(lock, v)
        if hexv:
            S.set_style(el, attr, hexv)
            changed.append((attr, low, role))
    return changed


def apply_opacity(el):
    for prop in ("fill-opacity", "stroke-opacity"):
        raw = S.get_style(el, prop)
        if raw is None:
            continue
        try:
            a = float(str(raw).strip().rstrip("%"))
            if str(raw).strip().endswith("%"):
                a /= 100.0
        except ValueError:
            S.set_style(el, prop, None)
            continue
        paint = "fill" if prop == "fill-opacity" else "stroke"
        val = S.get_style(el, paint)
        c = S.parse_color(val) if val else None
        if c is not None:
            S.set_style(el, paint, S.to_hex(c, c[3] * max(0.0, min(1.0, a))))
        S.set_style(el, prop, None)


def apply_text(el, lock, size_role, role, on_fill_rgb):
    family_role, family = L.resolve_family(lock, S.get_style(el, "font-family"))
    S.set_style(el, "font-family", family)
    S.set_style(el, "font-size",
                S.fmt_num(lock["type_scale"].get(size_role,
                                                 lock["type_scale"]["label"])))
    weight = S.get_style(el, "font-weight")
    wmap = lock["fonts"]["weights"]
    if role in ("title", "subtitle"):
        # headings carry the series' emphasis whatever the source used
        S.set_style(el, "font-weight", str(wmap.get("bold", 600)))
    elif weight:
        wl = str(weight).lower()
        if wl in ("bold", "bolder", "700", "800", "900"):
            weight = wmap.get("bold", 600)
        elif wl in ("medium", "500", "600"):
            weight = wmap.get("medium", 500)
        else:
            weight = wmap.get("regular", 400)
        S.set_style(el, "font-weight", str(weight))
    else:
        S.set_style(el, "font-weight", str(wmap.get("regular", 400)))
    S.set_style(el, "letter-spacing", None)
    S.set_style(el, "text-decoration", None)
    # colour by semantic role, so every figure in the series matches
    if _explicit_signal(el):
        role_color = "signal"
    elif on_fill_rgb is not None:
        role_color = ("surface" if S.contrast_ratio(on_fill_rgb,
                                                    (255, 255, 255)) >= 2.6
                      else "ink")
    elif role in ("caption", "micro"):
        role_color = "ink_muted"
    else:
        role_color = "ink"
    S.set_style(el, "fill", L.color_of(lock, role_color))
    el.set("data-role", "text:" + role)
    el.set("data-color-role", role_color)
    return {"role": role, "color": role_color, "font": family_role}


def apply_shape(el, lock, gradient_map):
    tag = S.local(el.tag)
    apply_opacity(el)
    changed = apply_colors(el, lock, gradient_map)
    if S.get_style(el, "filter"):
        S.set_style(el, "filter", None)
    if tag in S.SHAPE_TAGS:
        sw = S.get_style(el, "stroke-width")
        if sw and S.get_style(el, "stroke", "none") not in ("none", None):
            S.set_style(el, "stroke-width",
                        S.fmt_num(L.resolve_stroke(lock, sw)[1]))
        if S.get_style(el, "stroke") not in (None, "none"):
            S.set_style(el, "stroke-linecap", "round")
            S.set_style(el, "stroke-linejoin", "round")
        if tag == "rect":
            rx = S.get_style(el, "rx")
            if rx:
                role, val = L.resolve_radius(lock, rx)
                w = S.num(el, "width")
                h = S.num(el, "height")
                limit = max(0.0, min(w, h) / 2.0)
                val = min(val, limit)
                S.set_style(el, "rx", S.fmt_num(val))
                S.set_style(el, "ry", S.fmt_num(val))
                el.set("data-radius-role", role)
        if not el.get("data-role"):
            el.set("data-role", "shape")
    return changed


def _collect_filled_shapes(root):
    shapes = []
    for el, ctm in S.walk(root):
        tag = S.local(el.tag)
        if tag not in S.SHAPE_TAGS:
            continue
        fill = S.get_style(el, "fill")
        if fill is None or fill in ("none", "transparent"):
            continue
        c = S.parse_color(fill)
        if c is None:
            continue
        b = S.element_bbox(el, ctm)
        if not b:
            continue
        shapes.append((b, c, el))
    shapes.sort(key=lambda t: _shape_area(t[0]))
    return shapes


def restyle_figure(root, lock, fig_id, source_name=None, canvas=None):
    """Restyle one loaded SVG tree in place; return a small report."""
    gradient_map = build_gradient_map(root)
    canvas = canvas or (lock["canvas"]["width"], lock["canvas"]["height"])

    marker_roles = {}
    for el in list(root.iter()):
        if S.local(el.tag) == "marker":
            marker_roles[el.get("id")] = _rewrite_marker(el, lock, gradient_map)

    filled = _collect_filled_shapes(root)
    report = {
        "figure_id": fig_id,
        "source": source_name,
        "colors_before": [],
        "colors_after": [],
        "text_roles": collections.Counter(),
        "color_roles": collections.Counter(),
        "nodes": 0,
        "connectors": 0,
        "texts": 0,
        "shapes": 0,
        "markers": sorted([k for k in marker_roles if k]),
        "size_roles": collections.Counter(),
    }

    for el, ctm in list(S.walk(root)):
        tag = S.local(el.tag)
        if tag in ("defs", "clipPath", "mask", "symbol", "marker", "filter",
                   "linearGradient", "radialGradient", "pattern", "style",
                   "title", "desc", "metadata"):
            continue
        if tag in S.TEXT_TAGS:
            b = S.element_bbox(el, ctm)
            on_fill = None
            if b:
                center = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
                for (sb, sc, _) in filled:
                    if _contains(sb, b) or (sb[0] <= center[0] <= sb[2]
                                            and sb[1] <= center[1] <= sb[3]):
                        if S.luminance(sc) < 0.9 or True:
                            on_fill = sc
                        break
            size_role, _ = L.resolve_size(lock, S.get_style(
                el, "font-size", lock["type_scale"]["label"]), fig_id)
            role = _classify_text(el, size_role, on_fill is not None)
            info = apply_text(el, lock, size_role, role, on_fill)
            report["text_roles"][role] += 1
            report["size_roles"][size_role] += 1
            report["color_roles"][info["color"]] += 1
            report["texts"] += 1
            continue
        if tag == "textPath":
            continue
        changed = apply_shape(el, lock, gradient_map)
        for attr, src, role in changed:
            report["colors_before"].append(src)
            report["color_roles"][role] += 1
            report["colors_after"].append(L.color_of(lock, role))
        if tag in S.SHAPE_TAGS:
            report["shapes"] += 1
            if S.get_style(el, "marker-end") or S.get_style(el, "marker-start"):
                report["connectors"] += 1
                el.set("data-role", "connector")
            elif tag == "rect" and S.get_style(el, "fill") not in (None, "none"):
                report["nodes"] += 1
        elif tag in ("g", "svg") and el.get("id"):
            if not el.get("data-role"):
                el.set("data-role", "group")

    report["colors_before"] = sorted(set(report["colors_before"]))
    report["colors_after"] = sorted(set(report["colors_after"]))
    _normalise_canvas(root, canvas)
    _ensure_background(root, lock)
    _drop_unused_defs(root)
    _add_metadata(root, lock, fig_id, source_name)
    return report


def _normalise_canvas(root, canvas):
    cw, ch = float(canvas[0]), float(canvas[1])
    x, y, iw, ih = S.viewbox(root)
    root.set("width", S.fmt_num(cw))
    root.set("height", S.fmt_num(ch))
    root.set("viewBox", "%s %s %s %s" % (S.fmt_num(0), S.fmt_num(0),
                                         S.fmt_num(cw), S.fmt_num(ch)))
    if abs(iw - cw) < 0.5 and abs(ih - ch) < 0.5 and abs(x) < 0.5 and abs(y) < 0.5:
        return
    k = min(cw / iw, ch / ih)
    tx = (cw - iw * k) / 2.0 - x * k
    ty = (ch - ih * k) / 2.0 - y * k
    wrapper = S.new("g")
    wrapper.set("id", "canvas-content")
    wrapper.set("data-role", "canvas")
    wrapper.set("transform", "translate(%s %s) scale(%s)" % (
        S.fmt_num(tx), S.fmt_num(ty), S.fmt_num(k)))
    for child in list(root):
        if S.local(child.tag) in ("defs", "title", "desc", "metadata"):
            continue
        root.remove(child)
        wrapper.append(child)
    root.append(wrapper)


def _ensure_background(root, lock):
    for child in S.children(root):
        tag = S.local(child.tag)
        if tag != "rect":
            continue
        w = S.num(child, "width")
        h = S.num(child, "height")
        if (w >= lock["canvas"]["width"] - 1
                and h >= lock["canvas"]["height"] - 1):
            S.set_style(child, "fill", L.color_of(lock, "surface"))
            S.set_style(child, "stroke", None)
            child.set("data-role", "background")
            return
    bg = S.new("rect", {"x": 0, "y": 0,
                        "width": S.fmt_num(lock["canvas"]["width"]),
                        "height": S.fmt_num(lock["canvas"]["height"]),
                        "fill": L.color_of(lock, "surface"),
                        "data-role": "background"})
    root.insert(0, bg)


def _referenced_ids(root):
    refs = set()
    for el in root.iter():
        for v in el.attrib.values():
            if "url(#" in v:
                for ident in re.findall(r"url\(#([^)]+)\)", v):
                    refs.add(ident)
        for attr in ("href", "{http://www.w3.org/1999/xlink}href"):
            v = el.get(attr)
            if v and v.startswith("#"):
                refs.add(v[1:])
    return refs


def _drop_unused_defs(root):
    defs = [el for el in root.iter() if S.local(el.tag) == "defs"]
    refs = _referenced_ids(root)
    drop_tags = {"linearGradient", "radialGradient", "filter", "pattern",
                 "clipPath", "mask"}
    for d in defs:
        for child in list(d):
            if S.local(child.tag) in drop_tags and child.get("id") not in refs:
                d.remove(child)
    # drop now empty defs
    for d in defs:
        if len(list(d)) == 0:
            for parent in root.iter():
                if d in list(parent):
                    parent.remove(d)
                    break


def _add_metadata(root, lock, fig_id, source_name):
    root.set("data-skill", L.SKILL_NAME)
    root.set("data-series-id", str(lock.get("series_id")))
    root.set("data-style-lock", "%s/%s" % (lock.get("series_id"),
                                           lock.get("schema_version")))
    root.set("data-figure-id", fig_id)
    if source_name:
        root.set("data-source", source_name)
    title = S.new("title")
    title.text = "%s - %s (unified series figure)" % (fig_id, lock.get("series_id"))
    desc = S.new("desc")
    desc.text = ("Restyled from %s with the series style lock "
                 "(palette/typography/stroke/arrowhead roles). Layout, node "
                 "count, reading order and scientific labels are unchanged."
                 % (source_name or "source figure"))
    existing_title = [c for c in S.children(root) if S.local(c.tag) == "title"]
    existing_desc = [c for c in S.children(root) if S.local(c.tag) == "desc"]
    for el in existing_title + existing_desc:
        root.remove(el)
    root.insert(0, desc)
    root.insert(0, title)
