#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""latex_audit.py — LaTeX 写作与编译的静态审计器（latex-write-compile / 3.0）。

不依赖 TeX 发行版（纯标准库），在「能编译」与「不能编译」两种环境下都能给出
可复核的结构化结论：语法配对、交叉引用/文献闭环、表格列数、模板必填项、
CJK 与编译器匹配、正文特殊字符、浮动体必填项、编译日志解析、result 契约与
自述诚实性（C1–C11）。

设计约束：
  - 任何路径退出码恒 0（结论看 JSON 的 verdict/problems/pending）；
    仅当显式加 --strict-exit 且 verdict=fail 时返回 1。
  - --emit-into 把 verification_auto 写回 result.json，不覆盖其它字段。
  - --ablate all 仅用于机制消融自检（关闭 C3/C4：引用与文献闭环强校验）。

用法：
  python3 scripts/latex_audit.py --tex /app/output/main.tex --log /app/output/main.log \
      --result /app/output/result.json --case /input/case.json --emit-into --json

日志自动发现：同目录 <stem>.log，其次 <stem>.log.txt（用于把日志作为纯文本资源随包分发，
因为平台预检只接受白名单内的文本扩展名，例如 .log 会被拒）。
"""
import argparse
import json
import os
import re
import sys
import traceback

VALIDATOR = "latex-write-compile/audit/3.0"
ABLATABLE = ("C3", "C4")  # 机制消融：关「引用与文献闭环」闸门（reference_closure）
GATES = {
    "syntax_integrity": ["C1", "C2"],
    "reference_closure": ["C3", "C4"],
    "structure_fidelity": ["C5", "C6", "C8", "C9"],
    "toolchain_compat": ["C7", "C10"],
    "traceable_result": ["C11"],
}
STATUS_VALUES = ("compiled", "partial", "compile_failed", "degraded_static_check")
DEFAULT_RESULT_FIELDS = ["case_id", "status", "outputs", "sources", "changes", "uncertainties"]

MATH_ENVS = {
    "equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*",
    "eqnarray", "eqnarray*", "math", "displaymath", "flalign", "flalign*", "alignat", "alignat*",
    "split", "aligned", "alignedat", "cases", "matrix", "pmatrix", "bmatrix", "Bmatrix",
    "vmatrix", "Vmatrix", "smallmatrix", "subarray",
}
AMP_OK_ENVS = set(MATH_ENVS) | {
    "tabular", "tabularx", "tabular*", "longtable", "array",
}
VERBATIM_ENVS = ("verbatim", "verbatim*", "lstlisting", "minted", "comment")
FLOAT_ENVS = ("figure", "figure*", "table", "table*")
TABULAR_ENVS = ("tabularx", "tabular*", "tabular", "longtable", "array")
SKIP_ARGS = {
    # cmd -> (brace groups to skip, skip optional [...] args)
    "label": (1, False), "ref": (1, False), "eqref": (1, False), "pageref": (1, False),
    "autoref": (1, False), "nameref": (1, False), "cref": (1, False), "Cref": (1, False),
    "vref": (1, False),
    "cite": (1, True), "citep": (1, True), "citet": (1, True), "citealp": (1, True),
    "citealt": (1, True), "citeauthor": (1, True), "citeyear": (1, True),
    "parencite": (1, True), "textcite": (1, True), "autocite": (1, True),
    "footcite": (1, True), "supercite": (1, True), "nocite": (1, True),
    "bibitem": (1, True),
    "url": (1, False), "href": (2, False), "includegraphics": (1, True),
    "input": (1, False), "include": (1, False), "subfile": (1, False),
    "documentclass": (1, True), "usepackage": (1, True),
    "bibliography": (1, False), "bibliographystyle": (1, False),
    "setlength": (2, False), "addtolength": (2, False),
    "setcounter": (2, False), "addtocounter": (2, False),
    "pagestyle": (1, False), "thispagestyle": (1, False), "pagenumbering": (1, False),
    "graphicspath": (1, False), "hypersetup": (1, False),
}
DEF_CMDS = {
    "newcommand", "renewcommand", "providecommand", "def", "edef", "gdef", "xdef",
    "newenvironment", "renewenvironment", "DeclareMathOperator", "DeclareRobustCommand",
}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")
DEFLINE_RE = re.compile(r"\\(?:newcommand|renewcommand|providecommand|def|edef|gdef|xdef|"
                        r"def|newenvironment|renewenvironment|DeclareMathOperator|"
                        r"DeclareRobustCommand|setcounter|addtocounter|setlength|addtolength)\b")

# 编译日志错误模式表：(正则, 归类, 根因, 最小修法, 是否可在源码侧修复)
LOG_ERROR_RULES = [
    (r"Undefined control sequence", "命令与宏包",
     "命令未定义或对应宏包未加载", "核对拼写；在导言区加载对应宏包（\\eqref 需 amsmath、\\toprule 需 booktabs、\\includegraphics 需 graphicx）", True),
    (r"Missing \$ inserted", "数学模式",
     "在文本模式使用了数学符号/下标/上标", "用 $...$ 包裹，或把 _ ^ 等转义为 \\_ \\^", True),
    (r"Missing \\begin\{document\}", "文档结构",
     "导言区出现正文内容，或 \\newtheorem/\\usepackage 等写在 \\begin{document} 之后", "把该内容移回导言区或移入 document 环境内", True),
    (r"Unicode character", "字体与编码",
     "当前编译器/字体不支持该 Unicode 字符（最常见是中文用 pdflatex 编译）", "改用 xelatex/lualatex 并加载 ctex（或删除该字符）", True),
    (r"Environment .* undefined", "环境",
     "环境名拼写错误或所需宏包未加载", "核对环境名拼写并加载对应宏包", True),
    (r"File .* not found", "文件依赖",
     "图片/宏包/文献/子文件不存在或路径不对", "补文件或改路径；缺宏包改用等效已装宏包并记入 uncertainties", True),
    (r"Something's wrong--perhaps a missing \\item", "列表环境",
     "itemize/enumerate 环境中缺少 \\item", "在列表项前补 \\item", True),
    (r"Double subscript|Double superscript", "数学模式",
     "同一符号上出现两个下标或上标", "用花括号分组，如 x_{i}^{2}", True),
    (r"Misplaced alignment tab character &", "表格/对齐",
     "& 出现在 tabular/align 环境之外", "移入对齐环境，或改写为 \\&", True),
    (r"Extra alignment tab has been changed to \\\\cr", "表格列数",
     "某行 & 数量超过列定义", "减少 & 或增加列定义；合并单元格用 \\multicolumn", True),
    (r"Can be used only in preamble", "文档结构",
     "\\usepackage 等只能写在导言区", "移到 \\begin{document} 之前", True),
    (r"no line here to end", "版面",
     "在无内容处使用换行命令 \\\\", "删除多余 \\\\ 或改用 \\par / \\newline", True),
    (r"File ended while scanning use of|Runaway argument", "括号/环境未闭合",
     "花括号或命令参数未闭合", "补齐 } 或对应的 \\end{...}", True),
    (r"Emergency stop|Fatal error occurred", "致命错误",
     "编译被中止，需先看前一条错误", "先修前一条根因错误再重编译", False),
]


# ============================================================ 基础工具
def _read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def _first_unescaped_percent(line):
    idx = line.find("%")
    while idx != -1:
        bs = 0
        k = idx - 1
        while k >= 0 and line[k] == "\\":
            bs += 1
            k -= 1
        if bs % 2 == 0:
            return idx
        idx = line.find("%", idx + 1)
    return None


def strip_comments(text):
    """去掉注释（未转义的 % 到行尾），用空格占位保持行列位置不变。"""
    out = []
    for line in text.split("\n"):
        idx = _first_unescaped_percent(line)
        if idx is None:
            out.append(line)
        else:
            out.append(line[:idx] + " " * (len(line) - idx))
    return "\n".join(out)


def strip_verbatim(text):
    """把 verbatim 类环境体与 \\verb|...| 替换为空格（保持换行与长度）。"""
    def blank(m):
        return "".join("\n" if c == "\n" else " " for c in m.group(0))

    pat = r"\\begin\{(%s)\*?\}[\s\S]*?\\end\{\1\*?\}" % "|".join(re.escape(e) for e in VERBATIM_ENVS)
    text = re.sub(pat, blank, text)
    text = re.sub(r"\\verb\*?([^A-Za-z\s]).*?\1", blank, text)
    return text


def _read_group(code, i):
    """code[i] == '{'：返回 (组内容, 闭括号之后的下标)。支持嵌套与转义。"""
    n = len(code)
    depth = 0
    start = i + 1
    j = i
    while j < n:
        ch = code[j]
        if ch == "\\" and j + 1 < n:
            j += 2
            continue
        if ch == "{":
            depth += 1
            if depth == 1:
                start = j + 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return code[start:j], j + 1
        j += 1
    return code[start:], n


def _skip_opt_args(code, i):
    n = len(code)
    while True:
        j = i
        while j < n and code[j] in " \t":
            j += 1
        if j < n and code[j] == "[":
            k = code.find("]", j)
            if k == -1:
                break
            i = k + 1
        else:
            break
    return i


def _skip_args(code, i, groups, opt):
    n = len(code)
    if opt:
        i = _skip_opt_args(code, i)
    for _ in range(groups):
        j = i
        while j < n and code[j] in " \t\r\n":
            j += 1
        if j < n and code[j] == "{":
            _, i = _read_group(code, j)
            if opt:
                i = _skip_opt_args(code, i)
        else:
            break
    return i


# ============================================================ C1 环境配对
def check_env_pairing(tex):
    code = strip_verbatim(strip_comments(tex))
    stack, issues = [], []
    for m in re.finditer(r"\\(begin|end)\s*\{([^}]*)\}", code):
        kind, env = m.group(1), m.group(2).strip()
        line = _line_of(code, m.start())
        if kind == "begin":
            stack.append((env, line))
            continue
        if stack and stack[-1][0] == env:
            stack.pop()
            continue
        idx = None
        for i in range(len(stack) - 1, -1, -1):
            if stack[i][0] == env:
                idx = i
                break
        if idx is None:
            issues.append({"line": line, "env": env, "kind": "unexpected_end",
                           "detail": "第 %d 行 \\end{%s} 没有对应的 \\begin{%s}" % (line, env, env)})
        else:
            for e2, l2 in stack[idx + 1:]:
                issues.append({"line": l2, "env": e2, "kind": "unclosed",
                               "detail": "第 %d 行 \\begin{%s} 在 \\end{%s}（第 %d 行）前未闭合"
                                         % (l2, e2, env, line)})
            del stack[idx:]
    for env, line in stack:
        issues.append({"line": line, "env": env, "kind": "unclosed",
                       "detail": "第 %d 行 \\begin{%s} 到文档结束仍未闭合" % (line, env)})
    return issues


# ============================================================ C2 括号与数学定界符
def check_delimiters(tex):
    code = strip_verbatim(strip_comments(tex))
    issues = []
    brace_stack, dollars, display = [], [], []
    i, n, line = 0, len(code), 1
    while i < n:
        ch = code[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch == "\\":
            nxt = code[i + 1] if i + 1 < n else ""
            if nxt in "{}%$&#_":
                i += 2
                continue
            if nxt == "[":
                display.append(line)
                i += 2
                continue
            if nxt == "]":
                if display:
                    display.pop()
                else:
                    issues.append({"line": line, "kind": "unmatched_display_close",
                                   "detail": "第 %d 行 \\] 没有对应的 \\[" % line})
                i += 2
                continue
            j = i + 1
            while j < n and code[j].isalpha():
                j += 1
            if j == i + 1:
                j = i + 2
            i = j
            continue
        if ch == "{":
            brace_stack.append(line)
            i += 1
            continue
        if ch == "}":
            if brace_stack:
                brace_stack.pop()
            else:
                issues.append({"line": line, "kind": "unmatched_close",
                               "detail": "第 %d 行出现多余的 }（无对应 {）" % line})
            i += 1
            continue
        if ch == "$":
            dollars.append(line)
            i += 1
            continue
        i += 1
    for l in brace_stack[:20]:
        issues.append({"line": l, "kind": "unclosed_brace",
                       "detail": "第 %d 行的 { 到文档结束仍未闭合" % l})
    if len(dollars) % 2 != 0:
        issues.append({"line": dollars[-1], "kind": "unmatched_dollar",
                       "detail": "数学 $ 定界符数量为奇数（共 %d 个），第 %d 行附近有一个 $ 未配对"
                                 % (len(dollars), dollars[-1])})
    for l in display[:20]:
        issues.append({"line": l, "kind": "unclosed_display",
                       "detail": "第 %d 行的 \\[ 到文档结束仍未闭合" % l})
    stats = {"brace_pairs": (len(dollars), brace_stack), "dollar_tokens": len(dollars),
             "display_open_left": len(display)}
    return issues, stats


# ============================================================ C3 交叉引用闭环
def check_refs(tex):
    code = strip_verbatim(strip_comments(tex))
    labels, dup_issues, issues = {}, [], []
    for m in re.finditer(r"\\label\s*\{([^}]+)\}", code):
        name = m.group(1).strip()
        line = _line_of(code, m.start())
        if name in labels:
            msg = "第 %d 行 \\label{%s} 与第 %d 行重复（multiply defined labels）" % (line, name, labels[name])
            dup_issues.append({"line": line, "label": name, "detail": msg})
            issues.append({"line": line, "label": name, "detail": msg})
        else:
            labels[name] = line
    refs = []
    pat = r"\\(ref|eqref|pageref|autoref|nameref|cref|Cref|vref)\*?\s*\{([^}]+)\}"
    for m in re.finditer(pat, code):
        cmd = m.group(1)
        line = _line_of(code, m.start())
        names = [k.strip() for k in m.group(2).split(",")] if cmd in ("cref", "Cref") else [m.group(2).strip()]
        for nm in names:
            if nm:
                refs.append((nm, line, cmd))
    undefined = []
    for nm, line, cmd in refs:
        if nm not in labels:
            undefined.append({"line": line, "ref": nm})
            issues.append({"line": line, "ref": nm,
                           "detail": "第 %d 行 \\%s{%s} 引用的标签不存在，编译会出现 ??" % (line, cmd, nm)})
    used = {nm for nm, _, _ in refs}
    unused = sorted(k for k in labels if k not in used)
    stats = {"labels_total": len(labels), "refs_total": len(refs),
             "unused_labels": unused, "duplicate_labels": dup_issues, "undefined_refs": undefined}
    return issues, stats


# ============================================================ C4 文献闭环
def check_cites(tex, bib_texts):
    code = strip_verbatim(strip_comments(tex))
    cites = []
    pat = (r"\\(cite|citep|citet|citealp|citealt|citeauthor|citeyear|parencite|textcite|"
           r"autocite|footcite|supercite|nocite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")
    for m in re.finditer(pat, code):
        line = _line_of(code, m.start())
        for k in m.group(2).split(","):
            k = k.strip()
            if k:
                cites.append((k, line, m.group(1)))
    bibkeys, bibitem_seen, issues = {}, {}, []
    for m in re.finditer(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", code):
        key = m.group(1).strip()
        line = _line_of(code, m.start())
        if key in bibitem_seen:
            msg = "第 %d 行 \\bibitem{%s} 与第 %d 行重复" % (line, key, bibitem_seen[key])
            issues.append({"line": line, "key": key, "detail": msg})
        else:
            bibitem_seen[key] = line
        bibkeys.setdefault(key, "thebibliography")
    for name, txt in sorted((bib_texts or {}).items()):
        clean = strip_comments(txt)
        for m in re.finditer(r"@\s*([A-Za-z]+)\s*\{\s*([^,\s}]+)\s*,", clean):
            typ = m.group(1).lower()
            key = m.group(2).strip()
            if typ in ("comment", "string", "preamble") or not key:
                continue
            bibkeys.setdefault(key, name)
    wildcard = any(cmd == "nocite" and k == "*" for k, _, cmd in cites)
    missing = []
    if not wildcard:
        for k, line, cmd in cites:
            if k not in bibkeys:
                missing.append({"line": line, "key": k})
                issues.append({"line": line, "key": k,
                               "detail": "第 %d 行 \\%s{%s} 在 .bib 与 \\bibitem 中均找不到对应条目" % (line, cmd, k)})
    cited = {k for k, _, _ in cites}
    unused = sorted(k for k in bibkeys if k not in cited)
    stats = {"bib_keys_total": len(bibkeys), "cite_keys_total": len(cited),
             "missing_keys": missing, "undefined_citations": missing, "unused_bib_keys": unused}
    return issues, stats


# ============================================================ C5 表格列数
def _parse_colspec(spec):
    count, i, n = 0, 0, len(spec)
    while i < n:
        ch = spec[i]
        if ch in "lcrXSY":
            count += 1
            i += 1
        elif ch in "pmb":
            count += 1
            i += 1
            if i < n and spec[i] == "[":
                k = spec.find("]", i)
                i = (k + 1) if k != -1 else n
            while i < n and spec[i] in " \t":
                i += 1
            if i < n and spec[i] == "{":
                _, i = _read_group(spec, i)
        elif ch == "*":
            i += 1
            while i < n and spec[i] in " \t":
                i += 1
            if i < n and spec[i] == "{":
                num, i = _read_group(spec, i)
                while i < n and spec[i] in " \t":
                    i += 1
                if i < n and spec[i] == "{":
                    sub, i = _read_group(spec, i)
                    try:
                        count += max(0, int(num.strip())) * _parse_colspec(sub)
                    except ValueError:
                        pass
        elif ch in "@!><":
            i += 1
            while i < n and spec[i] in " \t":
                i += 1
            if i < n and spec[i] == "{":
                _, i = _read_group(spec, i)
        else:
            i += 1
    return count


def _split_rows(body):
    rows, cur, i, depth, n = [], "", 0, 0, len(body)
    start = 0
    while i < n:
        ch = body[i]
        if ch == "{":
            depth += 1
            cur += ch
            i += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            cur += ch
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            nxt = body[i + 1]
            if nxt == "\\" and depth == 0:
                j = i + 2
                if j < n and body[j] == "*":
                    j += 1
                if j < n and body[j] == "[":
                    k = body.find("]", j)
                    if k != -1:
                        j = k + 1
                rows.append((cur, start))
                cur = ""
                i = j
                start = j
                continue
            cur += body[i:i + 2]
            i += 2
            continue
        cur += ch
        i += 1
    if cur.strip():
        rows.append((cur, start))
    return rows


def _count_row_columns(row):
    cells, cur, i, depth, n = [], "", 0, 0, len(row)
    while i < n:
        ch = row[i]
        if ch == "\\" and i + 1 < n:
            cur += row[i:i + 2]
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        if ch == "&" and depth == 0:
            cells.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    cells.append(cur)
    total = 0
    for c in cells:
        m = re.search(r"\\multicolumn\s*\{\s*(\d+)\s*\}", c)
        total += int(m.group(1)) if m else 1
    return total, len(cells)


RULE_RE = re.compile(
    r"\\(?:hline|toprule|midrule|bottomrule|addlinespace|morecmidrules?|specialrule|"
    r"rowcolor|cellcolor|hhline)\b(?:\[[^\]]*\])?(?:\{[^}]*\})*"
    r"|\\(?:cline|cmidrule)\b(?:\([^)]*\))?\{[^}]*\}")
ROW_SKIP_RE = re.compile(r"^\s*\\(?:caption|label|endfirsthead|endhead|endfoot|endlastfoot)\b")


def _tabular_envs(code):
    out = []
    for m in re.finditer(r"\\begin\{(tabularx|tabular\*|tabular|longtable|array)\}", code):
        env = m.group(1)
        i = _skip_args(code, m.end(), 0, True)
        if env in ("tabularx", "tabular*"):
            if i < len(code) and code[i] in " \t":
                i = _skip_ws(code, i)
            if i < len(code) and code[i] == "{":
                _, i = _read_group(code, i)
                i = _skip_ws(code, i)
        if i < len(code) and code[i] == "{":
            spec, i = _read_group(code, i)
        else:
            spec = None
        endm = re.search(r"\\end\{" + re.escape(env) + r"\}", code[i:])
        if not endm:
            continue
        out.append({"env": env, "spec": spec, "body": code[i:i + endm.start()],
                    "body_start": i, "line": _line_of(code, m.start())})
    return out


def _skip_ws(code, i):
    n = len(code)
    while i < n and code[i] in " \t\r\n":
        i += 1
    return i


def check_tables(tex):
    code = strip_verbatim(strip_comments(tex))
    issues, tables = [], _tabular_envs(code)
    rows_checked = 0
    for tb in tables:
        if tb["spec"] is None:
            issues.append({"line": tb["line"], "env": tb["env"],
                           "detail": "第 %d 行 \\begin{%s} 缺少列定义 {…}" % (tb["line"], tb["env"])})
            continue
        width = _parse_colspec(tb["spec"])
        for row, off in _split_rows(tb["body"]):
            cleaned = RULE_RE.sub("", row)
            if not cleaned.strip():
                continue
            if ROW_SKIP_RE.match(cleaned):
                continue
            cols, _cells = _count_row_columns(cleaned)
            rows_checked += 1
            if width > 0 and cols != width:
                line = _line_of(code, tb["body_start"] + off)
                issues.append({"line": line, "env": tb["env"], "expected_cols": width, "got_cols": cols,
                               "detail": "第 %d 行（%s，列定义 %s=%d 列）该行按 &/\\multicolumn 计为 %d 列"
                                         % (line, tb["env"], tb["spec"].strip(), width, cols)})
    return issues, {"tables_checked": len(tables), "table_rows_checked": rows_checked}


# ============================================================ C6 结构 / 模板必填项
def check_structure(tex):
    code = strip_verbatim(strip_comments(tex))
    issues = []

    def add(line, detail):
        issues.append({"line": line, "detail": detail})

    if not re.search(r"\\documentclass\b", code):
        add(1, "缺少 \\documentclass（模板必填项）")
    if not re.search(r"\\title\s*\{[^}]*\S[^}]*\}", code):
        add(1, "缺少 \\title{…} 或内容为空（模板必填项）")
    if not re.search(r"\\author\s*\{[^}]*\S[^}]*\}", code):
        add(1, "缺少 \\author{…} 或内容为空（模板必填项）")
    begin_m = re.search(r"\\begin\s*\{document\}", code)
    end_m = re.search(r"\\end\s*\{document\}", code)
    if not begin_m:
        add(1, "缺少 \\begin{document}")
    if not end_m:
        add(1, "缺少 \\end{document}")
    if begin_m and end_m and end_m.start() > begin_m.end():
        body = code[begin_m.end():end_m.start()]
        if not body.strip():
            add(_line_of(code, begin_m.start()), "document 环境为空，没有正文内容")
        for m in re.finditer(r"\\usepackage\b", body):
            ln = _line_of(code, begin_m.end() + m.start())
            add(ln, "第 %d 行 \\usepackage 位于 \\begin{document} 之后（只能写在导言区，编译会报 Can be used only in preamble）" % ln)
        for m in re.finditer(r"\\newtheorem\b", body):
            ln = _line_of(code, begin_m.end() + m.start())
            add(ln, "第 %d 行 \\newtheorem 定义写在正文中，应移到 \\begin{document} 之前的导言区" % ln)
        tail = code[end_m.end():]
        if tail.strip():
            add(_line_of(code, end_m.end()), "\\end{document} 之后仍有正文内容（会被 LaTeX 忽略，应删除或前移）")
    return issues


# ============================================================ C7 CJK × 编译器
def detect_compiler(tex, explicit=None):
    if explicit:
        return str(explicit).strip().lower()
    m = re.search(r"%\s*!\s*TEX\s+(?:TS-)?program\s*=\s*([A-Za-z]+)", tex)
    if m:
        return m.group(1).strip().lower()
    return "pdflatex"


def check_toolchain(tex, compiler):
    code = strip_verbatim(strip_comments(tex))
    cjk_chars = CJK_RE.findall(code)
    has_cjk = len(cjk_chars) > 0
    cjk_support = bool(re.search(
        r"\\usepackage(?:\[[^\]]*\])?\s*\{\s*(?:ctex|xeCJK|CJKutf8|CJK)\s*\}"
        r"|\\documentclass(?:\[[^\]]*\])?\s*\{\s*ctex(?:art|rep|book|beamer)\s*\}"
        r"|\\usepackage(?:\[[^\]]*\])?\s*\{\s*zhspacing\s*\}", code))
    uses_inputenc = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\s*\{\s*inputenc\s*\}", code))
    uses_t1 = bool(re.search(r"\\usepackage(?:\[[^\]]*\])?\s*\{\s*fontenc\s*\}", code))
    issues = []
    eff = compiler or "pdflatex"
    if has_cjk:
        if eff in ("pdflatex", "latex", "tex") or eff not in ("xelatex", "lualatex", "xetex", "luatex", "tectonic"):
            extra = "（且导言区使用了 inputenc/fontenc[T1]，与中文不兼容）" if (uses_inputenc or uses_t1) else ""
            issues.append({"line": 1, "detail":
                           "正文含 %d 个 CJK 字符，但当前编译器判定为 %s%s；pdflatex 会报 Unicode character 错误。"
                           "修法：改用 xelatex（或 lualatex）+ ctex——导言区加 \\usepackage[UTF8]{ctex} 或改用 "
                           "\\documentclass{ctexart}，删除 inputenc/fontenc[T1]，编译命令改 latexmk -xelatex"
                           % (len(cjk_chars), eff, extra)})
        elif not cjk_support:
            issues.append({"line": 1, "detail":
                           "正文含 %d 个 CJK 字符，编译器为 %s，但导言区未见 ctex/xeCJK 等中文支持宏包，"
                           "中文会缺字或空白。修法：导言区加 \\usepackage[UTF8]{ctex}（或 \\usepackage{xeCJK}）"
                           % (len(cjk_chars), eff)})
        elif eff in ("xelatex", "lualatex") and cjk_support and (uses_inputenc or uses_t1):
            # xelatex 下 inputenc/fontenc[T1] 已被忽略或仅告警，提示但不算失败
            pass
    stats = {"compiler": eff, "has_cjk": has_cjk, "cjk_chars": len(cjk_chars),
             "cjk_support_macro": cjk_support, "uses_inputenc": uses_inputenc, "uses_t1_fontenc": uses_t1}
    return issues, stats


# ============================================================ C8 特殊字符
def scan_specials(tex):
    issues = []
    raw_lines = tex.split("\n")
    for ln, line in enumerate(raw_lines, 1):
        idx = _first_unescaped_percent(line)
        if idx is not None and idx > 0:
            before = line[:idx]
            if before.strip() and not line[idx - 1].isspace():
                issues.append({"line": ln, "char": "%", "kind": "unescaped_percent",
                               "detail": "第 %d 行 %% 紧贴正文（疑为未转义百分号，应用 \\%%；若确为注释请在 %% 前加空格）：%s"
                                         % (ln, line.strip()[:80])})
    code = strip_verbatim(strip_comments(tex))
    def_lines = {i for i, l in enumerate(code.split("\n"), 1) if DEFLINE_RE.search(l)}
    n = len(code)
    envs = []  # (env, is_math)
    math_depth = 0
    math_inline = 0
    i = 0
    while i < n:
        ch = code[i]
        if ch == "\\":
            nxt = code[i + 1] if i + 1 < n else ""
            if nxt in "%&_#^${}":
                i += 2
                continue
            if nxt == "(":
                math_inline += 1
                i += 2
                continue
            if nxt == ")":
                math_inline = max(0, math_inline - 1)
                i += 2
                continue
            if nxt == "[":
                math_depth += 1
                i += 2
                continue
            if nxt == "]":
                math_depth = max(0, math_depth - 1)
                i += 2
                continue
            if nxt == "\\":
                i += 2
                if i < n and code[i] == "*":
                    i += 1
                if i < n and code[i] == "[":
                    k = code.find("]", i)
                    if k != -1:
                        i = k + 1
                continue
            j = i + 1
            while j < n and code[j].isalpha():
                j += 1
            if j == i + 1:
                i += 2
                continue
            cmd = code[i + 1:j]
            if cmd == "begin" or cmd == "end":
                k = j
                while k < n and code[k] in " \t":
                    k += 1
                if k < n and code[k] == "{":
                    env, k2 = _read_group(code, k)
                    env = env.strip()
                    if cmd == "begin":
                        is_math = env in MATH_ENVS
                        envs.append((env, is_math))
                        if is_math:
                            math_depth += 1
                        k2 = _skip_tabular_args(code, k2, env)
                        i = k2
                        continue
                    for idx in range(len(envs) - 1, -1, -1):
                        if envs[idx][0] == env:
                            for _e2, m2 in envs[idx:]:
                                if m2:
                                    math_depth = max(0, math_depth - 1)
                            del envs[idx:]
                            break
                    i = k2
                    continue
                i = j
                continue
            if cmd in DEF_CMDS:
                k = code.find("\n", i)
                i = n if k == -1 else k
                continue
            if cmd in SKIP_ARGS:
                groups, opt = SKIP_ARGS[cmd]
                i = _skip_args(code, j, groups, opt)
                continue
            i = j
            continue
        if ch == "$":
            math_inline = 0 if math_inline else 1
            i += 1
            continue
        if math_depth > 0 or math_inline:
            i += 1
            continue
        if ch in "_^&":
            line = _line_of(code, i)
            in_amp_ok = any(e in AMP_OK_ENVS for e, _m in envs)
            if ch == "&":
                if not in_amp_ok:
                    issues.append({"line": line, "char": "&", "kind": "unescaped_amp",
                                   "detail": "第 %d 行 & 出现在表格/对齐环境之外（应写 \\&，否则报 Misplaced alignment tab）" % line})
            else:
                issues.append({"line": line, "char": ch, "kind": "unescaped_%s" % ("underscore" if ch == "_" else "caret"),
                               "detail": "第 %d 行正文中裸露 %s（应转义为 \\%s 或用 $…$ 进入数学模式，否则报 Missing $ inserted）"
                                         % (line, ch, ch)})
            i += 1
            continue
        if ch == "#":
            line = _line_of(code, i)
            if line not in def_lines:
                issues.append({"line": line, "char": "#", "kind": "unescaped_hash",
                               "detail": "第 %d 行正文出现 #（# 仅用于宏定义参数，正文应写 \\#）" % line})
            i += 1
            continue
        i += 1
    return issues


def _skip_tabular_args(code, k, env):
    n = len(code)
    while k < n and code[k] in " \t":
        k += 1
    if k < n and code[k] == "[":
        e = code.find("]", k)
        if e != -1:
            k = e + 1
        while k < n and code[k] in " \t":
            k += 1
    if env in ("tabularx", "tabular*"):
        for _ in range(2):
            if k < n and code[k] == "{":
                _, k = _read_group(code, k)
                while k < n and code[k] in " \t\r\n":
                    k += 1
    elif env in ("tabular", "array", "longtable"):
        if k < n and code[k] == "{":
            _, k = _read_group(code, k)
    return k


# ============================================================ C9 浮动体必填项
def check_floats(tex):
    code = strip_verbatim(strip_comments(tex))
    issues, floats = [], 0
    for m in re.finditer(r"\\begin\{(figure\*?|table\*?)\}", code):
        env = m.group(1)
        endm = re.search(r"\\end\{" + re.escape(env) + r"\}", code[m.end():])
        if not endm:
            continue
        floats += 1
        body = code[m.end():m.end() + endm.start()]
        line = _line_of(code, m.start())
        if not re.search(r"\\caption\b", body):
            issues.append({"line": line, "env": env, "detail": "第 %d 行 %s 环境缺少 \\caption" % (line, env)})
        if not re.search(r"\\label\b", body):
            issues.append({"line": line, "env": env, "detail": "第 %d 行 %s 环境缺少 \\label（正文无法用 \\ref 引用）" % (line, env)})
    return issues, {"floats_total": floats}


# ============================================================ C10 编译日志解析
def parse_log(log_text):
    errors, undefined_refs, undefined_cites, other_warnings = [], [], [], []
    rerun_needed = False
    overfull = 0
    if not log_text:
        return {"log_provided": False, "errors": [], "undefined_refs": [], "undefined_cites": [],
                "rerun_needed": False, "overfull_count": 0, "other_warnings": [], "log_ok": None,
                "errors_total": 0, "warnings_total": 0}
    lines = log_text.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("!"):
            msg = ln[1:].strip()
            line_no = None
            for j in range(i, min(i + 8, len(lines))):
                mm = re.search(r"^l\.(\d+)\s", lines[j]) or re.search(r"on input line (\d+)", lines[j])
                if mm:
                    line_no = int(mm.group(1))
                    break
            if line_no is None:
                mm = re.search(r"on input line (\d+)", ln)
                if mm:
                    line_no = int(mm.group(1))
            cat, root, fix, rep = "其他", "见 log 上下文", "按 log 行号定位上下文，逐条修复并重编译", True
            for pat, c, r, f, rp in LOG_ERROR_RULES:
                if re.search(pat, msg):
                    cat, root, fix, rep = c, r, f, rp
                    break
            errors.append({"error": msg[:300], "line": line_no, "category": cat,
                           "root_cause": root, "fix": fix, "repairable": rep})
            i += 1
            continue
        mm = re.search(r"Reference `([^']*)' on page \d+ undefined", ln)
        if mm and mm.group(1) not in undefined_refs:
            undefined_refs.append(mm.group(1))
        mm = re.search(r"Citation `([^']*)' on page \d+ undefined", ln) or \
            re.search(r"Citation `([^']*)' (?:on page \d+ )?undefined", ln)
        if mm and mm.group(1) not in undefined_cites:
            undefined_cites.append(mm.group(1))
        if "Label(s) may have changed" in ln or "Rerun to get cross-references right" in ln:
            rerun_needed = True
        if ln.startswith("Overfull \\hbox") or ln.startswith("Overfull \\vbox"):
            overfull += 1
        if ln.startswith("LaTeX Warning:") or ln.startswith("Package ") and " Warning:" in ln:
            if "undefined" not in ln and "Label(s) may have changed" not in ln:
                other_warnings.append(ln.strip()[:200])
        i += 1
    log_ok = (not errors) and (not undefined_refs) and (not undefined_cites) and not rerun_needed
    return {"log_provided": True, "errors": errors, "undefined_refs": undefined_refs,
            "undefined_cites": undefined_cites, "rerun_needed": rerun_needed,
            "overfull_count": overfull, "other_warnings": other_warnings[:20], "log_ok": log_ok,
            "errors_total": len(errors),
            "warnings_total": len(undefined_refs) + len(undefined_cites) + len(other_warnings)}


# ============================================================ C11 result 契约与诚实性
def contract_fields(case):
    if isinstance(case, dict):
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            for key in ("required_fields", "fields"):
                v = oc.get(key)
                if isinstance(v, list) and v:
                    return [str(x) for x in v]
            keys = [k for k in oc.keys() if str(k) not in ("required_fields", "fields")]
            if keys:
                return [str(k) for k in keys]
        if isinstance(oc, list) and oc:
            return [str(x) for x in oc]
    return list(DEFAULT_RESULT_FIELDS)


def check_result(result_doc, case, static_failed, log_info, work_ok):
    issues = []
    if result_doc is None:
        return ["result.json 缺失或不是合法 JSON 对象，无法核验输出契约"]
    if not isinstance(result_doc, dict):
        return ["result.json 顶层不是 JSON 对象"]
    for f in contract_fields(case):
        if f not in result_doc:
            issues.append("result.json 缺少契约字段: %s" % f)
    if isinstance(case, dict) and case.get("case_id") is not None and "case_id" in result_doc:
        if str(result_doc.get("case_id")) != str(case.get("case_id")):
            issues.append("result.case_id=%r 与 case.json 的 case_id=%r 不一致"
                          % (result_doc.get("case_id"), case.get("case_id")))
    st = result_doc.get("status")
    if st not in STATUS_VALUES:
        issues.append("status=%r 不在合法取值 %s 内" % (st, "/".join(STATUS_VALUES)))
    elif st == "compiled":
        if not log_info.get("log_provided"):
            issues.append("自述 status=compiled，但未提供 .log 编译日志（无真实编译证据，应改为 degraded_static_check 或 partial）")
        elif not log_info.get("log_ok"):
            issues.append("自述 status=compiled，但编译日志仍有 error/未定义引用/需重编译（应改为 partial 或 compile_failed 并如实记录）")
        elif static_failed:
            issues.append("自述 status=compiled，但静态审计存在未通过项（应改为 partial 并登记未决项）")
    elif st == "compile_failed":
        if log_info.get("log_provided") and log_info.get("log_ok"):
            issues.append("自述 status=compile_failed，但编译日志无 error（状态与证据不符，应改为 compiled 或 partial）")
        elif not log_info.get("log_provided"):
            issues.append("自述 status=compile_failed，但未提供 .log 编译日志（无法支撑失败结论）")
    for key in ("sources", "changes", "uncertainties"):
        if key in result_doc and not isinstance(result_doc.get(key), list):
            issues.append("result.%s 应为数组，实际为 %s" % (key, type(result_doc.get(key)).__name__))
    if isinstance(result_doc.get("sources"), list) and not result_doc.get("sources"):
        issues.append("result.sources 为空（事实与来源映射至少要有一条可回溯记录）")
    outs = result_doc.get("outputs")
    if "outputs" in result_doc and (not isinstance(outs, dict) or not str(outs.get("main_tex") or "").strip()):
        issues.append("result.outputs 缺少非空的 main_tex（可编辑 .tex 源码路径）")
    return issues


# ============================================================ 汇总
def audit(tex_text, bib_texts=None, log_text=None, compiler=None, result_doc=None, case=None,
          ablate=None, mode=None, result_provided=False, extra_issues=None):
    """C1–C11 静态审计。不抛异常、不退出；返回结构化报告 dict。"""
    if isinstance(ablate, str):
        ab = {x.strip() for x in ablate.split(",") if x.strip()}
    else:
        ab = set(str(x).strip() for x in (ablate or []) if str(x).strip())
    ab_all = "all" in ab
    mode_map = {"syntax": ("C1", "C2"), "refs": ("C3", "C4"), "structure": ("C5", "C6", "C8", "C9"),
                "toolchain": ("C7", "C10"), "result": ("C11",)}
    subset = set(mode_map[mode]) if mode in mode_map else None

    checks, problems, pending = [], [], []

    def rec(cid, item, expected, ok, note="", issues=None, unapplied=False):
        in_mode = subset is not None and cid not in subset
        in_ablation = (cid in ABLATABLE and ab_all) and not in_mode
        applied = (not unapplied) and (not in_mode) and (not in_ablation)
        if applied:
            note_txt = note
        elif in_mode:
            note_txt = "本模式未执行（--mode %s）" % mode
        elif in_ablation:
            note_txt = "机制消融已关闭（--ablate all）" + (("；原判: " + note) if note else "")
        else:
            note_txt = note
        c = {"id": cid, "item": item, "expected": expected, "applied": bool(applied),
             "match": (None if not applied else bool(ok)), "note": note_txt,
             "issues": list(issues or [])[:40]}
        checks.append(c)
        if applied and not ok:
            problems.append("%s: %s" % (cid, note or item))
        elif not applied and not in_ablation and not in_mode:
            pending.append("%s: %s" % (cid, note or "未执行"))
        return c

    def brief(issues, limit=4):
        parts = []
        for x in issues[:limit]:
            parts.append(str((x.get("detail") or x) if isinstance(x, dict) else x))
        return "；".join(parts)

    c1 = check_env_pairing(tex_text)
    rec("C1", "环境配对：\\begin/\\end 按环境名逐层配对", "零问题", not c1,
        brief(c1) if c1 else "环境配对完整", c1)

    c2, d2 = check_delimiters(tex_text)
    rec("C2", "定界符配对：花括号 {}、数学 $、\\[ \\] 配对（跳过转义）", "零问题", not c2,
        brief(c2) if c2 else "花括号与 $/%d 个、\\[ \\] 配对" % d2.get("dollar_tokens", 0), c2)

    c3, s3 = check_refs(tex_text)
    unused_note = ("；未引用标签 %d 个（非致命）" % len(s3["unused_labels"])) if s3["unused_labels"] else ""
    rec("C3", "交叉引用闭环：\\ref/\\eqref 引用的 \\label 均存在且标签不重复", "零问题", not c3,
        (brief(c3) + unused_note) if c3 else ("标签 %d、引用 %d，全部闭环%s"
                                             % (s3["labels_total"], s3["refs_total"], unused_note)), c3)

    c4, s4 = check_cites(tex_text, bib_texts)
    unused_b = ("；未被引用的文献条目 %d 个（非致命）" % len(s4["unused_bib_keys"])) if s4["unused_bib_keys"] else ""
    rec("C4", "文献闭环：\\cite 的 key 均能在 \\bibitem 或 .bib 中找到", "零问题", not c4,
        (brief(c4) + unused_b) if c4 else ("文献 key %d、引用 key %d，全部闭环%s"
                                          % (s4["bib_keys_total"], s4["cite_keys_total"], unused_b)), c4)

    c5, s5 = check_tables(tex_text)
    rec("C5", "表格列数：tabular/tabularx/longtable 每行 & 数（含 \\multicolumn）等于列定义", "零问题", not c5,
        brief(c5) if c5 else "检查表格 %d 个、行 %d 行，列数一致" % (s5["tables_checked"], s5["table_rows_checked"]), c5)

    c6 = check_structure(tex_text)
    rec("C6", "模板必填项与结构：documentclass/title/author/begin{document}/end{document}，usepackage 与 \\newtheorem 仅在导言区",
        "零问题", not c6, brief(c6) if c6 else "必填项齐全、导言区与正文分区正确", c6)

    compiler_eff = detect_compiler(tex_text, compiler)
    c7, s7 = check_toolchain(tex_text, compiler_eff)
    rec("C7", "CJK × 编译器匹配：含中文时须为 xelatex/lualatex + ctex/xeCJK，不得用 pdflatex+inputenc", "零问题", not c7,
        brief(c7) if c7 else ("编译器=%s，CJK 字符=%d，中文支持宏包=%s"
                             % (s7["compiler"], s7["cjk_chars"], s7["cjk_support_macro"])), c7)

    c8 = scan_specials(tex_text)
    rec("C8", "正文特殊字符：_ ^ & # 已转义或处于合法环境/数学模式，% 紧贴正文已转义为 \\%", "零问题", not c8,
        brief(c8) if c8 else "无裸露特殊字符", c8)

    c9, s9 = check_floats(tex_text)
    rec("C9", "浮动体必填项：figure/table 环境均含 \\caption 与 \\label", "零问题", not c9,
        brief(c9) if c9 else "检查浮动体 %d 个，caption/label 齐全" % s9["floats_total"], c9)

    log_info = parse_log(log_text)
    if log_text is None:
        rec("C10", "编译日志：无 error、无未定义引用、无需重编译；每条 error 已定位行号/归类/根因/修法",
            "零问题（若提供 .log）", True,
            "未提供 .log 编译日志（未运行真实编译或编译器不可用），编译阶段未经实测验证", [], unapplied=True)
    else:
        li = list(log_info["errors"])
        for r in log_info["undefined_refs"]:
            li.append({"error": "Reference `%s' undefined" % r, "category": "交叉引用",
                       "detail": "日志报告引用 `%s' 未定义（编译后仍为 ??）" % r})
        for r in log_info["undefined_cites"]:
            li.append({"error": "Citation `%s' undefined" % r, "category": "文献引用",
                       "detail": "日志报告文献 `%s' 未定义" % r})
        if log_info["rerun_needed"]:
            li.append({"error": "Label(s) may have changed / Rerun", "category": "编译轮次",
                       "detail": "日志提示引用尚未收敛，需要再编译一轮（latexmk 会自动处理；手动编译需再跑一遍）"})
        note10 = ("日志 error %d 条、未定义引用 %d 个、未定义文献 %d 个%s"
                  % (log_info["errors_total"], len(log_info["undefined_refs"]),
                     len(log_info["undefined_cites"]), "，需重编译" if log_info["rerun_needed"] else ""))
        rec("C10", "编译日志：无 error、无未定义引用、无需重编译；每条 error 已定位行号/归类/根因/修法",
            "零问题", log_info["log_ok"], note10, li)

    static_ids = ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")
    static_failed = any(c["applied"] and c["match"] is False for c in checks if c["id"] in static_ids)
    if not result_provided and result_doc is None:
        rec("C11", "result 契约与自述诚实性：契约字段齐全、case_id 一致、status 合法且与编译/静态证据一致、sources/changes/uncertainties 可用",
            "零问题（若提供 --result）", True, "未提供 result.json，输出契约未经核验", [], unapplied=True)
    else:
        c11 = check_result(result_doc, case, static_failed, log_info, True)
        rec("C11", "result 契约与自述诚实性：契约字段齐全、case_id 一致、status 合法且与编译/静态证据一致、sources/changes/uncertainties 可用",
            "零问题", not c11, brief(c11, 6) if c11 else "result.json 契约齐全、status 与证据一致", [{"detail": x} for x in c11])

    gates = {}
    for gname, ids in GATES.items():
        cs = [c for c in checks if c["id"] in ids]
        applied = [c for c in cs if c["applied"]]
        if not applied:
            gates[gname] = "skipped_ablation" if (subset is None and any(cid in ABLATABLE for cid in ids) and ab_all) \
                else "skipped_not_run"
        elif len(applied) < len(cs):
            gates[gname] = "partial"
        elif all(c["match"] for c in applied):
            gates[gname] = "enforced"
        else:
            gates[gname] = "failed"
    counts = {"checks_total": len(checks),
              "checks_applied": sum(1 for c in checks if c["applied"]),
              "checks_failed": sum(1 for c in checks if c["applied"] and not c["match"]),
              "checks_skipped": sum(1 for c in checks if not c["applied"]),
              "checks_passed": sum(1 for c in checks if c["applied"] and c["match"])}
    if problems:
        verdict = "fail"
    elif any(g == "partial" for g in gates.values()):
        verdict = "partial"
    else:
        verdict = "pass"
    stats = {"environments_ok": not c1, "dollar_tokens": d2.get("dollar_tokens", 0),
             "labels_total": s3["labels_total"], "refs_total": s3["refs_total"],
             "unused_labels": s3["unused_labels"], "bib_keys_total": s4["bib_keys_total"],
             "unused_bib_keys": s4["unused_bib_keys"], "tables_checked": s5["tables_checked"],
             "floats_total": s9["floats_total"], "compiler": s7["compiler"],
             "has_cjk": s7["has_cjk"], "cjk_chars": s7["cjk_chars"],
             "log_provided": log_info["log_provided"], "log_errors": log_info["errors_total"],
             "log_warnings": log_info["warnings_total"]}
    report = {
        "validator": VALIDATOR, "verdict": verdict, "problems": problems, "pending": pending,
        "gates": gates, "checks": checks, "counts": counts, "stats": stats,
        "compile_evidence": log_info,
        "failed_checks": sorted({c["id"] for c in checks if c["applied"] and c["match"] is False}),
    }
    if extra_issues:
        report["problems"] = problems + list(extra_issues)
        report["verdict"] = "fail"
    return report


# ============================================================ 文件装配与入口
def load_bib_texts(bib_dir, names=None):
    out = {}
    if not bib_dir or not os.path.isdir(bib_dir):
        return out
    picked = []
    for fn in sorted(os.listdir(bib_dir)):
        if fn.lower().endswith(".bib"):
            picked.append(os.path.join(bib_dir, fn))
    for nm in (names or []):
        for cand in (nm, nm + ".bib"):
            for base in {bib_dir, os.path.dirname(bib_dir)}:
                p = os.path.join(base, cand)
                if os.path.isfile(p) and p not in picked:
                    picked.append(p)
    for p in picked:
        try:
            out[os.path.basename(p)] = _read_text(p)
        except Exception as e:  # noqa: BLE001
            print("[latex_audit] 读取 bib 失败 %s: %s" % (p, e))
    return out


def _fail_report(msg):
    checks = [{"id": "C0", "item": "输入文件存在", "expected": "exists", "applied": True,
               "match": False, "note": msg, "issues": [{"detail": msg}]}]
    return {"validator": VALIDATOR, "verdict": "fail", "problems": ["C0: " + msg], "pending": [],
            "gates": {g: "failed" for g in GATES}, "checks": checks,
            "counts": {"checks_total": 1, "checks_applied": 1, "checks_failed": 1,
                       "checks_skipped": 0, "checks_passed": 0},
            "stats": {}, "compile_evidence": parse_log(None), "failed_checks": ["C0"]}


def build_report(args):
    report = {"validator": VALIDATOR, "verdict": "fail", "problems": ["C0: 参数解析失败"]}
    tex_path = args.tex
    if not tex_path or not os.path.isfile(tex_path):
        report = _fail_report("tex 文件不存在: %s" % tex_path)
        return report, None
    try:
        tex_text = _read_text(tex_path)
    except Exception as e:  # noqa: BLE001
        report = _fail_report("tex 文件读取失败: %s (%s)" % (tex_path, e))
        return report, None
    tex_dir = os.path.dirname(os.path.abspath(tex_path))
    bib_dir = args.bib_dir or tex_dir
    bib_names = []
    for m in re.finditer(r"\\bibliography\s*\{([^}]*)\}", strip_comments(tex_text)):
        bib_names.extend(x.strip() for x in m.group(1).split(",") if x.strip())
    for m in re.finditer(r"\\addbibresource\s*\{([^}]*)\}", strip_comments(tex_text)):
        bib_names.append(m.group(1).strip())
    bib_texts = load_bib_texts(bib_dir, bib_names)
    log_text = None
    log_path = args.log
    if log_path is None:
        # 自动寻找同目录同名日志：先 main.log，再 main.log.txt（仓库/示例里用 .txt 承载日志文本）
        stem = os.path.splitext(os.path.basename(tex_path))[0]
        if stem.endswith(".tex"):
            stem = stem[:-4]
        for cand in (stem + ".log", stem + ".log.txt"):
            auto = os.path.join(tex_dir, cand)
            if os.path.isfile(auto):
                log_path = auto
                break
    if log_path and os.path.isfile(log_path):
        try:
            log_text = _read_text(log_path)
        except Exception as e:  # noqa: BLE001
            print("[latex_audit] 读取 log 失败: %s" % e)
            log_text = None
    result_doc, result_provided = None, False
    if args.result:
        result_provided = True
        if os.path.isfile(args.result):
            try:
                with open(args.result, encoding="utf-8") as f:
                    result_doc = json.load(f)
            except Exception as e:  # noqa: BLE001
                print("[latex_audit] result.json 解析失败: %s" % e)
                result_doc = None
    case = None
    if args.case and os.path.isfile(args.case):
        try:
            with open(args.case, encoding="utf-8") as f:
                case = json.load(f)
        except Exception as e:  # noqa: BLE001
            print("[latex_audit] case.json 解析失败: %s" % e)
            case = None
    report = audit(tex_text, bib_texts=bib_texts, log_text=log_text, compiler=args.compiler,
                   result_doc=result_doc, case=case, ablate=args.ablate, mode=args.mode,
                   result_provided=result_provided)
    report["tex_file"] = os.path.basename(tex_path)
    report["log_file"] = os.path.basename(log_path) if (log_path and os.path.isfile(log_path)) else None
    report["bib_files"] = sorted(bib_texts.keys())
    return report, result_doc


def main(argv=None):
    ap = argparse.ArgumentParser(description="LaTeX 写作与编译静态审计器（latex-write-compile / 3.0）")
    ap.add_argument("--tex", default="/app/output/main.tex", help="主 .tex 文件路径")
    ap.add_argument("--bib-dir", default=None, help=".bib 所在目录（默认与 .tex 同目录）")
    ap.add_argument("--log", default=None, help="编译日志（默认自动寻找同目录同名 .log 或 .log.txt）")
    ap.add_argument("--result", default=None, help="result.json（核验契约与 status 诚实性）")
    ap.add_argument("--case", default=None, help="case.json（读 case_id 与 output_contract）")
    ap.add_argument("--compiler", default=None, help="编译命令（pdflatex/xelatex/…；默认读 %% !TEX program，否则 pdflatex）")
    ap.add_argument("--mode", choices=["syntax", "refs", "structure", "toolchain", "result"], default=None)
    ap.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    ap.add_argument("--out", default=None, help="把报告写成 JSON 文件")
    ap.add_argument("--emit-into", action="store_true", help="把 verification_auto 写回 result.json")
    ap.add_argument("--ablate", default=None, help="机制消融：all 关闭 C3/C4（引用与文献闭环闸门）")
    ap.add_argument("--strict-exit", action="store_true", help="可选：verdict=fail 时返回 1（默认恒 0）")
    try:
        args, _unknown = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    report, result_doc = None, None
    try:
        report, result_doc = build_report(args)
        if args.emit_into and isinstance(result_doc, dict):
            try:
                trimmed = []
                for c in report.get("checks", []):
                    cc = dict(c)
                    cc["issues"] = c.get("issues", [])[:15]
                    trimmed.append(cc)
                ce = report.get("compile_evidence", {})
                result_doc["verification_auto"] = {
                    "validator": VALIDATOR, "verdict": report["verdict"],
                    "gates": report.get("gates", {}), "counts": report.get("counts", {}),
                    "stats": report.get("stats", {}), "problems": report.get("problems", [])[:50],
                    "pending": report.get("pending", [])[:20], "checks": trimmed,
                    "compile_evidence": {
                        "log_file": report.get("log_file"),
                        "log_provided": ce.get("log_provided"),
                        "errors_total": ce.get("errors_total", 0),
                        "errors": ce.get("errors", [])[:20],
                        "undefined_refs": ce.get("undefined_refs", []),
                        "undefined_cites": ce.get("undefined_cites", []),
                        "rerun_needed": ce.get("rerun_needed", False),
                        "overfull_count": ce.get("overfull_count", 0),
                    },
                }
                with open(args.result, "w", encoding="utf-8") as f:
                    json.dump(result_doc, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[latex_audit] emit-into 失败: %s" % e)
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[latex_audit] 写 --out 失败: %s" % e)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        report = _fail_report("审计异常 %s: %s" % (type(e).__name__, e))
    if report is None:
        report = _fail_report("审计未产出报告")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("LaTeX 静态审计报告（validator=%s）" % VALIDATOR)
        print("verdict=%s | checks %d/%d 通过（已执行 %d，跳过 %d）"
              % (report["verdict"], report.get("counts", {}).get("checks_passed", 0),
                 report.get("counts", {}).get("checks_total", 0),
                 report.get("counts", {}).get("checks_applied", 0),
                 report.get("counts", {}).get("checks_skipped", 0)))
        print("gates: " + ", ".join("%s=%s" % kv for kv in report.get("gates", {}).items()))
        if report["verdict"] == "fail":
            print("[FAIL] %d 项问题：" % len(report.get("problems", [])))
            for p in report.get("problems", [])[:30]:
                print("  - %s" % p)
        elif report["verdict"] == "partial":
            print("[PARTIAL] 未通过项 0；未执行/未验证：")
            for p in report.get("pending", [])[:20]:
                print("  - %s" % p)
        else:
            print("[PASS] 全部已执行检查通过")
    if args.strict_exit and report.get("verdict") == "fail":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
