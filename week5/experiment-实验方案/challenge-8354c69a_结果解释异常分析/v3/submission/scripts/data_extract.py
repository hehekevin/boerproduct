#!/usr/bin/env python3
"""data_extract.py — 数据提取与标准化（exp-result-anomaly v3，管道入口）。

只做一件事：把 /input/case.json 里的内嵌数值或 /input 下的实际文件统一转成
/app/work/data.json 的标准结构（后续脚本只消费这个统一结构）：

  {"series": [{"series_id", "unit", "dimension", "source_ref", "shape",
               "group_dims": [...], "records": [{"idx", "value", <dims...>}]}],
   "tables": [...], "papers": [...], "matlab": [...], "flags": [...],
   "material_gaps": [...], "source_files": [...]}

v3 新增（相对 v2）：
- XLSX 逐 sheet 解析（workbook.xml + rels 取 sheet 名与顺序，稀疏单元格按列号落位）
- 表格统一解析：长表（维度列 + 数值列）/ 宽表（多数值列按列拆 series，如 197 条曲线）
- 维度列识别扩展：split / estimator / seed / group / trace / site 等分组维度
- 单位识别：列名括号单位（"force (N)"）或独立 unit 列；同列多单位 → 登记 unit_conflict
- MATLAB .m：数值矩阵/向量/标量参数 + 函数调用引用（load/xlsread/...）
- PDF 全文：纯标准库 zlib 解流 + Tj/TJ 取文（数字+单位 facts 供交叉核对）
  无文本层（扫描件 / CID 字体）如实登记 material_gap，不编造。
- 读不了的文件登记 material_gap；不依据文件名标签假设内容。
- 可选 --result：同步写 result.material_gaps / result.data_flags / result.conflicts
  （双列来源+判定：unit_within_series / unit_across_sources / value_across_sources /
  paper_vs_data）/ result.source_summary，并把缺口补进顶层 uncertainties.unverifiable。

三级容错，退出码恒为 0。

用法：
    python3 data_extract.py --case /input/case.json --input-root /input --out /app/work/data.json \
        [--result /app/output/result.json]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile
import zlib
import xml.etree.ElementTree as ET

DATA_KEYS = ("datasets", "series", "traces", "records", "data", "tables",
             "results", "experiments", "materials", "readings", "curves")
VALUE_KEYS = ("values", "readings", "points", "measurements", "series", "data",
              "traces", "records", "results", "curves", "intensities", "absorbances")
NUM_FIELD_KEYS = ("value", "reading", "y", "result", "measurement", "value_num",
                  "intensity", "absorbance", "concentration", "strength")
DIM_FIELD_KEYS = ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
                  "well", "well_id", "time", "time_point", "point", "index", "replicate",
                  "split", "estimator", "seed", "group", "trace", "site")

# 表头 → 规范维度名（去除非字母数字后的小写串）
DIM_ALIASES = {
    "sample": "sample", "sampleid": "sample", "specimen": "sample", "specimenid": "sample",
    "batch": "batch", "batchid": "batch", "lot": "batch", "lotid": "batch",
    "channel": "channel", "channelid": "channel", "ch": "channel",
    "well": "well", "wellid": "well",
    "time": "time", "timepoint": "time", "point": "time", "t": "time", "tp": "time",
    "replicate": "replicate", "replicateid": "replicate", "rep": "replicate", "reps": "replicate",
    "split": "split", "splitid": "split", "fold": "split", "foldid": "split", "cvfold": "split",
    "estimator": "estimator", "estimatorid": "estimator", "model": "estimator",
    "modelid": "estimator", "method": "estimator", "methodid": "estimator",
    "algorithm": "estimator", "classifier": "estimator",
    "seed": "seed", "seedid": "seed", "run": "seed", "runid": "seed", "trial": "seed",
    "group": "group", "groupid": "group", "class": "group", "classid": "group",
    "condition": "group", "conditionid": "group", "treatment": "group",
    "trace": "trace", "traceid": "trace", "curve": "trace", "curveid": "trace",
    "site": "site", "siteid": "site", "lab": "site", "labid": "site",
    "reader": "site", "readerid": "site", "instrument": "site",
    "unit": "unit", "units": "unit", "uom": "unit", "单位": "unit",
}
UNIT_LABEL = {"sample": "样本", "batch": "批次", "channel": "通道", "well": "孔位",
              "time": "时间点", "replicate": "重复", "split": "划分(split)",
              "estimator": "估计器", "seed": "随机种子", "group": "分组",
              "trace": "曲线/样本", "site": "站点/仪器"}

UNIT_WORDS = r"(?:MPa|GPa|kPa|Pa|nm|µm|μm|mm|cm|km|mL|µL|μL|mg|µg|μg|kg|ng|pg|Hz|kHz|MHz|GHz|mV|kV|mA|ms|min|rpm|ppm|ppb|Da|kDa|eV|keV|MeV|OD\d*|hours?|days?|%|°C|℃|K|h|s|m|g|L|N|M|mM|µM|μM|nM|mol|deg|rad|V|A|W|J|kJ|bar|mbar|psi)"
HEADER_UNIT_RE = re.compile(r"[\(\[（]\s*([^\)\]）]{1,16})\s*[\)\]）]\s*$")
SUFFIX_UNIT_RE = re.compile(r"[_\-](%s)$" % UNIT_WORDS)
FACT_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(%s)(?![\w])" % UNIT_WORDS)


def _fnum(x):
    try:
        if isinstance(x, bool):
            return None
        if isinstance(x, str):
            s = x.strip().replace(",", "")
            if not s:
                return None
            return float(s)
        return float(x)
    except Exception:
        return None


def _is_num_str(s):
    return bool(re.match(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$", str(s).strip()))


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _dim_key_for_header(h):
    n = _norm(h)
    if n in DIM_ALIASES:
        return DIM_ALIASES[n]
    if h and "单位" in str(h):
        return "unit"
    return None


def _unit_from_header(h):
    h = str(h or "")
    m = HEADER_UNIT_RE.search(h)
    if m:
        return m.group(1).strip()
    m = SUFFIX_UNIT_RE.search(h.strip())
    if m:
        return m.group(1)
    return None


def _safe_num_expr(expr):
    if not re.fullmatch(r"[\d\.\s\+\-\*/\(\)eE]+", expr or ""):
        return None
    try:
        v = eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - 仅数字算术字符集
        if isinstance(v, (int, float)):
            return float(v)
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- 表格解析
def _rows_from_text(text):
    text = text.strip()
    if not text:
        return []
    first = text.splitlines()[0]
    delim = None
    if "\t" in first:
        delim = "\t"
    elif "," in first:
        delim = ","
    elif ";" in first:
        delim = ";"
    rows = []
    if delim:
        try:
            for r in csv.reader(io.StringIO(text), delimiter=delim):
                rows.append([c.strip() for c in r])
        except Exception:
            rows = [ln.split(delim) for ln in text.splitlines()]
    else:
        rows = [re.split(r"\s+", ln.strip()) for ln in text.splitlines() if ln.strip()]
    return rows


def _parse_table(rows, base, rel, sheet=None):
    """统一表格解析：长表 / 宽表。返回 (series_list, table_meta, flags)。"""
    series, flags = [], []
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(c != "" for c in r)]
    if not rows:
        return series, {"error": "空表"}, flags
    maxc = max(len(r) for r in rows)
    rows = [r + [""] * (maxc - len(r)) for r in rows]
    first = rows[0]
    has_text = any(c != "" and not _is_num_str(c) for c in first)
    if has_text and len(rows) >= 2:
        cols = [c if c != "" else "c%d" % (i + 1) for i, c in enumerate(first)]
        data = rows[1:]
    else:
        cols = ["c%d" % (i + 1) for i in range(maxc)]
        data = rows
    seen_named, cols2 = {}, []
    for c in cols:
        if c in seen_named:
            seen_named[c] += 1
            cols2.append("%s#%d" % (c, seen_named[c]))
        else:
            seen_named[c] = 1
            cols2.append(c)
    cols = cols2
    if not data:
        return series, {"error": "只有表头无数据行"}, flags

    dim_cols, value_cols, ignored = [], [], []
    for ci, name in enumerate(cols):
        vals = [r[ci] for r in data if r[ci] != ""]
        if not vals:
            continue
        nums = [v for v in vals if _is_num_str(v.replace(",", ""))]
        numeric_ratio = len(nums) / float(len(vals))
        dk = _dim_key_for_header(name)
        if dk == "unit":
            dim_cols.append((ci, "unit"))
            continue
        if dk is not None:
            dim_cols.append((ci, dk))
            continue
        if numeric_ratio >= 0.8 and len(nums) >= 2:
            value_cols.append(ci)
            continue
        distinct = set(vals)
        if 1 <= len(distinct) <= 30 and len(distinct) <= max(2, 0.5 * len(data)):
            dim_cols.append((ci, "cat_" + (_norm(name)[:16] or ("c%d" % (ci + 1)))))
        else:
            ignored.append(name)

    if not value_cols:
        for ci, name in enumerate(cols):
            nums = [r[ci] for r in data if _is_num_str(r[ci].replace(",", ""))]
            if len(nums) >= 2:
                value_cols.append(ci)
    if len(value_cols) > 400:
        flags.append({"type": "series_truncated", "source_ref": rel,
                      "detail": "数值列 %d > 400，仅取前 400 列" % len(value_cols)})
        value_cols = value_cols[:400]

    group_keys = sorted(set(dk for _, dk in dim_cols if dk != "unit"))
    # 宽表：多数值列，且除时间轴外无其它分组维度（如 197 条曲线：列为 trace，行带 time）
    non_time_keys = [k for k in group_keys if k not in ("time", "time_point", "point", "index")]
    wide = len(value_cols) >= 3 and not non_time_keys
    made = 0
    for ci in value_cols:
        name = cols[ci]
        unit = _unit_from_header(name)
        units_seen, records = set(), []
        for r in data:
            f = _fnum(r[ci])
            if f is None:
                continue
            rec = {"idx": len(records), "value": f}
            for dj, dk in dim_cols:
                v = r[dj]
                if not v:
                    continue
                if dk == "unit":
                    units_seen.add(v)
                else:
                    rec[dk] = v
            if wide:
                rec.setdefault("trace", name)
            records.append(rec)
        if not records:
            continue
        if len(units_seen) == 1:
            unit = sorted(units_seen)[0]
        elif len(units_seen) > 1:
            unit = "|".join(sorted(units_seen))
            flags.append({"type": "unit_conflict", "source_ref": rel,
                          "series_id": base + "::" + name,
                          "detail": "同列出现多个单位: %s" % ", ".join(sorted(units_seen))})
        sid = base + ("::" + name if name and name != base else "")
        s = {"series_id": sid, "unit": unit, "dimension": "采样点",
             "source_ref": (rel + ("#" + sheet if sheet and sheet not in rel else "")),
             "shape": ("wide_column" if wide else "long"),
             "group_dims": (["trace"] if wide else group_keys), "records": records}
        if wide:
            s["column"] = name
        series.append(s)
        made += 1
    meta = {"source_ref": rel, "sheet": sheet, "n_rows": len(data), "n_cols": len(cols),
            "value_cols": len(value_cols), "dim_cols": [dk for _, dk in dim_cols],
            "group_dims": group_keys, "shape": ("wide" if wide else "long"),
            "series_made": made, "ignored_cols": ignored[:10]}
    return series, meta, flags


# ---------------------------------------------------------------- XLSX
def _parse_sheet_xml(blob, shared):
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        root = ET.fromstring(blob)
    except Exception:
        return []
    out = []
    for row in root.iter(ns_main + "row"):
        cells = []
        for c in row:
            if c.tag != ns_main + "c":
                continue
            ref = c.get("r") or ""
            col = 0
            m = re.match(r"([A-Z]+)", ref)
            if m:
                for ch in m.group(1):
                    col = col * 26 + (ord(ch) - 64)
                col -= 1
            t = c.get("t")
            val = ""
            for ch in c:
                ln = ch.tag.split("}")[-1]
                if ln == "v":
                    val = ch.text or ""
                    if t == "s":
                        try:
                            val = shared[int(val)]
                        except Exception:
                            pass
                    elif t == "b":
                        val = "1" if val == "1" else "0"
                elif ln == "is":
                    val = "".join(x.text or "" for x in ch.iter() if x.tag.split("}")[-1] == "t")
                    break
            if len(cells) <= col:
                cells.extend([""] * (col + 1 - len(cells)))
            cells[col] = str(val).strip()
        while cells and cells[-1] == "":
            cells.pop()
        if cells:
            out.append(cells)
    return out


def _xlsx_sheets(path):
    """返回 [(sheet_name, rows)]，按 workbook 中 sheet 顺序。"""
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            try:
                root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in root:
                    if si.tag.split("}")[-1] != "si":
                        continue
                    shared.append("".join(t.text or "" for t in si.iter()
                                          if t.tag.split("}")[-1] == "t"))
            except Exception:
                shared = []
        rel_map, sheets = {}, []
        if "xl/_rels/workbook.xml.rels" in names:
            try:
                r = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
                for rel in r:
                    rid = rel.get("Id") or rel.get("id")
                    tgt = rel.get("Target") or rel.get("target") or ""
                    if rid:
                        rel_map[rid] = tgt
            except Exception:
                rel_map = {}
        if "xl/workbook.xml" in names:
            try:
                w = ET.fromstring(z.read("xl/workbook.xml"))
                for el in w.iter():
                    if el.tag.split("}")[-1] != "sheet":
                        continue
                    nm = el.get("name") or ""
                    rid = None
                    for k, v in el.attrib.items():
                        if k.split("}")[-1] == "id":
                            rid = v
                    tgt = rel_map.get(rid or "")
                    if tgt:
                        tgt = tgt.lstrip("/")
                        if not tgt.startswith("xl/"):
                            tgt = "xl/" + tgt
                        if tgt in names:
                            sheets.append((nm, tgt))
            except Exception:
                sheets = []
        if not sheets:
            for n in sorted(names):
                if re.match(r"xl/worksheets/sheet\d+\.xml$", n):
                    sheets.append((os.path.basename(n), n))
        for nm, sp in sheets:
            try:
                out.append((nm or sp, _parse_sheet_xml(z.read(sp), shared)))
            except Exception:
                out.append((nm or sp, []))
    return out


def _extract_from_xlsx(path, base, rel):
    series, tables, flags = [], [], []
    try:
        sheets = _xlsx_sheets(path)
    except Exception as e:
        return [], [], [{"type": "unreadable", "source_ref": rel, "detail": "xlsx 解析失败: %s" % e}]
    if not sheets:
        return [], [], [{"type": "unreadable", "source_ref": rel, "detail": "xlsx 无 worksheet"}]
    for nm, rows in sheets:
        s, meta, fl = _parse_table(rows, base + "::" + nm, rel, sheet=nm)
        series.extend(s)
        tables.append({"file": rel, "sheet": nm, "n_rows": meta.get("n_rows", 0),
                       "n_cols": meta.get("n_cols", 0), "value_cols": meta.get("value_cols", 0),
                       "shape": meta.get("shape", ""), "series_made": meta.get("series_made", 0),
                       "error": meta.get("error")})
        flags.extend(fl)
    return series, tables, flags


# ---------------------------------------------------------------- MATLAB .m
M_PARAM_CALLS = ("load", "xlsread", "readtable", "readmatrix", "readcell", "importdata",
                 "csvread", "textscan", "plot", "semilogy", "semilogx", "loglog",
                 "polyfit", "fit", "fitlm", "lsqcurvefit", "smooth", "movmean")


def _parse_matlab(text, base, rel):
    txt = re.sub(r"%.*", "", text or "")
    series, params = [], []
    for m in re.finditer(r"([A-Za-z]\w*)\s*=\s*(\[[^\]]*\]|[^;\n]+);", txt, re.S):
        name, expr = m.group(1), m.group(2).strip()
        if expr.startswith("["):
            body = expr[1:-1].strip()
            rows = [r.strip() for r in re.split(r"[;\n]", body) if r.strip()]
            mat = []
            for r in rows:
                vals = [_fnum(x) for x in re.split(r"[,\s]+", r) if x != ""]
                if vals and all(v is not None for v in vals):
                    mat.append(vals)
            if not mat:
                continue
            unit = _unit_from_header(name)
            if len(mat) == 1:
                recs = [{"idx": i, "value": v} for i, v in enumerate(mat[0])]
                series.append({"series_id": "%s::%s" % (base, name), "unit": unit,
                               "dimension": "采样点", "source_ref": rel,
                               "shape": "matlab_vector", "group_dims": [],
                               "records": recs})
            else:
                for ri, row in enumerate(mat):
                    recs = [{"idx": i, "value": v} for i, v in enumerate(row)]
                    series.append({"series_id": "%s::%s[%d]" % (base, name, ri + 1),
                                   "unit": unit, "dimension": "采样点", "source_ref": rel,
                                   "shape": "matlab_matrix", "group_dims": ["row"],
                                   "records": recs})
            continue
        rng = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*:\s*(-?\d+(?:\.\d+)?)"
                           r"(?:\s*:\s*(-?\d+(?:\.\d+)?))?\s*", expr)
        if rng:
            a, b = float(rng.group(1)), float(rng.group(2))
            start, step, stop = (a, 1.0, b) if rng.group(3) is None else (a, b, float(rng.group(3)))
            vals, k = [], 0
            while step != 0 and k < 500:
                x = start + k * step
                if (step > 0 and x > stop + 1e-12) or (step < 0 and x < stop - 1e-12):
                    break
                vals.append(round(x, 10)); k += 1
            if vals:
                recs = [{"idx": i, "value": v} for i, v in enumerate(vals)]
                series.append({"series_id": "%s::%s" % (base, name),
                               "unit": _unit_from_header(name), "dimension": "采样点",
                               "source_ref": rel, "shape": "matlab_range",
                               "role": "range", "group_dims": [], "records": recs})
                continue
        v = _fnum(expr)
        if v is None:
            v = _safe_num_expr(expr)
        if v is not None:
            params.append({"name": name, "value": v, "source_ref": rel})
    refs = sorted(set(m.group(1) for m in
                      re.finditer(r"\b(%s)\s*\(" % "|".join(M_PARAM_CALLS), txt)))
    return series, params, refs


# ---------------------------------------------------------------- PDF
_PDF_TOK_RE = re.compile(
    rb"\((?:\\[\s\S]|[^\\()])*\)|<[0-9A-Fa-f\s]+>|T\*|Td|TD|Tj|TJ|'|\"|ET|BT")


def _pdf_tok_text(b):
    try:
        if b[:1] == b"<":
            h = re.sub(rb"[^0-9A-Fa-f]", b"", b[1:-1])
            if len(h) % 2:
                h += b"0"
            raw = bytes.fromhex(h.decode("ascii"))
            if raw[:2] == b"\xfe\xff":
                return raw[2:].decode("utf-16-be", "ignore")
            if len(raw) >= 4 and raw[0:1] == b"\x00":
                return raw.decode("utf-16-be", "ignore")
            return raw.decode("latin-1", "ignore")
        s = b[1:-1]
        res = bytearray()
        j = 0
        while j < len(s):
            c = s[j]
            if c == 0x5C and j + 1 < len(s):
                nx = s[j + 1:j + 2]
                if nx in b"nrtbf":
                    res += {b"n": b"\n", b"r": b"\r", b"t": b"\t",
                            b"b": b"\b", b"f": b"\f"}[nx]
                    j += 2
                    continue
                if nx in b"()\\":
                    res += nx
                    j += 2
                    continue
                m = re.match(rb"\\([0-7]{1,3})", s[j:j + 4])
                if m:
                    res.append(int(m.group(1), 8) & 0xFF)
                    j += 1 + len(m.group(1))
                    continue
                if nx in b"\r\n":
                    j += 2
                    continue
            res.append(c)
            j += 1
        raw = bytes(res)
        if raw[:2] == b"\xfe\xff":
            return raw[2:].decode("utf-16-be", "ignore")
        return raw.decode("latin-1", "ignore")
    except Exception:
        return ""


def _pdf_content_to_text(dec):
    out, buf = [], []
    for m in _PDF_TOK_RE.finditer(dec):
        t = m.group(0)
        if t[:1] in (b"(", b"<"):
            buf.append(_pdf_tok_text(t))
        elif t in (b"Tj", b"TJ", b"'", b'"'):
            if buf:
                out.append("".join(buf))
                buf = []
        elif t in (b"Td", b"TD", b"T*", b"ET", b"BT"):
            out.append("\n")
    if buf:
        out.append("".join(buf))
    text = "".join(out).replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def pdf_text(path):
    """纯标准库 PDF 取文：zlib 解流 + Tj/TJ 字符串扫描。返回 (n_pages, text)。"""
    try:
        data = open(path, "rb").read()
    except Exception:
        return 0, ""
    n_pages = len(re.findall(rb"/Type\s*/Page\b", data))
    chunks = []
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        raw = data[start:end]
        dec = None
        try:
            dec = zlib.decompress(raw.strip(b"\r\n"))
        except Exception:
            try:
                dec = zlib.decompress(raw)
            except Exception:
                dec = None
        if dec is None and b"BT" in raw and (b"Tj" in raw or b"TJ" in raw):
            dec = raw
        if not dec:
            continue
        if b"BT" in dec and (b"Tj" in dec or b"TJ" in dec):
            t = _pdf_content_to_text(dec)
            if t.strip():
                chunks.append(t)
    return n_pages, "\n".join(chunks)


def pdf_facts(text, limit=400):
    out, seen = [], set()
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln or len(ln) > 400:
            continue
        for m in FACT_RE.finditer(ln):
            val = _fnum(m.group(1))
            if val is None:
                continue
            key = (round(val, 6), m.group(2), ln[:80])
            if key in seen:
                continue
            seen.add(key)
            out.append({"value": round(val, 6), "unit": m.group(2), "context": ln[:240]})
            if len(out) >= limit:
                return out
    return out


# ---------------------------------------------------------------- case 内嵌
def extract_case_embedded(case):
    series = []
    if not isinstance(case, dict):
        return series
    for key in DATA_KEYS:
        v = case.get(key)
        if isinstance(v, list):
            for i, e in enumerate(v):
                if isinstance(e, dict):
                    sid = str(e.get("dataset_id") or e.get("id") or e.get("name") or "%s[%d]" % (key, i))
                    unit = e.get("unit") or e.get("uom")
                    dim = str(e.get("dimension") or e.get("dim") or "时间点")
                    records = []
                    for vk in VALUE_KEYS:
                        arr = e.get(vk)
                        if isinstance(arr, list) and arr:
                            for item in arr:
                                if isinstance(item, dict):
                                    f = None
                                    for nk in NUM_FIELD_KEYS:
                                        f = _fnum(item.get(nk))
                                        if f is not None:
                                            break
                                    if f is None:
                                        continue
                                    rec = {"idx": len(records), "value": f}
                                    for dk in DIM_FIELD_KEYS:
                                        if item.get(dk) is not None:
                                            rec[dk] = str(item.get(dk))
                                    records.append(rec)
                                else:
                                    f = _fnum(item)
                                    if f is not None:
                                        records.append({"idx": len(records), "value": f})
                            if records:
                                break
                    if records:
                        series.append({"series_id": sid, "unit": unit, "dimension": dim,
                                       "source_ref": "%s[%d]" % (key, i), "shape": "embedded",
                                       "group_dims": [], "records": records})
                elif isinstance(e, (int, float)):
                    series.append({"series_id": "%s[%d]" % (key, i), "unit": None,
                                   "dimension": "时间点", "source_ref": "%s[%d]" % (key, i),
                                   "shape": "embedded", "group_dims": [],
                                   "records": [{"idx": 0, "value": float(e)}]})
    return series


def scan_files(input_root, exclude_paths=()):
    """扫描输入目录。exclude_paths 里的绝对路径（如 case.json 本体）不计为数据文件，
    根目录下的 case.json / task.md 也跳过（它们是题面与输入清单，不是数据）。"""
    files = []
    if not input_root or not os.path.isdir(input_root):
        return files
    excl = set(os.path.abspath(x) for x in (exclude_paths or []) if x)
    ok = (".csv", ".tsv", ".txt", ".json", ".xlsx", ".dat", ".tab", ".m", ".pdf")
    other = (".xls", ".ods", ".docx", ".doc", ".pptx")
    for dirpath, _dirs, filenames in os.walk(input_root):
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, input_root).replace("\\", "/")
            if os.path.abspath(p) in excl or rel in ("case.json", "task.md", "task_latest.md"):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in ok:
                files.append({"path": p, "rel": rel, "ext": ext})
            elif ext in other:
                files.append({"path": p, "rel": rel, "ext": ext})
    return files


def extract_file(path, rel, ext, series_base):
    """单文件提取。返回 (series, gap, extras)。"""
    series, gap, extras = [], "", {}
    if ext == ".json":
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                data = json.load(f)
            _json_walk(data, series_base, rel, series)
        except Exception as e:
            gap = "json 读取失败: %s" % e
    elif ext in (".csv", ".tsv", ".txt", ".dat", ".tab"):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if not text.strip():
                gap = "空文件"
            elif text.strip()[:1] in "[{":
                try:
                    data = json.loads(text)
                    _json_walk(data, series_base, rel, series)
                except Exception:
                    rows = _rows_from_text(text)
                    s, meta, fl = _parse_table(rows, series_base, rel)
                    series.extend(s)
                    extras["tables"] = [dict(meta, file=rel)]
                    extras["flags"] = fl
            else:
                rows = _rows_from_text(text)
                s, meta, fl = _parse_table(rows, series_base, rel)
                series.extend(s)
                extras["tables"] = [dict(meta, file=rel)]
                extras["flags"] = fl
                if not s:
                    gap = meta.get("error") or "未提取到数值"
        except Exception as e:
            gap = "读取失败: %s" % e
    elif ext == ".xlsx":
        s, tables, flags = _extract_from_xlsx(path, series_base, rel)
        series.extend(s)
        extras["tables"] = tables
        extras["flags"] = flags
        if not s:
            unread = [f for f in flags if isinstance(f, dict) and f.get("type") == "unreadable"]
            gap = (unread[0].get("detail") if unread else
                   "xlsx 未提取到数值（%d sheets）" % len(tables))
    elif ext == ".m":
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
            s, params, refs = _parse_matlab(text, series_base, rel)
            series.extend(s)
            extras["matlab"] = {"file": rel, "params": params, "calls": refs,
                                "n_series": len(s)}
            if not s and not params:
                gap = ".m 未解析到数值矩阵/参数"
        except Exception as e:
            gap = ".m 读取失败: %s" % e
    elif ext == ".pdf":
        n_pages, text = pdf_text(path)
        extras["paper"] = {"file": rel, "n_pages": n_pages, "n_chars": len(text),
                           "text": text[:15000], "facts": pdf_facts(text)}
        if len(text.strip()) < 40:
            gap = "pdf 无可提取文本层（扫描件或 CID 字体），n_pages=%d n_chars=%d" % (n_pages, len(text))
    else:
        gap = "不支持的格式（%s），未解析" % ext
    return series, gap, extras


def _json_walk(data, series_base, rel, out):
    def walk(o, trail):
        if isinstance(o, dict):
            for vk in ("values", "records", "data", "readings", "points", "series", "measurements"):
                arr = o.get(vk)
                if isinstance(arr, list):
                    recs = []
                    for item in arr:
                        if isinstance(item, dict):
                            f = None
                            for nk in NUM_FIELD_KEYS:
                                f = _fnum(item.get(nk))
                                if f is not None:
                                    break
                            if f is None:
                                continue
                            rec = {"idx": len(recs), "value": f}
                            for dk in DIM_FIELD_KEYS:
                                if item.get(dk) is not None:
                                    rec[dk] = str(item.get(dk))
                            recs.append(rec)
                        else:
                            f = _fnum(item)
                            if f is not None:
                                recs.append({"idx": len(recs), "value": f})
                    if recs:
                        out.append({"series_id": "%s::%s[%s]" % (series_base, trail, vk),
                                    "unit": o.get("unit"),
                                    "dimension": str(o.get("dimension") or "时间点"),
                                    "source_ref": rel, "shape": "json", "group_dims": [],
                                    "records": recs})
            for k, v in o.items():
                if k in ("values", "records", "data", "readings", "points", "series", "measurements"):
                    continue
                walk(v, k if not trail else trail + "." + k)
        elif isinstance(o, list):
            if len(o) >= 2 and all(_fnum(x) is not None for x in o):
                recs = [{"idx": j, "value": float(x)} for j, x in enumerate(o)]
                out.append({"series_id": "%s::%s" % (series_base, trail),
                            "unit": None, "dimension": "时间点", "source_ref": rel,
                            "shape": "json", "group_dims": [], "records": recs})
    walk(data, "")


def _stat_label(stat):
    return {"mean": "均值", "max": "最大值", "min": "最小值"}.get(stat, stat)


def build_conflicts(out, max_total=40):
    """多来源/单位冲突识别（双列来源+判定，机械规则，不做推断）。

    类型：
    - unit_within_series：同一序列 unit 列出现多个单位（unit 字段为 "a|b"）
    - unit_across_sources：同名测度（列名）跨来源文件单位不同
    - value_across_sources：同名测度、等单位、等长，逐点最大相对差 > 1e-6
    - paper_vs_data：论文文本中带单位的统计量（上下文含 均值/最大/最小 等词）与数据同单位
      序列的同名统计量相差 > 5%（时间单位 min/s/h 不参与，避免把耗时当测度）
    """
    conflicts = []
    series = [s for s in (out.get("series") or []) if isinstance(s, dict)]

    # 1) 同一序列内单位冲突
    for s in series:
        u = str(s.get("unit") or "")
        if "|" in u:
            us = [x for x in u.split("|") if x]
            conflicts.append({
                "type": "unit_within_series", "item": s.get("series_id"),
                "source_a": "同序列单位列（取值 1）", "value_a": us[0] if us else u,
                "source_b": "同序列单位列（其余取值）", "value_b": ",".join(us[1:]) or u,
                "criterion": "同一序列的记录 unit 列出现 %d 个不同单位" % len(us),
                "verdict": "单位不一致（同一序列内），偏离幅度与阈值判定需先统一单位",
                "source_ref": s.get("source_ref")})

    # 2) 同名测度跨来源
    by_measure = {}
    for s in series:
        sid = str(s.get("series_id") or "")
        if "::" not in sid:
            continue
        base, _, name = sid.rpartition("::")
        if not name:
            continue
        by_measure.setdefault(name, []).append((base, s))
    n_agree = 0
    for name, items in by_measure.items():
        if len(items) < 2 or len(items) > 6:
            continue
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                ba, sa = items[i]
                bb, sb = items[j]
                if ba == bb or sa.get("source_ref") == sb.get("source_ref"):
                    continue
                ua, ub = str(sa.get("unit") or ""), str(sb.get("unit") or "")
                if "|" in ua or "|" in ub:
                    continue
                if ua and ub and ua != ub:
                    conflicts.append({
                        "type": "unit_across_sources", "item": name,
                        "source_a": sa.get("series_id"), "value_a": ua,
                        "source_b": sb.get("series_id"), "value_b": ub,
                        "criterion": "同名测度跨来源文件单位不同（%s vs %s）" % (ua, ub),
                        "verdict": "单位不一致，需确认哪个来源的单位正确（或换算后重算）",
                        "source_ref": "%s | %s" % (sa.get("source_ref"), sb.get("source_ref"))})
                    continue
                va = [r.get("value") for r in (sa.get("records") or []) if isinstance(r, dict)]
                vb = [r.get("value") for r in (sb.get("records") or []) if isinstance(r, dict)]
                if len(va) < 2 or len(va) != len(vb):
                    continue
                max_rel, k = 0.0, -1
                for t, (x, y) in enumerate(zip(va, vb)):
                    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                        continue
                    den = max(abs(x), abs(y), 1e-12)
                    rel = abs(x - y) / den
                    if rel > max_rel:
                        max_rel, k = rel, t
                if max_rel > 1e-6:
                    conflicts.append({
                        "type": "value_across_sources", "item": name,
                        "source_a": sa.get("series_id"),
                        "value_a": "n=%d mean=%.6g 首=%s" % (
                            len(va), sum(va) / len(va), va[0]),
                        "source_b": sb.get("series_id"),
                        "value_b": "n=%d mean=%.6g 首=%s" % (
                            len(vb), sum(vb) / len(vb), vb[0]),
                        "criterion": "同名测度、等单位、等长逐点对比，最大相对差 %.2g（第 %d 点：%s vs %s）> 1e-6" % (
                            max_rel, k, va[k], vb[k]),
                        "verdict": "同名读数跨来源数值不一致，需确认版本/口径",
                        "source_ref": "%s | %s" % (sa.get("source_ref"), sb.get("source_ref"))})
                else:
                    n_agree += 1

    # 3) 论文文本统计量 vs 数据同单位统计量
    stat_words = (("mean", ("均值", "平均", "mean", "average")),
                  ("max", ("最大值", "最大", "maximum", "peak", "峰值")),
                  ("min", ("最小值", "最小", "minimum")))
    time_units = {"min", "s", "h", "H", "ms", "hours", "hour", "day", "days"}
    n_paper = 0
    for p in (out.get("papers") or []):
        if not isinstance(p, dict):
            continue
        for f in (p.get("facts") or []):
            if n_paper >= 6 or len(conflicts) >= max_total:
                break
            if not isinstance(f, dict):
                continue
            fu = str(f.get("unit") or "")
            fv = f.get("value")
            if not fu or fu in time_units or not isinstance(fv, (int, float)):
                continue
            ctx = str(f.get("context") or "").lower()
            stat = None
            for k, ws in stat_words:
                if any(w in ctx for w in ws):
                    stat = k
                    break
            if not stat:
                continue
            for s in series:
                if str(s.get("unit") or "") != fu:
                    continue
                vals = [r.get("value") for r in (s.get("records") or [])
                        if isinstance(r, dict) and isinstance(r.get("value"), (int, float))]
                if len(vals) < 5:
                    continue
                sv = {"mean": sum(vals) / len(vals), "max": max(vals), "min": min(vals)}[stat]
                if sv == 0:
                    continue
                rel = abs(fv - sv) / abs(sv)
                if rel > 0.05:
                    conflicts.append({
                        "type": "paper_vs_data", "item": "%s 的%s（%s）" % (s.get("series_id"),
                                                                      _stat_label(stat), fu),
                        "source_a": "论文文本 %s" % (p.get("file") or ""),
                        "value_a": f.get("value"),
                        "source_b": "数据统计 %s" % s.get("series_id"),
                        "value_b": round(sv, 6),
                        "criterion": "论文上下文含「%s」词，数值与数据同单位序列%s相差 %.1f%% > 5%%" % (
                            _stat_label(stat), _stat_label(stat), rel * 100),
                        "verdict": "不一致（待核口径/版本/样本范围），未核清前两值不混用",
                        "source_ref": "%s | %s" % (p.get("file"), s.get("source_ref"))})
                    n_paper += 1
                    break
    return conflicts[:max_total], n_agree


def source_summary(out):
    tables = out.get("tables") or []
    papers = out.get("papers") or []
    matlab = out.get("matlab") or []
    shapes = {}
    for s in (out.get("series") or []):
        if isinstance(s, dict):
            k = str(s.get("shape") or "?")
            shapes[k] = shapes.get(k, 0) + 1
    return {
        "files": out.get("source_files") or [],
        "n_series": out.get("n_series"),
        "n_tables": len(tables),
        "sheets": ["%s#%s" % (t.get("file"), t.get("sheet")) for t in tables if isinstance(t, dict)][:60],
        "papers": [{"file": p.get("file"), "n_pages": p.get("n_pages"),
                    "n_chars": p.get("n_chars"), "n_facts": len(p.get("facts") or [])}
                   for p in papers if isinstance(p, dict)],
        "matlab": [{"file": m.get("file"), "n_series": m.get("n_series"),
                    "params": sorted((m.get("params") or {}).keys())[:12],
                    "calls": m.get("calls")} for m in matlab if isinstance(m, dict)],
        "shapes": shapes,
    }


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-root", default="/input")
        ap.add_argument("--out", default="/app/work/data.json")
        ap.add_argument("--result", default="")
        args = ap.parse_args()
    except (Exception, SystemExit):
        return 0

    problems, case = [], {}
    try:
        if os.path.exists(args.case):
            with open(args.case, "r", encoding="utf-8", errors="replace") as f:
                case = json.load(f)
        else:
            problems.append("case.json 不存在: %s" % args.case)
    except Exception as e:
        problems.append("case.json 读取失败: %s" % e)

    series = extract_case_embedded(case)
    tables, papers, matlab, flags, gaps = [], [], [], [], []
    files = scan_files(args.input_root, [args.case])
    for f in files:
        try:
            s, gap, extras = extract_file(f["path"], f["rel"], f["ext"],
                                          "file::" + f["rel"].split("/")[-1])
        except Exception as e:
            s, gap, extras = [], "提取异常: %s" % e, {}
        series.extend(s)
        tables.extend(extras.get("tables") or [])
        flags.extend(extras.get("flags") or [])
        if extras.get("paper"):
            papers.append(extras["paper"])
        if extras.get("matlab"):
            matlab.append(extras["matlab"])
        if gap:
            gaps.append({"file": f["rel"], "note": gap})

    out = {
        "schema": "data/extract@3",
        "case_id": str(case.get("case_id") or "unknown") if isinstance(case, dict) else "unknown",
        "series": series,
        "n_series": len(series),
        "tables": tables,
        "papers": papers,
        "matlab": matlab,
        "flags": flags,
        "material_gaps": gaps,
        "source_files": [f["rel"] for f in files],
        "warnings": problems,
    }
    try:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("data.json 写出失败: %s" % e)

    # 可选：把缺口 / 数据标记 / 多来源冲突同步进 result.json（仅这些键归本脚本）
    n_conf, n_agree = 0, 0
    if args.result and os.path.exists(args.result):
        try:
            with open(args.result, "r", encoding="utf-8") as f:
                res = json.load(f)
            if not isinstance(res, dict):
                res = {}
            if not isinstance(res.get("result"), dict):
                res["result"] = {}
            inner = res["result"]
            conflicts, n_agree = build_conflicts(out)
            n_conf = len(conflicts)
            inner["material_gaps"] = gaps
            inner["data_flags"] = {
                "n_flags": len(flags),
                "unit_conflict": [x for x in flags if isinstance(x, dict) and x.get("type") == "unit_conflict"],
                "series_truncated": [x for x in flags if isinstance(x, dict) and x.get("type") == "series_truncated"],
                "other": [x for x in flags if isinstance(x, dict)
                          and x.get("type") not in ("unit_conflict", "series_truncated")],
            }
            inner["conflicts"] = conflicts
            inner["source_summary"] = source_summary(out)
            # 缺口/冲突同步进顶层 uncertainties（只补不删，不覆盖人工已写内容）
            unc = res.get("uncertainties")
            if not isinstance(unc, dict):
                unc = {}
                res["uncertainties"] = unc
            if isinstance(unc, dict):
                if conflicts:
                    unc["conflicts"] = conflicts
                if gaps:
                    lst = unc.get("unverifiable") if isinstance(unc.get("unverifiable"), list) else []
                    for gp in gaps:
                        mark = "材料缺口：%s — %s" % (gp.get("file"), gp.get("note"))
                        if not any(isinstance(x, str) and str(gp.get("file")) in x for x in lst):
                            lst.append(mark)
                    unc["unverifiable"] = lst
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        except Exception as e:
            problems.append("回写 result 失败: %s" % e)

    print("[data_extract] case_id=%s | series=%d | files=%d | tables=%d | papers=%d | matlab=%d | flags=%d | gaps=%d | conflicts=%d"
          % (out["case_id"], len(series), len(files), len(tables), len(papers),
             len(matlab), len(flags), len(gaps), n_conf))
    for p in problems:
        print("  WARN: %s" % p)
    print("[data_extract] 已写: %s" % args.out)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[data_extract] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
