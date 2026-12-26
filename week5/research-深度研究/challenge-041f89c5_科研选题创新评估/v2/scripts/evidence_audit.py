#!/usr/bin/env python3
"""evidence_audit.py — 引文全量回证审计 + 机制消融对照（仅标准库，退出码恒 0）。

扫描 result.json 中所有名为 quote/excerpt/quote_text 的字符串（findings、claims.evidence、
report_quotes 等任意嵌套），按去空白规范化后与输入材料逐字比对：
  材料来源 = --case 的 JSON 全部字符串 + --input-root 下文本类文件（json/jsonl/md/txt/csv/
  tsv/yaml/xml/html/log，单文件不超过 --max-bytes，最多 --max-files 个）+ --extra 指定文件。
输出 verified/unverified 清单、去空白偏移与分面（aspect）计数；不替代 schema_guard /
verify_check / chart_check 的判据，只补「所有引文逐条可回原文」这一层。
--ablate 关闭回证（盲信全部引文）作为同输入对照臂，两次运行的差即该机制抓出的未回证引文数。
--emit-into 把摘要写入 result.json 的 evidence_audit 键（独立键，不与其它脚本同键）；
--selftest 跑内置夹具并打印 PASS/FAIL。任何异常都写入 summary.error，退出码恒 0。
"""
import argparse
import json
import os
import re
import sys
import tempfile

QUOTE_KEYS = ("quote", "excerpt", "quote_text")
META_KEYS = ("aspect", "severity", "status", "category", "finding_id", "claim_id")
TEXT_EXTS = (".json", ".jsonl", ".md", ".txt", ".csv", ".tsv", ".yaml", ".yml",
             ".xml", ".html", ".htm", ".log")


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def norm(s):
    return re.sub(r"\s+", "", str(s or ""))


def walk_strings(o, buf):
    if isinstance(o, dict):
        for v in o.values():
            walk_strings(v, buf)
    elif isinstance(o, list):
        for v in o:
            walk_strings(v, buf)
    elif isinstance(o, str) and len(o.strip()) >= 4:
        buf.append(o)


def source_text(case, extra_texts=None):
    buf = []
    walk_strings(case, buf)
    for t in (extra_texts or []):
        if isinstance(t, str) and len(t.strip()) >= 4:
            buf.append(t)
    return norm("".join(buf))


def file_strings(path, max_bytes):
    """读单个文本类文件，返回其中的文本片段（JSON 按字符串叶子解析，其余按原文）。"""
    try:
        if os.path.getsize(path) > max_bytes:
            return []
        with open(path, encoding="utf-8", errors="ignore") as f:
            raw = f.read()
    except Exception:
        return []
    low = path.lower()
    if low.endswith(".json"):
        obj = None
        try:
            obj = json.loads(raw)
        except Exception:
            obj = None
        if obj is not None:
            buf = []
            walk_strings(obj, buf)
            return buf or ([raw] if raw.strip() else [])
        return [raw] if raw.strip() else []
    if low.endswith(".jsonl"):
        parts = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                walk_strings(json.loads(line), parts)
            except Exception:
                parts.append(line)
        return parts
    return [raw] if raw.strip() else []


def collect_inputs(roots, extras=None, max_files=300, max_bytes=2_000_000):
    """收集 --input-root（可多个，文件或目录）与 --extra 的输入文本。返回 (texts, files)。"""
    paths = []
    for r in (roots or []):
        if not r:
            continue
        if os.path.isfile(r):
            paths.append(os.path.abspath(r))
            continue
        if not os.path.isdir(r):
            continue
        for dp, dns, fns in os.walk(r):
            dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
            for fn in sorted(fns):
                if fn.startswith("."):
                    continue
                if not fn.lower().endswith(TEXT_EXTS):
                    continue
                paths.append(os.path.abspath(os.path.join(dp, fn)))
                if len(paths) >= max_files:
                    break
            if len(paths) >= max_files:
                break
    for e in (extras or []):
        if e and os.path.isfile(e):
            paths.append(os.path.abspath(e))
    seen = set()
    texts, files = [], []
    for p in paths:
        if p in seen:
            continue
        seen.add(p)
        parts = file_strings(p, max_bytes)
        if parts:
            texts.extend(parts)
            files.append(p)
        if len(files) >= max_files + len(extras or []):
            break
    return texts, files


def collect(obj, path="", out=None):
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = path + "/" + str(k)
            if isinstance(v, str) and str(k).lower() in QUOTE_KEYS and v.strip():
                meta = {}
                for mk in META_KEYS:
                    if mk in obj and isinstance(obj.get(mk), (str, int)):
                        meta[mk] = obj.get(mk)
                out.append({"path": p, "quote": v, "meta": meta})
            else:
                collect(v, p, out)
    elif isinstance(obj, list):
        for v in obj:
            collect(v, path + "[]", out)
    return out


def audit(result, case, ablate=False, extra_texts=None):
    src = source_text(case, extra_texts)
    quotes = collect(result)
    rows = []
    unverified = []
    per_aspect = {}
    for q in quotes:
        nq = norm(q["quote"])
        off = -1
        if ablate:
            verified = True
        else:
            verified = bool(src) and len(nq) >= 6 and nq in src
            if verified:
                off = src.find(nq)
        rows.append({"path": q["path"], "len": len(nq), "verified": verified, "offset": off})
        if not verified:
            unverified.append({"path": q["path"], "quote_head": q["quote"].strip()[:40]})
        a = q["meta"].get("aspect")
        if a:
            d = per_aspect.setdefault(a, {"n": 0, "verified": 0})
            d["n"] += 1
            d["verified"] += 1 if verified else 0
    n = len(quotes)
    nv = sum(1 for r in rows if r["verified"])
    return {
        "arm": "ablate" if ablate else "full",
        "n_quotes": n,
        "n_verified": nv,
        "n_unverified": n - nv,
        "verified_rate": round(nv / n, 4) if n else None,
        "unverified": unverified[:20],
        "per_aspect": per_aspect,
        "source_chars": len(src),
        "extra_chunks": len(extra_texts or []),
    }


def selftest():
    case = {"text": "样本A于2021年检出，浓度12 mg/L；样本B未检出。样本C重复记录1条。"}
    result = {"result": {"findings": [
        {"finding_id": "F01", "aspect": "a1", "quote": "样本A于2021年检出", "status": "confirmed"},
        {"finding_id": "F02", "aspect": "a2", "quote": "样本 C 重复记录 1 条", "status": "confirmed"},
        {"finding_id": "F03", "aspect": "a1", "quote": "原文中不存在的一句引文", "status": "confirmed"},
        {"finding_id": "F04", "aspect": "a3", "quote": "样本D于2022年复检未检出", "status": "confirmed"},
    ]}}
    full = audit(result, case, ablate=False)
    abl = audit(result, case, ablate=True)
    # 外部材料文件（--input-root）里的引文：没有外部来源时属未回证，喂入后回证通过
    tmpd = None
    try:
        tmpd = tempfile.mkdtemp(prefix="evid_st_")
        ext = os.path.join(tmpd, "material.json")
        with open(ext, "w", encoding="utf-8") as f:
            json.dump({"notes": "补充材料：样本D于2022年复检未检出。"}, f, ensure_ascii=False)
        texts, files = collect_inputs([tmpd])
        with_ext = audit(result, case, ablate=False, extra_texts=texts)
        ok = (full["n_quotes"] == 4 and full["n_verified"] == 2 and full["n_unverified"] == 2
              and full["per_aspect"].get("a1", {}).get("n") == 2
              and abl["n_verified"] == 4 and abl["n_unverified"] == 0
              and len(files) == 1 and texts
              and with_ext["n_verified"] == 3 and with_ext["n_unverified"] == 1)
        out = {"selftest": "PASS" if ok else "FAIL", "full": full, "ablate": abl,
               "with_input_root": with_ext, "input_files_found": len(files),
               "delta_caught_unverified": full["n_unverified"] - abl["n_unverified"]}
    except Exception as e:
        out = {"selftest": "FAIL", "error": str(e)}
    finally:
        if tmpd:
            try:
                import shutil
                shutil.rmtree(tmpd, ignore_errors=True)
            except Exception:
                pass
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="引文全量回证审计（零依赖，退出码恒 0）")
    ap.add_argument("--result")
    ap.add_argument("--case")
    ap.add_argument("--input-root", action="append", default=[],
                    help="材料输入目录/文件（可重复）；扫描其中文本类文件作为回证来源")
    ap.add_argument("--extra", action="append", default=[], help="额外材料文件（可重复）")
    ap.add_argument("--max-files", type=int, default=300)
    ap.add_argument("--max-bytes", type=int, default=2_000_000)
    ap.add_argument("--out", default="/app/work/evidence_audit.json")
    ap.add_argument("--emit-into", action="store_true")
    ap.add_argument("--ablate", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args, _ = ap.parse_known_args()
    if args.selftest:
        sys.exit(selftest())
    summary = {"arm": "ablate" if args.ablate else "full", "error": None}
    try:
        if not args.result or not args.case:
            raise ValueError("需要 --result 与 --case")
        result = load(args.result)
        case = load(args.case)
        if result is None or case is None:
            raise ValueError("result/case 无法解析")
        texts, _files = collect_inputs(args.input_root, args.extra,
                                        max_files=args.max_files, max_bytes=args.max_bytes)
        summary = audit(result, case, ablate=args.ablate, extra_texts=texts)
    except Exception as e:
        summary["error"] = str(e)
    try:
        if args.out:
            d = os.path.dirname(args.out)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(summary, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    try:
        if args.emit_into and not summary.get("error"):
            cur = load(args.result) or {}
            cur["evidence_audit"] = {k: summary.get(k) for k in
                                     ("arm", "n_quotes", "n_verified", "n_unverified", "verified_rate")}
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps(summary, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
