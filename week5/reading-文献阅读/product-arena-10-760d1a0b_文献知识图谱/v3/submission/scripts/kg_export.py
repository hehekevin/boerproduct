#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_export.py — 吸收模型语义抽取（/app/work/kg.json），机械整理并导出图谱（纯标准库，退出码恒 0）。

用法：
  python3 kg_export.py --work /app/work --out-dir /app/output --result /app/output/result.json

做什么（全部确定性）：
1. 读 /app/work/kg.json（模型写的 entities / triples / merges / conflicts；为空时回读 result.json 内已有内容）；
2. 补全确定性编号：缺 entity_id → <source_id>-E##；缺 triple_id → <source_id>-T###；merged 记录缺 canonical_id → M##
   （不新增、不改写模型给出的语义，不猜测实体或关系）；
3. 三元组主语/宾语写成字符串或 {name} 时，在同来源实体表内按 normalized_name / mention / aliases 机械解析为 entity_id；
4. 导出 /app/output/nodes.csv、edges.csv、kg.json、kg_report.md；
5. 回填 result.json：result.entities/triples/merges/conflicts/sources/statistics/outputs、evidence、conflicts、
   以及 output_contract 声明的契约字段（按字段名语义映射）。
"""
import csv
import json
import os
import re
import sys
import traceback

ALLOWED_TYPES = ["method", "dataset", "material", "task", "metric", "result", "disease", "gene", "researcher", "other"]


def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def slug(s):
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s or "")).strip("_")
    return s[:50] or "x"


def norm_name(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def primary_ev(ev):
    """evidence 允许 dict 或 list，取第一条主证据。"""
    if isinstance(ev, list):
        for e in ev:
            if isinstance(e, dict):
                return e
        return {}
    return ev if isinstance(ev, dict) else {}


def all_ev(ev):
    if isinstance(ev, list):
        return [e for e in ev if isinstance(e, dict)]
    if isinstance(ev, dict) and ev:
        return [ev]
    return []


def resolve_entity(ref, entities, prefer_source):
    """把 'P1-E01' / {entity_id} / {name} / '某名称' 解析为 entity_id（同来源优先）。"""
    if isinstance(ref, dict):
        if ref.get("entity_id"):
            rid = str(ref["entity_id"])
            for e in entities:
                if str(e.get("entity_id")) == rid:
                    return rid, e
            return rid, {}
        key = ref.get("normalized_name") or ref.get("name") or ref.get("mention") or ""
    else:
        key = ref
    key = str(key or "").strip()
    if not key:
        return "", {}
    for e in entities:
        if str(e.get("entity_id")) == key:
            return key, e
    nk = norm_name(key)
    hits = [e for e in entities if nk and (norm_name(e.get("normalized_name")) == nk or norm_name(e.get("mention")) == nk
                                            or nk in [norm_name(a) for a in (e.get("aliases") or [])])]
    if not hits:
        return "", {}
    same = [e for e in hits if str(e.get("source_id")) == str(prefer_source)]
    pick = (same or hits)[0]
    return str(pick.get("entity_id")), pick


def normalize_kg(kg, corpus):
    entities_in = kg.get("entities") if isinstance(kg.get("entities"), list) else []
    triples_in = kg.get("triples") if isinstance(kg.get("triples"), list) else []
    merges_in = kg.get("merges") if isinstance(kg.get("merges"), list) else []
    conflicts_in = kg.get("conflicts") if isinstance(kg.get("conflicts"), list) else []
    sources = corpus.get("sources") if isinstance(corpus.get("sources"), list) else []
    src_ids = [str(s.get("source_id")) for s in sources]

    # ---- entities ----
    entities = []
    counters = {}
    used_ids = set(str(e.get("entity_id")) for e in entities_in if isinstance(e, dict) and e.get("entity_id"))
    for e in entities_in:
        if not isinstance(e, dict):
            continue
        e = dict(e)
        sid = str(e.get("source_id") or (src_ids[0] if src_ids else "P1"))
        e["source_id"] = sid
        if not e.get("entity_id"):
            counters[sid] = counters.get(sid, 0) + 1
            eid = "%s-E%02d" % (slug(sid), counters[sid])
            while eid in used_ids:
                counters[sid] += 1
                eid = "%s-E%02d" % (slug(sid), counters[sid])
            e["entity_id"] = eid
            used_ids.add(eid)
        e.setdefault("mention", "")
        e.setdefault("normalized_name", e.get("mention") or "")
        e.setdefault("type", "")
        aliases = e.get("aliases")
        e["aliases"] = aliases if isinstance(aliases, list) else ([aliases] if isinstance(aliases, str) and aliases else [])
        ev = e.get("evidence")
        e["evidence"] = all_ev(ev)
        e.setdefault("attribution", "")
        e.setdefault("note", "")
        entities.append(e)

    # ---- triples ----
    triples = []
    tcount = {}
    used_t = set(str(t.get("triple_id")) for t in triples_in if isinstance(t, dict) and t.get("triple_id"))
    for t in triples_in:
        if not isinstance(t, dict):
            continue
        t = dict(t)
        ev0 = primary_ev(t.get("evidence"))
        sid = str(ev0.get("source_id") or t.get("source_id") or "")
        for side in ("subject", "object"):
            ref = t.get(side)
            eid, ent = resolve_entity(ref, entities, sid)
            base = ref if isinstance(ref, dict) else {}
            name = str(base.get("name") or (ent.get("normalized_name") if ent else "") or
                       (ent.get("mention") if ent else "") or (ref if isinstance(ref, str) and not eid else ""))
            typ = str(base.get("type") or (ent.get("type") if ent else "") or "")
            t[side] = {"entity_id": eid, "name": name, "type": typ}
            if not sid and ent:
                sid = str(ent.get("source_id") or "")
        if not t.get("triple_id"):
            tcount[sid] = tcount.get(sid, 0) + 1
            tid = "%s-T%03d" % (slug(sid or "X"), tcount[sid])
            while tid in used_t:
                tcount[sid] = tcount.get(sid, 0) + 1
                tid = "%s-T%03d" % (slug(sid or "X"), tcount[sid])
            t["triple_id"] = tid
            used_t.add(tid)
        t.setdefault("direction", "subject_to_object")
        t.setdefault("predicate", "")
        t.setdefault("condition", "")
        t.setdefault("stance", "affirmed")
        t.setdefault("confidence", "high")
        t.setdefault("attribution", "self_reported")
        t.setdefault("note", "")
        triples.append(t)

    # ---- merges ----
    merges = []
    for i, m in enumerate(merges_in):
        if not isinstance(m, dict):
            continue
        m = dict(m)
        if not m.get("canonical_id"):
            m["canonical_id"] = "M%02d" % (i + 1)
        members = m.get("members")
        m["members"] = members if isinstance(members, list) else ([members] if members else [])
        if not m.get("decision"):
            m["decision"] = "not_merged"
        m.setdefault("normalized_name", "")
        m.setdefault("basis", "")
        if m.get("evidence") is not None:
            m["evidence"] = all_ev(m.get("evidence"))
        merges.append(m)

    # ---- conflicts ----
    conflicts = []
    for i, c in enumerate(conflicts_in):
        if not isinstance(c, dict):
            continue
        c = dict(c)
        if not c.get("conflict_id"):
            c["conflict_id"] = "CF%02d" % (i + 1)
        conflicts.append(c)

    return entities, triples, merges, conflicts


def stats_of(entities, triples, merges, conflicts, corpus, n_queries=0):
    by_type, by_pred = {}, {}
    for e in entities:
        k = str(e.get("type") or "")
        by_type[k] = by_type.get(k, 0) + 1
    for t in triples:
        k = str(t.get("predicate") or "")
        by_pred[k] = by_pred.get(k, 0) + 1
    return {
        "n_entities": len(entities), "n_triples": len(triples),
        "n_merges": len(merges), "n_conflicts": len(conflicts),
        "n_merged": sum(1 for m in merges if m.get("decision") == "merged"),
        "n_not_merged": sum(1 for m in merges if m.get("decision") == "not_merged"),
        "entities_by_type": by_type, "triples_by_predicate": by_pred,
        "n_sources": len(corpus.get("sources") or []),
        "n_paragraphs": len(corpus.get("paragraphs") or []),
        "n_queries": n_queries,
    }


def write_csvs(out_dir, entities, triples):
    npath = os.path.join(out_dir, "nodes.csv")
    with open(npath, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["entity_id", "normalized_name", "type", "source_id", "aliases", "attribution",
                    "evidence_paragraph_ids", "note"])
        for e in entities:
            pids = []
            for ev in all_ev(e.get("evidence")):
                pid = str(ev.get("paragraph_id") or "")
                if pid and pid not in pids:
                    pids.append(pid)
            w.writerow([e.get("entity_id", ""), e.get("normalized_name", ""), e.get("type", ""),
                        e.get("source_id", ""), ";".join(str(a) for a in (e.get("aliases") or [])),
                        e.get("attribution", ""), ";".join(pids), e.get("note", "")])
    epath = os.path.join(out_dir, "edges.csv")
    with open(epath, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["triple_id", "subject_id", "subject_name", "predicate", "object_id", "object_name",
                    "direction", "condition", "stance", "confidence", "source_id", "paragraph_id", "quote",
                    "attribution", "note"])
        for t in triples:
            ev = primary_ev(t.get("evidence"))
            w.writerow([t.get("triple_id", ""), (t.get("subject") or {}).get("entity_id", ""),
                        (t.get("subject") or {}).get("name", ""), t.get("predicate", ""),
                        (t.get("object") or {}).get("entity_id", ""), (t.get("object") or {}).get("name", ""),
                        t.get("direction", ""), t.get("condition", ""), t.get("stance", ""), t.get("confidence", ""),
                        ev.get("source_id", ""), ev.get("paragraph_id", ""), ev.get("quote", ""),
                        t.get("attribution", ""), t.get("note", "")])
    return npath, epath


def build_report(case_id, corpus, entities, triples, merges, conflicts, stats):
    L = ["# 文献知识图谱报告（%s）" % case_id, "",
         "> 本报告由 kg_export.py 从 kg.json + corpus.json 机械生成；节点/边与 nodes.csv / edges.csv / kg.json 同源一致。", "",
         "## 1. 来源与定位口径", "",
         "| source_id | role | title | doi | year | license |", "|---|---|---|---|---|---|"]
    for s in corpus.get("sources") or []:
        L.append("| %s | %s | %s | %s | %s | %s |" % (
            s.get("source_id", ""), s.get("role", ""), str(s.get("title", "")).replace("|", "\\|")[:80],
            s.get("doi", ""), s.get("year", ""), s.get("license", "")))
    L += ["", "定位只使用组织方 JATS paragraph_id（或本包 seg-###），**没有 PDF 页码**；每篇独立 source_id，不跨篇融合。", "",
          "## 2. 统计", "",
          "- 来源 %d 篇 / 段落 %d 段；实体 %d 个；三元组 %d 条；合并候选 %d 条（合并 %d / 不合并 %d）；冲突/不合并登记 %d 条" % (
              stats["n_sources"], stats["n_paragraphs"], stats["n_entities"], stats["n_triples"],
              stats["n_merges"], stats["n_merged"], stats["n_not_merged"], stats["n_conflicts"]),
          "- 实体类型分布：" + "，".join("%s=%d" % (k or "(空)", v) for k, v in sorted(stats["entities_by_type"].items())),
          "- 关系谓词分布：" + "，".join("%s=%d" % (k or "(空)", v) for k, v in sorted(stats["triples_by_predicate"].items())), "",
          "## 3. 节点（实体）", "",
          "| entity_id | normalized_name | type | source_id | aliases | paragraph_id + 短引 |", "|---|---|---|---|---|---|"]
    for e in entities:
        evs = all_ev(e.get("evidence"))
        evtxt = " / ".join("%s:「%s」" % (ev.get("paragraph_id", ""), str(ev.get("quote", ""))[:60]) for ev in evs[:2])
        L.append("| %s | %s | %s | %s | %s | %s |" % (
            e.get("entity_id", ""), str(e.get("normalized_name", "")).replace("|", "\\|"), e.get("type", ""),
            e.get("source_id", ""), ";".join(str(a) for a in (e.get("aliases") or [])),
            evtxt.replace("|", "\\|")))
    L += ["", "## 4. 边（三元组）", "",
          "| triple_id | subject | predicate | object | stance | confidence | source_id | paragraph_id | quote |",
          "|---|---|---|---|---|---|---|---|---|"]
    for t in triples:
        ev = primary_ev(t.get("evidence"))
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            t.get("triple_id", ""), (t.get("subject") or {}).get("name", ""), t.get("predicate", ""),
            (t.get("object") or {}).get("name", ""), t.get("stance", ""), t.get("confidence", ""),
            ev.get("source_id", ""), ev.get("paragraph_id", ""), str(ev.get("quote", "")).replace("|", "\\|")))
    L += ["", "## 5. 跨篇合并候选与冲突处置", "",
          "| id | 名称 | 成员 | 决定 | 依据 |", "|---|---|---|---|---|"]
    for m in merges:
        L.append("| %s | %s | %s | %s | %s |" % (
            m.get("canonical_id", ""), str(m.get("normalized_name", "")).replace("|", "\\|"),
            ", ".join(str(x) for x in (m.get("members") or [])), m.get("decision", ""),
            str(m.get("basis", "")).replace("|", "\\|")[:120]))
    for c in conflicts:
        L.append("| %s | %s | %s | %s | %s |" % (
            c.get("conflict_id", ""), str(c.get("name") or c.get("normalized_name") or "").replace("|", "\\|"),
            ", ".join(str(x) for x in (c.get("sources") or [])), "conflict",
            str(c.get("basis") or c.get("statement") or "").replace("|", "\\|")[:120]))
    if not merges and not conflicts:
        L.append("| — | — | — | — | 无跨篇同名候选 |")
    return "\n".join(L) + "\n"


def merge_contract(result, contract_fields, entities, triples, merges, conflicts, evidence):
    for k in contract_fields:
        kl = k.lower()
        if any(w in kl for w in ("entit", "node", "节点", "实体")):
            if not result.get(k):
                result[k] = entities
        elif any(w in kl for w in ("tripl", "edge", "relation", "三元组", "关系", "边")):
            if not result.get(k):
                result[k] = triples
        elif any(w in kl for w in ("quer", "查询", "question", "answer")):
            if not result.get(k):
                result[k] = result.get("result", {}).get("queries", [])
        elif any(w in kl for w in ("merge", "alias", "合并", "对齐", "别名")):
            if not result.get(k):
                result[k] = merges
        elif any(w in kl for w in ("conflict", "冲突")):
            if not result.get(k):
                result[k] = conflicts
        elif any(w in kl for w in ("evidence", "证据", "source", "来源", "provenance")):
            if not result.get(k):
                result[k] = evidence
        elif any(w in kl for w in ("statistic", "统计", "summary", "摘要")):
            if not result.get(k):
                result[k] = result.get("result", {}).get("statistics", {})
        elif kl in ("nodes", "edges"):
            if not result.get(k):
                result[k] = entities if kl == "nodes" else triples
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
    os.makedirs(work, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    corpus = read_json(os.path.join(work, "corpus.json")) or {"case_id": "unknown", "sources": [], "paragraphs": []}
    result = read_json(result_path)
    if not isinstance(result, dict):
        result = {}
    result.setdefault("case_id", corpus.get("case_id") or "unknown")
    result.setdefault("result", {})
    if not isinstance(result["result"], dict):
        result["result"] = {}

    kg = read_json(os.path.join(work, "kg.json"))
    if not isinstance(kg, dict):
        kg = {}
    if not kg.get("entities") and isinstance(result["result"].get("entities"), list):
        kg = {"entities": result["result"].get("entities") or [], "triples": result["result"].get("triples") or [],
              "merges": result["result"].get("merges") or [], "conflicts": result.get("conflicts") or result["result"].get("conflicts") or []}
    if not kg.get("case_id"):
        kg["case_id"] = result.get("case_id") or corpus.get("case_id") or "unknown"

    entities, triples, merges, conflicts = normalize_kg(kg, corpus)
    npath, epath = write_csvs(out_dir, entities, triples)
    stats = stats_of(entities, triples, merges, conflicts, corpus, n_queries=len(result["result"].get("queries") or []))

    evidence = []
    for e in entities:
        for ev in all_ev(e.get("evidence")):
            evidence.append({"kind": "node", "id": e.get("entity_id"), "source_id": ev.get("source_id") or e.get("source_id", ""),
                             "paragraph_id": ev.get("paragraph_id", ""), "quote": ev.get("quote", "")})
    for t in triples:
        for ev in all_ev(t.get("evidence")):
            evidence.append({"kind": "edge", "id": t.get("triple_id"), "source_id": ev.get("source_id", ""),
                             "paragraph_id": ev.get("paragraph_id", ""), "quote": ev.get("quote", "")})

    inner = result["result"]
    inner["sources"] = corpus.get("sources") or []
    inner["n_paragraphs"] = len(corpus.get("paragraphs") or [])
    inner["entities"] = entities
    inner["triples"] = triples
    inner["merges"] = merges
    inner["conflicts"] = conflicts
    inner["statistics"] = stats
    inner["outputs"] = {"nodes_csv": "nodes.csv", "edges_csv": "edges.csv", "kg_json": "kg.json",
                        "kg_report": "kg_report.md", "n_entities": len(entities), "n_triples": len(triples)}
    result["evidence"] = evidence
    result["conflicts"] = conflicts
    if not result.get("uncertainties") or result.get("uncertainties") == []:
        result["uncertainties"] = []

    # 规范化后的图落盘 kg.json（下游 kg_query 读它）
    kg_out = {"case_id": result.get("case_id"), "sources": inner["sources"], "entities": entities,
              "triples": triples, "merges": merges, "conflicts": conflicts, "statistics": stats}
    with open(os.path.join(out_dir, "kg.json"), "w", encoding="utf-8") as f:
        json.dump(kg_out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "kg_report.md"), "w", encoding="utf-8") as f:
        f.write(build_report(result.get("case_id") or "", corpus, entities, triples, merges, conflicts, stats))

    merge_contract(result, result.get("contract_fields") or [], entities, triples, merges, conflicts, evidence)
    cr = result.get("change_record") if isinstance(result.get("change_record"), list) else []
    cr.append({"step": "S2", "action": "export",
               "detail": "entities=%d triples=%d merges=%d conflicts=%d" % (len(entities), len(triples), len(merges), len(conflicts))})
    result["change_record"] = cr
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"ok": True, "case_id": result.get("case_id"), "entities": len(entities), "triples": len(triples),
                      "merges": len(merges), "conflicts": len(conflicts),
                      "nodes_csv": npath, "edges_csv": epath}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "error": "kg_export crashed", "traceback": traceback.format_exc()[-600:]},
                         ensure_ascii=False))
        sys.exit(0)
