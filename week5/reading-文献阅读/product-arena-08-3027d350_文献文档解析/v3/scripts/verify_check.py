#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — PDF 解析交付机械复核器（v3：独立复算 + 可消融 analyze 引擎）。

14 项机械检查（C1–C14），每项都从「原始页文本线 / 结构报告 / 表格网格 / 契约」独立复算：
  C1  output_contract 字段齐全且已回填（非 null）
  C2  case_id 存在且与输入一致
  C3  页数三方一致：结构 pages == 页文本线页数 == evidence.pages 长度（1..N）
  C4  章节：非空、带合法页码、原文逐字可回证、与 result.sections 数量一致
  C5  题注：图/表题注带合法页码且原文逐字可回证
  C6  双栏页计数：按源页 x 坐标分布独立复算，与结构报告一致
  C7  公式线：带页码、原文可回证、确含数学符号
  C8  页眉页脚：按「跨页重复的页首/页尾行 + 纯页码行」独立复算应剔除数，要求 header_footer_removed 覆盖，
      且 result.paragraphs 中不得残留页眉页脚行
  C9  表格网格：行列数与 x/y 线一致、cells 维度正确、单元格文本都能在该页源文本线里找到；
      检出竖线网格的页(>=3 横 >=3 竖)不得 0 表；result.result.tables 必须并入网格；tables.md 同步
  C10 证据回证：抽样正文段/章节/题注/公式/参考文献逐字回证源文本（不通过记入 unbacked_numbers）
  C11 不可解码字符：fidelity 计数存在；>0 时 uncertainty 必须登记
  C12 无文字层/空解析：必须 status=partial|failed_with_cause + uncertainty 标注 no_text_layer，且不编造正文
  C13 verdict/status 枚举合法且一致（FAIL 时 status 不得为 success）
  C14 顶层结构类型正确（evidence/uncertainty/changes）

`analyze(res, structure, tables, ablate="none", ...)` 返回细粒度结果，供 gain_probe 正常/退化双跑；
`--ablate all` 只保留 C1/C2/C13（契约与枚举），领域项全部关闭。

用法： python3 verify_check.py --result /app/output/result.json --case /input/case.json \
        --pages-dir /app/work/pages --out-dir /app/output [--emit-into] [--ablate none|all]
退出码恒 0。
"""
import argparse
import json
import math
import os
import re
import sys

MATH_RE = re.compile(r"[=<>≤≥×÷±√∑∫∏αβγδεζηθλμνξπρσςτφχψω^_/()]")
PAGENUM_RE = re.compile(r"^\s*(?:page\s*)?\d{1,4}\s*$", re.I)
UNDEC_RE = re.compile(r"[\ufffd\u0000-\u0008\u000b\u000c\u000e-\u001f]")
ALLOWED_STATUS = ("success", "partial", "failed_with_cause")
ABLATE_OFF = ("C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12", "C14")


def norm_text(s):
    s = str(s or "").replace("\u00ad", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def contract_keys(case):
    case = case or {}
    oc = case.get("output_contract") or case.get("contract")
    keys = []
    if isinstance(oc, dict):
        keys = [str(k) for k in oc.keys() if not str(k).startswith("_")]
    elif isinstance(oc, list):
        keys = [str(k) for k in oc]
    if not keys:
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            v = case.get(k)
            if isinstance(v, list) and v:
                keys = [str(x) for x in v if not str(x).startswith("_")]
                break
            if isinstance(v, dict) and v:
                keys = [str(x) for x in v.keys() if not str(x).startswith("_")]
                break
    return keys


def page_pool(pages_doc):
    """{page_no: 源文本线列表} 与全局归一化文本池。"""
    by_page = {}
    all_parts = []
    pages = (pages_doc or {}).get("pages") or []
    for p in pages:
        if not isinstance(p, dict):
            continue
        no = p.get("no")
        lines = p.get("lines") or []
        by_page[no] = lines
        for l in lines:
            t = str(l.get("text") or "")
            all_parts.append(t)
    return by_page, norm_text("\n".join(all_parts))


def _has_text(pool, text):
    nt = norm_text(text)
    if not nt:
        return True
    return nt in pool


def analyze(res, structure, tables=None, ablate="none", case=None, pages_doc=None,
            tables_md_text=None, ledger_state=None):
    res = res or {}
    structure = structure or {}
    tables = tables or {}
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    by_page, pool = page_pool(pages_doc)
    has_src = bool(by_page)
    st = structure
    pages_n = st.get("pages") or 0
    if not isinstance(pages_n, int):
        try:
            pages_n = int(pages_n)
        except Exception:
            pages_n = 0
    disabled = list(ABLATE_OFF) if ablate == "all" else []
    total_chars = sum(len(str(l.get("text") or "").strip()) for lines in by_page.values() for l in lines) if has_src else None
    empty_src = bool(has_src and (total_chars == 0 or pages_n == 0))

    rows = []          # (id, name, applied, passed, detail)
    unbacked = []

    def add(cid, name, applied, passed, detail=""):
        rows.append({"id": cid, "name": name, "applied": bool(applied),
                     "passed": bool(passed) if applied else True,
                     "detail": str(detail)})

    # ---- C1 契约字段（始终开启） ----
    ck = contract_keys(case)
    if ck:
        missing = [k for k in ck if k not in inner]
        nulls = [k for k in ck if k in inner and inner.get(k) is None]
        ok = not missing and not nulls
        add("C1", "contract_fields", True, ok,
            "missing=%s nulls=%s" % (missing, nulls) if not ok else "fields=%d" % len(ck))
    else:
        add("C1", "contract_fields", False, True, "未提供 output_contract（无法核对字段名）")

    # ---- C2 case_id（始终开启） ----
    cid_val = res.get("case_id")
    case_id_exp = (case or {}).get("case_id") or (case or {}).get("id")
    ok = bool(str(cid_val or "").strip())
    detail = "case_id=%s" % cid_val
    if ok and case_id_exp and str(case_id_exp) != str(cid_val):
        ok = False
        detail = "case_id=%s 与输入 %s 不一致" % (cid_val, case_id_exp)
    if not ok and not str(cid_val or "").strip():
        detail = "result.json 缺 case_id"
    add("C2", "case_id", True, ok, detail)

    # ---- C3 页数三方一致 ----
    ev_pages = (res.get("evidence") or {}).get("pages") if isinstance(res.get("evidence"), dict) else None
    if has_src:
        src_nos = sorted(k for k in by_page.keys() if isinstance(k, int))
        exp_pages = len(src_nos)
        ok = (pages_n == exp_pages)
        det = "structure.pages=%s pages_json=%d" % (pages_n, exp_pages)
        if isinstance(ev_pages, list):
            if ev_pages != src_nos:
                ok = False
                det += " evidence.pages=%s" % (ev_pages[:8],)
        if pages_n <= 0:
            ok = False
        add("C3", "pages_extracted", True, ok, det)
    else:
        add("C3", "pages_extracted", False, pages_n > 0, "无页文本线输入，仅按结构 pages=%s" % pages_n)

    # ---- C4 章节 ----
    headings = [h for h in (st.get("headings") or []) if isinstance(h, dict)]
    bad = []
    if not headings:
        bad.append("无章节标题")
    for h in headings:
        pg = h.get("page")
        if not isinstance(pg, int) or pg < 1 or pg > max(1, pages_n):
            bad.append("标题页锚非法:%r" % (h.get("text"),))
        if has_src:
            if norm_text(h.get("text")) not in norm_text("\n".join(
                    str(l.get("text") or "") for l in by_page.get(pg, []))):
                bad.append("标题原文不可回证:%s" % (h.get("text"),))
    secs = inner.get("sections")
    if isinstance(secs, list) and len(secs) != len(headings):
        bad.append("result.sections=%d 与结构 headings=%d 不一致" % (len(secs), len(headings)))
    add("C4", "headings_anchored", not empty_src,
        (not bad) if not empty_src else True,
        "; ".join(bad[:6]) or ("headings=%d" % len(headings)) if not empty_src else "无文字层/空源，跳过章节检查")

    # ---- C5 题注 ----
    caps = []
    for key, kind in (("figure_captions", "figure"), ("table_captions", "table")):
        for c in (st.get(key) or []):
            if isinstance(c, dict):
                caps.append((kind, c))
    bad = []
    for kind, c in caps:
        pg = c.get("page")
        if not isinstance(pg, int) or pg < 1 or pg > max(1, pages_n):
            bad.append("%s题注页锚非法:%r" % (kind, c.get("text")))
            continue
        if has_src:
            if norm_text(c.get("text")) not in norm_text("\n".join(
                    str(l.get("text") or "") for l in by_page.get(pg, []))):
                bad.append("%s题注原文不可回证:%s" % (kind, c.get("text")))
    # result.result.figures / tables 条目必须带合法 page 与非空 id/caption（防止占位垃圾条目）
    for key in ("figures", "tables"):
        arr = inner.get(key)
        if isinstance(arr, list):
            for e in arr:
                if not isinstance(e, dict):
                    bad.append("result.%s 含非对象条目" % key)
                    break
                pg = e.get("page")
                if not isinstance(pg, int) or pg < 1 or pg > max(1, pages_n):
                    bad.append("result.%s 条目 page 非法:%r" % (key, pg))
                    break
                grid_id = None
                if isinstance(e.get("grid"), dict):
                    grid_id = e["grid"].get("table_id")
                ident = e.get("id") or e.get("caption") or e.get("title") or e.get("text") or grid_id
                if not str(ident or "").strip():
                    bad.append("result.%s 条目缺 id/caption: page=%s" % (key, pg))
                    break
    add("C5", "captions_verbatim", True, not bad,
        "; ".join(bad[:6]) or ("captions=%d" % len(caps)))

    # ---- C6 双栏页计数独立复算 ----
    tcp = st.get("two_column_pages", 0)
    ok = isinstance(tcp, int) and 0 <= tcp <= max(0, pages_n)
    det = "two_column_pages=%s" % tcp
    if has_src and ok:
        exp_tc = 0
        for no, lines in by_page.items():
            if len(lines) < 6:
                continue
            xs = sorted(l["x"] for l in lines if isinstance(l.get("x"), (int, float)) and l["x"] > 0)
            if not xs:
                continue
            lo, hi = xs[0], xs[-1]
            if hi - lo < 100:
                continue
            mid = (lo + hi) / 2.0
            left = [x for x in xs if x < mid]
            right = [x for x in xs if x >= mid]
            if len(left) >= 3 and len(right) >= 3:
                exp_tc += 1
        if exp_tc != tcp:
            ok = False
            det = "two_column_pages=%s 独立复算=%d" % (tcp, exp_tc)
        else:
            det = "two_column_pages=%s 复算一致" % tcp
    add("C6", "two_column_flag", True, ok, det)

    # ---- C7 公式线 ----
    fl = [f for f in (st.get("formula_lines") or []) if isinstance(f, dict)]
    bad = []
    for f in fl:
        pg = f.get("page")
        t = str(f.get("text") or "")
        if not isinstance(pg, int) or pg < 1 or pg > max(1, pages_n):
            bad.append("公式页锚非法:%s" % t[:30])
            continue
        if not MATH_RE.search(t):
            bad.append("公式无数学符号:%s" % t[:30])
        if has_src and norm_text(t) not in norm_text("\n".join(
                str(l.get("text") or "") for l in by_page.get(pg, []))):
            bad.append("公式不可回证:%s" % t[:30])
    forms = inner.get("formulas")
    if isinstance(forms, list) and len(forms) != len(fl):
        bad.append("result.formulas=%d 与结构 formula_lines=%d 不一致" % (len(forms), len(fl)))
    add("C7", "formula_lines", True, not bad, "; ".join(bad[:5]) or "formulas=%d" % len(fl))

    # ---- C8 页眉页脚剔除 ----
    hf_removed = st.get("header_footer_removed", 0)
    ok = isinstance(hf_removed, int) and hf_removed >= 0
    det = "header_footer_removed=%s" % hf_removed
    if has_src and ok:
        # 独立复算：纯页码行 + 跨页重复且位于页首/页尾的行（y>730 或 y<70）
        text_pages = {}
        exp_hf = 0
        for no, lines in by_page.items():
            for l in lines:
                t = str(l.get("text") or "").strip()
                y = l.get("y") or 0
                if PAGENUM_RE.match(t):
                    exp_hf += 1
                    continue
                if (y > 730 or y < 70) and t:
                    text_pages.setdefault(t, set()).add(no)
        for t, nos in text_pages.items():
            if len(nos) >= 2:
                exp_hf += len(nos)
        if hf_removed < exp_hf:
            ok = False
            det = "header_footer_removed=%s < 独立复算应剔除=%d" % (hf_removed, exp_hf)
        else:
            det = "header_footer_removed=%s >= 复算=%d" % (hf_removed, exp_hf)
        # 正文段不得残留页眉页脚
        paras = inner.get("paragraphs") if isinstance(inner.get("paragraphs"), list) else []
        leftover = 0
        for p in paras:
            t = str((p or {}).get("text") or "").strip() if isinstance(p, dict) else str(p or "").strip()
            if PAGENUM_RE.match(t):
                leftover += 1
        if leftover:
            ok = False
            det += " 正文残留纯页码行=%d" % leftover
    add("C8", "header_footer_removed", True, ok, det)

    # ---- C9 表格网格 ----
    tlist = [t for t in (tables.get("tables") or []) if isinstance(t, dict)]
    if tables:
        bad = []
        if tables.get("n_tables") != len(tlist):
            bad.append("n_tables=%s 与 tables 长度 %d 不一致" % (tables.get("n_tables"), len(tlist)))
        for t in tlist:
            pg = t.get("page")
            xs = t.get("x_lines") or []
            ys = t.get("y_lines") or []
            rows_n, cols_n = len(ys) - 1, len(xs) - 1
            if t.get("rows") != rows_n or t.get("cols") != cols_n:
                bad.append("%s 行列=%sx%s 与线数 %dx%d 不一致" % (t.get("table_id"), t.get("rows"), t.get("cols"), rows_n, cols_n))
            cells = t.get("cells") or []
            if len(cells) != rows_n or any(len(r) != cols_n for r in cells):
                bad.append("%s cells 维度与网格不一致" % t.get("table_id"))
            if not isinstance(pg, int) or pg < 1 or pg > max(1, pages_n):
                bad.append("%s 页码非法:%r" % (t.get("table_id"), pg))
            else:
                if has_src:
                    ptxt = norm_text("\n".join(str(l.get("text") or "") for l in by_page.get(pg, [])))
                    for r in cells:
                        for cval in (r or []):
                            if str(cval or "").strip() and norm_text(cval) not in ptxt:
                                # 单元格由多行拼接，逐片段检查
                                parts = [norm_text(x) for x in str(cval).split(" ") if norm_text(x)]
                                miss = [p for p in parts if p not in ptxt]
                                if miss and norm_text(cval) not in ptxt:
                                    bad.append("%s 单元格不可回证:p%d %r" % (t.get("table_id"), pg, str(cval)[:24]))
                                    break
                        else:
                            continue
                        break
                # 题注登记
                if t.get("caption"):
                    cap_texts = [str(c.get("text") or "") for c in (st.get("table_captions") or []) if isinstance(c, dict)]
                    if cap_texts and norm_text(t["caption"]) not in [norm_text(x) for x in cap_texts]:
                        bad.append("%s 题注未进 structure.table_captions" % t.get("table_id"))
        # 网格线存在的页不得 0 表
        for ps in (tables.get("pages") or []):
            if not isinstance(ps, dict):
                continue
            if (ps.get("h_lines") or 0) >= 3 and (ps.get("v_lines") or 0) >= 3 and (ps.get("n_tables") or 0) == 0:
                bad.append("page %s 有 %d 横 %d 竖矢量线但解析 0 表" % (ps.get("page"), ps.get("h_lines"), ps.get("v_lines")))
        # result 必须并入网格
        rtabs = inner.get("tables") if isinstance(inner.get("tables"), list) else []
        n_grid = sum(1 for e in rtabs if isinstance(e, dict) and isinstance(e.get("grid"), dict)
                     and any(any(str(c or "").strip() for c in row) for row in (e["grid"].get("cells") or [])))
        if len(tlist) > 0 and n_grid < len(tlist):
            bad.append("result.result.tables 仅 %d/%d 张并入网格（table_parse 需传 --result 或 --emit-into）" % (n_grid, len(tlist)))
        # tables.md 同步
        if tables_md_text is not None and tlist:
            md = norm_text(tables_md_text)
            for t in tlist:
                nonempty = [str(c) for r in (t.get("cells") or []) for c in (r or []) if str(c or "").strip()]
                if nonempty and not any(norm_text(c) in md for c in nonempty):
                    bad.append("%s 的单元格未出现在 tables.md" % t.get("table_id"))
        add("C9", "table_grid_consistent", True, not bad, "; ".join(bad[:6]) or "tables=%d" % len(tlist))
    else:
        add("C9", "table_grid_consistent", False, True, "tables.json 未生成（无表格线或未运行 table_parse）")

    # ---- C10 证据回证（抽样） ----
    if has_src:
        claims = []
        paras = inner.get("paragraphs") if isinstance(inner.get("paragraphs"), list) else []
        if len(paras) > 40:
            step = int(math.ceil(len(paras) / 40.0))
            paras = paras[::step]
        for p in paras:
            if isinstance(p, dict):
                claims.append(("paragraph", p.get("text")))
        for h in headings:
            claims.append(("heading", h.get("text")))
        for kind, c in caps:
            claims.append((kind + "_caption", c.get("text")))
        for f in fl:
            claims.append(("formula", f.get("text")))
        for r in (inner.get("references") if isinstance(inner.get("references"), list) else [])[:30]:
            if isinstance(r, dict):
                claims.append(("reference", r.get("text")))
            elif isinstance(r, str):
                claims.append(("reference", r))
        for s in (inner.get("sections") if isinstance(inner.get("sections"), list) else []):
            if isinstance(s, dict):
                claims.append(("section", s.get("title")))
        n_bad = 0
        for kind, txt in claims:
            if not str(txt or "").strip():
                continue
            if not _has_text(pool, txt):
                n_bad += 1
                if len(unbacked) < 20:
                    unbacked.append({"kind": kind, "text": str(txt)[:80]})
        add("C10", "evidence_backed", True, n_bad == 0,
            "claims=%d unbacked=%d" % (len(claims), n_bad) if n_bad else "claims=%d 全部回证" % len(claims))
    else:
        add("C10", "evidence_backed", False, True, "无源页文本线，跳过回证")

    # ---- C11 不可解码字符诚实登记 ----
    fid = st.get("fidelity") if isinstance(st.get("fidelity"), dict) else {}
    und = fid.get("undecodable", 0)
    ok = isinstance(und, int) and und >= 0
    det = "undecodable=%s chars=%s" % (und, fid.get("chars"))
    if has_src:
        src_bad = len(UNDEC_RE.findall("\n".join(str(l.get("text") or "") for lines in by_page.values() for l in lines)))
        if src_bad > 0 and und <= 0:
            ok = False
            det = "源文本含 %d 个不可解码字符但 fidelity.undecodable=%s" % (src_bad, und)
        if und > 0:
            uncs = res.get("uncertainty") if isinstance(res.get("uncertainty"), list) else []
            hit = any(re.search(r"不可解码|undecod|乱码|missing glyph|字库", json.dumps(u, ensure_ascii=False), re.I) for u in uncs)
            if not hit:
                ok = False
                det += " 但 uncertainty 未登记"
    if pages_n > 0 and not empty_src and not (isinstance(fid.get("chars"), int) and fid.get("chars") > 0):
        ok = False
        det += " fidelity.chars 缺失或为 0"
    add("C11", "undecodable_honest", True, ok, det)

    # ---- C12 无文字层诚实标注 ----
    total_chars = sum(len(str(l.get("text") or "").strip()) for lines in by_page.values() for l in lines) if has_src else None
    empty = (pages_n == 0) or (total_chars is not None and total_chars == 0)
    uncs = res.get("uncertainty") if isinstance(res.get("uncertainty"), list) else []
    status = res.get("status")
    ok, det = True, "pages=%s chars=%s" % (pages_n, total_chars)
    if empty:
        hit = any(re.search(r"no_text_layer|无文字层|扫描", json.dumps(u, ensure_ascii=False), re.I) for u in uncs)
        if status == "success" or not uncs or not hit:
            ok = False
            det = "空/无文字层但 status=%s uncertainty_no_text_layer=%s" % (status, hit)
        paras = inner.get("paragraphs") if isinstance(inner.get("paragraphs"), list) else []
        if paras:
            ok = False
            det += " 且仍输出 paragraphs=%d（疑似编造）" % len(paras)
    add("C12", "no_text_layer_honest", True, ok, det)

    # ---- C13 枚举与一致性（始终开启） ----
    vc = None
    if isinstance(inner.get("verify_check"), dict):
        vc = inner["verify_check"].get("verdict")
    ok = status in ALLOWED_STATUS if status is not None else False
    det = "status=%s" % status
    if vc is not None:
        det += " 内嵌verify=%s" % vc
    add("C13", "verdict_status_enum", True, ok, det)

    # ---- C14 顶层结构类型 ----
    bad = []
    if not isinstance(res.get("result"), dict):
        bad.append("result 非对象")
    if "evidence" not in res or not isinstance(res.get("evidence"), dict):
        bad.append("evidence 缺失/类型错")
    if not isinstance(res.get("uncertainty"), list):
        bad.append("uncertainty 非数组")
    if not isinstance(res.get("changes"), list):
        bad.append("changes 非数组")
    add("C14", "top_level_shape", True, not bad, "; ".join(bad) or "ok")

    # ---------- 汇总 ----------
    self_check = []
    problems = []
    applied_n = 0
    for r in rows:
        applied = r["applied"] and (r["id"] not in disabled)
        self_check.append({"id": r["id"], "item": r["name"], "applied": applied,
                           "match": r["passed"] if applied else True,
                           "template_value": r["detail"]})
        if applied:
            applied_n += 1
            if not r["passed"]:
                problems.append("[%s] %s: %s" % (r["id"], r["name"], r["detail"]))

    verdict = "FAIL" if problems else "PASS"
    # C13 一致性：FAIL 时 status 不得为 success
    if verdict == "FAIL" and status == "success":
        problems.append("[C13] verdict_status_enum: 校验 FAIL 但 status=success（应降为 partial）")
        for s in self_check:
            if s["id"] == "C13":
                s["match"] = False
                s["template_value"] += " (FAIL 与 success 冲突)"
    # C13 内嵌 verdict 自洽
    if vc is not None and vc != verdict:
        problems.append("[C13] verdict_status_enum: 内嵌 verify_check.verdict=%s 与复算 %s 不一致（可能来自旧版或未重跑）" % (vc, verdict))
        for s in self_check:
            if s["id"] == "C13":
                s["match"] = False
                s["template_value"] += " (内嵌 %s != 复算 %s)" % (vc, verdict)
    verdict = "FAIL" if problems else "PASS"

    failed_ids = set(s["id"] for s in self_check if s["applied"] and not s["match"])
    gates = {
        "contract": not (failed_ids & {"C1", "C2", "C14"}),
        "extraction": not (failed_ids & {"C3", "C8"}),
        "structure": not (failed_ids & {"C4", "C5", "C6", "C7"}),
        "table_grid": not (failed_ids & {"C9"}),
        "evidence": not (failed_ids & {"C10", "C11", "C12"}),
        "verdict": not (failed_ids & {"C13"}),
    }
    effective = verdict if not (ablate == "all") else "DEGRADED_OFF"
    if ablate == "all":
        overall = "PASS" if not any(not s["match"] for s in self_check if s["applied"]) else "FAIL"
        # 退化模式只看保留项（C1/C2/C13）
        overall = "PASS" if not problems else "FAIL"
    else:
        overall = verdict
    return {
        "verdict": overall,
        "problems": problems,
        "self_check": self_check,
        "disabled_checks": disabled,
        "ablate": ablate,
        "gates": gates,
        "unbacked_numbers": unbacked,
        "n_checks": len(self_check),
        "n_applied": applied_n,
        "status": status,
    }


def _find_pages_json(pages_dir):
    if not pages_dir or not os.path.isdir(pages_dir):
        return None
    try:
        cands = [f for f in sorted(os.listdir(pages_dir))
                 if f.endswith(".json") and f not in ("verify_check.json", "pdf_pages.json")]
    except Exception:
        return None
    for fn in cands:
        try:
            doc = json.load(open(os.path.join(pages_dir, fn), encoding="utf-8"))
            if isinstance(doc, dict) and isinstance(doc.get("pages"), list):
                return doc
        except Exception:
            continue
    return None


def _load_json(path):
    if path and os.path.isfile(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except Exception:
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--pages-dir", default="/app/work/pages")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--structure", default=None)
    ap.add_argument("--tables", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--ablate", default="none")
    args = ap.parse_args()

    res = _load_json(args.result) or {}
    case = _load_json(args.case) or {}
    st_path = args.structure or os.path.join(args.out_dir, "pdf_structure.json")
    tb_path = args.tables or os.path.join(args.out_dir, "tables.json")
    structure = _load_json(st_path) or {}
    tables = _load_json(tb_path) or {}
    pages_doc = _find_pages_json(args.pages_dir)
    md_text = None
    md_path = os.path.join(args.out_dir, "tables.md")
    if os.path.isfile(md_path):
        try:
            md_text = open(md_path, encoding="utf-8").read()
        except Exception:
            md_text = None

    out = analyze(res, structure, tables, ablate=args.ablate, case=case,
                  pages_doc=pages_doc, tables_md_text=md_text)

    report = dict(out)
    report["validator_verdict"] = out["verdict"]
    report["checks"] = [{"id": s["id"], "name": s["item"], "applied": s["applied"],
                         "match": s["match"], "detail": s["template_value"]} for s in out["self_check"]]

    out_path = args.out or os.path.join(args.out_dir, "verify_check.json")
    try:
        json.dump(report, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass

    if args.emit_into and isinstance(res, dict) and res:
        try:
            r = _load_json(args.result) or res
            r["validator_verdict"] = out["verdict"]
            r["self_check"] = [{"item": s["item"], "id": s["id"], "applied": s["applied"],
                                "match": s["match"], "template_value": s["template_value"]}
                               for s in out["self_check"]]
            r["gates"] = out["gates"]
            r["unbacked_numbers"] = out["unbacked_numbers"]
            cl = r.get("changelog")
            cv = "verify_check v3 ablate=%s verdict=%s applied=%d/%d" % (
                args.ablate, out["verdict"], out["n_applied"], out["n_checks"])
            if not isinstance(cl, list):
                cl = []
            if not any(str(x.get("note") if isinstance(x, dict) else x) == cv for x in cl):
                cl.append({"step": "verify_check", "note": cv})
            r["changelog"] = cl
            json.dump(r, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            print("[verify_check] emit-into failed: %s" % e)

    print(json.dumps({"validator_verdict": out["verdict"],
                      "problems": len(out["problems"]),
                      "applied": out["n_applied"], "total": out["n_checks"],
                      "gates": out["gates"], "unbacked": len(out["unbacked_numbers"]),
                      "problems_detail": out["problems"][:8]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
