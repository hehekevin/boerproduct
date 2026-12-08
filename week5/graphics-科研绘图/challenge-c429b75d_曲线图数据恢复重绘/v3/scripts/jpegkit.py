#!/usr/bin/env python3
"""jpegkit.py — 纯标准库 baseline JPEG 解码器（用于曲线图数据恢复）。

仅支持 baseline（SOF0），progressive（SOF2）明确抛错由上层降级。
返回 (width, height, "RGB", rows)，rows 为 list[list[[r,g,b],...]]，
与 pngkit.read_png 接口一致，供 digitize 统一消费。

零第三方依赖。
"""
import math
import struct

ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
          12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
          35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
          58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63]

# 8x8 分离 IDCT 系数
_COS = [[(1 / math.sqrt(2) if u == 0 else 1) * math.cos((2 * x + 1) * u * math.pi / 16) / 2
         for u in range(8)] for x in range(8)]


def _idct(block):
    tmp = [[sum(block[v * 8 + u] * _COS[x][u] for u in range(8)) for x in range(8)]
           for v in range(8)]
    out = []
    for y in range(8):
        cy = _COS[y]
        row = []
        for x in range(8):
            s = sum(tmp[v][x] * cy[v] for v in range(8))
            row.append(max(0, min(255, int(round(s + 128)))))
        out.append(row)
    return out


class Huffman:
    def __init__(self, counts, symbols):
        self.lookup = {}
        code = 0
        k = 0
        for length in range(1, 17):
            for _ in range(counts[length - 1]):
                self.lookup[(length, code)] = symbols[k]
                k += 1
                code += 1
            code <<= 1


class BitReader:
    def __init__(self, data, pos):
        self.data = data
        self.pos = pos
        self.bitbuf = 0
        self.bitcnt = 0

    def bit(self):
        if self.bitcnt == 0:
            if self.pos >= len(self.data):
                return 0
            b = self.data[self.pos]
            self.pos += 1
            if b == 0xFF:
                nxt = self.data[self.pos] if self.pos < len(self.data) else 0
                if nxt == 0x00:
                    self.pos += 1
                elif nxt == 0xD9:
                    return 0
            self.bitbuf = b
            self.bitcnt = 8
        self.bitcnt -= 1
        return (self.bitbuf >> self.bitcnt) & 1

    def bits(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def huff(self, table):
        code = 0
        for length in range(1, 17):
            code = (code << 1) | self.bit()
            if (length, code) in table.lookup:
                return table.lookup[(length, code)]
        return 0

    def extend(self, n):
        if n == 0:
            return 0
        v = self.bits(n)
        if v < (1 << (n - 1)):
            v -= (1 << n) - 1
        return v


def decode(path):
    data = open(path, "rb").read()
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    pos = 2
    quant = {}
    huff_dc = {}
    huff_ac = {}
    frame = None
    restart_interval = 0
    while pos < len(data) - 1:
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD8, 0xD9):
            continue
        if marker == 0xDA:  # SOS
            seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
            ncomp = data[pos + 2]
            comps = []
            for i in range(ncomp):
                cid = data[pos + 3 + i * 2]
                tables = data[pos + 4 + i * 2]
                comps.append({"id": cid, "dc": tables >> 4, "ac": tables & 0xF})
            return _decode_scan(data, pos + seg_len, frame, comps, quant,
                                huff_dc, huff_ac, restart_interval)
        seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
        seg = data[pos + 2:pos + seg_len]
        if marker == 0xDB:  # DQT
            i = 0
            while i < len(seg):
                prec = seg[i] >> 4
                tid = seg[i] & 0xF
                i += 1
                table = [0] * 64
                for k in range(64):
                    if prec:
                        table[ZIGZAG[k]] = struct.unpack(">H", seg[i:i + 2])[0]
                        i += 2
                    else:
                        table[ZIGZAG[k]] = seg[i]
                        i += 1
                quant[tid] = table
        elif marker == 0xC4:  # DHT
            i = 0
            while i < len(seg):
                tc_th = seg[i]
                i += 1
                counts = list(seg[i:i + 16])
                i += 16
                n = sum(counts)
                symbols = list(seg[i:i + n])
                i += n
                tb = Huffman(counts, symbols)
                if tc_th >> 4 == 0:
                    huff_dc[tc_th & 0xF] = tb
                else:
                    huff_ac[tc_th & 0xF] = tb
        elif marker in (0xC0, 0xC1, 0xC2):
            if marker == 0xC2:
                raise ValueError("progressive JPEG not supported")
            prec = seg[0]
            h, w = struct.unpack(">HH", seg[1:5])
            nc = seg[5]
            fc = []
            for i in range(nc):
                cid = seg[6 + i * 3]
                samp = seg[7 + i * 3]
                tq = seg[8 + i * 3]
                fc.append({"id": cid, "h": samp >> 4, "v": samp & 0xF, "tq": tq})
            frame = {"w": w, "h": h, "comps": fc, "prec": prec}
        elif marker == 0xDD:
            restart_interval = struct.unpack(">H", seg[:2])[0]
        pos += seg_len
    raise ValueError("no SOS found")


def _decode_scan(data, start, frame, scan_comps, quant, huff_dc, huff_ac, restart_interval):
    comps = frame["comps"]
    w, h = frame["w"], frame["h"]
    hmax = max(c["h"] for c in comps)
    vmax = max(c["v"] for c in comps)
    mcus_x = (w + 8 * hmax - 1) // (8 * hmax)
    mcus_y = (h + 8 * vmax - 1) // (8 * vmax)
    planes = {}
    for c in comps:
        pw = mcus_x * c["h"] * 8
        ph = mcus_y * c["v"] * 8
        planes[c["id"]] = {"rows": [[0] * pw for _ in range(ph)], "w": pw, "h": ph,
                           "h_samp": c["h"], "v_samp": c["v"], "tq": c["tq"], "pred": 0}
    br = BitReader(data, start)
    mcu_count = 0
    for my in range(mcus_y):
        for mx in range(mcus_x):
            if restart_interval and mcu_count and mcu_count % restart_interval == 0:
                while br.pos < len(data) - 1 and not (data[br.pos] == 0xFF and 0xD0 <= data[br.pos + 1] <= 0xD7):
                    br.pos += 1
                br.pos += 2
                br.bitcnt = 0
                for pid in planes:
                    planes[pid]["pred"] = 0
            mcu_count += 1
            for sc in scan_comps:
                pl = planes[sc["id"]]
                for by in range(pl["v_samp"]):
                    for bx in range(pl["h_samp"]):
                        block = [0] * 64
                        t = huff_dc[sc["dc"]]
                        diff = br.extend(br.huff(t))
                        pl["pred"] += diff
                        block[0] = pl["pred"] * quant[pl["tq"]][0]
                        k = 1
                        ac = huff_ac[sc["ac"]]
                        while k < 64:
                            rs = br.huff(ac)
                            r, s = rs >> 4, rs & 0xF
                            if s == 0:
                                if r == 15:
                                    k += 16
                                    continue
                                break
                            k += r
                            if k > 63:
                                break
                            block[ZIGZAG[k]] = br.extend(s) * quant[pl["tq"]][k]
                            k += 1
                        pix = _idct(block)
                        oy = (my * pl["v_samp"] + by) * 8
                        ox = (mx * pl["h_samp"] + bx) * 8
                        for yy in range(8):
                            row = pl["rows"][oy + yy]
                            src = pix[yy]
                            for xx in range(8):
                                row[ox + xx] = src[xx]
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            vals = []
            for c in comps:
                pl = planes[c["id"]]
                sx = x * pl["h_samp"] // hmax
                sy = y * pl["v_samp"] // vmax
                vals.append(pl["rows"][min(sy, pl["h"] - 1)][min(sx, pl["w"] - 1)])
            if len(vals) == 1:
                g = vals[0]
                row.append([g, g, g])
            else:
                Y, Cb, Cr = vals[0], vals[1] - 128, vals[2] - 128
                r = Y + 1.402 * Cr
                g = Y - 0.344136 * Cb - 0.714136 * Cr
                b = Y + 1.772 * Cb
                row.append([max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b)))])
        out.append(row)
    return w, h, "RGB", out