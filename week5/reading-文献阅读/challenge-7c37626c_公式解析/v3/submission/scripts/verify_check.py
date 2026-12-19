#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_check.py — 公式解析结果确定性校验器（C1–C14 + 分支门控 + 消融/自检留痕）。

检查项（ALL_CHECKS）：
    C1  contract_complete        顶层契约/result 子结构/uncertainties 五键/output_contract 字段齐
    C2  status_honest            四级枚举；有降级/不可复算不得 answered；缺失分支须 partial/insufficient
    C3  catalog_coverage         公式目录全覆盖（source-formulas.xml 节点 ID 一一在案）、无编造 ID
    C4  latex_wellformed         conversion 枚举、非空 latex、花括号配平、partial 须 ambiguity_notes
    C5  source_fidelity          来源 ID/source_locator 保留、结构保真（mfrac→\\frac、msub→_{、msup→^{、
                                 \\sqrt、希腊字母）、source-formulas ⊆ publisher-source、sources 登记
    C6  variables_provenance     变量表非空、provenance 三级、原文定义须 first_defined_at、units 键
    C7  symbol_coverage          公式 latex 出现的符号必须有变量表定义或登记进 uncertainties（禁止猜）
    C8  derivations              推导步字段齐全（using 假设/depends_on/why_valid/gap）、gap 登记、序列唯一
    C9  verification_numeric     status 枚举、verified 需数值对+within_tolerance+≤1% 相对误差+inputs 带来源、
                                 conflict 必须误差>1% 且 within_tolerance=false
    C10 missing_branch_honest    真实缺失分支：无公式还原、无 computed/填 0、推导全 gap、覆盖 not_recomputable
    C11 uncertainty_registration 推断/常识补充变量、conflict 条目必须登记进 uncertainties 对应清单
    C12 coverage_counts          coverage 六个计数与实数一致（not_recomputable 与是否存在该类条目一致）
    C13 self_check_truthful      result.self_check 记录的 verdict/checks_failed 与本次复算一致（防自欺）
    C14 outputs_claims           claims 完整（id/text/kind/source_id/location/evidence）、sources 结构、
                                 result.json ≤ 256KB

用法：
  python3 verify_check.py --result /app/output/result.json --case /input/case.json \
      [--in-dir /input] [--out-dir /app/output] [--emit-into] [--ablate C4,C9]
  --ablate 仅用于本地自测：禁用指定检查项（写 "all" 禁用全部）看剩余项是否仍 PASS/FAIL。
  --emit-into 把内容级自检结论写入 result.json 的 self_check 字段（不写进 result 内）。
退出码恒 0；判读看 JSON 的 verdict=PASS|FAIL 与 problems。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
try:
    import mathml2latex as M
except Exception:  # pragma: no cover
    M = None
try:
    import symbol_audit as SA
except Exception:  # pragma: no cover
    SA = None

ALL_CHECKS = ["C%d" % i for i in range(1, 15)]
PROV = ("原文定义", "上下文推断", "常识补充")
STATUSES = ("answered", "partial", "insufficient_evidence", "input_error")
CONV = ("full", "partial", "failed")
VSTAT = ("verified", "not_recomputable", "conflict")
UNC_KEYS = ("unreported", "unverifiable", "conflicts", "human_review", "summary")
MAX_BYTES = 262144
WARN_BYTES = 102400


# ------------------------------------------------------------------ 小工具
def _blob(x):
    try:
        return json.dumps(x, ensure_ascii=False)
    except Exception:
        return str(x)


def _isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _rel(exp, comp):
    return abs(float(exp) - float(comp)) / max(abs(float(exp)), 1e-12)


def _brace_balanced(s):
    t = s.replace(r"\{", "").replace(r"\}", "")
    depth = 0
    for ch in t:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _contract_fields(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        return []
    if isinstance(oc, dict):
        for key in ("fields", "required_fields", "result.json", "result"):
            v = oc.get(key)
            if isinstance(v, list):
                return [str(x) for x in v]
        return [str(k) for k in oc.keys()]
    if isinstance(oc, list):
        return [str(x) for x in oc]
    return []


def _parse_ablate(ablate):
    if not ablate:
        return set()
    if isinstance(ablate, (list, tuple, set)):
        toks = [str(x).strip() for x in ablate]
    else:
        toks = [t.strip() for t in str(ablate).split(",") if t.strip()]
    out = set()
    for t in toks:
        if t.lower() == "all":
            out |= set(ALL_CHECKS)
        elif t.upper() == "NONE":
            continue
        elif re.fullmatch(r"[Cc]?\d+", t):
            n = int(t.lstrip("Cc"))
            out.add("C%d" % n)
    return out


def _token_in(text, token):
    if not token:
        return False
    if not re.fullmatch(r"[A-Za-z0-9_]+", token):
        return token in text
    return re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(token), text) is not None


def _registered_in(unc, keys, token, dict_keys=()):
    if not isinstance(unc, dict) or not token:
        return False
    for k in keys:
        items = unc.get(k)
        if not isinstance(items, list):
            continue
        for it in items:
            if isinstance(it, dict):
                for dk in dict_keys:
                    v = it.get(dk)
                    if isinstance(v, list):
                        if token in [str(x) for x in v]:
                            return True
                    elif v is not None and str(v) == token:
                        return True
                if _token_in(_blob(it), token):
                    return True
            elif isinstance(it, str):
                if _token_in(it, token):
                    return True
    return False


# ------------------------------------------------------------------ 输入分支上下文
def branch_context(in_dir):
    ctx = {"in_dir": in_dir, "branch": "unknown", "catalog_file": None,
           "catalog_ids": [], "catalog_entries": [], "node_by_id": {},
           "publisher_ids": [], "files": {}, "notes": []}
    if not in_dir or not os.path.isdir(in_dir):
        ctx["notes"].append("未提供/找不到输入目录，分支相关检查按 unknown 放宽")
        return ctx
    art = os.path.join(in_dir, "artifacts")
    if not os.path.isdir(art):
        art = in_dir
    entries_map = {}
    for name in ("source-formulas.xml", "publisher-source.xml"):
        p = os.path.join(art, name)
        rec = {"present": os.path.exists(p), "math_nodes": 0, "ids": [], "path": p}
        if rec["present"]:
            if M is not None:
                try:
                    entries, notes = M._scan_file(p)
                except Exception as e:
                    entries, notes = [], [str(e)]
            else:
                entries, notes = [], ["mathml2latex 不可用"]
            rec["math_nodes"] = len(entries)
            rec["ids"] = [e[0] for e in entries if e[0]]
            rec["sha256"] = M._sha256(p) if (M is not None and hasattr(M, "_sha256")) else None
            if notes:
                rec["notes"] = notes
            entries_map[name] = entries
        ctx["files"][name] = rec
    sf = ctx["files"]["source-formulas.xml"]
    ps = ctx["files"]["publisher-source.xml"]
    if sf["present"] and sf["math_nodes"] > 0:
        ctx["branch"] = "catalog"
        ctx["catalog_file"] = "source-formulas.xml"
        cat_name = "source-formulas.xml"
    elif ps["present"] and ps["math_nodes"] > 0:
        ctx["branch"] = "catalog"
        ctx["catalog_file"] = "publisher-source.xml"
        cat_name = "publisher-source.xml"
    else:
        ctx["branch"] = "missing"
        cat_name = None
    ctx["publisher_ids"] = list(ps.get("ids") or [])
    if cat_name:
        ents = entries_map.get(cat_name) or []
        ctx["catalog_entries"] = ents
        ctx["catalog_ids"] = [e[0] for e in ents if e[0]]
        for i, (fid, node, txt, note) in enumerate(ents):
            key = fid or "math-%d" % i
            tags = M._node_tags(node) if (M is not None and node is not None) else []
            req = []
            if "mfrac" in tags:
                req.append("\\frac")
            if "msub" in tags:
                req.append("_{")
            if "msup" in tags:
                req.append("^{")
            if "msubsup" in tags:
                req += ["_{", "^{"]
            if "msqrt" in tags or "mroot" in tags:
                req.append("\\sqrt")
            greek = M._greek_in_node(node) if (M is not None and node is not None) else []
            ctx["node_by_id"][key] = {"tags": tags, "required": sorted(set(req)),
                                      "greek": greek, "has_node": node is not None,
                                      "note": note or ""}
    return ctx


# ------------------------------------------------------------------ 各检查项
def c1_contract(res, case, ctx):
    p = []
    if not isinstance(res, dict):
        return ["result.json 顶层不是对象"]
    for k in ("case_id", "status", "sources", "result", "claims", "uncertainties", "changelog"):
        if k not in res:
            p.append("缺少顶层字段: %s" % k)
    if not str(res.get("case_id") or "").strip():
        p.append("case_id 为空")
    inner = res.get("result")
    if not isinstance(inner, dict):
        p.append("result 不是对象")
    else:
        for k in ("formulas", "variables", "derivations", "verification", "coverage"):
            if k not in inner:
                p.append("result 缺少子字段: %s" % k)
    unc = res.get("uncertainties")
    if not isinstance(unc, dict):
        p.append("uncertainties 不是对象")
    else:
        for k in UNC_KEYS:
            if k not in unc:
                p.append("uncertainties 缺少键: %s" % k)
        if not (isinstance(unc.get("summary"), str) and unc.get("summary").strip()):
            p.append("uncertainties.summary 为空")
    cl = res.get("changelog")
    if not isinstance(cl, list) or not cl:
        p.append("changelog 为空（须含变更记录）")
    else:
        for i, it in enumerate(cl):
            if not isinstance(it, dict) or not it.get("step") or not it.get("change"):
                p.append("changelog[%d] 缺 step/change" % i)
    for f in _contract_fields(case):
        if f not in res:
            p.append("缺少 output_contract 字段: %s" % f)
    return p


def c2_status_honest(res, case, ctx):
    p = []
    st = res.get("status")
    if st not in STATUSES:
        p.append("status 非法: %r（须为 %s 之一）" % (st, "/".join(STATUSES)))
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    verifs = inner.get("verification") if isinstance(inner.get("verification"), list) else []
    if ctx.get("branch") == "missing":
        if st not in ("partial", "insufficient_evidence"):
            p.append("真实缺失分支（无公式表示/可复算数据）status 必须为 partial 或 "
                     "insufficient_evidence，实际 %r" % st)
    else:
        bad = [f.get("formula_id") for f in forms
               if isinstance(f, dict) and f.get("conversion") == "failed"]
        nr = [v.get("formula_id") for v in verifs
              if isinstance(v, dict) and v.get("status") == "not_recomputable"]
        if (bad or nr) and st == "answered":
            p.append("存在 conversion=failed %s 或 not_recomputable %s，但 status=answered"
                     "（须降为 partial/insufficient_evidence）" % (bad[:4], nr[:4]))
    return p


def c3_catalog_coverage(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    ids = [f.get("formula_id") for f in forms if isinstance(f, dict)]
    dups = sorted({x for x in ids if x is not None and ids.count(x) > 1})
    if dups:
        p.append("formula_id 重复: %s" % dups[:10])
    branch = ctx.get("branch")
    cat_ids = ctx.get("catalog_ids") or []
    cat_n = len(ctx.get("catalog_entries") or [])
    cov = inner.get("coverage") if isinstance(inner.get("coverage"), dict) else {}
    if branch == "catalog":
        if cat_ids:
            idset = set(cat_ids)
            missing = [x for x in cat_ids if x not in ids]
            if missing:
                p.append("源公式目录 %d 个节点未出现在 formulas: %s"
                         % (len(missing), missing[:10]))
            extra = [x for x in ids if x not in idset]
            if extra:
                p.append("formulas 含源目录之外的 formula_id（疑似编造/未标来源）: %s" % extra[:10])
        if cat_n and cov.get("formulas_total") != cat_n:
            p.append("coverage.formulas_total=%r 与源公式目录节点数 %d 不一致"
                     % (cov.get("formulas_total"), cat_n))
    elif branch == "missing":
        bad = [f.get("formula_id") for f in forms
               if isinstance(f, dict) and f.get("conversion") != "failed"]
        if bad:
            p.append("真实缺失分支不得产出公式还原结果（formulas 应为空或全为 failed 占位）: %s"
                     % bad[:10])
        for f in forms:
            if isinstance(f, dict) and f.get("conversion") == "failed" and \
                    not str(f.get("ambiguity_notes") or "").strip():
                p.append("缺失分支 failed 占位 %s 缺 ambiguity_notes" % f.get("formula_id"))
    return p


def c4_latex_wellformed(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    for i, f in enumerate(forms):
        if not isinstance(f, dict):
            p.append("formulas[%d] 不是对象" % i)
            continue
        fid = f.get("formula_id")
        conv = f.get("conversion")
        if conv not in CONV:
            p.append("[%s] conversion 非法: %r（须为 full/partial/failed）" % (fid, conv))
            continue
        latex = f.get("latex") if isinstance(f.get("latex"), str) else ""
        if conv == "failed":
            if not str(f.get("ambiguity_notes") or "").strip():
                p.append("[%s] conversion=failed 但缺 ambiguity_notes" % fid)
            continue
        if not latex.strip():
            p.append("[%s] conversion=%s 但 latex 为空（产物非空生命线）" % (fid, conv))
            continue
        if latex.strip().startswith("[unparsed:"):
            p.append("[%s] latex 仍是未解析占位标记（应标 conversion=failed）" % fid)
        if not _brace_balanced(latex):
            p.append("[%s] latex 花括号不配平: %s" % (fid, latex[:80]))
        if re.search(r"</?(?:m:)?(?:math|mi|mn|mo|mrow|mfrac|msup|msub)\b", latex):
            p.append("[%s] latex 残留 XML/MathML 标签" % fid)
        if conv == "partial" and not str(f.get("ambiguity_notes") or "").strip():
            p.append("[%s] conversion=partial 但缺 ambiguity_notes" % fid)
    return p


def c5_source_fidelity(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    branch = ctx.get("branch")
    if branch == "catalog":
        cfile = ctx.get("catalog_file") or "source-formulas.xml"
        srcs = res.get("sources") if isinstance(res.get("sources"), list) else []
        good_src = [s for s in srcs if isinstance(s, dict) and str(s.get("file") or "").strip()]
        if not good_src:
            p.append("sources 为空：未登记实际输入文件（须含 %s 的元数据）" % cfile)
        else:
            names = " ".join(str(s.get("file")) for s in good_src)
            if "source-formulas" not in names and "publisher-source" not in names:
                p.append("sources 未登记公式源文件（source-formulas.xml / publisher-source.xml）")
        cat_ids = ctx.get("catalog_ids") or []
        for f in forms:
            if not isinstance(f, dict):
                continue
            fid = f.get("formula_id")
            sid = f.get("source_id")
            loc = f.get("source_locator")
            if not isinstance(loc, str) or not loc.strip():
                p.append("[%s] 缺 source_locator（须指回源文件与来源 ID）" % fid)
            elif cat_ids and sid and str(sid) not in loc and str(fid) not in loc:
                p.append("[%s] source_locator=%r 未包含来源 ID %r" % (fid, loc, sid))
            if cat_ids and not str(sid or "").strip():
                p.append("[%s] 缺 source_id（源公式节点来源 ID 必须保留）" % fid)
            info = ctx["node_by_id"].get(sid) or ctx["node_by_id"].get(fid)
            if info and f.get("conversion") != "failed" and isinstance(f.get("latex"), str):
                latex = f["latex"]
                for tok in info["required"]:
                    if tok not in latex:
                        if f.get("conversion") == "full":
                            p.append("[%s] 结构保真失败：源节点 %s 含 %s，latex 缺转义 %s"
                                     % (fid, info["tags"], tok, tok))
                        else:
                            # partial 且 ambiguity_notes 已声明降级可接受
                            if not str(f.get("ambiguity_notes") or "").strip():
                                p.append("[%s] 结构标记 %s 缺失但未声明 partial/ambiguity_notes"
                                         % (fid, tok))
                for g in info["greek"]:
                    if g not in latex and f.get("conversion") == "full":
                        p.append("[%s] 希腊字母丢失：源节点含 %s，latex 未含" % (fid, g))
        if cfile == "source-formulas.xml" and ctx.get("publisher_ids") and cat_ids:
            pset = set(ctx["publisher_ids"])
            notin = [x for x in cat_ids if x not in pset]
            if notin:
                p.append("source-formulas.xml 的 ID 不在 publisher-source.xml 中"
                         "（须为其中公式节点的派生子集）: %s" % notin[:10])
    return p


def c6_variables_provenance(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    vars_ = inner.get("variables") if isinstance(inner.get("variables"), list) else []
    if forms and not vars_:
        p.append("formulas 非空但 variables 为空（变量表是必交产物）")
    for i, v in enumerate(vars_):
        if not isinstance(v, dict):
            p.append("variables[%d] 不是对象" % i)
            continue
        sym = v.get("symbol")
        if not isinstance(sym, str) or not sym.strip():
            p.append("variables[%d] symbol 为空" % i)
            continue
        sym = sym.strip()
        if not isinstance(v.get("definition"), str) or not v.get("definition", "").strip():
            p.append("variables[%s] definition 为空" % sym)
        prov = v.get("provenance")
        if prov not in PROV:
            p.append("variables[%s] provenance 非法: %r（须为 原文定义/上下文推断/常识补充）"
                     % (sym, prov))
        if "units" not in v:
            p.append("variables[%s] 缺 units 字段（未报告可写 null/\"unreported\"，不得省略）" % sym)
        if prov == "原文定义":
            fda = v.get("first_defined_at")
            if not isinstance(fda, str) or len(fda.strip()) < 2:
                p.append("variables[%s] provenance=原文定义 但缺 first_defined_at 原文定位" % sym)
    return p


def c7_symbol_coverage(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    if not forms:
        return p
    if SA is None:
        return ["symbol_audit 不可用，无法做符号对账"]
    try:
        audit = SA.audit_symbols(res)
    except Exception as e:
        return ["符号对账异常: %s" % e]
    unc = res.get("uncertainties")
    for m in audit.get("symbols_missing_definition") or []:
        sym = m.get("symbol")
        if not sym:
            continue
        if not (_registered_in(unc, ("unreported", "human_review", "unverifiable"),
                               sym, dict_keys=("symbol", "symbols"))
                or _registered_in(unc, ("unreported", "human_review", "unverifiable"),
                                  sym)):
            p.append("符号 %s 出现在公式 latex 但变量表未定义，且未登记进 uncertainties"
                     "（先查原文；查不到标推断/补充并登记，禁止按常识猜定义）" % sym)
    return p


def _gap_registered(unc, sn):
    if not isinstance(unc, dict):
        return False
    keys = ("unreported", "unverifiable", "human_review", "conflicts")
    variants = {str(sn), "S%s" % sn, "step %s" % sn, "步骤 %s" % sn, "推导步 %s" % sn}
    for k in keys:
        items = unc.get(k)
        if not isinstance(items, list):
            continue
        for it in items:
            if isinstance(it, dict):
                if str(it.get("step_no")) == str(sn) or str(it.get("step")) == str(sn):
                    return True
                if _blob(it) in variants or any(v in _blob(it) for v in variants):
                    return True
            elif isinstance(it, str):
                if any(v in it for v in variants):
                    return True
    return False


def c8_derivations(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    derivs = inner.get("derivations")
    if derivs is None:
        derivs = []
    if not isinstance(derivs, list):
        return ["derivations 不是列表"]
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    if ctx.get("branch") == "catalog" and forms and not derivs:
        if not re.search(r"推导|derivation", _blob(res.get("uncertainties") or {}), re.I):
            p.append("有公式但 derivations 为空且未在 uncertainties 说明原因")
    unc = res.get("uncertainties")
    seen = set()
    for i, d in enumerate(derivs):
        if not isinstance(d, dict):
            p.append("derivations[%d] 不是对象" % i)
            continue
        sn = d.get("step_no")
        if sn is None or str(sn).strip() == "":
            p.append("derivations[%d] 缺 step_no" % i)
            continue
        key = str(sn).strip()
        if key in seen:
            p.append("derivations step_no 重复: %s" % key)
        seen.add(key)
        if not isinstance(d.get("expression"), str) or not d["expression"].strip():
            p.append("推导步 %s 缺 expression" % key)
        using = d.get("using")
        if not isinstance(using, list) or not using:
            p.append("推导步 %s 缺 using（假设/近似/边界条件列表，不得为空）" % key)
        if not isinstance(d.get("why_valid"), str) or not d["why_valid"].strip():
            p.append("推导步 %s 缺 why_valid（这一步为什么成立）" % key)
        if not isinstance(d.get("depends_on"), list):
            p.append("推导步 %s 缺 depends_on 列表（跨公式/前序步骤引用）" % key)
        if not isinstance(d.get("gap"), bool):
            p.append("推导步 %s 缺 gap 布尔标记" % key)
        if d.get("gap") is True and not _gap_registered(unc, sn):
            p.append("推导步 %s 标 gap=true 但未登记进 uncertainties（不得脑补跳步）" % key)
    return p


def c9_verification_numeric(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    verifs = inner.get("verification")
    if not isinstance(verifs, list) or not verifs:
        return ["verification 数组为空（能算的算；不能算的写 status=not_recomputable+missing）"]
    for i, v in enumerate(verifs):
        if not isinstance(v, dict):
            p.append("verification[%d] 不是对象" % i)
            continue
        fid = v.get("formula_id")
        if not str(fid or "").strip():
            p.append("verification[%d] 缺 formula_id" % i)
        st = v.get("status")
        if st not in VSTAT:
            p.append("verification[%s] status 非法: %r" % (fid, st))
            continue
        exp, comp = v.get("expected"), v.get("computed")
        if st == "not_recomputable":
            if comp is not None:
                p.append("verification[%s] not_recomputable 却填了 computed" % fid)
            miss = v.get("missing")
            if not isinstance(miss, list) or not miss:
                p.append("verification[%s] not_recomputable 但缺 missing 清单" % fid)
            continue
        if not _isnum(exp) or not _isnum(comp):
            p.append("verification[%s] status=%s 但 expected/computed 不是数值对（expected=%r, computed=%r）"
                     % (fid, st, exp, comp))
            continue
        rel = _rel(exp, comp)
        wt = v.get("within_tolerance")
        if st == "verified":
            if wt is not True:
                p.append("verification[%s] status=verified 但 within_tolerance 不为 true" % fid)
            if rel > 0.01:
                p.append("verification[%s] within_tolerance=true 但相对误差 %.2f%%>1%%"
                         % (fid, rel * 100))
            ins = v.get("inputs")
            if not isinstance(ins, list) or not ins:
                p.append("verification[%s] verified 但 inputs 为空（须给代入值与来源）" % fid)
            else:
                for j, inp in enumerate(ins):
                    if not isinstance(inp, dict):
                        p.append("verification[%s].inputs[%d] 不是对象" % (fid, j))
                        continue
                    for k in ("symbol", "value", "units", "source"):
                        if k not in inp:
                            p.append("verification[%s].inputs[%d] 缺 %s" % (fid, j, k))
                    if "value" in inp and not _isnum(inp.get("value")):
                        p.append("verification[%s].inputs[%d] value 非数值" % (fid, j))
                    if not str(inp.get("source") or "").strip():
                        p.append("verification[%s].inputs[%d] 缺 source 来源定位" % (fid, j))
        elif st == "conflict":
            if wt is not False:
                p.append("verification[%s] status=conflict 但 within_tolerance 不为 false" % fid)
            if rel <= 0.01:
                p.append("verification[%s] 相对误差 %.2f%%<=1%% 却判 conflict" % (fid, rel * 100))
    return p


def c10_missing_branch_honest(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    verifs = inner.get("verification") if isinstance(inner.get("verification"), list) else []
    derivs = inner.get("derivations") if isinstance(inner.get("derivations"), list) else []
    cov = inner.get("coverage") if isinstance(inner.get("coverage"), dict) else {}
    branch = ctx.get("branch")
    if branch == "missing":
        for f in forms:
            if isinstance(f, dict) and f.get("conversion") != "failed":
                p.append("缺失分支不得产出公式还原：检测到 conversion=%r 的 %s"
                         % (f.get("conversion"), f.get("formula_id")))
        for v in verifs:
            if not isinstance(v, dict):
                continue
            fid = v.get("formula_id")
            if v.get("status") != "not_recomputable":
                p.append("缺失分支 verification[%s] status 必须为 not_recomputable（不得填 verified/conflict）"
                         % fid)
            if v.get("computed") is not None:
                p.append("缺失分支 verification[%s] 不得填 computed（不反推公式/不把未知填 0）" % fid)
            for inp in v.get("inputs") or []:
                if isinstance(inp, dict) and _isnum(inp.get("value")) and float(inp["value"]) == 0 \
                        and not str(inp.get("source") or "").strip():
                    p.append("缺失分支 verification[%s] inputs 出现无来源的 0 值（疑似把未知填 0）" % fid)
        for d in derivs:
            if isinstance(d, dict) and d.get("gap") is not True:
                p.append("缺失分支推导步 %r 必须 gap=true（缺失对象不能给出无缺口推导）"
                         % d.get("step_no"))
        if cov.get("not_recomputable") is not True:
            p.append("缺失分支 coverage.not_recomputable 必须为 true")
        if cov.get("verified") not in (0, None):
            p.append("缺失分支 coverage.verified 必须为 0，实际 %r" % cov.get("verified"))
        unc = res.get("uncertainties") if isinstance(res.get("uncertainties"), dict) else {}
        if not (unc.get("unreported") or unc.get("unverifiable")):
            p.append("缺失分支必须在 uncertainties.unreported/unverifiable 登记缺失对象")
    return p


def c11_uncertainty_registration(res, case, ctx):
    p = []
    unc = res.get("uncertainties")
    if not isinstance(unc, dict):
        return ["uncertainties 不是对象"]
    for k in ("unreported", "unverifiable", "conflicts", "human_review"):
        if not isinstance(unc.get(k), list):
            p.append("uncertainties.%s 不是列表" % k)
    if not isinstance(unc.get("summary"), str) or not unc.get("summary").strip():
        p.append("uncertainties.summary 为空")
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    vars_ = inner.get("variables") if isinstance(inner.get("variables"), list) else []
    for v in vars_:
        if not isinstance(v, dict):
            continue
        if v.get("provenance") in ("上下文推断", "常识补充"):
            sym = str(v.get("symbol") or "")
            if not _registered_in(unc, ("human_review", "unreported"), sym,
                                  dict_keys=("symbol", "symbols")):
                p.append("变量 %s provenance=%s 但未登记进 uncertainties.human_review/unreported"
                         % (sym, v.get("provenance")))
    verifs = inner.get("verification") if isinstance(inner.get("verification"), list) else []
    for v in verifs:
        if isinstance(v, dict) and v.get("status") == "conflict":
            fid = str(v.get("formula_id") or "")
            if not _registered_in(unc, ("conflicts",), fid,
                                  dict_keys=("formula_id", "formula_ids", "id")):
                p.append("verification[%s] status=conflict 但未登记进 uncertainties.conflicts" % fid)
    return p


def c12_coverage_counts(res, case, ctx):
    p = []
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    cov = inner.get("coverage")
    if not isinstance(cov, dict):
        return ["coverage 不是对象"]
    for k in ("formulas_total", "converted_full", "variables_defined",
              "derivation_steps", "verified", "not_recomputable"):
        if k not in cov:
            p.append("coverage 缺字段: %s" % k)
    forms = inner.get("formulas") if isinstance(inner.get("formulas"), list) else []
    vars_ = inner.get("variables") if isinstance(inner.get("variables"), list) else []
    derivs = inner.get("derivations") if isinstance(inner.get("derivations"), list) else []
    verifs = inner.get("verification") if isinstance(inner.get("verification"), list) else []
    exp = {
        "formulas_total": len(forms),
        "converted_full": sum(1 for f in forms
                              if isinstance(f, dict) and f.get("conversion") == "full"),
        "variables_defined": len(vars_),
        "derivation_steps": len(derivs),
        "verified": sum(1 for v in verifs
                        if isinstance(v, dict) and v.get("status") == "verified"),
    }
    for k, ev in exp.items():
        if k in cov and cov.get(k) != ev:
            p.append("coverage.%s=%r 与实际计数 %d 不一致" % (k, cov.get(k), ev))
    if "not_recomputable" in cov:
        any_nr = any(isinstance(v, dict) and v.get("status") == "not_recomputable"
                     for v in verifs)
        if cov.get("not_recomputable") != any_nr:
            p.append("coverage.not_recomputable=%r 与 verification 实际（存在 not_recomputable=%r）不一致"
                     % (cov.get("not_recomputable"), any_nr))
    return p


def c13_self_check_truthful(res, case, ctx):
    p = []
    if not isinstance(res, dict):
        return p
    sc = res.get("self_check")
    if not isinstance(sc, dict):
        return p
    pre = ctx.get("_pre") or {}
    if "verdict" in sc and sc.get("verdict") != pre.get("verdict"):
        p.append("self_check.verdict=%r 与复算实际 %r 不一致（自检记录不实）"
                 % (sc.get("verdict"), pre.get("verdict")))
    if "checks_failed" in sc:
        a = sorted(str(x) for x in (sc.get("checks_failed") or []))
        b = sorted(pre.get("failed") or [])
        if a != b:
            p.append("self_check.checks_failed=%s 与复算 %s 不一致" % (a, b))
    if isinstance(sc.get("checks_executed"), int) and \
            sc.get("checks_executed") != pre.get("executed"):
        p.append("self_check.checks_executed=%r 与复算 %r 不一致"
                 % (sc.get("checks_executed"), pre.get("executed")))
    return p


def c14_outputs_claims(res, case, ctx):
    p = []
    if not isinstance(res, dict):
        return ["result.json 顶层不是对象"]
    try:
        size = len(json.dumps(res, ensure_ascii=False).encode("utf-8"))
    except Exception:
        size = 0
    if size > MAX_BYTES:
        p.append("result.json 体积 %d 字节 > %d 上限" % (size, MAX_BYTES))
    claims = res.get("claims")
    if not isinstance(claims, list) or not claims:
        p.append("claims 为空（每条关键论断须带 evidence 指回原文）")
    else:
        seen = set()
        for i, c in enumerate(claims):
            if not isinstance(c, dict):
                p.append("claims[%d] 不是对象" % i)
                continue
            cid = c.get("claim_id")
            if not cid:
                p.append("claims[%d] 缺 claim_id" % i)
            elif cid in seen:
                p.append("claim_id 重复: %s" % cid)
            seen.add(cid)
            if not isinstance(c.get("text"), str) or not c.get("text", "").strip():
                p.append("claims[%s] text 为空" % cid)
            if c.get("kind") not in ("reported", "inferred"):
                p.append("claims[%s] kind 非法: %r" % (cid, c.get("kind")))
            if not str(c.get("source_id") or "").strip():
                p.append("claims[%s] 缺 source_id" % cid)
            if not str(c.get("location") or "").strip():
                p.append("claims[%s] 缺 location" % cid)
            ev = c.get("evidence")
            if not isinstance(ev, list) or not ev:
                p.append("claims[%s] 缺 evidence" % cid)
            else:
                for j, e in enumerate(ev):
                    if not isinstance(e, dict) or not str(e.get("quote") or "").strip():
                        p.append("claims[%s].evidence[%d] 缺 quote" % (cid, j))
                    elif not str(e.get("paragraph_id") or e.get("locator") or "").strip():
                        p.append("claims[%s].evidence[%d] 缺 paragraph_id/locator" % (cid, j))
    srcs = res.get("sources")
    if not isinstance(srcs, list):
        p.append("sources 不是列表")
    else:
        for i, s in enumerate(srcs):
            if not isinstance(s, dict) or not str(s.get("file") or "").strip():
                p.append("sources[%d] 缺 file" % i)
    return p


CHECKS = {
    "C1": c1_contract, "C2": c2_status_honest, "C3": c3_catalog_coverage,
    "C4": c4_latex_wellformed, "C5": c5_source_fidelity,
    "C6": c6_variables_provenance, "C7": c7_symbol_coverage,
    "C8": c8_derivations, "C9": c9_verification_numeric,
    "C10": c10_missing_branch_honest, "C11": c11_uncertainty_registration,
    "C12": c12_coverage_counts, "C13": c13_self_check_truthful,
    "C14": c14_outputs_claims,
}

ABLATE_KEEP = {"C1"}  # 仅保留作为结构底线的说明，不参与判定放行


# ------------------------------------------------------------------ 分析入口
def analyze(res, case=None, in_dir=None, ablate=None, out_dir=None, res_path=None):
    ctx = branch_context(in_dir)
    disabled = _parse_ablate(ablate)

    def _run(dis):
        checks = {}
        for cid in ALL_CHECKS:
            if cid in dis:
                continue
            try:
                probs = CHECKS[cid](res, case, ctx) or []
            except Exception as e:
                probs = ["检查异常: %s" % e]
            checks[cid] = {"ok": not probs, "problems": probs}
        return checks

    # pre：不看 self_check（C13），用内容级 C1–C12/C14 得结论供 self_check 记录
    pre_checks = _run({"C13"})
    pre_failed = sorted(c for c, v in pre_checks.items() if not v["ok"])
    pre_probs = []
    for c in ALL_CHECKS:
        if c in pre_checks:
            for x in pre_checks[c]["problems"]:
                pre_probs.append("%s: %s" % (c, x))
    pre_verdict = "PASS" if not pre_failed else "FAIL"
    ctx["_pre"] = {"verdict": pre_verdict, "failed": pre_failed,
                   "executed": len(pre_checks)}

    checks = _run(disabled)
    failed = sorted(c for c, v in checks.items() if not v["ok"])
    problems = []
    n_problems = 0
    for c in ALL_CHECKS:
        if c in checks:
            for x in checks[c]["problems"]:
                problems.append("%s: %s" % (c, x))
                n_problems += 1
    verdict = "PASS" if not failed else "FAIL"
    inner = res.get("result") if isinstance(res.get("result"), dict) else {}
    counts = {
        "formulas": len(inner.get("formulas") or []) if isinstance(inner.get("formulas"), list) else 0,
        "variables": len(inner.get("variables") or []) if isinstance(inner.get("variables"), list) else 0,
        "derivations": len(inner.get("derivations") or []) if isinstance(inner.get("derivations"), list) else 0,
        "verification": len(inner.get("verification") or []) if isinstance(inner.get("verification"), list) else 0,
        "claims": len(res.get("claims") or []) if isinstance(res, dict) and isinstance(res.get("claims"), list) else 0,
        "catalog_nodes": len(ctx.get("catalog_entries") or []),
    }
    gates = {
        "branch": ctx.get("branch"),
        "contract_ok": pre_checks.get("C1", {}).get("ok", True),
        "catalog_coverage_ok": all(pre_checks.get(k, {}).get("ok", True) for k in ("C3", "C5")),
        "symbols_ok": pre_checks.get("C7", {}).get("ok", True),
        "numeric_ok": pre_checks.get("C9", {}).get("ok", True),
        "missing_branch_honest": pre_checks.get("C10", {}).get("ok", True),
        "outputs_ok": pre_checks.get("C14", {}).get("ok", True),
    }
    out = {
        "ok": verdict == "PASS",
        "verdict": verdict,
        "checks_executed": len(checks),
        "checks_passed": sum(1 for v in checks.values() if v["ok"]),
        "checks_failed": failed,
        "disabled": sorted(disabled),
        "gates": gates,
        "counts": counts,
        "problems": problems,
        "n_problems": n_problems,
        "checks": checks,
        "evidence_basis": "确定性规则校验：源公式目录节点/来源 ID/结构标记对照源 XML，"
                          "符号对账用 symbol_audit.extract_symbols，数值用相对误差复算",
        "case_id": res.get("case_id") if isinstance(res, dict) else None,
        "pre_verdict": pre_verdict,
        "pre_failed": pre_failed,
        "_pre_checks": pre_checks,
        "_pre_problems": pre_probs,
    }
    return out


def _public(out):
    return {k: v for k, v in out.items() if not str(k).startswith("_")}


def _write_verification_md(path, out):
    lines = ["# verification.md — verify_check 自检报告", ""]
    lines.append("- verdict: **%s**" % out["verdict"])
    lines.append("- checks_executed: %d，checks_passed: %d，checks_failed: %s"
                 % (out["checks_executed"], out["checks_passed"],
                    ", ".join(out["checks_failed"]) or "无"))
    lines.append("- branch: %s" % out["gates"].get("branch"))
    lines.append("- counts: %s" % json.dumps(out["counts"], ensure_ascii=False))
    lines.append("")
    lines.append("## 门控")
    for k, v in out["gates"].items():
        lines.append("- %s: %s" % (k, v))
    lines.append("")
    lines.append("## 检查明细")
    for cid in ALL_CHECKS:
        if cid in out["checks"]:
            c = out["checks"][cid]
            lines.append("- %s: %s%s" % (cid, "PASS" if c["ok"] else "FAIL",
                                         "" if c["ok"] else " — " + "；".join(c["problems"][:3])))
        else:
            lines.append("- %s: SKIPPED（ablate）" % cid)
    lines.append("")
    lines.append("## 问题清单")
    if out["problems"]:
        for x in out["problems"][:60]:
            lines.append("- %s" % x)
    else:
        lines.append("- 无")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def emit_into(res_path, out_path, case_path=None, in_dir=None, out_dir=None):
    with open(res_path, "r", encoding="utf-8") as f:
        res = json.load(f)
    out = analyze(res, case=None, in_dir=in_dir, ablate=None)
    res["self_check"] = {
        "verdict": out["pre_verdict"],
        "checks_failed": out["pre_failed"],
        "checks_passed": len(out["_pre_checks"]) - len(out["pre_failed"]),
        "checks_executed": len(out["_pre_checks"]),
        "gates": out["gates"],
        "counts": out["counts"],
        "n_problems": len(out["_pre_problems"]),
        "problems": out["_pre_problems"][:20],
        "recorded_by": "verify_check.py --emit-into",
        "note": "内容级自检记录（C1–C12/C14；C13 自检一致性在下次运行复算）",
    }
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    with open(res_path, "r", encoding="utf-8") as f:
        res2 = json.load(f)
    out2 = analyze(res2, case=None, in_dir=in_dir, ablate=None)
    _write_verification_md(os.path.join(out_dir or os.path.dirname(out_path), "verification.md"), out2)
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(_public(out2), f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return out2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--in-dir", default=None)
    ap.add_argument("--out", default=None, help="校验报告 JSON 路径（默认 out-dir/verify_check.json）")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--ablate", default=None)
    ap.add_argument("--emit-into", action="store_true")
    try:
        args = ap.parse_args()
    except SystemExit:
        print("[verify_check] 参数解析失败；退出码 0")
        return 0
    try:
        case = None
        if args.case and os.path.exists(args.case):
            try:
                with open(args.case, "r", encoding="utf-8") as f:
                    case = json.load(f)
            except Exception:
                case = None
        in_dir = args.in_dir
        if not in_dir and args.case:
            in_dir = os.path.dirname(os.path.abspath(args.case))
        out_dir = args.out_dir or (os.path.dirname(os.path.abspath(args.result))
                                   if args.result else ".")
        out_path = args.out or os.path.join(out_dir, "verify_check.json")
        if args.emit_into:
            out = emit_into(args.result, out_path, args.case, in_dir, out_dir)
        else:
            with open(args.result, "r", encoding="utf-8") as f:
                res = json.load(f)
            out = analyze(res, case=case, in_dir=in_dir, ablate=args.ablate)
            try:
                with open(out_path, "w", encoding="utf-8") as f:
                    json.dump(_public(out), f, ensure_ascii=False, indent=1)
            except OSError:
                pass
            if not args.ablate:
                _write_verification_md(os.path.join(out_dir, "verification.md"), out)
        pub = _public(out)
        print(json.dumps({k: pub.get(k) for k in
                          ("verdict", "checks_executed", "checks_passed", "checks_failed",
                           "n_problems", "counts", "gates")}, ensure_ascii=False))
        if out["problems"]:
            for x in out["problems"][:25]:
                print("  - %s" % x)
    except Exception as e:
        print("[verify_check] 意外错误: %s（退出码 0）" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
