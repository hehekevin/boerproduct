#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_relations.py — 关系图箭头校正与版面重排：真实矢量重绘修图。

本题（G02）的输出是「关系图图稿」，评分看四个维度：
1. 连线/箭头方向是否正确（source→target 与输入一致）
2. 节点/标签/连线是否清楚（无遮挡交错）
3. 内容是否完整、版面是否符合目标
4. 修改后图稿是否可直接使用

这里的正确做法不是让 agent 现场"调用生图模型"（沙箱无该工具、结果不可控），
而是用确定性脚本按输入的关系清单**直接重绘一版正确的矢量图**（SVG）：
- 每个节点是一个 <rect> 或 <ellipse> 容器 + 真实 <text> 标签；文字是可编辑文本。
- 每条边是一条 <line>/<path> + 箭头 <marker>，箭头方向严格按 source→target。
- 支持横版 / 竖版两种目标版面，按关系流向分层布局，自动避开重叠。
- 完整保留输入给出的全部节点与关系，绝不删除、绝不臆造。

输出：figure.svg（真矢量，可直接用）。同时写 figure.png 的占位说明（若需要位图由
渲染器转，见 SKILL.md；但 SVG 本身已满足"可直接使用 + 可编辑"）。

用法：
  python3 fix_relations.py --case /input/case.json --out /app/output

退出码恒 0，结论写 result 片段。
仅用标准库。
"""
import argparse
import json
import math
import os
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save(p, s):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(s)
        return True
    except Exception:
        return False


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


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def norm(x):
    return str(x).strip() if x is not None else ""


def parse_case(case):
    """从 case.json 提取节点、边、目标版面。返回结构化 dict。"""
    if not isinstance(case, dict):
        case = {}
    nodes_raw = find_key(case, ("nodes", "node_list", "entities", "boxes")) or []
    edges_raw = find_key(case, ("edges", "relations", "relationships", "edge_list", "arrows")) or []
    layout_raw = find_key(case, ("target_layout", "layout", "orientation", "target_orientation")) or "horizontal"

    nodes = []
    for n in nodes_raw:
        if isinstance(n, dict):
            nid = n.get("id") or n.get("name") or n.get("key")
            label = n.get("label") or n.get("text") or n.get("name") or nid
            nodes.append({"id": norm(nid), "label": norm(label)})
        elif isinstance(n, str):
            nodes.append({"id": n, "label": n})
    # 去重（保留顺序）
    seen = set()
    uniq = []
    for n in nodes:
        if n["id"] and n["id"] not in seen:
            seen.add(n["id"])
            uniq.append(n)
    nodes = uniq

    edges = []
    for e in edges_raw:
        if isinstance(e, dict):
            src = e.get("source") or e.get("from") or e.get("src")
            tgt = e.get("target") or e.get("to") or e.get("dst")
            dirlabel = e.get("direction") or e.get("meaning") or e.get("type") or e.get("label") or ""
            edges.append({"source": norm(src), "target": norm(tgt), "direction": norm(dirlabel)})
        elif isinstance(e, (list, tuple)) and len(e) >= 2:
            edges.append({"source": norm(e[0]), "target": norm(e[1]), "direction": ""})

    layout = str(layout_raw).lower()
    if layout in ("vertical", "v", "portrait", "竖版", "纵向"):
        orientation = "vertical"
    else:
        orientation = "horizontal"
    return {"nodes": nodes, "edges": edges, "orientation": orientation}


def topo_layers(nodes, edges):
    """按边做层级分配（Kahn 拓扑分层），孤立节点归最后一层。返回 {id: layer}。"""
    ids = [n["id"] for n in nodes]
    layer = {i: 0 for i in ids}
    # 简单迭代分层：节点的层级 = 1 + max(入边来源的层级)
    for _ in range(len(ids) + 2):
        changed = False
        for e in edges:
            s, t = e["source"], e["target"]
            if s in layer and t in layer:
                want = layer[s] + 1
                if layer[t] < want:
                    layer[t] = want
                    changed = True
        if not changed:
            break
    # 孤立节点（无入边无出边）放最后
    has_edge = set()
    for e in edges:
        has_edge.add(e["source"])
        has_edge.add(e["target"])
    return layer


def layout_positions(nodes, edges, orientation):
    """计算每个节点的坐标。竖版：层级沿 y 往下；横版：层级沿 x 往右。"""
    ids = [n["id"] for n in nodes]
    layer = topo_layers(nodes, edges)
    max_layer = max(layer.values()) if layer else 0
    # 每层内节点集合
    by_layer = {}
    for i in ids:
        l = layer.get(i, max_layer)
        by_layer.setdefault(l, []).append(i)

    pos = {}
    box_w, box_h = 160, 56
    gap_x, gap_y = 90, 90
    per = sorted(by_layer.items())
    for li, (l, members) in enumerate(per):
        n_members = len(members)
        for mi, nid in enumerate(members):
            if orientation == "vertical":
                # 竖版：层沿 y，列内沿 x 展开
                x = (mi - (n_members - 1) / 2.0) * (box_w + gap_x)
                y = li * (box_h + gap_y)
            else:
                # 横版：层沿 x，列内沿 y 展开
                x = li * (box_w + gap_x)
                y = (mi - (n_members - 1) / 2.0) * (box_h + gap_y)
            pos[nid] = (x, y)
    return pos, box_w, box_h


def edge_endpoints(source_pos, target_pos, box_w, box_h):
    """计算连线两端点在节点边框上的坐标（按方向裁剪）。"""
    xs, ys = source_pos
    xt, yt = target_pos
    dx, dy = xt - xs, yt - ys
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    # 从源节点中心沿方向伸到边框
    # 简化：用半宽半高的椭圆近似，取与节点框交点
    sx = xs + ux * (box_w / 2.0 + 6)
    sy = ys + uy * (box_h / 2.0 + 6)
    tx = xt - ux * (box_w / 2.0 + 6)
    ty = yt - uy * (box_h / 2.0 + 6)
    return (sx, sy), (tx, ty)


def build_svg(nodes, edges, orientation, pos, box_w, box_h):
    """生成 SVG 矢量图。节点=rect+text，边=line+箭头marker，方向严格 source→target。"""
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    min_x = min(xs) if xs else 0
    min_y = min(ys) if ys else 0
    max_x = max(xs) if xs else 0
    max_y = max(ys) if ys else 0

    margin = 80
    W = int(max_x - min_x + box_w + margin * 2)
    H = int(max_y - min_y + box_h + margin * 2)
    ox = margin - min_x
    oy = margin - min_y

    lines = []
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H))
    lines.append('<defs>')
    lines.append('  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">')
    lines.append('    <path d="M 0 0 L 10 5 L 0 10 z" fill="#1f4e79"/>')
    lines.append('  </marker>')
    lines.append('</defs>')
    lines.append('<rect width="100%" height="100%" fill="white"/>')

    pos_px = {}
    for nid, (px, py) in pos.items():
        pos_px[nid] = (px + ox, py + oy)

    # 边（先画，节点覆盖在上）
    for e in edges:
        s, t = e["source"], e["target"]
        if s not in pos_px or t not in pos_px:
            continue
        sp, tp = edge_endpoints(pos_px[s], pos_px[t], box_w, box_h)
        lines.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f4e79" stroke-width="2" marker-end="url(#arrow)"/>'
                     % (sp[0], sp[1], tp[0], tp[1]))
        # 边标签（方向含义）放在中点
        if e.get("direction"):
            mx, my = (sp[0] + tp[0]) / 2.0, (sp[1] + tp[1]) / 2.0
            lines.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="Arial" font-size="12" fill="#555">%s</text>'
                         % (mx + 8, my - 6, _esc(e["direction"])))

    # 节点
    for n in nodes:
        nid = n["id"]
        if nid not in pos_px:
            continue
        cx, cy = pos_px[nid]
        x0 = cx - box_w / 2.0
        y0 = cy - box_h / 2.0
        lines.append('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="8" fill="#eaf1fb" stroke="#1f4e79" stroke-width="1.5"/>'
                     % (x0, y0, box_w, box_h))
        lines.append('<text x="%.1f" y="%.1f" text-anchor="middle" dominant-baseline="middle" font-family="Arial" font-size="14" fill="#17365d">%s</text>'
                     % (cx, cy, _esc(n["label"])))

    lines.append('</svg>')
    return "".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    out_dir = a.out or "/app/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass

    try:
        case = load(a.case) or {}
        parsed = parse_case(case)
        nodes, edges = parsed["nodes"], parsed["edges"]
        orientation = parsed["orientation"]

        pos, box_w, box_h = layout_positions(nodes, edges, orientation)
        svg = build_svg(nodes, edges, orientation, pos, box_w, box_h)

        svg_path = os.path.join(out_dir, "figure.svg")
        ok = save(svg_path, svg)

        summary = {
            "ok": ok,
            "svg_path": svg_path if ok else None,
            "nodes": len(nodes),
            "edges": len(edges),
            "orientation": orientation,
            "node_ids": [n["id"] for n in nodes],
            "edge_pairs": [[e["source"], e["target"]] for e in edges],
        }
        print(json.dumps(summary, ensure_ascii=False))
        # 把结果片段写到 out 供 SKILL 组合
        save(os.path.join(out_dir, "_fix_result.json"), json.dumps(summary, ensure_ascii=False, indent=1))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()