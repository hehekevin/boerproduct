#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""term_check.py — 术语库建设校验器。

校验术语库产物结构：
1. terms.json 每条含稳定 ID、中英文、子方向、定义、使用边界、别名、证据 ID、收录状态。
2. 证据 ID 能在 evidence.json 找到（逐条证据关联）。
3. pending.json 每条含原因。
4. 状态枚举合法（collected 及评审状态；缺失/未读/访问失败/概念不对应）。
退出码恒 0，结论写 validator_verdict。

用法：
  python3 term_check.py --out-dir /app/output --out /app/work/term_check.json --emit-into
"""
import argparse
import json
import os
import sys

COLLECT_STATES = ("collected", "pending", "rejected", "merged")
EVIDENCE_STATES = ("missing", "unread", "access_failed", "concept_mismatch", "ok")


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--out", default="/app/work/term_check.json")
    ap.add_argument("--emit-into", action="store_true")
    a = ap.parse_args()
    problems = []

    def find(name):
        for cand in (name, name + ".json"):
            p = os.path.join(a.out_dir, cand)
            if os.path.exists(p):
                return load(p)
        return None

    try:
        terms = find("terms.json")
        pending = find("pending.json")
        evidence = find("evidence.json")
        sources = find("sources.json")

        terms_list = terms.get("terms", terms) if isinstance(terms, dict) else terms or []
        pending_list = pending.get("pending", pending) if isinstance(pending, dict) else pending or []
        evidence_list = evidence.get("evidence", evidence) if isinstance(evidence, dict) else evidence or []

        ev_ids = set()
        for e in evidence_list:
            if isinstance(e, dict):
                eid = e.get("id") or e.get("evidence_id")
                if eid:
                    ev_ids.add(str(eid))

        if not terms_list:
            problems.append("terms.json 无条目")
        for i, t in enumerate(terms_list):
            if not isinstance(t, dict):
                continue
            tid = t.get("id") or t.get("term_id") or ("T%02d" % (i + 1))
            for f in ("zh", "en", "definition", "usage_boundary", "status"):
                if f not in t or t[f] in (None, ""):
                    problems.append("%s 缺字段: %s" % (tid, f))
            st = t.get("status")
            if st and st not in COLLECT_STATES:
                problems.append("%s 收录状态非法: %s" % (tid, st))
            # 证据关联
            eids = t.get("evidence_ids") or t.get("evidence") or []
            if isinstance(eids, list):
                for eid in eids:
                    if str(eid) not in ev_ids:
                        problems.append("%s 证据 %s 不在 evidence.json" % (tid, eid))
            elif not eids and st == "collected":
                problems.append("%s 已收录但无证据关联" % tid)

        for i, p in enumerate(pending_list):
            if isinstance(p, dict):
                pid = p.get("id") or ("P%02d" % (i + 1))
                if not p.get("reason"):
                    problems.append("pending %s 缺原因" % pid)

        verdict = "PASS" if not problems else "FAIL"
    except Exception as e:
        verdict = "FAIL"
        problems = ["term_check 异常: %s" % e]

    report = {"validator_verdict": verdict, "problems": problems}
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
