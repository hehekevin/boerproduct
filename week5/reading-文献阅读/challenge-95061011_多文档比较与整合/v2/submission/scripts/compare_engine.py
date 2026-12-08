#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_engine.py — 多文档比较确定性引擎（脚本先行，恒 0 模型请求）。

把「机械对齐 / 可比性判定 / 冲突归因候选」从模型手里收回来，让模型预算只留给
语义抽取与裁决。三个子命令，全部标准库，任何异常降级退出码 0（verdict 写进 JSON）：

  --matrix PAPERS_JSON    按 field × doc 组装比较矩阵，补齐缺失格为 not_reported
  --comparable PAPERS_JSON 六维（task/metric/units/material/pollutant/budget）可比性判定
  --conflicts PAPERS_JSON 结论方向冲突检测 + 归因候选（每条带双方逐字 quote 定位）

输入 schema（papers.json，由模型抽取层写入，逐格绑定原文证据）：
  documents[]  fields[]  cells[]  comparison_dimensions[]
  cell = {field_id, source_document_id, value, units, context, cell_status,
          evidence{source_document_id,paragraph_id,quote}, incomparable_reason}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata

# 七组字段 → 六维可比性维度的机械映射（对象既落 task 也落 pollutant/material 候选）
GROUP_TO_DIM = {
    "对象": ["task", "pollutant", "material"],
    "数据": ["metric"],
    "方法": ["metric"],
    "条件": ["metric"],
    "指标": ["metric", "units"],
    "结论": [],
    "局限": [],
}
DIM_BY_FIELD = {
    "research_object": ["task", "pollutant"],
    "target_pollutant": ["pollutant"],
    "material_system": ["material"],
    "budget_context": ["budget"],
    "budget": ["budget"],
    "evaluation_metric": ["metric"],
    "metric_definition": ["metric"],
    "metric_unit": ["units"],
    "units": ["units"],
    "main_finding": [],
    "conclusion_direction": [],
}
# 方向词：结论方向冲突的机械依据（保守，仅高置信词）
UP_RE = re.compile(r"(?i)(提高|高于|提升|优于|改善|增加|增强|surpass|outperform|improve|increase|higher|superior)")
DOWN_RE = re.compile(r"(?i)(降低|低于|下降|减弱|减少|劣于|worse|decrease|lower|inferior|reduce|degrade)")


def _norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s if s is not None else ""))).lower()


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _cells_of(papers):
    cells = papers.get("cells") or []
    if not cells and isinstance(papers.get("matrix"), list):
        cells = papers["matrix"]
    return cells


def _docs(papers):
    return [str(d.get("source_document_id") or d.get("id")) for d in (papers.get("documents") or [])]


def _fields(papers):
    return [str(f.get("field_id") or f.get("name")) for f in (papers.get("fields") or [])]


def _group(field_id, fields_def):
    for f in fields_def:
        if f.get("field_id") == field_id and f.get("group"):
            return f["group"]
    return ""


def cmd_matrix(papers_path):
    papers = load(papers_path)
    cells = _cells_of(papers)
    docs = _docs(papers)
    fields = _fields(papers)
    # 组装 grid：doc × field，缺格补 not_reported
    grid = {}
    for c in cells:
        if not isinstance(c, dict):
            continue
        key = (str(c.get("field_id")), str(c.get("source_document_id")))
        grid[key] = c
    matrix = []
    n_reported = n_notrep = n_notcomp = 0
    for fid in fields:
        for doc in docs:
            c = grid.get((fid, doc))
            if c is None:
                c = {"field_id": fid, "source_document_id": doc, "value": None,
                     "units": "", "context": "原文未报告", "cell_status": "not_reported",
                     "evidence": {}, "incomparable_reason": None}
            else:
                c = dict(c)
                c.setdefault("incomparable_reason", None)
            st = c.get("cell_status")
            if st == "reported":
                n_reported += 1
            elif st == "not_comparable":
                n_notcomp += 1
            else:
                n_notrep += 1
                c["cell_status"] = "not_reported"
            matrix.append(c)
    out = {"schema": "compare/matrix@2", "fields": fields, "n_docs": len(docs),
           "matrix": matrix,
           "coverage": {"cells": len(matrix), "reported": n_reported,
                        "not_reported": n_notrep, "not_comparable": n_notcomp}}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def cmd_comparable(papers_path):
    papers = load(papers_path)
    cells = _cells_of(papers)
    docs = _docs(papers)
    fields_def = papers.get("fields") or []
    dims = papers.get("comparison_dimensions") or ["task", "metric", "units", "material", "pollutant", "budget"]
    # 每个维度收集相关 field 下各文档的取值
    verdicts = []
    comparable_subset = []
    for dim in dims:
        vals = {}
        for c in cells:
            if not isinstance(c, dict):
                continue
            fid = str(c.get("field_id"))
            if c.get("cell_status") != "reported":
                continue
            dims_of = DIM_BY_FIELD.get(fid) or []
            grp = _group(fid, fields_def)
            for d in (GROUP_TO_DIM.get(grp) or []):
                if d not in dims_of:
                    dims_of = dims_of + [d]
            if dim not in dims_of:
                continue
            doc = str(c.get("source_document_id"))
            # 口径 = 值 + 单位 归一；指标口径用 context 辅助
            unit = _norm(c.get("units"))
            v = _norm(c.get("value"))
            # 数值字段：只比较单位和指标口径，不比具体数值（数值差异要归因，不是不可比）
            if dim in ("units",):
                key = unit
            else:
                txt = _norm(c.get("value")) or _norm(c.get("context"))
                key = txt[:60]
            vals.setdefault(doc, set()).add(key or "?")
        ndocs = len(vals)
        if ndocs < 2:
            verdicts.append({"dimension": dim, "comparable": "N/A",
                             "reason": "该维度有值的文档不足 2 篇（样本过少，不做定量合并）"})
            continue
        # 跨文档该维度取值族（并集）是否收敛
        distinct = set()
        for doc in docs:
            for k in vals.get(doc, set()):
                distinct.add(k)
        n_distinct = len(distinct)
        if dim == "units":
            ok = n_distinct <= 1
        else:
            # 非单位维度：每组文档内部口径需一致（各文档内部取值数=1 表示口径统一）
            ok = n_distinct <= ndocs  # 每个文档至少一种口径；真正"同口径"要求跨文档一致
            ok = all(len(vals.get(doc, set())) <= 1 for doc in vals) and n_distinct <= 1
        if ok and n_distinct <= 1:
            verdicts.append({"dimension": dim, "comparable": "full",
                             "reason": "该维度取值口径一致，可直接比较"})
            comparable_subset.append(dim)
        else:
            verdicts.append({"dimension": dim, "comparable": "subset_only",
                             "reason": "该维度跨文档存在 %d 种口径，只能在可比子集内比较" % n_distinct,
                             "distinct_subset": sorted(distinct)[:6]})
    out = {"schema": "compare/comparable@2", "verdicts": verdicts,
           "comparable_subset": comparable_subset,
           "pooled": False,
           "note": "pooled 恒 false：不同数据集/材料/口径绝不合并进定量综合"}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _direction_values(cells, fid):
    """返回 (doc -> 方向词), 只认结论/主要结果字段，逐字 quote 保留。"""
    by_doc = {}
    for c in cells:
        if not isinstance(c, dict) or c.get("cell_status") != "reported":
            continue
        if str(c.get("field_id")) not in ("main_finding", "conclusion_direction", "main_result", "metrics"):
            continue
        v = str(c.get("value") or "")
        up = bool(UP_RE.search(v))
        down = bool(DOWN_RE.search(v))
        if up or down:
            by_doc.setdefault(str(c.get("source_document_id")), []).append(
                {"text": v, "direction": "up" if up else "down",
                 "evidence": c.get("evidence") or {}})
    return by_doc


def cmd_conflicts(papers_path):
    papers = load(papers_path)
    cells = _cells_of(papers)
    docs = _docs(papers)
    by_doc = _direction_values(cells, None)
    ups = {d for d, lst in by_doc.items() if any(x["direction"] == "up" for x in lst)}
    downs = {d for d, lst in by_doc.items() if any(x["direction"] == "down" for x in lst)}
    conflicts = []
    if ups and downs:
        # 归因候选 = 跨文档有差异的字段（对象/材料/条件等），逐字段聚合跨文档差异
        field_vals = {}
        for c in cells:
            if not isinstance(c, dict) or c.get("cell_status") != "reported":
                continue
            fid = str(c.get("field_id"))
            if fid in ("main_finding", "conclusion_direction", "main_result", "metrics"):
                continue
            doc = str(c.get("source_document_id"))
            key = _norm(c.get("value"))[:40] or _norm(c.get("context"))[:40]
            field_vals.setdefault(fid, {}).setdefault(doc, key)
        for fid, docmap in field_vals.items():
            if len(set(docmap.values())) > 1:
                diffs.append(fid)
        for d in sorted(ups):
            for dd in sorted(downs):
                uq = by_doc[d][0]["evidence"]
                dq = by_doc[dd][0]["evidence"]
                conflicts.append({
                    "what": "结论方向冲突：%s（提升）vs %s（降低）" % (d, dd),
                    "docs": [d, dd],
                    "attribution_dimension": "object" if diffs else "unattributable",
                    "attribution_candidates": diffs or ["未能机械归因——需人工按原文裁决"],
                    "attribution_basis": "方向冲突归因到跨文档有差异的字段；每个取值随口径记录",
                    "quotes": [uq, dq]})
    out = {"schema": "compare/conflicts@2", "n_conflicts": len(conflicts),
           "conflicts": conflicts,
           "papers_up": sorted(ups), "papers_down": sorted(downs),
           "note": "结论方向冲突的机械候选；具体条件差异由模型按原文裁决后回填 attribution"}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix")
    ap.add_argument("--comparable")
    ap.add_argument("--conflicts")
    a = ap.parse_args()
    if a.matrix:
        return cmd_matrix(a.matrix)
    if a.comparable:
        return cmd_comparable(a.comparable)
    if a.conflicts:
        return cmd_conflicts(a.conflicts)
    ap.error("choose --matrix / --comparable / --conflicts")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # 任何异常降级退出码 0，verdict 不在控制台崩溃
        print(json.dumps({"ok": False, "degraded": str(e)}, ensure_ascii=False))
        sys.exit(0)