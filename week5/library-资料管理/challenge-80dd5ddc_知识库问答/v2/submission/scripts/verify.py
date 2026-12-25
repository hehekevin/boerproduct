#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — Step 4：独立机检（不引用 qa.py 内部函数），写 verify.json。

逐项复核：契约字段、文件守恒、知识库指纹、引文逐字性与字符区间、行号/段落号、
来源 sha256、引文—回答—请求一致性、弃答诚实性、数值冲突、版本处置、检索命中真实性、
报告计数与引文落盘、元数据绑定、只读快照、不可读登记。

任何检查失败：把 result.status 降为 partial，登记 U-verify-fail；退出码恒 0（判据看 verify.json）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C  # noqa: E402

SKIP_INPUT = {"case.json", "task.md", "challenge.json", "challenge_api.json", ".ds_store", "thumbs.db"}
NUM_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?")
STATS_RE = re.compile(r"统计：文档 (\d+) 份｜可检索 (\d+) 份｜段落单元 (\d+) 个｜请求 (\d+) 条（已回答 (\d+)、证据不足 (\d+)、证据冲突 (\d+)）｜引文 (\d+) 条")
VALID_STATUS = ("answered", "insufficient_evidence", "conflict")


def _read_text_file(path):
    if not path or not os.path.isfile(path):
        return None
    raw = open(path, "rb").read()
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("latin-1", errors="replace")


def _reconstruct_text(kb, doc_id):
    d = (kb.get("docs") or {}).get(doc_id) or {}
    n = int(d.get("n_chars") or 0)
    if n <= 0:
        return ""
    buf = ["\n"] * n
    for u in kb.get("units") or []:
        if u.get("doc_id") != doc_id:
            continue
        a, b = int(u["char_start"]), int(u["char_end"])
        t = u["text"]
        for i, ch in enumerate(t):
            if a + i < n:
                buf[a + i] = ch
    return "".join(buf)


def _walk_inputs(root):
    out = {}
    root = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(filenames):
            if fn.lower() in SKIP_INPUT:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace("\\", "/")
            h = hashlib.sha256()
            with open(full, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 16), b""):
                    h.update(chunk)
            out[rel] = {"sha256": h.hexdigest(), "size": os.path.getsize(full)}
    return out


def _kb_rehash(units):
    h = hashlib.sha256()
    for u in units:
        h.update(("%s|%s|%d|%d|" % (u["unit_id"], u["doc_id"], u["char_start"], u["char_end"])).encode("utf-8"))
        h.update(hashlib.sha256(u["text"].encode("utf-8")).hexdigest().encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


class Ctx:
    def __init__(self, args):
        self.args = args
        self.root = os.path.abspath(args.input_root)
        self.res = C.load_result(args.result)
        self.case = C.read_json(args.case, {}) or {}
        self.scan = C.read_json(os.path.join(args.work_dir, "scan.json"), {}) or {}
        self.vers = C.read_json(os.path.join(args.work_dir, "versions.json"), {}) or {}
        self.kb = C.read_json(os.path.join(args.work_dir, "kb.json"), {}) or {}
        self.kbidx = C.read_json(os.path.join(args.out_dir, "kb_index.json"), {}) or {}
        self.answers = C.read_json(os.path.join(args.out_dir, "answers.json"), None)
        self.raw = C.read_json(os.path.join(args.out_dir, "raw_snapshot.json"), {}) or {}
        self.rr = self.res.get("result") if isinstance(self.res.get("result"), dict) else {}
        self.claims = self.res.get("claims") if isinstance(self.res.get("claims"), list) else []
        self.answers_res = self.rr.get("answers") if isinstance(self.rr.get("answers"), list) else []
        self.manifest = self.rr.get("manifest") if isinstance(self.rr.get("manifest"), list) else []
        self.mf = {m.get("doc_id"): m for m in self.manifest if isinstance(m, dict)}
        self.unit_by_id = {u["unit_id"]: u for u in (self.kb.get("units") or [])}
        self.kb_docs = self.kb.get("docs") or {}
        self.report_path = os.path.join(self.args.out_dir, "report.md")
        self.report_md = _read_text_file(self.report_path) or ""
        self._texts = {}
        self.requests = ((self.scan.get("controls") or {}).get("requests")) or []
        self.retr_cfg = self.rr.get("retrieval") if isinstance(self.rr.get("retrieval"), dict) else {}
        self.min_wcov = float(self.retr_cfg.get("min_wcov") or 0.55)
        self.min_wcov_list = float(self.retr_cfg.get("min_wcov_list") or 0.60)
        self.min_wcov_second = float(self.retr_cfg.get("min_wcov_second") or 0.50)

    def doc_text(self, doc_id):
        if doc_id in self._texts:
            return self._texts[doc_id]
        d = self.kb_docs.get(doc_id) or self.mf.get(doc_id) or {}
        rel = d.get("rel_path") or ""
        txt = None
        if rel:
            raw = _read_text_file(os.path.join(self.root, rel))
            if raw is not None and "\ufffd" not in raw[:200]:
                txt = raw
        if txt is None:
            txt = _reconstruct_text(self.kb, doc_id)
        self._texts[doc_id] = txt or ""
        return self._texts[doc_id]

    def source_sha(self, doc_id):
        d = self.kb_docs.get(doc_id) or self.mf.get(doc_id) or {}
        rel = d.get("rel_path") or ""
        p = os.path.join(self.root, rel) if rel else ""
        if p and os.path.isfile(p):
            return C.sha256_file(p)
        return None


CHECKS = []


def check(cid, name):
    def deco(fn):
        CHECKS.append((cid, name, fn))
        return fn
    return deco


# ---------------- checks ----------------

@check("V01", "契约字段齐全非空")
def v01(x):
    probs = []
    fields = x.res.get("output_contract_fields") or C.contract_fields(x.case)
    for fl in fields:
        v = x.res.get(fl)
        if v is None:
            probs.append("字段 %s 为 null" % fl)
        elif isinstance(v, (list, dict, str)) and len(v) == 0:
            probs.append("字段 %s 为空" % fl)
    cid = x.res.get("case_id")
    want = C.case_id_of(x.case, "") if x.case else ""
    if not cid:
        probs.append("case_id 为空")
    elif want and cid != want:
        probs.append("case_id=%s 与 case.json=%s 不一致" % (cid, want))
    return probs


@check("V02", "状态与结构完整")
def v02(x):
    probs = []
    if x.res.get("status") not in ("complete", "partial"):
        probs.append("status=%r 非法" % (x.res.get("status"),))
    for k in ("answers", "citations", "gaps", "knowledge_base", "manifest", "version_groups", "operations", "failures", "report"):
        if k not in x.rr or x.rr.get(k) is None:
            probs.append("result.%s 缺失" % k)
    for k in ("claims", "uncertainties", "changelog"):
        if not isinstance(x.res.get(k), list):
            probs.append("%s 不是列表" % k)
    if not x.res.get("claims"):
        probs.append("claims 为空")
    if not x.answers_res:
        probs.append("answers 为空")
    if x.answers_res and x.answers is not None and x.answers != x.answers_res:
        probs.append("answers.json 与 result.answers 不一致")
    return probs


@check("V03", "输入文件守恒（独立重遍历比 sha256）")
def v03(x):
    probs = []
    disk = _walk_inputs(x.root)
    seen = {}
    for m in x.manifest:
        rel = m.get("rel_path")
        if rel in seen:
            probs.append("manifest 重复登记 %s" % rel)
        seen[rel] = m
    for rel, info in sorted(disk.items()):
        m = seen.get(rel)
        if not m:
            probs.append("磁盘文件未进 manifest: %s" % rel)
            continue
        if m.get("sha256") != info["sha256"]:
            probs.append("sha256 不符 %s: manifest=%s disk=%s" % (rel, str(m.get("sha256"))[:12], info["sha256"][:12]))
        if m.get("size") is not None and int(m["size"]) != info["size"]:
            probs.append("size 不符 %s" % rel)
    for rel in seen:
        if rel not in disk:
            probs.append("manifest 登记了不存在的文件: %s" % rel)
    if len(x.manifest) != len(disk):
        probs.append("manifest 数 %d ≠ 磁盘文件数 %d" % (len(x.manifest), len(disk)))
    return probs


@check("V04", "知识库索引指纹一致")
def v04(x):
    probs = []
    kb = x.kb
    units = kb.get("units") or []
    if not units:
        return ["kb.json 无 units"]
    rehash = _kb_rehash(units)
    if kb.get("sha256") != rehash:
        probs.append("kb.sha256 重算不符: %s ≠ %s" % (str(kb.get("sha256"))[:12], rehash[:12]))
    idx = x.kbidx
    if idx.get("sha256") != kb.get("sha256"):
        probs.append("kb_index.sha256 ≠ kb.sha256")
    for k in ("n_docs", "n_units", "n_docs_readable"):
        if idx.get(k) != kb.get(k):
            probs.append("kb_index.%s=%r ≠ kb.%s=%r" % (k, idx.get(k), k, kb.get(k)))
    if len(idx.get("units_digest") or []) != len(units):
        probs.append("kb_index.units_digest 数 ≠ units 数")
    if len(idx.get("docs") or []) != len(x.manifest):
        probs.append("kb_index.docs 数 ≠ manifest 数")
    kb_sum = x.rr.get("knowledge_base") or {}
    if kb_sum.get("sha256") != kb.get("sha256"):
        probs.append("result.knowledge_base.sha256 ≠ kb.sha256")
    if kb_sum.get("n_units") != len(units):
        probs.append("result.knowledge_base.n_units ≠ len(units)")
    n_read = sum(1 for d in (kb.get("docs") or {}).values() if int(d.get("n_units") or 0) > 0)
    if kb.get("n_docs_readable") != n_read:
        probs.append("n_docs_readable=%r ≠ 实际可读 %d" % (kb.get("n_docs_readable"), n_read))
    return probs


@check("V05", "引文逐字性与来源 sha256")
def v05(x):
    probs = []
    if not x.claims:
        return ["无 claims 可检"]
    for c in x.claims:
        cid = c.get("claim_id") or "?"
        did = c.get("doc_id")
        q = c.get("quote")
        if not isinstance(q, str) or len(q.strip()) < 8:
            probs.append("%s quote 过短/为空" % cid)
            continue
        if did not in x.kb_docs:
            probs.append("%s doc_id %s 不在知识库" % (cid, did))
            continue
        sha_now = x.source_sha(did)
        if sha_now is None:
            probs.append("%s 源文件不可读 %s" % (cid, did))
        elif sha_now != c.get("sha256"):
            probs.append("%s sha256 与源文件不符 (%s)" % (cid, did))
        txt = x.doc_text(did)
        if q not in txt:
            probs.append("%s 引文不是源文本逐字子串 (%s)" % (cid, did))
            continue
        loc = c.get("locator") or {}
        cs, ce = loc.get("char_start"), loc.get("char_end")
        if not isinstance(cs, int) or not isinstance(ce, int) or not (0 <= cs < ce <= len(txt)):
            probs.append("%s 字符区间非法: %r-%r (len=%d)" % (cid, cs, ce, len(txt)))
            continue
        if txt[cs:ce] != q:
            probs.append("%s 字符区间切片 ≠ quote (%s:%d-%d)" % (cid, did, cs, ce))
    return probs


@check("V06", "定位坐标（段落号/行号/单元边界）")
def v06(x):
    probs = []
    for c in x.claims:
        cid = c.get("claim_id") or "?"
        did = c.get("doc_id")
        loc = c.get("locator") or {}
        uid = loc.get("unit_id")
        u = x.unit_by_id.get(uid)
        if not u:
            probs.append("%s unit_id %r 不存在" % (cid, uid))
            continue
        if u.get("doc_id") != did:
            probs.append("%s 单元 %s 属于 %s 而非 %s" % (cid, uid, u.get("doc_id"), did))
        if loc.get("para_no") != u.get("para_no"):
            probs.append("%s para_no=%r ≠ unit.para_no=%r" % (cid, loc.get("para_no"), u.get("para_no")))
        q = c.get("quote") or ""
        if q not in u.get("text", ""):
            probs.append("%s quote 不在单元 %s 文本内" % (cid, uid))
        cs, ce = loc.get("char_start"), loc.get("char_end")
        if isinstance(cs, int) and isinstance(ce, int):
            if cs < u["char_start"] or ce > u["char_end"]:
                probs.append("%s 字符区间 [%d,%d) 超出单元 [%d,%d)" % (cid, cs, ce, u["char_start"], u["char_end"]))
        txt = x.doc_text(did)
        if txt and isinstance(cs, int) and isinstance(ce, int) and 0 <= cs < ce <= len(txt):
            want_l1 = txt.count("\n", 0, cs) + 1
            want_l2 = txt.count("\n", 0, max(cs, ce - 1)) + 1
            if loc.get("line_start") != want_l1:
                probs.append("%s line_start=%r ≠ 实际 %d" % (cid, loc.get("line_start"), want_l1))
            if loc.get("line_end") != want_l2:
                probs.append("%s line_end=%r ≠ 实际 %d" % (cid, loc.get("line_end"), want_l2))
            if loc.get("line_start", 0) > loc.get("line_end", 0):
                probs.append("%s 行号倒挂" % cid)
    return probs


@check("V07", "引文—回答—引用清单一致")
def v07(x):
    probs = []
    ans_by_id = {a.get("answer_id"): a for a in x.answers_res if isinstance(a, dict)}
    claims_by_id = {c.get("claim_id"): c for c in x.claims}
    if len(claims_by_id) != len(x.claims):
        probs.append("claim_id 重复")
    cits = x.rr.get("citations") if isinstance(x.rr.get("citations"), list) else []
    cit_by = {c.get("claim_id"): c for c in cits}
    if len(cit_by) != len(claims_by_id):
        probs.append("citations 数 %d ≠ claims 数 %d" % (len(cit_by), len(claims_by_id)))
    for c in x.claims:
        cid = c.get("claim_id")
        aid = c.get("answer_id")
        a = ans_by_id.get(aid)
        if not a:
            probs.append("%s 指向不存在的 answer %r" % (cid, aid))
            continue
        if cid not in [c2.get("claim_id") for c2 in (a.get("claims") or [])]:
            probs.append("%s 未出现在 answer %s 的 claims 中" % (cid, aid))
        if cid not in [c3.get("claim_id") for c3 in (a.get("citations") or [])]:
            probs.append("%s 未出现在 answer %s 的 citations 中" % (cid, aid))
        cc = cit_by.get(cid)
        if not cc:
            probs.append("citations 缺 %s" % cid)
        else:
            for k in ("doc_id", "sha256", "quote", "source_rel"):
                if cc.get(k) != c.get(k):
                    probs.append("citations[%s].%s 与 claim 不一致" % (cid, k))
        mt = c.get("matched_terms") or []
        if not mt:
            probs.append("%s matched_terms 为空" % cid)
        ql = (c.get("quote") or "").lower()
        for t in mt:
            if str(t).lower() not in ql:
                probs.append("%s matched_term %r 未出现在引文中" % (cid, t))
    for a in x.answers_res:
        for ct in a.get("citations") or []:
            if ct.get("claim_id") not in claims_by_id:
                probs.append("answer %s 引用了不存在的 %r" % (a.get("answer_id"), ct.get("claim_id")))
        if len(a.get("citations") or []) != len(a.get("claims") or []):
            probs.append("answer %s citations 数 ≠ claims 数" % a.get("answer_id"))
    return probs


@check("V08", "请求覆盖与状态合法")
def v08(x):
    probs = []
    reqs = x.requests
    if not reqs:
        return ["scan.json 无 requests"]
    if len(x.answers_res) != len(reqs):
        probs.append("answers 数 %d ≠ requests 数 %d" % (len(x.answers_res), len(reqs)))
    want_ids = [str(r.get("id") or "") for r in reqs]
    got_ids = [str(a.get("answer_id") or "") for a in x.answers_res]
    if want_ids and got_ids[:len(want_ids)] != want_ids:
        probs.append("answer_id 顺序/集合与请求不一致")
    if len(set(got_ids)) != len(got_ids):
        probs.append("answer_id 重复")
    for a in x.answers_res:
        aid = a.get("answer_id")
        if a.get("status") not in VALID_STATUS:
            probs.append("%s status=%r 非法" % (aid, a.get("status")))
        if not str(a.get("answer_text") or "").strip():
            probs.append("%s answer_text 为空" % aid)
        if a.get("status") in ("answered", "conflict"):
            if a.get("kind") in ("index", "recovery"):
                if not a.get("answer_text") or not a.get("evidence_stats"):
                    probs.append("%s %s 请求缺 evidence_stats" % (aid, a.get("kind")))
            else:
                if not a.get("claims"):
                    probs.append("%s status=%s 但无 claims" % (aid, a.get("status")))
        if a.get("status") == "insufficient_evidence" and (a.get("claims") or []):
            probs.append("%s 证据不足却带 claims" % aid)
    # 与 case.json 中显式请求 id 顺序交叉核对
    if isinstance(x.case, dict) and isinstance(x.case.get("requests"), list):
        case_ids = [str(r.get("id")) for r in x.case["requests"] if isinstance(r, dict) and r.get("id")]
        if case_ids and got_ids[:len(case_ids)] != case_ids:
            probs.append("与 case.json requests 的 id 顺序不一致")
    return probs


@check("V09", "弃答诚实性与作答门槛")
def v09(x):
    probs = []
    for a in x.answers_res:
        aid = a.get("answer_id")
        st = a.get("status")
        kind = a.get("kind") or "search"
        gaps = a.get("gaps") or []
        if kind in ("index", "recovery"):
            if st != "answered":
                probs.append("%s %s 请求应为 answered" % (aid, kind))
            continue
        if st == "insufficient_evidence":
            if a.get("claims"):
                probs.append("%s insufficient 但 claims 非空" % aid)
            types = [g.get("type") for g in gaps]
            if not (set(types) & {"no_evidence", "empty_question", "no_query_terms"}):
                probs.append("%s insufficient 但缺 no_evidence/empty_question/no_query_terms 缺口" % aid)
            if a.get("confidence") not in ("low", None):
                probs.append("%s insufficient 但置信=%r（应为 low）" % (aid, a.get("confidence")))
            if a.get("uncertainty") not in ("high", "medium"):
                probs.append("%s insufficient 但不确定性=%r" % (aid, a.get("uncertainty")))
            continue
        self_ans = [c for c in (a.get("claims") or []) if c.get("doc_id")]
        if not self_ans:
            probs.append("%s status=%s 但无引文" % (aid, st))
            continue
        wc = [float(c.get("wcov") or 0.0) for c in self_ans]
        if a.get("qtype") == "list":
            if max(wc) < 0.45 - 1e-9:
                probs.append("%s 列表题最高 wcov=%.3f < 0.45（不应作答）" % (aid, max(wc)))
        else:
            if max(wc) < x.min_wcov - 1e-9:
                probs.append("%s 最高 wcov=%.3f < 作答门槛 %.2f（不应作答）" % (aid, max(wc), x.min_wcov))
            for c in self_ans[1:]:
                if float(c.get("wcov") or 0.0) < x.min_wcov_second - 1e-9:
                    probs.append("%s 次要引文 %s wcov=%.3f < %.2f" % (aid, c.get("claim_id"), float(c.get("wcov") or 0), x.min_wcov_second))
    return probs


@check("V10", "数值冲突检测")
def v10(x):
    probs = []
    for a in x.answers_res:
        aid = a.get("answer_id")
        if a.get("kind") in ("index", "recovery"):
            continue
        claims = a.get("claims") or []
        nums = []
        for c in claims:
            ns = sorted(set(NUM_RE.findall(c.get("quote") or "")))
            if ns:
                nums.append((c.get("claim_id"), tuple(ns)))
        distinct = {t for _, t in nums}
        if a.get("qtype") == "numeric" and len(distinct) >= 2 and a.get("status") != "conflict":
            probs.append("%s 多个来源数值不同 (%s) 但 status=%r 不是 conflict" % (aid, distinct, a.get("status")))
        if a.get("status") == "conflict":
            if a.get("qtype") != "numeric":
                probs.append("%s status=conflict 但 qtype=%r" % (aid, a.get("qtype")))
            cg = [g for g in (a.get("gaps") or []) if g.get("type") == "conflict"]
            if not cg:
                probs.append("%s status=conflict 但缺 conflict 缺口" % aid)
            if len(distinct) < 2:
                probs.append("%s status=conflict 但各引文数值无差异" % aid)
            if len(claims) < 2:
                probs.append("%s status=conflict 但引文不足 2 条" % aid)
    return probs


@check("V11", "版本与去重处置")
def v11(x):
    probs = []
    # 版本组结构自洽
    role_of = {}
    for g in x.rr.get("version_groups") or []:
        gid = g.get("group_id")
        keep = g.get("keep")
        mem = g.get("members") or []
        if keep not in [m.get("doc_id") for m in mem]:
            probs.append("组 %s keep=%s 不在成员中" % (gid, keep))
        for m in mem:
            if m.get("doc_id") == keep and m.get("role") != "keep":
                probs.append("组 %s keep 成员角色=%r" % (gid, m.get("role")))
            if m.get("doc_id") != keep and m.get("role") not in ("exact_duplicate", "superseded_version"):
                probs.append("组 %s 非 keep 成员 %s 角色=%r" % (gid, m.get("doc_id"), m.get("role")))
            role_of[m.get("doc_id")] = (gid, m.get("role"), keep)
        if len([m for m in mem if m.get("role") == "keep"]) != 1:
            probs.append("组 %s keep 成员数 ≠ 1" % gid)
    for did, m in x.mf.items():
        gid, role, keep = m.get("group_id"), m.get("role"), m.get("keep_doc_id")
        if did in role_of:
            if role_of[did] != (gid, role, keep):
                probs.append("manifest %s 的 (group,role,keep) 与 version_groups 不一致" % did)
        elif role != "keep":
            probs.append("manifest %s 不在任何组却 role=%r" % (did, role))
    ans_by_id = {a.get("answer_id"): a for a in x.answers_res}
    for c in x.claims:
        cid = c.get("claim_id")
        did = c.get("doc_id")
        m = x.mf.get(did)
        if not m:
            probs.append("%s doc_id %s 不在 manifest" % (cid, did))
            continue
        for k in ("role", "version_label", "group_id", "keep_doc_id", "title", "sha256", "doc_type", "year"):
            if c.get(k) != m.get(k):
                probs.append("%s.%s=%r ≠ manifest %r" % (cid, k, c.get(k), m.get(k)))
        if c.get("source_rel") != m.get("rel_path"):
            probs.append("%s.source_rel=%r ≠ manifest rel_path=%r" % (cid, c.get("source_rel"), m.get("rel_path")))
        if c.get("role") != "keep":
            a = ans_by_id.get(c.get("answer_id")) or {}
            notes = " ".join(str(n) for n in (a.get("notes") or []))
            keep = c.get("keep_doc_id") or ""
            if keep not in notes and "保留件" not in notes:
                probs.append("%s 引用非 keep 版本 %s 但回答未注明保留件 %s" % (cid, did, keep))
            km = x.mf.get(keep)
            if not km or km.get("role") != "keep":
                probs.append("%s keep_doc_id=%r 不是保留件" % (cid, keep))
        if c.get("role") != "keep" and c.get("role") != "exact_duplicate":
            # superseded_version 允许作为唯一/次要引文，但置信不应为 high
            a = ans_by_id.get(c.get("answer_id")) or {}
            if a.get("confidence") == "high":
                probs.append("%s 引用了旧版 %s 但置信为 high" % (cid, did))
    # 列表题同组去重
    for a in x.answers_res:
        if a.get("qtype") == "list" and a.get("kind") not in ("index", "recovery"):
            gs = [c.get("group_id") for c in (a.get("claims") or []) if c.get("group_id")]
            if len(gs) != len(set(gs)):
                probs.append("%s 列表题引文出现同组重复: %s" % (a.get("answer_id"), gs))
    return probs


@check("V12", "检索命中与权重真实")
def v12(x):
    probs = []
    for a in x.answers_res:
        aid = a.get("answer_id")
        r = a.get("retrieval") or {}
        hits = r.get("hits") or []
        toks = [str(t) for t in (r.get("tokens") or [])]
        if hits and r.get("n_hits", 0) < len(hits):
            probs.append("%s n_hits 小于 hits 列表长度" % aid)
        for h in hits:
            uid = h.get("unit_id")
            u = x.unit_by_id.get(uid)
            if not u:
                probs.append("%s hit 单元 %r 不存在" % (aid, uid))
                continue
            if u.get("doc_id") != h.get("doc_id"):
                probs.append("%s hit 单元 %s 的 doc_id 不符" % (aid, uid))
            w = h.get("wcov")
            if not isinstance(w, (int, float)) or w < 0 or w > 1.0001:
                probs.append("%s hit wcov=%r 越界" % (aid, w))
            if not isinstance(h.get("score"), (int, float)):
                probs.append("%s hit score 非数值" % aid)
            if toks:
                bad = [t for t in (h.get("matched") or []) if t not in toks]
                if bad:
                    probs.append("%s hit matched 含未查询词项 %s" % (aid, bad[:3]))
        if a.get("kind") not in ("index", "recovery") and a.get("question") and a.get("status") != "insufficient_evidence":
            if r.get("n_hits", 0) < 1:
                probs.append("%s 有结论但 n_hits=0" % aid)
    return probs


@check("V13", "报告计数与引文落盘一致")
def v13(x):
    probs = []
    md = x.report_md
    if not md:
        return ["report.md 缺失或为空"]
    ans = x.answers_res
    n_ans = sum(1 for a in ans if a.get("status") == "answered")
    n_ins = sum(1 for a in ans if a.get("status") == "insufficient_evidence")
    n_con = sum(1 for a in ans if a.get("status") == "conflict")
    n_read = sum(1 for d in x.kb_docs.values() if int(d.get("n_units") or 0) > 0)
    want = (len(x.manifest), n_read, len(x.kb.get("units") or []), len(ans), n_ans, n_ins, n_con, len(x.claims))
    m = STATS_RE.search(md)
    if not m:
        probs.append("report.md 缺“统计：”行")
    else:
        got = tuple(int(g) for g in m.groups())
        if got != want:
            probs.append("统计行 %r ≠ 实际 %r" % (got, want))
    for a in ans:
        aid = a.get("answer_id")
        if ("### %s " % aid) not in md and ("### %s\n" % aid) not in md:
            probs.append("report.md 缺请求小节 %s" % aid)
    for c in x.claims:
        cid = c.get("claim_id")
        if ("[%s]" % cid) not in md:
            probs.append("report.md 缺引文 %s" % cid)
        q = c.get("quote") or ""
        if q and q not in md:
            probs.append("report.md 未包含 %s 的逐字引文" % cid)
    meta = x.rr.get("report") or {}
    for k, v in (("n_questions", len(ans)), ("n_answered", n_ans), ("n_insufficient", n_ins), ("n_conflict", n_con),
                 ("n_claims", len(x.claims)), ("n_docs", len(x.manifest)), ("n_units", len(x.kb.get("units") or []))):
        if meta.get(k) != v:
            probs.append("result.report.%s=%r ≠ %d" % (k, meta.get(k), v))
    if meta.get("length") != len(md):
        probs.append("result.report.length=%r ≠ 实际 %d" % (meta.get("length"), len(md)))
    return probs


@check("V14", "元数据绑定与只读快照")
def v14(x):
    probs = []
    # raw_snapshot 记录的 sha 必须与当前磁盘一致（证明全流程只读）
    snap = x.raw.get("files") if isinstance(x.raw, dict) else None
    if not snap:
        probs.append("raw_snapshot.json 缺失或无 files")
    else:
        disk = _walk_inputs(x.root)
        s_by = {s.get("rel_path"): s for s in snap}
        if set(s_by) != set(disk):
            probs.append("raw_snapshot 文件集合与磁盘不一致")
        for rel, s in s_by.items():
            if rel in disk and s.get("sha256") != disk[rel]["sha256"]:
                probs.append("raw_snapshot sha 与磁盘不符: %s" % rel)
        if len(snap) != len(x.manifest):
            probs.append("raw_snapshot 数 %d ≠ manifest 数 %d" % (len(snap), len(x.manifest)))
    for m in x.manifest:
        did = m.get("doc_id")
        kd = x.kb_docs.get(did) or {}
        for k in ("sha256", "year", "title", "doc_type", "role", "version_label", "group_id", "keep_doc_id"):
            if kd.get(k) != m.get(k):
                probs.append("kb.docs[%s].%s ≠ manifest" % (did, k))
        if did in x.mf and x.mf[did] is not m:
            pass
    # 操作记录必须存在且不声称修改输入
    ops = x.rr.get("operations") or []
    if len(ops) < 5:
        probs.append("operations 少于 5 条: %d" % len(ops))
    for op in ops:
        if op.get("mode") not in ("read-only", "write-work"):
            probs.append("操作 %r mode=%r 非法（不允许写输入）" % (op.get("op"), op.get("mode")))
    return probs


@check("V15", "不确定性登记")
def v15(x):
    probs = []
    unc = x.res.get("uncertainties") or []
    by_id = {u.get("id"): u for u in unc if isinstance(u, dict)}
    for a in x.answers_res:
        if a.get("status") != "answered":
            uid = "U-%s-%s" % (a.get("answer_id"), a.get("status"))
            if uid not in by_id:
                probs.append("缺不确定性登记 %s" % uid)
    unr = x.kb.get("unreadable") or []
    un_ids = [u.get("doc_id") for u in unr]
    f_unr = ((x.rr.get("failures") or {}).get("unreadable")) or []
    f_ids = [u.get("doc_id") for u in f_unr if isinstance(u, dict)]
    if sorted(un_ids) != sorted(f_ids):
        probs.append("failures.unreadable=%r ≠ kb.unreadable=%r" % (f_ids, un_ids))
    for did in un_ids:
        if ("U-unreadable-%s" % did) not in by_id:
            probs.append("不可读文件 %s 缺不确定性登记" % did)
    man_unread = sorted(d for d, m in x.mf.items() if int(m.get("n_units") or 0) == 0)
    if sorted(un_ids) != man_unread:
        probs.append("kb.unreadable=%r ≠ manifest 中 0 单元文档 %r" % (sorted(un_ids), man_unread))
    for m in x.manifest:
        did = m.get("doc_id")
        if did in un_ids and m.get("readable"):
            probs.append("manifest %s 记为不可读却 readable=true" % did)
        if did not in un_ids and not m.get("readable"):
            probs.append("manifest %s 可读却 readable=false" % did)
    return probs


@check("V16", "不可读文件缺口提示")
def v16(x):
    probs = []
    unr = x.kb.get("unreadable") or []
    if not unr:
        return []
    for u in unr:
        did = u.get("doc_id")
        if did not in x.kb_docs:
            probs.append("unreadable %s 不在 kb.docs" % did)
            continue
        if not u.get("rel_path") or not u.get("sha256"):
            probs.append("unreadable %s 缺 rel_path/sha256" % did)
        elif x.source_sha(did) not in (None, u.get("sha256")):
            probs.append("unreadable %s sha 与源文件不符" % did)
    # 含不可读文件的查询：要么按 oov 弃答，要么 gaps 里给出 unreadable_source
    un_toks = set()
    for u in unr:
        d = x.kb_docs.get(u.get("doc_id")) or {}
        blob = " ".join([str(d.get("title") or ""), str(d.get("name") or "")])
        for m in re.findall(r"[a-zA-Z]{2,}|[\u4e00-\u9fff]{2}", blob):
            un_toks.add(m.lower())
            if len(m) > 2 and re.match(r"^[\u4e00-\u9fff]+$", m):
                for i in range(len(m) - 1):
                    un_toks.add(m[i:i + 2])
    for a in x.answers_res:
        r = a.get("retrieval") or {}
        qtoks = " ".join(str(t) for t in (r.get("tokens") or []) + (r.get("oov_terms") or []))
        hit = sorted(t for t in un_toks if len(t) >= 2 and t in qtoks)
        if hit and a.get("kind") not in ("index", "recovery"):
            if not any(g.get("type") == "unreadable_source" for g in (a.get("gaps") or [])):
                probs.append("%s 命中不可读文件名关键词 %s 但 gaps 无 unreadable_source" % (a.get("answer_id"), hit[:4]))
    return probs


# ---------------- main ----------------

def run_checks(x):
    results = []
    n_pass = 0
    for cid, name, fn in CHECKS:
        try:
            probs = fn(x) or []
        except Exception as exc:  # noqa: BLE001
            probs = ["检查异常 %s: %s" % (type(exc).__name__, exc)]
        ok = not probs
        n_pass += 1 if ok else 0
        results.append({"id": cid, "name": name, "ok": ok, "n_problems": len(probs), "problems": probs[:12]})
    return results, n_pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--out-dir", default="/app/output")
    args = ap.parse_args()
    res = C.load_result(args.result)
    if not isinstance(res.get("result"), dict):
        res["result"] = {}
    res.setdefault("claims", [])
    res.setdefault("uncertainties", [])
    res.setdefault("changelog", [])
    x = Ctx(args)
    results, n_pass = run_checks(x)
    n_fail = len(results) - n_pass
    verdict = "PASS" if n_fail == 0 else "FAIL"
    report = {"verdict": verdict, "n_checks": len(results), "n_pass": n_pass, "n_fail": n_fail,
              "checked_at": C.now_iso(), "case_id": res.get("case_id"), "checks": results}
    C.write_json(os.path.join(args.out_dir, "verify.json"), report)
    rr = res.setdefault("result", {})
    rr["verification"] = {"verdict": verdict, "n_checks": len(results), "n_pass": n_pass, "n_fail": n_fail,
                          "checked_at": report["checked_at"], "failed": [r["id"] for r in results if not r["ok"]],
                          "index_file": "verify.json"}
    if verdict != "PASS":
        res["status"] = "partial"
        failed = [r for r in results if not r["ok"]]
        C.add_uncertainty(res, "U-verify-fail",
                          "独立机检未通过 %d/%d 项：%s" % (n_fail, len(results), "、".join(r["id"] for r in failed)),
                          "high", "已把 status 降为 partial；逐项问题见 result.verification 与 verify.json")
        C.add_changelog(res, "verify", "FAIL %d/%d: %s" % (n_pass, len(results), ",".join(r["id"] for r in failed)))
    else:
        C.add_changelog(res, "verify", "PASS %d/%d" % (n_pass, len(results)))
    C.write_json(args.result, res)
    C.print_json({"ok": True, "verdict": verdict, "n_checks": len(results), "n_pass": n_pass, "n_fail": n_fail,
                  "failed": [r["id"] for r in results if not r["ok"]]})


if __name__ == "__main__":
    C.run_safe(main)
