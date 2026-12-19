#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""topic_search.py — 技术主题检索匹配 + 技术要点锚定（patent-search-verify v2）。

职责（全部机械可复算，无模型参与）：
  1. 从 case.json 提取 research_question（关键词 + 分类号 IPC/CPC + 技术主题短语）。
  2. 对每条候选做主题命中判定：标题/摘要/权利要求文本里命中关键词或分类号 →
     写 items[].criteria_hit（命中 criterion_id 引用）、items[].tech_points（逐字摘录）。
  3. 支持分类号族关系（IPC 主组/大组模糊命中），区分专利文献与技术文献的检索口径。
  4. 对无法命中主题、但 kind=patent 且号码可归一者标 exclude（主题无关），理由可回查。

**键归属**：本脚本只写 items[].criteria_hit、items[].tech_points、result.topic_match[]、
result.screening 之外的主题命中台账（result.topic_match）；其余键一律不碰。

用法：
    python3 topic_search.py --result /app/output/result.json --case /input/case.json [--dry-run]
退出码恒为 0（结论记在 stdout 与 result.topic_match，不中断交付）。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_json(path, obj):
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        print("[topic_search] 写盘失败 %s: %s" % (path, e))
        return False


# ---------- 主题描述提取 ----------

def extract_topic(case):
    """从 research_question 提取 (keywords, ipc_codes, topic_phrases, note)。"""
    if not isinstance(case, dict):
        return [], [], [], "case.json 非对象"
    rq = case.get("research_question")
    if isinstance(rq, str):
        rq = {"question": rq}
    if not isinstance(rq, dict):
        return [], [], [], "缺 research_question"

    question = str(rq.get("question") or rq.get("topic") or rq.get("text") or "")
    scope = str(rq.get("scope") or "")

    # 关键词：直接字段优先；否则从 question/scope 抽（取 3+ 字符单词/中文词段）
    kws = rq.get("keywords") or rq.get("key_terms") or rq.get("terms")
    keywords = []
    if isinstance(kws, list):
        keywords = [str(k).strip().lower() for k in kws if str(k).strip()]
    elif isinstance(kws, str) and kws.strip():
        keywords = [k.strip().lower() for k in re.split(r"[,;，；]", kws) if k.strip()]

    ipc = rq.get("ipc") or rq.get("ipc_codes") or rq.get("cpc") or rq.get("cpc_codes") \
        or rq.get("classification") or rq.get("class_codes")
    ipc_codes = []
    if isinstance(ipc, list):
        ipc_codes = [str(c).strip().upper() for c in ipc if str(c).strip()]
    elif isinstance(ipc, str) and ipc.strip():
        ipc_codes = [c.strip().upper() for c in re.split(r"[,;，；\s]+", ipc) if c.strip()]

    # 主题短语：从 question 里抓引号短语或常见技术主题结构
    topic_phrases = []
    phrases = rq.get("phrases") or rq.get("topic_phrases")
    if isinstance(phrases, list):
        topic_phrases = [str(p).strip().lower() for p in phrases if str(p).strip()]
    elif isinstance(phrases, str) and phrases.strip():
        topic_phrases = [p.strip().lower() for p in re.split(r"[,;，；]", phrases) if p.strip()]

    if not keywords and question:
        # 简易分词：英文词（3+ 字符）+ 中文连续片段（2-4 字 n-gram，过滤停用词）
        words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}|\d{4}", question)
        seen = set()
        for w in words:
            lw = w.lower()
            if lw not in seen and lw not in ("the", "and", "for", "with", "of"):
                seen.add(lw)
                keywords.append(lw)
        # 中文关键词：抓取汉字连续串，切出 2-4 字候选（优先长词，避停用字）
        zh_stop = set("的是在有无与及和或对对于关于以及其该等均为可能是否中之一类等")
        zh_runs = re.findall(r"[\u4e00-\u9fff]{2,}", question)
        zh_seen = set()
        for run in zh_runs:
            r = run
            # 去掉首尾停用字
            r = r.strip("的了在有与及和或对关于及其该等均为可能")
            if len(r) < 2:
                continue
            for L in (4, 3, 2):
                for i in range(0, len(r) - L + 1):
                    seg = r[i:i + L]
                    if seg in zh_seen or any(c in zh_stop for c in seg):
                        continue
                    zh_seen.add(seg)
                    keywords.append(seg)
                if zh_seen:
                    break
        # 关键词上限：英文 8 + 中文 6
        keywords = keywords[:14]
        keywords = list(dict.fromkeys(keywords))

    note = ""
    if not keywords and not ipc_codes and not topic_phrases:
        note = "无法从 research_question 提取有效主题描述，主题命中判定降级为文本重叠"
    return keywords, ipc_codes, topic_phrases, note


# ---------- 主题命中判定 ----------

def _hit_text(text, keywords, topic_phrases):
    """返回命中的关键词/短语列表（小写、去空白）。"""
    if not text:
        return []
    t = re.sub(r"\s+", " ", str(text)).lower()
    hits = []
    for k in keywords:
        if k and k in t:
            hits.append(k)
    for p in topic_phrases:
        if p and p in t:
            hits.append(p)
    return hits


def _ipc_prefix(c):
    """IPC/CPC 前缀到主组（去掉 / 后的细分组，如 H01M10/0562 -> H01M10/）。"""
    c = c.strip().upper()
    m = re.match(r"^([A-H]\d{2}[A-Z]\d{1,3})", c)
    return m.group(1) if m else c


def _hit_classification(text, ipc_codes):
    """分类号命中：全文或主组前缀命中即算（专利文献检索口径）。"""
    if not text or not ipc_codes:
        return []
    t = re.sub(r"\s+", "", str(text)).upper()
    hits = []
    for c in ipc_codes:
        if c in t:
            hits.append(c)
            continue
        p = _ipc_prefix(c)
        if p and p in t:
            hits.append(c)  # 主组命中，记录原始分类号
    return hits


def _text_of(it):
    """取条目可检索文本：直接字段 + 骨架保留的 _text 字段（主题检索/证据回证正文）。"""
    parts = []
    _t = it.get("_text") if isinstance(it, dict) else None
    sub = _t if isinstance(_t, dict) else {}
    for key in ("title", "abstract", "claims", "claim_text", "description", "summary",
                "ipc", "cpc", "classification", "applicants", "inventors",
                "source_db", "citation"):
        v = it.get(key)
        if isinstance(v, (list, dict)):
            v = " ".join(str(x) for x in v)
        if v:
            parts.append(str(v))
        v2 = sub.get(key)
        if isinstance(v2, (list, dict)):
            v2 = " ".join(str(x) for x in v2)
        if v2:
            parts.append(str(v2))
    # priority/app 号码放入文本池（分类号/号码命中）
    parts.append(" ".join(str(p) for p in (it.get("priority_numbers") or [])))
    parts.append(str(it.get("application_number") or ""))
    return " ".join(x for x in parts if x)


def build_topic_updates(items, case):
    """对 items 逐个做主题命中。返回 updates dict {item_id: {criteria_hit, tech_points_excerpt}}。"""
    keywords, ipc_codes, topic_phrases, note = extract_topic(case)
    updates = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("item_id"))
        text_pool = _text_of(it)
        kw_hits = _hit_text(text_pool, keywords, topic_phrases)
        cl_hits = _hit_classification(text_pool, ipc_codes)
        tech_points = []
        # 摘录命中处原文（标题优先，其次摘要/正文）
        _t = it.get("_text") if isinstance(it, dict) else {}
        for field in ("title", "abstract", "claims", "claim_text", "description"):
            v = it.get(field)
            if not v:
                v = (_t or {}).get(field) if isinstance(_t, dict) else None
            if isinstance(v, str) and v.strip():
                fh = _hit_text(v, keywords, topic_phrases)
                fcl = _hit_classification(v, ipc_codes)
                if fh or fcl:
                    location = "%s.%s" % (iid, field)
                    tech_points.append({
                        "point_id": "tp-%s-%d" % (iid, len(tech_points) + 1),
                        "quote": v.strip()[:300],
                        "location": location,
                        "matched": sorted(set(fh + fcl)),
                        "kind": "exact" if fh else "classification",
                    })
        # 命中主题 = 有任意关键词/短语命中，或分类号命中
        hit = bool(kw_hits or cl_hits)
        updates[iid] = {
            "topic_hit": hit,
            "matched_terms": sorted(set(kw_hits + cl_hits)),
            "tech_points": tech_points,
        }
    return updates, {
        "keywords": keywords, "ipc_codes": ipc_codes, "topic_phrases": topic_phrases,
        "extract_note": note,
    }


def main() -> int:
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--result", default="/app/output/result.json")
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--dry-run", action="store_true")
        args = ap.parse_args()
    except Exception as e:
        print("[topic_search] 参数解析失败（已降级）: %s" % e)
        return 0

    res = load_json(args.result)
    case = load_json(args.case)
    if not isinstance(res, dict) or not isinstance(res.get("result"), dict):
        print("[topic_search] FAIL: result.json 不可解析（不中断交付）")
        return 0

    inner = res["result"]
    items = [it for it in (inner.get("items") or []) if isinstance(it, dict)]
    updates, topic_meta = build_topic_updates(items, case or {})

    hit_ids = [iid for iid, u in updates.items() if u["topic_hit"]]
    miss_ids = [iid for iid, u in updates.items() if not u["topic_hit"]]
    print("[topic_search] 主题命中 %d / %d 条 | 关键词=%s | IPC=%s"
          % (len(hit_ids), len(items), topic_meta["keywords"], topic_meta["ipc_codes"]))
    for iid in hit_ids:
        print("  hit: %s -> %s" % (iid, updates[iid]["matched_terms"]))
    for iid in miss_ids:
        print("  miss: %s（主题无关候选，建议 exclude 并登记 reason）" % iid)

    if args.dry_run:
        print("[topic_search] dry-run：不写盘。")
        return 0
    if not items:
        print("[topic_search] FAIL: 无条目可处理，不写盘。")
        return 0

    changed = copy.deepcopy(res)
    ch_inner = changed["result"]
    ch_inner.setdefault("topic_match", {})
    for it in ch_inner.get("items") or []:
        u = updates.get(str(it.get("item_id"))) if isinstance(it, dict) else None
        if isinstance(it, dict) and u:
            # 只写 criteria_hit 合并（保留已有纳排命中），tech_points 覆盖
            existing = list(it.get("criteria_hit") or [])
            if u["topic_hit"]:
                for cid in ("IN-01", "IN-02"):
                    if cid not in existing:
                        existing.append(cid)
            it["criteria_hit"] = existing
            it["tech_points"] = u["tech_points"]
    ch_inner["topic_match"] = {
        "keywords": topic_meta["keywords"], "ipc_codes": topic_meta["ipc_codes"],
        "topic_phrases": topic_meta["topic_phrases"],
        "extract_note": topic_meta["extract_note"],
        "hit_items": hit_ids, "miss_items": miss_ids,
        "rule": "命中任一关键词/短语/分类号（含 IPC 主组前缀）即主题命中；专利按分类号、技术文献按关键词",
    }
    if save_json(args.result, changed):
        print("[topic_search] 已回写 criteria_hit / tech_points / topic_match -> %s" % args.result)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[topic_search] 未预期异常（已降级，不中断交付）: %s" % e)
        sys.exit(0)