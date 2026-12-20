#!/usr/bin/env python3
"""material_extract.py — 材料逐字抽取与引文定位（确定性，纯标准库，只读）。

做三件事（只读材料，不改材料，不写 result.json）：
1. 逐字抽表：按 case.json 的 organizer_supplied_scope.required_literal_source_table_ids
   在材料中定位每个表对象，**原样**输出 columns / rows（不换算、不补零、不重排；
   空格/None 记 missing 并计数），给出表头逐字、行数、列数、缺失格数与来源定位；
2. 段落清单：列出材料里的段落实体（paragraph_id + 截断摘录 + 原文字数），
   供 claims 选 ≤40 字逐字引文（paragraph_id 直接抄这里的值）；
3. 引文回证：--quote / --quotes-file / --claims result.json 里的引文，
   空白归一化后在材料中逐字检索 → found / source_file / paragraph_id / offset。

关键纪律：
- **不把 case.json / workorder.json / result.json 自身当材料**（否则表 id 只是
  工单里列了一下就被判 found，是假阳性）；工单文件按真实路径 + 文件名双重排除。
- 退出码恒 0（参数用法错误、文件读不进都写 status 并把原因记进 notes）。
- 输出是"候选原值 + 来源定位"，不是最终答案；转录/改写仍由 Agent 按 SKILL 规则完成。

用法：
    python3 material_extract.py --case /input/case.json --input-root /input \\
        --out /app/work/material_extract.json [--quote "引文"]... [--claims /app/output/result.json]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True

TOOL = "chart2data/material_extract"
VERSION = "3.0"
TEXT_EXT = (".json", ".md", ".txt", ".csv", ".tsv", ".html", ".htm")
SKIP_BASENAMES = {"case.json", "workorder.json", "result.json", "metrics.json"}
ROW_KEYS = ("rows", "data", "values", "table")
COL_KEYS = ("columns", "header", "headers", "col_headers")
MISSING_TOKENS = {"", "missing", "na", "n/a", "none", "null", "-", "—"}


def norm(s) -> str:
    """空白归一化 + 小写，用于逐字子串匹配（与 schema_guard 同口径）。"""
    return re.sub(r"\s+", "", str(s or "")).lower()


class _LenientParser(argparse.ArgumentParser):
    """参数用法错误也返回 0：绝不因调用姿势问题中断交付（错误信息照实打印）。"""

    def error(self, message):
        sys.stderr.write("[%s] 参数用法错误：%s\n用法：%s\n退出码 0（交付不中断）\n"
                         % (self.prog, message, self.format_usage().strip()))
        raise SystemExit(0)


def rel(path: str, root: str) -> str:
    try:
        return os.path.relpath(path, root).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def write_json(path: str, obj) -> bool:
    if not path or path == "-":
        return False
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        sys.stderr.write("[material_extract] WARN 写盘失败（%s）\n" % e)
        return False


CONTRACT_NAME_RE = re.compile(
    r"(^|[_\-.])case\.json$|(^|[_\-.])result\.json$|^workorder.*\.json$|^metrics.*\.json$",
    re.I)


def looks_like_contract(fp: str, raw: str, case_norm: set) -> bool:
    """判断文件是否属于「契约/交付物自身」而非材料（防 found 假阳性 / 段落噪声）。

    规则：工单/结果/指标文件名；或在 raw 中看到 organizer_supplied_scope /
    output_contract / (verification 且 efficiency) 这类交付物结构键。
    """
    base = os.path.basename(fp).lower()
    if base in SKIP_BASENAMES or CONTRACT_NAME_RE.search(base) or base.endswith(".demo.json"):
        return True
    try:
        if os.path.normcase(os.path.abspath(fp)) in case_norm:
            return True
    except Exception:
        pass
    if base.endswith(".json"):
        try:
            doc = json.loads(raw)
        except Exception:
            return False
        if isinstance(doc, dict):
            if str(doc.get("_notice") or "").startswith("示意输出"):
                return True
            if "organizer_supplied_scope" in doc or "output_contract" in doc:
                return True
            if "verification" in doc and "efficiency" in doc:
                return True
            if "gain_evidence" in doc and ("verification" in doc or "efficiency" in doc):
                return True
        elif isinstance(doc, list) and doc and isinstance(doc[0], dict) \
                and "verification" in doc[0]:
            return True
    return False


def collect_material_files(input_root: str, exclude_paths):
    """列出 input_root 下的文本材料文件，排除工单/交付物自身。"""
    exclude = set()
    for p in exclude_paths:
        if not p:
            continue
        try:
            exclude.add(os.path.normcase(os.path.abspath(p)))
        except Exception:
            exclude.add(os.path.normcase(str(p)))
    files = []
    if not input_root or not os.path.isdir(input_root):
        return files
    for root, dirs, names in os.walk(input_root):
        dirs[:] = sorted(d for d in dirs
                         if d not in ("__pycache__", ".git", "node_modules", ".svn"))
        for fn in sorted(names):
            if not fn.lower().endswith(TEXT_EXT):
                continue
            if fn.lower() in SKIP_BASENAMES:
                continue
            fp = os.path.join(root, fn)
            try:
                if os.path.normcase(os.path.abspath(fp)) in exclude:
                    continue
            except Exception:
                pass
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    head = f.read(400000)
            except Exception:
                head = ""
            if looks_like_contract(fp, head, exclude):
                continue
            files.append(fp)
    return files


# ---------------------------------------------------------------- 表结构识别
def has_table_shape(d) -> bool:
    if not isinstance(d, dict):
        return False
    if any(isinstance(d.get(k), list) for k in ROW_KEYS):
        return True
    return any(isinstance(d.get(k), list) for k in COL_KEYS)


def rows_to_matrix(rows_raw, max_rows: int):
    """把 rows 数组规整为 list[list[str]]（逐字：数字只做 str()，不四舍五入）。"""
    out, truncated = [], False
    for r in rows_raw:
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


def cell_str(v) -> str:
    if v is None:
        return "missing"
    if isinstance(v, str):
        return v if v.strip() else "missing"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        # 逐字保留 JSON 里写下的十进制表示（不四舍五入、不改精度）
        return repr(v)
    return str(v)


def build_table(table_id, obj, source_file, root, locator, max_rows):
    cols = None
    for k in COL_KEYS:
        v = obj.get(k)
        if isinstance(v, list) and v:
            cols = [cell_str(c) for c in v]
            break
    rows_raw = None
    for k in ROW_KEYS:
        v = obj.get(k)
        if isinstance(v, list):
            rows_raw = v
            break
    if rows_raw is None and cols is None:
        return None
    matrix, truncated = rows_to_matrix(rows_raw or [], max_rows)
    if cols is None and matrix:
        cols = matrix[0]          # 材料首行即表头（不丢字）
        data_rows = matrix[1:]
    else:
        cols = cols or []
        data_rows = matrix
    n_cols = len(cols) if cols else (max((len(r) for r in data_rows), default=0))
    missing = sum(1 for r in data_rows for c in r
                  if str(c).strip().lower() in MISSING_TOKENS)
    notes = None
    for k in ("notes", "note", "footnote", "comment", "caption", "title"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            notes = v if notes is None else (notes + " | " + v)
    return {
        "table_id": table_id,
        "found": True,
        "match_kind": "structured",
        "source_file": rel(source_file, root),
        "locator": locator,
        "caption": obj.get("caption") if isinstance(obj.get("caption"), str) else None,
        "columns": cols,
        "rows": data_rows,
        "n_columns": n_cols,
        "n_data_rows": len(data_rows),
        "n_rows_total": len(data_rows) + (1 if cols else 0),
        "missing_cells": missing,
        "verbatim": True,
        "truncated": truncated,
        "notes": notes,
    }


def walk_json(node, path, ids, found, max_depth=12):
    """在材料 JSON 里找 {id: {rows/columns...}} 或 [{id:..., rows:...}] 形状的表对象。"""
    if max_depth < 0:
        return
    if isinstance(node, dict):
        own = node.get("id") or node.get("table_id") or node.get("object_id")
        if isinstance(own, str) and own in ids and has_table_shape(node):
            found.setdefault(own, (node, list(path)))
        for k, v in node.items():
            if k in ids and isinstance(v, dict) and has_table_shape(v):
                found.setdefault(k, (v, list(path) + [k]))
            else:
                walk_json(v, list(path) + [k], ids, found, max_depth - 1)
    elif isinstance(node, list):
        for i, it in enumerate(node):
            walk_json(it, list(path) + [i], ids, found, max_depth - 1)


def parse_md_tables(text: str, ids, source_file, root, max_rows: int):
    """markdown / txt 里的管道表：表 id 出现在表格前后 6 行内才认领。"""
    lines = text.splitlines()
    out = {}
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.count("|") >= 2 and i + 1 < len(lines) and re.match(
                r"^\s*\|?\s*:?-{2,}", lines[i + 1] or ""):
            block = []
            j = i
            while j < len(lines) and lines[j].count("|") >= 2:
                block.append(lines[j])
                j += 1
            ctx = "\n".join(lines[max(0, i - 6):i] + lines[j:min(len(lines), j + 3)])
            hit = next((tid for tid in ids if tid in ctx and tid not in out), None)
            if hit and block:
                def split_row(s):
                    s = s.strip()
                    if s.startswith("|"):
                        s = s[1:]
                    if s.endswith("|"):
                        s = s[:-1]
                    return [c.strip() or "missing" for c in s.split("|")]
                rows = [split_row(r) for r in block]
                cols = rows[0]
                data = [r for r in rows[1:] if not re.match(r"^\s*:?-{2,}", "|".join(r))]
                data = data[:max_rows]
                out[hit] = {
                    "table_id": hit, "found": True, "match_kind": "markdown_table",
                    "source_file": rel(source_file, root),
                    "locator": "%s:line %d" % (rel(source_file, root), i + 1),
                    "caption": None, "columns": cols, "rows": data,
                    "n_columns": len(cols), "n_data_rows": len(data),
                    "n_rows_total": len(data) + 1,
                    "missing_cells": sum(1 for r in data for c in r if c == "missing"),
                    "verbatim": True, "truncated": False, "notes": None,
                }
            i = j
        else:
            i += 1
    return out


# ---------------------------------------------------------------- 段落清单
TEXT_FIELDS = ("text", "paragraph", "content", "sentence", "body", "abstract",
               "caption", "notes", "note", "description", "summary", "quote")


def add_paragraph(store, pid, source_file, root, text, locator):
    if not isinstance(text, str):
        return
    t = text.strip()
    if len(t) < 4:
        return
    if len(store) >= 300:
        return
    store.append({
        "paragraph_id": pid,
        "source_file": rel(source_file, root),
        "locator": locator,
        "chars": len(t),
        "excerpt": t[:80] + ("…" if len(t) > 80 else ""),
    })


def collect_paragraphs_from_json(doc, source_file, root, store, path="", inherited=None):
    if isinstance(doc, dict):
        pid = (doc.get("paragraph_id") or doc.get("para_id") or doc.get("id")
               or inherited)
        texts = [doc.get(k) for k in ("text", "paragraph", "content", "sentence", "body")]
        texts = [t for t in texts if isinstance(t, str) and t.strip()]
        if texts and isinstance(pid, str):
            for k in ("text", "paragraph", "content", "sentence", "body"):
                if isinstance(doc.get(k), str) and doc.get(k).strip():
                    add_paragraph(store, str(pid), source_file, root, doc.get(k),
                                  "%s#%s" % (path or "$", k))
                    break
        if isinstance(pid, str):
            for k in ("caption", "notes", "note", "abstract"):
                if isinstance(doc.get(k), str) and doc.get(k).strip():
                    add_paragraph(store, "%s#%s" % (pid, k), source_file, root,
                                  doc.get(k), "%s.%s" % (path or "$", k))
        for k, v in doc.items():
            if k in ("rows", "data", "values", "table"):
                continue
            child = str(k) if isinstance(k, str) and not k.startswith("$") else inherited
            collect_paragraphs_from_json(v, source_file, root, store,
                                         "%s.%s" % (path, k) if path else "$." + str(k),
                                         child)
    elif isinstance(doc, list):
        for i, it in enumerate(doc):
            collect_paragraphs_from_json(it, source_file, root, store,
                                         "%s[%d]" % (path, i), inherited)


# ---------------------------------------------------------------- 引文检索
def build_corpus(files):
    """每份材料：原文 + 归一化串 + 段落级归一化（paragraph_id → 归一化文本）。"""
    corpus = []
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                raw = f.read()
        except Exception:
            continue
        paras = []
        if fp.lower().endswith(".json"):
            try:
                doc = json.loads(raw)
            except Exception:
                doc = None
            if doc is not None:
                tmp = []
                collect_paragraphs_from_json(doc, fp, os.path.dirname(fp), tmp)
                # 段落原文重新抓一遍（excerpt 截断了，检索用全文）
                paras = _json_paragraph_texts(doc)
        corpus.append({"file": fp, "raw": raw, "norm": norm(raw), "paras": paras})
    return corpus


def _json_paragraph_texts(doc, path="", out=None, inherited=None):
    if out is None:
        out = []
    if isinstance(doc, dict):
        pid = (doc.get("paragraph_id") or doc.get("para_id") or doc.get("id")
               or inherited)
        for k in ("text", "paragraph", "content", "sentence", "body"):
            v = doc.get(k)
            if isinstance(v, str) and v.strip() and isinstance(pid, str):
                out.append((str(pid), norm(v)))
                break
        if isinstance(pid, str):
            for k in ("caption", "notes", "note", "abstract"):
                v = doc.get(k)
                if isinstance(v, str) and v.strip():
                    out.append(("%s#%s" % (pid, k), norm(v)))
        for k, v in doc.items():
            if k in ("rows", "data", "values", "table"):
                continue
            child = str(k) if isinstance(k, str) and not k.startswith("$") else inherited
            _json_paragraph_texts(v, "%s.%s" % (path, k), out, child)
    elif isinstance(doc, list):
        for i, it in enumerate(doc):
            _json_paragraph_texts(it, "%s[%d]" % (path, i), out, inherited)
    return out


def check_quotes(quotes, corpus, root, tables=None):
    res = []
    for q in quotes:
        qn = norm(q.get("quote") if isinstance(q, dict) else q)
        item = {"quote": (q.get("quote") if isinstance(q, dict) else str(q)),
                "found": False, "source_file": None, "paragraph_id": None,
                "offset": None}
        if isinstance(q, dict):
            for k in ("claim_id", "claimed_paragraph_id"):
                if q.get(k) is not None:
                    item["claim_id" if k == "claim_id" else "claimed_paragraph_id"] = q.get(k)
        if not qn:
            item["note"] = "空引文"
            res.append(item)
            continue
        if len(qn) > 40:
            item["note"] = "引文超过 40 字（schema_guard 会判 FAIL）"
        for c in corpus:
            if qn in c["norm"]:
                item["found"] = True
                item["source_file"] = rel(c["file"], root)
                item["offset"] = c["norm"].find(qn)
                hit = [pid for pid, pn in c["paras"] if qn in pn]
                if len(hit) == 1:
                    item["paragraph_id"] = hit[0]
                elif len(hit) > 1:
                    item["paragraph_id"] = hit[0]
                    item["paragraph_candidates"] = hit[:6]
                break
        if item["found"] and not item.get("paragraph_id") and tables:
            for t in tables:
                if not t.get("found"):
                    continue
                cells = list(t.get("columns") or [])
                for r in t.get("rows") or []:
                    cells.extend(r)
                if any(qn in norm(c) for c in cells):
                    item["table_id"] = t.get("table_id")
                    break
        if not item["found"] and len(qn) >= 8:
            # 前缀定位提示：前 8 字能在哪里出现（帮助改正非逐字引文）
            pre = qn[:8]
            for c in corpus:
                k = c["norm"].find(pre)
                if k >= 0:
                    item["prefix_hint"] = {
                        "prefix": pre, "source_file": rel(c["file"], root), "offset": k,
                        "context": c["norm"][max(0, k - 10):k + len(qn) + 10]}
                    break
        res.append(item)
    return res


def main() -> int:
    ap = _LenientParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/work/material_extract.json")
    ap.add_argument("--quote", action="append", default=[], help="待回证引文（可重复）")
    ap.add_argument("--quotes-file", default=None, help="每行一条引文的文本文件")
    ap.add_argument("--claims", default=None, help="result.json：核对其中 claims[].evidence[].quote")
    ap.add_argument("--max-rows", type=int, default=500)
    args = ap.parse_args()

    report = {
        "tool": TOOL, "version": VERSION,
        "case_id": None, "status": "ok",
        "required_table_ids": [], "tables": [], "missing_tables": [],
        "counts": {"tables_requested": 0, "tables_found": 0, "tables_missing": 0,
                   "rows_extracted": 0, "cells_extracted": 0, "missing_cells": 0,
                   "paragraphs_indexed": 0, "quotes_checked": 0, "quotes_found": 0},
        "paragraphs": [], "quote_checks": [], "material_files": [], "notes": [],
    }
    try:
        case, case_err = None, None
        try:
            with open(args.case, "r", encoding="utf-8") as f:
                case = json.load(f)
            if not isinstance(case, dict):
                raise ValueError("case.json 顶层不是对象")
        except Exception as e:
            case_err = "%s: %s" % (type(e).__name__, e)
            report["notes"].append("case.json 读取失败（%s）；按材料全量扫描模式运行" % case_err)

        scope = (case or {}).get("organizer_supplied_scope") or {}
        ids = [str(x) for x in (scope.get("required_literal_source_table_ids") or [])]
        report["case_id"] = (case or {}).get("case_id")
        report["required_table_ids"] = ids

        files = collect_material_files(args.input_root, [args.case])
        report["material_files"] = [rel(f, args.input_root) for f in files]
        table_files = [f for f in files if f.lower().endswith((".json", ".md", ".txt"))]

        wanted = set(ids)
        found = {}      # tid -> ("raw", obj, path, fp) 或 ("table", tb_dict, fp)
        for fp in table_files:
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
            except Exception:
                continue
            if fp.lower().endswith(".json"):
                try:
                    doc = json.loads(raw)
                except Exception:
                    continue
                if wanted:
                    hits = {}
                    walk_json(doc, [], wanted, hits)
                    for tid, (obj, path) in hits.items():
                        found.setdefault(tid, ("raw", obj, path, fp))
                else:
                    # 无工单 id：发现式扫描（记录所有带 id 的表）
                    disc = {}
                    _discover_tables(doc, [], disc)
                    for tid, (obj, path) in disc.items():
                        found.setdefault(tid, ("raw", obj, path, fp))
            elif wanted:
                for tid, tb in parse_md_tables(raw, wanted, fp, args.input_root,
                                               args.max_rows).items():
                    found.setdefault(tid, ("table", tb, None, fp))

        tables = []
        for tid in (ids or sorted(found.keys())):
            entry = found.get(tid)
            tb = None
            if entry and entry[0] == "raw":
                _kind, obj, path, fp = entry
                tb = build_table(tid, obj, fp, args.input_root,
                                 "$." + ".".join(str(p) for p in path) if path else "$",
                                 args.max_rows)
            elif entry:
                tb = entry[1]
            if tb is not None:
                tables.append(tb)
            else:
                tables.append({"table_id": tid, "found": False, "match_kind": None,
                               "source_file": None, "locator": None, "caption": None,
                               "columns": [], "rows": [], "n_columns": 0,
                               "n_data_rows": 0, "n_rows_total": 0,
                               "missing_cells": 0, "verbatim": False, "truncated": False,
                               "notes": None})
        report["tables"] = tables
        c = report["counts"]
        c["tables_requested"] = len(ids) if ids else len(tables)
        c["tables_found"] = sum(1 for t in tables if t["found"])
        c["tables_missing"] = sum(1 for t in tables if not t["found"])
        c["rows_extracted"] = sum(t["n_data_rows"] for t in tables if t["found"])
        c["cells_extracted"] = sum(t["n_data_rows"] * t["n_columns"] for t in tables if t["found"])
        c["missing_cells"] = sum(t["missing_cells"] for t in tables if t["found"])
        report["missing_tables"] = [t["table_id"] for t in tables if not t["found"]]

        # 段落清单（从 json 材料的结构化段落里抽；md/txt 用非空行兜底）
        paras_store = []
        for fp in files:
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
            except Exception:
                continue
            if fp.lower().endswith(".json"):
                try:
                    doc = json.loads(raw)
                except Exception:
                    continue
                collect_paragraphs_from_json(doc, fp, args.input_root, paras_store)
            else:
                for i, ln in enumerate(raw.splitlines()):
                    s = ln.strip()
                    if 20 <= len(s) <= 400 and not s.startswith(("|", "#", "-", "*", "{")):
                        add_paragraph(paras_store, "%s:line%d" % (rel(fp, args.input_root), i + 1),
                                      fp, args.input_root, s, "line %d" % (i + 1))
        report["paragraphs"] = paras_store[:300]
        c["paragraphs_indexed"] = len(report["paragraphs"])

        # 引文回证
        quotes = []
        for q in args.quote:
            quotes.append(q)
        if args.quotes_file and os.path.exists(args.quotes_file):
            try:
                with open(args.quotes_file, "r", encoding="utf-8", errors="replace") as f:
                    quotes.extend(ln.strip() for ln in f if ln.strip())
            except Exception as e:
                report["notes"].append("quotes-file 读取失败：%s" % e)
        if args.claims and os.path.exists(args.claims):
            try:
                with open(args.claims, "r", encoding="utf-8") as f:
                    cl = json.load(f)
                seen = set()
                for clm in (cl.get("claims") or []):
                    if not isinstance(clm, dict):
                        continue
                    for ev in (clm.get("evidence") or []):
                        q = ev.get("quote") if isinstance(ev, dict) else ev
                        pid = ev.get("paragraph_id") if isinstance(ev, dict) else None
                        key = (clm.get("claim_id"), norm(q))
                        if key in seen:
                            continue
                        seen.add(key)
                        quotes.append({"quote": q, "claim_id": clm.get("claim_id"),
                                       "claimed_paragraph_id": pid})
            except Exception as e:
                report["notes"].append("claims 读取失败：%s" % e)
        if quotes:
            corpus = build_corpus(files)
            report["quote_checks"] = check_quotes(quotes, corpus, args.input_root,
                                                  report["tables"])
            c["quotes_checked"] = len(report["quote_checks"])
            c["quotes_found"] = sum(1 for q in report["quote_checks"] if q["found"])
            bad = [q for q in report["quote_checks"]
                   if q.get("claimed_paragraph_id") and q.get("paragraph_id")
                   and not (str(q["paragraph_id"]).startswith(str(q["claimed_paragraph_id"]))
                            or str(q["claimed_paragraph_id"]).startswith(str(q["paragraph_id"])))]
            if bad:
                report["notes"].append(
                    "有 %d 条引文与 claimed_paragraph_id 不一致（以材料实际位置为准）" % len(bad))

        if report["missing_tables"]:
            report["status"] = "partial"
            report["notes"].append(
                "以下工单表 id 未在材料文件中找到：%s（列为缺口，不得构造）"
                % report["missing_tables"])
        if case_err and not files:
            report["status"] = "input_error"
    except Exception as e:
        report["status"] = "input_error"
        report["notes"].append("未预期异常（%s: %s）——已捕获，退出码 0" % (type(e).__name__, e))

    ok = write_json(args.out, report)
    c = report.get("counts") or {}
    print("[material_extract] status=%s tables %s/%s（rows=%s cells=%s missing_cells=%s）"
          " paragraphs=%s quotes %s/%s → %s" % (
              report.get("status"), c.get("tables_found"), c.get("tables_requested"),
              c.get("rows_extracted"), c.get("cells_extracted"), c.get("missing_cells"),
              c.get("paragraphs_indexed"), c.get("quotes_found"), c.get("quotes_checked"),
              args.out if ok else "(未写盘)"))
    if report.get("missing_tables"):
        print("  缺口表: %s" % report["missing_tables"])
    for n in report.get("notes") or []:
        print("  note: %s" % n)
    return 0


def _discover_tables(node, path, found, max_depth=12):
    """无工单 id 时发现式扫描：带 id 且具表形状的对象都收。"""
    if max_depth < 0:
        return
    if isinstance(node, dict):
        own = node.get("id") or node.get("table_id") or node.get("object_id")
        if isinstance(own, str) and has_table_shape(node):
            found.setdefault(own, (node, list(path)))
        for k, v in node.items():
            if has_table_shape(v) and (isinstance(v, dict)):
                found.setdefault(str(k), (v, list(path) + [k]))
            else:
                _discover_tables(v, list(path) + [k], found, max_depth - 1)
    elif isinstance(node, list):
        for i, it in enumerate(node):
            _discover_tables(it, list(path) + [i], found, max_depth - 1)


if __name__ == "__main__":
    sys.exit(main())
