#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qc.py — Step 1：数据画像 + 无损清洗（零填补、零删行、零截尾）。

做四件事（每张表）：
  1. 单元格规范化（去空白/零宽字符、统一负号、千分位、缺失标记 → 空）——全部无损可追溯；
  2. 字段画像：数值 / 类别 / 文本 / ID 类型推断、单位（表头括号或数据字典）、
     SQLite 声明类型与内容不一致检查（数据库字段证据）；
  3. 质量检查：缺失（逐列计数与比例）、完全重复行（保留首行并打标）、
     异常值（IQR 1.5/3.0 倍围栏 + 修正 z 分数 MAD>3.5，打标不删除）；
  4. 写出清洗后的表 /app/output/cleaned_<tid>.csv（原列 + _row_id/_exact_dup/_outlier_flags），
     清洗规则逐条登记 result.cleaning_rules（含规则号、动作、命中行数）。

禁忌：不填补缺失、不删除异常/重复行、不做缩尾；一切"改动"都只是格式规范化并记账。
退出码恒 0；失败写 result.uncertainties 与 result.qc，不中断。

键归属：result.qc、result.cleaning_rules、result.cleaned_files（+changlog）。其它键不写。
用法：
  python3 qc.py --case /input/case.json --work-dir /app/work --out-dir /app/output \
      --result /app/output/result.json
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

NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
THOUSANDS_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
UNDERSCORE_INT_RE = re.compile(r"^[+-]?\d{1,3}(?:_\d{3})+(?:\.\d+)?$")
UNIT_RE = re.compile(r"^(.*?)\s*[\(\[]\s*([^\)\]]{1,24})\s*[\)\]]\s*$")
MINUS = {"\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2011": "-", "\ufe63": "-", "\uff0d": "-"}
ZW = {"\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "", "\u00ad": ""}
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "missing", "#n/a", ".", "-", "--",
                  "—", "?", "nil", "\\n"}
ID_NAME_RE = re.compile(r"(^id$|^_id$|_id$|^id_|^no$|^no\.$|^index$|序号|编号|编号$|^sample$|^sample_id$)", re.I)
UNIT_HINT_RE = re.compile(r"(mg|g|l|ml|µl|ul|kg|cm|mm|m|km|°c|c|k|pa|mpa|gpa|hz|s|ms|min|h|%|ppm|ppb|mol|mmol|"
                          r"umol|nm|µm|ug|ng|pg|iu|ml/l|mg/l|ng/ml|days|day|years|year|months|周|天|年|月|日|"
                          r"摄氏度|毫米|厘米|米|千克|克|毫克|微克|纳克|升|毫升|微升|次|个|例|人|元|万元)", re.I)


def norm_cell(v):
    """单元格规范化：返回 (规范化字符串, 是否被规范化过)。无损转换，仅格式层。"""
    if v is None:
        return "", False
    s = str(v)
    orig = s
    for ch, rep in ZW.items():
        if ch in s:
            s = s.replace(ch, rep)
    s = s.replace("\u00a0", " ").replace("\u3000", " ").replace("\u202f", " ").replace("\u2007", " ")
    s = s.strip()
    if s and s[0] in MINUS:
        s = "-" + s[1:]
    if s and s[-1] in MINUS:
        s = s[:-1] + "-"
    if THOUSANDS_RE.match(s):
        s = s.replace(",", "")
    elif UNDERSCORE_INT_RE.match(s):
        s = s.replace("_", "")
    return s, (s != orig)


def parse_num(s):
    if s is None:
        return None
    t = str(s).strip()
    if not t or t.lower() in MISSING_TOKENS:
        return None
    if THOUSANDS_RE.match(t) or UNDERSCORE_INT_RE.match(t):
        t = t.replace(",", "").replace("_", "")
    if not NUM_RE.match(t):
        return None
    try:
        v = float(t)
    except Exception:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def split_header_unit(name):
    """从列名抽取单位：'浓度 (mg/L)' → ('浓度', 'mg/L')；无括号单位返回 (name, None)。"""
    m = UNIT_RE.match(name or "")
    if m and m.group(1).strip():
        unit = m.group(2).strip()
        if UNIT_HINT_RE.search(unit) or len(unit) <= 12:
            return m.group(1).strip(), unit
    return name, None


def find_dictionary(case):
    """从 case.json 找数据字典/单位/缺失码声明：返回 (dict_by_col, missing_tokens, key_cols)。
    支持 case['data_dictionary'|'dictionary'|'variables'|'columns'|'codebook'] 为 dict/list。"""
    by_col, miss, keys = {}, set(), []

    def add(nm, spec):
        if not isinstance(nm, str):
            return
        spec = spec if isinstance(spec, dict) else {"description": spec if isinstance(spec, str) else None}
        d = dict(spec)
        for k in ("unit", "units", "unit_of_measure", "measurement_unit", "单位"):
            if isinstance(d.get(k), str) and d[k].strip() and "unit" not in d:
                d["unit"] = d[k].strip()
            elif isinstance(d.get(k), str) and d[k].strip():
                d["unit"] = d["unit"] or d[k].strip()
        if nm in by_col:
            by_col[nm].update({k: v for k, v in d.items() if v is not None})
        else:
            by_col[nm] = d

    if not isinstance(case, dict):
        return by_col, miss, keys
    for key in ("data_dictionary", "dictionary", "variables", "columns", "codebook", "fields"):
        v = case.get(key)
        if isinstance(v, dict):
            for nm, spec in v.items():
                add(nm, spec)
        elif isinstance(v, list):
            for spec in v:
                if isinstance(spec, dict):
                    nm = spec.get("name") or spec.get("column") or spec.get("field") or spec.get("key")
                    add(nm, spec)
    for key in ("missing_codes", "missing_tokens", "missing_values", "missing_sentinels"):
        v = case.get(key)
        if isinstance(v, list):
            for t in v:
                if isinstance(t, (str, int, float)):
                    miss.add(str(t).strip().lower())
    for key in ("key_columns", "primary_key", "id_columns", "unique_key", "primary_key_columns"):
        v = case.get(key)
        if isinstance(v, str):
            keys.append(v)
        elif isinstance(v, list):
            keys.extend([str(x) for x in v])
    return by_col, miss, keys


def profile_column(name, cells, dict_by_col):
    """列画像：返回 {kind, unit, description, n_non_missing, n_missing, missing_rate, n_unique, ...}。"""
    n = len(cells)
    base, unit_hdr = split_header_unit(name)
    spec = {}
    for k in (name, base):
        if k in dict_by_col:
            spec = dict_by_col[k]
            break
    unit = spec.get("unit") or spec.get("units") or unit_hdr
    non_missing = [c for c in cells if c != ""]
    vals = [parse_num(c) for c in non_missing]
    n_num = sum(1 for v in vals if v is not None)
    nonempty = [c for c in non_missing if c.lower() not in MISSING_TOKENS]
    uniq = []
    seen = set()
    for c in nonempty:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    n_nonmiss = len(nonempty)
    miss = n - n_nonmiss
    kind = "text"
    if n_nonmiss == 0:
        kind = "empty"
    elif n_num >= max(1, int(math.ceil(0.95 * n_nonmiss))) and n_nonmiss > 0:
        kind = "numeric"
    elif ID_NAME_RE.search(base or name) and (n_nonmiss == len(uniq)):
        kind = "id"
    elif n_nonmiss == len(uniq) and n_num == n_nonmiss:
        kind = "id"
    elif 2 <= len(uniq) <= max(12, int(0.05 * max(n, 1))) or len(uniq) <= 12:
        kind = "categorical"
    if kind == "numeric" and ID_NAME_RE.search(base or name):
        kind = "id"
    out = {"name": name, "base_name": base, "kind": kind, "unit": unit, "unit_source":
           ("data_dictionary" if (spec.get("unit") or spec.get("units")) else ("header" if unit_hdr else None)),
           "description": spec.get("description") or spec.get("desc") or spec.get("label"),
           "n_non_missing": n_nonmiss, "n_missing": miss,
           "missing_rate": C_round(miss / float(n)) if n else None,
           "n_unique": len(uniq),
           "unique_sample": uniq[:8] if kind in ("categorical", "text", "id") else None,
           "numeric_parse_rate": C_round(n_num / float(len(non_missing))) if non_missing else None,
           "data_dictionary_declared_kind": spec.get("type") or spec.get("dtype") or spec.get("kind")}
    if kind == "numeric":
        nums = [v for v in vals if v is not None]
        if nums:
            out["min"] = C_round(min(nums))
            out["max"] = C_round(max(nums))
            out["is_integer_valued"] = bool(all(abs(x - round(x)) < 1e-9 for x in nums[:2000]))
    if spec.get("min") is not None or spec.get("max") is not None or spec.get("allowed_range"):
        out["declared_range"] = {"min": spec.get("min"), "max": spec.get("max")}
    return out


def C_round(x, digits=6):
    if x is None:
        return None
    try:
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            return None
        return float(format(x, ".%dg" % max(1, digits)))
    except Exception:
        return x


def outliers_iqr(nums):
    """返回 (indices, fences, stats)；nums: list[(row_idx, value)]。IQR 1.5/3.0 围栏。"""
    if len(nums) < 4:
        return [], None, None
    vals = sorted(v for _, v in nums)
    n = len(vals)

    def q(p):
        h = (n - 1) * p
        lo = int(math.floor(h))
        hi = min(lo + 1, n - 1)
        return vals[lo] * (1 - (h - lo)) + vals[hi] * (h - lo)

    q1, q3 = q(0.25), q(0.75)
    iqr = q3 - q1
    lo15, hi15 = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    lo30, hi30 = q1 - 3.0 * iqr, q3 + 3.0 * iqr
    idx, extreme = [], []
    for i, v in nums:
        if v < lo15 or v > hi15:
            idx.append(i)
            if v < lo30 or v > hi30:
                extreme.append(i)
    stats = {"q1": C_round(q1), "q3": C_round(q3), "iqr": C_round(iqr),
             "lower_fence_1.5": C_round(lo15), "upper_fence_1.5": C_round(hi15),
             "lower_fence_3.0": C_round(lo30), "upper_fence_3.0": C_round(hi30)}
    return idx, extreme, stats


def outliers_mad(nums):
    """修正 z 分数：M_z = 0.6745*(x - median)/MAD，|M_z| > 3.5 记异常（Iglewicz & Hoaglin）。"""
    if len(nums) < 4:
        return [], None
    vals = sorted(v for _, v in nums)
    n = len(vals)
    med = vals[n // 2] if n % 2 == 1 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])
    dev = sorted(abs(v - med) for v in vals)
    mad = dev[n // 2] if n % 2 == 1 else 0.5 * (dev[n // 2 - 1] + dev[n // 2])
    if mad <= 0:
        return [], {"median": C_round(med), "mad": 0.0, "note": "MAD=0，修正z不可用"}
    idx = [i for i, v in nums if abs(0.6745 * (v - med) / mad) > 3.5]
    return idx, {"median": C_round(med), "mad": C_round(mad), "threshold": 3.5}


def check_db_fields(profile, declared, cells_by_col):
    """数据库字段检查（SQLite）：声明类型与内容不一致、空串 vs NULL、数值存成文本。"""
    issues = []
    if not declared:
        return issues
    dmap = {}
    for d in declared:
        if isinstance(d, dict) and d.get("name"):
            dmap[d["name"]] = str(d.get("declared_type") or "").upper()
    for col, p in profile.items():
        dt = dmap.get(col, "")
        if dt == "":
            if p["kind"] == "numeric":
                issues.append({"column": col, "issue": "declared_type_empty_but_numeric",
                               "detail": "SQLite 列声明类型为空（动态类型），内容为数值"})
            continue
        kind = p["kind"]
        if "TEXT" in dt or "CHAR" in dt or "CLOB" in dt:
            if kind == "numeric":
                issues.append({"column": col, "issue": "numeric_stored_as_text",
                               "detail": "声明 %s，但 %.0f%% 非缺失值可解析为数值" %
                               (dt, 100.0 * (p.get("numeric_parse_rate") or 0))})
        elif any(t in dt for t in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC")):
            if kind in ("categorical", "text") and p["n_missing"] < p["n_non_missing"] + p["n_missing"]:
                issues.append({"column": col, "issue": "declared_numeric_but_non_numeric_values",
                               "detail": "声明 %s，但存在非数值内容（可能是缺失码或脏值）" % dt})
        # 空串（''）不是 NULL：规范化后 missing 计数无法区分来源，改用原始扫描提示
        raw_empty = cells_by_col.get(col, {}).get("empty_string_count", 0)
        if raw_empty > 0:
            issues.append({"column": col, "issue": "empty_string_not_null",
                           "detail": "有 %d 个空字符串 ''（不是 NULL），按缺失处理并记录" % raw_empty})
    return issues


def process_table(tbl, dict_by_col, miss_tokens, key_cols, out_dir):
    """处理单张表：规范化、画像、缺失/重复/异常、写 cleaned CSV 与 parsed 数据。"""
    cols = list(tbl["columns"])
    rows = tbl["rows"]
    n = len(rows)
    norm_rows = []
    changed_cells = 0
    empty_string_counts = {}
    miss_hit = {c: 0 for c in cols}
    for r in rows:
        nr = []
        for j, c in enumerate(r):
            s, ch = norm_cell(c)
            if ch:
                changed_cells += 1
            if s == "" and c not in ("", None):
                empty_string_counts[cols[j]] = empty_string_counts.get(cols[j], 0) + 1
            if s != "" and s.lower() in miss_tokens:
                miss_hit[cols[j]] += 1
                s = ""
            nr.append(s)
        norm_rows.append(nr)
    cells_by_col = {}
    profile = {}
    for j, c in enumerate(cols):
        col_cells = [nr[j] for nr in norm_rows]
        cells_by_col[c] = col_cells
        profile[c] = profile_column(c, col_cells, dict_by_col)
    db_issues = check_db_fields(profile, tbl.get("declared_types") or (tbl.get("source") or {}).get("declared_types"),
                                {c: {"empty_string_count": empty_string_counts.get(c, 0)} for c in cols})
    # 缺失
    missing = {}
    rows_with_missing = []
    for i, nr in enumerate(norm_rows):
        miss_cols = [cols[j] for j, v in enumerate(nr) if v == ""]
        if miss_cols:
            rows_with_missing.append(i)
        for c in miss_cols:
            missing.setdefault(c, {"count": 0, "rows": []})
            missing[c]["count"] += 1
            if len(missing[c]["rows"]) < 25:
                missing[c]["rows"].append(i)
    complete_rows = n - len(rows_with_missing)
    # 精确重复行
    seen = {}
    dup_rows = []
    for i, nr in enumerate(norm_rows):
        key = tuple(nr)
        if all(v == "" for v in key):
            continue
        if key in seen:
            dup_rows.append({"row": i, "duplicate_of": seen[key]})
        else:
            seen[key] = i
    # 键重复（如果声明了主键列或存在 id 列）
    keys = [k for k in key_cols if k in cols]
    if not keys:
        for c in cols:
            if profile[c]["kind"] == "id":
                keys = [c]
                break
    key_dups = []
    if keys:
        kseen = {}
        for i, nr in enumerate(norm_rows):
            kt = tuple(nr[cols.index(k)] for k in keys)
            if any(v == "" for v in kt):
                continue
            if kt in kseen:
                key_dups.append({"row": i, "duplicate_of": kseen[kt], "key": list(kt)})
            else:
                kseen[kt] = i
    # 异常值（仅 numeric 列）
    outliers = {}
    numeric = {}
    for j, c in enumerate(cols):
        if profile[c]["kind"] != "numeric":
            continue
        nums = []
        arr = []
        for i, nr in enumerate(norm_rows):
            v = parse_num(nr[j])
            arr.append(v)
            if v is not None:
                nums.append((i, v))
        numeric[c] = arr
        i_idx, i_ext, i_stats = outliers_iqr(nums)
        m_idx, m_stats = outliers_mad(nums)
        if nums:
            outliers[c] = {"iqr_1.5_count": len(i_idx), "iqr_3.0_count": len(i_ext or []),
                           "iqr_rows": i_idx[:50], "extreme_rows": (i_ext or [])[:50],
                           "iqr_fences": i_stats,
                           "mad_count": len(m_idx), "mad_rows": m_idx[:50], "mad_stats": m_stats,
                           "combined_rows": sorted(set(i_idx) | set(m_idx))[:100],
                           "combined_rows_all": sorted(set(i_idx) | set(m_idx))}
    # 写清洗后 CSV（只做格式规范化 + 打标；不删行）
    cleaned_path = os.path.join(out_dir, "cleaned_%s.csv" % tbl["table_id"])
    outlier_flag_map = {}
    for c, o in outliers.items():
        for r in o.get("combined_rows", []):
            outlier_flag_map.setdefault(r, []).append(c)
    dup_set = set(d["row"] for d in dup_rows)
    with open(cleaned_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols + ["_row_id", "_exact_dup", "_exact_dup_of", "_outlier_cols", "_missing_cols"])
        for i, nr in enumerate(norm_rows):
            dup_of = ""
            for d in dup_rows:
                if d["row"] == i:
                    dup_of = d["duplicate_of"]
                    break
            miss_cols = [cols[j] for j, v in enumerate(nr) if v == ""]
            w.writerow(nr + [i, 1 if i in dup_set else 0, dup_of,
                             ";".join(outlier_flag_map.get(i, [])), ";".join(miss_cols)])
    out = {
        "table_id": tbl["table_id"],
        "source": {k: tbl["source"].get(k) for k in ("path", "sha256", "sheet", "encoding",
                                                       "delimiter", "sqlite_table", "sqlite_type")},
        "n_rows": n, "n_cols": len(cols), "columns": cols,
        "column_profiles": profile,
        "types": {c: profile[c]["kind"] for c in cols},
        "units": {c: profile[c]["unit"] for c in cols if profile[c].get("unit")},
        "missing": {
            "per_column": {c: {"count": v["count"],
                               "rate": C_round(v["count"] / float(n)) if n else None,
                               "sample_rows": v["rows"]}
                           for c, v in missing.items()},
            "rows_with_any_missing": len(rows_with_missing),
            "rows_with_any_missing_sample": rows_with_missing[:50],
            "complete_rows": complete_rows,
            "total_cells": n * len(cols),
            "missing_cells": sum(v["count"] for v in missing.values()),
            "missing_tokens_mapped": {c: k for c, k in miss_hit.items() if k},
        },
        "duplicates": {
            "exact_duplicate_rows": len(dup_rows), "exact_duplicates_sample": dup_rows[:50],
            "key_columns": keys, "key_duplicate_rows": len(key_dups), "key_duplicates_sample": key_dups[:50],
        },
        "outliers": outliers,
        "db_fields": {"declared_types": tbl.get("declared_types") or (tbl.get("source") or {}).get("declared_types"),
                      "issues": db_issues,
                      "note": "SQLite 采用动态类型（类型亲和性）；声明类型仅作提示，以内容推断为准"},
        "cleaned_file": cleaned_path,
        "normalized_cells": changed_cells,
        "_full": {"dup_rows": [d["row"] for d in dup_rows],
                  "key_dup_rows": [d["row"] for d in key_dups],
                  "outlier_rows_by_col": {c: o.get("combined_rows_all") or o.get("combined_rows", []) for c, o in outliers.items()}},
        "raw_parse_warnings": tbl.get("parse_warnings") or [],
    }
    parsed = {
        "table_id": tbl["table_id"],
        "source": tbl["source"],
        "columns": cols,
        "base_names": [profile[c]["base_name"] for c in cols],
        "types": {c: profile[c]["kind"] for c in cols},
        "units": {c: profile[c].get("unit") for c in cols},
        "n_rows": n,
        "rows": norm_rows,
        "numeric": numeric,
    }
    return out, parsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--alpha", type=float, default=0.05)
    a = ap.parse_args()
    os.makedirs(a.work_dir, exist_ok=True)
    os.makedirs(a.out_dir, exist_ok=True)
    res = C.load_result(a.result)
    res.setdefault("result", {})
    intake = C.read_json(os.path.join(a.work_dir, "intake.json"), {})
    case = C.read_json(a.case, {})
    tables = (intake or {}).get("tables") or []
    dict_by_col, dict_miss, key_cols = find_dictionary(case if isinstance(case, dict) else {})
    miss_tokens = set(MISSING_TOKENS) | set(dict_miss)

    qc_tables, parsed_tables, rules = [], [], []
    for tbl in tables:
        try:
            q, parsed = process_table(tbl, dict_by_col, miss_tokens, key_cols, a.out_dir)
        except Exception as exc:  # noqa: BLE001
            res["uncertainties"].append({
                "id": "U-qc-%s" % tbl.get("table_id"), "topic": "表 %s 清洗失败" % tbl.get("table_id"),
                "detail": "%s: %s" % (type(exc).__name__, exc),
                "action": "人工检查该表结构后重跑 qc.py", "where": tbl.get("source", {}).get("path")})
            continue
        qc_tables.append(q)
        parsed_tables.append(parsed)

    # 清洗规则登记（按实际命中数，只登记有命中的）
    def rule(rid, action, detail, hits, scope, always=False):
        if hits or always:
            rules.append({"rule_id": rid, "stage": "qc", "action": action, "detail": detail,
                          "rows_or_cells_affected": hits, "scope": scope, "destructive": False})

    for q in qc_tables:
        tid = q["table_id"]
        rule("C01", "strip_whitespace_and_zero_width",
             "去掉首尾空白、NBSP/全角空格与零宽字符（仅格式，不改值）", q["normalized_cells"], tid)
        rule("C02", "unify_minus_sign", "Unicode 负号（−/–/—/－）统一为 ASCII '-'",
             sum(1 for c in q["columns"] if q["column_profiles"][c]["kind"] == "numeric"), tid + ":columns_checked")
        th = sum(v for v in q["missing"]["missing_tokens_mapped"].values())
        rule("C03", "missing_token_to_empty", "缺失标记（NA/N/A/null/./- 等）→ 空，纳入缺失计数；不填补",
             th, tid)
        rule("C04", "flag_exact_duplicates", "完全重复行：保留全部行，_exact_dup=1 并记 duplicate_of；分析按'未去重'与'去重'双口径",
             q["duplicates"]["exact_duplicate_rows"], tid)
        rule("C05", "flag_outliers_iqr_mad", "异常值仅打标（IQR 1.5 倍围栏 ∪ 修正 z>3.5），不删除不缩尾",
             sum(o["combined_rows"].__len__() for o in q["outliers"].values()), tid)
        nb = sum(v["count"] for v in q["missing"]["per_column"].values())
        rule("C06", "no_imputation_no_row_drop", "缺失 %d 个单元格保持不变（空），不填补、不整行删除" % nb,
             nb, tid, always=True)

    parsed = {"tables": parsed_tables, "missing_tokens": sorted(miss_tokens),
              "dictionary_columns": sorted(dict_by_col.keys())}
    C.write_json(os.path.join(a.work_dir, "parsed.json"), parsed)
    C.write_json(os.path.join(a.work_dir, "qc_full.json"), {"tables": [
        {"table_id": q["table_id"], **(q.get("_full") or {})} for q in qc_tables]})
    for q in qc_tables:
        q.pop("_full", None)
    C.write_json(os.path.join(a.work_dir, "qc.json"), {"tables": qc_tables})

    res["result"]["qc"] = {
        "generated_at": C.now_iso(),
        "missing_policy": "不填补、不删行；缺失按列计数并保留为空；成对/成组分析仅剔除该分析所需字段的缺失并记录 n",
        "outlier_policy": "仅打标（IQR 1.5/3.0 围栏 + 修正 z 分数 MAD>3.5）；主分析保留全部有效值，敏感性见 analyses.sensitivity",
        "duplicate_policy": "精确重复行保留并打标；主分析用全部行，同时在敏感性分析给出'去重后'重算结果",
        "tables": [{k: q[k] for k in ("table_id", "source", "n_rows", "n_cols", "types", "units",
                                      "missing", "duplicates", "outliers", "db_fields",
                                      "cleaned_file", "normalized_cells", "column_profiles")} for q in qc_tables],
    }
    res["result"]["cleaning_rules"] = rules
    res["result"]["cleaned_files"] = [q["cleaned_file"] for q in qc_tables]
    for p in [q["cleaned_file"] for q in qc_tables]:
        if p not in (res.get("artifacts") or []):
            res.setdefault("artifacts", []).append(p)
    C.add_changelog(res, "qc", "profiled %d table(s); missing=%d, dup_rows=%d, flagged_outliers=%d" % (
        len(qc_tables),
        sum(q["missing"]["missing_cells"] for q in qc_tables),
        sum(q["duplicates"]["exact_duplicate_rows"] for q in qc_tables),
        sum(sum(o["combined_rows"].__len__() for o in q["outliers"].values()) for q in qc_tables)))
    C.write_json(a.result, res)
    C.print_json({"stage": "qc", "tables": [{"table_id": q["table_id"], "n_rows": q["n_rows"],
                                              "types": q["types"],
                                              "missing_cells": q["missing"]["missing_cells"],
                                              "dup_rows": q["duplicates"]["exact_duplicate_rows"],
                                              "outlier_flags": sum(o["combined_rows"].__len__() for o in q["outliers"].values())}
                                             for q in qc_tables],
                  "rules": len(rules)})


if __name__ == "__main__":
    C.run_safe(main)
