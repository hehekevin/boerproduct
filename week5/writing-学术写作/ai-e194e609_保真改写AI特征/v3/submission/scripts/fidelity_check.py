#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fidelity_check.py — 保真改写机检 + 结构校验。纯标准库，退出码恒 0。

用法：
  python3 fidelity_check.py --result /app/output/result.json --case /input/cases/C01/input.json \
      --index /app/work/case_index.json --emit-into

判据看 verdict：fail（必须修）/ review（逐条确认或说明）/ pass。
"""
import argparse
import collections
import json
import os
import re
import sys

sys.dont_write_bytecode = True
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from docx_probe import find_case_file  # noqa: E402
except Exception:  # pragma: no cover
    find_case_file = None

TOOL = "faithful-rewrite/fidelity_check"
VERSION = "3.0"

UNIFIED = ("case_id", "result", "evidence", "status", "uncertainties")
OK_STATUS = {"answered", "partial", "input_error", "insufficient_evidence", "failed", "success", "error"}
CHECK_KEYS = (
    ("fact_preserved", "fact_ok", "fact"),
    ("evidence_preserved", "evidence_ok", "evidence", "citation_preserved"),
    ("strength_preserved", "strength_ok", "strength", "hedge_preserved"),
)

NUM_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
STAT_RE = re.compile(
    r"(?<![A-Za-z])(?:p|n|N|r|R2|R²|r2|t|F|Q|CI|SD|SE|OR|HR|χ2|χ²|df|d)\s*(?:[=<>≤≥≈＜＞]|<=|>=)\s*\d+(?:\.\d+)?",
    re.I,
)
CITE_RES = [
    re.compile(r"\[\d+(?:\s*[-–,，]\s*\d+)*\]"),
    re.compile(r"[（(]\s*[A-Z][A-Za-zÀ-ÿ'\-]+(?:\s+(?:et\s+al\.?|等))?(?:\s*[,，]\s*|\s+)\d{4}[a-z]?(?:\s*[,，;；]\s*\d{4}[a-z]?)*\s*[)）]"),
    re.compile(r"[A-Z][A-Za-zÀ-ÿ'\-]+(?:等|(?:的)研究|(?:的)?团队)\s*[（(]\s*\d{4}\s*[)）]"),
    re.compile(r"[（(]\s*[\u4e00-\u9fff]{2,4}(?:等)?\s*[,，]?\s*(?:19|20)\d{2}[a-z]?\s*[)）]"),
    re.compile(r"[\u4e00-\u9fff]{2,4}等[（(]\s*\d{4}\s*[)）]"),
    re.compile(r"et\s+al\.?", re.I),
    re.compile(r"[A-Z][A-Za-zÀ-ÿ'\-]+等"),
]
YEAR_PAREN_RE = re.compile(r"[（(]\s*(?:19|20)\d{2}\s*[)）]")

# Target-id marker that may open a paragraph in the manuscript ("E01 ", "【E01】", "E01.").
# It is a locator, not part of the replaceable sentence: it is stripped before every
# comparison so a rewrite without the marker is never penalised, and a rewrite that
# keeps the marker gets a review hint (the deliverable must be paste-ready).
ID_PREFIX_RE = re.compile(
    r"^\s*(?:[【\[]\s*E\s*0?(\d{1,2})\s*[】\]]|E\s*0?(\d{1,2})\s*(?:[.、:：)）]\s*|\s+))"
)


def strip_id_prefix(text):
    return ID_PREFIX_RE.sub("", str(text or ""), count=1).strip()

UNITS = [
    "MPa", "GPa", "kPa", "Pa", "°C", "℃", "K", "%", "‰", "kg", "mg", "μg", "µg", "g", "mL", "ml", "L",
    "μm", "µm", "um", "nm", "mm", "cm", "km", "m", "min", "h", "s", "d", "eV", "keV", "MeV", "Hz", "kHz",
    "MHz", "rpm", "mol/L", "mmol/L", "μmol/L", "mol", "mmol", "μmol", "g/L", "mg/L", "m/s", "m2", "m3",
    "m²", "m³", "kg/m3", "kg/m³", "μL", "µL", "uL", "wt%", "vol%", "at%", "ppm", "ppb", "a.u.", "AU",
]

ZH_NEG = ["并未", "未能", "无法", "不能", "不可", "没有", "并非", "难以", "缺乏", "排除", "未", "无", "非", "否", "不"]
ZH_NEG_SKIP = ["不同", "不仅", "不断", "不少", "不但", "不论", "不管", "非常", "不妨",
               "无人机", "无机", "无线", "无创", "无害", "无菌", "无水", "无氧", "无定形", "无序", "无偏"]
EN_NEG = ["cannot", "can't", "without", "neither", "never", "unable", "fail to", "failed to", "not", "no", "none", "nor"]

ZH_HIGH = ["证明", "证实", "明确表明", "明显", "显著", "大幅", "完全", "必然", "确定", "一定", "所有", "总是",
           "从未", "毫无", "一致表明", "充分说明", "无可置疑", "根本不可能"]
EN_HIGH = ["demonstrate", "demonstrates", "demonstrated", "prove", "proves", "proved", "proven", "confirm",
           "confirms", "confirmed", "clearly", "significantly", "substantially", "dramatically", "always",
           "never", "completely", "entirely", "conclusively", "establish", "establishes"]
ZH_HEDGE = ["可能", "或许", "也许", "提示", "暗示", "似乎", "倾向于", "有待", "初步", "大致", "疑似", "推测",
            "有望", "可望", "在一定程度上", "并非完全", "尚不"]
EN_HEDGE = ["might", "could", "may", "suggests", "suggest", "indicates", "indicate", "likely", "possibly",
            "perhaps", "appears", "appear", "seems", "seem", "tends", "tend", "potentially", "presumably",
            "roughly", "approximately"]

COND_PATTERNS = [
    ("仅当", r"仅当|只有当"), ("除非", r"除非"), ("限于", r"仅限于|限于"),
    ("仅/只在", r"仅[在限对当能]|只[在限对当能]|唯有"),
    ("不论/无论", r"不论|无论|不管"), ("条件下", r"在[^，。；]{0,24}?(?:条件|情况|前提|背景|范围)下"),
    ("当…时", r"当[^，。；]{1,16}时"), ("如果/若", r"如果|若是|若干|若不|若[^，。]{0,10}就"),
    ("only if/unless", r"\bonly\s+if\b|\bunless\b|\bprovided\s+that\b|\bexcept\b"),
    ("under…conditions", r"\bunder\b[^.]{0,30}\bconditions?\b"),
    ("when…", r"\bwhen\b"), ("within/among", r"\bwithin\b|\bamong\b"),
]

PLAN_ZH = ["将开展", "将进行", "将采用", "将在", "将对", "拟开展", "拟采用", "拟对", "拟验证", "拟议", "计划",
           "旨在", "预计", "有待", "尚需", "下一步", "设想", "预期", "有望", "拟"]
PLAN_EN = ["plan to", "plans to", "will be", "will ", "aim to", "aims to", "propose", "proposed",
           "intended", "intend to", "future work", "next step", "is expected to", "are expected to", "would be"]
DONE_ZH = ["已完成", "已开展", "已进行", "已实施", "已收集", "已测", "实测", "结果显示", "结果表明",
           "研究表明", "我们发现", "本研究发现", "数据表明", "证实了", "已验证", "已证实", "已证明"]
DONE_EN = ["we found", "we show", "we showed", "results show", "results showed", "was measured",
           "were measured", "was conducted", "were conducted", "we collected", "we observed", "we report",
           "has been", "have been", "demonstrated that", "confirmed that"]


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), ""
    except Exception as e:
        return None, str(e)


def write_json(path, obj):
    try:
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def _issue(level, code, msg):
    return {"level": level, "code": code, "msg": msg}


def _count(text, words):
    return {w: text.count(w) for w in words if text.count(w) > 0}


def _unit_tokens(text):
    toks = []
    for u in UNITS:
        esc = re.escape(u)
        if re.match(r"[A-Za-z%‰°℃μµ]", u):
            pat = r"(?<![A-Za-z])" + esc + r"(?![A-Za-z])"
        else:
            pat = esc
        for _ in range(len(re.findall(pat, text))):
            toks.append(u)
    return collections.Counter(toks)


def _cite_tokens(text):
    toks = []
    for rx in CITE_RES:
        for m in rx.finditer(text):
            toks.append(re.sub(r"\s+", "", m.group(0)))
    return collections.Counter(toks)


def _neg_count(text, lang_hint=""):
    t = text
    for s in ZH_NEG_SKIP:
        t = t.replace(s, " ")
    n_zh = sum(t.count(w) for w in ZH_NEG)
    low = text.lower()
    n_en = 0
    for w in EN_NEG:
        if w.isalpha() and len(w) <= 3:
            n_en += len(re.findall(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low))
        else:
            n_en += low.count(w)
    return n_zh, n_en


def _tier(text, zh_words, en_words):
    zh_hits = [w for w in zh_words if w in text]
    low = text.lower()
    en_hits = []
    for w in en_words:
        if len(w) <= 4:
            if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
                en_hits.append(w)
        elif w in low:
            en_hits.append(w)
    return zh_hits + en_hits


def _cond_hits(text, label, pat):
    return len(re.findall(pat, text, flags=re.I))


def _kw_count(text, words, case_sensitive=True):
    n = 0
    hits = []
    src = text if case_sensitive else text.lower()
    for w in words:
        ww = w if case_sensitive else w.lower()
        c = src.count(ww)
        if c:
            n += c
            hits.append(w)
    return n, hits


def find_targets(result, case, index):
    """return (ids, originals, locked_ids, meta)"""
    ids, originals, locked, meta = [], {}, set(), {}
    if isinstance(index, dict) and isinstance(index.get("targets"), list) and index["targets"]:
        for t in index["targets"]:
            if not isinstance(t, dict) or not t.get("id"):
                continue
            tid = str(t["id"])
            if tid in originals:
                continue
            ids.append(tid)
            originals[tid] = str(t.get("text") or "")
            if t.get("locked_hint"):
                locked.add(tid)
            meta[tid] = {
                "para_idx": t.get("para_idx"),
                "has_yellow": t.get("has_yellow"),
                "comments": t.get("comments") or [],
                "locked_hint": bool(t.get("locked_hint")),
                "keep_as_is_hint": bool(t.get("keep_as_is_hint")),
            }
    if not ids and isinstance(case, dict):
        for k in ("edits", "targets", "numbered", "units", "items"):
            v = case.get(k)
            if isinstance(v, list) and v:
                for e in v:
                    tid = None
                    if isinstance(e, dict):
                        tid = e.get("id") or e.get("unit") or e.get("paragraph_id")
                    elif isinstance(e, (str, int)):
                        tid = str(e)
                    if tid:
                        tid = str(tid)
                        if tid.upper().startswith("E"):
                            ids.append(tid.upper())
                if ids:
                    break
    if not ids:
        res = result.get("result") if isinstance(result, dict) else None
        if isinstance(res, dict) and isinstance(res.get("rewrites"), list):
            for r in res["rewrites"]:
                if isinstance(r, dict) and r.get("id"):
                    ids.append(str(r["id"]))
    if not ids:
        ids = ["E%02d" % i for i in range(1, 9)]
    if isinstance(result, dict) and isinstance(result.get("result"), dict):
        for r in result["result"].get("rewrites") or []:
            if isinstance(r, dict) and r.get("id") and not originals.get(str(r["id"])):
                originals[str(r["id"])] = str(r.get("original") or "")
    return ids, originals, locked, meta


def check_target(tid, orig, rw, checklist_item, locked, meta):
    issues = []
    if orig is None:
        orig = ""
    o = re.sub(r"\s+", " ", strip_id_prefix(orig)).strip()
    r_raw = re.sub(r"\s+", " ", str(rw or "")).strip()
    r = re.sub(r"\s+", " ", strip_id_prefix(r_raw)).strip()
    if not r:
        return [_issue("fail", "rewrite_missing", "%s 改写稿为空" % tid)]
    if r != r_raw:
        issues.append(_issue("review", "id_prefix_in_rewrite",
                             "%s 改稿以编号标记开头（%s…）；替换稿应去掉编号、直接可粘贴（本检查已忽略该标记）" % (tid, r_raw[:6])))
    if not o:
        return issues

    if locked:
        if o not in r:
            issues.append(_issue("fail", "locked_changed", "%s 为锁定段，原文须逐字保留，改稿已改动" % tid))
        if r == o:
            return issues

    # 1 numbers
    no = collections.Counter(NUM_RE.findall(o))
    nr = collections.Counter(NUM_RE.findall(r))
    miss = sorted((no - nr).elements())
    add = sorted((nr - no).elements())
    if miss:
        issues.append(_issue("fail", "number_missing", "%s 数字缺失/被改：%s" % (tid, ", ".join(miss[:8]))))
    if add:
        issues.append(_issue("fail", "number_added", "%s 新增数字（可能编造）：%s" % (tid, ", ".join(add[:8]))))

    # 2 statistics tokens
    so = collections.Counter(m.group(0).replace(" ", "").lower() for m in STAT_RE.finditer(o))
    sr = collections.Counter(m.group(0).replace(" ", "").lower() for m in STAT_RE.finditer(r))
    if so - sr:
        issues.append(_issue("fail", "stat_missing", "%s 统计量写法丢失/被改：%s" % (tid, ", ".join(sorted((so - sr).elements())[:6]))))
    if sr - so:
        issues.append(_issue("fail", "stat_added", "%s 新增统计量：%s" % (tid, ", ".join(sorted((sr - so).elements())[:6]))))

    # 3 units
    uo, ur = _unit_tokens(o), _unit_tokens(r)
    if uo - ur:
        issues.append(_issue("fail", "unit_missing", "%s 单位/量纲丢失：%s" % (tid, ", ".join(sorted((uo - ur).elements())[:6]))))
    if ur - uo:
        issues.append(_issue("review", "unit_added", "%s 新增单位：%s" % (tid, ", ".join(sorted((ur - uo).elements())[:6]))))

    # 4 citations
    co, cr = _cite_tokens(o), _cite_tokens(r)
    if co - cr:
        issues.append(_issue("fail", "citation_missing", "%s 引文锚点丢失/被改动：%s" % (tid, ", ".join(sorted((co - cr).elements())[:6]))))
    if cr - co:
        issues.append(_issue("fail", "citation_added", "%s 新增引文锚点（可能编造归属）：%s" % (tid, ", ".join(sorted((cr - co).elements())[:6]))))
    yo, yr = len(YEAR_PAREN_RE.findall(o)), len(YEAR_PAREN_RE.findall(r))
    if yo != yr:
        issues.append(_issue("review", "year_parenthesis_changed", "%s 括号年份数量 %d→%d，核对是否为引文/年份" % (tid, yo, yr)))

    # 5 negation
    zho, eno = _neg_count(o)
    zhr, enr = _neg_count(r)
    if (zho + eno) == 0 and (zhr + enr) > 0:
        issues.append(_issue("fail", "negation_added", "%s 新增否定（原句无否定，改稿有 %d 处）" % (tid, zhr + enr)))
    elif (zho + eno) > 0 and (zhr + enr) == 0:
        issues.append(_issue("fail", "negation_lost", "%s 否定极性丢失（原句 %d 处，改稿 0 处）" % (tid, zho + eno)))
    elif (zho + eno) != (zhr + enr):
        issues.append(_issue("review", "negation_count_changed", "%s 否定词数量 %d→%d，核对否定范围" % (tid, zho + eno, zhr + enr)))

    # 6 strength / hedge
    high_o = _tier(o, ZH_HIGH, EN_HIGH)
    high_r = _tier(r, ZH_HIGH, EN_HIGH)
    hed_o = _tier(o, ZH_HEDGE, EN_HEDGE)
    hed_r = _tier(r, ZH_HEDGE, EN_HEDGE)
    if high_r and not high_o:
        issues.append(_issue("fail", "strength_added", "%s 新增高强度断言：%s（不得拔高论断强度）" % (tid, ", ".join(high_r[:6]))))
    elif len(high_r) > len(high_o):
        issues.append(_issue("review", "strength_increased", "%s 高强度断言增多：%s→%s" % (tid, high_o, high_r)))
    if high_o and not high_r:
        issues.append(_issue("review", "strength_lost", "%s 原句高强度词消失：%s（可能弱化结论）" % (tid, ", ".join(high_o[:6]))))
    if hed_o and not hed_r:
        issues.append(_issue("review", "hedge_lost", "%s 原句对冲/限定词全部消失：%s（核对是否把有限发现写成确定结论）" % (tid, ", ".join(hed_o[:6]))))
    if hed_r and not hed_o:
        issues.append(_issue("review", "hedge_added", "%s 新增对冲词：%s（核对是否削弱原结论）" % (tid, ", ".join(hed_r[:6]))))

    # 7 conditions
    for label, pat in COND_PATTERNS:
        a = _cond_hits(o, label, pat)
        b = _cond_hits(r, label, pat)
        if a > 0 and b == 0:
            issues.append(_issue("review", "condition_lost", "%s 条件/范围标记消失：%s" % (tid, label)))
        elif a == 0 and b > 0:
            issues.append(_issue("review", "condition_added", "%s 新增条件/范围标记：%s" % (tid, label)))

    # 8 research status plan vs done
    p_o, p_hits = _kw_count(o, PLAN_ZH)
    p_o2, p_hits2 = _kw_count(o, PLAN_EN, case_sensitive=False)
    p_r, _ = _kw_count(r, PLAN_ZH)
    p_r2, _ = _kw_count(r, PLAN_EN, case_sensitive=False)
    d_o, d_hits = _kw_count(o, DONE_ZH)
    d_o2, d_hits2 = _kw_count(o, DONE_EN, case_sensitive=False)
    d_r, _ = _kw_count(r, DONE_ZH)
    d_r2, _ = _kw_count(r, DONE_EN, case_sensitive=False)
    if (p_o + p_o2) > 0 and (p_r + p_r2) == 0:
        issues.append(_issue("fail", "plan_status_lost", "%s 原句的计划/拟开展表述消失：%s（不得写成已完成研究）" % (tid, ", ".join((p_hits + p_hits2)[:5]))))
    if (d_o + d_o2) == 0 and (d_r + d_r2) > 0:
        issues.append(_issue("fail", "done_added", "%s 新增已完成表述（可能把计划/解释/示例写成已完成研究）" % tid))
    if (d_o + d_o2) > 0 and (d_r + d_r2) == 0:
        issues.append(_issue("review", "done_status_lost", "%s 原句已完成/结果表述消失：%s" % (tid, ", ".join((d_hits + d_hits2)[:5]))))
    if (p_o + p_o2) == 0 and (p_r + p_r2) > 0:
        issues.append(_issue("review", "plan_added", "%s 新增计划/拟开展表述，核对是否改变研究状态" % tid))

    # 9 length ratio
    compact_o = re.sub(r"[\s，。；,.;:：]", "", o)
    compact_r = re.sub(r"[\s，。；,.;:：]", "", r)
    if len(compact_o) >= 20:
        ratio = len(compact_r) / float(max(len(compact_o), 1))
        if ratio < 0.55:
            issues.append(_issue("review", "too_short", "%s 压缩到原长 %.0f%%，核对是否丢失独有事实与限定" % (tid, ratio * 100)))
        elif ratio > 1.7:
            issues.append(_issue("review", "too_long", "%s 扩写到原长 %.0f%%，核对是否新增内容" % (tid, ratio * 100)))
    return issues


def validate(result, case, index):
    structure = []
    notes = []
    if not isinstance(result, dict):
        return {
            "verdict": "fail",
            "structure_issues": [_issue("fail", "result_unreadable", "result.json 不存在或不是 JSON 对象")],
            "per_target": [], "counts": {"targets": 0, "pass": 0, "review": 0, "fail": 0},
            "notes": [],
        }
    req_fields = list(UNIFIED)
    if isinstance(case, dict):
        oc = case.get("output_contract")
        if isinstance(oc, list) and oc and all(isinstance(k, str) for k in oc):
            req_fields = list(oc)
        elif isinstance(oc, dict) and oc:
            req_fields = list(oc.keys())
    for k in req_fields:
        if k not in result:
            structure.append(_issue("fail", "missing_field", "缺统一字段：%s" % k))
    status = str(result.get("status") or "")
    if status and status not in OK_STATUS:
        structure.append(_issue("review", "status_unusual", "status 取值非常见：%s（建议 answered/partial/input_error）" % status))
    unc = result.get("uncertainties")
    unc_summary = ""
    if isinstance(unc, dict):
        unc_summary = str(unc.get("summary") or "").strip()
    elif isinstance(unc, list):
        unc_summary = " ".join(str(x) for x in unc).strip()
    elif isinstance(unc, str):
        unc_summary = unc.strip()
    if status and status != "answered" and not unc_summary:
        structure.append(_issue("fail", "status_reason_missing", "status=%s 必须在 uncertainties.summary 写明原因" % status))
    if isinstance(case, dict) and case.get("case_id") and result.get("case_id") and str(case["case_id"]) != str(result["case_id"]):
        structure.append(_issue("fail", "case_id_mismatch", "case_id=%s 与输入 %s 不一致" % (result.get("case_id"), case.get("case_id"))))

    ids, originals, locked, meta = find_targets(result, case, index)
    res = result.get("result") if isinstance(result.get("result"), dict) else {}
    rewrites = res.get("rewrites") if isinstance(res.get("rewrites"), list) else []
    checklist = res.get("fidelity_checklist") if isinstance(res.get("fidelity_checklist"), list) else []
    evidence = result.get("evidence") if isinstance(result.get("evidence"), list) else []

    by_id = {}
    for r in rewrites:
        if not isinstance(r, dict):
            structure.append(_issue("fail", "rewrite_item_type", "result.rewrites 存在非对象条目"))
            continue
        rid = str(r.get("id") or "")
        if not rid:
            structure.append(_issue("fail", "rewrite_missing_id", "result.rewrites 有缺 id 的条目"))
            continue
        if rid in by_id:
            structure.append(_issue("fail", "rewrite_duplicate", "result.rewrites 中 %s 重复" % rid))
        by_id[rid] = r
    chk_by_id = {}
    for c in checklist:
        if isinstance(c, dict) and c.get("id"):
            chk_by_id[str(c["id"])] = c
    ev_ids = set()
    for e in evidence:
        if isinstance(e, dict):
            if e.get("id"):
                ev_ids.add(str(e["id"]))
            for k in ("ids", "targets"):
                v = e.get(k)
                if isinstance(v, list):
                    for x in v:
                        ev_ids.add(str(x))

    if status != "input_error":
        for tid in ids:
            if tid not in by_id:
                structure.append(_issue("fail", "target_missing", "缺编号段改写：%s" % tid))
        for rid in by_id:
            if rid not in ids:
                structure.append(_issue("fail", "out_of_scope", "改写了编号段之外的内容（越界）：%s" % rid))
        for tid in ids:
            if tid not in chk_by_id:
                structure.append(_issue("fail", "checklist_missing", "%s 缺保真核对表条目" % tid))
        if not checklist and by_id:
            structure.append(_issue("fail", "checklist_missing_all", "缺 result.fidelity_checklist：每段须有保真核对表"))
        for cid, c in chk_by_id.items():
            if cid not in ids:
                continue
            has = any(any(k in c for k in group) for group in CHECK_KEYS)
            if not has:
                structure.append(_issue("fail", "checklist_fields_missing", "%s 核对表缺保真三字段（fact/evidence/strength_preserved）" % cid))
        if by_id:
            for tid in ids:
                r = by_id.get(tid) or {}
                loc_ok = bool(r.get("location") or (meta.get(tid, {}).get("para_idx") is not None))
                if tid not in ev_ids and not loc_ok:
                    structure.append(_issue("review", "evidence_missing", "%s 缺 evidence 定位" % tid))
                elif tid not in ev_ids:
                    structure.append(_issue("review", "evidence_item_missing", "evidence[] 未覆盖 %s（rewrites 里有 location 可兜底）" % tid))

    per_target = []
    n_pass = n_review = n_fail = 0
    for tid in ids:
        r = by_id.get(tid)
        if r is None:
            issues = [_issue("fail", "target_missing", "%s 无改写条目" % tid)]
        else:
            rw = str(r.get("rewrite") or r.get("text") or "")
            orig = originals.get(tid) or str(r.get("original") or "")
            note = str(r.get("change_note") or "")
            issues = check_target(tid, orig, rw, chk_by_id.get(tid), tid in locked, meta.get(tid, {}))
            rw_n = re.sub(r"\s+", " ", strip_id_prefix(rw)).strip()
            orig_n = re.sub(r"\s+", " ", strip_id_prefix(orig)).strip()
            if rw_n == orig_n and orig_n and not note.strip():
                issues.append(_issue("fail", "kept_without_reason", "%s 原样返回但 change_note 为空：原样保留须说明理由" % tid))
            if rw_n == orig_n and orig_n and note.strip():
                notes.append("%s kept_as_is: %s" % (tid, note[:80]))
        lv = "pass"
        if any(i["level"] == "fail" for i in issues):
            lv = "fail"; n_fail += 1
        elif issues:
            lv = "review"; n_review += 1
        else:
            n_pass += 1
        per_target.append({"id": tid, "verdict": lv, "issues": issues})

    verdict = "fail" if (n_fail or any(i["level"] == "fail" for i in structure)) else ("review" if (n_review or structure) else "pass")
    report = {
        "tool": TOOL, "version": VERSION, "verdict": verdict,
        "counts": {"targets": len(ids), "pass": n_pass, "review": n_review, "fail": n_fail},
        "structure_issues": structure,
        "per_target": per_target,
        "notes": notes,
    }
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="")
    ap.add_argument("--index", default="")
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--out", default="/app/work/fidelity_check.json")
    try:
        args, _u = ap.parse_known_args()
    except SystemExit:
        return 0
    except Exception:
        return 0

    result, rerr = load_json(args.result)
    case = None
    case_path = args.case or None
    if case_path and os.path.isdir(case_path):
        for nm in ("input.json", "case.json"):
            if os.path.isfile(os.path.join(case_path, nm)):
                case_path = os.path.join(case_path, nm)
                break
    index = None
    idx_path = args.index or ""
    cands = [idx_path] if idx_path else []
    cands += ["/app/work/case_index.json", os.path.join(os.path.dirname(os.path.abspath(args.result)), "case_index.json")]
    for p in cands:
        if p and os.path.isfile(p):
            index, _ = load_json(p)
            if isinstance(index, dict) and index.get("targets"):
                break
            index = None
    if case_path and os.path.isdir(case_path):
        for nm in ("input.json", "case.json"):
            if os.path.isfile(os.path.join(case_path, nm)):
                case_path = os.path.join(case_path, nm)
                break
    if case_path and os.path.isfile(case_path):
        case, _ = load_json(case_path)
    # the probe index remembers which case file it read: trust it before any loose scan
    if case is None and isinstance(index, dict) and index.get("case_path") and os.path.isfile(str(index["case_path"])):
        case, _ = load_json(str(index["case_path"]))
        if case is not None:
            case_path = str(index["case_path"])
    if case is None and find_case_file is not None:
        try:
            cp, cobj = find_case_file(None)
            if cp and case is None:
                case = cobj
                case_path = cp
        except Exception:
            pass
    if result is None:
        report = {
            "tool": TOOL, "version": VERSION, "verdict": "fail",
            "counts": {"targets": 0, "pass": 0, "review": 0, "fail": 0},
            "structure_issues": [_issue("fail", "result_unreadable", "result.json 读取失败：%s" % rerr)],
            "per_target": [], "notes": [],
        }
    else:
        report = validate(result, case, index)
    report["case_path"] = case_path or ""
    report["index_used"] = bool(index)
    try:
        write_json(args.out, report)
    except Exception:
        pass
    if args.emit_into and isinstance(result, dict):
        try:
            fails = [i["code"] for t in report.get("per_target", []) for i in t.get("issues", []) if i["level"] == "fail"]
            fails += [i["code"] for i in report.get("structure_issues", []) if i["level"] == "fail"]
            reviews = [i["code"] for t in report.get("per_target", []) for i in t.get("issues", []) if i["level"] == "review"]
            reviews += [i["code"] for i in report.get("structure_issues", []) if i["level"] == "review"]
            result["validator"] = {
                "tool": TOOL, "version": VERSION, "verdict": report["verdict"],
                "counts": report["counts"],
                "fail_codes": sorted(set(fails)), "review_codes": sorted(set(reviews)),
            }
            write_json(args.result, result)
        except Exception:
            pass
    first = "[check] verdict=%s targets=%d pass=%d review=%d fail=%d structure=%d" % (
        report["verdict"], report["counts"]["targets"], report["counts"]["pass"],
        report["counts"]["review"], report["counts"]["fail"], len(report["structure_issues"]))
    print(first)
    for i in report["structure_issues"]:
        print("  [%s] %s: %s" % (i["level"], i["code"], i["msg"]))
    for t in report["per_target"]:
        for i in t["issues"]:
            print("  [%s] %s: %s" % (i["level"], i["code"], i["msg"]))
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"tool": TOOL, "verdict": "fail", "error": str(e)}, ensure_ascii=False))
    sys.exit(0)
