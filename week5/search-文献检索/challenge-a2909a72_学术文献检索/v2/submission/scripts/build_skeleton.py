#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — 学术文献检索：输入盘点 + 落 result.json 骨架。

读 /input/case.json 与全部材料，：
1. 提取 case_id + output_contract 全键，落骨架（每键未知填 null，绝不省略）。
2. 盘点材料文件（路径/类型/大小/是否有文本），供后续检索定位。
3. 若材料的 REAL JSON 响应/materials 字段存在，抽取书目记录写 /app/work/records.json（供 search_engine 用）。

任何异常降级退出码 0；骨架 result.json 始终可解析。
用法：
  python build_skeleton.py --case /input/case.json --input-root /input \
      --out /app/output/result.json --work-dir /app/work
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

TEXT_EXT = {".md", ".txt", ".tex", ".bib", ".json", ".csv", ".tsv", ".ris", ".xml"}


def _load(p):
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return None


def _read_text(p, limit=2_000_000):
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except Exception:
        return ""


def _contract_keys(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        for k in (("outputContract", "contract", "expected_outputs", "deliverables")):
            if isinstance(case, dict) and case.get(k):
                oc = case[k]
                break
    keys = []
    if isinstance(oc, dict):
        oc = oc.get("output_contract", oc)
        keys = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                keys.append(it)
            elif isinstance(it, dict):
                keys.append(str(it.get("name") or it.get("field") or it.get("key") or ""))
    return [k for k in keys if k]


def _case_id(case):
    if not isinstance(case, dict):
        return ""
    for k in ("case_id", "caseId", "id", "case"):
        v = case.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def _walk(root):
    out = []
    if not os.path.isdir(root):
        return out
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in {"__pycache__", ".git"}]
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            try:
                out.append({"path": p, "rel": os.path.relpath(p, root), "bytes": os.path.getsize(p)})
            except OSError:
                continue
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work-dir", default="/app/work")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    os.makedirs(args.work_dir, exist_ok=True)

    case = _load(args.case) or {}
    case_id = _case_id(case)
    keys = _contract_keys(case)

    # 材料盘点
    files = _walk(args.input_root)
    materials = []
    for f in files:
        ext = os.path.splitext(f["rel"])[1].lower()
        text = _read_text(f["path"]) if ext in TEXT_EXT else ""
        materials.append({"path": f["path"], "rel": f["rel"], "bytes": f["bytes"],
                          "kind": ext or "other", "text": text,
                          "has_text": bool(text.strip())})

    # 骨架
    skeleton = {"case_id": case_id, "status": "partial"}
    for k in keys or ["result"]:
        skeleton[k] = None
    skeleton.setdefault("result", {})
    skeleton["result"] = {
        "research_question": "", "scope": {}, "records": [], "dedup": [],
        "ranked_records": [], "queries": [], "coverage": None,
        "search_report": "", "run_status": {"state": "skeleton", "reason": "待检索"},
        "verdict": "partially_delivered", "verdict_basis": "骨架已落，检索未执行",
    }
    # case.json 里已有的 research_question/task 透传
    if isinstance(case, dict):
        for rk in ("research_question", "question", "task", "instruction"):
            if isinstance(case.get(rk), str) and case[rk]:
                skeleton["result"]["research_question"] = case[rk][:500]
                break
        if isinstance(case.get("scope"), dict):
            skeleton["result"]["scope"] = case["scope"]
        elif isinstance(case.get("constraints"), dict):
            skeleton["result"]["scope"] = case["constraints"]

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(skeleton, f, ensure_ascii=False, indent=1)

    # 材料书目预抽取（供 search_engine 复用）
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import search_engine as se
        recs = se.extract_records(materials)
        dd = se.dedupe(recs)
        with open(os.path.join(args.work_dir, "records.json"), "w", encoding="utf-8") as f:
            json.dump(dd, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    print(json.dumps({"ok": True, "case_id": case_id, "contract_keys": keys,
                      "n_materials": len(materials), "with_text": sum(1 for m in materials if m["has_text"]),
                      "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(json.dumps({"ok": False, "degraded": str(e)}, ensure_ascii=False))
        sys.exit(0)