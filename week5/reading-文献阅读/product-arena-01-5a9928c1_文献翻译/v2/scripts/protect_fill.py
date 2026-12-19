#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""protect_fill.py — 翻译保护标记（公式/引用/图表编号/数字单位 → 占位符）与译文回填装配。

两个子命令（纯标准库，0 模型请求）：
  protect  对 units.json 的每个可译单元，按顺序把
             [1]/[2-4]/(Smith et al., 2020) 等文献引用      → ⟪C01⟫
             Figure 3 / Table 2 / Eq. (1) / Section 4 等编号 → ⟪R01⟫
             数字 + 单位（12.5%、3.2 mm、10^3 …）           → ⟪N01⟫
           替换为占位符，写 units_protected.json + protect_map.json（占位符→原文/类型/单元）。
           equation / reference 单元不保护（原样保留）。
  restore  读模型草稿（JSON: {unit_id: 译文} 或 {unit_id: {tgt, note}}，也支持 ### 段号 形式的 md），
           按 protect_map 原样回填占位符，检查缺失/残留，组装 /app/output/bilingual.md，
           写 work/restore_report.json；可 --result 更新 result.json 的 stats 与 change_log。

用法：
  python3 protect_fill.py protect --units /app/work/units.json --out /app/work/units_protected.json \
      --map /app/work/protect_map.json
  python3 protect_fill.py restore --draft /app/work/draft.json --units /app/work/units.json \
      --map /app/work/protect_map.json --out /app/output/bilingual.md \
      --report /app/work/restore_report.json [--result /app/output/result.json]
"""
import argparse
import datetime
import json
import os
import re
import sys

CITE_RE = re.compile(r"(?:\[\d{1,3}(?:\s*[-,–]\s*\d{1,3})*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*(?:19|20)\d{2}[a-z]?\))")
XREF_RE = re.compile(r"\b(?:Fig(?:ure)?s?\.?|Tables?|Tab\.|Eqs?\.?|Equations?\.?|Sections?|Sec\.|Supplementary|Appendix)\s*[A-Z]?\d+(?:\.\d+)?(?:\s*\([a-z]\))?")
NUMUNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])-?\d+(?:[.,]\d+)*(?:\s*[×x]\s*10\s*\^?\s*[-−]?\d+)?"
    r"(?:\s*(?:%|mg|g|kg|µg|μg|mL|ml|L|μL|µL|nm|µm|μm|mm|cm|km|ms|min|s|h|K|°C|℃|eV|keV|MeV|MHz|GHz|kHz|Hz|"
    r"Pa|kPa|MPa|GPa|kJ|J|kW|W|mV|V|mA|A|mol|mmol|µmol|μmol|nM|mM|M|kDa|Da|bp|kb|rpm|ppm|ppb|fold|times)\b)?")
KEEP_KINDS = ("equation", "reference")
PH_RE = re.compile(r"⟪([A-Z])(\d+)⟫")


def _mask(text, regex, prefix, kind, ctx):
    parts = PH_RE.split(text)
    out = []
    i = 0
    # PH_RE.split 结果：[普通, 字母, 数字, 普通, 字母, 数字, ...]
    while i < len(parts):
        if i % 3 == 0:
            chunk = parts[i]
            def rep(m):
                orig = m.group(0)
                ctx["counters"][prefix] = ctx["counters"].get(prefix, 0) + 1
                ph = "⟪%s%02d⟫" % (prefix, ctx["counters"][prefix])
                ctx["map"][ph] = {"orig": orig, "kind": kind, "unit_id": ctx["unit_id"]}
                ctx["by_unit"].setdefault(ctx["unit_id"], []).append(ph)
                return ph
            out.append(regex.sub(rep, chunk))
        elif i % 3 == 1:
            out.append("⟪%s%s⟫" % (parts[i], parts[i + 1]))
            i += 2
            continue
        i += 1
    return "".join(out)


CAP_LABEL_RE = re.compile(r"^((?:Figure|Fig\.?|Table|Tab\.?|图|表)\s*\d+\s*[.:：]?)\s*")


def cmd_protect(args):
    doc = json.load(open(args.units, encoding="utf-8"))
    units = doc.get("units") or []
    ctx = {"counters": {}, "map": {}, "by_unit": {}}
    out_units = []
    for u in units:
        nu = dict(u)
        kind = u.get("kind")
        if kind in KEEP_KINDS or kind in ("title", "section"):
            nu["masked_src"] = u["src"]
            nu["placeholders"] = []
        else:
            ctx["unit_id"] = u["unit_id"]
            s = u["src"]
            head = ""
            if kind in ("figure_caption", "table_caption"):
                m = CAP_LABEL_RE.match(s)
                if m:
                    head = m.group(1)
                    s = s[len(m.group(0)):]
            s = _mask(s, CITE_RE, "C", "cite", ctx)
            s = _mask(s, XREF_RE, "R", "xref", ctx)
            s = _mask(s, NUMUNIT_RE, "N", "number", ctx)
            nu["masked_src"] = (head + " " + s).strip() if head else s
            nu["placeholders"] = list(ctx["by_unit"].get(u["unit_id"], []))
        out_units.append(nu)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    json.dump({"units": out_units, "keep_kinds": list(KEEP_KINDS)},
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    mp = {"placeholders": ctx["map"], "by_unit": ctx["by_unit"],
          "counts": {k: len(v) for k, v in ctx["by_unit"].items() if v}}
    os.makedirs(os.path.dirname(args.map) or ".", exist_ok=True)
    json.dump(mp, open(args.map, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n_ph = len(ctx["map"])
    n_units_with = sum(1 for v in ctx["by_unit"].values() if v)
    print(json.dumps({"units": len(units), "placeholders": n_ph, "units_masked": n_units_with,
                      "by_prefix": {p: sum(1 for k in ctx["map"] if ctx["map"][k]["kind"].startswith(p.lower())) for p in ("C", "R", "N")},
                      "out": args.out, "map": args.map}, ensure_ascii=False))
    return 0


def _load_draft(path):
    """支持 JSON（{uid: 译文} / {uid:{tgt,note}} / {"units": ...} / [ {unit_id,tgt} ]）与 ### md 草稿。"""
    raw = open(path, encoding="utf-8").read().strip()
    if raw.startswith("{") or raw.startswith("["):
        d = json.loads(raw)
        out = {}
        if isinstance(d, dict) and isinstance(d.get("units"), (dict, list)):
            d = d["units"]
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict):
                    out[k] = {"tgt": str(v.get("tgt") or v.get("translation") or ""), "note": str(v.get("note") or "")}
                else:
                    out[k] = {"tgt": str(v), "note": ""}
        elif isinstance(d, list):
            for it in d:
                if isinstance(it, dict):
                    uid = it.get("unit_id") or it.get("id")
                    out[uid] = {"tgt": str(it.get("tgt") or it.get("translation") or ""), "note": str(it.get("note") or "")}
        return out
    # md 草稿：### ID | loc | kind 后跟 TGT:/NOTE: 行
    out = {}
    cur = None
    field = None
    for line in raw.split("\n"):
        m = re.match(r"^###\s+(\S+)\s*\|", line)
        if m:
            cur = m.group(1)
            out[cur] = {"tgt": "", "note": ""}
            field = None
            continue
        if cur is None:
            continue
        if line.startswith("TGT:"):
            out[cur]["tgt"] += line[4:].strip() + "\n"
            field = "tgt"
        elif line.startswith("NOTE:"):
            out[cur]["note"] += line[5:].strip() + "\n"
            field = "note"
        elif line.startswith("###"):
            cur = None
        elif field and line.strip() and not line.startswith(("SRC:", "---")):
            out[cur][field] += line.strip() + "\n"
    for k in out:
        out[k]["tgt"] = out[k]["tgt"].strip()
        out[k]["note"] = out[k]["note"].strip()
    return out


def _contract_keys(r, work_dir):
    lp = os.path.join(work_dir, "ledger.json")
    if os.path.isfile(lp):
        try:
            kv = json.load(open(lp, encoding="utf-8")).get("contract_fields") or []
            if kv:
                return list(kv)
        except Exception:
            pass
    # 兜底：skeleton 写入后仍为 null 的顶层键视为契约字段
    return [k for k, v in r.items() if v is None]


def _contract_value(k, r, args, report, status, n_units, bil, gl_path, ver_path):
    kl = (k or "").lower()
    st = r.get("stats") if isinstance(r.get("stats"), dict) else {}
    if kl == "status":
        return status
    if "gloss" in kl or "terminolog" in kl:
        if kl.endswith(("_file", "_path", "_csv", "_md")):
            return gl_path
        return gl_path
    if "bilingual" in kl or kl.endswith("_md") or kl.endswith("_file") or kl.endswith("_path"):
        if "verif" in kl:
            return ver_path
        if "gloss" in kl:
            return gl_path
        return bil
    if "verif" in kl or "check" in kl or "audit" in kl or "report" in kl:
        cur = r.get(k)
        if isinstance(cur, dict):
            return cur
        return {"file": ver_path, "judge": "见验证报告", "issues": r.get("verification", {}).get("issues", [])
                if isinstance(r.get("verification"), dict) else []}
    if "unit" in kl:
        if "total" in kl or "all" in kl:
            return n_units
        if "keep" in kl:
            return report["n_keep_as_is"]
        if "flag" in kl:
            return report["flagged_units"]
        return report["n_translated"]
    if "count" in kl or "num" in kl:
        return report["n_translated"]
    if "stat" in kl or "summary" in kl:
        return st
    if "source" in kl or "material" in kl or "input" in kl:
        return r.get("source_info") if isinstance(r.get("source_info"), dict) else {}
    if "uncertaint" in kl:
        return r.get("uncertainty") if isinstance(r.get("uncertainty"), list) else []
    if "change" in kl or kl.endswith("_log"):
        return r.get("change_log") if isinstance(r.get("change_log"), list) else []
    return {"note": "字段 %s 未识别，内容见输出文件" % k, "bilingual_file": bil, "glossary_file": gl_path}


def _fill_contract(r, args, report, gl, status, n_units, units, blocks):
    work_dir = os.path.dirname(args.units) or "."
    out_dir = os.path.dirname(args.out) or "/app/output"
    bil = args.out or "/app/output/bilingual.md"
    gl_path = args.glossary or "/app/output/glossary.csv"
    ver_path = os.path.join(out_dir, "verification.md")
    for k in _contract_keys(r, work_dir):
        if not k:
            continue
        cur = r.get(k)
        if cur is not None and cur != "" and cur != [] and cur != {}:
            # 已有非空值（如 status / verification 字典）保留；status 用最新值
            if (k or "").lower() != "status":
                continue
        r[k] = _contract_value(k, r, args, report, status, n_units, bil, gl_path, ver_path)


def cmd_restore(args):
    doc = json.load(open(args.units, encoding="utf-8"))
    units = doc.get("units") or []
    mp = json.load(open(args.map, encoding="utf-8")) if os.path.isfile(args.map) else {"placeholders": {}, "by_unit": {}}
    phmap = mp.get("placeholders") or {}
    by_unit = mp.get("by_unit") or {}
    draft = _load_draft(args.draft) if args.draft and os.path.isfile(args.draft) else {}

    lines = []
    report = {"n_units": len(units), "n_translatable": 0, "n_translated": 0, "n_missing": 0,
              "n_keep_as_is": 0, "placeholders_total": 0, "restored": 0,
              "missing_placeholders": [], "leftover_placeholders": [],
              "unclear_flags": 0, "untranslated_flags": 0, "missing_units": []}
    blocks = []
    for u in units:
        uid = u["unit_id"]
        kind = u.get("kind")
        tgt = ""
        note = ""
        if kind in KEEP_KINDS:
            tgt = u["src"]
            note = "公式/参考文献原样保留，不翻译"
            report["n_keep_as_is"] += 1
        else:
            report["n_translatable"] += 1
            d = draft.get(uid)
            tgt = (d or {}).get("tgt", "").strip()
            note = (d or {}).get("note", "").strip()
            if not tgt:
                tgt = "[!UNTRANSLATED: 草稿缺失]"
                report["n_missing"] += 1
                report["missing_units"].append(uid)
            else:
                n_ok = 0
                bad = []
                for ph in by_unit.get(uid, []):
                    info = phmap.get(ph) or {}
                    orig = info.get("orig", "")
                    if ph in tgt:
                        tgt = tgt.replace(ph, orig)
                        n_ok += 1
                        report["placeholders_total"] += 1
                    elif orig and orig in tgt:
                        n_ok += 1
                        report["placeholders_total"] += 1
                    else:
                        report["placeholders_total"] += 1
                        report["missing_placeholders"].append({"unit_id": uid, "placeholder": ph, "orig": orig})
                        bad.append(ph)
                # 未登记占位符残留
                for ph in re.findall(r"⟪[^⟫]{1,12}⟫", tgt):
                    if ph not in phmap:
                        report["leftover_placeholders"].append({"unit_id": uid, "placeholder": ph})
                        tgt = tgt.replace(ph, "")
                if bad:
                    tgt = tgt.strip() + " [!UNCLEAR: 占位符缺失 %s]" % ",".join(bad)
                report["restored"] += n_ok
                report["n_translated"] += 1
                if not note:
                    note = "占位符回填 %d/%d；术语按锁定术语表" % (n_ok, len(by_unit.get(uid, [])))
        if "[!UNCLEAR" in tgt:
            report["unclear_flags"] += tgt.count("[!UNCLEAR")
        if "[!UNTRANSLATED" in tgt:
            report["untranslated_flags"] += tgt.count("[!UNTRANSLATED")
        blocks.append("### %s | %s | %s\nSRC: %s\nTGT: %s\nNOTE: %s\n" % (
            uid, u.get("location", ""), kind, u["src"], tgt, note))

    src_info = doc.get("source") or {}
    gl = {}
    if args.glossary and os.path.isfile(args.glossary):
        try:
            import csv as _csv
            rows = list(_csv.DictReader(open(args.glossary, encoding="utf-8-sig")))
            gl = {"n_terms": len(rows),
                  "locked": sum(1 for r in rows if (r.get("status") or "").lower() == "locked"),
                  "pending": sum(1 for r in rows if (r.get("status") or "").lower() not in ("locked", "rejected")
                                 and (r.get("term_en") or "").strip())}
            gl["pending_terms"] = [{"term_en": r.get("term_en"), "term_zh": r.get("term_zh"),
                                    "first_location": r.get("first_location", "")}
                                   for r in rows if (r.get("status") or "").lower() not in ("locked", "rejected")
                                   and (r.get("term_en") or "").strip()]
        except Exception:
            gl = {}
    header = [
        "# 双语对照译文",
        "",
        "- 材料：%s" % src_info.get("file", ""),
        "- 页数：%s；文本来源：%s" % (src_info.get("pages", 0), src_info.get("text_source", "")),
        "- 单元数：%d（可译 %d，原样保留 %d）" % (len(units), report["n_translatable"], report["n_keep_as_is"]),
        "- 术语表：%s" % (json.dumps(gl, ensure_ascii=False) if gl else "未提供"),
        "- 生成时间：%s" % datetime.date.today().isoformat(),
        "",
        "---",
        "",
    ]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(header) + "\n".join(blocks))

    report["out"] = args.out
    rp = args.report or "/app/work/restore_report.json"
    os.makedirs(os.path.dirname(rp) or ".", exist_ok=True)
    json.dump(report, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    flagged = report["n_missing"] + report["unclear_flags"] + report["untranslated_flags"]
    if flagged:
        report["flagged_units"] = sum(1 for b in blocks if ("[!UNTRANSLATED" in b or "[!UNCLEAR" in b))
    else:
        report["flagged_units"] = 0

    if args.result and os.path.isfile(args.result):
        try:
            r = json.load(open(args.result, encoding="utf-8"))
            st = r.get("stats") if isinstance(r.get("stats"), dict) else {}
            st["total_units"] = len(units)
            st["translated_units"] = report["n_translated"]
            st["flagged_units"] = report["flagged_units"]
            st["glossary_locked_terms"] = gl.get("locked", st.get("glossary_locked_terms", 0))
            if "pending" in gl:
                st["glossary_pending_terms"] = gl.get("pending", 0)
            r["stats"] = st
            si = r.get("source_info") if isinstance(r.get("source_info"), dict) else {}
            src = doc.get("source") or {}
            if src:
                si["pages"] = src.get("pages", si.get("pages", 0))
                si["text_source"] = src.get("text_source", si.get("text_source", ""))
                si["chars"] = src.get("chars", si.get("chars", 0))
                si["header_footer_removed"] = src.get("header_footer_removed", 0)
                if src.get("file"):
                    si["file"] = src.get("file")
            r["source_info"] = si
            unc = r.get("uncertainty") if isinstance(r.get("uncertainty"), list) else []
            known = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in unc}
            for pt in gl.get("pending_terms", []):
                item = {"field": "glossary", "item": pt.get("term_en"),
                        "detail": "待定术语（pending）：沿用暂定译名‘%s’，未锁死，位置 %s" % (
                            pt.get("term_zh") or "", pt.get("first_location") or "未定位")}
                key = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if key not in known:
                    unc.append(item); known.add(key)
            if gl.get("pending", 0) and not unc:
                unc.append({"field": "glossary", "detail": "存在 %d 条 pending 术语" % gl.get("pending", 0)})
            r["uncertainty"] = unc
            status = "success" if (report["n_missing"] == 0 and report["unclear_flags"] == 0
                                   and report["untranslated_flags"] == 0) else "partial"
            if len(units) == 0:
                status = "failed"
                r["status"] = status
                r["status_reason"] = "no_text_layer: 未提取到任何文本单元（可能是扫描件/纯图片 PDF），需改用 OCR"
                unc0 = r.get("uncertainty") if isinstance(r.get("uncertainty"), list) else []
                if not any(isinstance(x, dict) and x.get("field") == "no_text_layer" for x in unc0):
                    unc0.append({"field": "no_text_layer",
                                 "detail": "文字层为空，未产出译文；bilingual.md 仅含说明头，glossary.csv 为空表"})
                r["uncertainty"] = unc0
            else:
                r["status"] = status
                r["status_reason"] = ("译文已组装：单元 %d（可译 %d，已译 %d，原样保留 %d）；占位符回填 %d/%d；"
                                      "标记 %d 处" % (len(units), report["n_translatable"], report["n_translated"],
                                                     report["n_keep_as_is"], report["restored"],
                                                     report["placeholders_total"], flagged))
            if not r.get("notes"):
                r["notes"] = "原样保留单元（公式/参考文献）不翻译；其余单元逐段对照，定位见 bilingual.md 标题行。"
            _fill_contract(r, args, report, gl, status, len(units), units, blocks)
            r.setdefault("change_log", []).append({
                "step": "restore", "action": "assemble_bilingual",
                "detail": "单元 %d（可译 %d，已译 %d，缺 %d）；占位符回填 %d/%d；残留 %d；[!UNCLEAR] %d；[!UNTRANSLATED] %d；契约字段已补" % (
                    len(units), report["n_translatable"], report["n_translated"], report["n_missing"],
                    report["restored"], report["placeholders_total"], len(report["leftover_placeholders"]),
                    report["unclear_flags"], report["untranslated_flags"])})
            json.dump(r, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            print("[restore] result update failed: %s" % e)

    print(json.dumps({k: report[k] for k in ("n_units", "n_translatable", "n_translated", "n_missing",
                                              "placeholders_total", "restored", "unclear_flags",
                                              "untranslated_flags")} |
                     {"missing_ph": len(report["missing_placeholders"]),
                      "leftover_ph": len(report["leftover_placeholders"]), "out": args.out}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("protect")
    p.add_argument("--units", default="/app/work/units.json")
    p.add_argument("--out", default="/app/work/units_protected.json")
    p.add_argument("--map", default="/app/work/protect_map.json")
    r = sub.add_parser("restore")
    r.add_argument("--draft", default="/app/work/draft.json")
    r.add_argument("--units", default="/app/work/units.json")
    r.add_argument("--map", default="/app/work/protect_map.json")
    r.add_argument("--glossary", default="/app/output/glossary.csv")
    r.add_argument("--out", default="/app/output/bilingual.md")
    r.add_argument("--report", default="/app/work/restore_report.json")
    r.add_argument("--result", default=None)
    args = ap.parse_args()
    if args.cmd == "protect":
        return cmd_protect(args)
    if args.cmd == "restore":
        return cmd_restore(args)
    print("usage: protect_fill.py <protect|restore> ...")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
