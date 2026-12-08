#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nano_export.py — 把断言清单导出为标准四命名图 TriG + 对照表（纯标准库，退出码恒 0）。

对应「读得懂/追得回」：每条通过核对的断言生成一个独立 nanopublication（四命名图
head/assertion/provenance/pubinfo），并输出断言-原文对照表供人工复核。
URI 采用离线占位约定（https://w3id.org/np/LOCAL/{case_id}/{NP编号}），不伪造正式
purl.org/np 签名 URI；在 result.json 注明未签名未注册。

输入：/app/work/assertions.json（由 nano_extract.py 产出）
输出：/app/output/nanopubs.trig + /app/output/assertion-source-table.md
"""
import json
import os
import re
import sys
import traceback
from datetime import datetime, timezone

CASES = ["increases", "decreases", "associated_with", "causes", "treats", "expresses",
         "located_in", "measured_as", "reports_method"]


def uri_safe(s):
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(s)).strip("_")
    return s[:40] or "e"


def infer_predicate(a):
    """按强度与措辞映射受控关系词（保守：correlational 只用 associated_with）。"""
    t = (a.get("statement", "") + " " + json.dumps(a.get("kinds", []))).lower()
    if a.get("assertion_strength") == "correlational":
        return "associated_with"
    if re.search(r"\b(decreas|reduc|lower|inhibit|downregulat)", t):
        return "decreases"
    if re.search(r"\b(increas|elevat|upregulat|promot|outperform|improv|rais|enhanc|gain)", t):
        return "increases"
    if re.search(r"\b(cause|lead[s]? to|result[s]? in|drive[s]?|induce)", t):
        return "causes"
    if re.search(r"\b(treat|ameliorat|improv)", t):
        return "treats"
    if re.search(r"\b(express)", t):
        return "expresses"
    if re.search(r"\b(located|accumulat|localiz)", t):
        return "located_in"
    if re.search(r"\b(p\s*=|n\s*=|%\b|percent|measured)", t):
        return "measured_as"
    return "associated_with"


def esc(s):
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def build_trig(case_id, assertions, source):
    lines = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append("@prefix np:      <http://www.nanopub.org/nschema#> .")
    lines.append("@prefix prov:    <http://www.w3.org/ns/prov#> .")
    lines.append("@prefix pav:     <http://purl.org/pav/> .")
    lines.append("@prefix dcterms: <http://purl.org/dc/terms/> .")
    lines.append("@prefix foaf:    <http://xmlns.com/foaf/0.1/> .")
    lines.append("@prefix rdfs:    <http://www.w3.org/2000/01/rdf-schema#> .")
    lines.append("@prefix xsd:     <http://www.w3.org/2001/XMLSchema#> .")
    lines.append("@prefix npex:    <https://w3id.org/np/LOCAL/ns#> .")
    lines.append("@prefix ex:      <https://w3id.org/np/LOCAL/entity/%s#> ." % uri_safe(case_id))
    lines.append("")

    doi = source.get("doi", "")
    source_uri = "<https://doi.org/%s>" % doi if doi else "npex:sourcePaper"

    for a in assertions:
        if a.get("support") == "unsupported":
            continue  # 无证据断言不进入 nanopub，进 uncertainties（已在 nano_extract 登记）
        np_id = a["id"]
        base = "<https://w3id.org/np/LOCAL/%s/%s>" % (uri_safe(case_id), np_id)
        subj = "ex:" + uri_safe(np_id + "_s")
        pred = "npex:" + infer_predicate(a)
        obj = "ex:" + uri_safe(np_id + "_o")
        strength = a.get("assertion_strength", "suggestive")
        etype = a.get("evidence_type", "direct")
        loc = a.get("evidence_location", {})
        loc_str = "page %s, paragraph %s" % (loc.get("page") or "-", loc.get("paragraph") or "-")

        lines.append("%s {" % base)
        lines.append('  %s a np:Nanopublication ;' % base)
        lines.append('    np:hasAssertion %s#assertion ;' % base)
        lines.append('    np:hasProvenance %s#provenance ;' % base)
        lines.append('    np:hasPublicationInfo %s#pubinfo .' % base)
        lines.append("}")
        lines.append("%s#assertion {" % base)
        lines.append('  %s %s %s .' % (subj, pred, obj))
        lines.append('  %s rdfs:label "%s" .' % (subj, esc(a["statement"])))
        lines.append("}")
        lines.append("%s#provenance {" % base)
        lines.append('  %s#assertion prov:wasDerivedFrom %s ;' % (base, source_uri))
        lines.append('    npex:evidenceQuote "%s" ;' % esc(a.get("evidence_quote", "")))
        lines.append('    npex:evidenceLocation "%s" ;' % esc(loc_str))
        lines.append('    npex:pageBasis "%s" ;' % ("paper" if source.get("year") else "pdf"))
        lines.append('    npex:assertionStrength "%s" ;' % strength)
        lines.append('    npex:hedgingMarkers "%s" ;' % esc(",".join(a.get("hedging_markers", ["none"]))))
        lines.append('    npex:evidenceType "%s" .' % etype)
        lines.append("}")
        lines.append("%s#pubinfo {" % base)
        lines.append('  %s pav:createdBy npex:extractionAgent ;' % base)
        lines.append('    prov:generatedAtTime "%s"^^xsd:dateTime ;' % now)
        lines.append("    dcterms:license <https://creativecommons.org/licenses/by/4.0/> ;")
        lines.append('    foaf:primaryTopic %s .' % subj)
        lines.append("}")
        lines.append("")

    if doi and source.get("title"):
        lines.append("npex:sourcePaper {")
        lines.append('  npex:sourcePaper a dcterms:BibliographicResource ;')
        lines.append('    dcterms:title "%s" .' % esc(source.get("title", "")))
        lines.append("}")
    lines.append("npex:extractionAgent a prov:SoftwareAgent ;")
    lines.append('  rdfs:label "nanopub-assertion-extractor skill" .')
    return "\n".join(lines) + "\n"


def build_table(case_id, assertions):
    rows = ["# 断言-原文对照表（%s）" % case_id, "",
            "| id | 断言（保留 hedging） | 强度 | 谓词 | 证据引文 | 定位 |",
            "|---|----------------------|------|------|----------|------|"]
    for a in assertions:
        if a.get("support") == "unsupported":
            continue
        loc = a.get("evidence_location", {})
        loc_s = "para %s / page %s" % (loc.get("paragraph", "-"), loc.get("page", "-"))
        rows.append("| %s | %s | %s | %s | %s | %s |" % (
            a["id"], a["statement"].replace("|", "\\|")[:60],
            a.get("assertion_strength", "-"), infer_predicate(a),
            a.get("evidence_quote", "")[:60].replace("|", "\\|"), loc_s))
    return "\n".join(rows) + "\n"


def main():
    args = sys.argv[1:]
    work = "/app/work"
    out_dir = "/app/output"
    result_path = "/app/output/result.json"
    i = 0
    while i < len(args):
        if args[i] == "--work":
            work = args[i + 1]; i += 2
        elif args[i] == "--out-dir":
            out_dir = args[i + 1]; i += 2
        elif args[i] == "--result":
            result_path = args[i + 1]; i += 2
        else:
            i += 1

    os.makedirs(out_dir, exist_ok=True)

    src = {}
    if os.path.isfile(os.path.join(work, "source.json")):
        src = json.load(open(os.path.join(work, "source.json"), encoding="utf-8"))
    case_id = src.get("case_id", "unknown")

    assertions = []
    if os.path.isfile(os.path.join(work, "assertions.json")):
        d = json.load(open(os.path.join(work, "assertions.json"), encoding="utf-8"))
        assertions = d.get("assertions", [])
        case_id = d.get("case_id", case_id)

    passed = [a for a in assertions if a.get("support") != "unsupported"]
    trig = build_trig(case_id, passed, src)
    table = build_table(case_id, passed)

    trig_path = os.path.join(out_dir, "nanopubs.trig")
    with open(trig_path, "w", encoding="utf-8") as f:
        f.write(trig)
    with open(os.path.join(out_dir, "assertion-source-table.md"), "w", encoding="utf-8") as f:
        f.write(table)

    # 回填 result.json（outputs 键）
    try:
        r = json.load(open(result_path, encoding="utf-8"))
    except Exception:
        r = {"case_id": case_id}
    r.setdefault("result", {})
    r["result"]["outputs"] = {
        "trig_file": "nanopubs.trig",
        "comparison_table": "assertion-source-table.md",
        "nanopub_count": len(passed),
    }
    r["nanopub_uri_note"] = "占位 URI（https://w3id.org/np/LOCAL/...），未签名未注册"
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)

    print(json.dumps({"nanopub_count": len(passed), "trig": trig_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(traceback.format_exc())
        sys.exit(0)