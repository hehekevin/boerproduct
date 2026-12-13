#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""outline_triage.py — 讨论提纲来源状态识别引擎（纯标准库）。

讨论起草「预防」任务的核心风险：提纲里一句话到底该写成「研究已证事实」、
「待核实问题」还是「未来建议」。写错来源 = 把未核实假设写成研究缺陷，或把
有据发现写成含糊退让，直接命中评分扣分点（R1 防御性表达预防 / R3 事实与证据力度）。

本脚本把提纲逐条确定性贴来源状态标签，供模型起草时对齐；不是替模型下结论。

用法：
  python3 outline_triage.py --materials DIR --out DIR

状态标签（source_status）：
  fact      研究记录中已报告的事实/结果/方法边界（可写为发现/限定）
  to_verify 提纲中的待核实问题/假设（不得写成已证实缺陷，写为"尚待核实"）
  future    未来建议/下一步（单列，不写成已发生事实）
  unknown   无法判定，交由模型按材料裁决

退出码恒 0；结论写 triage_report.json。
"""
import argparse
import json
import os
import re
import sys


# 待核实问题特征（提纲里常见表述，起草时须标注 not-yet-verified）
VERIFY_PATTERNS = [
    re.compile(r"(是否|会不会|是否可能|有没有|能否|是不是|会不会还有|还有别的)"),
    re.compile(r"(待核实|待验证|尚需(确认|核实|验证)|需要(进一步)?确认|疑(问|点))"),
    re.compile(r"(假设|假说|推测|猜想)"),
    re.compile(r"(可能(存在)?|或许是|或许是)"),
]
# 未来建议特征（起草时单列，不写成已发生）
FUTURE_PATTERNS = [
    re.compile(r"(今后|未来|下一步|后续|接下来|建议进一步|值得(进一步)?(研究|探索)|可(开展|尝试|考虑))"),
]
# 事实/结果/方法边界特征
FACT_PATTERNS = [
    re.compile(r"(观察到|发现|结果显示|表明|提示|支持|证实|与.+一致|显著|无显著差异|有效率|发生率|较.+提高|较.+降低)"),
    re.compile(r"(采用|设计|纳入|入组|样本量|对照组|随机|非随机|单中心|多中心|随访)"),
]


def sentence_split(text):
    parts = re.split(r"(?<=[。！？；!?;])\s*", text or "")
    return [p.strip() for p in parts if p.strip()]


def collect_outline(materials_dir):
    """从 materials 抽取提纲文本：优先 outline/提纲/大纲 命名，否则合并所有非原稿文本。"""
    outline_text = ""
    docs = []
    if materials_dir and os.path.isdir(materials_dir):
        for name in sorted(os.listdir(materials_dir)):
            p = os.path.join(materials_dir, name)
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in (".md", ".txt", ".json", ""):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    txt = f.read()
            except Exception:
                continue
            docs.append((name, txt))
    # 提纲文件优先
    for name, txt in docs:
        low = name.lower()
        if ("outline" in low or "提纲" in name or "大纲" in name or "outline" in low):
            outline_text += txt + "\n"
    if not outline_text.strip():
        # 兜底：合并全部（排除明显是原稿 draft/manuscript 的）
        for name, txt in docs:
            low = name.lower()
            if "draft" in low or "manuscript" in low or "原稿" in name:
                continue
            outline_text += txt + "\n"
    return outline_text


def triage_line(line):
    """对单行提纲判定来源状态。（每条提纲通常以 - / • / 数字 开头的列表项）"""
    line = line.lstrip("-*•·‣ \t")
    line = re.sub(r"^\d+[.、)]\s*", "", line)
    if not line.strip():
        return None
    v = sum(1 for p in VERIFY_PATTERNS if p.search(line))
    f = sum(1 for p in FUTURE_PATTERNS if p.search(line))
    fact = sum(1 for p in FACT_PATTERNS if p.search(line))
    if v and not f:
        return "to_verify"
    if f and not v:
        return "future"
    if fact and not v and not f:
        return "fact"
    return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--materials", required=True)
    ap.add_argument("--out", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    report = {"status": "ok", "items": [], "counts": {"fact": 0, "to_verify": 0, "future": 0, "unknown": 0}}
    try:
        outline = collect_outline(args.materials)
        if not outline.strip():
            report["status"] = "no_outline"
            report["note"] = "未识别到提纲文本，回退为模型全量语义处理"
        else:
            for line in outline.split("\n"):
                if re.match(r"^\s*[#>*\-=、\d]", line) is None and "。" not in line:
                    # 非列表/无句号的短行可能是标题，跳过
                    if len(line.strip()) < 4:
                        continue
                key = triage_line(line)
                if key is None:
                    continue
                report["items"].append({"line": line.strip()[:300], "source_status": key})
                report["counts"][key] += 1
    except Exception as e:
        report["status"] = "error"
        report["note"] = "outline_triage 异常: %s" % e

    path = os.path.join(args.out, "triage_report.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"status": report["status"],
                      "items": len(report["items"]),
                      "counts": report["counts"],
                      "report": path}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()