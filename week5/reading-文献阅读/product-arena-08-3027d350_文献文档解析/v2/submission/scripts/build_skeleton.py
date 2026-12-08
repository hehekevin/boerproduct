#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — PDF 解析主入口：落 result.json 骨架 + 驱动提取/结构/表格。

五步流程粘合：
  Step0 读契约 + 落骨架（本脚本）
  Step1 pdf_extract（文本层 + 页坐标 + ToUnicode）
  Step2 pdf_structure（结构/图注/章节/双栏/页眉页脚/公式/参考文献）
  Step3 table_parse（矩形网格表格）
  Step4 verify_check（机械复核）
  Step5 gain_probe（正常/退化双跑）

本脚本只做 Step0，但把后续命令打印出来供 Agent 逐条执行（确定性步骤 0 请求）。
"""
import json
import os
import sys


def main():
    args = sys.argv[1:]
    case_path = "/input/case.json"
    out = "/app/output/result.json"
    work = "/app/work"
    input_root = "/input"
    i = 0
    while i < len(args):
        if args[i] == "--case":
            case_path = args[i+1]; i += 2
        elif args[i] == "--out":
            out = args[i+1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i+1]; i += 2
        elif args[i] == "--input-root":
            input_root = args[i+1]; i += 2
        else:
            i += 1

    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    case = {}
    if os.path.isfile(case_path):
        try:
            case = json.load(open(case_path, encoding="utf-8")) or {}
        except Exception:
            case = {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    contract = case.get("output_contract") or case.get("contract") or {}

    # 找 PDF 路径
    pdf_path = None
    for dp, _dn, files in os.walk(input_root):
        for fn in sorted(files):
            if fn.lower().endswith(".pdf"):
                pdf_path = os.path.join(dp, fn)
                break
        if pdf_path:
            break

    result = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "skeleton created, awaiting extraction",
        "result": dict((k, None) for k in contract.keys()),
        "evidence": {"pdf_path": pdf_path, "pages": []},
        "uncertainty": [],
        "changes": [{"step": "skeleton", "note": "result 骨架已建"}],
    }
    # 契约缺失时用默认键
    if not contract:
        result["result"] = {"sections": None, "paragraphs": None, "figures": None,
                            "tables": None, "formulas": None, "references": None}
        result["changes"].append({"step": "contract_fallback", "note": "output_contract 缺失，用默认结构"})

    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    # 写 ledger（契约字段台账）
    with open(os.path.join(work, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "output_contract_fields": sorted(contract.keys()),
                   "pdf_path": pdf_path}, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": result["status"], "case_id": case_id,
                      "pdf_path": pdf_path, "contract_fields": sorted(contract.keys())},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        try:
            json.dump({"case_id": "unknown", "status": "failed", "status_reason": "build_skeleton crashed",
                       "traceback": traceback.format_exc()},
                      open("/app/output/result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(traceback.format_exc())
        sys.exit(0)