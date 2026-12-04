#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""relation_check.py — 关系图箭头校正与版面重排：关系清单核对机械校验。

职责：
1. 从 case.json 提取「正确关系清单」（节点列表 + 边列表：source→target + 方向/含义）。
2. 校验重排后图稿说明（result.json 的 edge_list）与正确关系清单一致：节点数守恒、边数守恒、每条边的方向（source→target）与输入一致、无擅自增删。
3. 退出码恒 0，结论写 verdict，不中断交付。

用法：
  python3 relation_check.py build --case /input/case.json --out /app/work/relations.json
  python3 relation_check.py check --relations /app/work/relations.json --result /app/output/result.json --out /app/work/relation_check.json
仅用标准库。
"""
import argparse
import json
import os
import sys


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save(p, obj):
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def find_key(obj, names):
    """在 dict 里递归找第一个命中的键值。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names:
                return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None:
                return r
    return None


def build(case):
    """从 case.json 提取正确关系清单。"""
    if not isinstance(case, dict):
        return {"nodes": [], "edges": [], "target_layout": None}
    nodes = find_key(case, ("nodes", "node_list", "entities")) or []
    edges = find_key(case, ("edges", "relations", "relationships", "edge_list")) or []
    layout = find_key(case, ("target_layout", "layout", "orientation")) or None
    # 节点名归一化
    nodes_out = []
    for n in nodes:
        if isinstance(n, dict):
            nodes_out.append({"id": n.get("id") or n.get("name") or n.get("label") or str(n)})
        else:
            nodes_out.append({"id": str(n)})
    edges_out = []
    for e in edges:
        if isinstance(e, dict):
            edges_out.append({
                "source": e.get("source") or e.get("from") or e.get("src"),
                "target": e.get("target") or e.get("to") or e.get("dst"),
                "direction": e.get("direction") or e.get("meaning") or e.get("type"),
            })
    return {"nodes": nodes_out, "edges": edges_out, "target_layout": layout}


def norm(x):
    return str(x).strip() if x is not None else ""


def check(relations, result):
    """校验 result.json 的 edge_list/node_list 与正确关系清单一致。"""
    problems = []
    checks = []
    want_nodes = relations.get("nodes", [])
    want_edges = relations.get("edges", [])

    # 从 result 提取交付的节点/边
    res = result.get("result", result) if isinstance(result, dict) else {}
    got_nodes = find_key(res, ("nodes", "node_list", "delivered_nodes")) or []
    got_edges = find_key(res, ("edges", "edge_list", "delivered_edges", "relations")) or []

    # 节点守恒
    want_node_ids = sorted(norm(n.get("id") if isinstance(n, dict) else n) for n in want_nodes)
    got_node_ids = sorted(norm(n.get("id") if isinstance(n, dict) else n) for n in got_nodes)
    checks.append({"item": "node_conservation", "want": len(want_node_ids), "got": len(got_node_ids)})
    if want_node_ids and got_node_ids:
        missing = [x for x in want_node_ids if x not in got_node_ids]
        extra = [x for x in got_node_ids if x not in want_node_ids]
        if missing:
            problems.append("缺失节点: %s" % ", ".join(missing))
        if extra:
            problems.append("擅自新增节点: %s" % ", ".join(extra))
    elif want_node_ids and not got_node_ids:
        problems.append("交付结果缺少节点清单")

    # 边方向校验
    want_edge_set = set()
    for e in want_edges:
        s = norm(e.get("source") if isinstance(e, dict) else e)
        t = norm(e.get("target") if isinstance(e, dict) else e)
        want_edge_set.add((s, t))
    got_edge_set = set()
    for e in got_edges:
        if isinstance(e, dict):
            s = norm(e.get("source") or e.get("from"))
            t = norm(e.get("target") or e.get("to"))
        else:
            s, t = "", ""
        got_edge_set.add((s, t))
    checks.append({"item": "edge_direction", "want": len(want_edge_set), "got": len(got_edge_set)})
    if want_edge_set and got_edge_set:
        for s, t in want_edge_set:
            if (s, t) not in got_edge_set:
                if (t, s) in got_edge_set:
                    problems.append("箭头方向画反: %s → %s（交付为 %s → %s）" % (s, t, t, s))
                else:
                    problems.append("缺失关系: %s → %s" % (s, t))
        for s, t in got_edge_set:
            if (s, t) not in want_edge_set and (t, s) not in want_edge_set:
                problems.append("擅自新增关系: %s → %s" % (s, t))
    elif want_edge_set and not got_edge_set:
        problems.append("交付结果缺少边清单")

    verdict = "PASS" if not problems else "FAIL"
    return {"verdict": verdict, "problems": problems, "checks": checks}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    bp = sub.add_parser("build")
    bp.add_argument("--case", required=True)
    bp.add_argument("--out", required=True)
    cp = sub.add_parser("check")
    cp.add_argument("--relations", required=True)
    cp.add_argument("--result", required=True)
    cp.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "build":
            rel = build(load(a.case) or {})
            save(a.out, rel)
            print(json.dumps({"verdict": "PASS", "nodes": len(rel["nodes"]), "edges": len(rel["edges"])},
                             ensure_ascii=False))
        else:
            rel = load(a.relations) or {}
            res = load(a.result) or {}
            out = check(rel, res)
            save(a.out, out)
            print(json.dumps(out, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["relation_check 异常: %s" % e]}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
