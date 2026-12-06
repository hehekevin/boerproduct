#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 局部修改与版本保护 Skill 的最小自检：验证 local_edit + audit 闭环。

跑通：local_edit.py 多轮局部修改生成 figure_r1/r2 → audit_local_edit.py 审计 PASS
（目标命中 + 保护守恒 + 版本链衔接）。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")

CASE = {
    "case_id": "selftest-g03",
    "output_contract": ["case_id", "status", "edit_records", "final_figure", "before_after", "compliance_checks", "exceptions"],
    "objects": [
        {"label": "细胞A", "shape": "circle", "color": "#95a5a6"},
        {"label": "细胞B", "shape": "circle", "color": "#95a5a6"},
        {"label": "蛋白C", "shape": "rect", "color": "#95a5a6"},
    ],
    "rounds": [
        {
            "base_version": "v0",
            "target_object": "细胞A",
            "modification": "颜色改为红色，形状保持圆形",
            "protected": ["细胞B", "蛋白C"]
        },
        {
            "base_version": "v1",
            "target_object": "蛋白C",
            "modification": "形状改为三角形，颜色改为蓝色",
            "protected": ["细胞A", "细胞B"]
        }
    ]
}


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="g03_selftest_")
    case_path = os.path.join(tmp, "case.json")
    with open(case_path, "w", encoding="utf-8") as f:
        json.dump(CASE, f, ensure_ascii=False)

    out_dir = os.path.join(tmp, "out")
    os.makedirs(out_dir, exist_ok=True)

    steps = []
    # 1. local_edit
    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "local_edit.py"), "--case", case_path, "--out", out_dir])
    steps.append(("local_edit", rc == 0, so.strip()))
    rec_path = os.path.join(out_dir, "_edit_records.json")
    steps.append(("_edit_records.json 存在", os.path.isfile(rec_path), rec_path))
    fig2 = os.path.join(out_dir, "figure_r2.svg")
    steps.append(("figure_r2.svg 存在", os.path.isfile(fig2), fig2))

    # 2. audit
    rc, so, se = run([sys.executable, os.path.join(SCRIPTS, "audit_local_edit.py"),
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