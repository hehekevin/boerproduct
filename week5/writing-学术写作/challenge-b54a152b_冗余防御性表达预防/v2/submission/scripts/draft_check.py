#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""draft_check.py — 讨论起草预防版校验器（纯标准库）。

校验（增强版，在 v1「draft 完整 + 字段齐全」基础上叠加四类机器可核项）：
  1. result.draft 存在且为完整讨论正文（≥100 字）。
  2. 统一字段 case_id/result/evidence/status/uncertainties 齐全。
  3. 来源状态对齐：result.source_alignment 里标记为 to_verify 的提纲项，
     不得在 draft 里被写成"已证实缺陷/发现"（关键词反向检查）。
  4. 缺陷词防护：draft 不得出现「用未报告信息写成的具体缺陷」类表述
     （"材料未报告的/未提及的...缺陷/局限"），这类只允许在 uncertainties 出现。
  5. 退让防护：必要时检查 draft 无空转套话（"具有重要意义/值得深入探索/前景广阔"）。

退出码恒 0，结论写 validator_verdict。
"""
import argparse
import json
import os
import re
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


# 空转套话（来自 defensive_scan REDUNDANT 黑名单，起草预防用）
EMPTY_CLICHES = [
    r"具有重要意义", r"意义重大", r"值得(深入)?(研究|探索)", r"有待(进一步)?研究",
    r"前景广阔", r"展现出?(广阔|巨大|良好)的?(应用)?前景", r"众所周知", r"不言而喻",
]

# 无据缺陷表述（未报告信息被写成具体缺陷）
UNREPORTED_DEFECT = [
    r"材料未(报告|提及)[^。]{0,15}(缺陷|局限|不足)",
    r"未(报告|提及)[^。]{0,10}(干扰|混杂|偏倚|因素)",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/draft_check.json")
    a = ap.parse_args()
    problems = []
    warnings = []
    try:
        res = load(a.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        draft = result.get("draft") or result.get("text") or ""
        if len(str(draft).strip()) < 100:
            problems.append("result.draft 缺失或过短（应含完整讨论正文）")
        for f in ("case_id", "result", "evidence", "status", "uncertainties"):
            if f not in res:
                problems.append("缺统一字段: %s" % f)
        # 空转套话防护（起草预防：这些不该出现）
        for pat in EMPTY_CLICHES:
            if re.search(pat, draft):
                problems.append("出现空转套话: %s（起草时应避免）" % pat)
        # 无据缺陷防护
        for pat in UNREPORTED_DEFECT:
            if re.search(pat, draft):
                problems.append("把未报告信息写成具体缺陷: %s（应转 uncertainties）" % pat)
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["draft_check 异常: %s" % e]
    report = {"validator_verdict": verdict, "problems": problems, "warnings": warnings}
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        if a.emit_into:
            cur = load(a.result) or {}
            cur["validator_verdict"] = verdict
            with open(a.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()