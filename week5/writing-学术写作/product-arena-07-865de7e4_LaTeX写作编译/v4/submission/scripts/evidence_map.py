#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evidence_map.py — 成稿数字回证（latex-write-compile / 4.0，advisory）。

把 main.tex 正文里的数字逐条拿到 /input/case.json（及同目录文本材料）里找来源：
  - 材料里找得到 → matched；
  - 找不到 → 进入 unmatched 列表（行号 + 上下文），由 Agent 逐条核对：
    确属材料外事实/推导值 → 写进 result.uncertainties[] 并说明；
    确属 LaTeX 排版参数（列宽、字号、间距）→ 忽略（本脚本已按规则先剔除大部分）。

这是 advisory（建议性）检查：不改变 status、不影响 verdict、不判 fail，只把
「数字可回溯率」与未匹配清单写进 result.json 的 evidence_auto 键（独立键，不覆盖
verification_auto / gain_evidence / build_auto）。

任何路径退出码恒 0；仅当显式加 --strict-exit 且 match_rate 低于 --min-rate 时返回 1。

用法：
  python3 scripts/evidence_map.py --tex /app/output/main.tex --case /input/case.json \
      --result /app/output/result.json --emit-into --json
"""
import argparse
import json
import os
import re
import sys
import traceback

sys.dont_write_bytecode = True

TOOL = "latex-write-compile/evidence/4.0"
TEXT_EXT = (".txt", ".md", ".markdown", ".tex", ".bib", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".rst", ".html", ".htm")

# 结构/排版命令：其参数里的数字不是「事实数字」，整段剔除后再抽取
LAYOUT_CMDS = (
    "vspace", "hspace", "addvspace", "setlength", "addtolength", "rule", "scalebox", "resizebox",
    "fontsize", "linespread", "setcounter", "addtocounter", "arraystretch", "tabcolsep", "extracolsep",
    "includegraphics", "multicolumn", "multirow", "cmidrule", "cline", "parbox", "makebox", "raisebox",
    "rotatebox", "textcolor", "color", "begin", "end", "label", "ref", "eqref", "pageref", "autoref",
    "cite", "citep", "citet", "nocite", "bibitem", "bibliography", "bibliographystyle", "addbibresource",
    "url", "href", "input", "include", "documentclass", "usepackage", "geometry", "hypersetup",
)
LAYOUT_RE = re.compile(r"\\(?:" + "|".join(LAYOUT_CMDS) + r")\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})+")
NEWCMD_RE = re.compile(r"\\(?:newcommand|renewcommand|providecommand|def|edef|gdef|xdef|newenvironment|renewenvironment|DeclareMathOperator|DeclareRobustCommand)\b[^\n]*")
SUPSUB_RE = re.compile(r"[_^]\{[^{}]*\}")  # 上下标里的数字是索引/幂次，不是事实数字
UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?\s*(?:pt|em|ex|cm|mm|in|bp|pc|sp|\\[A-Za-z]+)")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![A-Za-z0-9_.])|(?<![A-Za-z0-9_.])-?\d+(?:\.\d+)?(?![A-Za-z0-9_.])")


def _read_text(path, limit=4 * 1024 * 1024):
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, "rb") as f:
                raw = f.read(limit)
            return raw.decode(enc, errors="replace")
        except OSError:
            return ""
        except UnicodeDecodeError:
            continue
    return ""


def strip_comments(tex):
    """去掉未转义的 % 注释，保留转义 \\%。"""
    out = []
    for line in tex.split("\n"):
        res, i, n = [], 0, len(line)
        while i < n:
            ch = line[i]
            if ch == "\\" and i + 1 < n:
                res.append(line[i:i + 2])
                i += 2
                continue
            if ch == "%":
                break
            res.append(ch)
            i += 1
        out.append("".join(res))
    return "\n".join(out)


def strip_verbatim(tex):
    tex = re.sub(r"\\begin\{(verbatim\*?|lstlisting|minted|Verbatim)\}.*?\\end\{\1\}", "", tex, flags=re.S)
    tex = re.sub(r"\\verb\*?([^\sA-Za-z]).*?\1", "", tex)
    return tex


def norm_num(tok):
    """规范数字：去千分位、去前导 +、去多余尾零。返回规范字符串。"""
    t = tok.replace(",", "").lstrip("+")
    neg = t.startswith("-")
    if neg:
        t = t[1:]
    if "." in t:
        t = t.rstrip("0").rstrip(".")
        if t == "":
            t = "0"
    t = t.lstrip("0") or "0"
    if t.startswith("."):
        t = "0" + t
    return ("-" if neg and t != "0" else "") + t


def extract_numbers_from_tex(tex):
    """从 tex 正文抽取事实数字，返回 [{line, number, context}]。"""
    code = strip_verbatim(strip_comments(tex or ""))
    lines = code.split("\n")
    out, seen_line = [], set()
    for ln, line in enumerate(lines, 1):
        s = NEWCMD_RE.sub(" ", line)
        # \begin{tabular}{...} 等结构参数：逐次剥离（可能嵌套）
        for _ in range(4):
            s2 = LAYOUT_RE.sub(" ", s)
            if s2 == s:
                break
            s = s2
        s = SUPSUB_RE.sub(" ", s)
        s = UNIT_RE.sub(" ", s)
        for m in NUM_RE.finditer(s):
            raw = m.group(0)
            if len(raw.lstrip("-").replace(",", "").replace(".", "")) > 12:
                continue  # 超长串（编号/哈希）不当事实数字
            key = (ln, raw)
            if key in seen_line:
                continue
            seen_line.add(key)
            a = max(0, m.start() - 28)
            b = min(len(s), m.end() + 28)
            out.append({"line": ln, "number": raw, "norm": norm_num(raw), "context": s[a:b].strip()})
    return out


def extract_numbers_from_text(text):
    nums = set()
    for m in NUM_RE.finditer(text or ""):
        raw = m.group(0)
        if len(raw.lstrip("-").replace(",", "").replace(".", "")) > 12:
            continue
        nums.add(norm_num(raw))
    return nums


def _collect_strings(obj, buf, depth=0):
    if depth > 8:
        return
    if isinstance(obj, str):
        buf.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_strings(v, buf, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _collect_strings(v, buf, depth + 1)


def material_numbers(case_path, materials_dir=None, exclude=None):
    """汇集 case.json 全部字符串 + 同目录文本材料里的数字集合（exclude: 需排除的成稿/产物路径，避免自证）。"""
    texts = []
    ex = set(os.path.abspath(x) for x in (exclude or []) if x)
    case = None
    if case_path and os.path.isfile(case_path):
        try:
            with open(case_path, encoding="utf-8") as f:
                case = json.load(f)
            _collect_strings(case, texts)
        except Exception:  # noqa: BLE001
            case = None
            texts.append(_read_text(case_path))
    mdir = materials_dir or (os.path.dirname(os.path.abspath(case_path)) if case_path else None)
    files = 0
    if mdir and os.path.isdir(mdir):
        for root, _dirs, names in os.walk(mdir):
            for name in names:
                if not name.lower().endswith(TEXT_EXT):
                    continue
                p = os.path.join(root, name)
                if os.path.abspath(p) == os.path.abspath(case_path or "") or os.path.abspath(p) in ex:
                    continue
                if name.lower() in ("result.json", "evidence_auto.json", "build_report.json"):
                    continue
                try:
                    if os.path.getsize(p) > 4 * 1024 * 1024:
                        continue
                except OSError:
                    continue
                files += 1
                texts.append(_read_text(p))
    nums = set()
    for t in texts:
        nums |= extract_numbers_from_text(t)
    return nums, case, files


def _emit(doc, result_path):
    if not result_path:
        return "no_target"
    tgt = None
    if os.path.isfile(result_path):
        try:
            with open(result_path, encoding="utf-8") as f:
                tgt = json.load(f)
            if not isinstance(tgt, dict):
                return "target_not_object"
        except Exception:  # noqa: BLE001
            return "target_parse_error"
    else:
        tgt = {}
    tgt["evidence_auto"] = doc
    try:
        d = os.path.dirname(os.path.abspath(result_path))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(tgt, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except Exception:  # noqa: BLE001
        return "write_error"
    return "ok"


def analyze(tex_path, case_path=None, materials_dir=None, max_list=200):
    rep = {"tool": TOOL, "mode": "advisory", "available": False,
           "tex": os.path.abspath(tex_path) if tex_path else None,
           "case": os.path.abspath(case_path) if case_path else None,
           "tex_numbers": 0, "unique_numbers": 0, "matched_unique": 0,
           "match_rate": None, "material_numbers_total": 0, "material_files": 0,
           "unmatched": [], "notes": []}
    if not tex_path or not os.path.isfile(tex_path):
        rep["notes"].append("tex 文件不存在：%s" % tex_path)
        return rep
    rep["available"] = True
    tex = _read_text(tex_path)
    if not tex:
        rep["notes"].append("tex 文件为空")
        return rep
    items = extract_numbers_from_tex(tex)
    mats, _case, nfiles = material_numbers(case_path, materials_dir, exclude=[tex_path])
    rep["material_numbers_total"] = len(mats)
    rep["material_files"] = nfiles
    if not mats:
        rep["notes"].append("未找到材料文本或材料中无数字（检查 --case 路径与 --materials-dir）；无法做数字回证，只列成稿数字")
    uniq = {}
    for it in items:
        uniq.setdefault(it["norm"], it)
    matched = [u for u in uniq if u in mats]
    unmatched = [uniq[u] for u in uniq if u not in mats]
    rep["tex_numbers"] = len(items)
    rep["unique_numbers"] = len(uniq)
    rep["matched_unique"] = len(matched)
    rep["match_rate"] = round(len(matched) / len(uniq), 4) if uniq else None
    unmatched.sort(key=lambda x: x["line"])
    rep["unmatched"] = [{"line": x["line"], "number": x["number"], "context": x["context"]} for x in unmatched[:max_list]]
    rep["unmatched_total"] = len(unmatched)
    if unmatched:
        rep["notes"].append("未在材料中找到的数字 %d 个（unique）：逐条核对——属材料外事实/推导值写入 result.uncertainties[]，属排版参数可忽略"
                            % len(unmatched))
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description="成稿数字回证（advisory，latex-write-compile / 4.0）")
    ap.add_argument("--tex", default="/app/output/main.tex", help="主 .tex 文件路径")
    ap.add_argument("--case", default="/input/case.json", help="case.json（读取材料文本；默认 /input/case.json）")
    ap.add_argument("--materials-dir", default=None, help="额外材料目录（默认 case.json 同目录）")
    ap.add_argument("--result", default=None, help="result.json 路径（配合 --emit-into）")
    ap.add_argument("--emit-into", action="store_true", help="把 evidence_auto 写回 result.json（独立键）")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    ap.add_argument("--out", default=None, help="把报告写成 JSON 文件")
    ap.add_argument("--min-rate", type=float, default=0.0, help="仅在 --strict-exit 时使用：match_rate 低于该值返回 1")
    ap.add_argument("--strict-exit", action="store_true", help="可选：match_rate 低于 --min-rate 时返回 1（默认恒 0）")
    try:
        args, _unknown = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    try:
        rep = analyze(args.tex, case_path=args.case, materials_dir=args.materials_dir)
        if args.emit_into:
            rep["emit"] = _emit(rep, args.result or os.path.join(os.path.dirname(os.path.abspath(args.tex or ".")), "result.json"))
        if args.out:
            try:
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(rep, f, ensure_ascii=False, indent=2)
                    f.write("\n")
            except Exception as e:  # noqa: BLE001
                rep.setdefault("notes", []).append("写 --out 失败: %s" % e)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print("evidence_map: numbers=%s unique=%s matched=%s rate=%s unmatched=%s"
                  % (rep.get("tex_numbers"), rep.get("unique_numbers"), rep.get("matched_unique"),
                     rep.get("match_rate"), rep.get("unmatched_total", 0)))
        if args.strict_exit and rep.get("match_rate") is not None and rep["match_rate"] < args.min_rate:
            return 1
        return 0
    except Exception as e:  # noqa: BLE001
        fail = {"tool": TOOL, "available": False, "match_rate": None, "unmatched": [],
                "notes": ["脚本异常已捕获，rc=0：%s: %s" % (type(e).__name__, e)], "trace": traceback.format_exc()[-600:]}
        if args.json:
            print(json.dumps(fail, ensure_ascii=False, indent=2))
        else:
            print("evidence_map: script_error %s" % e)
        return 0


if __name__ == "__main__":
    sys.exit(main())
