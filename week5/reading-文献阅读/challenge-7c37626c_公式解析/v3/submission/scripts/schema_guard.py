#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schema_guard.py — 输出契约守卫（结构校验：case_id + output_contract 全字段 + 业务 schema）。

用法：
    python schema_guard.py --result /app/output/result.json [--case /input/case.json] \
        [--extra-schema schema.json] [--root-array 字段1,字段2]
退出码恒 0；结论看 stdout 的 PASS/FAIL（并写 --out JSON，若给出）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def contract_fields(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        return []
    if isinstance(oc, dict):
        for key in ("fields", "required_fields", "result.json", "result"):
            v = oc.get(key)
            if isinstance(v, list):
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--extra-schema", default=None)
    ap.add_argument("--root-array", default=None)
    ap.add_argument("--out", default=None)
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[schema_guard] 参数解析失败；退出码 0")
        return
    problems = []
    result = None
    if not os.path.exists(args.result):
        problems.append("result.json 不存在：%s" % args.result)
    else:
        try:
            result = load_json(args.result)
        except Exception as e:
            problems.append("result.json 不是合法 JSON：%s" % e)
    if isinstance(result, dict):
        if not result.get("case_id"):
            problems.append("缺少 case_id")
        if args.case and os.path.exists(args.case):
            try:
                case = load_json(args.case)
                for f in contract_fields(case):
                    if f not in result:
                        problems.append("缺少 output_contract 字段: %s" % f)
            except Exception as e:
                problems.append("case.json 读取失败（跳过契约校验）: %s" % e)
    elif result is not None:
        problems.append("result.json 顶层不是对象")
    if args.extra_schema and os.path.exists(args.extra_schema):
        try:
            sch = load_json(args.extra_schema)
        except Exception as e:
            sch = {}
            problems.append("extra_schema 读取失败: %s" % e)
        for f in sch.get("required", []):
            if isinstance(result, dict) and f not in result:
                problems.append("缺少业务字段: %s" % f)
        for arr, sub in (sch.get("arrays") or {}).items():
            v = result.get(arr) if isinstance(result, dict) else None
            if v is None:
                problems.append("缺少数组字段: %s" % arr)
                continue
            if not isinstance(v, list):
                problems.append("%s 应为数组，实际: %s" % (arr, type(v).__name__))
                continue
            for i, item in enumerate(v):
                if not isinstance(item, dict):
                    problems.append("%s[%d] 不是对象" % (arr, i))
                    continue
                for sf in sub:
                    if sf not in item:
                        problems.append("%s[%d] 缺少子字段: %s" % (arr, i, sf))
    if args.root_array and isinstance(result, list):
        need = [x for x in args.root_array.split(",") if x]
        for i, item in enumerate(result):
            if not isinstance(item, dict):
                problems.append("result[%d] 不是对象" % i)
                continue
            for f in need:
                if f not in item:
                    problems.append("result[%d] 缺少字段: %s" % (i, f))
    report = {"ok": not problems, "problems": problems}
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    if problems:
        print("[schema_guard] FAIL（%d 处）:" % len(problems))
        for p_ in problems[:40]:
            print("  - %s" % p_)
        if len(problems) > 40:
            print("  ... 共 %d 处" % len(problems))
        return
    print("[schema_guard] PASS: 结构完整（case_id=%s）" % (
        result.get("case_id") if isinstance(result, dict) else "(array)"))


def main():
    try:
        run()
    except Exception as e:
        print("[schema_guard] 意外错误: %s（退出码 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
