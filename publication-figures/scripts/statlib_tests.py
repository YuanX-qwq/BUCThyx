"""statlib part 2: hypothesis tests, effect sizes, resampling, OLS."""

from __future__ import annotations

import math
from random import Random

from statlib import (  # noqa: F401  (re-exported for analyze.py)
    ALPHA_Z, mean, var, sd, median, quantile, ranks, tie_term,
    d_agostino_k2, levene_bf, t_cdf, t_sf_two, t_ppf,
    f_sf, chi2_sf, norm_cdf, norm_ppf,
)


# --------------------------------------------------------------------------
# t tests
# --------------------------------------------------------------------------
def ttest_1samp(x, mu0=0.0):
    n = len(x)
    if n < 2:
        return {"test": "one_sample_t", "n": n, "error": "n<2"}
    m, s = mean(x), sd(x)
    se = s / math.sqrt(n)
    if se == 0:
        return {"test": "one_sample_t", "n": n, "statistic": float("inf"),
                "df": n - 1, "p_value": 0.0, "mean": m, "sd": s, "se": se,
                "note": "zero variance"}
    t = (m - mu0) / se
    df = n - 1
    tc = t_ppf(0.975, df)
    return {"test": "one_sample_t", "n": n, "mean": m, "sd": s, "se": se,
            "mu0": mu0, "statistic": t, "df": df, "p_value": t_sf_two(t, df),
            "mean_diff": m - mu0,
            "ci95_diff": [m - mu0 - tc * se, m - mu0 + tc * se]}


def ttest_ind_welch(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"test": "welch_t", "error": "group n<2", "n1": n1, "n2": n2}
    m1, m2 = mean(a), mean(b)
    v1, v2 = var(a), var(b)
    se = math.sqrt(v1 / n1 + v2 / n2)
    diff = m1 - m2
    if se == 0:
        return {"test": "welch_t", "n1": n1, "n2": n2, "mean1": m1, "mean2": m2,
                "mean_diff": diff, "se": 0.0, "statistic": float("inf") if diff else 0.0,
                "df": float("nan"), "p_value": 0.0 if diff else 1.0,
                "note": "zero variance in both groups"}
    num = (v1 / n1 + v2 / n2) ** 2
    den = (v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1)
    df = num / den if den else float("nan")
    t = diff / se
    tc = t_ppf(0.975, df)
    return {"test": "welch_t", "n1": n1, "n2": n2, "mean1": m1, "mean2": m2,
            "sd1": math.sqrt(v1), "sd2": math.sqrt(v2), "mean_diff": diff,
            "se": se, "statistic": t, "df": df, "p_value": t_sf_two(t, df),
            "ci95_diff": [diff - tc * se, diff + tc * se]}


def ttest_ind_student(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"test": "student_t", "error": "group n<2"}
    m1, m2 = mean(a), mean(b)
    v1, v2 = var(a), var(b)
    df = n1 + n2 - 2
    sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
    se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
    diff = m1 - m2
    if se == 0:
        return {"test": "student_t", "n1": n1, "n2": n2, "mean_diff": diff,
                "se": 0.0, "statistic": 0.0, "df": df, "p_value": 1.0,
                "note": "zero variance"}
    t = diff / se
    tc = t_ppf(0.975, df)
    return {"test": "student_t", "n1": n1, "n2": n2, "mean1": m1, "mean2": m2,
            "mean_diff": diff, "se": se, "pooled_sd": math.sqrt(sp2),
            "statistic": t, "df": df, "p_value": t_sf_two(t, df),
            "ci95_diff": [diff - tc * se, diff + tc * se]}


def ttest_rel(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    d = [x - y for x, y in pairs]
    n = len(d)
    if n < 2:
        return {"test": "paired_t", "error": "n<2 pairs", "n_pairs": n}
    md, sdd = mean(d), sd(d)
    se = sdd / math.sqrt(n)
    if se == 0:
        return {"test": "paired_t", "n_pairs": n, "mean_diff": md, "p_value": 1.0,
                "note": "zero variance of differences"}
    t = md / se
    df = n - 1
    tc = t_ppf(0.975, df)
    return {"test": "paired_t", "n_pairs": n, "mean_diff": md, "sd_diff": sdd,
            "se": se, "statistic": t, "df": df, "p_value": t_sf_two(t, df),
            "ci95_diff": [md - tc * se, md + tc * se]}


# --------------------------------------------------------------------------
# rank tests
# --------------------------------------------------------------------------
def mannwhitney(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 1 or n2 < 1:
        return {"test": "mann_whitney_u", "error": "empty group"}
    allx = list(a) + list(b)
    r = ranks(allx)
    r1 = sum(r[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    n = n1 + n2
    mu = n1 * n2 / 2.0
    tie = tie_term(allx)
    sigma2 = n1 * n2 / 12.0 * ((n + 1) - tie / (n * (n - 1))) if n > 1 else 0.0
    if sigma2 <= 0:
        return {"test": "mann_whitney_u", "n1": n1, "n2": n2, "U1": u1, "U2": u2,
                "p_value": 1.0, "note": "zero variance (all tied)"}
    sigma = math.sqrt(sigma2)
    z = (abs(u1 - mu) - 0.5) / sigma
    p = 2.0 * (1.0 - norm_cdf(max(0.0, z)))
    return {"test": "mann_whitney_u", "n1": n1, "n2": n2, "U1": u1, "U2": u2,
            "statistic": u1, "z": z, "p_value": min(1.0, max(0.0, p)),
            "median1": median(a), "median2": median(b),
            "hodges_lehmann": hodges_lehmann(a, b),
            "auc": u1 / (n1 * n2),
            "rank_biserial": 2.0 * u1 / (n1 * n2) - 1.0,
            "method_note": "normal approximation with tie correction and continuity correction"}


def hodges_lehmann(a, b):
    """Median of all pairwise differences.

    Exact enumeration for small products; for large products the same quantity
    is found by bisection on the Mann-Whitney counting function, which is
    O((n1+n2) log n) per step and avoids materialising n1*n2 differences.
    """
    import bisect
    n1, n2 = len(a), len(b)
    if n1 * n2 <= 200000:
        return median(sorted(x - y for x in a for y in b))
    A, B = sorted(a), sorted(b)
    lo = A[0] - B[-1]
    hi = A[-1] - B[0]
    target = (n1 * n2 + 1) / 2.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        cnt = 0
        for x in A:
            cnt += n2 - bisect.bisect_left(B, x - mid)
        if cnt >= target:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def wilcoxon_signed(a, b):
    d = [x - y for x, y in zip(a, b) if x is not None and y is not None]
    nz = [v for v in d if v != 0]
    n = len(nz)
    if n < 2:
        return {"test": "wilcoxon_signed_rank", "error": "n<2 non-zero differences", "n": n}
    r = ranks([abs(v) for v in nz])
    wp = sum(ri for ri, v in zip(r, nz) if v > 0)
    wn = sum(ri for ri, v in zip(r, nz) if v < 0)
    mu = n * (n + 1) / 4.0
    tie = tie_term([abs(v) for v in nz])
    sigma2 = n * (n + 1) * (2 * n + 1) / 24.0 - tie / 48.0
    sigma = math.sqrt(sigma2)
    z = (abs(wp - mu) - 0.5) / sigma if sigma > 0 else 0.0
    p = 2.0 * (1.0 - norm_cdf(max(0.0, z)))
    return {"test": "wilcoxon_signed_rank", "n": n, "n_pairs": len(d),
            "W_plus": wp, "W_minus": wn, "z": z,
            "p_value": min(1.0, max(0.0, p)),
            "median_diff": median(nz),
            "rank_biserial": 4.0 * wp / (n * (n + 1)) - 1.0,
            "method_note": "normal approximation with tie + continuity correction; zeros dropped"}


def kruskal(groups):
    k = len(groups)
    ns = [len(g) for g in groups]
    n = sum(ns)
    if k < 2 or min(ns) < 1 or n < 3:
        return {"test": "kruskal_wallis", "error": "insufficient data"}
    allx = [v for g in groups for v in g]
    r = ranks(allx)
    idx = 0
    rbar = []
    for g in groups:
        rbar.append(mean(r[idx:idx + len(g)]))
        idx += len(g)
    h = 12.0 / (n * (n + 1)) * sum(ni * (ri - (n + 1) / 2.0) ** 2 for ni, ri in zip(ns, rbar))
    tie = tie_term(allx)
    corr = 1.0 - tie / (n ** 3 - n) if n > 1 else 1.0
    h = h / corr if corr > 0 else h
    df = k - 1
    p = chi2_sf(h, df)
    eps2 = max(0.0, (h - k + 1) / (n - k)) if n > k else float("nan")
    return {"test": "kruskal_wallis", "n": n, "group_n": ns, "statistic": h,
            "df": df, "p_value": p, "epsilon_squared": eps2,
            "group_medians": [median(g) for g in groups],
            "method_note": "tie-corrected H, chi-square approximation"}


# --------------------------------------------------------------------------
# ANOVA
# --------------------------------------------------------------------------
def kruskal_epsilon_ci(groups, B=2000, seed=20240101):
    base = kruskal(groups)
    if "epsilon_squared" not in base:
        return {"error": "kruskal unavailable"}
    n_total = sum(len(g) for g in groups)
    if n_total > 3000:
        return {"epsilon_squared": base["epsilon_squared"], "ci95": None, "B": 0,
                "method_note": "n>3000: bootstrap interval omitted for runtime"}
    rng = Random(seed)
    B = _eff_B(B, n_total)
    vals = []
    for _ in range(B):
        samp = [[g[rng.randrange(len(g))] for _ in range(len(g))] for g in groups]
        r = kruskal(samp)
        v = r.get("epsilon_squared")
        if v == v and v is not None:
            vals.append(max(0.0, v))
    vals.sort()
    return {"epsilon_squared": base["epsilon_squared"],
            "ci95": [quantile(vals, 0.025), quantile(vals, 0.975)] if vals else None,
            "B": B, "method_note": "percentile bootstrap, resampling within groups"}


def anova_oneway(groups):
    k = len(groups)
    ns = [len(g) for g in groups]
    n = sum(ns)
    if k < 2 or min(ns) < 2 or n <= k:
        return {"test": "one_way_anova", "error": "insufficient data"}
    grand = mean([v for g in groups for v in g])
    ssb = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ssw = sum(sum((x - mean(g)) ** 2 for x in g) for g in groups)
    df1, df2 = k - 1, n - k
    msb, msw = ssb / df1, ssw / df2
    if msw == 0:
        f = float("inf") if msb > 0 else float("nan")
        p = 0.0 if msb > 0 else float("nan")
    else:
        f = msb / msw
        p = f_sf(f, df1, df2)
    sst = ssb + ssw
    eta2 = ssb / sst if sst > 0 else float("nan")
    omega2 = (ssb - df1 * msw) / (sst + msw) if (sst + msw) > 0 else float("nan")
    return {"test": "one_way_anova", "n": n, "group_n": ns, "group_means": [mean(g) for g in groups],
            "group_sd": [sd(g) for g in groups], "df1": df1, "df2": df2,
            "SS_between": ssb, "SS_within": ssw, "SS_total": sst,
            "MS_between": msb, "MS_within": msw, "F": f, "p_value": p,
            "eta_squared": eta2, "omega_squared": omega2,
            "method_note": "classical (equal-variance) one-way ANOVA"}


def welch_anova(groups):
    k = len(groups)
    ns = [len(g) for g in groups]
    if k < 2 or min(ns) < 2:
        return {"test": "welch_anova", "error": "insufficient data"}
    ms = [mean(g) for g in groups]
    vs = [var(g) for g in groups]
    ws = [n / v if v > 0 else 0.0 for n, v in zip(ns, vs)]
    if sum(ws) == 0:
        return {"test": "welch_anova", "error": "zero variance"}
    wsum = sum(ws)
    mbar = sum(w * m for w, m in zip(ws, ms)) / wsum
    num = sum(w * (m - mbar) ** 2 for w, m in zip(ws, ms)) / (k - 1)
    lam = (3 * sum((1 - w / wsum) ** 2 / (n - 1) for w, n in zip(ws, ns))) / (k ** 2 - 1)
    denom = 1.0 + 2.0 * (k - 2) / 3.0 * lam
    f = num / denom
    df1 = k - 1
    df2 = 1.0 / (3.0 / (k ** 2 - 1) * sum((1 - w / wsum) ** 2 / (n - 1) for w, n in zip(ws, ns)))
    return {"test": "welch_anova", "F": f, "df1": df1, "df2": df2,
            "p_value": f_sf(f, df1, df2),
            "method_note": "Welch (1951) ANOVA, no equal-variance assumption"}


# --------------------------------------------------------------------------
# categorical association
# --------------------------------------------------------------------------
def _chi2_core(table):
    rows = len(table)
    cols = len(table[0]) if rows else 0
    total = sum(sum(r) for r in table)
    rt = [sum(r) for r in table]
    ct = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    exp = [[rt[i] * ct[j] / total for j in range(cols)] for i in range(rows)]
    chi2 = sum((table[i][j] - exp[i][j]) ** 2 / exp[i][j]
               for i in range(rows) for j in range(cols) if exp[i][j] > 0)
    return chi2, exp, total, rt, ct


def chi2_contingency(table, yates=True):
    rows, cols = len(table), len(table[0]) if table else 0
    chi2, exp, total, rt, ct = _chi2_core(table)
    if rows == 2 and cols == 2 and yates:
        # Yates continuity correction
        num = sum(abs(table[i][j] - exp[i][j]) - 0.5 for i in range(2) for j in range(2))
        chi2 = sum(max(0.0, abs(table[i][j] - exp[i][j]) - 0.5) ** 2 / exp[i][j]
                   for i in range(2) for j in range(2)) if min(min(r) for r in exp) > 0 else chi2
    df = (rows - 1) * (cols - 1)
    p = chi2_sf(chi2, df) if df > 0 else float("nan")
    min_exp = min(min(r) for r in exp) if exp else float("nan")
    v = math.sqrt(chi2 / (total * min(rows - 1, cols - 1))) if total and min(rows, cols) > 1 else float("nan")
    return {"test": "chi_square", "chi2": chi2, "df": df, "p_value": p,
            "n": total, "min_expected": min_exp,
            "expected": exp, "row_totals": rt, "col_totals": ct,
            "cramers_v": v, "yates": bool(rows == 2 and cols == 2 and yates),
            "method_note": "Pearson chi-square" + (" with Yates correction" if rows == 2 and cols == 2 and yates else "")}


def _hypergeom_pmf(a, row1, col1, n):
    def comb(n_, k_):
        return math.comb(n_, k_)
    return comb(col1, a) * comb(n - col1, row1 - a) / comb(n, row1)


def fisher_exact_2x2(table):
    (a, b), (c, d) = table
    n = a + b + c + d
    row1, col1 = a + b, a + c
    lo, hi = max(0, row1 + col1 - n), min(row1, col1)
    p_obs = _hypergeom_pmf(a, row1, col1, n)
    p = sum(_hypergeom_pmf(k, row1, col1, n) for k in range(lo, hi + 1)
            if _hypergeom_pmf(k, row1, col1, n) <= p_obs * (1 + 1e-12))
    return {"test": "fisher_exact", "p_value": min(1.0, p), "n": n,
            "odds_ratio": (a * d) / (b * c) if b * c else float("inf"),
            "method_note": "two-sided Fisher exact (sum of tables no more likely than observed)"}


# --------------------------------------------------------------------------
# correlation
# --------------------------------------------------------------------------
def pearson(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pairs)
    if n < 3:
        return {"test": "pearson_r", "error": "n<3", "n": n}
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx, my = mean(xs), mean(ys)
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    if sxx == 0 or syy == 0:
        return {"test": "pearson_r", "n": n, "r": float("nan"), "p_value": float("nan"),
                "note": "zero variance"}
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    df = n - 2
    t = r * math.sqrt(df / (1 - r * r)) if abs(r) < 1 else float("inf")
    z = math.atanh(max(-0.999999, min(0.999999, r)))
    se = 1.0 / math.sqrt(n - 3) if n > 3 else float("nan")
    return {"test": "pearson_r", "n": n, "r": r, "r2": r * r, "df": df,
            "statistic": t, "p_value": t_sf_two(t, df) if abs(r) < 1 else 0.0,
            "ci95_r": [math.tanh(z - ALPHA_Z * se), math.tanh(z + ALPHA_Z * se)] if n > 3 else None,
            "method_note": "Fisher z CI (normal approximation)"}


def spearman(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pairs)
    if n < 4:
        return {"test": "spearman_rho", "error": "n<4", "n": n}
    rx = ranks([p[0] for p in pairs])
    ry = ranks([p[1] for p in pairs])
    mx, my = mean(rx), mean(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    rho = sxy / math.sqrt(sxx * syy) if sxx and syy else float("nan")
    rho = max(-1.0, min(1.0, rho))
    df = n - 2
    t = rho * math.sqrt(df / (1 - rho * rho)) if abs(rho) < 1 else float("inf")
    z = math.atanh(max(-0.999999, min(0.999999, rho)))
    se = 1.0 / math.sqrt(n - 3) if n > 3 else float("nan")
    return {"test": "spearman_rho", "n": n, "rho": rho, "df": df,
            "p_value": t_sf_two(t, df) if abs(rho) < 1 else 0.0,
            "ci95_rho": [math.tanh(z - ALPHA_Z * se), math.tanh(z + ALPHA_Z * se)] if n > 3 else None,
            "method_note": "t approximation for p, Fisher z CI on rho (approximate)"}


# --------------------------------------------------------------------------
# effect sizes
# --------------------------------------------------------------------------
def hedges_g(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"error": "n<2"}
    s1, s2 = var(a), var(b)
    sp = math.sqrt(((n1 - 1) * s1 + (n2 - 1) * s2) / (n1 + n2 - 2))
    d = (mean(a) - mean(b)) / sp if sp > 0 else float("nan")
    j = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)
    g = d * j
    vg = (n1 + n2) / (n1 * n2) + g * g / (2.0 * (n1 + n2))
    se = math.sqrt(vg)
    return {"d": d, "g": g, "j": j, "spooled": sp, "se": se,
            "ci95": [g - ALPHA_Z * se, g + ALPHA_Z * se],
            "method_note": "Hedges g (bias-corrected Cohen d); CI via large-sample normal approximation"}


def glass_delta(a, b):
    n2 = len(b)
    if n2 < 2:
        return {"error": "n<2"}
    s2 = sd(b)
    return {"delta": (mean(a) - mean(b)) / s2 if s2 > 0 else float("nan"),
            "method_note": "Glass delta, control-group SD in denominator"}


def _eff_B(B, n):
    """Scale bootstrap reps so big tables stay inside the runtime budget."""
    return max(200, min(B, 400000 // max(1, n)))


def eta_squared_ci(groups, B=2000, seed=20240101):
    rng = Random(seed)
    base = anova_oneway(groups)
    if "eta_squared" not in base:
        return {"error": "anova unavailable"}
    n_total = sum(len(g) for g in groups)
    if n_total > 3000:
        return {"eta_squared": base["eta_squared"], "omega_squared": base["omega_squared"],
                "ci95": None, "B": 0,
                "method_note": "n>3000: bootstrap interval omitted for runtime; eta^2 is upward "
                                "biased at this n, omega^2 is the less biased point estimate"}
    B = _eff_B(B, n_total)
    vals = []
    for _ in range(B):
        samp = [[g[rng.randrange(len(g))] for _ in range(len(g))] for g in groups]
        r = anova_oneway(samp)
        if "eta_squared" in r and r["eta_squared"] == r["eta_squared"]:
            vals.append(r["eta_squared"])
    if not vals:
        return {"error": "bootstrap failed"}
    vals.sort()
    return {"eta_squared": base["eta_squared"], "omega_squared": base["omega_squared"],
            "ci95": [quantile(vals, 0.025), quantile(vals, 0.975)],
            "B": B, "method_note": "percentile bootstrap, resampling within groups"}


def mean_diff_ci(a, b):
    r = ttest_ind_welch(a, b)
    if "ci95_diff" not in r:
        return {"error": "welch failed"}
    return {"diff": r["mean_diff"], "ci95": r["ci95_diff"], "df": r["df"],
            "method_note": "Welch t interval"}


def median_diff_ci(a, b, B=2000, seed=20240101):
    rng = Random(seed)
    if len(a) + len(b) > 5000:
        return {"diff": median(a) - median(b), "ci95": None, "B": 0,
                "method_note": "n>5000: bootstrap omitted for runtime; report the Hodges-Lehmann "
                                "estimate without an interval"}
    B = _eff_B(B, len(a) + len(b))
    diffs = []
    for _ in range(B):
        sa = [a[rng.randrange(len(a))] for _ in range(len(a))]
        sb = [b[rng.randrange(len(b))] for _ in range(len(b))]
        diffs.append(median(sa) - median(sb))
    diffs.sort()
    return {"diff": median(a) - median(b),
            "ci95": [quantile(diffs, 0.025), quantile(diffs, 0.975)],
            "B": B, "method_note": "percentile bootstrap of the median difference"}


def bootstrap_ci(values, stat_fn, B=2000, seed=20240101):
    rng = Random(seed)
    n = len(values)
    if n > 20000:
        return None
    B = _eff_B(B, n)
    out = []
    for _ in range(B):
        s = [values[rng.randrange(n)] for _ in range(n)]
        v = stat_fn(s)
        if v == v:
            out.append(v)
    out.sort()
    return [quantile(out, 0.025), quantile(out, 0.975)] if out else None


def cramers_v_ci(table, B=2000, seed=20240101):
    rng = Random(seed)
    B = _eff_B(B, sum(sum(r) for r in table))
    base = chi2_contingency(table)
    rows = [sum(r) for r in table]
    cells = [(i, j) for i in range(len(table)) for j in range(len(table[0])) for _ in range(table[i][j])]
    vals = []
    for _ in range(B):
        samp = [[0] * len(table[0]) for _ in table]
        for _ in range(sum(rows)):
            i, j = cells[rng.randrange(len(cells))]
            samp[i][j] += 1
        if min(min(r) for r in samp) == 0 and any(min(r) == 0 for r in samp):
            continue
        r = chi2_contingency(samp)
        if r["cramers_v"] == r["cramers_v"]:
            vals.append(r["cramers_v"])
    vals.sort()
    return {"cramers_v": base["cramers_v"],
            "ci95": [quantile(vals, 0.025), quantile(vals, 0.975)] if vals else None,
            "B": B, "method_note": "percentile bootstrap over cell counts"}


# --------------------------------------------------------------------------
# OLS (single predictor + multiple)
# --------------------------------------------------------------------------
def ols_simple(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pairs)
    if n < 3:
        return {"error": "n<3", "n": n}
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx, my = mean(xs), mean(ys)
    sxx = sum((a - mx) ** 2 for a in xs)
    if sxx == 0:
        return {"error": "zero predictor variance", "n": n}
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    b1 = sxy / sxx
    b0 = my - b1 * mx
    resid = [b - (b0 + b1 * a) for a, b in pairs]
    sse = sum(r * r for r in resid)
    sst = sum((b - my) ** 2 for b in ys)
    df = n - 2
    mse = sse / df
    se_b1 = math.sqrt(mse / sxx) if mse > 0 else 0.0
    t = b1 / se_b1 if se_b1 else float("inf")
    tc = t_ppf(0.975, df)
    r2 = 1 - sse / sst if sst > 0 else float("nan")
    adj = 1 - (1 - r2) * (n - 1) / df if r2 == r2 else float("nan")
    return {"n": n, "intercept": b0, "slope": b1, "se_slope": se_b1,
            "t": t, "df": df, "p_value": t_sf_two(t, df),
            "ci95_slope": [b1 - tc * se_b1, b1 + tc * se_b1],
            "r2": r2, "adj_r2": adj, "rmse": math.sqrt(mse),
            "residuals": resid,
            "method_note": "ordinary least squares, t interval on slope"}


def _mat_inverse(a):
    n = len(a)
    m = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular matrix")
        m[col], m[piv] = m[piv], m[col]
        pv = m[col][col]
        m[col] = [v / pv for v in m[col]]
        for r in range(n):
            if r != col and m[r][col] != 0:
                factor = m[r][col]
                m[r] = [v - factor * w for v, w in zip(m[r], m[col])]
    return [row[n:] for row in m]


def ols_multi(X, y, names=None):
    """X: list of rows (without intercept); y: list."""
    n = len(y)
    p = len(X[0]) if X else 0
    if n < p + 2:
        return {"error": "n too small for predictors", "n": n, "p": p}
    Xd = [[1.0] + [float(v) for v in row] for row in X]
    k = p + 1
    xtx = [[sum(Xd[i][a] * Xd[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    xty = [sum(Xd[i][a] * y[i] for i in range(n)) for a in range(k)]
    try:
        inv = _mat_inverse(xtx)
    except ValueError:
        return {"error": "singular design matrix (collinear predictors)", "n": n, "p": p}
    beta = [sum(inv[a][b] * xty[b] for b in range(k)) for a in range(k)]
    fitted = [sum(beta[a] * Xd[i][a] for a in range(k)) for i in range(n)]
    resid = [y[i] - fitted[i] for i in range(n)]
    sse = sum(r * r for r in resid)
    my = mean(y)
    sst = sum((v - my) ** 2 for v in y)
    df = n - k
    mse = sse / df if df > 0 else float("nan")
    r2 = 1 - sse / sst if sst > 0 else float("nan")
    adj = 1 - (1 - r2) * (n - 1) / df if df > 0 and r2 == r2 else float("nan")
    out = []
    for a in range(k):
        se = math.sqrt(mse * inv[a][a]) if mse == mse else float("nan")
        t = beta[a] / se if se else float("inf")
        out.append({"name": ("intercept" if a == 0 else (names[a - 1] if names else f"x{a}")),
                    "coef": beta[a], "se": se, "t": t, "p_value": t_sf_two(t, df),
                    "ci95": [beta[a] - t_ppf(0.975, df) * se, beta[a] + t_ppf(0.975, df) * se]})
    return {"n": n, "k": k, "df": df, "r2": r2, "adj_r2": adj,
            "rmse": math.sqrt(mse) if mse == mse else float("nan"),
            "coefficients": out, "residuals": resid,
            "method_note": "OLS with t intervals; no automatic variable selection"}
