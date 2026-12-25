#!/usr/bin/env python3
"""deck_build.py — 纯标准库 OOXML 构建器：deck.json（+模板）→ deck.pptx。

核心能力（零第三方依赖，仅 zipfile + xml）：
  1. 模板克隆：以既有 .pptx 为模板，保留其 slideMaster / slideLayout / theme /
     notesMaster / 字体配色 原字节不动，只追加新页并更新 presentation.xml、
     presentation.xml.rels、[Content_Types].xml 三处索引。
  2. 占位符继承：新页的标题/副标题/正文/两栏直接写 <p:ph type idx> 引用版式
     占位符（不带 xfrm 与字号），位置、字号、配色、项目符号沿用母版/版式；
     版式没有可用占位符时退回显式文本框，并用解析出的主题配色与字体。
  3. 版面预算：按盒子有效宽高估算行数，正文沿字号阶梯 [18,16,14,12,11,10]
     收缩，标题超 2 行降到 24pt；备注做三段校验（长度/不复述正文）。
  4. 最小自建模板：不给模板时内置一套商务蓝 16:9 模板（母版+6 版式+主题），
     走同一套克隆路径，保证独立产物也能被 PowerPoint/WPS 打开与预览。
  5. 统一异常兜底：内容级失败不抛 traceback、退出码恒 0，结论写 JSON。

对外 API（deck_edit / deck_verify / deck_preview / ablate_compare 复用）：
  load_parts, write_package, build_model, resolve_package, resolve_parts,
  template_fingerprint, pick_layout, budget_slide, check_notes, measure_lines,
  eff_box, png_size, jpg_size, minimal_template_parts, build_slide_into,
  append_to_presentation, rels_path, parse_rels, resolve_target

CLI:
  python3 deck_build.py deck.json out.pptx [--template tpl.pptx] [--log layout_log.json]
                          [--ablate template,budget,notes_gate]
  （--ablate template 在命令行等价于不给 --template；budget 关闭字号阶梯收缩；
    notes_gate 关闭备注校验告警。）
"""
import argparse
import copy
import hashlib
import io
import json
import math
import os
import posixpath
import re
import shutil
import sys
import time
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"

RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
REL_TYPES = {
    "slide": RT + "slide", "slideLayout": RT + "slideLayout", "slideMaster": RT + "slideMaster",
    "theme": RT + "theme", "notesSlide": RT + "notesSlide", "notesMaster": RT + "notesMaster",
    "image": RT + "image",
    "officeDocument": RT + "officeDocument",
}
CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_NOTES = "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"
CT_PRES = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
CT_MASTER = "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"
CT_LAYOUT = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
CT_NOTESMASTER = "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"
CT_THEME = "application/vnd.openxmlformats-officedocument.theme+xml"
CT_RELS = "application/vnd.openxmlformats-package.relationships+xml"

EMU_IN = 914400.0
DEFAULT_W_IN, DEFAULT_H_IN = 13.3333, 7.5

# 正文盒有效宽高（英寸）与字号阶梯
LADDER = [18.0, 16.0, 14.0, 12.0, 11.0, 10.0]
MIN_FLOOR = 10.0
LINE_SPACING = 1.32
PARA_SPACING_PT = 6.0

_CJK = re.compile(r"[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF\u3000-\u303F]")


# =========================================================================== #
# 一、版面预算与备注校验
# =========================================================================== #
def text_em_width(text, font_pt):
    cjk = len(_CJK.findall(text))
    latin = len(text) - cjk
    return cjk * font_pt * 1.0 + latin * font_pt * 0.55


def measure_lines(text, box_width_in, font_pt):
    box_pt = max(1.0, box_width_in * 72.0)
    w = text_em_width(text, font_pt)
    if w <= 0:
        return 1
    return max(1, int(math.ceil(w / box_pt)))


def eff_box(w, h, insets):
    """减去内边距后的有效宽高（英寸）。insets = (l, t, r, b) 英寸。"""
    l, t, r, b = insets
    return max(0.2, w - l - r), max(0.2, h - t - b)


def budget_slide(paras, eff_w, eff_h, base_pt=18.0, ladder=None, floor=MIN_FLOOR):
    """paras: list[str]（每条一个要点）。沿阶梯从 base_pt 往下找能放下的字号。"""
    ladder = ladder or LADDER
    sizes = sorted(set([float(base_pt)] + [s for s in ladder if s < float(base_pt)]), reverse=True)
    best = None
    for fs in sizes:
        if fs < floor:
            break
        total_lines = sum(measure_lines(t, eff_w, fs) for t in paras)
        need = total_lines * fs * LINE_SPACING + max(0, len(paras) - 1) * PARA_SPACING_PT
        avail = eff_h * 72.0
        fits = need <= avail
        best = {"font_pt": fs, "fits": fits, "lines_total": total_lines,
                "height_needed_pt": round(need, 1), "height_avail_pt": round(avail, 1),
                "action": ("ok" if fs == float(base_pt) else "shrunk") if fits else "trim"}
        if fits:
            break
    if best is None:
        fs = floor
        total_lines = sum(measure_lines(t, eff_w, fs) for t in paras)
        need = total_lines * fs * LINE_SPACING + max(0, len(paras) - 1) * PARA_SPACING_PT
        best = {"font_pt": fs, "fits": False, "lines_total": total_lines,
                "height_needed_pt": round(need, 1), "height_avail_pt": round(eff_h * 72.0, 1),
                "action": "trim"}
    return best


def budget_title(title, eff_w, font_pt, max_lines=2):
    lines = measure_lines(title, eff_w, font_pt)
    return {"lines": lines, "fits": lines <= max_lines}


def check_notes(notes, body_text):
    """备注必须存在、有实质内容、且不是页面正文的复述。"""
    notes = (notes or "").strip()
    if not notes:
        return {"ok": False, "reason": "notes_missing"}
    if len(notes) < 24:
        return {"ok": False, "reason": "notes_too_short", "len": len(notes)}
    if len(notes) > 800:
        return {"ok": False, "reason": "notes_too_long", "len": len(notes)}
    body = re.sub(r"\s+", "", body_text or "")
    nn = re.sub(r"\s+", "", notes)
    if body and nn[: len(body)] == body:
        return {"ok": False, "reason": "notes_duplicate_body"}
    inter = set(body) & set(nn)
    ratio = len(inter) / max(1, len(set(body) | set(nn)))
    if body and ratio > 0.85:
        return {"ok": False, "reason": "notes_near_duplicate", "jaccard": round(ratio, 2)}
    return {"ok": True, "len": len(notes)}


# =========================================================================== #
# 二、XML 片段工具（生成幻灯片零件）
# =========================================================================== #
def esc(s):
    return escape(str(s), {'"': "&quot;"})


def emu(inches):
    return int(round(float(inches) * EMU_IN))


def r_xml(text, size=None, bold=False, italic=False, color=None, scheme=None,
          font_latin=None, font_ea=None):
    attrs = ' lang="zh-CN" altLang="en-US" dirty="0"'
    if size:
        attrs += ' sz="%d"' % int(round(float(size) * 100))
    if bold:
        attrs += ' b="1"'
    if italic:
        attrs += ' i="1"'
    inner = ""
    if scheme:
        inner += '<a:solidFill><a:schemeClr val="%s"/></a:solidFill>' % esc(scheme)
    elif color:
        inner += '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % esc(color)
    if font_latin:
        inner += '<a:latin typeface="%s"/>' % esc(font_latin)
    if font_ea:
        inner += '<a:ea typeface="%s"/>' % esc(font_ea)
    rpr = ("<a:rPr%s>%s</a:rPr>" % (attrs, inner)) if inner else ("<a:rPr%s/>" % attrs)
    return "<a:r>%s<a:t>%s</a:t></a:r>" % (rpr, esc(text))


def p_xml(text, size=None, bullet=False, bold=False, italic=False, color=None, scheme=None,
          font_latin=None, font_ea=None, align=None, space_after=None, level=0, marL=None):
    ppr_attrs = ""
    if align:
        ppr_attrs += ' algn="%s"' % align
    if level:
        ppr_attrs += ' lvl="%d"' % level
    if bullet:
        ppr_attrs += ' marL="%d" indent="%d"' % (int(marL or 228600), -int(marL or 228600))
    inner = ""
    if space_after is not None:
        inner += '<a:spcAft><a:spcPts val="%d"/></a:spcAft>' % int(space_after * 100)
    if bullet:
        inner += '<a:buFont typeface="Arial"/><a:buChar char="\u2022"/>'
    else:
        inner += "<a:buNone/>"
    ppr = "<a:pPr%s>%s</a:pPr>" % (ppr_attrs, inner)
    if not text:
        return "<a:p>%s<a:endParaRPr lang=\"zh-CN\"/></a:p>" % ppr
    return "<a:p>%s%s</a:p>" % (ppr, r_xml(text, size, bold, italic, color, scheme, font_latin, font_ea))


def txbox_xml(sid, name, x, y, w, h, paras, wrap="square", anchor="t",
              insets=(0.05, 0.03, 0.05, 0.03), fill=None):
    l, t, r, b = insets
    fill_xml = ('<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % esc(fill)) if fill else "<a:noFill/>"
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>%s</p:spPr>'
        '<p:txBody><a:bodyPr wrap="%s" lIns="%d" tIns="%d" rIns="%d" bIns="%d" anchor="%s"><a:noAutofit/></a:bodyPr>'
        '<a:lstStyle/>%s</p:txBody></p:sp>'
        % (sid, esc(name), emu(x), emu(y), emu(w), emu(h), fill_xml, wrap,
           emu(l), emu(t), emu(r), emu(b), anchor, "".join(paras))
    )


def ph_xml(sid, name, ph_type, ph_idx, paras):
    idx_attr = (' idx="%s"' % esc(ph_idx)) if ph_idx not in (None, "") else ""
    type_attr = (' type="%s"' % esc(ph_type)) if ph_type else ""
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr><p:ph%s%s/></p:nvPr></p:nvSpPr><p:spPr/>'
        '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
        % (sid, esc(name), type_attr, idx_attr, "".join(paras))
    )


def pic_xml(sid, name, rel_id, x, y, w, h, descr=""):
    return (
        '<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s" descr="%s"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
        % (sid, esc(name), esc(descr), esc(rel_id), emu(x), emu(y), emu(w), emu(h))
    )


def table_xml(sid, name, rows, x, y, w, h, size=13.0, scheme="tx1", font_latin=None, font_ea=None):
    nrows = max(1, len(rows))
    ncols = max(1, max(len(r) for r in rows)) if rows else 1
    col_w = emu(w / ncols)
    row_h = max(274320, emu(h / nrows))
    grid = "".join('<a:gridCol w="%d"/>' % col_w for _ in range(ncols))
    trs = []
    for ri, row in enumerate(rows):
        tcs = []
        for ci in range(ncols):
            val = str(row[ci]) if ci < len(row) else ""
            para = p_xml(val, size, bold=(ri == 0), scheme=scheme, font_latin=font_latin,
                         font_ea=font_ea, space_after=0)
            tcs.append('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>%s</a:txBody>'
                       '<a:tcPr marL="45720" marR="45720" marT="27432" marB="27432"/></a:tc>' % para)
        trs.append('<a:tr h="%d">%s</a:tr>' % (row_h, "".join(tcs)))
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="%s"/><p:cNvGraphicFramePr/>'
        '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></p:xfrm>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        '<a:tbl><a:tblPr firstRow="1"/><a:tblGrid>%s</a:tblGrid>%s</a:tbl></a:graphicData>'
        '</a:graphic></p:graphicFrame>'
        % (sid, esc(name), emu(x), emu(y), emu(w), emu(h), grid, "".join(trs))
    )


def slide_xml(shapes):
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>%s'
        '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
        % (NS_A, NS_R, NS_P, shapes)
    )


def notes_xml(text):
    lines = [x for x in str(text or "").replace("\r\n", "\n").split("\n")] or [""]
    paras = "".join(
        '<a:p><a:r><a:rPr lang="zh-CN" altLang="en-US" dirty="0"/><a:t>%s</a:t></a:r></a:p>' % esc(ln)
        for ln in lines)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>'
        '%s'
        '</p:txBody></p:sp></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
        % (NS_A, NS_R, NS_P, paras)
    )


def png_size(path):
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    except Exception:
        pass
    return None


def jpg_size(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
        i = 2
        while i < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h = int.from_bytes(data[i + 5:i + 7], "big")
                w = int.from_bytes(data[i + 7:i + 9], "big")
                return w, h
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seglen = int.from_bytes(data[i + 2:i + 4], "big")
            i += 2 + max(2, seglen)
    except Exception:
        pass
    return None


def contain_fit(iw, ih, box_w, box_h):
    """等比缩放到盒子内，返回 (w_in, h_in)（默认按 96 dpi 把像素换算为英寸）。"""
    iw_in, ih_in = max(iw / 96.0, 0.01), max(ih / 96.0, 0.01)
    scale = min(box_w / iw_in, box_h / ih_in)
    return iw_in * scale, ih_in * scale


# =========================================================================== #
# 三、包级工具：读写 zip、rels、Content_Types、路径解析
# =========================================================================== #
def load_parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}


def write_package(parts, out_path):
    order = ["[Content_Types].xml", "_rels/.rels"]
    names = [n for n in order if n in parts] + sorted(n for n in parts if n not in order)
    tmp = out_path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(n, parts[n])
    os.replace(tmp, out_path)
    return out_path


def rels_path(part):
    if not part:
        return "_rels/.rels"
    d, fn = posixpath.split(part)
    return (d + "/_rels/" + fn + ".rels") if d else ("_rels/" + fn + ".rels")


def parse_rels(parts, part):
    data = parts.get(rels_path(part))
    out = {}
    if not data:
        return out
    try:
        root = ET.fromstring(data)
    except Exception:
        return out
    for rel in root:
        if rel.tag.split("}")[-1] != "Relationship":
            continue
        out[rel.get("Id")] = {"type": rel.get("Type") or "", "target": rel.get("Target") or "",
                              "mode": rel.get("TargetMode") or ""}
    return out


def resolve_target(part, target):
    if target.startswith("/"):
        return target.lstrip("/")
    base = posixpath.dirname(part)
    return posixpath.normpath(posixpath.join(base, target))


def rels_xml(rels):
    decl = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    items = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (esc(i), esc(t), esc(g))
                    for i, t, g in rels)
    return (decl + '<Relationships xmlns="%s">%s</Relationships>' % (NS_REL, items)).encode("utf-8")


def _max_rid(parts, part):
    txt = parts.get(rels_path(part), b"").decode("utf-8", errors="replace")
    nums = [int(x) for x in re.findall(r'Id="rId(\d+)"', txt)]
    return max(nums) if nums else 0


def add_relationships(parts, part, new_rels):
    """new_rels: [(type, target_relative)] → 追加到该部件 rels，返回所用 rId 列表。"""
    rp = rels_path(part)
    txt = parts.get(rp, b"").decode("utf-8", errors="replace")
    if not txt:
        txt = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="%s"></Relationships>' % NS_REL)
    n = _max_rid(parts, part)
    ids = []
    add = []
    for typ, target in new_rels:
        n += 1
        rid = "rId%d" % n
        ids.append(rid)
        add.append('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, esc(typ), esc(target)))
    txt = txt.replace("</Relationships>", "".join(add) + "</Relationships>", 1)
    parts[rp] = txt.encode("utf-8")
    return ids


def _ct_text(parts):
    return parts.get("[Content_Types].xml", b"").decode("utf-8", errors="replace")


def ensure_content_types(parts, overrides=(), defaults=()):
    """overrides: [("/ppt/slides/slide1.xml", CT_SLIDE)]; defaults: [("png","image/png")]"""
    txt = _ct_text(parts)
    if not txt:
        txt = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Types xmlns="%s">%s</Types>' % (NS_CT, '%s'))
    add = []
    for part_name, ct in overrides:
        pn = "/" + part_name.lstrip("/")
        if ('PartName="%s"' % pn) not in txt:
            add.append('<Override PartName="%s" ContentType="%s"/>' % (pn, ct))
    for ext, ct in defaults:
        if not re.search(r'<Default[^>]*Extension="%s"' % re.escape(ext), txt, re.I):
            add.append('<Default Extension="%s" ContentType="%s"/>' % (ext, ct))
    if add:
        txt = txt.replace("</Types>", "".join(add) + "</Types>", 1)
        parts["[Content_Types].xml"] = txt.encode("utf-8")
    return add


def _max_num_part(parts, pattern):
    nums = [int(m.group(1)) for n in parts for m in [re.match(pattern, n)] if m]
    return max(nums) if nums else 0


# =========================================================================== #
# 四、内置最小模板（商务蓝 16:9；无外部模板时走同一克隆路径）
# =========================================================================== #
def _theme_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<a:theme xmlns:a="%s" name="Business Blue"><a:themeElements>'
        '<a:clrScheme name="BusinessBlue">'
        '<a:dk1><a:srgbClr val="1F2937"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="111827"/></a:dk2><a:lt2><a:srgbClr val="F3F4F6"/></a:lt2>'
        '<a:accent1><a:srgbClr val="1D4ED8"/></a:accent1><a:accent2><a:srgbClr val="2563EB"/></a:accent2>'
        '<a:accent3><a:srgbClr val="3B82F6"/></a:accent3><a:accent4><a:srgbClr val="60A5FA"/></a:accent4>'
        '<a:accent5><a:srgbClr val="93C5FD"/></a:accent5><a:accent6><a:srgbClr val="BFD7FD"/></a:accent6>'
        '<a:hlink><a:srgbClr val="1D4ED8"/></a:hlink><a:folHlink><a:srgbClr val="1E40AF"/></a:folHlink>'
        '</a:clrScheme>'
        '<a:fontScheme name="BusinessBlue"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
        '<a:fmtScheme name="BusinessBlue"><a:fillStyleLst>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
        '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
        '</a:fmtScheme></a:themeElements></a:theme>' % NS_A
    )


def _grp_head():
    return ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')


def _lvl_style(sz, bold=False, scheme="tx1", align=None):
    al = (' algn="%s"' % align) if align else ""
    b = ' b="1"' if bold else ""
    return ('<a:lvl1pPr%s><a:defRPr sz="%d"%s><a:solidFill><a:schemeClr val="%s"/></a:solidFill>'
            '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr>' % (al, int(sz * 100), b, scheme))


def _ph_shape_xml(sid, name, ph_attr, geom, align=None):
    x, y, w, h = geom
    lst = ('<a:lstStyle>%s</a:lstStyle>' % _lvl_style(18, False, "tx1", align)) if align else "<a:lstStyle/>"
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr>%s</p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/>%s<a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>'
        % (sid, esc(name), ph_attr, emu(x), emu(y), emu(w), emu(h), lst)
    )


def _deco_bar_xml(sid):
    # 母版装饰：左侧竖条（accent1）+ 右下页脚文字，用于证明模板母版被保留并被预览解析
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="Decor Bar"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-CN"/></a:p></p:txBody></p:sp>'
        % (sid, emu(0.18), emu(7.5))
    )


def _deco_footer_xml(sid):
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="Decor Footer"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        '<p:txBody><a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
        '<a:p><a:r><a:rPr lang="zh-CN" sz="900" dirty="0"><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:rPr>'
        '<a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>'
        % (sid, emu(0.45), emu(7.05), emu(4.5), emu(0.3), esc("\u6bb5\u7ad9\u6a21\u677f \u00b7 \u5b66\u672f\u6c47\u62a5"))
    )


def _layout_xml(ltype, name, phs):
    body = "".join(phs)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="%s" preserve="1">'
        '<p:cSld name="%s">%s%s</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
        % (NS_A, NS_R, NS_P, ltype, esc(name), _grp_head(), body)
    )


def _master_xml(layout_count):
    tx = (
        '<p:txStyles>'
        '<p:titleStyle><a:lvl1pPr><a:defRPr sz="3000" b="1"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        '<a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/></a:defRPr></a:lvl1pPr></p:titleStyle>'
        '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:bodyStyle>'
        '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:otherStyle>'
        '</p:txStyles>'
    )
    m_phs = (_ph_shape_xml(2, "Master Title", '<p:ph type="title"/>', (0.7, 0.4, 11.9, 1.0))
             + _ph_shape_xml(3, "Master Body", '<p:ph idx="1"/>', (0.7, 1.55, 11.9, 5.2)))
    ids = "".join('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483649 + i, i + 1)
                  for i in range(layout_count))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld name="Main">%s'
        '%s%s%s</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
        'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst>%s</p:sldMaster>'
        % (NS_A, NS_R, NS_P, _grp_head(), m_phs, _deco_bar_xml(4), _deco_footer_xml(5), ids, tx)
    )


def _notes_master_xml():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld>%s</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
        'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:notesStyle><a:lvl1pPr><a:defRPr sz="1200"/></a:lvl1pPr></p:notesStyle></p:notesMaster>'
        % (NS_A, NS_R, NS_P, _grp_head())
    )


def minimal_template_parts():
    """内置最小模板：presentation + 1 母版 + 6 版式 + 主题 + notesMaster（无幻灯片）。"""
    parts = {}
    parts["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="%s">'
        '<Default Extension="rels" ContentType="%s"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpg" ContentType="image/jpeg"/>'
        '<Default Extension="jpeg" ContentType="image/jpeg"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="%s"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="%s"/>'
        '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="%s"/>'
        '%s'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="%s"/>'
        '</Types>' % (NS_CT, CT_RELS, CT_PRES, CT_MASTER, CT_NOTESMASTER,
                      "".join('<Override PartName="/ppt/slideLayouts/slideLayout%d.xml" ContentType="%s"/>'
                              % (i, CT_LAYOUT) for i in range(1, 7)), CT_THEME)
    ).encode("utf-8")
    parts["_rels/.rels"] = rels_xml([("rId1", REL_TYPES["officeDocument"], "ppt/presentation.xml")])
    parts["ppt/presentation.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
        '<p:sldIdLst/><p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        % (NS_A, NS_R, NS_P, emu(DEFAULT_W_IN), emu(DEFAULT_H_IN))
    ).encode("utf-8")
    parts["ppt/_rels/presentation.xml.rels"] = rels_xml([
        ("rId1", REL_TYPES["slideMaster"], "slideMasters/slideMaster1.xml"),
        ("rId2", REL_TYPES["notesMaster"], "notesMasters/notesMaster1.xml"),
    ])
    layouts = [
        ("title", "Title Slide", [
            _ph_shape_xml(2, "Title 1", '<p:ph type="ctrTitle"/>', (0.9, 2.0, 11.5, 1.5)),
            _ph_shape_xml(3, "Subtitle 2", '<p:ph type="subTitle" idx="1"/>', (0.9, 3.7, 11.5, 1.2)),
        ]),
        ("obj", "Title and Content", [
            _ph_shape_xml(2, "Title 1", '<p:ph type="title"/>', (0.7, 0.45, 11.9, 1.0)),
            _ph_shape_xml(3, "Content Placeholder 2", '<p:ph idx="1"/>', (0.7, 1.6, 11.9, 5.25)),
        ]),
        ("twoObj", "Two Content", [
            _ph_shape_xml(2, "Title 1", '<p:ph type="title"/>', (0.7, 0.45, 11.9, 1.0)),
            _ph_shape_xml(3, "Content Placeholder 2", '<p:ph idx="1"/>', (0.7, 1.6, 5.85, 5.25)),
            _ph_shape_xml(4, "Content Placeholder 3", '<p:ph idx="2"/>', (6.78, 1.6, 5.85, 5.25)),
        ]),
        ("secHead", "Section Header", [
            _ph_shape_xml(2, "Title 1", '<p:ph type="title"/>', (0.9, 2.6, 11.5, 1.4), align="ctr"),
        ]),
        ("titleOnly", "Title Only", [
            _ph_shape_xml(2, "Title 1", '<p:ph type="title"/>', (0.7, 0.45, 11.9, 1.0)),
        ]),
        ("blank", "Blank", []),
    ]
    for i, (ltype, name, phs) in enumerate(layouts, start=1):
        parts["ppt/slideLayouts/slideLayout%d.xml" % i] = _layout_xml(ltype, name, phs).encode("utf-8")
        parts["ppt/slideLayouts/_rels/slideLayout%d.xml.rels" % i] = rels_xml([
            ("rId1", REL_TYPES["slideMaster"], "../slideMasters/slideMaster1.xml")])
    parts["ppt/slideMasters/slideMaster1.xml"] = _master_xml(len(layouts)).encode("utf-8")
    master_rels = [("rId%d" % i, REL_TYPES["slideLayout"], "../slideLayouts/slideLayout%d.xml" % i)
                   for i in range(1, len(layouts) + 1)]
    master_rels.append(("rId%d" % (len(layouts) + 1), REL_TYPES["theme"], "../theme/theme1.xml"))
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = rels_xml(master_rels)
    parts["ppt/theme/theme1.xml"] = _theme_xml().encode("utf-8")
    parts["ppt/notesMasters/notesMaster1.xml"] = _notes_master_xml().encode("utf-8")
    parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = rels_xml([
        ("rId1", REL_TYPES["theme"], "../theme/theme1.xml")])
    return parts


# =========================================================================== #
# 五、解析：主题 / 占位符 / 形状（deck_verify、deck_preview 共用）
# =========================================================================== #
def local(tag):
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def qn(ns, tag):
    return "{%s}%s" % (ns, tag)


def _read_color(el):
    """从 solidFill/schemeClr 或 srgbClr 读颜色规格 {'srgb':..}|{'scheme':..}；无则 None。"""
    if el is None:
        return None
    for child in el:
        t = local(child.tag)
        if t == "srgbClr":
            return {"srgb": (child.get("val") or "").upper()}
        if t == "schemeClr":
            return {"scheme": child.get("val") or ""}
        if t in ("sysClr",):
            return {"srgb": (child.get("lastClr") or "000000").upper()}
    return None


def _resolve_color(spec, theme, default=None):
    if not spec:
        return default
    if "srgb" in spec:
        return spec["srgb"]
    name = spec.get("scheme")
    if not name:
        return default
    clr_map = theme.get("clr_map") or {}
    key = clr_map.get(name, name)
    return (theme.get("colors") or {}).get(key) or (theme.get("colors") or {}).get(name) or default


def parse_theme(parts, theme_part, clr_map=None):
    root = ET.fromstring(parts[theme_part])
    colors, fonts = {}, {}
    for el in root.iter():
        t = local(el.tag)
        if t == "clrScheme":
            for c in el:
                name = local(c.tag)
                for cc in c:
                    ct = local(cc.tag)
                    if ct == "srgbClr":
                        colors[name] = (cc.get("val") or "").upper()
                    elif ct == "sysClr":
                        colors[name] = (cc.get("lastClr") or "000000").upper()
        elif t == "fontScheme":
            for kind in ("majorFont", "minorFont"):
                f = el.find(qn(NS_A, kind))
                prefix = "major" if kind == "majorFont" else "minor"
                if f is not None:
                    lat = f.find(qn(NS_A, "latin"))
                    ea = f.find(qn(NS_A, "ea"))
                    fonts[prefix + "_latin"] = (lat.get("typeface") if lat is not None else "") or "Arial"
                    fonts[prefix + "_ea"] = (ea.get("typeface") if ea is not None else "") or fonts[prefix + "_latin"]
            break
    fonts.setdefault("major_latin", "Arial")
    fonts.setdefault("major_ea", fonts["major_latin"])
    fonts.setdefault("minor_latin", fonts["major_latin"])
    fonts.setdefault("minor_ea", fonts["major_ea"])
    return {"colors": colors, "fonts": fonts, "clr_map": dict(clr_map or {})}


def _parse_defrpr(el):
    """从 <a:defRPr ...> 读取样式 {sz, b, color}。"""
    out = {}
    if el is None:
        return out
    if el.get("sz"):
        try:
            out["sz"] = float(el.get("sz")) / 100.0
        except ValueError:
            pass
    if el.get("b") in ("1", "true"):
        out["b"] = True
    for child in el:
        if local(child.tag) == "solidFill":
            c = _read_color(child)
            if c:
                out["color"] = c
    return out


def _parse_style_block(style_el):
    """titleStyle/bodyStyle/otherStyle → {"sz","b","color","align"}（只取 lvl1）。"""
    if style_el is None:
        return {}
    lvl = style_el.find(qn(NS_A, "lvl1pPr"))
    if lvl is None:
        return {}
    out = _parse_defrpr(lvl.find(qn(NS_A, "defRPr")))
    if lvl.get("algn"):
        out["align"] = lvl.get("algn")
    return out


def _parse_lst_style(txBody):
    if txBody is None:
        return {}
    lst = txBody.find(qn(NS_A, "lstStyle"))
    if lst is None:
        return {}
    lvl = lst.find(qn(NS_A, "lvl1pPr"))
    if lvl is None:
        return {}
    out = _parse_defrpr(lvl.find(qn(NS_A, "defRPr")))
    if lvl.get("algn"):
        out["align"] = lvl.get("algn")
    return out


def _read_xfrm(parent):
    if parent is None:
        return None
    xf = parent.find(qn(NS_A, "xfrm"))
    if xf is None:
        xf = parent.find(qn(NS_P, "xfrm"))
    if xf is None:
        return None
    off = xf.find(qn(NS_A, "off"))
    ext = xf.find(qn(NS_A, "ext"))
    if off is None or ext is None:
        return None
    try:
        x = int(off.get("x")) / EMU_IN
        y = int(off.get("y")) / EMU_IN
        w = int(ext.get("cx")) / EMU_IN
        h = int(ext.get("cy")) / EMU_IN
        return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
    except (TypeError, ValueError):
        return None


def _parse_txbody(txBody):
    info = {"anchor": "t", "wrap": "square", "insets": {"l": 0.1, "t": 0.05, "r": 0.1, "b": 0.05},
            "paras": [], "lst": {}}
    if txBody is None:
        return info
    bp = txBody.find(qn(NS_A, "bodyPr"))
    if bp is not None:
        info["anchor"] = bp.get("anchor") or "t"
        info["wrap"] = bp.get("wrap") or "square"
        for k, attr in (("l", "lIns"), ("t", "tIns"), ("r", "rIns"), ("b", "bIns")):
            if bp.get(attr) is not None:
                try:
                    info["insets"][k] = int(bp.get(attr)) / EMU_IN
                except ValueError:
                    pass
    info["lst"] = _parse_lst_style(txBody)
    for p in txBody.findall(qn(NS_A, "p")):
        para = {"align": None, "level": 0, "bullet": None, "runs": [], "space_after": None}
        ppr = p.find(qn(NS_A, "pPr"))
        if ppr is not None:
            para["align"] = ppr.get("algn")
            try:
                para["level"] = int(ppr.get("lvl") or 0)
            except ValueError:
                para["level"] = 0
            if ppr.find(qn(NS_A, "buChar")) is not None:
                para["bullet"] = True
            elif ppr.find(qn(NS_A, "buAutoNum")) is not None:
                para["bullet"] = True
            elif ppr.find(qn(NS_A, "buNone")) is not None:
                para["bullet"] = False
            sa = ppr.find(qn(NS_A, "spcAft"))
            if sa is not None:
                pts = sa.find(qn(NS_A, "spcPts"))
                if pts is not None and pts.get("val"):
                    try:
                        para["space_after"] = float(pts.get("val")) / 100.0
                    except ValueError:
                        pass
            if ppr.get("marL"):
                try:
                    para["marL"] = int(ppr.get("marL")) / EMU_IN
                except ValueError:
                    pass
        for child in p:
            t = local(child.tag)
            if t in ("r", "fld"):
                te = child.find(qn(NS_A, "t"))
                txt = (te.text if te is not None else "") or ""
                run = {"text": txt, "sz": None, "b": False, "i": False, "color": None}
                rpr = child.find(qn(NS_A, "rPr"))
                if rpr is not None:
                    if rpr.get("sz"):
                        try:
                            run["sz"] = float(rpr.get("sz")) / 100.0
                        except ValueError:
                            pass
                    run["b"] = rpr.get("b") in ("1", "true")
                    run["i"] = rpr.get("i") in ("1", "true")
                    for c in rpr:
                        if local(c.tag) == "solidFill":
                            run["color"] = _read_color(c)
                para["runs"].append(run)
            elif t == "br":
                para["runs"].append({"text": "\n", "sz": None, "b": False, "i": False, "color": None, "br": True})
        para["text"] = "".join(r["text"] for r in para["runs"])
        info["paras"].append(para)
    return info


def _parse_sp(el, source):
    nv = el.find(qn(NS_P, "nvSpPr"))
    name, ph = "", None
    if nv is not None:
        cn = nv.find(qn(NS_P, "cNvPr"))
        name = cn.get("name", "") if cn is not None else ""
        nvpr = nv.find(qn(NS_P, "nvPr"))
        if nvpr is not None:
            phe = nvpr.find(qn(NS_P, "ph"))
            if phe is not None:
                ph = {"type": phe.get("type") or "", "idx": phe.get("idx")}
    spPr = el.find(qn(NS_P, "spPr"))
    geom = _read_xfrm(spPr)
    fill = None
    if spPr is not None:
        for c in spPr:
            if local(c.tag) == "solidFill":
                fill = _read_color(c)
            elif local(c.tag) == "noFill":
                fill = "none"
    tx = _parse_txbody(el.find(qn(NS_P, "txBody")))
    return {"kind": "sp", "name": name, "ph": ph, "geom": geom, "fill": fill, "source": source,
            "anchor": tx["anchor"], "wrap": tx["wrap"], "insets": tx["insets"],
            "paras": tx["paras"], "lst": tx["lst"], "text": "\n".join(p["text"] for p in tx["paras"])}


def _parse_pic(el, source, slide_rels=None):
    nv = el.find(qn(NS_P, "nvPicPr"))
    name = ""
    if nv is not None:
        cn = nv.find(qn(NS_P, "cNvPr"))
        name = cn.get("name", "") if cn is not None else ""
    spPr = el.find(qn(NS_P, "spPr"))
    geom = _read_xfrm(spPr)
    rel_id = ""
    for blip in el.iter(qn(NS_A, "blip")):
        rel_id = blip.get(qn(NS_R, "embed")) or blip.get(qn(NS_R, "link")) or ""
        break
    target = None
    if slide_rels and rel_id in slide_rels:
        target = resolve_target("ppt/slides/x", slide_rels[rel_id]["target"])
    return {"kind": "pic", "name": name, "ph": None, "geom": geom, "source": source,
            "rel_id": rel_id, "image_part": target, "text": ""}


def _parse_graphicframe(el, source):
    nv = el.find(qn(NS_P, "nvGraphicFramePr"))
    name = ""
    if nv is not None:
        cn = nv.find(qn(NS_P, "cNvPr"))
        name = cn.get("name", "") if cn is not None else ""
    geom = _read_xfrm(el)
    rows = []
    tbl = None
    for g in el.iter(qn(NS_A, "tbl")):
        tbl = g
        break
    if tbl is not None:
        for tr in tbl.findall(qn(NS_A, "tr")):
            row = []
            for tc in tr.findall(qn(NS_A, "tc")):
                tb = tc.find(qn(NS_A, "txBody"))
                txt = "".join((t.text or "") for t in tb.iter(qn(NS_A, "t"))) if tb is not None else ""
                row.append(txt)
            rows.append(row)
    return {"kind": "table", "name": name, "ph": None, "geom": geom, "source": source,
            "rows": rows, "text": "\n".join(" | ".join(r) for r in rows)}


def _walk_shapes(parent, source, out, slide_rels=None, depth=0):
    if depth > 8:
        return
    for el in parent:
        tag = local(el.tag)
        if tag == "sp":
            out.append(_parse_sp(el, source))
        elif tag == "pic":
            out.append(_parse_pic(el, source, slide_rels))
        elif tag == "graphicFrame":
            out.append(_parse_graphicframe(el, source))
        elif tag == "grpSp":
            _walk_shapes(el, source, out, slide_rels, depth + 1)


def _sp_tree_root(parts, part):
    try:
        root = ET.fromstring(parts[part])
    except Exception:
        return None
    csld = root.find(qn(NS_P, "cSld"))
    if csld is None:
        return None
    return csld.find(qn(NS_P, "spTree"))


def _master_info(parts, master_part):
    tree = _sp_tree_root(parts, master_part)
    shapes = []
    if tree is not None:
        _walk_shapes(tree, "master", shapes)
    rels = parse_rels(parts, master_part)
    theme_part = None
    for r in rels.values():
        if r["type"].endswith("/theme"):
            theme_part = resolve_target(master_part, r["target"])
    clr_map = {}
    root = None
    try:
        root = ET.fromstring(parts[master_part])
    except Exception:
        pass
    if root is not None:
        cm = root.find(qn(NS_P, "clrMap"))
        if cm is not None:
            clr_map = {k: v for k, v in cm.attrib.items()}
    styles = {"title": {}, "body": {}, "other": {}}
    if root is not None:
        ts = root.find(qn(NS_P, "txStyles"))
        if ts is not None:
            styles["title"] = _parse_style_block(ts.find(qn(NS_P, "titleStyle")))
            styles["body"] = _parse_style_block(ts.find(qn(NS_P, "bodyStyle")))
            styles["other"] = _parse_style_block(ts.find(qn(NS_P, "otherStyle")))
    return {"part": master_part, "shapes": shapes, "theme_part": theme_part,
            "clr_map": clr_map, "styles": styles,
            "placeholders": [s for s in shapes if s.get("ph")]}


def build_model(parts):
    """解析整个包：尺寸、版式目录、母版、主题、幻灯片列表。"""
    pres_part = "ppt/presentation.xml"
    if pres_part not in parts:
        root_rels = parse_rels(parts, "")
        for r in root_rels.values():
            if r["type"].endswith("/officeDocument"):
                pres_part = resolve_target("", r["target"])
                break
    pres_root = ET.fromstring(parts[pres_part])
    sw = sh = None
    sz = pres_root.find(qn(NS_P, "sldSz"))
    if sz is not None:
        sw = int(sz.get("cx")) / EMU_IN
        sh = int(sz.get("cy")) / EMU_IN
    slide_w = sw or DEFAULT_W_IN
    slide_h = sh or DEFAULT_H_IN
    pres_rels = parse_rels(parts, pres_part)

    masters = {}
    for r in pres_rels.values():
        if r["type"].endswith("/slideMaster"):
            mp = resolve_target(pres_part, r["target"])
            masters[mp] = _master_info(parts, mp)

    layouts = []
    for mp, mi in masters.items():
        mrels = parse_rels(parts, mp)
        mroot = ET.fromstring(parts[mp])
        lst = mroot.find(qn(NS_P, "sldLayoutIdLst"))
        order = []
        if lst is not None:
            for e in lst.findall(qn(NS_P, "sldLayoutId")):
                order.append(e.get(qn(NS_R, "id")))
        seen = set()
        for rid in order:
            r = mrels.get(rid)
            if not r or not r["type"].endswith("/slideLayout"):
                continue
            lp = resolve_target(mp, r["target"])
            if lp in seen or lp not in parts:
                continue
            seen.add(lp)
            layouts.append(_layout_info(parts, lp, mp, len(layouts)))
        for r in mrels.values():
            if r["type"].endswith("/slideLayout"):
                lp = resolve_target(mp, r["target"])
                if lp not in seen and lp in parts:
                    seen.add(lp)
                    layouts.append(_layout_info(parts, lp, mp, len(layouts)))

    theme = {"colors": {}, "fonts": {}, "clr_map": {}}
    for mp, mi in masters.items():
        if mi.get("theme_part") and mi["theme_part"] in parts:
            theme = parse_theme(parts, mi["theme_part"], mi.get("clr_map"))
            break
    theme.setdefault("fonts", {"major_latin": "Arial", "major_ea": "Arial", "minor_latin": "Arial", "minor_ea": "Arial"})

    slide_parts = []
    sld_lst = pres_root.find(qn(NS_P, "sldIdLst"))
    if sld_lst is not None:
        for e in sld_lst.findall(qn(NS_P, "sldId")):
            rid = e.get(qn(NS_R, "id"))
            r = pres_rels.get(rid)
            if r:
                sp = resolve_target(pres_part, r["target"])
                if sp in parts:
                    slide_parts.append(sp)
    notes_master = None
    for r in pres_rels.values():
        if r["type"].endswith("/notesMaster"):
            notes_master = resolve_target(pres_part, r["target"])

    master_decor = {mp: [s for s in mi["shapes"] if not s.get("ph")] for mp, mi in masters.items()}
    return {"parts": parts, "pres_part": pres_part, "pres_rels": pres_rels,
            "slide_w": round(slide_w, 4), "slide_h": round(slide_h, 4),
            "masters": masters, "layouts": layouts, "theme": theme,
            "slide_parts": slide_parts, "notes_master": notes_master,
            "master_decor": master_decor}


def _layout_info(parts, lp, mp, index):
    root = ET.fromstring(parts[lp])
    name = root.get("name") or ""
    csld = root.find(qn(NS_P, "cSld"))
    if csld is not None and csld.get("name"):
        name = csld.get("name")
    tree = csld.find(qn(NS_P, "spTree")) if csld is not None else None
    shapes = []
    if tree is not None:
        _walk_shapes(tree, "layout", shapes)
    phs = []
    for s in shapes:
        if s.get("ph"):
            phs.append({"type": s["ph"].get("type") or "", "idx": s["ph"].get("idx"),
                        "name": s["name"], "geom": s.get("geom"), "style": s.get("lst") or {}})
    return {"part": lp, "name": name, "type": root.get("type") or "", "master_part": mp,
            "index": index, "placeholders": phs, "shapes": shapes}


def template_fingerprint(parts, prefix_filter=True):
    """核心部件（母版/版式/主题/notesMaster）内容指纹：证明模板未被覆盖。"""
    h = hashlib.sha256()
    names = sorted(n for n in parts if re.match(r"ppt/(slideMasters|slideLayouts|theme|notesMasters)/[^/]+$", n))
    for n in names:
        h.update(n.encode("utf-8"))
        h.update(parts[n])
    return {"sha256": h.hexdigest(), "parts": names}


def match_placeholder(phs, ph):
    if not phs or not ph:
        return None
    idx = ph.get("idx")
    if idx not in (None, ""):
        for p in phs:
            if p.get("idx") == idx:
                return p
    t = ph.get("type") or ""
    if t:
        for p in phs:
            if (p.get("type") or "") == t:
                return p
        alt = {"ctrTitle": "title", "title": "ctrTitle"}.get(t)
        if alt:
            for p in phs:
                if (p.get("type") or "") == alt:
                    return p
        if t in ("subTitle", "body", "obj"):
            for p in phs:
                if (p.get("type") or "") in ("", "body", "obj") and p.get("idx") not in (None, "", "0"):
                    return p
    elif idx in (None, ""):
        for p in phs:
            if (p.get("type") or "") in ("title", "ctrTitle"):
                return p
    return None


DEFAULT_GEOM = {"title": (0.6, 0.35, 12.13, 0.9), "ctrTitle": (1.0, 2.6, 11.33, 1.4),
                "subTitle": (1.0, 4.1, 11.33, 1.4), "body": (0.6, 1.45, 12.13, 5.3)}


def _style_kind(ph):
    t = (ph or {}).get("type") or ""
    if t in ("title", "ctrTitle"):
        return "title"
    if t in ("body", "subTitle", "obj", "pic", "tbl", "chart", "dgm", "media", "clipArt"):
        return "body"
    if t == "" and (ph or {}).get("idx") not in (None, ""):
        return "body"
    return "body" if ph else "other"


def _defaults_for(ph, layout, master):
    kind = _style_kind(ph)
    base = dict((master.get("styles") or {}).get(kind) or {})
    if ph:
        lph = match_placeholder(layout["placeholders"] if layout else [], ph)
        if lph is None:
            lph = match_placeholder(master.get("placeholders") if master else [], ph)
        if lph:
            st = dict(lph.get("style") or {})
            if not st:
                st = {}
            base.update({k: v for k, v in st.items() if v is not None})
            if base.get("sz") is None:
                base["sz"] = (master.get("styles") or {}).get(kind, {}).get("sz")
    return base


def resolve_slide(parts, model, slide_part, index=0):
    slide_rels = parse_rels(parts, slide_part)
    layout_part = None
    for r in slide_rels.values():
        if r["type"].endswith("/slideLayout"):
            layout_part = resolve_target(slide_part, r["target"])
            break
    layout = next((ly for ly in model["layouts"] if ly["part"] == layout_part), None)
    master = model["masters"].get(layout["master_part"]) if layout else None
    if master is None and model["masters"]:
        master = next(iter(model["masters"].values()))
    theme = model["theme"]
    tree = _sp_tree_root(parts, slide_part)
    shapes = []
    if tree is not None:
        _walk_shapes(tree, "slide", shapes, slide_rels=slide_rels)
    used_ph = []
    for sh in shapes:
        ph = sh.get("ph")
        if ph is not None:
            lph = match_placeholder(layout["placeholders"] if layout else [], ph)
            geom, gsrc = None, "default"
            if lph and lph.get("geom"):
                geom, gsrc = dict(lph["geom"]), "layout"
            else:
                want_type = "title" if _style_kind(ph) == "title" else "body"
                mph = match_placeholder(master.get("placeholders") if master else [], ph) or \
                    match_placeholder(master.get("placeholders") if master else [], {"type": want_type})
                if mph and mph.get("geom"):
                    geom, gsrc = dict(mph["geom"]), "master"
            if geom is None:
                g = DEFAULT_GEOM.get(ph.get("type") or "", DEFAULT_GEOM["body"])
                geom, gsrc = {"x": g[0], "y": g[1], "w": g[2], "h": g[3]}, "default"
            sh["geom"] = geom
            sh["geom_source"] = gsrc
            sh["inherited"] = True
            used_ph.append({"idx": ph.get("idx"), "type": ph.get("type") or "",
                            "geom_source": gsrc, "name": sh.get("name", "")})
        else:
            sh["geom_source"] = "slide"
            sh["inherited"] = False
        if sh["geom"] is None:
            sh["geom"] = {"x": 0.6, "y": 0.6, "w": 6.0, "h": 1.2}
        defaults = _defaults_for(ph, layout, master)
        d_sz = defaults.get("sz") or (30.0 if (ph and _style_kind(ph) == "title") else 18.0)
        d_color = _resolve_color(defaults.get("color"), theme, theme["colors"].get("dk1", "1A1A1A"))
        d_align = defaults.get("align") or "l"
        sh["default_sz"] = float(d_sz)
        sh["default_color"] = d_color
        sh["default_bold"] = bool(defaults.get("b"))
        sh["default_align"] = d_align
    notes_text, notes_part = "", None
    for r in slide_rels.values():
        if r["type"].endswith("/notesSlide"):
            notes_part = resolve_target(slide_part, r["target"])
            try:
                nroot = ET.fromstring(parts[notes_part])
                notes_text = "\n".join((t.text or "") for t in nroot.iter(qn(NS_A, "t"))).strip()
            except Exception:
                notes_text = ""
            break
    decor = []
    if layout is not None:
        for s in (model.get("master_decor") or {}).get(layout["master_part"], []):
            decor.append({"owner": layout["master_part"], "shape": s})
        for s in layout["shapes"]:
            if not s.get("ph"):
                decor.append({"owner": layout["part"], "shape": s})
    return {"part": slide_part, "index": index, "layout_part": layout_part,
            "layout_name": layout["name"] if layout else None, "shapes": shapes,
            "template_shapes": decor, "notes": notes_text, "notes_part": notes_part,
            "used_placeholders": used_ph, "slide_rels": slide_rels}


def resolve_parts(parts):
    model = build_model(parts)
    slides = [resolve_slide(parts, model, sp, i + 1) for i, sp in enumerate(model["slide_parts"])]
    return {"model": model, "slides": slides, "slide_w": model["slide_w"], "slide_h": model["slide_h"],
            "theme": model["theme"]}


def resolve_package(path):
    return resolve_parts(load_parts(path))


# =========================================================================== #
# 六、版式选择与幻灯片构建（模板克隆 + 占位符继承 + 版面预算）
# =========================================================================== #
KEYMAP = {
    "title": ["title slide", "标题幻灯片", "title", "标题"],
    "closing": ["title slide", "标题幻灯片", "thank", "title", "标题"],
    "section": ["section header", "节标题", "section", "section title"],
    "bullets": ["title and content", "标题和内容", "title and body", "内容", "title"],
    "bullets+figure": ["title only", "仅标题", "title and content", "标题和内容", "title"],
    "figure": ["title only", "仅标题", "picture", "图片与标题", "title and content"],
    "two-col": ["two content", "两栏内容", "comparison", "比较", "title and content", "标题和内容"],
    "table": ["title only", "仅标题", "title and content", "标题和内容", "content"],
    "blank": ["blank", "空白"],
}


def pick_layout(layouts, kind):
    if not layouts:
        return None
    kind = kind or "bullets"
    keys = KEYMAP.get(kind, KEYMAP["bullets"])
    lowered = [(ly["name"].lower(), ly) for ly in layouts]
    for key in keys:
        k = key.lower()
        for name, ly in lowered:
            if k == name:
                return ly
    for key in keys:
        k = key.lower()
        for name, ly in lowered:
            if k in name:
                return ly
    for ly in layouts:  # 行为回退
        types = [(p.get("type") or "") for p in ly["placeholders"]]
        if kind in ("title", "closing") and any(t in ("ctrTitle", "title") for t in types) \
                and any(t == "subTitle" for t in types):
            return ly
    for ly in layouts:
        types = [(p.get("type") or "") for p in ly["placeholders"]]
        if kind not in ("title", "closing", "blank", "section") \
                and any(t in ("title", "ctrTitle") for t in types) \
                and any(t in ("", "body", "obj") for t in types):
            return ly
    for ly in layouts:
        if any((p.get("type") or "") in ("title", "ctrTitle") for p in ly["placeholders"]):
            return ly
    for ly in layouts:
        if not ly["placeholders"]:
            return ly
    return layouts[0]


def classify_phs(ly):
    title_ph = sub_ph = None
    body_phs = []
    if not ly:
        return title_ph, sub_ph, body_phs
    for p in ly["placeholders"]:
        t = p.get("type") or ""
        if t in ("title", "ctrTitle") and title_ph is None:
            title_ph = p
        elif t == "subTitle" and sub_ph is None:
            sub_ph = p
        elif t in ("", "body", "obj"):
            body_phs.append(p)
    return title_ph, sub_ph, body_phs


def _G(model, x, y, w, h):
    sx = model["slide_w"] / 13.3333
    sy = model["slide_h"] / 7.5
    return x * sx, y * sy, w * sx, h * sy


def _theme_names(model, which="body"):
    f = model["theme"].get("fonts") or {}
    if which == "title":
        return f.get("major_latin") or "Arial", f.get("major_ea") or "Arial"
    return f.get("minor_latin") or "Arial", f.get("minor_ea") or "Arial"


def _bullet_texts(bullets):
    out = []
    for b in bullets or []:
        out.append(b.get("text", "") if isinstance(b, dict) else str(b))
    return out


def _bullet_paras(bullets, size, scheme="tx1", font_latin=None, font_ea=None, space_after=6.0):
    out = []
    for b in bullets or []:
        if isinstance(b, dict):
            has_color = bool(b.get("color"))
            out.append(p_xml(b.get("text", ""), b.get("size") or size, bullet=b.get("bullet", True),
                             bold=b.get("bold", False), color=b.get("color"),
                             scheme=None if has_color else scheme,
                             font_latin=font_latin, font_ea=font_ea, space_after=space_after))
        else:
            out.append(p_xml(str(b), size, bullet=True, scheme=scheme,
                             font_latin=font_latin, font_ea=font_ea, space_after=space_after))
    return out


def ensure_media(parts, src_path, state):
    ext = os.path.splitext(src_path)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".bmp"):
        raise ValueError("unsupported_image_ext:%s" % ext)
    state["image_idx"] += 1
    norm_ext = ".jpg" if ext == ".jpeg" else ext
    name = "ppt/media/image%d%s" % (state["image_idx"], norm_ext)
    with open(src_path, "rb") as f:
        parts[name] = f.read()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".bmp": "image/bmp"}[norm_ext]
    ensure_content_types(parts, defaults=[(norm_ext.lstrip("."), mime)])
    return name


def _image_dims(path):
    return png_size(path) or jpg_size(path) or (1280, 720)


def ensure_notes(parts, model, slide_part, text, state):
    state["notes_idx"] += 1
    npart = "ppt/notesSlides/notesSlide%d.xml" % state["notes_idx"]
    parts[npart] = notes_xml(text).encode("utf-8")
    slide_rel = posixpath.relpath(slide_part, "ppt/notesSlides")
    rels = [("rId1", REL_TYPES["slide"], slide_rel)]
    nm = model.get("notes_master")
    if nm:
        rels.append(("rId2", REL_TYPES["notesMaster"], posixpath.relpath(nm, "ppt/notesSlides")))
    parts[rels_path(npart)] = rels_xml(rels)
    ensure_content_types(parts, overrides=[(npart, CT_NOTES)])
    return npart


def _pres_text(parts, pres_part):
    return parts[pres_part].decode("utf-8", errors="replace")


def _max_sld_id(parts, pres_part):
    txt = _pres_text(parts, pres_part)
    ids = [int(x) for x in re.findall(r'<p:sldId id="(\d+)"', txt)]
    return max(ids) if ids else 255


def append_to_presentation(parts, model, slide_part, sld_id, after=None, extra_overrides=()):
    pres_part = model["pres_part"]
    pres_dir = posixpath.dirname(pres_part)
    target = posixpath.relpath(slide_part, pres_dir)
    rid = add_relationships(parts, pres_part, [(REL_TYPES["slide"], target)])[0]
    txt = _pres_text(parts, pres_part)
    entry = '<p:sldId id="%d" r:id="%s"/>' % (sld_id, rid)
    m = re.search(r"<p:sldIdLst\s*/>", txt)
    if m:
        txt = txt[:m.start()] + "<p:sldIdLst>%s</p:sldIdLst>" % entry + txt[m.end():]
    elif "<p:sldIdLst>" in txt:
        close = txt.index("</p:sldIdLst>")
        inner = txt[txt.index("<p:sldIdLst>") + len("<p:sldIdLst>"):close]
        items = re.findall(r"<p:sldId\b[^>]*/>", inner)
        if after is not None and 0 <= after <= len(items):
            items.insert(after, entry)
        else:
            items.append(entry)
        txt = txt[:txt.index("<p:sldIdLst>")] + "<p:sldIdLst>" + "".join(items) + txt[close:]
    elif "<p:sldSz" in txt:
        txt = txt.replace("<p:sldSz", "<p:sldIdLst>%s</p:sldIdLst><p:sldSz" % entry, 1)
    else:
        txt = txt.replace("</p:presentation>", "<p:sldIdLst>%s</p:sldIdLst></p:presentation>" % entry, 1)
    parts[pres_part] = txt.encode("utf-8")
    ensure_content_types(parts, overrides=[(slide_part, CT_SLIDE)] + list(extra_overrides))
    return rid


def build_slide_into(parts, model, sl, state, ablate=()):
    """把一页规格写进 parts：新 slideN.xml + rels + notesSlide；登记进 presentation。返回日志条目。"""
    ablate = set(ablate or ())
    log = {"layout": sl.get("layout", "bullets"), "placeholders_used": [], "warnings": []}
    ly = pick_layout(model["layouts"], log["layout"])
    master = model["masters"].get(ly["master_part"]) if ly else None
    title_ph, sub_ph, body_phs = classify_phs(ly)
    log["template_layout"] = ly["name"] if ly else None
    log["template_layout_part"] = ly["part"] if ly else None

    def ph_def(ph):
        if not ph:
            return {}
        return _defaults_for({"type": ph.get("type") or "", "idx": ph.get("idx")}, ly, master)

    state["slide_idx"] += 1
    no = state["slide_idx"]
    slide_part = "ppt/slides/slide%d.xml" % no
    layout_target = posixpath.relpath(ly["part"], "ppt/slides") if ly else None
    rel_init = [("rId1", REL_TYPES["slideLayout"], layout_target)] if layout_target else []
    parts[rels_path(slide_part)] = rels_xml(rel_init)

    fl_body, fe_body = _theme_names(model, "body")
    fl_title, fe_title = _theme_names(model, "title")
    shapes = []
    sid = 2

    def next_id():
        nonlocal sid
        sid += 1
        return sid - 1

    def add_figure(fig, box, caption_geom=None, caption_align=None, caption_size=10.0):
        fpath = fig.get("path") if isinstance(fig, dict) else None
        if not fpath:
            return
        if not os.path.exists(fpath):
            log["warnings"].append({"issue": "figure_missing_file", "detail": str(fpath)})
            return
        try:
            media_part = ensure_media(parts, fpath, state)
        except Exception as e:
            log["warnings"].append({"issue": "figure_embed_failed", "detail": str(e)})
            return
        rel_target = posixpath.relpath(media_part, "ppt/slides")
        rid = add_relationships(parts, slide_part, [(REL_TYPES["image"], rel_target)])[0]
        iw, ih = _image_dims(fpath)
        bw, bh = box[2], box[3]
        w_in, h_in = contain_fit(iw, ih, bw, bh)
        fx = box[0] + (bw - w_in) / 2.0
        fy = box[1] + (bh - h_in) / 2.0
        shapes.append(pic_xml(next_id(), "figure", rid, fx, fy, w_in, h_in,
                              descr=(fig.get("caption") or "")[:200]))
        log["figure"] = {"embedded": True, "media": media_part, "w_in": round(w_in, 3), "h_in": round(h_in, 3)}
        if fig.get("caption") and caption_geom:
            cx, cy, cw, ch = caption_geom
            shapes.append(txbox_xml(next_id(), "caption", cx, cy, cw, ch,
                                    [p_xml(fig["caption"], caption_size, italic=True, color="595959",
                                           font_latin=fl_body, font_ea=fe_body, align=caption_align, space_after=0)],
                                    anchor="t"))

    def add_pageno():
        if sl.get("page_number") is False:
            return
        w, h = model["slide_w"], model["slide_h"]
        shapes.append(txbox_xml(next_id(), "pageno", w - 1.05, h - 0.42, 0.8, 0.3,
                                [p_xml(str(no), 9, color="8A8F98", align="r",
                                       font_latin=fl_body, font_ea=fe_body, space_after=0)],
                                wrap="none", anchor="ctr"))

    def emit_title(text, explicit_box, explicit_size, scheme="tx1", align=None):
        """标题：有标题占位符→继承位置与字号（仅在不合身时显式覆盖字号）；否则显式文本框。"""
        override = None
        log["title_font_pt"] = None
        if title_ph:
            d = ph_def(title_ph)
            base = float(d.get("sz") or 30.0)
            g = title_ph["geom"]
            ew, eh = eff_box(g["w"], g["h"], (0.1, 0.05, 0.1, 0.05))
            lines = measure_lines(text, ew, base)
            if "budget" not in ablate and lines > 2 and base > 24.0:
                override = 24.0
                log["warnings"].append({"issue": "title_too_long",
                                        "detail": "%d lines at %gpt; title reduced to 24pt" % (lines, base)})
                log["title_font_pt"] = override
            else:
                log["title_font_pt"] = override or base
            shapes.append(ph_xml(next_id(), "Title", title_ph.get("type"), title_ph.get("idx"),
                                 [p_xml(text, override, scheme=scheme if override else None,
                                        font_latin=fl_title if override else None,
                                        font_ea=fe_title if override else None, space_after=0)]))
            log["placeholders_used"].append({"idx": title_ph.get("idx"), "type": title_ph.get("type") or "",
                                             "role": "title"})
        else:
            x, y, w, h = explicit_box
            ew, eh = eff_box(w, h, (0.05, 0.03, 0.05, 0.03))
            size = explicit_size
            if "budget" not in ablate and measure_lines(text, ew, size) > 2 and size > 24.0:
                size = 24.0
                log["warnings"].append({"issue": "title_too_long",
                                        "detail": "title reduced to 24pt"})
            log["title_font_pt"] = size
            shapes.append(txbox_xml(next_id(), "Title", x, y, w, h,
                                    [p_xml(text, size, bold=True, scheme=scheme, font_latin=fl_title,
                                           font_ea=fe_title, align=align, space_after=0)],
                                    anchor="ctr" if h >= 1.2 else "t"))

    def emit_bullets(bullets, link_info):
        """正文要点：优先用版式正文占位符（继承字号/位置）；否则显式文本框。返回预算。"""
        texts = _bullet_texts(bullets)
        if not texts:
            return None
        if link_info.get("placeholder") is not None:
            bph = link_info["placeholder"]
        else:
            bph = None
        if bph is not None:
            d = ph_def(bph)
            base = float(d.get("sz") or 18.0)
            g = bph["geom"]
            ew, eh = eff_box(g["w"], g["h"], (0.1, 0.05, 0.1, 0.05))
            if "budget" in ablate:
                b = budget_slide(texts, ew, eh, base)
                b.update({"font_pt": base, "action": "ablated", "fits": b["fits"]})
                fs = base
                explicit = False
            else:
                b = budget_slide(texts, ew, eh, base)
                fs = b["font_pt"]
                explicit = fs < base - 1e-6
                if b["action"] == "trim":
                    log["warnings"].append({"issue": "content_exceeds_page",
                                            "detail": "even %gpt overflows; content should be trimmed" % fs})
            sz = fs if explicit else None
            paras = _bullet_paras(bullets, sz, scheme="tx1" if explicit else None,
                                  font_latin=fl_body if explicit else None, font_ea=fe_body if explicit else None)
            shapes.append(ph_xml(next_id(), "Content", bph.get("type"), bph.get("idx"), paras))
            log["placeholders_used"].append({"idx": bph.get("idx"), "type": bph.get("type") or "", "role": "body"})
            return b
        x, y, w, h = link_info["box"]
        ew, eh = eff_box(w, h, (0.05, 0.03, 0.05, 0.03))
        base = 18.0
        if "budget" in ablate:
            b = budget_slide(texts, ew, eh, base)
            b.update({"font_pt": base, "action": "ablated"})
            fs = base
        else:
            b = budget_slide(texts, ew, eh, base)
            fs = b["font_pt"]
            if b["action"] == "trim":
                log["warnings"].append({"issue": "content_exceeds_page",
                                        "detail": "even %gpt overflows; content should be trimmed" % fs})
        paras = _bullet_paras(bullets, fs, scheme="tx1", font_latin=fl_body, font_ea=fe_body)
        shapes.append(txbox_xml(next_id(), "Content", x, y, w, h, paras))
        return b

    kind = log["layout"]
    title_text = sl.get("title", "") or ""
    bullets = sl.get("bullets") or []
    figure = sl.get("figure")
    notes_text = sl.get("notes") or ""
    body_texts = _bullet_texts(bullets)
    body_budget = None

    if kind in ("title", "closing"):
        emit_title(title_text, _G(model, 1.0, 2.6, 11.33, 1.4), 36.0, scheme="tx1", align="ctr")
        sub = sl.get("subtitle") or sl.get("bullets") or []
        lines = sub if isinstance(sub, list) else [sub]
        lines = [x.get("text", "") if isinstance(x, dict) else str(x) for x in lines]
        lines = [x for x in lines if str(x).strip()]
        if lines:
            if sub_ph:
                shapes.append(ph_xml(next_id(), "Subtitle", sub_ph.get("type"), sub_ph.get("idx"),
                                     [p_xml(t, None, bullet=False, space_after=4) for t in lines]))
                log["placeholders_used"].append({"idx": sub_ph.get("idx"), "type": sub_ph.get("type") or "",
                                                 "role": "subtitle"})
            else:
                shapes.append(txbox_xml(next_id(), "Subtitle", *_G(model, 1.0, 4.05, 11.33, 1.3),
                                        [p_xml(t, 16, scheme="tx1", align="ctr", font_latin=fl_body,
                                               font_ea=fe_body, space_after=4) for t in lines], anchor="t"))
        body_texts = lines
        add_pageno()
    elif kind == "section":
        emit_title(title_text, _G(model, 1.0, 2.6, 11.33, 1.4), 32.0, scheme="accent1", align="ctr")
        add_pageno()
    else:
        emit_title(title_text, _G(model, 0.6, 0.35, 12.13, 0.9), 28.0, scheme="tx1")
        used_body_ph = False
        if kind == "two-col" and sl.get("columns"):
            cols = (sl.get("columns") or [])[:2]
            if len(body_phs) >= 2:
                for ci, col in enumerate(cols):
                    bph = body_phs[ci]
                    d = ph_def(bph)
                    base = float(d.get("sz") or 18.0)
                    g = bph["geom"]
                    ew, eh = eff_box(g["w"], g["h"], (0.1, 0.05, 0.1, 0.05))
                    texts = _bullet_texts(col)
                    b = budget_slide(texts, ew, eh, base) if texts else {"font_pt": base, "action": "ok", "fits": True}
                    fs = base if "budget" in ablate else b["font_pt"]
                    explicit = (fs < base - 1e-6) and "budget" not in ablate
                    shapes.append(ph_xml(next_id(), "Column %d" % (ci + 1), bph.get("type"), bph.get("idx"),
                                         _bullet_paras(col, fs if explicit else None,
                                                       scheme="tx1" if explicit else None,
                                                       font_latin=fl_body if explicit else None,
                                                       font_ea=fe_body if explicit else None)))
                    log["placeholders_used"].append({"idx": bph.get("idx"), "type": bph.get("type") or "",
                                                     "role": "column%d" % (ci + 1)})
                used_body_ph = True
                body_texts = sum((_bullet_texts(c) for c in cols), [])
            else:
                for ci, col in enumerate(cols):
                    x, y, w, h = _G(model, 0.6 + ci * 6.2, 1.45, 5.85, 5.3)
                    ew, eh = eff_box(w, h, (0.05, 0.03, 0.05, 0.03))
                    texts = _bullet_texts(col)
                    b = budget_slide(texts, ew, eh, 18.0) if texts else {"font_pt": 18.0}
                    fs = 18.0 if "budget" in ablate else b["font_pt"]
                    shapes.append(txbox_xml(next_id(), "Column %d" % (ci + 1), x, y, w, h,
                                            _bullet_paras(col, fs, scheme="tx1", font_latin=fl_body, font_ea=fe_body)))
                body_texts = sum((_bullet_texts(c) for c in cols), [])
        elif kind == "table" and ((sl.get("table") or {}).get("rows") or sl.get("rows")):
            rows = (sl.get("table") or {}).get("rows") or sl.get("rows")
            x, y, w, h = _G(model, 0.7, 1.5, 11.93, 4.8)
            tsize = float(sl.get("body_size") or 13.0)
            shapes.append(table_xml(next_id(), "Table", rows, x, y, w, h, size=tsize, scheme="tx1",
                                    font_latin=fl_body, font_ea=fe_body))
            body_texts = [" | ".join(str(c) for c in r) for r in rows]
        elif figure and kind in ("figure", "bullets+figure", "bullets"):
            if kind == "figure":
                fbox = _G(model, 1.2, 1.3, 10.93, 4.95)
                cgeom = _G(model, 1.2, 6.3, 10.93, 0.6)
                add_figure(figure, fbox, cgeom, caption_align="ctr")
            else:
                fbox = _G(model, 8.25, 1.5, 4.45, 4.5)
                cgeom = _G(model, 8.25, 6.05, 4.45, 0.85)
                add_figure(figure, fbox, cgeom, caption_align="l")
                if bullets:
                    body_budget = emit_bullets(bullets, {"box": _G(model, 0.6, 1.45, 7.45, 5.25)})
            if kind == "figure" and bullets and not body_budget:
                # figure 页不听 bullets，但若有短说明文字放入图下 caption 区左侧？保持版面干净：忽略并记录
                log["warnings"].append({"issue": "bullets_ignored_on_figure_layout",
                                        "detail": "figure 版式只放图与图注；请把要点移到 bullets+figure 页"})
        elif bullets:
            if body_phs:
                body_budget = emit_bullets(bullets, {"placeholder": body_phs[0]})
            else:
                body_budget = emit_bullets(bullets, {"box": _G(model, 0.6, 1.45, 12.13, 5.3)})
        add_pageno()

    # 备注（notes gate：预算里做校验告警；不阻止写入，由 verify 判 fail）
    nb = None
    if notes_text.strip():
        nb = check_notes(notes_text, " ".join(body_texts))
        if not nb.get("ok") and "notes_gate" not in ablate:
            log["warnings"].append({"issue": nb.get("reason", "notes_invalid"), "detail": nb})
        npart = ensure_notes(parts, model, slide_part, notes_text, state)
        add_relationships(parts, slide_part, [(REL_TYPES["notesSlide"], posixpath.relpath(npart, "ppt/slides"))])
        log["notes_part"] = npart
    elif "notes_gate" not in ablate:
        nb = {"ok": False, "reason": "notes_missing"}
        log["warnings"].append({"issue": "notes_missing"})

    parts[slide_part] = slide_xml("".join(shapes)).encode("utf-8")
    state["sld_id"] += 1
    append_to_presentation(parts, model, slide_part, state["sld_id"])
    state["slide_parts"].append(slide_part)

    log.update({
        "slide_part": slide_part,
        "slide_no_in_deck": no,
        "inheritance": "placeholder" if log["placeholders_used"] else "explicit",
        "body_font_pt": body_budget.get("font_pt") if body_budget else None,
        "budget": body_budget,
        "notes": nb,
        "notes_len": len(notes_text),
        "n_shapes": len(shapes),
    })
    return log


def build_deck(spec, out_path, template=None, ablate=()):
    ablate = set(ablate or ())
    if "template" in ablate:
        template = None
    if template:
        parts = load_parts(template)
        builder = "template-clone"
    else:
        parts = minimal_template_parts()
        builder = "standalone-minimal"
    model = build_model(parts)
    state = {
        "slide_idx": _max_num_part(parts, r"ppt/slides/slide(\d+)\.xml$"),
        "notes_idx": _max_num_part(parts, r"ppt/notesSlides/notesSlide(\d+)\.xml$"),
        "image_idx": _max_num_part(parts, r"ppt/media/image(\d+)\.[A-Za-z0-9]+$"),
        "sld_id": _max_sld_id(parts, model["pres_part"]),
        "slide_parts": [],
    }
    log = {
        "builder": builder,
        "template": os.path.basename(template) if template else None,
        "ablation": sorted(ablate),
        "deck_title": (spec.get("deck_meta") or {}).get("title"),
        "slide_size_in": [model["slide_w"], model["slide_h"]],
        "template_fingerprint": template_fingerprint(parts)["sha256"],
        "layouts_available": [ly["name"] for ly in model["layouts"]],
        "existing_slides_kept": len(model["slide_parts"]),
        "slides": [],
        "warnings": [],
    }
    planned = spec.get("slides") or []
    for i, sl in enumerate(planned, start=1):
        entry = build_slide_into(parts, model, sl, state, ablate=ablate)
        entry["no"] = i
        log["slides"].append(entry)
        for w in entry.get("warnings") or []:
            log["warnings"].append({"slide": i, **w})
    if not planned:
        log["warnings"].append({"issue": "no_slides_in_spec"})
    write_package(parts, out_path)
    log["output"] = out_path
    log["output_sha256"] = hashlib.sha256(open(out_path, "rb").read()).hexdigest()
    log["slide_count_in_deck"] = len(state["slide_parts"]) + len(model["slide_parts"])
    log["template_preserved_in_output"] = template_fingerprint(parts)["sha256"]
    return log


def _parse_ablate(vals):
    out = set()
    for v in vals or []:
        for x in str(v).split(","):
            x = x.strip()
            if x:
                out.add(x)
    return out


def main():
    ap = argparse.ArgumentParser(description="deck.json → deck.pptx（模板克隆 + 占位符继承 + 版面预算）")
    ap.add_argument("deck")
    ap.add_argument("out")
    ap.add_argument("--template", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--ablate", action="append", default=[])
    args = ap.parse_args()
    ablate = _parse_ablate(args.ablate)
    try:
        with open(args.deck, encoding="utf-8") as f:
            spec = json.load(f)
    except Exception as e:
        print(json.dumps({"ok": False, "error": "deck_json_unreadable: %s" % e}, ensure_ascii=False))
        return 0
    if not args.template and (spec.get("deck_meta") or {}).get("template"):
        cand = (spec.get("deck_meta") or {}).get("template")
        if isinstance(cand, str) and os.path.exists(cand):
            args.template = cand
    if args.template and not os.path.exists(args.template) and "template" not in ablate:
        print(json.dumps({"ok": False, "error": "template_not_found: %s" % args.template}, ensure_ascii=False))
        return 0
    tpl = args.template if (args.template and os.path.exists(args.template)) else None
    try:
        log = build_deck(spec, args.out, template=tpl, ablate=ablate)
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        return 0
    log["ok"] = True
    log_path = args.log or (os.path.splitext(args.out)[0] + ".layout_log.json")
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log["log_write_error"] = str(e)
    brief = {"ok": True, "output": args.out, "builder": log["builder"], "slides": len(log["slides"]),
             "slide_count_in_deck": log["slide_count_in_deck"],
             "inheritance": [s.get("inheritance") for s in log["slides"]],
             "body_font_pt": [s.get("body_font_pt") for s in log["slides"]],
             "warnings": len(log["warnings"]), "log": log_path}
    print(json.dumps(brief, ensure_ascii=False))
    for w in log["warnings"]:
        print("  warn:", json.dumps(w, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        sys.exit(0)

