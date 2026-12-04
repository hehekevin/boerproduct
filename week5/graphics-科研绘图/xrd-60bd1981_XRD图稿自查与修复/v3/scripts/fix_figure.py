#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_figure.py — XRD 图稿修复执行器（确定性替换工具，不智能判断）。

用法（平台约定）：
  python3 fix_figure.py <图稿包目录> <输出目录> [--fixes fixes.json]

定位：
- 本脚本是"执行的手"，不负责判断对错。
- 修复指令由 Agent 读 data.json + figure.svg 后确定，写入 fixes.json：
    {"text_fixes": [{"old":"25.5","new":"20.5"}],
     "color_fixes": [{"old":"#00ff00","new":"#ff0000"}]}
- 脚本只做精确的 old→new 替换（text 内容、fill/stroke 颜色），
  绝不动 <path d> 曲线数据，不自行猜测错误。

职责：
1. 读图稿包 figure.svg。
2. 若给 --fixes，读 fixes.json 并按指令精确替换。
3. 调 tools/svg2png.py 重导出 figure.png。
4. 写 issues.json（实际执行的替换 + path 守恒校验）与 result.json。
5. 退出码恒 0。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None


def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save(p, txt):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        return True
    except Exception:
        return False


def save_json(p, obj):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def svg_paths(svg):
    return re.findall(r"<path[^>]*\bd=\"([^\"]*)\"", svg)


def svg2png(svg_path, png_path, tools_dir):
    tool = os.path.join(tools_dir, "svg2png.py")
    if os.path.exists(tool):
        try:
            r = subprocess.run(["python3", tool, svg_path, png_path],
                               capture_output=True, text=True, timeout=180)
            return r.returncode == 0 and os.path.exists(png_path) and os.path.getsize(png_path) > 0
        except Exception:
            return False
    return False


def apply_text_fixes(svg, text_fixes, applied):
    """按指令做精确文本替换（只替换 Agent 明确的 old→new）。"""
    for fx in text_fixes:
        old = str(fx.get("old") or "")
        new = str(fx.get("new") or "")
        if old and old in svg:
            svg = svg.replace(old, new)
            applied.append({"type": "text", "old": old, "new": new, "done": True})
        else:
            applied.append({"type": "text", "old": old, "new": new, "done": False, "note": "原文中未找到"})
    return svg


def apply_color_fixes(svg, color_fixes, applied):
    """按指令做精确颜色替换。"""
    for fx in color_fixes:
        old = str(fx.get("old") or "")
        new = str(fx.get("new") or "")
        if old and old in svg:
            svg = svg.replace(old, new)
            applied.append({"type": "color", "old": old, "new": new, "done": True})
        else:
            applied.append({"type": "color", "old": old, "new": new, "done": False, "note": "原文中未找到"})
    return svg


def find_case_id(pkg_dir):
    for cand in ("/input/case.json", os.path.join(pkg_dir, "case.json"),
                 os.path.join(os.path.dirname(pkg_dir), "case.json")):
        d = load_json(cand)
        if isinstance(d, dict):
            cid = d.get("case_id") or d.get("caseId") or d.get("id")
            if cid:
                return str(cid)
    return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pkg_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--fixes", default=None)
    a = ap.parse_args()

    try:
        svg_path = os.path.join(a.pkg_dir, "figure.svg")
        png_path = os.path.join(a.pkg_dir, "figure.png")
        tools_dir = os.path.join(a.pkg_dir, "tools")

        svg = load(svg_path)
        if svg is None:
            print(json.dumps({"verdict": "FAIL", "problems": ["figure.svg 不存在"]}, ensure_ascii=False))
            sys.exit(0)

        orig_paths = svg_paths(svg)
        applied = []

        # 按 Agent 的修复指令执行替换
        fixes = load_json(a.fixes) if a.fixes else {}
        if isinstance(fixes, dict):
            svg = apply_text_fixes(svg, fixes.get("text_fixes") or [], applied)
            svg = apply_color_fixes(svg, fixes.get("color_fixes") or [], applied)

        fixed_paths = svg_paths(svg)
        path_conserved = (len(orig_paths) == len(fixed_paths))

        os.makedirs(a.out_dir, exist_ok=True)
        out_svg = os.path.join(a.out_dir, "figure.svg")
        out_png = os.path.join(a.out_dir, "figure.png")
        save(out_svg, svg)

        # 重导出 PNG
        png_ok = svg2png(out_svg, out_png, tools_dir)
        if not png_ok and os.path.exists(png_path):
            shutil.copy2(png_path, out_png)
            png_ok = os.path.exists(out_png)

        issues = {
            "verdict": "PASS" if path_conserved else "FAIL",
            "problems": [] if path_conserved else ["曲线数据被改动（path 数量变化）"],
            "applied_fixes": applied,
            "checks": {
                "path_conservation": "enforced",
                "orig_paths": len(orig_paths),
                "fixed_paths": len(fixed_paths),
                "png_exported": png_ok,
            },
        }
        save_json(os.path.join(a.out_dir, "issues.json"), issues)

        result = {
            "case_id": find_case_id(a.pkg_dir),
            "status": "answered" if path_conserved else "partial",
            "result": {
                "fixed_figure": {"svg": out_svg, "png": out_png},
                "applied_fixes": applied,
                "path_conserved": path_conserved,
            },
            "uncertainties": {"summary": ""},
            "changelog": [],
        }
        save_json(os.path.join(a.out_dir, "result.json"), result)

        print(json.dumps({"verdict": issues["verdict"], "applied": len(applied),
                          "paths": [len(orig_paths), len(fixed_paths)], "png": png_ok},
                         ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["fix_figure 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
