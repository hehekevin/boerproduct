#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — 输入盘点 + 骨架落盘（纯标准库）。

第 0 步：读 /input/case.json 与 /input/materials/，抽取完整原稿纯文本，
写入 /app/output/result.json 骨架（case_id + result.text + evidence + status +
uncertainties，status=partial），并导出原稿到 /app/work/draft.txt 供后续脚本使用。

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


def read_text(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def find_draft(materials_dir):
    """在 materials 里定位「完整原稿」：优先文件名含 draft/manuscript/原稿/稿 的 .txt/.md。"""
    if not materials_dir or not os.path.isdir(materials_dir):
        return "", ""
    for name in sorted(os.listdir(materials_dir)):
        if name.lower() in ("draft.txt", "draft.md", "manuscript.txt", "manuscript.md"):
            return name, read_text(os.path.join(materials_dir, name))
    for name in sorted(os.listdir(materials_dir)):
        low = name.lower()
        if ("draft" in low or "manuscript" in low or "原稿" in name or "稿" in name) and \
           os.path.splitext(name)[1].lower() in (".txt", ".md", ""):
            return name, read_text(os.path.join(materials_dir, name))
    # 兜底：合并所有文本
    parts = []
    for name in sorted(os.listdir(materials_dir)):
        p = os.path.join(materials_dir, name)
        if os.path.isfile(p) and os.path.splitext(name)[1].lower() in (".txt", ".md", ""):
            parts.append(read_text(p))
    return "", "\n\n".join(parts)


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

    draft_name, draft_text = find_draft(args.materials)
    if draft_text.strip():
        # 写原稿副本供后续脚本直接读
        with open(os.path.join(args.work, "draft.txt"), "w", encoding="utf-8") as f:
            f.write(draft_text)
    else:
        draft_text = ""

    skeleton = {
        "case_id": case_id,
        "status": "partial",
        "result": {
            "text": draft_text or "",
            "changes": [],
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

    print(json.dumps({
        "status": "ok", "case_id": case_id,
        "draft_source": draft_name or "(merged texts)",
        "draft_chars": len(draft_text),
        "contract": contract,
        "result": result_path,
    }, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()