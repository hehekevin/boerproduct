#!/usr/bin/env python3
"""deck_edit.py — 纯标准库 PPTX 定点编辑（在既有演示稿上改，不重建整包）。

每个操作只改目标部件：
  slideN.xml（该页）、slideN.xml.rels（若动图）、notesSlideK.xml（若写备注）、
  ppt/media/imageM.* 与 [Content_Types].xml（若动图）。其余 slide/母版/版式/主题字节不变，
  并把「哪些部件变了」逐次记进 versions.jsonl（可审计）。

用法:
  deck_edit.py deck.pptx replace-text --slide 2 --old 41.7% --new 41.7 %
  deck_edit.py deck.pptx set-title    --slide 1 --text "新标题"
  deck_edit.py deck.pptx set-bullets  --slide 2 --bullets bullets.json
  deck_edit.py deck.pptx set-notes    --slide 2 --notes-file notes.txt
  deck_edit.py deck.pptx set-figure   --slide 3 --image fig.png --caption "Figure 1: ..." [--box x,y,w,h]
  deck_edit.py deck.pptx delete-shape --slide 4 --name "Content"
  deck_edit.py deck.pptx add-slide    --after 4 --spec slide5.json
公共参数: [--out out.pptx] [--versions versions.jsonl] [--dry-run]

退出码恒 0；结果写 JSON（ok/reason/changed_parts/versions 行）。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import deck_build as K  # noqa: E402

NS_A, NS_P, NS_R = K.NS_A, K.NS_P, K.NS_R
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

for _pfx, _uri in (("a", NS_A), ("p", NS_P), ("r", NS_R),
                   ("p14", "http://schemas.microsoft.com/office/powerpoint/2010/main"),
                   ("mc", "http://schemas.openxmlformats.org/markup-compatibility/2006")):
    try:
        ET.register_namespace(_pfx, _uri)
    except Exception:
        pass

WRAP_NS = 'xmlns:a="%s" xmlns:p="%s" xmlns:r="%s"' % (NS_A, NS_P, NS_R)


def qn(ns, tag):
    return "{%s}%s" % (ns, tag)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def _frag(xml):
    """把不带命名空间声明的片段解析成元素（自动包一层）。"""
    return list(ET.fromstring("<w %s>%s</w>" % (WRAP_NS, xml)))[0]


def _serialize(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- #
# 形状定位
# --------------------------------------------------------------------------- #
def _sp_tree(root):
    csld = root.find(qn(NS_P, "cSld"))
    return csld.find(qn(NS_P, "spTree")) if csld is not None else None


def _shape_els(spTree):
    out = []
    for el in list(spTree):
        t = local(el.tag)
        if t not in ("sp", "pic", "graphicFrame", "grpSp"):
            continue
        nv = None
        for cand in ("nvSpPr", "nvPicPr", "nvGraphicFramePr", "nvGrpSpPr"):
            nv = el.find(qn(NS_P, cand))
            if nv is not None:
                break
        name, sid = "", None
        if nv is not None:
            cn = nv.find(qn(NS_P, "cNvPr"))
            if cn is not None:
                name = cn.get("name", "") or ""
                try:
                    sid = int(cn.get("id"))
                except (TypeError, ValueError):
                    sid = None
        out.append({"el": el, "kind": t, "name": name, "id": sid})
    return out


def _ph_of(el):
    if local(el.tag) != "sp":
        return None
    nv = el.find(qn(NS_P, "nvSpPr"))
    if nv is None:
        return None
    nvpr = nv.find(qn(NS_P, "nvPr"))
    if nvpr is None:
        return None
    ph = nvpr.find(qn(NS_P, "ph"))
    if ph is None:
        return None
    return {"type": ph.get("type") or "", "idx": ph.get("idx")}


def _find_title(spTree):
    for el in list(spTree):
        if local(el.tag) != "sp":
            continue
        ph = _ph_of(el)
        if ph is not None and ph["type"] in ("title", "ctrTitle"):
            return el
    for el in list(spTree):
        if local(el.tag) == "sp" and _shape_name(el).lower() == "title":
            return el
    return None


def _find_body(spTree):
    for el in list(spTree):
        if local(el.tag) != "sp":
            continue
        ph = _ph_of(el)
        if ph is not None and (ph["type"] in ("body", "obj", "subTitle") or
                               (ph["type"] == "" and ph.get("idx") not in (None, ""))):
            return el
    for el in list(spTree):
        if local(el.tag) == "sp" and _shape_name(el).lower() in (
                "content", "subtitle", "column 1", "column 2"):
            return el
    return None


def _shape_name(el):
    for cand in ("nvSpPr", "nvPicPr", "nvGraphicFramePr", "nvGrpSpPr"):
        nv = el.find(qn(NS_P, cand))
        if nv is not None:
            cn = nv.find(qn(NS_P, "cNvPr"))
            if cn is not None:
                return cn.get("name", "") or ""
    return ""


def _max_shape_id(root):
    ids = [1]
    for el in root.iter(qn(NS_P, "cNvPr")):
        try:
            ids.append(int(el.get("id")))
        except (TypeError, ValueError):
            pass
    return max(ids)


def _slide_text(el):
    return "".join((t.text or "") for t in el.iter(qn(NS_A, "t")))


# --------------------------------------------------------------------------- #
# 段落改写（保留原 pPr 与首个 run 的 rPr）
# --------------------------------------------------------------------------- #
def _txbody(el):
    return el.find(qn(NS_P, "txBody")) if local(el.tag) == "sp" else None


def _new_run_like(tpl_rpr, text):
    r = ET.Element(qn(NS_A, "r"))
    if tpl_rpr is not None:
        r.append(copy.deepcopy(tpl_rpr))
    t = ET.SubElement(r, qn(NS_A, "t"))
    t.text = text
    if text != text.strip():
        t.set(XML_SPACE, "preserve")
    return r


def _make_para_like(tpl_p, text, level=None):
    p = ET.Element(qn(NS_A, "p"))
    tpl_ppr, tpl_rpr, tpl_end = None, None, None
    if tpl_p is not None:
        tpl_ppr = tpl_p.find(qn(NS_A, "pPr"))
        for c in list(tpl_p):
            if local(c.tag) in ("r", "fld"):
                tpl_rpr = c.find(qn(NS_A, "rPr"))
                break
        tpl_end = tpl_p.find(qn(NS_A, "endParaRPr"))
    ppr = copy.deepcopy(tpl_ppr) if tpl_ppr is not None else None
    if ppr is not None:
        if level is not None:
            if level:
                ppr.set("lvl", str(int(level)))
            elif ppr.get("lvl") is not None:
                del ppr.attrib["lvl"]
    elif level:
        ppr = ET.Element(qn(NS_A, "pPr"), {"lvl": str(int(level))})
    if ppr is not None:
        p.append(ppr)
    p.append(_new_run_like(tpl_rpr, text))
    if tpl_end is not None:
        p.append(copy.deepcopy(tpl_end))
    return p


def _set_para_text(p, text):
    runs = [c for c in list(p) if local(c.tag) in ("r", "fld")]
    if not runs:
        r = _new_run_like(None, text)
        endp = p.find(qn(NS_A, "endParaRPr"))
        if endp is not None:
            p.insert(list(p).index(endp), r)
        else:
            p.append(r)
        return
    for c in runs[1:]:
        p.remove(c)
    r = runs[0]
    t = r.find(qn(NS_A, "t"))
    if t is None:
        t = ET.SubElement(r, qn(NS_A, "t"))
    t.text = text
    if text != text.strip():
        t.set(XML_SPACE, "preserve")


def _rewrite_paragraphs(el, lines):
    """lines: [str] 或 [{"text":..,"level":..}]；保留模板段落格式。"""
    tb = _txbody(el)
    if tb is None:
        return False, "no_txbody"
    paras = tb.findall(qn(NS_A, "p"))
    tpl = paras[0] if paras else None
    for p in paras:
        tb.remove(p)
    for ln in lines:
        if isinstance(ln, dict):
            txt, lvl = str(ln.get("text", "")), ln.get("level")
        else:
            txt, lvl = str(ln), None
        tb.append(_make_para_like(tpl, txt, lvl))
    return True, None


# --------------------------------------------------------------------------- #
# 备用几何
# --------------------------------------------------------------------------- #
def _read_geom(el):
    g = K._read_xfrm(el)
    if g:
        return g
    if local(el.tag) == "graphicFrame":
        xf = el.find(qn(NS_P, "xfrm"))
        if xf is not None:
            off, ext = xf.find(qn(NS_A, "off")), xf.find(qn(NS_A, "ext"))
            if off is not None and ext is not None:
                return {"x": int(off.get("x")) / K.EMU_IN, "y": int(off.get("y")) / K.EMU_IN,
                        "w": int(ext.get("cx")) / K.EMU_IN, "h": int(ext.get("cy")) / K.EMU_IN}
    return None


# --------------------------------------------------------------------------- #
# 各操作
# --------------------------------------------------------------------------- #
def op_replace_text(parts, model, slide_no, old, new):
    slide_part = model["slide_parts"][slide_no - 1]
    root = ET.fromstring(parts[slide_part])
    n = 0
    for t in root.iter(qn(NS_A, "t")):
        if t.text and old in t.text:
            n += t.text.count(old)
            t.text = t.text.replace(old, new)
    if n == 0:
        return {"ok": False, "reason": "text_not_found", "slide": slide_no}, parts
    parts[slide_part] = _serialize(root)
    return {"ok": True, "slide": slide_no, "replaced": n,
            "summary": "replace-text %r -> %r on slide %d (%d occurrences)" % (old, new, slide_no, n)}, parts


def op_set_title(parts, model, slide_no, text, dry=False):
    slide_part = model["slide_parts"][slide_no - 1]
    root = ET.fromstring(parts[slide_part])
    tree = _sp_tree(root)
    el = _find_title(tree)
    if el is None:
        return {"ok": False, "reason": "title_shape_not_found", "slide": slide_no}, parts
    tb = _txbody(el)
    paras = tb.findall(qn(NS_A, "p")) if tb is not None else []
    if not paras:
        ok, why = _rewrite_paragraphs(el, [text])
        if not ok:
            return {"ok": False, "reason": why, "slide": slide_no}, parts
    else:
        _set_para_text(paras[0], text)
        for p in paras[1:]:
            tb.remove(p)
    parts[slide_part] = _serialize(root)
    return {"ok": True, "slide": slide_no, "title": text,
            "summary": "set-title on slide %d: %s" % (slide_no, text[:60])}, parts


def op_set_bullets(parts, model, slide_no, bullets, dry=False):
    slide_part = model["slide_parts"][slide_no - 1]
    if not bullets:
        return {"ok": False, "reason": "empty_bullets", "slide": slide_no}, parts
    root = ET.fromstring(parts[slide_part])
    tree = _sp_tree(root)
    el = _find_body(tree)
    if el is None:
        return {"ok": False, "reason": "body_shape_not_found", "slide": slide_no}, parts
    ok, why = _rewrite_paragraphs(el, bullets)
    if not ok:
        return {"ok": False, "reason": why, "slide": slide_no}, parts
    parts[slide_part] = _serialize(root)
    return {"ok": True, "slide": slide_no, "bullets": len(bullets),
            "summary": "set-bullets on slide %d (%d items)" % (slide_no, len(bullets))}, parts


def op_set_notes(parts, model, slide_no, notes, dry=False):
    slide_part = model["slide_parts"][slide_no - 1]
    rels = K.parse_rels(parts, slide_part)
    notes_part = None
    for r in rels.values():
        if r["type"].endswith("/notesSlide"):
            notes_part = K.resolve_target(slide_part, r["target"])
            break
    root = ET.fromstring(parts[slide_part])
    body_text = _slide_text(root)
    nb = K.check_notes(notes, body_text)
    if not nb.get("ok"):
        return {"ok": False, "reason": str(nb.get("reason") or "notes_invalid"), "detail": nb,
                "slide": slide_no}, parts
    if notes_part and notes_part in parts:
        nroot = ET.fromstring(parts[notes_part])
        ntb = None
        for sp in nroot.iter(qn(NS_P, "sp")):
            if _ph_of(sp) is not None or _shape_name(sp).lower() == "notes placeholder":
                ntb = _txbody(sp)
                if ntb is not None:
                    break
        if ntb is None:
            parts[notes_part] = K.notes_xml(notes).encode("utf-8")
        else:
            lines = notes.replace("\r\n", "\n").split("\n")
            paras = ntb.findall(qn(NS_A, "p"))
            tpl = paras[0] if paras else None
            for p in paras:
                ntb.remove(p)
            for ln in lines:
                ntb.append(_make_para_like(tpl, ln))
            parts[notes_part] = _serialize(nroot)
    else:
        state = {"notes_idx": K._max_num_part(parts, r"ppt/notesSlides/notesSlide(\d+)\.xml$")}
        notes_part = K.ensure_notes(parts, model, slide_part, notes, state)
        K.add_relationships(parts, slide_part,
                            [(K.REL_TYPES["notesSlide"], posixpath.relpath(notes_part, "ppt/slides"))])
    return {"ok": True, "slide": slide_no, "notes_part": notes_part, "notes_len": len(notes),
            "summary": "set-notes on slide %d (%d chars)" % (slide_no, len(notes))}, parts


def op_set_figure(parts, model, slide_no, image, caption=None, box=None, caption_box=None):
    slide_part = model["slide_parts"][slide_no - 1]
    if not image or not os.path.exists(image):
        return {"ok": False, "reason": "image_not_found", "slide": slide_no}, parts
    root = ET.fromstring(parts[slide_part])
    tree = _sp_tree(root)
    old_pic = None
    for el in list(tree):
        if local(el.tag) == "pic":
            old_pic = el
            break
    bx = box or (_read_geom(old_pic) if old_pic is not None else None) or {"x": 8.25, "y": 1.5, "w": 4.45, "h": 4.5}
    if old_pic is not None:
        tree.remove(old_pic)
    for s in _shape_els(tree):
        if s["kind"] == "sp" and s["name"].lower() == "caption":
            tree.remove(s["el"])
    state = {"image_idx": K._max_num_part(parts, r"ppt/media/image(\d+)\.[A-Za-z0-9]+$")}
    try:
        media_part = K.ensure_media(parts, image, state)
    except Exception as e:
        return {"ok": False, "reason": "figure_embed_failed: %s" % e, "slide": slide_no}, parts
    rid = K.add_relationships(parts, slide_part,
                              [(K.REL_TYPES["image"], posixpath.relpath(media_part, "ppt/slides"))])[0]
    iw, ih = K._image_dims(image)
    w_in, h_in = K.contain_fit(iw, ih, bx["w"], bx["h"])
    fx = bx["x"] + (bx["w"] - w_in) / 2.0
    fy = bx["y"] + (bx["h"] - h_in) / 2.0
    sid = _max_shape_id(root)
    tree.append(_frag(K.pic_xml(sid + 1, "figure", rid, fx, fy, w_in, h_in, descr=(caption or "")[:200])))
    out = {"ok": True, "slide": slide_no, "media": media_part, "w_in": round(w_in, 3), "h_in": round(h_in, 3)}
    if caption:
        cb = caption_box or {"x": bx["x"], "y": round(bx["y"] + bx["h"] + 0.05, 3), "w": bx["w"], "h": 0.85}
        fl, fe = K._theme_names(model, "body")
        cap_xml = K.txbox_xml(sid + 2, "caption", cb["x"], cb["y"], cb["w"], cb["h"],
                              [K.p_xml(caption, 10, italic=True, color="595959", font_latin=fl, font_ea=fe,
                                       space_after=0)], anchor="t")
        tree.append(_frag(cap_xml))
        out["caption"] = caption
    parts[slide_part] = _serialize(root)
    out["summary"] = "set-figure on slide %d: %s" % (slide_no, os.path.basename(image))
    return out, parts


def op_delete_shape(parts, model, slide_no, name=None, sid=None):
    slide_part = model["slide_parts"][slide_no - 1]
    root = ET.fromstring(parts[slide_part])
    tree = _sp_tree(root)
    hit = None
    for s in _shape_els(tree):
        if (name and s["name"].lower() == name.lower()) or (sid and s["id"] == sid):
            hit = s
            break
    if hit is None:
        return {"ok": False, "reason": "shape_not_found", "slide": slide_no}, parts
    tree.remove(hit["el"])
    parts[slide_part] = _serialize(root)
    return {"ok": True, "slide": slide_no, "deleted": hit["name"],
            "summary": "delete-shape %r on slide %d" % (hit["name"], slide_no)}, parts


def _move_sldid_after(parts, pres_part, after):
    txt = parts[pres_part].decode("utf-8", errors="replace")
    if "<p:sldIdLst>" not in txt:
        return
    a = txt.index("<p:sldIdLst>") + len("<p:sldIdLst>")
    b = txt.index("</p:sldIdLst>")
    items = re.findall(r"<p:sldId\b[^>]*/>", txt[a:b])
    if not items:
        return
    new = items.pop()
    pos = max(0, min(len(items), after))
    items.insert(pos, new)
    txt = txt[:a] + "".join(items) + txt[b:]
    parts[pres_part] = txt.encode("utf-8")


def op_add_slide(parts, model, after, spec):
    state = {
        "slide_idx": K._max_num_part(parts, r"ppt/slides/slide(\d+)\.xml$"),
        "notes_idx": K._max_num_part(parts, r"ppt/notesSlides/notesSlide(\d+)\.xml$"),
        "image_idx": K._max_num_part(parts, r"ppt/media/image(\d+)\.[A-Za-z0-9]+$"),
        "sld_id": K._max_sld_id(parts, model["pres_part"]),
        "slide_parts": [],
    }
    log = K.build_slide_into(parts, model, spec, state)
    if after is not None:
        _move_sldid_after(parts, model["pres_part"], after)
    total = len(model["slide_parts"]) + 1
    return {"ok": True, "slide": after + 1 if after is not None else total, "new_slide_part": log["slide_part"],
            "layout": log.get("template_layout"), "inheritance": log["inheritance"],
            "warnings": log.get("warnings") or [],
            "summary": "add-slide %s after slide %s" % (log["slide_part"], after)}, parts


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _diff_parts(before, after):
    changed = []
    for k in sorted(set(before) | set(after)):
        if before.get(k) != after.get(k):
            changed.append(k)
    return changed


def _load_json_list(path):
    with open(path, encoding="utf-8") as f:
        v = json.load(f)
    if isinstance(v, dict):
        v = v.get("bullets") or v.get("lines") or []
    return v


def run(argv=None):
    ap = argparse.ArgumentParser(description="PPTX 定点编辑（纯标准库）")
    ap.add_argument("deck")
    ap.add_argument("op", choices=["replace-text", "set-title", "set-bullets", "set-notes",
                                   "set-figure", "delete-shape", "add-slide"])
    ap.add_argument("--slide", type=int, default=None)
    ap.add_argument("--old", default=None)
    ap.add_argument("--new", default=None)
    ap.add_argument("--text", default=None)
    ap.add_argument("--bullets", default=None, help="JSON 文件：字符串数组或 [{text,level}]")
    ap.add_argument("--notes-file", default=None)
    ap.add_argument("--image", default=None)
    ap.add_argument("--caption", default=None)
    ap.add_argument("--box", default=None, help="x,y,w,h（英寸）")
    ap.add_argument("--name", default=None)
    ap.add_argument("--id", type=int, default=None)
    ap.add_argument("--after", type=int, default=None)
    ap.add_argument("--spec", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--versions", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    op = args.op
    if not os.path.exists(args.deck):
        print(json.dumps({"ok": False, "reason": "deck_not_found", "deck": args.deck}, ensure_ascii=False))
        return 0
    with open(args.deck, "rb") as f:
        sha_before = _sha(f.read())
    try:
        parts = K.load_parts(args.deck)
        model = K.build_model(parts)
    except Exception as e:
        print(json.dumps({"ok": False, "reason": "deck_unreadable: %s" % e}, ensure_ascii=False))
        return 0
    before = dict(parts)
    ns = len(model["slide_parts"])
    res = {"ok": False, "reason": "unknown_op"}
    try:
        if op == "add-slide":
            if not args.spec or not os.path.exists(args.spec):
                res = {"ok": False, "reason": "spec_not_found"}
            else:
                with open(args.spec, encoding="utf-8") as f:
                    spec = json.load(f)
                if isinstance(spec.get("slides"), list):
                    spec = spec["slides"][0] if spec["slides"] else spec
                after = args.after if args.after is not None else ns
                res, parts = op_add_slide(parts, model, after, spec)
        else:
            if args.slide is None or not (1 <= args.slide <= ns):
                res = {"ok": False, "reason": "slide_out_of_range", "slide": args.slide, "slides": ns}
            elif op == "replace-text":
                if args.old is None or args.new is None:
                    res = {"ok": False, "reason": "missing_old_or_new"}
                else:
                    res, parts = op_replace_text(parts, model, args.slide, args.old, args.new)
            elif op == "set-title":
                if args.text is None:
                    res = {"ok": False, "reason": "missing_text"}
                else:
                    res, parts = op_set_title(parts, model, args.slide, args.text)
            elif op == "set-bullets":
                if not args.bullets or not os.path.exists(args.bullets):
                    res = {"ok": False, "reason": "bullets_file_not_found"}
                else:
                    res, parts = op_set_bullets(parts, model, args.slide, _load_json_list(args.bullets))
            elif op == "set-notes":
                notes = args.text
                err = None
                if args.notes_file:
                    if not os.path.exists(args.notes_file):
                        err = "notes_file_not_found"
                    else:
                        with open(args.notes_file, encoding="utf-8") as f:
                            notes = f.read()
                if err:
                    res = {"ok": False, "reason": err}
                elif notes is None:
                    res = {"ok": False, "reason": "missing_notes"}
                else:
                    res, parts = op_set_notes(parts, model, args.slide, notes)
            elif op == "set-figure":
                box = None
                err = None
                if args.box:
                    try:
                        x, y, w, h = [float(v) for v in args.box.split(",")]
                        box = {"x": x, "y": y, "w": w, "h": h}
                    except Exception:
                        err = "bad_box"
                if err:
                    res = {"ok": False, "reason": err}
                else:
                    res, parts = op_set_figure(parts, model, args.slide, args.image, args.caption, box=box)
            elif op == "delete-shape":
                if args.name is None and args.id is None:
                    res = {"ok": False, "reason": "missing_name_or_id"}
                else:
                    res, parts = op_delete_shape(parts, model, args.slide, args.name, args.id)
    except Exception as e:
        res = {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}

    changed = _diff_parts(before, parts) if res.get("ok") else []
    if res.get("ok"):
        # 写后自检：结果包必须能被重新解析，且指纹可算
        try:
            out_path = args.out or args.deck
            if not args.dry_run:
                tmp = out_path + ".tmp"
                K.write_package(parts, tmp)
                os.replace(tmp, out_path)
                chk = K.load_parts(out_path)
                K.build_model(chk)
                with open(out_path, "rb") as f:
                    sha_after = _sha(f.read())
            else:
                sha_after = sha_before
            res.update({"changed_parts": changed, "sha256_before": sha_before, "sha256_after": sha_after,
                        "out": args.out or args.deck, "dry_run": bool(args.dry_run),
                        "template_fingerprint": K.template_fingerprint(parts)["sha256"]})
        except Exception as e:
            res = {"ok": False, "reason": "write_or_reparse_failed: %s" % e}
    if res.get("ok") and not args.dry_run:
        vpath = args.versions or os.path.join(os.path.dirname(os.path.abspath(args.out or args.deck)),
                                              "versions.jsonl")
        row = {"ts": _now(), "op": op, "slide": res.get("slide"), "summary": res.get("summary", ""),
               "file_sha256_before": sha_before, "file_sha256_after": res.get("sha256_after"),
               "changed_parts": changed}
        try:
            with open(vpath, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            res["versions_row"] = row
            res["versions"] = vpath
        except Exception as e:
            res["versions_write_error"] = str(e)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def main():
    try:
        return run()
    except SystemExit:
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as e:
        sys.exit(0 if e.code is None else 0)
