#!/usr/bin/env python3
"""prepare.py — 一条命令：读 case.json → 找材料 → 逐字抽表并直接写进 result.json 骨架。

做的事（确定性，纯标准库，只读材料，不改材料）：
1. 读 case.json，取 organizer_supplied_scope 的必做对象：
   required_actual_image_files（图，含 sha256 声明）与 required_literal_source_table_ids（表 id）；
   工单字段缺失时回退为扫描 input-root 下的图片文件 / 材料 JSON 里带 id 的表对象。
2. 在材料文件（json/md/txt）中定位每个表 id，**原样**抽出 columns / rows（不换算、不补零、
   不重排；空值记 missing），连同 caption / source_file / locator 一起直接写入 result.json 的
   表格对象（status=parsed）；找不到的表 → status=unreadable + gaps，不构造。
3. 生成 result.json 骨架：顶层 case_id / status / result / claims / uncertainties 五字段齐；
   图片对象 status=unprocessed，留给 Agent 看完图再补。
4. 写 workorder.json：images（对象、路径、sha256 实际值对照）、tables 摘要、paragraphs
   （paragraph_id + 原文摘录，claims 从这里抄 paragraph_id 与逐字引文）。
5. 写 tables.ref.json：本次写入 result.json 的表内容快照，check.py 用它做逐字一致性比对。

退出码恒 0（任何路径）。输入读不进 → 仍落 status=input_error 骨架。

用法：
    python3 prepare.py --case /input/case.json --input-root /input \\
        --out /app/work --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

sys.dont_write_bytecode = True

TOOL = "chart2data/prepare"
VERSION = "4.0"

ROW_KEYS = ("rows", "data", "values")
COL_KEYS = ("columns", "header", "headers", "col_headers")
TEXT_EXT = (".json", ".md", ".txt", ".csv", ".tsv")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
SKIP_BASENAMES = {"case.json", "workorder.json", "result.json", "metrics.json",
                  "tables.ref.json", "check_report.json"}
MISSING_TOKENS = {"", "missing", "na", "n/a", "none", "null", "-", "—"}
TEXT_FIELDS = ("text", "paragraph", "content", "sentence", "body", "abstract")
CAPTION_FIELDS = ("caption", "notes", "note", "description", "summary", "quote")
ID_KEYS = ("id", "table_id", "object_id", "paragraph_id", "para_id")


class _LenientParser(argparse.ArgumentParser):
    """参数用法错误也返回 0：绝不因调用姿势问题中断交付（错误信息照实打印）。"""

    def error(self, message):
        sys.stderr.write("[%s] 参数用法错误：%s\n用法：%s\n退出码 0（交付不中断）\n"
                         % (self.prog, message, self.format_usage().strip()))
        raise SystemExit(0)


def norm(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def write_json(path, obj):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        sys.stderr.write("[prepare] WARN 写盘失败 %s: %s\n" % (path, e))
        return False


def rel(path, root):
    try:
        return os.path.relpath(path, root).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


# ---------------------------------------------------------------- 表结构识别
def cell_str(v):
    if v is None:
        return "missing"
    if isinstance(v, str):
        return v if v.strip() else "missing"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return repr(v)
    return str(v)


def _get_list(d, keys):
    for k in keys:
        if isinstance(d.get(k), list):
            return d.get(k)
    return None


def has_table_shape(d):
    if not isinstance(d, dict):
        return False
    if _get_list(d, ROW_KEYS) is not None or _get_list(d, COL_KEYS) is not None:
        return True
    inner = d.get("table")
    return isinstance(inner, dict) and has_table_shape(inner)


def table_payload(d):
    """返回带 rows/columns 的字典本体（兼容 {"table": {...}} 包裹）。"""
    if _get_list(d, ROW_KEYS) is not None or _get_list(d, COL_KEYS) is not None:
        return d
    inner = d.get("table")
    if isinstance(inner, dict) and has_table_shape(inner):
        return inner
    return d


def rows_to_matrix(rows_raw, max_rows=500):
    out, truncated = [], False
    for r in rows_raw or []:
        if len(out) >= max_rows:
            truncated = True
            break
        if isinstance(r, dict):
            out.append([cell_str(v) for v in r.values()])
        elif isinstance(r, (list, tuple)):
            out.append([cell_str(v) for v in r])
        else:
            out.append([cell_str(r)])
    return out, truncated


def build_table(tid, node, source_file, root, locator):
    d = table_payload(node)
    cols = _get_list(d, COL_KEYS)
    rows_raw = _get_list(d, ROW_KEYS)
    if cols is None and rows_raw is None:
        return None
    cols = [cell_str(c) for c in cols] if cols is not None else None
    matrix, truncated = rows_to_matrix(rows_raw)
    if cols is None:
        cols = matrix[0] if matrix else []
        data_rows = matrix[1:]
    else:
        data_rows = matrix
    n_cols = len(cols) if cols else max((len(r) for r in data_rows), default=0)
    missing = sum(1 for r in data_rows for c in r
                  if str(c).strip().lower() in MISSING_TOKENS)
    cap = None
    for src in (node, d):
        if isinstance(src, dict) and isinstance(src.get("caption"), str) and src.get("caption").strip():
            cap = src.get("caption")
            break
    return {"table_id": tid, "found": True, "source_file": rel(source_file, root),
            "locator": locator, "caption": cap, "columns": cols, "rows": data_rows,
            "n_data_rows": len(data_rows), "n_columns": n_cols,
            "missing_cells": missing, "truncated": truncated}


def _own_id(node):
    for k in ID_KEYS:
        v = node.get(k)
        if isinstance(v, str) and v:
            return v
    return None


def walk_tables(node, path, ids, found, max_depth=14):
    """在材料 JSON 里找 {id: {rows/columns...}} 或 {..., paragraph_id|id: tid, rows/columns...}。"""
    if max_depth < 0:
        return
    if isinstance(node, dict):
        own = _own_id(node)
        if own in ids and has_table_shape(node):
            found.setdefault(own, (node, list(path)))
        for k, v in node.items():
            if k in ids and isinstance(v, dict) and has_table_shape(v):
                found.setdefault(k, (v, list(path) + [k]))
            else:
                walk_tables(v, list(path) + [k], ids, found, max_depth - 1)
    elif isinstance(node, list):
        for i, it in enumerate(node):
            walk_tables(it, list(path) + [i], ids, found, max_depth - 1)


def discover_tables(node, path, found, max_depth=14):
    """工单没给表 id 时的发现式扫描：带 id 且具表形状的对象都收。"""
    if max_depth < 0:
        return
    if isinstance(node, dict):
        if has_table_shape(node):
            own = _own_id(node)
            if own:
                found.setdefault(own, (node, list(path)))
        for k, v in node.items():
            if k in ROW_KEYS or k == "table":
                continue
            if isinstance(v, dict) and has_table_shape(v):
                found.setdefault(str(k), (v, list(path) + [k]))
            else:
                discover_tables(v, list(path) + [k], found, max_depth - 1)
    elif isinstance(node, list):
        for i, it in enumerate(node):
            discover_tables(it, list(path) + [i], found, max_depth - 1)


# ---------------------------------------------------------------- 段落索引
def collect_paragraphs(doc, source_file, root, out, path="", inherited=None, max_depth=14):
    if max_depth < 0 or len(out) >= 300:
        return
    if isinstance(doc, dict):
        pid = None
        for k in ("paragraph_id", "para_id", "id"):
            v = doc.get(k)
            if isinstance(v, str) and v:
                pid = v
                break
        effective = pid or inherited
        if effective:
            for k in TEXT_FIELDS:
                v = doc.get(k)
                if isinstance(v, str) and v.strip() and len(v.strip()) >= 4:
                    t = v.strip()
                    out.append({"paragraph_id": str(effective),
                                "source_file": rel(source_file, root),
                                "locator": "%s.%s" % (path or "$", k),
                                "chars": len(t),
                                "excerpt": t[:140] + ("…" if len(t) > 140 else "")})
                    break
            for k in CAPTION_FIELDS:
                v = doc.get(k)
                if isinstance(v, str) and v.strip() and len(v.strip()) >= 4:
                    t = v.strip()
                    out.append({"paragraph_id": "%s#%s" % (effective, k),
                                "source_file": rel(source_file, root),
                                "locator": "%s.%s" % (path or "$", k),
                                "chars": len(t),
                                "excerpt": t[:140] + ("…" if len(t) > 140 else "")})
        for k, v in doc.items():
            if k in ROW_KEYS:
                continue
            child = k if (isinstance(k, str) and re.search(r"\d", k)) else inherited
            collect_paragraphs(v, source_file, root, out,
                               "%s.%s" % (path or "$", k), child, max_depth - 1)
    elif isinstance(doc, list):
        for i, it in enumerate(doc):
            collect_paragraphs(it, source_file, root, out,
                               "%s[%d]" % (path or "$", i), inherited, max_depth - 1)


# ---------------------------------------------------------------- 材料扫描
def is_contract_json(fp, raw):
    base = os.path.basename(fp).lower()
    if base in SKIP_BASENAMES:
        return True
    if base.endswith((".demo.json", "-result.json", "_result.json")):
        return True
    if base.endswith(".json"):
        try:
            doc = json.loads(raw)
        except Exception:
            return False
        if isinstance(doc, dict):
            if "organizer_supplied_scope" in doc or "output_contract" in doc:
                return True
            if str(doc.get("_notice") or "").startswith("示意输出"):
                return True
            if "verification" in doc and "claims" in doc and "uncertainties" in doc:
                return True
    return False


def scan_materials(input_root, exclude_paths):
    files = []
    if not input_root or not os.path.isdir(input_root):
        return files
    excl = set()
    for p in exclude_paths:
        if p:
            try:
                excl.add(os.path.normcase(os.path.abspath(p)))
            except Exception:
                pass
    for root, dirs, names in os.walk(input_root):
        dirs[:] = sorted(d for d in dirs
                         if d not in ("__pycache__", ".git", "node_modules", ".svn"))
        for fn in sorted(names):
            if not fn.lower().endswith(TEXT_EXT) or fn.lower() in SKIP_BASENAMES:
                continue
            fp = os.path.join(root, fn)
            try:
                if os.path.normcase(os.path.abspath(fp)) in excl:
                    continue
            except Exception:
                pass
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
            except Exception:
                continue
            if is_contract_json(fp, raw):
                continue
            files.append((fp, raw))
    return files


def resolve_image(declared, input_root):
    cands = [declared,
             os.path.join(input_root, declared),
             os.path.join(input_root, "case", declared),
             os.path.join(input_root, "materials", declared)]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def resolve_image_loose(declared, input_root):
    """按 basename 在 input_root 下再找一次（材料目录层级不一致时）。"""
    base = os.path.basename(declared)
    if not input_root or not os.path.isdir(input_root):
        return None
    for root, dirs, names in os.walk(input_root):
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".git"))
        if base in names:
            return os.path.join(root, base)
    return None


def error_skeleton(case_id, reason):
    return {
        "case_id": case_id,
        "status": "input_error",
        "status_reason": "%s；人工接管位置：确认 /input/case.json 与材料文件存在且可读" % reason,
        "result": {"objects": [],
                   "object_inventory": {"images": 0, "tables": 0, "parsed": 0,
                                        "not_applicable": 0, "unreadable": 0, "unprocessed": 0}},
        "claims": [],
        "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [],
                          "human_review": [], "summary": reason},
        "changelog": [{"step": "prepare", "change": "输入不可读：%s" % reason}],
    }


def main():
    ap = _LenientParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/work", help="工作目录（写 workorder.json / tables.ref.json）")
    ap.add_argument("--result", default="/app/output/result.json")
    args = ap.parse_args()

    # ---------- 读 case.json
    case, case_err = None, None
    try:
        with open(args.case, "r", encoding="utf-8") as f:
            case = json.load(f)
        if not isinstance(case, dict):
            raise ValueError("case.json 顶层不是对象")
    except Exception as e:
        case_err = "%s: %s" % (type(e).__name__, e)
    if case is None:
        sk = error_skeleton(None, "case.json 读取失败（%s）" % case_err)
        write_json(args.result, sk)
        print("[prepare] verdict=input_error——case.json 读取失败（%s）；已落 input_error 骨架 → %s；退出码 0"
              % (case_err, args.result))
        return 0

    case_id = case.get("case_id") or case.get("id")
    scope = case.get("organizer_supplied_scope") or {}
    notes = []

    # ---------- 材料文件
    materials = scan_materials(args.input_root, [args.case, args.result])
    json_docs = []
    for fp, raw in materials:
        if fp.lower().endswith(".json"):
            try:
                json_docs.append((fp, raw, json.loads(raw)))
            except Exception:
                pass

    # ---------- 图片清单
    images = []
    seen_img = set()
    for it in scope.get("required_actual_image_files") or []:
        declared = it.get("file") if isinstance(it, dict) else str(it)
        if not declared:
            continue
        oid = os.path.splitext(os.path.basename(str(declared)))[0]
        if oid in seen_img:
            continue
        seen_img.add(oid)
        path = resolve_image(declared, args.input_root) or resolve_image_loose(declared, args.input_root)
        declared_sha = it.get("sha256") if isinstance(it, dict) else None
        actual_sha = sha256_file(path) if path else None
        sha_match = None
        if declared_sha and actual_sha:
            sha_match = (str(declared_sha).lower() == str(actual_sha).lower())
            if not sha_match:
                notes.append("图片 %s 的 sha256 与工单声明不一致（声明 %s… 实际 %s…）"
                             % (declared, str(declared_sha)[:12], actual_sha[:12]))
        images.append({"object_id": oid, "declared_path": str(declared),
                       "path": path, "exists": path is not None,
                       "sha256_declared": declared_sha, "sha256_actual": actual_sha,
                       "sha256_match": sha_match})
    if not images and args.input_root and os.path.isdir(args.input_root):
        for root, dirs, names in os.walk(args.input_root):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".git"))
            for fn in sorted(names):
                if not fn.lower().endswith(IMAGE_EXT):
                    continue
                fp = os.path.join(root, fn)
                oid = os.path.splitext(fn)[0]
                if oid in seen_img:
                    continue
                seen_img.add(oid)
                images.append({"object_id": oid, "declared_path": rel(fp, args.input_root),
                               "path": fp, "exists": True, "sha256_declared": None,
                               "sha256_actual": sha256_file(fp), "sha256_match": None})

    # ---------- 表格清单
    table_ids = [str(x) for x in (scope.get("required_literal_source_table_ids") or [])]
    hits = {}
    if table_ids:
        wanted = set(table_ids)
        for fp, _raw, doc in json_docs:
            local = {}
            walk_tables(doc, [], wanted, local)
            for tid, (node, path) in local.items():
                hits.setdefault(tid, (node, path, fp))
    else:
        for fp, _raw, doc in json_docs:
            local = {}
            discover_tables(doc, [], local)
            for tid, (node, path) in local.items():
                hits.setdefault(tid, (node, path, fp))
        table_ids = sorted(hits.keys())

    tables, missing_tables, ref = [], [], {}
    for tid in table_ids:
        entry = hits.get(tid)
        tb = None
        if entry:
            node, path, fp = entry
            loc = "$" + "".join(("[%d]" % p) if isinstance(p, int) else ("." + str(p)) for p in path)
            tb = build_table(tid, node, fp, args.input_root, loc)
        if tb is not None:
            tables.append({"table_id": tid, "found": True, "source_file": tb["source_file"],
                           "locator": tb["locator"], "n_columns": tb["n_columns"],
                           "n_data_rows": tb["n_data_rows"]})
            ref[tid] = tb
        else:
            missing_tables.append(tid)
            tables.append({"table_id": tid, "found": False, "source_file": None,
                           "locator": None, "n_columns": 0, "n_data_rows": 0})

    # ---------- 段落索引
    paragraphs = []
    for fp, raw, doc in json_docs:
        collect_paragraphs(doc, fp, args.input_root, paragraphs)
    for fp, raw in materials:
        if fp.lower().endswith(".json"):
            continue
        for i, ln in enumerate(raw.splitlines()):
            s = ln.strip()
            if 20 <= len(s) <= 400 and not s.startswith(("|", "#", "-", "*", "{")):
                paragraphs.append({"paragraph_id": "%s:line%d" % (rel(fp, args.input_root), i + 1),
                                   "source_file": rel(fp, args.input_root),
                                   "locator": "line %d" % (i + 1), "chars": len(s),
                                   "excerpt": s[:140] + ("…" if len(s) > 140 else "")})
    # 去重（同 paragraph_id 同 locator）
    dedup, seen_p = [], set()
    for p in paragraphs:
        key = (p["paragraph_id"], p["locator"])
        if key in seen_p:
            continue
        seen_p.add(key)
        dedup.append(p)
    paragraphs = dedup[:300]

    # ---------- 组装 result 骨架
    objects = []
    for im in images:
        objects.append({
            "object_id": im["object_id"], "kind": "image", "file": im["declared_path"],
            "image_class": "unknown", "status": "unprocessed",
            "qualitative": None, "visible_features": [], "labels": [],
            "figure_caption": None, "axes": [], "elements": {}, "readings": [],
            "gaps": [], "source_locator": im["declared_path"],
        })
    for tid in table_ids:
        tb = ref.get(tid)
        if tb is not None:
            objects.append({
                "object_id": tid, "kind": "table", "file": tb["source_file"],
                "image_class": None, "status": "parsed",
                "table": {"table_id": tid, "caption": tb["caption"],
                          "columns": tb["columns"], "rows": tb["rows"],
                          "n_data_rows": tb["n_data_rows"],
                          "missing_cells": tb["missing_cells"],
                          "source_file": tb["source_file"], "locator": tb["locator"],
                          "structure_notes": ""},
                "gaps": [],
                "source_locator": "%s %s" % (tb["source_file"], tb["locator"]),
            })
        else:
            objects.append({
                "object_id": tid, "kind": "table", "file": None,
                "image_class": None, "status": "unreadable", "table": None,
                "gaps": ["declared table id not found in provided material files"],
                "source_locator": tid,
            })

    counts = {"images": 0, "tables": 0, "parsed": 0, "not_applicable": 0,
              "unreadable": 0, "unprocessed": 0}
    for o in objects:
        if o["kind"] == "image":
            counts["images"] += 1
        else:
            counts["tables"] += 1
        if o["status"] in counts:
            counts[o["status"]] += 1

    unreported = []
    for tid in missing_tables:
        unreported.append({"item": "表 %s 未在材料文件中找到" % tid,
                           "where": "organizer_supplied_scope / material files",
                           "why": "工单声明为必做对象但材料中无此表；已标 unreadable，未构造"})
    for im in images:
        if not im["exists"]:
            unreported.append({"item": "图片 %s 文件未找到" % im["declared_path"],
                               "where": "organizer_supplied_scope / artifacts",
                               "why": "工单声明的图片路径在 input 目录下不存在"})

    reason = "骨架：图片对象 %d 个待看图解析；表格 %d 张已逐字写入（缺失 %d 张）" % (
        counts["images"], len(ref), len(missing_tables))
    if counts["images"] == 0 and not missing_tables:
        reason = "骨架：表格 %d 张已逐字写入；待补 claims 与 uncertainties" % counts["tables"]
    result = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": reason,
        "result": {"objects": objects, "object_inventory": counts},
        "claims": [],
        "uncertainties": {"unreported": unreported, "unverifiable": [], "conflicts": [],
                          "human_review": [], "summary": "骨架状态：见 status_reason"},
        "changelog": [{"step": "prepare",
                       "change": "读 case.json；图片 %d 个（缺失 %d）；表 %d/%d 已逐字写入 result.json"
                                 % (len(images), sum(1 for im in images if not im["exists"]),
                                    len(ref), len(table_ids))}],
    }

    # ---------- 写盘
    workorder = {
        "case_id": case_id,
        "input_root": args.input_root,
        "images": images,
        "tables": tables,
        "missing_tables": missing_tables,
        "paragraphs": paragraphs,
        "material_files": [rel(fp, args.input_root) for fp, _raw in materials],
        "notes": notes,
    }
    ok_wo = write_json(os.path.join(args.out, "workorder.json"), workorder)
    ok_ref = write_json(os.path.join(args.out, "tables.ref.json"), ref)
    ok_res = write_json(args.result, result)

    print("[prepare] case_id=%s images=%d tables=%d/%d → %s" % (
        case_id, len(images), len(ref), len(table_ids), args.result))
    for im in images:
        flag = "exists" if im["exists"] else "MISSING"
        print("  image object_id=%s file=%s [%s]" % (im["object_id"], im["declared_path"], flag))
    for tid in table_ids:
        if tid in ref:
            tb = ref[tid]
            print("  table %s parsed（%d 列 × %d 行，missing_cells=%d，逐字写入）"
                  % (tid, tb["n_columns"], tb["n_data_rows"], tb["missing_cells"]))
        else:
            print("  table %s NOT FOUND（已标 unreadable + gaps，未构造）" % tid)
    if missing_tables:
        print("  缺失表（已列入 uncertainties.unreported）: %s" % missing_tables)
    print("  paragraphs=%d → %s；tables.ref.json 已写：%s" % (len(paragraphs),
                                                              os.path.join(args.out, "workorder.json"), ok_ref))
    for n in notes:
        print("  note: %s" % n)
    if not ok_res:
        print("  WARN：result 骨架写盘失败（%s）——退出码仍为 0" % args.result)
    print("  下一步：打开图片，按 SKILL.md Step 1 填图片对象（photo/schematic→not_applicable+定性；"
          "plot→axes+readings），再写 claims/uncertainties，最后 check.py --finalize")
    return 0


if __name__ == "__main__":
    sys.exit(main())
