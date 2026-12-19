#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — 译文核验器的机制消融与污染注入自检（academic-paper-translate v3）。

同输入两臂对照（机制消融，不是平台白板对照）：
  full 臂     = verify_alignment.run_checks(units, glossary, result, case, ablate=None)
  degraded 臂 = verify_alignment.run_checks(..., ablate="all")  # 仅关闭 C3/C4：术语表强制闸门
做什么：
  1. baseline：示意夹具上 full 臂必须 pass（11/11、4 闸门 enforced）
  2. pollution：逐类注入缺陷（术语不一致 / 禁用变体 / 术语表不自洽 / 丢数字 / 丢单位 /
     丢交叉引用标签 / 丢否定 / 丢限定 / 占位符残留 / 标记未登记 / stats 虚增 /
     自述造假 / 段号重复 / 空译文 / 缺定位 / case_id 不符 / status 非法 / 缺契约字段），
     看 full 臂是否命中对应 C 检查、degraded 臂是否漏（术语类缺陷应只在 full 臂被抓住）
  3. boundaries：空文件 / 缺文件 / 坏 JSON / 错误参数 / --strict-exit / --mode 子集 等边界
任何路径退出码恒 0；结论看 JSON 的 verdict。--emit-into 写入 result.json 的 gain_evidence。
"""
import argparse
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import traceback
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import verify_alignment as va  # noqa: E402

VERIFY_SCRIPT = os.path.join(HERE, "verify_alignment.py")
TOOL = va.VALIDATOR
MECHANISM = "术语表强制：locked 术语全篇强制一致译名 + 禁用变体扫描 + 术语表自洽（C3/C4 → 闸门 glossary_enforced）"
ABLATION_FLAG = "--ablate all"
DISABLED_CHECKS = list(va.ABLATABLE)
MECHANISM_MAP = {
    "glossary_enforced": {"checks": ["C3", "C4"], "ablatable": True,
                          "effect": "关闭后不再拦截术语不一致/禁用变体/术语表自相矛盾"},
    "relation_fidelity": {"checks": ["C5", "C6", "C7", "C8", "C9"], "ablatable": False,
                          "effect": "始终开启：数字、单位、交叉引用、否定/限定、占位符"},
    "traceable_result": {"checks": ["C10", "C11"], "ablatable": False,
                         "effect": "始终开启：标记登记与 result 契约/统计/自述诚实性"},
    "alignment_complete": {"checks": ["C1", "C2"], "ablatable": False,
                           "effect": "始终开启：段号连续唯一、单元结构完备"},
}
FAILURE_CONDITIONS = [
    "仅对 locked 且 term_en 非空的术语强制；pending 术语只提示不拦截",
    "术语匹配按英文子串（大小写不敏感），词形变化（复数/派生）可能漏配",
    "数字/单位检查对 [!UNTRANSLATED] 单元跳过（未译单元由 C10/C11 管）",
    "否定/限定词表为启发式正则，同义改写可能漏报或误报，需人工复核清单兜底",
    "机制消融只证明「关掉术语强制后本校验器确实少拦一类缺陷」，不等于平台基础 Agent 白板对照",
]
HONEST_NOTE = ("本增益证据为同输入机制消融（同一校验器分别跑完整臂与 --ablate all 臂），"
               "不是平台白板对照；平台基础 Agent 与 Skill Agent 的对照由评测方生成。")


# ---------------------------------------------------------------- 夹具
def _fixture_paths(args):
    base = args.fixtures_dir or os.path.join(HERE, "..", "examples")
    return {
        "bilingual": args.bilingual or os.path.join(base, "bilingual.md"),
        "glossary": args.glossary or os.path.join(base, "glossary.csv"),
        "result": args.result or os.path.join(base, "result.json"),
        "case": args.case or os.path.join(base, "example-case.json"),
    }


def _load(paths):
    units = va.parse_bilingual(paths["bilingual"])
    glossary = va.load_glossary(paths["glossary"])
    with open(paths["result"], encoding="utf-8") as f:
        result = json.load(f)
    case = None
    if os.path.exists(paths["case"]):
        with open(paths["case"], encoding="utf-8") as f:
            case = json.load(f)
    return units, glossary, result, case


def _digest(paths):
    h = hashlib.sha256()
    for k in ("bilingual", "glossary"):
        with open(paths[k], "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:16]


def _run(units, glossary, result, case, ablate=None):
    problems, checks, gates, counts, stats = va.run_checks(
        units, glossary, result, case=case, ablate=ablate)
    return {"verdict": "pass" if not problems else "fail", "problems": problems,
            "failed_checks": sorted({c["id"] for c in checks if c["applied"] and c["match"] is False}),
            "checks_applied": counts["checks_applied"], "checks_total": counts["checks_total"],
            "checks_failed": counts["checks_failed"], "gates": gates}, counts, stats


# ---------------------------------------------------------------- 污染注入
def _u(units, uid):
    for x in units:
        if x["id"] == uid:
            return x
    raise KeyError(uid)


def _g(glossary, term):
    for x in glossary:
        if x.get("term_en") == term:
            return x
    raise KeyError(term)


def _mut_term(units, glossary, result):
    u = _u(units, "P1")
    u["tgt"] = u["tgt"].replace("吸附", "吸着")


def _mut_variant(units, glossary, result):
    u = _u(units, "F1")
    u["tgt"] = u["tgt"] + "（活性碳）"


def _mut_locked_no_zh(units, glossary, result):
    _g(glossary, "adsorption")["term_zh"] = ""


def _mut_glossary_status(units, glossary, result):
    _g(glossary, "pseudo-second-order")["status"] = "draft"


def _mut_drop_number(units, glossary, result):
    u = _u(units, "P1")
    u["tgt"] = u["tgt"].replace("120.5 mg/g", "120 mg/g")


def _mut_drop_unit(units, glossary, result):
    u = _u(units, "P1")
    u["tgt"] = u["tgt"].replace("mg/g", "")


def _mut_drop_xref(units, glossary, result):
    u = _u(units, "P1")
    u["tgt"] = u["tgt"].replace("图1", "1")


def _mut_drop_negation(units, glossary, result):
    u = _u(units, "P2")
    u["tgt"] = u["tgt"].replace("不受", "受")


def _mut_drop_hedge(units, glossary, result):
    u = _u(units, "P3")
    u["tgt"] = u["tgt"].replace("约为", "为").replace("这可能表明", "这表明")


def _mut_placeholder(units, glossary, result):
    u = _u(units, "P2")
    u["tgt"] = u["tgt"] + "⟪TERM_03⟫"


def _mut_marker_unregistered(units, glossary, result):
    result["uncertainty"] = []


def _mut_stats_inflated(units, glossary, result):
    result["stats"]["translated_units"] = 99


def _mut_verification_lie(units, glossary, result):
    result["verification"]["placeholder_leftover_count"] = 3


def _mut_dup_unit(units, glossary, result):
    units.append(copy.deepcopy(_u(units, "P2")))


def _mut_empty_tgt(units, glossary, result):
    _u(units, "P3")["tgt"] = ""


def _mut_missing_location(units, glossary, result):
    _u(units, "F1")["location"] = ""


def _mut_case_id(units, glossary, result):
    result["case_id"] = "other-case-999"


def _mut_status_invalid(units, glossary, result):
    result["status"] = "done"


def _mut_drop_required(units, glossary, result):
    result.pop("notes", None)


POLLUTIONS = [
    ("glossary_term_not_enforced", ["C3"], _mut_term, "术语不一致（adsorption 改译 吸着）"),
    ("glossary_banned_variant", ["C3"], _mut_variant, "禁用变体 活性碳 命中"),
    ("glossary_locked_missing_zh", ["C4"], _mut_locked_no_zh, "locked 术语缺译名"),
    ("glossary_status_invalid", ["C4"], _mut_glossary_status, "术语 status 非 locked/pending"),
    ("number_dropped", ["C5"], _mut_drop_number, "译文丢数字 120.5"),
    ("unit_dropped", ["C6"], _mut_drop_unit, "译文丢单位 mg/g"),
    ("xref_label_dropped", ["C7"], _mut_drop_xref, "译文丢交叉引用标签 图1"),
    ("negation_dropped", ["C8"], _mut_drop_negation, "译文丢否定 不受→受"),
    ("hedge_dropped", ["C8"], _mut_drop_hedge, "译文丢限定 约/可能"),
    ("placeholder_leftover", ["C9", "C11"], _mut_placeholder, "占位符 ⟪TERM_03⟫ 残留"),
    ("marker_unregistered", ["C10"], _mut_marker_unregistered, "[!UNCLEAR] 未登记 uncertainty"),
    ("stats_inflated", ["C11"], _mut_stats_inflated, "stats.translated_units 虚增"),
    ("verification_lie", ["C11"], _mut_verification_lie, "verification 自述与实测矛盾"),
    ("duplicate_unit_id", ["C1", "C11"], _mut_dup_unit, "段号重复 P2"),
    ("tgt_cleared_no_tag", ["C1"], _mut_empty_tgt, "译文为空且未标 [!UNTRANSLATED]"),
    ("location_missing", ["C2"], _mut_missing_location, "单元缺原文定位"),
    ("case_id_mismatch", ["C11"], _mut_case_id, "case_id 与输入不一致"),
    ("status_invalid", ["C11"], _mut_status_invalid, "status 取值非法 done"),
    ("required_field_missing", ["C11"], _mut_drop_required, "缺少契约字段 notes"),
]


def _pollution(base_units, base_glossary, base_result, case):
    rows = []
    full_caught = degraded_caught = 0
    ablation_only = []
    for name, targets, fn, desc in POLLUTIONS:
        u, g, r = copy.deepcopy(base_units), copy.deepcopy(base_glossary), copy.deepcopy(base_result)
        try:
            fn(u, g, r)
        except Exception as e:  # noqa: BLE001
            rows.append({"name": name, "desc": desc, "targets": targets, "error": str(e),
                         "full_caught": False, "degraded_caught": False})
            continue
        fres, _, _ = _run(u, g, r, case, ablate=None)
        dres, _, _ = _run(u, g, r, case, ablate="all")
        fc = all(t in fres["failed_checks"] for t in targets)
        dc = any(t in dres["failed_checks"] for t in targets)
        if fc:
            full_caught += 1
        if dc:
            degraded_caught += 1
        if fc and not dc:
            ablation_only.append(name)
        rows.append({"name": name, "desc": desc, "targets": targets,
                     "full_caught": fc, "degraded_caught": dc,
                     "full_failed_checks": fres["failed_checks"],
                     "degraded_failed_checks": dres["failed_checks"]})
    return {"defects_total": len(POLLUTIONS), "caught_by_full_arm": full_caught,
            "caught_by_degraded_arm": degraded_caught,
            "ablation_only_caught": ablation_only, "cases": rows}


# ---------------------------------------------------------------- 边界
def _cli(argv):
    p = subprocess.run([sys.executable, VERIFY_SCRIPT] + argv, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _boundaries(paths):
    out = []

    def rec(name, ok, expect, detail=""):
        out.append({"name": name, "ok": bool(ok), "expect": expect, "detail": str(detail)[:200]})

    try:
        units, glossary, result, case = _load(paths)
        res, counts, _ = _run(units, glossary, result, case)
        rec("clean_baseline_pass", res["verdict"] == "pass" and counts["checks_passed"] == 11,
            "verdict=pass, 11/11", "%s %s/%s" % (res["verdict"], counts["checks_passed"], counts["checks_total"]))
        res2, _, _ = _run(units, glossary, result, case)
        rec("deterministic_twice", json.dumps(res, sort_keys=True) == json.dumps(res2, sort_keys=True),
            "两次运行结果逐字节一致", "equal")
        dres, dc, _ = _run(units, glossary, result, case, ablate="all")
        rec("ablation_disclosed", dres["gates"].get("glossary_enforced") == "skipped_ablation"
            and dc["checks_applied"] == 9 and dres["gates"].get("relation_fidelity") == "enforced",
            "消融臂 9/11 生效，glossary_enforced=skipped_ablation",
            "applied=%d gates=%s" % (dc["checks_applied"], dres["gates"]))
    except Exception as e:  # noqa: BLE001
        rec("clean_baseline_pass", False, "verdict=pass, 11/11", "exception %s" % e)
        return out

    tmp = tempfile.mkdtemp(prefix="translate_gain_")
    try:
        rc, txt = _cli(["--bilingual", os.path.join(tmp, "missing.md"), "--glossary", paths["glossary"],
                        "--result", paths["result"], "--json"])
        rec("missing_bilingual_exit0", rc == 0 and '"verdict": "fail"' in txt and "C0" in txt,
            "缺双语文件 rc=0 且 verdict=fail", "rc=%d" % rc)

        rc, txt = _cli(["--bilingual", paths["bilingual"], "--glossary", os.path.join(tmp, "missing.csv"),
                        "--result", paths["result"], "--json"])
        rec("missing_glossary_exit0", rc == 0 and '"verdict": "fail"' in txt,
            "缺术语表 rc=0 且 verdict=fail", "rc=%d" % rc)

        bad = os.path.join(tmp, "bad_result.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        rc, txt = _cli(["--bilingual", paths["bilingual"], "--glossary", paths["glossary"],
                        "--result", bad, "--json"])
        rec("malformed_result_exit0", rc == 0 and '"verdict": "fail"' in txt,
            "坏 result.json rc=0 且 verdict=fail", "rc=%d" % rc)

        empty = os.path.join(tmp, "empty.md")
        with open(empty, "w", encoding="utf-8") as f:
            f.write("")
        rc, txt = _cli(["--bilingual", empty, "--glossary", paths["glossary"],
                        "--result", paths["result"], "--json"])
        rec("empty_bilingual_exit0", rc == 0 and '"verdict": "fail"' in txt,
            "空双语文件 rc=0 且 verdict=fail", "rc=%d" % rc)

        rc, _ = _cli(["--bogus-flag", "x", "--bilingual", paths["bilingual"]])
        rec("unknown_args_exit0", rc == 0, "未知参数 rc=0", "rc=%d" % rc)

        rc0, _ = _cli(["--bilingual", empty, "--glossary", paths["glossary"], "--result", paths["result"], "--json"])
        rc1, _ = _cli(["--bilingual", empty, "--glossary", paths["glossary"], "--result", paths["result"],
                       "--json", "--strict-exit"])
        rec("strict_exit_optional", rc0 == 0 and rc1 == 1, "默认 rc=0；--strict-exit 时 fail→rc=1",
            "default=%d strict=%d" % (rc0, rc1))

        rc, txt = _cli(["--bilingual", paths["bilingual"], "--glossary", paths["glossary"],
                        "--result", paths["result"], "--case", paths["case"], "--mode", "glossary", "--json"])
        ok = rc == 0 and '"checks_applied": 2' in txt and '"checks_failed": 0' in txt
        rec("mode_subset_glossary", ok, "--mode glossary 只跑 C3/C4 且通过", "rc=%d" % rc)

        sink = io.StringIO()
        with redirect_stdout(sink):
            va.run_checks([], [], None, case=None)
        rec("empty_inputs_no_exception", True, "run_checks 空输入不抛异常", "ok")
    except Exception as e:  # noqa: BLE001
        rec("boundaries_exception", False, "全部边界通过", "%s: %s" % (type(e).__name__, e))
    return out


# ---------------------------------------------------------------- 汇总
def _selftest(paths):
    units, glossary, result, case = _load(paths)
    fres, fcounts, fstats = _run(units, glossary, result, case)
    dres, dcounts, _ = _run(units, glossary, result, case, ablate="all")
    pollution = _pollution(units, glossary, result, case)
    boundaries = _boundaries(paths)
    base_ok = fres["verdict"] == "pass" and fcounts["checks_passed"] == 11
    bpass = sum(1 for b in boundaries if b["ok"])
    ok = (base_ok and pollution["caught_by_full_arm"] == pollution["defects_total"]
          and pollution["caught_by_degraded_arm"] < pollution["caught_by_full_arm"]
          and bpass == len(boundaries))
    selftest = {
        "baseline": {"verdict": fres["verdict"], "checks_passed": fcounts["checks_passed"],
                     "checks_total": fcounts["checks_total"], "gates": fres["gates"],
                     "terminology": fstats.get("terminology", {})},
        "pollution_ablation": pollution,
        "boundaries": boundaries,
        "boundaries_passed": bpass, "boundaries_total": len(boundaries),
    }
    delivery = {
        "full": {"verdict": fres["verdict"], "checks_applied": fcounts["checks_applied"],
                 "checks_failed": fcounts["checks_failed"], "gates": fres["gates"],
                 "terminology": fstats.get("terminology", {})},
        "degraded": {"verdict": dres["verdict"], "checks_applied": dcounts["checks_applied"],
                     "checks_failed": dcounts["checks_failed"], "gates": dres["gates"]},
        "delta": {"checks_applied": dcounts["checks_applied"] - fcounts["checks_applied"],
                  "gates_skipped": [g for g, v in dres["gates"].items() if v == "skipped_ablation"]},
    }
    ev = {
        "available": True, "tool": TOOL, "mode": "mechanism_ablation",
        "mechanism": MECHANISM, "ablation_flag": ABLATION_FLAG, "disabled_checks": DISABLED_CHECKS,
        "mechanism_map": MECHANISM_MAP, "failure_conditions": FAILURE_CONDITIONS,
        "input_digest_sha256_16": _digest(paths),
        "full_arm": delivery["full"], "degraded_arm": delivery["degraded"], "delta": delivery["delta"],
        "pollution_selftest": {"defects_total": pollution["defects_total"],
                               "caught_by_full_arm": pollution["caught_by_full_arm"],
                               "caught_by_degraded_arm": pollution["caught_by_degraded_arm"],
                               "ablation_only_caught": pollution["ablation_only_caught"]},
        "boundaries_selftest": {"passed": bpass, "total": len(boundaries)},
        "honest_note": HONEST_NOTE,
    }
    return {"verdict": "pass" if ok else "fail", "tool": TOOL, "mode": "delivery_ablation+selftest",
            "selftest": selftest, "delivery": delivery, "gain_evidence": ev}


def main(argv=None):
    ap = argparse.ArgumentParser(description="译文核验器机制消融/污染注入自检")
    ap.add_argument("--bilingual", default=None)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--result", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--fixtures-dir", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--emit-into", action="store_true")
    try:
        args, _ = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    except SystemExit:
        return 0
    doc = None
    try:
        paths = _fixture_paths(args)
        res = _selftest(paths)
        print("gain_probe: verdict=%s full=%s degraded=%s pollution %d/%d vs %d/%d boundaries %d/%d"
              % (res["verdict"], res["delivery"]["full"]["verdict"], res["delivery"]["degraded"]["verdict"],
                 res["selftest"]["pollution_ablation"]["caught_by_full_arm"],
                 res["selftest"]["pollution_ablation"]["defects_total"],
                 res["selftest"]["pollution_ablation"]["caught_by_degraded_arm"],
                 res["selftest"]["pollution_ablation"]["defects_total"],
                 res["selftest"]["boundaries_passed"], res["selftest"]["boundaries_total"]))
        if args.emit_into and os.path.exists(paths["result"]):
            try:
                with open(paths["result"], encoding="utf-8") as f:
                    doc = json.load(f)
                if isinstance(doc, dict):
                    doc["gain_evidence"] = res["gain_evidence"]
                    with open(paths["result"], "w", encoding="utf-8") as f:
                        json.dump(doc, f, ensure_ascii=False, indent=1)
                else:
                    print("[gain_probe] result.json 顶层不是对象，跳过 emit-into")
            except Exception as e:  # noqa: BLE001
                print("[gain_probe] emit-into 失败: %s" % e)
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[gain_probe] 写 --out 失败: %s" % e)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print("gain_probe: verdict=fail error=%s: %s" % (type(e).__name__, e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
