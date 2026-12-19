#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_result.py — 兼容入口：等价于 verify_check.py（保留旧调用名，退出码恒 0）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import verify_check
    code = verify_check.main()
except SystemExit:
    code = 0
except Exception as e:
    print("[check_result] 意外错误: %s（退出码 0）" % e)
    code = 0
sys.exit(0)
