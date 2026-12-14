"""PNG preview export with a fallback chain.

``editable SVG`` is the primary deliverable; the PNG preview is what most
reviewers actually look at, so the skill tries several rasterisers and only
gives up when none exists:

1. ``cairosvg`` (python module)
2. ``rsvg-convert`` (librsvg)
3. ``inkscape``
4. ImageMagick ``magick`` / ``convert``
5. headless Chrome / Chromium screenshot
6. built-in Pillow renderer (no external tool, covers the SVG subset this
   skill emits)
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys

import svgcore as S


# --------------------------------------------------------------------------
# rasteriser discovery
# --------------------------------------------------------------------------

def _which(*names):
    for name in names:
        p = shutil.which(name)
        if p:
            return p
    return None


def available_backends():
    out = []
    try:
        import cairosvg  # noqa: F401
        out.append("cairosvg")
    except Exception:
        pass
    if _which("rsvg-convert"):
        out.append("rsvg-convert")
    if _which("inkscape"):
        out.append("inkscape")
    if _which("magick"):
        out.append("imagemagick")
    if os.name != "nt" and _which("convert"):
        out.append("imagemagick")
    if _which("chromium", "chromium-browser", "google-chrome", "chrome"):
        out.append("chrome")
    try:
        import PIL  # noqa: F401
        out.append("pillow")
    except Exception:
        pass
    return out


def export_png(svg_path, png_path, width=None, scale=2.0, background="white"):
    """Rasterise ``svg_path``; returns dict(ok, backend, width, height, error)."""
    root = S.load_svg(svg_path)
    vb = S.viewbox(root)
    target_w = int(width) if width else int(round(vb[2] * scale))
    target_w = max(200, min(target_w, 4000))
    target_h = int(round(target_w * vb[3] / vb[2])) if vb[2] else target_w
    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    errors = []

    # 1. cairosvg
    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=png_path,
                         output_width=target_w, output_height=target_h,
                         background_color=background)
        if _png_ok(png_path):
            return _ok("cairosvg", target_w, target_h)
    except Exception as exc:  # pragma: no cover - depends on image
        errors.append("cairosvg: %s" % exc)

    exe = _which("rsvg-convert")
    if exe:
        try:
            subprocess.run([exe, "-w", str(target_w), "-h", str(target_h),
                            "-o", png_path, svg_path], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if _png_ok(png_path):
                return _ok("rsvg-convert", target_w, target_h)
        except Exception as exc:
            errors.append("rsvg-convert: %s" % exc)

    exe = _which("inkscape")
    if exe:
        try:
            subprocess.run([exe, "--export-type=png", "--export-filename=" + png_path,
                            "--export-width=%d" % target_w, svg_path], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if _png_ok(png_path):
                return _ok("inkscape", target_w, target_h)
        except Exception as exc:
            errors.append("inkscape: %s" % exc)

    exe = _which("magick") or (None if os.name == "nt" else _which("convert"))
    if exe:
        try:
            subprocess.run([exe, "-background", background, "-density", "192",
                            svg_path, "-resize", "%dx%d" % (target_w, target_h),
                            png_path], check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE)
            if _png_ok(png_path):
                return _ok("imagemagick", target_w, target_h)
        except Exception as exc:
            errors.append("imagemagick: %s" % exc)

    exe = _which("chromium", "chromium-browser", "google-chrome", "chrome")
    if exe:
        try:
            subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox",
                            "--hide-scrollbars",
                            "--window-size=%d,%d" % (target_w, target_h),
                            "--screenshot=" + os.path.abspath(png_path),
                            "file://" + os.path.abspath(svg_path)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=60)
            if _png_ok(png_path):
                return _ok("chrome", target_w, target_h)
        except Exception as exc:
            errors.append("chrome: %s" % exc)

    try:
        _render_pillow(root, png_path, target_w)
        if _png_ok(png_path):
            return _ok("pillow", target_w, target_h)
    except Exception as exc:
        errors.append("pillow: %s" % exc)

    return {"ok": False, "backend": None, "width": 0, "height": 0,
            "error": "; ".join(errors) or "no rasteriser available"}


def _ok(backend, w, h):
    return {"ok": True, "backend": backend, "width": w, "height": h, "error": None}


def _png_ok(path):
    try:
        if os.path.getsize(path) < 200:
            return False
        with open(path, "rb") as f:
            return f.read(8) == b"\x89PNG\r\n\x1a\n"
    except OSError:
        return False


# --------------------------------------------------------------------------
# built-in Pillow renderer (subset of SVG used by the skill)
# --------------------------------------------------------------------------

def _font_paths(bold=False):
    names = (["DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf"]
             if bold else ["DejaVuSans.ttf", "Arial.ttf", "arial.ttf",
                           "Helvetica.ttc"])
    roots = [
        "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/",
        "/usr/share/fonts/truetype/liberation/", "/usr/share/fonts/",
        "C:/Windows/Fonts/", "C:/WinNT/Fonts/",
    ]
    try:
        import PIL
        roots.insert(0, os.path.join(os.path.dirname(PIL.__file__), "fonts"))
    except Exception:
        pass
    try:
        import matplotlib
        roots.insert(0, os.path.join(os.path.dirname(matplotlib.__file__),
                                     "mpl-data", "fonts", "ttf"))
    except Exception:
        pass
    out = []
    for root in roots:
        for name in names:
            p = os.path.join(root, name)
            if os.path.isfile(p):
                out.append(p)
    return out


def _load_font(size, bold=False):
    from PIL import ImageFont
    for path in _font_paths(bold):
        try:
            return ImageFont.truetype(path, int(round(size)))
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _paint(value, default=None):
    c = S.parse_color(value)
    if c is None:
        if value is None:
            return default
        if str(value).strip().lower() in ("none", "transparent"):
            return None
        return default
    r, g, b, a = c
    return (int(r), int(g), int(b), int(round(max(0.0, min(1.0, a)) * 255)))


def _sample_path(d, steps=24):
    """Flatten a path to polylines (list of point lists)."""
    tokens = S.PATH_TOKEN_RE.findall(d or "")
    polys, cur = [], []
    i = 0
    cx = cy = sx = sy = 0.0
    cmd = None
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd.lower() == "z":
                if cur:
                    cur.append((sx, sy))
                    polys.append(cur)
                    cur = []
                cx, cy = sx, sy
                continue
        if cmd is None:
            break
        low = cmd.lower()
        need = S.PATH_ARGS.get(low, 2)
        try:
            args = [float(t) for t in tokens[i:i + need]]
        except ValueError:
            break
        if len(args) < need:
            break
        i += need
        rel = cmd.islower()
        base = (cx, cy) if rel else (0.0, 0.0)
        if low == "m":
            cx, cy = base[0] + args[0], base[1] + args[1]
            sx, sy = cx, cy
            if len(cur) > 1:
                polys.append(cur)
            cur = [(cx, cy)]
            cmd = "l" if rel else "L"
        elif low == "l":
            cx, cy = base[0] + args[0], base[1] + args[1]
            cur.append((cx, cy))
        elif low == "h":
            cx = base[0] + args[0]
            cur.append((cx, cy))
        elif low == "v":
            cy = base[1] + args[0]
            cur.append((cx, cy))
        elif low in ("c", "s"):
            if low == "c":
                p0 = (cx, cy)
                p1 = (base[0] + args[0], base[1] + args[1])
                p2 = (base[0] + args[2], base[1] + args[3])
                p3 = (base[0] + args[4], base[1] + args[5])
            else:
                p0 = (cx, cy)
                p1 = (base[0] + args[0], base[1] + args[1])
                p2 = (base[0] + args[2], base[1] + args[3])
                p3 = p2
            for k in range(1, steps + 1):
                t = k / float(steps)
                mt = 1 - t
                x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
                     + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
                y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
                     + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
                cur.append((x, y))
            cx, cy = p3
        elif low in ("q", "t"):
            if low == "q":
                p0 = (cx, cy)
                p1 = (base[0] + args[0], base[1] + args[1])
                p2 = (base[0] + args[2], base[1] + args[3])
            else:
                p0 = (cx, cy)
                p1 = (base[0] + args[0], base[1] + args[1])
                p2 = p1
            for k in range(1, steps + 1):
                t = k / float(steps)
                mt = 1 - t
                x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
                y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
                cur.append((x, y))
            cx, cy = p2
        elif low == "a":
            p0 = (cx, cy)
            p1 = (base[0] + args[5], base[1] + args[6])
            rx, ry = abs(args[0]), abs(args[1])
            if rx < 1e-6 or ry < 1e-6:
                cur.append(p1)
            else:
                mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
                for k in range(1, steps + 1):
                    t = 2 * math.pi * k / float(steps)
                    cur.append((mx + rx * math.cos(t) * 0.5,
                                my + ry * math.sin(t) * 0.5))
                cur.append(p1)
            cx, cy = p1
    if len(cur) > 1:
        polys.append(cur)
    return polys


class _Ctx(object):
    __slots__ = ("fill", "stroke", "stroke_width", "font_family", "font_size",
                 "font_weight", "opacity", "text_anchor", "visible")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    def child(self, el, lock_defaults):
        d = {k: getattr(self, k) for k in self.__slots__}
        for prop in ("fill", "stroke", "stroke-width", "font-family",
                     "font-size", "font-weight", "opacity", "text-anchor"):
            v = S.get_style(el, prop)
            if v is not None:
                d[prop.replace("-", "_")] = v
        disp = S.get_style(el, "display")
        vis = S.get_style(el, "visibility")
        if (disp or "").strip() == "none" or (vis or "").strip() in ("hidden", "collapse"):
            d["visible"] = False
        return _Ctx(**d)


def _rot(angle):
    c, s = math.cos(angle), math.sin(angle)
    return (c, s, -s, c, 0.0, 0.0)


def _marker_ref(defs, value):
    if not value:
        return None
    m = re.search(r"url\(#([^)]+)\)", str(value))
    if not m:
        return None
    el = defs.get(m.group(1))
    return el if (el is not None and S.local(el.tag) == "marker") else None


def _render_marker(draw, defs, value, point, angle, stroke_user, ctx, canvas_scale,
                   visit, draw_poly):
    mk = _marker_ref(defs, value)
    if mk is None or not point:
        return
    refx = S.num(mk, "refX", 9.0)
    refy = S.num(mk, "refY", 5.0)
    size = S.num(mk, "markerWidth", 10.0) / 10.0
    k = max(0.2, stroke_user) * size * canvas_scale
    mm = S.mat_mul(
        S.mat_mul(S.mat_mul((1, 0, 0, 1, point[0], point[1]), _rot(angle)),
                  (k, 0, 0, k, 0, 0)),
        (1, 0, 0, 1, -refx, -refy))
    for child in S.children(mk):
        visit(child, mm, ctx)


def _render_pillow(root, out_path, width):
    from PIL import Image, ImageDraw

    vb = S.viewbox(root)
    scale = float(width) / vb[2] if vb[2] else 1.0
    height = int(round(vb[3] * scale))
    img = Image.new("RGB", (max(1, int(width)), max(1, height)), "white")
    draw = ImageDraw.Draw(img, "RGBA")

    defs = {}
    for el in root.iter():
        ident = el.get("id")
        if not ident:
            continue
        # a <symbol> always wins over a same-named wrapper group
        if ident not in defs or S.local(el.tag) == "symbol":
            defs[ident] = el

    base = S.mat_mul((scale, 0, 0, scale, -vb[0] * scale, -vb[1] * scale),
                     S.IDENTITY)
    ctx0 = _Ctx(fill=None, stroke=None, stroke_width="1", font_family=None,
                font_size="14", font_weight=None, opacity=None,
                text_anchor=None, visible=True)
    ctx0 = ctx0.child(root, None)

    def draw_poly(points, fill, stroke, sw, closed):
        if len(points) < 2:
            return
        if fill is not None and len(points) >= 3:
            draw.polygon(points, fill=fill)
        if stroke is not None and sw > 0:
            pts = list(points) + ([points[0]] if closed else [])
            try:
                draw.line(pts, fill=stroke, width=max(1, int(round(sw))),
                          joint="curve")
            except TypeError:  # older Pillow
                draw.line(pts, fill=stroke, width=max(1, int(round(sw))))

    def _markers(el, pts, stroke_user, ctx):
        if len(pts) < 2:
            return
        for attr, at_start in (("marker-end", False), ("marker-start", True)):
            value = S.get_style(el, attr)
            if not value:
                continue
            p, q = ((pts[0], pts[1]) if at_start else (pts[-1], pts[-2]))
            ang = math.atan2(p[1] - q[1], p[0] - q[0])
            _render_marker(draw, defs, value, p, ang, stroke_user, ctx, scale,
                           visit, draw_poly)

    def visit(el, ctm, ctx):
        tag = S.local(el.tag)
        if not S.is_svg(el):
            return
        if tag in ("defs", "symbol", "marker", "title", "desc", "metadata",
                   "style", "clipPath", "mask", "filter", "linearGradient",
                   "radialGradient", "pattern"):
            return
        ctx = ctx.child(el, None)
        if ctx.visible is False:
            return
        m = S.mat_mul(ctm, S.parse_transform(el.get("transform")))
        fill = _paint(ctx.fill)
        stroke = _paint(ctx.stroke)
        try:
            sw = float(S.length_px(ctx.stroke_width)) * scale
        except (TypeError, ValueError):
            sw = 1.0
            if stroke is not None:
                stroke = _paint(ctx.stroke)

        if tag == "rect":
            x, y = S.num(el, "x"), S.num(el, "y")
            w, h = S.num(el, "width"), S.num(el, "height")
            rx = S.num(el, "rx", S.num(el, "ry", 0.0))
            pts = []
            if rx > 0:
                steps = 8
                for (cx0, cy0, a0) in ((x + w - rx, y + rx, -90),
                                       (x + w - rx, y + h - rx, 0),
                                       (x + rx, y + h - rx, 90),
                                       (x + rx, y + rx, 180)):
                    for k in range(steps + 1):
                        a = math.radians(a0 + 90.0 * k / steps)
                        pts.append(S.apply(m, (cx0 + rx * math.cos(a),
                                               cy0 + rx * math.sin(a))))
            else:
                pts = [S.apply(m, p) for p in
                       ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
            draw_poly(pts, fill, stroke, sw, True)
        elif tag in ("circle", "ellipse"):
            cx, cy = S.num(el, "cx"), S.num(el, "cy")
            if tag == "circle":
                rx = ry = S.num(el, "r")
            else:
                rx, ry = S.num(el, "rx"), S.num(el, "ry")
            pts = [S.apply(m, (cx + rx * math.cos(2 * math.pi * k / 48),
                               cy + ry * math.sin(2 * math.pi * k / 48)))
                   for k in range(49)]
            draw_poly(pts, fill, stroke, sw, True)
        elif tag == "line":
            pts = [S.apply(m, (S.num(el, "x1"), S.num(el, "y1"))),
                   S.apply(m, (S.num(el, "x2"), S.num(el, "y2")))]
            draw_poly(pts, None, stroke, sw, False)
            _markers(el, pts, sw / scale, ctx)
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in
                    S.PATH_TOKEN_RE.findall(el.get("points") or "")]
            pts = [S.apply(m, (nums[i], nums[i + 1]))
                   for i in range(0, len(nums) - 1, 2)]
            draw_poly(pts, fill if tag == "polygon" else None, stroke, sw,
                      tag == "polygon")
            _markers(el, pts, sw / scale, ctx)
        elif tag == "path":
            for poly in _sample_path(el.get("d") or ""):
                pts = [S.apply(m, p) for p in poly]
                closed = (el.get("d") or "").strip().lower().endswith("z")
                draw_poly(pts, fill, stroke, sw, closed)
                _markers(el, pts, sw / scale, ctx)
        elif tag == "text":
            _draw_text(draw, el, m, ctx, scale)
        elif tag == "use":
            href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or ""
            ident = href[1:] if href.startswith("#") else None
            target = defs.get(ident) if ident else None
            if target is None or not S.is_svg(target):
                return
            ux, uy = S.num(el, "x"), S.num(el, "y")
            uw = S.num(el, "width", 0.0)
            uh = S.num(el, "height", 0.0)
            vb2 = target.get("viewBox")
            if vb2:
                v = [float(t) for t in S.PATH_TOKEN_RE.findall(vb2)]
                if len(v) == 4 and v[2] and v[3]:
                    uw = uw or v[2]
                    uh = uh or v[3]
                    k = min(uw / v[2], uh / v[3])
                    tx = ux + (uw - v[2] * k) / 2.0 - v[0] * k
                    ty = uy + (uh - v[3] * k) / 2.0 - v[1] * k
                    um = S.mat_mul(m, (k, 0, 0, k, tx, ty))
                else:
                    um = S.mat_mul(m, (1, 0, 0, 1, ux, uy))
            else:
                um = S.mat_mul(m, (1, 0, 0, 1, ux, uy))
            for child in S.children(target):
                visit(child, um, ctx)
            return
        elif tag == "image":
            return
        for child in S.children(el):
            visit(child, m, ctx)

    for child in S.children(root):
        visit(child, base, ctx0)
    img.save(out_path, "PNG", optimize=True)
    return {"width": img.width, "height": img.height}


def _draw_text(draw, el, m, ctx, scale):
    txt = "".join(el.itertext())
    if not txt.strip():
        return
    size = S.length_px(ctx.font_size, 14.0) * scale * math.hypot(m[0], m[1])
    if size < 1:
        return
    bold = str(ctx.font_weight or "").lower() in ("bold", "600", "700", "800",
                                                  "900", "bolder")
    font = _load_font(size, bold)
    if font is None:
        return
    color = _paint(ctx.fill) or (0, 0, 0, 255)
    anchor = (ctx.text_anchor or S.get_style(el, "text-anchor") or "start").lower()
    x = S.num(el, "x")
    y = S.num(el, "y")
    px, py = S.apply(m, (x, y))
    pil_anchor = {"start": "ls", "middle": "ms", "end": "rs"}.get(anchor, "ls")
    try:
        draw.text((px, py), txt, font=font, fill=color, anchor=pil_anchor)
    except Exception:
        draw.text((px, py - size), txt, font=font, fill=color)


if __name__ == "__main__":
    import json
    if len(sys.argv) < 3:
        print(json.dumps({"backends": available_backends()}, indent=2))
        sys.exit(0)
    print(json.dumps(export_png(sys.argv[1], sys.argv[2]), indent=2))
