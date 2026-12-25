#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""intake.py — Step 0：读 /input/case.json，落 /app/output/result.json 骨架，
盘点 /input 实际文件（sha256/大小/编码修复记录），解析数据表
（CSV/TSV/TXT 分隔文本、XLSX 工作表、SQLite 数据库表、case.json 内联 JSON 表），
把原始表原样写入 /app/output/raw_snapshot.json 作为原始快照；SQLite 同时导出
schema/声明类型/只读查询到 /app/output/db_schema.json 与 /app/output/queries.sql。
退出码恒 0；读不到/解析失败如实登记。

键归属：case_id、status(仅首次)、result.inputs、sources（顶层）。
用法：
  python3 intake.py --case /input/case.json --input-root /input \
      --out /app/output/result.json --work-dir /app/work --out-dir /app/output \
      [--extra-table /app/work/manual/x.csv]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

TABLE_EXT = {".csv", ".tsv", ".tab", ".dat", ".psv", ".txt"}
TEXT_EXT = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".ini", ".cfg", ".log", ".dat"}
SKIP_DIRS = {"__pycache__", ".git", ".ipynb_checkpoints", "node_modules"}
MAX_TEXT = 16000
MAX_TABLE_TEXT = 5000000
MAX_ROWS = 20000

MOJI_PAT = re.compile(r"(?:Ã[\u0080-\u00bf]|Â[\u0080-\u00bf]|â€|ï¿½|锟斤拷|ã‚|ãƒ|â€™|â€œ|å[\u0080-\u00bf]{2}|æ[\u0080-\u00bf]{2})")
NUM_CELL = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
THOUSANDS = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
MINUS = {"\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2011": "-", "\ufe63": "-", "\uff0d": "-"}
SPACES = {"\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u3000": " ", "\t": "\t"}
ZW = {"\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": ""}


def moji_score(s):
    return len(MOJI_PAT.findall(s or ""))


def decode_bytes(raw):
    """返回 (text, encoding_used, faults[])。支持 BOM/UTF-16/GB18030/CP1252 与常见乱码修复。"""
    faults = []
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16"), "utf-16", ["utf16_bom"]
        except Exception:
            pass
    t, enc = None, None
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            t = raw.decode("utf-8-sig")
            enc = "utf-8"
            faults.append("utf8_bom_stripped")
        except Exception:
            t, enc = None, None
    if t is None:
        try:
            t, enc = raw.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            for cand in ("gb18030", "big5", "cp1252", "latin-1"):
                try:
                    t, enc = raw.decode(cand), cand
                    faults.append("non_utf8_decoded_as_" + cand)
                    break
                except Exception:
                    continue
    if t is None:
        t, enc = raw.decode("latin-1", errors="replace"), "latin-1"
        faults.append("decode_replace_chars")
    if enc == "utf-8" and moji_score(t) > 0:
        for src in ("latin-1", "cp1252"):
            try:
                cand = t.encode(src).decode("utf-8")
            except Exception:
                continue
            if moji_score(cand) < moji_score(t):
                faults.append("mojibake_repaired_%s_to_utf8" % src)
                t, enc = cand, enc + "+repaired"
                break
    if "\x00" in t:
        t = t.replace("\x00", "")
        faults.append("nul_bytes_removed")
    if "\r\n" in t:
        faults.append("crlf_to_lf")
        t = t.replace("\r\n", "\n")
    if "\r" in t:
        t = t.replace("\r", "\n")
        faults.append("cr_to_lf")
    return t, enc, faults


def split_lines(text):
    return [ln for ln in text.split("\n")]


def sniff_delimiter(text):
    """在前 40 行里找最一致的分隔符；返回 (delim, modal_cols, consistency, rows)。"""
    lines = [ln for ln in split_lines(text)[:40] if ln.strip()]
    if not lines:
        return None
    best = None
    for delim in (",", "\t", ";", "|"):
        try:
            rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
        except Exception:
            continue
        counts = [len(r) for r in rows if any(c.strip() for c in r)]
        if not counts:
            continue
        mode, freq = Counter(counts).most_common(1)[0]
        if mode < 2:
            continue
        score = (round(freq / max(1, len(counts)), 3), mode, freq)
        if best is None or score > best[0]:
            best = (score, delim, mode, freq)
    if best is None:
        return None
    return best[1], best[2], best[0][0], best[0][2]


def clean_header_cell(s, idx):
    s = (s or "").strip()
    s = "".join(ZW.get(ch, ch) for ch in s)
    s = s.replace("\u00a0", " ").strip()
    return s if s else "col_%d" % (idx + 1)


def looks_like_header(row):
    cells = [c.strip() for c in row if c is not None and str(c).strip() != ""]
    if not cells:
        return False
    numeric = 0
    for c in cells:
        t = c.replace("\u2212", "-").strip()
        if NUM_CELL.match(t) or THOUSANDS.match(t):
            numeric += 1
    return (numeric / float(len(cells))) < 0.5


def unique_columns(cols):
    seen = {}
    out = []
    for i, c in enumerate(cols):
        name = clean_header_cell(c, i)
        if name in seen:
            seen[name] += 1
            name2 = "%s_%d" % (name, seen[name])
            while name2 in seen:
                seen[name] += 1
                name2 = "%s_%d" % (name, seen[name])
            seen[name2] = 1
            out.append(name2)
        else:
            seen[name] = 1
            out.append(name)
    return out


def build_table(table_id, rows, source_meta, parse_warnings=None):
    """rows: list[list[str]] 原始行（可能 ragged / 含空行 / 可能含表头）。"""
    warn = list(parse_warnings or [])
    nonblank = [r for r in rows if any((c or "").strip() for c in r)]
    blank_dropped = len(rows) - len(nonblank)
    if blank_dropped:
        warn.append("blank_rows_dropped_at_parse:%d" % blank_dropped)
    if not nonblank:
        return None
    # 统一列数（取众数，不够补空、超出扩列）
    counts = [len(r) for r in nonblank]
    n_cols = Counter(counts).most_common(1)[0][0]
    max_cols = max(counts)
    if max_cols > n_cols:
        warn.append("ragged_rows:modal=%d,max=%d" % (n_cols, max_cols))
        n_cols = max_cols
    elif any(c != n_cols for c in counts):
        warn.append("ragged_rows:modal=%d,min=%d" % (n_cols, min(counts)))
    grid = []
    for r in nonblank:
        r = list(r) + [""] * (n_cols - len(r))
        grid.append([("" if c is None else str(c)) for c in r[:n_cols]])
    if looks_like_header(grid[0]):
        header_raw = grid[0]
        data = grid[1:]
        header_row = int(source_meta.get("header_row", 0))
    else:
        header_raw = ["col_%d" % (i + 1) for i in range(n_cols)]
        data = grid
        header_row = None
    columns = unique_columns(header_raw)
    if len(data) > MAX_ROWS:
        warn.append("rows_truncated_at_%d:orig=%d" % (MAX_ROWS, len(data)))
        data = data[:MAX_ROWS]
    if not data:
        warn.append("no_data_rows_after_header")
    tbl = {
        "table_id": table_id,
        "source": dict(source_meta, header_row=header_row),
        "columns": columns,
        "columns_raw": [str(c) for c in header_raw],
        "rows": data,
        "n_rows": len(data),
        "n_cols": n_cols,
        "parse_warnings": warn,
    }
    return tbl


def read_xlsx(path):
    """纯标准库读 xlsx：返回 [(sheet_name, rows)]。失败返回 []。"""
    out = []
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return out
    with z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            try:
                root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in root:
                    txt = "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t"))
                    shared.append(txt)
            except Exception:
                shared = []
        targets = []
        try:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = {}
            if "xl/_rels/workbook.xml.rels" in names:
                rr = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
                for rel in rr:
                    rels[rel.attrib.get("Id")] = rel.attrib.get("Target", "")
            for sh in wb.iter():
                if not sh.tag.endswith("}sheet"):
                    continue
                nm = sh.attrib.get("name", "sheet")
                rid = None
                for k, v in sh.attrib.items():
                    if k.endswith("}id") or k == "r:id":
                        rid = v
                tgt = rels.get(rid, "")
                if tgt:
                    tgt = tgt.lstrip("/")
                    if not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    targets.append((nm, tgt))
        except Exception:
            pass
        if not targets:
            for n in sorted(x for x in names if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
                targets.append((os.path.basename(n), n))
        for nm, tgt in targets:
            if tgt not in names:
                continue
            try:
                root = ET.fromstring(z.read(tgt))
            except Exception:
                continue
            grid = {}
            max_r, max_c = 0, 0
            for c in root.iter():
                if not c.tag.endswith("}c"):
                    continue
                ref = c.attrib.get("r", "")
                m = re.match(r"([A-Z]+)(\d+)", ref)
                if not m:
                    continue
                col = 0
                for ch in m.group(1):
                    col = col * 26 + (ord(ch) - 64)
                row = int(m.group(2))
                t = c.attrib.get("t", "")
                val = ""
                if t == "s":
                    v = None
                    for ch in c:
                        if ch.tag.endswith("}v"):
                            v = ch.text
                    if v is not None:
                        try:
                            val = shared[int(v)]
                        except Exception:
                            val = ""
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter() if x.tag.endswith("}t"))
                else:
                    for ch in c:
                        if ch.tag.endswith("}v"):
                            val = ch.text or ""
                grid[(row, col)] = val
                max_r = max(max_r, row)
                max_c = max(max_c, col)
            rows = [[grid.get((r, cc), "") for cc in range(1, max_c + 1)] for r in range(1, max_r + 1)]
            out.append((nm, rows))
    return out


SQLITE_EXT = {".db", ".sqlite", ".sqlite3", ".sqlite-db"}
SQL_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|vacuum|pragma\s+writable_schema)\b", re.I)


def sqlite_uri(path):
    """Windows/Unix 通用的只读 SQLite URI（正斜杠，转义 ?/#/%）。"""
    ap = os.path.abspath(path).replace("\\", "/")
    ap = ap.replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    return "file:%s?mode=ro" % ap


def read_sqlite(path, max_rows=MAX_ROWS):
    """只读打开 SQLite（URI mode=ro），返回 (tables, schema_info, notes)。
    tables: [{name, columns, declared_types, rows, sql}]；读不到返回 ([], {}, notes)。"""
    notes = []
    out, schema = [], {}
    try:
        con = sqlite3.connect(sqlite_uri(path), uri=True, timeout=3)
    except Exception as exc:
        return [], {}, ["sqlite_open_failed:%s" % type(exc).__name__]
    try:
        cur = con.cursor()
        try:
            master = cur.execute("SELECT type,name,sql FROM sqlite_master WHERE type IN ('table','view') ORDER BY name").fetchall()
        except Exception as exc:
            return [], {}, ["sqlite_master_failed:%s" % type(exc).__name__]
        for typ, name, ddl in master:
            if not name or name.startswith("sqlite_"):
                continue
            try:
                cur.execute('SELECT * FROM "%s" LIMIT 0' % name.replace('"', '""'))
                cols = [d[0] for d in (cur.description or [])]
                declared = []
                try:
                    for row in cur.execute('PRAGMA table_info("%s")' % name.replace('"', '""')).fetchall():
                        declared.append({"name": row[1], "declared_type": row[2], "notnull": bool(row[3]), "pk": bool(row[5])})
                except Exception:
                    pass
                try:
                    cur.execute('SELECT * FROM "%s" LIMIT %d' % (name.replace('"', '""'), max_rows + 1))
                    raw = cur.fetchall()
                except Exception as exc:
                    notes.append("sqlite_read_failed:%s:%s" % (name, type(exc).__name__))
                    continue
                truncated = len(raw) > max_rows
                if truncated:
                    raw = raw[:max_rows]
                    notes.append("sqlite_rows_truncated_at_%d:%s" % (max_rows, name))
                rows = [["" if v is None else str(v) for v in r] for r in raw]
                out.append({"name": name, "type": typ, "columns": cols, "declared": declared,
                            "rows": rows, "sql": ddl or "", "truncated": truncated})
                schema[name] = {"type": typ, "columns": cols, "declared": declared, "ddl": ddl, "n_rows": len(rows)}
            except Exception as exc:
                notes.append("sqlite_table_failed:%s:%s" % (name, type(exc).__name__))
    finally:
        try:
            con.close()
        except Exception:
            pass
    return out, schema, notes


def run_sqlite_query(path, sql, max_rows=MAX_ROWS):
    """只读执行单条 SELECT/WITH 查询；禁止写操作。返回 {ok, columns, rows, error}。"""
    q = (sql or "").strip().rstrip(";").strip()
    if not q or not re.match(r"^(select|with)\b", q, re.I) or SQL_FORBIDDEN.search(q):
        return {"ok": False, "columns": [], "rows": [], "error": "query_rejected_not_readonly_select"}
    try:
        con = sqlite3.connect(sqlite_uri(path), uri=True, timeout=3)
    except Exception as exc:
        return {"ok": False, "columns": [], "rows": [], "error": "open_failed:%s" % type(exc).__name__}
    try:
        cur = con.cursor()
        cur.execute(q)
        cols = [d[0] for d in (cur.description or [])]
        raw = cur.fetchmany(max_rows + 1)
        trunc = len(raw) > max_rows
        raw = raw[:max_rows]
        return {"ok": True, "columns": cols, "rows": [["" if v is None else str(v) for v in r] for r in raw],
                "truncated": trunc, "error": None}
    except Exception as exc:
        return {"ok": False, "columns": [], "rows": [], "error": "%s: %s" % (type(exc).__name__, exc)}
    finally:
        try:
            con.close()
        except Exception:
            pass



INLINE_SKIP_KEYS = {
    "analysis_request", "analysis_plan", "requests", "questions", "tasks", "hypotheses",
    "analyses", "research_questions", "spec", "analysis_spec", "output_contract",
    "data_dictionary", "dictionary", "variables", "columns", "codebook", "fields",
    "missing_codes", "key_columns", "primary_key", "notes", "caveats",
}


def inline_tables(obj, path="$", depth=0, out=None):
    """从 case.json 里找内联表：list[dict]（≥2 行同键）或 dict[str, list]（等长 ≥2 列）。"""
    if out is None:
        out = []
    if depth > 8:
        return out
    if isinstance(obj, list) and len(obj) >= 2 and all(isinstance(x, dict) for x in obj[:10]):
        keys = []
        for x in obj[:10]:
            for k in x.keys():
                if k not in keys:
                    keys.append(k)
        if keys and all(all(k in x or len(x) >= 2 for k in []) for x in obj):
            common = [k for k in keys if sum(1 for x in obj if k in x) >= max(2, int(len(obj) * 0.9))]
            if len(common) >= 2:
                rows = [[str(obj_i.get(k, "")) for k in common] for obj_i in obj]
                out.append({"path": path, "columns": [str(k) for k in common], "rows": rows})
                return out
    if isinstance(obj, dict):
        if obj:
            list_keys = [k for k, v in obj.items() if isinstance(v, list) and len(v) >= 2]
            if len(list_keys) >= 2:
                lens = [len(obj[k]) for k in list_keys]
                if len(set(lens)) == 1 and all(not isinstance(x, (dict, list)) for k in list_keys for x in obj[k][:10]):
                    rows = [[str(obj[k][i]) for k in list_keys] for i in range(lens[0])]
                    out.append({"path": path, "columns": [str(k) for k in list_keys], "rows": rows})
                    return out
        for k, v in obj.items():
            if str(k).lower() in INLINE_SKIP_KEYS:
                continue
            inline_tables(v, "%s.%s" % (path, k), depth + 1, out)
    elif isinstance(obj, list) and depth < 6:
        for i, v in enumerate(obj[:60]):
            if isinstance(v, (dict, list)):
                inline_tables(v, "%s[%d]" % (path, i), depth + 1, out)
    return out


def scan_files(input_root, case_path):
    """返回 (files, texts)。"""
    files, texts = [], []
    root = os.path.abspath(input_root)
    if not os.path.isdir(root):
        return files, texts
    for cur, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in sorted(names):
            ap = os.path.join(cur, fn)
            if os.path.islink(ap) or not os.path.isfile(ap):
                continue
            rel = os.path.relpath(ap, root).replace("\\", "/")
            ext = os.path.splitext(fn)[1].lower()
            rec = {"path": rel, "size": os.path.getsize(ap), "suffix": ext,
                   "sha256": C.sha256_file(ap), "role": "other", "encoding": None,
                   "faults": [], "readable": True, "note": ""}
            if os.path.abspath(ap) == os.path.abspath(case_path):
                rec["role"] = "case"
            if rec["size"] > 30 * 1024 * 1024:
                rec["readable"] = False
                rec["note"] = "file_too_large(>30MB)_skipped"
                files.append(rec)
                continue
            if ext in SQLITE_EXT:
                rec["role"] = "sqlite"
                rec["encoding"] = "sqlite3"
                files.append(rec)
                continue
            if ext in TEXT_EXT or ext in TABLE_EXT or ext in (".xlsx", ".xls"):
                if ext == ".xls":
                    rec["readable"] = False
                    rec["note"] = "legacy_xls_binary_not_parsed:convert_to_xlsx_or_csv"
                    files.append(rec)
                    continue
                if ext == ".xlsx":
                    rec["role"] = "xlsx"
                    files.append(rec)
                    continue
                try:
                    raw = open(ap, "rb").read()
                except Exception:
                    rec["readable"] = False
                    rec["note"] = "unreadable_permission_or_io"
                    files.append(rec)
                    continue
                text, enc, faults = decode_bytes(raw)
                rec["encoding"] = enc
                rec["faults"] = faults
                rec["role"] = "text"
                lim = MAX_TABLE_TEXT if ext in TABLE_EXT else MAX_TEXT
                trunc = len(text) > lim
                if trunc:
                    faults.append("text_truncated_at_%d_chars(orig=%d)" % (lim, len(text)))
                texts.append({"path": rel, "text": text[:lim], "truncated": trunc})
            elif ext in (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".docx", ".pptx", ".zip", ".gz"):
                rec["readable"] = False
                rec["role"] = "binary"
                rec["note"] = "binary_not_parsed_by_stdlib_skill"
            else:
                rec["role"] = "other"
            files.append(rec)
    return files, texts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--extra-table", action="append", default=[])
    a = ap.parse_args()
    os.makedirs(a.work_dir, exist_ok=True)
    os.makedirs(a.out_dir, exist_ok=True)

    case = C.read_json(a.case, None)
    case_ok = isinstance(case, dict)
    cid = C.case_id_of(case if case_ok else {}, os.path.basename(os.path.abspath(a.input_root)) or "unknown-case")
    fields = C.contract_fields(case if case_ok else {})

    res = C.ensure_skeleton(C.load_result(a.out), cid, fields)
    if not case_ok:
        res["status"] = "failed"
        res["uncertainties"].append({
            "id": "U-intake-main", "topic": "case.json 不可读或非 JSON 对象",
            "detail": "路径 %s 读取失败；无法获得 case_id/output_contract/输入声明" % a.case,
            "action": "人工确认 case.json 是否存在且为合法 JSON 后重跑 intake", "where": a.case})

    files, texts = scan_files(a.input_root, a.case)
    tables = []
    tid = 0
    parse_notes = []
    for rec in files:
        if rec["role"] != "text":
            continue
        ext = rec["suffix"]
        if ext not in TABLE_EXT:
            continue
        if rec["note"]:
            continue
        # 找 texts 里的文本
        text = None
        for t in texts:
            if t["path"] == rec["path"]:
                text = t["text"]
                break
        if text is None:
            continue
        sn = sniff_delimiter(text)
        if not sn or sn[3] < 2:  # 一致行数太少，不当表
            if ext != ".txt":
                parse_notes.append("%s: 未找到稳定分隔符，按文本处理" % rec["path"])
            continue
        delim, modal_cols, consistency, freq = sn
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        tid += 1
        src_meta = {"path": rec["path"], "sha256": rec["sha256"], "sheet": None,
                    "delimiter": delim, "encoding": rec["encoding"], "header_row": 0}
        tbl = build_table("t%02d" % tid, rows, src_meta,
                          ["delimiter_consistency=%.2f,modal_cols=%d,sample_rows=%d" % (consistency, modal_cols, freq)]
                          + list(rec["faults"]))
        if tbl is not None and tbl["n_cols"] >= 1:
            tables.append(tbl)
            rec["role"] = "table"
        else:
            tid -= 1
            parse_notes.append("%s: 解析后无数据行，按文本处理" % rec["path"])

    # SQLite 数据库（只读）
    sqlite_schema = {}
    queries = []
    for rec in files:
        if rec["role"] != "sqlite":
            continue
        ap = os.path.join(a.input_root, rec["path"])
        sq_tables, sq_schema, sq_notes = read_sqlite(ap)
        parse_notes.extend(["%s: %s" % (rec["path"], n) for n in sq_notes])
        if not sq_tables:
            rec["note"] = "sqlite_unreadable_or_empty:" + ";".join(sq_notes)[:200]
            continue
        rec["role"] = "table"
        rec["note"] = "sqlite tables:%s" % ",".join(t["name"] for t in sq_tables)
        sqlite_schema[rec["path"]] = sq_schema
        for t in sq_tables:
            if not t["columns"]:
                continue
            tid += 1
            rows = [t["columns"]] + t["rows"]
            src_meta = {"path": rec["path"], "sha256": rec["sha256"], "sheet": t["name"],
                        "delimiter": None, "encoding": "sqlite3", "header_row": 0,
                        "sqlite_table": t["name"], "sqlite_type": t["type"],
                        "declared_types": t["declared"], "ddl": t["sql"]}
            tb = build_table("t%02d" % tid, rows, src_meta,
                             ["sqlite_table:%s" % t["name"], "sqlite_ddl_kept_in_source_meta"])
            if tb is not None:
                tb["declared_types"] = t["declared"]
                tables.append(tb)
                queries.append("-- auto: full snapshot of sqlite table %s\nSELECT * FROM \"%s\";\n" % (t["name"], t["name"]))
            else:
                tid -= 1

    # xlsx
    for rec in files:
        if rec["role"] != "xlsx":
            continue
        ap = os.path.join(a.input_root, rec["path"])
        sheets = read_xlsx(ap)
        if not sheets:
            rec["note"] = "xlsx_unreadable_or_no_sheets"
            continue
        rec["role"] = "table"
        rec["note"] = "sheets:%d" % len(sheets)
        for sname, rows in sheets:
            if not rows:
                continue
            tid += 1
            src_meta = {"path": rec["path"], "sha256": rec["sha256"], "sheet": sname,
                        "delimiter": None, "encoding": "xlsx", "header_row": 0}
            tbl = build_table("t%02d" % tid, rows, src_meta)
            if tbl is not None:
                tables.append(tbl)
            else:
                tid -= 1

    # case.json 内联表
    if case_ok:
        inl = inline_tables(case)
        for i, t in enumerate(inl):
            tid += 1
            rows = [t["columns"]] + t["rows"]
            src_meta = {"path": "case.json", "sha256": C.sha256_file(a.case), "sheet": None,
                        "delimiter": None, "encoding": "json", "header_row": 0, "json_path": t["path"]}
            tbl = build_table("t%02d" % tid, rows, src_meta, ["inline_json_table:" + t["path"]])
            if tbl is not None:
                tables.append(tbl)
            else:
                tid -= 1

    # 手工补表
    for p in (a.extra_table or []):
        ap = os.path.abspath(p)
        if not os.path.isfile(ap):
            parse_notes.append("extra_table_missing:%s" % p)
            continue
        raw = open(ap, "rb").read()
        text, enc, faults = decode_bytes(raw)
        sn = sniff_delimiter(text)
        delim = sn[0] if sn else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        tid += 1
        src_meta = {"path": ap, "sha256": C.sha256_bytes(raw), "sheet": None, "delimiter": delim,
                    "encoding": enc, "header_row": 0, "extra_table": True}
        tbl = build_table("t%02d" % tid, rows, src_meta, list(faults))
        if tbl is not None:
            tables.append(tbl)
            files.append({"path": ap, "size": len(raw), "suffix": os.path.splitext(ap)[1].lower(),
                          "sha256": C.sha256_bytes(raw), "role": "table", "encoding": enc,
                          "faults": faults, "readable": True, "note": "extra_table"})
        else:
            tid -= 1

    intake = {
        "case_id": cid,
        "generated_at": C.now_iso(),
        "case_path": a.case,
        "input_root": os.path.abspath(a.input_root),
        "contract_fields": fields,
        "files": files,
        "tables": tables,
        "texts": [{"path": t["path"], "bytes": len(t["text"]), "truncated": t["truncated"]} for t in texts],
        "parse_notes": parse_notes,
        "sqlite_schema": sqlite_schema,
    }
    C.write_json(os.path.join(a.work_dir, "intake.json"), intake)
    # 原始快照（原始表逐字保留，供复核/回滚）
    C.write_json(os.path.join(a.out_dir, "raw_snapshot.json"), {
        "generated_at": intake["generated_at"],
        "files": [{"path": f["path"], "sha256": f["sha256"], "size": f["size"]} for f in files],
        "tables": [{"table_id": t["table_id"], "source": t["source"], "columns": t["columns_raw"],
                    "rows": t["rows"]} for t in tables],
    })
    # 把完整文本另存工作区，rules/clean 需要时读（intake.json 只存摘要）
    C.write_json(os.path.join(a.work_dir, "texts.json"), [
        {"path": t["path"], "text": t["text"]} for t in texts])

    res.setdefault("result", {})
    res["status"] = res.get("status") if res.get("status") in ("complete", "partial", "failed") else "in_progress"
    res["result"]["inputs"] = {
        "case_json_readable": case_ok,
        "n_files": len(files),
        "n_tables": len(tables),
        "tables": [{"table_id": t["table_id"], "source": t["source"]["path"],
                    "sheet": t["source"].get("sheet"), "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                    "columns": t["columns"], "encoding": t["source"].get("encoding"),
                    "delimiter": t["source"].get("delimiter"),
                    "parse_warnings": t["parse_warnings"]} for t in tables],
        "files": [{"path": f["path"], "sha256": f["sha256"], "size": f["size"], "role": f["role"],
                   "readable": f["readable"], "note": f["note"], "encoding": f["encoding"],
                   "faults": f["faults"]} for f in files],
        "parse_notes": parse_notes,
    }
    res["sources"] = [{"path": f["path"], "sha256": f["sha256"], "size": f["size"], "role": f["role"]}
                      for f in files]
    if sqlite_schema:
        C.write_json(os.path.join(a.out_dir, "db_schema.json"), sqlite_schema)
        C.write_text(os.path.join(a.out_dir, "queries.sql"), "-- read-only queries executed by intake (sqlite3 URI mode=ro)\n" + "\n".join(queries))
        for pth in ("db_schema.json", "queries.sql"):
            if os.path.join(a.out_dir, pth) not in (res.get("artifacts") or []):
                res["artifacts"] = list(res.get("artifacts") or []) + [os.path.join(a.out_dir, pth)]
    res["artifacts"] = sorted(set(list(res.get("artifacts") or []) + [os.path.join(a.out_dir, "raw_snapshot.json")]))
    C.add_changelog(res, "intake", "parsed %d table(s) from %d file(s)" % (len(tables), len(files)))
    C.write_json(a.out, res)
    C.print_json({"stage": "intake", "case_id": cid, "tables": len(tables), "files": len(files),
                  "rows": [t["n_rows"] for t in tables], "parse_notes": parse_notes,
                  "result": a.out})


if __name__ == "__main__":
    C.run_safe(main)
