#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""versions.py — Step 2：去重与版本关系（sha256 / DOI / 标题+作者+年份 / 别名）。

输出 /app/work/versions.json；同内容多份 → exact_duplicate；同作品不同版本 → superseded_version；
每组保留 1 份（keep），其余进归档（绝不删除）。依据写入 reasons + evidence。
退出码恒 0。
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

KEEP_SIGNALS = [r"保留", r"以此为准", r"\bkeep\b", r"\bofficial\b", r"正式版", r"最终版", r"定稿", r"\bfinal\b",
                r"\bcurrent\b", r"最新版", r"以本(?:文|版|文件)为准", r"use\s+this"]
DEMOTE_SIGNALS = [r"superseded", r"被替代", r"已废弃", r"废弃", r"作废", r"旧版", r"\bold\b", r"deprecated", r"早期版本",
                  r"归档", r"\barchive[ds]?\b", r"不要用", r"replaced\s+by", r"preliminary", r"草稿", r"\bdraft\b"]
STAGE_WORDS = [
    # (regex, label, rank)
    (r"\bpublished\b|\bversion of record\b|\bvor\b|正式版|见刊|已发表|出版版|出版社版", "published", 4.0),
    (r"\bcamera[-\s]?ready\b|\bfinal\b|终稿|定稿|最终版", "camera-ready", 3.8),
    (r"\bconference\b|proceedings|会议版", "conference", 3.5),
    (r"\baccepted\b|\bin\s+press\b|录用|接收", "accepted", 3.2),
    (r"\brevis(?:ed|ion)\b|修订|修改版", "revised", 2.6),
    (r"\bpreprint\b|预印本|arxiv|biorxiv|medrxiv|ssrn|working\s+paper|\bmanuscript\b|手稿", "preprint", 1.5),
    (r"\bdraft\b|草稿|初稿", "draft", 1.0),
]
VER_NUM_RE = re.compile(r"(?:v\s*|version\s*|rev\.?\s*|r)(\d+(?:\.\d+)?)|第\s*([0-9一二三四五六七八九十]+)\s*版", re.I)
COPY_NAME_RE = re.compile(r"\(\s*\d+\s*\)|副本|复件|拷贝|\bcopy\b|_copy\b|下载副本|重复下载", re.I)


def _union_find():
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    return find, union


def _meta_val(doc, k):
    m = (doc.get("meta") or {}).get(k)
    if isinstance(m, dict):
        v = m.get("value")
        return "" if v is None else str(v)
    return ""


def _ver_num(doc):
    text = " ".join([doc.get("name") or "", _meta_val(doc, "version"), _meta_val(doc, "version_note")])
    m = VER_NUM_RE.search(text)
    if not m:
        return None
    tok = m.group(1) or m.group(2)
    try:
        if tok and tok.isdigit():
            return float(tok)
        if tok:
            zh = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
            return float(zh.get(tok, 0)) or None
        return float(m.group(1))
    except Exception:
        return None


def version_label(doc, doc_type):
    """版本/阶段标签：从版本说明、文件名与类型词推断。"""
    blob = " ".join([doc.get("name") or "", _meta_val(doc, "version"), _meta_val(doc, "version_note"),
                     _meta_val(doc, "type"), str((doc.get("meta") or {}).get("title", {}).get("value") or "")]).lower()
    n = _ver_num(doc)
    for pat, label, _rank in STAGE_WORDS:
        if re.search(pat, blob, re.I):
            if n and label in ("preprint", "revised", "draft"):
                return "v%g %s" % (n, label)
            return label
    base = {"journal-article": "published", "conference-paper": "conference", "preprint": "preprint",
            "thesis": "thesis", "supplement": "supplement", "dataset": "dataset", "report": "report"}.get(doc_type)
    if n and base:
        return "v%g %s" % (n, base)
    return base or "unknown"


def score_doc(doc, doc_type, label):
    score = 0.0
    reasons = []
    for pat, lab, rank in STAGE_WORDS:
        if re.search(pat, " ".join([doc.get("name") or "", _meta_val(doc, "version"), _meta_val(doc, "version_note")]).lower(), re.I):
            if rank > 0 and (lab in (label or "") or (lab == "published" and doc_type == "journal-article") or (lab == "preprint" and doc_type == "preprint")):
                score += rank
                reasons.append({"rule": "stage:" + lab, "delta": rank})
                break
    if not reasons:
        base_rank = {"journal-article": 4.0, "conference-paper": 3.5, "thesis": 3.0}.get(doc_type, 0.5)
        score += base_rank
        reasons.append({"rule": "type:" + doc_type, "delta": base_rank})
    note = (_meta_val(doc, "version_note") + " " + _meta_val(doc, "notes")).lower()
    for pat in KEEP_SIGNALS:
        if note and re.search(pat, note, re.I):
            score += 3.0
            reasons.append({"rule": "admin_keep_note", "pattern": pat, "delta": 3.0})
            break
    for pat in DEMOTE_SIGNALS:
        if note and re.search(pat, note, re.I):
            score -= 3.0
            reasons.append({"rule": "admin_demote_note", "pattern": pat, "delta": -3.0})
            break
    n = _ver_num(doc)
    if n:
        score += min(0.3 * n, 1.5)
        reasons.append({"rule": "version_number", "value": n, "delta": min(0.3 * n, 1.5)})
    # 文件名像重复下载副本（如 "xxx (1).md"、"xxx_副本"）→ 降权，避免同内容时误选副本为 keep
    if COPY_NAME_RE.search(doc.get("name") or ""):
        score -= 0.5
        reasons.append({"rule": "copy_name_penalty", "delta": -0.5})
    # 元数据完整度微加分（有 DOI/期刊/作者）
    m = doc.get("meta") or {}
    for f in ("doi", "journal", "authors"):
        if f in m and (m[f] or {}).get("value"):
            score += 0.15
            reasons.append({"rule": "meta:" + f, "delta": 0.15})
    return round(score, 3), reasons


def norm_title_keys(doc):
    m = doc.get("meta") or {}
    keys = set()
    t = (m.get("title") or {}).get("value")
    if t:
        k = C.norm_key(t)
        if len(k) >= 8:
            keys.add(k)
    for a in doc.get("aliases") or []:
        k = C.norm_key(a)
        if len(k) >= 8:
            keys.add(k)
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--out", default="/app/output/result.json")
    args = ap.parse_args()
    scan = C.read_json(os.path.join(args.work_dir, "scan.json"), None) or {}
    clas = C.read_json(os.path.join(args.work_dir, "classify.json"), None) or {}
    res = C.load_result(args.out)
    if not scan.get("files"):
        C.add_uncertainty(res, "U-versions-noscan", "scan.json 缺失，跳过去重与版本分析", "high", "后续按单文档处理")
        C.write_json(args.out, res)
        C.print_json({"ok": False, "error": "no scan"})
        return
    docs = {d["doc_id"]: d for d in scan.get("files", [])}
    cl = {d["doc_id"]: d for d in (clas.get("docs") or [])}
    find, union = _union_find()
    edge_reasons = []

    # 1) sha256 完全相同
    by_sha = {}
    for did, d in docs.items():
        if d.get("sha256"):
            by_sha.setdefault(d["sha256"], []).append(did)
    for sha, ids in by_sha.items():
        for x in ids[1:]:
            union(ids[0], x)
            edge_reasons.append({"pair": sorted([ids[0], x]), "basis": "sha256", "confidence": "high",
                                 "detail": "sha256 相同（%s…）" % sha[:12]})

    # 2) DOI 相同（仅非 erratum/supplement）
    by_doi = {}
    for did, d in docs.items():
        dt = (cl.get(did) or {}).get("doc_type")
        if dt in ("erratum", "supplement"):
            continue
        doi = C.norm_doi(_meta_val(d, "doi")) or C.norm_doi((d.get("text") or "")[:20000])
        if doi:
            by_doi.setdefault(doi, []).append(did)
    for doi, ids in by_doi.items():
        if len(ids) > 1:
            for x in ids[1:]:
                union(ids[0], x)
            edge_reasons.append({"pair": ids, "basis": "doi", "confidence": "high", "detail": "DOI 相同: %s" % doi})

    # 3) 标题（含别名）+ 第一作者姓 + 年份（±1）
    groups_t = []
    for did, d in docs.items():
        dt = (cl.get(did) or {}).get("doc_type")
        if dt in ("erratum", "supplement"):
            continue
        keys = norm_title_keys(d)
        if not keys:
            continue
        authors = _meta_val(d, "authors")
        surname = C.norm_key(C.first_author_surname(authors)) if authors else ""
        year = (d.get("meta") or {}).get("year", {}).get("value") if isinstance((d.get("meta") or {}).get("year"), dict) else None
        groups_t.append((did, keys, surname, year))
    for i in range(len(groups_t)):
        for j in range(i + 1, len(groups_t)):
            a, ka, sa, ya = groups_t[i]
            b, kb, sb, yb = groups_t[j]
            common_k = ka & kb
            if not common_k:
                continue
            author_ok = (not sa) or (not sb) or sa == sb
            year_ok = (ya is None) or (yb is None) or abs(int(ya) - int(yb)) <= 1
            if author_ok and year_ok:
                union(a, b)
                conf = "medium" if (sa and sb and ya and yb) else "low"
                edge_reasons.append({"pair": [a, b], "basis": "title-author-year", "confidence": conf,
                                     "detail": "标题键相同: %s…（作者%s 年份%s）" % (sorted(common_k)[0][:24], "一致" if sa == sb else "未知/不同", "一致" if year_ok else "不同")})

    # 4) 别名显式指向别人的标题
    title_index = {}
    for did, d in docs.items():
        for k in norm_title_keys(d):
            title_index.setdefault(k, set()).add(did)
    for did, d in docs.items():
        for a in d.get("aliases") or []:
            k = C.norm_key(a)
            if k in title_index:
                for other in title_index[k]:
                    if other != did:
                        union(did, other)
                        edge_reasons.append({"pair": [did, other], "basis": "alias", "confidence": "medium",
                                             "detail": "别名匹配: %s" % C.short(a, 60)})

    # 组装组
    comp = {}
    for did in docs:
        comp.setdefault(find(did), []).append(did)
    groups = []
    doc_role = {}
    gi = 0
    for root, ids in comp.items():
        ids = sorted(ids)
        gi += 1
        gid = "G%02d" % gi
        if len(ids) == 1:
            did = ids[0]
            groups.append({"group_id": gid, "basis": "single", "confidence": "high", "doc_ids": ids, "keep": did,
                           "members": [{"doc_id": did, "role": "keep", "version_label": version_label(docs[did], (cl.get(did) or {}).get("doc_type") or "other"),
                                        "score": None, "reasons": [{"rule": "single_member"}]}],
                           "aliases": docs[did].get("aliases") or [], "relations": []})
            doc_role[did] = {"group_id": gid, "role": "keep", "keep": did, "version_label": version_label(docs[did], (cl.get(did) or {}).get("doc_type") or "other")}
            continue
        # 多成员：选 keep
        scored = []
        for did in ids:
            d = docs[did]
            dt = (cl.get(did) or {}).get("doc_type") or "other"
            lab = version_label(d, dt)
            sc, rs = score_doc(d, dt, lab)
            # mtime 微权重（新者优先），仅作 tie-break
            mt = d.get("mtime") or ""
            scored.append((sc, mt, did, lab, rs))
        scored.sort(key=lambda x: x[2])
        # 最高分优先；同分取 mtime 最新；再同则取 doc_id 最小（确定性）
        best_score = max(x[0] for x in scored)
        top = [x for x in scored if x[0] == best_score]
        top.sort(key=lambda x: x[2])
        top.sort(key=lambda x: x[1] or "", reverse=True)
        keep_did, keep_lab, keep_rs = top[0][2], top[0][3], top[0][4]
        members = []
        relations = []
        for sc, mt, did, lab, rs in scored:
            if did == keep_did:
                role = "keep"
            elif docs[did].get("sha256") == docs[keep_did].get("sha256"):
                role = "exact_duplicate"
            else:
                role = "superseded_version"
            members.append({"doc_id": did, "role": role, "version_label": lab, "score": sc, "reasons": rs,
                            "sha256_same_as_keep": docs[did].get("sha256") == docs[keep_did].get("sha256"),
                            "mtime": mt})
            doc_role[did] = {"group_id": gid, "role": role, "keep": keep_did, "version_label": lab}
            if role != "keep":
                relations.append({"from": did, "to": keep_did, "relation": "same_content" if role == "exact_duplicate" else "superseded_by",
                                  "detail": "与保留件 sha256 相同" if role == "exact_duplicate" else "版本阶段 %s → %s，保留 %s" % (lab, keep_lab, keep_lab)})
        # 组 basis：取该组边的最高置信度依据
        bases = [e for e in edge_reasons if set(e["pair"]) <= set(ids)]
        kinds = []
        for e in bases:
            if e["basis"] not in kinds:
                kinds.append(e["basis"])
        if not kinds:
            kinds = ["title-author-year"]
        # 依据按确定性排序展示，多依据用 + 连接
        order = ["sha256", "doi", "title-author-year", "alias"]
        kinds = sorted(kinds, key=lambda k: order.index(k) if k in order else 99)
        basis = "+".join(kinds)
        if any(k in ("sha256", "doi") for k in kinds):
            conf = "high" if not any(e["confidence"] == "low" for e in bases) else "medium"
        elif "alias" in kinds:
            conf = "medium"
        else:
            conf = "medium" if not any(e["confidence"] == "low" for e in bases) else "low"
        groups.append({"group_id": gid, "basis": basis, "confidence": conf, "doc_ids": ids, "keep": keep_did,
                       "keep_version_label": keep_lab, "members": members, "relations": relations,
                       "aliases": sorted({a for did in ids for a in (docs[did].get("aliases") or [])}),
                       "edges": bases})

    out = {"case_id": scan.get("case_id"), "generated_at": C.now_iso(), "groups": groups, "doc_role": doc_role,
           "n_groups": len(groups),
           "n_multi_groups": sum(1 for g in groups if len(g["doc_ids"]) > 1),
           "n_duplicates": sum(1 for r in doc_role.values() if r["role"] == "exact_duplicate"),
           "n_superseded": sum(1 for r in doc_role.values() if r["role"] == "superseded_version"),
           "n_keep": sum(1 for r in doc_role.values() if r["role"] == "keep")}
    C.write_json(os.path.join(args.work_dir, "versions.json"), out)

    res = C.ensure_skeleton(res, scan.get("case_id"), scan.get("output_contract_fields") or [])
    rr = res.setdefault("result", {})
    rr["version_groups"] = groups
    rr["dedup_summary"] = {"n_groups": out["n_groups"], "n_multi_groups": out["n_multi_groups"],
                           "n_keep": out["n_keep"], "n_duplicates": out["n_duplicates"], "n_superseded": out["n_superseded"]}
    for g in groups:
        if g["confidence"] == "low":
            C.add_uncertainty(res, "U-versions-%s" % g["group_id"],
                              "组 %s 仅凭标题关键词/别名归并（作者或年份缺失），置信度低，需人工复核" % g["group_id"], "medium",
                              "保留 1 份，其余入归档而非删除，可恢复")
    C.add_changelog(res, "versions", "groups=%d multi=%d dup=%d superseded=%d" % (out["n_groups"], out["n_multi_groups"], out["n_duplicates"], out["n_superseded"]))
    C.write_json(args.out, res)
    C.print_json({"ok": True, "n_groups": out["n_groups"], "multi": out["n_multi_groups"], "duplicates": out["n_duplicates"],
                  "superseded": out["n_superseded"]})


if __name__ == "__main__":
    C.run_safe(main)
