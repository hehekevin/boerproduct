#!/usr/bin/env python3
"""data_extract.py — 数据提取与标准化（exp-result-anomaly v2，管道入口）。

只做一件事：把 /input/case.json 里的内嵌数值或 /input 下的实际文件
（CSV / TSV / 纯文本表格 / JSON / XLSX（zip+xml，保守解析）），
统一转成 /app/work/data.json 的标准结构：

  {"series": [
     {"series_id", "unit", "dimension", "source_ref", "records": [
        {"value": <number>, "sample"/"batch"/"channel"/"well"/"time": ...} ]}
  ]}

后续 trend_stats / anomaly_detect / cause_rank / recheck_followup 全部只消费这个
统一结构，避免各脚本各自猜输入形态（这是"过程可复算"的基础）。

三级容错，退出码恒为 0：任何一级失败都降级产出（至少保留骨架信息），绝不 crash。
不依据标签假设内容——以实际文件内容为准；读不了的文件登记为 material_gap。

用法：
    python3 data_extract.py --case /input/case.json --input-root /input \
        --out /app/work/data.json [--ignore-errors]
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
import xml.etree.ElementTree as ET

DATA_KEYS = ("datasets", "series", "traces", "records", "data", "tables",
             "results", "experiments", "materials", "readings", "curves")
VALUE_KEYS = ("values", "readings", "points", "measurements", "series", "data",
              "traces", "records", "results", "curves", "intensities", "absorbances")
NUM_FIELD_KEYS = ("value", "reading", "y", "result", "measurement", "value_num",
                  "intensity", "absorbance", "concentration", "strength")
DIM_FIELD_KEYS = ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
                  "well", "well_id", "time", "time_point", "point", "index", "replicate")


def _fnum(x):
    try:
        if isinstance(x, bool):
            return None
        return float(x)
    except Exception:
        return None


def _is_num_str(s):
    return bool(re.match(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$", s.strip()))


def _dim_from_headers(headers):
    """从表头识别维度列，返回 {列下标: 维度键}。"""
    mapping = {}
    for i, h in enumerate(headers):
        hl = re.sub(r"[^a-zA-Z]", "", str(h) or "").lower()
        if hl in ("sample", "sampleid", "id"):
            mapping[i] = "sample"
        elif hl in ("batch", "batchid"):
            mapping[i] = "batch"
        elif hl in ("channel", "channelid", "ch"):
            mapping[i] = "channel"
        elif hl in ("well", "wellid"):
            mapping[i] = "well"
        elif hl in ("time", "timepoint", "point", "t"):
            mapping[i] = "time"
        elif "replicate" in hl or hl == "rep":
            mapping[i] = "replicate"
    return mapping


def _extract_from_tabular(text, series_id, source_ref):
    """从 CSV/TSV/空格分隔文本提取数值序列（含维度列）。"""
    text = text.strip()
    if not text:
        return [], "空文本"
    # 探测分隔符
    sample_line = text.splitlines()[0]
    delim = None
    if "\t" in sample_line:
        delim = "\t"
    elif "," in sample_line:
        delim = ","
    elif ";" in sample_line:
        delim = ";"
    rows = []
    if delim:
        try:
            reader = csv.reader(io.StringIO(text), delimiter=delim)
            for r in reader:
                rows.append([c.strip() for c in r])
        except Exception:
            rows = [ln.split(delim) for ln in text.splitlines()]
    else:
        # 空格分隔
        rows = [re.split(r"\s+", ln.strip()) for ln in text.splitlines() if ln.strip()]

    if not rows:
        return [], "无行"
    # 判断是否有表头：第一行若含非数值且后续行含数值列，则视为表头
    header = rows[0]
    header_is_labels = not all(_is_num_str(c) for c in header if c != "")
    dim_cols = {}
    if header_is_labels:
        dim_cols = _dim_from_headers(header)
        data_rows = rows[1:]
    else:
        data_rows = rows

    # 找数值列：优先所有列，取每行能解析为数值的列构成 records
    records = []
    for ri, r in enumerate(data_rows):
        if not r:
            continue
        # 维度值取表头映射列
        dim_meta = {}
        for ci, dk in dim_cols.items():
            if ci < len(r) and r[ci] != "":
                dim_meta[dk] = r[ci]
        # 数值列：取第一/全部数值列
        num_found = False
        for ci, cell in enumerate(r):
            if ci in dim_cols:
                continue
            f = _fnum(cell) if cell != "" else None
            if f is not None:
                rec = {"idx": len(records), **dim_meta}
                rec["value"] = f
                records.append(rec)
                num_found = True
                break  # 每行只取第一个数值（主读数列）
        if not num_found and dim_meta:
            # 纯维度行，跳过
            continue
    return records, ""


def _extract_from_xlsx(path, series_id, source_ref):
    """纯标准库保守解析 xlsx：读 sharedStrings + 第一个 worksheet 的数值。"""
    records = []
    try:
        with zipfile.ZipFile(path) as z:
            # shared strings
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                try:
                    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                    for si in root.findall("m:si", ns):
                        txt = "".join(t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                        shared.append(txt)
                except Exception:
                    shared = []
            # sheet1
            sheet_path = None
            for n in z.namelist():
                if re.match(r"xl/worksheets/sheet1\.xml$", n):
                    sheet_path = n
                    break
            if not sheet_path:
                return [], "xlsx 无 sheet1.xml"
            sroot = ET.fromstring(z.read(sheet_path))
            ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            rows = sroot.findall(".//{%s}row" % ns)
            header_texts = []
            first = True
            for r in rows[:2000]:
                cells = r.findall("{%s}c" % ns)
                row_vals = []
                for c in cells:
                    t = c.get("t")
                    v = c.find("{%s}v" % ns)
                    val = None
                    if v is not None and v.text is not None:
                        if t == "s":
                            idx = int(v.text)
                            val = shared[idx] if idx < len(shared) else v.text
                        elif t == "b":
                            val = "1" if v.text == "1" else "0"
                        else:
                            val = v.text
                    row_vals.append(val if val is not None else "")
                # 简化：每行取第一个数值单元格作为读数，若该行有维度表头则后续行映射
                if first:
                    header_texts = [str(x) for x in row_vals]
                    first = False
                    continue
                f = None
                for cell in row_vals:
                    f = _fnum(cell)
                    if f is not None:
                        break
                if f is not None:
                    records.append({"idx": len(records), "value": f})
            # 表头维度映射（若表头有 sample/batch 等）
            dim_cols = _dim_from_headers(header_texts)
            return records, ""
    except Exception as e:
        return [], "xlsx 解析失败: %s" % e


def extract_case_embedded(case):
    """从 case.json 内嵌键提取 series。"""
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
                            for j, item in enumerate(arr):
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
                                       "source_ref": "%s[%d]" % (key, i), "records": records})
                elif isinstance(e, (int, float)):
                    series.append({"series_id": "%s[%d]" % (key, i), "unit": None,
                                   "dimension": "时间点", "source_ref": "%s[%d]" % (key, i),
                                   "records": [{"idx": 0, "value": float(e)}]})
    return series


def scan_files(input_root):
    """扫描 /input 下文件，返回 [{path, rel, ext}]。"""
    files = []
    if not input_root or not os.path.isdir(input_root):
        return files
    for dirpath, _dirs, filenames in os.walk(input_root):
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, input_root).replace("\\", "/")
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".csv", ".tsv", ".txt", ".json", ".xlsx", ".dat", ".tab"):
                files.append({"path": p, "rel": rel, "ext": ext})
    return files


def extract_file(path, rel, ext, series_base):
    """从单个文件提取 series，返回 (series_list, gap_note)。"""
    series = []
    gap = ""
    try:
        if ext in (".json",):
            with open(path, encoding="utf-8", errors="replace") as f:
                data = json.load(f)
            # 递归找数值数组
            def walk(o, trail):
                if isinstance(o, dict):
                    # 若 dict 有 values/records/... 数值键
                    for vk in ("values", "records", "data", "readings", "points", "series"):
                        arr = o.get(vk)
                        if isinstance(arr, list) and any(_fnum(x) is not None for x in arr if not isinstance(x, dict)):
                            recs = []
                            for j, item in enumerate(arr):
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
                                series.append({"series_id": "%s::%s[%s]" % (series_base, trail, vk),
                                               "unit": o.get("unit"), "dimension": str(o.get("dimension") or "时间点"),
                                               "source_ref": rel, "records": recs})
                    for k, vv in o.items():
                        if k in ("values", "records", "data", "readings", "points", "series"):
                            continue
                        walk(vv, k if not trail else trail + "." + k)
                elif isinstance(o, list):
                    # 顶层数值数组
                    if all(_fnum(x) is not None for x in o) and len(o) >= 2:
                        recs = [{"idx": j, "value": float(x)} for j, x in enumerate(o) if _fnum(x) is not None]
                        if recs:
                            series.append({"series_id": "%s::%s" % (series_base, trail),
                                           "unit": None, "dimension": "时间点", "source_ref": rel, "records": recs})
            walk(data, "")
        elif ext in (".csv", ".tsv", ".txt", ".dat", ".tab"):
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if not text.strip():
                return series, "空文件"
            # 若文本整体是 JSON（被人存成 txt），尝试 JSON
            stripped = text.strip()
            if stripped[:1] in "[{":
                try:
                    data = json.loads(stripped)
                    tmp_series, _ = _json_series(data, series_base, rel)
                    series.extend(tmp_series)
                    return series, ""
                except Exception:
                    pass
            records, note = _extract_from_tabular(text, series_base, rel)
            if records:
                series.append({"series_id": series_base, "unit": None, "dimension": "时间点",
                               "source_ref": rel, "records": records})
            else:
                gap = note or "未提取到数值"
        elif ext == ".xlsx":
            records, note = _extract_from_xlsx(path, series_base, rel)
            if records:
                series.append({"series_id": series_base, "unit": None, "dimension": "时间点",
                               "source_ref": rel, "records": records})
            else:
                gap = note or "xlsx 无数值"
    except Exception as e:
        gap = "读取失败: %s" % e
    return series, gap


def _json_series(data, series_base, rel):
    series = []
    def walk(o, trail):
        if isinstance(o, dict):
            for vk in ("values", "records", "data", "readings", "points", "series", "measurements"):
                arr = o.get(vk)
                if isinstance(arr, list):
                    recs = []
                    for j, item in enumerate(arr):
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
                        series.append({"series_id": "%s::%s[%s]" % (series_base, trail, vk),
                                       "unit": o.get("unit"), "dimension": str(o.get("dimension") or "时间点"),
                                       "source_ref": rel, "records": recs})
            for k, v in o.items():
                if k in ("values", "records", "data", "readings", "points", "series", "measurements"):
                    continue
                walk(v, k if not trail else trail + "." + k)
        elif isinstance(o, list):
            if len(o) >= 2 and all(_fnum(x) is not None for x in o):
                recs = [{"idx": j, "value": float(x)} for j, x in enumerate(o)]
                series.append({"series_id": "%s::%s" % (series_base, trail),
                               "unit": None, "dimension": "时间点", "source_ref": rel, "records": recs})
    walk(data, "")
    return series, ""


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-root", default="/input")
        ap.add_argument("--out", default="/app/work/data.json")
        args = ap.parse_args()
    except Exception:
        return 0

    problems = []
    case = {}
    try:
        if os.path.exists(args.case):
            with open(args.case, "r", encoding="utf-8", errors="replace") as f:
                case = json.load(f)
        else:
            problems.append("case.json 不存在: %s" % args.case)
    except Exception as e:
        problems.append("case.json 读取失败: %s" % e)

    series = extract_case_embedded(case)

    # 扫描实际文件
    material_gaps = []
    files = scan_files(args.input_root)
    for f in files:
        s, gap = extract_file(f["path"], f["rel"], f["ext"], "file::" + f["rel"].split("/")[-1])
        series.extend(s)
        if gap:
            material_gaps.append({"file": f["rel"], "note": gap})

    out = {
        "schema": "data/extract@1",
        "case_id": str(case.get("case_id") or "unknown") if isinstance(case, dict) else "unknown",
        "series": series,
        "n_series": len(series),
        "material_gaps": material_gaps,
        "warnings": problems,
    }
    try:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("data.json 写出失败: %s" % e)

    print("[data_extract] case_id=%s | series=%d | files=%d | gaps=%d"
          % (out["case_id"], len(series), len(files), len(material_gaps)))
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