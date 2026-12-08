#!/usr/bin/env python3
"""recheck_followup.py — 复核步骤 + 后续实验建议（exp-result-anomaly v2，交接段核心）。

只做一件事：把已定位的异常点（result.anomalies[]）+ 原因候选（result.causes[]）
机械生成「第二个人可执行」的复核步骤清单，以及基于证据缺口的后续实验改动建议。
回写 result.rechecks 与 result.followups（仅这两键归本脚本）。

复核步骤（每条四要素：动作/对象/字段/判定口径，可勾选）：
- 每个异常点 → 回查原读数与单位
- 维度聚集 → 交叉核对同维度元数据（制备/校准/时间）
- 高偏离/单位缺失 → 数据质量排查（单位/录入/量程）
- 无异常 → 复核阈值边界点

后续建议（每条：改动/目的/证据缺口）：
- 无对照佐证 → 补平行重复与对照
- 维度聚集缺元数据 → 记录制备/校准日志
- 无异常但阈值保守 → 加密采样点

全捕获容错，退出码恒为 0。

用法：
    python3 recheck_followup.py --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys


def _dev_mag(a):
    if not isinstance(a, dict):
        return None
    m = re.findall(r"-?\d+(?:\.\d+)?", str(a.get("deviation") or ""))
    if not m:
        return None
    try:
        return abs(float(m[0]))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    args = ap.parse_args()

    result = {}
    problems = []
    if not os.path.exists(args.result):
        print(json.dumps({"schema": "recheck/followup@1", "error": "result 不存在: %s" % args.result}, ensure_ascii=False, indent=1))
        return 0
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        problems.append("result 读取失败: %s" % e)

    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    anomalies = inner.get("anomalies") or []
    detection = inner.get("detection") or {}
    causes = inner.get("causes") or []
    if not isinstance(anomalies, list):
        anomalies = []
    if not isinstance(causes, list):
        causes = []

    rechecks = []
    seen = set()

    def add(action, obj, field, criteria):
        key = (action, obj, field)
        if key in seen:
            return
        seen.add(key)
        rechecks.append({"action": action, "object": obj, "field": field,
                         "criteria": criteria, "checkable": "四要素齐全，第二人可照做"})

    # A) 每个异常点 → 回查原读数
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        add("回查原始读数与单位",
            a.get("object_ref") or a.get("dimension") or "异常点",
            a.get("evidence_location") or "（缺位置）",
            "核对该点值 %s（单位 %s）与原始数据一致；阈值 %s；偏离 %s"% (
                a.get("observed_value"), a.get("unit") or "未标",
                a.get("threshold_used") or "?", a.get("deviation") or "?"))

    # B) 维度聚集 → 交叉核对元数据
    dims = {}
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        d = a.get("dims")
        if isinstance(d, dict):
            for dk, val in d.items():
                dims.setdefault(dk, set()).add(str(val))
    for dk, vals in dims.items():
        label = {"sample": "样本", "batch": "批次", "channel": "通道", "well": "孔位",
                 "time": "时间点"}.get(dk, dk)
        add("交叉核对同%s元数据" % label,
            "%s=%s" % (label, ",".join(sorted(vals)[:6])),
            "样品制备/仪器校准/时间先后日志",
            "确认同%s内是否伴随制备、校准或时间顺序差异，用于支撑或排除系统性原因" % label)

    # C) 数据质量排查
    if any((_dev_mag(a) or 0) >= 100 for a in anomalies if isinstance(a, dict)) or \
       any(isinstance(a, dict) and a.get("unit") in (None, "") for a in anomalies):
        add("数据质量排查", "全数据集", "单位标注/录入/量程",
            "排除单位误标、录入错误、读数超量程/饱和后再谈机理")

    # D) 无异常 → 复核边界
    total = 0
    if isinstance(detection, dict):
        total = detection.get("anomalies_detected_total") or 0
    if total == 0:
        add("复核阈值边界点", "全序列", "result.thresholds",
            "未检出异常可能因阈值保守，人工复核 z 值接近阈值、相对变化接近 jump_rel 的边界点")

    # 后续实验建议
    followups = []
    has_control = any(isinstance(a, dict) and (a.get("baseline_ref") and a.get("baseline_ref") != "序列首值（材料未给对照基线时的替代）") for a in anomalies)
    if anomalies and not has_control:
        followups.append({
            "change": "对命中的异常对象补平行重复与对照",
            "purpose": "区分真实效应与随机波动，为原因排序提供对照佐证",
            "evidence_gap": "异常点仅有单一观测，无重复/对照偏离关系",
        })
    if dims:
        followups.append({
            "change": "为同维度内每个单元记录制备/校准/时间元数据",
            "purpose": "支撑或排除'系统性原因'候选，把相关升级/降级为因果",
            "evidence_gap": "维度聚集候选缺配套元数据，无法区分共现与因果",
        })
    if total == 0:
        followups.append({
            "change": "加密采样点或复核可疑边界点",
            "purpose": "降低保守阈值漏报风险",
            "evidence_gap": "当前阈值下未检出异常，但保守阈值可能漏掉边缘离群",
        })
    if not followups:
        followups.append({
            "change": "补充对照/重复/批次日志",
            "purpose": "巩固原因候选清单的证据链",
            "evidence_gap": "结果证据量有限，需补实验再定因果",
        })

    try:
        inner = result.get("result")
        if not isinstance(inner, dict):
            inner = {}
            result["result"] = inner
        inner["rechecks"] = rechecks[:20]
        inner["followups"] = followups[:10]
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    print(json.dumps({"schema": "recheck/followup@1", "n_rechecks": len(rechecks),
                      "n_followups": len(followups), "warnings": problems},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[recheck_followup] 未预期异常（已降级）: %s" % e)
        sys.exit(0)