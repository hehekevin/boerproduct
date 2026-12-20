#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py (v3) — 盘点输入 + 抽出完整原稿 + 按真实契约落骨架（纯标准库）。

关键改进（v2 的实测缺陷）：
  v2 只认 draft.md/manuscript.md 文件名；本题真实材料叫
  materials/original.txt + materials/evidence.md，v2 找不到就把所有文本合并写进
  result.text（把研究记录也当成正文 = 违反「锁定范围」）。
  v3 按 case.json 的 materials 清单解析角色：
    draft  原稿  original*/draft*/manuscript*/原稿/稿（不带 evidence/record）
    records 研究记录 evidence*/research*/record*/notes*/记录
    req    编辑要求 requirement*/edit*/instruction*/要求
  result.text 只放原稿；records 单独写到 work/records.txt 供后续脚本用。

骨架严格按 output-contract v0.6 的形状：
  {"case_id","result":{"text"},"evidence":[],"changes":[],
   "status":{"code":"partial","reason"},"uncertainties":[]}

用法：
  python3 build_skeleton.py --case /input/case.json --materials /input/materials \
      --out /app/output --work /app/work
退出码恒 0；任何异常都写出最小骨架。
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True


def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


TEXT_EXT = (".txt", ".md", ".text", ".rst", "")


def json_to_text(obj):
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if isinstance(k, str):
                    out.append(str(k))
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(obj)
    return "\n".join(out)


def read_any(p):
    ext = os.path.splitext(p)[1].lower()
    if ext == ".json":
        d = load_json(p)
        return "" if d is None else json_to_text(d)
    return read_text(p)


def role_of(name):
    low = name.lower()
    if any(k in low for k in ("evidence", "research", "record", "notes", "note_", "记录", "依据")):
        return "records"
    if any(k in low for k in ("requirement", "edit", "instruction", "requirement", "要求", "编辑")):
        return "req"
    if any(k in low for k in ("original", "draft", "manuscript", "paper", "discussion", "原稿", "稿件", "讨论")):
        return "draft"
    return "other"


def resolve_material(case, materials_dir):
    """按 case.materials 清单（相对 /input 或 /input/materials）解析真实文件；
    清单之外再扫 materials 目录补上未列出的文本文件。返回 [(path, role)]。"""
    out = []
    seen = set()
    input_root = os.path.dirname(os.path.abspath(materials_dir)) if materials_dir else ""
    listed = case.get("materials") if isinstance(case, dict) else None
    if isinstance(listed, list):
        for item in listed:
            if not isinstance(item, str):
                continue
            cand = [os.path.join(input_root, item), os.path.join(materials_dir, item),
                    os.path.join(materials_dir, os.path.basename(item))]
            for c in cand:
                if os.path.isfile(c):
                    key = os.path.normcase(os.path.abspath(c))
                    if key not in seen:
                        seen.add(key)
                        out.append((c, role_of(os.path.basename(c))))
                    break
    if materials_dir and os.path.isdir(materials_dir):
        for root, dirs, files in os.walk(materials_dir):
            dirs.sort()
            for fn in sorted(files):
                p = os.path.join(root, fn)
                ext = os.path.splitext(fn)[1].lower()
                if ext not in TEXT_EXT and ext != ".json":
                    continue
                key = os.path.normcase(os.path.abspath(p))
                if key in seen:
                    continue
                seen.add(key)
                out.append((p, role_of(fn)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--materials", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    try:
        os.makedirs(args.out, exist_ok=True)
        os.makedirs(args.work, exist_ok=True)
    except Exception:
        pass

    manifest = {"status": "ok", "files": [], "draft_source": "", "draft_chars": 0,
                "records_chars": 0, "role_chars": {}}
    draft_text, records_text, req_text = "", "", ""
    try:
        case = load_json(args.case) or {}
    except Exception:
        case = {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    manifest["case_id"] = case_id
    manifest["task"] = str(case.get("task") or case.get("edit_requirements") or "")[:300]

    try:
        items = resolve_material(case, args.materials)
        for p, role in items:
            txt = read_any(p)
            rec = {"name": os.path.basename(p), "role": role, "chars": len(txt)}
            manifest["files"].append(rec)
            manifest["role_chars"][role] = manifest["role_chars"].get(role, 0) + len(txt)
            if role == "draft":
                draft_text += (("\n\n" if draft_text else "") + txt)
                manifest["draft_source"] += (("," if manifest["draft_source"] else "") + os.path.basename(p))
            elif role == "records":
                records_text += (("\n\n" if records_text else "") + txt)
            elif role == "req":
                req_text += (("\n\n" if req_text else "") + txt)
        if not draft_text.strip():
            # 清单里没有可识别原稿名：取非 records/req 的最大文本文件
            best, best_len = "", 0
            for p, role in items:
                if role in ("records", "req"):
                    continue
                t = read_any(p)
                if len(t) > best_len:
                    best, best_len = t, len(t)
            if best.strip():
                draft_text = best
                manifest["draft_source"] = "(largest non-record text)"
            else:
                manifest["status"] = "no_draft_found"
        draft_text = draft_text.strip()
        records_text = records_text.strip()
        req_text = req_text.strip()
        manifest["draft_chars"] = len(draft_text)
        manifest["records_chars"] = len(records_text)
        manifest["req_chars"] = len(req_text)

        if draft_text:
            with open(os.path.join(args.work, "draft.txt"), "w", encoding="utf-8") as f:
                f.write(draft_text)
        if records_text:
            with open(os.path.join(args.work, "records.txt"), "w", encoding="utf-8") as f:
                f.write(records_text)
        if req_text:
            with open(os.path.join(args.work, "requirements.txt"), "w", encoding="utf-8") as f:
                f.write(req_text)
        with open(os.path.join(args.work, "materials_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
    except Exception as e:
        manifest["status"] = "degraded"
        manifest["note"] = "%s: %s" % (type(e).__name__, e)

    skeleton = {
        "case_id": case_id,
        "result": {"text": draft_text},
        "evidence": [],
        "changes": [],
        "status": {"code": "partial",
                   "reason": "骨架阶段：已抽取完整原稿，待按冗余防御性表达清理并回填"},
        "uncertainties": [],
        "changelog": [{"step": "build_skeleton",
                       "note": "原稿已抽取（draft_chars=%d），研究记录 %d 字" % (len(draft_text), len(records_text))}],
    }
    result_path = os.path.join(args.out, "result.json")
    try:
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(skeleton, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    manifest["result"] = result_path
    print(json.dumps(manifest, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
