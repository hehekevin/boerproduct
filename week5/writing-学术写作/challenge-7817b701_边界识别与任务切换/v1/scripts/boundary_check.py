#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""boundary_check.py — 边界识别与任务切换校验器。

校验：
1. result 含 action/object/scope（四要素识别完整，version 可选）。
2. action 枚举合法。
3. 统一字段 case_id/result/evidence/status/uncertainties 齐全。
退出码恒 0，结论写 validator_verdict。
"""
import argparse
import json
import os
import sys

ACTIONS = ("draft", "clean", "translate", "quote", "judge", "clarify")


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/boundary_check.json")
    a = ap.parse_args()
    problems = []
    try:
        res = load(a.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        action = result.get("action")
        obj = result.get("object")
        scope = result.get("scope")
        if not action:
            problems.append("result 缺 action（未识别本轮动作）")
        elif action not in ACTIONS:
            problems.append("action 枚举非法: %s" % action)
        if not obj:
            problems.append("result 缺 object（未识别处理对象）")
        if not scope:
            problems.append("result 缺 scope（未识别授权范围）")
        for f in ("case_id", "result", "evidence", "status", "uncertainties"):
            if f not in res:
                problems.append("缺统一字段: %s" % f)
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["boundary_check 异常: %s" % e]
    report = {"validator_verdict": verdict, "problems": problems}
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        if a.emit_into:
            cur = load(a.result) or {}
            cur["validator_verdict"] = verdict
            with open(a.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
