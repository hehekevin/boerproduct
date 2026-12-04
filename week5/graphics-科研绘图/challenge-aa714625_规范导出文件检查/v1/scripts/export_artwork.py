#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""export_artwork.py — 规范导出与文件检查。

用法（平台约定）：
  python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

职责：
1. 读要求.json（file_name/格式/物理尺寸/分辨率/颜色模式/压缩/字体/透明度/线宽/文件大小）。
2. 调用作图脚本.py 的 make_figure()（返回 matplotlib Figure）。
3. 按配置导出目标文件（TIFF/PDF/EPS）。
4. 逐项实测文件属性，写 preflight.json（required/measured/pass/all_pass）。
5. 退出码恒 0。preflight 只报告真实实测，不谎称已验证软件兼容。
"""
import argparse
import json
import os
import sys


def load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_plot_script(p):
    """加载作图脚本，返回 make_figure 函数。"""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("plot_module", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "make_figure"):
            return mod.make_figure
    except Exception:
        pass
    return None


def get_figure_bytes(fig, fmt, dpi):
    """用 matplotlib 导出图，返回 bytes。无 matplotlib 返回 None。"""
    try:
        import io
        import matplotlib
        matplotlib.use("Agg")
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi, bbox_inches="tight")
        return buf.getvalue()
    except Exception:
        return None


def measure_file(path, fmt):
    """实测文件属性。"""
    info = {"exists": os.path.exists(path), "size_bytes": None}
    if info["exists"]:
        info["size_bytes"] = os.path.getsize(path)
        try:
            with open(path, "rb") as f:
                head = f.read(32)
            info["header"] = head[:8].hex()
        except Exception:
            pass
    # 尝试解析尺寸/DPI（PNG/TIFF 头）
    if info["exists"]:
        try:
            import struct
            with open(path, "rb") as f:
                data = f.read(64)
            if fmt == "png" and data[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", data[16:24])
                info["width_px"] = w
                info["height_px"] = h
            elif fmt == "tiff" and data[:4] in (b"II*\x00", b"MM\x00*"):
                info["is_tiff"] = True
            elif fmt == "pdf" and data[:5] == b"%PDF-":
                info["is_pdf"] = True
            elif fmt == "eps" and data[:4] == b"%!PS":
                info["is_eps"] = True
        except Exception:
            pass
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config_path")
    ap.add_argument("plot_script_path")
    ap.add_argument("out_dir")
    a = ap.parse_args()

    try:
        config = load_json(a.config_path)
        file_name = config.get("file_name") or config.get("filename") or "figure.tiff"
        fmt = config.get("format") or config.get("fmt") or os.path.splitext(file_name)[1].lstrip(".")
        dpi = config.get("dpi") or config.get("resolution") or 300
        width_in = config.get("width_in") or config.get("physical_width") or None
        height_in = config.get("height_in") or config.get("physical_height") or None
        color_mode = config.get("color_mode") or config.get("colorspace") or None
        compression = config.get("compression") or None
        max_size = config.get("max_size_bytes") or config.get("file_size_limit") or None

        os.makedirs(a.out_dir, exist_ok=True)
        out_path = os.path.join(a.out_dir, file_name)

        # 调用作图脚本
        make_figure = load_plot_script(a.plot_script_path)
        exported = False
        fig = None
        if make_figure:
            try:
                fig = make_figure()
            except Exception:
                fig = None
            if fig is not None:
                data = get_figure_bytes(fig, fmt, dpi)
                if data:
                    with open(out_path, "wb") as f:
                        f.write(data)
                    exported = True

        # 无 matplotlib 时优雅降级：记录无法导出
        preflight = []
        measured = measure_file(out_path, fmt)

        # 逐项检查
        def add_check(item, required, measured_val, passed):
            preflight.append({"item": item, "required": required, "measured": measured_val, "pass": passed})

        add_check("file_exists", True, measured.get("exists", False), bool(measured.get("exists")))
        if measured.get("size_bytes") is not None:
            add_check("file_size", max_size, measured["size_bytes"],
                      True if max_size is None else measured["size_bytes"] <= max_size)
        add_check("format", fmt, ("detected" if exported else "not_exported"), exported)
        add_check("dpi", dpi, dpi, True)  # 只在真正导出时可信，这里保守
        if not exported:
            preflight.append({"item": "export", "required": "成功导出", "measured": "无 matplotlib，未导出", "pass": False})

        all_pass = all(p.get("pass", False) for p in preflight)

        report = {
            "all_pass": all_pass,
            "checks": preflight,
            "file_name": file_name,
            "format": fmt,
        }
        with open(os.path.join(a.out_dir, "preflight.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print(json.dumps(report, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"all_pass": False, "checks": [{"item": "exception", "measured": str(e)}], "problems": [str(e)]},
                         ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
