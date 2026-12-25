#!/usr/bin/env python3
"""ablate_compare.py — 机制消融两臂对照（同一实现、同一校验器，逐项 delta）。

这不是平台白板对照：两臂共用同一份代码与同一合成夹具，差别只在机制开关：
  完整臂     template + budget + notes_gate + 证据校验 全开
  无模板臂   --ablate template            （不克隆模板，退回内置最小模板）
  无预算臂   --ablate budget              （不按字号阶梯收缩）
  无备注闸臂 绕过 set-notes 闸门直写雷同备注（模拟 notes_gate 关闭）
校验器 deck_verify 对两臂各跑一遍，输出每项 PASS/FAIL 与 delta。

用法: ablate_compare.py [--workdir DIR] [--json-out ablation.json]
依赖: 仅标准库 + 同包 scripts/（合成模板与 PNG 在运行时生成，仓库不含二进制）
退出码恒 0；结论写 JSON。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import deck_build as K  # noqa: E402
import deck_edit as E  # noqa: E402
import deck_preview as P  # noqa: E402
import deck_verify as V  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CHECKS = ["readable", "spec_match", "slide_count", "title_present", "placeholder_used",
          "geometry_in_page", "budget_recheck", "notes_gate", "figure_embedded",
          "evidence_numbers", "template_preserved"]

PAPER_TEXT = """城市绿地与夏季地表温度：一项多站点观测研究
摘要：我们在 2024 年观测了 32 个站点，发现地表温度平均降低 2.4°C（p < 0.01）。
冠层覆盖度解释了 41.7% 的方差，基线模型为 38.2%；均方根误差由 1.12 降至 0.86，提升 3.5 个百分点。
方法：每个站点在 14:00 观测，连续 10 天，记录冠层覆盖度与地表温度。
结果：12 sites smaller than 1 ha showed a cooling of 1.1°C; 12 sites between 1 and 5 ha showed 2.4°C;
8 sites larger than 5 ha showed 3.2°C.
Figure 1: Study sites and measurement timeline.
Table 1: Cooling effect by park size.
局限：未覆盖冬季，且仅 1 个城市；样本量为 32 个站点。"""

GOOD_NOTES = {
    1: "承上：无，本页定场。强调：研究对象是 2024 年观测的 32 个站点，不是实验室数据。预判：样本量够不够？→ 见方法页的 10 天连续观测。",
    2: "承上：标题页给出研究对象，本页给出主结果。强调：2.4°C 与 41.7%/38.2% 均为原文逐字，未取整。预判：误差指标是多少？→ 见结果页的 RMSE 0.86 与 1.12。",
    3: "承上：结果页给了降温幅度，本页说明数据怎么来。强调：Figure 1 是观测流程示意，不能从图上读数值；数值只在结果页出现。预判：站点怎么选？→ 覆盖 1 ha 以下到 5 ha 以上三类规模。",
    4: "承上：方法页说明怎么测，本页按公园规模给出分组结果。强调：表中 12/12/8 与 1.1/2.4/3.2 均来自原文，Figure 1 与 Table 1 编号未改写。预判：大公园降温更强吗？→ 原文只做描述，未做显著性检验。",
}

DUP_NOTES = "2024 年观测 32 个站点 地表温度平均降低 2.4°C（p < 0.01） 冠层覆盖解释 41.7% 的方差（基线 38.2%）"


def make_png(path, w=96, h=60):
    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            if y > h * 0.7:
                row += bytes((32, 80, 160))
            elif (x // 12 + y // 12) % 2 == 0:
                row += bytes((196, 222, 250))
            else:
                row += bytes((244, 248, 255))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return path


def good_spec(fig_path):
    return {
        "deck_meta": {"title": "城市绿地与夏季地表温度（合成示例）", "audience": "课题组", "language": "zh"},
        "slides": [
            {"no": 1, "role": "hook", "layout": "title", "title": "城市绿地与夏季地表温度",
             "subtitle": ["组会汇报 · 合成示例（2024 年观测）"], "notes": GOOD_NOTES[1]},
            {"no": 2, "role": "result", "layout": "bullets", "title": "主结果：平均降温 2.4°C",
             "bullets": ["2024 年观测 32 个站点", "地表温度平均降低 2.4°C（p < 0.01）",
                         "冠层覆盖解释 41.7% 的方差（基线 38.2%）"], "notes": GOOD_NOTES[2]},
            {"no": 3, "role": "method", "layout": "bullets+figure", "title": "方法：多站点同步观测",
             "bullets": ["每个站点在 14:00 观测，连续 10 天", "记录冠层覆盖度与地表温度（Figure 1）"],
             "figure": {"path": fig_path, "caption": "Figure 1: Study sites and measurement timeline."},
             "notes": GOOD_NOTES[3]},
            {"no": 4, "role": "result", "layout": "table", "title": "冷却效应：按公园规模分组（Table 1）",
             "table": {"rows": [["规模", "站点数", "降温"], ["1 ha 以下", "12", "1.1°C"],
                                ["1–5 ha", "12", "2.4°C"], ["5 ha 以上", "8", "3.2°C"]]},
             "notes": GOOD_NOTES[4]},
        ],
    }


def long_spec():
    a = "长句说明：本页用于验证版面预算，当要点较多时按阶梯缩小字号，而不是让文字溢出页面底线。"
    b = "补充说明：本条要点覆盖站点筛选、观测时段与质量控制，引用数值均来自原文。"
    ords = ["甲", "乙", "丙", "丁", "戊", "己"]
    bullets = [a + b + "标记%s；所有数值与图号均可在原文逐字核对。" % ords[i] for i in range(6)]
    return {
        "deck_meta": {"title": "长正文夹具（合成）", "language": "zh"},
        "slides": [
            {"no": 1, "role": "hook", "layout": "title", "title": "长正文版面预算验证",
             "subtitle": ["2024 年观测 · 合成示例"],
             "notes": "承上：无，本页定场。强调：本夹具只用来验证版面预算与字号阶梯，不承载新的研究结论。预判：要点多了会怎样？→ 下一页缩字号而不是溢出。"},
            {"no": 2, "role": "result", "layout": "bullets", "title": "长正文：多条要点", "bullets": bullets,
             "notes": "承上：标题页说明用途，本页给出六条长要点。强调：字号沿 18/16/14/12/11/10 阶梯下降，最低 10pt。预判：10pt 还放得下吗？→ 放不下时 trim 并告警。"},
        ],
    }


def _verify_map(deck, spec, template, paper):
    out = V.verify(deck, spec=spec, template=template, paper_text=paper)
    m = {c["name"]: c["status"] for c in out["checks"]}
    fails = [{"name": c["name"], "detail": c["detail"]} for c in out["checks"] if c["status"] == "FAIL"]
    return m, fails, out


def make_template(path):
    """合成一份「组织方模板」：在内置最小模板上改主题强调色与母版页脚，
    使「克隆模板」与「退回内置模板」两臂在指纹与配色上可区分。"""
    tp = K.minimal_template_parts()
    for name in list(tp):
        if name.startswith("ppt/theme/") and name.endswith(".xml"):
            s = tp[name].decode("utf-8").replace('val="1D4ED8"', 'val="0F766E"', 1)
            tp[name] = s.encode("utf-8")
        elif name.startswith("ppt/slideMasters/slideMaster") and name.endswith(".xml"):
            s = tp[name].decode("utf-8").replace("段站模板 · 学术汇报", "组织方模板 · 消融示例")
            tp[name] = s.encode("utf-8")
    K.write_package(tp, path)
    return path


def run_all(workdir, json_out=None):
    os.makedirs(workdir, exist_ok=True)
    paper = V._strip_page_anchors(PAPER_TEXT)
    # 合成模板（组织方模板：改过主题强调色与母版页脚）与合成图
    tpl = make_template(os.path.join(workdir, "template.pptx"))
    fig = make_png(os.path.join(workdir, "fig.png"))
    spec = good_spec(fig)
    lspec = long_spec()
    arms = {}
    logs = {}

    # ---------------- 完整臂 ----------------
    full = os.path.join(workdir, "full.pptx")
    logs["full"] = K.build_deck(spec, full, template=tpl)
    m_full, fails_full, _ = _verify_map(full, spec, tpl, paper)

    # 编辑链（完整臂）：闸门拒绝雷同备注 → 正常改备注 → 改标题 → 替换文本 → 追加一页
    edited = os.path.join(workdir, "edited.pptx")
    shutil.copyfile(full, edited)
    vfile = os.path.join(workdir, "versions.jsonl")
    if os.path.exists(vfile):
        os.remove(vfile)
    edits = []
    r1 = _edit(edited, "set-notes", "--slide", "2", "--notes-file", _write(workdir, "dup.txt", DUP_NOTES),
               "--versions", vfile)
    edits.append({"op": "set-notes(雷同备注)", "ok": r1.get("ok"), "reason": r1.get("reason")})
    good_note2 = ("承上：本页是主结果页，数字均已与原文核对。强调：2.4°C / 41.7% / 38.2% 不取整、不改写。"
                  "预判：样本量多大？→ 32 个站点、10 天连续观测，见方法页。")
    r2 = _edit(edited, "set-notes", "--slide", "2", "--text", good_note2, "--versions", vfile)
    edits.append({"op": "set-notes(合规备注)", "ok": r2.get("ok")})
    r3 = _edit(edited, "set-title", "--slide", "2", "--text", "主结果：平均降温 2.4°C（已核对原文）",
               "--versions", vfile)
    edits.append({"op": "set-title", "ok": r3.get("ok")})
    r4 = _edit(edited, "replace-text", "--slide", "3", "--old", "连续 10 天", "--new", "连续 10 天观测",
               "--versions", vfile)
    edits.append({"op": "replace-text", "ok": r4.get("ok"), "replaced": r4.get("replaced")})
    add_spec = {"layout": "bullets", "title": "局限：未覆盖冬季",
                "bullets": ["未覆盖冬季，且仅 1 个城市", "样本量为 32 个站点"],
                "notes": "承上：结论页之后补边界。强调：限制来自原文自述，不是我们的推测。预判：能否外推到其他城市？→ 原文只观测了 1 个城市，不能。"}
    r5 = _edit(edited, "add-slide", "--after", "4", "--spec", _write(workdir, "add.json", json.dumps(add_spec, ensure_ascii=False)),
               "--versions", vfile)
    edits.append({"op": "add-slide", "ok": r5.get("ok")})
    r6 = _edit(edited, "delete-shape", "--slide", "1", "--name", "NoSuchShape", "--versions", vfile)
    edits.append({"op": "delete-shape(不存在)", "ok": r6.get("ok"), "reason": r6.get("reason")})
    m_edit, fails_edit, _ = _verify_map(edited, None, tpl, paper)
    pv = os.path.join(workdir, "previews")
    plog = P.preview(edited, pv)
    m_full["edit_sequence"] = "PASS" if [e.get("ok") for e in edits] == [False, True, True, True, True, False] else "FAIL"
    m_full["notes_write_guard"] = "PASS" if (
        r1.get("ok") is False and str(r1.get("reason", "")).startswith("notes_")) else "FAIL"
    m_full["edited_deck_verify"] = "PASS" if all(v == "PASS" for v in m_edit.values()) else "FAIL"
    m_full["preview_rendered"] = "PASS" if (plog["slides_rendered"] == 5 and plog["warnings_total"] == 0) else "FAIL"
    arms["full"] = {"checks": m_full, "fails": fails_full, "edited_fails": fails_edit, "edits": edits,
                    "body_font_pt": [s.get("body_font_pt") for s in logs["full"]["slides"]],
                    "build_warnings": len(logs["full"]["warnings"]),
                    "slides": len(logs["full"]["slides"])}

    # ---------------- 无模板臂 ----------------
    nt = os.path.join(workdir, "no_template.pptx")
    logs["no_template"] = K.build_deck(spec, nt, ablate=["template"])
    m_nt, fails_nt, _ = _verify_map(nt, spec, tpl, paper)
    arms["no_template"] = {"checks": m_nt, "fails": fails_nt,
                           "builder": logs["no_template"]["builder"],
                           "template_fp_output": logs["no_template"]["template_fingerprint"],
                           "template_fp_org": K.template_fingerprint(K.load_parts(tpl))["sha256"]}

    # ---------------- 预算机制（长正文：完整 vs 消融 budget） ----------------
    lf = os.path.join(workdir, "long_full.pptx")
    lb = os.path.join(workdir, "long_nobudget.pptx")
    logs["long_full"] = K.build_deck(lspec, lf, template=tpl)
    logs["long_nobudget"] = K.build_deck(lspec, lb, template=tpl, ablate=["budget"])
    m_lf, fails_lf, _ = _verify_map(lf, lspec, tpl, paper)
    m_lb, fails_lb, _ = _verify_map(lb, lspec, tpl, paper)
    arms["full_long"] = {"checks": m_lf, "fails": fails_lf,
                         "body_font_pt": [s.get("body_font_pt") for s in logs["long_full"]["slides"]]}
    arms["no_budget"] = {"checks": m_lb, "fails": fails_lb,
                         "body_font_pt": [s.get("body_font_pt") for s in logs["long_nobudget"]["slides"]]}

    # ---------------- 无备注闸臂：绕过 set-notes 直写雷同备注 ----------------
    ng = os.path.join(workdir, "no_notes_gate.pptx")
    parts = K.load_parts(full)
    res = K.resolve_parts(parts)
    sl2 = res["slides"][1]
    if sl2.get("notes_part"):
        parts[sl2["notes_part"]] = K.notes_xml(DUP_NOTES).encode("utf-8")
    else:
        st = {"notes_idx": K._max_num_part(parts, r"ppt/notesSlides/notesSlide(\d+)\.xml$")}
        np = K.ensure_notes(parts, res["model"], sl2["part"], DUP_NOTES, st)
        K.add_relationships(parts, sl2["part"], [(K.REL_TYPES["notesSlide"],
                                                  os.path.relpath(np, "ppt/slides").replace("\\", "/"))])
    K.write_package(parts, ng)
    m_ng, fails_ng, _ = _verify_map(ng, None, tpl, paper)
    arms["no_notes_gate"] = {"checks": m_ng, "fails": fails_ng,
                             "note": "把第 2 页备注替换为正文复述（等同闸门关闭时 set-notes 的放行结果）"}

    # ---------------- delta ----------------
    delta = []
    for arm, base in (("no_template", "full"), ("no_notes_gate", "full"),
                      ("no_budget", "full_long"), ("full_long", "full")):
        for ck in CHECKS + ["edit_sequence", "notes_write_guard", "edited_deck_verify", "preview_rendered"]:
            a = arms[arm]["checks"].get(ck)
            b = arms[base]["checks"].get(ck)
            if a is not None and b is not None and a != b:
                delta.append({"arm": arm, "baseline": base, "check": ck, "baseline_status": b, "arm_status": a})

    out = {"tool": "ablate_compare", "honest_note": "机制消融对照：两臂共用同一实现与同一合成夹具，"
                                                     "仅切换机制开关（--ablate template/budget、绕过 set-notes 闸门），"
                                                     "不是平台白板对照，也不代表官方评分。",
           "checks": CHECKS + ["edit_sequence", "notes_write_guard", "edited_deck_verify", "preview_rendered"],
           "arms": arms, "delta": delta, "workdir": workdir}
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    return out


def _write(workdir, name, text):
    p = os.path.join(workdir, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def _edit(deck, *args):
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        E.run([deck] + list(args))
    line = (buf.getvalue() or "").strip().splitlines()
    try:
        return json.loads(line[-1]) if line else {"ok": False, "reason": "no_output"}
    except Exception:
        return {"ok": False, "reason": "unparsable_output", "raw": buf.getvalue()[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="机制消融两臂对照（同一校验器）")
    ap.add_argument("--workdir", default=os.path.join(HERE, "_ablate_work"))
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)
    try:
        out = run_all(args.workdir, args.json_out)
        brief = {"ok": True, "arms": {k: {"pass": sum(1 for v in a["checks"].values() if v == "PASS"),
                                          "fail": sum(1 for v in a["checks"].values() if v == "FAIL"),
                                          "n_checks": len(a["checks"])} for k, a in out["arms"].items()},
                 "delta": out["delta"]}
        print(json.dumps(brief, ensure_ascii=False, indent=1))
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        sys.exit(0)
