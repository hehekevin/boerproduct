#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_alignment.py — 文献翻译译文机械核验器（academic-paper-translate v3）。

纯 Python 标准库，零第三方依赖。**任何路径退出码恒 0**（结论看 verdict；
仅 `--strict-exit` 可选让 verdict=fail 时返回 1）。

C1–C11 机械核验（逐项输出 {id,item,expected,applied,match,note}）：
  C1 alignment        段号唯一、正文 P 连续无缺号、TGT 非空或标 [!UNTRANSLATED]
  C2 structure        单元头(id|location|kind) 完备、SRC 非空、含单元数>0
  C3 terminology      locked 术语：SRC 含 term_en 的单元 TGT 必含 term_zh；禁用变体扫描；算一致率
  C4 glossary_selfcheck 术语表自洽：locked 必有译名、term_en 不重复、变体不含译名本身
  C5 numbers          SRC 数字（小数/百分数）在 TGT 中逐一保留
  C6 units            SRC 数字后的单位符号（% °C mg mL mS/cm …）在 TGT 中保留
  C7 crossrefs        Fig./Table/Eq./Section/Ref. 交叉引用在 TGT 中有对应标签（图/表/式/节/文献）
  C8 negation_hedge   否定（not/no/never/without/fail to…）与限定（only/at least/up to/may…）在 TGT 有中文对应词
  C9 placeholders     ⟪…⟫ 占位符残留（TGT 出现而 SRC 不存在）+ [!UNCLEAR]/[!UNTRANSLATED] 计数
  C10 markers         TGT 中 [!UNCLEAR]/[!UNTRANSLATED]/[指代: …] 标记必须在 result.uncertainty 登记
  C11 result_contract 契约字段齐全、case_id/status 合法、stats 与双语文件复算一致、
                      verification 自述布尔/计数不得与实际核验结果矛盾（诚实性）

用法：
  python verify_alignment.py --bilingual OUT/bilingual.md --glossary OUT/glossary.csv \
      --result OUT/result.json [--case /input/case.json] [--json] [--out report.json]
      [--emit-into] [--sync-booleans] [--ablate all] [--strict-exit]
  --mode segment|glossary|numbers|placeholders|result  仅跑单个分组
"""
import argparse
import csv
import json
import os
import re
import sys
import traceback

VALIDATOR = "academic-paper-translate/3.0"
ABLATABLE = ("C3", "C4")  # 机制消融：关「术语表强制」闸门（galaxy: glossary_enforced）
GATES = {
    "alignment_complete": ("C1", "C2"),
    "glossary_enforced": ("C3", "C4"),
    "relation_fidelity": ("C5", "C6", "C7", "C8", "C9"),
    "traceable_result": ("C10", "C11"),
}

BILINGUAL_UNIT_RE = re.compile(r"^###\s+(\S+)\s+\|\s+(\S*)\s+\|\s*(.*)$")
SRC_RE = re.compile(r"^SRC:\s?(.*)$")
TGT_RE = re.compile(r"^TGT:\s?(.*)$")
NOTE_RE = re.compile(r"^NOTE:\s?(.*)$")
PLACEHOLDER_RE = re.compile(r"⟪[^⟫]*⟫")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
UNIT_SCAN_RE = re.compile(r"(\d(?:[\d.,]*)?)\s*(%|‰|°C|°F|wt%|vol%|[A-Za-zµμ]+(?:/[A-Za-zµμ0-9]+)?)")
UNIT_SYMBOL_BASES = ("g", "m", "L", "l", "A", "V", "W", "J", "N", "Pa", "Hz", "K",
                     "mol", "M", "S", "T", "eV", "Da", "Ω")
UNIT_SPECIAL = {"%", "‰", "°C", "°F", "wt%", "vol%", "ppm", "ppb"}
XREF_RE = re.compile(r"\b(Fig(?:ure)?s?\.?|Table|Tab\.|Eq(?:uation)?s?\.?|Section|Sec\.|Refs?\.)\s*\(?(\d+(?:\.\d+)*)\)?", re.I)
XREF_ZH = {"fig": ("图", "Fig", "Figure"), "table": ("表", "Table", "Tab"),
           "eq": ("式", "方程", "公式", "Eq"), "section": ("节", "Section", "Sec", "§"),
           "ref": ("文献", "参考", "Ref")}
NEG_EN_RE = re.compile(
    r"\b(not|no|never|without|cannot|can't|unable to|fail(?:s|ed)? to|lacks?|lacking|neither|nor|absent)\b", re.I)
NEG_ZH = ("不", "未", "无", "没", "非", "勿", "否", "缺", "免", "无法", "未能", "不能", "并非", "不是")
HEDGE_RULES = [
    (re.compile(r"\b(only|solely|exclusively)\b", re.I), ("仅", "只", "才", "唯")),
    (re.compile(r"\b(at least)\b", re.I), ("至少", "不小于", "以上")),
    (re.compile(r"\b(at most|up to|no more than)\b", re.I), ("至多", "最多", "不超过", "高达", "达")),
    (re.compile(r"\b(approximately|roughly|about|around)\b", re.I), ("约", "大约", "左右", "近")),
    (re.compile(r"\b(may|might|likely|probably)\b", re.I), ("可能", "也许", "或许", "大概", "或")),
]
TAG_UNCLEAR = "[!UNCLEAR"
TAG_UNTRANSLATED = "[!UNTRANSLATED"
TAG_COREF_RE = re.compile(r"\[指代[:：]")

REQUIRED_RESULT_FIELDS = [
    "case_id", "task_type", "status", "status_reason", "source_info",
    "outputs", "stats", "verification", "uncertainty", "change_log", "notes",
]
STATUS_VALUES = ("success", "partial", "failed", "blocked")


# ---------------------------------------------------------------- 解析
def parse_bilingual_text(text):
    units, cur, field = [], None, None
    for raw in text.splitlines():
        line = raw.rstrip("\n")
        m = BILINGUAL_UNIT_RE.match(line)
        if m:
            if cur:
                units.append(cur)
            cur = {"id": m.group(1), "location": m.group(2).strip(),
                   "kind": m.group(3).strip(), "src": "", "tgt": "", "note": ""}
            field = None
            continue
        if cur is None:
            continue
        ms, mt, mn = SRC_RE.match(line), TGT_RE.match(line), NOTE_RE.match(line)
        if ms:
            cur["src"] += ms.group(1) + "\n"
            field = "src"
        elif mt:
            cur["tgt"] += mt.group(1) + "\n"
            field = "tgt"
        elif mn:
            cur["note"] += mn.group(1) + "\n"
            field = "note"
        elif field and line:
            cur[field] += line + "\n"
    if cur:
        units.append(cur)
    for u in units:
        u["src"] = u["src"].strip()
        u["tgt"] = u["tgt"].strip()
        u["note"] = u["note"].strip()
    return units


def parse_bilingual(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_bilingual_text(f.read())


def load_glossary(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("term_en"):
                rows.append({(k or "").strip(): (v.strip() if isinstance(v, str) else v)
                             for k, v in row.items()})
    return rows


def contract_fields(case):
    if isinstance(case, dict):
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            for key in ("required_fields", "fields"):
                v = oc.get(key)
                if isinstance(v, list) and v:
                    return [str(x) for x in v]
            keys = [k for k in oc.keys() if str(k) not in ("required_fields", "fields")]
            if keys:
                return keys
        if isinstance(oc, list) and oc:
            return [str(x) for x in oc]
    return list(REQUIRED_RESULT_FIELDS)


def _is_unit(tok):
    if tok in UNIT_SPECIAL:
        return True
    if "/" in tok:
        return all(_is_simple_unit(p) for p in tok.split("/") if p)
    return _is_simple_unit(tok)


def _is_simple_unit(tok):
    if not tok:
        return False
    m = re.match(r"^([kMmuμnpcf])?([A-Za-zΩ]+)$", tok)
    if not m:
        return False
    return m.group(2) in UNIT_SYMBOL_BASES


def _unit_in_text(tok, tgt):
    if tok in ("%", "‰", "是"):
        return tok in tgt
    if tok in ("°C", "°F", "wt%", "vol%", "ppm", "ppb"):
        return tok in tgt
    return re.search(r"(?<![A-Za-z])" + re.escape(tok) + r"(?![A-Za-z])", tgt) is not None


# ---------------------------------------------------------------- 单项检查
def check_alignment(units):
    issues = []
    if not units:
        return ["双语文件未解析出任何单元（### 单元头缺失或文件为空）"]
    ids = [u["id"] for u in units]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        issues.append("存在重复段号: %s" % ",".join(dup))
    untr = {u["id"] for u in units if TAG_UNTRANSLATED in u["tgt"]}
    empty = [u["id"] for u in units if not u["tgt"] and u["id"] not in untr]
    if empty:
        issues.append("以下单元译文为空且未标 [!UNTRANSLATED]: %s" % ",".join(empty))
    body = [u for u in units if re.match(r"^P\d+$", u["id"])]
    seq = [int(u["id"][1:]) for u in body]
    missing = sorted(set(range(1, max(seq) + 1)) - set(seq)) if seq else []
    if missing:
        issues.append("正文段号缺号: P%s" % ",P".join(str(n) for n in missing))
    return issues


def check_structure(units):
    issues = []
    for u in units:
        if not u["location"]:
            issues.append("单元 %s 缺原文定位（第二列 location 为空）" % u["id"])
        if not u["kind"]:
            issues.append("单元 %s 缺单元类型（第三列 kind 为空）" % u["id"])
        if not u["src"] and u["kind"] not in ("equation",):
            issues.append("单元 %s 的 SRC 为空" % u["id"])
    return issues


def check_glossary(units, glossary):
    """返回 (issues, stats)。stats: locked_terms/occurrences/consistent/rate/banned_variant_hits"""
    issues = []
    if glossary is None:
        return ["术语表不存在或不可读"], {"locked_terms": 0, "occurrences": 0,
                                         "consistent": 0, "rate": None, "banned_variant_hits": 0}
    locked = [g for g in glossary if g.get("status", "").strip() == "locked" and g.get("term_en")]
    occ = 0
    cons = 0
    variant_hits = 0
    for g in locked:
        term = g["term_en"].strip()
        zh = g.get("term_zh", "").strip()
        variants = [v.strip() for v in (g.get("variant") or "").split(";") if v.strip()]
        for u in units:
            if term.lower() in u["src"].lower():
                occ += 1
                if zh and zh in u["tgt"]:
                    cons += 1
                elif zh and TAG_UNTRANSLATED not in u["tgt"]:
                    issues.append("术语不一致 [%s] 段 %s: TGT 应含锁定译名 '%s'" % (term, u["id"], zh))
                elif not zh:
                    issues.append("术语 [%s] 为 locked 但 term_zh 为空" % term)
            for v in variants:
                if v and v in u["tgt"]:
                    variant_hits += 1
                    issues.append("禁用变体 [%s] 段 %s: TGT 出现 '%s'（应统一为 '%s'）" % (term, u["id"], v, zh))
    stats = {"locked_terms": len(locked), "occurrences": occ, "consistent": cons,
             "rate": (round(cons / occ, 4) if occ else None), "banned_variant_hits": variant_hits}
    return issues, stats


def check_glossary_self(glossary):
    issues = []
    if glossary is None:
        return ["术语表不存在或不可读"]
    seen = {}
    for i, g in enumerate(glossary):
        en = (g.get("term_en") or "").strip()
        if not en:
            continue
        key = en.lower()
        if key in seen:
            issues.append("term_en 重复: '%s'（第 %d 行与第 %d 行）" % (en, seen[key] + 1, i + 1))
        seen[key] = i
        if g.get("status", "").strip() == "locked":
            zh = (g.get("term_zh") or "").strip()
            if not zh:
                issues.append("locked 术语缺 term_zh: '%s'" % en)
            for v in [x.strip() for x in (g.get("variant") or "").split(";") if x.strip()]:
                if zh and v == zh:
                    issues.append("术语 '%s' 的禁用变体 '%s' 与其译名相同（永远违规）" % (en, v))
        if g.get("status", "").strip() not in ("locked", "pending"):
            issues.append("术语 '%s' 的 status 非 locked/pending: %r" % (en, g.get("status")))
    return issues


def check_numbers(units):
    issues = []
    pure_id_ph = re.compile(r"⟪[^⟫\s]*⟫")
    for u in units:
        if TAG_UNTRANSLATED in u["tgt"] or not u["src"] or not u["tgt"]:
            continue
        src_clean = pure_id_ph.sub(" ", u["src"])
        for n in sorted(set(NUMBER_RE.findall(src_clean))):
            if n.replace(",", "") not in u["tgt"].replace(",", ""):
                issues.append("数字缺失 段 %s: 原文 '%s' 未出现在译文" % (u["id"], n))
    return issues


def check_units(units):
    issues = []
    pure_id_ph = re.compile(r"⟪[^⟫\s]*⟫")
    for u in units:
        if TAG_UNTRANSLATED in u["tgt"] or not u["src"] or not u["tgt"]:
            continue
        src_clean = pure_id_ph.sub(" ", u["src"])
        seen = set()
        for _num, tok in UNIT_SCAN_RE.findall(src_clean):
            if tok in seen or not _is_unit(tok):
                continue
            seen.add(tok)
            if not _unit_in_text(tok, u["tgt"]):
                issues.append("单位缺失 段 %s: 单位符号 '%s' 未出现在译文" % (u["id"], tok))
    return issues


def check_crossrefs(units):
    issues = []
    pure_id_ph = re.compile(r"⟪[^⟫\s]*⟫")
    for u in units:
        if TAG_UNTRANSLATED in u["tgt"] or not u["src"] or not u["tgt"]:
            continue
        src_clean = pure_id_ph.sub(" ", u["src"])
        for label, num in XREF_RE.findall(src_clean):
            low = label.lower()
            if low.startswith("fig"):
                kind = "fig"
            elif low.startswith("tab"):
                kind = "table"
            elif low.startswith("eq"):
                kind = "eq"
            elif low.startswith("sec"):
                kind = "section"
            else:
                kind = "ref"
            cands = XREF_ZH[kind]
            has_label = any(c.lower() in u["tgt"].lower() for c in cands)
            if not has_label:
                issues.append("交叉引用标签缺失 段 %s: 原文 '%s %s' 的译文未见 %s 类标签（%s）"
                              % (u["id"], label.strip(), num, "/".join(cands[:2]), u["tgt"][:40]))
    return issues


def check_negation(units):
    issues = []
    for u in units:
        if TAG_UNTRANSLATED in u["tgt"] or not u["src"] or not u["tgt"]:
            continue
        if NEG_EN_RE.search(u["src"]):
            if not any(z in u["tgt"] for z in NEG_ZH):
                issues.append("否定可能丢失 段 %s: 原文含否定词 '%s'，译文未见否定表述"
                              % (u["id"], NEG_EN_RE.search(u["src"]).group(0)))
        for rx, zh in HEDGE_RULES:
            m = rx.search(u["src"])
            if m and not any(z in u["tgt"] for z in zh):
                issues.append("限定词可能丢失 段 %s: 原文含 '%s'，译文未见限定表述（%s）"
                              % (u["id"], m.group(0), "/".join(zh)))
    return issues


def check_placeholders(units):
    issues = []
    for u in units:
        for ph in PLACEHOLDER_RE.findall(u["tgt"]):
            if ph not in u["src"]:
                issues.append("占位符残留 段 %s: %s（原文中不存在，回填失败）" % (u["id"], ph))
    return issues


def check_markers(units, result_doc):
    issues = []
    unc = result_doc.get("uncertainty") if isinstance(result_doc, dict) else None
    if not isinstance(unc, list):
        unc = []
    blob_by_unit = {}
    for e in unc:
        if isinstance(e, dict):
            uid = str(e.get("unit_id", "") or "")
            blob_by_unit.setdefault(uid, []).append(json.dumps(e, ensure_ascii=False))
        else:
            blob_by_unit.setdefault("", []).append(str(e))
    for u in units:
        need = []
        if TAG_UNCLEAR in u["tgt"]:
            need.append("[!UNCLEAR]")
        if TAG_UNTRANSLATED in u["tgt"]:
            need.append("[!UNTRANSLATED]")
        if TAG_COREF_RE.search(u["tgt"]):
            need.append("[指代]")
        if not need:
            continue
        allblob = " ".join(sum(blob_by_unit.values(), [])) if blob_by_unit else ""
        if u["id"] not in blob_by_unit and (u["id"] not in allblob):
            issues.append("标记未登记 段 %s: TGT 含 %s，但 result.uncertainty 无该单元条目"
                          % (u["id"], "/".join(need)))
    return issues


def check_result(result_doc, units, case, term_issues, align_issues, num_issues, unit_issues, ph_issues, glossary_path_ok=True):
    issues = []
    if not isinstance(result_doc, dict):
        return ["result.json 顶层不是 JSON 对象"]
    required = contract_fields(case)
    for k in required:
        if k not in result_doc:
            issues.append("result.json 缺少 required 字段: %s" % k)
    cid = result_doc.get("case_id")
    if cid in (None, "", "REPLACE_WITH_ACTUAL_CASE_ID"):
        issues.append("case_id 未填入实际值")
    elif isinstance(case, dict) and case.get("case_id") and str(case.get("case_id")) != str(cid):
        issues.append("case_id 与输入不一致: %r vs %r" % (cid, case.get("case_id")))
    st = result_doc.get("status")
    if st not in STATUS_VALUES:
        issues.append("status 取值非法: %r（应为 %s）" % (st, "/".join(STATUS_VALUES)))
    if st == "partial" and not str(result_doc.get("status_reason", "")).strip():
        issues.append("status=partial 但 status_reason 为空（须列未完成单元与原因）")
    if "outputs" in result_doc:
        outs = result_doc.get("outputs")
        if not isinstance(outs, dict) or not any(str(v).strip() for v in outs.values()):
            issues.append("outputs 不是非空对象")
    stats = result_doc.get("stats") if isinstance(result_doc.get("stats"), dict) else None
    if stats is not None and units is not None:
        translated = sum(1 for u in units if u["tgt"] and TAG_UNTRANSLATED not in u["tgt"])
        flagged = sum(1 for u in units if (TAG_UNCLEAR in u["tgt"] or TAG_UNTRANSLATED in u["tgt"]
                                          or TAG_COREF_RE.search(u["tgt"])))
        if "total_units" in stats and stats.get("total_units") != len(units):
            issues.append("stats.total_units=%s 与双语文件单元数=%d 不一致" % (stats.get("total_units"), len(units)))
        if "translated_units" in stats and stats.get("translated_units") != translated:
            issues.append("stats.translated_units=%s 与实算已译单元数=%d 不一致"
                          % (stats.get("translated_units"), translated))
        if "flagged_units" in stats and stats.get("flagged_units") != flagged:
            issues.append("stats.flagged_units=%s 与实算标记单元数=%d 不一致"
                          % (stats.get("flagged_units"), flagged))
    ver = result_doc.get("verification") if isinstance(result_doc.get("verification"), dict) else None
    if ver is not None:
        if ver.get("terminology_consistency_passed") is True and term_issues:
            issues.append("verification.terminology_consistency_passed=true 但术语核验实有 %d 项问题（自述与实测矛盾）"
                          % len(term_issues))
        if ver.get("alignment_passed") is True and align_issues:
            issues.append("verification.alignment_passed=true 但段落对齐实有 %d 项问题" % len(align_issues))
        if ver.get("number_unit_check_passed") is True and (num_issues or unit_issues):
            issues.append("verification.number_unit_check_passed=true 但数字/单位核验实有 %d 项问题"
                          % (len(num_issues) + len(unit_issues)))
        if "placeholder_leftover_count" in ver and ver.get("placeholder_leftover_count") != len(ph_issues):
            issues.append("verification.placeholder_leftover_count=%s 与实际占位符残留=%d 不一致"
                          % (ver.get("placeholder_leftover_count"), len(ph_issues)))
    return issues


def run_checks(units, glossary, result_doc, case=None, ablate=None, glossary_ok=True):
    """C1–C11 机械核验，返回 (problems, checks, gates, counts, stats)。不抛异常、不退出。"""
    if isinstance(ablate, str):
        ab = {x.strip() for x in ablate.split(",") if x.strip()}
    else:
        ab = set(x.strip() for x in (ablate or []) if str(x).strip())
    checks, problems = [], []

    def rec(cid, item, expected, ok, detail=""):
        applied = not (cid in ABLATABLE and "all" in ab)
        c = {"id": cid, "item": item, "expected": expected, "applied": bool(applied),
             "match": (None if not applied else bool(ok)),
             "note": (detail if detail else ("ok" if ok else "")) if applied
                     else ("机制消融已关闭（--ablate all）" + (("；原判: " + detail) if detail else ""))}
        checks.append(c)
        if applied and not ok:
            problems.append("%s: %s" % (cid, detail or item))
        return c

    c1 = check_alignment(units)
    rec("C1", "段落对齐：段号唯一、正文 P 连续无缺号、TGT 非空或标 UNTRANSLATED", "零问题", not c1, "；".join(c1[:5]))
    c2 = check_structure(units)
    rec("C2", "单元结构：id|location|kind 齐备、SRC 非空、单元数>0", "零问题", not c2, "；".join(c2[:5]))
    c3, gstats = check_glossary(units, glossary if glossary_ok else None)
    rate = gstats.get("rate")
    rec("C3", "locked 术语在译文强制一致、禁用变体零命中（并算一致率）", "零问题",
        not c3, "；".join(c3[:5]) if c3 else "一致率=%s（%d/%d）" % (rate, gstats["consistent"], gstats["occurrences"]))
    c4 = check_glossary_self(glossary if glossary_ok else None)
    rec("C4", "术语表自洽：term_en 不重复、locked 有译名、变体≠译名、status 合法", "零问题", not c4, "；".join(c4[:5]))
    c5 = check_numbers(units)
    rec("C5", "数字保留：SRC 数字逐段在 TGT 出现", "零问题", not c5, "；".join(c5[:5]))
    c6 = check_units(units)
    rec("C6", "单位符号保留：SRC 数字后的单位符号在 TGT 出现", "零问题", not c6, "；".join(c6[:5]))
    c7 = check_crossrefs(units)
    rec("C7", "交叉引用标签：Fig./Table/Eq./Section/Ref. 在 TGT 有对应标签", "零问题", not c7, "；".join(c7[:5]))
    c8 = check_negation(units)
    rec("C8", "否定与限定词：not/no/only/at least/may 等在 TGT 有对应表达", "零问题", not c8, "；".join(c8[:5]))
    c9 = check_placeholders(units)
    rec("C9", "占位符残留：TGT 不得出现 SRC 不存在的 ⟪…⟫", "零问题", not c9, "；".join(c9[:5]))
    c10 = check_markers(units, result_doc)
    rec("C10", "[!UNCLEAR]/[!UNTRANSLATED]/[指代] 标记在 result.uncertainty 登记", "零问题", not c10, "；".join(c10[:5]))
    c11 = check_result(result_doc, units, case, c3 + c4, c1 + c2, c5, c6, c9, glossary_ok)
    rec("C11", "result 契约/统计/自述诚实性：契约齐全、status 合法、stats 与双语一致、verification 不虚报", "零问题",
        not c11, "；".join(c11[:5]))

    gates = {}
    for gname, ids in GATES.items():
        cs = [c for c in checks if c["id"] in ids]
        applied = [c for c in cs if c["applied"]]
        if not applied:
            gates[gname] = "skipped_ablation"
        elif len(applied) < len(cs):
            gates[gname] = "partial"
        elif all(c["match"] for c in applied):
            gates[gname] = "enforced"
        else:
            gates[gname] = "failed"
    counts = {"checks_total": len(checks),
              "checks_applied": sum(1 for c in checks if c["applied"]),
              "checks_failed": sum(1 for c in checks if c["applied"] and not c["match"]),
              "checks_skipped": sum(1 for c in checks if not c["applied"]),
              "checks_passed": sum(1 for c in checks if c["applied"] and c["match"])}
    stats = {"unit_total": len(units), "terminology": gstats,
             "flagged_unclear": sum(u["tgt"].count(TAG_UNCLEAR) for u in units),
             "flagged_untranslated": sum(u["tgt"].count(TAG_UNTRANSLATED) for u in units)}
    return problems, checks, gates, counts, stats


# ---------------------------------------------------------------- 入口
def build_report(args):
    report = {"verdict": "fail", "validator": VALIDATOR, "problems": [], "gates": {},
              "checks": [], "counts": {}, "stats": {}}
    # 任何模式都先解析双语文件：即使 --mode result 也要用它复算 stats/标记（C10/C11）
    need_units = True
    units = []
    if not os.path.exists(args.bilingual):
        report["problems"] = ["C0: 双语文件不存在: %s" % args.bilingual]
        report["gates"] = {g: "failed" for g in GATES}
        report["checks"] = [{"id": "C0", "item": "双语文件存在", "expected": "exists",
                             "applied": True, "match": False, "note": "文件不存在"}]
        report["counts"] = {"checks_total": 1, "checks_applied": 1, "checks_failed": 1}
        return report, None
    units = parse_bilingual(args.bilingual)
    glossary, glossary_ok = None, True
    if args.mode in (None, "glossary", "placeholders", "result"):
        if args.glossary and os.path.exists(args.glossary):
            try:
                glossary = load_glossary(args.glossary)
            except Exception as e:  # noqa: BLE001
                glossary = None
                glossary_ok = False
                print("[verify] glossary 读取失败: %s" % e)
        else:
            glossary_ok = False
    result_doc = None
    if args.mode in (None, "result", "placeholders", "glossary", "numbers", "segment"):
        if args.result and os.path.exists(args.result):
            try:
                with open(args.result, encoding="utf-8") as f:
                    result_doc = json.load(f)
            except Exception as e:  # noqa: BLE001
                print("[verify] result.json 解析失败: %s" % e)
                result_doc = None
        else:
            result_doc = None
    case = None
    if args.case and os.path.exists(args.case):
        try:
            with open(args.case, encoding="utf-8") as f:
                case = json.load(f)
        except Exception as e:  # noqa: BLE001
            print("[verify] case.json 解析失败: %s" % e)
    if args.mode is not None:
        # 单项模式：只跑对应分组，其他分组标记 skipped
        subset = {"segment": ("C1", "C2"), "glossary": ("C3", "C4"), "numbers": ("C5", "C6", "C7", "C8"),
                  "placeholders": ("C9",), "result": ("C10", "C11")}[args.mode]
        problems, checks, gates, counts, stats = run_checks(units, glossary, result_doc, case=case,
                                                            ablate=None, glossary_ok=glossary_ok)
        checks = [dict(c, applied=(c["id"] in subset),
                       match=(c["match"] if c["id"] in subset else None),
                       note=(c["note"] if c["id"] in subset else "本模式未执行")) for c in checks]
        problems = [p for p in problems if p.split(":", 1)[0] in subset]
        counts = {"checks_total": len(checks),
                  "checks_applied": sum(1 for c in checks if c["applied"]),
                  "checks_failed": sum(1 for c in checks if c["applied"] and not c["match"]),
                  "checks_skipped": sum(1 for c in checks if not c["applied"]),
                  "checks_passed": sum(1 for c in checks if c["applied"] and c["match"])}
        gates = {g: ("skipped_not_run" if not any(c["applied"] for c in checks if c["id"] in ids) else
                     ("enforced" if all(c["match"] for c in checks if c["id"] in ids and c["applied"]) else "failed"))
                 for g, ids in GATES.items()}
    else:
        problems, checks, gates, counts, stats = run_checks(
            units if need_units else [], glossary, result_doc, case=case,
            ablate=getattr(args, "ablate", None), glossary_ok=glossary_ok)
    report.update({"verdict": "pass" if not problems else "fail", "problems": problems,
                   "gates": gates, "checks": checks, "counts": counts, "stats": stats})
    return report, result_doc


def main(argv=None):
    ap = argparse.ArgumentParser(description="文献翻译译文机械核验器（academic-paper-translate v3）")
    ap.add_argument("--bilingual", default="/app/output/bilingual.md")
    ap.add_argument("--glossary", default="/app/work/glossary.csv")
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default=None, help="case.json（读 output_contract 与 case_id）")
    ap.add_argument("--mode", choices=["segment", "glossary", "numbers", "placeholders", "result"], default=None)
    ap.add_argument("--json", action="store_true", help="以 JSON 输出报告")
    ap.add_argument("--out", default=None, help="把校验报告写成 JSON 文件")
    ap.add_argument("--emit-into", action="store_true", help="把 verification_auto 写回 result.json")
    ap.add_argument("--sync-booleans", action="store_true",
                    help="按实测结果回填 result.verification 布尔/计数（仅在需要时用）")
    ap.add_argument("--ablate", default=None, help="机制消融：all 关闭 C3/C4（术语表强制闸门）")
    ap.add_argument("--strict-exit", action="store_true", help="可选：verdict=fail 时返回 1（默认恒 0）")
    try:
        args, _unknown = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    report = {"verdict": "fail", "validator": VALIDATOR, "problems": ["C0: 参数解析失败"], "gates": {}}
    result_doc = None
    try:
        report, result_doc = build_report(args)
        if args.sync_booleans and isinstance(result_doc, dict):
            try:
                by_id = {c["id"]: c for c in report["checks"]}
                ver = result_doc.get("verification") if isinstance(result_doc.get("verification"), dict) else {}
                ver["alignment_passed"] = bool(by_id.get("C1", {}).get("match", True) is not False
                                               and by_id.get("C2", {}).get("match", True) is not False)
                ver["terminology_consistency_passed"] = bool(by_id.get("C3", {}).get("match", True) is not False
                                                             and by_id.get("C4", {}).get("match", True) is not False)
                ver["number_unit_check_passed"] = bool(by_id.get("C5", {}).get("match", True) is not False
                                                       and by_id.get("C6", {}).get("match", True) is not False)
                ver["placeholder_leftover_count"] = sum(
                    1 for c in report["checks"] if c["id"] == "C9" and c["match"] is False)
                ver["issues"] = report["problems"][:50]
                result_doc["verification"] = ver
            except Exception as e:  # noqa: BLE001
                print("[verify] sync-booleans 失败: %s" % e)
        if args.emit_into and isinstance(result_doc, dict):
            try:
                result_doc["verification_auto"] = {
                    "validator": VALIDATOR, "verdict": report["verdict"], "gates": report.get("gates", {}),
                    "counts": report.get("counts", {}), "stats": report.get("stats", {}),
                    "problems": report.get("problems", [])[:50], "checks": report.get("checks", [])}
                with open(args.result, "w", encoding="utf-8") as f:
                    json.dump(result_doc, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[verify] emit-into 失败: %s" % e)
        if (args.sync_booleans or args.emit_into) and isinstance(result_doc, dict):
            try:
                with open(args.result, "w", encoding="utf-8") as f:
                    json.dump(result_doc, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[verify] 写回 result 失败: %s" % e)
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[verify] 写 --out 失败: %s" % e)
    except Exception as e:  # noqa: BLE001
        report = {"verdict": "fail", "validator": VALIDATOR,
                  "problems": ["C0: 核验异常 %s: %s" % (type(e).__name__, e)]}
        traceback.print_exc()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("双语核验报告（validator=%s）" % VALIDATOR)
        print("单元总数: %s | verdict=%s" % (report.get("stats", {}).get("unit_total", "?"), report["verdict"]))
        if report["verdict"] == "pass":
            print("[PASS] checks %d/%d 通过；gates: %s" % (
                report["counts"].get("checks_passed", 0), report["counts"].get("checks_total", 0),
                ", ".join("%s=%s" % kv for kv in report.get("gates", {}).items())))
        else:
            print("[FAIL] %d 项问题：" % len(report["problems"]))
            for p in report["problems"][:50]:
                print("  - %s" % p)
    if args.strict_exit and report.get("verdict") != "pass":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
