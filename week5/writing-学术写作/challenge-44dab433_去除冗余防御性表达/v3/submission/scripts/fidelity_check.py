#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fidelity_check.py (v3) — 改稿保真核对（原稿 ↔ 修订稿 ↔ 研究记录，纯标准库）。

v3 相对 v2 的修正：v2 只比对 changes[].original/revised 的要素计数，
不检查「修订稿整体是否丢原稿的数字/必要限定」「是否冒出原稿没有的数字」「original 是否真在原稿里」。
v3 做五道机器核对：
  D1 原稿数字不得在修订稿中消失（丢失 → FAIL）
  D2 修订稿不得出现原稿与研究记录都没有的数字（疑构造 → FAIL）
  D3 受保护要素（设计边界/阴性结果/报告限制/数据比较/后续建议/引文）的原词不得在修订稿中消失（→ FAIL）
  D4 changes[] 每处 original 必须逐字出自原稿、revised 必须出现在修订稿（删除类除外，须给删除锚句）→ 否则 FAIL
  D5 长度/段落数合理性（修订稿相对原稿过短或过长 → REVIEW，不当 FAIL）

用法：
  python3 fidelity_check.py --result /app/output/result.json \
      [--draft /app/work/draft.txt] [--records /app/work/records.txt] \
      [--out /app/work/fidelity_report.json]
  （--draft 缺省时尝试 result 同一目录/工作目录的 draft.txt；没有则只做 changes 自检）
退出码恒 0，判据看 verdict (pass/review/fail)。
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True

NUM_RE = re.compile(r"\d+(?:\.\d+)?")
PCT_RE = re.compile(r"\d+(?:\.\d+)?\s*[%％]")

# 受保护要素锚词（与 defensive_scan 必要限定同口径，抽取"原词"）
ANCHOR_RULES = [
    ("N1设计边界", re.compile(r"(非随机|观察性|横断面|病例对照|队列|随机化|随机对照|RCT|盲法|单中心|单臂|回顾性|前瞻性|样本量|n\s*=\s*\d+)")),
    ("N2阴性结果", re.compile(r"(不显著|无显著差异|无统计学意义|未(检出|发现|观察到)|未见(明显|显著)|阴性结果)")),
    ("N3报告限制", re.compile(r"(局限|限制|不足|无法排除|无法确定|无法校正|无法外推|未能排除|失访|随访时间较短|随访时间短|外推需谨慎|不能直接外推)")),
    ("N4比较对象", re.compile(r"(与[^，。]{0,12}(相比|比较|对照)|较[^，。]{0,10}(提高|降低|增加|减少|优于|劣于)|高于|低于|优于|劣于)")),
    ("N5后续建议", re.compile(r"(今后|未来|下一步|后续应|后续可|建议进一步|建议开展|接下来)")),
    ("N5引文", re.compile(r"(\[\d+(?:[-,]\d+)*\]|转引自|引自)")),
]


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def compact(s):
    """去掉空白与 markdown 装饰，便于「逐字出现在」比较。"""
    s = s or ""
    s = re.sub(r"[#*_`>]+", "", s)
    s = re.sub(r"\s+", "", s)
    return s


def norm_num(x):
    try:
        f = float(x)
        return ("%g" % f)
    except Exception:
        return x


def nums_of(text):
    return {norm_num(m) for m in NUM_RE.findall(text or "")}


def anchors_of(text):
    out = []
    for kind, pat in ANCHOR_RULES:
        for m in pat.finditer(text or ""):
            w = m.group(0)
            if w and w not in out:
                out.append((kind, w))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--draft", default=None)
    ap.add_argument("--records", default=None)
    ap.add_argument("--out", default="/app/work/fidelity_report.json")
    a = ap.parse_args()

    rep = {"tool": "fidelity_check", "version": "3.0", "verdict": "pass",
           "checks": [], "warnings": [], "summary": ""}
    try:
        res = load(a.result) or {}
        result = res.get("result") if isinstance(res.get("result"), dict) else {}
        text = result.get("text") or result.get("draft") or ""
        if not isinstance(text, str):
            text = str(text)
        # draft/records 定位
        draft_path = a.draft
        if not draft_path:
            for cand in (os.path.join(os.path.dirname(os.path.abspath(a.result)), "draft.txt"),
                         os.path.join(os.path.dirname(os.path.abspath(a.result)), "..", "work", "draft.txt"),
                         os.path.join(os.getcwd(), "draft.txt")):
                if os.path.isfile(cand):
                    draft_path = cand
                    break
        draft = read(draft_path) if draft_path else ""
        records = read(a.records) if a.records else ""
        if not records and draft_path:
            rec_cand = os.path.join(os.path.dirname(os.path.abspath(draft_path)), "records.txt")
            if os.path.isfile(rec_cand):
                records = read(rec_cand)
        rep["draft_used"] = bool(draft.strip())
        rep["records_used"] = bool(records.strip())
        rep["draft_chars"] = len(draft)
        rep["revised_chars"] = len(text)

        ctext = compact(text)

        # D1 原稿数字 → 修订稿必须保留
        if draft.strip():
            miss_nums = []
            for nm in nums_of(draft):
                # 统计出现次数：出现次数减少也算丢失? 这里只查是否完全消失
                if nm not in ctext:
                    miss_nums.append(nm)
            rep["checks"].append({"id": "D1_draft_numbers_kept",
                                  "passed": not miss_nums,
                                  "missing": miss_nums[:40],
                                  "note": "" if not miss_nums else "原稿数字在修订稿中消失（不得删数据）"})
            if miss_nums:
                rep["verdict"] = "fail"

            # D2 修订稿不得引入原稿/记录之外的新数字
            allowed = nums_of(draft) | nums_of(records)
            new_nums = sorted(n for n in nums_of(text) if n not in allowed)
            rep["checks"].append({"id": "D2_no_new_numbers",
                                  "passed": not new_nums, "new_numbers": new_nums[:40],
                                  "note": "" if not new_nums else "修订稿出现原稿与研究记录都没有的数字（疑构造）"})
            if new_nums:
                rep["verdict"] = "fail"

            # D3 受保护要素锚词不得消失
            lost_anchor = []
            for kind, w in anchors_of(draft):
                if compact(w) not in ctext:
                    lost_anchor.append({"kind": kind, "anchor": w})
            rep["checks"].append({"id": "D3_protected_anchors_kept",
                                  "passed": not lost_anchor, "lost": lost_anchor[:50],
                                  "note": "" if not lost_anchor else "受保护要素原词在修订稿中消失（删了必要限定/数据比较/建议/引文）"})
            if lost_anchor:
                rep["verdict"] = "fail"

            # D5 长度合理性（只 review）
            if len(draft.strip()) >= 80:
                ratio = len(text.strip()) / float(len(draft.strip()))
                rep["checks"].append({"id": "D5_length_ratio", "passed": True,
                                      "ratio": round(ratio, 3),
                                      "note": "修订稿长度/原稿长度"})
                if ratio < 0.55 or ratio > 1.6:
                    rep["warnings"].append("修订稿与原稿长度比 %.2f 偏离较大（删过多或扩写过多），请人工确认" % ratio)
                    if rep["verdict"] == "pass":
                        rep["verdict"] = "review"

        # D4 changes 逐条核对（original⊂原稿，revised⊂修订稿）
        changes = result.get("changes")
        if not isinstance(changes, list):
            changes = res.get("changes") if isinstance(res.get("changes"), list) else []
        cdraft = compact(draft)
        bad_orig, bad_rev = [], []
        for i, c in enumerate(changes):
            if not isinstance(c, dict):
                continue
            orig = str(c.get("original") or "")
            rev = str(c.get("revised") or "")
            loc = c.get("location") or ("changes[%d]" % i)
            is_del = (not rev.strip()) or rev.strip() in ("（删除）", "(删除)", "删除")
            if orig.strip() and cdraft and compact(orig) not in cdraft:
                bad_orig.append({"location": loc, "original": orig[:80]})
            if not is_del and rev.strip() and ctext and compact(rev) not in ctext:
                bad_rev.append({"location": loc, "revised": rev[:80]})
        rep["checks"].append({"id": "D4_changes_grounded",
                              "passed": not bad_orig and not bad_rev,
                              "original_not_in_draft": bad_orig[:20],
                              "revised_not_in_text": bad_rev[:20],
                              "note": "" if (not bad_orig and not bad_rev)
                              else "changes 的 original 必须逐字出自原稿、revised 必须出现在修订稿（改错位置会误导复核）"})
        if bad_orig or bad_rev:
            rep["verdict"] = "fail"
        rep["n_changes"] = len(changes)
        if not changes:
            rep["warnings"].append("changes 为空：仅当原稿已合适（保持原样）时合法，需在 evidence 说明")
    except Exception as e:
        rep["verdict"] = "fail"
        rep["warnings"].append("fidelity_check 异常: %s: %s" % (type(e).__name__, e))

    fails = [c for c in rep["checks"] if not c.get("passed")]
    rep["summary"] = ("FAIL %d 项 / 共 %d 项核对" % (len(fails), len(rep["checks"]))) if fails else \
                     ("全部 %d 项核对通过%s" % (len(rep["checks"]), "（有 review 提示）" if rep["verdict"] == "review" else ""))
    try:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"verdict": rep["verdict"], "summary": rep["summary"]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
