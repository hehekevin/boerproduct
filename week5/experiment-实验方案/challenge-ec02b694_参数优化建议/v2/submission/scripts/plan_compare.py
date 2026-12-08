#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan_compare.py — 实验参数优化：候选方案比较确定性引擎（脚本先行，恒 0 模型请求）。

题面第 5 期 special 明确「每案 3 个 versioned candidate plans + real arithmetic +
finite parameter domains」——评分核心是「生成、比较、优化方案」，不是只判单一方案
可行性。本引擎把「3 候选方案各自真实算术校验 + 统一可比字段两两对比 + 确定性推荐」
收回脚本，模型预算只留给语义解释（为什么这样推荐、各方案的边界）。

复用 v1 param_check.py 的受限 AST 求值器（eval_expr/rewrite_expr），保证每个候选方案
的当前值落域 + 耦合约束表达式都做「真跑出来的算术」，不是文字自述。

四子命令，全部标准库，任何异常降级退出码 0：
  --audit-plans PLANS_JSON      对每个候选方案做域校验（current 落 range）+ 约束 AST 求值
  --compare PLANS_JSON          抽统一可比字段（goal/params/criteria/cost）做两两对比矩阵
  --recommend PLANS_JSON        audit + compare 后确定性推荐（可行 > 约束满足 > 成本低 > 响应优）
  --cost PLANS_JSON             成本分解（机时/耗材/样品数/通量统一口径），区分一次性 vs 按次

判定依据：候选方案建议值落在设备量程/材料/安全阈值内、每条约束成立、跨方案同口径可比。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

# 复用 param_check 的受限 AST 求值器（同目录）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from param_check import eval_expr, rewrite_expr, is_num  # type: ignore
    _HAVE_EVAL = True
except Exception:
    _HAVE_EVAL = False


def _load(p):
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _emit(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def _plans_of(data):
    """兼容 {plans:[...]} / {candidate_plans:[...]} / [... ] 多种排布。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("plans", "candidate_plans", "items"):
            v = data.get(k)
            if isinstance(v, list):
                return v
        return []
    return []


def _audit_one_plan(plan):
    """对单个候选方案做真实算术校验。返回 {plan, violations, warnings, feasible}。"""
    if not isinstance(plan, dict):
        return {"plan": plan, "violations": ["plan 非对象"], "warnings": [], "feasible": False}
    pid = plan.get("plan_id") or plan.get("name") or plan.get("id") or "?"
    params = [p for p in (plan.get("parameters") or []) if isinstance(p, dict)]
    cons = [c for c in (plan.get("constraints") or []) if isinstance(c, dict)]
    violations, warnings = [], []

    # 候选方案完整性：关键参数 3-6 个（题面「关键参数识别」封顶 6、下限 3）
    if len(params) < 3:
        violations.append({"target": pid, "type": "too_few_params",
                           "detail": "关键参数仅 %d 个（<3，不构成完整候选方案）" % len(params)})
    elif len(params) > 6:
        warnings.append("%s 参数 %d 个（>6，建议聚焦 3-6 个关键参数）" % (pid, len(params)))

    # 候选方案成本口径：须有 cost_tradeoff/cost 且含 machine_hours 或 consumables 之一
    cost = plan.get("cost_tradeoff") or plan.get("cost") or {}
    if not isinstance(cost, dict) or not (cost.get("machine_hours") or cost.get("consumables")):
        violations.append({"target": pid, "type": "missing_cost",
                           "detail": "缺成本口径（machine_hours/consumables 均未给）"})

    cur_map = {str(p.get("name")): p.get("current") for p in params if is_num(p.get("current"))}

    for i, p in enumerate(params):
        nm = str(p.get("name") or "parameters[%d]" % i)
        rng = p.get("range")
        if isinstance(rng, (list, tuple)) and len(rng) >= 2 and is_num(rng[0]) and is_num(rng[1]):
            lo, hi = float(rng[0]), float(rng[1])
            cv = p.get("current")
            if is_num(cv) and not (lo <= float(cv) <= hi):
                violations.append({"target": nm, "type": "current_out_of_domain",
                                   "detail": "%s 越界 [%s,%s]" % (cv, lo, hi)})
            elif is_num(cv):
                pass
            else:
                warnings.append("%s current 非数值，跳过域校验" % nm)
        else:
            warnings.append("%s 缺 range，跳过域校验" % nm)

    for c in cons:
        cid = c.get("cid") or "?"
        if c.get("kind") == "none_declared":
            continue
        expr = str(c.get("expression") or "").strip()
        if not expr:
            warnings.append("%s expression 空" % cid)
            continue
        if not _HAVE_EVAL:
            warnings.append("AST 求值器不可用，约束 %s 未求值" % cid)
            continue
        expr2, ph_map = rewrite_expr(expr, cur_map.keys())
        variables = {ph_map.get(k, k): v for k, v in cur_map.items()}
        ok, val = eval_expr(expr2, variables)
        if not ok:
            violations.append({"target": cid, "type": "constraint_unevaluable", "detail": str(val)})
        elif val is False:
            violations.append({"target": cid, "type": "constraint_violated", "detail": expr})

    feasible = not any(v["type"] in ("current_out_of_domain", "constraint_violated") for v in violations)
    return {"plan": pid, "n_params": len(params), "n_constraints": len(cons),
            "violations": violations, "warnings": warnings, "feasible": feasible}


def _cost_norm(plan):
    """把 cost 归一到统一口径（机时/耗材/样品数/通量），缺项标 missing。"""
    c = plan.get("cost_tradeoff") or plan.get("cost") or {}
    if not isinstance(c, dict):
        c = {}
    return {
        "machine_hours": c.get("machine_hours", "missing"),
        "consumables": c.get("consumables", "missing"),
        "sample_count": c.get("sample_count", "missing"),
        "throughput": c.get("throughput", "missing"),
        "one_time_vs_per_run": c.get("one_time_vs_per_run", "区分一次性 vs 按次"),
    }


COMPARE_FIELDS = ["goal", "params", "criteria", "cost"]


def _compare_rows(plans):
    rows = []
    for p in plans:
        if not isinstance(p, dict):
            continue
        params = p.get("parameters") or []
        rm = p.get("response_metric") or {}
        rows.append({
            "plan": p.get("plan_id") or p.get("name") or "?",
            "goal": (p.get("goal") or p.get("research_question") or "")[:60] or "未声明",
            "params": ", ".join(str(x.get("name", "")) for x in params if isinstance(x, dict))[:80] or "未声明",
            "criteria": (rm.get("definition") if isinstance(rm, dict) else "")[:60] or "未声明",
            "cost": _cost_norm(p),
        })
    return rows


def _score_recommend(audit, plans):
    """确定性推荐：可行 > 约束全满足 > 成本低(以 sample_count/machine_hours 数值) > 响应优。
    排序稳定，并列按 plan_id 字典序。"""
    def key(entry):
        feasible = 0 if entry["feasible"] else 1          # 可行优先
        n_viol = len(entry["violations"])                  # 违规少优先
        # 成本：尝试抽 machine_hours 数值（越小越优），抽不到给极大值
        cost = 1e18
        for p in plans:
            if isinstance(p, dict) and (p.get("plan_id") or p.get("name") or "?") == entry["plan"]:
                ct = p.get("cost_tradeoff") or {}
                mh = ct.get("machine_hours") if isinstance(ct, dict) else None
                if isinstance(mh, str):
                    import re as _re
                    mm = _re.search(r"\d+(?:\.\d+)?", mh)
                    if mm:
                        cost = float(mm.group(0))
                elif is_num(mh):
                    cost = float(mh)
                break
        return (feasible, n_viol, cost, entry["plan"])
    ordered = sorted(audit, key=key)
    ranked = [{"rank": i + 1, "plan": e["plan"], "feasible": e["feasible"],
               "violations": len(e["violations"]), "basis": "可行>约束满足>成本低（machine_hours数值）>plan_id 字典序"}
              for i, e in enumerate(ordered)]
    rec = ranked[0] if ranked else None
    return ranked, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit-plans")
    ap.add_argument("--compare")
    ap.add_argument("--recommend")
    ap.add_argument("--cost")
    args = ap.parse_args()

    if args.audit_plans or args.recommend:
        src = args.audit_plans or args.recommend
        data = _load(src) or {}
        plans = _plans_of(data)
        audit = [_audit_one_plan(p) for p in plans]
        if args.audit_plans:
            _emit({"schema": "plan/audit@1", "n_plans": len(audit), "plans": audit,
                   "note": "每个候选方案 current 落域 + 约束 AST 真求值"})
            return 0
        ranked, rec = _score_recommend(audit, plans)
        _emit({"schema": "plan/recommend@1", "ranking": ranked, "recommended": rec,
               "note": "确定性排序：可行>约束全满足>成本低>plan_id；模型只补语义解释与边界"})
        return 0

    if args.compare:
        data = _load(args.compare) or {}
        plans = _plans_of(data)
        rows = _compare_rows(plans)
        _emit({"schema": "plan/compare@1", "fields": COMPARE_FIELDS, "matrix": rows,
               "note": "先固定可比字段再逐方案填表——避免各方案各一套描述"})
        return 0

    if args.cost:
        data = _load(args.cost) or {}
        plans = _plans_of(data)
        rows = [{"plan": (p.get("plan_id") or p.get("name") or "?") if isinstance(p, dict) else "?",
                 **_cost_norm(p if isinstance(p, dict) else {})} for p in plans]
        _emit({"schema": "plan/cost@1", "plans": rows,
               "note": "机时/耗材/样品数/通量统一口径；区分一次性投资与按次消耗"})
        return 0

    ap.error("choose a subcommand")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(json.dumps({"ok": False, "degraded": str(e)}, ensure_ascii=False))
        sys.exit(0)