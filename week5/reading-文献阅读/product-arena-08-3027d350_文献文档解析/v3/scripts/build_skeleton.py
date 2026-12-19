#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — PDF 解析主入口 Step0：读契约 + 落 result.json 骨架 + 契约/输入台账。

v3 加固：
  - output_contract 兼容四种形态：dict / 字段名 list / case.fields|required_fields / 无契约（回退默认六键）。
  - 递归扫描 input-root 找 PDF（跳过隐藏目录），记入 evidence.pdf_path 与 ledger。
  - 骨架字段全部置 null；Step2 pdf_structure 会按契约键（含词根别名）回填，verify_check C1 会核对是否已回填。

用法： python3 build_skeleton.py --case /input/case.json --input-root /input \
        --out /app/output/result.json --work-dir /app/work
退出码恒 0。
"""
import argparse
import json
import os
import sys

DEFAULT_KEYS = ["sections", "paragraphs", "figures", "tables", "formulas", "references"]


def contract_keys(case):
    case = case or {}
    oc = case.get("output_contract") or case.get("contract")
    keys = []
    if isinstance(oc, dict):
        keys = [str(k) for k in oc.keys() if not str(k).startswith("_")]
    elif isinstance(oc, list):
        keys = [str(k) for k in oc if not str(k).startswith("_")]
    if not keys:
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            v = case.get(k)
            if isinstance(v, list) and v:
                keys = [str(x) for x in v if not str(x).startswith("_")]
                break
            if isinstance(v, dict) and v:
                keys = [str(x) for x in v.keys() if not str(x).startswith("_")]
                break
    return keys


def find_pdfs(input_root):
    out = []
    if not input_root or not os.path.isdir(input_root):
        return out
    for dp, dn, files in os.walk(input_root):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for fn in sorted(files):
            if fn.lower().endswith(".pdf"):
                out.append(os.path.join(dp, fn))
    return sorted(out)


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
        keys = list(DEFAULT_KEYS)

    pdfs = find_pdfs(args.input_root)
    pdf_path = pdfs[0] if pdfs else None

    changes = [{"step": "skeleton", "note": "result 骨架已建（契约键 %d 个，全部置 null 待回填）" % len(keys)}]
    if fallback:
        changes.append({"step": "contract_fallback", "note": "output_contract 缺失，用默认六键"})

    result = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "skeleton created, awaiting extraction",
        "result": dict((k, None) for k in keys),
        "evidence": {"pdf_path": pdf_path, "pages": [], "coverage": {}},
        "uncertainty": [],
        "changes": changes,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    with open(os.path.join(args.work_dir, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "output_contract_fields": list(keys),
                   "contract_fallback": fallback, "pdf_path": pdf_path,
                   "pdfs_found": len(pdfs)}, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.work_dir, "skill_marker.json"), "w", encoding="utf-8") as f:
        json.dump({"skill": "pdf-paper-parse", "version": "v3"}, f, ensure_ascii=False)

    print(json.dumps({"status": result["status"], "case_id": case_id, "pdf_path": pdf_path,
                      "pdfs_found": len(pdfs), "contract_fields": keys,
                      "contract_fallback": fallback}, ensure_ascii=False))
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
            json.dump({"case_id": "unknown", "status": "failed_with_cause",
                       "status_reason": "build_skeleton crashed", "traceback": tb,
                       "result": {}, "evidence": {}, "uncertainty": [], "changes": []},
                      open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(tb)
        sys.exit(0)
