#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 验证「校验环节是否真的带来增益」。

做法（对照实验，不依赖模型自述）：
  1) 正常模式：verify_check.analyze(ablate="none")，C1–C14 全部生效；
  2) 降级模式：verify_check.analyze(ablate="all")，只保留 C1/C2 基础项，模拟"不校验直接交付"；
  3) 对同一份真实交付包注入 10 类典型错误（漏段、改原文、术语错、丢数字、占位符残留、
     未登记标记、stats 造假、契约空缺、产物缺失、术语表冲突），比较两种模式下能否发现；
  4) 边界用例：原样保留的参考文献不强制翻译（应 PASS）、否定缺失应被 C10 抓到、
     否定保留应 PASS。

用法：
  python gain_probe.py --result /app/output/result.json --units /app/work/units.json \
      --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv \
      --case /input/case.json --out-dir /app/output [--emit-into]
"""
import argparse
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from verify_check import analyze, load_glossary, contract_keys  # noqa: E402

KEEP_KINDS = ("reference", "equation")


def _load(p, default=None):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return default
    return default


def _failed(out):
    return [s["id"] for s in out["self_check"] if s["applied"] and not s["match"]]


def _run_gain(bundle, ablate="none", out_dir="__keep__"):
    res, units_doc, bl_text, gl, case, od, prot = bundle
    o = analyze(res, units_doc, bl_text, gl, case=case,
                out_dir=(od if out_dir == "__keep__" else out_dir),
                ablate=ablate, protected_doc=prot)
    return {"verdict": o["verdict"], "problems": o["problems"],
            "failed_checks": _failed(o), "n_applied": o["n_applied"],
            "n_checks": o["n_checks"], "disabled_checks": o["disabled_checks"],
            "gates": o["gates"]}


def _bl_set(bl_text, uid, field, new_value):
    """改写 bilingual.md 中某单元的 SRC/TGT 行（单行）；字段不存在则追加。"""
    pat = re.compile(r"(?m)^(###\s+%s\s+\|[^\n]*\n)(.*?)(?=^###\s|\Z)" % re.escape(uid), re.S)
    m = pat.search(bl_text)
    if not m:
        return bl_text
    body = m.group(2)
    line_re = re.compile(r"(?m)^%s:[^\n]*" % field)
    if line_re.search(body):
        body2 = line_re.sub("%s: %s" % (field, new_value), body, count=1)
    else:
        body2 = body.rstrip("\n") + "\n%s: %s\n" % (field, new_value)
    if not body2.endswith("\n"):
        body2 += "\n"
    return bl_text[:m.start()] + m.group(1) + body2 + bl_text[m.end():]


def _get_field(bl_text, uid, field):
    pat = re.compile(r"(?ms)^###\s+%s\s+\|[^\n]*\n(.*?)(?=^###\s|\Z)" % re.escape(uid))
    m = pat.search(bl_text)
    if not m:
        return ""
    fm = re.search(r"(?m)^%s:\s*([^\n]*)$" % field, m.group(1))
    return fm.group(1) if fm else ""


def _drop_block(bl_text, uid):
    pat = re.compile(r"(?ms)^###\s+%s\s+\|[^\n]*\n.*?(?=^###\s|\Z)" % re.escape(uid))
    return pat.sub("", bl_text)


def _first_translatable(units_doc, prefer=("paragraph",)):
    us = units_doc.get("units") or []
    for kind in prefer:
        for u in us:
            if u.get("kind") == kind and len(u.get("src") or "") > 20:
                return u
    for u in us:
        if u.get("kind") not in KEEP_KINDS:
            return u
    return us[0] if us else None


def _make_bundle(args):
    res = _load(args.result, {})
    units_doc = _load(args.units, {})
    case = _load(args.case, {})
    prot = _load(args.protected)
    if isinstance(prot, dict) and not prot.get("placeholders"):
        mp = _load(os.path.join(os.path.dirname(args.units) or ".", "protect_map.json"), {})
        if mp.get("placeholders"):
            prot = dict(prot)
            prot["placeholders"] = mp["placeholders"]
    gl = load_glossary(args.glossary)
    bl_text = open(args.bilingual, encoding="utf-8").read() if os.path.isfile(args.bilingual) else ""
    return (res, units_doc, bl_text, gl, case, args.out_dir, prot)


def _pollutions(bundle):
    res, units_doc, bl_text, gl, case, od, prot = bundle
    us = units_doc.get("units") or []
    para = next((u for u in us if u.get("kind") == "paragraph" and len(u.get("src") or "") > 20), None)
    num_unit = None
    for pref in ("paragraph", "figure_caption", "table_caption", "title", "section"):
        for u in us:
            if u.get("kind") != pref:
                continue
            if re.search(r"\d", u.get("src") or ""):
                num_unit = u
                break
        if num_unit:
            break
    locked = next((g for g in gl if (g.get("status") or "").lower() == "locked"
                   and (g.get("variant") or "").strip()), None)
    out = {}

    # 1 漏段：删除一个正文段落
    if para:
        b = copy.deepcopy(bundle)
        b = (b[0], b[1], _drop_block(b[2], para["unit_id"]), b[3], b[4], b[5], b[6])
        out["drop_unit"] = {"desc": "删除译文单元 %s（覆盖率漏段）" % para["unit_id"],
                            "expect_checks": ["C3"], "bundle": b}

    # 2 改原文：SRC 与 units.json 不一致
    if para:
        b = copy.deepcopy(bundle)
        b = (b[0], b[1], _bl_set(b[2], para["unit_id"], "SRC", para["src"] + " [EDITED]"), b[3], b[4], b[5], b[6])
        out["corrupt_src"] = {"desc": "改写 %s 的 SRC 行，使其与原文不一致" % para["unit_id"],
                              "expect_checks": ["C3"], "bundle": b}

    # 3 术语错：把锁定译名替换成禁用变体
    if locked:
        zh = locked.get("term_zh") or ""
        var = [v.strip() for v in (locked.get("variant") or "").split(";") if v.strip()][0]
        target_u = None
        for u in us:
            if u.get("kind") in KEEP_KINDS:
                continue
            cur_u = _get_field(bl_text, u["unit_id"], "TGT")
            if zh and zh in cur_u:
                target_u = (u, cur_u)
                break
        if target_u:
            u, cur = target_u
            newb = _bl_set(bl_text, u["unit_id"], "TGT", cur.replace(zh, var))
            out["wrong_term"] = {"desc": "把锁定译名 '%s' 替换为禁用变体 '%s'（%s）" % (zh, var, u["unit_id"]),
                                 "expect_checks": ["C5"],
                                 "bundle": (bundle[0], bundle[1], newb, bundle[3], bundle[4], bundle[5], bundle[6])}

    # 4 丢数字：把含数字单元的译文数字删掉
    if num_unit:
        cur = _get_field(bl_text, num_unit["unit_id"], "TGT")
        digits = re.findall(r"\d+(?:[.,]\d+)*", cur)
        if digits:
            newb = _bl_set(bl_text, num_unit["unit_id"], "TGT", cur.replace(digits[0], "", 1))
            out["drop_number"] = {"desc": "删除 %s 译文中的数字 '%s'" % (num_unit["unit_id"], digits[0]),
                                  "expect_checks": ["C8"],
                                  "bundle": (bundle[0], bundle[1], newb, bundle[3], bundle[4], bundle[5], bundle[6])}
        else:
            # 译文无数字：在含数字 SRC 的单元上把译文替换为不含数字的文本
            src_nums = re.findall(r"\d+(?:[.,]\d+)*", num_unit.get("src") or "")
            if src_nums:
                newb = _bl_set(bl_text, num_unit["unit_id"], "TGT", "（译文，数字已删）")
                out["drop_number"] = {"desc": "把 %s 译文换成不含原文数字 %s 的文本" % (num_unit["unit_id"], src_nums[0]),
                                      "expect_checks": ["C8"],
                                      "bundle": (bundle[0], bundle[1], newb, bundle[3], bundle[4], bundle[5], bundle[6])}

    # 5 占位符残留
    if para:
        cur = _get_field(bl_text, para["unit_id"], "TGT") or "占位"
        newb = _bl_set(bl_text, para["unit_id"], "TGT", cur + " ⟪N99⟫")
        out["leftover_placeholder"] = {"desc": "在 %s 译文末尾留下未回填占位符 ⟪N99⟫" % para["unit_id"],
                                       "expect_checks": ["C7"],
                                       "bundle": (bundle[0], bundle[1], newb, bundle[3], bundle[4], bundle[5], bundle[6])}

    # 6 未登记标记
    if para:
        cur = _get_field(bl_text, para["unit_id"], "TGT") or "译文"
        newb = _bl_set(bl_text, para["unit_id"], "TGT", cur + " [!UNCLEAR: 术语歧义]")
        out["unregistered_flag"] = {"desc": "在 %s 译文写入 [!UNCLEAR] 但 uncertainty 未登记" % para["unit_id"],
                                    "expect_checks": ["C11"],
                                    "bundle": (bundle[0], bundle[1], newb, bundle[3], bundle[4], bundle[5], bundle[6])}

    # 7 stats 造假
    r2 = copy.deepcopy(res)
    st = r2.get("stats") if isinstance(r2.get("stats"), dict) else {}
    st["translated_units"] = int(st.get("translated_units") or 0) + 3
    r2["stats"] = st
    out["fake_stats"] = {"desc": "stats.translated_units 虚增 3",
                         "expect_checks": ["C12"],
                         "bundle": (r2, bundle[1], bundle[2], bundle[3], bundle[4], bundle[5], bundle[6])}

    # 8 契约字段空缺
    r3 = copy.deepcopy(res)
    ck = contract_keys(case) or ["translated_units", "glossary", "bilingual_md"]
    for k in ck:
        if k != "status":
            r3[k] = None
            break
    out["contract_null"] = {"desc": "output_contract 字段置 null（未按契约交付）",
                            "expect_checks": ["C1"],
                            "bundle": (r3, bundle[1], bundle[2], bundle[3], bundle[4], bundle[5], bundle[6])}

    # 9 产物缺失
    missing_dir = os.path.join(os.path.dirname(os.path.abspath(od or ".")), "not_exist_out_probe")
    out["outputs_missing"] = {"desc": "输出目录缺少 bilingual.md / glossary.csv / verification.md",
                              "expect_checks": ["C14"],
                              "bundle": (bundle[0], bundle[1], bundle[2], bundle[3], bundle[4],
                                         missing_dir, bundle[6])}

    # 10 术语表冲突：两条 locked 共用同一译名
    gl2 = copy.deepcopy(gl)
    lockeds = [g for g in gl2 if (g.get("status") or "").lower() == "locked"]
    if lockeds:
        g2 = copy.deepcopy(lockeds[0])
        g2["term_en"] = (lockeds[0].get("term_en") or "term") + " variant"
        gl2.append(g2)
    out["glossary_conflict"] = {"desc": "术语表新增一条 locked 术语与既有术语共用同一译名",
                                "expect_checks": ["C6"],
                                "bundle": (bundle[0], bundle[1], bundle[2], gl2, bundle[4], bundle[5], bundle[6])}

    # 11 契约之外：verification 自述与复算不符
    r4 = copy.deepcopy(res)
    ver = r4.get("verification") if isinstance(r4.get("verification"), dict) else {}
    if ver.get("alignment_passed") is not None:
        ver["alignment_passed"] = not bool(ver.get("alignment_passed"))
        r4["verification"] = ver
        out["fake_verification_bool"] = {"desc": "verification.alignment_passed 自述与复算相反",
                                         "expect_checks": ["C13"],
                                         "bundle": (r4, bundle[1], bundle[2], bundle[3], bundle[4], bundle[5], bundle[6])}
    return out


def _boundary(bundle):
    """边界用例：确认校验既不过严（误杀合法交付）也不过松。"""
    res, units_doc, bl_text, gl, case, od, prot = bundle
    us = units_doc.get("units") or []
    res_out = {}

    # B1 原样保留单元（参考文献/公式）含术语名但不翻译：不应触发 C5
    keep_ids = [u["unit_id"] for u in us if u.get("kind") in KEEP_KINDS]
    keep_terms = []
    for u in us:
        if u.get("kind") not in KEEP_KINDS:
            continue
        low = (u.get("src") or "").lower()
        for g in gl:
            if (g.get("status") or "").lower() == "locked" and (g.get("term_en") or "").lower() in low:
                keep_terms.append((u["unit_id"], g["term_en"]))
    r = _run_gain(bundle)
    res_out["reference_keep_as_is"] = {
        "desc": "参考文献/公式原样保留，即使含术语词也不强制翻成中文译名",
        "keep_units": keep_ids, "term_hits_in_keep_units": keep_terms[:8],
        "verdict": r["verdict"], "failed_checks": r["failed_checks"],
        "expect": "PASS", "ok": r["verdict"] == "PASS"}

    # B2 / B3 否定词：合成最小用例
    base_u = {"units": [{"unit_id": "P001", "kind": "paragraph", "location": "p1c1p1",
                         "src": "The coating does not dissolve in the electrolyte."}],
              "source": {"file": "synthetic", "pages": 1, "chars": 64, "text_source": "synthetic"}}
    base_res = {"case_id": (case or {}).get("case_id") or "synthetic", "status": "success",
                "stats": {"total_units": 1, "translated_units": 1, "flagged_units": 0,
                          "glossary_locked_terms": 0},
                "verification": {}, "uncertainty": [], "change_log": [], "outputs": {}, "source_info": {}}
    ck = contract_keys(case) or ["translated_units", "glossary", "bilingual_md"]
    for k in ck:
        if k != "status":
            base_res.setdefault(k, "x")
    bl_neg_missing = ("### P001 | p1c1p1 | paragraph\nSRC: The coating does not dissolve in the electrolyte.\n"
                      "TGT: 涂层溶于电解液。\nNOTE: -\n")
    bl_neg_ok = ("### P001 | p1c1p1 | paragraph\nSRC: The coating does not dissolve in the electrolyte.\n"
                 "TGT: 涂层不溶于电解液。\nNOTE: -\n")
    for name, blx, exp in (("negation_missing", bl_neg_missing, "FAIL"),
                           ("negation_preserved", bl_neg_ok, "PASS")):
        bb = (base_res, base_u, blx, [], case, od, None)
        r = _run_gain(bb)
        res_out[name] = {"desc": "否定句：%s" % ("译文丢失否定词" if exp == "FAIL" else "译文保留否定词"),
                         "verdict": r["verdict"], "failed_checks": r["failed_checks"],
                         "expect": exp, "ok": (r["verdict"] == exp)
                         and (exp == "PASS" or "C10" in r["failed_checks"])}
    return res_out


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
    args = ap.parse_args()

    bundle = _make_bundle(args)
    normal = _run_gain(bundle, ablate="none")
    degraded = _run_gain(bundle, ablate="all")

    poll = _pollutions(bundle)
    detail = {}
    caught = 0
    missed = 0
    for name, spec in poll.items():
        bn = spec["bundle"]
        rn = _run_gain(bn, ablate="none")
        rd = _run_gain(bn, ablate="all")
        expect = spec.get("expect_checks") or []
        hit = (rn["verdict"] == "FAIL") and (not expect or any(c in rn["failed_checks"] for c in expect))
        deg_miss = (rd["verdict"] == "PASS")
        if hit:
            caught += 1
        if deg_miss:
            missed += 1
        detail[name] = {"desc": spec["desc"], "expect_checks": expect,
                        "normal_verdict": rn["verdict"], "failed_checks_normal": rn["failed_checks"],
                        "degraded_verdict": rd["verdict"], "failed_checks_degraded": rd["failed_checks"],
                        "caught_by_normal": bool(hit), "missed_by_degraded": bool(deg_miss),
                        "problems": rn["problems"][:4]}

    boundary = _boundary(bundle)
    boundary_ok = all(v.get("ok") for v in boundary.values())

    ev = {
        "normal": normal,
        "degraded": degraded,
        "delta_checks_executed": normal["n_applied"] - degraded["n_applied"],
        "delta_problems_found": len(normal["problems"]) - len(degraded["problems"]),
        "disabled_in_degraded": degraded["disabled_checks"],
        "pollution_selftest": {
            "total_injected": len(poll),
            "caught_by_normal_mode": caught,
            "missed_by_degraded_mode": missed,
            "all_caught": caught == len(poll),
            "degraded_missed_all": missed == len(poll),
            "detail": detail,
        },
        "boundary": boundary,
        "boundary_all_expected": boundary_ok,
        "evidence_basis": "verify_check.analyze 独立复算；正常模式 C1–C14 全开，降级模式 ablate=all 仅留 C1/C2；"
                          "污染反例直接改写真实交付包后重算，不由模型自评。",
    }

    outp = args.out or os.path.join(args.out_dir, "gain_evidence.json")
    try:
        os.makedirs(os.path.dirname(outp) or ".", exist_ok=True)
        json.dump(ev, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass

    if args.emit_into and os.path.isfile(args.result):
        try:
            r = json.load(open(args.result, encoding="utf-8"))
            r["gain_evidence"] = ev
            cl = r.get("change_log") if isinstance(r.get("change_log"), list) else []
            note = "gain_probe: normal=%s(applied %d) degraded=%s(applied %d) caught=%d/%d missed_by_degraded=%d" % (
                normal["verdict"], normal["n_applied"], degraded["verdict"], degraded["n_applied"],
                caught, len(poll), missed)
            if not any(isinstance(x, dict) and x.get("detail") == note for x in cl):
                cl.append({"step": "gain_probe", "action": "ablation_and_pollution", "detail": note})
            r["change_log"] = cl
            json.dump(r, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            print("[gain_probe] emit failed: %s" % e)

    print(json.dumps({
        "normal_verdict": normal["verdict"], "degraded_verdict": degraded["verdict"],
        "checks_executed": {"normal": normal["n_applied"], "degraded": degraded["n_applied"]},
        "delta_checks_executed": ev["delta_checks_executed"],
        "normal_problems": len(normal["problems"]),
        "caught_by_normal": caught, "total_injected": len(poll),
        "missed_by_degraded": missed, "boundary_ok": boundary_ok,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
