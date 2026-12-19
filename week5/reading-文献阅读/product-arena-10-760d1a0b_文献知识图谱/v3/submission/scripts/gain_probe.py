#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益证据探针（纯标准库，退出码恒 0）。

用法：
  python3 gain_probe.py --result /app/output/result.json --work-dir /app/work [--emit-into]

三部分：
  A 机制消融：对真实 result.json 跑两遍 kg_audit（C1–C16 全开 vs --ablate all），问题数之差 = 校验层抓到的缺陷数
  B 污染注入自测：内置合成双论文基线（2 来源 8 实体 5 边 3 合并 3 冲突 4 查询，全部机械合规），
    经 kg_export → kg_query 导出后，逐类注入污染到临时副本，要求正常模式命中全部预期检查编号、退化模式全部漏检
  C 边界：干净基线必须 PASS；两次运行必须一致（确定性）；空输入必须诚实 FAIL 且不崩溃

输出：<work>/gain_evidence.json（完整明细）并可 --emit-into 写 result.gain_evidence（紧凑版）。
诚实边界：以上是校验层开/关的机制消融与污染反例对照，不等于平台「基础 Agent vs 参赛 Skill」白板对照。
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


BASE_CORPUS = {
    "case_id": "probe-kg-demo",
    "sources": [
        {"source_id": "P1", "role": "primary", "title": "Synthetic Probe Paper One", "doi": "10.0000/probe.p1",
         "authors": ["A. Author"], "year": "2026", "license": "CC-BY-4.0 (synthetic)"},
        {"source_id": "P2", "role": "secondary", "title": "Synthetic Probe Paper Two", "doi": "10.0000/probe.p2",
         "authors": ["B. Author"], "year": "2026", "license": "CC-BY-4.0 (synthetic)"},
    ],
    "paragraphs": [
        {"pid": "P1-P001", "source_id": "P1", "paragraph_id": "p1", "section": "Results",
         "text": "In this illustrative study, Treatment X achieved a yield of 12% in reactor A."},
        {"pid": "P1-P002", "source_id": "P1", "paragraph_id": "p2", "section": "Results",
         "text": "Treatment X may improve stability, as suggested by the preliminary assay."},
        {"pid": "P1-P003", "source_id": "P1", "paragraph_id": "p3", "section": "Methods",
         "text": "Reactor A was operated at 10 bar in this illustrative run."},
        {"pid": "P1-P004", "source_id": "P1", "paragraph_id": "p4", "section": "Methods",
         "text": "The study used the fictional Benchmark-B dataset to evaluate Treatment X."},
        {"pid": "P2-P001", "source_id": "P2", "paragraph_id": "q1", "section": "Results",
         "text": "In the follow-up study, Treatment X was tested in reactor A at 5 bar."},
        {"pid": "P2-P002", "source_id": "P2", "paragraph_id": "q2", "section": "Results",
         "text": "Treatment X was compared with the fictional agent Z at 37 °C."},
        {"pid": "P2-P003", "source_id": "P2", "paragraph_id": "q3", "section": "Methods",
         "text": "The Benchmark-B dataset was not used in the follow-up study."},
        {"pid": "P2-P004", "source_id": "P2", "paragraph_id": "q4", "section": "Methods",
         "text": "Reactor A was operated at 5 bar in the follow-up study."},
    ],
    "stats": {"n_sources": 2, "n_paragraphs": 8},
}


def base_kg():
    def ev_item(pid, q):
        return {"paragraph_id": pid, "quote": q}
    e = [
        {"entity_id": "P1-E01", "mention": "Treatment X", "normalized_name": "Treatment X", "type": "material",
         "aliases": [], "source_id": "P1", "evidence": [ev_item("p1", "Treatment X achieved a yield of 12% in reactor A")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P1-E02", "mention": "yield", "normalized_name": "yield", "type": "metric",
         "aliases": [], "source_id": "P1", "evidence": [ev_item("p1", "achieved a yield of 12% in reactor A")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P1-E03", "mention": "reactor A", "normalized_name": "reactor A", "type": "material",
         "aliases": [], "source_id": "P1", "evidence": [ev_item("p3", "Reactor A was operated at 10 bar in this illustrative run.")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P1-E04", "mention": "Benchmark-B", "normalized_name": "Benchmark-B", "type": "dataset",
         "aliases": [], "source_id": "P1", "evidence": [ev_item("p4", "The study used the fictional Benchmark-B dataset to evaluate Treatment X.")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P1-E05", "mention": "stability", "normalized_name": "stability", "type": "metric",
         "aliases": [], "source_id": "P1", "evidence": [ev_item("p2", "Treatment X may improve stability, as suggested by the preliminary assay.")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P2-E01", "mention": "Treatment X", "normalized_name": "Treatment X", "type": "material",
         "aliases": [], "source_id": "P2", "evidence": [ev_item("q1", "Treatment X was tested in reactor A at 5 bar")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P2-E02", "mention": "fictional agent Z", "normalized_name": "agent Z", "type": "material",
         "aliases": ["fictional agent Z"], "source_id": "P2",
         "evidence": [ev_item("q2", "Treatment X was compared with the fictional agent Z at 37 °C.")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P2-E03", "mention": "reactor A", "normalized_name": "reactor A", "type": "material",
         "aliases": [], "source_id": "P2", "evidence": [ev_item("q4", "Reactor A was operated at 5 bar in the follow-up study.")],
         "attribution": "self_reported", "note": ""},
        {"entity_id": "P2-E04", "mention": "Benchmark-B", "normalized_name": "Benchmark-B", "type": "dataset",
         "aliases": [], "source_id": "P2", "evidence": [ev_item("q3", "The Benchmark-B dataset was not used in the follow-up study.")],
         "attribution": "self_reported", "note": ""},
    ]
    t = [
        {"triple_id": "P1-T001", "subject": {"entity_id": "P1-E01"}, "predicate": "achieves", "object": {"entity_id": "P1-E02"},
         "condition": "at 10 bar", "stance": "affirmed", "confidence": "high",
         "evidence": {"source_id": "P1", "paragraph_id": "p1", "quote": "Treatment X achieved a yield of 12% in reactor A."},
         "attribution": "self_reported", "note": ""},
        {"triple_id": "P1-T002", "subject": {"entity_id": "P1-E01"}, "predicate": "improves", "object": {"entity_id": "P1-E05"},
         "condition": "", "stance": "speculative", "confidence": "low",
         "evidence": {"source_id": "P1", "paragraph_id": "p2", "quote": "Treatment X may improve stability, as suggested by the preliminary assay."},
         "attribution": "self_reported", "note": "hedged by may ... as suggested by; kept speculative/low"},
        {"triple_id": "P1-T003", "subject": {"entity_id": "P1-E04"}, "predicate": "evaluates", "object": {"entity_id": "P1-E01"},
         "condition": "", "stance": "affirmed", "confidence": "high",
         "evidence": {"source_id": "P1", "paragraph_id": "p4", "quote": "The study used the fictional Benchmark-B dataset to evaluate Treatment X."},
         "attribution": "self_reported", "note": ""},
        {"triple_id": "P2-T001", "subject": {"entity_id": "P2-E01"}, "predicate": "compares", "object": {"entity_id": "P2-E02"},
         "condition": "at 37 °C", "stance": "affirmed", "confidence": "high",
         "evidence": {"source_id": "P2", "paragraph_id": "q2", "quote": "Treatment X was compared with the fictional agent Z at 37 °C."},
         "attribution": "self_reported", "note": ""},
        {"triple_id": "P2-T002", "subject": {"entity_id": "P2-E01"}, "predicate": "uses", "object": {"entity_id": "P2-E03"},
         "condition": "at 5 bar", "stance": "affirmed", "confidence": "high",
         "evidence": {"source_id": "P2", "paragraph_id": "q1", "quote": "Treatment X was tested in reactor A at 5 bar."},
         "attribution": "self_reported", "note": ""},
    ]
    merges = [
        {"canonical_id": "M01", "normalized_name": "Treatment X", "members": ["P1-E01", "P2-E01"], "decision": "not_merged",
         "basis": "同名材料在两篇论文的不同条件下测试，不代表同一物理样品，不合并"},
        {"canonical_id": "M02", "normalized_name": "reactor A", "members": ["P1-E03", "P2-E03"], "decision": "not_merged",
         "basis": "同名设备名称，两篇运行压力不同（10 bar vs 5 bar）且未声明同一装置实例，不合并"},
        {"canonical_id": "M03", "normalized_name": "Benchmark-B", "members": ["P1-E04", "P2-E04"], "decision": "not_merged",
         "basis": "第二篇明确未使用该数据集，同名不代表共享同一数据实例"},
    ]
    conflicts = [
        {"conflict_id": "CF01", "name": "Treatment X", "type": "same_name_different_instance", "sources": ["P1", "P2"],
         "basis": "同名材料在不同论文中为不同样品/条件，保留各自结果",
         "evidence": {"source_id": "P1", "paragraph_id": "p1", "quote": "Treatment X achieved a yield of 12% in reactor A."}},
        {"conflict_id": "CF02", "name": "reactor A", "type": "same_name_different_run", "sources": ["P1", "P2"],
         "basis": "两篇运行压力不同（10 bar vs 5 bar），不视为同一次运行",
         "evidence": {"source_id": "P2", "paragraph_id": "q4", "quote": "Reactor A was operated at 5 bar in the follow-up study."}},
        {"conflict_id": "CF03", "name": "Benchmark-B", "type": "same_name_not_shared_dataset", "sources": ["P1", "P2"],
         "basis": "第一篇使用、第二篇明确未使用，不同数据集实例",
         "evidence": {"source_id": "P2", "paragraph_id": "q3", "quote": "The Benchmark-B dataset was not used in the follow-up study."}},
    ]
    queries = [
        {"query_id": "Q1", "type": "neighbor", "target": "P1-E01", "question": "与 P1 的 Treatment X 直接相连的关系及证据？"},
        {"query_id": "Q2", "type": "predicate", "predicate": "achieves", "question": "所有 achieves 关系边及证据？"},
        {"query_id": "Q3", "type": "cross_paper", "target": "Treatment X", "question": "Treatment X 在两篇中是否合并及依据？"},
        {"query_id": "Q4", "type": "negation", "question": "哪些边是否定/推测或低置信？"},
    ]
    return {"case_id": "probe-kg-demo", "entities": e, "triples": t, "merges": merges, "conflicts": conflicts,
            "queries": queries}


def export_case(pdir, kg, corpus):
    work = os.path.join(pdir, "work")
    out = os.path.join(pdir, "out")
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    json.dump(corpus, open(os.path.join(work, "corpus.json"), "w", encoding="utf-8"), ensure_ascii=False)
    k2 = {k: v for k, v in kg.items() if k != "queries"}
    json.dump(k2, open(os.path.join(work, "kg.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"queries": kg.get("queries") or []}, open(os.path.join(work, "queries.json"), "w", encoding="utf-8"), ensure_ascii=False)
    init = {"case_id": kg.get("case_id"), "status": "partial", "status_reason": "probe baseline",
            "result": {"entities": [], "triples": [], "merges": [], "conflicts": [], "queries": []},
            "evidence": [], "uncertainties": [], "unreported": [], "limitations": [], "conflicts": [],
            "contract_fields": [], "change_record": []}
    json.dump(init, open(os.path.join(out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
    for script, extra in (("kg_export.py", ["--work", work, "--out-dir", out, "--result", os.path.join(out, "result.json")]),
                          ("kg_query.py", ["--work", work, "--out-dir", out, "--result", os.path.join(out, "result.json")])):
        subprocess.run([sys.executable, os.path.join(HERE, script)] + extra,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return work, out


def load_case(pdir):
    result = json.load(open(os.path.join(pdir, "out", "result.json"), encoding="utf-8"))
    corpus = json.load(open(os.path.join(pdir, "work", "corpus.json"), encoding="utf-8"))
    return result, corpus


def apply_mutation(pdir, mut):
    result, corpus = load_case(pdir)
    exp = mut(result, corpus, pdir)
    if exp is False:
        return []
    json.dump(result, open(os.path.join(pdir, "out", "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return exp or []


# ---------------- 污染注入（36 类） ----------------
def m_drop_case_id(r, c, p):
    r["case_id"] = ""; return ["C1"]
def m_drop_contract(r, c, p):
    r["contract_fields"] = ["required_field_x"]; return ["C1"]
def m_empty_entities(r, c, p):
    r["result"]["entities"] = []; return ["C2"]
def m_empty_triples(r, c, p):
    r["result"]["triples"] = []; return ["C2"]
def m_ent_missing_quote(r, c, p):
    r["result"]["entities"][0]["evidence"][0]["quote"] = ""; return ["C3"]
def m_ent_missing_para(r, c, p):
    r["result"]["entities"][0]["evidence"][0]["paragraph_id"] = ""; return ["C3"]
def m_ent_fake_quote(r, c, p):
    r["result"]["entities"][0]["evidence"][0]["quote"] = "This sentence was never written in the paper."; return ["C5"]
def m_ent_wrong_para(r, c, p):
    r["result"]["entities"][0]["evidence"][0]["paragraph_id"] = "p2"; return ["C5"]
def m_ent_bad_type(r, c, p):
    r["result"]["entities"][0]["type"] = "chemical"; return ["C3"]
def m_ent_page(r, c, p):
    r["result"]["entities"][0]["page"] = "3"; return ["C6"]
def m_ent_mention_absent(r, c, p):
    r["result"]["entities"][0]["mention"] = "Nonexistent Widget"; return ["C9"]
def m_tri_fake_quote(r, c, p):
    r["result"]["triples"][0]["evidence"]["quote"] = "Unrelated fabricated quotation."; return ["C5"]
def m_tri_wrong_para(r, c, p):
    r["result"]["triples"][0]["evidence"]["paragraph_id"] = "p4"; return ["C5"]
def m_tri_missing_quote(r, c, p):
    r["result"]["triples"][0]["evidence"]["quote"] = ""; return ["C4"]
def m_tri_direction(r, c, p):
    r["result"]["triples"][0]["direction"] = "object_to_subject"; return ["C4"]
def m_ghost_entity(r, c, p):
    r["result"]["triples"][0]["subject"]["entity_id"] = "P1-E99"; return ["C4"]
def m_bad_predicate(r, c, p):
    r["result"]["triples"][0]["predicate"] = "interacts_vibes"; return ["C10"]
def m_bad_stance(r, c, p):
    r["result"]["triples"][0]["stance"] = "maybe"; return ["C4"]
def m_cross_source(r, c, p):
    r["result"]["triples"][0]["evidence"]["source_id"] = "P2"; return ["C7"]
def m_fused_sources(r, c, p):
    r["result"]["triples"][0]["source_ids"] = ["P1", "P2"]; return ["C7"]
def m_dup_entity(r, c, p):
    r["result"]["entities"][1]["entity_id"] = r["result"]["entities"][0]["entity_id"]; return ["C11"]
def m_dup_triple(r, c, p):
    r["result"]["triples"][1]["triple_id"] = r["result"]["triples"][0]["triple_id"]; return ["C11"]
def m_unknown_source(r, c, p):
    r["result"]["entities"][0]["source_id"] = "P9"; return ["C11"]
def m_cross_name_unregistered(r, c, p):
    r["result"]["merges"] = [m for m in r["result"]["merges"] if m.get("normalized_name") != "Treatment X"]
    r["result"]["conflicts"] = [x for x in r["result"]["conflicts"] if x.get("name") != "Treatment X"]
    r["conflicts"] = r["result"]["conflicts"]; return ["C8"]
def m_merge_no_basis(r, c, p):
    r["result"]["merges"][0]["basis"] = ""; return ["C8"]
def m_merged_no_evidence(r, c, p):
    r["result"]["merges"][0]["decision"] = "merged"; r["result"]["merges"][0]["evidence"] = []; return ["C8"]
def m_not_merged_no_conflict(r, c, p):
    for x in r["result"]["conflicts"]:
        if x.get("name") == "Treatment X":
            x["name"] = "renamed in registry"
    r["conflicts"] = r["result"]["conflicts"]; return ["C8"]
def m_queries_lt3(r, c, p):
    r["result"]["queries"] = r["result"]["queries"][:2]; return ["C12"]
def m_query_not_executed(r, c, p):
    r["result"]["queries"][0]["executed"] = False; return ["C12"]
def m_query_count(r, c, p):
    r["result"]["queries"][1]["result"]["count"] += 5; return ["C12"]
def m_nodes_csv_missing(r, c, p):
    os.remove(os.path.join(p, "out", "nodes.csv")); return ["C13"]
def m_report_missing(r, c, p):
    os.remove(os.path.join(p, "out", "kg_report.md")); return ["C13"]
def m_stats_mismatch(r, c, p):
    r["result"]["statistics"]["n_triples"] += 7; return ["C16"]
def m_evidence_bindings(r, c, p):
    r["evidence"] = r["evidence"][:-1]; return ["C14"]
def m_conflict_registry(r, c, p):
    r["conflicts"] = r["conflicts"][:1]; return ["C15"]
def m_status_overclaim(r, c, p):
    r["result"]["entities"][0]["evidence"][0]["quote"] = "fabricated quotation"
    r["status"] = "success"; return ["C15"]


POLLUTIONS = [
    ("drop_case_id", m_drop_case_id), ("drop_contract_field", m_drop_contract),
    ("empty_entities", m_empty_entities), ("empty_triples", m_empty_triples),
    ("entity_missing_quote", m_ent_missing_quote), ("entity_missing_paragraph", m_ent_missing_para),
    ("entity_fake_quote", m_ent_fake_quote), ("entity_quote_wrong_para", m_ent_wrong_para),
    ("entity_bad_type", m_ent_bad_type), ("entity_page_number", m_ent_page),
    ("entity_mention_absent", m_ent_mention_absent), ("triple_fake_quote", m_tri_fake_quote),
    ("triple_wrong_para", m_tri_wrong_para), ("triple_missing_quote", m_tri_missing_quote),
    ("triple_bad_direction", m_tri_direction), ("ghost_entity", m_ghost_entity),
    ("uncontrolled_predicate", m_bad_predicate), ("bad_stance", m_bad_stance),
    ("cross_source_endpoint", m_cross_source), ("fused_multi_source", m_fused_sources),
    ("duplicate_entity_id", m_dup_entity), ("duplicate_triple_id", m_dup_triple),
    ("unknown_source_id", m_unknown_source), ("cross_paper_name_unregistered", m_cross_name_unregistered),
    ("merge_without_basis", m_merge_no_basis), ("merged_without_evidence", m_merged_no_evidence),
    ("not_merged_unregistered_conflict", m_not_merged_no_conflict),
    ("queries_lt3", m_queries_lt3), ("query_not_executed", m_query_not_executed),
    ("query_count_mismatch", m_query_count), ("nodes_csv_missing", m_nodes_csv_missing),
    ("kg_report_missing", m_report_missing), ("stats_mismatch", m_stats_mismatch),
    ("evidence_bindings_mismatch", m_evidence_bindings), ("conflict_registry_mismatch", m_conflict_registry),
    ("status_overclaim", m_status_overclaim),
]


def run_probe(result_path, work_dir, emit):
    audit = load_mod("kg_audit")
    os.makedirs(work_dir, exist_ok=True)
    tmp_root = tempfile.mkdtemp(prefix="kggain_")
    try:
        base_dir = os.path.join(tmp_root, "base")
        export_case(base_dir, base_kg(), copy.deepcopy(BASE_CORPUS))
        b_res, b_cor = load_case(base_dir)
        b_out = os.path.join(base_dir, "out")
        clean = audit.run_checks(b_res, b_cor, b_out)
        clean2 = audit.run_checks(b_res, b_cor, b_out)
        baseline_ok = (clean["verdict"] == "PASS")
        determinism_ok = (clean["problems"] == clean2["problems"] and clean["verdict"] == clean2["verdict"])
        baseline_problems = clean.get("problems", [])[:8]

        # A. 机制消融
        real = {}
        try:
            if os.path.isfile(result_path):
                real = json.load(open(result_path, encoding="utf-8"))
        except Exception:
            real = {}
        real_cor = {}
        try:
            cp = os.path.join(work_dir, "corpus.json")
            if os.path.isfile(cp):
                real_cor = json.load(open(cp, encoding="utf-8"))
        except Exception:
            real_cor = {}
        real_out = os.path.dirname(os.path.abspath(result_path))
        if real:
            r_normal = audit.run_checks(real, real_cor, real_out)
            r_degraded = audit.run_checks(real, real_cor, real_out, ablated=set(audit.CHECKS))
        else:
            r_normal = {"problems": ["C2:empty_entities"], "verdict": "FAIL", "checks_run": audit.CHECKS}
            r_degraded = {"problems": [], "verdict": "PASS", "checks_run": []}
        delta = len(r_normal.get("problems", [])) - len(r_degraded.get("problems", []))

        # B. 污染注入
        detail = {}
        caught = missed_by_degraded = 0
        for name, mut in POLLUTIONS:
            pdir = os.path.join(tmp_root, name)
            shutil.copytree(base_dir, pdir)
            expected = apply_mutation(pdir, mut)
            pr, pc = load_case(pdir)
            pout = os.path.join(pdir, "out")
            nrm = audit.run_checks(pr, pc, pout)
            deg = audit.run_checks(pr, pc, pout, ablated=set(audit.CHECKS))
            codes = [x.split(":", 1)[0] for x in nrm.get("problems", [])]
            hit = all(any(c == e for c in codes) for e in expected) if expected else False
            if hit:
                caught += 1
            if not deg.get("problems"):
                missed_by_degraded += 1
            detail[name] = {"expected_codes": expected, "normal_codes": sorted(set(codes)),
                            "normal_problems": len(nrm.get("problems", [])),
                            "degraded_problems": len(deg.get("problems", [])),
                            "caught_by_normal": bool(hit), "missed_by_degraded": not deg.get("problems")}

        # C. 空输入边界
        try:
            empty = audit.run_checks({}, {"sources": [], "paragraphs": []}, os.path.join(tmp_root, "noout"))
            empty_ok = (empty["verdict"] == "FAIL" and any(x.startswith("C1:") for x in empty["problems"])
                        and any(x.startswith("C2:") for x in empty["problems"]))
        except Exception:
            empty_ok = False

        gain = {
            "method": "mechanism ablation (kg_audit C1-C16 on vs --ablate all) + pollution-injection selftest",
            "A_mechanism_ablation_on_input": {
                "normal_problems": len(r_normal.get("problems", [])),
                "degraded_problems": len(r_degraded.get("problems", [])),
                "delta_caught_by_verifier": delta,
                "normal_verdict": r_normal.get("verdict"),
                "checks_run_normal": r_normal.get("checks_run", []),
            },
            "B_pollution_injection": {"total": len(POLLUTIONS), "caught_by_normal": caught,
                                      "missed_by_degraded": missed_by_degraded,
                                      "baseline_problems": baseline_problems, "detail": detail},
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
            cr.append({"step": "S5", "action": "gain_probe",
                       "detail": "delta=%d pollution=%d/%d" % (delta, caught, len(POLLUTIONS))})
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
