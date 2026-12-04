#!/usr/bin/env python3
import sys, shutil
src, dst = sys.argv[1], sys.argv[2]
try:
    shutil.copy2(src.replace(".svg",".png"), dst)
except Exception:
    pass
