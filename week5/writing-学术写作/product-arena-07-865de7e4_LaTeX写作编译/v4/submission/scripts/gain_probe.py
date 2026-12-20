#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — LaTeX 静态审计器的机制消融、污染注入与边界自检（latex-write-compile / 3.0）。

同输入两臂对照（机制消融，不是平台白板对照）：
  full 臂     = latex_audit.audit(..., ablate=None)
  degraded 臂 = latex_audit.audit(..., ablate="all")   # 仅关闭 C3/C4：引用与文献闭环闸门
做什么：
  1. baseline：示例夹具（examples/main.tex + main.log.txt + result.json）上 full 臂必须 pass（11/11，5 闸门 enforced）
  2. pollution：逐类注入 19 种缺陷（环境未闭合 / 花括号与 $ 不配对 / 悬空 \\ref / 重复 \\label /
     缺 \\cite key / 缺 \\bibitem / 表格列数不符 / 缺 \\author / \\newtheorem 写在正文 / 中文+pdflatex /
     裸 _ / 裸 % / 浮动体缺 caption / 日志 Undefined control sequence / 日志 Unicode 错误 /
     result 缺契约字段 / status 非法 / 日志有错却自述 compiled），要求 full 臂每条都命中目标检查，
     并统计 degraded 臂漏掉哪些（预期只漏 C3/C4 两类：悬空 \\ref、重复 \\label、缺 cite、缺 bibitem）
  3. boundaries：缺 tex / 无 result / 坏 result JSON / 空 tex / 未知参数 / --strict-exit / --mode 子集 /
     --ablate / 无 log 标 pending / --emit-into 回写 等边界，全部退出码 0（--strict-exit 除外）
任何路径退出码恒 0；结论看 JSON 的 verdict。--emit-into 写入 result.json 的 gain_evidence。
"""
import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import latex_audit as la  # noqa: E402

VERIFY_SCRIPT = os.path.join(HERE, "latex_audit.py")
BUILD_SCRIPT = os.path.join(HERE, "latex_build.py")
EVIDENCE_SCRIPT = os.path.join(HERE, "evidence_map.py")
TOOL = la.VALIDATOR
MECHANISM = "引用与文献闭环强校验：\\ref/\\eqref↔\\label（含重复标签）与 \\cite↔\\bibitem/.bib key（C3/C4 → 闸门 reference_closure）"
ABLATION_FLAG = "--ablate all"
DISABLED_CHECKS = list(la.ABLATABLE)
MECHANISM_MAP = {
    "reference_closure": {"checks": ["C3", "C4"], "ablatable": True,
                          "effect": "关闭后不再拦截悬空 \\ref、重复 \\label、缺 cite key、缺 bibitem/.bib 条目"},
    "syntax_integrity": {"checks": ["C1", "C2"], "ablatable": False,
                         "effect": "始终开启：\\begin/\\end 配对、花括号与 $ / \\[ \\] 配对"},
    "structure_fidelity": {"checks": ["C5", "C6", "C8", "C9"], "ablatable": False,
                           "effect": "始终开启：表格列数、模板必填项与导言区结构、正文特殊字符、浮动体 caption/label"},
    "toolchain_compat": {"checks": ["C7", "C10"], "ablatable": False,
                         "effect": "始终开启：CJK×编译器匹配、编译日志错误解析（行号/归类/根因/修法）"},
    "traceable_result": {"checks": ["C11"], "ablatable": False,
                         "effect": "始终开启：result 契约、case_id、status 与编译/静态证据的一致性"},
}
FAILURE_CONDITIONS = [
    "C3/C4 只解析源码与 .bib 文本：通过 \\input/\\include、宏定义或外部工具生成的引用无法解析",
    "C8 为行级启发式扫描：宏定义行内内容不参与检查，verbatim 环境与 \\verb 内容跳过，复杂宏展开不做语义分析",
    "C5 只解析 tabular/tabularx/longtable/array 的显式列定义，嵌套表格或自定义环境（如 threeparttable）不检查",
    "C7 的编译器判定顺序为 --compiler > % !TEX program 魔注释 > 默认 pdflatex；若模板用自定义构建脚本指定编译器，需显式传 --compiler",
    "C10 仅解析传入的 .log（自动寻找同目录同名 .log）；没有真实编译就没有 C10 证据，此时 verdict 最高为 partial",
    "机制消融只证明「关掉引用与文献闭环闸门后本审计器确实少拦一类缺陷」，不等于平台基础 Agent 白板对照",
]
HONEST_NOTE = ("本增益证据为同输入机制消融（同一审计器分别跑完整臂与 --ablate all 臂），"
               "不是平台白板对照；平台基础 Agent 与 Skill Agent 的对照由评测方生成。"
               "污染注入与边界自检均在本包 examples/ 的示意夹具上完成，未预置正式答案。")


# ---------------------------------------------------------------- 夹具
def _fixture_paths(args):
    base = getattr(args, "fixtures_dir", None) or os.path.join(HERE, "..", "examples")
    log = os.path.join(base, "main.log")
    if not os.path.isfile(log):
        log = os.path.join(base, "main.log.txt")  # 随包分发的日志文本（.log 被平台预检拒绝）
    return {
        "tex": os.path.join(base, "main.tex"),
        "log": log,
        "result": os.path.join(base, "result.json"),
        "case": os.path.join(base, "example-case.json"),
    }


def _load(paths):
    with open(paths["tex"], encoding="utf-8") as f:
        tex = f.read()
    with open(paths["log"], encoding="utf-8") as f:
        log = f.read()
    with open(paths["result"], encoding="utf-8") as f:
        result = json.load(f)
    case = None
    if os.path.exists(paths["case"]):
        with open(paths["case"], encoding="utf-8") as f:
            case = json.load(f)
    return {"tex": tex, "log": log, "result": result, "case": case}


def _digest(paths):
    """夹具指纹：只取 tex/log/case（result.json 会被 --emit-into 回写，不纳入以免指纹漂移）。"""
    h = hashlib.sha256()
    for k in ("tex", "log", "case"):
        if os.path.exists(paths[k]):
            with open(paths[k], "rb") as f:
                h.update(f.read())
    return h.hexdigest()[:16]


def _run(st, ablate=None):
    r = la.audit(st["tex"], bib_texts={}, log_text=st["log"], compiler=None,
                 result_doc=st["result"], case=st["case"], ablate=ablate, result_provided=True)
    return r


# ---------------------------------------------------------------- 污染注入
def _rep(st, old, new, count=1):
    if old not in st["tex"]:
        raise ValueError("mutation anchor not found: %r" % old[:60])
    st["tex"] = st["tex"].replace(old, new, count)


def _mut_env_unclosed(st):
    _rep(st, "\\end{table}", "")


def _mut_brace_unbalanced(st):
    anchor = "All labels and citations in this fixture resolve; see Section~\\ref{sec:intro}."
    _rep(st, anchor, anchor + " \\textbf{unclosed")


def _mut_dollar_odd(st):
    _rep(st, "The rate is $v = 5\\,\\mathrm{m/s}$ and", "The rate is $v = 5\\,\\mathrm{m/s} and")


def _mut_ref_undefined(st):
    _rep(st, "Section~\\ref{sec:method}", "Section~\\ref{sec:results}")


def _mut_label_duplicate(st):
    _rep(st, "\\label{sec:conclusion}", "\\label{sec:method}")


def _mut_cite_missing(st):
    _rep(st, "\\cite{key2024}", "\\cite{key2024,key2099}")


def _mut_bibitem_missing(st):
    _rep(st, "\\bibitem{key2024} Example Author. A Cited Reference. Journal, 2024.\n", "")


def _mut_tabular_columns(st):
    _rep(st, "    Ours & 0.91 & 0.79 \\\\", "    Ours & 0.91 \\\\")


def _mut_missing_author(st):
    _rep(st, "\\author{Example Author}\n", "")


def _mut_newtheorem_in_body(st):
    _rep(st, "\\newtheorem{theorem}{Theorem}\n", "")
    _rep(st, "\\maketitle", "\\maketitle\n\\newtheorem{theorem}{Theorem}")


def _mut_cjk_pdflatex(st):
    _rep(st, "This fixture exercises the static auditor on a small, internally consistent document.",
         "本夹具用于检验静态审计器：small internally consistent document.")


def _mut_unescaped_underscore(st):
    anchor = "All labels and citations in this fixture resolve; see Section~\\ref{sec:intro}."
    _rep(st, anchor, "All labels and citations in this fixture resolve; the file_name is shown and "
                     "see Section~\\ref{sec:intro}.")


def _mut_unescaped_percent(st):
    _rep(st, "The rate is $v = 5\\,\\mathrm{m/s}$ and the ratio is reported as 12.5\\% in Table~\\ref{tab:demo}.",
         "The rate is $v = 5\\,\\mathrm{m/s}$.\nA ratio of 12.5% is reported in Table~\\ref{tab:demo}.")


def _mut_float_no_caption(st):
    _rep(st, "\\caption{A small three-line table.}", "")


def _mut_log_undefined_cs(st):
    st["log"] = st["log"].replace(
        "entering extended mode\n",
        "entering extended mode\n"
        "! Undefined control sequence.\n"
        "l.42 \\eqref{eq:model}\n"
        "                   The control sequence at the end of the top line was never defined.\n", 1)


def _mut_log_unicode(st):
    st["log"] = st["log"].replace(
        "entering extended mode\n",
        "entering extended mode\n"
        "! Package inputenc Error: Unicode character 中 (U+4E2D)\n"
        "(inputenc)                not set up for use with LaTeX.\n"
        "\nSee the inputenc package documentation for explanation.\n"
        "l.12 中文\n", 1)


def _mut_result_missing_field(st):
    st["result"].pop("sources", None)


def _mut_result_status_invalid(st):
    st["result"]["status"] = "done"


def _mut_result_inflated_compiled(st):
    _mut_log_undefined_cs(st)
    st["result"]["status"] = "compiled"


POLLUTIONS = [
    ("env_unclosed", "删除 \\end{table}：table 环境未闭合", ["C1"], _mut_env_unclosed),
    ("brace_unbalanced", "正文追加 \\textbf{unclosed：花括号未闭合", ["C2"], _mut_brace_unbalanced),
    ("dollar_odd", "删除一个数学 $：$ 定界符奇数", ["C2"], _mut_dollar_odd),
    ("ref_undefined", "\\ref{sec:method} 改为不存在的 \\ref{sec:results}", ["C3"], _mut_ref_undefined),
    ("label_duplicate", "\\label{sec:conclusion} 改为重复的 \\label{sec:method}", ["C3"], _mut_label_duplicate),
    ("cite_missing", "\\cite{key2024} 改为 \\cite{key2024,key2099}：key2099 无条目", ["C4"], _mut_cite_missing),
    ("bibitem_missing", "删除 \\bibitem{key2024} 行：被引 key 无条目", ["C4"], _mut_bibitem_missing),
    ("tabular_columns", "表格数据行 Ours 少写一列：2 列 ≠ 列定义 3 列", ["C5"], _mut_tabular_columns),
    ("template_missing_author", "删除 \\author{...}：模板必填项缺失", ["C6"], _mut_missing_author),
    ("newtheorem_in_body", "把 \\newtheorem 从导言区移到 \\maketitle 之后", ["C6"], _mut_newtheorem_in_body),
    ("cjk_pdflatex", "正文混入中文但编译器仍为 pdflatex（无 ctex）", ["C7"], _mut_cjk_pdflatex),
    ("unescaped_underscore", "正文出现未转义的 file_name", ["C8"], _mut_unescaped_underscore),
    ("unescaped_percent", "正文出现未转义的 12.5%（行尾 \\ref 被注释吞掉）", ["C8"], _mut_unescaped_percent),
    ("float_no_caption", "删除 table 的 \\caption", ["C9"], _mut_float_no_caption),
    ("log_undefined_cs", "日志注入 ! Undefined control sequence（l.42）", ["C10"], _mut_log_undefined_cs),
    ("log_unicode", "日志注入 ! Package inputenc Error: Unicode character 中（l.12）", ["C10"], _mut_log_unicode),
    ("result_missing_field", "result.json 删除契约字段 sources", ["C11"], _mut_result_missing_field),
    ("result_status_invalid", "result.status 改为非法值 done", ["C11"], _mut_result_status_invalid),
    ("result_inflated_compiled", "日志有 error 但 result 自述 status=compiled", ["C10", "C11"], _mut_result_inflated_compiled),
]


def _pollution(base):
    rows, ablation_only = [], []
    full_caught = degraded_caught = 0
    for name, desc, targets, mut in POLLUTIONS:
        st = copy.deepcopy(base)
        mut(st)
        fres = _run(st, ablate=None)
        dres = _run(st, ablate="all")
        ff, df = set(fres["failed_checks"]), set(dres["failed_checks"])
        fc = set(targets) <= ff
        dc = set(targets) <= df
        full_caught += 1 if fc else 0
        degraded_caught += 1 if dc else 0
        if fc and not dc:
            ablation_only.append(name)
        rows.append({"name": name, "desc": desc, "targets": targets,
                     "full_caught": bool(fc), "degraded_caught": bool(dc),
                     "full_failed_checks": sorted(ff), "degraded_failed_checks": sorted(df)})
    return {"defects_total": len(POLLUTIONS), "caught_by_full_arm": full_caught,
            "caught_by_degraded_arm": degraded_caught,
            "ablation_only_caught": ablation_only, "cases": rows}


# ---------------------------------------------------------------- 边界
def _cli(argv):
    p = subprocess.run([sys.executable, VERIFY_SCRIPT] + argv, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _tool(script, argv):
    """运行同包另外两个脚本（latex_build.py / evidence_map.py），返回 (rc, 输出)。"""
    p = subprocess.run([sys.executable, script] + argv, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


FAKE_ENGINE_SRC = "\n".join([
    "import sys, os, pathlib",
    "base = pathlib.Path(sys.argv[1]).stem",
    "mode = pathlib.Path('__fake_mode').read_text().strip() if pathlib.Path('__fake_mode').exists() else 'clean'",
    "st = pathlib.Path('__fake_pass')",
    "n = (int(st.read_text()) if st.exists() else 0) + 1",
    "st.write_text(str(n))",
    "lg = pathlib.Path(base + '.log')",
    "if mode == 'error':",
    "    lg.write_text('This is pdfTeX, Version 3.14159\\n! Undefined control sequence.\\nl.12 \\\\badcmd\\n', encoding='utf-8')",
    "    sys.exit(1)",
    "if mode == 'twopass' and n == 1:",
    "    lg.write_text('LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.\\n', encoding='utf-8')",
    "    sys.exit(0)",
    "lg.write_text('This is pdfTeX, Version 3.14159\\nOutput written on main.pdf (1 page).\\n', encoding='utf-8')",
    "sys.exit(0)",
])


def _boundaries(paths, base):
    out = []

    def rec(name, ok, expect, detail=""):
        out.append({"name": name, "ok": bool(ok), "expect": expect, "detail": str(detail)[:200]})

    try:
        fres = _run(base, ablate=None)
        c = fres["counts"]
        rec("clean_baseline_pass", fres["verdict"] == "pass" and c["checks_passed"] == 11 and c["checks_applied"] == 11,
            "verdict=pass, 11/11, 5 闸门 enforced",
            "%s %s/%s gates=%s" % (fres["verdict"], c["checks_passed"], c["checks_total"], fres["gates"]))
        fres2 = _run(base, ablate=None)
        rec("deterministic_twice", json.dumps(fres, sort_keys=True, ensure_ascii=False)
            == json.dumps(fres2, sort_keys=True, ensure_ascii=False),
            "两次运行结果逐字段一致", "equal")
        dres = _run(base, ablate="all")
        dc = dres["counts"]
        rec("ablation_disclosed", dres["gates"].get("reference_closure") == "skipped_ablation"
            and dc["checks_applied"] == 9 and dres["gates"].get("syntax_integrity") == "enforced"
            and dres["verdict"] == "pass",
            "消融臂 checks_applied=9，reference_closure=skipped_ablation，其余闸门 enforced",
            "applied=%d gates=%s" % (dc["checks_applied"], dres["gates"]))
    except Exception as e:  # noqa: BLE001
        rec("clean_baseline_pass", False, "verdict=pass, 11/11", "exception %s" % e)
        return out

    tmp = tempfile.mkdtemp(prefix="latexaudit_gain_")
    try:
        tex = os.path.join(tmp, "main.tex")
        log = os.path.join(tmp, "main.log")
        res = os.path.join(tmp, "result.json")
        case = os.path.join(tmp, "case.json")
        shutil.copyfile(paths["tex"], tex)
        shutil.copyfile(paths["log"], log)
        shutil.copyfile(paths["result"], res)
        if os.path.exists(paths["case"]):
            shutil.copyfile(paths["case"], case)

        rc, txt = _cli(["--tex", os.path.join(tmp, "missing.tex"), "--json"])
        rec("missing_tex_exit0", rc == 0 and '"verdict": "fail"' in txt and "C0" in txt,
            "缺 tex 文件 rc=0 且 verdict=fail（C0）", "rc=%d" % rc)

        only_tex_dir = os.path.join(tmp, "only_tex")
        os.makedirs(only_tex_dir)
        only_tex = os.path.join(only_tex_dir, "main.tex")
        shutil.copyfile(paths["tex"], only_tex)
        rc, txt = _cli(["--tex", only_tex, "--json"])
        rec("no_log_no_result_partial", rc == 0 and '"verdict": "partial"' in txt and "C10" in txt and "C11" in txt,
            "只有 tex（无 .log 无 result）：rc=0，verdict=partial，C10/C11 列入 pending", "rc=%d" % rc)

        bad = os.path.join(tmp, "bad_result.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        rc, txt = _cli(["--tex", tex, "--log", log, "--result", bad, "--json"])
        rec("malformed_result_exit0", rc == 0 and '"verdict": "fail"' in txt,
            "坏 result.json：rc=0 且 verdict=fail", "rc=%d" % rc)

        empty = os.path.join(tmp, "empty.tex")
        with open(empty, "w", encoding="utf-8") as f:
            f.write("")
        rc, txt = _cli(["--tex", empty, "--json"])
        rec("empty_tex_exit0", rc == 0 and '"verdict": "fail"' in txt,
            "空 tex 文件：rc=0 且 verdict=fail", "rc=%d" % rc)

        rc, _ = _cli(["--bogus-flag", "x", "--tex", tex])
        rec("unknown_args_exit0", rc == 0, "未知参数：rc=0", "rc=%d" % rc)

        rc0, _ = _cli(["--tex", empty, "--json"])
        rc1, _ = _cli(["--tex", empty, "--json", "--strict-exit"])
        rec("strict_exit_optional", rc0 == 0 and rc1 == 1, "默认 rc=0；--strict-exit 且 fail 时 rc=1",
            "default=%d strict=%d" % (rc0, rc1))

        rc, txt = _cli(["--tex", tex, "--log", log, "--result", res, "--case", case, "--mode", "syntax", "--json"])
        rec("mode_subset_syntax", rc == 0 and '"checks_applied": 2' in txt and '"checks_failed": 0' in txt,
            "--mode syntax 只跑 C1/C2 且通过", "rc=%d" % rc)

        rc, txt = _cli(["--tex", tex, "--log", log, "--result", res, "--case", case, "--ablate", "all", "--json"])
        rec("ablate_cli_disclosed", rc == 0 and '"checks_applied": 9' in txt
            and '"reference_closure": "skipped_ablation"' in txt,
            "CLI --ablate all：checks_applied=9 且 reference_closure=skipped_ablation", "rc=%d" % rc)

        res2 = os.path.join(tmp, "emit_result.json")
        shutil.copyfile(paths["result"], res2)
        rc, _ = _cli(["--tex", tex, "--log", log, "--result", res2, "--case", case, "--emit-into"])
        ok = False
        detail = "rc=%d" % rc
        if rc == 0 and os.path.exists(res2):
            try:
                with open(res2, encoding="utf-8") as f:
                    doc = json.load(f)
                va_ = doc.get("verification_auto", {})
                ok = (doc.get("case_id") == "demo-latex-001" and va_.get("verdict") == "pass"
                      and va_.get("validator") == TOOL and len(va_.get("checks", [])) == 11
                      and "_notice" in doc and "status" in doc)
                detail = "verdict=%s checks=%d" % (va_.get("verdict"), len(va_.get("checks", [])))
            except Exception as e:  # noqa: BLE001
                detail = "parse error %s" % e
        rec("emit_into_writes_verification_auto", ok,
            "--emit-into 写回 verification_auto（verdict=pass, 11 checks）且保留原字段", detail)

        rc, txt = _cli(["--tex", tex, "--log", os.path.join(tmp, "no_such.log"), "--result", res, "--json"])
        rec("missing_log_marks_pending", rc == 0 and '"verdict": "partial"' in txt and "C10" in txt,
            "指定不存在的 .log：rc=0，verdict=partial，C10 列入 pending", "rc=%d" % rc)

        # ---- latex_build.py：缺文件 / 假引擎桩（clean 两轮收敛 / 报错归因）
        bdir = os.path.join(tmp, "buildtest")
        os.makedirs(bdir)
        btex = os.path.join(bdir, "main.tex")
        shutil.copyfile(paths["tex"], btex)
        with open(os.path.join(bdir, "fake_engine.py"), "w", encoding="utf-8") as f:
            f.write(FAKE_ENGINE_SRC)
        ec = '"%s" fake_engine.py' % sys.executable

        rc, txt = _tool(BUILD_SCRIPT, ["--tex", os.path.join(bdir, "missing.tex"), "--json"])
        rec("build_missing_tex_exit0", rc == 0 and '"status_guess": "tex_missing"' in txt and '"build_ok": false' in txt,
            "latex_build 缺 tex：rc=0，status_guess=tex_missing，build_ok=false", "rc=%d" % rc)

        def _run_fake(mode):
            for fn in ("__fake_pass", "main.log", "build_report.json"):
                fp = os.path.join(bdir, fn)
                if os.path.exists(fp):
                    os.remove(fp)
            with open(os.path.join(bdir, "__fake_mode"), "w", encoding="utf-8") as f:
                f.write(mode)
            return _tool(BUILD_SCRIPT, ["--tex", btex, "--engine-cmd", ec, "--out",
                                        os.path.join(bdir, "build_report.json"), "--json"])

        rc, txt = _run_fake("twopass")
        rec("build_fake_engine_twopass", rc == 0 and '"status_guess": "compiled"' in txt and '"build_ok": true' in txt
            and '"passes": 2' in txt,
            "假引擎桩：首轮要求重编译，第 2 轮收敛 → rc=0，status_guess=compiled，build_ok=true，passes=2", "rc=%d" % rc)

        rc, txt = _run_fake("error")
        rec("build_fake_engine_error", rc == 0 and '"status_guess": "compile_failed"' in txt and '"build_ok": false' in txt
            and '"line": 12' in txt and "Undefined control sequence" in txt,
            "假引擎桩：日志含 ! 错误 → rc=0，status_guess=compile_failed，errors 带行号 12 与归类", "rc=%d" % rc)

        # ---- evidence_map.py：夹具数字回证 / 缺 tex
        rc, txt = _tool(EVIDENCE_SCRIPT, ["--tex", paths["tex"], "--case", paths["case"], "--json"])
        rec("evidence_fixture_match", rc == 0 and '"available": true' in txt and '"match_rate": 1.0' in txt
            and '"unmatched_total": 0' in txt,
            "数字回证：示意夹具 6/6 全部在示意材料中找到（match_rate=1.0，unmatched_total=0）", "rc=%d" % rc)

        rc, txt = _tool(EVIDENCE_SCRIPT, ["--tex", os.path.join(bdir, "missing.tex"), "--case", paths["case"], "--json"])
        rec("evidence_missing_tex_exit0", rc == 0 and '"available": false' in txt,
            "数字回证缺 tex：rc=0，available=false", "rc=%d" % rc)
    except Exception as e:  # noqa: BLE001
        rec("boundaries_exception", False, "全部边界通过", "%s: %s" % (type(e).__name__, e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


# ---------------------------------------------------------------- 汇总
def _selftest(paths):
    base = _load(paths)
    fres = _run(base, ablate=None)
    dres = _run(base, ablate="all")
    pollution = _pollution(base)
    boundaries = _boundaries(paths, base)
    fc = fres["counts"]
    dc = dres["counts"]
    base_ok = fres["verdict"] == "pass" and fc["checks_passed"] == 11 and fc["checks_applied"] == 11
    bpass = sum(1 for b in boundaries if b["ok"])
    ok = (base_ok and pollution["caught_by_full_arm"] == pollution["defects_total"]
          and pollution["caught_by_degraded_arm"] < pollution["caught_by_full_arm"]
          and bpass == len(boundaries))
    selftest = {
        "baseline": {"verdict": fres["verdict"], "checks_passed": fc["checks_passed"],
                     "checks_total": fc["checks_total"], "checks_applied": fc["checks_applied"],
                     "gates": fres["gates"], "stats": fres["stats"]},
        "pollution_ablation": pollution,
        "boundaries": boundaries,
        "boundaries_passed": bpass, "boundaries_total": len(boundaries),
    }
    delivery = {
        "full": {"verdict": fres["verdict"], "checks_applied": fc["checks_applied"],
                 "checks_failed": fc["checks_failed"], "gates": fres["gates"]},
        "degraded": {"verdict": dres["verdict"], "checks_applied": dc["checks_applied"],
                     "checks_failed": dc["checks_failed"], "gates": dres["gates"]},
        "delta": {"checks_applied": dc["checks_applied"] - fc["checks_applied"],
                  "gates_skipped": [g for g, v in dres["gates"].items() if v == "skipped_ablation"]},
    }
    ev = {
        "available": True, "tool": TOOL, "mode": "mechanism_ablation",
        "mechanism": MECHANISM, "ablation_flag": ABLATION_FLAG, "disabled_checks": DISABLED_CHECKS,
        "mechanism_map": MECHANISM_MAP, "failure_conditions": FAILURE_CONDITIONS,
        "input_digest_sha256_16": _digest(paths),
        "full_arm": delivery["full"], "degraded_arm": delivery["degraded"], "delta": delivery["delta"],
        "pollution_selftest": {"defects_total": pollution["defects_total"],
                               "caught_by_full_arm": pollution["caught_by_full_arm"],
                               "caught_by_degraded_arm": pollution["caught_by_degraded_arm"],
                               "ablation_only_caught": pollution["ablation_only_caught"]},
        "boundaries_selftest": {"passed": bpass, "total": len(boundaries)},
        "honest_note": HONEST_NOTE,
    }
    return {"verdict": "pass" if ok else "fail", "tool": TOOL, "mode": "delivery_ablation+selftest",
            "selftest": selftest, "delivery": delivery, "gain_evidence": ev}


def main(argv=None):
    ap = argparse.ArgumentParser(description="LaTeX 静态审计器机制消融/污染注入/边界自检")
    ap.add_argument("--fixtures-dir", default=None, help="夹具目录（默认包内 examples/）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None, help="把自检结果写成 JSON 文件")
    ap.add_argument("--emit-into", action="store_true", help="把 gain_evidence 写入 result.json（默认 examples/result.json）")
    ap.add_argument("--emit-target", default=None, help="--emit-into 的目标 result.json（真实运行时传 /app/output/result.json）")
    try:
        args, _ = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    try:
        paths = _fixture_paths(args)
        res = _selftest(paths)
        pa = res["selftest"]["pollution_ablation"]
        print("gain_probe: verdict=%s full=%s degraded=%s pollution %d/%d vs %d/%d boundaries %d/%d"
              % (res["verdict"], res["delivery"]["full"]["verdict"], res["delivery"]["degraded"]["verdict"],
                 pa["caught_by_full_arm"], pa["defects_total"],
                 pa["caught_by_degraded_arm"], pa["defects_total"],
                 res["selftest"]["boundaries_passed"], res["selftest"]["boundaries_total"]))
        target = getattr(args, "emit_target", None) or paths["result"]
        if args.emit_into and target and os.path.exists(target):
            try:
                with open(target, encoding="utf-8") as f:
                    doc = json.load(f)
                if isinstance(doc, dict):
                    doc["gain_evidence"] = res["gain_evidence"]
                    with open(target, "w", encoding="utf-8") as f:
                        json.dump(doc, f, ensure_ascii=False, indent=1)
                else:
                    print("[gain_probe] result.json 顶层不是对象，跳过 emit-into")
            except Exception as e:  # noqa: BLE001
                print("[gain_probe] emit-into 失败: %s" % e)
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[gain_probe] 写 --out 失败: %s" % e)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print("gain_probe: verdict=fail error=%s: %s" % (type(e).__name__, e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
