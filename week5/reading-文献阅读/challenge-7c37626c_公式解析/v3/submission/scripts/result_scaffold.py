#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""result_scaffold.py — result.json 生命线守卫（骨架生成 + 非空兜底修补；v3 加固）。

模式：
    scaffold  依据 case.json 生成骨架 result.json（Stage 0 立即落盘，再逐段回填）
    ensure    读取已有 result.json，修补空缺：契约字段/output_contract 字段补齐、
              result 非空、verification 非空（补 not_recomputable+missing 占位）、
              claims 非空、uncertainties 五键齐全、sources 可由公式转换清单回填

用法：
    python result_scaffold.py scaffold --case /input/case.json --out $WORK/result.json
    python result_scaffold.py ensure   --result $WORK/result.json --case /input/case.json \
        [--formulas $WORK/formulas_latex.json] --out /app/output/result.json

原则：修补只补结构不造内容——占位条目显式声明"待回填/缺失"，不编造数值。
退出码恒 0（修补结果写 stdout）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

STATUSES = ("answered", "partial", "insufficient_evidence", "input_error")
CONTRACT = ["case_id", "status", "sources", "result", "claims", "uncertainties", "changelog"]
RESULT_INNER = ["formulas", "variables", "derivations", "verification", "coverage"]
UNC_KEYS = ["unreported", "unverifiable", "conflicts", "human_review", "summary"]


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), None
    except Exception as e:
        return {}, "读取失败（%s），按空骨架重建" % e


def _dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def empty_coverage():
    return {"formulas_total": 0, "converted_full": 0, "variables_defined": 0,
            "derivation_steps": 0, "verified": 0, "not_recomputable": False}


def _case_info(case_path):
    case, _ = _load(case_path) if case_path else ({}, None)
    cid = case.get("case_id") or case.get("id") or "unknown-case"
    fields = []
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for key in ("fields", "required_fields", "result.json", "result"):
            if isinstance(oc.get(key), list):
                fields = [str(x) for x in oc[key]]
                break
        else:
            fields = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        fields = [str(x) for x in oc]
    return cid, fields


def _placeholder_verification(reason):
    return {"formula_id": "n/a", "status": "not_recomputable",
            "inputs": [], "expected": None, "computed": None,
            "within_tolerance": None, "missing": [reason],
            "notes": "占位条目：%s。后续阶段必须替换为真实核验或真实缺失登记，"
                     "不得保留占位提交。" % reason}


def _placeholder_claim(cid, text):
    return {"claim_id": "k-00", "text": text, "kind": "inferred",
            "source_id": cid, "location": "result.json",
            "evidence": [{"paragraph_id": "n/a", "quote": text}]}


def scaffold(case_path, out_path):
    cid, fields = _case_info(case_path)
    res = {k: None for k in dict.fromkeys(CONTRACT + fields) if k}
    res["case_id"] = cid
    res["status"] = "partial"
    res["sources"] = []
    res["result"] = {k: ([] if k != "coverage" else empty_coverage())
                     for k in RESULT_INNER}
    res["result"]["verification"] = [_placeholder_verification(
        "骨架阶段：尚未盘点可计算公式与输入")]
    res["claims"] = [_placeholder_claim(cid, "骨架已生成，各阶段将逐段回填真实结果")]
    res["uncertainties"] = {k: ([] if k != "summary" else "骨架阶段：尚未开始，全部内容待回填")
                            for k in UNC_KEYS}
    res["changelog"] = [{"step": "scaffold", "change": "生成骨架 result.json"}]
    _dump(res, out_path)
    print("[result_scaffold] 骨架已写入 %s（case_id=%s，契约字段=%d）"
          % (out_path, cid, len(res)))
    return 0


def ensure(result_path, case_path, out_path, formulas_path=None):
    res, err = _load(result_path)
    if not isinstance(res, dict):
        res, err = {}, err or "result.json 顶层不是对象"
    fixes = []
    if err:
        fixes.append(err)

    cid, fields = _case_info(case_path) if case_path else ("unknown-case", [])
    for k in dict.fromkeys(CONTRACT + fields):
        if k not in res:
            res[k] = None
            fixes.append("补缺失字段 %s" % k)

    if not res.get("case_id"):
        res["case_id"] = cid
        fixes.append("补 case_id=%s" % cid)

    if res.get("status") not in STATUSES:
        res["status"] = "partial"
        fixes.append("status 非法/缺失 → partial（请人工复核后改为诚实四级之一）")

    inner = res.get("result")
    if not isinstance(inner, dict) or not inner:
        inner = {k: ([] if k != "coverage" else empty_coverage())
                 for k in RESULT_INNER}
        res["result"] = inner
        fixes.append("result 为空/非对象 → 重建空结构")
    for k in RESULT_INNER:
        if k not in inner or (k != "coverage" and not isinstance(inner.get(k), list)):
            inner[k] = empty_coverage() if k == "coverage" else []
            fixes.append("result.%s 缺失/类型错 → 置空容器" % k)
    cov = inner.get("coverage")
    if isinstance(cov, dict):
        base = empty_coverage()
        for k in base:
            if k not in cov:
                cov[k] = base[k]
                fixes.append("coverage.%s 缺失 → 补默认值" % k)

    verifs = inner.get("verification")
    if not isinstance(verifs, list) or not verifs:
        inner["verification"] = [_placeholder_verification(
            "运行结束时 verification 仍为空，按缺失登记")]
        fixes.append("verification 为空 → 补 not_recomputable 占位（含 missing 清单）")

    claims = res.get("claims")
    if not isinstance(claims, list) or not claims:
        res["claims"] = [_placeholder_claim(
            res["case_id"],
            "运行结束但未产出任何论断：主结果见 result 字段，状态 %s" % res["status"])]
        fixes.append("claims 为空 → 补说明性 claim")

    unc = res.get("uncertainties")
    if not isinstance(unc, dict) or not unc:
        res["uncertainties"] = {k: ([] if k != "summary" else "未提供") for k in UNC_KEYS}
        fixes.append("uncertainties 缺失/非对象 → 重建")
    else:
        for k in UNC_KEYS:
            if k not in unc:
                unc[k] = "未提供" if k == "summary" else []
                fixes.append("uncertainties.%s 缺失 → 补默认" % k)

    # sources：可由公式转换清单回填（不造内容，只登记真实输入文件元数据）
    if isinstance(formulas_path, str) and os.path.exists(formulas_path):
        fpl, ferr = _load(formulas_path)
        if isinstance(fpl, dict) and fpl.get("source_file"):
            srcs = res.get("sources")
            if not isinstance(srcs, list):
                srcs = []
            have = {s.get("file") for s in srcs if isinstance(s, dict)}
            if fpl["source_file"] not in have:
                srcs.append({"source_id": fpl["source_file"],
                             "file": fpl["source_file"],
                             "kind": "formula_xml" if fpl.get("items") else "text",
                             "math_nodes": fpl.get("math_nodes", len(fpl.get("items") or [])),
                             "sha256": fpl.get("sha256"),
                             "branch": fpl.get("branch"),
                             "note": "由 mathml2latex 转换清单回填"})
                res["sources"] = srcs
                fixes.append("sources 为空/缺转换源 → 回填 %s" % fpl["source_file"])
    if not isinstance(res.get("sources"), list):
        res["sources"] = []
        fixes.append("sources 非列表 → 置空列表")

    _dump(res, out_path)
    if fixes:
        print("[result_scaffold] ensure 修补 %d 处：" % len(fixes))
        for f_ in fixes:
            print("  - %s" % f_)
    else:
        print("[result_scaffold] ensure：结构完整，无需修补")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode")
    s1 = sub.add_parser("scaffold")
    s1.add_argument("--case", required=True)
    s1.add_argument("--out", required=True)
    s2 = sub.add_parser("ensure")
    s2.add_argument("--result", required=True)
    s2.add_argument("--case", default=None)
    s2.add_argument("--formulas", default=None)
    s2.add_argument("--out", required=True)
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[result_scaffold] 参数解析失败；退出码 0")
        return 0
    try:
        if args.mode == "scaffold":
            return scaffold(args.case, args.out)
        if args.mode == "ensure":
            return ensure(args.result, args.case, args.out, args.formulas)
        print("[result_scaffold] 未指定 scaffold/ensure；未写产物（退出码 0）")
    except OSError as e:
        print("[result_scaffold] 输出写入失败: %s（退出码仍为 0）" % e)
    except Exception as e:
        print("[result_scaffold] 意外错误: %s（退出码仍为 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
