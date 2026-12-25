#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report.py — Step 3：只从 /app/work/cleaned.json 重算，生成字段级质量报告、
可核验 claims、uncertainties 与 result.report 叙述；不手填任何数字。

键归属：result.quality_report、result.report、claims（顶层）、uncertainties（顶层）、artifacts。
产出：/app/output/quality_report.json、/app/output/quality_report.md。
用法：
  python3 report.py --intake /app/work/intake.json --rules /app/work/rules.json \
      --cleaned /app/work/cleaned.json --out-dir /app/output --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import os
import sys
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

MISS_KEYS = ("blank", "coded_missing", "not_detected", "below_detection")


def dval(s):
    try:
        return Decimal(str(s))
    except (InvalidOperation, ValueError):
        return None


def summarize_table(ct, intake_tbl, rule_tbl):
    cols = ct.get("columns") or []
    rows = ct.get("rows") or []
    rows_in = int((intake_tbl or {}).get("n_rows") or 0)
    crules = (rule_tbl or {}).get("columns") or {}
    fields = []
    for col in cols:
        rule = crules.get(col) or {}
        f = {"field": col, "type": rule.get("type"), "target_unit": rule.get("target_unit"),
             "unit_basis": rule.get("unit_basis"),
             "bounds": rule.get("bounds"),
             "n_cells": len(rows), "n_present": 0, "n_missing_total": 0,
             "missing": {k: 0 for k in MISS_KEYS},
             "n_zero_values": 0, "n_out_of_range": 0, "n_not_checked": 0, "n_unit_unresolved": 0,
             "n_converted": 0, "n_changed": 0,
             "observed_min": None, "observed_max": None}
        for row in rows:
            c = (row.get("cells") or {}).get(col) or {}
            mc = c.get("missing_class")
            if mc in f["missing"]:
                f["missing"][mc] += 1
                f["n_missing_total"] += 1
            else:
                f["n_present"] += 1
            if "zero_value" in (c.get("flags") or []):
                f["n_zero_values"] += 1
            q = c.get("qc") or "not_checked"
            if q == "out_of_range":
                f["n_out_of_range"] += 1
            elif q == "not_checked":
                f["n_not_checked"] += 1
            elif q == "unit_unresolved":
                f["n_unit_unresolved"] += 1
            if c.get("changed"):
                f["n_changed"] += 1
                chs = c.get("changes") or []
                if chs and chs[0].get("kind") == "unit_convert":
                    f["n_converted"] += 1
            # 观测极值（只做数据核对，不做总体推断）
            vals = []
            if c.get("kind") in ("number", "stat_pair") and c.get("value") is not None:
                dv = dval(c.get("value"))
                if dv is not None:
                    vals.append(dv)
            elif c.get("kind") == "range" and c.get("range"):
                for x in c["range"]:
                    dv = dval(x)
                    if dv is not None:
                        vals.append(dv)
            for dv in vals:
                if f["observed_min"] is None or dv < Decimal(str(f["observed_min"])):
                    f["observed_min"] = str(dv)
                if f["observed_max"] is None or dv > Decimal(str(f["observed_max"])):
                    f["observed_max"] = str(dv)
        fields.append(f)
    dups = []
    conflicts = []
    qc_list = []
    date_unparsed = 0
    unit_unknown = 0
    non_numeric = 0
    dup_rows = 0
    for row in rows:
        if row.get("duplicate_of"):
            dup_rows += 1
        for fl in (row.get("flags") or []):
            if fl == "key_conflict":
                conflicts.append(row["row_id"])
        for col in cols:
            c = (row.get("cells") or {}).get(col) or {}
            if c.get("qc") == "out_of_range":
                qc_list.append({"row_id": row["row_id"], "field": col,
                                "value": c.get("value") if c.get("value") is not None else c.get("text"),
                                "unit": c.get("unit"), "bounds": (crules.get(col) or {}).get("bounds"),
                                "raw": c.get("raw")})
            fls = c.get("flags") or []
            if "date_unparsed" in fls:
                date_unparsed += 1
            if "unit_unknown" in fls or "unit_mismatch" in fls:
                unit_unknown += 1
            if "non_numeric_in_numeric_column" in fls:
                non_numeric += 1
    cells_total = len(rows) * len(cols)
    cells_changed = sum(f["n_changed"] for f in fields)
    changes_by_kind = {}
    missing_tot = {k: sum(f["missing"][k] for f in fields) for k in MISS_KEYS}
    for row in rows:
        for col in cols:
            c = (row.get("cells") or {}).get(col) or {}
            if c.get("changed") and c.get("changes"):
                k = c["changes"][0].get("kind")
                changes_by_kind[k] = changes_by_kind.get(k, 0) + 1
    return {
        "table_id": ct.get("table_id"),
        "source_path": (ct.get("source") or {}).get("path"),
        "sheet": (ct.get("source") or {}).get("sheet"),
        "rows_in": rows_in, "rows_out": len(rows), "rows_deleted": 0,
        "n_cols": len(cols), "cells_total": cells_total, "cells_changed": cells_changed,
        "changes_by_kind": changes_by_kind,
        "missing": missing_tot,
        "true_zero_cells": sum(f["n_zero_values"] for f in fields),
        "out_of_range_total": sum(f["n_out_of_range"] for f in fields),
        "not_checked_total": sum(f["n_not_checked"] for f in fields),
        "unit_unresolved_total": sum(f["n_unit_unresolved"] for f in fields),
        "duplicate_rows": dup_rows,
        "duplicate_groups": len(set(r.get("duplicate_of") for r in rows if r.get("duplicate_of"))),
        "key_conflict_rows": len(set(conflicts)),
        "key_conflicts": sorted(set(conflicts)),
        "key_columns": ct.get("key_columns") or [],
        "key_source": ct.get("key_source"),
        "fields": fields,
        "qc_violations": qc_list,
        "date_unparsed": date_unparsed, "unit_unknown": unit_unknown,
        "non_numeric_in_numeric_column": non_numeric,
    }


def build_md(rep):
    lines = []
    lines.append("# 数据质量报告（由 cleaned.json 重算生成，示意/运行期产物）\n")
    lines.append("本报告所有数字均由清洗后数据（/app/work/cleaned.json）与变更台账直接重算，未手工填写；"
                 "清洗过程不做任何缺失填补、不做总体统计推断、不删除任何数据行。\n")
    for t in rep["tables"]:
        lines.append("## 表 %s（来源 %s%s）" % (t["table_id"], t.get("source_path"),
                                               (" / sheet " + str(t["sheet"])) if t.get("sheet") else ""))
        lines.append("- 行数：输入 %d 行，输出 %d 行，删除 %d 行（行守恒：%s）" % (
            t["rows_in"], t["rows_out"], t["rows_deleted"], "是" if t["rows_in"] == t["rows_out"] else "否"))
        lines.append("- 单元格：%d 个，修正 %d 个（%s）" % (
            t["cells_total"], t["cells_changed"],
            "、".join("%s %d" % (k, v) for k, v in sorted(t["changes_by_kind"].items())) or "无"))
        m = t["missing"]
        lines.append("- 缺失与删失：空白 %d，编码哨兵(-999 等) %d，未检出(ND) %d，低于检出限(<x) %d；真值 0 共 %d 格（0 不计为缺失）" % (
            m["blank"], m["coded_missing"], m["not_detected"], m["below_detection"], t["true_zero_cells"]))
        lines.append("- 越界（QC 超范围，保留原值未修改）：%d 条；未做 QC（无界声明）：%d 格；单位未解决：%d 格" % (
            t["out_of_range_total"], t["not_checked_total"], t["unit_unresolved_total"]))
        lines.append("- 重复记录：完全重复行 %d 行（已标 duplicate_of，未删除）；主键冲突 %d 行（已标 key_conflict，待人工确认）；判重键=%s（%s）" % (
            t["duplicate_rows"], t["key_conflict_rows"], "、".join(t["key_columns"]) or "-", t.get("key_source")))
        if t["qc_violations"]:
            ex = "；".join("%s/%s=%s（界 %s %s）" % (v["row_id"], v["field"], v["value"],
                                                   (v["bounds"] or {}).get("min"), (v["bounds"] or {}).get("max"))
                          for v in t["qc_violations"][:6])
            lines.append("- 越界样例：%s%s" % (ex, " 等" if len(t["qc_violations"]) > 6 else ""))
        for f in t["fields"]:
            bits = []
            if f["n_missing_total"]:
                bits.append("缺失 %d（空白 %d/编码 %d/未检出 %d/低于检出限 %d）" % (
                    f["n_missing_total"], f["missing"]["blank"], f["missing"]["coded_missing"],
                    f["missing"]["not_detected"], f["missing"]["below_detection"]))
            if f["n_converted"]:
                bits.append("单位换算 %d" % f["n_converted"])
            if f["n_out_of_range"]:
                bits.append("越界 %d" % f["n_out_of_range"])
            if f["n_zero_values"]:
                bits.append("真值 0 %d" % f["n_zero_values"])
            if f["n_changed"] and not f["n_converted"]:
                bits.append("格式修正 %d" % (f["n_changed"] - f["n_converted"]))
            bits.append("单位 %s" % (f["target_unit"] or "未声明"))
            lines.append("  - `%s`（%s）：%s；观测范围 %s ~ %s" % (
                f["field"], f["type"], "，".join(bits), f["observed_min"], f["observed_max"]))
        lines.append("")
    tot = rep["totals"]
    lines.append("## 总体\n")
    lines.append("- 表数 %d，输入行 %d，输出行 %d，删除 0；修正单元格 %d" % (
        len(rep["tables"]), tot["rows_in"], tot["rows_out"], tot["cells_changed"]))
    lines.append("- 缺失/删失合计：空白 %d、编码哨兵 %d、未检出 %d、低于检出限 %d；越界 %d 条；重复行 %d；主键冲突 %d 行" % (
        tot["missing"]["blank"], tot["missing"]["coded_missing"], tot["missing"]["not_detected"],
        tot["missing"]["below_detection"], tot["out_of_range"], tot["duplicate_rows"], tot["key_conflict_rows"]))
    lines.append("- 填补：未执行（imputation.performed=false）；原始快照见 raw_snapshot.json；逐格变更见 change_ledger.jsonl。")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intake", default="/app/work/intake.json")
    ap.add_argument("--rules", default="/app/work/rules.json")
    ap.add_argument("--cleaned", default="/app/work/cleaned.json")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default="/app/output/result.json")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    intake = C.read_json(a.intake, None) or {}
    rules = C.read_json(a.rules, None) or {}
    cleaned = C.read_json(a.cleaned, None) or {}
    if not cleaned.get("tables") and os.path.exists(a.cleaned):
        cleaned = C.read_json(a.cleaned, None) or {}

    itab = {t["table_id"]: t for t in intake.get("tables", [])}
    rtab = rules.get("tables") or {}
    tables = []
    for ct in cleaned.get("tables", []):
        tables.append(summarize_table(ct, itab.get(ct.get("table_id")), rtab.get(ct.get("table_id"))))
    totals = {
        "rows_in": sum(t["rows_in"] for t in tables), "rows_out": sum(t["rows_out"] for t in tables),
        "rows_deleted": 0, "cells_changed": sum(t["cells_changed"] for t in tables),
        "missing": {k: sum(t["missing"][k] for t in tables) for k in MISS_KEYS},
        "out_of_range": sum(t["out_of_range_total"] for t in tables),
        "duplicate_rows": sum(t["duplicate_rows"] for t in tables),
        "key_conflict_rows": sum(t["key_conflict_rows"] for t in tables),
        "unit_converted": sum((t["changes_by_kind"] or {}).get("unit_convert", 0) for t in tables),
    }
    rep = {
        "generated_at": C.now_iso(), "case_id": intake.get("case_id"),
        "source_of_numbers": "recomputed from /app/work/cleaned.json (not hand-written)",
        "tables": tables, "totals": totals,
        "imputation": {"performed": False, "policy": "不填补缺失/无效源值；不做总体统计推断"},
        "qc_policy": "越界值保留原值只标 out_of_range，绝不截断/删除/替换",
        "duplicate_policy": "只标记不删行；主键冲突不自动合并",
    }
    C.write_json(os.path.join(a.out_dir, "quality_report.json"), rep)
    md = build_md(rep)
    C.write_text(os.path.join(a.out_dir, "quality_report.md"), md)

    # ---- claims（每条带 locator 与数值出处）
    claims = []
    ci = 0

    def add_claim(text, locator, evidence):
        nonlocal ci
        ci += 1
        claims.append({"claim_id": "CL-%02d" % ci, "text": text, "locator": locator,
                       "evidence": evidence, "status": "computed_from_cleaned"})

    for ti, t in enumerate(tables):
        base = "quality_report.json:tables[%d]" % ti
        add_claim("表 %s 输入 %d 行、输出 %d 行，未删除任何数据行（行守恒）。" % (t["table_id"], t["rows_in"], t["rows_out"]),
                  base + ".rows_in/rows_out", {"rows_in": t["rows_in"], "rows_out": t["rows_out"], "rows_deleted": 0})
        add_claim("表 %s 共修正 %d 个单元格，其中单位换算 %d、缺失/删失标记归一 %d、数值格式 %d、日期 %d。" % (
            t["table_id"], t["cells_changed"],
            (t["changes_by_kind"] or {}).get("unit_convert", 0),
            (t["changes_by_kind"] or {}).get("missing_marker", 0),
            (t["changes_by_kind"] or {}).get("number_format", 0),
            (t["changes_by_kind"] or {}).get("date_normalized", 0)),
            base + ".changes_by_kind", dict(t["changes_by_kind"] or {}))
        add_claim("表 %s 缺失/删失：空白 %d、编码哨兵 %d、未检出 %d、低于检出限 %d；未做任何填补。" % (
            t["table_id"], t["missing"]["blank"], t["missing"]["coded_missing"],
            t["missing"]["not_detected"], t["missing"]["below_detection"]),
            base + ".missing", dict(t["missing"]))
        add_claim("表 %s QC 越界 %d 条（保留原值）；完全重复行 %d 行（标 duplicate_of 未删）；主键冲突 %d 行。" % (
            t["table_id"], t["out_of_range_total"], t["duplicate_rows"], t["key_conflict_rows"]),
            base + ".out_of_range_total/duplicate_rows/key_conflict_rows",
            {"out_of_range": t["out_of_range_total"], "duplicate_rows": t["duplicate_rows"],
             "key_conflict_rows": t["key_conflict_rows"]})

    # ---- uncertainties（缺口/需人工确认项）
    unc = []

    def add_unc(topic, detail, action, where):
        unc.append({"id": "U-%02d" % (len(unc) + 1), "topic": topic, "detail": detail,
                    "action": action, "where": where})

    for g in rules.get("gaps", []):
        add_unc("规则缺口：%s" % g.get("kind"),
                "%s（表 %s，列 %s）" % (g.get("detail"), g.get("table_id", "-"), g.get("column", "-")),
                "人工确认该列的%s后，在 extra_rules.json 补规则并重跑 rules/clean/report/verify" %
                ("单位" if "unit" in str(g.get("kind")) else "QC 界/字典条目"),
                str(g.get("source")))
    for t in tables:
        if t["qc_violations"]:
            sample = "；".join("%s/%s=%s（界 %s~%s %s）" % (v["row_id"], v["field"], v["value"],
                                                           (v["bounds"] or {}).get("min"), (v["bounds"] or {}).get("max"),
                                                           v["unit"] or "") for v in t["qc_violations"][:30])
            add_unc("QC 越界值（共 %d 条，保留原值）" % t["out_of_range_total"],
                    sample + ("…" if len(t["qc_violations"]) > 30 else ""),
                    "人工确认真值高值还是录入错误；本 Skill 只标记不改值", "cleaned_%s.csv / change_ledger.jsonl" % t["table_id"])
        if t["key_conflict_rows"]:
            add_unc("主键冲突（%d 行，未自动合并）" % t["key_conflict_rows"],
                    "涉及行：%s" % "、".join(t["key_conflicts"][:40]),
                    "人工核对同主键不同取值的记录，决定保留/合并/归档", "cleaned_%s.csv:__flags__" % t["table_id"])
        if t["duplicate_rows"]:
            add_unc("完全重复行（%d 行，已标记 duplicate_of 未删除）" % t["duplicate_rows"],
                    "重复行已在 cleaned_%s.csv 的 __flags__ 标 duplicate_of" % t["table_id"],
                    "人工确认是否归档重复行（本 Skill 不删行）", "cleaned_%s.csv:__flags__" % t["table_id"])
        if t["date_unparsed"]:
            add_unc("日期无法无歧义解析（%d 格）" % t["date_unparsed"],
                    "非 YYYY-M-D / YYYY/M/D / YYYY.M.D / YYYY年M月D日 形态的日期保持原文未转换",
                    "人工确认日期口径与顺序（DD/MM 或 MM/DD）后补规则", "cleaned_%s.csv" % t["table_id"])
        if t["unit_unknown"]:
            add_unc("单元格单位无法识别或量纲冲突（%d 格）" % t["unit_unknown"],
                    "保持原文未换算，qc=unit_unresolved", "人工确认单位后补入核算表或 extra_rules", "cleaned_%s.csv" % t["table_id"])
        if t["non_numeric_in_numeric_column"]:
            add_unc("数值列出现非数值文本（%d 格）" % t["non_numeric_in_numeric_column"],
                    "按原文保留并标 non_numeric_in_numeric_column", "人工确认是否录入错误或应归为文本列", "cleaned_%s.csv" % t["table_id"])
    if not tables:
        add_unc("未解析出数据表", "intake 未在输入中找到分隔文本/XLSX/内联 JSON 表；详见 result.inputs.files 与 parse_notes",
                "人工确认输入数据形态后重跑或使用 --extra-table", "/app/work/intake.json")
    if totals["out_of_range"] == 0 and all(t["not_checked_total"] > 0 and not t["out_of_range_total"] for t in tables) and tables:
        pass

    res = C.load_result(a.result)
    res.setdefault("result", {})
    res["result"]["quality_report"] = rep
    res["result"]["report"] = md
    keep = [u for u in (res.get("uncertainties") or []) if isinstance(u, dict) and str(u.get("id", "")).startswith("U-intake")]
    res["uncertainties"] = keep + unc
    res["claims"] = claims
    arts = set(list(res.get("artifacts") or []) + [os.path.join(a.out_dir, "quality_report.json"),
                                                   os.path.join(a.out_dir, "quality_report.md")])
    res["artifacts"] = sorted(arts)
    C.add_changelog(res, "report", "quality report rebuilt from cleaned.json; tables=%d, claims=%d, uncertainties=%d" % (
        len(tables), len(claims), len(unc)))
    C.write_json(a.result, res)
    C.print_json({"stage": "report", "tables": len(tables), "totals": totals,
                  "claims": len(claims), "uncertainties": len(unc),
                  "report_md_chars": len(md)})


if __name__ == "__main__":
    C.run_safe(main)
