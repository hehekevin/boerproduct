#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 文字修正与双语排版 Skill 的最小自检：验证 label_fix + audit 闭环。

跑通：label_fix.py 精确替换文字生成 figure.svg → audit_label_fix.py 审计 PASS
（文字精确 + 语言版本 + 排版无重叠 + 纯矢量）。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")

CASE = {
    "case_id": "selftest-g04",
    "output_contract": ["case_id", "status", "delivered_figure", "labels", "target_lang", "change_note", "compliance_checks", "exceptions"],
    "target_language": "en",
    "labels": [
        {"label_id": "L1", "correct_text": "Phosphorylation", "lang": "en"},
        {"label_id": "L2", "correct_text": "μmol/L", "lang": "en"},
        {"label_id": "L3", "correct_text": "Signal Transduction Pathway", "lang": "en"},
    ]
}


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="g04_selftest_")
    case_path = os.path.join(tmp, "case.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(CASE, f, ensure_ascii=False)

    out_dir = os.path.join(tmp, "out")
    os.makedirs(out_dir, exist_ok=True)

    steps = []
    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "label_fix.py"), "--case", case_path, "--out", out_dir])
    steps.append(("label_fix", rc == 0, so.strip()))
    rec_path = os.path.join(out_dir, "_label_records.json")
    steps.append(("_label_records.json 存在", os.path.isfile(rec_path), rec_path))
    fig = os.path.join(out_dir, "figure.svg")
    steps.append(("figure.svg 存在", os.path.isfile(fig), fig))

    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "audit_label_fix.py"),
                      "--case", case_path, "--out", out_dir, "--records", rec_path,
                      "--aux", os.path.join(tmp, "audit.json")])
    ok_audit = False
    try:
        audit = json.loads(so)
        ok_audit = audit.get("verdict") == "PASS"
    except Exception:
        pass
    steps.append(("audit PASS", ok_audit, so.strip()))

    all_ok = all(s[1] for s in steps)
    for name, ok, detail in steps:
        print(("[PASS] " if ok else "[FAIL] ") + name + "  " + str(detail)[:220])
    print("SELFTEST:", "ALL PASS" if all_ok else "HAS FAILURE")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()