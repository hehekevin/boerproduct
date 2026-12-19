#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""np_skeleton.py — 输入盘点 + output_contract 骨架落盘（纯标准库，退出码恒 0）。

职责（只做盘点与落盘，不做任何语义抽取）：
1. 读 /input/case.json 与 task.md，提取 case_id 与 output_contract 字段清单。
2. 递归扫描 /input（及 /app/work 下的 *.txt / *.md，例如平台 pdf-text-tool 导出的正文）
   把材料归一为 /app/work/source.json：
     papers[]     每篇来源的元数据（source_id / doc_id / title / doi / path）
     paragraphs[] 段落池（pid / source_id / paragraph_id / page / section / text）
3. 落 /app/output/result.json 骨架：case_id + output_contract 每个字段都先占位（绝不缺键），
   保留既有 result.json 已写内容（重复运行只补缺键，不覆盖模型成果）。
4. 写 /app/work/ledger.json 台账。

用法：
  python3 np_skeleton.py --case /input/case.json --input-root /input \
      --out /app/output/result.json --work-dir /app/work
"""
import json
import os
import re
import sys
import traceback


def read_json(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def strip_tags(html):
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h[1-6]>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return s


def split_md_sections(text):
    """把 markdown/txt 切成 (section, paragraph) 列表。"""
    out = []
    section = ""
    buf = []

    def flush():
        if buf:
            para = norm_ws(" ".join(buf))
            if para:
                out.append((section, para))
            buf.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            section = norm_ws(m.group(2))
            continue
        if not line.strip():
            flush()
            continue
        buf.append(line.strip())
    flush()
    return out


def paragraphs_from_xml(raw):
    out = []
    for m in re.finditer(r"(?is)<p\b([^>]*)>(.*?)</p>", raw):
        attrs, body = m.group(1), m.group(2)
        pid = ""
        mid = re.search(r"""\bid\s*=\s*["']([^"']+)["']""", attrs)
        if mid:
            pid = mid.group(1)
        text = norm_ws(strip_tags(body))
        if text:
            out.append({"paragraph_id": pid, "text": text})
    if not out:
        text = norm_ws(strip_tags(raw))
        if text:
            out.append({"paragraph_id": "", "text": text})
    return out


def looks_like_para_list(v):
    return isinstance(v, list) and any(isinstance(x, (str, dict)) for x in v)


def extract_json_paragraphs(obj, depth=0):
    """递归从任意 JSON 结构中收集段落 [{paragraph_id, page, section, text}]。"""
    out = []
    if depth > 6 or obj is None:
        return out
    if isinstance(obj, str):
        if len(obj) > 20:
            for i, (sec, p) in enumerate(split_md_sections(obj)):
                out.append({"paragraph_id": "", "section": sec, "text": p})
        return out
    if isinstance(obj, list):
        for it in obj:
            if isinstance(it, str):
                if len(it.strip()) > 20:
                    out.append({"paragraph_id": "", "text": norm_ws(it)})
            elif isinstance(it, dict):
                t = ""
                for k in ("text", "content", "sentence", "paragraph", "body", "abstract", "value"):
                    if isinstance(it.get(k), str) and it.get(k).strip():
                        t = it[k]
                        break
                if t:
                    out.append({
                        "paragraph_id": str(it.get("paragraph_id") or it.get("para_id") or it.get("pid") or it.get("id") or ""),
                        "page": str(it.get("page") or it.get("page_no") or it.get("page_number") or ""),
                        "section": str(it.get("section") or it.get("section_title") or ""),
                        "text": norm_ws(t),
                    })
                else:
                    sec_hint = str(it.get("heading") or it.get("section") or it.get("title") or "")
                    got = extract_json_paragraphs(it, depth + 1)
                    if sec_hint:
                        for g in got:
                            if not g.get("section"):
                                g["section"] = sec_hint
                    out.extend(got)
        return out
    if isinstance(obj, dict):
        # 元数据型键先跳过
        for key in ("paragraphs", "paras", "sections", "sentences", "body", "texts", "material",
                    "materials", "content", "abstract", "full_text", "fullText", "text", "items"):
            if key in obj and obj[key]:
                v = obj[key]
                if isinstance(v, str) and len(v.strip()) > 20:
                    for sec, p in split_md_sections(v):
                        out.append({"paragraph_id": "", "section": sec, "text": p})
                elif isinstance(v, (list, dict)):
                    if isinstance(v, dict) and any(isinstance(x, str) and len(x) > 20 for x in v.values()):
                        for kk, vv in v.items():
                            if isinstance(vv, str) and len(vv) > 20:
                                out.append({"paragraph_id": str(kk), "text": norm_ws(vv)})
                    else:
                        out.extend(extract_json_paragraphs(v, depth + 1))
                if out:
                    return out
        # 兜底：扫描任意列表字段，以及含段落提示键的嵌套对象（如 paper / material / document）
        skip_keys = ("output_contract", "contract", "meta", "fields", "schema", "options")
        for k, v in obj.items():
            if k in skip_keys:
                continue
            if looks_like_para_list(v):
                got = extract_json_paragraphs(v, depth + 1)
                if got:
                    out.extend(got)
            elif isinstance(v, dict) and any(h in v for h in ("paragraphs", "sections", "abstract", "full_text", "body", "text")):
                got = extract_json_paragraphs(v, depth + 1)
                if got:
                    out.extend(got)
        return out
    return out


def metadata_of(obj):
    meta = {}
    if isinstance(obj, dict):
        for k in ("title", "doi", "DOI", "year", "authors", "author", "paper_id", "id", "source_id", "license"):
            if obj.get(k) not in (None, "", []):
                meta[k] = obj[k]
        for wrap in ("metadata", "meta", "paper", "source"):
            if isinstance(obj.get(wrap), dict):
                for k, v in metadata_of(obj[wrap]).items():
                    meta.setdefault(k, v)
    return meta


def index_file(path, root, sid_counter):
    """把一个文件索引为 (paper_meta, paragraphs)。"""
    ext = os.path.splitext(path)[1].lower()
    rel = os.path.relpath(path, root).replace("\\", "/")
    raw = ""
    paras = []
    meta = {}
    if ext == ".json":
        d = read_json(path)
        if d is None:
            return None, []
        meta = metadata_of(d)
        paras = extract_json_paragraphs(d)
    elif ext in (".xml", ".html", ".htm"):
        raw = read_text(path)
        paras = paragraphs_from_xml(raw)
    else:
        raw = read_text(path)
        for sec, p in split_md_sections(raw):
            paras.append({"paragraph_id": "", "section": sec, "text": p})
    if not paras and not meta:
        return None, []
    sid = meta.get("source_id") or meta.get("paper_id") or ("S%d" % sid_counter[0])
    sid_counter[0] += 1
    paper = {
        "source_id": str(sid), "path": rel,
        "title": str(meta.get("title") or ""), "doi": str(meta.get("doi") or meta.get("DOI") or ""),
        "authors": meta.get("authors") or meta.get("author") or [], "year": str(meta.get("year") or ""),
    }
    out = []
    for i, p in enumerate(paras, 1):
        txt = norm_ws(p.get("text", ""))
        if not txt:
            continue
        pid = str(p.get("paragraph_id") or "")
        out.append({
            "pid": "S%d-P%03d" % (sid_counter[0], i),
            "source_id": str(sid), "paragraph_id": pid or ("p%d" % i),
            "page": str(p.get("page") or ""), "section": str(p.get("section") or ""),
            "text": txt, "file": rel,
        })
    return paper, out


def scaffold_from_contract(contract):
    """按 output_contract 生成占位值（不发明答案，只占位）。"""
    out = {}
    if not isinstance(contract, dict):
        return out

    def guess(spec, name):
        s = (str(spec) + " " + str(name)).lower()
        if isinstance(spec, dict):
            for k in ("type", "kind", "dtype"):
                if isinstance(spec.get(k), str):
                    s = spec[k].lower()
            if isinstance(spec.get("fields"), dict):
                return {k: guess(v, k) for k, v in spec["fields"].items()}
            if isinstance(spec.get("properties"), dict):
                return {k: guess(v, k) for k, v in spec["properties"].items()}
        if isinstance(spec, list):
            return []
        if any(w in s for w in ("array", "list", "[]", "列表", "数组")) or re.search(r"(s|es)$", str(name)):
            return []
        if any(w in s for w in ("object", "dict", "map", "对象")):
            return {}
        if any(w in s for w in ("bool", "布尔")):
            return False
        if any(w in s for w in ("int", "float", "number", "number", "数值", "count")):
            return 0
        return ""

    for k, v in contract.items():
        out[k] = guess(v, k)
    return out


def fill_missing(dst, src):
    """只补缺键，不覆盖已有内容。"""
    if isinstance(dst, dict) and isinstance(src, dict):
        for k, v in src.items():
            if k not in dst or dst[k] is None:
                dst[k] = v
            elif isinstance(v, dict) and isinstance(dst[k], dict):
                fill_missing(dst[k], v)
    return dst


def main():
    args = sys.argv[1:]
    case_path, input_root = "/input/case.json", "/input"
    out_path, work_dir = "/app/output/result.json", "/app/work"
    quiet = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--case" and i + 1 < len(args):
            case_path = args[i + 1]; i += 2
        elif a == "--input-root" and i + 1 < len(args):
            input_root = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out_path = args[i + 1]; i += 2
        elif a == "--work-dir" and i + 1 < len(args):
            work_dir = args[i + 1]; i += 2
        elif a == "--quiet":
            quiet = True; i += 1
        else:
            i += 1
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    case = read_json(case_path) or {}
    case_id = str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown")
    task_text = read_text(os.path.join(input_root, "task.md"))
    contract = case.get("output_contract") or case.get("contract") or {}
    if not contract and isinstance(case.get("meta"), dict):
        contract = case["meta"].get("output_contract") or {}

    sid_counter = [1]
    papers, paragraphs = [], []
    skip_names = {"case.json", "task.md"}
    scan_files = []
    if os.path.isdir(input_root):
        for root, dirs, files in os.walk(input_root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "node_modules")]
            for fn in sorted(files):
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, input_root).replace("\\", "/")
                if rel in skip_names:
                    continue
                if os.path.splitext(fn)[1].lower() in (".json", ".md", ".txt", ".xml", ".html", ".htm", ".csv", ".tsv"):
                    scan_files.append(p)
    # 平台 pdf-text-tool 导出的文本（工作目录下）
    for fn in ("pdf_text.txt", "source_text.txt", "extracted.txt"):
        p = os.path.join(work_dir, fn)
        if os.path.isfile(p):
            scan_files.append(p)
    for p in scan_files:
        try:
            root_for_rel = input_root if os.path.abspath(p).startswith(os.path.abspath(input_root)) else work_dir
            paper, paras = index_file(p, root_for_rel, sid_counter)
            if paper:
                papers.append(paper)
            paragraphs.extend(paras)
        except Exception:
            continue
    # case.json 内嵌文本兜底
    if not paragraphs:
        got = extract_json_paragraphs(case)
        for i, g in enumerate(got, 1):
            paragraphs.append({"pid": "S1-P%03d" % i, "source_id": "S1", "paragraph_id": str(g.get("paragraph_id") or "p%d" % i),
                               "page": str(g.get("page") or ""), "section": str(g.get("section") or ""),
                               "text": g.get("text", ""), "file": "case.json"})
        if got:
            pm = case.get("paper") if isinstance(case.get("paper"), dict) else {}
            papers.append({"source_id": "S1", "path": "case.json",
                           "title": str(pm.get("title") or case.get("title") or ""),
                           "doi": str(pm.get("doi") or case.get("doi") or ""),
                           "authors": pm.get("authors") or case.get("authors") or [], "year": str(pm.get("year") or case.get("year") or "")})
    if papers:
        # 根级 title/doi/authors 只属于第一篇材料（题面修订：不得套到第二篇）
        p0 = papers[0]
        for k_src, k_dst in (("title", "title"), ("doi", "doi"), ("authors", "authors"), ("year", "year")):
            v = case.get(k_src) or case.get(k_src.upper())
            if v and not p0.get(k_dst):
                p0[k_dst] = v

    # 段落 pid 唯一化
    seen = set()
    for p in paragraphs:
        if p["pid"] in seen:
            n = 2
            while "%s-%d" % (p["pid"], n) in seen:
                n += 1
            p["pid"] = "%s-%d" % (p["pid"], n)
        seen.add(p["pid"])

    source = {"case_id": case_id, "papers": papers, "paragraphs": paragraphs,
              "n_papers": len(papers), "n_paragraphs": len(paragraphs),
              "files_indexed": [os.path.relpath(x, input_root).replace("\\", "/") for x in scan_files]}
    json.dump(source, open(os.path.join(work_dir, "source.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    ledger = {"case_id": case_id,
              "output_contract_fields": sorted(contract.keys()) if isinstance(contract, dict) else [],
              "contract_raw": contract if isinstance(contract, dict) else {},
              "n_papers": len(papers), "n_paragraphs": len(paragraphs),
              "task_md_chars": len(task_text),
              "files_indexed": source["files_indexed"]}
    json.dump(ledger, open(os.path.join(work_dir, "ledger.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # result.json 骨架（保留既有内容）
    existing = read_json(out_path) or {}
    skeleton = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "S0 skeleton created, awaiting model semantic extraction",
        "result": {
            "source_paper": {
                "source_id": papers[0]["source_id"] if papers else "",
                "title": papers[0]["title"] if papers else "",
                "authors": papers[0]["authors"] if papers else [],
                "year": papers[0]["year"] if papers else "",
                "doi_or_identifier": papers[0]["doi"] if papers else "",
                "n_papers": len(papers), "n_paragraphs": len(paragraphs),
            },
            "assertions": [], "outputs": {},
            "statistics": {"candidates_extracted": 0, "n_supported": 0, "n_partial": 0,
                           "n_unsupported": 0, "nanopub_count": 0},
            "validator": {}, "gain_evidence": {},
        },
        "evidence": [], "uncertainties": [], "unreported": [], "conflicts": [],
        "limitations": [], "relation_map": [],
        "nanopub_uri_note": "占位 URI（https://w3id.org/np/LOCAL/...），未签名未注册",
        "change_record": [{"step": "S0", "action": "skeleton built",
                           "detail": "case=%s papers=%d paragraphs=%d" % (case_id, len(papers), len(paragraphs))}],
    }
    contract_scaffold = scaffold_from_contract(contract if isinstance(contract, dict) else {})
    merged = fill_missing(existing, skeleton) if existing else skeleton
    # 契约字段：缺键补占位（顶层；若顶层已有同名保留）
    fill_missing(merged, contract_scaffold)
    # 同时登记映射
    merged["contract_fields"] = sorted(contract.keys()) if isinstance(contract, dict) else []
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=1)

    summary = {"ok": True, "case_id": case_id, "n_papers": len(papers), "n_paragraphs": len(paragraphs),
               "contract_fields": merged["contract_fields"],
               "source_json": os.path.join(work_dir, "source.json"), "result": out_path}
    if not quiet:
        print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        tb = traceback.format_exc()
        try:
            out = "/app/output/result.json"
            for i, a in enumerate(sys.argv):
                if a == "--out" and i + 1 < len(sys.argv):
                    out = sys.argv[i + 1]
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            if not os.path.isfile(out):
                json.dump({"case_id": "unknown", "status": "failed", "status_reason": "np_skeleton crashed",
                           "traceback": tb}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(json.dumps({"ok": False, "error": tb[-600:]}, ensure_ascii=False))
        sys.exit(0)
