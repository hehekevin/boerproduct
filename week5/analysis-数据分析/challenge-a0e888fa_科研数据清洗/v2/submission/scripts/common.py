#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""common.py — research-data-cleaner 共用极小工具（仅标准库，零第三方依赖）。

只放：JSON 读写、sha256、契约字段抽取、结果文件读写、文本/编码基础函数。
不写 result.json 的业务键（各脚本各管各的键）。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

DEFAULT_CONTRACT_FIELDS = ["case_id", "status", "result", "claims", "uncertainties", "changelog"]


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def write_text(path, text):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def append_jsonl(path, rows):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def contract_fields(case):
    """从 case.json 抽 output_contract 的字段名列表（dict(fields=[]) / dict 键集 / list 都支持）。"""
    if not isinstance(case, dict):
        return list(DEFAULT_CONTRACT_FIELDS)
    oc = case.get("output_contract")
    if oc is None:
        return list(DEFAULT_CONTRACT_FIELDS)
    if isinstance(oc, dict):
        for k in ("fields", "required_fields", "keys", "properties"):
            v = oc.get(k)
            if isinstance(v, list):
                return [str(x) for x in v]
            if isinstance(v, dict) and k == "properties":
                return [str(x) for x in v.keys()]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return list(DEFAULT_CONTRACT_FIELDS)


def case_id_of(case, fallback):
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "case", "id"):
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return fallback


def load_result(path):
    r = read_json(path, None)
    return r if isinstance(r, dict) else {}


def ensure_skeleton(res, cid, fields):
    """保证 result.json 有契约字段与四个基本段；已存在的键不覆盖。"""
    res = res if isinstance(res, dict) else {}
    res["case_id"] = res.get("case_id") or cid
    for f in list(DEFAULT_CONTRACT_FIELDS) + list(fields or []):
        res.setdefault(f, None if f in ("result", "claims", "uncertainties", "changelog") else None)
    if not isinstance(res.get("result"), dict):
        res["result"] = {}
    for k in ("claims", "uncertainties", "changelog"):
        if not isinstance(res.get(k), list):
            res[k] = []
    res["case_id"] = cid
    res["output_contract_fields"] = list(fields or DEFAULT_CONTRACT_FIELDS)
    if not res.get("status"):
        res["status"] = "in_progress"
    return res


def add_changelog(res, stage, msg, extra=None):
    if not isinstance(res.get("changelog"), list):
        res["changelog"] = []
    entry = {"at": now_iso(), "stage": stage, "msg": msg}
    if extra:
        entry.update(extra)
    res["changelog"].append(entry)


def print_json(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")


def run_safe(fn):
    """统一入口：任何异常都吞掉并 exit 0（判据看 JSON / stdout，不看退出码）。"""
    try:
        fn()
    except SystemExit:
        pass
    except Exception as exc:  # noqa: BLE001
        try:
            sys.stdout.write("ERROR %s: %s\n" % (type(exc).__name__, exc))
        except Exception:
            pass
    sys.exit(0)
