#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_query.py — 在已导出图谱上真实执行查询（纯标准库，退出码恒 0）。

用法：
  python3 kg_query.py --work /app/work --out-dir /app/output --result /app/output/result.json

输入：
  /app/output/kg.json（或 work 下 kg.json）规范化图谱；/app/work/queries.json（模型拟定的查询，可缺省）：
    {"queries":[{"query_id":"Q1","type":"neighbor|predicate|cross_paper|negation|conflict|entity_lookup",
                 "question":"自然语言问题","target":"实体名/实体ID","predicate":"关系谓词"}]}
  若未提供或不足 3 个，自动补齐确定性默认查询（真实执行，不是占位）：
    neighbor(度数最高实体) / predicate(最常见谓词) / cross_paper(跨篇同名候选) / negation(否定或低置信边)

输出：/app/output/queries.json、queries.md；result.json 的 result.queries 与 statistics.n_queries。
"""
import json
import os
import sys
import traceback


def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def norm_name(s):
    return " ".join(str(s or "").strip().lower().split())


def primary_ev(ev):
    if isinstance(ev, list):
        for e in ev:
            if isinstance(e, dict):
                return e
        return {}
    return ev if isinstance(ev, dict) else {}


def ev_of(kind, ref_id, ev, fallback_sid=""):
    ev = ev or {}
    return {"kind": kind, "ref": ref_id, "source_id": ev.get("source_id") or fallback_sid,
            "paragraph_id": ev.get("paragraph_id", ""), "quote": ev.get("quote", "")}


def norm_graph(kg):
    ents = kg.get("entities") if isinstance(kg.get("entities"), list) else []
    trips = kg.get("triples") if isinstance(kg.get("triples"), list) else []
    return ents, trips, (kg.get("merges") or []), (kg.get("conflicts") or [])


def resolve_target(target, ents):
    t = str(target or "").strip()
    if not t:
        return []
    ids = [e.get("entity_id") for e in ents if str(e.get("entity_id")) == t]
    if ids:
        return ids
    nt = norm_name(t)
    for e in ents:
        names = [e.get("normalized_name"), e.get("mention")] + list(e.get("aliases") or [])
        if any(norm_name(x) == nt for x in names if x):
            ids.append(e.get("entity_id"))
    return ids


def ent_by_id(ents, eid):
    for e in ents:
        if e.get("entity_id") == eid:
            return e
    return {}


def subgraph_for(ents, trips, ids):
    idset = set(ids)
    sel = [t for t in trips if (t.get("subject") or {}).get("entity_id") in idset or (t.get("object") or {}).get("entity_id") in idset]
    node_ids = set(idset)
    for t in sel:
        node_ids.add((t.get("subject") or {}).get("entity_id"))
        node_ids.add((t.get("object") or {}).get("entity_id"))
    return sel, [e for e in ents if e.get("entity_id") in node_ids]


def edge_ev(t):
    return ev_of("edge", t.get("triple_id"), primary_ev(t.get("evidence")), primary_ev(t.get("evidence")).get("source_id", ""))


def exec_query(q, ents, trips, merges, conflicts):
    qtype = str(q.get("type") or "").strip().lower()
    question = str(q.get("question") or "")
    target = str(q.get("target") or "")
    pred = str(q.get("predicate") or "").strip()
    out = {"query_id": "", "type": qtype, "question": question,
           "params": {"target": target, "predicate": pred}, "executed": True,
           "result": {"count": 0, "nodes": [], "edges": [], "items": []},
           "evidence": [], "unresolved": [], "note": ""}
    if qtype == "neighbor":
        ids = resolve_target(target, ents)
        if not ids:
            out["unresolved"].append("target_not_found:%s" % target)
            out["note"] = "图中未找到该实体，如实返回空结果；可换用规范化名称或实体 ID 重查。"
            return out
        sel, nodes = subgraph_for(ents, trips, ids)
        out["result"] = {"count": len(sel), "nodes": [e.get("entity_id") for e in nodes],
                         "edges": [t.get("triple_id") for t in sel],
                         "items": [{"triple_id": t.get("triple_id"), "subject": (t.get("subject") or {}).get("name"),
                                    "predicate": t.get("predicate"), "object": (t.get("object") or {}).get("name"),
                                    "stance": t.get("stance"), "confidence": t.get("confidence"),
                                    "source_id": primary_ev(t.get("evidence")).get("source_id", ""),
                                    "paragraph_id": primary_ev(t.get("evidence")).get("paragraph_id", "")} for t in sel]}
        out["evidence"] = [edge_ev(t) for t in sel]
    elif qtype == "predicate":
        sel = [t for t in trips if norm_name(t.get("predicate")) == norm_name(pred)] if pred else []
        if not pred:
            out["unresolved"].append("predicate_not_specified")
        out["result"] = {"count": len(sel), "nodes": sorted({(t.get("subject") or {}).get("entity_id") for t in sel} |
                                                             {(t.get("object") or {}).get("entity_id") for t in sel}),
                         "edges": [t.get("triple_id") for t in sel],
                         "items": [{"triple_id": t.get("triple_id"), "subject": (t.get("subject") or {}).get("name"),
                                    "predicate": t.get("predicate"), "object": (t.get("object") or {}).get("name"),
                                    "condition": t.get("condition", ""), "stance": t.get("stance"),
                                    "confidence": t.get("confidence")} for t in sel]}
        out["evidence"] = [edge_ev(t) for t in sel]
        if not sel:
            out["note"] = "该谓词在图中没有匹配边；如实返回空结果。"
    elif qtype == "cross_paper":
        names = []
        if target:
            names = [norm_name(target)]
        else:
            cnt = {}
            for e in ents:
                cnt.setdefault(norm_name(e.get("normalized_name")), set()).add(str(e.get("source_id")))
            names = [n for n, s in cnt.items() if n and len(s) >= 2]
        items, nodes, edges, un = [], [], [], []
        for n in names:
            es = [e for e in ents if norm_name(e.get("normalized_name")) == n]
            if not es:
                un.append("name_not_found:%s" % n)
                continue
            by_src = {}
            for e in es:
                by_src.setdefault(str(e.get("source_id")), []).append(e)
            dec = ""
            for m in merges:
                mem = set(m.get("members") or [])
                if norm_name(m.get("normalized_name")) == n or (mem & {e.get("entity_id") for e in es}):
                    dec = str(m.get("decision") or "")
            conf = [c for c in conflicts if norm_name(c.get("name") or c.get("normalized_name")) == n]
            items.append({"name": n, "per_source": {s: [e.get("entity_id") for e in v] for s, v in by_src.items()},
                          "decision": dec or "not_merged_default", "conflicts": [c.get("conflict_id") for c in conf],
                          "cross_source_edges": 0})
            for e in es:
                nodes.append(e.get("entity_id"))
            if dec == "merged":
                # 即便合并，也分来源呈现条件与结果，不合成一条结论
                pass
        sel = [t for t in trips if (t.get("subject") or {}).get("entity_id") in set(nodes) or
               (t.get("object") or {}).get("entity_id") in set(nodes)]
        edges = [t.get("triple_id") for t in sel]
        out["result"] = {"count": len(items), "nodes": nodes, "edges": edges, "items": items,
                         "rule": "跨篇同名默认不合并；每篇的条件/样本/数值分来源保留，不合成一条结论"}
        out["evidence"] = [edge_ev(t) for t in sel]
        out["unresolved"] = un if not items else []
        if not items:
            out["note"] = "图中没有跨两篇来源的同名候选；如实返回空结果。"
    elif qtype == "negation":
        sel = [t for t in trips if str(t.get("stance")) in ("negated", "conditional", "speculative")
               or str(t.get("confidence")) == "low"]
        out["result"] = {"count": len(sel), "nodes": [], "edges": [t.get("triple_id") for t in sel],
                         "items": [{"triple_id": t.get("triple_id"), "subject": (t.get("subject") or {}).get("name"),
                                    "predicate": t.get("predicate"), "object": (t.get("object") or {}).get("name"),
                                    "stance": t.get("stance"), "confidence": t.get("confidence"),
                                    "note": t.get("note", "")} for t in sel]}
        for t in sel:
            out["result"]["nodes"] += [(t.get("subject") or {}).get("entity_id"), (t.get("object") or {}).get("entity_id")]
        out["evidence"] = [edge_ev(t) for t in sel]
        if not sel:
            out["note"] = "图中没有否定/条件/推测或低置信边；如实返回空结果。"
    elif qtype == "conflict":
        out["result"] = {"count": len(conflicts), "nodes": [], "edges": [],
                         "items": [{"conflict_id": c.get("conflict_id"), "name": c.get("name") or c.get("normalized_name"),
                                    "type": c.get("type"), "basis": c.get("basis") or c.get("statement"),
                                    "sources": c.get("sources")} for c in conflicts]}
        out["evidence"] = [ev_of("conflict", c.get("conflict_id"), primary_ev(c.get("evidence"))) for c in conflicts]
        if not conflicts:
            out["note"] = "没有登记冲突；如实返回空结果。"
    elif qtype == "entity_lookup":
        ids = resolve_target(target, ents)
        if not ids:
            out["unresolved"].append("target_not_found:%s" % target)
            return out
        sel, nodes = subgraph_for(ents, trips, ids)
        out["result"] = {"count": len(ids), "nodes": [e.get("entity_id") for e in nodes],
                         "edges": [t.get("triple_id") for t in sel],
                         "items": [{"entity_id": e.get("entity_id"), "mention": e.get("mention"),
                                    "normalized_name": e.get("normalized_name"), "type": e.get("type"),
                                    "source_id": e.get("source_id"), "aliases": e.get("aliases"),
                                    "paragraph_id": primary_ev(e.get("evidence")).get("paragraph_id", ""),
                                    "quote": primary_ev(e.get("evidence")).get("quote", "")}
                                   for e in ents if e.get("entity_id") in set(ids)]}
        evs = [ev_of("node", e.get("entity_id"), primary_ev(e.get("evidence")), str(e.get("source_id") or ""))
               for e in ents if e.get("entity_id") in set(ids)]
        out["evidence"] = evs + [edge_ev(t) for t in sel]
    else:
        out["executed"] = False
        out["unresolved"].append("unknown_query_type:%s" % (qtype or "(empty)"))
        out["note"] = "查询类型不在支持范围（neighbor/predicate/cross_paper/negation/conflict/entity_lookup），未执行。"
    return out


def auto_queries(ents, trips, merges, conflicts):
    """确定性默认查询：保证 ≥3 个真实执行且覆盖不同查询类型。"""
    qs = []
    deg = {}
    for t in trips:
        for side in ("subject", "object"):
            eid = (t.get(side) or {}).get("entity_id")
            if eid:
                deg[eid] = deg.get(eid, 0) + 1
    if deg:
        top = sorted(deg.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]
        e = ent_by_id(ents, top)
        qs.append({"query_id": "Q1", "type": "neighbor", "target": top,
                   "question": "与实体 %s（%s）直接相连的关系有哪些？各自证据是什么？" % (top, e.get("normalized_name", "")),
                   "predicate": ""})
    preds = {}
    for t in trips:
        p = str(t.get("predicate") or "")
        preds[p] = preds.get(p, 0) + 1
    if preds:
        tp = sorted(preds.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]
        qs.append({"query_id": "Q2", "type": "predicate", "predicate": tp,
                   "question": "图谱中所有 %s 关系的边及其来源证据是什么？" % tp, "target": ""})
    cnt = {}
    for e in ents:
        cnt.setdefault(norm_name(e.get("normalized_name")), set()).add(str(e.get("source_id")))
    n = next((k for k, v in sorted(cnt.items()) if len(v) >= 2), "")
    qs.append({"query_id": "Q3", "type": "cross_paper", "target": n,
               "question": ("“%s”在两篇论文中是否是同一对象？合并依据与冲突是什么？" % n) if n
               else "图谱中哪些名称同时出现在两篇论文，处置结果是什么？", "predicate": ""})
    if any(str(t.get("stance")) in ("negated", "conditional", "speculative") or str(t.get("confidence")) == "low"
           for t in trips):
        qs.append({"query_id": "Q4", "type": "negation",
                   "question": "哪些边是否定/条件/推测或低置信，需要谨慎解读？", "target": "", "predicate": ""})
    elif conflicts:
        qs.append({"query_id": "Q4", "type": "conflict", "question": "图谱登记了哪些跨篇冲突或不合并决定？",
                   "target": "", "predicate": ""})
    while len(qs) < 3:
        qs.append({"query_id": "Q%d" % (len(qs) + 1), "type": "conflict",
                   "question": "图谱登记了哪些跨篇冲突或不合并决定？", "target": "", "predicate": ""})
    return qs


def build_qmd(case_id, queries):
    L = ["# 图谱查询记录（%s）" % case_id, "",
         "> 由 kg_query.py 在已导出图谱上真实执行；每条查询附结果计数、子图与原文证据（source_id + JATS paragraph_id + 短引）。", ""]
    for q in queries:
        r = q.get("result") or {}
        L += ["## %s [%s]" % (q.get("query_id", ""), q.get("type", "")), "",
              "**问题**：%s" % q.get("question", ""), "",
              "**参数**：target=`%s` predicate=`%s`；**已执行**：%s；**命中**：%s" % (
                  (q.get("params") or {}).get("target", ""), (q.get("params") or {}).get("predicate", ""),
                  q.get("executed"), r.get("count", 0)), ""]
        items = r.get("items") or []
        if items:
            for it in items[:20]:
                if isinstance(it, dict):
                    if "triple_id" in it:
                        L.append("- `%s`：%s —%s→ %s（stance=%s, confidence=%s%s%s）" % (
                            it.get("triple_id"), it.get("subject"), it.get("predicate"), it.get("object"),
                            it.get("stance"), it.get("confidence"),
                            ", source=" + str(it.get("source_id")) if it.get("source_id") else "",
                            ", paragraph=" + str(it.get("paragraph_id")) if it.get("paragraph_id") else ""))
                    elif "name" in it:
                        L.append("- `%s`：per_source=%s；decision=%s；conflicts=%s" % (
                            it.get("name"), json.dumps(it.get("per_source"), ensure_ascii=False),
                            it.get("decision"), it.get("conflicts")))
                    elif "entity_id" in it:
                        L.append("- `%s` %s（%s, source=%s, paragraph=%s）「%s」" % (
                            it.get("entity_id"), it.get("normalized_name"), it.get("type"), it.get("source_id"),
                            it.get("paragraph_id"), str(it.get("quote", ""))[:80]))
                    elif "conflict_id" in it:
                        L.append("- `%s` %s：%s（sources=%s）" % (
                            it.get("conflict_id"), it.get("name"), it.get("basis"), it.get("sources")))
        else:
            L.append("- （无命中项）")
        if q.get("note"):
            L.append("")
            L.append("**说明**：%s" % q.get("note"))
        if q.get("unresolved"):
            L.append("")
            L.append("**无法确定/未解析**：%s" % "; ".join(str(x) for x in q.get("unresolved")))
        evs = q.get("evidence") or []
        if evs:
            L += ["", "**支撑证据**：", ""]
            for ev in evs[:12]:
                L.append("- [%s] %s `%s` paragraph=`%s`：「%s」" % (
                    ev.get("kind"), ev.get("ref"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote")))
        L.append("")
    return "\n".join(L) + "\n"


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
    result = read_json(result_path)
    if not isinstance(result, dict):
        result = {}
    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    kg = read_json(os.path.join(out_dir, "kg.json")) or read_json(os.path.join(work, "kg.json")) or {}
    if not kg:
        kg = {"entities": inner.get("entities") or [], "triples": inner.get("triples") or [],
              "merges": inner.get("merges") or [], "conflicts": inner.get("conflicts") or []}
    ents, trips, merges, conflicts = norm_graph(kg)
    case_id = result.get("case_id") or kg.get("case_id") or "unknown"

    qin = read_json(os.path.join(work, "queries.json"))
    qlist = []
    if isinstance(qin, dict) and isinstance(qin.get("queries"), list):
        qlist = [q for q in qin["queries"] if isinstance(q, dict)]
    elif isinstance(qin, list):
        qlist = [q for q in qin if isinstance(q, dict)]
    if not qlist:
        wkg = read_json(os.path.join(work, "kg.json"))
        if isinstance(wkg, dict) and isinstance(wkg.get("queries"), list):
            qlist = [q for q in wkg.get("queries") if isinstance(q, dict)]
    if not qlist and isinstance(kg.get("queries"), list):
        qlist = [q for q in kg.get("queries") if isinstance(q, dict)]
    if len(qlist) < 3:
        have_types = {str(q.get("type") or "").lower() for q in qlist}
        for a in auto_queries(ents, trips, merges, conflicts):
            if len(qlist) >= 3:
                break
            if qlist and a.get("type") in have_types:
                continue
            a = dict(a)
            a["auto_generated"] = True
            qlist.append(a)
            have_types.add(str(a.get("type")))
    out = []
    for i, q in enumerate(qlist):
        r = exec_query(q, ents, trips, merges, conflicts)
        r["query_id"] = str(q.get("query_id") or ("Q%d" % (i + 1)))
        r["auto_generated"] = bool(q.get("auto_generated"))
        out.append(r)

    inner["queries"] = out
    n_exec = sum(1 for q in out if q.get("executed"))
    stats = inner.get("statistics") if isinstance(inner.get("statistics"), dict) else {}
    stats["n_queries"] = len(out)
    stats["n_queries_executed"] = n_exec
    inner["statistics"] = stats
    outs = inner.get("outputs") if isinstance(inner.get("outputs"), dict) else {}
    outs["queries_json"] = "queries.json"
    outs["queries_md"] = "queries.md"
    outs["n_queries"] = len(out)
    inner["outputs"] = outs
    if "queries" in (result.get("contract_fields") or []) or result.get("queries") is not None:
        result["queries"] = out
    result["result"] = inner
    cr = result.get("change_record") if isinstance(result.get("change_record"), list) else []
    cr.append({"step": "S3", "action": "queries", "detail": "queries=%d executed=%d" % (len(out), n_exec)})
    result["change_record"] = cr
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "queries.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "queries": out}, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "queries.md"), "w", encoding="utf-8") as f:
        f.write(build_qmd(case_id, out))
    print(json.dumps({"ok": True, "queries": len(out), "executed": n_exec,
                      "counts": {q["query_id"]: (q.get("result") or {}).get("count", 0) for q in out}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "error": "kg_query crashed", "traceback": traceback.format_exc()[-600:]},
                         ensure_ascii=False))
        sys.exit(0)
