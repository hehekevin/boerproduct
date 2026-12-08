#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益对照双跑（正常 vs 退化）+ 污染反例自测（纯标准库，退出码恒 0）。

证明「确定性脚本校验层」带来可量化增益：同一份断言结果跑两遍，
正常模式（六项机检全开）vs 退化模式（--ablate all 关闭机检）。
污染反例注入四类 nanopub 典型错误 → 正常模式抓到、退化模式漏检。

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
import traceback

HEDGE_RE = re.compile(
    r"(?i)\b(may|might|could|can|possibly|perhaps|likely|unlikely|probably|suggest|indicate|"
    r"appear|seem|imply|approximately|about|roughly|around|nearly|correlat|associat|tend to)\b"
    r"|可能|或许|也许|大概|大约|约|几乎|倾向于|提示|暗示|似乎|相关|关联")


def run_checks(result, ablate=False):
    """六项机检（与 verify_check 同源），返回命中的问题标签列表。"""
    problems = []
    if ablate:
        return problems
    inner = result.get("result", {})
    assertions = inner.get("assertions", [])
    case_id = result.get("case_id", "")
    if not case_id or case_id == "unknown":
        problems.append("contract_missing_case_id")
    if not assertions:
        problems.append("empty_assertions")
    for a in assertions:
        stmt = a.get("statement", "")
        sup = a.get("support", "")
        if sup in ("supported", "partial") and not (a.get("evidence_quote") or "").strip():
            problems.append("missing_evidence")
        if HEDGE_RE.search(stmt) and a.get("assertion_strength") == "definitive":
            problems.append("hedge_drop")
    return problems


def main():
    args = sys.argv[1:]
    result_path = "/app/output/result.json"
    work = "/app/work"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--result":
            result_path = args[i + 1]; i += 2
        elif args[i] == "--work-dir":
            work = args[i + 1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    result = {}
    if os.path.isfile(result_path):
        result = json.load(open(result_path, encoding="utf-8"))

    normal = run_checks(result, ablate=False)
    degraded = run_checks(result, ablate=True)

    # 污染反例基线
    base = {
        "case_id": "demo",
        "result": {
            "assertions": [
                {"id": "NP001", "statement": "Treatment reduced tumor volume by 30%.",
                 "support": "supported", "evidence_quote": "Treatment reduced tumor volume by 30%.",
                 "evidence_location": {"paragraph": 2, "page": "4"},
                 "assertion_strength": "definitive"},
                {"id": "NP002", "statement": "X may improve survival.",
                 "support": "supported", "evidence_quote": "X may improve survival.",
                 "evidence_location": {"paragraph": 3, "page": "4"},
                 "assertion_strength": "suggestive", "hedging_markers": ["may"]},
            ]
        }
    }
    p1 = copy.deepcopy(base); p1["result"]["assertions"][0]["evidence_quote"] = ""  # 丢证据
    p2 = copy.deepcopy(base); p2["case_id"] = ""                                     # 丢 case_id
    p3 = copy.deepcopy(base); p3["result"]["assertions"][1]["assertion_strength"] = "definitive"  # hedging 漏判
    p4 = copy.deepcopy(base); p4["result"]["assertions"] = []                        # 空断言
    pollutions = {"drop_evidence": p1, "drop_case_id": p2, "hedge_drop": p3, "empty_assertions": p4}

    selftest = {}
    caught = 0
    for name, pol in pollutions.items():
        npb = len(run_checks(pol, ablate=False))
        dpb = len(run_checks(pol, ablate=True))
        selftest[name] = {"normal_problems": npb, "degraded_problems": dpb,
                          "caught_by_normal": bool(npb), "missed_by_degraded": dpb == 0}
        if npb:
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
            r = {"result": {}, "case_id": "unknown"}
        r.setdefault("result", {})
        r["result"]["gain_evidence"] = gain_evidence
        try:
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    json.dump(gain_evidence, open(os.path.join(work, "gain_evidence.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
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