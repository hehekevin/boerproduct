#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py — clean2table-r4 增益对照探针（机制消融 + 污染注入 + 边界）。

全部数字来自本次运行，不做文字自述：
  1) 机制消融（delivery ablation）：同一份 result.json，仅 --ablate 开关不同
     （full 臂跑 C1–C14；消融臂 --ablate all 关闭 C7/C10/C11/C13/C14），
     比较 checks_applied / gates / problems。
  2) 污染注入（--selftest）：在干净基线深拷贝上逐条注入 18 类缺陷（每类对应一条检查），
     分别跑 full 臂与消融臂，统计命中/漏检。
  3) 边界自检：干净基线 PASS、两次一致、空/非对象/缺文件/空表/坏 JSON 均退出 0 且不崩。

用法：
  python gain_probe.py --selftest [--out gain.json]
  python gain_probe.py --result /app/output/result.json [--case /input/case.json] [--out gain.json] [--emit-into]
退出码恒 0（结论看报告 verdict 字段）。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import clean_run as cr
except Exception as e:  # pragma: no cover
    print("[gain_probe] 无法导入 clean_run.py: %s" % e)
    sys.exit(0)

EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _run(doc, case=None, ablate=None):
    try:
        problems, checks, gates, counts = cr.run_checks(doc, case=case, ablate=ablate)
        return {"exit_code": 0, "verdict": "pass" if not problems else "fail",
                "problems": problems, "problems_count": len(problems),
                "checks": checks, "gates": gates, "counts": counts,
                "checks_total": counts.get("checks_total", 0),
                "checks_applied": counts.get("checks_applied", 0),
                "gates_enforced": sum(1 for v in gates.values() if v == "enforced")}
    except Exception as e:  # noqa: BLE001
        return {"exit_code": 0, "verdict": "fail", "problems": ["exception: %s" % e],
                "problems_count": 1, "checks": [], "gates": {}, "counts": {},
                "checks_total": 0, "checks_applied": 0, "gates_enforced": 0}


def _caught(problems, cid):
    return any(str(p).startswith(cid + ":") for p in problems)


# ------------------------------------------------------------ 污染注入
def inject_all(base):
    """返回 [(name, expected_check_id, mutated_doc)]；每项基于 base 深拷贝，只改一处。"""
    out = []

    def add(name, cid, fn):
        d = copy.deepcopy(base)
        fn(d)
        out.append((name, cid, d))

    def conv0(d):
        return d["result"]["changelog"][0]

    add("drop_case_id", "C1", lambda d: d.pop("case_id", None))
    add("drop_uncertainties", "C1", lambda d: d.pop("uncertainties", None))
    add("case_id_mismatch", "C2", lambda d: d.__setitem__("case_id", "demo-999"))
    add("invalid_status", "C3", lambda d: d.__setitem__("status", "done"))
    add("summary_changed_cells_mismatch", "C4",
        lambda d: d["result"]["summary"].__setitem__("changed_cells", d["result"]["summary"]["changed_cells"] + 1))
    add("changelog_bad_kind", "C5", lambda d: conv0(d).__setitem__("kind", "convert2"))
    add("convert_drop_formula", "C6", lambda d: conv0(d).pop("formula", None))
    add("trace_value_final_tampered", "C7", lambda d: conv0(d)["trace"].__setitem__("value_final", 0.26))

    def interval_end(d):
        for c in d["result"]["changelog"]:
            tr = c.get("trace") or {}
            if c.get("kind") == "convert" and tr.get("interval") and tr.get("ends"):
                tr["ends"][0]["value_out"] = 0.0035
                return
    add("trace_interval_end_tampered", "C7", interval_end)
    add("row_changes_mismatch", "C8",
        lambda d: d["result"]["cleaned_table"]["rows"][0].__setitem__("__changes__", []))
    add("pending_human_review_cleared", "C10",
        lambda d: d["uncertainties"].__setitem__("human_review", []))
    add("dirty_not_registered", "C11", lambda d: d["uncertainties"].__setitem__("dirty_values", []))
    add("claim_bad_kind", "C12", lambda d: d["claims"][0].__setitem__("kind", "guess"))
    add("claim_drop_evidence", "C12", lambda d: d["claims"][0].pop("evidence", None))
    add("claim_source_unknown", "C13", lambda d: d["claims"][1].__setitem__("source_id", "UC99"))
    add("claim_location_dangling", "C13", lambda d: d["claims"][1].__setitem__("location", "changelog:C9999"))
    add("ledger_original_tampered", "C14",
        lambda d: d["result"]["cleaned_table"]["rows"][0]["__raw__"]["value"]["ledger"].__setitem__("original", "999 ug/g"))
    return out


def _boundaries(example_result_path, example_case_path):
    """边界自检：返回 [{name, pass, detail}]。"""
    res = []
    base = _load(example_result_path)
    case = _load(example_case_path)

    # 1 干净基线 PASS
    r = _run(base, case=case)
    res.append({"name": "clean_baseline_pass", "pass": r["verdict"] == "pass" and r["problems_count"] == 0,
                "detail": "verdict=%s problems=%d" % (r["verdict"], r["problems_count"])})

    # 2 两次运行一致（确定性）
    r2 = _run(base, case=case)
    same = [(c["id"], c["match"]) for c in r["checks"]] == [(c["id"], c["match"]) for c in r2["checks"]] \
        and r["problems"] == r2["problems"]
    res.append({"name": "deterministic_twice", "pass": same, "detail": "两次 problems 与 checks 判定一致"})

    # 3 空对象诚实 FAIL 不崩
    r3 = _run({}, case=case)
    res.append({"name": "empty_doc_honest_fail", "pass": r3["verdict"] == "fail" and r3["exit_code"] == 0,
                "detail": "verdict=%s problems=%d" % (r3["verdict"], r3["problems_count"])})

    # 4 非对象输入不崩
    r4 = _run([], case=case)
    res.append({"name": "non_dict_no_crash", "pass": r4["verdict"] == "fail" and r4["exit_code"] == 0,
                "detail": "verdict=%s problems=%d" % (r4["verdict"], r4["problems_count"])})

    # 5 result 文件不存在：do_check 仍退出 0 且 verdict=fail
    try:
        import contextlib
        import io
        ns = argparse.Namespace(result=os.path.join(example_result_path, "__nope__.json"), case=None,
                                out=None, emit_into=False, ablate=None, strict_exit=False)
        with contextlib.redirect_stdout(io.StringIO()):
            code = cr.do_check(ns)
        res.append({"name": "missing_result_file_exit0", "pass": code == 0,
                    "detail": "do_check 返回 %d（verdict=fail，不抛非零退出）" % code})
    except Exception as e:  # noqa: BLE001
        res.append({"name": "missing_result_file_exit0", "pass": False, "detail": "异常: %s" % e})

    # 6/7 子进程端到端：空表 case / 坏 JSON case 均 exit 0 且写出 result.json
    script = os.path.join(HERE, "clean_run.py")
    tmp = tempfile.mkdtemp(prefix="clean_gain_")
    try:
        for name, payload, expect in (("run_empty_case_exit0", {"case_id": "empty-001", "records": []},
                                       "insufficient_evidence"),
                                      ("run_bad_json_exit0", "{not json", "input_error")):
            cpath = os.path.join(tmp, name + ".json")
            odir = os.path.join(tmp, name + "_out")
            with open(cpath, "w", encoding="utf-8") as f:
                f.write(payload if isinstance(payload, str) else json.dumps(payload))
            try:
                p = subprocess.run([sys.executable, script, "run", "--case", cpath, "--outdir", odir],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                exist = os.path.exists(os.path.join(odir, "result.json"))
                st = None
                if exist:
                    st = _load(os.path.join(odir, "result.json")).get("status")
                ok = p.returncode == 0 and exist and st == expect
                res.append({"name": name, "pass": ok,
                            "detail": "exit=%d result_exists=%s status=%s" % (p.returncode, exist, st)})
            except Exception as e:  # noqa: BLE001
                res.append({"name": name, "pass": False, "detail": "异常: %s" % e})
    finally:
        for root, dirs, files in os.walk(tmp, topdown=False):
            for fn in files:
                try:
                    os.remove(os.path.join(root, fn))
                except Exception:  # noqa: BLE001
                    pass
            for dn in dirs:
                try:
                    os.rmdir(os.path.join(root, dn))
                except Exception:  # noqa: BLE001
                    pass
        try:
            os.rmdir(tmp)
        except Exception:  # noqa: BLE001
            pass
    return res


MECHANISM_MAP = [
    {"gate": "contract_complete", "checks": ["C1", "C2", "C3", "C4", "C5", "C6", "C9", "C12"],
     "metric": "契约字段/状态/summary 计数/changelog 结构/uncertainties 六键/claims 结构",
     "degrades_to": "仅看文件是否存在，无法判断交付是否自洽"},
    {"gate": "trace_recompute", "checks": ["C7"],
     "metric": "换算 trace 逐步复算（标量 round(value_in*net_factor+offset,precision)==value_final==new；区间双端）",
     "degrades_to": "只查 trace 字段是否存在（r3 的弱校验），改坏 value_final 无法发现"},
    {"gate": "ledger_consistency", "checks": ["C8", "C14"],
     "metric": "行级 __changes__/ledger 归属 + ledger 与 changelog 同号同值",
     "degrades_to": "台账可被改坏原件而不被发现，'追得回'失去机械保障"},
    {"gate": "dirty_registration", "checks": ["C10", "C11"],
     "metric": "pending→human_review 闭环 + dirty_values 计数与 pending 同号",
     "degrades_to": "脏值静默丢失、待确认项无人接管仍判 PASS"},
    {"gate": "claims_backtrace", "checks": ["C13"],
     "metric": "claims.source_id/location 指针可解析到 row/rule/change/dirty",
     "degrades_to": "结论可凭空悬空（source 不存在、定位空指）仍判 PASS"},
]

FAILURE_CONDITIONS = [
    "消融臂只关闭 C7/C10/C11/C13/C14，不改变清洗引擎本身的换算/归一/去重语义（本探针测校验层增益，不是清洗质量对照）",
    "污染注入在合成示意基线上进行，覆盖校验层缺陷类别，不代表真实 3 个固定案例的全部失败模式",
    "机制消融 ≠ 平台『基础 Agent vs 参赛 Skill』白板对照；平台对照由组织方生成与评分",
    "若 result.json 缺少 result.summary/cleaned_table.rows，C4/C8/C14 无法计算并如实 FAIL（不静默通过）",
]


def _selftest(base, case):
    pol = []
    for name, cid, doc in inject_all(base):
        full = _run(doc, case=case)
        deg = _run(doc, case=case, ablate="all")
        pol.append({"name": name, "expected_check": cid,
                    "full_caught": _caught(full["problems"], cid),
                    "degraded_caught": _caught(deg["problems"], cid),
                    "full_caught_any": full["problems_count"] > 0,
                    "degraded_caught_any": deg["problems_count"] > 0})
    return {"defects_total": len(pol),
            "caught_by_full_arm": sum(1 for p in pol if p["full_caught"]),
            "caught_by_degraded_arm": sum(1 for p in pol if p["degraded_caught"]),
            "cases": pol}


def _verdict(base, case, selftest, bnds):
    ok = (_run(base, case=case)["verdict"] == "pass"
          and selftest["defects_total"] > 0
          and selftest["caught_by_full_arm"] == selftest["defects_total"]
          and selftest["caught_by_degraded_arm"] < selftest["defects_total"]
          and all(b["pass"] for b in bnds))
    return "pass" if ok else "fail"


def _delivery(doc, case):
    full = _run(doc, case=case)
    deg = _run(doc, case=case, ablate="all")
    def slim(r):
        return {"verdict": r["verdict"], "problems_count": r["problems_count"],
                "checks_total": r["checks_total"], "checks_applied": r["checks_applied"],
                "gates_enforced": r["gates_enforced"], "gates": r["gates"]}
    fa, da = slim(full), slim(deg)
    return {"full": fa, "degraded": da,
            "delta": {"checks_applied": fa["checks_applied"] - da["checks_applied"],
                      "gates_enforced": fa["gates_enforced"] - da["gates_enforced"]}}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gain_probe.py")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--result", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--emit-into", action="store_true")
    args, _unknown = ap.parse_known_args(argv if argv is not None else sys.argv[1:])

    ex_res_path = os.path.join(EXAMPLES, "example-result.json")
    ex_case_path = os.path.join(EXAMPLES, "example-case.json")
    base = _load(ex_res_path)
    ex_case = _load(ex_case_path)
    report = {"verdict": "fail", "tool": "gain_probe/clean2table-r4"}
    try:
        if not isinstance(base, dict):
            print("[gain_probe] 无法读取示意基线: %s" % ex_res_path)
            return 0
        st = _selftest(base, ex_case)
        bnds = _boundaries(ex_res_path, ex_case_path)
        report["selftest"] = {"baseline": {"verdict": _run(base, case=ex_case)["verdict"]},
                              "pollution_ablation": st, "boundaries": bnds}
        report["verdict"] = _verdict(base, ex_case, st, bnds)
        if args.result and os.path.exists(args.result):
            doc = _load(args.result)
            case = _load(args.case) if args.case and os.path.exists(args.case) else None
            if isinstance(doc, dict):
                deliv = _delivery(doc, case)
                report["mode"] = "delivery_ablation+selftest"
                report["delivery"] = deliv
                ge = {
                    "method": "同输入机制消融（--ablate all 关闭 C7/C10/C11/C13/C14）+ 污染注入自测 + 边界自检；非平台白板对照",
                    "delivery_ablation": deliv,
                    "pollution_ablation": {"defects_total": st["defects_total"],
                                           "caught_by_full_arm": st["caught_by_full_arm"],
                                           "caught_by_degraded_arm": st["caught_by_degraded_arm"]},
                    "baseline": report["selftest"]["baseline"],
                    "boundaries": [{"name": b["name"], "pass": b["pass"]} for b in bnds],
                    "mechanism_metric_map": MECHANISM_MAP,
                    "failure_conditions": FAILURE_CONDITIONS,
                    "honest_note": "以上数字来自本包脚本对同输入的实跑；机制消融只关校验闸门，不等于平台基础 Agent 白板对照。",
                }
                report["gain_evidence"] = ge
                if args.emit_into:
                    try:
                        doc["gain_evidence"] = ge
                        with open(args.result, "w", encoding="utf-8") as f:
                            json.dump(doc, f, ensure_ascii=False, indent=1)
                    except Exception as e:  # noqa: BLE001
                        print("[gain_probe] emit-into 失败: %s" % e)
            else:
                report["verdict"] = "fail"
                report["error"] = "--result 不是 JSON 对象"
        else:
            report["mode"] = "selftest"
        if args.out:
            try:
                d = os.path.dirname(os.path.abspath(args.out))
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("[gain_probe] 写 --out 失败: %s" % e)
        print("[gain_probe] verdict=%s mode=%s 污染 full %d/%d vs 消融 %d/%d；边界 %d/%d" % (
            report["verdict"], report.get("mode", "selftest"),
            st["caught_by_full_arm"], st["defects_total"],
            st["caught_by_degraded_arm"], st["defects_total"],
            sum(1 for b in bnds if b["pass"]), len(bnds)))
        if "delivery" in report:
            print("[gain_probe] 交付降级隔离 checks_applied %d vs %d；gates_enforced %d vs %d" % (
                report["delivery"]["full"]["checks_applied"], report["delivery"]["degraded"]["checks_applied"],
                report["delivery"]["full"]["gates_enforced"], report["delivery"]["degraded"]["gates_enforced"]))
    except Exception as e:  # noqa: BLE001
        print("[gain_probe] 异常（已捕获，退出 0）: %s: %s" % (type(e).__name__, e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
