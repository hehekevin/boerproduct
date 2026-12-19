#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_skeleton.py — 输入盘点 + 段落索引 + 契约骨架（纯标准库，退出码恒 0）。

用法：
  python3 kg_skeleton.py --case /input/case.json --input-root /input \
      --out /app/output/result.json --work-dir /app/work [--quiet]

做三件事：
1. 读 corpus-manifest.json / primary-material.json / secondary-material.json / material.json /
   (可选) JATS XML 与 case.json 内嵌材料，归一为 /app/work/corpus.json：
   - sources[]：每篇独立 source_id、role、title、doi、authors、year、license、file（根题录只归第一篇）
   - paragraphs[]：pid（全局唯一）、source_id、paragraph_id（组织方 JATS 段落 ID，缺失则 seg-###）、
     section、text、char_len。**不生成任何 PDF 页码**。
2. 按 output_contract 落 /app/output/result.json 骨架（case_id + 全部契约字段占位）。
3. 写 /app/work/ledger.json（来源数、段落数、契约字段）。

只做文件读取与结构归一，不做任何语义抽取。
"""
import json
import os
import re
import sys
import traceback

TEXT_KEYS = ("text", "content", "paragraph", "body", "value", "chunk", "sentence", "paragraph_text", "raw_text")
ID_KEYS = ("paragraph_id", "paragraphId", "pid", "id", "label", "key", "p_number", "p_id")
CONTAINER_KEYS = ("paragraphs", "paras", "body", "sections", "blocks", "items", "elements", "passages",
                  "text_blocks", "sentences", "content")
META_SKIP = {"meta", "metadata", "bib", "bibliographic", "manifest", "paper_info", "info", "output_contract",
             "contract", "fields", "schema", "options"}


def read_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def slug(s):
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s or "")).strip("_")
    return s[:60] or "x"


def extract_paragraphs(obj, sid, out, section=""):
    """递归把任意 JSON 结构归一为段落字典列表（保留组织方 paragraph_id）。"""
    if obj is None:
        return
    if isinstance(obj, str):
        t = norm_ws(obj)
        if len(t) >= 15:
            out.append({"source_id": sid, "paragraph_id": "", "section": section, "text": t})
        return
    if isinstance(obj, list):
        for it in obj:
            extract_paragraphs(it, sid, out, section)
        return
    if not isinstance(obj, dict):
        return
    sec = section
    for hk in ("heading", "section", "section_title", "heading_text", "title"):
        v = obj.get(hk)
        if isinstance(v, str) and v.strip():
            sec = v.strip()
            break
    handled = False
    for k in CONTAINER_KEYS:
        v = obj.get(k)
        if isinstance(v, (list, dict)):
            handled = True
            extract_paragraphs(v, sid, out, sec)
    txt = None
    for tk in ("text", "paragraph", "paragraph_text", "raw_text", "value", "content"):
        v = obj.get(tk)
        if isinstance(v, str) and len(v.strip()) >= 15:
            txt = v
            break
    if txt is not None and not handled:
        pid = ""
        for ik in ID_KEYS:
            v = obj.get(ik)
            if v not in (None, "") and not isinstance(v, (dict, list)):
                pid = str(v)
                break
        out.append({"source_id": sid, "paragraph_id": pid, "section": sec if isinstance(sec, str) else "",
                    "text": norm_ws(txt)})
        return
    if handled:
        return
    # {id: "text"} 或 {paper_key: {...}} 映射
    for k, v in obj.items():
        if k in META_SKIP:
            continue
        if isinstance(v, str) and len(v.strip()) >= 15:
            out.append({"source_id": sid, "paragraph_id": str(k), "section": sec if isinstance(sec, str) else "",
                        "text": norm_ws(v)})
        elif isinstance(v, (dict, list)):
            extract_paragraphs(v, sid, out, sec)


def extract_xml_paragraphs(text, sid, out):
    """从 JATS/HTML 式文本中按 <p id="..."> 抽取段落（保留段落 ID）。"""
    for m in re.finditer(r"<p\b([^>]*)>(.*?)</p>", text, re.S | re.I):
        attrs, body = m.group(1), m.group(2)
        im = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', attrs)
        pid = im.group(1) if im else ""
        body = re.sub(r"<[^>]+>", " ", body)
        body = (body.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " "))
        t = norm_ws(body)
        if len(t) >= 15:
            out.append({"source_id": sid, "paragraph_id": pid, "section": "", "text": t})


def pick_meta(data, keys):
    """从论文对象里取题录字段（支持嵌套 metadata/paper/front）。"""
    out = {}
    cands = [data] if isinstance(data, dict) else []
    if isinstance(data, dict):
        for k in ("metadata", "meta", "paper", "paper_info", "front", "info", "bib", "bibliographic"):
            if isinstance(data.get(k), dict):
                cands.append(data[k])
    for c in cands:
        for k in keys:
            if k not in out and c.get(k) not in (None, "", [], {}):
                out[k] = c.get(k)
    return out


def norm_authors(v):
    if isinstance(v, list):
        res = []
        for a in v:
            if isinstance(a, dict):
                res.append(str(a.get("name") or a.get("full_name") or a.get("family") or "").strip())
            else:
                res.append(str(a).strip())
        return [r for r in res if r]
    if isinstance(v, str) and v.strip():
        return [x.strip() for x in re.split(r"[;,]", v) if x.strip()]
    return []


def source_from_manifest(manifest):
    """把 corpus-manifest.json 归一为来源记录列表（按出现顺序）。"""
    items = []
    if isinstance(manifest, list):
        items = manifest
    elif isinstance(manifest, dict):
        for k in ("documents", "papers", "sources", "corpus", "items", "files", "materials"):
            if isinstance(manifest.get(k), list):
                items = manifest[k]
                break
        if not items:
            for k, v in manifest.items():
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    items = v
                    break
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        sid = ""
        for k in ("source_id", "paper_id", "doc_id", "document_id", "id"):
            if it.get(k) not in (None, ""):
                sid = str(it.get(k)); break
        role = str(it.get("role") or it.get("kind") or it.get("part") or "").lower()
        file_attr = str(it.get("file") or it.get("filename") or it.get("path") or it.get("material_file") or "")
        out.append({
            "source_id": sid or ("S%d" % (i + 1)),
            "role": role, "file": file_attr,
            "title": str(it.get("title") or ""), "doi": str(it.get("doi") or it.get("DOI") or ""),
            "authors": norm_authors(it.get("authors")),
            "year": str(it.get("year") or it.get("publication_year") or it.get("date") or ""),
            "license": str(it.get("license") or it.get("licence") or ""),
            "sha256": str(it.get("sha256") or it.get("hash") or ""),
        })
    return out


def match_source(records, role, filename, index):
    """按 role 或文件名在 manifest 记录中匹配来源。"""
    if not records:
        return None
    for r in records:
        if role and role in r["role"]:
            return r
    for r in records:
        if r["file"] and os.path.basename(r["file"]).lower() in filename.lower():
            return r
    for r in records:
        if filename.lower().replace(".json", "") in (r["source_id"] or "").lower():
            return r
    return records[index] if index < len(records) else None


def norm_sources_meta(case, manifest_records, src_ids, metas):
    """合并 manifest / 材料内题录 / case 根题录（根题录只归第一篇，不套到第二篇）。"""
    sources = []
    for i, sid in enumerate(src_ids):
        rec = manifest_records[i] if i < len(manifest_records) else {}
        m = metas.get(sid) or {}
        root_ok = (i == 0)
        cmeta = pick_meta(case, ("doi", "DOI", "title", "authors", "year", "publication_year", "license")) if (root_ok and isinstance(case, dict)) else {}
        sources.append({
            "source_id": sid,
            "role": rec.get("role") or ("primary" if i == 0 else ("secondary" if i == 1 else "source")),
            "title": str(m.get("title") or rec.get("title") or cmeta.get("title") or ""),
            "doi": str(m.get("doi") or m.get("DOI") or rec.get("doi") or cmeta.get("doi") or cmeta.get("DOI") or ""),
            "authors": norm_authors(m.get("authors")) or rec.get("authors") or norm_authors(cmeta.get("authors")),
            "year": str(m.get("year") or m.get("publication_year") or rec.get("year") or cmeta.get("year") or cmeta.get("publication_year") or ""),
            "license": str(m.get("license") or rec.get("license") or cmeta.get("license") or ""),
            "origin_file": rec.get("file") or m.get("_file", ""),
        })
    return sources


def assign_pids(groups):
    """为每个来源的段落编号：保留原 paragraph_id，同时给全局唯一 pid。"""
    paragraphs = []
    for sid in groups:
        seq = 0
        seen = {}
        for p in groups[sid]:
            seq += 1
            text = p["text"]
            key = re.sub(r"\s+", " ", text.lower())[:120]
            if key in seen:
                continue  # 同一来源同一段落重复出现（索引 + 正文双份）
            seen[key] = 1
            pid_text = str(p.get("paragraph_id") or "").strip()
            if pid_text:
                if pid_text in [x["paragraph_id"] for x in paragraphs if x["source_id"] == sid]:
                    pid_text = "%s-%d" % (pid_text, seq)
            else:
                pid_text = "seg-%03d" % seq
            paragraphs.append({"pid": "%s-P%03d" % (slug(sid), seq), "source_id": sid,
                               "paragraph_id": pid_text, "section": p.get("section") or "",
                               "text": text, "char_len": len(text)})
    return paragraphs


def skeleton_result(case_id, contract, sources, paragraphs):
    contract_fields = sorted(contract.keys()) if isinstance(contract, dict) else []
    res = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "skeleton created, awaiting semantic extraction (S1)",
        "result": {
            "sources": sources,
            "n_paragraphs": len(paragraphs),
            "entities": [], "triples": [], "merges": [], "conflicts": [], "queries": [],
            "statistics": {}, "outputs": {}, "validator": None,
        },
        "evidence": [],
        "uncertainties": [],
        "unreported": [],
        "limitations": [
            "定位只使用组织方 JATS paragraph_id（或本包 seg-### 编号），不含 PDF 页码；不得把自建页面 1 称原 PDF 页。",
            "正文行内公式/上下标按输入文本的线性化形式保留，不推断未提供的图像、补充附件或底层数据。",
        ],
        "conflicts": [],
        "contract_fields": contract_fields,
        "change_record": [{"step": "S0", "action": "skeleton", "detail": "sources=%d paragraphs=%d" % (len(sources), len(paragraphs))}],
    }
    for k in contract_fields:
        res.setdefault(k, None)
    return res


def main():
    args = sys.argv[1:]
    case_path, input_root = "/input/case.json", "/input"
    out_path, work_dir = "/app/output/result.json", "/app/work"
    quiet = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--case" and i + 1 < len(args):
            case_path = args[i + 1]; i += 2
        elif a == "--input-root" and i + 1 < len(args):
            input_root = args[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(args):
            out_path = args[i + 1]; i += 2
        elif a == "--work-dir" and i + 1 < len(args):
            work_dir = args[i + 1]; i += 2
        elif a == "--quiet":
            quiet = True; i += 1
        else:
            i += 1
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    case = read_json(case_path)
    if not isinstance(case, dict):
        case = {}
    case_id = str(case.get("case_id") or case.get("caseId") or case.get("id") or "unknown")
    contract = case.get("output_contract") or case.get("contract") or {}
    if not isinstance(contract, dict):
        contract = {}

    manifest = read_json(os.path.join(input_root, "corpus-manifest.json"))
    mrecs = source_from_manifest(manifest)

    groups, metas, order = {}, {}, []

    def add_group(sid, paras, meta=None):
        if sid not in groups:
            groups[sid] = []
            order.append(sid)
        before = len(groups[sid])
        groups[sid].extend(paras)
        if meta:
            metas.setdefault(sid, {}).update({k: v for k, v in meta.items() if v not in (None, "", [])})
        return len(groups[sid]) - before

    # 1) primary / secondary（题面输入修订后的双论文形态）
    for idx, (role, fname) in enumerate((("primary", "primary-material.json"), ("secondary", "secondary-material.json"))):
        p = os.path.join(input_root, fname)
        data = read_json(p) if os.path.isfile(p) else None
        if data is None:
            continue
        rec = match_source(mrecs, role, fname, idx)
        sid = rec["source_id"] if rec else ("P%d" % (idx + 1))
        if sid in groups:
            sid = "%s_%s" % (sid, role)
        paras = []
        extract_paragraphs(data, sid, paras)
        meta = pick_meta(data, ("title", "doi", "DOI", "authors", "year", "publication_year", "license"))
        meta["_file"] = fname
        add_group(sid, paras, meta)

    # 2) JATS/XML 文件（若有）：按文件名里的 primary/secondary 归属
    if os.path.isdir(input_root):
        for fn in sorted(os.listdir(input_root)):
            if fn.lower().endswith((".xml", ".jats")):
                txt = read_text(os.path.join(input_root, fn))
                role = "primary" if "primary" in fn.lower() else ("secondary" if "secondary" in fn.lower() else "")
                rec = match_source(mrecs, role, fn, 1 if role == "secondary" else 0) if role else None
                sid = rec["source_id"] if rec else ("P1" if role == "primary" else ("P2" if role == "secondary" else "S1"))
                if sid in groups:
                    continue
                if role == "primary" and order and groups.get(order[0]):
                    continue  # 已有 primary 的 JSON 段落，不重复索引 XML
                paras = []
                extract_xml_paragraphs(txt, sid, paras)
                if paras:
                    add_group(sid, paras, {"_file": fn})

    # 3) material.json 汇总索引，或 case.json 内嵌材料
    if not groups:
        mat = read_json(os.path.join(input_root, "material.json"))
        if mat is not None:
            paras_all = []
            # 统一识别：列表 / {"paragraphs":[...]} / {sid: {...}}
            cand_list = None
            if isinstance(mat, list):
                cand_list = mat
            elif isinstance(mat, dict):
                for k in ("paragraphs", "paras", "items", "blocks", "materials", "papers", "documents", "sources"):
                    if isinstance(mat.get(k), list):
                        cand_list = mat[k]
                        break
            if cand_list is not None:
                # 段落自带 source_id 时按它分组，否则按 manifest 顺序
                for it in cand_list:
                    sid = ""
                    if isinstance(it, dict):
                        for k in ("source_id", "paper_id", "doc_id", "document_id"):
                            if it.get(k) not in (None, ""):
                                sid = str(it.get(k)); break
                    if sid:
                        tmp = []
                        extract_paragraphs(it, sid, tmp)
                        if tmp:
                            add_group(sid, tmp, None)
                    else:
                        # 无 source_id：整表交给默认第一来源
                        rec = mrecs[0] if mrecs else None
                        sid0 = rec["source_id"] if rec else "P1"
                        tmp = []
                        extract_paragraphs(it, sid0, tmp)
                        add_group(sid0, tmp, None)
            elif isinstance(mat, dict):
                for k, v in mat.items():
                    if k in META_SKIP:
                        continue
                    sid = str(k)
                    tmp = []
                    extract_paragraphs(v, sid, tmp)
                    if tmp:
                        add_group(sid, tmp, pick_meta(v, ("title", "doi", "title", "authors", "year", "license")))
        else:
            for key in ("papers", "materials", "documents", "paragraphs", "sources"):
                if isinstance(case.get(key), (list, dict)):
                    tmp_all = []
                    extract_paragraphs(case[key], "P1", tmp_all)
                    add_group("P1", tmp_all, None)
                    break

    # 来源编号规整
    src_ids = [s for s in order if groups.get(s)]
    paragraphs = assign_pids({s: groups[s] for s in src_ids})
    if mrecs:
        mrecs = [match_source(mrecs, "", (s + ".json"), i) for i, s in enumerate(src_ids)]
    sources = norm_sources_meta(case, mrecs, src_ids, metas)

    corpus = {"case_id": case_id, "sources": sources, "paragraphs": paragraphs,
              "stats": {"n_sources": len(sources), "n_paragraphs": len(paragraphs)}}
    with open(os.path.join(work_dir, "corpus.json"), "w", encoding="utf-8") as f:
        json.dump(corpus, f, ensure_ascii=False, indent=1)

    # 保留已有 result.json 非空内容（重跑 skeleton 不清空已有抽取结果）
    prev = read_json(out_path)
    sk = skeleton_result(case_id, contract, sources, paragraphs)
    if isinstance(prev, dict) and isinstance(prev.get("result"), dict) and prev["result"].get("entities"):
        for k in ("entities", "triples", "merges", "conflicts", "queries"):
            if prev["result"].get(k):
                sk["result"][k] = prev["result"][k]
        sk["status"] = prev.get("status") or "partial"
        sk["status_reason"] = prev.get("status_reason") or sk["status_reason"]
        sk["case_id"] = prev.get("case_id") or case_id
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(sk, f, ensure_ascii=False, indent=1)

    ledger = {"case_id": case_id, "output_contract_fields": sorted(contract.keys()),
              "n_sources": len(sources), "source_ids": src_ids, "n_paragraphs": len(paragraphs),
              "manifest_used": bool(mrecs), "paragraph_id_origin": "organizer JATS id or seg-### (no PDF pages)"}
    with open(os.path.join(work_dir, "ledger.json"), "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)

    if not quiet:
        print(json.dumps({"ok": True, "case_id": case_id, "n_sources": len(sources), "source_ids": src_ids,
                          "n_paragraphs": len(paragraphs), "contract_fields": sorted(contract.keys()),
                          "corpus": os.path.join(work_dir, "corpus.json"), "result": out_path},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        try:
            with open(os.environ.get("KG_OUT_FALLBACK", "/app/output/result.json"), "w", encoding="utf-8") as f:
                json.dump({"case_id": "unknown", "status": "failed", "status_reason": "kg_skeleton crashed",
                           "traceback": traceback.format_exc()[-600:]}, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        print(json.dumps({"ok": False, "error": "kg_skeleton crashed"}, ensure_ascii=False))
        sys.exit(0)
