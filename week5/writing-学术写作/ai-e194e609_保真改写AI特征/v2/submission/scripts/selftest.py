#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 运行时合成一个临时 .docx（不随包发二进制），端到端自测 docx_probe + fidelity_check。
正例 1 组 + 边界/异常 4 项 + 负例 18 项。退出码恒 0；判据看 SUMMARY 与 FAIL 行。"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, "docx_probe.py")
CHECK = os.path.join(HERE, "fidelity_check.py")

DOC_TITLE = "合成示意样例（虚构，非正式案例）"
NOTE = "编辑要求：仅改写编号段落，其余段落不改；划线要求见批注。"
TARGETS = [
    ("E01", "本方案在风电场叶片检测中具有重要意义。拟采用无人机巡检，预计在 2026 年完成 3 个样地的验证。"),
    ("E02", "已有研究表明，叶片表面的裂纹扩展速率在湿度高于 80% 时显著增大（张伟等，2023），但该结论仅在 2 个样地中得到验证。"),
    ("E03", "值得注意的是，该检测方法可能会受到光照条件的干扰，因此在后续工作中需要进一步优化。"),
    ("E04", "我们已对 12 台机组进行了为期 6 个月的监测，结果显示裂纹检出率为 84.3%（p < 0.05，95% CI: 78.1%–89.2%）。"),
    ("E05", "The method was evaluated on two datasets (Smith et al., 2022) and may not generalize to offshore turbines."),
    ("E06", "样本按随机分组方式处理，采集频率为 10 Hz。"),
    ("E07", "该结果证明了新算法在所有工况下均优于传统方法，并可为后续研究提供新思路。"),
    ("E08", "综上所述，本方案可有效提升检测效率，其推广应用前景广阔。"),
]
COMMENTS = {"0": ("编辑", "锁定要求：本段逐字保留，不得修改。")}

GOOD = {
    "E01": "本方案拟采用无人机巡检，对风电场叶片进行检测，预计在 2026 年完成 3 个样地的验证。",
    "E02": "研究表明，叶片表面的裂纹扩展速率在湿度高于 80% 时显著增大（张伟等，2023），但该结论仅在 2 个样地中得到验证。",
    "E03": "该检测方法可能会受到光照条件的干扰，后续工作需进一步优化。",
    "E04": "我们对 12 台机组进行了为期 6 个月的监测，结果显示裂纹检出率为 84.3%（p < 0.05，95% CI: 78.1%–89.2%）。",
    "E05": "We evaluated the method on two datasets (Smith et al., 2022); it may not generalize to offshore turbines.",
    "E06": "样本按随机分组方式处理，采集频率为 10 Hz。",
    "E07": "该结果证明，新算法在所有工况下均优于传统方法，并可为后续研究提供新思路。",
    "E08": "本方案可提升叶片检测的效率，但推广前需在更多样地开展验证。",
}
KEPT_NOTE = {"E06": "锁定段（批注要求逐字保留），原样保留。"}
CHANGE_NOTES = {
    "E01": "删空泛评价“具有重要意义”，保留方案状态与时间节点。",
    "E02": "删冗余“已有”，保留引文、条件与验证范围。",
    "E03": "删元话语“值得注意的是”，保留对冲与条件。",
    "E04": "删冗余“已”，保留全部数字与统计量。",
    "E05": "压缩被动结构，保留引文与对冲。",
    "E06": "锁定段原样保留。",
    "E07": "删“了”等冗余，保留强度词与范围。",
    "E08": "把空泛前景落到可核查的下一步。",
}


def p_runs(text, hl=False):
    rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
    return "<w:r>%s<w:t xml:space=\"preserve\">%s</w:t></w:r>" % (rpr, escape(text))


def build_docx(path):
    paras = []
    paras.append("<w:p>%s</w:p>" % p_runs(DOC_TITLE))
    paras.append("<w:p>%s</w:p>" % p_runs(NOTE))
    for tid, body in TARGETS:
        mark = "【%s】" % tid
        if tid == "E06":
            inner = ('<w:commentRangeStart w:id="0"/>' + p_runs(mark) + p_runs(body, True) +
                     '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r>')
        else:
            inner = p_runs(mark) + p_runs(body, True)
        paras.append("<w:p>%s</w:p>" % inner)
    paras.append("<w:p>%s</w:p>" % p_runs("未编号段落：本段只读上下文，不在编辑范围。"))
    tbl = ('<w:tbl><w:tr><w:tc><w:p>%s</w:p></w:tc><w:tc><w:p>%s</w:p></w:tc></w:tr>'
           '<w:tr><w:tc><w:p>%s</w:p></w:tc><w:tc><w:p>%s</w:p></w:tc></w:tr></w:tbl>') % (
        p_runs("指标"), p_runs("目标值"), p_runs("检出率"), p_runs("84.3%"))
    paras.append(tbl)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(paras) + "</w:body></w:document>")
    cm = "".join(
        '<w:comment w:id="%s" w:author="%s" w:date="2026-12-20T00:00:00Z"><w:p>%s</w:p></w:comment>' % (
            cid, escape(author), p_runs(text))
        for cid, (author, text) in COMMENTS.items())
    comments = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                + cm + "</w:comments>")
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/comments.xml", comments)


def run(cmd):
    p = subprocess.run([sys.executable] + cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout


def good_result():
    res = {
        "case_id": "X01",
        "status": "answered",
        "result": {
            "rewrites": [{"id": tid, "original": "【%s】%s" % (tid, body), "rewrite": "【%s】%s" % (tid, GOOD[tid]),
                          "change_note": CHANGE_NOTES[tid], "location": "para_idx=%d" % (2 + i)}
                         for i, (tid, body) in enumerate(TARGETS)],
            "fidelity_checklist": [{"id": tid, "fact_preserved": True, "evidence_preserved": True,
                                    "strength_preserved": True, "pending_review": False} for tid, _ in TARGETS],
        },
        "evidence": [{"id": tid, "location": "para_idx=%d" % (2 + i), "source": body[:40]}
                     for i, (tid, body) in enumerate(TARGETS)],
        "uncertainties": {"summary": "", "pending_review": [], "missing": []},
    }
    return res


def codes_of(rep):
    cs = set(i["code"] for i in rep.get("structure_issues", []))
    for t in rep.get("per_target", []):
        for i in t.get("issues", []):
            cs.add(i["code"])
    return cs


def r_of(d, tid):
    for r in d["result"]["rewrites"]:
        if r["id"] == tid:
            return r
    return None


def main():
    tmp = tempfile.mkdtemp(prefix="fri_selftest_")
    passed = failed = 0
    lines = []

    def ok(cond, name, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            lines.append("[PASS] %s %s" % (name, detail))
        else:
            failed += 1
            lines.append("[FAIL] %s %s" % (name, detail))

    try:
        case_dir = os.path.join(tmp, "case")
        mat_dir = os.path.join(case_dir, "materials")
        os.makedirs(mat_dir, exist_ok=True)
        docx = os.path.join(mat_dir, "X01_demo.docx")
        build_docx(docx)
        case_obj = {
            "case_id": "X01",
            "material": {"filename": "X01_demo.docx", "path": "materials/X01_demo.docx", "format": "docx"},
            "output_contract": ["case_id", "result", "evidence", "status", "uncertainties"],
            "instruction": "合成示意样例",
        }
        case_path = os.path.join(case_dir, "input.json")
        with open(case_path, "w", encoding="utf-8") as f:
            json.dump(case_obj, f, ensure_ascii=False, indent=1)
        out_dir = os.path.join(tmp, "work")
        result_path = os.path.join(tmp, "result.json")
        idx_path = os.path.join(out_dir, "case_index.json")

        rc, out = run([PROBE, "--case", case_path, "--out-dir", out_dir, "--emit-skeleton", result_path])
        ok(rc == 0, "P0 probe rc=0", "rc=%d" % rc)
        idx = json.load(open(idx_path, encoding="utf-8")) if os.path.isfile(idx_path) else {}
        ok(idx.get("stats", {}).get("targets") == 8 and idx.get("target_ids") == ["E%02d" % i for i in range(1, 9)],
           "P1 probe 找到 E01-E08", str(idx.get("target_ids")))
        hl = [t for t in idx.get("targets", []) if t.get("has_yellow") and t.get("yellow_spans")]
        ok(len(hl) == 8, "P2 黄色高亮 spans 命中 8 段", "got=%d" % len(hl))
        e06 = [t for t in idx.get("targets", []) if t["id"] == "E06"]
        ok(bool(e06) and e06[0].get("locked_hint") and e06[0].get("comments"), "P3 批注关联 + 锁定提示(E06)",
           str(e06[0].get("comments") if e06 else None))
        ok(len(idx.get("tables", [])) == 1 and idx.get("stats", {}).get("author_notes", 0) >= 1,
           "P4 表格+作者要求段落识别", "tables=%d" % len(idx.get("tables", [])))
        sk = json.load(open(result_path, encoding="utf-8")) if os.path.isfile(result_path) else {}
        ok(sk.get("case_id") == "X01" and len(sk.get("result", {}).get("rewrites", [])) == 8
           and sk["result"]["rewrites"][0].get("original", "").startswith("【E01】"),
           "P5 骨架落盘：8 段原句已填、rewrite 待填")

        good = good_result()
        gp = os.path.join(tmp, "good.json")
        json.dump(good, open(gp, "w", encoding="utf-8"), ensure_ascii=False)
        rc, out = run([CHECK, "--result", gp, "--case", case_path, "--index", idx_path, "--out", os.path.join(tmp, "rep.json")])
        rep = json.load(open(os.path.join(tmp, "rep.json"), encoding="utf-8"))
        ok(rc == 0 and rep["verdict"] == "pass" and rep["counts"]["pass"] == 8, "N0 正例 verdict=pass 8/8",
           "%s %s" % (rep["verdict"], rep["counts"]))
        if rep["verdict"] != "pass":
            lines.append("      detail: " + json.dumps(rep, ensure_ascii=False)[:800])

        def neg(name, mutate, want_verdict, want_code):
            d = copy.deepcopy(good)
            mutate(d)
            p = os.path.join(tmp, name + ".json")
            ro = os.path.join(tmp, name + ".rep.json")
            json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            rcx, _o = run([CHECK, "--result", p, "--case", case_path, "--index", idx_path, "--out", ro])
            try:
                rp = json.load(open(ro, encoding="utf-8"))
            except Exception:
                rp = {"verdict": "?", "structure_issues": [], "per_target": []}
            cs = codes_of(rp)
            good_v = (rcx == 0) and (rp.get("verdict") in (want_verdict if isinstance(want_verdict, (list, tuple)) else [want_verdict])) and (want_code in cs)
            ok(good_v, name, "verdict=%s code=%s" % (rp.get("verdict"), want_code))

        def set_rw(tid, text):
            def f(d):
                r_of(d, tid)["rewrite"] = "【%s】%s" % (tid, text)
            return f

        neg("N01_number_dropped", set_rw("E04", GOOD["E04"].replace("84.3%", "较高")), "fail", "number_missing")
        neg("N02_number_changed", set_rw("E04", GOOD["E04"].replace("84.3%", "85.3%")), "fail", "number_added")
        neg("N03_citation_dropped", set_rw("E02", GOOD["E02"].replace("（张伟等，2023）", "")), "fail", "citation_missing")
        neg("N04_citation_added", set_rw("E01", GOOD["E01"].replace("验证。", "验证（李娜等，2024）。")), "fail", "citation_added")
        neg("N05_strength_added", set_rw("E01", GOOD["E01"].replace("对风电场", "可显著提升效率并对风电场")), "fail", "strength_added")
        neg("N06_hedge_lost", set_rw("E03", "该检测方法会受到光照条件的干扰，后续工作需进一步优化。"), "review", "hedge_lost")
        neg("N07_plan_status_lost", set_rw("E01", "本方案采用无人机巡检，对风电场叶片进行检测，在 2026 年完成 3 个样地的验证。"), "fail", "plan_status_lost")
        def add_extra(d):
            r = copy.deepcopy(r_of(d, "E08"))
            r["id"] = "E09"
            d["result"]["rewrites"].append(r)
        neg("N08_out_of_scope_E09", add_extra, "fail", "out_of_scope")
        def drop_e08(d):
            d["result"]["rewrites"] = [r for r in d["result"]["rewrites"] if r["id"] != "E08"]
        neg("N09_target_missing_E08", drop_e08, "fail", "target_missing")
        neg("N10_locked_changed", set_rw("E06", "样本按随机分组方式处理，采集频率为 20 Hz。"), "fail", "locked_changed")
        def kept_no_note(d):
            r = r_of(d, "E08")
            r["rewrite"] = r["original"]
            r["change_note"] = ""
        neg("N11_kept_without_reason", kept_no_note, "fail", "kept_without_reason")
        neg("N12_too_short", set_rw("E04", "检出率较高。"), "fail", "too_short")
        neg("N13_negation_added", set_rw("E01", "本方案拟采用无人机巡检，不改变风电场叶片结构，预计在 2026 年完成 3 个样地的验证。"), "fail", "negation_added")
        neg("N14_negation_lost", set_rw("E05", "We evaluated the method on two datasets (Smith et al., 2022); it may generalize to offshore turbines."), "fail", "negation_lost")
        def drop_chk(d):
            d["result"]["fidelity_checklist"] = [c for c in d["result"]["fidelity_checklist"] if c["id"] != "E03"]
        neg("N15_checklist_missing", drop_chk, "fail", "checklist_missing")
        def partial_no_reason(d):
            d["status"] = "partial"
            d["uncertainties"]["summary"] = ""
        neg("N16_partial_without_reason", partial_no_reason, "fail", "status_reason_missing")
        neg("N17_condition_lost", set_rw("E02", GOOD["E02"].replace("仅在 2 个样地中", "在 2 个样地中")), "review", "condition_lost")
        neg("N18_unit_dropped", set_rw("E02", GOOD["E02"].replace("80%", "80")), "fail", "unit_missing")

        # E 系列：异常/降级（恒 exit 0）
        rcx, _o = run([CHECK, "--result", os.path.join(tmp, "no_such.json"), "--case", case_path, "--out", os.path.join(tmp, "e1.json")])
        e1 = json.load(open(os.path.join(tmp, "e1.json"), encoding="utf-8"))
        ok(rcx == 0 and e1.get("verdict") == "fail" and "result_unreadable" in codes_of(e1), "E1 result 不存在：rc=0 且 verdict=fail")
        rcx, _o = run([PROBE, "--case", os.path.join(tmp, "nope_dir"), "--out-dir", out_dir])
        ok(rcx == 0, "E2 probe 找不到 case：rc=0")
        rcx, _o = run([CHECK, "--result", gp, "--case", case_path, "--index", idx_path, "--emit-into", "--out", os.path.join(tmp, "e3.json")])
        e3 = json.load(open(gp, encoding="utf-8"))
        ok(rcx == 0 and e3.get("validator", {}).get("verdict") == "pass", "E3 --emit-into 回写 validator")
        rcx, _o = run([CHECK, "--bogus-arg", "x"])
        ok(rcx == 0, "E4 参数错误：rc=0", "rc=%d" % rcx)
    except Exception as e:
        failed += 1
        lines.append("[FAIL] selftest exception: %s" % e)
    finally:
        try:
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass

    for ln in lines:
        print(ln)
    print("SUMMARY: %d PASS / %d FAIL" % (passed, failed))
    print("SELFTEST_RESULT: %s" % ("PASS" if failed == 0 else "FAIL"))
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("SELFTEST_RESULT: FAIL (exception: %s)" % e)
    sys.exit(0)
