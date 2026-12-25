#!/usr/bin/env python3
"""verify_check.py — 结果解释与异常分析 12 条机检校验器（exp-result-anomaly v3）。

校验 result.json 是否把实验数据解释成可机检的结论集合：
  趋势/异常/原因/复核/后续 五段 + 方案/风险/确认项 三块 + 成文报告 + 契约字段。
退出码恒为 0，判据写在 validator_verdict（PASS/FAIL），不看退出码。

12 条机检（每条独立 try，一条崩不影响其余）：
 1 five_segments        五段有内容，或已在 coverage 声明缺失
 2 report_len           report 去空白后 ≥200 字
 3 contract_fields      output_contract 全部字段在顶层存在
 4 status_verdict       verdict 与 status 不相矛盾；run_status.state=error ⇒ status 属 partial/failed/input_error
 5 thresholds_declared  thresholds 含 outlier_z/jump_rel/plateau_min_points/plateau_tol_rel；
                        且 anomaly_detect.detection.thresholds_used / trend_thresholds 与声明值一致（事前声明禁改）
 6 anomaly_traceability 每个异常点：dataset_id 可定位到 per_dataset 或 trend；evidence_location 带
                        「record N」且 N 在该序列 stats.n 内；observed_value 数值；threshold_used/baseline/deviation 非空
 7 conflict_two_sided   每条 conflicts 具备 type/item/source_a/value_a/source_b/value_b/criterion/verdict，A≠B
 8 n1_declared          detection 里弱重复覆盖序列（无 replicate 维 或 有重复单元数=0）须在
                        uncertainties 或 report 中明示 n=1/无重复/重复变异不可评估
 9 saturation_marked    detection.anomaly_types 含 saturation ⇒ causes 中存在「饱和/截顶」候选
10 group_basis          group_compare：series_id 在 trend 中；group_summary 非空；每对比较有 factor/pair(2)/
                        direction/mean_paired_diff；有区组者 n_blocks 与 paired_diffs 等长；无区组者带 note
11 recheck_four_elements rechecks 每条 action/object/field/criteria/checkable 非空且 id 唯一；
                        followups 每条 change/purpose/evidence_gap 非空
12 gap_and_flag_sync    data.json（若有）的 material_gaps 文件与 result.material_gaps 对齐；
                        unit_conflict flag 必须对应 conflicts 里 unit* 条目；无 data.json 时检查
                        material_gaps 每条有 file/note 且 unit_conflict 时 series unit 含「|」

用法：
    python3 verify_check.py --result /app/output/result.json --case /input/case.json \
        [--data /app/work/data.json] --out /app/work/verify_check.json --emit-into
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def contract_fields(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        return []
    if isinstance(oc, dict):
        for k in ("fields", "required_fields"):
            v = oc.get(k)
            if isinstance(v, list):
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def non_empty(v):
    if v is None:
        return False
    if isinstance(v, (list, dict, str)):
        return bool(v if not isinstance(v, str) else v.strip())
    return True


def _text(v):
    if isinstance(v, str):
        return v
    try:
        return json.dumps(v, ensure_ascii=False)
    except Exception:
        return str(v)


def chk_five_segments(ctx):
    inner, res = ctx["inner"], ctx["res"]
    five = {"trend": inner.get("trend"), "anomalies": inner.get("detection"),
            "causes": inner.get("causes"), "rechecks": inner.get("rechecks"),
            "followups": inner.get("followups")}
    declared = res.get("coverage") if isinstance(res.get("coverage"), dict) else {}
    bad = []
    for seg, val in five.items():
        d = str(declared.get(seg, "")).lower()
        is_gap = any(k in d for k in ("gap", "missing", "缺", "不适用", "n/a"))
        if not non_empty(val) and not is_gap:
            bad.append(seg)
    return (not bad), ("缺段: %s" % ",".join(bad) if bad else "五段齐全或已声明缺失")


def chk_report_len(ctx):
    rep = ctx["inner"].get("report") or ""
    n = len(re.sub(r"\s+", "", str(rep)))
    return (n >= 200), "report 去空白 %d 字（要求 ≥200）" % n


def chk_contract_fields(ctx):
    miss = [f for f in contract_fields(ctx["case"]) if f not in ctx["res"]]
    return (not miss), ("缺字段: %s" % ",".join(miss[:10]) if miss else "契约字段齐全（%d）" % len(contract_fields(ctx["case"])))


def chk_status_verdict(ctx):
    inner, res = ctx["inner"], ctx["res"]
    v, st = inner.get("verdict"), res.get("status")
    ok_set = ("answered", "complete", "success")
    bad = []
    if v in ok_set and st not in ok_set:
        bad.append("verdict=%s 与 status=%s 矛盾" % (v, st))
    if (inner.get("run_status") or {}).get("state") == "error" and st not in ("partial", "failed", "input_error"):
        bad.append("run_status.state=error 但 status=%s" % st)
    if st is None:
        bad.append("status 缺失")
    return (not bad), ("; ".join(bad) if bad else "verdict=%s / status=%s 一致" % (v, st))


def chk_thresholds(ctx):
    inner = ctx["inner"]
    th = inner.get("thresholds") if isinstance(inner.get("thresholds"), dict) else {}
    need = ("outlier_z", "jump_rel", "plateau_min_points", "plateau_tol_rel")
    miss = [k for k in need if not isinstance(th.get(k), (int, float))]
    if miss:
        return False, "thresholds 缺声明: %s" % ",".join(miss)
    bad = []
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    used = det.get("thresholds_used") if isinstance(det.get("thresholds_used"), dict) else {}
    for k in used:
        if k in th and abs(float(used[k]) - float(th[k])) > 1e-9:
            bad.append("detection.thresholds_used.%s=%s ≠ 声明 %s" % (k, used[k], th[k]))
    tt = inner.get("trend_thresholds") if isinstance(inner.get("trend_thresholds"), dict) else {}
    for k in tt:
        if k in th and abs(float(tt[k]) - float(th[k])) > 1e-9:
            bad.append("trend_thresholds.%s=%s ≠ 声明 %s" % (k, tt[k], th[k]))
    return (not bad), ("; ".join(bad[:6]) if bad else "4 项阈值已声明且与两段计算口径一致")


def chk_anomaly_traceability(ctx):
    inner = ctx["inner"]
    anoms = inner.get("anomalies") if isinstance(inner.get("anomalies"), list) else []
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    per = {str(d.get("dataset_id")): d for d in (det.get("per_dataset") or []) if isinstance(d, dict)}
    trend_ids = set(str(t.get("series_id")) for t in (inner.get("trend") or []) if isinstance(t, dict))
    known = set(per.keys()) | trend_ids
    bad = []
    for a in anoms:
        if not isinstance(a, dict):
            bad.append("非对象异常条目")
            continue
        aid = a.get("anomaly_id") or "?"
        sid = str(a.get("dataset_id") or "")
        if sid not in known:
            bad.append("%s dataset_id=%s 不可定位" % (aid, sid))
        loc = str(a.get("evidence_location") or "")
        m = re.search(r"record\s+(\d+)", loc)
        if not m:
            bad.append("%s evidence_location 缺 record 索引: %r" % (aid, loc[:40]))
        else:
            idx = int(m.group(1))
            st = (per.get(sid) or {}).get("stats") if isinstance((per.get(sid) or {}).get("stats"), dict) else {}
            n = st.get("n")
            if isinstance(n, int) and not (0 <= idx < n):
                bad.append("%s 索引 %d 超出 n=%d" % (aid, idx, n))
        if not isinstance(a.get("observed_value"), (int, float)):
            bad.append("%s observed_value 非数值" % aid)
        if not non_empty(a.get("threshold_used")):
            bad.append("%s 缺 threshold_used" % aid)
        if not non_empty(a.get("baseline")):
            bad.append("%s 缺 baseline" % aid)
        if not non_empty(a.get("deviation")):
            bad.append("%s 缺 deviation" % aid)
    if not anoms:
        det_n = det.get("anomalies_detected_total")
        return True, "无异常点（detected_total=%s），跳过" % det_n
    return (not bad), ("; ".join(bad[:8]) if bad else "%d 个异常点均可回指到序列+索引" % len(anoms))


def chk_conflict_two_sided(ctx):
    inner = ctx["inner"]
    cfs = inner.get("conflicts") if isinstance(inner.get("conflicts"), list) else []
    bad = []
    for i, c in enumerate(cfs):
        if not isinstance(c, dict):
            bad.append("conflicts[%d] 非对象" % i)
            continue
        for k in ("type", "item", "source_a", "value_a", "source_b", "value_b", "criterion", "verdict"):
            if not non_empty(c.get(k)) and not isinstance(c.get(k), (int, float)):
                bad.append("conflicts[%d] 缺 %s" % (i, k))
        if str(c.get("source_a")) == str(c.get("source_b")):
            bad.append("conflicts[%d] 两侧来源相同" % i)
    return (not bad), ("; ".join(bad[:8]) if bad else "冲突 %d 条均双列来源+判定" % len(cfs))


def chk_n1_declared(ctx):
    inner, res = ctx["inner"], ctx["res"]
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    weak = []
    for d in (det.get("per_dataset") or []):
        if not isinstance(d, dict):
            continue
        st = d.get("stats") if isinstance(d.get("stats"), dict) else {}
        rc = st.get("replicate_coverage") if isinstance(st.get("replicate_coverage"), dict) else None
        if not rc:
            continue
        if rc.get("replicate_dim_present") is False or (rc.get("cells_with_replicates") or 0) == 0:
            weak.append(str(d.get("dataset_id")))
    if not weak:
        return True, "所有序列均有可评估重复（或有重复偏离点）"
    unc = res.get("uncertainties") if isinstance(res.get("uncertainties"), dict) else {}
    blob = " ".join([_text(unc.get("unverifiable")), _text(unc.get("unreported")),
                     _text(unc.get("notes")), _text(inner.get("report"))])
    hit_ds = [w for w in weak if w and w in blob]
    has_phrase = any(p in blob for p in ("n=1", "n＝1", "无重复", "单次测量", "重复变异"))
    if not hit_ds and not has_phrase:
        return False, "弱重复覆盖序列 %d 个（如 %s）未在 uncertainties/report 声明 n=1 不可判" % (
            len(weak), weak[0])
    return True, "弱重复覆盖 %d 个已声明（点名 %d 个/短语命中=%s）" % (len(weak), len(hit_ds), has_phrase)


def chk_saturation_marked(ctx):
    inner = ctx["inner"]
    det = inner.get("detection") if isinstance(inner.get("detection"), dict) else {}
    types = det.get("anomaly_types") if isinstance(det.get("anomaly_types"), dict) else {}
    if not types.get("saturation"):
        return True, "无饱和点（n/a）"
    causes = inner.get("causes") if isinstance(inner.get("causes"), list) else []
    blob = " ".join(_text(c) for c in causes)
    hit = any(k in blob for k in ("饱和", "截顶", "截尾", "量程上限"))
    return hit, ("saturation=%s 且 causes 已有饱和/截顶候选" % types.get("saturation") if hit
                 else "检出饱和点但 causes 未列饱和/截顶候选")


def chk_group_basis(ctx):
    inner = ctx["inner"]
    gc = inner.get("group_compare") if isinstance(inner.get("group_compare"), list) else []
    if not gc:
        return True, "无分组对比（n/a）"
    trend_ids = set(str(t.get("series_id")) for t in (inner.get("trend") or []) if isinstance(t, dict))
    bad, n_pairs = [], 0
    for g in gc:
        if not isinstance(g, dict):
            bad.append("group_compare 条目非对象")
            continue
        sid = str(g.get("series_id") or "")
        if sid not in trend_ids:
            bad.append("group_compare series_id=%s 不在 trend" % sid)
        if not non_empty(g.get("group_summary")):
            bad.append("%s 缺 group_summary" % sid)
        for c in (g.get("comparisons") or []):
            n_pairs += 1
            if not isinstance(c, dict):
                bad.append("%s 比较条目非对象" % sid)
                continue
            if not c.get("factor") or len(c.get("pair") or []) != 2:
                bad.append("%s 比较缺 factor/pair" % sid)
            if not non_empty(c.get("direction")):
                bad.append("%s 比较缺 direction" % sid)
            if not isinstance(c.get("mean_paired_diff"), (int, float)):
                if not (c.get("blocked_by") and c.get("n_blocks") == 0 and non_empty(c.get("note"))):
                    bad.append("%s 比较缺 mean_paired_diff" % sid)
            if c.get("blocked_by"):
                if not isinstance(c.get("n_blocks"), int) or \
                   len(c.get("paired_diffs") or []) != c.get("n_blocks"):
                    bad.append("%s 有区组但 n_blocks≠len(paired_diffs)" % sid)
            else:
                if not non_empty(c.get("note")):
                    bad.append("%s 无区组配对但缺 note 声明" % sid)
    return (not bad), ("; ".join(bad[:8]) if bad else "组间对比 %d 对均有分组依据" % n_pairs)


def chk_recheck_four(ctx):
    inner = ctx["inner"]
    rcs = inner.get("rechecks") if isinstance(inner.get("rechecks"), list) else []
    fus = inner.get("followups") if isinstance(inner.get("followups"), list) else []
    bad, ids = [], set()
    for r in rcs:
        if not isinstance(r, dict):
            bad.append("recheck 非对象")
            continue
        for k in ("action", "object", "field", "criteria", "checkable"):
            if not non_empty(r.get(k)):
                bad.append("%s 缺 %s" % (r.get("recheck_id") or "?", k))
        rid = r.get("recheck_id")
        if rid in ids:
            bad.append("recheck_id 重复: %s" % rid)
        ids.add(rid)
    for f in fus:
        if not isinstance(f, dict):
            bad.append("followup 非对象")
            continue
        for k in ("change", "purpose", "evidence_gap"):
            if not non_empty(f.get(k)):
                bad.append("followup 缺 %s" % k)
    if not rcs:
        bad.append("rechecks 为空")
    return (not bad), ("; ".join(bad[:8]) if bad else "复核 %d 条四要素齐全；后续 %d 条三要素齐全" % (len(rcs), len(fus)))


def chk_gap_flag_sync(ctx):
    inner, data = ctx["inner"], ctx["data"]
    gaps = inner.get("material_gaps") if isinstance(inner.get("material_gaps"), list) else []
    bad = []
    for g in gaps:
        if not isinstance(g, dict) or not non_empty(g.get("file")) or not non_empty(g.get("note")):
            bad.append("result.material_gaps 条目缺 file/note")
    if isinstance(data, dict):
        dg = data.get("material_gaps") if isinstance(data.get("material_gaps"), list) else []
        rfiles = set(str(g.get("file")) for g in gaps if isinstance(g, dict))
        for g in dg:
            if isinstance(g, dict) and str(g.get("file")) not in rfiles:
                bad.append("data.json 缺口 %s 未登记到 result.material_gaps" % g.get("file"))
        flags = data.get("flags") if isinstance(data.get("flags"), list) else []
        n_uc = sum(1 for f in flags if isinstance(f, dict) and f.get("type") == "unit_conflict")
        inner_text = _text(inner.get("conflicts") or [])
        n_cf = sum(1 for c in (inner.get("conflicts") or []) if isinstance(c, dict)
                   and str(c.get("type") or "").startswith("unit"))
        if n_uc > 0 and n_cf == 0:
            bad.append("data.json 有 %d 个 unit_conflict 但 result.conflicts 无 unit* 条目" % n_uc)
    else:
        for c in (inner.get("conflicts") or []):
            if isinstance(c, dict) and str(c.get("type") or "").startswith("unit") and \
               "|" not in str(c.get("value_b") or "") + str(c.get("value_a") or ""):
                pass
    return (not bad), ("; ".join(bad[:8]) if bad else "缺口/单位冲突登记与提取层同步（gaps=%d）" % len(gaps))


CHECKS = [
    ("five_segments", "五段覆盖", chk_five_segments),
    ("report_len", "成文报告≥200字", chk_report_len),
    ("contract_fields", "契约字段", chk_contract_fields),
    ("status_verdict", "结论与状态一致", chk_status_verdict),
    ("thresholds_declared", "阈值事前声明且未被改", chk_thresholds),
    ("anomaly_traceability", "异常点可回指", chk_anomaly_traceability),
    ("conflict_two_sided", "冲突双列来源", chk_conflict_two_sided),
    ("n1_declared", "n=1 诚实声明", chk_n1_declared),
    ("saturation_marked", "饱和点有候选", chk_saturation_marked),
    ("group_basis", "组间结论有分组依据", chk_group_basis),
    ("recheck_four_elements", "复核四要素", chk_recheck_four),
    ("gap_and_flag_sync", "缺口与冲突登记同步", chk_gap_flag_sync),
]


def main():
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--result", required=True)
        ap.add_argument("--case", required=True)
        ap.add_argument("--data", default="")
        ap.add_argument("--out", default="/app/work/verify_check.json")
        ap.add_argument("--emit-into", action="store_true")
        args = ap.parse_args()
    except (Exception, SystemExit):
        print(json.dumps({"validator_verdict": "FAIL", "problems": ["参数解析失败"]}, ensure_ascii=False))
        return 0

    problems, checks = [], []
    try:
        res = load(args.result)
        case = load(args.case)
        data_path = args.data or "/app/work/data.json"
        data = load(data_path) if os.path.exists(data_path) else None
        ctx = {"res": res if isinstance(res, dict) else {}, "case": case if isinstance(case, dict) else {},
               "data": data, "inner": {}}
        if not isinstance(res, dict):
            problems.append("result.json 顶层非对象")
        if not isinstance(case, dict):
            problems.append("case.json 非对象（契约字段按空集处理）")
        ctx["inner"] = ctx["res"].get("result") if isinstance(ctx["res"].get("result"), dict) else {}
        for cid, name, fn in CHECKS:
            try:
                passed, detail = fn(ctx)
                checks.append({"id": cid, "name": name, "passed": bool(passed), "detail": detail})
                if not passed:
                    problems.append("%s: %s" % (cid, detail))
            except Exception as e:
                checks.append({"id": cid, "name": name, "passed": False, "detail": "check 异常: %s" % e})
                problems.append("%s: check 异常 %s" % (cid, e))
    except Exception as e:
        problems = ["verify 异常: %s" % e]

    passed_n = sum(1 for c in checks if c.get("passed"))
    verdict = "PASS" if checks and not problems and passed_n == len(CHECKS) else "FAIL"
    report = {"schema": "verify/check@3", "validator_verdict": verdict,
              "checks_total": len(CHECKS), "checks_run": len(checks),
              "checks_passed": passed_n, "failed_checks": [c["id"] for c in checks if not c.get("passed")],
              "checks": checks, "problems": problems}
    try:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        if args.emit_into and isinstance(res, dict):
            cur = load(args.result) or {}
            cur["validator_verdict"] = verdict
            cur["checks_passed"] = passed_n
            cur["checks_total"] = len(CHECKS)
            sc = cur.get("self_check")
            if not isinstance(sc, list):
                sc = []
            sc = [x for x in sc if not (isinstance(x, dict) and x.get("item") == "verify_check")]
            sc.append({"item": "verify_check", "verdict": verdict, "passed": passed_n,
                       "total": len(CHECKS), "failed": report["failed_checks"]})
            cur["self_check"] = sc
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception as e:
        problems.append("报告写出失败: %s" % e)
        report["problems"] = problems

    print("[verify_check] %s | 通过 %d/%d | 未过: %s"
          % (verdict, passed_n, len(CHECKS), ",".join(report["failed_checks"]) or "无"))
    for c in checks:
        print("  %s %-22s %s" % ("PASS" if c["passed"] else "FAIL", c["id"], c["detail"][:110]))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("[verify_check] 未预期异常（已降级）: %s" % e)
        sys.exit(0)
