#!/usr/bin/env python3
"""img_probe.py — 纯标准库科研图片像素探测（确定性，只读；不替代模型视觉判断）。

对每张真实图片给出可复算的像素线索（降低模型"凭眼睛找坐标"的成本与误差）：
- 元数据：字节数 / sha256（可对照工单 sha256）/ 格式 / 宽高 / 位深 / 颜色类型 /
  是否有 alpha / 文本块（tEXt/iTXt 的 key/value，常见 Software、Author 等）；
- 解码能力：8/16bit 灰度/RGB/GA/RGBA、8bit 调色板、非隔行 PNG（纯标准库 zlib+struct）；
  不支持（隔行/低比特调色板/非 PNG/过大）时 decoded=false 并写明原因，**不静默产出错读数**；
- 颜色：主色簇 Top-8（hex/占比/是否高饱和）+ 高饱和颜色团（数量/包围盒/中心像素）
  → 曲线/图例颜色候选，供模型对照图例做系列→颜色映射；
- 线条：接近整行的暗色水平线（x 轴候选）与整列的暗色竖线（y 轴候选），含像素跨度；
- 刻度：轴线外侧短暗线的列/行位置（刻度线候选像素坐标）→ 供模型做像素↔数据标定；
- 可选 OCR：仅当环境有 tesseract / ocr-tool 时调用；没有则 available=false（不阻断）；
- 可选局部放大：--crop x0,y0,x1,y1 --zoom N --crop-out path → 写放大 PNG 到工作目录
  （放大图只用于模型细看，**不得放进交付包**）。

用法：
    python3 img_probe.py --case /input/case.json --input-root /input --out /app/work/img_probe.json
    python3 img_probe.py --image /input/artifacts/C01-fig1.png --out /app/work/probe.json
    python3 img_probe.py --image fig.png --crop 100,80,500,400 --zoom 4 --crop-out /app/work/zoom.png
退出码恒 0（参数错误、图片不存在、解码失败都写进 JSON 的 notes/warnings）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib
from collections import Counter

sys.dont_write_bytecode = True

TOOL = "chart2data/img_probe"
VERSION = "3.0"
PNG_SIG = b"\x89PNG\r\n\x1a\n"
MAX_PIXELS_DEFAULT = 4_000_000
COLOR_MODELS = {0: "gray", 2: "RGB", 3: "palette", 4: "gray+alpha", 6: "RGBA"}


class _LenientParser(argparse.ArgumentParser):
    """参数用法错误也返回 0：绝不因调用姿势问题中断交付（错误信息照实打印）。"""

    def error(self, message):
        sys.stderr.write("[%s] 参数用法错误：%s\n用法：%s\n退出码 0（交付不中断）\n"
                         % (self.prog, message, self.format_usage().strip()))
        raise SystemExit(0)


# ---------------------------------------------------------------- PNG 编解码
def png_parse(data: bytes):
    """解析 PNG 块：返回 (hdr, idat, plte, texts, chunk_tags)。hdr=(w,h,depth,ctype,comp,filt,inter)"""
    if data[:8] != PNG_SIG:
        raise ValueError("not a PNG (bad signature)")
    pos, hdr, plte, texts, tags = 8, None, None, [], []
    idat = bytearray()
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        tags.append(tag.decode("latin1", "replace"))
        if tag == b"IHDR" and len(body) >= 13:
            hdr = struct.unpack(">IIBBBBB", body[:13])
        elif tag == b"IDAT":
            idat += body
        elif tag == b"PLTE":
            plte = [tuple(body[i:i + 3]) for i in range(0, len(body) - 2, 3)]
        elif tag == b"tEXt":
            k, _, v = body.partition(b"\0")
            texts.append({"key": k.decode("latin1", "replace"),
                          "value": v.decode("latin1", "replace")[:200]})
        elif tag == b"iTXt":
            k = body.split(b"\0", 1)[0]
            texts.append({"key": k.decode("latin1", "replace"), "value": "(iTXt, not decoded)"})
        elif tag == b"IEND":
            break
        pos += 12 + ln
    if hdr is None:
        raise ValueError("PNG without IHDR")
    return hdr, idat, plte, texts, tags


def png_decode(data: bytes, hdr, idat, plte, max_pixels: int):
    """解码为非隔行 PNG 像素行：返回 (w, h, rows, note)；rows=[[(r,g,b),...],...]。"""
    w, h, depth, ctype, _comp, _filt, inter = hdr
    if inter != 0:
        raise ValueError("interlaced PNG unsupported (interlace=%d)" % inter)
    if w <= 0 or h <= 0:
        raise ValueError("bad dimensions %dx%d" % (w, h))
    if w * h > max_pixels:
        raise ValueError("image too large for pure-python probe (%dx%d > %d px)"
                         % (w, h, max_pixels))
    note = None
    if ctype == 3:
        if depth != 8 or not plte:
            raise ValueError("palette PNG needs depth=8 + PLTE (depth=%d)" % depth)
        nch, bpc = 1, 1
    elif ctype in (0, 4):
        if depth not in (8, 16):
            raise ValueError("gray depth %d unsupported (8/16 only)" % depth)
        nch, bpc = (1 if ctype == 0 else 2), depth // 8
        if depth == 16:
            note = "16-bit samples down-converted to high byte for probing"
    elif ctype in (2, 6):
        if depth not in (8, 16):
            raise ValueError("RGB depth %d unsupported (8/16 only)" % depth)
        nch, bpc = (3 if ctype == 2 else 4), depth // 8
        if depth == 16:
            note = "16-bit samples down-converted to high byte for probing"
    else:
        raise ValueError("unsupported color type %d" % ctype)

    try:
        raw = zlib.decompress(bytes(idat))
    except Exception as e:
        raise ValueError("IDAT inflate failed: %s" % e)
    bpp = nch * bpc
    stride = w * bpp
    if len(raw) < (stride + 1) * h:
        raise ValueError("truncated IDAT data")
    rows = []
    prev = bytearray(stride)
    p = 0
    for _y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        elif ft != 0:
            raise ValueError("bad PNG filter type %d" % ft)
        prev = line
        row = []
        if ctype == 3:
            n_pal = len(plte)
            for x in range(w):
                idx = line[x]
                row.append(plte[idx] if idx < n_pal else (0, 0, 0))
        elif depth == 8:
            if ctype in (0, 4):
                for x in range(w):
                    g = line[x * nch]
                    row.append((g, g, g))
            else:
                for x in range(w):
                    o = x * nch
                    row.append((line[o], line[o + 1], line[o + 2]))
        else:  # 16-bit → high byte
            step = nch * 2
            for x in range(w):
                o = x * step
                if ctype in (0, 4):
                    g = line[o]
                    row.append((g, g, g))
                else:
                    row.append((line[o], line[o + 2], line[o + 4]))
        rows.append(row)
    return w, h, rows, note


def png_write(path: str, w: int, h: int, pix) -> None:
    """写 8bit RGB PNG（纯标准库）。pix=[[(r,g,b),...],...]。"""
    raw = bytearray()
    for row in pix:
        raw.append(0)
        for (r, g, b) in row:
            raw += bytes((r & 255, g & 255, b & 255))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    hdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    blob = (PNG_SIG + chunk(b"IHDR", hdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


# ---------------------------------------------------------------- 颜色/线条分析
def lum(px) -> int:
    return (px[0] * 299 + px[1] * 587 + px[2] * 114) // 1000


def hsv_hue(px) -> float:
    r, g, b = px
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        return -1.0
    if mx == r:
        h = (60.0 * ((g - b) / float(d))) % 360.0
    elif mx == g:
        h = 60.0 * ((b - r) / float(d)) + 120.0
    else:
        h = 60.0 * ((r - g) / float(d)) + 240.0
    return h


def dominant_colors(pix, w, h, top=8):
    total = w * h
    step = max(1, int((total / 160000.0) ** 0.5))
    cnt = Counter()
    n = 0
    for y in range(0, h, step):
        row = pix[y]
        for x in range(0, w, step):
            r, g, b = row[x]
            cnt[(r >> 4, g >> 4, b >> 4)] += 1
            n += 1
    out = []
    n_buckets = len(cnt)
    for (qr, qg, qb), c in cnt.most_common(top):
        rgb = [qr * 16 + 8, qg * 16 + 8, qb * 16 + 8]
        out.append({
            "hex": "#%02x%02x%02x" % tuple(rgb),
            "rgb": rgb,
            "share": round(c / float(n or 1), 4),
            "saturated": (max(rgb) - min(rgb)) >= 48,
        })
    return out, n_buckets


def saturated_clouds(pix, w, h, top=6):
    """高饱和像素按色相 30° 分箱：数量/占比/包围盒/质心 → 曲线与图例颜色候选。"""
    total = w * h
    step = 1 if total <= 1_200_000 else 2
    bins = {}
    sampled = 0
    for y in range(0, h, step):
        row = pix[y]
        for x in range(0, w, step):
            px = row[x]
            mx, mn = max(px), min(px)
            if mx < 80 or (mx - mn) < 50:
                continue
            hb = int(hsv_hue(px) // 30) * 30
            b = bins.get(hb)
            if b is None:
                b = bins[hb] = {"count": 0, "x0": x, "x1": x, "y0": y, "y1": y,
                                "sr": 0, "sg": 0, "sb": 0}
            b["count"] += 1
            if x < b["x0"]:
                b["x0"] = x
            if x > b["x1"]:
                b["x1"] = x
            if y < b["y0"]:
                b["y0"] = y
            if y > b["y1"]:
                b["y1"] = y
            b["sr"] += px[0]
            b["sg"] += px[1]
            b["sb"] += px[2]
        sampled += (w + step - 1) // step
    peaks = sorted(bins.items(), key=lambda kv: -kv[1]["count"])[:top]
    out = []
    for hb, b in peaks:
        c = b["count"]
        out.append({
            "hue_bin_deg": hb,
            "count": c,
            "share_of_image": round(c / float(sampled or 1), 5),
            "mean_rgb": [b["sr"] // c, b["sg"] // c, b["sb"] // c],
            "hex": "#%02x%02x%02x" % (b["sr"] // c, b["sg"] // c, b["sb"] // c),
            "bbox": [b["x0"], b["y0"], b["x1"], b["y1"]],
            "centroid": [round((b["x0"] + b["x1"]) / 2.0, 1),
                         round((b["y0"] + b["y1"]) / 2.0, 1)],
        })
    return out


def dark_line_scan(pix, w, h, dark_thr=100):
    """单次扫描：暗像素的行/列计数与跨度 → 水平/竖直线（轴线候选）。"""
    rc = [0] * h
    cc = [0] * w
    rmin = [w] * h
    rmax = [-1] * h
    cmin = [h] * w
    cmax = [-1] * w
    for y in range(h):
        row = pix[y]
        for x in range(w):
            if lum(row[x]) < dark_thr:
                rc[y] += 1
                cc[x] += 1
                if x < rmin[y]:
                    rmin[y] = x
                if x > rmax[y]:
                    rmax[y] = x
                if y < cmin[x]:
                    cmin[x] = y
                if y > cmax[x]:
                    cmax[x] = y
    return rc, cc, rmin, rmax, cmin, cmax


def group_runs(idx, gap=2):
    runs = []
    for i in idx:
        if runs and i - runs[-1][-1] <= gap:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


def find_axes_from_scan(rc, cc, rmin, rmax, cmin, cmax, w, h):
    """返回水平线列表与竖直线列表（按长度排序）。"""
    hlines = []
    for run in group_runs([y for y in range(h) if rc[y] >= frac_of(w)], gap=2):
        ymid = run[len(run) // 2]
        hlines.append({"rows": [run[0], run[-1]], "mid_row": ymid,
                       "dark_px": rc[ymid],
                       "span": [min(rmin[y] for y in run), max(rmax[y] for y in run)]})
    vlines = []
    for run in group_runs([x for x in range(w) if cc[x] >= frac_of(h)], gap=2):
        xmid = run[len(run) // 2]
        vlines.append({"cols": [run[0], run[-1]], "mid_col": xmid,
                       "dark_px": cc[xmid],
                       "span": [min(cmin[x] for x in run), max(cmax[x] for x in run)]})
    return hlines, vlines


def frac_of(total):
    return int(round(total * 0.45))


def tick_candidates(pix, w, h, axis, kind, dark_thr=100, max_depth=11, min_run=3):
    """沿轴线外侧条带找短暗线 → 刻度线中心像素坐标。kind="x"（水平轴，刻度在其下）/
    "y"（竖直轴，刻度在其左）。"""
    out = []
    if kind == "x":                              # 水平轴（x）：轴线下方条带，逐列找
        y0 = axis["rows"][1] + 2
        y1 = min(h, y0 + max_depth)
        x0, x1 = max(0, axis["span"][0] - 2), min(w - 1, axis["span"][1] + 2)
        candidates = []
        for x in range(x0, x1 + 1):
            c = 0
            for y in range(y0, y1):
                if lum(pix[y][x]) < dark_thr:
                    c += 1
            if c >= min_run:
                candidates.append(x)
        for run in group_runs(candidates, gap=1):
            out.append(int(round(sum(run) / float(len(run)))))
    else:                                        # 竖直轴（y）：轴线左侧条带，逐行找
        x1 = axis["cols"][0] - 2
        x0 = max(0, x1 - max_depth)
        y0, y1 = max(0, axis["span"][0] - 2), min(h - 1, axis["span"][1] + 2)
        candidates = []
        for y in range(y0, y1 + 1):
            c = 0
            row = pix[y]
            for x in range(x0, x1 + 1):
                if lum(row[x]) < dark_thr:
                    c += 1
            if c >= min_run:
                candidates.append(y)
        for run in group_runs(candidates, gap=1):
            out.append(int(round(sum(run) / float(len(run)))))
    return out


def guess_class(signals):
    """仅启发性提示（最终分类由模型看图决定，不采信旧标签）。"""
    if signals["has_axes"] and signals["white_ratio"] >= 0.25 \
            and 0.0002 <= signals["sat_ratio"] <= 0.45:
        return "plot", "medium"
    if signals["white_ratio"] >= 0.55 and signals["n_color_buckets"] <= 16:
        return "schematic", "low"
    if signals["sat_ratio"] > 0.30 or signals["n_color_buckets"] > 400:
        return "photo", "low"
    return "unknown", "low"


def try_ocr(path: str, enabled: bool = True):
    if not enabled:
        return {"available": False, "engine": None, "reason": "ocr disabled"}
    for exe in ("tesseract", "ocr-tool"):
        found = shutil.which(exe)
        if not found:
            continue
        try:
            if exe == "tesseract":
                cmd = [found, path, "stdout", "--psm", "6"]
            else:
                cmd = [found, path]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            txt = (p.stdout or "").strip()
            return {"available": True, "engine": exe, "ok": p.returncode == 0,
                    "chars": len(txt), "text": txt[:1500]}
        except Exception as e:
            return {"available": True, "engine": exe, "ok": False,
                    "error": "%s: %s" % (type(e).__name__, e)}
    return {"available": False, "engine": None,
            "reason": "no OCR binary on PATH (tesseract / ocr-tool)"}


def make_crop(pix, w, h, box, zoom, out_path):
    x0, y0, x1, y1 = box
    x0, x1 = max(0, min(x0, x1)), min(w - 1, max(x0, x1))
    y0, y1 = max(0, min(y0, y1)), min(h - 1, max(y0, y1))
    zoom = max(1, min(int(zoom), 8))
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    if cw * zoom * ch * zoom > 2_000_000:
        raise ValueError("crop too large after zoom (%dx%d)" % (cw * zoom, ch * zoom))
    out = []
    for y in range(y0, y1 + 1):
        row = []
        for x in range(x0, x1 + 1):
            row.extend([pix[y][x]] * zoom)
        for _ in range(zoom):
            out.append(list(row))
    png_write(out_path, cw * zoom, ch * zoom, out)
    return {"box": [x0, y0, x1, y1], "zoom": zoom, "out": out_path,
            "out_size": [cw * zoom, ch * zoom]}


def sniff_format(data: bytes):
    if data[:8] == PNG_SIG:
        return "png"
    if data[:2] == b"\xff\xd8":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:2] == b"BM":
        return "bmp"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return "unknown"


def probe_one(path: str, expected_sha, crop_box, zoom, crop_out, want_ocr,
              max_pixels, idx):
    rec = {"file": path, "exists": False, "bytes": None, "sha256": None,
           "sha256_expected": expected_sha, "sha_match": None, "format": None,
           "width": None, "height": None, "bit_depth": None, "color_type": None,
           "color_model": None, "interlaced": None, "has_alpha": None,
           "text_chunks": [], "decoded": False, "decode_note": None,
           "class_guess": "unknown", "class_confidence": None,
           "class_signals": None, "dominant_colors": [], "saturated_clouds": [],
           "axis_candidates": None, "ticks_x_px": [], "ticks_y_px": [],
           "plot_area_px": None, "ocr": None, "crop": None,
           "tool_calls": 0, "warnings": []}
    calls = 0
    try:
        if not path or not os.path.isfile(path):
            rec["warnings"].append("图片文件不存在：%s（列为缺口，不得构造其像素读数）" % path)
            rec["decode_note"] = "file missing"
            rec["ocr"] = {"available": False, "reason": "file missing"}
            return rec
        rec["exists"] = True
        with open(path, "rb") as f:
            data = f.read()
        rec["bytes"] = len(data)
        rec["sha256"] = hashlib.sha256(data).hexdigest()
        calls += 1
        if expected_sha:
            rec["sha_match"] = (rec["sha256"].lower() == str(expected_sha).lower())
            if not rec["sha_match"]:
                rec["warnings"].append("sha256 与工单声明不一致：工单=%s 实际=%s"
                                       % (str(expected_sha)[:16], rec["sha256"][:16]))
        fmt = sniff_format(data)
        rec["format"] = fmt
        if fmt != "png":
            rec["decode_note"] = ("format=%s：纯标准库解码器只支持非隔行 8/16bit PNG，"
                                  "仅返回字节数/sha256，像素线索不可得" % fmt)
            rec["ocr"] = try_ocr(path, want_ocr)
            calls += 1 if want_ocr else 0
            rec["tool_calls"] = calls
            return rec

        hdr, idat, plte, texts, tags = png_parse(data)
        w, h, depth, ctype, _c, _f, inter = hdr
        rec.update({"width": w, "height": h, "bit_depth": depth, "color_type": ctype,
                    "color_model": COLOR_MODELS.get(ctype, "unknown"),
                    "interlaced": bool(inter), "has_alpha": ctype in (4, 6),
                    "text_chunks": texts[:8]})
        calls += 1
        try:
            w, h, pix, note = png_decode(data, hdr, idat, plte, max_pixels)
        except Exception as e:
            rec["decode_note"] = str(e)
            rec["ocr"] = try_ocr(path, want_ocr)
            rec["tool_calls"] = calls + (1 if want_ocr else 0)
            return rec
        rec["decoded"] = True
        rec["decode_note"] = note
        calls += 1

        dom, n_buckets = dominant_colors(pix, w, h)
        rec["dominant_colors"] = dom
        calls += 1
        clouds = saturated_clouds(pix, w, h)
        rec["saturated_clouds"] = clouds
        calls += 1

        rc, cc, rmin, rmax, cmin, cmax = dark_line_scan(pix, w, h)
        hlines, vlines = find_axes_from_scan(rc, cc, rmin, rmax, cmin, cmax, w, h)
        calls += 1
        x_axis = None
        y_axis = None
        if hlines:
            # 优先底部且最长的水平线（x 轴常见位置）
            x_axis = sorted(hlines, key=lambda l: (-(l["span"][1] - l["span"][0]),
                                                   -l["mid_row"]))[0]
        if vlines:
            # 优先左侧且最长的竖线（y 轴常见位置）
            v_candidates = [l for l in vlines if l["mid_col"] <= w * 0.6] or vlines
            y_axis = sorted(v_candidates, key=lambda l: (-(l["span"][1] - l["span"][0]),
                                                         l["mid_col"]))[0]
        rec["axis_candidates"] = {"x_axis": x_axis, "y_axis": y_axis,
                                  "h_lines": hlines[:6], "v_lines": vlines[:6],
                                  "note": "水平暗线=行方向≥45%宽；竖线=列方向≥45%高；"
                                          "span 含贴轴刻度像素（略长于纯轴线）；"
                                          "双轴/网格线时请结合图像自行判断哪条是数据轴"}
        if x_axis and y_axis:
            rec["ticks_x_px"] = tick_candidates(pix, w, h, x_axis, "x")
            rec["ticks_y_px"] = tick_candidates(pix, w, h, y_axis, "y")
            calls += 1
            rec["plot_area_px"] = {"left": y_axis["mid_col"],
                                   "right": x_axis["span"][1],
                                   "top": y_axis["span"][0],
                                   "bottom": x_axis["mid_row"]}

        white = sum(1 for y in range(0, h, max(1, h // 120))
                    for x in range(0, w, max(1, w // 120))
                    if lum(pix[y][x]) >= 240)
        dark = sum(1 for y in range(0, h, max(1, h // 120))
                   for x in range(0, w, max(1, w // 120))
                   if lum(pix[y][x]) < 100)
        sat = sum(1 for y in range(0, h, max(1, h // 120))
                  for x in range(0, w, max(1, w // 120))
                  if max(pix[y][x]) - min(pix[y][x]) >= 50 and max(pix[y][x]) >= 80)
        nsamp = len(range(0, h, max(1, h // 120))) * len(range(0, w, max(1, w // 120)))
        signals = {"has_axes": bool(x_axis and y_axis),
                   "white_ratio": round(white / float(nsamp or 1), 3),
                   "dark_ratio": round(dark / float(nsamp or 1), 4),
                   "sat_ratio": round(sat / float(nsamp or 1), 4),
                   "n_color_buckets": n_buckets,
                   "n_saturated_clouds": len(clouds),
                   "ticks_x": len(rec["ticks_x_px"]), "ticks_y": len(rec["ticks_y_px"])}
        rec["class_signals"] = signals
        g, conf = guess_class(signals)
        rec["class_guess"], rec["class_confidence"] = g, conf
        rec["class_note"] = "启发式提示，仅作参考；最终 image_class 由模型看图判定"

        rec["ocr"] = try_ocr(path, want_ocr)
        calls += 1 if want_ocr else 0
        if crop_box:
            try:
                x0, y0, x1, y1 = [int(v) for v in crop_box.replace(",", " ").split()[:4]]
                if not crop_out:
                    crop_out = os.path.join(".", "probe_crop_%d.png" % idx)
                rec["crop"] = make_crop(pix, w, h, (x0, y0, x1, y1), zoom, crop_out)
                calls += 1
            except Exception as e:
                rec["warnings"].append("crop 失败：%s: %s" % (type(e).__name__, e))
    except Exception as e:
        rec["warnings"].append("探测异常（已捕获，退出码 0）：%s: %s" % (type(e).__name__, e))
    rec["tool_calls"] = calls
    return rec


def resolve_case_images(case_path, input_root):
    out = []
    try:
        with open(case_path, "r", encoding="utf-8") as f:
            case = json.load(f)
    except Exception as e:
        return out, "case.json 读取失败（%s: %s）" % (type(e).__name__, e)
    scope = case.get("organizer_supplied_scope") or {}
    for it in scope.get("required_actual_image_files") or []:
        fp = it.get("file") if isinstance(it, dict) else str(it)
        sha = it.get("sha256") if isinstance(it, dict) else None
        if not fp:
            continue
        cand = [fp, os.path.join(input_root, fp), os.path.join(input_root, "case", fp)]
        path = next((c for c in cand if os.path.exists(c)), cand[1])
        out.append((path, sha))
    return out, None


def main() -> int:
    ap = _LenientParser()
    ap.add_argument("--image", action="append", default=[], help="图片路径（可重复）")
    ap.add_argument("--case", default=None, help="case.json：自动探测工单 required_actual_image_files")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out", default="/app/work/img_probe.json")
    ap.add_argument("--crop", default=None, help="局部放大框 x0,y0,x1,y1（像素）")
    ap.add_argument("--zoom", type=int, default=4)
    ap.add_argument("--crop-out", default=None, help="放大图输出路径（工作目录，勿进交付包）")
    ap.add_argument("--ocr", dest="ocr", action="store_true", default=True)
    ap.add_argument("--no-ocr", dest="ocr", action="store_false")
    ap.add_argument("--max-pixels", type=int, default=MAX_PIXELS_DEFAULT)
    args = ap.parse_args()

    report = {"tool": TOOL, "version": VERSION, "images": [],
              "counts": {"images_requested": 0, "images_probed": 0, "decoded": 0,
                         "unsupported_or_missing": 0, "total_tool_calls": 0,
                         "ocr_available": False},
              "notes": []}
    try:
        targets = [(p, None) for p in args.image]
        if args.case:
            extra, err = resolve_case_images(args.case, args.input_root)
            if err:
                report["notes"].append(err)
            for path, sha in extra:
                if not any(os.path.normcase(os.path.abspath(p)) ==
                           os.path.normcase(os.path.abspath(path)) for p, _ in targets):
                    targets.append((path, sha))
        if not targets:
            report["notes"].append("未指定 --image 或 --case（或工单未列图片）；无探测对象")
        report["counts"]["images_requested"] = len(targets)
        crop_out = args.crop_out
        if args.crop and not crop_out:
            base = os.path.splitext(args.out)[0] if args.out and args.out != "-" \
                else os.path.join(".", "img_probe")
            crop_out = base + "_crop.png"
        for i, (path, sha) in enumerate(targets):
            rec = probe_one(path, sha, args.crop, args.zoom, crop_out,
                            args.ocr, args.max_pixels, i)
            report["images"].append(rec)
            report["counts"]["images_probed"] += 1
            if rec["decoded"]:
                report["counts"]["decoded"] += 1
            else:
                report["counts"]["unsupported_or_missing"] += 1
            report["counts"]["total_tool_calls"] += rec["tool_calls"]
            if (rec.get("ocr") or {}).get("available"):
                report["counts"]["ocr_available"] = True
        if not report["counts"]["ocr_available"]:
            report["notes"].append("OCR 不可用（无 tesseract/ocr-tool）：文字/刻度值仍由模型直读，"
                                   "像素候选供坐标参考")
    except Exception as e:
        report["notes"].append("未预期异常（%s: %s）——已捕获，退出码 0" % (type(e).__name__, e))

    try:
        if args.out and args.out != "-":
            os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception as e:
        sys.stderr.write("[img_probe] WARN 写盘失败（%s）\n" % e)

    c = report["counts"]
    print("[img_probe] images=%d decoded=%d unsupported_or_missing=%d tool_calls=%d ocr=%s → %s"
          % (c["images_probed"], c["decoded"], c["unsupported_or_missing"],
             c["total_tool_calls"], c["ocr_available"], args.out))
    for im in report["images"]:
        if im["decoded"]:
            print("  %s %dx%d %s class_guess=%s ticks_x=%d ticks_y=%d clouds=%d axis=%s"
                  % (os.path.basename(im["file"]), im["width"], im["height"],
                     im["color_model"], im["class_guess"], len(im["ticks_x_px"]),
                     len(im["ticks_y_px"]), len(im["saturated_clouds"]),
                     bool((im.get("axis_candidates") or {}).get("x_axis"))))
        else:
            print("  %s: 未解码（%s）" % (os.path.basename(im["file"]), im.get("decode_note")))
        for w in im.get("warnings") or []:
            print("    warn: %s" % w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
