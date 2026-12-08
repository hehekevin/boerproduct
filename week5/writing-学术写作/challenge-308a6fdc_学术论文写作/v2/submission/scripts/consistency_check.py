#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""consistency_check.py — 成稿一致性检查（章节完整性 / 结构规范 / 引用对应 / 术语统一）
输入: draft.md + constraints.json（必含 required_sections；可选 citation_style、word_range、terms）
输出: check_report.json（逐项 pass/fail/warn + 修复建议），退出码 fail=1

检查项:
 1) 章节完整性: required_sections 逐个在稿内找到（标题行模糊匹配）
 2) 引用对应: 正文引用标记 [n] 或 (Author, Year) 是否都在参考文献表里；反之孤立条目报告
 3) 引用格式: citation_style 为 gbt7714/apa/vancouver 时抽查条目形态
 4) 术语统一: terms 中每个规范名在稿内出现时，其别名（括号内列出）出现次数应为 0（首次定义除外）
 5) 字数范围: word_range=[min,max]（中文字符计）
 6) 图表引用: 图/表编号（图1、Figure 2、表3…）在稿内首次出现顺序是否递增且被正文提及
"""
import argparse, json, os, re, sys

def _norm_head(s):
    return re.sub(r"[\s#*_:：·\-—0-9.]+", "", s).lower()

def check_sections(draft, required):
    heads = []
    for line in draft.splitlines():
        m = re.match(r"^\s*#{1,6}\s*(.+)$", line)
        if m:
            heads.append(_norm_head(m.group(1)))
        elif re.match(r"^\s*(第?[一二三四五六七八九十\d]+[、.．章节])\s*\S+", line):
            heads.append(_norm_head(line))
    found = []
    missing = []
    for sec in required:
        key = _norm_head(sec)
        hit = any(key in h or h in key for h in heads if h)
        (found if hit else missing).append(sec)
    return {"item": "sections_complete", "template_value": required, "applied": found,
            "missing": missing, "match": not missing,
            "verdict": "pass" if not missing else "fail",
            "hint": "补齐缺失章节标题；确属不适用的章节在 [待核]/边界说明中显式声明，不要静默省略。" if missing else ""}

def _ref_table(draft):
    """返回 (正文中的引用标记集合, 参考文献条目编号集合, 参考文献区文本)"""
    cites = set()
    for m in re.finditer(r"\[(\d{1,3}(?:\s*[,，\-]\s*\d{1,3})*)\]", draft):
        for part in re.split(r"[,，\-]", m.group(1)):
            if part.strip().isdigit():
                cites.add(int(part.strip()))
    # 参考文献区：标题之后或最后 40 行
    ref_zone = ""
    for pat in (r"##?\s*参\s*考\s*文\s*献", r"##?\s*References", r"REFENCES", r"参考文献[:：]"):
        m = re.search(pat, draft, re.I)
        if m:
            ref_zone = draft[m.end():]
            break
    if not ref_zone:
        ref_zone = "\n".join(draft.splitlines()[-40:])
    entries = set()
    for line in ref_zone.splitlines():
        m = re.match(r"^\s*[\[(]?(\d{1,3})[\]).]\s", line)
        if m:
            entries.add(int(m.group(1)))
    return cites, entries, ref_zone

def check_citations(draft, style):
    cites, entries, ref_zone = _ref_table(draft)
    if not cites and not entries:
        return {"item": "citations", "gate": "skipped_not_provided",
                "template_value": style or "numbered-citations", "applied": None, "match": None,
                "verdict": "warn", "gate_note": "稿内未检测到编号引用，本项未实际运行；下游不得宣称引用已核对。",
                "hint": "若任务要求引用则必须补。"}
    orphan_cites = sorted(c for c in cites if c not in entries)
    orphan_entries = sorted(e for e in entries if e not in cites)
    style_bad = []
    if style and entries:
        lines = [l for l in ref_zone.splitlines() if re.match(r"^\s*[\[(]?\d{1,3}[\]).]", l)]
        for l in lines[:30]:
            if style == "gbt7714" and not re.search(r"\[\s*(J|M|D|C|N|R|S|P|DB/OL|EB/OL)", l):
                style_bad.append(l[:80])
            elif style == "apa" and not re.search(r"\(\d{4}[a-z]?\)", l):
                style_bad.append(l[:80])
            elif style == "vancouver" and not re.search(r"\.\s", l):
                style_bad.append(l[:80])
    out = {"item": "citations", "gate": "enforced",
           "template_value": {"style": style}, "applied": {"cited": sorted(cites), "listed": sorted(entries)},
           "match": not (orphan_cites or style_bad),
           "cited_not_listed": orphan_cites, "listed_not_cited": orphan_entries,
           "style": style, "style_suspect": style_bad,
           "verdict": "pass" if not (orphan_cites or style_bad) else "fail",
           "hint": "正文引用必须在文献表有条目；风格可疑行按目标格式逐条修正。"}
    if orphan_entries:
        out["verdict"] = "warn" if out["verdict"] == "pass" else out["verdict"]
        out["hint"] += "；listed_not_cited 为文献表未在正文引用的条目，按需删除或补引用。"
    return out

def check_terms(draft, terms):
    if not terms:
        return {"item": "terms_consistent", "gate": "skipped_not_provided",
                "verdict": "warn", "gate_note": "constraints 未提供 terms，本项未运行；下游不得宣称术语已核对。",
                "template_value": None, "applied": None, "match": None}
    bad = []
    for canon, aliases in (terms or {}).items():
        first = re.search(re.escape(canon), draft)
        for a in aliases:
            for m in re.finditer(re.escape(a), draft):
                if first and m.start() < first.start():
                    continue  # 首次定义前允许出现
                # 首次出现若是"规范名（别名）"定义形式则允许
                ctx = draft[max(0, m.start() - len(canon) - 2):m.end() + 2]
                if canon in ctx:
                    continue
                bad.append({"canonical": canon, "alias": a, "line": draft[:m.start()].count("\n") + 1})
    return {"item": "terms_consistent", "gate": "enforced",
            "template_value": {c: list(a) for c, a in terms.items()}, "applied": bad[:50],
            "match": not bad, "violations": bad[:50],
            "verdict": "pass" if not bad else "warn",
            "hint": "别名应统一为规范名（首次定义处可写: 规范名（别名））。"}

def check_words(draft, word_range):
    if not word_range:
        return {"item": "word_range", "gate": "skipped_not_provided",
                "verdict": "warn", "gate_note": "constraints 未提供 word_range，本项未运行。",
                "template_value": None, "applied": None, "match": None}
    n = len(re.findall(r"[\u4e00-\u9fff]", draft))
    lo, hi = word_range
    return {"item": "word_range", "gate": "enforced", "count": n,
            "template_value": word_range, "applied": n, "match": lo <= n <= hi,
            "verdict": "pass" if lo <= n <= hi else "warn",
            "hint": f"中文字符数 {n} 超出 [{lo},{hi}]，按任务约束增删。"}

def check_figures(draft):
    seq = []
    for m in re.finditer(r"(?:图|表|Figure|Fig\.?|Table)\s*(\d+)", draft):
        seq.append(int(m.group(1)))
    ok = all(b >= a for a, b in zip(seq, seq[1:]))
    firsts = []
    for pat in (r"图\s*(\d+)", r"表\s*(\d+)"):
        seen = set()
        for m in re.finditer(pat, draft):
            n = int(m.group(1))
            if n not in seen:
                seen.add(n); firsts.append(n)
    mono = all(b > a for a, b in zip(firsts, firsts[1:]))
    return {"item": "figures_order", "gate": "enforced", "mentions": seq[:60], "first_appearance_monotonic": mono,
            "template_value": "figure/table numbers increase in first-mention order",
            "applied": firsts, "match": mono,
            "verdict": "pass" if mono else "warn",
            "hint": "图表编号应按正文首次提及顺序递增。"}


def _tokens(s):
    return set(w.lower() for w in re.findall(r"[A-Za-z]{4,}|[\u4e00-\u9fff]{2,4}", s or ""))


def _extract_refs_from_dir(extracted_dir):
    """从 extracted/M*.txt 提取参考文献条目（id + text）。

    判定：行含 DOI（10.xxxx/...）或行以 [数字] 开头且较长，视为参考文献条目。
    返回 {id: {text: 全文文本}}。
    """
    import glob as _g
    refs = {}
    entry_re = re.compile(r"(?m)(?:^|\n)\s*(?:\[(\d{1,3})\]|(\d{1,3})[.)、])\s*(\S.{2,})")
    doi_re = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
    for fp in sorted(_g.glob(os.path.join(extracted_dir, "M*.txt"))):
        try:
            txt = open(fp, encoding="utf-8").read()
        except Exception:
            continue
        # 先看是否含 DOI / 参考文献区
        for m in doi_re.finditer(txt):
            # 向上找该 DOI 所在行的条目开头
            line_start = txt.rfind("\n", 0, m.start()) + 1
            line_end = txt.find("\n", m.start())
            if line_end == -1:
                line_end = len(txt)
            line = txt[line_start:line_end].strip()
            if "[SRC:" in line:
                line = re.sub(r"^\[SRC:[^\]]+\]\s*", "", line)
            if not line:
                continue
            rid = re.match(r"^\s*\[?(\d{1,3})\]?[.)、]?", line)
            rid = rid.group(1) if rid else None
            key = rid or str(len(refs) + 1)
            refs[key] = refs.get(key, {"text": ""})
            if line not in refs[key]["text"]:
                refs[key]["text"] += line + " "
    # 补充非 DOI 但编号开头的条目（无 DOI 的文献）
    if not refs:
        for fp in sorted(_g.glob(os.path.join(extracted_dir, "M*.txt"))):
            try:
                txt = open(fp, encoding="utf-8").read()
            except Exception:
                continue
            for m in entry_re.finditer(txt):
                rid = (m.group(1) or m.group(2))
                body = m.group(3).strip()
                if len(body) < 20:
                    continue
                refs.setdefault(rid, {"text": ""})
                if body not in refs[rid]["text"]:
                    refs[rid]["text"] += body + " "
    return refs


def check_citation_support(draft, refs):
    """引用↔论断词重叠支撑度：每条 [n] 引用所在句与该条目文本须有实质词重叠。

    refs: {id: {text}} 或 list。为空则诚实标 skipped_not_provided。
    """
    if not refs:
        return {"item": "citation_support", "gate": "skipped_not_provided", "verdict": "warn",
                "gate_note": "未提供参考文献条目文本，引用支撑度未实际运行；下游不得宣称引用已核对。",
                "template_value": None, "applied": None, "match": None}
    ref_map = {}
    if isinstance(refs, dict):
        ref_map = {str(k): v.get("text", "") if isinstance(v, dict) else str(v) for k, v in refs.items()}
    elif isinstance(refs, list):
        ref_map = {str(r.get("id", r.get("no", i + 1))): (r.get("text") or r.get("title") or "") if isinstance(r, dict) else str(r)
                   for i, r in enumerate(refs)}
    issues = []
    for sent in re.split(r"(?<=[。！？；.!?;])\s*|\n+", draft):
        markers = re.findall(r"\[(\d+(?:[-,]\d+)*)\]", sent)
        if not markers:
            continue
        for mk in markers:
            ids = []
            for part in mk.split(","):
                if "-" in part:
                    try:
                        a, b = part.split("-")[:2]
                        ids.extend(str(i) for i in range(int(a), int(b) + 1))
                    except ValueError:
                        pass
                else:
                    ids.append(part)
            for rid in ids:
                src = ref_map.get(rid, "")
                if not src:
                    issues.append({"citation": rid, "sentence": sent[:100],
                                   "reason": "citation_missing_source"})
                    continue
                sw = _tokens(src); tw = _tokens(sent)
                overlap = len(sw & tw) / max(1, min(len(sw), 40))
                if overlap < 0.15:
                    issues.append({"citation": rid, "sentence": sent[:100], "overlap": round(overlap, 2),
                                   "reason": "citation_weak_support"})
    return {"item": "citation_support", "gate": "enforced",
            "template_value": "每条引用所在句与该条文献目题词重叠≥0.15",
            "applied": {"n_refs": len(ref_map), "checked_citations": len({i for i in ref_map})},
            "issues": issues, "match": not issues,
            "verdict": "pass" if not issues else "warn",
            "hint": "弱关联/缺失来源的引用需确认是否真正支撑该句，装饰性引用应删除。"}


def check_abstract_body(draft):
    """摘要-正文数值呼应：摘要中的数值必须在正文（引言之后）也出现。"""
    m = re.search(r"(?is)(摘要|abstract)\s*[:：]?(.*?)(?=关键词|keywords|1\.?\s*[引绪前言]|introduction|一、|二、)", draft)
    if not m:
        return {"item": "abstract_body_consistency", "gate": "skipped_not_provided",
                "verdict": "warn", "gate_note": "未定位到摘要区，本项未运行。",
                "template_value": None, "applied": None, "match": None}
    abs_nums = [n for n in re.findall(r"\d+(?:\.\d+)?", m.group(2)) if len(n) > 1]
    body = draft[m.end():]
    absent = [n for n in abs_nums if n not in body]
    return {"item": "abstract_body_consistency", "gate": "enforced",
            "template_value": "摘要数值须在正文再现", "applied": {"abstract_numbers": abs_nums, "absent_in_body": absent},
            "match": not absent, "verdict": "pass" if not absent else "warn",
            "hint": "摘要中出现的数值应在正文结果/讨论中再次出现，否则检查是否漏写或摘要数字有误。"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", required=True)
    ap.add_argument("--constraints", required=True, help="constraints.json（含 required_sections 等键）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--refs", default=None, help="参考文献条目 JSON（id/text）或引用表文件")
    ap.add_argument("--extracted-dir", default=None, help="extracted/M*.txt 目录，用于自动提取参考文献条目")
    args = ap.parse_args()
    gates, draft = {}, ""
    try:
        draft = open(args.draft, encoding="utf-8").read()
        gates["draft_readable"] = "enforced"
    except Exception as e:
        gates["draft_readable"] = "unreadable"
        report = {"draft": args.draft, "gates": gates, "results": [], "fail": 1, "verdict": "fail",
                  "gate_note": "draft 无法读取（unreadable），全部一致性检查未运行；下游不得宣称已核对。",
                  "error": str(e)}
        if args.out:
            os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
            json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps({"verdict": "fail", "fail": 1, "gate": "unreadable"}, ensure_ascii=False))
        return 1
    try:
        con = json.load(open(args.constraints, encoding="utf-8"))
        gates["constraints_readable"] = "enforced"
    except Exception as e:
        gates["constraints_readable"] = "unreadable"
        con = {}
        gates["constraints_error"] = str(e)
    # 引用↔论断支撑度（引入 grok 的 citation_weak_support 能力，从 extracted 或 --refs 取条目文本）
    refs = None
    if args.extracted_dir and os.path.isdir(args.extracted_dir):
        refs = _extract_refs_from_dir(args.extracted_dir)
    if not refs and args.refs and os.path.exists(args.refs):
        try:
            refs = json.load(open(args.refs, encoding="utf-8"))
        except Exception:
            refs = None
    results = [
        check_sections(draft, con.get("required_sections") or []),
        check_citations(draft, con.get("citation_style")),
        check_citation_support(draft, refs),
        check_abstract_body(draft),
        check_terms(draft, con.get("terms")),
        check_words(draft, con.get("word_range")),
        check_figures(draft),
    ]
    gates["required_sections"] = "enforced" if (con.get("required_sections") or []) else "not_found"
    for r in results:
        if r.get("gate"):
            gates[r["item"]] = r["gate"]
    hard_fail = [r for r in results if r.get("verdict") == "fail"]
    skipped = [r["item"] for r in results if r.get("gate") == "skipped_not_provided"]
    report = {"draft": args.draft, "gates": gates, "results": results,
              "fail": len(hard_fail), "skipped": skipped,
              "verdict": "pass" if not hard_fail else "fail",
              "hint": "fail 项必须修复后重跑；warn 项写入 result.json 的 uncertainty。",
              "gate_note": ("存在 skipped 检查项（%s）：这些闸门未实际运行，下游不得宣称已核对。" % ",".join(skipped)) if skipped else ""}
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"verdict": report["verdict"], "fail": report["fail"],
                      "gates": gates,
                      "items": [r.get("item") + ":" + r.get("verdict", "?") for r in results]}, ensure_ascii=False))
    return 1 if hard_fail else 0

if __name__ == "__main__":
    sys.exit(main())
