#!/usr/bin/env python3
"""pdf_extract.py — 纯 Python 标准库 PDF 文本层提取（零第三方依赖）。

用法:
  python3 pdf_extract.py paper.pdf --outdir extracted/

输出（写入 --outdir）:
  paper_text.txt      按页分隔的文本，页锚点格式 "===== PAGE n ====="
  figures/fig_p*.jpg  仅抽取 /Filter /DCTDecode 的内嵌 JPEG（原样字节，不重编码）
  manifest.json       {ok, tool, pages, text_file, pages_meta[], figures_total,
                       scanned, encrypted, warnings[]}

能力与边界（诚实声明）:
  - 支持：未加密 PDF 的页面树遍历、对象流 /ObjStm、FlateDecode 内容流、
    Tj/TJ/'/" 文本算子、字面串与十六进制串（Type0/Identity-H 按 2 字节码 + ToUnicode CMap 解码）、
    继承资源（Resources 从父节点继承）、按 y 坐标换行、按 x 间距补空格。
  - 不抽取矢量图；非 JPEG 图像只统计 /Width /Height 提示，不伪造图片。
  - 无文本层（扫描页）如实报 scanned=true、chars=0，不编造文本。
  - 加密 PDF / 非法 PDF 返回 ok=false + reason，不抛裸 traceback。
  - 退出码恒为 0，结论看 stdout JSON 与 manifest.json（ok/verdict）。
"""
import argparse
import json
import os
import re
import sys
import zlib

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

WS = b" \t\r\n\x00\x0c"
DELIM = b"()<>[]{}/%"


# --------------------------------------------------------------------------- #
# 基础解析：对象表 / 流解码 / 对象流展开
# --------------------------------------------------------------------------- #
def _find_objects(data):
    """把 PDF 拆成 {objnum: body_bytes}（body 为 'n 0 obj' 与 'endobj' 之间的字节）。"""
    objs = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data):
        num = int(m.group(1))
        start = m.end()
        end = data.find(b"endobj", start)
        if end < 0:
            end = len(data)
        objs[num] = data[start:end]
    return objs


def _split_stream(body):
    """返回 (dict_bytes, stream_bytes|None)。"""
    m = re.search(rb"\bstream\r?\n?", body)
    if not m:
        return body, None
    d = body[:m.start()]
    j = m.end()
    k = body.rfind(b"endstream")
    if k < 0 or k < j:
        k = len(body)
    s = body[j:k]
    if s.endswith(b"\r\n"):
        s = s[:-2]
    elif s.endswith((b"\n", b"\r")):
        s = s[:-1]
    return d, s


def _decode_stream(objs, dict_bytes, stream):
    """按 /Filter 解码流；不支持或失败返回 None。"""
    if stream is None:
        return None
    filters = re.search(rb"/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)", dict_bytes)
    names = re.findall(rb"/([A-Za-z0-9]+)", filters.group(1)) if filters else []
    data = stream
    for name in names:
        if name in (b"FlateDecode", b"Fl"):
            try:
                data = zlib.decompressobj().decompress(data)
            except Exception:
                try:
                    data = zlib.decompress(data)
                except Exception:
                    return None
        else:
            return None
    return data


def _resolve_ref(objs, blob, key):
    """在 dict_bytes 中查找 /key：返回 (直接片段 bytes, 间接对象 body 或 None)。"""
    m = re.search(rb"/" + key + rb"\s+(\d+)\s+\d+\s+R", blob)
    if m:
        num = int(m.group(1))
        body = objs.get(num)
        return None, body
    m = re.search(rb"/" + key + rb"\s*", blob)
    if not m:
        return None, None
    i = m.end()
    if blob[i:i + 2] == b"<<":
        depth, j = 0, i
        while j < len(blob):
            if blob[j:j + 2] == b"<<":
                depth += 1
                j += 2
                continue
            if blob[j:j + 2] == b">>":
                depth -= 1
                j += 2
                if depth == 0:
                    return blob[i:j], None
                continue
            j += 1
        return blob[i:], None
    if blob[i:i + 1] == b"[":
        j = blob.find(b"]", i)
        return blob[i:j + 1 if j >= 0 else len(blob)], None
    m2 = re.match(rb"[^\s/<>\[\]]+", blob[i:])
    return (m2.group(0) if m2 else None), None


def _expand_objstms(objs):
    """展开 /Type /ObjStm 对象流（PDF 1.5+ 的压缩对象表）。"""
    added = 0
    for num, body in list(objs.items()):
        d, s = _split_stream(body)
        if not re.search(rb"/Type\s*/ObjStm\b", d):
            continue
        raw = _decode_stream(objs, d, s)
        if raw is None:
            continue
        n = re.search(rb"/N\s+(\d+)", d)
        first = re.search(rb"/First\s+(\d+)", d)
        if not (n and first):
            continue
        n, first = int(n.group(1)), int(first.group(1))
        header = raw[:first].split()
        pairs = []
        for i in range(0, min(len(header), 2 * n) - 1, 2):
            try:
                pairs.append((int(header[i]), int(header[i + 1])))
            except ValueError:
                break
        for idx, (onum, off) in enumerate(pairs):
            end = pairs[idx + 1][1] if idx + 1 < len(pairs) else len(raw) - first
            if onum not in objs:
                objs[onum] = raw[first + off: first + end]
                added += 1
    return added


# --------------------------------------------------------------------------- #
# 页面树 / 资源 / 字体 / CMap
# --------------------------------------------------------------------------- #
def _page_tree(objs):
    """按顺序返回页对象 [{obj, dict_bytes, resources_bytes}]；失败返回 None。"""
    cat = None
    for num, body in objs.items():
        d, _ = _split_stream(body)
        if re.search(rb"/Type\s*/Catalog\b", d):
            cat = d
            break
    if cat is None:
        return None
    root_ref = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R", cat)
    if not root_ref:
        return None
    pages = []

    def walk(num, inherited_res, depth=0):
        if depth > 40:
            return
        body = objs.get(num)
        if body is None:
            return
        d, _ = _split_stream(body)
        direct, indirect = _resolve_ref(objs, d, b"Resources")
        res = indirect if indirect is not None else direct
        if res is None:
            res = inherited_res
        if re.search(rb"/Type\s*/Pages\b", d):
            kids = re.search(rb"/Kids\s*(\[[^\]]*\])", d)
            for kn in re.findall(rb"(\d+)\s+\d+\s+R", kids.group(1) if kids else b""):
                walk(int(kn), res, depth + 1)
        else:
            pages.append({"obj": num, "dict": d, "resources": res})

    walk(int(root_ref.group(1)), None)
    return pages or None


def _parse_cmap(raw):
    """解析 ToUnicode CMap → {code:int: text}。支持 bfchar / bfrange（含数组形式）。"""
    cmap = {}
    if not raw:
        return cmap
    txt = raw.decode("latin-1", errors="replace")

    def u(h):
        h = re.sub(r"\s+", "", h)
        if len(h) % 2:
            h += "0"
        try:
            return bytes.fromhex(h).decode("utf-16-be", errors="replace")
        except ValueError:
            return ""

    for m in re.finditer(r"beginbfchar(.*?)endbfchar", txt, re.S):
        for a, b in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            cmap[int(a, 16)] = u(b)
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", txt, re.S):
        body = m.group(1)
        for a, b, c in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
            lo, hi, dst = int(a, 16), int(b, 16), int(c, 16)
            for k in range(lo, min(hi, lo + 65535) + 1):
                cmap[k] = u("%04X" % (dst + (k - lo)))
        for a, b, arr in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[([^\]]*)\]", body):
            lo = int(a, 16)
            for k, dst in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", arr)):
                cmap[lo + k] = u(dst)
    return cmap


def _parse_fonts(objs, res_bytes):
    """resources → {font_name: {"two_byte": bool, "cmap": dict|None}}。"""
    fonts = {}
    if not res_bytes:
        return fonts
    direct, indirect = _resolve_ref(objs, res_bytes, b"Font")
    blob = indirect if indirect is not None else direct
    if not blob:
        return fonts
    for name, num in re.findall(rb"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R", blob):
        body = objs.get(int(num))
        if body is None:
            continue
        d, _ = _split_stream(body)
        two_byte = bool(re.search(rb"/Subtype\s*/Type0\b", d)) or bool(
            re.search(rb"/Encoding\s*/(Identity-[HV]|UniGB-UTF16-[HV]|UniCNS-UTF16-[HV])", d))
        cmap = None
        m = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", d)
        if m:
            tb = objs.get(int(m.group(1)))
            if tb is not None:
                td, ts = _split_stream(tb)
                raw = _decode_stream(objs, td, ts)
                if raw is not None:
                    cmap = _parse_cmap(raw)
        fonts[name.decode("latin-1")] = {"two_byte": two_byte, "cmap": cmap}
    return fonts


def _parse_images(objs, res_bytes):
    """resources → [{name, obj, width, height, filter, extractable}]（只做提示与 JPEG 直抽）。"""
    out = []
    if not res_bytes:
        return out
    direct, indirect = _resolve_ref(objs, res_bytes, b"XObject")
    blob = indirect if indirect is not None else direct
    if not blob:
        return out
    for name, num in re.findall(rb"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R", blob):
        body = objs.get(int(num))
        if body is None:
            continue
        d, s = _split_stream(body)
        if not re.search(rb"/Subtype\s*/Image\b", d):
            continue
        w = re.search(rb"/Width\s+(\d+)", d)
        h = re.search(rb"/Height\s+(\d+)", d)
        filt = re.search(rb"/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)", d)
        fnames = [x.decode() for x in re.findall(rb"/([A-Za-z0-9]+)", filt.group(1))] if filt else []
        out.append({"name": name.decode("latin-1"), "obj": int(num),
                    "width": int(w.group(1)) if w else None,
                    "height": int(h.group(1)) if h else None,
                    "filter": fnames,
                    "stream": s if (fnames == ["DCTDecode"] or fnames == ["JPEG"]) else None})
    return out


# --------------------------------------------------------------------------- #
# 内容流分词与文本算子解释
# --------------------------------------------------------------------------- #
def _parse_literal(s, i):
    """s[i] == '('；返回 (bytes, next_i)。支持转义、八进制、嵌套括号、行续接。"""
    out = bytearray()
    depth = 1
    i += 1
    n = len(s)
    while i < n:
        c = s[i]
        if c == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            e = s[i]
            esc = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
                   ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if e in esc:
                out.append(esc[e])
                i += 1
            elif 0x30 <= e <= 0x37:
                j = i
                while j < n and j < i + 3 and 0x30 <= s[j] <= 0x37:
                    j += 1
                out.append(int(s[i:j], 8) & 0xFF)
                i = j
            elif e in (10, 13):
                i += 1
                if e == 13 and i < n and s[i] == 10:
                    i += 1
            else:
                out.append(e)
                i += 1
            continue
        if c == 0x28:
            depth += 1
            out.append(c)
            i += 1
            continue
        if c == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return bytes(out), i


def _tokens(s):
    """内容流 → 生成 (kind, value)，kind ∈ {num, name, str, op, arr_begin, arr_end}。"""
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in WS:
            i += 1
            continue
        if c == 0x25:  # % comment
            while i < n and s[i] not in b"\r\n":
                i += 1
            continue
        if c == 0x28:
            val, i = _parse_literal(s, i)
            yield ("str", val)
            continue
        if c == 0x3C:
            if s[i:i + 2] == b"<<":
                # 内联字典：跳到匹配的 >> 并作为普通 token 丢弃
                depth, j = 0, i
                while j < n:
                    if s[j:j + 2] == b"<<":
                        depth += 1
                        j += 2
                        continue
                    if s[j:j + 2] == b">>":
                        depth -= 1
                        j += 2
                        if depth == 0:
                            break
                        continue
                    j += 1
                i = j
                continue
            j = s.find(b">", i)
            if j < 0:
                break
            h = re.sub(rb"[^0-9A-Fa-f]", b"", s[i + 1:j])
            if len(h) % 2:
                h += b"0"
            try:
                yield ("str", bytes.fromhex(h.decode("ascii")))
            except ValueError:
                yield ("str", b"")
            i = j + 1
            continue
        if c == 0x5B:
            yield ("arr_begin", None)
            i += 1
            continue
        if c == 0x5D:
            yield ("arr_end", None)
            i += 1
            continue
        if c == 0x2F:
            j = i + 1
            while j < n and s[j] not in WS and s[j] not in DELIM:
                j += 1
            yield ("name", s[i + 1:j].decode("latin-1"))
            i = j
            continue
        if c in b"+-.0123456789":
            m = re.match(rb"[+-]?(?:\d+\.?\d*|\.\d+)", s[i:])
            if m:
                try:
                    yield ("num", float(m.group(0)))
                except ValueError:
                    yield ("num", 0.0)
                i += m.end()
                continue
        j = i
        while j < n and s[j] not in WS and s[j] not in DELIM:
            j += 1
        if j == i:
            i += 1
            continue
        yield ("op", s[i:j].decode("latin-1"))
        i = j


def _decode_text(raw, font, warnings):
    if font is None:
        return raw.decode("cp1252", errors="replace")
    cmap = font.get("cmap")
    if font.get("two_byte"):
        out = []
        for k in range(0, len(raw) - 1, 2):
            code = (raw[k] << 8) | raw[k + 1]
            if cmap and code in cmap:
                out.append(cmap[code])
            elif cmap:
                out.append("")
                warnings.add("cid_code_missing_in_tounicode")
            else:
                out.append("\uFFFD")
                warnings.add("cid_font_without_tounicode")
        return "".join(out)
    if cmap:
        out = []
        for b in raw:
            out.append(cmap.get(b, chr(b) if 32 <= b < 127 else ""))
        return "".join(out)
    return raw.decode("cp1252", errors="replace")


def _approx_width(text, size):
    w = 0.0
    for ch in text:
        w += 1.0 if ord(ch) > 0x2E7F else 0.5
    return w * size


def _interpret(content, fonts, warnings, default_warn="no_font_resource"):
    lines = [""]
    state = {"font": None, "size": 12.0, "x": 0.0, "y": 0.0, "leading": 12.0,
             "last_y": None, "prev_end_x": None}
    stack = []
    in_array = False
    arr = []

    def emit(text):
        if not text:
            return
        y = state["y"]
        if state["last_y"] is not None and abs(y - state["last_y"]) > 1.5:
            lines.append("")
        elif state["prev_end_x"] is not None and state["x"] - state["prev_end_x"] > state["size"] * 0.6:
            if lines[-1] and not lines[-1].endswith(" "):
                lines[-1] += " "
        lines[-1] += text
        state["last_y"] = y
        state["prev_end_x"] = state["x"] + _approx_width(text, state["size"])

    for kind, val in _tokens(content):
        if kind == "arr_begin":
            in_array, arr = True, []
            continue
        if kind == "arr_end":
            in_array = False
            stack.append(("arr", arr))
            continue
        if in_array:
            arr.append((kind, val))
            continue
        if kind != "op":
            stack.append((kind, val))
            if len(stack) > 64:
                stack = stack[-64:]
            continue
        op = val
        if op == "BT":
            # 保留 last_y：新文本块首个 Tm/Td 仍需与上一行比较才能正确断行
            state.update({"x": 0.0, "y": 0.0, "prev_end_x": None})
        elif op == "Tf" and len(stack) >= 2:
            name, size = stack[-2], stack[-1]
            if name[0] == "name":
                if name[1] not in fonts:
                    warnings.add(default_warn)
                state["font"] = fonts.get(name[1])
            if size[0] == "num":
                state["size"] = abs(size[1]) or 12.0
        elif op == "Tm" and len(stack) >= 6:
            nums = [v for k, v in stack[-6:] if k == "num"]
            if len(nums) == 6:
                state["x"], state["y"] = nums[4], nums[5]
                state["prev_end_x"] = None
        elif op in ("Td", "TD") and len(stack) >= 2:
            nums = [v for k, v in stack[-2:] if k == "num"]
            if len(nums) == 2:
                state["x"] += nums[0]
                state["y"] += nums[1]
                if op == "TD":
                    state["leading"] = -nums[1]
                state["prev_end_x"] = None
        elif op == "TL" and stack and stack[-1][0] == "num":
            state["leading"] = stack[-1][1]
        elif op == "T*":
            state["y"] -= state["leading"] or 12.0
            state["x"] = 0.0
            state["prev_end_x"] = None
            lines.append("")
        elif op in ("Tj", "'", '"') and stack:
            if op in ("'", '"'):
                state["y"] -= state["leading"] or 12.0
                state["prev_end_x"] = None
                lines.append("")
            for k, v in reversed(stack):
                if k == "str":
                    emit(_decode_text(v, state["font"], warnings))
                    break
        elif op == "TJ" and stack and stack[-1][0] == "arr":
            buf = ""
            for k, v in stack[-1][1]:
                if k == "str":
                    buf += _decode_text(v, state["font"], warnings)
                elif k == "num" and v < -150:
                    buf += " "
            emit(buf)
            stack = []
            continue
        stack = []
    text = "\n".join(l.rstrip() for l in lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def extract(pdf_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    figdir = os.path.join(outdir, "figures")
    meta = {"ok": False, "tool": "stdlib-pdf", "pages": 0, "text_file": "paper_text.txt",
            "pages_meta": [], "figures_total": 0, "scanned": False, "encrypted": False,
            "warnings": []}
    try:
        with open(pdf_path, "rb") as f:
            data = f.read()
    except Exception as e:
        meta["reason"] = "read_failed: %s" % e
        return meta, None
    if b"%PDF" not in data[:1024]:
        meta["reason"] = "not_a_pdf"
        return meta, None
    if re.search(rb"/Encrypt\s+(\d+\s+\d+\s+R|<<)", data):
        meta["encrypted"] = True
        meta["reason"] = "encrypted_pdf"
        return meta, None
    objs = _find_objects(data)
    if not objs:
        meta["reason"] = "no_objects"
        return meta, None
    _expand_objstms(objs)
    pages = _page_tree(objs)
    if not pages:
        meta["reason"] = "no_pages"
        return meta, None

    warnings = set()
    out_parts = []
    fig_count = 0
    for pno, pg in enumerate(pages, start=1):
        fonts = _parse_fonts(objs, pg["resources"])
        # contents：单个或数组
        direct, indirect = _resolve_ref(objs, pg["dict"], b"Contents")
        content_objs = []
        if indirect is not None:
            content_objs = [indirect]
        elif direct is not None:
            for num in re.findall(rb"(\d+)\s+\d+\s+R", direct):
                b = objs.get(int(num))
                if b is not None:
                    content_objs.append(b)
        chunks = []
        for cb in content_objs:
            cd, cs = _split_stream(cb)
            raw = _decode_stream(objs, cd, cs)
            if raw is not None:
                chunks.append(raw)
        page_text = ""
        if chunks:
            page_text = _interpret(b"\n".join(chunks), fonts,
                                   warnings, default_warn="no_font_resource")
        else:
            warnings.add("page_without_text_stream")
        # 图像提示 / JPEG 直抽
        imgs = _parse_images(objs, pg["resources"])
        extracted = []
        for k, im in enumerate(sorted(imgs, key=lambda d: -(d["width"] or 0) * (d["height"] or 0)), start=1):
            if im["stream"] is not None:
                os.makedirs(figdir, exist_ok=True)
                fn = "fig_p%d_%d.jpg" % (pno, k)
                with open(os.path.join(figdir, fn), "wb") as f:
                    f.write(im["stream"])
                extracted.append({"file": "figures/" + fn, "w": im["width"], "h": im["height"]})
                fig_count += 1
        out_parts.append("===== PAGE %d =====\n%s" % (pno, page_text))
        meta["pages_meta"].append({"page": pno, "chars": len(page_text),
                                   "images_hint": len(imgs), "images_extracted": extracted})

    text = "\n\n".join(out_parts) + "\n"
    with open(os.path.join(outdir, "paper_text.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    meta.update({
        "ok": True,
        "pages": len(pages),
        "figures_total": fig_count,
        "scanned": len(pages) > 0 and all(p["chars"] < 40 for p in meta["pages_meta"]),
        "warnings": sorted(warnings),
    })
    return meta, text


def _find_default_pdf(case_json):
    """从 case.json 里找第一个 .pdf 路径（相对/绝对都试）。不保证存在，只做便利默认值。"""
    try:
        txt = json.dumps(json.load(open(case_json, encoding="utf-8")), ensure_ascii=False)
    except Exception:
        return None
    m = re.search(r'"([^"]+\.pdf)"', txt)
    if not m:
        return None
    cand = m.group(1)
    return cand if os.path.exists(cand) else None


def main():
    ap = argparse.ArgumentParser(description="纯标准库 PDF 文本层提取")
    ap.add_argument("pdf", nargs="?", help="输入 PDF 路径")
    ap.add_argument("--outdir", default="extracted")
    ap.add_argument("--from-case", default=None, help="从 case.json 里找第一个 .pdf 作为输入")
    args = ap.parse_args()
    pdf = args.pdf or (_find_default_pdf(args.from_case) if args.from_case else None)
    if not pdf:
        print(json.dumps({"ok": False, "reason": "no_input_pdf",
                          "hint": "传入 paper.pdf 或 --from-case case.json"}, ensure_ascii=False))
        return 0
    meta, _ = extract(pdf, args.outdir)
    with open(os.path.join(args.outdir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    brief = {k: meta.get(k) for k in ("ok", "reason", "tool", "pages", "figures_total",
                                       "scanned", "encrypted", "warnings", "outdir")}
    brief["outdir"] = args.outdir
    brief["manifest"] = os.path.join(args.outdir, "manifest.json")
    print(json.dumps({k: v for k, v in brief.items() if v is not None}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:  # 内容级失败也退 0，结论写 JSON
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
        sys.exit(0)
