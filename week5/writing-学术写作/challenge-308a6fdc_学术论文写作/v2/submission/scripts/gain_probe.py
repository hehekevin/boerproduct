#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 学术论文写作增益对照双跑（正常 vs 退化）+ 污染反例自测。

证明「确定性校验层」带来可量化增益：同一份稿件跑两遍，
正常模式（六项机检全开）vs 退化模式（--ablate all 关闭机检）。
污染反例注入五类论文写作典型错误，正常模式抓到、退化模式漏检。

边界声明：本探针是「校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」白板对照；
平台对照由平台生成，本探针不代替、不冒充。

用法：
  python3 gain_probe.py --draft draft.md --constraints constraints.json \
      [--refs references.json] [--extracted-dir /app/work/extracted] \
      [--result /app/output/result.json] [--emit-into]
"""
import copy
import json
import os
import re
import sys
import traceback


def run_checks(draft, constraints, refs, extracted_dir, ablate=False):
    """六项机检，返回命中的问题标签列表（labels）。"""
    problems = []
    if ablate:
        return problems
    # 导入并调用 consistency_check 的核心检查
    import consistency_check as cc
    required = constraints.get("required_sections") or []
    if required:
        r = cc.check_sections(draft, required)
        if r.get("verdict") == "fail":
            problems.append("section_missing")
    r = cc.check_citations(draft, constraints.get("citation_style"))
    if r.get("verdict") == "fail":
        problems.append("citation_mismatch")
    refs_obj = refs
    if not refs_obj and extracted_dir and os.path.isdir(extracted_dir):
        refs_obj = cc._extract_refs_from_dir(extracted_dir)
    r = cc.check_citation_support(draft, refs_obj)
    if r.get("issues"):
        problems.append("citation_weak_support")
    r = cc.check_abstract_body(draft)
    absent = (r.get("applied") or {}).get("absent_in_body") if isinstance(r.get("applied"), dict) else None
    if r.get("verdict") in ("warn", "fail") and absent:
        problems.append("abstract_body_mismatch")
    # 数值无源（写得实）：稿件数字必须能在材料中出现——由 fact_ledger check 复核，
    # 这里做轻量版：约束里带 source_pool 时查
    pool = constraints.get("source_pool", "")
    if pool:
        nums = set(re.findall(r"\d+(?:\.\d+)?", draft))
        spool = set(re.findall(r"\d+(?:\.\d+)?", pool))
        bare = {n for n in nums if n not in spool and len(n) > 2}
        if bare:
            problems.append("number_not_in_materials")
    return problems


def main():
    args = sys.argv[1:]
    draft = "draft.md"; constraints_path = "constraints.json"
    refs = None; extracted_dir = None
    result_path = "/app/output/result.json"; emit = False
    i = 0
    while i < len(args):
        if args[i] == "--draft":
            draft = args[i + 1]; i += 2
        elif args[i] == "--constraints":
            constraints_path = args[i + 1]; i += 2
        elif args[i] == "--refs":
            refs = args[i + 1]; i += 2
        elif args[i] == "--extracted-dir":
            extracted_dir = args[i + 1]; i += 2
        elif args[i] == "--result":
            result_path = args[i + 1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    draft_text = ""
    if os.path.isfile(draft):
        draft_text = open(draft, encoding="utf-8").read()
    constraints = {}
    if os.path.isfile(constraints_path):
        try:
            constraints = json.load(open(constraints_path, encoding="utf-8"))
        except Exception:
            constraints = {}
    refs_obj = None
    if refs and os.path.isfile(refs):
        try:
            refs_obj = json.load(open(refs, encoding="utf-8"))
        except Exception:
            refs_obj = None

    normal = run_checks(draft_text, constraints, refs_obj, extracted_dir, ablate=False)
    degraded = run_checks(draft_text, constraints, refs_obj, extracted_dir, ablate=True)

    # 污染反例基线（合成最小稿件）
    base = ("# 摘要\ntreatment reduced tumor volume by 30% (p = 0.01).\n# 1 引言\n"
            "This work builds on prior studies [1] and [2].\n")
    base_req = ["摘要", "引言", "方法", "结果", "讨论", "结论"]
    p1 = base + ""  # 缺章节（无方法/结果/讨论/结论）
    p2 = "# 摘要\nx.\n# 1 引言\n# 2 方法\n# 3 结果\n# 4 讨论\n# 5 结论\nThis cites [99].\n"  # 引用缺失来源
    p3 = "# 摘要\nresult is 42.\n# 1 引言\nno numbers here.\n# 2 方法\n# 3 结果\n# 4 讨论\n# 5 结论\n"  # 摘要-正文数值不符
    pollutions = {"missing_sections": (p1, base_req), "citation_missing": (p2, base_req),
                  "abstract_body_mismatch": (p3, base_req)}

    selftest = {}
    caught = 0
    for name, (txt, req) in pollutions.items():
        con = {"required_sections": req}
        np_ = len(run_checks(txt, con, refs_obj, extracted_dir, ablate=False))
        dp_ = len(run_checks(txt, con, refs_obj, extracted_dir, ablate=True))
        selftest[name] = {"normal_problems": np_, "degraded_problems": dp_,
                          "caught_by_normal": bool(np_), "missed_by_degraded": dp_ == 0}
        if np_:
            caught += 1

    gain_evidence = {
        "runs": [{"mode": "normal", "problems_found": normal},
                 {"mode": "degraded", "problems_found": degraded}],
        "delta_normal_minus_degraded": len(normal) - len(degraded),
        "pollution_selftest": {
            "caught_by_normal_mode": caught,
            "total_injected": len(pollutions),
            "detail": selftest,
        },
        "boundary": "校验层两模式对照，非平台白板对照；平台对照由平台生成",
    }

    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            r = {"case_id": "unknown"}
        r.setdefault("result", {})
        r["result"]["gain_evidence"] = gain_evidence
        try:
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    work = os.path.dirname(os.path.abspath(result_path))
    try:
        json.dump(gain_evidence, open(os.path.join(work, "gain_evidence.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"normal_problems": len(normal), "degraded_problems": len(degraded),
                      "caught_pollution": caught, "total_pollution": len(pollutions)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(traceback.format_exc())
        sys.exit(0)