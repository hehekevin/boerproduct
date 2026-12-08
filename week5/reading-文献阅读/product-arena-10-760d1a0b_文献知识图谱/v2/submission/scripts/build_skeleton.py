#!/usr/bin/env python3
"""build_skeleton.py — 输入盘点 + 落 result.json 骨架（纯标准库，退出码恒 0）。

职责：
1. 读 /input/case.json 与 task.md，提取 case_id 与 output_contract 字段清单。
2. 读 corpus-manifest.json / material.json / primary-material.json / secondary-material.json，
   构建论文段落池 /app/work/papers.json（每段带 source_id / paragraph_id / text / page 占位）。
3. 落 result.json 骨架（含 case_id + output_contract 全字段 + result/evidence/status/uncertainties），
   并把契约字段登记到 /app/work/ledger.json 供后续脚本核对。

原则：只做文件读取与骨架落盘，不做语义抽取；失败也交付（写诚实 status）。
"""
import json
import os
import sys
import traceback

CASE = "/input/case.json"
TASK = "/input/task.md"


def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def find_file(root, names):
    """按候选名在输入目录查找第一个存在的文件（不静默降级）。"""
    for n in names:
        p = os.path.join(root, n)
        if os.path.isfile(p):
            return p
    return None


def iter_items(data):
    """把各种可能的结构归一为可迭代的论文/段落容器。"""
    if isinstance(data, dict):
        yield data
    elif isinstance(data, list):
        for x in data:
            yield x


def normalize_material(data, src_id):
    """把一篇材料（JSON 或文本）归一为段落列表。"""
    paras = []
    if isinstance(data, dict):
        # JATS 式材料：paragraphs 或 body/section 展开
        for key in ("paragraphs", "paras", "sections", "body"):
            if key in data and isinstance(data[key], list):
                for i, item in enumerate(data[key]):
                    if isinstance(item, dict):
                        text = item.get("text") or item.get("content") or ""
                        pid = item.get("id") or item.get("paragraph_id") or item.get("no") or f"p{i+1}"
                        paras.append({"source_id": src_id, "paragraph_id": str(pid), "text": str(text)})
                    elif isinstance(item, str):
                        paras.append({"source_id": src_id, "paragraph_id": f"p{i+1}", "text": item})
                return paras
        # 单个对象带文本字段
        text = data.get("text") or data.get("content") or data.get("full_text") or ""
        if text:
            pid = data.get("id") or data.get("paragraph_id") or "p1"
            return [{"source_id": src_id, "paragraph_id": str(pid), "text": str(text)}]
        return paras
    elif isinstance(data, str):
        return [{"source_id": src_id, "paragraph_id": "p1", "text": data}]
    return paras


def main():
    args = sys.argv[1:]
    out = "/app/output/result.json"
    work = "/app/work"
    input_root = "/input"
    i = 0
    while i < len(args):
        if args[i] == "--case":
            global CASE
            CASE = args[i+1]; i += 2
        elif args[i] == "--out":
            out = args[i+1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i+1]; i += 2
        elif args[i] == "--input-root":
            input_root = args[i+1]; i += 2
        else:
            i += 1

    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    case = read_json(CASE)
    task_text = read_text(TASK)
    case_id = "unknown"
    contract = {}
    if case:
        if isinstance(case, dict):
            case_id = case.get("case_id") or case.get("id") or case.get("caseId") or "unknown"
            contract = case.get("output_contract") or case.get("contract") or {}

    papers = []
    manifest = None
    # 1) corpus-manifest
    mf = find_file(input_root, ["corpus-manifest.json", "corpus_manifest.json"])
    if mf:
        manifest = read_json(mf)
    # 2) primary / secondary material
    for key, file_key, default_src in (
        ("primary", "primary-material.json", "P1"),
        ("secondary", "secondary-material.json", "P2"),
    ):
        f = find_file(input_root, [file_key])
        if f:
            data = read_json(f)
            paras = normalize_material(data, default_src)
            papers.extend(paras)
    # 3) 若无 primary/secondary，读 material.json 索引 + 案例内材料
    if not papers:
        mat = find_file(input_root, ["material.json", "papers.json", "materials.json"])
        if mat:
            mdata = read_json(mat)
            # 可能是 {"papers": [...]} 或 {"material": {...}} 或 {"paragraphs": [...]}
            if isinstance(mdata, dict):
                plist = mdata.get("papers") or mdata.get("paragraphs")
                if isinstance(plist, list):
                    for pi, pdoc in enumerate(plist):
                        src = pdoc.get("source_id") or pdoc.get("paper_id") or f"P{pi+1}"
                        paras = normalize_material(pdoc, src)
                        papers.extend(paras)
                else:
                    for k, doc in mdata.items():
                        if k == "material":
                            for kk, dd in doc.items():
                                papers.extend(normalize_material(dd, str(kk)))
    # 4) 兜底：case.json 内嵌材料
    if not papers and case and isinstance(case, dict):
        for key in ("papers", "paragraphs", "materials", "documents"):
            if key in case and isinstance(case[key], list):
                for pi, pdoc in enumerate(case[key]):
                    src = (pdoc.get("source_id") or pdoc.get("paper_id") or f"P{pi+1}") if isinstance(pdoc, dict) else f"P{pi+1}"
                    papers.extend(normalize_material(pdoc, src))

    # 写 papers.json 供后续脚本
    with open(os.path.join(work, "papers.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "papers": papers}, f, ensure_ascii=False, indent=1)

    # 契约字段登记到 ledger
    ledger = {
        "case_id": case_id,
        "output_contract_fields": sorted(contract.keys()) if isinstance(contract, dict) else [],
        "manifest": manifest if isinstance(manifest, dict) else None,
        "n_paragraphs": len(papers),
        "source_ids": sorted({p["source_id"] for p in papers}),
    }
    with open(os.path.join(work, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)

    # 落 result.json 骨架
    result = {
        "case_id": case_id,
        "status": "partial",  # 骨架阶段诚实为 partial，后续脚本补全
        "status_reason": "skeleton created, awaiting extraction/query/verify",
        "result": {
            "entity_types_contract": sorted(contract.get("entity_types", [])) if isinstance(contract, dict) else [],
            "relation_types_contract": sorted(contract.get("relation_types", [])) if isinstance(contract, dict) else [],
            "source_ids": ledger["source_ids"],
            "n_paragraphs": len(papers),
            "entities": [],
            "triples": [],
            "merges": [],
            "conflicts": [],
            "queries": [],
        },
        "evidence": [],
        "uncertainties": {"summary": "skeleton"},
        "unreported": [],
        "limitations": [],
        "outputs": {},
        "change_record": [{"action": "S0 skeleton built", "detail": f"case={case_id}, paragraphs={len(papers)}"}],
    }
    # 契约额外字段并入顶层
    if isinstance(contract, dict):
        for k in contract.keys():
            if k not in result:
                result[k] = None

    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": result["status"], "case_id": case_id,
                      "n_paragraphs": len(papers), "sources": ledger["source_ids"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # 失败也交付：写 error 标记但退出码恒 0
        try:
            with open("/app/output/result.json", "w", encoding="utf-8") as f:
                json.dump({"case_id": "unknown", "status": "failed",
                           "status_reason": "build_skeleton crashed", "traceback": traceback.format_exc()},
                          f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(traceback.format_exc())
        sys.exit(0)