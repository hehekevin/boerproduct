#!/usr/bin/env python3
"""recheck_followup.py — 复核步骤 + 后续实验建议 + 方案/风险/确认项（exp-result-anomaly v3）。

把上游已机械产出的证据（result.anomalies / detection / group_compare / conflicts /
material_gaps）转成「第二个人可执行」的清单，回写五个键（仅这五键归本脚本）：
  result.rechecks      复核步骤：每条四要素（action 动作 / object 对象 / field 字段 /
                       criteria 判读标准），带 recheck_id 与 checkable 标记
  result.followups     后续实验建议：{change 改动, purpose 目的, evidence_gap 证据缺口}
  result.plan          实验方案块：假设/变量（自变量·因变量·控制变量）/对照/步骤/参数/资源/判读标准
  result.risks         风险与依据块：每条 {risk, source, severity, mitigation}
  result.confirmations 确认项块：safety / ethics / equipment_availability / expert_confirmation
                       一律写「待人工确认」并说明脚本无法代替的原因，绝不编造已确认

复核来源（v3）：
- 每个异常点 → 回查原读数与单位（上限 8 条）
- 异常点维度 → 交叉核对同维度元数据（制备/校准/时间/划分/估计器/区组）
- saturation → 核对仪器量程上限与是否截顶
- replicate_deviation → 回查同单元各重复原始记录与操作日志
- group_compare：方向不一致/无区组/丢一不稳定 → 重算配对差与区组构成；稳定差异 → 独立复算
- conflicts → 核对冲突两侧的单位/口径/版本
- material_gaps → 补齐不可读文件后重跑提取
- replicate 覆盖不足 → 补做/查找平行重复
- 无异常 → 复核阈值边界点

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

DIM_LABEL = {"sample": "样本", "sample_id": "样本", "batch": "批次", "batch_id": "批次",
             "channel": "通道", "channel_id": "通道", "well": "孔位", "well_id": "孔位",
             "time": "时间点", "time_point": "时间点", "point": "时间点",
             "replicate": "重复", "split": "划分(split)", "estimator": "估计器",
             "seed": "随机种子", "group": "分组", "trace": "曲线/样本", "site": "站点/仪器"}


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


def _label(dk):
    return DIM_LABEL.get(dk, dk)


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--result", required=True)
        args = ap.parse_args()
    except (Exception, SystemExit):
        print("[recheck_followup] 参数解析失败（已降级）")
        return 0

    result, problems = {}, []
    if not os.path.exists(args.result):
        print(json.dumps({"schema": "recheck/followup@3", "error": "result 不存在: %s" % args.result},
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
    causes = inner.get("causes") if isinstance(inner.get("causes"), list) else []
    group_compare = inner.get("group_compare") if isinstance(inner.get("group_compare"), list) else []
    conflicts = inner.get("conflicts") if isinstance(inner.get("conflicts"), list) else []
    gaps = inner.get("material_gaps") if isinstance(inner.get("material_gaps"), list) else []
    th = inner.get("thresholds") if isinstance(inner.get("thresholds"), dict) else {}

    rechecks, seen = [], set()

    def add(action, obj, field, criteria, priority="中", kind="general"):
        key = (action, obj, field)
        if key in seen:
            return
        seen.add(key)
        rechecks.append({"recheck_id": None, "action": action, "object": str(obj),
                         "field": str(field), "criteria": str(criteria),
                         "checkable": "四要素齐全，第二人可照做",
                         "priority": priority, "kind": kind})

    # A) 每个异常点 → 回查原读数（上限 8）
    anoms = [a for a in anomalies if isinstance(a, dict)]
    for a in anoms[:8]:
        add("回查原始读数与单位",
            "%s @ %s" % (a.get("object_ref") or a.get("dimension") or "异常点",
                         a.get("evidence_location") or "（缺位置）"),
            "observed_value / unit",
            "核对该点值 %s（单位 %s）与原始数据一致；阈值 %s；偏离 %s；类型 %s" % (
                a.get("observed_value"), a.get("unit") or "未标",
                a.get("threshold_used") or "?", a.get("deviation") or "?",
                a.get("anomaly_type")),
            "高" if a.get("anomaly_type") in ("saturation", "replicate_deviation", "outlier") else "中",
            "anomaly:%s" % (a.get("anomaly_id") or ""))

    # B) 维度 → 交叉核对元数据
    dims = {}
    for a in anoms:
        d = a.get("dims")
        if isinstance(d, dict):
            for dk, val in d.items():
                dims.setdefault(dk, set()).add(str(val))
    for dk, vals in sorted(dims.items()):
        label = _label(dk)
        log_field = {"split": "划分方式/随机种子/折分配日志",
                     "estimator": "估计器实现与超参数记录",
                     "seed": "随机种子记录",
                     "group": "分组/处理分配记录",
                     "site": "站点/仪器校准记录",
                     "trace": "曲线/样本来源与采集记录",
                     "replicate": "重复操作记录"}.get(
            dk, "样品制备/仪器校准/时间先后日志")
        add("交叉核对同%s元数据" % label,
            "%s=%s" % (label, ",".join(sorted(vals)[:6])),
            log_field,
            "确认同%s内是否伴随制备、校准、时间顺序或划分差异，用于支撑或排除系统性原因" % label,
            "中", "dim:%s" % dk)

    # C) 饱和
    sat = [a for a in anoms if a.get("anomaly_type") == "saturation"]
    if sat:
        add("核对仪器量程上限与是否截顶", "%d 个饱和点（%s）" % (
            len(sat), ",".join(str(a.get("anomaly_id")) for a in sat[:6])),
            "量程设置 / observed_value / threshold_used",
            "取原始采集设置确认最大值平台或上限常量 %s 是真实读数还是截顶；若截顶，该段读数不得用于效应量估计" % (
                ",".join(sorted(set(str(a.get("threshold_used")) for a in sat))[:4])),
            "高", "saturation")

    # D) 重复偏离
    rep = [a for a in anoms if a.get("anomaly_type") == "replicate_deviation"]
    if rep:
        add("回查同单元各次重复原始记录", "%d 个重复偏离点（%s）" % (
            len(rep), ",".join(str(a.get("anomaly_id")) for a in rep[:6])),
            "同单元各重复的原始读数与操作日志",
            "逐次核对同单元重复是否同批次、同操作人、同仪器状态；偏离 > replicate_rel_dev 是否复现",
            "高", "replicate")

    # E) 组间对照
    n_comp = 0
    for g in group_compare:
        if not isinstance(g, dict):
            continue
        sid = str(g.get("series_id") or "序列")
        unit = g.get("unit") or "未标"
        for c in (g.get("comparisons") or []):
            if not isinstance(c, dict):
                continue
            n_comp += 1
            pair = " vs ".join(str(x) for x in (c.get("pair") or []))
            fac = c.get("factor")
            d = str(c.get("direction") or "")
            idx = "group_compare[%s].comparisons" % sid
            if "方向不一致" in d:
                add("重算配对差并核对区组构成", "%s：%s" % (sid, pair), idx,
                    "%s；逐区组核对 %s 取值与缺失区组，确认方向翻转是否由区组×处理交互或缺块造成" % (
                        d, c.get("paired_diffs")),
                    "高", "group_compare")
            elif c.get("blocked_by") and not c.get("n_blocks"):
                add("补交叉区组并复算组间差异", "%s：%s（按 %s 配对，0 个可配对区组）" % (
                    sid, pair, c.get("blocked_by")), idx,
                    "当前 %s；核对区组 %s 的取值是否嵌套/错配/缺块，补交叉区组后重算配对差" % (
                        d, c.get("blocked_by")),
                    "中", "group_compare")
            elif c.get("blocked_by"):
                add("独立复算组间均值差与丢一敏感性", "%s：%s（按 %s 配对，单位 %s）" % (
                    sid, pair, c.get("blocked_by"), unit), idx,
                    "按区组复算均值差应为 %s；n_blocks=%s；丢一区组范围 %s；复算后方向%s" % (
                        c.get("mean_paired_diff"), c.get("n_blocks"), c.get("drop_one_range"),
                        "应保持一致" if c.get("drop_one_stable") else "不稳定，需加大区组数后重判"),
                    "中", "group_compare")
            else:
                add("核对分组构成并复算合并均值", "%s：%s（无区组配对）" % (sid, pair), idx,
                    "两组合并均值差 %s（n=%s）；%s；核对各组内样本构成是否同质，不能排除构成差异前不得称组间效应" % (
                        c.get("mean_paired_diff"), c.get("n"), c.get("note") or "无区组维度"),
                    "中", "group_compare")

    # F) 冲突
    for cf in conflicts[:8]:
        if not isinstance(cf, dict):
            continue
        add("核对冲突两侧的单位与口径", cf.get("item") or cf.get("type") or "冲突项",
            "conflicts[]：source_a=%s / source_b=%s" % (cf.get("source_a"), cf.get("source_b")),
            "A 侧 %s=%s，B 侧 %s=%s；差异 %s；确认哪一侧（或两版均）为正确口径后再使用该数值" % (
                cf.get("source_a"), cf.get("value_a"), cf.get("source_b"), cf.get("value_b"),
                cf.get("criterion")),
            "高", "conflict")

    # G) 材料缺口
    for gp in gaps[:6]:
        if not isinstance(gp, dict):
            continue
        add("补齐缺失/不可读文件后重跑提取", gp.get("file") or "未登记文件",
            "material_gaps[].note",
            "缺口：%s；补齐可读格式（csv/xlsx/带文本层 PDF/完整 .m）后重跑 data_extract.py 并复核该段" % (
                gp.get("note")),
            "中", "gap")

    # H) replicate 覆盖不足（n=1 声明）
    weak_rep = []
    for ds in (detection.get("per_dataset") or []):
        if not isinstance(ds, dict):
            continue
        rc = (ds.get("stats") or {}).get("replicate_coverage") if isinstance(ds.get("stats"), dict) else None
        if isinstance(rc, dict) and rc.get("replicate_dim_present") and (rc.get("cells_with_replicates") or 0) == 0:
            weak_rep.append(str(ds.get("dataset_id")))
        elif isinstance(rc, dict) and rc.get("replicate_dim_present") is False:
            weak_rep.append(str(ds.get("dataset_id")))
    if weak_rep and not rep:
        add("确认无重复单元的 n=1 状态", "%d 个序列（%s）" % (len(weak_rep), ",".join(weak_rep[:6])),
            "detection.per_dataset[].stats.replicate_coverage",
            "这些序列无同单元重复（n=1），无法评估重复变异；核对其原始设计是否本就单次测量，并在结论中明示",
            "中", "replicate_coverage")

    # I) 无异常 → 复核阈值边界点
    total = detection.get("anomalies_detected_total") if isinstance(detection, dict) else None
    if not total:
        add("复核阈值边界点", "全序列", "result.thresholds",
            "未检出异常可能因阈值保守（%s）；人工复核 |z| 接近 outlier_z、相对变化接近 jump_rel 的边界点" % (
                json.dumps(th, ensure_ascii=False)),
            "低", "boundary")

    # ---------------- 后续实验建议
    followups = []

    def fadd(change, purpose, gap):
        if any(f["change"] == change for f in followups):
            return
        followups.append({"change": change, "purpose": purpose, "evidence_gap": gap})

    if sat:
        fadd("在量程内重测或稀释后重测该序列", "区分真实饱和平台与仪器截顶",
             "最大值平台/上限常量 %s 处无独立验证，截顶与真饱和不可分" % (
                 ",".join(sorted(set(str(a.get("threshold_used")) for a in sat))[:3])))
    if rep:
        fadd("统一校准与操作后重测该单元并登记重复间 RSD", "确认重复不一致是操作/仪器波动还是单元真差异",
             "同单元重复间偏离超 replicate_rel_dev 但缺操作日志")
    if weak_rep and not rep:
        fadd("对无重复单元补平行重复（n≥3）并保留每次原始读数", "让重复变异可评估，避免 n=1 把不可判当正常",
             "这些序列无同单元重复（n=1），重复变异不可评估")
    for g in group_compare:
        if not isinstance(g, dict):
            continue
        for c in (g.get("comparisons") or []):
            if not isinstance(c, dict):
                continue
            if "方向不一致" in str(c.get("direction") or ""):
                fadd("增加区组/重复数并预先登记区组因子", "把方向不稳定的组间差异判清楚",
                     "配对差方向随区组翻转，区组数 %s 不足以支持总体结论" % c.get("n_blocks"))
            elif c.get("blocked_by") and not c.get("n_blocks"):
                fadd("改为配对/随机区组设计（同一区组内同时测两水平）", "让组间比较有可配对区组",
                     "区组 %s 内无同时含两水平的块（0 可配对区组）" % c.get("blocked_by"))
            elif not c.get("blocked_by"):
                fadd("改为配对/随机区组设计（同一区组内同时测两水平）", "排除组内构成差异，把合并均值差变成配对差",
                     c.get("note") or "无区组维度，合并均值差不能排除构成差异")
            elif c.get("drop_one_stable") and len(followups) < 8:
                fadd("在独立批次/样本外复现该组间差异并做显著性检验", "确认组间差异可复现且非抽样波动",
                     "当前仅配对胜场与丢一敏感性，未做显著性检验、无样本外复现")
            break
    for cf in conflicts[:2]:
        if isinstance(cf, dict):
            fadd("统一冲突项的单位与统计口径后重算相关统计量", "消除来源冲突对偏离幅度与阈值判定的扭曲",
                 "冲突：%s（%s vs %s）" % (cf.get("item"), cf.get("value_a"), cf.get("value_b")))
    if gaps:
        fadd("补齐缺失/不可读材料（转换格式并保留原始版本）", "让缺口段落可被提取与复核",
             "material_gaps %d 条" % len(gaps))
    if any(_dev_mag(a) is not None and (_dev_mag(a) or 0) >= 100 for a in anoms) or \
       any(a.get("unit") in (None, "") for a in anoms):
        fadd("核对单位标注与量程后重录数据", "排除单位误标/录入错误/超量程",
             "存在高偏离或单位缺失的异常点")
    if dims:
        fadd("为同维度内每个单元记录制备/校准/时间/划分元数据", "支撑或排除'系统性原因'候选，把相关升级/降级为因果",
             "维度聚集候选缺配套元数据，无法区分共现与因果")
    if total == 0:
        fadd("加密采样点或复核可疑边界点", "降低保守阈值漏报风险",
             "当前阈值下未检出异常，但保守阈值可能漏掉边缘离群")
    if not followups:
        fadd("补充对照/重复/批次日志", "巩固原因候选清单的证据链",
             "结果证据量有限，需补实验再定因果")

    # ---------------- 实验方案块（假设/变量/对照/步骤/参数/资源/判读标准）
    indep = []
    for dk, vals in sorted(dims.items()):
        indep.append({"name": _label(dk), "key": dk, "values": sorted(vals)[:12],
                      "from": "异常点维度"})
    for g in group_compare:
        if not isinstance(g, dict):
            continue
        for c in (g.get("comparisons") or []):
            if isinstance(c, dict) and c.get("factor"):
                indep.append({"name": _label(c.get("factor")), "key": c.get("factor"),
                              "values": [str(x) for x in (c.get("pair") or [])],
                              "from": "group_compare:%s" % g.get("series_id")})
                break
    dep = []
    for t in (inner.get("trend") or []):
        if isinstance(t, dict) and t.get("series_id"):
            dep.append({"name": t.get("series_id"), "unit": t.get("unit"),
                        "n": t.get("n"), "direction": (t.get("trend") or {}).get("direction")})
    blocks = []
    for g in group_compare:
        if isinstance(g, dict):
            for c in (g.get("comparisons") or []):
                if isinstance(c, dict) and c.get("blocked_by"):
                    blocks.append(str(c.get("blocked_by")))
    blocks = sorted(set(blocks))
    hyp = [{"id": "H%d" % i, "statement": c.get("cause"), "evidence_strength": c.get("evidence_strength"),
            "causation_risk": c.get("causation_risk")}
           for i, c in enumerate([c for c in causes if isinstance(c, dict)][:3], 1)]
    if not hyp:
        hyp = [{"id": "H1", "statement": "证据不足，暂无可检验假设（见 causes 段）",
                "evidence_strength": "证据不足", "causation_risk": "不虚构假设"}]
    steps = [{"step": i, "do": f.get("change"), "purpose": f.get("purpose")}
             for i, f in enumerate(followups[:6], 1)]
    plan = {
        "objective": "对 case %s 的实验数据做结果解释与异常分析：定位异常、给出按证据强度排序的候选原因、可执行复核步骤与后续实验改动" % (
            result.get("case_id") or "unknown"),
        "hypothesis": hyp,
        "variables": {
            "independent": indep[:12],
            "dependent": dep[:16],
            "controlled": [{"name": _label(b), "key": b, "from": "group_compare.blocked_by"} for b in blocks],
        },
        "controls": (["已识别区组因子：%s（用于配对对照）" % ",".join(_label(b) for b in blocks)] if blocks else
                     ["未识别区组/对照维度：组间比较只能合并均值，建议补配对对照"]) +
                    (["未给对照基线，趋势偏离以序列首值/中位数为替代基线"] if anoms or inner.get("trend") else []),
        "steps": steps,
        "parameters": (
            ["事前声明阈值：%s" % json.dumps(th, ensure_ascii=False)] +
            ["序列记录数：%s" % "; ".join("%s n=%s" % (d.get("name"), d.get("n")) for d in dep[:8])] +
            ["重复判定阈值 replicate_rel_dev=%s（同单元均值相对偏离）" % th.get("replicate_rel_dev", "未声明")]
        ),
        "resources": [
            "数据再分析：仅 Python 3 标准库（scripts/ 下 8 个脚本复算，0 外部依赖）",
            "若执行后续实验：需原仪器、原样本与耗材，输入材料未给出可得性，见 confirmations.equipment_availability",
        ],
        "readout_criteria": [
            "异常点判读：|z|>%s（离群）/ 相邻相对变化>%s（跳变）/ 最大值连续≥%s 次或触上限常量（饱和）/ 同单元重复偏离>%s（重复偏离）" % (
                th.get("outlier_z", 3.0), th.get("jump_rel", 0.5), th.get("plateau_min_points", 3),
                th.get("replicate_rel_dev", 0.20)),
            "组间判读：同一区组内两水平配对差同号且丢一区组后仍同号 → 方向一致；否则记为方向不一致",
            "复核通过标准：每条 rechecks 的四要素对象可在原始材料中定位并复算一致",
        ],
    }

    # ---------------- 风险与依据块
    risks = []
    for c in [c for c in causes if isinstance(c, dict)][:3]:
        risks.append({"risk": "归因风险：%s" % c.get("causation_risk"), "source": c.get("cause_id") or c.get("cause"),
                      "severity": "中", "mitigation": c.get("exclusion") or "补对照/重复后复核"})
    if sat:
        risks.append({"risk": "截顶/饱和读数被当作真实效应量", "source": "anomalies[saturation]",
                      "severity": "高", "mitigation": "核对量程；截顶段不用于效应量估计"})
    if rep or weak_rep:
        risks.append({"risk": "重复变异不可评估或重复间不一致（n=1 不可判，不当作正常）",
                      "source": "detection.per_dataset[].replicate_coverage", "severity": "中",
                      "mitigation": "补平行重复 n≥3 并登记 RSD"})
    if any(isinstance(g, dict) and any(isinstance(c, dict) and ("方向不一致" in str(c.get("direction") or "") or not c.get("blocked_by"))
                                       for c in (g.get("comparisons") or [])) for g in group_compare):
        risks.append({"risk": "组间结论被过度概括（方向不一致、无区组配对或区组嵌套）", "source": "group_compare.comparisons",
                      "severity": "中", "mitigation": "报告逐区组配对差与丢一敏感性，标明不能声称总体效应"})
    if conflicts:
        risks.append({"risk": "多来源数值/单位冲突未消解", "source": "conflicts[%d]" % len(conflicts),
                      "severity": "高", "mitigation": "先核单位与统计口径，未核清前不混用两侧数值"})
    if gaps:
        risks.append({"risk": "材料缺口：%d 个文件未能提取，相关段落结论受限" % len(gaps),
                      "source": "material_gaps", "severity": "中", "mitigation": "补齐可读格式后重跑"})
    if not risks:
        risks.append({"risk": "证据量有限，原因排序仅代表当前材料", "source": "causes", "severity": "低",
                      "mitigation": "补对照/重复/批次日志后复算"})

    # ---------------- 确认项块（一律待人工确认，不编造）
    confirmations = {
        "safety": {"status": "待人工确认",
                   "note": "本管线仅做已有数据的再分析，未涉及新操作；若执行 followups 的补测，需按所在实验室规程确认试剂/设备/废弃物安全，脚本无法代替"},
        "ethics": {"status": "待人工确认",
                   "note": "输入材料未声明是否涉及人/动物样本或受试者数据；如涉及，需先确认伦理审批与知情同意"},
        "equipment_availability": {"status": "待人工确认",
                                   "note": "后续补测所需仪器的量程/校准状态与样本可得性未在输入材料中给出"},
        "expert_confirmation": {"status": "待人工确认",
                                "items": (["截顶/饱和判定（%d 个饱和点）" % len(sat)] if sat else []) +
                                         (["来源冲突口径（%d 条）" % len(conflicts)] if conflicts else []) +
                                         ["原因归因是否成立（相关≠因果）"],
                                "note": "机理归因、是否截顶、冲突口径需领域专家复核；脚本只给机械证据"},
    }

    try:
        if not isinstance(result.get("result"), dict):
            result["result"] = {}
        inn = result["result"]
        for r, rk in zip(rechecks[:24], range(1, 25)):
            r["recheck_id"] = "R-%02d" % rk
        inn["rechecks"] = rechecks[:24]
        inn["followups"] = followups[:10]
        inn["plan"] = plan
        inn["risks"] = risks[:10]
        inn["confirmations"] = confirmations
        os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
        with open(args.result, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("回写失败: %s" % e)

    print("[recheck_followup] 复核 %d 条 | 后续建议 %d 条 | 假设 %d | 风险 %d | 确认项 4 | 组间对比 %d 对"
          % (len(rechecks[:24]), len(followups[:10]), len(plan["hypothesis"]), len(risks[:10]), n_comp))
    for p in problems:
        print("  WARN: %s" % p)
    print("[recheck_followup] 已回写 result.rechecks / followups / plan / risks / confirmations")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[recheck_followup] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
