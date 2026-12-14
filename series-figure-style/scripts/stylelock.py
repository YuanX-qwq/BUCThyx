"""Build and resolve the series style lock.

The lock is the single source of truth for the visual rules of one series:
palette roles, font family and type scale, stroke weights, corner radius,
arrowhead shape and the mapping tables that turn every source value found in
the figures into one of those roles.

Design notes
------------
* Mapping tables are *global to the series* (built from every figure at once).
  Two figures that use the same source colour therefore land on the same role,
  which is what makes a series look unified without touching layout.
* Every figure's dominant category colour maps to the same ``accent`` role, so
  the main objects of all figures share one colour even when the sources did
  not.  Secondary categories keep their hue but inherit the accent's lightness
  and chroma, so they stay distinguishable and still look like one system.
* Typographic roles are assigned per figure by rank, anchored on the largest
  text of the series, so every figure climbs the same ladder even when their
  absolute point sizes differ.
* Stroke widths collapse to ``base`` (with ``hairline`` for genuine hairlines)
  because a series reads as unified only when connector weights match.
* Mappings are stored by role, not by hex, so re-running the skill with a new
  palette restyles the same figures coherently.
"""

from __future__ import annotations

import collections
import json
import math
import os

import svgcore as S

SCHEMA_VERSION = "1.0"
SKILL_NAME = "series-figure-style"

DEFAULT_SPEC = {
    "series_id": "series",
    "canvas": {"width": 1200, "height": 700},
    "palette": {
        "ink": "#12263A",
        "ink_muted": "#55677A",
        "surface": "#FFFFFF",
        "panel": "#F4F7FA",
        "rule": "#D5DEE6",
        "accent": "#1F6FB2",
        "accent_soft": "#DCE8F4",
        "signal": "#C8553D",
        "neutral": "#8C9AA6",
    },
    "fonts": {
        "primary": "Inter",
        "fallback": "DejaVu Sans",
        "mono": "DejaVu Sans Mono",
        "stack": 'Inter, "DejaVu Sans", Arial, Helvetica, sans-serif',
        "weights": {"regular": 400, "medium": 500, "bold": 600},
    },
    "type_scale": {"title": 26, "subtitle": 18, "label": 15, "caption": 12,
                   "micro": 10},
    "stroke": {"hairline": 1.0, "base": 1.5, "emphasis": 2.2},
    "radius": {"node": 10, "chip": 6},
    "arrowhead": {"style": "solid"},
    "icon": {"stroke": "ink", "fill": "accent_soft"},
}

PALETTE_ORDER = ["ink", "ink_muted", "surface", "panel", "rule", "accent",
                 "accent_soft", "signal", "neutral"]
CHROMA_ROLES = ["accent", "signal", "accent_2", "accent_3", "accent_4",
                "accent_5", "accent_6", "accent_7", "accent_8"]
SIZE_ROLES = ["micro", "caption", "label", "subtitle", "title"]
STROKE_ROLES = ["hairline", "base", "emphasis"]

_SPEC_ALIASES = {
    "colors": "palette", "colour": "palette", "colors_palette": "palette",
    "font": "fonts", "typography": "fonts", "font_family": "font_family",
    "fontFamily": "font_family", "font_size": "font_size",
    "font_sizes": "font_sizes", "stroke_width": "stroke_width",
    "strokeWidth": "stroke_width", "line_width": "stroke_width",
    "corner_radius": "radius", "rx": "radius", "canvas": "canvas",
    "arrowhead": "arrowhead", "arrow": "arrowhead", "series_id": "series_id",
    "style_id": "series_id", "theme": "theme",
}


def _as_hex(value):
    c = S.parse_color(value)
    return S.to_hex(c) if c is not None else None


def load_spec(path):
    spec = {}
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (ValueError, OSError):
            raw = {}
        if isinstance(raw, dict):
            spec = raw
    return normalize_spec(spec)


def normalize_spec(raw):
    """Accept many plausible style.json shapes and return a canonical spec."""
    spec = {"series_id": None, "canvas": None, "palette": {}, "font_family": None,
            "font_sizes": None, "stroke_width": None, "radius": None,
            "arrowhead": None, "font_weights": None, "font_stack": None}
    if not isinstance(raw, dict):
        return spec

    flat = dict(raw)
    for key in ("theme", "style", "tokens", "visual", "design", "spec"):
        if isinstance(flat.get(key), dict):
            for k, v in flat[key].items():
                flat.setdefault(k, v)

    def pick(*names):
        for n in names:
            if n in flat and flat[n] is not None:
                return flat[n]
        return None

    spec["series_id"] = pick("series_id", "style_id", "id", "series")

    canvas = pick("canvas", "size", "artboard", "viewport")
    if isinstance(canvas, dict):
        w = canvas.get("width") or canvas.get("w")
        h = canvas.get("height") or canvas.get("h")
        if w and h:
            spec["canvas"] = (float(w), float(h))
    elif isinstance(canvas, (list, tuple)) and len(canvas) >= 2:
        spec["canvas"] = (float(canvas[0]), float(canvas[1]))

    pal = pick("palette", "colors", "colours", "color_palette")
    if isinstance(pal, dict):
        for k, v in pal.items():
            hx = _as_hex(v)
            if hx:
                spec["palette"][str(k).strip().lower().replace(" ", "_")] = hx
    elif isinstance(pal, (list, tuple)):
        chroma_idx = 0
        for i, v in enumerate(pal):
            hx = _as_hex(v)
            if not hx:
                continue
            if S.saturation(S.parse_color(hx)) < 0.10:
                spec["palette"].setdefault("neutral", hx)
            else:
                role = CHROMA_ROLES[min(chroma_idx, len(CHROMA_ROLES) - 1)]
                spec["palette"].setdefault(role, hx)
                chroma_idx += 1
    for role in PALETTE_ORDER + CHROMA_ROLES:
        if role in flat:
            hx = _as_hex(flat[role])
            if hx:
                spec["palette"].setdefault(role, hx)

    fonts = pick("fonts", "font", "typography")
    if isinstance(fonts, dict):
        fam = fonts.get("family") or fonts.get("primary") or fonts.get("sans")
        if isinstance(fam, str) and fam.strip():
            spec["font_family"] = fam.strip()
        stack = fonts.get("stack") or fonts.get("family_stack")
        if isinstance(stack, str) and stack.strip():
            spec["font_stack"] = stack.strip()
        if isinstance(fonts.get("weights"), (dict, list)):
            spec["font_weights"] = fonts["weights"]
        if isinstance(fonts.get("sizes"), (dict, list)):
            spec.setdefault("font_sizes", fonts["sizes"])
    fam = pick("font_family", "fontFamily", "typeface")
    if isinstance(fam, str) and fam.strip():
        spec["font_family"] = fam.strip()

    sizes = pick("type_scale", "font_sizes", "font_size", "fontSizes", "sizes")
    if isinstance(sizes, dict):
        spec["font_sizes"] = {}
        for k, v in sizes.items():
            try:
                spec["font_sizes"][str(k).lower()] = float(v)
            except (TypeError, ValueError):
                continue
    elif isinstance(sizes, (int, float)):
        spec["font_sizes"] = {"base": float(sizes)}
    elif isinstance(sizes, (list, tuple)) and sizes:
        vals = []
        for v in sizes:
            try:
                vals.append(float(v))
            except (TypeError, ValueError):
                continue
        if vals:
            spec["font_sizes"] = dict(zip(SIZE_ROLES[-len(vals):], sorted(vals)))

    sw = pick("stroke_width", "strokeWidth", "stroke", "line_width",
              "lineWeight", "line_weight")
    if isinstance(sw, dict):
        sw = sw.get("width") or sw.get("base") or sw.get("stroke")
    try:
        if sw is not None:
            spec["stroke_width"] = float(sw)
    except (TypeError, ValueError):
        pass

    rad = pick("radius", "corner_radius", "cornerRadius", "rx", "rounding")
    if isinstance(rad, dict):
        rad = rad.get("node") or rad.get("base") or rad.get("value")
    try:
        if rad is not None:
            spec["radius"] = float(rad)
    except (TypeError, ValueError):
        pass

    ah = pick("arrowhead", "arrow_head", "arrow")
    if isinstance(ah, dict):
        ah = ah.get("style") or ah.get("shape") or ah.get("type")
    if isinstance(ah, str):
        spec["arrowhead"] = ah.strip().lower()

    weights = pick("font_weights", "weights", "fontWeight")
    if isinstance(weights, dict):
        spec["font_weights"] = weights
    return spec


# --------------------------------------------------------------------------
# statistics over the input figures
# --------------------------------------------------------------------------

def _new_stats():
    return {
        "colors": collections.Counter(),
        "color_context": collections.defaultdict(list),
        "families": collections.Counter(),
        "sizes": collections.Counter(),
        "strokes": collections.Counter(),
        "radii": collections.Counter(),
        "gradients": 0,
        "filters": 0,
        "markers": collections.Counter(),
        "opacities": collections.Counter(),
        "texts": [],
        "element_count": 0,
        "shape_count": 0,
        "fill_areas": collections.Counter(),
    }


SKIP_TAGS = {"defs", "marker", "linearGradient", "radialGradient", "pattern",
             "filter", "clipPath", "mask", "symbol", "style", "metadata",
             "title", "desc"}


def collect_stats(root):
    """Collect style-relevant values used by one figure."""
    st = _new_stats()
    st["viewbox"] = S.viewbox(root)
    st["fill_areas"] = collections.Counter()

    def visit(el, ctm):
        tag = S.local(el.tag)
        if tag in SKIP_TAGS:
            return
        st["element_count"] += 1
        if tag in S.SHAPE_TAGS:
            st["shape_count"] += 1
        if tag in ("text", "tspan"):
            st["texts"].append(S.visible_text(el))
            fam = S.get_style(el, "font-family")
            if fam:
                st["families"][fam.split(",")[0].strip().strip("'\"")] += 1
            fs = S.get_style(el, "font-size")
            if fs:
                try:
                    st["sizes"][round(S.length_px(fs), 2)] += 1
                except (TypeError, ValueError):
                    pass
        for attr in ("fill", "stroke", "stop-color"):
            v = S.get_style(el, attr)
            if v is None:
                continue
            if v.lower().startswith("url("):
                if attr == "fill":
                    st["gradients"] += 1
                continue
            c = S.parse_color(v)
            if c is None:
                continue
            hx = S.to_hex(c)
            st["colors"][hx] += 1
            st["color_context"][hx].append("%s:%s" % (tag, attr))
            if attr == "fill" and tag in S.SHAPE_TAGS:
                box = S.element_bbox(el, ctm)
                if box:
                    st["fill_areas"][hx] += max(1.0, (box[2] - box[0])
                                                * (box[3] - box[1]))
        if tag in S.SHAPE_TAGS:
            sw = S.get_style(el, "stroke-width")
            if sw:
                try:
                    st["strokes"][round(S.length_px(sw), 2)] += 1
                except (TypeError, ValueError):
                    pass
            me = S.get_style(el, "marker-end") or S.get_style(el, "marker-start")
            if me:
                st["markers"][me] += 1
        if tag == "rect":
            rx = S.get_style(el, "rx")
            if rx:
                try:
                    st["radii"][round(S.length_px(rx), 2)] += 1
                except (TypeError, ValueError):
                    pass
        if S.get_style(el, "filter"):
            st["filters"] += 1
        for a in ("opacity", "fill-opacity", "stroke-opacity"):
            v = S.get_style(el, a)
            if v:
                st["opacities"][v] += 1
        for child in S.children(el):
            visit(child, S.element_matrix(el, ctm))

    visit(root, S.IDENTITY)
    return st


def merge_stats(stats_list):
    total = _new_stats()
    for st in stats_list:
        for key in ("colors", "families", "sizes", "strokes", "radii",
                    "markers", "opacities", "fill_areas"):
            total[key].update(st.get(key) or {})
        for hx, ctxs in st["color_context"].items():
            total["color_context"][hx].extend(ctxs)
        for key in ("gradients", "filters", "element_count", "shape_count"):
            total[key] += st[key]
        total["texts"].extend(st["texts"])
    return total


# --------------------------------------------------------------------------
# colour helpers
# --------------------------------------------------------------------------

def _is_neutral(rgb):
    """Structural colours (ink, paper, rules, tints) rather than categories.

    Judged in CIELAB: low chroma anywhere, plus near-black and near-white,
    so a dark navy heading outline is ``ink`` and a pale blue panel is
    ``panel`` instead of being promoted to a categorical accent.
    """
    if rgb is None:
        return True
    L, a, b = S.rgb_to_lab(rgb)
    chroma = math.hypot(a, b)
    return chroma < 16.0 or L < 22.0 or L > 92.0


def _light_role(rgb, area, canvas_area):
    """A pale colour: background paper, panel, or a tinted node fill?"""
    L = S.rgb_to_lab(rgb)[0]
    chroma = math.hypot(*S.rgb_to_lab(rgb)[1:])
    if L >= 96:
        return "surface"
    if canvas_area:
        if chroma >= 6 and area < 0.25 * canvas_area:
            return "accent_soft"
        if L >= 92:
            return "surface"
    return "panel"


def _neutral_role(rgb):
    L = S.rgb_to_lab(rgb)[0]
    if L >= 92:
        return "surface" if L >= 96 else "panel"
    if L >= 78:
        return "panel"
    if L >= 52:
        return "rule"
    if L >= 22:
        return "ink_muted"
    return "ink"


def _lab_to_hex(lab):
    L, a, b = lab
    fy = (L + 16.0) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0

    def finv(t):
        return t ** 3 if t ** 3 > 0.008856 else (t - 16.0 / 116.0) / 7.787

    x = finv(fx) * 0.95047
    y = finv(fy)
    z = finv(fz) * 1.08883
    r = x * 3.2404542 + y * -1.5371385 + z * -0.4985314
    g = x * -0.9692660 + y * 1.8760108 + z * 0.0415560
    bl = x * 0.0556434 + y * -0.2040259 + z * 1.0572252

    def gamma(c):
        c = max(0.0, min(1.0, c))
        return 1.055 * (c ** (1 / 2.4)) - 0.055 if c > 0.0031308 else 12.92 * c

    return S.to_hex((gamma(r) * 255, gamma(g) * 255, gamma(bl) * 255))


def _harmonise(rgb, ref_rgb):
    """Keep the hue of ``rgb`` but take lightness/chroma from ``ref_rgb``."""
    if ref_rgb is None:
        return S.to_hex(rgb)
    lab = S.rgb_to_lab(rgb)
    ref = S.rgb_to_lab(ref_rgb)
    chroma = math.hypot(lab[1], lab[2])
    ref_chroma = max(6.0, math.hypot(ref[1], ref[2]))
    hue = math.atan2(lab[2], lab[1])
    c = min(ref_chroma, max(chroma, ref_chroma * 0.65))
    return _lab_to_hex((ref[0], c * math.cos(hue), c * math.sin(hue)))


def _dominant_chroma(st):
    """Largest chromatic *fill* of one figure (by covered area)."""
    best, best_area = None, 0.0
    areas = st.get("fill_areas") or {}
    for hx, area in areas.items():
        rgb = S.parse_color(hx)
        if rgb is None or _is_neutral(rgb):
            continue
        L = S.rgb_to_lab(rgb)[0]
        if L < 24 or L > 82:
            continue
        if area > best_area:
            best, best_area = hx, area
    if best:
        return best
    # fall back to counts when no areas were measured
    best_n = 0
    for hx, n in st["colors"].items():
        rgb = S.parse_color(hx)
        if rgb is None or _is_neutral(rgb):
            continue
        L = S.rgb_to_lab(rgb)[0]
        if L < 24 or L > 82:
            continue
        if n > best_n:
            best, best_n = hx, n
    return best


def _fill_chroma(st):
    out = []
    for hx, _n in st["colors"].most_common():
        rgb = S.parse_color(hx)
        if rgb is None or _is_neutral(rgb):
            continue
        L = S.rgb_to_lab(rgb)[0]
        if L < 24 or L > 82:
            continue
        if any(ctx.endswith(":fill") for ctx in st["color_context"].get(hx, [])):
            out.append(hx)
    return out


def build_palette(spec, stats_list, fig_ids):
    """Resolve palette roles and the source-colour -> role table."""
    palette = dict(DEFAULT_SPEC["palette"])
    for k, v in spec.get("palette", {}).items():
        palette[k] = v
    palette.setdefault("accent", DEFAULT_SPEC["palette"]["accent"])
    palette.setdefault("signal", DEFAULT_SPEC["palette"]["signal"])
    accent_rgb = S.parse_color(palette["accent"])

    merged = merge_stats(stats_list)
    mapping = {}
    # ``signal`` is reserved for explicitly flagged warnings; automatic
    # category colours never borrow it, otherwise an annotation could turn
    # orange for no reason.
    chroma_roles = [r for r in CHROMA_ROLES
                    if r in palette and r != "signal"]

    canvas = spec.get("canvas") or (DEFAULT_SPEC["canvas"]["width"],
                                    DEFAULT_SPEC["canvas"]["height"])
    if isinstance(canvas, dict):
        canvas = (canvas.get("width", 1200), canvas.get("height", 700))
    canvas_area = float(canvas[0]) * float(canvas[1])
    areas = merged.get("fill_areas") or {}

    # ---- 1. neutrals ----------------------------------------------------
    for hx in merged["colors"]:
        rgb = S.parse_color(hx)
        if rgb is None:
            continue
        if _is_neutral(rgb):
            L = S.rgb_to_lab(rgb)[0]
            if L >= 76:
                mapping[hx] = _light_role(rgb, areas.get(hx, 0.0), canvas_area)
            else:
                mapping[hx] = _neutral_role(rgb)

    # ---- 2. dominant fill colour of each figure -> accent ----------------
    for st in stats_list:
        dom = _dominant_chroma(st)
        if dom:
            mapping[dom] = "accent"

    # ---- 3. other chromatic fills: one distinct role per figure ---------
    for st in stats_list:
        used = {mapping[hx] for hx in st["colors"] if hx in mapping}
        fill_areas = st.get("fill_areas") or {}
        fills = _fill_chroma(st)
        total_area = sum(fill_areas.get(hx, 0.0) or st["colors"].get(hx, 1)
                         for hx in fills) or 1.0
        dominant = _dominant_chroma(st)
        for hx in sorted(fills, key=lambda h: -(fill_areas.get(h, 0.0)
                                                or st["colors"].get(h, 1))):
            if hx == dominant or mapping.get(hx) == "accent":
                continue
            share = (fill_areas.get(hx, 0.0)
                     or st["colors"].get(hx, 0)) / total_area
            if share < 0.35:
                # a minority variation of the main colour, not a category of
                # its own: unify it with the accent so sibling figures match
                mapping[hx] = "accent"
                continue
            if hx in mapping and mapping[hx] not in used:
                used.add(mapping[hx])
                continue
            if hx in mapping and mapping[hx] in used:
                continue  # keeps the same role in this figure
            free = [r for r in chroma_roles if r not in used]
            if not free:
                # extend the categorical palette, harmonised with the accent
                for role in CHROMA_ROLES:
                    if role not in palette and role != "signal":
                        palette[role] = _harmonise(S.parse_color(hx), accent_rgb)
                        chroma_roles.append(role)
                        free = [role]
                        break
            if not free:
                free = [chroma_roles[-1]]
            best = _nearest_role_among(free, palette, hx)
            mapping[hx] = best
            used.add(best)

    # ---- 4. remaining chromatic paint (text/stroke): nearest role --------
    for hx in merged["colors"]:
        if hx in mapping:
            continue
        rgb = S.parse_color(hx)
        if rgb is None:
            continue
        if _is_neutral(rgb):
            mapping[hx] = _neutral_role(rgb)
            continue
        mapping[hx] = _nearest_role_among(chroma_roles, palette, hx)

    for hx in merged["colors"]:
        mapping.setdefault(hx, "ink_muted")
    return palette, mapping, chroma_roles


def _nearest_role_among(roles, palette, hx):
    rgb = S.parse_color(hx)
    best, bestd = None, None
    for role in roles:
        p = S.parse_color(palette.get(role))
        if p is None:
            continue
        d = S.lab_distance(rgb, p)
        if bestd is None or d < bestd:
            best, bestd = role, d
    return best or "accent"


# --------------------------------------------------------------------------
# type / stroke / radius scales
# --------------------------------------------------------------------------

def build_type_scale(spec, stats_list, fig_ids):
    scale = dict(DEFAULT_SPEC["type_scale"])
    given = spec.get("font_sizes") or {}
    if given:
        base = given.get("base") or given.get("label") or given.get("body")
        if base:
            scale["label"] = float(base)
            scale["title"] = float(given.get("title", base * 1.75))
            scale["subtitle"] = float(given.get("subtitle", base * 1.2))
            scale["caption"] = float(given.get("caption", base * 0.8))
            scale["micro"] = float(given.get("micro", base * 0.68))
        for role in SIZE_ROLES:
            if role in given:
                scale[role] = float(given[role])
    canvas = spec.get("canvas") or (DEFAULT_SPEC["canvas"]["width"],
                                    DEFAULT_SPEC["canvas"]["height"])
    unit = float(canvas[0]) / 1200.0
    for role in SIZE_ROLES:
        scale[role] = round(scale[role] * unit, 2)

    # Every figure climbs the same ladder: its largest text is the series
    # title, its smallest the caption, and the levels in between are spread
    # over the shared roles.  Sizes are therefore comparable across figures
    # even when the source figures were typeset independently.
    rank_roles = {
        1: ["label"],
        2: ["label", "title"],
        3: ["caption", "label", "title"],
        4: ["caption", "label", "subtitle", "title"],
        5: ["micro", "caption", "label", "subtitle", "title"],
    }
    per_figure = {}
    global_map = {}
    for st, fid in zip(stats_list, fig_ids):
        sizes = sorted(st["sizes"])
        if not sizes:
            per_figure[fid] = {}
            continue
        n = min(len(sizes), len(SIZE_ROLES))
        roles = rank_roles[n]
        m = {}
        for i, s in enumerate(sizes):
            m[round(s, 2)] = roles[min(i, len(roles) - 1)]
        per_figure[fid] = m
        for key, role in m.items():
            global_map.setdefault(key, role)
    return scale, global_map, per_figure


def build_strokes(spec, merged):
    base = float(spec.get("stroke_width") or DEFAULT_SPEC["stroke"]["base"])
    canvas = spec.get("canvas")
    unit = float(canvas[0]) / 1200.0 if canvas else 1.0
    scale = {"hairline": round(max(0.6, base * 0.7), 2),
             "base": round(base, 2),
             "emphasis": round(base * 1.45, 2)}
    hairline_limit = base * 0.62
    mapping = {}
    for w in merged["strokes"]:
        mapping[w] = "hairline" if w < hairline_limit else "base"
    return scale, mapping


def build_radii(spec, merged):
    node = float(spec.get("radius") if spec.get("radius") is not None
                 else DEFAULT_SPEC["radius"]["node"])
    canvas = spec.get("canvas")
    unit = float(canvas[0]) / 1200.0 if canvas else 1.0
    scale = {"node": round(node * unit, 2),
             "chip": round(max(2.0, node * 0.6) * unit, 2)}
    mapping = {r: "node" for r in merged["radii"]}
    return scale, mapping


def build_font_families(spec, merged):
    primary = spec.get("font_family")
    if not primary and merged["families"]:
        primary = merged["families"].most_common(1)[0][0]
    primary = primary or DEFAULT_SPEC["fonts"]["primary"]
    stack = spec.get("font_stack")
    if not stack:
        if primary.strip().lower() in ("dejavu sans", "arial", "helvetica"):
            stack = "%s, Helvetica, Arial, sans-serif" % primary
        else:
            stack = '%s, "DejaVu Sans", Arial, Helvetica, sans-serif' % primary
    families = {}
    for fam, _ in merged["families"].most_common():
        low = fam.lower()
        if any(k in low for k in ("mono", "courier", "consolas", "menlo")):
            families[fam] = "mono"
        else:
            families[fam] = "primary"
    weights = dict(DEFAULT_SPEC["fonts"]["weights"])
    if isinstance(spec.get("font_weights"), dict):
        for k, v in spec["font_weights"].items():
            try:
                weights[str(k).lower()] = int(v)
            except (TypeError, ValueError):
                continue
    return ({"primary": primary, "fallback": DEFAULT_SPEC["fonts"]["fallback"],
             "mono": DEFAULT_SPEC["fonts"]["mono"], "stack": stack,
             "weights": weights}, families)


# --------------------------------------------------------------------------
# lock assembly
# --------------------------------------------------------------------------

def build_lock(spec, stats_list, series_id=None, figures=None):
    fig_ids = figures or ["figure-%d" % (i + 1) for i in range(len(stats_list))]
    merged = merge_stats(stats_list)
    palette, color_map, chroma_roles = build_palette(spec, stats_list, fig_ids)
    type_scale, size_map, size_by_fig = build_type_scale(spec, stats_list, fig_ids)
    stroke, stroke_map = build_strokes(spec, merged)
    radius, radius_map = build_radii(spec, merged)
    fonts, family_map = build_font_families(spec, merged)

    arrow = (spec.get("arrowhead") or "solid").lower()
    if arrow not in ("solid", "open", "chevron", "bar"):
        arrow = "solid"

    canvas = spec.get("canvas") or (DEFAULT_SPEC["canvas"]["width"],
                                    DEFAULT_SPEC["canvas"]["height"])
    lock = {
        "schema_version": SCHEMA_VERSION,
        "skill": {"name": SKILL_NAME, "role": "series style lock"},
        "series_id": series_id or spec.get("series_id") or "series",
        "source": {"style_sheet": spec.get("_source"),
                   "spec_series_id": spec.get("series_id")},
        "canvas": {"width": float(canvas[0]), "height": float(canvas[1]),
                   "unit": "px"},
        "palette": palette,
        "roles": {
            "chroma": [r for r in chroma_roles],
            "neutral": ["ink", "ink_muted", "rule", "panel", "surface"],
            "text": ["ink", "ink_muted", "surface", "signal"],
        },
        "fonts": fonts,
        "type_scale": type_scale,
        "stroke": stroke,
        "radius": radius,
        "arrowhead": {"style": arrow, "marker_width": 10, "marker_height": 10,
                      "ref_x": 9, "ref_y": 5, "units": "strokeWidth"},
        "icon": dict(DEFAULT_SPEC["icon"]),
        "maps": {
            "colors": dict(sorted(color_map.items())),
            "sizes": {str(k): v for k, v in sorted(size_map.items())},
            "sizes_by_figure": {fid: {str(k): v for k, v in sorted(m.items())}
                                for fid, m in size_by_fig.items()},
            "strokes": {str(k): v for k, v in sorted(stroke_map.items())},
            "radii": {str(k): v for k, v in sorted(radius_map.items())},
            "families": dict(sorted(family_map.items())),
        },
        "observed": {
            "figures": fig_ids,
            "source_colors": len(merged["colors"]),
            "source_fonts": list(merged["families"].keys()),
            "source_sizes": sorted(merged["sizes"].keys()),
            "source_strokes": sorted(merged["strokes"].keys()),
            "source_radii": sorted(merged["radii"].keys()),
            "gradients_flattened": merged["gradients"],
            "filters_dropped": merged["filters"],
        },
        "extensions": {"colors": []},
        "rules": {
            "colors": "every paint value maps through maps.colors to a palette "
                      "role; each figure's dominant category colour is the "
                      "series accent",
            "fonts": "all text uses fonts.stack; sizes snap to type_scale roles "
                     "assigned per figure by rank",
            "strokes": "connector and outline weights collapse to "
                       "stroke.base (hairline for sub-0.6x widths)",
            "radius": "rounded rectangles use radius.node (clamped to the box)",
            "arrowheads": "one arrowhead shape for the whole series",
            "text_colours": "title/label ink, caption/micro ink_muted, text on "
                            "a dark node surface, warnings signal",
            "layout": "node positions, panel count, reading order and "
                      "orientation are preserved",
        },
    }
    return lock


def color_of(lock, role):
    return lock["palette"].get(role) or lock["palette"]["ink"]


def resolve_color(lock, value):
    c = S.parse_color(value)
    if c is None:
        return None, None
    hx = S.to_hex(c)
    role = lock["maps"]["colors"].get(hx)
    if role is None:
        role = _nearest_role(lock, c)
        lock["maps"]["colors"][hx] = role
        lock["extensions"]["colors"].append({"source": hx, "role": role})
    return role, color_of(lock, role)


def _nearest_role(lock, rgb):
    if _is_neutral(rgb):
        return _neutral_role(rgb)
    best, bestd = "accent", None
    for role in lock["roles"]["chroma"]:
        p = S.parse_color(color_of(lock, role))
        if p is None:
            continue
        d = S.lab_distance(rgb, p)
        if bestd is None or d < bestd:
            best, bestd = role, d
    return best


def resolve_size(lock, value, fig_id=None):
    try:
        v = round(S.length_px(value), 2)
    except (TypeError, ValueError):
        return "label", lock["type_scale"]["label"]
    key = str(v)
    fig_map = lock["maps"].get("sizes_by_figure", {}).get(fig_id or "", {})
    role = fig_map.get(key) or lock["maps"]["sizes"].get(key)
    if role is None:
        best = min(lock["type_scale"].items(), key=lambda kv: abs(kv[1] - v))
        role = best[0]
        lock["maps"]["sizes"][key] = role
    return role, lock["type_scale"][role]


def resolve_stroke(lock, value):
    try:
        v = round(S.length_px(value), 2)
    except (TypeError, ValueError):
        return "base", lock["stroke"]["base"]
    key = str(v)
    role = lock["maps"]["strokes"].get(key)
    if role is None:
        best = min(lock["stroke"].items(), key=lambda kv: abs(kv[1] - v))
        role = best[0]
        lock["maps"]["strokes"][key] = role
    return role, lock["stroke"][role]


def resolve_radius(lock, value):
    try:
        v = round(S.length_px(value), 2)
    except (TypeError, ValueError):
        return "node", lock["radius"]["node"]
    key = str(v)
    role = lock["maps"]["radii"].get(key, "node")
    return role, lock["radius"].get(role, lock["radius"]["node"])


def resolve_family(lock, value):
    if not value:
        return "primary", lock["fonts"]["stack"]
    fam = str(value).split(",")[0].strip().strip("'\"")
    role = lock["maps"]["families"].get(fam)
    if role is None:
        low = fam.lower()
        role = "mono" if any(k in low for k in ("mono", "courier")) else "primary"
        lock["maps"]["families"][fam] = role
    if role == "mono":
        return role, lock["fonts"]["mono"]
    return role, lock["fonts"]["stack"]


def dump(lock, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    payload = json.dumps(lock, indent=2, ensure_ascii=False, sort_keys=False)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload + "\n")
    return path


def load_lock(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
