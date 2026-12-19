#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mathml2latex.py — 零依赖 MathML→LaTeX 转换、来源 ID 保留与公式目录发现（v3 加固版）。

设计原则：**产物非空是生命线**；**脚本退出码恒 0**（判读看输出 JSON 的 ok/branch/字段）。

子命令/参数：
    --discover DIR     发现输入目录里的 artifacts（source-formulas.xml / publisher-source.xml），
                       输出 branch=catalog|missing、math 节点数、来源 ID 列表
    --scan PATH        枚举 XML 中全部 <math> 节点：公式 id、来源定位、文本摘要 → JSON
    --convert PATH     逐节点转换为 LaTeX → JSON（保留 source_id / source_locator / 结构签名）
    --text-file PATH   把整个文件当纯文本公式做规范化转 LaTeX（无 XML 时的通道 B）
    --fallback PATH    主文件 0 节点时尝试的备用文件（如 publisher-source.xml）
    --out PATH         输出 JSON（必需）

容错链（逐级降级，每级都保证非空输出）：
  1. 标准 ET 解析原文
  2. 去 DOCTYPE + 命名/数字实体解码 + 裸 &/< 转义后再解析
  3. 正则提取 <math>…</math> / <math …/> / 未闭合 <math 块
  4. 块级解析失败 → 剥标签取纯文本 → 文本规范化为 LaTeX（标 partial+warning）
  5. 结构转换成功但 LaTeX 为空 → itertext 文本拼接回退（标 partial+warning）

来源 ID 约定：节点 id 取 id / xml:id / data-id / data-source-id / name 之一；
产出的每个 item 带 source_id（可空）、source_locator（"<文件名>#<id>"）与 mathml_tags
（源节点元素标签集合，供 verify_check 做结构保真对照：mfrac→\\frac、msub→_{、msup→^{…}）。
"""
from __future__ import annotations

import argparse
import hashlib
import html as _html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

GREEK = {
    "alpha": r"\alpha", "beta": r"\beta", "gamma": r"\gamma", "delta": r"\delta",
    "epsilon": r"\epsilon", "varepsilon": r"\varepsilon", "zeta": r"\zeta",
    "eta": r"\eta", "theta": r"\theta", "vartheta": r"\vartheta", "iota": r"\iota",
    "kappa": r"\kappa", "lambda": r"\lambda", "mu": r"\mu", "nu": r"\nu", "xi": r"\xi",
    "pi": r"\pi", "rho": r"\rho", "sigma": r"\sigma", "tau": r"\tau",
    "upsilon": r"\upsilon", "phi": r"\phi", "varphi": r"\varphi", "chi": r"\chi",
    "psi": r"\psi", "omega": r"\omega", "Gamma": r"\Gamma", "Delta": r"\Delta",
    "Theta": r"\Theta", "Lambda": r"\Lambda", "Xi": r"\Xi", "Pi": r"\Pi",
    "Sigma": r"\Sigma", "Phi": r"\Phi", "Psi": r"\Psi", "Omega": r"\Omega",
}
UNI_GREEK = {
    "\u03b1": r"\alpha", "\u03b2": r"\beta", "\u03b3": r"\gamma", "\u03b4": r"\delta",
    "\u03b5": r"\epsilon", "\u03b6": r"\zeta", "\u03b7": r"\eta", "\u03b8": r"\theta",
    "\u03b9": r"\iota", "\u03ba": r"\kappa", "\u03bb": r"\lambda", "\u03bc": r"\mu",
    "\u03bd": r"\nu", "\u03be": r"\xi", "\u03c0": r"\pi", "\u03c1": r"\rho",
    "\u03c3": r"\sigma", "\u03c4": r"\tau", "\u03c5": r"\upsilon", "\u03c6": r"\phi",
    "\u03c7": r"\chi", "\u03c8": r"\psi", "\u03c9": r"\omega", "\u0393": r"\Gamma",
    "\u0394": r"\Delta", "\u0398": r"\Theta", "\u039b": r"\Lambda", "\u039e": r"\Xi",
    "\u03a0": r"\Pi", "\u03a3": r"\Sigma", "\u03a6": r"\Phi", "\u03a8": r"\Psi",
    "\u03a9": r"\Omega", "\u03d1": r"\vartheta", "\u03d5": r"\varphi",
}
_GREEK_RE = re.compile(
    r"(?<!\\)\b(" + "|".join(sorted(GREEK, key=len, reverse=True)) + r")\b")
OPS = {
    "+": "+", "-": "-", "\u2212": "-", "*": r"\cdot", "\u00d7": r"\times",
    "=": "=", "\u2260": r"\neq", "<": "<", ">": ">", "\u2264": r"\leq",
    "\u2265": r"\geq", "\u00b1": r"\pm", "\u2215": "/", "\u002f": "/",
    "\u2211": r"\sum", "\u220f": r"\prod", "\u222b": r"\int", "\u221e": r"\infty",
    "\u2192": r"\to", "\u21d2": r"\Rightarrow", "\u2202": r"\partial",
    "\u2248": r"\approx", "\u221d": r"\propto", "\u2208": r"\in",
    "\u221a": r"\sqrt", "\u2032": "'", "%": r"\%",
}
FUNCS = {"sin": r"\sin", "cos": r"\cos", "tan": r"\tan", "log": r"\log",
         "ln": r"\ln", "exp": r"\exp", "max": r"\max", "min": r"\min", "lim": r"\lim"}
_UNICODE_OPS = [(ch, rep) for ch, rep in OPS.items()
                if not (ch.isascii() and ch.isalnum())]
_ID_ATTRS = ("id", "data-id", "data-source-id", "name",
             "{http://www.w3.org/XML/1998/namespace}id")


def _local(tag) -> str:
    return tag.split("}")[-1] if "}" in str(tag) else str(tag)


def _node_id(node):
    if node is None:
        return None
    for a in _ID_ATTRS:
        v = node.get(a)
        if v and str(v).strip():
            return str(v).strip()
    return None


def _node_tags(node):
    tags = []
    if node is None:
        return tags
    for el in node.iter():
        t = _local(el.tag)
        if t not in tags:
            tags.append(t)
    return sorted(tags)


def _greek_in_node(node):
    out = []
    if node is None:
        return out
    for el in node.iter():
        if _local(el.tag) == "mi":
            txt = (el.text or "").strip()
            cand = GREEK.get(txt) or (UNI_GREEK.get(txt) if len(txt) == 1 else None)
            if cand and cand not in out:
                out.append(cand)
    return sorted(out)


# ---------------------------------------------------------------- 文本规范化
def text2latex(s: str) -> str:
    """纯文本公式 → 尽力而为的 LaTeX。保守规则，保证非空回退。"""
    out = s or ""
    for ch, rep in _UNICODE_OPS:
        out = out.replace(ch, " " + rep + " ")
    out = _GREEK_RE.sub(lambda m: GREEK[m.group(0)], out)
    out = re.sub(r"_([A-Za-z0-9]{2,})(?![\}\w])", r"_{\1}", out)
    out = re.sub(r"\^([A-Za-z0-9]{2,})(?![\}\w])", r"^{\1}", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _strip_tags_to_text(block: str) -> str:
    txt = re.sub(r"<[^>]*>", " ", block)
    txt = _html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


# ---------------------------------------------------------------- MathML 转换
def convert(node) -> tuple:
    """返回 (latex, warnings)。"""
    warns = []
    tag = _local(node.tag)
    if tag == "semantics":
        for child in node:
            if _local(child.tag) != "annotation":
                return convert(child)
        return "", warns

    if tag in ("math", "mrow", "mstyle", "mpadded", "maction"):
        parts = []
        for ch in node:
            s, w = convert(ch)
            parts.append(s)
            warns.extend(w)
        return " ".join(p for p in parts if p), warns

    if tag == "mi":
        txt = (node.text or "").strip()
        if not txt:
            return "", warns
        if txt in FUNCS:
            return FUNCS[txt], warns
        if txt in GREEK:
            return GREEK[txt], warns
        if len(txt) == 1 and txt in UNI_GREEK:
            return UNI_GREEK[txt], warns
        if len(txt) > 1:
            return r"\mathrm{%s}" % txt, warns
        return txt, warns

    if tag == "mn":
        return (node.text or "").strip(), warns

    if tag == "mo":
        txt = (node.text or "").strip()
        return OPS.get(txt, txt), warns

    if tag == "mtext":
        txt = (node.text or "").strip()
        return (r"\text{%s}" % txt) if txt else "", warns

    if tag == "ms":
        return (r"\text{%s}" % (node.text or "")), warns

    if tag == "mfrac":
        kids = [c for c in node if _local(c.tag) != "sep"]
        if len(kids) != 2:
            warns.append("mfrac 子节点数=%d" % len(kids))
        num, _ = convert(kids[0]) if kids else ("", [])
        den, _ = convert(kids[1]) if len(kids) > 1 else ("", [])
        return r"\frac{%s}{%s}" % (num, den), warns

    if tag == "msqrt":
        inner, _ = convert(_first_content(node))
        return r"\sqrt{%s}" % inner, warns

    if tag == "mroot":
        kids = list(node)
        base, _ = convert(kids[0]) if kids else ("", [])
        idx, _ = convert(kids[1]) if len(kids) > 1 else ("", [])
        return r"\sqrt[%s]{%s}" % (idx, base), warns

    if tag in ("msup", "msub", "msubsup"):
        kids = list(node)
        base, _ = convert(kids[0]) if kids else ("", [])
        sup = sub = ""
        if tag in ("msup", "msubsup") and len(kids) > 1:
            sup, _ = convert(kids[1])
        if tag in ("msub", "msubsup") and len(kids) > (2 if tag == "msubsup" else 1):
            sub, _ = convert(kids[-1])
        out = base
        if tag == "msup":
            out += "^{%s}" % sup
        elif tag == "msub":
            out += "_{%s}" % sub
        else:
            out += "_{%s}^{%s}" % (sub, sup)
        return out, warns

    if tag == "mfenced":
        open_c = node.get("open", "(")
        close_c = node.get("close", ")")
        parts = []
        for ch in node:
            s, w = convert(ch)
            parts.append(s)
            warns.extend(w)
        return open_c + " ".join(p for p in parts if p) + close_c, warns

    if tag in ("mtable", "mtr", "mtd"):
        warns.append("%s 转换为矩阵支持有限" % tag)
        parts = []
        for ch in node:
            s, w = convert(ch)
            parts.append(s)
            warns.extend(w)
        return " ".join(p for p in parts if p), warns

    if tag in ("annotation", "annotation-xml"):
        return "", warns

    warns.append("未知元素 %s（按内容拼接）" % tag)
    parts = []
    for ch in node:
        s, w = convert(ch)
        parts.append(s)
        warns.extend(w)
    if node.text and node.text.strip():
        parts.insert(0, node.text.strip())
    return " ".join(p for p in parts if p), warns


def _first_content(node):
    for ch in node:
        return ch
    return node


# ---------------------------------------------------------------- 容错解析
_BUILTINS = {"amp": "\x01", "lt": "\x02", "gt": "\x03", "quot": "\x04", "apos": "\x05"}
_BUILTIN_RESTORE = {v: "&%s;" % k for k, v in _BUILTINS.items()}


def _preprocess_xml(text: str) -> str:
    for name, tok in _BUILTINS.items():
        text = text.replace("&%s;" % name, tok)
    text = _html.unescape(text)
    text = text.replace("&", "&amp;")
    for tok, orig in _BUILTIN_RESTORE.items():
        text = text.replace(tok, orig)
    text = re.sub(r"<(?![A-Za-z/!?])", "&lt;", text)
    return text


def _strip_doctype(text: str) -> str:
    return re.sub(r"<!DOCTYPE[^>\[]*(\[[^\]]*\])?[^>]*>", "", text, flags=re.S)


def _parse_tolerant(text: str) -> ET.Element:
    errors = []
    for candidate in (text, _preprocess_xml(_strip_doctype(text))):
        try:
            return ET.fromstring(candidate)
        except Exception as e:
            errors.append(str(e))
    raise RuntimeError("; ".join(errors[:2]))


_NS = r"(?:[A-Za-z_][\w.-]*:)?"
_MATH_BLOCK_RES = [
    re.compile(r"<%smath\b[^>]*>.*?</%smath\s*>" % (_NS, _NS), re.S | re.I),
    re.compile(r"<%smath\b[^>]*/>" % _NS, re.I),
]
_MATH_OPEN_RE = re.compile(r"<%smath\b[^>]*>" % _NS, re.I)


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def iter_math_items(path: str):
    """产出 (formula_id, node_or_None, text_or_None, note)。"""
    raw = _read(path)
    try:
        root = _parse_tolerant(raw)
        found = False
        for math in root.iter():
            if _local(math.tag) == "math":
                found = True
                yield _node_id(math), math, None, ""
        if found:
            return
    except RuntimeError:
        pass

    blocks = []
    consumed = [0]
    for level, rex in enumerate(_MATH_BLOCK_RES):
        for m in rex.finditer(raw):
            if m.start() < consumed[0]:
                continue
            consumed[0] = m.end()
            blocks.append((level, m.group(0)))
    for m in _MATH_OPEN_RE.finditer(raw):
        if m.start() < consumed[0]:
            continue
        consumed[0] = len(raw)
        blocks.append((2, raw[m.start():]))
    for i, (level, block) in enumerate(blocks):
        wrapped = ("<root xmlns:m=\"http://www.w3.org/1998/Math/MathML\">%s</root>"
                   % _preprocess_xml(_strip_doctype(block)))
        try:
            node = ET.fromstring(wrapped)[0]
            fid = _node_id(node)
            note = ("正则回退(级别%d)" % level) if level else ""
            yield fid, node, None, note
        except Exception:
            txt = _strip_tags_to_text(block)
            note = ("未闭合 math 块，降级为文本提取（截断 XML）" if level == 2
                    else "块级解析失败，降级为文本提取（截断/畸形 XML）")
            yield None, None, txt, note


def _sha256(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def _scan_file(path):
    """返回 (items_with_nodes, notes)。items: (fid, node, txt, note)"""
    notes = []
    try:
        entries = list(iter_math_items(path))
    except Exception as e:
        entries = []
        notes.append("读取/解析失败: %s" % e)
    return entries, notes


# ---------------------------------------------------------------- 主流程
def run(args) -> int:
    if getattr(args, "discover", None):
        d = args.discover
        art = os.path.join(d, "artifacts")
        if not os.path.isdir(art):
            art = d
        info = {"dir": d, "artifacts_dir": art, "files": {}, "branch": "missing",
                "notes": []}
        for name in ("source-formulas.xml", "publisher-source.xml"):
            p = os.path.join(art, name)
            rec = {"present": os.path.exists(p), "path": p, "math_nodes": 0, "ids": []}
            if rec["present"]:
                entries, notes = _scan_file(p)
                rec["math_nodes"] = len(entries)
                rec["ids"] = [e[0] for e in entries if e[0]]
                rec["sha256"] = _sha256(p)
                if notes:
                    rec["notes"] = notes
            info["files"][name] = rec
        sf = info["files"]["source-formulas.xml"]
        ps = info["files"]["publisher-source.xml"]
        if sf["present"] and sf["math_nodes"] > 0:
            info["branch"] = "catalog"
            info["catalog_file"] = "source-formulas.xml"
        elif ps["present"] and ps["math_nodes"] > 0:
            info["branch"] = "catalog"
            info["catalog_file"] = "publisher-source.xml"
        else:
            info["branch"] = "missing"
        cj = os.path.join(d, "case.json")
        info["case_json"] = {"present": os.path.exists(cj)}
        if os.path.exists(cj):
            try:
                with open(cj, "r", encoding="utf-8") as f:
                    info["case_json"]["case_id"] = json.load(f).get("case_id")
            except Exception:
                pass
        payload = info
        txt = json.dumps(payload, ensure_ascii=False, indent=1)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(txt)
        print("[mathml2latex] discover branch=%s source-formulas=%d publisher-source=%d%s"
              % (info["branch"], sf["math_nodes"], ps["math_nodes"],
                 (" → " + args.out) if args.out else ""))
        return 0

    path = args.textfile or args.conv or args.scan
    if not path:
        print("[mathml2latex] 未提供 --discover/--scan/--convert/--text-file；未写产物（退出码 0）")
        return 0

    notes = []
    items = []
    base = os.path.basename(path)
    try:
        if args.textfile:
            txt = _strip_tags_to_text(_read(path))
            items.append({"formula_id": "text-1", "index": 0, "source_id": None,
                          "source_locator": "%s#text-1" % base, "file": base,
                          "mathml_tags": [], "greek": [],
                          "latex": text2latex(txt), "warnings": [],
                          "conversion": "partial" if txt else "failed",
                          "ambiguity_notes": ("纯文本通道：结构转换不可用，文本规范化结果"
                                              if txt else "空输入")})
        else:
            entries, n0 = _scan_file(path)
            notes.extend(n0)
            used = path
            if not entries and args.fallback:
                notes.append("主文件 0 个 math 节点，回退尝试 %s" % args.fallback)
                fb = args.fallback
                fbase = os.path.basename(fb)
                entries, n1 = _scan_file(fb)
                notes.extend(n1)
                if entries:
                    used = fb
                    base = fbase
            for i, (fid, node, txt, note) in enumerate(entries):
                sid = fid
                fid_out = fid or "math-%d" % i
                item = {"formula_id": fid_out, "index": i, "source_id": sid,
                        "source_locator": "%s#%s" % (base, fid_out),
                        "file": os.path.basename(used),
                        "mathml_tags": _node_tags(node), "greek": _greek_in_node(node)}
                if note:
                    notes.append("[%s] %s" % (fid_out, note))
                    item["warnings"] = [note]
                else:
                    item["warnings"] = []
                if args.scan:
                    if node is not None:
                        item["text_summary"] = re.sub(
                            r"\s+", " ", "".join(node.itertext())).strip()[:200]
                    else:
                        item["text_summary"] = (txt or "")[:200]
                else:
                    latex, warns = ("", [])
                    if node is not None:
                        try:
                            latex, warns = convert(node)
                        except Exception as e:
                            warns = ["结构转换异常: %s" % e]
                            latex = ""
                    if not latex.strip() and node is not None:
                        txt = re.sub(r"\s+", " ", " ".join(node.itertext())).strip()
                        latex = text2latex(txt)
                        warns.append("结构转换为空，回退为文本拼接")
                    elif not latex.strip() and txt:
                        latex = text2latex(txt)
                        warns.append("结构转换不可用，文本规范化结果")
                    if not latex.strip():
                        latex = "[unparsed:%s]" % fid_out
                        warns.append("转换结果为空，保留占位标记避免空产物")
                    item["latex"] = latex
                    item["warnings"] = item.get("warnings", []) + warns
                    item["conversion"] = ("failed" if latex.strip().startswith("[unparsed:")
                                          else ("full" if not warns and latex.strip()
                                                else "partial"))
                    if item["conversion"] != "full":
                        item["ambiguity_notes"] = "；".join(item["warnings"]) or "降级转换，需人工校对"
                items.append(item)
    except Exception as e:  # 兜底：任何意外也写 JSON，不留空产物
        notes.append("意外错误: %s" % e)

    sf = os.path.basename(path)
    payload = {"ok": True, "source": path, "source_file": sf, "sha256": _sha256(path),
               "fallback": args.fallback, "notes": notes, "math_nodes": len(items),
               "branch": "catalog" if items else "missing", "items": items}
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print("[mathml2latex] 输出写入失败: %s（退出码仍为 0）" % e)
            return 0
    n_part = sum(1 for x in items if x.get("conversion") != "full")
    print("[mathml2latex] %d 个公式对象（非 full=%d）%s%s" % (
        len(items), n_part, ("；" + "；".join(notes)) if notes else "",
        (" → " + args.out) if args.out else ""))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", default=None, help="发现目录 artifacts 与分支 catalog|missing")
    ap.add_argument("--scan", dest="scan", default=None)
    ap.add_argument("--convert", dest="conv", default=None)
    ap.add_argument("--text-file", dest="textfile", default=None)
    ap.add_argument("--fallback", default=None)
    ap.add_argument("--out", default=None)
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[mathml2latex] 参数解析失败；退出码 0（判读看输出 JSON）")
        return 0
    if not args.out and not args.discover:
        args.out = "formulas_latex.json"
    try:
        run(args)
    except Exception as e:
        print("[mathml2latex] 意外错误: %s（退出码仍为 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
