#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""segment_units.py — 文献翻译 Step1：确定性分段与段号/定位生成（纯标准库，0 模型请求）。

输入：PDF（内置纯标准库 pdf_text 提取，逐页文本线 x/y）或 txt/md（可含 `--- page N ---` 分页或空行分段）。
输出：/app/work/units.json（翻译单元列表：unit_id/kind/location/page_start/page_end/section/src/words）
      /app/work/segment_map.csv（unit_id,kind,location,src_text）
规则：
  - 阅读顺序：单栏按 y 降序；双栏页（x 聚两簇）先左栏后右栏。
  - 页眉页脚：纯页码行 + 跨页重复页首/页尾带剔除（不进翻译单元）。
  - 单元类型：title/abstract/section/paragraph/figure_caption/table_caption/equation/reference。
  - 段号：正文类 P001 起；图注 F01；表题 T01；公式 E01；参考文献 R001。
  - 定位 p{页}c{栏}p{页内块序}；跨页段 location 用区间 "p2c1p5-p3c1p1"。
  - 文字块粘合：行尾连字符且下行小写 → 去连字符拼接；否则空格拼接；段间空行或垂直间距 >1.45×中位行距 → 新段。

usage: python3 segment_units.py --input-root /input --work-dir /app/work [--out /app/work/units.json]
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import pdf_text as PT
except Exception:
    PT = None

HEAD_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|摘要|Introduction|引言|Methods?|Materials? and Methods?|"
    r"Results?|结果|Discussion|讨论|Conclusions?|结论|References|Bibliography|参考文献|"
    r"Acknowledge?ments?|致谢|Appendix|附录|Supporting Information|Background|背景)\b.{0,60}$", re.I)
NUM_HEAD_RE = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+[A-Z][^.;]{2,70}$")
FIG_RE = re.compile(r"^\s*(?:Figure|Fig\.?|图)\s*\d+\s*[.:：]?", re.I)
TAB_RE = re.compile(r"^\s*(?:Table|Tab\.?|表)\s*\d+\s*[.:：]?", re.I)
PAGENUM_RE = re.compile(r"^\s*(?:page\s*)?\d{1,4}\s*$", re.I)
REF_HEAD_RE = re.compile(r"^\s*(References|Bibliography|参考文献)\s*$", re.I)
REF_ITEM_RE = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.\s+[A-Z])")
MATH_RE = re.compile(r"[=<>≤≥×÷±√∑∫∏αβγδεζηθλμνξπρσςτφχψω]")
EQ_NUM_RE = re.compile(r"\(\s*\d{1,3}\s*\)\s*$")
ABSTRACT_RE = re.compile(r"^\s*(Abstract|摘要)\b", re.I)


def load_pages(material):
    if material.lower().endswith(".pdf") and PT is not None:
        doc = PT.extract_pdf(material)
        pages = [{"no": p["no"], "lines": [dict(l) for l in p["lines"]]} for p in doc["pages"]]
        return pages, "pdf_text_layer"
    raw = open(material, encoding="utf-8", errors="replace").read()
    pages = []
    cur = []
    for line in raw.replace("\r\n", "\n").split("\n"):
        m = re.match(r"^\s*-{2,}\s*page\s+(\d+)\b.*-{2,}\s*$", line, re.I)
        if m:
            pages.append(cur)
            cur = []
            continue
        cur.append(line)
    pages.append(cur)
    out = []
    for i, lines in enumerate(pages, 1):
        ls = []
        y = 0.0
        for ln in lines:
            if ln.strip() == "":
                ls.append({"x": 0.0, "y": None, "text": ""})
                y -= 10.0
            else:
                ls.append({"x": 0.0, "y": y, "text": ln})
                y -= 10.0
        out.append({"no": i, "lines": ls})
    if len(out) > 1 and not any(len(p["lines"]) for p in out[1:]):
        out = [{"no": 1, "lines": [dict(x) for x in out[0]["lines"]]}]
    return out, "plain_text"


def clean_pages(pages):
    """去空行 + 页眉页脚（纯页码 / 跨页重复页首页尾带）。"""
    text_pages = {}
    for p in pages:
        for l in p["lines"]:
            t = str(l.get("text") or "").strip()
            y = l.get("y")
            if not t or y is None:
                continue
            if y > 730 or y < 70:
                text_pages.setdefault(t, set()).add(p["no"])
    repeated = set(t for t, nos in text_pages.items() if len(nos) >= 2)

    cleaned = []
    removed = 0
    for p in pages:
        ls = []
        for l in p["lines"]:
            t = str(l.get("text") or "").strip()
            if t == "":
                ls.append({"x": l.get("x", 0.0), "y": None, "text": ""})
                continue
            y = l.get("y")
            if PAGENUM_RE.match(t) and y is not None and (y < 70 or y > 730):
                removed += 1
                continue
            if t in repeated and y is not None and (y > 730 or y < 70):
                removed += 1
                continue
            ls.append({"x": float(l.get("x") or 0.0), "y": y, "text": t})
        cleaned.append({"no": p["no"], "lines": ls})
    return cleaned, removed


def two_col_mid(lines):
    xs = sorted(l["x"] for l in lines if l.get("x", 0) > 0)
    if len(lines) < 6 or not xs:
        return None
    lo, hi = xs[0], xs[-1]
    if hi - lo < 100:
        return None
    mid = (lo + hi) / 2.0
    left = [x for x in xs if x < mid]
    right = [x for x in xs if x >= mid]
    if len(left) >= 3 and len(right) >= 3:
        return mid
    return None


def classify_line(text, in_refs):
    t = text.strip()
    if not t:
        return "blank"
    if FIG_RE.match(t):
        return "figure_caption"
    if TAB_RE.match(t):
        return "table_caption"
    if (REF_HEAD_RE.match(t) or HEAD_RE.match(t) or NUM_HEAD_RE.match(t)) \
            and len(t) <= 70 and not t.rstrip().endswith("."):
        return "section"
    if in_refs:
        return "reference"
    if MATH_RE.search(t) and (("=" in t) or EQ_NUM_RE.search(t)) and len(t) < 160:
        return "equation"
    if EQ_NUM_RE.search(t) and len(t) < 80 and re.search(r"[A-Za-z]\s*[=(\[]", t):
        return "equation"
    return "text"


def median_dy(lines_by_key):
    dys = []
    for _k, seq in lines_by_key.items():
        ys = [l["y"] for l in seq if l.get("y") is not None]
        for a, b in zip(ys, ys[1:]):
            d = a - b
            if 2 < d < 60:
                dys.append(d)
    if not dys:
        return 12.0
    dys.sort()
    return dys[len(dys) // 2]


def build_blocks(pages):
    P = []  # list of dict(page,col,kind,lines[],para_break)
    in_refs_state = [False]
    for p in pages:
        lines = [l for l in p["lines"] if str(l.get("text") or "").strip() != "" or l.get("text") == ""]
        real = [l for l in lines if str(l.get("text") or "").strip()]
        mid = two_col_mid(real)
        by_col = {1: [], 2: []} if mid is not None else {1: []}
        for l in lines:
            if not str(l.get("text") or "").strip():
                by_col.setdefault(1, []).append(l)
                continue
            c = 2 if (mid is not None and l["x"] >= mid) else 1
            by_col.setdefault(c, []).append(l)
        for c in sorted(by_col.keys()):
            seq = by_col[c]
            mdy = median_dy({(p["no"], c): seq})
            par_gap = (mdy + 2.0) if mdy <= 14 else (1.25 * mdy)
            cur = None
            prev_y = None
            for l in seq:
                t = str(l.get("text") or "")
                if t.strip() == "":
                    if cur is not None and cur["kind"] in ("text", "paragraph"):
                        cur["para_break"] = True
                        cur = None
                    continue
                kind = classify_line(t, in_refs_state[0])
                y = l.get("y")
                gap = (prev_y - y) if (prev_y is not None and y is not None) else None
                if kind == "text":
                    new_par = False
                    if cur is None or cur["kind"] not in ("text", "paragraph"):
                        new_par = True
                    elif cur.get("para_break"):
                        new_par = True
                    elif gap is not None and gap > par_gap:
                        new_par = True
                    if new_par:
                        cur = {"page": p["no"], "col": c, "kind": "text", "lines": [t],
                               "para_break": False, "y": y}
                        P.append(cur)
                    else:
                        prev_t = cur["lines"][-1]
                        if prev_t.endswith("-") and len(t) > 0 and (t[0].islower() or t[0].isdigit()):
                            cur["lines"][-1] = prev_t[:-1]
                            cur["lines"].append(t)
                        else:
                            cur["lines"].append(t)
                elif kind == "reference":
                    if cur is not None and cur["kind"] == "reference" and not REF_ITEM_RE.match(t) and \
                            not (gap is not None and gap > par_gap):
                        cur["lines"].append(t)
                    else:
                        cur = {"page": p["no"], "col": c, "kind": "reference", "lines": [t],
                               "para_break": False, "y": y}
                        P.append(cur)
                elif kind == "section":
                    cur = {"page": p["no"], "col": c, "kind": "section", "lines": [t],
                           "para_break": False, "y": y}
                    P.append(cur)
                    in_refs_state[0] = bool(REF_HEAD_RE.match(t.strip()))
                else:
                    cur = {"page": p["no"], "col": c, "kind": kind, "lines": [t],
                           "para_break": False, "y": y}
                    P.append(cur)
                prev_y = y
    return P


def finalize(P):
    units = []
    counters = {"P": 0, "F": 0, "T": 0, "E": 0, "R": 0}
    kind_map = {"title": "P", "abstract": "P", "section": "P", "paragraph": "P",
                "figure_caption": "F", "table_caption": "T", "equation": "E", "reference": "R"}
    loc_seq = {}
    section = None
    title_done = False
    for b in P:
        txt = " ".join(x if not x.endswith("-") else x for x in b["lines"]).strip()
        if b["lines"] and b["lines"][-1].endswith("-") and len(b["lines"]) > 1:
            txt = " ".join(b["lines"]).strip()
        txt = re.sub(r"\s+", " ", txt).strip()
        if not txt:
            continue
        kind = b["kind"]
        if kind == "section":
            section = txt
        if kind == "text":
            if ABSRACT_START(txt):
                kind = "abstract"
            elif not title_done and b["page"] == 1 and len(txt) < 220:
                kind = "title"
                title_done = True
            else:
                kind = "paragraph"
        elif kind in ("figure_caption", "table_caption"):
            pass
        key = (b["page"], b["col"])
        loc_seq[key] = loc_seq.get(key, 0) + 1
        loc = "p%dc%dp%d" % (b["page"], b["col"], loc_seq[key])
        pref = kind_map.get(kind, "P")
        counters[pref] += 1
        uid = "%s%03d" % (pref, counters[pref]) if pref in ("P", "R") else "%s%02d" % (pref, counters[pref])
        units.append({"unit_id": uid, "kind": kind, "location": loc,
                      "page_start": b["page"], "page_end": b["page"],
                      "section": section, "src": txt, "words": len(txt.split())})
    return units


def ABSRACT_START(t):
    return bool(ABSTRACT_RE.match(t))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--input", default=None)
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)

    material = args.input
    if not material:
        cands = []
        for dp, dn, files in os.walk(args.input_root):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for fn in sorted(files):
                if fn.lower().endswith((".pdf", ".txt", ".md")):
                    cands.append(os.path.join(dp, fn))
        pdfs = [c for c in cands if c.lower().endswith(".pdf")]
        material = pdfs[0] if pdfs else (cands[0] if cands else None)
    if not material or not os.path.isfile(material):
        print(json.dumps({"error": "material_not_found", "input_root": args.input_root}, ensure_ascii=False))
        return 0

    pages, tsrc = load_pages(material)
    n_pages = len(pages)
    cleaned, hf_removed = clean_pages(pages)
    blocks = build_blocks(cleaned)
    units = finalize(blocks)
    for i, u in enumerate(units):
        u["seq"] = i + 1
    # 跨页段：上一页末段未以终止标点结束且本页首段小写开头 → 合并（保留原定位区间）
    merged = []
    for u in units:
        if merged:
            a = merged[-1]
            ends_open = not re.search(r"[.?!:。？！：]$", a["src"]) and len(a["src"]) > 30
            starts_lower = bool(u["src"]) and (u["src"][0].islower() or u["src"][0] in "-—")
            if a["kind"] == "paragraph" and u["kind"] == "paragraph" and ends_open and starts_lower \
                    and u["page_start"] > a["page_end"] and u["seq"] == a["seq"] + 1:
                a["src"] = re.sub(r"-\s*$", "", a["src"]) + (" " if not a["src"].endswith("-") else "") + u["src"]
                a["src"] = re.sub(r"\s+", " ", a["src"]).strip()
                a["page_end"] = u["page_end"]
                a["location"] = a["location"] + "-" + u["location"]
                a["words"] = len(a["src"].split())
                a["merged_from"] = u["unit_id"]
                continue
        merged.append(u)
    units = merged

    chars = sum(len(u["src"]) for u in units)
    note = ""
    if chars == 0:
        tsrc = "none"
        note = "no_text_layer: 未提取到文字层（扫描件或纯图片 PDF），请改用 ocr-tool 后重试"
    by_kind = {}
    for u in units:
        by_kind[u["kind"]] = by_kind.get(u["kind"], 0) + 1
    out = {"source": {"file": material, "pages": n_pages, "chars": chars, "text_source": tsrc,
                      "header_footer_removed": hf_removed, "note": note},
           "units": units,
           "stats": {"total_units": len(units), "by_kind": by_kind,
                     "words": sum(u["words"] for u in units)}}
    out_path = args.out or os.path.join(args.work_dir, "units.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.work_dir, "segment_map.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["unit_id", "kind", "location", "src_text"])
        for u in units:
            w.writerow([u["unit_id"], u["kind"], u["location"], u["src"]])
    print(json.dumps({"pages": n_pages, "text_source": tsrc, "hf_removed": hf_removed,
                      "units": len(units), "by_kind": by_kind, "chars": chars,
                      "note": note, "out": out_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
