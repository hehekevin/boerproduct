#!/usr/bin/env python3
"""build_workorder.py — 从 case.json 构建图表解析工单并落骨架 result.json。

工单来源（按优先级）：
1. case.json.organizer_supplied_scope.required_actual_image_files + required_literal_source_table_ids
2. 兜底：case.json 顶层 artifacts/*.png 与 material 中的表 id 引用

用法：
    python3 build_workorder.py --case /input/case.json --input-root /input --out /app/work/workorder.json
工单文件包含 images/tables 清单与骨架 result.json 路径提示。骨架同时写到 --skeleton 指定位置
（默认 /app/output/result.json）。

退出码：恒为 0（禁止中断交付）。输入读不进时落 status=input_error 的骨架并在
status_reason 写明原因与人工接管位置，退出码仍为 0。
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def write_skeleton_error(path, case_path, reason):
    """输入不可读时仍落一份合法骨架，保证盘上永远有交付物。"""
    result = {
        "case_id": None,
        "status": "input_error",
        "status_reason": reason,
        "result": {"objects": [],
                   "object_inventory": {"images": 0, "tables": 0,
                                        "parsed": 0, "not_applicable": 0, "unreadable": 0}},
        "claims": [],
        "uncertainties": {"unreported": [], "unverifiable": [],
                          "conflicts": [], "human_review": [],
                          "summary": reason},
        "changelog": [{"step": "stage0", "change": "build_workorder 输入不可读：%s" % reason}],
    }
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return result


class _LenientParser(argparse.ArgumentParser):
    """参数用法错误也返回 0：绝不因调用姿势问题中断交付（错误信息照实打印）。"""

    def error(self, message):
        sys.stderr.write("[%s] 参数用法错误：%s\n用法：%s\n退出码 0（交付不中断）\n"
                         % (self.prog, message, self.format_usage().strip()))
        raise SystemExit(0)


def _looks_like_contract(fp, blob, skip_paths):
    """工单/结果/指标等契约产物不是材料：按文件名 + 结构键排除（防 found 假阳性）。"""
    base = os.path.basename(fp).lower()
    if base in ("case.json", "workorder.json", "result.json", "metrics.json"):
        return True
    for pat in ("-case.json", "_case.json", "-result.json", "_result.json",
                ".demo.json"):
        if base.endswith(pat):
            return True
    if base.startswith(("workorder", "metrics")):
        return True
    try:
        if os.path.normcase(os.path.abspath(fp)) in skip_paths:
            return True
    except Exception:
        pass
    if base.endswith(".json"):
        low = blob[:20000]
        if '"_notice": "示意输出' in low or '"_notice":"示意输出' in low:
            return True
        if '"organizer_supplied_scope"' in low or '"output_contract"' in low:
            return True
        if '"verification"' in blob and ('"efficiency"' in blob or '"gain_evidence"' in blob):
            return True
    return False


def _structured_table_hit(doc, tid, _depth=12):
    """材料 JSON 里是否以「表对象」形态出现该 id：{id: {rows/columns...}} 或
    {..., id|table_id: tid, rows/columns: [...]}。返回命中类型字符串或 None。"""
    if _depth < 0:
        return None
    row_keys = ("rows", "data", "values", "table")
    col_keys = ("columns", "header", "headers", "col_headers")

    def shaped(d):
        return isinstance(d, dict) and (any(isinstance(d.get(k), list) for k in row_keys)
                                        or any(isinstance(d.get(k), list) for k in col_keys))
    if isinstance(doc, dict):
        v = doc.get(tid)
        if isinstance(v, dict) and shaped(v):
            return "dict_key"
        if str(doc.get("id") or doc.get("table_id") or doc.get("object_id") or "") == tid \
                and shaped(doc):
            return "object_id"
        for k, v in doc.items():
            if k in row_keys:
                continue
            hit = _structured_table_hit(v, tid, _depth - 1)
            if hit:
                return hit
    elif isinstance(doc, list):
        for it in doc:
            hit = _structured_table_hit(it, tid, _depth - 1)
            if hit:
                return hit
    return None


def main() -> int:
    ap = _LenientParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", required=True)
    ap.add_argument("--skeleton", default="/app/output/result.json")
    args = ap.parse_args()

    try:
        with open(args.case, "r", encoding="utf-8") as f:
            case = json.load(f)
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层不是对象")
    except Exception as e:
        reason = ("case.json 读取失败（%s）：%s；人工接管位置：确认 /input/case.json 存在且为合法 JSON"
                  % (args.case, e))
        write_skeleton_error(args.skeleton, args.case, reason)
        print("[build_workorder] verdict=input_error——%s；已落 input_error 骨架，退出码 0" % reason)
        return 0

    scope = case.get("organizer_supplied_scope") or {}
    images, tables = [], []

    for it in scope.get("required_actual_image_files") or []:
        fp = it.get("file") if isinstance(it, dict) else str(it)
        if not fp:
            continue
        cand = [fp, os.path.join(args.input_root, fp), os.path.join(args.input_root, "case", fp)]
        exists = next((c for c in cand if os.path.exists(c)), None)
        images.append({"object_id": os.path.splitext(os.path.basename(fp))[0],
                       "file": exists or fp, "declared_path": fp,
                       "exists": exists is not None,
                       "sha256": (it or {}).get("sha256") if isinstance(it, dict) else None})

    for tid in scope.get("required_literal_source_table_ids") or []:
        tables.append({"object_id": str(tid), "source_file": None, "found": False})

    # 兜底：扫描材料文件（**排除 case.json / workorder.json / result.json 自身**，
    # 否则工单里列出的表 id 会被工单自己"命中"，产生 found 假阳性）
    skip_names = {"case.json", "workorder.json", "result.json", "metrics.json"}
    skip_paths = set()
    for p in (args.case, args.out, args.skeleton):
        if p:
            try:
                skip_paths.add(os.path.normcase(os.path.abspath(p)))
            except Exception:
                pass
    mat_candidates = []
    for root, _dirs, files in os.walk(args.input_root):
        _dirs[:] = sorted(d for d in _dirs if d not in ("__pycache__", ".git", "node_modules"))
        for fn in sorted(files):
            if not fn.lower().endswith((".json", ".md", ".txt")):
                continue
            if fn.lower() in skip_names:
                continue
            fp = os.path.join(root, fn)
            try:
                if os.path.normcase(os.path.abspath(fp)) in skip_paths:
                    continue
            except Exception:
                pass
            mat_candidates.append(fp)
    parsed = []
    for mc in mat_candidates:
        try:
            with open(mc, "r", encoding="utf-8", errors="replace") as f:
                blob = f.read()
        except Exception:
            continue
        if _looks_like_contract(mc, blob, skip_paths):
            continue
        doc = None
        if mc.lower().endswith(".json"):
            try:
                with open(mc, "r", encoding="utf-8", errors="replace") as f:
                    doc = json.load(f)
            except Exception:
                doc = None
        parsed.append((mc, blob, doc))
    # 第一遍：结构化命中（表 id 是材料 JSON 里的表对象键/对象 id）优先
    for mc, _blob, doc in parsed:
        if doc is None:
            continue
        for t in tables:
            if t["found"]:
                continue
            kind = _structured_table_hit(doc, t["object_id"])
            if kind:
                t["found"] = True
                t["source_file"] = os.path.relpath(mc, args.input_root).replace("\\", "/")
                t["match_kind"] = "structured"
    # 第二遍：剩余表 id 才用子串命中（md/txt 等非结构化材料）
    for mc, blob, _doc in parsed:
        for t in tables:
            if not t["found"] and t["object_id"] in blob:
                t["found"] = True
                t["source_file"] = os.path.relpath(mc, args.input_root).replace("\\", "/")
                t["match_kind"] = "substring"
    scanned_dirs = set()
    if len(images) == 0:
        for mc, _blob, _doc in parsed:
            base = os.path.dirname(mc)
            if base in scanned_dirs or not os.path.isdir(base):
                continue
            scanned_dirs.add(base)
            for fn in sorted(os.listdir(base)):
                if fn.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")):
                    fp = os.path.join(base, fn)
                    images.append({"object_id": os.path.splitext(fn)[0], "file": fp,
                                   "declared_path": fn, "exists": True, "sha256": None})

    workorder = {
        "case_id": case.get("case_id"),
        "images": images,
        "tables": tables,
        "note": "images 来自工单或兜底扫描；tables 未在材料中找到时 found=false（解析时须列为缺口）",
    }
    try:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(workorder, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print("[build_workorder] WARN：工单写盘失败（%s）；继续落骨架，退出码 0" % e)

    # 骨架
    objects = []
    for im in images:
        objects.append({"object_id": im["object_id"], "kind": "image", "file": im["file"],
                        "image_class": "unknown", "status": "unprocessed", "axes": [],
                        "elements": {}, "readings": [], "table": None,
                        "gaps": [], "qualitative": None, "source_locator": im["declared_path"]})
    for t in tables:
        objects.append({"object_id": t["object_id"], "kind": "table", "file": t.get("source_file"),
                        "image_class": None, "status": "unprocessed", "axes": [],
                        "elements": {}, "readings": [], "table": None,
                        "gaps": [] if t["found"] else ["declared table id not found in provided material"],
                        "qualitative": None, "source_locator": t["object_id"]})

    result = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "result": {"objects": objects,
                   "object_inventory": {"images": len(images), "tables": len(tables),
                                        "parsed": 0, "not_applicable": 0, "unreadable": 0}},
        "claims": [],
        "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [],
                          "human_review": [],
                          "summary": "骨架：全部工单对象待解析（unprocessed）"},
        "changelog": [{"step": "stage0", "change": "build_workorder 落骨架，images=%d tables=%d" % (len(images), len(tables))}],
    }
    try:
        os.makedirs(os.path.dirname(args.skeleton) or ".", exist_ok=True)
        with open(args.skeleton, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print("[build_workorder] WARN：骨架写盘失败（%s）；退出码 0" % e)

    print("[build_workorder] images=%d tables=%d；工单→%s，骨架→%s" % (
        len(images), len(tables), args.out, args.skeleton))
    missing = [im["declared_path"] for im in images if not im["exists"]]
    if missing:
        print("[build_workorder] 警告：工单声明但未找到的图片文件：%s（解析时按缺口处理）" % missing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
