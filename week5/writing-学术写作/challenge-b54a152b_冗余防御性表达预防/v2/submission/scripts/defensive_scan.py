#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""defensive_scan.py — 冗余防御性表达的确定性定位引擎（纯标准库）。

任务：清理讨论成稿中的「多余退让」，保留「必要限定」。

三类多余防御性表达（可删/可改）：
  A. 无据疑虑      —— 材料未报告的干扰因素、对结果的空泛存疑。
  B. 先立再否      —— 先把结论夸大到“所有/普遍/一般”再郑重否认。
  C. 空泛退让      —— 反复用“可能/或许/有待”削弱已有有据发现。

五类必要科学限定（受保护，不得删除）：
  N1 非随机/设计边界  N2 阴性结果  N3 明确报告的限制  N4 数据/比较对象  N5 后续建议

用法：
  python3 defensive_scan.py --materials DIR --case case.json --out DIR
输入为 /input/materials/（文本/JSON 研究记录、完整原稿、编辑要求），非 .docx。

退出码恒 0；结论写 JSON 报告（scan result），异常降级为可用空报告。
"""
import argparse
import json
import os
import re
import sys

# ---------------------------------------------------------------- 规则表
# 三元组统一：(pattern, 类别标签, 建议处置)。修复 grok 版 NECESSARY 二元组被
# 三元组解包 crash 的 bug（necessary 命中即 ValueError）。
REDUNDANT_PATTERNS = [
    (re.compile(r"[所]?有(的)?(情况|场景|条件|人群|条件下|环境下)都|普遍适用|一概适用|放之四海"), "先立再否", "删去绝对化夸大，改为有边界结论"),
    (re.compile(r"(在所有|对一切|对任意|无条件)"), "先立再否", "删去无条件绝对化"),
    (re.compile(r"(材料|原文|研究记录)[^。]{0,15}未(报告|提及|提供)|未(报告|提及|提供)[^。]{0,10}(干扰|因素|数据)"), "无据疑虑", "删去材料未报告的干扰因素"),
    (re.compile(r"(读者(应|可能)?对|对(此|该)?(结论|结果).{0,6}(持|保持)(保留|谨慎|存疑)|尚(存|有)(争议|疑)(问|虑))"), "无据疑虑", "删去空泛存疑"),
    (re.compile(r"(可能(还|仍)?(受|存在)|或许(还)?(受|存在)|说不定|难保)([^。]{0,12})(影响|干扰|偏差)"), "无据疑虑", "删去无据猜测或给具体依据"),
    (re.compile(r"(有待(进一步|深入)?(研究|验证|探讨)|尚需(进一步|更多)?(研究|验证)|留待(后续|今后)|值得(进一步)?(研究|探索))"), "空泛退让", "删去或给具体下一步"),
    (re.compile(r"(可能|或许|或可|大概|也许)[^，。；]{0,10}(是|为|表明|提示)"), "空泛退让", "有据发现去掉弱化词；真不确定保留"),
    (re.compile(r"(在(一定|某种|某些|很大|某种)程度上|从(某种|一定|某种)意义上|就(某种|这个)意义而言)"), "空泛退让", "给量化范围或删除"),
    (re.compile(r"(显得|似乎|貌似|看起来)(可能|或许|好像)?"), "空泛退让", "有据结论删去犹疑词"),
]

NECESSARY_PATTERNS = [
    (re.compile(r"(非随机|观察性|横断面|病例对照|队列|随机化|随机对照|RCT|盲法|设立对照|样本量|单中心|单臂)"), "N1设计边界", "保留"),
    (re.compile(r"(不显著|无显著差异|未(检出|发现)|阴性|无统计学意义|no significant|not (significant|detected))"), "N2阴性结果", "保留"),
    (re.compile(r"(局限|限制|不足|尚未|无法(排除|确定)|未(能|能)(排除|确定|校正))"), "N3报告限制", "保留"),
    (re.compile(r"(\d+(\.\d+)?\s*(%|％|倍|mm|cm|nm|μm|um|mg|g|kg|ml|s|min|h|小时|天|年|℃|月|岁)|\b\d+\s*(例|人|只|个|篇|项)\b)"), "N4数据", "保留"),
    (re.compile(r"(与|和|较)[^，。]{0,10}(相比|比较|对照|对比)"), "N4比较对象", "保留"),
    (re.compile(r"(今后|未来|下一步|后续(应|可|将)|建议进一步|接下来)"), "N5后续建议", "保留"),
    (re.compile(r"(\[[0-9,\-]+\]|转引自|引自|as cited)"), "N5引用", "保留"),
]

# 一句话里同时命中「冗余」与「必要」→ mixed（只改冗余部分，保留限定）
def classify_sentence(sent):
    red = [(rkind, fix) for pat, rkind, fix in REDUNDANT_PATTERNS if pat.search(sent)]
    nec = [(rkind) for pat, rkind, _fix in NECESSARY_PATTERNS if pat.search(sent)]
    if red and nec:
        return "mixed", "同句含冗余退让与必要限定——只改冗余部分，保留限定", red, nec
    if red:
        # 取命中种类，多条则拼接
        kinds = sorted(set(r for r, _ in red))
        fixes = red[0][1]
        if any(r == "先立再否" for r, _ in red):
            fixes = "删去绝对化夸大，保留有边界结论"
        return "redundant", "、".join(kinds), red, []
    if nec:
        return "necessary", "、".join(sorted(set(nec))), [], nec
    return "neutral", "", [], []


def sentence_split(text):
    parts = re.split(r"(?<=[。！？；!?;])\s*", text or "")
    return [p.strip() for p in parts if p.strip()]


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def read_json_text(path):
    """从 JSON 文件尽量抽取所有字符串拼接成文本（多键兜底）。"""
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


def collect_materials(materials_dir):
    """收集 materials 目录下全部文本/JSON 内容，返回每份材料的纯文本列表。"""
    docs = []
    if materials_dir and os.path.isdir(materials_dir):
        for name in sorted(os.listdir(materials_dir)):
            p = os.path.join(materials_dir, name)
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in (".json",):
                txt = read_json_text(p)
            elif ext in (".txt", ".md", ".text", ""):
                txt = read_text(p)
            else:
                continue
            if txt.strip():
                docs.append({"name": name, "text": txt})
    return docs


def scan_docs(docs):
    """对若干份文档文本做逐句定位，返回 findings 与 counts。"""
    out = {"documents": [{"name": d["name"], "chars": len(d["text"])} for d in docs],
           "findings": [],
           "counts": {"redundant": 0, "mixed": 0, "necessary": 0, "neutral": 0}}
    for doc in docs:
        for sent in sentence_split(doc["text"]):
            if len(sent) > 1000:  # 过长段落跳过中间粘连
                continue
            kind, why, red, nec = classify_sentence(sent)
            if kind == "neutral":
                out["counts"]["neutral"] += 1
                continue
            out["counts"][kind] += 1
            rec = {
                "source": doc["name"],
                "sentence": sent[:300],
                "class": kind,
                "reason": why,
                "redundant_kinds": [r for r, _ in red],
                "protected_kinds": nec,
            }
            out["findings"].append(rec)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--materials", default=None, help="/input/materials 目录（定位研究记录原稿）")
    ap.add_argument("--result", default=None, help="result.json（起草后扫 result.draft 兜底）")
    ap.add_argument("--case", default=None, help="/input/case.json（可选）")
    ap.add_argument("--out", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    out = {"status": "ok", "documents": [], "findings": [],
           "counts": {"redundant": 0, "mixed": 0, "necessary": 0, "neutral": 0},
           "policy": "不按否定词数/删除字数计分；必要限定、阴性结果、忠实引用不自动算多余"}

    try:
        if args.result:
            # 起草后兜底：扫 result.draft，检查起草正文是否仍残留多余退让/是否误删必要限定
            draft = ""
            try:
                with open(args.result, encoding="utf-8") as f:
                    d = json.load(f)
                r = d.get("result", {}) if isinstance(d.get("result"), dict) else {}
                draft = r.get("draft") or r.get("text") or ""
            except Exception:
                draft = ""
            docs = [{"name": "result.draft", "text": draft}]
            view = scan_docs(docs)
            out["documents"] = view["documents"]
            out["findings"] = view["findings"]
            out["counts"] = view["counts"]
            if not draft.strip():
                out["status"] = "no_draft"
                out["note"] = "result.draft 为空，回退为模型全量语义处理"
        else:
            if not args.materials:
                out["status"] = "no_input"
                out["note"] = "需提供 --materials 或 --result 之一"
            else:
                docs = collect_materials(args.materials)
                view = scan_docs(docs)
                out["documents"] = view["documents"]
                out["findings"] = view["findings"]
                out["counts"] = view["counts"]
                if not docs:
                    out["status"] = "no_materials"
                    out["note"] = "materials 目录无可读文本/JSON，回退为模型全量语义处理"
    except Exception as e:
        out["status"] = "error"
        out["note"] = "defensive_scan 异常: %s" % e

    report_path = os.path.join(args.out, "defensive_report.json")
    try:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"status": out["status"],
                      "redundant": out["counts"]["redundant"],
                      "mixed": out["counts"]["mixed"],
                      "necessary": out["counts"]["necessary"],
                      "report": report_path}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()