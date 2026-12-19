#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""table_parse.py — 表格结构解析（re 矩形 / m-l 线段两路矢量线 → 网格 → 单元格文本归属）。

v3 重写要点：
  1. 矢量线不再只认 `re` 矩形算子：统一 tokenize 内容流，m/l/h 路径段与 re 四边都还原为线段，
     再按「共线聚类 + 区间合并」得到表格的横线 y 与竖线 x。无竖线的三线表不会被误判成表。
  2. 严格按页：/Type/Page 的 /Contents 逐页取内容流，表格带 page 号；
     用 pages-dir 里的页文本线坐标把每行文字按 (x,y) 归入单元格（不是模型猜）。
  3. 输出可复核：cells 二维文本 + 每页网格线统计（供 verify_check 独立复算）+ Markdown 表；
     可与 result.json 的表格题注按页配对写入 grid（--result）。

用法： python3 table_parse.py --pdf <pdf> --pages-dir /app/work/pages --out-dir /app/output \
          [--result /app/output/result.json]
输出： <out>/tables.json、<out>/tables.md。退出码恒 0。
"""
import argparse
import bisect
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import pdf_extract as PX
except Exception:
    PX = None

TABCAP_RE = re.compile(r"^\s*(Tab(?:le)?\.?|表)\s*(\d+)\s*[.:：]?\s*(.*)$", re.I)
TOKEN_RE = re.compile(rb"(-?\d+(?:\.\d+)?)|([A-Za-z*\'\"]+)")
STR_RE = re.compile(rb"\((?:\\.|[^()\\])*\)")
HEX_RE = re.compile(rb"<[0-9A-Fa-f\s]*>")
PAINT_OPS = ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n")


# ---------------- 逐页内容流 ----------------

def _page_contents(objs):
    """按 /Type/Page 对象号排序返回每页内容流 bytes（/Contents 单引用或数组）。"""
    pages = []
    for num, body in objs.items():
        if re.search(rb"/Type\s*/Page\b", body) and not re.search(rb"/Type\s*/Pages\b", body):
            buf = b""
            m = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
            refs = []
            if m:
                refs = [int(m.group(1))]
            else:
                m2 = re.search(rb"/Contents\s*\[(.*?)\]", body, re.DOTALL)
                if m2:
                    refs = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", m2.group(1))]
            for cn in refs:
                if cn in objs:
                    for filt, raw in PX._streams_in(objs[cn]):
                        try:
                            buf += PX._decode_stream(raw, filt) + b"\n"
                        except Exception:
                            pass
            pages.append((num, buf))
    pages.sort(key=lambda x: x[0])
    return [buf for _n, buf in pages]


# ---------------- 矢量线段提取 ----------------

def _segments(content):
    """把路径构造算子还原为线段 [(x1,y1,x2,y2)]；覆盖 m/l/h/re。先剥掉文本串避免误命中。"""
    clean = STR_RE.sub(b" ", content)
    clean = HEX_RE.sub(b" ", clean)
    segs = []
    nums = []
    cur = None
    start = None
    for m in TOKEN_RE.finditer(clean):
        g1 = m.group(1)
        if g1 is not None:
            try:
                nums.append(float(g1))
            except Exception:
                pass
            if len(nums) > 8:
                nums = nums[-8:]
            continue
        op = m.group(2).decode("latin-1")
        if op == "m":
            if len(nums) >= 2:
                cur = (nums[-2], nums[-1])
                start = cur
            nums = []
        elif op == "l":
            if len(nums) >= 2:
                p = (nums[-2], nums[-1])
                if cur is not None:
                    segs.append((cur[0], cur[1], p[0], p[1]))
                cur = p
            nums = []
        elif op == "re":
            if len(nums) >= 4:
                x, y, w, h = nums[-4:]
                if w > 1 and h > 1:
                    x0, y0, x1, y1 = x, y, x + w, y + h
                    segs.extend([(x0, y0, x1, y0), (x1, y0, x1, y1),
                                 (x1, y1, x0, y1), (x0, y1, x0, y0)])
            nums = []
        elif op == "h":
            if cur is not None and start is not None:
                segs.append((cur[0], cur[1], start[0], start[1]))
                cur = start
            nums = []
        elif op in PAINT_OPS:
            cur = None
            start = None
            nums = []
        else:
            nums = []
    return segs


def _split_lines(segs):
    hs, vs = [], []
    for (x1, y1, x2, y2) in segs:
        if abs(y1 - y2) <= 0.6 and abs(x2 - x1) >= 2:
            hs.append((y1, min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) <= 0.6 and abs(y2 - y1) >= 2:
            vs.append((x1, min(y1, y2), max(y1, y2)))
    return hs, vs


def _merge_collinear(items, tol=2.5, gap=4.0):
    """把共线且区间相接/重叠的线段合并成一条长线，返回 [(coord, lo, hi)]。"""
    items = sorted(items)
    groups = []
    for c, lo, hi in items:
        placed = False
        for g in groups:
            if abs(c - g["c"]) <= tol and not (lo > g["hi"] + gap or hi < g["lo"] - gap):
                g["n"] += 1
                g["c"] = g["c"] + (c - g["c"]) / g["n"]
                g["lo"] = min(g["lo"], lo)
                g["hi"] = max(g["hi"], hi)
                placed = True
                break
        if not placed:
            groups.append({"c": c, "lo": lo, "hi": hi, "n": 1})
    groups.sort(key=lambda g: g["c"])
    return [(round(g["c"], 2), round(g["lo"], 2), round(g["hi"], 2)) for g in groups]


def _detect_tables(segs):
    """由线段集合找出网格：竖线按 y 区间重叠连通成组，组内取 xs 与覆盖其 y 范围的横线 ys。"""
    hs, vs = _split_lines(segs)
    hlines = _merge_collinear(hs)   # (y, xmin, xmax)
    vlines = _merge_collinear(vs)   # (x, ymin, ymax)
    if len(hlines) < 2 or len(vlines) < 2:
        return [], {"h_lines": len(hlines), "v_lines": len(vlines)}
    parent = list(range(len(vlines)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(len(vlines)):
        xi, yi0, yi1 = vlines[i]
        for j in range(i + 1, len(vlines)):
            xj, yj0, yj1 = vlines[j]
            ov = min(yi1, yj1) - max(yi0, yj0)
            mn = min(yi1 - yi0, yj1 - yj0)
            if ov >= 0.5 * max(1.0, mn):
                union(i, j)
    comps = {}
    for i in range(len(vlines)):
        comps.setdefault(find(i), []).append(vlines[i])

    tables = []
    for _root, vs_ in comps.items():
        if len(vs_) < 2:
            continue
        xs = sorted(set(round(v[0], 1) for v in vs_))
        xs_m = []
        for x in xs:
            if not xs_m or x - xs_m[-1] > 2.0:
                xs_m.append(x)
        xs = xs_m
        ymin = min(v[1] for v in vs_)
        ymax = max(v[2] for v in vs_)
        xlo, xhi = xs[0], xs[-1]
        ys_raw = []
        for (y, lo, hi) in hlines:
            if not (ymin - 3 <= y <= ymax + 3):
                continue
            ov = min(hi, xhi) - max(lo, xlo)
            if ov >= 0.6 * max(1.0, xhi - xlo):
                ys_raw.append(y)
        ys = []
        for y in sorted(ys_raw):
            if not ys or y - ys[-1] > 2.0:
                ys.append(y)
        rows, cols = len(ys) - 1, len(xs) - 1
        if rows < 1 or cols < 1 or rows * cols < 2:
            continue
        if rows == 1 and cols == 1:
            continue
        tables.append({"rows": rows, "cols": cols, "x_lines": xs, "y_lines": ys})
    tables.sort(key=lambda t: (-t["y_lines"][-1], t["x_lines"][0]))
    return tables, {"h_lines": len(hlines), "v_lines": len(vlines)}


# ---------------- 单元格文本归属 ----------------

def _fill_cells(lines, xs, ys):
    rows, cols = len(ys) - 1, len(xs) - 1
    cells = [["" for _ in range(cols)] for _ in range(rows)]
    tol = 2.0
    used = 0
    for l in sorted(lines, key=lambda l: (-(l.get("y") or 0), l.get("x") or 0)):
        x, y = l.get("x"), l.get("y")
        if x is None or y is None:
            continue
        if not (xs[0] - tol <= x <= xs[-1] - 0.5):
            continue
        if not (ys[0] - 1.0 <= y <= ys[-1] - 1.0):
            continue
        c = bisect.bisect_right(xs, x) - 1
        rb = bisect.bisect_right(ys, y) - 1
        if c < 0 or c >= cols or rb < 0:
            continue
        rb = min(rb, rows - 1)
        r = rows - 1 - rb
        t = str(l.get("text") or "").strip()
        if not t:
            continue
        cells[r][c] = (cells[r][c] + " " + t).strip()
        used += 1
    return cells, used


def _match_caption(lines, ys):
    """在表格上方找最近的表题注（Table N / 表 N）。"""
    best = None
    top = ys[-1]
    for l in lines:
        y = l.get("y")
        if y is None or y < top:
            continue
        t = str(l.get("text") or "")
        m = TABCAP_RE.match(t)
        if m:
            if best is None or y < best[0]:
                best = (y, m.group(0).strip(), "Table %s" % m.group(2))
    if best:
        return best[2], best[1]
    return None, None


def _md_cell(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ").strip()


def to_markdown(table):
    cells = table.get("cells") or []
    if not cells:
        return ""
    ncol = max(len(r) for r in cells)
    head = cells[0] + [""] * (ncol - len(cells[0]))
    out = ["| " + " | ".join(_md_cell(c) for c in head) + " |",
           "|" + "---|" * ncol]
    for r in cells[1:]:
        rr = r + [""] * (ncol - len(r))
        out.append("| " + " | ".join(_md_cell(c) for c in rr) + " |")
    return "\n".join(out)


# ---------------- 主流程 ----------------

def _load_pages(pages_dir, pdf_path):
    """读 pdf_extract 的页文本线；找不到时返回空映射（只出网格骨架）。"""
    pages = []
    if pages_dir and os.path.isdir(pages_dir):
        stem = os.path.splitext(os.path.basename(pdf_path))[0]
        cands = [stem + ".json"]
        try:
            cands += [f for f in sorted(os.listdir(pages_dir))
                      if f.endswith(".json") and f not in ("pdf_pages.json", "verify_check.json")]
        except Exception:
            pass
        for fn in cands:
            p = os.path.join(pages_dir, fn)
            if os.path.isfile(p):
                try:
                    doc = json.load(open(p, encoding="utf-8"))
                    pages = doc.get("pages") or []
                    break
                except Exception:
                    pages = []
    return {int(p.get("no")): p.get("lines") or [] for p in pages if isinstance(p, dict)}


def build_tables(pdf_path, pages_dir=None):
    data = open(pdf_path, "rb").read()
    objs = PX._split_objects(data)
    contents = _page_contents(objs)
    page_lines = _load_pages(pages_dir, pdf_path)
    tables = []
    page_stats = []
    seen_all = {"h_lines": 0, "v_lines": 0}
    for pno, content in enumerate(contents, start=1):
        segs = _segments(content)
        grids, stat = _detect_tables(segs)
        seen_all["h_lines"] += stat["h_lines"]
        seen_all["v_lines"] += stat["v_lines"]
        lines = page_lines.get(pno, [])
        for gi, g in enumerate(grids, start=1):
            cells, used = _fill_cells(lines, g["x_lines"], g["y_lines"])
            cap_id, cap_text = _match_caption(lines, g["y_lines"])
            filled = sum(1 for row in cells for c in row if c)
            t = {
                "table_id": cap_id or ("Table@p%d#%d" % (pno, gi)),
                "caption": cap_text,
                "page": pno,
                "rows": g["rows"],
                "cols": g["cols"],
                "x_lines": g["x_lines"],
                "y_lines": g["y_lines"],
                "cells": cells,
                "filled_cells": filled,
                "text_lines_assigned": used,
                "grid_kind": "ruled",
            }
            t["markdown"] = to_markdown(t)
            tables.append(t)
        page_stats.append({"page": pno, "segments": len(segs),
                           "h_lines": stat["h_lines"], "v_lines": stat["v_lines"],
                           "n_tables": len(grids)})
    note = ""
    if not contents:
        note = "未解析到 /Type/Page 内容流（PDF 结构异常）"
    elif not tables:
        if seen_all["v_lines"] < 2:
            note = "未发现竖线网格（可能为插图/流式排版/三线表无行线），不臆造表格结构"
        else:
            note = "检出线段但未构成 >=2 行列网格"
    return tables, page_stats, note


def merge_into_result(result_path, tables):
    """把网格按页配对到 result.result.tables 的题注条目（同页优先）。"""
    if not result_path or not os.path.isfile(result_path) or not tables:
        return 0
    try:
        r = json.load(open(result_path, encoding="utf-8"))
        inner = r.get("result")
        if not isinstance(inner, dict):
            return 0
        tabs = inner.get("tables")
        if not isinstance(tabs, list):
            tabs = []
            inner["tables"] = tabs
        by_page = {}
        for t in tables:
            by_page.setdefault(t["page"], []).append(dict(t))
        filled = 0
        for entry in tabs:
            if not isinstance(entry, dict):
                continue
            pg = entry.get("page")
            if pg in by_page and by_page[pg]:
                g = by_page[pg].pop(0)
                entry["grid"] = {"rows": g["rows"], "cols": g["cols"],
                                 "x_lines": g["x_lines"], "y_lines": g["y_lines"],
                                 "cells": g["cells"], "table_id": g["table_id"]}
                filled += 1
        for pg, gs in by_page.items():
            for g in gs:
                tabs.append({"id": g["table_id"], "caption": g.get("caption"),
                             "page": pg,
                             "grid": {"rows": g["rows"], "cols": g["cols"],
                                      "x_lines": g["x_lines"], "y_lines": g["y_lines"],
                                      "cells": g["cells"], "table_id": g["table_id"]}})
                filled += 1
        if filled:
            r.setdefault("changes", []).append({"step": "table_grid_filled",
                                                "note": "表格网格已并入 result.result.tables（%d 张）" % filled})
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return filled
    except Exception:
        return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--pages-dir", default="/app/work/pages")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--result", default=None)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    tables, page_stats, note = [], [], ""
    if PX is None:
        note = "pdf_extract 不可用（同目录缺失），仅能输出空结果"
    elif not os.path.isfile(args.pdf):
        note = "PDF 不存在: %s" % args.pdf
    else:
        try:
            tables, page_stats, note = build_tables(args.pdf, args.pages_dir)
        except Exception as e:
            note = "table grid parse error: %s" % e

    result = {"n_tables": len(tables), "tables": tables,
              "pages": page_stats, "note": note}
    with open(os.path.join(args.out_dir, "tables.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    with open(os.path.join(args.out_dir, "tables.md"), "w", encoding="utf-8") as f:
        f.write("# 表格结构解析（矢量线网格 + 单元格文本归属）\n\n")
        if not tables:
            f.write("（未检出带网格线的表格。）\n")
        for i, t in enumerate(tables, 1):
            cap = (" — %s" % t["caption"]) if t.get("caption") else ""
            f.write("## 表 %d（%s，page %d，%d 行 × %d 列）%s\n\n"
                    % (i, t["table_id"], t["page"], t["rows"], t["cols"], cap))
            f.write(t.get("markdown") or "")
            f.write("\n\n")

    merged = 0
    if args.result:
        merged = merge_into_result(args.result, tables)

    print(json.dumps({"n_tables": len(tables),
                      "pages_with_tables": sorted(set(t["page"] for t in tables)),
                      "filled_cells": sum(t["filled_cells"] for t in tables),
                      "merged_result": merged, "note": note}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[table_parse] unexpected (degraded): %s" % e)
        sys.exit(0)
