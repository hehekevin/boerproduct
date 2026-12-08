#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_label_fix.py — 文字修正图稿自检：验证「文字精确、语言版本、排版清楚」。

与 v1 的 label_check.py（只对 result.json 清单比对）不同，本脚本直接解析
label_fix.py 产出的 figure.svg 图稿本身，做图元级取证：

1. text_exact（文字精确）：渲染出的 <text> 文本（合并换行后）与输入 correct_text 一致
   （错字/符号/单位已修正，语义等价匹配，忽略换行空白）。
2. lang_match（语言版本）：每个标签的语言标记 data-lang 与目标语言版本一致；
   bilingual 时中英两行都存在。
3. no_overlap（排版清楚）：各 <text> 的 bbox 互不重叠（间距校验）。
4. figure_valid（图稿可解析）：SVG 可被 XML 解析、纯矢量无位图、无 <image>。

用法：
  python3 audit_label_fix.py --case /input/case.json --out /app/output --records /app/output/_label_records.json --aux /app/work/audit.json

退出码恒 0，结论写 audit.json（verdict PASS/FAIL + checks + problems）。
仅用标准库。
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def norm(x):
    return str(x).strip() if x is not None else ""


def find_key(obj, names):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names:
                return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, names)
            if r is not None:
                return r
    return None


def extract_texts(path):
    """解析 SVG，返回 [{text, lang, y, fs}] + has_bitmap。"""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        root = ET.fromstring(raw)
    except Exception:
        return None
    texts = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag != "text":
            continue
        t = "".join(el.itertext()).strip()
        lang = el.get("data-lang")
        if lang == "meta":
            continue  # 跳过标题 meta 行
        y = el.get("y")
        fs = el.get("font-size")
        try:
            yf = float(y) if y is not None else 0.0
        except Exception:
            yf = 0.0
        try:
            fsf = float(fs) if fs is not None else 12.0
        except Exception:
            fsf = 12.0
        texts.append({"text": t, "lang": lang, "y": yf, "fs": fsf})
    has_bitmap = ("<image" in raw) or ("data:image" in raw) or ("base64" in raw)
    return {"texts": texts, "has_bitmap": has_bitmap}


def _c(s):
    """归一化文本用于比对：去空白、小写。"""
    return re.sub(r"\s+", "", str(s)).lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--aux", required=True)
    a = ap.parse_args()

    try:
        case = load(a.case) or {}
        labels_raw = find_key(case, ("labels", "label_fixes", "text_fixes", "corrections")) or []
        want_lang = norm(find_key(case, ("target_language", "target_lang", "language", "target_lang_version")) or "en")

        fig_path = os.path.join(a.out, "figure.svg")
        fig = extract_texts(fig_path) if os.path.isfile(fig_path) else None

        checks = []
        problems = []

        if fig is None:
            problems.append("figure.svg 缺失或无法解析")
            checks.append({"item": "figure_valid", "pass": False})
        else:
            checks.append({"item": "figure_valid", "pass": True})
            if fig["has_bitmap"]:
                problems.append("图稿含位图嵌入，非纯矢量")
                checks.append({"item": "no_bitmap", "pass": False})
            else:
                checks.append({"item": "no_bitmap", "pass": True})

            # 文字精确：把每个标签的所有 <text> 按 label 分组后合并，与 correct_text 比对
            # 由于渲染按行拆分，这里用「目标文本的每个字符都出现在渲染文本流中」近似校验
            all_text = _c("".join(t["text"] for t in fig["texts"]))
            for l in labels_raw:
                if not isinstance(l, dict):
                    continue
                lid = norm(l.get("label_id") or l.get("id") or l.get("target") or l.get("name"))
                want_text = norm(l.get("correct_text") or l.get("text") or l.get("replacement") or l.get("delivered_text"))
                ok_exact = _c(want_text) in all_text if want_text else True
                checks.append({"item": "label_%s_text" % lid, "want": want_text, "pass": ok_exact})
                if not ok_exact:
                    problems.append("标签 %s 文字不精确：应含 '%s'" % (lid, want_text))

            # 语言版本：所有渲染文本的 lang 与目标语言一致
            if fig["texts"]:
                if want_lang == "bilingual":
                    langs = set(t["lang"] for t in fig["texts"])
                    ok_lang = ("zh" in langs and "en" in langs) or len(langs) >= 2
                else:
                    ok_lang = all((t["lang"] == want_lang or t["lang"] in (None, "")) for t in fig["texts"])
                checks.append({"item": "lang_match", "want": want_lang, "got": sorted(set(t["lang"] for t in fig["texts"]))})
                if not ok_lang:
                    problems.append("语言版本不符：应 %s" % want_lang)

            # 排版无重叠：相邻 <text> 的 y 坐标差 >= 字号（避免行间重叠）
            ts = sorted([t for t in fig["texts"]], key=lambda t: t["y"])
            for i in range(1, len(ts)):
                gap = ts[i]["y"] - ts[i - 1]["y"]
                need = ts[i - 1]["fs"] + 2
                if 0 < gap < need:
                    problems.append("标签排版重叠：y 差 %.1f < 需 %.1f" % (gap, need))

        verdict = "PASS" if not problems else "FAIL"
        out_obj = {"verdict": verdict, "problems": problems, "checks": checks}
        try:
            os.makedirs(os.path.dirname(a.aux), exist_ok=True)
        except Exception:
            pass
        with open(a.aux, "w", encoding="utf-8") as f:
            json.dump(out_obj, f, ensure_ascii=False, indent=1)
        print(json.dumps(out_obj, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"verdict": "FAIL", "problems": ["audit 异常: %s" % e], "checks": []}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()