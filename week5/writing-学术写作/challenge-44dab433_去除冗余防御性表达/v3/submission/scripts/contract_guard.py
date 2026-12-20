#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_guard.py -- 校验并自动规范化 result.json 到任务输出契约（output-contract v0.6）。

契约形状（以题面附带的 output-contract 为准）::

    {"case_id": "...",
     "result": {"text": "完整修订正文"},
     "evidence": [{"material_id": "材料编号", "supports": "对应主张"}],
     "changes": [{"location": "...", "original": "...", "revised": "...",
                  "reason": "...", "material_basis": "..."}],
     "status": {"code": "success|partial|unable_to_determine|refused|failed", "reason": ""},
     "uncertainties": []}

本脚本只做「形状」规范化与校验，不改写正文内容、不补造证据：
- status 字符串 -> 对象 {code, reason}；未知 code 记入 fixes 并降为 partial（待人工确认）
- uncertainties 对象/字符串 -> 数组
- evidence 条目 {item, source} 等旧写法 -> {material_id, supports}，material_id 对齐 case.json 的 materials 清单
- result.changes（旧位置）-> 提为顶层 changes，result 只保留 text
- 顶层多余键 -> 移出契约对象（记入 removed_top_keys）
- 缺 result.text -> 不伪造正文，status.code 置 failed 并在 problems 记明

退出码恒为 0；结论写在报告 JSON（默认 <work>/contract_check.json）与标准输出摘要里。
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True

TOOL = "contract_guard"
VERSION = "3.0"
CONTRACT_VERSION = "output-contract v0.6"
VALID_CODES = ("success", "partial", "unable_to_determine", "refused", "failed")
CODE_ALIASES = {
    "answered": "success", "answer": "success", "ok": "success", "complete": "success",
    "completed": "success", "done": "success", "succeeded": "success",
    "incomplete": "partial", "partially_done": "partial", "partial_success": "partial",
    "unable": "unable_to_determine", "unknown": "unable_to_determine",
    "cannot_determine": "unable_to_determine", "undetermined": "unable_to_determine",
    "refuse": "refused", "rejected": "refused", "error": "failed", "fail": "failed",
}
TOP_KEYS = ("case_id", "result", "evidence", "changes", "status", "uncertainties")
MAT_KEYS = ("material_id", "id", "material", "file", "name", "path", "source", "item")
SUP_KEYS = ("supports", "claim", "supports_claim", "note", "reason", "quote", "basis")


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh), None
    except Exception as exc:  # noqa: BLE001
        return None, "无法读取 JSON %s: %s" % (path, exc)


def list_materials(case_path):
    """返回 case.json 的 materials 清单（材料编号/相对路径），读不到返回 []。"""
    if not case_path or not os.path.isfile(case_path):
        return [], None
    case, err = load_json(case_path)
    if err or not isinstance(case, dict):
        return [], err or "case.json 不是对象"
    mats = case.get("materials") or []
    out = []
    for m in mats:
        if isinstance(m, str):
            out.append(m.replace("\\", "/"))
        elif isinstance(m, dict):
            for k in ("path", "file", "id", "material_id", "name"):
                if isinstance(m.get(k), str):
                    out.append(m[k].replace("\\", "/"))
                    break
    return out, None


def match_material(mid, mats):
    """把 evidence.material_id 对齐到 materials 清单里的写法；对不上返回 None。"""
    if not mid:
        return None
    mid_s = str(mid).replace("\\", "/").strip()
    if not mid_s:
        return None
    base = os.path.basename(mid_s)
    for m in mats:
        if mid_s == m or mid_s == os.path.basename(m):
            return m
        if base and base == os.path.basename(m):
            return m
        if m.endswith("/" + mid_s):
            return m
    return None


def norm_status(raw, fixes, problems):
    """status 归一为 {code, reason}。"""
    if isinstance(raw, dict):
        code = str(raw.get("code", "") or "").strip().lower()
        reason = raw.get("reason", "")
        reason = "" if reason is None else str(reason)
        for k in raw:
            if k not in ("code", "reason"):
                fixes.append("status 多余键 %s 已移除" % k)
    elif isinstance(raw, str):
        code = raw.strip().lower()
        reason = ""
        fixes.append("status 为字符串 %r -> 归一为对象 {code, reason}" % raw)
    elif raw is None:
        code, reason = "", ""
        fixes.append("缺 status -> 补 {code: partial, reason: ''}（待人工确认）")
    else:
        code, reason = "", ""
        fixes.append("status 类型 %s 不可识别 -> 归一为 partial（待人工确认）" % type(raw).__name__)
    if code in CODE_ALIASES:
        mapped = CODE_ALIASES[code]
        fixes.append("status.code %r 不是契约枚举 -> 映射为 %r" % (code, mapped))
        code = mapped
    if code not in VALID_CODES:
        if code:
            problems.append("status.code %r 不在合法集合 %s -> 暂置 partial，需人工确认" % (code, list(VALID_CODES)))
        code = "partial"
    return {"code": code, "reason": reason}


def norm_uncertainties(raw, fixes):
    """uncertainties 归一为数组（字符串/对象均可，对象取有意义的字符串值）。"""
    if raw is None:
        return []
    if isinstance(raw, list):
        out = []
        for it in raw:
            if isinstance(it, str):
                if it.strip():
                    out.append(it)
            elif isinstance(it, dict):
                txt = it.get("note") or it.get("description") or it.get("issue") or it.get("detail") or it.get("text")
                if not txt:
                    txt = "; ".join("%s=%s" % (k, v) for k, v in it.items() if isinstance(v, (str, int, float)))
                if str(txt).strip():
                    out.append(str(txt))
            elif it is not None:
                s = str(it).strip()
                if s:
                    out.append(s)
        if len(out) != len(raw):
            fixes.append("uncertainties 有 %d 条无法转成字符串，已略去" % (len(raw) - len(out)))
        return out
    if isinstance(raw, dict):
        out = []
        for k, v in raw.items():
            if isinstance(v, str):
                if v.strip() and v.strip() not in ("无", "none", "None", "-"):
                    out.append("%s: %s" % (k, v.strip()))
            elif isinstance(v, list):
                for it in v:
                    if str(it).strip() and str(it).strip() not in ("无", "none", "None", "-"):
                        out.append("%s: %s" % (k, str(it).strip()))
            elif v not in (None, ""):
                out.append("%s: %s" % (k, v))
        fixes.append("uncertainties 为对象 -> 转成字符串数组（%d 条）" % len(out))
        return out
    if isinstance(raw, str):
        fixes.append("uncertainties 为字符串 -> 转成单元素数组")
        return [raw] if raw.strip() else []
    fixes.append("uncertainties 类型 %s -> 置空数组" % type(raw).__name__)
    return []


def norm_evidence(raw, mats, fixes, warnings):
    """evidence 归一为 [{material_id, supports}]，material_id 对齐 materials 清单。"""
    if raw is None:
        return []
    if isinstance(raw, dict):
        fixes.append("evidence 为对象 -> 转成数组")
        raw = [raw]
    if not isinstance(raw, list):
        fixes.append("evidence 类型 %s -> 置空数组" % type(raw).__name__)
        return []
    out = []
    for i, it in enumerate(raw):
        if isinstance(it, str):
            fixes.append("evidence[%d] 为字符串 -> {material_id, supports:''}" % i)
            rec = {"material_id": it.strip(), "supports": ""}
        elif isinstance(it, dict):
            m_keys = [k for k in it if k in ("material_id",) + MAT_KEYS]
            s_keys = [k for k in it if k in SUP_KEYS]
            mid = it.get(m_keys[0], "") if m_keys else ""
            sup = it.get(s_keys[0], "") if s_keys else ""
            rec = {
                "material_id": "" if mid is None else str(mid).strip(),
                "supports": "" if sup is None else str(sup).strip(),
            }
            if m_keys and m_keys[0] != "material_id":
                fixes.append("evidence[%d] 的 %s -> material_id" % (i, m_keys[0]))
            if s_keys and s_keys[0] != "supports":
                fixes.append("evidence[%d] 的 %s -> supports" % (i, s_keys[0]))
            for k in it:
                if k not in ("material_id", "supports") and k not in m_keys and k not in s_keys:
                    warnings.append("evidence[%d] 多余键 %s 已移除" % (i, k))
        else:
            fixes.append("evidence[%d] 类型 %s 不可用 -> 略去" % (i, type(it).__name__))
            continue
        if not rec["material_id"]:
            warnings.append("evidence[%d] 缺 material_id（不得伪造材料编号）" % i)
        elif mats:
            hit = match_material(rec["material_id"], mats)
            if hit is None:
                warnings.append("evidence[%d].material_id %r 不在 case.json materials 清单 %s 中"
                                % (i, rec["material_id"], mats[:6]))
            elif hit != rec["material_id"]:
                fixes.append("evidence[%d].material_id %r -> 对齐清单写法 %r" % (i, rec["material_id"], hit))
                rec["material_id"] = hit
        if not rec["supports"]:
            warnings.append("evidence[%d] 缺 supports（说明该材料支持哪条主张）" % i)
        out.append(rec)
    return out


def norm_changes(raw, fixes, warnings):
    """changes 归一为数组（保持条目内容，不替用户编改动）。"""
    if raw is None:
        return []
    if isinstance(raw, dict):
        fixes.append("changes 为对象 -> 转成单元素数组")
        raw = [raw]
    if not isinstance(raw, list):
        fixes.append("changes 类型 %s -> 置空数组" % type(raw).__name__)
        return []
    out = []
    for i, it in enumerate(raw):
        if isinstance(it, dict):
            c = dict(it)
            if "material_basis" in c and isinstance(c["material_basis"], list):
                c["material_basis"] = "; ".join(str(x) for x in c["material_basis"])
                fixes.append("changes[%d].material_basis 数组 -> 字符串" % i)
            miss = [k for k in ("original", "revised") if k not in c]
            if miss:
                warnings.append("changes[%d] 缺键 %s（fidelity_check D4 需要逐字 original/revised）" % (i, miss))
            out.append(c)
        else:
            warnings.append("changes[%d] 不是对象 -> 略去" % i)
    return out


def normalize(raw, case_path):
    """返回 (normalized, report)。"""
    fixes, warnings, problems, removed = [], [], [], []
    if not isinstance(raw, dict):
        fixes.append("顶层不是对象 -> 包成 {result: {text: 原文}}")
        raw = {"result": {"text": str(raw) if isinstance(raw, str) else ""}}
    obj = dict(raw)
    case, case_err = (None, None)
    if case_path:
        case, case_err = load_json(case_path)
        if case_err:
            problems.append(case_err)
        elif isinstance(case, dict) and not case.get("case_id") and not case.get("id"):
            warnings.append("case.json 缺 case_id")
    mats, mat_err = list_materials(case_path)
    if mat_err:
        problems.append(mat_err)

    # case_id：以 case.json 为准（题面：以实际输入编号为准）
    cid = obj.get("case_id", "")
    want = ""
    if isinstance(case, dict):
        want = str(case.get("case_id") or case.get("id") or "")
    if want:
        if str(cid) != want:
            fixes.append("case_id %r -> 对齐输入编号 %r" % (cid, want))
            cid = want
    elif not cid:
        warnings.append("case_id 为空（case.json 不可用）")
    cid = str(cid)

    # result.text vs 旧位置（顶层 text / answer / revised_text）
    result = obj.get("result")
    if isinstance(result, str):
        fixes.append("result 为字符串 -> 包成 {text: ...}")
        result = {"text": result}
    elif result is None:
        for alt in ("text", "revised_text", "revised", "answer"):
            if isinstance(obj.get(alt), str):
                fixes.append("缺 result.text -> 取顶层 %s" % alt)
                result = {"text": obj[alt]}
                break
        else:
            result = {}
    elif not isinstance(result, dict):
        problems.append("result 类型 %s 不可用 -> 置 {text: ''}" % type(result).__name__)
        result = {}
    result = dict(result)
    text = result.get("text", "")
    if not isinstance(text, str):
        fixes.append("result.text 非字符串 -> 转字符串")
        text = str(text)
    if not text.strip():
        problems.append("result.text 为空：不伪造正文，status.code 置 failed")
    norm_result = {"text": text}

    # changes：顶层优先，其次从 result 内提出
    changes_raw = obj.get("changes") if "changes" in obj else None
    if "changes" in result:
        if "changes" not in obj or not obj.get("changes"):
            fixes.append("changes 位于 result 内 -> 提为顶层")
            changes_raw = result.pop("changes")
        else:
            result.pop("changes")
            fixes.append("result.changes 与顶层 changes 重复 -> 仅保留顶层")
    elif changes_raw is None:
        changes_raw = []
    if "status" in result:
        result.pop("status")
        fixes.append("result.status（旧位置）-> 仅保留顶层 status")
    extra_res = [k for k in result if k != "text"]
    for k in extra_res:
        result.pop(k)
        fixes.append("result 多余键 %s 已移出（契约只认 result.text）" % k)

    # 顶层多余键
    for k in list(obj.keys()):
        if k not in TOP_KEYS:
            removed.append(k)
            obj.pop(k)
    if removed:
        fixes.append("顶层多余键移出契约对象: %s" % ", ".join(removed))

    status = norm_status(obj.get("status"), fixes, problems)
    if not text.strip():
        status = {"code": "failed", "reason": status.get("reason") or "未产出正文"}
    unc = norm_uncertainties(obj.get("uncertainties"), fixes)
    ev = norm_evidence(obj.get("evidence"), mats, fixes, warnings)
    ch = norm_changes(changes_raw, fixes, warnings)
    if not ev and text.strip():
        warnings.append("evidence 为空：正文中的每条材料依据都应能回指 material_id")

    normalized = {
        "case_id": cid,
        "result": norm_result,
        "evidence": ev,
        "changes": ch,
        "status": status,
        "uncertainties": unc,
    }
    if not fixes and not warnings and not problems:
        verdict = "pass"
    elif problems:
        verdict = "review"
    elif warnings:
        verdict = "fixed_with_warnings" if fixes else "review"
    else:
        verdict = "normalized"
    report = {
        "tool": TOOL,
        "version": VERSION,
        "contract_version": CONTRACT_VERSION,
        "verdict": verdict,
        "ok": not problems,
        "fixes": fixes,
        "warnings": warnings,
        "problems": problems,
        "removed_top_keys": removed,
        "counts": {
            "text_chars": len(text),
            "evidence": len(ev),
            "changes": len(ch),
            "uncertainties": len(unc),
            "fixes": len(fixes),
            "warnings": len(warnings),
            "problems": len(problems),
        },
        "status_code": status["code"],
        "materials_from_case": mats,
    }
    return normalized, report


def main():
    ap = argparse.ArgumentParser(description="校验并规范化 result.json 到 output-contract v0.6")
    ap.add_argument("--result", required=True, help="待校验的 result.json")
    ap.add_argument("--case", default="", help="case.json（取 case_id 与 materials 清单；可缺省）")
    ap.add_argument("--out", default="", help="校验报告路径（默认与 result 同目录的 contract_check.json）")
    ap.add_argument("--emit-into", action="store_true", help="有修正时把规范化结果写回 --result")
    ap.add_argument("--emit-normalized", default="", help="把规范化结果另存到该路径（不覆盖原文件）")
    args = ap.parse_args()

    out_path = args.out or os.path.join(os.path.dirname(os.path.abspath(args.result)), "contract_check.json")
    raw, err = load_json(args.result)
    if err:
        report = {"tool": TOOL, "version": VERSION, "contract_version": CONTRACT_VERSION,
                  "verdict": "review", "ok": False, "fixes": [],
                  "warnings": [], "problems": [err], "removed_top_keys": [], "counts": {}}
        normalized = None
    else:
        normalized, report = normalize(raw, args.case)
        if args.emit_into and (report["fixes"] or report["removed_top_keys"]):
            tmp = args.result + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(normalized, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, args.result)
            report["written_back"] = True
        elif args.emit_into:
            report["written_back"] = False
        if args.emit_normalized and normalized is not None:
            with open(args.emit_normalized, "w", encoding="utf-8") as fh:
                json.dump(normalized, fh, ensure_ascii=False, indent=1)
            report["normalized_path"] = args.emit_normalized
    try:
        parent = os.path.dirname(os.path.abspath(out_path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    except Exception as exc:  # noqa: BLE001
        report["write_error"] = str(exc)
    summary = {
        "tool": TOOL,
        "verdict": report["verdict"],
        "ok": report["ok"],
        "counts": report.get("counts", {}),
        "report": out_path,
    }
    print(json.dumps(summary, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
