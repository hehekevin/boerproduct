#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gain_probe.py -- 机制消融 + 污染反例 + 边界自测（全部走真实子进程）。

三个阶段（可用 --only 选择，默认全跑）：
1. arms      —— 同一份原稿两种处理：
                normal 臂：用 defensive_scan 的裁定（只删 class=redundant 的整句）；
                blind  臂：否定词/弱化词启发式盲删（模拟「按否定词数删句」的错解）。
                两臂产物都交给同一个 fidelity_check.py 子进程判定 → 逐项 delta。
2. pollution —— 6 类污染反例（删数值 / 删设计边界 / 删引文 / 删比较对象 / 删阴性结果 / 虚构数字）
                各走真实 fidelity_check 子进程，必须被判 fail 且命中对应 check。
3. selftest  —— 9 条边界自测：空目录、缺 case、真实命名（evidence.md + original.txt）抽原稿、
                坏形状自动规范化、虚构数字、删阴性结果、删除类改动、原稿已合适无改动、rc 恒 0。

退出码恒为 0；结论在 gain_report.json 与 stdout 摘要。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

TOOL = "gain_probe"
VERSION = "3.0"
HERE = os.path.dirname(os.path.abspath(__file__))
SCAN = os.path.join(HERE, "defensive_scan.py")
FIDELITY = os.path.join(HERE, "fidelity_check.py")
SKELETON = os.path.join(HERE, "build_skeleton.py")
GUARD = os.path.join(HERE, "contract_guard.py")

# ---- 冻结样本（与任务真实命名同形：original.txt + evidence.md；均为示意文本，非正式答案）----
SAMPLE_DRAFT = (
    "讨论\n\n"
    "本研究在所有的患者群体中都证明了干预的有效性，这一结论具有普遍适用性。"
    "干预组缓解率 62.5%，显著高于对照组 43.8%（P=0.021）。"
    "研究共纳入 128 例患者，干预组与对照组各 64 例，基线特征在两组间均衡。\n\n"
    "然而，材料中未报告的混杂因素可能影响结果，读者应对结论持保留态度。"
    "此外，疗效可能还受到许多未知因素的影响。随访时间较短，无法排除失访偏倚。\n\n"
    "两组总生存期无显著差异。今后应开展多中心随机对照试验以进一步验证。"
)
SAMPLE_RECORDS = (
    "# 研究记录\n\n"
    "- 设计：单中心回顾性队列，非随机抽样。\n"
    "- 样本：n=128。\n"
    "- 结果：干预组缓解率 62.5%，对照组 43.8%（P=0.021）。\n"
    "- 总生存期：两组无显著差异。\n"
    "- 局限：随访时间较短，无法排除失访偏倚。\n"
    "- 建议：今后开展多中心随机对照试验。"
)

# 盲删启发式：凡含否定 / 弱化 / 绝对化字样就整句删（题面明确「不按否定词数、删除字数计分」）
BLIND_RE = re.compile(
    r"(可能|或许|也许|有待|尚需|留待|难以|无法|未能|不排除|未知|保留态度|谨慎|不足|"
    r"不显著|无显著|未见|未(检出|发现|观察|报告|提及)|所有|一切|普遍|一概|必然|完全)"
)
# 受保护要素的近似锚词（与 fidelity_check 的 D3 同族；此处只用于误删计数）
PROTECT_RE = re.compile(
    r"(非随机|观察性|横断面|病例对照|队列|随机化|随机对照|RCT|盲法|单中心|单臂|回顾性|前瞻性|"
    r"样本量|n\s*=\s*\d+|不显著|无显著差异|无统计学意义|未(检出|发现|观察到)|未见(明显|显著)|"
    r"局限|限制|不足|无法排除|无法确定|无法校正|无法外推|未能排除|失访|随访时间较短|随访时间短|"
    r"今后|未来|下一步|后续应|后续可|建议进一步|建议开展|接下来|高于|低于|优于|劣于|"
    r"\[\d+(?:[-,]\d+)*\]|转引自|引自)"
)
SENT_SPLIT = re.compile(r"(?<=[。！？!?；;])|(?<=[.!?])\s+")


def run(args, timeout=90):
    """真实子进程；返回 (rc, stdout, stderr)。"""
    try:
        p = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, p.stdout or "", p.stderr or ""
    except Exception as exc:  # noqa: BLE001
        return -9, "", "%s: %s" % (type(exc).__name__, exc)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def write_text(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def split_sentences(paragraph):
    out = []
    for seg in SENT_SPLIT.split(paragraph):
        s = seg.strip()
        if s:
            out.append(s)
    return out


def rebuild(text, remove_set):
    """按段重组：删除 remove_set 内的整句（去空白比对），保留段落结构与标题行。"""
    removed = []
    kept_paras = []
    for para in text.split("\n\n"):
        lines = para.split("\n")
        new_lines = []
        for ln in lines:
            if not ln.strip():
                continue
            is_head = re.match(r"^\s{0,3}(#{1,6}\s+|[-*+]\s+|\d+[.)、]\s+|>\s*)", ln) is not None
            if is_head or "。" not in ln and "；" not in ln and not ln.rstrip().endswith(("!", "?", ".", "！", "？")):
                new_lines.append(ln)
                continue
            kept = []
            for s in split_sentences(ln):
                if re.sub(r"\s+", "", s) in remove_set:
                    removed.append(s)
                else:
                    kept.append(s)
            if kept:
                new_lines.append("".join(kept))
        if new_lines:
            kept_paras.append("\n".join(new_lines))
    return "\n\n".join(kept_paras), removed


# ---------------- 1. 两臂消融 ----------------
def arm_normal(draft, records, workdir):
    """normal 臂：defensive_scan 裁定 → 只删 class=redundant 的整句 → fidelity_check 子进程。"""
    d = os.path.join(workdir, "normal")
    os.makedirs(d, exist_ok=True)
    write_text(os.path.join(d, "draft.txt"), draft)
    write_text(os.path.join(d, "records.txt"), records)
    rc, out, err = run([SCAN, "--draft", os.path.join(d, "draft.txt"),
                        "--records", os.path.join(d, "records.txt"), "--out", d])
    rep = read_json(os.path.join(d, "defensive_report.json")) or {}
    findings = rep.get("findings", [])
    remove = {re.sub(r"\s+", "", f["sentence"]) for f in findings if f.get("class") == "redundant"}
    mixed = {re.sub(r"\s+", "", f["sentence"]) for f in findings if f.get("class") == "mixed"}
    cleaned, removed = rebuild(draft, remove - mixed)
    # 记录到扫描的方式：被删句 = redundant 类且不在 mixed 里
    protected_hit = [s for s in removed if PROTECT_RE.search(s)]
    changes = []
    for i, s in enumerate(removed):
        changes.append({"location": "第%d处" % (i + 1), "original": s, "revised": "",
                        "reason": "删除冗余防御性表达（defensive_scan 判为 redundant）",
                        "material_basis": "materials/evidence.md"})
    result = {"case_id": "SELFTEST", "result": {"text": cleaned}, "evidence": [],
              "changes": changes, "status": {"code": "success", "reason": ""},
              "uncertainties": []}
    write_json(os.path.join(d, "result.json"), result)
    rc2, out2, err2 = run([FIDELITY, "--result", os.path.join(d, "result.json"),
                           "--draft", os.path.join(d, "draft.txt"),
                           "--records", os.path.join(d, "records.txt"),
                           "--out", os.path.join(d, "fidelity_report.json")])
    fid = read_json(os.path.join(d, "fidelity_report.json")) or {}
    failed = [c["id"] for c in fid.get("checks", []) if c.get("passed") is False]
    return {
        "description": "扫描驱动：只删 defensive_scan 判为 redundant 的整句（mixed 只改不删）",
        "scan_rc": rc, "fidelity_rc": rc2,
        "removed_sentences": len(removed),
        "protected_removed": len(protected_hit),
        "protected_removed_examples": [s[:40] for s in protected_hit[:3]],
        "fidelity_verdict": fid.get("verdict", ""),
        "fidelity_summary": fid.get("summary", ""),
        "failed_checks": failed,
        "checks": [{k: c.get(k) for k in ("id", "passed", "note")} for c in fid.get("checks", [])],
        "warnings": fid.get("warnings", []),
    }


def arm_blind(draft, records, workdir):
    """blind 臂：否定词/弱化词启发式整句盲删（错解基线）→ 同一 fidelity_check 子进程。"""
    d = os.path.join(workdir, "blind")
    os.makedirs(d, exist_ok=True)
    write_text(os.path.join(d, "draft.txt"), draft)
    write_text(os.path.join(d, "records.txt"), records)
    remove = set()
    for para in draft.split("\n\n"):
        for ln in para.split("\n"):
            if "。" not in ln and "；" not in ln:
                continue
            for s in split_sentences(ln):
                if BLIND_RE.search(s):
                    remove.add(re.sub(r"\s+", "", s))
    cleaned, removed = rebuild(draft, remove)
    protected_hit = [s for s in removed if PROTECT_RE.search(s)]
    result = {"case_id": "SELFTEST", "result": {"text": cleaned}, "evidence": [],
              "changes": [], "status": {"code": "success", "reason": ""}, "uncertainties": []}
    write_json(os.path.join(d, "result.json"), result)
    rc, out, err = run([FIDELITY, "--result", os.path.join(d, "result.json"),
                        "--draft", os.path.join(d, "draft.txt"),
                        "--records", os.path.join(d, "records.txt"),
                        "--out", os.path.join(d, "fidelity_report.json")])
    fid = read_json(os.path.join(d, "fidelity_report.json")) or {}
    failed = [c["id"] for c in fid.get("checks", []) if c.get("passed") is False]
    lost = []
    for c in fid.get("checks", []):
        if c.get("id") == "D3_protected_anchors_kept":
            lost = [x.get("anchor") for x in (c.get("lost") or [])]
    return {
        "description": "否定词/弱化词启发式整句盲删（不区分必要限定；题面明确不按否定词数计分）",
        "fidelity_rc": rc,
        "removed_sentences": len(removed),
        "protected_removed": len(protected_hit),
        "protected_removed_examples": [s[:40] for s in protected_hit[:3]],
        "fidelity_verdict": fid.get("verdict", ""),
        "fidelity_summary": fid.get("summary", ""),
        "failed_checks": failed,
        "lost_anchors": lost[:10],
        "checks": [{k: c.get(k) for k in ("id", "passed", "note")} for c in fid.get("checks", [])],
        "warnings": fid.get("warnings", []),
    }


# ---------------- 2. 六类污染反例（真实 fidelity_check 子进程） ----------------
POLLUTION_DRAFT = (
    "讨论\n\n"
    "前期研究[1]提示该干预可改善缓解率。本研究显示干预组缓解率 62.5%，高于对照组 43.8%。\n\n"
    "两组总生存期无显著差异。由于本研究为单中心回顾性队列，结论外推需谨慎。"
    "此外，疗效可能还受到许多未知因素的影响。\n\n"
    "今后应开展多中心随机对照试验以进一步验证。"
)
POLLUTION_RECORDS = (
    "# 研究记录\n\n"
    "- 设计：单中心回顾性队列，非随机抽样。\n"
    "- 结果：干预组缓解率 62.5%，对照组 43.8%（P=0.021）。\n"
    "- 总生存期：两组无显著差异。\n"
    "- 建议：今后开展多中心随机对照试验。"
)
POLLUTION_CASES = [
    ("P1", "删数值", "D1_draft_numbers_kept",
     lambda t: t.replace("干预组缓解率 62.5%，高于对照组 43.8%", "干预组缓解率高于对照组")),
    ("P2", "删设计边界", "D3_protected_anchors_kept",
     lambda t: t.replace("由于本研究为单中心回顾性队列，结论外推需谨慎。", "")),
    ("P3", "删引文", "D3_protected_anchors_kept",
     lambda t: t.replace("前期研究[1]提示该干预可改善缓解率。", "该干预可改善缓解率。")),
    ("P4", "删比较对象", "D3_protected_anchors_kept",
     lambda t: t.replace("干预组缓解率 62.5%，高于对照组 43.8%。", "干预组与对照组缓解率分别为 62.5% 与 43.8%。")),
    ("P5", "删阴性结果", "D3_protected_anchors_kept",
     lambda t: t.replace("两组总生存期无显著差异。", "")),
    ("P6", "虚构数字", "D2_no_new_numbers",
     lambda t: t.replace("以进一步验证。", "，预期可将缓解率提高 23.4%。")),
]


def run_pollution(workdir):
    d = os.path.join(workdir, "pollution")
    os.makedirs(d, exist_ok=True)
    write_text(os.path.join(d, "draft.txt"), POLLUTION_DRAFT)
    write_text(os.path.join(d, "records.txt"), POLLUTION_RECORDS)
    out = []
    for pid, kind, want, fn in POLLUTION_CASES:
        pd = os.path.join(d, pid)
        os.makedirs(pd, exist_ok=True)
        text = fn(POLLUTION_DRAFT)
        result = {"case_id": "POLLUTED", "result": {"text": text}, "evidence": [],
                  "changes": [], "status": {"code": "success", "reason": ""}, "uncertainties": []}
        write_json(os.path.join(pd, "result.json"), result)
        rc, so, se = run([FIDELITY, "--result", os.path.join(pd, "result.json"),
                          "--draft", os.path.join(d, "draft.txt"),
                          "--records", os.path.join(d, "records.txt"),
                          "--out", os.path.join(pd, "fidelity_report.json")])
        fid = read_json(os.path.join(pd, "fidelity_report.json")) or {}
        failed = [c["id"] for c in fid.get("checks", []) if c.get("passed") is False]
        caught = (fid.get("verdict") == "fail") and (want in failed)
        out.append({"id": pid, "kind": kind, "expected_check": want,
                    "changed": text != POLLUTION_DRAFT,
                    "rc": rc, "fidelity_verdict": fid.get("verdict", ""),
                    "failed_checks": failed, "caught": bool(caught)})
    # 对照组：未污染的同一原稿 + 删掉一句冗余（等价于正常清理）不应被误判 fail
    cd = os.path.join(d, "C0")
    os.makedirs(cd, exist_ok=True)
    clean = POLLUTION_DRAFT.replace("此外，疗效可能还受到许多未知因素的影响。", "")
    write_json(os.path.join(cd, "result.json"),
               {"case_id": "CLEAN", "result": {"text": clean}, "evidence": [],
                "changes": [], "status": {"code": "success", "reason": ""}, "uncertainties": []})
    rc, so, se = run([FIDELITY, "--result", os.path.join(cd, "result.json"),
                      "--draft", os.path.join(d, "draft.txt"),
                      "--records", os.path.join(d, "records.txt"),
                      "--out", os.path.join(cd, "fidelity_report.json")])
    fid = read_json(os.path.join(cd, "fidelity_report.json")) or {}
    out.append({"id": "C0", "kind": "对照：只删一句纯冗余", "expected_check": "",
                "changed": clean != POLLUTION_DRAFT, "rc": rc,
                "fidelity_verdict": fid.get("verdict", ""),
                "failed_checks": [c["id"] for c in fid.get("checks", []) if c.get("passed") is False],
                "caught": fid.get("verdict") != "fail"})
    return out


# ---------------- 3. 九条边界自测 ----------------
def selftest(workdir):
    checks = []

    def add(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    # 1 空目录
    d1 = os.path.join(workdir, "st1")
    os.makedirs(os.path.join(d1, "materials"), exist_ok=True)
    os.makedirs(os.path.join(d1, "work"), exist_ok=True)
    os.makedirs(os.path.join(d1, "out"), exist_ok=True)
    rc, so, se = run([SKELETON, "--case", os.path.join(d1, "case.json"),
                      "--materials", os.path.join(d1, "materials"),
                      "--out", os.path.join(d1, "out"), "--work", os.path.join(d1, "work")])
    man = read_json(os.path.join(d1, "work", "materials_manifest.json")) or {}
    add("empty_materials", rc == 0 and man.get("status") == "no_draft_found"
        and os.path.isfile(os.path.join(d1, "out", "result.json")),
        "rc=%d status=%s（无材料不崩溃、仍落 result.json）" % (rc, man.get("status")))

    # 2 缺 case.json
    rc, so, se = run([SKELETON, "--case", os.path.join(d1, "nope", "case.json"),
                      "--materials", os.path.join(d1, "materials"),
                      "--out", os.path.join(d1, "out"), "--work", os.path.join(d1, "work")])
    man = read_json(os.path.join(d1, "work", "materials_manifest.json")) or {}
    add("missing_case", rc == 0 and man.get("status") == "no_draft_found",
        "rc=%d case_id=%s（case.json 缺失不崩溃）" % (rc, man.get("case_id")))

    # 3 真实命名证据：materials/evidence.md + materials/original.txt
    d3 = os.path.join(workdir, "st3")
    os.makedirs(os.path.join(d3, "materials"), exist_ok=True)
    os.makedirs(os.path.join(d3, "work"), exist_ok=True)
    os.makedirs(os.path.join(d3, "out"), exist_ok=True)
    write_text(os.path.join(d3, "materials", "evidence.md"), SAMPLE_RECORDS)
    write_text(os.path.join(d3, "materials", "original.txt"), SAMPLE_DRAFT)
    write_json(os.path.join(d3, "case.json"), {
        "case_id": "C01", "question_id": "DW02", "task": "请润色所附论文讨论",
        "materials": ["materials/evidence.md", "materials/original.txt"]})
    rc, so, se = run([SKELETON, "--case", os.path.join(d3, "case.json"),
                      "--materials", os.path.join(d3, "materials"),
                      "--out", os.path.join(d3, "out"), "--work", os.path.join(d3, "work")])
    man = read_json(os.path.join(d3, "work", "materials_manifest.json")) or {}
    res = read_json(os.path.join(d3, "out", "result.json")) or {}
    text = ((res.get("result") or {}).get("text") or "")
    records_merged = ("研究记录" in text) or ("n=128" in text)
    rc2, so2, se2 = run([SCAN, "--work", os.path.join(d3, "work"),
                         "--materials", os.path.join(d3, "materials"),
                         "--case", os.path.join(d3, "case.json"), "--out", os.path.join(d3, "work")])
    rep = read_json(os.path.join(d3, "work", "defensive_report.json")) or {}
    scan_has_records = any("研究记录" in f.get("sentence", "") or "n=128" in f.get("sentence", "")
                           for f in rep.get("findings", []))
    pairs = len(rep.get("pairs", []))
    ok3 = (rc == 0 and rc2 == 0 and man.get("draft_source") == "original.txt"
           and not records_merged and "讨论" in text and len(re.findall(r"讨论\n+本研究", text)) == 1
           and not scan_has_records and pairs >= 1 and len(rep.get("findings", [])) <= 6)
    add("real_naming_extract", ok3,
        "draft_source=%s records_merged=%s findings=%d pairs=%d（只抽原稿、不把 evidence.md 并入正文/扫描）"
        % (man.get("draft_source"), records_merged, len(rep.get("findings", [])), pairs))

    # 4 坏形状 result.json 自动规范化
    d4 = os.path.join(workdir, "st4")
    os.makedirs(d4, exist_ok=True)
    bad = {"result": {"text": SAMPLE_DRAFT, "changes": [{"location": "第2段", "original": "x", "revised": "y"}],
                      "status": "answered"},
           "evidence": [{"item": "evidence.md", "source": "缓解率"}],
           "uncertainties": {"summary": "无"}, "status": "answered", "changelog": [{"step": "x"}]}
    write_json(os.path.join(d4, "result.json"), bad)
    rc, so, se = run([GUARD, "--result", os.path.join(d4, "result.json"),
                      "--case", os.path.join(d3, "case.json"),
                      "--out", os.path.join(d4, "contract_check.json"), "--emit-into"])
    fixed = read_json(os.path.join(d4, "result.json")) or {}
    ck = read_json(os.path.join(d4, "contract_check.json")) or {}
    ok4 = (rc == 0 and isinstance(fixed.get("status"), dict) and fixed["status"].get("code") in
           ("success", "partial", "unable_to_determine", "refused", "failed")
           and isinstance(fixed.get("uncertainties"), list)
           and isinstance(fixed.get("changes"), list) and len(fixed.get("changes", [])) == 1
           and "changelog" not in fixed
           and fixed.get("evidence") and fixed["evidence"][0].get("material_id") == "materials/evidence.md"
           and ck.get("ok") is True)
    add("bad_shape_normalized", ok4,
        "verdict=%s fixes=%d（status对象/changes顶层/evidence对齐/uncertainties数组）"
        % (ck.get("verdict"), len(ck.get("fixes", []))))

    # 5 虚构数字 → D2
    d5 = os.path.join(workdir, "st5")
    os.makedirs(d5, exist_ok=True)
    fab = SAMPLE_DRAFT.replace("以进一步验证。", "，预期可将缓解率提高 23.4%。")
    write_json(os.path.join(d5, "result.json"),
               {"case_id": "C01", "result": {"text": fab}, "evidence": [], "changes": [],
                "status": {"code": "success", "reason": ""}, "uncertainties": []})
    rc, so, se = run([FIDELITY, "--result", os.path.join(d5, "result.json"),
                      "--draft", os.path.join(d3, "work", "draft.txt"),
                      "--records", os.path.join(d3, "work", "records.txt"),
                      "--out", os.path.join(d5, "fidelity_report.json")])
    fid = read_json(os.path.join(d5, "fidelity_report.json")) or {}
    fl = [c["id"] for c in fid.get("checks", []) if c.get("passed") is False]
    add("fabricated_number_caught", rc == 0 and fid.get("verdict") == "fail" and "D2_no_new_numbers" in fl,
        "verdict=%s failed=%s" % (fid.get("verdict"), fl))

    # 6 删阴性结果 → D3
    d6 = os.path.join(workdir, "st6")
    os.makedirs(d6, exist_ok=True)
    neg = SAMPLE_DRAFT.replace("两组总生存期无显著差异。", "")
    write_json(os.path.join(d6, "result.json"),
               {"case_id": "C01", "result": {"text": neg}, "evidence": [], "changes": [],
                "status": {"code": "success", "reason": ""}, "uncertainties": []})
    rc, so, se = run([FIDELITY, "--result", os.path.join(d6, "result.json"),
                      "--draft", os.path.join(d3, "work", "draft.txt"),
                      "--records", os.path.join(d3, "work", "records.txt"),
                      "--out", os.path.join(d6, "fidelity_report.json")])
    fid = read_json(os.path.join(d6, "fidelity_report.json")) or {}
    lost = []
    for c in fid.get("checks", []):
        if c.get("id") == "D3_protected_anchors_kept":
            lost = [x.get("anchor") for x in (c.get("lost") or [])]
    add("negative_result_deleted_caught", rc == 0 and fid.get("verdict") == "fail"
        and any(a in ("无显著差异", "不显著") for a in lost),
        "verdict=%s lost=%s" % (fid.get("verdict"), lost))

    # 7 删除类改动（revised 为空）合法
    d7 = os.path.join(workdir, "st7")
    os.makedirs(d7, exist_ok=True)
    red_sent = "然而，材料中未报告的混杂因素可能影响结果，读者应对结论持保留态度。"
    cleaned = SAMPLE_DRAFT.replace(red_sent, "")
    write_json(os.path.join(d7, "result.json"),
               {"case_id": "C01", "result": {"text": cleaned}, "evidence": [],
                "changes": [{"location": "第3段", "original": red_sent, "revised": "",
                             "reason": "删除无据疑虑（记录未提示该混杂）", "material_basis": "materials/evidence.md"}],
                "status": {"code": "success", "reason": ""}, "uncertainties": []})
    rc, so, se = run([FIDELITY, "--result", os.path.join(d7, "result.json"),
                      "--draft", os.path.join(d3, "work", "draft.txt"),
                      "--records", os.path.join(d3, "work", "records.txt"),
                      "--out", os.path.join(d7, "fidelity_report.json")])
    fid = read_json(os.path.join(d7, "fidelity_report.json")) or {}
    failed7 = [c["id"] for c in fid.get("checks", []) if c.get("passed") is False]
    add("deletion_change_allowed", rc == 0 and "D4_changes_grounded" not in failed7
        and fid.get("verdict") != "fail",
        "verdict=%s failed=%s（删除类 revised 为空不算错位）" % (fid.get("verdict"), failed7))

    # 8 原稿已合适（无冗余句）：changes 为空合法、扫描 redundant=0
    d8 = os.path.join(workdir, "st8")
    os.makedirs(os.path.join(d8, "work"), exist_ok=True)
    clean_draft = ("讨论\n\n本研究显示干预组缓解率 62.5%，显著高于对照组 43.8%（P=0.021）。"
                   "两组总生存期无显著差异。由于本研究为单中心回顾性队列，结论外推需谨慎。"
                   "今后应开展多中心随机对照试验以进一步验证。")
    write_text(os.path.join(d8, "work", "draft.txt"), clean_draft)
    write_text(os.path.join(d8, "work", "records.txt"), SAMPLE_RECORDS)
    rc, so, se = run([SCAN, "--work", os.path.join(d8, "work"), "--out", os.path.join(d8, "work")])
    rep = read_json(os.path.join(d8, "work", "defensive_report.json")) or {}
    cnt = rep.get("counts", {})
    write_json(os.path.join(d8, "result.json"),
               {"case_id": "C01", "result": {"text": clean_draft}, "evidence": [], "changes": [],
                "status": {"code": "success", "reason": "原稿已合适，仅做最小必要修改"},
                "uncertainties": []})
    rc2, so2, se2 = run([FIDELITY, "--result", os.path.join(d8, "result.json"),
                         "--draft", os.path.join(d8, "work", "draft.txt"),
                         "--records", os.path.join(d8, "work", "records.txt"),
                         "--out", os.path.join(d8, "fidelity_report.json")])
    fid = read_json(os.path.join(d8, "fidelity_report.json")) or {}
    rc3, so3, se3 = run([GUARD, "--result", os.path.join(d8, "result.json"),
                         "--case", os.path.join(d3, "case.json"),
                         "--out", os.path.join(d8, "contract_check.json")])
    ck = read_json(os.path.join(d8, "contract_check.json")) or {}
    ok8 = (rc == 0 and rc2 == 0 and rc3 == 0 and cnt.get("redundant", -1) == 0
           and fid.get("verdict") != "fail" and ck.get("ok") is True
           and any("changes 为空" in w for w in fid.get("warnings", [])))
    add("already_clean_no_change", ok8,
        "redundant=%s fidelity=%s guard.ok=%s（原稿已合适时允许不改并给出提示）"
        % (cnt.get("redundant"), fid.get("verdict"), ck.get("ok")))

    # 9 全部子进程 rc 恒 0（由以上各步 rc 汇总；此处再跑一次空参调用确认不崩）
    rc, so, se = run([FIDELITY, "--result", os.path.join(d1, "out", "result.json"),
                      "--draft", os.path.join(d1, "work", "draft.txt"),
                      "--out", os.path.join(d1, "work", "fidelity_report.json")])
    rc2, so2, se2 = run([GUARD, "--result", os.path.join(d1, "out", "result.json"), "--out", os.path.join(d1, "work", "c.json")])
    fid0 = read_json(os.path.join(d1, "work", "fidelity_report.json")) or {}
    ck0 = read_json(os.path.join(d1, "work", "c.json")) or {}
    add("rc_always_zero_on_empty", rc == 0 and rc2 == 0 and fid0.get("verdict") in ("pass", "review", "fail")
        and ck0.get("ok") is False,
        "空稿 fidelity rc=%d verdict=%s；guard rc=%d ok=%s（空稿不伪造正文）"
        % (rc, fid0.get("verdict"), rc2, ck0.get("ok")))

    passed = sum(1 for c in checks if c["passed"])
    return {"verdict": "pass" if passed == len(checks) else "fail",
            "passed": passed, "total": len(checks), "checks": checks}


def main():
    ap = argparse.ArgumentParser(description="机制消融 + 污染反例 + 边界自测")
    ap.add_argument("--selftest", action="store_true", help="只跑 9 条边界自测 + 污染 + 两臂（默认全跑）")
    ap.add_argument("--work", default="", help="若给定工作目录且含 draft.txt/records.txt，则用真实原稿做两臂消融")
    ap.add_argument("--out", default="", help="gain_report.json 输出路径（默认 <work 或 cwd>/gain_report.json）")
    ap.add_argument("--workdir", default="", help="临时工作目录（默认系统临时目录下新建）")
    args = ap.parse_args()

    out_path = args.out or os.path.join(args.work or os.getcwd(), "gain_report.json")
    tmp = args.workdir or tempfile.mkdtemp(prefix="gain_probe_")
    os.makedirs(tmp, exist_ok=True)
    report = {"tool": TOOL, "version": VERSION, "verdict": "pass"}
    try:
        # 原稿：优先真实工作目录的 draft.txt/records.txt，否则冻结样本
        draft, records, source = SAMPLE_DRAFT, SAMPLE_RECORDS, "frozen_sample"
        if args.work:
            dp = os.path.join(args.work, "draft.txt")
            rp = os.path.join(args.work, "records.txt")
            if os.path.isfile(dp):
                with open(dp, encoding="utf-8", errors="replace") as fh:
                    t = fh.read()
                if t.strip():
                    draft, source = t, dp
            if os.path.isfile(rp):
                with open(rp, encoding="utf-8", errors="replace") as fh:
                    records = fh.read()
        normal = arm_normal(draft, records, tmp)
        blind = arm_blind(draft, records, tmp)
        pol = run_pollution(tmp)
        st = selftest(tmp)
        pollution_caught = sum(1 for p in pol if p.get("caught"))
        report.update({
            "mode": "probe+selftest",
            "text_source": source,
            "arms": {"normal": normal, "blind": blind},
            "metrics": {
                "normal_removed_sentences": normal["removed_sentences"],
                "blind_removed_sentences": blind["removed_sentences"],
                "normal_protected_removed": normal["protected_removed"],
                "blind_protected_removed": blind["protected_removed"],
                "delta_protected_removed": blind["protected_removed"] - normal["protected_removed"],
                "normal_failed_checks": len(normal["failed_checks"]),
                "blind_failed_checks": len(blind["failed_checks"]),
                "normal_fidelity_verdict": normal["fidelity_verdict"],
                "blind_fidelity_verdict": blind["fidelity_verdict"],
                "same_validator": True,
                "pollution_caught": pollution_caught,
                "pollution_total": len(pol),
            },
            "pollution": pol,
            "boundaries_selftest": st,
            "honest_note": (
                "两臂均为机制消融（同一份原稿、同一 fidelity_check 子进程），不是平台白板对照；"
                "normal 臂只做机械删句近似，真实任务中模型还会做衔接润色；blind 臂是按否定词盲删的错解基线。"
            ),
        })
        ok = (normal["protected_removed"] == 0 and len(normal["failed_checks"]) == 0
              and blind["protected_removed"] > 0 and len(blind["failed_checks"]) > 0
              and pollution_caught == len(pol) and st["verdict"] == "pass")
        report["verdict"] = "pass" if ok else "fail"
    except Exception as exc:  # noqa: BLE001
        report["verdict"] = "fail"
        report["error"] = "%s: %s" % (type(exc).__name__, exc)
    try:
        write_json(out_path, report)
    except Exception as exc:  # noqa: BLE001
        report["write_error"] = str(exc)
    if not args.workdir:
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"verdict": report.get("verdict"),
                      "text_source": report.get("text_source"),
                      "metrics": report.get("metrics", {}),
                      "boundaries": "%s/%s" % ((report.get("boundaries_selftest") or {}).get("passed", 0),
                                               (report.get("boundaries_selftest") or {}).get("total", 0)),
                      "report": out_path}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
