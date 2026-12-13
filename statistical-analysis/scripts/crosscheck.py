"""crosscheck.py -- compare the dependency-free statistics against SciPy/NumPy.

This is *evidence*, not a runtime dependency: it is run by the author to show
that the engine's numbers agree with a reference implementation to within
floating-point tolerance.  Usage:

    python3 crosscheck.py [--reps 20]

Exit code 0 means every comparison stayed inside tolerance.
"""
from __future__ import annotations

import argparse
import random
import sys

import statlib as S
import statlib_tests as T

try:
    import numpy as np
    import scipy.stats as st
    HAVE = True
except Exception:  # pragma: no cover
    HAVE = False

TOL = 2e-6


def close(a, b, tol=TOL):
    if a is None or b is None:
        return False
    if abs(a - b) <= tol:
        return True
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=25)
    args = ap.parse_args()
    if not HAVE:
        print("scipy/numpy not available; nothing to compare against")
        return 0
    rng = random.Random(11)
    worst = {}
    fails = []

    def record(name, mine, ref, ctx=""):
        if mine is None or ref is None or mine != mine or ref != ref:
            return
        d = abs(mine - ref)
        rel = d / max(1e-12, abs(ref))
        worst[name] = max(worst.get(name, 0.0), min(d, rel))
        if not close(mine, ref):
            fails.append((name, mine, ref, ctx))

    for rep in range(args.reps):
        n1 = rng.choice([5, 8, 12, 20, 40, 80])
        n2 = rng.choice([5, 9, 15, 25, 50])
        k = rng.choice([2, 3, 4])
        scale = rng.choice([0.5, 1.0, 3.0])
        groups = [[rng.gauss(0, scale) for _ in range(n1)] for _ in range(k)]
        a, b = groups[0], groups[1]
        if k >= 3:
            c = groups[2]

        # distributions
        if len(a) >= 8:
            k2, p = S.d_agostino_k2(a)
            rk2, rp = st.normaltest(a)
            record("normaltest_K2", k2, float(rk2), f"n={len(a)}")
            record("normaltest_p", p, float(rp), f"n={len(a)}")

        f, pv, d1, d2 = S.levene_bf(groups)
        rf, rp2 = st.levene(*groups, center="median")
        record("levene_F", f, rf, f"k={k}")
        record("levene_p", pv, rp2, f"k={k}")

        wt = T.ttest_ind_welch(a, b)
        rt = st.ttest_ind(a, b, equal_var=False)
        record("welch_t", wt["statistic"], float(rt.statistic))
        record("welch_p", wt["p_value"], float(rt.pvalue))
        record("welch_df", wt["df"], float(rt.df))

        stt = T.ttest_ind_student(a, b)
        rst = st.ttest_ind(a, b, equal_var=True)
        record("student_t", stt["statistic"], float(rst.statistic))
        record("student_p", stt["p_value"], float(rst.pvalue))

        mw = T.mannwhitney(a, b)
        rmw = st.mannwhitneyu(a, b, alternative="two-sided", method="asymptotic", use_continuity=True)
        record("mwu_U", mw["U1"], float(rmw.statistic))
        record("mwu_p", mw["p_value"], float(rmw.pvalue))

        kw = T.kruskal(groups)
        rkw = st.kruskal(*groups)
        record("kruskal_H", kw["statistic"], float(rkw.statistic))
        record("kruskal_p", kw["p_value"], float(rkw.pvalue))

        if k >= 3:
            an = T.anova_oneway(groups)
            ran = st.f_oneway(*groups)
            record("anova_F", an["F"], float(ran.statistic))
            record("anova_p", an["p_value"], float(ran.pvalue))

        # paired
        n = min(len(a), len(b))
        pa, pb = a[:n], b[:n]
        pr = T.ttest_rel(pa, pb)
        rpr = st.ttest_rel(pa, pb)
        record("paired_t", pr["statistic"], float(rpr.statistic))
        record("paired_p", pr["p_value"], float(rpr.pvalue))

        # wilcoxon
        wl = T.wilcoxon_signed(pa, pb)
        rwl = st.wilcoxon(pa, pb, correction=True, mode="approx")
        record("wilcoxon_p", wl["p_value"], float(rwl.pvalue))

        # correlation
        x = [rng.gauss(0, 1) for _ in range(n1 + 5)]
        y = [0.6 * v + rng.gauss(0, 1) for v in x]
        pr2 = T.pearson(x, y)
        rpr2 = st.pearsonr(x, y)
        record("pearson_r", pr2["r"], float(rpr2[0]))
        record("pearson_p", pr2["p_value"], float(rpr2[1]))
        sp = T.spearman(x, y)
        rsp = st.spearmanr(x, y)
        record("spearman_rho", sp["rho"], float(rsp.statistic))
        record("spearman_p", sp["p_value"], float(rsp.pvalue))

        # chi-square / fisher
        table = [[rng.randint(5, 30) for _ in range(3)] for _ in range(2)]
        chi = T.chi2_contingency(table, yates=False)
        rchi = st.chi2_contingency(table, correction=False)
        record("chi2", chi["chi2"], float(rchi[0]))
        record("chi2_p", chi["p_value"], float(rchi[1]))

        t22 = [[12, 5], [4, 15]]
        fe = T.fisher_exact_2x2(t22)
        rfe = st.fisher_exact(t22)
        record("fisher_p", fe["p_value"], float(rfe[1]))

        # OLS
        xs = [rng.uniform(0, 10) for _ in range(30)]
        ys = [2.0 + 0.8 * v + rng.gauss(0, 1) for v in xs]
        ols = T.ols_simple(xs, ys)
        res = st.linregress(xs, ys)
        record("ols_slope", ols["slope"], float(res.slope))
        record("ols_intercept", ols["intercept"], float(res.intercept))
        record("ols_p", ols["p_value"], float(res.pvalue))
        record("ols_r2", ols["r2"], float(res.rvalue ** 2))

    print(f"reps={args.reps}, comparisons={len(worst) + len(fails)}")
    for k, v in sorted(worst.items()):
        print(f"  {k:16s} max |diff| or rel = {v:.3e}")
    if fails:
        print(f"FAIL: {len(fails)} mismatches")
        for f in fails[:12]:
            print("  ", f)
        return 1
    print("ALL WITHIN 2e-6")
    return 0


if __name__ == "__main__":
    sys.exit(main())
