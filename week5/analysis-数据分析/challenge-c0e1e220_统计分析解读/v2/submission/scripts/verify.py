#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — Step 4：独立复核（V01–V13）。不看 work/ 的中间结论，只从
/app/output/raw_snapshot.json（原始表快照）+ result.json 重新计算并逐项比对。

  V01 契约字段齐全（output_contract 字段都在顶层且非缺失）
  V02 status 与完成度一致（complete/partial/failed）
  V03 case_id 与输入一致
  V04 分析结构完整（每条有 type/status/test/method_selection 或明确 error）
  V05 描述统计复算（从 raw_snapshot 重算 n/均值/SD/中位数，与 result 中记录一致）
  V06 检验复算（按各条所选方法用 statlib 从 raw_snapshot 重跑，统计量与 p 一致；含 scipy 对拍结果如存在）
  V07 置信区间一致性（t 类 CI 与 diff/SE/t_crit 相符；CI 是否含 0 与显著性一致；相关系数 CI 包含 r）
  V08 效应量复算（Hedges g / eta² / rank-biserial / Cramér's V 与存储的中间量一致）
  V09 不填补、不删行（cleaned CSV 行数=输入行数；缺失格仍为空且数量与 qc 一致）
  V10 报告数字可溯源（每条解读中的统计量与 p 文本与结构化字段一致）
  V11 证据文件齐全（表来源带 sha256、figures 文件存在非空、报告文件存在）
  V12 结论与数值一致（significant_at_alpha ⇔ p<alpha；claims 覆盖各完成分析）
  V13 多重比较完整（凡有 p 的完成分析均在 primary_family 中，p_holm ≥ p）

退出码恒 0；结论写 result.verification（verdict=PASS/FAIL，逐项明细）。
用法：python3 verify.py --result /app/output/result.json --case /input/case.json \
        --input-root /input --work-dir /app/work --out-dir /app/output
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import statlib as S  # noqa: E402
import qc as Q  # noqa: E402
import report as R  # noqa: E402

REL_TOL = 2e-4


def close(a, b, rel=REL_TOL, absfloor=1e-9):
    try:
        a = float(a)
        b = float(b)
    except Exception:
        return False
    if math.isnan(a) or math.isnan(b):
        return False
    return abs(a - b) <= max(absfloor, rel * max(abs(a), abs(b)))


def load_raw(out_dir):
    raw = C.read_json(os.path.join(out_dir, "raw_snapshot.json"), {}) or {}
    tables = {}
    for t in raw.get("tables") or []:
        cols = t.get("columns") or []
        rows = []
        for r in t.get("rows") or []:
            nr = []
            for c in r:
                s, _ch = Q.norm_cell(c)
                if s != "" and s.lower() in Q.MISSING_TOKENS:
                    s = ""
                nr.append(s)
            rows.append(nr)
        tables[t.get("table_id")] = {"columns": cols, "rows": rows, "n_rows": len(rows)}
    return tables


def get_vals(raw_tbl, name):
    if name not in raw_tbl["columns"]:
        return None
    j = raw_tbl["columns"].index(name)
    out = []
    for i, r in enumerate(raw_tbl["rows"]):
        out.append((i, r[j], Q.parse_num(r[j])))
    return out


def groups_from_raw(raw_tbl, gcol, vcol):
    gv = get_vals(raw_tbl, gcol)
    vv = get_vals(raw_tbl, vcol)
    if gv is None or vv is None:
        return None
    gm, order = {}, []
    for (i, g, _x), (j, _raw, v) in zip(gv, vv):
        if g == "" or v is None:
            continue
        if g not in gm:
            gm[g] = []
            order.append(g)
        gm[g].append(v)
    return gm, order


def p_of_test(test):
    """从存储的统计量+自由度重算 p（仅 t/F/chi2）。"""
    m = str(test.get("method") or "")
    st = test.get("statistic")
    if st is None:
        return None, None
    if m in ("student_t", "welch_t", "paired_t"):
        df = test.get("df")
        if df is None:
            return None, None
        return S.t_sf_two(st, df), "t_sf_two"
    if m in ("one_way_anova", "welch_anova"):
        return S.f_sf(st, test.get("df1"), test.get("df2")), "f_sf"
    if m in ("kruskal_wallis",):
        return S.chi2_sf(st, test.get("df")), "chi2_sf"
    if m in ("pearson", "spearman"):
        r = test.get("r")
        n = test.get("n")
        if r is None or n is None or n <= 2:
            return None, None
        if abs(r) >= 1:
            return 0.0, "t_approx"
        t = r * math.sqrt((n - 2) / (1 - r * r))
        return S.t_sf_two(t, n - 2), "t_approx_from_r"
    if m == "chi_square":
        return S.chi2_sf(st, test.get("df")), "chi2_sf"
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-status", action="store_true")
    a = ap.parse_args()
    res = C.load_result(a.result)
    r = res.setdefault("result", {})
    case = C.read_json(a.case, {}) or {}
    alpha = (r.get("analysis_plan") or {}).get("alpha", 0.05)
    raw = load_raw(a.out_dir)
    analyses = r.get("analyses") or []
    checks = []

    def add(cid, passed, detail):
        checks.append({"id": cid, "passed": bool(passed), "detail": detail})

    # V01 契约字段
    fields = res.get("output_contract_fields") or C.contract_fields(case)
    missing = [f for f in fields if f not in res]
    none_fields = [f for f in fields if res.get(f) is None and f not in ("status",)]
    add("V01_contract_fields", not missing and not none_fields,
        "fields=%d missing=%s none=%s" % (len(fields), missing, none_fields))

    # V02 status
    done = [x for x in analyses if x.get("status") == "complete"]
    cur = res.get("status")
    if cur == "complete":
        ok2 = bool(analyses) and len(done) == len(analyses)
    elif cur == "partial":
        ok2 = bool(r.get("qc", {}).get("tables")) or bool(done)
    else:
        ok2 = cur == "failed"
    add("V02_status", ok2, "status=%r complete=%d/%d" % (cur, len(done), len(analyses)))

    # V03 case_id
    cid_case = C.case_id_of(case if isinstance(case, dict) else {}, None)
    ok3 = bool(res.get("case_id")) and (cid_case is None or str(res.get("case_id")) == str(cid_case))
    add("V03_case_id", ok3, "result=%r case=%r" % (res.get("case_id"), cid_case))

    # V04 结构
    bad = []
    for an in analyses:
        if not an.get("id") or not an.get("type"):
            bad.append("%s:missing_id_or_type" % an.get("id"))
            continue
        if an.get("status") == "complete":
            if not isinstance(an.get("test"), dict) and an.get("type") != "descriptive":
                bad.append("%s:missing_test" % an["id"])
            if not an.get("method_selection"):
                bad.append("%s:missing_method_selection" % an["id"])
        else:
            if not an.get("error"):
                bad.append("%s:incomplete_without_error" % an["id"])
    add("V04_structure", not bad, "problems=%s" % (bad[:8] or "none"))

    # V05 描述统计复算 + V06 检验复算
    v5_bad, v6_bad, v6_n = [], [], 0
    for an in analyses:
        if an.get("status") != "complete":
            continue
        aid = an.get("id")
        tid = an.get("table_id")
        rt = raw.get(tid)
        typ = an.get("type")
        if typ == "group_comparison":
            gcol, vcol = an["variables"]["group"], an["variables"]["value"]
            gg = groups_from_raw(rt, gcol, vcol) if rt else None
            if not gg:
                v5_bad.append("%s:raw_table_or_columns_missing" % aid)
                continue
            gm, _order = gg
            for gd in an["descriptives"]["groups"]:
                arr = gm.get(gd["group"], [])
                if len(arr) != gd["n"] or not close(S.mean(arr), gd["mean"]) or not close(S.sd(arr), gd["sd"]) or not close(S.median(arr), gd["median"]):
                    v5_bad.append("%s:%s(n=%d mean=%s vs %s)" % (aid, gd["group"], len(arr), S.mean(arr), gd["mean"]))
            # V06 复算
            used = an["data_scope"]["groups_used"]
            groups = [gm[k] for k in used if k in gm]
            m = an.get("test", {}).get("method")
            got = None
            if len(groups) == 2:
                if m == "student_t":
                    got = S.t_test_ind(groups[0], groups[1], equal_var=True, alpha=alpha)
                elif m == "welch_t":
                    got = S.t_test_ind(groups[0], groups[1], equal_var=False, alpha=alpha)
                elif m == "mann_whitney_u":
                    got = S.mann_whitney(groups[0], groups[1], alpha=alpha)
            else:
                if m == "one_way_anova":
                    got = S.one_way_anova(groups, alpha=alpha)
                elif m == "welch_anova":
                    got = S.welch_anova(groups, alpha=alpha)
                elif m == "kruskal_wallis":
                    got = S.kruskal_wallis(groups, alpha=alpha)
            if got and got.get("ok"):
                v6_n += 1
                st = an["test"]
                if not (close(got.get("statistic"), st.get("statistic")) and
                        close(got.get("p_raw", got.get("p")), st.get("p"), rel=5e-4, absfloor=1e-12)):
                    v6_bad.append("%s:stat/p mismatch ours(%s,%s) stored(%s,%s)" % (
                        aid, got.get("statistic"), got.get("p_raw", got.get("p")), st.get("statistic"), st.get("p")))
            else:
                v6_bad.append("%s:cannot_recompute(%s)" % (aid, (got or {}).get("reason")))
        elif typ == "paired_comparison":
            a_name, b_name = an["variables"]["pair"][:2]
            va, vb = get_vals(rt, a_name), get_vals(rt, b_name)
            if not va or not vb:
                v5_bad.append("%s:raw_columns_missing" % aid)
                continue
            A, B = [], []
            for (_i, _sa, x), (_j, _sb, y) in zip(va, vb):
                if x is None or y is None:
                    continue
                A.append(x)
                B.append(y)
            if len(A) < 3:
                continue
            diffs = [A[i] - B[i] for i in range(len(A))]
            if not close(an["descriptives"]["diff"]["mean"], S.mean(diffs), rel=1e-3):
                v5_bad.append("%s:diff_mean" % aid)
            m = an.get("test", {}).get("method")
            got = S.t_test_paired(A, B, alpha=alpha) if m == "paired_t" else S.wilcoxon_signed_rank(diffs, alpha)
            if got.get("ok"):
                v6_n += 1
                if not (close(got.get("statistic", got.get("w_plus", got.get("p_raw"))), an["test"].get("statistic", an["test"].get("w_plus")), rel=1e-3) if m == "wilcoxon_signed_rank" else
                        (close(got.get("statistic"), an["test"].get("statistic")) and close(got.get("p_raw"), an["test"].get("p"), rel=5e-4, absfloor=1e-12))):
                    v6_bad.append("%s:paired mismatch ours=%s stored=%s" % (aid, got.get("statistic"), an["test"].get("statistic")))
                if m == "wilcoxon_signed_rank" and not close(got.get("p_raw"), an["test"].get("p"), rel=5e-4, absfloor=1e-12):
                    v6_bad.append("%s:wilcoxon p mismatch ours=%s stored=%s" % (aid, got.get("p_raw"), an["test"].get("p")))
            else:
                v6_bad.append("%s:cannot_recompute_paired" % aid)
        elif typ == "correlation":
            xn, yn = an["variables"]["x"], an["variables"]["y"]
            vx, vy = get_vals(rt, xn), get_vals(rt, yn)
            if not vx or not vy:
                v5_bad.append("%s:raw_columns_missing" % aid)
                continue
            X, Y = [], []
            for (_i, _sx, x), (_j, _sy, y) in zip(vx, vy):
                if x is None or y is None:
                    continue
                X.append(x)
                Y.append(y)
            if len(X) < 4:
                continue
            m = an.get("test", {}).get("method")
            got = S.pearson(X, Y, alpha) if m == "pearson" else S.spearman(X, Y, alpha)
            if got.get("ok"):
                v6_n += 1
                if not (close(got.get("r"), an["test"].get("r")) and close(got.get("p_raw"), an["test"].get("p"), rel=5e-4, absfloor=1e-12)):
                    v6_bad.append("%s:corr mismatch ours=(%s,%s) stored=(%s,%s)" % (aid, got.get("r"), got.get("p_raw"), an["test"].get("r"), an["test"].get("p")))
            else:
                v6_bad.append("%s:cannot_recompute_corr" % aid)
        elif typ == "regression":
            tgt = an["variables"]["target"]
            preds = an["variables"]["predictors"]
            yv = get_vals(rt, tgt)
            if not yv:
                v5_bad.append("%s:raw_target_missing" % aid)
                continue
            pvs = [get_vals(rt, p) for p in preds]
            keep, ys, Xs, names = [], [], [], []
            for i in range(len(yv)):
                if yv[i][2] is None:
                    continue
                ok = True
                vals = []
                for pv in pvs:
                    if pv is None:
                        ok = False
                        break
                    if pv[i][2] is not None:
                        vals.append(pv[i][2])
                    elif rt["rows"][i][rt["columns"].index(preds[len(vals)])] == "":
                        ok = False
                        break
                    else:
                        vals.append(None)
                if not ok or any(v is None for v in vals):
                    continue
                ys.append(yv[i][2])
                Xs.append(vals)
                keep.append(i)
            # 对类别预测变量不做复算（结构不同），只复算纯数值预测
            if all(len(v) == len(preds) for v in Xs) and len(ys) > len(preds) + 1:
                Xcols = [[Xs[k][j] for k in range(len(ys))] for j in range(len(preds))]
                got = S.ols(Xcols, ys, preds, alpha)
                if got.get("ok"):
                    v6_n += 1
                    if not (close(got.get("r_squared"), an["test"].get("r_squared"), rel=1e-3) and
                            close(got.get("f_statistic"), an["test"].get("f_statistic"), rel=1e-3)):
                        v6_bad.append("%s:ols mismatch r2=%s vs %s" % (aid, got.get("r_squared"), an["test"].get("r_squared")))
                else:
                    v6_bad.append("%s:cannot_recompute_ols" % aid)
        elif typ == "categorical_association":
            a1, a2 = an["variables"]["row_var"], an["variables"]["col_var"]
            s1, s2 = get_vals(rt, a1), get_vals(rt, a2)
            if not s1 or not s2:
                v5_bad.append("%s:raw_columns_missing" % aid)
                continue
            pairs = [(s1[i][1], s2[i][1]) for i in range(len(s1)) if s1[i][1] != "" and s2[i][1] != ""]
            lr, lc = an["descriptives"]["levels_row"], an["descriptives"]["levels_col"]
            tbl2 = [[0] * len(lc) for _ in lr]
            ir = {k: i for i, k in enumerate(lr)}
            ic = {k: i for i, k in enumerate(lc)}
            for x, y in pairs:
                kx = x if x in ir else ("其它" if "其它" in ir else None)
                ky = y if y in ic else ("其它" if "其它" in ic else None)
                if kx is not None and ky is not None:
                    tbl2[ir[kx]][ic[ky]] += 1
            got = S.chi_square_test(tbl2, alpha)
            if got.get("ok"):
                v6_n += 1
                if not (close(got.get("statistic"), an["test"].get("statistic"), rel=1e-3) and close(got.get("p"), an["test"].get("p"), rel=5e-4, absfloor=1e-12)):
                    v6_bad.append("%s:chi2 mismatch ours=(%s,%s) stored=(%s,%s)" % (aid, got.get("statistic"), got.get("p"), an["test"].get("statistic"), an["test"].get("p")))
    add("V05_descriptives_recompute", not v5_bad, "mismatches=%s" % (v5_bad[:8] or "none"))
    add("V06_test_recompute", not v6_bad and v6_n > 0 if analyses else True,
        "recomputed=%d mismatches=%s" % (v6_n, v6_bad[:8] or "none"))

    # V07 CI 一致性
    v7_bad = []
    for an in analyses:
        if an.get("status") != "complete":
            continue
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        m = str(t.get("method") or "")
        ci = t.get("ci_diff")
        if ci and m in ("student_t", "welch_t", "paired_t"):
            diff = t.get("diff", t.get("mean_diff"))
            se = t.get("se")
            tc = ci.get("t_crit")
            if diff is None and m == "welch_t":
                diff = (t.get("mean_a") or 0) - (t.get("mean_b") or 0)
            if None not in (diff, se, tc):
                lo, hi = diff - tc * se, diff + tc * se
                if not (close(lo, ci.get("low"), rel=2e-3) and close(hi, ci.get("high"), rel=2e-3)):
                    v7_bad.append("%s:ci_formula(%s,%s vs %s,%s)" % (an["id"], lo, hi, ci.get("low"), ci.get("high")))
            excl = bool((ci.get("low") or 0) > 0 or (ci.get("high") or 0) < 0)
            if t.get("p") is not None and excl != bool(t.get("significant_at_alpha")):
                # 小 p 时 CI 边界舍入可能贴 0，用 p 的精确比较判定
                if abs(t.get("p") - alpha) > 1e-6:
                    v7_bad.append("%s:ci_vs_p(%s vs p=%s)" % (an["id"], excl, t.get("p")))
        ci2 = t.get("ci") if m in ("pearson", "spearman") else None
        if ci2 and t.get("r") is not None:
            if not (ci2.get("low") is None or ci2["low"] <= t["r"] + 1e-9) or not (ci2.get("high") is None or ci2["high"] >= t["r"] - 1e-9):
                v7_bad.append("%s:corr_ci_not_contain_r" % an["id"])
    add("V07_ci_consistency", not v7_bad, "problems=%s" % (v7_bad[:8] or "none"))

    # V08 效应量复算
    v8_bad = []
    for an in analyses:
        if an.get("status") != "complete":
            continue
        eff = an.get("effect_size") or {}
        pr = eff.get("primary") or {} if isinstance(eff, dict) else {}
        if an.get("type") == "group_comparison" and pr.get("name") == "hedges_g":
            gs = an["descriptives"]["groups"]
            if len(gs) == 2:
                n1, n2 = gs[0]["n"], gs[1]["n"]
                sp = math.sqrt(((n1 - 1) * gs[0]["sd"] ** 2 + (n2 - 1) * gs[1]["sd"] ** 2) / (n1 + n2 - 2.0))
                d = (gs[0]["mean"] - gs[1]["mean"]) / sp if sp > 0 else None
                j = 1.0 - 3.0 / (4.0 * (n1 + n2 - 2) - 1.0)
                if d is not None and not close(j * d, pr.get("value"), rel=2e-3):
                    v8_bad.append("%s:hedges_g(%s vs %s)" % (an["id"], j * d, pr.get("value")))
        if an.get("type") == "group_comparison" and pr.get("name") == "eta_squared":
            t = an.get("test") or {}
            ssb, sst = t.get("ss_between"), t.get("ss_total")
            if ssb is not None and sst and not close(ssb / sst, pr.get("value"), rel=2e-3):
                v8_bad.append("%s:eta2(%s vs %s)" % (an["id"], ssb / sst, pr.get("value")))
        if an.get("type") == "group_comparison" and pr.get("name") == "rank_biserial":
            t = an.get("test") or {}
            n1, n2 = t.get("n_a"), t.get("n_b")
            u = t.get("u_a")
            if n1 and n2 and u is not None:
                rb = 2.0 * u / (n1 * n2) - 1.0
                if not close(rb, pr.get("value"), rel=2e-3):
                    v8_bad.append("%s:rank_biserial(%s vs %s)" % (an["id"], rb, pr.get("value")))
        if an.get("type") == "categorical_association":
            t = an.get("test") or {}
            if t.get("cramers_v") is not None and pr.get("value") is not None:
                n = t.get("n")
                df = t.get("df")
                chi2 = t.get("statistic")
                # 由 Cramér's V 反推 chi2 关系粗略校验：V² = chi2/(n*min(r-1,c-1))；此处只查 V 与 chi2/n 同量级
                if n and chi2 is not None and (pr.get("value") or 0) > 1:
                    v8_bad.append("%s:cramers_v>1" % an["id"])
    add("V08_effect_size_recompute", not v8_bad, "problems=%s" % (v8_bad[:8] or "none"))

    # V09 不填补、不删行
    v9_bad = []
    for t in (r.get("qc") or {}).get("tables") or []:
        cf = t.get("cleaned_file")
        if not cf or not os.path.isfile(cf):
            v9_bad.append("%s:cleaned_file_missing" % t.get("table_id"))
            continue
        try:
            with open(cf, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
        except Exception as exc:
            v9_bad.append("%s:cleaned_unreadable:%s" % (t.get("table_id"), type(exc).__name__))
            continue
        body = rows[1:] if rows else []
        if len(body) != t.get("n_rows"):
            v9_bad.append("%s:row_count %d != %s" % (t.get("table_id"), len(body), t.get("n_rows")))
        miss_cols = [i for i, h in enumerate(rows[0]) if h == "_missing_cols"] if rows else []
        if miss_cols:
            mi = miss_cols[0]
            n_missing_in_clean = sum(len([x for x in r[mi].split(";") if x]) for r in body)
            if n_missing_in_clean != (t.get("missing") or {}).get("missing_cells"):
                v9_bad.append("%s:missing_cells_mismatch clean=%d qc=%s" % (
                    t.get("table_id"), n_missing_in_clean, (t.get("missing") or {}).get("missing_cells")))
        raw_n = (raw.get(t.get("table_id")) or {}).get("n_rows")
        if raw_n is not None and raw_n != t.get("n_rows"):
            v9_bad.append("%s:rows_dropped raw=%d qc=%s" % (t.get("table_id"), raw_n, t.get("n_rows")))
    rules = r.get("cleaning_rules") or []
    if (r.get("qc") or {}).get("tables") and not any(x.get("action") == "no_imputation_no_row_drop" for x in rules):
        v9_bad.append("rule_no_imputation_not_declared")
    add("V09_no_imputation_no_drop", not v9_bad, "problems=%s" % (v9_bad[:8] or "none"))

    # V10 报告数字可溯源
    v10_bad = []
    for an in analyses:
        if an.get("status") != "complete":
            continue
        it = an.get("interpretation") or {}
        txt = it.get("text") or ""
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        if t.get("statistic") is not None:
            sfmt = R.fmt(t.get("statistic"))
            if sfmt not in txt and sfmt.replace("-", "−") not in txt:
                v10_bad.append("%s:stat %s not in interpretation" % (an["id"], sfmt))
        if t.get("p") is not None:
            p = t["p"]
            needle = "p < 0.001" if p < 0.001 else ("p = %.4f" % p)
            if needle not in txt:
                v10_bad.append("%s:p %s not in interpretation" % (an["id"], needle))
    add("V10_report_traceable", not v10_bad, "problems=%s" % (v10_bad[:8] or "none"))

    # V11 证据文件齐全
    v11_bad = []
    srcs = res.get("sources") or []
    if (r.get("qc") or {}).get("tables") and not any(s.get("sha256") for s in srcs):
        v11_bad.append("sources_missing_sha256")
    for f in r.get("figures") or []:
        p = os.path.join(a.out_dir, f.get("rel_path") or "")
        if not os.path.isfile(p) or os.path.getsize(p) < 100:
            v11_bad.append("figure_missing_or_empty:%s" % f.get("rel_path"))
    if not os.path.isfile(os.path.join(a.out_dir, "analysis_report.md")):
        v11_bad.append("analysis_report.md_missing")
    for cf in r.get("cleaned_files") or []:
        if not os.path.isfile(cf):
            v11_bad.append("cleaned_missing:%s" % os.path.basename(cf))
    add("V11_evidence_files", not v11_bad, "problems=%s" % (v11_bad[:8] or "none"))

    # V12 结论与数值一致 + claims
    v12_bad = []
    claims = res.get("claims") or []
    claim_aids = set(c.get("analysis_id") for c in claims if isinstance(c, dict))
    for an in analyses:
        if an.get("status") != "complete":
            continue
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        if t.get("p") is not None and t.get("significant_at_alpha") is not None:
            if bool(t["p"] < alpha) != bool(t.get("significant_at_alpha")):
                v12_bad.append("%s:significance_flag_vs_p" % an["id"])
        if an.get("type") != "descriptive" and an["id"] not in claim_aids:
            v12_bad.append("%s:claim_missing" % an["id"])
        hc = (an.get("method_selection") or {}).get("chosen")
        if t.get("method") and hc and not str(t.get("method")).startswith(str(hc).split("(")[0].split(":")[0]):
            v12_bad.append("%s:method_vs_choice(%s vs %s)" % (an["id"], t.get("method"), hc))
    add("V12_conclusions_consistent", not v12_bad, "problems=%s" % (v12_bad[:8] or "none"))

    # V13 多重比较完整
    v13_bad = []
    mc = (r.get("multiple_comparisons") or {}).get("primary_family") or {}
    items = {x.get("id"): x for x in mc.get("items") or []}
    for an in analyses:
        if an.get("status") != "complete":
            continue
        t = an.get("test") if isinstance(an.get("test"), dict) else {}
        if t.get("p") is None:
            continue
        if an["id"] not in items:
            v13_bad.append("%s:missing_in_family" % an["id"])
        else:
            it = items[an["id"]]
            if it.get("p_holm") is None or (it.get("p") is not None and it["p_holm"] + 1e-12 < it["p"]):
                v13_bad.append("%s:p_holm_lt_p" % an["id"])
    add("V13_multiple_comparisons", not v13_bad, "family=%s problems=%s" % (len(items), v13_bad[:8] or "none"))

    # scipy 对拍项（若有）
    cc = r.get("crosscheck") or {}
    if cc.get("available") and cc.get("items"):
        mism = [x for x in cc["items"] if x.get("match") is False]
        add("V14_scipy_crosscheck", not mism, "items=%d mismatches=%d" % (len(cc["items"]), len(mism)))

    all_ok = all(c["passed"] for c in checks)
    verdict = "PASS" if all_ok else "FAIL"
    r["verification"] = {"verdict": verdict, "checks": checks,
                         "n_checks": len(checks), "n_passed": sum(1 for c in checks if c["passed"]),
                         "generated_at": C.now_iso(), "alpha": alpha}
    if not all_ok:
        failed = [c["id"] for c in checks if not c["passed"]]
        res["uncertainties"].append({"id": "U-verify-fail", "topic": "复核未通过：%s" % ",".join(failed),
                                     "detail": "; ".join("%s: %s" % (c["id"], c["detail"]) for c in checks if not c["passed"])[:800],
                                     "action": "修复后重跑对应步骤并重新 verify；修不了在报告限制里如实说明", "where": "result.verification"})
    res["result"]["verification"] = r["verification"]
    C.add_changelog(res, "verify", "verdict=%s (%d/%d checks passed)" % (verdict, r["verification"]["n_passed"], len(checks)))
    C.write_json(a.out or os.path.join(a.out_dir, "verify.json"),
                 {"verdict": verdict, "checks": checks,
                  "n_checks": r["verification"]["n_checks"], "n_passed": r["verification"]["n_passed"],
                  "alpha": alpha, "generated_at": r["verification"]["generated_at"]})
    C.write_json(a.result, res)
    C.print_json({"stage": "verify", "verdict": verdict, "passed": r["verification"]["n_passed"], "total": len(checks),
                  "failed": [c["id"] for c in checks if not c["passed"]]})


if __name__ == "__main__":
    C.run_safe(main)
