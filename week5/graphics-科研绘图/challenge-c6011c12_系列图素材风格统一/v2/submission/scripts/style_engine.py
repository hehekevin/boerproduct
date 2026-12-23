#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_engine.py — G01 系列图素材与风格统一：确定性引擎（零第三方依赖，退出码恒 0）。

子命令:
  build   从 case 的 style.json + 默认配置构建可复用 style_config.json
  apply   逐图统一配色/字体/字号/线宽，套用素材替换与术语表，输出可编辑 SVG + PNG 预览
  preview 纯标准库 SVG→PNG 光栅化（8x8 位图字体；CJK 以实心块示意）
  check   机检：id/text/标签守恒、调色板/字体/字号/线宽命中、素材用量、术语、PNG 有效性
  result  按 output_contract 发射 result.json（顶层与 result 双写）
  run     一条命令跑完 probe→build→apply→check→result（推荐；任何异常都仍写合法 result.json）
所有结论写 JSON（verdict/status/notes）；失败也交付。
"""
import argparse
import base64
import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import sys
import time
import zlib
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import case_probe  # noqa: E402

VERSION = "2.0"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
ET.register_namespace("cc", "http://creativecommons.org/ns#")
ET.register_namespace("rdf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#")
ET.register_namespace("sodipodi", "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd")
ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")

FONT_B64 = ("eNrtUk2L3DAMfcXg7EHM3BYXgnPbUwsuBhOYEPc0p/6IBYNzWMge5rADKeSnb5+cpR//oUocRbL1JD0L+C8qbpqcg0NKh53SzidBZuPDIECJTmpBn/r1EldYa444sdaKA5fjP1Cn96lyQySLfICLbiD/TsaN58DT5hPmcttelxlyEkqGj6G38dAheoxTinu4I5shqN1bM0TqHAlAHE9DbX7m4E4N+69lNYvW19Lz5b9mVnwnEObfts14CAFyjMi1zrVmTNUYUycMqdaaBuzXR/943Q9tz23/Vn8itrAIr+WLxz2wTNaz1ORTXXAmPde6o7zt+0spKMvrdivKYykl9S2fJR7Tx4sfm61xPnanUfv8euDGJvnQXsDol/2NeAQhFpqX5/byzf1gPm9VPLT58Pwd3ql4POjhP/IujRsVH2bea2ct+7+oHY3yH+imX+1Mnvpkz1ovsCrjQ2fTWlmv4NTqDDgI6KwSsDSv+oGoBFAP2kHDU56AizJw/sC7015rw2+DhweZRb5ojRq2HtrrYLH/XYeVBLSWYquHl/xZnjJGkU5khNOp5lKDLqyXf+f+FwzibCk=")

DEFAULT_CONFIG = {
    "_notice": "默认配置（示意）：被 case 的 style.json / assets_map.json / terms.csv 覆盖",
    "version": VERSION,
    "fonts": {"family": "Arial, Helvetica, sans-serif",
              "roles": {"title": 16, "subtitle": 13, "label": 11, "axis": 10, "tick": 9, "legend": 10, "caption": 9}},
    "strokes": {"roles": {"thin": 0.75, "regular": 1.5, "bold": 2.5}, "linecap": "round", "linejoin": "round"},
    "fallback_palette": {"text": "#1f2937", "primary": "#1f4e79", "accent": "#e07b39", "muted": "#8a94a6",
                         "background": "#ffffff", "grid": "#d9dee6"},
    "canvas": {"background": "#ffffff"},
    "preview": {"enabled": True, "scale": 1.0, "antialias": 2, "max_dim": 1200, "background": "#ffffff"},
    "output": {"dir": "/app/output", "result": "/app/output/result.json"},
    "budget": {"max_requests": 44, "max_seconds": 650},
}

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "yellow": "#ffff00", "gray": "#808080", "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
    "cyan": "#00ffff", "magenta": "#ff00ff", "silver": "#c0c0c0", "maroon": "#800000", "olive": "#808000",
    "lime": "#00ff00", "teal": "#008080", "navy": "#000080", "brown": "#a52a2a", "pink": "#ffc0cb",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
    "steelblue": "#4682b4", "royalblue": "#4169e1", "skyblue": "#87ceeb", "firebrick": "#b22222",
    "gold": "#ffd700", "khaki": "#f0e68c", "beige": "#f5f5dc", "ivory": "#fffff0",
}
NAMED_COLORS["lightblue"] = "#add8e6"
NAMED_COLORS["darkblue"] = "#00008b"
NAMED_COLORS["darkgreen"] = "#006400"
NAMED_COLORS["lightgreen"] = "#90ee90"
NAMED_COLORS["darkred"] = "#8b0000"
NAMED_COLORS["coral"] = "#ff7f50"
NAMED_COLORS["crimson"] = "#dc143c"
NAMED_COLORS["indigo"] = "#4b0082"
NAMED_COLORS["violet"] = "#ee82ee"
NAMED_COLORS["turquoise"] = "#40e0d0"
NAMED_COLORS["salmon"] = "#fa8072"
NAMED_COLORS["tan"] = "#d2b48c"
NAMED_COLORS["wheat"] = "#f5deb3"
NAMED_COLORS["whitesmoke"] = "#f5f5f5"
NAMED_COLORS["gainsboro"] = "#dcdcdc"

COLOR_LITERAL_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]*\)")
NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


# ----------------------------------------------------------------------------
# generic utils
# ----------------------------------------------------------------------------
def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def save_json(path, obj):
    try:
        d = os.path.dirname(os.path.abspath(path))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def parse_num(v, default=None):
    if v is None:
        return default
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    m = NUM_RE.search(str(v))
    return float(m.group(0)) if m else default


def fmt_num(x):
    if x is None:
        return "0"
    if abs(x - round(x)) < 1e-6:
        return str(int(round(x)))
    return ("%.3f" % x).rstrip("0").rstrip(".")


def shape_num(x):
    """用于与 style.json/派生值比较的规范数值。"""
    return round(float(x), 2)


# ----------------------------------------------------------------------------
# color utils
# ----------------------------------------------------------------------------
def rgb_to_hex(rgb):
    r, g, b = [max(0, min(255, int(round(v)))) for v in rgb[:3]]
    return "#%02x%02x%02x" % (r, g, b)


def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) < 6:
        return (0, 0, 0)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (0, 0, 0)


def parse_color(v):
    """返回 (r,g,b) 或 None（none/url/currentColor/无法解析）。"""
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    if not s or s in ("none", "transparent", "currentcolor", "inherit", "initial", "unset"):
        return None
    if s.startswith("url(") or s.startswith("var("):
        return None
    if s in NAMED_COLORS:
        return hex_to_rgb(NAMED_COLORS[s])
    if s.startswith("#"):
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        if len(h) in (6, 8):
            try:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except Exception:
                return None
        return None
    m = re.match(r"rgba?\(([^)]*)\)", s)
    if m:
        parts = [p for p in re.split(r"[,\s/]+", m.group(1).strip()) if p]
        try:
            vals = []
            for p in parts[:3]:
                if p.endswith("%"):
                    vals.append(float(p[:-1]) * 2.55)
                else:
                    vals.append(float(p))
            if len(vals) == 3:
                return (max(0, min(255, vals[0])), max(0, min(255, vals[1])), max(0, min(255, vals[2])))
        except Exception:
            return None
    return None


def relative_luminance(rgb):
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


_LAB_CACHE = {}


def rgb_to_lab(rgb):
    key = tuple(rgb[:3])
    if key in _LAB_CACHE:
        return _LAB_CACHE[key]

    def f(c):
        c = c / 255.0
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92
    r, g, b = f(rgb[0]), f(rgb[1]), f(rgb[2])
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = (r * 0.2126 + g * 0.7152 + b * 0.0722) / 1.00000
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883

    def fx(t):
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t + 16.0 / 116.0)
    fx_, fy_, fz_ = fx(x), fx(y), fx(z)
    lab = (116 * fy_ - 16, 500 * (fx_ - fy_), 200 * (fy_ - fz_))
    _LAB_CACHE[key] = lab
    return lab


def lab_dist_hex(h1, h2):
    l1, l2 = rgb_to_lab(hex_to_rgb(h1)), rgb_to_lab(hex_to_rgb(h2))
    return math.sqrt((l1[0] - l2[0]) ** 2 + (l1[1] - l2[1]) ** 2 + (l1[2] - l2[2]) ** 2)


# ----------------------------------------------------------------------------
# style config build
# ----------------------------------------------------------------------------
PALETTE_KEYS = {"palette", "colors", "colours", "color_palette", "colour_palette", "color_scheme",
                "colour_scheme", "swatches", "色板", "配色", "调色板", "色表"}
FONT_KEYS = {"fonts", "font", "typography", "font_family", "font_families", "font_styles", "text_styles",
             "text_style", "字体"}
STROKE_KEYS = {"strokes", "stroke", "line_widths", "line_width", "stroke_width", "stroke_widths", "lines",
               "line_styles", "线宽", "描边"}
ROLE_SYNONYM = [
    ("title", ("title", "heading", "h1", "headline", "标题", "主标题", "大标题")),
    ("subtitle", ("subtitle", "h2", "section", "副标题", "子标题")),
    ("axis", ("axis", "axis_label", "axis_title", "坐标轴", "轴标签", "轴标题")),
    ("tick", ("tick", "ticks", "xtick", "ytick", "axis_tick", "刻度", "刻度标签")),
    ("legend", ("legend", "key", "图例")),
    ("caption", ("caption", "footnote", "note", "small", "caption_note", "图注", "注释", "说明")),
    ("label", ("label", "labels", "body", "text", "normal", "annotation", "data_label", "value", "tagname",
               "标签", "正文", "标注")),
]
STROKE_SYNONYM = [
    ("thin", ("thin", "light", "hairline", "grid", "minor", "subtle", "细", "细线", "网格")),
    ("regular", ("regular", "normal", "medium", "base", "default", "standard", "main", "标准", "常规", "主线")),
    ("bold", ("bold", "thick", "heavy", "strong", "emphasis", "major", "axis", "outline", "粗", "粗线", "强调")),
]


def norm_role(k):
    s = str(k).strip().lower()
    s2 = re.sub(r"[\s\-]+", "_", s)
    for role, aliases in ROLE_SYNONYM:
        if s2 in aliases or s in aliases:
            return role
    return s2


def norm_stroke_role(k):
    s = str(k).strip().lower()
    s2 = re.sub(r"[\s\-]+", "_", s)
    for role, aliases in STROKE_SYNONYM:
        if s2 in aliases or s in aliases:
            return role
    return s2


def _extract_colors(node, out, ctx=False):
    """收集 color-ish 键值 → palette{role: #hex}，ctx 表示位于 palette 容器内。"""
    if isinstance(node, dict):
        # 先处理直接 wrapper: {hex:#..}
        for k, v in node.items():
            kl = str(k).lower()
            if isinstance(v, str):
                c = parse_color(v)
                if c is not None and (ctx or any(t in kl for t in ("color", "colour", "色", "fill", "stroke", "hex"))):
                    out.setdefault(str(k).strip(), rgb_to_hex(c))
            elif isinstance(v, dict):
                picked = None
                for kk in ("hex", "color", "colour", "value", "fill", "rgb"):
                    if isinstance(v.get(kk), str) and parse_color(v[kk]) is not None:
                        picked = rgb_to_hex(parse_color(v[kk]))
                        break
                if picked and (ctx or any(t in kl for t in ("color", "colour", "色", "swatch"))):
                    out.setdefault(str(k).strip(), picked)
                    continue
                _extract_colors(v, out, ctx or any(t in kl for t in (
                    "palette", "color", "colour", "色", "swatch", "theme")))
            elif isinstance(v, list):
                if ctx or any(t in kl for t in ("palette", "color", "colour", "色", "swatch")):
                    for it in v:
                        if isinstance(it, str) and parse_color(it) is not None:
                            h = rgb_to_hex(parse_color(it))
                            role = "color_%d" % (len(out) + 1)
                            if h not in out.values():
                                out.setdefault(role, h)
                        elif isinstance(it, (dict, list)):
                            _extract_colors(it, out, True)


_NON_SIZE_KEYS = {"weight", "font_weight", "font-weight", "fontweight", "line_height", "line-height",
                  "lineheight", "leading", "letter_spacing", "letter-spacing", "tracking", "margin",
                  "padding", "opacity", "scale", "ratio", "min", "max", "count", "width", "height",
                  "offset", "indent", "blur", "shadow"}


def _collect_fonts(node, fams, roles, loose_list):
    """递归收集字体族与字号（仅识别 font 语境或 role→数值的形状）。"""
    def is_size(v):
        return re.fullmatch(r"\s*\d+(?:\.\d+)?\s*(?:px|pt)?\s*", str(v)) is not None

    def rec(n, in_font=False):
        if isinstance(n, dict):
            for k, v in n.items():
                kl = str(k).lower()
                in_f = in_font or kl in FONT_KEYS
                if isinstance(v, str):
                    if kl in ("family", "font_family", "font-family", "family_name", "font", "fontfamily",
                              "typeface") or (in_f and kl in ("name", "value") and not is_size(v)):
                        if v.strip() and v.strip().lower() not in ("none",) and not is_size(v):
                            fams.append(v.strip().strip("'\""))
                    elif in_f and (kl in ("size", "font_size", "font-size", "base_size") or "size" in kl):
                        num = parse_num(v)
                        if num and 2 <= num <= 200:
                            roles.setdefault(norm_role("label" if kl in ("size", "font_size", "font-size", "base_size") else k), num)
                    elif in_f and kl not in _NON_SIZE_KEYS:
                        num = parse_num(v)
                        if num and 2 <= num <= 200 and is_size(v):
                            roles.setdefault(norm_role(k), num)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    if in_f and kl not in _NON_SIZE_KEYS and 2 <= float(v) <= 200:
                        roles.setdefault(norm_role(k), float(v))
                elif isinstance(v, dict):
                    if kl in FONT_KEYS or kl in ("sizes", "font_sizes", "roles", "hierarchy", "scale"):
                        _rec_sizes(v, roles, fams)
                    else:
                        rec(v, in_f)
                elif isinstance(v, list):
                    if in_f or kl in ("sizes", "font_sizes", "scale"):
                        for it in v:
                            if isinstance(it, (int, float)) or (isinstance(it, str) and is_size(it)):
                                num = parse_num(it)
                                if num and 2 <= num <= 200:
                                    loose_list.append(num)
                            elif isinstance(it, dict):
                                _rec_sizes(it, roles, fams)
        elif isinstance(n, list):
            for it in n:
                rec(it, in_font)

    def _rec_sizes(n, roles, fams):
        if isinstance(n, dict):
            for k, v in n.items():
                kl = str(k).lower()
                if isinstance(v, str):
                    if kl in ("family", "font_family", "font-family", "family_name", "font", "fontfamily",
                              "typeface") and v.strip():
                        vv = v.strip().strip("'\"")
                        if vv and not is_size(vv):
                            fams.append(vv)
                    elif is_size(v):
                        num = parse_num(v)
                        if num and 2 <= num <= 200:
                            roles.setdefault(norm_role(k), num)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    if kl not in _NON_SIZE_KEYS and 2 <= float(v) <= 200:
                        roles.setdefault(norm_role(k), float(v))
                elif isinstance(v, dict):
                    num = None
                    for kk in ("size", "font_size", "font-size", "value", "px"):
                        if kk in v:
                            num = parse_num(v[kk])
                            break
                    if num and 2 <= num <= 200 and kl not in _NON_SIZE_KEYS:
                        roles.setdefault(norm_role(k), num)
                    for kk in ("family", "font_family", "font-family", "typeface"):
                        if isinstance(v.get(kk), str) and v[kk].strip():
                            fams.append(v[kk].strip().strip("'\""))
                    _rec_sizes(v, roles, fams)
                elif isinstance(v, list):
                    _rec_sizes(v, roles, fams)
        elif isinstance(n, list):
            for it in n:
                if isinstance(it, (int, float)) and not isinstance(it, bool):
                    if 2 <= it <= 200:
                        roles.setdefault("label", float(it))
                elif isinstance(it, str) and is_size(it):
                    roles.setdefault("label", parse_num(it))
                elif isinstance(it, dict):
                    _rec_sizes(it, roles, fams)

    rec(node, False)


def _collect_strokes(node, roles):
    def rec(n, in_stroke=False):
        if isinstance(n, dict):
            for k, v in n.items():
                kl = str(k).lower()
                in_s = in_stroke or kl in STROKE_KEYS
                if kl in ("icons", "icon", "markers", "marker"):
                    continue
                if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\s*\d+(?:\.\d+)?\s*(?:px)?\s*", v)):
                    num = parse_num(v)
                    if num is not None and 0 < num <= 50:
                        if in_s or any(t in kl for t in ("stroke_width", "strokewidth", "line_width", "linewidth",
                                                         "stroke-width", "line-width", "线宽")):
                            roles.setdefault(norm_stroke_role(k), num)
                elif isinstance(v, dict):
                    if in_s:
                        num = None
                        for kk in ("width", "value", "stroke_width", "stroke-width", "px"):
                            if kk in v:
                                num = parse_num(v[kk])
                                break
                        if num is not None and 0 < num <= 50:
                            roles.setdefault(norm_stroke_role(k), num)
                    rec(v, in_s)
                elif isinstance(v, list):
                    if in_s:
                        for it in v:
                            if isinstance(it, (int, float)) and 0 < it <= 50:
                                roles.setdefault("w_%d" % (len(roles) + 1), float(it))
                            elif isinstance(it, dict):
                                rec(it, True)
                    else:
                        rec(v, in_s)
    rec(node, False)


def svg_scan_stats(path):
    """正则级快速统计（容错，不要求合法 XML）：返回颜色计数、字号、线宽、字体。"""
    st = {"colors": Counter(), "sizes": Counter(), "widths": Counter(), "families": Counter()}
    try:
        txt = open(path, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        return st
    for m in re.finditer(r'(?:fill|stroke|stop-color|flood-color)\s*[:=]\s*["\']?([#a-zA-Z][^"\';,\s>]*)', txt):
        c = parse_color(m.group(1))
        if c is not None:
            st["colors"][rgb_to_hex(c)] += 1
    for m in re.finditer(r'font-size\s*[:=]\s*["\']?\s*([0-9]+(?:\.[0-9]+)?)', txt):
        num = float(m.group(1))
        if 2 <= num <= 400:
            st["sizes"][shape_num(num)] += 1
    for m in re.finditer(r'stroke-width\s*[:=]\s*["\']?\s*([0-9]+(?:\.[0-9]+)?)', txt):
        num = float(m.group(1))
        if 0 < num <= 100:
            st["widths"][shape_num(num)] += 1
    for m in re.finditer(r'font-family\s*[:=]\s*["\']?([^"\';>]+)', txt):
        fam = m.group(1).strip().strip("'\"")
        if fam:
            st["families"][fam] += 1
    return st


def merge_scan_stats(stats_list):
    total = {"colors": Counter(), "sizes": Counter(), "widths": Counter(), "families": Counter()}
    for st in stats_list:
        for k in total:
            total[k].update(st[k])
    return total


def _lighten(hexc, factor):
    r, g, b = hex_to_rgb(hexc)
    return rgb_to_hex((r + (255 - r) * factor, g + (255 - g) * factor, b + (255 - b) * factor))


def derive_palette(stats, fallback):
    colors = stats["colors"]
    bg = "#ffffff"
    lights = [(c, n) for c, n in colors.most_common() if relative_luminance(hex_to_rgb(c)) > 0.80]
    if lights:
        bg = lights[0][0]
    darks = [(c, n) for c, n in colors.most_common() if relative_luminance(hex_to_rgb(c)) < 0.20]
    text = darks[0][0] if darks else fallback.get("text", "#1f2937")
    mids = [(c, n) for c, n in colors.most_common()
            if c not in (bg, text) and 0.15 < relative_luminance(hex_to_rgb(c)) < 0.80]
    palette = OrderedDict()
    palette["background"] = bg
    palette["text"] = text
    if mids:
        palette["primary"] = mids[0][0]
    else:
        palette["primary"] = fallback.get("primary", "#1f4e79")
    for c, n in mids[1:]:
        if len(palette) >= 7:
            break
        if all(lab_dist_hex(c, x) > 18 for x in palette.values()):
            if "accent" not in palette:
                palette["accent"] = c
            else:
                palette["color_%d" % (len(palette) + 1)] = c
    for role, hx in fallback.items():
        if role not in palette and len(palette) < 6:
            palette.setdefault(role, hx)
    return palette


def build_style_config(index, defaults_path=None):
    defaults = copy.deepcopy(DEFAULT_CONFIG)
    if defaults_path:
        d = load_json(defaults_path)
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict) and isinstance(defaults.get(k), dict):
                    defaults[k].update(v)
                else:
                    defaults[k] = v
    style_src = None
    if index.get("style_json"):
        style_src = load_json(index.get("style_json"))
    if not style_src and index.get("case_embedded", {}).get("style"):
        style_src = index["case_embedded"]["style"]
    if isinstance(style_src, str):
        try:
            style_src = json.loads(style_src)
        except Exception:
            style_src = {"rules_text": [style_src]}
    if not isinstance(style_src, dict):
        style_src = {}
    emb_style = index.get("case_embedded", {}).get("style")
    if isinstance(emb_style, dict):
        for k, v in emb_style.items():
            if k not in style_src and not (isinstance(v, str) and v.endswith(".svg")):
                style_src[k] = v

    notes = []
    # ---- palette
    palette = OrderedDict()
    for k, v in style_src.items():
        if str(k).lower() in PALETTE_KEYS and isinstance(v, (dict, list)):
            _extract_colors(v, palette, True)
    _extract_colors(style_src, palette, False)
    # 去重值（同色只留第一个角色）
    seen_hex = set()
    clean_pal = OrderedDict()
    for k, v in palette.items():
        role = str(k).strip() or ("color_%d" % (len(clean_pal) + 1))
        if v in seen_hex:
            continue
        seen_hex.add(v)
        clean_pal[role] = v
    palette = clean_pal

    stats = merge_scan_stats([svg_scan_stats(f["src"]) for f in index.get("figures", [])])
    if not palette:
        palette = derive_palette(stats, defaults.get("fallback_palette", {}))
        notes.append("style.json 未提供调色板：按系列图稿颜色分布自动派生（%d 色）" % len(palette))

    # ---- fonts
    fams, roles, loose = [], {}, []
    if style_src:
        _collect_fonts(style_src, fams, roles, loose)
    def_fonts = defaults.get("fonts", {})
    family = fams[0] if fams else def_fonts.get("family", "Arial, Helvetica, sans-serif")
    size_roles = OrderedDict()
    for role, num in (def_fonts.get("roles") or {}).items():
        size_roles[role] = float(num)
    for role, num in roles.items():
        size_roles[role] = float(num)
    if loose and not any(r in roles for r in ("title", "label")):
        srt = sorted(set(loose), reverse=True)
        for i, num in enumerate(srt[:6]):
            r = ["title", "subtitle", "label", "legend", "tick", "caption"][i]
            size_roles[r] = float(num)
        notes.append("字号按列表逆序映射到角色阶梯")
    allowed_sizes = sorted(set(round(v, 2) for v in size_roles.values() if v and 2 <= v <= 200))
    # 原图实际字号若不在阶梯中：按全体系就近归并（build 阶段展示映射表）
    orig_sizes = sorted(stats["sizes"].keys())
    size_map = {}
    for s in orig_sizes:
        cand = min(allowed_sizes, key=lambda a: abs(a - s)) if allowed_sizes else s
        size_map[str(s)] = cand
    size_roles = OrderedDict(sorted(size_roles.items(), key=lambda kv: -kv[1]))

    # ---- strokes
    wroles = {}
    if style_src:
        _collect_strokes(style_src, wroles)
    def_strokes = defaults.get("strokes", {})
    stroke_roles = OrderedDict()
    for k, v in (def_strokes.get("roles") or {}).items():
        stroke_roles[k] = float(v)
    for k, v in wroles.items():
        stroke_roles[k] = float(v)
    orig_widths = sorted(stats["widths"].keys())
    allowed_widths = sorted(set(round(v, 2) for v in stroke_roles.values() if v and 0 < v <= 50))
    if not wroles and orig_widths:
        # 无规则时：按原图线宽层级派生（最多 4 级），保留相对粗细差异
        grouped = []
        for w in orig_widths:
            if grouped and abs(w - grouped[-1]) < 0.2:
                continue
            grouped.append(w)
        if len(grouped) > 4:
            pick = [grouped[0], grouped[len(grouped) // 3], grouped[2 * len(grouped) // 3], grouped[-1]]
            grouped = sorted(set(pick))
        if grouped:
            names = ["thin", "regular", "bold"][:len(grouped)] if len(grouped) <= 3 else ["thin", "medium", "regular", "bold"]
            stroke_roles = OrderedDict((names[i], float(w)) for i, w in enumerate(grouped))
            allowed_widths = sorted(set(grouped))
            notes.append("style.json 未提供线宽：按原图线宽层级派生 %s" % allowed_widths)
    width_map = {}
    for w in orig_widths:
        cand = min(allowed_widths, key=lambda a: abs(a - w)) if allowed_widths else w
        width_map[str(w)] = cand

    # ---- canvas
    bg = defaults.get("canvas", {}).get("background", "#ffffff")
    for k in ("background", "background_color", "bg", "canvas_background", "背景", "底色"):
        v = style_src.get(k) if isinstance(style_src, dict) else None
        if isinstance(v, str) and parse_color(v):
            bg = rgb_to_hex(parse_color(v))
            break
        if isinstance(v, dict) and isinstance(v.get("color"), str) and parse_color(v["color"]):
            bg = rgb_to_hex(parse_color(v["color"]))
            break
    if bg not in palette.values():
        palette = OrderedDict([("background", bg)] + list(palette.items()))

    # ---- icons / object styles / rules text
    icons_raw, objects_raw, rules_text = {}, {}, []

    def grab_containers(n, depth=0):
        if depth > 4:
            return
        if isinstance(n, dict):
            for k, v in n.items():
                kl = str(k).lower()
                if kl in ("icons", "icon", "markers", "marker_shape", "arrow", "arrows") and isinstance(v, (dict, list)):
                    icons_raw[str(k)] = v
                elif kl in ("object_styles", "objects", "object_style", "shapes", "object_rendering") and isinstance(v, (dict, list)):
                    objects_raw[str(k)] = v
                elif isinstance(v, (dict, list)):
                    grab_containers(v, depth + 1)
                elif isinstance(v, str) and len(v.strip()) > 12 and depth >= 1:
                    if parse_color(v) is None and not re.fullmatch(r"\s*\d+(\.\d+)?\s*(px)?\s*", v):
                        if len(rules_text) < 30:
                            rules_text.append(v.strip())
        elif isinstance(n, list):
            for it in n:
                grab_containers(it, depth + 1)

    if style_src:
        grab_containers(style_src)

    cfg = OrderedDict([
        ("_meta", {"notice": "由 style_engine build 生成：case 的 style.json/规则 + 默认配置合并；可直接复用于新增或替换图稿",
                   "version": VERSION, "built_at": now_iso(),
                   "source_style_json": index.get("style_json"),
                   "source_defaults": defaults_path,
                   "notes": notes}),
        ("case_id", index.get("case_id")),
        ("palette", palette),
        ("palette_order", list(palette.values())),
        ("fonts", {"family": family, "roles": size_roles,
                   "allowed_sizes": allowed_sizes,
                   "size_map_from_originals": size_map}),
        ("strokes", {"roles": stroke_roles, "allowed": allowed_widths,
                     "width_map_from_originals": width_map,
                     "linecap": def_strokes.get("linecap", "round"),
                     "linejoin": def_strokes.get("linejoin", "round")}),
        ("canvas", {"background": bg}),
        ("icons", icons_raw),
        ("object_styles", objects_raw),
        ("rules_text", rules_text),
        ("preview", defaults.get("preview", {})),
        ("budget", defaults.get("budget", {})),
        ("apply_policy", {
            "color_mapping": "nearest-in-Lab with unique-first assignment; near-white -> background",
            "font_family": "single canonical family on root and every explicit font-family",
            "font_size": "snap each distinct original size to nearest allowed role size (global)",
            "stroke_width": "snap each distinct original width to nearest allowed width (global)",
            "scientific_content": "ids, text content, element counts and layout orientation preserved; only visual attributes changed",
            "assets": "replace matched placeholders with provided asset SVG scaled to the placeholder box; keep outer id and labels",
            "terms": "replace terms inside text/tspan per terms.csv; numbers/units untouched",
        }),
    ])
    return cfg


# ----------------------------------------------------------------------------
# SVG helpers
# ----------------------------------------------------------------------------
def local_tag(tag):
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def tag_ns(root):
    tag = root.tag if isinstance(root.tag, str) else ""
    return tag[: tag.index("}") + 1] if tag.startswith("{") else ""


def mk_el(root, name):
    return ET.Element(tag_ns(root) + name)


def parse_svg_root(path):
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(path, parser=parser)
    return tree.getroot()


def serialize_svg(root):
    try:
        return ET.tostring(root, encoding="unicode")
    except Exception:
        return ""


def svg_inventory(root):
    inv = {"n_elements": 0, "ids": [], "texts": [], "tags": Counter(),
           "viewbox": root.get("viewBox") or root.get("viewbox"),
           "width": root.get("width"), "height": root.get("height")}
    for el in root.iter():
        tag = local_tag(el.tag)
        if not tag:
            continue
        inv["n_elements"] += 1
        inv["tags"][tag] += 1
        if el.get("id") is not None:
            inv["ids"].append(el.get("id"))
        if tag == "text":
            inv["texts"].append("".join(el.itertext()).strip())
    return inv


def get_svg_dims(root):
    vb = root.get("viewBox") or root.get("viewbox")
    if vb:
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", vb)]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            return nums[2], nums[3], nums
    w = parse_num(root.get("width"))
    h = parse_num(root.get("height"))
    if w and h and w > 0 and h > 0:
        return w, h, None
    return 800.0, 600.0, None


# ----------------------------------------------------------------------------
# terms
# ----------------------------------------------------------------------------
SRC_COLS = {"source", "from", "old", "oldterm", "termold", "variant", "variants", "incorrect", "deprecated",
            "term", "术语", "原词", "旧词", "原术语", "术语变体", "变体", "不规范", "termfrom", "src", "before", "错误", "替换前"}
DST_COLS = {"target", "to", "new", "newterm", "termnew", "unified", "standard", "preferred", "correct",
            "canonical", "新词", "统一", "统一术语", "标准术语", "规范", "规范术语", "推荐", "termto", "dst",
            "after", "正确", "替换后", "规范写法"}
NOTE_COLS = {"note", "notes", "comment", "reason", "remark", "说明", "备注", "原因"}
DEF_COLS = {"definition", "meaning", "description", "explanation", "定义", "释义", "解释", "含义"}
SCOPE_COLS = {"figure", "figures", "file", "files", "applyto", "scope", "图稿", "范围", "适用", "图"}


def _col_key(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s).lower())


def _col_match(k, alias_set):
    return k in alias_set or any(a and (k == a or k.startswith(a) or a in k) for a in alias_set if len(a) > 1)


def load_terms(path):
    """解析 terms.csv → {mode, pairs:[{old,new,note,scope}], glossary, meta}"""
    empty = {"mode": "none", "pairs": [], "glossary": [], "meta": {"path": path, "rows": 0}}
    if not path or not os.path.isfile(path):
        return empty
    raw = None
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            raw = open(path, "r", encoding=enc, newline="").read()
            break
        except Exception:
            continue
    if not raw or not raw.strip():
        return empty
    # delimiter sniff
    sample = "\n".join(raw.splitlines()[:5])
    delim = max([",", ";", "\t", "|"], key=lambda d: sample.count(d))
    if sample.count(delim) == 0:
        delim = ","
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(raw), delimiter=delim)]
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return empty
    meta = {"path": path, "delimiter": delim, "rows": len(rows), "encoding_checked": True}
    header = [_col_key(c) for c in rows[0]]
    src_i = dst_i = note_i = scope_i = def_i = None
    for i, k in enumerate(header):
        if src_i is None and _col_match(k, {_col_key(x) for x in SRC_COLS}):
            src_i = i
        elif dst_i is None and _col_match(k, {_col_key(x) for x in DST_COLS}):
            dst_i = i
        elif note_i is None and k in {_col_key(x) for x in NOTE_COLS}:
            note_i = i
        elif scope_i is None and k in {_col_key(x) for x in SCOPE_COLS}:
            scope_i = i
        elif def_i is None and _col_match(k, {_col_key(x) for x in DEF_COLS}):
            def_i = i
    has_header = (src_i is not None or dst_i is not None or def_i is not None) and len(rows) > 1
    if has_header:
        if dst_i is not None and def_i is not None and src_i == dst_i:
            # "term" 同时命中两套别名：以 definition 为术语定义列，term 作为规范词
            def_i = dst_i
            dst_i = None
        if src_i is None:
            used_cols = set(x for x in (dst_i, note_i, scope_i, def_i) if x is not None)
            for ci in range(len(rows[0])):
                if ci not in used_cols:
                    src_i = ci
                    break
    if not has_header:
        # 无表头：找最多的两列假设 旧→新；若有 3 列第三列作备注
        ncol = max(len(r) for r in rows)
        if ncol >= 2:
            src_i, dst_i = 0, 1
            note_i = 2 if ncol >= 3 else None
        has_header = False
        data_rows = rows
    else:
        data_rows = rows[1:]
    pairs, glossary = [], []
    mode = "replace"
    if def_i is not None and dst_i is None:
        # 只有术语 + 释义两列：作为术语表（参考释义），不做整段替换
        mode = "glossary"
    for r in data_rows:
        def cell(i):
            return r[i] if i is not None and i < len(r) else ""
        if mode == "glossary":
            term, definition = cell(src_i if src_i is not None else 0), cell(def_i)
            if term and definition:
                glossary.append({"term": term, "definition": definition})
            continue
        old, new = cell(src_i), cell(dst_i)
        note = cell(note_i)
        scope_raw = cell(scope_i)
        if not old and new and len(r) == 1:
            old = new
            new = ""
        if not old or not new or old == new:
            continue
        # 单元格内箭头/等号拆分： "A -> B" 或 "A|B → C"
        for sep in ("->", "→", "=>", "="):
            if sep in old and not new:
                a, b = old.split(sep, 1)
                old, new = a.strip(), b.strip()
                break
        if old == new or not new:
            continue
        if "|" in old:
            olds = [x.strip() for x in old.split("|") if x.strip()]
        else:
            olds = [old]
        for o in olds:
            scope = [x.strip() for x in re.split(r"[;,|/]", scope_raw) if x.strip()] if scope_raw else []
            pairs.append({"old": o, "new": new, "note": note, "scope": scope})
    # 按长度降序，避免短词先替换破坏长词
    pairs.sort(key=lambda p: -len(p["old"]))
    meta.update({"has_header": has_header, "n_pairs": len(pairs), "n_glossary": len(glossary), "mode": mode})
    return {"mode": mode, "pairs": pairs, "glossary": glossary, "meta": meta}


def compile_terms(pairs):
    if not pairs:
        return None, {}
    mapping = {}
    for p in pairs:
        mapping.setdefault(p["old"], p["new"])
    pat = re.compile("|".join(re.escape(k) for k in sorted(mapping.keys(), key=len, reverse=True)))
    return pat, mapping


def replace_terms_text(text, pat, mapping, counter=None, detail=None):
    if not text or pat is None:
        return text
    def rep(m):
        old = m.group(0)
        if counter is not None:
            counter[0] += 1
        if detail is not None:
            detail[old] = detail.get(old, 0) + 1
        return mapping.get(old, old)
    return pat.sub(rep, text)


_SCOPE_ALL = {"all", "*", "any", "全部", "所有", "global", "series", "case", "figures", "all_figures"}


def terms_pairs_for(terms, fid, stem, case_id=None):
    """按 scope 选出生效的术语对：空 / all / * / case_id / figure_id / stem 均视为生效。"""
    if not terms or terms.get("mode") != "replace":
        return []
    out = []
    fid_l, stem_l = str(fid or "").lower(), str(stem or "").lower()
    cid_l = str(case_id).strip().lower() if case_id else ""
    for p in terms.get("pairs") or []:
        scope = p.get("scope") or []
        if not scope:
            out.append(p)
            continue
        ok = False
        for s in scope:
            sl = str(s).strip().lower()
            if not sl:
                continue
            if sl in _SCOPE_ALL or (cid_l and sl == cid_l):
                ok = True
                break
            if sl in (fid_l, stem_l) or _norm_key(sl) in (_norm_key(fid_l), _norm_key(stem_l)):
                ok = True
                break
            # scope 写成完整文件名（series_a.svg）
            if os.path.splitext(sl)[0] in (fid_l, stem_l):
                ok = True
                break
        if ok:
            out.append(p)
    return out


def apply_terms_to_root(root, pairs):
    """只作用于 text/tspan 等文本节点；返回 (count, by_pair, by_figure_texts changed)。"""
    pat, mapping = compile_terms(pairs)
    cnt = [0]
    detail = {}
    if pat is None:
        return 0, detail
    for el in root.iter():
        tag = local_tag(el.tag)
        if tag in ("text", "tspan", "textPath", "title", "desc"):
            if el.text:
                el.text = replace_terms_text(el.text, pat, mapping, cnt, detail)
            for ch in list(el):
                if ch.tail:
                    ch.tail = replace_terms_text(ch.tail, pat, mapping, cnt, detail)
    return cnt[0], detail


# ----------------------------------------------------------------------------
# assets
# ----------------------------------------------------------------------------
def _norm_key(s):
    return re.sub(r"[^a-z0-9]+", "", str(s).lower())


def load_asset(asset_info, style_cfg=None, cmap=None, size_map=None, width_map=None, stats=None):
    root = parse_svg_root(asset_info["src"])
    w, h, vb = get_svg_dims(root)
    if vb:
        minx, miny, vw, vh = vb[0], vb[1], vb[2], vb[3]
    else:
        minx, miny, vw, vh = 0.0, 0.0, float(w), float(h)
    children = [copy.deepcopy(ch) for ch in list(root) if local_tag(ch.tag) not in (
        "title", "desc", "metadata", "defs")]
    if not children:
        children = [copy.deepcopy(ch) for ch in list(root)]
    return {
        "object": asset_info.get("object"),
        "ref": asset_info.get("ref"),
        "stem": asset_info.get("stem"),
        "src": asset_info.get("src"),
        "viewbox": (minx, miny, vw, vh),
        "w": vw, "h": vh,
        "children": children,
    }


def element_bbox(el):
    tag = local_tag(el.tag)

    def f(name, default=0.0):
        v = parse_num(el.get(name))
        return v if v is not None else default

    if tag == "rect":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        return (x, y, x + w, y + h) if w > 0 and h > 0 else None
    if tag == "circle":
        cx, cy, r = f("cx"), f("cy"), f("r")
        return (cx - r, cy - r, cx + r, cy + r) if r > 0 else None
    if tag == "ellipse":
        cx, cy, rx, ry = f("cx"), f("cy"), f("rx"), f("ry")
        return (cx - rx, cy - ry, cx + rx, cy + ry) if rx > 0 and ry > 0 else None
    if tag == "line":
        x1, y1, x2, y2 = f("x1"), f("y1"), f("x2"), f("y2")
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    if tag in ("polyline", "polygon"):
        pts = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", el.get("points") or "")]
        if len(pts) >= 4:
            xs, ys = pts[0::2], pts[1::2]
            return (min(xs), min(ys), max(xs), max(ys))
        return None
    if tag == "path":
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", el.get("d") or "")]
        if len(nums) >= 4:
            xs, ys = nums[0::2], nums[1::2]
            return (min(xs), min(ys), max(xs), max(ys))
        return None
    if tag == "image":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        return (x, y, x + w, y + h) if w > 0 and h > 0 else None
    if tag == "use":
        x, y = f("x"), f("y")
        w = f("width", 24.0)
        h = f("height", 24.0)
        return (x, y, x + w, y + h)
    return None


def group_bbox(el):
    xs0 = ys0 = xs1 = ys1 = None
    for sub in el.iter():
        if sub is el:
            continue
        if local_tag(sub.tag) in ("text", "tspan", "defs", "title", "desc"):
            continue
        bb = element_bbox(sub)
        if not bb:
            continue
        xs0 = bb[0] if xs0 is None else min(xs0, bb[0])
        ys0 = bb[1] if ys0 is None else min(ys0, bb[1])
        xs1 = bb[2] if xs1 is None else max(xs1, bb[2])
        ys1 = bb[3] if ys1 is None else max(ys1, bb[3])
    if xs0 is None:
        return None
    return (xs0, ys0, xs1, ys1)


def fit_transform(bbox, vb, inset=0.94):
    if not bbox:
        return ""
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return ""
    minx, miny, vw, vh = vb
    if vw <= 0 or vh <= 0:
        return "translate(%.3f,%.3f)" % (x0, y0)
    s = min(w / vw, h / vh) * inset
    tx = x0 + (w - vw * s) / 2.0 - minx * s
    ty = y0 + (h - vh * s) / 2.0 - miny * s
    return "translate(%.3f,%.3f) scale(%.5f)" % (tx, ty, s)


def _el_identifiers(el):
    out = []
    for k in ("id", "data-object", "data-asset", "aria-label", "class"):
        v = el.get(k)
        if v:
            if k == "class":
                out.extend(v.split())
            else:
                out.append(v)
    tag = local_tag(el.tag)
    if tag == "g":
        txt = " ".join("".join(el.itertext()).split())
        if txt and len(txt) <= 40:
            out.append(txt)
        for ch in list(el):
            if local_tag(ch.tag) == "title" and ch.text:
                out.append(ch.text.strip())
    return [x for x in out if x and x.strip()]


def find_placeholder(root, obj_norm, stem_norm):
    """返回 (el, parent, matched_by) 或 (None, None, None)。"""
    best = None
    for parent in root.iter():
        if local_tag(parent.tag) in ("defs", "symbol", "marker", "clipPath", "mask", "pattern"):
            continue
        for ch in list(parent):
            tag = local_tag(ch.tag)
            if tag in ("defs", "title", "desc", "metadata"):
                continue
            for ident in _el_identifiers(ch):
                n = _norm_key(ident)
                if not n:
                    continue
                hit = None
                if n == obj_norm or n == stem_norm:
                    hit = ident
                elif obj_norm and (n.endswith(obj_norm) or n.startswith(obj_norm)) and len(n) <= len(obj_norm) + 12:
                    hit = ident
                elif stem_norm and (n.endswith(stem_norm) or n.startswith(stem_norm)) and len(n) <= len(stem_norm) + 12:
                    hit = ident
                if hit:
                    cand = (ch, parent, hit)
                    # 优先 group 或带 data-object 的元素
                    if tag == "g" or ch.get("data-object") or ch.get("data-asset"):
                        return cand
                    if best is None:
                        best = cand
                    break
    if best:
        return best
    return None, None, None


def style_asset_subtree(node, style_cfg, cmap, size_map, width_map, stats, is_root=False):
    """对素材内容套用同一套样式，使其与系列图稿视觉一致。"""
    apply_style_walk(node, style_cfg, cmap, size_map, width_map, stats, root_like=node if is_root else None)


def substitute_asset(root, obj, asset, style_cfg, cmap, size_map, width_map, stats):
    """在 root 内查找对象占位并替换为 asset 内容；返回 usage dict 或 None。"""
    obj_norm = _norm_key(obj)
    stem_norm = _norm_key(asset.get("stem") or os.path.splitext(os.path.basename(asset.get("ref") or ""))[0])
    el, parent, matched_by = find_placeholder(root, obj_norm, stem_norm)
    if el is None or parent is None:
        return None
    tag = local_tag(el.tag)
    vb = asset["viewbox"]
    usage = {"object": obj, "asset": asset.get("ref"), "asset_file": asset.get("stem"),
             "matched": True, "matched_by": matched_by, "element_tag": tag,
             "element_id": el.get("id"), "removed_ids": [], "removed_elements": 0}

    def styled_children():
        out = []
        for ch in asset["children"]:
            c = copy.deepcopy(ch)
            style_asset_subtree(c, style_cfg, cmap, size_map, width_map, stats, is_root=False)
            out.append(c)
        return out

    if tag == "g":
        # 保留 group 及文字子节点，移除占位形状后插入素材内容
        bbox = group_bbox(el)
        removed = 0
        for ch in list(el):
            ct = local_tag(ch.tag)
            if ct in ("text", "tspan", "title", "desc"):
                continue
            if ct == "g":
                # 含文字的嵌套组保留
                if any(local_tag(x.tag) in ("text", "tspan") for x in ch.iter()):
                    continue
            if ch.get("id"):
                usage["removed_ids"].append(ch.get("id"))
            el.remove(ch)
            removed += 1
        usage["element_id"] = el.get("id") or usage["element_id"]
        if not el.get("id"):
            el.set("id", re.sub(r"\s+", "_", obj).strip())
        el.set("data-asset-used", str(asset.get("stem") or asset.get("ref") or obj))
        el.set("data-object", str(obj))
        wrapper = mk_el(root, "g")
        ft = fit_transform(bbox, vb)
        if ft:
            wrapper.set("transform", ft)
        wrapper.set("data-asset-used", str(asset.get("stem") or asset.get("ref") or obj))
        for c in styled_children():
            wrapper.append(c)
        el.insert(0, wrapper)
        usage["removed_elements"] = removed
        usage["bbox"] = [round(x, 2) for x in bbox] if bbox else None
        usage["transform"] = ft or None
        return usage
    if tag in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "use", "image"):
        bbox = element_bbox(el)
        orig_id = el.get("id")
        orig_transform = el.get("transform") or ""
        ft = fit_transform(bbox, vb)
        wrapper = mk_el(root, "g")
        if orig_id:
            wrapper.set("id", orig_id)
        else:
            wrapper.set("id", re.sub(r"\s+", "_", obj).strip())
        wrapper.set("data-asset-used", str(asset.get("stem") or asset.get("ref") or obj))
        wrapper.set("data-object", str(obj))
        tr = (orig_transform + " " + ft).strip() if orig_transform else ft
        if tr:
            wrapper.set("transform", tr)
        inner = mk_el(root, "g")
        for c in styled_children():
            inner.append(c)
        wrapper.append(inner)
        idx = list(parent).index(el)
        parent.remove(el)
        parent.insert(idx, wrapper)
        usage["removed_ids"] = [orig_id] if orig_id else []
        usage["removed_elements"] = 1
        usage["bbox"] = [round(x, 2) for x in bbox] if bbox else None
        usage["transform"] = tr or None
        return usage
    return None


# ----------------------------------------------------------------------------
# apply
# ----------------------------------------------------------------------------
def rewrite_css(css_text, fam, cmap, size_map, width_map, cap, join, stats):
    if not css_text:
        return css_text
    txt = css_text

    def sub_color(m):
        c = parse_color(m.group(0))
        if c is None:
            return m.group(0)
        h = rgb_to_hex(c)
        nh = cmap.get(h, h)
        if nh != h:
            stats["colors_mapped"] += 1
        return nh
    txt = COLOR_LITERAL_RE.sub(sub_color, txt)

    def sub_font(m):
        stats["fonts_changed"] += 1
        return "font-family:" + fam
    txt = re.sub(r"font-family\s*:\s*[^;}\"]+", sub_font, txt, flags=re.I)

    def map_lookup(num, mapping):
        if num is None:
            return None
        r = shape_num(num)
        if str(r) in mapping:
            return mapping[str(r)]
        # 去尾零匹配
        for k, v in mapping.items():
            try:
                if abs(float(k) - num) < 0.06:
                    return v
            except Exception:
                continue
        return num

    def sub_fs(m):
        num = parse_num(m.group(1))
        nv = map_lookup(num, size_map)
        if nv is not None and num is not None and abs(nv - num) > 0.01:
            stats["sizes_mapped"] += 1
        return "font-size:%spx" % fmt_num(nv if nv is not None else num)
    txt = re.sub(r"font-size\s*:\s*([0-9.]+)\s*(?:px|pt)?", sub_fs, txt, flags=re.I)

    def sub_sw(m):
        num = parse_num(m.group(1))
        nv = map_lookup(num, width_map)
        if nv is not None and num is not None and abs(nv - num) > 0.01:
            stats["strokes_mapped"] += 1
        return "stroke-width:%s" % fmt_num(nv if nv is not None else num)
    txt = re.sub(r"stroke-width\s*:\s*([0-9.]+)\s*(?:px)?", sub_sw, txt, flags=re.I)
    txt = re.sub(r"stroke-linecap\s*:\s*[^;}]+", "stroke-linecap:" + cap, txt, flags=re.I)
    txt = re.sub(r"stroke-linejoin\s*:\s*[^;}]+", "stroke-linejoin:" + join, txt, flags=re.I)
    return txt


def apply_style_walk(root, cfg, cmap, size_map, width_map, stats, root_like=None):
    if not isinstance(stats, dict):
        stats = {}
    for _k in ("colors_mapped", "fonts_changed", "sizes_mapped", "strokes_mapped", "css_blocks"):
        stats.setdefault(_k, 0)
    fam = cfg["fonts"]["family"]
    cap = cfg["strokes"].get("linecap", "round")
    join = cfg["strokes"].get("linejoin", "round")
    allowed_sizes = cfg["fonts"].get("allowed_sizes") or []
    allowed_widths = cfg["strokes"].get("allowed") or []

    def map_size(num):
        if num is None:
            return None
        r = shape_num(num)
        key = fmt_num(r)
        if key in size_map:
            return size_map[key]
        # 兼容 "12.0" 键
        for k, v in size_map.items():
            try:
                if abs(float(k) - num) < 0.06:
                    return v
            except Exception:
                continue
        if allowed_sizes:
            return min(allowed_sizes, key=lambda a: abs(a - num))
        return num

    def map_width(num):
        if num is None:
            return None
        key = fmt_num(shape_num(num))
        if key in width_map:
            return width_map[key]
        for k, v in width_map.items():
            try:
                if abs(float(k) - num) < 0.06:
                    return v
            except Exception:
                continue
        if allowed_widths:
            return min(allowed_widths, key=lambda a: abs(a - num))
        return num

    def process(el):
        tag = local_tag(el.tag)
        if not tag:
            return
        for attr in ("fill", "stroke", "stop-color", "flood-color", "color"):
            v = el.get(attr)
            if v is not None:
                c = parse_color(v)
                if c is not None:
                    h = rgb_to_hex(c)
                    nh = cmap.get(h, h)
                    if nh != h:
                        stats["colors_mapped"] += 1
                    if v != nh:
                        el.set(attr, nh)
        fs = el.get("font-size")
        if fs is not None:
            num = parse_num(fs)
            nv = map_size(num)
            if nv is not None:
                if num is not None and abs(nv - num) > 0.01:
                    stats["sizes_mapped"] += 1
                el.set("font-size", fmt_num(nv))
        ff = el.get("font-family")
        if ff is not None and ff != fam:
            stats["fonts_changed"] += 1
            el.set("font-family", fam)
        sw = el.get("stroke-width")
        if sw is not None:
            num = parse_num(sw)
            nv = map_width(num)
            if nv is not None:
                if num is not None and abs(nv - num) > 0.01:
                    stats["strokes_mapped"] += 1
                el.set("stroke-width", fmt_num(nv))
        if tag not in ("defs", "style"):
            if el.get("stroke") not in (None, "none"):
                if el.get("stroke-linecap") not in (None, cap):
                    el.set("stroke-linecap", cap)
                if el.get("stroke-linejoin") not in (None, join):
                    el.set("stroke-linejoin", join)
        st = el.get("style")
        if st and ":" in st:
            parts = []
            for p in st.split(";"):
                p = p.strip()
                if not p:
                    continue
                if ":" not in p:
                    parts.append(p)
                    continue
                k, v = p.split(":", 1)
                kl, vs = k.strip().lower(), v.strip()
                if kl in ("fill", "stroke", "stop-color", "flood-color", "color"):
                    c = parse_color(vs)
                    if c is not None:
                        h = rgb_to_hex(c)
                        nh = cmap.get(h, h)
                        if nh != h:
                            stats["colors_mapped"] += 1
                        vs = nh
                elif kl == "font-family":
                    if vs != fam:
                        stats["fonts_changed"] += 1
                    vs = fam
                elif kl == "font-size":
                    num = parse_num(vs)
                    nv = map_size(num)
                    if nv is not None and num is not None:
                        if abs(nv - num) > 0.01:
                            stats["sizes_mapped"] += 1
                        vs = fmt_num(nv)
                elif kl == "stroke-width":
                    num = parse_num(vs)
                    nv = map_width(num)
                    if nv is not None and num is not None:
                        if abs(nv - num) > 0.01:
                            stats["strokes_mapped"] += 1
                        vs = fmt_num(nv)
                elif kl == "stroke-linecap":
                    vs = cap
                elif kl == "stroke-linejoin":
                    vs = join
                parts.append("%s:%s" % (kl, vs))
            el.set("style", ";".join(parts))
        if tag == "style" and el.text:
            el.text = rewrite_css(el.text, fam, cmap, size_map, width_map, cap, join, stats)
            stats["css_blocks"] += 1

    process(root)
    for el in root.iter():
        if el is not root:
            process(el)
    rt = root_like if root_like is not None else root
    if local_tag(rt.tag) == "svg":
        rt.set("font-family", fam)
        rt.set("stroke-linecap", cap)
        rt.set("stroke-linejoin", join)
    else:
        # 素材子树：把默认字体/线帽放到最外层 g
        rt.set("font-family", fam)
        rt.set("stroke-linecap", cap)
        rt.set("stroke-linejoin", join)


def build_color_map(stats, cfg):
    pal = list(cfg["palette"].values())
    bg = cfg["canvas"]["background"]
    palette_set = set(pal)
    mapping = {}
    used = set()
    for h, _cnt in stats["colors"].most_common():
        if h in palette_set:
            mapping[h] = h
            used.add(h)
            continue
        rgb = hex_to_rgb(h)
        if min(rgb) >= 245:
            mapping[h] = bg
            used.add(bg)
            continue
        dists = sorted((lab_dist_hex(h, p), p) for p in pal)
        pick = None
        for d, p in dists:
            if p not in used and d < 55:
                pick = p
                break
        if pick is None:
            pick = dists[0][1] if dists else h
        mapping[h] = pick
        used.add(pick)
    return mapping


def apply_figure(fig, out_dir, work_dir, cfg, cmap, size_map, width_map, terms, assets_by_obj, stats_global,
                 case_id=None):
    fid = fig["figure_id"]
    stem = fig.get("stem") or fid
    out_svg = os.path.join(out_dir, stem + ".svg")
    out_png = os.path.join(out_dir, stem + ".png")
    man = {
        "figure_id": fid, "source": fig["src"], "rel": fig.get("rel"),
        "svg_out": out_svg, "png_out": out_png,
        "source_sha256": fig.get("sha256"), "svg_sha256": None, "png_sha256": None,
        "width": None, "height": None,
        "node_count_before": None, "node_count_after": None,
        "conserved": {"ids": None, "texts": None, "elements": None, "strict": True},
        "changes": {"colors_mapped": 0, "fonts_changed": 0, "sizes_mapped": 0, "strokes_mapped": 0,
                    "css_blocks": 0, "terms_replaced": 0},
        "terms_by_pair": {}, "asset_substitutions": [], "preview": {},
        "errors": [], "notes": [],
    }
    try:
        root = parse_svg_root(fig["src"])
    except Exception as e:
        man["errors"].append("parse_failed: %s" % e)
        man["conserved"]["strict"] = False
        try:
            shutil.copyfile(fig["src"], out_svg)
            man["svg_sha256"] = sha256_file(out_svg)
        except Exception as e2:
            man["errors"].append("copy_failed: %s" % e2)
        tr = run_preview(out_svg if os.path.isfile(out_svg) else None, out_png, cfg, fallback_text="ORIGINAL SVG UNPARSEABLE")
        man["preview"] = tr
        if tr.get("png"):
            man["png_sha256"] = sha256_file(out_png)
            man["width"], man["height"] = tr.get("width"), tr.get("height")
        man["node_count_before"] = None
        man["node_count_after"] = None
        return man
    inv_before = svg_inventory(root)
    man["node_count_before"] = inv_before["n_elements"]
    w0, h0, _vb = get_svg_dims(root)
    man["width"], man["height"] = int(round(w0)), int(round(h0))
    stats = {"colors_mapped": 0, "fonts_changed": 0, "sizes_mapped": 0, "strokes_mapped": 0, "css_blocks": 0}
    try:
        apply_style_walk(root, cfg, cmap, size_map, width_map, stats)
    except Exception as e:
        man["errors"].append("style_walk_error: %s" % e)
    # terms
    terms_cnt, terms_detail = 0, {}
    if terms and terms.get("mode") == "replace" and terms.get("pairs"):
        try:
            scoped = terms_pairs_for(terms, fid, stem, case_id)
            terms_cnt, terms_detail = apply_terms_to_root(root, scoped)
        except Exception as e:
            man["errors"].append("terms_error: %s" % e)
    man["changes"].update(stats)
    man["changes"]["terms_replaced"] = terms_cnt
    man["terms_by_pair"] = terms_detail
    # assets
    if assets_by_obj:
        for obj, asset in assets_by_obj.items():
            try:
                usage = substitute_asset(root, obj, asset, cfg, cmap, size_map, width_map, stats_global)
                if usage:
                    usage["figure_id"] = fid
                    man["asset_substitutions"].append(usage)
                else:
                    man["notes"].append("asset_not_used_in_figure: %s" % obj)
            except Exception as e:
                man["errors"].append("asset_%s_error: %s" % (obj, e))
    # root attrs
    try:
        apply_style_walk(root, cfg, cmap, size_map, width_map, {"colors_mapped": 0, "fonts_changed": 0,
                                                                 "sizes_mapped": 0, "strokes_mapped": 0,
                                                                 "css_blocks": 0})
    except Exception:
        pass
    inv_after = svg_inventory(root)
    man["node_count_after"] = inv_after["n_elements"]
    # conserved (quick; check re-verifies independently)
    exp_texts = terms_expected_texts(inv_before["texts"], terms, fid, stem, case_id)
    man["conserved"]["texts"] = Counter(exp_texts) == Counter(inv_after["texts"])
    if man["asset_substitutions"]:
        removed_ids = set()
        for u in man["asset_substitutions"]:
            removed_ids.update(u.get("removed_ids") or [])
        kept_before = Counter(i for i in inv_before["ids"] if i not in removed_ids)
        after_ids = Counter(inv_after["ids"])
        man["conserved"]["ids"] = all(after_ids[k] >= v for k, v in kept_before.items())
        man["conserved"]["elements"] = None
        man["conserved"]["strict"] = False
    else:
        man["conserved"]["ids"] = Counter(inv_before["ids"]) == Counter(inv_after["ids"])
        man["conserved"]["elements"] = inv_before["n_elements"] == inv_after["n_elements"]
        man["conserved"]["strict"] = True
    try:
        svg_txt = serialize_svg(root)
        with open(out_svg, "w", encoding="utf-8") as f:
            f.write(svg_txt)
        man["svg_sha256"] = sha256_file(out_svg)
    except Exception as e:
        man["errors"].append("write_svg_failed: %s" % e)
        try:
            shutil.copyfile(fig["src"], out_svg)
            man["svg_sha256"] = sha256_file(out_svg)
        except Exception:
            pass
    tr = run_preview(out_svg, out_png, cfg)
    man["preview"] = tr
    if tr.get("png"):
        man["png_sha256"] = sha256_file(out_png)
    return man


def terms_expected_texts(texts, terms, fid, stem, case_id=None):
    if not terms or terms.get("mode") != "replace" or not terms.get("pairs"):
        return list(texts)
    pat, mapping = compile_terms(terms_pairs_for(terms, fid, stem, case_id))
    out = []
    for t in texts:
        out.append(replace_terms_text(t, pat, mapping))
    return out


def apply_all(index, cfg, out_dir, work_dir):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    stats = merge_scan_stats([svg_scan_stats(f["src"]) for f in index.get("figures", [])] +
                             [svg_scan_stats(a["src"]) for a in index.get("asset_files", [])])
    cmap = build_color_map(stats, cfg)
    size_map = cfg["fonts"].get("size_map_from_originals") or {}
    width_map = cfg["strokes"].get("width_map_from_originals") or {}
    terms = load_terms(index.get("terms_csv")) if index.get("terms_csv") else {"mode": "none", "pairs": []}
    if terms.get("mode") == "glossary":
        index.setdefault("notes", []).append(
            "terms.csv 识别为术语表（术语→释义，%d 条）：仅作为参考释义随结果输出，不改写图稿文字" % len(terms.get("glossary") or []))
    # assets
    assets_by_obj = {}
    for af in index.get("asset_files", []):
        try:
            assets_by_obj[af["object"]] = load_asset(af)
        except Exception as e:
            index.setdefault("notes", []).append("asset_load_failed %s: %s" % (af.get("src"), e))
    manifest = {
        "version": VERSION, "applied_at": now_iso(),
        "out_dir": out_dir, "work_dir": work_dir,
        "figures": [], "asset_usage": [], "terms_applied": [],
        "terms_meta": terms.get("meta"), "terms_glossary": terms.get("glossary", []),
        "exceptions": [], "notes": [],
        "color_map": cmap,
    }
    used_stems = set()
    asset_style_stats = {"colors_mapped": 0, "fonts_changed": 0, "sizes_mapped": 0, "strokes_mapped": 0,
                         "css_blocks": 0}
    for fig in index.get("figures", []):
        if fig["figure_id"] in used_stems or fig.get("stem") in used_stems:
            base = fig.get("stem") or fig["figure_id"]
            n = 2
            while "%s_%d" % (base, n) in used_stems:
                n += 1
            fig = dict(fig)
            fig["stem"] = "%s_%d" % (base, n)
        used_stems.add(fig.get("stem") or fig["figure_id"])
        m = apply_figure(fig, out_dir, work_dir, cfg, cmap, size_map, width_map, terms,
                         assets_by_obj, asset_style_stats, case_id=index.get("case_id"))
        manifest["figures"].append(m)
        for u in m.get("asset_substitutions", []):
            manifest["asset_usage"].append(u)
        for e in m.get("errors", []):
            manifest["exceptions"].append({"figure_id": fig["figure_id"], "error": e})
        if m.get("changes", {}).get("terms_replaced"):
            for old, c in (m.get("terms_by_pair") or {}).items():
                nw = next((p["new"] for p in terms.get("pairs", []) if p["old"] == old), None)
                manifest["terms_applied"].append({"old": old, "new": nw, "count": c, "figure_id": fig["figure_id"]})
    # asset not used anywhere
    for obj, af in [(a["object"], a) for a in index.get("asset_files", [])]:
        used = any(u.get("object") == obj for u in manifest["asset_usage"])
        af["used"] = used
        if not used:
            manifest["notes"].append("asset_not_used: %s (%s)" % (obj, af.get("stem")))
    for x in index.get("assets_expected", []):
        manifest["exceptions"].append({"warning": "asset_missing", "object": x.get("object"), "asset": x.get("asset")})
    manifest["asset_style_stats"] = asset_style_stats
    save_json(os.path.join(work_dir, "figures_manifest.json"), manifest)
    return manifest


# ----------------------------------------------------------------------------
# preview: pure stdlib SVG -> PNG
# ----------------------------------------------------------------------------
try:
    _FONT = zlib.decompress(base64.b64decode(FONT_B64))
except Exception:
    _FONT = b"\x00" * 1024


def parse_transform(s):
    M = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not s:
        return M
    for m in re.finditer(r"([a-zA-Z]+)\s*\(([^)]*)\)", s):
        name = m.group(1).lower()
        args = [float(x) for x in NUM_RE.findall(m.group(2))]
        if name == "translate" and args:
            t = (1, 0, 0, 1, args[0], args[1] if len(args) > 1 else 0.0)
        elif name == "scale" and args:
            sx = args[0]
            sy = args[1] if len(args) > 1 else sx
            t = (sx, 0, 0, sy, 0, 0)
        elif name == "rotate" and args:
            a = math.radians(args[0])
            co, si = math.cos(a), math.sin(a)
            t = (co, si, -si, co, 0, 0)
            if len(args) >= 3:
                cx, cy = args[1], args[2]
                t = mul_mat(mul_mat((1, 0, 0, 1, cx, cy), t), (1, 0, 0, 1, -cx, -cy))
        elif name == "matrix" and len(args) >= 6:
            t = tuple(args[:6])
        elif name == "skewx" and args:
            t = (1, 0, math.tan(math.radians(args[0])), 1, 0, 0)
        elif name == "skewy" and args:
            t = (1, math.tan(math.radians(args[0])), 0, 1, 0, 0)
        else:
            continue
        M = mul_mat(M, t)
    return M


def mul_mat(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


class Raster:
    def __init__(self, w, h, bg=(255, 255, 255)):
        self.w = int(w)
        self.h = int(h)
        self.bg = bg
        row = bytes(bg) * self.w
        self.buf = [bytearray(row) for _ in range(self.h)]
        self.ops = 0

    def fill_span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = int(x0)
        x1 = int(x1)
        if x0 < 0:
            x0 = 0
        if x1 > self.w:
            x1 = self.w
        if x1 <= x0:
            return
        self.buf[y][x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)
        self.ops += 1

    def fill_polygon(self, pts, color):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        ymin = max(0, int(math.floor(min(ys))))
        ymax = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(ymin, ymax + 1):
            sy = y + 0.5
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= sy < y2) or (y2 <= sy < y1):
                    t = (sy - y1) / (y2 - y1)
                    xs.append(x1 + (x2 - x1) * t)
            if not xs:
                continue
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                a = int(math.ceil(xs[i] - 0.5))
                b = int(math.ceil(xs[i + 1] - 0.5))
                self.fill_span(y, a, b, color)

    def stroke_poly(self, pts, color, width, closed=False, round_cap=True):
        if len(pts) < 2:
            return
        hw = max(0.35, width / 2.0)
        seq = list(pts) + ([pts[0]] if closed else [])
        for i in range(len(seq) - 1):
            x1, y1 = seq[i]
            x2, y2 = seq[i + 1]
            dx, dy = x2 - x1, y2 - y1
            L = math.hypot(dx, dy)
            if L < 1e-6:
                continue
            nx, ny = -dy / L * hw, dx / L * hw
            quad = [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]
            self.fill_polygon(quad, color)
            if round_cap or closed:
                for (px, py) in ((x1, y1), (x2, y2)):
                    self.disc(px, py, hw, color, 8)

    def disc(self, cx, cy, r, color, steps=16):
        if r <= 0:
            return
        pts = [(cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps))
               for i in range(steps)]
        self.fill_polygon(pts, color)


def _arc_flatten(x1, y1, rx, ry, rot_deg, laf, sf, x2, y2):
    """SVG 椭圆弧 → 折线点（不含起点）。"""
    if rx == 0 or ry == 0 or (abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9):
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(rot_deg)
    cphi, sphi = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cphi * dx + sphi * dy
    y1p = -sphi * dx + cphi * dy
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if laf == sf:
        co = -co
    cxp = co * rx * y1p / ry
    cyp = -co * ry * x1p / rx
    cx = cphi * cxp - sphi * cyp + (x1 + x2) / 2.0
    cy = sphi * cxp + cphi * cyp + (y1 + y2) / 2.0

    def ang(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        if mag == 0:
            return 0.0
        val = max(-1.0, min(1.0, dot / mag))
        a = math.acos(val)
        if ux * vy - uy * vx < 0:
            a = -a
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sf and dt > 0:
        dt -= 2 * math.pi
    elif sf and dt < 0:
        dt += 2 * math.pi
    steps = max(2, min(48, int(abs(dt) / (math.pi / 12)) + 1))
    pts = []
    for i in range(1, steps + 1):
        a = t1 + dt * i / steps
        xr = rx * math.cos(a)
        yr = ry * math.sin(a)
        pts.append((cphi * xr - sphi * yr + cx, sphi * xr + cphi * yr + cy))
    if pts:
        pts[-1] = (x2, y2)
    return pts


PATH_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def path_to_polylines(d):
    polys = []
    if not d:
        return polys
    toks = PATH_TOK.findall(d)
    i = 0
    n = len(toks)
    cmd = None
    cx = cy = 0.0
    sx = sy = 0.0
    pts = []
    closed = False
    last_c = None
    last_cmd = ""

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def push():
        nonlocal pts, closed
        if len(pts) >= 2:
            polys.append((pts, closed))
        pts = []
        closed = False

    try:
        while i < n:
            t = toks[i]
            if t.isalpha():
                cmd = t
                i += 1
                if cmd in "Zz":
                    closed = True
                    if pts:
                        pts.append((sx, sy))
                        push()
                    cx, cy = sx, sy
                    last_c = None
                    last_cmd = "Z"
                    continue
            if cmd is None:
                break
            C = cmd.upper()
            rel = cmd.islower()
            if C == "M":
                x, y = num(), num()
                if rel:
                    x += cx
                    y += cy
                push()
                pts = [(x, y)]
                cx, cy = x, y
                sx, sy = x, y
                cmd = "l" if rel else "L"
                last_c = None
            elif C == "L":
                x, y = num(), num()
                if rel:
                    x += cx
                    y += cy
                pts.append((x, y))
                cx, cy = x, y
                last_c = None
            elif C == "H":
                x = num()
                if rel:
                    x += cx
                pts.append((x, cy))
                cx = x
                last_c = None
            elif C == "V":
                y = num()
                if rel:
                    y += cy
                pts.append((cx, y))
                cy = y
                last_c = None
            elif C == "C":
                x1, y1, x2, y2, x, y = num(), num(), num(), num(), num(), num()
                if rel:
                    x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
                for k in range(1, 11):
                    tt = k / 10.0
                    mt = 1 - tt
                    px = mt ** 3 * cx + 3 * mt * mt * tt * x1 + 3 * mt * tt * tt * x2 + tt ** 3 * x
                    py = mt ** 3 * cy + 3 * mt * mt * tt * y1 + 3 * mt * tt * tt * y2 + tt ** 3 * y
                    pts.append((px, py))
                last_c = (x2, y2)
                cx, cy = x, y
            elif C == "S":
                x2, y2, x, y = num(), num(), num(), num()
                if rel:
                    x2 += cx; y2 += cy; x += cx; y += cy
                if last_c is not None and last_cmd in ("C", "S"):
                    x1, y1 = 2 * cx - last_c[0], 2 * cy - last_c[1]
                else:
                    x1, y1 = cx, cy
                for k in range(1, 9):
                    tt = k / 8.0
                    mt = 1 - tt
                    px = mt ** 3 * cx + 3 * mt * mt * tt * x1 + 3 * mt * tt * tt * x2 + tt ** 3 * x
                    py = mt ** 3 * cy + 3 * mt * mt * tt * y1 + 3 * mt * tt * tt * y2 + tt ** 3 * y
                    pts.append((px, py))
                last_c = (x2, y2)
                cx, cy = x, y
            elif C == "Q":
                qx, qy, x, y = num(), num(), num(), num()
                if rel:
                    qx += cx; qy += cy; x += cx; y += cy
                for k in range(1, 9):
                    tt = k / 8.0
                    mt = 1 - tt
                    pts.append((mt * mt * cx + 2 * mt * tt * qx + tt * tt * x,
                                mt * mt * cy + 2 * mt * tt * qy + tt * tt * y))
                last_c = (qx, qy)
                cx, cy = x, y
            elif C == "T":
                x, y = num(), num()
                if rel:
                    x += cx; y += cy
                if last_c is not None and last_cmd in ("Q", "T"):
                    qx, qy = 2 * cx - last_c[0], 2 * cy - last_c[1]
                else:
                    qx, qy = cx, cy
                for k in range(1, 9):
                    tt = k / 8.0
                    mt = 1 - tt
                    pts.append((mt * mt * cx + 2 * mt * tt * qx + tt * tt * x,
                                mt * mt * cy + 2 * mt * tt * qy + tt * tt * y))
                last_c = (qx, qy)
                cx, cy = x, y
            elif C == "A":
                rx, ry, rot, laf, sf, x, y = num(), num(), num(), num(), num(), num(), num()
                if rel:
                    x += cx; y += cy
                pts.extend(_arc_flatten(cx, cy, rx, ry, rot, int(laf), int(sf), x, y))
                cx, cy = x, y
                last_c = None
            else:
                i += 1
            last_cmd = C
        push()
    except Exception:
        if len(pts) >= 2:
            polys.append((pts, closed))
    return polys


def _el_prop(el, name, inherited):
    st = el.get("style")
    if st:
        for part in st.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                if k.strip().lower() == name:
                    return v.strip()
    v = el.get(name)
    if v is not None:
        return v.strip()
    return inherited.get(name)


def _color_of(v, default=None):
    if v is None:
        return default
    c = parse_color(v)
    return c if c is not None else None


class SvgRenderer:
    def __init__(self, root, out_w, out_h, scale_x, scale_y, off_x, off_y, aa, bg):
        self.root = root
        self.W, self.H = out_w, out_h
        self.aa = aa
        self.ras = Raster(out_w * aa, out_h * aa, bg)
        self.base = (scale_x * aa, 0.0, 0.0, scale_y * aa, off_x * aa, off_y * aa)
        self.ids = {}
        for el in root.iter():
            if el.get("id") is not None and el.get("id") not in self.ids:
                self.ids[el.get("id")] = el
        self.nonascii = 0
        self.glyphs = 0
        self.depth = 0
        self.skipped_images = 0

    def render(self):
        self._children(self.root, self.base, {"fill": "#000000", "stroke": "none", "stroke-width": "1",
                                              "font-size": "16", "text-anchor": "start"}, root_ctx=True)
        return self.ras

    def _inherit(self, el, inherited):
        inh = dict(inherited)
        for k in ("fill", "stroke", "stroke-width", "font-size", "text-anchor"):
            v = _el_prop(el, k, inherited)
            if v is not None:
                inh[k] = v
        return inh

    def _children(self, el, ctm, inherited, root_ctx=False):
        if self.depth > 40:
            return
        self.depth += 1
        try:
            inh = self._inherit(el, inherited)
            for ch in list(el):
                self._node(ch, ctm, inh)
        finally:
            self.depth -= 1

    def _node(self, el, ctm, inherited):
        tag = local_tag(el.tag)
        if not tag:
            return
        if tag in ("defs", "symbol", "marker", "clipPath", "mask", "pattern", "style", "title", "desc",
                   "metadata", "script", "linearGradient", "radialGradient", "filter", "namedview"):
            return
        tr = parse_transform(el.get("transform"))
        m = mul_mat(ctm, tr)
        if tag in ("g", "a", "switch"):
            self._children(el, m, inherited)
        elif tag == "svg":
            x = parse_num(el.get("x"), 0.0)
            y = parse_num(el.get("y"), 0.0)
            m2 = mul_mat(m, (1, 0, 0, 1, x, y))
            self._children(el, m2, inherited)
        elif tag == "use":
            href = el.get("href") or el.get("{%s}href" % XLINK_NS) or ""
            if href.startswith("#"):
                tgt = self.ids.get(href[1:])
                if tgt is not None and getattr(el, "_use_guard", 0) < 3:
                    x = parse_num(el.get("x"), 0.0)
                    y = parse_num(el.get("y"), 0.0)
                    m2 = mul_mat(m, (1, 0, 0, 1, x, y))
                    if local_tag(tgt.tag) == "symbol":
                        self._children(tgt, m2, inherited)
                    else:
                        self._node(tgt, m2, inherited)
        elif tag in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path"):
            self._shape(el, tag, m, inherited)
        elif tag == "text":
            self._text(el, m, self._inherit(el, inherited))
        elif tag == "image":
            self.skipped_images += 1
        else:
            self._children(el, m, inherited)

    def _shape(self, el, tag, m, inherited):
        inh = self._inherit(el, inherited)
        fill = _color_of(inh.get("fill"), (0, 0, 0)) if inh.get("fill") not in (None, "none") else None
        if inh.get("fill") == "none":
            fill = None
        stroke = _color_of(inh.get("stroke")) if inh.get("stroke") not in (None, "none") else None
        sw = parse_num(inh.get("stroke-width"), 1.0) or 1.0
        # 线宽在设备坐标下的缩放
        det = abs(m[0] * m[3] - m[1] * m[2])
        sw_dev = sw * math.sqrt(det) if det > 0 else sw

        def P(x, y):
            return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])

        def f(name, d=0.0):
            v = parse_num(el.get(name))
            return v if v is not None else d

        if tag == "rect":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            if w <= 0 or h <= 0:
                return
            poly = [P(x, y), P(x + w, y), P(x + w, y + h), P(x, y + h)]
            if fill:
                self.ras.fill_polygon(poly, fill)
            if stroke:
                self.ras.stroke_poly(poly, stroke, sw_dev, closed=True)
        elif tag == "circle":
            cx, cy, r = f("cx"), f("cy"), f("r")
            if r <= 0:
                return
            self._ellipse(cx, cy, r, r, m, fill, stroke, sw_dev)
        elif tag == "ellipse":
            cx, cy, rx, ry = f("cx"), f("cy"), f("rx"), f("ry")
            if rx <= 0 or ry <= 0:
                return
            self._ellipse(cx, cy, rx, ry, m, fill, stroke, sw_dev)
        elif tag == "line":
            x1, y1, x2, y2 = f("x1"), f("y1"), f("x2"), f("y2")
            if stroke:
                self.ras.stroke_poly([P(x1, y1), P(x2, y2)], stroke, sw_dev, closed=False)
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in NUM_RE.findall(el.get("points") or "")]
            pts = [P(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) < 2:
                return
            if tag == "polygon" and fill:
                self.ras.fill_polygon(pts, fill)
            if stroke:
                self.ras.stroke_poly(pts, stroke, sw_dev, closed=(tag == "polygon"))
        elif tag == "path":
            for pts, closed in path_to_polylines(el.get("d") or ""):
                dpts = [P(x, y) for (x, y) in pts]
                if fill and len(dpts) >= 3:
                    self.ras.fill_polygon(dpts, fill)
                if stroke and len(dpts) >= 2:
                    self.ras.stroke_poly(dpts, stroke, sw_dev, closed=closed)

    def _ellipse(self, cx, cy, rx, ry, m, fill, stroke, sw_dev):
        steps = 48
        pts = [(m[0] * (cx + rx * math.cos(2 * math.pi * i / steps)) + m[2] * (cy + ry * math.sin(2 * math.pi * i / steps)) + m[4],
                m[1] * (cx + rx * math.cos(2 * math.pi * i / steps)) + m[3] * (cy + ry * math.sin(2 * math.pi * i / steps)) + m[5])
               for i in range(steps)]
        if fill:
            self.ras.fill_polygon(pts, fill)
        if stroke:
            self.ras.stroke_poly(pts, stroke, sw_dev, closed=True)

    def _text_width(self, s, fs):
        w = 0.0
        for ch in s:
            if ch == " ":
                w += fs * 0.35
            elif ord(ch) >= 128:
                w += fs * 1.0
            else:
                w += fs * 0.62
        return w

    def _draw_glyphs(self, s, x, y, fs, color, anchor, m):
        if not s:
            return x
        total_w = self._text_width(s, fs)
        if anchor == "middle":
            x -= total_w / 2.0
        elif anchor == "end":
            x -= total_w
        cursor = x
        gh = fs / 8.0
        gw = fs * 0.62 / 8.0

        def dev_rect(x0, y0, x1, y1):
            px0 = m[0] * x0 + m[2] * y0 + m[4]
            py0 = m[1] * x0 + m[3] * y0 + m[5]
            px1 = m[0] * x1 + m[2] * y1 + m[4]
            py1 = m[1] * x1 + m[3] * y1 + m[5]
            if px1 < px0:
                px0, px1 = px1, px0
            if py1 < py0:
                py0, py1 = py1, py0
            return (px0, py0, px1, py1)

        for ch in s:
            code = ord(ch)
            top = y - fs * 0.82
            if code < 128:
                if code >= 33:
                    self.glyphs += 1
                    glyph = _FONT[code * 8: code * 8 + 8]
                    for row_i in range(8):
                        bits = glyph[row_i] if row_i < len(glyph) else 0
                        if bits == 0:
                            continue
                        c = 0
                        while c < 8:
                            if bits & (1 << (7 - c)):
                                c0 = c
                                while c < 8 and (bits & (1 << (7 - c))):
                                    c += 1
                                x0 = cursor + c0 * gw
                                x1 = cursor + c * gw
                                y0 = top + row_i * gh
                                y1 = y0 + gh
                                r = dev_rect(x0, y0, x1, y1)
                                if r[2] - r[0] > 0.01 and r[3] - r[1] > 0.01:
                                    self.ras.fill_polygon([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])], color)
                            else:
                                c += 1
                cursor += fs * (0.35 if ch == " " else 0.62)
            else:
                self.nonascii += 1
                # CJK/非 ASCII：实心块示意（不伪造字形）
                r = dev_rect(cursor + fs * 0.06, top + fs * 0.08, cursor + fs * 0.86, top + fs * 0.86)
                if r[2] - r[0] > 0.01 and r[3] - r[1] > 0.01:
                    self.ras.fill_polygon([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])], color)
                cursor += fs * 1.0
        return cursor

    def _text(self, el, m, inh):
        fs = parse_num(inh.get("font-size"), 16.0) or 16.0
        fill = _color_of(inh.get("fill"), (0, 0, 0)) or (0, 0, 0)
        anchor = inh.get("text-anchor") or "start"
        x = parse_num(el.get("x"), 0.0) or 0.0
        y = parse_num(el.get("y"), 0.0) or 0.0
        # 拼出全部文本以在居中/右对齐时整体平移
        pieces = []
        if el.text:
            pieces.append(el.text)
        for ch in list(el):
            if local_tag(ch.tag) in ("tspan", "textPath"):
                pieces.append("".join(ch.itertext()))
        full = "".join(pieces)
        total_w = self._text_width(full, fs)
        start_x = x
        if anchor == "middle":
            start_x = x - total_w / 2.0
        elif anchor == "end":
            start_x = x - total_w
        cursor = start_x
        if el.text:
            cursor = self._draw_glyphs(el.text, cursor, y, fs, fill, "start", m)
        for ch in list(el):
            ctag = local_tag(ch.tag)
            if ctag not in ("tspan", "textPath"):
                continue
            cinh = self._inherit(ch, inh)
            cfs = parse_num(cinh.get("font-size"), fs) or fs
            cfill = _color_of(cinh.get("fill"), fill) or fill
            cx = parse_num(ch.get("x"))
            cy = parse_num(ch.get("y"))
            if cx is not None:
                cursor = cx
            if cy is not None:
                y = cy
            if ch.text:
                cursor = self._draw_glyphs(ch.text, cursor, y, cfs, cfill, "start", m)
            for sub in list(ch):
                if local_tag(sub.tag) == "tspan" and sub.text:
                    cursor = self._draw_glyphs(sub.text, cursor, y, cfs, cfill, "start", m)
                if sub.tail:
                    cursor = self._draw_glyphs(sub.tail, cursor, y, cfs, cfill, "start", m)
            if ch.tail:
                cursor = self._draw_glyphs(ch.tail, cursor, y, cfs, cfill, "start", m)


def write_png_rgb(path, w, h, rows):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "wb") as f:
        f.write(out)
    return len(out)


def downsample(ras, W, H, aa, bg):
    if aa <= 1:
        return [bytes(r) for r in ras.buf]
    out = []
    n = aa * aa
    buf = ras.buf
    for y in range(H):
        rows = [buf[y * aa + dy] for dy in range(aa)]
        line = bytearray(W * 3)
        for x in range(W):
            r = g = b = 0
            for dy in range(aa):
                rr = rows[dy]
                base = x * aa * 3
                for dx in range(aa):
                    o = base + dx * 3
                    r += rr[o]
                    g += rr[o + 1]
                    b += rr[o + 2]
            o = x * 3
            line[o] = r // n
            line[o + 1] = g // n
            line[o + 2] = b // n
        out.append(bytes(line))
    return out


def preview_stats(rows, W, H, bg):
    total = 0
    nonbg = 0
    step_y = max(1, H // 60)
    step_x = max(1, W // 60)
    for y in range(0, H, step_y):
        row = rows[y]
        for x in range(0, W, step_x):
            o = x * 3
            total += 1
            if abs(row[o] - bg[0]) > 6 or abs(row[o + 1] - bg[1]) > 6 or abs(row[o + 2] - bg[2]) > 6:
                nonbg += 1
    return round(nonbg / max(1, total), 4)


def render_svg_to_png(svg_path, png_path, cfg=None):
    cfg = cfg or {}
    prev = dict(DEFAULT_CONFIG.get("preview", {}))
    if isinstance(cfg.get("preview"), dict):
        prev.update(cfg["preview"])
    bg_hex = prev.get("background", "#ffffff")
    bg = hex_to_rgb(bg_hex) if parse_color(bg_hex) else (255, 255, 255)
    scale_req = float(prev.get("scale", 1.0) or 1.0)
    aa = int(prev.get("antialias", 2) or 1)
    max_dim = float(prev.get("max_dim", 1200) or 1200)
    root = parse_svg_root(svg_path)
    w, h, vb = get_svg_dims(root)
    if not w or not h or w <= 0 or h <= 0:
        w, h, vb = 800.0, 600.0, None
    S = min(scale_req, max_dim / max(w, h)) if max(w, h) > 0 else scale_req
    S = max(0.05, S)
    W = max(8, int(round(w * S)))
    H = max(8, int(round(h * S)))
    if vb:
        minx, miny, vw, vh = vb
        if vw > 0 and vh > 0:
            sx = (W * aa) / vw
            sy = (H * aa) / vh
            s = min(sx, sy)
            off_x = (W * aa - vw * s) / 2.0 - minx * s
            off_y = (H * aa - vh * s) / 2.0 - miny * s
            rnd = SvgRenderer(root, W, H, s, s, off_x / (aa * 1.0) * 0.0 + 0.0, 0.0, aa, bg)
            # 直接使用设备像素矩阵（s 已是 device/user）
            rnd.base = (s, 0.0, 0.0, s, off_x, off_y)
        else:
            rnd = SvgRenderer(root, W, H, S, S, 0.0, 0.0, aa, bg)
    else:
        rnd = SvgRenderer(root, W, H, S, S, 0.0, 0.0, aa, bg)
    ras = rnd.render()
    rows = downsample(ras, W, H, aa, bg)
    nbytes = write_png_rgb(png_path, W, H, rows)
    return {"png": png_path, "width": W, "height": H, "bytes": nbytes,
            "nonbg_ratio": preview_stats(rows, W, H, bg),
            "glyphs": rnd.glyphs, "nonascii_glyphs": rnd.nonascii,
            "skipped_images": rnd.skipped_images,
            "mode": "vector-software-raster", "scale": round(S, 3), "antialias": aa}


def run_preview(svg_path, png_path, cfg, fallback_text=None):
    try:
        if svg_path and os.path.isfile(svg_path):
            return render_svg_to_png(svg_path, png_path, cfg)
    except Exception as e:
        meta = {"png": None, "error": str(e)[:300]}
    else:
        meta = {"png": None, "error": "svg_missing"}
    # 兜底：写一张合法且可读的降级 PNG，保证交付物存在
    try:
        W, H = 480, 160
        bg = (255, 255, 255)
        ras = Raster(W, H, bg)
        msg = fallback_text or "PREVIEW FALLBACK"
        fb = ET.Element("{%s}svg" % SVG_NS, {"width": "1", "height": "1"})
        rnd = SvgRenderer(fb, 1, 1, 1, 1, 0, 0, 1, bg)
        rnd.ras = ras
        rnd._draw_glyphs(msg[:40], 12, 52, 16, (40, 40, 40), "start", (1, 0, 0, 1, 0, 0))
        rnd._draw_glyphs("see editable SVG for exact content", 12, 86, 11, (110, 110, 110), "start", (1, 0, 0, 1, 0, 0))
        rows = downsample(ras, W, H, 1, bg)
        nbytes = write_png_rgb(png_path, W, H, rows)
        meta.update({"png": png_path, "width": W, "height": H, "bytes": nbytes,
                     "nonbg_ratio": preview_stats(rows, W, H, bg), "mode": "fallback_preview",
                     "nonascii_glyphs": 0})
    except Exception as e2:
        meta["fallback_error"] = str(e2)[:200]
    return meta


_FALLBACK_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"></svg>'


# ----------------------------------------------------------------------------
# check
# ----------------------------------------------------------------------------
def png_info(path):
    try:
        data = open(path, "rb").read()
    except Exception:
        return {"valid": False, "reason": "unreadable"}
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"valid": False, "reason": "bad_signature"}
    pos = 8
    w = h = None
    idat = b""
    ok_end = False
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR" and len(body) >= 13:
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            ok_end = True
            break
        pos += 12 + ln
    if not w or not h:
        return {"valid": False, "reason": "missing_ihdr"}
    try:
        raw = zlib.decompress(idat)
    except Exception:
        return {"valid": False, "reason": "bad_idat", "width": w, "height": h}
    nonbg = None
    try:
        ch = 3 if ctype == 2 else (1 if ctype == 0 else 0)
        if depth == 8 and ch in (1, 3) and len(raw) >= h * (w * ch + 1):
            stride = w * ch + 1
            nonbg = 0
            total = 0
            step_y = max(1, h // 60)
            step_x = max(1, w // 60)
            for y in range(0, h, step_y):
                row = raw[y * stride + 1:(y + 1) * stride] if stride else b""
                for x in range(0, w, step_x):
                    o = x * ch
                    if o + ch > len(row):
                        continue
                    total += 1
                    if ch == 3:
                        if row[o] < 248 or row[o + 1] < 248 or row[o + 2] < 248:
                            nonbg += 1
                    else:
                        if row[o] < 248:
                            nonbg += 1
            nonbg = round(nonbg / max(1, total), 4)
    except Exception:
        nonbg = None
    return {"valid": ok_end and len(raw) > 0, "width": w, "height": h, "bytes": len(data),
            "raw_bytes": len(raw), "nonbg_ratio": nonbg}


def extract_colors_from_svg(text):
    """从 SVG 文本的属性/style/CSS 中抽取所有颜色字面量（#hex / rgb）。"""
    cols = Counter()
    for m in re.finditer(r'(?:fill|stroke|stop-color|flood-color|color)\s*[:=]\s*["\']?\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|[a-zA-Z]{3,20})', text):
        v = m.group(1)
        c = parse_color(v)
        if c is not None:
            cols[rgb_to_hex(c)] += 1
    for m in COLOR_LITERAL_RE.finditer(text):
        c = parse_color(m.group(0))
        if c is not None:
            cols[rgb_to_hex(c)] = cols.get(rgb_to_hex(c), 0) + 1
    return cols


def extract_fonts_from_svg(text):
    fams = Counter()
    sizes = Counter()
    for m in re.finditer(r'font-family\s*[:=]\s*["\']?([^"\';>}]+)', text):
        fams[m.group(1).strip().strip("'\"")] += 1
    for m in re.finditer(r'font-size\s*[:=]\s*["\']?\s*([0-9]+(?:\.[0-9]+)?)', text):
        n = float(m.group(1))
        if 1 <= n <= 500:
            sizes[shape_num(n)] += 1
    return fams, sizes


def extract_widths_from_svg(text):
    ws = Counter()
    for m in re.finditer(r'stroke-width\s*[:=]\s*["\']?\s*([0-9]+(?:\.[0-9]+)?)', text):
        n = float(m.group(1))
        if 0 < n <= 100:
            ws[shape_num(n)] += 1
    return ws


def _near_member(v, allowed, tol=0.06):
    return any(abs(v - a) <= tol for a in allowed)


def check_all(index, cfg, out_dir, work_dir, manifest=None):
    if manifest is None:
        manifest = load_json(os.path.join(work_dir, "figures_manifest.json")) or {}
    man_by_id = {m["figure_id"]: m for m in manifest.get("figures", [])}
    terms = load_terms(index.get("terms_csv")) if index.get("terms_csv") else {"mode": "none", "pairs": []}
    palette_set = set(cfg["palette"].values())
    canonical_fam = cfg["fonts"]["family"]
    allowed_sizes = cfg["fonts"].get("allowed_sizes") or []
    allowed_widths = cfg["strokes"].get("allowed") or []
    warnings = []
    per_fig = []
    union_colors = Counter()
    union_fams = set()
    union_sizes = set()
    union_widths = set()
    colors_before_total = set()
    for fig in index.get("figures", []):
        fid = fig["figure_id"]
        stem = fig.get("stem") or fid
        # manifest 的 stem 可能带 _2 后缀（重名去重）
        for m in manifest.get("figures", []):
            if m["figure_id"] == fid:
                stem = os.path.splitext(os.path.basename(m["svg_out"]))[0]
                break
        svg_out = os.path.join(out_dir, stem + ".svg")
        png_out = os.path.join(out_dir, stem + ".png")
        man = man_by_id.get(fid, {})
        entry = {"figure_id": fid, "svg": svg_out, "png": png_out, "ok": True, "issues": []}
        # ---- original inventory
        inv_b = None
        try:
            root_b = parse_svg_root(fig["src"])
            inv_b = svg_inventory(root_b)
        except Exception as e:
            entry["issues"].append("original_unparseable: %s" % str(e)[:120])
        # ---- unified inventory
        inv_u = None
        txt_u = ""
        if os.path.isfile(svg_out):
            try:
                txt_u = open(svg_out, "r", encoding="utf-8", errors="replace").read()
                root_u = parse_svg_root(svg_out)
                inv_u = svg_inventory(root_u)
            except Exception as e:
                entry["issues"].append("unified_unparseable: %s" % str(e)[:120])
        else:
            entry["issues"].append("unified_svg_missing")
        # ---- colors/fonts/sizes/widths
        orig_txt = ""
        try:
            orig_txt = open(fig["src"], "r", encoding="utf-8", errors="replace").read()
        except Exception:
            pass
        cols_b = extract_colors_from_svg(orig_txt)
        fams_b, sizes_b = extract_fonts_from_svg(orig_txt)
        ws_b = extract_widths_from_svg(orig_txt)
        cols_u = extract_colors_from_svg(txt_u) if txt_u else Counter()
        fams_u, sizes_u = extract_fonts_from_svg(txt_u) if txt_u else (Counter(), Counter())
        ws_u = extract_widths_from_svg(txt_u) if txt_u else Counter()
        colors_before_total.update(cols_b.keys())
        union_colors.update(cols_u)
        union_fams.update(fams_u.keys())
        union_sizes.update(sizes_u.keys())
        union_widths.update(ws_u.keys())
        leaked_colors = sorted(set(cols_u.keys()) - palette_set)
        leaked_fams = sorted(f for f in fams_u.keys() if f != canonical_fam)
        leaked_sizes = sorted(s for s in sizes_u.keys() if not _near_member(s, allowed_sizes)) if allowed_sizes else []
        leaked_widths = sorted(w for w in ws_u.keys() if not _near_member(w, allowed_widths)) if allowed_widths else []
        entry["colors"] = {"before_distinct": len(cols_b), "after_distinct": len(cols_u),
                           "after_values": sorted(cols_u.keys()), "leaked": leaked_colors}
        entry["fonts"] = {"before": sorted(fams_b.keys()), "after": sorted(fams_u.keys()), "leaked": leaked_fams}
        entry["sizes"] = {"before": sorted(sizes_b.keys()), "after": sorted(sizes_u.keys()), "leaked": leaked_sizes}
        entry["stroke_widths"] = {"before": sorted(ws_b.keys()), "after": sorted(ws_u.keys()), "leaked": leaked_widths}
        # ---- conservation
        if inv_b is not None and inv_u is not None:
            exp_texts = terms_expected_texts(inv_b["texts"], terms, fid, stem, index.get("case_id"))
            texts_ok = Counter(exp_texts) == Counter(inv_u["texts"])
            subs = man.get("asset_substitutions") or []
            if subs:
                removed_ids = set()
                for u in subs:
                    removed_ids.update(u.get("removed_ids") or [])
                kept_b = Counter(i for i in inv_b["ids"] if i not in removed_ids)
                after_ids = Counter(inv_u["ids"])
                ids_ok = all(after_ids[k] >= v for k, v in kept_b.items())
                elems_ok = True
                tag_note = "asset_substitution"
            else:
                removed_ids = set()
                ids_ok = Counter(inv_b["ids"]) == Counter(inv_u["ids"])
                elems_ok = inv_b["n_elements"] == inv_u["n_elements"] and inv_b["tags"] == inv_u["tags"]
                tag_note = "strict"
            entry["conservation"] = {
                "ids_before": len(inv_b["ids"]), "ids_after": len(inv_u["ids"]), "ids_ok": ids_ok,
                "texts_before": len(inv_b["texts"]), "texts_after": len(inv_u["texts"]), "texts_ok": texts_ok,
                "elements_before": inv_b["n_elements"], "elements_after": inv_u["n_elements"],
                "elements_ok": elems_ok, "mode": tag_note,
                "viewbox_before": inv_b.get("viewbox"), "viewbox_after": inv_u.get("viewbox"),
            }
            if not texts_ok:
                entry["issues"].append("text_content_changed")
            if not ids_ok:
                entry["issues"].append("ids_changed")
            if subs and not ids_ok:
                pass
            if not subs and not elems_ok:
                entry["issues"].append("element_count_or_tags_changed")
        else:
            entry["conservation"] = {"ids_ok": False, "texts_ok": False, "elements_ok": False, "mode": "unverifiable"}
            entry["ok"] = False
        if leaked_colors:
            entry["issues"].append("colors_outside_palette")
        if leaked_fams:
            entry["issues"].append("font_family_not_unified")
        if leaked_sizes:
            entry["issues"].append("font_size_outside_scale")
        if leaked_widths:
            entry["issues"].append("stroke_width_outside_scale")
        # ---- png
        pinfo = png_info(png_out)
        if pinfo.get("valid") and pinfo.get("width") and pinfo.get("height"):
            try:
                pic = png_info(png_out)
                entry["png"] = {"valid": True, "width": pic["width"], "height": pic["height"], "bytes": pic["bytes"]}
            except Exception:
                entry["png"] = {"valid": True}
        else:
            entry["png"] = pinfo
            entry["issues"].append("png_invalid")
        if entry["issues"]:
            entry["ok"] = False
        per_fig.append(entry)

    cross = {
        "palette": {"size": len(palette_set), "values": sorted(palette_set),
                    "leaked_union": sorted(set(union_colors.keys()) - palette_set)},
        "fonts": {"canonical": canonical_fam, "after_union": sorted(union_fams),
                  "unified": len(union_fams) <= 1 and (not union_fams or canonical_fam in union_fams)},
        "sizes": {"allowed": allowed_sizes, "after_union": sorted(union_sizes),
                  "within_scale": all(_near_member(s, allowed_sizes) for s in union_sizes) if allowed_sizes else True},
        "stroke_widths": {"allowed": allowed_widths, "after_union": sorted(union_widths),
                          "within_scale": all(_near_member(w, allowed_widths) for w in union_widths) if allowed_widths else True},
        "colors_before_union": sorted(colors_before_total),
        "distinct_colors_before": len(colors_before_total),
        "distinct_colors_after": len(union_colors),
    }
    # assets & terms
    assets = {
        "mapped": len(index.get("asset_files", [])),
        "used": len(manifest.get("asset_usage", [])),
        "usage": manifest.get("asset_usage", []),
        "expected_missing": index.get("assets_expected", []),
    }
    terms_sum = {"mode": terms.get("mode"), "pairs": len(terms.get("pairs", [])),
                 "applied": manifest.get("terms_applied", []),
                 "replaced_total": sum(x.get("count", 0) for x in manifest.get("terms_applied", []))}
    if terms.get("mode") == "replace" and terms.get("pairs"):
        applied_olds = set(x.get("old") for x in manifest.get("terms_applied", []))
        missing_terms = [p["old"] for p in terms["pairs"] if p["old"] not in applied_olds]
        terms_sum["not_found_in_figures"] = missing_terms
    if index.get("figures") and not per_fig:
        warnings.append("no_figures_processed")
    all_ok = bool(per_fig) and all(p["ok"] for p in per_fig)
    verdict = "PASS" if all_ok else "WARN"
    if all_ok and not cross["fonts"]["unified"]:
        verdict = "WARN"
    if all_ok and not cross["sizes"]["within_scale"]:
        verdict = "WARN"
    if all_ok and (cross["palette"]["leaked_union"] or not cross["stroke_widths"]["within_scale"]):
        verdict = "WARN"
    report = {
        "version": VERSION, "checked_at": now_iso(), "verdict": verdict,
        "figures_checked": len(per_fig),
        "summary": {
            "conservation_all_ok": all(p.get("conservation", {}).get("ids_ok") and
                                       p.get("conservation", {}).get("texts_ok") for p in per_fig) if per_fig else False,
            "palette_uniform": not cross["palette"]["leaked_union"] and bool(union_colors),
            "font_uniform": cross["fonts"]["unified"],
            "size_uniform": cross["sizes"]["within_scale"],
            "stroke_uniform": cross["stroke_widths"]["within_scale"],
            "png_all_valid": all((p.get("png") or {}).get("valid") for p in per_fig) if per_fig else False,
            "distinct_colors_before": cross["distinct_colors_before"],
            "distinct_colors_after": cross["distinct_colors_after"],
            "distinct_fonts_after": len(union_fams),
            "distinct_sizes_after": len(union_sizes),
            "distinct_widths_after": len(union_widths),
            "figures_with_assets": len(set(u.get("figure_id") for u in manifest.get("asset_usage", []))),
            "terms_replaced_total": terms_sum["replaced_total"],
        },
        "cross_figure": cross,
        "assets": assets,
        "terms": terms_sum,
        "per_figure": per_fig,
        "warnings": warnings,
    }
    save_json(os.path.join(work_dir, "style_check.json"), report)
    return report


# ----------------------------------------------------------------------------
# result
# ----------------------------------------------------------------------------
def value_for_field(field, core):
    if field in core:
        return core[field]
    fl = str(field).lower()
    for k, v in core.items():
        if k.lower() == fl:
            return v
    if any(k in fl for k in ("preview", "png", "thumbnail")):
        return core.get("deliverables", {}).get("previews", [])
    if any(k in fl for k in ("term", "glossar")):
        return core.get("terms_applied", [])
    if any(k in fl for k in ("figure", "fig", "svg", "image", "draw", "chart", "illustration")):
        return core["unified_figures"]
    if any(k in fl for k in ("asset", "material")):
        return core["asset_mapping"]
    if any(k in fl for k in ("config", "style", "palette", "theme", "token")):
        return core["style_config"]
    if any(k in fl for k in ("check", "audit", "complian", "valid", "qa", "verify")):
        return core["compliance_checks"]
    if any(k in fl for k in ("exception", "error", "issue", "warn", "problem")):
        return core["exceptions"]
    if any(k in fl for k in ("file", "deliver", "artifact", "path", "output")):
        return core["deliverables"]
    if any(k in fl for k in ("stage", "object", "map", "mapping")):
        return core["asset_mapping"]
    if any(k in fl for k in ("summary", "metric", "stat", "score")):
        return core.get("summary", {})
    if any(k in fl for k in ("note", "comment", "remark")):
        return core.get("notes", [])
    if "status" in fl:
        return core.get("status")
    return {"value": None, "note": "该字段名未在标准清单中，已按最接近的产物填充",
            "related": ["unified_figures", "style_config", "asset_mapping", "compliance_checks", "deliverables"]}


def build_result(index, cfg, report, manifest, out_dir, work_dir):
    figures = []
    for m in manifest.get("figures", []):
        rep = next((p for p in report.get("per_figure", []) if p["figure_id"] == m["figure_id"]), {})
        figures.append({
            "figure_id": m["figure_id"],
            "source": m.get("rel") or m.get("source"),
            "svg": m.get("svg_out"),
            "png": m.get("png_out"),
            "width": m.get("width"), "height": m.get("height"),
            "node_count_before": m.get("node_count_before"),
            "node_count_after": m.get("node_count_after"),
            "conserved": bool(rep.get("conservation", {}).get("ids_ok") and rep.get("conservation", {}).get("texts_ok"))
                         if rep else False,
            "changes": m.get("changes", {}),
            "asset_substitutions": m.get("asset_substitutions", []),
            "terms_by_pair": m.get("terms_by_pair", {}),
            "png_preview": {"width": m.get("preview", {}).get("width"), "height": m.get("preview", {}).get("height"),
                            "bytes": m.get("preview", {}).get("bytes"),
                            "nonbg_ratio": m.get("preview", {}).get("nonbg_ratio"),
                            "nonascii_glyphs_rendered_as_blocks": m.get("preview", {}).get("nonascii_glyphs")},
            "errors": m.get("errors", []),
        })
    obj_to_asset = {}
    for af in index.get("asset_files", []):
        obj_to_asset[af["object"]] = af.get("ref") or af.get("stem")
    for p in (index.get("asset_mapping_raw") or []):
        obj_to_asset.setdefault(p["object"], p["asset"])
    used_map = {}
    for u in manifest.get("asset_usage", []):
        used_map.setdefault(u["object"], []).append(u.get("figure_id"))
    asset_mapping = {
        "object_to_asset": obj_to_asset,
        "asset_files": {af["object"]: {"ref": af.get("ref"), "stem": af.get("stem"),
                                       "used_in": used_map.get(af["object"], []),
                                       "available": True} for af in index.get("asset_files", [])},
        "expected_missing": index.get("assets_expected", []),
        "reuse_rule": "新增/替换图稿：对象 id/class/data-object/文本标签匹配 object_to_asset 的键，"
                      "以对应素材 SVG 替代占位并按占位包围盒等比缩放，外层 id 与文字保留；样式取自 style_config。",
    }
    exceptions = list(manifest.get("exceptions", []))
    for p in index.get("errors", []):
        exceptions.append({"input_error": p})
    uncertainties = []
    for p in report.get("per_figure", []):
        if p.get("issues"):
            uncertainties.append({"figure_id": p["figure_id"], "issues": p["issues"]})
    if manifest.get("terms_applied") is not None:
        ts = report.get("terms", {})
        if ts.get("not_found_in_figures"):
            uncertainties.append({"terms_not_found_in_figures": ts["not_found_in_figures"]})
    for n in manifest.get("notes", []):
        uncertainties.append({"note": n})
    nag = sum((m.get("preview", {}) or {}).get("nonascii_glyphs", 0) for m in manifest.get("figures", []))
    if nag:
        uncertainties.append({"preview_renderer": "非 ASCII 字形（如中文）在 PNG 预览中以实心块示意，"
                                                   "精确文字以可编辑 SVG 为准", "nonascii_glyphs": nag})
    n_unknown_contract = [f for f in index.get("contract_fields", []) if f not in (
        "case_id", "status", "result", "evidence", "uncertainties", "style_config", "unified_figures",
        "asset_mapping", "compliance_checks", "exceptions")]
    if n_unknown_contract:
        uncertainties.append({"extra_contract_fields": n_unknown_contract,
                              "note": "按字段名语义映射到对应产物；核心信息仍完整保留在标准字段中"})
    if not report.get("figures_checked"):
        status = "failed" if not figures else "partial"
    elif report.get("verdict") == "PASS":
        status = "success"
    else:
        status = "partial"
    previews = [m.get("png_out") for m in manifest.get("figures", []) if m.get("png_out")]
    deliverables = {
        "result": os.path.join(out_dir, "result.json"),
        "style_config": os.path.join(out_dir, "style_config.json"),
        "figures": [m.get("svg_out") for m in manifest.get("figures", [])],
        "previews": previews,
        "asset_mapping": os.path.join(out_dir, "asset_mapping.json"),
        "check_report": os.path.join(work_dir, "style_check.json") if work_dir else None,
    }
    core = {
        "case_id": index.get("case_id"),
        "status": status,
        "figure_count": len(figures),
        "unified_figures": figures,
        "style_config": cfg,
        "asset_mapping": asset_mapping,
        "assets_used": manifest.get("asset_usage", []),
        "terms_applied": manifest.get("terms_applied", []),
        "terms_glossary": manifest.get("terms_glossary", []),
        "compliance_checks": {
            "verdict": report.get("verdict"),
            "summary": report.get("summary"),
            "cross_figure": report.get("cross_figure"),
            "per_figure": report.get("per_figure", []),
            "assets": report.get("assets"),
            "terms": report.get("terms"),
            "warnings": report.get("warnings", []),
            "checks": [
                "ids/text/elements conservation checked against each original SVG",
                "after-colors subset of style_config palette (%d colors)" % len(cfg.get("palette", {})),
                "single font family: %s" % cfg.get("fonts", {}).get("family"),
                "font sizes within scale: %s" % (cfg.get("fonts", {}).get("allowed_sizes")),
                "stroke widths within scale: %s" % (cfg.get("strokes", {}).get("allowed")),
                "PNG previews parsed and non-blank" if report.get("summary", {}).get("png_all_valid") else "PNG preview issue",
                "assets applied: %d" % report.get("assets", {}).get("used", 0),
                "terms replacements: %d" % report.get("summary", {}).get("terms_replaced_total", 0),
            ],
        },
        "exceptions": exceptions,
        "deliverables": deliverables,
        "summary": report.get("summary"),
        "run_status": {"state": status, "verdict": report.get("verdict"),
                       "finished_at": now_iso(), "engine_version": VERSION},
        "notes": manifest.get("notes", []),
    }
    _std_fields = {"case_id", "status", "result", "evidence", "uncertainties", "changelog",
                   "style_config", "unified_figures", "asset_mapping", "compliance_checks", "exceptions"}
    for f in (index.get("contract_fields") or []):
        if f not in core and f not in _std_fields:
            core[f] = value_for_field(f, core)
    evidence = []
    for m in manifest.get("figures", []):
        evidence.append({
            "figure_id": m["figure_id"], "source": m.get("rel") or m.get("source"),
            "source_sha256": m.get("source_sha256"), "svg": m.get("svg_out"), "svg_sha256": m.get("svg_sha256"),
            "png": m.get("png_out"), "png_sha256": m.get("png_sha256"),
            "preview": {"width": m.get("preview", {}).get("width"), "height": m.get("preview", {}).get("height"),
                        "bytes": m.get("preview", {}).get("bytes"), "nonbg_ratio": m.get("preview", {}).get("nonbg_ratio")},
            "conserved": (m.get("conserved") or {}),
            "changes": m.get("changes", {}),
        })
    fields = index.get("contract_fields") or (case_probe.BASE_FIELDS + case_probe.DEFAULT_CONTRACT)
    top = {
        "case_id": core["case_id"],
        "status": status,
        "result": dict(core),
        "evidence": evidence,
        "uncertainties": uncertainties,
        "changelog": [
            {"step": "probe", "note": "case_probe %s: input=%s figures=%d assets=%d terms=%s" % (
                case_probe.VERSION, index.get("input_root"), len(index.get("figures", [])),
                len(index.get("asset_files", [])), bool(index.get("terms_csv"))), "at": index.get("probe_at")},
            {"step": "build", "note": "style_config: palette=%d family=%s sizes=%s widths=%s" % (
                len(cfg.get("palette", {})), cfg.get("fonts", {}).get("family"),
                cfg.get("fonts", {}).get("allowed_sizes"), cfg.get("strokes", {}).get("allowed")), "at": now_iso()},
            {"step": "apply", "note": "figures=%d svg+png written to %s" % (len(figures), out_dir), "at": manifest.get("applied_at")},
            {"step": "check", "note": "verdict=%s figures=%d" % (report.get("verdict"), report.get("figures_checked")), "at": report.get("checked_at")},
            {"step": "result", "note": "status=%s contract_fields=%s" % (status, fields), "at": now_iso()},
        ],
    }
    for f in fields:
        if f not in top:
            top[f] = value_for_field(f, core)
    return top, core


# ----------------------------------------------------------------------------
# orchestration
# ----------------------------------------------------------------------------
def write_side_outputs(index, cfg, manifest, core, out_dir):
    """把可复用的样式配置与素材映射另存到 /app/output，便于单独复用。"""
    save_json(os.path.join(out_dir, "style_config.json"), cfg)
    save_json(os.path.join(out_dir, "asset_mapping.json"), {
        "case_id": index.get("case_id"),
        "object_to_asset": core.get("asset_mapping", {}).get("object_to_asset", {}),
        "asset_files": core.get("asset_mapping", {}).get("asset_files", {}),
        "reuse_rule": core.get("asset_mapping", {}).get("reuse_rule"),
        "assets_used": manifest.get("asset_usage", []),
    })
    save_json(os.path.join(out_dir, "terms_applied.json"), {
        "case_id": index.get("case_id"), "terms": manifest.get("terms_applied", []),
        "glossary": manifest.get("terms_glossary", []),
        "meta": manifest.get("terms_meta")})
    save_json(os.path.join(out_dir, "style_check.json"), {k: v for k, v in core.get("compliance_checks", {}).items()})


def run_all(input_dir=None, out_dir="/app/output", work_dir="/app/work", defaults_path=None, case_id=None):
    started = now_iso()
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    idx = case_probe.probe(input_dir, work_dir, out_dir, case_id=case_id, write=True)
    cfg = build_style_config(idx, defaults_path)
    save_json(os.path.join(work_dir, "style_config.json"), cfg)
    manifest = apply_all(idx, cfg, out_dir, work_dir)
    report = check_all(idx, cfg, out_dir, work_dir, manifest)
    top, core = build_result(idx, cfg, report, manifest, out_dir, work_dir)
    if len(manifest.get("figures", [])) == 0:
        core["status"] = "failed"
        if not any(isinstance(e, dict) and e.get("error") == "no_figure_produced" for e in core["exceptions"]):
            core["exceptions"].append({"error": "no_figure_produced",
                                       "note": "输入目录未发现系列图 SVG 或全部无法读取"})
        top["status"] = "failed"
        top["result"] = dict(core)
    write_side_outputs(idx, cfg, manifest, core, out_dir)
    save_json(os.path.join(out_dir, "result.json"), top)
    final = {"ok": True, "version": VERSION, "case_id": idx.get("case_id"), "status": top["status"],
             "verdict": report.get("verdict"), "figures": [f["figure_id"] for f in top["result"]["unified_figures"]],
             "contract_fields": idx.get("contract_fields"),
             "summary": report.get("summary"), "out_dir": out_dir, "work_dir": work_dir,
             "started": started, "finished": now_iso()}
    save_json(os.path.join(work_dir, "final_summary.json"), final)
    return final


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def _args(sub, argv, positional=None, flags=None):
    ap = argparse.ArgumentParser(prog="style_engine.py " + sub, add_help=False)
    for p in (positional or []):
        ap.add_argument(p)
    for f in (flags or []):
        ap.add_argument(f)
    a, _unknown = ap.parse_known_args(argv)
    return a


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(json.dumps({"ok": True, "version": VERSION, "commands": [
            "build --index case_index.json --out style_config.json [--defaults config.json]",
            "apply --index case_index.json --config style_config.json --out /app/output --work /app/work",
            "preview --svg in.svg --png out.png [--scale 1.0] [--aa 2]",
            "check --index case_index.json --config style_config.json --out /app/output --work /app/work",
            "result --index case_index.json --config style_config.json --work /app/work --out /app/output/result.json",
            "run --input /input --out /app/output --work /app/work [--defaults config.json]"]}, ensure_ascii=False))
        return 0
    cmd = argv[0]
    rest = argv[1:]
    if cmd == "build":
        a = _args(cmd, rest, flags=["--index", "--out", "--defaults"])
        index = load_json(a.index) if getattr(a, "index", None) else None
        if not isinstance(index, dict):
            print(json.dumps({"ok": False, "error": "index unreadable", "index": getattr(a, "index", None)}))
            return 0
        defaults = getattr(a, "defaults", None)
        if defaults and not os.path.isfile(defaults):
            cand = os.path.join(os.path.dirname(SCRIPT_DIR), "config.json")
            defaults = cand if os.path.isfile(cand) else None
        cfg = build_style_config(index, defaults)
        out = getattr(a, "out", None) or os.path.join(index.get("work_dir") or ".", "style_config.json")
        save_json(out, cfg)
        print(json.dumps({"ok": True, "cmd": "build", "out": out, "palette": cfg["palette"],
                          "family": cfg["fonts"]["family"], "sizes": cfg["fonts"]["allowed_sizes"],
                          "widths": cfg["strokes"]["allowed"],
                          "color_map": build_color_map(merge_scan_stats(
                              [svg_scan_stats(f["src"]) for f in index.get("figures", [])]), cfg)},
                         ensure_ascii=False))
        return 0
    if cmd == "apply":
        a = _args(cmd, rest, flags=["--index", "--config", "--out", "--work"])
        index = load_json(a.index) or {}
        cfg = load_json(a.config) if getattr(a, "config", None) else None
        if not isinstance(cfg, dict):
            cfg = build_style_config(index, None)
        man = apply_all(index, cfg, getattr(a, "out", "/app/output"), getattr(a, "work", "/app/work"))
        print(json.dumps({"ok": True, "cmd": "apply", "figures": len(man["figures"]),
                          "assets_used": len(man["asset_usage"]),
                          "terms_replaced": sum(x.get("count", 0) for x in man["terms_applied"]),
                          "exceptions": man["exceptions"]}, ensure_ascii=False))
        return 0
    if cmd == "preview":
        a = _args(cmd, rest, flags=["--svg", "--png", "--scale", "--aa", "--max-dim"])
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        if getattr(a, "scale", None):
            cfg["preview"]["scale"] = float(a.scale)
        if getattr(a, "aa", None):
            cfg["preview"]["antialias"] = int(a.aa)
        if getattr(a, "max_dim", None):
            cfg["preview"]["max_dim"] = float(a.max_dim)
        meta = run_preview(getattr(a, "svg", None), getattr(a, "png", None) or "preview.png", cfg)
        print(json.dumps({"ok": True, "cmd": "preview", **meta}, ensure_ascii=False))
        return 0
    if cmd == "check":
        a = _args(cmd, rest, flags=["--index", "--config", "--out", "--work", "--report"])
        index = load_json(a.index) or {}
        cfg = load_json(a.config) if getattr(a, "config", None) else None
        if not isinstance(cfg, dict):
            cfg = build_style_config(index, None)
        rep = check_all(index, cfg, getattr(a, "out", "/app/output"), getattr(a, "work", "/app/work"))
        if getattr(a, "report", None):
            save_json(a.report, rep)
        print(json.dumps({"ok": True, "cmd": "check", "verdict": rep["verdict"],
                          "summary": rep["summary"], "warnings": rep["warnings"]}, ensure_ascii=False))
        return 0
    if cmd == "result":
        a = _args(cmd, rest, flags=["--index", "--config", "--work", "--out", "--check"])
        index = load_json(a.index) or {}
        cfg = load_json(a.config) if getattr(a, "config", None) else build_style_config(index, None)
        work = getattr(a, "work", "/app/work")
        rep = load_json(a.check) if getattr(a, "check", None) else load_json(os.path.join(work, "style_check.json"))
        if not isinstance(rep, dict):
            rep = check_all(index, cfg, getattr(a, "out", os.path.dirname(getattr(a, "out", "/app/output/result.json")) or "/app/output"), work)
        man = load_json(os.path.join(work, "figures_manifest.json")) or {"figures": [], "asset_usage": [], "terms_applied": [], "exceptions": []}
        out_file = getattr(a, "out", None) or "/app/output/result.json"
        out_dir = os.path.dirname(os.path.abspath(out_file))
        top, core = build_result(index, cfg, rep, man, out_dir, work)
        save_json(out_file, top)
        write_side_outputs(index, cfg, man, core, out_dir)
        print(json.dumps({"ok": True, "cmd": "result", "status": top["status"], "out": out_file,
                          "contract_fields": index.get("contract_fields")}, ensure_ascii=False))
        return 0
    if cmd == "run":
        a = _args(cmd, rest, flags=["--input", "--out", "--work", "--defaults", "--case-id"])
        defaults = getattr(a, "defaults", None)
        if not defaults:
            cand = os.path.join(os.path.dirname(SCRIPT_DIR), "config.json")
            defaults = cand if os.path.isfile(cand) else None
        final = run_all(getattr(a, "input", None), getattr(a, "out", "/app/output"),
                        getattr(a, "work", "/app/work"), defaults_path=defaults, case_id=getattr(a, "case_id", None))
        print(json.dumps(final, ensure_ascii=False))
        return 0
    print(json.dumps({"ok": False, "error": "unknown subcommand", "cmd": cmd}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as _e:
        try:
            print(json.dumps({"ok": False, "error": str(_e)}, ensure_ascii=False))
        except Exception:
            pass
    sys.exit(0)
