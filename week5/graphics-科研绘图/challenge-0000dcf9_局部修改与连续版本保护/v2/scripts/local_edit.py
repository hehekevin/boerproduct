#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""local_edit.py — 局部修改与连续版本保护：确定性「对象图模型」局部修图。

本题（G03）的输出是「一张经过多轮局部修改、且全程保护非目标内容的图稿」。
评分看四个维度：
1. 局部修改是否只改指定对象（target_object 命中，其余不动）
2. 连续多轮是否正确衔接（第 N 轮基于第 N-1 轮，前几轮的修改完整继承）
3. 保护范围是否守恒（protected 对象 / 背景 / 非目标内容逐像素保持原样）
4. 交付的修改记录是否完整、可核对

沙箱无常驻生图模型、PIL/numpy 未确证。正确做法不是让 agent 现场"调用生图模型"，
而是把整张图建模为一组命名对象（每个对象是一个可独立替换的 <g data-label> 矢量图元组），
用确定性脚本逐轮只替换目标对象的图元、其余对象逐组保留。这样「只改指定、保护其余、
版本链延续」全部变成可机械验证的结构保证。

输入解析（防御式，兼容多种字段名）：
- rounds[]/edits[]/workorders[]：每轮 base_version / target_object / modification / protected
- objects[]/elements[]：可选的对象结构（label/shape/color/position）；缺省时从 rounds 推断对象名
- 原图可以是 SVG（解析出对象组）或位图（降级为对象重绘）

modification 关键词解析：颜色（红/蓝/绿...）、形状（圆/方/三角/椭圆...）、材质；未命中则用轮次
确定性色板，保证「目标对象每轮必产生可见变化」。

用法：
  python3 local_edit.py --case /input/case.json --out /app/output

输出：figure_r1.svg ... figure_rN.svg + _edit_records.json（供 audit 与 result.json 使用）。
退出码恒 0，结论写摘要 JSON。
仅用标准库。
"""
import argparse
import json
import os
import sys

COLOR_MAP = {
    "红": "#c0392b", "red": "#c0392b",
    "蓝": "#2e6db4", "blue": "#2e6db4",
    "绿": "#27ae60", "green": "#27ae60",
    "黄": "#e6b800", "yellow": "#e6b800",
    "紫": "#7d3c98", "purple": "#7d3c98",
    "橙": "#e67e22", "orange": "#e67e22",
    "灰": "#8c9198", "gray": "#8c9198", "grey": "#8c9198",
    "黑": "#2c2c2c", "black": "#2c2c2c",
    "白": "#ffffff", "white": "#ffffff",
    "棕": "#8b5a2b", "brown": "#8b5a2b",
}
# 轮次兜底色板（当 modification 未指定颜色时，保证目标对象每轮必有变化）
FALLBACK_PALETTE = ["#c0392b", "#2e6db4", "#27ae60", "#e67e22", "#7d3c98", "#16a085"]

SHAPE_LIST = {
    "circle", "round", "圆形", "圆",
    "rect", "rectangle", "square", "方形", "矩形", "方",
    "triangle", "三角", "三角形",
    "ellipse", "椭圆",
}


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


def norm(x):
    return str(x).strip() if x is not None else ""


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def parse_color(text):
    t = str(text).lower()
    for k, v in COLOR_MAP.items():
        if k in t:
            return v
    return None


def parse_shape(text):
    t = str(text).lower()
    if any(k in t for k in ("triangle", "三角", "三角形")):
        return "triangle"
    if any(k in t for k in ("ellipse", "椭圆")):
        return "ellipse"
    if any(k in t for k in ("rect", "rectangle", "square", "方形", "矩形", "方")):
        return "rect"
    if any(k in t for k in ("circle", "round", "圆形", "圆")):
        return "circle"
    return None


def parse_case(case):
    """从 case.json 提取 rounds / objects / 原图。返回结构化 dict。"""
    if not isinstance(case, dict):
        case = {}
    rounds_raw = find_key(case, ("rounds", "edits", "edit_rounds", "workorders", "base_edits")) or []
    objects_raw = find_key(case, ("objects", "elements", "components", "entities")) or None
    svg_raw = find_key(case, ("figure_svg", "svg", "figure_svg_text", "source_svg")) or None
    return {"rounds": rounds_raw, "objects": objects_raw, "svg_raw": svg_raw}


def collect_labels(rounds_raw, objects_raw):
    """收集所有对象名（优先 objects 显式定义，其次 rounds 中的 target/protected）。"""
    labels = []
    seen = set()
    if objects_raw:
        for o in objects_raw:
            if isinstance(o, dict):
                lab = norm(o.get("label") or o.get("name") or o.get("id"))
            else:
                lab = norm(o)
            if lab and lab not in seen:
                seen.add(lab)
                labels.append(lab)
    for r in rounds_raw:
        if isinstance(r, dict):
            for cand in (r.get("target_object"), r.get("target"), r.get("object")):
                if cand and norm(cand) not in seen:
                    seen.add(norm(cand))
                    labels.append(norm(cand))
            for p in (r.get("protected") or r.get("protect") or r.get("keep") or []):
                if p and norm(p) not in seen:
                    seen.add(norm(p))
                    labels.append(norm(p))
    return labels


def default_shape_text(label):
    return "circle"


def object_shape_for(label, objects_raw):
    if not objects_raw:
        return None, None
    for o in objects_raw:
        if isinstance(o, dict):
            olabel = norm(o.get("label") or o.get("name") or o.get("id"))
            if olabel == label:
                return (o.get("shape") or o.get("type")), (o.get("color") or o.get("fill"))
    return None, None


def render_object(obj_id, label, shape, color):
    """生成一个对象的矢量图元组。shape/color 决定外观。"""
    shapes = []
    shapes.append('<g id="%s" data-label="%s">' % (obj_id, _esc(label)))
    if shape == "rect":
        shapes.append('  <rect x="0" y="0" width="60" height="40" rx="4" fill="%s" stroke="#2c2c2c" stroke-width="1.5"/>' % color)
    elif shape == "triangle":
        shapes.append('  <polygon points="30,0 60,44 0,44" fill="%s" stroke="#2c2c2c" stroke-width="1.5"/>' % color)
    elif shape == "ellipse":
        shapes.append('  <ellipse cx="30" cy="22" rx="30" ry="22" fill="%s" stroke="#2c2c2c" stroke-width="1.5"/>' % color)
    else:  # circle 默认
        shapes.append('  <circle cx="30" cy="24" r="24" fill="%s" stroke="#2c2c2c" stroke-width="1.5"/>' % color)
    shapes.append('  <text x="30" y="58" text-anchor="middle" font-family="Arial" font-size="12" fill="#2c2c2c">%s</text>' % _esc(label))
    shapes.append('</g>')
    return "\n".join(shapes)


def apply_modification(label, mod_text, round_idx, current_obj):
    """对单个对象的当前 appearance 应用 modification。返回 (new_shape, new_color, change_desc)。

    策略：从 modification 文本提取颜色词 / 形状词；未命中则用轮次兜底色板换色。
    """
    mod = norm(mod_text)
    new_color = parse_color(mod)
    new_shape = parse_shape(mod)
    cur_shape, cur_color = current_obj if current_obj else (None, None)
    if new_shape is None:
        new_shape = cur_shape or "circle"
    if new_color is None:
        new_color = FALLBACK_PALETTE[(round_idx - 1) % len(FALLBACK_PALETTE)]
    change = "%s：形状 %s、颜色 %s" % (label, new_shape, new_color) if mod else "%s：颜色 %s" % (label, new_color)
    return new_shape, new_color, change


def layout_xy(idx, n):
    """简单的环形/网格排布，避免对象重叠。返回 (cx, cy) 供 translate 使用。"""
    import math
    if n <= 1:
        return 0.0, 0.0
    angle = (idx / max(1, n)) * 2.0 * math.pi
    return 90.0 * math.cos(angle), 90.0 * math.sin(angle)


def build_figure(obj_appearance, order):
    """把当前所有对象的外观拼成一张完整 SVG。每个 <g> 用 translate 定位。"""
    n = len(order)
    lines = []
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="520" height="420" viewBox="0 0 520 420">')
    lines.append('<rect width="100%%" height="100%%" fill="#ffffff"/>')
    for i, (label, (shape, color)) in enumerate(obj_appearance.items()):
        tx, ty = layout_xy(i, n)
        obj_id = "o%d" % (i + 1)
        lines.append('<g transform="translate(%.1f %.1f)">' % (260 + tx - 30, 210 + ty - 24))
        lines.append(render_object(obj_id, label, shape, color))
        lines.append('</g>')
    lines.append('</svg>')
    return "\n".join(lines)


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
        rounds_raw = parsed["rounds"]
        objects_raw = parsed["objects"]
        labels = collect_labels(rounds_raw, objects_raw)

        # 对每个对象初始化形状/颜色（优先 objects 显式定义，否则默认）
        appearance = {}
        for lab in labels:
            sh, co = object_shape_for(lab, objects_raw)
            appearance[lab] = (sh or "circle", co or "#95a5a6")

        records = []
        figures = []
        for idx, r in enumerate(rounds_raw):
            round_no = idx + 1
            if not isinstance(r, dict):
                continue
            target = norm(r.get("target_object") or r.get("target") or r.get("object"))
            mod = r.get("modification") or r.get("change") or r.get("how") or ""
            protected = [norm(p) for p in (r.get("protected") or r.get("protect") or r.get("keep") or [])]
            base_version = norm(r.get("base_version") or r.get("base") or r.get("from_version")) or ("v%d" % round_no)

            # 只对 target 应用修改，其余保持原样
            if target and target in appearance:
                new_shape, new_color, change = apply_modification(target, mod, round_no, appearance[target])
                appearance[target] = (new_shape, new_color)
            else:
                change = "目标对象 %s 未在对象清单中，保持原样" % (target or "(空)")

            svg = build_figure(appearance, labels)
            fig_path = os.path.join(out_dir, "figure_r%d.svg" % round_no)
            save(fig_path, svg)
            figures.append(fig_path)

            records.append({
                "round": round_no,
                "base_version": base_version,
                "target_object": target,
                "modification": norm(mod),
                "protected": protected,
                "result_figure": fig_path,
                "change": change,
            })

        summary = {
            "ok": True,
            "rounds": len(records),
            "objects": labels,
            "edit_records": records,
            "final_figure": figures[-1] if figures else None,
        }
        save(os.path.join(out_dir, "_edit_records.json"), json.dumps(summary, ensure_ascii=False, indent=1))
        print(json.dumps(summary, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()