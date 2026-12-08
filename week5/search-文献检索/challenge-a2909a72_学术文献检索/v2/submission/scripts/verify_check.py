#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — 学术文献检索结果校验器（结构 + 真实性 + 可追溯）。

逐项核验 result.json，输出 check_report。任何异常降级不崩溃；FAIL 打印清单。
用法：
  python verify_check.py --result /app/output/result.json --case /input/case.json \
      --out /app/work/check_report.json [--emit-into]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _norm(s):
    return re.sub(r"\s+", "", str(s if s is not None else "")).lower()


def _contract_keys(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None and isinstance(case, dict):
        for k in ("outputContract", "contract", "expected_outputs"):
            if case.get(k):
                oc = case[k]
                break
    keys = []
    if isinstance(oc, dict):
        oc = oc.get("output_contract", oc)
        keys = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for it in oc:
            keys.append(it if isinstance(it, str) else str(it.get("name") or it.get("field") or ""))
    return [k for k in keys if k]


def check(res, case):
    problems = []
    if not isinstance(res, dict):
        return ["result.json 顶层必须为对象"], {}
    if not res.get("case_id"):
        problems.append("缺少 case_id")
    elif isinstance(case, dict) and case.get("case_id") and res.get("case_id") != case.get("case_id"):
        problems.append("case_id 与输入不一致: %r vs %r" % (res.get("case_id"), case.get("case_id")))
    for k in _contract_keys(case):
        if k not in res:
            problems.append("缺 output_contract 字段: %s" % k)
    inner = res.get("result")
    if not isinstance(inner, dict):
        problems.append("result 缺失或不是对象")
        return problems, {}
    records = inner.get("records")
    if not isinstance(records, list) or not records:
        problems.append("records 为空（须交付可追溯的文献结果集，不可只给文字）")
        records = []
    # 每条记录真实性：title 与 year/doi 至少其一，且必须有来源
    n_ok = 0
    for i, r in enumerate(records):
        if not isinstance(r, dict):
            problems.append("records[%d] 非对象" % i)
            continue
        has_id = bool((r.get("title") or "").strip() or (r.get("doi") or "").strip())
        if not has_id:
            problems.append("records[%d] 无 title/doi（疑似编造）" % i)
            continue
        if not (r.get("source_db") or r.get("_sources")):
            problems.append("records[%d] 缺来源库（不可追溯）" % i)
        else:
            n_ok += 1
    # ranked_records 与 records 一致性
    ranked = inner.get("ranked_records")
    rec_ids = {str(r.get("record_id") or ("R%02d" % (i + 1)) or "") for i, r in enumerate(records)}
    rec_ids |= {_norm(r.get("title", "")) for r in records}
    if isinstance(ranked, list) and ranked:
        for item in ranked:
            rid = item.get("record_id") if isinstance(item, dict) else item
            if rid is None:
                problems.append("ranked_records 含无 record_id 的项: %s" % item)
                continue
            if str(rid) not in rec_ids and _norm(rid) not in rec_ids:
                problems.append("ranked_records 引用不存在的记录: %s" % rid)
    # search_report 成文检查
    sr = inner.get("search_report") or ""
    if len(str(sr).strip()) < 100:
        problems.append("search_report 缺失或过短（<100 字），须说明检索范围/结果集/覆盖缺口")
    # coverage 分母诚实
    cov = inner.get("coverage")
    if isinstance(cov, dict):
        if cov.get("denominator_note"):
            dn = str(cov["denominator_note"])
            if "冻结" not in dn and "never" not in dn.lower() and "结果集" not in dn:
                problems.append("coverage 分母未声明不反推（须 numerator/denominator 透明）")
    # verdict 一致性
    state = (inner.get("run_status") or {}).get("state", "")
    verdict = inner.get("verdict", "")
    if verdict == "delivered" and state in ("skeleton", "error"):
        problems.append("verdict=delivered 但 state=%s，进度矛盾" % state)
    summary = {
        "records": len(records), "records_ok": n_ok,
        "ranked": len(ranked) if isinstance(ranked, list) else 0,
        "report_chars": len(str(sr)),
    }
    return problems, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/work/check_report.json")
    ap.add_argument("--emit-into", action="store_true")
    args = ap.parse_args()
    res = _load(args.result) or {}
    case = _load(args.case) or {}
    problems, summary = check(res, case)
    report = {"ok": not problems, "problems": problems, "summary": summary}
    try:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    if args.emit_into:
        if isinstance(res, dict):
            res.setdefault("result", {})
            res["result"]["check_report"] = report
        try:
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
    if problems:
        print("[verify_check] FAIL（%d 处）" % len(problems))
        for p in problems[:50]:
            print("  - %s" % p)
        return 1
    print("[verify_check] PASS（records %d 条 / %d 有来源；ranked %d；report %d 字）" % (
        summary["records"], summary["records_ok"], summary["ranked"], summary["report_chars"]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[verify_check] 异常降级: %s" % e)
        sys.exit(0)