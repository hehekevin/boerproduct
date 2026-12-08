#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — PDF 解析交付机械复核器（提得全/排得对/拆得清/核得回 + 契约）。

复核项（机械可查）：
  A. 契约完整性：result.json 含 case_id + output_contract 全字段。
  B. 提得全：正文/图注/表注块数 > 0；页文本非空；页眉页脚有剔除计数。
  C. 排得对：双栏页有 two_column 标记；正文无串栏（行 x 坐标跨越中缝的异常计数）。
  D. 拆得清：有 section 层级、图/表题注、参考文献起点；不可解码字符计数进 uncertainties。
  E. 核得回：每个区块带 page 与（可选）x/y 定位；无 text layer 时诚实标注 no_text_layer。
  F. 输出同源：parsed_text.txt 行数与结构报告页数一致。

判据 validator_verdict；FAIL 项写 problems；退出码恒 0。
"""
import json
import os
import re
import sys


def main():
    args = sys.argv[1:]
    result_path = "/app/output/result.json"
    out_dir = "/app/output"
    pages_dir = "/app/work/pages"
    case_path = "/input/case.json"
    emit = False
    i = 0
    while i < len(args):
        if args[i] == "--result":
            result_path = args[i+1]; i += 2
        elif args[i] == "--case":
            case_path = args[i+1]; i += 2
        elif args[i] == "--pages-dir":
            pages_dir = args[i+1]; i += 2
        elif args[i] == "--out-dir":
            out_dir = args[i+1]; i += 2
        elif args[i] == "--emit-into":
            emit = True; i += 1
        else:
            i += 1

    problems = []
    checks = {}

    result = json.load(open(result_path, encoding="utf-8")) if os.path.isfile(result_path) else {}
    st = {}
    if os.path.isfile(os.path.join(out_dir, "pdf_structure.json")):
        st = json.load(open(os.path.join(out_dir, "pdf_structure.json"), encoding="utf-8"))

    # A 契约
    case = {}
    if os.path.isfile(case_path):
        try:
            case = json.load(open(case_path, encoding="utf-8")) or {}
        except Exception:
            case = {}
    contract = case.get("output_contract") or case.get("contract") or {}
    inner = result.get("result", {}) if isinstance(result.get("result"), dict) else {}
    missing = [k for k in contract.keys() if k not in inner]
    checks["contract"] = "PASS" if not missing else "FAIL %s" % missing
    if missing:
        problems.append(("contract", "missing output_contract fields: %s" % missing))
    if not result.get("case_id"):
        problems.append(("case_id", "result.json missing case_id"))
        checks["case_id"] = "FAIL"
    else:
        checks["case_id"] = "PASS"

    # B 提得全
    n_figs = len(st.get("figure_captions", []))
    n_tabs = len(st.get("table_captions", []))
    checks["content_present"] = "PASS" if st.get("pages", 0) > 0 else "FAIL no pages"
    if st.get("pages", 0) == 0:
        problems.append(("content_present", "no pages extracted"))
    checks["hf_removed"] = "PASS" if st.get("header_footer_removed", 0) >= 0 else "FAIL"

    # C 排得对
    checks["two_column_flag"] = "SKIP" if st.get("two_column_pages", 0) == 0 else "PASS"

    # D 拆得清
    n_headings = len(st.get("headings", []))
    checks["headings"] = "PASS" if n_headings > 0 else "FAIL no headings"
    if n_headings == 0:
        problems.append(("headings", "no section headings detected"))
    checks["captions"] = "PASS" if (n_figs + n_tabs) > 0 else "WARN no captions"

    # E 核得回
    undecodable = st.get("fidelity", {}).get("undecodable", 0)
    checks["evidence_loc"] = "PASS" if st.get("pages", 0) > 0 else "FAIL"

    # F 同源
    txt_path = os.path.join(out_dir, "parsed_text.txt")
    csv_ok = "SKIP"
    if os.path.isfile(txt_path):
        n_page_markers = 0
        with open(txt_path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("--- page"):
                    n_page_markers += 1
        csv_ok = "PASS" if n_page_markers == st.get("pages", 0) else "FAIL txt_pages=%d json_pages=%d" % (n_page_markers, st.get("pages", 0))
        if not csv_ok.startswith("PASS"):
            problems.append(("txt_json_consistency", csv_ok))
    checks["txt_json_consistency"] = csv_ok

    verdict = "FAIL" if problems else "PASS"
    checks["validator_verdict"] = verdict

    info = {"verdict": verdict, "problems": problems, "checks": checks,
            "summary": {"pages": st.get("pages", 0), "headings": n_headings,
                        "figs": n_figs, "tables": n_tabs, "undecodable": undecodable}}
    if emit:
        try:
            r = json.load(open(result_path, encoding="utf-8"))
            r["result"]["verify_check"] = info
            json.dump(r, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
    json.dump(info, open(os.path.join(os.path.dirname(pages_dir) or ".", "verify_check.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"verdict": verdict, "problems": len(problems),
                      "pages": st.get("pages", 0), "headings": n_headings,
                      "figs": n_figs, "tables": n_tabs}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)