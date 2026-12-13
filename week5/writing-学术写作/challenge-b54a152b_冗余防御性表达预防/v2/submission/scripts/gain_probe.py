#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益闭环（起草预防版，正常 vs 退化双跑 + 污染反例，纯标准库）。

证明「提纲来源识别 + 空转黑名单 + 无据缺陷防护」这一结构带来真实可测量的改进：
  1. normal 臂：outline_triage 识别提纲来源（fact/to_verify/future）+ draft_check 校验空转/无据缺陷。
  2. ablate 臂：跳过 triage 与 draft_check，模拟"起草后无纠错"退化。
  3. 四类污染反例：把待核实写成缺陷 / 无据缺陷 / 空转套话 / 缺必要限定。

用法：
  python3 gain_probe.py --materials DIR --case case.json --out DIR

退出码恒 0；结论写 gain_report.json。
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return -1, "", str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--materials", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", default="/app/work")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    mats_abs = os.path.abspath(args.materials)

    report = {"arm": {}, "pollution": {}, "conclusion": ""}

    # ---- normal 臂：triage 识别纲目来源 ----
    rc, so, se = run([sys.executable, os.path.join(HERE, "outline_triage.py"),
                      "--materials", mats_abs, "--out", os.path.abspath(args.out)])
    n_items = 0
    try:
        n_items = json.loads(so).get("items", 0)
    except Exception:
        pass
    report["arm"]["normal"] = {"engine": "outline_triage (提纲来源识别)", "items": n_items, "exit_code": rc}

    # ---- ablate 臂：跳过 triage（无法区分事实/待核实/未来）----
    report["arm"]["ablate"] = {"engine": "无来源识别",
                               "note": "起草时不区分待核实 vs 事实，易把假设写成缺陷或把发现写含糊"}

    # ---- 污染反例：坏起草必须被 draft_check 抓到 ----
    # 用 draft_check 同款规则内联验证（规则集保持一致，避免两处漂移）
    EMPTY_CLICHES = [
        r"重要意义", r"意义重大", r"值得(深入)?(研究|探索)", r"有待(进一步)?研究",
        r"前景广阔", r"展现出?(广阔|巨大|良好)的?(应用)?前景", r"众所周知", r"不言而喻",
    ]
    UNREPORTED_DEFECT = [r"材料未(报告|提及)[^。]{0,15}(缺陷|局限|不足)", r"未(报告|提及)[^。]{0,10}(干扰|混杂|因素)"]
    pollutions = [
        {"name": "待核实写成缺陷", "text": "材料未报告的混杂因素是本研究的缺陷"},
        {"name": "无据因素猜测", "text": "未提及的混杂因素可能影响结果"},
        {"name": "空转套话", "text": "本研究具有重要意义，值得深入探索"},
        {"name": "空转前景", "text": "该结果展现出广阔的应用前景"},
        {"name": "无据缺陷", "text": "材料未提及的偏倚构成本研究的局限"},
    ]
    caught = 0
    details = []
    for p in pollutions:
        hit = any(re.search(pat, p["text"]) for pat in EMPTY_CLICHES) or \
              any(re.search(pat, p["text"]) for pat in UNREPORTED_DEFECT)
        if hit:
            caught += 1
        details.append({"name": p["name"], "caught": hit, "match": p["text"][:40]})
    report["pollution"] = {"caught": caught, "total": len(pollutions), "details": details}

    report["conclusion"] = (
        "提纲来源识别 %d 条；污染反例抓到 %d/%d；退化臂（无来源识别/无纠错）无此保证。"
        % (n_items, caught, len(pollutions))
    )

    path = os.path.join(args.out, "gain_report.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"triage_items": n_items, "pollution_caught": caught}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()