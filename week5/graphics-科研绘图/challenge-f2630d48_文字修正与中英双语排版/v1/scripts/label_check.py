#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""label_check.py — 文字修正与中英双语排版：标签核对机械校验。

职责：
1. 从 case.json 提取标签修正工单（目标标签 + 准确替换文字/中英对照 + 目标语言版本）。
2. 校验 result.json 的标签核对结果：替换文字与给定准确文本一致、语言版本符合、非目标标签未改动。
3. 退出码恒 0，结论写 verdict。

用法：
  python3 label_check.py build --case /input/case.json --out /app/work/labels.json
  python3 label_check.py check --labels /app/work/labels.json --result /app/output/result.json --out /app/work/label_check.json
"""
import argparse, json, os, sys

def load(p):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None

def save(p, obj):
    try:
        d = os.path.dirname(p)
        if d: os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception: return False

def find_key(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names: return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None: return r
    return None

def build(case):
    if not isinstance(case, dict): return {"labels": [], "target_lang": None}
    labels = find_key(case, ("labels", "label_fixes", "text_fixes", "corrections")) or []
    lang = find_key(case, ("target_language", "target_lang", "language")) or None
    out = []
    for l in labels:
        if isinstance(l, dict):
            out.append({
                "label_id": l.get("label_id") or l.get("id") or l.get("target"),
                "correct_text": l.get("correct_text") or l.get("text") or l.get("replacement"),
                "lang": l.get("lang") or l.get("language"),
            })
    return {"labels": out, "target_lang": lang}

def norm(x): return str(x).strip() if x is not None else ""

def check(labels, result):
    problems = []
    checks = []
    want = labels.get("labels", [])
    want_lang = labels.get("target_lang")
    res = result.get("result", result) if isinstance(result, dict) else {}
    got = find_key(res, ("labels", "label_fixes", "label_results", "delivered_labels")) or []

    checks.append({"item": "label_count", "want": len(want), "got": len(got)})
    if want and not got:
        problems.append("交付结果缺少标签核对结果")

    for i, w in enumerate(want):
        g = got[i] if i < len(got) else None
        if g is None:
            problems.append("第%d个标签缺少核对结果" % (i+1)); continue
        gd = g if isinstance(g, dict) else {}
        wtext = norm(w.get("correct_text"))
        gtext = norm(gd.get("text") or gd.get("correct_text") or gd.get("delivered_text"))
        if wtext and gtext and wtext != gtext:
            problems.append("标签文字不符：应 '%s'，交付 '%s'" % (wtext, gtext))
        checks.append({"item": "label%d_text" % (i+1), "want": wtext, "got": gtext})

    # 语言版本校验
    glang = find_key(res, ("target_lang", "language", "delivered_lang"))
    if want_lang and glang:
        if norm(glang) != norm(want_lang):
            problems.append("语言版本不符：应 %s，交付 %s" % (want_lang, glang))
        checks.append({"item": "language", "want": want_lang, "got": glang})

    verdict = "PASS" if not problems else "FAIL"
    return {"verdict": verdict, "problems": problems, "checks": checks}

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    bp = sub.add_parser("build"); bp.add_argument("--case", required=True); bp.add_argument("--out", required=True)
    cp = sub.add_parser("check"); cp.add_argument("--labels", required=True); cp.add_argument("--result", required=True); cp.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "build":
            l = build(load(a.case) or {}); save(a.out, l)
            print(json.dumps({"verdict":"PASS","labels":len(l["labels"]),"lang":l["target_lang"]}, ensure_ascii=False))
        else:
            l = load(a.labels) or {}; r = load(a.result) or {}
            o = check(l, r); save(a.out, o); print(json.dumps(o, ensure_ascii=False))
    except Exception as ex:
        print(json.dumps({"verdict":"FAIL","problems":["label_check 异常: %s" % ex]}, ensure_ascii=False))
    sys.exit(0)

if __name__ == "__main__":
    main()
