#!/usr/bin/env python3
"""deck_verify.py — 纯标准库反解析验收：把生成的 .pptx 拆回结构与文字，逐项打 PASS/FAIL。

校验项（与 deck_build / deck_edit 完全独立的解析路径：读 zip → 解析 XML → 继承链回溯）：
  readable            包可读、presentation/slide/notes 关系完整
  spec_match          （给 --spec）标题/要点/备注/图注与规格逐项一致
  slide_count         （给 --spec）页数与规格一致（保留既有页时按 既有+新增 计）
  title_present       每页都有非空标题
  placeholder_used    （给 --template）至少用到版式占位符继承，记录继承来源 layout/master/default
  geometry_in_page    所有形状（含继承几何）在页面范围内
  budget_recheck      按「生效字号 × 有效盒高」复算是否溢出（标题允许换行但提示）
  notes_gate          每页备注存在、≥24 字、≤800 字、不是正文复述
  figure_embedded     （规格含图）图片部件真实存在且非空、在页内、保持宽高比
  evidence_numbers    （给 --paper）主张文本里的数字与图表号必须在论文文本中逐字出现
  template_preserved  （给 --template）母版/版式/主题/notesMaster 字节指纹与模板一致
diff 模式：deck_verify.py a.pptx b.pptx --diff 逐页比较两包（编辑操作是否只动目标页、内容是否落地）。

退出码恒 0；结论写 JSON（ok + checks + slides）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import deck_build as K  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

NUM_RE = re.compile(r"\d+(?:\.\d+)?")
REF_RE = re.compile(r"(Figure|Fig\.?|Table)\s*(\d+)", re.I)


def _img_size_bytes(data):
    """从图片字节读宽高（PNG/JPEG）。"""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if data[:2] == b"\xff\xd8":
            i = 2
            n = len(data)
            while i + 9 < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(data[i + 5:i + 7], "big")
                    w = int.from_bytes(data[i + 7:i + 9], "big")
                    return w, h
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = int.from_bytes(data[i + 2:i + 4], "big")
                i += 2 + seg
    except Exception:
        pass
    return None


def _strip_page_anchors(text):
    """去掉 pdf_extract 的 '===== PAGE n =====' 锚点，避免页号污染数字白名单。"""
    return re.sub(r"(?m)^\s*=====\s*PAGE\s+\d+\s*=====\s*$", "", text or "")


def _ws(s):
    return re.sub(r"\s+", "", s or "")


def _norm_ref(kind, num):
    k = "Table" if kind.lower().startswith("tab") else "Figure"
    return "%s %s" % (k, int(num))


def extract_numbers(text):
    return NUM_RE.findall(text or "")


def extract_refs(text):
    out = set()
    for m in REF_RE.finditer(text or ""):
        out.add(_norm_ref(m.group(1), m.group(2)))
    return out


# --------------------------------------------------------------------------- #
# 形状级复算
# --------------------------------------------------------------------------- #
def _is_title_shape(sh):
    ph = sh.get("ph")
    if ph is not None and (ph.get("type") or "") in ("title", "ctrTitle"):
        return True
    return (sh.get("name") or "").lower() == "title"


def _para_size(p, sh):
    szs = [r.get("sz") for r in (p.get("runs") or []) if r.get("sz")]
    if szs:
        return float(max(szs))
    return float(sh.get("default_sz") or 18.0)


def recheck_shape(sh):
    """按解析出的几何/内边距/生效字号复算文本高度。返回 None（无文本）或 dict。"""
    g = sh.get("geom")
    if not g:
        return None
    paras = [p for p in (sh.get("paras") or []) if (p.get("text") or "").strip()]
    if not paras:
        return None
    ins = sh.get("insets") or {"l": 0.1, "t": 0.05, "r": 0.1, "b": 0.05}
    ew, eh = K.eff_box(g["w"], g["h"], (ins.get("l", 0.1), ins.get("t", 0.05),
                                        ins.get("r", 0.1), ins.get("b", 0.05)))
    lines_total, need = 0, 0.0
    sizes = []
    for i, p in enumerate(paras):
        sz = _para_size(p, sh)
        sizes.append(sz)
        ln = K.measure_lines(p["text"], ew, sz)
        lines_total += ln
        need += ln * sz * K.LINE_SPACING
        if i < len(paras) - 1:
            need += K.PARA_SPACING_PT
    avail = eh * 72.0
    title = _is_title_shape(sh)
    fits = (lines_total <= 2) if title else (need <= avail * 1.02)
    return {"name": sh.get("name"), "font_pt": max(sizes), "lines": lines_total,
            "need_pt": round(need, 1), "avail_pt": round(avail, 1), "fits": bool(fits),
            "is_title": title, "geom": g, "geom_source": sh.get("geom_source")}


# --------------------------------------------------------------------------- #
# 主校验
# --------------------------------------------------------------------------- #
def verify(deck_path, spec=None, template=None, paper_text=None, require_placeholder=True):
    checks = []

    def add(name, status, detail=None):
        checks.append({"name": name, "status": status, "detail": detail if detail is not None else {}})

    try:
        parts = K.load_parts(deck_path)
        model = K.build_model(parts)
        res = K.resolve_parts(parts)
        slides = res["slides"]
        sw, sh_ = model["slide_w"], model["slide_h"]
        add("readable", "PASS", {"slides": len(slides), "parts": len(parts),
                                 "slide_size_in": [round(sw, 3), round(sh_, 3)]})
    except Exception as e:
        add("readable", "FAIL", {"error": "%s: %s" % (type(e).__name__, e)})
        return {"ok": False, "checks": checks, "summary": {"pass": 0, "fail": 1, "warn": 0}}

    slide_reports = []
    evidence_fail = []
    paper_tokens = set(extract_numbers(paper_text)) if paper_text else None
    paper_refs = extract_refs(paper_text) if paper_text else None

    planned = (spec or {}).get("slides") or []
    kept = len(model["slide_parts"]) - len(planned) if spec else 0

    # ---- 逐页 ----
    for i, sl in enumerate(slides):
        rep = {"no": i + 1, "part": sl["part"], "layout": sl["layout_name"],
               "placeholders_used": sl.get("used_placeholders") or [],
               "inheritance": "placeholder" if sl.get("used_placeholders") else "explicit",
               "shapes": [], "notes_len": len((sl.get("notes") or "").strip()), "issues": []}
        texts_claim = []
        for shp in sl["shapes"]:
            g = shp.get("geom") or {}
            nm = shp.get("name") or ""
            entry = {"name": nm, "kind": shp.get("kind"), "ph": shp.get("ph"),
                     "geom_source": shp.get("geom_source"), "geom": g,
                     "text": (shp.get("text") or "")[:120]}
            # 几何在页内
            if g:
                if (g["x"] < -0.02 or g["y"] < -0.02 or g["x"] + g["w"] > sw + 0.02
                        or g["y"] + g["h"] > sh_ + 0.02):
                    rep["issues"].append({"issue": "shape_out_of_page", "name": nm, "geom": g})
            # 文本预算复算
            rb = recheck_shape(shp)
            if rb is not None:
                entry["recheck"] = rb
                if not rb["fits"]:
                    rep["issues"].append({"issue": "title_long" if rb["is_title"] else "text_overflow",
                                          "name": nm, "need_pt": rb["need_pt"], "avail_pt": rb["avail_pt"],
                                          "font_pt": rb["font_pt"]})
            if shp.get("kind") == "pic":
                ip = shp.get("image_part")
                ip_ok = bool(ip and ip in parts and len(parts[ip]) > 0)
                entry["image_part"] = ip
                entry["image_ok"] = ip_ok
                if not ip_ok:
                    rep["issues"].append({"issue": "image_part_missing", "name": nm, "image_part": ip})
                else:
                    dims = _img_size_bytes(parts[ip])
                    if dims and g and g["h"] > 0:
                        src_ratio = dims[0] / float(dims[1])
                        out_ratio = g["w"] / g["h"]
                        if abs(out_ratio - src_ratio) / max(1e-6, src_ratio) > 0.03:
                            rep["issues"].append({"issue": "image_aspect_distorted",
                                                  "name": nm, "src_ratio": round(src_ratio, 3),
                                                  "out_ratio": round(out_ratio, 3)})
            if shp.get("kind") == "table":
                rows = shp.get("rows") or []
                entry["table_rows"] = len(rows)
                if rows:
                    texts_claim.append(" ".join(" ".join(str(c) for c in r) for r in rows))
            # claim 文本：除页码外全部纳入证据检查
            if nm.lower() not in ("pageno", "page number") and shp.get("text"):
                texts_claim.append(shp["text"])
            rep["shapes"].append(entry)
        rep["n_shapes"] = len(sl["shapes"])
        rep["title"] = _slide_title(sl)
        rep["notes_ok"] = K.check_notes(sl.get("notes") or "", _slide_body_text(sl))

        # 证据核对
        if paper_tokens is not None:
            claim = "\n".join(texts_claim)
            miss_num = sorted({x for x in extract_numbers(claim) if x not in paper_tokens})
            miss_ref = sorted({r for r in extract_refs(claim) if r not in paper_refs})
            if miss_num or miss_ref:
                evidence_fail.append({"slide": i + 1, "missing_numbers": miss_num, "missing_refs": miss_ref})
        slide_reports.append(rep)

    # ---- 汇总各项 ----
    # spec_match
    if spec:
        mism = []
        for k, planned_sl in enumerate(planned):
            idx = kept + k
            if idx >= len(slides):
                mism.append({"slide": idx + 1, "issue": "missing_in_deck"})
                continue
            sl = slides[idx]
            t_act = _ws(_slide_title(sl))
            t_exp = _ws(str(planned_sl.get("title") or ""))
            if t_act != t_exp:
                mism.append({"slide": idx + 1, "issue": "title_mismatch", "expected": t_exp, "actual": t_act})
            exp_b = _spec_bullets(planned_sl)
            act_b = _detail_paras(sl)
            if exp_b and [_ws(x) for x in act_b] != [_ws(x) for x in exp_b]:
                mism.append({"slide": idx + 1, "issue": "bullets_mismatch", "expected": len(exp_b),
                             "actual": len(act_b)})
            n_exp = _ws(str(planned_sl.get("notes") or ""))
            n_act = _ws(sl.get("notes") or "")
            if n_exp != n_act:
                mism.append({"slide": idx + 1, "issue": "notes_mismatch",
                             "expected_len": len(n_exp), "actual_len": len(n_act)})
            fig = planned_sl.get("figure")
            if isinstance(fig, dict):
                pics = [s for s in sl["shapes"] if s.get("kind") == "pic"]
                if not pics:
                    mism.append({"slide": idx + 1, "issue": "figure_missing_in_deck"})
                cap = fig.get("caption")
                if cap and _ws(cap) not in _ws(" ".join(s.get("text", "") for s in sl["shapes"])):
                    mism.append({"slide": idx + 1, "issue": "caption_mismatch"})
            cols = planned_sl.get("columns")
            if cols:
                exp_c = [x for c in cols[:2] for x in _spec_bullets({"bullets": c})]
                if [_ws(x) for x in act_b] != [_ws(x) for x in exp_c]:
                    mism.append({"slide": idx + 1, "issue": "columns_mismatch"})
        add("spec_match", "PASS" if not mism else "FAIL", {"mismatches": mism})
        total_exp = kept + len(planned)
        add("slide_count", "PASS" if total_exp == len(slides) else "FAIL",
            {"expected": total_exp, "actual": len(slides), "kept_existing": kept})
    else:
        add("slide_count", "PASS" if slides else "FAIL", {"actual": len(slides)})

    # title_present
    no_title = [r["no"] for r in slide_reports if not r["title"]]
    add("title_present", "PASS" if not no_title else "FAIL", {"missing_title_slides": no_title})

    # placeholder_used
    n_inh = sum(1 for r in slide_reports if r["inheritance"] == "placeholder")
    srcs = {}
    for r in slide_reports:
        for p in r["placeholders_used"]:
            srcs[p.get("geom_source", "default")] = srcs.get(p.get("geom_source", "default"), 0) + 1
    if template and require_placeholder:
        st = "PASS" if n_inh > 0 else "FAIL"
        add("placeholder_used", st, {"slides_with_inheritance": n_inh, "of": len(slide_reports),
                                     "geom_sources": srcs, "template": os.path.basename(template)})
    else:
        add("placeholder_used", "PASS" if n_inh > 0 else "WARN",
            {"slides_with_inheritance": n_inh, "of": len(slide_reports), "geom_sources": srcs})

    # geometry_in_page
    oob = [{"slide": r["no"], **x} for r in slide_reports for x in r["issues"] if x["issue"] == "shape_out_of_page"]
    add("geometry_in_page", "PASS" if not oob else "FAIL", {"violations": oob})

    # budget_recheck
    over = [{"slide": r["no"], **x} for r in slide_reports for x in r["issues"]
            if x["issue"] in ("text_overflow", "title_long")]
    hard = [x for x in over if x["issue"] == "text_overflow"]
    soft = [x for x in over if x["issue"] == "title_long"]
    st = "FAIL" if hard else ("WARN" if soft else "PASS")
    add("budget_recheck", st, {"text_overflow": hard, "title_long": soft,
                               "shapes_checked": sum(1 for r in slide_reports for s in r["shapes"] if s.get("recheck"))})

    # notes_gate
    bad_notes = []
    for r, sl in zip(slide_reports, slides):
        nb = K.check_notes(sl.get("notes") or "", _slide_body_text(sl))
        if not nb.get("ok"):
            bad_notes.append({"slide": r["no"], **nb})
    add("notes_gate", "PASS" if not bad_notes else "FAIL", {"violations": bad_notes})

    # figure_embedded
    if spec:
        need_fig = [k + 1 for k, p in enumerate(planned) if isinstance(p.get("figure"), dict)]
        got_fig = []
        bad_fig = []
        for k in need_fig:
            idx = kept + k - 1
            if idx >= len(slides):
                bad_fig.append({"slide": k, "issue": "slide_missing"})
                continue
            sl = slides[idx]
            pics = [s for s in sl["shapes"] if s.get("kind") == "pic"]
            if not pics:
                bad_fig.append({"slide": k, "issue": "no_pic"})
                continue
            for p in pics:
                ip = p.get("image_part")
                ok = bool(ip and ip in parts and len(parts[ip]) > 0)
                if ok:
                    got_fig.append({"slide": kept + k, "image_part": ip, "bytes": len(parts[ip]),
                                    "w_in": round(p["geom"]["w"], 3), "h_in": round(p["geom"]["h"], 3)})
                else:
                    bad_fig.append({"slide": k, "issue": "image_part_missing", "image_part": ip})
        add("figure_embedded", "PASS" if not bad_fig else "FAIL",
            {"expected_figure_slides": len(need_fig), "embedded": got_fig, "violations": bad_fig})

    # evidence_numbers
    if paper_tokens is not None:
        add("evidence_numbers", "PASS" if not evidence_fail else "FAIL",
            {"violations": evidence_fail, "paper_tokens": len(paper_tokens),
             "paper_refs": sorted(paper_refs)})

    # template_preserved
    if template and os.path.exists(template):
        tparts = K.load_parts(template)
        fp_t = K.template_fingerprint(tparts)["sha256"]
        fp_o = K.template_fingerprint(parts)["sha256"]
        add("template_preserved", "PASS" if fp_t == fp_o else "FAIL",
            {"template_fp": fp_t, "output_fp": fp_o})

    n_fail = sum(1 for c in checks if c["status"] == "FAIL")
    n_warn = sum(1 for c in checks if c["status"] == "WARN")
    n_pass = sum(1 for c in checks if c["status"] == "PASS")
    return {"ok": n_fail == 0, "deck": deck_path, "checks": checks,
            "summary": {"pass": n_pass, "fail": n_fail, "warn": n_warn},
            "slides": slide_reports}


# --------------------------------------------------------------------------- #
# 从解析结果取字段
# --------------------------------------------------------------------------- #
def _slide_title(sl):
    for sh in sl["shapes"]:
        if _is_title_shape(sh) and (sh.get("text") or "").strip():
            return sh["text"].strip()
    for sh in sl["shapes"]:
        if sh.get("kind") == "sp" and (sh.get("text") or "").strip():
            return sh["text"].strip().split("\n")[0]
    return ""


def _slide_body_text(sl):
    parts = []
    for sh in sl["shapes"]:
        nm = (sh.get("name") or "").lower()
        if nm == "pageno" or _is_title_shape(sh):
            continue
        if sh.get("kind") == "pic":
            continue
        # 标题页副标题按正文计
        if nm in ("subtitle",):
            parts.append(sh.get("text") or "")
        elif sh.get("kind") == "table":
            parts.append(sh.get("text") or "")
        elif sh.get("text") and (sh.get("ph") is not None or nm in ("content", "caption", "column 1", "column 2")):
            parts.append(sh["text"])
    return " ".join(p for p in parts if p)


def _detail_paras(sl):
    out = []
    for sh in sl["shapes"]:
        if sh.get("kind") != "sp":
            continue
        ph = sh.get("ph")
        nm = (sh.get("name") or "").lower()
        if _is_title_shape(sh):
            continue
        if ph is not None and (
                (ph.get("type") or "") in ("body", "obj", "subTitle")
                or ((ph.get("type") or "") == "" and ph.get("idx") not in (None, ""))):
            out.extend(p["text"] for p in (sh.get("paras") or []) if p.get("text", "").strip())
        elif nm.startswith("column") or nm == "content":
            out.extend(p["text"] for p in (sh.get("paras") or []) if p.get("text", "").strip())
    return out


def _spec_bullets(planned_sl):
    b = planned_sl.get("bullets") or []
    if isinstance(b, str):
        b = [b]
    out = []
    for x in b:
        if isinstance(x, dict):
            out.append(str(x.get("text", "")))
        else:
            out.append(str(x))
    return out


# --------------------------------------------------------------------------- #
# diff 模式
# --------------------------------------------------------------------------- #
def diff_decks(a_path, b_path):
    pa, pb = K.resolve_package(a_path), K.resolve_package(b_path)
    rows = []
    issues = []

    def sig(sl):
        shapes = []
        for s in sl["shapes"]:
            shapes.append({"kind": s.get("kind"), "name": s.get("name"),
                           "text": (s.get("text") or "").strip(),
                           "geom": {k: round(v, 3) for k, v in (s.get("geom") or {}).items()},
                           "image_part": s.get("image_part"),
                           "rows": s.get("rows") if s.get("kind") == "table" else None})
        return {"layout": sl["layout_name"], "shapes": shapes,
                "notes": (sl.get("notes") or "").strip(),
                "inheritance": "placeholder" if sl.get("used_placeholders") else "explicit"}

    if len(pa["slides"]) != len(pb["slides"]):
        issues.append({"issue": "slide_count_changed", "a": len(pa["slides"]), "b": len(pb["slides"])})
    for i in range(max(len(pa["slides"]), len(pb["slides"]))):
        sa = sig(pa["slides"][i]) if i < len(pa["slides"]) else None
        sb = sig(pb["slides"][i]) if i < len(pb["slides"]) else None
        row = {"slide": i + 1, "changed": sa != sb}
        if sa and sb:
            row["changed_fields"] = [k for k in ("layout", "shapes", "notes", "inheritance") if sa[k] != sb[k]]
            ta = [s["text"] for s in sa["shapes"] if s["text"]]
            tb = [s["text"] for s in sb["shapes"] if s["text"]]
            if ta != tb:
                row["text_a"] = ta
                row["text_b"] = tb
        rows.append(row)
    return {"ok": True, "a": a_path, "b": b_path, "issues": issues, "slides": rows,
            "changed_slides": [r["slide"] for r in rows if r["changed"]]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="PPTX 反解析校验（证据/结构/预算/备注）")
    ap.add_argument("deck")
    ap.add_argument("other", nargs="?", default=None)
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--paper", default=None, help="论文纯文本（pdf_extract 的 paper_text.txt）")
    ap.add_argument("--no-require-placeholder", action="store_true")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.diff:
            if not args.other or not os.path.exists(args.other):
                out = {"ok": False, "error": "diff_needs_two_existing_decks"}
            else:
                out = diff_decks(args.deck, args.other)
            _emit(out, args.json_out)
            return 0
        if not os.path.exists(args.deck):
            _emit({"ok": False, "error": "deck_not_found: %s" % args.deck}, args.json_out)
            return 0
        spec = None
        if args.spec and os.path.exists(args.spec):
            with open(args.spec, encoding="utf-8") as f:
                spec = json.load(f)
        paper_text = None
        if args.paper and os.path.exists(args.paper):
            with open(args.paper, encoding="utf-8", errors="replace") as f:
                paper_text = _strip_page_anchors(f.read())
        tpl = args.template
        if not tpl and spec and isinstance((spec.get("deck_meta") or {}).get("template"), str):
            cand = spec["deck_meta"]["template"]
            if os.path.exists(cand):
                tpl = cand
        out = verify(args.deck, spec=spec, template=tpl, paper_text=paper_text,
                     require_placeholder=not args.no_require_placeholder)
    except Exception as e:
        out = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    _emit(out, args.json_out)
    return 0


def _emit(out, json_out):
    if json_out:
        try:
            with open(json_out, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        except Exception as e:
            out["json_out_error"] = str(e)
    brief = {k: out[k] for k in ("ok", "deck", "summary", "error", "changed_slides") if k in out}
    if "checks" in out:
        brief["checks"] = [{"name": c["name"], "status": c["status"]} for c in out["checks"]]
    print(json.dumps(brief, ensure_ascii=False))
    for c in out.get("checks") or []:
        if c["status"] == "FAIL":
            print("  FAIL %s: %s" % (c["name"], json.dumps(c["detail"], ensure_ascii=False)[:1500]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        sys.exit(0)
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        sys.exit(0)
