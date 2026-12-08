#!/usr/bin/env python3
"""kg_query.py — 图谱查询（≥3 个，全部真实执行，结果附原文证据）。

查询能力（对应“查得到、回得去”）：
  Q1 一跳邻域：给定核心实体，返回其全部直接关系及证据。
  Q2 谓词过滤：列出指定谓词的全部三元组，按论文分组。
  Q3 跨篇对照：找出两篇中同名/同类实体的关系，标注可对齐（有合并依据）与不得合并（进 conflicts）。
  Q4 否定与低置信：列出 stance=negated 或 confidence=low 的三元组。

用法：
  python3 kg_query.py --work /app/work --out /app/output/result.json [--all]
"""
import json
import os
import sys


def main():
    args = sys.argv[1:]
    work = "/app/work"
    out = "/app/output/result.json"
    run_all = "--all" in args
    i = 0
    while i < len(args):
        if args[i] == "--work":
            work = args[i+1]; i += 2
        elif args[i] == "--out":
            out = args[i+1]; i += 2
        else:
            i += 1

    kg = json.load(open(os.path.join(work, "kg.json"), encoding="utf-8"))
    nodes = kg["nodes"]
    triples = kg["triples"]

    id2node = {n["entity_id"]: n for n in nodes}

    queries = []

    # Q1 一跳邻域：取度最高的实体
    if nodes:
        deg = {}
        for n in nodes:
            deg[n["entity_id"]] = 0
        for t in triples:
            deg[t["subject"]["entity_id"]] = deg.get(t["subject"]["entity_id"], 0) + 1
            deg[t["object"]["entity_id"]] = deg.get(t["object"]["entity_id"], 0) + 1
        core = max(nodes, key=lambda n: deg.get(n["entity_id"], 0))
        core_id = core["entity_id"]
        neighbors = [t for t in triples if t["subject"]["entity_id"] == core_id or t["object"]["entity_id"] == core_id]
        queries.append({
            "query_id": "Q1",
            "question": f"一跳邻域：实体 {core['normalized_name']} 的全部直接关系",
            "executed": True,
            "result": [{"triple_id": t["triple_id"], "predicate": t["predicate"],
                        "subject": t["subject"]["name"], "object": t["object"]["name"]} for t in neighbors],
            "evidence": [{"source_id": t["evidence"]["source_id"], "paragraph_id": t["evidence"]["paragraph_id"], "quote": t["evidence"]["quote"]} for t in neighbors],
            "undetermined": "",
        })

    # Q2 谓词过滤：uses（若空则用出现最多的谓词）
    from collections import Counter
    pred_counts = Counter(t["predicate"] for t in triples)
    target_pred = "uses" if "uses" in pred_counts else (pred_counts.most_common(1)[0][0] if pred_counts else "uses")
    grouped = {}
    for t in triples:
        if t["predicate"] == target_pred:
            grouped.setdefault(t["evidence"]["source_id"], []).append(t)
    queries.append({
        "query_id": "Q2",
        "question": f"谓词过滤：predicate={target_pred} 的全部三元组，按论文分组",
        "executed": True,
        "result": [{"source_id": s, "count": len(ts),
                    "triples": [{"triple_id": t["triple_id"], "subject": t["subject"]["name"], "object": t["object"]["name"]} for t in ts]}
                   for s, ts in sorted(grouped.items())],
        "evidence": [{"source_id": t["evidence"]["source_id"], "paragraph_id": t["evidence"]["paragraph_id"], "quote": t["evidence"]["quote"]}
                     for ts in grouped.values() for t in ts],
        "undetermined": "无结果则如实为空" if not grouped else "",
    })

    # Q3 跨篇对照：同名实体（label 同、source 不同）的关系
    by_label = {}
    for n in nodes:
        lbl = n["normalized_name"].strip().lower()
        by_label.setdefault(lbl, []).append(n)
    cross = []
    cross_conflicts = []
    for lbl, lst in by_label.items():
        srcs = {n["source_id"] for n in lst}
        if len(srcs) > 1:
            rel_srcs = []
            for t in triples:
                if t["subject"]["entity_id"] in {n["entity_id"] for n in lst} or t["object"]["entity_id"] in {n["entity_id"] for n in lst}:
                    rel_srcs.append(t["evidence"]["source_id"])
            # 无显式合并依据的一律不得合并 → 进 conflicts
            cross_conflicts.append({
                "label": lbl,
                "source_ids": sorted(srcs),
                "action": "跨篇同名，依据不足，保留为独立节点",
            })
            cross.append({"label": lbl, "source_ids": sorted(srcs), "related_source_ids": sorted(set(rel_srcs))})
    queries.append({
        "query_id": "Q3",
        "question": "跨篇对照：两篇中同名实体的关系与处置",
        "executed": True,
        "result": cross,
        "evidence": [],
        "undetermined": "无跨篇同名时如实为空" if not cross else "",
    })

    # Q4 否定与低置信
    low = [t for t in triples if t.get("stance") == "negated" or t.get("confidence") == "low"]
    queries.append({
        "query_id": "Q4",
        "question": "否定与不确定：stance=negated 或 confidence=low 的三元组",
        "executed": True,
        "result": [{"triple_id": t["triple_id"], "predicate": t["predicate"], "stance": t["stance"], "confidence": t["confidence"]} for t in low],
        "evidence": [{"source_id": t["evidence"]["source_id"], "paragraph_id": t["evidence"]["paragraph_id"], "quote": t["evidence"]["quote"]} for t in low],
        "undetermined": "无否定/低置信三元组时如实为空" if not low else "",
    })

    # 写回 result.json
    result = json.load(open(out, encoding="utf-8"))
    result["result"]["queries"] = queries
    # 跨篇同名冲突并入 conflicts（诚实处置：不合并）
    existing_conflicts = result["result"].get("conflicts", []) or []
    for c in cross_conflicts:
        existing_conflicts.append({
            "entities": c["source_ids"],
            "kind": "cross_paper_same_name",
            "reason": "跨篇同名但无显式引用同指依据，通用术语不代表同一实例",
            "resolution": "保留为独立节点",
        })
    result["result"]["conflicts"] = existing_conflicts
    result["change_record"].append({"action": "S6 queries", "detail": f"executed {len(queries)} queries"})
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(json.dumps({"n_queries": len(queries),
                      "q1_neighbors": len(queries[0]["result"]) if queries else 0,
                      "q2_target": target_pred,
                      "q3_cross": len(cross),
                      "q4_low": len(low)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        try:
            r = json.load(open("/app/output/result.json", encoding="utf-8"))
        except Exception:
            r = {"case_id": "unknown"}
        r["status"] = "failed"
        r["status_reason"] = "kg_query crashed"
        r["limitations"] = ["kg_query crashed: " + traceback.format_exc()[-400:]]
        try:
            json.dump(r, open("/app/output/result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(traceback.format_exc())
        sys.exit(0)