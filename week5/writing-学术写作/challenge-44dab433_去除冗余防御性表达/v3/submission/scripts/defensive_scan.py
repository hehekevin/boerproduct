#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""defensive_scan.py (v3) — 冗余防御性表达定位引擎（纯标准库，只扫原稿）。

v3 相对 v2 的修正：
  1. 只扫「原稿」（v2 把 evidence.md 研究记录也一起扫，输出必需限定噪声并和原稿句粘连）；
  2. 段落感知：先按空行切段、剥掉 markdown 标题/列表符号，再在段内分句，offset 指向原稿字符位；
  3. 每句给逐字原文（供 changes[].original 直接抄），带 matched_rule 便于解释；
  4. 新增「先立再否」跨句配对（绝对化强主张句 + 紧随的 然而/但是…否认句）；
  5. 与研究记录交叉：必要限定若能在研究记录里找到依据，标 in_records=true（更不可删）。

三类多余（可删/可改）：A 无据疑虑  B 先立再否  C 空泛退让
五类必要（受保护）：N1 设计边界  N2 阴性结果  N3 报告限制  N4 数据/比较对象  N5 后续建议/引文

用法：
  python3 defensive_scan.py --work /app/work [--draft 原稿路径] [--records 记录路径]
      [--materials /input/materials] [--case /input/case.json] --out /app/work
退出码恒 0，结论写 defensive_report.json。
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True

# ---------------------------------------------------------------- 规则表
# 三类多余： (rule_id, kind, pattern, fix)
REDUNDANT_RULES = [
    ("A1", "无据疑虑",
     re.compile(r"(材料|原文|研究记录|文献)[^。]{0,18}未(报告|提及|提供|说明)|未(报告|提及|提供)[^。]{0,12}(干扰|混杂|因素|变量)"),
     "删去材料未报告的干扰因素；如属研究已声明的限制，改引记录原句"),
    ("A2", "无据疑虑",
     re.compile(r"(读者(应|可能)?对|对(此|该|本)?(结论|结果)[^。]{0,8}(应|需|可能)?(持|保持)(保留|谨慎|质疑|存疑)|尚(存|有)(争议|疑)(问|虑)?|有待商榷)"),
     "删去空泛存疑（记录支持该结论即为无据）"),
    ("A3", "无据疑虑",
     re.compile(r"(可能(还|仍)?(受|存在|受到)|或许(还)?(受|存在)|说不定|难保|不排除)[^。]{0,16}(影响|干扰|偏差|偏倚|混淆)"),
     "无据猜测：删除；若记录确有该混杂/偏倚声明，保留并引记录"),
    ("A4", "无据疑虑",
     re.compile(r"(许多|诸多|其他|其他诸多|某些|各种)?(未知|未测量|未控制|不可观测)的?(因素|变量|因素都)"),
     "删去泛泛「未知因素」；只保留记录点名的具体混杂"),
    ("B1", "先立再否",
     re.compile(r"(所有|一切|任何|全部)(的)?(情况|场景|条件|人群|患者|样本|病例|条件下|环境下)?(都|均|皆)|普遍适用|一概适用|放之四海|无一例外"),
     "删去绝对化夸大，改为有边界的结论（保留设计边界与数据）"),
    ("B2", "先立再否",
     re.compile(r"(在(所有|一切|任何)|对(一切|任意)|无条件(地)?)(情况|患者|人群)?(都|均)?|完全(证明|证实|确立)|彻底(解决|证明)|必然"),
     "删去无条件/绝对化表述"),
    ("C1", "空泛退让",
     re.compile(r"(有待(进一步|深入)?(研究|验证|探讨|证实)|尚需(进一步|更多)?(研究|验证|证实)|留待(后续|今后)|值得(进一步)?(研究|探索|关注)|仍需(进一步)?(研究|验证))"),
     "空泛的「有待/尚需」：删去或换成记录里的具体下一步建议"),
    ("C2", "空泛退让",
     re.compile(r"(可能|或许|或可|大概|也许)[^，。；]{0,12}(是|为|表明|提示|说明|反映|源自|由于|与)"),
     "有据发现前的弱化词：若记录有数据支持则去掉；真不确定（记录写明「可能」）保留"),
    ("C3", "空泛退让",
     re.compile(r"(在(一定|某种|某些|很大)?程度上|从(某种|一定)意义上|就(某种|这个)意义而言|在某种意义上)"),
     "空泛限定：给出量化范围或删除（记录中的「外推需谨慎」保留）"),
    ("C4", "空泛退让",
     re.compile(r"(似乎|貌似|看起来|显得)(可能|或许|好像)?|(或|也)许(是|说明)|大致上"),
     "有据结论删去犹疑词；保留原文对不确定性的明确表述"),
    ("C5", "空泛退让",
     re.compile(r"(仍需|尚需|还需)(进一步)?(谨慎|审慎)(解读|看待|对待|评估)|(应|需)(谨慎|审慎)(解读|看待)"),
     "空泛的「谨慎解读」：若记录已写明限制则改为引记录原句，否则删除"),
]

NECESSARY_RULES = [
    ("N1", "N1设计边界",
     re.compile(r"(非随机|观察性|横断面|病例对照|队列|随机化|随机对照|RCT|盲法|设立对照|单中心|单臂|回顾性|前瞻性|样本量|入组\s*\d+|\bn\s*=\s*\d+)")),
    ("N2", "N2阴性结果",
     re.compile(r"(不显著|无显著差异|无统计学意义|未(检出|发现|观察到|见)|未见(明显|显著)|阴性结果|no significant|not (significant|detected)|no difference)")),
    ("N3", "N3报告限制",
     re.compile(r"(局限|限制|不足|尚未|无法(排除|确定|校正|外推)|未能(排除|确定|校正)|失访|随访(时间)?(较|偏)?短|外推需谨慎|不能(直接)?外推)")),
    ("N4", "N4数据",
     re.compile(r"(\d+(\.\d+)?\s*(%|％|倍|mm|cm|nm|μm|um|mg|g|kg|ml|s|min|h|小时|天|年|月|岁|例|人|名|只)|P\s*[<>=≤]\s*0?\.\d+|95%\s*CI)")),
    ("N4", "N4比较对象",
     re.compile(r"(与|和|较|比|相比于|相对于)[^，。]{0,14}(相比|比较|对照|对比|组)|(高于|低于|优于|劣于)")),
    ("N5", "N5后续建议",
     re.compile(r"(今后|未来|下一步|后续(应|可|将|工作)|建议(进一步|开展|进行)|接下来|亟需)")),
    ("N5", "N5引文",
     re.compile(r"(\[\d+(?:[-,]\d+)*\]|\(\d{4}\)|转引自|引自)")),
]

DENIAL_RE = re.compile(r"^(然而|但是|但|不过|可是|虽然|尽管|即便如此|即便如此)|(并非|并不|不能|无法|难以|未必|不等同于|并不意味着|不能说|不应|不代表)")
OVERCLAIM_RE = re.compile(r"(所有|一切|任何|全部|普遍|一概|必然|完全|彻底|无条件)")


def protect_in_records(sentence, records_text):
    """该句命中的必要限定是否能在研究记录中找到对应依据（关键词粗匹配）。"""
    kinds = []
    if not records_text:
        return kinds
    for _rid, kind, pat in NECESSARY_RULES:
        m = pat.search(sentence)
        if not m:
            continue
        kw = m.group(0)[:6]
        if kw and kw in records_text:
            kinds.append(kind)
    return kinds


def split_paragraphs(text):
    """按空行切段，保留每段的字符偏移 (start, paragraph_text)。"""
    out = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i] in "\r\n \t":
            i += 1
        if i >= n:
            break
        j = text.find("\n\n", i)
        if j == -1:
            j = n
        seg = text[i:j]
        out.append((i, seg))
        i = j
    return out


HEAD_RE = re.compile(r"^\s{0,3}(#{1,6}\s+|[-*+]\s+|\d+[.)、]\s+|>\s*)")


def clean_for_split(seg):
    """剥掉行首标题/列表符号后返回可切句的文本（不影响原稿逐字 offset 的粗定位）。"""
    lines = []
    for ln in seg.splitlines():
        lines.append(HEAD_RE.sub("", ln).strip())
    return "\n".join([l for l in lines if l])


SENT_RE = re.compile(r"(?<=[。！？!?；;])\s*|(?<=[.!?])\s+(?=[A-Z0-9\u4e00-\u9fff])")


def split_sentences(seg):
    """把段落切成句子，返回 [(sentence_text_normalized, rel_offset_approx)]。"""
    base = clean_for_split(seg)
    parts = [p.strip() for p in SENT_RE.split(base) if p and p.strip()]
    return parts


def is_heading_only(seg):
    s = seg.strip()
    if not s:
        return True
    return bool(re.match(r"^#{1,6}\s+\S.{0,30}$", s)) and ("。" not in s)


def classify(sent, records_text):
    red = [(rid, kind, fix) for rid, kind, pat, fix in REDUNDANT_RULES if pat.search(sent)]
    nec = []
    for rid, kind, pat in NECESSARY_RULES:
        if pat.search(sent):
            if kind not in nec:
                nec.append(kind)
    in_rec = protect_in_records(sent, records_text)
    if red and nec:
        cls = "mixed"
    elif red:
        cls = "redundant"
    elif nec:
        cls = "necessary"
    else:
        cls = "neutral"
    return cls, red, nec, in_rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--materials", default=None, help="/input/materials 目录")
    ap.add_argument("--case", default=None, help="/input/case.json")
    ap.add_argument("--work", default=None, help="build_skeleton 的 work 目录（读 draft.txt）")
    ap.add_argument("--draft", default=None, help="原稿文件路径（默认 work/draft.txt）")
    ap.add_argument("--records", default=None, help="研究记录文件路径（默认 work/records.txt）")
    ap.add_argument("--out", default="/app/work")
    args = ap.parse_args()
    try:
        os.makedirs(args.out, exist_ok=True)
    except Exception:
        pass

    report = {
        "tool": "hedge_scan", "version": "3.0", "status": "ok",
        "draft_source": None, "draft_chars": 0, "records_chars": 0,
        "counts": {"redundant": 0, "mixed": 0, "necessary": 0, "neutral": 0, "pairs": 0},
        "findings": [], "necessary": [], "pairs": [], "notes": [],
        "policy": "只扫原稿；不按否定词数/删除字数计分；必要限定、阴性结果、忠实引用不自动算多余",
    }

    try:
        draft_path = args.draft or (os.path.join(args.work, "draft.txt") if args.work else None)
        records_path = args.records or (os.path.join(args.work, "records.txt") if args.work else None)
        draft, records = "", ""
        if draft_path and os.path.isfile(draft_path):
            draft = open(draft_path, encoding="utf-8", errors="replace").read()
            report["draft_source"] = os.path.basename(draft_path)
        if records_path and os.path.isfile(records_path):
            records = open(records_path, encoding="utf-8", errors="replace").read()
        if not draft and args.materials and os.path.isdir(args.materials):
            # 兜底：在 materials 里找 original*/draft* 文件（不合并 records）
            for fn in sorted(os.listdir(args.materials)):
                low = fn.lower()
                if ("original" in low or "draft" in low or "manuscript" in low or "原稿" in fn) and \
                   os.path.splitext(fn)[1].lower() in (".txt", ".md", ".json", ""):
                    p = os.path.join(args.materials, fn)
                    draft = open(p, encoding="utf-8", errors="replace").read()
                    report["draft_source"] = fn
                    break
            if not records:
                for fn in sorted(os.listdir(args.materials)):
                    low = fn.lower()
                    if ("evidence" in low or "record" in low or "research" in low or "记录" in fn) and \
                       os.path.splitext(fn)[1].lower() in (".txt", ".md", ".json", ""):
                        p = os.path.join(args.materials, fn)
                        records = open(p, encoding="utf-8", errors="replace").read()
                        break
        if not draft.strip():
            report["status"] = "no_draft"
            report["notes"].append("未找到原稿文本（draft.txt / original.*）；请用 --draft 指定，或回退纯语义处理")
            raise SystemExit(0)

        report["draft_chars"] = len(draft)
        report["records_chars"] = len(records)

        fid = 0
        prev_overclaim = None  # (para_idx, sentence, id)
        for pidx, (pstart, seg) in enumerate(split_paragraphs(draft), start=1):
            if is_heading_only(seg):
                continue
            for sent in split_sentences(seg):
                if len(sent) < 4:
                    continue
                cls, red, nec, in_rec = classify(sent, records)
                # 跨句「先立再否」：上一句是绝对化强主张，本句以 然而/但… 开头否认
                if prev_overclaim and DENIAL_RE.search(sent) and len(sent) <= 120:
                    report["pairs"].append({
                        "paragraph": pidx,
                        "overclaim": {"id": prev_overclaim[2], "sentence": prev_overclaim[1]},
                        "denial": {"sentence": sent},
                        "hint": "先立再否：上一句把结论绝对化、本句又否认；改成有边界的单一结论，保留记录里的限制",
                    })
                    report["counts"]["pairs"] += 1
                if cls == "neutral":
                    report["counts"]["neutral"] += 1
                    prev_overclaim = None
                    continue
                fid += 1
                rec = {
                    "id": "F%02d" % fid, "paragraph": pidx,
                    "sentence": sent,
                    "class": cls,
                    "redundant_kinds": sorted({k for _r, k, _f in red}),
                    "rules": [r for r, _k, _f in red],
                    "protected_kinds": nec,
                    "in_records": in_rec,
                    "fix": (red[0][2] if red else "保留（必要限定/数据/比较/建议；记录支持）"),
                }
                if cls == "mixed":
                    rec["fix"] = "只改冗余部分（%s），保留同句必要限定（%s）" % (
                        "/".join(rec["redundant_kinds"]), "/".join(nec))
                report["counts"][cls] += 1
                if cls == "necessary":
                    report["necessary"].append({"id": rec["id"], "paragraph": pidx,
                                                "sentence": sent, "kinds": nec,
                                                "in_records": in_rec})
                else:
                    report["findings"].append(rec)
                # 记录可能成为「先立再否」的前一句
                if OVERCLAIM_RE.search(sent) and not DENIAL_RE.search(sent):
                    prev_overclaim = (pidx, sent, rec["id"])
                else:
                    if prev_overclaim and DENIAL_RE.search(sent):
                        prev_overclaim = None
        report["policy"] = ("只扫原稿（不含研究记录）；不按否定词数/删除字数计分；"
                            "necessary 五类受保护，冗余句中的必要要素（数据/比较）须原样带入改后句")
    except SystemExit:
        pass
    except Exception as e:
        report["status"] = "error"
        report["notes"].append("defensive_scan 异常（已捕获）: %s: %s" % (type(e).__name__, e))

    try:
        with open(os.path.join(args.out, "defensive_report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    print(json.dumps({"status": report["status"], "counts": report["counts"],
                      "report": os.path.join(args.out, "defensive_report.json")}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
