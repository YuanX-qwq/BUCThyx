"""Chart builders. Each one draws into a rectangle of a `scene.Fig` and stamps data attributes.

Design rules enforced here (see rules/figure_rules.json):
- position and length encode magnitude; area and angle are never used to compare values;
- a bar axis starts at zero (a truncated bar axis is refused by `bar_ci`);
- more than `max_legend` categories are faceted, not squeezed into one legend;
- error bars always carry an explicit definition in the axis note and in the caption.
"""
import math

import scene
from scene import Linear, Log, nice_ticks, decade_ticks, fmt_num


def _jitter(i, width=0.18):
    """Deterministic jitter: same row index -> same offset on every run."""
    h = (i * 2654435761) % 1000 / 1000.0
    return (h - 0.5) * 2 * width


def box_strip(fig, rect, panel, groups, ylabel="", unit="", ylog=False, note=None,
              point_color=None, tick_size=6.5):
    """Distribution comparison: box (median/IQR/1.5 IQR whiskers) + every observation."""
    x, y, w, h = rect
    vals_all = [v for _, vs in groups for v in vs]
    lo, hi = min(vals_all), max(vals_all)
    pad = (hi - lo) * 0.08 or 1.0
    ys = (Log(max(lo, 1e-9) / 1.2, hi * 1.2, y + h, y) if ylog
          else Linear(lo - pad, hi + pad, y + h, y))
    n = len(groups)
    xs = Linear(-0.6, n - 0.4, x, x + w)
    fig.axes(panel, xs, ys, xlabel="", ylabel=ylabel,
             xticks=[i for i in range(n)],
             xfmt=lambda t: groups[int(t)][0],
             yticks=(decade_ticks(ys.vmin, ys.vmax) if ylog else nice_ticks(ys.vmin, ys.vmax)),
             yfmt=((lambda t: f"$10^{{{int(round(math.log10(t)))}}}$") if ylog else None),
             ylog=ylog, grid="y", tick_size=tick_size)
    for i, (label, vs) in enumerate(groups):
        if not vs:
            fig.text(xs(i), y + h / 2, "no data", size=6, anchor="middle", color="#888888")
            continue
        sv = sorted(vs)
        q1 = scene_quantile(sv, 0.25)
        q2 = scene_quantile(sv, 0.5)
        q3 = scene_quantile(sv, 0.75)
        iqr = q3 - q1
        lo_w = min([v for v in sv if v >= q1 - 1.5 * iqr] or [min(sv)])
        hi_w = max([v for v in sv if v <= q3 + 1.5 * iqr] or [max(sv)])
        slot = w / n
        cx = x + (i + 0.5) * slot
        hw = min(0.20 * slot, 4.0)
        fig.line(cx, ys(lo_w), cx, ys(hi_w), stroke="#000000", width=0.5,
                 data={"var": label, "stat": "whisker"})
        fig.line(cx - hw * 0.45, ys(hi_w), cx + hw * 0.45, ys(hi_w), stroke="#000000", width=0.45)
        fig.line(cx - hw * 0.45, ys(lo_w), cx + hw * 0.45, ys(lo_w), stroke="#000000", width=0.45)
        fig.rect(cx - hw, ys(q3), 2 * hw, max(0.25, ys(q1) - ys(q3)), fill="#FFFFFF",
                 stroke="#000000", width=0.55,
                 data={"var": label, "value": q2, "stat": "box"})
        fig.line(cx - hw, ys(q2), cx + hw, ys(q2), stroke="#000000", width=0.9,
                 data={"var": label, "value": q2, "stat": "median"})
        extremes = [v for v in vs if v < q1 - 3.0 * iqr or v > q3 + 3.0 * iqr]
        for j, v in enumerate(vs):
            fig.circle(cx + _jitter(j, 0.33 * hw), ys(v), 0.42,
                       fill=point_color or "#0072B2", opacity=0.45,
                       data={"var": label, "value": v, "stat": "observation", "row": j})
        for v in sorted(extremes)[:2]:
            right = cx + hw + 1.0
            if right > x + w - 6:
                fig.text(cx - hw - 1.0, ys(v) + 0.8, f"{v:g}", size=5.8, color="#444444",
                         anchor="end")
            else:
                fig.text(right, ys(v) + 0.8, f"{v:g}", size=5.8, color="#444444")
        fig.text(cx, y + h + 6.2, f"n={len(vs)}", size=6.0, anchor="middle",
                 color="#333333")
    if note:
        fig.text(x + w, y - 2.4, note, size=5.8, anchor="end", color="#333333")


def scene_quantile(sorted_vals, q):
    if not sorted_vals:
        return float("nan")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def bar_ci(fig, rect, panel, groups, ylabel="", err_label="mean with 95% CI", horizontal=False,
           ylog=False, tick_size=6.5, colors=None):
    """Mean with 95% CI. The value axis always starts at 0 unless a log scale is chosen."""
    x, y, w, h = rect
    means = [g[1] for g in groups]
    his = [g[3] for g in groups]
    top = max(his) if his else 1.0
    if ylog:
        ys = Log(min([g[2] for g in groups if g[2] > 0] or [top / 10]) / 1.5, top * 1.5, y + h, y)
    else:
        ys = Linear(0.0, top * 1.12 if top > 0 else 1.0, y + h, y)
    n = len(groups)
    if horizontal:
        xs, ys2 = ys, Linear(-0.6, n - 0.4, y + h, y)
        fig.axes(panel, xs, ys2, ylabel="", xlabel=ylabel,
                 xticks=nice_ticks(ys.vmin, ys.vmax), yticks=[i for i in range(n)],
                 yfmt=lambda t: groups[int(t)][0], grid="x", tick_size=tick_size)
    else:
        xs = Linear(-0.6, n - 0.4, x, x + w)
        fig.axes(panel, xs, ys, xlabel="", ylabel=ylabel, xticks=[i for i in range(n)],
                 xfmt=lambda t: groups[int(t)][0],
                 yticks=nice_ticks(ys.vmin, ys.vmax), ylog=ylog, grid="y",
                 tick_size=tick_size)
    slot = w / max(1, n)
    for i, (label, m, lo, hi, nn) in enumerate(groups):
        col = (colors[i] if colors else "#0072B2")
        bw = slot * 0.62
        if horizontal:
            fig.rect(xs(0), ys2(i) - bw / 2, xs(m) - xs(0), bw,
                     fill=col, stroke="none",
                     data={"var": label, "value": m, "stat": "mean", "n": nn})
            cx = xs(m)
            fig.line(cx, ys2(i), xs(hi), ys2(i), stroke="#000000", width=0.55,
                     data={"var": label, "value": hi, "stat": "ci_high"})
            fig.line(cx, ys2(i), xs(lo), ys2(i), stroke="#000000", width=0.55,
                     data={"var": label, "value": lo, "stat": "ci_low"})
        else:
            fig.rect(x + (i + 0.5) * slot - bw / 2, ys(m), bw, ys(0) - ys(m), fill=col, stroke="none",
                     data={"var": label, "value": m, "stat": "mean", "n": nn})
            fig.line(x + (i + 0.5) * slot, ys(lo), x + (i + 0.5) * slot, ys(hi), stroke="#000000", width=0.55,
                     data={"var": label, "value": hi, "stat": "ci_high"})
            fig.line(xs(i), ys(hi), xs(i), ys(hi), stroke="#000000", width=0.55)
            fig.line(xs(i), ys(lo), xs(i), ys(lo), stroke="#000000", width=0.55)
        fig.text(xs(i) if not horizontal else xs(m), (y + h + 6.2) if not horizontal else ys2(i) - 2.2,
                 f"n={nn}", size=5.8, anchor="middle", color="#333333")
    note_y = y - 2.4 if not horizontal else y + h + 4.6
    fig.text(x + w, note_y, err_label, size=5.8, anchor="end", color="#333333")


def scatter_fit(fig, rect, panel, xs_, ys_, xlabel="", ylabel="", fit=None, r=None, n=None,
                xlog=False, ylog=False, color="#0072B2", tick_size=6.5, xfmt=None, yfmt=None):
    """Relationship: points, OLS line and its 95% confidence band for the mean response."""
    x, y, w, h = rect
    xlo, xhi = min(xs_), max(xs_)
    ylo, yhi = min(ys_), max(ys_)
    xpad = (xhi - xlo) * 0.05 or 1
    ypad = (yhi - ylo) * 0.08 or 1
    xsc = Log(max(xlo, 1e-9) / 1.2, xhi * 1.2, x, x + w) if xlog else Linear(xlo - xpad, xhi + xpad, x, x + w)
    ysc = Log(max(ylo, 1e-9) / 1.2, yhi * 1.2, y + h, y) if ylog else Linear(ylo - ypad, yhi + ypad, y + h, y)
    fig.axes(panel, xsc, ysc, xlabel=xlabel, ylabel=ylabel,
             xticks=(decade_ticks(xsc.vmin, xsc.vmax) if xlog else nice_ticks(xsc.vmin, xsc.vmax)),
             yticks=(decade_ticks(ysc.vmin, ysc.vmax) if ylog else nice_ticks(ysc.vmin, ysc.vmax)),
             xlog=xlog, ylog=ylog, grid="both", tick_size=tick_size, xfmt=xfmt, yfmt=yfmt)
    if fit:
        band = fit.get("band") or []
        if band:
            upper = [(xsc(px), ysc(py)) for px, py in band["upper"]]
            lower = [(xsc(px), ysc(py)) for px, py in reversed(band["lower"])]
            fig.polyline(upper + lower, stroke="none", fill=color, width=0.0, layer=1,
                         closed=True)
            fig.items[-1]["opacity"] = 0.14
        fig.line(xsc(fit["x0"]), ysc(fit["y0"]), xsc(fit["x1"]), ysc(fit["y1"]),
                 stroke=color, width=1.0, layer=2,
                 data={"stat": "fit", "value": fit.get("slope")})
    for i, (px, py) in enumerate(zip(xs_, ys_)):
        fig.circle(xsc(px), ysc(py), 0.55, fill=color, stroke="#FFFFFF", width=0.25,
                   opacity=0.75, data={"var": "x", "value": py, "stat": "point", "row": i})
    if r is not None:
        txt = f"r = {r:.3f}" if r is not None else ""
        if n:
            txt += f", n = {n}"
        fig.text(x + w - 1.5, y + 4.0, txt, size=6.0, anchor="end")


def heatmap(fig, rect, panel, matrix, row_labels, col_labels, cbar_label="", vmin=None,
            vmax=None, diverging=False, annotate=None, tick_size=5.8, cbar_w=3.0):
    """Matrix: sequential (or diverging) colour with an explicit, labelled colour bar."""
    x, y, w, h = rect
    nr, nc = len(matrix), len(matrix[0])
    vmin = min(min(r) for r in matrix) if vmin is None else vmin
    vmax = max(max(r) for r in matrix) if vmax is None else vmax
    if vmax == vmin:
        vmax = vmin + 1
    cw, ch = w / nc, h / nr
    lo, hi = vmin, vmax
    for i in range(nr):
        for j in range(nc):
            v = matrix[i][j]
            col = _ramp(v, lo, hi, diverging)
            fig.rect(x + j * cw, y + i * ch, cw, ch, fill=col, stroke="#FFFFFF", width=0.3,
                     data={"var": f"{row_labels[i]}|{col_labels[j]}", "value": v, "stat": "cell"})
            if (annotate is None and nr * nc <= 100) or annotate:
                lum = _luminance(col)
                fig.text(x + j * cw + cw / 2, y + i * ch + ch / 2 + 1.0, f"{v:.2f}",
                         size=5.6, anchor="middle",
                         color="#FFFFFF" if lum < 0.45 else "#111111")
    for j, lab in enumerate(col_labels):
        fig.text(x + j * cw + cw / 2, y + h + 3.6, lab, size=tick_size, anchor="end", rotation=-35)
    for i, lab in enumerate(row_labels):
        fig.text(x - 1.2, y + i * ch + ch / 2 + 0.8, lab, size=tick_size, anchor="end")
    # colour bar
    cbar = FigCbar(fig, x + w + 4.0, y, cbar_w, h, vmin, vmax, diverging, cbar_label)
    cbar.draw()
    return cbar


class FigCbar:
    def __init__(self, fig, x, y, w, h, vmin, vmax, diverging, label):
        self.f, self.x, self.y, self.w, self.h = fig, x, y, w, h
        self.vmin, self.vmax, self.div, self.label = vmin, vmax, diverging, label

    def draw(self):
        n = 48
        for k in range(n):
            v = self.vmin + (self.vmax - self.vmin) * (k + 0.5) / n
            self.f.rect(self.x, self.y + self.h * (1 - (k + 1) / n), self.w, self.h / n + 0.02,
                        fill=_ramp(v, self.vmin, self.vmax, self.div), stroke="none")
        self.f.rect(self.x, self.y, self.w, self.h, fill="none", stroke="#000000", width=0.35)
        for t in nice_ticks(self.vmin, self.vmax, 4):
            yy = self.y + self.h * (1 - (t - self.vmin) / (self.vmax - self.vmin))
            self.f.line(self.x + self.w, yy, self.x + self.w + 0.8, yy, stroke="#000000", width=0.4)
            self.f.text(self.x + self.w + 2.2, yy + 0.7, fmt_num(t), size=5.8)
        if self.label:
            self.f.text(self.x + self.w / 2 + 2.0, self.y - 2.0, self.label, size=6.0,
                        anchor="middle")


def _ramp(v, lo, hi, diverging):
    """Brewer-like ramps, colour-blind safe: viridis-ish sequential, RdBu-like diverging."""
    t = 0.0 if hi == lo else max(0.0, min(1.0, (v - lo) / (hi - lo)))
    if diverging:
        # blue -> light -> red through neutral, symmetric around the midpoint
        if t < 0.5:
            a, b, u = (0.13, 0.40, 0.67), (0.96, 0.96, 0.96), t / 0.5
        else:
            a, b, u = (0.96, 0.96, 0.96), (0.70, 0.09, 0.17), (t - 0.5) / 0.5
        rgb = tuple(a[i] + (b[i] - a[i]) * u for i in range(3))
    else:
        # viridis control points (dark purple -> teal -> yellow-green)
        stops = [(0.0, (0.267, 0.005, 0.329)), (0.25, (0.229, 0.322, 0.545)),
                 (0.5, (0.128, 0.567, 0.551)), (0.75, (0.369, 0.789, 0.383)),
                 (1.0, (0.993, 0.906, 0.144))]
        for k in range(len(stops) - 1):
            t0, c0 = stops[k]
            t1, c1 = stops[k + 1]
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0)
                rgb = tuple(c0[i] + (c1[i] - c0[i]) * u for i in range(3))
                break
        else:
            rgb = stops[-1][1]
    return "#" + "".join("%02X" % round(c * 255) for c in rgb)


def _luminance(hexcol):
    import palette
    return palette.luminance(hexcol)


def line_series(fig, rect, panel, series, xlabel="", ylabel="", xlog=False, ylog=False,
                tick_size=6.5, direct_labels=True):
    """Trend: position encodes time, one line per series, direct labels when few series."""
    x, y, w, h = rect
    allp = [p for _, pts, _ in series for p in pts]
    xlo, xhi = min(p[0] for p in allp), max(p[0] for p in allp)
    ylo, yhi = min(p[1] for p in allp), max(p[1] for p in allp)
    xsc = Linear(xlo, xhi if xhi > xlo else xlo + 1, x, x + w)
    ysc = (Log(max(ylo, 1e-9) / 1.2, yhi * 1.2, y + h, y) if ylog
           else Linear(max(0.0, ylo - (yhi - ylo) * 0.1), yhi + (yhi - ylo) * 0.12, y + h, y))
    fig.axes(panel, xsc, ysc, xlabel=xlabel, ylabel=ylabel,
             xticks=nice_ticks(xlo, xhi, 5),
             yticks=(decade_ticks(ysc.vmin, ysc.vmax) if ylog else nice_ticks(ysc.vmin, ysc.vmax)),
             xlog=xlog, ylog=ylog, grid="y", tick_size=tick_size)
    for label, pts, col in series:
        pts = sorted(pts)
        fig.polyline([(xsc(a), ysc(b)) for a, b in pts], stroke=col, width=0.9, layer=2,
                     data={"var": label, "stat": "series", "value": len(pts)})
        for a, b in pts:
            fig.marker(xsc(a), ysc(b), "circle", 1.5, col, data={"var": label, "value": b,
                                                                  "stat": "point"})
        if direct_labels:
            a, b = pts[-1]
            fig.text(xsc(a) + 1.0, ysc(b) + 0.8, label, size=6.0, color=col)


def hist(fig, rect, panel, values, bins=20, xlabel="", ylabel="Count", tick_size=6.5,
         color="#0072B2"):
    x, y, w, h = rect
    lo, hi = min(values), max(values)
    if hi == lo:
        hi = lo + 1
    edges = [lo + (hi - lo) * k / bins for k in range(bins + 1)]
    counts = [0] * bins
    for v in values:
        k = min(bins - 1, int((v - lo) / (hi - lo) * bins))
        counts[k] += 1
    ymax = max(counts) or 1
    xsc = Linear(lo, hi, x, x + w)
    ysc = Linear(0, ymax * 1.12, y + h, y)
    fig.axes(panel, xsc, ysc, xlabel=xlabel, ylabel=ylabel, xticks=nice_ticks(lo, hi),
             yticks=nice_ticks(0, ymax), grid="y", tick_size=tick_size)
    for k, c in enumerate(counts):
        fig.rect(xsc(edges[k]), ysc(c), xsc(edges[k + 1]) - xsc(edges[k]) - 0.15,
                 ysc(0) - ysc(c), fill=color, stroke="none",
                 data={"var": "bin", "value": c, "stat": "bin_count", "n": c, "axis": "y",
                       "lo": edges[k], "hi": edges[k + 1]})


def stacked_bar(fig, rect, panel, categories, parts, table, ylabel="Proportion",
                tick_size=6.5, colors=None):
    """Composition across categories, as horizontal 100% segments (never a pie)."""
    x, y, w, h = rect
    n = len(categories)
    xsc = Linear(0, 1, x, x + w)
    ysc = Linear(-0.6, n - 0.4, y + h, y)
    fig.axes(panel, xsc, ysc, xlabel=ylabel, ylabel="", xticks=nice_ticks(0, 1, 5),
             xfmt=lambda t: f"{t*100:.0f}%", yticks=list(range(n)),
             yfmt=lambda t: categories[int(t)], grid="x", tick_size=tick_size)
    bh = 0.62
    for i, cat in enumerate(categories):
        left = 0.0
        for k, part in enumerate(parts):
            v = table[i][k]
            if v <= 0:
                continue
            fig.rect(xsc(left), ysc(i) - bh * (h / n) / 2, xsc(left + v) - xsc(left),
                     bh * (h / n), fill=(colors[k] if colors else "#0072B2"), stroke="#FFFFFF",
                     width=0.4, data={"var": f"{cat}|{part}", "value": v, "stat": "share"})
            if v >= 0.08:
                fig.text(xsc(left + v / 2), ysc(i) + 0.8, f"{v*100:.0f}", size=5.4,
                         anchor="middle", color="#FFFFFF")
            left += v


def sorted_bar(fig, rect, panel, items, xlabel="Count", color="#0072B2", tick_size=6.5):
    """One categorical variable: counts ranked, horizontal bars from a zero baseline."""
    x, y, w, h = rect
    items = sorted(items, key=lambda kv: (-kv[1], str(kv[0])))
    n = len(items)
    top = max(c for _, c in items) or 1
    xsc = Linear(0.0, top * 1.18, x, x + w)
    ysc = Linear(n - 0.5, -0.5, y + h, y)
    fig.axes(panel, xsc, ysc, xlabel=xlabel, ylabel="", xticks=nice_ticks(0, top),
             yticks=list(range(n)), yfmt=lambda t: abbreviated_label(items[int(t)][0]),
             grid="x", tick_size=tick_size)
    slot = h / max(1, n)
    for i, (label, count) in enumerate(items):
        fig.rect(x, y + (i + 0.5) * slot - slot * 0.3, xsc(count) - x, slot * 0.6,
                 fill=color, stroke="none",
                 data={"var": str(label), "value": count, "stat": "bin_count", "n": count,
                       "axis": "x"})
        fig.text(xsc(count) + 1.0, y + (i + 0.5) * slot + 0.8, str(count), size=5.8)


def abbreviated_label(label, limit=24):
    s = str(label)
    return s if len(s) <= limit else s[: limit - 1] + "."
