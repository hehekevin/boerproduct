#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — Step0：读契约与工作单，落 result.json 骨架 + 规范化工作单台账。

用法：
  python build_skeleton.py --case /input/case.json --input-root /input \
      --out /app/output/result.json --work-dir /app/work

产出：
  /app/output/result.json      case_id + output_contract 全键 + result 六块空骨架
  work/ledger.json             契约键、工作单路径、文档↔文件映射、字段清单
  work/workorder.json          规范化后的 {documents[], fields[], comparison_dimensions[]}
  work/skill_marker.json       {skill, version}
"""
import argparse
import json
import os
import re
import sys

SKILL = "doc-compare-r5"
VERSION = "v3"

DEFAULT_FIELDS = [
    {"field_id": "research_object", "group": "object", "definition": "研究系统/研究对象（材料、体系、反应或过程）", "unit_expectation": "text"},
    {"field_id": "target_pollutant", "group": "object", "definition": "目标污染物/目标物（或目标产物、目标介质）", "unit_expectation": "text"},
    {"field_id": "material_system", "group": "object", "definition": "材料/体系（催化剂、吸附剂、膜、电极等）", "unit_expectation": "text"},
    {"field_id": "dataset", "group": "data", "definition": "数据集/样本来源与版本", "unit_expectation": "text"},
    {"field_id": "sample_size", "group": "data", "definition": "样本量或实验组数/重复数", "unit_expectation": "count"},
    {"field_id": "evaluation_metric", "group": "metric", "definition": "评价指标名称与定义（去除率、速率常数、容量、选择性等）", "unit_expectation": "text"},
    {"field_id": "metric_unit", "group": "metric", "definition": "指标单位与口径（如 mg/L、min^-1、% 、mmol/g）", "unit_expectation": "unit"},
    {"field_id": "metric_value", "group": "metric", "definition": "主要定量结果数值（保留原值与原单位）", "unit_expectation": "number+unit"},
    {"field_id": "method", "group": "method", "definition": "方法/实验设置（工艺、模型、基线）", "unit_expectation": "text"},
    {"field_id": "experimental_conditions", "group": "condition", "definition": "实验条件（pH、温度、浓度、剂量、时间等）", "unit_expectation": "text"},
    {"field_id": "budget", "group": "condition", "definition": "成本/预算/能量或资源投入约束（如成本上限、能耗、投加量）", "unit_expectation": "text"},
    {"field_id": "baseline", "group": "method", "definition": "对照/基线设置", "unit_expectation": "text"},
    {"field_id": "main_finding", "group": "conclusion", "definition": "主要结论及其方向（提升/降低/无差异）", "unit_expectation": "text"},
    {"field_id": "limitation", "group": "limitation", "definition": "局限性、未报告信息与适用范围", "unit_expectation": "text"},
]
GROUP_ALIASES = {
    "对象": "object", "object": "object", "研究対象": "object", "研究对象": "object",
    "数据": "data", "data": "data", "dataset": "data",
    "方法": "method", "method": "method", "methods": "method",
    "条件": "condition", "condition": "condition", "conditions": "condition",
    "指标": "metric", "metric": "metric", "metrics": "metric",
    "结论": "conclusion", "conclusion": "conclusion", "finding": "conclusion",
    "局限": "limitation", "limitation": "limitation", "limitations": "limitation",
}
GROUP_RULES = [
    ("object", ("object", "pollutant", "material", "target", "system", "substrate", "dye", "contaminant", "compound", "研究对象", "污染物", "材料")),
    ("data", ("data", "sample", "dataset", "corpus", "cohort", "数据", "样本")),
    ("metric", ("metric", "indicator", "unit", "value", "result", "performance", "efficiency", "指标", "单位", "数值")),
    ("method", ("method", "model", "baseline", "algorithm", "protocol", "工艺", "方法", "基线")),
    ("condition", ("condition", "budget", "cost", "temperature", "ph", "concentration", "dose", "条件", "预算", "成本", "温度", "浓度")),
    ("conclusion", ("finding", "conclusion", "result", "claim", "结论")),
    ("limitation", ("limitation", "limit", "gap", "局限")),
]
DIMS = ["task", "metric", "units", "material", "pollutant", "budget"]


def load_json(p, default=None):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return default
    return default


def contract_keys(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        oc = case.get("output_contract_fields")
    if isinstance(oc, str):
        return [oc]
    if isinstance(oc, list):
        out = []
        for x in oc:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict):
                for k in ("name", "key", "field"):
                    if isinstance(x.get(k), str):
                        out.append(x[k]); break
        return out
    if isinstance(oc, dict):
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            if isinstance(oc.get(k), list):
                return [str(x) if not isinstance(x, dict) else str(x.get("name") or x.get("key") or "") for x in oc[k]]
        return [str(k) for k in oc.keys()]
    return []


def infer_group(field_id, given=None):
    if given:
        g = GROUP_ALIASES.get(str(given).strip().lower()) or GROUP_ALIASES.get(str(given).strip())
        if g:
            return g
    low = str(field_id or "").lower()
    for g, kws in GROUP_RULES:
        if any(k in low for k in kws):
            return g
    return "object"


def find_workorder(input_root):
    for name in ("comparison-workorder.json", "comparison_workorder.json", "workorder.json",
                 "comparison-workorder.yaml.json"):
        p = os.path.join(input_root, name)
        if os.path.isfile(p):
            return p
    for dp, dn, files in os.walk(input_root):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for fn in sorted(files):
            if "workorder" in fn.lower() and fn.lower().endswith(".json"):
                return os.path.join(dp, fn)
    return None


def norm_docs(wo, input_root):
    docs = []
    raw = (wo or {}).get("documents") or (wo or {}).get("corpus") or (wo or {}).get("papers") or []
    for i, d in enumerate(raw):
        if isinstance(d, str):
            docs.append({"source_document_id": d, "file": "", "title": ""})
            continue
        if not isinstance(d, dict):
            continue
        sid = d.get("source_document_id") or d.get("document_id") or d.get("id") or d.get("doc_id") or "D%02d" % (i + 1)
        f = d.get("file") or d.get("path") or d.get("filename") or d.get("pdf") or ""
        docs.append({"source_document_id": str(sid), "file": str(f),
                     "title": str(d.get("title") or d.get("name") or "")})
    # 文档↔文件映射：先用 workorder 声明路径；否则按文件名/标题模糊匹配；再否则按语料文件顺序
    corpus = []
    for dp, dn, files in os.walk(input_root):
        dn[:] = [d for d in dn if not d.startswith(".") and d.lower() not in ("environment", "__pycache__")]
        for fn in sorted(files):
            low = fn.lower()
            if low in ("case.json", "task.md", "comparison-workorder.json", "workorder.json"):
                continue
            if "workorder" in low or low.endswith((".yaml", ".yml")) and "resource" in low:
                continue
            if low.endswith((".pdf", ".txt", ".md", ".json", ".csv")):
                if low == "task.md":
                    continue
                corpus.append(os.path.join(dp, fn))
    used = set()
    for d in docs:
        f = d.get("file") or ""
        if f:
            cand = f if os.path.isabs(f) else os.path.join(input_root, f)
            if not os.path.isfile(cand):
                base = os.path.basename(f)
                hit = next((c for c in corpus if os.path.basename(c) == base), None)
                cand = hit or cand
            if os.path.isfile(cand):
                d["file"] = os.path.abspath(cand); used.add(os.path.abspath(cand))
                continue
        sid = d["source_document_id"]
        title = d.get("title") or ""
        hit = None
        for c in corpus:
            base = os.path.splitext(os.path.basename(c))[0]
            if os.path.abspath(c) in used:
                continue
            if sid and (sid == base or sid in base or base in sid):
                hit = c; break
            if title and len(title) > 8 and (title[:24].lower() in base.lower() or base.lower() in title.lower()):
                hit = c; break
        if hit is None:
            for c in corpus:
                if os.path.abspath(c) not in used:
                    hit = c; break
        if hit:
            d["file"] = os.path.abspath(hit); used.add(os.path.abspath(hit))
    # workorder 未列文档：把其余语料文件也纳入（不遗漏）
    for c in corpus:
        ac = os.path.abspath(c)
        if ac not in used:
            stem = os.path.splitext(os.path.basename(c))[0]
            docs.append({"source_document_id": stem, "file": ac, "title": ""})
            used.add(ac)
    return docs


def norm_fields(wo):
    raw = (wo or {}).get("fields") or (wo or {}).get("comparison_fields") or (wo or {}).get("common_fields") or []
    out = []
    seen = set()
    for i, f in enumerate(raw):
        if isinstance(f, str):
            fid = f; definition = ""; group = None; unit = ""; aliases = []
        elif isinstance(f, dict):
            fid = str(f.get("field_id") or f.get("id") or f.get("name") or "field_%02d" % (i + 1))
            definition = str(f.get("definition") or f.get("description") or f.get("desc") or f.get("prompt") or "")
            group = f.get("group") or f.get("category") or None
            unit = str(f.get("unit_expectation") or f.get("unit") or f.get("units") or "")
            aliases = f.get("aliases") or []
            if isinstance(aliases, str):
                aliases = [x.strip() for x in re.split(r"[,;，；]", aliases) if x.strip()]
        else:
            continue
        if not fid or fid in seen:
            continue
        seen.add(fid)
        out.append({"field_id": fid, "definition": definition, "group": infer_group(fid, group),
                    "unit_expectation": unit, "aliases": list(aliases)})
    if not out:
        out = [dict(x) for x in DEFAULT_FIELDS]
    # 补全空缺定义（用默认字典或字段名）
    defaults = {x["field_id"]: x for x in DEFAULT_FIELDS}
    for f in out:
        if not f.get("definition"):
            f["definition"] = defaults.get(f["field_id"], {}).get("definition") or ("字段 " + f["field_id"])
        if not f.get("unit_expectation"):
            f["unit_expectation"] = defaults.get(f["field_id"], {}).get("unit_expectation") or "text"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work-dir", default="/app/work")
    args = ap.parse_args()

    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    case = load_json(args.case, {}) or {}
    wo_path = find_workorder(args.input_root)
    wo = load_json(wo_path, {}) or {}
    docs = norm_docs(wo, args.input_root)
    fields = norm_fields(wo)
    dims = (wo or {}).get("comparison_dimensions") or (wo or {}).get("dimensions") or DIMS
    dims = [str(x.get("dimension") or x.get("name") or x) if isinstance(x, dict) else str(x) for x in dims]

    case_id = case.get("case_id") or case.get("id") or (wo or {}).get("case_id") or "unknown"
    ck = contract_keys(case)
    if not ck:
        ck = ["comparison_matrix", "comparability", "conflicts", "uncertainties", "status"]
    # 契约键映射到骨架六块（同义键名映射，其余保持契约原名占位待 finalize）
    skeleton_result = {
        "field_dictionary": [{"field_id": f["field_id"], "definition": f["definition"], "group": f["group"],
                              "unit_expectation": f["unit_expectation"], "aliases": f["aliases"]} for f in fields],
        "matrix": [],
        "pairwise": [],
        "comparability": dict({d: "pending" for d in DIMS}, comparable_subset=[], pooled=False),
        "synthesis": {"consistent": [], "partial": [], "conflicts": []},
        "coverage": {"cells": 0, "reported": 0, "not_reported": 0, "not_comparable": 0,
                     "pairwise_records": 0, "conflicts": 0, "claims": 0},
    }
    res = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "skeleton created; awaiting corpus indexing, extraction and engine assembly",
        "result": skeleton_result,
        "claims": [],
        "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [], "human_review": [],
                          "summary": "尚未完成抽取；抽取结束后填写未报告与不可比说明"},
        "changelog": [{"step": "skeleton", "action": "init",
                       "detail": "result 骨架已建；契约 %d 键；文档 %d 篇；字段 %d 个" % (len(ck), len(docs), len(fields))}],
    }
    for k in ck:
        if k not in res:
            res[k] = None
    if "status" in ck:
        res["status"] = "partial"

    json.dump(res, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ledger = {"case_id": case_id, "contract_fields": ck, "workorder": wo_path or "",
              "documents": docs, "fields": [f["field_id"] for f in fields],
              "comparison_dimensions": dims,
              "corpus_files": [d["file"] for d in docs if d.get("file")]}
    json.dump(ledger, open(os.path.join(args.work_dir, "ledger.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump({"documents": docs, "fields": fields, "comparison_dimensions": dims,
               "case_id": case_id},
              open(os.path.join(args.work_dir, "workorder.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump({"skill": SKILL, "version": VERSION},
              open(os.path.join(args.work_dir, "skill_marker.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": "ok", "case_id": case_id, "contract_fields": ck,
                      "workorder": wo_path or "", "documents": len(docs), "fields": len(fields),
                      "dims": dims, "docs_with_file": sum(1 for d in docs if d.get("file")),
                      "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
