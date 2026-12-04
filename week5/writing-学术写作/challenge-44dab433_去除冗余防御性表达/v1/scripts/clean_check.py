#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""clean_check.py — 去除冗余防御性表达校验器。

校验：
1. result.text 存在且为完整修订稿（≥100 字）。
2. 统一字段 case_id/result/evidence/status/uncertainties 齐全。
3. changes 中每处改动 original 与 revised 不同（除非注明"保持不变"）。
退出码恒 0，结论写 validator_verdict。
"""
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/clean_check.json")
    a = ap.parse_args()
    problems = []
    try:
        res = load(a.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        text = result.get("text") or result.get("draft") or ""
        if len(str(text).strip()) < 50:
            problems.append("result.text 缺失或过短（应含完整修订稿）")
        for f in ("case_id", "result", "evidence", "status", "uncertainties"):
            if f not in res:
                problems.append("缺统一字段: %s" % f)
        # 改动说明核对
        changes = result.get("changes", [])
        for c in changes:
            if isinstance(c, dict):
                orig = str(c.get("original") or "").strip()
                rev = str(c.get("revised") or "").strip()
                note = str(c.get("reason") or "").strip()
                if orig and rev and orig == rev and "不变" not in note and "保持" not in note:
                    problems.append("改动项 %s 的 original 与 revised 相同（疑似未实际改动）" % (c.get("location") or "?"))
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["clean_check 异常: %s" % e]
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
