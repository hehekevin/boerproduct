#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — Step 4：11 项机械自检（独立重算，不信任上游写下的数字），写 /app/output/verify.json，
按 verdict 自动定稿 status（PASS→complete，FAIL→partial，原 failed 保持）。退出码恒 0。

键归属：result.verification、status、changelog。
用法：
  python3 verify.py --intake /app/work/intake.json --rules /app/work/rules.json \
      --cleaned /app/work/cleaned.json --out-dir /app/output --result /app/output/result.json \
      [--no-status]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal, InvalidOperation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

MISS_KEYS = ("blank", "coded_missing", "not_detected", "below_detection")
ALLOWED_MISS = set(MISS_KEYS) | {None}


def dec(s):
    try:
        return Decimal(str(s))
    except (InvalidOperation, ValueError):
        return None


def recompute(cleaned, intake, rules):
    """独立重算质量口径数字（与 report.py 同定义、独立实现）。"""
    itab = {t["table_id"]: t for t in (intake.get("tables") or [])}
    out = {"tables": {}, "totals": None}
    tot = {"rows_in": 0, "rows_out": 0, "rows_deleted": 0, "cells_changed": 0,
           "missing": {k: 0 for k in MISS_KEYS}, "out_of_range": 0, "duplicate_rows": 0,
           "key_conflict_rows": 0, "unit_converted": 0}
    for ct in cleaned.get("tables") or []:
        tid = ct.get("table_id")
        cols = ct.get("columns") or []
        rows = ct.get("rows") or []
        it = itab.get(tid) or {}
        rows_in = int(it.get("n_rows") or 0)
        t = {"rows_in": rows_in, "rows_out": len(rows), "rows_deleted": 0, "cells_changed": 0,
             "missing": {k: 0 for k in MISS_KEYS}, "out_of_range": 0, "duplicate_rows": 0,
             "key_conflict_rows": 0, "unit_converted": 0, "fields": {}}
        for col in cols:
            f = {k: 0 for k in MISS_KEYS}
            f.update({"n_changed": 0, "n_converted": 0, "n_out_of_range": 0, "n_not_checked": 0,
                      "n_unit_unresolved": 0, "n_cells": len(rows), "n_present": 0})
            t["fields"][col] = f
        for row in rows:
            if row.get("duplicate_of"):
                t["duplicate_rows"] += 1
            if "key_conflict" in (row.get("flags") or []):
                t["key_conflict_rows"] += 1
            for col in cols:
                c = (row.get("cells") or {}).get(col) or {}
                f = t["fields"][col]
                mc = c.get("missing_class")
                if mc in f:
                    f[mc] += 1
                    t["missing"][mc] += 1
                else:
                    f["n_present"] += 1
                if c.get("changed"):
                    f["n_changed"] += 1
                    t["cells_changed"] += 1
                    chs = c.get("changes") or []
                    if chs and chs[0].get("kind") == "unit_convert":
                        f["n_converted"] += 1
                        t["unit_converted"] += 1
                q = c.get("qc") or "not_checked"
                if q == "out_of_range":
                    f["n_out_of_range"] += 1
                    t["out_of_range"] += 1
                elif q == "not_checked":
                    f["n_not_checked"] += 1
                elif q == "unit_unresolved":
                    f["n_unit_unresolved"] += 1
        out["tables"][tid] = t
        for k in ("rows_in", "rows_out", "rows_deleted", "cells_changed", "out_of_range",
                  "duplicate_rows", "key_conflict_rows", "unit_converted"):
            tot[k] += t[k]
        for k in MISS_KEYS:
            tot["missing"][k] += t["missing"][k]
    out["totals"] = tot
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intake", default="/app/work/intake.json")
    ap.add_argument("--rules", default="/app/work/rules.json")
    ap.add_argument("--cleaned", default="/app/work/cleaned.json")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--no-status", action="store_true")
    a = ap.parse_args()

    intake = C.read_json(a.intake, None) or {}
    rules = C.read_json(a.rules, None) or {}
    cleaned = C.read_json(a.cleaned, None) or {}
    res = C.load_result(a.result)
    if not res:
        res = {"case_id": intake.get("case_id"), "status": "failed", "result": {}, "claims": [],
               "uncertainties": [], "changelog": []}
    res.setdefault("result", {})
    qr = res["result"].get("quality_report") or C.read_json(os.path.join(a.out_dir, "quality_report.json"), {}) or {}
    clean_res = res["result"].get("cleaning") or {}
    checks = []

    def add(cid, passed, detail, count=None):
        item = {"id": cid, "passed": bool(passed), "detail": detail}
        if count is not None:
            item["count"] = count
        checks.append(item)

    # V01 契约字段
    fields = res.get("output_contract_fields") or intake.get("contract_fields") or []
    need = ["case_id"] + [f for f in fields if f != "case_id"]
    missing_fields = [f for f in need if f not in res]
    null_fields = [f for f in need if f in res and res.get(f) is None]
    add("V01_contract_fields", len(missing_fields) == 0,
        "缺失字段: %s；值为 null 的契约字段: %s" % (missing_fields or "无", null_fields or "无"))

    # V02 状态在全部检查后定稿（见文末 insert）
    rc = recompute(cleaned, intake, rules)

    # V03 行守恒
    bad = []
    for tid, t in rc["tables"].items():
        if t["rows_out"] != t["rows_in"]:
            bad.append("%s: in=%d out=%d" % (tid, t["rows_in"], t["rows_out"]))
    # 同时检查 cleaning 摘要声称
    for s in clean_res.get("tables") or []:
        tid = s.get("table_id")
        t = rc["tables"].get(tid)
        if t and (s.get("rows_out") != t["rows_out"] or s.get("rows_in") != t["rows_in"]):
            bad.append("%s: summary rows_out/rows_in 与 cleaned 不一致" % tid)
    n_rows = sum(t["rows_out"] for t in rc["tables"].values())
    add("V03_row_conservation", len(bad) == 0, "; ".join(bad) or "所有表 rows_out==rows_in，rows_deleted=0", n_rows)

    # V04 无填补
    bad = []
    if (clean_res.get("imputation") or {}).get("performed") is not False:
        bad.append("cleaning.imputation.performed != false")
    imp_kinds = set()
    miss_cells = 0
    for ct in cleaned.get("tables") or []:
        for row in ct.get("rows") or []:
            for col, c in (row.get("cells") or {}).items():
                mc = c.get("missing_class")
                if mc:
                    miss_cells += 1
                    if c.get("value") is not None:
                        bad.append("%s/%s/%s 缺失格带数值" % (ct.get("table_id"), row.get("row_id"), col))
                    if "zero_value" in (c.get("flags") or []):
                        bad.append("%s/%s/%s 缺失格被标为 0" % (ct.get("table_id"), row.get("row_id"), col))
                    tx = c.get("text") or ""
                    if not (tx == "" or tx == "NA" or tx == "ND" or tx.startswith("<") or tx.startswith("\u2264")):
                        bad.append("%s/%s/%s 缺失格文本异常 %r" % (ct.get("table_id"), row.get("row_id"), col, tx))
                if c.get("kind") == "imputed":
                    bad.append("%s/%s/%s kind=imputed" % (ct.get("table_id"), row.get("row_id"), col))
                for ch in (c.get("changes") or []):
                    k = str(ch.get("kind") or "")
                    if "imput" in k or "fill" in k:
                        imp_kinds.add(k)
    if imp_kinds:
        bad.append("台账出现填补类变更: %s" % sorted(imp_kinds))
    add("V04_no_imputation", len(bad) == 0, "; ".join(bad[:12]) or "无任何填补：缺失/删失格保持标记，imputation.performed=false", miss_cells)

    # V05 台账完整（1:1 对应 changed 格）
    ledger_path = os.path.join(a.out_dir, "change_ledger.jsonl")
    ledger = []
    try:
        with open(ledger_path, "r", encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln:
                    ledger.append(json.loads(ln))
    except Exception as exc:  # noqa: BLE001
        ledger = []
        bad = ["台账不可读: %s" % exc]
    else:
        bad = []
    cells_map = {}
    changed_cells = 0
    for ct in cleaned.get("tables") or []:
        tid = ct.get("table_id")
        for row in ct.get("rows") or []:
            for col, c in (row.get("cells") or {}).items():
                cells_map[(tid, row.get("row_id"), col)] = c
                if c.get("changed"):
                    changed_cells += 1
    seen_ids = set()
    covered = set()
    for rec in ledger:
        cid = rec.get("change_id")
        if cid in seen_ids:
            bad.append("change_id 重复: %s" % cid)
        seen_ids.add(cid)
        for k in ("change_id", "row_id", "field", "kind", "original", "new", "rule_id"):
            if k not in rec:
                bad.append("台账缺键 %s: %s" % (k, cid))
        key = (rec.get("table_id"), rec.get("row_id"), rec.get("field"))
        if key[0] is None:
            # 台账未写 table_id：按 row_id+field 唯一匹配
            cands = [k for k in cells_map if k[1] == rec.get("row_id") and k[2] == rec.get("field")]
            key = cands[0] if len(cands) == 1 else (None, rec.get("row_id"), rec.get("field"))
        c = cells_map.get(key)
        if c is None:
            bad.append("台账指向不存在的格: %s" % (rec.get("row_id"),))
            continue
        covered.add(key)
        if rec.get("original") != c.get("raw"):
            bad.append("%s original 不等于 raw" % rec.get("change_id"))
        if rec.get("new") != c.get("text"):
            bad.append("%s new 不等于 cleaned 文本" % rec.get("change_id"))
        chs = c.get("changes") or []
        if not chs:
            bad.append("%s 对应格没有 changes" % rec.get("change_id"))
        elif len(chs) > 1:
            bad.append("%s 对应格 changes 多于 1 条" % rec.get("change_id"))
    if changed_cells != len(ledger):
        bad.append("changed 格数 %d != 台账条数 %d" % (changed_cells, len(ledger)))
    add("V05_ledger_integrity", len(bad) == 0,
        "; ".join(bad[:12]) or "台账逐条与 changed 格 1:1，原值/新值/规则号齐全", len(ledger))

    # V06 换算复算
    bad = []
    n_trace = 0
    for rec in ledger:
        tr = rec.get("trace")
        if not tr:
            continue
        n_trace += 1
        f = dec(tr.get("factor", "1"))
        o = dec(tr.get("offset", "0"))
        origs = tr.get("orig_values") or []
        news = tr.get("new_values") or []
        if f is None or o is None or len(origs) != len(news) or not origs:
            bad.append("%s trace 结构不完整" % rec.get("change_id"))
            continue
        for ov, nv in zip(origs, news):
            ovd, nvd = dec(ov), dec(nv)
            if ovd is None or nvd is None:
                bad.append("%s trace 值非数值" % rec.get("change_id"))
                continue
            calc = ovd * f + o
            diff = abs(calc - nvd)
            tol = max(Decimal("1e-6"), abs(nvd) * Decimal("1e-6"))
            if diff > tol:
                bad.append("%s 复算不符: %s*%s+%s=%s != %s" % (rec.get("change_id"), ov, f, o, calc, nv))
        # 与 cleaned 中存的值对一对
        key = None
        for k, c in cells_map.items():
            if c.get("changes") and c["changes"][0] is not None and k[1] == rec.get("row_id") and k[2] == rec.get("field"):
                key = k
                break
        if key:
            c = cells_map[key]
            vals = []
            if c.get("value") is not None:
                vals.append(c["value"])
            if c.get("kind") == "range" and c.get("range"):
                vals.extend(c["range"])
            if c.get("kind") == "stat_pair" and c.get("sd") is not None:
                vals = [c.get("value"), c.get("sd")]
            for v in vals:
                dv = dec(v)
                if dv is not None and not any(abs(dv - dec(x)) <= max(Decimal("1e-6"), abs(dec(x)) * Decimal("1e-6"))
                                              for x in news if dec(x) is not None):
                    bad.append("%s trace new=%s 与格值 %s 不一致" % (rec.get("change_id"), news, v))
    add("V06_convert_recompute", len(bad) == 0, "; ".join(bad[:12]) or "换算 trace 全部可复算（orig*factor+offset=new）", n_trace)

    # V07 QC 一致性
    bad = []
    cell_qc = sum(t["out_of_range"] for t in rc["tables"].values())
    viol_sum = 0
    for s in clean_res.get("tables") or []:
        tid = s.get("table_id")
        t = rc["tables"].get(tid)
        exp = t["out_of_range"] if t else None
        declared = s.get("qc_violation_count")
        if exp is not None and declared is not None and exp != declared:
            bad.append("%s qc_violation_count=%s 实际=%s" % (tid, declared, exp))
        viol_sum += int(declared or 0)
        vl = s.get("qc_violations") or []
        if not s.get("qc_violations_truncated") and len(vl) != int(declared or 0):
            bad.append("%s qc_violations 列表长度 %d != count %s" % (tid, len(vl), declared))
        for v in vl[:50]:
            for k in ("row_id", "field", "bounds"):
                if k not in v:
                    bad.append("%s qc_violation 缺 %s" % (tid, k))
                    break
    if qr and (qr.get("totals") or {}).get("out_of_range") != cell_qc:
        bad.append("quality_report.totals.out_of_range=%s != 实际 %s" % ((qr.get("totals") or {}).get("out_of_range"), cell_qc))
    add("V07_qc_flag_consistency", len(bad) == 0, "; ".join(bad[:12]) or "越界格数==清单数==报告数（%d）" % cell_qc, cell_qc)

    # V08 报告数字与重算一致
    bad = []
    if not qr:
        bad.append("缺 quality_report")
    else:
        qt = qr.get("totals") or {}
        for k in ("rows_in", "rows_out", "rows_deleted", "cells_changed", "out_of_range",
                  "duplicate_rows", "key_conflict_rows", "unit_converted"):
            if qt.get(k) != rc["totals"][k]:
                bad.append("totals.%s 报告=%s 重算=%s" % (k, qt.get(k), rc["totals"][k]))
        for k in MISS_KEYS:
            if (qt.get("missing") or {}).get(k) != rc["totals"]["missing"][k]:
                bad.append("totals.missing.%s 报告=%s 重算=%s" % (k, (qt.get("missing") or {}).get(k), rc["totals"]["missing"][k]))
        rq = {t.get("table_id"): t for t in qr.get("tables") or []}
        for tid, t in rc["tables"].items():
            rt = rq.get(tid)
            if not rt:
                bad.append("报告缺表 %s" % tid)
                continue
            for k in ("rows_in", "rows_out", "cells_changed", "out_of_range_total", "duplicate_rows", "key_conflict_rows"):
                rk = {"out_of_range_total": "out_of_range"}.get(k, k)
                exp = t["out_of_range"] if k == "out_of_range_total" else t[k]
                if rt.get(k) != exp:
                    bad.append("%s.%s 报告=%s 重算=%s" % (tid, k, rt.get(k), exp))
            for col, f in t["fields"].items():
                rf = None
                for x in (rt.get("fields") or []):
                    if x.get("field") == col:
                        rf = x
                        break
                if rf is None:
                    bad.append("%s 报告缺字段 %s" % (tid, col))
                    continue
                for k in MISS_KEYS:
                    if (rf.get("missing") or {}).get(k) != f[k]:
                        bad.append("%s.%s.missing.%s 报告=%s 重算=%s" % (tid, col, k, (rf.get("missing") or {}).get(k), f[k]))
                if rf.get("n_changed") != f["n_changed"]:
                    bad.append("%s.%s.n_changed 报告=%s 重算=%s" % (tid, col, rf.get("n_changed"), f["n_changed"]))
                if rf.get("n_out_of_range") != f["n_out_of_range"]:
                    bad.append("%s.%s.n_out_of_range 报告=%s 重算=%s" % (tid, col, rf.get("n_out_of_range"), f["n_out_of_range"]))
                if rf.get("n_converted") != f["n_converted"]:
                    bad.append("%s.%s.n_converted 报告=%s 重算=%s" % (tid, col, rf.get("n_converted"), f["n_converted"]))
    add("V08_report_consistency", len(bad) == 0, "; ".join(bad[:12]) or "quality_report 全部数字==从 cleaned.json 独立重算", len(qr.get("tables") or []) if qr else 0)

    # V09 缺失分类合法 & 真值 0 不算缺失
    bad = []
    zero_cells = 0
    for ct in cleaned.get("tables") or []:
        for row in ct.get("rows") or []:
            for col, c in (row.get("cells") or {}).items():
                mc = c.get("missing_class")
                if mc not in ALLOWED_MISS:
                    bad.append("%s/%s/%s 非法缺失分类 %r" % (ct.get("table_id"), row.get("row_id"), col, mc))
                raw_s = (c.get("raw") or "").strip()
                if raw_s in ("0", "0.0", "0.00"):
                    zero_cells += 1
                    if mc is not None:
                        bad.append("%s/%s/%s 真值 0 被归为缺失" % (ct.get("table_id"), row.get("row_id"), col))
                    if str(c.get("value")) not in ("0", "0.0") and dec(c.get("value")) != 0:
                        bad.append("%s/%s/%s 真值 0 数值被改" % (ct.get("table_id"), row.get("row_id"), col))
    add("V09_missing_class_valid", len(bad) == 0, "; ".join(bad[:12]) or "缺失分类均在白名单；真值 0 保持 0（%d 格）" % zero_cells, zero_cells)

    # V10 源哈希与原始快照
    bad = []
    sources = res.get("sources") or []
    intake_files = intake.get("files") or []
    if len(sources) < len(intake_files):
        bad.append("sources 数量 %d < intake files %d" % (len(sources), len(intake_files)))
    root = intake.get("input_root") or ""
    checked = 0
    for s in sources:
        p = s.get("path") or ""
        cand = p if os.path.isabs(p) else os.path.join(root, p)
        if os.path.isfile(cand) and s.get("sha256"):
            h = C.sha256_file(cand)
            checked += 1
            if h != s.get("sha256"):
                bad.append("sha256 不符: %s" % p)
    snap = C.read_json(os.path.join(a.out_dir, "raw_snapshot.json"), None)
    if not isinstance(snap, dict):
        bad.append("缺 raw_snapshot.json")
    elif len(snap.get("tables") or []) != len(intake.get("tables") or []):
        bad.append("raw_snapshot 表数 %d != intake 表数 %d" % (len(snap.get("tables") or []), len(intake.get("tables") or [])))
    add("V10_sources_and_snapshot", len(bad) == 0, "; ".join(bad[:12]) or "sources 哈希与输入一致（可核对 %d/%d 个文件）；raw_snapshot 与 intake 表数一致" % (checked, len(sources)))

    # V11 有可交付数据
    n_tab = len(cleaned.get("tables") or [])
    add("V11_data_present", n_tab >= 1 and n_rows >= 1, "解析出 %d 张表，共 %d 行数据" % (n_tab, n_rows), n_rows)

    others_ok = all(c["passed"] for c in checks)
    cur = res.get("status")
    if cur == "failed":
        final_status = "failed"
    elif others_ok:
        final_status = "complete"
    else:
        final_status = "partial"
    checks.insert(1, {"id": "V02_status_final", "passed": final_status in ("complete", "partial", "failed"),
                      "detail": "status=%r (others_ok=%s, 进入 verify 前 status=%r)" % (final_status, others_ok, cur)})
    verdict = "PASS" if all(c["passed"] for c in checks) else "FAIL"
    failed = [c["id"] for c in checks if not c["passed"]]
    verification = {"verdict": verdict, "failed_checks": failed, "checks": checks,
                    "at": C.now_iso(), "validator": "verify.py/11-checks"}
    res["result"]["verification"] = verification
    if not a.no_status:
        res["status"] = final_status
    res["result"]["limits"] = ([] if verdict == "PASS" else ["自检未通过: %s（见 verify.json checks[].detail）" % ", ".join(failed)])
    C.write_json(os.path.join(a.out_dir, "verify.json"), {"verdict": verdict, "failed_checks": failed, "checks": checks, "at": verification["at"]})
    C.add_changelog(res, "verify", "verdict=%s failed=%s" % (verdict, failed or "none"))
    C.write_json(a.result, res)
    C.print_json({"stage": "verify", "verdict": verdict, "failed": failed,
                  "checks": [{"id": c["id"], "passed": c["passed"], "detail": c["detail"]} for c in checks],
                  "status": res.get("status")})


if __name__ == "__main__":
    C.run_safe(main)
