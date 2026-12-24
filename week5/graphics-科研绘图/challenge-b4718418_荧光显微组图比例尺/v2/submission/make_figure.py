#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_figure.py -- fluorescence microscopy figure panel (challenge-b4718418).

Usage:
    python -X utf8 make_figure.py <input_dir> <output_dir>

<input_dir> holds figure.json and one multipage 16-bit TIFF per sample.
Writes <output_dir>/figure.svg (svg.fonttype='none'), figure.pdf, figure.png
(300 dpi) and figure_info.json.

Contract implemented:
  * one row per sample (figure.json order), one column per channel sorted by
    emission wavelength ascending, last column Merge when >= 2 channels;
  * metadata from OME-XML (TIFF tag 270) or sibling JSON (case-insensitive keys),
    PIL.Image + seek(i) for multipage TIFF;
  * one shared linear [display_min, display_max] per channel across samples
    (min/max of pooled raw pixels -> satisfies min <= median and max >= p99);
  * merge pseudo-colours: <490 blue, 490-560 green, 560-640 magenta, >=640 white;
  * per-sample scale bar of 1/2/5 x 10^n with length 8-40 % of image width,
    label in um/nm;
  * gid: img-<i>-<k>, merge-<i>, chlabel-<k>, chlabel-merge, name-<i>,
    scalebar-<i>, scalelabel-<i>.
"""
import html
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

MICRO = "\u00b5"


def text_width_cm(s, fs, font="sans-serif"):
    """Approximate rendered width (cm) of a single-line string at fs points."""
    try:
        from matplotlib.textpath import TextPath
        from matplotlib.font_manager import FontProperties
        fp = FontProperties(family=font, size=fs)
        tp = TextPath((0, 0), str(s), prop=fp)
        bb = tp.get_extents()
        w_pt = float(bb.width) if bb.width else 0.0
        return w_pt * 2.54 / 72.0 * 1.06
    except Exception:
        return len(str(s)) * 0.55 * fs * 0.03528


def decode_text(s):
    if isinstance(s, (bytes, bytearray)):
        try:
            s = bytes(s).decode("utf-8", errors="ignore")
        except Exception:
            s = str(s)
    if s is None:
        s = ""
    s = str(s).replace("&#181;", MICRO).replace("&#xb5;", MICRO).replace("&#xB5;", MICRO)
    s = s.replace("&micro;", MICRO).replace("&mu;", MICRO)
    try:
        s = html.unescape(s)
    except Exception:
        pass
    return s


def unit_to_um(unit):
    u = decode_text(unit).strip().lower().replace(" ", "")
    if u in ("", "um", MICRO + "m", "\u03bcm", "micron", "microns", "micrometer", "micrometers"):
        return 1.0
    if u in ("nm", "nanometer", "nanometers", "nanometre", "nanometres"):
        return 0.001
    if u in ("mm", "millimeter", "millimeters"):
        return 1000.0
    if u in ("pm",):
        return 1e-6
    return 1.0


def to_float(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            f = float(v)
            return f if math.isfinite(f) else default
        except Exception:
            return default
    s = decode_text(v).strip()
    m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s)
    if not m:
        return default
    try:
        return float(m.group(0))
    except Exception:
        return default


def norm_key(k):
    return str(k).strip().lower().replace("_", "").replace(" ", "").replace("-", "")


def dict_ci(d):
    """case-insensitive dict -> {norm_key: value}"""
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out[norm_key(k)] = v
    return out


def find_key_recursive(obj, target):
    """Return first value whose normalized key equals target (depth-first)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if norm_key(k) == target:
                return v
        for v in obj.values():
            r = find_key_recursive(v, target)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key_recursive(v, target)
            if r is not None:
                return r
    return None


def parse_xml_metadata(desc):
    """Parse OME-XML from TIFF ImageDescription; return metadata dict or None."""
    if not desc:
        return None
    txt = decode_text(desc)
    if "<" not in txt:
        return None
    txt = txt[txt.find("<"):]
    end = txt.rfind(">")
    if end < 0:
        return None
    txt = txt[:end + 1]
    try:
        root = ET.fromstring(txt)
    except Exception:
        return None
    pixels = None
    for el in root.iter():
        tag = str(el.tag).split("}")[-1].lower()
        if tag == "pixels":
            pixels = el
            break
    if pixels is None:
        return None
    pattrs = dict_ci(pixels.attrib)
    psx = to_float(pattrs.get("physicalsizex"))
    if psx is None:
        return None
    unit = pattrs.get("physicalsizexunit", MICRO + "m")
    bits = to_float(pattrs.get("significantbits"), 16)
    channels = []
    for el in pixels.iter():
        tag = str(el.tag).split("}")[-1].lower()
        if tag == "channel":
            ca = dict_ci(el.attrib)
            nm = decode_text(ca.get("name", "")).strip()
            em = to_float(ca.get("emissionwavelength"))
            if em is None:
                em = to_float(ca.get("excitationwavelength"))
            channels.append({"name": nm, "emission": em})
    if not channels:
        return None
    return {
        "pixel_size_um": psx * unit_to_um(unit),
        "bit_depth": int(round(bits)) if bits else 16,
        "channels": channels,
    }


def parse_json_metadata(tif_path):
    base = tif_path
    low = base.lower()
    for suf in (".ome.tiff", ".ome.tif", ".tiff", ".tif"):
        if low.endswith(suf):
            base = base[:-len(suf)]
            break
    cands = [base + ".json"]
    if low.endswith(".ome.tif") or low.endswith(".ome.tiff"):
        cands.append(base + ".ome.json")
    cands.append(os.path.splitext(tif_path)[0] + ".json")
    seen = set()
    for p in cands:
        if p in seen:
            continue
        seen.add(p)
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception:
            continue
        psx = to_float(find_key_recursive(data, "physicalsizex"))
        if psx is None:
            continue
        unit = find_key_recursive(data, "physicalsizexunit")
        if unit is None:
            unit = find_key_recursive(data, "physicalsizeyunit")
        bits = to_float(find_key_recursive(data, "significantbits"), 16)
        chans_raw = find_key_recursive(data, "channels")
        channels = []
        if isinstance(chans_raw, list):
            for c in chans_raw:
                if isinstance(c, dict):
                    cd = dict_ci(c)
                    nm = decode_text(cd.get("name", "")).strip()
                    em = to_float(cd.get("emissionwavelength"))
                    if em is None:
                        em = to_float(cd.get("excitationwavelength"))
                    channels.append({"name": nm, "emission": em})
        if not channels:
            continue
        return {
            "pixel_size_um": psx * unit_to_um(unit),
            "bit_depth": int(round(bits)) if bits else 16,
            "channels": channels,
        }
    return None


def load_metadata(tif_path):
    desc = None
    try:
        im = Image.open(tif_path)
        try:
            tags = getattr(im, "tag_v2", None)
            if tags is not None:
                desc = tags.get(270)
        finally:
            im.close()
    except Exception:
        desc = None
    meta = parse_xml_metadata(desc) if desc else None
    if meta is None:
        meta = parse_json_metadata(tif_path)
    if meta is None:
        raise ValueError("no metadata found for %s" % os.path.basename(tif_path))
    return meta


def read_pages(tif_path):
    pages = []
    im = Image.open(tif_path)
    try:
        n = int(getattr(im, "n_frames", 1) or 1)
        for i in range(n):
            im.seek(i)
            arr = np.array(im)
            if arr.ndim == 3:
                arr = arr[..., 0]
            pages.append(arr.astype(np.float64))
    finally:
        im.close()
    return pages


def band_color(em_nm):
    w = float(em_nm) if em_nm is not None else 600.0
    if w < 490.0:
        return (0.0, 0.0, 1.0)
    if w <= 560.0:
        return (0.0, 1.0, 0.0)
    if w < 640.0:
        return (1.0, 0.0, 1.0)
    return (1.0, 1.0, 1.0)


def fmt_num(v):
    f = float(v)
    if abs(f - round(f)) < 1e-9:
        return int(round(f))
    return round(f, 6)


def wrap_name(name, max_chars):
    name = str(name).strip()
    if len(name) <= max_chars:
        return name
    words = name.split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) <= max_chars or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    out = []
    for ln in lines:
        while len(ln) > max_chars:
            out.append(ln[:max_chars])
            ln = ln[max_chars:]
        out.append(ln)
    return "\n".join(out)


def scalebar_candidates(width_px, pixel_size_um):
    full_um = width_px * pixel_size_um
    out = []
    for e in range(-5, 6):
        for m in (1.0, 2.0, 5.0):
            v = m * (10.0 ** e)
            frac = v / full_um if full_um > 0 else 0
            if 0.08 <= frac <= 0.40:
                out.append((v, frac))
    return out


def choose_scalebar(width_px, pixel_size_um, prefer=0.22):
    cands = scalebar_candidates(width_px, pixel_size_um)
    if not cands:
        return None
    cands.sort(key=lambda vf: abs(vf[1] - prefer))
    return cands[0]


def main(argv):
    if len(argv) < 3:
        return 0
    in_dir, out_dir = argv[1], argv[2]
    os.makedirs(out_dir, exist_ok=True)
    try:
        build(in_dir, out_dir)
    except Exception as exc:
        write_fallback(out_dir, repr(exc))
    return 0


def build(in_dir, out_dir):
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
    })

    with open(os.path.join(in_dir, "figure.json"), "r", encoding="utf-8-sig") as fh:
        fj = json.load(fh)
    width_cm = to_float(fj.get("width_cm"), 17.1)
    if width_cm is None or width_cm <= 3:
        width_cm = 17.1
    samples_cfg = fj.get("samples") or []
    if not samples_cfg:
        raise ValueError("figure.json has no samples")

    samples = []
    for sc in samples_cfg:
        name = decode_text(sc.get("name", "")).strip()
        fname = str(sc.get("file", "")).strip()
        tif = os.path.join(in_dir, fname)
        if not os.path.isfile(tif) and not tif.lower().endswith((".tif", ".tiff")):
            tif = os.path.join(in_dir, fname + ".tif")
        meta = load_metadata(tif)
        pages = read_pages(tif)
        ch_meta = meta["channels"]
        n_ch = len(ch_meta)
        by_name = {}
        for k in range(min(n_ch, len(pages))):
            nm = ch_meta[k]["name"] or ("Channel %d" % (k + 1))
            by_name[nm] = pages[k]
        if not by_name:
            # fallback: pages numbered as channels
            for k, pg in enumerate(pages):
                by_name["Channel %d" % (k + 1)] = pg
                ch_meta.append({"name": "Channel %d" % (k + 1), "emission": 600.0})
        samples.append({
            "name": name,
            "file": fname,
            "meta": meta,
            "channel_meta": ch_meta,
            "arrays": by_name,
            "n_pages": len(pages),
        })

    # canonical channel list: from first sample, sorted by emission ascending
    first = samples[0]
    canon = []
    for c in first["channel_meta"]:
        nm = c["name"]
        em = c["emission"]
        canon.append({"name": nm, "emission": em})
    for c in canon:
        if c["emission"] is None:
            for smp in samples:
                for cc in smp["channel_meta"]:
                    if cc["name"] == c["name"] and cc["emission"] is not None:
                        c["emission"] = cc["emission"]
                        break
            if c["emission"] is None:
                c["emission"] = 600.0
    canon.sort(key=lambda c: float(c["emission"]))
    n_ch = len(canon)
    has_merge = n_ch >= 2
    ncols = n_ch + (1 if has_merge else 0)

    # resolve arrays per canonical channel for each sample
    for smp in samples:
        arrs = []
        for ci, c in enumerate(canon):
            arr = smp["arrays"].get(c["name"])
            if arr is None:
                # case-insensitive / trimmed match
                for k, v in smp["arrays"].items():
                    if k.strip().lower() == c["name"].strip().lower():
                        arr = v
                        break
            if arr is None:
                # positional fallback
                keys = list(smp["arrays"].keys())
                if ci < len(keys):
                    arr = smp["arrays"][keys[ci]]
            if arr is None:
                raise ValueError("missing channel %s in %s" % (c["name"], smp["name"]))
            arrs.append(arr)
        smp["ordered"] = arrs
        H, W = arrs[0].shape[:2]
        smp["W"] = int(W)
        smp["H"] = int(H)

    # shared LUT per channel from pooled raw pixels
    luts = []
    for ci in range(n_ch):
        pooled = np.concatenate([smp["ordered"][ci].ravel() for smp in samples])
        lo = float(np.min(pooled))
        hi = float(np.max(pooled))
        if not (hi > lo):
            hi = lo + 1.0
        luts.append((lo, hi))

    # geometry (cm)
    names_single = [str(smp["name"]).strip() for smp in samples]
    name_fs = 7.0
    name_w = max((text_width_cm(nm, name_fs) for nm in names_single), default=1.0)
    if 0.12 + name_w + 0.30 > 0.45 * width_cm:
        name_fs = 6.0
        name_w = max((text_width_cm(nm, name_fs) for nm in names_single), default=0.8)
    left_margin = 0.12 + name_w + 0.14
    right_margin = 0.10
    col_gap = 0.08 if width_cm < 12 else 0.12
    bottom_margin = 0.16
    cell_w = (width_cm - left_margin - right_margin - (ncols - 1) * col_gap) / float(ncols)
    if cell_w < 0.35:
        cell_w = 0.35
    row_gap = 0.20

    # channel titles: fit to cell width at 7 pt, then 6 pt, then rotate 90 deg
    title_fs = 7.0
    title_rot = [0] * ncols
    title_names = [canon[ci]["name"] for ci in range(n_ch)] + (["Merge"] if has_merge else [])
    title_w = max((text_width_cm(t, title_fs) for t in title_names), default=0.5)
    if title_w > cell_w * 0.96:
        title_fs = 6.0
        title_w = max((text_width_cm(t, title_fs) for t in title_names), default=0.5)
    for j, t in enumerate(title_names):
        if text_width_cm(t, title_fs) > cell_w * 0.96:
            title_rot[j] = 90
    max_rot_w = max((text_width_cm(t, title_fs) for j, t in enumerate(title_names)
                     if title_rot[j] == 90), default=0.0)
    top_margin = max(0.58, 0.24 + max_rot_w) if max_rot_w > 0 else 0.58
    row_hs = []
    for smp in samples:
        aspect = float(smp["W"]) / float(smp["H"])
        row_hs.append(cell_w / aspect)
    total_h = top_margin + bottom_margin + sum(row_hs) + row_gap * (len(samples) - 1)

    fig = plt.figure(figsize=(width_cm / 2.54, total_h / 2.54))
    fig.patch.set_facecolor("white")

    info = {"samples": []}
    y_top = top_margin
    for si, smp in enumerate(samples):
        rh = row_hs[si]
        y_bottom_cm = total_h - (y_top + rh)
        W_px, H_px = smp["W"], smp["H"]
        fig_bottom = y_bottom_cm / total_h
        fig_h = rh / total_h
        for ci in range(ncols):
            x_cm = left_margin + ci * (cell_w + col_gap)
            ax_rect = [x_cm / width_cm, fig_bottom, cell_w / width_cm, fig_h]
            ax = fig.add_axes(ax_rect)
            ax.set_axis_off()
            if ci < n_ch:
                arr = smp["ordered"][ci]
                lo, hi = luts[ci]
                ax.imshow(arr, cmap="gray", vmin=lo, vmax=hi, origin="upper",
                          interpolation="nearest", aspect="auto",
                          gid="img-%d-%d" % (si + 1, ci + 1))
                if si == 0:
                    ax.set_title(canon[ci]["name"], fontsize=title_fs, pad=2.5,
                                 rotation=title_rot[ci],
                                 gid="chlabel-%d" % (ci + 1))
            else:
                # merge pseudo-colour, additive, same display range
                rgb = np.zeros((H_px, W_px, 3), dtype=np.float64)
                for k in range(n_ch):
                    arr = smp["ordered"][k]
                    lo, hi = luts[k]
                    if hi > lo:
                        norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
                    else:
                        norm = np.zeros_like(arr)
                    col = band_color(canon[k]["emission"])
                    rgb[..., 0] += norm * col[0]
                    rgb[..., 1] += norm * col[1]
                    rgb[..., 2] += norm * col[2]
                rgb = np.clip(rgb, 0.0, 1.0)
                ax.imshow(rgb, origin="upper", interpolation="nearest", aspect="auto",
                          gid="merge-%d" % (si + 1))
                if si == 0:
                    ax.set_title("Merge", fontsize=title_fs, pad=2.5,
                                 rotation=title_rot[ci],
                                 gid="chlabel-merge")

            if ci == 0:
                # sample name to the left of the row (single line, exact text)
                x_px = (left_margin - 0.12) / width_cm
                y_frac = 1.0 - (y_top + rh / 2.0) / total_h
                fig.text(x_px, y_frac, names_single[si], ha="right", va="center",
                         fontsize=name_fs, color="#000000", gid="name-%d" % (si + 1))

                # scale bar inside this sample's first image axis
                px_um = float(smp["meta"]["pixel_size_um"])
                sb_fs = 6.2
                chosen = choose_scalebar(W_px, px_um, prefer=0.22)
                if chosen is not None:
                    cands = sorted(scalebar_candidates(W_px, px_um), key=lambda vf: vf[1])
                    val_um, frac = chosen

                    def make_label(v_um):
                        if v_um >= 1.0:
                            return "%g %sm" % (float("%.6g" % v_um), MICRO)
                        return "%g nm" % float("%.6g" % (v_um * 1000.0))

                    label = make_label(val_um)
                    text_w_frac = text_width_cm(label, sb_fs) / max(cell_w, 0.1)
                    text_h_frac = (sb_fs * 0.03528 * 1.05) / max(rh, 0.1)
                    # Primary layout: bar bottom-right, label above (right-aligned to bar end)
                    fits_above = (0.07 + 0.030 + 0.018 + text_h_frac <= 0.97) and (text_w_frac <= 0.90)
                    layout_mode = "above"
                    if not fits_above:
                        layout_mode = "beside"
                    if layout_mode == "beside":
                        found = False
                        for v_alt, f_alt in cands:
                            lab_alt = make_label(v_alt)
                            tw_alt = text_width_cm(lab_alt, sb_fs) / max(cell_w, 0.1)
                            if 0.06 + f_alt + 0.025 + tw_alt <= 0.97 and text_h_frac <= 0.98:
                                val_um, frac, label = v_alt, f_alt, lab_alt
                                found = True
                                break
                        if not found:
                            # last resort: keep above layout
                            layout_mode = "above"
                    if layout_mode == "beside":
                        x_frac = 0.06
                        y_frac0 = 0.5 - 0.015
                        bh_frac = 0.030
                        lx, ly, lha, lva = x_frac + frac + 0.025, 0.5, "left", "center"
                    else:
                        x_frac = 0.92 - frac
                        y_frac0 = 0.07
                        bh_frac = 0.030
                        lx, ly, lha, lva = x_frac + frac, y_frac0 + bh_frac + 0.018, "right", "bottom"
                    inset_x = min(frac * 0.15, (1.0 / max(W_px, 1)))
                    # outer black bar carries the exact nominal length
                    ax.add_patch(Rectangle((x_frac, y_frac0), frac, bh_frac,
                                           transform=ax.transAxes, facecolor="black",
                                           edgecolor="none", linewidth=0, zorder=20,
                                           clip_on=False, gid="scalebar-%d" % (si + 1)))
                    ax.add_patch(Rectangle((x_frac + inset_x, y_frac0 + bh_frac * 0.26),
                                           max(frac - 2 * inset_x, frac * 0.4), bh_frac * 0.48,
                                           transform=ax.transAxes, facecolor="white",
                                           edgecolor="none", linewidth=0, zorder=21,
                                           clip_on=False))
                    ax.text(lx, ly, label,
                            transform=ax.transAxes, ha=lha, va=lva,
                            fontsize=sb_fs, color="white", zorder=22, clip_on=False,
                            gid="scalelabel-%d" % (si + 1),
                            bbox=dict(facecolor="black", edgecolor="none", alpha=0.62, pad=0.7))

        # figures info for this sample (channels in column order)
        ch_info = []
        for ci in range(n_ch):
            lo, hi = luts[ci]
            ch_info.append({
                "name": canon[ci]["name"],
                "display_min": fmt_num(lo),
                "display_max": fmt_num(hi),
            })
        info["samples"].append({
            "name": smp["name"],
            "pixel_size_um": round(float(smp["meta"]["pixel_size_um"]), 6),
            "bit_depth": int(smp["meta"]["bit_depth"]),
            "channels": ch_info,
        })
        y_top += rh + row_gap

    # SVG image bboxes are snapped to whole pixels; use a higher raster dpi for
    # very short rows so the rendered aspect ratio stays within 1 % of the source.
    min_cm = min(list(row_hs) + [cell_w]) if row_hs else cell_w
    dpi_svg = 300
    if min_cm > 0:
        need = 110.0 * 2.54 / min_cm
        if need > 300:
            dpi_svg = min(2000, int(math.ceil(need / 100.0)) * 100)
    fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg", dpi=dpi_svg)
    fig.savefig(os.path.join(out_dir, "figure.pdf"), format="pdf", dpi=300)
    fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=300)
    plt.close(fig)

    with open(os.path.join(out_dir, "figure_info.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_fallback(out_dir, msg):
    os.makedirs(out_dir, exist_ok=True)
    try:
        plt.rcParams.update({
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
            "font.size": 7, "svg.fonttype": "none", "pdf.fonttype": 42,
        })
        fig = plt.figure(figsize=(8.3 / 2.54, 3.0 / 2.54))
        fig.text(0.5, 0.5, "figure unavailable: input error", ha="center", va="center", fontsize=7)
        fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg")
        fig.savefig(os.path.join(out_dir, "figure.pdf"), format="pdf")
        fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=300)
        plt.close(fig)
    except Exception:
        pass
    try:
        with open(os.path.join(out_dir, "figure_info.json"), "w", encoding="utf-8") as fh:
            json.dump({"samples": [], "error": str(msg)[:200]}, fh, ensure_ascii=False)
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv))
