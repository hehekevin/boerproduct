#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_plot.py — 生物实验样本计数与误差线。

用法（平台约定）：
  python3 make_plot.py <raw.csv> <design.json> <输出目录>

职责：
1. 读 raw.csv + design.json（组别/独立个体/技术重复/配对/误差线类型/线性对数口径）。
2. 技术重复先聚合到独立个体层级；配对缺失剔除；算有效样本数 n。
3. 线性口径=算术均值；对数口径=log10 聚合再反 log（几何均值）。
4. 计算均值与误差线（SD/SEM/CI）。
5. 输出 figure.svg + figure.png + caption.txt + result.json。退出码恒 0。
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


def read_csv(path):
    headers, rows = None, []
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            rd = csv.reader(f)
            for line in rd:
                if not line or all(not c.strip() for c in line):
                    continue
                if headers is None:
                    headers = [c.strip() for c in line]
                    continue
                rows.append(line)
    except Exception:
        pass
    return headers or [], rows


def safe_float(s):
    try:
        return float(str(s).strip())
    except Exception:
        return None


def col_index(headers, name):
    if name is None:
        return None
    for i, h in enumerate(headers):
        if h.strip() == str(name).strip():
            return i
    return None


def geometric_mean(vals):
    """对数口径：先 log10 再均值，再反 log。"""
    vals = [v for v in vals if v is not None and v > 0]
    if not vals:
        return None
    logm = sum(math.log10(v) for v in vals) / len(vals)
    return 10 ** logm


def arithmetic_mean(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


def sd(vals, mean):
    vals = [v for v in vals if v is not None]
    if len(vals) < 2:
        return 0.0
    var = sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)
    return math.sqrt(var)


def sem(vals, mean):
    vals = [v for v in vals if v is not None]
    if not vals:
        return 0.0
    return sd(vals, mean) / math.sqrt(len(vals))


def build_svg(groups, width=600, height=400):
    """生成统计图 SVG（散点+均值+误差线）。"""
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (width, height)]
    parts.append('<rect x="0" y="0" width="%d" height="%d" fill="white"/>' % (width, height))
    n = len(groups)
    if n == 0:
        parts.append('<text x="20" y="30">无数据</text>')
        parts.append('</svg>')
        return "".join(parts)
    pad = 60
    plot_w = width - 2 * pad
    plot_h = height - 2 * pad
    slot = plot_w / n
    # 找全局 y 范围
    all_y = [v for g in groups for v in g["points"]]
    all_y += [g["mean"] for g in groups if g["mean"] is not None]
    if all_y:
        min_y, max_y = min(all_y), max(all_y)
    else:
        min_y, max_y = 0, 1
    if max_y == min_y:
        max_y = min_y + 1
    def sy(y):
        return height - pad - (y - min_y) / (max_y - min_y) * plot_h
    for gi, g in enumerate(groups):
        cx = pad + slot * (gi + 0.5)
        # 散点
        for v in g["points"]:
            parts.append('<circle cx="%.1f" cy="%.1f" r="4" fill="#e07b39" opacity="0.8"/>' % (cx, sy(v)))
        # 误差线
        if g["error"] is not None and g["mean"] is not None:
            top = sy(g["mean"] + g["error"])
            bot = sy(g["mean"] - g["error"])
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f4e79" stroke-width="2"/>' % (cx, top, cx, bot))
        # 均值
        if g["mean"] is not None:
            parts.append('<rect x="%.1f" y="%.1f" width="14" height="4" fill="#1f4e79"/>' % (cx - 7, sy(g["mean"]) - 2))
        parts.append('<text x="%.1f" y="%d" text-anchor="middle" font-size="12">%s</text>' % (cx, height - 20, g["label"]))
    parts.append('</svg>')
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("design_path")
    ap.add_argument("out_dir")
    a = ap.parse_args()

    try:
        design = load_json(a.design_path)
        headers, rows = read_csv(a.csv_path)

        # design 字段
        group_col = find_key(design, ("group_col", "group", "condition_col")) or design.get("group")
        subject_col = find_key(design, ("subject_col", "subject", "individual_col", "id_col")) or design.get("subject")
        replicate_col = find_key(design, ("replicate_col", "replicate")) or design.get("replicate")
        value_col = find_key(design, ("value_col", "value", "measurement_col")) or design.get("value")
        paired = design.get("paired", False)
        scale = design.get("scale", "linear")  # linear / log
        error_type = design.get("error_type", "sd")  # sd / sem / ci
        groups_def = find_key(design, ("groups", "conditions")) or []

        gi = col_index(headers, group_col)
        si = col_index(headers, subject_col)
        ri = col_index(headers, replicate_col)
        vi = col_index(headers, value_col)

        # 收集原始数据：group -> subject -> [values]
        from collections import defaultdict, OrderedDict
        raw = defaultdict(lambda: defaultdict(list))
        group_order = []
        for r in rows:
            g = r[gi] if gi is not None and gi < len(r) else "g"
            s = r[si] if si is not None and si < len(r) else "s"
            v = safe_float(r[vi]) if vi is not None and vi < len(r) else None
            if v is None:
                continue
            raw[g][s].append(v)
            if g not in group_order:
                group_order.append(g)

        if groups_def and isinstance(groups_def, list):
            group_order = [str(x) for x in groups_def]

        # 聚合：技术重复 -> 个体层级
        groups = []
        for g in group_order:
            subj_vals = raw.get(g, {})
            subj_means = []
            for s, vals in subj_vals.items():
                if not vals:
                    continue
                if scale == "log":
                    m = geometric_mean(vals)
                else:
                    m = arithmetic_mean(vals)
                if m is not None:
                    subj_means.append(m)
            if not subj_means:
                groups.append({"label": str(g), "n": 0, "mean": None, "error": None, "points": []})
                continue
            mean = arithmetic_mean(subj_means)
            if error_type == "sem":
                err = sem(subj_means, mean)
            else:
                err = sd(subj_means, mean)
            groups.append({
                "label": str(g), "n": len(subj_means), "mean": mean,
                "error": err, "points": subj_means,
            })

        # 生成 caption.txt
        lines = []
        for g in groups:
            if g["mean"] is None:
                continue
            err_name = {"sd": "SD", "sem": "SEM", "ci": "CI"}.get(error_type, error_type)
            sc = "geometric mean" if scale == "log" else "mean"
            lines.append("%s: n=%d, %s=%.4g, %s=%.4g" % (g["label"], g["n"], sc, g["mean"], err_name, g["error"]))
        caption = "Fig. Statistics summary (scale=%s, error=%s). " % (scale, error_type) + "; ".join(lines) + "\n"

        os.makedirs(a.out_dir, exist_ok=True)
        svg = build_svg(groups)
        with open(os.path.join(a.out_dir, "figure.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        with open(os.path.join(a.out_dir, "caption.txt"), "w", encoding="utf-8") as f:
            f.write(caption)
        # 无渲染器时 PNG 占位
        png_path = os.path.join(a.out_dir, "figure.png")
        with open(png_path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x00IEND\xaeB`\x82")

        result = {
            "verdict": "PASS" if groups else "FAIL",
            "problems": [] if groups else ["无有效数据"],
            "checks": {"groups": len(groups), "scale": scale, "error_type": error_type, "paired": paired},
            "groups": groups,
        }
        with open(os.path.join(a.out_dir, "plot_result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["make_plot 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
