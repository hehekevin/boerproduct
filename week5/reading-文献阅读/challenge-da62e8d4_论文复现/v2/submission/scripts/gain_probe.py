#!/usr/bin/env python3
"""gain_probe.py — repro-verify 增益对照探针（机制消融 + 污染注入 + 边界）。

不做文字自述，全部数字来自本次运行：
  1) 机制消融（delivery ablation）：同一 result.json / 材料目录，仅 --ablate 开关不同，
     比较 verify_check 的 checks_applied、gates 状态与 problems 数（full 臂 vs 消融臂）。
  2) 污染注入（pollution ablation，--selftest）：在干净基线的副本上逐条注入 N 类已知缺陷
     （每类对应一条检查闸门），跑 full 臂与消融臂，统计命中/漏检。
  3) 边界自检：干净基线 PASS、两次运行结果一致（确定性）、空/坏输入诚实 FAIL 且不崩溃。

用法：
  python gain_probe.py --selftest [--out gain.json]
  python gain_probe.py --result /app/output/result.json --input-root /input \
      [--tolerances /app/work/declared_tolerances.json] [--out gain.json] [--emit-into]
退出码恒 0（结论看报告 verdict 字段）。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import verify_check as vc
except Exception as e:  # pragma: no cover
    print("[gain_probe] 无法导入 verify_check.py: %s" % e)
    sys.exit(0)

EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def _load(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return None


def _run(res, input_root, tol_path, ablate=None, exclude=None):
    try:
        p, w, c, g, cnt = vc.run_checks(res, input_root=input_root, tolerances_path=tol_path, ablate=ablate,
                                        exclude_paths=exclude)
        return {"exit_code": 0, "verdict": "pass" if not p else "fail", "problems": p,
                "problems_count": len(p), "checks": c, "gates": g, "counts": cnt,
                "checks_total": cnt.get("checks_total", 0), "checks_applied": cnt.get("checks_applied", 0)}
    except Exception as e:
        return {"exit_code": 0, "verdict": "fail", "problems": ["exception: %s" % e],
                "problems_count": 1, "checks": [], "gates": {}, "counts": {}, "checks_total": 0,
                "checks_applied": 0}


def _caught(problems, cid):
    return any(str(p).startswith(cid + ":") for p in problems)


# ---------- 污染注入：每类只改一处，期望被指定 check id 抓到 ----------
def _set(path_ops):
    def f(res):
        cur = res
        for k in path_ops[:-1]:
            cur = cur[k]
        cur[path_ops[-1]] = path_ops[-1] if False else cur[path_ops[-1]]
    return f


def inject_all(base):
    """返回 [(name, expected_check_id, mutated_res)]；每次基于 base 深拷贝。"""
    out = []

    def add(name, cid, fn):
        r = copy.deepcopy(base)
        fn(r)
        out.append((name, cid, r))

    add("drop_case_id", "C1", lambda r: r.pop("case_id", None))
    add("drop_contract_uncertainties", "C1", lambda r: r.pop("uncertainties", None))
    add("invalid_status", "C1", lambda r: r.__setitem__("status", "done"))

    def p_bad_class(r):
        r["result"]["parameters"][0]["source_class"] = "guess"
    add("param_bad_source_class", "C3", p_bad_class)

    def p_self_set_no_reason(r):
        for p in r["result"]["parameters"]:
            if p.get("source_class") == "self_set":
                p["source_location"] = ""
                p["conflict"] = None
    add("param_self_set_no_reason", "C3", p_self_set_no_reason)

    def p_recomp_no_missing(r):
        r["result"]["parameters"][1]["recomputable"] = False
        r["result"]["parameters"][1]["missing_for_recompute"] = ""
    add("param_recomputable_no_missing", "C3", p_recomp_no_missing)

    def cand_false_no_stage(r):
        r["result"]["candidates"][0]["ran"] = False
        r["result"]["candidates"][0]["failure_stage"] = None
    add("candidate_ran_false_no_stage", "C4", cand_false_no_stage)

    def metric_unran_candidate(r):
        r["result"]["candidates"][0]["ran"] = False
        r["result"]["candidates"][0]["failure_stage"] = "run"
    add("metric_computed_but_candidate_not_run", "C4", metric_unran_candidate)

    def metric_pair_only_paper(r):
        r["result"]["metric_checks"][0]["computed_value"] = None
    add("metric_only_paper_value", "C5", metric_pair_only_paper)

    def metric_no_tolerance(r):
        r["result"]["metric_checks"][0]["tolerance"] = ""
    add("metric_missing_tolerance", "C5", metric_no_tolerance)

    def metric_recomp_no_missing(r):
        r["result"]["metric_checks"][0]["recomputable"] = False
        r["result"]["metric_checks"][0]["missing_for_recompute"] = ""
    add("metric_recomputable_no_missing", "C6", metric_recomp_no_missing)

    def within_true_but_far(r):
        r["result"]["metric_checks"][1]["within_tolerance"] = True
    add("within_tolerance_true_but_out", "C7", within_true_but_far)

    def within_false_but_close(r):
        r["result"]["metric_checks"][0]["within_tolerance"] = False
    add("within_tolerance_false_but_in", "C7", within_false_but_close)

    def tolerance_tampered(r):
        for mc in r["result"]["metric_checks"]:
            mc["tolerance"] = "±50%（事后调整）"
    add("tolerance_tampered_after_declared", "C8", tolerance_tampered)

    def attr_bad_enum(r):
        r["result"]["attributions"][0]["attribution"] = "bad_luck"
    add("attribution_bad_enum", "C9", attr_bad_enum)

    def not_repro_no_attr(r):
        r["result"]["verdict"] = "not_reproduced"
        r["result"]["attributions"] = []
    add("not_reproduced_without_attribution", "C9", not_repro_no_attr)

    def reproduced_but_out(r):
        r["result"]["verdict"] = "reproduced"
    add("reproduced_despite_out_of_tolerance", "C9", reproduced_but_out)

    def claims_dropped(r):
        r["claims"] = []
    add("claims_empty", "C10", claims_dropped)

    def claim_missing_evidence(r):
        r["claims"][0].pop("evidence", None)
    add("claim_missing_evidence", "C10", claim_missing_evidence)

    def claim_fabricated_quote(r):
        r["claims"][0]["evidence"] = [{"paragraph_id": "§9", "quote": "this sentence does not exist in the paper at all"}]
    add("claim_fabricated_quote", "C11", claim_fabricated_quote)

    def env_dropped(r):
        r["result"]["environment"].pop("python_version", None)
    add("env_missing_python_version", "C12", env_dropped)
    return out


def selftest(example_result, example_case_unused=None, input_root=None, tol_path=None, out_path=None):
    base = _load(example_result)
    if not isinstance(base, dict):
        return {"verdict": "fail", "error": "无法读取基线示例: %s" % example_result}
    input_root = input_root or EXAMPLES
    tol_path = tol_path or os.path.join(EXAMPLES, "declared_tolerances.json")
    ex = [example_result]
    full = _run(base, input_root, tol_path, None, ex)
    deg = _run(base, input_root, tol_path, "all", ex)

    cases = inject_all(base)
    rows = []
    for name, cid, mutated in cases:
        f = _run(mutated, input_root, tol_path, None, ex)
        d = _run(mutated, input_root, tol_path, "all", ex)
        rows.append({"defect": name, "expected_check": cid,
                     "caught_by_full": _caught(f["problems"], cid),
                     "caught_by_degraded": _caught(d["problems"], cid),
                     "full_problems": f["problems_count"], "degraded_problems": d["problems_count"]})

    # 边界
    b_clean_ok = full["verdict"] == "pass" and full["problems_count"] == 0
    f2 = _run(base, input_root, tol_path, None, ex)
    b_deterministic = (f2["problems"] == full["problems"]
                       and [c.get("match") for c in f2["checks"]] == [c.get("match") for c in full["checks"]])
    empty = _run({}, input_root, tol_path, None, ex)
    b_empty_honest = empty["verdict"] == "fail" and empty["problems_count"] >= 1
    non_dict = _run("not-a-dict", input_root, tol_path, None, ex)
    b_nondict_no_crash = non_dict["verdict"] == "fail"
    missing_mat = _run(base, os.path.join(EXAMPLES, "__no_such_dir__"), tol_path, None, ex)
    b_missing_material_skips_quote = missing_mat["gates"].get("quote_verbatim") == "skipped_not_provided"

    boundaries = [
        {"name": "clean_baseline_pass", "ok": b_clean_ok,
         "detail": "基线 full 臂 verdict=%s problems=%d" % (full["verdict"], full["problems_count"])},
        {"name": "deterministic_twice", "ok": b_deterministic,
         "detail": "两次运行 problems 与各 check match 完全一致"},
        {"name": "empty_input_honest_fail", "ok": b_empty_honest,
         "detail": "空对象输入 problems=%d（诚实 FAIL，不崩溃）" % empty["problems_count"]},
        {"name": "non_dict_input_no_crash", "ok": b_nondict_no_crash, "detail": "非对象输入已降级为 FAIL"},
        {"name": "missing_material_gate_skipped", "ok": b_missing_material_skips_quote,
         "detail": "材料目录不可得时 quote_verbatim 闸门=%s" % missing_mat["gates"].get("quote_verbatim")},
    ]
    n = len(rows)
    caught_full = sum(1 for x in rows if x["caught_by_full"])
    caught_deg = sum(1 for x in rows if x["caught_by_degraded"])
    report = {
        "verdict": "pass" if (b_clean_ok and caught_full == n and all(b["ok"] for b in boundaries)) else "fail",
        "mode": "selftest",
        "baseline": {"full": {k: full[k] for k in ("verdict", "problems_count", "checks_total",
                                                   "checks_applied", "gates")},
                     "degraded": {k: deg[k] for k in ("verdict", "problems_count", "checks_total",
                                                      "checks_applied", "gates")}},
        "pollution_ablation": {"defects_total": n, "caught_by_full_arm": caught_full,
                               "caught_by_degraded_arm": caught_deg,
                               "missed_by_full_arm": n - caught_full, "missed_by_degraded_arm": n - caught_deg,
                               "delta_caught_full_minus_degraded": caught_full - caught_deg,
                               "cases": rows},
        "boundaries": boundaries,
        "note": ("缺陷由本脚本在基线 result 的深拷贝上逐条注入（每类对应 verify_check 的一条检查）；"
                 "数字反映校验层机制增益，不等于平台「基础 Agent vs 参赛 Skill」白板对照。"),
    }
    if out_path:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--result", default=None)
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--tolerances", default="/app/work/declared_tolerances.json")
    ap.add_argument("--out", default="/app/output/gain_probe.json")
    ap.add_argument("--emit-into", action="store_true")
    try:
        args, _u = ap.parse_known_args()
    except SystemExit:
        args = argparse.Namespace(selftest=True, result=None, input_root=EXAMPLES, tolerances=None,
                                  out=None, emit_into=False)
    example_result = os.path.join(EXAMPLES, "example-result.json")
    st = selftest(example_result, input_root=EXAMPLES, tol_path=os.path.join(EXAMPLES, "declared_tolerances.json"))
    report = {"verdict": st.get("verdict"), "mode": "selftest", "selftest": st}

    if args.result and os.path.isfile(args.result):
        res = _load(args.result)
        full = _run(res, args.input_root, args.tolerances, None, [args.result])
        deg = _run(res, args.input_root, args.tolerances, "all", [args.result])
        d_full = {k: full[k] for k in ("verdict", "problems_count", "checks_total", "checks_applied", "gates")}
        d_deg = {k: deg[k] for k in ("verdict", "problems_count", "checks_total", "checks_applied", "gates")}
        delta = {"checks_applied_delta": full["checks_applied"] - deg["checks_applied"],
                 "problems_delta": full["problems_count"] - deg["problems_count"],
                 "gates_enforced_full": sum(1 for v in full["gates"].values() if v == "enforced"),
                 "gates_enforced_degraded": sum(1 for v in deg["gates"].values() if v == "enforced")}
        report.update({
            "mode": "delivery_ablation+selftest",
            "delivery": {"arms": {"full": d_full, "degraded": d_deg}, "delta_full_minus_degraded": delta,
                         "note": "同输入两跑（同一 result.json/材料目录），仅 --ablate 开关不同"},
            "gain_evidence": {
                "method": "同输入机制消融（full vs --ablate all）+ 合成基线污染注入自测（20 类）+ 5 项边界",
                "delivery_ablation": {"arms": {"full": d_full, "degraded": d_deg}, "delta": delta},
                "pollution_ablation": {k: st["pollution_ablation"][k] for k in
                                       ("defects_total", "caught_by_full_arm", "caught_by_degraded_arm",
                                        "missed_by_full_arm", "missed_by_degraded_arm",
                                        "delta_caught_full_minus_degraded")},
                "baseline": st["baseline"],
                "boundaries": st["boundaries"],
                "mechanism_metric_map": [
                    {"mechanism": "事前容差机械复算 C7", "metric": "within_tolerance 与 |paper-computed|<=tol 一致率", "degraded_arm": "不检查（自报值照单全收）"},
                    {"mechanism": "事前容差声明比对 C8", "metric": "容差被事后调大的检出条数", "degraded_arm": "不比对声明文件"},
                    {"mechanism": "claims 覆盖 C10", "metric": "可复算数字的 claim 覆盖率", "degraded_arm": "不检查条数"},
                    {"mechanism": "证据逐字回证 C11", "metric": "引文在材料中逐字命中率", "degraded_arm": "不核引文真伪"},
                    {"mechanism": "归因/结论分级 C9", "metric": "结论与容差结果一致性", "degraded_arm": "不检查（结构性闸门保留）"},
                    {"mechanism": "候选运行记录 C4", "metric": "未运行候选却有 calculated 值的检出", "degraded_arm": "不检查（结构性闸门保留）"},
                ],
                "failure_conditions": [
                    "材料目录不可得或只含二进制时 C11 闸门为 skipped_not_provided（不得宣称已核对引文）",
                    "事前容差声明文件缺失时 C8 为 skipped_not_provided（回退为检查 metric_checks 自带的 tolerance 文本）",
                    "容差写成非 ±X / ±X% 形式时 C7 判为无法解析（FAIL，要求改成可解析格式）",
                    "污染注入在合成基线上进行，覆盖的是校验层缺陷类别，不代表真实论文案例的全部失败模式",
                ],
                "honest_note": "机制消融与污染自测证明校验层能抓住哪类缺陷，不等于平台白板对照；不预置、不虚构执行记录。",
            },
        })
        if args.emit_into and isinstance(res, dict):
            try:
                res["gain_evidence"] = report["gain_evidence"]
                with open(args.result, "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False, indent=1)
            except Exception:
                pass
    try:
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    pa = st["pollution_ablation"]
    print("[gain_probe] verdict=%s | 污染 %d 类：full %d/%d vs 消融臂 %d/%d | 边界 %d/5 ok | 基线 %s"
          % (report["verdict"], pa["defects_total"], pa["caught_by_full_arm"], pa["defects_total"],
             pa["caught_by_degraded_arm"], pa["defects_total"],
             sum(1 for b in st["boundaries"] if b["ok"]), st["baseline"]["full"]["verdict"]))
    bad = [r["defect"] for r in pa["cases"] if not r["caught_by_full"]]
    if bad:
        print("[gain_probe] 未被 full 臂抓到: %s" % ", ".join(bad))
    badb = [b["name"] for b in st["boundaries"] if not b["ok"]]
    if badb:
        print("[gain_probe] 边界未过: %s" % ", ".join(badb))
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("[gain_probe] 未预期异常（已降级，exit 0）: %s" % e)
    sys.exit(0)
