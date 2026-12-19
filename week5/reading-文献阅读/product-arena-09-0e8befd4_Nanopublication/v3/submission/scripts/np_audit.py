#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""np_audit.py — Nanopublication 交付机械复核 C1–C16（纯标准库，退出码恒 0，判据看 validator_verdict）。

用法：
  python3 np_audit.py --result /app/output/result.json --work-dir /app/work \
      [--out-dir /app/output] [--emit-into] [--ablate all|C4,C7,...] [--quiet]

设计要点：
- 只核验「可机械判定」的事实，不评判语义好坏，不发明内容；
- 每条判据对应一个检查编号，失败写入 problems（代码:对象），可据以修复；
- --ablate 关闭指定检查编号（用于增益探针的正常/退化两模式对照，不改变 result.json）；
- --emit-into 把结论写进 result.json 的 result.validator / validator_verdict（只写结论，不掩盖问题）；
- 退出码恒 0，无论 PASS/FAIL。

检查编号：
  C1  契约字段齐全 + case_id 有效
  C2  断言清单非空
  C3  每条断言必备字段齐全（id/statement/subject/predicate/object/assertion_strength/
      hedging_markers/evidence_quote/evidence_location/evidence_type/support/source_id）
  C4  support / verification 取值合法，unsupported/dropped 必须写明原因
  C5  证据逐字回证（quote 原文片段须出现在所引来源段落，支持 [...] 省略）
  C6  证据定位可回指（段落可定位到来源段落；有 page 必须有 page_basis）
  C7  hedging 强度一致（原文/断言含 hedging 词不得标 definitive；因果谓词不得来自相关性措辞）
  C8  粒度（语句不得把多句/分号并列塞成一条）
  C9  谓词受控词表
  C10 置信度依据与证据类型（inferred 必须有 inference_note）
  C11 标识符唯一 + source_id 存在 + 来源元数据非空
  C12 nanopubs.trig 存在且四命名图结构完整（同 validate_np 判据）
  C13 TriG 与 result 断言一致（数量、id；unsupported 不得泄漏）
  C14 对照表存在且与导出行一致
  C15 不确定性登记（unsupported 进入 uncertainties；success 不得带问题）
  C16 statistics 与实际计数一致
"""
import json
import os
import re
import sys
import traceback

CHECKS = ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12", "C13", "C14", "C15", "C16"]

HEDGE_RE = re.compile(
    r"(?i)\b(may|might|could|possibly|perhaps|likely|unlikely|probably|suggests?|suggested|indicat(?:e|es|ed)|"
    r"appears?|seems?|impl(?:y|ies|ied)|approximately|roughly|nearly|tends?\s+to|associated\s+with|"
    r"correlat(?:e|es|ed|ion)|linked\s+with|tend(?:s)?\s+to)\b"
    r"|可能|或许|也许|大约|约|几乎|倾向于|提示|暗示|似乎|相关|关联")
CORR_RE = re.compile(r"(?i)associated\s+with|correlat|linked\s+with|相关|关联")
BASE_FIELDS = ["id", "statement", "subject", "predicate", "object", "assertion_strength",
               "hedging_markers", "evidence_quote", "evidence_location", "evidence_type", "support", "source_id"]
ALLOWED_PRED = {"increases", "decreases", "associatedWith", "causes", "treats", "expresses",
                "locatedIn", "measuredAs", "reportsMethod", "inhibits", "promotes"}
VALID_STRENGTH = {"definitive", "suggestive", "conditional", "correlational"}
VALID_SUPPORT = {"supported", "partial", "unsupported"}
VALID_ETYPE = {"direct", "inferred"}
VALID_VERIF = {"pass", "degraded", "dropped", ""}


def norm(s):
    s = str(s or "")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    s = re.sub(r"\*\*|__|`", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def loc_of(a):
    loc = a.get("evidence_location")
    return loc if isinstance(loc, dict) else {}


def pred_name(a):
    p = str(a.get("predicate") or "").strip()
    return re.split(r"[:#/]", p)[-1] if p else ""


def exportable(a):
    sup = str(a.get("support") or "").lower()
    if sup == "unsupported":
        return False
    if str(a.get("verification") or "").lower() == "dropped":
        return False
    return bool(str(a.get("statement") or "").strip()) and bool(str(a.get("evidence_quote") or "").strip())


def quote_fragments(q):
    parts = re.split(r"\[\s*\.\.\.\s*\]|…|\.\.\.", str(q or ""))
    return [p.strip(" \t\r\n\"'“”‘’") for p in parts if norm(p)]


def trig_assertion_preds(text):
    """从 TriG 各 #assertion 图的第一条三元组提取谓词：{np_id: 谓词局部名}。"""
    out = {}
    clean = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    for m in re.finditer(r'([^\s{}]+)\s*\{', clean):
        uri = m.group(1).strip().strip("<>").strip()
        if not uri.endswith("#assertion"):
            continue
        start = m.end() - 1
        depth, end = 0, None
        for i in range(start, len(clean)):
            if clean[i] == "{":
                depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end is None:
            continue
        body = clean[start + 1:end]
        base = uri[:-len("#assertion")]
        np_id = re.split(r"[/#]", base)[-1]
        mm = re.search(r"<[^>]+>\s+([A-Za-z0-9_]+:[A-Za-z0-9_]+)\s+<[^>]+>", body)
        if mm:
            out[np_id] = mm.group(1).split(":", 1)[1]
    return out


def trig_structure(text):
    issues = []
    blocks = []
    clean_lines = [l for l in text.splitlines() if not l.lstrip().startswith("#")]
    clean = "\n".join(clean_lines)
    if clean.count("{") != clean.count("}"):
        issues.append("braces_unbalanced")
    for m in re.finditer(r'([^\s{}]+)\s*\{', clean):
        start = m.end() - 1
        depth, end = 0, None
        for i in range(start, len(clean)):
            if clean[i] == "{":
                depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end is None:
            issues.append("graph_unclosed")
            continue
        blocks.append((m.group(1), clean[start + 1:end]))
    nps, order = {}, []
    for uri, body in blocks:
        uri = uri.strip().strip("<>").strip()
        base, frag = uri, "root"
        for f in ("assertion", "provenance", "pubinfo", "head"):
            for sep in ("#", ":", "/"):
                suf = sep + f
                if uri.endswith(suf) and len(uri) > len(suf):
                    base = uri[:-len(suf)]
                    frag = f
                    break
            if frag != "root":
                break
        if base not in nps:
            nps[base] = {}
            order.append(base)
        nps[base][frag] = body
    np_bases = []
    for base in order:
        parts = nps[base]
        if "np:Nanopublication" not in " ".join(parts.values()):
            continue
        np_bases.append(base)
        if not any("np:Nanopublication" in b for b in parts.values()):
            issues.append("missing_head")
        hb = " ".join(b for b in parts.values() if "np:Nanopublication" in b)
        for prop in ("np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo"):
            if prop not in hb:
                issues.append("head_missing_" + prop.split(":")[1])
        for f in ("assertion", "provenance", "pubinfo"):
            if f not in parts or not parts[f].strip():
                issues.append("missing_or_empty_" + f)
        pv = parts.get("provenance", "")
        for prop in ("prov:wasDerivedFrom", "npex:evidenceQuote", "npex:evidenceLocation",
                     "npex:assertionStrength", "npex:hedgingMarkers", "npex:evidenceType",
                     "npex:confidenceBasis"):
            if pv and prop not in pv:
                issues.append("provenance_missing_" + prop.split(":")[1])
        pi = parts.get("pubinfo", "")
        for prop in ("pav:createdBy", "prov:generatedAtTime", "dcterms:license"):
            if pi and prop not in pi:
                issues.append("pubinfo_missing_" + prop.split(":")[1])
        asrt = parts.get("assertion", "")
        for line in asrt.splitlines():
            seg = line.strip().split()
            if len(seg) >= 2 and seg[1].startswith('"'):
                issues.append("assertion_predicate_literal")
    return np_bases, issues


def run_checks(result, source, out_dir, ablated=None):
    ablated = set(ablated or [])
    problems = []

    def add(code, msg):
        if code not in ablated:
            problems.append("%s:%s" % (code, msg))

    inner = result.get("result", {}) if isinstance(result.get("result"), dict) else {}
    assertions = inner.get("assertions") if isinstance(inner.get("assertions"), list) else []
    assertions = [a for a in assertions if isinstance(a, dict)]
    paras = [p for p in (source.get("paragraphs") or []) if isinstance(p, dict)]
    papers = [p for p in (source.get("papers") or []) if isinstance(p, dict)]
    case_id = str(result.get("case_id") or "")
    status = str(result.get("status") or "")

    # C1
    if not case_id or case_id == "unknown":
        add("C1", "missing_case_id")
    for k in (result.get("contract_fields") or []):
        if k not in result:
            add("C1", "missing_contract_field_%s" % k)
    # C2
    if not assertions and status not in ("failed", "refused", "input_error"):
        add("C2", "empty_assertions")
    if not paras and assertions:
        add("C5", "source_unindexed")

    by_source = {}
    for p in paras:
        by_source.setdefault(str(p.get("source_id") or ""), []).append(p)
    all_texts = [(str(p.get("text") or ""), p) for p in paras]

    seen_ids = set()
    derived_count = 0
    n_sup = n_part = n_uns = n_dropped = 0
    unsup_ids = []
    for a in assertions:
        aid = str(a.get("id") or "")
        if not aid:
            add("C3", "missing_id")
            aid = "?"
        elif aid in seen_ids:
            add("C11", "duplicate_id_%s" % aid)
        seen_ids.add(aid)
        # C3
        for f in BASE_FIELDS:
            v = a.get(f)
            if f == "hedging_markers":
                ok = isinstance(v, list) and len(v) >= 1
            elif f == "evidence_location":
                ok = isinstance(v, dict) and bool(v)
            else:
                ok = v not in (None, "", [], {})
            if not ok and not (f in ("subject", "object", "evidence_quote", "evidence_location") and a.get("support") == "unsupported"):
                add("C3", "field_%s_%s" % (f, aid))
        # C4
        sup = str(a.get("support") or "")
        if sup not in VALID_SUPPORT:
            add("C4", "bad_support_%s_%s" % (aid, sup or "empty"))
        verif = str(a.get("verification") or "")
        if verif not in VALID_VERIF:
            add("C4", "bad_verification_%s" % aid)
        if sup == "unsupported":
            n_uns += 1
            unsup_ids.append(aid)
            if not str(a.get("drop_reason") or a.get("reason") or "").strip():
                add("C4", "unsupported_without_reason_%s" % aid)
        elif verif == "dropped":
            n_dropped += 1
            if not str(a.get("drop_reason") or "").strip():
                add("C4", "dropped_without_reason_%s" % aid)
        elif sup == "supported":
            n_sup += 1
        elif sup == "partial":
            n_part += 1

        # C7 hedging consistency
        stmt = str(a.get("statement") or "")
        quote = str(a.get("evidence_quote") or "")
        strength = str(a.get("assertion_strength") or "")
        if strength and strength not in VALID_STRENGTH:
            add("C7", "bad_strength_%s_%s" % (aid, strength))
        if strength == "definitive" and (HEDGE_RE.search(stmt) or HEDGE_RE.search(quote)):
            add("C7", "hedge_drop_%s" % aid)
        pn = pred_name(a)
        if pn == "causes" and CORR_RE.search(quote or stmt):
            add("C7", "strength_upgrade_%s" % aid)
        if pn == "causes" and strength in ("suggestive", "correlational"):
            add("C7", "causal_upgrade_%s" % aid)
        if HEDGE_RE.search(stmt) and isinstance(a.get("hedging_markers"), list) and a["hedging_markers"] == ["none"]:
            add("C7", "hedge_marker_unrecorded_%s" % aid)

        # C8 granularity
        s = stmt.strip()
        if s:
            if "；" in s or ";" in s:
                add("C8", "compound_blob_%s" % aid)
            elif re.search(r"[.。!?]\s+\S", re.sub(r"(?<=\d)\.(?=\d)", "", s)) and not re.search(r"(?i)\b[A-Z]\.$", s.strip()[-3:]):
                add("C8", "compound_blob_%s" % aid)
            elif re.search(r"(?i)(,\s*|\s)(but|whereas|however|while)\s", s) and len(s) > 140:
                add("C8", "compound_blob_%s" % aid)

        # C9 predicate controlled vocab
        if pn and pn not in ALLOWED_PRED and not pn.startswith("rel_"):
            add("C9", "predicate_uncontrolled_%s_%s" % (aid, pn))

        # C10 evidence type & confidence basis
        et = str(a.get("evidence_type") or "")
        if et and et not in VALID_ETYPE:
            add("C10", "bad_evidence_type_%s" % aid)
        if et == "inferred" and not str(a.get("inference_note") or "").strip():
            add("C10", "missing_inference_note_%s" % aid)
        if sup in ("supported", "partial") and not str(a.get("confidence_basis") or "").strip():
            add("C10", "missing_confidence_basis_%s" % aid)

        # C11 source id
        sid = str(a.get("source_id") or "")
        if papers and sid and sid not in [str(p.get("source_id")) for p in papers]:
            add("C11", "unknown_source_id_%s_%s" % (aid, sid))

        # C5 evidence quote verbatim + C6 location
        if sup in ("supported", "partial"):
            derived_count += 1
            if not quote.strip():
                add("C5", "missing_evidence_%s" % aid)
            else:
                if len(quote) > 400:
                    add("C5", "quote_too_long_%s" % aid)
                loc = loc_of(a)
                pool = by_source.get(sid) or paras
                if not pool:
                    pool = paras
                # 优先用定位段落做回证
                cand = []
                lp = loc.get("paragraph")
                if isinstance(lp, int) and 1 <= lp <= len(pool):
                    cand = [pool[lp - 1]]
                elif lp not in (None, ""):
                    hit = [p for p in pool if str(p.get("paragraph_id")) == str(lp)]
                    cand = hit or []
                frags = [norm(f) for f in quote_fragments(quote) if len(norm(f)) >= 4]
                if not frags:
                    add("C5", "quote_too_short_%s" % aid)
                else:
                    def fits(ptext):
                        t = norm(ptext)
                        return all(f in t for f in frags)
                    ok_any = any(fits(t) for t, _ in ([(p.get("text"), p) for p in cand] or []))
                    if not ok_any:
                        ok_any = any(fits(p.get("text")) for p in pool)
                        if ok_any:
                            add("C5", "quote_not_at_locator_%s" % aid)
                    if not ok_any:
                        add("C5", "quote_not_verbatim_%s" % aid)
            # C6
            loc = loc_of(a)
            has_loc = loc.get("paragraph") not in (None, "") or loc.get("page") not in (None, "")
            if not has_loc:
                add("C6", "missing_location_%s" % aid)
            if loc.get("page") not in (None, "") and not str(loc.get("page_basis") or "").strip():
                add("C6", "page_basis_missing_%s" % aid)
            lp = loc.get("paragraph")
            pool = by_source.get(sid) or paras
            if pool and lp not in (None, ""):
                if isinstance(lp, int):
                    if not (1 <= lp <= len(pool)):
                        add("C6", "paragraph_out_of_range_%s" % aid)
                elif str(lp).isdigit():
                    if not (1 <= int(lp) <= len(pool)):
                        add("C6", "paragraph_out_of_range_%s" % aid)
                else:
                    if not any(str(p.get("paragraph_id")) == str(lp) for p in pool):
                        add("C6", "paragraph_id_not_found_%s" % aid)

    # C12 trig structure
    trig_path = os.path.join(out_dir, "nanopubs.trig")
    trig_ok = False
    np_bases = []
    if not os.path.isfile(trig_path):
        add("C12", "trig_missing")
    else:
        try:
            text = open(trig_path, encoding="utf-8", errors="replace").read()
            np_bases, issues = trig_structure(text)
            trig_ok = not issues and len(np_bases) > 0
            for it in issues:
                add("C12", "trig_%s" % it)
            if not np_bases:
                add("C12", "trig_no_nanopub")
        except Exception:
            add("C12", "trig_unreadable")

    # C13 trig <-> result
    export_ids = [str(a.get("id")) for a in assertions if exportable(a)]
    if trig_ok:
        if len(np_bases) != len(export_ids):
            add("C13", "trig_count_mismatch_%d_vs_%d" % (len(np_bases), len(export_ids)))
        for aid in export_ids:
            if aid and not any(b.rstrip("/").endswith("/" + aid) or b.rstrip("/").endswith("#" + aid) or b.rstrip("/").endswith(":" + aid) for b in np_bases):
                add("C13", "trig_missing_np_%s" % aid)
        for aid in unsup_ids + [str(a.get("id")) for a in assertions if str(a.get("verification") or "") == "dropped"]:
            if any(b.rstrip("/").endswith("/" + aid) or b.rstrip("/").endswith("#" + aid) for b in np_bases):
                add("C13", "unsupported_leak_%s" % aid)
        trig_ids = sorted(b.rstrip("/").split("/")[-1] for b in np_bases)
        if sorted(set(export_ids)) != trig_ids:
            add("C13", "trig_ids_mismatch")
        try:
            tpred = trig_assertion_preds(open(trig_path, encoding="utf-8", errors="replace").read())
            for a in assertions:
                if exportable(a):
                    aid = str(a.get("id"))
                    tp_ = tpred.get(aid)
                    if tp_ and tp_ != pred_name(a):
                        add("C13", "trig_predicate_mismatch_%s" % aid)
        except Exception:
            pass
        outn = inner.get("outputs") if isinstance(inner.get("outputs"), dict) else {}
        if "nanopub_count" in outn and outn.get("nanopub_count") != len(export_ids):
            add("C13", "outputs_count_mismatch")
    # C14 table
    tp = os.path.join(out_dir, "assertion-source-table.md")
    if not os.path.isfile(tp):
        add("C14", "table_missing")
    else:
        try:
            ttext = open(tp, encoding="utf-8", errors="replace").read()
            for aid in export_ids:
                if aid and ("| %s |" % aid) not in ttext:
                    add("C14", "table_missing_row_%s" % aid)
            for aid in unsup_ids:
                if aid and re.search(r"^\|\s*%s\s*\|" % re.escape(aid), ttext, re.M):
                    # 允许出现在「未导出断言」附表；仅当主表误列时才算错：主表行需含 supported-ish 标记
                    pass
        except Exception:
            add("C14", "table_unreadable")

    # C15 uncertainties registration & status honesty
    unc = result.get("uncertainties")
    if not isinstance(unc, list):
        add("C15", "uncertainties_not_list")
        unc_txt = ""
    else:
        unc_txt = json.dumps(unc, ensure_ascii=False)
    for aid in unsup_ids:
        if aid and aid not in unc_txt:
            add("C15", "unsupported_unregistered_%s" % aid)
    if not isinstance(result.get("unreported"), list):
        add("C15", "unreported_not_list")
    if status == "success" and problems:
        add("C15", "status_overclaim")

    # C16 statistics
    stats = inner.get("statistics") if isinstance(inner.get("statistics"), dict) else {}
    if assertions:
        if stats.get("candidates_extracted") not in (None, len(assertions)):
            add("C16", "stats_candidates_mismatch")
        if stats.get("n_supported") not in (None, n_sup):
            add("C16", "stats_supported_mismatch")
        if stats.get("n_partial") not in (None, n_part):
            add("C16", "stats_partial_mismatch")
        if stats.get("n_unsupported") not in (None, n_uns):
            add("C16", "stats_unsupported_mismatch")
        if stats.get("nanopub_count") not in (None, len(export_ids)):
            add("C16", "stats_nanopub_count_mismatch")

    ran = [c for c in CHECKS if c not in ablated]
    return {"verdict": "PASS" if not problems else "FAIL",
            "problems": problems, "checks_run": ran, "ablated": sorted(ablated),
            "counts": {"assertions": len(assertions), "n_supported": n_sup, "n_partial": n_part,
                       "n_unsupported": n_uns, "n_dropped": n_dropped, "n_exported": len(export_ids),
                       "n_problems": len(problems)}}


def parse_ablate(spec):
    out = set()
    if not spec:
        return out
    if spec.strip().lower() == "all":
        return set(CHECKS)
    for part in spec.split(","):
        p = part.strip().upper()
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
    source = {}
    try:
        sp = os.path.join(work_dir, "source.json")
        if os.path.isfile(sp):
            source = json.load(open(sp, encoding="utf-8"))
    except Exception:
        source = {}
    rep = run_checks(result, source if isinstance(source, dict) else {}, out_dir, ablated)

    if emit and not ablated:
        try:
            r = result
            r.setdefault("result", {})
            r["result"]["validator"] = {"verdict": rep["verdict"], "problems": rep["problems"],
                                        "checks_run": rep["checks_run"], "counts": rep["counts"]}
            r["validator_verdict"] = rep["verdict"]
            if rep["verdict"] == "PASS" and str(r.get("status") or "") in ("", "partial") and not rep["counts"]["n_problems"]:
                # 仅在原 status 未声明且确无问题时给出建议值（不掩盖失败）
                if not r.get("status"):
                    r["status"] = "success"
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
