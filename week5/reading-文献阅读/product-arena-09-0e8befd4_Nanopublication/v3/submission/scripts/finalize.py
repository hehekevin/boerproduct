#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""finalize.py — 一键收尾：导出 → 结构校验 → 机械复核(C1-C16) → 增益探针。

用法：
  python3 finalize.py [--work /app/work] [--out-dir /app/output] [--result /app/output/result.json]

做什么（全部纯标准库子进程调用，退出码恒 0，结论看打印的 summary JSON）：
  1) np_export.py       从 work/assertions.json（或 result.json 内断言）导出 nanopubs.trig + 对照表
  2) validate_np.py     独立 TriG 结构校验
  3) np_audit.py --emit-into    C1-C16 机械复核，结论写入 result.validator / validator_verdict
  4) gain_probe.py --emit-into  机制消融 + 污染注入自测，结论写入 result.gain_evidence

任何一步异常都不会中断后续步骤；最终打印 {"ok", "steps": {...}, "validator_verdict", "problems"}。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, args, timeout=180):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        try:
            return json.loads(out.splitlines()[-1]) if out else {}
        except Exception:
            return {"raw": out[-400:], "stderr": (p.stderr or "")[-300:]}
    except Exception as e:
        return {"error": str(e)}


def main():
    args = sys.argv[1:]
    work, out_dir, result = "/app/work", "/app/output", "/app/output/result.json"
    i = 0
    while i < len(args):
        if args[i] == "--work" and i + 1 < len(args):
            work = args[i + 1]; i += 2
        elif args[i] == "--out-dir" and i + 1 < len(args):
            out_dir = args[i + 1]; i += 2
        elif args[i] == "--result" and i + 1 < len(args):
            result = args[i + 1]; i += 2
        else:
            i += 1
    os.makedirs(work, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    steps = {}
    steps["export"] = run("np_export.py", ["--work", work, "--out-dir", out_dir, "--result", result])
    steps["validate_np"] = run("validate_np.py", [os.path.join(out_dir, "nanopubs.trig")])
    steps["audit"] = run("np_audit.py", ["--result", result, "--work-dir", work, "--out-dir", out_dir,
                                         "--emit-into", "--quiet"])
    steps["gain_probe"] = run("gain_probe.py", ["--result", result, "--work-dir", work, "--emit-into"])
    verdict = None
    problems = []
    try:
        r = json.load(open(result, encoding="utf-8"))
        verdict = r.get("validator_verdict") or (r.get("result", {}).get("validator") or {}).get("verdict")
        problems = (r.get("result", {}).get("validator") or {}).get("problems", [])
    except Exception:
        pass
    print(json.dumps({"ok": verdict == "PASS", "steps": steps, "validator_verdict": verdict,
                      "problems": problems}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(json.dumps({"ok": False, "error": "finalize_crashed"}, ensure_ascii=False))
        sys.exit(0)
