"""Figure selection: from data shape and analysis intent to a justified figure plan.

The rule table is data, not prose: each rule states when it applies, what it recommends, what
it rejects and why. `plan()` returns the chosen figure plus the alternatives that were ruled
out, so the report can show the reasoning rather than only the result.
"""
import math

import palette

# intent -> (applies when, chart, why, rejected[(chart, reason)])
RULES = [
    ("trend", "time",
     "line_series",
     "Position encodes time and a connected line encodes order; that is the only encoding in "
     "which a reader sees rate of change directly.",
     [("bar", "bars imply discrete categories and hide the continuity between time points"),
      ("pie", "a pie cannot show direction or rate of change")]),
    ("composition", "categorical",
     "stacked_bar",
     "A 100% stacked bar keeps every part on a common length scale, so parts can be compared "
     "within and across categories.",
     [("pie", "angles are judged worse than lengths and a pie fails beyond ~5 slices"),
      ("stacked_area", "area compounds the reading error and hides small parts")]),
    ("relationship", "numeric_pair",
     "scatter_fit",
     "Two continuous variables need position on both axes; the fitted line and its confidence "
     "band show the trend and the uncertainty of the mean response.",
     [("line", "connecting unordered observations invents an order that the data do not have"),
      ("dual_axis", "two y axes let the author choose any apparent crossing point")]),
    ("multivariate", "numeric_many",
     "correlation_heatmap",
     "More than ~6 numeric variables cannot be read as a scatter matrix at column width; a "
     "matrix with a labelled colour bar keeps every pairwise value addressable.",
     [("radar", "radar area scales with the arbitrary axis order and exaggerates differences"),
      ("scatter_matrix", "panels become smaller than the minimum readable marker size")]),
    ("distribution", "numeric_single",
     "histogram",
     "A histogram shows shape, spread and skew; the bin width is stated so the reader can judge "
     "the smoothing.",
     [("bar", "a bar of the mean hides the distribution entirely"),
      ("pie", "a continuous variable has no parts")]),
    ("comparison", "group_numeric",
     "box_strip",
     "Grouped continuous data need both the summary (median, IQR) and the raw points, because "
     "at small n the box alone can mislead.",
     [("bar_mean", "a mean bar with no spread hides overlap between groups"),
      ("pie", "a pie cannot represent a continuous outcome")]),
    ("comparison", "two_categorical",
     "grouped_bar",
     "Two categorical factors with a numeric outcome are read most accurately as grouped "
     "lengths, with the second factor as colour and a shared zero baseline.",
     [("line", "categorical factors have no order to connect"),
      ("heatmap", "a 2 x k table is small enough that a matrix wastes the resolution")]),
    ("counts", "categorical_single",
     "sorted_bar",
     "One categorical variable is a ranking question: sort by count and use horizontal bars so "
     "long labels stay readable.",
     [("pie", "rank comparison by angle is inaccurate, and labels collide"),
      ("wordcloud", "area and position are arbitrary, so values cannot be read back")]),
]


def detect_intent(task_text):
    t = (task_text or "").lower()
    table = [
        ("trend", ["trend", "over time", "time series", "趋势", "随时间", "时间序列", "变化趋势"]),
        ("composition", ["composition", "proportion", "share", "构成", "占比", "比例", "组成"]),
        ("relationship", ["relationship", "correlat", "associat", "predict", "相关", "关系", "预测", "回归"]),
        ("multivariate", ["multivariate", "multi-dimensional", "多维", "多个指标", "综合"]),
        ("comparison", ["compare", "compar", "differ", "difference", "between group", "比较",
                        "差异", "组间", "区别", "对比"]),
        ("distribution", ["distribution", "spread", "histogram", "分布", "离散", "直方图"]),
    ]
    for intent, keys in table:
        if any(k in t for k in keys):
            return intent
    return None


def profile_columns(rows, numeric, categorical, datetimes):
    return {"n": len(rows), "numeric": numeric, "categorical": categorical,
            "datetime": datetimes}


def choose(intent, prof, rules=None):
    """Return (chart, rule) for the intent and data shape, or a fallback with a reason."""
    rules = rules or RULES
    n_num = len(prof["numeric"])
    n_cat = len(prof["categorical"])
    has_time = bool(prof["datetime"])
    if has_time and intent in (None, "trend"):
        intent = "trend"
    if intent == "trend" and not has_time:
        intent = "comparison" if n_cat and n_num else "relationship"
    if intent == "comparison" and n_cat >= 2 and n_num == 0:
        intent = "counts"
    if intent == "comparison" and n_cat == 0:
        intent = "relationship" if n_num >= 2 else "distribution"
    if intent == "relationship" and n_num < 2:
        intent = "distribution" if n_num == 1 else "counts"
    if intent == "multivariate" and n_num < 3:
        intent = "relationship" if n_num >= 2 else "distribution"
    if intent == "distribution" and n_num == 0:
        intent = "counts"
    if intent in (None, ""):
        intent = ("comparison" if n_cat >= 1 and n_num >= 1 else
                  "relationship" if n_num >= 2 else
                  "distribution" if n_num == 1 else "counts")

    shape = ("time" if intent == "trend" else
             "numeric_many" if intent == "multivariate" else
             "numeric_pair" if intent == "relationship" else
             "numeric_single" if intent == "distribution" else
             "group_numeric" if intent == "comparison" else
             "categorical_single")
    for it, sh, chart, why, rejected in rules:
        if it == intent and sh == shape:
            return {"intent": intent, "shape": shape, "chart": chart, "why": why,
                    "rejected": [{"chart": c, "reason": r} for c, r in rejected],
                    "fallback": False}
    return {"intent": intent, "shape": shape, "chart": "descriptive_table", "why":
            "No chart rule matched this data shape; the run reports the table instead of "
            "forcing an unsuitable chart.", "rejected": [], "fallback": True}


def encoding_plan(chart, n_groups, max_legend=8):
    """Which visual channel carries which variable, and what happens when categories overflow."""
    plan = {"x": "primary variable", "y": "measured value", "color": None, "shape": None,
            "facet": None, "size": None, "notes": []}
    if chart in ("box_strip", "bar_mean", "bar_ci", "sorted_bar"):
        plan.update({"x": "category", "y": "value (length from zero)"})
        if n_groups > max_legend:
            plan["facet"] = "category"
            plan["notes"].append(f"{n_groups} categories exceed the {max_legend}-colour limit; "
                                 "categories are faceted instead of colour-coded")
    elif chart in ("scatter_fit", "line_series"):
        plan.update({"x": "first variable", "y": "second variable"})
        if n_groups > 1:
            plan["color"] = "series"
            plan["shape"] = "series (second redundant channel)"
        if n_groups > max_legend:
            plan["facet"] = "series"
            plan["notes"].append("series count exceeds the palette limit; faceted")
    elif chart == "grouped_bar":
        plan.update({"x": "first factor", "y": "value (length from zero)", "color": "second factor"})
        if n_groups > max_legend:
            plan["facet"] = "second factor"
            plan["notes"].append("second factor faceted rather than colour-coded")
    elif chart == "correlation_heatmap":
        plan.update({"x": "variable", "y": "variable", "color": "correlation (diverging)",
                     "notes": ["diverging ramp centred at 0 so sign is visible without a legend"]})
    elif chart in ("histogram", "ecdf"):
        plan.update({"x": "value", "y": "count", "notes": ["bin width stated in the caption"]})
    elif chart == "stacked_bar":
        plan.update({"x": "share of total (0-100%)", "y": "category", "color": "part"})
    plan["max_legend"] = max_legend
    plan["palette"] = "Okabe-Ito, checked for deuteranopia, protanopia, tritanopia and grayscale"
    return plan


def color_assignment(n, mode="okabe"):
    cols = palette.palette(n, mode)
    return {"colors": cols, "separability": palette.separability(cols)}


def log_needed(values, ratio=100.0):
    pos = [v for v in values if v > 0]
    if len(pos) < 2:
        return False
    return (max(pos) / min(pos)) >= ratio


def category_limit(labels, total=12):
    """Too many categories for one legend; returns (ok, suggestion)."""
    if len(labels) <= total:
        return True, None
    return False, (f"{len(labels)} categories exceed {total}; keep the largest 8 and pool the "
                   f"rest as 'other', or facet")
