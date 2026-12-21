#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""docx_probe.py — 只读探测 Word 案例：段落 / 黄色高亮 / 编号 E01.. / 原生批注 / 表格 / 锁定提示。
纯标准库（zipfile + xml.etree.ElementTree）。退出码恒 0。

用法：
  python3 docx_probe.py --auto --case-id C01 --out-dir /app/work --emit-skeleton /app/output/result.json
  python3 docx_probe.py --case /input/cases/C01/input.json --docx /input/cases/C01/materials/C01_固定案例.docx
  --case-id C01|C02|C03|P01 指定案例（多案例目录必给；未给时按环境变量/路径/CASE_ID 推断，仍有歧义则 notes 报告）
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

TOOL = "faithful-rewrite/docx_probe"
VERSION = "3.0"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

TARGET_RE = re.compile(r"(?<![A-Za-z0-9])E\s*0?([1-9]\d?)(?![A-Za-z0-9])")
LOCK_HARD_RE = re.compile(
    r"(锁定|逐字|不得改|不可改|不要改|不得修改|不得更动|do\s+not\s+(?:change|edit|modify|alter)|"
    r"must\s+(?:be\s+)?(?:kept|remain)|keep\s+verbatim|\blocked\b|verbatim)",
    re.I,
)
LOCK_SOFT_RE = re.compile(r"(保持原样|原样保留|维持原样|keep\s+as\s+is|unchanged)", re.I)
NOTE_RE = re.compile(r"(编辑要求|编辑委托|作者要求|作者注|要求[：:]|任务[：:]|锁定|仅改|只改|不得|保持原样|原样保留)")
HIGHLIGHT_VALS = {
    "yellow", "darkYellow", "green", "cyan", "magenta", "blue", "red",
    "darkBlue", "darkRed", "darkGreen", "darkMagenta", "darkCyan",
    "lightGray", "darkGray", "black", "white",
}
YELLOW_SHADES = {"ffff00", "fff200", "ffeb3b", "ffd966", "ffc000", "ffff66"}


# ---------------------------------------------------------------- utilities
def write_json(path, obj):
    try:
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def norm_id(raw):
    try:
        return "E%02d" % int(raw)
    except Exception:
        return str(raw)


# ---------------------------------------------------------------- discovery
def looks_like_case(obj):
    if not isinstance(obj, dict):
        return False
    keys = set(obj.keys())
    if keys & {"case_id", "material", "output_contract", "question_id"}:
        return True
    return False


def _case_id_of(obj, path):
    cid = ""
    if isinstance(obj, dict):
        cid = str(obj.get("case_id") or obj.get("caseId") or "")
    if not cid and path:
        m = re.search(r"(?i)(?:^|[\\/_])?(C0[1-9]|P0[1-9])(?:$|[\\/_])", os.path.abspath(path))
        if m:
            cid = m.group(1).upper()
    return cid


def _scan_case_files(base, max_depth=6):
    out = []
    if not base or not os.path.isdir(base):
        return out
    for root, dirs, files in os.walk(base):
        rel = os.path.relpath(root, base)
        depth = 0 if rel == "." else len(rel.replace("\\", "/").split("/"))
        if depth > max_depth:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules", "proc", "sys", "dist", "build")]
        for fn in files:
            if fn in ("input.json", "case.json"):
                out.append(os.path.join(root, fn))
    return out


def find_case_candidates(explicit):
    """All plausible case input files (input.json / case.json), shallow-first, deduped."""
    cands = []
    if explicit:
        p = os.path.abspath(explicit)
        if os.path.isdir(p):
            for name in ("input.json", "case.json"):
                f = os.path.join(p, name)
                if os.path.isfile(f):
                    cands.append(f)
            if not cands:
                cands += _scan_case_files(p, 6)
        elif os.path.isfile(p):
            cands.append(p)
    if not cands:
        for base in ("/input", "/app/input", "/app", os.getcwd()):
            if not os.path.isdir(base):
                continue
            for name in ("case.json", "input.json"):
                f = os.path.join(base, name)
                if os.path.isfile(f):
                    cands.append(f)
            cands += _scan_case_files(base, 6)
    seen, out = set(), []
    for c in cands:
        c = os.path.abspath(c)
        if c in seen or not os.path.isfile(c):
            continue
        seen.add(c)
        obj = load_json(c)
        if looks_like_case(obj):
            out.append({"path": c, "obj": obj, "case_id": _case_id_of(obj, c)})
    return out


ENV_CASE_KEYS = ("CASE_ID", "TASK_CASE_ID", "BENCHMARK_CASE_ID", "HARBOR_CASE_ID")


def _hint_case_id(explicit):
    """Infer the active case from env vars or from a C01/C02/C03/P01 segment in cwd / explicit path."""
    for k in ENV_CASE_KEYS:
        v = os.environ.get(k) or ""
        m = re.search(r"(?i)(C0[1-9]|P0[1-9])", v)
        if m:
            return m.group(1).upper(), "env:" + k
    for label, txt in (("cwd", os.getcwd()), ("arg", explicit or "")):
        segs = txt.replace("\\", "/").split("/")
        for seg in reversed(segs):
            m = re.fullmatch(r"(?i)(C0[1-9]|P0[1-9])(?:[^0-9].*)?", seg)
            if m:
                return m.group(1).upper(), label
    return "", ""


def resolve_case(explicit, case_id=""):
    """Pick one case. Never silently drops alternatives: ambiguous + candidates are reported."""
    cands = find_case_candidates(explicit)
    info = {"path": None, "obj": None, "case_id": "", "ambiguous": False,
            "candidates": [{"case_id": c["case_id"], "path": c["path"]} for c in cands], "notes": []}
    if not cands:
        info["notes"].append("case input.json not found")
        return info
    want = (case_id or "").strip().upper()
    if not want and len(cands) > 1:
        want, src = _hint_case_id(explicit)
        if want:
            info["notes"].append("未给 --case-id，按 %s 提示选中 %s" % (src, want))
    sel = cands
    if want:
        hit = []
        for c in cands:
            if (c["case_id"] or "").upper() == want:
                hit.append(c)
                continue
            segs = c["path"].replace("\\", "/").upper().split("/")
            if any(s == want or s.startswith(want + "_") or s.startswith(want + "-") for s in segs):
                hit.append(c)
        if hit:
            sel = hit
        else:
            info["notes"].append("--case-id %s 未匹配任何候选（候选：%s），回退首个候选 %s" % (
                want, ", ".join((c["case_id"] or "?") for c in cands), cands[0]["path"]))
    chosen = sel[0]
    if len(sel) > 1:
        info["ambiguous"] = True
        info["notes"].append("发现 %d 个候选案例（%s）；暂取 %s（case_id=%s）。请核对案例编号，用 --case-id C01/C02/C03 重跑。" % (
            len(sel), ", ".join("%s=%s" % (c["case_id"] or "?", os.path.basename(os.path.dirname(c["path"]))) for c in sel),
            chosen["path"], chosen["case_id"] or "?"))
    info.update(path=chosen["path"], obj=chosen["obj"], case_id=chosen["case_id"])
    return info


def find_case_file(explicit, case_id=""):
    """Backward-compatible wrapper -> (path, obj)."""
    info = resolve_case(explicit, case_id)
    return info["path"], info["obj"]


def find_docx(case_path, case_obj, explicit_docx):
    cands = []
    if explicit_docx:
        cands.append(os.path.abspath(explicit_docx))
    declared = ""
    if isinstance(case_obj, dict):
        mat = case_obj.get("material")
        if isinstance(mat, dict):
            declared = str(mat.get("path") or mat.get("filename") or "")
        elif isinstance(mat, str):
            declared = mat
        for k in ("docx", "document", "manuscript", "source_file"):
            if not declared and isinstance(case_obj.get(k), str):
                declared = case_obj[k]
    base = os.path.dirname(case_path) if case_path else os.getcwd()
    if declared:
        cands.append(os.path.join(base, declared))
        cands.append(os.path.join(base, "materials", os.path.basename(declared)))
        cands.append(os.path.join(os.path.dirname(base), "materials", os.path.basename(declared)))
        cands.append(os.path.join(os.path.dirname(base), os.path.basename(declared)))
    for c in list(cands):
        if os.path.isfile(c):
            return os.path.abspath(c), declared, ""
    # loose search near the case file, then under /input
    found = []
    for start, maxd in ((base, 4), (os.path.dirname(base), 3), ("/input", 7), ("/app/input", 5)):
        if not start or not os.path.isdir(start):
            continue
        sdepth = start.rstrip("/").count("/")
        for root, dirs, files in os.walk(start):
            if root.rstrip("/").count("/") - sdepth > maxd:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            for fn in files:
                if fn.lower().endswith(".docx") and not fn.startswith("~$"):
                    found.append(os.path.join(root, fn))
        if found:
            break
    want = ""
    if isinstance(case_obj, dict) and isinstance(case_obj.get("material"), dict):
        want = str(case_obj["material"].get("sha256") or "")
    want_base = os.path.basename(declared) if declared else ""
    if found and want:
        for f in found:
            if sha256_file(f) == want:
                return os.path.abspath(f), declared, ""
    if found and want_base:
        for f in found:
            if os.path.basename(f) == want_base:
                return os.path.abspath(f), declared, ""
    if found and not want and not want_base:
        return os.path.abspath(found[0]), declared, ""
    return "", declared, "docx not found (declared: %s)" % (want_base or want[:12] or "?")


# ---------------------------------------------------------------- docx parse
def _t(el):
    return "".join(t.text or "" for t in el.iter(W + "t"))


def _run_highlight(r):
    rpr = r.find(W + "rPr")
    if rpr is None:
        return ""
    hl = rpr.find(W + "highlight")
    if hl is not None and hl.get(W + "val"):
        return str(hl.get(W + "val"))
    shd = rpr.find(W + "shd")
    if shd is not None and shd.get(W + "fill"):
        return "shd:" + str(shd.get(W + "fill"))
    return ""


def _is_yellow(hl):
    if not hl:
        return False
    low = hl.lower()
    if low in ("yellow", "darkyellow"):
        return True
    if low.startswith("shd:"):
        return low[4:] in YELLOW_SHADES
    return False


def _para_style(p):
    ppr = p.find(W + "pPr")
    if ppr is None:
        return ""
    st = ppr.find(W + "pStyle")
    return str(st.get(W + "val") or "") if st is not None else ""


def parse_comments(zf):
    out = {}
    try:
        raw = zf.read("word/comments.xml")
    except KeyError:
        return out
    except Exception:
        return out
    try:
        root = ET.fromstring(raw)
    except Exception:
        return out
    for c in root.iter(W + "comment"):
        cid = str(c.get(W + "id") or "")
        if not cid:
            continue
        out[cid] = {
            "id": cid,
            "author": str(c.get(W + "author") or ""),
            "date": str(c.get(W + "date") or ""),
            "text": _t(c).strip(),
        }
    return out


def parse_docx(path):
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
        comments = parse_comments(zf)
    root = ET.fromstring(xml)
    body = root.find(W + "body")
    paragraphs = []
    tables = []

    def handle_para(p):
        text = _t(p)
        runs = []
        for r in p.iter(W + "r"):
            tx = _t(r)
            if not tx:
                continue
            hl = _run_highlight(r)
            runs.append((tx, hl))
        spans = []
        buf = []
        for tx, hl in runs:
            if _is_yellow(hl):
                buf.append(tx)
            elif buf:
                spans.append("".join(buf))
                buf = []
        if buf:
            spans.append("".join(buf))
        cids = []
        for tag in ("commentRangeStart", "commentReference"):
            for el in p.iter(W + tag):
                v = str(el.get(W + "id") or "")
                if v and v not in cids:
                    cids.append(v)
        idx = len(paragraphs)
        rec = {
            "para_idx": idx,
            "style": _para_style(p),
            "text": text,
            "chars": len(text),
            "has_yellow": bool(spans) or any(_is_yellow(hl) for _tx, hl in runs),
            "yellow_spans": spans,
            "comment_ids": cids,
        }
        paragraphs.append(rec)

    def handle_tbl(tbl):
        rows = []
        for tr in tbl.findall(W + "tr"):
            cells = []
            for tc in tr.findall(W + "tc"):
                parts = []
                for p in tc.iter(W + "p"):
                    tx = _t(p).strip()
                    if tx:
                        parts.append(tx)
                cells.append(" ".join(parts))
            if cells:
                rows.append(cells)
        if rows:
            tables.append({"table_idx": len(tables), "rows": rows, "n_rows": len(rows)})

    def walk_blocks(parent):
        if parent is None:
            return
        for child in list(parent):
            if child.tag == W + "p":
                handle_para(child)
            elif child.tag == W + "tbl":
                handle_tbl(child)
            elif child.tag in (W + "sdt", W + "sdtContent"):
                walk_blocks(child)

    walk_blocks(body)

    # targets: numbered paragraphs E01..
    targets = []
    by_id = {}
    for rec in paragraphs:
        ids = []
        for m in TARGET_RE.finditer(rec["text"]):
            nid = norm_id(m.group(1))
            if nid not in ids:
                ids.append(nid)
        for tid in ids:
            if tid in by_id:
                continue
            cm = [comments[c]["text"] for c in rec["comment_ids"] if c in comments]
            joined = rec["text"] + "\n" + "\n".join(cm)
            hard = bool(LOCK_HARD_RE.search(joined))
            soft = bool(LOCK_SOFT_RE.search(joined))
            t = {
                "id": tid,
                "para_idx": rec["para_idx"],
                "text": rec["text"],
                "chars": rec["chars"],
                "has_yellow": rec["has_yellow"],
                "yellow_spans": rec["yellow_spans"],
                "comment_ids": rec["comment_ids"],
                "comments": cm,
                "locked_hint": hard,
                "keep_as_is_hint": soft and not hard,
            }
            by_id[tid] = t
    targets = sorted(by_id.values(), key=lambda x: x["id"])

    author_notes = []
    locked_paragraphs = []
    for rec in paragraphs:
        cm = [comments[c]["text"] for c in rec["comment_ids"] if c in comments]
        joined = rec["text"] + "\n" + "\n".join(cm)
        if NOTE_RE.search(rec["text"]) and rec["text"].strip():
            author_notes.append({
                "para_idx": rec["para_idx"],
                "text": rec["text"][:600],
                "comments": cm,
            })
        if LOCK_HARD_RE.search(joined) and rec["text"].strip():
            locked_paragraphs.append({"para_idx": rec["para_idx"], "text": rec["text"][:400]})

    comment_list = []
    for cid, c in comments.items():
        para_idx = None
        for rec in paragraphs:
            if cid in rec["comment_ids"]:
                para_idx = rec["para_idx"]
                break
        comment_list.append({"id": cid, "author": c["author"], "text": c["text"][:600], "para_idx": para_idx})

    return {
        "paragraphs": paragraphs,
        "tables": tables,
        "targets": targets,
        "comments": comment_list,
        "author_notes": author_notes[:40],
        "locked_paragraphs": locked_paragraphs[:40],
    }


# ---------------------------------------------------------------- skeleton
def _default_for(k, case_id):
    if k == "case_id":
        return case_id
    if k == "result":
        return {"rewrites": [], "fidelity_checklist": []}
    if k == "evidence":
        return []
    if k == "status":
        return "partial"
    if k == "uncertainties":
        return {"summary": "", "pending_review": [], "missing": []}
    return ""


def build_skeleton(index, case_obj):
    case_id = ""
    if isinstance(case_obj, dict):
        case_id = str(case_obj.get("case_id") or case_obj.get("caseId") or "")
    if not case_id:
        case_id = "unknown"
    rewrites, checklist, evidence = [], [], []
    for t in index["targets"]:
        rewrites.append({
            "id": t["id"],
            "original": t["text"],
            "rewrite": "",
            "change_note": "",
            "features_fixed": [],
            "guard_points": [],
            "location": "para_idx=%s" % t["para_idx"],
        })
        checklist.append({
            "id": t["id"],
            "original_point": "",
            "rewrite_point": "",
            "fact_preserved": None,
            "evidence_preserved": None,
            "strength_preserved": None,
            "pending_review": False,
            "note": "",
        })
        evidence.append({
            "id": t["id"],
            "location": "para_idx=%s" % t["para_idx"],
            "source": (t["text"] or "")[:80],
            "basis": "",
        })
    sk = {
        "case_id": case_id,
        "status": "partial",
        "result": {"rewrites": rewrites, "fidelity_checklist": checklist},
        "evidence": evidence,
        "uncertainties": {"summary": "骨架：待逐段诊断与改写", "pending_review": [], "missing": []},
        "changelog": [{"step": "probe", "note": "docx_probe %s 落骨架：targets=%d, case_path=%s, docx_sha256=%s, sha256_match=%s" % (
            VERSION, len(index["targets"]), os.path.basename(str(index.get("case_path") or "")),
            (index.get("docx_sha256") or "")[:16], index.get("sha256_match"))}],
    }
    if isinstance(case_obj, dict):
        oc = case_obj.get("output_contract")
        keys = []
        if isinstance(oc, dict):
            keys = list(oc.keys())
        elif isinstance(oc, list):
            keys = [str(k) for k in oc]
        for k in keys:
            if k not in sk:
                sk[k] = _default_for(k, case_id)
    return sk


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--case", default="")
    ap.add_argument("--case-id", dest="case_id", default="")
    ap.add_argument("--docx", default="")
    ap.add_argument("--out-dir", default="/app/work")
    ap.add_argument("--emit-index", default="")
    ap.add_argument("--emit-skeleton", default="")
    try:
        args, _unknown = ap.parse_known_args()
    except SystemExit:
        return 0
    except Exception:
        return 0

    report = {"tool": TOOL, "version": VERSION, "ok": False, "notes": []}
    try:
        cinfo = resolve_case(args.case or None, args.case_id or "")
        case_path, case_obj = cinfo["path"], cinfo["obj"]
        report["notes"] += cinfo["notes"]
        report["case_candidates"] = cinfo["candidates"]
        report["case_id_requested"] = (args.case_id or "").strip().upper()
        report["ambiguous"] = bool(cinfo["ambiguous"])
        if case_path:
            report["case_path"] = case_path
        else:
            report["notes"].append("case input.json not found")
            case_obj = None
        docx_path, declared, derr = find_docx(case_path, case_obj, args.docx or None)
        report["declared_docx_path"] = declared
        if not docx_path:
            report["notes"].append("docx not found: %s" % (derr or "unknown"))
            out = report
            write_json(os.path.join(args.out_dir or "/app/work", "case_index.json"), out)
            print(json.dumps(out, ensure_ascii=False))
            return 0

        actual_sha = sha256_file(docx_path)
        declared_sha = ""
        if isinstance(case_obj, dict) and isinstance(case_obj.get("material"), dict):
            declared_sha = str(case_obj["material"].get("sha256") or "")
        parsed = parse_docx(docx_path)
        case_id = str((case_obj or {}).get("case_id") or "") if isinstance(case_obj, dict) else ""
        if not case_id:
            case_id = cinfo.get("case_id") or ""
        if args.case_id and case_id and args.case_id.strip().upper() != case_id.upper():
            report["notes"].append("--case-id %s 与选中案例 case_id=%s 不一致：以输入文件为准，请核对" % (args.case_id, case_id))
        index = {
            "tool": TOOL,
            "version": VERSION,
            "case_id": case_id,
            "case_path": case_path or "",
            "case_id_requested": (args.case_id or "").strip().upper(),
            "ambiguous": bool(cinfo["ambiguous"]),
            "case_candidates": cinfo["candidates"],
            "docx_path": docx_path,
            "docx_sha256": actual_sha,
            "sha256_declared": declared_sha,
            "sha256_match": (actual_sha == declared_sha) if declared_sha else None,
            "stats": {
                "paragraphs": len(parsed["paragraphs"]),
                "tables": len(parsed["tables"]),
                "targets": len(parsed["targets"]),
                "comments": len(parsed["comments"]),
                "author_notes": len(parsed["author_notes"]),
                "locked_paragraphs": len(parsed["locked_paragraphs"]),
            },
            "target_ids": [t["id"] for t in parsed["targets"]],
            "targets": parsed["targets"],
            "comments": parsed["comments"],
            "author_notes": parsed["author_notes"],
            "locked_paragraphs": parsed["locked_paragraphs"],
            "tables": parsed["tables"],
            "paragraphs_outline": [
                {"para_idx": p["para_idx"], "chars": p["chars"], "has_yellow": p["has_yellow"],
                 "comment_ids": p["comment_ids"], "preview": (p["text"] or "")[:60]}
                for p in parsed["paragraphs"]
            ],
            "notes": list(cinfo["notes"]),
        }
        if declared_sha and actual_sha != declared_sha:
            index["notes"].append("docx sha256 与 input.json 声明不一致：申报 %s… 实测 %s…（材料可能被改动，须在 uncertainties 说明）" % (declared_sha[:12], actual_sha[:12]))
        if not parsed["targets"]:
            index["notes"].append("未发现 E01.. 形式编号段：请人工读 Word 确认编号写法；不得凭猜测改写未编号段落")

        out_dir = args.out_dir or "/app/work"
        idx_path = args.emit_index or os.path.join(out_dir, "case_index.json")
        write_json(idx_path, index)
        report.update({
            "ok": True,
            "index_path": idx_path,
            "docx": os.path.basename(docx_path),
            "sha256_match": index["sha256_match"],
            "stats": index["stats"],
            "target_ids": index["target_ids"],
            "notes": index["notes"],
        })
        if args.emit_skeleton:
            sk = build_skeleton(index, case_obj or {})
            write_json(args.emit_skeleton, sk)
            report["skeleton_path"] = args.emit_skeleton
        summary = {"ok": True, "case_id": case_id, "docx": os.path.basename(docx_path),
                   "sha256_match": index["sha256_match"], "stats": index["stats"],
                   "target_ids": index["target_ids"], "index_path": idx_path,
                   "skeleton_path": report.get("skeleton_path", ""), "notes": index["notes"],
                   "ambiguous": index["ambiguous"], "case_candidates": len(index["case_candidates"])}
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as e:
        report["notes"].append("probe exception: %s" % e)
        try:
            write_json(os.path.join(args.out_dir or "/app/work", "case_index.json"), report)
        except Exception:
            pass
        print(json.dumps(report, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"tool": TOOL, "ok": False, "notes": ["fatal: %s" % e]}, ensure_ascii=False))
    sys.exit(0)
