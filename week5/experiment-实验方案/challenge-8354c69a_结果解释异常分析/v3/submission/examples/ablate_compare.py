#!/usr/bin/env python3
"""ablate_compare.py — 同输入两臂机制消融对照（exp-result-anomaly v3，examples/）。

同一份输入（case.json + 输入目录）在临时目录里跑两臂，用同一个 verify_check.py 判：
  完整臂  ：build_skeleton → data_extract(--result) → trend_stats → anomaly_detect →
            cause_rank → recheck_followup → 机械成文报告 → verify_check
  基线臂  ：机制消融——只算每条序列的 n/均值/sd（「只读表头 + 均值基线」），
            不做异常检测、分组配对、冲突识别、饱和/重复判定、复核与方案生成
两臂的成文报告由同一函数按各自结果机械生成（仅为了让 verify_check 可判，不影响机制差异）。

输出逐项 delta 到 JSON：异常检出、分组对比、冲突、复核四要素、方案/风险/确认项、
verify 通过条数（k/12 vs 12/12）与未过检查项。
诚实边界：这是机制消融对照（同输入、两套机制开/关），不是平台白板对照；
数字只代表本函数在这份输入上的实跑结果，不外推为平台分数。

退出码恒为 0，判据写在输出 JSON 的 two arms verdict / delta。

用法：
    python3 examples/ablate_compare.py --case /input/case.json --input-root /input \
        [--out /app/work/ablation.json]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
SKILL_MD = os.path.normpath(os.path.join(HERE, "..", "SKILL.md"))
DEFAULT_THRESHOLDS = {"outlier_z": 3.0, "jump_rel": 0.5, "plateau_min_points": 3,
                      "plateau_tol_rel": 0.05, "trend_flat_rel": 0.02, "replicate_rel_dev": 0.20}


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _dump(p, obj):
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _run(script, args, timeout=300):
    try:
        p = subprocess.run([sys.executable, script] + [str(a) for a in args],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "")[-400:]
    except Exception as e:
        return -1, "run error: %s" % e


def compose_report(inner, arm):
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    n_series = len(inner.get("trend") or [])
    gc = inner.get("group_compare") or []
    n_pairs = sum(len(g.get("comparisons") or []) for g in gc if isinstance(g, dict))
    causes = [c for c in (inner.get("causes") or []) if isinstance(c, dict)]
    cs = "；".join("%s[%s]%s" % (c.get("cause_id"), c.get("evidence_strength"), c.get("cause"))
                  for c in causes[:3]) or "无"
    gaps = inner.get("material_gaps") or []
    cfs = inner.get("conflicts") or []
    if arm == "full":
        return (
            "一、总体结论：对输入实验数据做机械解释与异常分析，共提取 %d 条数值序列，事前声明阈值 %s 后逐条计算，"
            "所有结论回指序列、记录索引与阈值，不做机理推断。"
            "二、趋势与分组：%d 条序列给出走势/拐点/平台期；分组对比 %d 条序列共 %d 对，有区组者给配对差与丢一敏感性。"
            "三、异常点：声明阈值下检出 %d 个（类型分布 %s），每条含观测值/基线/阈值/证据位置。"
            "四、可能原因候选（按证据强度）：%s。"
            "五、复核与后续：%d 条四要素复核步骤、%d 条后续实验建议。"
            "六、缺口与待人工确认：材料缺口 %d 条、来源冲突 %d 条；无重复单元按 n=1 如实声明，重复变异不可评估；"
            "归因、截顶与冲突口径待领域专家确认。"
        ) % (n_series, json.dumps(inner.get("thresholds"), ensure_ascii=False), n_series, len(gc), n_pairs,
             det.get("anomalies_detected_total", 0), json.dumps(det.get("anomaly_types") or {}, ensure_ascii=False),
             cs, len(inner.get("rechecks") or []), len(inner.get("followups") or []), len(gaps), len(cfs))
    return (
        "一、总体结论：本臂为机制消融基线，只读表头并计算每条序列的 n、均值与 sd，共 %d 条序列；"
        "未做异常检测（离群/跳变/饱和/重复偏离均不判定）、未做分组配对对比、未做多来源冲突识别、"
        "未生成四要素复核步骤、后续实验建议、实验方案块、风险块与确认项。"
        "二、可得信息：仅各序列均值与标准差，阈值 %s 虽已声明但未被执行任何检测。"
        "三、不能回答的问题：哪些点是异常、异常是否聚集在某维度、组间差异是否有区组配对支撑、"
        "不同来源数值是否冲突、第二人如何复核、后续应改什么——这些均超出均值基线的能力。"
        "四、声明：本臂输出只用于与完整臂对照，不构成可交付的结论。"
    ) % (n_series, json.dumps(inner.get("thresholds"), ensure_ascii=False))


def metrics(res):
    inner = (res or {}).get("result") or {}
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    gc = inner.get("group_compare") or []
    n_pairs = sum(len(g.get("comparisons") or []) for g in gc if isinstance(g, dict))
    plan = inner.get("plan") if isinstance(inner.get("plan"), dict) else {}
    conf = inner.get("confirmations") if isinstance(inner.get("confirmations"), dict) else {}
    return {
        "series_in_trend": len(inner.get("trend") or []),
        "anomalies_detected": det.get("anomalies_detected_total", 0),
        "anomaly_types": det.get("anomaly_types") or {},
        "group_compare_series": len(gc),
        "group_comparisons": n_pairs,
        "conflicts": len(inner.get("conflicts") or []),
        "causes": len(inner.get("causes") or []),
        "rechecks": len(inner.get("rechecks") or []),
        "rechecks_four_elements": sum(1 for r in (inner.get("rechecks") or [])
                                      if isinstance(r, dict) and all(r.get(k) for k in
                                                                      ("action", "object", "field", "criteria"))),
        "followups": len(inner.get("followups") or []),
        "plan_filled": bool(plan.get("hypothesis") and plan.get("readout_criteria")),
        "risks": len(inner.get("risks") or []),
        "confirmations_keys": sum(1 for k in ("safety", "ethics", "equipment_availability",
                                              "expert_confirmation") if conf.get(k)),
        "material_gaps": len(inner.get("material_gaps") or []),
    }


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--case", default="/input/case.json")
        ap.add_argument("--input-root", default="/input")
        ap.add_argument("--out", default="/app/work/ablation.json")
        ap.add_argument("--keep", action="store_true")
        args = ap.parse_args()
    except (Exception, SystemExit):
        print("[ablate_compare] 参数解析失败（已降级）")
        return 0

    out = {"schema": "ablate/compare@3", "note": "机制消融对照（同输入两臂：完整管线 vs 仅均值基线），不是平台白板对照"}
    tmp = ""
    try:
        marker = os.path.exists(SKILL_MD)
        out["skill_marker_hit"] = marker
        scripts_ok = all(os.path.exists(os.path.join(SCRIPTS, s)) for s in
                         ("build_skeleton.py", "data_extract.py", "trend_stats.py", "anomaly_detect.py",
                          "cause_rank.py", "recheck_followup.py", "verify_check.py"))
        if not scripts_ok:
            out["error"] = "scripts/ 不完整（未与 SKILL.md 同包？）: %s" % SCRIPTS
            _dump(args.out, out)
            print(json.dumps(out, ensure_ascii=False))
            return 0

        tmp = tempfile.mkdtemp(prefix="ablate8354_")
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        full_res_p = os.path.join(tmp, "full", "result.json")
        data_p = os.path.join(work, "data.json")
        full_v_p = os.path.join(work, "full_verify.json")
        base_res_p = os.path.join(tmp, "base", "result.json")
        base_v_p = os.path.join(work, "base_verify.json")

        steps = []
        def S(script, *a):
            rc, tail = _run(os.path.join(SCRIPTS, script), list(a))
            steps.append({"script": script, "rc": rc})
            return rc

        # ---------------- 完整臂
        S("build_skeleton.py", "--case", args.case, "--input-root", args.input_root,
          "--out", full_res_p, "--work-dir", work)
        S("data_extract.py", "--case", args.case, "--input-root", args.input_root,
          "--out", data_p, "--result", full_res_p)
        S("trend_stats.py", "--data", data_p, "--result", full_res_p)
        S("anomaly_detect.py", "--data", data_p, "--result", full_res_p, "--max-per-case", "8")
        S("cause_rank.py", "--result", full_res_p)
        S("recheck_followup.py", "--result", full_res_p)
        full_res = _load(full_res_p)
        if isinstance(full_res, dict):
            inner = full_res.get("result") if isinstance(full_res.get("result"), dict) else {}
            inner["report"] = compose_report(inner, "full")
            inner["verdict"] = "complete" if inner.get("trend") else "partial"
            full_res["status"] = inner["verdict"]
            inner["run_status"] = {"state": "ok", "reason": None, "manual_takeover": []}
            unc = full_res.get("uncertainties") if isinstance(full_res.get("uncertainties"), dict) else {}
            unv = unc.get("unverifiable") if isinstance(unc.get("unverifiable"), list) else []
            unv.append("无重复单元：未带重复维或同单元仅 1 次的序列为 n=1，重复变异不可评估")
            unc["unverifiable"] = unv
            full_res["uncertainties"] = unc
            _dump(full_res_p, full_res)
        S("verify_check.py", "--result", full_res_p, "--case", args.case, "--data", data_p,
          "--out", full_v_p, "--emit-into")

        # ---------------- 基线臂（机制消融）：只读表头 + 均值
        data = _load(data_p) or {}
        base_inner = {"thresholds": dict(DEFAULT_THRESHOLDS), "trend": [], "trend_thresholds": None,
                      "group_compare": [], "anomalies": [],
                      "detection": {"computed_by": "ablation baseline: 跳过异常检测",
                                    "anomalies_detected_total": 0, "anomaly_types": {}},
                      "causes": [{"cause_id": "C-01", "cause": "仅均值基线：未做异常检测与原因排序",
                                  "evidence_strength": "证据不足", "support": "只给出每序列 n/均值/sd",
                                  "exclusion": "无检测、无对照、无复核", "causation_risk": "不适用"}],
                      "rechecks": [], "followups": [], "material_gaps": [], "conflicts": [],
                      "plan": {}, "risks": [], "confirmations": {}}
        for s in (data.get("series") or []):
            if not isinstance(s, dict):
                continue
            vals = [r.get("value") for r in (s.get("records") or [])
                    if isinstance(r, dict) and isinstance(r.get("value"), (int, float))]
            n = len(vals)
            if n == 0:
                continue
            m = sum(vals) / n
            sd = (sum((x - m) ** 2 for x in vals) / (n - 1)) ** 0.5 if n >= 2 else None
            base_inner["trend"].append({"series_id": s.get("series_id"), "unit": s.get("unit"),
                                        "n": n, "mean": round(m, 6),
                                        "sd": None if sd is None else round(sd, 6),
                                        "note": "仅均值基线（未判走势/拐点/异常）"})
        base_inner["report"] = compose_report(base_inner, "baseline")
        base_inner["verdict"] = "complete" if base_inner["trend"] else "partial"
        base_inner["run_status"] = {"state": "ok", "reason": "消融基线", "manual_takeover": []}
        base_res = {"case_id": (data.get("case_id") or "unknown"), "status": base_inner["verdict"],
                    "result": base_inner,
                    "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [],
                                      "human_review": [], "summary": "消融基线：未做缺口/冲突/复核登记"},
                    "changelog": [{"step": "baseline", "change": "ablate_compare 生成仅均值基线"}]}
        _dump(base_res_p, base_res)
        S("verify_check.py", "--result", base_res_p, "--case", args.case, "--data", data_p,
          "--out", base_v_p, "--emit-into")

        full_v = _load(full_v_p) or {}
        base_v = _load(base_v_p) or {}
        mf, mb = metrics(full_res), metrics(base_res)
        full_block = dict(mf, verify=full_v.get("validator_verdict"),
                          verify_passed=full_v.get("checks_passed"),
                          verify_total=full_v.get("checks_total"),
                          verify_failed=full_v.get("failed_checks") or [])
        base_block = dict(mb, verify=base_v.get("validator_verdict"),
                          verify_passed=base_v.get("checks_passed"),
                          verify_total=base_v.get("checks_total"),
                          verify_failed=base_v.get("failed_checks") or [])
        delta = {}
        for k in ("anomalies_detected", "group_comparisons", "conflicts", "rechecks",
                  "rechecks_four_elements", "followups", "risks", "confirmations_keys",
                  "material_gaps", "verify_passed"):
            try:
                delta[k] = (full_block.get(k) or 0) - (base_block.get(k) or 0)
            except Exception:
                delta[k] = None
        delta["anomaly_types_found"] = sorted((full_block.get("anomaly_types") or {}).keys())
        delta["failed_checks_resolved"] = sorted(set(base_block.get("verify_failed") or []) -
                                                  set(full_block.get("verify_failed") or []))
        out.update({"case_id": data.get("case_id") or "unknown", "input_root": args.input_root,
                    "steps": steps, "full": full_block, "baseline": base_block, "delta": delta})
    except Exception as e:
        out["error"] = "ablate 异常: %s" % e
    finally:
        try:
            if tmp and not args.keep:
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass

    _dump(args.out, out)
    print("[ablate_compare] case=%s | 完整臂 verify %s %s/%s | 基线臂 verify %s %s/%s"
          % (out.get("case_id"), out.get("full", {}).get("verify"), out.get("full", {}).get("verify_passed"),
             out.get("full", {}).get("verify_total"), out.get("baseline", {}).get("verify"),
             out.get("baseline", {}).get("verify_passed"), out.get("baseline", {}).get("verify_total")))
    print("[ablate_compare] delta JSON: %s" % json.dumps(out.get("delta"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[ablate_compare] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
