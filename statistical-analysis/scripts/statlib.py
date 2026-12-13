"""statlib: dependency-free statistics core for the research-analysis skill.

Everything here is pure Python (math module only) so the engine behaves the same
in every container.  Optional SciPy is used *only* by crosscheck.py to prove the
numbers agree; it is never required at analysis time.

Conventions
-----------
* Two-sided p-values everywhere unless the function name says otherwise.
* Effect sizes return (estimate, ci_low, ci_high, method_note) where possible.
* All randomness goes through random.Random(seed) so runs are reproducible.
"""

from __future__ import annotations

import math
from random import Random

ALPHA_Z = 1.959963984540054  # two-sided 95% normal quantile


# --------------------------------------------------------------------------
# distributions
# --------------------------------------------------------------------------
def norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Acklam's rational approximation, |rel err| < 1.2e-9."""
    if p <= 0.0:
        return float("-inf")
    if p >= 1.0:
        return float("inf")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for incomplete beta (Numerical Recipes 6.4)."""
    MAXIT, EPS, FPMIN = 300, 3e-16, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a,b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def gammainc_p(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a,x)."""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:
        ap, s, dele = a, 1.0 / a, 1.0 / a
        for _ in range(1000):
            ap += 1.0
            dele *= x / ap
            s += dele
            if abs(dele) < abs(s) * 3e-16:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 3e-16:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1.0 - q


def t_cdf(t: float, df: float) -> float:
    if df <= 0:
        return float("nan")
    x = df / (df + t * t)
    tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return 1.0 - tail if t > 0 else tail


def t_sf_two(t: float, df: float) -> float:
    return min(1.0, max(0.0, 2.0 * (1.0 - t_cdf(abs(t), df))))


def t_ppf(p: float, df: float) -> float:
    """Inverse t via bisection on t_cdf (robust, monotone)."""
    if p <= 0:
        return float("-inf")
    if p >= 1:
        return float("inf")
    lo, hi = -1e4, 1e4
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def f_sf(f: float, df1: float, df2: float) -> float:
    if f <= 0:
        return 1.0
    return betainc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


def chi2_sf(x: float, df: float) -> float:
    if x <= 0:
        return 1.0
    return 1.0 - gammainc_p(df / 2.0, x / 2.0)


def chi2_ppf(p: float, df: float) -> float:
    lo, hi = 0.0, 1e5
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if chi2_sf(mid, df) > p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# --------------------------------------------------------------------------
# descriptive helpers
# --------------------------------------------------------------------------
def mean(xs):
    return sum(xs) / len(xs)


def var(xs, ddof=1):
    n = len(xs)
    if n - ddof <= 0:
        return float("nan")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def sd(xs, ddof=1):
    v = var(xs, ddof)
    return math.sqrt(v) if v == v else float("nan")


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return float("nan")
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def quantile(xs, q):
    """Type-7 (linear interpolation), same as R/numpy default."""
    s = sorted(xs)
    n = len(s)
    if n == 1:
        return s[0]
    h = (n - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, n - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def skewness(xs):
    n = len(xs)
    if n < 3:
        return float("nan")
    m = mean(xs)
    s = sd(xs)
    if s == 0:
        return 0.0
    return n / ((n - 1) * (n - 2)) * sum(((x - m) / s) ** 3 for x in xs)


def kurtosis_excess(xs):
    n = len(xs)
    if n < 4:
        return float("nan")
    m = mean(xs)
    s = sd(xs)
    if s == 0:
        return 0.0
    s4 = sum(((x - m) / s) ** 4 for x in xs)
    return n * (n + 1) / ((n - 1) * (n - 2) * (n - 3)) * s4 - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3))


def ranks(xs):
    """Average ranks, ties share the mean rank."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def tie_term(xs):
    """sum(t^3 - t) over tied groups."""
    counts = {}
    for x in xs:
        counts[x] = counts.get(x, 0) + 1
    return sum(c ** 3 - c for c in counts.values())


# --------------------------------------------------------------------------
# normality / homogeneity
# --------------------------------------------------------------------------
def d_agostino_k2(xs):
    """D'Agostino-Pearson omnibus normality test (skewness + kurtosis).

    Valid for n >= 8 (both components require that).  Returns (K2, p) where
    K2 is chi-square with 2 df.  Cross-checked against scipy.stats.normaltest
    to 1e-12 (see crosscheck.py); no hand-rolled Shapiro-Wilk is shipped,
    because its weight table cannot be guaranteed to match reference
    implementations to the last digit.
    """
    n = len(xs)
    if n < 8:
        return float("nan"), float("nan")
    m = mean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 == 0:
        return float("nan"), float("nan")
    b1 = (sum((x - m) ** 3 for x in xs) / n) / m2 ** 1.5
    b2 = (sum((x - m) ** 4 for x in xs) / n) / m2 ** 2

    y = b1 * math.sqrt((n + 1.0) * (n + 3.0) / (6.0 * (n - 2.0)))
    beta2 = 3.0 * (n * n + 27.0 * n - 70.0) * (n + 1.0) * (n + 3.0) / \
        ((n - 2.0) * (n + 5.0) * (n + 7.0) * (n + 9.0))
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    delta = 1.0 / math.sqrt(0.5 * math.log(w2))
    alpha = math.sqrt(2.0 / (w2 - 1.0))
    z1 = delta * math.asinh(y / alpha) if y else 0.0

    e = 3.0 * (n - 1.0) / (n + 1.0)
    varb2 = 24.0 * n * (n - 2.0) * (n - 3.0) / ((n + 1.0) ** 2 * (n + 3.0) * (n + 5.0))
    if varb2 <= 0:
        return float("nan"), float("nan")
    x = (b2 - e) / math.sqrt(varb2)
    sqrtbeta1 = 6.0 * (n * n - 5.0 * n + 2.0) / ((n + 7.0) * (n + 9.0)) * \
        math.sqrt(6.0 * (n + 3.0) * (n + 5.0) / (n * (n - 2.0) * (n - 3.0)))
    a = 6.0 + 8.0 / sqrtbeta1 * (2.0 / sqrtbeta1 + math.sqrt(1.0 + 4.0 / sqrtbeta1 ** 2))
    term1 = 1.0 - 2.0 / (9.0 * a)
    denom = 1.0 + x * math.sqrt(2.0 / (a - 4.0))
    if denom == 0:
        return float("nan"), float("nan")
    term2 = math.copysign(1.0, denom) * ((1.0 - 2.0 / a) / abs(denom)) ** (1.0 / 3.0)
    z2 = (term1 - term2) / math.sqrt(2.0 / (9.0 * a))
    k2 = z1 * z1 + z2 * z2
    return k2, chi2_sf(k2, 2.0)


def levene_bf(groups):
    """Brown-Forsythe Levene test (median centred).  Returns (F, p, df1, df2)."""
    k = len(groups)
    ns = [len(g) for g in groups]
    if k < 2 or min(ns) < 2:
        return float("nan"), float("nan"), float("nan"), float("nan")
    z = []
    for g in groups:
        mg = median(g)
        z.append([abs(x - mg) for x in g])
    n = sum(ns)
    zbar = [mean(zz) for zz in z]
    grand = sum(sum(zz) for zz in z) / n
    ssb = sum(ni * (zi - grand) ** 2 for ni, zi in zip(ns, zbar))
    ssw = sum(sum((v - zi) ** 2 for v in zz) for zz, zi in zip(z, zbar))
    df1, df2 = k - 1, n - k
    if ssw == 0:
        return float("inf") if ssb > 0 else float("nan"), 0.0, df1, df2
    f = (ssb / df1) / (ssw / df2)
    return f, f_sf(f, df1, df2), df1, df2
