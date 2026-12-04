#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fidelity_check.py — 保真改写校验器。
校验：编号段齐全、每段有 rewrite + 核对表、统一字段齐全、未改未编号段。退出码恒 0。"""
import argparse, json, os, sys

def load(p):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/fidelity_check.json")
    a = ap.parse_args()
    problems = []
    try:
        res = load(a.result) or {}
        case = load(a.case) or {}
        # 期望编号段：从 case 提取，或默认 E01-E08
        ids = None
        oc = case.get("output_contract") if isinstance(case, dict) else None
        edits = case.get("edits") or case.get("targets") or case.get("numbered") or None
        if isinstance(edits, list):
            ids = [str(e.get("id") if isinstance(e, dict) else e) for e in edits]
        if not ids:
            ids = ["E%02d" % i for i in range(1, 9)]  # 默认 E01-E08
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        rewrites = result.get("rewrites", [])
        checklist = result.get("fidelity_checklist", [])
        got_ids = [str(r.get("id")) for r in rewrites if isinstance(r, dict)]
        # 段齐全
        for i in ids:
            if i not in got_ids:
                problems.append("缺编号段: %s" % i)
        # 每段有 rewrite
        for r in rewrites:
            if isinstance(r, dict) and not (r.get("rewrite") or r.get("text")):
                problems.append("%s 缺改写稿" % r.get("id"))
        # 核对表
        chk_ids = [str(c.get("id")) for c in checklist if isinstance(c, dict)]
        for i in ids:
            if i not in chk_ids:
                problems.append("%s 缺保真核对表" % i)
        # 未改未编号段（rewrites 出现 ids 之外）
        for gid in got_ids:
            if gid not in ids:
                problems.append("改了未编号段: %s" % gid)
        # 统一字段
        for f in ("case_id", "result", "evidence", "status", "uncertainties"):
            if f not in res:
                problems.append("缺统一字段: %s" % f)
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"; problems = ["fidelity_check 异常: %s" % e]
    report = {"validator_verdict": verdict, "problems": problems}
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f: json.dump(report, f, ensure_ascii=False, indent=1)
        if a.emit_into:
            cur = load(a.result) or {}
            cur["validator_verdict"] = verdict
            with open(a.result, "w", encoding="utf-8") as f: json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception: pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)

if __name__ == "__main__":
    main()
