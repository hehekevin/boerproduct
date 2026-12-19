#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_audit.py — 文献知识图谱交付机械复核 C1–C16（纯标准库，退出码恒 0，判据看 validator_verdict）。

用法：
  python3 kg_audit.py --result /app/output/result.json --work-dir /app/work \
      [--out-dir /app/output] [--emit-into] [--ablate all|C4,C7,...] [--quiet]

只核验可机械判定的事实，不评判语义好坏，不发明内容；每条判据有编号，problems 形如 C5:quote_not_verbatim@P1-T001。

  C1  契约字段齐全（不为 null）+ case_id 有效
  C2  实体与三元组非空（failed/refused/input_error 除外）
  C3  实体必备字段（entity_id/mention/normalized_name/type/source_id/evidence/attribution），
      type 在类型体系内，other 必须写 note，evidence 非空且含 paragraph_id+quote，短引 ≤200 字
  C4  三元组必备字段（triple_id/subject.entity_id/predicate/object.entity_id/direction/stance/confidence/
      evidence/attribution），subject/object 必须是已登记实体（禁幽灵实体），枚举取值合法
  C5  证据逐字回证（entity 与 triple 的 quote 必须出现在所引来源段落；支持 [...] 省略；
      所引段落找不到但同来源别段找到 → quote_not_at_locator；全都找不到 → quote_not_verbatim）
  C6  定位合规：paragraph_id 必须存在于该来源段落；禁止任何 PDF 页码字段（page/pdf_page/page_number）或
      "page N / 第N页" 式自造页码
  C7  跨篇不融合：每条边的 evidence.source_id 必须等于其 subject 与 object 实体的 source_id；
      禁止一条边挂多个 source_id；实体证据 source_id 必须与实体一致
  C8  别名/跨篇处置：跨 ≥2 个来源的同名 normalized_name 必须登记在 merges 或 conflicts；
      合并记录必须有 ≥2 成员、decision 合法、basis 非空；merged 必须有逐字依据证据；
      not_merged 必须与该名称的 conflicts 登记对应
  C9  mention 落地：实体 mention 必须出现在其所引证据段落原文中
  C10 谓词受控词表（types.md 11 谓词或 contract relation_types / rel_*）；related_to 兜底谓词必须有 note 理由
  C11 标识符：entity_id 唯一、triple_id 唯一；source_id 必须存在于 corpus.json 的 sources
  C12 查询：≥3 个；每个 executed=true、类型合法、有 result.count/evidence/unresolved；
      计数与在图上重算一致（predicate/negation/cross_paper/neighbor(按实体ID)）
  C13 导出物：nodes.csv 行数=实体数、edges.csv 行数=三元组数、kg.json 与 result 计数一致、
      kg_report.md 存在且含全部 entity_id 与 triple_id
  C14 证据绑定：result.evidence 条数 = 实体证据条数 + 边证据条数，且每条含 source_id/paragraph_id/quote
  C15 不确定性/冲突/状态诚实：uncertainties/unreported/limitations 为列表（或字典）；result.conflicts 与
      result.result.conflicts 一致；status=success 时不得残留任何 problem（status_overclaim）
  C16 统计一致：statistics 的 n_entities/n_triples/n_merges/n_conflicts/n_merged/n_not_merged/n_queries/
      n_sources/n_paragraphs/entities_by_type/triples_by_predicate 与实际逐一相等
"""
import csv
import json
import os
import re
import sys
import traceback

CHECKS = ["C%d" % i for i in range(1, 17)]
ALLOWED_TYPES = {"method", "dataset", "material", "task", "metric", "result", "disease", "gene", "researcher", "other"}
ALLOWED_PRED = {"uses", "compares", "improves", "outperforms", "achieves", "supports", "contradicts",
                "part_of", "evaluates", "derived_from", "related_to"}
STANCES = {"affirmed", "negated", "conditional", "speculative"}
CONFS = {"high", "medium", "low"}
ATTRS = {"self_reported", "cited_other", "unclear"}
DECISIONS = {"merged", "not_merged"}
QTYPES = {"neighbor", "predicate", "cross_paper", "negation", "conflict", "entity_lookup"}
PAGE_KEYS = ("page", "pdf_page", "page_number", "page_no", "pdf_page_number")
PAGE_RE = re.compile(r"(?i)\bpage\s*[:=]?\s*\d+|第\s*\d+\s*页|\bp\.\s*\d+")


def norm(s):
    s = str(s or "")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    s = re.sub(r"\*\*|__|`", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def nname(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def ev_list(ev):
    if isinstance(ev, list):
        return [e for e in ev if isinstance(e, dict)]
    if isinstance(ev, dict) and ev:
        return [ev]
    return []


def quote_fragments(q):
    parts = re.split(r"\[\s*\.\.\.\s*\]|…|\.\.\.", str(q or ""))
    return [p.strip(" \t\r\n\"'“”‘’") for p in parts if norm(p)]


def quote_in_text(quote, text):
    frs = [norm(f) for f in quote_fragments(quote) if len(norm(f)) >= 2]
    if not frs:
        return False
    t = norm(text)
    return all(f in t for f in frs)


def is_page_claim(obj):
    if not isinstance(obj, dict):
        return False
    for k in PAGE_KEYS:
        v = obj.get(k)
        if v not in (None, "", False, [], {}):
            return True
    for k in ("location", "locator", "evidence_location", "position"):
        v = obj.get(k)
        if isinstance(v, str) and PAGE_RE.search(v):
            return True
        if isinstance(v, dict) and is_page_claim(v):
            return True
    return False


def run_checks(result, corpus, out_dir, ablated=None):
    ablated = set(ablated or [])
    problems = []

    def add(code, msg):
        if code not in ablated:
            problems.append("%s:%s" % (code, msg))

    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    entities = [e for e in (inner.get("entities") or []) if isinstance(e, dict)]
    triples = [t for t in (inner.get("triples") or []) if isinstance(t, dict)]
    merges = [m for m in (inner.get("merges") or []) if isinstance(m, dict)]
    conflicts = [c for c in (inner.get("conflicts") or []) if isinstance(c, dict)]
    queries = [q for q in (inner.get("queries") or []) if isinstance(q, dict)]
    sources = [s for s in (corpus.get("sources") or []) if isinstance(s, dict)]
    paragraphs = [p for p in (corpus.get("paragraphs") or []) if isinstance(p, dict)]
    src_ids = {str(s.get("source_id")) for s in sources}
    case_id = str(result.get("case_id") or "")
    status = str(result.get("status") or "")
    contract_fields = result.get("contract_fields") or []
    allowed_types = set(ALLOWED_TYPES)
    allowed_pred = set(ALLOWED_PRED)
    for k in contract_fields:
        if "entity_type" in str(k).lower() or "relation_type" in str(k).lower():
            v = result.get(k)
            if isinstance(v, list):
                if "entity" in str(k).lower():
                    allowed_types |= {str(x) for x in v}
                else:
                    allowed_pred |= {str(x) for x in v}

    # 段落索引
    by_src = {}
    for p in paragraphs:
        by_src.setdefault(str(p.get("source_id")), []).append(p)

    def find_para(sid, pid):
        for p in by_src.get(str(sid), []):
            if str(p.get("paragraph_id")) == str(pid):
                return p
        return None

    def quote_where(sid, pid, quote):
        """返回 (状态, 说明)：ok / moved / missing / nopara"""
        para = find_para(sid, pid)
        if para is None:
            for p in by_src.get(str(sid), []):
                if quote_in_text(quote, p.get("text", "")):
                    return "moved", str(p.get("paragraph_id"))
            if any(quote_in_text(quote, p.get("text", "")) for p in paragraphs if str(p.get("source_id")) != str(sid)):
                return "others", ""
            return "nopara", ""
        if quote_in_text(quote, para.get("text", "")):
            return "ok", ""
        for p in by_src.get(str(sid), []):
            if p is not para and quote_in_text(quote, p.get("text", "")):
                return "moved", str(p.get("paragraph_id"))
        if any(quote_in_text(quote, p.get("text", "")) for p in paragraphs if str(p.get("source_id")) != str(sid)):
            return "others", ""
        return "missing", ""

    # C1
    if not case_id or case_id == "unknown":
        add("C1", "missing_case_id")
    for k in contract_fields:
        if k not in result or result.get(k) is None:
            add("C1", "missing_contract_field_%s" % k)
    # C2
    if status not in ("failed", "refused", "input_error"):
        if not entities:
            add("C2", "empty_entities")
        if not triples:
            add("C2", "empty_triples")
    if not sources:
        add("C1", "no_sources_in_corpus")
    if not paragraphs and (entities or triples):
        add("C5", "corpus_unindexed")

    # ---- entities ----
    ent_ids = {}
    for e in entities:
        eid = str(e.get("entity_id") or "")
        if not eid:
            add("C3", "missing_entity_id")
            eid = "?"
        elif eid in ent_ids:
            add("C11", "duplicate_entity_id_%s" % eid)
        ent_ids[eid] = e
        for f in ("mention", "normalized_name", "type", "source_id", "attribution"):
            if str(e.get(f) or "").strip() == "":
                add("C3", "entity_field_%s_%s" % (f, eid))
        typ = str(e.get("type") or "")
        if typ and typ not in allowed_types:
            add("C3", "entity_bad_type_%s_%s" % (eid, typ))
        if typ == "other" and not str(e.get("note") or "").strip():
            add("C3", "entity_other_without_note_%s" % eid)
        att = str(e.get("attribution") or "")
        if att and att not in ATTRS:
            add("C3", "entity_bad_attribution_%s_%s" % (eid, att))
        sid = str(e.get("source_id") or "")
        if sid and src_ids and sid not in src_ids:
            add("C11", "unknown_source_id_%s_%s" % (eid, sid))
        evs = ev_list(e.get("evidence"))
        if not evs:
            add("C3", "entity_no_evidence_%s" % eid)
        for ev in evs:
            pid = str(ev.get("paragraph_id") or "")
            q = str(ev.get("quote") or "")
            if not pid:
                add("C3", "entity_evidence_missing_paragraph_id_%s" % eid)
            if not q.strip():
                add("C3", "entity_evidence_missing_quote_%s" % eid)
                continue
            if len(q) > 200:
                add("C3", "entity_quote_too_long_%s" % eid)
            esid = str(ev.get("source_id") or sid)
            if esid and sid and esid != sid:
                add("C7", "entity_evidence_source_mismatch_%s" % eid)
            if is_page_claim(ev) or is_page_claim(e):
                add("C6", "page_number_fabricated_%s" % eid)
            if esid and src_ids and esid not in src_ids:
                add("C11", "unknown_source_id_%s_%s" % (eid, esid))
                continue
            if pid and esid:
                st, alt = quote_where(esid, pid, q)
                if st == "moved":
                    add("C5", "quote_not_at_locator_%s(cited=%s found=%s)" % (eid, pid, alt))
                elif st == "missing":
                    add("C5", "quote_not_verbatim_%s" % eid)
                elif st == "others":
                    add("C5", "quote_not_verbatim_%s(in_other_source)" % eid)
                elif st == "nopara":
                    add("C6", "paragraph_id_not_found_%s_%s" % (eid, pid))
        # C9 mention 落地
        ment = norm(e.get("mention"))
        if ment and evs:
            grounded = False
            for ev in evs:
                pid = str(ev.get("paragraph_id") or "")
                esid = str(ev.get("source_id") or sid)
                para = find_para(esid, pid) if pid else None
                texts = [para.get("text", "")] if para else [p.get("text", "") for p in by_src.get(esid, [])]
                if any(ment in norm(t) for t in texts):
                    grounded = True
                    break
            if not grounded:
                add("C9", "mention_not_in_evidence_paragraph_%s" % eid)

    # ---- triples ----
    trip_ids = {}
    for t in triples:
        tid = str(t.get("triple_id") or "")
        if not tid:
            add("C4", "missing_triple_id")
            tid = "?"
        elif tid in trip_ids:
            add("C11", "duplicate_triple_id_%s" % tid)
        trip_ids[tid] = t
        subj = t.get("subject") if isinstance(t.get("subject"), dict) else {}
        obj = t.get("object") if isinstance(t.get("object"), dict) else {}
        seid, oeid = str(subj.get("entity_id") or ""), str(obj.get("entity_id") or "")
        if not seid:
            add("C4", "triple_missing_subject_%s" % tid)
        elif seid not in ent_ids:
            add("C4", "ghost_subject_%s_%s" % (tid, seid))
        if not oeid:
            add("C4", "triple_missing_object_%s" % tid)
        elif oeid not in ent_ids:
            add("C4", "ghost_object_%s_%s" % (tid, oeid))
        pred = str(t.get("predicate") or "")
        if not pred:
            add("C4", "triple_missing_predicate_%s" % tid)
        elif pred not in allowed_pred and not pred.startswith("rel_"):
            add("C10", "predicate_uncontrolled_%s_%s" % (tid, pred))
        elif pred == "related_to" and not str(t.get("note") or "").strip():
            add("C10", "related_to_without_justification_%s" % tid)
        if str(t.get("direction") or "") != "subject_to_object":
            add("C4", "bad_direction_%s_%s" % (tid, t.get("direction")))
        st = str(t.get("stance") or "")
        if st not in STANCES:
            add("C4", "bad_stance_%s_%s" % (tid, st or "empty"))
        cf = str(t.get("confidence") or "")
        if cf not in CONFS:
            add("C4", "bad_confidence_%s_%s" % (tid, cf or "empty"))
        at = str(t.get("attribution") or "")
        if at not in ATTRS:
            add("C4", "bad_attribution_%s_%s" % (tid, at or "empty"))
        evs = ev_list(t.get("evidence"))
        if not evs:
            add("C4", "triple_no_evidence_%s" % tid)
        for ev in evs:
            esid = str(ev.get("source_id") or "")
            pid = str(ev.get("paragraph_id") or "")
            q = str(ev.get("quote") or "")
            if not esid:
                add("C4", "triple_evidence_missing_source_%s" % tid)
            if not pid:
                add("C4", "triple_evidence_missing_paragraph_id_%s" % tid)
            if not q.strip():
                add("C4", "triple_evidence_missing_quote_%s" % tid)
            else:
                if len(q) > 200:
                    add("C4", "triple_quote_too_long_%s" % tid)
                if esid and pid and esid in src_ids:
                    stt, alt = quote_where(esid, pid, q)
                    if stt == "moved":
                        add("C5", "quote_not_at_locator_%s(cited=%s found=%s)" % (tid, pid, alt))
                    elif stt == "missing":
                        add("C5", "quote_not_verbatim_%s" % tid)
                    elif stt == "others":
                        add("C5", "quote_not_verbatim_%s(in_other_source)" % tid)
                    elif stt == "nopara":
                        add("C6", "paragraph_id_not_found_%s_%s" % (tid, pid))
                elif pid and esid not in src_ids:
                    add("C11", "unknown_source_id_%s_%s" % (tid, esid))
            if esid and src_ids and esid not in src_ids:
                add("C11", "unknown_source_id_%s_%s" % (tid, esid))
            if is_page_claim(ev) or is_page_claim(t):
                add("C6", "page_number_fabricated_%s" % tid)
            # C7 跨篇不融合：边证据来源必须与两端实体来源一致
            if esid:
                if seid in ent_ids and str(ent_ids[seid].get("source_id") or "") != esid:
                    add("C7", "cross_source_endpoint_%s(subject %s in %s, edge in %s)" % (
                        tid, seid, ent_ids[seid].get("source_id"), esid))
                if oeid in ent_ids and str(ent_ids[oeid].get("source_id") or "") != esid:
                    add("C7", "cross_source_endpoint_%s(object %s in %s, edge in %s)" % (
                        tid, oeid, ent_ids[oeid].get("source_id"), esid))
        if isinstance(t.get("source_ids"), list) and len({str(x) for x in t["source_ids"]}) > 1:
            add("C7", "fused_multi_source_triple_%s" % tid)

    # ---- C8 merges / conflicts ----
    src_by_name = {}
    ids_by_name = {}
    for e in entities:
        n = nname(e.get("normalized_name"))
        if not n:
            continue
        src_by_name.setdefault(n, set()).add(str(e.get("source_id")))
        ids_by_name.setdefault(n, set()).add(str(e.get("entity_id")))
    merge_names, merge_members = set(), set()
    for m in merges:
        cid = str(m.get("canonical_id") or "")
        nm = nname(m.get("normalized_name"))
        mem = [str(x) for x in (m.get("members") or [])]
        if nm:
            merge_names.add(nm)
        merge_members |= set(mem)
        if len(mem) < 2:
            add("C8", "merge_members_lt2_%s" % (cid or nm))
        dec = str(m.get("decision") or "")
        if dec not in DECISIONS:
            add("C8", "bad_merge_decision_%s_%s" % (cid or nm, dec or "empty"))
        if not str(m.get("basis") or "").strip():
            add("C8", "merge_without_basis_%s" % (cid or nm))
        if dec == "merged":
            evs = ev_list(m.get("evidence"))
            if not evs:
                add("C8", "merged_without_evidence_%s" % (cid or nm))
            for ev in evs:
                esid = str(ev.get("source_id") or "")
                pid = str(ev.get("paragraph_id") or "")
                q = str(ev.get("quote") or "")
                if esid and pid and esid in src_ids:
                    stt, alt = quote_where(esid, pid, q)
                    if stt in ("missing", "others"):
                        add("C8", "merge_evidence_not_verbatim_%s" % (cid or nm))
                    elif stt in ("moved", "nopara"):
                        add("C8", "merge_evidence_locator_bad_%s" % (cid or nm))
                else:
                    add("C8", "merge_evidence_incomplete_%s" % (cid or nm))
        if dec == "not_merged":
            ok = any(nname(c.get("name") or c.get("normalized_name")) == nm for c in conflicts) if nm else False
            if not ok and not any((set(c.get("members") or []) & set(mem)) for c in conflicts if isinstance(c.get("members"), list)):
                add("C8", "not_merged_unregistered_conflict_%s" % (cid or nm))
    for c in conflicts:
        cid = str(c.get("conflict_id") or "")
        if not str(c.get("basis") or c.get("statement") or "").strip():
            add("C8", "conflict_without_basis_%s" % cid)
        srcs = c.get("sources")
        if not isinstance(srcs, list) or not srcs:
            add("C8", "conflict_without_sources_%s" % cid)
    conflict_names = {nname(c.get("name") or c.get("normalized_name")) for c in conflicts}
    conflict_members = set()
    for c in conflicts:
        for x in (c.get("members") or []):
            conflict_members.add(str(x))
    for n, ss in sorted(src_by_name.items()):
        if len(ss) >= 2:
            registered = (n in merge_names) or bool(ids_by_name.get(n, set()) & merge_members) or \
                         (n in conflict_names) or bool(ids_by_name.get(n, set()) & conflict_members)
            if not registered:
                add("C8", "cross_paper_name_unregistered_%s" % n)

    # ---- C12 queries ----
    if status not in ("failed", "refused", "input_error"):
        if len(queries) < 3:
            add("C12", "queries_lt3_%d" % len(queries))
    seen_q = set()
    for q in queries:
        qid = str(q.get("query_id") or "")
        if not qid:
            add("C12", "query_missing_id")
        elif qid in seen_q:
            add("C12", "duplicate_query_id_%s" % qid)
        seen_q.add(qid)
        qtype = str(q.get("type") or "")
        if qtype not in QTYPES:
            add("C12", "query_bad_type_%s_%s" % (qid, qtype or "empty"))
        if not q.get("executed"):
            add("C12", "query_not_executed_%s" % qid)
        if not str(q.get("question") or "").strip():
            add("C12", "query_missing_question_%s" % qid)
        r = q.get("result") if isinstance(q.get("result"), dict) else None
        if r is None or not isinstance(r.get("count"), int):
            add("C12", "query_missing_result_%s" % qid)
            continue
        if not isinstance(q.get("evidence"), list):
            add("C12", "query_missing_evidence_%s" % qid)
        if not isinstance(q.get("unresolved"), list):
            add("C12", "query_missing_unresolved_%s" % qid)
        params = q.get("params") if isinstance(q.get("params"), dict) else {}
        # 重算校验
        if qtype == "predicate":
            pred = nname(params.get("predicate"))
            exp = sum(1 for t in triples if nname(t.get("predicate")) == pred) if pred else 0
            if r.get("count") != exp:
                add("C12", "query_count_mismatch_%s(expected=%d,got=%s)" % (qid, exp, r.get("count")))
        elif qtype == "negation":
            exp = sum(1 for t in triples if str(t.get("stance")) in ("negated", "conditional", "speculative")
                      or str(t.get("confidence")) == "low")
            if r.get("count") != exp:
                add("C12", "query_count_mismatch_%s(expected=%d,got=%s)" % (qid, exp, r.get("count")))
        elif qtype == "cross_paper":
            if r.get("count") != len(r.get("items") or []):
                add("C12", "query_count_mismatch_%s(expected=%d,got=%s)" % (qid, len(r.get("items") or []), r.get("count")))
        elif qtype == "neighbor":
            tgt = str(params.get("target") or "")
            if tgt in ent_ids:
                exp = sum(1 for t in triples if (t.get("subject") or {}).get("entity_id") == tgt
                          or (t.get("object") or {}).get("entity_id") == tgt)
                if r.get("count") != exp:
                    add("C12", "query_count_mismatch_%s(expected=%d,got=%s)" % (qid, exp, r.get("count")))
        elif qtype == "conflict":
            if r.get("count") != len(conflicts):
                add("C12", "query_count_mismatch_%s(expected=%d,got=%s)" % (qid, len(conflicts), r.get("count")))

    # ---- C13 outputs ----
    def read_csv_rows(p):
        try:
            with open(p, encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
            return rows[1:] if rows else []
        except Exception:
            return None

    npath = os.path.join(out_dir, "nodes.csv")
    epath = os.path.join(out_dir, "edges.csv")
    kpath = os.path.join(out_dir, "kg.json")
    rpath = os.path.join(out_dir, "kg_report.md")
    nrows = read_csv_rows(npath)
    erows = read_csv_rows(epath)
    if nrows is None:
        add("C13", "nodes_csv_missing")
    elif len(nrows) != len(entities):
        add("C13", "nodes_csv_rows_mismatch(%d_vs_%d)" % (len(nrows), len(entities)))
    if erows is None:
        add("C13", "edges_csv_missing")
    elif len(erows) != len(triples):
        add("C13", "edges_csv_rows_mismatch(%d_vs_%d)" % (len(erows), len(triples)))
    kg_file = {}
    try:
        kg_file = json.load(open(kpath, encoding="utf-8"))
    except Exception:
        add("C13", "kg_json_missing_or_bad")
    if kg_file and (len(kg_file.get("entities") or []) != len(entities) or len(kg_file.get("triples") or []) != len(triples)):
        add("C13", "kg_json_counts_mismatch")
    if not os.path.isfile(rpath):
        add("C13", "kg_report_missing")
    else:
        try:
            rtxt = open(rpath, encoding="utf-8", errors="replace").read()
            miss_e = [e.get("entity_id") for e in entities if str(e.get("entity_id")) not in rtxt]
            miss_t = [t.get("triple_id") for t in triples if str(t.get("triple_id")) not in rtxt]
            if miss_e:
                add("C13", "kg_report_missing_entities:%s" % ",".join(map(str, miss_e[:5])))
            if miss_t:
                add("C13", "kg_report_missing_triples:%s" % ",".join(map(str, miss_t[:5])))
        except Exception:
            add("C13", "kg_report_unreadable")
    outs = inner.get("outputs") if isinstance(inner.get("outputs"), dict) else {}
    if outs:
        if outs.get("n_entities") not in (None, len(entities)) or outs.get("n_triples") not in (None, len(triples)):
            add("C13", "outputs_counts_mismatch")

    # ---- C14 evidence bindings ----
    evbind = result.get("evidence")
    if not isinstance(evbind, list):
        add("C14", "evidence_not_list")
    else:
        exp_n = sum(len(ev_list(e.get("evidence"))) for e in entities) + sum(len(ev_list(t.get("evidence"))) for t in triples)
        if len(evbind) != exp_n:
            add("C14", "evidence_bindings_mismatch(%d_vs_%d)" % (len(evbind), exp_n))
        bad = 0
        for b in evbind:
            if not isinstance(b, dict) or not str(b.get("source_id") or "").strip() or \
                    not str(b.get("paragraph_id") or "").strip() or not str(b.get("quote") or "").strip():
                bad += 1
        if bad:
            add("C14", "evidence_binding_incomplete_%d" % bad)

    # ---- C15 uncertainties / conflicts / status ----
    for key in ("uncertainties", "unreported", "limitations"):
        v = result.get(key)
        if not isinstance(v, (list, dict)):
            add("C15", "%s_not_collection" % key)
    if isinstance(result.get("conflicts"), list) and result.get("conflicts") != conflicts:
        add("C15", "conflict_registry_mismatch")
    if status == "success" and problems:
        add("C15", "status_overclaim")

    # ---- C16 statistics ----
    stats = inner.get("statistics") if isinstance(inner.get("statistics"), dict) else {}
    by_type, by_pred = {}, {}
    for e in entities:
        by_type[str(e.get("type") or "")] = by_type.get(str(e.get("type") or ""), 0) + 1
    for t in triples:
        by_pred[str(t.get("predicate") or "")] = by_pred.get(str(t.get("predicate") or ""), 0) + 1
    exp_stats = {
        "n_entities": len(entities), "n_triples": len(triples), "n_merges": len(merges), "n_conflicts": len(conflicts),
        "n_merged": sum(1 for m in merges if m.get("decision") == "merged"),
        "n_not_merged": sum(1 for m in merges if m.get("decision") == "not_merged"),
        "n_queries": len(queries), "n_sources": len(sources), "n_paragraphs": len(paragraphs),
        "entities_by_type": by_type, "triples_by_predicate": by_pred,
    }
    if entities or triples:
        for k, v in exp_stats.items():
            if k in stats and stats.get(k) != v:
                add("C16", "stats_%s_mismatch" % k)
            if k in ("n_entities", "n_triples") and k not in stats:
                add("C16", "stats_%s_missing" % k)

    ran = [c for c in CHECKS if c not in ablated]
    return {"verdict": "PASS" if not problems else "FAIL", "problems": problems, "checks_run": ran,
            "ablated": sorted(ablated),
            "counts": {"entities": len(entities), "triples": len(triples), "merges": len(merges),
                       "conflicts": len(conflicts), "queries": len(queries), "n_problems": len(problems)}}


def parse_ablate(spec):
    out = set()
    if not spec:
        return out
    if spec.strip().lower() == "all":
        return set(CHECKS)
    for part in spec.split(","):
        p = part.strip().upper()
        if p.isdigit():
            p = "C%d" % int(p)
        if p in CHECKS:
            out.add(p)
    return out


def main():
    args = sys.argv[1:]
    result_path, work_dir, out_dir = "/app/output/result.json", "/app/work", None
    emit, quiet, ablate_spec = False, False, ""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--result" and i + 1 < len(args):
            result_path = args[i + 1]; i += 2
        elif a == "--work-dir" and i + 1 < len(args):
            work_dir = args[i + 1]; i += 2
        elif a == "--out-dir" and i + 1 < len(args):
            out_dir = args[i + 1]; i += 2
        elif a == "--emit-into":
            emit = True; i += 1
        elif a == "--ablate" and i + 1 < len(args):
            ablate_spec = args[i + 1]; i += 2
        elif a == "--quiet":
            quiet = True; i += 1
        else:
            i += 1
    out_dir = out_dir or os.path.dirname(os.path.abspath(result_path))
    ablated = parse_ablate(ablate_spec)
    result = {}
    try:
        if os.path.isfile(result_path):
            result = json.load(open(result_path, encoding="utf-8"))
    except Exception:
        result = {}
    if not isinstance(result, dict):
        result = {}
    corpus = {}
    try:
        cp = os.path.join(work_dir, "corpus.json")
        if os.path.isfile(cp):
            corpus = json.load(open(cp, encoding="utf-8"))
    except Exception:
        corpus = {}
    rep = run_checks(result, corpus if isinstance(corpus, dict) else {}, out_dir, ablated)
    if emit and not ablated:
        try:
            r = result
            r.setdefault("result", {})
            r["result"]["validator"] = {"verdict": rep["verdict"], "problems": rep["problems"],
                                        "checks_run": rep["checks_run"], "counts": rep["counts"]}
            r["validator_verdict"] = rep["verdict"]
            if rep["verdict"] == "PASS" and not rep["counts"]["n_problems"] and \
                    str(r.get("status") or "") in ("", "partial"):
                r["status"] = "success"
                if not str(r.get("status_reason") or "").strip() or "skeleton" in str(r.get("status_reason") or ""):
                    r["status_reason"] = "completed: C1-C16 mechanical audit PASS; deliverables nodes.csv/edges.csv/kg.json/kg_report.md/queries.md written"
            cr = r.get("change_record") if isinstance(r.get("change_record"), list) else []
            cr.append({"step": "S4", "action": "audit", "detail": "verdict=%s problems=%d" % (rep["verdict"], len(rep["problems"]))})
            r["change_record"] = cr
            with open(result_path, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
    if not quiet:
        print(json.dumps(rep, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"verdict": "FAIL", "problems": ["audit_crashed"],
                          "error": traceback.format_exc()[-600:]}, ensure_ascii=False))
        sys.exit(0)
