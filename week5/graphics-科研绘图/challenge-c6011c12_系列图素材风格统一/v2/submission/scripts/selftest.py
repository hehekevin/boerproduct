#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 合成样例端到端自检（黑盒调用 case_probe.py / style_engine.py）。

用法：
  python3 scripts/selftest.py            运行全部用例
  python3 scripts/selftest.py --keep     保留临时目录以查看产物
  python3 scripts/selftest.py --verbose  额外打印子进程 stderr

只使用自造的合成 SVG / JSON / CSV（不读取真实案例答案、不联网、仅标准库）。
退出码恒 0；末尾打印：
  SUMMARY: <N> PASS / <M> FAIL
  SELFTEST_RESULT: PASS | FAIL
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "style_engine.py")
PROBE = os.path.join(HERE, "case_probe.py")
CONFIG = os.path.join(os.path.dirname(HERE), "config.json")

_VERBOSE = "--verbose" in sys.argv
_PASS = [0]
_FAIL = []

CONTRACT_LIST = ["case_id", "status", "style_config", "unified_figures", "asset_mapping",
                 "compliance_checks", "exceptions"]
DEFAULT_CONTRACT = ["style_config", "unified_figures", "asset_mapping", "compliance_checks", "exceptions"]

STYLE_F1 = {
    "palette": {"primary": "#1f4e79", "accent": "#e07b39", "text": "#1f2937",
                "background": "#ffffff", "grid": "#d9dee6"},
    "fonts": {"family": "Helvetica, Arial, sans-serif", "title": 16, "label": 11, "axis": 10, "tick": 9},
    "strokes": {"thin": 0.75, "regular": 1.5, "bold": 2.5},
    "rules_text": ["系列图统一使用参考调色板、无衬线字体与三档线宽"],
}

STYLE_F2 = {
    "colors": ["#1F4E79", "#E07B39", "#1F2937", "#FFFFFF", "#D9DEE6", "#2E8B57"],
    "fonts": {"family": "DejaVu Sans, Arial, sans-serif",
              "sizes": {"title": 18, "subtitle": 14, "label": 12, "axis": 11, "tick": 10}},
    "stroke_widths": {"thin": 1.0, "regular": 1.5, "bold": 3.0},
    "background": "#ffffff",
    "rules_text": ["三张系列图共用同一色板、字体与线宽"],
}


# ---------------------------------------------------------------------------
# tiny helpers (stdlib only)
# ---------------------------------------------------------------------------
def check(cond, msg):
    if cond:
        _PASS[0] += 1
        print("PASS  " + msg)
    else:
        _FAIL.append(msg)
        print("FAIL  " + msg)


def w(path, text, encoding="utf-8"):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding=encoding, newline="\n") as f:
        f.write(text)


def wb(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def wj(path, obj):
    w(path, json.dumps(obj, ensure_ascii=False, indent=1))


def rj(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def rt(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def run(args, script=None, timeout=300):
    cmd = [sys.executable, script or ENGINE] + list(args)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    try:
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env)
        rc, out, err = p.returncode, p.stdout or "", p.stderr or ""
    except Exception as e:
        rc, out, err = -1, "", str(e)
    if _VERBOSE and err.strip():
        print("  [stderr] " + err.strip()[:400])
    return rc, out, err


def last_json(stdout):
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def png_check(path):
    """校验 PNG 头/尺寸/IDAT 可解压，并抽样估计非白像素占比。"""
    try:
        data = open(path, "rb").read()
    except Exception:
        return {"valid": False, "reason": "unreadable"}
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"valid": False, "reason": "signature"}
    pos, w_, h_, idat, ended, depth, ctype = 8, 0, 0, b"", False, 0, 0
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR" and len(body) >= 13:
            w_, h_, depth, ctype = struct.unpack(">IIBB", body[:10])
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            ended = True
            break
        pos += 12 + ln
    if not ended or not w_ or not h_:
        return {"valid": False, "reason": "structure"}
    try:
        raw = zlib.decompress(idat)
    except Exception:
        return {"valid": False, "reason": "idat"}
    ch = 3 if ctype == 2 else (1 if ctype == 0 else 0)
    if ch == 0 or depth != 8:
        return {"valid": True, "width": w_, "height": h_, "bytes": len(data), "nonwhite": None}
    stride = w_ * ch + 1
    if len(raw) < stride * h_:
        return {"valid": True, "width": w_, "height": h_, "bytes": len(data), "nonwhite": None}
    nonwhite = total = 0
    for y in range(0, h_, max(1, h_ // 40)):
        row = raw[y * stride + 1:(y + 1) * stride]
        for x in range(0, w_, max(1, w_ // 40)):
            o = x * ch
            if o + ch <= len(row):
                total += 1
                if ch == 3:
                    if row[o] < 248 or row[o + 1] < 248 or row[o + 2] < 248:
                        nonwhite += 1
                elif row[o] < 248:
                    nonwhite += 1
    return {"valid": True, "width": w_, "height": h_, "bytes": len(data),
            "nonwhite": round(nonwhite / max(1, total), 4)}


def svg_doc(w_, h_, nodes, fam="Times New Roman"):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s">\n'
            '  <rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>\n%s\n</svg>\n'
            % (w_, h_, w_, h_, fam, w_, h_, "\n".join("  " + n for n in nodes)))


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
def make_f1(root):
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "inputs", "series")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "case-01-01", "task": "F1 两图统一（合成样例）",
        "output_contract": CONTRACT_LIST,
        "figures": ["inputs/series/series_a.svg", "inputs/series/series_b.svg"]})
    wj(os.path.join(s, "style.json"), STYLE_F1)
    w(os.path.join(s, "series_a.svg"), svg_doc(640, 420, [
        '<text x="320" y="30" font-size="17" text-anchor="middle" fill="#000000">图 A 合成样例一</text>',
        '<g id="node-a" transform="translate(80,70)">',
        '  <rect x="0" y="0" width="120" height="70" rx="6" fill="#123456" stroke="#333333" stroke-width="1.2"/>',
        '  <text x="60" y="90" font-size="12" text-anchor="middle" fill="#222222">样本 A 12 h</text>',
        '</g>',
        '<line x1="80" y1="300" x2="560" y2="300" stroke="#333333" stroke-width="1.5"/>',
        '<text x="320" y="330" font-size="10" text-anchor="middle" fill="#1f4e79">fig-1</text>',
    ]))
    w(os.path.join(s, "series_b.svg"), svg_doc(640, 420, [
        '<text x="320" y="30" font-size="15" text-anchor="middle" fill="#000000">图 B 合成样例二</text>',
        '<circle cx="140" cy="180" r="34" fill="#8b0000" stroke="#000000" stroke-width="2"/>',
        '<rect x="300" y="140" width="200" height="80" fill="#e5e5e5" stroke="#1f2937" stroke-width="2"/>',
        '<text x="400" y="250" font-size="12" text-anchor="middle" fill="#111111">读数 0.85</text>',
    ], fam="Georgia"))
    return inp


def make_f2(root):
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "inputs", "series")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "case-01-02", "task": "F2 三图 + 嵌套 style",
        "output_contract": {"required_fields": ["case_id", "status", "style_config", "unified_figures",
                                                 "compliance_checks", "exceptions"]},
        "figures": [{"file": "inputs/series/series_1.svg"},
                    {"file": "inputs/series/series_2.svg"},
                    {"file": "inputs/series/series_3.svg"}]})
    wj(os.path.join(s, "style.json"), STYLE_F2)
    w(os.path.join(s, "series_1.svg"), svg_doc(560, 380, [
        '<text x="280" y="28" font-size="20" text-anchor="middle" fill="#000000">第 1 张 合成图</text>',
        '<rect x="60" y="80" width="160" height="90" fill="#0a5f2a" stroke="#444444" stroke-width="0.5"/>',
        '<text x="140" y="200" font-size="13.5" text-anchor="middle" fill="#333333">处理组 1</text>',
    ], fam="Times New Roman"))
    w(os.path.join(s, "series_2.svg"), svg_doc(560, 380, [
        '<text x="280" y="28" font-size="19" text-anchor="middle" fill="#000000">第 2 张 合成图</text>',
        '<circle cx="160" cy="140" r="42" fill="#1f77b4" stroke="#222222" stroke-width="2.2"/>',
        '<text x="280" y="230" font-size="8" text-anchor="middle" fill="#555555">处理组 2</text>',
        '<line x1="240" y1="100" x2="480" y2="100" stroke="#777777" stroke-width="4"/>',
    ], fam="Arial"))
    w(os.path.join(s, "series_3.svg"), svg_doc(560, 380, [
        '<text x="280" y="28" font-size="18" text-anchor="middle" fill="#000000">第 3 张 合成图</text>',
        '<polygon points="80,120 200,120 140,220" fill="#ff7f0e" stroke="#666666" stroke-width="2.5"/>',
        '<text x="280" y="260" font-size="11" text-anchor="middle" fill="#666666">处理组 3</text>',
    ], fam="Georgia"))
    return inp


def make_f3(root):
    """素材替换 + 术语替换（BOM/分号 CSV）。"""
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "inputs", "series")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "01-03", "task": "F3 素材替换 + 术语替换",
        "output_contract": CONTRACT_LIST,
        "figures": ["inputs/series/series_a.svg", "inputs/series/series_b.svg"],
        "asset_mapping": "inputs/series/assets_map.json"})
    wj(os.path.join(s, "style.json"), {
        "palette": {"primary": "#1f4e79", "accent": "#e07b39", "text": "#1f2937", "background": "#ffffff",
                    "grid": "#d9dee6", "secondary": "#2e8b57"},
        "fonts": {"family": "Helvetica, Arial, sans-serif", "title": 16, "label": 11, "axis": 10, "tick": 9},
        "strokes": {"thin": 0.75, "regular": 1.5, "bold": 2.5},
        "rules_text": ["对象素材按 assets_map 替换并保持外框尺寸"]})
    wj(os.path.join(s, "assets_map.json"), {
        "sample_tube": "sample_tube.svg", "incubator": "incubator.svg", "plate_reader": "plate_reader.svg"})
    w(os.path.join(s, "sample_tube.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 100" width="40" height="100">\n'
      '  <rect x="12" y="6" width="16" height="80" rx="4" fill="#9ecae1" stroke="#08519c" stroke-width="2"/>\n'
      '  <line x1="12" y1="26" x2="28" y2="26" stroke="#08519c" stroke-width="1.5"/>\n</svg>\n')
    w(os.path.join(s, "incubator.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80" width="100" height="80">\n'
      '  <rect x="4" y="10" width="92" height="64" rx="6" fill="#d9d9d9" stroke="#4d4d4d" stroke-width="2.5"/>\n'
      '  <rect x="18" y="26" width="64" height="34" fill="#ffffff" stroke="#4d4d4d" stroke-width="1.5"/>\n</svg>\n')
    w(os.path.join(s, "plate_reader.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 70" width="100" height="70">\n'
      '  <rect x="2" y="30" width="96" height="36" rx="4" fill="#bfbfbf" stroke="#333333" stroke-width="2"/>\n'
      '  <circle cx="24" cy="20" r="10" fill="#ffffff" stroke="#333333" stroke-width="1.5"/>\n</svg>\n')
    w(os.path.join(s, "series_a.svg"), svg_doc(640, 420, [
        '<text x="320" y="30" font-size="17" text-anchor="middle" fill="#000000">图 1 培养与检测流程</text>',
        '<g id="obj-tube-1" data-object="sample_tube" transform="translate(60,60)">',
        '  <rect x="0" y="0" width="40" height="100" fill="#c6dbef" stroke="#333333" stroke-width="1.2"/>',
        '  <text x="20" y="120" font-size="12" text-anchor="middle" fill="#222222">未标注管</text>',
        '</g>',
        '<g id="obj-inc-1" data-object="incubator" transform="translate(180,60)">',
        '  <rect x="0" y="0" width="100" height="80" fill="#eeeeee" stroke="#666666" stroke-width="1"/>',
        '</g>',
        '<g id="obj-reader-1" data-object="plate_reader" transform="translate(360,60)">',
        '  <rect x="0" y="0" width="100" height="70" fill="#dddddd" stroke="#555555" stroke-width="1"/>',
        '</g>',
        '<line x1="80" y1="260" x2="560" y2="260" stroke="#333333" stroke-width="1.2"/>',
        '<text x="320" y="290" font-size="12" text-anchor="middle" fill="#111111">反应时间 12 h</text>',
        '<text x="320" y="320" font-size="10" text-anchor="middle" fill="#1f4e79">fig1</text>',
    ]))
    w(os.path.join(s, "series_b.svg"), svg_doc(640, 420, [
        '<text x="320" y="30" font-size="15" text-anchor="middle" fill="#000000">图 2 检测结果</text>',
        '<circle cx="120" cy="180" r="30" fill="#8b0000" stroke="#000000" stroke-width="2"/>',
        '<circle cx="220" cy="180" r="30" fill="#1f77b4" stroke="#000000" stroke-width="2"/>',
        '<rect x="320" y="140" width="200" height="80" fill="#e5e5e5" stroke="#1f2937" stroke-width="1.5"/>',
        '<text x="420" y="250" font-size="12" text-anchor="middle" fill="#111111">读数 0.85</text>',
        '<g id="obj-tube-2" data-object="sample_tube" transform="translate(480,60)">',
        '  <rect x="0" y="0" width="40" height="100" fill="#9ecae1" stroke="#3a3a3a" stroke-width="1"/>',
        '</g>',
    ], fam="Georgia"))
    wb(os.path.join(s, "terms.csv"),
       "\ufeffsrc;dst;scope\n未标注管;样品管;01-03\n反应时间;孵育时间;all\n".encode("utf-8"))
    return inp


def make_f4(root):
    """逗号 JSON 风格 CSV：scope=all 与 scope=单图文件名。"""
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "terms")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "case-01-04-f4", "task": "F4 术语替换（逗号 CSV + scope）",
        "output_contract": CONTRACT_LIST,
        "figures": ["inputs/terms/series_1.svg", "inputs/terms/series_2.svg"]})
    wj(os.path.join(inp, "inputs", "terms", "style.json"), STYLE_F1)
    w(os.path.join(s, "series_1.svg"), svg_doc(500, 320, [
        '<text x="250" y="28" font-size="16" text-anchor="middle" fill="#000000">样本 甲</text>',
        '<rect x="60" y="70" width="140" height="80" fill="#336699" stroke="#333333" stroke-width="1.5"/>',
        '<text x="130" y="190" font-size="12" text-anchor="middle" fill="#111111">检测 乙 0.5</text>',
    ]))
    w(os.path.join(s, "series_2.svg"), svg_doc(500, 320, [
        '<text x="250" y="28" font-size="16" text-anchor="middle" fill="#000000">样本 丙</text>',
        '<circle cx="140" cy="120" r="30" fill="#996633" stroke="#222222" stroke-width="1.5"/>',
        '<text x="280" y="190" font-size="12" text-anchor="middle" fill="#222222">检测 丁 0.7</text>',
    ]))
    w(os.path.join(s, "terms.csv"), "old,new,scope\n样本,样品,all\n检测,测定,series_1.svg\n")
    return inp


def make_f5(root):
    """术语表（term + definition 两列）→ 不应改写图稿文字。"""
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "series")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "case-glossary", "task": "F5 术语表模式",
        "output_contract": CONTRACT_LIST, "figures": ["series/series_1.svg", "series/series_2.svg"]})
    wj(os.path.join(s, "style.json"), STYLE_F1)
    for i, colr in ((1, "#336699"), (2, "#996633")):
        w(os.path.join(s, "series_%d.svg" % i), svg_doc(500, 320, [
            '<text x="250" y="28" font-size="16" text-anchor="middle" fill="#000000">精度与重复性 图 %d</text>' % i,
            '<rect x="60" y="70" width="140" height="80" fill="%s" stroke="#333333" stroke-width="1.5"/>' % colr,
        ]))
    w(os.path.join(s, "terms.csv"), "term,definition\n精度,测量结果的可靠程度\n重复性,多次测量结果的一致程度\n")
    return inp


def make_e1(root):
    """无 style.json / 无 case.json：默认派生。"""
    inp = os.path.join(root, "input")
    s = os.path.join(inp, "series")
    w(os.path.join(s, "series_a.svg"), svg_doc(600, 400, [
        '<text x="300" y="28" font-size="17" text-anchor="middle" fill="#000000">无样式样例一</text>',
        '<rect x="80" y="80" width="160" height="90" fill="#1f4e79" stroke="#333333" stroke-width="1.2"/>',
        '<text x="160" y="200" font-size="12" text-anchor="middle" fill="#222222">甲 10</text>',
    ]))
    w(os.path.join(s, "series_b.svg"), svg_doc(600, 400, [
        '<text x="300" y="28" font-size="15" text-anchor="middle" fill="#000000">无样式样例二</text>',
        '<circle cx="180" cy="140" r="40" fill="#e07b39" stroke="#000000" stroke-width="2"/>',
        '<text x="300" y="220" font-size="12" text-anchor="middle" fill="#111111">乙 20</text>',
    ], fam="Georgia"))
    return inp


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------
def test_f1(tmp):
    print("== F1 两图 + style.json（标准契约 list） ==")
    root = os.path.join(tmp, "f1")
    inp = make_f1(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work, "--case-id", "case-01-01"])
    final = last_json(so) or {}
    check(rc == 0, "F1 退出码 0")
    check(final.get("ok") is True, "F1 返回 ok=true")
    check(final.get("status") == "success", "F1 status=success（实际 %r）" % final.get("status"))
    check(final.get("verdict") == "PASS", "F1 机检 verdict=PASS（实际 %r）" % final.get("verdict"))
    top = rj(os.path.join(out, "result.json")) or {}
    check(top.get("case_id") == "case-01-01", "F1 result.json 顶层 case_id=case-01-01")
    miss = [k for k in CONTRACT_LIST if k not in top]
    check(not miss, "F1 result.json 顶层含全部契约字段（缺 %s）" % miss)
    res = top.get("result") or {}
    check(len(res.get("unified_figures") or []) == 2, "F1 unified_figures 含 2 张图")
    cc = res.get("compliance_checks") or {}
    check(cc.get("verdict") == "PASS", "F1 compliance_checks.verdict=PASS")
    pf = cc.get("per_figure") or []
    strict_ok = len(pf) == 2 and all(
        (p.get("conservation") or {}).get("mode") == "strict"
        and (p.get("conservation") or {}).get("ids_ok")
        and (p.get("conservation") or {}).get("texts_ok")
        and (p.get("conservation") or {}).get("elements_ok") for p in pf)
    check(strict_ok, "F1 两图严格守恒（mode=strict，ids/texts/elements 全通过）")
    cfg = res.get("style_config") or {}
    pal = cfg.get("palette") or {}
    check(pal.get("primary") == "#1f4e79" and pal.get("accent") == "#e07b39"
          and pal.get("background") == "#ffffff", "F1 调色板解析自 style.json（primary/accent/background）")
    check((cfg.get("fonts") or {}).get("family") == "Helvetica, Arial, sans-serif", "F1 字体族取自 style.json")
    sa, sb = os.path.join(out, "series_a.svg"), os.path.join(out, "series_b.svg")
    ta, tb = rt(sa), rt(sb)
    check(os.path.isfile(sa) and os.path.isfile(sb), "F1 输出 series_a.svg / series_b.svg 存在")
    check('id="node-a"' in ta and "样本 A 12 h" in ta and "fig-1" in ta, "F1 输出保留节点 id 与原文文本")
    check(("#123456" not in ta) and ("#8b0000" not in tb) and ("#e5e5e5" not in tb), "F1 原始杂色已归并到调色板")
    check('font-family="Helvetica, Arial, sans-serif"' in ta and 'font-size="16"' in ta,
          "F1 输出套用统一字体族与字号阶梯（17→16）")
    pa, pb = png_check(os.path.join(out, "series_a.png")), png_check(os.path.join(out, "series_b.png"))
    check(pa["valid"] and pb["valid"] and pa.get("width") == 640 and pa.get("height") == 420
          and pb.get("width") == 640, "F1 两张 PNG 预览合法且尺寸 640x420")
    check((pa.get("nonwhite") or 0) > 0.002 and (pb.get("nonwhite") or 0) > 0.002,
          "F1 PNG 预览非空白（非白占比 %s / %s）" % (pa.get("nonwhite"), pb.get("nonwhite")))
    s = final.get("summary") or {}
    check(bool(s.get("palette_uniform") and s.get("font_uniform") and s.get("size_uniform")
               and s.get("stroke_uniform")), "F1 跨图检查：配色/字体/字号/线宽全部统一")


def test_f2(tmp):
    print("== F2 三图 + 嵌套 style（colors 数组 / fonts.sizes / stroke_widths） ==")
    root = os.path.join(tmp, "f2")
    inp = make_f2(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True, "F2 退出码 0 且 ok=true")
    check(final.get("case_id") == "case-01-02", "F2 case_id 取自 case.json（%r）" % final.get("case_id"))
    check(final.get("status") == "success" and final.get("verdict") == "PASS",
          "F2 status=success / verdict=PASS（%r / %r）" % (final.get("status"), final.get("verdict")))
    check(len(final.get("figures") or []) == 3, "F2 处理 3 张图")
    top = rj(os.path.join(out, "result.json")) or {}
    cfg = (top.get("result") or {}).get("style_config") or {}
    check((cfg.get("fonts") or {}).get("family") == "DejaVu Sans, Arial, sans-serif",
          "F2 嵌套 fonts.family 解析正确（%r）" % (cfg.get("fonts") or {}).get("family"))
    pal = set((cfg.get("palette") or {}).values())
    check("#1f4e79" in pal and "#2e8b57" in pal and "#e07b39" in pal,
          "F2 colors 数组解析为 6 色调色板（%s）" % sorted(pal))
    sizes = (cfg.get("fonts") or {}).get("allowed_sizes") or []
    check(all(x in sizes for x in (18.0, 14.0, 12.0, 11.0, 10.0)), "F2 fonts.sizes 解析为字号阶梯（%s）" % sizes)
    widths = (cfg.get("strokes") or {}).get("allowed") or []
    check(widths == [1.0, 1.5, 3.0], "F2 stroke_widths 解析为线宽阶梯（%s）" % widths)
    import re as _re
    out_sizes, out_widths, out_cols = set(), set(), set()
    for i in (1, 2, 3):
        t = rt(os.path.join(out, "series_%d.svg" % i))
        out_sizes.update(float(x) for x in _re.findall(r'font-size="([0-9.]+)"', t))
        out_widths.update(float(x) for x in _re.findall(r'stroke-width="([0-9.]+)"', t))
        out_cols.update(x.lower() for x in _re.findall(r'#[0-9a-fA-F]{6}', t))
    check(out_sizes and all(any(abs(s - a) <= 0.06 for a in sizes) for s in out_sizes),
          "F2 输出字号全部落在阶梯内（%s）" % sorted(out_sizes))
    check(out_widths and all(any(abs(w - a) <= 0.06 for a in widths) for w in out_widths),
          "F2 输出线宽全部落在阶梯内（%s）" % sorted(out_widths))
    check(out_cols and out_cols <= pal, "F2 输出颜色全部属于调色板（leak=%s）" % sorted(out_cols - pal))
    pngs = [png_check(os.path.join(out, "series_%d.png" % i)) for i in (1, 2, 3)]
    check(all(p["valid"] and (p.get("nonwhite") or 0) > 0.002 for p in pngs)
          and [p.get("width") for p in pngs] == [560, 560, 560], "F2 三张 PNG 预览合法、非空白、尺寸 560x380")
    texts_ok = all("第 %d 张 合成图" % i in rt(os.path.join(out, "series_%d.svg" % i)) for i in (1, 2, 3))
    check(texts_ok, "F2 三张图的标题文本原样保留")
    s = final.get("summary") or {}
    check(s.get("distinct_fonts_after") == 1 and bool(s.get("palette_uniform")),
          "F2 统一后字体族 1 种、调色板无泄漏")


def test_f3(tmp):
    print("== F3 素材替换 + 术语替换（BOM/分号 CSV + scope） ==")
    root = os.path.join(tmp, "f3")
    inp = make_f3(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work, "--case-id", "01-03"])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True, "F3 退出码 0 且 ok=true")
    check(final.get("status") == "success" and final.get("verdict") == "PASS",
          "F3 status=success / verdict=PASS（%r / %r）" % (final.get("status"), final.get("verdict")))
    top = rj(os.path.join(out, "result.json")) or {}
    res = top.get("result") or {}
    ta, tb = rt(os.path.join(out, "series_a.svg")), rt(os.path.join(out, "series_b.svg"))
    check(os.path.isfile(os.path.join(out, "series_a.svg")) and os.path.isfile(os.path.join(out, "series_b.svg")),
          "F3 输出两张统一后的 SVG")
    check('data-object="sample_tube"' in ta and 'data-asset-used="sample_tube"' in ta
          and 'data-asset-used="incubator"' in ta and 'data-asset-used="plate_reader"' in ta,
          "F3 series_a 三处占位均替换为对应素材并保留 data-object")
    check('data-asset-used="sample_tube"' in tb, "F3 series_b 的 sample_tube 占位也已替换")
    check("样品管" in ta and "未标注管" not in ta, "F3 术语替换：未标注管→样品管（scope=case_id）")
    check("孵育时间 12 h" in ta and "反应时间" not in ta and "12 h" in ta,
          "F3 术语替换：反应时间→孵育时间（scope=all），数值 12 h 未动")
    check('transform="translate(' in ta and "scale(" in ta, "F3 素材按占位包围盒等比缩放并落 transform")
    am = res.get("asset_mapping") or {}
    o2a = am.get("object_to_asset") or {}
    check(set(o2a.keys()) == {"sample_tube", "incubator", "plate_reader"},
          "F3 asset_mapping.object_to_asset 含 3 个对象（%s）" % sorted(o2a.keys()))
    st = (am.get("asset_files") or {}).get("sample_tube") or {}
    check(sorted(st.get("used_in") or []) == ["series_a", "series_b"],
          "F3 asset_files.sample_tube.used_in 记录两张图复用（%s）" % st.get("used_in"))
    used = res.get("assets_used") or []
    check(len(used) == 4 and {u["object"] for u in used} == {"sample_tube", "incubator", "plate_reader"},
          "F3 assets_used 记录 4 次替换（sample_tube×2 + incubator + plate_reader）")
    taps = res.get("terms_applied") or []
    tpairs = {(x.get("old"), x.get("new")) for x in taps}
    check(tpairs == {("未标注管", "样品管"), ("反应时间", "孵育时间")}
          and sum(x.get("count", 0) for x in taps) == 2, "F3 terms_applied 记录 2 处替换")
    cc = res.get("compliance_checks") or {}
    pf = cc.get("per_figure") or []
    check(cc.get("verdict") == "PASS" and len(pf) == 2
          and all((p.get("conservation") or {}).get("mode") == "asset_substitution"
                  and (p.get("conservation") or {}).get("ids_ok")
                  and (p.get("conservation") or {}).get("texts_ok") for p in pf),
          "F3 素材替换模式守恒通过（ids/texts 未丢，元素数可比）")
    pa, pb = png_check(os.path.join(out, "series_a.png")), png_check(os.path.join(out, "series_b.png"))
    check(pa["valid"] and pb["valid"] and (pa.get("nonwhite") or 0) > 0.002,
          "F3 PNG 预览合法且非空白")


def test_f4(tmp):
    print("== F4 术语替换（逗号 CSV，scope=all / 单图文件名） ==")
    root = os.path.join(tmp, "f4")
    inp = make_f4(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work, "--case-id", "case-01-04-f4"])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True and final.get("status") == "success"
          and final.get("verdict") == "PASS",
          "F4 运行成功且机检 PASS（%r / %r）" % (final.get("status"), final.get("verdict")))
    t1 = rt(os.path.join(out, "series_1.svg"))
    t2 = rt(os.path.join(out, "series_2.svg"))
    check("样品 甲" in t1 and "样本" not in t1 and "测定 乙 0.5" in t1 and "检测" not in t1,
          "F4 series_1 命中 scope=all 与 scope=series_1.svg 两条规则")
    check("样品 丙" in t2 and "检测 丁 0.7" in t2 and "测定" not in t2,
          "F4 series_2 只命中 scope=all，保留 检测（scope=series_1.svg 不外溢）")
    top = rj(os.path.join(out, "result.json")) or {}
    taps = (top.get("result") or {}).get("terms_applied") or []
    check(sum(x.get("count", 0) for x in taps) == 3, "F4 共替换 3 处（样本×2 + 检测×1）")
    check(all("检测" not in x.get("old", "") or x.get("figure_id") == "series_1" for x in taps),
          "F4 terms_applied 记录了检测→测定的唯一图稿 series_1")


def test_f5(tmp):
    print("== F5 术语表模式（term + definition 两列，只读参考不改写） ==")
    root = os.path.join(tmp, "f5")
    inp = make_f5(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True, "F5 退出码 0 且 ok=true")
    top = rj(os.path.join(out, "result.json")) or {}
    res = top.get("result") or {}
    tt = (res.get("compliance_checks") or {}).get("terms") or {}
    check(tt.get("mode") == "glossary", "F5 terms.csv 识别为 glossary 模式（%r）" % tt.get("mode"))
    check((res.get("terms_applied") or []) == [], "F5 术语表不产生文字替换")
    gloss = res.get("terms_glossary") or []
    check(len(gloss) == 2 and gloss[0].get("term") == "精度" and "可靠" in gloss[0].get("definition", ""),
          "F5 术语条目随结果输出（2 条）")
    t1 = rt(os.path.join(out, "series_1.svg"))
    check("精度与重复性 图 1" in t1 and "可靠程度" not in t1, "F5 图稿原文未被释义文本污染")
    check(final.get("status") == "success" and final.get("verdict") == "PASS",
          "F5 status=success / verdict=PASS（%r / %r）" % (final.get("status"), final.get("verdict")))


def test_e1(tmp):
    print("== E1 无 style.json / 无 case.json（默认派生 + 推断契约） ==")
    root = os.path.join(tmp, "e1")
    inp = make_e1(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work, "--case-id", "case-nostyle"])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True, "E1 退出码 0 且 ok=true")
    check(final.get("status") == "success" and final.get("verdict") == "PASS",
          "E1 无样式文件也能统一（%r / %r）" % (final.get("status"), final.get("verdict")))
    top = rj(os.path.join(out, "result.json")) or {}
    miss = [k for k in (["case_id", "status", "evidence", "uncertainties"] + DEFAULT_CONTRACT) if k not in top]
    check(not miss, "E1 推断契约下 result.json 字段齐全（缺 %s）" % miss)
    check(top.get("case_id") == "case-nostyle", "E1 case_id 取 --case-id（%r）" % top.get("case_id"))
    idx = rj(os.path.join(work, "case_index.json")) or {}
    check(idx.get("contract_source") == "inferred", "E1 contract_source=inferred")
    cfg = (top.get("result") or {}).get("style_config") or {}
    check(len(cfg.get("palette") or {}) >= 3, "E1 调色板按原图颜色分布自动派生（%d 色）" % len(cfg.get("palette") or {}))
    check('font-family="Arial, Helvetica, sans-serif"' in rt(os.path.join(out, "series_a.svg")),
          "E1 无 style.json 时套用默认字体族 Arial, Helvetica, sans-serif")
    check(os.path.isfile(os.path.join(out, "series_a.png")) and os.path.isfile(os.path.join(out, "series_b.png")),
          "E1 两张 PNG 预览已生成")


def test_e2(tmp):
    print("== E2 坏 SVG（截断 XML）不崩、照实记异常 ==")
    root = os.path.join(tmp, "e2")
    inp = os.path.join(root, "input")
    wj(os.path.join(inp, "case.json"), {"case_id": "case-broken", "output_contract": CONTRACT_LIST,
                                        "figures": ["series_a.svg", "broken.svg"]})
    wj(os.path.join(inp, "style.json"), STYLE_F1)
    w(os.path.join(inp, "series_a.svg"), svg_doc(400, 300, [
        '<text x="200" y="28" font-size="16" text-anchor="middle" fill="#000000">正常图</text>',
        '<rect x="60" y="70" width="120" height="80" fill="#123456" stroke="#333333" stroke-width="1.5"/>',
    ]))
    w(os.path.join(inp, "broken.svg"), '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200"><rect x="10" y="10"')
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work])
    final = last_json(so) or {}
    check(rc == 0 and final.get("ok") is True, "E2 退出码 0 且 ok=true")
    check(final.get("status") == "partial" and final.get("verdict") == "WARN",
          "E2 坏图降级为 partial/WARN（%r / %r）" % (final.get("status"), final.get("verdict")))
    top = rj(os.path.join(out, "result.json")) or {}
    ex = (top.get("result") or {}).get("exceptions") or []
    check(any("parse_failed" in str(e) for e in ex), "E2 exceptions 记录 parse_failed（不掩盖）")
    check(os.path.isfile(os.path.join(out, "series_a.svg")) and os.path.isfile(os.path.join(out, "broken.svg")),
          "E2 正常图已统一、坏图按原样复制保留")
    check(os.path.isfile(os.path.join(out, "broken.png")), "E2 坏图仍产出降级预览 PNG")
    good = [p for p in (top.get("result") or {}).get("compliance_checks", {}).get("per_figure", [])
            if p.get("figure_id") == "series_a"]
    check(bool(good) and good[0].get("ok") is True, "E2 正常图校验仍为 ok=true")


def test_e3(tmp):
    print("== E3 未知契约字段 + 异常输入（空目录 / 不存在目录 / 错参） ==")
    root = os.path.join(tmp, "e3")
    inp = os.path.join(root, "input")
    wj(os.path.join(inp, "case.json"), {
        "case_id": "case-extra",
        "output_contract": {"style_config": "样式配置", "unified_figures": {"type": "array"},
                            "radar_plot": {"type": "array"}, "my_custom_metric": "自定义指标"},
        "figures": ["series_a.svg", "series_b.svg"]})
    wj(os.path.join(inp, "style.json"), STYLE_F1)
    w(os.path.join(inp, "series_a.svg"), svg_doc(420, 300, [
        '<text x="210" y="28" font-size="16" text-anchor="middle" fill="#000000">契约样例一</text>',
        '<rect x="60" y="70" width="120" height="80" fill="#123456" stroke="#333333" stroke-width="1.5"/>',
    ]))
    w(os.path.join(inp, "series_b.svg"), svg_doc(420, 300, [
        '<text x="210" y="28" font-size="15" text-anchor="middle" fill="#000000">契约样例二</text>',
        '<circle cx="140" cy="120" r="30" fill="#8b0000" stroke="#000000" stroke-width="2"/>',
    ]))
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc, so, _ = run(["run", "--input", inp, "--out", out, "--work", work])
    final = last_json(so) or {}
    top = rj(os.path.join(out, "result.json")) or {}
    res = top.get("result") or {}
    check(rc == 0 and final.get("ok") is True and final.get("status") == "success",
          "E3 含未知契约字段仍运行成功（%r）" % final.get("status"))
    check("radar_plot" in top and "my_custom_metric" in top, "E3 未知契约字段出现在 result.json 顶层")
    check("radar_plot" in res and "my_custom_metric" in res, "E3 未知契约字段也写入 result 子对象")
    check(any("extra_contract_fields" in str(u) for u in (top.get("uncertainties") or [])),
          "E3 uncertainties 如实标注额外契约字段的语义映射")

    # 空目录
    empty = os.path.join(root, "empty_in")
    os.makedirs(empty, exist_ok=True)
    out2, work2 = os.path.join(root, "out2"), os.path.join(root, "work2")
    rc2, so2, _ = run(["run", "--input", empty, "--out", out2, "--work", work2])
    f2 = last_json(so2) or {}
    t2 = rj(os.path.join(out2, "result.json")) or {}
    check(rc2 == 0 and f2.get("ok") is True and f2.get("status") == "failed",
          "E3 空输入目录：退出码 0、status=failed（%r）" % f2.get("status"))
    ex2 = (t2.get("result") or {}).get("exceptions") or []
    check(any("no_figure_produced" in str(e) for e in ex2) and (t2.get("result") or {}).get("unified_figures") == [],
          "E3 空输入目录：交付合法 result.json 并记 no_figure_produced")

    # 不存在目录
    out3, work3 = os.path.join(root, "out3"), os.path.join(root, "work3")
    rc3, so3, _ = run(["run", "--input", os.path.join(root, "no-such-dir"), "--out", out3, "--work", work3])
    f3 = last_json(so3) or {}
    check(rc3 == 0 and f3.get("ok") is True and f3.get("status") == "failed"
          and os.path.isfile(os.path.join(out3, "result.json")),
          "E3 不存在的输入目录：退出码 0、写出 failed 结果")
    check(rj(os.path.join(out3, "result.json")) is not None, "E3 不存在目录的 result.json 仍可解析")

    # 错参 / 未知子命令
    rc4, so4, _ = run([])
    j4 = last_json(so4) or {}
    check(rc4 == 0 and j4.get("ok") is True and isinstance(j4.get("commands"), list) and len(j4.get("commands")) >= 5,
          "E3 无参数：退出码 0 并打印 5+ 个子命令用法")
    rc5, so5, _ = run(["bogus-subcommand"])
    j5 = last_json(so5) or {}
    check(rc5 == 0 and j5.get("ok") is False, "E3 未知子命令：退出码 0、ok=false")
    rc6, so6, _ = run(["run", "--input", inp, "--out", os.path.join(root, "out6"), "--work", os.path.join(root, "work6"),
                       "--unknown-flag", "xyz", "--another"])
    j6 = last_json(so6) or {}
    check(rc6 == 0 and j6.get("ok") is True, "E3 未知参数被忽略而非报错（rc=0, ok=true）")
    rc7, so7, _ = run(["--input", inp, "--work", os.path.join(root, "w7"), "--out", os.path.join(root, "o7"),
                       "--no-write", "--bogus"], script=PROBE)
    j7 = last_json(so7) or {}
    check(rc7 == 0 and j7.get("ok") is True and not os.path.exists(os.path.join(root, "w7", "case_index.json")),
          "E3 case_probe --no-write 不落盘且容忍未知参数")


def test_e4_chain(tmp):
    print("== E4 分步链路：probe → build → apply → check → result ==")
    root = os.path.join(tmp, "e4")
    inp = make_f1(root)
    out, work = os.path.join(root, "out"), os.path.join(root, "work")
    rc0, so0, _ = run(["--input", inp, "--work", work, "--out", out, "--case-id", "case-step"], script=PROBE)
    j0 = last_json(so0) or {}
    idx_p, cfg_p = os.path.join(work, "case_index.json"), os.path.join(work, "style_config.json")
    check(rc0 == 0 and j0.get("ok") is True and os.path.isfile(idx_p)
          and os.path.isfile(os.path.join(out, "result.json")),
          "E4 probe：落 case_index.json + 结果骨架")
    rc1, so1, _ = run(["build", "--index", idx_p, "--out", cfg_p, "--defaults", CONFIG])
    j1 = last_json(so1) or {}
    check(rc1 == 0 and j1.get("ok") is True and os.path.isfile(cfg_p) and j1.get("family") == "Helvetica, Arial, sans-serif",
          "E4 build：生成 style_config.json（含 color_map 摘要）")
    rc2, so2, _ = run(["apply", "--index", idx_p, "--config", cfg_p, "--out", out, "--work", work])
    j2 = last_json(so2) or {}
    check(rc2 == 0 and j2.get("ok") is True and j2.get("figures") == 2
          and os.path.isfile(os.path.join(work, "figures_manifest.json")),
          "E4 apply：写 2 张 SVG+PNG 与 figures_manifest.json")
    rc3, so3, _ = run(["check", "--index", idx_p, "--config", cfg_p, "--out", out, "--work", work])
    j3 = last_json(so3) or {}
    check(rc3 == 0 and j3.get("ok") is True and j3.get("verdict") == "PASS"
          and os.path.isfile(os.path.join(work, "style_check.json")),
          "E4 check：verdict=PASS 并落 style_check.json")
    rc4, so4, _ = run(["result", "--index", idx_p, "--config", cfg_p, "--work", work,
                       "--out", os.path.join(out, "result.json")])
    j4 = last_json(so4) or {}
    top = rj(os.path.join(out, "result.json")) or {}
    check(rc4 == 0 and j4.get("ok") is True and top.get("case_id") == "case-step"
          and top.get("status") == "success", "E4 result：合成最终 result.json（status=success）")
    check(all(os.path.isfile(os.path.join(out, f)) for f in
              ("style_config.json", "asset_mapping.json", "terms_applied.json", "style_check.json", "result.json")),
          "E4 交付目录含 result/style_config/asset_mapping/terms_applied/style_check")


def main():
    tmp = tempfile.mkdtemp(prefix="g01_selftest_")
    print("selftest tmp: " + tmp)
    try:
        for fn in (test_f1, test_f2, test_f3, test_f4, test_f5, test_e1, test_e2, test_e3, test_e4_chain):
            try:
                fn(tmp)
            except Exception as e:
                import traceback
                _FAIL.append("%s raised %s" % (fn.__name__, e))
                print("FAIL  %s raised %s" % (fn.__name__, e))
                if _VERBOSE:
                    traceback.print_exc()
    finally:
        if "--keep" in sys.argv:
            print("kept tmp dir: " + tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print("SUMMARY: %d PASS / %d FAIL" % (_PASS[0], len(_FAIL)))
    if _FAIL:
        print("FAILED_CHECKS:")
        for m in _FAIL:
            print("  - " + m)
    print("SELFTEST_RESULT: %s" % ("PASS" if not _FAIL else "FAIL"))


if __name__ == "__main__":
    try:
        main()
    except Exception as _e:
        print("FAIL  selftest crashed: %s" % _e)
        print("SELFTEST_RESULT: FAIL")
    sys.exit(0)
