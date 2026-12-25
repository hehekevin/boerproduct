#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rules.py — Step 1：逐列声明「单位 / 类型 / QC 上下限 / 缺失标记 / 去重主键」规则。

规则来源优先级：extra_rules(工单补充) > 数据字典/字段规则(case.json 结构化) > 列名表头单位
> 单元格自带单位字面量（仅取单位不改数）> 未声明（写 gaps，不猜）。
产出 /app/work/rules.json 与 result.json 的 result.rules。退出码恒 0。

键归属：result.rules。
用法：
  python3 rules.py --intake /app/work/intake.json --case /input/case.json \
      --out /app/work/rules.json --result /app/output/result.json [--extra extra_rules.json]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

# ---------------------------------------------------------------- 单位表
# (family, canonical_symbol, factor_to_canonical, offset_to_canonical)
UNITS_CASE = {
    "M": ("molar", "mol/L", 1.0, 0.0),
    "mM": ("molar", "mol/L", 1e-3, 0.0),
    "uM": ("molar", "mol/L", 1e-6, 0.0),
    "nM": ("molar", "mol/L", 1e-9, 0.0),
    "pM": ("molar", "mol/L", 1e-12, 0.0),
    "\u00b0C": ("temperature", "\u00b0C", 1.0, 0.0),
    "\u00b0F": ("temperature", "\u00b0C", 5.0 / 9.0, -160.0 / 9.0),
}
UNITS_LOWER = {
    # 质量浓度 -> mg/L
    "mg/l": ("mass_conc", "mg/L", 1.0, 0.0), "g/l": ("mass_conc", "mg/L", 1000.0, 0.0),
    "ug/l": ("mass_conc", "mg/L", 0.001, 0.0), "ng/l": ("mass_conc", "mg/L", 1e-6, 0.0),
    "ug/ml": ("mass_conc", "mg/L", 1.0, 0.0), "mcg/ml": ("mass_conc", "mg/L", 1.0, 0.0),
    "ng/ml": ("mass_conc", "mg/L", 0.001, 0.0), "mg/ml": ("mass_conc", "mg/L", 1000.0, 0.0),
    "g/ml": ("mass_conc", "mg/L", 1e6, 0.0), "ug/dl": ("mass_conc", "mg/L", 0.01, 0.0),
    "mg/dl": ("mass_conc", "mg/L", 10.0, 0.0), "ppm": ("mass_conc", "mg/L", 1.0, 0.0),
    "ppb": ("mass_conc", "mg/L", 0.001, 0.0), "ng/ul": ("mass_conc", "mg/L", 1.0, 0.0),
    "ug/ul": ("mass_conc", "mg/L", 1000.0, 0.0), "mg/ul": ("mass_conc", "mg/L", 1e6, 0.0),
    # 质量 -> g
    "ng": ("mass", "g", 1e-9, 0.0), "ug": ("mass", "g", 1e-6, 0.0), "mcg": ("mass", "g", 1e-6, 0.0),
    "mg": ("mass", "g", 1e-3, 0.0), "g": ("mass", "g", 1.0, 0.0), "kg": ("mass", "g", 1000.0, 0.0),
    # 体积 -> L
    "nl": ("volume", "L", 1e-9, 0.0), "ul": ("volume", "L", 1e-6, 0.0), "ml": ("volume", "L", 1e-3, 0.0),
    "dl": ("volume", "L", 0.1, 0.0), "l": ("volume", "L", 1.0, 0.0),
    # 长度 -> m
    "nm": ("length", "m", 1e-9, 0.0), "um": ("length", "m", 1e-6, 0.0), "mm": ("length", "m", 1e-3, 0.0),
    "cm": ("length", "m", 1e-2, 0.0), "dm": ("length", "m", 0.1, 0.0), "m": ("length", "m", 1.0, 0.0),
    "km": ("length", "m", 1000.0, 0.0),
    # 时间 -> s
    "ms": ("time", "s", 1e-3, 0.0), "s": ("time", "s", 1.0, 0.0), "sec": ("time", "s", 1.0, 0.0),
    "min": ("time", "s", 60.0, 0.0), "h": ("time", "s", 3600.0, 0.0), "hr": ("time", "s", 3600.0, 0.0),
    "d": ("time", "s", 86400.0, 0.0), "day": ("time", "s", 86400.0, 0.0),
    # 压力 -> Pa
    "pa": ("pressure", "Pa", 1.0, 0.0), "kpa": ("pressure", "Pa", 1e3, 0.0), "mpa": ("pressure", "Pa", 1e6, 0.0),
    "bar": ("pressure", "Pa", 1e5, 0.0), "mbar": ("pressure", "Pa", 100.0, 0.0),
    "mmhg": ("pressure", "Pa", 133.322387415, 0.0), "atm": ("pressure", "Pa", 101325.0, 0.0),
    # 能量 -> J
    "j": ("energy", "J", 1.0, 0.0), "kj": ("energy", "J", 1e3, 0.0), "kcal": ("energy", "J", 4184.0, 0.0),
    "cal": ("energy", "J", 4.184, 0.0),
    # 比例 / 温度
    "%": ("percent", "%", 1.0, 0.0), "percent": ("percent", "%", 1.0, 0.0),
    "k": ("temperature", "\u00b0C", 1.0, -273.15),
}
ZH_UNITS = {
    "毫克/升": "mg/L", "克/升": "g/L", "微克/升": "ug/L", "微克/毫升": "ug/ml", "纳克/毫升": "ng/ml",
    "毫克/毫升": "mg/ml", "微升": "ul", "毫升": "ml", "升": "l", "微米": "um", "毫米": "mm",
    "厘米": "cm", "纳米": "nm", "米": "m", "千米": "km", "公里": "km", "微克": "ug", "毫克": "mg",
    "克": "g", "千克": "kg", "公斤": "kg", "分钟": "min", "小时": "h", "秒": "s", "天": "d",
    "摄氏度": "\u00b0C", "千帕": "kPa", "兆帕": "MPa", "帕": "Pa", "毫摩尔/升": "mmol/L",
    "微摩尔/升": "umol/L", "纳摩尔/升": "nmol/L", "摩尔/升": "mol/L", "百分比": "%", "千卡": "kcal",
    "千焦": "kJ",
}

DEFAULT_MISSING = {
    "text_markers": ["", "na", "n/a", "nan", "null", "none", "-", "--", "\u2014", "\u2013", "?", "missing", "\u2014\u2014", "missing_value"],
    "coded_sentinels": ["-999", "-9999", "-999.0"],
    "not_detected": ["nd", "n.d.", "n.d", "\u672a\u68c0\u51fa", "\u672a\u68c0\u6d4b", "not detected", "notdetected", "nd."],
    "below_detection_prefix": ["<", "\uff1c", "\u2264"],
}
DATE_RE = re.compile(r"^(\d{4})[-/.\u5e74](\d{1,2})[-/.\u6708](\d{1,2})\u65e5?$")


def nfkc(s):
    return unicodedata.normalize("NFKC", "" if s is None else str(s))


def mk(s):
    """匹配键：只留字母/数字/CJK，用于列名↔字典条目对齐。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", nfkc(s).lower())


def lookup_unit(tok):
    """把单位字面量解析成 {raw, family, symbol, factor, offset}；认不出返回 None。"""
    if tok is None:
        return None
    raw = str(tok).strip()
    if not raw:
        return None
    t0 = nfkc(raw).strip()
    t0 = t0.replace("\u03bc", "u").replace("\u00b5", "u").replace("\u337b", "mm")
    if t0 in ZH_UNITS:
        t0 = ZH_UNITS[t0]
    # superscript -1 notation: "mg L-1" / "mg·L⁻¹" / "mg L^-1"
    t1 = re.sub(r"\s+", "", t0)
    t1 = re.sub(r"([A-Za-z]+)[\u00b7\u22c5]?(?:\^?[-\u2212]1|\u207b\u00b9)$", r"/\1", t1)
    for cand in (t0, t1):
        if cand in UNITS_CASE:
            fam, sym, fac, off = UNITS_CASE[cand]
            return {"raw": raw, "family": fam, "symbol": sym, "factor": fac, "offset": off}
        lo = cand.lower()
        if lo in UNITS_LOWER and cand not in UNITS_CASE:
            fam, sym, fac, off = UNITS_LOWER[lo]
            return {"raw": raw, "family": fam, "symbol": sym, "factor": fac, "offset": off}
    return None


BRACKET_RE = re.compile(r"[\(\uff08\[\u3010]\s*([^\)\uff09\]\u3011]{1,24})\s*[\)\uff09\]\u3011]")
SUFFIX_UNIT_RE = re.compile(r"(?:^|[\s_])([A-Za-z\u00b5\u03bc\u00b0%\u2103][A-Za-z\u00b5\u03bc0-9\u00b0%/\^\u00b7\-]{0,12})$")


def parse_header_unit(col_raw):
    """从列名抽取单位：括号内 / 尾部 token / 中文单位后缀。返回 (base_name, unit_info, how)。"""
    c = nfkc(col_raw).strip()
    m = BRACKET_RE.search(c)
    if m:
        u = lookup_unit(m.group(1).strip())
        if u:
            base = (c[:m.start()] + " " + c[m.end():]).strip(" _-")
            return (base or c), u, "header_bracket"
    for zh in sorted(ZH_UNITS.keys(), key=len, reverse=True):
        if c.endswith(zh) and len(c) > len(zh):
            u = lookup_unit(ZH_UNITS[zh])
            if u:
                return c[: -len(zh)].strip(" _-"), u, "header_zh_suffix"
    m = SUFFIX_UNIT_RE.search(c)
    if m:
        u = lookup_unit(m.group(1))
        if u and m.start() > 0:
            return c[: m.start()].strip(" _-"), u, "header_suffix"
    return c, None, "none"


NUM_CORE = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUM_FULL = re.compile(r"^" + NUM_CORE + r"$")
THOUSANDS = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
RANGE_RE = re.compile(r"^(" + NUM_CORE + r")\s*(?:-|\u2013|\u2014|~|\uff5e|\u81f3|\u5230)\s*(" + NUM_CORE + r")$")


def prepare_num_token(s):
    t = nfkc(s).strip()
    for a, b in (("\u2212", "-"), ("\u2013", "-"), ("\u2014", "-"), ("\u2011", "-"), ("\ufe63", "-"), ("\uff0d", "-")):
        t = t.replace(a, b)
    t = t.replace("\u00a0", " ").replace(" ", "")
    if THOUSANDS.match(t):
        t = t.replace(",", "")
    t = re.sub(r"[x\u00d7X*]\s*10\s*\^", "e", t)
    return t


def probe_numeric(s, unit_cb=None):
    """判断一个单元格字面量是否数值型（允许 ±、范围、< 前缀、自带单位）。"""
    t = prepare_num_token(s)
    if not t:
        return False
    if NUM_FULL.match(t) or THOUSANDS.match(nfkc(s).strip()):
        return True
    if t[0] in "<\uff1c\u2264>":
        return probe_numeric(t[1:], unit_cb)
    if "\u00b1" in t or "+/-" in t:
        parts = re.split(r"\u00b1|\+/-", t, maxsplit=1)
        return probe_numeric(parts[0], unit_cb) and probe_numeric(parts[1], unit_cb)
    m = RANGE_RE.match(t)
    if m:
        return True
    m = re.match(r"^(" + NUM_CORE + r")(.+)$", t)
    if m and unit_cb is not None:
        return unit_cb(m.group(2)) is not None
    return False


def probe_date(s):
    return bool(DATE_RE.match(nfkc(s).strip()))


# ---------------------------------------------------------------- 字典/规则抽取
NAME_KEYS = {"metric", "field", "column", "variable", "\u5b57\u6bb5", "\u6307\u6807", "\u5217\u540d", "\u53d8\u91cf", "name"}
UNIT_KEYS = {"unit", "units", "\u5355\u4f4d", "expected_unit", "target_unit", "unit_expected"}
RANGE_KEYS = {"range", "valid_range", "qc_range", "bounds", "limits", "allowed", "valid", "allowed_range", "\u8303\u56f4", "\u6709\u6548\u8303\u56f4", "\u7269\u7406\u8303\u56f4", "\u5141\u8bb8\u8303\u56f4", "qc_bounds"}
MIN_KEYS = {"min", "minimum", "lower", "low", "min_value", "\u4e0b\u9650", "\u6700\u5c0f\u503c"}
MAX_KEYS = {"max", "maximum", "upper", "high", "max_value", "\u4e0a\u9650", "\u6700\u5927\u503c"}
ALIAS_KEYS = {"aliases", "alias", "synonyms", "aka", "\u522b\u540d", "\u540c\u4e49\u8bcd"}
DESC_KEYS = {"description", "desc", "definition", "note", "meaning", "\u8bf4\u660e", "\u5b9a\u4e49"}
DICT_CONTAINER = {"dictionary", "data_dictionary", "field_dictionary", "data_dict", "schema", "\u6570\u636e\u5b57\u5178", "fields", "variables", "metrics", "columns"}
RULE_CONTAINER = {"rules", "qc_rules", "unit_rules", "field_rules", "metric_rules", "unit_map", "unit_map_rules"}
KEYFIELD_KEYS = {"key_fields", "primary_key", "unique_key", "dedup_key", "key_columns", "\u4e3b\u952e", "\u53bb\u91cd\u952e", "\u552f\u4e00\u952e"}


def norm_key(k):
    return re.sub(r"[\s\-]+", "_", str(k).strip().lower())


def collect_rules(case):
    """从 case.json 递归抽字段规则条目。返回 (entries, key_fields, raw_hits)。"""
    entries, key_fields, hits = [], [], []

    def add_entry(name, obj, path, alias=None):
        if not isinstance(name, str) or not name.strip():
            return
        e = {"field": name.strip(), "aliases": list(alias or []), "source": path, "raw": {}}
        if isinstance(obj, dict):
            for k, v in obj.items():
                nk = norm_key(k)
                if nk in UNIT_KEYS and isinstance(v, str):
                    e["unit"] = v
                elif nk in RANGE_KEYS:
                    vals = parse_bound_value(v)
                    if vals:
                        e.update(vals)
                elif nk in MIN_KEYS and is_num(v):
                    e["min"] = float(v)
                elif nk in MAX_KEYS and is_num(v):
                    e["max"] = float(v)
                elif nk in ALIAS_KEYS and isinstance(v, list):
                    e["aliases"] = [str(x) for x in v]
                elif nk in DESC_KEYS and isinstance(v, str):
                    e["description"] = v[:300]
                if "unit" in nk and isinstance(v, str) and "unit" not in e and "range" not in nk:
                    e["unit"] = v
        elif isinstance(obj, str):
            e["unit"] = obj
        entries.append(e)

    def parse_rule_dict(obj, path):
        if isinstance(obj, dict):
            nk_set = {norm_key(k) for k in obj.keys()}
            if nk_set & {"min", "max", "lower", "upper", "low", "high", "range", "valid_range", "bounds", "limits"}:
                return parse_bound_value(obj) or {}
            if "unit" in nk_set:
                for k, v in obj.items():
                    if norm_key(k) in UNIT_KEYS and isinstance(v, str):
                        return {"_unit": v}
        return {}

    def parse_bound_value(v):
        out = {}
        if isinstance(v, list) and len(v) == 2 and all(is_num(x) for x in v):
            out["min"], out["max"] = float(v[0]), float(v[1])
        elif isinstance(v, str):
            m = re.match(r"^\s*(" + NUM_CORE + r")\s*(?:~|\uff5e|\u81f3|\u5230|-|\u2013|,)\s*(" + NUM_CORE + r")\s*$", v)
            if m:
                out["min"], out["max"] = float(m.group(1)), float(m.group(2))
        elif isinstance(v, dict):
            for k, vv in v.items():
                nk = norm_key(k)
                if nk in MIN_KEYS and is_num(vv):
                    out["min"] = float(vv)
                if nk in MAX_KEYS and is_num(vv):
                    out["max"] = float(vv)
                if nk in UNIT_KEYS and isinstance(vv, str):
                    out["bounds_unit"] = vv
        return out

    def walk(obj, path, depth, in_dict):
        if depth > 12:
            return
        if isinstance(obj, dict):
            keys = [str(k) for k in obj.keys()]
            nk_map = {norm_key(k): k for k in keys}
            # key_fields 声明
            for kk in list(KEYFIELD_KEYS):
                if kk in nk_map:
                    v = obj[nk_map[kk]]
                    if isinstance(v, str):
                        key_fields.append(v)
                    elif isinstance(v, list):
                        key_fields.extend([str(x) for x in v if isinstance(x, (str, int))])
            # 是否是字段规则条目
            has_name = any(k in nk_map for k in NAME_KEYS)
            has_rule = any(k in nk_map for k in (UNIT_KEYS | RANGE_KEYS | MIN_KEYS | MAX_KEYS | ALIAS_KEYS))
            name_val = None
            for k in ("metric", "field", "column", "variable", "\u5b57\u6bb5", "\u6307\u6807", "\u5217\u540d", "\u53d8\u91cf", "name"):
                if k in nk_map and isinstance(obj[nk_map[k]], (str, int)):
                    name_val = str(obj[nk_map[k]])
                    break
            if has_name and has_rule and name_val and not isinstance(obj.get("columns"), list):
                add_entry(name_val, obj, path)
                hits.append({"path": path, "field": name_val})
                return
            for k, v in obj.items():
                nk = norm_key(k)
                nxt = "%s.%s" % (path, k)
                if nk in (DICT_CONTAINER | RULE_CONTAINER):
                    if isinstance(v, dict):
                        for k2, v2 in v.items():
                            if isinstance(v2, (dict, str, list)):
                                if isinstance(v2, dict):
                                    add_entry(str(k2), v2, "%s.%s" % (nxt, k2))
                                    hits.append({"path": "%s.%s" % (nxt, k2), "field": str(k2)})
                                elif isinstance(v2, str):
                                    add_entry(str(k2), v2, "%s.%s" % (nxt, k2))
                                    hits.append({"path": "%s.%s" % (nxt, k2), "field": str(k2)})
                                elif isinstance(v2, list):
                                    add_entry(str(k2), {"min": v2[0], "max": v2[1]} if len(v2) == 2 and all(is_num(x) for x in v2) else {}, "%s.%s" % (nxt, k2))
                    elif isinstance(v, list):
                        for i, it in enumerate(v):
                            if isinstance(it, dict):
                                nm = None
                                for kk in ("metric", "field", "column", "variable", "name", "\u5b57\u6bb5", "\u6307\u6807"):
                                    for itk in it.keys():
                                        if norm_key(itk) == kk and isinstance(it[itk], (str, int)):
                                            nm = str(it[itk])
                                if nm:
                                    add_entry(nm, it, "%s[%d]" % (nxt, i))
                                    hits.append({"path": "%s[%d]" % (nxt, i), "field": nm})
                                else:
                                    walk(it, "%s[%d]" % (nxt, i), depth + 1, in_dict)
                    continue
                walk(v, nxt, depth + 1, in_dict or (nk in DICT_CONTAINER))
        elif isinstance(obj, list):
            for i, v in enumerate(obj[:80]):
                if isinstance(v, (dict, list)):
                    walk(v, "%s[%d]" % (path, i), depth + 1, in_dict)

    if isinstance(case, dict):
        walk(case, "$", 0, False)
    # 去重同名字段
    uniq, seen = [], set()
    for e in entries:
        key = (mk(e["field"]), round(e.get("min", -1e18), 6) if e.get("min") is not None else None,
               round(e.get("max", 1e18), 6) if e.get("max") is not None else None, (e.get("unit") or "").lower())
        if key in seen:
            continue
        seen.add(key)
        uniq.append(e)
    kf = []
    for x in key_fields:
        if x not in kf:
            kf.append(x)
    return uniq, kf, hits


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


BOUND_TEXT_RE = re.compile(
    r"([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff\-/]{1,24})\s*(?:\u8303\u56f4|\u5141\u8bb8\u8303\u56f4|\u6709\u6548\u8303\u56f4|\u7269\u7406\u8303\u56f4|range|valid)\s*[:\uff1a\u4e3a\u662f]?\s*\[?\s*(" + NUM_CORE + r")\s*(?:~|\uff5e|\u81f3|\u5230|\u2013|\u2014|\s-\s|\bto\b)\s*(" + NUM_CORE + r")")
UNIT_TEXT_RE = re.compile(
    r"(?:\u5b57\u6bb5|\u6307\u6807|\u5217)?\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff\-/]{1,24})\s*(?:\u7684)?(?:\u5355\u4f4d|unit)\s*[:\uff1a\u4e3a\u662f=]?\s*([A-Za-z\u00b5\u03bc\u00b0\u2103%/^]{1,10})")
SENTINEL_TEXT_RE = re.compile(r"(?:\u7f3a\u5931|missing|\u54e8\u5175|\u65e0\u6548)[^\n\u3002\uff1b;]{0,24}?(-\d{2,4}(?:\.\d+)?)")
KEYCOL_TEXT_RE = re.compile(r"(?:\u4e3b\u952e|\u53bb\u91cd\u952e|\u552f\u4e00\u952e|primary\s*key|unique\s*key|dedup(?:lication)?\s*key|\u6309)\s*[:\uff1a]?\s*[`\"']?([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff\-/]{1,24})")


def text_hints(workorder_text):
    """从工单/题面自由文本里抽补充线索（保守：只认能解析的）。"""
    out = {"bounds": [], "units": {}, "sentinels": [], "key_text": []}
    t = workorder_text or ""
    for m in BOUND_TEXT_RE.finditer(t):
        out["bounds"].append({"field": m.group(1), "min": float(m.group(2)), "max": float(m.group(3)), "source": "workorder_text"})
    for m in UNIT_TEXT_RE.finditer(t):
        u = lookup_unit(m.group(2))
        if u:
            out["units"][mk(m.group(1))] = {"field": m.group(1), "unit": m.group(2), "source": "workorder_text"}
    for m in SENTINEL_TEXT_RE.finditer(t):
        if m.group(1) not in out["sentinels"]:
            out["sentinels"].append(m.group(1))
    for m in KEYCOL_TEXT_RE.finditer(t):
        out["key_text"].append(m.group(1))
    return out


def sample_values(rows, ci, limit=300):
    vals = []
    for r in rows:
        if ci < len(r):
            s = (r[ci] or "").strip()
            if s:
                vals.append(s)
                if len(vals) >= limit:
                    break
    return vals


def is_missing_like(v, miss):
    """空白 / 文本缺失标记 / 未检出 / 低于或高于检出限写法（不含编码哨兵，哨兵仍算数值形态）。"""
    t = (v or "").strip()
    if t == "":
        return True
    low = t.lower()
    if low in (miss.get("text_markers") or []) or low in (miss.get("not_detected") or []):
        return True
    tt = prepare_num_token(t)
    if tt[:1] in ("<", "\uff1c", "\u2264", ">"):
        return True
    return False


def infer_type(vals, miss=None):
    """类型判定：缺失标记不计入分母（缺失多的列仍能正确判为 numeric/date）。"""
    if not vals:
        return "unknown", {"n_sampled": 0}
    miss = miss or DEFAULT_MISSING
    n = len(vals)
    valid = [v for v in vals if not is_missing_like(v, miss)]
    nv = len(valid)
    if nv == 0:
        return "unknown", {"n_sampled": n, "n_non_missing": 0}
    n_num = sum(1 for v in valid if probe_numeric(v, lookup_unit))
    n_date = sum(1 for v in valid if probe_date(v))
    if n_num / float(nv) >= 0.8:
        return "numeric", {"n_sampled": n, "n_non_missing": nv, "numeric_share": round(n_num / float(nv), 3)}
    if n_date / float(nv) >= 0.8:
        return "date", {"n_sampled": n, "n_non_missing": nv, "date_share": round(n_date / float(nv), 3)}
    return "text", {"n_sampled": n, "n_non_missing": nv, "numeric_share": round(n_num / float(nv), 3)}


def detect_cell_unit(vals):
    """数值列没有表头/字典单位时，看单元格字面量里最常见的单位。"""
    from collections import Counter
    cnt = Counter()
    for v in vals[:200]:
        t = prepare_num_token(v)
        if NUM_FULL.match(t):
            continue
        m = re.match(r"^(" + NUM_CORE + r")(.+)$", t)
        if m:
            u = lookup_unit(m.group(2))
            if u:
                cnt[u["symbol"]] += 1
    if cnt:
        top = cnt.most_common(1)[0][0]
        return lookup_unit(top), cnt
    return None, cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intake", default="/app/work/intake.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/work/rules.json")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--extra", default=None, help="工单补充规则 JSON")
    a = ap.parse_args()

    intake = C.read_json(a.intake, None) or {}
    case = C.read_json(a.case, None) or {}
    texts = C.read_json(os.path.join(os.path.dirname(os.path.abspath(a.intake)), "texts.json"), []) or []
    workorder_text = ""
    for t in texts:
        if t.get("path", "").lower().endswith(("task.md", ".md", ".txt")):
            workorder_text += "\n" + (t.get("text") or "")
    wo = workorder_text[:60000]

    entries, key_fields, hits = collect_rules(case)
    hints = text_hints(wo)
    # 文本线索引入条目（仅当字典没有同名字段时）
    existing = {mk(e["field"]) for e in entries}
    for b in hints["bounds"]:
        # 工单文本的界与字典条目按列名合并（字典给单位/别名，文本给上下限）
        entries.append({"field": b["field"], "min": b["min"], "max": b["max"], "source": "workorder_text:" + b["source"]})
    for k, u in hints["units"].items():
        if k not in existing:
            entries.append({"field": u["field"], "unit": u["unit"], "source": "workorder_text"})
            existing.add(k)
    if hints["key_text"]:
        for kf in hints["key_text"]:
            if kf not in key_fields:
                key_fields.append(kf)

    extra = C.read_json(a.extra, {}) if a.extra else {}
    if not isinstance(extra, dict):
        extra = {}
    ex_units = {mk(k): v for k, v in (extra.get("units") or {}).items()}
    ex_targets = {mk(k): v for k, v in (extra.get("target_units") or {}).items()}
    ex_bounds = {mk(k): v for k, v in (extra.get("bounds") or {}).items()}
    ex_key = [str(x) for x in (extra.get("key_columns") or [])]
    if ex_key:
        key_fields = ex_key + [k for k in key_fields if k not in ex_key]

    missing_defaults = dict(DEFAULT_MISSING)
    for s in list(explicit_sentinels := (extra.get("missing_sentinels") or [])):
        if str(s) not in missing_defaults["coded_sentinels"]:
            missing_defaults["coded_sentinels"].append(str(s))
    for s in (extra.get("missing_text") or []):
        if str(s).lower() not in missing_defaults["text_markers"]:
            missing_defaults["text_markers"].append(str(s).lower())
    for s in hints["sentinels"]:
        if s not in missing_defaults["coded_sentinels"]:
            missing_defaults["coded_sentinels"].append(s)

    gaps = []
    rules_tables = {}
    entry_used = set()
    for tbl in intake.get("tables", []):
        tid = tbl["table_id"]
        cols = tbl.get("columns") or []
        rows = tbl.get("rows") or []
        col_rules = {}
        matched_entries = set()
        for ci, col in enumerate(cols):
            base, hdr_unit, hdr_how = parse_header_unit(col)
            colkey = mk(col)
            basekey = mk(base)
            # 对齐字典条目（同名条目可能来自字典 + 工单文本，合并：单位/界/别名互补）
            entry = None
            matches = []
            for e in entries:
                keys = {mk(e["field"])} | {mk(x) for x in (e.get("aliases") or [])}
                if colkey in keys or basekey in keys:
                    matches.append(e)
            if not matches:
                for e in entries:
                    keys = [mk(e["field"])] + [mk(x) for x in (e.get("aliases") or [])]
                    if any(k and (k in colkey or colkey in k) and len(k) >= 2 for k in keys):
                        matches.append(e)
                        break
            if matches:
                entry = dict(matches[0])
                for m_ in matches[1:]:
                    for kk in ("unit", "min", "max", "bounds_unit"):
                        if entry.get(kk) in (None, "") and m_.get(kk) not in (None, ""):
                            entry[kk] = m_[kk]
                for m_ in matches:
                    matched_entries.add(id(m_))
                    entry_used.add(mk(m_["field"]))
            vals = sample_values(rows, ci)
            ctype, tinfo = infer_type(vals, missing_defaults)
            # 字典单位
            decl_u = lookup_unit(entry.get("unit")) if entry and entry.get("unit") else None
            if entry and entry.get("unit") and decl_u is None:
                gaps.append({"table_id": tid, "column": col, "kind": "dict_unit_unrecognized",
                             "detail": "字典单位 %r 不在换算表内，未采用" % entry.get("unit"), "source": entry.get("source")})
            if decl_u:
                # 字典单位是目标单位；表头自带同量纲单位时，表头单位是来源单位（需要换算）
                target_u = decl_u
                if hdr_unit and hdr_unit["family"] == decl_u["family"]:
                    source_u = hdr_unit
                    basis = "dictionary_target+header_source"
                else:
                    source_u = decl_u
                    basis = "dictionary"
            elif hdr_unit:
                target_u, source_u, basis = hdr_unit, hdr_unit, hdr_how
            else:
                target_u = source_u = None
                basis = "none"
            # 单元格单位字面量（数值列且无单位时）
            cell_unit_hit = None
            if ctype == "numeric" and target_u is None:
                cu, cnt = detect_cell_unit(vals)
                if cu:
                    target_u, source_u, basis = cu, cu, "cell_literals"
                    cell_unit_hit = dict(cnt)
            # extra 覆盖
            eu = ex_units.get(colkey)
            if eu:
                u = lookup_unit(eu)
                if u:
                    target_u, source_u, basis = u, u, "extra_rules"
                else:
                    gaps.append({"table_id": tid, "column": col, "kind": "extra_unit_unrecognized", "detail": str(eu)})
            et = ex_targets.get(colkey)
            if et:
                u = lookup_unit(et)
                if u:
                    target_u, basis = u, "extra_rules"
                    if source_u is None:
                        source_u = u
            # 字典给的 min/max
            bounds = None
            if entry and (entry.get("min") is not None or entry.get("max") is not None):
                bmin = entry.get("min")
                bmax = entry.get("max")
                bunit_txt = entry.get("bounds_unit") or entry.get("unit")
                bunit = lookup_unit(bunit_txt) if bunit_txt else None
                if bmin is not None or bmax is not None:
                    if bunit and target_u and bunit["family"] == target_u["family"]:
                        # 界换算到目标单位
                        def conv_b(x):
                            if x is None:
                                return None
                            # 从 bunit 到 family 规范量，再到 target
                            bfam = bunit["family"]
                            v = x * bunit["factor"] + bunit["offset"]
                            return round((v - target_u["offset"]) / target_u["factor"], 10)
                        bounds = {"min": conv_b(float(bmin)) if bmin is not None else None,
                                  "max": conv_b(float(bmax)) if bmax is not None else None,
                                  "unit": target_u["symbol"], "source": entry.get("source")}
                    elif bunit is None or (target_u is None):
                        bounds = {"min": float(bmin) if bmin is not None else None,
                                  "max": float(bmax) if bmax is not None else None,
                                  "unit": target_u["symbol"] if target_u else (bunit_txt or None),
                                  "source": entry.get("source")}
                    else:
                        gaps.append({"table_id": tid, "column": col, "kind": "bounds_unit_family_mismatch",
                                     "detail": "QC 界单位 %r 与列单位 %r 不同量纲，未采用界" % (bunit_txt, target_u["symbol"]),
                                     "source": entry.get("source")})
            eb = ex_bounds.get(colkey)
            if eb:
                if isinstance(eb, (list, tuple)) and len(eb) == 2:
                    eb = {"min": eb[0], "max": eb[1]}
                if isinstance(eb, dict):
                    bunit = lookup_unit(eb.get("unit")) if eb.get("unit") else None
                    if bunit and target_u and bunit["family"] != target_u["family"]:
                        gaps.append({"table_id": tid, "column": col, "kind": "extra_bounds_unit_mismatch", "detail": str(eb)})
                    else:
                        bmin, bmax = eb.get("min"), eb.get("max")
                        if bunit and target_u:
                            bmin = (float(bmin) * bunit["factor"] + bunit["offset"] - target_u["offset"]) / target_u["factor"] if bmin is not None else None
                            bmax = (float(bmax) * bunit["factor"] + bunit["offset"] - target_u["offset"]) / target_u["factor"] if bmax is not None else None
                        bounds = {"min": float(bmin) if bmin is not None else None,
                                  "max": float(bmax) if bmax is not None else None,
                                  "unit": target_u["symbol"] if target_u else (eb.get("unit") or None),
                                  "source": "extra_rules"}
            if ctype in ("numeric",) and target_u is None:
                gaps.append({"table_id": tid, "column": col, "kind": "unit_missing",
                             "detail": "数值列无单位（字典/表头/单元格都未声明），只做格式归一，不换算", "source": "header"})
            if ctype in ("numeric",) and bounds is None:
                gaps.append({"table_id": tid, "column": col, "kind": "qc_bounds_missing",
                             "detail": "该列无 QC 上下限声明，越界检查记 not_checked，不猜界", "source": "dictionary"})
            if ctype == "text" and (entry and (entry.get("min") is not None or entry.get("max") is not None)):
                gaps.append({"table_id": tid, "column": col, "kind": "bounds_on_text_column",
                             "detail": "列的观测值多为非数值，QC 界未应用", "source": entry.get("source")})
            if hdr_unit and decl_u and hdr_unit["family"] != decl_u["family"]:
                gaps.append({"table_id": tid, "column": col, "kind": "header_dict_unit_family_mismatch",
                             "detail": "表头单位 %s 与字典单位 %s 不同量纲，按字典单位处理" % (hdr_unit["raw"], decl_u["raw"]),
                             "source": entry.get("source")})
            col_rules[col] = {
                "name": col, "name_base": base, "type": ctype, "type_evidence": tinfo,
                "unit_raw_header": hdr_unit["raw"] if hdr_unit else None,
                "unit_header_symbol": hdr_unit["symbol"] if hdr_unit else None,
                "unit_declared": entry.get("unit") if entry else None,
                "source_unit": source_u["symbol"] if source_u else None,
                "target_unit": target_u["symbol"] if target_u else None,
                "family": target_u["family"] if target_u else None,
                "source_entry": source_u, "target_entry": target_u,
                "unit_basis": basis,
                "unit_source_quote": (entry.get("source") if entry and decl_u else None),
                "cell_unit_literals": cell_unit_hit,
                "bounds": bounds,
                "dict_entry_source": entry.get("source") if entry else None,
                "alias": entry.get("aliases") if entry else None,
            }
        # 主键列
        key_cols, key_source = [], "none"
        for kf in key_fields:
            kfk = mk(kf)
            for col in cols:
                if mk(col) == kfk or mk(parse_header_unit(col)[0]) == kfk:
                    if col not in key_cols:
                        key_cols.append(col)
                        key_source = "declared"
        if not key_cols:
            id_like = re.compile(r"(^|_)(id|code|no|num|sample|subject|patient|site|well|batch|time|date|key)(_|$)|编号|序号|样品|样本|日期|时间|批次|受试", re.I)
            for col in cols:
                if id_like.search(col):
                    key_cols.append(col)
            if key_cols:
                key_source = "inferred_id_like_name"
        if not key_cols:
            key_cols = list(cols)
            key_source = "all_columns(default exact-duplicate)"
        rules_tables[tid] = {
            "source": tbl.get("source", {}).get("path"),
            "columns": col_rules,
            "key_columns": key_cols,
            "key_source": key_source,
            "missing": {
                "text_markers": missing_defaults["text_markers"],
                "coded_sentinels": missing_defaults["coded_sentinels"],
                "not_detected": missing_defaults["not_detected"],
                "below_detection_prefix": missing_defaults["below_detection_prefix"],
                "source": "default+extra_rules+workorder_text",
            },
        }
    # 未被任何列用上的字典条目
    for e in entries:
        if mk(e["field"]) not in entry_used and id(e) not in matched_entries and mk(e["field"]) not in entry_used:
            gaps.append({"kind": "dictionary_entry_unmatched", "detail": "字典/规则条目 %r 未匹配到任何列，未应用" % e["field"],
                         "source": e.get("source")})

    rules = {
        "generated_at": C.now_iso(),
        "case_id": intake.get("case_id"),
        "tables": rules_tables,
        "dictionary_entries": entries,
        "key_fields_declared": key_fields,
        "extra_rules_applied": bool(extra),
        "workorder_hints": {"bounds": len(hints["bounds"]), "units": len(hints["units"]),
                            "sentinels": hints["sentinels"], "key_text": hints["key_text"]},
        "gaps": gaps,
    }
    C.write_json(a.out, rules)

    res = C.load_result(a.result)
    res.setdefault("result", {})
    res["result"]["rules"] = {
        "tables": {tid: {
            "columns": {c: {k: v for k, v in r.items() if k not in ("source_entry", "target_entry")} for c, r in t["columns"].items()},
            "key_columns": t["key_columns"], "key_source": t["key_source"],
        } for tid, t in rules_tables.items()},
        "dictionary_entries_found": len(entries),
        "gaps": gaps,
    }
    C.add_changelog(res, "rules", "declared rules for %d table(s); gaps=%d" % (len(rules_tables), len(gaps)))
    C.write_json(a.result, res)
    C.print_json({"stage": "rules", "tables": list(rules_tables.keys()), "gaps": len(gaps),
                  "gap_kinds": sorted(set(g["kind"] for g in gaps)),
                  "key_columns": {tid: t["key_columns"] for tid, t in rules_tables.items()}})


if __name__ == "__main__":
    C.run_safe(main)
