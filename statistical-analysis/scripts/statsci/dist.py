"""Distribution functions implemented with the Python standard library only.

Every function here is a numerical primitive used by the inference module.  The
module deliberately avoids numpy/scipy so that the whole Skill runs in a bare
Python 3.8+ container; when SciPy happens to be installed the caller may use it
for a cross-check (see statsci.infer.normality_test).

References for the algorithms:
  * Numerical Recipes 3rd ed., section 6.2 (incomplete gamma) and 6.4 (incomplete beta)
  * Abramowitz & Stegun 26.2.23 (normal CDF), Acklam's inverse normal
  * D'Agostino & Pearson (1973) K^2 normality test, formulas as in scipy.stats.normaltest
"""

from __future__ import annotations

import math
from typing import Iterable, List, Sequence, Tuple

_EPS = 3.0e-16
_FPMIN = 1.0e-300


# ---------------------------------------------------------------- normal ----

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_sf(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam + one Halley refinement)."""
    if not 0.0 < p < 1.0:
        raise ValueError("norm_ppf requires 0 < p < 1")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    elif p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    else:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    # Halley step sharpens the tail accuracy.
    e = norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(0.5 * x * x)
    return x - u / (1.0 + 0.5 * x * u)


# ------------------------------------------------- incomplete gamma/beta ----

def _gser(a: float, x: float) -> float:
    gln = math.lgamma(a)
    ap = a
    total = 1.0 / a
    delta = total
    for _ in range(1000):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * _EPS:
            break
    return total * math.exp(-x + a * math.log(x) - gln)


def _gcf(a: float, x: float) -> float:
    gln = math.lgamma(a)
    b = x + 1.0 - a
    c = 1.0 / _FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = b + an / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


def gammp(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x)."""
    if x < 0.0 or a <= 0.0:
        raise ValueError("gammp domain error")
    if x == 0.0:
        return 0.0
    if x < a + 1.0:
        return _gser(a, x)
    return 1.0 - _gcf(a, x)


def gammq(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x)."""
    if x < 0.0 or a <= 0.0:
        raise ValueError("gammq domain error")
    if x == 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gser(a, x)
    return _gcf(a, x)


def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, 1000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


def betai(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


# ---------------------------------------------------------- t / chi2 / F ----

def t_cdf(t: float, df: float) -> float:
    if df <= 0:
        raise ValueError("t_cdf requires df > 0")
    x = df / (df + t * t)
    tail = 0.5 * betai(df / 2.0, 0.5, x)
    return 1.0 - tail if t > 0 else tail


def t_sf(t: float, df: float) -> float:
    return 1.0 - t_cdf(t, df) if t < 0 else 0.5 * betai(df / 2.0, 0.5, df / (df + t * t))


def t_two_sided_p(t: float, df: float) -> float:
    if df <= 0:
        return float("nan")
    return betai(df / 2.0, 0.5, df / (df + t * t))


def t_ppf(p: float, df: float) -> float:
    """Inverse t CDF by bisection (robust for the df range used here)."""
    if not 0.0 < p < 1.0:
        raise ValueError("t_ppf requires 0 < p < 1")
    if p == 0.5:
        return 0.0
    lo, hi = -1.0e4, 1.0e4
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-10:
            break
    return 0.5 * (lo + hi)


def chi2_cdf(x: float, df: float) -> float:
    if x <= 0:
        return 0.0
    return gammp(df / 2.0, x / 2.0)


def chi2_sf(x: float, df: float) -> float:
    if x <= 0:
        return 1.0
    return gammq(df / 2.0, x / 2.0)


def f_cdf(x: float, df1: float, df2: float) -> float:
    if x <= 0:
        return 0.0
    return betai(df1 / 2.0, df2 / 2.0, df1 * x / (df1 * x + df2))


def f_sf(x: float, df1: float, df2: float) -> float:
    if x <= 0:
        return 1.0
    return betai(df2 / 2.0, df1 / 2.0, df2 / (df1 * x + df2))


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact p for a 2x2 table (sum of tables no more likely)."""
    from math import comb

    n = a + b + c + d
    r1, c1 = a + b, a + c
    obs = comb(r1, a) * comb(n - r1, c1 - a)
    total = comb(n, c1)
    lo = max(0, c1 - (n - r1))
    hi = min(r1, c1)
    p = 0.0
    for x in range(lo, hi + 1):
        px = comb(r1, x) * comb(n - r1, c1 - x)
        if px <= obs * (1.0 + 1e-7):
            p += px
    return min(1.0, p / total)


# --------------------------------------------------------- rank helpers ----

def ranks(values: Sequence[float]) -> Tuple[List[float], List[int]]:
    """Average ranks (1-based) and tie-group sizes."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    ties: List[int] = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return out, ties


# --------------------------------------------------------- descriptives ----

def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def variance(xs: Sequence[float], ddof: int = 1) -> float:
    n = len(xs)
    if n - ddof <= 0:
        return float("nan")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def sd(xs: Sequence[float], ddof: int = 1) -> float:
    v = variance(xs, ddof)
    return math.sqrt(v) if v == v and v >= 0 else float("nan")


def quantile(xs: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (Hyndman-Fan type 7, same as R/numpy default)."""
    if not xs:
        return float("nan")
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    h = (len(s) - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def skewness(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    m = mean(xs)
    s = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if s == 0:
        return 0.0
    g1 = sum((x - m) ** 3 for x in xs) / n / s ** 3
    return g1 * math.sqrt(n * (n - 1)) / (n - 2)


def kurtosis_excess(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 4:
        return float("nan")
    m = mean(xs)
    s2 = sum((x - m) ** 2 for x in xs) / n
    if s2 == 0:
        return 0.0
    g2 = sum((x - m) ** 4 for x in xs) / n / s2 ** 2 - 3.0
    return ((n - 1) / ((n - 2) * (n - 3))) * ((n + 1) * g2 + 6.0)


# ------------------------------------------------------------ normality ----

def dagostino_pearson(xs: Sequence[float]) -> Tuple[float, float, str]:
    """D'Agostino-Pearson K^2 test. Returns (statistic, p, note)."""
    n = len(xs)
    if n < 8:
        return float("nan"), float("nan"), "n<8: normality not testable"
    z1 = float("nan")
    g1 = skewness(xs)
    y = g1 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = 3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3) / \
        ((n - 2) * (n + 5) * (n + 7) * (n + 9))
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    delta = 1.0 / math.sqrt(0.5 * math.log(w2))
    alpha = math.sqrt(2.0 / (w2 - 1.0))
    z1 = delta * math.asinh(y / alpha)
    if n < 20:
        return z1 * z1, chi2_sf(z1 * z1, 1), "n<20: skewness-only variant"
    g2 = kurtosis_excess(xs)
    e = 3.0 * (n - 1) / (n + 1)
    v = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (g2 - e) / math.sqrt(v)
    sb1 = 6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9)) * \
        math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3)))
    a = 6.0 + 8.0 / sb1 * (2.0 / sb1 + math.sqrt(1.0 + 4.0 / (sb1 * sb1)))
    z2 = ((1.0 - 2.0 / (9.0 * a)) -
          ((1.0 - 2.0 / a) / (1.0 + x * math.sqrt(2.0 / (a - 4.0)))) ** (1.0 / 3.0)) / \
        math.sqrt(2.0 / (9.0 * a))
    k2 = z1 * z1 + z2 * z2
    return k2, chi2_sf(k2, 2), "D'Agostino-Pearson K^2"


def jarque_bera(xs: Sequence[float]) -> Tuple[float, float, str]:
    n = len(xs)
    if n < 8:
        return float("nan"), float("nan"), "n<8"
    s, k = skewness(xs), kurtosis_excess(xs)
    jb = n / 6.0 * (s * s + k * k / 4.0)
    return jb, chi2_sf(jb, 2), "Jarque-Bera"


# ------------------------------------------------------------- bootstrap ----

def bootstrap_ci(values: Sequence[float], stat_fn, reps: int = 2000, alpha: float = 0.05,
                 rng=None) -> Tuple[float, float]:
    """Percentile bootstrap CI of stat_fn(sample)."""
    import random
    rng = rng or random.Random(20240117)
    n = len(values)
    if n < 3:
        return float("nan"), float("nan")
    stats = []
    for _ in range(reps):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        try:
            v = stat_fn(sample)
        except Exception:
            continue
        if v == v and v not in (float("inf"), float("-inf")):
            stats.append(v)
    if len(stats) < max(50, reps // 10):
        return float("nan"), float("nan")
    stats.sort()
    lo = stats[int(math.floor((alpha / 2) * len(stats)))]
    hi = stats[int(math.ceil((1 - alpha / 2) * len(stats))) - 1]
    return lo, hi
