#!/usr/bin/env python3
"""trend_stats.py — 结果趋势机械判读（exp-result-anomaly v2，趋势段核心脚本）。

只做一件事：从 data_extract.py 产出的标准 data.json（series[].records[]）对每组
数值序列机械判读「走势 / 拐点 / 平台期 / 偏离幅度」，并回指字段与索引。写入
result.trend 与 result.trend_thresholds（仅这两键归本脚本）。

判读口径（阈值取内置默认，可在 result.thresholds 覆盖，事前声明后禁改）：
- trend      ：末值相对首值相对变化 Δ%；分 上升/下降/平稳（|Δ%| <= trend_flat_rel*100）
- inflection ：相邻差分符号翻转落点（拐点候选）
- plateau    ：连续段相邻相对变化 <= plateau_tol_rel 且段长 >= plateau_min_points
- deviation  ：点相对基线的相对偏离（基线优先 series.unit 之外显式 baseline，否则首值）

全捕获容错，退出码恒为 0。

用法：
    python3 trend_stats.py --data /app/work/data.json --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

DEFAULT_THRESHOLDS = {
    "trend_flat_rel": 0.02,       # |末值相对首值变化| <= 2% 判平稳
    "plateau_min_points": 3,      # 连续 >=3 点记平台段
    "plateau_tol_rel": 0.05,      # 段内相邻相对变化 <=5%
}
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
            v = _fnum(th.get(k))
            if v is not None and v > 0:
                out[k] = v
        return out
    except Exception:
        return dict(DEFAULT_THRESHOLDS)


def load_series(data):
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
                    meta = {}
                    for dk in DIM_FIELD_KEYS:
                        if r.get(dk) is not None:
                            meta[dk] = str(r.get(dk))
                    records.append({"v": f, "meta": meta})
                else:
                    f = _fnum(r)
                    if f is not None:
                        records.append({"v": f, "meta": {}})
        series.append({
            "series_id": e.get("series_id") or e.get("dataset_id") or "series",
            "unit": e.get("unit"),
            "dimension": str(e.get("dimension") or "时间点"),
            "source_ref": e.get("source_ref") or "",
            "baseline": e.get("baseline") or e.get("control_mean"),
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


def pct(x, base):
    if base in (None, 0):
        return None
    return (x - base) / abs(base) * 100.0


def analyze(points, th, dim, unit, baseline):
    vals = [p["v"] for p in points]
    n = len(vals)
    res = {"n": n, "unit": unit, "dimension": dim, "trend": None,
           "inflections": [], "plateaus": [], "deviation_sample": []}
    if n == 0:
        res["note"] = "无数值点"
        return res
    if n == 1:
        res["trend"] = {"direction": "单点", "delta_pct": None,
                        "basis": "仅 1 点，无法判走势；标注为材料快照而非趋势"}
        return res
    first, last = vals[0], vals[-1]
    delta_pct = pct(last, first)
    if delta_pct is None:
        direction = "无法计算（首值为0）"
    elif abs(delta_pct) <= th["trend_flat_rel"] * 100:
        direction = "平稳"
    elif delta_pct > 0:
        direction = "上升"
    else:
        direction = "下降"
    res["trend"] = {
        "direction": direction,
        "delta_pct": (round(delta_pct, 2) if delta_pct is not None else None),
        "first_value": first, "last_value": last,
        "basis": "末值相对首值相对变化（拟合成端点线性近似，未做多项式/平滑拟合）",
    }
    diffs = [vals[i] - vals[i - 1] for i in range(1, n)]
    # 拐点显著性阈值：转向幅度（二阶差）须超过序列标准差 * 0.5，滤掉 0.1~0.4 级噪声
    mean_v = sum(vals) / n
    sd_v = (sum((x - mean_v) ** 2 for x in vals) / max(1, n - 1)) ** 0.5
    min_turn = 0.5 * (sd_v if sd_v and sd_v > 0 else 1e-9)
    for i in range(1, len(diffs)):
        if diffs[i - 1] != 0 and diffs[i] != 0 and (diffs[i - 1] * diffs[i] < 0):
            turn = abs(diffs[i - 1] - diffs[i])
            if turn < min_turn:
                continue  # 噪声转向，不报拐点
            res["inflections"].append({
                "index": i, "ref": _ref_label(points[i]["meta"], i),
                "observed_value": vals[i],
                "from_delta": round(diffs[i - 1], 6), "to_delta": round(diffs[i], 6),
                "turn_magnitude": round(turn, 6),
                "min_turn_threshold": round(min_turn, 6),
                "note": "相邻差分符号翻转且转向幅度≥0.5*序列SD 才报，避免把正常波动当拐点",
            })
    run_start = 0
    for i in range(1, n + 1):
        in_run = False
        if i < n and vals[i - 1] != 0:
            in_run = abs((vals[i] - vals[i - 1]) / abs(vals[i - 1])) <= th["plateau_tol_rel"]
        if not in_run:
            seg_len = i - run_start
            if seg_len >= th["plateau_min_points"]:
                res["plateaus"].append({
                    "start_index": run_start, "end_index": i - 1, "length": seg_len,
                    "mean": round(sum(vals[run_start:i]) / seg_len, 6),
                    "ref": "%s → %s" % (_ref_label(points[run_start]["meta"], run_start),
                                        _ref_label(points[i - 1]["meta"], i - 1)),
                })
            run_start = i
    ref_base = baseline if _fnum(baseline) is not None else vals[0]
    idxs = list(range(n)) if n <= 12 else sorted(set([0, n - 1] + [i for i, x in enumerate(vals) if x in (min(vals), max(vals))]))
    for i in idxs:
        dev = pct(vals[i], ref_base)
        res["deviation_sample"].append({
            "index": i, "ref": _ref_label(points[i]["meta"], i), "value": vals[i],
            "baseline": ref_base, "baseline_ref": "显式对照基线" if _fnum(baseline) is not None else "序列首值（材料未给对照基线时的替代）",
            "deviation_pct": (round(dev, 2) if dev is not None else None),
        })
    return res


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--data", required=True)
        ap.add_argument("--result", required=True)
        args = ap.parse_args()
    except Exception:
        print("[trend_stats] 参数解析失败（已降级）")
        return 0

    result, data, problems = {}, {}, []
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception:
        result = {"case_id": "unknown", "result": {}}
    try:
        with open(args.data, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        problems.append("data.json 读取失败: %s" % e)

    th = get_thresholds(result)
    tests = []
    for s in load_series(data):
        if not s["records"]:
            tests.append({"series_id": s["series_id"], "status": "unavailable", "note": "无记录"})
            continue
        try:
            a = analyze(s["records"], th, s["dimension"], s["unit"], s["baseline"])
        except Exception as e:
            tests.append({"series_id": s["series_id"], "status": "error", "note": str(e)})
            continue
        a["series_id"] = s["series_id"]
        a["source_ref"] = s["source_ref"]
        a["status"] = "ok"
        tests.append(a)

    try:
        inner = result.get("result")
        if not isinstance(inner, dict):
            inner = {}
            result["result"] = inner
        inner["trend"] = tests
        inner["trend_thresholds"] = dict(th)
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    print("[trend_stats] case_id=%s | 判读 %d 组 | 阈值 %s"
          % (result.get("case_id"), len(tests), json.dumps(th, ensure_ascii=False)))
    for p in problems:
        print("  WARN: %s" % p)
    print("[trend_stats] 已回写 result.trend / result.trend_thresholds")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[trend_stats] 未预期异常（已降级）: %s" % e)
        sys.exit(0)