#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_skeleton.py — Nanopublication 输入盘点 + 落 result.json 骨架（纯标准库，退出码恒 0）。

职责：
1. 读 /input/case.json 与 task.md，提取 case_id 与 output_contract 字段清单。
2. 归一化输入材料为 /app/work/source.json（论文元数据 + 结论段落 + 来源段落池，
   每段带 no/text/page），兼容多种挂载形态（内嵌文本 / material.json / papers.json / source.json）。
3. 落 result.json 骨架（含 case_id + output_contract 全字段 + result/evidence/status/uncertainties）。

原则：只做文件读取与骨架落盘，不做语义抽取；失败也交付（写诚实 status）。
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


def read_text(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def find_file(root, names):
    for n in names:
        p = os.path.join(root, n)
        if os.path.isfile(p):
            return p
    return None


def as_paragraphs(data):
    """把任意材料结构归一为段落列表 [{no,text,page}]。"""
    paras = []
    if isinstance(data, list):
        for i, item in enumerate(data):
            if isinstance(item, dict):
                t = item.get("text") or item.get("content") or item.get("sentence") or ""
                if not t:
                    continue
                paras.append({"no": item.get("no") or item.get("paragraph_id") or item.get("id") or i + 1,
                              "text": str(t),
                              "page": item.get("page") or item.get("page_no") or ""})
            elif isinstance(item, str) and item.strip():
                paras.append({"no": i + 1, "text": item, "page": ""})
        return paras
    if isinstance(data, dict):
        for key in ("paragraphs", "paras", "sections", "sentences", "body"):
            v = data.get(key)
            if isinstance(v, list):
                paras.extend(as_paragraphs(v))
                return paras
        # 单对象带文本
        t = data.get("text") or data.get("content") or data.get("full_text") or data.get("abstract") or ""
        if t:
            paras.append({"no": data.get("no") or data.get("paragraph_id") or 1,
                          "text": str(t),
                          "page": data.get("page") or ""})
        return paras
    if isinstance(data, str) and data.strip():
        return [{"no": 1, "text": data, "page": ""}]
    return paras


def main():
    args = sys.argv[1:]
    case_path = "/input/case.json"
    out = "/app/output/result.json"
    work = "/app/work"
    input_root = "/input"
    i = 0
    while i < len(args):
        if args[i] == "--case":
            case_path = args[i + 1]; i += 2
        elif args[i] == "--out":
            out = args[i + 1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i + 1]; i += 2
        elif args[i] == "--input-root":
            input_root = args[i + 1]; i += 2
        else:
            i += 1

    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    case = read_json(case_path) or {}
    task_text = read_text(os.path.join(input_root, "task.md"))
    case_id = case.get("case_id") or case.get("id") or case.get("caseId") or "unknown"
    contract = case.get("output_contract") or case.get("contract") or {}

    # —— 结论文本定位 ——
    conclusion = ""
    for k in ("conclusion", "claim", "claims", "assertion", "assertions", "statement", "abstract", "summary"):
        if k in case and isinstance(case[k], str) and case[k].strip():
            conclusion = case[k].strip()
            break
    if not conclusion:
        conclusion = (case.get("text") if isinstance(case.get("text"), str) else "") or ""

    # —— 来源段落池定位 ——
    paragraphs = []
    meta = {}
    # 1) 独立材料文件
    for name in ("source.json", "material.json", "materials.json", "papers.json", "paper.json"):
        f = find_file(input_root, [name])
        if f:
            d = read_json(f)
            if isinstance(d, dict):
                meta = {k: d.get(k) for k in ("title", "authors", "author", "year", "doi", "identifier")
                        if d.get(k) is not None}
                if "papers" in d and isinstance(d["papers"], list):
                    for pdoc in d["papers"]:
                        paragraphs.extend(as_paragraphs(pdoc))
                elif "material" in d:
                    paragraphs.extend(as_paragraphs(d["material"]))
                else:
                    paragraphs.extend(as_paragraphs(d))
            else:
                paragraphs.extend(as_paragraphs(d))
            if paragraphs:
                break
    # 2) 兜底：case.json 内嵌材料
    if not paragraphs:
        for key in ("papers", "paragraphs", "materials", "documents", "source_text", "full_text"):
            v = case.get(key)
            if v is not None:
                paragraphs.extend(as_paragraphs(v))
                if paragraphs:
                    break
    # 3) 再兜底：case.json 里任何长文本字段
    if not paragraphs:
        for k, v in case.items():
            if isinstance(v, str) and len(v) > 40 and k not in ("case_id", "id", "task"):
                paragraphs.append({"no": 1, "text": v, "page": ""})
                break

    source = {
        "case_id": case_id,
        "title": meta.get("title") or case.get("title") or "",
        "authors": meta.get("authors") or meta.get("author") or case.get("authors") or [],
        "year": meta.get("year") or case.get("year") or "",
        "doi": meta.get("doi") or meta.get("identifier") or case.get("doi") or "",
        "conclusion": conclusion,
        "paragraphs": paragraphs,
    }
    with open(os.path.join(work, "source.json"), "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, indent=1)

    # 契约字段登记
    ledger = {
        "case_id": case_id,
        "output_contract_fields": sorted(contract.keys()) if isinstance(contract, dict) else [],
        "n_paragraphs": len(paragraphs),
        "has_conclusion": bool(conclusion),
    }
    with open(os.path.join(work, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)

    # 落 result.json 骨架
    result = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "skeleton created, awaiting assertion extraction",
        "result": {
            "source_paper": {
                "title": source["title"], "authors": source["authors"],
                "year": source["year"], "doi_or_identifier": source["doi"],
                "n_paragraphs": len(paragraphs),
            },
            "assertions": [],
            "outputs": {},
            "statistics": {"candidates_extracted": 0, "assertions_passed": 0},
        },
        "evidence": [],
        "uncertainties": [],
        "unreported": [],
        "limitations": [],
        "change_record": [{"action": "S0 skeleton built",
                           "detail": "case=%s, paragraphs=%d, conclusion=%d chars" % (
                               case_id, len(paragraphs), len(conclusion))}],
    }
    if isinstance(contract, dict):
        for k in contract.keys():
            if k not in result:
                result[k] = None

    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print(json.dumps({"status": result["status"], "case_id": case_id,
                      "n_paragraphs": len(paragraphs), "has_conclusion": bool(conclusion)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        try:
            os.makedirs("/app/output", exist_ok=True)
            with open("/app/output/result.json", "w", encoding="utf-8") as f:
                json.dump({"case_id": "unknown", "status": "failed",
                           "status_reason": "build_skeleton crashed",
                           "traceback": traceback.format_exc()}, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(traceback.format_exc())
        sys.exit(0)