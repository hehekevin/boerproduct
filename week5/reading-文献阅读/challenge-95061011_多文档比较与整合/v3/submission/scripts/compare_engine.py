#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compare_engine.py — 多文档比较确定性引擎（v3，0 模型请求）。

子命令：
  --matrix PAPERS.json      按 field × doc 组装完整矩阵，缺格补 not_reported
  --comparable PAPERS.json  六维可比性（task/metric/units/material/pollutant/budget）等价类划分
  --conflicts PAPERS.json   结论方向/数值差异候选 + 归因候选字段
  --render RESULT.json --out-dir DIR   渲染 comparison_matrix.md / comparison_matrix.csv
  --finalize RESULT.json    把 output_contract 契约键按语义补齐为非空值
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import unicodedata

DIMS = ["task", "metric", "units", "material", "pollutant", "budget"]
DIM_TOKENS = {
    "task": ("task", "objective", "aim", "question", "research_object", "theme", "goal"),
    "metric": ("metric", "evaluation", "indicator", "performance", "outcome"),
    "units": ("unit",),
    "material": ("material", "catalyst", "adsorbent", "membrane", "electrode", "photocatalyst", "sorbent"),
    "pollutant": ("pollutant", "contaminant", "dye", "target_compound", "target_pollutant", "adsorbate"),
    "budget": ("budget", "cost", "price", "expense", "economic"),
}
UP_RE = re.compile(r"(?i)(提高|高于|提升|优于|改善|增加|增强|surpass|outperform|outperformed|improve[sd]?|"
                   r"increase[sd]?|higher|superior|enhance[sd]?|better than|优于)")
DOWN_RE = re.compile(r"(?i)(降低|低于|下降|减弱|减少|劣于|worse|decrease[sd]?|lower|inferior|reduce[sd]?|"
                     r"decline[sd]?|limited to|less than)")
CAUSE_RE = re.compile(r"(?i)(because|due to|attribut\w*|owing to|as a result|since|because of|归因|由于|因为)")


def load(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def norm_text(s):
    s = unicodedata.normalize("NFKC", str(s if s is not None else ""))
    s = s.replace("\u00a0", " ").replace("\u200b", "").replace("\u00ad", "")
    return re.sub(r"\s+", " ", s).strip()


def norm_key(s):
    s = norm_text(s).lower()
    s = re.sub(r"[\(（\[【].*?[\)）\]】]", " ", s)
    s = re.sub(r"\b\d+(?:\.\d+)?\s*(?:mg/l|mmol/l|mg|g|%|min|h|°c|k|w)\b", " ", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _cells(papers):
    if isinstance(papers, list):
        return papers
    cells = papers.get("cells") or papers.get("matrix") or []
    return cells if isinstance(cells, list) else []


def _docs(papers):
    if isinstance(papers, dict):
        ds = papers.get("documents") or []
        out = []
        for d in ds:
            if isinstance(d, dict):
                out.append(str(d.get("source_document_id") or d.get("id") or d.get("document_id")))
            else:
                out.append(str(d))
        if out:
            return out
    seen = []
    for c in _cells(papers):
        if isinstance(c, dict) and c.get("source_document_id") and str(c["source_document_id"]) not in seen:
            seen.append(str(c["source_document_id"]))
    return seen


def _fields(papers):
    if isinstance(papers, dict):
        fs = papers.get("fields") or []
        out = []
        for f in fs:
            if isinstance(f, dict):
                out.append(str(f.get("field_id") or f.get("name") or f.get("id")))
            else:
                out.append(str(f))
        if out:
            return out
    seen = []
    for c in _cells(papers):
        if isinstance(c, dict) and c.get("field_id") and str(c["field_id"]) not in seen:
            seen.append(str(c["field_id"]))
    return seen


def _field_meta(papers):
    meta = {}
    if isinstance(papers, dict):
        for f in papers.get("fields") or []:
            if isinstance(f, dict):
                fid = str(f.get("field_id") or f.get("name") or f.get("id"))
                meta[fid] = f
    return meta


# ---------------- matrix ----------------

def build_matrix(papers):
    cells = _cells(papers)
    docs = _docs(papers)
    fields = _fields(papers)
    grid = {}
    for c in cells:
        if isinstance(c, dict):
            grid[(str(c.get("field_id")), str(c.get("source_document_id")))] = c
    matrix = []
    n_rep = n_nr = n_nc = 0
    for fid in fields:
        for doc in docs:
            c = grid.get((fid, doc))
            if c is None:
                c = {"field_id": fid, "source_document_id": doc, "value": None, "units": "",
                     "context": "工作单要求但抽取阶段未记录", "cell_status": "not_reported",
                     "evidence": {}, "incomparable_reason": None}
            else:
                c = dict(c)
                c.setdefault("incomparable_reason", None)
                c.setdefault("units", "")
                c.setdefault("context", "")
                c.setdefault("evidence", {})
            st = c.get("cell_status")
            if st == "reported":
                n_rep += 1
            elif st == "not_comparable":
                n_nc += 1
            else:
                c["cell_status"] = "not_reported"
                n_nr += 1
            matrix.append(c)
    return {"schema": "compare/matrix@3", "docs": docs, "fields": fields, "matrix": matrix,
            "coverage": {"cells": len(matrix), "reported": n_rep, "not_reported": n_nr,
                         "not_comparable": n_nc}}


def cmd_matrix(papers_path):
    out = build_matrix(load(papers_path))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


# ---------------- comparability ----------------

def dim_fields(dim, papers, field_meta):
    """返回属于该维度的 field_id 列表（显式 DIM_BY_FIELD 优先，其次 token 规则）。"""
    explicit = {
        "task": {"research_object", "task", "objective", "research_question"},
        "metric": {"evaluation_metric", "metric", "metric_definition", "indicator", "outcome_metric"},
        "units": {"metric_unit", "units", "unit"},
        "material": {"material_system", "material", "catalyst", "adsorbent", "electrode"},
        "pollutant": {"target_pollutant", "pollutant", "contaminant", "target", "dye"},
        "budget": {"budget", "budget_context", "cost"},
    }[dim]
    out = []
    for fid in _fields(papers):
        low0 = str(fid or "").lower()
        # 取值字段（如 metric_value）不代表「口径/定义」，仅比较定义类字段
        if low0.endswith("_value") or low0 in ("value", "metric_value"):
            continue
        if fid in explicit:
            out.append(fid); continue
        low = fid.lower()
        if any(tok in low for tok in DIM_TOKENS[dim]):
            out.append(fid)
    return out


def _subset_of(docs, comp_map, dims_out):
    """可比子集：在全部非阻塞维度（full/subset_only）上同口径的文档交集（最大可比子集）。"""
    cds = [d for d in DIMS if dims_out[d]["verdict"] in ("full", "subset_only")]
    if not cds:
        return []
    ss = set(comp_map.get(cds[0]) or [])
    for d in cds[1:]:
        ss &= set(comp_map.get(d) or [])
    return sorted(ss, key=lambda x: docs.index(x) if x in docs else 999)


def compute_comparability(papers):
    cells = _cells(papers)
    docs = _docs(papers)
    meta = _field_meta(papers)
    dims_out = {}
    comparable_dims = []
    comp_map = {}
    dim_members = {}
    for dim in DIMS:
        fids = dim_fields(dim, papers, meta)
        per_doc = {}
        for c in cells:
            if not isinstance(c, dict):
                continue
            if c.get("cell_status") not in ("reported", "not_comparable"):
                continue
            fid = str(c.get("field_id"))
            if fid not in fids:
                continue
            doc = str(c.get("source_document_id"))
            if dim == "units":
                key = norm_key(c.get("units"))
            else:
                v = c.get("value")
                if isinstance(v, (list, tuple)):
                    v = " ".join(str(x) for x in v)
                key = norm_key(v)
            if not key:
                key = norm_key(str(c.get("context") or ""))[:40]
            if key:
                per_doc.setdefault(doc, set()).add(key)
        docs_with_vals = [d for d in docs if per_doc.get(d)]
        unreported = [d for d in docs if not per_doc.get(d)]
        classes = {}
        for d in docs_with_vals:
            ck = " | ".join(sorted(per_doc[d]))
            classes.setdefault(ck, []).append(d)
        cls_list = sorted(({"key": k, "docs": v, "size": len(v)} for k, v in classes.items()),
                          key=lambda x: (-x["size"], x["key"]))
        if len(docs_with_vals) < 2:
            verdict = "N/A"
            reason = "该维度有取值的文档不足 2 篇，无法判定可比性（不做定量合并）"
        elif len(cls_list) == 1:
            verdict = "full"
            reason = "%d 篇文档在该维度口径一致（%s）" % (len(docs_with_vals), cls_list[0]["key"][:60])
            dim_comparable = list(docs_with_vals)
        else:
            multi = [c for c in cls_list if c["size"] >= 2]
            if multi:
                verdict = "subset_only"
                reason = "跨文档存在 %d 种口径；仅同口径子集内可比：%s" % (
                    len(cls_list), "; ".join("%s=%s" % ("/".join(c["docs"]), c["key"][:40]) for c in multi))
                dim_comparable = sorted({d for c in multi for d in c["docs"]})
            else:
                verdict = "not_comparable"
                reason = "每篇文档口径各异（%d 种），无可比子集，禁止合并定量综合" % len(cls_list)
                dim_comparable = []
        if verdict in ("full", "subset_only"):
            comparable_dims.append(dim)
        comp_map[dim] = list(dim_comparable)
        dim_members[dim] = {d: (i, c["key"]) for i, c in enumerate(cls_list) for d in c["docs"]}
        dims_out[dim] = {"dimension": dim, "verdict": verdict, "fields": fids,
                         "classes": cls_list, "docs_with_values": docs_with_vals,
                         "unreported_docs": unreported, "comparable_docs": dim_comparable,
                         "reason": reason}
    pairs = []
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            a, b = docs[i], docs[j]
            same, diff, missing = [], [], []
            for d in DIMS:
                ma = dim_members[d].get(a); mb = dim_members[d].get(b)
                if ma is None or mb is None:
                    missing.append(d)
                elif ma[0] == mb[0]:
                    same.append(d)
                else:
                    diff.append(d)
            pairs.append({"pair": [a, b], "same_dimensions": same, "different_dimensions": diff,
                          "missing_dimensions": missing,
                          "fully_comparable": not diff and not missing,
                          "can_pool": not diff and not missing})
    all_full = all(dims_out[d]["verdict"] == "full" for d in DIMS)
    return {"schema": "compare/comparable@3", "dims": dims_out, "verdicts": [dims_out[d] for d in DIMS],
            "comparable_dimensions": comparable_dims,
            "full_dimensions": [d for d in DIMS if dims_out[d]["verdict"] == "full"],
            "subset_dimensions": [d for d in DIMS if dims_out[d]["verdict"] == "subset_only"],
            "blocked_dimensions": [d for d in DIMS if dims_out[d]["verdict"] in ("not_comparable", "N/A")],
            "comparable_subset": _subset_of(docs, comp_map, dims_out),
            "comparable_pairs": pairs, "pooled": False,
            "quantitative_pooling_allowed": bool(all_full),
            "note": "pooled 恒 false；仅当六维全部 full 时才允许定量合并（quantitative_pooling_allowed=true），"
                    "否则只能在同一等价类子集内比较，不同数据集/污染物/材料/口径不合并。"}


def cmd_comparable(papers_path):
    out = compute_comparability(load(papers_path))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


# ---------------- conflicts ----------------

def _evidence_of(c):
    ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
    return {"source_document_id": ev.get("source_document_id") or c.get("source_document_id"),
            "paragraph_id": ev.get("paragraph_id", ""), "quote": ev.get("quote", "")}


def compute_conflicts(papers):
    cells = _cells(papers)
    docs = _docs(papers)
    finding_fields = ("main_finding", "conclusion_direction", "main_result", "conclusion", "main_conclusion")
    by_doc = {}
    for c in cells:
        if not isinstance(c, dict) or c.get("cell_status") not in ("reported", "not_comparable"):
            continue
        fid = str(c.get("field_id"))
        v = norm_text(c.get("value"))
        if fid in finding_fields or "finding" in fid.lower() or "conclusion" in fid.lower():
            up = bool(UP_RE.search(v)); down = bool(DOWN_RE.search(v))
            if up or down:
                by_doc.setdefault(str(c.get("source_document_id")), []).append(
                    {"field_id": fid, "text": v, "direction": "up" if up else "down",
                     "causal": bool(CAUSE_RE.search(v)), "evidence": _evidence_of(c)})
    # 跨文档字段差异（归因候选）
    diff_fields = {}
    for c in cells:
        if not isinstance(c, dict) or c.get("cell_status") not in ("reported", "not_comparable"):
            continue
        fid = str(c.get("field_id"))
        if fid in finding_fields:
            continue
        doc = str(c.get("source_document_id"))
        key = norm_key(c.get("value"))[:60] or norm_key(c.get("context"))[:60]
        if key:
            diff_fields.setdefault(fid, {})[doc] = key
    differing = []
    for fid, dm in diff_fields.items():
        vals = set(dm.values())
        if len(vals) > 1:
            cand_dims = []
            for dim in DIMS:
                if fid in dim_fields(dim, papers, _field_meta(papers)):
                    cand_dims.append(dim)
            differing.append({"field_id": fid, "dimensions": cand_dims,
                              "values_by_doc": dm, "n_distinct": len(vals)})
    candidates = []
    ups = sorted(d for d, lst in by_doc.items() if any(x["direction"] == "up" for x in lst))
    downs = sorted(d for d, lst in by_doc.items() if any(x["direction"] == "down" for x in lst))
    for u in ups:
        for dn in downs:
            if u == dn:
                continue
            ue = by_doc[u][0]["evidence"]; de = by_doc[dn][0]["evidence"]
            att_fields = [d for d in differing if d["field_id"] not in finding_fields]
            att_fields.sort(key=lambda x: (-x["n_distinct"], x["field_id"]))
            dim_votes = {}
            for d in att_fields:
                for dm in d["dimensions"]:
                    dim_votes[dm] = dim_votes.get(dm, 0) + 1
            top_dims = [k for k, _ in sorted(dim_votes.items(), key=lambda kv: -kv[1])][:3]
            candidates.append({
                "type": "direction_conflict_candidate",
                "what": "结论方向不一致：%s 含提升/优于表述 vs %s 含降低/受限表述" % (u, dn),
                "docs": [u, dn],
                "direction_by_doc": {u: "up", dn: "down"},
                "texts": {u: by_doc[u][0]["text"], dn: by_doc[dn][0]["text"]},
                "quotes": [ue, de],
                "attribution_candidates": att_fields[:6],
                "candidate_dimensions": top_dims or ["unattributable"],
                "basis": "方向词由确定性词表抽取（UP/DOWN），差异字段按跨文档取值不同列出；"
                         "最终 attribution 与 attribution_dimension 须由模型按原文裁决并回填。",
            })
    # 同一指标同单位但数值不同（数值分歧，不一定矛盾）
    metric_vals = {}
    for c in cells:
        if not isinstance(c, dict) or c.get("cell_status") != "reported":
            continue
        if "metric_value" not in str(c.get("field_id")) and "value" not in str(c.get("field_id")).lower():
            continue
        doc = str(c.get("source_document_id"))
        metric_vals.setdefault(doc, []).append(c)
    docs_with = sorted(metric_vals)
    for i in range(len(docs_with)):
        for j in range(i + 1, len(docs_with)):
            a, b = docs_with[i], docs_with[j]
            ca, cb = metric_vals[a][0], metric_vals[b][0]
            va, vb = norm_text(ca.get("value")), norm_text(cb.get("value"))
            if va and vb and va != vb:
                candidates.append({
                    "type": "numeric_difference_candidate",
                    "what": "同一指标字段取值不同：%s=%s %s vs %s=%s %s" % (
                        a, va, norm_text(ca.get("units")), b, vb, norm_text(cb.get("units"))),
                    "docs": [a, b], "texts": {a: va, b: vb},
                    "quotes": [_evidence_of(ca), _evidence_of(cb)],
                    "attribution_candidates": [x for x in differing if x["field_id"] not in finding_fields][:6],
                    "candidate_dimensions": ["condition", "metric", "material", "pollutant"],
                    "basis": "数值差异不是矛盾本身；先检查六维可比性，再归因到条件/材料/口径差异。",
                })
    return {"schema": "compare/conflicts@3", "n_candidates": len(candidates), "candidates": candidates,
            "papers_up": ups, "papers_down": downs, "direction_by_doc": {d: by_doc[d] for d in by_doc},
            "differing_fields": differing,
            "note": "候选只是机械线索；conflicts 的归因与结论由模型按原文裁决。"}


def cmd_conflicts(papers_path):
    out = compute_conflicts(load(papers_path))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


# ---------------- render ----------------

def cmd_render(result_path, out_dir):
    res = load(result_path)
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    matrix = inner.get("matrix") or []
    fd = inner.get("field_dictionary") or []
    docs = []
    for c in matrix:
        d = str(c.get("source_document_id"))
        if d not in docs:
            docs.append(d)
    fields = []
    for f in fd:
        fid = str(f.get("field_id"))
        if fid not in fields:
            fields.append(fid)
    for c in matrix:
        fid = str(c.get("field_id"))
        if fid not in fields:
            fields.append(fid)
    defs = {str(f.get("field_id")): f.get("definition", "") for f in fd}
    os.makedirs(out_dir, exist_ok=True)
    md = ["# 多文档共同字段比较矩阵（comparison matrix）", "",
          "- case_id: %s" % res.get("case_id"),
          "- status: %s" % res.get("status"),
          "- 文档：%s" % ", ".join(docs),
          "- 字段数：%d；格数：%d" % (len(fields), len(matrix)),
          "- 每格格式：`值 [单位] (status; 定位)`；not_reported 表示原文未报告，not_comparable 表示有值但口径不可比", ""]
    md.append("| field_id | 定义 | " + " | ".join(docs) + " |")
    md.append("|---|---|" + "---|" * len(docs))
    idx = {(str(c.get("field_id")), str(c.get("source_document_id"))): c for c in matrix}
    for fid in fields:
        row = [fid, str(defs.get(fid, "")).replace("|", "/")]
        for d in docs:
            c = idx.get((fid, d))
            if not c:
                row.append("—")
                continue
            st = c.get("cell_status")
            if st == "not_reported":
                row.append("not_reported（原文未报告）")
            else:
                val = c.get("value")
                if isinstance(val, (list, dict)):
                    val = json.dumps(val, ensure_ascii=False)
                u = str(c.get("units") or "")
                ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
                loc = "%s@%s" % (ev.get("paragraph_id", ""), ev.get("source_document_id", d))
                cell = "%s%s [%s] (%s; %s)" % (val, (" " + u) if u and u not in str(val) else "", st, loc,
                                                ("不可比: " + str(c.get("incomparable_reason") or "")) if st == "not_comparable" else "可比性见 comparability")
                row.append(cell.replace("|", "/").replace("\n", " "))
        md.append("| " + " | ".join(row) + " |")
    md += ["", "## 可比性（comparability）", "", "```json",
           json.dumps(inner.get("comparability") or {}, ensure_ascii=False, indent=1), "```", ""]
    open(os.path.join(out_dir, "comparison_matrix.md"), "w", encoding="utf-8").write("\n".join(md))
    with open(os.path.join(out_dir, "comparison_matrix.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["field_id", "definition", "source_document_id", "value", "units", "context",
                    "cell_status", "paragraph_id", "quote", "incomparable_reason"])
        for fid in fields:
            for d in docs:
                c = idx.get((fid, d))
                if not c:
                    continue
                ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
                val = c.get("value")
                if isinstance(val, (list, dict)):
                    val = json.dumps(val, ensure_ascii=False)
                w.writerow([fid, defs.get(fid, ""), d, val if val is not None else "", c.get("units") or "",
                            c.get("context") or "", c.get("cell_status") or "",
                            ev.get("paragraph_id", ""), ev.get("quote", ""),
                            c.get("incomparable_reason") or ""])
    print(json.dumps({"out_md": os.path.join(out_dir, "comparison_matrix.md"),
                      "out_csv": os.path.join(out_dir, "comparison_matrix.csv"),
                      "rows": len(fields) * len(docs), "docs": docs, "fields": len(fields)}, ensure_ascii=False))
    return 0


# ---------------- finalize contract ----------------

def contract_keys(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        oc = case.get("output_contract_fields")
    if isinstance(oc, str):
        return [oc]
    if isinstance(oc, list):
        return [str(x) if not isinstance(x, dict) else str(x.get("name") or x.get("key") or "") for x in oc]
    if isinstance(oc, dict):
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            if isinstance(oc.get(k), list):
                return [str(x) if not isinstance(x, dict) else str(x.get("name") or x.get("key") or "") for x in oc[k]]
        return [str(k) for k in oc.keys()]
    return []


def fill_contract(res, case, out_dir):
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    keys = contract_keys(case)
    if not keys:
        keys = [k for k, v in res.items() if v is None]
    bil_md = os.path.join(out_dir, "comparison_matrix.md")
    bil_csv = os.path.join(out_dir, "comparison_matrix.csv")
    ver = os.path.join(out_dir, "verification.md")
    for k in keys:
        kl = (k or "").lower()
        cur = res.get(k)
        if kl == "status":
            continue
        if cur is not None and cur != "" and cur != [] and cur != {}:
            continue
        if "matrix" in kl or "comparison_table" in kl or "table" == kl:
            res[k] = inner.get("matrix") if inner.get("matrix") else bil_md
        elif "comparab" in kl:
            res[k] = inner.get("comparability") or {}
        elif "conflict" in kl:
            res[k] = (inner.get("synthesis") or {}).get("conflicts", [])
        elif "pairwise" in kl:
            res[k] = inner.get("pairwise", [])
        elif "field" in kl and ("dict" in kl or "definition" in kl or kl == "fields"):
            res[k] = inner.get("field_dictionary", [])
        elif "synth" in kl or "integrat" in kl:
            res[k] = inner.get("synthesis") or {}
        elif "claim" in kl:
            res[k] = res.get("claims", [])
        elif "uncertain" in kl:
            res[k] = res.get("uncertainties") or {}
        elif "cover" in kl or "stats" in kl:
            res[k] = inner.get("coverage") or {}
        elif "verif" in kl or "check" in kl or "report" in kl or "audit" in kl:
            _iv = inner.get("verification") if isinstance(inner.get("verification"), dict) else {}
            res[k] = {"file": ver, "judge": "见 verification.md / verify_check.json",
                      "issues": _iv.get("issues", [])}
        elif kl.endswith("_md") or kl.endswith("_csv") or kl.endswith("_file") or kl.endswith("_path") or "file" in kl or "path" in kl:
            res[k] = bil_csv if "csv" in kl else bil_md
        elif "flag" in kl or "issue" in kl or "problem" in kl or "note" in kl or "summary" in kl:
            res[k] = (inner.get("verification") or {}).get("issues", []) if isinstance(inner.get("verification"), dict) else []
        else:
            res[k] = inner if inner else {}
    return keys


def cmd_finalize(result_path, case_path, out_dir):
    res = load(result_path)
    case = load(case_path) if case_path and os.path.isfile(case_path) else {}
    keys = fill_contract(res, case, out_dir or os.path.dirname(os.path.abspath(result_path)))
    res.setdefault("changelog", []).append({"step": "finalize", "action": "fill_contract",
                                            "detail": "契约键补齐：%s" % ", ".join(keys)})
    json.dump(res, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"ok": True, "contract_keys": keys,
                      "non_null": [k for k in keys if res.get(k) is not None]}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", default=None)
    ap.add_argument("--comparable", default=None)
    ap.add_argument("--conflicts", default=None)
    ap.add_argument("--render", default=None)
    ap.add_argument("--finalize", default=None)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out-dir", default="/app/output")
    a = ap.parse_args()
    if a.matrix:
        return cmd_matrix(a.matrix)
    if a.comparable:
        return cmd_comparable(a.comparable)
    if a.conflicts:
        return cmd_conflicts(a.conflicts)
    if a.render:
        return cmd_render(a.render, a.out_dir)
    if a.finalize:
        return cmd_finalize(a.finalize, a.case, a.out_dir)
    ap.error("choose --matrix / --comparable / --conflicts / --render / --finalize")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(json.dumps({"ok": False, "degraded": str(e)}, ensure_ascii=False))
        sys.exit(0)
