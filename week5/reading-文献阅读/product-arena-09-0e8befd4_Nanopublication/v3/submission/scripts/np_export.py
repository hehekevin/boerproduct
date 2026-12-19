#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""np_export.py — 把模型语义抽取的断言清单落成 result.json + 四命名图 nanopubs.trig + 对照表。

输入：/app/work/assertions.json（由模型按 SKILL.md 语义抽取后写入，脚本不做任何语义抽取）：
  {"case_id": "...", "assertions": [ {id, statement, subject, predicate, object, qualifiers,
    kinds, falsifiable, assertion_strength, hedging_markers, numeric_items, evidence_quote,
    evidence_location{page,page_basis,section,paragraph,sentence,figure}, evidence_type,
    inference_note, confidence_basis, support, source_id, verification, drop_reason}, ... ],
   "relation_map": [{"phrase":"...","predicate":"...","reason":"..."}] }
也兼容模型直接把断言写在 /app/output/result.json 的 result.assertions 里（回读合并）。

输出：
  /app/output/result.json              断言、evidence、statistics、outputs（只补/回填这些键）
  /app/output/nanopubs.trig            每条可导出断言一个四命名图 nanopublication（head/assertion/provenance/pubinfo）
  /app/output/assertion-source-table.md 断言-原文对照表（与 TriG 条目一致）

纯标准库；退出码恒 0（判据看 verify 输出与 validator_verdict）；失败也保留已有 result.json。
"""
import json
import os
import re
import sys
import traceback
from datetime import datetime, timezone

REL_WORDS = {
    "increases": "increases", "increase": "increases", "decreases": "decreases", "decrease": "decreases",
    "associatedwith": "associatedWith", "associated_with": "associatedWith", "correlateswith": "associatedWith",
    "causes": "causes", "cause": "causes", "treats": "treats", "expresses": "expresses",
    "locatedin": "locatedIn", "measuredas": "measuredAs", "reportsmethod": "reportsMethod",
    "inhibits": "inhibits", "promotes": "promotes", "nominhibition": "inhibits", "rel_no_effect": "rel_no_effect",
    "rel_no_change": "rel_no_change",
}
PREFIXES = """@prefix np:      <http://www.nanopub.org/nschema#> .
@prefix prov:    <http://www.w3.org/ns/prov#> .
@prefix pav:     <http://purl.org/pav/> .
@prefix dcterms: <http://purl.org/dc/terms/> .
@prefix foaf:    <http://xmlns.com/foaf/0.1/> .
@prefix rdfs:    <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:     <http://www.w3.org/2001/XMLSchema#> .
@prefix skos:    <http://www.w3.org/2004/02/skos/core#> .
@prefix npex:    <https://w3id.org/np/LOCAL/ns#> .
"""


def slug(s, maxlen=48):
    out = re.sub(r"[^A-Za-z0-9]+", "_", str(s or "")).strip("_")
    return (out[:maxlen] or "x")


def esc(s):
    s = str(s if s is not None else "")
    s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return s


def pred_of(a):
    p = str(a.get("predicate") or "").strip()
    if not p:
        return "npex:associatedWith"
    p = re.split(r"[:#/]", p)[-1]
    name = REL_WORDS.get(p.lower())
    if not name:
        name = re.sub(r"[^A-Za-z0-9_]+", "_", p).strip("_") or "associatedWith"
    return "npex:" + name


def loc_fields(a):
    loc = a.get("evidence_location")
    if isinstance(loc, dict):
        return loc
    if isinstance(loc, str):
        m = re.search(r"page\s*([^,;]+)", loc, re.I)
        para = re.search(r"(?:para(?:graph)?)\s*([0-9]+)", loc, re.I)
        return {"page": m.group(1).strip() if m else "", "paragraph": int(para.group(1)) if para else "",
                "section": "", "sentence": "", "page_basis": ""}
    return {}


def loc_text(loc):
    parts = []
    for k in ("page", "section", "paragraph", "sentence", "figure"):
        v = loc.get(k)
        if v not in (None, ""):
            parts.append("%s=%s" % (k, v))
    return ", ".join(parts) if parts else "not_specified"


def hlist(a):
    h = a.get("hedging_markers")
    if isinstance(h, list):
        return [str(x) for x in h if str(x).strip()] or ["none"]
    if isinstance(h, str) and h.strip():
        return [h.strip()]
    return ["none"]


def exportable(a):
    sup = str(a.get("support") or "").lower()
    if sup == "unsupported":
        return False
    if str(a.get("verification") or "").lower() == "dropped":
        return False
    return bool(str(a.get("statement") or "").strip()) and bool(str(a.get("evidence_quote") or "").strip())


def build_trig(case_id, assertions, source):
    cid = slug(case_id, 60)
    uri_base = "https://w3id.org/np/LOCAL/%s/" % cid
    entity_base = uri_base + "entity/"
    lines = [PREFIXES]
    ts = os.environ.get("NANOPUB_TIME") or "2026-01-01T00:00:00Z"
    papers = {str(p.get("source_id")): p for p in source.get("papers", []) if isinstance(p, dict)}
    used_papers = set()
    descs = []
    n = 0
    for a in assertions:
        if not exportable(a):
            continue
        n += 1
        np_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(a.get("id") or ("NP%03d" % n)))
        base = uri_base + np_id
        b = "<%s>" % base
        subj_txt = str(a.get("subject") or "").strip() or "unspecified subject"
        obj_txt = str(a.get("object") or "").strip() or "unspecified object"
        s_uri = "<%s>" % (entity_base + slug(subj_txt))
        o_uri = "<%s>" % (entity_base + slug(obj_txt))
        pred = pred_of(a)
        sid = str(a.get("source_id") or "")
        pinfo = papers.get(sid) or (next(iter(papers.values())) if papers else {})
        if sid:
            used_papers.add(sid)
        doi = str(pinfo.get("doi") or "").strip()
        src_uri = "<https://doi.org/%s>" % doi if doi else "<%ssource/%s>" % (uri_base, slug(sid or "source"))
        loc = loc_fields(a)
        strength = str(a.get("assertion_strength") or "suggestive")
        etype = str(a.get("evidence_type") or "direct")
        quals = a.get("qualifiers") if isinstance(a.get("qualifiers"), list) else []

        # head graph: 命名图为 nanopub 本体 URI
        lines.append("%s {" % b)
        lines.append("  %s a np:Nanopublication ;" % b)
        lines.append("    np:hasAssertion <%s#assertion> ;" % base)
        lines.append("    np:hasProvenance <%s#provenance> ;" % base)
        lines.append("    np:hasPublicationInfo <%s#pubinfo> ." % base)
        lines.append("}")
        # assertion graph
        lines.append("<%s#assertion> {" % base)
        lines.append("  %s %s %s ." % (s_uri, pred, o_uri))
        lines.append('  %s rdfs:label "%s" .' % (s_uri, esc(a.get("statement", ""))))
        for q in quals:
            lines.append('  %s npex:qualifier "%s" .' % (s_uri, esc(q)))
        lines.append("}")
        # provenance graph
        lines.append("<%s#provenance> {" % base)
        lines.append("  <%s#assertion> prov:wasDerivedFrom %s ;" % (base, src_uri))
        lines.append('    npex:evidenceQuote "%s" ;' % esc(a.get("evidence_quote", "")))
        lines.append('    npex:evidenceLocation "%s" ;' % esc(loc_text(loc)))
        lines.append('    npex:pageBasis "%s" ;' % esc(loc.get("page_basis") or ("paper" if loc.get("page") else "unspecified")))
        lines.append('    npex:assertionStrength "%s" ;' % esc(strength))
        lines.append('    npex:hedgingMarkers "%s" ;' % esc(",".join(hlist(a))))
        lines.append('    npex:evidenceType "%s" ;' % esc(etype))
        lines.append('    npex:confidenceBasis "%s" ;' % esc(a.get("confidence_basis", "")))
        lines.append('    npex:sourceId "%s" ;' % esc(sid))
        lines.append('    npex:subject "%s" ;' % esc(subj_txt))
        lines.append('    npex:predicate "%s" ;' % esc(pred))
        lines.append('    npex:object "%s" .' % esc(obj_txt))
        lines.append("}")
        # pubinfo graph
        lines.append("<%s#pubinfo> {" % base)
        lines.append("  %s pav:createdBy npex:extractionAgent ;" % b)
        lines.append('    prov:generatedAtTime "%s"^^xsd:dateTime ;' % ts)
        lines.append("    dcterms:license <https://creativecommons.org/licenses/by/4.0/> ;")
        lines.append("    foaf:primaryTopic %s ." % s_uri)
        lines.append("}")
        lines.append("")
        descs.append({"id": str(a.get("id") or ""), "nanopub_uri": base,
                      "assertion_graph": base + "#assertion",
                      "provenance_graph": base + "#provenance",
                      "pubinfo_graph": base + "#pubinfo",
                      "subject": subj_txt, "predicate": pred, "object": obj_txt,
                      "assertion_strength": strength, "source_id": sid})

    # 来源题录辅助图（不含四图片段，validate_np 自动跳过四图校验）
    for sid in sorted(used_papers):
        p = papers.get(sid) or {}
        lines.append("<%ssource/%s> {" % (uri_base, slug(sid)))
        lines.append("  <%ssource/%s> a dcterms:BibliographicResource ;" % (uri_base, slug(sid)))
        lines.append('    npex:sourceId "%s" ;' % esc(sid))
        lines.append('    dcterms:title "%s" ;' % esc(p.get("title") or ""))
        lines.append('    dcterms:identifier "%s" ;' % esc(p.get("doi") or p.get("path") or sid))
        lines.append('    dcterms:date "%s" .' % esc(p.get("year") or ""))
        lines.append("}")
        lines.append("")
    lines.append("npex:extractionAgent a prov:SoftwareAgent ;")
    lines.append('  rdfs:label "nanopub-assertion-extractor v3" .')
    return "\n".join(lines) + "\n", n, descs


def build_table(case_id, assertions):
    rows = ["# 断言-原文对照表（%s）" % case_id, "",
            "> 本表由 np_export.py 从 assertions.json 机械生成，与 nanopubs.trig 同源、条目一致。", "",
            "| id | 断言（保留原文强度/限定） | 主体 | 关系 | 客体 | 强度 | 证据引文 | 定位 | 类型 | 支撑 |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for a in assertions:
        if not exportable(a):
            continue
        loc = loc_fields(a)
        rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            a.get("id", ""), str(a.get("statement", "")).replace("|", "\\|"),
            str(a.get("subject", "")).replace("|", "\\|"), pred_of(a),
            str(a.get("object", "")).replace("|", "\\|"), a.get("assertion_strength", ""),
            str(a.get("evidence_quote", "")).replace("|", "\\|"), loc_text(loc).replace("|", "\\|"),
            a.get("evidence_type", ""), a.get("support", "")))
    unsup = [a for a in assertions if not exportable(a)]
    if unsup:
        rows += ["", "## 未导出断言（无证据/已删除，登记于 uncertainties 或 unreported）", "",
                 "| id | 断言 | support | 原因 |", "|---|---|---|---|"]
        for a in unsup:
            rows.append("| %s | %s | %s | %s |" % (
                a.get("id", ""), str(a.get("statement", "")).replace("|", "\\|")[:120],
                a.get("support", ""), str(a.get("drop_reason") or a.get("inference_note") or "").replace("|", "\\|")[:120]))
    return "\n".join(rows) + "\n"


def merge_contract(result, contract_fields, assertions, evidence):
    """把契约声明的字段补上内容（未识别的保留原占位）。"""
    for k in contract_fields:
        kl = k.lower()
        if any(w in kl for w in ("assertion", "claim", "nanopub", "statement", "unit", "知识单元")):
            if not result.get(k):
                result[k] = assertions
        elif kl in ("evidence", "evidences", "证据"):
            if not result.get(k):
                result[k] = evidence
        elif any(w in kl for w in ("uncertaint", "不确定性")):
            pass
        elif any(w in kl for w in ("statistic", "统计", "summary")):
            pass
    return result


def main():
    args = sys.argv[1:]
    work, out_dir, result_path = "/app/work", "/app/output", "/app/output/result.json"
    i = 0
    while i < len(args):
        if args[i] == "--work" and i + 1 < len(args):
            work = args[i + 1]; i += 2
        elif args[i] == "--out-dir" and i + 1 < len(args):
            out_dir = args[i + 1]; i += 2
        elif args[i] == "--result" and i + 1 < len(args):
            result_path = args[i + 1]; i += 2
        else:
            i += 1
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work, exist_ok=True)

    source = {}
    sp = os.path.join(work, "source.json")
    if os.path.isfile(sp):
        try:
            source = json.load(open(sp, encoding="utf-8"))
        except Exception:
            source = {}
    case_id = source.get("case_id") or "unknown"
    assertions, relation_map = [], []
    ap = os.path.join(work, "assertions.json")
    if os.path.isfile(ap):
        try:
            ad = json.load(open(ap, encoding="utf-8"))
            if isinstance(ad, list):
                assertions = ad
            elif isinstance(ad, dict):
                assertions = ad.get("assertions") or []
                relation_map = ad.get("relation_map") or []
                case_id = ad.get("case_id") or case_id
        except Exception:
            assertions = []
    if not isinstance(assertions, list):
        assertions = [a for a in assertions if isinstance(a, dict)] if isinstance(assertions, list) else []

    result = {}
    if os.path.isfile(result_path):
        try:
            result = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            result = {}
    if not isinstance(result, dict):
        result = {}
    result.setdefault("case_id", case_id)
    result.setdefault("result", {})
    # 若 work/assertions.json 为空则回读 result.json 里模型直接写的断言
    if not assertions:
        assertions = result.get("result", {}).get("assertions") or []
        if not isinstance(assertions, list):
            assertions = []
    assertions = [a for a in assertions if isinstance(a, dict)]
    # 补 id
    for idx, a in enumerate(assertions, 1):
        if not a.get("id"):
            a["id"] = "NP%03d" % idx

    trig, n_exported, np_descs = build_trig(case_id, assertions, source)
    table = build_table(case_id, assertions)
    with open(os.path.join(out_dir, "nanopubs.trig"), "w", encoding="utf-8") as f:
        f.write(trig)
    with open(os.path.join(out_dir, "assertion-source-table.md"), "w", encoding="utf-8") as f:
        f.write(table)

    n_sup = sum(1 for a in assertions if a.get("support") == "supported")
    n_part = sum(1 for a in assertions if a.get("support") == "partial")
    n_uns = sum(1 for a in assertions if a.get("support") == "unsupported")
    evidence = []
    for a in assertions:
        if exportable(a):
            evidence.append({"assertion_id": a.get("id"), "source_id": a.get("source_id", ""),
                             "evidence_quote": a.get("evidence_quote", ""),
                             "evidence_location": loc_fields(a), "evidence_type": a.get("evidence_type", "")})
    inner = result["result"]
    inner["assertions"] = assertions
    inner["evidence"] = evidence
    inner["statistics"] = {"candidates_extracted": len(assertions), "n_supported": n_sup, "n_partial": n_part,
                           "n_unsupported": n_uns, "nanopub_count": n_exported, "n_exported": n_exported}
    inner["outputs"] = {"trig_file": "nanopubs.trig", "comparison_table": "assertion-source-table.md",
                        "nanopub_count": n_exported, "table_entries": n_exported}
    inner["nanopublications"] = np_descs
    result["nanopublications"] = np_descs
    # 不可导出断言（unsupported / 无证据 / dropped）登记进 uncertainties，保留已有条目并去重
    unc = result.get("uncertainties")
    if not isinstance(unc, list):
        unc = []
    have = set()
    for u in unc:
        if isinstance(u, dict):
            have.add(str(u.get("assertion_id") or u.get("id") or u.get("item") or ""))
        else:
            have.add(str(u))
    for a in assertions:
        if not exportable(a):
            aid = str(a.get("id") or "")
            if aid and aid not in have:
                unc.append({"assertion_id": aid, "statement": a.get("statement", ""),
                            "reason": a.get("drop_reason") or a.get("reason") or (
                                "unsupported" if a.get("support") == "unsupported" else "not_exportable_no_evidence"),
                            "source_id": a.get("source_id", "")})
                have.add(aid)
    result["uncertainties"] = unc
    if relation_map:
        result["relation_map"] = relation_map
    result["nanopub_uri_note"] = "占位 URI（https://w3id.org/np/LOCAL/...），未签名未注册"
    merge_contract(result, result.get("contract_fields") or [], assertions, evidence)
    # 顶层 output_contract 字段如显式叫 uncertainties/unreported/evidence 也补齐
    if isinstance(result.get("evidence"), list) and not result["evidence"]:
        result["evidence"] = evidence
    cr = result.get("change_record")
    if not isinstance(cr, list):
        cr = []
    cr.append({"step": "S3", "action": "export", "detail": "assertions=%d exported=%d (supported=%d partial=%d unsupported=%d)" % (
        len(assertions), n_exported, n_sup, n_part, n_uns)})
    result["change_record"] = cr
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(json.dumps({"ok": True, "case_id": case_id, "assertions": len(assertions), "exported": n_exported,
                      "supported": n_sup, "partial": n_part, "unsupported": n_uns,
                      "trig": os.path.join(out_dir, "nanopubs.trig")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()[-800:]}, ensure_ascii=False))
        sys.exit(0)
