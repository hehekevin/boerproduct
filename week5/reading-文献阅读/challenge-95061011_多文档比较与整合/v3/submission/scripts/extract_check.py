#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract_check.py — Step2.5：对模型抽取的 papers.json 做证据逐字核验与补格。

用法：
  python extract_check.py --papers /app/work/papers.json --corpus /app/work/corpus.json \
      --workorder /app/work/workorder.json --out /app/work/extract_report.json \
      --annotated /app/work/papers_checked.json

职责：
  1) 按 workorder 的 docs × fields 校验完备性：缺格自动补 not_reported（记 missing_filled），
     未知 field_id / document_id 报错；
  2) 每个 reported / not_comparable 格的 evidence.quote 逐字核对：
     - 归一化（NFKC/小写/去空白/统一引号破折号/软连字符/全角）后在所引段落找回 → quote_scope=paragraph；
     - 只在所引文档全文找回 → quote_scope=document（段落号可能行合并偏差，给出 suggested_paragraph_id）；
     - 在所引文档找不到但别的文档有 → quote_scope=other_document（给出 suggested_document_id）；
     - 都没有 → quote_scope=missing（error，必须回原文改 quote/位置，禁止编造）；
  3) 字段口径随值：reported 且 value 含数字时，units 或 context 至少一个非空（否则 error）；
  4) 输出报告 + 注释后的 papers_checked.json（供 compare_engine 使用）。
"""
import argparse
import json
import os
import re
import sys
import unicodedata


def load_json(p, default=None):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return default
    return default


_PUNCT_MAP = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
    "\u2212": "-", "\u00ad": "", "\u200b": "", "\ufeff": "", "\u00a0": " ", "\u3000": " ",
    "\uff0c": ",", "\u3002": ".", "\uff1b": ";", "\uff1a": ":", "\uff08": "(", "\uff09": ")",
    "\uff05": "%", "\u2103": "°c", "µ": "u", "μ": "u", "×": "x", "⁰": "0", "¹": "1", "²": "2",
    "³": "3", "⁻": "-", "⁴": "4",
}


def norm(s):
    s = unicodedata.normalize("NFKC", str(s if s is not None else ""))
    for k, v in _PUNCT_MAP.items():
        s = s.replace(k, v)
    s = s.lower()
    s = re.sub(r"\s+", "", s)
    return s


def build_index(corpus):
    idx = {}
    for d in (corpus or {}).get("docs") or []:
        sid = d.get("source_document_id")
        paras = {}
        for p in d.get("paragraphs") or []:
            paras[p["paragraph_id"]] = {"text": p["text"], "n": norm(p["text"])}
        full = norm(" ".join(p["text"] for p in d.get("paragraphs") or []))
        idx[sid] = {"paras": paras, "full": full}
    return idx


def locate(idx, doc_id, para_id, quote):
    """返回 (scope, suggested_paragraph_id, suggested_document_id)。"""
    nq = norm(quote)
    if not nq:
        return "empty", None, None
    d = idx.get(doc_id)
    if d:
        p = d["paras"].get(para_id)
        if p and nq in p["n"]:
            return "paragraph", None, None
        if nq in d["full"]:
            for pid, pv in d["paras"].items():
                if nq in pv["n"]:
                    return "document", pid, None
            return "document", None, None
    for sid, dd in idx.items():
        if sid == doc_id:
            continue
        if nq in dd["full"]:
            for pid, pv in dd["paras"].items():
                if nq in pv["n"]:
                    return "other_document", pid, sid
            return "other_document", None, sid
    return "missing", None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--papers", default="/app/work/papers.json")
    ap.add_argument("--corpus", default="/app/work/corpus.json")
    ap.add_argument("--workorder", default="/app/work/workorder.json")
    ap.add_argument("--out", default="/app/work/extract_report.json")
    ap.add_argument("--annotated", default="/app/work/papers_checked.json")
    args = ap.parse_args()

    wo = load_json(args.workorder, {}) or {}
    corpus = load_json(args.corpus, {}) or {}
    papers = load_json(args.papers, {}) or {}
    docs = [str(d.get("source_document_id")) for d in (wo.get("documents") or [])]
    fields = [str(f.get("field_id")) for f in (wo.get("fields") or [])]
    idx = build_index(corpus)

    cells = papers.get("cells") if isinstance(papers, dict) and isinstance(papers.get("cells"), list) else (
        papers if isinstance(papers, list) else [])
    errors = []
    warnings = []
    by_key = {}
    for c in cells:
        if not isinstance(c, dict):
            continue
        key = (str(c.get("field_id") or ""), str(c.get("source_document_id") or ""))
        if key[0] not in fields:
            errors.append("未知 field_id: %r" % key[0])
            continue
        if key[1] not in docs:
            errors.append("未知 source_document_id: %r" % key[1])
            continue
        if key in by_key:
            errors.append("重复格: %s × %s" % key)
            continue
        by_key[key] = c

    # 补缺格
    missing_filled = []
    for fid in fields:
        for doc in docs:
            if (fid, doc) not in by_key:
                by_key[(fid, doc)] = {
                    "field_id": fid, "source_document_id": doc, "value": None, "units": "",
                    "context": "抽取阶段未记录该格，按 not_reported 处理", "cell_status": "not_reported",
                    "evidence": {}, "incomparable_reason": None}
                missing_filled.append("%s×%s" % (fid, doc))

    quote_stats = {"paragraph": 0, "document": 0, "other_document": 0, "missing": 0, "not_applicable": 0}
    out_cells = []
    for fid in fields:
        for doc in docs:
            c = dict(by_key[(fid, doc)])
            st = c.get("cell_status")
            if st not in ("reported", "not_reported", "not_comparable"):
                errors.append("%s×%s cell_status 非法: %r" % (fid, doc, st))
                st = "not_reported"; c["cell_status"] = st
            ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
            c["evidence"] = ev
            ver = None
            if st == "reported":
                val = c.get("value")
                if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, (list, dict)) and not val):
                    errors.append("%s×%s reported 但 value 为空" % (fid, doc))
                has_digit = bool(re.search(r"\d", str(val if val is not None else "")))
                if has_digit and not str(c.get("units") or "").strip() and not str(c.get("context") or "").strip():
                    errors.append("%s×%s 数值格缺 units 与 context（口径未随值）" % (fid, doc))
            if st == "not_comparable":
                if not str(c.get("incomparable_reason") or "").strip():
                    errors.append("%s×%s not_comparable 缺 incomparable_reason（必须保留原值与不可比原因）" % (fid, doc))
            if st in ("reported", "not_comparable"):
                q = str(ev.get("quote") or "")
                edoc = str(ev.get("source_document_id") or doc)
                epar = str(ev.get("paragraph_id") or "")
                if not q.strip():
                    errors.append("%s×%s 缺 evidence.quote" % (fid, doc))
                    quote_stats["missing"] += 1
                    ver = {"verified": False, "quote_scope": "missing"}
                elif edoc != doc:
                    # 引文文档与格所属文档不一致
                    sc, sp, sd = locate(idx, edoc, epar, q)
                    if sc in ("paragraph", "document"):
                        errors.append("%s×%s evidence 文档 %s ≠ 格文档 %s" % (fid, doc, edoc, doc))
                    ver = {"verified": False, "quote_scope": "doc_mismatch", "suggested_document_id": edoc}
                    quote_stats["missing"] += 1
                else:
                    if not epar.strip():
                        errors.append("%s×%s 缺 evidence.paragraph_id" % (fid, doc))
                    sc, sp, sd = locate(idx, doc, epar, q)
                    quote_stats[sc if sc in quote_stats else "missing"] += 1
                    ver = {"verified": sc in ("paragraph", "document"), "quote_scope": sc}
                    if sc == "document":
                        if sp:
                            ver["suggested_paragraph_id"] = sp
                            warnings.append("%s×%s quote 在文档内但不在 %s（建议改 %s）" % (fid, doc, epar, sp))
                        else:
                            warnings.append("%s×%s quote 跨段拼接，未落在单段内" % (fid, doc))
                    elif sc == "other_document":
                        ver["suggested_document_id"] = sd
                        if sp:
                            ver["suggested_paragraph_id"] = sp
                        errors.append("%s×%s quote 不在 %s 中，实际出现在 %s" % (fid, doc, doc, sd))
                        ver["verified"] = False
                    elif sc == "missing":
                        errors.append("%s×%s quote 在所引文档中找不到（疑似改写/编造）: %s" % (fid, doc, q[:60]))
            else:
                quote_stats["not_applicable"] += 1
                ver = {"verified": None, "quote_scope": "not_applicable"}
            c["verification"] = ver
            out_cells.append(c)

    cov = {"cells": len(out_cells)}
    for st in ("reported", "not_reported", "not_comparable"):
        cov[st] = sum(1 for c in out_cells if c["cell_status"] == st)
    cov["missing_filled"] = len(missing_filled)
    report = {"ok": not errors, "n_cells": len(out_cells), "docs": len(docs), "fields": len(fields),
              "missing_filled": missing_filled, "errors": errors[:120], "n_errors": len(errors),
              "warnings": warnings[:120], "n_warnings": len(warnings),
              "quote_stats": quote_stats, "coverage": cov}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    out = dict(papers) if isinstance(papers, dict) else {}
    out["cells"] = out_cells
    out["documents"] = papers.get("documents") or [{"source_document_id": d} for d in docs]
    out["fields"] = papers.get("fields") or wo.get("fields") or []
    out["comparison_dimensions"] = papers.get("comparison_dimensions") or wo.get("comparison_dimensions")
    out["extract_verified"] = {"ok": not errors, "quote_stats": quote_stats, "n_errors": len(errors)}
    os.makedirs(os.path.dirname(os.path.abspath(args.annotated)) or ".", exist_ok=True)
    json.dump(out, open(args.annotated, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(json.dumps({"ok": not errors, "cells": len(out_cells), "coverage": cov,
                      "quote_stats": quote_stats, "n_errors": len(errors),
                      "n_warnings": len(warnings),
                      "errors_first": errors[:8], "annotated": args.annotated}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
