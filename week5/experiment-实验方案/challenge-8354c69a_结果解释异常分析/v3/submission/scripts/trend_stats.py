#!/usr/bin/env python3
"""trend_stats.py — 结果趋势 + 分组对比机械判读（exp-result-anomaly v3，趋势段核心）。

只做一件事：从 data_extract.py 产出的标准 data.json（series[].records[]）对每组
数值序列机械判读：
  (a) 走势 / 拐点 / 平台期 / 偏离幅度 —— 写 result.trend（每序列一条）
  (b) 分组对比 —— 写 result.group_compare：只对设计性分组维（estimator / group / batch /
      channel / site / split / seed 中 >=2 个取值者，按优先级取主因子）出组均值/标准差/重复数，
      并对因子水平两两做「按交叉区组配对差 + 胜场计数 + 丢一区组敏感性重算」；区组只取与因子
      交叉的维度（含 >=2 个因子水平的块），候选区组全不交叉（嵌套，如 sample 只属一个 batch）
      时退化为合并均值比较并在 note 写明嵌套；单位维（sample / trace / well / replicate 等）
      每水平 n=1 时只进组汇总，不作组间因子。宽表列（wide_column）不做分组对比。
仅 trend / trend_thresholds / group_compare 三键归本脚本。

判读口径（阈值写 result.thresholds，缺省用内置默认，事前声明后禁改）：
- trend      ：末值相对首值相对变化 Δ%；|Δ%| <= trend_flat_rel*100 判平稳
- inflection ：相邻差分符号翻转，且转向幅度（二阶差）>= 0.5×序列SD 才报（防噪声）
- plateau    ：连续段相邻相对变化 <= plateau_tol_rel 且段长 >= plateau_min_points
- group diff ：同区组内两因子水平均值差（配对差）；方向一致数 / 区组数 = 胜场；
               丢一区组重算均值差的 [min,max] 作敏感性区间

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
    "trend_flat_rel": 0.02,
    "plateau_min_points": 3,
    "plateau_tol_rel": 0.05,
    "outlier_z": 3.0,
}
DIM_FIELD_KEYS = ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
                  "well", "well_id", "time", "time_point", "point", "index", "replicate",
                  "split", "estimator", "seed", "group", "trace", "site")
DIM_LABEL = {"sample": "样本", "sample_id": "样本", "batch": "批次", "batch_id": "批次",
             "channel": "通道", "channel_id": "通道", "well": "孔位", "well_id": "孔位",
             "time": "时间点", "time_point": "时间点", "point": "时间点",
             "index": "时间点", "replicate": "重复", "split": "划分(split)",
             "estimator": "估计器", "seed": "随机种子", "group": "分组",
             "trace": "曲线/样本", "site": "站点/仪器"}
# time 是趋势轴，不作为分组因子（避免把时间点两两对比当组间差异）
# 设计性分组维（实验条件/处理/分组）：可作组间比较因子，按此优先级取第一个
FACTOR_KEYS = ("estimator", "group", "batch", "channel", "site", "split", "seed")
# 单位/重复维（样本、曲线、孔位、重复）：每水平仅 1 条观测时只是编号，不作组间因子；
# 取值横跨因子多个水平（同一单元同时测两水平）时才可作配对区组
UNIT_KEYS = ("sample", "sample_id", "well", "well_id", "trace", "replicate", "rep")
GROUP_PRIORITY = FACTOR_KEYS + ("sample", "sample_id", "well", "well_id", "trace", "replicate")


def _fnum(x):
    try:
        if isinstance(x, bool):
            return None
        return float(x)
    except Exception:
        return None


def _mean(xs):
    return sum(xs) / float(len(xs)) if xs else None


def _sd(xs):
    if len(xs) < 2:
        return None
    m = _mean(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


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
            "shape": e.get("shape") or "",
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
        "basis": "末值相对首值相对变化（端点线性近似，未做多项式/平滑拟合）",
    }
    diffs = [vals[i] - vals[i - 1] for i in range(1, n)]
    mean_v = sum(vals) / n
    sd_v = (sum((x - mean_v) ** 2 for x in vals) / max(1, n - 1)) ** 0.5
    min_turn = 0.5 * (sd_v if sd_v and sd_v > 0 else 1e-9)
    for i in range(1, len(diffs)):
        if diffs[i - 1] != 0 and diffs[i] != 0 and (diffs[i - 1] * diffs[i] < 0):
            turn = abs(diffs[i - 1] - diffs[i])
            if turn < min_turn:
                continue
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
            "baseline": ref_base,
            "baseline_ref": "显式对照基线" if _fnum(baseline) is not None else "序列首值（材料未给对照基线时的替代）",
            "deviation_pct": (round(dev, 2) if dev is not None else None),
        })
    return res


def group_analysis(s, th):
    """分组对比：识别设计因子与交叉区组，出组汇总 + 主因子两两配对差 + 丢一区组敏感性。

    v3 选因子/区组规则：
    - 因子只取设计性分组维（实验条件/处理/分组：estimator/group/batch/channel/
      site/split/seed，按优先级取第一个）；单位维（sample/trace/well/replicate 等）不作
      组间因子——每水平 n=1 的样本编号两两相减只是单位差，不是处理效应。
    - 区组只取「与因子交叉」的维度（至少 1 个块同时含 >=2 个因子水平）；优先设计维、
      后单位维；replicate 编号不作区组（重复编号跨组不共享）。候选区组全部不交叉时
      （如 sample 嵌套在 batch 内：每个样本只属一个批次）不强行配对，退化为合并均值
      比较并在 note 写明嵌套/不可配对，同时提示需补交叉区组设计。
    - 仅有单位维时只出组汇总与 note，不出 comparisons。
    """
    recs = s["records"]
    if len(recs) < 4 or s.get("shape") == "wide_column":
        return None
    levels = {}
    for r in recs:
        for dk in GROUP_PRIORITY:
            if dk in r["meta"]:
                levels.setdefault(dk, set()).add(r["meta"][dk])
    usable = {dk: sorted(vs) for dk, vs in levels.items() if 2 <= len(vs) <= 30}
    if not usable:
        return None
    out = {"series_id": s["series_id"], "source_ref": s["source_ref"], "unit": s["unit"],
           "n_records": len(recs),
           "group_dims": {k: len(v) for k, v in usable.items()},
           "factor": None, "blocked_by": None, "factor_levels": None,
           "nesting_note": None, "note": None,
           "group_summary": [], "comparisons": [], "group_outliers": []}
    for dk, vals in usable.items():
        for val in vals:
            xs = [r["v"] for r in recs if r["meta"].get(dk) == val]
            if not xs:
                continue
            out["group_summary"].append({
                "dim": dk, "value": val, "n": len(xs),
                "mean": round(_mean(xs), 6),
                "sd": (round(_sd(xs), 6) if _sd(xs) is not None else None),
                "min": round(min(xs), 6), "max": round(max(xs), 6)})

    design = [d for d in GROUP_PRIORITY if d in usable and d in FACTOR_KEYS]
    other = [d for d in GROUP_PRIORITY if d in usable and d not in FACTOR_KEYS and d not in UNIT_KEYS]
    prio = design + other
    if not prio:
        out["note"] = ("仅有单位/重复维 %s（每水平为单位编号或重复序号，非处理因子），只出组汇总、不做组间比较"
                       % ",".join(sorted(usable)))
        return out
    factor = prio[0]
    fvals = usable[factor]
    out["factor"] = factor
    out["factor_levels"] = fvals

    # ---- 选与因子交叉的区组：至少 1 个块同时含 >=2 个因子水平；replicate 编号不作区组
    block, block_candidates, cross_counts = None, [], {}
    for bd in [d for d in GROUP_PRIORITY if d in usable and d not in (factor, "replicate", "rep")]:
        block_candidates.append(bd)
        nb = 0
        for bv in usable[bd]:
            fl = {r["meta"].get(factor) for r in recs
                  if r["meta"].get(bd) == bv and r["meta"].get(factor) is not None}
            if len(fl) >= 2:
                nb += 1
        cross_counts[bd] = nb
        if nb >= 1:
            block = bd
            break
    if block is None and block_candidates:
        nd = block_candidates[0]
        out["nesting_note"] = ("候选区组 %s 与因子 %s 嵌套（每个 %s 只属一个 %s 水平），不作配对区组"
                               % (nd, factor, nd, factor))
        nocomp_note = ("无交叉区组：%s 与 %s 嵌套（每个 %s 只属一个 %s 水平），仅比较两组合并均值"
                       "（不能排除组内构成差异）；需补交叉区组设计"
                       % (nd, factor, nd, factor))
    else:
        nocomp_note = "无区组维度，仅比较两组合并均值（不能排除组内构成差异）；需补配对设计"
    out["blocked_by"] = block

    def _by(cond):
        return [r["v"] for r in recs if cond(r["meta"])]

    n_comp = 0
    for i in range(len(fvals)):
        for j in range(i + 1, len(fvals)):
            if n_comp >= 30:
                break
            a, b = fvals[i], fvals[j]
            if block:
                diffs, blocks = [], []
                for bv in usable[block]:
                    xa = _by(lambda m, a=a, bv=bv: m.get(factor) == a and m.get(block) == bv)
                    xb = _by(lambda m, b=b, bv=bv: m.get(factor) == b and m.get(block) == bv)
                    if xa and xb:
                        diffs.append(_mean(xa) - _mean(xb))
                        blocks.append(bv)
                n = len(diffs)
                if n == 0:
                    out["comparisons"].append({
                        "factor": factor, "pair": [a, b], "blocked_by": block, "n_blocks": 0,
                        "paired_diffs": [], "mean_paired_diff": None, "wins": {},
                        "direction": "无可配对区组（0 个区组同时含两水平）",
                        "drop_one_range": None, "drop_one_stable": None,
                        "note": "区组 %s 中无同时包含两水平的块（该对水平在区组上嵌套或缺失），无法配对比较；"
                                "需补交叉区组设计" % block})
                    n_comp += 1
                    continue
                wa = sum(1 for d in diffs if d > 0)
                ties = sum(1 for d in diffs if d == 0)
                wb = n - wa - ties
                comp = {"factor": factor, "pair": [a, b], "blocked_by": block, "n_blocks": n,
                        "paired_diffs": [{"block": bl, "diff": round(d, 6)}
                                         for bl, d in zip(blocks, diffs)],
                        "mean_paired_diff": (round(_mean(diffs), 6) if diffs else None),
                        "wins": {"%s>%s" % (a, b): wa, "tie": ties, "%s<%s" % (a, b): wb},
                        "direction": ("%s 在 %d/%d 个 %s 区组内高于 %s" % (a, wa, n, block, b)
                                      if n and wa == n else
                                      ("%s 在 %d/%d 个 %s 区组内低于 %s" % (a, wb, n, block, b)
                                       if n and wb == n else "方向不一致（%d 胜 %d 负 %d 平 / %d 区组）" % (wa, wb, ties, n)))}
                if n >= 2:
                    lo = []
                    for k in range(n):
                        rest = diffs[:k] + diffs[k + 1:]
                        lo.append(_mean(rest))
                    comp["drop_one_range"] = [round(min(lo), 6), round(max(lo), 6)]
                    comp["drop_one_stable"] = bool(min(lo) > 0 or max(lo) < 0)
                else:
                    comp["drop_one_range"] = None
                    comp["drop_one_stable"] = None
                    comp["note"] = "区组数 n=%d<2，不足以做丢一敏感性；结论仅为单块观测" % n
                out["comparisons"].append(comp)
            else:
                xa = _by(lambda m, a=a: m.get(factor) == a)
                xb = _by(lambda m, b=b: m.get(factor) == b)
                if xa and xb:
                    d = _mean(xa) - _mean(xb)
                    out["comparisons"].append({
                        "factor": factor, "pair": [a, b], "blocked_by": None, "n_blocks": None,
                        "means": {a: round(_mean(xa), 6), b: round(_mean(xb), 6)},
                        "n": {a: len(xa), b: len(xb)},
                        "mean_paired_diff": round(d, 6),
                        "direction": ("%s 均值高于 %s" % (a, b) if d > 0 else
                                      ("%s 均值高于 %s" % (b, a) if d < 0 else "均值相等")),
                        "note": nocomp_note,
                        "drop_one_range": None, "drop_one_stable": None})
            n_comp += 1

    # 无区组时：>=3 个水平的因子再看组均值离群
    if not block and len(fvals) >= 3:
        gmeans = {}
        for v in fvals:
            xs = _by(lambda m, v=v: m.get(factor) == v)
            if xs:
                gmeans[v] = _mean(xs)
        ms = list(gmeans.values())
        sd0 = _sd(ms)
        if sd0 and sd0 > 0:
            m0 = _mean(ms)
            for v, m in gmeans.items():
                z = (m - m0) / sd0
                if abs(z) > th.get("outlier_z", 3.0):
                    out["group_outliers"].append({
                        "factor": factor, "value": v, "group_mean": round(m, 6),
                        "z_vs_group_means": round(z, 2),
                        "threshold": "outlier_z=%.2f（组均值 z）" % th.get("outlier_z", 3.0)})
    return out


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--data", required=True)
        ap.add_argument("--result", required=True)
        args = ap.parse_args()
    except (Exception, SystemExit):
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
    tests, groups = [], []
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
        a["shape"] = s.get("shape") or ""
        tests.append(a)
        try:
            g = group_analysis(s, th)
        except Exception as e:
            g = {"series_id": s["series_id"], "status": "error", "note": str(e)}
        if g:
            groups.append(g)

    try:
        inner = result.get("result")
        if not isinstance(inner, dict):
            inner = {}
            result["result"] = inner
        inner["trend"] = tests
        inner["trend_thresholds"] = dict(th)
        inner["group_compare"] = groups
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    n_comp = sum(len(g.get("comparisons") or []) for g in groups if isinstance(g, dict))
    print("[trend_stats] case_id=%s | 判读 %d 组 | 分组对比 %d 序列 / %d 对 | 阈值 %s"
          % (result.get("case_id"), len(tests), len(groups), n_comp,
             json.dumps(th, ensure_ascii=False)))
    for p in problems:
        print("  WARN: %s" % p)
    print("[trend_stats] 已回写 result.trend / result.trend_thresholds / result.group_compare")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[trend_stats] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
