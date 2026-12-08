#!/usr/bin/env python3
"""kg_extract.py — 图谱构建管线：实体/关系抽取 + 别名归一 + 来源绑定 + 导出（纯标准库）。

设计定位（关键）：
- 语义抽取（哪些是实体、什么关系、方向）是模型的活；本脚本用学术通用正则做确定性打底，
  并优先吸收 LLM 产出（/app/work/llm_entities.json、/app/work/llm_triples.json）。
- 本脚本不可替代的价值是「对得齐」与「查得到回得去」的机械保证：
  跨篇隔离（实体 key = source_id + normalized_name，同名不跨篇合并）、
  别名归一、消重、来源绑定、CSV/JSON 同源导出 —— 这些由脚本确定性完成，verify_check 可复核。

关键正确性约束（题面「对得齐」）：
  - 两篇论文的实体默认独立，即使同名（如 transformer）也是两个节点；
    跨篇合并只在有显式同指依据时才做（由模型在 llm 层声明，本脚本不擅自跨篇合并）。
  - 实体 key = (source_id, normalized_name)，保证跨篇同名不融合。

用法：
  python3 kg_extract.py --work /app/work --out /app/output/result.json
"""
import json
import os
import re
import sys

# 学术通用的保守正则打底（不硬编码领域专名，避免真实论文 0 命中）。
GENERIC_PATTERNS = {
    "method": re.compile(r"(?i)\b(model|algorithm|framework|architecture|network|approach|method|pipeline|transformer|cnn|lstm|svm|随机森林|神经网络|深度学习|机器学习|模型|算法|框架|方法|架构)\b"),
    "task": re.compile(r"(?i)\b(classification|detection|segmentation|prediction|generation|retrieval|summarization|recognition|regression|聚类|分类|检测|分割|预测|生成|检索|识别|回归)\b"),
    "metric": re.compile(r"(?i)\b(accuracy|precision|recall|f1|auc|rmse|mae|mse|bleu|rouge|perplexity|roc|准确率|精度|召回率|召回|误差|均方|曲线下面积)\b"),
    "material": re.compile(r"(?i)\b(dataset|benchmark|corpus|samples?|reagents?|antibod(?:y|ies)|cell lines?|proteins?|genes?|菌株|细胞|蛋白|基因|数据集|语料|样本|试剂|抗体|reagent)\b"),
}

RELATION_PATTERNS = [
    (re.compile(r"(?i)(used?|using|采用|使用|利用|通过|基于|based on|applied|employed)"), "uses", "forward"),
    (re.compile(r"(?i)(outperform[s]?|superior to|better than|优于|胜过|超过|显著高于)"), "outperforms", "forward"),
    (re.compile(r"(?i)(improve[sd]?|enhance[sd]?|提升|改善|增强|改进)"), "improves", "forward"),
    (re.compile(r"(?i)(achieved?|reached?|attained?|达到|取得|获得|实现)"), "achieves", "forward"),
    (re.compile(r"(?i)(support[s]?|confirm[s]?|验证|支持|证实|一致)"), "supports", "forward"),
    (re.compile(r"(?i)(contradict[s]?|inconsistent|矛盾|不一致|相反)"), "contradicts", "forward"),
    (re.compile(r"(?i)(part of|consist[s]? of|组成|包含)"), "part_of", "forward"),
    (re.compile(r"(?i)(evaluat(?:e|ed|es)|assess(?:ed|es)?|benchmark(?:ed)?|评估|评测|检验)"), "evaluates", "forward"),
    (re.compile(r"(?i)(deriv(?:e|ed|es)? from|来源于|派生自|来自)"), "derived_from", "forward"),
]

ENTITY_TYPE_SET = {"method", "dataset", "material", "task", "metric", "result", "disease", "gene", "researcher", "other"}
PREDICATE_SET = {"uses", "compares", "improves", "outperforms", "achieves", "supports", "contradicts", "part_of", "evaluates", "derived_from", "related_to"}


def norm_alias(s):
    """别名归一（机械可复核）：小写 + 去空白/连字符/下划线/斜杠，常见缩写映射。"""
    x = re.sub(r"[\s\-_/]+", "", str(s).strip().lower())
    ABB = {
        "convolutionalneuralnetwork": "CNN", "recurrentneuralnetwork": "RNN",
        "supportvectormachine": "SVM", "naturallanguageprocessing": "NLP",
        "largelanguagemodel": "LLM", "machinelearning": "ML",
        "deeplearning": "DL", "randomforest": "Random Forest",
    }
    return ABB.get(x, str(s).strip())


def nkey(src, name):
    """复合实体键 = source_id + normalized_name（保证跨篇同名不融合）。"""
    return f"{src}::{norm_alias(name)}"


def load_llm(work, name):
    p = os.path.join(work, name)
    if os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return None
    return None


def load_papers(work):
    p = os.path.join(work, "papers.json")
    if os.path.isfile(p):
        d = json.load(open(p, encoding="utf-8"))
        return d.get("papers", [])
    return []


def _nearest_entity_before(text, pos):
    """返回 text[:pos] 中位置最靠后（离 pos 最近）的实体名；无则 None。"""
    best = None
    best_pos = -1
    for kind, pat in GENERIC_PATTERNS.items():
        for m in pat.finditer(text, 0, pos):
            if m.end() > best_pos:
                best = m.group(0)
                best_pos = m.end()
    return best


def _nearest_entity_after(text, pos):
    """返回 text[pos:] 中位置最靠前的实体名；无则 None。"""
    best = None
    best_pos = None
    for kind, pat in GENERIC_PATTERNS.items():
        for m in pat.finditer(text, pos):
            if best_pos is None or m.start() < best_pos:
                best = m.group(0)
                best_pos = m.start()
    return best


def extract_generic(papers):
    """通用正则打底抽取（仅保底，优先用 LLM 结果覆盖）。返回 (nodes, edges)。"""
    nodes = {}  # 复合 key -> node dict
    edges = []  # subject/object 为复合 key

    def add(key, src, label, kind, pid, quote):
        if key not in nodes:
            nodes[key] = {"entity_id": "", "mention": label, "normalized_name": label,
                          "type": kind, "aliases": [], "source_id": src,
                          "evidence": [], "attribution": "unclear", "note": ""}
        n = nodes[key]
        ev = {"paragraph_id": pid, "quote": quote[:60]}
        if not any(e.get("paragraph_id") == pid for e in n["evidence"]):
            n["evidence"].append(ev)

    for paper in papers:
        src = paper.get("source_id", "P1")
        pid = paper.get("paragraph_id", "p1")
        text = paper.get("text", "")
        # entities
        for kind, pat in GENERIC_PATTERNS.items():
            for m in pat.finditer(text):
                w = m.group(0)
                c0 = max(0, m.start() - 30)
                c1 = min(len(text), m.end() + 30)
                add(nkey(src, w), src, w, kind, pid, text[c0:c1].strip())
        # relations
        for pat, pred, _dir in RELATION_PATTERNS:
            for m in pat.finditer(text):
                subj_name = _nearest_entity_before(text, m.start())
                obj_name = _nearest_entity_after(text, m.end())
                if subj_name and obj_name:
                    skey = nkey(src, subj_name)
                    okey = nkey(src, obj_name)
                    if skey != okey:
                        c0 = max(0, m.start() - 40)
                        c1 = min(len(text), m.end() + 40)
                        quote = text[c0:c1].strip()
                        edges.append({"subject": skey, "predicate": pred, "object": okey,
                                      "source_id": src, "paragraph_id": pid, "quote": quote[:60],
                                      "stance": "affirmed", "confidence": "medium", "attribution": "unclear",
                                      "condition": "", "note": "generic-pattern extraction (baseline)"})
    return nodes, edges


def digest_llm_entities(raw):
    """把 LLM 精抽的实体写入 nodes，键=source_id+normalized_name。"""
    nodes = {}
    order = raw if isinstance(raw, list) else raw.get("entities", [])
    for e in order if isinstance(order, list) else []:
        name = e.get("normalized_name") or e.get("name") or e.get("mention") or ""
        if not name:
            continue
        kind = e.get("type") or "other"
        if kind not in ENTITY_TYPE_SET:
            kind = "other"
        src = e.get("source_id", "P1")
        key = nkey(src, name)
        evidence = e.get("evidence", [])
        if isinstance(evidence, dict):
            evidence = [evidence]
        nodes[key] = {
            "entity_id": e.get("entity_id", ""),
            "mention": e.get("mention") or name,
            "normalized_name": name,
            "type": kind,
            "aliases": e.get("aliases", []) or [],
            "source_id": src,
            "evidence": [{"paragraph_id": ev.get("paragraph_id", ""), "quote": str(ev.get("quote", ""))[:60]} for ev in evidence if isinstance(ev, dict)],
            "attribution": e.get("attribution", "unclear"),
            "note": e.get("note", ""),
        }
    return nodes


def digest_llm_triples(raw):
    """把 LLM 精抽的关系写成三元组，subject/object 用 (source_id, name) 复合键。

    三元组属于单一 source_id（跨篇不融合）；subject/object 默认落在三元组自身 source。
    """
    triples = []
    order = raw if isinstance(raw, list) else raw.get("triples", [])
    for t in order if isinstance(order, list) else []:
        subj = t.get("subject", {})
        obj = t.get("object", {})
        pred = t.get("predicate", "")
        if pred not in PREDICATE_SET:
            continue
        ev = t.get("evidence", {})
        src = (ev.get("source_id") or t.get("source_id") or "P1")
        subj_name = subj.get("name") or subj.get("normalized_name") or ""
        obj_name = obj.get("name") or obj.get("normalized_name") or ""
        if not subj_name or not obj_name:
            continue
        triples.append({
            "subject": nkey(src, subj_name),
            "predicate": pred,
            "object": nkey(src, obj_name),
            "source_id": src,
            "paragraph_id": ev.get("paragraph_id", ""),
            "quote": str(ev.get("quote", ""))[:60],
            "stance": t.get("stance", "affirmed"),
            "confidence": t.get("confidence", "medium"),
            "attribution": t.get("attribution", "unclear"),
            "condition": t.get("condition", ""),
            "note": t.get("note", ""),
        })
    return triples


def main():
    args = sys.argv[1:]
    work = "/app/work"
    out = "/app/output/result.json"
    i = 0
    while i < len(args):
        if args[i] == "--work":
            work = args[i+1]; i += 2
        elif args[i] == "--out":
            out = args[i+1]; i += 2
        else:
            i += 1

    papers = load_papers(work)

    # 1) 实体：优先 LLM 精抽，否则通用正则打底
    llm_entities = load_llm(work, "llm_entities.json")
    if llm_entities:
        nodes = digest_llm_entities(llm_entities)
    else:
        nodes, _ = extract_generic(papers)

    # 2) 关系：优先 LLM 精抽，否则通用正则打底
    llm_triples = load_llm(work, "llm_triples.json")
    if llm_triples is not None:
        triples = digest_llm_triples(llm_triples)
    else:
        _, triples = extract_generic(papers)

    # 3) 只保留 subject/object 都在 nodes 里的边（登记表一致性）
    valid_triples = [t for t in triples if t["subject"] in nodes and t["object"] in nodes]

    # 4) 分配 entity_id（{src}-E{编号}）与 triple_id（{src}-T{编号}）
    cnt_by_src = {}
    ordered_nodes = []
    for key in sorted(nodes.keys()):
        n = nodes[key]
        src = n["source_id"]
        seq = cnt_by_src.get(src, 0) + 1
        cnt_by_src[src] = seq
        n["entity_id"] = f"{src}-E{seq:02d}"
        ordered_nodes.append(n)

    triples_out = []
    tcnt_by_src = {}
    for t in valid_triples:
        src = t["source_id"]
        seq = tcnt_by_src.get(src, 0) + 1
        tcnt_by_src[src] = seq
        subj = nodes[t["subject"]]
        obj = nodes[t["object"]]
        triples_out.append({
            "triple_id": f"{src}-T{seq:03d}",
            "subject": {"entity_id": subj["entity_id"], "name": subj["normalized_name"], "type": subj["type"]},
            "predicate": t["predicate"],
            "object": {"entity_id": obj["entity_id"], "name": obj["normalized_name"], "type": obj["type"]},
            "direction": "subject_to_object",
            "condition": t.get("condition", ""),
            "stance": t.get("stance", "affirmed"),
            "confidence": t.get("confidence", "medium"),
            "evidence": {"source_id": t["source_id"], "paragraph_id": t["paragraph_id"], "quote": t["quote"]},
            "attribution": t.get("attribution", "unclear"),
            "note": t.get("note", ""),
        })

    # 5) 同名异义/跨篇同名登记：label 同、(source 不同 或 kind 不同)
    by_label = {}
    for n in ordered_nodes:
        by_label.setdefault(n["normalized_name"].lower(), []).append((n["entity_id"], n["type"], n["source_id"]))
    ambiguous = []
    for label, lst in by_label.items():
        kinds = {k for _, k, _ in lst}
        srcs = {s for _, _, s in lst}
        if len(kinds) > 1:
            ambiguous.append({"label": label, "kinds": sorted(kinds),
                              "action": "同名异义——保留独立节点并标注类型"})
        elif len(srcs) > 1:
            ambiguous.append({"label": label, "source_ids": sorted(srcs),
                              "action": "跨篇同名——保留独立节点，合并依据不足时不融合"})

    # 6) 导出 CSV / JSON
    outdir = os.path.join(work, "output")
    os.makedirs(outdir, exist_ok=True)
    import csv
    with open(os.path.join(outdir, "nodes.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["entity_id", "normalized_name", "type", "source_id", "aliases", "attribution", "evidence_paragraph_ids", "note"])
        for n in ordered_nodes:
            pids = ";".join(e["paragraph_id"] for e in n["evidence"])
            w.writerow([n["entity_id"], n["normalized_name"], n["type"], n["source_id"],
                        ";".join(n["aliases"]), n["attribution"], pids, n["note"]])
    with open(os.path.join(outdir, "edges.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["triple_id", "subject_id", "subject_name", "predicate", "object_id", "object_name",
                    "direction", "condition", "stance", "confidence", "source_id", "paragraph_id", "quote", "attribution", "note"])
        for t in triples_out:
            w.writerow([t["triple_id"], t["subject"]["entity_id"], t["subject"]["name"], t["predicate"],
                        t["object"]["entity_id"], t["object"]["name"], t["direction"], t["condition"],
                        t["stance"], t["confidence"], t["evidence"]["source_id"], t["evidence"]["paragraph_id"],
                        t["evidence"]["quote"], t["attribution"], t["note"]])
    json.dump(triples_out, open(os.path.join(outdir, "triples.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 7) 写回 result.json
    result = json.load(open(out, encoding="utf-8")) if os.path.isfile(out) else {"case_id": "unknown"}
    result["result"]["entities"] = ordered_nodes
    result["result"]["triples"] = triples_out
    result["result"]["ambiguous"] = ambiguous
    result["outputs"] = {"nodes_csv": "nodes.csv", "edges_csv": "edges.csv", "triples_json": "triples.json"}
    result["status"] = "partial"
    result["change_record"].append({"action": "S3/S4 extraction", "detail": f"entities={len(ordered_nodes)}, triples={len(triples_out)}"})
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 存中间产物供 query/verify 用
    json.dump({"nodes": ordered_nodes, "triples": triples_out, "ambiguous": ambiguous},
              open(os.path.join(work, "kg.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(json.dumps({"n_nodes": len(ordered_nodes), "n_triples": len(triples_out),
                      "n_ambiguous": len(ambiguous), "llm_entities": bool(llm_entities),
                      "llm_triples": llm_triples is not None}, ensure_ascii=False))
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
        r["status_reason"] = "kg_extract crashed"
        r["limitations"] = ["kg_extract crashed: " + traceback.format_exc()[-400:]]
        try:
            json.dump(r, open("/app/output/result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(traceback.format_exc())
        sys.exit(0)