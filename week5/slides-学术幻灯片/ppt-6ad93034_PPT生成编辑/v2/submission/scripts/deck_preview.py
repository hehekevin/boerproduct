#!/usr/bin/env python3
"""deck_preview.py — 纯标准库 SVG 预览：把每页渲染成一个 .svg 文本文件（可进提交包、可 diff）。

不依赖 LibreOffice / PowerPoint / PyMuPDF：
  读 pptx → deck_build.resolve_parts（占位符几何继承 / 母版装饰 / 主题色）→ 逐形状输出
  矩形（填充/装饰条）、文字（按有效宽度贪心折行、对齐、颜色、加粗、字号）、
  图片占位框（标出 image part）、表格（网格 + 单元格文字）。

用法: deck_preview.py deck.pptx [--outdir previews] [--log render_log.json] [--scale 1280]
输出: outdir/slide-1.svg … + render_log.json（status="svg_only"、每页形状数/字符数/溢出告警）
退出码恒 0；标准输出为 JSON 摘要。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import deck_build as K  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FONT_STACK = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC','Segoe UI',Arial,sans-serif"


def xesc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _wrap(text, box_w_in, size_pt):
    """按 em 宽贪心折行（与 deck_build.measure_lines 同口径的逐字符近似）。"""
    limit = max(20.0, box_w_in * 72.0)
    out = []
    for raw in str(text).split("\n"):
        if not raw:
            out.append("")
            continue
        cur, w = "", 0.0
        for ch in raw:
            cw = K.text_em_width(ch, size_pt)
            if w + cw > limit and cur:
                out.append(cur)
                cur, w = "", 0.0
            cur += ch
            w += cw
        if cur:
            out.append(cur)
    return out or [""]


class Canvas(object):
    def __init__(self, slide_w, slide_h, width_px=1280):
        self.sw, self.sh = slide_w, slide_h
        self.W = int(width_px)
        self.H = int(round(width_px * slide_h / float(slide_w)))
        self.k = self.W / float(slide_w)          # px per inch
        self.items = []

    def px(self, v):
        return round(v * self.k, 2)

    def rect(self, x, y, w, h, fill=None, stroke=None, rx=0, opacity=None):
        attrs = ['x="%s"' % self.px(x), 'y="%s"' % self.px(y),
                 'width="%s"' % self.px(max(0.01, w)), 'height="%s"' % self.px(max(0.01, h))]
        if rx:
            attrs.append('rx="%s"' % self.px(rx))
        attrs.append('fill="%s"' % (("#" + fill) if fill else "none"))
        if stroke:
            attrs.append('stroke="#%s" stroke-width="1"' % stroke)
        if opacity is not None:
            attrs.append('opacity="%s"' % opacity)
        self.items.append("<rect %s/>" % " ".join(attrs))

    def text(self, x, y, s, size_pt, color="1F2937", bold=False, anchor="start", italic=False):
        if not s:
            return
        fs = size_pt * (self.k / 72.0) * 1.0     # pt*px-per-pt（1in=72pt → k px/in）
        attrs = ['x="%s"' % self.px(x), 'y="%s"' % self.px(y), 'font-size="%.2f"' % fs,
                 'fill="#%s"' % color, 'font-family="%s"' % FONT_STACK, 'text-anchor="%s"' % anchor]
        if bold:
            attrs.append('font-weight="700"')
        if italic:
            attrs.append('font-style="italic"')
        self.items.append("<text %s>%s</text>" % (" ".join(attrs), xesc(s)))

    def svg(self, title):
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n'
                '<title>%s</title>\n'
                '<rect x="0" y="0" width="%d" height="%d" fill="#FFFFFF"/>\n%s\n</svg>\n'
                % (self.W, self.H, self.W, self.H, xesc(title), self.W, self.H, "\n".join(self.items)))


def _color(spec, theme, default="1F2937"):
    if isinstance(spec, dict):
        return K._resolve_color(spec, theme, default) or default
    if isinstance(spec, str) and len(spec) == 6 and all(c in "0123456789ABCDEFabcdef" for c in spec):
        return spec.upper()
    if isinstance(default, str) and len(default) == 6 and all(c in "0123456789ABCDEFabcdef" for c in default):
        return default.upper()
    return "1F2937"


def _para_lines(paras, sh, box_w_in):
    """把段落拆成 [(text, size, color, bold, align, bullet, space_after)] 的行。"""
    out = []
    default_sz = float(sh.get("default_sz") or 18.0)
    for p in paras:
        txt = p.get("text") or ""
        if not txt.strip():
            continue
        runs = p.get("runs") or []
        szs = [r.get("sz") for r in runs if r.get("sz")]
        sz = float(max(szs)) if szs else default_sz
        color = None
        for r in runs:
            if r.get("color"):
                color = r["color"]
                break
        bold = any(r.get("b") for r in runs) or bool(sh.get("default_bold"))
        lvl = int(p.get("level") or 0)
        eff_w = max(0.3, box_w_in - 0.14 * lvl)
        for ln in _wrap(txt, eff_w, sz):
            out.append({"text": ln, "size": sz, "color": color, "bold": bold,
                        "align": p.get("align") or sh.get("default_align") or "l",
                        "bullet": bool(p.get("bullet")) and ln is not None,
                        "space_after": p.get("space_after") or 0.0, "level": lvl,
                        "first": txt.startswith(ln[:6]) if ln else False})
        if out:
            out[-1]["space_after"] = (p.get("space_after") or 0.0) or K.PARA_SPACING_PT
    return out


def _draw_text(cv, sh, theme, box, warnings, name):
    g = box
    ins = sh.get("insets") or {"l": 0.1, "t": 0.05, "r": 0.1, "b": 0.05}
    ew, eh = K.eff_box(g["w"], g["h"], (ins.get("l", 0.1), ins.get("t", 0.05),
                                        ins.get("r", 0.1), ins.get("b", 0.05)))
    lines = _para_lines(sh.get("paras") or [], sh, ew)
    if not lines:
        return 0
    total_h = sum(l["size"] * K.LINE_SPACING + (l["space_after"] if l is not lines[-1] else 0)
                  for l in lines) / 72.0
    if total_h > eh * 1.02:
        warnings.append({"issue": "preview_text_overflow", "name": name,
                         "lines": len(lines), "need_in": round(total_h, 2), "avail_in": round(eh, 2)})
    anchor = sh.get("anchor") or "t"
    y = g["y"] + ins.get("t", 0.05)
    if anchor in ("b", "ctr"):
        free = eh - total_h
        y += max(0.0, free) if anchor == "b" else max(0.0, free / 2.0)
    for i, l in enumerate(lines):
        lh = l["size"] * K.LINE_SPACING / 72.0
        base_y = y + (l["size"] * 0.86) / 72.0
        col = _color(l["color"], theme, _color(sh.get("default_color"), theme, "1F2937"))
        al = l["align"]
        ind = 0.22 * l["level"]
        tx = g["x"] + ins.get("l", 0.1) + ind
        tw = ew - ind
        if l["bullet"]:
            cv.text(tx, base_y, "•", l["size"], color=col, bold=False)
            tx += l["size"] / 72.0 * 0.9
            tw -= l["size"] / 72.0 * 0.9
        if al == "ctr":
            cv.text(tx + tw / 2.0, base_y, l["text"], l["size"], color=col, bold=l["bold"], anchor="middle")
        elif al == "r":
            cv.text(tx + tw, base_y, l["text"], l["size"], color=col, bold=l["bold"], anchor="end")
        else:
            cv.text(tx, base_y, l["text"], l["size"], color=col, bold=l["bold"])
        y += lh + (l["space_after"] / 72.0 if i < len(lines) - 1 else 0.0)
    return len(lines)


def _draw_decor(cv, decors, theme):
    n = 0
    for d in decors:
        s = d["shape"]
        g = s.get("geom")
        if not g:
            continue
        fill = s.get("fill")
        if isinstance(fill, dict):
            cv.rect(g["x"], g["y"], g["w"], g["h"], fill=_color(fill, theme, "1D4ED8"))
            n += 1
        elif isinstance(fill, str) and fill != "none" and len(fill) == 6:
            cv.rect(g["x"], g["y"], g["w"], g["h"], fill=fill.upper())
            n += 1
        txt = (s.get("text") or "").strip()
        if txt and s.get("paras"):
            full = {"paras": s["paras"], "default_sz": 9.0, "default_color": s.get("fill") or "1D4ED8",
                    "default_bold": False, "default_align": "l", "insets": {"l": 0, "t": 0, "r": 0, "b": 0},
                    "anchor": "ctr"}
            _draw_text(cv, full, theme, g, [], "decor")
            n += 1
    return n


def preview(deck_path, outdir, width_px=1280, log_path=None):
    res = K.resolve_package(deck_path)
    theme = res["theme"]
    sw, sh_ = res["slide_w"], res["slide_h"]
    os.makedirs(outdir, exist_ok=True)
    log = {"tool": "stdlib-svg", "status": "svg_only", "deck": deck_path,
           "note": "SVG 为几何/文字近似预览（同口径折行与继承几何），未调用 LibreOffice/PowerPoint 渲染；"
                   "最终版式以 PowerPoint/WPS 打开为准。字体栈: %s" % FONT_STACK,
           "slide_size_in": [round(sw, 3), round(sh_, 3)], "files": [], "slides": [], "warnings": []}
    for idx, sl in enumerate(res["slides"], start=1):
        cv = Canvas(sw, sh_, width_px)
        warns = []
        n_decor = _draw_decor(cv, sl.get("template_shapes") or [], theme)
        n_text = 0
        chars = 0
        for s in sl["shapes"]:
            g = s.get("geom") or {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1}
            kind = s.get("kind")
            if kind == "pic":
                cv.rect(g["x"], g["y"], g["w"], g["h"], fill="E8EEF9", stroke="1D4ED8")
                label = "图片: %s" % (s.get("image_part") or "(image part)")
                cv.text(g["x"] + g["w"] / 2.0, g["y"] + g["h"] / 2.0, label, 10,
                        color="1D4ED8", anchor="middle")
                chars += len(label)
            elif kind == "table":
                rows = s.get("rows") or []
                nr, nc = max(1, len(rows)), max(1, max((len(r) for r in rows), default=1))
                rh = g["h"] / nr
                cw_ = g["w"] / nc
                for ri, row in enumerate(rows):
                    for ci in range(nc):
                        val = str(row[ci]) if ci < len(row) else ""
                        cv.rect(g["x"] + ci * cw_, g["y"] + ri * rh, cw_, rh,
                                fill="EEF3FB" if ri == 0 else "FFFFFF", stroke="B9C7DB")
                        cv.text(g["x"] + ci * cw_ + 0.06, g["y"] + ri * rh + rh / 2.0 + 0.06,
                                val[:40], 10.5, color="1F2937", bold=(ri == 0))
                        chars += len(val)
            elif kind == "sp":
                if isinstance(s.get("fill"), dict):
                    cv.rect(g["x"], g["y"], g["w"], g["h"], fill=_color(s["fill"], theme, "1D4ED8"))
                if (s.get("text") or "").strip():
                    name = (s.get("name") or "").lower()
                    if name == "pageno":
                        cv.text(g["x"] + g["w"], g["y"] + g["h"] * 0.7, (s.get("text") or "").strip(),
                                9, color="8A8F98", anchor="end")
                    else:
                        n_text += _draw_text(cv, s, theme, g, warns, s.get("name") or "")
                    chars += len(s.get("text") or "")
        title = ""
        for s in sl["shapes"]:
            if (s.get("name") or "").lower() == "title" or (
                    isinstance(s.get("ph"), dict) and (s["ph"].get("type") or "") in ("title", "ctrTitle")):
                title = (s.get("text") or "").strip().replace("\n", " ")
                break
        fname = "slide-%d.svg" % idx
        fpath = os.path.join(outdir, fname)
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(cv.svg("第 %d 页 · %s" % (idx, title or "（无标题）")))
        log["files"].append(fname)
        log["slides"].append({"no": idx, "file": fname, "layout": sl.get("layout_name"),
                              "title": title, "shapes": len(sl["shapes"]), "decor_shapes": n_decor,
                              "text_shapes": n_text, "chars": chars, "svg_bytes": os.path.getsize(fpath),
                              "inheritance": "placeholder" if sl.get("used_placeholders") else "explicit",
                              "warnings": warns})
        for w in warns:
            log["warnings"].append({"slide": idx, **w})
    log["ok"] = True
    log["slides_rendered"] = len(log["slides"])
    log["warnings_total"] = len(log["warnings"])
    lp = log_path or os.path.join(outdir, "render_log.json")
    with open(lp, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    log["log"] = lp
    return log


def main(argv=None):
    ap = argparse.ArgumentParser(description="PPTX → 每页 SVG 文本预览（纯标准库）")
    ap.add_argument("deck")
    ap.add_argument("--outdir", default="previews")
    ap.add_argument("--log", default=None)
    ap.add_argument("--scale", type=int, default=1280)
    args = ap.parse_args(argv)
    try:
        if not os.path.exists(args.deck):
            print(json.dumps({"ok": False, "error": "deck_not_found: %s" % args.deck}, ensure_ascii=False))
            return 0
        log = preview(args.deck, args.outdir, args.scale, args.log)
        brief = {"ok": True, "status": log["status"], "outdir": args.outdir,
                 "slides": log["slides_rendered"], "files": log["files"],
                 "warnings": log["warnings_total"], "log": log["log"]}
        print(json.dumps(brief, ensure_ascii=False))
        for w in log["warnings"]:
            print("  warn:", json.dumps(w, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        sys.exit(0)
