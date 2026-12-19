#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益证据探针（纯标准库，退出码恒 0）。

做两层「真跑出来的」对照，结果写入 <work>/gain_evidence.json 并可 --emit-into 回写 result.json：

A. 机制消融（同一份 result.json 跑两遍）
   - normal   ：np_audit 检查 C1–C16 全开 → 找出 problems
   - degraded : --ablate all（等价于没有校验层）→ 不检查
   - delta = normal 问题数 - degraded 问题数（校验层真实抓到的缺陷数）
B. 污染注入自测（18 类典型缺陷，每类独立副本）
   - 在已知 PASS 的基线结果副本上注入缺陷 → normal 必须命中对应检查编号；degraded 必须漏检
C. 边界
   - clean baseline：normal 应 PASS（0 problems）
   - 空/损坏 result：不崩溃、诚实 FAIL（空断言被 C2 抓到），退出码恒 0
   - 确定性：同一结果连续复核两次，problems 完全一致

诚实边界：这是「校验层开/关」的机制消融与污染反例对照，不等于平台「基础 Agent vs 参赛 Skill」
白板对照；平台对照由平台生成，本探针不代替、不冒充。
"""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def load_mod(name):
    path = os.path.join(HERE, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BASE_SOURCE = {
    "case_id": "probe-demo",
    "papers": [{"source_id": "S1", "title": "Synthetic Probe Paper", "doi": "10.0000/probe.1",
                "authors": ["A. Author"], "year": "2026"}],
    "paragraphs": [
        {"pid": "S1-P001", "source_id": "S1", "paragraph_id": "p1", "page": "1", "section": "Results",
         "text": "Treatment X reduced tumour volume in mice by 30% (p = 0.01)."},
        {"pid": "S1-P002", "source_id": "S1", "paragraph_id": "p2", "page": "2", "section": "Results",
         "text": "Treatment X may improve survival in mice."},
    ],
}


def base_result():
    return {
        "case_id": "probe-demo", "status": "success", "contract_fields": [],
        "result": {
            "source_paper": {"source_id": "S1", "title": "Synthetic Probe Paper", "doi_or_identifier": "10.0000/probe.1",
                             "n_paragraphs": 2, "n_papers": 1},
            "assertions": [
                {"id": "NP001", "statement": "Treatment X reduced tumour volume in mice by 30% (p = 0.01)",
                 "subject": "Treatment X", "predicate": "npex:decreases", "object": "tumour volume",
                 "qualifiers": ["in mice"], "kinds": ["numeric"], "falsifiable": True,
                 "assertion_strength": "definitive", "hedging_markers": ["none"],
                 "numeric_items": ["30%", "p = 0.01"],
                 "evidence_quote": "Treatment X reduced tumour volume in mice by 30% (p = 0.01).",
                 "evidence_location": {"page": "1", "page_basis": "paper", "section": "Results",
                                       "paragraph": 1, "sentence": 1, "figure": ""},
                 "evidence_type": "direct", "inference_note": "",
                 "confidence_basis": "verbatim numeric result in Results p1 with p value",
                 "support": "supported", "source_id": "S1", "verification": "pass", "drop_reason": ""},
                {"id": "NP002", "statement": "Treatment X may improve survival in mice",
                 "subject": "Treatment X", "predicate": "npex:increases", "object": "survival",
                 "qualifiers": ["in mice"], "kinds": [], "falsifiable": True,
                 "assertion_strength": "suggestive", "hedging_markers": ["may"],
                 "numeric_items": [],
                 "evidence_quote": "Treatment X may improve survival in mice.",
                 "evidence_location": {"page": "2", "page_basis": "paper", "section": "Results",
                                       "paragraph": 2, "sentence": 1, "figure": ""},
                 "evidence_type": "direct", "inference_note": "",
                 "confidence_basis": "hedged statement; strength kept suggestive",
                 "support": "supported", "source_id": "S1", "verification": "pass", "drop_reason": ""},
                {"id": "NP003", "statement": "Treatment X increases body temperature in mice",
                 "subject": "Treatment X", "predicate": "npex:increases", "object": "body temperature",
                 "qualifiers": ["in mice"], "kinds": [], "falsifiable": True,
                 "assertion_strength": "suggestive", "hedging_markers": ["none"], "numeric_items": [],
                 "evidence_quote": "", "evidence_location": {}, "evidence_type": "direct",
                 "inference_note": "", "confidence_basis": "no supporting quote in indexed paragraphs",
                 "support": "unsupported", "source_id": "S1", "verification": "pass",
                 "drop_reason": "no supporting quote in source"},
            ],
            "statistics": {"candidates_extracted": 3, "n_supported": 2, "n_partial": 0,
                           "n_unsupported": 1, "nanopub_count": 2},
        },
        "evidence": [], "uncertainties": [{"id": "NP003", "reason": "no supporting quote in source"}],
        "unreported": [], "conflicts": [], "limitations": [], "relation_map": [], "change_record": [],
    }


def export_case(pdir, result, source):
    work = os.path.join(pdir, "work")
    out = os.path.join(pdir, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    json.dump(source, open(os.path.join(work, "source.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(result, open(os.path.join(out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
    subprocess.run([sys.executable, os.path.join(HERE, "np_export.py"), "--work", work, "--out-dir", out,
                    "--result", os.path.join(out, "result.json")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return work, out


def load_case(pdir):
    result = json.load(open(os.path.join(pdir, "out", "result.json"), encoding="utf-8"))
    source = json.load(open(os.path.join(pdir, "work", "source.json"), encoding="utf-8"))
    return result, source


def apply_mutation(pdir, mut):
    """mut(result, source, pdir) 就地改；返回期望命中的检查编号列表。"""
    result, source = load_case(pdir)
    exp = mut(result, source, pdir)
    if exp is False:
        return []  # 文件级修改已完成
    json.dump(result, open(os.path.join(pdir, "out", "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return exp or []


# ---- 18 类污染 ----
def m_drop_case_id(r, s, p):
    r["case_id"] = ""; return ["C1"]
def m_drop_contract(r, s, p):
    r["contract_fields"] = ["required_field_x"]; return ["C1"]
def m_empty_assertions(r, s, p):
    r["result"]["assertions"] = []; return ["C2"]
def m_drop_subject(r, s, p):
    r["result"]["assertions"][0]["subject"] = ""; return ["C3"]
def m_drop_quote(r, s, p):
    r["result"]["assertions"][0]["evidence_quote"] = ""; return ["C5", "C13"]
def m_fake_quote(r, s, p):
    r["result"]["assertions"][0]["evidence_quote"] = "Treatment X eliminated tumour volume completely."; return ["C5"]
def m_drop_location(r, s, p):
    r["result"]["assertions"][0]["evidence_location"] = {}; return ["C6"]
def m_page_no_basis(r, s, p):
    r["result"]["assertions"][0]["evidence_location"].pop("page_basis", None); return ["C6"]
def m_hedge_drop(r, s, p):
    a = r["result"]["assertions"][1]; a["statement"] = "Treatment X improves survival in mice"
    a["assertion_strength"] = "definitive"; a["hedging_markers"] = ["none"]; return ["C7"]
def m_causal_upgrade(r, s, p):
    a = r["result"]["assertions"][1]; a["predicate"] = "npex:causes"; return ["C7", "C13"]
def m_compound(r, s, p):
    a = r["result"]["assertions"][0]; a["statement"] = a["statement"] + ". Treatment X was well tolerated."; return ["C8"]
def m_uncontrolled_pred(r, s, p):
    r["result"]["assertions"][0]["predicate"] = "npex:magic_relation"; return ["C9", "C13"]
def m_no_confidence(r, s, p):
    r["result"]["assertions"][0]["confidence_basis"] = ""; return ["C10"]
def m_dup_id(r, s, p):
    r["result"]["assertions"][1]["id"] = "NP001"; return ["C11", "C13"]
def m_unknown_source(r, s, p):
    r["result"]["assertions"][0]["source_id"] = "S999"; return ["C11"]
def m_trig_missing(r, s, p):
    os.remove(os.path.join(p, "out", "nanopubs.trig")); return ["C12"]
def m_trig_broken(r, s, p):
    fp = os.path.join(p, "out", "nanopubs.trig")
    t = open(fp, encoding="utf-8").read().replace("np:hasAssertion", "np:hasNothing", 1)
    open(fp, "w", encoding="utf-8").write(t); return ["C12"]
def m_table_missing(r, s, p):
    os.remove(os.path.join(p, "out", "assertion-source-table.md")); return ["C14"]
def m_unsup_unregistered(r, s, p):
    r["uncertainties"] = []; return ["C15"]
def m_unsup_leak(r, s, p):
    a = r["result"]["assertions"][2]; a["support"] = "supported"
    a["evidence_quote"] = "Treatment X increases body temperature in mice."
    a["evidence_location"] = {"page": "1", "page_basis": "paper", "paragraph": 1, "sentence": 1}
    a["confidence_basis"] = "claimed"; return ["C5"]
def m_stats_mismatch(r, s, p):
    r["result"]["statistics"]["n_supported"] = 99; return ["C16"]
def m_overclaim(r, s, p):
    r["result"]["assertions"][0]["confidence_basis"] = ""; r["status"] = "success"; return ["C10", "C15"]

POLLUTIONS = [
    ("drop_case_id", m_drop_case_id), ("drop_contract_field", m_drop_contract),
    ("empty_assertions", m_empty_assertions), ("drop_subject", m_drop_subject),
    ("drop_quote", m_drop_quote), ("fake_quote", m_fake_quote),
    ("drop_location", m_drop_location), ("page_without_basis", m_page_no_basis),
    ("hedge_drop", m_hedge_drop), ("causal_upgrade", m_causal_upgrade),
    ("compound_blob", m_compound), ("uncontrolled_predicate", m_uncontrolled_pred),
    ("missing_confidence_basis", m_no_confidence), ("duplicate_id", m_dup_id),
    ("unknown_source_id", m_unknown_source), ("trig_missing", m_trig_missing),
    ("trig_head_broken", m_trig_broken), ("table_missing", m_table_missing),
    ("unsupported_unregistered", m_unsup_unregistered), ("unsupported_quote_leak", m_unsup_leak),
    ("stats_mismatch", m_stats_mismatch), ("status_overclaim", m_overclaim),
]


def run_probe(result_path, work_dir, emit):
    audit = load_mod("np_audit")
    os.makedirs(work_dir, exist_ok=True)
    tmp_root = tempfile.mkdtemp(prefix="npgain_")
    try:
        base_dir = os.path.join(tmp_root, "base")
        export_case(base_dir, base_result(), copy.deepcopy(BASE_SOURCE))
        b_res, b_src = load_case(base_dir)
        b_out = os.path.join(base_dir, "out")
        clean = audit.run_checks(b_res, b_src, b_out)
        clean2 = audit.run_checks(b_res, b_src, b_out)
        # 基线应 PASS
        baseline_ok = (clean["verdict"] == "PASS")
        determinism_ok = (clean["problems"] == clean2["problems"] and clean["verdict"] == clean2["verdict"])

        # A. 机制消融：对真实输入 result.json 正常 vs 退化
        real = {}
        try:
            if os.path.isfile(result_path):
                real = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            real = {}
        real_src = {}
        try:
            sp = os.path.join(work_dir, "source.json")
            if os.path.isfile(sp):
                real_src = json.load(open(sp, encoding="utf-8"))
        except Exception:
            real_src = {}
        real_out = os.path.dirname(os.path.abspath(result_path))
        r_normal = audit.run_checks(real, real_src, real_out) if real else {"problems": ["C2:empty_assertions"], "verdict": "FAIL", "checks_run": audit.CHECKS}
        r_degraded = audit.run_checks(real, real_src, real_out, ablated=set(audit.CHECKS)) if real else {"problems": [], "verdict": "PASS", "checks_run": []}
        delta = len(r_normal.get("problems", [])) - len(r_degraded.get("problems", []))

        # B. 污染注入
        detail = {}
        caught = missed_by_degraded = 0
        for name, mut in POLLUTIONS:
            pdir = os.path.join(tmp_root, name)
            shutil.copytree(base_dir, pdir)
            expected = apply_mutation(pdir, mut)
            pr, ps = load_case(pdir)
            pout = os.path.join(pdir, "out")
            nrm = audit.run_checks(pr, ps, pout)
            deg = audit.run_checks(pr, ps, pout, ablated=set(audit.CHECKS))
            codes = [x.split(":", 1)[0] for x in nrm.get("problems", [])]
            hit = all(any(c == e for c in codes) for e in expected) if expected else False
            if hit:
                caught += 1
            if not deg.get("problems"):
                missed_by_degraded += 1
            detail[name] = {"expected_codes": expected, "normal_codes": sorted(set(codes)),
                            "normal_problems": len(nrm.get("problems", [])),
                            "degraded_problems": len(deg.get("problems", [])),
                            "caught_by_normal": bool(hit),
                            "missed_by_degraded": not deg.get("problems")}

        # C. 空输入边界
        try:
            empty = audit.run_checks({}, {"paragraphs": [], "papers": []}, os.path.join(tmp_root, "noout"))
            empty_ok = (empty["verdict"] == "FAIL" and any(x.startswith("C1:") for x in empty["problems"])
                        and any(x.startswith("C2:") for x in empty["problems"]))
        except Exception:
            empty_ok = False

        gain = {
            "method": "mechanism ablation (np_audit C1-C16 on vs --ablate all) + pollution-injection selftest",
            "A_mechanism_ablation_on_input": {
                "normal_problems": len(r_normal.get("problems", [])),
                "degraded_problems": len(r_degraded.get("problems", [])),
                "delta_caught_by_verifier": delta,
                "normal_verdict": r_normal.get("verdict"),
                "checks_run_normal": r_normal.get("checks_run", []),
            },
            "B_pollution_injection": {"total": len(POLLUTIONS), "caught_by_normal": caught,
                                      "missed_by_degraded": missed_by_degraded, "detail": detail},
            "C_boundaries": {"clean_baseline_passes": baseline_ok, "deterministic_two_runs": determinism_ok,
                             "empty_input_fails_honestly_no_crash": empty_ok},
            "honest_boundary": "机制消融与污染反例对照（校验层开/关），不等于平台基础 Agent vs 参赛 Skill 白板对照；平台对照由平台生成。",
        }
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    with open(os.path.join(work_dir, "gain_evidence.json"), "w", encoding="utf-8") as f:
        json.dump(gain, f, ensure_ascii=False, indent=1)
    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
            r.setdefault("result", {})
            r["result"]["gain_evidence"] = {
                "mechanism_ablation": gain["A_mechanism_ablation_on_input"],
                "pollution_injection": {"total": gain["B_pollution_injection"]["total"],
                                        "caught_by_normal": gain["B_pollution_injection"]["caught_by_normal"],
                                        "missed_by_degraded": gain["B_pollution_injection"]["missed_by_degraded"]},
                "boundaries": gain["C_boundaries"],
                "honest_boundary": gain["honest_boundary"],
                "detail_file": os.path.join(work_dir, "gain_evidence.json"),
            }
            cr = r.get("change_record") if isinstance(r.get("change_record"), list) else []
            cr.append({"step": "S5", "action": "gain_probe", "detail": "delta=%d pollution=%d/%d" % (
                delta, caught, len(POLLUTIONS))})
            r["change_record"] = cr
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
    print(json.dumps({"ok": True, "delta_caught_by_verifier": delta,
                      "pollution_caught_by_normal": caught, "pollution_total": len(POLLUTIONS),
                      "missed_by_degraded": missed_by_degraded,
                      "clean_baseline_passes": baseline_ok, "deterministic": determinism_ok,
                      "empty_input_fails_honestly": empty_ok}, ensure_ascii=False))
    return gain


def main():
    args = sys.argv[1:]
    result_path, work_dir, emit = "/app/output/result.json", "/app/work", False
    i = 0
    while i < len(args):
        if args[i] == "--result" and i + 1 < len(args):
            result_path = args[i + 1]; i += 2
        elif args[i] == "--work-dir" and i + 1 < len(args):
            work_dir = args[i + 1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1
    run_probe(result_path, work_dir, emit)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()[-800:]}, ensure_ascii=False))
        sys.exit(0)
