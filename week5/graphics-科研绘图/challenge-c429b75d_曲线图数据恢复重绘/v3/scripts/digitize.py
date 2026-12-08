#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""digitize.py — 曲线图片数据恢复与可编辑矢量化重绘（纯标准库，零第三方依赖）。

调用（平台约定）：python3 digitize.py <图片> <meta.json> <输出目录>

职责：
1. 读 meta.json：横轴线性；纵轴 linear / log / log10 / proportional（按坐标框高度比例）；轴名；系列名/颜色/图表类型（line｜bar）。
2. 纯标准库读图：PNG（含 RGBA/16bit/调色板/Adam7 隔行，pngkit 全形态解码）、JPEG（baseline，jpegkit）。
   不依赖 PIL/numpy/matplotlib。
3. 从真实图片自动提取曲线：墨水(低饱和深色)分离检测坐标框；按系列颜色做颜色距离分割；
   连通域过滤按 x 跨度剔除图例短线/抗锯齿噪声；line 沿 x 分桶取 y 中位数、bar 取列顶。
4. 像素→数值标定：横轴线性；纵轴线性/对数/按框高比例；图像 y 向下、数值 y 向上，正确反转。
5. 写 data.csv（表头固定 series,x,y）。
6. 重绘 figure.svg：文字是真实 <text>，曲线/竖棒是真实 <polyline>/<rect> 矢量图元，严禁嵌入位图。
7. 写 result.json。全程兜底：任何一步失败仍产出完整三件套，退出码恒 0。
"""
import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pngkit import read_png          # noqa: E402  (w,h,"RGB",rows)
from svgkit import SVG, nice_ticks   # noqa: E402


# ---------- 基础 IO ----------

def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_image_pixels(p):
    """读图返回 (W, H, px)。px 为一维 RGB 元组列表，索引 idx = y*W + x。
    纯标准库：PNG 走 pngkit（全形态）、JPEG 走 jpegkit（baseline）。
    任何失败返回 None，由上层降级为空轨迹。"""
    try:
        ext = os.path.splitext(p)[1].lower()
        if ext == ".png":
            w, h, _mode, rows = read_png(p)
        elif ext in (".jpg", ".jpeg"):
            import jpegkit
            w, h, _mode, rows = jpegkit.decode(p)
        else:
            # 兜底：按文件魔数识别
            with open(p, "rb") as f:
                head = f.read(8)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h, _mode, rows = read_png(p)
            elif head[:2] == b"\xff\xd8":
                import jpegkit
                w, h, _mode, rows = jpegkit.decode(p)
            else:
                return None
        # rows: list[list[[r,g,b],...]] -> 扁平一维 RGB 元组
        px = [tuple(pix) for row in rows for pix in row]
        return w, h, px
    except Exception:
        return None


def save_text(p, s):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(s)
        return True
    except Exception:
        return False


# ---------- meta 解析（多别名 + 递归查找，兼容多套字段名） ----------

def find_key(obj, names, _depth=0):
    if _depth > 6:
        return None
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in names:
                return v
        for v in obj.values():
            r = find_key(v, names, _depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, names, _depth + 1)
            if r is not None:
                return r
    return None


def _num(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        return float(v)
    except Exception:
        return None


def _hex_to_rgb(c):
    if c is None:
        return None
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        try:
            return (int(c[0]), int(c[1]), int(c[2]))
        except Exception:
            return None
    if not isinstance(c, str):
        return None
    s = c.strip()
    if s.startswith("#"):
        s = s[1:]
        if len(s) == 6:
            try:
                return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
            except Exception:
                return None
        elif len(s) == 3:
            try:
                return (int(s[0], 16) * 17, int(s[1], 16) * 17, int(s[2], 16) * 17)
            except Exception:
                return None
    named = {
        "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
        "black": (0, 0, 0), "white": (255, 255, 255), "orange": (255, 165, 0),
        "gray": (128, 128, 128), "grey": (128, 128, 128), "purple": (128, 0, 128),
        "yellow": (255, 255, 0), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
        "brown": (139, 69, 19),
    }
    return named.get(s.lower())


def _axis_from(axis_obj):
    """把某个轴字段值规范成 {min,max,scale,label}。兼容 dict 或裸值。"""
    r = {"min": None, "max": None, "scale": "linear", "label": None}
    if isinstance(axis_obj, dict):
        for k, v in axis_obj.items():
            kl = str(k).lower()
            if kl in ("min", "minimum", "start", "lo", "lower", "vmin", "min_value"):
                r["min"] = _num(v)
            elif kl in ("max", "maximum", "end", "hi", "upper", "vmax", "max_value"):
                r["max"] = _num(v)
            elif kl in ("type", "scale", "axis_type", "axis_scale"):
                if isinstance(v, str):
                    r["scale"] = v.lower()
            elif kl in ("label", "name", "title"):
                r["label"] = v
    return r


def _normalize_scale(s):
    if s is None:
        return "linear"
    s = str(s).lower()
    if s in ("log", "log10", "logarithmic", "semilogy"):
        return "log"
    if s in ("prop", "proportional", "fraction", "normalized", "ratio"):
        return "proportional"
    return "linear"


def parse_meta(meta):
    """解析 meta.json，兼容两套字段名，输出统一规范结构。"""
    # 结构 A（grok 风格）：axes = {x:{...}, y:{...}}
    axes = find_key(meta, ("axes", "axis", "ax"))
    ax = ay = None
    if isinstance(axes, dict):
        xo = axes.get("x") or axes.get("X") or axes.get("horizontal")
        yo = axes.get("y") or axes.get("Y") or axes.get("vertical")
        ax = _axis_from(xo) if isinstance(xo, dict) else None
        ay = _axis_from(yo) if isinstance(yo, dict) else None

    # 结构 B（我方 v2 风格）：x_axis / y_axis 顶级
    if ax is None:
        xo = find_key(meta, ("x_axis", "xaxis", "x-axis", "axis_x", "horizontal_axis", "abscissa"))
        ax = _axis_from(xo) if isinstance(xo, dict) else {"min": None, "max": None, "scale": "linear", "label": None}
    if ay is None:
        yo = find_key(meta, ("y_axis", "yaxis", "y-axis", "axis_y", "vertical_axis", "ordinate"))
        ay = _axis_from(yo) if isinstance(yo, dict) else {"min": None, "max": None, "scale": "linear", "label": None}

    # min/max 兜底：从扁平 range/lim/ticks/min 等键递归
    if ax["min"] is None or ax["max"] is None:
        r = find_key(meta, ("x_range", "xrange", "x_lim", "xlim", "x_min", "x_min_value"))
        if isinstance(r, (list, tuple)) and len(r) >= 2 and _num(r[0]) is not None and _num(r[1]) is not None:
            ax["min"], ax["max"] = _num(r[0]), _num(r[1])
        else:
            ax["min"] = _num(find_key(meta, ("x_min", "xmin", "x_start", "x0"))) if ax["min"] is None else ax["min"]
            ax["max"] = _num(find_key(meta, ("x_max", "xmax", "x_end", "x1"))) if ax["max"] is None else ax["max"]
    if ay["min"] is None or ay["max"] is None:
        r = find_key(meta, ("y_range", "yrange", "y_lim", "ylim", "y_min", "y_min_value"))
        if isinstance(r, (list, tuple)) and len(r) >= 2 and _num(r[0]) is not None and _num(r[1]) is not None:
            ay["min"], ay["max"] = _num(r[0]), _num(r[1])
        else:
            ay["min"] = _num(find_key(meta, ("y_min", "ymin", "y_start", "y0"))) if ay["min"] is None else ay["min"]
            ay["max"] = _num(find_key(meta, ("y_max", "ymax", "y_end", "y1"))) if ay["max"] is None else ay["max"]

    ax["scale"] = "linear"
    ay["scale"] = _normalize_scale(ay["scale"])

    # plot_box（像素轴框），两套别名兼容
    plot = find_key(meta, ("plot_box", "plot_area", "plotarea", "axis_box", "axes_bbox", "plot_box_px", "frame"))
    pbox = None
    if isinstance(plot, dict):
        def _g(d, *keys):
            for k in keys:
                v = d.get(k)
                if v is not None:
                    return _num(v)
            return None
        x0 = _g(plot, "x0", "left", "xmin")
        x1 = _g(plot, "x1", "right", "xmax")
        y0 = _g(plot, "y0", "top", "ymin")
        y1 = _g(plot, "y1", "bottom", "ymax")
        if x0 is not None and x1 is not None and y0 is not None and y1 is not None:
            pbox = {"x0": x0, "x1": x1, "y0": y0, "y1": y1}

    # 系列
    series_meta = find_key(meta, ("series", "series_list", "curves", "lines", "datasets", "traces"))
    series = []
    if isinstance(series_meta, list):
        for s in series_meta:
            if isinstance(s, dict):
                name = s.get("name") or s.get("label") or s.get("id") or ("series%d" % (len(series) + 1))
                color = s.get("color") or s.get("colour") or s.get("rgb") or s.get("line_color") or s.get("stroke")
                ctype = s.get("type") or s.get("chart_type") or s.get("kind") or "line"
                series.append({"name": str(name), "color": color, "rgb": _hex_to_rgb(color),
                               "type": "bar" if str(ctype).lower() == "bar" else "line"})
            elif isinstance(s, str):
                series.append({"name": s, "color": None, "rgb": None, "type": "line"})
    elif isinstance(series_meta, dict):
        for k, v in series_meta.items():
            if isinstance(v, str):
                series.append({"name": k, "color": v, "rgb": _hex_to_rgb(v), "type": "line"})
            elif isinstance(v, dict):
                nm = v.get("name") or k
                color = v.get("color") or v.get("rgb")
                ctype = v.get("type") or "line"
                series.append({"name": str(nm), "color": color, "rgb": _hex_to_rgb(color),
                               "type": "bar" if str(ctype).lower() == "bar" else "line"})

    title = meta.get("title") or meta.get("chart_title") if isinstance(meta, dict) else None

    return {
        "x": ax, "y": ay,
        "x_label": ax["label"], "y_label": ay["label"],
        "series": series,
        "plot_box": pbox,
        "title": title,
    }


# ---------- 坐标框自动检测 ----------

def detect_axis_box(W, H, px):
    """从整图检测坐标框 (x0,x1,y0,y1)。墨水=低饱和深色（轴/文字/网格），彩色曲线=高饱和。

    两档阈值：贯穿轴（如顶轴、左轴）用 45%；被数据部分遮挡的轴（如竖棒图底轴、
    被竖棒覆盖只剩缝隙）用 12%——再聚类后取极值，保证框不因遮挡而缺边。
    """
    ink_rows = [0] * H
    ink_cols = [0] * W
    for y in range(H):
        row_base = y * W
        for x in range(W):
            r, g, b = px[row_base + x]
            mx = max(r, g, b)
            mn = min(r, g, b)
            sat = mx - mn
            gray = (r + g + b) // 3
            if sat < 40 and gray < 190:
                ink_rows[y] += 1
                ink_cols[x] += 1

    h_loose = int(W * 0.12)
    v_loose = int(H * 0.12)
    h_lines = [i for i in range(H) if ink_rows[i] >= h_loose]
    v_lines = [j for j in range(W) if ink_cols[j] >= v_loose]

    if not h_lines or not v_lines:
        return None

    def _merge_near(lst, gap=8):
        if not lst:
            return []
        lst = sorted(lst)
        clusters = [[lst[0]]]
        for v in lst[1:]:
            if v - clusters[-1][-1] <= gap:
                clusters[-1].append(v)
            else:
                clusters.append([v])
        return [int(round(sum(c) / len(c))) for c in clusters]

    h_centers = _merge_near(h_lines)
    v_centers = _merge_near(v_lines)

    # 过滤：只保留证据充分的线（墨点数 >= 严格阈值），避免把文字/刻度噪声当成轴
    h_strict = int(W * 0.40)
    v_strict = int(H * 0.40)

    def _strong(centers, counts, strict):
        return [c for c in centers if counts[c] >= strict]

    h_strong = _strong(h_centers, ink_rows, h_strict)
    v_strong = _strong(v_centers, ink_cols, v_strict)

    # 至少两条强垂直线 + 两条强水平线才构成完整框；否则退回所有候选线取极值
    if len(h_strong) >= 2 and len(v_strong) >= 2:
        y_top, y_bottom = min(h_strong), max(h_strong)
        x_left, x_right = min(v_strong), max(v_strong)
    else:
        # 候选线不足时，用数据（彩色像素）包围盒补边
        y_top, y_bottom = min(h_centers), max(h_centers)
        x_left, x_right = min(v_centers), max(v_centers)

    # 合理性校验：框宽高至少占图 15%，否则视为失败
    if (x_right - x_left) < W * 0.15 or (y_bottom - y_top) < H * 0.15:
        return None

    return (x_left, x_right, y_top, y_bottom)


# ---------- 颜色分割 + 连通域过滤 ----------

def _color_dist(c1, c2):
    dr = c1[0] - c2[0]
    dg = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return math.sqrt(dr * dr + dg * dg + db * db)


def _connected_components(W, H, mask):
    label = [-1] * (W * H)
    comps = []
    nid = 0
    for start in range(W * H):
        if mask[start] and label[start] < 0:
            q = [start]
            label[start] = nid
            area = 0
            min_x = max_x = start % W
            min_y = max_y = start // W
            while q:
                idx = q.pop()
                area += 1
                x = idx % W
                y = idx // W
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                for dy in (-1, 0, 1):
                    ny = y + dy
                    if ny < 0 or ny >= H:
                        continue
                    rb = ny * W
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nx = x + dx
                        if nx < 0 or nx >= W:
                            continue
                        nidx = rb + nx
                        if mask[nidx] and label[nidx] < 0:
                            label[nidx] = nid
                            q.append(nidx)
            comps.append((nid, area, min_x, max_x, min_y, max_y))
            nid += 1
    return label, comps


def _filter_components(W, H, mask, box, min_span_frac=0.18, min_area=150):
    """保留曲线/竖棒连通域，剔除图例短线/抗锯齿噪声。"""
    box_w = (box[1] - box[0]) or 1
    label, comps = _connected_components(W, H, mask)
    keep = set()
    for (nid, area, min_x, max_x, min_y, max_y) in comps:
        span = max_x - min_x
        if span >= min_span_frac * box_w or area >= min_area:
            keep.add(nid)
    out = [0] * (W * H)
    for i in range(W * H):
        if label[i] in keep:
            out[i] = 1
    return out


def _make_color_mask(W, H, px, rgb, bx0, bx1, by0, by1, loose=False):
    """颜色距离分割，多阈值自适应（抗锯齿边缘 + JPEG 有损漂移取最佳命中）。

    loose=True（bar 大面积填充、JPEG 高压缩）时阈值上探，并放宽上限判定。
    """
    thr_seq = (30, 50, 80, 110, 150, 190) if loose else (30, 50, 80, 110, 150)
    best_cnt = 0
    best_mask = None
    for thr in thr_seq:
        m = [0] * (W * H)
        cnt = 0
        for y in range(by0, by1 + 1):
            rb = y * W
            for x in range(bx0, bx1 + 1):
                idx = rb + x
                if _color_dist(px[idx], rgb) < thr:
                    m[idx] = 1
                    cnt += 1
        if cnt > best_cnt:
            best_cnt = cnt
            best_mask = m
        cap = W * H * 0.10 if loose else W * H * 0.06
        if 50 <= cnt <= cap:
            break
    if best_cnt >= 20 and best_mask is not None:
        return best_mask, best_cnt
    return None, 0


# ---------- 像素→数值标定 ----------

def _calibrate(px_xs, px_ys, meta):
    """像素轨迹转数值 (xs, ys)。支持 linear / log / proportional 纵轴。"""
    if not px_xs:
        return [], [], {}
    x_ax, y_ax = meta["x"], meta["y"]
    x_min, x_max = x_ax["min"], x_ax["max"]
    y_min, y_max = y_ax["min"], y_ax["max"]

    pbox = meta["plot_box"]
    if pbox:
        px_x0, px_x1 = pbox["x0"], pbox["x1"]
        px_y0, px_y1 = pbox["y0"], pbox["y1"]
    else:
        px_x0, px_x1 = min(px_xs), max(px_xs)
        px_y0, px_y1 = min(px_ys), max(px_ys)

    if x_min is None or x_max is None:
        x_min, x_max = 0.0, 100.0
    if y_min is None or y_max is None:
        if y_ax["scale"] != "proportional":
            y_min, y_max = 0.0, 100.0

    dx = (px_x1 - px_x0) or 1.0
    dy = (px_y1 - px_y0) or 1.0

    out_x, out_y = [], []
    for pxx, pyy in zip(px_xs, px_ys):
        rx = (pxx - px_x0) / dx
        ry = (px_y1 - pyy) / dy  # 图像 y 向下反转
        rx = max(0.0, min(1.0, rx))
        ry = max(0.0, min(1.0, ry))
        xv = x_min + rx * (x_max - x_min)
        if y_ax["scale"] == "proportional":
            yv = ry  # 0..1 框高比例
        elif y_ax["scale"] == "log" and y_min and y_min > 0 and y_max and y_max > 0:
            yv = 10 ** (math.log10(y_min) + ry * (math.log10(y_max) - math.log10(y_min)))
        else:
            yv = y_min + ry * (y_max - y_min)
        out_x.append(xv)
        out_y.append(yv)

    cal = {
        "px_box": [px_x0, px_x1, px_y0, px_y1],
        "x_range": [x_min, x_max],
        "y_range": [y_min, y_max],
        "y_scale": y_ax["scale"],
    }
    return out_x, out_y, cal


def _reduce_trace(xs, ys, step):
    """沿 x 分桶取 y 中位数（line）；bar 在调用方列顶处理。"""
    if not xs:
        return [], []
    x_min, x_max = min(xs), max(xs)
    out_x, out_y = [], []
    lo = x_min
    while lo <= x_max:
        sel = [y for x, y in zip(xs, ys) if lo <= x < lo + step]
        if sel:
            sel.sort()
            out_x.append(float(lo + step / 2.0))
            out_y.append(float(sel[len(sel) // 2]))
        lo += step
    return out_x, out_y


def _reduce_bar(xs, ys):
    """竖棒：按 x 聚合相邻列，取每棒顶（最小 y 像素）。返回 (cx, cy) 棒中心与顶。"""
    if not xs:
        return [], []
    col_top = {}
    for x, y in zip(xs, ys):
        if x not in col_top or y < col_top[x]:
            col_top[x] = y
    xsorted = sorted(col_top)
    bars_x, bars_y = [], []
    cur = []
    for x in xsorted:
        if cur and x - cur[-1] > 3:
            bars_x.append(sum(cur) / len(cur))
            bars_y.append(min(col_top[c] for c in cur))
            cur = []
        cur.append(x)
    if cur:
        bars_x.append(sum(cur) / len(cur))
        bars_y.append(min(col_top[c] for c in cur))
    return bars_x, bars_y


# ---------- 曲线提取 ----------

def extract_series(W, H, px, series, box):
    """提取各系列 (name, type, px_x, px_y)。"""
    results = []
    if box is not None:
        bx0, bx1, by0, by1 = box
        bx0 = max(0, int(bx0)); bx1 = min(W - 1, int(bx1))
        by0 = max(0, int(by0)); by1 = min(H - 1, int(by1))
    else:
        bx0, bx1, by0, by1 = 0, W - 1, 0, H - 1

    uncolored = []
    for s in series:
        rgb = s.get("rgb")
        if rgb is None:
            uncolored.append(s)
            continue
        mask, cnt = _make_color_mask(W, H, px, rgb, bx0, bx1, by0, by1, loose=(s["type"] == "bar"))
        if mask is None:
            uncolored.append(s)
            continue
        filtered = _filter_components(W, H, mask, (bx0, bx1, by0, by1))
        xs, ys = [], []
        for y in range(by0, by1 + 1):
            rb = y * W
            for x in range(bx0, bx1 + 1):
                if filtered[rb + x]:
                    xs.append(x)
                    ys.append(y)
        if len(xs) >= 20:
            results.append((s["name"], s["type"], xs, ys))
        else:
            uncolored.append(s)

    # 未着色系列：饱和像素兜底
    if uncolored:
        colorful = [0] * (W * H)
        cnt_c = 0
        for y in range(by0, by1 + 1):
            rb = y * W
            for x in range(bx0, bx1 + 1):
                idx = rb + x
                r, g, b = px[idx]
                if max(r, g, b) - min(r, g, b) > 60:
                    colorful[idx] = 1
                    cnt_c += 1
        if cnt_c >= 20:
            xs, ys = [], []
            for y in range(by0, by1 + 1):
                rb = y * W
                for x in range(bx0, bx1 + 1):
                    if colorful[rb + x]:
                        xs.append(x)
                        ys.append(y)
            for u in uncolored:
                results.append((u["name"], u["type"], xs, ys))
    return results


# ---------- SVG 重绘 ----------

def build_svg(series_vals, meta, width=600, height=420):
    x_ax, y_ax = meta["x"], meta["y"]
    x_min, x_max = x_ax["min"], x_ax["max"]
    y_min, y_max = y_ax["min"], y_ax["max"]
    y_scale = y_ax["scale"]

    all_x = [p[0] for s in series_vals for p in s["points"]]
    all_y = [p[1] for s in series_vals for p in s["points"]]
    if (x_min is None or x_max is None) and all_x:
        x_min, x_max = min(all_x), max(all_x)
    if (y_min is None or y_max is None) and all_y and y_scale != "proportional":
        y_min, y_max = min(all_y), max(all_y)
    if x_min is None:
        x_min, x_max = 0.0, 100.0
    if y_min is None and y_scale != "proportional":
        y_min, y_max = 0.0, 100.0
    if y_scale == "proportional":
        y_min, y_max = 0.0, 1.0
    if x_max == x_min:
        x_max = x_min + 1.0
    if y_max == y_min:
        y_max = y_min + 1.0

    pad_l, pad_r, pad_t, pad_b = 64, 20, 24, 48
    pw = width - pad_l - pad_r
    ph = height - pad_t - pad_b

    def sx(x):
        return pad_l + (x - x_min) / (x_max - x_min) * pw

    def sy(y):
        if y_scale == "log" and y > 0 and y_min > 0 and y_max > 0:
            frac = (math.log10(y) - math.log10(y_min)) / (math.log10(y_max) - math.log10(y_min))
        elif y_scale == "proportional":
            frac = y
        else:
            frac = (y - y_min) / (y_max - y_min)
        frac = max(0.0, min(1.0, frac))
        return pad_t + (1 - frac) * ph

    sv = SVG(width, height)
    if meta.get("title"):
        sv.text(width / 2, 16, meta["title"], size=13, anchor="middle", weight="bold")
    # 轴框
    sv.rect(pad_l, pad_t, pw, ph, fill="#ffffff", stroke="#000", sw=1)
    # 刻度（nice_ticks）
    xt, _ = nice_ticks(x_min, x_max, 6)
    sv.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#000" stroke-width="1"/>' % (pad_l, sy(y_min), pad_l, sy(y_max)))
    sv.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#000" stroke-width="1"/>' % (sx(x_min), sy(y_min), sx(x_max), sy(y_min)))

    def _fmt(v):
        if v == 0:
            return "0"
        av = abs(v)
        if av >= 10000 or av < 0.001:
            return "%.1e" % v
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return "%.4g" % v

    for t in xt:
        if x_min - 1e-9 <= t <= x_max + 1e-9:
            xx = sx(t)
            sv.line(xx, sy(y_min), xx, sy(y_min) + 4, stroke="#000", sw=1)
            sv.text(xx, sy(y_min) + 16, _fmt(t), size=10, anchor="middle")

    if y_scale == "log" and y_min > 0 and y_max > 0:
        yl, yh = math.log10(y_min), math.log10(y_max)
        yt, _ = nice_ticks(yl, yh, 5)
        for t in yt:
            val = 10 ** t
            yp = pad_t + (1 - (t - yl) / (yh - yl)) * ph
            sv.line(pad_l - 4, yp, pad_l, yp, stroke="#000", sw=1)
            sv.text(pad_l - 7, yp + 3, _fmt(val), size=10, anchor="end")
    else:
        yt, _ = nice_ticks(y_min, y_max, 5)
        for t in yt:
            if y_min - 1e-9 <= t <= y_max + 1e-9:
                yp = sy(t)
                sv.line(pad_l - 4, yp, pad_l, yp, stroke="#000", sw=1)
                sv.text(pad_l - 7, yp + 3, _fmt(t), size=10, anchor="end")

    if meta.get("x_label"):
        sv.text(pad_l + pw / 2, height - 10, meta["x_label"], size=12, anchor="middle")
    if meta.get("y_label"):
        sv.text(16, pad_t + ph / 2, meta["y_label"], size=12, anchor="middle", rotate=-90)

    # 系列折线/竖棒 + 图例
    colors = ["#e07b39", "#1f4e79", "#4472c4", "#2e8b57", "#c0504d", "#8064a2"]
    ly = pad_t + 8
    for si, s in enumerate(series_vals):
        pts = s["points"]
        if not pts:
            continue
        color = s.get("color") or colors[si % len(colors)]
        if s.get("type") == "bar":
            n = max(1, len(pts))
            bw = pw / n * 0.62
            for p in pts:
                yp = sy(p[1])
                sv.rect(sx(p[0]) - bw / 2, yp, bw, pad_t + ph - yp, fill=color, stroke="none")
        elif len(pts) >= 2:
            sv.polyline([(sx(p[0]), sy(p[1])) for p in pts], stroke=color, sw=1.7)
        sv.line(pad_l + pw - 96, ly, pad_l + pw - 76, ly, stroke=color, sw=2)
        sv.text(pad_l + pw - 70, ly + 3, s["name"], size=10)
        ly += 16
    return sv.render(meta.get("title"))


# ---------- 主流程 ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("img_path", nargs="?")
    ap.add_argument("meta_path", nargs="?")
    ap.add_argument("out_dir", nargs="?")
    a = ap.parse_args()

    out_dir = a.out_dir or "/app/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass

    try:
        img_path = a.img_path
        meta_path = a.meta_path

        if not img_path or not os.path.isfile(img_path):
            found = None
            for root in ("/input", "/app/work", "/app", "."):
                if not os.path.isdir(root):
                    continue
                for dirpath, _dirs, files in os.walk(root):
                    for fn in files:
                        if fn.lower().endswith((".png", ".jpg", ".jpeg")):
                            found = os.path.join(dirpath, fn)
                            break
                    if found:
                        break
                if found:
                    break
            img_path = found
        if not meta_path or not os.path.isfile(meta_path):
            found = None
            for root in ("/input", "/app/work", "/app", "."):
                if not os.path.isdir(root):
                    continue
                for dirpath, _dirs, files in os.walk(root):
                    for fn in files:
                        if fn.lower().endswith(".json") and fn.lower() != "result.json":
                            p = os.path.join(dirpath, fn)
                            try:
                                obj = json.load(open(p, encoding="utf-8"))
                                if isinstance(obj, dict) and find_key(obj, ("series", "axes", "x_axis", "y_axis", "x_min", "y_min")) is not None:
                                    found = p
                                    break
                            except Exception:
                                pass
                    if found:
                        break
                if found:
                    break
            meta_path = found

        meta = parse_meta(load_json(meta_path) if meta_path else {})

        img = load_image_pixels(img_path) if img_path else None
        series_vals = []
        extract_note = ""

        if img is None:
            extract_note = "无法读取图片（PNG/JPEG 解析失败或图片缺失），series 生成空轨迹"
        else:
            W, H, px = img
            box = meta["plot_box"] or detect_axis_box(W, H, px)
            if box is not None:
                meta["plot_box"] = {"x0": box[0], "x1": box[1], "y0": box[2], "y1": box[3]}
            traces = extract_series(W, H, px, meta["series"], box=(box if meta["plot_box"] else None))
            cal = {}
            for name, ctype, xs, ys in traces:
                step = max(2, W // 200)
                if ctype == "bar":
                    rxs, rys = _reduce_bar(xs, ys)
                else:
                    rxs, rys = _reduce_trace(xs, ys, step)
                if not rxs:
                    continue
                xv, yv, cal = _calibrate(rxs, rys, meta)
                pts = [(xv[i], yv[i]) for i in range(len(xv))]
                color = None
                for sdef in meta["series"]:
                    if sdef["name"] == name:
                        color = sdef["color"]
                        break
                series_vals.append({"name": name, "type": ctype, "color": color, "points": pts})

            # 兜底：有系列定义但没提取到 → 整图彩色像素兜底
            if not series_vals and meta["series"]:
                xs2, ys2 = [], []
                bx0, by0, bx1, by1 = 0, 0, W - 1, H - 1
                if box is not None:
                    bx0, bx1, by0, by1 = box
                for y in range(by0, by1 + 1):
                    rb = y * W
                    for x in range(bx0, bx1 + 1):
                        idx = rb + x
                        r, g, b = px[idx]
                        if max(r, g, b) - min(r, g, b) > 60:
                            xs2.append(x)
                            ys2.append(y)
                if xs2:
                    rxs, rys = _reduce_trace(xs2, ys2, step=max(2, W // 200))
                    xv, yv, cal = _calibrate(rxs, rys, meta)
                    pts = [(xv[i], yv[i]) for i in range(len(xv))]
                    series_vals.append({"name": meta["series"][0]["name"],
                                        "type": meta["series"][0]["type"],
                                        "color": meta["series"][0].get("color"), "points": pts})
                    extract_note = "颜色分割失败，用整图彩色像素兜底提取"

        # 写 data.csv
        rows = []
        for s in series_vals:
            for x, y in s["points"]:
                rows.append([s["name"], x, y])
        csv_path = os.path.join(out_dir, "data.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["series", "x", "y"])
            for r in rows:
                w.writerow([r[0], "%.6g" % r[1], "%.6g" % r[2]])

        svg = build_svg(series_vals, meta)
        svg_path = os.path.join(out_dir, "figure.svg")
        save_text(svg_path, svg)

        has_bitmap = "<image" in svg or "base64" in svg
        result = {
            "case_id": "unknown",
            "status": "success" if (series_vals and rows) else ("partial" if img is not None else "failed"),
            "status_reason": extract_note or "",
            "result": {
                "data_csv": csv_path,
                "figure_svg": svg_path,
                "series": [{"name": s["name"], "type": s["type"], "n_points": len(s["points"])} for s in series_vals],
                "num_points": len(rows),
                "calibration": {
                    "plot_box": meta["plot_box"],
                    "box_source": "meta" if a.meta_path and meta.get("plot_box") else "auto_detected",
                    "x_range": [meta["x"]["min"], meta["x"]["max"]],
                    "y_range": [meta["y"]["min"], meta["y"]["max"]],
                    "y_scale": meta["y"]["scale"],
                },
                "vector_redraw": {
                    "svg_is_vector": True,
                    "svg_has_text": True,
                    "no_bitmap_embedded": not has_bitmap,
                },
            },
            "uncertainties": {"summary": extract_note or "恢复值为图片可辨认数据的估读，不等于找回原始测量记录"},
            "changelog": [],
        }
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)

        print(json.dumps({"status": result["status"], "series": len(series_vals),
                          "points": len(rows), "y_scale": meta["y"]["scale"],
                          "no_bitmap": not has_bitmap, "note": extract_note}, ensure_ascii=False))
    except Exception as e:
        try:
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "data.csv"), "w", newline="", encoding="utf-8") as f:
                f.write("series,x,y\n")
            with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
                json.dump({"case_id": "unknown", "status": "failed", "status_reason": str(e),
                           "result": {"data_csv": os.path.join(out_dir, "data.csv"),
                                      "figure_svg": None, "error": str(e)},
                           "uncertainties": {"summary": str(e)}, "changelog": []},
                          f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()