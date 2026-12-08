#!/usr/bin/env python3
"""cause_rank.py — 可能原因候选排序（exp-result-anomaly v2，原因段核心脚本）。

只做一件事：把 anomaly_detect.py 已定位的异常点（result.anomalies[]，含结构化
dims 维度键值）转成按证据强度排序的原因候选清单，逐条给支持证据 / 排除证据 /
相关≠因果风险标注，并回写 result.causes（仅这一键归本脚本）。

排序原则（强度降序）：
- 强证据：多个异常点落在同一维度取值（batch/channel/sample/well），或偏离幅度重大
- 中证据：单一异常点偏离明显，但无重复/对照佐证
- 证据不足：无异常点或材料缺失，无法形成候选 → 明确标记不脑补

每条候选打相关≠因果风险：同维度聚集只说明共现，不能直接归因于该维度本身。

全捕获容错，退出码恒为 0。

用法：
    python3 cause_rank.py --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

DIM_KEYS = ("sample", "batch", "channel", "well", "time")
DIM_LABEL = {"sample": "样本", "batch": "批次", "channel": "通道", "well": "孔位",
             "time": "时间点"}


def _dev_mag(a):
    """从 anomaly 抽取偏离相对幅度数值（百分号前数字）。"""
    if not isinstance(a, dict):
        return None
    dev = a.get("deviation")
    m = re.findall(r"-?\d+(?:\.\d+)?", str(dev or ""))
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
        print(json.dumps({"schema": "cause/rank@1", "error": "result 不存在: %s" % args.result}, ensure_ascii=False, indent=1))
        return 0
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        problems.append("result 读取失败: %s" % e)

    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    anomalies = inner.get("anomalies") or []
    detection = inner.get("detection") or {}
    if not isinstance(anomalies, list):
        anomalies = []

    # 1) 维度聚集统计：从结构化 dims（优先）或 object_ref 兜底
    cluster = {}
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        dims = a.get("dims")
        if isinstance(dims, dict) and dims:
            for dk, val in dims.items():
                if dk in DIM_KEYS:
                    key = (dk, str(val))
                    cluster[key] = cluster.get(key, 0) + 1
        else:
            # 兜底：object_ref 里解析 "批次=X"
            ref = str(a.get("object_ref") or "")
            for dk, label in DIM_LABEL.items():
                m = re.search(re.escape(label) + r"\s*=\s*([^,]+)", ref)
                if m:
                    key = (dk, m.group(1).strip())
                    cluster[key] = cluster.get(key, 0) + 1

    cands = []
    # 2) 维度聚集候选
    for (dk, val), cnt in sorted(cluster.items(), key=lambda x: -x[1]):
        label = DIM_LABEL.get(dk, dk)
        if cnt >= 2:
            cands.append({
                "cause": "%s[%s] 内系统性偏移" % (label, val),
                "evidence_strength": "强",
                "support": "%d 个异常点落在同一%s=%s" % (cnt, label, val),
                "exclusion": "需核对该%s内是否伴随制备/校准/时间先后等其它差异，方可区分系统性原因与共现" % label,
                "causation_risk": "相关≠因果：同一%s聚集仅说明共现，不直接归因于该%s" % (label, label),
            })
        else:
            cands.append({
                "cause": "%s[%s] 单点异常" % (label, val),
                "evidence_strength": "中",
                "support": "1 个异常点落在%s=%s" % (label, val),
                "exclusion": "无重复/对照佐证，无法区分真实效应与随机波动",
                "causation_risk": "单点证据不足以定因果，列为待复核候选",
            })

    # 3) 高偏离幅度候选 + 单位缺失候选
    mag_high = any((_dev_mag(a) or 0) >= 100 for a in anomalies if isinstance(a, dict))
    unit_missing = any(isinstance(a, dict) and a.get("unit") in (None, "") for a in anomalies)
    if mag_high:
        cands.append({
            "cause": "高偏离幅度异常（偏离≥100%）",
            "evidence_strength": "强",
            "support": "存在偏离基线≥100%的异常点（详见 anomalies）",
            "exclusion": "需先排除单位误标、录入错误、量程饱和等数据层缺陷",
            "causation_risk": "偏离大更可能是数据缺陷或单位不一致，先排除数据质量再谈机理",
        })
    if unit_missing:
        cands.append({
            "cause": "单位缺失/未标",
            "evidence_strength": "中",
            "support": "部分异常点 unit 为空",
            "exclusion": "核对原始数据单位标注",
            "causation_risk": "单位错标会直接扭曲偏离幅度与阈值判定",
        })

    # 3.5) 有异常但无维度聚集佐证 → 单点/随机波动候选
    total = 0
    if isinstance(detection, dict):
        total = detection.get("anomalies_detected_total") or 0
    if anomalies and not cluster:
        cands.append({
            "cause": "单点异常（无维度聚集佐证）",
            "evidence_strength": "中",
            "support": "检出 %d 个异常点，但均无 sample/batch/channel/well 维度键可聚集（object_ref 仅 index）" % len(anomalies),
            "exclusion": "无重复/对照/维度元数据，无法判断是系统性还是随机；需补维度标注",
            "causation_risk": "无法跨维度复现，暂不能归因到特定样本/批次/通道/孔位",
        })

    # 4) 无异常兜底
    if total == 0 and not cands:
        cands.append({
            "cause": "无显著异常（读数在声明阈值内）",
            "evidence_strength": "证据不足",
            "support": "检测脚本在声明阈值下未检出离群/跳变",
            "exclusion": "阈值是保守默认，可能漏报边缘离群",
            "causation_risk": "无异常≠无问题，材料缺失项另行登记",
        })
    if not cands:
        cands.append({
            "cause": "材料缺失，无法形成原因候选",
            "evidence_strength": "证据不足",
            "support": "",
            "exclusion": "",
            "causation_risk": "不虚构原因，标记待复核",
        })

    rank = {"强": 0, "中": 1, "证据不足": 2}
    cands.sort(key=lambda c: rank.get(c.get("evidence_strength"), 9))

    try:
        inner = result.get("result")
        if not isinstance(inner, dict):
            inner = {}
            result["result"] = inner
        inner["causes"] = cands[:12]
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    print(json.dumps({"schema": "cause/rank@1", "n_candidates": len(cands),
                      "candidates": cands[:12], "warnings": problems}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[cause_rank] 未预期异常（已降级）: %s" % e)
        sys.exit(0)