#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""classify.py — Step 1：文献类型/主题分类 + 标签生成 + 规范命名 + 目标路径。

读 /app/work/scan.json（Step 0 产物），输出 /app/work/classify.json 并更新 result.json。
所有判断都带理由与原文证据；元数据缺失只降级不猜测（未知字段写 null + reasons）。
退出码恒 0。
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

TYPE_ENUM = ["journal-article", "preprint", "conference-paper", "thesis", "supplement", "dataset", "erratum",
             "report", "scan", "other"]

TYPE_ALIASES = {
    "journal": "journal-article", "journal_article": "journal-article", "journal-article": "journal-article",
    "article": "journal-article", "paper": "journal-article", "期刊": "journal-article", "期刊论文": "journal-article",
    "research_article": "journal-article", "original_article": "journal-article", "期刊文章": "journal-article",
    "preprint": "preprint", "预印本": "preprint", "working_paper": "preprint", "working paper": "preprint",
    "conference": "conference-paper", "conference_paper": "conference-paper", "conference-paper": "conference-paper",
    "proceedings": "conference-paper", "会议": "conference-paper", "会议论文": "conference-paper",
    "thesis": "thesis", "dissertation": "thesis", "学位论文": "thesis", "毕业论文": "thesis", "硕士论文": "thesis", "博士论文": "thesis",
    "supplement": "supplement", "supplementary": "supplement", "supporting_information": "supplement",
    "supplementary_material": "supplement", "补充材料": "supplement", "附录": "supplement", "appendix": "supplement",
    "dataset": "dataset", "data": "dataset", "数据集": "dataset", "数据": "dataset",
    "erratum": "erratum", "corrigendum": "erratum", "retraction": "erratum", "勘误": "erratum", "撤稿": "erratum",
    "report": "report", "techreport": "report", "technical_report": "report", "报告": "report", "白皮书": "report",
    "scan": "scan", "scanned": "scan", "扫描件": "scan", "image": "scan",
    "other": "other", "misc": "other", "unknown": "other", "book": "other", "book_chapter": "other", "chapter": "other",
}

TYPE_RULES = [
    ("erratum", [r"\berrat(?:um|a)\b", r"\bcorrigend(?:um|a)\b", r"\bretract(?:ion|ed)\b", "勘误", "撤稿", "更正声明"]),
    ("supplement", [r"\bsupplement(?:ary|al)?\b", r"\bsupporting\s+information\b", r"\bappendix\b", "补充材料", "补充数据", "附录"]),
    ("thesis", [r"\bthesis\b", r"\bdissertation\b", "学位论文", "毕业论文", "硕士学位", "博士学位"]),
    ("preprint", [r"\bpreprint\b", r"\barxiv\b", r"\bbiorxiv\b", r"\bmedrxiv\b", r"\bssrn\b", r"\bresearch\s+square\b",
                  "预印本", r"\bworking\s+paper\b", r"^\s*submitted\b"]),
    ("conference-paper", [r"\bproceedings\b", r"\bconference\b", r"\bworkshop\b", r"\bsymposium\b", r"\bneurips\b", r"\bicml\b",
                          r"\bcvpr\b", r"\biclr\b", r"\bacl\b", r"\bemnlp\b", "会议", "论文集"]),
    ("dataset", [r"\bdataset\b", r"\bdata\s+set\b", r"\bdata\s+repository\b", r"\bzenodo\b", r"\bdryad\b", r"\bfigshare\b", "数据集"]),
    ("report", [r"\btechnical\s+report\b", r"\btech\s+report\b", r"\bwhite\s+paper\b", "技术报告", "白皮书"]),
    ("journal-article", [r"\bjournal\b", r"\bvol\.?\s*\d+", r"\bissue\s*\d+", r"\bpp\.?\s*\d+", "期刊", "学报", r"\bissn\b"]),
]

DIR_PATTERN_DEFAULT = "{type}/{year}"
DIR_PATTERN_TOPIC = "{topic}/{type}/{year}"
TYPE_LABEL_ZH = {
    "journal-article": "期刊论文", "preprint": "预印本", "conference-paper": "会议论文", "thesis": "学位论文",
    "supplement": "补充材料", "dataset": "数据集", "erratum": "勘误/撤稿", "report": "报告", "scan": "扫描件", "other": "其他",
}

TPL_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_]+)\}")


def _text_blob(doc):
    """用于规则匹配的文本：文件名 + 标题/摘要/期刊/关键词 + 正文前 3000 字。"""
    parts = [doc.get("name") or ""]
    m = doc.get("meta") or {}
    for k in ("title", "abstract", "journal", "keywords", "type"):
        v = m.get(k)
        if isinstance(v, dict):
            parts.append(str(v.get("value") or ""))
            if isinstance(v.get("items"), list):
                parts.append(" ".join(str(x) for x in v["items"]))
    parts.append((doc.get("text") or "")[:3000])
    return "\n".join(parts)


def _match_rule(blob):
    low = blob.lower()
    for tname, pats in TYPE_RULES:
        for p in pats:
            m = re.search(p, low, re.I | re.M)
            if m:
                return tname, p, m.group(0)
    return None, None, None


def detect_type(doc):
    """返回 (doc_type, evidence dict)。顺序：显式元数据 > 文本状态（扫描件）> 规则（正文关键词）> 兜底。"""
    m = doc.get("meta") or {}
    # 1) 显式类型字段
    tmeta = m.get("type")
    if isinstance(tmeta, dict) and tmeta.get("value"):
        raw = str(tmeta["value"]).strip().lower()
        if raw in TYPE_ALIASES:
            return TYPE_ALIASES[raw], {"rule": "explicit_meta", "source": tmeta.get("source"), "quote": tmeta.get("quote"), "raw": tmeta["value"]}
        # 值里含关键词
        t2, p, hit = _match_rule(raw)
        if t2:
            return t2, {"rule": "explicit_meta_keyword", "source": tmeta.get("source"), "quote": tmeta.get("quote"), "hit": hit}
    # 2) 非文本/图像 → scan
    if doc.get("format") == "image" or doc.get("text_status") in ("no_text_layer", "encrypted", "corrupt"):
        fs = doc.get("format", "")
        return "scan", {"rule": "no_text_layer", "source": "scan:" + str(doc.get("text_status")), "quote": "format=%s, status=%s" % (fs, doc.get("text_status"))}
    # 3) 规则：先看文件名+标题（权重高），再看正文
    title_blob = (doc.get("name") or "") + "\n" + str((m.get("title") or {}).get("value") or "") + "\n" + str((m.get("journal") or {}).get("value") or "")
    tname, pat, hit = _match_rule(title_blob)
    if tname:
        return tname, {"rule": "title_or_filename_keyword", "pattern": pat, "hit": hit}
    tname, pat, hit = _match_rule((doc.get("text") or "")[:6000])
    if tname:
        return tname, {"rule": "text_keyword", "pattern": pat, "hit": hit}
    # 4) 有 DOI + 期刊 → journal-article
    if "doi" in m and "journal" in m:
        return "journal-article", {"rule": "doi_and_journal", "quote": str((m.get("journal") or {}).get("value"))[:80]}
    if "doi" in m:
        return "journal-article", {"rule": "doi_present", "quote": str((m.get("doi") or {}).get("value"))}
    return "other", {"rule": "fallback_no_signal", "quote": ""}


def normalize_categories(cat):
    """把多种词表写法归一成 [{name, keywords, aliases}]。"""
    out = []
    if not cat:
        return out
    if isinstance(cat, dict):
        for name, v in cat.items():
            if isinstance(v, list):
                out.append({"name": str(name), "keywords": [str(x) for x in v], "aliases": []})
            elif isinstance(v, dict):
                kws = v.get("keywords") or v.get("terms") or v.get("words") or []
                als = v.get("aliases") or v.get("synonyms") or []
                out.append({"name": str(v.get("name") or name), "keywords": [str(x) for x in kws], "aliases": [str(x) for x in als]})
            elif isinstance(v, str):
                out.append({"name": str(name), "keywords": [x.strip() for x in re.split(r"[,;，；/|]", v) if x.strip()], "aliases": []})
        return out
    for it in cat:
        if isinstance(it, str):
            out.append({"name": it, "keywords": [it], "aliases": []})
        elif isinstance(it, dict):
            kws = it.get("keywords") or it.get("terms") or it.get("words") or it.get("include") or []
            if isinstance(kws, str):
                kws = [x.strip() for x in re.split(r"[,;，；/|]", kws) if x.strip()]
            als = it.get("aliases") or it.get("synonyms") or []
            out.append({"name": str(it.get("name") or it.get("label") or it.get("id") or "category"),
                        "keywords": [str(x) for x in kws], "aliases": [str(x) for x in als]})
    return out


def normalize_vocab(voc):
    """标签词表归一成 [{term, aliases}]。"""
    out = []
    if not voc:
        return out
    if isinstance(voc, dict):
        for term, v in voc.items():
            als = v if isinstance(v, list) else (v.get("aliases") if isinstance(v, dict) else [])
            out.append({"term": str(term), "aliases": [str(x) for x in (als or [])]})
        return out
    for it in voc:
        if isinstance(it, str):
            out.append({"term": it, "aliases": []})
        elif isinstance(it, dict):
            out.append({"term": str(it.get("term") or it.get("name") or it.get("label")),
                        "aliases": [str(x) for x in (it.get("aliases") or it.get("synonyms") or [])]})
    return out


def detect_topic(blob, cats):
    if not cats:
        return None, None
    low = blob.lower()
    best = None
    for c in cats:
        terms = [c["name"]] + list(c.get("keywords") or []) + list(c.get("aliases") or [])
        hits = []
        for t in terms:
            t = str(t).strip()
            if len(t) < 2:
                continue
            if re.search(r"[\u4e00-\u9fff]", t):
                if t in low:
                    hits.append(t)
            else:
                if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(t.lower()), low):
                    hits.append(t)
        if hits:
            score = len(set(hits))
            if best is None or score > best[1]:
                best = (c["name"], score, sorted(set(hits))[:6])
    if best:
        return best[0], {"rule": "category_keyword", "category": best[0], "hits": best[2]}
    return None, {"rule": "no_category_hit", "category": None}


def build_tags(doc, doc_type, topic, vocab):
    """显式关键词 + 受控词表命中 + 类型/主题标签；去重、控制粒度（≤8）。"""
    tags = []
    src = {}
    m = doc.get("meta") or {}
    kw = m.get("keywords")
    if isinstance(kw, dict):
        items = kw.get("items") or []
        if not items and kw.get("value"):
            items = [x.strip() for x in re.split(r"[,;，；/|]", str(kw["value"])) if x.strip()]
        for x in items:
            t = C.norm_ws(x).lower() if x.isascii() else C.norm_ws(x)
            if t and t not in tags:
                tags.append(t)
                src[t] = "meta.keywords"
    blob = _text_blob(doc).lower()
    for v in vocab or []:
        term = v["term"]
        if not term:
            continue
        names = [term] + list(v.get("aliases") or [])
        for nm in names:
            nm = str(nm).strip()
            if len(nm) < 2:
                continue
            hit = False
            if re.search(r"[\u4e00-\u9fff]", nm):
                hit = nm in blob
            else:
                hit = bool(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(nm.lower()), blob))
            if hit:
                tt = term.lower() if term.isascii() else term
                if tt not in tags:
                    tags.append(tt)
                    src[tt] = "vocab:" + nm
                break
    # 类型标签 / 主题标签
    if doc_type and doc_type != "other":
        tt = "type:" + doc_type
        if tt not in tags:
            tags.append(tt)
            src[tt] = "rule:doc_type"
    if topic:
        tt = "topic:" + str(topic)
        if tt not in tags:
            tags.append(tt)
            src[tt] = "rule:topic"
    tags = tags[:8]
    return tags, src


def _placeholder_val(k, doc, doc_type, topic):
    m = doc.get("meta") or {}
    title = str((m.get("title") or {}).get("value") or "")
    authors = str((m.get("authors") or {}).get("value") or "")
    surname = C.first_author_surname(authors)
    year = (m.get("year") or {}).get("value")
    journal = str((m.get("journal") or {}).get("value") or "")
    doi = str((m.get("doi") or {}).get("value") or "")
    version = str((m.get("version") or {}).get("value") or "")
    stem = doc.get("name", "untitled")
    stem = stem.rsplit(".", 1)[0] if "." in stem else stem
    k = k.lower()
    if k in ("author", "first_author", "surname", "a"):
        return surname or "unknown"
    if k in ("authors", "author_list"):
        if not authors:
            return "unknown"
        parts = [p for p in re.split(r"[;；]|\band\b|&", authors) if p.strip()]
        if len(parts) > 2:
            return surname + "-etal"
        return surname or "unknown"
    if k in ("year", "date", "y"):
        return str(year) if year else "nd"
    if k in ("title", "shorttitle", "short_title", "t"):
        if title:
            return C.slug_title(title, 56)
        return C.slug_title(stem, 56)
    if k in ("venue", "journal", "j"):
        return C.slug_title(journal, 24) if journal else "novenue"
    if k in ("doi", "d"):
        return C.slug_title(doi.replace("/", "-"), 40) if doi else "nodoi"
    if k in ("version", "ver", "v"):
        return C.slug_title(version, 12) if version else ""
    if k in ("type", "doctype", "doc_type"):
        return doc_type or "other"
    if k in ("topic", "category"):
        return C.slug_title(topic, 24) if topic else "unsorted"
    if k in ("id", "doc_id"):
        return doc.get("doc_id", "D00")
    if k in ("ext", "extension"):
        return (doc.get("ext") or "bin").lower()
    if k in ("stem", "original", "orig"):
        return C.slug_title(stem, 40)
    return ""


def make_name(template, doc, doc_type, topic):
    tpl = template or "{author}-{year}-{shorttitle}"
    name = tpl
    for k in TPL_PLACEHOLDER_RE.findall(tpl):
        name = name.replace("{%s}" % k, _placeholder_val(k, doc, doc_type, topic))
    # 若模板未带扩展名占位，追加扩展名
    ext = (doc.get("ext") or "").lower()
    if ext and not tpl.lower().rstrip().endswith(".{%s}" % ext) and "{ext}" not in tpl.lower():
        if not name.lower().endswith("." + ext):
            name = name + "." + ext
    name = C.sanitize_filename(name, 120)
    return name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args()
    scan = C.read_json(os.path.join(args.work_dir, "scan.json"), None)
    res = C.load_result(args.out)
    if not isinstance(scan, dict):
        res = C.ensure_skeleton(res, res.get("case_id") or "unknown", res.get("output_contract_fields") or [])
        C.add_uncertainty(res, "U-classify-noscan", "scan.json 不存在或不可读，无法分类", "high", "跳过分类，依赖后续脚本")
        C.write_json(args.out, res)
        C.print_json({"ok": False, "error": "no scan.json"})
        return
    ctrl = scan.get("controls") or {}
    cats = normalize_categories(ctrl.get("categories"))
    vocab = normalize_vocab(ctrl.get("tag_vocabulary"))
    template = ctrl.get("naming_template") or "{author}-{year}-{shorttitle}"
    template_source = ctrl.get("naming_template_source") or "default"
    dir_pat = DIR_PATTERN_TOPIC if cats else DIR_PATTERN_DEFAULT

    docs_out = []
    used_paths = {}
    for doc in scan.get("files", []):
        dtype, tev = detect_type(doc)
        blob = _text_blob(doc)
        topic, topev = detect_topic(blob, cats)
        tags, tagsrc = build_tags(doc, dtype, topic, vocab)
        year = (doc.get("meta") or {}).get("year", {}).get("value") if isinstance((doc.get("meta") or {}).get("year"), dict) else None
        year_dir = str(year) if year else "unknown"
        tdir = doc.get("ext") and dtype
        base_dir = dir_pat.format(type=dtype, year=year_dir, topic=C.slug_title(topic, 24) if topic else "unsorted")
        new_name = make_name(template, doc, dtype, topic)
        target = "library/" + base_dir + "/" + new_name
        k = target.lower()
        if k in used_paths:
            stem, dot, ext = new_name.rpartition(".")
            n = 2
            while True:
                cand = "%s-%d.%s" % (stem, n, ext) if dot else "%s-%d" % (new_name, n)
                t2 = "library/" + base_dir + "/" + cand
                if t2.lower() not in used_paths:
                    new_name = cand
                    target = t2
                    break
                n += 1
        used_paths[target.lower()] = doc["doc_id"]
        docs_out.append({
            "doc_id": doc["doc_id"], "rel_path": doc["rel_path"], "name": doc["name"],
            "doc_type": dtype, "type_label": TYPE_LABEL_ZH.get(dtype, dtype), "type_evidence": tev,
            "topic": topic, "topic_evidence": topev,
            "year_dir": year_dir,
            "tags": tags, "tag_sources": tagsrc,
            "new_name": new_name, "target_rel": target,
            "naming": {"template": template, "template_source": template_source,
                       "fields": {"author": C.first_author_surname((doc.get("meta") or {}).get("authors", {}).get("value") if isinstance((doc.get("meta") or {}).get("authors"), dict) else ""),
                                  "year": year_dir}},
            "flags": doc.get("flags") or [],
        })

    out = {"case_id": scan.get("case_id"), "generated_at": C.now_iso(),
           "naming_template": template, "naming_template_source": template_source,
           "directory_pattern": dir_pat, "categories": cats, "tag_vocabulary": vocab,
           "types": TYPE_ENUM, "docs": docs_out}
    C.write_json(os.path.join(args.work_dir, "classify.json"), out)

    # 更新 result.json
    res = C.ensure_skeleton(res, scan.get("case_id"), scan.get("output_contract_fields") or [])
    rr = res.setdefault("result", {})
    by_type = {}
    by_year = {}
    for d in docs_out:
        by_type[d["doc_type"]] = by_type.get(d["doc_type"], 0) + 1
        by_year[d["year_dir"]] = by_year.get(d["year_dir"], 0) + 1
    rr["classification"] = {
        "by_type": by_type, "by_year": by_year,
        "types": [{"doc_id": d["doc_id"], "doc_type": d["doc_type"], "type_label": d["type_label"],
                   "evidence": d["type_evidence"], "topic": d["topic"]} for d in docs_out],
        "directory_pattern": dir_pat,
    }
    rr["tags"] = [{"doc_id": d["doc_id"], "tags": d["tags"], "sources": d["tag_sources"]} for d in docs_out]
    rr["naming"] = {"template": template, "source": template_source, "directory_pattern": dir_pat,
                    "docs": [{"doc_id": d["doc_id"], "new_name": d["new_name"], "target_rel": d["target_rel"]} for d in docs_out]}
    C.add_changelog(res, "classify", "classified %d docs; template=%s" % (len(docs_out), template))
    C.write_json(args.out, res)
    C.print_json({"ok": True, "n_docs": len(docs_out), "by_type": by_type, "template": template})


if __name__ == "__main__":
    C.run_safe(main)
