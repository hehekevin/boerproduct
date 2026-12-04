#!/usr/bin/env python3
"""draft_check.py — 讨论起草校验器。校验 draft 正文完整 + 统一字段齐全。退出码恒 0。"""
import argparse, json, os, sys
def load(p):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True); ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true"); ap.add_argument("--out", default="/app/work/draft_check.json")
    a = ap.parse_args()
    problems = []
    try:
        res = load(a.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        draft = result.get("draft") or result.get("text") or ""
        if len(str(draft).strip()) < 100: problems.append("draft 正文缺失或过短")
        for f in ("case_id","result","evidence","status","uncertainties"):
            if f not in res: problems.append("缺统一字段: %s" % f)
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"; problems = ["draft_check 异常: %s" % e]
    report = {"validator_verdict": verdict, "problems": problems}
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f: json.dump(report, f, ensure_ascii=False, indent=1)
        if a.emit_into:
            cur = load(a.result) or {}; cur["validator_verdict"] = verdict
            with open(a.result, "w", encoding="utf-8") as f: json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception: pass
    print(json.dumps(report, ensure_ascii=False)); sys.exit(0)
if __name__ == "__main__":
    main()
