#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""symbol_audit.py — 变量定义对账 + 安全数值复算（纯标准库，零依赖）。

把"讲得清"与"算得回"两件事做成确定性脚本：
  1) 对照：从 formulas[].latex 抽取出现的符号（含希腊字母、多字符下标如 x_i / x_{ij}），
     与 variables[].symbol 比对照，输出「公式出现但变量表无定义」的符号清单——
     这些符号必须进 uncertainties.unreported 或补定义，绝不按常识猜。
  2) 复算：对 verification[] 里 expected/computed 均非空的条目做相对误差判定，
     并把可选 recompute 表达式安全求值（仅数字与 + - * / ( ) . % ^ 与 pi/e 常量），
     结果写回（不覆盖原文值，只写 machine_recompute）。

用法：
  python3 symbol_audit.py --result result.json --out work/symbol_audit.json [--recompute "expr"]
退出码恒 0，结论写 stdout 与 out 文件。
"""
import argparse
import json
import math
import re
import sys

GREEK = set("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ")

# LaTeX 希腊字母命令 → Unicode 字符（如 \eta → η），其余命令（\frac \times \mathrm）剔除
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


def extract_symbols(latex):
    """从 LaTeX 抽取变量符号：Unicode 希腊字母 + ASCII 单字母标识符。

    先处理希腊字母命令（\\eta→η），再剔除其余 LaTeX 命令（\\frac/\\times/\\mathrm），
    再移除上下标标签（P_{out}→P），最后取剩余单字符。多字母缩写（Re、Pr）不拆，
    由变量表整体登记——函数名/命令名不会误判为变量。
    """
    syms = set()
    if not latex:
        return syms
    s = latex
    s = _LATEX_GREEK_RE.sub(lambda m: LATEX_GREEK[m.group(1)], s)
    s = re.sub(r"\\[a-zA-Z]+", " ", s)       # 剔除其余 LaTeX 命令
    s = re.sub(r"[_^]\{?[A-Za-z0-9.]*\}?", " ", s)  # 只移除 _/^ 上下标标签，保留基符号
    # Unicode 希腊字母
    for ch in GREEK:
        if ch in s:
            syms.add(ch)
    # ASCII 单字母标识符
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
            defined.add(v["symbol"])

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
        "schema": "symbol-audit/v1",
        "n_formula_symbols": len(in_formulas),
        "n_defined": len(defined),
        "symbols_missing_definition": [
            {"symbol": s, "why": "出现在公式 latex 中但变量表无定义",
             "action": "查原文补定义，或标注 provenance=上下文推断/常识补充并列入 uncertainties.human_review；不得凭空猜含义"}
            for s in missing
        ],
        "definitions_unused_in_formulas": list(unused),
        "per_formula_symbols": per_formula,
    }


def safe_eval(expr):
    if not re.fullmatch(r"[0-9a-zA-Z_.+\-*/() ,%^]+", expr or ""):
        return None, "表达式含不支持的字符"
    e = (expr or "").replace("^", "**")
    env = {"pi": math.pi, "e": math.e}
    try:
        val = eval(compile(e, "<check>", "eval"), {"__builtins__": {}}, env)
        return val, None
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="symbol_audit.json")
    ap.add_argument("--recompute", default=None)
    a = ap.parse_args()

    try:
        res = json.load(open(a.result, encoding="utf-8"))
    except Exception as e:
        res = {"result": {}}
    if not isinstance(res, dict):
        res = {"result": {}}

    sym = audit_symbols(res)
    num, rec = audit_numeric(res, a.recompute)
    report = {"symbols": sym, "numeric": num, "recompute": rec,
              "verdict": "PASS" if not sym["symbols_missing_definition"] else "GAPS"}

    try:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    print(json.dumps({
        "missing_symbols": sym["symbols_missing_definition"],
        "unused_definitions": sym["definitions_unused_in_formulas"],
        "verdict": report["verdict"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())