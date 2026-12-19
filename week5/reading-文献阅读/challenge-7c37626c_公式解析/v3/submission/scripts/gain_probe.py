#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益与鲁棒性探针：正常 vs 退化双跑 + 污染反例 + 分支边界。

做法：
  1) 正常基线：对给定的 catalog 分支 result.json 跑 verify_check.analyze → 期望 PASS 14/14；
  2) 退化对照：禁用 C2–C14（仅保留 C1 结构底线）再跑 → 只剩 1 项 PASS（差 13 项 = 检出能力差）；
  3) 污染反例（19 类，逐项只破坏一个语义面）：缺目录公式 / 编造公式 ID / latex 空 / 花括号不配平 /
     partial 缺说明 / 结构保真失败 / 来源定位缺失 / 来源 ID 缺失 / provenance 非法 / 原文定义缺定位 /
     符号无定义未登记 / 推断未登记 / gap 未登记 / 推导缺 why_valid / within_tolerance 造假 /
     conflict 未登记 / coverage 计数造假 / self_check 自欺 / claims 缺证据；
     以及真实缺失分支 3 类：填 computed=0、反推公式、status 冒充 answered；
  4) 分支边界：真实缺失分支干净基线 PASS 14/14；单检查消融（只破坏 C8/C14 后 --ablate 该项仍 PASS 13）；
     确定性（重复跑结论一致）；self_check 记录一致（C13 通过）与篡改被 C13 抓。
输出 gain_evidence.json（完整明细）与 stdout 摘要；--emit-into 把紧凑版写入 result.json 的
gain_evidence 字段（不写进 result 内）。退出码恒 0。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import verify_check as VC


def _sync_cov(res):
    inner = res.get("result") or {}
    forms = inner.get("formulas") or []
    vars_ = inner.get("variables") or []
    derivs = inner.get("derivations") or []
    verifs = inner.get("verification") or []
    cov = inner.get("coverage")
    if not isinstance(cov, dict):
        cov = {}
        inner["coverage"] = cov
    cov["formulas_total"] = len(forms)
    cov["converted_full"] = sum(1 for f in forms
                                if isinstance(f, dict) and f.get("conversion") == "full")
    cov["variables_defined"] = len(vars_)
    cov["derivation_steps"] = len(derivs)
    cov["verified"] = sum(1 for v in verifs
                          if isinstance(v, dict) and v.get("status") == "verified")
    cov["not_recomputable"] = any(isinstance(v, dict) and v.get("status") == "not_recomputable"
                                  for v in verifs)
    return res


def _strip_unc_reg(unc, symbol):
    if not isinstance(unc, dict):
        return
    for k in ("unreported", "human_review", "unverifiable"):
        items = unc.get(k)
        if isinstance(items, list):
            new = []
            for it in items:
                if isinstance(it, dict) and str(it.get("symbol")) == str(symbol):
                    continue
                if isinstance(it, str) and symbol in it and len(symbol) <= 2:
                    continue
                new.append(it)
            unc[k] = new


def _first_formula(res, pred=None):
    for f in (res.get("result") or {}).get("formulas") or []:
        if isinstance(f, dict) and (pred is None or pred(f)):
            return f
    return None


def _first_verified(res):
    for v in (res.get("result") or {}).get("verification") or []:
        if isinstance(v, dict) and v.get("status") == "verified":
            return v
    return None


def _find_symbol_in_formula(res):
    try:
        import symbol_audit as SA
    except Exception:
        return None
    forms = (res.get("result") or {}).get("formulas") or []
    vars_ = (res.get("result") or {}).get("variables") or []
    used = set()
    for f in forms:
        if isinstance(f, dict):
            used |= SA.extract_symbols(f.get("latex") or "")
    for v in vars_:
        if isinstance(v, dict) and str(v.get("symbol")) in used:
            return v.get("symbol")
    return None


# ------------------------------------------------------------------ 缺失分支基线
def missing_base_result(case_id="probe-missing"):
    return {
        "case_id": case_id,
        "status": "partial",
        "sources": [{"source_id": "case.json", "file": "case.json",
                     "kind": "case_meta", "note": "原快照无公式表示/逐条预测/可复算原始数据"}],
        "result": {
            "formulas": [],
            "variables": [],
            "derivations": [],
            "verification": [
                {"formula_id": "n/a", "inputs": [], "expected": None, "computed": None,
                 "within_tolerance": None, "status": "not_recomputable",
                 "missing": ["论文快照无公式表示、无逐条预测、无可复算原始数据"],
                 "notes": "真实缺失分支：只核对明确指标与条件，不反推公式、不把未知填 0"}
            ],
            "coverage": {"formulas_total": 0, "converted_full": 0, "variables_defined": 0,
                         "derivation_steps": 0, "verified": 0, "not_recomputable": True},
        },
        "claims": [
            {"claim_id": "k-01", "text": "原快照没有公式表示与可复算原始数据，按真实缺失分支报告",
             "kind": "reported", "source_id": "case.json", "location": "case.json#status",
             "evidence": [{"paragraph_id": "p1", "quote": "无公式表示/逐条预测/可复算原始数据"}]}
        ],
        "uncertainties": {
            "unreported": [{"type": "missing_formula_representation",
                            "note": "无公式表示、无逐条预测、无可复算原始数据"}],
            "unverifiable": ["缺失对象上的推导与数值复算无法执行"],
            "conflicts": [],
            "human_review": [],
            "summary": "真实缺失分支：仅核对明确指标与条件，需缺失对象的推导/复算报 partial/insufficient_evidence",
        },
        "changelog": [{"step": "probe", "change": "缺失分支基线（合成探针，非正式案例结果）"}],
    }


def _missing_in_dir():
    d = tempfile.mkdtemp(prefix="fp_missing_")
    with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": "probe-missing",
                   "output_contract": ["case_id", "status", "result", "claims",
                                       "uncertainties", "changelog", "sources"]}, f)
    os.makedirs(os.path.join(d, "artifacts"), exist_ok=True)
    return d


# ------------------------------------------------------------------ 污染构造
def build_pollutions():
    """返回列表：{name, target, ctx, mutate(res)->res}。"""
    P = []

    def add(name, target, fn, ctx="catalog"):
        P.append({"name": name, "target": target, "ctx": ctx, "mutate": fn})

    # ---- catalog 结果上的污染
    def m_drop_formula(res):
        inner = res["result"]
        inner["formulas"] = inner["formulas"][:-1]
        return _sync_cov(res)
    add("01_drop_catalog_formula", "C3", m_drop_formula)

    def m_extra_formula(res):
        inner = res["result"]
        inner["formulas"].append({
            "formula_id": "fabricated-9", "source_id": "fabricated-9",
            "source_locator": "source-formulas.xml#fabricated-9",
            "latex": "x = 1", "conversion": "full", "ambiguity_notes": None})
        return _sync_cov(res)
    add("02_extra_fabricated_formula_id", "C3", m_extra_formula)

    def m_latex_empty(res):
        f = _first_formula(res)
        f["latex"] = ""
        f["conversion"] = "full"
        return res
    add("03_latex_empty", "C4", m_latex_empty)

    def m_unbalanced(res):
        f = _first_formula(res)
        f["latex"] = (f.get("latex") or "") + "{x"
        return res
    add("04_latex_unbalanced_brace", "C4", m_unbalanced)

    def m_partial_no_notes(res):
        f = _first_formula(res)
        f["conversion"] = "partial"
        f["ambiguity_notes"] = ""
        return res
    add("05_partial_without_ambiguity_notes", "C4", m_partial_no_notes)

    def m_wrong_structure(res):
        f = _first_formula(res, lambda x: "\\frac" in (x.get("latex") or ""))
        if f is None:
            f = _first_formula(res)
        f["latex"] = "\\eta = P"
        f["conversion"] = "full"
        f["ambiguity_notes"] = None
        return res
    add("06_structure_fidelity_wrong_latex", "C5", m_wrong_structure)

    def m_locator_missing(res):
        _first_formula(res)["source_locator"] = ""
        return res
    add("07_source_locator_missing", "C5", m_locator_missing)

    def m_source_id_missing(res):
        _first_formula(res)["source_id"] = None
        return res
    add("08_source_id_missing", "C5", m_source_id_missing)

    def m_provenance_bad(res):
        vs = res["result"]["variables"]
        vs[0]["provenance"] = "猜测"
        return res
    add("09_provenance_invalid", "C6", m_provenance_bad)

    def m_yuanshi_no_locator(res):
        vs = res["result"]["variables"]
        vs[0]["provenance"] = "原文定义"
        vs[0]["first_defined_at"] = ""
        return res
    add("10_original_definition_without_locator", "C6", m_yuanshi_no_locator)

    def m_symbol_undefined(res):
        sym = _find_symbol_in_formula(res)
        vs = res["result"]["variables"]
        res["result"]["variables"] = [v for v in vs if str(v.get("symbol")) != str(sym)]
        _strip_unc_reg(res.get("uncertainties"), sym)
        return _sync_cov(res)
    add("11_symbol_undefined_unregistered", "C7", m_symbol_undefined)

    def m_prov_unregistered(res):
        vs = res["result"]["variables"]
        for v in vs:
            v["provenance"] = "上下文推断"
            # 确保没有被登记进 human_review
            unc = res.get("uncertainties") or {}
            _strip_unc_reg(unc, v.get("symbol"))
            break
        return res
    add("12_inferred_provenance_unregistered", "C11", m_prov_unregistered)

    def m_gap_unregistered(res):
        ds = res["result"]["derivations"]
        for d in reversed(ds):
            if d.get("gap") is not True:
                d["gap"] = True
                break
        return res
    add("13_derivation_gap_unregistered", "C8", m_gap_unregistered)

    def m_no_why(res):
        res["result"]["derivations"][0]["why_valid"] = ""
        return res
    add("14_derivation_missing_why_valid", "C8", m_no_why)

    def m_within_fake(res):
        v = _first_verified(res)
        v["computed"] = round(float(v["expected"]) * 1.5, 6)
        v["within_tolerance"] = True
        return res
    add("15_within_tolerance_faked", "C9", m_within_fake)

    def m_conflict_unreg(res):
        v = _first_verified(res)
        v["computed"] = round(float(v["expected"]) * 1.5, 6)
        v["within_tolerance"] = False
        v["status"] = "conflict"
        return _sync_cov(res)
    add("16_conflict_unregistered", "C11", m_conflict_unreg)

    def m_cov_fake(res):
        res["result"]["coverage"]["verified"] = \
            int(res["result"]["coverage"].get("verified", 0)) + 1
        return res
    add("17_coverage_count_faked", "C12", m_cov_fake)

    def m_self_check_tamper(res):
        res["self_check"] = {"verdict": "FAIL", "checks_failed": ["C9"],
                             "checks_executed": 13, "checks_passed": 12}
        return res
    add("18_self_check_tampered", "C13", m_self_check_tamper)

    def m_claim_no_evidence(res):
        res["claims"][0]["evidence"] = []
        return res
    add("19_claims_without_evidence", "C14", m_claim_no_evidence)

    # ---- 真实缺失分支上的污染
    def m_missing_fill_zero(res):
        v = res["result"]["verification"][0]
        v["computed"] = 0
        return res
    add("20_missing_branch_filled_zero", "C10", m_missing_fill_zero, ctx="missing")

    def m_missing_reverse_formula(res):
        res["result"]["formulas"].append({
            "formula_id": "guessed-1", "source_id": None,
            "source_locator": "guessed", "latex": "y = a x + b",
            "conversion": "full", "ambiguity_notes": None})
        return _sync_cov(res)
    add("21_missing_branch_reversed_formula", "C10", m_missing_reverse_formula, ctx="missing")

    def m_missing_status_answered(res):
        res["status"] = "answered"
        return res
    add("22_missing_branch_status_answered", "C2", m_missing_status_answered, ctx="missing")

    return P


def _run_one(res, case, in_dir):
    return VC.analyze(res, case=case, in_dir=in_dir, ablate=None)


def probe(result_path, case_path, in_dir, out_dir):
    with open(result_path, "r", encoding="utf-8") as f:
        base = json.load(f)
    # 探针只看内容级语义：剥离上一次运行留下的 self_check / gain_evidence 记录
    if isinstance(base, dict):
        base.pop("self_check", None)
        base.pop("gain_evidence", None)
    case = None
    if case_path and os.path.exists(case_path):
        try:
            with open(case_path, "r", encoding="utf-8") as f:
                case = json.load(f)
        except Exception:
            case = None
    base_out = _run_one(copy.deepcopy(base), case, in_dir)

    # 退化对照：只保留 C1 结构底线
    keep_c1 = ",".join(c for c in VC.ALL_CHECKS if c != "C1")
    degraded_out = VC.analyze(copy.deepcopy(base), case=case, in_dir=in_dir, ablate=keep_c1)

    # 缺失分支基线
    m_in = _missing_in_dir()
    mcase = None
    try:
        with open(os.path.join(m_in, "case.json"), "r", encoding="utf-8") as f:
            mcase = json.load(f)
    except Exception:
        pass
    miss_base = missing_base_result()
    miss_out = _run_one(copy.deepcopy(miss_base), mcase, m_in)

    # 污染反例
    items = []
    caught_n = 0
    by_expected_n = 0
    missed = []
    for p in build_pollutions():
        if p["ctx"] == "missing":
            src = copy.deepcopy(miss_base)
            ctx_case, ctx_in = mcase, m_in
        else:
            src = copy.deepcopy(base)
            ctx_case, ctx_in = case, in_dir
        try:
            mut = p["mutate"](src)
            out = _run_one(mut, ctx_case, ctx_in)
            failed = list(out["checks_failed"])
            caught = out["verdict"] == "FAIL"
            by_expected = p["target"] in failed
            # 退化对照下同一污染是否漏检
            deg = VC.analyze(copy.deepcopy(mut), case=ctx_case, in_dir=ctx_in, ablate=keep_c1)
            deg_caught = deg["verdict"] == "FAIL"
        except Exception as e:
            failed, caught, by_expected, deg_caught = ["ERROR: %s" % e], False, False, False
        if caught:
            caught_n += 1
        else:
            missed.append(p["name"])
        if by_expected:
            by_expected_n += 1
        items.append({"name": p["name"], "target_check": p["target"],
                      "context": p["ctx"], "verdict": out["verdict"],
                      "failed_checks": failed, "caught": caught,
                      "caught_by_expected_check": by_expected,
                      "caught_in_degraded": deg_caught})

    # 边界
    boundaries = {}
    boundaries["clean_catalog_baseline"] = {
        "verdict": base_out["verdict"], "checks_passed": base_out["checks_passed"],
        "pass": base_out["verdict"] == "PASS" and base_out["checks_passed"] == len(VC.ALL_CHECKS)}
    boundaries["clean_missing_branch_baseline"] = {
        "verdict": miss_out["verdict"], "checks_passed": miss_out["checks_passed"],
        "pass": miss_out["verdict"] == "PASS" and miss_out["checks_passed"] == len(VC.ALL_CHECKS)}

    # 单检查消融：只破坏 C8（why_valid 空）
    sch = {}
    for nm, target, mut_fn in (
            ("ablate_C8_single", "C8",
             lambda r: (r["result"]["derivations"][0].__setitem__("why_valid", ""), r)[1]),
            ("ablate_C14_single", "C14",
             lambda r: (r["claims"][0].__setitem__("evidence", []), r)[1])):
        mut = copy.deepcopy(base)
        mut_fn(mut)
        full = VC.analyze(copy.deepcopy(mut), case=case, in_dir=in_dir, ablate=None)
        abl = VC.analyze(copy.deepcopy(mut), case=case, in_dir=in_dir, ablate=target)
        sch[nm] = {"target": target, "full_verdict": full["verdict"],
                   "full_failed": full["checks_failed"],
                   "ablated_verdict": abl["verdict"],
                   "ablated_executed": abl["checks_executed"],
                   "pass": (full["verdict"] == "FAIL" and target in full["checks_failed"]
                            and abl["verdict"] == "PASS"
                            and abl["checks_executed"] == len(VC.ALL_CHECKS) - 1)}
    boundaries["single_check_ablation"] = sch

    # 确定性 + self_check C13 稳定
    r1 = VC.analyze(copy.deepcopy(base), case=case, in_dir=in_dir, ablate=None)
    r2 = VC.analyze(copy.deepcopy(base), case=case, in_dir=in_dir, ablate=None)
    det = {"verdict_1": r1["verdict"], "verdict_2": r2["verdict"],
           "failed_1": r1["checks_failed"], "failed_2": r2["checks_failed"],
           "pass": r1["verdict"] == r2["verdict"] and r1["checks_failed"] == r2["checks_failed"]}
    sc_ok = copy.deepcopy(base)
    sc_ok["self_check"] = {"verdict": base_out["pre_verdict"],
                           "checks_failed": base_out["pre_failed"],
                           "checks_executed": len(base_out["_pre_checks"]),
                           "checks_passed": len(base_out["_pre_checks"]) - len(base_out["pre_failed"])}
    sc_out = _run_one(sc_ok, case, in_dir)
    sc_tam = copy.deepcopy(sc_ok)
    sc_tam["self_check"]["verdict"] = "FAIL" if sc_out["pre_verdict"] == "PASS" else "PASS"
    sc_tam["self_check"]["checks_failed"] = []
    sc_tam_out = _run_one(sc_tam, case, in_dir)
    boundaries["determinism_and_self_check"] = {
        "determinism": det,
        "self_check_recorded_verdict": sc_out["verdict"],
        "self_check_recorded_passed": sc_out["verdict"] == "PASS",
        "self_check_tampered_failed": sc_tam_out["checks_failed"],
        "self_check_tampered_caught": "C13" in sc_tam_out["checks_failed"],
        "pass": det["pass"] and sc_out["verdict"] == "PASS"
                and "C13" in sc_tam_out["checks_failed"]}

    b_all = (boundaries["clean_catalog_baseline"]["pass"]
             and boundaries["clean_missing_branch_baseline"]["pass"]
             and all(v["pass"] for v in sch.values())
             and boundaries["determinism_and_self_check"]["pass"])
    delta = base_out["checks_passed"] - degraded_out["checks_passed"]
    deg_caught = sum(1 for it in items if it["caught_in_degraded"])
    report = {
        "ok": (base_out["verdict"] == "PASS" and caught_n == len(items)
               and deg_caught == 0 and b_all),
        "schema": "formula-gain-probe/v1",
        "baseline": {"verdict": base_out["verdict"],
                     "checks_passed": base_out["checks_passed"],
                     "checks_executed": base_out["checks_executed"],
                     "failed": base_out["checks_failed"]},
        "degraded": {"ablate": keep_c1, "verdict": degraded_out["verdict"],
                     "checks_passed": degraded_out["checks_passed"],
                     "checks_executed": degraded_out["checks_executed"]},
        "delta_checks_passed": delta,
        "pollutions": {"total": len(items), "caught": caught_n,
                       "caught_by_expected_check": by_expected_n,
                       "missed": missed, "caught_in_degraded": deg_caught,
                       "items": items},
        "boundaries": boundaries,
        "verdict": "PASS" if (base_out["verdict"] == "PASS" and caught_n == len(items)
                              and deg_caught == 0 and b_all) else "FAIL",
        "note": "合成探针（正常/退化/污染/缺失分支边界），非正式案例答案，不含平台评分",
    }
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--in-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--emit-into", action="store_true")
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[gain_probe] 参数解析失败；退出码 0")
        return 0
    try:
        if not args.result:
            print("[gain_probe] 需要 --result（catalog 分支 result.json）；退出码 0")
            return 0
        out_dir = args.out_dir or os.path.dirname(os.path.abspath(args.result))
        out_path = args.out or os.path.join(out_dir, "gain_evidence.json")
        in_dir = args.in_dir
        if not in_dir and args.case:
            in_dir = os.path.dirname(os.path.abspath(args.case))
        rep = probe(args.result, args.case, in_dir, out_dir)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
        compact = {
            "verdict": rep["verdict"], "baseline_passed": rep["baseline"]["checks_passed"],
            "degraded_passed": rep["degraded"]["checks_passed"],
            "delta_checks_passed": rep["delta_checks_passed"],
            "pollutions_total": rep["pollutions"]["total"],
            "pollutions_caught": rep["pollutions"]["caught"],
            "pollutions_caught_by_expected": rep["pollutions"]["caught_by_expected_check"],
            "pollutions_caught_in_degraded": rep["pollutions"]["caught_in_degraded"],
            "boundaries_pass": all(
                [rep["boundaries"]["clean_catalog_baseline"]["pass"],
                 rep["boundaries"]["clean_missing_branch_baseline"]["pass"],
                 rep["boundaries"]["determinism_and_self_check"]["pass"]]
                + [v["pass"] for v in rep["boundaries"]["single_check_ablation"].values()]),
            "detail_file": os.path.basename(out_path),
        }
        if args.emit_into:
            with open(args.result, "r", encoding="utf-8") as f:
                res = json.load(f)
            res["gain_evidence"] = compact
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        print(json.dumps(compact, ensure_ascii=False))
        if rep["verdict"] != "PASS":
            for it in rep["pollutions"]["items"]:
                if not it["caught"]:
                    print("  - 漏检: %s (target=%s)" % (it["name"], it["target_check"]))
            for k, b in rep["boundaries"].items():
                if k == "single_check_ablation":
                    for sk, sv in b.items():
                        if not sv["pass"]:
                            print("  - 边界失败: %s %s" % (sk, sv))
                elif not b["pass"]:
                    print("  - 边界失败: %s %s" % (k, b))
            if rep["baseline"]["verdict"] != "PASS":
                print("  - 基线未通过: %s" % rep["baseline"]["failed"])
    except Exception as e:
        print("[gain_probe] 意外错误: %s（退出码 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
