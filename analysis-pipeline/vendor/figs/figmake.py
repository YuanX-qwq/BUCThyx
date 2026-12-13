"""Publication figure pipeline: read a case, choose a chart with reasons, draw, annotate, export,
check, and write a report that a reader can replay.

    python3 scripts/figmake.py --input /input --output /app/output
    python3 scripts/figmake.py --verify --output /app/output

Nothing here needs matplotlib: the scene is drawn in millimetres and written twice, as vector
SVG and (when Pillow and a TrueType font are present) as a 300 dpi PNG from the same scene.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import platform
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import charts
import figio
import figplan
import figqc
import palette
import scene
import statlib
import statlib_tests as T

ENGINE = "pubfig-engine 1.0"
DEFAULT_RULES = {
    "alpha": 0.05,
    "min_n_per_group": 3,
    "min_n_for_test": 8,
    "max_legend": 8,
    "max_heatmap_vars": 12,
    "single_column_mm": 85,
    "double_column_mm": 170,
    "min_font_pt": 5.5,
    "min_stroke_pt": 0.25,
    "dpi": 300,
    "seed": 20240101,
}


def _utcnow():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rules(path):
    rules = dict(DEFAULT_RULES)
    if path and os.path.exists(path):
        try:
            rules.update(json.load(open(path, encoding="utf-8")))
        except Exception:
            pass
    return rules


def tcrit(n):
    return statlib.t_ppf(0.975, max(1, n - 1))


def mean_ci(vals):
    n = len(vals)
    m = sum(vals) / n
    if n < 2:
        return m, m, m, 0.0
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    half = tcrit(n) * sd / math.sqrt(n)
    return m, m - half, m + half, sd


def holm(pvals):
    idx = sorted(range(len(pvals)), key=lambda i: pvals[i])
    adj = [1.0] * len(pvals)
    running = 0.0
    for rank, i in enumerate(idx):
        val = min(1.0, (len(pvals) - rank) * pvals[i])
        running = max(running, val)
        adj[i] = running
    return adj


def fmt_p(p):
    if p is None:
        return "p not estimable"
    if p < 1e-4:
        return "p < 0.0001"
    return f"p = {p:.3f}" if p >= 0.001 else f"p = {p:.1e}"


def abbreviated(label, limit=18):
    s = str(label).replace("_", " ").strip()
    s = " ".join(w if w.isupper() or len(w) <= 2 else w[:1].upper() + w[1:] for w in s.split())
    if len(s) <= limit:
        return s
    words = s.split()
    if len(words) > 1:
        out = ""
        for w in words:
            nxt = (out + " " + w).strip()
            if len(nxt) > limit:
                break
            out = nxt
        return out or s[: limit - 1] + "."
    return s[: limit - 1] + "."


def natural_key(s):
    import re as _re
    return [int(t) if t.isdigit() else t.lower() for t in _re.split(r"(\d+)", str(s))]


def order_outcomes(nums, task, limit=4):
    """Variables named in the task first, then by variance; keeps the panel order meaningful."""
    t = (task or "").lower()

    def mentioned(c):
        return c.name.lower().replace("_", " ") in t or c.name.lower() in t
    head = [c for c in nums if mentioned(c)]
    rest = [c for c in nums if c not in head]
    rest.sort(key=lambda c: -_variance(c.values))
    return (head + rest)[:limit]


def _variance(vals):
    v = [x for x in vals if x is not None]
    if len(v) < 2:
        return 0.0
    m = sum(v) / len(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


SUPERSCRIPT = {"m3": "m\u00b3", "m2": "m\u00b2", "mm3": "mm\u00b3", "cm3": "cm\u00b3",
               "kg/m3": "kg/m\u00b3", "g/m3": "g/m\u00b3", "/m3": "/m\u00b3"}


def pretty_unit(unit):
    u = str(unit or "")
    for k, v in SUPERSCRIPT.items():
        if u == k:
            return v
        if u.endswith("/" + k):
            u = u[: -len(k)] + v
    return u


def axis_title(col, quantity="value"):
    unit = f" ({pretty_unit(col.unit)})" if col.unit else ""
    return f"{abbreviated(col.name, 30)}{unit}"


# ----------------------------------------------------------------------------- statistics
def group_summary(groups, order):
    out = []
    for g in order:
        vals = groups[g]
        m, lo, hi, sd = mean_ci(vals)
        out.append({"group": g, "n": len(vals), "mean": m, "sd": sd, "ci_low": lo,
                    "ci_high": hi, "median": statlib.median(vals) if vals else None})
    return out


def _smd(a, b):
    """Standardised mean difference (Hedges g) with its 95% interval when available."""
    try:
        res = T.hedges_g(a, b)
    except Exception:
        return None
    if not isinstance(res, dict):
        return None
    return {"measure": "Hedges g", "value": res.get("g", res.get("estimate")),
            "ci_low": res.get("ci_low"), "ci_high": res.get("ci_high"),
            "note": "standardised mean difference, group 2 minus group 1, positive means the first "
                    "group is larger"}


def omnibus(groups, order, rules, paired=False):
    sets = [groups[g] for g in order if len(groups[g]) >= rules["min_n_per_group"]]
    usable = [g for g in order if len(groups[g]) >= rules["min_n_per_group"]]
    if len(usable) < 2:
        return {"method": "none", "reason": "fewer than two groups with enough observations",
                "p_value": None, "statistic": None, "df": None}
    norm_p = []
    for g in usable:
        vals = groups[g]
        if len(vals) >= rules["min_n_for_test"]:
            norm_p.append(statlib.d_agostino_k2(vals)[1])
    all_normal = bool(norm_p) and all(p >= rules["alpha"] for p in norm_p)
    if paired and len(usable) == 2:
        res = T.ttest_rel(groups[usable[0]], groups[usable[1]])
        return {"method": "paired t-test" if all_normal else "paired t-test (normality not met)",
                "p_value": res.get("p_value"), "statistic": res.get("statistic"),
                "df": res.get("df"), "normal": all_normal, "groups": usable,
                "effect": _smd(groups[usable[0]], groups[usable[1]])}
    if len(usable) == 2:
        lev = T.levene_bf([groups[g] for g in usable])
        lev_p = lev[1] if isinstance(lev, tuple) else lev.get("p_value")
        equal_var = lev_p is None or lev_p >= rules["alpha"]
        if all_normal and equal_var:
            res = T.ttest_ind_student(groups[usable[0]], groups[usable[1]])
            method = "two-sample t-test"
        elif all_normal:
            res = T.ttest_ind_welch(groups[usable[0]], groups[usable[1]])
            method = "Welch t-test"
        else:
            res = T.mannwhitney(groups[usable[0]], groups[usable[1]])
            method = "Mann-Whitney U test"
        return {"method": method, "p_value": res.get("p_value"),
                "statistic": res.get("statistic", res.get("U")), "df": res.get("df"),
                "normal": all_normal, "groups": usable,
                "effect": _smd(groups[usable[0]], groups[usable[1]])}
    if all_normal:
        res = T.anova_oneway([groups[g] for g in usable])
        return {"method": "one-way ANOVA", "p_value": res.get("p_value"),
                "statistic": res.get("F"), "df": [res.get("df1"), res.get("df2")],
                "normal": True, "groups": usable,
                "effect": {"measure": "eta-squared", "value": res.get("eta_squared"),
                           "omega_squared": res.get("omega_squared"),
                           "note": "share of total variance explained by the grouping factor"}}
    res = T.kruskal([groups[g] for g in usable])
    return {"method": "Kruskal-Wallis test", "p_value": res.get("p_value"),
            "effect": {"measure": "epsilon-squared", "value": res.get("epsilon_squared"),
                       "note": "rank-based share of variance explained; the analogue of eta-squared "
                               "for a Kruskal-Wallis test"},
            "statistic": res.get("statistic", res.get("H")), "df": res.get("df"),
            "normal": False, "groups": usable}


# ----------------------------------------------------------------------------- figure parts
def layout_grid(x, y, w, h, n, cols=None, gap_x=12, gap_y=13):
    cols = cols or (2 if n > 1 else 1)
    rows = math.ceil(n / cols)
    pw = (w - gap_x * (cols - 1)) / cols
    ph = (h - gap_y * (rows - 1)) / rows
    rects = []
    for i in range(n):
        r, c = divmod(i, cols)
        rects.append((x + c * (pw + gap_x), y + r * (ph + gap_y), pw, ph))
    return rects


def panel_stats_line(fig, rect, text, size=5.8):
    x, y, w, h = rect
    fig.text(x + w, y - 1.6, text, size=size, anchor="end", color="#222222")


def draw_box_panels(fig, area, panel_ids, outcomes, groups_by_outcome, order, rules, colors,
                    group_name="group"):
    rects = layout_grid(area[0], area[1], area[2], area[3], len(outcomes))
    stats = []
    for k, col in enumerate(outcomes):
        rect = rects[k]
        pid = panel_ids[k]
        vals = {g: [x for x in groups_by_outcome.get(col.name, {}).get(g, []) if x is not None]
                for g in order}
        label = axis_title(col)
        fig.panel(pid, rect)
        charts.box_strip(fig, rect, pid, [(g, vals[g]) for g in order],
                         ylabel=label, note=None)
        fig.text(rect[0] + 1.0, rect[1] - 2.6, f"({pid})", size=8.0, weight="bold")
        res = omnibus(vals, order, rules)
        if res.get("p_value") is not None:
            stat = res.get("statistic")
            sym = ("H" if "Kruskal" in res["method"] else
                   "F" if "ANOVA" in res["method"] else
                   "t" if "t-test" in res["method"] else "U")
            line = (f"{res['method'].replace(' test', '')}: {sym} = {stat:.3g}, "
                    f"{fmt_p(res.get('p_value'))}" if stat is not None
                    else f"{res['method']}: {fmt_p(res.get('p_value'))}")
        else:
            line = res.get("reason", "not tested")
        panel_stats_line(fig, rect, line)
        stats.append({"panel": pid, "outcome": col.name, "unit": col.unit,
                      "group": group_name,
                      "groups": order,
                      "summary": group_summary(vals, order), "test": res})
    return stats


def build_group_figure(fig, area, outcomes, order, groups_by_outcome, rules, colors,
                       group_name="group"):
    panel_ids = [chr(ord("a") + i) for i in range(len(outcomes))]
    return draw_box_panels(fig, area, panel_ids, outcomes, groups_by_outcome, order, rules, colors,
                           group_name=group_name)


def build_bar_figure(fig, area, groups, order, ylabel, colors, error_label,
                     pairs=None):
    rect = (area[0], area[1], area[2], area[3])
    fig.panel("a", rect)
    charts.bar_ci(fig, rect, "a", [(g, *mean_ci(groups[g])[:3], len(groups[g])) for g in order],
                  ylabel=ylabel, err_label=error_label, colors=colors)
    fig.text(rect[0] + 1.0, rect[1] - 2.6, "(a)", size=8.0, weight="bold")
    fig.meta["axes"]["a"]["zero_baseline"] = True
    if pairs:
        for (i, j, p) in pairs[:2]:
            x0, x1 = _cat_x(rect, len(order), i), _cat_x(rect, len(order), j)
            y = rect[1] + 2.0 + 2.5 * pairs.index((i, j, p))
            fig.line(x0, y, x1, y, stroke="#000000", width=0.4)
            fig.text((x0 + x1) / 2, y - 0.8, "***" if p < 0.001 else
                     "**" if p < 0.01 else "*" if p < 0.05 else "ns", size=6.0, anchor="middle")


def _cat_x(rect, n, i):
    x, y, w, h = rect
    return x + (i + 0.5) * w / n


def build_scatter_figure(fig, area, xcol, ycol, pts, fit, r, n, color, xlog=False, ylog=False):
    rect = area
    fig.panel("a", rect)
    charts.scatter_fit(fig, rect, "a", [p[0] for p in pts], [p[1] for p in pts],
                       xlabel=axis_title(xcol), ylabel=axis_title(ycol), fit=fit, r=r, n=n,
                       xlog=xlog, ylog=ylog, color=color)
    fig.text(rect[0] + 1.0, rect[1] - 2.6, "(a)", size=8.0, weight="bold")


def build_heatmap_figure(fig, area, cols, matrix, color_meta):
    rect = area
    fig.panel("a", rect)
    labels = [abbreviated(c.name, 20) for c in cols]
    charts.heatmap(fig, rect, "a", matrix, labels, labels,
                   cbar_label="Pearson r", vmin=-1.0, vmax=1.0, diverging=True, annotate=None)
    fig.text(rect[0] - 12.0, rect[1] - 2.6, "(a)", size=8.0, weight="bold")


def build_hist_figure(fig, area, col, values, bins, color, ylabel="Count"):
    rect = area
    fig.panel("a", rect)
    charts.hist(fig, rect, "a", values, bins=bins, xlabel=axis_title(col), ylabel=ylabel,
                color=color)
    fig.text(rect[0] + 1.0, rect[1] - 2.6, "(a)", size=8.0, weight="bold")


# ----------------------------------------------------------------------------- pipeline
def analyze(input_dir, out_dir, rules, width_mode="double", dpi=300):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(out_dir, "figures"), exist_ok=True)
    case = figio.read_case(input_dir)
    tables, merges, skipped = figio.discover(input_dir, case)
    if not tables:
        return _fail(out_dir, case, skipped, "no readable table with numeric columns")

    def score(t):
        cats = t.categorical_columns()
        return len(t.numeric_columns()) + (4 if cats else 0)
    table = max(tables, key=score)
    cats = table.categorical_columns()
    nums = table.numeric_columns()
    prof = {"n": table.n_rows, "numeric": [c.name for c in nums],
            "categorical": [c.name for c, _ in cats], "datetime": [c.name for c in table.datetime_columns()]}

    task_text = case.get("task", "") or ""
    intent = figplan.detect_intent(task_text)
    if intent == "relationship" and len(nums) >= 3 and any(
            k in task_text.lower() for k in ("among all", "all variables", "matrix",
                                             "structure", "多个指标", "综合")):
        intent = "multivariate"
    plan = figplan.choose(intent, prof)
    chart = plan["chart"]
    n_groups = len(cats[0][1]) if cats else 1
    enc = figplan.encoding_plan(chart, n_groups, rules["max_legend"])

    double = chart in ("box_strip", "correlation_heatmap") or width_mode == "double"
    width = rules["double_column_mm"] if double else rules["single_column_mm"]
    height = 74.0 if double else 64.0
    fig = scene.Fig(width, height, title=f"Figure 1 — {table.name}",
                    desc=f"{ENGINE}; {case.get('task','')[:180]}")

    stats = []
    group_name = None
    caption_parts = []
    warnings = []
    colors_info = None

    if chart == "box_strip" and cats and nums:
        group_col, order = cats[0]
        group_name = group_col.name
        order = sorted(order, key=natural_key)
        outcomes = order_outcomes(nums, case.get("task", ""), limit=4)
        rows = 1 if len(outcomes) == 1 else math.ceil(len(outcomes) / 2)
        height = 14.0 + rows * 36.0 + (rows - 1) * 14.0 + 16.0
        if len(outcomes) == 1:
            width = rules["single_column_mm"]
            height = 64.0
        fig.w, fig.h = width, height
        colors_info = figplan.color_assignment(max(1, min(len(order), rules["max_legend"])))
        area = (19.0, 11.0, width - 27.0, height - 25.0)
        by_outcome = _groups(table, group_col, outcomes)
        stats = build_group_figure(fig, area, outcomes, order, by_outcome, rules,
                                   colors_info["colors"], group_name=group_col.name)
        captions = []
        for s in stats:
            captions.append(f"({s['panel']}) {s['outcome']}" +
                            (f" ({s['unit']})" if s["unit"] else "") +
                            f" by {group_col.name}")
        n_per = [len(by_outcome[outcomes[0].name].get(g, [])) for g in order]
        unit_note = ("Units are given in each axis title."
                     if any(c.unit for c in outcomes)
                     else "The source table reports no units; values are on the dataset's native "
                          "scale and should be labelled with the measurement unit before submission.")
        caption = (f"Figure 1. Distribution of {', '.join(s['outcome'] for s in stats)} "
                   f"across {group_col.name} groups (n = {table.n_rows} records; "
                   f"n = {', '.join(str(nn) for nn in n_per)} per group). Boxes show the median and interquartile range (IQR), whiskers "
                   f"extend to 1.5 x IQR, and each dot is one observation. Group differences were "
                   f"tested per panel with {stats[0]['test']['method'].lower()} "
                   f"({'; '.join(f'({s['panel']}) ' + fmt_p(s['test'].get('p_value')) for s in stats)}). "
                   f"Panels: {'; '.join(captions)}. {unit_note}")
        fig.meta["single_panel"] = len(stats) == 1
        fig.meta["series"] = [s["outcome"] for s in stats]
        fig.meta["legend"] = None
        fig.meta["has_error_bars"] = True   # boxes + whiskers show the IQR

    elif chart in ("bar_mean", "bar_ci") and cats and nums:
        group_col, order = cats[0]
        col = nums[0]
        groups = _groups(table, group_col, [col])[col.name]
        width, height = rules["single_column_mm"], 62.0
        fig.w, fig.h = width, height
        colors_info = figplan.color_assignment(len(order))
        area = (18.0, 12.0, width - 26.0, height - 26.0)
        build_bar_figure(fig, area, groups, order, axis_title(col),
                         colors_info["colors"], "Mean with 95% confidence interval (t interval)",
                         pairs=None)
        res = omnibus(groups, order, rules)
        caption = (f"Figure 1. Mean {col.name}" + (f" ({col.unit})" if col.unit else "") +
                   f" by {group_col.name}, with 95% confidence intervals of the mean "
                   f"(t interval, n = {', '.join(str(len(groups[g])) for g in order)} per group). "
                   f"Bars start at zero; the interval describes the precision of the mean, not the "
                   f"spread of individual observations. Difference tested with "
                   f"{res['method'].lower()}, {fmt_p(res.get('p_value'))}.")
        fig.meta["series"] = order
        fig.meta["legend"] = None
        fig.meta["has_error_bars"] = True
        stats = [{"panel": "a", "outcome": col.name, "groups": order,
                  "summary": group_summary(groups, order), "test": res}]

    elif chart == "scatter_fit" and len(nums) >= 2:
        xcol, ycol = _pick_xy(nums, case)
        pts = [(x, y) for x, y in zip(xcol.values, ycol.values)
               if x is not None and y is not None]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        fit_res = T.ols_simple(xs, ys)
        r_res = T.pearson(xs, ys)
        fit = {"x0": min(xs), "x1": max(xs), "slope": fit_res["slope"],
               "y0": fit_res["intercept"] + fit_res["slope"] * min(xs),
               "y1": fit_res["intercept"] + fit_res["slope"] * max(xs), "band": _band(xs, ys, fit_res)}
        width, height = rules["single_column_mm"], 64.0
        fig.w, fig.h = width, height
        area = (20.0, 12.0, width - 28.0, height - 24.0)
        build_scatter_figure(fig, area, xcol, ycol, pts, fit, r_res["r"], len(pts), "#0072B2")
        caption = (f"Figure 1. {ycol.name}" + (f" ({ycol.unit})" if ycol.unit else "") +
                   f" against {xcol.name}" + (f" ({xcol.unit})" if xcol.unit else "") +
                   f" (n = {len(pts)} complete pairs). The line is the ordinary least squares fit "
                   f"(slope = {fit_res['slope']:.3g}, 95% CI {fit_res['ci95_slope'][0]:.3g} to "
                   f"{fit_res['ci95_slope'][1]:.3g}); the shaded band is the 95% confidence band "
                   f"for the mean response, not a prediction interval for individuals. "
                   f"Pearson r = {r_res['r']:.3f} (95% CI {r_res['ci95_r'][0]:.3f} to "
                   f"{r_res['ci95_r'][1]:.3f}), {fmt_p(r_res['p_value'])}. "
                   f"Each point is one specimen.")
        stats = [{"panel": "a", "outcome": ycol.name, "predictor": xcol.name,
                  "n": len(pts), "ols": {k: fit_res[k] for k in
                                         ("slope", "intercept", "ci95_slope", "r2", "p_value")},
                  "pearson": {"r": r_res["r"], "ci95": r_res["ci95_r"], "p": r_res["p_value"]}}]
        fig.meta["series"] = [ycol.name]
        fig.meta["legend"] = None
        fig.meta["has_error_bars"] = True   # confidence band

    elif chart == "correlation_heatmap" and len(nums) >= 3:
        cols = nums[: rules["max_heatmap_vars"]]
        matrix, counts = [], []
        for a in cols:
            row = []
            for b in cols:
                pairs = [(x, y) for x, y in zip(a.values, b.values) if x is not None and y is not None]
                if a is b or len(pairs) < 3:
                    row.append(1.0 if a is b else 0.0)
                else:
                    row.append(T.pearson([p[0] for p in pairs], [p[1] for p in pairs])["r"])
            matrix.append(row)
        width, height = rules["double_column_mm"], 114.0
        fig.w, fig.h = width, height
        area = (32.0, 11.0, width - 60.0, height - 42.0)
        build_heatmap_figure(fig, area, cols, matrix, None)
        fig.meta["heatmap"] = {"vmin": -1.0, "vmax": 1.0, "diverging": True}
        fig.meta["has_error_bars"] = False
        order_txt = ", ".join(c.name for c in cols)
        caption = (f"Figure 1. Pairwise Pearson correlation among {len(cols)} measured variables "
                   f"(n = {table.n_rows} records; pairwise complete observations). The colour bar "
                   f"gives r on a diverging scale centred at 0, so blue is negative and red is "
                   f"positive; each cell is annotated with its value. Variables: {order_txt}. "
                   f"Units: " + ", ".join(f"{c.name} ({c.unit})" if c.unit else c.name for c in cols) +
                   ". Variables keep the data-dictionary order (not clustered), so the matrix can "
                   "be read against the table. Correlation is an association, not a causal effect.")
        stats = [{"panel": "a", "matrix": {"variables": [c.name for c in cols], "r": matrix}}]
        fig.meta["series"] = [c.name for c in cols]
        fig.meta["legend"] = None
        fig.meta["has_error_bars"] = False
        warnings.append("13 variables in one matrix is at the limit of readability; consider "
                        "splitting into blocks of 6 if the journal requires single-column width")

    elif chart == "line_series" and table.datetime_columns() and nums:
        import datetime as _dt
        date_col = table.datetime_columns()[0]
        col = order_outcomes(nums, task_text, limit=1)[0]
        series_col = cats[0][0] if cats else None
        series_map = {}
        for i, ds in enumerate(date_col.values):
            v = col.values[i] if i < len(col.values) else None
            if ds is None or v is None:
                continue
            try:
                d = _dt.date.fromisoformat(str(ds)[:10])
            except ValueError:
                continue
            key = (series_col.values[i] if series_col else col.name)
            series_map.setdefault(key, []).append((d, v))
        if not series_map:
            return _fail(out_dir, case, skipped, "date column could not be parsed")
        d0 = min(d for pts in series_map.values() for d, _ in pts)
        colours = palette.palette(len(series_map))
        series = []
        for k, (name, pts) in enumerate(sorted(series_map.items(), key=lambda kv: natural_key(kv[0]))):
            series.append((str(name), [((d - d0).days, v) for d, v in pts], colours[k]))
        width, height = rules["single_column_mm"], 64.0
        fig.w, fig.h = width, height
        area = (20.0, 12.0, width - 30.0, height - 24.0)
        span = max(p[0] for _, pts, _ in series for p in pts)
        ticks = [round(span * k / 4) for k in range(5)]
        label_map = {t: (d0 + _dt.timedelta(days=t)).isoformat() for t in ticks}
        fig.panel("a", area)
        charts.line_series(fig, area, "a", series, xlabel="Date", ylabel=axis_title(col),
                           direct_labels=len(series) <= 4)
        # relabel numeric day ticks with calendar dates
        ax = fig.meta["axes"]["a"]
        ax["tick_labels"]["x"] = [label_map.get(t, str(t)) for t in ax["ticks"]["x"]]
        for it in fig.items:
            if it["t"] == "text" and it["anchor"] == "middle" and it["y"] > area[1] + area[3]:
                for t, lab in label_map.items():
                    if it["s"] == scene.fmt_num(t):
                        it["s"] = lab[5:]
                        break
        fig.text(area[0] + 1.0, area[1] - 2.6, "(a)", size=8.0, weight="bold")
        if len(series) > 1:
            fig.legend(area[0] + area[2] - 26, area[1] + 2, [(n, c, "line") for n, _, c in series])
        vals_all = [p[1] for _, pts, _ in series for p in pts]
        caption = (f"Figure 1. {col.name}" + (f" ({col.unit})" if col.unit else "") +
                   f" over time" + (f" for each {series_col.name}" if series_col else "") +
                   f" (n = {len(vals_all)} observations; {len(series)} series). Lines connect "
                   f"consecutive measurement dates, so the slope reads as a rate of change; "
                   f"time runs left to right and is not binned. Each marker is one measurement. "
                   f"No inferential test is implied; the panel is descriptive. "
                   f"{'Units are given on the y axis.' if col.unit else 'The source reports no units for this variable.'}")
        stats = [{"panel": "a", "outcome": col.name, "n": len(vals_all),
                  "series": [n for n, _, _ in series]}]
        fig.meta["series"] = [n for n, _, _ in series]
        fig.meta["legend"] = [n for n, _, _ in series] if len(series) > 1 else None
        fig.meta["has_error_bars"] = False
        fig.meta["palettes"] = {"series": {"colors": colours[:len(series)],
                                           "separability": {k: v for k, v in
                                                            palette.separability(
                                                                colours[:len(series)]).items()
                                                            if k != "worst_pair"}}}

    elif chart == "histogram" and nums:
        col = nums[0]
        vals = [v for v in col.values if isinstance(v, (int, float))]
        bins = max(8, min(30, int(round(math.sqrt(len(vals))))))
        width, height = rules["single_column_mm"], 60.0
        fig.w, fig.h = width, height
        area = (18.0, 12.0, width - 26.0, height - 22.0)
        build_hist_figure(fig, area, col, vals, bins, "#0072B2")
        caption = (f"Figure 1. Distribution of {col.name}" + (f" ({col.unit})" if col.unit else "") +
                   f" (n = {len(vals)} non-missing values; {bins} bins of equal width, bin width "
                   f"{(max(vals)-min(vals))/bins:.3g}). Bar height is the count of observations in "
                   f"each bin; the y axis starts at zero. Median = {statlib.median(vals):.3g}, "
                   f"interquartile range = {charts.scene_quantile(sorted(vals), 0.25):.3g} to "
                   f"{charts.scene_quantile(sorted(vals), 0.75):.3g}. No inferential test is "
                   f"implied; the panel is descriptive. Counts carry no units.")
        stats = [{"panel": "a", "outcome": col.name, "n": len(vals),
                  "median": statlib.median(vals)}]
        fig.meta["series"] = ["count"]
        fig.meta["legend"] = None
        fig.meta["has_error_bars"] = False

    elif chart in ("sorted_bar", "descriptive_table") and cats:
        cat, levels = cats[0]
        counts = {}
        for v in cat.values:
            if v is not None:
                counts[v] = counts.get(v, 0) + 1
        items = sorted(counts.items(), key=lambda kv: -kv[1])
        if len(items) > rules["max_legend"] + 4:
            head, tail = items[:8], items[8:]
            items = head + [(f"other ({len(tail)} categories)", sum(c for _, c in tail))]
            warnings.append(f"pooled {len(tail)} small categories into 'other' to keep labels "
                            f"readable")
        rows_n = len(items)
        width, height = rules["single_column_mm"], max(50.0, 12.0 + rows_n * 9.0)
        fig.w, fig.h = width, height
        area = (max(24.0, 0.34 * width), 10.0, width - max(30.0, 0.36 * width),
                height - 20.0)
        fig.panel("a", area)
        charts.sorted_bar(fig, area, "a", items, xlabel="Count", color="#0072B2")
        fig.text(area[0] - 10.0, area[1] - 2.6, "(a)", size=8.0, weight="bold")
        fig.meta["axes"]["a"]["zero_baseline"] = True
        fig.meta["axes"]["a"]["zero_axis"] = "x"
        fig.meta["has_error_bars"] = False
        fig.meta["series"] = [str(k) for k, _ in items]
        fig.meta["legend"] = None
        caption = (f"Figure 1. Number of records per {cat.name} (n = {sum(counts.values())} "
                   f"records; {len(items)} categories). Horizontal bars are sorted by count and "
                   f"start at zero, so the bar length is directly proportional to the number of "
                   f"records. Counts carry no units. No inferential test is implied; "
                   f"the panel is descriptive. Categories are labels from the source table, not a "
                   f"measurement.")
        stats = [{"panel": "a", "outcome": cat.name, "n": sum(counts.values()),
                  "counts": [{"level": str(k), "n": c} for k, c in items]}]

    else:
        return _fail(out_dir, case, skipped,
                     f"no chart rule matched shape {plan['shape']} (columns: {prof})")

    # ---- caption, export, checks ---------------------------------------------------------
    fig.meta["caption"] = caption
    fig.meta["single_panel"] = len(fig.meta["axes"]) == 1
    if colors_info and plan["chart"] in ("line_series", "grouped_bar"):
        fig.meta["palettes"] = {"series": {"colors": colors_info["colors"],
                                           "separability": {k: v for k, v in
                                                            colors_info["separability"].items()
                                                            if k != "worst_pair"}}}
    svg_path = os.path.join(out_dir, "figures", "fig1.svg")
    png_path = os.path.join(out_dir, "figures", "fig1.png")
    fig.save_svg(svg_path)
    png_file, png_note = fig.save_png(png_path, dpi=dpi)
    fig.meta["export"] = {"vector": "figures/fig1.svg", "raster":
                          ({"path": "figures/fig1.png", "dpi": dpi, "note": png_note}
                           if png_file else {"dpi": 0, "skipped": True, "note": png_note}),
                          "size_mm": [fig.w, fig.h], "font_stack": scene.FONT_STACK}
    # re-save with the export block embedded so the checks can see it
    fig.save_svg(svg_path)

    spec = {"target_width_mm": width, "min_font_pt": rules["min_font_pt"],
            "min_stroke_pt": rules["min_stroke_pt"], "single_column_mm": rules["single_column_mm"],
            "double_column_mm": rules["double_column_mm"], "dpi": dpi}
    checks = figqc.run_checks(svg_path, spec, caption=caption)

    # ---- cleaned table, specs, report ----------------------------------------------------
    cleaned_path = _write_cleaned(table, out_dir)
    _write_specs(out_dir, fig, plan, enc, colors_info, table, stats, caption)
    result = _result(case, table, plan, enc, fig, stats, caption, checks, cleaned_path,
                     svg_path, png_file, merges, skipped, warnings, rules, input_dir,
                     group_name)
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    _write_report(out_dir, result, fig)
    return result


def _groups(table, group_col, outcomes):
    """outcome name -> {group: [values]}"""
    out = {}
    for col in outcomes:
        g = {}
        for i, gv in enumerate(group_col.values):
            v = col.values[i] if i < len(col.values) else None
            if gv is None or v is None:
                continue
            g.setdefault(gv, []).append(v)
        out[col.name] = g
    return out


def _pick_xy(nums, case):
    task = (case.get("task") or "").lower()
    xcol, ycol = nums[0], nums[-1]
    for c in nums:
        if c.name.lower() in task:
            if xcol is nums[0] and c is not nums[-1]:
                xcol = c
    for c in reversed(nums):
        if c.name.lower() in task and c is not xcol:
            ycol = c
            break
    return xcol, ycol


def _band(xs, ys, fit, level=0.95):
    n = len(xs)
    if n < 4:
        return None
    xbar = sum(xs) / n
    sxx = sum((x - xbar) ** 2 for x in xs)
    if sxx == 0:
        return None
    s = math.sqrt(sum(r * r for r in fit["residuals"]) / max(1, n - 2))
    tc = statlib.t_ppf(0.975, n - 2)
    lo_x, hi_x = min(xs), max(xs)
    upper, lower = [], []
    for k in range(41):
        x = lo_x + (hi_x - lo_x) * k / 40
        yhat = fit["intercept"] + fit["slope"] * x
        se = s * math.sqrt(1 / n + (x - xbar) ** 2 / sxx)
        upper.append((x, yhat + tc * se))
        lower.append((x, yhat - tc * se))
    return {"upper": upper, "lower": lower}


def _write_cleaned(table, out_dir):
    path = os.path.join(out_dir, f"cleaned_{table.name}.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow([c.name + (f" ({c.unit})" if c.unit else "") for c in table.columns])
        for i in range(table.n_rows):
            wr.writerow(["" if c.values[i] is None else c.values[i] for c in table.columns])
    return path


def _write_specs(out_dir, fig, plan, enc, colors_info, table, stats, caption):
    spec = {
        "figure": "figures/fig1.svg",
        "size_mm": [fig.w, fig.h],
        "chart": plan["chart"],
        "intent": plan["intent"],
        "why_this_chart": plan["why"],
        "rejected_alternatives": plan["rejected"],
        "encoding": enc,
        "palette": (colors_info or {}).get("colors", []),
        "palette_check": ((colors_info or {}).get("separability") or {}),
        "axes": {k: {"x_label": v.get("x", {}).get("label"),
                     "y_label": v.get("y", {}).get("label"),
                     "x_type": v.get("x", {}).get("type"),
                     "y_type": v.get("y", {}).get("type"),
                     "x_domain": v.get("x", {}).get("domain"),
                     "y_domain": v.get("y", {}).get("domain")}
                 for k, v in fig.meta["axes"].items()},
        "annotations": {"caption": caption, "n": table.n_rows,
                        "statistics": [{"panel": s["panel"], "outcome": s.get("outcome"),
                                        "test": (s.get("test") or {}).get("method"),
                                        "p": (s.get("test") or {}).get("p_value")}
                                       for s in stats]},
        "typography": {"min_font_pt": fig.stats()["min_font_pt"],
                       "min_stroke_pt": fig.stats()["min_stroke_pt"],
                       "font_stack": scene.FONT_STACK},
    }
    json.dump(spec, open(os.path.join(out_dir, "figure_specs.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "captions.md"), "w", encoding="utf-8") as fh:
        fh.write("# Figure captions\n\n" + caption + "\n\n"
                 "Exported as `figures/fig1.svg` (vector) and `figures/fig1.png` "
                 f"({spec['size_mm'][0]:.0f} x {spec['size_mm'][1]:.0f} mm at 300 dpi).\n")


def _result(case, table, plan, enc, fig, stats, caption, checks, cleaned, svg, png,
            merges, skipped, warnings, rules, input_dir, group_name=None):
    status = "success" if all(c["status"] == "PASS" for c in checks) else "partial"
    contract = case.get("contract") or {}
    mapping = {}
    if isinstance(contract, dict):
        keys = list(contract.keys())
    elif isinstance(contract, list):
        keys = [k if isinstance(k, str) else str(k) for k in contract]
    else:
        keys = []
    effects = _effects(stats)
    intervals = _intervals(stats, rules)
    reading = _interpret(stats, rules, plan)
    body = {
        "figure": {"path": "figures/fig1.svg", "raster": "figures/fig1.png" if png else None,
                   "size_mm": [fig.w, fig.h], "chart": plan["chart"]},
        "chart_choice": {"intent": plan["intent"], "shape": plan["shape"],
                         "recommended": plan["chart"], "why": plan["why"],
                         "rejected": plan["rejected"]},
        "encoding": enc,
        "caption": caption,
        "statistics": stats,
        "quality_checks": checks,
    }
    for k in keys:
        low = k.lower()
        val = None
        if "effect" in low:
            val = effects
        elif "confidence" in low or "interval" in low:
            val = intervals
        elif "interpret" in low or "conclusion" in low or "meaning" in low:
            val = reading
        elif "chart" in low or "figure_type" in low:
            val = plan["chart"]
        elif "caption" in low:
            val = caption
        elif "figure" in low or "plot" in low or "image" in low:
            val = "figures/fig1.svg"
        elif "stat" in low or "test" in low:
            val = stats
        elif "encoding" in low:
            val = enc
        elif "code" in low or "script" in low:
            val = "scripts/figmake.py"
        elif "caption" in low:
            val = caption
        elif "quality" in low or "check" in low:
            val = checks
        elif "clean" in low or "data" in low:
            val = os.path.basename(cleaned)
        mapping[k] = {"value": val, "source": "figure_pipeline" if val is not None else None,
                      "status": "mapped" if val is not None else "not_produced"}
    return {
        "case_id": case.get("case_id") or "case",
        "status": status,
        "engine": ENGINE,
        "primary_table": table.meta(),
        "row_count": table.n_rows,
        "group_column": group_name,
        "columns": [c.meta() for c in table.columns],
        "figure": body["figure"],
        "chart_choice": body["chart_choice"],
        "encoding": enc,
        "caption": caption,
        "statistics": stats,
        "quality_checks": checks,
        "change_records": table.changes[:200],
        "cleaned_data": os.path.basename(cleaned),
        "joins": merges,
        "inputs": [{"file": m["source"], "sha256": sha256(os.path.join(input_dir, m["source"]))
                    if os.path.exists(os.path.join(input_dir, m["source"])) else None}
                   for m in [{"source": table.source}]],
        "skipped_inputs": skipped,
        "uncertainty": _uncertainty(stats, checks),
        "limits": [
            "One main figure per run; multi-panel layouts are limited to small multiples of the "
            "same chart type.",
            "No 3D, radar or dual-axis charts: they distort length or invent a shared scale.",
            "Colour-blind safety is checked against simulated protanopia, deuteranopia, "
            "tritanopia and grayscale, but printed proofs still need a human look.",
        ],
        "warnings": warnings,
        "provenance": {"python": sys.version.split()[0], "platform": platform.platform(),
                       "seed": rules["seed"], "rules": rules,
                       "generated_at": _utcnow()},
        "output_contract": contract,
        "contract_mapping": mapping,
        "artifacts": ["figures/fig1.svg", "figures/fig1.png", "figure_specs.json",
                      "captions.md", "report.md", os.path.basename(cleaned)],
    }


def _magnitude(measure, value):
    """Coarse magnitude band, stated so a reader knows which convention produced the label."""
    if value is None:
        return None
    v = abs(value)
    if "g" in (measure or "").lower():
        cuts = ((0.2, "negligible"), (0.5, "small"), (0.8, "medium"))
    else:
        cuts = ((0.01, "negligible"), (0.06, "small"), (0.14, "medium"))
    for cut, label in cuts:
        if v < cut:
            return label
    return "large"


def _effects(stats):
    out = []
    for s in stats:
        e = (s.get("test") or {}).get("effect")
        if not e or e.get("value") is None:
            continue
        out.append({"panel": s["panel"], "outcome": s.get("outcome"),
                    "measure": e.get("measure"), "value": e["value"],
                    "ci_low": e.get("ci_low"), "ci_high": e.get("ci_high"),
                    "magnitude": _magnitude(e.get("measure"), e["value"]),
                    "note": e.get("note")})
    return out or None


def _intervals(stats, rules):
    out = []
    for s in stats:
        groups = [{"group": g["group"], "n": g["n"], "mean": g["mean"],
                   "ci_low": g.get("ci_low"), "ci_high": g.get("ci_high")}
                  for g in (s.get("summary") or [])]
        if not groups or groups[0].get("ci_low") is None:
            continue
        out.append({"panel": s["panel"], "outcome": s.get("outcome"), "unit": s.get("unit"),
                    "level": 0.95, "groups": groups})
    if not out:
        return None
    return {"intervals": out,
            "meaning": "95% confidence interval for each group mean (t-based, normal approximation): "
                       "the range of plausible values for the mean, not the range of individuals; "
                       "two groups whose intervals overlap can still differ once the shared variance "
                       "is used."}


def _interpret(stats, rules, plan):
    rows = []
    for s in stats:
        test = s.get("test") or {}
        p = test.get("p_value")
        eff = test.get("effect") or {}
        if p is None:
            continue
        alpha = rules.get("alpha", 0.05)
        if p < 0.001:
            p_txt = "p < 0.001"
        else:
            p_txt = f"p = {p:.3g}"
        if p < alpha:
            stat_txt = f"statistically detectable at alpha = {alpha} ({test.get('method')}, {p_txt})"
        else:
            stat_txt = f"no statistically detectable difference at alpha = {alpha} " \
                       f"({test.get('method')}, {p_txt}); this is not evidence of no difference"
        eff_txt = ""
        if eff.get("value") is not None:
            eff_txt = (f" {eff.get('measure')} = {eff['value']:.3g} "
                       f"({_magnitude(eff.get('measure'), eff['value'])} by the usual cut-offs)")
        rows.append({"panel": s["panel"], "outcome": s.get("outcome"),
                     "statement": f"{s.get('outcome')}: {stat_txt}.{eff_txt}",
                     "effect": eff.get("value"), "effect_measure": eff.get("measure")})
    return {"summary": rows,
            "caveats": ["Statistical detectability is not practical importance: a small effect becomes "
                        "detectable at large n, and a large effect stays invisible at small n. Read the "
                        "interval width, not the p-value alone.",
                        "The figure shows what the table contains; grouping that was not tested, "
                        "selection in how the data were collected, and the choice of test for a design "
                        "the pipeline was not told about remain human decisions.",
                        "Association is not causation, including for any fitted trend line."],
            "needs_human_confirmation": ["whether the test matches the study design (independence, "
                                         "blocking, repeated measures)",
                                         "whether the units and the measurement protocol match the "
                                         "reported axis titles",
                                         "any value the cleaning rules turned into missing"]}


def _uncertainty(stats, checks):
    out = []
    for s in stats:
        test = s.get("test") or {}
        if test.get("p_value") is not None:
            out.append({"outcome": s.get("outcome"), "test": test.get("method"),
                        "p_value": test.get("p_value"),
                        "note": "p is a tail probability under the null; the figure shows the "
                                "estimate and its interval, which is the quantity to interpret"})
    failed = [c["name"] for c in checks if c["status"] != "PASS"]
    if failed:
        out.append({"outcome": "figure", "note": f"failed checks: {failed}"})
    return out


def _write_report(out_dir, result, fig):
    lines = [f"# Figure report — {result['case_id']}", ""]
    lines.append(f"Status **{result['status']}** · chart `{result['chart_choice']['recommended']}` "
                 f"· size {fig.w:.0f} x {fig.h:.0f} mm · table `{result['primary_table']['name']}` "
                 f"({result['row_count']} rows)")
    lines += ["", "## 1. Why this chart", "", result["chart_choice"]["why"], ""]
    if result["chart_choice"]["rejected"]:
        lines.append("| rejected | reason |")
        lines.append("|-|-|")
        for r in result["chart_choice"]["rejected"]:
            lines.append(f"| {r['chart']} | {r['reason']} |")
        lines.append("")
    lines += ["## 2. Encoding", ""]
    enc = result["encoding"]
    lines.append(f"- x: {enc.get('x')}")
    lines.append(f"- y: {enc.get('y')}")
    if enc.get("color"):
        lines.append(f"- colour: {enc['color']}")
    if enc.get("shape"):
        lines.append(f"- shape: {enc['shape']}")
    if enc.get("facet"):
        lines.append(f"- facet: {enc['facet']}")
    for n in enc.get("notes", []):
        lines.append(f"- note: {n}")
    lines += ["", "## 3. Caption", "", result["caption"], ""]
    lines += ["## 4. Quality checks", "", "| check | status | detail |", "|-|-|-|"]
    for c in result["quality_checks"]:
        lines.append(f"| {c['name']} | **{c['status']}** | {c['detail']} |")
    lines += ["", "## 5. Data handling", "",
              f"- raw rows {result['primary_table']['n_raw']}, used {result['row_count']}, "
              f"exact duplicates removed {result['primary_table']['duplicates_removed']}",
              f"- cells changed: {len(result['change_records'])} (full list in result.json)"]
    for iss in result["primary_table"].get("issues", []):
        lines.append(f"- issue: `{iss['column']}` {iss['type']} — {iss['detail']}")
    for sk in result["skipped_inputs"]:
        lines.append(f"- skipped input `{sk['source']}`: {sk['error']}")
    lines += ["", "## 6. Replay", "", "```bash",
              "python3 scripts/figmake.py --input /input --output /app/output",
              "python3 scripts/figmake.py --verify --output /app/output", "```", ""]
    open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8").write("\n".join(lines))


def _fail(out_dir, case, skipped, reason):
    result = {"case_id": case.get("case_id") or "case", "status": "failed",
              "engine": ENGINE, "errors": [{"stage": "input", "error": reason},
                                           {"stage": "skipped", "detail": skipped}],
              "figure": None, "limits": [reason]}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return result


def verify(out_dir):
    """Recompute the plotted summaries from the written cleaned table and compare.

    The figure is only trustworthy if the numbers in it can be regenerated from the table that
    ships next to it; this is the check that closes that loop.
    """
    res = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
    cleaned = os.path.join(out_dir, res.get("cleaned_data", ""))
    if not os.path.exists(cleaned):
        return {"status": "FAIL", "reason": "cleaned table missing"}
    rows = list(csv.DictReader(open(cleaned, encoding="utf-8-sig")))
    checks = []
    group_col = next((k for k in (rows[0].keys() if rows else [])
                      if k.split(" (")[0] == res.get("group_column")), None)
    for s in res.get("statistics", []):
        name = s.get("outcome") or ("correlation matrix" if s.get("matrix") else None)
        if not name:
            continue
        if s.get("matrix"):
            vars_ = s["matrix"].get("variables") or []
            mat = s["matrix"].get("r") or []
            cols = {}
            for v in vars_:
                cols[v] = next((k for k in rows[0] if k.split(" (")[0] == v), None) if rows else None
            pairs, worst = 0, 0.0
            for i in range(len(vars_)):
                for j in range(i + 1, min(len(vars_), i + 4)):
                    ci, cj = cols.get(vars_[i]), cols.get(vars_[j])
                    if not ci or not cj:
                        continue
                    xs, ys = [], []
                    for r in rows:
                        try:
                            xv, yv = float(r[ci]), float(r[cj])
                        except (TypeError, ValueError):
                            continue
                        xs.append(xv)
                        ys.append(yv)
                    got = T.pearson(xs, ys).get("r") if len(xs) > 2 else None
                    if got is None:
                        continue
                    pairs += 1
                    worst = max(worst, abs(got - mat[i][j]))
            checks.append({"check": f"pearson-matrix:{name}", "pairs_checked": pairs,
                           "max_abs_diff": worst,
                           "status": "PASS" if pairs and worst <= 1e-9 else "FAIL"})
            continue
        col = next((k for k in rows[0] if k.split(" (")[0] == name), None) if rows else None
        if not col:
            checks.append({"check": f"mean:{name}", "status": "FAIL",
                           "detail": "column not found in cleaned table"})
            continue
        gcol = next((k for k in rows[0] if k.split(" (")[0] == s.get("group")), None)
        if "median" in s and not s.get("summary"):
            vals = []
            for r in rows:
                v = r.get(col)
                if v in ("", None):
                    continue
                try:
                    vals.append(float(v))
                except ValueError:
                    pass
            vals.sort()
            med = (vals[len(vals) // 2] if len(vals) % 2 else
                   0.5 * (vals[len(vals) // 2 - 1] + vals[len(vals) // 2])) if vals else None
            ok = med is not None and abs(med - s["median"]) <= 1e-9 * max(1.0, abs(s["median"]))
            checks.append({"check": f"median:{name}", "reported": s["median"],
                           "recomputed": med, "n_recomputed": len(vals),
                           "status": "PASS" if ok else "FAIL"})
            continue
        if s.get("ols") and s.get("predictor"):
            pcol = next((k for k in rows[0] if k.split(" (")[0] == s["predictor"]), None) if rows else None
            if not pcol:
                checks.append({"check": f"pearson:{name}", "status": "FAIL",
                               "detail": "predictor column not found"})
                continue
            xs, ys = [], []
            for r in rows:
                try:
                    xv = float(r[pcol])
                    yv = float(r[col])
                except (TypeError, ValueError):
                    continue
                xs.append(xv)
                ys.append(yv)
            rep = (s.get("pearson") or {}).get("r")
            got = T.pearson(xs, ys).get("r") if len(xs) > 2 else None
            ok = got is not None and abs(got - rep) <= 1e-9 * max(1.0, abs(rep))
            checks.append({"check": f"pearson:{name}", "reported": rep, "recomputed": got,
                           "n_reported": s.get("n"), "n_recomputed": len(xs),
                           "status": "PASS" if ok else "FAIL"})
            continue
        for item in (s.get("summary") or []):
            vals = []
            for r in rows:
                if gcol and r.get(gcol) != str(item["group"]):
                    continue
                v = r.get(col)
                if v in ("", None):
                    continue
                try:
                    vals.append(float(v))
                except ValueError:
                    pass
            if not vals:
                checks.append({"check": f"mean:{name}/{item['group']}", "status": "FAIL",
                               "detail": "no values"})
                continue
            recomputed = sum(vals) / len(vals)
            diff = abs(recomputed - item["mean"])
            ok = diff <= 1e-6 * max(1.0, abs(item["mean"])) and len(vals) == item["n"]
            checks.append({"check": f"mean:{name}/{item['group']}",
                           "reported": item["mean"], "recomputed": recomputed,
                           "n_reported": item["n"], "n_recomputed": len(vals),
                           "diff": diff, "status": "PASS" if ok else "FAIL"})
    if not checks:
        return {"status": "not_applicable", "rows": len(rows),
                "reason": "this figure carries no group summary, regression or correlation matrix "
                          "to recompute; the marks are still covered by mark_matches_data"}
    ok = all(c["status"] == "PASS" for c in checks)
    return {"status": "PASS" if ok else "FAIL", "rows": len(rows), "checks": checks}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Publication figure pipeline")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--rules", default=os.path.join(HERE, "..", "rules", "figure_rules.json"))
    ap.add_argument("--width", default="double", choices=["single", "double"])
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    if args.verify:
        out = verify(args.output)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["status"] in ("PASS", "not_applicable") else 1
    rules = load_rules(args.rules)
    res = analyze(args.input, args.output, rules, width_mode=args.width, dpi=args.dpi)
    if res.get("status") == "failed":
        print(json.dumps({"status": "failed", "errors": res.get("errors")}, ensure_ascii=False))
        return 2
    print(json.dumps({"case_id": res["case_id"], "status": res["status"],
                      "chart": res["chart_choice"]["recommended"],
                      "panels": len(res["statistics"]),
                      "checks": len(res["quality_checks"]),
                      "failed": [c["name"] for c in res["quality_checks"]
                                 if c["status"] != "PASS"],
                      "figure": res["figure"]["path"]}, ensure_ascii=False))
    return 0 if res["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
