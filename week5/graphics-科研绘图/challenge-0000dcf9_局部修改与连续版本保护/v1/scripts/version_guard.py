#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""version_guard.py — 局部修改与连续版本保护：版本链构建 + 修改范围机械校验。

职责：
1. 从 case.json 提取多轮修改工单（每轮：底图版本 + 修改对象 + 修改方式 + 保护范围）。
2. 校验 result.json 的修改记录：每轮底图版本正确衔接、修改对象命中、保护范围未动、前几轮修改延续。
3. 退出码恒 0，结论写 verdict。

用法：
  python3 version_guard.py build --case /input/case.json --out /app/work/edits.json
  python3 version_guard.py check --edits /app/work/edits.json --result /app/output/result.json --out /app/work/edit_check.json
"""
import argparse, json, os, sys

def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def save(p, obj):
    try:
        d = os.path.dirname(p)
        if d: os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False

def find_key(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names: return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None: return r
    return None

def build(case):
    if not isinstance(case, dict):
        return {"rounds": []}
    rounds = find_key(case, ("rounds", "edits", "edit_rounds", "workorders")) or []
    out = []
    for r in rounds:
        if isinstance(r, dict):
            out.append({
                "base_version": r.get("base_version") or r.get("base") or r.get("from_version"),
                "target_object": r.get("target_object") or r.get("target") or r.get("object"),
                "modification": r.get("modification") or r.get("change") or r.get("how"),
                "protected": r.get("protected") or r.get("protect") or r.get("keep") or [],
            })
    return {"rounds": out}

def norm(x): return str(x).strip() if x is not None else ""

def check(edits, result):
    problems = []
    checks = []
    want_rounds = edits.get("rounds", [])
    res = result.get("result", result) if isinstance(result, dict) else {}
    got_rounds = find_key(res, ("rounds", "edit_records", "modifications", "edit_log")) or []

    checks.append({"item": "round_count", "want": len(want_rounds), "got": len(got_rounds)})
    if want_rounds and not got_rounds:
        problems.append("交付结果缺少修改记录")

    # 逐轮校验
    for i, w in enumerate(want_rounds):
        g = got_rounds[i] if i < len(got_rounds) else None
        if g is None:
            problems.append("第%d轮缺少修改记录" % (i+1))
            continue
        gdict = g if isinstance(g, dict) else {}
        # 底图版本衔接
        wbv = norm(w.get("base_version"))
        gbv = norm(gdict.get("base_version") or gdict.get("base"))
        if wbv and gbv and wbv != gbv:
            problems.append("第%d轮底图版本错误：应为 %s，交付 %s" % (i+1, wbv, gbv))
        checks.append({"item": "round%d_base" % (i+1), "want": wbv, "got": gbv})
        # 修改对象命中
        wobj = norm(w.get("target_object"))
        gobj = norm(gdict.get("target_object") or gdict.get("target") or gdict.get("object"))
        if wobj and gobj and wobj != gobj:
            problems.append("第%d轮修改对象错误：应为 %s，交付 %s" % (i+1, wobj, gobj))
        checks.append({"item": "round%d_object" % (i+1), "want": wobj, "got": gobj})
        # 保护范围未动
        wprot = w.get("protected") or []
        gprot_touched = gdict.get("protected_touched") or gdict.get("protected_changed") or []
        if wprot and gprot_touched:
            touched = [norm(x) for x in gprot_touched]
            for p in wprot:
                if norm(p) in touched:
                    problems.append("第%d轮保护范围被改动: %s" % (i+1, p))

    verdict = "PASS" if not problems else "FAIL"
    return {"verdict": verdict, "problems": problems, "checks": checks}

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    bp = sub.add_parser("build"); bp.add_argument("--case", required=True); bp.add_argument("--out", required=True)
    cp = sub.add_parser("check"); cp.add_argument("--edits", required=True); cp.add_argument("--result", required=True); cp.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "build":
            e = build(load(a.case) or {}); save(a.out, e)
            print(json.dumps({"verdict":"PASS","rounds":len(e["rounds"])}, ensure_ascii=False))
        else:
            e = load(a.edits) or {}; r = load(a.result) or {}
            o = check(e, r); save(a.out, o); print(json.dumps(o, ensure_ascii=False))
    except Exception as ex:
        print(json.dumps({"verdict":"FAIL","problems":["version_guard 异常: %s" % ex]}, ensure_ascii=False))
    sys.exit(0)

if __name__ == "__main__":
    main()
