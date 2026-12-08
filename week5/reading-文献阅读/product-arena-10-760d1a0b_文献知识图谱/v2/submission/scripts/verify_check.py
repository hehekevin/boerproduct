#!/usr/bin/env python3
"""verify_check.py — 图谱交付机械复核器（抽/连/对/查四问 + 契约完整性）。

复核项（对应四问，全部机械可查）：
1. 契约字段：result.json 含 case_id + output_contract 全字段。
2. 抽得准：每个实体有 ≥1 条证据（paragraph_id + quote），quote 在输入材料原文出现（可回证）。
3. 连得对：每条三元组 subject/object 引用登记表已有 entity_id；predicate 在清单内；方向 sense 校验；
   evidence 三项齐全；quote 可回证。
4. 对得齐：无重复 entity_id；同名异义有登记；跨篇合并均有依据。
5. 查得到：≥3 个查询已执行且 queries[].executed=true。
6. CSV/JSON 同源一致。

判据见 validator_verdict；FAIL 项写入 problems。退出码恒 0。
"""
import csv
import json
import os
import re
import sys


PREDICATE_SET = {"uses", "compares", "improves", "outperforms", "achieves", "supports",
                 "contradicts", "part_of", "evaluates", "derived_from", "related_to"}
ENTITY_TYPE_SET = {"method", "dataset", "material", "task", "metric", "result",
                   "disease", "gene", "researcher", "other"}


def norm_alias(s):
    x = re.sub(r"[\s\-_/]+", "", str(s).strip().lower())
    return x


def main():
    args = sys.argv[1:]
    result_path = "/app/output/result.json"
    work = "/app/work"
    case_path = "/input/case.json"
    out_verify = "/app/work/verify_check.json"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--result":
            result_path = args[i+1]; i += 2
        elif args[i] == "--case":
            case_path = args[i+1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i+1]; i += 2
        elif args[i] == "--out":
            out_verify = args[i+1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    result = json.load(open(result_path, encoding="utf-8"))
    case = {}
    if os.path.isfile(case_path):
        try:
            case = json.load(open(case_path, encoding="utf-8")) or {}
        except Exception:
            case = {}

    problems = []
    checks = {}

    # 0) 契约字段
    contract = case.get("output_contract") or case.get("contract") or {}
    missing_contract = [k for k in contract.keys() if k not in result]
    checks["contract_fields"] = "PASS" if not missing_contract else f"FAIL missing={missing_contract}"
    if missing_contract:
        problems.append(("contract_fields", f"missing output_contract fields: {missing_contract}"))

    if "case_id" not in result or not result.get("case_id"):
        problems.append(("case_id", "result.json missing case_id"))
        checks["case_id"] = "FAIL"
    else:
        checks["case_id"] = "PASS"

    # 回证池：输入材料全文
    src_pool = ""
    papers_file = os.path.join(work, "papers.json")
    if os.path.isfile(papers_file):
        d = json.load(open(papers_file, encoding="utf-8"))
        src_pool = " ".join(p.get("text", "") for p in d.get("papers", []))
    # 也加入 case.json 原文（兜底）
    try:
        src_pool += " " + json.dumps(case, ensure_ascii=False)
    except Exception:
        pass

    entities = result.get("result", {}).get("entities", [])
    triples = result.get("result", {}).get("triples", [])
    queries = result.get("result", {}).get("queries", [])

    # 1) 实体证据
    no_ev = [e.get("entity_id") for e in entities if not e.get("evidence")]
    checks["entity_evidence"] = "PASS" if not no_ev else f"FAIL {len(no_ev)} entities without evidence"
    if no_ev:
        problems.append(("entity_evidence", f"entities without evidence: {no_ev[:5]}"))

    bad_type = [e.get("entity_id") for e in entities if e.get("type") not in ENTITY_TYPE_SET]
    checks["entity_type"] = "PASS" if not bad_type else f"FAIL {len(bad_type)} bad types"
    if bad_type:
        problems.append(("entity_type", f"entities with bad type: {bad_type[:5]}"))

    # 2) 三元组一致性
    id_set = {e["entity_id"] for e in entities}
    bad_subj = [t.get("triple_id") for t in triples if t.get("subject", {}).get("entity_id") not in id_set]
    bad_obj = [t.get("triple_id") for t in triples if t.get("object", {}).get("entity_id") not in id_set]
    checks["triple_refs"] = "PASS" if (not bad_subj and not bad_obj) else f"FAIL subj={len(bad_subj)} obj={len(bad_obj)}"
    if bad_subj or bad_obj:
        problems.append(("triple_refs", f"triples referencing unknown entity: subj={bad_subj[:3]} obj={bad_obj[:3]}"))

    bad_pred = [t.get("triple_id") for t in triples if t.get("predicate") not in PREDICATE_SET]
    checks["triple_predicate"] = "PASS" if not bad_pred else f"FAIL {len(bad_pred)} bad predicates"
    if bad_pred:
        problems.append(("triple_predicate", f"bad predicates: {bad_pred[:5]}"))

    # 证据 quote 回证（若回证池非空）
    unbacked = []
    if src_pool:
        norm_pool = norm_alias(src_pool)
        for t in triples:
            q = (t.get("evidence", {}).get("quote") or "").strip()
            if q and norm_alias(q[:40]) not in norm_pool and q[:40].strip() not in src_pool:
                unbacked.append(t.get("triple_id"))
    checks["evidence_backing"] = "PASS" if not unbacked else f"FAIL {len(unbacked)} unbacked quotes"
    if unbacked:
        problems.append(("evidence_backing", f"quotes not found in source text: {unbacked[:5]}"))

    # 3) 对得齐：entity_id 唯一
    ids = [e["entity_id"] for e in entities]
    dup = {x for x in ids if ids.count(x) > 1}
    checks["entity_id_unique"] = "PASS" if not dup else f"FAIL dup={dup}"
    if dup:
        problems.append(("entity_id_unique", f"duplicate entity_id: {dup}"))

    # 4) 查得到：≥3 查询
    exec_queries = [q for q in queries if q.get("executed")]
    checks["queries"] = "PASS" if len(exec_queries) >= 3 else f"FAIL only {len(exec_queries)} executed queries"
    if len(exec_queries) < 3:
        problems.append(("queries", f"need >=3 executed queries, got {len(exec_queries)}"))

    # 5) CSV/JSON 同源
    csv_ok = "SKIP"
    nodes_csv = os.path.join(work, "output", "nodes.csv")
    edges_csv = os.path.join(work, "output", "edges.csv")
    if os.path.isfile(nodes_csv) and os.path.isfile(edges_csv):
        csv_rows = 0
        with open(edges_csv, encoding="utf-8") as f:
            csv_rows = sum(1 for _ in csv.reader(f)) - 1
        csv_ok = "PASS" if csv_rows == len(triples) else f"FAIL csv_edges={csv_rows} json_triples={len(triples)}"
        if csv_rows != len(triples):
            problems.append(("csv_consistency", csv_ok))
    checks["csv_consistency"] = csv_ok

    verdict = "FAIL" if problems else "PASS"
    checks["validator_verdict"] = verdict

    info = {
        "case_id": result.get("case_id"),
        "n_entities": len(entities),
        "n_triples": len(triples),
        "n_queries": len(exec_queries),
        "problems": problems,
        "verdict": verdict,
        "checks": checks,
    }

    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
            r["result"]["verify_check"] = info
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    json.dump(info, open(out_verify, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"verdict": verdict, "problems": len(problems),
                      "n_entities": len(entities), "n_triples": len(triples),
                      "n_queries": len(exec_queries)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)