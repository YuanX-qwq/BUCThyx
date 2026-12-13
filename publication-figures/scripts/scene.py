"""A tiny scene graph in millimetres, with SVG (vector) and PNG (300 dpi) backends.

Why not matplotlib: the evaluated container is not guaranteed to have it, and a figure that
cannot be regenerated is not a figure. Everything here is stdlib except the optional PNG
backend, which uses Pillow only for rasterisation and falls back to SVG alone if Pillow or a
TrueType font is missing.

Every drawn mark carries the data it represents (`data-value`, `data-var`, `data-group`,
`data-n`). `figqc.py` reads those back out of the SVG and re-derives the pixel position from
the axis transform, so a figure can be checked against its own numbers without re-running the
drawing code.
"""
import json
import math
import os
import re

PT_PER_MM = 72.0 / 25.4
FONT_STACK = ("Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', "
              "'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif")
FONT_FILES = [
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


# ----------------------------------------------------------------------------- scales
class Linear:
    kind = "linear"

    def __init__(self, vmin, vmax, pmin, pmax, clip=True):
        if vmax == vmin:
            vmax = vmin + 1.0
        self.vmin, self.vmax = vmin, vmax
        self.pmin, self.pmax = pmin, pmax
        self.clip = clip

    def __call__(self, v):
        t = (v - self.vmin) / (self.vmax - self.vmin)
        if self.clip:
            t = max(0.0, min(1.0, t))
        return self.pmin + t * (self.pmax - self.pmin)

    def inverse(self, p):
        return self.vmin + (p - self.pmin) / (self.pmax - self.pmin) * (self.vmax - self.vmin)

    def meta(self):
        return {"type": "linear", "domain": [self.vmin, self.vmax],
                "range": [self.pmin, self.pmax]}


class Log:
    kind = "log"

    def __init__(self, vmin, vmax, pmin, pmax):
        vmin = max(vmin, 1e-12)
        vmax = max(vmax, vmin * 10)
        self.vmin, self.vmax = vmin, vmax
        self.pmin, self.pmax = pmin, pmax
        self.l0, self.l1 = math.log10(vmin), math.log10(vmax)

    def __call__(self, v):
        v = max(v, 1e-12)
        t = (math.log10(v) - self.l0) / (self.l1 - self.l0)
        return self.pmin + max(0.0, min(1.0, t)) * (self.pmax - self.pmin)

    def inverse(self, p):
        t = (p - self.pmin) / (self.pmax - self.pmin)
        return 10 ** (self.l0 + t * (self.l1 - self.l0))

    def meta(self):
        return {"type": "log", "domain": [self.vmin, self.vmax],
                "range": [self.pmin, self.pmax]}


def nice_ticks(vmin, vmax, target=5):
    """Ticks on 1/2/5 x 10^k, always inside [vmin, vmax]."""
    if not (math.isfinite(vmin) and math.isfinite(vmax)) or vmax <= vmin:
        return [vmin]
    span = vmax - vmin
    raw = span / max(1, target)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= target + 1:
            break
    start = math.ceil(vmin / step) * step
    ticks = []
    v = start
    while v <= vmax + step * 1e-9:
        ticks.append(round(v, 12))
        v += step
    return ticks


def decade_ticks(vmin, vmax):
    lo, hi = math.floor(math.log10(max(vmin, 1e-12))), math.ceil(math.log10(vmax))
    return [10.0 ** k for k in range(lo, hi + 1) if vmin * 0.999 <= 10.0 ** k <= vmax * 1.001]


# ----------------------------------------------------------------------------- formatting
def fmt_num(v, step=None):
    if v == 0:
        return "0"
    if step is not None and step > 0:
        dec = max(0, -int(math.floor(math.log10(step))) + (1 if step < 1 else 0))
        dec = min(dec, 4)
        return f"{v:.{dec}f}".rstrip("0").rstrip(".") if dec else f"{v:.0f}"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 10:
        return f"{v:.0f}"
    if abs(v) >= 1:
        return f"{v:g}"
    return f"{v:.3g}"


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ----------------------------------------------------------------------------- figure
class Fig:
    def __init__(self, width_mm, height_mm, title="", desc=""):
        self.w, self.h = width_mm, height_mm
        self.items = []
        self.meta = {"axes": {}, "palettes": {}, "fonts": FONT_STACK, "title": title,
                     "desc": desc, "size_mm": [width_mm, height_mm]}
        self._panel = None

    # -- primitives ---------------------------------------------------------
    def line(self, x1, y1, x2, y2, stroke="#000000", width=0.5, dash=None, layer=1, data=None):
        it = {"t": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "stroke": stroke,
              "sw": width, "dash": dash, "layer": layer}
        if data:
            it["data"] = data
        self.items.append(it)
        return it

    def rect(self, x, y, w, h, fill="none", stroke="none", width=0.3, layer=1, data=None,
             opacity=None):
        it = {"t": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "stroke": stroke,
              "sw": width, "layer": layer}
        if opacity is not None:
            it["opacity"] = opacity
        if data:
            it["data"] = data
        self.items.append(it)
        return it

    def polyline(self, pts, stroke="#000000", width=0.6, fill="none", layer=1, data=None,
                 closed=False):
        it = {"t": "poly", "pts": list(pts), "stroke": stroke, "sw": width, "fill": fill,
              "layer": layer, "closed": closed}
        if data:
            it["data"] = data
        self.items.append(it)
        return it

    def circle(self, x, y, r, fill="#000000", stroke="none", width=0.3, layer=2, data=None,
               opacity=None):
        it = {"t": "circle", "x": x, "y": y, "r": r, "fill": fill, "stroke": stroke,
              "sw": width, "layer": layer}
        if opacity is not None:
            it["opacity"] = opacity
        if data:
            it["data"] = data
        self.items.append(it)
        return it

    def marker(self, x, y, shape, size, fill, stroke="none", width=0.3, layer=2, data=None,
               opacity=None):
        """shape: circle | square | triangle | diamond | plus | cross | dash"""
        if shape == "circle":
            return self.circle(x, y, size / 2.0, fill=fill, stroke=stroke, width=width,
                               layer=layer, data=data, opacity=opacity)
        if shape in ("square", "triangle", "diamond"):
            s = size / 2.0
            if shape == "square":
                pts = [(x - s, y - s), (x + s, y - s), (x + s, y + s), (x - s, y + s)]
            elif shape == "triangle":
                pts = [(x, y - s * 1.15), (x - s * 1.05, y + s * 0.8), (x + s * 1.05, y + s * 0.8)]
            else:
                pts = [(x, y - s * 1.2), (x + s * 1.1, y), (x, y + s * 1.2), (x - s * 1.1, y)]
            it = self.polyline(pts, stroke=stroke or fill, width=width, fill=fill, layer=layer,
                               closed=True, data=data)
            if opacity is not None:
                it["opacity"] = opacity
            return it
        if shape in ("plus", "cross"):
            w = width if width >= 0.4 else 0.55
            if shape == "plus":
                self.line(x - size / 2, y, x + size / 2, y, stroke=fill, width=w, layer=layer)
                self.line(x, y - size / 2, x, y + size / 2, stroke=fill, width=w, layer=layer)
            else:
                self.line(x - size / 2, y - size / 2, x + size / 2, y + size / 2, stroke=fill,
                          width=w, layer=layer)
                self.line(x - size / 2, y + size / 2, x + size / 2, y - size / 2, stroke=fill,
                          width=w, layer=layer)
            return None
        return None

    def text(self, x, y, s, size=7.0, anchor="start", color="#000000", weight="normal",
             rotation=0, layer=3, style="normal", baseline="alphabetic", data=None):
        it = {"t": "text", "x": x, "y": y, "s": str(s), "size": size, "anchor": anchor,
              "fill": color, "weight": weight, "rot": rotation, "layer": layer,
              "style": style, "baseline": baseline}
        if data:
            it["data"] = data
        self.items.append(it)
        return it

    # -- layout helpers -----------------------------------------------------
    def panel(self, name, rect):
        x, y, w, h = rect
        self.meta["axes"][name] = {"rect": [x, y, w, h]}
        return name

    def axes(self, panel, xs, ys, xlabel="", ylabel="", xticks=None, yticks=None,
             grid="y", tick_size=6.5, label_size=7.0, xlog=False, ylog=False,
             xfmt=None, yfmt=None, xrot=0, tick_len=1.2):
        """Draw a framed axis with ticks, grid and titles; returns xs, ys."""
        ax = self.meta["axes"].setdefault(panel, {})
        ax["x"] = dict(xs.meta(), label=xlabel, log=bool(xlog))
        ax["y"] = dict(ys.meta(), label=ylabel, log=bool(ylog))
        x0, x1 = min(xs.pmin, xs.pmax), max(xs.pmin, xs.pmax)
        y1 = min(ys.pmin, ys.pmax)   # upper edge in mm
        y0 = max(ys.pmin, ys.pmax)   # lower edge in mm
        if grid in ("y", "both"):
            for t in (yticks or []):
                self.line(x0, ys(t), x1, ys(t), stroke="#DDDDDD", width=0.25, layer=0)
        if grid in ("x", "both"):
            for t in (xticks or []):
                self.line(xs(t), y0, xs(t), y1, stroke="#DDDDDD", width=0.25, layer=0)
        self.line(x0, y0, x1, y0, stroke="#000000", width=0.5, layer=1)
        self.line(x0, y0, x0, y1, stroke="#000000", width=0.5, layer=1)
        for t in (yticks or []):
            yy = ys(t)
            self.line(x0 - tick_len, yy, x0, yy, stroke="#000000", width=0.5)
            self.text(x0 - tick_len - 0.8, yy + 0.7, yfmt(t) if yfmt else fmt_num(t),
                      size=tick_size, anchor="end")
        for t in (xticks or []):
            xx = xs(t)
            self.line(xx, y0, xx, y0 + tick_len, stroke="#000000", width=0.5)
            self.text(xx, y0 + tick_len + 1.9, xfmt(t) if xfmt else fmt_num(t),
                      size=tick_size, anchor="middle", rotation=xrot)
        if xlabel:
            self.text((x0 + x1) / 2, y0 + tick_len + (5.4 if xrot == 0 else 7.6), xlabel,
                      size=label_size, anchor="middle")
        if ylabel:
            self.text(x0 - 8.2, (y0 + y1) / 2, ylabel, size=label_size, anchor="middle",
                      rotation=-90)
        ax["ticks"] = {"x": list(xticks or []), "y": list(yticks or [])}
        ax["tick_labels"] = {
            "x": [xfmt(t) if xfmt else fmt_num(t) for t in (xticks or [])],
            "y": [yfmt(t) if yfmt else fmt_num(t) for t in (yticks or [])]}
        return xs, ys

    def panel_label(self, x, y, s, size=9.0):
        self.text(x, y, s, size=size, weight="bold", anchor="start")

    def legend(self, x, y, entries, size=6.5, key_w=3.0, row_h=3.6, title=None, cols=1):
        """entries: [(label, colour, shape)]; draws keys and labels, returns bounding box."""
        top = y
        if title:
            self.text(x, y, title, size=size, weight="bold")
            y += row_h
        for i, (label, color, shape) in enumerate(entries):
            col = i // max(1, math.ceil(len(entries) / cols)) if cols > 1 else 0
            row = i % max(1, math.ceil(len(entries) / cols)) if cols > 1 else i
            cx = x + col * 40.0
            cy = y + row * row_h
            if shape == "line":
                self.line(cx, cy - 0.7, cx + key_w, cy - 0.7, stroke=color, width=0.9)
                self.marker(cx + key_w / 2, cy - 0.7, "circle", 1.6, color)
            elif shape == "rect":
                self.rect(cx, cy - 1.6, key_w, 1.8, fill=color, stroke="none")
            else:
                self.marker(cx + key_w / 2, cy - 0.7, shape, 2.0, color)
            self.text(cx + key_w + 1.2, cy, label, size=size)
        n_rows = max(1, math.ceil(len(entries) / max(1, cols)))
        return (x, top, x + cols * 40.0, y + n_rows * row_h)

    # -- export -------------------------------------------------------------
    def _svg_item(self, it):
        d = it.get("data") or {}
        attrs = ""
        for k in ("value", "var", "group", "n", "row", "panel", "stat", "axis"):
            if k in d and d[k] is not None:
                v = d[k]
                if isinstance(v, float):
                    v = f"{v:.6g}"
                attrs += f' data-{k}="{esc(v)}"'
        if it["t"] == "line":
            dash = f' stroke-dasharray="{it["dash"]}"' if it.get("dash") else ""
            return (f'<line x1="{it["x1"]:.3f}" y1="{it["y1"]:.3f}" x2="{it["x2"]:.3f}" '
                    f'y2="{it["y2"]:.3f}" stroke="{it["stroke"]}" '
                    f'stroke-width="{it["sw"]:.3f}"{dash}{attrs}/>')
        if it["t"] == "rect":
            op = f' fill-opacity="{it["opacity"]:.2f}"' if it.get("opacity") is not None else ""
            return (f'<rect x="{it["x"]:.3f}" y="{it["y"]:.3f}" width="{it["w"]:.3f}" '
                    f'height="{it["h"]:.3f}" fill="{it["fill"]}" stroke="{it["stroke"]}" '
                    f'stroke-width="{it["sw"]:.3f}"{op}{attrs}/>')
        if it["t"] == "circle":
            op = f' fill-opacity="{it["opacity"]:.2f}"' if it.get("opacity") is not None else ""
            return (f'<circle cx="{it["x"]:.3f}" cy="{it["y"]:.3f}" r="{it["r"]:.3f}" '
                    f'fill="{it["fill"]}" stroke="{it["stroke"]}" '
                    f'stroke-width="{it["sw"]:.3f}"{op}{attrs}/>')
        if it["t"] == "poly":
            pts = " ".join(f"{x:.3f},{y:.3f}" for x, y in it["pts"])
            tag = "polygon" if it.get("closed") else "polyline"
            return (f'<{tag} points="{pts}" fill="{it["fill"]}" stroke="{it["stroke"]}" '
                    f'stroke-width="{it["sw"]:.3f}" stroke-linejoin="round"{attrs}/>')
        if it["t"] == "text":
            rot = f' transform="rotate({it["rot"]:.2f} {it["x"]:.3f} {it["y"]:.3f})"' if it["rot"] else ""
            style = f' font-style="{it["style"]}"' if it["style"] != "normal" else ""
            return (f'<text x="{it["x"]:.3f}" y="{it["y"]:.3f}" font-family="{esc(FONT_STACK)}" '
                    f'font-size="{it["size"]:.2f}pt" fill="{it["fill"]}" '
                    f'text-anchor="{it["anchor"]}" font-weight="{it["weight"]}"{style}{rot} '
                    f'dominant-baseline="auto"{attrs}>{esc(it["s"])}</text>')
        return ""

    def save_svg(self, path, embed_meta=True):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        items = sorted(self.items, key=lambda i: i.get("layer", 1))
        body = "\n".join(self._svg_item(i) for i in items)
        meta = json.dumps(self.meta, ensure_ascii=False, indent=1) if embed_meta else "{}"
        svg = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w:.2f}mm" '
            f'height="{self.h:.2f}mm" viewBox="0 0 {self.w:.3f} {self.h:.3f}" '
            f'version="1.1">\n<title>{esc(self.meta["title"])}</title>\n'
            f'<desc>{esc(self.meta["desc"])}</desc>\n'
            f"<metadata id=\"figmeta\">{esc(meta)}</metadata>\n"
            f'<rect x="0" y="0" width="{self.w:.3f}" height="{self.h:.3f}" fill="#FFFFFF"/>\n'
            f"{body}\n</svg>\n")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        return path

    def save_png(self, path, dpi=300):
        """Rasterise at `dpi` with Pillow. Returns (path, note) or (None, reason)."""
        try:
            from PIL import Image, ImageDraw, ImageFont
        except Exception as e:  # pragma: no cover - optional backend
            return None, f"Pillow unavailable ({e}); vector SVG only"
        font_path = next((f for f in FONT_FILES if os.path.exists(f)), None)
        if not font_path:
            return None, "no TrueType font found; vector SVG only"
        scale = dpi / 25.4
        def px(pt):
            return max(1, int(round(pt * dpi / 72.0)))
        img = Image.new("RGB", (int(self.w * scale), int(self.h * scale)), "white")
        dr = ImageDraw.Draw(img)

        def font(size_pt):
            return ImageFont.truetype(font_path, max(1, int(round(size_pt * dpi / 72.0))))

        cache = {}
        for it in sorted(self.items, key=lambda i: i.get("layer", 1)):
            if it["t"] == "line":
                dr.line([it["x1"] * scale, it["y1"] * scale, it["x2"] * scale, it["y2"] * scale],
                        fill=it["stroke"], width=px(it["sw"]))
            elif it["t"] == "rect":
                box = [it["x"] * scale, it["y"] * scale, (it["x"] + it["w"]) * scale,
                       (it["y"] + it["h"]) * scale]
                dr.rectangle(box, fill=None if it["fill"] == "none" else it["fill"],
                             outline=None if it["stroke"] == "none" else it["stroke"],
                             width=px(it["sw"]))
            elif it["t"] == "circle":
                r = it["r"] * scale
                dr.ellipse([it["x"] * scale - r, it["y"] * scale - r,
                            it["x"] * scale + r, it["y"] * scale + r],
                           fill=None if it["fill"] == "none" else it["fill"],
                           outline=None if it["stroke"] == "none" else it["stroke"])
            elif it["t"] == "poly":
                pts = [(x * scale, y * scale) for x, y in it["pts"]]
                if it.get("closed"):
                    dr.polygon(pts, fill=None if it["fill"] == "none" else it["fill"],
                               outline=None if it["stroke"] == "none" else it["stroke"])
                else:
                    dr.line(pts, fill=it["stroke"], width=px(it["sw"]), joint="curve")
            elif it["t"] == "text":
                f = cache.setdefault(it["size"], font(it["size"]))
                anchor = {"start": "ls", "middle": "ms", "end": "rs"}[it["anchor"]]
                if it["rot"]:
                    tmp = Image.new("RGBA", (int(self.w * scale), int(self.h * scale)), (0, 0, 0, 0))
                    ImageDraw.Draw(tmp).text((it["x"] * scale, it["y"] * scale), it["s"],
                                             font=f, fill=it["fill"], anchor=anchor)
                    tmp = tmp.rotate(-it["rot"], center=(it["x"] * scale, it["y"] * scale),
                                     resample=Image.BICUBIC)
                    img.paste(tmp, (0, 0), tmp)
                else:
                    dr.text((it["x"] * scale, it["y"] * scale), it["s"], font=f,
                            fill=it["fill"], anchor=anchor)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        img.save(path, dpi=(dpi, dpi))
        return path, f"rasterised at {dpi} dpi from the same scene ({font_path.split('/')[-1]})"

    def stats(self):
        sizes = [i["size"] for i in self.items if i["t"] == "text"]
        strokes = [i["sw"] for i in self.items if i["t"] in ("line", "poly", "rect", "circle")]
        return {"min_font_pt": min(sizes) if sizes else None,
                "min_stroke_pt": min(strokes) if strokes else None,
                "n_items": len(self.items),
                "n_text": len(sizes)}
