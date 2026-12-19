#!/usr/bin/env python3
"""verify_check.py — 检索覆盖率与遗漏分析闭环校验器（cov-gap-audit v2）。

四组独立复算，写 result 顶层 self_check / gates / unbacked_numbers / validator_verdict：
  A 分母与覆盖（C1–C4）：参考集是否冻结、items 与 reference_set 是否一一对应、
     hit/miss/included 计数与 coverage_rate 是否可用独立复算（分母=included，禁止以检索结果定义分母）；
  B 漏检归因（C5–C7）：每条 miss 是否恰一条登记、category 是否合法（other 须写 reason）、
     query_id 是否真实存在于查询清单、evidence / needed_action 是否非空；
  C 补检防呆（C8）：补检查询 id 是否冲突、query_string 是否与原查询实质相同（空转预警）、
     effective 是否与新增命中矛盾、post_coverage_rate 是否复算一致、残余遗漏是否有解释；
  D 证据与契约（C9–C13）：hit 条目是否有理由与证据定位、claims 引文是否回证到 result 文本、
     闭环复核是否完成、output_contract 字段是否齐全、verdict 是否与进度一致。

用法：
  python3 verify_check.py --result /app/output/result.json --case /input/case.json \
      [--out /app/work/verify_check.json] [--emit-into] [--ledger /app/work/coverage_ledger.json]
退出码恒 0；结论看 validator_verdict（PASS / FAIL）与 problems。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys

CATEGORIES = ("synonym_gap", "field_narrow", "time_window", "source_gap",
              "identifier_anomaly", "other")
CATEGORY_ALIAS = {"synonym_not_covered": "synonym_gap", "synonym": "synonym_gap",
                  "field_too_narrow": "field_narrow", "source_not_indexed": "source_gap",
                  "window": "time_window", "identifier": "identifier_anomaly"}
VERDICTS = ("covered_audited", "partially_audited", "not_audited", "cannot_verify")
STATUSES = ("answered", "partial", "insufficient_evidence", "input_error")
MATCHED_BY = ("identifier", "title", "manual")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def canon_cat(c):
    c = str(c or "").strip().lower()
    return CATEGORY_ALIAS.get(c, c)


def norm_q(q):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", str(q or "").lower())


def norm_text(t):
    return re.sub(r"\s+", " ", str(t or "")).strip().lower()


def query_ids(result, case):
    ids = set()
    for src in (result.get("queries") or [], (case or {}).get("queries") or []):
        for q in src:
            if isinstance(q, dict):
                for k in ("query_id", "qid", "id", "name"):
                    if q.get(k):
                        ids.add(str(q[k]))
                        break
    return ids


def analyze(res, case, ablate="none", case_state=None, ledger_state=None):
    """细粒度校验引擎（供 gain_probe 正常 vs 退化双跑对照）。

    返回 {"verdict","problems","self_check":[{item,applied,match}],"disabled_checks","ablate"}。
    ablate="all" 时关闭四组检查（denominator/attribution/supplement/evidence），
    仅保留结构类基础检查——退化结果只用于对照，不得用于交付自检。
    """
    disabled = {"denominator", "attribution", "supplement", "evidence"} if str(ablate) == "all" else set()
    sc, problems = [], []

    def put(item, applied, match, detail=""):
        sc.append({"item": item, "template_value": True, "applied": bool(applied), "match": bool(match)})
        if applied and not match and detail:
            problems.append("%s: %s" % (item, detail))

    res = res if isinstance(res, dict) else {}
    case = case if isinstance(case, dict) else {}
    result = res.get("result") if isinstance(res.get("result"), dict) else {}
    refset = result.get("reference_set") if isinstance(result.get("reference_set"), dict) else {}
    refs = [r for r in (refset.get("items") or []) if isinstance(r, dict)]
    items = [it for it in (result.get("items") or []) if isinstance(it, dict)]
    cov = result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
    reg = [r for r in (result.get("miss_registry") or []) if isinstance(r, dict)]
    supp = result.get("supplementary") if isinstance(result.get("supplementary"), dict) else {}
    claims = [c for c in (res.get("claims") or []) if isinstance(c, dict)]
    qids = query_ids(result, case)

    incl_n = sum(1 for it in items if it.get("ref_status") == "included")
    unav_n = sum(1 for it in items if it.get("ref_status") in ("unavailable", "retracted"))
    hit_n = sum(1 for it in items if it.get("hit_status") == "hit")
    miss_n = sum(1 for it in items if it.get("hit_status") == "miss")
    miss_ids = {str(it.get("ref_id")) for it in items if it.get("hit_status") == "miss"}

    # ---- denominator ----
    den_on = "denominator" not in disabled
    frozen_ok = (refset.get("frozen") is True) and bool(str(refset.get("frozen_at") or "").strip())
    put("reference_set.frozen", den_on, frozen_ok,
        "reference_set.frozen 须为 true 且 frozen_at 非空" if not frozen_ok else "")
    basis_ok = cov.get("denominator_basis") == "frozen_reference_set"
    put("coverage.basis", den_on, basis_ok,
        "coverage.denominator_basis 须为 frozen_reference_set" if not basis_ok else "")
    tot_ok = cov.get("total_reference") == len(refs) and len(items) == len(refs)
    put("coverage.total_reference", den_on, tot_ok,
        "coverage.total_reference=%r 与参考集/items 条数不一致" % cov.get("total_reference") if not tot_ok else "")
    inc_ok = cov.get("included") == incl_n and (cov.get("unavailable") in (None, unav_n))
    put("coverage.included_unavailable", den_on, inc_ok,
        "coverage.included/unavailable 与 items 计数不一致" if not inc_ok else "")
    hm_ok = cov.get("hit") == hit_n and cov.get("miss") == miss_n and (hit_n + miss_n) <= incl_n
    put("coverage.hit_miss", den_on, hm_ok,
        "coverage.hit/miss 与 items 计数不一致" if not hm_ok else "")
    rates_ok = True
    if incl_n > 0:
        if cov.get("coverage_rate") is None or abs(float(cov.get("coverage_rate")) - round(hit_n / incl_n, 4)) > 1e-4:
            rates_ok = False
        if cov.get("miss_rate") is None or abs(float(cov.get("miss_rate")) - round(miss_n / incl_n, 4)) > 1e-4:
            rates_ok = False
    put("coverage.rate_recompute", den_on, rates_ok,
        "coverage_rate/miss_rate 独立复算不符（分母须为 included）" if not rates_ok else "")

    # ---- attribution (逐条目) ----
    att_on = "attribution" not in disabled
    reg_by = {}
    for r in reg:
        reg_by.setdefault(str(r.get("ref_id")), []).append(r)
    for i, it in enumerate(items):
        rid = str(it.get("ref_id"))
        ok, why = True, ""
        if it.get("hit_status") == "miss":
            es = reg_by.get(rid) or []
            if len(es) != 1:
                ok, why = False, "miss 登记数=%d（须恰 1 条）" % len(es)
            else:
                e = es[0]
                cat = canon_cat(e.get("category"))
                att = e.get("attribution") if isinstance(e.get("attribution"), dict) else {}
                if cat not in CATEGORIES:
                    ok, why = False, "category 非法 %r" % e.get("category")
                elif cat == "other" and not str(att.get("reason") or e.get("reason") or "").strip():
                    ok, why = False, "other 缺 reason"
                elif not all(str(att.get(k) or e.get(k) or "").strip() for k in ("query_id", "field", "source_db", "reason")):
                    ok, why = False, "attribution 四元组不完整"
                elif qids and str(att.get("query_id") or e.get("query_id") or "") not in qids:
                    ok, why = False, "query_id 不在查询清单"
                elif not str(e.get("evidence") or "").strip() or not str(e.get("needed_action") or "").strip():
                    ok, why = False, "缺 evidence/needed_action"
        else:
            if reg_by.get(rid):
                ok, why = False, "非 miss 条目被登记进 miss_registry（错登记）"
        put("items[%d].miss_registered" % i, att_on, ok, "%s %s" % (rid, why))

    # ---- supplement ----
    sup_on = "supplement" not in disabled
    sqs = [q for q in (supp.get("queries") or []) if isinstance(q, dict)]
    orig_ids, orig_norm = set(qids), set()
    for q in (result.get("queries") or []):
        if isinstance(q, dict):
            if q.get("query_id"):
                orig_ids.add(str(q.get("query_id")))
            orig_norm.add(norm_q(q.get("query_string") or q.get("query") or ""))
    all_new, seen = [], set()
    for q in sqs:
        qid = str(q.get("query_id") or "")
        qs = str(q.get("query_string") or q.get("query") or "")
        ok, why = True, ""
        if not qid or qid in orig_ids or qid in seen:
            ok, why = False, "query_id 为空/与原查询或其它补检冲突"
        seen.add(qid)
        if norm_q(qs) and norm_q(qs) in orig_norm:
            ok, why = False, "query_string 与原查询实质相同（补检空转）"
        if not str(q.get("rationale") or "").strip():
            ok, why = False, "缺 rationale"
        if canon_cat(q.get("based_on_category")) not in CATEGORIES:
            ok, why = False, "based_on_category 非法"
        for h in (q.get("new_hits") or []):
            if str(h) not in miss_ids:
                ok, why = False, "new_hits 含非 miss 条目 %r" % h
            else:
                all_new.append(str(h))
        put("supplement.new_hits_valid.%s" % (qid or "?"), sup_on, ok, "%s %s" % (qid, why))
    distinct_new = sorted(set(all_new))
    n_new = len(distinct_new)
    eff = supp.get("effective")
    cons = True
    if eff is True and n_new == 0:
        cons = False
    if eff is False and n_new > 0:
        cons = False
    if supp.get("new_hits_total") is not None and supp.get("new_hits_total") != n_new:
        cons = False
    if n_new > 0 and not str(supp.get("stop_rule") or "").strip():
        cons = False
    put("supplement.effective_consistency", sup_on, cons,
        "effective/new_hits_total/stop_rule 与新增命中不一致" if not cons else "")
    post_ok = True
    if incl_n > 0:
        if supp.get("post_coverage_rate") is not None and abs(float(supp.get("post_coverage_rate")) - round((hit_n + n_new) / incl_n, 4)) > 1e-4:
            post_ok = False
        if supp.get("post_miss_rate") is not None and abs(float(supp.get("post_miss_rate")) - round(max(incl_n - hit_n - n_new, 0) / incl_n, 4)) > 1e-4:
            post_ok = False
    put("supplement.post_rate", sup_on, post_ok, "post_coverage_rate/post_miss_rate 复算不符" if not post_ok else "")
    for r in (supp.get("residual_misses") or []):
        if not isinstance(r, dict):
            continue
        rid = str(r.get("ref_id") or "")
        ok = (rid in miss_ids) and (rid not in distinct_new) and bool(str(r.get("explanation") or "").strip())
        put("supplement.residual_%s" % rid, sup_on, ok, "残余遗漏 %r 不是 miss/已被命中/缺 explanation" % rid)

    # ---- evidence (逐条目) ----
    ev_on = "evidence" not in disabled
    claim_src = {str(c.get("source_id") or "") for c in claims}
    for i, it in enumerate(items):
        ok = True
        if it.get("hit_status") == "hit":
            rid = str(it.get("ref_id"))
            if not str(it.get("rationale") or "").strip() or not str(it.get("evidence_quote") or "").strip() or rid not in claim_src:
                ok = False
        put("items[%d].evidence_backed" % i, ev_on, ok,
            "hit 条目缺 rationale/evidence_quote 或 claims 未回证（%s）" % it.get("ref_id"))

    # ---- 基础检查（退化模式仍开启）----
    v = str(result.get("verdict") or "")
    put("verdict.enum", True, v in VERDICTS, "verdict 非法 %r" % v)
    st = str(res.get("status") or "")
    put("status.enum", True, st in STATUSES, "status 非法 %r" % st)
    oc = case.get("output_contract") if isinstance(case, dict) else None
    fields = []
    if isinstance(oc, dict):
        for k in ("fields", "required_fields"):
            if isinstance(oc.get(k), list):
                fields = [str(x) for x in oc[k]]
                break
        if not fields:
            fields = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        fields = [str(x) for x in oc]
    if fields:
        miss_f = [f for f in fields if f not in res]
        put("contract.fields", True, not miss_f, "缺 output_contract 字段 %s" % miss_f)
    return {"verdict": "PASS" if not problems else "FAIL", "problems": problems,
            "self_check": sc, "disabled_checks": sorted(disabled), "ablate": ablate}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/work/verify_check.json")
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--ledger", default=None, help="build_skeleton 生成的分母冻结台账（可选交叉核对）")
    ap.add_argument("--ablate", nargs="*", default=None, help="兼容保留参数（忽略）")
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[verify_check] 参数解析失败（按契约退出码 0）")
        return 0

    checks, problems, unbacked = [], [], []

    def add(cid, name, applied, passed, detail=""):
        checks.append({"id": cid, "name": name, "applied": bool(applied), "passed": bool(passed),
                       "detail": detail})
        if applied and not passed and detail:
            problems.append("%s %s: %s" % (cid, name, detail))

    try:
        res = load(args.result)
        case = load(args.case) if os.path.exists(args.case) else {}
        if not isinstance(res, dict):
            res = {}
        result = res.get("result") if isinstance(res.get("result"), dict) else {}
        refset = result.get("reference_set") if isinstance(result.get("reference_set"), dict) else {}
        refs = refset.get("items") if isinstance(refset.get("items"), list) else []
        items = result.get("items") if isinstance(result.get("items"), list) else []
        items = [it for it in items if isinstance(it, dict)]
        cov = result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
        reg = [r for r in (result.get("miss_registry") or []) if isinstance(r, dict)]
        supp = result.get("supplementary") if isinstance(result.get("supplementary"), dict) else {}
        review = result.get("review") if isinstance(result.get("review"), dict) else {}
        verdict = str(result.get("verdict") or "")
        status = str(res.get("status") or "")
        qids = query_ids(result, case)

        included = [it for it in items if it.get("ref_status") == "included"]
        hits = [it for it in items if it.get("hit_status") == "hit"]
        misses = [it for it in items if it.get("hit_status") == "miss"]
        incl_n, hit_n, miss_n = len(included), len(hits), len(misses)

        # ---------- A 分母与覆盖 ----------
        frozen_ok = (refset.get("frozen") is True) and bool(str(refset.get("frozen_at") or "").strip())
        add("C1", "参考集已冻结", bool(refs), frozen_ok,
            "" if frozen_ok or not refs else "reference_set.frozen 须为 true 且 frozen_at 非空（分母来源须冻结版本）")

        ref_ids = [str(r.get("ref_id")) for r in refs if isinstance(r, dict)]
        item_ids = [str(it.get("ref_id")) for it in items]
        same_set = set(ref_ids) == set(item_ids) and len(ref_ids) == len(set(ref_ids)) == len(item_ids)
        status_ok = True
        if same_set:
            rmap = {str(r.get("ref_id")): r for r in refs if isinstance(r, dict)}
            for it in items:
                rs = str(it.get("ref_status") or "included")
                if rs != str(rmap.get(str(it.get("ref_id")), {}).get("ref_status") or "included"):
                    status_ok = False
        add("C2", "items 与 reference_set 一一对应", bool(refs), same_set and status_ok,
            "" if not refs else ("items ref_id 集合与 reference_set.items 不一致（缺行/重复/多行）" if not same_set
                                 else "items[].ref_status 与 reference_set.items[].ref_status 不一致"))

        arith_problems = []
        if cov.get("total_reference") != len(refs):
            arith_problems.append("total_reference=%r ≠ 参考集条数 %d" % (cov.get("total_reference"), len(refs)))
        if cov.get("included") != incl_n:
            arith_problems.append("included=%r ≠ included 条目数 %d" % (cov.get("included"), incl_n))
        if cov.get("unavailable") is not None:
            unav = sum(1 for it in items if it.get("ref_status") in ("unavailable", "retracted"))
            if cov.get("unavailable") != unav:
                arith_problems.append("unavailable=%r ≠ 非 included 条目数 %d" % (cov.get("unavailable"), unav))
        if cov.get("hit") != hit_n:
            arith_problems.append("hit=%r ≠ hit_status=hit 条数 %d" % (cov.get("hit"), hit_n))
        if cov.get("miss") != miss_n:
            arith_problems.append("miss=%r ≠ hit_status=miss 条数 %d" % (cov.get("miss"), miss_n))
        if hit_n + miss_n > incl_n:
            arith_problems.append("hit+miss=%d > included=%d" % (hit_n + miss_n, incl_n))
        add("C3", "覆盖计数与 items 一致", bool(refs or cov), not arith_problems, "；".join(arith_problems))

        recomputed = True
        rate_problems = []
        if incl_n > 0:
            exp_cov = round(hit_n / incl_n, 4)
            exp_miss = round(miss_n / incl_n, 4)
            if cov.get("coverage_rate") is None or abs(float(cov.get("coverage_rate")) - exp_cov) > 1e-4:
                rate_problems.append("coverage_rate=%r 应复算为 %s（hit %d / included %d）" %
                                     (cov.get("coverage_rate"), exp_cov, hit_n, incl_n))
            if cov.get("miss_rate") is None or abs(float(cov.get("miss_rate")) - exp_miss) > 1e-4:
                rate_problems.append("miss_rate=%r 应复算为 %s（miss %d / included %d）" %
                                     (cov.get("miss_rate"), exp_miss, miss_n, incl_n))
            recomputed = not rate_problems
        add("C4", "覆盖率/遗漏率独立复算（分母=included）", incl_n > 0, recomputed, "；".join(rate_problems))

        # 台账交叉核对（如提供）
        if args.ledger and os.path.exists(args.ledger):
            try:
                led = load(args.ledger)
                led_ids = set(led.get("included_ids") or [])
                cur_ids = set(str(it.get("ref_id")) for it in included)
                add("C4b", "与分母冻结台账一致", True, led_ids == cur_ids,
                    "" if led_ids == cur_ids else "台账 included_ids 与当前 items included 不一致（分母被改动）")
            except Exception as e:
                add("C4b", "与分母冻结台账一致", True, False, "台账读取失败: %s" % e)

        # ---------- B 漏检归因 ----------
        miss_ids = [str(it.get("ref_id")) for it in misses]
        reg_by_id = {}
        for r in reg:
            reg_by_id.setdefault(str(r.get("ref_id")), []).append(r)
        comp, comp_msg = True, []
        for rid in miss_ids:
            n = len(reg_by_id.get(rid, []))
            if n != 1:
                comp = False
                comp_msg.append("%s miss 登记数=%d（须恰 1 条）" % (rid, n))
        for rid in reg_by_id:
            if rid not in miss_ids:
                comp = False
                comp_msg.append("%s 在 miss_registry 中但 hit_status≠miss（错登记）" % rid)
        add("C5", "每条 miss 恰一条登记且无错登记", bool(items), comp, "；".join(comp_msg[:8]))

        cat_probs = []
        for rid, entries in reg_by_id.items():
            for e in entries:
                cat = canon_cat(e.get("category"))
                if cat not in CATEGORIES:
                    cat_probs.append("%s category 非法: %r" % (rid, e.get("category")))
                elif cat == "other" and not str((e.get("attribution") or {}).get("reason") or e.get("reason") or "").strip():
                    cat_probs.append("%s category=other 但缺 reason" % rid)
        add("C6", "漏检类别合法（other 须写 reason）", bool(reg), not cat_probs, "；".join(cat_probs[:8]))

        att_probs = []
        for rid, entries in reg_by_id.items():
            e = entries[0]
            att = e.get("attribution") if isinstance(e.get("attribution"), dict) else {}
            for k in ("query_id", "field", "source_db", "reason"):
                v = att.get(k) or e.get(k)
                if not str(v or "").strip():
                    att_probs.append("%s 缺 attribution.%s（归因泛泛）" % (rid, k))
            qid = str(att.get("query_id") or e.get("query_id") or "")
            if qid and qids and qid not in qids:
                att_probs.append("%s 归因 query_id=%r 不在查询清单 %s" % (rid, qid, sorted(qids)))
            if not str(e.get("evidence") or "").strip():
                att_probs.append("%s 缺 evidence（判定证据）" % rid)
            if not str(e.get("needed_action") or "").strip():
                att_probs.append("%s 缺 needed_action（补检/处置动作）" % rid)
        add("C7", "漏检归因可回溯到 query/field/source + 证据", bool(reg), not att_probs, "；".join(att_probs[:8]))

        # ---------- C 补检防呆 ----------
        sqs = [q for q in (supp.get("queries") or []) if isinstance(q, dict)]
        if sqs or supp:
            orig_ids, orig_norm = set(qids), set()
            for q in (result.get("queries") or []):
                if isinstance(q, dict):
                    orig_norm.add(norm_q(q.get("query_string") or q.get("query") or ""))
            supp_probs = []
            seen = set()
            new_hits_all = []
            for q in sqs:
                qid = str(q.get("query_id") or "")
                qs = str(q.get("query_string") or q.get("query") or "")
                if not qid or qid in orig_ids or qid in seen:
                    supp_probs.append("补检 query_id=%r 为空或与原查询/其它补检冲突" % qid)
                seen.add(qid)
                if norm_q(qs) and norm_q(qs) in orig_norm:
                    supp_probs.append("补检 %s query_string 与原查询实质相同（补检空转）" % qid)
                if not str(q.get("rationale") or "").strip():
                    supp_probs.append("补检 %s 缺 rationale" % qid)
                if canon_cat(q.get("based_on_category")) not in CATEGORIES:
                    supp_probs.append("补检 %s based_on_category 非法: %r" % (qid, q.get("based_on_category")))
                for h in (q.get("new_hits") or []):
                    if str(h) not in miss_ids:
                        supp_probs.append("补检 %s new_hits 含非 miss 条目 %r" % (qid, h))
                    else:
                        new_hits_all.append(str(h))
            distinct_new = sorted(set(new_hits_all))
            n_new = len(distinct_new)
            if supp.get("new_hits_total") is not None and supp.get("new_hits_total") != n_new:
                supp_probs.append("new_hits_total=%r ≠ 去重新增命中 %d" % (supp.get("new_hits_total"), n_new))
            if supp.get("effective") is True and n_new == 0:
                supp_probs.append("补检空转：effective=true 但新增命中为 0")
            if supp.get("effective") is False and n_new > 0:
                supp_probs.append("effective=false 但新增命中 %d 条（口径矛盾）" % n_new)
            if n_new > 0 and not str(supp.get("stop_rule") or "").strip():
                supp_probs.append("补检有效但缺 stop_rule（何时停止补检）")
            post_cov = round((hit_n + n_new) / incl_n, 4) if incl_n else None
            post_miss = round(max(incl_n - hit_n - n_new, 0) / incl_n, 4) if incl_n else None
            if post_cov is not None:
                if supp.get("post_coverage_rate") is not None and abs(float(supp["post_coverage_rate"]) - post_cov) > 1e-4:
                    supp_probs.append("post_coverage_rate=%r 应复算为 %s" % (supp.get("post_coverage_rate"), post_cov))
                if supp.get("post_miss_rate") is not None and abs(float(supp["post_miss_rate"]) - post_miss) > 1e-4:
                    supp_probs.append("post_miss_rate=%r 应复算为 %s" % (supp.get("post_miss_rate"), post_miss))
            for r in (supp.get("residual_misses") or []):
                if not isinstance(r, dict):
                    continue
                rid = str(r.get("ref_id") or "")
                if rid not in miss_ids:
                    supp_probs.append("残余遗漏 %r 不是 miss 条目" % rid)
                elif rid in distinct_new:
                    supp_probs.append("残余遗漏 %r 已被补检命中" % rid)
                if not str(r.get("explanation") or "").strip():
                    supp_probs.append("残余遗漏 %r 缺 explanation" % rid)
            add("C8", "补检边际收益复算 / 防空转 / 残余遗漏解释", True, not supp_probs,
                "；".join(supp_probs[:8]))

        # ---------- D 证据、复核、契约 ----------
        hit_probs = []
        for it in hits:
            rid = str(it.get("ref_id"))
            if str(it.get("matched_by") or "") not in MATCHED_BY:
                hit_probs.append("%s hit 但 matched_by=%r 非法" % (rid, it.get("matched_by")))
            if not str(it.get("rationale") or "").strip():
                hit_probs.append("%s hit 缺 rationale" % rid)
            if it.get("matched_by") != "manual" and not (it.get("matched_record_ref") or it.get("evidence_location")):
                hit_probs.append("%s hit 缺 matched_record_ref/evidence_location" % rid)
            if not str(it.get("evidence_quote") or "").strip() and it.get("matched_by") != "manual":
                hit_probs.append("%s hit 缺 evidence_quote" % rid)
        add("C9", "hit 条目有匹配方式与证据定位", bool(hits), not hit_probs, "；".join(hit_probs[:8]))

        claims = res.get("claims") if isinstance(res.get("claims"), list) else []
        corpus = norm_text(json.dumps(result, ensure_ascii=False))
        claim_probs = []
        if not claims:
            claim_probs.append("claims 为空（结果须有可回证的主张）")
        for c in claims:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("claim_id") or "?")
            ev = c.get("evidence") if isinstance(c.get("evidence"), list) else []
            quotes = [str(e.get("quote") or "") for e in ev if isinstance(e, dict)]
            quotes = [q for q in quotes if q.strip()]
            if not quotes:
                claim_probs.append("%s 无 evidence.quote" % cid)
                unbacked.append(cid)
                continue
            for q in quotes:
                if norm_text(q) not in corpus:
                    claim_probs.append("%s quote 未回证到 result: %r" % (cid, q[:48]))
                    if cid not in unbacked:
                        unbacked.append(cid)
        add("C10", "claims 引文逐字回证 result", bool(claims), not claim_probs, "；".join(claim_probs[:8]))

        rev_probs = []
        applied_rev = bool(review) or verdict == "covered_audited"
        if applied_rev:
            if not (review.get("sampled") or []):
                rev_probs.append("review.sampled 为空（未做抽检）")
            ar = review.get("agreement_rate")
            if not isinstance(ar, (int, float)):
                rev_probs.append("review.agreement_rate 非数值")
            elif not (0 <= float(ar) <= 1):
                rev_probs.append("review.agreement_rate=%r 越界 [0,1]" % ar)
            if not (review.get("residual_explanation") or []) and (supp.get("residual_misses") or []):
                rev_probs.append("有残余遗漏但 review.residual_explanation 为空")
        add("C11", "闭环复核抽检与残余遗漏解释", applied_rev, not rev_probs, "；".join(rev_probs[:8]))

        oc = case.get("output_contract") if isinstance(case, dict) else None
        fields = []
        if isinstance(oc, dict):
            for k in ("fields", "required_fields"):
                if isinstance(oc.get(k), list):
                    fields = [str(x) for x in oc[k]]
                    break
            if not fields:
                fields = [str(k) for k in oc.keys()]
        elif isinstance(oc, list):
            fields = [str(x) for x in oc]
        miss_fields = [f for f in fields if f not in res]
        add("C12", "output_contract 字段齐全", bool(fields), not miss_fields,
            "缺顶层字段: %s" % miss_fields if miss_fields else "")

        v_probs = []
        if verdict not in VERDICTS:
            v_probs.append("verdict=%r 不在枚举 %s" % (verdict, list(VERDICTS)))
        if status and status not in STATUSES:
            v_probs.append("status=%r 不在枚举 %s" % (status, list(STATUSES)))
        incomplete = incl_n > 0 and (hit_n + miss_n) < incl_n
        if verdict == "covered_audited":
            if incomplete:
                v_probs.append("verdict=covered_audited 但仅 %d/%d 条目已判定" % (hit_n + miss_n, incl_n))
            if not frozen_ok:
                v_probs.append("verdict=covered_audited 但参考集未冻结")
            if len(reg) != miss_n:
                v_probs.append("verdict=covered_audited 但 miss_registry %d 条 ≠ miss %d 条" % (len(reg), miss_n))
            if supp and supp.get("effective") is True and supp.get("effective_actual") is False:
                v_probs.append("verdict=covered_audited 但补检空转")
        if incl_n > 0 and not incomplete and len(reg) == miss_n and frozen_ok and verdict in ("not_audited",):
            v_probs.append("已全部判定且漏检均已登记，verdict 不应为 not_audited（低报与进度矛盾）")
        add("C13", "verdict/status 与测量进度一致", True, not v_probs, "；".join(v_probs[:8]))

        gate_of = {c["id"]: (c["applied"] and c["passed"]) for c in checks}
        gates = {
            "coverage": all(gate_of.get(k, True) for k in ("C1", "C2", "C3", "C4")),
            "miss_audit": all(gate_of.get(k, True) for k in ("C5", "C6", "C7")),
            "supplementary": gate_of.get("C8", True),
            "evidence": all(gate_of.get(k, True) for k in ("C9", "C10")),
            "contract": all(gate_of.get(k, True) for k in ("C11", "C12", "C13")),
        }
        applied_n = sum(1 for c in checks if c["applied"])
        verdict_out = "PASS" if not problems else "FAIL"
        report = {"validator_verdict": verdict_out, "problems": problems, "unbacked_numbers": unbacked,
                  "checks": checks, "n_checks": len(checks), "n_applied": applied_n, "gates": gates}
    except Exception as e:
        verdict_out = "FAIL"
        report = {"validator_verdict": "FAIL", "problems": ["verify 异常: %s" % e], "unbacked_numbers": [],
                  "checks": [], "n_checks": 0, "n_applied": 0, "gates": {}}

    print("[verify_check] validator_verdict=%s | 检查 %d 项，生效 %d 项 | gates=%s"
          % (report["validator_verdict"], report.get("n_checks", 0), report.get("n_applied", 0),
             json.dumps(report.get("gates", {}), ensure_ascii=False)))
    for c in report.get("checks", []):
        print("  %-4s %s %s" % (c["id"], "applied" if c["applied"] else "skipped",
                                "OK" if c["passed"] else "FAIL"))
    for p in report["problems"]:
        print("  FAIL: %s" % p)

    try:
        d = os.path.dirname(args.out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    if args.emit_into:
        try:
            cur = load(args.result)
            cur["validator_verdict"] = report["validator_verdict"]
            cur["self_check"] = [{"item": "%s %s" % (c["id"], c["name"]), "applied": c["applied"],
                                  "match": c["passed"]} for c in report.get("checks", [])]
            cur["gates"] = report.get("gates", {})
            cur["unbacked_numbers"] = report.get("unbacked_numbers", [])
            cur["changelog"] = list(cur.get("changelog") or []) + [
                {"at": "verify_check", "change": "self_check/gates/unbacked_numbers/validator_verdict 回写（%s）" % report["validator_verdict"]}]
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
            print("[verify_check] 已回写 validator_verdict/self_check/gates/unbacked_numbers → %s" % args.result)
        except Exception as e:
            print("[verify_check] emit-into 失败: %s" % e)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[verify_check] 未预期异常（已降级，不中断交付）: %s" % e)
        sys.exit(0)
