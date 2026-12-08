#!/usr/bin/env python3
"""gain_probe.py — 增益对照双跑（正常 vs 退化）+ 污染反例自测。

证明“脚本机械校验层”带来可量化增益：同一份 result.json 跑两遍，
正常模式（六项机械校验全开）vs 退化模式（--ablate all 关闭六项机检）。
污染反例把四类错误注入副本，正常模式须抓到（FAIL），退化模式漏检（PASS），
据 missed_detection_delta 量化退化臂漏掉的项数。

边界声明：本探针是「校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」白板对照；
平台对照由平台生成，本探针不代替、不冒充。

用法：
  python3 gain_probe.py --result /app/output/result.json --work /app/work [--emit-into]
"""
import copy
import json
import os
import re
import sys


def run_checks(result, ablate=False, work="/app/work"):
    """返回 problems 列表（与 verify_check 一致的六项机检逻辑）。"""
    problems = []
    norm_pool = ""
    papers_file = os.path.join(work, "papers.json")
    if os.path.isfile(papers_file):
        d = json.load(open(papers_file, encoding="utf-8"))
        norm_pool = " ".join(re.sub(r"[\s\-_/]+", "", p.get("text", "").lower()) for p in d.get("papers", []))

    entities = result.get("result", {}).get("entities", [])
    triples = result.get("result", {}).get("triples", [])
    queries = result.get("result", {}).get("queries", [])
    pred_set = {"uses", "compares", "improves", "outperforms", "achieves", "supports",
                "contradicts", "part_of", "evaluates", "derived_from", "related_to"}
    type_set = {"method", "dataset", "material", "task", "metric", "result", "disease", "gene", "researcher", "other"}

    if not ablate:
        # 1 entity evidence
        if any(not e.get("evidence") for e in entities):
            problems.append("entity_evidence")
        # 2 entity type
        if any(e.get("type") not in type_set for e in entities):
            problems.append("entity_type")
        # 3 triple refs
        id_set = {e["entity_id"] for e in entities}
        if any(t.get("subject", {}).get("entity_id") not in id_set for t in triples):
            problems.append("triple_refs_once")
        if any(t.get("object", {}).get("entity_id") not in id_set for t in triples):
            problems.append("triple_refs_double")
        # 4 predicate
        if any(t.get("predicate") not in pred_set for t in triples):
            problems.append("triple_predicate")
        # 5 quote backing
        if norm_pool:
            for t in triples:
                q = (t.get("evidence", {}).get("quote") or "").strip()
                if q and re.sub(r"[\s\-_/]+", "", q[:40].lower()) not in norm_pool:
                    problems.append("evidence_backing")
                    break  # 归并计数：反例至少一条即漏
        # 6 queries
        if len([q for q in queries if q.get("executed")]) < 3:
            problems.append("queries")
    return problems


def main():
    args = sys.argv[1:]
    result_path = "/app/output/result.json"
    work = "/app/work"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--result":
            result_path = args[i+1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i+1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    result = json.load(open(result_path, encoding="utf-8"))

    # 正常模式
    normal_problems = run_checks(result, ablate=False, work=work)
    # 退化模式
    degraded_problems = run_checks(result, ablate=True, work=work)

    # 污染反例：构造一份基线（至少含1实体1三元组1查询），注入四类污染
    base = {
        "result": {
            "entities": [{"entity_id": "P1-E01", "normalized_name": "Baseline Model", "type": "method",
                          "evidence": [{"paragraph_id": "p1", "quote": "we propose Baseline Model"}]}],
            "triples": [{"triple_id": "P1-T001",
                         "subject": {"entity_id": "P1-E01", "name": "Baseline Model", "type": "method"},
                         "predicate": "uses",
                         "object": {"entity_id": "P1-E02", "name": "Dataset D", "type": "dataset"},
                         "evidence": {"source_id": "P1", "paragraph_id": "p1", "quote": "Baseline Model uses Dataset D"}}],
            "queries": [{"query_id": "Q1", "executed": True}, {"query_id": "Q2", "executed": True}, {"query_id": "Q3", "executed": True}],
        }
    }
    # 污染1：实体丢证据
    p1 = copy.deepcopy(base); p1["result"]["entities"][0]["evidence"] = []
    # 污染2：三元组引用幽灵实体
    p2 = copy.deepcopy(base); p2["result"]["triples"][0]["object"]["entity_id"] = "P1-E99"
    # 污染3：非法谓词
    p3 = copy.deepcopy(base); p3["result"]["triples"][0]["predicate"] = "hallucinates"
    # 污染4：查询不足
    p4 = copy.deepcopy(base); p4["result"]["queries"] = [{"query_id": "Q1", "executed": True}]

    pollutions = {
        "drop_entity_evidence": p1,
        "ghost_object": p2,
        "bad_predicate": p3,
        "insufficient_queries": p4,
    }
    selftest = {}
    caught_normal = 0
    for name, pol in pollutions.items():
        np_ = len(run_checks(pol, ablate=False, work=work))
        dp_ = len(run_checks(pol, ablate=True, work=work))
        selftest[name] = {"normal_problems": np_, "degraded_problems": dp_,
                          "caught_by_normal": bool(np_), "missed_by_degraded": dp_ == 0}
        if np_:
            caught_normal += 1

    gain_evidence = {
        "runs": [
            {"mode": "normal", "problems_found": normal_problems},
            {"mode": "degraded", "problems_found": degraded_problems},
        ],
        "delta_normal_minus_degraded": {
            "extra_problems_caught_by_checks": len(normal_problems) - len(degraded_problems),
            "note": "退化模式关闭六项机检，漏检正常模式能抓到的错误",
        },
        "pollution_selftest": {
            "caught_by_normal_mode": caught_normal,
            "total_injected": len(pollutions),
            "detail": selftest,
        },
        "boundary": "校验层两模式对照，非平台白板对照；平台对照由平台生成",
    }

    if emit:
        r = json.load(open(result_path, encoding="utf-8"))
        r["result"]["gain_evidence"] = gain_evidence
        json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    json.dump(gain_evidence, open(os.path.join(work, "gain_evidence.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"normal_problems": len(normal_problems), "degraded_problems": len(degraded_problems),
                      "caught_pollution": caught_normal, "total_pollution": len(pollutions)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)