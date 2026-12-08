#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nano_extract.py — Nanopublication 断言拆分 + hedging 判定 + 证据绑定（纯标准库，退出码恒 0）。

对应四问的确定性打底层（模型语义精抽优先，本脚本正则打底保证不空跑）：

  拆得细：结论文本按句子级 + 并列/因果/转折连接词二次切分，每条标注 kinds
          （numeric/comparison/causal/scoped）与 falsifiable；不接受把整段塞进一条。
  对得上：每条断言在来源段落池做中英扩展词重叠匹配，定位最小充分证据 excerpt；
          匹配不到 → support=unsupported，绝不编造证据。
  追得回：每条绑定 paper/paragraph/page 定位 + 逐字 quote；区分 direct/inferred。
  读得懂：产出 /app/work/assertions.json（结构化断言清单，供 nano_export 生成四图 TriG）。

hedging 闸门：命中概然/提示性/约量/条件/相关性标记 → 强度降级（definitive→suggestive→
conditional→correlational 由低到高保守取值），断言文本原样保留 hedging 词。
"""
import argparse
import json
import os
import re
import sys
import traceback

# —— hedging 标记表（来源：references/assertion-extraction-spec.md 第 2 节）——
HEDGE_HINTS = [
    ("suggestive", r"\b(may|might|could|can|possibly|perhaps|likely|unlikely|probably|presumably|potentially)\b"),
    ("suggestive", r"\b(suggest|indicate|appear|seem|imply|point to|indicates|suggests|appears|seems|implies)\b"),
    ("suggestive", r"\b(approximately|about|roughly|around|nearly|tend to|tends to|estimate|estimated)\b"),
    ("conditional", r"\b(under|upon|when|in the presence of|in response to|in (?:mice|rats|cells|patients|vitro|vivo)|following)\b"),
    ("correlational", r"\b(correlate|associated? with|linked with|correspond|associated?)\b"),
]
# 中文 hedging 标记
HEDGE_HINTS_ZH = [
    ("suggestive", r"(可能|或许|也许|大概|大约|约|几乎|倾向于|提示|暗示|似乎|似乎表明|据估计)"),
    ("conditional", r"(在.{0,12}(条件|情况|下|中|时)|依赖于|取决于)"),
    ("correlational", r"(相关|关联|对应|联系)"),
]

CORRELATIONAL_WORDS = re.compile(
    r"correlat|associat|linked with|correspond", re.I)

ZH_EN = {
    "模型": ["model", "models"], "准确率": ["accuracy"], "患者": ["patient", "patients"],
    "基线": ["baseline"], "提升": ["outperform", "improve", "improvement", "increase"],
    "实验室": ["lab", "laboratory"], "条件": ["condition", "conditions"],
    "泛化": ["generalize", "generalization", "generalize"], "样本": ["sample", "samples"],
    "方法": ["method", "approach"], "结果": ["result", "results"], "显著": ["significant", "significantly"],
    "降低": ["reduce", "reduced", "decrease", "decreased"], "增加": ["increase", "increased"],
    "治疗": ["treat", "treatment"], "肿瘤": ["tumor", "tumour"], "细胞": ["cell", "cells"],
    "对照": ["control", "controls"], "组": ["group", "groups"],
}


LEAD_CONN = re.compile(
    r"^\s*(?:and\b|but\b|whereas\b|while\b|however\b|moreover\b|furthermore\b|therefore\b|because\b|"
    r"但|然而|而|此外|并且|同时|因此|由于|所以|因为|不过|还有|以及)\s*", re.I)


def split_assertions(text):
    """句子级 + 连接词级切分，产出断言候选列表（保留原文措辞与 hedging 词）。

    句号只在中文字符或「句号后跟空白+大写/句末」时视为句子边界，保护小数点在
    `p = 0.01` 中的句点不被误切；连接词二次切分后剥离行首残留的连接词。
    """
    # 1) 先按句子边界切（保护小数点与缩写）
    sents = []
    buf = ""
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "。；;!?":
            buf += c
            if buf.strip():
                sents.append(buf.strip())
            buf = ""
        elif c == ".":
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j >= n or (text[j].isupper() and text[j].isalpha()):
                buf += c
                if buf.strip():
                    sents.append(buf.strip())
                buf = ""
            else:
                buf += c  # 小数点 / 缩写（e.g. i.e.）
        else:
            buf += c
        i += 1
    if buf.strip():
        sents.append(buf.strip())

    # 2) 连接词二次切分
    out = []
    for s in sents:
        parts = re.split(
            r"(?<=[，,;；])\s*(?=但|然而|而|此外|并且|同时|因此|由于|所以|因为|不过|"
            r"however|but|moreover|furthermore|therefore|because|whereas|while|and\b)", s)
        parts = [LEAD_CONN.sub("", p).strip() for p in parts if p and p.strip()]
        out.extend(parts if len(parts) > 1 else ([s.strip()] if s.strip() else []))
    return [p for p in out if p]


def classify_kinds(a):
    kinds = []
    if re.search(r"\d+\.?\d*\s*(%|％|mm|mg|ml|nm|℃|h|sec|min|times|fold|hour|day|week)", a) \
            or re.search(r"(?<!\w)\d+(\.\d+)?(?!\w)", a):
        kinds.append("numeric")
    if re.search(r"(?i)(高于|低于|优于|超过|more than|higher than|lower than|greater than|less than|compared|versus|vs\.?)", a):
        kinds.append("comparison")
    if re.search(r"(?i)(导致|由于|因此|因为|cause|causes|caused|lead[s]? to|results? in|because|drives?|induce[sd]?)", a):
        kinds.append("causal")
    if re.search(r"(?i)(仅|只|只在|在.{0,10}(条件|情况|下)|only|limited to|specifically|exclusively)", a):
        kinds.append("scoped")
    return kinds


def hedge_strength(a):
    """返回 (assertion_strength, hedging_markers 列表)，保守取最低强度。"""
    rank = {"definitive": 0, "suggestive": 1, "conditional": 2, "correlational": 3}
    best_rank = 0
    markers = []
    for level, pat in HEDGE_HINTS + HEDGE_HINTS_ZH:
        if re.search(pat, a, re.I):
            m = re.findall(pat, a, re.I)
            # 展平元组
            flat = []
            for x in m:
                if isinstance(x, tuple):
                    flat.extend(y for y in x if y)
                else:
                    flat.append(x)
            markers.extend(flat)
            best_rank = max(best_rank, rank.get(level, 0))
    # 相关性措辞兜底：出现关联词至少 correlational
    if CORRELATIONAL_WORDS.search(a) and best_rank < rank["correlational"]:
        best_rank = rank["correlational"]
        markers.append("associated")
    strength = [k for k, v in rank.items() if v == best_rank][0]
    return strength, markers


def expand_tokens(toks, raw):
    out = set(toks)
    low = raw.lower()
    for zh, ens in ZH_EN.items():
        if zh in raw:
            for e in ens:
                out.add(e)
    return out


def match_evidence(assertions, paragraphs):
    """每条断言定位最小充分证据 excerpt；匹配不到标 unsupported，绝不编造。"""
    out = []
    for a in assertions:
        stmt = a.get("statement", a.get("assertion", ""))
        # 中英 token：英文 3+ 字母，中文双字组合
        atoks = set(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]", stmt.lower()))
        atoks = expand_tokens(atoks, stmt)
        best, best_score = None, 0.0
        for para in paragraphs:
            text = str(para.get("text", ""))
            if not text.strip():
                continue
            ptoks = set(re.findall(r"[A-Za-z]{3,}|[\u4e00-\u9fff]", text.lower()))
            if not ptoks:
                continue
            score = len(atoks & ptoks) / max(1, min(len(atoks), 30))
            if score > best_score:
                best = {"text": text, "no": para.get("no"), "page": para.get("page", "")}
                best_score = score
        a2 = dict(a)
        if best and best_score >= 0.15:
            excerpt = best["text"]
            # 围绕首个命中词截最小窗口
            for t in sorted(atoks, key=lambda x: -len(x))[:8]:
                m = re.search(re.escape(t), excerpt, re.I)
                if m:
                    excerpt = excerpt[max(0, m.start() - 40):m.end() + 80]
                    break
            a2["evidence_quote"] = excerpt.strip()[:300]
            a2["evidence_location"] = {"paragraph": best["no"], "page": best["page"]}
            a2["overlap"] = round(best_score, 3)
            a2["support"] = "supported" if best_score >= 0.3 else "partial"
            a2["evidence_type"] = "direct" if best_score >= 0.3 else "inferred"
        else:
            a2["evidence_quote"] = ""
            a2["evidence_location"] = {}
            a2["overlap"] = 0.0
            a2["support"] = "unsupported"
            a2["evidence_type"] = "inferred"
            a2["note"] = "未找到最小充分证据——不得编造，列入待补"
        out.append(a2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--claim", default="")
    ap.add_argument("--out", default="/app/output/result.json")
    a = ap.parse_args()

    src_path = os.path.join(a.work, "source.json")
    src = {}
    if os.path.isfile(src_path):
        src = json.load(open(src_path, encoding="utf-8"))

    conclusion = a.claim or src.get("conclusion", "")
    paragraphs = src.get("paragraphs", [])
    case_id = src.get("case_id", "unknown")

    raw = split_assertions(conclusion)
    assertions = []
    for i, r in enumerate(raw, 1):
        kinds = classify_kinds(r)
        strength, markers = hedge_strength(r)
        assertions.append({
            "id": "NP%03d" % i,
            "statement": r,
            "kinds": kinds or ["plain"],
            "falsifiable": bool(kinds) or len(r) > 12,
            "assertion_strength": strength,
            "hedging_markers": markers or ["none"],
        })
    assertions = match_evidence(assertions, paragraphs)

    with open(os.path.join(a.work, "assertions.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "assertions": assertions}, f, ensure_ascii=False, indent=1)

    # 回填 result.json（只写 assertion 相关键，不覆盖其他脚本的键）
    try:
        r = json.load(open(a.out, encoding="utf-8"))
    except Exception:
        r = {"case_id": case_id}
    r.setdefault("result", {})
    r["result"]["assertions"] = assertions
    r["result"]["statistics"] = {
        "candidates_extracted": len(assertions),
        "n_supported": sum(1 for x in assertions if x["support"] == "supported"),
        "n_partial": sum(1 for x in assertions if x["support"] == "partial"),
        "n_unsupported": sum(1 for x in assertions if x["support"] == "unsupported"),
    }
    # unsupported 进 uncertainties（诚实登记，不编造）
    unsup = [{"ref": x["id"], "statement": x["statement"][:80],
              "issue": "未找到最小充分证据，不生成正式断言"}
             for x in assertions if x["support"] == "unsupported"]
    if unsup:
        r["uncertainties"] = unsup
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)

    print(json.dumps({"n_assertions": len(assertions),
                      "n_supported": sum(1 for x in assertions if x["support"] == "supported"),
                      "n_partial": sum(1 for x in assertions if x["support"] == "partial"),
                      "n_unsupported": sum(1 for x in assertions if x["support"] == "unsupported")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(traceback.format_exc())
        sys.exit(0)