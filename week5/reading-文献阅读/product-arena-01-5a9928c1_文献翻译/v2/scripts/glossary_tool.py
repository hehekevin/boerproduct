#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""glossary_tool.py — 术语表工具（候选抽取 / 锁定校验 / 分批注入包），纯标准库，0 模型请求。

三个子命令：
  candidates  从 units.json 自动抽取术语候选（缩写、首字母大写短语、高频内容词 n-gram）→ glossary_candidates.csv
  lock        规范化 + 校验术语表：locked 必须有 term_zh；禁用变体不得等于译名；不同 term_en 不得共用同一 locked 译名；
              自动补 first_location → 写回 glossary.csv + work/glossary_lock_report.json
  audit       按术语表生成翻译批次注入包 work/prompt_batches.json：每批带全部 locked 术语
              （term_en => term_zh [禁用: variant]）、本批命中术语、上一段上下文、受保护的 masked_src；
              equation / reference 单元不进翻译批次（原样保留，记录 keep_as_is）。

用法：
  python3 glossary_tool.py candidates --units /app/work/units.json --out /app/work/glossary_candidates.csv
  python3 glossary_tool.py lock --glossary /app/work/glossary.csv --units /app/work/units.json \
      --out /app/output/glossary.csv [--report /app/work/glossary_lock_report.json]
  python3 glossary_tool.py audit --glossary /app/output/glossary.csv --units /app/work/units.json \
      --out /app/work/prompt_batches.json [--protected /app/work/units_protected.json] [--batch-size 4]
"""
import argparse
import csv
import json
import os
import re
import sys

STOP = set("""a an the this that these those of in on at to for from by with and or but not no as is are was were be been
being it its they their them we our us he she his her which who whom whose which what when where why how than then
can could may might will would shall should do does did done have has had using used use used based results result
method methods approach proposed show shows shown study studies paper article figure table fig eq equation section
also more most such other others into over under between within during after before while both each any all some
very high low new novel data model models analysis experimental experiments conclusion introduction abstract references
research science scientific available significant respectively however therefore moreover furthermore thus""".split())
ACRONYM_RE = re.compile(r"\b[A-Z]{2,8}s?\b")
CAP_PHRASE_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+(?:[A-Z][a-z]{2,}|of|and|for|in|the|on)){0,3}\b")
WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z\-]{2,}")
ACRO_SKIP = set("FIG TABLE THE AND FOR WITH THIS THAT FROM ARE WAS WERE NOT BUT ALL CAN HAS HAVE ITS OUR THEIR "
                "USING BASED RESULTS METHODS ABSTRACT INTRODUCTION CONCLUSION REFERENCES ET AL VS IEEE ACM DOI".split())


def load_units(path):
    return json.load(open(path, encoding="utf-8")).get("units") or []


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def extract_candidates(units, limit=60):
    acro, caps, ngram = {}, {}, {}
    first_loc = {}

    def bump(d, k, loc):
        d[k] = d.get(k, 0) + 1
        if k not in first_loc:
            first_loc[k] = loc

    for u in units:
        if u["kind"] == "reference":
            continue
        src = u["src"]
        for m in ACRONYM_RE.findall(src):
            k = m.rstrip("s") if m.endswith("s") and m[:-1] in acro else m
            if k in ACRO_SKIP or len(k) < 2:
                continue
            bump(acro, k, u["location"])
        for m in CAP_PHRASE_RE.findall(src):
            k = m.strip()
            if len(k) < 4 or k.lower() in STOP:
                continue
            bump(caps, k, u["location"])
        for sent in _sentences(src):
            toks = [w.lower() for w in WORD_RE.findall(sent)]
            for n in (2, 3):
                for i in range(len(toks) - n + 1):
                    g = toks[i:i + n]
                    if g[0] in STOP or g[-1] in STOP:
                        continue
                    bump(ngram, " ".join(g), u["location"])

    rows = []
    for k, c in acro.items():
        rows.append({"term_en": k, "count": c, "category": "acronym", "first_location": first_loc.get(k, "")})
    for k, c in caps.items():
        if (len(k.split()) >= 2 and c >= 1) or c >= 2:
            rows.append({"term_en": k, "count": c, "category": "phrase", "first_location": first_loc.get(k, "")})
    for k, c in ngram.items():
        if c >= 3:
            rows.append({"term_en": k, "count": c, "category": "ngram", "first_location": first_loc.get(k, "")})
    # 去重（同 term 取先出现/高 count）
    seen = {}
    for r in rows:
        key = r["term_en"].lower()
        if key not in seen or r["count"] > seen[key]["count"]:
            seen[key] = r
    out = sorted(seen.values(), key=lambda r: (-r["count"], r["term_en"]))[:limit]
    return out


def cmd_candidates(args):
    units = load_units(args.units)
    rows = extract_candidates(units, args.limit)
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["term_en", "term_zh", "variant", "category", "first_location", "status", "note"])
        for r in rows:
            w.writerow([r["term_en"], "", "", r["category"], r["first_location"], "pending",
                        "自动抽取候选(count=%d)；由模型确认译名后改 locked" % r["count"]])
    print(json.dumps({"candidates": len(rows), "out": args.out}, ensure_ascii=False))
    return 0


def load_glossary(path):
    rows = []
    if not path or not os.path.isfile(path):
        return rows
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("term_en") or "").strip():
                rows.append({k: (str(r.get(k) or "")).strip() for k in
                             ("term_en", "term_zh", "variant", "category", "first_location", "status", "note")})
    return rows


def normalize_glossary(rows, units=None):
    """去重、规范变体分隔符、补首次出现定位、校验。返回 (rows, errors, conflicts, stats)。"""
    errors, conflicts = [], []
    merged = {}
    for r in rows:
        k = r["term_en"].lower()
        r["variant"] = ";".join(v.strip() for v in re.split(r"[;,，；]", r["variant"] or "") if v.strip())
        r["status"] = (r["status"] or "pending").lower()
        if r["status"] not in ("locked", "pending"):
            r["status"] = "pending"
        if k in merged:
            old = merged[k]
            if not old["term_zh"] and r["term_zh"]:
                old["term_zh"] = r["term_zh"]
            vs = set(v for v in (old["variant"] + ";" + r["variant"]).split(";") if v)
            old["variant"] = ";".join(sorted(vs))
            if r["status"] == "locked":
                old["status"] = "locked"
            continue
        merged[k] = dict(r)
    rows = list(merged.values())
    if units:
        for r in rows:
            if not r["first_location"]:
                hit = next((u["location"] for u in units if r["term_en"].lower() in u["src"].lower()), "")
                r["first_location"] = hit or "not_found"
    zh_map = {}
    for r in rows:
        if r["status"] == "locked":
            if not r["term_zh"]:
                errors.append("locked 术语缺译名: %s" % r["term_en"])
            if r["term_zh"] and r["term_zh"] in [v for v in r["variant"].split(";") if v]:
                errors.append("禁用变体包含锁定译名: %s → %s" % (r["term_en"], r["term_zh"]))
            if r["term_zh"]:
                zh_map.setdefault(r["term_zh"], []).append(r["term_en"])
            for v in [v for v in r["variant"].split(";") if v]:
                if v == r["term_zh"]:
                    errors.append("变体与译名相同: %s" % r["term_en"])
    for zh, ens in zh_map.items():
        if len(set(e.lower() for e in ens)) > 1:
            conflicts.append({"term_zh": zh, "terms_en": ens})
    stats = {"n_terms": len(rows),
             "locked": sum(1 for r in rows if r["status"] == "locked"),
             "pending": sum(1 for r in rows if r["status"] == "pending")}
    return rows, errors, conflicts, stats


def cmd_lock(args):
    rows = load_glossary(args.glossary)
    units = load_units(args.units) if args.units and os.path.isfile(args.units) else None
    rows, errors, conflicts, stats = normalize_glossary(rows, units)
    out = args.out or args.glossary
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["term_en", "term_zh", "variant", "category",
                                          "first_location", "status", "note"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    report = {"glossary": out, "stats": stats, "errors": errors, "conflicts": conflicts, "ok": not errors}
    rp = args.report or "/app/work/glossary_lock_report.json"
    os.makedirs(os.path.dirname(rp) or ".", exist_ok=True)
    json.dump(report, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False))
    return 0


def cmd_audit(args):
    rows = load_glossary(args.glossary)
    rows, errors, conflicts, stats = normalize_glossary(rows)
    locked = [r for r in rows if r["status"] == "locked"]
    units = load_units(args.units)
    prot = {}
    if args.protected and os.path.isfile(args.protected):
        pd = json.load(open(args.protected, encoding="utf-8"))
        prot = {u["unit_id"]: u for u in (pd.get("units") or [])}
    keep_kinds = ("equation", "reference")
    to_translate = [u for u in units if u["kind"] not in keep_kinds]
    keep_as_is = [u for u in units if u["kind"] in keep_kinds]

    def terms_in(text):
        low = text.lower()
        return [r for r in locked if r["term_en"].lower() in low]

    lines_all = ["%s => %s%s" % (r["term_en"], r["term_zh"],
                                 ("   [禁用: %s]" % r["variant"]) if r["variant"] else "") for r in locked]
    batches = []
    bs = max(1, args.batch_size)
    for i in range(0, len(to_translate), bs):
        chunk = to_translate[i:i + bs]
        hit = []
        for u in chunk:
            for r in terms_in(u["src"]):
                if r["term_en"] not in hit:
                    hit.append(r["term_en"])
        prev = to_translate[i - 1]["src"][-80:] if i > 0 else ""
        batches.append({
            "batch_id": "B%02d" % (len(batches) + 1),
            "unit_ids": [u["unit_id"] for u in chunk],
            "context_prev": prev,
            "terms_in_batch": hit,
            "glossary_all": lines_all,
            "units": [{"unit_id": u["unit_id"], "kind": u["kind"], "location": u["location"],
                       "masked_src": (prot.get(u["unit_id"]) or {}).get("masked_src", u["src"])}
                      for u in chunk],
        })
    out = {"glossary_version": stats, "n_batches": len(batches), "batch_size": bs,
           "instructions": [
               "只输出 JSON 对象 {unit_id: {\"tgt\": 译文, \"note\": 译法依据}}，不要输出其他内容。",
               "术语：glossary_all 中每个 term_en 出现时必须使用给出的 term_zh，禁止使用 [禁用] 变体；未列出的术语保留英文首现（中文译名）或按学科惯例。",
               "占位符：masked_src 中的 ⟪C..⟫（文献引用）/⟪R..⟫（图表/公式/章节编号）/⟪N..⟫（数字与单位）/⟪E..⟫（公式）必须原样保留在译文中，不得翻译、改写或删除。",
               "关系：否定词、限定词（only/at least/approximately/up to）、因果与让步连接词逐词保留；it/they/this 指代不明时补出所指并写 [指代: xxx]；译不准处写 [!UNCLEAR: 原因]。",
               "段落：不合并、不拆分、不省略；equation/reference 单元不要输出（原样保留）。",
           ],
           "keep_as_is": [{"unit_id": u["unit_id"], "kind": u["kind"], "location": u["location"]} for u in keep_as_is],
           "batches": batches}
    out_path = args.out or "/app/work/prompt_batches.json"
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"locked": stats["locked"], "pending": stats["pending"], "n_batches": len(batches),
                      "to_translate": len(to_translate), "keep_as_is": len(keep_as_is),
                      "errors": len(errors), "conflicts": len(conflicts), "out": out_path}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("candidates")
    c.add_argument("--units", default="/app/work/units.json")
    c.add_argument("--out", default="/app/work/glossary_candidates.csv")
    c.add_argument("--limit", type=int, default=60)
    l = sub.add_parser("lock")
    l.add_argument("--glossary", default="/app/work/glossary.csv")
    l.add_argument("--units", default="/app/work/units.json")
    l.add_argument("--out", default=None)
    l.add_argument("--report", default=None)
    a = sub.add_parser("audit")
    a.add_argument("--glossary", default="/app/output/glossary.csv")
    a.add_argument("--units", default="/app/work/units.json")
    a.add_argument("--protected", default="/app/work/units_protected.json")
    a.add_argument("--out", default="/app/work/prompt_batches.json")
    a.add_argument("--batch-size", type=int, default=4)
    args = ap.parse_args()
    if args.cmd == "candidates":
        return cmd_candidates(args)
    if args.cmd == "lock":
        return cmd_lock(args)
    if args.cmd == "audit":
        return cmd_audit(args)
    print("usage: glossary_tool.py <candidates|lock|audit> ...")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        print(traceback.format_exc())
        sys.exit(0)
