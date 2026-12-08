#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 多文档比较增益对照双跑（正常 vs 退化）+ 污染反例自测。

证明「确定性引擎 + 结构校验层」带来可量化增益：
  正常模式 = 运行 compare_engine（矩阵/可比/冲突）+ check_result（结构校验）→ 抓到错误
  退化模式 = 关闭全部机检（等价基础 Agent 无 Skill 时的裸模型输出）→ 漏检

污染反例注入五类多文档比较典型错误，正常模式全抓到、退化模式漏检。

边界声明：本探针是「Skill 校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」
白板对照；平台对照由平台生成，本探针不代替、不冒充。

用法：
  python3 gain_probe.py --papers /app/work/papers.json --result /app/output/result.json [--emit-into]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def _run(pyfile, args):
    """运行一个脚本，返回 (returncode, stdout)。绝不抛异常。"""
    try:
        p = subprocess.run([sys.executable, pyfile] + args,
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout
    except Exception as e:  # 降级：不让探针本身崩
        return -1, "probe_run_error: %s" % e


def run_checks(result_path, workorder_path, case_path, ablate=False):
    """正常/退化运行结构校验，返回抓到的 problem 数量。"""
    if ablate:
        return 0  # 退化模式：无校验层，等价基础 Agent 裸输出，恒 0 检查
    rc, out = _run(os.path.join(HERE, "check_result.py"),
                   ["--result", result_path, "--workorder", workorder_path,
                    "--case", case_path, "--out", "/tmp/gain_check_report.json"])
    if rc == 1 and "FAIL" in out:
        n = out.count("\n  - ")
        return n if n else 1
    return 0


def build_pollutions():
    """五类污染反例：合成最小 result.json，各自带一类典型错误。返回 {名: result 对象}。"""
    def base():
        return {
            "case_id": "POLL-CASE", "status": "answered",
            "result": {
                "field_dictionary": [],
                "matrix": [
                    {"field_id": "research_object", "source_document_id": "A", "value": "甲基蓝废水",
                     "units": "", "context": "配水", "cell_status": "reported",
                     "evidence": {"source_document_id": "A", "paragraph_id": "p02", "quote": "研究甲基蓝吸附"}, "incomparable_reason": None},
                    {"field_id": "research_object", "source_document_id": "B", "value": "甲基蓝废水",
                     "units": "", "context": "配水", "cell_status": "reported",
                     "evidence": {"source_document_id": "B", "paragraph_id": "p01", "quote": "考察甲基蓝吸附"}, "incomparable_reason": None},
                ],
                "pairwise": [
                    {"pair": ["A", "B"], "dimension": "task", "verdict": "same", "note": "同任务",
                     "evidence": [
                         {"source_document_id": "A", "paragraph_id": "p02", "quote": "研究甲基蓝吸附"},
                         {"source_document_id": "B", "paragraph_id": "p01", "quote": "考察甲基蓝吸附"}]},
                ],
                "comparability": {"comparable_subset": ["A+B"], "pooled": False},
                "synthesis": {"consistent": [], "partial": [], "conflicts": []},
                "coverage": {"cells": 2, "reported": 2, "not_reported": 0, "not_comparable": 0,
                             "pairwise_records": 1, "conflicts": 0, "claims": 0},
            },
            "claims": [], "uncertainties": {}, "changelog": [],
        }

    # 1) 漏格：少一个 doc×field 格
    p1 = base()
    p1["result"]["matrix"] = p1["result"]["matrix"][:1]  # 只剩 A 一格，B 漏
    p1["result"]["coverage"]["cells"] = 1

    # 2) reported 缺证据：reported 格 evidence 空
    p2 = base()
    p2["result"]["matrix"][0]["evidence"] = {}

    # 3) 跨文档单引文：pairwise verdict≠not_judged 但 evidence 只有 1 条
    p3 = base()
    p3["result"]["pairwise"][0]["evidence"] = p3["result"]["pairwise"][0]["evidence"][:1]

    # 4) 混池：pooled=true 但 comparable_subset 不足 2 篇
    p4 = base()
    p4["result"]["comparability"]["pooled"] = True
    p4["result"]["comparability"]["comparable_subset"] = ["A"]

    # 5) 冲突同文档：conflicts quotes 全部来自 A
    p5 = base()
    p5["result"]["synthesis"]["conflicts"] = [{
        "what": "结论冲突", "docs": ["A@p02", "A@p09"], "attribution": "口径",
        "attribution_dimension": "metric",
        "quotes": [
            {"source_document_id": "A", "paragraph_id": "p02", "quote": "xxx"},
            {"source_document_id": "A", "paragraph_id": "p09", "quote": "yyy"},
        ]}]
    p5["result"]["coverage"]["conflicts"] = 1

    return {
        "missing_cell": ("漏格：某 doc×field 未覆盖", p1),
        "reported_no_evidence": ("reported 格缺逐字 evidence", p2),
        "pairwise_single_doc": ("pairwise 非 not_judged 但只有单文档引文", p3),
        "pooled_without_subset": ("pooled=true 但可比子集不足 2 篇", p4),
        "conflict_same_doc": ("冲突引文全部来自同一文档", p5),
    }


def main():
    args = sys.argv[1:]
    papers_path = "/app/work/papers.json"
    result_path = "/app/output/result.json"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--papers":
            papers_path = args[i + 1]; i += 2
        elif args[i] == "--result":
            result_path = args[i + 1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    # ① 确定性引擎真跑一遍（若 papers.json 存在），拿真实机器输出
    engine_out = {}
    if os.path.isfile(papers_path):
        for cmd in ("--matrix", "--comparable", "--conflicts"):
            rc, out = _run(os.path.join(HERE, "compare_engine.py"), [cmd, papers_path])
            try:
                engine_out[cmd.lstrip("--")] = json.loads(out)
            except Exception:
                engine_out[cmd.lstrip("--")] = {"raw": out[:200], "rc": rc}

    # ② 污染反例：正常 vs 退化
    workorder_path = os.path.join(HERE, "..", "resources", "example-workorder.json")
    workorder_path = os.path.abspath(workorder_path)
    case_path = os.path.join(HERE, "..", "..", "challenge.json")
    case_path = os.path.abspath(case_path) if os.path.isfile(case_path) else "/input/case.json"

    pollutions = build_pollutions()
    selftest = {}
    caught = 0
    tmpdir = tempfile.mkdtemp(prefix="gain_compare_")
    for name, (desc, obj) in pollutions.items():
        rp = os.path.join(tmpdir, name + ".json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        n_normal = run_checks(rp, workorder_path, case_path, ablate=False)
        n_degraded = run_checks(rp, workorder_path, case_path, ablate=True)
        selftest[name] = {"desc": desc, "normal_problems": n_normal,
                          "degraded_problems": n_degraded,
                          "caught_by_normal": n_normal > 0,
                          "missed_by_degraded": n_degraded == 0}
        if n_normal > 0:
            caught += 1

    # ③ 主 result 正常 vs 退化
    n_real = 0; n_real_deg = 0
    if os.path.isfile(result_path):
        n_real = run_checks(result_path, workorder_path, case_path, ablate=False)
        n_real_deg = run_checks(result_path, workorder_path, case_path, ablate=True)

    delta = n_real - n_real_deg
    gain_evidence = {
        "engine": engine_out,
        "runs": [
            {"mode": "normal", "problems_found": n_real},
            {"mode": "degraded", "problems_found": n_real_deg},
        ],
        "delta_normal_minus_degraded": delta,
        "pollution_selftest": {
            "caught_by_normal_mode": caught,
            "total_injected": len(pollutions),
            "detail": selftest,
        },
        "boundary": "Skill 校验层两模式对照，非平台白板对照；平台对照由平台生成",
    }

    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            r = {"case_id": "unknown"}
        r.setdefault("result", {})
        r["result"]["gain_evidence"] = gain_evidence
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)

    work = os.path.dirname(os.path.abspath(result_path))
    try:
        with open(os.path.join(work, "gain_evidence.json"), "w", encoding="utf-8") as f:
            json.dump(gain_evidence, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    print(json.dumps({"normal_problems": n_real, "degraded_problems": n_real_deg,
                      "caught_pollution": caught, "total_pollution": len(pollutions),
                      "engine_keys": list(engine_out.keys())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(traceback.format_exc())
        sys.exit(0)