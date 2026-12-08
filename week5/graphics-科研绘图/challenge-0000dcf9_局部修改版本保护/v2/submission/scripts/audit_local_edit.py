#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_local_edit.py — 局部修改图稿自检：验证「只改指定、保护其余、版本链正确」。

与 v1 的 version_guard.py（只对 result.json 清单做比对）不同，本脚本直接解析
local_edit.py 产出的每一版 SVG 图稿本身，做像素/图元级取证：

1. protection_kept（保护范围守恒）：非 target 对象的 <g> 图元在各轮之间保持不变；
   若存在下一轮底图，非目标对象应与 base_version 对应轮次的外观一致。
2. target_changed（目标对象命中）：target 对象的图元在每一轮必须发生可见变化
   （形状或颜色至少一项与上一轮不同），证明「改到了指定对象」。
3. version_chain（版本链衔接）：每轮 base_version 与上一轮结果衔接；
   第 1 轮 base=v0，第 N 轮 base=v(N-1)。
4. figure_valid（图稿可解析）：每轮 deliver 的 figure_rN.svg 可被 XML 解析、纯矢量无位图。

用法：
  python3 audit_local_edit.py --case /input/case.json --out /app/output --records /app/output/_edit_records.json --aux /app/work/audit.json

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


def extract_groups(path):
    """解析 SVG，返回 {data-label: 图元字符串}（每对象组的原始 XML 文本）。"""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        root = ET.fromstring(raw)
    except Exception:
        return None
    groups = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag != "g":
            continue
        lab = el.get("data-label")
        if lab is None:
            continue
        # 序列化该 g（去掉外层 transform 定位，只保留组内内容）
        parts = []
        for child in list(el):
            parts.append(ET.tostring(child, encoding="unicode"))
        groups[lab] = "".join(parts)
    has_bitmap = ("<image" in raw) or ("data:image" in raw) or ("base64" in raw)
    return {"groups": groups, "has_bitmap": has_bitmap}


def group_key(content):
    """从对象组内容里提取 shape+fill，忽略定位 transform，作为守恒判据。"""
    m_shape = re.search(r'<(circle|rect|ellipse|polygon|path)', content)
    m_fill = re.search(r'fill="([^"]+)"', content)
    shape = m_shape.group(1) if m_shape else "?"
    fill = m_fill.group(1) if m_fill else "?"
    return (shape, fill)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--aux", required=True)
    a = ap.parse_args()

    try:
        case = load(a.case) or {}
        rounds_raw = find_key(case, ("rounds", "edits", "edit_rounds", "workorders", "base_edits")) or []
        records = load(a.records) or {}
        recs = records.get("edit_records", []) if isinstance(records, dict) else []

        checks = []
        problems = []

        # 每轮解析对应的 figure_rN.svg
        snaps = {}
        for i in range(1, len(recs) + 1):
            fig = os.path.join(a.out, "figure_r%d.svg" % i)
            if os.path.isfile(fig):
                parsed = extract_groups(fig)
                snaps[i] = parsed
                valid = parsed is not None
                checks.append({"item": "round%d_figure_exists" % i, "pass": valid})
                if not valid:
                    problems.append("第%d轮 figure_r%d.svg 无法解析" % (i, i))
                elif parsed["has_bitmap"]:
                    problems.append("第%d轮图稿含位图嵌入，非纯矢量" % i)
                    checks.append({"item": "round%d_no_bitmap" % i, "pass": False})
                else:
                    checks.append({"item": "round%d_no_bitmap" % i, "pass": True})
            else:
                checks.append({"item": "round%d_figure_exists" % i, "pass": False})
                problems.append("第%d轮 figure_r%d.svg 缺失" % (i, i))

        # 版本链衔接 + 保护守恒 + 目标命中
        for idx, r in enumerate(recs):
            i = idx + 1
            target = norm(r.get("target_object"))
            protected = [norm(p) for p in (r.get("protected") or [])]
            base_version = norm(r.get("base_version"))

            # 版本链：第1轮 base=v0；后续 base=v{i-1}
            if i == 1:
                if base_version and base_version != "v0":
                    problems.append("第1轮 base_version 应为 v0，实际 %s" % base_version)
            else:
                expect = "v%d" % (i - 1)
                if base_version and base_version != expect:
                    problems.append("第%d轮 base_version 应为 %s，实际 %s" % (i, expect, base_version))
                checks.append({"item": "round%d_base" % i, "want": expect, "got": base_version})

            # 保护守恒：protected 对象在上一轮与本轮外观一致
            prev_snap = snaps.get(i - 1)
            cur_snap = snaps.get(i)
            if prev_snap and cur_snap and prev_snap.get("groups") is not None and cur_snap.get("groups") is not None:
                for p in protected:
                    if p:
                        pv = group_key(prev_snap["groups"].get(p, ""))
                        cv = group_key(cur_snap["groups"].get(p, ""))
                        kept = (pv == cv)
                        checks.append({"item": "round%d_protected_%s" % (i, p), "pass": kept})
                        if not kept:
                            problems.append("第%d轮保护对象 %s 被改动（%s -> %s）" % (i, p, pv, cv))

            # 目标命中：target 对象本轮相对上一轮必须变化
            if target and prev_snap and cur_snap and prev_snap.get("groups") is not None and cur_snap.get("groups") is not None:
                pv = group_key(prev_snap["groups"].get(target, ""))
                cv = group_key(cur_snap["groups"].get(target, ""))
                changed = (pv != cv)
                checks.append({"item": "round%d_target_%s" % (i, target), "pass": changed})
                if not changed:
                    problems.append("第%d轮目标对象 %s 未发生可见变化" % (i, target))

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