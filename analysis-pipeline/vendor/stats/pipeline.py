"""pipeline.py -- cleaning, description and design-driven inference.

Every function returns plain dicts/lists so report.py can render them without
recomputing anything.  No function prints; problems are collected in `issues`.
"""

from __future__ import annotations

import math
import re

import statlib as S
import statlib_tests as T
from cells import (SENTINELS, GROUP_HINTS, TARGET_HINTS, ID_HINTS, UNIT_PREFIXES,
                   to_number as _to_number, unit_from_header as _unit_from_header)


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def round6(v):
    if isinstance(v, float):
        if v != v or abs(v) == float("inf"):
            return None
        return round(v, 6)
    return v


def holm(pvals):
    """Holm-Bonferroni; returns adjusted p-values in original order."""
    m = len(pvals)
    idx = sorted(range(m), key=lambda i: (pvals[i] if pvals[i] == pvals[i] else 1.0))
    adj = [None] * m
    running = 0.0
    for rank, i in enumerate(idx):
        p = pvals[i]
        if p is None or p != p:
            adj[i] = p
            continue
        val = min(1.0, (m - rank) * p)
        running = max(running, val)
        adj[i] = running
    return adj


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
    if kind == "r":
        return "negligible" if a < 0.1 else "small" if a < 0.3 else "medium" if a < 0.5 else "large"
    return ""


# --------------------------------------------------------------------------
# profiling + cleaning
# --------------------------------------------------------------------------
def profile(table, rules):
    """Classify columns and coerce values.  Returns cleaned table dict."""
    name = table.get("name", "table")
    rows_in = table.get("rows") or []
    cols_in = table.get("columns") or (list(rows_in[0].keys()) if rows_in else [])
    issues, changes = [], []
    kept_cols = []
    for c in cols_in:
        nonempty = [r.get(c, "") for r in rows_in if str(r.get(c, "")).strip() != ""]
        if not nonempty:
            issues.append({"type": "empty_column_dropped", "column": c,
                           "detail": "column has no non-empty cells"})
            continue
        kept_cols.append(c)
    kept_cols = [c for c in kept_cols if c]

    parsed_cols = {}
    for c in kept_cols:
        vals = [r.get(c, "") for r in rows_in]
        nums, kinds = [], []
        for v in vals:
            num, kind = to_number_safe(v)
            nums.append(num)
            kinds.append(kind)
        nonmissing = [k for k, v in zip(kinds, vals) if str(v).strip() not in
                      ("",) and k not in ("missing",)]
        ok_n = sum(1 for k in kinds if k in ("ok", "censored_lt", "censored_gt"))
        ok_frac = ok_n / len(nonmissing) if nonmissing else 0.0
        uniq_strings = {str(v).strip() for v in vals if str(v).strip() != ""}
        numeric = ok_frac >= 0.8 and ok_n >= 3
        id_like = False
        low = c.lower()
        if numeric and ok_n == len(nonmissing):
            distinct = len({round(n, 9) for n in nums if n is not None})
            if distinct == ok_n and any(h in low for h in ("id", "index", "no")):
                id_like = True
        if numeric:
            kind = "id" if id_like else "numeric"
        elif len(uniq_strings) == len(nonmissing) and len(nonmissing) >= 10 and \
                any(h in low for h in ("id", "code", "key", "no")) and \
                max((len(s) for s in uniq_strings), default=0) <= 24:
            kind = "id"
        elif 1 < len(uniq_strings) <= max(rules["max_group_levels"], 12) and \
                len(uniq_strings) <= max(2, int(0.5 * max(1, len(nonmissing)))):
            kind = "categorical"
        else:
            kind = "text"
        unit = unit_from_header_safe(c)
        # units written inside cells: two different tokens in one column means
        # the numbers are not on one scale, so inference would be invalid
        cell_units = set()
        for v in vals:
            sv = str(v)
            if not any(ch.isdigit() for ch in sv):
                continue
            for tok in re.findall(r"[A-Za-zµμ]+(?:/[A-Za-z0-9³²\.]+)?", sv):
                if tok.lower() in UNIT_PREFIXES or "/" in tok:
                    cell_units.add(tok)
        if len(cell_units) > 1:
            kind = "text"
            issues.append({"type": "mixed_units_in_cells", "column": c,
                           "detail": f"cells carry different units {sorted(cell_units)}; "
                                     f"values left unconverted and excluded from inference"})
        parsed_cols[c] = {"name": c, "kind": kind, "unit": unit,
                          "n_nonempty": len(nonmissing), "n_numeric": ok_n,
                          "n_unique": len(uniq_strings), "numeric_frac": round(ok_frac, 4)}

    # coerce rows
    clean_rows = []
    empty_rows = 0
    missing_counts = {c: {"blank": 0, "sentinel": 0, "censored_lt": 0, "censored_gt": 0,
                          "invalid_text": 0} for c in kept_cols}
    for ri, r in enumerate(rows_in):
        out = {}
        empty = True
        for c in kept_cols:
            meta = parsed_cols[c]
            raw = r.get(c, "")
            s = str(raw).strip()
            if meta["kind"] in ("numeric", "id"):
                num, kind = to_number_safe(raw)
                if kind == "missing":
                    out[c] = None
                    missing_counts[c]["blank"] += 1
                    if s:
                        changes.append({"row": ri, "column": c, "raw": s, "action": "missing_token",
                                        "reason": f"token '{s}' read as missing, not as zero"})
                    continue
                if kind in ("censored_lt", "censored_gt"):
                    out[c] = num
                    out[c + "__censor"] = kind
                    missing_counts[c][kind] += 1
                    continue
                if kind == "invalid":
                    out[c] = None
                    missing_counts[c]["invalid_text"] += 1
                    changes.append({"row": ri, "column": c, "raw": s, "action": "set_missing",
                                    "reason": "text not parseable as a number"})
                    continue
                if num in SENTINELS and meta["kind"] == "numeric":
                    out[c] = None
                    missing_counts[c]["sentinel"] += 1
                    changes.append({"row": ri, "column": c, "raw": s, "action": "sentinel_to_missing",
                                    "reason": f"value {num:g} treated as a missing-code sentinel"})
                    continue
                out[c] = num
                if not re.fullmatch(r"[+-]?\d+(\.\d+)?([eE][+-]?\d+)?", s):
                    changes.append({"row": ri, "column": c, "raw": s, "action": "normalised_number",
                                    "parsed": num,
                                    "reason": "non-plain formatting (unit, separator, symbol or padding) stripped"})
            else:
                if s == "":
                    out[c] = None
                    missing_counts[c]["blank"] += 1
                    continue
                out[c] = s
            empty = False
        if empty:
            empty_rows += 1
            continue
        out["__row__"] = ri
        clean_rows.append(out)

    # exact duplicate records (ignoring the row id)
    seen, deduped, dups = {}, [], []
    for r in clean_rows:
        key = tuple(round(r[c], 9) if isinstance(r.get(c), float) else r.get(c) for c in kept_cols)
        if key in seen:
            dups.append({"row": r["__row__"], "duplicate_of": seen[key],
                         "values": {c: r.get(c) for c in kept_cols}})
            continue
        seen[key] = r["__row__"]
        deduped.append(r)

    # key duplicates (id-like column with repeated ids): keep first, log conflicts
    key_dups = []
    drop_rows = set()
    for c, meta in parsed_cols.items():
        if meta["kind"] == "id" and meta["n_unique"] < meta["n_nonempty"]:
            buckets = {}
            for r in deduped:
                if r["__row__"] in drop_rows:
                    continue
                buckets.setdefault(r.get(c), []).append(r)
            for k, rs in buckets.items():
                if len(rs) > 1 and k is not None:
                    key_dups.append({"column": c, "key": k,
                                     "rows": [x["__row__"] for x in rs],
                                     "kept": rs[0]["__row__"],
                                     "dropped": [x["__row__"] for x in rs[1:]],
                                     "conflicting_fields": [
                                         cc for cc in kept_cols
                                         if len({str(x.get(cc)) for x in rs}) > 1]})
                    drop_rows.update(x["__row__"] for x in rs[1:])
    if drop_rows:
        deduped = [r for r in deduped if r["__row__"] not in drop_rows]

    # outlier flags (kept, never removed)
    outliers = {}
    for c, meta in parsed_cols.items():
        if meta["kind"] != "numeric":
            continue
        xs = [r[c] for r in deduped if r.get(c) is not None and r.get(c + "__censor") is None]
        if len(xs) < 4:
            outliers[c] = []
            continue
        q1, q3 = S.quantile(xs, 0.25), S.quantile(xs, 0.75)
        iqr = q3 - q1
        med = S.median(xs)
        mad = S.median([abs(x - med) for x in xs])
        flags = []
        for r in deduped:
            v = r.get(c)
            if v is None or r.get(c + "__censor"):
                continue
            reasons, score = [], None
            if iqr > 0 and (v < q1 - rules["outlier_iqr_k"] * iqr or v > q3 + rules["outlier_iqr_k"] * iqr):
                reasons.append("outside 1.5*IQR fence")
            if mad > 0:
                mz = 0.6745 * (v - med) / mad
                if abs(mz) > rules["outlier_mad_k"]:
                    reasons.append(f"modified z={mz:+.2f} (>|3.5|)")
                    score = mz
            if reasons:
                flags.append({"row": r["__row__"], "value": v, "reasons": reasons,
                              "modified_z": score})
        outliers[c] = flags

    cleaned = {
        "name": name, "source": table.get("source"), "encoding": table.get("encoding"),
        "query": table.get("query"),
        "columns": [parsed_cols[c] for c in kept_cols],
        "rows": deduped,
        "raw_n": len(rows_in), "clean_n": len(deduped),
        "empty_rows_dropped": empty_rows,
        "duplicates_removed": dups,
        "key_duplicates": key_dups,
        "missing": missing_counts,
        "outliers": outliers,
        "changes": changes,
        "issues": issues,
    }
    return cleaned


def group_rows(rows, col, key):
    return [r for r in rows if r.get(col) == key]


def to_number_safe(v):
    return _to_number(v)


def unit_from_header_safe(c):
    return _unit_from_header(c)


# --------------------------------------------------------------------------
# descriptive statistics
# --------------------------------------------------------------------------
def describe(cleaned, rules):
    out = []
    for meta in cleaned["columns"]:
        if meta["kind"] != "numeric":
            continue
        c = meta["name"]
        xs = [r[c] for r in cleaned["rows"] if r.get(c) is not None and not r.get(c + "__censor")]
        n_cens = sum(1 for r in cleaned["rows"] if r.get(c + "__censor"))
        miss = cleaned["missing"][c]
        if not xs:
            out.append({"column": c, "unit": meta["unit"], "n": 0,
                        "n_missing": miss["blank"] + miss["sentinel"] + miss["invalid_text"],
                        "note": "no usable numeric values"})
            continue
        n = len(xs)
        m, s = S.mean(xs), S.sd(xs) if n > 1 else float("nan")
        se = s / math.sqrt(n) if n > 1 else float("nan")
        med = S.median(xs)
        q1, q3 = S.quantile(xs, 0.25), S.quantile(xs, 0.75)
        ci_mean = None
        if n > 1 and s > 0:
            tc = S.t_ppf(0.975, n - 1)
            ci_mean = [m - tc * se, m + tc * se]
        ci_med = None
        if n >= 5:
            ci_med = T.bootstrap_ci(xs, S.median, B=rules["bootstrap_B"], seed=rules["seed"])
        out.append({
            "column": c, "unit": meta["unit"], "n": n,
            "n_missing": miss["blank"] + miss["sentinel"] + miss["invalid_text"],
            "n_censored": n_cens + miss["censored_lt"] + miss["censored_gt"],
            "missing_pct": round(100.0 * (miss["blank"] + miss["sentinel"] + miss["invalid_text"]) /
                                 max(1, cleaned["raw_n"]), 2),
            "mean": m, "sd": s, "se": se, "cv": (s / m if m else None),
            "median": med, "q1": q1, "q3": q3, "iqr": q3 - q1,
            "min": min(xs), "max": max(xs),
            "skewness": S.skewness(xs) if n >= 3 else None,
            "kurtosis_excess": S.kurtosis_excess(xs) if n >= 4 else None,
            "ci95_mean": ci_mean, "ci95_median": ci_med,
            "n_outliers_flagged": len(cleaned["outliers"].get(c, [])),
            "method_note": "mean/SD on non-missing, non-censored values; median CI is percentile bootstrap",
        })
    return out


# --------------------------------------------------------------------------
# assumption checks and test selection
# --------------------------------------------------------------------------
def normality(xs, rules):
    n = len(xs)
    if n < 8:
        return {"test": "none", "n": n, "normal": None,
                "note": "n<8: normality tests have almost no power, so the decision defaults to a rank-based test"}
    k2, p = S.d_agostino_k2(xs)
    normal = None if p != p else (p >= rules["normality_alpha"])
    return {"test": "D'Agostino-Pearson K2", "statistic": k2, "p_value": p, "n": n,
            "normal": normal, "note": "H0: skewness = 0 and kurtosis = normal (omnibus)"}


def variance_check(groups, rules):
    if len(groups) < 2 or min(len(g) for g in groups) < 2:
        return {"test": "none", "note": "insufficient group size"}
    f, p, df1, df2 = S.levene_bf(groups)
    return {"test": "Brown-Forsythe Levene", "F": f, "p_value": p,
            "df1": df1, "df2": df2, "equal_variances": (p >= rules["variance_alpha"]) if p == p else None,
            "note": "median-centred; H0: equal variances"}


def compare_two(a, b, rules, label_a="", label_b=""):
    na, nb = len(a), len(b)
    norm_a, norm_b = normality(a, rules), normality(b, rules)
    lev = variance_check([a, b], rules)
    usable_norm = (norm_a["normal"] is not False) and (norm_b["normal"] is not False)
    small = min(na, nb) < rules["min_n_for_normality"]
    assumptions = {"normality_a": norm_a, "normality_b": norm_b, "variance": lev,
                   "n_a": na, "n_b": nb}
    if usable_norm and not small:
        res = T.ttest_ind_welch(a, b)
        method = "Welch two-sample t-test"
        rationale = ("both groups compatible with normality"
                     + ("; Welch df used because variances are not assumed equal"
                        if lev.get("equal_variances") is False else ""))
        effect = T.hedges_g(a, b)
        ci = T.mean_diff_ci(a, b)
        res.update({"test_family": "parametric", "method_rationale": rationale})
        return {"result": res, "assumptions": assumptions, "method": method,
                "effect": {"hedges_g": effect.get("g"), "ci95": effect.get("ci95"),
                           "magnitude": magnitude_label("d", effect.get("g")),
                           "method_note": effect.get("method_note")},
                "estimate": {"type": "mean difference", "value": res.get("mean_diff"),
                             "ci95": ci.get("ci95"), "unit_scale": "outcome units"},
                "posthoc": None}
    res = T.mannwhitney(a, b)
    method = "Mann-Whitney U (rank-based)"
    rationale = ("normality not supported or not assessable at this n"
                 + (f" (normality p={norm_a.get('p_value'):.3g}/{norm_b.get('p_value'):.3g})"
                    if norm_a.get("p_value") is not None and norm_b.get("p_value") is not None else ""))
    effect_rb = res.get("rank_biserial")
    return {"result": res, "assumptions": assumptions, "method": method,
            "effect": {"rank_biserial": effect_rb, "auc": res.get("auc"),
                       "magnitude": magnitude_label("r", effect_rb),
                       "method_note": "rank-biserial r = 2U/(n1*n2) - 1; AUC = U/(n1*n2)"},
            "estimate": {"type": "median difference (Hodges-Lehmann)",
                         "value": res.get("hodges_lehmann"),
                         "ci95": T.median_diff_ci(a, b, rules["bootstrap_B"], rules["seed"]).get("ci95"),
                         "unit_scale": "outcome units"},
            "posthoc": None}


def compare_many(groups, labels, rules, full=True):
    ns = [len(g) for g in groups]
    normals = [normality(g, rules) for g in groups]
    lev = variance_check(groups, rules)
    normal_ok = all(nn["normal"] is True for nn in normals) or \
        (all(nn["normal"] is not False for nn in normals) and min(ns) >= 30)
    assumptions = {"normality": normals, "variance": lev, "group_n": ns}
    if normal_ok:
        if lev.get("equal_variances") is False:
            res = T.welch_anova(groups)
            method = "Welch ANOVA (unequal variances)"
            anova_for_effect = T.anova_oneway(groups)
        else:
            res = T.anova_oneway(groups)
            method = "one-way ANOVA"
            anova_for_effect = res
        eta = T.eta_squared_ci(groups, rules["bootstrap_B"], rules["seed"])
        res.update({"test_family": "parametric",
                    "method_rationale": "all groups compatible with normality; "
                                        + ("variances differ, Welch correction applied"
                                           if lev.get("equal_variances") is False
                                           else "variances compatible")})
        effect = {"eta_squared": eta.get("eta_squared"), "omega_squared": eta.get("omega_squared"),
                  "ci95": eta.get("ci95"), "magnitude": magnitude_label("eta2", eta.get("eta_squared")),
                  "method_note": eta.get("method_note")}
    else:
        res = T.kruskal(groups)
        method = "Kruskal-Wallis H (rank-based)"
        eps = T.kruskal_epsilon_ci(groups, rules["bootstrap_B"], rules["seed"])
        effect = {"epsilon_squared": res.get("epsilon_squared"),
                  "ci95": eps.get("ci95"),
                  "magnitude": magnitude_label("eta2", res.get("epsilon_squared")),
                  "method_note": "epsilon^2 = (H-k+1)/(n-k), rank-based explained variability; "
                                 "interval from a within-group bootstrap"}
        res.update({"test_family": "nonparametric",
                    "method_rationale": "at least one group departs from normality; rank test used"})
    if not full:
        return {"result": res, "assumptions": assumptions, "method": method,
                "effect": effect, "estimate": None, "posthoc": []}
    # post-hoc pairwise, Holm within this outcome's family
    post = []
    raw_p = []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            r = compare_two(groups[i], groups[j], rules, labels[i], labels[j])
            post.append({"pair": [labels[i], labels[j]],
                         "method": r["method"],
                         "p_value": r["result"].get("p_value"),
                         "statistic": r["result"].get("statistic"),
                         "estimate": r["estimate"],
                         "effect": r["effect"]})
            raw_p.append(r["result"].get("p_value"))
    adj = holm([p if p is not None else 1.0 for p in raw_p])
    for item, pa in zip(post, adj):
        item["p_holm"] = pa
        item["significant_holm"] = (pa is not None and pa < rules["alpha"])
    return {"result": res, "assumptions": assumptions, "method": method,
            "effect": effect, "estimate": None, "posthoc": post}


def paired_compare(a, b, rules):
    d = [x - y for x, y in zip(a, b) if x is not None and y is not None]
    if len(d) < 2:
        return {"error": "fewer than 2 complete pairs"}
    norm = normality(d, rules)
    if norm["normal"] is not False:
        res = T.ttest_rel(a, b)
        method = "paired t-test"
        dz = res["mean_diff"] / res["sd_diff"] if res.get("sd_diff") else None
        effect = {"cohen_dz": dz, "magnitude": magnitude_label("d", dz),
                  "method_note": "d_z = mean difference / SD of differences"}
    else:
        res = T.wilcoxon_signed(a, b)
        method = "Wilcoxon signed-rank"
        effect = {"rank_biserial": res.get("rank_biserial"),
                  "magnitude": magnitude_label("r", res.get("rank_biserial")),
                  "method_note": "matched-pairs rank-biserial"}
    return {"result": res, "assumptions": {"normality_of_differences": norm},
            "method": method, "effect": effect,
            "estimate": {"type": "mean/median difference of paired values",
                         "value": res.get("mean_diff", res.get("median_diff")),
                         "ci95": res.get("ci95_diff")}}


# --------------------------------------------------------------------------
# table-level analysis
# --------------------------------------------------------------------------
def numeric_columns(cleaned):
    return [m["name"] for m in cleaned["columns"] if m["kind"] == "numeric"]


def categorical_columns(cleaned):
    return [m["name"] for m in cleaned["columns"] if m["kind"] == "categorical"]


def values_of(cleaned, col, drop_censored=True):
    out = []
    for r in cleaned["rows"]:
        v = r.get(col)
        if v is None:
            continue
        if drop_censored and r.get(col + "__censor"):
            continue
        out.append(v)
    return out


def pick_grouping(cleaned, hints, rules):
    cols = categorical_columns(cleaned)
    best, best_score = None, -1
    for c in cols:
        xs = [r.get(c) for r in cleaned["rows"] if r.get(c) is not None]
        levels = sorted({str(x) for x in xs})
        if not (2 <= len(levels) <= rules["max_group_levels"]):
            continue
        counts = [sum(1 for x in xs if str(x) == lv) for lv in levels]
        if min(counts) < rules["min_group_n"]:
            continue
        score = 1.0
        if any(h in c.lower() for h in GROUP_HINTS):
            score += 2.0
        score += 1.0 - abs(min(counts) / max(counts) - 1.0) * 0.5
        if hints.get("group_column") == c:
            score += 10.0
        if score > best_score:
            best, best_score = c, score
    return best


def pick_primary_outcome(cleaned, group_col, hints, task_text):
    nums = [c for c in numeric_columns(cleaned) if c != group_col]
    for key in ("outcome", "target", "outcome_column"):
        if hints.get(key) in nums:
            return hints[key]
    for c in nums:
        if c.lower() in (task_text or "").lower():
            return c
    for c in nums:
        if any(h in c.lower() for h in TARGET_HINTS):
            return c
    for c in nums:
        xs = values_of(cleaned, c)
        if len(xs) >= 6 and S.sd(xs) > 0:
            return c
    return nums[0] if nums else None


def analyze_groups(cleaned, group_col, outcomes, rules):
    levels = sorted({str(r.get(group_col)) for r in cleaned["rows"] if r.get(group_col) is not None})
    out = {"column": group_col, "levels": levels,
           "level_n": {lv: sum(1 for r in cleaned["rows"] if str(r.get(group_col)) == lv)
                       for lv in levels},
           "outcomes": []}
    for oc in outcomes:
        groups, labels = [], []
        for lv in levels:
            xs = [r[oc] for r in cleaned["rows"]
                  if str(r.get(group_col)) == lv and r.get(oc) is not None and not r.get(oc + "__censor")]
            if len(xs) >= rules["min_group_n"]:
                groups.append(xs)
                labels.append(lv)
        if len(groups) < 2:
            out["outcomes"].append({"outcome": oc, "skipped": "fewer than 2 usable groups"})
            continue
        try:
            if len(groups) == 2:
                cmp = compare_two(groups[0], groups[1], rules, labels[0], labels[1])
            else:
                cmp = compare_many(groups, labels, rules)
        except Exception as exc:
            out["outcomes"].append({"outcome": oc, "error": f"{type(exc).__name__}: {exc}"})
            continue
        gstats = []
        for lv, g in zip(labels, groups):
            gstats.append({"level": lv, "n": len(g), "mean": S.mean(g),
                           "sd": S.sd(g) if len(g) > 1 else None,
                           "median": S.median(g),
                           "q1": S.quantile(g, 0.25), "q3": S.quantile(g, 0.75),
                           "ci95_mean": ([S.mean(g) - S.t_ppf(0.975, len(g) - 1) * S.sd(g) / math.sqrt(len(g)),
                                          S.mean(g) + S.t_ppf(0.975, len(g) - 1) * S.sd(g) / math.sqrt(len(g))]
                                         if len(g) > 1 and S.sd(g) > 0 else None)})
        out["outcomes"].append({"outcome": oc, "unit": next(
            (m["unit"] for m in cleaned["columns"] if m["name"] == oc), None),
            "groups": gstats, "n_used": sum(len(g) for g in groups),
            "comparison": cmp})
    # Holm across the outcome-level primary tests (one family = this table)
    prim = [o.get("comparison", {}).get("result", {}).get("p_value")
            for o in out["outcomes"] if o.get("comparison")]
    adj = holm([p if p is not None else 1.0 for p in prim])
    k = 0
    for o in out["outcomes"]:
        if o.get("comparison"):
            o["comparison"]["p_holm"] = adj[k]
            o["comparison"]["significant_holm"] = adj[k] is not None and adj[k] < rules["alpha"]
            k += 1
    out["multiplicity"] = {"family": f"all outcomes tested against '{group_col}' in this table",
                           "method": "Holm-Bonferroni", "n_tests": len(prim)}
    return out


def analyze_pairs(cleaned, hints, rules):
    nums = numeric_columns(cleaned)
    pairs = []
    explicit = hints.get("paired_columns") or []
    for a, b in explicit:
        if a in nums and b in nums:
            pairs.append((a, b))
    tokens = ("before", "after", "pre", "post", "baseline", "followup", "follow_up",
              "t0", "t1", "week0", "week1", "day0", "day1")
    for i, a in enumerate(nums):
        for b in nums[i + 1:]:
            la, lb = a.lower(), b.lower()
            for tok in tokens:
                if tok in la and tok not in lb:
                    if la.replace(tok, "") == lb.replace(tok, ""):
                        pairs.append((a, b))
    out = []
    for a, b in pairs:
        av = {r["__row__"]: r.get(a) for r in cleaned["rows"]}
        bv = {r["__row__"]: r.get(b) for r in cleaned["rows"]}
        xs, ys = [], []
        for k in av:
            if av[k] is not None and bv.get(k) is not None:
                xs.append(av[k])
                ys.append(bv[k])
        if len(xs) < 3:
            continue
        try:
            cmp = paired_compare(xs, ys, rules)
            out.append({"column_a": a, "column_b": b, "n_pairs": len(xs), **cmp})
        except Exception as exc:
            out.append({"column_a": a, "column_b": b, "error": f"{type(exc).__name__}: {exc}"})
    return out


def analyze_correlations(cleaned, rules, task_text=""):
    nums = [c for c in numeric_columns(cleaned) if len(values_of(cleaned, c)) >= 10]
    pairs = []
    for i, a in enumerate(nums):
        for b in nums[i + 1:]:
            av, bv = values_of(cleaned, a), values_of(cleaned, b)
            dd = {}
            for r in cleaned["rows"]:
                if r.get(a) is not None and r.get(b) is not None and not r.get(a + "__censor") and not r.get(b + "__censor"):
                    dd[r["__row__"]] = (r[a], r[b])
            xs = [p[0] for p in dd.values()]
            ys = [p[1] for p in dd.values()]
            if len(xs) < 10:
                continue
            if S.sd(xs) == 0 or S.sd(ys) == 0:
                continue
            pr = T.pearson(xs, ys)
            sp = T.spearman(xs, ys)
            pairs.append({"x": a, "y": b, "n": len(xs),
                          "pearson_r": pr.get("r"), "pearson_p": pr.get("p_value"),
                          "pearson_ci95": pr.get("ci95_r"),
                          "spearman_rho": sp.get("rho"), "spearman_p": sp.get("p_value"),
                          "spearman_ci95": sp.get("ci95_rho"),
                          "r2": pr.get("r2"),
                          "magnitude": magnitude_label("r", pr.get("r"))})
    pairs.sort(key=lambda d: -abs(d["pearson_r"] or 0))
    top = pairs[: rules["top_correlations"]]
    return {"n_numeric_columns": len(nums), "n_pairs_tested": len(pairs),
            "top": top, "all_pairs_count": len(pairs),
            "multiplicity_note": ("exploratory: no multiplicity correction on the correlation "
                                  "sweep; treat individual p-values as descriptive")}


def analyze_regression(cleaned, target, rules):
    if not target:
        return None
    nums = [c for c in numeric_columns(cleaned) if c != target]
    dd = {}
    for r in cleaned["rows"]:
        if r.get(target) is None or r.get(target + "__censor"):
            continue
        dd[r["__row__"]] = r
    y = [r[target] for r in dd.values()]
    if len(y) < 8:
        return {"target": target, "skipped": "fewer than 8 complete rows"}
    scored = []
    for c in nums:
        xs, ys = [], []
        for r in dd.values():
            if r.get(c) is not None and not r.get(c + "__censor"):
                xs.append(r[c])
                ys.append(r[target])
        if len(xs) < 8 or S.sd(xs) == 0:
            continue
        try:
            p = T.pearson(xs, ys)
        except Exception:
            continue
        scored.append((c, abs(p.get("r") or 0), len(xs)))
    scored.sort(key=lambda t: -t[1])
    simple = []
    for c, _, _ in scored[: rules["max_predictors"]]:
        xs, ys = [], []
        for r in dd.values():
            if r.get(c) is not None and not r.get(c + "__censor"):
                xs.append(r[c])
                ys.append(r[target])
        res = T.ols_simple(xs, ys)
        res.pop("residuals", None)
        simple.append({"predictor": c, "n": len(xs), **res})
    multi = None
    chosen = [c for c, _, _ in scored[: rules["max_predictors"]] if c]
    if 2 <= len(chosen) and len(y) >= 5 * (len(chosen) + 1):
        X, ys, used = [], [], 0
        for r in dd.values():
            row = [r.get(c) for c in chosen]
            if all(v is not None for v in row) and all(not r.get(c + "__censor") for c in chosen):
                X.append(row)
                ys.append(r[target])
        if len(X) >= 5 * (len(chosen) + 1):
            m = T.ols_multi(X, ys, chosen)
            m.pop("residuals", None)
            multi = {"predictors": chosen, **m}
            used = len(X)
            if used:
                multi["n"] = used
    diagnostics = None
    if simple:
        best = max(simple, key=lambda d: (d.get("r2") or 0))
        xs, ys = [], []
        c = best["predictor"]
        for r in dd.values():
            if r.get(c) is not None and not r.get(c + "__censor"):
                xs.append(r[c])
                ys.append(r[target])
        res = T.ols_simple(xs, ys)
        resid = res.get("residuals") or []
        diagnostics = {"best_simple_predictor": c,
                       "residual_normality": normality(resid, rules) if len(resid) >= 8 else
                       {"note": "n<8 residuals, normality not assessed"},
                       "note": "residual diagnostics are approximate; no transformation was applied"}
    return {"target": target, "n_complete": len(y), "simple": simple,
            "multiple": multi, "diagnostics": diagnostics,
            "method_note": "univariate OLS per predictor plus one multiple OLS; no stepwise selection"}


def analyze_categorical(cleaned, rules):
    cols = categorical_columns(cleaned)
    out = []
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            rows = [(r.get(a), r.get(b)) for r in cleaned["rows"]
                    if r.get(a) is not None and r.get(b) is not None]
            la = sorted({str(x) for x, _ in rows})
            lb = sorted({str(y) for _, y in rows})
            if not (2 <= len(la) <= 6 and 2 <= len(lb) <= 6) or len(rows) < 20:
                continue
            table = [[0] * len(lb) for _ in la]
            for x, y in rows:
                table[la.index(str(x))][lb.index(str(y))] += 1
            if any(sum(r) == 0 for r in table) or any(sum(table[i][j] for i in range(len(la))) == 0
                                                     for j in range(len(lb))):
                continue
            chi = T.chi2_contingency(table)
            item = {"a": a, "b": b, "levels_a": la, "levels_b": lb, "table": table,
                    "n": len(rows), "chi2": chi["chi2"], "df": chi["df"],
                    "p_value": chi["p_value"], "cramers_v": chi["cramers_v"],
                    "min_expected": chi["min_expected"], "method": "Pearson chi-square"}
            if len(la) == 2 and len(lb) == 2 and chi["min_expected"] < 5:
                fe = T.fisher_exact_2x2(table)
                item.update({"method": "Fisher exact (2x2, expected count < 5)",
                             "p_value": fe["p_value"], "odds_ratio": fe["odds_ratio"]})
            ci = T.cramers_v_ci(table, rules["bootstrap_B"], rules["seed"])
            item["cramers_v_ci95"] = ci.get("ci95")
            item["magnitude"] = magnitude_label("v", item["cramers_v"])
            out.append(item)
    return out


def analyze_table(cleaned, rules, hints, task_text):
    nums = [c for c in numeric_columns(cleaned) if len(values_of(cleaned, c)) >= 6 and
            S.sd(values_of(cleaned, c)) > 0]
    group_col = pick_grouping(cleaned, hints, rules)
    primary_outcome = pick_primary_outcome(cleaned, group_col, hints, task_text)
    res = {"table": cleaned["name"], "n_rows": cleaned["clean_n"],
           "numeric_columns": nums, "group_column": group_col,
           "primary_outcome": primary_outcome}
    res["descriptives"] = describe(cleaned, rules)
    if group_col:
        outcomes = [primary_outcome] + [c for c in nums if c != primary_outcome]
        outcomes = [c for c in outcomes if c]
        res["groups"] = analyze_groups(cleaned, group_col, outcomes, rules)
    res["paired"] = analyze_pairs(cleaned, hints, rules)
    res["correlations"] = analyze_correlations(cleaned, rules, task_text)
    res["categorical"] = analyze_categorical(cleaned, rules)
    res["regression"] = analyze_regression(cleaned, primary_outcome, rules)
    return res


def select_primary(res, task_text):
    """Pick the analysis that best matches the question, and say why."""
    t = (task_text or "").lower()
    group_words = ("difference", "differ", "compare", "comparison", "group", "effect of",
                   "higher", "lower", "差异", "比较", "组间", "不同")
    corr_words = ("correlat", "association", "relationship", "related", "相关", "关联")
    reg_words = ("predict", "regression", "model", "explain", "effect size", "回归", "预测")
    if res.get("groups") and any(w in t for w in group_words):
        return {"kind": "group_comparison", "reason": "question asks for a between-group difference"}
    if res.get("regression") and any(w in t for w in reg_words):
        return {"kind": "regression", "reason": "question asks for a predictive/associative model"}
    if res.get("correlations", {}).get("top") and any(w in t for w in corr_words):
        return {"kind": "correlation", "reason": "question asks about association between variables"}
    if res.get("groups"):
        return {"kind": "group_comparison", "reason": "grouping structure present; between-group contrast is the most decision-relevant summary"}
    if res.get("correlations", {}).get("top"):
        return {"kind": "correlation", "reason": "no grouping variable; association is the available contrast"}
    return {"kind": "descriptive", "reason": "no usable contrast; report distribution only"}
