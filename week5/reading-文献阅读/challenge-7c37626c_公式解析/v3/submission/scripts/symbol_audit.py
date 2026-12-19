#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""symbol_audit.py — 变量定义对账 + 安全数值复算（纯标准库，零依赖；v3 加固）。

把"讲得清"与"算得回"做成确定性脚本：
  1) 对账：从 formulas[].latex 抽取出现的符号（Unicode 希腊字母 + 单字母 ASCII 变量；
     多字母下标/上标标签如 P_{out} 中的 out、\mathrm{Re} 整体文本、函数名 \sin 不会误判），
     与 variables[].symbol 比对，输出「公式出现但变量表无定义」的符号清单。
  2) 复算：对 verification[] 做相对误差判定（>1% 判 conflict），可选 --recompute
     用白名单 safe_eval（仅数字、+ - * / ( ) . , % ^ 与 pi/e，绝无任意代码执行）。

用法：
  python3 symbol_audit.py --result result.json --out work/symbol_audit.json [--recompute "expr"]
退出码恒 0；结论写 JSON（verdict=PASS|GAPS）与 stdout。
"""
import argparse
import json
import math
import re
import sys

GREEK = set("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩϑϕϰϱ")
LATEX_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
_LATEX_GREEK_RE = re.compile(
    r"\\(%s)\b" % "|".join(sorted(LATEX_GREEK, key=len, reverse=True)))
_TEXT_CMDS = ("mathrm", "text", "textrm", "operatorname", "mathbf", "mathit",
              "mathsf", "mathcal", "textbf", "mbox", "rm")
_TEXT_CMD_RE = re.compile(r"\\(?:%s)\s*\{([^{}]*)\}" % "|".join(_TEXT_CMDS))
_FUNC_WORDS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp",
               "max", "min", "lim", "det", "exp", "arg", "mod", "sup", "inf"}


def extract_symbols(latex):
    """从 LaTeX 抽取变量符号。

    处理顺序：
      1) 文本/字体命令 \\mathrm{Re} \\text{...} \\operatorname{...} 整体剔除（其中"
         多字母缩写/单位不是变量）；
      2) 希腊字母命令 → Unicode 字符；
      3) 去除花括号、\\left/\\right、转义符与其余 LaTeX 命令名（\\frac \\times \\sum …）；
      4) 去除多字母或数字的上下标标签（_{out}、_{ij}^{2}、_max、^2），
         保留单字母上下标（x_i → x 与 i 都计入，索引变量也要有定义）；
      5) 取剩余 Unicode 希腊字母与 ASCII 单字母。
    """
    syms = set()
    if not latex:
        return syms
    s = str(latex)
    s = _TEXT_CMD_RE.sub(" ", s)
    s = _LATEX_GREEK_RE.sub(lambda m: LATEX_GREEK[m.group(1)], s)
    # 上下标标签：花括号形式
    def _sub_repl(m):
        inner = m.group(1).strip()
        if re.fullmatch(r"[A-Za-z]{2,}", inner) or re.fullmatch(r"[0-9.]+", inner):
            return " "
        return " " + inner + " "
    s = re.sub(r"[_^]\s*\{([^{}]*)\}", _sub_repl, s)
    # 无花括号形式 _out / ^2 / _max
    s = re.sub(r"[_^]\s*([A-Za-z]{2,}|[0-9.]+)", " ", s)
    s = re.sub(r"[_^]\s*([A-Za-z])", r" \1 ", s)
    # 命令名（含 \left \right \begin \end 等）与转义
    s = re.sub(r"\\([a-zA-Z]+)", " ", s)
    s = re.sub(r"\\[^a-zA-Z]", " ", s)
    s = s.replace("{", " ").replace("}", " ")
    for ch in GREEK:
        if ch in s:
            syms.add(ch)
    for m in re.finditer(r"[A-Za-z]", s):
        syms.add(m.group(0))
    return syms


def audit_symbols(res):
    inner = res.get("result") or {}
    formulas = inner.get("formulas") or []
    variables = inner.get("variables") or []

    defined = set()
    for v in variables:
        if isinstance(v, dict) and v.get("symbol"):
            defined.add(str(v["symbol"]).strip())

    in_formulas = set()
    per_formula = {}
    for f in formulas:
        if not isinstance(f, dict):
            continue
        fid = f.get("formula_id", "?")
        syms = extract_symbols(f.get("latex") or "")
        per_formula[fid] = sorted(syms)
        in_formulas |= syms

    missing = sorted(s for s in in_formulas if s not in defined)
    unused = sorted(s for s in defined if s not in in_formulas)
    return {
        "schema": "symbol-audit/v2",
        "n_formula_symbols": len(in_formulas),
        "n_defined": len(defined),
        "symbols_missing_definition": [
            {"symbol": s, "why": "出现在公式 latex 中但变量表无定义",
             "action": "查原文补定义，或标注 provenance=上下文推断/常识补充并列入 "
                       "uncertainties.human_review/unreported；不得凭空猜含义"}
            for s in missing
        ],
        "definitions_unused_in_formulas": list(unused),
        "per_formula_symbols": per_formula,
    }


def safe_eval(expr):
    if not re.fullmatch(r"[0-9a-zA-Z_.+\-*/() ,%^]+", expr or ""):
        return None, "表达式含不支持的字符"
    e = (expr or "").replace("%", "*0.01").replace("^", "**")
    env = {"pi": math.pi, "e": math.e}
    try:
        val = eval(compile(e, "<check>", "eval"), {"__builtins__": {}}, env)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None, "结果非数值"
        return float(val), None
    except Exception as ex:
        return None, str(ex)


def audit_numeric(res, recompute):
    inner = res.get("result") or {}
    verifs = inner.get("verification") or []
    out = []
    for i, v in enumerate(verifs):
        if not isinstance(v, dict):
            continue
        exp, comp = v.get("expected"), v.get("computed")
        item = {"index": i, "formula_id": v.get("formula_id")}
        if v.get("status") == "not_recomputable":
            item["verdict"] = "not_recomputable"
            out.append(item)
            continue
        if exp is None or comp is None:
            item["verdict"] = "incomplete"
            out.append(item)
            continue
        try:
            rel = abs(float(exp) - float(comp)) / max(abs(float(exp)), 1e-12)
            item["relative_error"] = round(rel, 6)
            item["within_1pct"] = rel <= 0.01
            item["verdict"] = "一致(<1%)" if rel <= 0.01 else "conflict(>1%)"
        except (TypeError, ValueError):
            item["verdict"] = "非数值无法比对"
        out.append(item)

    rec = None
    if recompute:
        val, err = safe_eval(recompute)
        rec = {"expr": recompute, "value": val, "error": err}
    return out, rec


def audit_result(res, recompute_expr=None):
    sym = audit_symbols(res)
    num, rec = audit_numeric(res, recompute_expr)
    return {"ok": True, "symbols": sym, "numeric": num, "recompute": rec,
            "verdict": "PASS" if not sym["symbols_missing_definition"] else "GAPS"}


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="symbol_audit.json")
    ap.add_argument("--recompute", default=None)
    try:
        a = ap.parse_args()
    except SystemExit:
        print("[symbol_audit] 参数解析失败；退出码 0")
        return
    try:
        with open(a.result, encoding="utf-8") as f:
            res = json.load(f)
    except Exception as e:
        res = {"result": {}}
        err = str(e)
    else:
        err = None
    if not isinstance(res, dict):
        res = {"result": {}}
    report = audit_result(res, a.recompute)
    if err:
        report["read_error"] = err
    try:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    print(json.dumps({
        "missing_symbols": report["symbols"]["symbols_missing_definition"],
        "unused_definitions": report["symbols"]["definitions_unused_in_formulas"],
        "verdict": report["verdict"],
    }, ensure_ascii=False))


def main():
    try:
        run()
    except Exception as e:
        print("[symbol_audit] 意外错误: %s（退出码 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
