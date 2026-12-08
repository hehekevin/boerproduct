#!/usr/bin/env python3
"""anomaly_detect.py — 异常点机械检测（exp-result-anomaly v2，核心脚本）。

只做一件事：从 data_extract.py 产出的标准 data.json（series[].records[]）机械检出
异常点，定位到 样本/批次/通道/孔位/时间点 维度，给出异常程度、判定阈值、与对照
基线的偏离幅度。写入 result.anomalies 与 result.detection（仅这两键归本脚本）。

检测口径（阈值取 result.thresholds，缺省用内置默认，事前声明后禁改）：
- outlier ：|z| > outlier_z（z 用样本 sd，n<2 或 sd=0 时跳过；对照基线用中位数）
- jump    ：|(v[i]-v[i-1])/v[i-1]| > jump_rel（i 为跳变落点）
- plateau ：连续段相邻相对变化 <= plateau_tol_rel 且段长 >= plateau_min_points（仅背景统计）

维度定位：records 里带 sample/batch/channel/well/time 键用其键值定位；否则退回
series.dimension + 数组索引。

全捕获容错，退出码恒为 0。

用法：
    python3 anomaly_detect.py --data /app/work/data.json --result /app/output/result.json \
        [--max-per-case 8]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

DEFAULT_THRESHOLDS = {"outlier_z": 3.0, "jump_rel": 0.5,
                      "plateau_min_points": 3, "plateau_tol_rel": 0.05}
DIM_FIELD_KEYS = ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
                  "well", "well_id", "time", "time_point", "point", "index", "replicate")
DIM_LABEL = {"sample": "样本", "sample_id": "样本", "batch": "批次", "batch_id": "批次",
             "channel": "通道", "channel_id": "通道", "well": "孔位", "well_id": "孔位",
             "time": "时间点", "time_point": "时间点", "point": "时间点",
             "index": "时间点", "replicate": "重复"}


def _fnum(x):
    try:
        if isinstance(x, bool):
            return None
        return float(x)
    except Exception:
        return None


def get_thresholds(result):
    try:
        th = (result.get("result") or {}).get("thresholds") or {}
        out = dict(DEFAULT_THRESHOLDS)
        for k in DEFAULT_THRESHOLDS:
            fv = _fnum(th.get(k))
            if fv is not None and fv > 0:
                out[k] = fv
        return out
    except Exception:
        return dict(DEFAULT_THRESHOLDS)


def load_series(data):
    """从 data.json 提取 series 列表，每条含 records=[{value, sample/batch/...}]。"""
    series = []
    if not isinstance(data, dict):
        return series
    arr = data.get("series")
    if not isinstance(arr, list):
        return series
    for e in arr:
        if not isinstance(e, dict):
            continue
        records = []
        recs = e.get("records")
        if isinstance(recs, list):
            for r in recs:
                if isinstance(r, dict):
                    f = _fnum(r.get("value"))
                    if f is None:
                        continue
                    rec = {"v": f, "meta": {}}
                    for dk in DIM_FIELD_KEYS:
                        if r.get(dk) is not None:
                            rec["meta"][dk] = str(r.get(dk))
                    records.append(rec)
                else:
                    f = _fnum(r)
                    if f is not None:
                        records.append({"v": f, "meta": {}})
        series.append({
            "series_id": e.get("series_id") or e.get("dataset_id") or e.get("id") or "series",
            "unit": e.get("unit"),
            "dimension": str(e.get("dimension") or "时间点"),
            "source_ref": e.get("source_ref") or "",
            "records": records,
        })
    return series


def _ref_label(meta, idx):
    parts = []
    for dk in DIM_FIELD_KEYS:
        if dk in meta:
            parts.append("%s=%s" % (DIM_LABEL.get(dk, dk), meta[dk]))
    parts.append("index=%d" % idx)
    return ", ".join(parts)


def _dimension(meta, fallback):
    for dk in ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
               "well", "well_id"):
        if dk in meta:
            return DIM_LABEL.get(dk, dk)
    return fallback


def pct(x, base):
    if base in (None, 0):
        return None
    return (x - base) / abs(base) * 100.0


def detect(points, th, dim, unit, dataset_id, source_ref):
    vals = [p["v"] for p in points]
    n = len(vals)
    anomalies = []
    if n < 2:
        return anomalies, {"n": n, "skipped_noise": 0}
    mean = sum(vals) / n
    sd = None
    if n >= 2:
        var = sum((x - mean) ** 2 for x in vals) / (n - 1)
        sd = var ** 0.5

    # 维度键值，供 cause_rank 聚合使用（取规范前缀键名）
    def meta_extra(meta):
        out = {}
        for dk, short in (("sample", "sample"), ("sample_id", "sample"),
                          ("batch", "batch"), ("batch_id", "batch"),
                          ("channel", "channel"), ("channel_id", "channel"),
                          ("well", "well"), ("well_id", "well"),
                          ("time", "time"), ("time_point", "time")):
            if dk in meta:
                out.setdefault(short, meta[dk])
        return out

    def add(atype, i, severity, observed, baseline, threshold_used, deviation):
        anomalies.append({
            "anomaly_id": None,
            "dataset_id": dataset_id,
            "dimension": _dimension(points[i]["meta"], dim),
            "object_ref": _ref_label(points[i]["meta"], i),
            "dims": meta_extra(points[i]["meta"]),
            "anomaly_type": atype,
            "observed_value": round(observed, 6),
            "unit": unit,
            "threshold_used": threshold_used,
            "severity": severity,
            "baseline": baseline,
            "baseline_ref": baseline.get("reference") if isinstance(baseline, dict) else None,
            "deviation": deviation,
            "evidence_location": "%s[record %d]" % (source_ref or dataset_id, i),
            "possible_cause": None,
        })

    # outlier
    if sd and sd > 0:
        sval = sorted(vals)
        mid = sval[n // 2] if n % 2 else (sval[n // 2 - 1] + sval[n // 2]) / 2.0
        for i, x in enumerate(vals):
            z = (x - mean) / sd
            if abs(z) > th["outlier_z"]:
                dev = pct(x, mid)
                add("outlier", i, "z=%.2f" % z, x,
                    {"value": round(mid, 6), "reference": "全序列中位数"},
                    "outlier_z=%.2f" % th["outlier_z"],
                    ("%+.1f%%" % dev) if dev is not None else "无法计算（基线为0）")
    # jump
    for i in range(1, n):
        prev = vals[i - 1]
        if prev != 0:
            rel = abs((vals[i] - prev) / abs(prev))
            if rel > th["jump_rel"]:
                dev = pct(vals[i], prev)
                add("jump", i, "相对前一读数 %.1f%%" % (rel * 100), vals[i],
                    {"value": round(prev, 6), "reference": "相邻前一个读数"},
                    "jump_rel=%.2f" % th["jump_rel"],
                    ("%+.1f%%" % dev) if dev is not None else "无法计算（基线为0）")
    # plateau 背景统计
    plateaus = []
    run_start = 0
    for i in range(1, n + 1):
        in_run = False
        if i < n and vals[i - 1] != 0:
            in_run = abs((vals[i] - vals[i - 1]) / abs(vals[i - 1])) <= th["plateau_tol_rel"]
        if not in_run:
            seg_len = i - run_start
            if seg_len >= th["plateau_min_points"]:
                plateaus.append({"start": run_start, "end": i - 1, "length": seg_len,
                                 "mean": round(sum(vals[run_start:i]) / seg_len, 6)})
            run_start = i
    stats = {"n": n, "mean": round(mean, 6),
             "sd": None if sd is None else round(sd, 6),
             "plateaus": plateaus}
    return anomalies, stats


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--data", required=True)
        ap.add_argument("--result", required=True)
        ap.add_argument("--max-per-case", type=int, default=8)
        args = ap.parse_args()
    except Exception as e:
        print("[anomaly_detect] 参数解析失败（已降级）: %s" % e)
        return 0

    marker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "SKILL.md")
    marker_hit = os.path.exists(marker)

    result, data, problems = {}, {}, []
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        print("[anomaly_detect] FAIL: result.json 读取失败：%s（不中断交付）" % e)
        result = {}
    try:
        with open(args.data, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        problems.append("data.json 读取失败: %s" % e)

    th = get_thresholds(result)
    datasets = load_series(data)

    all_anoms, detection, scanned = [], [], 0
    for s in datasets:
        points = s["records"]
        scanned += 1
        if not points:
            detection.append({"dataset_id": s["series_id"], "status": "unavailable", "note": "无记录"})
            problems.append("%s: 无记录" % s["series_id"])
            continue
        try:
            anoms, stats = detect(points, th, s["dimension"], s["unit"], s["series_id"], s["source_ref"])
        except Exception as e:
            detection.append({"dataset_id": s["series_id"], "status": "error", "note": str(e)})
            problems.append("%s: 检测异常 %s" % (s["series_id"], e))
            continue
        for a in anoms:
            a["anomaly_id"] = "AN-%02d" % (len(all_anoms) + 1)
            all_anoms.append(a)
        detection.append({"dataset_id": s["series_id"], "status": "ok", "stats": stats,
                          "detected": len(anoms)})

    type_rank = {"outlier": 0, "jump": 1, "plateau": 2}
    all_anoms.sort(key=lambda a: (type_rank.get(a["anomaly_type"], 9),
                                  _fnum(re.sub(r"[^0-9.\-]", "", a.get("severity") or "")) or 0))
    full = list(all_anoms)
    capped = full[:max(0, args.max_per_case)]

    out_detection = {
        "computed_by": "scripts/anomaly_detect.py",
        "thresholds_used": th,
        "datasets_scanned": scanned,
        "anomalies_detected_total": len(full),
        "anomalies_reported": len(capped),
        "per_dataset": detection,
    }
    try:
        inner = result.get("result")
        if not isinstance(inner, dict):
            inner = {}
            result["result"] = inner
        inner["anomalies"] = capped
        inner["detection"] = out_detection
        if not inner.get("thresholds"):
            inner["thresholds"] = dict(th)
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    print("[anomaly_detect] case_id=%s | 扫描 %d 组 | 检出 %d | 上报 %d | marker_hit=%s"
          % (result.get("case_id"), scanned, len(full), len(capped), marker_hit))
    for pr in problems:
        print("  WARN: %s" % pr)
    print("[anomaly_detect] 已回写 result.anomalies / result.detection")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[anomaly_detect] 未预期异常（已降级）: %s" % e)
        sys.exit(0)