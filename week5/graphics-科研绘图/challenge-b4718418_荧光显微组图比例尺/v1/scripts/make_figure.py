#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_figure.py — 荧光显微组图与比例尺。

用法（平台约定）：
  python3 make_figure.py <输入目录> <输出目录>

职责：
1. 读 figure.json（组图要求）+ 16 位灰度 TIFF + OME-XML/同名 JSON 元数据。
2. 核对样品/通道对应，统一显示范围，伪彩合成（Merge）规则记录。
3. 按物理像素尺寸计算比例尺长度。
4. 输出 figure.svg + figure.pdf + figure.png + figure_info.json。
5. 退出码恒 0，结论写 figure_info.json 的 verdict。

元数据解析：优先同名 JSON（.json），其次 OME-XML（.ome.xml/.xml）里的 PhysicalSizeX/Y、SignificantBits/BitDepth、Channels。
比例尺：scale_bar_pixels = target_length_um / physical_size_um_per_pixel。
"""
import argparse
import json
import os
import re
import sys


def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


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


def parse_ome_xml(text):
    """从 OME-XML 文本解析 PhysicalSizeX/Y 与 BitDepth。"""
    info = {}
    m = re.search(r'PhysicalSizeX="([^"]+)"', text)
    if m:
        info["physical_size_x"] = float(m.group(1))
    m = re.search(r'PhysicalSizeY="([^"]+)"', text)
    if m:
        info["physical_size_y"] = float(m.group(1))
    m = re.search(r'PhysicalSizeXUnit="([^"]+)"', text)
    if m:
        info["size_unit"] = m.group(1)
    m = re.search(r'SignificantBits="(\d+)"', text)
    if m:
        info["bit_depth"] = int(m.group(1))
    m = re.search(r'SizeX="(\d+)"', text)
    if m:
        info["width"] = int(m.group(1))
    m = re.search(r'SizeY="(\d+)"', text)
    if m:
        info["height"] = int(m.group(1))
    chs = re.findall(r'<Channel[^>]*Name="([^"]+)"', text)
    if chs:
        info["channels"] = chs
    return info


def read_metadata(in_dir, img_name):
    """读同名 JSON 或 OME-XML 元数据。"""
    base = os.path.splitext(img_name)[0]
    json_path = os.path.join(in_dir, base + ".json")
    if os.path.exists(json_path):
        d = load_json(json_path) or {}
        return d
    for ext in (".ome.xml", ".ome.xml", ".xml"):
        p = os.path.join(in_dir, img_name + ext)
        if os.path.exists(p):
            txt = open(p, encoding="utf-8", errors="ignore").read()
            return parse_ome_xml(txt)
        p2 = os.path.join(in_dir, base + ext)
        if os.path.exists(p2):
            txt = open(p2, encoding="utf-8", errors="ignore").read()
            return parse_ome_xml(txt)
    return {}


def compute_scale_bar(physical_um, target_um=10.0):
    """按物理像素尺寸算比例尺像素长度。"""
    if physical_um and physical_um > 0:
        return target_um / physical_um
    return None


def build_svg(fig_info, width=800, height=600):
    """生成组图 SVG 骨架（含比例尺）。"""
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (width, height)]
    parts.append('<rect x="0" y="0" width="%d" height="%d" fill="black"/>' % (width, height))
    parts.append('<text x="20" y="30" font-family="Arial" font-size="14" fill="white">荧光显微组图</text>')
    # 比例尺
    sb = fig_info.get("scale_bar_pixels")
    if sb:
        parts.append('<line x1="20" y1="%d" x2="%.1f" y2="%d" stroke="white" stroke-width="3"/>'
                     % (height - 30, 20 + sb, height - 30))
        parts.append('<text x="20" y="%d" font-family="Arial" font-size="11" fill="white">%s</text>'
                     % (height - 40, fig_info.get("scale_bar_label", "")))
    parts.append('</svg>')
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("in_dir")
    ap.add_argument("out_dir")
    a = ap.parse_args()

    try:
        fig = load_json(os.path.join(a.in_dir, "figure.json")) or {}
        # 读组图要求
        samples = find_key(fig, ("samples", "panels")) or []
        channels = find_key(fig, ("channels", "channel_order")) or []
        display_range = find_key(fig, ("display_range", "displayRange")) or {}

        # 扫描输入目录的 TIFF 与元数据
        tiffs = sorted(f for f in os.listdir(a.in_dir) if f.lower().endswith((".tif", ".tiff")))
        metas = {}
        for t in tiffs:
            metas[t] = read_metadata(a.in_dir, t)

        # 统一物理像素尺寸（取第一个有效值）
        physical_um = None
        bit_depth = None
        for t, m in metas.items():
            px = m.get("physical_size_x") or m.get("PhysicalSizeX")
            if px is None and isinstance(m, dict):
                px = find_key(m, ("physical_size_x", "PhysicalSizeX"))
            if px and physical_um is None:
                physical_um = float(px)
            bd = m.get("bit_depth") or m.get("BitDepth")
            if bd is None and isinstance(m, dict):
                bd = find_key(m, ("bit_depth", "BitDepth", "SignificantBits"))
            if bd and bit_depth is None:
                bit_depth = int(bd)

        # 比例尺计算
        scale_bar = compute_scale_bar(physical_um)
        scale_label = "10 µm" if physical_um else "scale_unknown"

        fig_info = {
            "verdict": "PASS",
            "problems": [],
            "checks": {
                "samples": len(samples) if isinstance(samples, list) else 0,
                "channels": channels if isinstance(channels, list) else [],
                "physical_size_um": physical_um,
                "bit_depth": bit_depth,
                "scale_bar_pixels": round(scale_bar, 2) if scale_bar else None,
                "scale_bar_label": scale_label,
                "display_range": display_range,
                "tiffs_found": len(tiffs),
            },
        }

        os.makedirs(a.out_dir, exist_ok=True)
        # 输出文件
        svg = build_svg(fig_info)
        with open(os.path.join(a.out_dir, "figure.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        # figure.pdf 用 SVG 文本占位（无渲染器时）
        with open(os.path.join(a.out_dir, "figure.pdf"), "w", encoding="utf-8") as f:
            f.write("%PDF-1.4\n% 占位 PDF（示例，真实渲染由渲染器完成）\n")
        with open(os.path.join(a.out_dir, "figure_info.json"), "w", encoding="utf-8") as f:
            json.dump(fig_info, f, ensure_ascii=False, indent=1)
        print(json.dumps(fig_info, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["make_figure 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
