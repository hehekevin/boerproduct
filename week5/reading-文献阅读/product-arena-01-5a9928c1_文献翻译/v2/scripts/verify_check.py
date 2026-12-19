#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — 文献翻译交付机械复核器 v2（14 项独立复算 + analyze/ablate 引擎）。

检查项（C1–C14）：
  C1  output_contract 字段齐全且非 null（顶层；也兼容放在 result 内层）
  C2  case_id 存在且与输入一致
  C3  段落全·覆盖：bilingual 的段号集合/顺序与 units.json 完全一致，且每段 SRC 与原文单元一致（去空白/连字符比较）
  C4  段落全·对齐：段号无重复、P/F/T/E/R 编号连续、每段有 SRC/TGT，空译文必须标 [!UNTRANSLATED]
  C5  术语稳：每个 locked 术语在含 term_en 的单元里 TGT 必含 term_zh（未译标注单元除外），且 TGT 不得出现禁用 variant
  C6  术语表自洽：locked 必须有译名；不同 term_en 不得共用同一 locked 译名；variant ≠ term_zh
  C7  保护标记：TGT 不得残留 ⟪…⟫；若提供 units_protected，被保护的原文片段必须回填进 TGT
  C8  关系准·数字单位：SRC 中每个数字串（含小数/百分数/千分位）在 TGT 中原样出现（忽略千分位分隔符与全角/unicode 负号）
  C9  关系准·引用：SRC 中的文献引用标记（[12]、[2-4]、(Smith et al., 2020)）在 TGT 中原样保留
  C10 关系准·否定与限定：SRC 含否定/限定线索时，TGT 不得完全丢失否定/限定词
  C11 可核验·标记登记：TGT 中每个 [!UNCLEAR]/[!UNTRANSLATED]/[指代 标记所在单元必须在 result.uncertainty 里登记
  C12 stats 一致：total_units / translated_units / flagged_units / glossary_locked_terms 与文件独立复算一致
  C13 状态自洽：status 枚举合法；有未译/校验 FAIL 时不得 status=success；verification 各布尔与复算一致
  C14 产物齐备：bilingual.md / glossary.csv / verification.md 存在非空；result 顶层结构类型正确

`analyze(..., ablate="all")` 只保留 C1/C2/C13，供 gain_probe 正常/退化双跑。
用法： python3 verify_check.py --result /app/output/result.json --units /app/work/units.json \
        --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv --case /input/case.json \
        --out-dir /app/output [--emit-into] [--ablate none|all]
退出码恒 0。
"""
import argparse
import csv
import json
import os
import re
import sys

UNIT_HEAD_RE = re.compile(r"^###\s+(\S+)\s+\|\s+(\S+)\s+\|\s*(.*)$")
PH_RE = re.compile(r"⟪[^⟫]{1,12}⟫")
NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)*%?")
CITE_RE = re.compile(r"\[\d{1,3}(?:\s*[-,–]\s*\d{1,3})*\]|\([A-Z][A-Za-z\-]+(?:\s+et al\.)?,?\s*(?:19|20)\d{2}[a-z]?\)")
NEG_SRC_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|can't|isn't|aren't|don't|doesn't|didn't|won't|fail(?:s|ed)?\s+to|lack(?:s|ing)?\s+of|absent|rarely|seldom|hardly)\b", re.I)
NEG_TGT_RE = re.compile(r"不|未|无|没|非|否|缺乏|无法|不能|不会|无从|绝不")
LIM_SRC_RE = re.compile(r"\b(?:only|at\s+least|at\s+most|up\s+to|approximately|roughly|nearly|exactly|solely|merely|limited\s+to)\b", re.I)
LIM_TGT_RE = re.compile(r"仅|只|至少|至多|不超过|最多|大约|约|左右|接近|恰|限于|只需")
ALLOWED_STATUS = ("success", "partial", "failed", "blocked")
ABLATE_OFF = ("C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12", "C14")


def norm_cov(s):
    return re.sub(r"[\s\-]+", "", str(s or "")).lower()


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def contract_keys(case):
    oc = (case or {}).get("output_contract") or (case or {}).get("contract")
    keys = []
    if isinstance(oc, dict):
        keys = [str(k) for k in oc.keys() if not str(k).startswith("_")]
    elif isinstance(oc, list):
        keys = [str(k) for k in oc if not str(k).startswith("_")]
    if not keys:
        for k in ("fields", "required_fields", "result_fields", "output_fields"):
            v = (case or {}).get(k)
            if isinstance(v, list) and v:
                keys = [str(x) for x in v if not str(x).startswith("_")]
                break
    return keys


def parse_bilingual(text):
    units = []
    cur = None
    field = None
    for raw in (text or "").split("\n"):
        line = raw.rstrip("\n")
        m = UNIT_HEAD_RE.match(line)
        if m:
            if cur:
                units.append(cur)
            cur = {"id": m.group(1), "location": m.group(2), "kind": m.group(3).strip(),
                   "src": "", "tgt": "", "note": ""}
            field = None
            continue
        if cur is None:
            continue
        if line.startswith("SRC:"):
            cur["src"] += line[4:].strip() + "\n"; field = "src"
        elif line.startswith("TGT:"):
            cur["tgt"] += line[4:].strip() + "\n"; field = "tgt"
        elif line.startswith("NOTE:"):
            cur["note"] += line[5:].strip() + "\n"; field = "note"
        elif line.startswith("###"):
            cur = None; field = None
        elif field and line.strip():
            cur[field] += line.strip() + "\n"
        elif field and not line.strip():
            field = None
    if cur:
        units.append(cur)
    for u in units:
        for k in ("src", "tgt", "note"):
            u[k] = u[k].strip()
    return units


def load_glossary(path):
    rows = []
    if path and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if (r.get("term_en") or "").strip():
                        rows.append({k: (str(r.get(k) or "")).strip() for k in
                                     ("term_en", "term_zh", "variant", "category", "first_location", "status", "note")})
        except Exception:
            rows = []
    return rows


def analyze(res, units_doc, bl_text, glossary, case=None, out_dir=None, ablate="none",
            protected_doc=None):
    res = res or {}
    units = (units_doc or {}).get("units") or []
    bl = parse_bilingual(bl_text) if isinstance(bl_text, str) else (bl_text or [])
    glossary = glossary or []
    kinds = {u.get("unit_id"): (u.get("kind") or "") for u in units}
    KEEP_KINDS = ("reference", "equation")
    disabled = list(ABLATE_OFF) if ablate == "all" else []
    reasons = []

    def add(cid, name, applied, passed, detail=""):
        reasons.append({"id": cid, "name": name, "applied": bool(applied),
                        "passed": bool(passed) if applied else True, "detail": str(detail)})

    inner = res.get("result") if isinstance(res.get("result"), dict) else {}

    def rget(k):
        if k in res:
            return res.get(k)
        return inner.get(k)

    # C1 契约
    ck = contract_keys(case)
    if ck:
        missing = [k for k in ck if rget(k) is None and k not in (res if k in res else inner)]
        nulls = [k for k in ck if k in res and res.get(k) is None] + \
                [k for k in ck if k not in res and k in inner and inner.get(k) is None]
        ok = not missing and not nulls
        add("C1", "contract_fields", True, ok,
            "ok fields=%d" % len(ck) if ok else "missing=%s nulls=%s" % (missing, nulls))
    else:
        add("C1", "contract_fields", False, True, "未提供 output_contract")

    # C2 case_id
    cid = res.get("case_id")
    exp = (case or {}).get("case_id") or (case or {}).get("id")
    ok = bool(str(cid or "").strip())
    det = "case_id=%s" % cid
    if ok and exp and str(exp) != str(cid):
        ok = False; det = "case_id=%s != %s" % (cid, exp)
    if not ok:
        det = "result.json 缺 case_id"
    add("C2", "case_id", True, ok, det)

    # C3 覆盖 + SRC 一致
    ids_u = [u["unit_id"] for u in units]
    ids_b = [b["id"] for b in bl]
    bad = []
    if ids_u != ids_b:
        miss = [i for i in ids_u if i not in ids_b]
        extra = [i for i in ids_b if i not in ids_u]
        bad.append("段号集合/顺序不一致 missing=%s extra=%s" % (miss[:6], extra[:6]))
    bmap = {b["id"]: b for b in bl}
    n_mismatch = 0
    for u in units:
        b = bmap.get(u["unit_id"])
        if not b:
            continue
        if norm_cov(b["src"]) != norm_cov(u["src"]):
            n_mismatch += 1
            if len(bad) < 8:
                bad.append("SRC与原文不一致 %s" % u["unit_id"])
    add("C3", "coverage_alignment", True, not bad,
        "; ".join(bad[:8]) if bad else "units=%d src_mismatch=0" % len(units))

    # C4 对齐良构
    bad = []
    ids = [b["id"] for b in bl]
    if len(set(ids)) != len(ids):
        bad.append("重复段号:%s" % sorted({i for i in ids if ids.count(i) > 1})[:5])
    for pref in ("P", "F", "T", "E", "R"):
        seq = sorted(int(i[1:]) for i in ids if i.startswith(pref) and i[1:].isdigit())
        if seq and seq != list(range(1, seq[0] + len(seq))):
            bad.append("%s 编号不连续:%s" % (pref, seq[:8]))
        elif seq and seq[0] != 1:
            bad.append("%s 编号未从 1 开始" % pref)
    for b in bl:
        if not b["src"]:
            bad.append("%s 缺 SRC" % b["id"])
        if not b["tgt"]:
            bad.append("%s 缺 TGT" % b["id"])
        elif b["tgt"].startswith("[!UNTRANSLATED") and b["id"]:
            pass
    add("C4", "alignment_wellformed", True, not bad, "; ".join(bad[:8]) or "units=%d ok" % len(bl))

    # C5 术语锁定
    locked = [g for g in glossary if (g.get("status") or "").lower() == "locked"]
    if locked and bl:
        bad = []
        n_checked = 0
        for g in locked:
            en, zh = g["term_en"], g.get("term_zh") or ""
            variants = [v.strip() for v in (g.get("variant") or "").split(";") if v.strip()]
            if not zh:
                continue
            for b in bl:
                if kinds.get(b["id"]) in KEEP_KINDS:
                    continue
                if en.lower() not in b["src"].lower():
                    continue
                n_checked += 1
                tgt = b["tgt"]
                if "[!UNTRANSLATED" in tgt:
                    continue
                if zh not in tgt:
                    bad.append("术语未执行 [%s] %s: 应含 '%s'" % (en, b["id"], zh))
                for v in variants:
                    if v and v != zh and v in tgt:
                        bad.append("禁用变体 [%s] %s: '%s'" % (en, b["id"], v))
        add("C5", "terminology_locked", True, not bad,
            "; ".join(bad[:8]) if bad else "locked=%d occurrences=%d" % (len(locked), n_checked))
    else:
        add("C5", "terminology_locked", False, True, "无 locked 术语或无译文（跳过）")

    # C6 术语表自洽
    if glossary:
        bad = []
        zh_map = {}
        for g in glossary:
            if (g.get("status") or "").lower() != "locked":
                continue
            en, zh = g["term_en"], g.get("term_zh") or ""
            if not zh:
                bad.append("locked 缺译名:%s" % en)
            variants = [v.strip() for v in (g.get("variant") or "").split(";") if v.strip()]
            if zh and zh in variants:
                bad.append("variant 含锁定译名:%s" % en)
            if zh:
                zh_map.setdefault(zh, set()).add(en.lower())
        for zh, ens in zh_map.items():
            if len(ens) > 1:
                bad.append("不同术语共用译名 '%s': %s" % (zh, sorted(ens)))
        add("C6", "glossary_sane", True, not bad, "; ".join(bad[:6]) or "terms=%d" % len(glossary))
    else:
        add("C6", "glossary_sane", False, True, "无术语表（跳过）")

    # C7 占位符
    bad = []
    leftover = 0
    for b in bl:
        for ph in PH_RE.findall(b["tgt"]):
            leftover += 1
            bad.append("占位符残留 %s: %s" % (b["id"], ph))
    if protected_doc:
        pmap = protected_doc.get("placeholders") or {}
        for b in bl:
            u = next((x for x in (protected_doc.get("units") or []) if x["unit_id"] == b["id"]), None)
            if not u:
                continue
            for ph in (u.get("placeholders") or []):
                orig = (pmap.get(ph) or {}).get("orig", "")
                if orig and orig not in b["tgt"] and "[!UNTRANSLATED" not in b["tgt"]:
                    bad.append("占位符未回填 %s: %s→%s" % (b["id"], ph, orig))
    add("C7", "placeholders_clean", True, not bad, "; ".join(bad[:8]) if bad else "leftover=0")

    # C8 数字
    bad = []
    total_num = 0
    for b in bl:
        if "[!UNTRANSLATED" in b["tgt"]:
            continue
        tn = b["tgt"].replace(",", "").replace("，", "").replace("−", "-")
        for n in NUM_RE.findall(b["src"]):
            total_num += 1
            nn = n.replace(",", "").replace("−", "-")
            if nn not in tn:
                bad.append("数字缺失 %s: %s" % (b["id"], n))
    add("C8", "numbers_units", True, not bad,
        "; ".join(bad[:8]) if bad else "numbers=%d all_preserved" % total_num)

    # C9 引用
    bad = []
    total_c = 0
    for b in bl:
        if "[!UNTRANSLATED" in b["tgt"]:
            continue
        for c in CITE_RE.findall(b["src"]):
            total_c += 1
            if norm_ws(c) not in norm_ws(b["tgt"]):
                bad.append("引用缺失 %s: %s" % (b["id"], c))
    add("C9", "citations_preserved", True, not bad,
        "; ".join(bad[:8]) if bad else "citations=%d all_preserved" % total_c)

    # C10 否定/限定
    bad = []
    neg_n = lim_n = 0
    for b in bl:
        if "[!UNTRANSLATED" in b["tgt"]:
            continue
        sn = len(NEG_SRC_RE.findall(b["src"]))
        if sn:
            neg_n += sn
            if not NEG_TGT_RE.search(b["tgt"]):
                bad.append("否定丢失 %s: src=%d 处否定，TGT 无否定词" % (b["id"], sn))
        sl = len(LIM_SRC_RE.findall(b["src"]))
        if sl:
            lim_n += sl
            if not LIM_TGT_RE.search(b["tgt"]):
                bad.append("限定丢失 %s: src=%d 处限定词，TGT 无对应词" % (b["id"], sl))
    add("C10", "negation_limits", True, not bad,
        "; ".join(bad[:8]) if bad else "neg=%d lim=%d preserved" % (neg_n, lim_n))

    # C11 标记登记
    unc_text = json.dumps(res.get("uncertainty") or [], ensure_ascii=False)
    bad = []
    n_flags = 0
    for b in bl:
        tags = [t for t in ("[!UNCLEAR", "[!UNTRANSLATED", "[指代") if t in b["tgt"]]
        if tags:
            n_flags += 1
            if b["id"] not in unc_text:
                bad.append("%s 含 %s 未登记到 uncertainty" % (b["id"], ",".join(tags)))
    add("C11", "flags_registered", True, not bad,
        "; ".join(bad[:8]) if bad else "flagged_units=%d all registered" % n_flags)

    # C12 stats
    bad = []
    st = res.get("stats") if isinstance(res.get("stats"), dict) else {}
    n_bl = len(bl)
    n_keep = sum(1 for b in bl if kinds.get(b["id"]) in KEEP_KINDS)
    n_trans = sum(1 for b in bl if kinds.get(b["id"]) not in KEEP_KINDS
                  and b["tgt"] and not b["tgt"].startswith("[!UNTRANSLATED"))
    n_flag = sum(1 for b in bl if "[!" in b["tgt"])
    exp = {"total_units": n_bl, "translated_units": n_trans, "flagged_units": n_flag}
    for k, v in exp.items():
        if st.get(k) != v:
            bad.append("stats.%s=%r != 复算 %d" % (k, st.get(k), v))
    if glossary:
        nl = sum(1 for g in glossary if (g.get("status") or "").lower() == "locked")
        if st.get("glossary_locked_terms") not in (nl, None):
            bad.append("stats.glossary_locked_terms=%r != %d" % (st.get("glossary_locked_terms"), nl))
    add("C12", "stats_consistent", True, not bad, "; ".join(bad[:6]) or "stats=%s" % json.dumps(exp, ensure_ascii=False))

    # C13 状态自洽
    status = res.get("status")
    ok = status in ALLOWED_STATUS
    det = "status=%s" % status
    has_untrans = any(("[!UNTRANSLATED" in b["tgt"]) or not b["tgt"] for b in bl)
    if ok and status == "success" and has_untrans:
        ok = False; det += " 但有未译单元（应为 partial）"
    add("C13", "status_self_consistent", True, ok, det)

    # C14 产物齐备与结构
    bad = []
    files = {}
    if out_dir:
        for fn in ("bilingual.md", "glossary.csv", "verification.md"):
            p = os.path.join(out_dir, fn)
            sz = os.path.getsize(p) if os.path.isfile(p) else -1
            files[fn] = sz
            if sz <= 0:
                bad.append("%s 不存在或为空" % fn)
    for k, t in (("uncertainty", list), ("change_log", list), ("outputs", dict), ("source_info", dict)):
        if not isinstance(res.get(k), t):
            bad.append("%s 类型应为 %s" % (k, t.__name__))
    add("C14", "outputs_present", True, not bad, "; ".join(bad[:6]) or "files=%s" % files)

    # ---------------- 汇总 ----------------
    self_check = []
    problems = []
    applied_n = 0
    for r in reasons:
        applied = r["applied"] and (r["id"] not in disabled)
        self_check.append({"id": r["id"], "item": r["name"], "applied": applied,
                           "match": r["passed"] if applied else True,
                           "template_value": r["detail"]})
        if applied:
            applied_n += 1
            if not r["passed"]:
                problems.append("[%s] %s: %s" % (r["id"], r["name"], r["detail"]))
    verdict = "FAIL" if problems else "PASS"
    if verdict == "FAIL" and status == "success":
        problems.append("[C13] status_self_consistent: 校验 FAIL 但 status=success（应降为 partial）")
        for s in self_check:
            if s["id"] == "C13":
                s["match"] = False; s["template_value"] += " (FAIL 与 success 冲突)"
    # verification 布尔与复算一致
    ver = res.get("verification") if isinstance(res.get("verification"), dict) else {}
    m = {s["id"]: (s["match"] if s["applied"] else None) for s in self_check}
    mism = []
    if ver.get("alignment_passed") is not None and m.get("C3") is not None:
        if bool(ver.get("alignment_passed")) != bool(m.get("C3") and m.get("C4")):
            mism.append("alignment_passed")
    if ver.get("terminology_consistency_passed") is not None and m.get("C5") is not None:
        if bool(ver.get("terminology_consistency_passed")) != bool(m.get("C5")):
            mism.append("terminology_consistency_passed")
    if ver.get("number_unit_check_passed") is not None and m.get("C8") is not None:
        if bool(ver.get("number_unit_check_passed")) != bool(m.get("C8")):
            mism.append("number_unit_check_passed")
    if ver.get("placeholder_leftover_count") is not None and m.get("C7") is not None:
        computed_left = leftover
        if int(ver.get("placeholder_leftover_count") or 0) != computed_left:
            mism.append("placeholder_leftover_count")
    if mism and "C13" not in disabled:
        problems.append("[C13] verification 字段与复算不一致: %s" % mism)
        for s in self_check:
            if s["id"] == "C13":
                s["match"] = False; s["template_value"] += " verification_mismatch=%s" % mism
    verdict = "FAIL" if problems else "PASS"

    failed_ids = set(s["id"] for s in self_check if s["applied"] and not s["match"])
    gates = {
        "contract": not (failed_ids & {"C1", "C2", "C14"}),
        "segmentation": not (failed_ids & {"C3", "C4"}),
        "terminology": not (failed_ids & {"C5", "C6"}),
        "placeholders": not (failed_ids & {"C7"}),
        "fidelity": not (failed_ids & {"C8", "C9", "C10"}),
        "honesty": not (failed_ids & {"C11", "C12", "C13"}),
    }
    return {"verdict": verdict, "problems": problems, "self_check": self_check,
            "disabled_checks": disabled, "ablate": ablate, "gates": gates,
            "unbacked_numbers": [], "n_checks": len(self_check), "n_applied": applied_n,
            "leftover_placeholders": leftover}


def render_verification_md(out):
    lines = ["# 译文核验报告（verify_check v2）", "",
             "- validator_verdict: **%s**" % out["verdict"],
             "- 检查项：%d 项，生效 %d 项" % (out["n_checks"], out["n_applied"]),
             "- ablate: %s" % out["ablate"], "",
             "## 逐项结果", "", "| 编号 | 检查项 | 生效 | 通过 | 明细 |", "|---|---|---|---|---|"]
    for s in out["self_check"]:
        lines.append("| %s | %s | %s | %s | %s |" % (s["id"], s["item"], s["applied"], s["match"],
                                                    str(s["template_value"]).replace("|", "\\|")))
    lines += ["", "## 问题清单（人工确认清单）", ""]
    if out["problems"]:
        lines += ["- " + p for p in out["problems"]]
    else:
        lines += ["（无）"]
    lines += ["", "## gates", "", "```json", json.dumps(out["gates"], ensure_ascii=False), "```", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--units", default="/app/work/units.json")
    ap.add_argument("--bilingual", default="/app/output/bilingual.md")
    ap.add_argument("--glossary", default="/app/output/glossary.csv")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--protected", default="/app/work/units_protected.json")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default=None)
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--ablate", default="none")
    args = ap.parse_args()

    def load(p):
        if p and os.path.isfile(p):
            try:
                return json.load(open(p, encoding="utf-8"))
            except Exception:
                return {}
        return {}

    res = load(args.result)
    units_doc = load(args.units)
    case = load(args.case)
    protected = load(args.protected) or None
    if isinstance(protected, dict) and not protected.get("placeholders"):
        mp = load(os.path.join(os.path.dirname(args.units) or ".", "protect_map.json"))
        if mp.get("placeholders"):
            protected = dict(protected)
            protected["placeholders"] = mp["placeholders"]
    glossary = load_glossary(args.glossary)
    bl_text = open(args.bilingual, encoding="utf-8").read() if os.path.isfile(args.bilingual) else ""

    out = analyze(res, units_doc, bl_text, glossary, case=case, out_dir=args.out_dir,
                  ablate=args.ablate, protected_doc=protected)
    try:
        os.makedirs(args.out_dir, exist_ok=True)
        with open(os.path.join(args.out_dir, "verification.md"), "w", encoding="utf-8") as f:
            f.write(render_verification_md(out))
    except Exception:
        pass
    out = analyze(res, units_doc, bl_text, glossary, case=case, out_dir=args.out_dir,
                  ablate=args.ablate, protected_doc=protected)
    # emit 后 verification 字段被同步，重新复算一次以保持 verdict 与字段一致
    if args.emit_into and res:
        try:
            r2 = load(args.result) or res
            out2 = analyze(r2, units_doc, bl_text, glossary, case=case, out_dir=args.out_dir,
                           ablate=args.ablate, protected_doc=protected)
            if out2.get("verdict") != out.get("verdict") or out2.get("problems") != out.get("problems"):
                out = out2
                try:
                    with open(os.path.join(args.out_dir, "verification.md"), "w", encoding="utf-8") as f:
                        f.write(render_verification_md(out))
                except Exception:
                    pass
        except Exception:
            pass

    report = dict(out)
    report["validator_verdict"] = out["verdict"]
    rp = args.out or os.path.join(args.out_dir, "verify_check.json")
    try:
        json.dump(report, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass

    if args.emit_into and res:
        try:
            r = load(args.result) or res
            r["validator_verdict"] = out["verdict"]
            r["self_check"] = [{"id": s["id"], "item": s["item"], "applied": s["applied"],
                                "match": s["match"], "template_value": s["template_value"]}
                               for s in out["self_check"]]
            r["gates"] = out["gates"]
            ver = r.get("verification") if isinstance(r.get("verification"), dict) else {}
            ver["issues"] = [p for p in out["problems"]]
            sm = {s["id"]: (s["match"] if s["applied"] else None) for s in out["self_check"]}
            if sm.get("C3") is not None:
                ver["alignment_passed"] = bool(sm.get("C3") and sm.get("C4"))
            if sm.get("C5") is not None:
                ver["terminology_consistency_passed"] = bool(sm.get("C5"))
            if sm.get("C8") is not None:
                ver["number_unit_check_passed"] = bool(sm.get("C8"))
            ver["placeholder_leftover_count"] = out["leftover_placeholders"]
            cl = r.get("change_log")
            if not isinstance(cl, list):
                cl = []
            note = "verify_check v2 ablate=%s verdict=%s applied=%d/%d" % (
                args.ablate, out["verdict"], out["n_applied"], out["n_checks"])
            if not any(isinstance(x, dict) and x.get("detail") == note for x in cl):
                cl.append({"step": "verify_check", "action": "audit", "detail": note})
            r["change_log"] = cl
            st = r.get("stats") if isinstance(r.get("stats"), dict) else {}
            st["verification_rounds"] = sum(1 for x in cl if isinstance(x, dict) and x.get("step") == "verify_check")
            r["stats"] = st
            r["verification"] = ver
            json.dump(r, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            print("[verify_check] emit failed: %s" % e)

    print(json.dumps({"validator_verdict": out["verdict"], "problems": len(out["problems"]),
                      "applied": out["n_applied"], "total": out["n_checks"],
                      "gates": out["gates"], "problems_detail": out["problems"][:8]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
