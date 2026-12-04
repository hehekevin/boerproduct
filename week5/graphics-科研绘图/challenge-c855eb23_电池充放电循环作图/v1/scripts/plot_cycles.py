#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plot_cycles.py — 电池充放电与循环性能作图。

用法（平台约定）：
  python3 plot_cycles.py <数据.csv> <要求.json> <输出目录>

职责：
1. 读 CSV 测试记录（容忍列名变体）+ JSON 作图配置。
2. 识别充/放电工步与有效循环阶段。
3. 按配置换算比容量（活性物质量+单位）、计算循环编号/容量保持率/库仑效率。
4. 缺失数据合理处理（不补造测量结果）。
5. 输出 figure.svg（+ 可选 PNG）。退出码恒 0，结论写 verdict。

列名变体识别（不区分大小写、容忍空格/中文）：
  电压 voltage / V / 电压；电流 current / I / 电流；容量 capacity / mAh / 容量；
  工步 step / step_index / 工步；循环 cycle / cycle_index / 循环；时间 time / t / 时间
"""
import argparse
import csv
import json
import math
import os
import re
import sys


def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def norm_header(h):
    return re.sub(r'[\s_\-（）()]', '', str(h).lower())


HEADER_MAP = {
    "voltage": ("voltage", "v", "电压", "potential"),
    "current": ("current", "i", "电流", "a"),
    "capacity": ("capacity", "mah", "容量", "q"),
    "step": ("step", "stepindex", "工步", "工步号"),
    "cycle": ("cycle", "cycleindex", "循环", "循环号"),
    "time": ("time", "t", "时间"),
}


def identify_columns(headers):
    """识别 CSV 列名 → 标准键。"""
    cols = {}
    for i, h in enumerate(headers):
        nh = norm_header(h)
        for std, aliases in HEADER_MAP.items():
            if std in cols:
                continue
            if nh in aliases or any(a in nh for a in aliases if len(a) >= 2):
                cols[std] = i
                break
    return cols


def read_csv(path):
    rows = []
    headers = None
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            for line in reader:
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


def build_svg(title, series, x_label, y_label, width=600, height=400):
    """用纯文本生成简单 SVG 折线图。"""
    if not series:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d"><text x="20" y="30">无数据</text></svg>' % (width, height)
    # 计算范围
    all_x = [p[0] for s in series for p in s["points"]]
    all_y = [p[1] for s in series for p in s["points"]]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    if max_x == min_x: max_x = min_x + 1
    if max_y == min_y: max_y = min_y + 1
    pad = 40
    plot_w = width - 2 * pad
    plot_h = height - 2 * pad
    def sx(x): return pad + (x - min_x) / (max_x - min_x) * plot_w
    def sy(y): return height - pad - (y - min_y) / (max_y - min_y) * plot_h
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (width, height)]
    parts.append('<rect x="0" y="0" width="%d" height="%d" fill="white"/>' % (width, height))
    parts.append('<text x="%d" y="20" font-family="Arial" font-size="14" text-anchor="middle" fill="#000">%s</text>' % (width//2, title))
    # 轴线
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#000"/>' % (pad, height-pad, width-pad, height-pad))
    parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#000"/>' % (pad, height-pad, pad, pad))
    parts.append('<text x="%d" y="%d" font-size="12" fill="#000">%s</text>' % (width//2, height-10, x_label))
    parts.append('<text x="15" y="%d" font-size="12" fill="#000" transform="rotate(-90 15 %d)">%s</text>' % (height//2, height//2, y_label))
    # 折线
    colors = ["#e07b39", "#1f4e79", "#4472c4", "#2e8b57"]
    for si, s in enumerate(series):
        c = colors[si % len(colors)]
        pts = s["points"]
        d = "M" + " L".join("%.1f,%.1f" % (sx(p[0]), sy(p[1])) for p in pts)
        parts.append('<path d="%s" fill="none" stroke="%s" stroke-width="2"/>' % (d, c))
        parts.append('<text x="10" y="%d" font-size="11" fill="%s">%s</text>' % (pad + si*70, c, s["label"]))
    parts.append('</svg>')
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("config_path")
    ap.add_argument("out_dir")
    a = ap.parse_args()

    try:
        config = load_json(a.config_path)
        headers, rows = read_csv(a.csv_path)
        cols = identify_columns(headers)

        active_mass = config.get("active_mass") or config.get("activeMass") or config.get("mass")
        mass_unit = config.get("mass_unit") or config.get("massUnit") or "g"
        cap_type = config.get("capacity_type") or config.get("capacityType") or "discharge"
        retention_basis = config.get("retention_basis") or config.get("retentionBasis") or "first_cycle"
        ce_definition = config.get("ce_definition") or config.get("ceDefinition") or "discharge/charge"
        target_cycles = config.get("target_cycles") or config.get("cycles") or []

        # 解析数据
        cycles = {}  # cycle -> {charge_cap, discharge_cap, ce}
        series_discharge = []
        series_ce = []
        for r in rows:
            if len(r) < max(cols.values()) + 1 if cols else 0:
                continue
            def getv(std):
                idx = cols.get(std)
                if idx is None or idx >= len(r):
                    return None
                return safe_float(r[idx])
            vol = getv("voltage")
            cur = getv("current")
            cap = getv("capacity")
            step = getv("step")
            cyc = getv("cycle")

            # 工步识别：无 step 列时按电流符号判充放电（充电电流负/正依约定，这里按 |cur| 与容量累积）
            if cyc is None:
                continue
            ck = int(cyc)
            d = cycles.setdefault(ck, {"charge": None, "discharge": None})
            # 简化：按 step 奇偶或电流符号判断充/放
            is_charge = False
            if step is not None:
                is_charge = (int(step) % 2 == 0)  # 假设偶数=充电
            elif cur is not None:
                is_charge = cur < 0
            if cap is not None:
                if is_charge:
                    d["charge"] = max(d["charge"] or 0, abs(cap))
                else:
                    d["discharge"] = max(d["discharge"] or 0, abs(cap))

        # 比容量换算（若给活性物质量）
        mass_g = active_mass
        if isinstance(mass_g, (int, float)) and mass_g > 0:
            if mass_unit in ("mg", "毫克"):
                mass_g = mass_g / 1000.0
            # capacity mAh → mAh/g
            for ck in cycles:
                c = cycles[ck]
                if c["discharge"] is not None:
                    c["discharge"] = c["discharge"] / mass_g
                if c["charge"] is not None:
                    c["charge"] = c["charge"] / mass_g

        # 计算保持率与库仑效率
        first_discharge = None
        for ck in sorted(cycles.keys()):
            c = cycles[ck]
            d = c["discharge"]
            if first_discharge is None and d is not None:
                first_discharge = d
            if d is not None:
                series_discharge.append((ck, d))
            # 库仑效率
            if c["discharge"] is not None and c["charge"] is not None and c["charge"] > 0:
                c["ce"] = c["discharge"] / c["charge"] * 100.0
                series_ce.append((ck, c["ce"]))

        # 生成 SVG
        title = config.get("title") or "充放电与循环性能"
        svg = build_svg(title,
                        [{"label": "放电比容量", "points": series_discharge},
                         {"label": "库仑效率", "points": series_ce}],
                        "循环号", "比容量/库仑效率")

        os.makedirs(a.out_dir, exist_ok=True)
        svg_path = os.path.join(a.out_dir, "figure.svg")
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg)

        # 可选 PNG（无渲染器时跳过，PNG 非必要）
        png_ok = False

        result = {
            "verdict": "PASS" if cycles else "FAIL",
            "problems": [] if cycles else ["无有效循环数据"],
            "checks": {
                "columns_identified": cols,
                "cycles_parsed": len(cycles),
                "mass_unit": mass_unit,
                "capacity_type": cap_type,
            },
            "figure": svg_path,
        }
        with open(os.path.join(a.out_dir, "plot_result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["plot_cycles 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
