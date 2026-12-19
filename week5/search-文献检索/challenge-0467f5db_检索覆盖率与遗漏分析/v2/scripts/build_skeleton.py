#!/usr/bin/env python3
"""build_skeleton.py — 落骨架 + 冻结参考集（分母）+ 归一化查询/检索记录（cov-gap-audit）。

读 case.json：
  1. 提取 output_contract 全字段，落顶层骨架（case_id / status / result / claims /
     uncertainties / changelog + 契约字段补齐）；
  2. 自动定位并归一化「参考集」（reference_set）→ result.reference_set.items 与
     逐条判定行 result.items（ref_id / ref_status / hit_status=None / judged=False），
     分母在落骨架时即冻结：ref_status ∈ included 才入分母，unavailable/retracted
     登记但不入分母——禁止以检索结果自身定义分母；
  3. 自动定位并归一化「查询清单」→ result.queries 与「检索记录」→
     result.retrieved_summary（records_seen / source_key），并在 /app/work 写
     coverage_ledger.json（分母冻结台账，可被独立复核）。

提取对 key 命名不敏感（真实案例可能是裸 Crossref/EuropePMC 响应：DOI 大写、
title 为数组、issued.date-parts 记年），用深度探测 + 字段归一化兜底。
退出码恒 0；契约字段缺省 null，绝不缺键、绝不编造文献。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

REF_KEYS = ("reference_set", "reference_items", "references", "known_items", "known_set",
            "gold_set", "seed_set", "anchor_set", "reference_graph", "core_set",
            "known_references", "reference_list", "included_set", "key_papers")
REF_SUBKEYS = ("items", "references", "reference_items", "records", "papers", "entries",
               "documents", "nodes", "list", "known", "refs")
QUERY_KEYS = ("queries", "search_queries", "query_log", "query_workflow", "query_plan",
              "search_steps", "iterations", "query_history", "searches")
RECORD_KEYS = ("retrieved_records", "retrieved", "search_results", "results", "hits",
               "found_records", "records", "imported_records", "incremental_imports",
               "import_states", "accessions", "candidates", "candidate_records",
               "documents", "papers", "corpus", "records_seen", "retrieved_documents",
               "search_hits", "returns", "responses")


def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        return []
    if isinstance(oc, dict):
        for k in ("fields", "required_fields"):
            if isinstance(oc.get(k), list):
                return [str(x) for x in oc[k]]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def deep_find(obj, keys, max_depth=3, _depth=0, _path=""):
    """在嵌套 dict 中广度优先找第一个名字命中 keys 且值为 list/dict 的字段。返回 (path, value, container)。"""
    if _depth > max_depth or not isinstance(obj, dict):
        return None
    for k in keys:
        if k in obj and obj[k]:
            return (_path + k, obj[k], obj)
    for k, v in obj.items():
        if isinstance(v, dict) and k not in REF_KEYS:
            r = deep_find(v, keys, max_depth, _depth + 1, _path + k + ".")
            if r:
                return r
    return None


def _pick(d, names):
    for n in names:
        if isinstance(d, dict) and d.get(n) not in (None, "", []):
            return d.get(n)
    return None


def _year_of(raw):
    y = _pick(raw, ("year", "pubYear", "publication_year", "published_year", "issued_year", "date"))
    if isinstance(y, int):
        return str(y)
    if isinstance(y, str):
        m = [x for x in y.replace("-", " ").split() if x[:4].isdigit()]
        return m[0][:4] if m else None
    iss = raw.get("issued") if isinstance(raw, dict) else None
    if isinstance(iss, dict):
        dp = iss.get("date-parts")
        if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
            return str(dp[0][0])
    if isinstance(iss, list) and iss and isinstance(iss[0], dict):
        dp = iss[0].get("date-parts")
        if isinstance(dp, list) and dp and isinstance(dp[0], list) and dp[0]:
            return str(dp[0][0])
    return None


def _title_of(raw):
    t = _pick(raw, ("title", "Title", "name", "paper_title"))
    if isinstance(t, list):
        t = t[0] if t else ""
    return str(t or "").strip()


def _idents_of(raw):
    ids = {}
    src = raw.get("identifiers") if isinstance(raw.get("identifiers"), dict) else {}
    for dst, names in (("doi", ("doi", "DOI", "Doi")), ("pmid", ("pmid", "PMID", "pubmed_id", "pm_id")),
                       ("pmcid", ("pmcid", "PMCID")), ("openalex", ("openalex", "openalex_id", "id"))):
        v = _pick(src, names)
        if v is None:
            v = _pick(raw, names)
        if isinstance(v, list):
            v = v[0] if v else None
        if v not in (None, ""):
            ids[dst] = str(v)
    # EuropePMC: {"id": "12345678", "source": "MED"} → pmid
    if "pmid" not in ids and str(raw.get("source") or "").upper() in ("MED", "PUBMED") and raw.get("id"):
        ids["pmid"] = str(raw.get("id"))
    return ids


def _ref_status_of(raw):
    """不可用/撤稿识别：显式标记或状态词。缺省 included。"""
    for k in ("ref_status", "availability", "availability_status"):
        v = str(raw.get(k) or "").lower()
        if v in ("included", "available", "ok"):
            return "included"
        if v in ("unavailable", "not_available", "no_fulltext", "no_full_text", "missing", "paywalled"):
            return "unavailable"
        if v in ("retracted", "withdrawn", "removed"):
            return "retracted"
    blob = json.dumps({k: raw.get(k) for k in ("status", "retracted", "is_retracted", "full_text_available",
                                                "fulltext_available", "available", "flags", "notes", "note")
                       if k in raw}, ensure_ascii=False).lower()
    if any(w in blob for w in ("retracted", "withdrawn", "撤稿")):
        return "retracted"
    if any(w in blob for w in ("unavailable", "no_full_text", "no_fulltext", "not available", "无法获取", "不可用")):
        return "unavailable"
    if raw.get("full_text_available") is False or raw.get("fulltext_available") is False or raw.get("available") is False:
        return "unavailable"
    return "included"


def normalize_ref(raw, idx, prefix="K"):
    raw = raw if isinstance(raw, dict) else {"title": str(raw)}
    rid = _pick(raw, ("ref_id", "id", "key", "label", "cite_key", "ref_key")) or "%s%02d" % (prefix, idx + 1)
    return {
        "ref_id": str(rid),
        "title": _title_of(raw),
        "year": _year_of(raw),
        "identifiers": _idents_of(raw),
        "inclusion_reason": str(_pick(raw, ("inclusion_reason", "reason", "why", "include_reason",
                                            "rationale", "basis")) or ""),
        "ref_status": _ref_status_of(raw),
    }


def normalize_query(raw, idx):
    raw = raw if isinstance(raw, dict) else {"query_string": str(raw)}
    qid = _pick(raw, ("query_id", "qid", "id", "query_name", "name", "step")) or "Q%02d" % (idx + 1)
    qs = _pick(raw, ("query_string", "query", "q", "expression", "search_string", "text", "query_text",
                     "string", "term"))
    if isinstance(qs, list):
        qs = " ".join(str(x) for x in qs)
    fields = _pick(raw, ("fields", "field", "search_fields", "tags", "field_list"))
    window = _pick(raw, ("time_window", "window", "year_range", "date_range", "years"))
    if isinstance(fields, list):
        fields = "/".join(str(x) for x in fields)
    if isinstance(window, list):
        window = "-".join(str(x) for x in window)
    return {"query_id": str(qid), "query_string": str(qs or ""), "fields": str(fields or ""),
            "source_db": str(_pick(raw, ("source_db", "source", "database", "db", "provider")) or ""),
            "time_window": str(window or "")}


def looks_like_record(x):
    return isinstance(x, dict) and bool(_title_of(x) or _idents_of(x))


def extract_queries(case):
    hit = deep_find(case, QUERY_KEYS)
    if not hit:
        return [], None
    path, val, _ = hit
    lst = val
    if isinstance(val, dict):
        for kk in ("queries", "items", "list", "steps", "iterations"):
            if isinstance(val.get(kk), list):
                lst = val[kk]
                path = path + "." + kk
                break
    if not isinstance(lst, list):
        return [], path
    out = [normalize_query(q, i) for i, q in enumerate(lst) if isinstance(q, (dict, str))]
    return out, path


def extract_records(case, ref_path):
    """定位检索记录列表；对每条记录保留 record_ref 与来源 query_id（若可判定）。"""
    out, source = [], None
    hit = deep_find(case, RECORD_KEYS)
    ref_container = (ref_path or "").split(".")[0]
    if hit and hit[0].split(".")[0] != ref_container:
        path, val, parent = hit
        lst = val
        if isinstance(val, dict):
            for kk in ("records", "items", "results", "hits", "list"):
                if isinstance(val.get(kk), list):
                    lst = val[kk]
                    path = path + "." + kk
                    break
        if isinstance(lst, list):
            source = path
            # 顶层列表里若每条记录带 query_id 则沿用；否则尝试与查询清单按 query_id 字段配对
            for i, e in enumerate(lst):
                if not looks_like_record(e):
                    continue
                rr = "retrieved_records[%d]" % i
                out.append({"record_ref": rr, "path": path, "title": _title_of(e),
                            "year": _year_of(e), "identifiers": _idents_of(e),
                            "source_db": str(_pick(e, ("source_db", "source", "database", "provider")) or ""),
                            "query_id": str(_pick(e, ("query_id", "qid", "from_query", "query")) or "")})
    if out:
        return out, source
    # 兜底：搜索任何"每条记录带 DOI/title"的 list（排除参考集节点）
    def scan(obj, prefix, depth=0):
        if depth > 4:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in REF_KEYS or (ref_path and prefix == "" and k == ref_container):
                    continue
                if isinstance(v, list) and v and sum(1 for x in v if looks_like_record(x)) >= max(1, len(v) // 2):
                    qid = str(_pick(obj, ("query_id", "qid", "id", "step")) or "")
                    for i, e in enumerate(v):
                        if looks_like_record(e):
                            out.append({"record_ref": "%s[%d]" % (prefix + k, i),
                                        "path": prefix + k, "title": _title_of(e), "year": _year_of(e),
                                        "identifiers": _idents_of(e),
                                        "source_db": str(_pick(e, ("source_db", "source", "database")) or ""),
                                        "query_id": str(_pick(e, ("query_id", "qid")) or qid)})
                    return
                elif isinstance(v, dict):
                    scan(v, prefix + k + ".", depth + 1)
    scan(case, "")
    return out, (out[0]["path"] if out else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--freeze", action="store_true", help="同时把参考集置为冻结态（frozen=true, frozen_at=今天）")
    ap.add_argument("--frozen-at", default=None, help="冻结日期（缺省为今天）")
    args = ap.parse_args()
    try:
        os.makedirs(args.work_dir, exist_ok=True)
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        case = {}
        if os.path.exists(args.case):
            with open(args.case, encoding="utf-8") as f:
                case = json.load(f)
        if not isinstance(case, dict):
            case = {}
        fields = contract_fields(case)

        skeleton = {
            "case_id": case.get("case_id") or case.get("id") or "unknown",
            "status": "partial",
            "result": {},
            "claims": [],
            "uncertainties": {"summary": "", "human_review": []},
            "changelog": [],
        }
        for f_ in fields:
            skeleton.setdefault(f_, None)

        # --- 参考集冻结 ---
        ref_hit = deep_find(case, REF_KEYS)
        ref_items, ref_source = [], None
        if ref_hit:
            ref_path, ref_val, _ = ref_hit
            ref_items_raw = ref_val
            if isinstance(ref_val, dict):
                for kk in REF_SUBKEYS:
                    if isinstance(ref_val.get(kk), list) and ref_val[kk]:
                        ref_items_raw = ref_val[kk]
                        ref_source = ref_path + "." + kk
                        break
            else:
                ref_source = ref_path
            if isinstance(ref_items_raw, list):
                ref_items = [normalize_ref(x, i) for i, x in enumerate(ref_items_raw)]
                seen = set()
                for it in ref_items:  # ref_id 去重
                    base, n = it["ref_id"], 2
                    while it["ref_id"] in seen:
                        it["ref_id"] = "%s_%d" % (base, n)
                        n += 1
                    seen.add(it["ref_id"])
        else:
            ref_source = None

        queries, q_source = extract_queries(case)
        records, rec_source = extract_records(case, ref_source)

        rq = case.get("research_question") or case.get("question") or case.get("topic") or case.get("objective") or ""
        if isinstance(rq, dict):
            pass
        else:
            rq = {"question": str(rq), "scope": "", "time_range": ""}

        included_n = sum(1 for it in ref_items if it["ref_status"] == "included")
        unavail_n = sum(1 for it in ref_items if it["ref_status"] in ("unavailable", "retracted"))
        inner = {
            "research_question": rq,
            "reference_set": {
                "frozen": bool(args.freeze),
                "frozen_at": ((args.frozen_at or __import__("datetime").date.today().isoformat()) if args.freeze else None),
                "source": ref_source,
                "denominator_rule": "分母=ref_status=included 的参考条目；unavailable/retracted 登记但不入分母；禁止以检索结果定义分母",
                "items": ref_items,
            },
            "queries": queries,
            "queries_source": q_source,
            "items": [{
                "ref_id": it["ref_id"], "source_ref": "reference_set.items[%d]" % i, "title": it["title"],
                "ref_status": it["ref_status"], "hit_status": None, "matched_by": None,
                "matched_query_id": None, "matched_record_ref": None, "evidence_quote": None,
                "evidence_location": None, "rationale": None, "judged": False,
            } for i, it in enumerate(ref_items)],
            "retrieved_summary": {"records_seen": len(records), "source_key": rec_source},
            "coverage": {
                "denominator_basis": "frozen_reference_set",
                "total_reference": len(ref_items), "included": included_n,
                "unavailable": unavail_n, "judged": 0, "hit": 0, "miss": 0,
                "extra_records": None, "coverage_rate": None, "miss_rate": None,
            },
            "material_gaps": [],
            "steps": ["build_skeleton: 骨架落地；参考集冻结分母 %d（included=%d, unavailable/retracted=%d）；查询 %d 条；检索记录 %d 条"
                      % (len(ref_items), included_n, unavail_n, len(queries), len(records))],
            "run_status": {"state": "in_progress", "reason": None, "manual_takeover": []},
            "verdict": "not_audited" if not ref_items else "partially_audited",
            "verdict_basis": "骨架已落地；覆盖测量与漏检归因待 coverage_calc / miss_audit 执行",
        }
        skeleton["result"] = inner
        skeleton["uncertainties"] = {"unreported": [], "unverifiable": [], "conflicts": [], "human_review": [], "summary": ""}
    except Exception as e:
        try:
            skeleton = {"case_id": "unknown", "status": "input_error", "result": {},
                        "claims": [], "uncertainties": {"summary": str(e)}, "changelog": []}
        except Exception:
            pass

    try:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(skeleton, f, ensure_ascii=False, indent=1)
        # 工作区分子分母台账 + 机器可读的参考集/查询/记录快照（供复核，不回写 result）
        inner = skeleton.get("result") or {}
        ledger = {
            "case_id": skeleton.get("case_id"),
            "denominator_basis": "frozen_reference_set",
            "reference_source": inner.get("reference_set", {}).get("source"),
            "total_reference": len(inner.get("reference_set", {}).get("items") or []),
            "included_ids": [it["ref_id"] for it in inner.get("reference_set", {}).get("items") or []
                             if it.get("ref_status") == "included"],
            "excluded_ids": [{"ref_id": it["ref_id"], "ref_status": it.get("ref_status")}
                             for it in inner.get("reference_set", {}).get("items") or []
                             if it.get("ref_status") != "included"],
            "queries_seen": [q["query_id"] for q in inner.get("queries") or []],
            "records_seen": inner.get("retrieved_summary", {}).get("records_seen", 0),
            "records_source": inner.get("retrieved_summary", {}).get("source_key"),
        }
        with open(os.path.join(args.work_dir, "coverage_ledger.json"), "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=1)
        with open(os.path.join(args.work_dir, "skill_marker.json"), "w", encoding="utf-8") as f:
            json.dump({"skill": "cov-gap-audit", "version": "v2", "case_id": skeleton.get("case_id")}, f)
        # 归一化记录快照：coverage_calc / supp_check 直接读取，避免各脚本重复猜 key
        with open(os.path.join(args.work_dir, "records_snapshot.json"), "w", encoding="utf-8") as f:
            json.dump({"reference_source": inner.get("reference_set", {}).get("source"),
                       "queries": inner.get("queries") or [], "records": records}, f, ensure_ascii=False, indent=1)
        print("skel: fields=%s | reference=%d (included=%d) source=%s | queries=%d | records=%d source=%s"
              % (fields, len(inner.get("reference_set", {}).get("items") or []),
                 len([x for x in (inner.get("reference_set", {}).get("items") or []) if x.get("ref_status") == "included"]),
                 inner.get("reference_set", {}).get("source"), len(inner.get("queries") or []),
                 inner.get("retrieved_summary", {}).get("records_seen", 0), inner.get("retrieved_summary", {}).get("source_key")))
    except Exception as e:
        print("WARN skeleton fallback: %s" % e)
    sys.exit(0)


if __name__ == "__main__":
    main()
