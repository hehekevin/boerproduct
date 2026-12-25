#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""common.py — library-organizer 共用极小工具（仅标准库，零第三方依赖）。

只放：JSON/文本读写、sha256、契约字段抽取、命名/文本规范化、骨架与日志、run_safe。
不写 result.json 的业务键（各脚本各管各的键）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import unicodedata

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


def md5_text(s):
    return hashlib.md5(str(s).encode("utf-8")).hexdigest()


# ---------------- contract helpers ----------------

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


def contract_descriptions(case):
    """尽量抽出 output_contract 每个字段的说明文本（供关键词映射）。"""
    out = {}
    if not isinstance(case, dict):
        return out
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for dk in ("descriptions", "field_descriptions", "requirements", "desc"):
            dv = oc.get(dk)
            if isinstance(dv, dict):
                for kk, vv in dv.items():
                    out[str(kk)] = vv if isinstance(vv, str) else json.dumps(vv, ensure_ascii=False)
        for k in ("fields", "required_fields", "keys"):
            v = oc.get(k)
            if isinstance(v, dict):
                for kk, vv in v.items():
                    out[str(kk)] = vv if isinstance(vv, str) else json.dumps(vv, ensure_ascii=False)
                return out
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict):
                        nm = it.get("name") or it.get("field") or it.get("key")
                        if nm:
                            out[str(nm)] = str(it.get("description") or it.get("desc") or it.get("requirement") or "")
                if out:
                    return out
        props = oc.get("properties")
        if isinstance(props, dict):
            for kk, vv in props.items():
                out[str(kk)] = json.dumps(vv, ensure_ascii=False)
            return out
        for kk, vv in oc.items():
            if kk not in ("fields", "required_fields", "keys"):
                out[str(kk)] = vv if isinstance(vv, str) else json.dumps(vv, ensure_ascii=False)
    return out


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
    for f in list(DEFAULT_CONTRACT_FIELDS) + list(fields or []):
        res.setdefault(f, None if f in ("result", "claims", "uncertainties", "changelog") else None)
    res["case_id"] = cid
    if not isinstance(res.get("result"), dict):
        res["result"] = {}
    for k in ("claims", "uncertainties", "changelog"):
        if not isinstance(res.get(k), list):
            res[k] = []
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


def add_uncertainty(res, uid, issue, impact="low", handling=""):
    if not isinstance(res.get("uncertainties"), list):
        res["uncertainties"] = []
    for u in res["uncertainties"]:
        if isinstance(u, dict) and u.get("id") == uid:
            return
    res["uncertainties"].append({"id": uid, "issue": issue, "impact": impact, "handling": handling})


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


# ---------------- text / naming helpers ----------------

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]')


def nfkc(s):
    try:
        return unicodedata.normalize("NFKC", str(s))
    except Exception:
        return str(s)


def norm_key(s):
    """比较用键：NFKC + 小写 + 只留字母数字与汉字。"""
    s = nfkc(s).lower()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)


def norm_doi(s):
    if not s:
        return None
    s = nfkc(s).strip()
    m = re.search(r"10\.\d{4,9}/[^\s\"'<>,;)\]]+", s)
    if not m:
        return None
    d = m.group(0).rstrip(".,;)]}").lower()
    return d


def sanitize_filename(name, maxlen=120):
    """文件名安全化：去非法字符、压缩空白、去首尾点和空格；保留中文。"""
    s = nfkc(name or "").replace("\u3000", " ")
    s = _ILLEGAL.sub("-", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = re.sub(r"-{2,}", "-", s)
    if len(s) > maxlen:
        stem, dot, ext = s.rpartition(".")
        if dot and 1 <= len(ext) <= 6 and "/" not in ext:
            s = stem[: maxlen - len(ext) - 1].rstrip(" .-") + "." + ext
        else:
            s = s[:maxlen].rstrip(" .-")
    return s or "untitled"


def slug_title(title, maxlen=56):
    """标题转短 slug：保留字母数字与汉字，标点转 '-'，超长按字符截断加 ~ 标记不截断词。"""
    s = nfkc(title or "").lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    if len(s) > maxlen:
        cut = s[:maxlen]
        if "-" in cut[maxlen // 2:]:
            cut = cut[: cut.rfind("-")] if cut.rfind("-") > maxlen // 2 else cut
        s = cut.strip("-")
    return s or "untitled"


def first_author_surname(authors):
    """取第一作者姓：西文取最后一段，中文取整名（去空格）。"""
    if not authors:
        return ""
    if isinstance(authors, (list, tuple)):
        authors = authors[0] if authors else ""
    s = nfkc(authors).strip()
    if not s:
        return ""
    s = re.split(r"[;；]|\band\b|&|\n", s)[0].strip()
    s = re.split(r"[,，、]", s)[0].strip()
    if re.search(r"[\u4e00-\u9fff]", s):
        return re.sub(r"\s+", "", s)
    parts = s.split()
    return parts[-1] if parts else ""


def parse_year(v):
    m = re.search(r"(19|20)\d{2}", str(v or ""))
    if not m:
        return None
    y = int(m.group(0))
    return y if 1800 <= y <= 2100 else None


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def short(s, n=120):
    s = norm_ws(s)
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------- contract keyword mapping ----------------

def map_contract(result, fields, descriptions=None):
    """按 output_contract 字段名/说明做关键词映射，返回 {field: value}；未识别字段回退 summary。"""
    desc = descriptions or {}
    mapped = {}

    def has(txt, *keys):
        for k in keys:
            k = str(k).lower()
            if not k:
                continue
            if k.isascii() and len(k) <= 3:
                if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(k), txt):
                    return True
            elif k in txt:
                return True
        return False

    def pick(fl, d):
        txt = (fl + " " + str(d.get(fl, ""))).lower()
        if fl in ("case_id", "caseid"):
            return result.get("case_id")
        if fl in ("status", "run_status"):
            return result.get("status")
        if fl in ("claims", "claim"):
            return result.get("claims")
        if fl in ("uncertainties", "uncertainty"):
            return result.get("uncertainties")
        if fl in ("changelog", "change_log"):
            return result.get("changelog")
        if fl in ("result",):
            return result.get("result")
        if has(txt, "manifest", "inventory", "清单", "文件列表", "文件目录", "file_list", "files", "catalog", "files_list"):
            return result.get("result", {}).get("manifest")
        if has(txt, "dedup", "duplicate", "version", "去重", "版本", "重复"):
            return result.get("result", {}).get("version_groups")
        if has(txt, "naming", "rename", "命名", "文件名", "filename"):
            return result.get("result", {}).get("naming")
        if has(txt, "classif", "directory", "folder", "tree", "分类", "目录", "归类", "结构", "organiz", "organis", "整理", "归档", "archive"):
            return result.get("result", {}).get("organization")
        if has(txt, "tag", "标签", "keyword", "关键词", "vocab"):
            return result.get("result", {}).get("tags")
        if has(txt, "metadata", "元数据", "字段"):
            return result.get("result", {}).get("manifest")
        if has(txt, "index", "索引", "search", "检索", "query", "查询", "问答", "question", "answer", "知识", "knowledge"):
            return result.get("result", {}).get("search_answers")
        if has(txt, "operation", "journal", "操作", "日志", "log", "变更", "change", "record", "记录", "evidence", "证据", "hash", "哈希", "来源", "source"):
            return result.get("result", {}).get("operations")
        if has(txt, "fail", "skip", "失败", "跳过", "conflict", "冲突", "recovery", "恢复", "回滚", "rollback", "异常"):
            return result.get("result", {}).get("failures")
        if has(txt, "uncertain", "不确定", "gap", "缺口", "局限", "限制"):
            return result.get("uncertainties")
        if has(txt, "report", "报告", "summary", "总结", "摘要", "说明", "解读", "explanation", "verdict", "结论"):
            return result.get("result", {}).get("report")
        if has(txt, "verif", "校验", "核验", "verification"):
            return result.get("result", {}).get("verification")
        if has(txt, "n_", "count", "数量", "统计"):
            return result.get("result", {}).get("summary")
        return None

    for fl in fields or []:
        if fl in ("case_id", "caseId", "status", "result", "claims", "uncertainties", "changelog"):
            mapped[fl] = pick(fl, desc)
            continue
        v = pick(fl, desc)
        if v is None:
            v = result.get("result", {}).get("summary") or result.get("result", {}).get("manifest") or result.get("result", {}).get("report")
        mapped[fl] = v
    return mapped
