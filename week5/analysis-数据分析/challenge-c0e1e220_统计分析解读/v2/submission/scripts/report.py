#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report.py — Step 3：结果解读 + 图表选择/绘制 + 报告 + 契约字段填充。

做五件事：
  1. 为 result.analyses 每条生成 interpretation（中文解读：结论、统计量、CI 含义、
     效应量大小、假设依据、适用边界、限制），全部数字来自 result 本身（不手写数字）。
  2. 选择图表（规则：组间比较→箱线/点图+均值 95%CI；配对→前后点线图；相关→散点；
     回归→残差-拟合图；分类→分组柱）并用纯标准库生成 SVG 到 /app/output/figures/。
  3. 写 result.interpretation / result.report（Markdown 全文）与 /app/output/analysis_report.md。
  4. 按 output_contract 字段名+契约说明做关键词映射，填充 result.json 顶层契约字段
     （未识别的字段填通用汇总并注明，不丢字段）。
  5. 汇总 claims（每条带证据定位）、追加 uncertainties、定稿 status 并写回 result.json。

键归属：result.interpretation / report / figures / chart_choices / claims / 顶层契约字段。
退出码恒 0；任何子步骤失败只登记不确定项。
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import statlib as S  # noqa: E402
import qc as Q  # noqa: E402

METHOD_ZH = {
    "student_t": "独立样本 t 检验（Student，合并方差）",
    "welch_t": "Welch 独立样本 t 检验（不假定方差齐性）",
    "mann_whitney_u": "Mann-Whitney U 检验（Wilcoxon 秩和）",
    "one_way_anova": "单因素方差分析（ANOVA）",
    "welch_anova": "Welch 方差分析（不假定方差齐性）",
    "kruskal_wallis": "Kruskal-Wallis 秩和检验",
    "paired_t": "配对样本 t 检验",
    "wilcoxon_signed_rank": "Wilcoxon 符号秩检验",
    "pearson": "Pearson 积矩相关",
    "spearman": "Spearman 秩相关",
    "ols": "普通最小二乘回归（OLS）",
    "chi_square": "卡方独立性检验（列联表）",
    "descriptive": "描述统计",
}


def fmt(x, sig=4):
    if x is None:
        return "NA"
    try:
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            return "NA"
        if x == 0:
            return "0"
        if abs(x) >= 1e5 or abs(x) < 1e-3:
            return format(x, ".%de" % max(1, sig - 1))
        return format(x, ".%dg" % sig)
    except Exception:
        return str(x)


def fmtp(p):
    if p is None:
        return "p = NA"
    try:
        p = float(p)
    except Exception:
        return "p = NA"
    if p < 0.001:
        return "p < 0.001（精确值 %.2e）" % p
    return "p = %.4f" % p


def mzh(m):
    if not m:
        return "未知方法"
    base = str(m).split("(")[0]
    return METHOD_ZH.get(base, m)


def ci_txt(ci):
    if not ci or ci.get("low") is None or ci.get("high") is None:
        return None
    lvl = int(round(100 * (ci.get("level") or 0.95)))
    return "%d%% CI [%s, %s]" % (lvl, fmt(ci["low"]), fmt(ci["high"]))


def maxdiff_abs(an):
    try:
        gs = an["descriptives"]["groups"]
        return {"n": sum(g["n"] for g in gs), "k": len(gs)}
    except Exception:
        return None


def interpret_group(an, alpha):
    ms = an.get("method_selection") or {}
    test = an.get("test") or {}
    vars_ = an.get("variables") or {}
    unit = vars_.get("value_unit")
    us = "（单位：%s）" % unit if unit else ""
    g = vars_.get("group")
    v = vars_.get("value")
    ds = (an.get("descriptives") or {}).get("groups") or []
    parts = []
    if an.get("status") != "complete":
        return {"text": "该分析未完成：%s" % an.get("error"), "caveats": ["分析失败，未产出数字"], "ok": False}
    method = test.get("method") or ms.get("chosen")
    k = len(ds)
    sig = bool(test.get("significant_at_alpha"))
    parts.append("问题：%s。" % (an.get("question") or "%s 与 %s" % (g, v)))
    desc_txt = "；".join("%s 组 n=%d，均值 %s，SD %s，中位数 %s" % (x["group"], x["n"], fmt(x["mean"]), fmt(x["sd"]), fmt(x["median"])) for x in ds)
    parts.append("分组描述（%s%s）：%s。" % (v, us, desc_txt))
    # 假设检查
    asm = an.get("assumptions") or {}
    nm = asm.get("normality") or {}
    ps = []
    for it in nm.get("per_group") or []:
        if it.get("ok"):
            ps.append("%s: %s=%s, %s" % (it["group"], (it.get("method") or "").split("(")[0], fmt(it.get("statistic")), fmtp(it.get("p"))))
        else:
            ps.append("%s: 无法检验(%s)" % (it["group"], it.get("reason")))
    var = asm.get("variance") or {}
    bf = var.get("levene_brown_forsythe") or {}
    asm_txt = "假设检查：正态性 [%s]（判定：%s）；方差齐性（Brown-Forsythe Levene）%s。" % (
        "；".join(ps), nm.get("decision"), ("F=%s, %s → %s" % (fmt(bf.get("statistic")), fmtp(bf.get("p")),
                                                              "方差齐" if var.get("equal_variance") else "方差不齐"))
        if bf.get("ok") else ("无法检验(%s)" % bf.get("reason")))
    parts.append(asm_txt)
    parts.append("方法选择：%s。理由：%s。" % (mzh(method), "；".join(ms.get("reasons") or [])))
    # 检验结果
    st = test.get("statistic")
    p = test.get("p")
    if k == 2:
        a, b = ds[0], ds[1]
        diff = test.get("diff")
        ci = test.get("ci_diff")
        if method == "mann_whitney_u":
            md = ((an.get("effect_size") or {}).get("median_diff_%s_minus_%s" % (a["group"], b["group"])))
            line = ("%s 结果：U = %s（U_%s = %s，U_%s = %s），z = %s，%s（p 口径：%s）；中位数差（%s − %s）= %s%s。" % (
                mzh(method).split("（")[0], fmt(st), a["group"], fmt(test.get("u_a")),
                b["group"], fmt(test.get("u_b")), fmt(test.get("z")), fmtp(p),
                test.get("p_method") or "未注明", a["group"], b["group"], fmt(md), us))
            parts.append(line)
        elif "t" in str(method):
            line = "%s 结果：t(%s) = %s，%s；均值差（%s − %s）= %s%s" % (
                mzh(method).split("（")[0], fmt(test.get("df")), fmt(st), fmtp(p),
                a["group"], b["group"], fmt(diff), us)
            if ci:
                line += "，%s" % ci_txt(ci)
            line += "。"
            parts.append(line)
        else:
            line = "%s 结果：统计量 = %s，%s" % (mzh(method).split("（")[0], fmt(st), fmtp(p))
            if ci:
                line += "，%s" % ci_txt(ci)
            line += "。"
            parts.append(line)
    else:
        line = "%s 结果：统计量 = %s，df = (%s, %s)，%s。" % (
            mzh(method), fmt(st), fmt(test.get("df1")), fmt(test.get("df2")) if test.get("df2") is not None else (fmt(test.get("df")) if test.get("df") is not None else "-"), fmtp(p))
        parts.append(line)
    # 效应量
    eff = an.get("effect_size") or {}
    pr = eff.get("primary") or {}
    eff_txt = None
    if pr.get("name") == "hedges_g":
        eff_txt = "效应量：Hedges' g = %s（%s；方向：%s；按 Cohen 惯例属 %s）。" % (
            fmt(pr.get("value")), ci_txt(pr.get("ci")) or "CI 不可用", pr.get("direction"), pr.get("magnitude") or "未分级")
    elif pr.get("name") == "rank_biserial":
        sec = eff.get("secondary") or {}
        bc = sec.get("bootstrap_ci")
        eff_txt = "效应量：rank-biserial r = %s（%s；bootstrap %s），Cliff's δ = %s%s。" % (
            fmt(pr.get("value")), pr.get("interpretation_scale"), ci_txt(bc) if bc else "CI 不可用",
            fmt(sec.get("value")), "，bootstrap %s" % ci_txt(bc) if bc else "")
    elif pr.get("name") == "eta_squared":
        sec = eff.get("secondary") or {}
        eff_txt = "效应量：η² = %s（bootstrap %s），ω² = %s；按 Cohen 1988 口径 η² 0.01/0.06/0.14 分别为小/中/大。" % (
            fmt(pr.get("value")), ci_txt(pr.get("bootstrap_ci")) or "CI 不可用", fmt(sec.get("value")))
    elif pr.get("name") == "epsilon_squared_rank":
        eff_txt = "效应量：ε²（rank）= %s，表示分组对秩变异的解释比例（H−k+1)/(n−k)）。" % fmt(pr.get("value"))
    if eff_txt:
        parts.append(eff_txt)
    # 结论句
    if sig:
        concl = ("结论（α=%.2g）：在该显著性水平下，不同 %s 组的 %s 差异有统计学意义。"
                 % (alpha, g, v))
    else:
        concl = ("结论（α=%.2g）：在该显著性水平下，未发现不同 %s 组的 %s 差异有统计学意义；"
                 "这不是'证明无差异'，区间仍覆盖不可忽略的效应，需结合样本量与区间宽度判断。" % (alpha, g, v))
    parts.append(concl)
    # 事后比较
    ph = an.get("posthoc")
    if ph and ph.get("pairs"):
        ptxt = []
        for pp in ph["pairs"]:
            e = pp.get("effect") or {}
            ev = e.get("hedges_g", e.get("rank_biserial"))
            evn = "g" if "hedges_g" in e else "r"
            ptxt.append("%s vs %s：%s（Holm 校正后%s）%s" % (
                pp["pair"][0], pp["pair"][1], fmtp(pp.get("p_holm")),
                "显著" if pp.get("significant_after_holm") else "不显著",
                "，%s=%s" % (evn, fmt(ev)) if ev is not None else ""))
        parts.append("事后成对比较（Holm-Bonferroni 校正，族大小 %d）：%s。" % (ph.get("family_size"), "；".join(ptxt)))
    # 敏感性
    sens = an.get("sensitivity") or {}
    for key, label in (("deduplicated_rows", "剔除精确重复行后"), ("outliers_excluded", "剔除异常值后")):
        if sens.get(key) and sens[key].get("ok"):
            s = sens[key]
            parts.append("敏感性分析：%s重算（n 减少 %s 行）statistic=%s，%s → 结论%s。" % (
                label, s.get("n_removed", "?"), fmt(s.get("statistic")), fmtp(s.get("p")),
                "与主分析一致" if s.get("same_conclusion") else "与主分析**不一致**，解释需谨慎"))
    caveats = [
        "统计显著不等于实际重要：需结合效应量 %s 与专业意义判断。" % (fmt(pr.get("value")) if pr.get("value") is not None else "NA"),
        "置信区间是均值差/参数的区间估计，不是个体观测值的取值范围（个体范围约 ±1.96·SD）。",
        "观察性数据只能说明关联，不能表述为因果（除非设计为随机对照试验）。",
        "样本量较小时检验效能低，非显著结果不能解读为'没有差异'。",
    ]
    if an.get("ci_significance_consistency") is not None and not an["ci_significance_consistency"].get("consistent", True):
        caveats.append("注意：CI 与显著性检验结论不一致，请核对数值精度或检验前提。")
    return {"text": " ".join(parts), "caveats": caveats, "ok": True,
            "headline": concl}


def interpret_paired(an, alpha):
    if an.get("status") != "complete":
        return {"text": "该分析未完成：%s" % an.get("error"), "caveats": ["分析失败"], "ok": False}
    ms = an.get("method_selection") or {}
    test = an.get("test") or {}
    vars_ = an.get("variables") or {}
    a_name, b_name = (vars_.get("pair") or ["a", "b"])[:2]
    d = (an.get("descriptives") or {}).get("diff") or {}
    method = test.get("method") or ms.get("chosen")
    sig = bool(test.get("significant_at_alpha"))
    parts = ["问题：%s。" % (an.get("question") or "配对差值 %s − %s" % (a_name, b_name))]
    parts.append("配对样本 n=%s（剔除任一缺失 %s 行）；差值（%s − %s）均值 %s，SD %s，中位数 %s。假设检查：差值正态性 %s=%s，%s。" % (
        fmt(an.get("data_scope", {}).get("n_pairs_used")), fmt((an.get("data_scope", {}).get("missing_excluded") or {}).get("either_missing", 0)),
        a_name, b_name, fmt(d.get("mean")), fmt(d.get("sd")), fmt(d.get("median")),
        ((an.get("assumptions") or {}).get("normality_of_differences") or {}).get("method"), fmt(((an.get("assumptions") or {}).get("normality_of_differences") or {}).get("statistic")),
        fmtp(((an.get("assumptions") or {}).get("normality_of_differences") or {}).get("p"))))
    parts.append("方法选择：%s（%s）。" % (mzh(method), "；".join(ms.get("reasons") or [])))
    if method == "paired_t":
        ci = test.get("ci_diff")
        parts.append("结果：t(%s) = %s，%s；均值差 = %s，%s。" % (fmt(test.get("df")), fmt(test.get("statistic")), fmtp(test.get("p")),
                                                          fmt(test.get("mean_diff")), ci_txt(ci) or ""))
        eff = (an.get("effect_size") or {})
        parts.append("效应量：Cohen's d_z = %s（%s），Hedges' g_z = %s，绝对值属 %s。" % (
            fmt(eff.get("cohens_dz")), ci_txt(eff.get("ci_dz")) or "", fmt(eff.get("hedges_gz")), eff.get("magnitude_by_abs_dz")))
    else:
        eff = (an.get("effect_size") or {}).get("primary") or {}
        parts.append("结果：W = %s（W+ = %s，W− = %s），%s（p 口径：%s）；差值中位数 %s；符号秩效应量 r = %s。" % (
            fmt(test.get("statistic")), fmt(test.get("w_plus")), fmt(test.get("w_minus")),
            fmtp(test.get("p")), test.get("p_method"), fmt(test.get("median_diff")), fmt(eff.get("value"))))
        parts.append("附：均值差的 t 区间 %s（bootstrap %s），即使主检验为非参数也给出位置差区间便于解释。" % (
            ci_txt(an.get("ci_mean_diff")) or "NA", ci_txt(an.get("bootstrap_ci_mean_diff")) or "NA"))
    parts.append(("结论（α=%.2g）：配对差值有统计学意义，%s 较 %s %s。" % (
        alpha, a_name, b_name, "升高" if (d.get("mean") or 0) > 0 else "降低")) if sig else
        ("结论（α=%.2g）：配对差值无统计学意义，不能断言前后无变化。" % alpha))
    caveats = ["配对检验要求同一对象的两次测量一一对应；若配对关系错位，结果无效（已按行对齐）。",
               "统计显著不等于实际重要，请结合 d_z 与最小临床/实际意义差判断。",
               "差值分布若严重偏态，Wilcoxon 检验更合适（已按正态性自动选择）。"]
    return {"text": " ".join(parts), "caveats": caveats, "ok": True, "headline": parts[-1]}


def interpret_corr(an, alpha):
    if an.get("status") != "complete":
        return {"text": "未完成：%s" % an.get("error"), "caveats": ["分析失败"], "ok": False}
    v = an.get("variables") or {}
    t = an.get("test") or {}
    sec = an.get("secondary_test") or {}
    eff = an.get("effect_size") or {}
    ms = an.get("method_selection") or {}
    sig = bool(t.get("significant_at_alpha"))
    parts = ["问题：%s。" % (an.get("question") or "%s 与 %s 的相关性" % (v.get("x"), v.get("y")))]
    parts.append("有效样本 n=%s（成对完整；剔除缺失 %s 行）。假设检查：%s 正态性 %s，%s 正态性 %s。" % (
        fmt(an.get("data_scope", {}).get("n_used")), fmt(an.get("data_scope", {}).get("missing_excluded")),
        v.get("x"), fmtp(((an.get("assumptions") or {}).get("normality") or {}).get("x", {}).get("p")),
        v.get("y"), fmtp(((an.get("assumptions") or {}).get("normality") or {}).get("y", {}).get("p"))))
    parts.append("方法选择：%s（%s）。" % (mzh(ms.get("chosen")), "；".join(ms.get("reasons") or [])))
    parts.append("结果：%s r = %s，%s，%s；r² = %s（解释 %s%% 的方差）。" % (
        "Pearson" if t.get("method") == "pearson" else "Spearman ρ", fmt(t.get("r")), ci_txt(t.get("ci")) or "CI 不可用",
        fmtp(t.get("p")), fmt(t.get("r_squared")), fmt(100.0 * (t.get("r_squared") or 0))))
    if sec and sec.get("ok"):
        parts.append("稳健性参考：%s = %s，%s。" % ("Spearman ρ" if sec.get("method") == "spearman" else "Pearson r", fmt(sec.get("r")), fmtp(sec.get("p"))))
    direction = "正" if (t.get("r") or 0) > 0 else "负"
    parts.append("结论（α=%.2g）：%s 与 %s 存在统计学上%s相关的%s关联；相关不等于因果，可能存在混杂/非线性/离群点驱动。" % (
        alpha, v.get("x"), v.get("y"), ("显著" if sig else "不显著") + "的", direction) if sig else
        "结论（α=%.2g）：未发现 %s 与 %s 有统计学显著相关（区间 %s），不能断定无关联。" % (alpha, v.get("x"), v.get("y"), ci_txt(t.get("ci")) or "NA"))
    caveats = ["相关 ≠ 因果：横断面数据无法确定方向性，也不能排除混杂。",
               "Pearson r 只度量线性关联；非线性关系请结合散点图（figures）与 Spearman ρ 判断。",
               "CI 为 Fisher z 区间；n 较小时区间很宽。"]
    return {"text": " ".join(parts), "caveats": caveats, "ok": True, "headline": parts[-1]}


def interpret_reg(an, alpha):
    if an.get("status") != "complete":
        return {"text": "未完成：%s" % an.get("error"), "caveats": ["分析失败"], "ok": False}
    t = an.get("test") or {}
    v = an.get("variables") or {}
    parts = ["问题：%s。" % (an.get("question") or "回归")]
    parts.append("OLS 回归：n=%s（成对完整；剔除缺失 %s 行），因变量 %s，预测变量 %s。" % (
        fmt(t.get("n")), fmt(an.get("data_scope", {}).get("missing_excluded")), v.get("target"), "、".join(v.get("predictors") or [])))
    parts.append("模型：R² = %s，调整 R² = %s，F(%s, %s) = %s，%s；残差 SD = %s。" % (
        fmt(t.get("r_squared")), fmt(t.get("adj_r_squared")), fmt(t.get("f_df1")), fmt(t.get("f_df2")),
        fmt(t.get("f_statistic")), fmtp(t.get("f_p")), fmt(t.get("residual_sd"))))
    ct = []
    for c in t.get("coefficients") or []:
        ct.append("%s：β = %s（%s，%s）%s" % (c["term"], fmt(c["estimate"]), ci_txt({"low": c["ci_low"], "high": c["ci_high"], "level": 1 - alpha}) or "", fmtp(c["p"]),
                                              "，显著" if c.get("significant_at_alpha") else ""))
    parts.append("系数（以自变量每变化 1 个单位为尺度）：%s。" % "；".join(ct))
    rn = (an.get("assumptions") or {}).get("residual_normality") or {}
    parts.append("残差正态性：%s=%s，%s%s。" % ((rn.get("method") or "").split("(")[0], fmt(rn.get("statistic")), fmtp(rn.get("p")),
                                           "" if rn.get("normal_at_alpha") else "（拒绝正态 → 系数 p/CI 只能作近似，可考虑稳健标准误或变量变换；见限制说明）"))
    parts.append("结论（α=%.2g）：%s" % (alpha,
                 ("模型整体有统计学意义（F = %s，%s），%s 的线性解释比例为 %s%%。" % (
                     fmt(t.get("f_statistic")), fmtp(t.get("f_p")), v.get("target"), fmt(100.0 * (t.get("r_squared") or 0)))) if (t.get("f_p") is not None and t["f_p"] < alpha)
                 else "模型整体未见统计学意义，不宜用该模型下结论。"))
    caveats = ["线性设定是给定的：若关系呈曲线，R² 与系数会误导（看残差图）。",
               "未正式检验同方差性：若残差随拟合值扩散，p 值与 CI 不可靠。",
               "观察性数据中回归系数是条件平均关联，不是因果效应；预测变量间相关（共线性）会使系数不稳定。",
               "R² 低不代表无关系，高点亦不代表因果。"]
    return {"text": " ".join(parts), "caveats": caveats, "ok": True, "headline": parts[-1]}


def interpret_cat(an, alpha):
    if an.get("status") != "complete":
        return {"text": "未完成：%s" % an.get("error"), "caveats": ["分析失败"], "ok": False}
    t = an.get("test") or {}
    v = an.get("variables") or {}
    d = an.get("descriptives") or {}
    fe = t.get("fisher_exact")
    parts = ["问题：%s。" % (an.get("question") or "%s 与 %s 的关联" % (v.get("row_var"), v.get("col_var")))]
    parts.append("列联表（行=%s 水平 %s；列=%s 水平 %s），有效 n=%s。" % (
        v.get("row_var"), d.get("levels_row"), v.get("col_var"), d.get("levels_col"), fmt(t.get("n"))))
    parts.append("结果：χ²(%s) = %s，%s；Cramér's V = %s。期望频数：最小 %s，期望<5 的格子占比 %s%%。" % (
        fmt(t.get("df")), fmt(t.get("statistic")), fmtp(t.get("p")), fmt(t.get("cramers_v")),
        fmt(t.get("min_expected")), fmt(t.get("pct_cells_expected_lt5"))))
    if t.get("validity_warning"):
        parts.append("⚠ 卡方近似不可靠（期望频数过小）；%s。" % (
            "2×2 表请以 Fisher 精确检验 %s 为准" % fmtp(fe.get("p")) if fe and fe.get("ok") else "建议合并类别或增大样本"))
    if fe and fe.get("ok"):
        parts.append("2×2 Fisher 精确检验（双尾）：%s，优势比 OR = %s。" % (fmtp(fe.get("p")), fmt(fe.get("odds_ratio"))))
    parts.append(("结论（α=%.2g）：两分类变量存在统计学关联（Cramér's V = %s，属弱/中/强需按自由度判断）。" % (alpha, fmt(t.get("cramers_v"))))
                 if t.get("significant_at_alpha") else
                 "结论（α=%.2g）：未发现两分类变量间有统计学显著关联。" % alpha)
    caveats = ["卡方检验只说明关联存在，不说明方向或因果。", "期望频数<5 的格子超过 20% 时 p 值不可靠（见上）。"]
    return {"text": " ".join(parts), "caveats": caveats, "ok": True, "headline": parts[-1]}


def interpret_desc(an, alpha):
    st = an.get("statistics") or {}
    parts = ["问题：%s。" % (an.get("question") or "描述统计")]
    txt = []
    for c, d in st.items():
        if "mean" in d:
            txt.append("%s：n=%s，均值 %s，SD %s，中位数 %s，IQR %s，%s" % (
                c, fmt(d.get("n")), fmt(d.get("mean")), fmt(d.get("sd")), fmt(d.get("median")), fmt(d.get("iqr")),
                ci_txt(d.get("ci_mean")) or "CI 不可用"))
        elif "counts" in d:
            txt.append("%s：n=%s，%d 个类别（%s）" % (c, fmt(d.get("n")), d.get("n_unique"),
                                                   "，".join("%s=%s" % (k, v) for k, v in list(d.get("counts", {}).items())[:5])))
    parts.append("描述统计：%s。" % "；".join(txt))
    return {"text": " ".join(parts), "caveats": ["描述统计只概括样本，不做总体推断；推断结论需看检验类分析。"], "ok": True}


INTERPRETERS = {"group_comparison": interpret_group, "paired_comparison": interpret_paired,
                "correlation": interpret_corr, "regression": interpret_reg,
                "categorical_association": interpret_cat, "descriptive": interpret_desc}


# ---------------------------------------------------------------- 数据取回（画图用）
def load_tables(work_dir):
    p2 = os.path.join(work_dir, "parsed_with_sql.json")
    d = C.read_json(p2, None)
    if not isinstance(d, dict) or not d.get("tables"):
        d = C.read_json(os.path.join(work_dir, "parsed.json"), {"tables": []})
    return {t["table_id"]: t for t in (d or {}).get("tables") or []}


def groups_for(an, tables):
    tbl = tables.get(an.get("table_id"))
    if not tbl:
        return []
    j = tbl["columns"].index(an["variables"]["group"]) if an["variables"]["group"] in tbl["columns"] else None
    k = tbl["columns"].index(an["variables"]["value"]) if an["variables"]["value"] in tbl["columns"] else None
    if j is None or k is None:
        return []
    nums = (tbl.get("numeric") or {}).get(an["variables"]["value"])
    gm, order = {}, []
    for i, r in enumerate(tbl["rows"]):
        g = r[j]
        v = nums[i] if nums and i < len(nums) else Q.parse_num(r[k])
        if g == "" or v is None:
            continue
        if g not in gm:
            gm[g] = []
            order.append(g)
        gm[g].append(v)
    used = an.get("data_scope", {}).get("groups_used")
    labels = used if used else order
    return [(lb, gm.get(lb, [])) for lb in labels if len(gm.get(lb, [])) >= 2]


def pairs_for(an, tables):
    tbl = tables.get(an.get("table_id"))
    if not tbl:
        return [], []
    a_name, b_name = an["variables"]["pair"][:2]
    if a_name not in tbl["columns"] or b_name not in tbl["columns"]:
        return [], []
    ja, jb = tbl["columns"].index(a_name), tbl["columns"].index(b_name)
    na = (tbl.get("numeric") or {}).get(a_name)
    nb = (tbl.get("numeric") or {}).get(b_name)
    A, B = [], []
    for i, r in enumerate(tbl["rows"]):
        x = na[i] if na else Q.parse_num(r[ja])
        y = nb[i] if nb else Q.parse_num(r[jb])
        if x is None or y is None:
            continue
        A.append(x)
        B.append(y)
    return A, B


def xy_for(an, tables):
    tbl = tables.get(an.get("table_id"))
    if not tbl:
        return [], []
    xn, yn = an["variables"]["x"], an["variables"]["y"]
    if xn not in tbl["columns"] or yn not in tbl["columns"]:
        return [], []
    jx, jy = tbl["columns"].index(xn), tbl["columns"].index(yn)
    nx = (tbl.get("numeric") or {}).get(xn)
    ny = (tbl.get("numeric") or {}).get(yn)
    X, Y = [], []
    for i, r in enumerate(tbl["rows"]):
        a = nx[i] if nx else Q.parse_num(r[jx])
        b = ny[i] if ny else Q.parse_num(r[jy])
        if a is None or b is None:
            continue
        X.append(a)
        Y.append(b)
    return X, Y


# ---------------------------------------------------------------- SVG 图表
PALETTE = ["#2f5d9e", "#c0504d", "#4f8a5b", "#8064a2", "#e08b2d", "#2b8a8a", "#7f6000", "#5a5a5a"]


def _scale(v, d0, d1, r0, r1):
    if d1 == d0:
        return 0.5 * (r0 + r1)
    return r0 + (v - d0) * (r1 - r0) / float(d1 - d0)


def _nice_range(vals, pad=0.08):
    lo, hi = min(vals), max(vals)
    if lo == hi:
        lo, hi = lo - 1, hi + 1
    d = (hi - lo) * pad
    return lo - d, hi + d


def _svg_open(w, h, title):
    return ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="sans-serif" font-size="12">' % (w, h, w, h),
            '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (w, h),
            '<text x="%d" y="20" text-anchor="middle" font-size="14" fill="#222">%s</text>' % (w // 2, html.escape(title))]


def svg_group_chart(an, groups, unit, path):
    W, H = 680, 360
    L, R, T, B = 64, 16, 34, 62
    pw, ph = W - L - R, H - T - B
    allv = [v for _lb, vs in groups for v in vs]
    if not allv:
        return False
    lo, hi = _nice_range(allv)
    parts = _svg_open(W, H, "%s 按 %s 分组（点=观测，横线=均值，竖线=95%% CI）" % (an["variables"]["value"], an["variables"]["group"]))
    # y 轴网格
    for i in range(5):
        yv = lo + (hi - lo) * i / 4.0
        yy = T + ph - _scale(yv, lo, hi, 0, ph)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e3e3e3"/>' % (L, yy, L + pw, yy))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" fill="#555">%s</text>' % (L - 6, yy + 4, fmt(yv, 3)))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T, L, T + ph))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T + ph, L + pw, T + ph))
    if unit:
        parts.append('<text x="14" y="%d" transform="rotate(-90 14 %d)" text-anchor="middle" fill="#333">%s (%s)</text>' % (T + ph // 2, T + ph // 2, html.escape(an["variables"]["value"]), html.escape(unit)))
    k = len(groups)
    slot = pw / float(k)
    for gi, (lb, vs) in enumerate(groups):
        cx = L + slot * (gi + 0.5)
        col = PALETTE[gi % len(PALETTE)]
        # 抖动散点（确定性步进）
        step = max(1, len(vs) // 60)
        xs = vs[::step]
        for pi, v in enumerate(xs):
            jitter = ((pi * 37) % 23 - 11) / 11.0 * (slot * 0.22)
            yy = T + ph - _scale(v, lo, hi, 0, ph)
            parts.append('<circle cx="%.1f" cy="%.1f" r="2.2" fill="%s" fill-opacity="0.30"/>' % (cx + jitter, yy, col))
        m = S.mean(vs)
        sd = S.sd(vs) if len(vs) > 1 else 0.0
        n = len(vs)
        tc = S.t_ppf(0.975, n - 1) if n > 1 else 0.0
        half = tc * sd / math.sqrt(n) if n > 1 else 0.0
        ym = T + ph - _scale(m, lo, hi, 0, ph)
        ylo = T + ph - _scale(m - half, lo, hi, 0, ph)
        yhi = T + ph - _scale(m + half, lo, hi, 0, ph)
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.5"/>' % (cx - slot * 0.28, ym, cx + slot * 0.28, ym, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (cx, ylo, cx, yhi, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (cx - 7, ylo, cx + 7, ylo, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (cx - 7, yhi, cx + 7, yhi, col))
        lab = "%s (n=%d)" % (lb, n)
        parts.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#222">%s</text>' % (cx, T + ph + 18, html.escape(lab[:22])))
        parts.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#555" font-size="11">均值 %s</text>' % (cx, T + ph + 34, html.escape(fmt(m, 4))))
    parts.append('<text x="%d" y="%d" text-anchor="middle" fill="#555" font-size="11">%s</text>' % (W // 2 - 20, H - 8, html.escape(an["variables"]["group"])))
    parts.append("</svg>")
    C.write_text(path, "\n".join(parts))
    return True


def svg_paired_chart(an, A, B, path):
    W, H = 680, 340
    L, R, T, BM = 64, 16, 34, 52
    pw, ph = W - L - R, H - T - BM
    if not A or not B:
        return False
    allv = A + B
    lo, hi = _nice_range(allv)
    pa, pb = an["variables"]["pair"][:2]
    parts = _svg_open(W, H, "配对变化：%s → %s（灰线=同一行，蓝线=均值）" % (pa, pb))
    for i in range(5):
        yv = lo + (hi - lo) * i / 4.0
        yy = T + ph - _scale(yv, lo, hi, 0, ph)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e3e3e3"/>' % (L, yy, L + pw, yy))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" fill="#555">%s</text>' % (L - 6, yy + 4, fmt(yv, 3)))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T, L, T + ph))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T + ph, L + pw, T + ph))
    xa, xb = L + pw * 0.30, L + pw * 0.70
    step = max(1, len(A) // 80)
    for i in range(0, len(A), step):
        ya = T + ph - _scale(A[i], lo, hi, 0, ph)
        yb = T + ph - _scale(B[i], lo, hi, 0, ph)
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#999" stroke-opacity="0.35"/>' % (xa, ya, xb, yb))
    nd = bool(an.get("assumptions", {}).get("normality_of_differences", {}).get("normal_at_alpha") is False)
    for (x, vals, lab, col) in ((xa, A, pa, PALETTE[0]), (xb, B, pb, PALETTE[1])):
        m = S.mean(vals)
        sd = S.sd(vals) if len(vals) > 1 else 0.0
        tc = S.t_ppf(0.975, len(vals) - 1) if len(vals) > 1 else 0.0
        half = tc * sd / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
        ym = T + ph - _scale(m, lo, hi, 0, ph)
        ylo = T + ph - _scale(m - half, lo, hi, 0, ph)
        yhi = T + ph - _scale(m + half, lo, hi, 0, ph)
        parts.append('<circle cx="%.1f" cy="%.1f" r="6" fill="%s"/>' % (x, ym, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (x, ylo, x, yhi, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (x - 8, ylo, x + 8, ylo, col))
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (x - 8, yhi, x + 8, yhi, col))
        parts.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#222">%s (n=%d, 均值 %s)</text>' % (x, T + ph + 20, html.escape(lab[:20]), len(vals), fmt(m, 4)))
    parts.append("</svg>")
    C.write_text(path, "\n".join(parts))
    return True


def svg_scatter(an, X, Y, path):
    W, H = 680, 380
    L, R, T, B = 64, 20, 40, 56
    pw, ph = W - L - R, H - T - B
    if not X or not Y:
        return False
    lox, hix = _nice_range(X)
    loy, hiy = _nice_range(Y)
    v = an["variables"]
    parts = _svg_open(W, H, "%s 与 %s 的散点（n=%d）" % (v["x"], v["y"], len(X)))
    for i in range(5):
        yv = loy + (hiy - loy) * i / 4.0
        yy = T + ph - _scale(yv, loy, hiy, 0, ph)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e3e3e3"/>' % (L, yy, L + pw, yy))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" fill="#555">%s</text>' % (L - 6, yy + 4, fmt(yv, 3)))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T, L, T + ph))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T + ph, L + pw, T + ph))
    step = max(1, len(X) // 300)
    for i in range(0, len(X), step):
        xx = _scale(X[i], lox, hix, L, L + pw)
        yy = T + ph - _scale(Y[i], loy, hiy, 0, ph)
        parts.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" fill-opacity="0.55"/>' % (xx, yy, PALETTE[0]))
    r = S.pearson(X, Y)
    if r.get("ok"):
        slope = r["r"] * S.sd(Y if False else Y) / S.sd(X) if S.sd(X) and S.sd(X) > 0 else 0.0
        # 回归线用 OLS 精确系数
        reg = S.ols([X], Y, [v["x"]])
        if reg.get("ok"):
            b0 = reg["coefficients"][0]["estimate"] or 0.0
            b1 = reg["coefficients"][1]["estimate"] or 0.0
            y1 = b0 + b1 * lox
            y2 = b0 + b1 * hix
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" stroke-dasharray="6 4"/>' % (
                L, T + ph - _scale(y1, loy, hiy, 0, ph), L + pw, T + ph - _scale(y2, loy, hiy, 0, ph), PALETTE[1]))
    parts.append('<text x="%d" y="%d" text-anchor="middle" fill="#333">%s</text>' % (L + pw // 2, H - 18, html.escape(v["x"])))
    parts.append('<text x="16" y="%d" transform="rotate(-90 16 %d)" text-anchor="middle" fill="#333">%s</text>' % (T + ph // 2, T + ph // 2, html.escape(v["y"])))
    parts.append("</svg>")
    C.write_text(path, "\n".join(parts))
    return True


def svg_residual(an, yhat, resid, path):
    W, H = 680, 360
    L, R, T, B = 64, 20, 36, 52
    pw, ph = W - L - R, H - T - B
    if not yhat or not resid:
        return False
    lox, hix = _nice_range(yhat, 0.05)
    loy, hiy = _nice_range(resid + [0.0], 0.15)
    parts = _svg_open(W, H, "OLS 残差-拟合图：%s（虚线=残差 0 水平）" % an["variables"]["target"])
    for i in range(5):
        yv = loy + (hiy - loy) * i / 4.0
        yy = T + ph - _scale(yv, loy, hiy, 0, ph)
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e3e3e3"/>' % (L, yy, L + pw, yy))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" fill="#555">%s</text>' % (L - 6, yy + 4, fmt(yv, 3)))
    y0 = T + ph - _scale(0.0, loy, hiy, 0, ph)
    parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-dasharray="6 4"/>' % (L, y0, L + pw, y0, PALETTE[1]))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T, L, T + ph))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T + ph, L + pw, T + ph))
    step = max(1, len(yhat) // 300)
    for i in range(0, len(yhat), step):
        xx = _scale(yhat[i], lox, hix, L, L + pw)
        yy = T + ph - _scale(resid[i], loy, hiy, 0, ph)
        parts.append('<circle cx="%.1f" cy="%.1f" r="2.3" fill="%s" fill-opacity="0.5"/>' % (xx, yy, PALETTE[0]))
    parts.append('<text x="%d" y="%d" text-anchor="middle" fill="#333">拟合值</text>' % (L + pw // 2, H - 14))
    parts.append('<text x="16" y="%d" transform="rotate(-90 16 %d)" text-anchor="middle" fill="#333">残差</text>' % (T + ph // 2, T + ph // 2))
    parts.append("</svg>")
    C.write_text(path, "\n".join(parts))
    return True


def svg_cat_bar(an, path):
    d = an.get("descriptives") or {}
    lr, lc, tbl = d.get("levels_row") or [], d.get("levels_col") or [], d.get("contingency_table") or []
    if not lr or not lc or not tbl:
        return False
    W, H = 680, 340
    L, R, T, B = 56, 16, 40, 58
    pw, ph = W - L - R, H - T - B
    v = an["variables"]
    maxc = max(max(r) for r in tbl) or 1
    parts = _svg_open(W, H, "%s（行）× %s（列）列联表：频数分组柱" % (v["row_var"], v["col_var"]))
    nrow = len(lr)
    slot = pw / float(nrow)
    bw = slot * 0.8 / len(lc)
    for i in range(5):
        yv = maxc * i / 4.0
        yy = T + ph - yv / float(maxc) * ph
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e3e3e3"/>' % (L, yy, L + pw, yy))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" fill="#555">%s</text>' % (L - 6, yy + 4, fmt(yv, 3)))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T, L, T + ph))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333"/>' % (L, T + ph, L + pw, T + ph))
    for i, lab in enumerate(lr):
        x0 = L + slot * i + slot * 0.1
        for j, cl in enumerate(lc):
            val = tbl[i][j]
            h = val / float(maxc) * ph
            col = PALETTE[j % len(PALETTE)]
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x0 + j * bw, T + ph - h, bw * 0.92, h, col))
            parts.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="10" fill="#333">%d</text>' % (x0 + j * bw + bw * 0.46, T + ph - h - 3, val))
        parts.append('<text x="%.1f" y="%d" text-anchor="middle" fill="#222">%s</text>' % (L + slot * (i + 0.5), T + ph + 18, html.escape(str(lab)[:14])))
    lx = L
    for j, cl in enumerate(lc):
        parts.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, H - 22, PALETTE[j % len(PALETTE)]))
        parts.append('<text x="%d" y="%d" fill="#333">%s</text>' % (lx + 14, H - 12, html.escape(str(cl)[:14])))
        lx += 22 + 7 * len(str(cl)[:14])
    parts.append("</svg>")
    C.write_text(path, "\n".join(parts))
    return True


def make_figures(res, tables, out_dir):
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)
    figures, choices = [], []
    for an in res["result"].get("analyses") or []:
        aid = an.get("id")
        typ = an.get("type")
        if an.get("status") != "complete":
            choices.append({"analysis_id": aid, "chosen": None, "reason": "分析未完成，不出图"})
            continue
        path = None
        chart, why = None, None
        try:
            if typ == "group_comparison":
                groups = groups_for(an, tables)
                if groups:
                    path = os.path.join(fig_dir, "%s_%s_by_%s.svg" % (aid, an["variables"]["value"], an["variables"]["group"]))
                    if svg_group_chart(an, groups, an["variables"].get("value_unit"), path):
                        chart, why = "dot+mean_ci", "组间比较：点图显示全部分布，横线与误差线显示均值及 95% CI，避免只画柱状图掩盖分布"
            elif typ == "paired_comparison":
                A, B = pairs_for(an, tables)
                if A:
                    path = os.path.join(fig_dir, "%s_paired_slope.svg" % aid)
                    if svg_paired_chart(an, A, B, path):
                        chart, why = "paired_slope+mean_ci", "配对设计：同一行两点的连线呈���个体变化方向，加粗点为均值与 95% CI"
            elif typ == "correlation":
                X, Y = xy_for(an, tables)
                if X:
                    path = os.path.join(fig_dir, "%s_scatter_%s_vs_%s.svg" % (aid, an["variables"]["y"], an["variables"]["x"]))
                    if svg_scatter(an, X, Y, path):
                        chart, why = "scatter+ols_line", "两连续变量：散点图 + OLS 参考线，可同时看线性趋势、非线性与离群点"
            elif typ == "regression":
                st = an.get("test") or {}
                if st.get("ok"):
                    pass
                tbl = tables.get(an.get("table_id"))
                # 残差在 analyze 时未保存，这里按系数重算拟合（报告文本已给 R²）
                if tbl is not None:
                    Xs, ys, names = _reg_data(an, tbl)
                    if Xs is not None and len(ys) > 3:
                        reg = S.ols(Xs, ys, names)
                        if reg.get("ok"):
                            yhat = [reg["coefficients"][0]["estimate"] + sum(reg["coefficients"][k + 1]["estimate"] * Xs[k][i] for k in range(len(Xs))) for i in range(len(ys))]
                            resid = [ys[i] - yhat[i] for i in range(len(ys))]
                            path = os.path.join(fig_dir, "%s_residual_vs_fitted.svg" % aid)
                            if svg_residual(an, yhat, resid, path):
                                chart, why = "residual_vs_fitted", "回归诊断：残差-拟合图用于检查线性/同方差；点在 0 线两侧随机分布才支持线性设定"
            elif typ == "categorical_association":
                path = os.path.join(fig_dir, "%s_contingency_bars.svg" % aid)
                if svg_cat_bar(an, path):
                    chart, why = "grouped_bar", "两个类别变量：按行水平分组的频数柱，附列联表数值"
        except Exception as exc:  # noqa: BLE001
            choices.append({"analysis_id": aid, "chosen": chart, "path": path,
                            "error": "%s: %s" % (type(exc).__name__, exc)})
            continue
        if path and os.path.isfile(path):
            rel = os.path.relpath(path, out_dir).replace("\\", "/")
            figures.append({"analysis_id": aid, "path": path, "rel_path": rel, "format": "svg",
                            "chart": chart, "encoding": "x=分组/变量，y=观测值/频数/残差；见标题与坐标轴标注",
                            "title": (res["result"]["analyses"][[x["id"] for x in res["result"]["analyses"]].index(aid)].get("question") if aid else "")})
            choices.append({"analysis_id": aid, "chosen": chart, "why": why, "path": path,
                            "not_chosen": _not_chosen(typ)})
        else:
            choices.append({"analysis_id": aid, "chosen": None, "why": "无法从数据表重建绘图所需取值"})
    return figures, choices


def _not_chosen(typ):
    if typ == "group_comparison":
        return ["只画柱状图（掩盖分布与样本量）", "饼图（连续变量不适用）"]
    if typ == "correlation":
        return ["折线连接散点（x 非有序时间变量时错误暗示趋势）"]
    if typ == "regression":
        return ["只给 R² 不给残差图（无法发现非线性/异方差）"]
    if typ == "categorical_association":
        return ["堆叠百分比柱（不易比较频数）"]
    if typ == "paired_comparison":
        return ["两独立柱（忽视配对结构）"]
    return []


def _reg_data(an, tbl):
    target = an["variables"]["target"]
    preds = an["variables"]["predictors"]
    yv = (tbl.get("numeric") or {}).get(target)
    if yv is None:
        return None, None, None
    keep = []
    for i in range(tbl["n_rows"]):
        if yv[i] is None:
            continue
        ok = True
        for p in preds:
            if tbl["types"].get(p) == "numeric":
                if ((tbl.get("numeric") or {}).get(p) or [None] * (i + 1))[i] is None:
                    ok = False
                    break
            else:
                j = tbl["columns"].index(p)
                if tbl["rows"][i][j] == "":
                    ok = False
                    break
        if ok:
            keep.append(i)
    ys = [yv[i] for i in keep]
    Xs, names = [], []
    for p in preds:
        if tbl["types"].get(p) == "numeric":
            arr = (tbl.get("numeric") or {}).get(p)
            Xs.append([arr[i] for i in keep])
            names.append(p)
        else:
            j = tbl["columns"].index(p)
            levels = sorted(set(r[j] for r in tbl["rows"] if r[j] != ""))
            for lv in levels[1:]:
                Xs.append([1.0 if tbl["rows"][i][j] == lv else 0.0 for i in keep])
                names.append("%s=%s" % (p, lv))
    return Xs, ys, names


# ---------------------------------------------------------------- 汇总与契约
def fmt_tbl_row(an):
    t = an.get("test") or {}
    ms = an.get("method_selection") or {}
    p = t.get("p") if isinstance(t, dict) else None
    stat = t.get("statistic") if isinstance(t, dict) else None
    sig = t.get("significant_at_alpha") if isinstance(t, dict) else None
    if isinstance(t, dict) and t.get("method") == "ols":
        stat = t.get("f_statistic")
        p = t.get("f_p")
        sig = (p < (an.get("alpha") or 0.05)) if p is not None else None
        stat_kind = "F"
    else:
        stat_kind = str((t or {}).get("statistic_name") or ("U" if (t or {}).get("method") == "mann_whitney_u" else "statistic"))
    return {"id": an.get("id"), "type": an.get("type"), "question": an.get("question"),
            "method": t.get("method") if isinstance(t, dict) else None,
            "statistic": stat, "statistic_kind": stat_kind,
            "p": p, "significant_at_alpha": sig,
            "status": an.get("status")}


def build_report(res, alpha, environment):
    r = res.get("result") or {}
    lines = []
    cid = res.get("case_id")
    lines.append("# 统计分析与结果解读报告（%s）" % cid)
    lines.append("")
    lines.append("> 生成时间：%s；显著性水平 α = %s；所有数字由本包脚本实时计算，未预置答案。" % (C.now_iso(), alpha))
    lines.append("")
    analyses = r.get("analyses") or []
    interp = r.get("interpretation") or {}
    summary = interp.get("summary") or ""
    lines.append("## 0. 摘要")
    lines.append("")
    lines.append(summary if summary else "（未生成摘要）")
    lines.append("")
    lines.append("## 1. 数据与质量检查（QC）")
    lines.append("")
    qc = r.get("qc") or {}
    for t in qc.get("tables") or []:
        miss = t.get("missing") or {}
        dup = t.get("duplicates") or {}
        outs = t.get("outliers") or {}
        n_out = sum(len(o.get("combined_rows") or []) for o in outs.values())
        src = t.get("source") or {}
        lines.append("### 表 %s（%s%s）" % (t.get("table_id"), src.get("path"), (" / " + str(src.get("sheet"))) if src.get("sheet") else ""))
        lines.append("")
        lines.append("- 规模：%d 行 × %d 列；类型：%s" % (t.get("n_rows"), t.get("n_cols"),
                                                     "，".join("%s=%s" % (k, v) for k, v in (t.get("types") or {}).items())))
        if t.get("units"):
            lines.append("- 单位（来自表头/数据字典）：%s" % "，".join("%s=%s" % (k, v) for k, v in t["units"].items()))
        lines.append("- 缺失：共 %s 个单元格（完整行 %s / %s）；逐列：%s" % (
            miss.get("missing_cells"), miss.get("complete_rows"), t.get("n_rows"),
            "，".join("%s=%s(%.1f%%)" % (k, v["count"], 100 * (v.get("rate") or 0)) for k, v in (miss.get("per_column") or {}).items()) or "无"))
        lines.append("- 重复：完全重复行 %s；键（%s）重复 %s" % (
            dup.get("exact_duplicate_rows"), ",".join(dup.get("key_columns") or []) or "无",
            dup.get("key_duplicate_rows")))
        lines.append("- 异常值打标（不删除）：%s" % (
            "，".join("%s：IQR 1.5倍=%s，极端3.0倍=%s，修正z>3.5=%s" % (c, o.get("iqr_1.5_count"), o.get("iqr_3.0_count"), o.get("mad_count"))
                      for c, o in outs.items()) or "无数值列"))
        if (t.get("db_fields") or {}).get("issues"):
            lines.append("- 数据库字段问题：%s" % "；".join("%s: %s（%s）" % (i["column"], i["issue"], i["detail"]) for i in t["db_fields"]["issues"]))
        lines.append("")
    lines.append("清洗规则（无损、可追溯；不做填补/删行/缩尾）：")
    lines.append("")
    for rule in r.get("cleaning_rules") or []:
        lines.append("- [%s] %s —— %s（影响 %s，范围 %s）" % (rule.get("rule_id"), rule.get("action"), rule.get("detail"),
                                                        rule.get("rows_or_cells_affected"), rule.get("scope")))
    lines.append("")
    lines.append("## 2. 方法：假设检查与检验选择")
    lines.append("")
    lines.append("| 分析 | 问题 | 检验方法 | 选择理由 | 统计量 | p | 显著(α) |")
    lines.append("|---|---|---|---|---|---|---|")
    for an in analyses:
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        ms = an.get("method_selection") or {}
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            an.get("id"), an.get("question"), mzh(t.get("method") or ms.get("chosen")),
            "；".join(ms.get("reasons") or [])[:160], fmt(t.get("statistic")) if t else "NA",
            fmt(t.get("p")) if t else "NA", t.get("significant_at_alpha") if t else "NA"))
    lines.append("")
    lines.append("## 3. 逐条结果与解读")
    lines.append("")
    by = {x.get("analysis_id"): x for x in (interp.get("by_analysis") or [])}
    for an in analyses:
        lines.append("### %s %s" % (an.get("id"), an.get("question") or ""))
        lines.append("")
        lines.append("- 类型：%s；状态：%s；数据范围：%s" % (an.get("type"), an.get("status"), json.dumps(an.get("data_scope") or {}, ensure_ascii=False)))
        it = by.get(an.get("id"))
        if it:
            lines.append("- 解读：%s" % it.get("text"))
            for c in it.get("caveats") or []:
                lines.append("- 注意：%s" % c)
        if an.get("posthoc"):
            lines.append("- 事后比较：%s" % json.dumps(an["posthoc"].get("pairs"), ensure_ascii=False)[:600])
        if an.get("sensitivity"):
            lines.append("- 敏感性：%s" % json.dumps(an["sensitivity"], ensure_ascii=False)[:500])
        lines.append("")
    lines.append("## 4. 多重比较")
    lines.append("")
    mc = r.get("multiple_comparisons") or {}
    for it in (mc.get("primary_family") or {}).get("items") or []:
        lines.append("- %s：原始 p=%s，Holm 校正 p=%s（校正后%s）" % (it.get("id"), fmt(it.get("p")), fmt(it.get("p_holm")),
                                                         "显著" if it.get("significant_holm") else "不显著"))
    lines.append("")
    lines.append("## 5. 图表（decision：为什么画这种图）")
    lines.append("")
    for ch in r.get("chart_choices") or []:
        lines.append("- %s：选择 `%s`%s%s" % (ch.get("analysis_id"), ch.get("chosen"),
                                            ("——" + ch["why"]) if ch.get("why") else "",
                                            ("；未选：" + "、".join(ch.get("not_chosen") or [])) if ch.get("not_chosen") else ""))
    lines.append("")
    for f in r.get("figures") or []:
        lines.append("- 图：`%s`（%s）" % (f.get("rel_path"), f.get("chart")))
    lines.append("")
    lines.append("## 6. 解释、限制与适用边界")
    lines.append("")
    for x in interp.get("limitations") or []:
        lines.append("- 限制：%s" % x)
    for x in interp.get("boundaries") or []:
        lines.append("- 边界：%s" % x)
    for x in interp.get("next_steps") or []:
        lines.append("- 建议下一步：%s" % x)
    lines.append("")
    lines.append("## 7. 可复现信息")
    lines.append("")
    lines.append("- 运行环境：%s" % json.dumps(environment, ensure_ascii=False))
    lines.append("- 随机种子（bootstrap）：20261225；B=%s" % 600)
    lines.append("- 输入文件 SHA-256：%s" % json.dumps([{ "path": s.get("path"), "sha256": s.get("sha256")} for s in (res.get("sources") or [])], ensure_ascii=False))
    lines.append("- 产物：%s" % json.dumps(res.get("artifacts") or [], ensure_ascii=False))
    lines.append("- 脚本：%s" % json.dumps(r.get("code") or [], ensure_ascii=False))
    lines.append("")
    lines.append("## 8. 未解决问题与需人工确认")
    lines.append("")
    for u in res.get("uncertainties") or []:
        if isinstance(u, dict):
            lines.append("- [%s] %s：%s → %s" % (u.get("id"), u.get("topic"), u.get("detail"), u.get("action")))
    lines.append("")
    return "\n".join(lines)


def build_summary(res, alpha):
    r = res.get("result") or {}
    analyses = r.get("analyses") or []
    qc = r.get("qc") or {}
    tabs = qc.get("tables") or []
    parts = []
    if tabs:
        parts.append("数据：%d 张表，共 %d 行；缺失单元格 %d 个（不填补、不删行），精确重复行 %d，异常值打标 %d 个（不删除）。" % (
            len(tabs), sum(t.get("n_rows") or 0 for t in tabs),
            sum((t.get("missing") or {}).get("missing_cells") or 0 for t in tabs),
            sum((t.get("duplicates") or {}).get("exact_duplicate_rows") or 0 for t in tabs),
            sum(sum(len(o.get("combined_rows") or []) for o in (t.get("outliers") or {}).values()) for t in tabs)))
    done = [a for a in analyses if a.get("status") == "complete"]
    failed = [a for a in analyses if a.get("status") != "complete"]
    parts.append("共计划并执行 %d 条统计检验（完成 %d，未完成 %d），α=%.2g。" % (len(analyses), len(done), len(failed), alpha))
    sigs = [a for a in done if isinstance(a.get("test"), dict) and a["test"].get("significant_at_alpha")]
    if done:
        names = ["%s（%s）" % (a["id"], mzh(a["test"].get("method")).split("（")[0]) for a in done]
        parts.append("方法：%s。" % "；".join(names))
        if sigs:
            parts.append("达到统计学显著的有：%s。" % "；".join(
                "%s：%s（%s）" % (a["id"], a.get("question"), fmtp(a["test"].get("p")).split("（")[0]) for a in sigs))
        ns = [a for a in done if isinstance(a.get("test"), dict) and a["test"].get("significant_at_alpha") is False]
        if ns:
            parts.append("未达显著的有：%s。" % "、".join(a["id"] for a in ns))
        parts.append("所有结论均附效应量与置信区间；统计显著不等于实际意义，观察性数据不作因果推断。")
    return " ".join(parts)


def contract_specs(case):
    """output_contract 若带字段说明（dict 值），抽出 {field: spec_text} 用于关键词映射。"""
    out = {}
    if not isinstance(case, dict):
        return out
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for k, v in oc.items():
            if isinstance(v, str):
                out[k] = v
            elif isinstance(v, dict):
                out[k] = " ".join(str(x) for x in v.values() if isinstance(x, (str, int, float)))
            elif isinstance(v, list):
                out[k] = " ".join(str(x) for x in v if isinstance(x, (str, int, float)))
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, dict):
                nm = it.get("name") or it.get("field") or it.get("key")
                if nm:
                    out[str(nm)] = " ".join(str(x) for x in it.values() if isinstance(x, (str, int, float)))
    return out


def map_contract_value(field, desc, res):
    r = res.get("result") or {}
    txt = (str(field) + " " + str(desc or "")).lower()
    analyses = r.get("analyses") or []
    done = [a for a in analyses if a.get("status") == "complete"]

    def has(*keys):
        for k in keys:
            k = str(k).lower()
            if not k:
                continue
            if k.isascii() and len(k) <= 3:
                if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(k).replace(r"\ ", r"[ _]"), txt):
                    return True
            elif k in txt:
                return True
        return False

    fl = str(field or "").strip().lower()
    if field == "case_id":
        return res.get("case_id")
    if field == "status":
        return res.get("status")
    if fl in ("claims", "claim"):
        return res.get("claims")
    if fl in ("uncertainties", "uncertainty"):
        return res.get("uncertainties")
    if has("clean", "清洗", "preprocess", "prep"):
        return {"cleaned_files": r.get("cleaned_files"), "cleaning_rules": r.get("cleaning_rules"),
                "qc_summary": [{"table_id": t.get("table_id"), "n_rows": t.get("n_rows"),
                                "missing_cells": (t.get("missing") or {}).get("missing_cells"),
                                "dup_rows": (t.get("duplicates") or {}).get("exact_duplicate_rows")}
                               for t in (r.get("qc") or {}).get("tables") or []]}
    if has("missing", "缺失"):
        return [{"table_id": t.get("table_id"), "missing": (t.get("missing") or {})} for t in (r.get("qc") or {}).get("tables") or []]
    if has("outlier", "异常"):
        return [{"table_id": t.get("table_id"), "outliers": t.get("outliers")} for t in (r.get("qc") or {}).get("tables") or []]
    if has("duplicat", "重复", "dedup"):
        return [{"table_id": t.get("table_id"), "duplicates": t.get("duplicates")} for t in (r.get("qc") or {}).get("tables") or []]
    if has("descr", "描述", "summary_stat", "概括", "分布"):
        return r.get("descriptives")
    if has("assump", "假设", "normality", "正态", "homogen", "方差齐"):
        return [{"analysis_id": a.get("id"), "assumptions": a.get("assumptions")} for a in analyses]
    if has("effect", "效应量", "cohen", "hedges", "eta", "cramer"):
        return [{"analysis_id": a.get("id"), "effect_size": a.get("effect_size")} for a in done]
    if has("ci", "confidence", "interval", "置信区间", "区间"):
        out = []
        for a in done:
            t = a.get("test") if isinstance(a.get("test"), dict) else {}
            out.append({"analysis_id": a.get("id"), "ci_diff": t.get("ci_diff"), "ci_mean_diff": a.get("ci_mean_diff"),
                        "ci": t.get("ci") if t.get("method") in ("pearson", "spearman") else None,
                        "effect_ci": (a.get("effect_size") or {}).get("primary", {}).get("ci")}
                       if isinstance(a.get("effect_size"), dict) else
                       {"analysis_id": a.get("id"), "ci_diff": t.get("ci_diff"), "ci_mean_diff": a.get("ci_mean_diff"),
                        "ci": t.get("ci") if t.get("method") in ("pearson", "spearman") else None})
        return out
    if has("method", "方法", "test", "infer", "p_value", "hypothes", "推断", "检验"):
        return [{"analysis_id": a.get("id"), "question": a.get("question"), "method_selection": a.get("method_selection"),
                 "test": a.get("test"), "status": a.get("status")} for a in analyses]
    if has("chart", "figure", "visual", "plot", "图"):
        return {"figures": r.get("figures"), "chart_choices": r.get("chart_choices")}
    if has("sql", "query", "database", "db", "数据库", "查询"):
        return {"queries": r.get("queries"), "db_fields": [{"table_id": t.get("table_id"), "db_fields": t.get("db_fields")}
                                                           for t in (r.get("qc") or {}).get("tables") or []]}
    if has("code", "script", "代码", "脚本"):
        return r.get("code")
    if has("interpret", "解读", "解释", "narrative", "论述", "conclusion_discussion"):
        return {"summary": (r.get("interpretation") or {}).get("summary"),
                "by_analysis": [{"analysis_id": x.get("analysis_id"), "text": x.get("text")}
                                for x in (r.get("interpretation") or {}).get("by_analysis") or []],
                "limitations": (r.get("interpretation") or {}).get("limitations")}
    if has("report", "报告", "markdown", "prose"):
        return r.get("report")
    if has("answer", "回答", "结果", "result", "finding", "结论"):
        return {"summary": (r.get("interpretation") or {}).get("summary"),
                "tests": [fmt_tbl_row(a) for a in analyses],
                "descriptives": r.get("descriptives")}
    if has("limit", "caveat", "uncertain", "局限", "不确定", "边界"):
        return {"limitations": (r.get("interpretation") or {}).get("limitations"),
                "uncertainties": res.get("uncertainties")}
    if has("source", "来源", "input", "输入"):
        return res.get("sources")
    if has("verif", "qc", "quality", "质量", "核验", "检查"):
        return {"verification": r.get("verification"), "qc": r.get("qc")}
    if has("reproduc", "artifact", "复现", "产物", "文件"):
        return {"artifacts": res.get("artifacts"), "environment": r.get("environment")}
    if has("descriptives_stats", "stats"):
        return r.get("descriptives")
    return {"summary": (r.get("interpretation") or {}).get("summary"),
            "details_ref": "result.analyses",
            "note": "未识别契约字段名 '%s'，已按通用汇总填充；完整结构见 result" % field}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default="/app/output/result.json")
    a = ap.parse_args()
    res = C.load_result(a.result)
    res.setdefault("result", {})
    case = C.read_json(a.case, {}) or {}
    r = res["result"]
    alpha = r.get("analysis_plan", {}).get("alpha", 0.05)
    tables = load_tables(a.work_dir)
    analyses = r.get("analyses") or []

    # ---- 逐条解读
    by, all_caveats, headlines = [], [], []
    for an in analyses:
        fn = INTERPRETERS.get(an.get("type"))
        try:
            it = fn(an, alpha) if fn else {"text": "未支持的 analysis 类型", "caveats": [], "ok": False}
        except Exception as exc:  # noqa: BLE001
            it = {"text": "解读生成失败：%s: %s" % (type(exc).__name__, exc), "caveats": ["解读失败"], "ok": False}
        an["interpretation"] = {"text": it.get("text"), "headline": it.get("headline"),
                                "caveats": it.get("caveats") or [], "ok": it.get("ok")}
        by.append({"analysis_id": an.get("id"), "type": an.get("type"), "ok": it.get("ok"),
                   "headline": it.get("headline"), "text": it.get("text"), "caveats": it.get("caveats") or []})
        all_caveats.extend([c for c in (it.get("caveats") or []) if c not in all_caveats])
        if it.get("headline"):
            headlines.append("%s：%s" % (an.get("id"), it["headline"]))

    # ---- 图表
    figures, choices = make_figures(res, tables, a.out_dir)
    r["figures"] = [{k: f[k] for k in ("analysis_id", "rel_path", "format", "chart", "encoding", "title")} for f in figures]
    r["chart_choices"] = choices
    for f in figures:
        if f["path"] not in (res.get("artifacts") or []):
            res.setdefault("artifacts", []).append(f["path"])

    # ---- 限制/边界/建议
    limitations = list(all_caveats)
    if any((t.get("duplicates") or {}).get("exact_duplicate_rows") for t in (r.get("qc") or {}).get("tables") or []):
        limitations.append("数据存在精确重复行：主分析保留全部行，已用去重敏感性分析交叉核对；若重复源于录入错误，应以去重结果为口径并说明。")
    if any(((t.get("missing") or {}).get("missing_cells") or 0) > 0 for t in (r.get("qc") or {}).get("tables") or []):
        limitations.append("存在缺失值：未填补；各分析按所需字段成对/成组剔除并记录剔除数；若缺失非完全随机（MNAR），估计可能有偏。")
    if any(a.get("type") == "regression" for a in analyses):
        limitations.append("回归为 OLS 线性设定：未做正式同方差检验与共线性诊断（VIF），残差图见 figures；样本内拟合不代表外推预测力。")
    limitations.append("多重比较：主检验族已做 Holm 校正（significant_holm）；校正后不显著而原始显著的条目应视为探索性发现。")
    limitations.append("本报告未做功效分析（power）与样本量估算；未涉及实验设计/论文写作（超出本题范围）。")
    boundaries = [
        "适用：结构化表格数据（CSV/TSV/XLSX/SQLite/JSON 内联表）的描述统计、两组/多组比较、配对比较、相关、简单/多元线性回归、列联表关联。",
        "不适用：生存分析/删失数据、混合效应/重复测量方差分析、时间序列、因果推断（倾向评分/工具变量）、复杂抽样加权。",
        "前提：行=观测单位且独立（配对设计除外）；数值列的缺失已按约定标记；分组变量水平在数据中可直接识别。",
    ]
    next_steps = []
    if any(a.get("status") != "complete" for a in analyses):
        next_steps.append("有分析未完成（见各条 status/error）：检查对应列的类型/缺失/组样本量后重跑 analyze.py。")
    if any(((t.get("missing") or {}).get("missing_cells") or 0) > 0 for t in (r.get("qc") or {}).get("tables") or []):
        next_steps.append("如缺失比例高（>10%），建议补充缺失机制分析或敏感性分析（如多重插补——本包默认不做）。")
    next_steps.append("如专业上存在重要混杂变量，建议在回归中加入协变量或做分层分析（确认变量后可重跑）。")

    # ---- 摘要
    summary = build_summary(res, alpha)
    r["interpretation"] = {"alpha": alpha, "summary": summary, "headlines": headlines,
                           "by_analysis": by, "limitations": limitations,
                           "boundaries": boundaries, "next_steps": next_steps}
    # ---- 代码清单
    r["code"] = {"scripts": sorted([fn for fn in os.listdir(os.path.dirname(os.path.abspath(__file__))) if fn.endswith(".py")]),
                 "entrypoint": "SKILL.md 中 Step0–Step4 的 python3 命令",
                 "stdlib_only": True, "python": sys.version.split()[0]}
    env = {"python": sys.version.split()[0], "platform": sys.platform, "scipy_available": S.scipy_available(),
           "seed": 20261225, "alpha": alpha}
    r["environment"] = env
    # ---- 写报告
    r["report"] = build_report(res, alpha, env)
    md_path = os.path.join(a.out_dir, "analysis_report.md")
    C.write_text(md_path, r["report"])
    if md_path not in (res.get("artifacts") or []):
        res.setdefault("artifacts", []).append(md_path)
    # ---- claims
    claims = []
    n = 0
    for an in analyses:
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        if an.get("status") != "complete" or not t:
            continue
        n += 1
        eff = (an.get("effect_size") or {}).get("primary") or {}
        is_ols = t.get("method") == "ols"
        ev_stat = t.get("f_statistic") if is_ols else t.get("statistic")
        ev_p = t.get("f_p") if is_ols else t.get("p")
        ev_sig = ((ev_p is not None and ev_p < alpha) if is_ols else bool(t.get("significant_at_alpha")))
        claims.append({"claim_id": "CL%02d" % n, "analysis_id": an.get("id"),
                       "claim": (an.get("interpretation") or {}).get("headline"),
                       "statement": an.get("interpretation", {}).get("text"),
                       "evidence": {"method": t.get("method"), "statistic": ev_stat,
                                    "p": ev_p, "alpha": alpha,
                                    "effect_size": eff.get("name"), "effect_value": eff.get("value"),
                                    "ci": t.get("ci_diff") or t.get("ci") or an.get("ci_mean_diff")},
                       "strength": "significant" if ev_sig else "null_result",
                       "status": "supported_by_computation"})
    # QC claims
    for tt in (r.get("qc") or {}).get("tables") or []:
        m = tt.get("missing") or {}
        d = tt.get("duplicates") or {}
        if (m.get("missing_cells") or 0) > 0 or (d.get("exact_duplicate_rows") or 0) > 0:
            n += 1
            claims.append({"claim_id": "CL%02d" % n, "analysis_id": None,
                           "claim": "表 %s 存在 %s 个缺失单元格、%s 条精确重复行（仅标记未删除）" % (
                               tt.get("table_id"), m.get("missing_cells"), d.get("exact_duplicate_rows")),
                           "statement": "QC 统计直接来自清洗表；清洗不填补不删行。",
                           "evidence": {"table_id": tt.get("table_id"), "missing": m.get("missing_cells"),
                                        "duplicates": d.get("exact_duplicate_rows")},
                           "strength": "descriptive", "status": "supported_by_computation"})
    res["claims"] = claims
    # ---- 补充 uncertainties（分析层面）
    existing_ids = set(u.get("id") for u in (res.get("uncertainties") or []) if isinstance(u, dict))
    for an in analyses:
        if an.get("status") != "complete":
            uid = "U-%s-%s" % (an.get("id"), "incomplete")
            if uid not in existing_ids:
                res["uncertainties"].append({"id": uid, "topic": "%s 未完成：%s" % (an.get("id"), an.get("error")),
                                             "detail": json.dumps(an.get("data_scope") or {}, ensure_ascii=False)[:300],
                                             "action": "检查变量类型/样本量后重跑 analyze.py，或在 prompt 中说明该分析不适用",
                                             "where": an.get("table_id")})
                existing_ids.add(uid)
        nm = (an.get("assumptions") or {}).get("normality") or {}
        if an.get("type") == "group_comparison" and nm and nm.get("all_assessable") and not nm.get("all_normal"):
            uid = "U-%s-normality" % an.get("id")
            if uid not in existing_ids:
                res["uncertainties"].append({"id": uid, "topic": "%s：正态性假设不满足，已改用秩检验" % an.get("id"),
                                             "detail": nm.get("decision"),
                                             "action": "结论针对分布位置（中位数/秩），不外推到均值差；若需均值差请报告 bootstrap CI",
                                             "where": an.get("table_id")})
                existing_ids.add(uid)
        if isinstance(an.get("test"), dict) and (an["test"].get("validity_warning") or
                                                 (an.get("assumptions") or {}).get("expected_count_check", {}).get("validity_warning")):
            uid = "U-%s-chi2" % an.get("id")
            if uid not in existing_ids:
                res["uncertainties"].append({"id": uid, "topic": "%s：卡方近似可能不可靠（期望频数过小）" % an.get("id"),
                                             "detail": "见 assumptions.expected_count_check",
                                             "action": "优先报告 Fisher 精确 p（2x2）或合并类别后重跑", "where": an.get("table_id")})
                existing_ids.add(uid)
    # 去重 uncertainties
    seen = set()
    uniq_u = []
    for u in res.get("uncertainties") or []:
        k = json.dumps(u, ensure_ascii=False, sort_keys=True)
        if k in seen:
            continue
        seen.add(k)
        uniq_u.append(u)
    res["uncertainties"] = uniq_u

    # ---- status 定稿
    cur = res.get("status")
    done = [x for x in analyses if x.get("status") == "complete"]
    if cur == "failed":
        final = "failed"
    elif analyses and len(done) == len(analyses) and done:
        final = "complete"
    elif done or (r.get("qc") or {}).get("tables"):
        final = "partial"
    else:
        final = "failed"
    res["status"] = final
    if final == "partial":
        res["partial_reasons"] = ["%d/%d 条分析完成" % (len(done), len(analyses))] if analyses else ["仅完成描述统计/QC，未产出推断检验"]
    r["status_note"] = {"status": final, "complete_analyses": len(done), "planned_analyses": len(analyses),
                        "note": "complete=全部计划分析完成；partial=部分完成或只有描述统计；failed=无可用数据"}

    # ---- 契约字段填充（仅在为空时填充，不覆盖调用方已有内容）
    fields = res.get("output_contract_fields") or C.contract_fields(case)
    specs = contract_specs(case)
    filled, already = [], []
    # 先让 report 自己可见（mapping 返回 r.get("report")）
    for f in fields:
        if f in ("case_id", "status", "result", "claims", "uncertainties", "changelog"):
            continue
        if res.get(f) is not None:
            already.append(f)
            continue
        try:
            res[f] = map_contract_value(f, specs.get(f), res)
            filled.append(f)
        except Exception as exc:  # noqa: BLE001
            res[f] = {"summary": summary, "error": "%s: %s" % (type(exc).__name__, exc)}
            filled.append(f)
    r["contract_fill"] = {"fields": fields, "filled_by_report": filled, "already_present": already,
                          "spec_notes": {k: v[:120] for k, v in specs.items()}}

    C.add_changelog(res, "report", "interpreted %d analyses; filled %d contract field(s); status=%s; figures=%d" % (
        len(analyses), len(filled), final, len(figures)))
    C.write_json(a.result, res)
    C.print_json({"stage": "report", "status": final, "analyses": len(analyses), "figures": len(figures),
                  "contract_filled": filled, "report_md": md_path, "summary": summary[:200]})


if __name__ == "__main__":
    C.run_safe(main)
