#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""analyze.py — Step 2：推断分析计划 + 假设检验 + 效应量 + 置信区间（纯标准库）。

流程：
  1. 读 work/parsed.json（qc.py 规范化后的表）、work/texts.json（task.md 等）、/input/case.json；
     若题面/案例含只读 SQL（SELECT/WITH）则在 SQLite 上执行，查询结果作为派生表参与分析。
  2. 生成分析计划 result.analysis_plan：显式请求（case.json 的 analysis_request/questions/... 或
     题面中的动词+列名）优先；无显式请求时按以下规则自动计划（上限 8 条，全部可追溯）：
       - 组间比较：低基数分组列（2–8 水平）× 数值列（题面点名的优先，否则按列序前 4）；
       - 配对比较：识别 pre/post、before/after、_1/_2 等成对数值列且题面提到配对/前后；
       - 相关：题面提到相关，或没有分组可做时对数值列两两 Pearson 取 |r| 前 3；
       - 回归：题面提到回归/预测/影响时做 OLS（因变量优先点名列，否则与其它列 |r| 最高者）；
       - 分类关联：两个低基数类别列且题面提到卡方/关联/比例（或没有数值列时）。
  3. 每条分析：先做假设检验（正态性：scipy Shapiro-Wilk 优先，其次 D'Agostino-Pearson/Jarque-Bera；
     方差齐性：Brown-Forsythe Levene、经典 Levene、Bartlett），按确定性规则选检验：
       两组：正态且方差齐 → Student t；正态方差不齐 → Welch t；非正态/无法判定 → Mann-Whitney U
       多组：正态且方差齐 → 单因素 ANOVA；正态方差不齐 → Welch ANOVA；非正态/无法判定 → Kruskal-Wallis
       配对：差值正态 → 配对 t；否则 Wilcoxon 符号秩
       相关：两变量均正态 → Pearson；否则 Spearman
     显著的多组 → 成对事后比较 + Holm 校正。
  4. 效应量（Cohen's d / Hedges' g + CI、rank-biserial、Cliff's δ + 确定性 bootstrap CI、
     η²/ω²、ε²、d_z、Cramér's V、r²）与置信区间全部给出；显著性判断始终与 CI 一致性记录。
  5. 敏感性：精确重复行剔除后、异常值剔除后各重算主检验（记录了是否改变结论）；
     多检验族做 Holm 校正（主检验族标注为探索性）。
  6. scipy 可用时做逐条对拍（result.crosscheck），不影响主结果。

键归属：result.analysis_plan / descriptives / analyses / multiple_comparisons / crosscheck /
database / queries。退出码恒 0；单条分析失败只影响自身（status=error 并写明原因）。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import statlib as S  # noqa: E402
import intake as I  # noqa: E402
import qc as Q  # noqa: E402

SEED = 20261225
N_BOOT = 600
MAX_ANALYSES = 8

INTENT_PATTERNS = {
    "paired": [r"\bpaired\b", r"配对", r"前后", r"pre[\s_-]*post", r"before\s*(and|vs\.?|versus)?\s*after",
               r"\bpre\b.{0,20}\bpost\b", r"同一.{0,6}(批|组|对象)", r"重复测量", r"baseline.{0,20}follow"],
    "correlation": [r"correlat", r"相关(关系|性|分析)?", r"association\s+between", r"relationship\s+between",
                    r"关联(性|分析)?"],
    "regression": [r"regression", r"回归", r"predict", r"预测", r"\bols\b", r"linear\s+model",
                   r"影响(因素|程度)?", r"决定因素", r"determinant"],
    "chisq": [r"chi[\s-]*square", r"\bchi2\b", r"卡方", r"contingency", r"列联", r"比例(差异|比较)",
              r"independent\s+of", r"是否独立", r"association\s+test"],
    "group": [r"\bdiffer", r"difference", r"compare", r"comparison", r"\banova\b", r"\bt[\s-]*test\b",
              r"\bttest\b", r"mann[\s-]*whitney", r"kruskal", r"wilcoxon", r"差异", r"比较", r"组间",
              r"不同(组|类别|水平|品种|species|class)", r"方差分析", r"显著", r"significan", r"mean\s+(of|for)\s+each"],
    "descriptive": [r"describ", r"summary\s+stat", r"描述(统计|性)", r"汇总", r"分布(特征|形态)?", r"概括",
                    r"clean|清洗|preprocess|预处理"],
}
GROUP_HINT_RE = re.compile(r"(group|grp|class|category|cat|type|kind|treatment|trt|arm|species|sex|gender|"
                           r"site|center|centre|level|grade|stage|cluster|cohort|status|outcome_group|条件|组别|分组|"
                           r"类别|类型|处理|品种|性别|组|等级|分期|中心)", re.I)
TARGET_HINT_RE = re.compile(r"(target|dependent|outcome|response|label|y$|strength|price|medv|result|score|"
                            r"因变量|结果|目标|响应|强度|得分|评分)", re.I)
ID_LIKE_RE = re.compile(r"(^id$|_id$|^id_|^no$|^index$|序号|编号)", re.I)


def get_texts(work_dir):
    texts = C.read_json(os.path.join(work_dir, "texts.json"), []) or []
    out = []
    for t in texts:
        if isinstance(t, dict) and isinstance(t.get("text"), str):
            out.append(t)
    return out


def build_blob(case, texts):
    parts = []
    if isinstance(case, dict):
        skip = {"datasets", "records", "data", "tables", "rows", "output_contract"}
        for k, v in case.items():
            if k in skip:
                continue
            if isinstance(v, str):
                parts.append(v)
            elif isinstance(v, (list, dict)):
                try:
                    parts.append(json.dumps(v, ensure_ascii=False))
                except Exception:
                    pass
    for t in texts:
        p = (t.get("path") or "").lower()
        if p.endswith(".md") or "task" in p or "readme" in p or "contract" in p or "dictionary" in p or "codebook" in p:
            parts.append(t["text"])
    return "\n".join(parts).lower()


def detect_intents(blob):
    out = {}
    for k, pats in INTENT_PATTERNS.items():
        hits = 0
        for p in pats:
            try:
                hits += len(re.findall(p, blob))
            except Exception:
                pass
        out[k] = hits
    return out


def mentioned_columns(columns, blob):
    """列名（含去掉单位后的基名）在题面文本中出现 → 点名集合。"""
    out = []
    for c in columns:
        base, _u = Q.split_header_unit(c)
        for nm in (c, base):
            if nm and len(str(nm)) >= 2 and re.search(r"(?<![a-z0-9_])%s(?![a-z0-9_])" % re.escape(str(nm).lower()), blob):
                if c not in out:
                    out.append(c)
                break
    return out


def extract_explicit_specs(case, blob, tables):
    """从 case.json 抽显式分析请求（list/dict/str）。返回 [{raw, type, group, value, x, y, predictors, paired, alpha, question}]。"""
    specs = []
    if not isinstance(case, dict):
        return specs
    for key in ("analysis_request", "analysis_plan", "requests", "questions", "tasks", "hypotheses",
                "analyses", "research_questions", "spec", "analysis_spec"):
        v = case.get(key)
        if v is None:
            continue
        items = v if isinstance(v, list) else [v]
        for it in items:
            sp = {"raw": it}
            if isinstance(it, dict):
                t = str(it.get("type") or it.get("intent") or it.get("kind") or it.get("method") or "").lower()
                sp["question"] = it.get("question") or it.get("title") or it.get("name") or it.get("text")
                sp["group"] = it.get("group") or it.get("group_by") or it.get("group_column") or it.get("factor") or it.get("group_var")
                sp["value"] = it.get("value") or it.get("dv") or it.get("outcome") or it.get("dependent") or it.get("value_column") or it.get("y")
                sp["predictors"] = it.get("predictors") or it.get("x") or it.get("independent") or it.get("features") or it.get("vars")
                sp["vars"] = it.get("vars") or it.get("variables") or it.get("columns")
                sp["target"] = it.get("target") or it.get("response") or it.get("y")
                sp["paired"] = it.get("paired")
                _pv = it.get("pair") or it.get("pair_vars") or it.get("pairs") or it.get("pre_post") or it.get("comparison")
                if _pv:
                    sp["pair_vars"] = list(_pv) if isinstance(_pv, (list, tuple)) else [_pv]
                sp["alpha"] = it.get("alpha")
                sp["method"] = t
                sp["type"] = map_type_word(t)
                if sp["group"] and sp["value"] and not sp["type"]:
                    sp["type"] = "group_comparison"
                if sp["type"] == "paired_comparison" and sp["value"] is None and it.get("a"):
                    sp["value"] = [it.get("a"), it.get("b") if it.get("b") else it.get("value2")]
                if isinstance(sp["value"], list) and len(sp["value"]) == 2 and sp["type"] == "paired_comparison":
                    sp["pair_vars"] = sp["value"]
            elif isinstance(it, str):
                low = it.lower()
                sp["question"] = it
                sp["type"] = None
                if any(re.search(p, low) for p in INTENT_PATTERNS["paired"]):
                    sp["type"] = "paired_comparison"
                elif any(re.search(p, low) for p in INTENT_PATTERNS["regression"]):
                    sp["type"] = "regression"
                elif any(re.search(p, low) for p in INTENT_PATTERNS["chisq"]):
                    sp["type"] = "categorical_association"
                elif any(re.search(p, low) for p in INTENT_PATTERNS["correlation"]):
                    sp["type"] = "correlation"
                elif any(re.search(p, low) for p in INTENT_PATTERNS["group"]):
                    sp["type"] = "group_comparison"
                elif any(re.search(p, low) for p in INTENT_PATTERNS["descriptive"]):
                    sp["type"] = "descriptive"
                sp["text"] = it
            else:
                continue
            specs.append(sp)
    return specs


def map_type_word(t):
    t = (t or "").strip().lower()
    m = {"group": "group_comparison", "group_comparison": "group_comparison", "compare": "group_comparison",
         "comparison": "group_comparison", "t_test": "group_comparison", "t-test": "group_comparison",
         "ttest": "group_comparison", "anova": "group_comparison", "one_way_anova": "group_comparison",
         "welch_anova": "group_comparison", "kruskal": "group_comparison", "mann_whitney": "group_comparison",
         "paired": "paired_comparison", "paired_comparison": "paired_comparison", "paired_t": "paired_comparison",
         "wilcoxon": "paired_comparison", "correlation": "correlation", "corr": "correlation",
         "pearson": "correlation", "spearman": "correlation", "regression": "regression", "ols": "regression",
         "linear_regression": "regression", "chi_square": "categorical_association", "chi2": "categorical_association",
         "chisq": "categorical_association", "categorical_association": "categorical_association",
         "descriptive": "descriptive", "descriptives": "descriptive", "summary": "descriptive"}
    return m.get(t)


# ---------------------------------------------------------------- 数据访问
def col_values(tbl, name):
    """返回 [(row_idx, raw_str, float_or_None)]。"""
    cols = tbl["columns"]
    if name not in cols:
        return None
    j = cols.index(name)
    rows = tbl["rows"]
    nums = (tbl.get("numeric") or {}).get(name)
    out = []
    for i, r in enumerate(rows):
        v = None
        if nums is not None and i < len(nums):
            v = nums[i]
        else:
            v = Q.parse_num(r[j])
        out.append((i, r[j], v))
    return out


def col_strings(tbl, name):
    j = tbl["columns"].index(name) if name in tbl["columns"] else None
    if j is None:
        return None
    return [(i, r[j]) for i, r in enumerate(tbl["rows"])]


def find_table(tables, name_hint=None):
    if not tables:
        return None
    if name_hint and isinstance(name_hint, str):
        low = name_hint.lower()
        for t in tables:
            src = t.get("source") or {}
            for k in ("path", "sheet", "sqlite_table"):
                if src.get(k) and low in str(src.get(k)).lower():
                    return t
        for t in tables:
            if low in " ".join(t["columns"]).lower():
                return t
    return tables[0]


def resolve_table_for_column(tables, colname):
    for t in tables:
        if colname in t["columns"]:
            return t
    return None


# ---------------------------------------------------------------- SQL 查询
SQL_RE = re.compile(r"\b(select|with)\b[\s\S]{5,1500}?(?:;|\n\n|$)", re.I)


def run_task_sql(case, tables, intake, blob, out_dir, work_dir, input_root=None):
    """执行题面/case 中的只读 SQL：返回 (derived_tables, query_records)。"""
    queries, out_tables = [], []
    dbs = []
    for f in (intake or {}).get("files") or []:
        if f.get("role") == "table" and f.get("encoding") == "sqlite3":
            fp = f["path"]
            if not os.path.isabs(fp) and input_root:
                fp = os.path.join(input_root, fp)
            dbs.append(os.path.abspath(fp))
    cand_sql = []
    if isinstance(case, dict):
        for key in ("sql", "queries", "query", "sql_queries", "database_query", "sql_query", "database_queries"):
            v = case.get(key)
            if isinstance(v, str):
                cand_sql.append(v)
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str):
                        cand_sql.append(x)
                    elif isinstance(x, dict) and isinstance(x.get("sql"), str):
                        cand_sql.append(x["sql"])
    for x in cand_sql:
        if x and x.strip():
            queries.append({"sql": x.strip(), "origin": "case.json"})
    if not queries:
        texts = C.read_json(os.path.join(work_dir, "texts.json"), []) or []
        sql_re = re.compile(r"(?:^|\n)\s*((?:SELECT|WITH)\b[^;]{10,1500};?)", re.S | re.I)
        for t in texts:
            if not isinstance(t, dict) or not isinstance(t.get("text"), str):
                continue
            p = (t.get("path") or "").lower()
            if not (p.endswith(".md") or p.endswith(".txt") or p.endswith(".sql")):
                continue
            for m in sql_re.finditer(t["text"]):
                q = m.group(1).strip()
                if len(q) >= 12 and any(k in q.lower() for k in ("from", "join")):
                    queries.append({"sql": q, "origin": "text:" + (t.get("path") or "")})
                if len(queries) >= 6:
                    break
    # 去重（同一条 SQL 只跑一次）
    seen_q = set()
    queries = [q for q in queries if not (q["sql"] in seen_q or seen_q.add(q["sql"]))]
    recs = []
    derived = []
    if not dbs:
        return derived, [{"sql": q["sql"], "ok": False, "error": "no_sqlite_database_found", "origin": q["origin"]}
                         for q in queries]
    for qi, q in enumerate(queries[:6]):
        res = I.run_sqlite_query(dbs[0], q["sql"])
        recs.append({"sql": q["sql"], "origin": q["origin"], "ok": res.get("ok"),
                     "error": res.get("error"), "n_rows": len(res.get("rows") or []),
                     "columns": res.get("columns"), "truncated": res.get("truncated", False)})
        if res.get("ok") and res.get("columns"):
            cols = res["columns"]
            tid = "t_sql%02d" % (qi + 1)
            rows = res.get("rows") or []
            norm = []
            for r in rows:
                nr = []
                for c in r:
                    s, _ch = Q.norm_cell(c)
                    nr.append(s)
                norm.append(nr)
            types, numeric, units, base = {}, {}, {}, {}
            for c in cols:
                base_c, u = Q.split_header_unit(c)
                base[c] = base_c
                units[c] = u
                prof = Q.profile_column(c, [nr[cols.index(c)] for nr in norm], {})
                types[c] = prof["kind"]
                if prof["kind"] == "numeric":
                    numeric[c] = [Q.parse_num(nr[cols.index(c)]) for nr in norm]
            derived.append({"table_id": tid, "source": {"path": dbs[0], "sqlite": True, "sql": q["sql"]},
                            "columns": cols, "base_names": [base[c] for c in cols], "types": types,
                            "units": units, "n_rows": len(norm), "rows": norm, "numeric": numeric})
    return derived, recs


# ---------------------------------------------------------------- 计划推断
def pick_group_cols(tbl, blob, mentioned):
    cands = []
    for c in tbl["columns"]:
        k = tbl["types"].get(c)
        if k not in ("categorical", "numeric"):
            continue
        if ID_LIKE_RE.search(c):
            continue
        vals = [v for _i, v in col_strings(tbl, c) if v != ""]
        uniq = []
        seen = set()
        for v in vals:
            if v not in seen:
                seen.add(v)
                uniq.append(v)
        nu = len(uniq)
        if nu < 2 or nu > 8:
            continue
        if k == "numeric":
            # 数值列作为分组变量：必须是整数取值且 ≤8 个不同值（如 sex=0/1、class=1/2/3）
            if nu > 8 or any(abs(v - round(v)) > 1e-9 for v in (Q.parse_num(u) for u in uniq) if v is not None):
                continue
        score = 0.0
        if c in mentioned:
            score += 5
        if GROUP_HINT_RE.search(c):
            score += 3
        if 2 <= nu <= 5:
            score += 1
        score -= 0.01 * abs(nu - 3)
        score -= 0.001 * (tbl["columns"].index(c))
        cands.append((score, c, nu))
    cands.sort(key=lambda x: (-x[0], x[1]))
    return [c for _s, c, _n in cands]


def pick_value_cols(tbl, group_col, mentioned, limit=4):
    nums = []
    for c in tbl["columns"]:
        if c == group_col:
            continue
        if tbl["types"].get(c) != "numeric":
            continue
        if ID_LIKE_RE.search(c):
            continue
        vals = tbl.get("numeric", {}).get(c) or []
        if sum(1 for v in vals if v is not None) < 4:
            continue
        nums.append(c)
    if not nums:
        return []
    preferred = [c for c in nums if c in mentioned]
    rest = [c for c in nums if c not in preferred]
    ordered = preferred + rest
    return ordered[:limit]


def numeric_columns(tbl):
    out = []
    for c in tbl["columns"]:
        if tbl["types"].get(c) == "numeric" and not ID_LIKE_RE.search(c):
            vals = tbl.get("numeric", {}).get(c) or []
            if sum(1 for v in vals if v is not None) >= 4:
                out.append(c)
    return out


def categorical_columns(tbl):
    out = []
    for c in tbl["columns"]:
        if tbl["types"].get(c) not in ("categorical", "text"):
            continue
        if ID_LIKE_RE.search(c):
            continue
        vals = [v for _i, v in col_strings(tbl, c) if v != ""]
        uniq = set(vals)
        if 2 <= len(uniq) <= 8 and len(vals) >= 10:
            out.append(c)
    return out


def find_paired_pairs(tbl):
    """识别成对数值列：pre/post、before/after、t1/t2、_1/_2、前/后、baseline/followup 等。"""
    nums = numeric_columns(tbl)
    pairs = []
    rules = [
        (re.compile(r"^(.*?)[_\- ]?(pre|before|baseline|t0|t1|w0|前|baseline)[_\- ]?(.*)$", re.I),
         re.compile(r"^(.*?)[_\- ]?(post|after|followup|follow_up|t2|w1|后|end)[_\- ]?(.*)$", re.I)),
    ]
    used = set()
    for a in nums:
        for b in nums:
            if a == b or a in used or b in used:
                continue
            ma = re.match(r"^(.*?)[_\-]?(pre|before|baseline)$", a, re.I) or re.match(r"^(.*?)[_\-]?(pre|before)$", a, re.I)
            mb = re.match(r"^(.*?)[_\-]?(post|after|followup|follow_up)$", b, re.I) or re.match(r"^(.*?)[_\-]?(post|after)$", b, re.I)
            if ma and mb and ma.group(1).lower() == mb.group(1).lower():
                pairs.append((a, b, "pre_post_name:" + (ma.group(1) or "same")))
                used.update([a, b])
                continue
            if re.search(r"^(前|治疗前|干预前)", a) and re.search(r"^(后|治疗后|干预后)", b):
                pairs.append((a, b, "zh_before_after_name"))
                used.update([a, b])
            # _1 / _2 或 t1 / t2 同前缀
            m1 = re.match(r"^(.*?)[_\-]?(1|t1|t0)$", a, re.I)
            m2 = re.match(r"^(.*?)[_\-]?(2|t2|t1)$", b, re.I)
            if m1 and m2 and m1.group(1) and m1.group(1).lower() == m2.group(1).lower() and a != b:
                if (m1.group(1) + a[-1:] + b[-1:]).lower() in ("",):
                    continue
                pairs.append((a, b, "numbered_pair_name:" + m1.group(1)))
                used.update([a, b])
    # 去重（a,b 有序）
    seen = set()
    out = []
    for a, b, why in pairs:
        if (a, b) in seen:
            continue
        seen.add((a, b))
        out.append({"a": a, "b": b, "reason": why})
    return out


def build_plan(case, tables, blob, alpha):
    intents = detect_intents(blob)
    all_cols = []
    for t in tables:
        for c in t["columns"]:
            if c not in all_cols:
                all_cols.append(c)
    mentioned = mentioned_columns(all_cols, blob)
    explicit = extract_explicit_specs(case, blob, tables)
    plan, notes = [], []
    if explicit:
        for sp in explicit:
            if not sp.get("type"):
                continue
            t = sp.get("type")
            if t == "group_comparison":
                t = "group_comparison"
            item = {"type": t, "origin": "explicit", "question": sp.get("question"),
                    "alpha": sp.get("alpha") if isinstance(sp.get("alpha"), (int, float)) else None}
            if t == "group_comparison":
                item["group"] = sp.get("group")
                item["value"] = sp.get("value") if not isinstance(sp.get("value"), list) else (sp.get("value") or [None])[0]
            elif t in ("correlation", "categorical_association"):
                if sp.get("vars"):
                    item["vars"] = list(sp["vars"]) if isinstance(sp.get("vars"), list) else [sp["vars"]]
                elif isinstance(sp.get("value"), list):
                    item["vars"] = sp.get("value")
                else:
                    item["value"] = sp.get("value")
                item["predictors"] = sp.get("predictors")
            elif t == "regression":
                item["target"] = sp.get("target") or sp.get("value")
                item["predictors"] = sp.get("predictors") or sp.get("vars")
            elif t == "paired_comparison":
                item["pair"] = sp.get("pair_vars") or sp.get("value")
            elif t == "descriptive":
                item["value"] = sp.get("value")
            plan.append(item)
        notes.append("显式请求 %d 条（来自 case.json 请求字段）" % len(plan))
    else:
        # ---------- 自动计划 ----------
        paired_added = False
        if intents.get("paired", 0) > 0:
            pairs = []
            for t in tables:
                for p in find_paired_pairs(t):
                    pairs.append(dict(p, table_id=t["table_id"]))
            for p in pairs[:3]:
                plan.append({"type": "paired_comparison", "origin": "auto",
                             "pair": [p["a"], p["b"]], "table_id": p["table_id"],
                             "question": "配对差值 %s − %s 是否偏离 0" % (p["a"], p["b"]),
                             "reason": "题面含配对/前后关键词且列名成对（%s）" % p["reason"]})
                paired_added = True
        # 组间比较
        group_items = []
        if not paired_added or intents.get("group", 0) > 0:
            for t in tables:
                gcols = pick_group_cols(t, blob, mentioned)
                if not gcols:
                    continue
                for g in gcols[:2]:
                    vcols = pick_value_cols(t, g, mentioned, limit=4)
                    for v in vcols:
                        group_items.append({"type": "group_comparison", "origin": "auto",
                                            "group": g, "value": v, "table_id": t["table_id"],
                                            "question": "不同 %s 组间 %s 是否存在差异" % (g, v),
                                            "reason": "分组列 %s（%d 水平）× 数值列 %s" % (
                                                g, len(set(v for _i, v in col_strings(t, g) if v != "")), v)})
                    if len(group_items) >= 4:
                        break
                if len(group_items) >= 4:
                    break
        # 相关
        want_corr = intents.get("correlation", 0) > 0 or (not group_items and not paired_added)
        if want_corr:
            for t in tables:
                nums = numeric_columns(t)
                if len(nums) < 2:
                    continue
                pairs = []
                # 若题面点名 ≥2 个数值列，只算点名对的组合
                named_nums = [c for c in nums if c in mentioned]
                if len(named_nums) >= 2:
                    cand = [(named_nums[i], named_nums[j]) for i in range(len(named_nums)) for j in range(i + 1, len(named_nums))]
                else:
                    cand = [(nums[i], nums[j]) for i in range(len(nums)) for j in range(i + 1, len(nums))]
                # 计算 |r| 排序（只用成对完整行）
                for a, b in cand[:60]:
                    va = {i: v for i, _s, v in col_values(t, a) if v is not None}
                    vb = {i: v for i, _s, v in col_values(t, b) if v is not None}
                    idx = [i for i in va if i in vb]
                    if len(idx) < 4:
                        continue
                    r = S.pearson([va[i] for i in idx], [vb[i] for i in idx])
                    if r.get("ok"):
                        pairs.append((abs(r["r"]), a, b))
                pairs.sort(key=lambda x: (-x[0], x[1], x[2]))
                for _ab, a, b in pairs[:3]:
                    plan.append({"type": "correlation", "origin": "auto", "vars": [a, b],
                                 "table_id": t["table_id"], "question": "%s 与 %s 的相关性" % (a, b),
                                 "reason": "数值列两两 |Pearson r| 前 3（本对 |r| 排序入选）"})
                if len(plan) >= 7:
                    break
        # 回归
        if intents.get("regression", 0) > 0:
            for t in tables:
                nums = numeric_columns(t)
                if len(nums) < 2:
                    continue
                named = [c for c in nums if c in mentioned]
                target = None
                for c in nums:
                    if TARGET_HINT_RE.search(c) and (not named or c in named):
                        target = c
                        break
                if target is None and named:
                    target = [c for c in named if not TARGET_HINT_RE.search(c)]
                    target = target[-1] if target else None
                if target is None:
                    # 取 |r| 最高的列对中的第二个
                    best = None
                    for a in nums:
                        for b in nums:
                            if a == b:
                                continue
                            va = {i: v for i, _s, v in col_values(t, a) if v is not None}
                            vb = {i: v for i, _s, v in col_values(t, b) if v is not None}
                            idx = [i for i in va if i in vb]
                            if len(idx) < 4:
                                continue
                            r = S.pearson([va[i] for i in idx], [vb[i] for i in idx])
                            if r.get("ok") and (best is None or abs(r["r"]) > best[0]):
                                best = (abs(r["r"]), a, b)
                    if best:
                        target = best[2]
                if target is None:
                    continue
                preds = [c for c in named if c != target][:4]
                if not preds:
                    # 与目标 |r| 最高的一个
                    bestp = None
                    vt = {i: v for i, _s, v in col_values(t, target) if v is not None}
                    for c in nums:
                        if c == target:
                            continue
                        vc = {i: v for i, _s, v in col_values(t, c) if v is not None}
                        idx = [i for i in vt if i in vc]
                        if len(idx) < 4:
                            continue
                        r = S.pearson([vt[i] for i in idx], [vc[i] for i in idx])
                        if r.get("ok") and (bestp is None or abs(r["r"]) > bestp[0]):
                            bestp = (abs(r["r"]), c)
                    if bestp:
                        preds = [bestp[1]]
                if preds:
                    plan.append({"type": "regression", "origin": "auto", "target": target,
                                 "predictors": preds, "table_id": t["table_id"],
                                 "question": "%s 对 %s 的线性回归（OLS）" % (" + ".join(preds), target),
                                 "reason": "题面含回归/预测关键词；因变量=%s，预测变量=%s" % (target, ",".join(preds))})
                break
        # 分类关联
        if intents.get("chisq", 0) > 0 or (not any(p["type"] in ("group_comparison", "correlation", "paired_comparison", "regression") for p in plan)):
            for t in tables:
                cats = categorical_columns(t)
                if len(cats) < 2:
                    continue
                named = [c for c in cats if c in mentioned]
                a, b = (named[0], named[1]) if len(named) >= 2 else (cats[0], cats[1])
                n_valid = sum(1 for _i, x in col_strings(t, a) if x != "")
                if n_valid < 20:
                    continue
                plan.append({"type": "categorical_association", "origin": "auto", "vars": [a, b],
                             "table_id": t["table_id"], "question": "%s 与 %s 是否独立（卡方/列联表）" % (a, b),
                             "reason": "两个低基数类别列（≤8 水平）"})
                break
        if not plan:
            notes.append("未识别出可执行的统计检验（无低基数分组列且题面未点名相关/回归/配对）→ 仅输出描述统计")
        else:
            notes.append("自动计划 %d 条（规则见各 item.reason）" % len(plan))
    # 截断到上限
    plan = plan[:MAX_ANALYSES]
    for i, it in enumerate(plan):
        it["id"] = "A%02d" % (i + 1)
    return {"alpha": alpha, "intents": intents, "mentioned_columns": mentioned,
            "explicit_requests": len(explicit), "notes": notes, "items": plan}


# ---------------------------------------------------------------- 工具
def _finite(x):
    return S._finite(x)


def r6(x):
    return S._r(x)


def holm_adjust(pvals):
    """Holm-Bonferroni 调整：输入 [(key, p)]，返回 {key: p_adj} 与顺序。"""
    items = [(k, p) for k, p in pvals if p is not None and _finite(p)]
    m = len(items)
    order = sorted(range(m), key=lambda i: items[i][1])
    adj = {}
    prev = 0.0
    for rank, i in enumerate(order):
        k, p = items[i]
        a = min(1.0, (m - rank) * p)
        a = max(prev, a)
        adj[k] = a
        prev = a
    return adj


def two_sided_from_ci(ci):
    if not ci:
        return None
    lo, hi = ci.get("low"), ci.get("high")
    if lo is None or hi is None:
        return None
    if lo > 0 or hi < 0:
        return "ci_excludes_zero"
    if lo < 0 < hi:
        return "ci_includes_zero"
    return "ci_edge_zero"


def stratified_bootstrap(groups, stat_fn, B=N_BOOT, seed=SEED, alpha=0.05):
    """分层 bootstrap：各组内有放回重抽样同规模，返回百分位 CI。"""
    import random
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        res_g = []
        for g in groups:
            n = len(g)
            res_g.append([g[rng.randrange(n)] for _ in range(n)])
        try:
            v = stat_fn(res_g)
        except Exception:
            v = None
        if v is not None and _finite(v):
            vals.append(v)
    if len(vals) < max(20, B // 5):
        return None
    vals.sort()
    return {"level": 1.0 - alpha, "low": r6(S.quantile(vals, alpha / 2.0)),
            "high": r6(S.quantile(vals, 1.0 - alpha / 2.0)), "B": B, "seed": seed,
            "method": "stratified_percentile_bootstrap", "valid_resamples": len(vals)}


def unstratified_bootstrap(n, stat_fn, B=N_BOOT, seed=SEED, alpha=0.05):
    """非分层 bootstrap（对行号 0..n-1 重抽样）；stat_fn(idx_list)->float。"""
    return S.bootstrap_ci(stat_fn, n, alpha=alpha, B=B, seed=seed)


def bca_note():
    return "百分位 bootstrap（确定性种子 %d），B=%d，仅作稳健性参考" % (SEED, N_BOOT)


# ---------------------------------------------------------------- 假设检验与决策
def normality_block(groups, alpha):
    items = []
    all_ok = True
    any_assessed = False
    for label, g in groups:
        nm = S.normality(g, alpha)
        items.append({"group": label, "n": len(g), "method": nm.get("method"),
                      "statistic": nm.get("statistic"), "p": nm.get("p"),
                      "normal_at_alpha": nm.get("normal_at_alpha"), "ok": nm.get("ok"),
                      "reason": nm.get("reason"), "secondary": nm.get("secondary")})
        if nm.get("ok"):
            any_assessed = True
            if nm.get("normal_at_alpha") is not True:
                all_ok = False
    return {"per_group": items, "all_assessable": any_assessed,
            "all_normal": bool(any_assessed and all_ok),
            "alpha": alpha,
            "decision": ("正态性不拒绝（各组合格；注意小样本检验效能有限）" if any_assessed and all_ok else
                         ("存在组拒绝正态（p<alpha）" if any_assessed else
                          "样本量过小/常量，正态性无法检验（n<8 且无 scipy Shapiro-Wilk）")),
            "method_preference": "scipy Shapiro-Wilk（若已安装）否则 D'Agostino-Pearson K²（n≥8）；Jarque-Bera 作参考"}


def variance_block(groups, alpha):
    gs = [g for _l, g in groups] if groups and isinstance(groups[0], (list, tuple)) else list(groups)
    bf = S.levene(gs, "median")
    lv = S.levene(gs, "mean")
    bt = S.bartlett(gs)
    for x in (bf, lv, bt):
        if x.get("ok"):
            x["equal_variance_at_alpha"] = bool(x["_p_raw"] >= alpha)
            x.pop("_p_raw", None)
    return {"levene_brown_forsythe": bf, "levene_mean": lv, "bartlett": bt,
            "equal_variance": (bf.get("equal_variance_at_alpha") if bf.get("ok") else None),
            "alpha": alpha,
            "note": "以 Brown-Forsythe（中位数中心）Levene 为主判据，对非正态更稳健；Bartlett 对非正态敏感，仅参考"}


def decide_and_run_groups(groups, alpha):
    """groups: [(label, values)]。返回 (chosen, method_selection, test, effect, assumptions)。"""
    k = len(groups)
    norm = normality_block(groups, alpha)
    var = variance_block(groups, alpha) if k >= 2 else None
    var_ok = (bool(var.get("equal_variance"))
              if var and (var.get("levene_brown_forsythe") or {}).get("ok") else None)
    reasons, rejected = [], []
    test, chosen = None, None
    if k == 2:
        if norm["all_normal"] and var_ok is True:
            chosen = "student_t"
            rejected = [{"method": "welch_t", "why": "方差齐性未拒绝（BF p=%.4g）" % var["levene_brown_forsythe"]["p"]},
                        {"method": "mann_whitney_u", "why": "正态性未拒绝，参数检验效能更高"}]
            test = S.t_test_ind(groups[0][1], groups[1][1], equal_var=True, alpha=alpha)
        elif norm["all_normal"] and var_ok is False:
            chosen = "welch_t"
            rejected = [{"method": "student_t", "why": "方差齐性被拒绝（BF p=%.4g < %.2g）" % (var["levene_brown_forsythe"]["p"], alpha)},
                        {"method": "mann_whitney_u", "why": "正态性未拒绝"}]
            test = S.t_test_ind(groups[0][1], groups[1][1], equal_var=False, alpha=alpha)
        else:
            chosen = "mann_whitney_u"
            why = "正态性被拒绝（p<%.2g）" % alpha if norm["all_assessable"] else "正态性无法检验（样本量小）→ 取不依赖正态假设的检验"
            rejected = [{"method": "t_test", "why": why}]
            test = S.mann_whitney(groups[0][1], groups[1][1], alpha=alpha)
            if not test.get("ok") and test.get("reason") in ("degenerate_variance",):
                test = S.t_test_ind(groups[0][1], groups[1][1], equal_var=False, alpha=alpha)
                chosen = "welch_t(fallback)"
        if not test.get("ok") and chosen != "mann_whitney_u":
            fb = S.mann_whitney(groups[0][1], groups[1][1], alpha=alpha)
            if fb.get("ok"):
                test = fb
                chosen = "mann_whitney_u(fallback:" + str(test.get("reason")) + ")"
        reasons.append("k=2；%s；%s" % (norm["decision"], ("方差齐性=是" if var_ok else "方差齐性=否" if var_ok is False else "方差齐性未判定")))
    else:
        if norm["all_normal"] and var_ok is True:
            chosen = "one_way_anova"
            rejected = [{"method": "welch_anova", "why": "方差齐性未拒绝"}, {"method": "kruskal_wallis", "why": "正态性未拒绝"}]
            test = S.one_way_anova([g for _l, g in groups], alpha=alpha)
        elif norm["all_normal"] and var_ok is False:
            chosen = "welch_anova"
            rejected = [{"method": "one_way_anova", "why": "方差齐性被拒绝（BF p=%.4g < %.2g）" % (var["levene_brown_forsythe"]["p"], alpha)}]
            test = S.welch_anova([g for _l, g in groups], alpha=alpha)
            if not test.get("ok"):
                test = S.kruskal_wallis([g for _l, g in groups], alpha=alpha)
                chosen = "kruskal_wallis(fallback:welch_anova_" + str(test.get("reason")) + ")"
        else:
            chosen = "kruskal_wallis"
            why = "正态性被拒绝（p<%.2g）" % alpha if norm["all_assessable"] else "正态性无法检验（样本量小）→ 取不依赖正态假设的检验"
            rejected = [{"method": "one_way_anova", "why": why}]
            test = S.kruskal_wallis([g for _l, g in groups], alpha=alpha)
        if not test.get("ok") and chosen != "kruskal_wallis":
            fb = S.kruskal_wallis([g for _l, g in groups], alpha=alpha)
            if fb.get("ok"):
                test = fb
                chosen = "kruskal_wallis(fallback)"
        reasons.append("k=%d；%s；%s" % (k, norm["decision"], ("方差齐性=是" if var_ok else "方差齐性=否" if var_ok is False else "方差齐性未判定")))
    test = dict(test or {})
    test.pop("p_raw", None)
    # 去掉内部字段
    for blk in (norm, var):
        if isinstance(blk, dict):
            for sub in blk.values():
                if isinstance(sub, dict):
                    sub.pop("_p_raw", None)
    sel = {"chosen": chosen, "reasons": reasons, "alternatives_rejected": rejected,
           "rule_table": "正态+方差齐→参数(Student t/ANOVA)；正态+方差不齐→Welch；非正态或无法判定→秩检验(MWU/KW)"}
    eff, boot = None, None
    if test.get("ok"):
        if k == 2:
            a, b = groups[0][1], groups[1][1]
            if chosen.startswith("mann_whitney"):
                rb = 2.0 * test["u_a"] / (len(a) * len(b)) - 1.0
                cd = S.cliff_delta(a, b)
                boot = stratified_bootstrap([a, b], lambda gs: S.cliff_delta(gs[0], gs[1]),
                                            B=N_BOOT, seed=SEED, alpha=alpha)
                eff = {"primary": {"name": "rank_biserial", "value": r6(rb), "direction": "positive_means_%s_larger" % groups[0][0],
                                   "interpretation_scale": "|r|≥0.3 小, ≥0.5 中, ≥0.7 大（Cohen 1988 对 r 的惯例）"},
                       "secondary": {"name": "cliffs_delta", "value": cd,
                                     "bootstrap_ci": boot, "bootstrap_note": bca_note()},
                       "median_diff_%s_minus_%s" % (groups[0][0], groups[1][0]):
                           r6(S.median(a) - S.median(b))}
            else:
                g = S.hedges_g(a, b, alpha)
                eff = {"primary": {"name": "hedges_g", "direction": "a_minus_b(%s_minus_%s)" % (groups[0][0], groups[1][0]),
                                   "value": g.get("hedges_g"), "cohens_d": g.get("cohens_d"),
                                   "ci": g.get("ci_g"), "se": g.get("se_g"),
                                   "magnitude": g.get("magnitude_by_abs_g"),
                                   "note": "Hedges' g = Cohen's d × J 小样本校正"},
                       "secondary": {"name": "cohens_d", "value": g.get("cohens_d"), "ci": g.get("ci_d")}}
        else:
            if test.get("method") == "kruskal_wallis":
                eff = {"primary": {"name": "epsilon_squared_rank", "value": test.get("epsilon_squared"),
                                   "note": "ε²=(H−k+1)/(n−k)，秩检验效应量"}}
            else:
                eta = test.get("eta_squared")
                omega = test.get("omega_squared")

                def _eta(res_g):
                    allx = [x for g in res_g for x in g]
                    gm = S.mean(allx)
                    ssb = math.fsum(len(g) * (S.mean(g) - gm) ** 2 for g in res_g)
                    sst = math.fsum((x - gm) ** 2 for x in allx)
                    return ssb / sst if sst > 0 else None

                boot = stratified_bootstrap([g for _l, g in groups], _eta, B=N_BOOT, seed=SEED, alpha=alpha)
                eff = {"primary": {"name": "eta_squared", "value": eta, "bootstrap_ci": boot,
                                   "bootstrap_note": bca_note(),
                                   "interpretation_scale": "0.01 小 / 0.06 中 / 0.14 大（Cohen 1988）"},
                       "secondary": {"name": "omega_squared", "value": omega,
                                     "note": "ω² 对总体解释比例的偏差校正估计"}}
    return chosen, sel, test, eff, {"normality": norm, "variance": var}


def _sens_rerun(groups, chosen, alpha):
    """按已选检验族重算（不重新做假设选择），返回精简 {method, statistic, p, significant}。"""
    try:
        if len(groups) == 2:
            a, b = groups[0][1], groups[1][1]
            if len(a) < 2 or len(b) < 2:
                return {"ok": False, "reason": "insufficient_n_after_filter"}
            if chosen.startswith("mann_whitney"):
                t = S.mann_whitney(a, b, alpha)
            elif chosen.startswith("welch"):
                t = S.t_test_ind(a, b, equal_var=False, alpha=alpha)
            else:
                t = S.t_test_ind(a, b, equal_var=True, alpha=alpha)
        else:
            gs = [g for _l, g in groups]
            if any(len(g) < 2 for g in gs):
                return {"ok": False, "reason": "insufficient_n_after_filter"}
            if chosen.startswith("kruskal"):
                t = S.kruskal_wallis(gs, alpha)
            elif chosen.startswith("welch"):
                t = S.welch_anova(gs, alpha)
            else:
                t = S.one_way_anova(gs, alpha)
        if not t.get("ok"):
            return {"ok": False, "reason": t.get("reason")}
        return {"ok": True, "method": t.get("method"), "statistic": t.get("statistic"),
                "p": t.get("p"), "significant": bool(t.get("significant_at_alpha"))}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}


# ---------------------------------------------------------------- 各分析执行器
def exec_group(tbl, item, alpha, qc_meta, full_meta):
    gcol, vcol = item.get("group"), item.get("value")
    if not gcol or not vcol or gcol not in tbl["columns"] or vcol not in tbl["columns"]:
        return {"status": "error", "error": "group_or_value_column_not_found", "group": gcol, "value": vcol}
    if tbl["types"].get(gcol) == "numeric" and tbl["types"].get(vcol) != "numeric":
        gcol, vcol = vcol, gcol
    if tbl["types"].get(vcol) != "numeric":
        return {"status": "error", "error": "value_column_not_numeric", "value": vcol, "type": tbl["types"].get(vcol)}
    if gcol == vcol:
        return {"status": "error", "error": "group_equals_value"}
    gvals = col_strings(tbl, gcol)
    vvals = col_values(tbl, vcol)
    if gvals is None or vvals is None:
        return {"status": "error", "error": "column_missing"}
    rows_total = tbl["n_rows"]
    groups_map = {}
    order = []
    ex_group = 0
    ex_value = 0
    for (i, g), (j, _s, v) in zip(gvals, vvals):
        if g == "":
            ex_group += 1
            continue
        if v is None:
            ex_value += 1
            continue
        key = g
        if key not in groups_map:
            groups_map[key] = []
            order.append(key)
        groups_map[key].append((i, v))
    groups = [(k, [v for _i, v in groups_map[k]]) for k in order]
    groups = [(k, vs) for k, vs in groups if len(vs) >= 2]
    dropped_groups = [k for k in order if len(groups_map[k]) < 2]
    if len(groups) < 2:
        return {"status": "insufficient_data", "error": "fewer_than_2_groups_with_n>=2",
                "group_counts": {k: len(groups_map[k]) for k in order},
                "excluded": {"missing_group": ex_group, "missing_value": ex_value}}
    descriptives = []
    for k, vs in groups:
        d = S.describe(vs, alpha)
        descriptives.append({"group": k, "n": d["n"], "mean": d["mean"], "sd": d["sd"],
                             "median": d["median"], "q1": d["q1"], "q3": d["q3"], "iqr": d["iqr"],
                             "min": d["min"], "max": d["max"], "ci_mean": d["ci_mean"],
                             "skewness": d["skewness"]})
    chosen, sel, test, eff, assumptions = decide_and_run_groups(groups, alpha)

    # ---- 事后比较（k>=3 且总体显著）
    posthoc = None
    if len(groups) >= 3 and test.get("ok") and test.get("significant_at_alpha"):
        pairs = []
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                la, ga = groups[i]
                lb, gb = groups[j]
                if chosen.startswith("kruskal") or chosen.startswith("mann_whitney"):
                    pr = S.mann_whitney(ga, gb, alpha)
                    if pr.get("ok"):
                        rb = 2.0 * pr["u_a"] / (len(ga) * len(gb)) - 1.0
                        pairs.append({"pair": [la, lb], "method": "mann_whitney_u", "p_raw": pr.get("p_raw"),
                                      "statistic": pr.get("statistic", pr.get("u_a")), "p": pr.get("p"),
                                      "effect": {"rank_biserial": r6(rb), "cliffs_delta": S.cliff_delta(ga, gb)}})
                else:
                    eq = chosen.startswith("student") or chosen.startswith("one_way")
                    pr = S.t_test_ind(ga, gb, equal_var=bool(eq), alpha=alpha)
                    if pr.get("ok"):
                        gg = S.hedges_g(ga, gb, alpha)
                        pairs.append({"pair": [la, lb], "method": pr["method"], "p_raw": pr.get("p_raw"),
                                      "statistic": pr.get("statistic"), "p": pr.get("p"),
                                      "diff": pr.get("diff"), "ci_diff": pr.get("ci_diff"),
                                      "effect": {"hedges_g": gg.get("hedges_g"), "ci_g": gg.get("ci_g")}})
        adj = holm_adjust([("%s vs %s" % (p["pair"][0], p["pair"][1]), p["p_raw"]) for p in pairs])
        for p in pairs:
            key = "%s vs %s" % (p["pair"][0], p["pair"][1])
            p["p_holm"] = r6(adj.get(key))
            p["significant_after_holm"] = bool(adj.get(key) is not None and adj[key] < alpha)
            p.pop("p_raw", None)
        posthoc = {"method": "holm", "family_size": len(pairs), "pairs": pairs,
                   "note": "仅总体检验显著后做事后比较；p_holm 为 Holm-Bonferroni 校正后的双尾 p"}

    # ---- 敏感性：去重 / 剔除异常值
    sensitivity = {}
    try:
        dup_rows = set(full_meta.get("dup_rows") or [])
        out_rows = set(full_meta.get("outlier_rows_by_col", {}).get(vcol) or [])
        if dup_rows:
            gs = [(k, [v for i, v in groups_map[k] if i not in dup_rows]) for k in order]
            gs = [(k, vs) for k, vs in gs if len(vs) >= 2]
            r = _sens_rerun(gs, chosen, alpha)
            if r.get("ok"):
                r["n_removed"] = len(dup_rows)
                r["same_conclusion"] = bool(r["significant"] == bool(test.get("significant_at_alpha")))
            sensitivity["deduplicated_rows"] = r
        if out_rows:
            gs = [(k, [v for i, v in groups_map[k] if i not in out_rows]) for k in order]
            gs = [(k, vs) for k, vs in gs if len(vs) >= 2]
            r = _sens_rerun(gs, chosen, alpha)
            if r.get("ok"):
                r["n_removed"] = len(out_rows)
                r["same_conclusion"] = bool(r["significant"] == bool(test.get("significant_at_alpha")))
            sensitivity["outliers_excluded"] = r
    except Exception as exc:  # noqa: BLE001
        sensitivity["note"] = "sensitivity_failed:%s" % type(exc).__name__

    # ---- CI 与显著性一致性
    ci = test.get("ci_diff")
    cons = None
    if ci is not None and test.get("method") in ("student_t", "welch_t"):
        cons = {"ci_excludes_zero": bool(ci["low"] > 0 or ci["high"] < 0),
                "p_lt_alpha": bool(test.get("significant_at_alpha")),
                "consistent": bool((ci["low"] > 0 or ci["high"] < 0) == bool(test.get("significant_at_alpha")))}
    return {"status": "complete",
            "variables": {"group": gcol, "value": vcol,
                          "group_type": tbl["types"].get(gcol), "value_unit": (tbl.get("units") or {}).get(vcol)},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": rows_total,
                           "n_used": sum(len(vs) for _k, vs in groups),
                           "n_groups": len(groups), "groups_used": [k for k, _ in groups],
                           "groups_dropped_n_lt_2": dropped_groups,
                           "missing_excluded": {"group_empty": ex_group, "value_missing": ex_value},
                           "note": "仅剔除本分析两列中任一缺失的行；其余列缺失不影响"},
            "descriptives": {"groups": descriptives},
            "assumptions": assumptions,
            "method_selection": sel,
            "test": test,
            "effect_size": eff,
            "posthoc": posthoc,
            "ci_significance_consistency": cons,
            "sensitivity": sensitivity or None}


def exec_paired(tbl, item, alpha, qc_meta, full_meta):
    pair = item.get("pair") or []
    if not (isinstance(pair, list) and len(pair) == 2):
        return {"status": "error", "error": "pair_vars_required"}
    a_name, b_name = pair
    if a_name not in tbl["columns"] or b_name not in tbl["columns"]:
        return {"status": "error", "error": "pair_column_not_found", "pair": pair}
    va = col_values(tbl, a_name)
    vb = col_values(tbl, b_name)
    if tbl["types"].get(a_name) != "numeric" or tbl["types"].get(b_name) != "numeric":
        return {"status": "error", "error": "pair_columns_not_numeric"}
    A, B, ex = [], [], {"a_missing": 0, "b_missing": 0, "either_missing": 0}
    for (i, _sa, x), (j, _sb, y) in zip(va, vb):
        if x is None and y is None:
            ex["either_missing"] += 1
            continue
        if x is None:
            ex["a_missing"] += 1
            ex["either_missing"] += 1
            continue
        if y is None:
            ex["b_missing"] += 1
            ex["either_missing"] += 1
            continue
        A.append(x)
        B.append(y)
    if len(A) < 3:
        return {"status": "insufficient_data", "error": "fewer_than_3_complete_pairs", "n_pairs": len(A)}
    diffs = [A[i] - B[i] for i in range(len(A))]
    dn = S.normality(diffs, alpha)
    if dn.get("ok") and dn.get("normal_at_alpha") is True:
        chosen = "paired_t"
        test = S.t_test_paired(A, B, alpha)
        eff = S.paired_effect(A, B, alpha)
        rejected = [{"method": "wilcoxon_signed_rank", "why": "差值正态性未拒绝（p=%.4g）" % dn["p"]}]
    else:
        chosen = "wilcoxon_signed_rank"
        test = S.wilcoxon_signed_rank(diffs, alpha)
        nz = [d for d in diffs if d != 0]
        eff = {"primary": {"name": "wilcoxon_rank_biserial_r",
                           "value": r6((2.0 * test.get("w_plus", 0) - len(nz) * (len(nz) + 1) / 2.0) /
                                       (len(nz) * (len(nz) + 1) / 2.0)) if test.get("ok") and len(nz) else None,
                           "note": "r = (2W+ − n(n+1)/2) / (n(n+1)/2)，正值为 a 较大"},
               "secondary": {"name": "median_diff", "value": test.get("median_diff")}}
        rejected = [{"method": "paired_t", "why": "差值正态性被拒绝或无法检验"}]
    # 均值差 CI（t 区间始终给，作为位置差的区间估计；即使主检验为 Wilcoxon）
    ci_mean = None
    if len(diffs) >= 2:
        md, sdd = S.mean(diffs), S.sd(diffs)
        se = sdd / math.sqrt(len(diffs)) if _finite(sdd) else None
        if se and se > 0:
            tc = S.t_ppf(1.0 - alpha / 2.0, len(diffs) - 1)
            ci_mean = {"level": 1.0 - alpha, "low": r6(md - tc * se), "high": r6(md + tc * se),
                       "method": "t_interval_on_paired_diff"}
    # bootstrap：均值差 CI / 中位数差 CI
    ad = list(zip(A, B))

    def _meandiff(idx):
        return S.mean([ad[i][0] - ad[i][1] for i in idx])

    boot = unstratified_bootstrap(len(ad), _meandiff, B=N_BOOT, seed=SEED, alpha=alpha)
    test = dict(test or {})
    test.pop("p_raw", None)
    sensitivity = {}
    dup_rows = set(full_meta.get("dup_rows") or [])
    if dup_rows:
        A2, B2 = [], []
        for (i, _sa, x), (j, _sb, y) in zip(va, vb):
            if x is None or y is None or i in dup_rows:
                continue
            A2.append(x)
            B2.append(y)
        if len(A2) >= 3 and chosen == "paired_t":
            r = S.t_test_paired(A2, B2, alpha)
            if r.get("ok"):
                r.pop("p_raw", None)
                r["same_conclusion"] = bool(r.get("significant_at_alpha") == bool(test.get("significant_at_alpha")))
                sensitivity["deduplicated_rows"] = r
        elif len(A2) >= 3:
            r = S.wilcoxon_signed_rank([A2[i] - B2[i] for i in range(len(A2))], alpha)
            if r.get("ok"):
                r.pop("p_raw", None)
                r["same_conclusion"] = bool(r.get("significant_at_alpha") == bool(test.get("significant_at_alpha")))
                sensitivity["deduplicated_rows"] = r
    return {"status": "complete",
            "variables": {"pair": [a_name, b_name], "direction": "a_minus_b",
                          "units": [tbl.get("units", {}).get(a_name), tbl.get("units", {}).get(b_name)]},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": tbl["n_rows"], "n_pairs_used": len(A),
                           "missing_excluded": ex},
            "descriptives": {"a": S.describe(A, alpha), "b": S.describe(B, alpha), "diff": S.describe(diffs, alpha)},
            "assumptions": {"normality_of_differences": dn},
            "method_selection": {"chosen": chosen, "alternatives_rejected": rejected,
                                 "reasons": ["配对结构：同一行两列相减；差值正态性判定 → " + chosen]},
            "test": test, "effect_size": eff,
            "ci_mean_diff": ci_mean, "bootstrap_ci_mean_diff": boot,
            "bootstrap_note": bca_note(), "sensitivity": sensitivity or None}


def exec_correlation(tbl, item, alpha, qc_meta, full_meta):
    vs = item.get("vars")
    if not (isinstance(vs, list) and len(vs) == 2):
        if item.get("value") and item.get("predictors"):
            vs = [item.get("value"), item["predictors"][0] if isinstance(item.get("predictors"), list) and item["predictors"] else item.get("predictors")]
        else:
            return {"status": "error", "error": "two_variables_required"}
    a_name, b_name = vs[0], vs[1]
    if a_name not in tbl["columns"] or b_name not in tbl["columns"]:
        return {"status": "error", "error": "column_not_found", "vars": [a_name, b_name]}
    va = col_values(tbl, a_name)
    vb = col_values(tbl, b_name)
    if tbl["types"].get(a_name) != "numeric" or tbl["types"].get(b_name) != "numeric":
        return {"status": "error", "error": "columns_not_numeric"}
    A, B, idx = [], [], []
    for (i, _sa, x), (j, _sb, y) in zip(va, vb):
        if x is None or y is None:
            continue
        A.append(x)
        B.append(y)
        idx.append(i)
    n = len(A)
    if n < 4:
        return {"status": "insufficient_data", "error": "fewer_than_4_complete_pairs", "n": n}
    na = S.normality(A, alpha)
    nb = S.normality(B, alpha)
    both_normal = bool(na.get("ok") and nb.get("ok") and na.get("normal_at_alpha") is True and nb.get("normal_at_alpha") is True)
    pear = S.pearson(A, B, alpha)
    spear = S.spearman(A, B, alpha)
    if both_normal:
        chosen, primary, secondary = "pearson", pear, spear
        sel = {"chosen": chosen, "reasons": ["两变量正态性均未拒绝 → Pearson"],
               "alternatives_rejected": [{"method": "spearman", "why": "正态性未拒绝"}]}
    else:
        chosen, primary, secondary = "spearman", spear, pear
        sel = {"chosen": chosen,
               "reasons": ["至少一变量正态性被拒绝或无法检验 → Spearman 秩相关"],
               "alternatives_rejected": [{"method": "pearson", "why": "正态性假设不满足"}]}
    for r in (pear, spear):
        if r:
            r.pop("p_raw", None)
    # 确定性 bootstrap CI（对 r 重抽样）
    ab = list(zip(A, B))

    def _corr(idx2):
        rr = S.pearson([ab[i][0] for i in idx2], [ab[i][1] for i in idx2])
        return rr.get("r") if rr.get("ok") else None

    boot = unstratified_bootstrap(n, _corr, B=N_BOOT, seed=SEED, alpha=alpha) if chosen == "pearson" else None
    sens = {}
    dup_rows = set(full_meta.get("dup_rows") or [])
    if dup_rows:
        A2 = [A[k] for k in range(n) if idx[k] not in dup_rows]
        B2 = [B[k] for k in range(n) if idx[k] not in dup_rows]
        if len(A2) >= 4:
            r = S.pearson(A2, B2, alpha) if chosen == "pearson" else S.spearman(A2, B2, alpha)
            if r.get("ok"):
                r.pop("p_raw", None)
                r["same_conclusion"] = bool(r.get("significant_at_alpha") == bool(primary.get("significant_at_alpha")))
                sens["deduplicated_rows"] = r
    eff = {"primary": {"name": ("r_squared" if chosen == "pearson" else "rho_squared"),
                       "value": primary.get("r_squared"),
                       "note": "解释方差比例；r=%.4g" % (primary.get("r") or 0)},
           "raw_coefficient": primary.get("r"), "ci": primary.get("ci"), "ci_method": primary.get("ci_method")}
    return {"status": "complete",
            "variables": {"x": a_name, "y": b_name, "units": [tbl.get("units", {}).get(a_name), tbl.get("units", {}).get(b_name)]},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": tbl["n_rows"], "n_used": n,
                           "missing_excluded": tbl["n_rows"] - n},
            "descriptives": {"x": S.describe(A, alpha), "y": S.describe(B, alpha)},
            "assumptions": {"normality": {"x": na, "y": nb, "both_normal": both_normal}},
            "method_selection": sel,
            "test": primary,
            "secondary_test": secondary,
            "effect_size": eff,
            "bootstrap_ci": boot, "bootstrap_note": bca_note() if boot else None,
            "sensitivity": sens or None,
            "plot_data": {"x": A[:300], "y": B[:300], "n": n}}


def _dummy_encode(tbl, preds, y_idx):
    """把预测列（数值/类别）转成设计列；返回 (columns_float, names) 按 y_idx 对齐。"""
    X_cols, names = [], []
    for p in preds:
        if tbl["types"].get(p) == "numeric":
            vals = (tbl.get("numeric") or {}).get(p) or []
            X_cols.append([vals[i] if vals[i] is not None else None for i in y_idx])
            names.append(p)
        else:
            sv = tbl["rows"]
            j = tbl["columns"].index(p)
            levels = sorted(set(r[j] for r in sv if r[j] != ""))
            for lv in levels[1:]:
                X_cols.append([1.0 if sv[i][j] == lv else 0.0 for i in y_idx])
                names.append("%s=%s" % (p, lv))
    return X_cols, names


def exec_regression(tbl, item, alpha, qc_meta, full_meta):
    target = item.get("target") or item.get("value")
    preds = item.get("predictors")
    if isinstance(preds, str):
        preds = [preds]
    if not target or not isinstance(preds, list) or not preds:
        return {"status": "error", "error": "target_and_predictors_required"}
    if target not in tbl["columns"] or any(p not in tbl["columns"] for p in preds):
        return {"status": "error", "error": "column_not_found", "target": target, "predictors": preds}
    if tbl["types"].get(target) != "numeric":
        return {"status": "error", "error": "target_not_numeric"}
    yv = tbl.get("numeric", {}).get(target) or []
    rows = tbl["rows"]
    keep = []
    for i in range(tbl["n_rows"]):
        if yv[i] is None:
            continue
        ok = True
        for p in preds:
            if tbl["types"].get(p) == "numeric":
                if ((tbl.get("numeric", {}).get(p) or [])[i] is None):
                    ok = False
                    break
            else:
                j = tbl["columns"].index(p)
                if rows[i][j] == "":
                    ok = False
                    break
        if ok:
            keep.append(i)
    if len(keep) < len(preds) + 3:
        return {"status": "insufficient_data", "error": "too_few_complete_rows", "n_complete": len(keep)}
    y = [yv[i] for i in keep]
    X_cols, names = _dummy_encode(tbl, preds, keep)
    X_cols = [[float(v) for v in col] for col in X_cols]
    res = S.ols(X_cols, y, names, alpha)
    if not res.get("ok"):
        return {"status": "error", "error": res.get("reason"), "target": target, "predictors": preds}
    # 残差正态性（用未舍入的拟合值/残差）
    resid = res.pop("_residuals", None)
    yhat = res.pop("_fitted", None)
    if resid is None or yhat is None:
        yhat = []
        coefs = res["coefficients"]
        for k in range(len(y)):
            val = coefs[0]["estimate"] or 0.0
            for a in range(len(names)):
                val += (coefs[a + 1]["estimate"] or 0.0) * X_cols[a][k]
            yhat.append(val)
        resid = [y[k] - yhat[k] for k in range(len(y))]
    nr = S.normality(resid, alpha) if len(resid) >= 3 else {"ok": False}
    res["residual_normality"] = nr
    res["target"] = target
    res["predictors"] = preds
    res["design_terms"] = names
    eff = {"primary": {"name": "r_squared", "value": res.get("r_squared"),
                       "note": "adj R²=%s；解释方差比例" % res.get("adj_r_squared")},
           "secondary": {"name": "adj_r_squared", "value": res.get("adj_r_squared")}}
    return {"status": "complete",
            "variables": {"target": target, "predictors": preds,
                          "units": {c: tbl.get("units", {}).get(c) for c in [target] + preds}},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": tbl["n_rows"], "n_used": len(y),
                           "missing_excluded": tbl["n_rows"] - len(y), "listwise_deletion": True,
                           "note": "OLS 采用成对完整行（listwise）；剔除数已记录"},
            "assumptions": {"residual_normality": nr,
                            "linearity_note": "线性设定由模型形式给定；残差-拟合图见 figures，若呈弯曲应改用非线性/加交互项",
                            "homoscedasticity_note": "未做正式检验；可用残差随拟合值扩散目视判断（见 figures/residual_plot.svg）"},
            "method_selection": {"chosen": "ols", "reasons": ["连续型因变量 + 线性设定（OLS）"]},
            "test": res, "effect_size": eff, "sensitivity": None,
            "plot_data": {"y": y[:300], "yhat": yhat[:300]}}
    # 注：plot_data 在 report.py 中用于残差/散点图


def exec_categorical(tbl, item, alpha, qc_meta, full_meta):
    vs = item.get("vars")
    if not (isinstance(vs, list) and len(vs) == 2):
        return {"status": "error", "error": "two_categorical_variables_required"}
    a, b = vs[0], vs[1]
    if a not in tbl["columns"] or b not in tbl["columns"]:
        return {"status": "error", "error": "column_not_found"}
    if tbl["types"].get(a) == "numeric" or tbl["types"].get(b) == "numeric":
        return {"status": "error", "error": "variables_not_categorical"}
    sa = dict(col_strings(tbl, a))
    sb = dict(col_strings(tbl, b))
    pairs = [(sa[i], sb[i]) for i in sa if sa[i] != "" and sb.get(i, "") != ""]
    if len(pairs) < 10:
        return {"status": "insufficient_data", "error": "fewer_than_10_complete_rows", "n": len(pairs)}
    la = sorted(set(x for x, _y in pairs))
    lb = sorted(set(y for _x, y in pairs))
    if len(la) > 10:
        top = sorted(((sum(1 for x, _y in pairs if x == t), t) for t in la), reverse=True)[:8]
        keep_a = set(t for _c, t in top)
        la = sorted(keep_a) + ["其它"]
        pairs = [(x if x in keep_a else "其它", y) for x, y in pairs]
    if len(lb) > 10:
        top = sorted(((sum(1 for _x, y in pairs if y == t), t) for t in lb), reverse=True)[:8]
        keep_b = set(t for _c, t in top)
        lb = sorted(keep_b) + ["其它"]
        pairs = [(x, y if y in keep_b else "其它") for x, y in pairs]
    if len(la) < 2 or len(lb) < 2:
        return {"status": "insufficient_data", "error": "fewer_than_2_levels_in_a_variable"}
    ia = {k: i for i, k in enumerate(la)}
    ib = {k: i for i, k in enumerate(lb)}
    table = [[0] * len(lb) for _ in la]
    for x, y in pairs:
        table[ia[x]][ib[y]] += 1
    res = S.chi_square_test(table, alpha)
    if not res.get("ok"):
        return {"status": "error", "error": res.get("reason")}
    res.pop("p_raw", None)
    if res.get("fisher_exact"):
        res["fisher_exact"].pop("p_raw", None)
    eff = {"primary": {"name": "cramers_v", "value": res.get("cramers_v"),
                       "interpretation_scale": "df*=min(r-1,c-1)；小/中/大 阈值随 df* 变化（Cohen 1988），≈0.1/0.3/0.5 仅作 df*=1 参考"}}
    return {"status": "complete",
            "variables": {"row_var": a, "col_var": b},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": tbl["n_rows"], "n_used": len(pairs),
                           "missing_excluded": tbl["n_rows"] - len(pairs)},
            "descriptives": {"levels_row": la, "levels_col": lb, "contingency_table": table},
            "assumptions": {"expected_count_check": {"min_expected": res.get("min_expected"),
                                                     "pct_cells_lt5": res.get("pct_cells_expected_lt5"),
                                                     "validity_warning": res.get("validity_warning"),
                                                     "rule": "任一期望频数<1 或 >20% 格子期望<5 时卡方近似不可靠；2x2 已附 Fisher 精确 p"}},
            "method_selection": {"chosen": "chi_square", "reasons": ["两个类别变量 → 列联表卡方独立性检验"]},
            "test": res, "effect_size": eff, "sensitivity": None,
            "plot_data": {"levels_row": la, "levels_col": lb, "table": table}}


def exec_descriptive(tbl, item, alpha, qc_meta, full_meta):
    cols = [item.get("value")] if item.get("value") else None
    cols = [c for c in (cols or tbl["columns"]) if c in tbl["columns"]]
    out = {}
    for c in cols:
        if tbl["types"].get(c) == "numeric":
            vals = [v for v in (tbl.get("numeric", {}).get(c) or []) if v is not None]
            if vals:
                out[c] = S.describe(vals, alpha)
        else:
            vals = [v for _i, v in col_strings(tbl, c) if v != ""]
            cnt = {}
            for v in vals:
                cnt[v] = cnt.get(v, 0) + 1
            out[c] = {"n": len(vals), "n_unique": len(cnt),
                      "counts": dict(sorted(cnt.items(), key=lambda kv: -kv[1])[:12])}
    return {"status": "complete", "variables": {"columns": cols},
            "data_scope": {"table_id": tbl["table_id"], "n_total_rows": tbl["n_rows"]},
            "statistics": out, "method_selection": {"chosen": "descriptive", "reasons": ["描述统计（无推断）"]},
            "test": None, "effect_size": None, "sensitivity": None}


EXECUTORS = {"group_comparison": exec_group, "paired_comparison": exec_paired,
             "correlation": exec_correlation, "regression": exec_regression,
             "categorical_association": exec_categorical, "descriptive": exec_descriptive}


def build_descriptive_overview(tables, alpha):
    overview = []
    for t in tables:
        cols = {}
        for c in t["columns"]:
            if t["types"].get(c) == "numeric":
                vals = [v for v in (t.get("numeric", {}).get(c) or []) if v is not None]
                cols[c] = S.describe(vals, alpha) if vals else {"n": 0}
            elif t["types"].get(c) in ("categorical", "text"):
                vals = [v for _i, v in col_strings(t, c) if v != ""]
                cnt = {}
                for v in vals:
                    cnt[v] = cnt.get(v, 0) + 1
                cols[c] = {"n": len(vals), "n_unique": len(cnt),
                           "counts": dict(sorted(cnt.items(), key=lambda kv: -kv[1])[:15])}
            else:
                cols[c] = {"n_non_missing": sum(1 for _i, v in col_strings(t, c) if v != ""), "kind": t["types"].get(c)}
        overview.append({"table_id": t["table_id"], "source": {k: (t.get("source") or {}).get(k) for k in ("path", "sheet", "sqlite_table")},
                         "n_rows": t["n_rows"], "columns": cols})
    return overview


# ---------------------------------------------------------------- 对拍
def crosscheck_analysis(an):
    if not S.scipy_available():
        return None
    kind = an.get("type")
    try:
        if kind == "group_comparison":
            groups = an["descriptives"]["groups"]
            if not groups:
                return None
            m = an["test"].get("method")
            if m in ("student_t", "welch_t"):
                pass
            return None
    except Exception:
        return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--max-analyses", type=int, default=MAX_ANALYSES)
    a = ap.parse_args()
    res = C.load_result(a.result)
    res.setdefault("result", {})
    parsed = C.read_json(os.path.join(a.work_dir, "parsed.json"), {}) or {}
    tables = parsed.get("tables") or []
    intake = C.read_json(os.path.join(a.work_dir, "intake.json"), {}) or {}
    qc_work = C.read_json(os.path.join(a.work_dir, "qc.json"), {}) or {}
    qc_full = C.read_json(os.path.join(a.work_dir, "qc_full.json"), {}) or {}
    case = C.read_json(a.case, {}) or {}
    texts = get_texts(a.work_dir)
    blob = build_blob(case, texts)
    alpha = a.alpha
    if isinstance(case, dict):
        for k in ("alpha", "significance_level"):
            v = case.get(k)
            if isinstance(v, (int, float)) and 0 < float(v) < 0.5:
                alpha = float(v)
    workdir = a.work_dir
    # --- SQL 查询
    derived, recs = run_task_sql(case, tables, intake, blob, a.out_dir, workdir, a.input_root)
    if recs:
        res["result"]["queries"] = {"database_files": [f["path"] for f in (intake.get("files") or [])
                                                          if f.get("encoding") == "sqlite3"],
                                    "executed": recs,
                                    "note": "只读执行（sqlite3 URI mode=ro），拒绝非 SELECT/WITH 语句"}
        if derived:
            tables = tables + derived
            C.write_json(os.path.join(workdir, "parsed_with_sql.json"), {"tables": tables})
            if os.path.join(a.out_dir, "query_results.json") not in (res.get("artifacts") or []):
                res.setdefault("artifacts", []).append(os.path.join(a.out_dir, "query_results.json"))
            C.write_json(os.path.join(a.out_dir, "query_results.json"),
                         {"queries": recs, "derived_tables": [{"table_id": d["table_id"], "sql": d["source"]["sql"],
                                                               "columns": d["columns"], "n_rows": d["n_rows"]} for d in derived]})
    if not tables:
        res["result"]["analysis_plan"] = {"alpha": alpha, "notes": ["无可用数据表（intake 未解析到表）"], "items": []}
        res["result"]["analyses"] = []
        res["uncertainties"].append({"id": "U-analyze-notables", "topic": "无可分析数据表",
                                     "detail": "intake.py 未从 /input 解析到 CSV/XLSX/SQLite/内联表；未执行任何统计检验",
                                     "action": "人工确认输入数据格式；可重跑 intake.py --extra-table 补表",
                                     "where": a.input_root})
        C.write_json(a.result, res)
        C.print_json({"stage": "analyze", "analyses": 0, "reason": "no_tables"})
        return
    plan = build_plan(case, tables, blob, alpha)
    plan["items"] = plan["items"][:a.max_analyses]
    for i, it in enumerate(plan["items"]):
        it["id"] = "A%02d" % (i + 1)
    # 表级 qc 元数据
    qc_meta_by_tid = {t["table_id"]: t for t in (qc_work.get("tables") or [])}
    full_by_tid = {t["table_id"]: t for t in (qc_full.get("tables") or [])}

    analyses = []
    # 描述总览（独立键 result.descriptives）
    res["result"]["descriptives"] = {"alpha": alpha, "tables": build_descriptive_overview(tables, alpha)}

    for it in plan["items"]:
        aid = it["id"]
        tbl = None
        if it.get("table_id"):
            for t in tables:
                if t["table_id"] == it["table_id"]:
                    tbl = t
                    break
        typ = it.get("type")
        if tbl is None:
            col_hint = it.get("value") or it.get("target") or (it.get("vars") or [None])[0] or it.get("group")
            if typ == "paired_comparison" and it.get("pair"):
                col_hint = it["pair"][0]
            tbl = resolve_table_for_column(tables, col_hint) or tables[0]
        qc_meta = qc_meta_by_tid.get(tbl["table_id"], {})
        full_meta = full_by_tid.get(tbl["table_id"], {})
        it["table_id"] = tbl["table_id"]
        entry = {"id": aid, "type": typ, "question": it.get("question") or "",
                 "plan_origin": it.get("origin"), "plan_reason": it.get("reason"),
                 "alpha": alpha, "table_id": tbl["table_id"]}
        try:
            out = EXECUTORS[typ](tbl, it, alpha, qc_meta, full_meta)
        except Exception as exc:  # noqa: BLE001
            out = {"status": "error", "error": "executor_exception:%s:%s" % (type(exc).__name__, exc)}
        entry.update(out)
        analyses.append(entry)

    res["result"]["analyses"] = analyses
    res["result"]["analysis_plan"] = plan
    # ---- 主检验族 Holm 校正（探索性多检验）
    pv = [(an["id"], an.get("test", {}).get("p")) for an in analyses
          if an.get("status") == "complete" and isinstance(an.get("test"), dict) and an["test"].get("p") is not None]
    adj = holm_adjust(pv)
    fam = []
    for an in analyses:
        if an.get("id") in adj:
            fam.append({"id": an["id"], "question": an.get("question"), "p": an.get("test", {}).get("p"),
                        "p_holm": r6(adj[an["id"]]), "significant_raw": bool(an.get("test", {}).get("significant_at_alpha")),
                        "significant_holm": bool(adj[an["id"]] < alpha)})
    res["result"]["multiple_comparisons"] = {
        "alpha": alpha, "primary_family": {"method": "holm", "family_size": len(fam), "items": fam,
                                            "note": "主检验族按 Holm-Bonferroni 校正；主检验 p 仍按原假设逐条报告，校正后结论以 significant_holm 为准"},
        "posthoc": [{"analysis_id": an["id"], "family_size": an["posthoc"]["family_size"],
                     "method": "holm", "pairs": an["posthoc"]["pairs"]}
                    for an in analyses if an.get("posthoc")],
    }
    # ---- scipy 对拍（若环境有）
    cc = {"available": S.scipy_available(), "items": []}
    if cc["available"]:
        for an in analyses:
            try:
                item = crosscheck_one(an, tables)
                if item:
                    cc["items"].append(item)
            except Exception:
                pass
    else:
        cc["note"] = "当前运行环境未安装 scipy；全部统计量由内置 statlib.py（纯标准库）计算，已通过分位数/分布表与穷举对拍"
    res["result"]["crosscheck"] = cc
    C.add_changelog(res, "analyze", "planned %d analysis(es); completed %d; alpha=%s" % (
        len(plan["items"]), sum(1 for an in analyses if an.get("status") == "complete"), alpha))
    C.write_json(a.result, res)
    C.print_json({"stage": "analyze", "alpha": alpha, "plan": [(it["id"], it["type"], it.get("question")) for it in plan["items"]],
                  "status": [(an["id"], an.get("status"), an.get("method_selection", {}).get("chosen"),
                              an.get("test", {}).get("p") if isinstance(an.get("test"), dict) else None) for an in analyses]})


def _tbl_by_id(tables, tid):
    for t in tables:
        if t["table_id"] == tid:
            return t
    return tables[0] if tables else None


def crosscheck_one(an, tables):
    """scipy 对拍：从 parsed 表重建数据，再用 scipy 对应函数重算统计量/p 并比对。"""
    if not S.scipy_available():
        return None
    typ = an.get("type")
    st = an.get("status")
    if st != "complete":
        return None
    tbl = _tbl_by_id(tables, an.get("table_id"))
    if tbl is None:
        return None
    sc = None
    ours = an.get("test") or {}
    try:
        if typ == "group_comparison":
            gcol = an["variables"]["group"]
            vcol = an["variables"]["value"]
            gv = col_strings(tbl, gcol)
            vv = col_values(tbl, vcol)
            gm = {}
            for (i, g), (j, _s, v) in zip(gv, vv):
                if g == "" or v is None:
                    continue
                gm.setdefault(g, []).append(v)
            groups = [gm[k] for k in an["data_scope"]["groups_used"] if k in gm]
            m = ours.get("method")
            if len(groups) == 2:
                if m == "student_t":
                    sc = S.scipy_crosscheck("t_ind", groups[0], groups[1], equal_var=True)
                elif m == "welch_t":
                    sc = S.scipy_crosscheck("t_ind", groups[0], groups[1], equal_var=False)
                elif m == "mann_whitney_u":
                    sc = S.scipy_crosscheck("mw", groups[0], groups[1])
            elif len(groups) >= 3:
                if m == "one_way_anova":
                    sc = S.scipy_crosscheck("anova", *groups)
                elif m == "kruskal_wallis":
                    sc = S.scipy_crosscheck("kruskal", *groups)
                elif m == "welch_anova":
                    sc = S.scipy_crosscheck("anova", *groups)
        elif typ == "paired_comparison":
            a_name, b_name = an["variables"]["pair"]
            va = col_values(tbl, a_name)
            vb = col_values(tbl, b_name)
            A, B, d = [], [], []
            for (i, _sa, x), (j, _sb, y) in zip(va, vb):
                if x is None or y is None:
                    continue
                A.append(x)
                B.append(y)
                d.append(x - y)
            m = ours.get("method")
            if m == "paired_t":
                sc = S.scipy_crosscheck("t_rel", A, B)
            elif m == "wilcoxon_signed_rank":
                sc = S.scipy_crosscheck("wilcoxon", d)
        elif typ == "correlation":
            x, y = an["variables"]["x"], an["variables"]["y"]
            vx = col_values(tbl, x)
            vy = col_values(tbl, y)
            A, B = [], []
            for (i, _sx, a), (j, _sy, b) in zip(vx, vy):
                if a is None or b is None:
                    continue
                A.append(a)
                B.append(b)
            m = ours.get("method")
            if m == "pearson":
                sc = S.scipy_crosscheck("pearson", A, B)
            elif m == "spearman":
                sc = S.scipy_crosscheck("spearman", A, B)
        elif typ == "categorical_association":
            table = an["descriptives"]["contingency_table"]
            sc = S.scipy_crosscheck("chi2", table, correction=False)
    except Exception as exc:  # noqa: BLE001
        return {"analysis_id": an.get("id"), "error": "%s: %s" % (type(exc).__name__, exc)}
    if not sc or not sc.get("available"):
        return None
    out = {"analysis_id": an.get("id"), "type": typ, "method": ours.get("method") or an.get("method_selection", {}).get("chosen"),
           "ours": {"statistic": ours.get("statistic"), "p": ours.get("p")},
           "scipy": {"statistic": sc.get("statistic"), "p": sc.get("p")}}
    if sc.get("error"):
        out["scipy"]["error"] = sc["error"]
        return out
    try:
        a1 = abs(float(ours.get("statistic") or 0) - float(sc.get("statistic") or 0))
        a2 = abs(float(ours.get("p") or 0) - float(sc.get("p") or 0))
        rel = a1 / max(1e-12, abs(float(sc.get("statistic") or 0)))
        out["stat_abs_diff"] = round(a1, 8)
        out["stat_rel_diff"] = round(rel, 8)
        out["p_abs_diff"] = round(a2, 8)
        out["match"] = bool(a2 < 1e-6 or rel < 1e-4)
    except Exception:
        out["match"] = None
    return out


if __name__ == "__main__":
    C.run_safe(main)
