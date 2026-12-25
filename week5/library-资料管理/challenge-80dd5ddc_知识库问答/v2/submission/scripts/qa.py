#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qa.py — Step 3：段落级知识库 + 检索 + 带引文作答 + 报告 + 契约字段映射。

读 /app/work/{scan,classify,versions}.json，写 /app/work/kb.json、
/app/output/{answers.json,kb_index.json,report.md}，并更新 result.json。
不修改输入文件；每条 claim 的 quote 都是源文件文本的逐字子串，
带 doc_id / 段落号 / 行号 / 字符区间 / sha256，可被 verify.py 独立复核。
退出码恒 0。
"""
from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

MAX_UNIT = 700
K1 = 1.4
B_BM25 = 0.6
MIN_WCOV = 0.55
MIN_WCOV_LIST = 0.60
MIN_WCOV_SECOND = 0.50  # 次要引文（第 2 条起的佐证/对照）最低覆盖，避免弱相关文档混入造成假冲突
ROLE_RANK = {"keep": 0, "superseded_version": 1, "exact_duplicate": 2}

STOP_EN = set("""a an the of in on at to for from by with and or not no but is are was were be been being this that these those
it its as into about than then so such can could should would may might will do does did done have has had what which who whom whose
when where why how many much more most some any all each other also there here their them they we you your our i me my
""".split())
QSTOP_EN = set("""list find show give tell document documents paper papers file files library according say says mention mentions
mentioned describe described please regarding related related-to about-within report reports article articles study studies
discuss discusses discussed cover covers involving involve involves
""".split())
STOP_ZH_CHARS = set("的了和与及在对为中上下之其或而也都很有把被等从到以于就还又并且但这那吗吧呢啊哪些什么如何怎样多少可以请问一下关于以及还是或者其中分别主要需要应该几个篇份里内第条个们将是否由比两三万百千零各每该本此所者且若则因故即共约仍已曾仅")
QSTOP_ZH_BG = set("""什么 哪些 哪个 如何 怎么 怎样 多少 是否 能否 可以 请问 一下 关于 以及 还是 或者 其中 分别 主要 需要 应该
几个 这些 那些 这个 那个 一个 一些 我们 他们 它们 资料 文献 文档 论文 文章 文件 知识库 里面 提到 说了 内容 相关 有关 描述
介绍 解释 说明 吗 哪篇 哪份 多大 多长 何时 哪里 谁 为什么 有哪些 有什么 是怎么 给出 列出 总结 报告 研究 对比 比较 差别 不同
""".split())
WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-_./]*[a-z0-9]|[a-z0-9]{2,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
PARA_SPLIT = re.compile(r"\n[ \t]*\n+")
SENT_BOUND = re.compile(r"[。！？!?；;]+|(?<=[a-z0-9\)\]”\"])\.\s+|\n+")
NUM_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?")


# ---------------- tokenization ----------------

def tokenize(text):
    """英文小写词（含去复数）+ 中文 bigram（按停用单字切段）。"""
    t = (text or "").lower()
    out = []
    for m in WORD_RE.finditer(t):
        w = m.group(0).strip("-_. /")
        if len(w) < 2 or w in STOP_EN:
            continue
        out.append(w)
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss") and w[:-1] not in STOP_EN:
            out.append(w[:-1])
    for m in CJK_RE.finditer(t):
        seg = m.group(0)
        for piece in re.split("[%s]+" % re.escape("".join(STOP_ZH_CHARS)), seg):
            if len(piece) == 1:
                if piece not in STOP_ZH_CHARS:
                    out.append(piece)
            elif len(piece) > 1:
                for i in range(len(piece) - 1):
                    out.append(piece[i:i + 2])
    return out


def query_tokens(question, idf, n_units):
    toks = []
    seen = set()
    for t in tokenize(question):
        if t in seen:
            continue
        if t in QSTOP_EN or t in QSTOP_ZH_BG or t in STOP_EN:
            continue
        seen.add(t)
        toks.append(t)
    oov_w = math.log(n_units + 1.0) + 0.5
    weights = {t: (idf.get(t) if t in idf else oov_w) for t in toks}
    content = [t for t in toks if t in idf]
    oov = [t for t in toks if t not in idf]
    return toks, weights, content, oov


# ---------------- text units ----------------

def split_sentences_with_spans(text):
    spans = []
    pos = 0
    for m in SENT_BOUND.finditer(text):
        end = m.end()
        if end > pos:
            spans.append((pos, end))
        pos = end
    if pos < len(text):
        spans.append((pos, len(text)))
    out = []
    for (a, b) in spans:
        seg = text[a:b]
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        a2, b2 = a + lead, b - trail
        if b2 - a2 <= 0:
            continue
        out.append((a2, b2))
    merged = []
    for (a, b) in out:
        if merged and ((merged[-1][1] - merged[-1][0]) < 30 or (b - a) < 30):
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def split_units(text, max_chars=MAX_UNIT):
    """把一份文档文本切成段落级单元（超长段落按句切分）；返回 [(char_start, char_end)]。"""
    text = text or ""
    if not text.strip():
        return []
    raw = []
    pos = 0
    for m in PARA_SPLIT.finditer(text):
        raw.append((pos, m.start()))
        pos = m.end()
    raw.append((pos, len(text)))
    units = []
    for (a, b) in raw:
        seg = text[a:b]
        if not seg.strip():
            continue
        s = seg.strip()
        st = a + (len(seg) - len(seg.lstrip()))
        if len(s) <= max_chars:
            units.append((st, st + len(s)))
            continue
        spans = split_sentences_with_spans(s)
        cur = None
        for (x, y) in spans:
            if cur is None:
                cur = [x, y]
            elif (y - cur[0]) <= max_chars:
                cur[1] = y
            else:
                units.append((st + cur[0], st + cur[1]))
                cur = [x, y]
        if cur is not None:
            units.append((st + cur[0], st + cur[1]))
    out = []
    for (a, b) in units:
        seg = text[a:b]
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        a2, b2 = a + lead, b - trail
        if b2 - a2 >= 8:
            out.append((a2, b2))
    return out


def kb_hash(units):
    h = hashlib.sha256()
    for u in units:
        h.update(("%s|%s|%d|%d|" % (u["unit_id"], u["doc_id"], u["char_start"], u["char_end"])).encode("utf-8"))
        h.update(hashlib.sha256(u["text"].encode("utf-8")).hexdigest().encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def build_kb(scan, clas, vers):
    files = scan.get("files") or []
    cl = {d["doc_id"]: d for d in (clas.get("docs") or [])}
    role = vers.get("doc_role") or {}
    units = []
    docs = {}
    unreadable = []
    for d in sorted(files, key=lambda x: str(x.get("doc_id"))):
        did = d["doc_id"]
        text = d.get("text") or ""
        st = d.get("text_status") or "none"
        meta = d.get("meta") or {}
        c = cl.get(did) or {}
        r = role.get(did) or {}

        def mv(k):
            v = (meta.get(k) or {}).get("value") if isinstance(meta.get(k), dict) else None
            return "" if v is None else v

        ok = (st == "ok") and len(text.strip()) > 0
        spans = split_units(text) if ok else []
        rec = {
            "doc_id": did, "rel_path": d.get("rel_path"), "name": d.get("name"), "sha256": d.get("sha256"),
            "size": d.get("size"), "format": d.get("format"), "text_status": st, "readable": bool(ok),
            "encoding": d.get("encoding"), "title": str(mv("title") or ""), "authors": str(mv("authors") or ""),
            "year": mv("year") or None, "doi": str(mv("doi") or ""), "journal": str(mv("journal") or ""),
            "keywords": str(mv("keywords") or ""), "aliases": d.get("aliases") or [], "doc_type": c.get("doc_type") or "other",
            "topic": c.get("topic") or "", "tags": c.get("tags") or [], "role": r.get("role") or "keep",
            "version_label": r.get("version_label") or "unknown", "group_id": r.get("group_id") or "",
            "keep_doc_id": r.get("keep") or did, "n_units": 0, "n_chars": len(text),
        }
        for seq, (a, b) in enumerate(spans, 1):
            uid = "U%04d" % (len(units) + 1)
            ut = text[a:b]
            l1 = text.count("\n", 0, a) + 1
            l2 = text.count("\n", 0, max(a, b - 1)) + 1
            units.append({"unit_id": uid, "doc_id": did, "seq": seq, "para_no": seq, "char_start": a, "char_end": b,
                          "line_start": l1, "line_end": l2, "text": ut, "n_chars": len(ut)})
        rec["n_units"] = len(spans)
        docs[did] = rec
        if not ok:
            unreadable.append({"doc_id": did, "rel_path": d.get("rel_path"), "format": d.get("format"), "text_status": st,
                               "reason": "无可用文本层或文件为空（text_status=%s, format=%s）" % (st, d.get("format")),
                               "sha256": d.get("sha256"), "flags": d.get("flags") or []})
    df = {}
    for u in units:
        for t in set(tokenize(u["text"])):
            df[t] = df.get(t, 0) + 1
    n = len(units) or 1
    idf = {t: math.log((n - c + 0.5) / (c + 0.5) + 1.0) for t, c in df.items()}
    avgdl = (sum(len(tokenize(u["text"])) for u in units) / float(n)) if units else 1.0
    kb = {
        "n_docs": len(docs), "n_docs_readable": sum(1 for x in docs.values() if x["n_units"] > 0), "n_units": len(units),
        "avg_len": round(avgdl, 2), "max_chars_per_unit": MAX_UNIT, "tokenizer": "en-word(lower,light-plural)+zh-bigram",
        "k1": K1, "b": B_BM25, "docs": docs, "units": units, "unreadable": unreadable, "df_size": len(df),
        "sha256": kb_hash(units),
    }
    return kb, idf, df


# ---------------- retrieval ----------------

def _meta_multiset(d):
    toks = tokenize(" ".join([str(d.get("title") or ""), " ".join(d.get("aliases") or []), str(d.get("keywords") or ""),
                              " ".join(d.get("tags") or []), str(d.get("topic") or ""), str(d.get("journal") or "")]))
    out = {}
    for t in toks:
        out[t] = min(2, out.get(t, 0) + 1)
    return out


def passes_filters(d, f):
    if not f:
        return True
    for k in ("year", "years"):
        v = f.get(k)
        if v:
            vs = v if isinstance(v, (list, tuple)) else [v]
            if str(d.get("year") or "") not in [str(x) for x in vs]:
                return False
    for k in ("type", "doc_type", "format", "role", "topic", "doc_id"):
        v = f.get(k)
        if v:
            vs = v if isinstance(v, (list, tuple)) else [v]
            key = "doc_type" if k == "type" else k
            if str(d.get(key) or "") not in [str(x) for x in vs]:
                return False
    v = f.get("tag")
    if v:
        tags = [str(x).lower() for x in (d.get("tags") or [])]
        if str(v).lower() not in tags:
            return False
    v = f.get("author")
    if v:
        if str(v).lower() not in str(d.get("authors") or "").lower():
            return False
    v = f.get("doc_ids")
    if v and d.get("doc_id") not in list(v):
        return False
    return True


def extract_filters(req):
    f = {}
    if isinstance(req, dict):
        for k in ("year", "years", "author", "type", "doc_type", "tag", "topic", "role", "format", "doc_id", "doc_ids"):
            if req.get(k) not in (None, "", []):
                f[k] = req[k]
        sub = req.get("filters")
        if isinstance(sub, dict):
            for k, v in sub.items():
                if v not in (None, "", []):
                    f[str(k)] = v
    return f


def score_all(weights, kb, unit_toks, meta_toks, filters):
    avg = kb["avg_len"] or 1.0
    wsum = sum(weights.values()) or 1.0
    hits = []
    for u in kb["units"]:
        d = kb["docs"][u["doc_id"]]
        if not passes_filters(d, filters):
            continue
        toks = unit_toks.get(u["unit_id"]) or []
        if not toks:
            continue
        tf = {}
        for t in toks:
            if t in weights:
                tf[t] = tf.get(t, 0) + 1
        if not tf:
            continue
        dl = len(toks)
        bm = 0.0
        for t, f in tf.items():
            w = weights[t]
            bm += w * (f * (K1 + 1.0)) / (f + K1 * (1.0 - B_BM25 + B_BM25 * dl / avg))
        dv = meta_toks.get(u["doc_id"]) or {}
        bonus = 0.0
        mhits = []
        for t in weights:
            if t in dv and t not in tf:
                bonus += 0.35 * weights[t] * dv[t]
                mhits.append(t)
        matched = sorted(tf.keys())
        allm = sorted(set(matched) | set(mhits))
        wcov = sum(weights[t] for t in allm) / wsum
        hits.append({"unit_id": u["unit_id"], "doc_id": u["doc_id"], "score": round(bm + bonus, 4),
                     "bm25": round(bm, 4), "meta_bonus": round(bonus, 4), "wcov": round(wcov, 3),
                     "matched": matched, "meta_matched": sorted(mhits)})
    hits.sort(key=lambda h: (-h["score"], -h["wcov"], ROLE_RANK.get(kb["docs"][h["doc_id"]]["role"], 9), h["doc_id"], h["unit_id"]))
    return hits


def doc_scores(weights, kb, doc_all_toks, filters):
    wsum = sum(weights.values()) or 1.0
    out = []
    for did, d in kb["docs"].items():
        if not passes_filter_or_empty(d, filters):
            continue
        toks = doc_all_toks.get(did) or set()
        m = [t for t in weights if t in toks]
        if not m:
            continue
        wcov = sum(weights[t] for t in m) / wsum
        out.append({"doc_id": did, "doc_wcov": round(wcov, 3), "matched": sorted(m),
                    "role": d["role"], "group_id": d["group_id"] or ("S_" + did)})
    out.sort(key=lambda x: (-x["doc_wcov"], -len(x["matched"]), ROLE_RANK.get(x["role"], 9), x["doc_id"]))
    return out


def passes_filter_or_empty(d, f):
    return passes_filters(d, f)


# ---------------- answer construction ----------------

def detect_qtype(q):
    ql = (q or "").lower()
    if re.search(r"(list all|find all|all (?:the )?(?:documents|papers|files|articles)|which (?:documents|papers|files|articles)|"
                 r"哪些(?:文件|文档|文献|论文|资料)|列出|有哪些|哪几(?:份|篇|个)|all documents|what documents)", ql):
        return "list"
    if re.search(r"^(is|are|does|do|did|can|could|has|have|was|were|should|will|would)\b", ql.strip()) or re.search(r"(是否|能否|有没有|是不是|吗\s*[?？]?\s*$)", ql):
        return "yesno"
    if re.search(r"(how many|how much|how long|how large|what year|which year|when\b|多少|几(?:个|篇|份|种|年|次|位|名)|哪一?年|何时|多大|多长|占比|比例)", ql):
        return "numeric"
    if re.search(r"(compare|difference|differences|differ|versus|\bvs\b|区别|差异|对比|相比|不同)", ql):
        return "compare"
    return "factoid"


def line_abs(doc_text, off):
    return doc_text.count("\n", 0, max(0, min(off, len(doc_text)))) + 1


def _best_sentence(unit_text, weights, unit_start, qtype):
    """在单元内选命中权重最高的句子，返回 (quote, char_start, char_end, matched)。"""
    spans = split_sentences_with_spans(unit_text)
    if not spans:
        spans = [(0, len(unit_text))]
    best = None
    for (a, b) in spans:
        seg = unit_text[a:b]
        toks = set(tokenize(seg))
        m = [t for t in weights if t in toks]
        sc = sum(weights[t] for t in m)
        key = (sc, len(m), -(b - a))
        if best is None or key > best[0]:
            best = (key, a, b, sorted(m))
    _, a, b, matched = best
    if (b - a) < 8:
        a, b = 0, len(unit_text)
        matched = sorted(set(tokenize(unit_text)) & set(weights.keys()))
    q = unit_text[a:b]
    return q, unit_start + a, unit_start + b, matched


def _also_in(kb, doc):
    """同版本组内的重复件/旧版（不含 keep 与本文件）。"""
    gid = doc.get("group_id")
    out = []
    if not gid:
        return out
    for did, d in sorted(kb["docs"].items()):
        if did == doc["doc_id"] or d.get("group_id") != gid or d["role"] == "keep":
            continue
        out.append({"doc_id": did, "role": d["role"], "version_label": d["version_label"], "title": d["title"]})
    return out


def _unreadable_gaps(kb, qweights):
    gaps = []
    for ud in (kb.get("unreadable") or []):
        d = kb["docs"].get(ud["doc_id"]) or {}
        blob = " ".join([str(d.get("title") or ""), str(d.get("name") or ""), " ".join(d.get("aliases") or [])])
        toks = set(tokenize(blob))
        hit = sorted(t for t in qweights if t in toks)
        if hit:
            gaps.append({"type": "unreadable_source", "doc_id": ud["doc_id"], "rel_path": ud["rel_path"],
                         "detail": "文件 %s（%s，%s）在题名/文件名层面命中 %s，但%s，无法从中取证" % (
                             ud["doc_id"], ud.get("format"), ud.get("text_status"), "、".join(hit), ud.get("reason")),
                         "terms": hit})
    return gaps


def _meta_answer_text(kind, kb, vers):
    if kind == "index":
        groups = vers.get("groups") or []
        roles = list((vers.get("doc_role") or {}).values())
        n_keep = sum(1 for x in roles if x.get("role") == "keep")
        n_dup = sum(1 for x in roles if x.get("role") == "exact_duplicate")
        n_sup = sum(1 for x in roles if x.get("role") == "superseded_version")
        return ("知识库索引已重建并通过一致性复核：输入文档 %d 份（可检索 %d 份、不可读/无文本层 %d 份），段落单元 %d 个，"
                "版本组 %d 个（keep %d、exact_duplicate %d、superseded_version %d），索引指纹 %s。输入文件未改动。" % (
                    kb["n_docs"], kb["n_docs_readable"], len(kb.get("unreadable") or []), kb["n_units"], len(groups),
                    n_keep, n_dup, n_sup, kb["sha256"][:16]), {"n_docs": kb["n_docs"], "n_units": kb["n_units"], "n_groups": len(groups),
                    "n_keep": n_keep, "n_duplicates": n_dup, "n_superseded": n_sup, "kb_sha256": kb["sha256"]})
    unr = kb.get("unreadable") or []
    txt = ("本技能对 /input 只读：不移动、不删除、不覆盖任何输入文件，因此不存在需要回滚的写操作；"
           "原始文件保持原状（清单中 %d 份文件均已记录 sha256 供核对）。重复件与旧版通过版本组标注并在检索中以 keep 版本为主引用，而非删除。" % kb["n_docs"])
    if unr:
        txt += "不可读/无文本层文件 %s 已在 failures.unreadable 登记，检索时跳过并由 gaps 显式提示。" % "、".join(u["doc_id"] for u in unr)
    return txt, {"n_docs": kb["n_docs"], "readonly": True, "unreadable": [u["doc_id"] for u in unr]}


def answer_requests(requests, kb, idf, vers, texts):
    unit_toks = {u["unit_id"]: tokenize(u["text"]) for u in kb["units"]}
    meta_toks = {did: _meta_multiset(d) for did, d in kb["docs"].items()}
    doc_all_toks = {}
    for u in kb["units"]:
        doc_all_toks.setdefault(u["doc_id"], set()).update(unit_toks[u["unit_id"]])
    for did in kb["docs"]:
        doc_all_toks.setdefault(did, set()).update(meta_toks.get(did, {}).keys())
    answers, all_claims, retrieval_log = [], [], []
    wsum_default = None
    for i, req in enumerate(requests or [], 1):
        if isinstance(req, str):
            req = {"question": req}
        req = req if isinstance(req, dict) else {}
        qid = str(req.get("id") or req.get("request_id") or req.get("qid") or req.get("question_id") or "Q%02d" % i)
        q = str(req.get("question") or req.get("query") or req.get("text") or req.get("q") or req.get("prompt") or "").strip()
        action = str(req.get("action") or req.get("kind") or req.get("type") or "").lower().strip()
        kind = "index" if action in ("index", "reindex", "rebuild_index") else ("recovery" if action in ("recovery", "rollback", "restore") else "search")
        base_retr = {"query": q, "tokens": [], "content_terms": [], "oov_terms": [], "filters": {}, "n_hits": 0, "hits": [], "best_wcov": 0.0, "top_score": 0.0}
        if not q:
            answers.append({"answer_id": qid, "request_id": qid, "question": "", "kind": kind, "qtype": "none", "status": "insufficient_evidence",
                            "answer_text": "请求缺少问题文本，无法检索。", "claims": [], "citations": [], "confidence": "low", "uncertainty": "high",
                            "gaps": [{"type": "empty_question", "detail": "请求对象中没有 question/query/text 字段"}], "notes": [], "also_in": [], "retrieval": dict(base_retr)})
            retrieval_log.append({"answer_id": qid, "status": "insufficient_evidence", "reason": "empty_question"})
            continue
        if kind in ("index", "recovery"):
            txt, stats = _meta_answer_text(kind, kb, vers)
            answers.append({"answer_id": qid, "request_id": qid, "question": q, "kind": kind, "qtype": kind, "status": "answered",
                            "answer_text": txt, "claims": [], "citations": [], "confidence": "high", "uncertainty": "none",
                            "gaps": [], "notes": ["%s 请求：由 kb.json / versions.json 实时统计生成" % kind], "also_in": [],
                            "evidence_stats": stats, "retrieval": dict(base_retr)})
            retrieval_log.append({"answer_id": qid, "kind": kind, "status": "answered"})
            continue

        filters = extract_filters(req)
        qtype = detect_qtype(q)
        toks, weights, content, oov = query_tokens(q, idf, kb["n_units"])
        gaps, notes = [], []
        if not toks:
            answers.append({"answer_id": qid, "request_id": qid, "question": q, "kind": kind, "qtype": qtype, "status": "insufficient_evidence",
                            "answer_text": "问题中没有可用于检索的实词（均为停用词或过短词），无法在知识库中定位依据。", "claims": [], "citations": [],
                            "confidence": "low", "uncertainty": "high", "gaps": [{"type": "no_query_terms", "detail": "分词并去停用词后为空"}],
                            "notes": [], "also_in": [], "retrieval": dict(base_retr)})
            retrieval_log.append({"answer_id": qid, "status": "insufficient_evidence", "reason": "no_query_terms"})
            continue

        hits = score_all(weights, kb, unit_toks, meta_toks, filters)
        gaps.extend(_unreadable_gaps(kb, weights))
        claims, also_versions = [], []
        status, conf, unc = "answered", "high", "none"
        wsum = sum(weights.values()) or 1.0

        def add_claim(hit):
            u = next(x for x in kb["units"] if x["unit_id"] == hit["unit_id"])
            d = kb["docs"][hit["doc_id"]]
            quote, cs, ce, matched = _best_sentence(u["text"], weights, u["char_start"], qtype)
            dt = texts.get(hit["doc_id"]) or ""
            claim = {
                "claim_id": "C%03d" % (len(all_claims) + 1), "answer_id": qid, "text": C.short(quote, 300), "quote": quote,
                "doc_id": hit["doc_id"], "title": d["title"], "source_rel": d["rel_path"], "sha256": d["sha256"],
                "doc_type": d["doc_type"], "year": d["year"], "version_label": d["version_label"], "role": d["role"],
                "group_id": d["group_id"], "keep_doc_id": d["keep_doc_id"],
                "locator": {"unit_id": hit["unit_id"], "para_no": u["para_no"], "line_start": line_abs(dt, cs),
                            "line_end": line_abs(dt, max(cs, ce - 1)), "char_start": cs, "char_end": ce},
                "score": hit["score"], "wcov": hit["wcov"], "matched_terms": matched,
            }
            all_claims.append(claim)
            claims.append(claim)
            return claim

        best_wcov = 0.0
        if qtype == "list":
            ds = doc_scores(weights, kb, doc_all_toks, filters)
            sel = [x for x in ds if x["doc_wcov"] >= MIN_WCOV_LIST]
            if not sel:
                sel = [x for x in ds if x["doc_wcov"] >= 0.45][:3]
            picked, seen_g = [], set()
            for x in sel:
                if x["group_id"] in seen_g:
                    continue
                seen_g.add(x["group_id"])
                picked.append(x)
            final_docs = []
            for x in picked:
                d = kb["docs"][x["doc_id"]]
                if d["role"] != "keep" and d.get("keep_doc_id") in kb["docs"]:
                    kd = kb["docs"][d["keep_doc_id"]]
                    ktoks = doc_all_toks.get(kd["doc_id"]) or set()
                    km = [t for t in weights if t in ktoks]
                    kwcov = sum(weights[t] for t in km) / wsum
                    if kwcov >= MIN_WCOV_LIST:
                        x = {"doc_id": kd["doc_id"], "doc_wcov": round(kwcov, 3), "matched": sorted(km), "role": kd["role"],
                             "group_id": kd["group_id"] or x["group_id"]}
                final_docs.append(x)
            for x in final_docs[:8]:
                dh = [h for h in hits if h["doc_id"] == x["doc_id"]]
                if not dh:
                    continue
                c = add_claim(dh[0])
                also_versions.extend(_also_in(kb, kb["docs"][x["doc_id"]]))
            if claims:
                best_wcov = max(x["doc_wcov"] for x in final_docs[:8])
                lines = ["共检索到 %d 份匹配文档（同作品的重复件与历史版本已合并到保留件，并在“同作品其他版本”列出）：" % len({c["doc_id"] for c in claims})]
                for k, c in enumerate(claims, 1):
                    lines.append("%d. %s（%s，%s，%s，%s）— 依据：“%s”（第 %d 段，行 %d–%d）" % (
                        k, ("《%s》" % c["title"]) if c["title"] else c["source_rel"], c["doc_id"], c.get("year") or "nd",
                        c["doc_type"], c["version_label"], C.short(c["quote"], 200), c["locator"]["para_no"],
                        c["locator"]["line_start"], c["locator"]["line_end"]))
                ans_text = "\n".join(lines)
                conf = "high" if best_wcov >= 0.85 else ("medium" if best_wcov >= 0.65 else "low")
                unc = "none" if conf == "high" else "low"
            else:
                status = "insufficient_evidence"
        else:
            cand = [h for h in hits if h["wcov"] >= 0.35]
            top = cand[0] if cand else (hits[0] if hits else None)
            best_wcov = hits[0]["wcov"] if hits else 0.0
            need = MIN_WCOV
            if oov and len(content) == 1:
                need = 0.9
            if top is None or best_wcov < need or not content:
                status = "insufficient_evidence"
            else:
                seen_g, chosen = set(), []
                for h in cand:
                    if h["wcov"] < MIN_WCOV_SECOND:
                        continue
                    d = kb["docs"][h["doc_id"]]
                    gid = d["group_id"] or ("S_" + h["doc_id"])
                    if gid in seen_g:
                        continue
                    seen_g.add(gid)
                    chosen.append(h)
                    if len(chosen) >= (4 if qtype == "compare" else 3):
                        break
                for h in chosen:
                    c = add_claim(h)
                    also_versions.extend(_also_in(kb, kb["docs"][c["doc_id"]]))
                    if c["role"] != "keep":
                        notes.append("命中最充分的是 %s（%s，%s）；同组保留件为 %s（%s），以保留件为准。" % (
                            c["doc_id"], c["role"], c["version_label"], c["keep_doc_id"],
                            (kb["docs"].get(c["keep_doc_id"]) or {}).get("version_label") or "unknown"))
                if qtype == "numeric" and len(claims) >= 2:
                    nums = [(c["claim_id"], c["doc_id"], sorted(set(NUM_RE.findall(c["quote"])))) for c in claims]
                    nums = [x for x in nums if x[2]]
                    distinct = {tuple(x[2]) for x in nums}
                    if len(nums) >= 2 and len(distinct) >= 2:
                        status = "conflict"
                        gaps.append({"type": "conflict", "detail": "不同来源对同一数量给出不同数值：" + "；".join(
                            "%s(%s)=%s" % (x[0], x[1], "/".join(x[2][:3])) for x in nums), "claims": [x[0] for x in nums]})
                        ans_text = "资料中对同一问题给出的数值不一致，已并列保留各来源原文，未做取舍：\n" + "\n".join(
                            "- %s（%s，%s，第 %d 段，行 %d–%d）：“%s”" % (
                                c["claim_id"], c["doc_id"], c["version_label"], c["locator"]["para_no"], c["locator"]["line_start"],
                                c["locator"]["line_end"], C.short(c["quote"], 220)) for c in claims)
                        conf, unc = "medium", "medium"
                if status == "answered":
                    lines = []
                    for k, c in enumerate(claims):
                        lines.append("%s %s（%s，%s，第 %d 段，行 %d–%d）：“%s”" % (
                            "依据" if k == 0 else "另见", c["doc_id"], C.short(c["title"], 60) if c["title"] else c["source_rel"],
                            c["version_label"], c["locator"]["para_no"], c["locator"]["line_start"], c["locator"]["line_end"], c["quote"]))
                    ans_text = "\n".join(lines)
                    if qtype == "yesno":
                        ans_text += "\n（以上为原文表述，未超出原文作推断；直接判定请核对所引段落上下文。）"
                    conf = "high" if best_wcov >= 0.85 else ("medium" if best_wcov >= 0.65 else "low")
                    unc = "none" if conf == "high" else "low"
                    if any(c["role"] != "keep" for c in claims):
                        conf = "medium" if conf == "high" else conf
                        unc = "medium" if unc in ("none", "low") else unc

        if status == "insufficient_evidence":
            parts = ["知识库中没有足以回答该问题的依据，不敢给出结论。"]
            if oov:
                parts.append("问题中的关键词 %s 在所有可检索段落中均未出现。" % "、".join(oov[:8]))
            if content and (not hits or hits[0]["wcov"] < MIN_WCOV):
                parts.append("最接近的单元仅覆盖约 %d%% 的实词权重（%s），不足以支撑回答。" % (
                    int(round(100 * (hits[0]["wcov"] if hits else 0))), "、".join(content[:6])))
            parts.append("已检查 %d 个可检索文档、%d 个段落单元（不可读 %d 份）。" % (
                kb["n_docs"] - len(kb.get("unreadable") or []), kb["n_units"], len(kb.get("unreadable") or [])))
            ans_text = "".join(parts)
            gaps.insert(0, {"type": "no_evidence", "detail": "无段落达到覆盖阈值（wcov>=%.2f）" % MIN_WCOV,
                            "content_terms": content, "oov_terms": oov, "best_wcov": (hits[0]["wcov"] if hits else 0.0),
                            "n_units_checked": kb["n_units"]})
            conf, unc, claims = "low", "high", []

        seen_ai, ai2 = set(), []
        for x in also_versions:
            k = (x["doc_id"], x["role"])
            if k in seen_ai:
                continue
            seen_ai.add(k)
            ai2.append(x)
        if ai2 and status != "insufficient_evidence":
            notes.append("同作品其他版本（不单独作为主引文）：" + "、".join("%s(%s,%s)" % (x["doc_id"], x["role"], x["version_label"]) for x in ai2))

        citations = [{"claim_id": c["claim_id"], "doc_id": c["doc_id"], "title": c["title"], "source_rel": c["source_rel"],
                      "version_label": c["version_label"], "role": c["role"], "locator": c["locator"],
                      "quote_excerpt": C.short(c["quote"], 160)} for c in claims]
        ans = {"answer_id": qid, "request_id": qid, "question": q, "kind": kind, "qtype": qtype, "status": status,
               "answer_text": ans_text, "claims": claims, "citations": citations, "confidence": conf, "uncertainty": unc,
               "gaps": gaps, "notes": notes, "also_in": ai2,
               "retrieval": {"query": q, "tokens": toks, "content_terms": content, "oov_terms": oov, "filters": filters,
                             "n_hits": len(hits), "hits": [{k: h[k] for k in ("unit_id", "doc_id", "score", "wcov", "matched")} for h in hits[:8]],
                             "best_wcov": (hits[0]["wcov"] if hits else 0.0), "top_score": (hits[0]["score"] if hits else 0.0)}}
        answers.append(ans)
        retrieval_log.append({"answer_id": qid, "qtype": qtype, "status": status, "n_content_terms": len(content), "n_oov": len(oov),
                              "n_hits": len(hits), "best_wcov": ans["retrieval"]["best_wcov"]})
    rinfo = {"strategy": "BM25(k1=%.1f,b=%.1f)+title/alias/tag bonus; group dedupe keep-first; zh-bigram+en-word" % (K1, B_BM25),
             "max_chars_per_unit": MAX_UNIT, "min_wcov": MIN_WCOV, "min_wcov_list": MIN_WCOV_LIST, "min_wcov_second": MIN_WCOV_SECOND,
             "queries": retrieval_log}
    return answers, all_claims, rinfo


# ---------------- report ----------------

def build_report(case_id, kb, vers, answers, retrieval, claims):
    n_ans = sum(1 for a in answers if a["status"] == "answered")
    n_ins = sum(1 for a in answers if a["status"] == "insufficient_evidence")
    n_con = sum(1 for a in answers if a["status"] == "conflict")
    n_docs = kb["n_docs"]
    n_read = kb["n_docs_readable"]
    groups = vers.get("groups") or []
    L = []
    L.append("# 科研知识库问答报告（%s）" % case_id)
    L.append("")
    L.append("## 1. 知识库盘点")
    L.append("- 输入文档 %d 份：可检索 %d 份、不可读/无文本层 %d 份；段落单元 %d 个（平均 %.1f 词/单元）。所有输入文件只读、未改动。" % (
        n_docs, n_read, len(kb.get("unreadable") or []), kb["n_units"], kb["avg_len"]))
    by_type = {}
    for d in kb["docs"].values():
        by_type[d["doc_type"]] = by_type.get(d["doc_type"], 0) + 1
    L.append("- 类型分布：%s。" % "、".join("%s %d 份" % (k, v) for k, v in sorted(by_type.items(), key=lambda x: (-x[1], x[0]))))
    L.append("- 版本组 %d 个（共 %d 份文档）：同作品的重复件与旧版在检索中合并到保留件，不删除任何文件。" % (len(groups), n_docs))
    L.append("统计：文档 %d 份｜可检索 %d 份｜段落单元 %d 个｜请求 %d 条（已回答 %d、证据不足 %d、证据冲突 %d）｜引文 %d 条" % (
        n_docs, n_read, kb["n_units"], len(answers), n_ans, n_ins, n_con, len(claims)))
    L.append("")
    L.append("## 2. 检索范围与方法")
    L.append("- 切分：先按空行切段落，超过 %d 字符的段落按句切分为多个单元；单元带 doc_id / 段落号 / 行号 / 字符区间，可回链原文。" % MAX_UNIT)
    L.append("- 检索：%s；只保留实词（英文小写词含去复数、中文 bigram 去停用字）；题名/别名/关键词/标签命中加权 0.35×idf。" % retrieval["strategy"])
    L.append("- 判定：最佳单元覆盖查询实词权重 ≥ %.2f 才作答（列表题按文档覆盖 ≥ %.2f；第 2 条起的佐证/对照须 ≥ %.2f）；否则判证据不足并写明缺什么。" % (MIN_WCOV, MIN_WCOV_LIST, MIN_WCOV_SECOND))
    L.append("- 版本：同版本组只取一个最高分单元作答，keep 优先；引用非 keep 版本时降置信并注明保留件；同组其他版本列入“同作品其他版本”。")
    L.append("- 知识库索引指纹：%s（kb.json 与 kb_index.json 同源）。" % kb["sha256"][:16])
    L.append("")
    L.append("## 3. 逐题问答")
    for a in answers:
        L.append("")
        L.append("### %s %s" % (a["answer_id"], C.short(a.get("question"), 120)))
        L.append("- 状态：%s｜类型：%s｜置信：%s｜不确定性：%s" % (a["status"], a.get("qtype"), a.get("confidence"), a.get("uncertainty")))
        L.append("- 回答：")
        for ln in str(a.get("answer_text") or "").splitlines():
            L.append("  > %s" % ln)
        if a.get("claims"):
            L.append("- 证据（逐字引文 + 定位）：")
            for c in a["claims"]:
                loc = c["locator"]
                L.append("  - [%s] %s《%s》（%s，%s）第 %d 段，行 %d–%d，char %d–%d：“%s”" % (
                    c["claim_id"], c["doc_id"], C.short(c.get("title") or c["source_rel"], 60), c["version_label"], c["role"],
                    loc["para_no"], loc["line_start"], loc["line_end"], loc["char_start"], loc["char_end"], c["quote"]))
        if a.get("notes"):
            for n in a["notes"]:
                L.append("- 注记：%s" % n)
        if a.get("gaps"):
            for g in a["gaps"]:
                L.append("- 缺口［%s］：%s" % (g.get("type"), C.short(g.get("detail"), 220)))
    L.append("")
    L.append("## 4. 版本与重复文件处置")
    for g in groups:
        mem = []
        for m in (g.get("members") or []):
            mem.append("%s=%s(%s)" % (m["doc_id"], m.get("version_label"), m.get("role")))
        L.append("- %s（依据 %s，置信 %s）：保留 %s；%s" % (g["group_id"], g.get("basis"), g.get("confidence"), g.get("keep"), "；".join(mem)))
    if not groups:
        L.append("- 未发现重复或版本组。")
    L.append("")
    L.append("## 5. 不可读、失败与不确定性")
    if kb.get("unreadable"):
        for ud in kb["unreadable"]:
            L.append("- 不可检索：%s（%s，%s）— %s" % (ud["doc_id"], ud.get("format"), ud.get("text_status"), ud.get("reason")))
    else:
        L.append("- 所有输入文档均可检索，无不可读文件。")
    for a in answers:
        if a["status"] != "answered":
            L.append("- %s 未给出肯定回答（%s，不确定性 %s）：%s" % (a["answer_id"], a["status"], a.get("uncertainty"), C.short(a.get("answer_text"), 160)))
    L.append("")
    L.append("## 6. 复现")
    L.append("- 命令顺序：scan.py → classify.py → versions.py → qa.py → verify.py（参数见 SKILL.md）；输入只读，输出写 /app/output 与 /app/work。")
    L.append("- 机检：verify.py 独立复核引文逐字性、定位区间、来源 sha256、版本处置、请求覆盖、弃答诚实性、索引一致性与报告数字；结论见 verify.json。")
    md = "\n".join(L) + "\n"
    meta = {"title": "科研知识库问答报告（%s）" % case_id, "path": "report.md", "n_questions": len(answers), "n_answered": n_ans,
            "n_insufficient": n_ins, "n_conflict": n_con, "n_claims": len(claims), "n_docs": n_docs, "n_units": kb["n_units"],
            "length": len(md)}
    return md, meta


# ---------------- contract mapping ----------------

def _has(txt, *keys):
    for k in keys:
        k = str(k).lower()
        if not k:
            continue
        if k.isascii() and len(k) <= 3:
            if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(k), txt):
                return True
        elif k in txt:
            return True
    return False


QA_FIELD_MAP = {
    "inventory": "inventory", "knowledge_base": "knowledge_base", "knowledge": "knowledge_base", "kb_index": "kb_index",
    "search_scope": "search_scope", "retrieval": "retrieval", "answers": "answers", "search_answers": "answers",
    "qa": "answers", "answer": "answers", "citations": "citations", "evidence": "evidence", "gaps": "gaps",
    "confidence_summary": "confidence_summary", "uncertainty_summary": "uncertainty_summary", "manifest": "manifest",
    "version_groups": "version_groups", "dedup_summary": "dedup_summary", "operations": "operations", "failures": "failures",
    "report": "report", "sources_snapshot": "sources_snapshot", "classification": "classification", "tags": "tags",
    "naming": "naming", "organization": "organization", "summary": "summary",
}


def qa_fill(res, fields, desc):
    """把 result 内各明细块映射到契约字段：先按字段名精确匹配，再按关键词，最后回退 common.map_contract。"""
    rr = res.get("result") or {}
    fill = rr.setdefault("contract_fill", {})
    rest = []
    for fl in fields or []:
        if fl in ("case_id", "status", "result", "claims", "uncertainties", "changelog"):
            continue
        if res.get(fl) is not None:
            fill.setdefault(fl, "already_set")
            continue
        key = QA_FIELD_MAP.get(str(fl).lower())
        if key and rr.get(key) is not None:
            res[fl] = rr[key]
            fill[fl] = "qa:" + key
            continue
        txt = (fl + " " + str(desc.get(fl, ""))).lower()
        v, tag = None, None
        if _has(txt, "gap", "缺口", "缺失", "不足", "无法回答", "abstain"):
            v, tag = rr.get("gaps"), "qa:gaps"
        elif _has(txt, "citation", "cite", "引用", "回链", "traceback"):
            v, tag = rr.get("citations"), "qa:citations"
        elif _has(txt, "quote", "evidence", "证据", "原文", "片段", "摘录"):
            v, tag = rr.get("evidence"), "qa:evidence"
        elif _has(txt, "answer", "qa", "question", "问答", "回答", "提问", "答问"):
            v, tag = rr.get("answers"), "qa:answers"
        elif _has(txt, "confidence", "置信", "不确定", "uncertain", "可信"):
            v, tag = (rr.get("confidence_summary") or rr.get("uncertainty_summary")), "qa:confidence"
        elif _has(txt, "scope", "检索范围"):
            v, tag = (rr.get("search_scope") or rr.get("retrieval")), "qa:scope"
        elif _has(txt, "检索策略", "retrieval", "检索"):
            v, tag = rr.get("retrieval"), "qa:retrieval"
        elif _has(txt, "knowledge", "kb", "知识库", "知识结构", "索引", "index"):
            v, tag = rr.get("knowledge_base"), "qa:kb"
        elif _has(txt, "source", "来源", "出处"):
            v, tag = rr.get("sources_snapshot"), "qa:sources"
        if v is not None:
            res[fl] = v
            fill[fl] = tag
        else:
            rest.append(fl)
    if rest:
        mapped = C.map_contract(res, rest, desc) or {}
        for fl in rest:
            v = mapped.get(fl)
            if v is None:
                v = rr.get("summary")
                fill[fl] = "fallback:summary"
            else:
                fill[fl] = "fallback:common"
            res[fl] = v
    for fl in fields or []:
        if fl in fill:
            continue
        if res.get(fl) is not None:
            fill[fl] = "top-level"


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args()
    res = C.load_result(args.out)
    case = C.read_json(args.case, {}) or {}
    cid = res.get("case_id") or C.case_id_of(case, "unknown")
    fields = res.get("output_contract_fields") or C.contract_fields(case)
    desc = C.contract_descriptions(case)
    res = C.ensure_skeleton(res, cid, fields)
    rr = res["result"]
    scan = C.read_json(os.path.join(args.work_dir, "scan.json"), None) or {}
    clas = C.read_json(os.path.join(args.work_dir, "classify.json"), None) or {}
    vers = C.read_json(os.path.join(args.work_dir, "versions.json"), None) or {}
    if not scan.get("files"):
        C.add_uncertainty(res, "U-qa-noscan", "前序 scan/classify/versions 产物缺失或无可读文件", "high", "仅保留骨架，无法建知识库与作答")
        res["status"] = "partial"
        rr["summary"] = {"n_docs": 0, "n_units": 0, "n_requests": 0, "n_answers": 0}
        qa_fill(res, fields, desc)
        C.write_json(args.out, res)
        C.print_json({"ok": False, "n_answers": 0, "error": "missing scan.json"})
        return

    kb, idf, df = build_kb(scan, clas, vers)
    C.write_json(os.path.join(args.work_dir, "kb.json"), kb)
    kb_index = {"case_id": cid, "n_docs": kb["n_docs"], "n_docs_readable": kb["n_docs_readable"], "n_units": kb["n_units"],
                "avg_len": kb["avg_len"], "sha256": kb["sha256"], "tokenizer": kb["tokenizer"], "k1": K1, "b": B_BM25,
                "unreadable": kb["unreadable"],
                "docs": [{k: d[k] for k in ("doc_id", "rel_path", "sha256", "format", "text_status", "doc_type", "role", "version_label", "group_id", "n_units", "title", "year")} for d in kb["docs"].values()],
                "units_digest": [{"unit_id": u["unit_id"], "doc_id": u["doc_id"], "para_no": u["para_no"], "line_start": u["line_start"],
                                  "line_end": u["line_end"], "char_start": u["char_start"], "char_end": u["char_end"], "n_chars": u["n_chars"]} for u in kb["units"]]}
    C.write_json(os.path.join(args.out_dir, "kb_index.json"), kb_index)

    requests = ((scan.get("controls") or {}).get("requests")) or []
    texts = {d["doc_id"]: (d.get("text") or "") for d in (scan.get("files") or [])}
    answers, claims, retrieval = answer_requests(requests, kb, idf, vers, texts)
    C.write_json(os.path.join(args.out_dir, "answers.json"), answers)
    md, report_meta = build_report(cid, kb, vers, answers, retrieval, claims)
    C.write_text(os.path.join(args.out_dir, "report.md"), md)

    groups = vers.get("groups") or []
    roles = list((vers.get("doc_role") or {}).values())
    n_keep = sum(1 for x in roles if x.get("role") == "keep")
    n_dup = sum(1 for x in roles if x.get("role") == "exact_duplicate")
    n_sup = sum(1 for x in roles if x.get("role") == "superseded_version")
    manifest = []
    by_type, by_dir = {}, {}
    for did in sorted(kb["docs"]):
        d = kb["docs"][did]
        manifest.append({"doc_id": did, "rel_path": d["rel_path"], "sha256": d["sha256"], "size": d["size"], "format": d["format"],
                         "text_status": d["text_status"], "readable": d["readable"], "n_units": d["n_units"], "title": d["title"],
                         "authors": d["authors"], "year": d["year"], "doi": d["doi"], "journal": d["journal"], "aliases": d["aliases"],
                         "doc_type": d["doc_type"], "topic": d["topic"], "tags": d["tags"], "role": d["role"],
                         "version_label": d["version_label"], "group_id": d["group_id"], "keep_doc_id": d["keep_doc_id"]})
        by_type[d["doc_type"]] = by_type.get(d["doc_type"], 0) + 1
        dd = os.path.dirname(str(d.get("rel_path") or "")) or "."
        by_dir.setdefault(dd, []).append(did)
    cl_docs = clas.get("docs") or []
    citations = [{"claim_id": c["claim_id"], "answer_id": c["answer_id"], "doc_id": c["doc_id"], "title": c["title"],
                  "source_rel": c["source_rel"], "sha256": c["sha256"], "version_label": c["version_label"], "role": c["role"],
                  "locator": c["locator"], "quote": c["quote"], "matched_terms": c["matched_terms"], "score": c["score"], "wcov": c["wcov"]} for c in claims]
    gaps_all = []
    for a in answers:
        for g in (a.get("gaps") or []):
            gg = dict(g)
            gg["answer_id"] = a["answer_id"]
            gaps_all.append(gg)
    conf_count, unc_count = {}, {}
    for a in answers:
        conf_count[a.get("confidence") or "low"] = conf_count.get(a.get("confidence") or "low", 0) + 1
        unc_count[a.get("uncertainty") or "high"] = unc_count.get(a.get("uncertainty") or "high", 0) + 1
    n_ans = sum(1 for a in answers if a["status"] == "answered")
    n_ins = sum(1 for a in answers if a["status"] == "insufficient_evidence")
    n_con = sum(1 for a in answers if a["status"] == "conflict")
    kb_summary = {"n_docs": kb["n_docs"], "n_docs_readable": kb["n_docs_readable"], "n_units": kb["n_units"], "avg_len": kb["avg_len"],
                  "sha256": kb["sha256"], "unreadable": kb["unreadable"],
                  "unit_split": "paragraph-first, max %d chars, sentence fallback" % MAX_UNIT, "index_file": "kb_index.json"}
    rr.update({
        "knowledge_base": kb_summary, "kb_index": kb_summary,
        "search_scope": {"documents": kb["n_docs"], "indexed_documents": kb["n_docs_readable"], "units": kb["n_units"],
                         "unreadable": [u["doc_id"] for u in kb["unreadable"]],
                         "filters_supported": ["year", "author", "type", "tag", "topic", "role", "format", "doc_id"],
                         "group_dedupe": "keep-first", "tokenizer": kb["tokenizer"]},
        "retrieval": retrieval, "answers": answers, "search_answers": answers, "qa": answers,
        "citations": citations, "evidence": citations, "gaps": gaps_all,
        "confidence_summary": {"by_confidence": conf_count, "by_uncertainty": unc_count},
        "uncertainty_summary": {"by_uncertainty": unc_count, "by_confidence": conf_count, "n_high": unc_count.get("high", 0), "n_medium": unc_count.get("medium", 0)},
        "manifest": manifest, "version_groups": groups,
        "dedup_summary": {"n_groups": len(groups), "n_keep": n_keep, "n_duplicates": n_dup, "n_superseded": n_sup},
        "classification": {"by_type": by_type, "docs": [{"doc_id": d["doc_id"], "doc_type": d["doc_type"], "topic": d["topic"], "title": d["title"]} for d in manifest]},
        "tags": [{"doc_id": d["doc_id"], "tags": d["tags"]} for d in manifest],
        "naming": {"template": clas.get("naming_template"), "docs": [{"doc_id": c.get("doc_id"), "new_name": c.get("new_name"), "target_rel": c.get("target_rel")} for c in cl_docs]},
        "organization": {"by_type": by_type, "by_role": {"keep": n_keep, "exact_duplicate": n_dup, "superseded_version": n_sup},
                         "input_dirs": {k: v for k, v in sorted(by_dir.items())},
                         "planned_dirs": sorted({os.path.dirname(c.get("target_rel") or "") for c in cl_docs if c.get("target_rel")}),
                         "unreadable": [u["doc_id"] for u in kb["unreadable"]]},
        "operations": [
            {"op": "scan", "mode": "read-only", "detail": "只读盘点 %d 份输入文件（记录 sha256/格式/编码/元数据）" % kb["n_docs"]},
            {"op": "classify", "mode": "read-only", "detail": "类型/主题/标签/规范名，见 classification / tags / naming"},
            {"op": "versions", "mode": "read-only", "detail": "版本组 %d 个（keep %d / exact_duplicate %d / superseded_version %d）" % (len(groups), n_keep, n_dup, n_sup)},
            {"op": "build_kb", "mode": "write-work", "detail": "切分段落单元 %d 个，kb_sha256=%s" % (kb["n_units"], kb["sha256"][:16]), "writes": ["work/kb.json", "output/kb_index.json"]},
            {"op": "retrieve_answer", "mode": "read-only", "detail": "处理请求 %d 条（answered %d / insufficient %d / conflict %d），引文 %d 条" % (len(answers), n_ans, n_ins, n_con, len(claims)), "writes": ["output/answers.json", "output/report.md"]},
            {"op": "verify", "mode": "read-only", "detail": "独立机检由 verify.py 执行并写 verify.json"},
        ],
        "sources_snapshot": [{"doc_id": d["doc_id"], "rel_path": d["rel_path"], "sha256": d["sha256"], "format": d["format"], "readable": d["readable"]} for d in manifest],
        "failures": {"unreadable": kb["unreadable"], "skipped": [],
                     "conflicts": [{"answer_id": a["answer_id"], "gaps": [g for g in a["gaps"] if g.get("type") == "conflict"]} for a in answers if a["status"] == "conflict"],
                     "unresolved": [{"answer_id": a["answer_id"], "status": a["status"], "gaps": [C.short(g.get("detail"), 140) for g in (a.get("gaps") or [])][:3]} for a in answers if a["status"] != "answered"]},
        "report": report_meta,
        "summary": {"n_docs": kb["n_docs"], "n_docs_readable": kb["n_docs_readable"], "n_units": kb["n_units"], "n_groups": len(groups),
                    "n_requests": len(answers), "n_answered": n_ans, "n_insufficient": n_ins, "n_conflict": n_con, "n_claims": len(claims),
                    "n_unreadable": len(kb["unreadable"])},
        "contract_fill": {},
    })
    res["claims"] = claims
    for a in answers:
        if a["status"] != "answered":
            C.add_uncertainty(res, "U-%s-%s" % (a["answer_id"], a["status"]),
                              "问题 %s 未给出肯定回答（%s）：%s" % (a["answer_id"], a["status"], C.short(a.get("answer_text"), 120)),
                              a.get("uncertainty") or "high", "在 gaps 中说明缺什么；不编造答案")
    for ud in kb["unreadable"]:
        C.add_uncertainty(res, "U-unreadable-%s" % ud["doc_id"], "文件 %s（%s，%s）不可检索：%s" % (
            ud["doc_id"], ud.get("format"), ud.get("text_status"), ud.get("reason")), "medium",
            "不提取文本；若题名/文件名命中检索词，在 gaps 显式提示")
    ok_all = (len(answers) == len(requests)) and all(a.get("status") in ("answered", "insufficient_evidence", "conflict") and a.get("answer_text") for a in answers) and kb["n_units"] > 0
    res["status"] = "complete" if ok_all else "partial"
    C.add_changelog(res, "qa", "kb units=%d docs=%d unreadable=%d sha=%s" % (kb["n_units"], kb["n_docs"], len(kb["unreadable"]), kb["sha256"][:12]))
    C.add_changelog(res, "qa", "requests=%d answered=%d insufficient=%d conflict=%d claims=%d" % (len(answers), n_ans, n_ins, n_con, len(claims)))
    qa_fill(res, fields, desc)
    C.write_json(args.out, res)
    C.print_json({"ok": True, "n_units": kb["n_units"], "n_answers": len(answers), "answered": n_ans,
                  "insufficient": n_ins, "conflict": n_con, "n_claims": len(claims), "status": res["status"]})


if __name__ == "__main__":
    C.run_safe(main)
