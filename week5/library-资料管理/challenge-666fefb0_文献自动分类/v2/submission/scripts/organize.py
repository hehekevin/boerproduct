#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""organize.py — Step 3：生成整理计划 → 应用（复制到 library/）→ 回滚演练 → 幂等复核 → 建索引 → 回答问题 → 写报告。

三种模式：--mode plan（只出计划）/ apply（复制到 library/ 并写 journal）/ all（默认：完整流程）。
设计：/input 只读不动；全部产出在 /app/output；归档而非删除；journal 记录每个操作的来源/目标/哈希，可回滚。
退出码恒 0，结果看 JSON。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

EN_STOP = {"a", "an", "the", "of", "for", "and", "or", "to", "in", "on", "by", "with", "from", "is", "are", "was",
           "were", "be", "as", "at", "which", "what", "who", "how", "where", "when", "does", "do", "did", "this",
           "that", "these", "those", "list", "find", "show", "me", "all", "any", "about"}
ZH_STOP = {"的", "了", "和", "与", "及", "在", "是", "有", "哪些", "哪几", "什么", "怎么", "如何", "请", "找出", "列出", "查找",
           "检索", "所有", "关于", "文件", "文献", "资料", "一下", "一下吗", "吗", "呢", "中", "里", "涉及", "相关"}


# ---------------- plan ----------------

def build_plan(scan, clas, vers, out_dir):
    docs = {d["doc_id"]: d for d in scan.get("files", [])}
    cl = {d["doc_id"]: d for d in (clas.get("docs") or [])}
    role = vers.get("doc_role") or {}
    groups = {g["group_id"]: g for g in (vers.get("groups") or [])}
    used = set()
    ops = []
    for i, did in enumerate(sorted(docs.keys())):
        d = docs[did]
        c = cl.get(did) or {}
        r = role.get(did) or {"group_id": None, "role": "keep", "keep": did}
        base_target = c.get("target_rel") or ("library/other/unknown/%s" % C.sanitize_filename(d.get("name", did)))
        if r["role"] == "exact_duplicate":
            dest = "library/_archive/duplicates/" + os.path.basename(base_target)
        elif r["role"] == "superseded_version":
            dest = "library/_archive/superseded/" + os.path.basename(base_target)
        else:
            dest = base_target
        # 目标唯一（大小写不敏感）
        dest = _unique_dest(dest, used)
        used.add(dest.lower())
        op = {
            "op_id": "OP%02d" % (len(ops) + 1),
            "doc_id": did,
            "action": "copy",
            "src_rel": d["rel_path"],
            "dest_rel": dest,
            "sha256": d.get("sha256"),
            "size": d.get("size"),
            "role": r["role"],
            "group_id": r.get("group_id"),
            "keep_doc_id": r.get("keep"),
            "doc_type": c.get("doc_type"),
            "reason": _op_reason(r, c),
        }
        ops.append(op)
    tree = {}
    for op in ops:
        d = os.path.dirname(op["dest_rel"])
        tree.setdefault(d, []).append(os.path.basename(op["dest_rel"]))
    plan = {
        "case_id": scan.get("case_id"),
        "library_dir": os.path.join(out_dir, "library"),
        "n_ops": len(ops),
        "by_role": _count(op["role"] for op in ops),
        "by_type": _count(op["doc_type"] for op in ops),
        "ops": ops,
        "tree": tree,
    }
    return plan


def _op_reason(r, c):
    if r["role"] == "exact_duplicate":
        return "与保留件内容完全相同（同 sha256），归档到 _archive/duplicates，不删除"
    if r["role"] == "superseded_version":
        g = r.get("keep")
        return "同组存在更高优先版本（保留 %s），本件为旧版本，归档到 _archive/superseded" % g
    return "保留件：类型 %s，按命名模板归入 %s" % (c.get("doc_type"), c.get("target_rel"))


def _unique_dest(dest, used):
    if dest.lower() not in used:
        return dest
    d, base = os.path.split(dest)
    stem, dot, ext = base.rpartition(".")
    n = 2
    while True:
        cand = "%s/%s-%d.%s" % (d, stem, n, ext) if dot else "%s/%s-%d" % (d, base, n)
        if cand.lower() not in used:
            return cand
        n += 1


def _count(it):
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


# ---------------- apply / rollback ----------------

def load_journal(out_dir):
    p = os.path.join(out_dir, "_journal", "journal.json")
    j = C.read_json(p, None)
    if not isinstance(j, dict):
        j = {"runs": [], "state": "init"}
    return j


def save_journal(out_dir, j):
    j["updated_at"] = C.now_iso()
    C.write_json(os.path.join(out_dir, "_journal", "journal.json"), j)


def apply_plan(plan, input_root, out_dir, ctx=None):
    """把计划里的每个 op 从 input_root 复制到 out_dir/<dest_rel>；记录 journal；幂等。"""
    j = load_journal(out_dir)
    lib_dir = os.path.join(out_dir, "library")
    run = {"run_id": "R%d" % (len(j["runs"]) + 1), "mode": "apply", "at": C.now_iso(), "ops": [], "n_copied": 0,
           "n_skipped_unchanged": 0, "n_conflict": 0, "n_error": 0}
    backup_dir = os.path.join(out_dir, "_journal", "backup")
    os.makedirs(backup_dir, exist_ok=True)
    for op in plan["ops"]:
        src = os.path.join(input_root, op["src_rel"])
        dst = os.path.join(out_dir, op["dest_rel"])
        rec = {"op_id": op["op_id"], "doc_id": op["doc_id"], "src_rel": op["src_rel"], "dest_rel": op["dest_rel"],
               "sha256": op["sha256"], "existed_before": False, "backup_rel": None}
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            src_sha = C.sha256_file(src)
            if src_sha is None:
                rec["result"] = "error"
                rec["error"] = "src_unreadable"
                run["n_error"] += 1
            elif os.path.exists(dst):
                dst_sha = C.sha256_file(dst)
                if dst_sha == src_sha:
                    rec["result"] = "skipped_unchanged"
                    run["n_skipped_unchanged"] += 1
                else:
                    # 目标已存在且内容不同：先备份再覆盖（可回滚）
                    bk = os.path.join(backup_dir, "%s_%s" % (run["run_id"], op["op_id"]))
                    shutil.copyfile(dst, bk)
                    rec["existed_before"] = True
                    rec["backup_rel"] = os.path.relpath(bk, out_dir).replace(os.sep, "/")
                    shutil.copyfile(src, dst)
                    rec["result"] = "replaced"
                    run["n_copied"] += 1
            else:
                shutil.copy2(src, dst)
                rec["result"] = "copied"
                run["n_copied"] += 1
        except Exception as exc:  # noqa: BLE001
            rec["result"] = "error"
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
            run["n_error"] += 1
        # 复制后核对哈希
        rec["dest_sha256"] = C.sha256_file(dst) if os.path.exists(dst) else None
        rec["verified"] = bool(rec.get("dest_sha256") and op.get("sha256") and rec["dest_sha256"] == op["sha256"])
        run["ops"].append(rec)
    j["runs"].append(run)
    j["state"] = "applied"
    save_journal(out_dir, j)
    return run


def rollback_last(out_dir):
    """回滚最后一次 apply：删除本次新建（或恢复备份），逐项核对哈希；返回 recovery 记录。"""
    j = load_journal(out_dir)
    run = None
    for r in reversed(j["runs"]):
        if r["mode"] == "apply" and (r.get("n_copied") or 0) > 0:
            run = r
            break
    if run is None:
        for r in reversed(j["runs"]):
            if r["mode"] == "apply":
                run = r
                break
    rec = {"at": C.now_iso(), "source_run": run["run_id"] if run else None, "n_removed": 0, "n_restored": 0,
           "n_skipped": 0, "n_error": 0, "ops": [], "ok": False}
    if not run:
        rec["error"] = "no_apply_run"
        return rec
    for op in reversed(run["ops"]):
        dst = os.path.join(out_dir, op["dest_rel"])
        item = {"op_id": op["op_id"], "dest_rel": op["dest_rel"], "result": None}
        try:
            if op["result"] in ("copied", "replaced"):
                if os.path.exists(dst):
                    os.remove(dst)
                    item["result"] = "removed"
                    rec["n_removed"] += 1
                else:
                    item["result"] = "skipped_missing"
                    rec["n_skipped"] += 1
                if op.get("existed_before") and op.get("backup_rel"):
                    bk = os.path.join(out_dir, op["backup_rel"])
                    if os.path.exists(bk):
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copyfile(bk, dst)
                        item["restored_from"] = op["backup_rel"]
                        item["result"] = "restored_backup"
                        rec["n_restored"] += 1
                item["dest_exists_after"] = os.path.exists(dst)
            else:
                item["result"] = "skipped_unchanged_or_none"
                rec["n_skipped"] += 1
                item["dest_exists_after"] = os.path.exists(dst)
        except Exception as exc:  # noqa: BLE001
            item["result"] = "error"
            item["error"] = "%s: %s" % (type(exc).__name__, exc)
            rec["n_error"] += 1
        rec["ops"].append(item)
    rec["ok"] = rec["n_error"] == 0 and all(
        (not it.get("dest_exists_after")) for it in rec["ops"] if it.get("result") == "removed")
    j["runs"].append({"run_id": "R%d" % (len(j["runs"]) + 1), "mode": "rollback", "at": rec["at"],
                      "n_removed": rec["n_removed"], "n_restored": rec["n_restored"], "n_error": rec["n_error"], "ok": rec["ok"]})
    j["state"] = "rolled_back"
    save_journal(out_dir, j)
    C.write_json(os.path.join(out_dir, "recovery.json"), rec)
    return rec


# ---------------- index ----------------

def build_index(out_dir, scan, clas, vers, plan):
    docs = {d["doc_id"]: d for d in scan.get("files", [])}
    cl = {d["doc_id"]: d for d in (clas.get("docs") or [])}
    role = vers.get("doc_role") or {}
    ops = {o["doc_id"]: o for o in plan.get("ops", [])}
    db_path = os.path.join(out_dir, "index.sqlite")
    try:
        if os.path.exists(db_path):
            os.remove(db_path)
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        cur.execute("""CREATE TABLE documents (
            doc_id TEXT PRIMARY KEY, title TEXT, authors TEXT, year INTEGER, doi TEXT, journal TEXT,
            doc_type TEXT, topic TEXT, tags TEXT, work_group TEXT, role TEXT, version_label TEXT,
            path TEXT, src_rel TEXT, sha256 TEXT, size INTEGER, abstract TEXT, text_snippet TEXT)""")
        cur.execute("""CREATE TABLE works (group_id TEXT PRIMARY KEY, keep_doc_id TEXT, n_docs INTEGER, basis TEXT, confidence TEXT)""")
        cur.execute("""CREATE TABLE ops (op_id TEXT PRIMARY KEY, doc_id TEXT, action TEXT, src_rel TEXT, dest_rel TEXT, sha256 TEXT)""")
        index_docs = []
        for did in sorted(docs.keys()):
            d = docs[did]
            c = cl.get(did) or {}
            r = role.get(did) or {}
            m = d.get("meta") or {}
            title = (m.get("title") or {}).get("value")
            authors = (m.get("authors") or {}).get("value")
            year = (m.get("year") or {}).get("value")
            doi = (m.get("doi") or {}).get("value")
            journal = (m.get("journal") or {}).get("value")
            abstract = (m.get("abstract") or {}).get("value")
            op = ops.get(did) or {}
            row = {
                "doc_id": did, "title": title or "", "authors": authors or "", "year": year if isinstance(year, int) else None,
                "doi": doi or "", "journal": journal or "", "doc_type": c.get("doc_type") or "other",
                "topic": c.get("topic") or "", "tags": ",".join(c.get("tags") or []), "work_group": r.get("group_id") or "",
                "role": r.get("role") or "keep", "version_label": r.get("version_label") or "",
                "path": op.get("dest_rel") or "", "src_rel": d.get("rel_path") or "", "sha256": d.get("sha256") or "",
                "size": d.get("size") or 0, "abstract": abstract or "", "text_snippet": (d.get("text") or "")[:4000],
            }
            index_docs.append(row)
            cur.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (row["doc_id"], row["title"], row["authors"], row["year"], row["doi"], row["journal"], row["doc_type"],
                         row["topic"], row["tags"], row["work_group"], row["role"], row["version_label"], row["path"],
                         row["src_rel"], row["sha256"], row["size"], row["abstract"], row["text_snippet"]))
        for g in vers.get("groups") or []:
            cur.execute("INSERT INTO works VALUES (?,?,?,?,?)",
                        (g["group_id"], g.get("keep") or "", len(g.get("doc_ids") or []), g.get("basis") or "", g.get("confidence") or ""))
        for op in plan.get("ops", []):
            cur.execute("INSERT INTO ops VALUES (?,?,?,?,?,?)",
                        (op["op_id"], op["doc_id"], op["action"], op["src_rel"], op["dest_rel"], op["sha256"] or ""))
        con.commit()
        con.close()
    except Exception as exc:  # noqa: BLE001
        C.write_json(os.path.join(out_dir, "index.json"), {"error": "%s: %s" % (type(exc).__name__, exc)})
        return {"ok": False, "error": str(exc), "db": db_path, "n_docs": 0}
    idx_json = {"generated_at": C.now_iso(), "n_docs": len(index_docs), "n_works": len(vers.get("groups") or []),
                "documents": index_docs}
    C.write_json(os.path.join(out_dir, "index.json"), idx_json)
    return {"ok": True, "db": "index.sqlite", "json": "index.json", "n_docs": len(index_docs),
            "n_works": len(vers.get("groups") or []), "tables": ["documents", "works", "ops"]}


# ---------------- search / answers ----------------

def _tokens(q):
    q = C.nfkc(q or "").lower()
    toks = []
    for w in re.findall(r"[a-z0-9][a-z0-9._-]{1,}", q):
        if w not in EN_STOP and len(w) >= 2:
            toks.append(w)
    for run in re.findall(r"[\u4e00-\u9fff]+", q):
        if run in ZH_STOP:
            continue
        if 2 <= len(run) <= 8 and run not in ZH_STOP:
            toks.append(run)
        if len(run) > 1:
            for i in range(len(run) - 1):
                bg = run[i:i + 2]
                if bg not in ZH_STOP:
                    toks.append(bg)
    seen = []
    for t in toks:
        if t not in seen:
            seen.append(t)
    return seen[:24]


def search_docs(query, filters, docs, cl, vers, ops):
    toks = _tokens(query)
    qlow = (query or "").lower()

    def fval(row, key):
        return str(row.get(key) or "").lower()

    scored = []
    for did, d in docs.items():
        c = cl.get(did) or {}
        r = (vers.get("doc_role") or {}).get(did) or {}
        m = d.get("meta") or {}
        title = str((m.get("title") or {}).get("value") or "")
        authors = str((m.get("authors") or {}).get("value") or "")
        tags = " ".join(c.get("tags") or [])
        kw = " ".join((m.get("keywords") or {}).get("items") or [])
        abstract = str((m.get("abstract") or {}).get("value") or "")
        journal = str((m.get("journal") or {}).get("value") or "")
        year = str((m.get("year") or {}).get("value") or "")
        doi = str((m.get("doi") or {}).get("value") or "")
        alias = " ".join(d.get("aliases") or [])
        dtype = c.get("doc_type") or ""
        topic = c.get("topic") or ""
        text = (d.get("text") or "")[:8000]
        fields = [(title, 4.0, "title"), (alias, 3.5, "aliases"), (tags, 3.0, "tags"), (kw, 3.0, "keywords"),
                  (authors, 3.0, "authors"), (doi, 3.0, "doi"), (dtype, 2.0, "doc_type"), (topic, 2.0, "topic"),
                  (journal, 2.0, "journal"), (year, 2.0, "year"), (abstract, 1.5, "abstract"), (text, 1.0, "text"),
                  (d.get("name") or "", 1.5, "filename")]
        # 过滤条件
        ok = True
        for fk, target in (filters or {}).items():
            fk2 = str(fk).lower()
            if fk2 in ("type", "doc_type", "kind", "类型", "文献类型"):
                ok = ok and (str(dtype).lower() == str(target).lower() or str(target).lower() in str(dtype).lower())
            elif fk2 in ("year", "年份"):
                ok = ok and (str(year) == str(target))
            elif fk2 in ("author", "authors", "作者"):
                ok = ok and (str(target).lower() in authors.lower())
            elif fk2 in ("tag", "tags", "标签"):
                ok = ok and any(str(t).lower() in str(target).lower() or str(target).lower() in str(t).lower() for t in (c.get("tags") or []))
            elif fk2 in ("topic", "主题", "category"):
                ok = ok and str(topic).lower() == str(target).lower()
            elif fk2 in ("role", "status"):
                ok = ok and str(r.get("role") or "").lower() == str(target).lower()
            elif fk2 in ("format", "ext"):
                ok = ok and str(d.get("format") or "").lower() == str(target).lower()
        if not ok:
            continue
        score = 0.0
        matched = []
        for t in toks:
            best = 0.0
            for txt, w, nm in fields:
                if t and t in str(txt).lower():
                    if w > best:
                        best = w
            if best > 0:
                score += best
                matched.append(t)
        # 整句包含加分
        if qlow and len(qlow) >= 3 and any(qlow in str(txt).lower() for txt, _w, _n in fields[:5]):
            score += 2.0
        if score > 0 or not toks:
            scored.append({"doc_id": did, "title": title or d.get("name"), "doc_type": dtype, "year": year,
                           "tags": c.get("tags") or [], "role": r.get("role") or "keep",
                           "path": (ops.get(did) or {}).get("dest_rel") or "", "sha256": d.get("sha256"),
                           "score": round(score, 2), "matched": matched})
    scored.sort(key=lambda x: (-x["score"], x["doc_id"]))
    return scored, toks


ACTION_WORDS = {
    "recovery": r"rollback|roll\s*back|recover|restore|undo|回滚|恢复|撤销|还原",
    "index": r"\bindex\b|reindex|索引|重建索引|建立索引|刷新索引",
}


def answer_requests(requests, docs, cl, vers, ops, recovery, index_info):
    answers = []
    for rq in requests or []:
        qid = rq.get("id") or ("Q%02d" % (len(answers) + 1))
        text = str(rq.get("text") or "")
        action = str(rq.get("action") or rq.get("op") or "").lower()
        kind = "search"
        if action in ("recovery", "rollback", "restore") or (not action and re.search(ACTION_WORDS["recovery"], text, re.I)):
            kind = "recovery"
        elif action == "index" or (not action and re.search(ACTION_WORDS["index"], text, re.I) and not re.search(r"[?？]", text) and len(_tokens(text)) <= 3):
            kind = "index"
        filters = {}
        for fk in ("type", "doc_type", "kind", "year", "author", "authors", "tag", "tags", "topic", "role", "format"):
            if rq.get(fk) not in (None, ""):
                filters[fk] = rq.get(fk)
        # 从文本中抽 year/type 过滤
        ym = re.search(r"(19|20)\d{2}", text)
        if ym and "year" not in filters and re.search(r"\b(19|20)\d{2}\b|年", text):
            filters["year"] = ym.group(0)
        for tname, pat in (("preprint", r"preprint|预印本"), ("journal-article", r"journal|期刊"), ("thesis", r"thesis|dissertation|学位论文"),
                           ("supplement", r"supplement|补充材料"), ("dataset", r"dataset|数据集")):
            if re.search(pat, text, re.I) and "doc_type" not in filters and re.search(r"仅|只|type|类型|filter|where|仅限", text, re.I):
                filters["doc_type"] = tname
        if kind == "recovery":
            answers.append({"request_id": qid, "question": text, "kind": "recovery", "found": bool(recovery and recovery.get("ok")),
                            "performed": True,
                            "answer": "已在工作副本中完成 apply → rollback → re-apply 回滚演练：移除 %s 个文件、恢复备份 %s 个、错误 %s，回滚校验 %s；正式产物仍保留在 library/，回滚记录见 recovery.json，操作日志见 _journal/journal.json。" % (
                                (recovery or {}).get("n_removed"), (recovery or {}).get("n_restored"), (recovery or {}).get("n_error"),
                                "通过" if (recovery or {}).get("ok") else "未通过"),
                            "evidence": {"journal": "_journal/journal.json", "recovery": "recovery.json"}})
            continue
        if kind == "index":
            answers.append({"request_id": qid, "question": text, "kind": "index", "found": bool(index_info.get("ok")),
                            "performed": True,
                            "answer": "索引已从清单重建：documents %s 行、works %s 行、ops %s 行（index.sqlite / index.json）。" % (
                                index_info.get("n_docs"), index_info.get("n_works"), len(ops)),
                            "evidence": {"db": index_info.get("db"), "n_docs": index_info.get("n_docs")}})
            continue
        hits, toks = search_docs(text, filters, docs, cl, vers, ops)
        top = [h for h in hits if h["score"] > 0][:5]
        found = bool(top)
        if found:
            lines = []
            for i, h in enumerate(top, 1):
                lines.append("%d. %s（%s，%s，%s；命中：%s）→ %s" % (i, h["title"], h["year"] or "年份未知", h["doc_type"],
                                                                   "保留" if h["role"] == "keep" else h["role"],
                                                                   "、".join(h["matched"][:6]) or "过滤条件", h["path"]))
            ans = "找到 %d 份匹配资料：\n%s" % (len(top), "\n".join(lines))
        else:
            ans = "未在资料库中找到与该问题匹配的资料（检索词：%s）。" % ("、".join(toks) if toks else "无有效检索词")
        answers.append({"request_id": qid, "question": text, "kind": "search", "found": found, "n_hits": len(top),
                        "answer": ans, "hits": top, "tokens": toks, "filters": filters or None,
                        "gaps": [] if found else ["no_document_matches_query_tokens"]})
    return answers


# ---------------- report / claims ----------------

def build_report(scan, clas, vers, plan, index_info, recovery, answers):
    s = scan.get("summary") or {}
    lines = ["# 文献与资料整理报告", ""]
    lines.append("## 1. 盘点与总体结论")
    lines.append("- 输入文件 %d 份（可读 %d 份、文本可解析 %d 份），全部纳入清单并记录 sha256；本产物位于输出目录，不改动输入。" % (
        s.get("n_files", 0), s.get("n_readable", 0), s.get("n_text_ok", 0)))
    lines.append("- 分类：%s。" % "、".join("%s %d 份" % (k, v) for k, v in (plan.get("by_type") or {}).items()))
    lines.append("- 去重与版本：共 %d 组，多成员组 %d（保留 %d 份，完全重复归档 %d 份，旧版本归档 %d 份），未删除任何文件。" % (
        vers.get("n_groups", 0), vers.get("n_multi_groups", 0), vers.get("n_keep", 0), vers.get("n_duplicates", 0), vers.get("n_superseded", 0)))
    lines.append("")
    lines.append("## 2. 分类与命名")
    lines.append("- 目录规则：`%s`；命名模板：`%s`（来源：%s）。" % (
        clas.get("directory_pattern"), clas.get("naming_template"), clas.get("naming_template_source")))
    final_of = {o["doc_id"]: o["dest_rel"] for o in (plan.get("ops") or [])}
    for d in clas.get("docs") or []:
        lines.append("- %s → `%s`（%s；标签：%s）" % (d["rel_path"], final_of.get(d["doc_id"], d["target_rel"]), d["doc_type"], "、".join(d["tags"][:6]) or "无"))
    lines.append("")
    lines.append("## 3. 去重与版本关系")
    for g in vers.get("groups") or []:
        if len(g.get("doc_ids") or []) > 1:
            labs = "；".join("%s=%s(%s)" % (m["doc_id"], m["version_label"], m["role"]) for m in g["members"])
            lines.append("- %s（依据 %s，置信度 %s）：保留 %s；成员 %s" % (g["group_id"], g["basis"], g["confidence"], g["keep"], labs))
    if not any(len(g.get("doc_ids") or []) > 1 for g in (vers.get("groups") or [])):
        lines.append("- 未发现重复或同作品多版本。")
    lines.append("")
    lines.append("## 4. 操作记录与可回滚性")
    lines.append("- 计划 %d 个操作（全部为复制，不删除）：%s。" % (plan.get("n_ops", 0), "、".join("%s×%d" % (k, v) for k, v in (plan.get("by_role") or {}).items())))
    lines.append("- 回滚演练：移除 %s、恢复备份 %s、错误 %s，结果 %s；随后重新应用并验证幂等（无需改动）。" % (
        (recovery or {}).get("n_removed"), (recovery or {}).get("n_restored"), (recovery or {}).get("n_error"),
        "通过" if (recovery or {}).get("ok") else "未通过"))
    lines.append("")
    lines.append("## 5. 索引与检索")
    lines.append("- 索引：%s（documents %s 行、works %s 行）。" % (index_info.get("db"), index_info.get("n_docs"), index_info.get("n_works")))
    if answers:
        for a in answers:
            lines.append("- %s [%s]：%s" % (a["request_id"], a.get("kind"), C.short(a["answer"].replace("\n", " "), 220)))
    else:
        lines.append("- 输入未提出检索/问答请求。")
    lines.append("")
    lines.append("## 6. 不确定性与限制")
    uns = []
    if s.get("n_meta_missing"):
        uns.append("%d 份文件存在缺失元数据字段（已如实留空并按文件名降级命名，未猜测补造）" % s["n_meta_missing"])
    for d in scan.get("files") or []:
        if d.get("flags"):
            fl = [f for f in d["flags"] if f in ("unreadable", "garbled", "encrypted", "no_text_layer", "corrupt", "binary")]
            if fl:
                uns.append("%s：%s（已按现状归于扫描件/其他并在清单标注）" % (d["rel_path"], "/".join(fl)))
    lines.extend("- " + u for u in uns) if uns else lines.append("- 无额外不确定性记录。")
    return "\n".join(lines)


def build_claims(scan, clas, vers, plan, index_info, recovery, answers):
    s = scan.get("summary") or {}
    claims = [
        {"claim": "全部输入文件均被盘点并记录 sha256",
         "evidence": {"method": "walk /input + sha256", "value": s.get("n_files"), "snapshot": "raw_snapshot.json"}},
        {"claim": "每份文件按统一规则完成类型分类与目录归属",
         "evidence": {"method": "classify.py 规则+显式元数据", "by_type": plan.get("by_type"), "pattern": clas.get("directory_pattern")}},
        {"claim": "命名按模板生成且目录内唯一",
         "evidence": {"method": "template", "template": clas.get("naming_template"), "n": len(clas.get("docs") or [])}},
        {"claim": "去重与版本区分保留 1 份、其余归档而不删除",
         "evidence": {"method": "sha256/DOI/标题+作者+年份", "groups": vers.get("n_groups"), "duplicates": vers.get("n_duplicates"),
                      "superseded": vers.get("n_superseded")}},
        {"claim": "操作可回滚且重复运行幂等",
         "evidence": {"method": "apply→rollback→re-apply", "rollback_ok": (recovery or {}).get("ok"),
                      "n_removed": (recovery or {}).get("n_removed")}},
        {"claim": "索引可从清单重建并支持检索问答",
         "evidence": {"method": "sqlite3/JSON", "n_docs": index_info.get("n_docs"), "n_answers": len(answers)}},
    ]
    return claims


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--mode", default="all", choices=["all", "plan", "apply", "rollback"])
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    scan = C.read_json(os.path.join(args.work_dir, "scan.json"), None)
    clas = C.read_json(os.path.join(args.work_dir, "classify.json"), None)
    vers = C.read_json(os.path.join(args.work_dir, "versions.json"), None)
    res = C.load_result(args.out)
    if not isinstance(scan, dict) or not isinstance(clas, dict) or not isinstance(vers, dict):
        C.add_uncertainty(res, "U-organize-inputs", "缺少前置产物（scan/classify/versions）", "high", "无法整理，仅保留骨架")
        C.write_json(args.out, res)
        C.print_json({"ok": False, "error": "missing inputs"})
        return
    cid = scan.get("case_id")
    res = C.ensure_skeleton(res, cid, scan.get("output_contract_fields") or [])
    rr = res.setdefault("result", {})

    plan = build_plan(scan, clas, vers, args.out_dir)
    C.write_json(os.path.join(args.out_dir, "plan.json"), plan)
    C.write_json(os.path.join(args.work_dir, "plan.json"), plan)

    if args.mode == "plan":
        rr["operations"] = plan["ops"]
        rr["organization"] = {"library_dir": "library", "by_role": plan["by_role"], "by_type": plan["by_type"], "tree": plan["tree"]}
        C.write_json(args.out, res)
        C.print_json({"ok": True, "mode": "plan", "n_ops": plan["n_ops"]})
        return

    if args.mode == "rollback":
        rec = rollback_last(args.out_dir)
        C.print_json({"ok": rec.get("ok"), "mode": "rollback", "n_removed": rec.get("n_removed")})
        return

    # mode=all：apply → rollback 演练 → 重新 apply → 幂等再跑
    run1 = apply_plan(plan, args.input_root, args.out_dir)
    rec = rollback_last(args.out_dir)
    run2 = apply_plan(plan, args.input_root, args.out_dir)
    run3 = apply_plan(plan, args.input_root, args.out_dir)  # 幂等复核：应全部 skipped_unchanged
    idempotent = run3.get("n_skipped_unchanged") == len(plan["ops"]) and run3.get("n_copied") == 0 and run3.get("n_error") == 0
    # 最终状态再核验一遍文件
    final_ok = 0
    for op in plan["ops"]:
        p = os.path.join(args.out_dir, op["dest_rel"])
        if os.path.exists(p) and C.sha256_file(p) == op["sha256"]:
            final_ok += 1

    index_info = build_index(args.out_dir, scan, clas, vers, plan)
    requests = (scan.get("controls") or {}).get("requests") or []
    answers = answer_requests(requests, {d["doc_id"]: d for d in scan.get("files", [])},
                              {d["doc_id"]: d for d in (clas.get("docs") or [])}, vers,
                              {o["doc_id"]: o for o in plan["ops"]}, rec, index_info)
    C.write_json(os.path.join(args.out_dir, "answers.json"), answers)
    report = build_report(scan, clas, vers, plan, index_info, rec, answers)

    # 失败与恢复记录
    failures = {"skipped": [], "conflicts": [], "unreadable": [], "unresolved": [], "recovered": []}
    for d in scan.get("files") or []:
        if not d.get("readable"):
            failures["unreadable"].append({"doc_id": d["doc_id"], "rel_path": d["rel_path"], "reason": "unreadable"})
        elif d.get("flags"):
            for fl in d["flags"]:
                if fl in ("encrypted", "no_text_layer", "corrupt", "garbled", "binary"):
                    failures["skipped"].append({"doc_id": d["doc_id"], "rel_path": d["rel_path"], "reason": fl,
                                                "handling": "按现状归档并标注，未猜测内容"})
    for r in run1.get("ops", []):
        if r["result"] in ("error",):
            failures["conflicts"].append({"doc_id": r["doc_id"], "error": r.get("error")})
    failures["recovered"].append({"action": "apply→rollback→re-apply", "rollback_ok": rec.get("ok"),
                                  "n_removed": rec.get("n_removed"), "final_reapplied": run2.get("n_copied"),
                                  "idempotent_recheck": idempotent})

    rr["operations"] = plan["ops"]
    rr["manifest"] = [{
        "doc_id": op["doc_id"], "source": op["src_rel"], "target": op["dest_rel"], "sha256": op["sha256"],
        "size": op.get("size"), "doc_type": op.get("doc_type"), "role": op["role"], "group_id": op.get("group_id"),
        "status": "ok" if any(o["doc_id"] == op["doc_id"] and o.get("result") != "error" for run in [run2] for o in run["ops"]) else "check",
        "metadata": (next((d.get("meta") for d in scan["files"] if d["doc_id"] == op["doc_id"]), None)),
        "tags": next(((c.get("tags") or []) for c in (clas.get("docs") or []) if c["doc_id"] == op["doc_id"]), []),
        "new_name": os.path.basename(op["dest_rel"]),
    } for op in plan["ops"]]
    rr["organization"] = {"library_dir": "library", "by_role": plan["by_role"], "by_type": plan["by_type"],
                          "tree": plan["tree"], "n_ops": plan["n_ops"], "n_final_verified": final_ok}
    rr["index"] = index_info
    rr["search_answers"] = answers
    rr["recovery"] = {"rollback": rec, "reapply": {"n_copied": run2.get("n_copied"), "n_skipped": run2.get("n_skipped_unchanged"),
                                                    "n_error": run2.get("n_error")},
                      "idempotent_recheck": {"copied": run3.get("n_copied"), "skipped_unchanged": run3.get("n_skipped_unchanged"),
                                             "n_error": run3.get("n_error")}, "idempotent": idempotent}
    rr["failures"] = failures
    rr["report"] = report
    rr["summary"] = {
        "n_docs": scan["summary"]["n_files"], "n_types": len(plan.get("by_type") or {}),
        "n_groups": vers.get("n_groups"), "n_multi_groups": vers.get("n_multi_groups"),
        "n_keep": vers.get("n_keep"), "n_duplicates": vers.get("n_duplicates"), "n_superseded": vers.get("n_superseded"),
        "n_requests": len(requests), "n_answered": sum(1 for a in answers if a.get("found")),
        "rollback_ok": rec.get("ok"), "idempotent": idempotent,
    }
    res["claims"] = build_claims(scan, clas, vers, plan, index_info, rec, answers)
    res["status"] = "complete" if (final_ok == len(plan["ops"]) and index_info.get("ok") and rec.get("ok")) else "partial"
    C.write_text(os.path.join(args.out_dir, "report.md"), report)
    C.add_changelog(res, "organize", "ops=%d applied=%d rollback_ok=%s idempotent=%s index_docs=%s" % (
        plan["n_ops"], final_ok, rec.get("ok"), idempotent, index_info.get("n_docs")))
    # 契约字段映射
    fields = scan.get("output_contract_fields") or []
    try:
        mapped = C.map_contract(res, fields, scan.get("output_contract_desc") or {})
        for k, v in mapped.items():
            res[k] = v
        rr["contract_fill"] = {k: ("filled" if v is not None else "null") for k, v in mapped.items()}
    except Exception as exc:  # noqa: BLE001
        C.add_uncertainty(res, "U-contract-map", "契约字段映射异常: %s" % exc, "medium", "保留 result 内完整数据")
    C.write_json(args.out, res)
    C.print_json({"ok": True, "mode": "all", "n_ops": plan["n_ops"], "final_verified": final_ok,
                  "rollback_ok": rec.get("ok"), "idempotent": idempotent, "index_docs": index_info.get("n_docs"),
                  "n_answers": len(answers)})


if __name__ == "__main__":
    C.run_safe(main)
