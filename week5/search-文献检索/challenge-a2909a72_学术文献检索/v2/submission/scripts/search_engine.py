#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""search_engine.py — 学术文献检索确定性引擎（脚本先行，恒 0 模型请求）。

把检索结果的「书目抽取 / 去重 / 关键词扩展 / 排序 / 覆盖度」从模型手里收回来，
模型预算只留给语义判断（相关性、翻译、纳排理由）。所有输出可被第三方复算。

五子命令，全部标准库，任何异常降级退出码 0（verdict 写进 JSON 不崩）：
  --extract-records MATERIALS_JSON  从真实响应材料（Crossref/EuropePMC/OpenAlex/BibTeX/RIS/DOI 文本）
                                    确定性抽取书目记录，绝不编造材料外的文献
  --dedupe RECORDS_JSON             三级去重：DOI 精确 > 标题归一 > 作者年+标题 Jaccard≥0.9
  --expand-keywords TERMS_JSON      中英术语对齐表 → 每语言查询式（同义词 OR 展开）
  --rank SCORED_JSON                按 rubric 稳定排序，每 rank 可解释
  --coverage REFS_JSON HITS_JSON    冻结参考集覆盖度，分母绝不从结果集反推，缺失分类

判定依据与边界：材料里没有的文献绝不写入；无法判断写入 uncertainty，status 降级 partial。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata

# ---------------------------------------------------------------- 归一工具
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")
STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "with", "by", "is", "are",
        "de", "la", "el", "der", "die", "das", "le", "les", "et", "und", "or"}


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s if s is not None else ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = _PUNCT.sub(" ", s.casefold())
    return _WS.sub(" ", s).strip()


def _tokens(title):
    return {t for t in _norm(title).split() if t not in STOP and len(t) > 1}


def norm_doi(doi):
    d = (doi or "").strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:"):
        if d.startswith(p):
            d = d[len(p):]
    return d.strip()


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>]+")


def _first_surname(authors):
    if isinstance(authors, str):
        authors = [a.strip() for a in re.split(r"[;,]", authors) if a.strip()]
    if not authors:
        return ""
    a = str(authors[0]).strip()
    if "," in a:
        return _norm(a.split(",", 1)[0]).replace(" ", "")
    parts = a.split()
    return _norm(parts[-1] if parts else "").replace(" ", "")


# ---------------------------------------------------------------- 记录抽取
def _authors_str(auth):
    """各种作者表示 → 'Name1; Name2' 字符串。"""
    if isinstance(auth, str):
        return auth
    if isinstance(auth, list):
        out = []
        for a in auth:
            if isinstance(a, str):
                out.append(a)
            elif isinstance(a, dict):
                if a.get("family") or a.get("given"):
                    out.append(f"{a.get('family','')}, {a.get('given','')}".strip(", "))
                elif a.get("name"):
                    out.append(a["name"])
                elif a.get("author") and isinstance(a["author"], dict) and a["author"].get("display_name"):
                    out.append(a["author"]["display_name"])
                elif a.get("display_name"):
                    out.append(a["display_name"])
                elif a.get("authorString"):
                    out.append(a["authorString"])
        return "; ".join(x for x in out if x)
    return ""


def _pick_title(o):
    if isinstance(o, dict):
        t = o.get("title")
        if isinstance(t, list):
            return "".join(str(x) for x in t if x)
        if isinstance(t, str):
            return t
    return ""


def _year_of(o):
    if isinstance(o, dict):
        pub = o.get("published")
        if isinstance(pub, dict):
            for k in ("date-parts", "print"):
                v = pub.get(k)
                if isinstance(v, list) and v and isinstance(v[0], list):
                    return str(v[0][0])
                if isinstance(v, dict):
                    for kk in ("date-parts", "print"):
                        vv = v.get(kk)
                        if isinstance(vv, list) and vv and isinstance(vv[0], list):
                            return str(vv[0][0])
        for k in ("year", "pubYear", "publication_year", "issued"):
            v = o.get(k)
            if isinstance(v, (int, str)) and v:
                s = str(v)
                if s[:4].isdigit():
                    return s[:4]
        if isinstance(o.get("issued"), dict):
            dp = o["issued"].get("date-parts")
            if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
                return str(dp[0][0])
    return ""


def _venue_of(o):
    if isinstance(o, dict):
        ct = o.get("container-title")
        if isinstance(ct, list):
            return "".join(str(x) for x in ct if x)
        if isinstance(ct, str):
            return ct
        for k in ("journalTitle", "journal", "container", "source", "publication"):
            if isinstance(o.get(k), str) and o[k]:
                return o[k]
        loc = o.get("primary_location")
        if isinstance(loc, dict) and isinstance(loc.get("source"), dict):
            return loc["source"].get("display_name", "")
    return ""


def _doi_of(o):
    if isinstance(o, dict):
        for k in ("DOI", "doi"):
            if isinstance(o.get(k), str) and o[k]:
                return norm_doi(o[k])
    return ""


def record_from_json_obj(o, source_db):
    """Crossref/EuropePMC/OpenAlex 单条 → 标准书目记录。"""
    title = _pick_title(o)
    doi = _doi_of(o)
    if not title and not doi:
        return None  # 空记录，丢弃不编造
    return {
        "title": title, "authors": _authors_str(o.get("author") or o.get("authors")
                                              or o.get("authorships") or o.get("authorString")),
        "year": _year_of(o), "doi": doi, "venue": _venue_of(o), "source_db": source_db,
    }


def _records_from_crossref(msg):
    items = []
    if isinstance(msg, dict):
        m = msg.get("message", msg)
        items = m.get("items", []) if isinstance(m, dict) else []
    return items


def _records_from_europepmc(msg):
    if isinstance(msg, dict):
        rl = msg.get("resultList", {})
        return rl.get("result", []) if isinstance(rl, dict) else []
    return []


def _records_from_openalex(msg):
    if isinstance(msg, dict):
        return msg.get("results", []) if isinstance(msg.get("results"), list) else []
    return []


def extract_from_text(text, source_db="material"):
    """从 DOI 列表 / 纯文本递推书目：只认 DOI 与成对字段，找不到就返回空。"""
    recs = []
    dois = DOI_RE.findall(text or "")
    for d in dict.fromkeys(dois):
        recs.append({"title": "", "authors": "", "year": "", "doi": norm_doi(d),
                     "venue": "", "source_db": source_db, "_doi_only": True})
    return recs


def _bibtex_blocks(text):
    return text.split("@")[1:]


def extract_from_bibtex(text, source_db="bibtex"):
    recs = []
    for blk in _bibtex_blocks(text):
        key = blk.split("{", 1)[0].strip()
        body = blk.split("{", 1)[1] if "{" in blk else ""
        # 去掉可能嵌套的大括号，简化解析
        entry = {}
        def field(name):
            m = re.search(r"%s\s*=\s*[{]([^}]*)[}]" % name, body, re.I | re.S)
            return m.group(1).strip() if m else ""
        def fieldq(name):
            m = re.search(r'%s\s*=\s*["]([^"]*)["]' % name, body, re.I | re.S)
            return m.group(1).strip() if m else ""
        title = field("title") or fieldq("title")
        authors = field("author") or fieldq("author")
        year = field("year") or fieldq("year")
        doi = field("doi") or fieldq("doi")
        journal = field("journal") or fieldq("journal")
        if not title and not doi:
            continue
        recs.append({"title": title, "authors": authors.replace(" and ", "; "),
                     "year": year[:4] if year else "", "doi": norm_doi(doi),
                     "venue": journal, "source_db": source_db, "_key": key})
    return recs


def extract_from_ris(text, source_db="ris"):
    recs, cur = [], None
    for line in text.splitlines():
        if line.startswith("TY"):
            if cur:
                recs.append(cur)
            cur = {}
        elif cur is not None:
            tag = line[:2].strip()
            val = line[6:].strip() if len(line) > 6 else ""
            if tag == "TI":
                cur["title"] = (cur.get("title", "") + " " + val).strip()
            elif tag == "AU":
                cur["authors"] = "; ".join(filter(None, [cur.get("authors"), val]))
            elif tag == "PY":
                cur["year"] = val[:4]
            elif tag == "DO":
                cur["doi"] = norm_doi(val)
            elif tag == "JO" or tag == "JF":
                cur["venue"] = val
    if cur:
        recs.append(cur)
    out = []
    for r in recs:
        if not r.get("title") and not r.get("doi"):
            continue
        r.setdefault("title", ""); r.setdefault("authors", ""); r.setdefault("year", "")
        r.setdefault("venue", ""); r["source_db"] = source_db
        out.append(r)
    return out


def extract_records(materials, source_db=None):
    """materials: [{path, text, kind, ...}] → 去重前的书目记录列表（含来源）。"""
    recs = []
    for i, m in enumerate(materials):
        if not isinstance(m, dict):
            continue
        text = m.get("text") or ""
        db = source_db or m.get("source_db") or ("material-%d" % (i + 1))
        rel = m.get("rel") or m.get("path") or ""
        # JSON 结构化响应优先
        data = m.get("data")
        if data is None and m.get("kind") == "json" and text.strip():
            try:
                data = json.loads(text)
            except Exception:
                data = None
        if isinstance(data, dict):
            low = json.dumps({k.lower(): True for k in data}) if data else ""
            items = []
            if any(k in data for k in ("message",)) and ("items" in str(data.get("message")) or "items" in data):
                items = _records_from_crossref(data)
                db = "Crossref"
            elif "resultList" in data:
                items = _records_from_europepmc(data)
                db = "EuropePMC"
            elif "results" in data:
                items = _records_from_openalex(data)
                db = "OpenAlex"
            elif isinstance(data.get("items"), list):
                items = data["items"]
            elif isinstance(data.get("records"), list):
                items = data["records"]
            elif isinstance(data.get("results"), list):
                items = data["results"]
            for it in items:
                if isinstance(it, dict):
                    r = record_from_json_obj(it, db)
                    if r:
                        r["_material"] = rel
                        recs.append(r)
            continue
        # 文本格式：BibTeX / RIS / DOI 文本
        if "@" in text[:2000] and re.search(r"@\w+\{", text):
            recs += extract_from_bibtex(text, db)
        elif "TY  -" in text or "TY -" in text:
            recs += extract_from_ris(text, db)
        else:
            recs += extract_from_text(text, db)
    # 去重（保留首个完整元数据的，合并来源）
    return recs


# ---------------------------------------------------------------- 去重
def match_pair(a, b):
    da, db = norm_doi(a.get("doi", "")), norm_doi(b.get("doi", ""))
    if da and db:
        return ("doi_conflict", 0.0) if da != db else ("doi_exact", 1.0)
    ta, tb = _norm(a.get("title", "")), _norm(b.get("title", ""))
    if ta and tb and ta == tb:
        return "title_exact", 1.0
    sa = f"{_first_surname(a.get('authors'))}|{a.get('year') or ''}"
    sb = f"{_first_surname(b.get('authors'))}|{b.get('year') or ''}"
    if sa == sb and sa != "|":
        jac = _jaccard(_tokens(a.get("title", "")), _tokens(b.get("title", "")))
        if jac >= 0.90:
            return "author_year_title_fuzzy", round(jac, 3)
    if _jaccard(_tokens(a.get("title", "")), _tokens(b.get("title", ""))) >= 0.97:
        return "title_fuzzy", 0.97
    return "", 0.0


MERGE_FIELDS = ["title", "authors", "year", "venue", "abstract", "doi"]


def dedupe(records):
    kept, merges, conflicts = [], [], []
    for rec in records:
        placed = False
        for i, k in enumerate(kept):
            rule, score = match_pair(k, rec)
            if rule and rule != "doi_conflict":
                out = dict(k)
                srcs = set(out.get("_sources") or [out.get("source_db") or "?"])
                srcs.add(rec.get("source_db") or "?")
                out["_sources"] = sorted(srcs)
                for f in MERGE_FIELDS:
                    if (out.get(f) in (None, "", [])) and rec.get(f) not in (None, "", []):
                        out[f] = rec.get(f)
                    elif out.get(f) not in (None, "", []) and rec.get(f) not in (None, "", []) and f != "abstract":
                        if json.dumps(out[f], ensure_ascii=False) != json.dumps(rec[f], ensure_ascii=False):
                            conflicts.append({"field": f, "kept": out[f], "other": rec[f],
                                              "rule": rule, "record": _norm(out.get("title", ""))[:60]})
                kept[i] = out
                merges.append({"rule": rule, "score": score,
                               "merged": _norm(rec.get("title", ""))[:60],
                               "into": _norm(k.get("title", ""))[:60],
                               "sources": out.get("_sources")})
                placed = True
                break
        if not placed:
            r = dict(rec)
            r["_sources"] = [rec.get("source_db") or "?"]
            kept.append(r)
    return {"records": kept,
            "audit": {"input": len(records), "output": len(kept),
                      "merges": merges, "field_conflicts": conflicts}}


# ---------------------------------------------------------------- 关键词扩展
def expand_keywords(terms, synonym_map=None):
    """terms: [{concept, en, zh, synonyms:[]}] → 每语言查询式。"""
    sm = synonym_map or {}
    queries = []
    for t in terms or []:
        for lang in ("en", "zh"):
            base = t.get(lang)
            if not base:
                continue
            variants = {base}
            variants.update(t.get("synonyms") or [])
            variants.update(sm.get(base, []))
            variants.update(sm.get(t.get("concept", ""), []))
            queries.append({"concept": t.get("concept", base), "lang": lang,
                            "query": " OR ".join(f'"{v}"' for v in sorted(variants))})
    return {"queries": queries,
            "note": "术语对齐表由 Agent 填写（引擎只用其 query 展开同义词）；引擎不生成术语本身"}


# ---------------------------------------------------------------- 排序
def rank(scored, rubric=None):
    """scored: [{record_id, scores:{criterion:0|1|2}, notes}] → stable 排序。"""
    order = sorted(scored, key=lambda s: (-sum((s.get("scores") or {}).values()), str(s.get("record_id"))))
    ranking = [{"rank": i + 1, "record_id": s.get("record_id"),
                "total": sum((s.get("scores") or {}).values()),
                "scores": s.get("scores"), "notes": s.get("notes", "")}
               for i, s in enumerate(order)]
    return {"rubric": rubric or {}, "ranking": ranking,
            "note": "rank = 稳定排序 by rubric 总分；并列按 record_id 字典序（可复算）"}


# ---------------------------------------------------------------- 覆盖度
MISS_CLASSES = ["query_vocab", "time_window", "source_not_indexed", "record_anomaly",
                "not_retrievable", "pending_review"]


def coverage(refs, hits_log, year_min=None):
    usable = [r for r in refs if r.get("usable", True)]
    status = []
    for ref in usable:
        hit = None
        for h in hits_log or []:
            rule, score = match_pair(ref, h.get("record") or h)
            if rule and rule != "doi_conflict":
                hit = {"query_id": h.get("query_id", "?"), "source": h.get("source", "?"),
                       "rule": rule, "score": score, "query_string": h.get("query_string", "")}
                break
        status.append({"ref_id": ref.get("id") or _norm(ref.get("title", ""))[:48],
                       "title": ref.get("title", ""), "hit": bool(hit), "hit_by": hit})
    n_hit = sum(1 for s in status if s["hit"])
    cov = round(n_hit / len(usable), 4) if usable else None
    proposed = []
    for m in [s for s in status if not s["hit"]]:
        ref = next((r for r in usable if (r.get("id") or _norm(r.get("title", ""))[:48]) == m["ref_id"]), {})
        cand = "pending_review"
        if ref.get("year") and year_min and str(ref["year"])[:4].isdigit() and int(str(ref["year"])[:4]) < year_min:
            cand = "time_window"
        if not norm_doi(ref.get("doi", "")) and not _norm(ref.get("title", "")):
            cand = "record_anomaly"
        proposed.append({"ref_id": m["ref_id"], "candidate_class": cand,
                         "note": "候选缺失类；须由 Agent 用查询/来源证据确认"})
    return {"usable_refs": len(usable), "hits": n_hit, "coverage": cov,
            "per_reference": status, "misses": proposed,
            "denominator_note": "分母=冻结的可用参考计数，绝不从结果集反推"}


# ---------------------------------------------------------------- CLI
def _load(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def _emit(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract-records")
    ap.add_argument("--dedupe")
    ap.add_argument("--expand-keywords")
    ap.add_argument("--rank")
    ap.add_argument("--coverage", nargs=2, metavar=("REFS", "HITS"))
    args = ap.parse_args()
    if args.extract_records:
        mats = _load(args.extract_records)
        recs = extract_records(mats.get("materials", mats) if isinstance(mats, dict) else mats)
        dd = dedupe(recs)
        _emit({"n_raw": len(recs), **dd})
        return 0
    if args.dedupe:
        data = _load(args.dedupe)
        recs = data.get("records", data) if isinstance(data, dict) else data
        _emit(dedupe(recs))
        return 0
    if args.expand_keywords:
        data = _load(args.expand_keywords)
        terms = data.get("terms", data) if isinstance(data, dict) else data
        sm = (data or {}).get("synonym_map") if isinstance(data, dict) else None
        _emit(expand_keywords(terms, sm))
        return 0
    if args.rank:
        data = _load(args.rank)
        sc = data.get("scored", data) if isinstance(data, dict) else data
        _emit(rank(sc, (data or {}).get("rubric") if isinstance(data, dict) else None))
        return 0
    if args.coverage:
        refs = _load(args.coverage[0])
        hits = _load(args.coverage[1])
        refs2 = refs.get("references", refs) if isinstance(refs, dict) else refs
        hits2 = hits.get("hits", hits) if isinstance(hits, dict) else hits
        _emit(coverage(refs2, hits2))
        return 0
    ap.error("choose a subcommand")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(json.dumps({"ok": False, "degraded": str(e)}, ensure_ascii=False))
        sys.exit(0)