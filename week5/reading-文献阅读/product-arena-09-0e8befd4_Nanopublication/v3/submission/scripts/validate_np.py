#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_np.py — 独立 TriG 结构校验器（纯标准库，退出码恒 0，结论看 JSON）。

用法：
  python3 validate_np.py /app/output/nanopubs.trig [--json]

检查（面向本 Skill 的四命名图约定，不做完整 RDF 解析）：
  1) 花括号配平；每个图块有名字
  2) 每个 nanopublication 四图齐全且非空：head(命名图为 np 本体或 #head) / #assertion / #provenance / #pubinfo
  3) head 含 a np:Nanopublication 与 np:hasAssertion / np:hasProvenance / np:hasPublicationInfo
  4) provenance 含 prov:wasDerivedFrom / npex:evidenceQuote / npex:evidenceLocation /
     npex:assertionStrength / npex:hedgingMarkers / npex:evidenceType / npex:confidenceBasis
  5) pubinfo 含 pav:createdBy / prov:generatedAtTime / dcterms:license
  6) assertion 图谓词不是字面量，至少 1 条三元组
  7) 辅助图（如来源题录图）只要求花括号配平
输出 JSON：{"ok": bool, "n_nanopubs": N, "problems": [...], "trig": path}
"""
import json
import os
import re
import sys
import traceback

FRAGS = ("assertion", "provenance", "pubinfo", "head")


def split_base_frag(uri):
    for f in FRAGS:
        for sep in ("#", ":", "/"):
            suf = sep + f
            if uri.endswith(suf) and len(uri) > len(suf):
                cut = len(suf) if sep != ":" else len(f)
                return uri[:-cut], f
    return uri, "root"


def report(text):
    problems = []
    clean_lines = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        clean_lines.append(line)
    clean = "\n".join(clean_lines)
    if clean.count("{") != clean.count("}"):
        problems.append("braces_unbalanced")
    blocks = []
    for m in re.finditer(r'([^\s{}]+)\s*\{', clean):
        start = m.end() - 1
        depth = 0
        end = None
        for i in range(start, len(clean)):
            if clean[i] == "{":
                depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end is None:
            problems.append("graph_unclosed:%s" % m.group(1))
            continue
        blocks.append((m.group(1), clean[start + 1:end]))
    if not blocks:
        problems.append("no_graph_blocks")
        return {"ok": False, "n_nanopubs": 0, "problems": problems}

    nps, order = {}, []
    for uri, body in blocks:
        uri = uri.strip().strip("<>").strip()
        base, frag = split_base_frag(uri)
        if base not in nps:
            nps[base] = {}
            order.append(base)
        nps[base][frag] = body

    n_np = 0
    for base in order:
        parts = nps[base]
        if not (set(parts) & {"assertion", "provenance", "pubinfo", "head", "root"}):
            continue  # 辅助图
        if "np:Nanopublication" not in " ".join(parts.values()):
            continue  # 辅助图（如来源题录）
        n_np += 1
        tag = base[-40:]
        issues = []
        head_body = None
        for frag, body in parts.items():
            if "np:Nanopublication" in body:
                head_body = body
        if head_body is None:
            issues.append("missing_head")
        else:
            for prop in ("np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo"):
                if prop not in head_body:
                    issues.append("head_missing_" + prop.split(":")[1])
        for f in ("assertion", "provenance", "pubinfo"):
            if f not in parts:
                issues.append("missing_graph_" + f)
            elif not parts[f].strip():
                issues.append("empty_graph_" + f)
        pv = parts.get("provenance", "")
        if pv:
            for prop in ("prov:wasDerivedFrom", "npex:evidenceQuote", "npex:evidenceLocation",
                         "npex:assertionStrength", "npex:hedgingMarkers", "npex:evidenceType",
                         "npex:confidenceBasis"):
                if prop not in pv:
                    issues.append("provenance_missing_" + prop.split(":")[1])
        pi = parts.get("pubinfo", "")
        if pi:
            for prop in ("pav:createdBy", "prov:generatedAtTime", "dcterms:license"):
                if prop not in pi:
                    issues.append("pubinfo_missing_" + prop.split(":")[1])
        asrt = parts.get("assertion", "")
        if asrt:
            if not asrt.strip():
                issues.append("empty_graph_assertion")
            for line in asrt.splitlines():
                seg = line.strip().split()
                if len(seg) >= 2 and seg[1].startswith('"'):
                    issues.append("assertion_predicate_is_literal")
        for it in issues:
            problems.append("%s@%s" % (it, tag))
    return {"ok": not problems and n_np > 0, "n_nanopubs": n_np, "problems": problems}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    path = args[0] if args else "/app/output/nanopubs.trig"
    if not os.path.isfile(path):
        print(json.dumps({"ok": False, "n_nanopubs": 0, "problems": ["trig_file_not_found"], "trig": path}, ensure_ascii=False))
        return 0
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except Exception:
        print(json.dumps({"ok": False, "n_nanopubs": 0, "problems": ["trig_unreadable"], "trig": path}, ensure_ascii=False))
        return 0
    rep = report(text)
    rep["trig"] = path
    print(json.dumps(rep, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "problems": ["validator_crashed"], "error": traceback.format_exc()[-400:]}, ensure_ascii=False))
        sys.exit(0)
