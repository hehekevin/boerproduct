#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — Step 4：独立机检（V01–V14）与定稿。

独立地从 /input 重新计算哈希、从磁盘核对 library/ 文件与索引，不接受 result 自述。
写 /app/output/verify.json 与 result.verification；FAIL 如实保留并登记 uncertainty。
退出码恒 0。
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

TYPE_ENUM = {"journal-article", "preprint", "conference-paper", "thesis", "supplement", "dataset", "erratum", "report", "scan", "other"}
ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\r\n\t]')


def _sha_list(files):
    return sorted(f["sha256"] for f in files if f.get("sha256"))


def _embedded_blob(path, fmt):
    """独立读取源文件内嵌元数据原文（docProps/core.xml、PDF Info/流文本），
    供 V09 判定标题/DOI 是否来源可证，不依赖 scan 的自述。"""
    out = []
    try:
        if fmt in ("docx", "xlsx", "pptx", "zip") or zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path) as z:
                    for n in z.namelist():
                        low = n.lower()
                        if low.startswith("docprops/") or low in ("word/document.xml", "ppt/presentation.xml", "xl/workbook.xml"):
                            try:
                                raw = z.read(n)
                            except Exception:
                                continue
                            if len(raw) > 400000:
                                continue
                            t = raw.decode("utf-8", errors="ignore")
                            out.append(t)
            except Exception:
                pass
        if fmt == "pdf" or path.lower().endswith(".pdf"):
            try:
                with open(path, "rb") as f:
                    raw = f.read(400000)
                out.append(raw.decode("latin-1", errors="ignore"))
                if b"\xfe\xff" in raw:
                    out.append(raw.decode("utf-16-be", errors="ignore"))
                if b"\xff\xfe" in raw:
                    out.append(raw.decode("utf-16-le", errors="ignore"))
                for m in re.finditer(rb"stream\r?\n", raw):
                    seg = raw[m.end():m.end() + 60000]
                    end = seg.find(b"endstream")
                    if end > 0:
                        seg = seg[:end]
                    try:
                        dec = zlib.decompress(seg.strip(b"\r\n"))
                        out.append(dec.decode("latin-1", errors="ignore"))
                    except Exception:
                        pass
            except Exception:
                pass
    except Exception:
        pass
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()
    res = C.load_result(args.result)
    scan = C.read_json(os.path.join(args.work_dir, "scan.json"), None) or {}
    clas = C.read_json(os.path.join(args.work_dir, "classify.json"), None) or {}
    vers = C.read_json(os.path.join(args.work_dir, "versions.json"), None) or {}
    plan = C.read_json(os.path.join(args.work_dir, "plan.json"), None) or {}
    rr = res.get("result") if isinstance(res.get("result"), dict) else {}
    manifest = rr.get("manifest") or []
    checks = []

    def chk(cid, name, passed, detail=""):
        checks.append({"id": cid, "name": name, "passed": bool(passed), "detail": C.short(detail, 240)})

    # V01 契约字段齐全且非空
    fields = scan.get("output_contract_fields") or ["case_id", "status", "result", "claims", "uncertainties", "changelog"]
    missing = [f for f in fields if f not in res or res.get(f) is None]
    chk("V01", "contract_fields_non_null", not missing, "missing/null: %s" % missing)

    # V02 case_id 一致
    chk("V02", "case_id_match", str(res.get("case_id")) == str(scan.get("case_id")) and bool(scan.get("case_id")),
        "result=%s scan=%s" % (res.get("case_id"), scan.get("case_id")))

    # V03 状态与完成度一致
    status = res.get("status")
    rec = rr.get("recovery") or {}
    n_ok = sum(1 for m in manifest if m.get("status") == "ok")
    consistent = (status == "complete" and n_ok == len(manifest) and rec.get("idempotent") is True) or \
                 (status in ("partial", "failed") and (n_ok < len(manifest) or rec.get("idempotent") is not True))
    chk("V03", "status_consistent", status in ("complete", "partial", "failed") and consistent,
        "status=%s ok=%d/%d idempotent=%s" % (status, n_ok, len(manifest), rec.get("idempotent")))

    # V04 清单守恒：独立重新遍历 /input 计算哈希
    root = os.path.abspath(args.input_root)
    actual = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__MACOSX")
        for fn in sorted(fns):
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if "/" not in rel and fn.lower() in ("case.json", "task.md", "challenge.json", "challenge_api.json", ".ds_store", "thumbs.db"):
                continue
            if fn.lower() in (".ds_store", "thumbs.db"):
                continue
            actual.append({"doc_id": None, "rel_path": rel, "sha256": C.sha256_file(full)})
    m_src = sorted(m["source"] for m in manifest if m.get("source"))
    a_src = sorted(a["rel_path"] for a in actual)
    chk("V04", "inventory_conservation", m_src == a_src and _sha_list(manifest) == sorted(a["sha256"] for a in actual),
        "manifest=%d actual=%d" % (len(manifest), len(actual)))

    # V05 library 文件存在且哈希与来源一致（独立复算）
    out_dir = args.out_dir
    bad = []
    for m in manifest:
        p = os.path.join(out_dir, m.get("target") or "")
        if not os.path.exists(p):
            bad.append(m.get("doc_id") + ":missing")
        elif C.sha256_file(p) != m.get("sha256"):
            bad.append(m.get("doc_id") + ":sha_mismatch")
    chk("V05", "library_files_identical", len(bad) == 0 and len(manifest) > 0, "bad=%s" % bad[:8])

    # V06 命名合法、唯一、无未替换占位符
    tpl = clas.get("naming_template") or ""
    names = [os.path.basename(m.get("target") or "") for m in manifest]
    paths = [m.get("target") or "" for m in manifest]
    bad_names = []
    for n, p in zip(names, paths):
        if not n or len(n) > 120 or ILLEGAL_RE.search(n) or "{" in n or "}" in n or n in (".", ".."):
            bad_names.append(n)
        if p.count("/") < 2 or not p.startswith("library/"):
            bad_names.append(p)
    chk("V06", "naming_valid_unique", not bad_names and len(set(p.lower() for p in paths)) == len(paths),
        "template=%s bad=%s dup=%d" % (tpl, bad_names[:6], len(paths) - len(set(p.lower() for p in paths))))

    # V07 分类与目录一致
    cl = {d["doc_id"]: d for d in (clas.get("docs") or [])}
    role = vers.get("doc_role") or {}
    bad_cls = []
    for m in manifest:
        did = m.get("doc_id")
        c = cl.get(did) or {}
        dt = c.get("doc_type")
        if dt not in TYPE_ENUM:
            bad_cls.append(did + ":enum")
            continue
        tgt = m.get("target") or ""
        segs = tgt.split("/")
        rl = (role.get(did) or {}).get("role") or "keep"
        if "_archive/" in tgt:
            # 归档件：按角色落在 _archive/duplicates 或 _archive/superseded
            want = "_archive/duplicates/" if rl == "exact_duplicate" else "_archive/superseded/"
            if want not in tgt:
                bad_cls.append(did + ":archive_dir")
        else:
            if rl != "keep":
                bad_cls.append(did + ":nonkeep_outside_archive")
            if dt not in segs:
                bad_cls.append(did + ":type_dir")
            yd = c.get("year_dir") or "unknown"
            if yd not in segs:
                bad_cls.append(did + ":year_dir")
        if rl == "keep" and c.get("new_name") and os.path.basename(tgt) != c.get("new_name"):
            bad_cls.append(did + ":name_drift")
    chk("V07", "classification_dir_consistent", not bad_cls, "bad=%s" % bad_cls[:8])

    # V08 去重/版本：每组恰 1 个 keep；重复件内容与 keep 相同；归档件在 _archive 下；未丢文件
    man = {m["doc_id"]: m for m in manifest}
    bad_v = []
    sha_of = {m["doc_id"]: m.get("sha256") for m in manifest}
    for g in vers.get("groups") or []:
        keeps = [d for d in g.get("doc_ids") or [] if role.get(d, {}).get("role") == "keep"]
        if len(keeps) != 1:
            bad_v.append("%s:keep_count=%d" % (g.get("group_id"), len(keeps)))
            continue
        kd = keeps[0]
        for d in g.get("doc_ids") or []:
            r = role.get(d, {}).get("role")
            tgt = (man.get(d) or {}).get("target") or ""
            if r == "exact_duplicate":
                if sha_of.get(d) != sha_of.get(kd):
                    bad_v.append(d + ":dup_sha")
                if "_archive" not in tgt:
                    bad_v.append(d + ":dup_not_archived")
            if r == "superseded_version" and "_archive" not in tgt:
                bad_v.append(d + ":old_not_archived")
            if r == "keep" and "_archive" in tgt:
                bad_v.append(d + ":keep_in_archive")
    if len(manifest) != len(scan.get("files") or []):
        bad_v.append("manifest_count")
    chk("V08", "dedup_version_integrity", not bad_v, "bad=%s" % bad_v[:8])

    # V09 元数据不编造：非空 DOI 必须能在输入文件原文/文件名/控制文件里找到
    ctrl_text = ""
    try:
        with open(args.case, "r", encoding="utf-8", errors="replace") as f:
            ctrl_text = f.read()
    except Exception:
        pass
    task_text = ""
    tp = os.path.join(root, "task.md")
    if os.path.exists(tp):
        try:
            task_text = open(tp, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            pass
    doc_by_id = {d["doc_id"]: d for d in (scan.get("files") or [])}
    emb_cache = {}
    fabricated = []
    for m in manifest:
        did = m.get("doc_id")
        meta = m.get("metadata") or {}
        d = doc_by_id.get(did) or {}
        if did not in emb_cache:
            rel = d.get("rel_path") or ""
            src_path = os.path.join(root, rel) if rel else ""
            emb_cache[did] = _embedded_blob(src_path, d.get("format") or "") if src_path and os.path.isfile(src_path) else ""
        src_blob = ((d.get("text") or "") + "\n" + (d.get("name") or "") + "\n" + emb_cache[did] + "\n" + ctrl_text + "\n" + task_text).lower()
        for f in ("doi", "title", "authors"):
            v = (meta.get(f) or {}).get("value") if isinstance(meta.get(f), dict) else None
            if not v:
                continue
            vv = str(v).strip().lower()
            if f == "doi":
                if vv not in src_blob:
                    fabricated.append("%s:doi=%s" % (did, vv))
            elif f == "title" and len(vv) >= 6:
                if vv not in src_blob and C.norm_key(vv) not in C.norm_key(src_blob):
                    fabricated.append("%s:title" % did)
    chk("V09", "metadata_traceable_no_fabrication", not fabricated, "fabricated=%s" % fabricated[:8])

    # V10 幂等与计划一致
    idem = rec.get("idempotent_recheck") or {}
    plan_ops = {o["doc_id"]: o for o in (plan.get("ops") or [])}
    drift = [m["doc_id"] for m in manifest if (plan_ops.get(m["doc_id"]) or {}).get("dest_rel") != m.get("target")]
    chk("V10", "idempotent_and_plan_match", rec.get("idempotent") is True and idem.get("copied") == 0 and not drift,
        "idempotent=%s copied=%s drift=%s" % (rec.get("idempotent"), idem.get("copied"), drift[:5]))

    # V11 回滚实测
    rbk = rec.get("rollback") or {}
    rbk_file = C.read_json(os.path.join(out_dir, "recovery.json"), None) or {}
    rbk2 = rbk_file if rbk_file else rbk
    chk("V11", "rollback_verified", bool(rbk2.get("ok")) and rbk2.get("n_error", 1) == 0 and rbk2.get("n_removed", 0) > 0,
        "ok=%s removed=%s restored=%s err=%s" % (rbk2.get("ok"), rbk2.get("n_removed"), rbk2.get("n_restored"), rbk2.get("n_error")))

    # V12 索引一致（独立打开 sqlite 查询）
    idx = rr.get("index") or {}
    bad_idx = []
    try:
        db = os.path.join(out_dir, "index.sqlite")
        con = sqlite3.connect(db)
        cur = con.cursor()
        nd = cur.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        nw = cur.execute("SELECT COUNT(*) FROM works").fetchone()[0]
        ids = {r[0] for r in cur.execute("SELECT doc_id FROM documents").fetchall()}
        rows = {r[0]: r[1:] for r in cur.execute("SELECT doc_id, path, sha256, doc_type, role FROM documents").fetchall()}
        con.close()
        if nd != len(manifest):
            bad_idx.append("n_docs=%d!=%d" % (nd, len(manifest)))
        if ids != set(man.keys()):
            bad_idx.append("doc_id_set")
        if nw != len(vers.get("groups") or []):
            bad_idx.append("n_works")
        for did, m in man.items():
            r = rows.get(did)
            if not r or r[0] != m.get("target") or r[1] != m.get("sha256") or r[3] != (role.get(did) or {}).get("role", "keep"):
                bad_idx.append(did + ":row")
    except Exception as exc:  # noqa: BLE001
        bad_idx.append("sqlite:%s" % exc)
    chk("V12", "index_consistent", not bad_idx and bool(idx.get("ok")), "bad=%s" % bad_idx[:8])

    # V13 问答/请求已回答且引用真实文档
    answers = rr.get("search_answers") or []
    reqs = (scan.get("controls") or {}).get("requests") or []
    bad_a = []
    ans_ids = {a.get("request_id") for a in answers}
    for rq in reqs:
        if rq.get("id") not in ans_ids:
            bad_a.append("%s:unanswered" % rq.get("id"))
    for a in answers:
        if a.get("kind") == "search":
            for h in a.get("hits") or []:
                if h.get("doc_id") not in man:
                    bad_a.append("%s:ghost_hit" % a.get("request_id"))
                elif h.get("path") and h.get("path") != man[h["doc_id"]].get("target"):
                    bad_a.append("%s:path" % a.get("request_id"))
            if a.get("found") and not (a.get("hits") or []):
                bad_a.append("%s:found_without_hits" % a.get("request_id"))
        elif a.get("kind") in ("index", "recovery") and not a.get("performed"):
            bad_a.append("%s:not_performed" % a.get("request_id"))
    chk("V13", "answers_grounded", not bad_a, "requests=%d answers=%d bad=%s" % (len(reqs), len(answers), bad_a[:8]))

    # V14 报告数字与清单一致
    rep = str(rr.get("report") or "")
    s = rr.get("summary") or {}
    need = [s.get("n_docs"), s.get("n_groups"), s.get("n_duplicates"), s.get("n_superseded")]
    miss_n = [str(x) for x in need if x is not None and str(x) not in rep]
    chk("V14", "report_numbers_consistent", bool(rep) and len(rep) >= 200 and not miss_n,
        "len=%d missing=%s" % (len(rep), miss_n))

    n_pass = sum(1 for c in checks if c["passed"])
    verdict = "PASS" if n_pass == len(checks) else "FAIL"
    verification = {"verdict": verdict, "checks": checks, "n_checks": len(checks), "n_passed": n_pass}
    rr["verification"] = verification
    if verdict != "PASS":
        fails = [c["id"] for c in checks if not c["passed"]]
        C.add_uncertainty(res, "U-verify-fail", "独立机检未通过: %s" % ",".join(fails), "high", "如实保留失败项，不伪造通过")
        if res.get("status") == "complete":
            res["status"] = "partial"
        # 契约字段若指向 status，同步
        for f in scan.get("output_contract_fields") or []:
            if f == "status":
                res["status"] = res["status"]
    res["result"] = rr
    C.add_changelog(res, "verify", "verdict=%s %d/%d" % (verdict, n_pass, len(checks)))
    C.write_json(args.result, res)
    C.write_json(os.path.join(out_dir, "verify.json"), {
        "verdict": verdict, "checks": checks, "n_checks": len(checks), "n_passed": n_pass,
        "generated_at": C.now_iso()})
    C.print_json({"verdict": verdict, "n_passed": n_pass, "n_checks": len(checks),
                  "failed": [c["id"] for c in checks if not c["passed"]]})


if __name__ == "__main__":
    C.run_safe(main)
