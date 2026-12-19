#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — 文献翻译 Skill 第 0 步：读契约 → 落 result.json 骨架 + 输入台账（纯标准库）。

- output_contract 兼容 dict / list / fields|required_fields；缺失时回退默认键并在 change_log 说明。
- 契约键写在 result.json 顶层（本题 output_contract 为顶层字段），同时保证 case_id/status/status_reason/
  task_type/source_info/outputs/stats/verification/uncertainty/change_log/notes 存在。
- 递归扫描 input-root 找材料（pdf/txt/md），记入 source_info 与 work/ledger.json。

usage: python3 build_skeleton.py --case /input/case.json --input-root /input \
         --out /app/output/result.json --work-dir /app/work
"""
import argparse
import json
import os
import sys

DEFAULTS = ["task_type", "status", "status_reason", "source_info", "outputs", "stats",
            "verification", "uncertainty", "change_log", "notes"]


def contract_keys(case):
    oc = (case or {}).get("output_contract") or (case or {}).get("contract")
    keys = []
    if isinstance(oc, dict):
        keys = [str(k) for k in oc.keys() if not str(k).startswith("_")]
    elif isinstance(oc, list):
        keys = [str(k) for k in oc if not str(k).startswith("_")]
    if not keys:
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            v = (case or {}).get(k)
            if isinstance(v, list) and v:
                keys = [str(x) for x in v if not str(x).startswith("_")]
                break
    return keys


def find_material(root):
    cands = []
    if root and os.path.isdir(root):
        for dp, dn, files in os.walk(root):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for fn in sorted(files):
                if fn.lower().endswith((".pdf", ".txt", ".md")):
                    cands.append(os.path.join(dp, fn))
    pdfs = [c for c in cands if c.lower().endswith(".pdf")]
    if pdfs:
        return pdfs[0], pdfs
    return (cands[0] if cands else None), cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work-dir", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    case = {}
    if os.path.isfile(args.case):
        try:
            case = json.load(open(args.case, encoding="utf-8")) or {}
        except Exception:
            case = {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    keys = contract_keys(case)
    fallback = not keys
    if fallback:
        keys = list(DEFAULTS)

    mat, cands = find_material(args.input_root)
    text_source = "pdf_text_layer" if (mat or "").lower().endswith(".pdf") else "plain_text"

    result = {
        "case_id": case_id,
        "task_type": "paper_translation",
        "status": "partial",
        "status_reason": "skeleton created, awaiting segmentation/translation",
        "source_info": {"file": mat, "pages": 0, "language": "en",
                        "text_source": text_source, "translation_scope": "full text"},
        "outputs": {"bilingual_file": "/app/output/bilingual.md",
                    "glossary_file": "/app/output/glossary.csv",
                    "verification_file": "/app/output/verification.md"},
        "stats": {"total_units": 0, "translated_units": 0, "flagged_units": 0,
                  "glossary_locked_terms": 0, "glossary_pending_terms": 0,
                  "verification_rounds": 0},
        "verification": {"alignment_passed": None, "terminology_consistency_passed": None,
                         "number_unit_check_passed": None, "placeholder_leftover_count": None,
                         "issues": []},
        "uncertainty": [],
        "change_log": [{"step": "skeleton", "action": "init", "detail": "result 骨架已建"}],
        "notes": "",
    }
    for k in keys:
        if k not in result:
            result[k] = None
    if fallback:
        result["change_log"].append({"step": "contract_fallback", "action": "default_keys",
                                     "detail": "output_contract 缺失，用默认键"})

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.work_dir, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "contract_fields": keys, "contract_fallback": fallback,
                   "material": mat, "candidates": len(cands), "text_source": text_source},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.work_dir, "skill_marker.json"), "w", encoding="utf-8") as f:
        json.dump({"skill": "academic-paper-translate", "version": "v2"}, f, ensure_ascii=False)

    print(json.dumps({"case_id": case_id, "material": mat, "contract_fields": keys,
                      "fallback": fallback}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        tb = traceback.format_exc()
        try:
            out = "/app/output/result.json"
            for i, a in enumerate(sys.argv):
                if a == "--out" and i + 1 < len(sys.argv):
                    out = sys.argv[i + 1]
            json.dump({"case_id": "unknown", "status": "failed",
                       "status_reason": "build_skeleton crashed", "traceback": tb,
                       "uncertainty": [], "change_log": []},
                      open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(tb)
        sys.exit(0)
