#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doc_index.py — Step1：把语料文档切成带稳定 paragraph_id 的段落索引。

用法：
  python doc_index.py --work-dir /app/work [--input-root /input] [--out /app/work/corpus.json]
  python doc_index.py --work-dir /app/work --grep "removal|degradation" [--doc D01] [--max 20]
                      [--regex] [--numbers]

产出 corpus.json：
  {docs:[{source_document_id,file,kind,pages,chars,no_text_layer,paragraphs:[
     {paragraph_id, page, section, kind, text, numbers:[...]}], sections:[{heading,paragraph_id,page}]}]}
  paragraph_id 规则：优先使用工作单/JSON 提供的显式段落 id；否则 p<页>-<页内段序>（从 1 起，稳定可复现）。
  --grep：不区分大小写关键词（可用 --regex 当正则）检索段落，返回命中 paragraph_id + 页码 + 片段，
          供抽取阶段定位证据（省去全文逐篇通读）。
"""
import argparse
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import pdf_text as PT
except Exception:
    PT = None

HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*[\.\)]?\s+\S.{0,70}|"
                        r"(?:abstract|introduction|methods?|materials? and methods?|results?|"
                        r"discussion|conclusions?|references|acknowledg\w*|experimental(?: section)?|"
                        r"摘要|引言|方法|结果|讨论|结论|参考文献)\s*)$", re.I)
SENT_END = re.compile(r"[.!?。！？:：;；]\s*$")
NUM_RE = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:[.,]\d+)?(?:\s*[×xX*]\s*10\s*[\^]?[-+]?\d+)?"
                    r"(?:\s*(?:%|‰|mg/L|mg·L-1|mg L-1|g/L|g·L-1|mol/L|mmol/L|mmol/g|m2/g|m²/g|"
                    r"min-1|min^-1|h-1|cm2|cm²|nm|μm|um|mm|cm|mL|L|min|h|°C|K|eV|kPa|MPa|rpm|mg|g|kg|W|kW))?")


def load_json(p, default=None):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return default
    return default


def _split_txt_pages(text):
    """按 '--- page N ---' 分页；无分页标记视为单页。"""
    parts = []
    cur = []
    cur_no = 1
    has_mark = bool(re.search(r"(?m)^---\s*page\s+\d+\s*---\s*$", text))
    if not has_mark:
        return [{"no": 1, "lines": [{"text": ln, "y": 0} for ln in text.split("\n")]}]
    for ln in text.split("\n"):
        m = re.match(r"^---\s*page\s+(\d+)\s*---\s*$", ln)
        if m:
            if cur or parts:
                parts.append({"no": cur_no, "lines": cur})
            cur_no = int(m.group(1)); cur = []
        else:
            cur.append({"text": ln, "y": 0})
    if cur:
        parts.append({"no": cur_no, "lines": cur})
    return parts


def _lines_to_paragraphs(lines, page_no):
    """把行合并成段落：空行分段；标题行独占；上一行未完（无终止标点且下一行小写开头）续行。"""
    paras = []
    buf = []

    def flush():
        if buf:
            t = re.sub(r"\s+", " ", " ".join(x.strip() for x in buf)).strip()
            if t:
                paras.append(t)
            buf.clear()

    for ln in lines:
        t = (ln.get("text") or "").strip()
        if not t:
            flush(); continue
        if HEADING_RE.match(t) and len(t) <= 80:
            flush(); paras.append(t); continue
        if not buf:
            buf.append(t); continue
        prev = buf[-1]
        cont = (not SENT_END.search(prev)) and (t[0].islower() or t[0] in "-—,;(" ) and not HEADING_RE.match(t)
        if cont or (len(prev) < 60 and not SENT_END.search(prev)):
            buf.append(t)
        else:
            flush(); buf.append(t)
    flush()
    return paras


def _doc_paragraphs_from_pages(pages):
    out = []
    for pg in pages:
        no = pg.get("no", 1)
        paras = _lines_to_paragraphs(pg.get("lines") or [], no)
        for i, t in enumerate(paras, 1):
            out.append({"paragraph_id": "p%d-%d" % (no, i), "page": no, "section": "",
                        "kind": "heading" if HEADING_RE.match(t) and len(t) <= 80 else "text",
                        "text": t})
    return out


def _assign_sections(paras):
    sec = ""
    sections = []
    for p in paras:
        if p["kind"] == "heading":
            sec = p["text"]
            p["section"] = sec
            sections.append({"heading": sec, "paragraph_id": p["paragraph_id"], "page": p["page"]})
        else:
            p["section"] = sec
    return sections


def _add_numbers(paras):
    for p in paras:
        p["numbers"] = NUM_RE.findall(p["text"])[:20] if False else [m.group(0).strip() for m in NUM_RE.finditer(p["text"])][:20]


def index_document(doc, input_root):
    """返回规范化文档记录。支持 workorder 内联段落、JSON/TXT/MD/PDF。"""
    sid = str(doc.get("source_document_id"))
    f = doc.get("file") or ""
    rec = {"source_document_id": sid, "file": f, "kind": "unknown", "pages": 0, "chars": 0,
           "no_text_layer": False, "paragraphs": [], "sections": [], "note": ""}
    # 1) workorder 显式段落
    if isinstance(doc.get("paragraphs"), list) and doc["paragraphs"]:
        for i, p in enumerate(doc["paragraphs"], 1):
            if isinstance(p, dict):
                pid = str(p.get("paragraph_id") or p.get("id") or "p%d" % i)
                txt = str(p.get("text") or p.get("content") or "")
                page = p.get("page", 1)
            else:
                pid = "p%d" % i; txt = str(p); page = 1
            rec["paragraphs"].append({"paragraph_id": pid, "page": page, "section": "",
                                      "kind": "text", "text": re.sub(r"\s+", " ", txt).strip()})
        rec["kind"] = "inline"
        rec["sections"] = _assign_sections(rec["paragraphs"])
        _add_numbers(rec["paragraphs"])
        rec["pages"] = max([p["page"] for p in rec["paragraphs"]] or [1])
        rec["chars"] = sum(len(p["text"]) for p in rec["paragraphs"])
        return rec
    if not f or not os.path.isfile(f):
        rec["note"] = "file_not_found"
        return rec
    low = f.lower()
    text = ""
    if low.endswith(".pdf"):
        rec["kind"] = "pdf"
        if PT is None:
            rec["note"] = "pdf_text_missing"; return rec
        try:
            d = PT.extract_pdf(f)
            pages = d.get("pages") or []
            rec["pages"] = len(pages)
            paras = _doc_paragraphs_from_pages(pages)
            rec["chars"] = sum(len(p["text"]) for p in paras)
            if rec["chars"] == 0:
                rec["no_text_layer"] = True
                rec["note"] = "no_text_layer: PDF 无文字层（扫描件/图片），未 OCR；该文档字段记 not_reported 并在 uncertainty 登记"
            rec["paragraphs"] = paras
            rec["sections"] = _assign_sections(paras)
            _add_numbers(paras)
            return rec
        except Exception as e:
            rec["note"] = "pdf_parse_failed: %s" % e
            return rec
    if low.endswith((".json",)):
        rec["kind"] = "json"
        j = load_json(f)
        if isinstance(j, dict) and isinstance(j.get("paragraphs"), list):
            for i, p in enumerate(j["paragraphs"], 1):
                pid = str(p.get("paragraph_id") or p.get("id") or "p%d" % i)
                rec["paragraphs"].append({"paragraph_id": pid, "page": p.get("page", 1), "section": "",
                                          "kind": "text", "text": re.sub(r"\s+", " ", str(p.get("text") or "")).strip()})
        elif isinstance(j, list):
            for i, p in enumerate(j, 1):
                txt = p if isinstance(p, str) else str((p or {}).get("text") or "")
                rec["paragraphs"].append({"paragraph_id": (p or {}).get("paragraph_id") if isinstance(p, dict) else "p%d" % i,
                                          "page": 1, "section": "", "kind": "text",
                                          "text": re.sub(r"\s+", " ", txt).strip()})
        elif isinstance(j, str):
            rec["paragraphs"] = _doc_paragraphs_from_pages(_split_txt_pages(j))
        rec["chars"] = sum(len(p["text"]) for p in rec["paragraphs"])
        rec["pages"] = max([p["page"] for p in rec["paragraphs"]] or [1])
        rec["sections"] = _assign_sections(rec["paragraphs"])
        _add_numbers(rec["paragraphs"])
        return rec
    # txt / md / csv
    rec["kind"] = "md" if low.endswith(".md") else ("csv" if low.endswith(".csv") else "txt")
    try:
        text = open(f, encoding="utf-8", errors="replace").read()
    except Exception:
        try:
            text = open(f, encoding="gbk", errors="replace").read()
        except Exception as e:
            rec["note"] = "read_failed: %s" % e
            return rec
    if low.endswith(".csv"):
        rows = list(csv.reader(text.splitlines()))
        pages = [{"no": 1, "lines": [{"text": " | ".join(r), "y": 0} for r in rows if any(x.strip() for x in r)]}]
    else:
        pages = _split_txt_pages(text)
    rec["pages"] = len(pages)
    rec["paragraphs"] = _doc_paragraphs_from_pages(pages)
    rec["chars"] = sum(len(p["text"]) for p in rec["paragraphs"])
    if rec["chars"] == 0:
        rec["no_text_layer"] = True
        rec["note"] = "empty_text: 文档无可读文本"
    rec["sections"] = _assign_sections(rec["paragraphs"])
    _add_numbers(rec["paragraphs"])
    return rec


def build_corpus(work_dir, input_root):
    wo = load_json(os.path.join(work_dir, "workorder.json"), {}) or {}
    docs = wo.get("documents") or []
    out = []
    for d in docs:
        out.append(index_document(d, input_root))
    corpus = {"schema": "compare/corpus@3",
              "docs": out,
              "stats": {"n_docs": len(out), "n_paragraphs": sum(len(d["paragraphs"]) for d in out),
                        "chars": sum(d["chars"] for d in out),
                        "no_text_layer": [d["source_document_id"] for d in out if d.get("no_text_layer")],
                        "missing_files": [d["source_document_id"] for d in out if d.get("note") == "file_not_found"]}}
    return corpus


def cmd_grep(corpus, pat, doc_id=None, is_regex=False, max_hits=20, numbers_only=False):
    if is_regex:
        rx = re.compile(pat, re.I)
    else:
        rx = re.compile(re.escape(pat), re.I)
    hits = []
    for d in corpus.get("docs") or []:
        if doc_id and d["source_document_id"] != doc_id:
            continue
        for p in d.get("paragraphs") or []:
            if numbers_only and not p.get("numbers"):
                continue
            m = rx.search(p["text"])
            if m:
                s = max(0, m.start() - 80); e = min(len(p["text"]), m.end() + 120)
                hits.append({"source_document_id": d["source_document_id"], "paragraph_id": p["paragraph_id"],
                             "page": p.get("page"), "section": p.get("section", ""),
                             "snippet": p["text"][s:e], "numbers": p.get("numbers") or []})
                if len(hits) >= max_hits:
                    return hits
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default=None)
    ap.add_argument("--grep", default=None)
    ap.add_argument("--regex", action="store_true")
    ap.add_argument("--doc", default=None)
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--numbers", action="store_true", help="仅返回含数字/单位的段落")
    args = ap.parse_args()

    os.makedirs(args.work_dir, exist_ok=True)
    corpus_path = args.out or os.path.join(args.work_dir, "corpus.json")
    if args.grep is not None:
        corpus = load_json(corpus_path)
        if corpus is None:
            corpus = build_corpus(args.work_dir, args.input_root)
            json.dump(corpus, open(corpus_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        hits = cmd_grep(corpus, args.grep, args.doc, args.regex, args.max, args.numbers)
        print(json.dumps({"query": args.grep, "n_hits": len(hits), "hits": hits}, ensure_ascii=False, indent=1))
        return 0
    corpus = build_corpus(args.work_dir, args.input_root)
    json.dump(corpus, open(corpus_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 同时写段落文本库（tsv）便于人工/模型查看与核对
    tsv = os.path.join(args.work_dir, "paragraphs.tsv")
    with open(tsv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["source_document_id", "paragraph_id", "page", "section", "kind", "text"])
        for d in corpus["docs"]:
            for p in d["paragraphs"]:
                w.writerow([d["source_document_id"], p["paragraph_id"], p.get("page", ""),
                            p.get("section", ""), p.get("kind", ""), p["text"]])
    print(json.dumps({"docs": len(corpus["docs"]), "paragraphs": corpus["stats"]["n_paragraphs"],
                      "chars": corpus["stats"]["chars"],
                      "no_text_layer": corpus["stats"]["no_text_layer"],
                      "missing_files": corpus["stats"]["missing_files"],
                      "out": corpus_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
