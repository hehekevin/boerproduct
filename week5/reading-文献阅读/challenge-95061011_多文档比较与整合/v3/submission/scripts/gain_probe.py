#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 多文档比较增益对照双跑（正常 vs 退化）+ 污染反例 + 边界自测（v3）。

正常模式 = verify_check 全部 C1–C14 机检（corpus 逐字回证 + 全格覆盖 + 六维可比性门控 + 冲突双文档引文）
退化模式 = --ablate all（仅保留 C1 契约存在性，等价无校验层的裸模型输出）
在「真实 result.json」副本上注入 13 类多文档比较典型错误，验证：
  正常模式全部抓到（且命中预期检查项），退化模式全部漏检；
另跑 4 个边界用例（干净基线 / 单检查项消融 / emit 幂等 / 复算确定性）。

边界声明：本探针是「Skill 校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」白板对照；
平台对照由平台生成，本探针不代替、不冒充。

用法：
  python gain_probe.py --result /app/output/result.json [--workorder WO] [--case C]
      [--corpus /app/work/corpus.json] [--out-dir /app/output] [--emit-into]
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
    import verify_check as VC
except Exception as e:  # pragma: no cover
    print(json.dumps({"ok": False, "error": "无法加载 verify_check.py: %s" % e}, ensure_ascii=False))
    sys.exit(0)


def _strip_verification(res):
    try:
        res.pop("verification", None)
        if isinstance(res.get("result"), dict):
            res["result"].pop("verification", None)
    except Exception:
        pass
    return res


def _cells(res):
    return res.get("result", {}).get("matrix", [])


def _first_cell(res, status=None, doc=None):
    for c in _cells(res):
        if not isinstance(c, dict):
            continue
        if status and c.get("cell_status") != status:
            continue
        if doc and str(c.get("source_document_id")) != doc:
            continue
        return c
    return None


def _find_pairwise(res, pred):
    for p in res.get("result", {}).get("pairwise", []) or []:
        if isinstance(p, dict) and pred(p):
            return p
    return None


def _sync_cov(res):
    """按当前 matrix 重算 coverage，避免污染时顺带触发 C12（隔离单项检查）。"""
    cov = res.get("result", {}).get("coverage")
    if not isinstance(cov, dict):
        return
    cells = res["result"].get("matrix") or []
    cov["cells"] = len(cells)
    cov["reported"] = sum(1 for c in cells if isinstance(c, dict) and c.get("cell_status") == "reported")
    cov["not_reported"] = sum(1 for c in cells if isinstance(c, dict) and c.get("cell_status") == "not_reported")
    cov["not_comparable"] = sum(1 for c in cells if isinstance(c, dict) and c.get("cell_status") == "not_comparable")


def build_pollutions(base):
    """在真实 result 的深拷贝上注入典型错误。返回 [(name, desc, expect_check, mutant)]。"""
    out = []

    # 1) 漏格（D 删一个 reported 格并同步 coverage → 只剩 C3 能抓）
    r = copy.deepcopy(base); _strip_verification(r)
    cells = _cells(r)
    for i, c in enumerate(cells):
        if c.get("cell_status") == "reported":
            cells.pop(i); break
    _sync_cov(r)
    out.append(("missing_cell", "漏格：某 doc×field 未覆盖", "C3", r))

    # 2) 编造引文（改写原文 quote）
    r = copy.deepcopy(base); _strip_verification(r)
    c = _first_cell(r, status="reported")
    if c:
        c.setdefault("evidence", {})["quote"] = "This sentence was never written in the source paper."
    out.append(("fabricated_quote", "reported 格引文非原文逐字（改写/编造）", "C4", r))

    # 3) 引文定位错段（quote 仍在文档内，但 paragraph_id 改到别的段落）
    r = copy.deepcopy(base); _strip_verification(r)
    c = _first_cell(r, status="reported")
    if c:
        ev = c.setdefault("evidence", {})
        ev["paragraph_id"] = "p99-99"
    out.append(("wrong_paragraph", "quote 与 paragraph_id 对不上（定位错段）", "C4", r))

    # 4) 数值格不随 units/context
    r = copy.deepcopy(base); _strip_verification(r)
    c = _first_cell(r, status="reported")
    for cc in _cells(r):
        if isinstance(cc, dict) and cc.get("cell_status") == "reported":
            v = str(cc.get("value") or "")
            if any(ch.isdigit() for ch in v):
                c = cc; break
    if c:
        c["units"] = ""
        c["context"] = ""
    out.append(("numeric_no_units", "数值格缺 units 且缺 context（口径未随值走）", "C5", r))

    # 5) not_comparable 丢原因
    r = copy.deepcopy(base); _strip_verification(r)
    c = _first_cell(r, status="not_comparable")
    if c:
        c["incomparable_reason"] = ""
    out.append(("notcomparable_no_reason", "not_comparable 缺 incomparable_reason", "C5", r))

    # 6) not_reported 带值
    r = copy.deepcopy(base); _strip_verification(r)
    c = _first_cell(r, status="not_reported")
    if c:
        c["value"] = "64.0"
    out.append(("notreported_with_value", "not_reported 却填了取值（把未报告写成事实）", "C5", r))

    # 7) pairwise 单文档引文
    r = copy.deepcopy(base); _strip_verification(r)
    p = _find_pairwise(r, lambda x: x.get("verdict") != "not_judged"
                       and isinstance(x.get("evidence"), list) and len(x.get("evidence")) >= 2)
    if p:
        p["evidence"] = p["evidence"][:1]
    out.append(("pairwise_single_doc", "pairwise verdict≠not_judged 但仅单文档引文", "C6", r))

    # 8) 冲突同文档引文
    r = copy.deepcopy(base); _strip_verification(r)
    cfs = (r.get("result", {}).get("synthesis") or {}).get("conflicts") or []
    if cfs and isinstance(cfs[0], dict) and isinstance(cfs[0].get("quotes"), list) and cfs[0]["quotes"]:
        q0 = cfs[0]["quotes"][0]
        cfs[0]["quotes"] = [q0, copy.deepcopy(q0)]
    out.append(("conflict_same_doc", "冲突 quotes 来自同一文档（无双方）", "C7", r))

    # 9) 冲突缺归因维度
    r = copy.deepcopy(base); _strip_verification(r)
    cfs = (r.get("result", {}).get("synthesis") or {}).get("conflicts") or []
    if cfs and isinstance(cfs[0], dict):
        cfs[0]["attribution_dimension"] = ""
        cfs[0].pop("dimension", None)
    out.append(("conflict_no_attribution", "冲突缺 attribution_dimension（差异未归因）", "C7", r))

    # 10) 混池：pooled=true 但存在非 full 维度
    r = copy.deepcopy(base); _strip_verification(r)
    comp = r.get("result", {}).get("comparability")
    if isinstance(comp, dict):
        comp["pooled"] = True
    out.append(("pooled_mixing", "pooled=true 但存在不可比维度（混池）", "C9", r))

    # 11) 维度 verdict 未决 pending
    r = copy.deepcopy(base); _strip_verification(r)
    comp = r.get("result", {}).get("comparability")
    if isinstance(comp, dict):
        vs = comp.get("verdicts") or comp.get("dimensions") or []
        if isinstance(vs, list) and vs and isinstance(vs[0], dict):
            vs[0]["verdict"] = "pending"
        if isinstance(comp.get("dims"), dict):
            for k, v in comp["dims"].items():
                if isinstance(v, dict):
                    v["verdict"] = "pending"
                    break
    out.append(("pending_dimension", "六维可比性存在 pending 未判定", "C9", r))

    # 12) coverage 造假
    r = copy.deepcopy(base); _strip_verification(r)
    cov = r.get("result", {}).get("coverage")
    if isinstance(cov, dict):
        cov["reported"] = int(cov.get("reported") or 0) + 3
    out.append(("coverage_fake", "coverage.reported 与实际格数不符", "C12", r))

    # 13) 跨文档 claim 只有单篇证据
    r = copy.deepcopy(base); _strip_verification(r)
    cl = r.get("claims")
    if isinstance(cl, list):
        tgt = None
        for x in cl:
            if isinstance(x, dict) and isinstance(x.get("evidence"), list) and len(x["evidence"]) >= 2:
                tgt = x; break
        if tgt is not None:
            tgt["scope"] = "multi"
            tgt["evidence"] = [e for e in tgt["evidence"]
                               if str(e.get("source_document_id")) ==
                               str(tgt["evidence"][0].get("source_document_id"))][:1]
    out.append(("claim_single_doc", "声明跨文档的 claim 仅 1 篇文档证据", "C8", r))

    # 14) 综合一致项退化为单篇摘要
    r = copy.deepcopy(base); _strip_verification(r)
    syn = r.get("result", {}).get("synthesis") or {}
    for key in ("consistent", "partial"):
        lst = syn.get(key)
        if isinstance(lst, list) and lst and isinstance(lst[0], dict):
            ev = lst[0].get("evidence") or []
            if len(ev) >= 1:
                lst[0]["evidence"] = [ev[0]]
                break
    out.append(("synthesis_single_doc", "consistent/partial 条目仅单篇引文（单篇摘要冒充综合）", "C10", r))

    # 15) 未报告格未登记 uncertainties
    r = copy.deepcopy(base); _strip_verification(r)
    unc = r.get("uncertainties")
    nr = [c for c in _cells(r) if isinstance(c, dict) and c.get("cell_status") == "not_reported"]
    if isinstance(unc, dict) and nr:
        tgt = nr[0]
        doc, fid = str(tgt.get("source_document_id")), str(tgt.get("field_id"))
        for k in ("unreported", "unverifiable", "conflicts", "human_review"):
            lst = unc.get(k)
            if isinstance(lst, list):
                unc[k] = [e for e in lst
                          if not (doc in json.dumps(e, ensure_ascii=False) and fid in json.dumps(e, ensure_ascii=False))]
    out.append(("uncertainty_missing", "not_reported 格未在 uncertainties 登记", "C11", r))

    # 16) verification 自欺（内容已坏却声称 PASS 的反向：内容正常却写 FAIL）
    r = copy.deepcopy(base)
    ver = r.get("verification")
    if isinstance(ver, dict) and ver:
        ver["verdict"] = "FAIL" if str(ver.get("verdict")).upper() == "PASS" else "PASS"
    else:
        r["verification"] = {"verdict": "FAIL", "checks_failed": ["C4"]}
    out.append(("verification_tamper", "result.verification 与复算结论不一致（自欺）", "C13", r))

    # 17) 交付物缺失（指向空目录）
    r = copy.deepcopy(base); _strip_verification(r)
    out.append(("outputs_missing", "comparison_matrix.md/csv 缺失", "C14", r))

    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--workorder", default=None)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--emit-into", action="store_true")
    a = ap.parse_args()

    res = VC._load(a.result)
    if res is None:
        print(json.dumps({"ok": False, "error": "result.json 不可读"}, ensure_ascii=False))
        return 0
    out_dir = a.out_dir or os.path.dirname(os.path.abspath(a.result))

    wo_path = a.workorder
    if not wo_path:
        for c in (os.path.join(out_dir, "..", "in", "comparison-workorder.json"),
                  os.path.join(out_dir, "comparison-workorder.json"),
                  os.path.join(out_dir, "..", "work", "workorder.json")):
            if os.path.isfile(c):
                wo_path = c
                break
    wo = VC._load(wo_path) if wo_path and os.path.isfile(wo_path) else None
    case = VC._load(a.case) if a.case and os.path.isfile(a.case) else None
    corpus_path = a.corpus
    if not corpus_path:
        for c in ("/app/work/corpus.json",
                  os.path.join(out_dir, "..", "work", "corpus.json"),
                  os.path.join(out_dir, "..", "work", "corpus.json")):
            if os.path.isfile(c):
                corpus_path = c
                break
    corpus = VC._load(corpus_path) if corpus_path and os.path.isfile(corpus_path) else None

    def run(obj, ablate=None, od=None, rp=None):
        return VC.analyze(obj, wo, case, corpus, od, rp, ablate)

    normal = run(res, None, out_dir, a.result)
    degraded = run(res, "all", out_dir, a.result)
    delta_checks = normal["checks_executed"] - degraded["checks_executed"]

    # 污染反例
    detail = {}
    caught = 0
    missed_deg = 0
    for name, desc, expect, mutant in build_pollutions(res):
        od = os.path.join(out_dir, "__no_outputs__") if name == "outputs_missing" else out_dir
        rn = run(mutant, None, od, None)
        rd = run(mutant, "all", od, None)
        c_ok = (rn["verdict"] == "FAIL") and (expect in rn["checks_failed"])
        d_miss = (rd["verdict"] == "PASS")
        detail[name] = {"desc": desc, "expect_check": expect,
                        "normal_verdict": rn["verdict"], "normal_checks_failed": rn["checks_failed"],
                        "caught_by_normal": bool(c_ok),
                        "degraded_verdict": rd["verdict"], "degraded_checks_executed": rd["checks_executed"],
                        "missed_by_degraded": bool(d_miss)}
        if c_ok:
            caught += 1
        if d_miss:
            missed_deg += 1

    # 边界用例
    boundary = {}
    boundary["clean_baseline"] = {
        "expect": "normal PASS 且 14 项全跑",
        "ok": bool(normal["verdict"] == "PASS" and normal["checks_executed"] == 14 and not normal["checks_failed"]),
        "verdict": normal["verdict"], "checks_executed": normal["checks_executed"],
    }
    # 单检查项消融：注入编造引文，但 --ablate C4 → 只关 C4，应 PASS 且执行 13 项
    mut = copy.deepcopy(res); _strip_verification(mut)
    c = _first_cell(mut, status="reported")
    if c:
        c.setdefault("evidence", {})["quote"] = "This sentence was never written in the source paper."
    r_abl = run(mut, "C4", out_dir, None)
    r_full = run(mut, None, out_dir, None)
    boundary["single_check_ablate"] = {
        "expect": "C4 单独消融后该污染漏检（PASS, 13 项）；全开时 FAIL(C4)",
        "ok": bool(r_abl["verdict"] == "PASS" and r_abl["checks_executed"] == 13
                  and r_full["verdict"] == "FAIL" and "C4" in r_full["checks_failed"]),
        "ablate_passed": r_abl["verdict"], "ablate_checks": r_abl["checks_executed"],
        "full_verdict": r_full["verdict"], "full_failed": r_full["checks_failed"],
    }
    # emit 幂等 / 复算确定性：对已 emit 的 result 连跑两次结论一致
    r1 = run(res, None, out_dir, a.result)
    r2 = run(res, None, out_dir, a.result)
    boundary["determinism_and_c13_stable"] = {
        "expect": "两次复算 verdict/checks_failed 一致且 C13 通过",
        "ok": bool(r1["verdict"] == r2["verdict"] and r1["checks_failed"] == r2["checks_failed"]
                  and "C13" not in r1["checks_failed"]),
        "verdict": r1["verdict"], "checks_failed": r1["checks_failed"],
    }

    gain_evidence = {
        "schema": "compare/gain@3",
        "normal": {"verdict": normal["verdict"], "checks_executed": normal["checks_executed"],
                   "checks_passed": normal["checks_passed"], "checks_failed": normal["checks_failed"],
                   "n_problems": normal["n_problems"]},
        "degraded": {"verdict": degraded["verdict"], "checks_executed": degraded["checks_executed"],
                     "checks_passed": degraded["checks_passed"], "checks_failed": degraded["checks_failed"],
                     "n_problems": degraded["n_problems"],
                     "note": "退化模式 --ablate all：关闭 C2–C14，等价无校验层的裸模型输出"},
        "checks_executed": {"normal": normal["checks_executed"], "degraded": degraded["checks_executed"]},
        "delta_checks_executed": delta_checks,
        "disabled_in_degraded": degraded["disabled"],
        "pollution_selftest": {
            "total_injected": len(detail),
            "caught_by_normal_mode": caught,
            "missed_by_degraded_mode": missed_deg,
            "all_caught": caught == len(detail),
            "degraded_missed_all": missed_deg == len(detail),
            "detail": detail,
        },
        "boundary": boundary,
        "boundary_all_expected": all(v.get("ok") for v in boundary.values()),
        "evidence_basis": "在真实 result.json 副本上注入污染，经 verify_check.analyze 实跑（非模拟计数）；"
                          "退化模式仅保留 C1；边界覆盖干净基线/单检查项消融/复算确定性。",
        "scope_boundary": "Skill 校验层两模式对照（正常 vs --ablate all），不等于平台白板对照；平台对照由平台生成。",
    }

    if a.emit_into:
        try:
            r = VC._load(a.result) or {}
            r.setdefault("result", {})
            # 写入 result.json 的紧凑版（防超 100KB）；完整明细见同目录 gain_evidence.json
            compact = {
                "schema": "compare/gain@3",
                "normal": gain_evidence["normal"],
                "degraded": gain_evidence["degraded"],
                "delta_checks_executed": delta_checks,
                "pollution_selftest": {
                    "total_injected": len(detail), "caught_by_normal_mode": caught,
                    "missed_by_degraded_mode": missed_deg,
                    "all_caught": caught == len(detail), "degraded_missed_all": missed_deg == len(detail),
                    "expect_check": {k: v["expect_check"] for k, v in detail.items()},
                    "caught": {k: v["caught_by_normal"] for k, v in detail.items()},
                    "missed_by_degraded": {k: v["missed_by_degraded"] for k, v in detail.items()},
                    "detail_file": "gain_evidence.json",
                },
                "boundary": {k: {"ok": bool(v.get("ok"))} for k, v in boundary.items()},
                "boundary_all_expected": gain_evidence["boundary_all_expected"],
                "evidence_basis": gain_evidence["evidence_basis"],
                "scope_boundary": gain_evidence["scope_boundary"],
            }
            r["result"]["gain_evidence"] = compact
            r.setdefault("changelog", []).append({
                "step": "gain_probe", "action": "emit_gain_evidence",
                "detail": "normal %s(%d checks) vs degraded %s(%d checks); pollution %d/%d caught, "
                          "degraded missed %d/%d; boundary_ok=%s" % (
                              normal["verdict"], normal["checks_executed"],
                              degraded["verdict"], degraded["checks_executed"],
                              caught, len(detail), missed_deg, len(detail),
                              gain_evidence["boundary_all_expected"]),
            })
            with open(a.result, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=1)
        except Exception as e:
            print(json.dumps({"ok": False, "error": "emit 失败: %s" % e}, ensure_ascii=False))
            return 0

    try:
        with open(os.path.join(out_dir, "gain_evidence.json"), "w", encoding="utf-8") as f:
            json.dump(gain_evidence, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

    print(json.dumps({
        "normal_verdict": normal["verdict"], "degraded_verdict": degraded["verdict"],
        "checks_executed": {"normal": normal["checks_executed"], "degraded": degraded["checks_executed"]},
        "delta_checks_executed": delta_checks,
        "caught_by_normal": caught, "total_injected": len(detail),
        "missed_by_degraded": missed_deg,
        "boundary_ok": gain_evidence["boundary_all_expected"],
        "boundary": {k: v.get("ok") for k, v in boundary.items()},
        "pollution_misses": [k for k, v in detail.items() if not v["caught_by_normal"]],
        "degraded_caught": [k for k, v in detail.items() if not v["missed_by_degraded"]],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback
        print(json.dumps({"ok": False, "error": str(e), "trace": traceback.format_exc()[-400:]},
                         ensure_ascii=False))
        sys.exit(0)
