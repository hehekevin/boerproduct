#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case_probe.py — G01 系列图素材与风格统一 Step 0：输入发现 + 输出契约解析 + 落结果骨架。

只读 /input（或 --input 指定目录），递归发现：
  case.json / task.md / style.json / assets_map.json / terms.csv / 系列图 SVG / 素材 SVG
宽容解析 output_contract（list、dict、嵌套 dict、字符串、字符串数组均可），
写出 <work>/case_index.json，并在 <out>/result.json 先落一份可解析骨架。
退出码恒 0；任何问题记入 notes / errors，不中断交付。
仅标准库。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

VERSION = "2.0"

STYLE_NAMES = {"style.json", "styles.json", "style_rules.json", "style-rules.json", "style_config.json",
               "visual_style.json", "visual_rules.json", "design_tokens.json"}
ASSET_MAP_NAMES = {"assets_map.json", "asset_map.json", "assets-map.json", "asset-mapping.json",
                   "assets.json", "materials.json", "material_map.json", "object_assets.json"}
CASE_NAMES = {"case.json", "case_input.json", "input.json", "task_case.json", "meta.json"}

BASE_FIELDS = ["case_id", "status", "result", "evidence", "uncertainties"]
DEFAULT_CONTRACT = ["style_config", "unified_figures", "asset_mapping", "compliance_checks", "exceptions"]

PALETTE_KEYS = {"palette", "colors", "colours", "color_palette", "colour_palette", "color_scheme",
                "colour_scheme", "swatches", "色板", "配色", "调色板", "色表"}
FONT_KEYS = {"fonts", "font", "typography", "font_family", "font_families", "font_family_", "text_styles",
             "text_style", "字体"}
ASSET_KEYS_HINT = {"asset_mapping", "asset_map", "assets", "materials", "object_assets", "asset_assignment",
                   "素材", "素材映射", "对象素材"}


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def norm_name(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                txt = f.read()
            m = re.search(r"\{.*", txt, re.S)
            return json.loads(m.group(0)) if m else None
        except Exception:
            return None


def save_json(path, obj):
    try:
        d = os.path.dirname(os.path.abspath(path))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def file_sha256(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def walk_files(root, max_files=500, max_depth=6):
    out = []
    if not root or not os.path.isdir(root):
        return out
    skip_dirs = {"node_modules", ".git", "__pycache__", ".venv", "venv", "submission"}
    root_abs = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root_abs):
        rel_depth = os.path.relpath(dirpath, root_abs).count(os.sep)
        if rel_depth >= max_depth:
            dirnames[:] = []
        dirnames[:] = [d for d in sorted(dirnames)
                       if d.lower() not in skip_dirs and not d.startswith(".")
                       and not (dirpath == root_abs and d in ("output", "work", "out"))]
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            out.append(p)
            if len(out) >= max_files:
                return out
    return out


def resolve_input_root(input_dir=None):
    if input_dir:
        try:
            if os.path.isdir(input_dir):
                return os.path.abspath(input_dir)
        except Exception:
            pass
        return None
    cands = ["/input", "/app/input", os.path.join(os.getcwd(), "input"), "/workspace/input", os.getcwd()]
    for c in cands:
        try:
            if c and os.path.isdir(c) and walk_files(c, max_files=5, max_depth=3):
                return os.path.abspath(c)
        except Exception:
            continue
    return None


def _field_name(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for k in ("name", "field", "key", "id", "path"):
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def norm_fields(raw):
    out = []
    if raw is None:
        return out
    if isinstance(raw, str):
        for part in re.split(r"[,\n;\s]+", raw):
            if part.strip():
                out.append(part.strip())
    elif isinstance(raw, list):
        for it in raw:
            n = _field_name(it)
            if n:
                out.append(n)
    elif isinstance(raw, dict):
        for k in ("fields", "required", "required_fields", "keys", "properties", "outputs"):
            if k in raw and isinstance(raw[k], (list, dict)):
                return norm_fields(raw[k])
        for k, v in raw.items():
            if isinstance(k, str) and k.strip() and not str(k).startswith("_"):
                out.append(k.strip())
    return out


def extract_contract(case_obj):
    """返回 (fields, source)。宽容识别多种契约排布。"""
    if not isinstance(case_obj, dict):
        return [], None
    for key in ("output_contract", "outputContract", "output_contract_fields", "contract",
                "required_outputs", "required_fields", "output_requirements", "output_schema"):
        if key in case_obj:
            f = norm_fields(case_obj[key])
            if f:
                return f, key
    # 嵌套：result_schema / outputs.contract
    for key in ("result_schema", "result_contract", "outputs"):
        v = case_obj.get(key)
        if isinstance(v, dict):
            for k2 in ("contract", "required_fields", "fields", "output_contract"):
                if k2 in v:
                    f = norm_fields(v[k2])
                    if f:
                        return f, key + "." + k2
    return [], None


def extract_pairs(node, loose=False):
    """从 assets_map / case 内嵌素材映射中提取 (对象, 素材) 对，宽容多种结构。"""
    pairs = []

    def looks_asset(v):
        s = str(v).strip().lower()
        return s.endswith(".svg") or "/" in s or "\\" in s

    def rec(n, parent_key=None):
        if isinstance(n, dict):
            obj = None
            asset = None
            for k in ("object", "object_name", "object_id", "target", "label", "entity", "对象", "名称"):
                if isinstance(n.get(k), str) and n.get(k).strip():
                    obj = n[k].strip()
                    break
            for k in ("asset", "asset_file", "file", "path", "svg", "source", "material", "filename",
                      "icon", "src", "素材", "文件"):
                if isinstance(n.get(k), str) and n.get(k).strip():
                    asset = n[k].strip()
                    break
            if obj and asset and obj != asset:
                pairs.append((obj, asset))
            elif asset and parent_key:
                pairs.append((str(parent_key).strip(), asset))
            for k, v in n.items():
                if isinstance(v, str):
                    ks = str(k).strip()
                    vs = v.strip()
                    if not vs or not ks:
                        continue
                    if looks_asset(vs) and ks.lower() not in (
                            "object", "object_name", "target", "label", "entity", "file", "path", "svg",
                            "asset", "source", "filename", "素材", "文件"):
                        pairs.append((ks, vs))
                    elif looks_asset(ks) and not looks_asset(vs):
                        pairs.append((vs, ks))
                    elif loose and not looks_asset(vs) and ks.lower() not in (
                            "object", "object_name", "target", "label", "entity", "file", "path", "svg",
                            "asset", "source", "filename", "素材", "文件", "name", "id", "note", "notes"):
                        pairs.append((ks, vs))
                elif isinstance(v, (dict, list)):
                    rec(v, k)
        elif isinstance(n, list):
            for it in n:
                if isinstance(it, str):
                    for sep in (":", "=", "->", "→"):
                        if sep in it:
                            a, b = it.split(sep, 1)
                            if a.strip() and b.strip() and looks_asset(b):
                                pairs.append((a.strip(), b.strip()))
                            break
                else:
                    rec(it, parent_key)
        return

    rec(node, None)
    seen = set()
    out = []
    for a, b in pairs:
        a, b = str(a).strip(), str(b).strip()
        key = (a.lower(), b.lower())
        if a and b and key not in seen:
            seen.add(key)
            out.append((a, b))
    return out


def _looks_style_obj(obj):
    if not isinstance(obj, dict):
        return False
    keys = set(str(k).lower() for k in obj.keys())
    return bool(keys & PALETTE_KEYS or keys & FONT_KEYS or
                {"style", "styles", "style_rules", "style_rules_", "stroke", "strokes",
                 "object_styles", "icons", "stroke_width", "font_size", "palette"} & keys)


def _looks_case_obj(obj):
    if not isinstance(obj, dict):
        return False
    keys = set(str(k).lower() for k in obj.keys())
    return bool({"case_id", "caseid", "output_contract", "outputcontract", "contract",
                 "figures", "series", "files"} & keys)


def discover(input_dir=None, case_id=None, notes=None):
    notes = notes if notes is not None else []
    errors = []
    root = resolve_input_root(input_dir)
    index = {
        "version": VERSION,
        "probe_at": now_iso(),
        "input_root": root,
        "case_id": case_id or "unknown-case",
        "case_id_requested": case_id,
        "case_json": None,
        "task_md": None,
        "style_json": None,
        "assets_map_json": None,
        "terms_csv": None,
        "figures": [],
        "asset_files": [],
        "assets_expected": [],
        "asset_mapping_raw": [],
        "contract_fields": [],
        "contract_source": "inferred",
        "contract_raw": None,
        "case_embedded": {"style": None, "asset_mapping": None, "instructions": []},
        "all_files": [],
        "notes": notes,
        "errors": errors,
    }
    if not root:
        notes.append("未找到可读输入目录（已试 /input、/app/input、cwd/input、cwd），使用默认契约与空输入")
        index["contract_fields"] = list(BASE_FIELDS) + list(DEFAULT_CONTRACT)
        index["notes"].append("输入目录缺失：无法读取图稿；仍产出合法 result.json")
        return index

    files = walk_files(root)
    index["all_files"] = [os.path.relpath(f, root).replace("\\", "/") for f in files]
    svgs, jsons, csvs, mds = [], [], [], []
    for p in files:
        low = p.lower()
        if low.endswith(".svg"):
            svgs.append(p)
        elif low.endswith(".json"):
            jsons.append(p)
        elif low.endswith(".csv"):
            csvs.append(p)
        elif low.endswith((".md", ".txt")):
            mds.append(p)
        if os.path.basename(low) == "task.md":
            index["task_md"] = p

    # 1) 解析 JSON：case / style / assets_map
    case_obj = None
    case_candidates = []
    for p in jsons:
        base = os.path.basename(p).lower()
        obj = load_json(p)
        if obj is None:
            continue
        if base in CASE_NAMES or (base.startswith("case") and base.endswith(".json")):
            case_candidates.append((p, obj))
        elif case_obj is None and _looks_case_obj(obj) and not _looks_style_obj(obj):
            case_candidates.append((p, obj))
    if case_candidates:
        # 优先 /input/case.json 或最浅路径
        case_candidates.sort(key=lambda c: (0 if os.path.basename(c[0]).lower() == "case.json" else 1,
                                            len(c[0])))
        index["case_json"], case_obj = case_candidates[0][0], case_candidates[0][1]
        if len(case_candidates) > 1:
            index["ambiguous_case_files"] = [c[0] for c in case_candidates]
            notes.append("发现多个候选 case 文件，已选 %s" % os.path.basename(index["case_json"]))

    style_candidates = []
    assets_map_candidates = []
    for p in jsons:
        if p == index["case_json"]:
            continue
        base = os.path.basename(p).lower()
        obj = load_json(p)
        if obj is None:
            continue
        if base in STYLE_NAMES or (_looks_style_obj(obj) and not extract_contract(obj)[0]):
            style_candidates.append((p, obj))
        elif base in ASSET_MAP_NAMES or set(str(k).lower() for k in (obj.keys() if isinstance(obj, dict) else [])) & ASSET_KEYS_HINT:
            assets_map_candidates.append((p, obj))
    if style_candidates:
        style_candidates.sort(key=lambda c: (0 if os.path.basename(c[0]).lower() == "style.json" else 1, len(c[0])))
        index["style_json"], style_obj = style_candidates[0]
        index["_style_obj"] = style_obj
        if len(style_candidates) > 1:
            notes.append("发现多个候选样式文件，已选 %s" % os.path.basename(index["style_json"]))
    if assets_map_candidates:
        assets_map_candidates.sort(key=lambda c: len(c[0]))
        index["assets_map_json"], amap_obj = assets_map_candidates[0]
        index["_assets_map_obj"] = amap_obj

    # 2) case_id 与契约
    if isinstance(case_obj, dict):
        raw = index["contract_raw"] = case_obj.get("output_contract", case_obj.get("outputContract"))
        fields, src = extract_contract(case_obj)
        if fields:
            index["contract_fields"] = fields
            index["contract_source"] = src or "case"
        for k in ("case_id", "caseId", "id"):
            v = case_obj.get(k)
            if isinstance(v, (str, int)) and str(v).strip() and (not case_id or str(v) == str(case_id)):
                index["case_id"] = str(v).strip()
                break
        # case 内嵌 style / asset_mapping / instructions
        emb = index["case_embedded"]
        for k in ("style", "styles", "style_rules", "style_config", "visual_rules", "visual_style"):
            if k in case_obj and case_obj[k] is not None:
                emb["style"] = case_obj[k]
                if not isinstance(case_obj[k], (str, int, float)):
                    break
        for k in ("asset_mapping", "asset_map", "assets", "assets_map", "materials", "object_assets"):
            if k in case_obj and case_obj[k] not in (None, [], {}):
                emb["asset_mapping"] = case_obj[k]
                break
        for k in ("case_specific_instruction", "instruction", "instructions", "requirements", "rules",
                  "style_rules_text", "notes", "description", "background"):
            if isinstance(case_obj.get(k), (str, list)):
                emb["instructions"].append({k: case_obj[k]})
        # 参考图稿列表（如 files/figures/series）
        listed = None
        for k in ("figures", "files", "series", "series_files", "inputs", "drawings", "images"):
            v = case_obj.get(k)
            if isinstance(v, list) and v:
                listed = v
                break
        index["_listed_files"] = listed
    elif case_id:
        index["case_id"] = case_id

    # 3) 素材映射：assets_map.json 优先，其次 case 内嵌
    raw_map = index.pop("_assets_map_obj", None)
    pairs = []
    if raw_map is not None:
        pairs = extract_pairs(raw_map, loose=isinstance(raw_map, dict))
    if not pairs and index["case_embedded"].get("asset_mapping") is not None:
        pairs = extract_pairs(index["case_embedded"]["asset_mapping"], loose=False)
    if not pairs and raw_map is None:
        # 兜底：case 里直接放了 assets_map 路径
        if isinstance(case_obj, dict):
            for k in ("assets_map", "assets_map_path", "assets_map_file"):
                v = case_obj.get(k)
                if isinstance(v, str) and v.lower().endswith(".json"):
                    cand = os.path.join(root, v) if not os.path.isabs(v) else v
                    if os.path.isfile(cand):
                        pairs = extract_pairs(load_json(cand) or {}, loose=True)
                        index["assets_map_json"] = cand
                        break
    index["asset_mapping_raw"] = [{"object": a, "asset": b} for a, b in pairs]

    # 4) terms.csv
    if csvs:
        csvs.sort(key=lambda p: (0 if "term" in os.path.basename(p).lower() or "gloss" in os.path.basename(p).lower() else 1,
                                 len(p)))
        index["terms_csv"] = csvs[0]
        if len(csvs) > 1:
            notes.append("发现多个 CSV，已选首个作为术语表：%s" % os.path.basename(csvs[0]))

    # 5) SVG 分类：素材 vs 系列图稿
    svg_by_stem = {}
    for p in svgs:
        svg_by_stem.setdefault(norm_name(os.path.splitext(os.path.basename(p))[0]), []).append(p)
    asset_paths = {}
    for obj, ref in pairs:
        ref_n = norm_name(os.path.splitext(os.path.basename(ref.replace("\\", "/")))[0])
        cand = None
        rp = ref.replace("\\", "/")
        for base in (root, os.path.dirname(root)):
            cand_try = os.path.join(base, rp)
            if os.path.isfile(cand_try):
                cand = cand_try
                break
        if cand is None and ref_n in svg_by_stem:
            cand = svg_by_stem[ref_n][0]
        if cand is None and norm_name(obj) in svg_by_stem:
            cand = svg_by_stem[norm_name(obj)][0]
        if cand:
            asset_paths[os.path.abspath(cand)] = {"object": obj, "ref": ref,
                                                  "stem": os.path.splitext(os.path.basename(cand))[0]}
        else:
            index["assets_expected"].append({"object": obj, "asset": ref, "missing": True})
            notes.append("素材映射的对象 %s → %s 未找到对应 SVG 文件（运行时保留占位并记 exceptions）" % (obj, ref))
    if not asset_paths:
        # 无映射时：被其它 SVG 通过 href 引用的 SVG 也视为素材；assets/materials 目录下的 SVG 视为素材
        refs = set()
        for p in svgs:
            try:
                txt = open(p, "r", encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            for m in re.finditer(r'href\s*=\s*["\']([^"\']+\.svg)["\']', txt):
                refs.add(norm_name(os.path.splitext(os.path.basename(m.group(1)))[0]))
        for p in svgs:
            parts = set(x.lower() for x in os.path.dirname(p).replace("\\", "/").split("/"))
            stem = norm_name(os.path.splitext(os.path.basename(p))[0])
            if parts & {"assets", "asset", "materials", "material", "library", "icons", "symbols"} or stem in refs:
                asset_paths[os.path.abspath(p)] = {"object": stem, "ref": os.path.basename(p),
                                                   "stem": os.path.splitext(os.path.basename(p))[0]}

    listed = index.pop("_listed_files", None)
    figure_paths = []
    if listed:
        for it in listed:
            ref = it if isinstance(it, str) else None
            if not ref and isinstance(it, dict):
                for k in ("path", "file", "src", "name"):
                    if isinstance(it.get(k), str):
                        ref = it[k]
                        break
            if not ref or not ref.lower().endswith(".svg"):
                continue
            ref_clean = ref.replace("\\", "/").lstrip("/")
            cand = None
            for base in (root, os.path.dirname(root)):
                t = os.path.join(base, ref_clean)
                if os.path.isfile(t):
                    cand = t
                    break
            if cand is None:
                stem_n = norm_name(os.path.splitext(os.path.basename(ref_clean))[0])
                if stem_n in svg_by_stem:
                    cand = svg_by_stem[stem_n][0]
            if cand and os.path.abspath(cand) not in asset_paths and cand not in figure_paths:
                figure_paths.append(os.path.abspath(cand))
    for p in svgs:
        ap = os.path.abspath(p)
        if ap in asset_paths:
            continue
        if ap not in figure_paths:
            figure_paths.append(ap)

    index["figures"] = [{
        "figure_id": os.path.splitext(os.path.basename(p))[0],
        "stem": os.path.splitext(os.path.basename(p))[0],
        "src": p,
        "rel": os.path.relpath(p, root).replace("\\", "/"),
        "sha256": file_sha256(p),
    } for p in figure_paths]
    index["asset_files"] = [{
        "object": v["object"],
        "ref": v["ref"],
        "stem": v["stem"],
        "src": ap,
        "rel": os.path.relpath(ap, root).replace("\\", "/"),
        "sha256": file_sha256(ap),
    } for ap, v in asset_paths.items()]

    # 6) 契约补全
    if not index["case_json"] and not case_id:
        # 目录名兜底作 case_id（如 cases/01-03）
        parent = os.path.basename(os.path.dirname(root)) if os.path.basename(root).lower() in ("input", "inputs") else os.path.basename(root)
        if parent:
            index["case_id"] = parent
    fields = index["contract_fields"]
    merged = []
    for f in list(fields) + list(BASE_FIELDS) + list(DEFAULT_CONTRACT):
        if f and f not in merged:
            merged.append(f)
    if not fields:
        index["contract_source"] = "inferred"
    index["contract_fields"] = merged
    index["contract_fields_from_case"] = list(fields)
    if not index["figures"]:
        index["errors"].append("输入目录中未发现任何系列图 SVG 文件")
    style_obj = index.pop("_style_obj", None)
    index["style_present"] = bool(index.get("style_json") or index["case_embedded"].get("style"))
    index["_style_obj_loaded"] = style_obj is not None
    index["counts"] = {
        "figures": len(index["figures"]),
        "asset_files": len(index["asset_files"]),
        "assets_expected": len(index["assets_expected"]),
        "json_files": len(jsons),
        "csv_files": len(csvs),
        "svg_files": len(svgs),
    }
    return index


def empty_contract_value(field):
    f = str(field).lower()
    if any(k in f for k in ("exception", "uncertain", "evidence", "unified_figures", "figures", "files",
                            "deliverables", "assets_used", "terms_applied", "previews", "issues", "warnings",
                            "unresolved")):
        return []
    if any(k in f for k in ("config", "mapping", "checks", "result", "status", "summary", "meta")):
        return {}
    return {}


def build_skeleton(index, stage="probe"):
    fields = index.get("contract_fields") or (BASE_FIELDS + DEFAULT_CONTRACT)
    core = {}
    for f in fields:
        core[f] = empty_contract_value(f)
    core.update({
        "case_id": index.get("case_id") or "unknown-case",
        "status": "partial",
        "style_config": {},
        "unified_figures": [],
        "asset_mapping": {},
        "compliance_checks": {},
        "exceptions": [],
    })
    top = {
        "case_id": core["case_id"],
        "status": "partial",
        "result": dict(core),
        "evidence": [],
        "uncertainties": [{
            "type": "skeleton",
            "note": "Step 0 骨架：由 case_probe 写入；后续步骤将回填 figure 产物、样式配置与校验结果",
            "at": now_iso(),
        }],
        "changelog": [{"step": stage, "note": "case_probe %s 落骨架：case_id=%s figures=%d contract=%d" % (
            VERSION, core["case_id"], len(index.get("figures") or []), len(fields)), "at": now_iso()}],
    }
    for f in fields:
        if f not in top:
            top[f] = core.get(f, empty_contract_value(f))
    return top


def probe(input_dir=None, work=None, out=None, case_id=None, write=True):
    notes = []
    index = discover(input_dir=input_dir, case_id=case_id, notes=notes)
    index["work_dir"] = work
    index["out_dir"] = out
    if write:
        if work:
            save_json(os.path.join(work, "case_index.json"), index)
        if out:
            skel = build_skeleton(index, "probe")
            save_json(os.path.join(out, "result.json"), skel)
    return index


def main():
    ap = argparse.ArgumentParser(description="G01 case probe")
    ap.add_argument("--input", default=None)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--no-write", action="store_true")
    a, _unknown = ap.parse_known_args()
    try:
        idx = probe(a.input, a.work, a.out, a.case_id, write=not a.no_write)
        print(json.dumps({
            "ok": True, "version": VERSION, "case_id": idx.get("case_id"),
            "input_root": idx.get("input_root"),
            "figures": [f["figure_id"] for f in idx.get("figures", [])],
            "asset_files": [x["stem"] for x in idx.get("asset_files", [])],
            "style_json": os.path.basename(idx["style_json"]) if idx.get("style_json") else None,
            "assets_map": bool(idx.get("asset_mapping_raw")),
            "terms_csv": os.path.basename(idx["terms_csv"]) if idx.get("terms_csv") else None,
            "contract_fields": idx.get("contract_fields"),
            "contract_source": idx.get("contract_source"),
            "notes": idx.get("notes"),
        }, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
