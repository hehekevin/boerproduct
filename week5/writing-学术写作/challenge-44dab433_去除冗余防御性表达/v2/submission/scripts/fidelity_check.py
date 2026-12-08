#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fidelity_check.py — 改写保真核对器（纯标准库）。

对照 original（改前句）与 revised（改后句），核对六类事实/证据要素是否缺失：
  数值、单位、条件限定、否定/阴性、强度词、引文、比较对象。
缺失关键要素（数值/条件/引文/比较对象）→ verdict=fail；否定/强度有差异 → review。

支撑评分维度 R3「事实与证据力度」(20 分)：机器判定改写不破坏事实。

用法：
  python3 fidelity_check.py --result /app/output/result.json --out /app/work/fidelity_report.json
脚本读取 result.json 的 result.changes[]（每项含 original/revised），逐项比对。

退出码恒 0；结论写 JSON 报告。
"""
import argparse
import collections
import json
import os
import re
import sys

FIDELITY_PATTERNS = {
    "numbers": r"\d+\.?\d*%?",
    "units": r"(?i)(%|％|倍|μm|um|nm|mm|cm|m\b|kg|g\b|mg|μg|ml|l\b|s\b|min|h\b|小时|天|年|℃|月|岁)",
    "conditions": r"(?i)(仅在|只在|限于|当.{0,10}时|在.{0,15}条件下|under .{0,25}conditions|only when|except)",
    "negation": r"(?i)(不|未|无|没有|非|no\b|not |never|cannot|neither|nor)",
    "strength": r"(?i)(显著|明显|大幅|轻微|略|稍|slightly|significantly|substantially|marginally)",
    "citations": r"\[\d+(?:[-,]\d+)*\]|\(\d{4}\)",
    "comparison": r"(?i)(与|和|较|相比|比较|对照|对比|高于|低于|优于|劣于|vs\.?)",
}


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def extract_counts(text):
    out = {}
    for key, pat in FIDELITY_PATTERNS.items():
        out[key] = collections.Counter(re.findall(pat, text or ""))
    return out


def compare_one(original, revised):
    a, b = extract_counts(original), extract_counts(revised)
    missing, added = {}, {}
    for key in FIDELITY_PATTERNS:
        m = {k: a[key][k] - b[key].get(k, 0) for k in a[key] if a[key][k] > b[key].get(k, 0)}
        ad = {k: b[key][k] - a[key].get(k, 0) for k in b[key] if b[key][k] > a[key].get(k, 0)}
        if m:
            missing[key] = m
        if ad:
            added[key] = ad
    return missing, added


CRITICAL = ("numbers", "conditions", "citations", "comparison")
SOFT = ("negation", "strength")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="/app/work/fidelity_report.json")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    report = {"verdict": "pass", "checks": [], "notes": [], "n_changes": 0}
    try:
        res = load(args.result) or {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        changes = result.get("changes", [])
        report["n_changes"] = len(changes)
        if not changes:
            report["verdict"] = "pass"
            report["notes"].append("无 changes 记录，跳过保真比对（原稿保持不变属合法）")
        for c in changes:
            if not isinstance(c, dict):
                continue
            orig = str(c.get("original") or "")
            rev = str(c.get("revised") or "")
            loc = c.get("location") or "?"
            if not orig:
                continue
            # 删除类改动（revised 为空或"（删除）"）：删多余退让是本任务目标，
            # 否定词/强度减少属预期，只做关键要素告警（若误删了数据/条件/引文/比较对象）。
            if not rev or rev.strip() in ("（删除）", "(删除)", "删除"):
                missing, _ = compare_one(orig, "")
                crit = {k: missing[k] for k in CRITICAL if k in missing}
                if crit:
                    report["checks"].append({
                        "location": loc, "missing": missing, "verdict": "fail",
                        "reason": "删除整句但丢失关键要素: %s" % "、".join(sorted(crit))})
                else:
                    report["checks"].append({"location": loc, "missing": {},
                                             "verdict": "pass",
                                             "note": "删除多余表达，否定/强度减少属预期"})
                continue
            missing, added = compare_one(orig, rev)
            check = {"location": loc, "missing": missing, "added": added,
                     "verdict": "pass"}
            crit = {k: missing[k] for k in CRITICAL if k in missing}
            soft = {k: missing[k] for k in SOFT if k in missing}
            if crit:
                check["verdict"] = "fail"
                check["reason"] = "关键事实要素缺失: %s" % "、".join(sorted(crit))
            elif soft:
                check["verdict"] = "review"
                check["reason"] = "语气/否定/强度词有差异，需确认未改变论断力度"
            report["checks"].append(check)

        fails = [c for c in report["checks"] if c.get("verdict") == "fail"]
        reviews = [c for c in report["checks"] if c.get("verdict") == "review"]
        if fails:
            report["verdict"] = "fail"
        elif reviews:
            report["verdict"] = "review"
        else:
            report["verdict"] = "pass"
    except Exception as e:
        report["verdict"] = "fail"
        report["notes"].append("fidelity_check 异常: %s" % e)

    try:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"verdict": report["verdict"], "n_changes": report["n_changes"]},
                     ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()