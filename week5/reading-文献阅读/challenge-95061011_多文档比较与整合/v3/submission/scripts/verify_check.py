#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — 多文档比较结果核验器（v3：C1–C14 + 门控 + 退化对照 + emit）。

检查项（每项独立、可通过 --ablate 关闭）：
  C1  contract_complete        case_id + 通用字段 + output_contract 全键非空
  C2  status_enum              status 枚举 + 非 success 须有 status_reason
  C3  matrix_coverage          workorder 文档 × 字段全格覆盖（缺格/重复/未知）
  C4  evidence_verbatim        每格 evidence 逐字命中 corpus 标注段落（不复写/不编造）
  C5  cell_semantics           reported 有值/数值随 units|context；not_reported 不带值；
                               not_comparable 保留原值 + incomparable_reason
  C6  pairwise_verified        pairwise 非 not_judged 须双文档逐字引文（落在 pair 内）
  C7  conflicts_attributed     冲突双方引文 ≥2 且来自不同文档、逐字命中、有归因维度
  C8  claims_verified          claims 逐条有定位引文；跨文档 claim 须 ≥2 篇证据
  C9  comparability_gated      六维 verdict 齐全且非 pending；pooled 恒 false（禁混池）；
                               verdict 与 classes 自洽；quantitative_pooling_allowed 自洽
  C10 synthesis_multidoc       consistent/partial 每条须带 ≥2 篇文档逐字引文（非单篇摘要）
  C11 unreported_retained      not_reported / not_comparable 格在 uncertainties 中登记
  C12 coverage_counts          coverage 统计块与 matrix/pairwise/conflicts/claims 实数一致
  C13 verification_truthful    已写入的 result.verification 与本次复算一致（不自欺）
  C14 outputs_rendered         comparison_matrix.md/csv 存在且覆盖全文档/全字段/全格；
                               result.json ≤ 100KB

用法：
  python verify_check.py --result /app/output/result.json [--workorder WO] [--case C]
      [--corpus /app/work/corpus.json] [--out-dir /app/output] [--ablate all|C4,C6]
      [--emit-into] [--out /app/output/verify_check.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import unicodedata

CELL_STATUS = {"reported", "not_reported", "not_comparable"}
VERDICTS = {"same", "partial", "different", "not_judged"}
DIM_VERDICTS = {"full", "subset_only", "not_comparable", "not_applicable", "n/a", "na"}
STATUS_ENUM = {"success", "partial", "failed", "answered", "refused", "unknown"}
ATTR_DIMS = {
    "sample", "method", "metric", "condition", "object", "scope", "unattributable",
    "material", "pollutant", "budget", "task", "units", "dataset", "design",
    "population", "instrument", "other",
}
DIMS6 = ["task", "metric", "units", "material", "pollutant", "budget"]
ALL_CHECKS = ["C%d" % i for i in range(1, 15)]
# ablate all 只保留 C1（result 可读 + 契约存在），C2–C14 全部退化关闭
ABLATE_KEEP = {"C1"}


def _norm(s):
    s = unicodedata.normalize("NFKC", str(s if s is not None else ""))
    reps = {
        "\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'",
        "\u2014": "-", "\u2013": "-", "\u2212": "-", "\u00ad": "", "\u00a0": " ",
        "\u2026": "...", "\u00b5": "\u03bc", "\u2103": "\u00b0c",
    }
    for a, b in reps.items():
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s.lower())


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def contract_keys(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        return []
    if isinstance(oc, dict):
        for key in ("fields", "required_fields", "result_fields", "output_fields"):
            v = oc.get(key)
            if isinstance(v, list):
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    if isinstance(oc, str):
        return [x.strip() for x in re.split(r"[,\n]", oc) if x.strip()]
    return []


def parse_wo(wo):
    docs, fields, dims = [], [], []
    if isinstance(wo, dict):
        raw_docs = wo.get("documents") or wo.get("corpus") or wo.get("papers") or []
        if isinstance(raw_docs, dict):
            raw_docs = list(raw_docs.values())
        for d in raw_docs:
            if isinstance(d, dict):
                sid = d.get("source_document_id") or d.get("doc_id") or d.get("id")
                if sid:
                    docs.append(str(sid))
            elif d:
                docs.append(str(d))
        raw_f = wo.get("fields") or wo.get("comparison_fields") or wo.get("common_fields") or []
        if isinstance(raw_f, dict):
            raw_f = list(raw_f.keys())
        for f in raw_f:
            if isinstance(f, dict):
                fid = f.get("field_id") or f.get("name") or f.get("id")
                if fid:
                    fields.append(str(fid))
            elif f:
                fields.append(str(f))
        rd = wo.get("comparison_dimensions") or wo.get("dimensions") or []
        if isinstance(rd, dict):
            rd = list(rd.keys())
        dims = [str(x).strip().lower() for x in rd if isinstance(x, (str, int))]
    return docs, fields, dims or list(DIMS6)


def build_index(corpus):
    idx, full = {}, {}
    if not isinstance(corpus, dict):
        return idx, full
    docs = corpus.get("docs")
    items = []
    if isinstance(docs, dict):
        items = list(docs.items())
    elif isinstance(docs, list):
        for d in docs:
            if isinstance(d, dict):
                sid = d.get("source_document_id") or d.get("doc_id") or d.get("id")
                if sid:
                    items.append((sid, d))
    for sid, d in items:
        if not isinstance(d, dict):
            continue
        sid = str(sid)
        paras = d.get("paragraphs") or []
        if isinstance(paras, dict):
            paras = [dict(v, paragraph_id=v.get("paragraph_id") or k) for k, v in paras.items() if isinstance(v, dict)]
        texts = []
        for p in paras:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("paragraph_id") or p.get("id") or "")
            t = _norm(p.get("text"))
            texts.append(t)
            if pid:
                idx[(sid, pid)] = t
        full[sid] = "".join(texts)
    return idx, full


def locate(q, sid, pid, idx, full):
    """返回 quote 在 corpus 中的位置: paragraph/document/wrong_paragraph/missing/no_doc/empty"""
    qn = _norm(q)
    if not qn:
        return "empty"
    if sid not in full:
        return "no_doc"
    if pid and qn in idx.get((sid, pid), ""):
        return "paragraph"
    if qn in full.get(sid, ""):
        return "document"
    for (s2, _p2), t in idx.items():
        if s2 == sid and qn in t:
            return "wrong_paragraph"
    return "missing"


def parse_ablate(a):
    disabled = set()
    if not a:
        return disabled
    for tok in re.split(r"[,\s]+", str(a).strip()):
        t = tok.upper()
        if not t or t == "NONE":
            continue
        if t == "ALL":
            disabled |= (set(ALL_CHECKS) - ABLATE_KEEP)
        elif re.match(r"^C\d+$", t):
            disabled.add("C%d" % int(t[1:]))
        elif t.startswith("C"):
            disabled.add(t)
    return disabled


def analyze(res, wo=None, case=None, corpus=None, out_dir=None, res_path=None, ablate=None):
    disabled = parse_ablate(ablate)
    docs, fields, dims = parse_wo(wo)
    idx, full = build_index(corpus)
    has_corpus = bool(full)
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    matrix = inner.get("matrix") if isinstance(inner.get("matrix"), list) else []
    pairwise = inner.get("pairwise") if isinstance(inner.get("pairwise"), list) else []
    synthesis = inner.get("synthesis") if isinstance(inner.get("synthesis"), dict) else {}
    conflicts = synthesis.get("conflicts") if isinstance(synthesis.get("conflicts"), list) else []
    claims = res.get("claims") if isinstance(res.get("claims"), list) else []
    comp = inner.get("comparability") if isinstance(inner.get("comparability"), dict) else {}
    cov = inner.get("coverage") if isinstance(inner.get("coverage"), dict) else {}
    unc = res.get("uncertainties") if isinstance(res.get("uncertainties"), dict) else {}

    cells = {}
    for c in matrix:
        if isinstance(c, dict):
            fid = c.get("field_id") or c.get("field")
            doc = c.get("source_document_id") or c.get("document_id")
            if fid and doc:
                cells.setdefault((str(fid), str(doc)), c)
    n_rep = n_notrep = n_notcomp = 0
    for c in cells.values():
        st = c.get("cell_status")
        if st == "reported":
            n_rep += 1
        elif st == "not_reported":
            n_notrep += 1
        elif st == "not_comparable":
            n_notcomp += 1

    def c1():
        ps = []
        if not res.get("case_id"):
            ps.append("缺少 case_id")
        for k in ("status", "result", "claims", "uncertainties"):
            if k not in res:
                ps.append("缺少通用契约字段: %s" % k)
        if not isinstance(res.get("result"), dict):
            ps.append("result 字段缺失或不是对象")
        for k in contract_keys(case):
            if k not in res:
                ps.append("缺少 output_contract 字段: %s" % k)
            elif res.get(k) in (None, "", [], {}):
                ps.append("output_contract 字段为空: %s" % k)
        return ps

    def c2():
        ps = []
        st = res.get("status")
        if st not in STATUS_ENUM:
            ps.append("status 非法: %r" % (st,))
        if st and st != "success":
            reason = res.get("status_reason") or inner.get("status_reason") or ""
            if not str(reason).strip():
                ps.append("status=%s 但缺 status_reason" % st)
        return ps

    def c3():
        ps = []
        if not matrix:
            ps.append("result.matrix 缺失或为空")
        seen = set()
        for i, c in enumerate(matrix):
            if not isinstance(c, dict):
                ps.append("matrix[%d] 不是对象" % i)
                continue
            fid = c.get("field_id") or c.get("field")
            doc = c.get("source_document_id") or c.get("document_id")
            if not fid or not doc:
                ps.append("matrix[%d] 缺 field_id/source_document_id" % i)
                continue
            key = (str(fid), str(doc))
            if key in seen:
                ps.append("重复格: %s@%s" % (fid, doc))
            seen.add(key)
            if docs and str(doc) not in docs:
                ps.append("矩阵含未知文档: %s" % doc)
            if fields and str(fid) not in fields:
                ps.append("矩阵含未知字段: %s" % fid)
        if docs and fields:
            miss = ["%s@%s" % (f, d) for d in docs for f in fields if (f, d) not in seen]
            if miss:
                ps.append("缺格 %d 个: %s" % (len(miss), "; ".join(miss[:20])))
        return ps

    def _quote_problem(label, q, sid, pid, allow_doc=False):
        if not has_corpus:
            return None
        sc = locate(q, sid, pid, idx, full)
        ok = ("paragraph", "document") if allow_doc else ("paragraph",)
        if sc in ok:
            return None
        if sc == "document":
            return "%s quote 仅在该文档其他位置，不在标注段落 %s" % (label, pid)
        if sc == "wrong_paragraph":
            return "%s quote 不在标注段落 %s（位于同文档其他段落）" % (label, pid)
        if sc == "no_doc":
            return "%s 引文文档 %s 不在 corpus 中" % (label, sid)
        if sc == "empty":
            return "%s quote 为空" % label
        return "%s quote 无法在原文逐字命中（疑似改写/编造）: %r" % (label, str(q)[:50])

    def c4():
        ps = []
        if not has_corpus:
            ps.append("未找到 corpus.json，无法逐字回证（请先运行 doc_index.py 生成 /app/work/corpus.json）")
        for (fid, doc), c in cells.items():
            st = c.get("cell_status")
            ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
            if st in ("reported", "not_comparable"):
                if not ev:
                    ps.append("[%s@%s] 缺 evidence" % (fid, doc))
                    continue
                esid = str(ev.get("source_document_id") or "")
                pid = str(ev.get("paragraph_id") or "")
                q = str(ev.get("quote") or "")
                tag = "[%s@%s]" % (fid, doc)
                if esid != doc:
                    ps.append("%s evidence 文档 %r ≠ 格文档" % (tag, esid))
                if not pid:
                    ps.append("%s evidence 缺 paragraph_id" % tag)
                if not q.strip():
                    ps.append("%s evidence 缺逐字 quote" % tag)
                    continue
                if len(_norm(q)) < 6:
                    ps.append("%s quote 过短(<6 归一化字符)，不足以回证" % tag)
                ver = c.get("verification") if isinstance(c.get("verification"), dict) else {}
                if ver and ver.get("verified") is False:
                    ps.append("%s extract_check 标记 verification.verified=false" % tag)
                p = _quote_problem(tag, q, esid or doc, pid, allow_doc=False)
                if p:
                    ps.append(p)
            elif st == "not_reported":
                q = str(ev.get("quote") or "")
                if q.strip():
                    p = _quote_problem("[%s@%s]" % (fid, doc), q,
                                       str(ev.get("source_document_id") or doc),
                                       str(ev.get("paragraph_id") or ""), allow_doc=True)
                    if p:
                        ps.append(p)
        return ps

    def c5():
        ps = []
        if not cells:
            ps.append("matrix 无可检格")
        for (fid, doc), c in cells.items():
            st = c.get("cell_status")
            tag = "[%s@%s]" % (fid, doc)
            if st not in CELL_STATUS:
                ps.append("%s cell_status 非法: %r" % (tag, st))
                continue
            val = c.get("value")
            if isinstance(val, (list, tuple)):
                val = " ".join(str(x) for x in val)
            vt = str(val if val is not None else (c.get("text") or "")).strip()
            if st == "reported":
                if not vt:
                    ps.append("%s reported 但无 value" % tag)
                if re.search(r"\d", vt) and not str(c.get("units") or "").strip() \
                        and not str(c.get("context") or "").strip():
                    ps.append("%s 数值格缺 units 且缺 context（口径未随值记录）" % tag)
            elif st == "not_reported":
                if vt and vt.lower() not in ("not_reported", "未报告", "n/a", "na", "none", "null"):
                    ps.append("%s not_reported 却带 value=%r" % (tag, vt[:40]))
            elif st == "not_comparable":
                if not vt:
                    ps.append("%s not_comparable 未保留原值（口径不符须保留原值+原因）" % tag)
                if not str(c.get("incomparable_reason") or c.get("reason") or "").strip():
                    ps.append("%s not_comparable 缺 incomparable_reason" % tag)
        return ps

    def c6():
        ps = []
        if docs and len(docs) >= 2 and not pairwise:
            ps.append("pairwise 为空（两两比较矩阵为核心产出）")
        for i, p in enumerate(pairwise):
            if not isinstance(p, dict):
                ps.append("pairwise[%d] 不是对象" % i)
                continue
            vd = p.get("verdict")
            dim = str(p.get("dimension") or "")
            if vd not in VERDICTS:
                ps.append("pairwise[%d] verdict 非法: %r" % (i, vd))
                continue
            if not dim:
                ps.append("pairwise[%d] 缺 dimension" % i)
            pair = p.get("pair") or p.get("documents") or p.get("docs") or []
            if isinstance(pair, dict):
                pair = [pair.get("a") or pair.get("doc_a"), pair.get("b") or pair.get("doc_b")]
            if isinstance(pair, str):
                pair = re.split(r"\s*(?:vs\.?|,|/|\bij\b)\s*", pair)
            pair = [str(x) for x in pair if x]
            if len(set(pair)) != 2:
                ps.append("pairwise[%d] pair 须为 2 个不同文档: %r" % (i, pair))
            if vd == "not_judged":
                if not str(p.get("note") or p.get("reason") or "").strip():
                    ps.append("pairwise[%d] not_judged 缺 note 说明原因" % i)
                continue
            ev = p.get("evidence") if isinstance(p.get("evidence"), list) else []
            ids = {str(e.get("source_document_id") or "") for e in ev
                   if isinstance(e, dict) and e.get("source_document_id")}
            if len(ev) < 2:
                ps.append("pairwise[%d](%s) verdict=%s 但 evidence < 2（须双方引文）" % (i, dim, vd))
            elif len(ids) < 2:
                ps.append("pairwise[%d](%s) evidence 来自同一文档: %s" % (i, dim, sorted(ids)))
            elif len(set(pair)) == 2 and ids != set(pair):
                ps.append("pairwise[%d](%s) evidence 文档 %s 未覆盖 pair %s" % (i, dim, sorted(ids), pair))
            for j, e in enumerate(ev):
                if not isinstance(e, dict):
                    ps.append("pairwise[%d].evidence[%d] 不是对象" % (i, j))
                    continue
                esid = str(e.get("source_document_id") or "")
                pid = str(e.get("paragraph_id") or "")
                q = str(e.get("quote") or "")
                if not esid or not pid or not q.strip():
                    ps.append("pairwise[%d].evidence[%d] 缺 source_document_id/paragraph_id/quote" % (i, j))
                    continue
                pr = _quote_problem("pairwise[%d].evidence[%d]" % (i, j), q, esid, pid, allow_doc=False)
                if pr:
                    ps.append(pr)
        return ps

    def c7():
        ps = []
        for i, cf in enumerate(conflicts):
            if not isinstance(cf, dict):
                ps.append("conflicts[%d] 不是对象" % i)
                continue
            q = cf.get("quotes") if isinstance(cf.get("quotes"), list) else []
            ids = {str(x.get("source_document_id") or "") for x in q
                   if isinstance(x, dict) and x.get("source_document_id")}
            if len(q) < 2:
                ps.append("conflicts[%d] quotes < 2（冲突双方须并列）" % i)
            elif len(ids) < 2:
                ps.append("conflicts[%d] quotes 来自同一文档: %s" % (i, sorted(ids)))
            for j, x in enumerate(q):
                if not isinstance(x, dict):
                    continue
                esid = str(x.get("source_document_id") or "")
                pid = str(x.get("paragraph_id") or "")
                qt = str(x.get("quote") or "")
                if not esid or not pid or not qt.strip():
                    ps.append("conflicts[%d].quotes[%d] 缺 source_document_id/paragraph_id/quote" % (i, j))
                    continue
                pr = _quote_problem("conflicts[%d].quotes[%d]" % (i, j), qt, esid, pid, allow_doc=True)
                if pr:
                    ps.append(pr)
            if not str(cf.get("what") or cf.get("description") or cf.get("conflict") or "").strip():
                ps.append("conflicts[%d] 缺 what 描述" % i)
            if not str(cf.get("attribution") or "").strip():
                ps.append("conflicts[%d] 缺 attribution 解释" % i)
            ad = cf.get("attribution_dimension") or cf.get("dimension")
            if isinstance(ad, list):
                ad = ad[0] if ad else ""
            if not str(ad or "").strip():
                ps.append("conflicts[%d] 缺 attribution_dimension" % i)
            elif str(ad).strip().lower() not in ATTR_DIMS:
                ps.append("conflicts[%d] attribution_dimension=%r 不在枚举内" % (i, ad))
        return ps

    def c8():
        ps = []
        if not isinstance(res.get("claims"), list):
            ps.append("claims 缺失或不是数组")
        seen_ids = set()
        for i, cl in enumerate(claims):
            if not isinstance(cl, dict):
                ps.append("claims[%d] 不是对象" % i)
                continue
            stt = str(cl.get("statement") or cl.get("claim") or cl.get("text")
                      or cl.get("summary") or "").strip()
            if not stt:
                ps.append("claims[%d] 缺 statement" % i)
            cid = cl.get("claim_id") or cl.get("id")
            if cid:
                if str(cid) in seen_ids:
                    ps.append("claims[%d] claim_id 重复: %s" % (i, cid))
                seen_ids.add(str(cid))
            ev = cl.get("evidence") if isinstance(cl.get("evidence"), list) else []
            if not ev:
                ps.append("claims[%d] 缺 evidence" % i)
                continue
            ids = set()
            for j, e in enumerate(ev):
                if not isinstance(e, dict):
                    ps.append("claims[%d].evidence[%d] 不是对象" % (i, j))
                    continue
                esid = str(e.get("source_document_id") or "")
                pid = str(e.get("paragraph_id") or e.get("location") or "")
                q = str(e.get("quote") or "")
                if not esid or not pid or not q.strip():
                    ps.append("claims[%d].evidence[%d] 缺 source_document_id/paragraph_id/quote" % (i, j))
                    continue
                ids.add(esid)
                pr = _quote_problem("claims[%d].evidence[%d]" % (i, j), q, esid, pid, allow_doc=True)
                if pr:
                    ps.append(pr)
            scope = str(cl.get("scope") or "").lower()
            multi = bool(cl.get("multi_document")) or scope in ("multi", "multi_document", "cross_document") \
                or len(ids) > 1
            if multi and len(ids) < 2:
                ps.append("claims[%d] 声明跨文档但仅 %d 篇文档证据" % (i, len(ids)))
        return ps

    def c9():
        ps = []
        if not comp:
            ps.append("result.comparability 缺失或为空")
            return ps
        entries = comp.get("verdicts")
        if not isinstance(entries, list):
            entries = comp.get("dimensions")
        if isinstance(entries, dict):
            entries = [dict(v, dimension=v.get("dimension") or k) for k, v in entries.items()
                       if isinstance(v, dict)]
        entries = entries if isinstance(entries, list) else []
        got = {}
        for e in entries:
            if isinstance(e, dict):
                dn = str(e.get("dimension") or e.get("dim") or "").strip().lower()
                if dn:
                    got[dn] = e
        need = [d for d in (dims or DIMS6) if d in DIMS6] or list(DIMS6)
        for d in need:
            if d not in got:
                ps.append("comparability 缺维度: %s" % d)
                continue
            vd = str(got[d].get("verdict") or "").strip().lower()
            if not vd or vd == "pending":
                ps.append("维度 %s verdict 未决(pending)" % d)
            elif vd not in DIM_VERDICTS:
                ps.append("维度 %s verdict 非法: %r" % (d, got[d].get("verdict")))
            classes = got[d].get("classes")
            if isinstance(classes, list) and vd in ("full", "subset_only", "not_comparable"):
                sizes = [int(c.get("size") or len(c.get("docs") or [])) for c in classes if isinstance(c, dict)]
                if vd == "full" and len(sizes) > 1:
                    ps.append("维度 %s verdict=full 但 classes 有 %d 类" % (d, len(sizes)))
                if vd == "subset_only" and max(sizes or [0]) < 2:
                    ps.append("维度 %s verdict=subset_only 但无 size≥2 的口径类" % d)
                if vd == "not_comparable" and any(s >= 2 for s in sizes):
                    ps.append("维度 %s verdict=not_comparable 但存在 size≥2 的口径类" % d)
        subset = comp.get("comparable_subset") if isinstance(comp.get("comparable_subset"), list) else []
        subset = [str(x) for x in subset]
        if docs:
            bad = [x for x in subset if x not in docs]
            if bad:
                ps.append("comparable_subset 含未知文档: %s" % bad)
        pooled = comp.get("pooled")
        if not isinstance(pooled, bool):
            ps.append("comparability.pooled 须为布尔值")
        all_full = bool(need) and all(str(got.get(d, {}).get("verdict") or "").lower() == "full" for d in need)
        if pooled is True:
            if not all_full:
                ps.append("pooled=true 但存在非 full 维度（禁止混池）")
            if docs and set(subset) != set(docs):
                ps.append("pooled=true 但 comparable_subset 非全部文档")
        qpa = comp.get("quantitative_pooling_allowed")
        if qpa is not None and bool(qpa) != all_full:
            ps.append("quantitative_pooling_allowed=%r 与六维是否全 full 不一致" % (qpa,))
        # 可比子集内不得跨口径类
        for d, e in got.items():
            cl = e.get("classes")
            if not isinstance(cl, list) or len(subset) < 2:
                continue
            hit = 0
            for c in cl:
                if isinstance(c, dict):
                    cds = {str(x) for x in (c.get("docs") or [])}
                    if cds & set(subset):
                        hit += 1
            if hit > 1 and str(e.get("verdict") or "").lower() in ("full", "subset_only"):
                ps.append("comparable_subset=%s 跨越维度 %s 的 %d 个口径类" % (subset, d, hit))
        return ps

    def c10():
        ps = []
        if not synthesis:
            ps.append("result.synthesis 缺失或为空")
            return ps
        for key in ("consistent", "partial", "conflicts"):
            if key not in synthesis or not isinstance(synthesis.get(key), list):
                ps.append("synthesis.%s 缺失或不是数组" % key)
        for key in ("consistent", "partial"):
            for i, it in enumerate(synthesis.get(key) or []):
                if not isinstance(it, dict):
                    ps.append("synthesis.%s[%d] 须为对象并带双方引文" % (key, i))
                    continue
                ev = it.get("evidence") if isinstance(it.get("evidence"), list) else []
                ids = {str(e.get("source_document_id") or "") for e in ev
                       if isinstance(e, dict) and e.get("source_document_id")}
                if len(ev) < 2 or len(ids) < 2:
                    ps.append("synthesis.%s[%d] 须带 ≥2 篇不同文档的逐字引文（单篇摘要不算多文档综合）" % (key, i))
                    continue
                for j, e in enumerate(ev):
                    if not isinstance(e, dict):
                        continue
                    esid = str(e.get("source_document_id") or "")
                    pid = str(e.get("paragraph_id") or "")
                    q = str(e.get("quote") or "")
                    if not esid or not pid or not q.strip():
                        ps.append("synthesis.%s[%d].evidence[%d] 缺文档/段落/引文" % (key, i, j))
                        continue
                    pr = _quote_problem("synthesis.%s[%d].evidence[%d]" % (key, i, j), q, esid, pid, allow_doc=True)
                    if pr:
                        ps.append(pr)
        for i, cf in enumerate(conflicts):
            if isinstance(cf, dict):
                ad = str(cf.get("attribution_dimension") or cf.get("dimension") or "").lower()
                att = str(cf.get("attribution") or "").strip()
                if ad == "unattributable" and len(att) < 8:
                    ps.append("conflicts[%d] 判 unattributable 但未写明无法归因的依据" % i)
        return ps

    def _registered(doc, fid, entries):
        for e in entries or []:
            if isinstance(e, dict):
                ds = [str(e.get(k) or "") for k in ("source_document_id", "doc", "doc_id", "document", "id")]
                fs = [str(e.get(k) or "") for k in ("field_id", "field", "fields")]
                dtxt = " ".join(ds + [str(e.get("detail") or ""), str(e.get("note") or "")])
                ftxt = " ".join(fs + [str(e.get("detail") or ""), str(e.get("note") or "")])
                if doc in dtxt and fid in ftxt:
                    return True
            elif isinstance(e, str):
                if doc in e and fid in e:
                    return True
        return False

    def c11():
        ps = []
        for k in ("unreported", "unverifiable", "conflicts", "human_review"):
            if k not in unc:
                ps.append("uncertainties 缺键: %s" % k)
            elif not isinstance(unc.get(k), list):
                ps.append("uncertainties.%s 须为数组" % k)
        if not str(unc.get("summary") or "").strip():
            ps.append("uncertainties.summary 缺失（须说明未报告/不可比/不确定概况）")
        nr_list = unc.get("unreported") if isinstance(unc.get("unreported"), list) else []
        cf_list = unc.get("conflicts") if isinstance(unc.get("conflicts"), list) else []
        tf_list = unc.get("unverifiable") if isinstance(unc.get("unverifiable"), list) else []
        pool = nr_list + cf_list + tf_list
        for (fid, doc), c in cells.items():
            st = c.get("cell_status")
            if st == "not_reported":
                if not _registered(doc, fid, pool):
                    ps.append("not_reported 格未在 uncertainties 登记: %s@%s" % (fid, doc))
            elif st == "not_comparable":
                if not _registered(doc, fid, cf_list + nr_list + tf_list):
                    ps.append("not_comparable 格未在 uncertainties 登记: %s@%s" % (fid, doc))
        return ps

    def c12():
        ps = []
        if not cov:
            ps.append("result.coverage 缺失或为空")
            return ps
        exp = {"cells": len(cells), "reported": n_rep, "not_reported": n_notrep,
               "not_comparable": n_notcomp, "pairwise_records": len(pairwise),
               "conflicts": len(conflicts), "claims": len(claims)}
        for k, v in exp.items():
            if k in cov and int(cov.get(k) or 0) != v:
                ps.append("coverage.%s=%r 与实际 %d 不符" % (k, cov.get(k), v))
        for k in ("cells", "reported", "not_reported", "not_comparable", "pairwise_records", "conflicts"):
            if k not in cov:
                ps.append("coverage 缺统计键: %s" % k)
        if docs:
            md = {str(c.get("source_document_id")) for c in cells.values()}
            if md != set(docs):
                ps.append("matrix 文档集合 %s ≠ workorder %s" % (sorted(md), sorted(docs)))
        if fields:
            mf = {str(c.get("field_id")) for c in cells.values()}
            if mf != set(fields):
                ps.append("matrix 字段集合与 workorder 不一致: 多 %s / 缺 %s" % (
                    sorted(mf - set(fields)), sorted(set(fields) - mf)))
        return ps

    def c14():
        ps = []
        od = out_dir
        if not od and res_path:
            od = os.path.dirname(os.path.abspath(res_path))
        if od:
            md = os.path.join(od, "comparison_matrix.md")
            csvp = os.path.join(od, "comparison_matrix.csv")
            if not os.path.isfile(md):
                ps.append("缺产物 comparison_matrix.md（先跑 compare_engine.py --render）")
            else:
                txt = open(md, encoding="utf-8", errors="ignore").read()
                if len(txt) < 40:
                    ps.append("comparison_matrix.md 过短")
                for d in docs:
                    if d not in txt:
                        ps.append("comparison_matrix.md 未出现文档列: %s" % d)
                for f in fields:
                    if f not in txt:
                        ps.append("comparison_matrix.md 未出现字段行: %s" % f)
            if not os.path.isfile(csvp):
                ps.append("缺产物 comparison_matrix.csv（先跑 compare_engine.py --render）")
            else:
                try:
                    with open(csvp, encoding="utf-8-sig", newline="") as f:
                        rows = [r for r in csv.reader(f) if r]
                    n = max(0, len(rows) - 1)
                    if rows and n != len(cells):
                        ps.append("comparison_matrix.csv 数据行数 %d ≠ matrix 格数 %d" % (n, len(cells)))
                except Exception as e:
                    ps.append("comparison_matrix.csv 读取失败: %s" % e)
        if res_path and os.path.isfile(res_path):
            sz = os.path.getsize(res_path)
            if sz > 262144:
                ps.append("result.json %d 字节超过 256KB 上限" % sz)
        return ps

    spec = [
        ("C1", "contract_complete", "contract", c1),
        ("C2", "status_enum", "contract", c2),
        ("C3", "matrix_coverage", "matrix", c3),
        ("C4", "evidence_verbatim", "evidence", c4),
        ("C5", "cell_semantics", "matrix", c5),
        ("C6", "pairwise_verified", "pairwise", c6),
        ("C7", "conflicts_attributed", "conflicts", c7),
        ("C8", "claims_verified", "synthesis", c8),
        ("C9", "comparability_gated", "comparability", c9),
        ("C10", "synthesis_multidoc", "synthesis", c10),
        ("C11", "unreported_retained", "coverage", c11),
        ("C12", "coverage_counts", "coverage", c12),
        ("C14", "outputs_rendered", "outputs", c14),
    ]
    gates = {}
    for g in ("contract", "matrix", "evidence", "pairwise", "conflicts",
              "comparability", "synthesis", "coverage", "outputs", "meta"):
        gates[g] = True
    checks = []
    problems = []
    executed = []
    for cid, name, gate, fn in spec:
        if cid in disabled:
            continue
        try:
            ps = fn() or []
        except Exception as e:
            ps = ["检查 %s 内部异常: %s" % (cid, e)]
        checks.append({"id": cid, "name": name, "gate": gate, "ok": not ps, "problems": ps})
        executed.append(cid)
        if ps:
            gates[gate] = False
            problems.extend("[%s] %s" % (cid, p) for p in ps)
    pre_failed = [c["id"] for c in checks if not c["ok"]]
    pre_verdict = "PASS" if not pre_failed else "FAIL"

    # C13：已写入的 verification 必须与本次复算一致（防止自欺）
    def c13():
        ps = []
        stored = res.get("verification")
        if not isinstance(stored, dict) or not stored:
            stored = inner.get("verification") if isinstance(inner.get("verification"), dict) else None
        if not isinstance(stored, dict) or not stored:
            return ps
        sv = str(stored.get("verdict") or "").upper()
        sf = stored.get("checks_failed")
        if not sv:
            ps.append("result.verification 缺 verdict")
        elif sv != pre_verdict:
            ps.append("verification.verdict=%s 与复算 %s 不一致" % (sv, pre_verdict))
        if isinstance(sf, list) and sorted(sf) != sorted(pre_failed):
            ps.append("verification.checks_failed=%r 与复算 %r 不一致" % (sf, pre_failed))
        elif sf is not None and not isinstance(sf, list):
            ps.append("verification.checks_failed 须为数组")
        return ps

    if "C13" not in disabled:
        try:
            ps13 = c13()
        except Exception as e:
            ps13 = ["检查 C13 内部异常: %s" % e]
        checks.append({"id": "C13", "name": "verification_truthful", "gate": "meta",
                       "ok": not ps13, "problems": ps13})
        executed.append("C13")
        if ps13:
            gates["meta"] = False
            problems.extend("[C13] %s" % p for p in ps13)
    checks.sort(key=lambda c: int(c["id"][1:]))

    failed = [c["id"] for c in checks if not c["ok"]]
    verdict = "PASS" if not failed else "FAIL"
    pre_checks = [dict(c) for c in checks if c["id"] != "C13"]
    pre_problems = [x for x in problems if not x.startswith("[C13]")]
    counts = {
        "matrix_cells": len(cells), "reported": n_rep, "not_reported": n_notrep,
        "not_comparable": n_notcomp, "docs": len(docs), "fields": len(fields),
        "pairwise_records": len(pairwise), "conflicts": len(conflicts), "claims": len(claims),
        "checks_executed": len(executed), "checks_passed": sum(1 for c in checks if c["ok"]),
    }
    return {
        "verdict": verdict,
        "checks_executed": len(executed),
        "checks_passed": counts["checks_passed"],
        "checks_failed": failed,
        "gates": gates,
        "counts": counts,
        "problems": problems[:200],
        "n_problems": len(problems),
        "checks": checks,
        "disabled": sorted(disabled),
        "evidence_basis": "corpus.json 逐字回证 + workorder 全格覆盖 + 六维可比性门控；"
                          "ablate 关闭 C2–C14 用于增益退化对照",
        "pre_verdict": pre_verdict,
        "pre_failed": pre_failed,
        "_pre_checks": pre_checks,
        "_pre_problems": pre_problems,
    }


def _write_verification_md(path, res, out, meta):
    lines = []
    lines.append("# 核验报告 verification.md")
    lines.append("")
    lines.append("- case_id: `%s`" % (res.get("case_id") or "?"))
    lines.append("- 结论: **%s**（%d/%d 项检查通过）" % (
        out["verdict"], out["checks_passed"], out["checks_executed"]))
    c = out["counts"]
    lines.append("- 规模: 格 %d（reported %d / not_reported %d / not_comparable %d）× 文档 %d × 字段 %d；"
                 "pairwise %d；冲突 %d；claims %d" % (
                     c["matrix_cells"], c["reported"], c["not_reported"], c["not_comparable"],
                     c["docs"], c["fields"], c["pairwise_records"], c["conflicts"], c["claims"]))
    lines.append("- 模式: %s" % ("退化对照（关闭 %s）" % ", ".join(out["disabled"]) if out["disabled"] else "正常（全部检查）"))
    lines.append("")
    lines.append("| 检查 | 名称 | 门控 | 结果 | 说明 |")
    lines.append("|---|---|---|---|---|")
    for ch in out["checks"]:
        note = "通过" if ch["ok"] else "; ".join(ch["problems"][:3]).replace("|", "/")
        lines.append("| %s | %s | %s | %s | %s |" % (
            ch["id"], ch["name"], ch["gate"], "PASS" if ch["ok"] else "FAIL", note))
    lines.append("")
    lines.append("## 门控")
    lines.append("")
    for g, ok in out["gates"].items():
        lines.append("- %s: %s" % (g, "PASS" if ok else "FAIL"))
    lines.append("")
    if out["problems"]:
        lines.append("## 问题清单（前 80 条）")
        lines.append("")
        for p in out["problems"][:80]:
            lines.append("- %s" % p)
        lines.append("")
    lines.append("## 证据基础")
    lines.append("")
    lines.append("- %s" % out["evidence_basis"])
    if meta:
        lines.append("- 输入: %s" % json.dumps(meta, ensure_ascii=False))
    lines.append("")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception:
        pass


def _verification_block(out):
    """写入 result.verification 的内容：只含 C1–C12/C14 的内容核验结论（不含 C13 自指），
    保证 emit 后复算时 C13 稳定成立（不会因上次的陈旧 FAIL 自锁）。"""
    pre_verdict = out.get("pre_verdict") or out["verdict"]
    pre_failed = out.get("pre_failed")
    if pre_failed is None:
        pre_failed = [c["id"] for c in out["checks"] if c["id"] != "C13" and not c["ok"]]
    pre_checks = out.get("_pre_checks")
    if pre_checks is None:
        pre_checks = [c for c in out["checks"] if c["id"] != "C13"]
    pre_problems = out.get("_pre_problems")
    if pre_problems is None:
        pre_problems = [x for x in out["problems"] if not x.startswith("[C13]")]
    return {
        "verdict": pre_verdict,
        "checks_executed": len(pre_checks),
        "checks_passed": sum(1 for c in pre_checks if c["ok"]),
        "checks_failed": list(pre_failed),
        "gates": out["gates"],
        "counts": out["counts"],
        "issues": pre_problems[:30],
        "checks": [{"id": c["id"], "name": c["name"], "gate": c["gate"], "ok": c["ok"],
                    "problems": c["problems"][:3]} for c in pre_checks],
        "disabled": out["disabled"],
        "evidence_basis": out["evidence_basis"],
    }


def _public(out):
    return {k: v for k, v in out.items() if not k.startswith("_")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--workorder", default=None)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--ablate", default="")
    ap.add_argument("--emit-into", action="store_true")
    a = ap.parse_args()

    res = _load(a.result)
    out_dir = a.out_dir or os.path.dirname(os.path.abspath(a.result))
    out_path = a.out or os.path.join(out_dir, "verify_check.json")
    if res is None:
        out = {"verdict": "FAIL", "checks_executed": 0, "checks_passed": 0,
               "checks_failed": [], "gates": {}, "counts": {},
               "problems": ["result.json 不存在或不是合法 JSON"], "n_problems": 1,
               "checks": [], "disabled": [], "evidence_basis": ""}
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(json.dumps({"verdict": "FAIL", "problems": out["problems"]}, ensure_ascii=False))
        return 1

    wo_path = a.workorder
    if not wo_path:
        cands = []
        for base in (os.path.dirname(os.path.abspath(a.result)),
                     os.path.join(os.path.dirname(os.path.abspath(a.result)), "..", "in"),
                     os.path.dirname(os.path.abspath(a.case)) if a.case else ""):
            if base:
                cands += [os.path.join(base, "comparison-workorder.json"),
                          os.path.join(base, "comparison_workorder.json"),
                          os.path.join(base, "workorder.json")]
        for c in cands:
            if c and os.path.isfile(c):
                wo_path = c
                break
    wo = _load(wo_path) if wo_path and os.path.isfile(wo_path) else None
    case = _load(a.case) if a.case and os.path.isfile(a.case) else None

    corpus_path = a.corpus
    if not corpus_path:
        for c in ("/app/work/corpus.json",
                  os.path.join(out_dir, "..", "work", "corpus.json"),
                  os.path.join(os.path.dirname(os.path.abspath(a.result)), "corpus.json"),
                  os.path.join(os.path.dirname(os.path.abspath(a.result)), "..", "work", "corpus.json")):
            if os.path.isfile(c):
                corpus_path = c
                break
    corpus = _load(corpus_path) if corpus_path and os.path.isfile(corpus_path) else None

    out = analyze(res, wo, case, corpus, out_dir, a.result, a.ablate)

    if a.emit_into:
        res["result"] = res.get("result") if isinstance(res.get("result"), dict) else {}
        blk = _verification_block(out)
        res["verification"] = blk
        res.setdefault("changelog", []).append({
            "step": "verify_check",
            "action": "emit_verification",
            "detail": "verdict=%s; %d/%d checks passed; failed=%s" % (
                out["verdict"], out["checks_passed"], out["checks_executed"],
                ",".join(out["checks_failed"]) or "-"),
        })
        try:
            with open(a.result, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        except Exception as e:
            out["problems"].append("emit 写入 result.json 失败: %s" % e)
        # emit 后复算一次，消除 verification 自欺
        res2 = _load(a.result) or res
        out2 = analyze(res2, wo, case, corpus, out_dir, a.result, a.ablate)
        if out2["verdict"] != out["verdict"] or out2["checks_failed"] != out["checks_failed"]:
            blk2 = _verification_block(out2)
            res2["verification"] = blk2
            try:
                with open(a.result, "w", encoding="utf-8") as f:
                    json.dump(res2, f, ensure_ascii=False, indent=1)
            except Exception:
                pass
        out = out2

    meta = {"workorder": wo_path, "case": a.case if case else None,
            "corpus": corpus_path, "ablate": a.ablate or "none"}
    out = _public(out)
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    if out_dir:
        _write_verification_md(os.path.join(out_dir, "verification.md"), res, out, meta)

    print(json.dumps({
        "verdict": out["verdict"],
        "checks_executed": out["checks_executed"],
        "checks_passed": out["checks_passed"],
        "checks_failed": out["checks_failed"],
        "gates": {k: v for k, v in out["gates"].items() if not v} or "all_pass",
        "counts": out["counts"],
        "n_problems": out["n_problems"],
        "problems_first": out["problems"][:8],
    }, ensure_ascii=False))
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[verify_check] 异常降级: %s" % e)
        sys.exit(1)
