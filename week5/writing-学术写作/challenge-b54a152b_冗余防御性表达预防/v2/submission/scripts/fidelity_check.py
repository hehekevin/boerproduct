#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fidelity_check.py — 起草事实核对器（纯标准库，讨论起草预防版）。

起草场景没有 original/revised 的 changes 表可对照，本核对器改为「草稿 vs 材料」两层核对，
支撑评分维度 R3「事实与证据力度」(20 分)：

  1. 虚构防护：result.draft（正文）里出现的数值/百分比/计量单位，若在 materials（研究记录）
     与 case.json 中找不到对应，列为「疑虚构」（评审据以判 R 封顶 40 的重罪）。
  2. 关键发现保留：materials 里「主要结果」段落的关键数值，若在 draft 中消失，列为
     「关键事实疑似丢写」（发现被写含糊 / 退让吞掉有据结果）。

只做机器可核的数值/单位/比较线索核对，不做语义裁决；结论写 JSON，退出码恒 0。

用法：
  python3 fidelity_check.py --result /app/output/result.json --materials /input/materials \
      --case /input/case.json --out /app/work/fidelity_report.json
"""
import argparse
import json
import os
import re
import sys


NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|倍|个|例|人|只|篇|项|mm|cm|nm|μm|um|mg|g|kg|ml|s|min|h|小时|天|年|℃|月|岁)?")
NUM_ONLY_RE = re.compile(r"\d+(?:\.\d+)?")


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def read_json_all_text(path):
    """从 JSON 文件尽力抽所有字符串拼接。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return ""
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(d)
    return "\n".join(out)


def collect_materials_text(materials_dir):
    """合并 materials 目录下全部文本/JSON 为一个字符串。"""
    parts = []
    if materials_dir and os.path.isdir(materials_dir):
        for name in sorted(os.listdir(materials_dir)):
            p = os.path.join(materials_dir, name)
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext == ".json":
                parts.append((name, read_json_all_text(p)))
            elif ext in (".txt", ".md", ".text", ""):
                parts.append((name, read_text(p)))
    return parts


def norm_numbers(text):
    """抽取归一化后的数值集合（去单位，保留数字本身及带小数）。"""
    found = set()
    for m in NUM_RE.findall(text or ""):
        num = NUM_ONLY_RE.search(m)
        if num:
            try:
                found.add(float(num.group()))
            except ValueError:
                pass
    return found


def has_key_content(draft, phrase):
    return phrase in (draft or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--materials", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default="/app/work/fidelity_report.json")
    a = ap.parse_args()

    report = {"verdict": "pass", "checks": [], "unverified_numbers": [], "dropped": []}
    try:
        # 读正文
        try:
            with open(a.result, encoding="utf-8") as f:
                res = json.load(f)
        except Exception:
            res = {}
        result = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
        draft = result.get("draft") or result.get("text") or ""

        if not draft.strip():
            report["verdict"] = "review"
            report["checks"].append({"k": "draft", "verdict": "review", "reason": "草稿为空，无法核对"})
        else:
            # 材料文本池（materials + case.json 兜底）
            pool_texts = []
            mat_parts = collect_materials_text(a.materials)
            for name, txt in mat_parts:
                pool_texts.append(txt)
            if a.case:
                pool_texts.append(read_json_all_text(a.case))
            pool = "\n".join(pool_texts)

            # 1. 虚构防护：draft 数值若不在材料池 → unverified
            draft_nums = norm_numbers(draft)
            pool_nums = norm_numbers(pool) if pool.strip() else set()
            unverified = sorted(n for n in draft_nums if n not in pool_nums)
            for n in unverified:
                report["unverified_numbers"].append(n)
            if unverified:
                report["verdict"] = "review"
                report["checks"].append({
                    "k": "unverified_numbers", "verdict": "review",
                    "reason": "正文出现 %d 个材料未提供的数值: %s（请核对是否虚构证据）" % (
                        len(unverified), ", ".join(str(n) for n in unverified[:10]))})

            # 2. 关键发现保留：材料「主要结果」段落的关键值应出现在 draft
            #    若材料池存在「主要结果/结果」标记，抽该段落数值做锚点
            key_anchors = []
            m = re.search(r"(主要结果|主要终点|结果)[^\n]*\n((?:[^\n]+\n){0,8})", pool)
            block = m.group(2) if m else pool
            for n in norm_numbers(block):
                key_anchors.append(n)
            dropped = []
            for n in sorted(set(key_anchors)):
                if n not in draft_nums:
                    dropped.append(n)
            if dropped and pool.strip():
                report["dropped"] = dropped
                report["checks"].append({
                    "k": "dropped_key_numbers", "verdict": "review",
                    "reason": "材料结果中的 %d 个关键数值未出现在正文（可能发现被写含糊）: %s" % (
                        len(dropped), ", ".join(str(n) for n in dropped[:10]))})

            if report["verdict"] != "review":
                report["checks"].append({"k": "fidelity", "verdict": "pass",
                                         "reason": "正文数值均有材料来源，关键结果数值保留"})
    except Exception as e:
        report["verdict"] = "fail"
        report["checks"].append({"k": "error", "verdict": "fail", "reason": "fidelity_check 异常: %s" % e})

    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"verdict": report["verdict"],
                      "unverified": len(report["unverified_numbers"]),
                      "dropped": len(report["dropped"])}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()