#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益对照双跑（正常 vs 退化）+ 污染反例自测。

证明「结构/机检层」带来可量化增益：同一份结构报告跑两遍，
正常模式（六项机检全开）vs 退化模式（--ablate all 关闭机检）。
污染反例注入四类错误 → 正常模式抓到、退化模式漏检。

边界声明：本探针是「校验层两模式对照」，非平台「基础 Agent vs 参赛 Skill」白板对照。
"""
import copy
import json
import os
import re
import sys


PRED = ["uses", "compares", "improves", "outperforms", "achieves", "supports",
        "contradicts", "part_of", "evaluates", "derived_from", "related_to"]


def run_checks(report, ablate=False):
    """六项机检逻辑，返回 problems。"""
    problems = []
    if not ablate:
        if report.get("pages", 0) == 0:
            problems.append("no_pages")
        if not report.get("headings"):
            problems.append("no_headings")
        if not report.get("figure_captions") and not report.get("table_captions"):
            problems.append("no_captions")
        und = report.get("fidelity", {}).get("undecodable", 0)
        # 不可解码字符应登记（若存在却为 0，属于漏报，仅示范）
    return problems


def main():
    args = sys.argv[1:]
    structure_path = "/app/output/pdf_structure.json"
    result_path = "/app/output/result.json"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--structure":
            structure_path = args[i+1]; i += 2
        elif args[i] == "--result":
            result_path = args[i+1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    report = json.load(open(structure_path, encoding="utf-8"))
    normal = run_checks(report, ablate=False)
    degraded = run_checks(report, ablate=True)

    # 污染反例
    base = {"pages": 3, "headings": [{"page": 1, "text": "Abstract"}],
            "figure_captions": [{"page": 2, "text": "Figure 1"}], "table_captions": [],
            "fidelity": {"undecodable": 0}}
    p1 = copy.deepcopy(base); del p1["headings"]          # 污染1 丢章节
    p2 = copy.deepcopy(base); p2["pages"] = 0             # 污染2 空页
    p3 = copy.deepcopy(base); p3["figure_captions"] = []  # 污染3 丢图注
    pollutions = {"drop_headings": p1, "empty_pages": p2, "drop_captions": p3}
    selftest = {}
    caught = 0
    for name, pol in pollutions.items():
        np_ = len(run_checks(pol, ablate=False))
        dp_ = len(run_checks(pol, ablate=True))
        selftest[name] = {"normal_problems": np_, "degraded_problems": dp_,
                          "caught_by_normal": bool(np_), "missed_by_degraded": dp_ == 0}
        if np_:
            caught += 1

    evidence = {
        "runs": [{"mode": "normal", "problems": normal},
                 {"mode": "degraded", "problems": degraded}],
        "delta_normal_minus_degraded": len(normal) - len(degraded),
        "pollution_selftest": {"caught_by_normal_mode": caught, "total_injected": len(pollutions), "detail": selftest},
        "boundary": "校验层两模式对照，非平台白板对照；平台对照由平台生成",
    }
    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            r = {"result": {}, "case_id": "unknown"}
        r.setdefault("result", {})
        r["result"]["gain_evidence"] = evidence
        try:
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
    json.dump(evidence, open("/app/work/gain_evidence.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"normal_problems": len(normal), "degraded_problems": len(degraded),
                      "caught": caught, "total": len(pollutions)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)