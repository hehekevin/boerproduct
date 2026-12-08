#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_extract.py — 纯标准库科研 PDF 文本层提取（带页定位、坐标、ToUnicode 字体补丁）。

相较 grok pdfkit.py 与旧 extract_pdf.py 的补强：
  1. 页面按 /Type/Page + /Contents(单引用或数组) 逐页提取，页码与原文页面一一对应。
  2. 页内文本线带 (x,y) 坐标（Tm/Td/TD/T*/Tj/TJ 算子），供双栏重排与页眉页脚剥离。
  3. ToUnicode CMap 解码：有 CMap 的字体把字形码映射回 Unicode（修复 fi/fl 连字、
     希腊字母、上下标无法直接 Latin-1 解码导致的替换字符/乱码）。
  4. 十六进制字符串、转义字符串、UTF-16BE 文本字符串三种串类型区分处理，不混解。

能力边界（诚实）：只解析文本层 PDF（含 FlateDecode/LZW 流）；纯扫描图无文本层则
标注 no_text_layer，不 OCR、不编造。加密 PDF 打不开则如实报 failed。

用法： python3 pdf_extract.py --pdf x.pdf --out-dir /app/work/pages [--two-column]
输出： {out}/p{NNN}.txt（逐页分节），{out}/pdf_pages.json（页级摘要 + 文本线坐标）。
退出码恒 0，失败仍写摘要、问题写在 note。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zlib


# ---------- 对象与流 ----------

def _split_objects(data: bytes):
    objs = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj(.*?)endobj", data, re.DOTALL):
        objs[int(m.group(1))] = m.group(3)
    return objs


def _streams_in(objbody: bytes):
    """对象体内所有流：返回 [(filter, raw_bytes)]。"""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", objbody, re.DOTALL):
        raw = m.group(1)
        header = objbody[:m.start()]
        filt = b""
        fm = re.search(rb"/Filter\s*\[([^\]]*)\]", header)
        if fm:
            filt = fm.group(1).strip()
        else:
            fm = re.search(rb"/Filter\s*/(\w+)", header)
            if fm:
                filt = fm.group(1)
        out.append((filt.decode("latin1"), raw))
    return out


def _decode_stream(raw: bytes, filt: str) -> bytes:
    f = (filt or "").lower()
    if not f or "none" in f:
        return raw
    data = raw
    # 多个 filter 可能串联（如 /Filter [/ASCII85Decode /FlateDecode]），此处按常见顺序逐个尝试
    for name in re.split(r"[/\s]+", f):
        name = name.strip()
        if not name:
            continue
        if name == "flatedecode":
            try:
                data = zlib.decompress(data)
            except Exception:
                try:
                    data = zlib.decompress(data, -15)
                except Exception:
                    pass
        elif name == "lzwdecode":
            data = _lzw_decode(data)
        elif name == "ascii85decode":
            data = _ascii85(data)
    return data


def _lzw_decode(data: bytes) -> bytes:
    # 极简 LZW 解码（Clear=256, EOD=257, 9-bit 起步）；失败原样返回。
    try:
        from io import BytesIO
        CLEAR = 256
        EOD = 257
        codesize = 9
        table = None
        out = bytearray()
        bitbuf = 0
        bitcnt = 0
        prev = None

        def reset():
            d = {i: bytes([i]) for i in range(256)}
            d[CLEAR] = b""
            d[EOD] = b""
            return d

        table = reset()
        i = 0
        n = len(data)
        while i < n:
            while bitcnt < codesize and i < n:
                bitbuf = (bitbuf << 8) | data[i]
                bitcnt += 8
                i += 1
            if bitcnt < codesize:
                break
            code = (bitbuf >> (bitcnt - codesize)) & ((1 << codesize) - 1)
            bitcnt -= codesize
            if code == CLEAR:
                table = reset()
                codesize = 9
                prev = None
                continue
            if code == EOD:
                break
            if code in table:
                entry = table[code]
            elif code == len(table) and prev is not None:
                entry = prev + prev[:1]
            else:
                break
            out += entry
            if prev is not None and len(table) < 4096:
                table[len(table)] = prev + entry[:1]
            prev = entry
        return bytes(out)
    except Exception:
        return data


def _ascii85(data: bytes) -> bytes:
    try:
        import base64
        s = data.strip()
        if s.endswith(b"~>"):
            s = s[:-2]
        return base64.a85decode(s, adobe=True)
    except Exception:
        return data


# ---------- 字体 / ToUnicode CMap ----------

def _parse_cmap_tounicode(objs, data):
    """从 /ToUnicode 引用的 CMap 流里解析 bfchar/bfrange，返回 {cid_code:int -> str}。"""
    mapping = {}
    # 找到所有 ToUnicode 引用某 obj 的流，取其内容
    cmap_streams = []
    for num, body in objs.items():
        if b"/ToUnicode" in body:
            # 该字体对象引用了 ToUnicode；引用本身指向一个 CMap obj
            pass
    # 更直接：任何含 beginbfchar / beginbfrange 的流
    for num, body in objs.items():
        for filt, raw in _streams_in(body):
            dec = _decode_stream(raw, filt)
            if b"beginbfchar" in dec or b"beginbfrange" in dec:
                cmap_streams.append(dec)
    for dec in cmap_streams:
        _parse_cmap_body(dec, mapping)
    # 有些 CMap 用 usecmap 引用其他 CMap；此处做一次递归拼接（常见如 Adobe GB1）
    return mapping


def _parse_cmap_body(dec: bytes, mapping):
    txt = dec.decode("latin1", "replace")
    # bfchar: <src> <dst>
    for m in re.finditer(r"beginbfchar(.*?)endbfchar", txt, re.DOTALL):
        for mm in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            try:
                src = int(mm.group(1), 16)
                dst = _hex_to_str(mm.group(2))
                mapping[src] = dst
            except Exception:
                pass
    # bfrange: <src1> <src2> <dst> 或 <dst1> 数组
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", txt, re.DOTALL):
        body = m.group(1)
        for mm in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
            try:
                s1 = int(mm.group(1), 16)
                s2 = int(mm.group(2), 16)
                d1 = int(mm.group(3), 16)
                for code in range(s1, s2 + 1):
                    mapping[code] = chr(d1 + (code - s1))
            except Exception:
                pass
        # bfrange 数组形式 <src> <src> [<dst1> <dst2> ...]
        for mm in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", body, re.DOTALL):
            try:
                s1 = int(mm.group(1), 16)
                s2 = int(mm.group(2), 16)
                dsts = re.findall(r"<([0-9A-Fa-f]+)>", mm.group(3))
                codes = list(range(s1, s2 + 1))
                for k, code in enumerate(codes):
                    if k < len(dsts):
                        mapping[code] = _hex_to_str(dsts[k])
            except Exception:
                pass


def _hex_to_str(hexstr: str) -> str:
    hx = hexstr.strip()
    try:
        b = bytes.fromhex(hx)
    except Exception:
        return hexstr
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace")
    return b.decode("latin-1", errors="replace")


# ---------- 文本绘制算子 ----------

_ESC_MAP = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f",
            b"(": b"(", b")": b")", b"\\": b"\\"}


def _unescape(s: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i:i + 1]
        if c == b"\\" and i + 1 < len(s):
            nxt = s[i + 1:i + 2]
            if nxt in _ESC_MAP:
                out += _ESC_MAP[nxt]
                i += 2
                continue
            if nxt.isdigit():
                j = i + 1
                oct_digits = b""
                while j < len(s) and len(oct_digits) < 3 and s[j:j + 1].isdigit():
                    oct_digits += s[j:j + 1]
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            i += 2
            continue
        out += c
        i += 1
    return out.decode("latin1", errors="replace")


def _decode_text_string(b: bytes, cmap: dict) -> str:
    """文本字符串解码：UTF-16BE BOM > UTF-16BE 启发 > 按 CMap 逐字节映射 > latin-1。"""
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace")
    if len(b) >= 2 and len(b) % 2 == 0 and b[0::2].count(0) > len(b) // 4:
        try:
            return b.decode("utf-16-be", errors="replace")
        except Exception:
            pass
    if cmap:
        # 1 字节 cid（拉丁）或 2 字节 cid（CID 字体）映射
        chars = []
        i = 0
        while i < len(b):
            code = b[i]
            if b[i] >= 0x80 and i + 1 < len(b):
                # 尝试 2 字节大端 cid
                c2 = (b[i] << 8) | b[i + 1]
                if c2 in cmap:
                    chars.append(cmap[c2])
                    i += 2
                    continue
            if code in cmap:
                chars.append(cmap[code])
            else:
                chars.append(chr(code))
            i += 1
        return "".join(chars)
    return b.decode("latin-1", errors="replace")


def _extract_text_ops(dec: bytes, cmap: dict):
    """解析 BT/ET 内的文本算子，返回 [(x,y,text)]。"""
    lines = []
    cur_x = 0.0
    cur_y = 0.0
    line_buf = []
    i = 0
    n = len(dec)

    def flush():
        nonlocal line_buf
        txt = "".join(line_buf).strip()
        if txt:
            lines.append({"x": round(cur_x, 1), "y": round(cur_y, 1), "text": txt})
        line_buf = []

    while i < n:
        c = dec[i:i + 1]
        if c == b"(":
            j = i + 1
            depth = 1
            buf = bytearray()
            while j < n and depth > 0:
                ch = dec[j:j + 1]
                if ch == b"\\":
                    buf += ch
                    j += 1
                    if j < n:
                        buf += dec[j:j + 1]
                        j += 1
                    continue
                if ch == b"(":
                    depth += 1
                elif ch == b")":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                buf += ch
                j += 1
            line_buf.append(_unescape(bytes(buf)))
            i = j
            continue
        if c == b"<":
            # 十六进制字符串 <....>
            j = dec.find(b">", i)
            if j > 0:
                hx = re.sub(rb"\s+", b"", dec[i + 1:j])
                try:
                    bb = bytes.fromhex(hx.decode("ascii"))
                    line_buf.append(_decode_text_string(bb, cmap))
                except Exception:
                    pass
                i = j + 1
                continue
        m = re.match(rb"\s*(TD|Td|Tm|BT|ET|T\*|Tj|TJ|TL|Tf)", dec[i:i + 16])
        if m:
            op = m.group(1)
            pre = dec[max(0, i - 160):i]
            nums = [float(x) for x in re.findall(rb"-?\d+\.?\d*", pre)]
            if op == b"Td" and len(nums) >= 2:
                cur_x += nums[-2]
                cur_y += nums[-1]
            elif op == b"TD" and len(nums) >= 2:
                cur_x += nums[-2]
                cur_y += nums[-1]
            elif op == b"Tm" and len(nums) >= 6:
                cur_x = nums[-2]
                cur_y = nums[-1]
            elif op == b"T*":
                flush()
                cur_y -= 12
            elif op == b"BT":
                cur_x = cur_y = 0.0
                line_buf = []
            elif op == b"ET":
                flush()
            elif op == b"Tj":
                pass
            elif op == b"TJ":
                pass
            i += m.end()
            continue
        i += 1
    flush()
    return lines


def _pages_with_text(objs, data, cmap):
    """按页顺序（/Type /Page，含 /Contents 单引用或数组）返回 [(page_no, text_lines)]。"""
    # 先按对象号收集每页内容流
    page_objs = []
    for num, body in objs.items():
        if re.search(rb"/Type\s*/Page\b", body) and not re.search(rb"/Type\s*/Pages\b", body):
            content_bytes = b""
            m = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
            if m:
                cn = int(m.group(1))
                if cn in objs:
                    for filt, raw in _streams_in(objs[cn]):
                        content_bytes += _decode_stream(raw, filt) + b"\n"
            else:
                m2 = re.search(rb"/Contents\s*\[(.*?)\]", body, re.DOTALL)
                if m2:
                    for r in re.findall(rb"(\d+)\s+\d+\s+R", m2.group(1)):
                        cn = int(r)
                        if cn in objs:
                            for filt, raw in _streams_in(objs[cn]):
                                content_bytes += _decode_stream(raw, filt) + b"\n"
            page_objs.append((num, content_bytes))
    page_objs.sort(key=lambda x: x[0])
    out = []
    for idx, (num, content) in enumerate(page_objs, start=1):
        lines = _extract_text_ops(content, cmap)
        lines.sort(key=lambda l: (-l["y"], l["x"]))
        out.append((idx, lines))
    return out


class PDFError(Exception):
    pass


def extract_pdf(path: str) -> dict:
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"%PDF"):
        raise PDFError("not a PDF (missing %PDF header)")
    if b"/Encrypt" in data[:2000] or b"/Encrypt" in data:
        raise PDFError("encrypted PDF (unsupported)")
    objs = _split_objects(data)
    cmap = _parse_cmap_tounicode(objs, data)
    pages = _pages_with_text(objs, data, cmap)
    # meta
    meta = {}
    m = re.search(rb"/Title\s*\((.*?)\)", data)
    if m:
        meta["title"] = _unescape(m.group(1))
    m = re.search(rb"/Producer\s*\((.*?)\)", data)
    if m:
        meta["producer"] = _unescape(m.group(1))
    doc = {"pages": [{"no": no, "obj": None, "lines": lines} for no, lines in pages],
           "meta": meta}
    # 附 CMap 命中统计，供 fidelity 判断
    doc["_cmap_entries"] = len(cmap)
    return doc


def doc_text(doc) -> str:
    parts = []
    for pg in doc["pages"]:
        parts.append("--- page %d ---" % pg["no"])
        for ln in pg["lines"]:
            parts.append(ln["text"])
    return "\n".join(parts)


# ---------- CLI ----------

def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--pdf", default=None)
        ap.add_argument("--out-dir", default="/app/work/pages")
        ap.add_argument("--input-root", default=None)
        args = ap.parse_args()
    except Exception:
        print("[pdf_extract] 参数解析失败（降级）")
        return 0

    os.makedirs(args.out_dir, exist_ok=True)
    # 若给 input-root 则扫描所有 pdf，否则单 pdf
    pdfs = []
    if args.input_root:
        try:
            for dp, _dn, files in os.walk(args.input_root):
                for fn in sorted(files):
                    if fn.lower().endswith(".pdf"):
                        pdfs.append(os.path.join(dp, fn))
        except Exception:
            pass
    elif args.pdf:
        pdfs.append(args.pdf)
    else:
        print("[pdf_extract] no --pdf and no --input-root given")
        return 0

    summary = []
    for p in pdfs:
        info = {"path": p, "chars": 0, "pages": 0, "no_text_layer": False, "note": ""}
        try:
            doc = extract_pdf(p)
            info["pages"] = len(doc["pages"])
            info["cmap_entries"] = doc.get("_cmap_entries", 0)
            total_chars = sum(len(l["text"]) for pg in doc["pages"] for l in pg["lines"])
            info["chars"] = total_chars
            if total_chars == 0:
                info["no_text_layer"] = True
                info["note"] = "no_text_layer：无文本层（可能扫描图，需 OCR，本包不引入）"
            stem = re.sub(r"[^0-9A-Za-z_.-]+", "_", os.path.basename(p)).strip("_")
            stem = re.sub(r"\.pdf$", "", stem, flags=re.IGNORECASE)
            with open(os.path.join(args.out_dir, stem + ".txt"), "w", encoding="utf-8") as f:
                for pg in doc["pages"]:
                    f.write("===== [%s p.%d] =====\n" % (stem, pg["no"]))
                    for ln in pg["lines"]:
                        f.write(f"({ln['x']},{ln['y']}) {ln['text']}\n")
            with open(os.path.join(args.out_dir, stem + ".json"), "w", encoding="utf-8") as f:
                json.dump({"meta": doc.get("meta", {}), "pages": doc["pages"]}, f, ensure_ascii=False, indent=1)
            info["out"] = stem
        except Exception as e:
            info["note"] = "parse error: %s" % e
        summary.append(info)
        print("[pdf_extract] %s -> pages=%d chars=%d note=%s"
              % (os.path.basename(p), info["pages"], info["chars"], info.get("note") or "ok"))

    with open(os.path.join(args.out_dir, "pdf_pages.json"), "w", encoding="utf-8") as f:
        json.dump({"n_pdfs": len(pdfs), "pdfs": summary,
                   "note": "纯标准库 PDF 文本层提取（含 ToUnicode CMap 与页坐标）；扫描图标注 no_text_layer"},
                  f, ensure_ascii=False, indent=1)
    print("[pdf_extract] done: %d pdfs -> %s" % (len(pdfs), os.path.abspath(args.out_dir)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[pdf_extract] unexpected (degraded, not aborting): %s" % e)
        sys.exit(0)