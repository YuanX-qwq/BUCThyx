"""Low level SVG helpers used by the series-figure-style skill.

Only the Python standard library is used so the skill runs in any runner
image.  The module covers what the rest of the skill needs:

* namespace aware parsing / serialising that keeps unknown markup intact,
* presentation attributes with inline ``style`` declarations folded in,
* colour parsing (hex / rgb() / hsl() / CSS names / url() refs), CIELAB
  distance and palette snapping,
* affine transform parsing and composition,
* approximate geometry bounds for every SVG primitive we may meet.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

# --------------------------------------------------------------------------
# element helpers
# --------------------------------------------------------------------------

SHAPE_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path"}
TEXT_TAGS = {"text", "tspan", "textPath"}
CONTAINER_TAGS = {"g", "svg", "a", "switch"}
PAINT_ATTRS = ("fill", "stroke", "stop-color", "color", "flood-color",
               "lighting-color")
GEOM_ATTRS = {
    "rect": ("x", "y", "width", "height"),
    "circle": ("cx", "cy", "r"),
    "ellipse": ("cx", "cy", "rx", "ry"),
    "line": ("x1", "y1", "x2", "y2"),
}


def local(tag):
    if tag is None:
        return ""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def ns(tag):
    if tag is None:
        return ""
    if tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def is_svg(el):
    return ns(el.tag) in ("", SVG_NS)


def new(tag, attrib=None):
    el = ET.Element("{%s}%s" % (SVG_NS, tag))
    for k, v in (attrib or {}).items():
        el.set(k, str(v))
    return el


def sub(parent, tag, attrib=None):
    el = new(tag, attrib)
    parent.append(el)
    return el


def children(el):
    return [c for c in list(el) if is_svg(c)]


def descendants(el):
    for c in el.iter():
        if c is not el and is_svg(c):
            yield c


def find_first(root, pred):
    for el in root.iter():
        if is_svg(el) and pred(el):
            return el
    return None


def by_id(root, ident):
    for el in root.iter():
        if el.get("id") == ident:
            return el
    return None


# --------------------------------------------------------------------------
# presentation attributes + inline style
# --------------------------------------------------------------------------

def parse_style(value):
    out = {}
    if not value:
        return out
    for part in value.split(";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        out[k.strip()] = v.strip()
    return out


def format_style(d):
    return ";".join("%s:%s" % (k, v) for k, v in d.items())


def get_style(el, name, default=None):
    """Value of a presentation property: attribute wins over inline style."""
    v = el.get(name)
    if v is not None and v.strip() != "":
        return v.strip()
    d = parse_style(el.get("style"))
    if name in d and d[name] != "":
        return d[name]
    return default


def set_style(el, name, value, drop_attr=True):
    """Write a presentation property as a plain attribute (cleaner to edit)."""
    st = parse_style(el.get("style"))
    st.pop(name, None)
    if st:
        el.set("style", format_style(st))
    else:
        el.attrib.pop("style", None)
    if value is None:
        el.attrib.pop(name, None)
        return
    el.set(name, fmt_num(value) if isinstance(value, float) else str(value))


def strip_empty_style(el):
    if el.get("style") is not None and parse_style(el.get("style")) == {}:
        el.attrib.pop("style", None)


def fmt_num(x):
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if abs(x - round(x)) < 1e-6:
        return str(int(round(x)))
    return ("%.4f" % x).rstrip("0").rstrip(".")


def num(el, name, default=0.0):
    v = get_style(el, name)
    if v is None:
        return default
    m = re.match(r"^\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)", v)
    if not m:
        return default
    try:
        return float(m.group(1))
    except ValueError:
        return default


def length_px(value, default=0.0):
    if value is None:
        return default
    m = re.match(r"^\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*([a-z%]*)",
                 str(value))
    if not m:
        return default
    try:
        v = float(m.group(1))
    except ValueError:
        return default
    unit = m.group(2)
    if unit in ("", "px"):
        return v
    if unit == "pt":
        return v * 96.0 / 72.0
    if unit == "pc":
        return v * 16.0
    if unit == "in":
        return v * 96.0
    if unit == "cm":
        return v * 96.0 / 2.54
    if unit == "mm":
        return v * 96.0 / 25.4
    return v


# --------------------------------------------------------------------------
# colours
# --------------------------------------------------------------------------

NAMED_COLORS = {
    "aliceblue": "#f0f8ff", "antiquewhite": "#faebd7", "aqua": "#00ffff",
    "aquamarine": "#7fffd4", "azure": "#f0ffff", "beige": "#f5f5dc",
    "bisque": "#ffe4c4", "black": "#000000", "blanchedalmond": "#ffebcd",
    "blue": "#0000ff", "blueviolet": "#8a2be2", "brown": "#a52a2a",
    "burlywood": "#deb887", "cadetblue": "#5f9ea0", "chartreuse": "#7fff00",
    "chocolate": "#d2691e", "coral": "#ff7f50", "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc", "crimson": "#dc143c", "cyan": "#00ffff",
    "darkblue": "#00008b", "darkcyan": "#008b8b", "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9", "darkgreen": "#006400", "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b", "darkmagenta": "#8b008b",
    "darkolivegreen": "#556b2f", "darkorange": "#ff8c00",
    "darkorchid": "#9932cc", "darkred": "#8b0000", "darksalmon": "#e9967a",
    "darkseagreen": "#8fbc8f", "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f", "darkslategrey": "#2f4f4f",
    "darkturquoise": "#00ced1", "darkviolet": "#9400d3", "deeppink": "#ff1493",
    "deepskyblue": "#00bfff", "dimgray": "#696969", "dimgrey": "#696969",
    "dodgerblue": "#1e90ff", "firebrick": "#b22222", "floralwhite": "#fffaf0",
    "forestgreen": "#228b22", "fuchsia": "#ff00ff", "gainsboro": "#dcdcdc",
    "ghostwhite": "#f8f8ff", "gold": "#ffd700", "goldenrod": "#daa520",
    "gray": "#808080", "green": "#008000", "greenyellow": "#adff2f",
    "grey": "#808080", "honeydew": "#f0fff0", "hotpink": "#ff69b4",
    "indianred": "#cd5c5c", "indigo": "#4b0082", "ivory": "#fffff0",
    "khaki": "#f0e68c", "lavender": "#e6e6fa", "lavenderblush": "#fff0f5",
    "lawngreen": "#7cfc00", "lemonchiffon": "#fffacd", "lightblue": "#add8e6",
    "lightcoral": "#f08080", "lightcyan": "#e0ffff",
    "lightgoldenrodyellow": "#fafad2", "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90", "lightgrey": "#d3d3d3", "lightpink": "#ffb6c1",
    "lightsalmon": "#ffa07a", "lightseagreen": "#20b2aa",
    "lightskyblue": "#87cefa", "lightslategray": "#778899",
    "lightslategrey": "#778899", "lightsteelblue": "#b0c4de",
    "lightyellow": "#ffffe0", "lime": "#00ff00", "limegreen": "#32cd32",
    "linen": "#faf0e6", "magenta": "#ff00ff", "maroon": "#800000",
    "mediumaquamarine": "#66cdaa", "mediumblue": "#0000cd",
    "mediumorchid": "#ba55d3", "mediumpurple": "#9370db",
    "mediumseagreen": "#3cb371", "mediumslateblue": "#7b68ee",
    "mediumspringgreen": "#00fa9a", "mediumturquoise": "#48d1cc",
    "mediumvioletred": "#c71585", "midnightblue": "#191970",
    "mintcream": "#f5fffa", "mistyrose": "#ffe4e1", "moccasin": "#ffe4b5",
    "navajowhite": "#ffdead", "navy": "#000080", "oldlace": "#fdf5e6",
    "olive": "#808000", "olivedrab": "#6b8e23", "orange": "#ffa500",
    "orangered": "#ff4500", "orchid": "#da70d6", "palegoldenrod": "#eee8aa",
    "palegreen": "#98fb98", "paleturquoise": "#afeeee",
    "palevioletred": "#db7093", "papayawhip": "#ffefd5", "peachpuff": "#ffdab9",
    "peru": "#cd853f", "pink": "#ffc0cb", "plum": "#dda0dd",
    "powderblue": "#b0e0e6", "purple": "#800080", "rebeccapurple": "#663399",
    "red": "#ff0000", "rosybrown": "#bc8f8f", "royalblue": "#4169e1",
    "saddlebrown": "#8b4513", "salmon": "#fa8072", "sandybrown": "#f4a460",
    "seagreen": "#2e8b57", "seashell": "#fff5ee", "sienna": "#a0522d",
    "silver": "#c0c0c0", "skyblue": "#87ceeb", "slateblue": "#6a5acd",
    "slategray": "#708090", "slategrey": "#708090", "snow": "#fffafa",
    "springgreen": "#00ff7f", "steelblue": "#4682b4", "tan": "#d2b48c",
    "teal": "#008080", "thistle": "#d8bfd8", "tomato": "#ff6347",
    "turquoise": "#40e0d0", "violet": "#ee82ee", "wheat": "#f5deb3",
    "white": "#ffffff", "whitesmoke": "#f5f5f5", "yellow": "#ffff00",
    "yellowgreen": "#9acd32",
}

NO_PAINT = {"none", "transparent", "", "inherit", "currentcolor", "initial"}


def parse_color(value):
    """Return (r, g, b, a) with 0-255 channels and 0-1 alpha, or None."""
    if value is None:
        return None
    v = str(value).strip().lower()
    if v.startswith("url(") or v.startswith("var("):
        return None
    if v in NO_PAINT:
        return None
    if v.startswith("#"):
        h = v[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 4:
            h = "".join(c * 2 for c in h)
        try:
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16),
                        int(h[6:8], 16) / 255.0)
        except ValueError:
            return None
        return None
    m = re.match(r"^rgba?\(([^)]*)\)$", v)
    if m:
        parts = [p.strip() for p in re.split(r"[,\s/]+", m.group(1)) if p.strip()]
        if len(parts) >= 3:
            def chan(p):
                if p.endswith("%"):
                    return float(p[:-1]) * 255.0 / 100.0
                return float(p)
            try:
                r, g, b = (max(0.0, min(255.0, chan(p))) for p in parts[:3])
                a = 1.0
                if len(parts) >= 4:
                    ap = parts[3]
                    a = (float(ap[:-1]) / 100.0) if ap.endswith("%") else float(ap)
                return (r, g, b, max(0.0, min(1.0, a)))
            except ValueError:
                return None
        return None
    m = re.match(r"^hsla?\(([^)]*)\)$", v)
    if m:
        parts = [p.strip() for p in re.split(r"[,\s/]+", m.group(1)) if p.strip()]
        if len(parts) >= 3:
            try:
                hue = float(parts[0].rstrip("deg")) % 360.0
                sat = float(parts[1].rstrip("%")) / 100.0
                light = float(parts[2].rstrip("%")) / 100.0
                a = 1.0
                if len(parts) >= 4:
                    a = (float(parts[3].rstrip("%")) / 100.0
                         if parts[3].endswith("%") else float(parts[3]))
                return hsl_to_rgb(hue, sat, light) + (a,)
            except ValueError:
                return None
        return None
    if v in NAMED_COLORS:
        return parse_color(NAMED_COLORS[v])
    return None


def hsl_to_rgb(h, s, l):
    c = (1 - abs(2 * l - 1)) * s
    hp = (h % 360.0) / 60.0
    x = c * (1 - abs(hp % 2 - 1))
    if hp < 1:
        r, g, b = c, x, 0
    elif hp < 2:
        r, g, b = x, c, 0
    elif hp < 3:
        r, g, b = 0, c, x
    elif hp < 4:
        r, g, b = 0, x, c
    elif hp < 5:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    m = l - c / 2
    return (round((r + m) * 255), round((g + m) * 255), round((b + m) * 255))


def to_hex(rgb, alpha=None):
    r, g, b = (int(round(max(0.0, min(255.0, c)))) for c in rgb[:3])
    a = alpha if alpha is not None else (rgb[3] if len(rgb) > 3 else 1.0)
    if a is not None and a < 0.999:
        return "#%02x%02x%02x%02x" % (r, g, b, int(round(a * 255)))
    return "#%02x%02x%02x" % (r, g, b)


def _srgb_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(rgb):
    r, g, b = (_srgb_lin(c) for c in rgb[:3])
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = (r * 0.2126729 + g * 0.7151522 + b * 0.0721750) / 1.00000
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def f(t):
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t + 16.0 / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def lab_distance(c1, c2):
    l1 = rgb_to_lab(c1)
    l2 = rgb_to_lab(c2)
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(l1, l2)))


def luminance(rgb):
    r, g, b = (_srgb_lin(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def saturation(rgb):
    r, g, b = rgb[:3]
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / float(mx)


def contrast_ratio(c1, c2):
    l1, l2 = luminance(c1), luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def mix(c1, c2, t):
    return tuple(c1[i] * (1 - t) + c2[i] * t for i in range(3))


def best_text_color(bg, light=(255, 255, 255), dark=(18, 38, 58)):
    return light if contrast_ratio(bg, light) >= contrast_ratio(bg, dark) else dark


# --------------------------------------------------------------------------
# transforms
# --------------------------------------------------------------------------

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1, m2):
    """Return m1 * m2 (m2 is applied to the point first)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def apply(m, p):
    a, b, c, d, e, f = m
    x, y = p
    return (a * x + c * y + e, b * x + d * y + f)


def parse_transform(value):
    m = IDENTITY
    if not value:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", value):
        nums = [float(x) for x in re.findall(r"[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?",
                                             args)]
        n = name.lower()
        if n == "translate":
            t = (1, 0, 0, 1, nums[0] if nums else 0, nums[1] if len(nums) > 1 else 0)
        elif n == "scale":
            sx = nums[0] if nums else 1.0
            sy = nums[1] if len(nums) > 1 else sx
            t = (sx, 0, 0, sy, 0, 0)
        elif n == "rotate":
            ang = math.radians(nums[0]) if nums else 0.0
            cs, sn = math.cos(ang), math.sin(ang)
            t = (cs, sn, -sn, cs, 0, 0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                t = mat_mul((1, 0, 0, 1, cx, cy), mat_mul(t, (1, 0, 0, 1, -cx, -cy)))
        elif n == "matrix" and len(nums) >= 6:
            t = tuple(nums[:6])
        elif n == "skewx":
            t = (1, 0, math.tan(math.radians(nums[0])), 1, 0, 0)
        elif n == "skewy":
            t = (1, math.tan(math.radians(nums[0])), 0, 1, 0, 0)
        else:
            continue
        m = mat_mul(m, t)
    return m


def matrix_to_transform(m):
    a, b, c, d, e, f = m
    parts = []
    if abs(e) > 1e-9 or abs(f) > 1e-9:
        parts.append("translate(%s %s)" % (fmt_num(e), fmt_num(f)))
    if abs(a - 1) > 1e-9 or abs(d - 1) > 1e-9 or abs(b) > 1e-9 or abs(c) > 1e-9:
        parts.append("matrix(%s %s %s %s 0 0)" % (fmt_num(a), fmt_num(b),
                                                 fmt_num(c), fmt_num(d)))
    return " ".join(parts)


def element_matrix(el, parent=IDENTITY):
    return mat_mul(parent, parse_transform(el.get("transform")))


def local_matrix(el):
    return parse_transform(el.get("transform"))


# --------------------------------------------------------------------------
# geometry bounds
# --------------------------------------------------------------------------

PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
PATH_ARGS = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2,
             "a": 7, "z": 0}


def path_points(d):
    """Approximate bounding points of a path (control points are included)."""
    tokens = PATH_TOKEN_RE.findall(d or "")
    pts = []
    i = 0
    cx = cy = 0.0
    sx = sy = 0.0
    cmd = None
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd.lower() == "z":
                cx, cy = sx, sy
                continue
        if cmd is None:
            break
        low = cmd.lower()
        need = PATH_ARGS.get(low, 2)
        try:
            args = [float(t) for t in tokens[i:i + need]]
        except ValueError:
            break
        if len(args) < need:
            break
        i += need
        rel = cmd.islower()
        if low == "m":
            cx = cx + args[0] if rel else args[0]
            cy = cy + args[1] if rel else args[1]
            sx, sy = cx, cy
            pts.append((cx, cy))
            # subsequent pairs are implicit lineto
            cmd = "l" if rel else "L"
        elif low == "l":
            cx = cx + args[0] if rel else args[0]
            cy = cy + args[1] if rel else args[1]
            pts.append((cx, cy))
        elif low == "h":
            cx = cx + args[0] if rel else args[0]
            pts.append((cx, cy))
        elif low == "v":
            cy = cy + args[0] if rel else args[0]
            pts.append((cx, cy))
        elif low == "c":
            base = (cx, cy) if rel else (0, 0)
            for k in (0, 2, 4):
                pts.append((base[0] + args[k], base[1] + args[k + 1]))
            cx = base[0] + args[4]
            cy = base[1] + args[5]
        elif low == "s":
            base = (cx, cy) if rel else (0, 0)
            for k in (0, 2):
                pts.append((base[0] + args[k], base[1] + args[k + 1]))
            cx = base[0] + args[2]
            cy = base[1] + args[3]
        elif low == "q":
            base = (cx, cy) if rel else (0, 0)
            for k in (0, 2):
                pts.append((base[0] + args[k], base[1] + args[k + 1]))
            cx = base[0] + args[2]
            cy = base[1] + args[3]
        elif low == "t":
            base = (cx, cy) if rel else (0, 0)
            cx = base[0] + args[0]
            cy = base[1] + args[1]
            pts.append((cx, cy))
        elif low == "a":
            base = (cx, cy) if rel else (0, 0)
            ex, ey = base[0] + args[5], base[1] + args[6]
            pts.append((cx, cy))
            pts.append((ex, ey))
            rx, ry = abs(args[0]), abs(args[1])
            if rx or ry:
                pts.append((min(cx, ex) - rx, min(cy, ey) - ry))
                pts.append((max(cx, ex) + rx, max(cy, ey) + ry))
            cx, cy = ex, ey
    return pts


def text_estimate(el, ctm):
    """Rough text box: width ~= 0.56 em per character, height ~= 1.15 em."""
    txt = "".join(t.text or "" for t in el.iter() if local(t.tag) == "tspan") or (el.text or "")
    txt = txt or "".join(el.itertext())
    size = num(el, "font-size", 14.0)
    x = num(el, "x", 0.0)
    y = num(el, "y", 0.0)
    anchor = (get_style(el, "text-anchor") or "start").lower()
    width = max(1.0, 0.56 * size) * max(1, len(txt.strip()))
    if anchor == "middle":
        x0 = x - width / 2.0
    elif anchor == "end":
        x0 = x - width
    else:
        x0 = x
    y0 = y - size * 0.95
    return [apply(ctm, (x0, y0)), apply(ctm, (x0 + width, y0 + size * 1.25))]


def element_bbox(el, ctm=IDENTITY):
    """Axis aligned bounds of one element (approximate for curves/text)."""
    if not is_svg(el):
        return None
    tag = local(el.tag)
    m = element_matrix(el, ctm)
    pts = []
    if tag == "rect":
        x, y = num(el, "x"), num(el, "y")
        w, h = num(el, "width"), num(el, "height")
        pts = [(x, y), (x + w, y + h)]
    elif tag == "circle":
        cx, cy, r = num(el, "cx"), num(el, "cy"), num(el, "r")
        pts = [(cx - r, cy - r), (cx + r, cy + r)]
    elif tag == "ellipse":
        cx, cy = num(el, "cx"), num(el, "cy")
        rx, ry = num(el, "rx"), num(el, "ry")
        pts = [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    elif tag == "line":
        pts = [(num(el, "x1"), num(el, "y1")), (num(el, "x2"), num(el, "y2"))]
    elif tag in ("polyline", "polygon"):
        nums = [float(v) for v in re.findall(r"[-+]?[0-9]*\.?[0-9]+",
                                             el.get("points") or "")]
        pts = list(zip(nums[0::2], nums[1::2]))
    elif tag == "path":
        pts = path_points(el.get("d") or "")
    elif tag in TEXT_TAGS:
        pts = text_estimate(el, m)
        m = IDENTITY
    elif tag in ("g", "a", "switch", "svg"):
        boxes = [element_bbox(c, m) for c in children(el)]
        boxes = [b for b in boxes if b]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))
    elif tag == "use":
        x, y = num(el, "x"), num(el, "y")
        x0, y0 = num(el, "width", 0.0), num(el, "height", 0.0)
        pts = [(x, y), (x + (x0 or 1), y + (y0 or 1))]
    elif tag == "image":
        x, y = num(el, "x"), num(el, "y")
        pts = [(x, y), (x + num(el, "width"), y + num(el, "height"))]
    else:
        return None
    if not pts:
        return None
    tp = [apply(m, p) for p in pts]
    return (min(p[0] for p in tp), min(p[1] for p in tp),
            max(p[0] for p in tp), max(p[1] for p in tp))


def union_bbox(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def bbox_size(b):
    return (0.0, 0.0) if not b else (b[2] - b[0], b[3] - b[1])


def bbox_center(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


# --------------------------------------------------------------------------
# document IO
# --------------------------------------------------------------------------

def load_svg(path):
    tree = ET.parse(path)
    return tree.getroot()


def load_svg_string(text):
    return ET.fromstring(text)


def save_svg(root, path, indent=True):
    if indent:
        try:
            ET.indent(root, space="  ")
        except AttributeError:  # pragma: no cover - py<3.9
            pass
    xml = ET.tostring(root, encoding="unicode")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(xml)
        f.write("\n")


def svg_string(root, indent=True):
    if indent:
        try:
            ET.indent(root, space="  ")
        except AttributeError:  # pragma: no cover
            pass
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        root, encoding="unicode") + "\n"


def viewbox(root):
    vb = root.get("viewBox")
    if vb:
        vals = [float(v) for v in re.findall(r"[-+]?[0-9]*\.?[0-9]+", vb)]
        if len(vals) == 4 and vals[2] > 0 and vals[3] > 0:
            return tuple(vals)
    w = length_px(root.get("width"), 0.0)
    h = length_px(root.get("height"), 0.0)
    if w and h:
        return (0.0, 0.0, w, h)
    b = element_bbox(root)
    if b:
        return (b[0], b[1], max(1.0, b[2] - b[0]), max(1.0, b[3] - b[1]))
    return (0.0, 0.0, 1200.0, 700.0)


def visible_text(el):
    return " ".join("".join(el.itertext()).split())


def walk(el, parent_ctm=IDENTITY):
    """Yield (element, ctm_of_its_parent_space) for el and all descendants.

    The yielded matrix does not include the element's own ``transform``;
    ``element_bbox(el, ctm)`` applies it, which keeps the two helpers
    consistent.
    """
    yield el, parent_ctm
    for child in children(el):
        for item in walk(child, element_matrix(el, parent_ctm)):
            yield item


def collect_defs(root):
    out = {}
    for el in root.iter():
        ident = el.get("id")
        if ident:
            out[ident] = el
    return out
