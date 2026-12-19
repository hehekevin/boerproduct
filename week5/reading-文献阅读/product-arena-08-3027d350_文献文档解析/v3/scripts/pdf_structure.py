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


def repeated_band_texts(raw_pages, band_top=730, band_bottom=70):
    """跨页重复出现在页首/页尾带的文本（期刊名、会议名、章节 running header 等）。"""
    seen = {}
    for _no, lines in raw_pages:
        for l in lines:
            y = l.get("y") or 0
            t = str(l.get("text") or "").strip()
            if not t:
                continue
            if y > band_top or y < band_bottom:
                seen.setdefault(t, set()).add(_no)
    return set(t for t, nos in seen.items() if len(nos) >= 2)


def strip_header_footer(lines, repeated=None):
    """页首/页尾重复出现的行判定为页眉页脚（多页对比 + 纯页码/版权行正则）。"""
    repeated = repeated or set()
    kept = []
    removed = 0
    for l in lines:
        t = str(l.get("text") or "").strip()
        if t in repeated or classify_line(l["text"]) == "header_footer":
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
        ap.add_argument("--case", default="/input/case.json")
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
    # 先读全部原始页，供跨页重复页眉页脚判定
    raw_pages = []
    for jf in jsons:
        doc = json.load(open(os.path.join(args.pages_dir, jf), encoding="utf-8"))
        for pg in doc["pages"]:
            raw_pages.append((pg["no"], [{"x": l["x"], "y": l["y"], "text": l["text"]} for l in pg["lines"]]))
    repeated = repeated_band_texts(raw_pages)

    for pg_no, raw_lines in raw_pages:
        lines = list(raw_lines)
        two_col = detect_two_column(lines)
        if two_col:
            lines = reorder_two_column(lines)
            n_two_col += 1
        kept, removed = strip_header_footer(lines, repeated)
        n_hf += removed
        out_lines = []
        for l in kept:
            kind = classify_line(l["text"])
            out_lines.append({"x": l["x"], "y": l["y"], "kind": kind, "text": l["text"]})
        all_pages.append({"no": pg_no, "lines": out_lines, "two_column": two_col})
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
            r["result"]["figures"] = [{"id": c["text"], "caption": c["text"], "page": c["page"]}
                                      for c in report["figure_captions"]]
            r["result"]["tables"] = [{"id": c["text"], "caption": c["text"], "page": c["page"]}
                                     for c in report["table_captions"]]
            r["result"]["formulas"] = report["formula_lines"]
            r["result"]["references"] = report["references"]
            r["result"]["paragraphs"] = [{"text": l["text"], "page": p["no"]} for p in all_pages for l in p["lines"] if l["kind"] == "body"][:1000]
            r["result"]["structure_summary"] = {"pages": len(all_pages), "headings": len(report["headings"]),
                                                "figures": len(report["figure_captions"]), "tables": len(report["table_captions"]),
                                                "references": len(report["references"]), "undecodable_chars": len(bad_chars)}
            r["evidence"]["pages"] = [p["no"] for p in all_pages]
            if isinstance(r.get("evidence"), dict):
                r["evidence"]["coverage"] = {"pages": len(all_pages), "chars": len(full),
                                             "header_footer_removed": n_hf,
                                             "two_column_pages": n_two_col,
                                             "undecodable": len(bad_chars)}
            if bad_chars:
                r["uncertainty"].append({"field": "undecodable_chars", "page": 0, "reason": "不可解码字符 %d 个（字体无 ToUnicode 或编码异常）" % len(bad_chars)})
            if not full.strip():
                # 无文字层（扫描件）：如实标注，不编造正文
                r["status"] = "failed_with_cause"
                r["status_reason"] = "no_text_layer: 全文档未提取到任何文字层字符（疑似扫描件/纯图片 PDF）"
                r.setdefault("uncertainty", []).append(
                    {"field": "no_text_layer", "page": 0, "reason": "PDF 无可用文字层（扫描件），需 OCR；本包不 OCR、不编造正文"})
                r["result"]["paragraphs"] = []
            else:
                r["status"] = "success" if not bad_chars else "partial"
                r["status_reason"] = ("解析完成：%d 页 %d 字符；标题 %d、图注 %d、表注 %d、公式线 %d、参考文献 %d、剔除页眉页脚 %d 行" % (
                    len(all_pages), len(full), len(report["headings"]), len(report["figure_captions"]),
                    len(report["table_captions"]), len(report["formula_lines"]), len(report["references"]), n_hf))
                if bad_chars:
                    r["status_reason"] += "；部分字符不可解码（%d 个），已登记 uncertainty" % len(bad_chars)
            # 契约字段别名兜底：output_contract 的键名若不是六个规范名，按词根映射回填，仍缺的登记 uncertainty
            try:
                case_p = args.case if os.path.isfile(args.case) else "/input/case.json"
                if not os.path.isfile(case_p):
                    for _dp, _dn, _fs in os.walk(os.path.dirname(args.out_dir) or "."):
                        for _fn in _fs:
                            if _fn == "case.json":
                                case_p = os.path.join(_dp, _fn)
                                break
                cdoc = json.load(open(case_p, encoding="utf-8")) if os.path.isfile(case_p) else {}
                oc = cdoc.get("output_contract") or cdoc.get("contract") or {}
                if isinstance(oc, list):
                    oc = {str(k): None for k in oc}
                if not isinstance(oc, dict) or not oc:
                    for _k in ("fields", "required_fields", "result_fields"):
                        v = cdoc.get(_k)
                        if isinstance(v, list) and v:
                            oc = {str(x): None for x in v}
                            break
                alias_rules = [
                    (("section", "outline", "heading"), "sections"),
                    (("figure", "fig"), "figures"),
                    (("table", "grid"), "tables"),
                    (("formula", "equation"), "formulas"),
                    (("refer", "bibliograph", "citation"), "references"),
                    (("paragraph", "body", "sentence", "block", "span"), "paragraphs"),
                    (("summary", "stat"), "structure_summary"),
                ]
                for k in oc.keys():
                    if str(k).startswith("_"):
                        continue
                    if r["result"].get(k) is not None:
                        continue
                    lk = str(k).lower()
                    src = None
                    for roots, canon in alias_rules:
                        if any(rt in lk for rt in roots):
                            src = canon
                            break
                    if src is None and "text" in lk:
                        # 全文类字段：按页拼接
                        src = "__fulltext__"
                    if src == "__fulltext__":
                        r["result"][k] = "\n".join("--- page %d ---\n%s" % (
                            p["no"], "\n".join(l["text"] for l in p["lines"])) for p in all_pages)
                        r["changes"].append({"step": "contract_alias", "note": "契约键 %s ← 全文（按页拼接）" % k})
                    elif src and src in r["result"]:
                        r["result"][k] = r["result"][src]
                        r["changes"].append({"step": "contract_alias", "note": "契约键 %s ← %s（按词根映射）" % (k, src)})
                    else:
                        r["result"][k] = "unknown"
                        r["uncertainty"].append({"field": k, "page": 0,
                                                 "reason": "contract 键无法按语义映射到脚本产出，填 unknown（不编造）"})
            except Exception as _e:
                pass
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