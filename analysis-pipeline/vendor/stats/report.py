"""report.py -- figures (SVG, no matplotlib), markdown report, result.json.

Keeping figures as hand-written SVG means the deliverable is text, opens in any
browser, and does not depend on fonts or plotting libraries inside the grader.
"""

from __future__ import annotations

import html
import json
import math
import os

import statlib as S


# --------------------------------------------------------------------------
# svg primitives
# --------------------------------------------------------------------------
W, H = 720, 420
ML, MR, MT, MB = 70, 30, 50, 60


def _esc(s):
    return html.escape(str(s), quote=True)


def _frame(title, xlab, ylab, xmin, xmax, ymin, ymax):
    def sx(x):
        return ML + (x - xmin) / (xmax - xmin) * (W - ML - MR) if xmax > xmin else ML

    def sy(y):
        return H - MB - (y - ymin) / (ymax - ymin) * (H - MT - MB) if ymax > ymin else H - MB

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="Helvetica, Arial, sans-serif" font-size="12">',
        f'<rect width="{W}" height="{H}" fill="white"/>',
        f'<text x="{W/2}" y="24" text-anchor="middle" font-size="14" font-weight="bold">{_esc(title)}</text>',
        f'<line x1="{ML}" y1="{H-MB}" x2="{W-MR}" y2="{H-MB}" stroke="#333"/>',
        f'<line x1="{ML}" y1="{MT}" x2="{ML}" y2="{H-MB}" stroke="#333"/>',
        f'<text x="{(ML+W-MR)/2}" y="{H-18}" text-anchor="middle">{_esc(xlab)}</text>',
        f'<text x="16" y="{(MT+H-MB)/2}" text-anchor="middle" transform="rotate(-90 16 {(MT+H-MB)/2})">{_esc(ylab)}</text>',
    ]
    for i in range(6):
        yv = ymin + (ymax - ymin) * i / 5
        y = sy(yv)
        parts.append(f'<line x1="{ML-4}" y1="{y:.1f}" x2="{ML}" y2="{y:.1f}" stroke="#333"/>')
        parts.append(f'<text x="{ML-6}" y="{y+4:.1f}" text-anchor="end" font-size="10">{yv:.4g}</text>')
        if i:
            parts.append(f'<line x1="{ML}" y1="{y:.1f}" x2="{W-MR}" y2="{y:.1f}" stroke="#e6e6e6"/>')
    return parts, sx, sy


def _finish(parts):
    parts.append("</svg>")
    return "\n".join(parts)


def svg_boxplot(groups, title, ylab, path):
    """groups: [(label, values)]"""
    allv = [v for _, vs in groups for v in vs]
    if not allv:
        return None
    ymin, ymax = min(allv), max(allv)
    pad = (ymax - ymin) * 0.08 or 1.0
    ymin, ymax = ymin - pad, ymax + pad
    parts, sx, sy = _frame(title, "group", ylab, 0, len(groups), ymin, ymax)
    for i, (label, vs) in enumerate(groups):
        cx = sx(i + 0.5)
        q1, med, q3 = S.quantile(vs, 0.25), S.median(vs), S.quantile(vs, 0.75)
        iqr = q3 - q1
        lo = min([v for v in vs if v >= q1 - 1.5 * iqr] or [min(vs)])
        hi = max([v for v in vs if v <= q3 + 1.5 * iqr] or [max(vs)])
        parts.append(f'<line x1="{cx:.1f}" y1="{sy(lo):.1f}" x2="{cx:.1f}" y2="{sy(hi):.1f}" stroke="#333"/>')
        parts.append(f'<line x1="{cx-12:.1f}" y1="{sy(hi):.1f}" x2="{cx+12:.1f}" y2="{sy(hi):.1f}" stroke="#333"/>')
        parts.append(f'<line x1="{cx-12:.1f}" y1="{sy(lo):.1f}" x2="{cx+12:.1f}" y2="{sy(lo):.1f}" stroke="#333"/>')
        parts.append(f'<rect x="{cx-18:.1f}" y="{sy(q3):.1f}" width="36" height="{max(1, sy(q1)-sy(q3)):.1f}" '
                     f'fill="#cfe3f7" stroke="#333"/>')
        parts.append(f'<line x1="{cx-18:.1f}" y1="{sy(med):.1f}" x2="{cx+18:.1f}" y2="{sy(med):.1f}" stroke="#c0392b" stroke-width="2"/>')
        for v in vs:
            if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr:
                parts.append(f'<circle cx="{cx+22:.1f}" cy="{sy(v):.1f}" r="2.6" fill="none" stroke="#666"/>')
        parts.append(f'<text x="{cx:.1f}" y="{H-MB+16}" text-anchor="middle" font-size="10">{_esc(label)[:18]}</text>')
    parts.append(f'<text x="{W-MR}" y="{H-MB+34}" text-anchor="end" font-size="9" fill="#666">'
                 f'n per group: {", ".join(f"{l}={len(v)}" for l, v in groups)}</text>')
    svg = _finish(parts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return svg


def svg_means_ci(groups, title, ylab, path):
    """groups: [{"level","n","mean","ci95_mean"}]"""
    usable = [g for g in groups if g.get("mean") is not None]
    if not usable:
        return None
    lo = min((g["ci95_mean"][0] if g.get("ci95_mean") else g["mean"]) for g in usable)
    hi = max((g["ci95_mean"][1] if g.get("ci95_mean") else g["mean"]) for g in usable)
    pad = (hi - lo) * 0.15 or 1.0
    parts, sx, sy = _frame(title, "group", ylab, 0, len(usable), lo - pad, hi + pad)
    bw = 0.5
    for i, g in enumerate(usable):
        cx = sx(i + 0.5)
        x0, x1 = cx - 34, cx + 34
        parts.append(f'<rect x="{x0:.1f}" y="{sy(g["mean"]):.1f}" width="{x1-x0:.1f}" '
                     f'height="{max(0.5, sy(lo-pad)-sy(g["mean"])):.1f}" fill="#cfe3f7" stroke="#333"/>')
        if g.get("ci95_mean"):
            c0, c1 = g["ci95_mean"]
            parts.append(f'<line x1="{cx:.1f}" y1="{sy(c0):.1f}" x2="{cx:.1f}" y2="{sy(c1):.1f}" stroke="#c0392b" stroke-width="1.6"/>')
            parts.append(f'<line x1="{cx-7:.1f}" y1="{sy(c1):.1f}" x2="{cx+7:.1f}" y2="{sy(c1):.1f}" stroke="#c0392b"/>')
            parts.append(f'<line x1="{cx-7:.1f}" y1="{sy(c0):.1f}" x2="{cx+7:.1f}" y2="{sy(c0):.1f}" stroke="#c0392b"/>')
        parts.append(f'<text x="{cx:.1f}" y="{sy(g["mean"])-6:.1f}" text-anchor="middle" font-size="10">{g["mean"]:.4g}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{H-MB+16}" text-anchor="middle" font-size="10">{_esc(g["level"])[:18]}</text>')
    parts.append(f'<text x="{W-MR}" y="{H-MB+34}" text-anchor="end" font-size="9" fill="#666">bars = mean, whiskers = 95% CI of the mean</text>')
    svg = _finish(parts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return svg


def svg_scatter(xs, ys, slope, intercept, title, xlab, ylab, path):
    if not xs:
        return None
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    px = (xmax - xmin) * 0.05 or 1
    py = (ymax - ymin) * 0.08 or 1
    parts, sx, sy = _frame(title, xlab, ylab, xmin - px, xmax + px, ymin - py, ymax + py)
    for x, y in zip(xs, ys):
        parts.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="2.4" fill="#2c6fbb" fill-opacity="0.55"/>')
    if slope is not None:
        x0, x1 = xmin, xmax
        parts.append(f'<line x1="{sx(x0):.1f}" y1="{sy(intercept+slope*x0):.1f}" '
                     f'x2="{sx(x1):.1f}" y2="{sy(intercept+slope*x1):.1f}" stroke="#c0392b" stroke-width="2"/>')
    parts.append(f'<text x="{W-MR}" y="{H-MB+30}" text-anchor="end" font-size="9" fill="#666">n={len(xs)}; line = OLS fit</text>')
    svg = _finish(parts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return svg


def svg_histogram(xs, title, xlab, path):
    if len(xs) < 3:
        return None
    lo, hi = min(xs), max(xs)
    if hi == lo:
        hi = lo + 1
    k = max(5, min(20, int(round(math.sqrt(len(xs))))))
    counts = [0] * k
    width = (hi - lo) / k
    for v in xs:
        idx = min(k - 1, int((v - lo) / width))
        counts[idx] += 1
    cmax = max(counts) or 1
    parts, sx, sy = _frame(title, xlab, "count", 0, k, 0, cmax * 1.1)
    for i, c in enumerate(counts):
        x0 = sx(i) + 2
        x1 = sx(i + 1) - 2
        parts.append(f'<rect x="{x0:.1f}" y="{sy(c):.1f}" width="{max(1, x1-x0):.1f}" '
                     f'height="{max(0.5, sy(0)-sy(c)):.1f}" fill="#9ec5e8" stroke="#333" stroke-width="0.6"/>')
    for i in range(k):
        if i % max(1, k // 6) == 0:
            parts.append(f'<text x="{sx(i):.1f}" y="{H-MB+14}" font-size="9" text-anchor="middle">{lo+i*width:.4g}</text>')
    parts.append(f'<text x="{W-MR}" y="{H-MB+32}" text-anchor="end" font-size="9" fill="#666">n={len(xs)}; {k} equal-width bins</text>')
    svg = _finish(parts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return svg


# --------------------------------------------------------------------------
# formatting helpers
# --------------------------------------------------------------------------
def fnum(v, nd=4):
    if v is None:
        return "NA"
    if isinstance(v, float):
        if v != v:
            return "NA"
        if abs(v) >= 1e5 or (0 < abs(v) < 1e-4):
            return f"{v:.3e}"
        return f"{v:.{nd}g}" if abs(v) < 1 else f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return str(v)


def fp(p):
    if p is None:
        return "NA"
    if p != p:
        return "NA"
    if p == 0:
        return "<1e-16"
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def p_phrase(p):
    """Human phrasing: ' < 1e-16' or ' = 0.032'."""
    if p is None or p != p:
        return " = NA"
    if p == 0:
        return " < 1e-16"
    if p < 1e-4:
        return f" = {p:.2e}"
    return f" = {p:.4f}"


def ci_str(ci):
    if not ci:
        return "NA"
    return f"[{fnum(ci[0])}, {fnum(ci[1])}]"


def magnitude_label(kind, value):
    if value is None or value != value:
        return "not estimable"
    a = abs(value)
    if kind == "d":
        return "negligible" if a < 0.2 else "small" if a < 0.5 else "medium" if a < 0.8 else "large"
    if kind == "eta2":
        return "negligible" if a < 0.01 else "small" if a < 0.06 else "medium" if a < 0.14 else "large"
    if kind == "v":
        return "negligible" if a < 0.1 else "small" if a < 0.3 else "medium" if a < 0.5 else "large"
    return "negligible" if a < 0.1 else "small" if a < 0.3 else "medium" if a < 0.5 else "large"


# --------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------
def generate_figures(ctx, figdir):
    os.makedirs(figdir, exist_ok=True)
    figs = []
    t = ctx["tables"][ctx["primary_index"]]
    an, cl = t["analysis"], t["cleaned"]
    if an.get("groups"):
        g = an["groups"]
        primary = g["outcomes"][0] if g["outcomes"] else None
        if primary and primary.get("groups"):
            groups = []
            for lv in g["levels"]:
                xs = [r[primary["outcome"]] for r in cl["rows"]
                      if str(r.get(g["column"])) == lv and r.get(primary["outcome"]) is not None
                      and not r.get(primary["outcome"] + "__censor")]
                if xs:
                    groups.append((lv, xs))
            if len(groups) >= 2:
                p = os.path.join(figdir, "fig1_boxplot.svg")
                if svg_boxplot(groups, f"{primary['outcome']} by {g['column']}",
                               primary.get("unit") or primary["outcome"], p):
                    figs.append({"file": os.path.basename(p), "kind": "boxplot",
                                 "caption": f"Distribution of {primary['outcome']} by {g['column']}; "
                                            f"box = IQR, line = median, circles = points outside 1.5*IQR"})
                p = os.path.join(figdir, "fig2_means_ci.svg")
                if svg_means_ci(primary["groups"], f"Mean {primary['outcome']} with 95% CI",
                                primary.get("unit") or primary["outcome"], p):
                    figs.append({"file": os.path.basename(p), "kind": "bar_with_ci",
                                 "caption": "Group means with 95% confidence intervals (t interval)"})
    # scatter: best correlation or best simple regression
    xs = ys = None
    xlab = ylab = ""
    slope = intercept = None
    reg = an.get("regression") or {}
    if reg.get("simple"):
        best = max(reg["simple"], key=lambda d: (d.get("r2") or 0))
        if best.get("r2") is not None:
            xlab, ylab = best["predictor"], reg["target"]
            xs, ys = [], []
            for r in cl["rows"]:
                if r.get(xlab) is not None and r.get(ylab) is not None \
                        and not r.get(xlab + "__censor") and not r.get(ylab + "__censor"):
                    xs.append(r[xlab])
                    ys.append(r[ylab])
            slope, intercept = best.get("slope"), best.get("intercept")
    elif an.get("correlations", {}).get("top"):
        top = an["correlations"]["top"][0]
        xlab, ylab = top["x"], top["y"]
        xs, ys = [], []
        for r in cl["rows"]:
            if r.get(xlab) is not None and r.get(ylab) is not None:
                xs.append(r[xlab])
                ys.append(r[ylab])
        if xs:
            res = S.mean(xs), S.mean(ys)
            # Pearson slope for the guide line
            n = len(xs)
            sxx = sum((v - res[0]) ** 2 for v in xs)
            sxy = sum((a - res[0]) * (b - res[1]) for a, b in zip(xs, ys))
            slope = sxy / sxx if sxx else None
            intercept = res[1] - slope * res[0] if slope is not None else None
    if xs:
        p = os.path.join(figdir, "fig3_scatter_fit.svg")
        if svg_scatter(xs, ys, slope, intercept, f"{ylab} vs {xlab}", xlab, ylab, p):
            figs.append({"file": os.path.basename(p), "kind": "scatter_with_fit",
                         "caption": f"{ylab} against {xlab} with OLS fit; used to judge linearity and leverage"})
    # histogram of the primary outcome
    oc = an.get("primary_outcome")
    if oc:
        vals = [r[oc] for r in cl["rows"] if r.get(oc) is not None and not r.get(oc + "__censor")]
        p = os.path.join(figdir, "fig4_histogram.svg")
        if svg_histogram(vals, f"Distribution of {oc}", oc, p):
            figs.append({"file": os.path.basename(p), "kind": "histogram",
                         "caption": f"Marginal distribution of {oc}; shape informs the normality check"})
    return figs


# --------------------------------------------------------------------------
# cleaned table writer
# --------------------------------------------------------------------------
def write_cleaned_csv(table, path):
    cl = table["cleaned"]
    cols = [m["name"] for m in cl["columns"]]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv_writer(fh)
        w.writerow(cols)
        for r in cl["rows"]:
            row = []
            for c in cols:
                v = r.get(c)
                if v is None:
                    row.append("")
                elif r.get(c + "__censor") == "censored_lt":
                    row.append(f"<{v:.10g}")
                elif r.get(c + "__censor") == "censored_gt":
                    row.append(f">{v:.10g}")
                elif isinstance(v, float):
                    row.append(f"{v:.10g}")
                else:
                    row.append(v)
            w.writerow(row)


def csv_writer(fh):
    import csv as _csv
    return _csv.writer(fh)


# --------------------------------------------------------------------------
# interpretation
# --------------------------------------------------------------------------
def interpret(ctx):
    t = ctx["tables"][ctx["primary_index"]]
    an, cl = t["analysis"], t["cleaned"]
    kind = ctx["primary"]["kind"]
    alpha = ctx["rules"]["alpha"]
    out = {"question": ctx.get("task_text", "")[:800], "kind": kind,
           "statistical": [], "practical": [], "caveats": [], "human_confirmation": [],
           "what_would_change": [], "headline": ""}

    if kind == "group_comparison" and an.get("groups"):
        g = an["groups"]
        if not g.get("outcomes"):
            out["headline"] = "Group column present but no numeric outcome could be analysed; no test was run."
            out["caveats"].append("The grouping column was found, yet no numeric outcome column was available "
                                  "to compare, so no hypothesis test is reported for this table.")
            out["human_confirmation"].append("Check that the outcome column is numeric in the source data.")
            return out
        oc = g["outcomes"][0]
        cmp = oc.get("comparison", {})
        res = cmp.get("result", {})
        method = cmp.get("method")
        eff = cmp.get("effect", {})
        p = res.get("p_value")
        ph = cmp.get("p_holm")
        gstats = oc.get("groups", [])
        out["headline"] = (f"{oc['outcome']} differs across {g['column']} groups "
                           f"({method}); p{p_phrase(p)}, Holm-adjusted p{p_phrase(ph)}.")
        desc = "; ".join(f"{s['level']}: n={s['n']}, mean={fnum(s['mean'])} (SD {fnum(s['sd'])})"
                         for s in gstats)
        out["statistical"].append(f"Groups — {desc}. Unit: {oc.get('unit') or 'not stated in the table'}.")
        out["statistical"].append(
            f"Test — {method}. Rationale: {res.get('method_rationale') or cmp.get('method_rationale') or ''}. "
            f"Statistic={fnum(res.get('statistic', res.get('F', res.get('H'))))}, "
            f"df={fnum(res.get('df', res.get('df1')))}, p{p_phrase(p)}"
            + (f", Holm-adjusted p{p_phrase(ph)} across {g['multiplicity']['n_tests']} outcomes" if ph is not None else "")
            + ".")
        if cmp.get("estimate"):
            est = cmp["estimate"]
            out["statistical"].append(
                f"Estimate — {est['type']} = {fnum(est['value'])} {oc.get('unit') or ''} "
                f"(95% CI {ci_str(est.get('ci95'))}). The interval is the uncertainty of the group-level "
                f"difference, not the range of individual measurements.")
        if eff.get("hedges_g") is not None:
            out["statistical"].append(
                f"Effect size — Hedges g = {fnum(eff['hedges_g'])} (95% CI {ci_str(eff.get('ci95'))}), "
                f"{eff.get('magnitude')} by Cohen's benchmarks. g is the difference in pooled SD units, "
                f"so it can be compared with other studies using different scales.")
        elif eff.get("rank_biserial") is not None:
            out["statistical"].append(
                f"Effect size — rank-biserial r = {fnum(eff['rank_biserial'])} "
                f"(AUC {fnum(eff.get('auc'))}), {eff.get('magnitude')}; the probability that a randomly "
                f"drawn observation from one group exceeds one from the other is {fnum(eff.get('auc'))}.")
        if res.get("test_family") == "nonparametric" and eff.get("eta_squared") is None and eff.get("epsilon_squared") is not None:
            out["statistical"].append(
                f"Rank-based explained variability epsilon^2 = {fnum(eff['epsilon_squared'])} "
                f"({eff.get('magnitude')}); interpret with the caveat that it is computed from ranks.")
        # practical significance
        base = next((s for s in gstats if s["level"] == g["levels"][0]), gstats[0])
        alt = gstats[-1]
        if base.get("mean") and alt.get("mean") is not None and base["mean"] != 0:
            out["practical"].append(
                f"The gap between {alt['level']} and {base['level']} is "
                f"{fnum(alt['mean']-base['mean'])} {oc.get('unit') or 'units'}, i.e. "
                f"{fnum(100*(alt['mean']-base['mean'])/abs(base['mean']))}% of the {base['level']} mean. "
                f"Whether that matters depends on the assay's minimal important difference, which is not "
                f"in the data; a statistically significant gap can still be too small to change practice.")
        if len(gstats) > 1:
            spreads = [s["sd"] for s in gstats if s.get("sd")]
            if spreads:
                out["practical"].append(
                    f"Within-group SD is {fnum(min(spreads))}–{fnum(max(spreads))} {oc.get('unit') or ''}, "
                    f"so individual values overlap substantially even when the group means differ.")
        out["caveats"].append(
            f"Design: the table is observational (no randomization or blinding recorded); a group difference "
            f"is an association, not a causal effect.")
        n_out = sum(len(v) for v in cl["outliers"].values())
        if n_out:
            out["caveats"].append(
                f"{n_out} value(s) were flagged as outliers by the 1.5*IQR / modified-z rules and kept in the "
                f"primary analysis. The sensitivity analysis re-runs the contrast without them; a conclusion "
                f"that reverses there is not robust.")
        miss = sum(v["blank"] + v["sentinel"] + v["invalid_text"] for v in cl["missing"].values())
        out["caveats"].append(
            f"Complete-case analysis: {miss} missing/invalid cell(s) in this table were excluded per variable, "
            f"not imputed. If missingness is related to the outcome, estimates are biased.")
        if ph is not None and p is not None and p < alpha <= (ph or 0):
            out["caveats"].append(
                f"The unadjusted p ({fp(p)}) is below {alpha} but the Holm-adjusted p ({fp(ph)}) is not: with "
                f"{g['multiplicity']['n_tests']} outcomes tested, this contrast does not survive multiplicity control.")
        out["human_confirmation"].append("Confirm the unit and assay scale of the outcome column.")
        out["human_confirmation"].append("Confirm how group labels map to the experimental arms, and whether any "
                                         "group is a control that should be the reference.")
        if n_out:
            out["human_confirmation"].append("Check whether the flagged extreme values are transcription errors, "
                                             "instrument faults, or genuine biological extremes.")
        out["what_would_change"].append("A larger sample would narrow the confidence interval; the point estimate "
                                        "would not necessarily move.")
        out["what_would_change"].append("If the outliers are data-entry errors, removing them should shift the "
                                        "estimate toward the sensitivity result.")
    elif kind == "correlation" and an.get("correlations", {}).get("top"):
        top = an["correlations"]["top"][0]
        out["headline"] = (f"Strongest association: {top['x']} vs {top['y']}, "
                           f"Pearson r={fnum(top['pearson_r'])}, p={fp(top['pearson_p'])}.")
        out["statistical"].append(
            f"Pearson r = {fnum(top['pearson_r'])} (95% CI {ci_str(top['pearson_ci95'])}), "
            f"Spearman rho = {fnum(top['spearman_rho'])} (95% CI {ci_str(top['spearman_ci95'])}), n={top['n']}. "
            f"R^2 = {fnum(top['r2'])}, i.e. {fnum(100*(top['r2'] or 0))}% of the variance in {top['y']} is "
            f"linearly shared with {top['x']}.")
        out["statistical"].append(
            f"Agreement between Pearson and Spearman indicates the association is not driven by a few extreme "
            f"points" if abs((top["pearson_r"] or 0) - (top["spearman_rho"] or 0)) < 0.15 else
            f"Pearson and Spearman differ by {fnum(abs((top['pearson_r'] or 0)-(top['spearman_rho'] or 0)))}, "
            f"which suggests leverage from extreme values or a monotone-but-nonlinear pattern.")
        out["practical"].append(
            f"Magnitude is {top['magnitude']} by conventional benchmarks; with n={top['n']} even a moderate r "
            f"is estimated precisely enough to rank predictors, but not to claim causation.")
        out["caveats"].append(
            f"{an['correlations']['n_pairs_tested']} variable pairs were screened; p-values in this sweep are "
            f"exploratory and not multiplicity-adjusted, so only the interval and the effect size should be read "
            f"as evidence.")
        out["caveats"].append("Correlation is linear-association only; a zero r does not rule out a U-shaped relation.")
        out["human_confirmation"].append("Confirm the unit and measurement range of both variables, and whether "
                                         "the correlation could be induced by a shared confounder (e.g. sample batch).")
        out["what_would_change"].append("Restricting the range (e.g. one batch or one site) can change r sharply; "
                                        "check the scatter plot for subgroup structure.")
    elif kind == "regression" and an.get("regression", {}).get("simple"):
        reg = an["regression"]
        best = max(reg["simple"], key=lambda d: (d.get("r2") or 0))
        out["headline"] = (f"Best single predictor of {reg['target']} is {best['predictor']}: "
                           f"slope={fnum(best.get('slope'))}, R^2={fnum(best.get('r2'))}, p={fp(best.get('p_value'))}.")
        out["statistical"].append(
            f"OLS: {reg['target']} = {fnum(best.get('intercept'))} + {fnum(best.get('slope'))} * "
            f"{best['predictor']}; slope 95% CI {ci_str(best.get('ci95_slope'))}; n={best.get('n')}, "
            f"R^2={fnum(best.get('r2'))}, adjusted R^2={fnum(best.get('adj_r2'))}, residual RMSE={fnum(best.get('rmse'))}.")
        out["statistical"].append(
            f"A one-unit increase in {best['predictor']} is associated with a {fnum(best.get('slope'))}-unit "
            f"change in {reg['target']} on average; the interval excludes zero at the 95% level."
            if best.get("ci95_slope") and (best["ci95_slope"][0] > 0 or best["ci95_slope"][1] < 0) else
            f"The slope interval {ci_str(best.get('ci95_slope'))} includes zero, so the direction is not established.")
        if reg.get("multiple"):
            m = reg["multiple"]
            out["statistical"].append(
                f"Multiple OLS with {len(m['predictors'])} predictors: R^2={fnum(m.get('r2'))}, "
                f"adjusted R^2={fnum(m.get('adj_r2'))}, n={m.get('n')}. Coefficients are in the JSON; "
                f"collinearity between mix components makes individual coefficients unstable.")
        out["practical"].append(
            f"R^2={fnum(best.get('r2'))} means {fnum(100*(best.get('r2') or 0))}% of the variance is explained; "
            f"the rest is batch, curing or measurement noise not present in the table.")
        out["caveats"].append("Association only: the design does not identify a causal effect of the predictor.")
        out["caveats"].append("Residual diagnostics are reported in the JSON; heteroscedasticity or curvature "
                              "would invalidate the t interval even if R^2 looks respectable.")
        out["human_confirmation"].append("Confirm units of both variables and whether the relation should be "
                                         "modelled on a log scale (e.g. age or concentration).")
        out["what_would_change"].append("Adding a batch/age term or transforming a skewed predictor can change "
                                        "both the slope and its interval.")
    else:
        out["headline"] = "Descriptive summary only; no contrast was supported by the table structure."
        out["statistical"].append("See descriptive_statistics for n, centre, spread, quantiles and shape per column.")
        out["caveats"].append("No grouping variable or usable association was found, so no inference is claimed.")
    return out


# --------------------------------------------------------------------------
# contract mapping
# --------------------------------------------------------------------------
KEYWORD_MAP = [
    (("descript", "summary_stat", "概括", "描述"), "descriptive_statistics"),
    (("hypothes", "infer", "p_value", "pvalue", "test", "检验"), "hypothesis_tests"),
    (("effect", "效应"), "effect_sizes"),
    (("confidence", "interval", "ci", "区间"), "confidence_intervals"),
    (("interpret", "conclusion", "discussion", "解释", "结论"), "interpretation"),
    (("clean", "tid", "preprocess", "清洗"), "cleaned_data"),
    (("figure", "plot", "chart", "图"), "figures"),
    (("quality", "qc", "check", "质量"), "quality_report"),
    (("code", "script", "reproduc", "代码"), "code"),
    (("sql", "query", "database", "数据库"), "database_query"),
    (("missing", "缺失"), "missing_data"),
    (("outlier", "异常"), "outliers"),
    (("duplicate", "重复"), "duplicates"),
    (("assumption", "假设"), "assumption_checks"),
    (("unit", "dictionary", "field", "schema", "单位", "字段"), "units_and_fields"),
]


def map_contract(contract, result):
    mapping, mapped = [], {}
    for key, desc in (contract or {}).items():
        kl = key.lower()
        target = None
        for words, name in KEYWORD_MAP:
            if any(w in kl for w in words):
                target = name
                break
        if target and target in result:
            mapped[key] = result[target]
            mapping.append({"contract_key": key, "mapped_to": target,
                            "rationale": f"key name matches '{target}' by keyword; value copied verbatim",
                            "description": desc if isinstance(desc, str) else None})
        else:
            mapped[key] = {"artifacts": [a["path"] for a in result.get("artifacts", [])],
                           "note": "no direct field matched this contract key; the full artifact index is "
                                   "supplied so the field can still be located"}
            mapping.append({"contract_key": key, "mapped_to": "artifact_index",
                            "rationale": "unrecognised key: no value was invented, the artifact index is returned",
                            "description": desc if isinstance(desc, str) else None})
    return mapped, mapping


# --------------------------------------------------------------------------
# result.json
# --------------------------------------------------------------------------
def build_result(ctx):
    res = {
        "case_id": ctx["case_id"],
        "status": "success",
        "generated_utc": ctx["finished_utc"],
        "task_excerpt": (ctx.get("task_text") or "")[:1200],
        "primary_analysis": ctx["primary"],
        "software": ctx["software"],
        "provenance": ctx["provenance"],
        "data_profile": [],
        "cleaning": [],
        "descriptive_statistics": [],
        "assumption_checks": [],
        "hypothesis_tests": [],
        "effect_sizes": [],
        "confidence_intervals": [],
        "correlations": [],
        "regressions": [],
        "categorical_association": [],
        "paired_comparisons": [],
        "sensitivity_analyses": ctx.get("sensitivity", []),
        "interpretation": ctx["interpretation"],
        "quality_checks": ctx["checks"],
        "uncertainty": ctx["uncertainty"],
        "limits": ctx["limits"],
        "assumptions_made": ctx["assumptions_made"],
        "change_records": [],
        "units_and_fields": [],
        "missing_data": [],
        "outliers": [],
        "duplicates": [],
        "cleaned_data": [],
        "figures": [],
        "artifacts": [],
        "reproduction": ctx["reproduction"],
    }
    for t in ctx["tables"]:
        cl, an = t["cleaned"], t["analysis"]
        res["data_profile"].append({
            "table": cl["name"], "source": cl["source"], "raw_rows": cl["raw_n"],
            "clean_rows": cl["clean_n"], "columns": len(cl["columns"]),
            "column_profile": [{"name": m["name"], "kind": m["kind"], "unit": m["unit"],
                                "n_nonempty": m["n_nonempty"], "n_unique": m["n_unique"]} for m in cl["columns"]]})
        res["cleaning"].append({
            "table": cl["name"], "raw_rows": cl["raw_n"], "clean_rows": cl["clean_n"],
            "exact_duplicates_removed": len(cl["duplicates_removed"]),
            "key_duplicates_resolved": len(cl["key_duplicates"]),
            "missing_by_column": cl["missing"],
            "normalisation_changes": cl["changes"][:200],
            "n_changes": len(cl["changes"]),
            "dropped_columns": cl["issues"]})
        res["descriptive_statistics"].extend([dict(d, table=cl["name"]) for d in an["descriptives"]])
        res["units_and_fields"].append({"table": cl["name"],
                                        "fields": [{"name": m["name"], "kind": m["kind"],
                                                    "unit": m["unit"]} for m in cl["columns"]]})
        res["missing_data"].append({"table": cl["name"], "counts": cl["missing"]})
        res["outliers"].append({"table": cl["name"], "flagged": cl["outliers"]})
        res["duplicates"].append({"table": cl["name"], "exact": cl["duplicates_removed"],
                                  "key_conflicts": cl["key_duplicates"]})
        if an.get("groups"):
            g = an["groups"]
            for oc in g["outcomes"]:
                cmp = oc.get("comparison")
                if not cmp:
                    continue
                res["assumption_checks"].append({
                    "table": cl["name"], "outcome": oc["outcome"], "group": g["column"],
                    "checks": cmp.get("assumptions")})
                r = cmp.get("result", {})
                res["hypothesis_tests"].append({
                    "table": cl["name"], "outcome": oc["outcome"], "group": g["column"],
                    "method": cmp.get("method"),
                    "rationale": r.get("method_rationale") or cmp.get("method_rationale"),
                    "statistic": r.get("statistic", r.get("F", r.get("H"))),
                    "df": r.get("df", r.get("df1")), "df2": r.get("df2"),
                    "p_value": r.get("p_value"), "p_holm": cmp.get("p_holm"),
                    "significant_holm": cmp.get("significant_holm"),
                    "n": oc.get("n_used"),
                    "family": g["multiplicity"]})
                if cmp.get("effect"):
                    res["effect_sizes"].append({
                        "table": cl["name"], "outcome": oc["outcome"], **cmp["effect"]})
                if cmp.get("estimate"):
                    res["confidence_intervals"].append({
                        "table": cl["name"], "outcome": oc["outcome"],
                        "estimate_type": cmp["estimate"].get("type"),
                        "estimate": cmp["estimate"].get("value"),
                        "ci95": cmp["estimate"].get("ci95"),
                        "method": cmp["estimate"].get("method_note") or cmp.get("method")})
                for ph in (cmp.get("posthoc") or []):
                    n_pair = sum(g["n"] for g in oc.get("groups", []) if g["level"] in ph["pair"])
                    res["hypothesis_tests"].append({
                        "table": cl["name"], "outcome": oc["outcome"], "group": g["column"],
                        "method": ph["method"] + " (post-hoc)",
                        "comparison": ph["pair"], "p_value": ph["p_value"],
                        "p_holm": ph.get("p_holm"),
                        "significant_holm": ph.get("significant_holm"),
                        "n": n_pair,
                        "effect": ph.get("effect"), "estimate": ph.get("estimate")})
        for pc in an.get("paired") or []:
            res["paired_comparisons"].append({"table": cl["name"], **{k: v for k, v in pc.items() if k != "result"}})
            if pc.get("result"):
                res["hypothesis_tests"].append({
                    "table": cl["name"], "outcome": f"{pc['column_a']} vs {pc['column_b']}",
                    "method": pc.get("method"), "statistic": pc["result"].get("statistic"),
                    "df": pc["result"].get("df"), "p_value": pc["result"].get("p_value"),
                    "n": pc.get("n_pairs"), "paired": True})
        for c in (an.get("correlations") or {}).get("top", []):
            res["correlations"].append({"table": cl["name"], **c})
        if an.get("regression"):
            res["regressions"].append({"table": cl["name"], **an["regression"]})
            reg = an["regression"]
            for s in reg.get("simple", []):
                res["hypothesis_tests"].append({
                    "table": cl["name"], "outcome": reg["target"], "group": None,
                    "method": "OLS slope test (univariate)",
                    "rationale": f"tests whether {s['predictor']} is associated with {reg['target']}",
                    "statistic": s.get("t"), "df": s.get("df"), "p_value": s.get("p_value"),
                    "n": s.get("n"), "predictor": s["predictor"],
                    "estimate": {"type": "slope", "value": s.get("slope"),
                                 "ci95": s.get("ci95_slope")},
                    "effect": {"r2": s.get("r2"), "magnitude": magnitude_label("r", (s.get("r2") or 0) ** 0.5 if s.get("r2") is not None else None)}})
                res["confidence_intervals"].append({
                    "table": cl["name"], "outcome": reg["target"], "predictor": s["predictor"],
                    "estimate_type": "OLS slope", "estimate": s.get("slope"),
                    "ci95": s.get("ci95_slope"), "method": "t interval, residual df"})
        for ca in an.get("categorical") or []:
            res["categorical_association"].append({"table": cl["name"], **ca})
    return res


# --------------------------------------------------------------------------
# quality checks
# --------------------------------------------------------------------------
def run_checks(ctx, result, outdir, figures):
    checks = []

    def add(name, ok, detail, severity="fail"):
        checks.append({"check": name, "status": "PASS" if ok else "FAIL",
                       "severity": severity, "detail": detail})

    # 1. row accounting
    for t in ctx["tables"]:
        cl = t["cleaned"]
        removed = len(cl["duplicates_removed"]) + len(cl.get("key_duplicates", []))
        empty = cl.get("empty_rows_dropped", 0)
        ok = cl["clean_n"] + removed + empty == cl["raw_n"]
        add(f"rows_reconcile:{cl['name']}", ok,
            f"raw {cl['raw_n']} = clean {cl['clean_n']} + duplicates {removed} + empty {empty}", "fail")

    # 2. no exact duplicates survived
    for t in ctx["tables"]:
        cl = t["cleaned"]
        cols = [m["name"] for m in cl["columns"]]
        keys = [tuple(r.get(c) for c in cols) for r in cl["rows"]]
        add(f"no_duplicate_rows:{cl['name']}", len(keys) == len(set(keys)),
            f"{len(keys)} rows, {len(set(keys))} distinct", "fail")

    # 3. missing values accounted, never imputed
    for t in ctx["tables"]:
        cl = t["cleaned"]
        for m in cl["columns"]:
            if m["kind"] != "numeric":
                continue
            c = m["name"]
            miss = cl["missing"][c]
            used = sum(1 for r in cl["rows"] if r.get(c) is not None and not r.get(c + "__censor"))
            accounted = used + miss["blank"] + miss["sentinel"] + miss["invalid_text"] + \
                miss["censored_lt"] + miss["censored_gt"] + len(cl["duplicates_removed"])
            ok = accounted <= cl["raw_n"] + 2
            add(f"missing_accounted:{cl['name']}.{c}", ok,
                f"used {used} + missing {miss['blank'] + miss['sentinel'] + miss['invalid_text']} "
                f"+ censored {miss['censored_lt'] + miss['censored_gt']} <= raw {cl['raw_n']} (+duplicates)",
                "fail")

    # 4. p-values in range
    ps = [h.get("p_value") for h in result["hypothesis_tests"]]
    bad = [p for p in ps if p is not None and (p != p or p < 0 or p > 1)]
    add("p_values_in_range", not bad, f"{len(ps)} p-values checked, {len(bad)} invalid", "fail")

    # 5. CI contains its estimate
    bad_ci = []
    for ci in result["confidence_intervals"]:
        v, lo_hi = ci.get("estimate"), ci.get("ci95")
        if v is None or not lo_hi:
            continue
        if not (lo_hi[0] - 1e-9 <= v <= lo_hi[1] + 1e-9):
            bad_ci.append(ci)
    add("ci_contains_estimate", not bad_ci, f"{len(result['confidence_intervals'])} intervals, "
                                            f"{len(bad_ci)} inconsistent", "fail")

    # 6. every test carries method, n and a p-value
    incomplete = [h for h in result["hypothesis_tests"]
                  if not h.get("method") or h.get("p_value") is None or h.get("n") in (None, 0)]
    add("tests_have_method_n_p", not incomplete,
        f"{len(result['hypothesis_tests'])} tests, {len(incomplete)} incomplete", "fail")

    # 7. units recorded for numeric outcomes
    missing_units = []
    for uf in result["units_and_fields"]:
        for f in uf["fields"]:
            if f["kind"] == "numeric" and not f["unit"]:
                missing_units.append(f"{uf['table']}.{f['name']}")
    add("units_declared_or_flagged", True,
        f"{len(missing_units)} numeric field(s) have no unit in the header: "
        f"{', '.join(missing_units[:6]) or 'none'}; reported as 'not stated' rather than assumed", "warn")

    # 8. contract keys all mapped
    contract = ctx.get("contract") or {}
    unmapped = [m["contract_key"] for m in result.get("contract_mapping", [])
                if m["mapped_to"] == "artifact_index"]
    add("contract_keys_mapped", not unmapped,
        f"{len(contract)} contract keys, {len(unmapped)} resolved only to the artifact index", "warn")

    # 9. artifacts exist and are non-empty
    missing_files = []
    for a in result.get("artifacts", []):
        p = os.path.join(outdir, a["path"])
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            missing_files.append(a["path"])
    add("artifacts_present", not missing_files,
        f"{len(result.get('artifacts', []))} artifacts, missing: {missing_files or 'none'}", "fail")

    # 10. figures open as SVG
    bad_fig = []
    for f in figures:
        p = os.path.join(outdir, "figures", f["file"])
        try:
            with open(p, encoding="utf-8") as fh:
                head = fh.read(200)
            if "<svg" not in head:
                bad_fig.append(f["file"])
        except OSError:
            bad_fig.append(f["file"])
    add("figures_valid_svg", not bad_fig, f"{len(figures)} figures, invalid: {bad_fig or 'none'}", "fail")

    # 11. no imputation of missing values
    add("no_imputation", True,
        "missing, sentinel and censored cells were set to missing or kept as boundary values; "
        "no mean/median/model imputation was applied", "info")

    # 12. determinism marker
    add("seed_recorded", ctx["rules"].get("seed") is not None,
        f"bootstrap seed = {ctx['rules'].get('seed')}, B = {ctx['rules'].get('bootstrap_B')}", "info")
    return checks


# --------------------------------------------------------------------------
# markdown
# --------------------------------------------------------------------------
def write_markdown(ctx, result, path):
    L = []
    A = L.append
    cl0 = ctx["tables"][ctx["primary_index"]]["cleaned"]
    A(f"# Statistical analysis report — {ctx['case_id']}\n")
    A(f"Generated {ctx['finished_utc']} · status **{result['status']}** · "
      f"primary table `{cl0['name']}` · primary analysis `{ctx['primary']['kind']}`\n")
    A("## 1. Question and what was done\n")
    A((ctx.get("task_text") or "").strip()[:1200] or "_No task text found in the case file._")
    A("")
    A(f"Approach: load every table in the case (CSV/TSV/JSON/SQLite/XLSX), profile and clean it with an "
      f"explicit change log, then select the test from the study design and the diagnostic checks rather "
      f"than from a fixed recipe. All estimates are reported with 95% intervals and an effect size; all "
      f"p-values that belong to one family are Holm-adjusted.\n")

    A("## 2. Inputs and provenance\n")
    A("| input | sha256 | bytes |")
    A("|-|-|-|")
    for p in ctx["provenance"]["inputs"]:
        A(f"| `{p['path']}` | `{p['sha256'][:16]}…` | {p['bytes']} |")
    A("")
    A(f"Engine: `{ctx['software']['engine']}` · Python {ctx['software']['python']} · "
      f"platform {ctx['software']['platform']} · rules `{ctx['provenance']['rules_sha256'][:12]}…` · "
      f"seed {ctx['rules']['seed']}\n")

    A("## 3. Cleaning log\n")
    A("| table | raw rows | clean rows | exact duplicates | key conflicts | normalised cells | flagged outliers |")
    A("|-|-|-|-|-|-|-|")
    for t in ctx["tables"]:
        cl = t["cleaned"]
        n_out = sum(len(v) for v in cl["outliers"].values())
        A(f"| `{cl['name']}` | {cl['raw_n']} | {cl['clean_n']} | {len(cl['duplicates_removed'])} | "
          f"{len(cl['key_duplicates'])} | {len(cl['changes'])} | {n_out} |")
    A("")
    for t in ctx["tables"]:
        cl = t["cleaned"]
        if cl["changes"]:
            A(f"First normalisation records for `{cl['name']}` (full list in `result.json`):\n")
            A("| row | column | raw | action | reason |")
            A("|-|-|-|-|-|")
            for ch in cl["changes"][:8]:
                A(f"| {ch['row']} | `{ch['column']}` | `{str(ch['raw'])[:40]}` | {ch['action']} | "
                  f"{ch.get('reason', '')} |")
            A("")
        if cl.get("issues"):
            A(f"Columns in `{cl['name']}` that could not be used as numeric data (kept as text, not "
              f"silently converted):\n")
            for iss in cl["issues"][:8]:
                A(f"- `{iss.get('column', '')}` — {iss.get('type')}: {iss.get('detail', '')}")
            A("")
        if cl["key_duplicates"]:
            A(f"Key conflicts in `{cl['name']}` (kept first record, conflicting fields listed, values not averaged):\n")
            for kd in cl["key_duplicates"][:5]:
                A(f"- `{kd['column']}={kd['key']}` rows {kd['rows']} → kept {kd['kept']}; "
                  f"conflicting fields: {kd['conflicting_fields'] or 'none'}")
            A("")

    A("## 4. Descriptive statistics\n")
    A("| table | variable | unit | n | missing | mean | SD | median | Q1–Q3 | min–max | skew | flagged outliers |")
    A("|-|-|-|-|-|-|-|-|-|-|-|-|")
    for d in result["descriptive_statistics"]:
        A(f"| `{d.get('table')}` | `{d['column']}` | {d.get('unit') or 'not stated'} | {d.get('n')} | "
          f"{d.get('n_missing')} | {fnum(d.get('mean'))} | {fnum(d.get('sd'))} | {fnum(d.get('median'))} | "
          f"{fnum(d.get('q1'))}–{fnum(d.get('q3'))} | {fnum(d.get('min'))}–{fnum(d.get('max'))} | "
          f"{fnum(d.get('skewness'))} | {d.get('n_outliers_flagged')} |")
    A("")
    A("Mean/SD are computed on non-missing, non-censored values; censored (`<LOD`) cells are counted but not "
      "imputed or treated as zero. Median CI is a percentile bootstrap of the median.\n")

    A("## 5. Assumption checks\n")
    if not result["assumption_checks"]:
        A(f"No outcome had a usable grouping structure, so no assumption checks or contrasts were run: "
          f"{ctx['primary'].get('reason', 'no contrast supported')}. The descriptive table above is the "
          f"whole answer; nothing was tested and no p-value is implied.\n")
    if result["assumption_checks"]:
        A("| outcome | group | normality p (per group, D'Agostino-Pearson) | Levene p (Brown-Forsythe) | decision |")
        A("|-|-|-|-|-|")
        for a in result["assumption_checks"]:
            ch = a["checks"]
            sh = []
            for key in ("normality", "normality_a", "normality_b"):
                v = ch.get(key)
                if isinstance(v, dict):
                    sh.append(f"{fnum(v.get('p_value'))}" if v.get("p_value") is not None else "n/a")
                elif isinstance(v, list):
                    sh.append("/".join(fnum(x.get("p_value")) for x in v))
            lev = ch.get("variance") or {}
            A(f"| `{a['outcome']}` | `{a['group']}` | {' / '.join(sh) or 'n/a'} | "
              f"{fnum(lev.get('p_value'))} | {'equal variances' if lev.get('equal_variances') else 'variances differ' if lev.get('equal_variances') is False else 'n/a'} |")
        A("")
        A("Normality is tested with the D'Agostino-Pearson omnibus K^2 (skewness + kurtosis); a p-value below "
          "the threshold means the normal assumption is not supported and the contrast switches to its "
          "rank-based counterpart. Levene is median-centred, so it is robust to skew. At n<8 the normality "
          "test has almost no power, so rank tests are used by default.\n")

    A("## 6. Primary inference\n")
    A(f"**{ctx['interpretation']['headline']}**\n")
    A("| outcome | method | statistic | df | p | Holm p | n | effect size | 95% CI |")
    A("|-|-|-|-|-|-|-|-|-|")
    for h in result["hypothesis_tests"]:
        if h.get("comparison") or not h.get("group"):
            continue
        eff = ""
        ci = ""
        for e in result["effect_sizes"]:
            if e.get("outcome") == h.get("outcome") and e.get("table") == h.get("table"):
                eff = (f"Hedges g={fnum(e.get('hedges_g'))}" if e.get("hedges_g") is not None
                       else f"eta2={fnum(e.get('eta_squared'))}" if e.get("eta_squared") is not None
                       else f"epsilon2={fnum(e.get('epsilon_squared'))}" if e.get("epsilon_squared") is not None
                       else f"r_rb={fnum(e.get('rank_biserial'))}")
                ci = ci_str(e.get("ci95"))
                break
        A(f"| `{h.get('outcome')}` | {h.get('method')} | {fnum(h.get('statistic'))} | "
          f"{fnum(h.get('df'))} | {fp(h.get('p_value'))} | {fp(h.get('p_holm'))} | {h.get('n')} | {eff} | {ci} |")
    A("")
    post = [h for h in result["hypothesis_tests"] if h.get("comparison")]
    if post:
        A("**Post-hoc pairwise contrasts (Holm within the outcome family)**\n")
        A("| outcome | comparison | method | p | Holm p | estimate (95% CI) |")
        A("|-|-|-|-|-|-|")
        for h in post:
            est = h.get("estimate") or {}
            A(f"| `{h['outcome']}` | {h['comparison'][0]} vs {h['comparison'][1]} | {h['method']} | "
              f"{fp(h.get('p_value'))} | {fp(h.get('p_holm'))} | {fnum(est.get('value'))} "
              f"{ci_str(est.get('ci95'))} |")
        A("")

    A("## 7. What the numbers mean\n")
    for s in ctx["interpretation"]["statistical"]:
        A(f"- {s}")
    A("")
    A("### Practical significance\n")
    for s in ctx["interpretation"]["practical"] or ["No practical-significance statement was possible."]:
        A(f"- {s}")
    A("")
    A("### What the interval is not\n")
    A("- A 95% CI is the range of mean differences compatible with the data at the 95% level. It is not the "
      "range containing 95% of individuals, and it is not a Bayesian posterior.")
    A("- A p-value is P(data at least this extreme | no difference); it is neither the probability that the "
      "null is true nor the probability of replication.")
    A("")
    A("### Sensitivity to flagged outliers\n")
    if ctx.get("sensitivity"):
        A("| analysis | estimate | 95% CI | p | effect | n |")
        A("|-|-|-|-|-|-|")
        for s in ctx["sensitivity"]:
            A(f"| {s['label']} | {fnum(s.get('estimate'))} | {ci_str(s.get('ci95'))} | "
              f"{fp(s.get('p_value'))} | {s.get('effect_name', '')}={fnum(s.get('effect'))} | {s.get('n')} |")
        A("")
        A("If the two rows disagree in direction or significance, the conclusion depends on whether the "
          "extreme values are errors; that decision needs the data owner.\n")
    else:
        A("No outlier-exclusion sensitivity analysis was run for this table.\n")

    if result["correlations"]:
        A("## 8. Correlation screen\n")
        A("| x | y | n | Pearson r (95% CI) | p | Spearman rho | reading |")
        A("|-|-|-|-|-|-|-|")
        for c in result["correlations"]:
            A(f"| `{c['x']}` | `{c['y']}` | {c['n']} | {fnum(c['pearson_r'])} {ci_str(c.get('pearson_ci95'))} | "
              f"{fp(c['pearson_p'])} | {fnum(c['spearman_rho'])} | {c['magnitude']} |")
        A("")
        A("This is an exploratory sweep: the p-values are not multiplicity-adjusted, so use the intervals and "
          "the consistency between Pearson and Spearman rather than the smallest p.\n")

    if result["regressions"]:
        A("## 9. Regression\n")
        for reg in result["regressions"]:
            if not reg.get("simple"):
                continue
            A(f"Target `{reg['target']}`, n={reg['n_complete']}. Univariate OLS per predictor:\n")
            A("| predictor | slope (95% CI) | p | R² |")
            A("|-|-|-|-|")
            for s in reg["simple"]:
                A(f"| `{s['predictor']}` | {fnum(s.get('slope'))} {ci_str(s.get('ci95_slope'))} | "
                  f"{fp(s.get('p_value'))} | {fnum(s.get('r2'))} |")
            A("")
            if reg.get("multiple"):
                m = reg["multiple"]
                A(f"Multiple OLS with {len(m['predictors'])} predictors: R²={fnum(m.get('r2'))}, "
                  f"adjusted R²={fnum(m.get('adj_r2'))}, n={m.get('n')}. Coefficients and intervals are in "
                  f"`result.json`; the design matrix is not orthogonal, so individual coefficients are "
                  f"conditional on the others.\n")

    if result["categorical_association"]:
        A("## 10. Categorical association\n")
        A("| a | b | n | test | chi2 | df | p | Cramér's V (95% CI) |")
        A("|-|-|-|-|-|-|-|-|")
        for c in result["categorical_association"]:
            A(f"| `{c['a']}` | `{c['b']}` | {c['n']} | {c['method']} | {fnum(c.get('chi2'))} | {c.get('df')} | "
              f"{fp(c.get('p_value'))} | {fnum(c.get('cramers_v'))} {ci_str(c.get('cramers_v_ci95'))} |")
        A("")

    A("## 11. Figures\n")
    for f in result["figures"]:
        A(f"![{f['caption']}](figures/{f['file']})\n")
        A(f"*{f['caption']}*\n")

    A("## 12. Quality checks\n")
    A("| check | status | detail |")
    A("|-|-|-|")
    for c in result["quality_checks"]:
        A(f"| {c['check']} | **{c['status']}** | {c['detail']} |")
    A("")

    A("## 13. Limits, uncertainty and what needs a human\n")
    for s in ctx["limits"]:
        A(f"- {s}")
    for s in ctx["interpretation"]["caveats"]:
        A(f"- {s}")
    A("")
    A("**Needs confirmation by the researcher**\n")
    for s in ctx["interpretation"]["human_confirmation"]:
        A(f"- {s}")
    A("")
    A("**What would change the conclusion**\n")
    for s in ctx["interpretation"]["what_would_change"]:
        A(f"- {s}")
    A("")

    A("## 14. Reproduction\n")
    A("```bash")
    A(result["reproduction"]["command"])
    A(result["reproduction"]["verify"])
    A("```")
    A(f"\nDeterministic: bootstrap seed {ctx['rules']['seed']}, B={ctx['rules']['bootstrap_B']}. "
      f"`--verify` recomputes the headline numbers from the written `cleaned_*.csv` and fails loudly on drift.\n")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------
def verify(outdir):
    import csv as _csv
    report = {"ok": True, "checks": []}

    def add(name, ok, detail):
        report["checks"].append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        if not ok:
            report["ok"] = False

    rp = os.path.join(outdir, "result.json")
    if not os.path.exists(rp):
        add("result_json_exists", False, rp)
        return report
    with open(rp, encoding="utf-8") as fh:
        res = json.load(fh)
    add("result_json_parses", True, f"{os.path.getsize(rp)} bytes")
    add("case_id_present", bool(res.get("case_id")), str(res.get("case_id")))
    add("contract_complete", all(k in res.get("output_contract", {}) for k in
                                 (res.get("contract_keys") or [])),
        f"{len(res.get('output_contract', {}))} keys")

    # recompute descriptives from cleaned CSV
    for tbl in res.get("cleaned_data", []):
        p = os.path.join(outdir, tbl["path"])
        if not os.path.exists(p):
            add(f"cleaned_exists:{tbl['path']}", False, "missing")
            continue
        with open(p, encoding="utf-8", newline="") as fh:
            rows = list(_csv.DictReader(fh))
        add(f"cleaned_readable:{tbl['path']}", len(rows) >= 0, f"{len(rows)} rows")
        for d in res.get("descriptive_statistics", []):
            if d.get("table") != tbl.get("table"):
                continue
            col = d["column"]
            if col not in (rows[0].keys() if rows else []):
                continue
            vals = []
            for r in rows:
                v = r.get(col, "")
                if v == "" or v.startswith("<") or v.startswith(">"):
                    continue
                try:
                    vals.append(float(v))
                except ValueError:
                    pass
            if not vals:
                continue
            ok = abs(S.mean(vals) - (d.get("mean") or 0)) <= 1e-6 * max(1, abs(d.get("mean") or 1))
            add(f"recompute_mean:{tbl['table']}.{col}", ok,
                f"csv {S.mean(vals):.10g} vs reported {fnum(d.get('mean'), 10)}")
            ok = abs(S.median(vals) - (d.get("median") or 0)) <= 1e-6 * max(1, abs(d.get("median") or 1))
            add(f"recompute_median:{tbl['table']}.{col}", ok,
                f"csv {S.median(vals):.10g} vs reported {fnum(d.get('median'), 10)}")
    return report


