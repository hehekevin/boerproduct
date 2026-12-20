#!/usr/bin/env python3
"""check.py — 交付前机检 + 定稿（一条命令；退出码恒 0）。

两种用法：
  python3 check.py --result /app/output/result.json --case /input/case.json \\
      --work-dir /app/work --input-root /input [--finalize] [--out report.json]

做的事情：
1. 机检（problems 必须清零，verdict=pass）：
   - 契约：case_id 一致；output_contract 全部顶层字段（默认 case_id/status/result/claims/uncertainties）。
   - status 枚举合法；非 answered 必须有 status_reason。
   - 对象：工单里的图/表对象全覆盖、不重复；status / image_class 枚举合法；
     photo/schematic：status∈{not_applicable,unreadable}、readings 必须为空、not_applicable 须有
       qualitative 与 visible_features（≥1 条）；不得标 parsed 或写读数（=编造数据）；
     plot：status=parsed 须有 axes（name/scale/units 或 unit_not_labeled:true）、elements.series、
       legend 与 series 一一对应、readings 每系列至少 1 点且 label 以「系列@」开头、
       每点 units/approx(bool)/reading_error/how/source_locator 齐、y 存在；
     表格：columns/rows 必须与 work/tables.ref.json（prepare 从材料逐字抽出的快照）完全一致
       （不换算、不重排；只允许补 structure_notes）；n_data_rows 与 rows 行数一致。
   - claims：每条须有 claim_id/text/kind(reported|inferred|not_determinable)/paragraph_id(或
     source_id)/condition/location；reported/inferred 必须有 quote；quote 归一化后 ≤40 字且
     能在材料原文或表格中逐字找到（回证）；有已处理对象时 claims 至少 1 条。
   - uncertainties：四类数组 + summary 齐。
2. --finalize（定稿，只做机械整理，不编造内容）：
   - 补齐 claims 的 source_id↔paragraph_id、quote↔evidence 别名；
   - 按对象状态定 status：仍有 unprocessed → partial（写 status_reason）；
     清单对象全部有结论而 status=partial → answered（原 status_reason 挪进 uncertainties.unreported）；
     answered 但仍有 unprocessed → 改 partial；insufficient_evidence 缺 reason → 补一句；
   - 重算 result.object_inventory；把 verification 写回 result.json。

退出码：任何路径都是 0（参数用法错误、文件缺失、内容级 FAIL 均返回 0）；成败只看 verdict/problems。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True

TOOL = "chart2data/check"
VERSION = "4.0"

CONTRACT_DEFAULT = ["case_id", "status", "result", "claims", "uncertainties"]
STATUS_ENUM = {"answered", "partial", "insufficient_evidence", "input_error"}
OBJ_STATUS = {"image": {"parsed", "not_applicable", "unreadable", "unprocessed"},
              "table": {"parsed", "unreadable", "unprocessed"}}
IMG_CLASS = {"photo", "schematic", "plot", "unknown"}
CLAIM_KIND = {"reported", "inferred", "not_determinable"}
AXIS_SCALE = {"linear", "log", "other"}
UNC_KEYS = ("unreported", "unverifiable", "conflicts", "human_review")
CORPUS_SKIP = {"case.json", "result.json", "workorder.json", "tables.ref.json",
               "metrics.json", "check_report.json"}


class _LenientParser(argparse.ArgumentParser):
    """参数用法错误也返回 0：绝不因调用姿势问题中断交付（错误信息照实打印）。"""

    def error(self, message):
        sys.stderr.write("[%s] 参数用法错误：%s\n用法：%s\n退出码 0（交付不中断）\n"
                         % (self.prog, message, self.format_usage().strip()))
        raise SystemExit(0)


def norm(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), None
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)


def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        for key in ("fields", "required_fields"):
            v = oc.get(key)
            if isinstance(v, list) and v:
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list) and oc:
        return [str(x) for x in oc]
    return []


def series_of(label):
    s = str(label or "").strip()
    for sep in ("@", "＠"):
        if sep in s:
            return s.split(sep)[0].strip()
    return s


def claim_quote(c):
    for k in ("quote", "evidence"):
        v = c.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list) and v:
            e0 = v[0]
            if isinstance(e0, dict) and str(e0.get("quote") or "").strip():
                return str(e0.get("quote")).strip()
            if isinstance(e0, str) and e0.strip():
                return e0.strip()
        if isinstance(v, dict) and str(v.get("quote") or "").strip():
            return str(v.get("quote")).strip()
    return ""


def claim_pid(c):
    for k in ("paragraph_id", "source_id"):
        v = c.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def same_table(cols, rows, ref_cols, ref_rows):
    if [str(x) for x in (cols or [])] != [str(x) for x in (ref_cols or [])]:
        return False
    if rows is None or ref_rows is None:
        return False
    if len(rows) != len(ref_rows):
        return False
    for r, rr in zip(rows, ref_rows):
        if not isinstance(r, (list, tuple)):
            return False
        if [str(x) for x in r] != [str(x) for x in rr]:
            return False
    return True


def diff_hint(tb, ref_t):
    try:
        if [str(x) for x in (tb.get("columns") or [])] != [str(x) for x in (ref_t.get("columns") or [])]:
            return "（columns 不一致：应为 %s）" % json.dumps(ref_t.get("columns"), ensure_ascii=False)[:120]
        rows, ref_rows = tb.get("rows") or [], ref_t.get("rows") or []
        if len(rows) != len(ref_rows):
            return "（行数 %d ≠ 原表 %d）" % (len(rows), len(ref_rows))
        for i, (r, rr) in enumerate(zip(rows, ref_rows)):
            if [str(x) for x in r] != [str(x) for x in rr]:
                return "（第 %d 行起不一致：原表 %s）" % (i + 1, json.dumps(rr, ensure_ascii=False)[:120])
    except Exception:
        pass
    return ""


def build_corpus(input_root, result, exclude_paths):
    """材料原文 + result 内表格单元：claims.quote 必须能在其中逐字找到。"""
    parts = []
    if input_root and os.path.isdir(input_root):
        for root, dirs, names in os.walk(input_root):
            dirs[:] = sorted(d for d in dirs
                             if d not in ("__pycache__", ".git", "node_modules", ".svn"))
            for fn in sorted(names):
                if not fn.lower().endswith((".json", ".md", ".txt", ".csv", ".tsv")):
                    continue
                if fn.lower() in CORPUS_SKIP:
                    continue
                fp = os.path.join(root, fn)
                try:
                    if os.path.normcase(os.path.abspath(fp)) in exclude_paths:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        parts.append(f.read())
                except Exception:
                    pass
    if isinstance(result, dict):
        inner = result.get("result")
        for o in (inner.get("objects") or []) if isinstance(inner, dict) else []:
            if not isinstance(o, dict):
                continue
            tb = o.get("table")
            if isinstance(tb, dict):
                parts.extend(str(c) for c in (tb.get("columns") or []))
                for row in tb.get("rows") or []:
                    if isinstance(row, (list, tuple)):
                        parts.extend(str(c) for c in row)
            for key in ("qualitative", "figure_caption"):
                if isinstance(o.get(key), str):
                    parts.append(o.get(key))
    return norm(" ".join(parts))


def validate(result, case, wo, ref, corpus, excluded_paths):
    P, W = [], []
    gates = {}
    stats = {}
    if not isinstance(result, dict):
        P.append("result.json 顶层不是对象（应为 {case_id,status,result,claims,uncertainties}）")
        return P, W, gates, stats

    # ---- A 顶层契约
    cid = result.get("case_id")
    if not str(cid or "").strip() and result.get("status") != "input_error":
        P.append("缺少 case_id")
    want_cid = (case or {}).get("case_id") or (case or {}).get("id")
    if want_cid and cid and str(cid) != str(want_cid):
        P.append("case_id 与 case.json 不一致：%r ≠ %r" % (cid, want_cid))
    fields = contract_fields(case) or CONTRACT_DEFAULT
    for f in fields:
        if f not in result:
            P.append("缺少 output_contract 顶层字段: %s" % f)
    gates["contract_fields"] = "enforced" if case else "skipped_not_provided"

    # ---- B status
    st = result.get("status")
    stats["status"] = st
    if st not in STATUS_ENUM:
        P.append("status 取值非法: %r（应属 %s）" % (st, sorted(STATUS_ENUM)))
    elif st != "answered" and not str(result.get("status_reason") or "").strip():
        P.append("status=%s 但缺 status_reason（写原因与人工接管位置）" % st)
    gates["status_enum"] = "enforced"
    if st == "input_error":
        return P, W, gates, stats

    # ---- C 对象
    inner = result.get("result")
    if not isinstance(inner, dict):
        P.append("result 不是对象（应为 {\"objects\":[...],\"object_inventory\":{...}}）")
        return P, W, gates, stats
    objs = inner.get("objects")
    if not isinstance(objs, list):
        P.append("result.objects 缺失或不是数组")
        return P, W, gates, stats

    by_id = {}
    ref_compared = 0
    for i, o in enumerate(objs):
        if not isinstance(o, dict):
            P.append("objects[%d] 不是对象" % i)
            continue
        oid = str(o.get("object_id") or "")
        if not oid:
            P.append("objects[%d] 缺 object_id" % i)
            continue
        if oid in by_id:
            P.append("对象重复: %s" % oid)
        by_id[oid] = o
        kind = o.get("kind")
        if kind not in ("image", "table"):
            P.append("[%s] kind 非法: %r（image|table）" % (oid, kind))
            continue
        s = o.get("status")
        if s not in OBJ_STATUS[kind]:
            P.append("[%s] status 非法: %r（应属 %s）" % (oid, s, sorted(OBJ_STATUS[kind])))
            continue
        if s == "unprocessed":
            continue

        if kind == "image":
            cls = o.get("image_class")
            if cls not in IMG_CLASS:
                P.append("[%s] image_class 非法: %r（photo|schematic|plot|unknown）" % (oid, cls))
                continue
            if cls == "unknown":
                P.append("[%s] image_class 仍为 unknown：看完图后判为 photo|schematic|plot" % oid)
                continue
            readings = o.get("readings")
            if not isinstance(readings, list):
                P.append("[%s] readings 应为数组（无读数写 []）" % oid)
                readings = []
            if cls in ("photo", "schematic"):
                if s == "parsed":
                    P.append("[%s] %s 的定量对象不适用：status 应为 not_applicable（或 unreadable），不得为 parsed"
                             % (oid, cls))
                if readings:
                    P.append("[%s] %s 写了 %d 条 readings（=编造数据），必须为空数组" % (oid, cls, len(readings)))
                if s == "not_applicable":
                    if not str(o.get("qualitative") or "").strip():
                        P.append("[%s] %s 缺 qualitative（画面主体与可见构件描述）" % (oid, cls))
                    vf = [x for x in (o.get("visible_features") or []) if str(x).strip()] \
                        if isinstance(o.get("visible_features"), list) else []
                    lb = [x for x in (o.get("labels") or []) if str(x).strip()] \
                        if isinstance(o.get("labels"), list) else []
                    if not (vf or lb):
                        P.append("[%s] %s 缺 visible_features（可见特征/标注 ≥1 条）" % (oid, cls))
                if not isinstance(o.get("gaps"), list):
                    W.append("[%s] 建议保留 gaps 数组（无缺口写 []）" % oid)
            elif cls == "plot" and s == "parsed":
                axes = o.get("axes")
                if not isinstance(axes, list) or not axes:
                    P.append("[%s] plot 已解析但缺 axes 清单" % oid)
                else:
                    for j, ax in enumerate(axes):
                        if not isinstance(ax, dict):
                            P.append("[%s] axes[%d] 不是对象" % (oid, j))
                            continue
                        if not str(ax.get("name") or "").strip():
                            P.append("[%s] axes[%d] 缺 name（x/y/…）" % (oid, j))
                        if ax.get("scale") not in AXIS_SCALE:
                            P.append("[%s] axes[%d] scale 应为 linear|log（实际 %r）" % (oid, j, ax.get("scale")))
                        has_unit = bool(str(ax.get("units") or "").strip())
                        if not has_unit and ax.get("unit_not_labeled") is not True:
                            P.append("[%s] axes[%d] 缺 units（未标单位写 unit_not_labeled:true，不得当无量纲）"
                                     % (oid, j))
                els = o.get("elements") if isinstance(o.get("elements"), dict) else {}
                series = [str(x).strip() for x in (els.get("series") or []) if str(x).strip()]
                if not series:
                    P.append("[%s] plot 已解析但 elements.series 为空（图例/系列名逐字列出）" % oid)
                legend = []
                for x in (els.get("legend") or []):
                    v = x.get("label") if isinstance(x, dict) else x
                    if str(v or "").strip():
                        legend.append(str(v).strip())
                if legend and series and set(legend) != set(series):
                    P.append("[%s] elements.legend 与 series 不一致：缺 %s / 多 %s"
                             % (oid, sorted(set(series) - set(legend)), sorted(set(legend) - set(series))))
                if not readings:
                    P.append("[%s] plot 已解析但 readings 为空（每系列至少首/中/尾 3 点）" % oid)
                seen_series = set()
                for j, r in enumerate(readings):
                    if not isinstance(r, dict):
                        P.append("[%s] readings[%d] 不是对象" % (oid, j))
                        continue
                    lab = str(r.get("label") or "").strip()
                    if not lab:
                        P.append("[%s] readings[%d] 缺 label（格式 \"系列@x值\"）" % (oid, j))
                    else:
                        seen_series.add(series_of(lab))
                    for k in ("how", "source_locator"):
                        if not str(r.get(k) or "").strip():
                            P.append("[%s] readings[%d] 缺 %s（读取依据/图中定位）" % (oid, j, k))
                    if "units" not in r or not str(r.get("units") or "").strip():
                        P.append("[%s] readings[%d] 缺 units（未标写 \"未标注\"）" % (oid, j))
                    if not isinstance(r.get("approx"), bool):
                        P.append("[%s] readings[%d] 缺 approx（true/false 布尔）" % (oid, j))
                    if not str(r.get("reading_error") or "").strip():
                        P.append("[%s] readings[%d] 缺 reading_error（如 \"±半格\"）" % (oid, j))
                    if r.get("y") is None:
                        P.append("[%s] readings[%d] 缺 y（读数）" % (oid, j))
                if series and readings:
                    missing_s = [sn for sn in series if sn not in seen_series]
                    extra_s = sorted(x for x in seen_series if x and x not in series)
                    if missing_s:
                        P.append("[%s] 以下 series 没有任何读数：%s（label 用 \"系列@x值\"）" % (oid, missing_s))
                    if extra_s:
                        P.append("[%s] readings 的系列不在 elements.series 中：%s" % (oid, extra_s))
        else:  # table
            if s == "parsed":
                tb = o.get("table")
                if not isinstance(tb, dict):
                    P.append("[%s] 表格已解析但缺 table 对象" % oid)
                    continue
                cols = tb.get("columns")
                rows = tb.get("rows")
                if not isinstance(cols, list) or not cols:
                    P.append("[%s] table.columns 缺失或为空" % oid)
                if not isinstance(rows, list):
                    P.append("[%s] table.rows 缺失或不是数组" % oid)
                elif tb.get("n_data_rows") is not None and tb.get("n_data_rows") != len(rows):
                    P.append("[%s] table.n_data_rows(%s) 与 rows 实际行数(%d) 不符"
                             % (oid, tb.get("n_data_rows"), len(rows)))
                ref_t = (ref or {}).get(oid)
                if ref_t:
                    ref_compared += 1
                    if not same_table(cols, rows, ref_t.get("columns"), ref_t.get("rows")):
                        P.append("[%s] 表与原表不逐字一致：columns/rows 必须保持 prepare 写入的原样"
                                 "（不换算、不重排；只可补 structure_notes）%s" % (oid, diff_hint(tb, ref_t)))

    # ---- C2 工单覆盖
    if wo:
        for im in wo.get("images") or []:
            if im.get("object_id") not in by_id:
                P.append("工单图片对象缺失: %s" % im.get("object_id"))
        for t in wo.get("tables") or []:
            if t.get("table_id") not in by_id:
                P.append("工单表格对象缺失: %s" % t.get("table_id"))
        gates["object_coverage"] = "enforced"
    else:
        gates["object_coverage"] = "skipped_not_provided"
    gates["class_rules"] = "enforced"
    gates["table_verbatim"] = "enforced" if ref_compared else "skipped_not_provided"

    # ---- C3 inventory
    counts = {"images": 0, "tables": 0, "parsed": 0, "not_applicable": 0,
              "unreadable": 0, "unprocessed": 0}
    for o in objs:
        if not isinstance(o, dict):
            continue
        if o.get("kind") == "image":
            counts["images"] += 1
        if o.get("kind") == "table":
            counts["tables"] += 1
        s = o.get("status")
        if s in counts:
            counts[s] += 1
    inv = inner.get("object_inventory")
    if isinstance(inv, dict):
        bad = [k for k in ("images", "tables", "parsed", "not_applicable", "unreadable")
               if inv.get(k) != counts[k]]
        if bad:
            W.append("object_inventory 与实际不符（%s）；--finalize 会自动重算" % ", ".join(bad))
    else:
        W.append("缺 object_inventory；--finalize 会补上")
    stats["counts"] = counts

    # ---- D claims
    claims = result.get("claims")
    if not isinstance(claims, list):
        P.append("claims 缺失或不是数组")
        claims = []
    if not claims and (counts["parsed"] or counts["not_applicable"]):
        P.append("claims 为空：至少给 1 条关键结论（text/kind/paragraph_id/quote/condition/location）")
    seen_c = set()
    q_checked, q_ok = 0, 0
    for i, c in enumerate(claims):
        if not isinstance(c, dict):
            P.append("claims[%d] 不是对象" % i)
            continue
        cid = str(c.get("claim_id") or "").strip()
        if not cid:
            P.append("claims[%d] 缺 claim_id" % i)
        elif cid in seen_c:
            P.append("claim_id 重复: %s" % cid)
        seen_c.add(cid or str(i))
        tag = cid or str(i)
        for k in ("text", "location", "condition"):
            if not str(c.get(k) or "").strip():
                P.append("claims[%s] 缺 %s" % (tag, k))
        kind = c.get("kind")
        if kind not in CLAIM_KIND:
            P.append("claims[%s] kind 非法: %r（reported|inferred|not_determinable）" % (tag, kind))
        pid = claim_pid(c)
        if not pid:
            P.append("claims[%s] 缺 paragraph_id（或 source_id）：从 workorder.paragraphs 抄材料段落 id" % tag)
        q = claim_quote(c)
        if kind == "not_determinable" and not q:
            continue
        if not q:
            P.append("claims[%s] 缺 quote（材料原文逐字引文，≤40 字）" % tag)
            continue
        q_checked += 1
        qn = norm(q)
        if len(qn) > 40:
            P.append("claims[%s] quote 超过 40 字（归一化后 %d 字）" % (tag, len(qn)))
        if corpus and qn not in corpus:
            P.append("claims[%s] quote 无法在材料/表格中逐字回证: %r" % (tag, q[:40]))
        else:
            q_ok += 1
        if pid and wo and qn:
            cand = [p for p in (wo.get("paragraphs") or [])
                    if qn in norm(p.get("excerpt") or "")]
            if cand:
                ok_pid = any(str(p.get("paragraph_id") or "").startswith(str(pid))
                             or str(pid).startswith(str(p.get("paragraph_id") or "#none#"))
                             for p in cand)
                if not ok_pid:
                    W.append("claims[%s] paragraph_id=%s 与引文所在段落 %s 不一致（以材料实际段落为准）"
                             % (tag, pid, cand[0].get("paragraph_id")))
    stats["claims"] = len(claims)
    stats["quotes_checked"] = q_checked
    stats["quotes_ok"] = q_ok
    gates["claims_fields"] = "enforced"
    gates["quote_backverify"] = "enforced" if corpus else "skipped_not_provided"

    # ---- E uncertainties
    unc = result.get("uncertainties")
    if not isinstance(unc, dict):
        P.append("uncertainties 缺失或不是对象")
    else:
        for k in UNC_KEYS:
            if k not in unc:
                P.append("uncertainties 缺子类: %s" % k)
            elif not isinstance(unc.get(k), list):
                P.append("uncertainties.%s 应为数组" % k)
            else:
                for j, it in enumerate(unc.get(k)):
                    if isinstance(it, str):
                        W.append("uncertainties.%s[%d] 建议写成 {item, where, why} 对象（现为字符串）" % (k, j))
                        break
        if not str(unc.get("summary") or "").strip():
            P.append("uncertainties 缺 summary（一句话概括边界/缺口/待人工核对）")
    gates["uncertainties_shape"] = "enforced"
    return P, W, gates, stats


def finalize_transform(result):
    """--finalize：别名补齐 → 状态判定 → 重算 inventory。不改写任何业务内容。"""
    notes = []
    if not isinstance(result, dict):
        return notes

    # 1) claims 别名补齐（仅补缺失的别名字段，不新增/改写结论）
    claims = result.get("claims")
    if isinstance(claims, list):
        for c in claims:
            if not isinstance(c, dict):
                continue
            if not str(c.get("source_id") or "").strip() and str(c.get("paragraph_id") or "").strip():
                c["source_id"] = c.get("paragraph_id")
            if not str(c.get("paragraph_id") or "").strip() and str(c.get("source_id") or "").strip():
                c["paragraph_id"] = c.get("source_id")
            if not str(c.get("quote") or "").strip():
                ev = c.get("evidence")
                q = ""
                if isinstance(ev, str):
                    q = ev
                elif isinstance(ev, list) and ev:
                    e0 = ev[0]
                    q = e0.get("quote") if isinstance(e0, dict) else (e0 if isinstance(e0, str) else "")
                elif isinstance(ev, dict):
                    q = ev.get("quote") or ""
                if str(q or "").strip():
                    c["quote"] = str(q).strip()
            if "evidence" not in c and str(c.get("quote") or "").strip():
                c["evidence"] = c.get("quote")

    inner = result.get("result")
    objs = inner.get("objects") if isinstance(inner, dict) and isinstance(inner.get("objects"), list) else []

    # 2) status 判定
    if result.get("status") != "input_error":
        unprocessed = [str(o.get("object_id")) for o in objs
                       if isinstance(o, dict) and o.get("status") == "unprocessed"]
        st = result.get("status")
        if unprocessed:
            if st != "partial" or not str(result.get("status_reason") or "").strip():
                result["status"] = "partial"
                result["status_reason"] = ("仍有 %d 个已给对象未解析：%s；其余对象见 result.objects"
                                           % (len(unprocessed), ", ".join(unprocessed)))
                notes.append("status→partial（%d 个 unprocessed）" % len(unprocessed))
        elif st == "partial":
            reason = str(result.get("status_reason") or "").strip()
            result["status"] = "answered"
            result.pop("status_reason", None)
            if reason and isinstance(result.get("uncertainties"), dict):
                unr = result["uncertainties"].setdefault("unreported", [])
                if isinstance(unr, list):
                    unr.append({"item": "定稿前 status 说明：%s" % reason[:140],
                                "where": "status_reason",
                                "why": "清单内已给对象全部有结论；未给像素的图注/未报告项属缺口，不构成 partial"})
            notes.append("status→answered（清单对象全部有结论）")
        elif st == "insufficient_evidence":
            if not str(result.get("status_reason") or "").strip():
                result["status_reason"] = "材料不足，无法完成全部对象解析：见 uncertainties"
                notes.append("补写 status_reason（insufficient_evidence）")

    # 3) 重算 inventory
    if isinstance(inner, dict) and isinstance(inner.get("objects"), list):
        counts = {"images": 0, "tables": 0, "parsed": 0, "not_applicable": 0,
                  "unreadable": 0, "unprocessed": 0}
        for o in inner["objects"]:
            if not isinstance(o, dict):
                continue
            if o.get("kind") == "image":
                counts["images"] += 1
            if o.get("kind") == "table":
                counts["tables"] += 1
            s = o.get("status")
            if s in counts:
                counts[s] += 1
        inner["object_inventory"] = counts
    return notes


def main():
    ap = _LenientParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--finalize", action="store_true",
                    help="定稿：别名补齐 + 定 status + 重算 inventory + 写回 verification")
    ap.add_argument("--out", default=None, help="可选：把机检报告另存为 JSON")
    args = ap.parse_args()

    def emit(report, result_obj=None, wrote_result=False):
        if args.out:
            try:
                os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
            except Exception as e:
                sys.stderr.write("[check] WARN 报告写盘失败：%s\n" % e)
        c = report.get("counts") or {}
        print("[check] verdict=%s status=%s objects=%d（parsed %d / not_applicable %d / unreadable %d / unprocessed %d）"
              " claims=%s 引文回证=%s 表逐字=%s" % (
                  report["verdict"], report.get("status"),
                  sum(c.get(k, 0) for k in ("images", "tables")),
                  c.get("parsed", 0), c.get("not_applicable", 0), c.get("unreadable", 0),
                  c.get("unprocessed", 0), report.get("claims", 0),
                  report.get("quotes_backverified", "0/0"),
                  "enforced" if report.get("gates", {}).get("table_verbatim") == "enforced" else "n/a"))
        P = report.get("problems") or []
        W = report.get("warnings") or []
        if P:
            print("[check] problems（%d）——逐条修完再跑：" % len(P))
            for p in P[:40]:
                print("  - %s" % p)
            if len(P) > 40:
                print("  ... 共 %d 条" % len(P))
        else:
            print("[check] problems: 无")
        if W:
            print("[check] warnings（%d，不阻塞交付；建议处理）：" % len(W))
            for w in W[:12]:
                print("  - %s" % w)
            if len(W) > 12:
                print("  ... 共 %d 条" % len(W))
        for n in report.get("finalize_notes") or []:
            print("[check] finalize: %s" % n)
        if wrote_result:
            print("[check] 已 --finalize 写回 %s（status=%s，verification.verdict=%s）"
                  % (args.result, report.get("status"), report["verdict"]))
        elif args.finalize:
            print("[check] WARN：--finalize 未能写回 %s（见上）" % args.result)

    # ---------- 载入
    result, err = load_json(args.result)
    if err:
        report = {"tool": TOOL, "version": VERSION, "verdict": "fail", "status": None,
                  "problems": ["result.json 读取失败：%s" % err], "warnings": [],
                  "gates": {}, "counts": {}, "finalized": bool(args.finalize)}
        emit(report)
        return 0

    case, _ = load_json(args.case)
    wo, _ = load_json(os.path.join(args.work_dir, "workorder.json"))
    ref, _ = load_json(os.path.join(args.work_dir, "tables.ref.json"))
    if not isinstance(wo, dict):
        wo = None
    if not isinstance(ref, dict):
        ref = None
    excluded = set()
    try:
        excluded.add(os.path.normcase(os.path.abspath(args.result)))
        if args.case:
            excluded.add(os.path.normcase(os.path.abspath(args.case)))
    except Exception:
        pass

    # ---------- 定稿整理（先改状态，再校验）
    notes = []
    if args.finalize:
        try:
            notes = finalize_transform(result)
        except Exception as e:
            notes = ["finalize 内部异常（已捕获，未中断）：%s: %s" % (type(e).__name__, e)]

    # ---------- 校验
    corpus = build_corpus(args.input_root, result, excluded)
    try:
        P, W, gates, stats = validate(result, case, wo, ref, corpus, excluded)
    except Exception as e:
        P, W, gates, stats = ["校验内部异常（已捕获）：%s: %s" % (type(e).__name__, e)], [], {}, {}

    stats.setdefault("quotes_checked", 0)
    stats.setdefault("quotes_ok", 0)
    gates.setdefault("quote_backverify", "skipped_not_provided")
    verdict = "pass" if not P else "fail"
    verification = {
        "tool": TOOL, "version": VERSION, "verdict": verdict,
        "status": result.get("status") if isinstance(result, dict) else None,
        "counts": stats.get("counts") or {},
        "claims": stats.get("claims", 0),
        "quotes_backverified": "%d/%d" % (stats.get("quotes_ok", 0), stats.get("quotes_checked", 0)),
        "gates": gates,
        "problems": P,
        "warnings": W,
    }
    report = dict(verification)
    report["finalized"] = bool(args.finalize)
    report["finalize_notes"] = notes

    wrote = False
    if args.finalize and isinstance(result, dict):
        try:
            result["verification"] = verification
            os.makedirs(os.path.dirname(args.result) or ".", exist_ok=True)
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=1)
            wrote = True
        except Exception as e:
            sys.stderr.write("[check] WARN 定稿写回失败：%s\n" % e)
    emit(report, result, wrote)
    return 0


if __name__ == "__main__":
    sys.exit(main())
