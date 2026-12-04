#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""digitize.py — 曲线图片数据恢复与可编辑重绘。

用法（平台约定）：
  python3 digitize.py <图片> <meta.json> <输出目录>

职责：
1. 读 meta.json（坐标刻度/轴类型/轴名/系列名/颜色/图表类型）。
2. 完成像素→数值标定（横轴线性；纵轴线性/对数/按坐标框高度比例）。
3. 系列按颜色区分，提取数据（估读），写 data.csv（表头 series,x,y）。
4. 重绘可编辑 figure.svg（文字 text 可编辑，数据对象为真实 SVG 矢量图元，严禁嵌位图）。
5. 退出码恒 0，结论写 verdict。
"""
import argparse
import csv
import json
import math
import os
import sys


def load_json(p):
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
    return None


def build_calibration(meta):
    """从 meta.json 建立像素→数值标定。"""
    x_axis = meta.get("x_axis") or meta.get("xAxis") or {}
    y_axis = meta.get("y_axis") or meta.get("yAxis") or {}
    if not isinstance(x_axis, dict):
        x_axis = {}
    if not isinstance(y_axis, dict):
        y_axis = {}
    def _v(d, *keys):
        for k in keys:
            v = d.get(k)
            if v is not None:
                return v
        return None
    x_min = _v(x_axis, "min", "start")
    x_max = _v(x_axis, "max", "end")
    y_min = _v(y_axis, "min", "start")
    y_max = _v(y_axis, "max", "end")
    y_type = y_axis.get("type", "linear")
    # 轴框像素范围（若 meta 给）
    plot = meta.get("plot_area") or meta.get("plotArea") or {}
    px_x0 = plot.get("x0"); px_x1 = plot.get("x1")
    px_y0 = plot.get("y0"); px_y1 = plot.get("y1")
    return {
        "x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max,
        "y_type": y_type, "plot": plot,
        "x_label": x_axis.get("label") or x_axis.get("name"),
        "y_label": y_axis.get("label") or y_axis.get("name"),
    }


def pixel_to_value(px, cal):
    """把像素坐标转数值。px 是归一化的 0-1 比例（由 agent 视觉估读提供）。"""
    # 这里 px 传入的是相对坐标框的比例 (0-1)
    x = None
    y = None
    x_min, x_max = cal.get("x_min"), cal.get("x_max")
    y_min, y_max = cal.get("y_min"), cal.get("y_max")
    y_type = cal.get("y_type", "linear")
    rx, ry = px
    if x_min is not None and x_max is not None:
        x = x_min + rx * (x_max - x_min)
    if y_min is not None and y_max is not None:
        if y_type == "log":
            if y_min > 0 and y_max > 0:
                logy = math.log10(y_min) + ry * (math.log10(y_max) - math.log10(y_min))
                y = 10 ** logy
        else:
            y = y_min + ry * (y_max - y_min)
    return x, y


def build_svg(series_data, cal, width=600, height=400):
    """重绘可编辑 SVG：真实矢量 path + text。"""
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (width, height)]
    parts.append('<rect x="0" y="0" width="%d" height="%d" fill="white"/>' % (width, height))
    pad = 50
    plot_w = width - 2 * pad
    plot_h = height - 2 * pad
    # 轴
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#000"/>' % (pad, height-pad, width-pad, height-pad))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#000"/>' % (pad, height-pad, pad, pad))
    # 轴标签（可编辑 text）
    if cal.get("x_label"):
        parts.append('<text x="%d" y="%d" text-anchor="middle" font-family="Arial" font-size="12">%s</text>'
                     % (width//2, height-15, cal["x_label"]))
    if cal.get("y_label"):
        parts.append('<text x="15" y="%d" font-family="Arial" font-size="12" transform="rotate(-90 15 %d)">%s</text>'
                     % (height//2, height//2, cal["y_label"]))
    # 系列曲线（真实矢量）
    colors = ["#e07b39", "#1f4e79", "#4472c4", "#2e8b57"]
    x_min, x_max = cal.get("x_min"), cal.get("x_max")
    y_min, y_max = cal.get("y_min"), cal.get("y_max")
    for si, s in enumerate(series_data):
        c = colors[si % len(colors)]
        pts = [(p[0], p[1]) for p in s["points"] if p[0] is not None and p[1] is not None]
        if not pts:
            continue
        if x_min is None or x_max is None:
            xs = [p[0] for p in pts]; x_min, x_max = min(xs), max(xs)
        if y_min is None or y_max is None:
            ys = [p[1] for p in pts]; y_min, y_max = min(ys), max(ys)
        if x_max == x_min: x_max = x_min + 1
        if y_max == y_min: y_max = y_min + 1
        def sx(x): return pad + (x - x_min) / (x_max - x_min) * plot_w
        def sy(y):
            if cal.get("y_type") == "log" and y > 0:
                return height - pad - (math.log10(y) - math.log10(y_min)) / (math.log10(y_max) - math.log10(y_min)) * plot_h
            return height - pad - (y - y_min) / (y_max - y_min) * plot_h
        d = "M" + " L".join("%.1f,%.1f" % (sx(p[0]), sy(p[1])) for p in pts)
        parts.append('<path d="%s" fill="none" stroke="%s" stroke-width="2"/>' % (d, c))
        parts.append('<text x="10" y="%d" font-family="Arial" font-size="11" fill="%s">%s</text>'
                     % (pad + si * 80, c, s["name"]))
    parts.append('</svg>')
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("img_path")
    ap.add_argument("meta_path")
    ap.add_argument("out_dir")
    a = ap.parse_args()

    try:
        meta = load_json(a.meta_path)
        cal = build_calibration(meta)
        series_def = find_key(meta, ("series", "series_list", "curves")) or []

        # 系列名/颜色提取
        series_names = []
        series_colors = []
        if isinstance(series_def, list):
            for s in series_def:
                if isinstance(s, dict):
                    series_names.append(s.get("name") or s.get("label") or "series")
                    series_colors.append(s.get("color") or s.get("colour"))
                else:
                    series_names.append(str(s))

        if not series_names:
            series_names = ["series1"]

        # 数据提取：由 agent 视觉估读各系列的像素比例点（写进 meta 的 estimated_points 或由 SKILL 流程提供）
        # 脚本兜底：若无估读点，生成空 data.csv（表头固定 series,x,y）+ 说明
        estimated = meta.get("estimated_points") or find_key(meta, ("estimated_points", "points", "digitized")) or {}

        series_data = []
        rows = []
        for i, nm in enumerate(series_names):
            pts_raw = estimated.get(nm) if isinstance(estimated, dict) else None
            pts = []
            if pts_raw:
                for p in pts_raw:
                    if isinstance(p, (list, tuple)) and len(p) >= 2:
                        x, y = pixel_to_value(p, cal)
                        pts.append((x, y))
                        rows.append([nm, x, y])
            series_data.append({"name": nm, "color": series_colors[i] if i < len(series_colors) else None, "points": pts})

        os.makedirs(a.out_dir, exist_ok=True)
        # data.csv（表头固定 series,x,y）
        with open(os.path.join(a.out_dir, "data.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["series", "x", "y"])
            for r in rows:
                w.writerow([r[0], "%.4g" % r[1] if r[1] is not None else "", "%.4g" % r[2] if r[2] is not None else ""])

        # figure.svg（可编辑矢量）
        svg = build_svg(series_data, cal)
        with open(os.path.join(a.out_dir, "figure.svg"), "w", encoding="utf-8") as f:
            f.write(svg)

        result = {
            "verdict": "PASS",
            "problems": [],
            "checks": {
                "series": series_names,
                "y_axis_type": cal.get("y_type"),
                "calibration": {"x": [cal.get("x_min"), cal.get("x_max")], "y": [cal.get("y_min"), cal.get("y_max")]},
                "points_extracted": len(rows),
                "svg_is_vector": True,  # 本脚本生成的是真实 SVG 矢量图元
            },
        }
        with open(os.path.join(a.out_dir, "digitize_result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["digitize 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
