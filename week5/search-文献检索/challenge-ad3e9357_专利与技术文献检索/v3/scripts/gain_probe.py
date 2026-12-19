#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益对照探针（patent-search-verify v2）。

同一输入跑两遍：正常模式（七项机械校验全开）与退化/基线模式（--ablate all 关闭
六项领域机检，仅保留结构/枚举检查），逐项对照五类可观测指标：

  1. family_merged           归并出的专利族数（号码规范化+族归并机制的产出）
  2. evidence_backed_keep    有逐字回证的 keep 条目数（证据回证机制的产出）
  3. problems                校验层抓到的违规数（正常模式应远多于退化模式）
  4. unbacked_numbers        无法在材料定位的号码数（号码回证机制的产出）
  5. checks_executed         执行检查项数（正常 vs 退化的覆盖面差异）

另采集 efficiency 效率计数（墙钟、字节数、检查项数、禁用项数），并支持
--inject-pollution 生成领域污染副本做反例自测（校验器须抓到；退出码恒 0）。

**本脚本只产出对照证据，不修改业务结论；退化模式仅用于增益对照，不得用于交付自检。**
用法：
    python3 gain_probe.py --result /app/output/result.json --case /input/case.json \
        --input-root /input --work-dir /app/work --emit-into [--inject-pollution]
退出码：恒为 0。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from verify_check import analyze, case_text, material_pool  # noqa: E402
except Exception as e:  # pragma: no cover
    print("[gain_probe] 无法导入 verify_check: %s" % e)
    sys.exit(0)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_json(path, obj):
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        print("[gain_probe] 写盘失败 %s: %s" % (path, e))
        return False


def count_files(root):
    n = 0
    try:
        for _dp, _dn, files in os.walk(root):
            n += len(files)
    except Exception:
        pass
    return n


def mode_metrics(res, report, label):
    inner = (res or {}).get("result") or {}
    items = [it for it in (inner.get("items") or []) if isinstance(it, dict)]
    fams = inner.get("family_groups") or []
    kept = [it for it in items if it.get("label") == "keep"]
    ev_backed = 0
    src_note = ""
    for it in kept:
        evs = it.get("evidence") or it.get("evidence_quotes") or []
        if evs and any((isinstance(e, dict) and e.get("quote")) or (isinstance(e, str) and e) for e in evs):
            ev_backed += 1
    checks_executed = sum(1 for s in (report.get("self_check") or [])
                          if isinstance(s, dict) and s.get("applied"))
    return {
        "mode": label,
        "ablate": report.get("ablate"),
        "verdict": report.get("verdict"),
        "problems": len(report.get("problems") or []),
        "unbacked_numbers": len(report.get("unbacked_numbers") or []),
        "checks_executed": checks_executed,
        "checks_disabled": len(report.get("disabled_checks") or []),
        "metrics": {
            "candidate_items": len(items),
            "family_merged": len(fams),
            "keep_items": len(kept),
            "evidence_backed_keep": ev_backed,
            "problems_caught": len(report.get("problems") or []),
            "unbacked_numbers": len(report.get("unbacked_numbers") or []),
            "checks_executed": checks_executed,
        },
    }


def inject_pollution(res):
    """在副本上注入 5 类领域污染（不触碰交付文件本身）。"""
    p = copy.deepcopy(res or {})
    inner = p.setdefault("result", {})
    plan = []
    items = inner.get("items") or []
    # 1. 篡改第一条专利 norm_number
    for it in items:
        if isinstance(it, dict) and it.get("kind") == "patent" and it.get("norm_number"):
            it["norm_number"] = "XX9999999999"
            plan.append("items[0].norm_number 篡改为 XX9999999999（号码一致性被破坏）")
            break
    # 2. 注入幽灵族
    fams = inner.get("family_groups") or []
    fams.append({"family_id": "F-FAKE", "key": "FAKE", "member_ids": ["P-UNKNOWN"]})
    inner["family_groups"] = fams
    plan.append("family_groups 注入幽灵族 F-FAKE（成员 P-UNKNOWN 不存在）")
    # 3. 把第一条 keep 专利的 legal_status 清空
    for it in items:
        if isinstance(it, dict) and it.get("label") == "keep" and it.get("kind") == "patent":
            it["legal_status"] = {}
            plan.append("keep 专利 legal_status 清空（登记完备被破坏）")
            break
    # 4. 清空 claims
    p["claims"] = []
    plan.append("清空 claims（证据链缺失）")
    return p, plan


def main() -> int:
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--result", default="/app/output/result.json")
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-root", default="/input")
        ap.add_argument("--work-dir", default="/app/work")
        ap.add_argument("--out", default=None)
        ap.add_argument("--emit-into", action="store_true")
        ap.add_argument("--inject-pollution", action="store_true")
        args = ap.parse_args()
    except Exception as e:
        print("[gain_probe] 参数解析失败（已降级）: %s" % e)
        return 0

    t0 = time.time()
    res = load_json(args.result)
    if not isinstance(res, dict):
        print("[gain_probe] FAIL: result.json 不存在或不可解析: %s（不中断交付）" % args.result)
        return 0
    case = load_json(args.case)
    case_state = "enforced" if isinstance(case, dict) else "skipped_not_provided"
    pool = case_text(case or {}) + material_pool(args.input_root)

    # 两遍真实运行：同一输入、同一份文件内容
    t1 = time.time()
    rep_normal = analyze(copy.deepcopy(res), copy.deepcopy(case) if case else {},
                         pool, ablate="none", case_state=case_state)
    t_normal = time.time() - t1
    t2 = time.time()
    rep_degraded = analyze(copy.deepcopy(res), copy.deepcopy(case) if case else {},
                           pool, ablate="all", case_state=case_state)
    t_degraded = time.time() - t2

    m_normal = mode_metrics(res, rep_normal, "normal")
    m_normal["wall_clock_seconds"] = round(t_normal, 4)
    m_degraded = mode_metrics(res, rep_degraded, "degraded")
    m_degraded["wall_clock_seconds"] = round(t_degraded, 4)

    delta = {}
    for k in ("family_merged", "evidence_backed_keep", "problems_caught",
              "unbacked_numbers", "checks_executed"):
        a = m_normal["metrics"].get(k)
        b = m_degraded["metrics"].get(k)
        delta[k] = (round(a - b, 6) if isinstance(a, (int, float))
                    and isinstance(b, (int, float)) else None)

    mechanism_map = [
        {"metric": "family_merged",
         "mechanism": "号码规范化 + 优先权/申请号族键归并（norm_family.py）",
         "formula": "family_groups 条数（同一优先权号成员归并为一族）",
         "higher_is_better": None,
         "degrade_effect": "族归并不做复算，幽灵族/同键拆组不再被校验层标记"},
        {"metric": "evidence_backed_keep",
         "mechanism": "keep 条目逐字 evidence 回证（quote 必须在材料原文）",
         "formula": "含 quote 回证的 keep 条目数",
         "higher_is_better": True,
         "degrade_effect": "关闭证据回证后，无回证的 keep 不再被判 FAIL"},
        {"metric": "problems_caught",
         "mechanism": "七项机械校验（号码/族/主题/证据/登记/排序）",
         "formula": "验证器 problems 列表长度",
         "higher_is_better": None,
         "degrade_effect": "关闭领域检查后抓到的违规数下降"},
        {"metric": "unbacked_numbers",
         "mechanism": "keep 专利号码回证（raw_number/norm_number 须在材料原文）",
         "formula": "unbacked_numbers 列表长度",
         "higher_is_better": False,
         "degrade_effect": "号码回证关闭后，凭空出现的号码不被标记"},
        {"metric": "checks_executed",
         "mechanism": "七项校验的 applied 覆盖",
         "formula": "self_check 中 applied=true 的检查项数",
         "higher_is_better": None,
         "degrade_effect": "退化模式只保留结构/枚举检查，覆盖面收缩"},
    ]

    boundaries = [
        "对照对象是本校验层自身的正常模式与退化模式，不是平台基础 Agent 与参赛 Agent 的"
        "平台白板对照；平台对照结论由平台生成，本探针不代替、不冒充。",
        "退化模式仅关闭六项领域机检（号码/族/主题/证据/登记/排序），契约字段与材料池"
        "结构检查仍开启，因此退化侧违规漏检数是下界而非最坏情形。",
        "族归并、号码一致性、证据回证、登记完备、排序的客观真值由与校验层同源的纯函数"
        "独立复算得出，分析函数 analyze() 只读不改输入。",
        "法律状态是材料快照转述（来源+查询日期+滞后），不是官方实时核验结论。",
        "examples/ 为合成示意案例；正式结果只能来自平台 3 个固定案例的实际运行。",
        "wall_clock_seconds 为本机两次 analyze 调用耗时，受机器负载影响，仅作同次对照参考。",
    ]

    failure_conditions = [
        "result.json 不存在或不可解析 → 探针输出 FAIL 并以退出码 0 结束，不改交付物。",
        "case.json 缺失 → case_contract 闸门记 skipped_not_provided，契约字段校验跳过。",
        "退化模式报告只可用于增益对照；把 --ablate 的结果当作交付自检结论即为误用。",
        "污染反例自测只在副本上注入，原 result.json 不被修改。",
    ]

    gain_evidence = {
        "probe_version": "2.0",
        "probe_tool": "scripts/gain_probe.py",
        "case_id": res.get("case_id"),
        "input": {
            "result_path": os.path.abspath(args.result),
            "case_path": os.path.abspath(args.case),
            "input_root": os.path.abspath(args.input_root),
            "case_contract_state": case_state,
            "material_pool_chars": len(pool),
            "same_input_for_both_runs": True,
            "run_order": ["normal", "degraded"],
            "note": "两遍均读取同一份 result.json 内容（深拷贝传入 analyze，不做原地修改）",
        },
        "runs": [m_normal, m_degraded],
        "delta_normal_minus_degraded": delta,
        "mechanism_to_metric_map": mechanism_map,
        "boundaries": boundaries,
        "failure_conditions": failure_conditions,
        "interpretation_rule": "delta>0 且指标方向为 higher_is_better 时表示机制带来增益；"
                               "delta=0 表示该指标在本输入上无区分度；"
                               "higher_is_better=false 时读 delta 的相反符号。",
    }

    if args.inject_pollution:
        polluted, plan = inject_pollution(res)
        p_path = os.path.join(args.work_dir or ".", "gain_probe_polluted.json")
        save_json(p_path, polluted)
        p_normal = analyze(copy.deepcopy(polluted), copy.deepcopy(case) if case else {},
                           pool, ablate="none", case_state=case_state)
        p_deg = analyze(copy.deepcopy(polluted), copy.deepcopy(case) if case else {},
                        pool, ablate="all", case_state=case_state)
        pm_n = mode_metrics(polluted, p_normal, "polluted_normal")
        pm_d = mode_metrics(polluted, p_deg, "polluted_degraded")
        gain_evidence["pollution_selftest"] = {
            "polluted_copy": os.path.abspath(p_path),
            "injected": plan,
            "normal_mode": {"verdict": p_normal.get("verdict"),
                            "problems": len(p_normal.get("problems") or []),
                            "unbacked_numbers": len(p_normal.get("unbacked_numbers") or []),
                            "problem_sample": (p_normal.get("problems") or [])[:8]},
            "degraded_mode": {"verdict": p_deg.get("verdict"),
                              "problems": len(p_deg.get("problems") or []),
                              "unbacked_numbers": len(p_deg.get("unbacked_numbers") or []),
                              "problem_sample": (p_deg.get("problems") or [])[:8]},
            "missed_detection_delta": {
                "problems": (len(p_deg.get("problems") or [])
                             - len(p_normal.get("problems") or [])),
                "unbacked_numbers": (len(p_deg.get("unbacked_numbers") or [])
                                     - len(p_normal.get("unbacked_numbers") or [])),
            },
            "caught_by_normal_mode": bool(p_normal.get("problems")),
            "note": "污染仅注入副本；正常模式须抓到污染项，退化模式漏检属预期。",
        }

    elapsed = round(time.time() - t0, 4)
    try:
        size_bytes = os.path.getsize(args.result)
    except Exception:
        size_bytes = None
    efficiency = {
        "collected_by": "scripts/gain_probe.py（自动采集）",
        "wall_clock_seconds_total": elapsed,
        "result_bytes": size_bytes,
        "input_files_scanned": count_files(args.input_root),
        "checker_runs": 2,
        "checker_checks_executed_normal": m_normal["metrics"]["checks_executed"],
        "checker_checks_executed_degraded": m_degraded["metrics"]["checks_executed"],
        "checker_checks_disabled_degraded": m_degraded["checks_disabled"],
        "model_requests": None,
        "model_requests_note": "模型请求数由 Agent 侧记录（不可由本脚本采集），"
                               "交付前按实际请求次数回填；缺失保持 null，不得臆造。",
        "reproduce": "python3 /skills/weekly-skill/scripts/gain_probe.py "
                     "--result /app/output/result.json --case /input/case.json "
                     "--input-root /input --work-dir /app/work --emit-into --inject-pollution",
    }

    out_path = args.out or os.path.join(args.work_dir or ".", "gain_evidence.json")
    save_json(out_path, {"gain_evidence": gain_evidence, "efficiency": efficiency})

    if args.emit_into:
        try:
            cur = load_json(args.result)
            if isinstance(cur, dict):
                cur.setdefault("result", {})
                if isinstance(cur.get("result"), dict):
                    cur["result"]["gain_evidence"] = gain_evidence
                    cur["result"]["efficiency"] = efficiency
                save_json(args.result, cur)
        except Exception as e:
            print("[gain_probe] 回写 result.json 失败: %s" % e)

    print("[gain_probe] 正常模式 verdict=%s ｜ 退化模式 verdict=%s"
          % (m_normal["verdict"], m_degraded["verdict"]))
    for name in ("family_merged", "evidence_backed_keep", "problems_caught",
                 "unbacked_numbers", "checks_executed"):
        print("  %-22s normal=%s  degraded=%s  delta=%s"
              % (name, m_normal["metrics"].get(name), m_degraded["metrics"].get(name),
                 delta.get(name)))
    print("[gain_probe] 证据落盘: %s" % os.path.abspath(out_path))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[gain_probe] 未预期异常（已降级，不中断交付）: %s" % e)
        sys.exit(0)