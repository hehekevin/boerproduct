#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — 检索完整性校验器（patent-search-verify v2）。

七项机械可复算校验 + 四键自检证据（self_check / gates / unbacked_numbers /
validator_verdict）。核心入口 analyze(res, case, src_pool, ablate, case_state)
是**纯函数**（不写盘、不改输入），供 main() 与 gain_probe.py 复用：

  - ablate="none"：全部七项开启（正常交付自检）
  - ablate="all" ：关闭领域机检（2-7），仅保留结构/枚举检查（增益对照退化臂）

七项检查：
  1. contract_fields        契约字段：output_contract 全字段存在于 result.json 顶层
  2. number_consistency     号码一致性：items[].norm_number == normalize(raw_number)
  3. family_recompute       族归并复算：family_groups 与族键归并一致（幽灵族/同键拆组/无键误并）
  4. topic_match_consistency 主题命中一致：topic_match.hit_items 与 items[].criteria_hit/tech_points 一致
  5. evidence_backing       证据回证：keep 条目 evidence quote 逐字在材料原文（case.json + /input 文本）
  6. registry_completeness  登记完备：keep 专利 legal_status(source/query_date) + source 授权分级
  7. screening_recompute    排序复算：screening.ordered_ids == relevance 层级→confidence→item_id

回证池 src_pool 由 case.json 全字段文本 + --input-root 下所有可读文本文件内容
拼接而成；quote 与号码在其中任一处逐字命中即算回证成功（不依据标签假设内容）。

退出码恒 0，判据写在 report["verdict"] / validator_verdict。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

TIER = {"direct": 0, "indirect": 1, "irrelevant": 2}
CONF = {"high": 0, "medium": 1, "low": 2}
LABEL = {"keep": 0, "pending": 1, "exclude": 2}

# 领域机检项（ablate="all" 时关闭，增益对照的退化臂）
DOMAIN_CHECKS = ("number_consistency", "family_recompute", "topic_match_consistency",
                 "evidence_backing", "registry_completeness", "screening_recompute")


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def norm(s):
    return re.sub(r"\s+", "", str(s or ""))


def normalize_number(raw):
    """号码规范化（与 norm_family.normalize_number 同口径，独立实现以做交叉复算）。"""
    if raw is None or not str(raw).strip():
        return None
    s = re.sub(r"[\s,./\-_()]", "", str(raw)).upper()
    if not re.fullmatch(r"[0-9A-Z]+", s):
        return None
    if not re.match(r"^[A-Z]{2}", s):
        return None
    if sum(ch.isdigit() for ch in s) < 6:
        return None
    return s


def _walk_strs(o, acc):
    if isinstance(o, dict):
        for v in o.values():
            _walk_strs(v, acc)
    elif isinstance(o, list):
        for v in o:
            _walk_strs(v, acc)
    elif isinstance(o, str):
        if len(o.strip()) >= 4:
            acc.append(o)


def case_text(case):
    buf = []
    _walk_strs(case, buf)
    return norm("".join(buf))


TEXT_EXT = {".txt", ".md", ".json", ".csv", ".tsv", ".tex", ".bib", ".yaml", ".yml", ".xml", ".html"}


def material_pool(input_root):
    """扫描 /input 下可读文本文件，拼接为回证池（材料原文，不依据标签假设）。"""
    chunks = []
    try:
        if not input_root or not os.path.isdir(input_root):
            return ""
        for dirpath, _dirs, files in os.walk(input_root):
            for fn in sorted(files):
                if os.path.splitext(fn)[1].lower() not in TEXT_EXT:
                    continue
                p = os.path.join(dirpath, fn)
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        chunks.append(f.read())
                except Exception:
                    continue
    except Exception:
        pass
    return norm("".join(chunks))


def family_key(item):
    keys = []
    for p in (item.get("priority_numbers") or []):
        n = normalize_number(p)
        if n:
            keys.append(n)
    if keys:
        return min(keys), "priority"
    if item.get("application_number"):
        n = normalize_number(item["application_number"])
        if n:
            return n, "application"
    return None, None


def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        return []
    if isinstance(oc, dict):
        for k in ("fields", "required_fields", "result"):
            if isinstance(oc.get(k), list):
                return [str(x) for x in oc[k]]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def make_item(iid, name, applied, match, detail=None):
    e = {"item": name, "applied": bool(applied), "match": match}
    if detail is not None:
        e["detail"] = detail
    return e


def analyze(res, case, src_pool, ablate="none", case_state="enforced"):
    """纯函数复算校验。返回 report dict（verdict / problems / self_check / gates /
    unbacked_numbers / disabled_checks / ablate），不改输入、不写盘。"""
    disabled = []
    problems = []
    self_check = []

    def check(name, applied, match, detail=None):
        self_check.append(make_item("", name, applied, match, detail))

    result = res.get("result", {}) if isinstance(res, dict) else {}
    items = [it for it in (result.get("items") or []) if isinstance(it, dict)]
    src = src_pool or ""

    # 1. 契约字段（结构检查，ablate 不关闭）
    fields = contract_fields(case or {})
    missing_fields = [f for f in fields if f not in res]
    check("contract_fields", True, not missing_fields,
          "缺字段=%s" % missing_fields if missing_fields else "全字段齐")
    for f in missing_fields:
        problems.append("缺 output_contract 字段: %s" % f)

    on = (ablate != "all")

    # 2. 号码一致性
    if on:
        applied = True
        bad = []
        for it in items:
            iid = str(it.get("item_id"))
            expected = normalize_number(it.get("raw_number"))
            got = it.get("norm_number")
            if expected is not None and got != expected:
                bad.append("%s=%s(!=%s)" % (iid, got, expected))
        for b in bad:
            problems.append("norm_number 与 normalize(raw) 不一致: %s" % b)
        check("number_consistency", True, not bad, "不一致=%d" % len(bad))
    else:
        disabled.append("number_consistency")
        check("number_consistency", False, None, "ablate 关闭")

    # 3. 族归并复算
    if on:
        applied = True
        fam_bad = []
        declared_fams = result.get("family_groups") or []
        expected_map = {}
        for it in items:
            iid = str(it.get("item_id"))
            key, _kind = family_key(it)
            if key:
                fid = "F-" + key[:14]
                expected_map.setdefault(fid, set()).add(iid)
        got_map = {}
        for g in declared_fams:
            if not isinstance(g, dict):
                continue
            fid = str(g.get("family_id"))
            for m in (g.get("member_ids") or []):
                got_map.setdefault(str(m), set()).add(fid)
        for fid, members in expected_map.items():
            for m in members:
                if fid not in got_map.get(m, set()):
                    fam_bad.append("%s 应在族 %s" % (m, fid))
        valid_ids = {str(it.get("item_id")) for it in items}
        for g in declared_fams:
            if not isinstance(g, dict):
                continue
            for m in (g.get("member_ids") or []):
                if str(m) not in valid_ids:
                    fam_bad.append("幽灵族成员 %s" % m)
        # 同键拆组：同一 family_id 却不在同一族组（按下标成组检查）
        seen_fid_members = {}
        for g in declared_fams:
            fid = str(g.get("family_id"))
            if fid in seen_fid_members and seen_fid_members[fid] != sorted(str(x) for x in g.get("member_ids") or []):
                fam_bad.append("族键 %s 被拆成多组" % fid)
            seen_fid_members[fid] = sorted(str(x) for x in g.get("member_ids") or [])
        for b in fam_bad:
            problems.append("族归并错误: %s" % b)
        check("family_recompute", True, not fam_bad, "错误=%d" % len(fam_bad))
    else:
        disabled.append("family_recompute")
        check("family_recompute", False, None, "ablate 关闭")

    # 4. 主题命中一致
    if on:
        applied = True
        tm_bad = []
        tm = result.get("topic_match") or {}
        hit_set = set(tm.get("hit_items") or [])
        for it in items:
            iid = str(it.get("item_id"))
            has_hit = bool(it.get("tech_points")) or bool(it.get("criteria_hit"))
            if iid in hit_set and not has_hit:
                tm_bad.append(iid)
        for b in tm_bad:
            problems.append("%s 在 topic_match.hit_items 但无 tech_points/criteria_hit" % b)
        check("topic_match_consistency", True, not tm_bad, "不一致=%d" % len(tm_bad))
    else:
        disabled.append("topic_match_consistency")
        check("topic_match_consistency", False, None, "ablate 关闭")

    # 5. 证据回证（keep 条目 evidence quote 逐字在材料原文）
    if on:
        applied = True
        ev_bad = []
        for it in items:
            iid = str(it.get("item_id"))
            if it.get("label") != "keep":
                continue
            evs = it.get("evidence") or it.get("evidence_quotes") or []
            if not evs:
                ev_bad.append("%s keep 但无 evidence" % iid)
                continue
            for ev in evs:
                q = norm(ev.get("quote") if isinstance(ev, dict) else ev)
                if not (q and len(q) >= 6 and q in src):
                    ev_bad.append("%s quote 回证失败" % iid)
        for b in ev_bad:
            problems.append("证据回证: %s" % b)
        check("evidence_backing", True, not ev_bad, "回证失败=%d" % len(ev_bad))
    else:
        disabled.append("evidence_backing")
        check("evidence_backing", False, None, "ablate 关闭")

    # 6. 登记完备（keep 专利 legal_status + source 授权分级）
    if on:
        applied = True
        reg_bad = []
        sources = result.get("sources") or []
        source_ids = {str(s.get("source_id") or s.get("id")) for s in sources if isinstance(s, dict)}
        for it in items:
            iid = str(it.get("item_id"))
            if it.get("label") != "keep" or it.get("kind") != "patent":
                continue
            ls = it.get("legal_status") or {}
            if not ls.get("status"):
                reg_bad.append("%s 缺 legal_status.status" % iid)
            src_id = str(ls.get("source") or "")
            if src_id and src_id not in source_ids:
                reg_bad.append("%s legal_status.source(%s) 未登记" % (iid, src_id))
            if not ls.get("query_date"):
                reg_bad.append("%s 缺 query_date" % iid)
        for b in reg_bad:
            problems.append("登记完备: %s" % b)
        check("registry_completeness", True, not reg_bad, "缺项=%d" % len(reg_bad))
    else:
        disabled.append("registry_completeness")
        check("registry_completeness", False, None, "ablate 关闭")

    # 7. 排序复算
    if on:
        applied = True
        order_bad = False
        declared_order = (result.get("screening") or {}).get("ordered_ids") or []
        if declared_order and items:
            scored = [(str(it.get("item_id")), LABEL.get(it.get("label"), 3),
                       TIER.get(it.get("relevance"), 3), CONF.get(it.get("confidence"), 3))
                      for it in items if it.get("relevance") is not None]
            expected_order = [t[0] for t in sorted(scored, key=lambda t: (t[1], t[2], t[3], t[0]))]
            order_bad = declared_order != expected_order
        if order_bad:
            problems.append("screening 排序与机械复算不一致")
        check("screening_recompute", True, not order_bad, "复算" if not order_bad else "不一致")
    else:
        disabled.append("screening_recompute")
        check("screening_recompute", False, None, "ablate 关闭")

    # 8. 来源范围诚实（v3 新增，始终开启，不随 ablate 关闭）
    scope_bad = []
    ssn = str(result.get("source_scope_note") or "").strip()
    if len(ssn) < 8:
        scope_bad.append("缺 result.source_scope_note（须写明语料边界：有限语料/官方法律状态是否已核验/同族链接是否穷尽/OCR 边界）")
    families = [g for g in (result.get("family_groups") or []) if isinstance(g, dict)]
    if families:
        if not str(result.get("family_scope_note") or "").strip():
            scope_bad.append("有 family_groups 但缺 result.family_scope_note（须写明：observed links 不是穷尽同族、也不等于权利要求范围相同）")
        for g in families:
            if not str(g.get("scope") or "").strip():
                scope_bad.append("family_groups[%s] 缺 scope 口径" % g.get("family_id"))
    srcs = {str(s.get("source_id") or s.get("id")): s for s in (result.get("sources") or []) if isinstance(s, dict)}
    CLAIM_WORDS = ("active", "in force", "granted", "valid", "有效", "授权有效", "维持")
    QUALIFIERS = ("快照", "snapshot", "转述", "unknown", "未知", "unverified", "未核验")
    for it in items:
        if it.get("kind") != "patent" or it.get("label") != "keep":
            continue
        iid = str(it.get("item_id"))
        ls = it.get("legal_status") if isinstance(it.get("legal_status"), dict) else {}
        st = str(ls.get("status") or "").strip()
        low = st.lower()
        if any(w in low for w in CLAIM_WORDS):
            qualified = any(q in low for q in QUALIFIERS)
            src = srcs.get(str(ls.get("source") or ""), {})
            official = ls.get("official_current") is True and str(src.get("boundary") or "") == "green"
            if not qualified and not official:
                scope_bad.append("%s legal_status.status=%r 声称当前有效/授权，但既无快照/未知限定语也无官方绿级来源佐证" % (iid, st))
        if not str(ls.get("lag_note") or "").strip():
            scope_bad.append("%s legal_status 缺 lag_note（须说明状态滞后/官方实时状态是否未知）" % iid)
    ctext = case_text(case or {}).lower()
    if "ocr" in ctext and not str(result.get("ocr_boundary_note") or "").strip():
        scope_bad.append("材料含 OCR 文本（case 提到 OCR）但缺 result.ocr_boundary_note（须写明哪些摘录来自 OCR 合并文本、非官方文本层）")
    for b in scope_bad:
        problems.append("来源范围诚实: %s" % b)
    check("source_scope_honesty", True, not scope_bad, "违规=%d" % len(scope_bad))

    # 号码回证：keep 专利的 raw_number 必须能在材料原文定位（号码"凭空出现"检查）
    unbacked_numbers = []
    for it in items:
        iid = str(it.get("item_id"))
        if it.get("label") == "keep" and it.get("kind") == "patent":
            raw = norm(it.get("raw_number"))
            if raw and raw not in src:
                unbacked_numbers.append({"item_id": iid, "raw_number": it.get("raw_number")})
            nn = norm(it.get("norm_number"))
            if nn and nn not in src and raw not in src:
                unbacked_numbers.append({"item_id": iid, "norm_number": it.get("norm_number"),
                                         "note": "号码不在材料原文"})

    gates = [
        {"name": "case_contract", "state": case_state,
         "note": "case.json 未被注入则由主控置 skipped_not_provided"},
        {"name": "material_pool", "state": "enforced" if src else "not_found",
         "note": "回证池为空则 quote/号码回证无法落实"},
    ]

    verdict = "PASS" if not problems else "FAIL"
    return {
        "verdict": verdict,
        "problems": problems,
        "ablate": ablate,
        "disabled_checks": disabled,
        "self_check": self_check,
        "gates": gates,
        "unbacked_numbers": unbacked_numbers,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--ablate", default="none", choices=["none", "all"])
    ap.add_argument("--out", default="/app/work/verify_check.json")
    ap.add_argument("--emit-into", action="store_true")
    args = ap.parse_args()

    try:
        res = load(args.result)
        case = load(args.case)
        if not isinstance(res, dict):
            report = {"validator_verdict": "FAIL", "problems": ["result.json 不可解析"]}
        else:
            pool = case_text(case or {}) + material_pool(args.input_root)
            cs = "enforced" if isinstance(case, dict) else "skipped_not_provided"
            report = analyze(res, case, pool, ablate=args.ablate, case_state=cs)
            report["validator_verdict"] = report["verdict"]
    except Exception as e:
        report = {"validator_verdict": "FAIL", "problems": ["verify 异常: %s" % e]}

    try:
        outdir = os.path.dirname(args.out)
        if outdir:
            os.makedirs(outdir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        if args.emit_into:
            cur = load(args.result) or {}
            cur["validator_verdict"] = report.get("validator_verdict")
            cur["self_check"] = report.get("self_check") or cur.get("self_check") or []
            cur["gates"] = report.get("gates") or cur.get("gates") or []
            cur["unbacked_numbers"] = report.get("unbacked_numbers") or []
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()