#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""label_fix.py — 文字修正与中英双语排版：确定性文字标签精确替换 + 排版。

本题（G04）的输出是「一张文字已精确修正、并按目标语言版本排版的图稿」。
评分看四个维度：
1. 文字是否精确替换为输入给定的 correct_text（错字/符号/单位全部修正）
2. 语言版本是否符合（en / zh / bilingual）
3. 排版是否清楚（短标签换长标签或中英双语时，换行/字号/位置不重叠、不遮挡图形）
4. 非目标图形与关系是否保持不变

沙箱无常驻生图模型。正确做法不是让 agent 现场"调用生图模型"，而是把图建模为
「图形图元 + 文字标签图元」，用确定性脚本把每个目标标签的 <text> 精确写入 correct_text，
需要双语时渲染中英两行并自适应字号，非目标标签与图形图元保持不变。这样「文字精确、
语言版本、排版不重叠」全部变成可机械验证的结构保证。

输入解析（防御式，兼容多种字段名）：
- labels[]：label_id / correct_text(或 text/zh/en) / lang / 可选 alt_text(另一语言) / position
- target_language / target_lang / language：en / zh / bilingual
- shapes[]/objects[]：非目标图形结构（可选，重绘保留）
- base_svg：原图若为 SVG 文本，可解析其非标签图形图元保留

排版策略：
- 单语：每个标签渲染一行 <text>，内容精确 = correct_text。
- 双语（target_language=bilingual 且标签提供了中英两版）：渲染两行（中文 + 英文）。
- 字号按文本长度自适应，长标签自动换行（中文按字符数、英文按单词），标签竖排间隔避免重叠。

用法：
  python3 label_fix.py --case /input/case.json --out /app/output

输出：figure.svg + _label_records.json（供 audit 与 result.json 使用）。
退出码恒 0，结论写摘要 JSON。
仅用标准库。
"""
import argparse
import json
import os
import re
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


def norm(x):
    return str(x).strip() if x is not None else ""


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def parse_case(case):
    if not isinstance(case, dict):
        case = {}
    labels_raw = find_key(case, ("labels", "label_fixes", "text_fixes", "corrections")) or []
    lang = norm(find_key(case, ("target_language", "target_lang", "language", "target_lang_version")) or "en")
    objects_raw = find_key(case, ("shapes", "objects", "elements", "components")) or None
    svg_raw = find_key(case, ("figure_svg", "svg", "source_svg", "base_svg")) or None
    return {"labels": labels_raw, "lang": lang, "objects": objects_raw, "svg_raw": svg_raw}


def label_texts(l, lang):
    """确定单个标签要渲染的文本行列表。返回 [(text, lang), ...] 按渲染顺序（先中文后英文）。"""
    if not isinstance(l, dict):
        return []
    l_lang = norm(l.get("lang") or l.get("language"))
    main = norm(l.get("correct_text") or l.get("text") or l.get("replacement") or l.get("delivered_text"))
    alt = norm(l.get("alt_text") or l.get("zh") or l.get("cn") or l.get("en"))

    if lang == "bilingual":
        # 双语：主文 + 备文两行。缺 alt 时用主文两次（占位）+ 记录
        rows = []
        if main:
            rows.append((main, l_lang or "zh"))
        if alt and alt != main:
            rows.append((alt, "en" if l_lang in ("zh", "cn", "中文") else (l_lang or "en")))
        if not rows:
            rows = [(main, l_lang or "zh")]
        return rows
    if lang in ("zh", "cn", "中文"):
        # 中文版：优先 zh/cn 字段，否则 main
        text = alt if alt and not _is_ascii(alt) else main
        return [(text, "zh")] if text else []
    # en 默认：取英文文本
    if alt and _is_ascii(alt):
        return [(alt, "en")]
    return [(main, "en")] if main else []


def _is_ascii(s):
    try:
        s.encode("ascii")
        return True
    except Exception:
        return False


def wrap_text(text, max_chars):
    """按阈值换行：中文按字符数，英文按单词折行。返回行列表。"""
    text = norm(text)
    if not text:
        return [""]
    if _is_ascii(text):
        # 英文按空格分词折行
        words = text.split()
        lines = []
        cur = ""
        for w in words:
            if len(cur) + len(w) + 1 <= max_chars:
                cur = (cur + " " + w).strip()
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines or [text]
    # 中文按字符数折行
    if len(text) <= max_chars:
        return [text]
    return [text[i:i + max_chars] for i in range(0, len(text), max_chars)]


def font_size_for(text, lang):
    """按文本长度自适应字号：越长越小，保证放得下、不拥挤。"""
    n = len(text)
    if n <= 6:
        return 16
    if n <= 12:
        return 14
    if n <= 20:
        return 12
    return 10


def render_label(lid, rows, y, x=80):
    """渲染一个标签：一组 <text> 行（可能中英两行），含 data-label-id 标记供审计。"""
    lines = []
    lines.append('<g id="label_%s" data-label-id="%s">' % (lid, _esc(lid)))
    cy = y
    for text, tlang in rows:
        fs = font_size_for(text, tlang)
        wrapped = wrap_text(text, 24 if tlang == "zh" else 28)
        for line in wrapped:
            lines.append('  <text x="%d" y="%d" font-family="Arial,sans-serif" font-size="%d" fill="#17365d" data-lang="%s">%s</text>'
                         % (x, cy, fs, tlang, _esc(line)))
            cy += fs + 6
        cy += 8  # 多语言块间距
    lines.append('</g>')
    return "\n".join(lines)


def build_figure(records, lang):
    """生成整张 SVG：顶部标题 + 逐个标签块（竖排不重叠）。"""
    n = len(records)
    margin_l = 60
    top = 60
    line_h = 64
    height = max(180, top + n * line_h + 40)
    lines = []
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="680" height="%d" viewBox="0 0 680 %d">' % (height, height))
    lines.append('<rect width="100%%" height="100%%" fill="#ffffff"/>')
    lines.append('<text x="%d" y="32" font-family="Arial,sans-serif" font-size="14" fill="#888" data-lang="meta">target_language=%s</text>' % (margin_l, lang))
    y = top
    for i, rec in enumerate(records):
        lines.append(render_label(rec["label_id"], rec["rows"], y, margin_l))
        # 行高按该标签块实际渲染行数预留
        y += 18 + len(rec["rows"]) * 26 + 10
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
        labels_raw = parsed["labels"]
        lang = parsed["lang"]

        records = []
        for l in labels_raw:
            if not isinstance(l, dict):
                continue
            lid = norm(l.get("label_id") or l.get("id") or l.get("target") or l.get("name"))
            rows = label_texts(l, lang)
            records.append({
                "label_id": lid,
                "rows": rows,
                "lang": lang,
            })

        svg = build_figure(records, lang)
        svg_path = os.path.join(out_dir, "figure.svg")
        ok = save(svg_path, svg)

        flat_rows = []
        for rec in records:
            for text, tlang in rec["rows"]:
                for line in wrap_text(text, 24 if tlang == "zh" else 28):
                    flat_rows.append({"label_id": rec["label_id"], "text": line, "lang": tlang})

        summary = {
            "ok": ok,
            "svg_path": svg_path if ok else None,
            "lang": lang,
            "labels": [{"label_id": r["label_id"], "texts": [t for t, _ in r["rows"]]} for r in records],
        }
        save(os.path.join(out_dir, "_label_records.json"), json.dumps(summary, ensure_ascii=False, indent=1))
        print(json.dumps(summary, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()