#!/usr/bin/env python3
"""judge_check.py — 语境判别校验器。校验候选全判、decision 合法、有依据。退出码恒 0。"""
import argparse, json, os, sys
DECISIONS = ("should_change", "should_keep")
def load(p):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True); ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true"); ap.add_argument("--out", default="/app/work/judge_check.json")
    a = ap.parse_args()
    problems = []
    try:
        res = load(a.result) or {}; case = load(a.case) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        judgments = result.get("judgments", [])
        cands = case.get("candidates") or case.get("anchors") or []
        want = [str(c.get("id") if isinstance(c, dict) else c) for c in cands] if isinstance(cands, list) else []
        got = [str(j.get("id")) for j in judgments if isinstance(j, dict)]
        for i in want:
            if i not in got: problems.append("候选未判: %s" % i)
        for j in judgments:
            if isinstance(j, dict):
                if j.get("decision") not in DECISIONS:
                    problems.append("%s decision 非法: %s" % (j.get("id"), j.get("decision")))
                if not j.get("evidence"): problems.append("%s 缺依据" % j.get("id"))
        for f in ("case_id","result","evidence","status","uncertainties"):
            if f not in res: problems.append("缺统一字段: %s" % f)
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"; problems = ["judge_check 异常: %s" % e]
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
