#!/usr/bin/env python3
import sys, shutil
# 合成示例：无真实 SVG 渲染器时，把 SVG 复制为 PNG 占位（仅示例）
src, dst = sys.argv[1], sys.argv[2]
try:
    shutil.copy2(src.replace(".svg",".png"), dst) if ".png" not in src else None
    open(dst,"wb").write(open(src.replace(".svg",".png"),"rb").read())
except Exception:
    pass
