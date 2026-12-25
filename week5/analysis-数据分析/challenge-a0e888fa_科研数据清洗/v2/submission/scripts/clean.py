#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""clean.py — Step 2：按 /app/work/rules.json 机械清洗每张表（只归一/换算/标记/登记，绝不填补、绝不删行）。

处理内容：
  空白/零宽字符、全角→半角、千分位、科学计数法、负号统一、缺失与删失标记归一
  （空白→空、-999/-9999→NA、ND/未检出→ND、<0.01→<0.01 保留、0 保持 0）、
  数值自带单位→换算到列目标单位（Decimal 复算留痕）、日期→YYYY-MM-DD（歧义不猜）、
  按主键归一判重（重复行标 duplicate_of；主键同而其他列不同 → key_conflict，不合并）、
  QC 越界值保留原值只标 out_of_range。
产出：/app/work/cleaned.json、/app/output/cleaned[_<tid>].csv、/app/output/change_ledger.jsonl。

键归属：result.cleaning、artifacts。
用法：
  python3 clean.py --intake /app/work/intake.json --rules /app/work/rules.json \
      --out-dir /app/output --work-dir /app/work --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from decimal import Decimal, InvalidOperation, getcontext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402
import rules as RL  # noqa: E402

getcontext().prec = 28

NUM_CORE = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUM_FULL = re.compile(r"^" + NUM_CORE + r"$")
RANGE_PAT = re.compile(r"^(" + NUM_CORE + r")(?:-|\u2013|\u2014|~|\uff5e|\u81f3|\u5230)\s*(" + NUM_CORE + r")(.*)$")
WS_MAP = {"\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u3000": " ", "\u180e": " ", "\u2028": " ", "\u2029": " "}
ZW = {"\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "", "\u2060": ""}


def dec(s):
    try:
        return Decimal(str(s).strip())
    except (InvalidOperation, ValueError):
        return None


def fmt_sig(d, sig=12):
    """Decimal → 短字符串（≤sig 位有效数字，去尾零，不用科学计数法）。"""
    if d == 0:
        return "0"
    d = d.normalize()
    sign, digits, exp = d.as_tuple()
    if len(digits) > sig:
        shift = len(digits) - sig
        q = Decimal(1).scaleb(exp + shift)
        d = d.quantize(q)
        d = d.normalize()
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def parse_num_unit(t):
    """t 为 prepare 后的无空格 token。返回 (numstr, unit_info, unit_raw)。"""
    if not t:
        return None, None, None
    if NUM_FULL.match(t):
        return t, None, None
    m = re.match(r"^(" + NUM_CORE + r")(.+)$", t)
    if m:
        return m.group(1), RL.lookup_unit(m.group(2)), m.group(2)
    return None, None, None


def convert(orig, src, tgt):
    """返回 (new_dec, comp_f, comp_o, ok)。ok=False 表示量纲冲突/无单位可换算（不换算）。"""
    if src is None or tgt is None:
        return orig, None, None, True
    if src["family"] != tgt["family"]:
        return orig, None, None, False
    fs, os_ = Decimal(str(src["factor"])), Decimal(str(src["offset"]))
    ft, ot = Decimal(str(tgt["factor"])), Decimal(str(tgt["offset"]))
    comp_f = fs / ft
    comp_o = (os_ - ot) / ft
    return orig * comp_f + comp_o, comp_f, comp_o, True


def qc_flag(val, bounds):
    if not bounds or (bounds.get("min") is None and bounds.get("max") is None):
        return "not_checked"
    lo = dec(bounds["min"]) if bounds.get("min") is not None else None
    hi = dec(bounds["max"]) if bounds.get("max") is not None else None
    if (lo is not None and val < lo) or (hi is not None and val > hi):
        return "out_of_range"
    return "ok"


def _trace(src, tgt, origs, news, f, o):
    return {"from_unit": (src.get("raw") or src["symbol"]) if src else None,
            "to_unit": (tgt.get("raw") or tgt["symbol"]) if tgt else None,
            "factor": str(f) if f is not None else "1", "offset": str(o) if o is not None else "0",
            "orig_values": [str(x) for x in origs], "new_values": [str(x) for x in news]}


def finalize(cell, raw, subs, kind, rule_id, trace=None):
    final = cell["text"]
    cell["changed"] = (final != raw)
    cell["changes"] = []
    if cell["changed"]:
        ch = {"kind": kind, "original": raw, "new": final, "rule_id": rule_id, "detail": sorted(set(subs))}
        if trace:
            ch["trace"] = trace
        cell["changes"] = [ch]
    return cell


def clean_cell(raw, rule, miss, sentinels):
    raw = "" if raw is None else str(raw)
    cell = {"raw": raw, "kind": "text", "text": raw, "value": None, "orig_value": None,
            "unit": None, "missing_class": None, "qc": "", "flags": [], "changed": False, "changes": []}
    subs = []
    s1 = "".join(ZW.get(ch, ch) for ch in raw)
    for a, b in WS_MAP.items():
        s1 = s1.replace(a, b)
    s1 = s1.strip()
    if s1 != raw:
        subs.append("whitespace")
    if s1 == "":
        cell.update({"kind": "missing", "text": "", "missing_class": "blank"})
        return finalize(cell, raw, subs, "missing_marker", "R-missing-blank")

    low = s1.lower()
    if low in miss["text_markers"]:
        cell.update({"kind": "missing", "text": "NA", "missing_class": "coded_missing"})
        return finalize(cell, raw, subs + ["missing_text"], "missing_marker", "R-missing-text")
    if low in miss["not_detected"]:
        cell.update({"kind": "not_detected", "text": "ND", "missing_class": "not_detected"})
        return finalize(cell, raw, subs + ["not_detected"], "missing_marker", "R-missing-nd")

    ctype = rule.get("type") or "text"
    src_col, tgt_col = rule.get("source_entry"), rule.get("target_entry")
    bounds = rule.get("bounds")

    # ---- 日期列（仅日期列处理日期，避免把编号改坏）
    if ctype == "date":
        m = RL.DATE_RE.match(RL.nfkc(s1).strip())
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1000 <= y <= 2999 and 1 <= mo <= 12 and 1 <= d <= 31:
                cell.update({"kind": "date", "text": "%04d-%02d-%02d" % (y, mo, d)})
                return finalize(cell, raw, subs + ["date"], "date_normalized", "R-date")
        cell.update({"kind": "text", "text": s1, "flags": ["date_unparsed"]})
        return finalize(cell, raw, subs, "text_norm", "R-text")

    t = RL.prepare_num_token(s1)
    if not t:
        cell.update({"kind": "text", "text": s1})
        return finalize(cell, raw, subs, "text_norm", "R-text")

    # ---- 删失值：<0.01 / ≤ / >x
    pref = None
    if t[0] in ("<", "\uff1c", "\u2264"):
        pref = "\u2264" if t[0] == "\u2264" else "<"
        t = t[1:]
    elif t[0] == ">":
        pref = ">"
        t = t[1:]
    if pref is not None:
        numstr, uinfo, uraw = parse_num_unit(t)
        if numstr is not None:
            orig = dec(numstr)
            cell["kind"] = "below_detection" if pref in ("<", "\u2264") else "censored_gt"
            cell["orig_value"] = str(orig)
            if pref in ("<", "\u2264"):
                cell["missing_class"] = "below_detection"
            if uraw and uinfo is None:
                cell["flags"].append("unit_unknown")
                cell["flags"].append("censored:" + pref)
                cell["text"] = pref + numstr + uraw
                cell["qc"] = "unit_unresolved"
                return finalize(cell, raw, subs + ["censored"], "censored_normalized", "R-censored")
            src = uinfo if uinfo is not None else src_col
            tgt = tgt_col if tgt_col is not None else (uinfo if uinfo is not None else None)
            newv, f, o, ok = convert(orig, src, tgt)
            if not ok:
                cell["flags"].append("unit_mismatch")
                cell["text"] = pref + fmt_sig(orig) + (uraw or "")
                cell["qc"] = "unit_unresolved"
                return finalize(cell, raw, subs + ["censored", "unit_mismatch"], "censored_normalized", "R-censored")
            tr = None
            if f is not None and (f != 1 or o != 0):
                tr = _trace(src, tgt, [orig], [newv], f, o)
                subs.append("unit_convert")
            cell["text"] = pref + fmt_sig(newv)
            cell["bound_value"] = fmt_sig(newv)
            cell["unit"] = tgt["symbol"] if tgt else None
            cell["qc"] = "not_checked"
            cell["flags"].append("censored:" + pref)
            return finalize(cell, raw, subs + ["censored"], "censored_normalized", "R-censored", tr)
        cell.update({"kind": "text", "text": s1, "flags": ["censored_unparsed"]})
        return finalize(cell, raw, subs, "text_norm", "R-text")

    # ---- 编码哨兵（-999 等）→ 缺失
    if NUM_FULL.match(t):
        dv = dec(t)
        if dv is not None and dv in sentinels:
            cell.update({"kind": "missing", "text": "NA", "missing_class": "coded_missing",
                         "orig_value": str(dv)})
            return finalize(cell, raw, subs + ["sentinel:%s" % t], "missing_marker", "R-missing-sentinel")

    # ---- 统计对 mean ± sd
    if "\u00b1" in t or "+/-" in t:
        parts = re.split(r"\u00b1|\+/-", t, maxsplit=1)
        l_n, l_u, l_r = parse_num_unit(parts[0])
        r_n, r_u, r_r = parse_num_unit(parts[1])
        if l_n is not None and r_n is not None and (l_r is None or l_u is not None) and (r_r is None or r_u is not None):
            if l_u is not None and r_u is not None and l_u["family"] != r_u["family"]:
                cell["flags"].append("pair_unit_conflict")
                cell["text"] = s1
                cell["qc"] = "unit_unresolved"
                return finalize(cell, raw, subs, "text_norm", "R-text")
            if l_r and l_u is None:
                cell.update({"kind": "text", "text": s1, "flags": ["unit_unknown"]})
                return finalize(cell, raw, subs, "text_norm", "R-text")
            if r_r and r_u is None:
                cell.update({"kind": "text", "text": s1, "flags": ["unit_unknown"]})
                return finalize(cell, raw, subs, "text_norm", "R-text")
            uinfo = l_u or r_u
            src = uinfo if uinfo is not None else src_col
            tgt = tgt_col if tgt_col is not None else (uinfo if uinfo is not None else None)
            o1, o2 = dec(l_n), dec(r_n)
            n1, f1, off1, ok1 = convert(o1, src, tgt)
            n2, f2, off2, ok2 = convert(o2, src, tgt)
            if not (ok1 and ok2):
                cell.update({"kind": "text", "text": s1, "flags": ["unit_mismatch"]})
                return finalize(cell, raw, subs, "text_norm", "R-text")
            tr = None
            if f1 is not None and (f1 != 1 or off1 != 0):
                tr = _trace(src, tgt, [o1, o2], [n1, n2], f1, off1)
                subs.append("unit_convert")
            cell.update({"kind": "stat_pair", "text": "%s \u00b1 %s" % (fmt_sig(n1), fmt_sig(n2)),
                         "value": fmt_sig(n1), "sd": fmt_sig(n2), "orig_value": l_n,
                         "unit": tgt["symbol"] if tgt else None, "flags": ["stat_pair"]})
            cell["qc"] = qc_flag(n1, bounds)
            return finalize(cell, raw, subs, "unit_convert" if tr else "number_format",
                            "R-unit-convert" if tr else "R-number-format", tr)

    # ---- 范围值 1.2-3.4
    m = RANGE_PAT.match(t)
    if m:
        uraw = (m.group(3) or "").strip("()")
        uinfo = RL.lookup_unit(uraw) if uraw else None
        if uraw and uinfo is None:
            cell.update({"kind": "range", "text": s1, "flags": ["range_value", "unit_unknown"]})
            return finalize(cell, raw, subs, "text_norm", "R-text")
        src = uinfo if uinfo is not None else src_col
        tgt = tgt_col if tgt_col is not None else (uinfo if uinfo is not None else None)
        o1, o2 = dec(m.group(1)), dec(m.group(2))
        n1, f1, off1, ok1 = convert(o1, src, tgt)
        n2, f2, off2, ok2 = convert(o2, src, tgt)
        if not (ok1 and ok2):
            cell.update({"kind": "range", "text": s1, "flags": ["range_value", "unit_mismatch"]})
            return finalize(cell, raw, subs, "text_norm", "R-text")
        tr = None
        if f1 is not None and (f1 != 1 or off1 != 0):
            tr = _trace(src, tgt, [o1, o2], [n1, n2], f1, off1)
            subs.append("unit_convert")
        cell.update({"kind": "range", "text": "%s\u2013%s" % (fmt_sig(n1), fmt_sig(n2)),
                     "range": [fmt_sig(n1), fmt_sig(n2)], "orig_range": [m.group(1), m.group(2)],
                     "unit": tgt["symbol"] if tgt else None, "flags": ["range_value"]})
        q1 = qc_flag(n1, bounds)
        q2 = qc_flag(n2, bounds)
        cell["qc"] = "out_of_range" if "out_of_range" in (q1, q2) else q1
        return finalize(cell, raw, subs, "unit_convert" if tr else "number_format",
                        "R-unit-convert" if tr else "R-number-format", tr)

    # ---- 普通数值（可自带单位）
    numstr, uinfo, uraw = parse_num_unit(t)
    if numstr is not None:
        if uraw and uinfo is None:
            cell.update({"kind": "number", "text": s1, "value": None, "orig_value": numstr,
                         "flags": ["unit_unknown"]})
            cell["qc"] = "unit_unresolved"
            return finalize(cell, raw, subs, "number_format", "R-number-format")
        orig = dec(numstr)
        src = uinfo if uinfo is not None else src_col
        tgt = tgt_col if tgt_col is not None else (uinfo if uinfo is not None else None)
        newv, f, o, ok = convert(orig, src, tgt)
        if not ok:
            cell.update({"kind": "number", "text": s1, "value": None, "orig_value": numstr,
                         "flags": ["unit_mismatch"]})
            cell["qc"] = "unit_unresolved"
            return finalize(cell, raw, subs, "number_format", "R-number-format")
        tr = None
        if f is not None and (f != 1 or o != 0):
            tr = _trace(src, tgt, [orig], [newv], f, o)
            subs.append("unit_convert")
        if tr:
            text = fmt_sig(newv)
            kind, rid = "unit_convert", "R-unit-convert"
        else:
            text = numstr if not (uraw or uinfo) else fmt_sig(orig)
            kind, rid = "number_format", "R-number-format"
            if s1 != text and text == numstr:
                subs.append("number_format")
        cell.update({"kind": "number", "text": text, "value": fmt_sig(newv),
                     "orig_value": fmt_sig(orig), "orig_num": numstr,
                     "unit": tgt["symbol"] if tgt else None})
        if newv == 0:
            cell["flags"].append("zero_value")
        cell["qc"] = qc_flag(newv, bounds)
        return finalize(cell, raw, subs, kind, rid, tr)

    # ---- 其余按文本（去首尾空白/零宽）
    cell.update({"kind": "text", "text": s1})
    if ctype == "numeric":
        cell["flags"].append("non_numeric_in_numeric_column")
    return finalize(cell, raw, subs, "whitespace" if subs else "text_norm", "R-text")


def write_csv(path, columns, rows):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["__row_id__"] + list(columns) + ["__flags__"])
        for row in rows:
            flags = list(row.get("flags", []))
            for col in columns:
                c = row["cells"].get(col) or {}
                for fl in c.get("flags", []):
                    if fl not in ("zero_value",):
                        flags.append("%s:%s" % (col, fl))
                if c.get("qc") == "out_of_range":
                    flags.append("%s:qc=out_of_range" % col)
                if c.get("missing_class"):
                    flags.append("%s:missing=%s" % (col, c["missing_class"]))
            if row.get("duplicate_of"):
                flags.append("duplicate_of=%s" % row["duplicate_of"])
            vals = [row["cells"][col]["text"] if col in row["cells"] else "" for col in columns]
            w.writerow([row["row_id"]] + vals + [";".join(flags)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intake", default="/app/work/intake.json")
    ap.add_argument("--rules", default="/app/work/rules.json")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--result", default="/app/output/result.json")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    os.makedirs(a.work_dir, exist_ok=True)

    intake = C.read_json(a.intake, None) or {}
    rules = C.read_json(a.rules, None) or {}
    rtab = rules.get("tables") or {}
    out_dir = a.out_dir
    ledger_path = os.path.join(out_dir, "change_ledger.jsonl")
    if os.path.exists(ledger_path):
        try:
            os.remove(ledger_path)
        except Exception:
            pass

    cleaned_tables = []
    summaries = []
    out_csvs = []
    ledger_all = []
    for tbl in intake.get("tables", []):
        tid = tbl["table_id"]
        cols = tbl.get("columns") or []
        tr = rtab.get(tid) or {}
        crules = tr.get("columns") or {}
        miss = tr.get("missing") or {}
        for k in ("text_markers", "coded_sentinels", "not_detected", "below_detection_prefix"):
            if k not in miss:
                miss[k] = list(RL.DEFAULT_MISSING[k])
        sentinels = set()
        for s in miss["coded_sentinels"]:
            dv = dec(s)
            if dv is not None:
                sentinels.add(dv)
        rows_out = []
        for ri, raw_row in enumerate(tbl.get("rows") or []):
            row_id = "R%04d" % (ri + 1)
            cells = {}
            row_flags = []
            for ci, col in enumerate(cols):
                raw_val = raw_row[ci] if ci < len(raw_row) else ""
                rule = crules.get(col) or {"type": "text"}
                cell = clean_cell(raw_val, rule, miss, sentinels)
                cells[col] = cell
                if cell.get("missing_class") and cell["missing_class"] != "blank":
                    row_flags.append("%s_missing_%s" % (col, cell["missing_class"]))
                if cell.get("qc") == "out_of_range":
                    row_flags.append("%s_qc_out_of_range" % col)
            rows_out.append({"row_id": row_id, "source_row": ri + 1, "cells": cells,
                             "flags": row_flags, "duplicate_of": None, "dup_type": None})

        # ---- 判重（只标不删）
        key_cols = tr.get("key_columns") or cols
        key_source = tr.get("key_source") or "all_columns"
        first_seen = {}
        dup_list = []
        conflicts = []
        conflict_pairs = set()
        for row in rows_out:
            key_vals = tuple((row["cells"].get(c) or {}).get("text", "") for c in key_cols)
            if all(v == "" for v in key_vals):
                continue
            sig = tuple((row["cells"].get(c) or {}).get("text", "") for c in cols)
            if key_vals in first_seen:
                f_row, f_sig = first_seen[key_vals]
                if sig == f_sig:
                    row["duplicate_of"] = f_row["row_id"]
                    row["dup_type"] = "exact"
                    if "exact_duplicate" not in row["flags"]:
                        row["flags"].append("exact_duplicate")
                    dup_list.append({"row_id": row["row_id"], "duplicate_of": f_row["row_id"], "dup_type": "exact"})
                else:
                    for r_ in (row, f_row):
                        if "key_conflict" not in r_["flags"]:
                            r_["flags"].append("key_conflict")
                    pair = (f_row["row_id"], row["row_id"])
                    if pair not in conflict_pairs:
                        conflict_pairs.add(pair)
                        conflicts.append({"key_columns": list(key_cols), "key": list(key_vals),
                                          "rows": [f_row["row_id"], row["row_id"]]})
            else:
                first_seen[key_vals] = (row, sig)

        # ---- 汇总（逐格统计）
        changes_by_kind = {}
        miss_counts = {"blank": 0, "coded_missing": 0, "not_detected": 0, "below_detection": 0}
        qc_counts = {"ok": 0, "out_of_range": 0, "not_checked": 0, "unit_unresolved": 0}
        true_zero = 0
        qc_violations = []
        cells_changed = 0
        for row in rows_out:
            for col in cols:
                c = row["cells"][col]
                if c["changed"] and c["changes"]:
                    cells_changed += 1
                    ch = c["changes"][0]
                    changes_by_kind[ch["kind"]] = changes_by_kind.get(ch["kind"], 0) + 1
                    rec = {"change_id": "C%05d" % (len(ledger_all) + 1), "row_id": row["row_id"],
                           "field": col, "kind": ch["kind"], "original": ch["original"], "new": ch["new"],
                           "rule_id": ch["rule_id"], "detail": ch.get("detail", [])}
                    if ch.get("trace"):
                        rec["trace"] = ch["trace"]
                    ledger_all.append(rec)
                mc = c.get("missing_class")
                if mc in miss_counts:
                    miss_counts[mc] += 1
                if "zero_value" in c.get("flags", []):
                    true_zero += 1
                q = c.get("qc") or "not_checked"
                if q not in qc_counts:
                    qc_counts[q] = 0
                qc_counts[q] += 1
                if q == "out_of_range":
                    qc_violations.append({
                        "row_id": row["row_id"], "field": col, "value": c.get("value") if c.get("value") is not None else c.get("text"),
                        "unit": c.get("unit"), "bounds": (crules.get(col) or {}).get("bounds"),
                        "raw": c["raw"]})

        csv_paths = []
        if len(intake.get("tables", [])) == 1:
            p = os.path.join(out_dir, "cleaned.csv")
            write_csv(p, cols, rows_out)
            csv_paths.append(p)
        p2 = os.path.join(out_dir, "cleaned_%s.csv" % tid)
        write_csv(p2, cols, rows_out)
        csv_paths.append(p2)
        out_csvs.extend(csv_paths)

        cleaned_tables.append({"table_id": tid, "source": tbl.get("source", {}),
                               "columns": cols, "key_columns": key_cols, "key_source": key_source,
                               "rows": rows_out})
        summary = {
            "table_id": tid, "source_path": (tbl.get("source") or {}).get("path"),
            "sheet": (tbl.get("source") or {}).get("sheet"),
            "rows_in": len(tbl.get("rows") or []), "rows_out": len(rows_out), "rows_deleted": 0,
            "n_cols": len(cols), "columns": cols,
            "cells_total": len(rows_out) * len(cols), "cells_changed": cells_changed,
            "changes_by_kind": changes_by_kind,
            "missing_counts": miss_counts, "true_zero_cells": true_zero,
            "qc_counts": qc_counts, "qc_violation_count": len(qc_violations),
            "qc_violations": qc_violations[:500],
            "qc_violations_truncated": len(qc_violations) > 500,
            "duplicates": {"rows_flagged": len(dup_list), "groups_or_pairs": len(dup_list),
                           "list": dup_list[:500], "truncated": len(dup_list) > 500,
                           "key_conflict_count": len(conflicts), "key_conflicts": conflicts[:200]},
            "key_columns": key_cols, "key_source": key_source,
            "outputs": {"cleaned_csv": csv_paths},
            "type_counts": {},
        }
        for col in cols:
            t_ = (crules.get(col) or {}).get("type", "unknown")
            summary["type_counts"][t_] = summary["type_counts"].get(t_, 0) + 1
        summaries.append(summary)

    C.write_json(os.path.join(a.work_dir, "cleaned.json"), {
        "generated_at": C.now_iso(), "case_id": intake.get("case_id"), "tables": cleaned_tables})
    # 台账：按表重写（覆盖式重建，避免重跑累积重复行）
    with open(ledger_path, "w", encoding="utf-8", newline="\n") as f:
        for rec in ledger_all:
            f.write(C.json.dumps(rec, ensure_ascii=False) + "\n")

    res = C.load_result(a.result)
    res.setdefault("result", {})
    res["result"]["cleaning"] = {
        "tables": summaries,
        "imputation": {
            "performed": False,
            "policy": "缺失/未检出/低于检出限/无效源值一律不填补（无均值/中位数/插值/前值填充）；保留空值或 ND/<x/NA 标记",
            "methods_used": [],
        },
        "rows_deleted_total": 0,
        "duplicate_policy": "只标记不删行：完全重复行标 duplicate_of；主键同而其他列不同 → key_conflict 交人工确认",
        "outputs": {"cleaned_json": os.path.join(a.work_dir, "cleaned.json"),
                    "change_ledger": ledger_path, "cleaned_csv": out_csvs},
    }
    arts = set(list(res.get("artifacts") or []) + out_csvs + [ledger_path])
    res["artifacts"] = sorted(arts)
    C.add_changelog(res, "clean", "cleaned %d table(s); changed cells=%d; ledger rows=%d" % (
        len(summaries), sum(s["cells_changed"] for s in summaries), len(ledger_all)))
    C.write_json(a.result, res)
    C.print_json({"stage": "clean", "tables": [{"table_id": s["table_id"], "rows_in": s["rows_in"],
                                                 "rows_out": s["rows_out"], "cells_changed": s["cells_changed"],
                                                 "changes_by_kind": s["changes_by_kind"],
                                                 "missing_counts": s["missing_counts"],
                                                 "qc_out_of_range": s["qc_violation_count"],
                                                 "duplicates": s["duplicates"]["rows_flagged"],
                                                 "key_conflicts": s["duplicates"]["key_conflict_count"]}
                                                for s in summaries], "ledger_rows": len(ledger_all)})


if __name__ == "__main__":
    C.run_safe(main)
