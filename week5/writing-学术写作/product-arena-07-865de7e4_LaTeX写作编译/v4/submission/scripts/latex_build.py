#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""latex_build.py — LaTeX 编译-修复闭环执行器（latex-write-compile / 4.0）。

零第三方依赖（纯标准库）。在「有 TeX 发行版」的运行环境里：
  1) 探测可用引擎（latexmk / xelatex / lualatex / pdflatex）；
  2) 选择引擎：--compiler > 源文件 `% !TEX program` 魔注释 > 有 CJK 用 xelatex 否则 pdflatex；
  3) 自动跑编译与必要轮次（含 bibtex/biber），单次编译超时保护；
  4) 解析 .log（复用 latex_audit.parse_log），输出结构化诊断；
  5) `--emit-into` 把 build_auto 写回 result.json（只写自己的键，不覆盖其它字段）。

没有 TeX 的环境（如只装 python3 的沙箱）：不假装编译成功，返回
status_guess="no_tex"、build_ok=false，退出码仍为 0，由上层写 degraded_static_check。

平台若提供包装式编译工具（如 latex-compiler），可用 --engine-cmd "<命令>" 接入同一循环：
脚本只负责轮次、超时与日志解析，具体调用交给该命令（追加 <tex 文件名> 作为最后一个参数）。

任何路径退出码恒 0（结论看 JSON 的 status_guess / build_ok / errors）；
仅当显式加 --strict-exit 且 status_guess 为 compile_failed/timeout 时返回 1。

用法：
  python3 scripts/latex_build.py --tex /app/output/main.tex --out /app/work/build_report.json --json
  python3 scripts/latex_build.py --tex /app/output/main.tex --result /app/output/result.json --emit-into
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import traceback

sys.dont_write_bytecode = True  # 不在 scripts/ 里留下 __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import latex_audit as _la
except Exception:  # noqa: BLE001
    _la = None

TOOL = "latex-write-compile/build/4.0"
ENGINES = ("latexmk", "xelatex", "lualatex", "pdflatex")
MAGIC_RE = re.compile(r"^\s*%+\s*!TEX\s+(?:TS\s*)?program\s*=\s*([A-Za-z0-9_\-]+)", re.I)
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")
LATEXMK_FLAG = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}


# ---------------------------------------------------------------- 工具
def _read_text(path):
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def _strip_comments(tex):
    """去掉未转义的 % 注释（注释里的中文不算正文 CJK）。"""
    out = []
    for line in tex.split("\n"):
        res, i, n = [], 0, len(line)
        while i < n:
            c = line[i]
            if c == "\\" and i + 1 < n:
                res.append(line[i:i + 2])
                i += 2
                continue
            if c == "%":
                break
            res.append(c)
            i += 1
        out.append("".join(res))
    return "\n".join(out)


def _split_cmd(cmd):
    """把 --engine-cmd 拆成 argv；Windows 下保留反斜杠路径。"""
    if not cmd:
        return []
    if os.name == "nt":
        parts = shlex.split(cmd, posix=False)
    else:
        parts = shlex.split(cmd)
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def _first_line(text, limit=160):
    for ln in (text or "").split("\n"):
        s = ln.strip()
        if s:
            return s[:limit]
    return None


def _run(argv, cwd, timeout):
    """返回 (rc, elapsed, timed_out, out_head)。所有异常都折算成结构化结果。"""
    t0 = time.time()
    try:
        p = subprocess.run(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=max(1, int(timeout)))
        out = p.stdout.decode("utf-8", errors="replace") if p.stdout else ""
        return p.returncode, time.time() - t0, False, out[:600]
    except subprocess.TimeoutExpired:
        return None, time.time() - t0, True, ""
    except Exception as e:  # noqa: BLE001
        return None, time.time() - t0, False, "spawn_error: %s" % e


def _parse_log_text(log_path):
    if _la is not None and os.path.isfile(log_path):
        try:
            return _la.parse_log(_read_text(log_path))
        except Exception:  # noqa: BLE001
            pass
    return {"log_provided": False, "errors": [], "undefined_refs": [], "undefined_cites": [],
            "rerun_needed": False, "overfull_count": 0, "other_warnings": [], "log_ok": None,
            "errors_total": 0, "warnings_total": 0}


def _engine_version(path):
    rc, _el, to, out = _run([path, "--version"], os.getcwd(), 10)
    if to:
        return None
    return _first_line(out)


def _choose_bib(workdir, stem):
    """根据 aux/bcf 判断需要 bibtex 还是 biber；不需要则 None。"""
    if os.path.isfile(os.path.join(workdir, stem + ".bcf")) and shutil.which("biber"):
        return "biber"
    aux = os.path.join(workdir, stem + ".aux")
    if os.path.isfile(aux) and "\\bibdata" in _read_text(aux) and shutil.which("bibtex"):
        return "bibtex"
    return None


# ---------------------------------------------------------------- 主流程
def build(tex_path, workdir=None, compiler=None, engine_cmd=None, bib_runner="auto",
          max_passes=4, timeout=120):
    tex_path = os.path.abspath(tex_path) if tex_path else ""
    workdir = os.path.abspath(workdir or os.path.dirname(tex_path) or ".")
    tex_name = os.path.basename(tex_path)
    stem = os.path.splitext(tex_name)[0]
    log_path = os.path.join(workdir, stem + ".log")
    rep = {
        "tool": TOOL,
        "available": False,
        "tex": tex_path,
        "tex_exists": bool(tex_path and os.path.isfile(tex_path)),
        "workdir": workdir,
        "engine": None,
        "engine_path": None,
        "engine_version": None,
        "engines_probed": {e: bool(shutil.which(e)) for e in ENGINES},
        "cjk_detected": False,
        "magic_compiler": None,
        "bib_tool": None,
        "max_passes": int(max_passes),
        "timeout_s": int(timeout),
        "passes": 0,
        "commands": [],
        "elapsed_total_s": 0.0,
        "log_path": log_path,
        "log_present": False,
        "log_ok": None,
        "errors": [],
        "undefined_refs": [],
        "undefined_cites": [],
        "rerun_needed": False,
        "overfull_count": 0,
        "build_ok": False,
        "status_guess": "tex_missing",
        "notes": [],
    }
    if not rep["tex_exists"]:
        rep["notes"].append("tex 文件不存在：%s（检查路径与文件名，再运行）" % tex_path)
        return rep

    tex_text = _read_text(tex_path)
    rep["cjk_detected"] = bool(CJK_RE.search(_strip_comments(tex_text)))
    for ln in tex_text.split("\n")[:15]:
        m = MAGIC_RE.match(ln)
        if m:
            rep["magic_compiler"] = m.group(1).strip()
            break

    # ---- 选择引擎
    custom = _split_cmd(engine_cmd)
    chosen = None
    if custom:
        exe = shutil.which(custom[0]) or (custom[0] if os.path.isfile(custom[0]) else None)
        if exe and (os.path.isfile(exe) or os.path.isabs(exe)):
            chosen = "custom"
            rep["engine"] = "custom:" + os.path.basename(custom[0])
            rep["engine_path"] = exe
            rep["engine_version"] = _engine_version(exe) if os.path.basename(exe) != "latexmk" else None
        else:
            rep["notes"].append("--engine-cmd 的首个可执行文件未找到：%s" % custom[0])

    explicit = bool(compiler or rep["magic_compiler"])
    want = (compiler or rep["magic_compiler"] or ("xelatex" if rep["cjk_detected"] else "pdflatex")).lower()
    if want in ("latexmk",) and not rep["engines_probed"].get("latexmk"):
        want = "xelatex" if rep["cjk_detected"] else "pdflatex"
    if chosen is None:
        order = [want] + [e for e in ("xelatex", "lualatex", "pdflatex") if e != want]
        if rep["cjk_detected"] and not explicit:
            order = [e for e in order if e != "pdflatex"]  # 中文正文自动选型时不落到 pdflatex
        for e in order:
            if rep["engines_probed"].get(e):
                chosen, rep["engine"], rep["engine_path"] = e, e, shutil.which(e)
                break
        if chosen and chosen != want:
            rep["notes"].append("首选引擎 %s 不可用，改用 %s" % (want, chosen))
        if chosen:
            rep["engine_version"] = _engine_version(rep["engine_path"])

    if chosen is None and not custom:
        rep["status_guess"] = "no_tex"
        rep["notes"].append("未找到任何 TeX 引擎（探测 %s）；无 TeX 时不得声称 compiled，应写 degraded_static_check 并注明未经真实编译验证"
                            % "/".join(ENGINES))
        return rep
    if chosen is None:
        rep["status_guess"] = "no_tex"
        rep["notes"].append("无可用的编译引擎；若平台提供 latex-compiler 包装工具，请核对 --engine-cmd 的路径")
        return rep
    rep["available"] = True

    # ---- 清掉旧日志，避免把上一次的 log 当成这次结果
    if os.path.isfile(log_path):
        try:
            os.remove(log_path)
        except OSError:
            pass

    t_start = time.time()
    last_rc = 0
    timed_out = False
    bib_done = False
    passes = 0
    li = _parse_log_text(log_path)

    def _argv_for_pass(pass_no):
        if chosen == "custom":
            return custom + [tex_name]
        if chosen == "latexmk":
            flag = LATEXMK_FLAG.get(want, "-pdf")
            return [rep["engine_path"], flag, "-interaction=nonstopmode", "-file-line-error",
                    "-halt-on-error", tex_name]
        return [rep["engine_path"], "-interaction=nonstopmode", "-file-line-error", "-halt-on-error", tex_name]

    for pass_no in range(1, int(max_passes) + 1):
        argv = _argv_for_pass(pass_no)
        rc, el, to, out = _run(argv, workdir, timeout)
        passes = pass_no
        last_rc = rc
        rep["commands"].append({"cmd": argv, "rc": rc, "elapsed_s": round(el, 2), "timed_out": bool(to)})
        if to:
            timed_out = True
            rep["notes"].append("第 %d 轮编译超过 %ds 被中断；可二分注释大段内容或缩小文档后重试" % (pass_no, int(timeout)))
            break
        li = _parse_log_text(log_path)
        if rc is None and not os.path.isfile(log_path):
            rep["notes"].append("编译进程未能启动：%s" % out[:200])
            break
        if chosen == "latexmk":
            break  # latexmk 自己管轮次与 bib 工具
        # 第一轮后按需跑一次参考文献工具
        if pass_no == 1 and bib_runner != "none" and not bib_done:
            btool = _choose_bib(workdir, stem) if bib_runner == "auto" else bib_runner
            if btool in ("bibtex", "biber") and shutil.which(btool):
                brc, bel, bto, bout = _run([btool, stem], workdir, min(60, int(timeout)))
                rep["bib_tool"] = btool
                bib_done = True
                rep["commands"].append({"cmd": [btool, stem], "rc": brc, "elapsed_s": round(bel, 2), "timed_out": bool(bto)})
                if bto:
                    rep["notes"].append("%s 超时（60s）" % btool)
        if li["errors"]:
            break
        if pass_no >= 2 and not li["rerun_needed"] and not li["undefined_refs"] and not li["undefined_cites"]:
            break
        if pass_no == 1 and not li["rerun_needed"] and not li["undefined_refs"] and not li["undefined_cites"] and not bib_done:
            break  # 一轮即收敛

    rep["elapsed_total_s"] = round(time.time() - t_start, 2)
    rep["passes"] = passes
    rep["log_present"] = os.path.isfile(log_path)
    rep["log_ok"] = li.get("log_ok")
    rep["errors"] = li.get("errors") or []
    rep["undefined_refs"] = li.get("undefined_refs") or []
    rep["undefined_cites"] = li.get("undefined_cites") or []
    rep["rerun_needed"] = bool(li.get("rerun_needed"))
    rep["overfull_count"] = int(li.get("overfull_count") or 0)

    if timed_out:
        rep["status_guess"] = "timeout"
    elif rep["errors"]:
        rep["status_guess"] = "compile_failed"
        first = rep["errors"][0]
        rep["notes"].append("首条错误：%s（line=%s, %s）→ %s"
                            % (first.get("error", "")[:120], first.get("line"), first.get("category"), first.get("fix", "")[:100]))
    elif rep["log_present"] and rep["log_ok"] and (last_rc == 0 or chosen == "custom"):
        rep["status_guess"] = "compiled"
        rep["build_ok"] = True
    elif not rep["log_present"]:
        rep["status_guess"] = "compile_failed"
        rep["notes"].append("编译后未生成 .log（rc=%s）；检查引擎调用与工作目录" % last_rc)
    else:
        rep["status_guess"] = "compile_failed"
        if rep["undefined_refs"] or rep["undefined_cites"] or rep["rerun_needed"]:
            rep["notes"].append("仍有未定义引用/文献或需再编译（undef_refs=%d undef_cites=%d rerun=%s）"
                                % (len(rep["undefined_refs"]), len(rep["undefined_cites"]), rep["rerun_needed"]))
        if last_rc not in (0, None):
            rep["notes"].append("最后一轮编译 rc=%s 且日志未能归因，请直接查看 %s" % (last_rc, log_path))
    return rep


def _emit(rep, result_path):
    """把 build_auto 写回 result.json；只写自己的键。"""
    if not result_path:
        return "no_target"
    doc = None
    if os.path.isfile(result_path):
        try:
            with open(result_path, encoding="utf-8") as f:
                doc = json.load(f)
            if not isinstance(doc, dict):
                return "target_not_object"
        except Exception:  # noqa: BLE001
            return "target_parse_error"
    else:
        doc = {}
    doc["build_auto"] = {
        "tool": rep.get("tool"),
        "available": rep.get("available"),
        "engine": rep.get("engine"),
        "engine_version": rep.get("engine_version"),
        "engines_probed": rep.get("engines_probed"),
        "bib_tool": rep.get("bib_tool"),
        "passes": rep.get("passes"),
        "status_guess": rep.get("status_guess"),
        "build_ok": rep.get("build_ok"),
        "log_present": rep.get("log_present"),
        "log_ok": rep.get("log_ok"),
        "errors_total": len(rep.get("errors") or []),
        "errors": (rep.get("errors") or [])[:20],
        "undefined_refs": rep.get("undefined_refs"),
        "undefined_cites": rep.get("undefined_cites"),
        "rerun_needed": rep.get("rerun_needed"),
        "overfull_count": rep.get("overfull_count"),
        "commands": rep.get("commands"),
        "elapsed_total_s": rep.get("elapsed_total_s"),
        "notes": rep.get("notes"),
    }
    try:
        d = os.path.dirname(os.path.abspath(result_path))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except Exception:  # noqa: BLE001
        return "write_error"
    return "ok"


def main(argv=None):
    ap = argparse.ArgumentParser(description="LaTeX 编译-修复闭环执行器（latex-write-compile / 4.0）")
    ap.add_argument("--tex", default="/app/output/main.tex", help="主 .tex 文件路径")
    ap.add_argument("--workdir", default=None, help="编译工作目录（默认与 .tex 同目录）")
    ap.add_argument("--compiler", default=None, help="首选引擎 pdflatex/xelatex/lualatex/latexmk（默认读 %% !TEX program，否则按是否含中文选）")
    ap.add_argument("--engine-cmd", default=None, help="自定义编译包装命令（如平台 latex-compiler）；追加 <tex 文件名> 运行")
    ap.add_argument("--bib-runner", choices=["auto", "bibtex", "biber", "none"], default="auto")
    ap.add_argument("--max-passes", type=int, default=4, help="最多编译轮次（默认 4）")
    ap.add_argument("--timeout", type=int, default=120, help="单次编译超时秒数（默认 120）")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    ap.add_argument("--out", default=None, help="把报告写成 JSON 文件")
    ap.add_argument("--result", default=None, help="result.json 路径（配合 --emit-into）")
    ap.add_argument("--emit-into", action="store_true", help="把 build_auto 写回 result.json（只写自己的键）")
    ap.add_argument("--strict-exit", action="store_true", help="可选：status_guess 为 compile_failed/timeout 时返回 1（默认恒 0）")
    try:
        args, _unknown = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    try:
        rep = build(args.tex, workdir=args.workdir, compiler=args.compiler, engine_cmd=args.engine_cmd,
                    bib_runner=args.bib_runner, max_passes=args.max_passes, timeout=args.timeout)
        if args.emit_into:
            rep["emit"] = _emit(rep, args.result or os.path.join(os.path.dirname(os.path.abspath(args.tex or ".")), "result.json"))
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d and not os.path.isdir(d):
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(rep, f, ensure_ascii=False, indent=2)
                    f.write("\n")
            except Exception as e:  # noqa: BLE001
                rep.setdefault("notes", []).append("写 --out 失败: %s" % e)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print("latex_build: status_guess=%s build_ok=%s engine=%s passes=%s errors=%d%s"
                  % (rep.get("status_guess"), rep.get("build_ok"), rep.get("engine"), rep.get("passes"),
                     len(rep.get("errors") or []),
                     (" notes=" + " | ".join(rep.get("notes") or [])[:300]) if rep.get("notes") else ""))
        if args.strict_exit and rep.get("status_guess") in ("compile_failed", "timeout"):
            return 1
        return 0
    except Exception as e:  # noqa: BLE001
        fail = {"tool": TOOL, "available": False, "build_ok": False, "status_guess": "script_error",
                "errors": [{"error": "%s: %s" % (type(e).__name__, e)}],
                "trace": traceback.format_exc()[-800:], "notes": ["脚本异常已捕获，rc=0；按无编译证据处理（degraded_static_check）"]}
        if args.json:
            print(json.dumps(fail, ensure_ascii=False, indent=2))
        else:
            print("latex_build: script_error %s" % e)
        return 0


if __name__ == "__main__":
    sys.exit(main())
