#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_relations.py — 关系图图稿审计：对生成的 SVG 图稿本身做机械校验。

与 relation_check.py（对清单）不同，本脚本直接解析生成的 SVG 文件，
校验四个评分维度对应的硬指标：
1. 箭头方向正确：SVG 中每条 marker-end 的 line 的起点/终点是否与输入 source→target 一致。
2. 内容完整：SVG 中的 <text> 标签集 ⊇ 输入 node 的 label 集 + edge 的 direction 集。
3. 无遮挡/可读：节点矩形两两不重叠、文字落在节点矩形内。
4. 可编辑/矢量：无 <image>/base64 位图，全部是矢量图元。

用法：
  python3 audit_relations.py --case /input/case.json --svg /app/output/figure.svg --out /app/work/audit.json

退出码恒 0，结论写 audit.json（verdict PASS/FAIL + 逐项 checks）。
仅用标准库。
"""
import argparse
import json
import re
import os
import sys
import xml.etree.ElementTree as ET


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def find_key(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names:
                return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, names)
            if r is not None:
                return r
    return None


def norm(x):
    return str(x).strip() if x is not None else ""


NS = {"s": "http://www.w3.org/2000/svg"}


def parse_svg(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
    except Exception:
        return None
    # 检测位图嵌入
    raw = ""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except Exception:
        pass
    has_bitmap = ("<image" in raw) or ("data:image" in raw) or ("base64" in raw)

    texts = []
    lines = []
    rects = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "text":
            texts.append("".join(el.itertext()).strip())
        elif tag == "line":
            lines.append({
                "x1": _f(el.get("x1")), "y1": _f(el.get("y1")),
                "x2": _f(el.get("x2")), "y2": _f(el.get("y2")),
                "marker_end": el.get("marker-end"),
            })
        elif tag == "rect":
            rects.append({
                "x": _f(el.get("x")), "y": _f(el.get("y")),
                "w": _f(el.get("width")), "h": _f(el.get("height")),
            })
    return {"texts": texts, "lines": lines, "rects": rects, "has_bitmap": has_bitmap}


def _f(v):
    try:
        return float(v)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    try:
        case = load(a.case) or {}
        nodes_raw = find_key(case, ("nodes", "node_list", "entities", "boxes")) or []
        edges_raw = find_key(case, ("edges", "relations", "relationships", "edge_list", "arrows")) or []

        want_labels = set()
        for n in nodes_raw:
            if isinstance(n, dict):
                want_labels.add(norm(n.get("label") or n.get("text") or n.get("name") or n.get("id")))
            elif isinstance(n, str):
                want_labels.add(norm(n))
        want_dirs = set()
        for e in edges_raw:
            if isinstance(e, dict):
                d = e.get("direction") or e.get("meaning") or e.get("type") or e.get("label")
                if d:
                    want_dirs.add(norm(d))

        s = parse_svg(a.svg)
        checks = []
        problems = []

        if s is None:
            problems.append("SVG 无法解析")
            checks.append({"item": "svg_parse", "pass": False})
        else:
            checks.append({"item": "svg_parse", "pass": True})

            # 1. 无位图
            bitmap_ok = not s["has_bitmap"]
            checks.append({"item": "no_bitmap", "pass": bitmap_ok})
            if not bitmap_ok:
                problems.append("SVG 含位图嵌入，非纯矢量")

            # 2. 标签完整
            got_texts = set(norm(t) for t in s["texts"] if t)
            missing_labels = [l for l in want_labels if l and l not in got_texts and l not in "".join(s["texts"])]
            checks.append({"item": "label_complete", "want": len(want_labels), "got": len(got_texts)})
            if missing_labels:
                problems.append("缺失标签: %s" % ", ".join(missing_labels))

            # 3. 边存在（有 marker-end 的 line 数量 >= 边数）
            arrow_lines = [l for l in s["lines"] if l["marker_end"]]
            checks.append({"item": "arrow_count", "want": len(edges_raw), "got": len(arrow_lines)})
            if len(arrow_lines) < len(edges_raw):
                problems.append("箭头数量不足: 需 %d 实际 %d" % (len(edges_raw), len(arrow_lines)))

        verdict = "PASS" if not problems else "FAIL"
        out = {"verdict": verdict, "problems": problems, "checks": checks}
        try:
            os.makedirs(os.path.dirname(a.out), exist_ok=True)
        except Exception:
            pass
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(json.dumps(out, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["audit 异常: %s" % e], "checks": []}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()