#!/usr/bin/env python3
"""cause_rank.py — 可能原因候选排序（exp-result-anomaly v3，原因段核心脚本）。

只做一件事：把上游已机械定位的证据转成按证据强度排序的原因候选清单，逐条给
支持证据 / 排除证据 / 相关≠因果风险，并回写 result.causes（仅这一键归本脚本）。
每条候选都带 cause_id（C-01…）、evidence_refs（回指 anomalies/rechecks 的定位串）
与 source_rule（由哪条机械规则产出），第二人可复算。

证据来源（v3 在 v2 的维度聚集/高偏离/单位缺失之上新增）：
1. 维度聚集（sample/batch/channel/well/time + split/estimator/seed/group/trace/site）：
   ≥2 个异常点同维度取值 → 强；单点 → 中；序列内恒定维度（dim_levels<=1，如只测了 1 个
   seed 时的 seed=1）不区分异常点，不计入聚集。
2. 饱和/截顶（anomaly_type=saturation）：读数触上限常量或最大值平台 → 强，先当数据层候选。
3. 重复内偏离（anomaly_type=replicate_deviation）：同单元重复间偏离超阈值 → 强/中。
4. 组间对照（result.group_compare.comparisons）：
   - 有区组且方向一致、区组数≥2 且丢一稳定 → 强（仅统计差异，非机理）；
   - 有区组但方向随区组翻转 → 中，注明方向不一致不得声称总体效应；
   - 无区组/区组嵌套不可配对仅合并均值 → 中，注明不能排除组内构成差异；多条序列的同一
     (因子, 对, 口径) 聚合成一条并注明跨序列方向是否一致。
5. 组均值离群（group_outliers）：≥3 水平的组均值 z 超阈值 → 中。
6. 多来源冲突（result.conflicts）：单位冲突/同名读数跨来源不一致/论文文本与数据统计量不一致
   → 中（先核口径再谈原因）。
7. 高偏离（≥100%）→ 强（数据质量候选）；单位缺失 → 中。
8. 无任何证据 → 「证据不足」，不脑补原因。

排序：强 → 中 → 证据不足；同级按证据条数降序。全捕获容错，退出码恒为 0。

用法：
    python3 cause_rank.py --result /app/output/result.json [--max-candidates 16]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

DIM_LABEL = {"sample": "样本", "sample_id": "样本", "batch": "批次", "batch_id": "批次",
             "channel": "通道", "channel_id": "通道", "well": "孔位", "well_id": "孔位",
             "time": "时间点", "time_point": "时间点", "point": "时间点",
             "replicate": "重复", "split": "划分(split)", "estimator": "估计器",
             "seed": "随机种子", "group": "分组", "trace": "曲线/样本", "site": "站点/仪器"}
CLUSTER_DIMS = ("sample", "sample_id", "batch", "batch_id", "channel", "channel_id",
                "well", "well_id", "split", "estimator", "seed", "group", "trace", "site",
                "replicate", "time", "time_point")
TIER_RANK = {"强": 0, "中": 1, "证据不足": 2}


def _dev_mag(a):
    """从 anomaly 抽取偏离相对幅度数值（百分号前数字）。"""
    if not isinstance(a, dict):
        return None
    m = re.findall(r"-?\d+(?:\.\d+)?", str(a.get("deviation") or ""))
    if not m:
        return None
    try:
        return abs(float(m[0]))
    except Exception:
        return None


def _anoms_of(anomalies, atype):
    return [a for a in anomalies if isinstance(a, dict) and a.get("anomaly_type") == atype]


def _refs(items, limit=12):
    out = []
    for a in items[:limit]:
        if isinstance(a, dict):
            out.append(str(a.get("anomaly_id") or a.get("evidence_location") or a.get("dataset_id") or ""))
    return [x for x in out if x]


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--result", required=True)
        ap.add_argument("--max-candidates", type=int, default=16)
        args = ap.parse_args()
    except (Exception, SystemExit):
        print("[cause_rank] 参数解析失败（已降级）")
        return 0

    result, problems = {}, []
    if not os.path.exists(args.result):
        print(json.dumps({"schema": "cause/rank@3", "error": "result 不存在: %s" % args.result},
                         ensure_ascii=False))
        return 0
    try:
        with open(args.result, "r", encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        problems.append("result 读取失败: %s" % e)
    if not isinstance(result, dict):
        result = {}

    inner = result.get("result") if isinstance(result.get("result"), dict) else {}
    anomalies = inner.get("anomalies") if isinstance(inner.get("anomalies"), list) else []
    detection = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    group_compare = inner.get("group_compare") if isinstance(inner.get("group_compare"), list) else []
    conflicts = inner.get("conflicts") if isinstance(inner.get("conflicts"), list) else []
    gaps = inner.get("material_gaps") if isinstance(inner.get("material_gaps"), list) else []

    cands = []

    def add(cause, strength, support, exclusion, risk, evidence=None, rule=""):
        cands.append({"cause": cause, "evidence_strength": strength, "support": support,
                      "exclusion": exclusion, "causation_risk": risk,
                      "evidence_refs": evidence or [], "source_rule": rule})

    # 1) 维度聚集（结构化 dims 优先，object_ref 兜底）
    #    恒定维度（detection.stats.dim_levels<=1，如只有 1 个 seed 时 seed=1）不能区分异常点，不计入聚集
    const_dims = {}
    for ds in (detection.get("per_dataset") or []):
        if not isinstance(ds, dict):
            continue
        st = ds.get("stats") if isinstance(ds.get("stats"), dict) else {}
        dl = st.get("dim_levels") if isinstance(st.get("dim_levels"), dict) else {}
        ks = set()
        for k, nlev in dl.items():
            if isinstance(nlev, int) and nlev <= 1:
                ks.add("rep" if k == "replicate" else str(k))
        const_dims[str(ds.get("dataset_id"))] = ks
    cluster, cluster_refs = {}, {}
    for a in anomalies:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("anomaly_id") or a.get("evidence_location") or "")
        dims = a.get("dims")
        const = const_dims.get(str(a.get("dataset_id")), set())
        hit = False
        if isinstance(dims, dict) and dims:
            for dk, val in dims.items():
                if dk in CLUSTER_DIMS and dk not in const:
                    key = (dk, str(val))
                    cluster[key] = cluster.get(key, 0) + 1
                    cluster_refs.setdefault(key, [])
                    if aid and aid not in cluster_refs[key]:
                        cluster_refs[key].append(aid)
                    hit = True
        if not hit:
            ref = str(a.get("object_ref") or "")
            for dk, label in DIM_LABEL.items():
                if dk not in CLUSTER_DIMS or dk in const:
                    continue
                m = re.search(re.escape(label) + r"\s*=\s*([^,]+)", ref)
                if m:
                    key = (dk, m.group(1).strip())
                    cluster[key] = cluster.get(key, 0) + 1
                    cluster_refs.setdefault(key, [])
                    if aid and aid not in cluster_refs[key]:
                        cluster_refs[key].append(aid)

    for (dk, val), cnt in sorted(cluster.items(), key=lambda x: (-x[1], x[0])):
        label = DIM_LABEL.get(dk, dk)
        refs = cluster_refs.get((dk, val), [])
        if cnt >= 2:
            add("%s[%s] 内系统性偏移" % (label, val), "强",
                "%d 个异常点落在同一%s=%s（%s）" % (cnt, label, val, ",".join(refs[:8])),
                "需核对该%s内是否伴随制备/校准/时间先后/划分方式等其它差异，方可区分系统性原因与共现" % label,
                "相关≠因果：同一%s聚集仅说明共现，不直接归因于该%s" % (label, label),
                refs, "dim_cluster(cnt>=2)")
        else:
            add("%s[%s] 单点异常" % (label, val), "中",
                "1 个异常点落在%s=%s（%s）" % (label, val, ",".join(refs[:4])),
                "无重复/对照佐证，无法区分真实效应与随机波动",
                "单点证据不足以定因果，列为待复核候选",
                refs, "dim_cluster(cnt==1)")

    # 2) 饱和 / 截顶
    sat = _anoms_of(anomalies, "saturation")
    if sat:
        caps = sorted(set(re.sub(r"^cap_constant=|^max_plateau_min_points=", "",
                                 str(a.get("threshold_used") or "")) for a in sat))
        add("读数饱和/截顶（触量程上限或最大值平台）",
            "强" if len(sat) >= 2 else "中",
            "%d 个饱和点：%s；触发口径 %s" % (len(sat), ",".join(_refs(sat, 8)), ",".join(caps)),
            "需核对仪器量程上限/采集软件是否做了截顶；平台也可能是真实饱和（如结合位点饱和），不能仅凭平台断言截顶",
            "数据层现象优先：截顶会压低真实差异，不能直接当机理；需查原始量程设置",
            _refs(sat), "saturation_points")

    # 3) 重复内偏离
    rep = _anoms_of(anomalies, "replicate_deviation")
    if rep:
        add("同单元重复间不一致（重复变异过大）",
            "强" if len(rep) >= 2 else "中",
            "%d 个重复偏离点：%s；阈值 %s" % (len(rep), ",".join(_refs(rep, 8)),
                                             rep[0].get("threshold_used")),
            "需回查该单元各次重复的原始记录与操作日志；仅 2 个重复时无法区分真差异与操作误差",
            "重复不一致说明该单元读数不稳定，相关≠因果：不能把偏差归给处理而忽略操作/仪器波动",
            _refs(rep), "replicate_deviation")

    # 4) 组间对照（group_compare.comparisons）
    n_disc = 0
    unblocked = {}
    for g in group_compare:
        if not isinstance(g, dict):
            continue
        sid = str(g.get("series_id") or "")
        for c in (g.get("comparisons") or []):
            if not isinstance(c, dict):
                continue
            d = str(c.get("direction") or "")
            pair = " vs ".join(str(x) for x in (c.get("pair") or []))
            base = {"series": sid, "factor": c.get("factor"), "pair": c.get("pair")}
            if "方向不一致" in d:
                add("组间差异方向不稳定：%s（%s）" % (pair, c.get("factor")), "中",
                    "%s；%s" % (d, "序列 %s" % sid if sid else ""),
                    "方向随区组翻转，不能声称总体效应；需补区组/重复或检查是否区组×处理交互",
                    "相关≠因果：方向不稳定更可能是区组效应或噪声，而非固定处理效应",
                    ["group_compare:%s" % sid], "group_compare(direction_flip)")
                n_disc += 1
                continue
            if c.get("blocked_by"):
                n = c.get("n_blocks") or 0
                stable = c.get("drop_one_stable")
                if n == 0:
                    add("组间无法配对对照：%s（按 %s 配对）" % (pair, c.get("blocked_by")), "中",
                        "%s；%s" % (d, c.get("note") or ""),
                        "该对水平在区组 %s 上嵌套或缺失（0 个块同时含两水平），无法配对比较；需补交叉区组设计" % c.get("blocked_by"),
                        "相关≠因果：无配对区组时不能声称组间差异",
                        ["group_compare:%s:%s" % (sid, c.get("factor"))],
                        "group_compare(no_paired_block)")
                    continue
                strong = bool(n and n >= 2 and stable)
                add("组间差异候选：%s（按 %s 配对）" % (pair, c.get("blocked_by")),
                    "强" if strong else "中",
                    "%s；平均配对差 %s；丢一区组范围 %s；%s" % (
                        d, c.get("mean_paired_diff"), c.get("drop_one_range"),
                        "丢一稳定" if stable else (c.get("note") or "丢一不稳定/区组不足")),
                    "仅统计差异（配对胜场/丢一敏感性），未做显著性检验；无机制/对照实验证据时不能称因果",
                    "相关≠因果：分组差异可能来自批次、顺序或构成差异，需随机化与对照佐证",
                    ["group_compare:%s:%s" % (sid, c.get("factor"))],
                    "group_compare(paired,stable=%s)" % strong)
            else:
                # 无区组配对（含区组嵌套）的比较按 (因子, 对, 口径) 聚合，避免多条序列重复列同一条原因
                note = str(c.get("note") or "")
                kind = "nested" if "嵌套" in note else "unblocked"
                key = (str(c.get("factor")), tuple(str(x) for x in (c.get("pair") or [])), kind)
                e = unblocked.setdefault(key, {"series": [], "diffs": [], "wins_a": 0, "wins_b": 0,
                                               "note": note, "pair": c.get("pair") or [],
                                               "factor": c.get("factor")})
                if sid and sid not in e["series"]:
                    e["series"].append(sid)
                dc = c.get("mean_paired_diff")
                if isinstance(dc, (int, float)):
                    e["diffs"].append(dc)
                    if dc > 0:
                        e["wins_a"] += 1
                    elif dc < 0:
                        e["wins_b"] += 1
                if not e["note"] and note:
                    e["note"] = note
        for go in (g.get("group_outliers") or []):
            if not isinstance(go, dict):
                continue
            add("组均值离群：%s=%s" % (go.get("factor"), go.get("value")), "中",
                "组均值 %s，组均值 z=%s（阈值 outlier_z）" % (go.get("group_mean"),
                                                         go.get("z_vs_group_means")),
                "水平数少时组均值 z 不稳定，需结合重复数判断",
                "相关≠因果：组均值离群可能由个别离群读数拉动",
                ["group_compare:%s:%s" % (g.get("series_id"), go.get("factor"))],
                "group_outlier")

    # 4b) 无区组/嵌套不可配对的组间均值比较：按 (因子, 对, 口径) 聚合输出
    for key, e in sorted(unblocked.items(), key=lambda kv: (-len(kv[1]["series"]), kv[0]))[:6]:
        pair_l = [str(x) for x in (e.get("pair") or [])]
        pair = " vs ".join(pair_l)
        n_ser = len(e["series"])
        a_lvl = pair_l[0] if pair_l else "A"
        b_lvl = pair_l[1] if len(pair_l) > 1 else "B"
        wa, wb = e["wins_a"], e["wins_b"]
        if wa or wb:
            sign_txt = "均值方向：%s 高于 %s %d 条 / 反向 %d 条" % (a_lvl, b_lvl, wa, wb)
            mixed = "（方向跨序列不一致）" if (wa and wb) else ""
        else:
            sign_txt, mixed = "方向未定（差值缺失或为 0）", ""
        kind = "区组嵌套不可配对" if key[2] == "nested" else "无区组配对"
        add("组间均值差异（%s）：%s（%s）%s%s" % (
                kind, pair, e.get("factor"), ("，跨 %d 条序列" % n_ser) if n_ser > 1 else "", mixed), "中",
            "%d 条序列：%s；%s；%s" % (n_ser, ",".join(e["series"][:6]) + ("…" if n_ser > 6 else ""),
                                     sign_txt, e.get("note") or "无区组维度"),
            e.get("note") or "无区组维度，仅比较两组合并均值，不能排除组内构成差异；需补配对设计",
            "相关≠因果：合并不代表配对比，均值差异可能由组内构成不同或批次/样本嵌套造成",
            ["group_compare:%s" % s for s in e["series"][:8]], "group_compare(unblocked)")

    # 5) 多来源冲突
    for cf in conflicts[:8]:
        if not isinstance(cf, dict):
            continue
        add("来源/口径冲突：%s" % (cf.get("item") or cf.get("type")), "中",
            "%s=%s（%s） vs %s=%s（%s）；判定：%s" % (
                cf.get("source_a"), cf.get("value_a"), cf.get("type"),
                cf.get("source_b"), cf.get("value_b"), cf.get("criterion"),
                cf.get("verdict")),
            "先核单位/统计口径/版本，未核清前不得把两侧数值混用",
            "冲突未消解前任何基于该数值的归因都不可靠",
            [str(cf.get("item") or cf.get("type"))], "conflict")

    # 6) 高偏离幅度 + 单位缺失
    high = [a for a in anomalies if isinstance(a, dict) and (_dev_mag(a) or 0) >= 100]
    if high:
        add("高偏离幅度异常（偏离≥100%）", "强",
            "%d 个异常点偏离基线≥100%%：%s" % (len(high), ",".join(_refs(high, 8))),
            "需先排除单位误标、录入错误、量程饱和等数据层缺陷",
            "偏离大更可能是数据缺陷或单位不一致，先排除数据质量再谈机理",
            _refs(high), "deviation_ge_100")
    unit_missing = [a for a in anomalies if isinstance(a, dict) and a.get("unit") in (None, "")]
    if unit_missing:
        add("单位缺失/未标", "中", "%d 个异常点 unit 为空：%s" % (len(unit_missing),
                                                              ",".join(_refs(unit_missing, 8))),
            "核对原始数据单位标注", "单位错标会直接扭曲偏离幅度与阈值判定",
            _refs(unit_missing), "unit_missing")

    # 7) 有异常但无维度聚集佐证 → 单点/随机波动候选
    total = detection.get("anomalies_detected_total") or 0 if isinstance(detection, dict) else 0
    if anomalies and not cluster and not sat and not rep:
        add("单点异常（无维度聚集佐证）", "中",
            "检出 %d 个异常点，但均无 sample/batch/channel/well/split/estimator 等维度键可聚集" % len(anomalies),
            "无重复/对照/维度元数据，无法判断是系统性还是随机；需补维度标注",
            "无法跨维度复现，暂不能归因到特定样本/批次/通道/孔位/分组",
            _refs(anomalies), "single_point")

    # 8) 无任何证据时兜底
    if total == 0 and not cands:
        add("无显著异常（读数在声明阈值内）", "证据不足",
            "检测脚本在声明阈值下未检出离群/跳变/饱和/重复偏离",
            "阈值是保守默认，可能漏报边缘离群",
            "无异常≠无问题，材料缺失项另行登记",
            [], "no_anomaly")
    if not cands:
        add("材料缺失，无法形成原因候选", "证据不足",
            "material_gaps %d 条：%s" % (len(gaps), "; ".join(
                str(g.get("note") or g.get("file")) for g in gaps[:4] if isinstance(g, dict))),
            "补齐缺失文件/格式后再提取", "不虚构原因，标记待复核",
            [], "no_material")

    # 排序 + 编号
    cands.sort(key=lambda c: (TIER_RANK.get(c.get("evidence_strength"), 9),
                              -len(c.get("evidence_refs") or [])))
    capped = cands[:max(0, args.max_candidates)]
    for i, c in enumerate(capped, 1):
        c["cause_id"] = "C-%02d" % i

    try:
        if not isinstance(result.get("result"), dict):
            result["result"] = {}
        result["result"]["causes"] = capped
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    tiers = {}
    for c in capped:
        tiers[c["evidence_strength"]] = tiers.get(c["evidence_strength"], 0) + 1
    print("[cause_rank] 候选 %d 条（强 %d / 中 %d / 证据不足 %d）| 异常 %d | 分组对比序列 %d | 冲突 %d | 方向不一致 %d"
          % (len(capped), tiers.get("强", 0), tiers.get("中", 0), tiers.get("证据不足", 0),
             len(anomalies), len(group_compare), len(conflicts), n_disc))
    for c in capped[:6]:
        print("  %s [%s] %s" % (c["cause_id"], c["evidence_strength"], c["cause"]))
    for p in problems:
        print("  WARN: %s" % p)
    print("[cause_rank] 已回写 result.causes")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[cause_rank] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
