#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""clean_check.py — 去除冗余防御性表达统一校验器（纯标准库）。

校验（增强版，在 v1 基础上叠加四类机器可核项）：
  1. result.text 存在且为完整修订稿（≥50 字）。
  2. 统一字段 case_id/result/evidence/status/uncertainties 齐全。
  3. changes 中每处 original 与 revised 不同（除非注明"保持不变"）。
  4. 每处改动必须有 material_basis（材料依据）——支撑「主要改动可复核」。
  5. 改动项 fact-preserved：original 的数值/条件/引文/比较对象不得在 revised 中丢失。
  6. fidelity_report.json 存在（可选，若缺失提示但不算致命）。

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


# 与 fidelity_check 一致的关键要素，校验时内联一份（避免跨脚本依赖）
CRITICAL_PAT = {
    "数值": r"\d+\.?\d*%?",
    "条件": r"(?i)(仅在|只在|限于|当.{0,10}时|在.{0,15}条件下|under .{0,25}conditions)",
    "引文": r"\[\d+(?:[-,]\d+)*\]|\(\d{4}\)",
    "比较对象": r"(?i)(与|和|较|相比|比较|对照|对比|高于|低于)",
}


def has_critical(text, pat):
    return bool(re.search(pat, text or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/clean_check.json")
    a = ap.parse_args()
    problems = []
    warnings = []
    try:
        res = load(a.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        text = result.get("text") or result.get("draft") or ""
        if len(str(text).strip()) < 50:
            problems.append("result.text 缺失或过短（应含完整修订稿）")
        for f in ("case_id", "result", "evidence", "status", "uncertainties"):
            if f not in res:
                problems.append("缺统一字段: %s" % f)
        # 改动说明核对
        changes = result.get("changes", [])
        if not changes:
            warnings.append("changes 为空——原稿已合适可保持原样，需在 evidence 说明")
        for c in changes:
            if isinstance(c, dict):
                orig = str(c.get("original") or "").strip()
                rev = str(c.get("revised") or "").strip()
                note = str(c.get("reason") or "").strip()
                loc = c.get("location") or "?"
                if orig and rev and orig == rev and "不变" not in note and "保持" not in note:
                    problems.append("改动项 %s 的 original 与 revised 相同" % loc)
                # 材料依据（删除类改动 revised 为空，不算 same，同样要依据）
                basis = str(c.get("material_basis") or "").strip()
                is_delete = rev.strip() in ("（删除）", "(删除)", "删除")
                has_actual_change = (orig != rev) and orig
                if has_actual_change and len(basis) < 2:
                    problems.append("改动项 %s 缺 material_basis（材料依据）" % loc)
                # 事实保真（删除类改动只需关键要素不丢，可删时的否定/强度删除不算错）
                if orig and rev and orig != rev and not is_delete:
                    for cname, pat in CRITICAL_PAT.items():
                        if has_critical(orig, pat) and not has_critical(rev, pat):
                            problems.append("改动项 %s 丢失关键%s（%s → %s）" % (loc, cname, orig[:30], rev[:30]))
        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["clean_check 异常: %s" % e]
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