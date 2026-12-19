#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 增益对照双跑（正常 vs 退化）+ 污染反例自测（v3，对接 verify_check.analyze）。

同一份 result / 结构报告 / 表格网格 跑两遍：
  normal   = verify_check.analyze(..., ablate="none") 14 项机检全开
  degraded = verify_check.analyze(..., ablate="all")  仅保留 C1 契约 / C2 case_id / C13 枚举
delta = normal 执行的检查数 - degraded 执行的检查数（可量化的校验增益）。
污染反例注入 6~7 类错误（丢章节 / pages=0 / 编造题注 / 页锚越界 / 表格单元格造假 /
有网格线却 0 表 / 不可解码字符未登记），要求 normal 抓到、degraded 漏检。

边界声明：本探针是「校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」白板对照。

用法： python3 gain_probe.py --out-dir /app/output --pages-dir /app/work/pages \
        --case /input/case.json --result /app/output/result.json [--emit-into]
退出码恒 0。
"""
import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_check import analyze, _find_pages_json, _load_json  # noqa: E402


def _bundle(res, st, tb, pages_doc, case, md_text):
    return {"res": res, "structure": st, "tables": tb,
            "pages_doc": pages_doc, "case": case, "tables_md_text": md_text}


def _run(b, ablate):
    return analyze(b["res"], b["structure"], b["tables"], ablate=ablate,
                   case=b["case"], pages_doc=b["pages_doc"], tables_md_text=b["tables_md_text"])


def _make_pollutions(base):
    """返回 [(name, description, mutated_bundle)]；不适用的污染自动跳过。"""
    out = []
    st = base["structure"]
    res = base["res"]

    # 1 丢章节
    p = copy.deepcopy(base)
    p["structure"]["headings"] = []
    out.append(("drop_headings", "结构报告丢全部章节标题", p))

    # 2 页数清零
    p = copy.deepcopy(base)
    p["structure"]["pages"] = 0
    out.append(("empty_pages", "结构报告 pages 置 0", p))

    # 3 编造题注（原文不存在）
    p = copy.deepcopy(base)
    p["structure"].setdefault("figure_captions", []).append(
        {"page": 1, "text": "Figure 99. Fabricated caption that is absent from source."})
    out.append(("fabricated_caption", "注入原文不存在的图题注", p))

    # 4 页锚越界
    p = copy.deepcopy(base)
    secs = (p["res"].get("result") or {}).get("sections")
    if isinstance(secs, list) and secs and isinstance(secs[0], dict):
        secs[0] = dict(secs[0]); secs[0]["page"] = 999
        p["structure"].setdefault("headings", [])
        if p["structure"]["headings"]:
            h0 = dict(p["structure"]["headings"][0]); h0["page"] = 999
            p["structure"]["headings"][0] = h0
        out.append(("bad_page_anchor", "章节页码锚改为越界值 999", p))

    # 5 表格单元格造假
    p = copy.deepcopy(base)
    tlist = (p["tables"].get("tables") or [])
    if tlist and isinstance(tlist[0], dict) and tlist[0].get("cells"):
        cells = copy.deepcopy(tlist[0]["cells"])
        cells[0][0] = "FAKE_CELL_NOT_IN_SOURCE"
        tlist[0]["cells"] = cells
        out.append(("fake_table_cell", "表格首格改为原文不存在的文本", p))

    # 6 有网格线却 0 表（v2 的 re-only bug 形态）
    p = copy.deepcopy(base)
    pages_stat = p["tables"].get("pages") or []
    if pages_stat:
        p["tables"]["n_tables"] = 0
        p["tables"]["tables"] = []
        for ps in pages_stat:
            if isinstance(ps, dict):
                ps["n_tables"] = 0
        out.append(("grid_lines_no_table", "页有横竖矢量线但 tables 置空", p))

    # 7 不可解码字符未登记
    p = copy.deepcopy(base)
    p["structure"].setdefault("fidelity", {})["undecodable"] = 3
    if isinstance(p["res"].get("uncertainty"), list):
        p["res"]["uncertainty"] = []
    out.append(("undecodable_unregistered", "fidelity.undecodable=3 但 uncertainty 清空", p))

    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--structure", default=None)
    ap.add_argument("--tables", default=None)
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--pages-dir", default="/app/work/pages")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--inject-pollution", action="store_true")
    args = ap.parse_args()

    res = _load_json(args.result) or {}
    case = _load_json(args.case) or {}
    st = _load_json(args.structure or os.path.join(args.out_dir, "pdf_structure.json")) or {}
    tb = _load_json(args.tables or os.path.join(args.out_dir, "tables.json")) or {}
    pages_doc = _find_pages_json(args.pages_dir)
    md_path = os.path.join(args.out_dir, "tables.md")
    md_text = None
    if os.path.isfile(md_path):
        try:
            md_text = open(md_path, encoding="utf-8").read()
        except Exception:
            md_text = None

    base = _bundle(res, st, tb, pages_doc, case, md_text)
    normal = _run(base, "none")
    degraded = _run(base, "all")

    caug = 0
    deg_missed = 0
    selftest = {}
    pollutions = _make_pollutions(base)
    for name, desc, pb in pollutions:
        rn = _run(pb, "none")
        rd = _run(pb, "all")
        caught = bool(rn["problems"])
        missed = not rd["problems"]
        if caught:
            caug += 1
        if missed:
            deg_missed += 1
        selftest[name] = {
            "desc": desc,
            "normal_problems": len(rn["problems"]),
            "degraded_problems": len(rd["problems"]),
            "caught_by_normal": caught,
            "missed_by_degraded": missed,
            "failed_checks": [p.split("]")[0].strip("[") for p in rn["problems"][:8]],
        }

    evidence = {
        "normal": {"verdict": normal["verdict"], "problems": len(normal["problems"]),
                   "checks_executed": normal["n_applied"], "checks_total": normal["n_checks"]},
        "degraded": {"verdict": degraded["verdict"], "problems": len(degraded["problems"]),
                     "checks_executed": degraded["n_applied"], "checks_total": degraded["n_checks"]},
        "delta_checks_executed": normal["n_applied"] - degraded["n_applied"],
        "delta_problems_found": len(normal["problems"]) - len(degraded["problems"]),
        "disabled_in_degraded": degraded["disabled_checks"],
        "pollution_selftest": {
            "total_injected": len(pollutions),
            "caught_by_normal_mode": caug,
            "missed_by_degraded_mode": deg_missed,
            "detail": selftest,
        },
        "boundary": "校验层两模式对照（同一输入的机检增益），非平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成，本包不替代。",
        "evidence_basis": "所有数字由 verify_check.analyze 在本机实际复算得出，可重跑：python3 gain_probe.py --out-dir <out> --pages-dir <pages>",
    }

    if args.emit_into:
        try:
            r = _load_json(args.result) or {"result": {}, "case_id": "unknown"}
            r.setdefault("result", {})
            r["result"]["gain_evidence"] = evidence
            r.setdefault("changelog", [])
            if isinstance(r["changelog"], list):
                r["changelog"].append({"step": "gain_probe", "note": "normal=%s checks=%d | degraded=%s checks=%d | pollution %d/%d caught" % (
                    normal["verdict"], normal["n_applied"], degraded["verdict"], degraded["n_applied"], caug, len(pollutions))})
            json.dump(r, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            print("[gain_probe] emit-into failed: %s" % e)
    try:
        os.makedirs(args.work_dir, exist_ok=True)
        json.dump(evidence, open(os.path.join(args.work_dir, "gain_evidence.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    except Exception:
        pass

    print(json.dumps({
        "normal_verdict": normal["verdict"], "degraded_verdict": degraded["verdict"],
        "checks_executed": {"normal": normal["n_applied"], "degraded": degraded["n_applied"]},
        "delta_checks_executed": evidence["delta_checks_executed"],
        "caught_by_normal": caug, "total_injected": len(pollutions),
        "missed_by_degraded": deg_missed,
        "normal_problems": len(normal["problems"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
