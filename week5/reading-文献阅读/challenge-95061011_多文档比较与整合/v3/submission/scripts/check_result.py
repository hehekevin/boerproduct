#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_result.py — 兼容入口：转发到 verify_check.py（C1–C14 核验）。

保留旧版命令形态：
  python check_result.py --result R.json [--workorder WO.json] [--case C.json]
      [--corpus /app/work/corpus.json] [--out-dir /app/output] [--out report.json]
等价于：
  python verify_check.py --result R.json --workorder WO.json --case C.json \
      --corpus /app/work/corpus.json --out-dir /app/output --out report.json
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import verify_check
except Exception as e:  # pragma: no cover
    print("[check_result] 无法加载 verify_check.py: %s" % e)
    sys.exit(1)


if __name__ == "__main__":
    try:
        sys.exit(verify_check.main())
    except SystemExit:
        raise
    except Exception as e:
        print("[check_result] 异常降级: %s" % e)
        sys.exit(1)
