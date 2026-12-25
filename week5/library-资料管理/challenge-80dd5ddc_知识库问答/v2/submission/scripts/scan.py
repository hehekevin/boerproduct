#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scan.py — Step 0：盘点输入资料库 + 提取文本与元数据 + 落 result.json 骨架。

只读取 /input（不改动、不复制、不删除）；输出 /app/work/scan.json 与 /app/output/raw_snapshot.json。
退出码恒 0，失败写 JSON 说明。
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

TEXT_EXTS = {"txt", "md", "markdown", "rst", "csv", "tsv", "json", "jsonl", "yaml", "yml", "xml", "html", "htm",
             "bib", "ris", "tex", "sql", "log", "ini", "cfg", "toml", "nfo", "text"}
SKIP_NAMES = {"case.json", "task.md", "challenge.json", "challenge_api.json", ".ds_store", "thumbs.db"}

META_KEYS = {
    "title": ["title", "标题", "题目", "article_title", "论文标题", "篇名", "title_en", "dc.title"],
    "authors": ["authors", "author", "作者", "creator", "dc.creator", "by"],
    "year": ["year", "年份", "publication_year", "pub_year", "date", "出版年", "发表年份", "issued"],
    "journal": ["journal", "venue", "期刊", "会议", "会议名称", "publisher", "来源", "container", "proceedings", "booktitle", "期刊名"],
    "doi": ["doi", "dc.identifier", "数字对象标识符"],
    "type": ["doc_type", "document_type", "type", "文献类型", "类型", "kind", "genre", "item_type"],
    "version": ["version", "版本", "edition", "版次", "ver"],
    "version_note": ["version_note", "version_status", "admin_note", "版本说明", "版本状态", "备注", "note", "notes",
                     "status", "状态", "管理说明", "archive_note"],
    "keywords": ["keywords", "keyword", "关键词", "tags", "tag", "标签"],
    "abstract": ["abstract", "摘要", "summary"],
    "language": ["language", "lang", "语言"],
    "alias": ["alias", "aliases", "aliases_titles", "别名", "曾用名", "曾用标题", "alt_title", "alternate_title",
              "other_title", "former_title", "aka", "also_known_as"],
}

LABEL_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:>\s*)?(?:\*\*|__)?\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff .\-/]{0,30}?)\s*(?:\*\*|__)?\s*[:：]\s*(.*)$"
)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>,;)\]\}]+")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
HEADING_RE = re.compile(r"^\s{0,3}#{1,3}\s+(.{2,200}?)\s*#*\s*$")
ALIAS_SENT_RE = re.compile(
    r"(?:别名|曾用名|曾用标题|旧标题|alternate\s+title|also\s+known\s+as|formerly(?:\s+(?:titled|called))?|aka)\s*(?:[:：为是])?\s*[\"'“”《]?([^\"'“”《》\n。.;；]{2,120})",
    re.I,
)
VERSION_TOKEN_RE = re.compile(r"(?:\bv\s*(\d+(?:\.\d+)?)\b|\brev\.?\s*(\d+)\b|\br(\d+)\b|第\s*([0-9一二三四五六七八九十]+)\s*版|version\s*(\d+(?:\.\d+)?))", re.I)


# ---------------- decoding / extraction ----------------

def decode_text(raw):
    """返回 (text, encoding, reliable)。无法可靠解码时用 latin-1 并标不可靠。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig", True
        except Exception:
            pass
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16", True
        except Exception:
            pass
    for enc in ("utf-8", "gb18030", "big5"):
        try:
            t = raw.decode(enc)
            # 一个简单的乱码检测：控制字符比例过高
            bad = sum(1 for ch in t[:4000] if (ord(ch) < 9 or 13 < ord(ch) < 32))
            if bad > max(3, len(t[:4000]) * 0.02):
                continue
            return t, enc, True
        except Exception:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1", False


def looks_binary(raw):
    if not raw:
        return False
    sample = raw[:4096]
    if b"\x00" in sample[:1024]:
        return True
    printable = sum(1 for b in sample if b in (9, 10, 13) or 32 <= b < 127 or b >= 0x80)
    return printable / max(1, len(sample)) < 0.75


def detect_format(name, raw):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    head = raw[:8]
    if not raw:
        return "empty"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names = set(z.namelist())
            if any(n.startswith("word/") for n in names):
                return "docx"
            if any(n.startswith("xl/") for n in names):
                return "xlsx"
            if any(n.startswith("ppt/") for n in names):
                return "pptx"
            return "zip"
        except Exception:
            return "zip"
    if head.startswith(b"SQLite format 3"):
        return "sqlite"
    if head[:8] in (b"\x89PNG\r\n\x1a\n",) or head[:3] == b"\xff\xd8\xff" or head[:6] in (b"GIF87a", b"GIF89a") or head[:2] == b"BM":
        return "image"
    if ext in TEXT_EXTS:
        return "text" if not looks_binary(raw) else "binary"
    if not looks_binary(raw):
        return "text"
    return "binary"


def _xml_text(raw_bytes):
    try:
        s = raw_bytes if isinstance(raw_bytes, str) else raw_bytes.decode("utf-8", errors="replace")
    except Exception:
        return ""
    s = re.sub(r"<(?:w:p|/w:p|a:p)[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    import html
    s = html.unescape(s)
    return re.sub(r"[ \t]+", " ", s)


def extract_zip_office(fmt, raw):
    """docx/xlsx 元数据与正文（纯标准库）。"""
    meta = {}
    text_parts = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = set(z.namelist())
            if "docProps/core.xml" in names:
                core = z.read("docProps/core.xml").decode("utf-8", errors="replace")
                for tag, key in (("dc:title", "title"), ("dc:creator", "authors"), ("dcterms:created", "date"),
                                 ("dc:subject", "keywords"), ("dc:description", "abstract")):
                    m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), core, re.S)
                    if m and m.group(1).strip():
                        meta[key] = _xml_text(m.group(1)).strip()
            if fmt == "docx" and "word/document.xml" in names:
                text_parts.append(_xml_text(z.read("word/document.xml")))
            if fmt == "xlsx" and "xl/sharedStrings.xml" in names:
                text_parts.append(_xml_text(z.read("xl/sharedStrings.xml")))
            if fmt == "pptx":
                for n in sorted(names):
                    if n.startswith("ppt/slides/slide") and n.endswith(".xml"):
                        text_parts.append(_xml_text(z.read(n)))
    except Exception:
        pass
    return meta, "\n".join(t for t in text_parts if t).strip()


def extract_pdf(raw):
    """PDF 最小解析：Info 字段 + 加密/文本层判定 + DOI 搜索。"""
    info = {}
    flags = []
    try:
        head = raw[:200000]
        if b"/Encrypt" in head:
            flags.append("encrypted")
        for key, pat in (("title", rb"/Title\s*\(([^)]{1,500})\)"), ("authors", rb"/Author\s*\(([^)]{1,500})\)"),
                         ("date", rb"/CreationDate\s*\(([^)]{1,80})\)")):
            m = re.search(pat, head)
            if m:
                try:
                    info[key] = m.group(1).decode("latin-1", errors="replace")
                except Exception:
                    pass
        text = ""
        try:
            import zlib
            chunks = []
            for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", head, re.S):
                data = m.group(1)
                try:
                    d = zlib.decompress(data)
                except Exception:
                    d = data
                for tm in re.finditer(rb"\(([^()\\]{2,300})\)\s*Tj", d):
                    try:
                        chunks.append(tm.group(1).decode("latin-1", errors="replace"))
                    except Exception:
                        pass
            text = " ".join(chunks)
        except Exception:
            text = ""
        if not text.strip():
            flags.append("no_text_layer")
        return info, text, flags, ("pdf-basic" if text.strip() else "none")
    except Exception:
        return info, "", flags + ["corrupt"], "none"


def extract_sqlite_tables(raw, path):
    """SQLite 只读列表（不解析内容）。"""
    try:
        import sqlite3
        p = os.path.abspath(path).replace("\\", "/").replace("%", "%25").replace("?", "%3f").replace("#", "%23")
        con = sqlite3.connect("file:%s?mode=ro" % p, uri=True, timeout=2)
        cur = con.cursor()
        rows = cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name").fetchall()
        con.close()
        out = [{"name": n, "type": t} for n, t in rows]
        return out
    except Exception:
        return None


# ---------------- metadata from text ----------------

def _find_key(k):
    kl = k.strip().lower()
    for field, keys in META_KEYS.items():
        if kl in keys:
            return field
    return None


def parse_meta(text, name, meta_hint=None):
    """从文本首部标签行/前置元数据/正文中抽取书目字段。返回 ({field:{value,source,quote}}, aliases, notes, hints)。"""
    out = {}
    aliases = []
    notes = []
    lines = (text or "").splitlines()
    # 1) YAML-ish front matter
    fm_lines = {}
    if lines and lines[0].strip() in ("---", "+++"):
        end = None
        for i in range(1, min(len(lines), 120)):
            if lines[i].strip() in ("---", "+++"):
                end = i
                break
        if end:
            for i in range(1, end):
                m = LABEL_RE.match(lines[i])
                if m:
                    fm_lines[m.group(1).strip().lower()] = (m.group(2).strip().strip('"\''), i + 1, lines[i])
            lines = lines[end + 1:]
    # 2) labeled lines in first 120 lines (stop at references heading)
    head_lines = []
    for i, ln in enumerate(lines[:160]):
        if re.match(r"^#{1,3}\s*(参考文献|references|bibliography)\s*$", ln.strip(), re.I):
            break
        head_lines.append((i + 1, ln))
    found = {}
    for ln_no, ln in head_lines:
        m = LABEL_RE.match(ln)
        if not m:
            continue
        key = m.group(1).strip().lower().rstrip(".")
        field = _find_key(key)
        if not field:
            continue
        val = m.group(2).strip().strip('"').strip()
        if not val:
            continue
        if field == "keywords":
            kws = [k.strip(" \"'[]") for k in re.split(r"[,;，；/|]", val) if k.strip(" \"'[]")]
        else:
            kws = None
        if field in found:
            continue
        prev = fm_lines.get(key)
        found[field] = {"value": val, "source": "text:line %d" % ln_no, "quote": C.short(ln, 160)}
        if kws:
            found[field]["items"] = kws
        if field == "alias":
            aliases.extend([a.strip() for a in re.split(r"[;,；，/|]", val) if len(a.strip()) >= 2])
    # front matter wins (explicit structured metadata)
    for k, (val, ln_no, line) in fm_lines.items():
        field = _find_key(k)
        if not field:
            continue
        if field == "keywords":
            found[field] = {"value": val, "source": "frontmatter:%d" % ln_no, "quote": C.short(line, 160),
                            "items": [x.strip(" \"'[]") for x in re.split(r"[,;，；/|]", val) if x.strip(" \"'[]")]}
        elif field == "alias":
            found[field] = {"value": val, "source": "frontmatter:%d" % ln_no, "quote": C.short(line, 160)}
            aliases.extend([a.strip() for a in re.split(r"[;,；，/|]", val) if len(a.strip()) >= 2])
        else:
            found[field] = {"value": val, "source": "frontmatter:%d" % ln_no, "quote": C.short(line, 160)}
    # 3) inline alias sentences
    for m in ALIAS_SENT_RE.finditer(text[:20000] or ""):
        a = m.group(1).strip(" \"'“”《》()（）")
        if 2 <= len(a) <= 120 and a not in aliases:
            aliases.append(a)
            notes.append({"kind": "alias_sentence", "quote": m.group(0)[:160]})
    # 4) DOI anywhere
    dm = DOI_RE.search(text or "")
    if dm and "doi" not in found:
        found["doi"] = {"value": dm.group(0).rstrip(".,;)]}"), "source": "text:regex", "quote": C.short(dm.group(0), 80)}
    # 5) title from first H1 heading
    if "title" not in found:
        for i, ln in enumerate(lines[:40]):
            hm = HEADING_RE.match(ln)
            if hm:
                t = hm.group(1).strip()
                if t and not re.match(r"^(摘要|abstract|关键词|keywords|正文|引言|introduction)$", t, re.I) and len(t) >= 6:
                    found["title"] = {"value": t, "source": "text:heading", "quote": C.short(ln, 120)}
                    break
    # 6) year from date/字段
    if "year" in found:
        y = C.parse_year(found["year"]["value"])
        if y:
            found["year"]["value"] = y
    if "type" in found and isinstance(found["type"].get("value"), str):
        found["type"]["value"] = found["type"]["value"].strip()
    if "doi" in found:
        nd = C.norm_doi(str(found["doi"]["value"]))
        if nd:
            found["doi"]["value"] = nd
        else:
            found.pop("doi", None)
    return found, aliases, notes


def meta_from_filename(name, found):
    """文件名兜底：年份、版本词；仅在缺失时补。"""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    notes = []
    if "year" not in found:
        m = YEAR_RE.search(stem)
        if m:
            found["year"] = {"value": int(m.group(0)), "source": "filename", "quote": stem}
    if "version" not in found:
        m = VERSION_TOKEN_RE.search(stem)
        if m:
            tok = m.group(0).strip()
            found["version"] = {"value": tok, "source": "filename", "quote": stem}
    return found, notes


# ---------------- control / request parsing ----------------

REQ_KEYS = ("requests", "searches", "questions", "queries", "tasks", "questions_to_answer", "qa", "followup_questions",
            "index_operations", "operations", "recovery")


def _iter_requests(case, task_text):
    reqs = []

    def add(it, src):
        if isinstance(it, str) and it.strip():
            reqs.append({"id": None, "text": it.strip(), "source": src, "raw": it})
        elif isinstance(it, dict):
            txt = None
            for k in ("question", "query", "q", "text", "prompt", "title", "description", "request", "task", "instruction", "name"):
                v = it.get(k)
                if isinstance(v, str) and v.strip():
                    txt = v.strip()
                    break
            if txt is None:
                return
            r = dict(it)
            r["text"] = txt
            r["source"] = src
            reqs.append(r)

    if isinstance(case, dict):
        for k in list(case.keys()):
            if k.lower() in REQ_KEYS:
                v = case[k]
                if isinstance(v, list):
                    for it in v:
                        add(it, "case:" + k)
                elif isinstance(v, dict):
                    for sk, sv in v.items():
                        if isinstance(sv, list):
                            for it in sv:
                                add(it, "case:%s.%s" % (k, sk))
                        else:
                            add(sv if isinstance(sv, dict) else {"id": sk, "text": str(sv)}, "case:%s.%s" % (k, sk))
                else:
                    add(v, "case:" + k)
        # 嵌套 request 容器
        for k in ("task", "library_task", "workorder", "work_order", "assignment", "instruction"):
            v = case.get(k)
            if isinstance(v, dict):
                for kk in REQ_KEYS:
                    if kk in v and isinstance(v[kk], list):
                        for it in v[kk]:
                            add(it, "case:%s.%s" % (k, kk))
    # task.md 兜底：含疑问/指令的行（仅在 case 没有请求时）
    if not reqs and task_text:
        for ln in task_text.splitlines():
            s = ln.strip(" -*\t")
            if len(s) < 8 or len(s) > 300:
                continue
            if re.search(r"[?？]", s) or re.search(r"(查找|检索|列出|找出|哪些|哪几|请回答|请问|find|which|list all|where is|show me)", s, re.I):
                add(s, "task.md")
    # 去重 + 编号
    seen = set()
    final = []
    for r in reqs:
        key = C.norm_key(r["text"])[:200]
        if key in seen:
            continue
        seen.add(key)
        r["id"] = r.get("id") or ("Q%02d" % (len(final) + 1))
        final.append(r)
    return final[:30]


def parse_controls(case, task_text, fields):
    """抽取整理规则（命名模板/分类词表/标签词表/默认年份/版本优先级）。"""
    ctrl = {"naming_template": None, "naming_template_source": None, "categories": None, "tag_vocabulary": None,
            "version_order": None, "requests": [], "raw_keys": []}
    if isinstance(case, dict):
        ctrl["raw_keys"] = sorted([str(k) for k in case.keys()])[:60]
        # naming
        for k in ("naming_template", "rename_template", "name_template", "filename_template", "template"):
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                ctrl["naming_template"] = v.strip()
                ctrl["naming_template_source"] = "case:" + k
                break
            if isinstance(v, dict):
                for kk in ("template", "pattern", "format"):
                    if isinstance(v.get(kk), str):
                        ctrl["naming_template"] = v[kk].strip()
                        ctrl["naming_template_source"] = "case:%s.%s" % (k, kk)
                        break
            if ctrl["naming_template"]:
                break
        # 规则对象
        rules = None
        for k in ("rules", "organize_rules", "organization_rules", "library_rules", "policy", "config", "naming_rules"):
            if isinstance(case.get(k), dict):
                rules = case[k]
                break
        if rules:
            if not ctrl["naming_template"]:
                for kk in ("naming_template", "rename_template", "template", "pattern"):
                    if isinstance(rules.get(kk), str):
                        ctrl["naming_template"] = rules[kk]
                        ctrl["naming_template_source"] = "case:rules." + kk
                        break
            for kk in ("categories", "taxonomy", "topics", "directory_rules", "class_scheme"):
                if isinstance(rules.get(kk), (list, dict)) and not ctrl["categories"]:
                    ctrl["categories"] = rules[kk]
            for kk in ("tag_vocabulary", "tags", "vocabulary", "keywords"):
                if isinstance(rules.get(kk), (list, dict)) and not ctrl["tag_vocabulary"]:
                    ctrl["tag_vocabulary"] = rules[kk]
            for kk in ("version_order", "version_precedence", "precedence"):
                if isinstance(rules.get(kk), list):
                    ctrl["version_order"] = rules[kk]
        for k in ("categories", "taxonomy", "topics", "directory_rules", "class_scheme"):
            if ctrl["categories"] is None and isinstance(case.get(k), (list, dict)):
                ctrl["categories"] = case[k]
        for k in ("tag_vocabulary", "tags", "vocabulary", "controlled_vocabulary"):
            if ctrl["tag_vocabulary"] is None and isinstance(case.get(k), (list, dict)):
                ctrl["tag_vocabulary"] = case[k]
        for k in ("version_order", "version_precedence"):
            if ctrl["version_order"] is None and isinstance(case.get(k), list):
                ctrl["version_order"] = case[k]
    ctrl["requests"] = _iter_requests(case, task_text)
    return ctrl


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    root = os.path.abspath(args.input_root)
    case = C.read_json(args.case, {}) or {}
    if not isinstance(case, dict):
        case = {}
    task_path = os.path.join(os.path.dirname(os.path.abspath(args.case)) or root, "task.md")
    task_text = ""
    try:
        with open(task_path, "r", encoding="utf-8", errors="replace") as f:
            task_text = f.read()
    except Exception:
        for cand in ("task.md", "TASK.md"):
            p = os.path.join(root, cand)
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        task_text = f.read()
                except Exception:
                    pass
                break
    cid = C.case_id_of(case, os.path.basename(root.rstrip("/\\")) or "unknown")
    fields = C.contract_fields(case)

    # Step 0：先落骨架
    res = C.load_result(args.out)
    res = C.ensure_skeleton(res, cid, fields)
    if res.get("status") in (None, "in_progress"):
        res["status"] = "partial"
    C.add_changelog(res, "scan", "skeleton written; fields=%d" % len(fields))
    C.write_json(args.out, res)

    controls = parse_controls(case, task_text, fields)
    # 文件清单：优先 case.json 显式列出的文件（相对路径），否则全目录
    explicit = []
    for k in ("files", "documents", "library", "items", "docs", "file_list", "materials"):
        v = case.get(k)
        if isinstance(v, list):
            for it in v:
                if isinstance(it, str):
                    explicit.append(it)
                elif isinstance(it, dict):
                    for kk in ("path", "file", "filename", "relative_path", "rel_path", "location"):
                        if isinstance(it.get(kk), str):
                            explicit.append(it[kk])
                            break
    explicit = [p.replace("\\", "/").lstrip("./") for p in explicit if p]

    docs = []
    warnings = []
    seen_paths = set()
    all_rel = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in ("__MACOSX",))
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if "/" not in rel and fn.lower() in SKIP_NAMES:
                continue
            if fn.lower() in (".ds_store", "thumbs.db"):
                continue
            all_rel.append((rel, full))

    # 显式清单里的路径若不存在 → 记 warning
    existing = {r for r, _ in all_rel}
    for p in explicit:
        if p not in existing:
            warnings.append("case.json 列出的文件不存在: %s" % p)

    # 若显式清单非空：仅纳入清单内文件 + 未列入但存在的同目录文件记为 not_in_list
    explicit_set = set(explicit)
    for rel, full in all_rel:
        try:
            raw = open(full, "rb").read()
        except Exception as exc:
            docs.append({"doc_id": "D%02d" % (len(docs) + 1), "rel_path": rel, "name": os.path.basename(rel),
                         "ext": rel.rsplit(".", 1)[-1].lower() if "." in rel else "", "size": None,
                         "sha256": None, "mtime": None, "readable": False, "format": "unreadable",
                         "text_status": "unreadable", "encoding": None, "encoding_reliable": False, "text": "",
                         "meta": {}, "aliases": [], "notes": [], "flags": ["unreadable"],
                         "in_case_list": (rel in explicit_set) if explicit_set else True})
            warnings.append("不可读: %s (%s)" % (rel, type(exc).__name__))
            continue
        try:
            st = os.stat(full)
            mtime = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime))
        except Exception:
            mtime = None
        fmt = detect_format(rel, raw)
        text, enc, reliable = "", None, True
        text_status = "ok"
        flags = []
        meta = {}
        aliases, notes = [], []
        if fmt == "text":
            text, enc, reliable = decode_text(raw)
            if not reliable:
                flags.append("garbled")
            if not text.strip():
                text_status = "empty"
        elif fmt == "pdf":
            pinfo, ptext, pflags, pstatus = extract_pdf(raw)
            text = ptext
            enc = "pdf"
            flags.extend(pflags)
            if "encrypted" in pflags:
                text_status = "encrypted"
            elif "corrupt" in pflags:
                text_status = "corrupt"
            elif pstatus == "none":
                text_status = "no_text_layer"
            else:
                text_status = "ok"
            for k, v in pinfo.items():
                if k == "title" and v.strip():
                    meta.setdefault("_pdf_title", v.strip())
                if k == "authors" and v.strip():
                    meta.setdefault("_pdf_author", v.strip())
                if k == "date" and v.strip():
                    meta.setdefault("_pdf_date", v.strip())
            for k in ("_pdf_title",):
                if k in meta:
                    meta["title"] = {"value": meta.pop(k), "source": "pdf:info", "quote": "PDF Info /Title"}
            if "_pdf_author" in meta:
                meta["authors"] = {"value": meta.pop("_pdf_author"), "source": "pdf:info", "quote": "PDF Info /Author"}
            if "_pdf_date" in meta:
                y = C.parse_year(meta.pop("_pdf_date"))
                if y:
                    meta["year"] = {"value": y, "source": "pdf:info", "quote": "PDF Info /CreationDate"}
        elif fmt in ("docx", "xlsx", "pptx"):
            zmeta, ztext = extract_zip_office(fmt, raw)
            text = ztext
            enc = "zip-xml"
            for k, v in zmeta.items():
                if k in ("title", "authors", "keywords", "abstract"):
                    if k == "keywords":
                        meta[k] = {"value": v, "source": "office:core", "quote": "docProps/core.xml", "items": [x.strip() for x in re.split(r"[,;，；/|]", v) if x.strip()]}
                    else:
                        meta[k] = {"value": v, "source": "office:core", "quote": "docProps/core.xml"}
            if "date" in zmeta:
                y = C.parse_year(zmeta["date"])
                if y:
                    meta["year"] = {"value": y, "source": "office:core", "quote": "docProps/core.xml"}
            text_status = "ok" if text.strip() else "no_text_layer"
        elif fmt == "sqlite":
            tbls = extract_sqlite_tables(raw, full)
            text_status = "ok" if tbls is not None else "corrupt"
            enc = "sqlite"
            notes.append({"kind": "sqlite_tables", "tables": tbls})
        elif fmt == "image":
            text_status = "no_text_layer"
            flags.extend(["image", "no_text_layer"])
        elif fmt == "empty":
            text_status = "empty"
        else:
            text_status = "binary"

        # 文本解析元数据（仅文本/office/可读 PDF）
        if fmt in ("text", "pdf", "docx", "xlsx", "pptx") and text_status in ("ok", "no_text_layer") and text:
            tmeta, talias, tnotes = parse_meta(text, os.path.basename(rel))
            for k, v in tmeta.items():
                meta.setdefault(k, v)
            aliases.extend(talias)
            notes.extend(tnotes)
        # PDF 文本层首行兜底当标题（仅在无显式标题时；证据可溯源）
        if fmt == "pdf" and "title" not in meta and text.strip():
            for ln in text.splitlines():
                ln = ln.strip()
                if 6 <= len(ln) <= 160 and len(ln.split()) >= 2 and not ln.endswith("."):
                    meta["title"] = {"value": ln, "source": "text:first_line", "quote": C.short(ln, 120)}
                    break
                break
        meta, _ = meta_from_filename(os.path.basename(rel), meta)
        aliases = list(dict.fromkeys([a for a in aliases if a and C.norm_key(a)]))
        meta_missing = [k for k in ("title", "authors", "year", "journal", "doi") if k not in meta or meta[k].get("value") in (None, "")]
        if meta_missing:
            flags.append("meta_missing")
        doc = {
            "doc_id": "D%02d" % (len(docs) + 1),
            "rel_path": rel,
            "name": os.path.basename(rel),
            "ext": rel.rsplit(".", 1)[-1].lower() if "." in rel else "",
            "size": len(raw),
            "sha256": C.sha256_bytes(raw),
            "mtime": mtime,
            "readable": True,
            "format": fmt,
            "text_status": text_status,
            "encoding": enc,
            "encoding_reliable": reliable,
            "text": (text or "")[:20000],
            "text_truncated": len(text or "") > 20000,
            "meta": meta,
            "meta_missing": meta_missing,
            "aliases": aliases,
            "notes": notes[:20],
            "flags": flags,
            "in_case_list": (rel in explicit_set) if explicit_set else True,
        }
        docs.append(doc)

    scan = {
        "case_id": cid,
        "input_root": root,
        "generated_at": C.now_iso(),
        "task_excerpt": C.short(task_text, 1200),
        "case_keys": sorted([str(k) for k in case.keys()]) if isinstance(case, dict) else [],
        "output_contract_fields": fields,
        "output_contract_desc": C.contract_descriptions(case),
        "controls": controls,
        "files": docs,
        "warnings": warnings,
        "summary": {
            "n_files": len(docs),
            "n_readable": sum(1 for d in docs if d["readable"]),
            "n_text_ok": sum(1 for d in docs if d["text_status"] == "ok"),
            "n_meta_missing": sum(1 for d in docs if "meta_missing" in d["flags"]),
            "formats": _count(d["format"] for d in docs),
            "with_doi": sum(1 for d in docs if "doi" in d["meta"]),
            "with_aliases": sum(1 for d in docs if d["aliases"]),
        },
    }
    C.write_json(os.path.join(args.work_dir, "scan.json"), scan)
    # 原始快照（证据：路径+哈希+大小，不含正文）
    snap = {"generated_at": scan["generated_at"], "input_root": root,
            "files": [{"doc_id": d["doc_id"], "rel_path": d["rel_path"], "sha256": d["sha256"], "size": d["size"],
                       "format": d["format"], "text_status": d["text_status"]} for d in docs]}
    C.write_json(os.path.join(args.out_dir, "raw_snapshot.json"), snap)
    C.add_changelog(res, "scan", "scanned %d files (%d readable)" % (len(docs), scan["summary"]["n_readable"]))
    res.setdefault("result", {})["inventory_summary"] = scan["summary"]
    res["result"]["inventory"] = snap["files"]
    res["result"]["controls_used"] = {"naming_template": controls["naming_template"],
                                      "naming_template_source": controls["naming_template_source"],
                                      "has_categories": controls["categories"] is not None,
                                      "has_tag_vocabulary": controls["tag_vocabulary"] is not None,
                                      "n_requests": len(controls["requests"])}
    if warnings:
        C.add_uncertainty(res, "U-scan-warnings", "; ".join(warnings[:5]), "medium", "在 failures 中逐条登记")
    C.write_json(args.out, res)
    C.print_json({"ok": True, "n_files": len(docs), "n_requests": len(controls["requests"]),
                  "formats": scan["summary"]["formats"], "warnings": len(warnings)})


def _count(it):
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


if __name__ == "__main__":
    C.run_safe(main)
