#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 关系图重排 Skill 的最小自检：验证 fix + audit 闭环。

跑通：fix_relations.py 重绘 SVG → audit_relations.py 审计 PASS。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")

CASE = {
    "case_id": "selftest-g02",
    "output_contract": ["case_id", "status", "delivered_figure", "nodes", "edges", "change_note", "compliance_checks", "exceptions"],
    "nodes": [
        {"id": "A", "label": "受体"},
        {"id": "B", "label": "激酶"},
        {"id": "C", "label": "应答基因"},
    ],
    "edges": [
        {"source": "A", "target": "B", "direction": "激活"},
        {"source": "B", "target": "C", "direction": "抑制"},
    ],
    "target_layout": "vertical",
}


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="g02_selftest_")
    case_path = os.path.join(tmp, "case.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(CASE, f, ensure_ascii=False)

    out_dir = os.path.join(tmp, "out")
    os.makedirs(out_dir, exist_ok=True)

    steps = []
    # 1. fix
    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "fix_relations.py"), "--case", case_path, "--out", out_dir])
    steps.append(("fix_relations", rc == 0, so.strip()))
    svg_path = os.path.join(out_dir, "figure.svg")
    steps.append(("figure.svg 存在", os.path.isfile(svg_path), svg_path))

    # 2. audit
    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "audit_relations.py"), "--case", case_path, "--svg", svg_path, "--out", os.path.join(tmp, "audit.json")])
    ok_audit = False
    try:
        audit = json.loads(so)
        ok_audit = audit.get("verdict") == "PASS"
    except Exception:
        pass
    steps.append(("audit PASS", ok_audit, so.strip()))

    all_ok = all(s[1] for s in steps)
    for name, ok, detail in steps:
        print(("[PASS] " if ok else "[FAIL] ") + name + "  " + str(detail)[:200])
    print("SELFTEST:", "ALL PASS" if all_ok else "HAS FAILURE")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()