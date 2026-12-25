#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""statlib.py — 纯标准库统计内核（零第三方依赖；有 scipy 时仅作对拍）。

包含：
  1. 分布函数：正态 CDF/PPF、t 分布双尾 p 与 PPF、F 分布 p 与 PPF、卡方 p 与 PPF
     （不完全 Beta 连分式 + 不完全 Gamma 级数/连分式，精度 ~1e-12）。
  2. 描述统计：均值/样本方差/标准差/分位数(线性插值)/偏度/峰度/中位数。
  3. 正态性：D'Agostino-Pearson K²、Jarque-Bera；scipy 可用时附 Shapiro-Wilk。
  4. 方差齐性：Levene（均值/中位数中心，Brown-Forsythe）、Bartlett。
  5. 检验：独立样本 t（等方差/ Welch）、配对 t、Mann-Whitney U（含精确 p/正态近似）、
     Wilcoxon 符号秩（含精确 p/正态近似）、单因素 ANOVA、Welch ANOVA、Kruskal-Wallis、
     卡方独立性（含 Fisher 精确 2x2）、Pearson/Spearman 相关。
  6. 效应量：Cohen's d / Hedges' g（含 CI）、rank-biserial、Cliff's delta、
     eta²/omega²、epsilon²(rank)、Cramér's V、r²。
  7. 置信区间：均值、均值差、配对差、相关系数（Fisher z）；确定性 bootstrap（固定种子）。
  8. 多元/一元 OLS：系数、SE、t、p、CI、R²、调整 R²、F 检验、残差统计。

约定：所有 p 值为双尾（相关/t/F/卡方均为右尾）；返回 dict 带 method 名与 alpha。
本模块不读写文件、不写 result.json。数值口径在各函数 docstring 里写明。
"""
from __future__ import annotations

import math
import random

EPS = 1e-15
Z_975 = 1.959963984540054


# ---------------------------------------------------------------- 基础分布
def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def norm_ppf(p):
    """标准正态分位数（Acklam 公式，|误差| < 1e-9）。"""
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
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def _betacf(a, b, x):
    MAXIT, FPMIN = 300, 1e-300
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
        if abs(de - 1.0) < 3e-14:
            break
    return h


def betai(a, b, x):
    """正则化不完全 Beta 函数 I_x(a,b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    bt = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _gser(a, x):
    """不完全 Gamma 级数（P(a,x)），Numerical Recipes gser。"""
    if x <= 0.0:
        return 0.0
    ap = a
    summ = 1.0 / a
    de = summ
    for _ in range(1, 500):
        ap += 1.0
        de *= x / ap
        summ += de
        if abs(de) < abs(summ) * 1e-15:
            break
    return summ * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    """不完全 Gamma 连分式（Q(a,x)），Numerical Recipes gcf。"""
    FPMIN = 1e-300
    b = x + 1.0 - a
    c = 1.0 / FPMIN
    d = 1.0 / b if abs(b) > FPMIN else 1.0 / FPMIN
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < FPMIN:
            d = FPMIN
        c = b + an / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_p(a, x):
    """正则化下不完全 Gamma P(a,x)=γ(a,x)/Γ(a)。"""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:
        return _gser(a, x)
    return 1.0 - _gcf(a, x)


def chi2_sf(x, df):
    if df <= 0 or x <= 0:
        return 1.0 if x <= 0 else 0.0
    return max(0.0, min(1.0, 1.0 - gamma_p(df / 2.0, x / 2.0)))


def chi2_cdf(x, df):
    return 1.0 - chi2_sf(x, df)


def t_sf_two(t, df):
    """t 分布双尾 p。"""
    if df <= 0:
        return float("nan")
    if not _finite(t):
        return 0.0
    x = df / (df + t * t)
    return max(0.0, min(1.0, betai(df / 2.0, 0.5, x)))


def t_cdf(t, df):
    return 1.0 - t_sf_two(t, df) / 2.0


def f_sf(f, df1, df2):
    if df1 <= 0 or df2 <= 0:
        return float("nan")
    if f <= 0:
        return 1.0
    if not _finite(f):
        return 0.0
    return max(0.0, min(1.0, betai(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))))


def _bisect(fn, lo, hi, iters=200):
    flo = fn(lo)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        fm = fn(mid)
        if (fm <= 0) == (flo <= 0):
            lo, flo = mid, fm
        else:
            hi = mid
        if hi - lo < 1e-12 * max(1.0, abs(mid)):
            break
    return 0.5 * (lo + hi)


def t_ppf(p, df):
    """t 分布分位数（0<p<1）；利用双尾 p 单调性二分求根，误差 < 1e-10。"""
    if p <= 0.0:
        return float("-inf")
    if p >= 1.0:
        return float("inf")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    target = 2.0 * (1.0 - p)
    return _bisect(lambda t: t_sf_two(t, df) - target, 0.0, 1e7)


def f_ppf(p, df1, df2):
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return float("inf")
    return _bisect(lambda f: f_sf(f, df1, df2) - (1.0 - p), 0.0, 1e9)


def chi2_ppf(p, df):
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return float("inf")
    return _bisect(lambda x: chi2_sf(x, df) - (1.0 - p), 0.0, 1e9)


def _finite(x):
    try:
        return not (math.isnan(x) or math.isinf(x))
    except Exception:
        return False


# ---------------------------------------------------------------- 描述统计
def mean(xs):
    return math.fsum(xs) / float(len(xs)) if xs else float("nan")


def variance(xs):
    """样本方差（ddof=1，与 R var / numpy var(ddof=1) / statistics.variance 一致）。"""
    n = len(xs)
    if n < 2:
        return float("nan")
    m = mean(xs)
    return math.fsum((x - m) ** 2 for x in xs) / float(n - 1)


def sd(xs):
    v = variance(xs)
    return math.sqrt(v) if v == v else float("nan")


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return float("nan")
    return s[n // 2] if n % 2 == 1 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def quantile(xs, p):
    """线性插值分位数（与 numpy.percentile 默认 linear / R type 7 一致）。"""
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return float("nan")
    if n == 1:
        return s[0]
    h = (n - 1) * p
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    frac = h - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def skewness(xs):
    """偏度 g1（总体矩口径，与 scipy.stats.skew(bias=True) / pandas default 一致）。"""
    n = len(xs)
    if n < 3:
        return float("nan")
    m = mean(xs)
    m2 = math.fsum((x - m) ** 2 for x in xs) / n
    m3 = math.fsum((x - m) ** 3 for x in xs) / n
    if m2 <= 0:
        return 0.0
    return m3 / (m2 ** 1.5)


def kurtosis_excess(xs):
    """超额峰度 g2（总体矩口径，与 scipy.stats.kurtosis(fisher=True,bias=True) 一致）。"""
    n = len(xs)
    if n < 4:
        return float("nan")
    m = mean(xs)
    m2 = math.fsum((x - m) ** 2 for x in xs) / n
    m4 = math.fsum((x - m) ** 4 for x in xs) / n
    if m2 <= 0:
        return 0.0
    return m4 / (m2 * m2) - 3.0


def describe(xs, alpha=0.05):
    """单变量描述统计（含均值 t 区间、中位数、IQR、异常分位）。"""
    n = len(xs)
    out = {"n": n, "mean": _r(mean(xs)), "sd": _r(sd(xs)), "variance": _r(variance(xs)),
           "se": None, "median": _r(median(xs)), "min": _r(min(xs)) if xs else None,
           "max": _r(max(xs)) if xs else None, "q1": _r(quantile(xs, 0.25)) if xs else None,
           "q3": _r(quantile(xs, 0.75)) if xs else None, "iqr": None,
           "skewness": _r(skewness(xs)), "kurtosis_excess": _r(kurtosis_excess(xs)),
           "ci_mean": None, "alpha": alpha}
    if n >= 1:
        try:
            out["iqr"] = _r(quantile(xs, 0.75) - quantile(xs, 0.25))
        except Exception:
            pass
    if n >= 2:
        se = sd(xs) / math.sqrt(n)
        out["se"] = _r(se)
        if se > 0:
            tc = t_ppf(1.0 - alpha / 2.0, n - 1)
            m = mean(xs)
            out["ci_mean"] = {"level": 1.0 - alpha, "method": "t_interval",
                              "low": _r(m - tc * se), "high": _r(m + tc * se),
                              "df": n - 1, "t_crit": _r(tc)}
    return out


def _r(x, digits=6):
    """数值统一保留 6 位有效数字（None/NaN/Inf 原样）。"""
    if x is None:
        return None
    try:
        if isinstance(x, bool):
            return x
        if math.isnan(x) or math.isinf(x):
            return None
        if x == 0:
            return 0.0
        return float(format(float(x), ".6g"))
    except Exception:
        return x


# ---------------------------------------------------------------- 正态性
def dagostino_pearson(xs):
    """D'Agostino-Pearson omnibus K²（基于样本偏度/峰度，n≥8），df=2。"""
    n = len(xs)
    if n < 8:
        return {"ok": False, "method": "dagostino_pearson", "reason": "n_lt_8"}
    s = skewness(xs)
    k = kurtosis_excess(xs)
    if not (_finite(s) and _finite(k)):
        return {"ok": False, "method": "dagostino_pearson", "reason": "undefined_moments"}
    # 偏度 Z1（D'Agostino 1970）
    y = s * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = 3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3) / \
        ((n - 2) * (n + 5) * (n + 7) * (n + 9))
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    delta = 1.0 / math.sqrt(math.log(math.sqrt(w2))) if w2 > 1 else float("nan")
    if w2 <= 1.0 or not _finite(delta):
        z1 = float("nan")
    else:
        alpha = math.sqrt(2.0 / (w2 - 1.0))
        if alpha == 0 or not _finite(alpha):
            z1 = float("nan")
        else:
            t = y / alpha
            z1 = delta * math.log(t + math.sqrt(t * t + 1.0))
    # 峰度 Z2（Anscombe-Glynn 1983）
    e = 3.0 * (n - 1) / (n + 1)
    v = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    xk = (k + 3.0 - e) / math.sqrt(v)
    sb1 = 6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9)) * \
        math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3)))
    a = 6.0 + 8.0 / sb1 * (2.0 / sb1 + math.sqrt(1.0 + 4.0 / (sb1 * sb1)))
    term = (1.0 - 2.0 / a) / (1.0 + xk * math.sqrt(2.0 / (a - 4.0)))
    if not _finite(term) or term <= 0:
        z2 = float("nan")
    else:
        z2 = ((1.0 - 2.0 / (9.0 * a)) - term ** (1.0 / 3.0)) / math.sqrt(2.0 / (9.0 * a))
    if not (_finite(z1) and _finite(z2)):
        return {"ok": False, "method": "dagostino_pearson", "reason": "degenerate"}
    k2 = z1 * z1 + z2 * z2
    return {"ok": True, "method": "dagostino_pearson", "statistic": _r(k2), "df": 2,
            "p": _r(chi2_sf(k2, 2)), "skew_z": _r(z1), "kurt_z": _r(z2)}


def jarque_bera(xs):
    n = len(xs)
    if n < 4:
        return {"ok": False, "method": "jarque_bera", "reason": "n_lt_4"}
    s = skewness(xs)
    k = kurtosis_excess(xs)
    if not (_finite(s) and _finite(k)):
        return {"ok": False, "method": "jarque_bera", "reason": "degenerate"}
    jb = n / 6.0 * (s * s + k * k / 4.0)
    return {"ok": True, "method": "jarque_bera", "statistic": _r(jb), "df": 2,
            "p": _r(chi2_sf(jb, 2))}


def normality(xs, alpha=0.05):
    """正态性检验：优先 scipy Shapiro-Wilk（若环境装有 scipy），否则 D'Agostino-Pearson（n≥8）。
    返回 {ok, method, statistic, p, alpha, normal_at_alpha, reason}。"""
    n = len(xs)
    res = {"ok": False, "method": None, "statistic": None, "p": None, "n": n, "alpha": alpha,
           "normal_at_alpha": None, "secondary": None, "reason": None}
    try:
        uniq = len(set(xs))
    except Exception:
        uniq = n
    if n < 3 or uniq < 2:
        res["reason"] = "n_lt_3_or_constant"
        return res
    # scipy Shapiro-Wilk（可选，仅对拍/增强）
    try:
        from scipy import stats as _sps  # type: ignore
        if 3 <= n <= 5000:
            w, p = _sps.shapiro(xs)
            res.update({"ok": True, "method": "shapiro_wilk(scipy)", "statistic": _r(float(w)),
                        "p": _r(float(p)), "normal_at_alpha": bool(float(p) >= alpha)})
    except Exception:
        pass
    if not res["ok"]:
        dp = dagostino_pearson(xs)
        if dp.get("ok"):
            res.update({"ok": True, "method": "dagostino_pearson", "statistic": dp["statistic"],
                        "p": dp["p"], "normal_at_alpha": bool(dp["p"] >= alpha), "df": 2})
        else:
            res["reason"] = dp.get("reason") or "not_assessable"
    jb = jarque_bera(xs)
    if jb.get("ok"):
        res["secondary"] = {"method": "jarque_bera", "statistic": jb["statistic"], "p": jb["p"],
                            "normal_at_alpha": bool(jb["p"] >= alpha)}
    return res


# ---------------------------------------------------------------- 方差齐性
def _anova_core(groups):
    k = len(groups)
    allx = [x for g in groups for x in g]
    n = len(allx)
    gm = mean(allx)
    ssb = math.fsum(len(g) * (mean(g) - gm) ** 2 for g in groups)
    ssw = math.fsum(math.fsum((x - mean(g)) ** 2 for x in g) for g in groups)
    df1, df2 = k - 1, n - k
    msb = ssb / df1 if df1 > 0 else float("nan")
    msw = ssw / df2 if df2 > 0 else float("nan")
    f = msb / msw if (msw and msw > 0) else float("nan")
    return {"ssb": ssb, "ssw": ssw, "sst": ssb + ssw, "df1": df1, "df2": df2,
            "msb": msb, "msw": msw, "f": f, "grand_mean": gm, "n": n, "k": k}


def levene(groups, center="median"):
    """Levene 方差齐性检验：对 |x_ij - center_j| 做单因素 ANOVA。
    center='median' 即 Brown-Forsythe（默认，对非正态更稳健）；'mean' 为经典 Levene。"""
    if len(groups) < 2 or any(len(g) < 2 for g in groups):
        return {"ok": False, "method": "levene_" + center, "reason": "need>=2_groups_each_n>=2"}
    z = []
    for g in groups:
        c = median(g) if center == "median" else mean(g)
        z.append([abs(x - c) for x in g])
    core = _anova_core(z)
    if not _finite(core["f"]):
        return {"ok": False, "method": "levene_" + center, "reason": "zero_within_variance"}
    p = f_sf(core["f"], core["df1"], core["df2"])
    return {"ok": True, "method": "levene_" + ("median(brown_forsythe)" if center == "median" else "mean"),
            "statistic": _r(core["f"]), "df1": core["df1"], "df2": core["df2"], "p": _r(p),
            "equal_variance_at_alpha": None, "_p_raw": p}


def bartlett(groups):
    if len(groups) < 2 or any(len(g) < 2 for g in groups):
        return {"ok": False, "method": "bartlett", "reason": "need>=2_groups_each_n>=2"}
    k = len(groups)
    ns = [len(g) for g in groups]
    vs = [variance(g) for g in groups]
    if any(v <= 0 or not _finite(v) for v in vs):
        return {"ok": False, "method": "bartlett", "reason": "zero_or_undefined_group_variance"}
    n = sum(ns)
    sp2 = math.fsum((ni - 1) * vi for ni, vi in zip(ns, vs)) / float(n - k)
    num = (n - k) * math.log(sp2) - math.fsum((ni - 1) * math.log(vi) for ni, vi in zip(ns, vs))
    c = 1.0 + (1.0 / (3.0 * (k - 1))) * (math.fsum(1.0 / (ni - 1) for ni in ns) - 1.0 / (n - k))
    stat = num / c
    p = chi2_sf(stat, k - 1)
    return {"ok": True, "method": "bartlett", "statistic": _r(stat), "df": k - 1, "p": _r(p),
            "_p_raw": p}


# ---------------------------------------------------------------- 二组检验
def _group_ci(mean_a, mean_b, se, df, alpha, method):
    tc = t_ppf(1.0 - alpha / 2.0, df)
    d = mean_a - mean_b
    return {"level": 1.0 - alpha, "method": method, "low": _r(d - tc * se), "high": _r(d + tc * se),
            "df": _r(df), "t_crit": _r(tc)}


def t_test_ind(a, b, equal_var=True, alpha=0.05):
    """两独立样本 t 检验（equal_var=True 为 Student 合并方差；False 为 Welch）。
    差值方向固定为 a - b；返回 diff、se、df、t、p 双尾、CI。"""
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"ok": False, "method": "t_test_ind", "reason": "each_group_need_n>=2"}
    m1, m2 = mean(a), mean(b)
    v1, v2 = variance(a), variance(b)
    diff = m1 - m2
    if equal_var:
        df = n1 + n2 - 2
        sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
        se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
        name = "student_t"
    else:
        s1, s2 = v1 / n1, v2 / n2
        denom = (s1 * s1) / (n1 - 1) + (s2 * s2) / (n2 - 1) if (n1 > 1 and n2 > 1) else 0.0
        if denom <= 0:
            if (v1 == 0 and v2 == 0):
                return {"ok": False, "method": "welch_t", "reason": "zero_variance_both_groups"}
            return {"ok": False, "method": "welch_t", "reason": "undefined_df"}
        df = (s1 + s2) ** 2 / denom
        se = math.sqrt(s1 + s2)
        name = "welch_t"
    if se <= 0:
        return {"ok": False, "method": name, "reason": "zero_standard_error"}
    t = diff / se
    p = t_sf_two(t, df)
    return {"ok": True, "method": name, "n_a": n1, "n_b": n2, "mean_a": _r(m1), "mean_b": _r(m2),
            "sd_a": _r(math.sqrt(v1)), "sd_b": _r(math.sqrt(v2)),
            "diff": _r(diff), "direction": "a_minus_b", "se": _r(se), "df": _r(df),
            "statistic": _r(t), "p": _r(p), "p_raw": p,
            "ci_diff": _group_ci(m1, m2, se, df, alpha, name + "_ci"), "alpha": alpha,
            "significant_at_alpha": bool(p < alpha)}


def t_test_paired(a, b, alpha=0.05):
    """配对样本 t 检验（方向 a - b）。"""
    n = min(len(a), len(b))
    if n < 2:
        return {"ok": False, "method": "paired_t", "reason": "need>=2_pairs"}
    d = [a[i] - b[i] for i in range(n)]
    md, sdd = mean(d), sd(d)
    if not _finite(sdd):
        return {"ok": False, "method": "paired_t", "reason": "n_lt_2"}
    if sdd <= 0:
        return {"ok": False, "method": "paired_t", "reason": "zero_difference_variance"}
    se = sdd / math.sqrt(n)
    t = md / se
    df = n - 1
    p = t_sf_two(t, df)
    return {"ok": True, "method": "paired_t", "n_pairs": n, "mean_diff": _r(md), "sd_diff": _r(sdd),
            "direction": "a_minus_b", "se": _r(se), "df": df, "statistic": _r(t), "p": _r(p),
            "p_raw": p, "ci_diff": _group_ci(md, 0.0, se, df, alpha, "paired_t_ci"),
            "alpha": alpha, "significant_at_alpha": bool(p < alpha)}


def _rankdata(xs):
    """平均秩（并列取平均），返回 (ranks, ties_counts)。"""
    n = len(xs)
    order = sorted(range(n), key=lambda i: xs[i])
    ranks = [0.0] * n
    ties = []
    i = 0
    while i < n:
        j = i
        while j + 1 < n and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return ranks, ties


def _mwu_exact_p(n1, n2, u):
    """Mann-Whitney U 精确双尾 p（无并列时）：DP 计算 U 分布计数。"""
    # dp[i][j][k] -> 组合数：从 n1 个 A、n2 个 B 取 i,j 时 U=k 的方案数
    max_u = n1 * n2
    dp = [[None] * (n2 + 1) for _ in range(n1 + 1)]
    for i in range(n1 + 1):
        for j in range(n2 + 1):
            arr = [0] * (max_u + 1)
            if i == 0 or j == 0:
                arr[0] = 1
            else:
                prev_j = dp[i - 1][j]
                prev_i = dp[i][j - 1]
                for k in range(max_u + 1):
                    v = prev_i[k] if k < len(prev_i) else 0
                    # 放一个 A 在末尾：新增 U 增量 = j（与所有 j 个 B 比较）
                    kk = k - j
                    if kk >= 0:
                        v += prev_j[kk]
                    arr[k] = v
            dp[i][j] = arr
    dist = dp[n1][n2]
    total = sum(dist)
    u = int(round(u))
    lo = min(u, max_u - u)
    tail = sum(dist[:lo + 1])
    p = min(1.0, 2.0 * tail / float(total))
    return p


def mann_whitney(a, b, alpha=0.05):
    """Mann-Whitney U（Wilcoxon 秩和）双尾检验。U_a 对应样本 a（a 大于 b 时 U_a 大）。
    p 口径：无并列且 n1*n2<=400 用精确分布；否则正态近似（含并列校正与 0.5 连续性校正）。"""
    n1, n2 = len(a), len(b)
    if n1 < 1 or n2 < 1:
        return {"ok": False, "method": "mann_whitney_u", "reason": "empty_group"}
    allx = list(a) + list(b)
    ranks, ties = _rankdata(allx)
    r1 = math.fsum(ranks[:n1])
    r2 = math.fsum(ranks[n1:])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    n = n1 + n2
    exact_ok = (n1 * n2 <= 400) and (n <= 30)
    tie_corr = math.fsum(t ** 3 - t for t in ties)
    mu = n1 * n2 / 2.0
    var = n1 * n2 / 12.0 * ((n + 1) - tie_corr / float(n * (n - 1))) if n > 1 else 0.0
    if exact_ok and not ties:
        p = _mwu_exact_p(n1, n2, u1)
        p_method = "exact_dp"
        z = None
    elif var > 0:
        z = (u1 - mu)
        z = (z + 0.5) if z < 0 else (z - 0.5)
        z = z / math.sqrt(var)
        p = 2.0 * norm_sf(abs(z))
        p_method = "normal_approx_with_continuity_and_tie_correction"
    else:
        return {"ok": False, "method": "mann_whitney_u", "reason": "degenerate_variance"}
    rb = 2.0 * u1 / (n1 * n2) - 1.0  # rank-biserial，正 = a 较大
    return {"ok": True, "method": "mann_whitney_u", "n_a": n1, "n_b": n2,
            "statistic": _r(u1), "statistic_name": "U_a",
            "u_a": _r(u1), "u_b": _r(u2), "sum_ranks_a": _r(r1), "sum_ranks_b": _r(r2),
            "z": _r(z), "p": _r(p), "p_raw": p, "p_method": p_method,
            "ties_count": len(ties), "alpha": alpha, "significant_at_alpha": bool(p < alpha),
            "rank_biserial": _r(rb), "direction": "positive_means_a_larger"}


def _wilcoxon_exact_p(n, w):
    """Wilcoxon 符号秩精确双尾 p：W+ 分布为 1..n 子集和的组合数（无并列、无零差值）。"""
    total_s = n * (n + 1) // 2
    dp = [0] * (total_s + 1)
    dp[0] = 1
    for i in range(1, n + 1):
        for s in range(total_s, i - 1, -1):
            dp[s] += dp[s - i]
    cnt = sum(dp)
    w = int(round(w))
    lo = min(w, total_s - w)
    tail = sum(dp[:lo + 1])
    return min(1.0, 2.0 * tail / float(cnt))


def wilcoxon_signed_rank(diffs, alpha=0.05):
    """Wilcoxon 符号秩检验（双尾，方向：正值占优时 statistic 大）。
    零差值剔除；并列用平均秩；无并列且 n<=20 用精确分布，否则正态近似（含并列校正与连续性校正）。"""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n < 1:
        return {"ok": False, "method": "wilcoxon_signed_rank", "reason": "all_differences_zero"}
    absd = [abs(x) for x in d]
    ranks, ties = _rankdata(absd)
    w_plus = math.fsum(ranks[i] for i in range(n) if d[i] > 0)
    w_minus = math.fsum(ranks[i] for i in range(n) if d[i] < 0)
    tie_corr = math.fsum(t ** 3 - t for t in ties)
    if n <= 20 and not ties:
        p = _wilcoxon_exact_p(n, w_plus)
        pm = "exact_dp"
        z = None
    else:
        mu = n * (n + 1) / 4.0
        var = n * (n + 1) * (2 * n + 1) / 24.0 - tie_corr / 48.0
        if var <= 0:
            return {"ok": False, "method": "wilcoxon_signed_rank", "reason": "degenerate_variance"}
        z = (w_plus - mu)
        z = (z + 0.5) if z < 0 else (z - 0.5)
        z = z / math.sqrt(var)
        p = 2.0 * norm_sf(abs(z))
        pm = "normal_approx_with_continuity_and_tie_correction"
    return {"ok": True, "method": "wilcoxon_signed_rank", "n_nonzero": n, "n_zero_dropped": len(diffs) - n,
            "w_plus": _r(w_plus), "w_minus": _r(w_minus), "statistic": _r(min(w_plus, w_minus)),
            "z": _r(z), "p": _r(p), "p_raw": p, "p_method": pm, "alpha": alpha,
            "significant_at_alpha": bool(p < alpha),
            "median_diff": _r(median(d))}


# ---------------------------------------------------------------- 多组检验
def one_way_anova(groups, alpha=0.05):
    """单因素方差分析（等方差假设），返回 F/df/p、eta²、omega² 与组间/组内平方和。"""
    if len(groups) < 2 or any(len(g) < 2 for g in groups):
        return {"ok": False, "method": "one_way_anova", "reason": "need>=2_groups_each_n>=2"}
    core = _anova_core(groups)
    if not _finite(core["f"]):
        return {"ok": False, "method": "one_way_anova", "reason": "zero_within_variance"}
    p = f_sf(core["f"], core["df1"], core["df2"])
    sst = core["sst"]
    eta2 = core["ssb"] / sst if sst > 0 else float("nan")
    omega2 = (core["ssb"] - core["df1"] * core["msw"]) / (sst + core["msw"]) if (sst + core["msw"]) > 0 else float("nan")
    return {"ok": True, "method": "one_way_anova", "k": core["k"], "n": core["n"],
            "statistic": _r(core["f"]), "df1": core["df1"], "df2": core["df2"], "p": _r(p),
            "p_raw": p, "alpha": alpha, "significant_at_alpha": bool(p < alpha),
            "ss_between": _r(core["ssb"]), "ss_within": _r(core["ssw"]), "ss_total": _r(sst),
            "ms_between": _r(core["msb"]), "ms_within": _r(core["msw"]),
            "eta_squared": _r(eta2), "omega_squared": _r(omega2)}


def welch_anova(groups, alpha=0.05):
    """Welch 校正方差分析（不等方差），df1=k-1，df2 由 Welch-Satterthwaite 近似。"""
    k = len(groups)
    if k < 2 or any(len(g) < 2 for g in groups):
        return {"ok": False, "method": "welch_anova", "reason": "need>=2_groups_each_n>=2"}
    ns = [float(len(g)) for g in groups]
    ms = [mean(g) for g in groups]
    vs = [variance(g) for g in groups]
    if any(v <= 0 or not _finite(v) for v in vs):
        return {"ok": False, "method": "welch_anova", "reason": "zero_or_undefined_group_variance"}
    ws = [ni / vi for ni, vi in zip(ns, vs)]
    wsum = math.fsum(ws)
    xbar = math.fsum(w * m for w, m in zip(ws, ms)) / wsum
    num = math.fsum(w * (m - xbar) ** 2 for w, m in zip(ws, ms)) / (k - 1.0)
    lam = math.fsum((1.0 - w / wsum) ** 2 / (ni - 1.0) for w, ni in zip(ws, ns))
    denom = 1.0 + 2.0 * (k - 2.0) / (k * k - 1.0) * lam
    f = num / denom
    df1 = k - 1.0
    df2 = (k * k - 1.0) / (3.0 * lam) if lam > 0 else float("nan")
    if not _finite(df2) or df2 <= 0:
        return {"ok": False, "method": "welch_anova", "reason": "undefined_df"}
    p = f_sf(f, df1, df2)
    return {"ok": True, "method": "welch_anova", "k": k, "n": int(sum(ns)),
            "statistic": _r(f), "df1": _r(df1), "df2": _r(df2), "p": _r(p), "p_raw": p,
            "alpha": alpha, "significant_at_alpha": bool(p < alpha)}


def kruskal_wallis(groups, alpha=0.05):
    """Kruskal-Wallis 秩和检验（含并列校正），效应量 epsilon²（rank）。"""
    if len(groups) < 2 or any(len(g) < 1 for g in groups):
        return {"ok": False, "method": "kruskal_wallis", "reason": "need>=2_nonempty_groups"}
    allx = [x for g in groups for x in g]
    n = len(allx)
    if n < 3:
        return {"ok": False, "method": "kruskal_wallis", "reason": "n_lt_3"}
    ranks, ties = _rankdata(allx)
    idx = 0
    ss = 0.0
    for g in groups:
        ri = math.fsum(ranks[idx:idx + len(g)])
        ss += ri * ri / len(g)
        idx += len(g)
    h = 12.0 / (n * (n + 1.0)) * ss - 3.0 * (n + 1.0)
    tc = math.fsum(t ** 3 - t for t in ties)
    if tc > 0 and n > 1:
        denom = 1.0 - tc / float(n ** 3 - n)
        if denom > 0:
            h = h / denom
    k = len(groups)
    p = chi2_sf(h, k - 1)
    eps2 = (h - k + 1.0) / (n - k) if n > k else float("nan")
    return {"ok": True, "method": "kruskal_wallis", "k": k, "n": n, "statistic": _r(h),
            "df": k - 1, "p": _r(p), "p_raw": p, "alpha": alpha,
            "significant_at_alpha": bool(p < alpha), "epsilon_squared": _r(max(0.0, eps2)),
            "ties_count": len(ties)}


# ---------------------------------------------------------------- 分类关联
def chi_square_test(table, alpha=0.05):
    """列联表卡方独立性检验 + Cramér's V；2x2 附 Fisher 精确双尾 p。table: list[list[float]]。"""
    rows = len(table)
    cols = len(table[0]) if rows else 0
    if rows < 2 or cols < 2 or any(len(r) != cols for r in table):
        return {"ok": False, "method": "chi_square", "reason": "need>=2x2_rectangular_table"}
    n = math.fsum(math.fsum(r) for r in table)
    if n <= 0:
        return {"ok": False, "method": "chi_square", "reason": "zero_total"}
    rt = [math.fsum(r) for r in table]
    ct = [math.fsum(table[i][j] for i in range(rows)) for j in range(cols)]
    if any(v <= 0 for v in rt) or any(v <= 0 for v in ct):
        return {"ok": False, "method": "chi_square", "reason": "zero_marginal"}
    chi2 = 0.0
    expected = []
    o_lt5 = 0
    min_exp = float("inf")
    for i in range(rows):
        erow = []
        for j in range(cols):
            e = rt[i] * ct[j] / n
            erow.append(e)
            min_exp = min(min_exp, e)
            if e < 5:
                o_lt5 += 1
            chi2 += (table[i][j] - e) ** 2 / e
        expected.append(erow)
    df = (rows - 1) * (cols - 1)
    p = chi2_sf(chi2, df)
    v = math.sqrt(chi2 / (n * min(rows - 1, cols - 1)))
    out = {"ok": True, "method": "chi_square", "n": _r(n), "statistic": _r(chi2), "df": df,
           "p": _r(p), "p_raw": p, "alpha": alpha, "significant_at_alpha": bool(p < alpha),
           "cramers_v": _r(v), "min_expected": _r(min_exp),
           "cells_expected_lt5": o_lt5, "cells_total": rows * cols,
           "pct_cells_expected_lt5": _r(100.0 * o_lt5 / (rows * cols)),
           "validity_warning": bool(min_exp < 1 or o_lt5 / float(rows * cols) > 0.2)}
    if rows == 2 and cols == 2:
        fe = fisher_exact_2x2(table)
        out["fisher_exact"] = fe
    return out


def fisher_exact_2x2(table):
    """Fisher 精确检验（2x2，双尾：所有概率 ≤ 观测表概率的列联表概率之和）。"""
    a = int(round(table[0][0]))
    b = int(round(table[0][1]))
    c = int(round(table[1][0]))
    d = int(round(table[1][1]))
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    n = r1 + r2
    if min(r1, r2, c1, c2) < 0 or n <= 0:
        return {"ok": False, "reason": "invalid_table"}

    def lchoose(nn, kk):
        if kk < 0 or kk > nn:
            return float("-inf")
        return math.lgamma(nn + 1) - math.lgamma(kk + 1) - math.lgamma(nn - kk + 1)

    def prob(x):
        # P(a=x) = C(r1,x) C(r2,c1-x) / C(n,c1)
        return math.exp(lchoose(r1, x) + lchoose(r2, c1 - x) - lchoose(n, c1))

    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    obs = prob(a)
    p_two = math.fsum(prob(x) for x in range(lo, hi + 1) if prob(x) <= obs * (1.0 + 1e-9))
    p_two = min(1.0, p_two)
    # 优势比 OR = ad/bc（含 Haldane 0.5 修正用于方差/CI）
    orr = (a * d) / float(b * c) if (b * c) > 0 else float("inf")
    return {"ok": True, "method": "fisher_exact_2x2", "p": _r(p_two), "p_raw": p_two,
            "odds_ratio": _r(orr) if orr != float("inf") else None,
            "table": [[a, b], [c, d]]}


# ---------------------------------------------------------------- 相关
def pearson(a, b, alpha=0.05):
    n = min(len(a), len(b))
    if n < 3:
        return {"ok": False, "method": "pearson", "reason": "n_lt_3"}
    ma, mb = mean(a[:n]), mean(b[:n])
    sxx = math.fsum((x - ma) ** 2 for x in a[:n])
    syy = math.fsum((y - mb) ** 2 for y in b[:n])
    sxy = math.fsum((a[i] - ma) * (b[i] - mb) for i in range(n))
    if sxx <= 0 or syy <= 0:
        return {"ok": False, "method": "pearson", "reason": "zero_variance"}
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    if abs(r) >= 1.0:
        p = 0.0
        ci = {"low": r, "high": r}
    else:
        t = r * math.sqrt((n - 2) / (1.0 - r * r))
        p = t_sf_two(t, n - 2)
        z = 0.5 * math.log((1.0 + r) / (1.0 - r))
        sez = 1.0 / math.sqrt(n - 3.0) if n > 3 else float("nan")
        zc = norm_ppf(1.0 - alpha / 2.0)
        ci = {"low": _r(math.tanh(z - zc * sez)), "high": _r(math.tanh(z + zc * sez))} if n > 3 else None
    return {"ok": True, "method": "pearson", "n": n, "statistic": _r(r), "r": _r(r),
            "r_squared": _r(r * r), "p": _r(p), "p_raw": p, "alpha": alpha,
            "significant_at_alpha": bool(p < alpha), "ci": ci, "ci_method": "fisher_z",
            "df": n - 2}


def spearman(a, b, alpha=0.05):
    n = min(len(a), len(b))
    if n < 3:
        return {"ok": False, "method": "spearman", "reason": "n_lt_3"}
    ra, _ta = _rankdata(list(a[:n]))
    rb, _tb = _rankdata(list(b[:n]))
    pr = pearson(ra, rb, alpha)
    if not pr.get("ok"):
        return {"ok": False, "method": "spearman", "reason": pr.get("reason")}
    out = dict(pr)
    out.update({"method": "spearman", "statistic": pr["r"], "rho": pr["r"]})
    # Spearman 的 p 与 CI 用 t 近似（df=n-2）与 Fisher z（并列时略偏保守，如实标注）
    out["note"] = "p/CI 由秩的 Pearson 近似（t 分布 df=n-2；CI 为 Fisher z）"
    return out


# ---------------------------------------------------------------- 效应量
def hedges_g(a, b, alpha=0.05):
    """两独立组标准化均值差：Cohen's d（合并 SD）+ Hedges' g（小样本校正 J）。
    SE_g = sqrt((n1+n2)/(n1*n2) + g²/(2(n1+n2)))（Hedges & Olkin），CI 用正态近似。"""
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return {"ok": False, "method": "hedges_g", "reason": "each_group_need_n>=2"}
    v1, v2 = variance(a), variance(b)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2.0))
    if sp <= 0:
        return {"ok": False, "method": "hedges_g", "reason": "zero_pooled_sd"}
    d = (mean(a) - mean(b)) / sp
    df = n1 + n2 - 2
    j = 1.0 - 3.0 / (4.0 * df - 1.0)
    g = j * d
    se_g = math.sqrt((n1 + n2) / float(n1 * n2) + g * g / (2.0 * (n1 + n2)))
    se_d = math.sqrt((n1 + n2) / float(n1 * n2) + d * d / (2.0 * (n1 + n2)))
    zc = norm_ppf(1.0 - alpha / 2.0)
    return {"ok": True, "method": "hedges_g", "direction": "a_minus_b",
            "pooled_sd": _r(sp), "cohens_d": _r(d), "hedges_g": _r(g),
            "correction_J": _r(j),
            "se_g": _r(se_g), "ci_g": {"level": 1.0 - alpha, "low": _r(g - zc * se_g),
                                       "high": _r(g + zc * se_g), "method": "normal_approx_hedges_olkin"},
            "se_d": _r(se_d), "ci_d": {"level": 1.0 - alpha, "low": _r(d - zc * se_d),
                                       "high": _r(d + zc * se_d), "method": "normal_approx"},
            "magnitude_by_abs_g": _magnitude(abs(g))}


def _magnitude(x):
    if x < 0.2:
        return "negligible(<0.2)"
    if x < 0.5:
        return "small(0.2-0.5)"
    if x < 0.8:
        return "medium(0.5-0.8)"
    return "large(>=0.8)"


def paired_effect(a, b, alpha=0.05):
    """配对设计效应量：d_z = mean(diff)/sd(diff)（差分标准化），配 Hedges 小样本校正 g_z。"""
    n = min(len(a), len(b))
    if n < 2:
        return {"ok": False, "method": "paired_effect", "reason": "need>=2_pairs"}
    d = [a[i] - b[i] for i in range(n)]
    md, sdd = mean(d), sd(d)
    if sdd <= 0:
        return {"ok": False, "method": "paired_effect", "reason": "zero_difference_variance"}
    dz = md / sdd
    j = 1.0 - 3.0 / (4.0 * (n - 1) - 1.0)
    gz = j * dz
    se_dz = math.sqrt(1.0 / n + dz * dz / (2.0 * n))
    zc = norm_ppf(1.0 - alpha / 2.0)
    return {"ok": True, "method": "paired_effect", "direction": "a_minus_b",
            "cohens_dz": _r(dz), "hedges_gz": _r(gz), "se_dz": _r(se_dz),
            "ci_dz": {"level": 1.0 - alpha, "low": _r(dz - zc * se_dz), "high": _r(dz + zc * se_dz)},
            "magnitude_by_abs_dz": _magnitude(abs(dz))}


def cliff_delta(a, b):
    """Cliff's delta（非参数效应量）：P(a>b) - P(a<b)，范围 [-1,1]。"""
    n1, n2 = len(a), len(b)
    if n1 == 0 or n2 == 0:
        return None
    gt = lt = 0
    for x in a:
        for y in b:
            if x > y:
                gt += 1
            elif x < y:
                lt += 1
    return _r((gt - lt) / float(n1 * n2))


# ---------------------------------------------------------------- bootstrap
def bootstrap_ci(stat_fn, n, alpha=0.05, B=1000, seed=20261225):
    """确定性 bootstrap（random.Random(seed)），返回百分位区间。stat_fn(idx_list)->float。"""
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        idx = [rng.randrange(n) for _ in range(n)]
        try:
            v = stat_fn(idx)
        except Exception:
            v = None
        if v is not None and _finite(v):
            vals.append(v)
    if len(vals) < max(20, B // 5):
        return None
    vals.sort()
    lo = quantile(vals, alpha / 2.0)
    hi = quantile(vals, 1.0 - alpha / 2.0)
    return {"level": 1.0 - alpha, "low": _r(lo), "high": _r(hi), "B": B, "seed": seed,
            "method": "percentile_bootstrap", "valid_resamples": len(vals)}


# ---------------------------------------------------------------- OLS 回归
def _solve_linear(A, b):
    """高斯消元（部分选主元）解 Ax=b；奇异返回 None。"""
    n = len(A)
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= pv
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col]
                for j in range(col, n + 1):
                    M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


def _mat_inv(A):
    n = len(A)
    M = [list(map(float, A[i])) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, 2 * n):
            M[col][j] /= pv
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col]
                for j in range(col, 2 * n):
                    M[r][j] -= f * M[col][j]
    return [row[n:] for row in M]


def ols(X, y, names, alpha=0.05):
    """OLS 多重回归。X: 不含截距的列列表 list[list[float]]；返回系数表/拟合指标/残差诊断。"""
    n = len(y)
    p = len(X)
    if n <= p + 1:
        return {"ok": False, "method": "ols", "reason": "n_too_small_for_predictors"}
    Xd = [[1.0] + [X[j][i] for j in range(p)] for i in range(n)]
    k = p + 1
    XtX = [[math.fsum(Xd[i][a] * Xd[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    Xty = [math.fsum(Xd[i][a] * y[i] for i in range(n)) for a in range(k)]
    beta = _solve_linear(XtX, Xty)
    if beta is None:
        return {"ok": False, "method": "ols", "reason": "singular_design_matrix(collinear)"}
    inv = _mat_inv(XtX)
    if inv is None:
        return {"ok": False, "method": "ols", "reason": "singular_xTx"}
    yhat = [math.fsum(Xd[i][a] * beta[a] for a in range(k)) for i in range(n)]
    resid = [y[i] - yhat[i] for i in range(n)]
    my = mean(y)
    sst = math.fsum((v - my) ** 2 for v in y)
    sse = math.fsum(r * r for r in resid)
    ssr = sst - sse
    df_res = n - k
    mse = sse / df_res
    r2 = ssr / sst if sst > 0 else float("nan")
    adj = 1.0 - (1.0 - r2) * (n - 1) / float(df_res) if sst > 0 else float("nan")
    f = (ssr / p) / mse if (mse > 0 and p > 0) else float("nan")
    fp = f_sf(f, p, df_res) if _finite(f) else float("nan")
    tc = t_ppf(1.0 - alpha / 2.0, df_res)
    coefs = []
    labels = ["intercept"] + [str(x) for x in names]
    for a in range(k):
        se = math.sqrt(max(0.0, mse * inv[a][a]))
        t = beta[a] / se if se > 0 else float("nan")
        pv = t_sf_two(t, df_res) if _finite(t) else float("nan")
        coefs.append({"term": labels[a], "estimate": _r(beta[a]), "se": _r(se), "t": _r(t), "p": _r(pv),
                      "ci_low": _r(beta[a] - tc * se), "ci_high": _r(beta[a] + tc * se),
                      "significant_at_alpha": bool(_finite(pv) and pv < alpha)})
    return {"ok": True, "method": "ols", "n": n, "k_predictors": p, "df_residual": df_res,
            "coefficients": coefs, "r_squared": _r(r2), "adj_r_squared": _r(adj),
            "f_statistic": _r(f), "f_df1": p, "f_df2": df_res, "f_p": _r(fp),
            "residual_sd": _r(math.sqrt(mse)), "ss_residual": _r(sse), "ss_total": _r(sst),
            "aic": _r(n * math.log(max(sse, 1e-300) / n) + 2 * k), "alpha": alpha,
            "_residuals": resid, "_fitted": yhat,
            "alpha_note": "estimate/CI/t/p 以 alpha 为置信口径"}


# ---------------------------------------------------------------- 可选 scipy 对拍
def scipy_available():
    try:
        import scipy  # noqa: F401
        return True
    except Exception:
        return False


def scipy_crosscheck(kind, *args, **kwargs):
    """若环境有 scipy，返回 scipy 对应函数的统计量与 p（仅对拍用，不参与主结果）。"""
    try:
        from scipy import stats as sps  # type: ignore
    except Exception:
        return {"available": False}
    try:
        if kind == "t_ind":
            a, b = args[0], args[1]
            eq = kwargs.get("equal_var", True)
            r = sps.ttest_ind(a, b, equal_var=eq)
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "t_rel":
            a, b = args[0], args[1]
            r = sps.ttest_rel(a, b)
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "mw":
            a, b = args[0], args[1]
            r = sps.mannwhitneyu(a, b, alternative="two-sided")
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "wilcoxon":
            r = sps.wilcoxon(args[0])
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "anova":
            r = sps.f_oneway(*args)
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "kruskal":
            r = sps.kruskal(*args)
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "levene":
            r = sps.levene(*args, center=kwargs.get("center", "median"))
            return {"available": True, "statistic": _r(float(r.statistic)), "p": _r(float(r.pvalue))}
        if kind == "chi2":
            r = sps.chi2_contingency(args[0], correction=kwargs.get("correction", False))
            return {"available": True, "statistic": _r(float(r[0])), "p": _r(float(r[1]))}
        if kind == "pearson":
            r = sps.pearsonr(args[0], args[1])
            return {"available": True, "statistic": _r(float(r[0])), "p": _r(float(r[1]))}
        if kind == "spearman":
            r = sps.spearmanr(args[0], args[1])
            return {"available": True, "statistic": _r(float(r[0])), "p": _r(float(r[1]))}
    except Exception as exc:  # noqa: BLE001
        return {"available": True, "error": "%s: %s" % (type(exc).__name__, exc)}
    return {"available": False}


if __name__ == "__main__":
    # 极简自检：打印关键分布分位与双尾 p（人工可对照统计表）
    print("Z_975", norm_ppf(0.975), "t(10).975", t_ppf(0.975, 10), "t(20).975", t_ppf(0.975, 20))
    print("p(t=2.228,df=10)", t_sf_two(2.228, 10), "p(t=2.086,df=20)", t_sf_two(2.086, 20))
    print("p(F=4.2565,2,9)", f_sf(4.2565, 2, 9), "p(chi2=3.8415,1)", chi2_sf(3.8415, 1),
          "p(chi2=5.9915,2)", chi2_sf(5.9915, 2))
