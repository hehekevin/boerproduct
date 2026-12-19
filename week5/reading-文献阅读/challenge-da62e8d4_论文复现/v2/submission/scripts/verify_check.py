#!/usr/bin/env python3
"""verify_check.py (v2) — 复现验算结果机械校验器（repro-verify）。

校验 result.json 业务逻辑并输出可机读的三元组记录：
  C1 契约字段   C2 result 非空对象   C3 参数三类来源   C4 候选运行记录
  C5 指标成对与容差非空   C6 recomputable 缺什么   C7 容差复算一致（双向）
  C8 事前容差声明一致   C9 归因与结论分级   C10 claims 覆盖与字段
  C11 证据引文逐字回证   C12 环境快照

铁律：**任何路径退出码恒 0**（含参数错误、文件缺失、JSON 坏、内容级 FAIL）。
成败只看报告里的 `verdict`（pass / fail）；`--ablate all` 关闭可消融闸门供 gain_probe 对照；
`--emit-into` 把 `{gates, checks, verdict, problems}` 写回 result.json.verification。

用法：
  python verify_check.py --result /app/output/result.json --case /input/case.json \
      [--input-root /input] [--tolerances /app/work/declared_tolerances.json] \
      [--out /app/work/verify_check.json] [--ablate all] [--emit-into]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

SRC_CLASS = {"paper_explicit", "code_inferred", "self_set"}
ATTRIBUTION = {"environment", "data", "implementation", "paper_underspecification"}
VERDICTS = {"reproduced", "partially_reproduced", "not_reproduced", "cannot_verify"}
STATUS_OK = {"answered", "partial", "insufficient_evidence", "input_error"}
CONTRACT_KEYS = ("status", "result", "claims", "uncertainties")
# 可被 --ablate all 关闭的闸门（机制消融用；结构性闸门 C1-C6/C9/C12 始终保留）
ABLATABLE = {"C7", "C8", "C10", "C11"}
TEXT_EXT = {".json", ".md", ".txt", ".csv", ".tsv", ".py", ".tex", ".html", ".htm", ".xml", ".yaml", ".yml", ".log"}
MAX_MATERIAL_BYTES = 8 * 1024 * 1024


def parse_tol(tol):
    """解析 '±1%' / '±0.5' / '1%' → (mode, value)。失败返回 None。"""
    try:
        if not tol or not isinstance(tol, str):
            return None
        # 容忍后缀注释（如 '±10%（事前声明）'）：取开头的 ±数值% 作为容差
        m = re.match(r"^\s*[±+\-]?\s*([\d.]+)\s*(%?)", tol.strip())
        if not m:
            return None
        return ("rel" if m.group(2) == "%" else "abs", float(m.group(1)))
    except Exception:
        return None


def tol_match(pv, cv, tol_str):
    """按容差机械复算 |pv-cv|<=tol；无法解析返回 None。"""
    tol = parse_tol(tol_str)
    if not tol:
        return None
    try:
        mode, v = tol
        diff = abs(float(pv) - float(cv))
        if mode == "rel":
            return diff <= v / 100.0 * max(abs(float(pv)), 1e-12)
        return diff <= v
    except Exception:
        return None


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def load_material(input_root, exclude=None):
    """收集材料文本（归一化空白），返回 (blob, n_files)。不可得返回 ("", 0)。
    exclude: 需排除的绝对路径集合（被校验的 result 自身不入证据池，避免自己回证自己）。"""
    chunk, n, total = [], 0, 0
    if not input_root or not os.path.isdir(input_root):
        return "", 0
    ex = {os.path.abspath(x) for x in (exclude or [])}
    for r, ds, fs in os.walk(input_root):
        ds[:] = [d for d in ds if d not in ("__pycache__", ".git", "node_modules")]
        for f in fs:
            p = os.path.join(r, f)
            if os.path.abspath(p) in ex:
                continue
            if os.path.splitext(f)[1].lower() not in TEXT_EXT:
                continue
            try:
                if os.path.getsize(p) > 512 * 1024:
                    continue
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    t = fh.read()
                chunk.append(norm_ws(t))
                n += 1
                total += len(t)
                if total > MAX_MATERIAL_BYTES:
                    break
            except Exception:
                continue
        if total > MAX_MATERIAL_BYTES:
            break
    return "\n".join(chunk), n


def load_tolerances(path):
    """读事前容差声明；支持 dict / {tolerances:dict|list} / list。失败返回 None。"""
    try:
        if not path or not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            d = json.load(f)
    except Exception:
        return None
    out = {}
    try:
        if isinstance(d, dict) and isinstance(d.get("tolerances"), list):
            for it in d["tolerances"]:
                if isinstance(it, dict) and it.get("metric"):
                    out[str(it["metric"])] = it
        elif isinstance(d, dict) and isinstance(d.get("tolerances"), dict):
            for k, v in d["tolerances"].items():
                out[str(k)] = v
        elif isinstance(d, dict):
            for k, v in d.items():
                if not str(k).startswith("_"):
                    out[str(k)] = v
        elif isinstance(d, list):
            for it in d:
                if isinstance(it, dict) and it.get("metric"):
                    out[str(it["metric"])] = it
    except Exception:
        return None
    return out or None


def _tol_value(rec):
    if isinstance(rec, dict):
        for k in ("tolerance", "tol", "value"):
            if rec.get(k) not in (None, ""):
                return str(rec.get(k))
        return ""
    return str(rec or "")


def run_checks(res, input_root=None, tolerances_path=None, ablate=None, exclude_paths=None):
    """核心校验：返回 (problems, warnings, checks, gates, counts)。永不抛异常。"""
    problems, warnings, checks = [], [], []
    gates = {}

    def add(cid, item, expected, ok, note="", enabled=True):
        applied = bool(enabled)
        match = None if not applied else (True if ok else False)
        checks.append({"id": cid, "item": item, "expected": expected, "applied": applied,
                       "match": match, "note": note if applied else "ablation:disabled"})
        if applied and ok is False:
            problems.append("%s:%s %s" % (cid, item, note or "不符"))

    def ab(cid):
        return not (ablate == "all" and cid in ABLATABLE)

    counts = {}
    try:
        if not isinstance(res, dict):
            res = {}
        # C1 契约字段
        missing = [k for k in CONTRACT_KEYS if k not in res]
        why = ""
        if missing:
            why = "缺少契约字段: %s" % ",".join(missing)
        elif res.get("status") not in STATUS_OK:
            why = "status 非法: %r" % (res.get("status"),)
        elif not res.get("case_id"):
            why = "缺少 case_id"
        add("C1", "contract_fields", "case_id/status/result/claims/uncertainties 齐全且 status 合法",
            not why, why)

        inner = res.get("result") if isinstance(res.get("result"), dict) else {}
        add("C2", "result_object", "result 为非空对象", bool(inner),
            "" if inner else "result 为空或非对象")

        # C3 参数表
        params = inner.get("parameters") if isinstance(inner.get("parameters"), list) else []
        p_bad = []
        for i, p in enumerate(params):
            if not isinstance(p, dict):
                p_bad.append("parameters[%d] 非对象" % i)
                continue
            sc = p.get("source_class")
            if sc not in SRC_CLASS:
                p_bad.append("parameters[%d] source_class 非法: %r" % (i, sc))
            if sc == "self_set" and not (str(p.get("source_location") or "").strip()
                                         or str(p.get("conflict") or "").strip()):
                p_bad.append("parameters[%d] self_set 缺理由" % i)
            if p.get("recomputable") is False and not str(p.get("missing_for_recompute") or "").strip():
                p_bad.append("parameters[%d] recomputable=false 但缺 missing_for_recompute" % i)
        add("C3", "parameters", "source_class 三类枚举 / self_set 有理由 / 不可复算写明缺什么",
            not p_bad, "; ".join(p_bad[:3]))

        # C4 候选运行记录
        ran_ids, c_bad = set(), []
        cands = inner.get("candidates") if isinstance(inner.get("candidates"), list) else []
        for c in cands:
            if not isinstance(c, dict):
                c_bad.append("candidates 含非对象")
                continue
            cid = str(c.get("candidate_id"))
            if c.get("ran"):
                ran_ids.add(cid)
                if not str(c.get("run_log") or "").strip():
                    c_bad.append("候选 %s ran=true 但 run_log 为空" % cid)
            elif not c.get("failure_stage"):
                c_bad.append("候选 %s ran=false 但缺 failure_stage" % cid)
        mcs = inner.get("metric_checks") if isinstance(inner.get("metric_checks"), list) else []
        has_numbers = False
        for i, mc in enumerate(mcs):
            if not isinstance(mc, dict):
                continue
            cid = str(mc.get("candidate_id") or "")
            if mc.get("computed_value") is not None and cid and cid not in ran_ids:
                c_bad.append("metric_checks[%d] 候选 %s 未运行却有 computed_value" % (i, cid))
        add("C4", "candidates_run", "候选 ran 记录完整；未运行的候选不得有 computed_value", not c_bad,
            "; ".join(c_bad[:3]))

        # C5 指标成对 + 容差非空
        m_bad = []
        for i, mc in enumerate(mcs):
            if not isinstance(mc, dict):
                m_bad.append("metric_checks[%d] 非对象" % i)
                continue
            pv, cv = mc.get("paper_value"), mc.get("computed_value")
            if pv is not None or cv is not None:
                has_numbers = True
            if (pv is None) ^ (cv is None):
                m_bad.append("metric_checks[%d] paper_value/computed_value 只填一个" % i)
            if not str(mc.get("tolerance") or "").strip():
                m_bad.append("metric_checks[%d] 缺事前容差声明" % i)
        add("C5", "metric_pair_and_tolerance", "paper_value 与 computed_value 成对；每行带 tolerance",
            not m_bad, "; ".join(m_bad[:3]))

        # C6 指标行 recomputable=false 需 missing
        q_bad = [("metric_checks[%d] recomputable=false 但缺 missing_for_recompute" % i)
                 for i, mc in enumerate(mcs)
                 if isinstance(mc, dict) and mc.get("recomputable") is False
                 and not str(mc.get("missing_for_recompute") or "").strip()]
        add("C6", "metric_missing_for_recompute", "不可复算的指标行写明缺什么材料", not q_bad,
            "; ".join(q_bad[:3]))

        # C7 容差复算一致（双向）
        t_bad = []
        for i, mc in enumerate(mcs):
            if not isinstance(mc, dict):
                continue
            pv, cv, wt = mc.get("paper_value"), mc.get("computed_value"), mc.get("within_tolerance")
            if pv is None or cv is None or wt is None:
                continue
            mech = tol_match(pv, cv, mc.get("tolerance"))
            if mech is None:
                t_bad.append("metric_checks[%d] tolerance 无法解析: %r" % (i, mc.get("tolerance")))
            elif bool(wt) != bool(mech):
                t_bad.append("metric_checks[%d] within_tolerance=%s 与复算(%s)不一致: %s vs %s 容差 %s"
                             % (i, wt, mech, pv, cv, mc.get("tolerance")))
        add("C7", "tolerance_recompute", "within_tolerance 必须等于 |paper-computed|<=tolerance 的机械复算",
            not t_bad, "; ".join(t_bad[:3]), enabled=ab("C7"))
        gates["tolerance_recompute"] = "enforced" if ab("C7") else "skipped_ablation"

        # C8 事前容差声明一致
        decl = load_tolerances(tolerances_path)
        if not ab("C8"):
            add("C8", "tolerance_declared", "metric_checks.tolerance 与事前声明文件一致", True, "", enabled=False)
            gates["tolerance_declared"] = "skipped_ablation"
        elif not decl:
            add("C8", "tolerance_declared", "metric_checks.tolerance 与事前声明文件一致", True,
                "", enabled=False)
            gates["tolerance_declared"] = "skipped_not_provided"
        else:
            d_bad = []
            for i, mc in enumerate(mcs):
                if not isinstance(mc, dict):
                    continue
                mname = str(mc.get("metric") or "")
                rec = decl.get(mname)
                if rec is None:
                    d_bad.append("metric_checks[%d] 指标 %s 未在事前容差声明中出现" % (i, mname))
                    continue
                want = _tol_value(rec).replace(" ", "")
                got = str(mc.get("tolerance") or "").replace(" ", "")
                if want and got and want not in got and got not in want:
                    d_bad.append("metric_checks[%d] 容差 %s 与事前声明 %s 不一致（禁止事后调容差）"
                                 % (i, got, want))
            add("C8", "tolerance_declared", "metric_checks.tolerance 与事前声明文件一致", not d_bad,
                "; ".join(d_bad[:3]))
            gates["tolerance_declared"] = "enforced" if mcs else "skipped_not_provided"

        # C9 归因与结论分级
        a_bad = []
        attrs = inner.get("attributions") if isinstance(inner.get("attributions"), list) else []
        for i, a in enumerate(attrs):
            if isinstance(a, dict) and a.get("attribution") not in ATTRIBUTION:
                a_bad.append("attributions[%d] attribution 非法: %r" % (i, a.get("attribution")))
            if isinstance(a, dict) and not str(a.get("evidence") or "").strip():
                a_bad.append("attributions[%d] 缺 evidence 位置" % i)
        verdict = inner.get("verdict")
        if verdict not in VERDICTS:
            a_bad.append("verdict 非法/缺失: %r" % (verdict,))
        if verdict == "not_reproduced" and not attrs:
            a_bad.append("verdict=not_reproduced 但 attributions 为空")
        if verdict == "cannot_verify" and not (inner.get("material_gaps") or []):
            a_bad.append("verdict=cannot_verify 但 material_gaps 为空")
        if verdict == "reproduced" and any(isinstance(mc, dict) and mc.get("within_tolerance") is False
                                           for mc in mcs):
            a_bad.append("verdict=reproduced 但存在 within_tolerance=false 的指标")
        add("C9", "attribution_and_verdict", "归因枚举+证据位置；结论分级与归因/缺口一致", not a_bad,
            "; ".join(a_bad[:3]))

        # C10 claims 覆盖与字段
        claims = res.get("claims") if isinstance(res.get("claims"), list) else []
        required = 0
        for p in params:
            if isinstance(p, dict) and p.get("recomputable") is not False \
                    and isinstance(p.get("value"), (int, float)) and not isinstance(p.get("value"), bool):
                required += 1
        for mc in mcs:
            if isinstance(mc, dict):
                required += (1 if mc.get("paper_value") is not None else 0)
                required += (1 if mc.get("computed_value") is not None else 0)
        for a in attrs:
            if isinstance(a, dict) and str(a.get("delta") or "").strip():
                required += 1
        e_bad = []
        if required and len(claims) < required:
            e_bad.append("可复算数字 %d 处，claims 仅 %d 条（每条可复算数字需对应一条 claim）"
                         % (required, len(claims)))
        for i, c in enumerate(claims):
            if not isinstance(c, dict):
                e_bad.append("claims[%d] 非对象" % i)
                continue
            for k in ("kind", "source_id", "location"):
                if c.get(k) in (None, ""):
                    e_bad.append("claims[%d] 缺 %s" % (i, k))
            ev = c.get("evidence")
            if not isinstance(ev, list) or not ev:
                e_bad.append("claims[%d] 缺 evidence 列表" % i)
            elif not any(isinstance(x, dict) and str(x.get("quote") or "").strip() for x in ev):
                e_bad.append("claims[%d] evidence 无 quote" % i)
        add("C10", "claims_coverage", "每条可复算数字有 claim；claim 含 kind/source_id/location/evidence.quote",
            not e_bad, "; ".join(e_bad[:3]), enabled=ab("C10"))
        gates["claims_coverage"] = "enforced" if ab("C10") else "skipped_ablation"

        # C11 证据引文逐字回证
        if not ab("C11"):
            add("C11", "quote_verbatim", "claims[].evidence[].quote 在材料中逐字可回证", True, "", enabled=False)
            gates["quote_verbatim"] = "skipped_ablation"
        else:
            blob, nfiles = load_material(input_root, exclude=exclude_paths)
            if not blob:
                add("C11", "quote_verbatim", "claims[].evidence[].quote 在材料中逐字可回证", True,
                    "", enabled=False)
                gates["quote_verbatim"] = "skipped_not_provided"
            else:
                v_bad, nq = [], 0
                for i, c in enumerate(claims):
                    if not isinstance(c, dict) or not isinstance(c.get("evidence"), list):
                        continue
                    for j, ev in enumerate(c["evidence"]):
                        if not isinstance(ev, dict):
                            continue
                        q = norm_ws(ev.get("quote"))
                        if not q:
                            continue
                        nq += 1
                        if q not in blob:
                            v_bad.append("claims[%d].evidence[%d] quote 无法在材料中逐字回证: %s"
                                         % (i, j, q[:30]))
                add("C11", "quote_verbatim", "claims[].evidence[].quote 在材料中逐字可回证（%d 条）" % nq,
                    not v_bad, "; ".join(v_bad[:3]))
                gates["quote_verbatim"] = "enforced" if nq else "skipped_not_provided"
                counts["quotes_checked"] = nq
                counts["material_files"] = nfiles

        # C12 环境快照
        env = inner.get("environment") if isinstance(inner.get("environment"), dict) else {}
        add("C12", "environment", "environment.python_version（或 python）非空",
            bool(env.get("python_version") or env.get("python")),
            "" if (env.get("python_version") or env.get("python")) else "environment 缺 python_version")

        counts.update({"parameters": len(params), "candidates": len(cands), "metric_checks": len(mcs),
                       "attributions": len(attrs), "claims": len(claims),
                       "checks_total": len(checks), "checks_applied": sum(1 for c in checks if c["applied"]),
                       "checks_failed": sum(1 for c in checks if c["match"] is False),
                       "tolerance_declared": bool(decl)})
    except Exception as e:  # 绝不崩溃
        problems.append("checks_exception: %s" % e)
    return problems, warnings, checks, gates, counts


def _dump(report, out_path):
    try:
        if out_path:
            d = os.path.dirname(os.path.abspath(out_path))
            if d and not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def emit_into_result(result_path, report):
    try:
        with open(result_path, "r", encoding="utf-8") as f:
            res = json.load(f)
        if isinstance(res, dict):
            res["verification"] = {"verdict": report.get("verdict"), "gates": report.get("gates"),
                                   "checks": report.get("checks"), "problems": report.get("problems"),
                                   "counts": report.get("counts"), "validator": "verify_check.py v2"}
            with open(result_path, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
            return True
    except Exception:
        return False
    return False


def main(argv=None):
    args = argparse.Namespace(result=None, case=None, input_root="/input",
                              tolerances="/app/work/declared_tolerances.json", out="/app/work/verify_check.json",
                              ablate=None, emit_into=False, strict_exit=False)
    try:
        ap = argparse.ArgumentParser(add_help=True)
        ap.add_argument("--result", default=None)
        ap.add_argument("--case", default=None)
        ap.add_argument("--input-root", default="/input")
        ap.add_argument("--tolerances", default="/app/work/declared_tolerances.json")
        ap.add_argument("--out", default="/app/work/verify_check.json")
        ap.add_argument("--ablate", default=None, help="仅支持 all：关闭 C7/C8/C10/C11 可消融闸门")
        ap.add_argument("--emit-into", action="store_true", help="把 verification 写回 result.json")
        ap.add_argument("--strict-exit", action="store_true", help="可选：按旧版语义 FAIL 时返回 1（默认恒 0）")
        try:
            args, _unknown = ap.parse_known_args(argv)
        except SystemExit:
            pass
    except Exception as e:
        print("[verify_check] 参数解析失败（恒 0 退出）: %s" % e)

    problems, warnings = [], []
    report = {"verdict": "fail", "ok": False, "problems": problems, "warnings": warnings, "checks": [],
              "gates": {}, "counts": {}, "ablate": getattr(args, "ablate", None)}
    try:
        res = None
        if not args.result:
            problems.append("C1:未提供 --result 路径")
        else:
            try:
                with open(args.result, "r", encoding="utf-8") as f:
                    res = json.load(f)
            except FileNotFoundError:
                problems.append("C1:result.json 不存在: %s" % args.result)
            except Exception as e:
                problems.append("C1:result.json 解析失败: %s" % e)
        if res is not None:
            p, w, c, g, cnt = run_checks(res, input_root=args.input_root, tolerances_path=args.tolerances,
                                         ablate=args.ablate, exclude_paths=[args.result])
            problems.extend(p)
            warnings.extend(w)
            report.update({"checks": c, "gates": g, "counts": cnt})
        report["verdict"] = "pass" if not problems else "fail"
        report["ok"] = not problems
        _dump(report, args.out)
        if res is not None and getattr(args, "emit_into", False):
            report["emitted"] = emit_into_result(args.result, report)

        if problems:
            print("[verify_check] FAIL（%d 处，verdict=fail，exit 0）" % len(problems))
            for x in problems[:50]:
                print("  - %s" % x)
        else:
            print("[verify_check] PASS  %s" % json.dumps(report.get("counts") or {}, ensure_ascii=False))
        print("[verify_check] gates: %s" % json.dumps(report.get("gates") or {}, ensure_ascii=False))
        for x in warnings[:10]:
            print("  ? %s" % x)
        if getattr(args, "strict_exit", False) and problems:
            return 1
    except Exception as e:
        try:
            problems.append("fatal: %s" % e)
            report["verdict"] = "fail"
            _dump(report, getattr(args, "out", None))
        except Exception:
            pass
        print("[verify_check] 未预期异常（已降级，exit 0）: %s" % e)
    return 0


if __name__ == "__main__":
    try:
        rc = main(sys.argv[1:])
        sys.exit(rc if rc == 1 and "--strict-exit" in sys.argv else 0)
    except Exception as e:
        print("[verify_check] 入口异常（已降级，exit 0）: %s" % e)
        sys.exit(0)
