#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — 输入盘点 + 骨架落盘（纯标准库，讨论起草预防版）。

第 0 步：读 /input/case.json 与 /input/materials/，写 /app/output/result.json 骨架
（case_id + result.draft + evidence + status + uncertainties，status=partial）。

用法：
  python3 build_skeleton.py --case /input/case.json --materials /input/materials --out /app/output --work /app/work

退出码恒 0；任何异常降级为最小骨架也照常写出。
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
    ap.add_argument("--case", required=True)
    ap.add_argument("--materials", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)

    case = load(args.case) or {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    contract = case.get("output_contract") or ["case_id", "result", "evidence", "status", "uncertainties"]

    skeleton = {
        "case_id": case_id,
        "status": "partial",
        "result": {
            "draft": "",
        },
        "evidence": [],
        "uncertainties": {"summary": "骨架阶段，待后续步骤补全"},
        "changelog": [{"step": "build_skeleton", "note": "骨架落盘完成"}],
    }
    result_path = os.path.join(args.out, "result.json")
    try:
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(skeleton, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print(json.dumps({"status": "error", "note": str(e)}, ensure_ascii=False))
        sys.exit(0)

    print(json.dumps({"status": "ok", "case_id": case_id, "contract": contract,
                      "result": result_path}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()