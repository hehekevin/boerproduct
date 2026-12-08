#!/usr/bin/env python3
"""pngkit.py — 纯标准库 PNG 解码器（用于曲线图数据恢复）。

关键：此前实现只支持 8-bit RGB(2)/灰度(0)，一旦 PNG 是 RGBA（color type 6，
matplotlib 与截图默认）、16-bit、调色板(3)、灰度+alpha(4) 或 interlace 隔行
就直接崩溃——这正是真实评测图常见形态。本实现补全这些场景。

支持：
- 位深 8 / 16（打包位深 1/2/4 罕见，明确抛错，由上层降级）
- 颜色类型 0(灰度) / 2(RGB) / 3(调色板) / 4(灰度+alpha) / 6(RGBA)
- interlace 0 / 1（Adam7）
- 5 种滤波（None/Sub/Up/Average/Paeth，含 bpp）

返回 (width, height, "RGB", rows)：rows 为 list[list]，每个像素 [r,g,b]，
始终归一到 8-bit RGB（16 位取高 8 位、调色板查表求色），供 digitize 统一消费。
RGB 复合到不透明白底，忽略 alpha（曲线图为不透明背景）。

零第三方依赖。失败抛异常，由 digitize 上层兜底降级。
"""
import struct
import zlib

SIG = b"\x89PNG\r\n\x1a\n"


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter_lines(raw_data, height, stride, bpp):
    """去掉每行滤波字节并反滤波，返回 bytes（height*stride）。"""
    out = bytearray()
    prev = bytearray(stride)
    p = 0
    for _ in range(height):
        ft = raw_data[p]
        p += 1
        cur = bytearray(raw_data[p:p + stride])
        p += stride
        if ft == 1:  # Sub
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif ft == 2:  # Up
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 0xFF
        elif ft == 3:  # Average
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:  # Paeth
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + _paeth(a, b, c)) & 0xFF
        out.extend(cur)
        prev = cur
    return bytes(out)


def read_png(path):
    raw = open(path, "rb").read()
    if raw[:8] != SIG:
        raise ValueError("not a PNG")
    pos = 8
    w = h = bit_depth = color_type = interlace = None
    idat = b""
    plte = b""
    while pos < len(raw):
        ln = struct.unpack(">I", raw[pos:pos + 4])[0]
        tag = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, bit_depth, color_type, _c, _f, interlace = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        elif tag == b"PLTE":
            plte = data
        elif tag == b"IEND":
            break

    if w is None or h is None:
        raise ValueError("no IHDR")

    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError("unsupported color type %d" % color_type)
    if bit_depth not in (8, 16):
        raise ValueError("unsupported packed bit depth %d" % bit_depth)

    bpp = channels * bit_depth // 8  # bytes per pixel（16bit 时 RGBA=8）
    stride = w * channels * bit_depth // 8
    dec = zlib.decompress(idat)

    if interlace == 0:
        pix = _unfilter_lines(dec, h, stride, bpp)
    else:
        # Adam7 反隔行
        starts = [0, 4, 0, 2, 0, 1, 0]
        col_step = [8, 8, 4, 4, 2, 2, 1]
        row_step = [8, 8, 8, 4, 4, 2, 2]
        full = bytearray(h * stride)
        p = 0
        for i in range(7):
            pw = (w + col_step[i] - 1) // col_step[i]
            ph = (h + row_step[i] - 1) // row_step[i]
            if pw == 0 or ph == 0:
                continue
            pstride = pw * channels * bit_depth // 8
            pass_pix = _unfilter_lines(dec[p:p + ph * (pstride + 1)], ph, pstride, bpp)
            p += ph * (pstride + 1)
            for r in range(ph):
                gy = starts[i] + r * row_step[i]
                if gy >= h:
                    break
                src = pass_pix[r * pstride:(r + 1) * pstride]
                dst_off = gy * stride
                for sx in range(pw):
                    gx = starts[i] + sx * col_step[i]
                    if gx >= w:
                        break
                    s_off = sx * bpp
                    d_off = dst_off + gx * bpp
                    for b in range(bpp):
                        full[d_off + b] = src[s_off + b]
        pix = bytes(full)

    # 调色板
    palette = None
    if color_type == 3:
        n = len(plte) // 3
        palette = [(plte[i * 3], plte[i * 3 + 1], plte[i * 3 + 2]) for i in range(n)]

    def px(x, y, cc):
        """像素 (x,y) 第 cc 通道样本值（0/1 通道索引）。"""
        off = y * stride + x * bpp + cc * (bit_depth // 8)
        if bit_depth == 8:
            return pix[off]
        return struct.unpack(">H", pix[off:off + 2])[0] >> 8  # 16bit 取高 8 位

    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            if color_type == 0:  # 灰度
                g = px(x, y, 0)
                row.append([g, g, g])
            elif color_type == 2:  # RGB
                row.append([px(x, y, 0), px(x, y, 1), px(x, y, 2)])
            elif color_type == 3:  # 调色板
                idx = pix[y * stride + x]
                row.append(list(palette[idx]) if palette and idx < len(palette) else [0, 0, 0])
            elif color_type == 4:  # 灰度+alpha
                g = px(x, y, 0)
                row.append([g, g, g])
            elif color_type == 6:  # RGBA
                row.append([px(x, y, 0), px(x, y, 1), px(x, y, 2)])
        rows.append(row)
    return w, h, "RGB", rows