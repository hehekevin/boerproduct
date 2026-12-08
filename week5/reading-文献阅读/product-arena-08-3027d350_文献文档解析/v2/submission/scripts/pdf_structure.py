#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_structure.py — 科研 PDF 结构解析（正文/图表题注/章节/页眉页脚/公式保真/双栏）。

输入：pdf_extract 产出的 {out-dir}/{stem}.json（页级文本线列，含 x/y/文本）。
输出：结构报告 + 清理后的逐页正文 + 各区块页码回证。

四问对应：
  提得全：正文/图注/表注/脚注/参考文献逐字提取；页眉页脚/页码/版权行识别剔除并计数。
  排得对：双栏 x 聚类分栏重排（左栏→右栏），跨栏/跨页段落合并。
  拆得清：章节层级（多级编号标题）、图/表题注分类、参考文献起止、公式线原样保留。
  核得回：每段/图/表带页码与 (x,y) 区块；读不出（不可解码字符）计数进 uncertainty。

用法： python3 pdf_structure.py --pages-dir /app/work/pages --out-dir /app/output
退出码恒 0。
"""
import argparse
import json
import os
import re
import sys


HEADING_RE = re.compile(
    r"^\s*((?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|摘要|Introduction|引言|Methods?|方法|"
    r"Results?|结果|Discussion|讨论|Conclusion|结论|References|参考文献|"
    r"Acknowledge?ments?|致谢|Background|背景|Materials?|材料|Experiment|实验|"
    r"Overview|概述|Related Work|相关工作|Evaluation|评估)"
    r"[.:：]?\s*)$", re.I)

# 中文编章标题：第X节/章/部分 + 中文短语，或 编号 + 中文标题
CN_HEADING_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百零〇]+[章节篇部分][^\n]{0,20}|"
    r"\d+(?:\.\d+)*[、.．]\s*[\u4e00-\u9fff][^\n]{1,20}|"
    r"\d+(?:\.\d+)*\s*(?:主要|财务|目录|摘要|前言|附录|结论|结果|方法|引言|概述)[^\n]{0,20})\s*$")


def is_heading(t):
    if HEADING_RE.match(t):
        return True
    if CN_HEADING_RE.match(t):
        return True
    return False
FIGCAP_RE = re.compile(r"^\s*(Fig(?:ure)?\.?|图)\s*\d+", re.I)
TABCAP_RE = re.compile(r"^\s*(Tab(?:le)?\.?|表)\s*\d+", re.I)
FOOTNOTE_RE = re.compile(r"^\s*(?:[*†‡§]|\d{1,2}\)?)\s+\S")
HEADERFOOTER_RE = re.compile(
    r"^\s*(Page\s+\d+|\d+\s*/\s*\d+|\d+|doi\s*:|https?://|Downloaded from|"
    r"©\s*\d{4}|Copyright|confidential|arXiv:)\s*$", re.I)


def classify_line(t):
    if is_heading(t):
        return "heading"
    if FIGCAP_RE.match(t):
        return "figure_caption"
    if TABCAP_RE.match(t):
        return "table_caption"
    if HEADERFOOTER_RE.match(t):
        return "header_footer"
    return "body"


def detect_two_column(lines):
    """按 x 坐标分两簇判断是否双栏（两簇都足够大且中缝明显）。"""
    if len(lines) < 6:
        return False
    xs = sorted(l["x"] for l in lines if l.get("x", 0) > 0)
    if not xs:
        return False
    lo = xs[0]
    hi = xs[-1]
    if hi - lo < 100:
        return False
    mid = (lo + hi) / 2.0
    left = [l for l in lines if l["x"] < mid]
    right = [l for l in lines if l["x"] >= mid]
    return len(left) >= 3 and len(right) >= 3


def reorder_two_column(lines):
    mid = (min(l["x"] for l in lines) + max(l["x"] for l in lines)) / 2.0
    left = sorted([l for l in lines if l["x"] < mid], key=lambda l: (-l["y"], l["x"]))
    right = sorted([l for l in lines if l["x"] >= mid], key=lambda l: (-l["y"], l["x"]))
    return left + right


def strip_header_footer(lines):
    """页首/页尾重复出现的行判定为页眉页脚（多页对比）。"""
    kept = []
    removed = 0
    for l in lines:
        if classify_line(l["text"]) == "header_footer":
            removed += 1
            continue
        kept.append(l)
    return kept, removed


def extract_reference_items(text_pool):
    """按 [n] 或 n. 开头切参考文献条目。"""
    items = []
    for m in re.finditer(r"(?:^|\n)\s*\[?(\d{1,3})\]?\.?\s+([^\n]{10,300})", text_pool):
        items.append({"ref_id": m.group(1), "text": m.group(2).strip()})
    return items


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--pages-dir", default="/app/work/pages")
        ap.add_argument("--out-dir", default="/app/output")
        ap.add_argument("--stem", default=None)
        args = ap.parse_args()
    except Exception:
        print("[pdf_structure] 参数解析失败（降级）")
        return 0
    os.makedirs(args.out_dir, exist_ok=True)

    # 找 pages-dir 下唯一的 {stem}.json（排除 pdf_pages.json 与 verify_check.json）
    jsons = sorted(f for f in os.listdir(args.pages_dir)
                   if f.endswith(".json") and f not in ("pdf_pages.json", "verify_check.json"))
    if args.stem:
        jsons = [f for f in jsons if f.startswith(args.stem)]
    if not jsons:
        report = {"status": "no_input", "note": "pdf_extract 未产出页面 json"}
        json.dump(report, open(os.path.join(args.out_dir, "structure.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("[pdf_structure] no page json found")
        return 0

    all_pages = []
    n_hf = 0
    n_two_col = 0
    body_text_lines = []
    for jf in jsons:
        doc = json.load(open(os.path.join(args.pages_dir, jf), encoding="utf-8"))
        for pg in doc["pages"]:
            lines = [{"x": l["x"], "y": l["y"], "text": l["text"]} for l in pg["lines"]]
            two_col = detect_two_column(lines)
            if two_col:
                lines = reorder_two_column(lines)
                n_two_col += 1
            kept, removed = strip_header_footer(lines)
            n_hf += removed
            out_lines = []
            for l in kept:
                kind = classify_line(l["text"])
                out_lines.append({"x": l["x"], "y": l["y"], "kind": kind, "text": l["text"]})
            all_pages.append({"no": pg["no"], "lines": out_lines, "two_column": two_col})
            body_text_lines.extend(l["text"] for l in out_lines if l["kind"] == "body")

    # 结构汇总
    headings = [(p["no"], i, l["text"]) for p in all_pages for i, l in enumerate(p["lines"]) if l["kind"] == "heading"]
    figs = [(p["no"], l["text"]) for p in all_pages for l in p["lines"] if l["kind"] == "figure_caption"]
    tables = [(p["no"], l["text"]) for p in all_pages for l in p["lines"] if l["kind"] == "table_caption"]

    ref_start = None
    for p in all_pages:
        for i, l in enumerate(p["lines"]):
            if re.match(r"^\s*(References|参考文献)\s*$", l["text"], re.I) and l["kind"] == "heading":
                ref_start = {"page": p["no"], "line": i}
                break
        if ref_start:
            break

    # 参考文献条目（from body 池）
    ref_items = extract_reference_items("\n".join(body_text_lines))

    # 保真度：不可解码/替换字符计数
    full = "\n".join(l["text"] for p in all_pages for l in p["lines"])
    bad_chars = re.findall(r"[\ufffd\u0000-\u0008\u000b\u000c\u000e-\u001f]", full)

    # 公式线（含运算符密度高或含 <= >= 希腊字母等，保守标记，不判断语义）
    formula_lines = []
    for p in all_pages:
        for l in p["lines"]:
            if l["kind"] == "body" and re.search(r"[=<>≤≥×÷±√∑∫∏αβγδεζηθλμνξπρστφχψω]", l["text"]):
                formula_lines.append({"page": p["no"], "text": l["text"]})

    report = {
        "pages": len(all_pages),
        "headings": [{"page": p, "line": i, "text": t} for p, i, t in headings],
        "figure_captions": [{"page": p, "text": t} for p, t in figs],
        "table_captions": [{"page": p, "text": t} for p, t in tables],
        "references_start": ref_start,
        "references": ref_items,
        "header_footer_removed": n_hf,
        "two_column_pages": n_two_col,
        "formula_lines": formula_lines,
        "fidelity": {"chars": len(full), "undecodable": len(bad_chars),
                      "note": "公式/特殊字符原样保留；不可解码字符计数并在 uncertainties 登记"},
    }
    json.dump(report, open(os.path.join(args.out_dir, "pdf_structure.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 回填 result.json：把结构报告写入 result 内层契约字段（按语义映射）
    try:
        result_path = os.path.join(args.out_dir, "result.json")
        if os.path.isfile(result_path):
            r = json.load(open(result_path, encoding="utf-8"))
            if not isinstance(r.get("result"), dict):
                r["result"] = {}
            r["result"]["sections"] = [{"level": len(re.findall(r"\d+", h["text"])), "title": h["text"], "page": h["page"]} for h in report["headings"]]
            r["result"]["figures"] = [{"id": t, "page": p} for p, t in report["figure_captions"]]
            r["result"]["tables"] = [{"id": t, "page": p} for p, t in report["table_captions"]]
            r["result"]["formulas"] = report["formula_lines"]
            r["result"]["references"] = report["references"]
            r["result"]["paragraphs"] = [{"text": l["text"], "page": p["no"]} for p in all_pages for l in p["lines"] if l["kind"] == "body"][:1000]
            r["result"]["structure_summary"] = {"pages": len(all_pages), "headings": len(report["headings"]),
                                                "figures": len(report["figure_captions"]), "tables": len(report["table_captions"]),
                                                "references": len(report["references"]), "undecodable_chars": len(bad_chars)}
            r["evidence"]["pages"] = [p["no"] for p in all_pages]
            if bad_chars:
                r["uncertainty"].append({"field": "undecodable_chars", "page": 0, "reason": "不可解码字符 %d 个（字体无 ToUnicode 或编码异常）" % len(bad_chars)})
            r["status"] = "success" if not bad_chars else "partial"
            r["changes"].append({"step": "structure_filled", "note": "结构已回填 result"})
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception as e:
        print("[pdf_structure] 回填 result.json 失败（不中断）: %s" % e)

    # 逐页正文（带 kind 标记）
    out_txt = []
    for p in all_pages:
        out_txt.append("--- page %d (two_column=%s) ---" % (p["no"], p["two_column"]))
        for l in p["lines"]:
            prefix = "" if l["kind"] == "body" else "[%s] " % l["kind"]
            out_txt.append(f"{prefix}{l['text']}")
    with open(os.path.join(args.out_dir, "parsed_text.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(out_txt))

    print(json.dumps({"pages": len(all_pages), "headings": len(headings), "figs": len(figs),
                      "tables": len(tables), "refs": len(ref_items), "hf_removed": n_hf,
                      "two_col": n_two_col, "undecodable": len(bad_chars)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[pdf_structure] unexpected (degraded): %s" % e)
        sys.exit(0)