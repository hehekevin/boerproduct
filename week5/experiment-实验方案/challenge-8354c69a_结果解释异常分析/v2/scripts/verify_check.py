#!/usr/bin/env python3
"""verify_check.py — 五段生成校验器（exp-result-anomaly v2）。

校验 result.json 是否把实验数据完整解释成五段可检查结论：
  trend（结果趋势）/ anomalies+detection（异常点）/ causes（可能原因）/
  rechecks（复核步骤）/ followups（后续实验建议），外加成文报告与契约字段。

退出码恒为 0，判据写在 validator_verdict（不看退出码）。

用法：
    python3 verify_check.py --result /app/output/result.json --case /input/case.json \
        --out /app/work/verify_check.json --emit-into
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        return []
    if isinstance(oc, dict):
        for k in ("fields", "required_fields"):
            v = oc.get(k)
            if isinstance(v, list):
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def non_empty(v):
    if v is None:
        return False
    if isinstance(v, (list, dict, str)):
        return bool(v)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", default="/app/work/verify_check.json")
    ap.add_argument("--emit-into", action="store_true")
    args = ap.parse_args()

    problems = []
    verdict = "FAIL"
    try:
        res = load(args.result)
        case = load(args.case)
        if not isinstance(res, dict):
            problems.append("result.json 顶层非对象")
        elif not isinstance(case, dict):
            problems.append("case.json 顶层非对象")
        else:
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}

            # 五段覆盖（每段要么有内容，要么明确声明缺失）
            five_coverage = {
                "trend": inner.get("trend"),
                "anomalies": inner.get("detection"),  # detection 是异常段统计
                "causes": inner.get("causes"),
                "rechecks": inner.get("rechecks"),
                "followups": inner.get("followups"),
            }
            declared_gap = res.get("coverage") if isinstance(res.get("coverage"), dict) else {}
            for seg, val in five_coverage.items():
                declared = str(declared_gap.get(seg, "")).lower()
                is_gap = ("gap" in declared or "missing" in declared or "缺" in declared
                          or "不适用" in declared or "n/a" in declared)
                if not non_empty(val) and not is_gap:
                    problems.append("五段之一 %s 无内容且未声明缺失" % seg)

            # 成文报告
            rep = inner.get("report") or ""
            if len(str(rep).strip()) < 200:
                problems.append("report 缺失或不足 200 字")

            # 契约字段
            for f in contract_fields(case):
                if f not in res:
                    problems.append("缺 output_contract 字段: %s" % f)

            # verdict 与状态一致
            verdict_val = inner.get("verdict")
            status = res.get("status")
            if verdict_val in ("answered", "complete", "success") and status not in ("answered", "complete", "success"):
                problems.append("verdict=%s 与 status=%s 矛盾" % (verdict_val, status))
            if inner.get("run_status", {}).get("state") == "error" and status not in ("partial", "failed", "input_error"):
                problems.append("run_status.state=error 但 status=%s" % status)

        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["verify 异常: %s" % e]

    report = {"validator_verdict": verdict, "problems": problems}
    try:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        if args.emit_into:
            cur = load(args.result) or {}
            cur["validator_verdict"] = verdict
            cur.setdefault("self_check", []).append({"item": "verify_check", "verdict": verdict, "problems": len(problems)})
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()