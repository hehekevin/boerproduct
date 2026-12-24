#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plot_cycles.py -- charge/discharge curves + cycling performance (challenge-c855eb23).

Usage:
    python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>

Writes <output_dir>/figure.svg (svg.fonttype='none') and figure.png.
Contract implemented:
  * robust column detection (cycle column aliases; step-type column optional,
    fallback to current sign; unit parsed from column name; single capacity
    column reset per step or separate charge/discharge capacity columns);
  * CC + CV steps of the same half cycle are concatenated from 0 specific
    capacity, rest segments are removed;
  * only cycles truly present are drawn; missing cycles / missing halves are
    skipped without leftover labels or retention/CE points;
  * retention (retention_base_cycle, retention_of) and coulombic efficiency
    (coulombic_efficiency) computed per request;
  * gid: chg-<n>, dchg-<n>, cyclabel-<n> (legend text), retention, ce.
"""
import json
import math
import os
import re
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd",
           "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]


# ---------------------------------------------------------------- column parsing
def norm_col(c):
    return re.sub(r"[\s_]+", " ", str(c).strip().lower())


def pick_unit(col, mapping, default):
    s = str(col).strip().lower().replace(" ", "")
    for m in re.finditer(r"[\(\[/_]([a-z\u00b5\u03bc\.]+)[\)\]]?", s):
        tok = m.group(1).strip(".")
        if tok in mapping:
            return mapping[tok]
    return default


VOLT_UNITS = {"mv": "mV", "v": "V"}
CURR_UNITS = {"ma": "mA", "a": "A"}
CAP_UNITS = {"mah": "mAh", "ma.h": "mAh", "ah": "Ah", "a.h": "Ah", "ua.h": "uAh", "\u00b5ah": "uAh"}


def find_cycle_col(header):
    exact = ["cycle id", "cycle_index", "cycleindex", "cycle index", "cycle number",
             "cycle", "cycle no", "cycle no.", "cyclenumber", "\u5faa\u73af\u53f7", "\u5708\u53f7", "\u5faa\u73af"]
    normed = [norm_col(c) for c in header]
    for key in exact:
        for c, nc in zip(header, normed):
            if nc == norm_col(key) or nc.replace("_", " ") == norm_col(key):
                return c
    for c in header:
        nc = norm_col(c)
        if ("cycle" in nc or "\u5faa\u73af" in c or "\u5708" in c) and not any(
                k in nc or k in c for k in ("efficiency", "coulombic", "retention", "capacity",
                                            "\u5e93\u4ed1", "\u5e93\u4f26", "\u4fdd\u6301", "\u5bb9\u91cf",
                                            "volt", "current", "\u7535\u538b", "\u7535\u6d41", "time", "\u65f6\u95f4")):
            return c
    return None


def find_step_col(header):
    for c in header:
        nc = norm_col(c)
        if nc in ("step type", "step_type", "steptype", "step status", "state",
                  "\u5de5\u6b65\u72b6\u6001", "\u5de5\u6b65\u7c7b\u578b", "\u72b6\u6001", "\u5de5\u6b65"):
            return c
    for c in header:
        nc = norm_col(c)
        if ("step" in nc or "\u5de5\u6b65" in c) and not any(
                k in nc for k in ("id", "index", "no", "number", "time", "count")):
            return c
    return None


def base_name(col):
    s = norm_col(col)
    s = re.sub(r"[\(\[].*?[\)\]]", " ", s)
    s = s.split("/")[0]
    return re.sub(r"[\s_\.]+", " ", s).strip()


def find_kind_col(header, kind):
    if kind == "voltage":
        keys = ("volt", "\u7535\u538b")
        aliases = ("voltage", "potential", "u", "v", "e", "ewe", "e we")
    else:
        keys = ("current", "\u7535\u6d41")
        aliases = ("current", "curr", "i", "j", "<i>")
    for c in header:
        nc = norm_col(c)
        if any(k in nc or k in str(c) for k in keys):
            return c
    for c in header:
        if base_name(c) in aliases:
            return c
    return None


def find_cap_cols(header):
    dis, chg, single = [], [], []
    for c in header:
        nc = norm_col(c)
        raw = str(c).lower()
        if not ("cap" in nc or "\u5bb9\u91cf" in str(c)):
            continue
        if "retention" in nc or "\u4fdd\u6301" in str(c) or "rate" in nc:
            continue
        is_dis = ("discharge" in nc) or ("dchg" in nc) or ("dischg" in nc) or ("\u653e\u7535" in str(c)) \
            or bool(re.search(r"(^|[^a-z])dis\.?\s*cap", nc))
        is_chg = (not is_dis) and (("charge" in nc) or ("chg" in nc) or ("\u5145\u7535" in str(c)))
        if is_dis:
            dis.append(c)
        elif is_chg:
            chg.append(c)
        else:
            single.append(c)
    return dis, chg, single


# ---------------------------------------------------------------- step / data
def classify_step(raw, current):
    if raw is not None and not (isinstance(raw, float) and math.isnan(raw)):
        s = str(raw).strip().lower()
        if s and s != "nan":
            t = re.sub(r"[\s_\-]+", "", s)
            if any(k in t for k in ("rest", "pause", "ocv", "open", "\u9759\u7f6e", "\u6401\u7f6e", "\u4f11\u7720")):
                return "rest", t
            if any(k in t for k in ("dchg", "discharg", "dischg", "\u653e\u7535", "discharge")):
                return "discharge", t
            if any(k in t for k in ("chg", "charg", "\u5145\u7535", "charge")):
                return "charge", t
            # unknown label -> fall back to current sign
    if current is None or (isinstance(current, float) and math.isnan(current)):
        return "rest", "rest"
    if current < -1e-12:
        return "discharge", "sign"
    if current > 1e-12:
        return "charge", "sign"
    return "rest", "sign"


def _prepend_zero(xs, ys):
    if xs[0] > 1e-9:
        xs = np.concatenate([[0.0], xs])
        ys = np.concatenate([[ys[0]], ys])
    return xs, ys


def join_half(rows):
    """Single capacity column (restarts at 0 for every step): concatenate steps of
    one half cycle into one continuous curve from x = 0. rows: (label, volt,
    cap_single, cap_charge, cap_discharge). Returns (x_mAh, y_V) or None."""
    pts_x, pts_y = [], []
    base = 0.0
    run_max = 0.0
    last_c = None
    last_lab = None
    for lab, volt, cs, cc, cd in rows:
        if cs is None or math.isnan(cs) or math.isnan(volt):
            continue
        c = abs(cs)
        if last_c is not None:
            drop = c < last_c - max(1e-9, 0.02 * max(run_max, 1e-12))
            if drop or (lab != last_lab):
                base += run_max
                run_max = 0.0
        x = base + c
        pts_x.append(x)
        pts_y.append(volt)
        run_max = max(run_max, c)
        last_c = c
        last_lab = lab
    if not pts_x:
        return None
    return _prepend_zero(np.asarray(pts_x, dtype=float), np.asarray(pts_y, dtype=float))


def join_dual(rows, cidx):
    """Dual capacity columns (accumulated inside one cycle): cidx 3 = charge
    capacity column, cidx 4 = discharge capacity column."""
    pts_x, pts_y = [], []
    for row in rows:
        v = row[1]
        c = row[cidx]
        if c is None or math.isnan(c) or math.isnan(v):
            continue
        pts_x.append(abs(c))
        pts_y.append(v)
    if not pts_x:
        return None
    return _prepend_zero(np.asarray(pts_x, dtype=float), np.asarray(pts_y, dtype=float))


def load_data(csv_path, req):
    # read with utf-8-sig then fallbacks
    df = None
    last_exc = None
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            df = pd.read_csv(csv_path, encoding=enc, sep=None, engine="python")
            break
        except Exception as exc:
            last_exc = exc
            try:
                df = pd.read_csv(csv_path, encoding=enc)
                break
            except Exception as exc2:
                last_exc = exc2
    if df is None:
        raise last_exc or ValueError("cannot read csv")
    df.columns = [str(c).strip() for c in df.columns]
    header = list(df.columns)

    cyc_col = find_cycle_col(header)
    step_col = find_step_col(header)
    volt_col = find_kind_col(header, "voltage")
    curr_col = find_kind_col(header, "current")
    if volt_col is None:
        raise ValueError("no voltage column in %r" % header)
    dis_cols, chg_cols, single_cols = find_cap_cols(header)
    if dis_cols and chg_cols:
        mode = "dual"
        dis_col, chg_col = dis_cols[0], chg_cols[0]
        cap_col = None
    elif single_cols:
        mode = "single"
        cap_col = single_cols[0]
        dis_col = chg_col = None
    elif dis_cols or chg_cols:
        mode = "single"
        cap_col = (dis_cols or chg_cols)[0]
        dis_col = chg_col = None
    else:
        raise ValueError("no capacity column in %r" % header)
    if cyc_col is None:
        raise ValueError("no cycle column in %r" % header)

    cyc_vals = pd.to_numeric(df[cyc_col], errors="coerce")
    volt_vals = pd.to_numeric(df[volt_col], errors="coerce")
    curr_vals = pd.to_numeric(df[curr_col], errors="coerce") if curr_col is not None else pd.Series([np.nan] * len(df))
    v_unit = pick_unit(volt_col, VOLT_UNITS, "V")
    v_scale = 0.001 if v_unit == "mV" else 1.0
    if mode == "single":
        cap_vals = pd.to_numeric(df[cap_col], errors="coerce")
        cu = pick_unit(cap_col, CAP_UNITS, "mAh")
        cap_scale = 1000.0 if cu == "Ah" else (0.001 if cu == "uAh" else 1.0)
        chg_vals = cap_vals * cap_scale
        dis_vals = cap_vals * cap_scale
    else:
        cv_chg = pd.to_numeric(df[chg_col], errors="coerce")
        cv_dis = pd.to_numeric(df[dis_col], errors="coerce")
        cgu = pick_unit(chg_col, CAP_UNITS, "mAh")
        cdu = pick_unit(dis_col, CAP_UNITS, "mAh")
        cg_scale = 1000.0 if cgu == "Ah" else (0.001 if cgu == "uAh" else 1.0)
        cd_scale = 1000.0 if cdu == "Ah" else (0.001 if cdu == "uAh" else 1.0)
        chg_vals = cv_chg * cg_scale
        dis_vals = cv_dis * cd_scale
    step_series = df[step_col].tolist() if step_col is not None else [None] * len(df)

    cycles = {}
    for i in range(len(df)):
        cy = cyc_vals.iat[i]
        if pd.isna(cy):
            continue
        try:
            cyc = int(round(float(cy)))
        except Exception:
            continue
        if cyc < 1:
            continue
        cur = curr_vals.iat[i]
        cur = None if pd.isna(cur) else float(cur)
        kind, lab = classify_step(step_series[i], cur)
        if kind == "rest":
            continue
        v = volt_vals.iat[i]
        if pd.isna(v):
            continue
        v = float(v) * v_scale
        if not math.isfinite(v):
            continue
        c1 = chg_vals.iat[i]
        c2 = dis_vals.iat[i]
        c1 = None if pd.isna(c1) else float(c1)
        c2 = None if pd.isna(c2) else float(c2)
        # tag label (step-normalised text) used to detect step boundaries
        row_lab = (lab or "step")
        cycles.setdefault(cyc, {"charge": [], "discharge": []})
        # tuple: (label, voltage_V, cap_single, cap_charge, cap_discharge)
        cycles[cyc][kind].append((row_lab, v, c1, c1, c2))
    return cycles, mode


# ---------------------------------------------------------------- computation
def compute_all(cycles, mode, req):
    mass = float(req.get("active_mass", 0) or 0)
    munit = str(req.get("active_mass_unit", "mg")).strip().lower()
    if munit == "g":
        mass_g = mass
    else:
        mass_g = mass / 1000.0
    if mass_g <= 0:
        raise ValueError("active_mass must be > 0")

    cyc_curves = {}
    half_caps = {}
    for n in sorted(cycles.keys()):
        ch_rows = cycles[n]["charge"]
        di_rows = cycles[n]["discharge"]
        if mode == "dual":
            cg = join_dual(ch_rows, 3)
            dg = join_dual(di_rows, 4)
        else:
            cg = join_half(ch_rows) if ch_rows else None
            dg = join_half(di_rows) if di_rows else None
        chg_cap = float(np.max(cg[0])) if cg is not None and len(cg[0]) else None
        dis_cap = float(np.max(dg[0])) if dg is not None and len(dg[0]) else None
        if chg_cap is not None and chg_cap <= 0:
            chg_cap = None
        if dis_cap is not None and dis_cap <= 0:
            dis_cap = None
        cyc_curves[n] = {
            "charge": (cg[0] / mass_g, cg[1]) if cg is not None else None,
            "discharge": (dg[0] / mass_g, dg[1]) if dg is not None else None,
        }
        half_caps[n] = {"charge": chg_cap, "discharge": dis_cap}

    # retention & CE
    base_cycle = req.get("retention_base_cycle", None)
    try:
        base_cycle = int(base_cycle) if base_cycle is not None else None
    except Exception:
        base_cycle = None
    ret_of = str(req.get("retention_of", "discharge")).strip().lower()
    if ret_of.startswith("ch"):
        ret_key = "charge"
    else:
        ret_key = "discharge"
    base_cap = None
    if base_cycle is not None and base_cycle in half_caps:
        base_cap = half_caps[base_cycle].get(ret_key)
    if base_cap is None or base_cap <= 0:
        for n in sorted(half_caps.keys()):
            c = half_caps[n].get(ret_key)
            if c is not None and c > 0:
                base_cap = c
                break
    ret_pts = []
    if base_cap is not None and base_cap > 0:
        for n in sorted(half_caps.keys()):
            c = half_caps[n].get(ret_key)
            if c is not None and c > 0:
                ret_pts.append((n, c / base_cap * 100.0))

    ce_def = str(req.get("coulombic_efficiency", "discharge/charge")).strip().lower().replace(" ", "")
    parts = ce_def.split("/") if "/" in ce_def else ["discharge", "charge"]
    num = parts[0]
    ce_pts = []
    for n in sorted(half_caps.keys()):
        cg_cap = half_caps[n].get("charge")
        dg_cap = half_caps[n].get("discharge")
        if cg_cap is None or dg_cap is None or cg_cap <= 0 or dg_cap <= 0:
            continue
        if num.startswith("ch"):
            val = cg_cap / dg_cap * 100.0
        else:
            val = dg_cap / cg_cap * 100.0
        if math.isfinite(val):
            ce_pts.append((n, val))
    return cyc_curves, half_caps, ret_pts, ce_pts, mass_g


# ---------------------------------------------------------------- plotting
def render(req, cyc_curves, ret_pts, ce_pts, out_dir):
    width_cm = float(req.get("width_cm", 8.3) or 8.3)
    if width_cm not in (8.3, 17.1):
        width_cm = max(6.0, min(width_cm, 20.0))
    height_cm = 10.6 if width_cm < 12 else 11.8

    req_cycles = req.get("cycles") or []
    plotted = []
    for c in req_cycles:
        try:
            n = int(c)
        except Exception:
            continue
        if n in cyc_curves and (cyc_curves[n]["charge"] is not None or cyc_curves[n]["discharge"] is not None):
            if n not in plotted:
                plotted.append(n)
    plotted.sort()

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": 6,
        "xtick.labelsize": 6,
        "ytick.labelsize": 6,
        "axes.labelsize": 6.8,
        "axes.linewidth": 0.55,
        "xtick.major.width": 0.55,
        "ytick.major.width": 0.55,
        "xtick.major.size": 2.0,
        "ytick.major.size": 2.0,
        "legend.fontsize": 6.0,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
    })

    # legend rows estimate
    n_plot = len(plotted)
    ncol = max(1, min(6, n_plot if n_plot > 0 else 1))
    nrow = int(math.ceil(n_plot / float(ncol))) if n_plot > 0 else 0
    legend_h_cm = 0.30 * max(nrow, 1) + 0.10 if n_plot > 0 else 0.10

    left_cm = 1.05
    right_cm = 1.25
    bottom_cm = 0.85
    top_pad_cm = 0.12
    gap_cm = 1.15
    head_cm = top_pad_cm + legend_h_cm + 0.06
    avail = height_cm - head_cm - bottom_cm - gap_cm
    h1 = avail * 0.57
    h2 = avail * 0.43
    w_ax = width_cm - left_cm - right_cm
    if w_ax < 3.0:
        w_ax = 3.0
    frac = lambda v: v / width_cm  # noqa: E731
    fig = plt.figure(figsize=(width_cm / 2.54, height_cm / 2.54))
    fig.patch.set_facecolor("white")
    ax1 = fig.add_axes([left_cm / width_cm,
                        (bottom_cm + h2 + gap_cm) / height_cm,
                        w_ax / width_cm, h1 / height_cm])
    ax2 = fig.add_axes([left_cm / width_cm,
                        bottom_cm / height_cm,
                        w_ax / width_cm, h2 / height_cm])

    # ---- panel 1: charge/discharge curves
    y_all = []
    x_max = 0.0
    proxy_handles = []
    proxy_labels = []
    for idx, n in enumerate(plotted):
        col = PALETTE[idx % len(PALETTE)]
        cg = cyc_curves[n]["charge"]
        dg = cyc_curves[n]["discharge"]
        if cg is not None:
            ax1.plot(cg[0], cg[1], color=col, lw=1.05, solid_capstyle="round",
                     gid="chg-%d" % n, zorder=3)
            y_all.extend(list(map(float, cg[1])))
            x_max = max(x_max, float(np.max(cg[0])))
        if dg is not None:
            ax1.plot(dg[0], dg[1], color=col, lw=1.05, dashes=(3.2, 1.6),
                     solid_capstyle="round", gid="dchg-%d" % n, zorder=3)
            y_all.extend(list(map(float, dg[1])))
            x_max = max(x_max, float(np.max(dg[0])))
        proxy_handles.append(Line2D([], [], color=col, lw=1.2))
        proxy_labels.append(str(n))

    if x_max <= 0:
        x_max = 1.0
    ax1.set_xlim(0.0, x_max * 1.04)
    if y_all:
        ymin, ymax = min(y_all), max(y_all)
        span = ymax - ymin
        if span <= 0:
            span = max(abs(ymax), 1.0)
        ax1.set_ylim(ymin - 0.06 * span, ymax + 0.06 * span)
    else:
        ax1.set_ylim(0.0, 5.0)
    ax1.set_xlabel("Specific capacity (mAh g\u207b\u00b9)", fontsize=6.8, labelpad=1.5)
    ax1.set_ylabel("Voltage (V)", fontsize=6.8, labelpad=4.5)
    ax1.xaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
    ax1.yaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
    ax1.tick_params(axis="both", labelsize=6, pad=1.5, length=2.0)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    if proxy_handles:
        leg = ax1.legend(proxy_handles, proxy_labels, loc="lower left",
                         bbox_to_anchor=(0.0, 1.012, 1.0, 0.18), mode="expand",
                         ncol=ncol, frameon=False, fontsize=6.0, handlelength=1.3,
                         handletextpad=0.4, columnspacing=0.7, borderaxespad=0.0,
                         borderpad=0.0)
        try:
            for txt, n in zip(leg.get_texts(), plotted):
                txt.set_gid("cyclabel-%d" % n)
        except Exception:
            pass

    # ---- panel 2: cycling performance (retention left, CE right)
    ret_x = [p[0] for p in ret_pts]
    ret_y = [p[1] for p in ret_pts]
    ce_x = [p[0] for p in ce_pts]
    ce_y = [p[1] for p in ce_pts]
    ax2.plot(ret_x, ret_y, linestyle="none", marker="o", ms=3.2,
             markerfacecolor="#1f4e9c", markeredgecolor="#1f4e9c",
             gid="retention", zorder=3)
    ax2.set_xlabel("Cycle number", fontsize=6.8, labelpad=1.5)
    ax2.set_ylabel("Capacity retention (%)", fontsize=6.8, labelpad=3.6, color="#1f4e9c")
    ax2.tick_params(axis="y", labelsize=6, pad=1.5, length=2.0, colors="#1f4e9c")
    ax2.tick_params(axis="x", labelsize=6, pad=1.5, length=2.0)
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=7))
    ax2.yaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
    ax2.spines["top"].set_visible(False)

    ax2r = ax2.twinx()
    ax2r.plot(ce_x, ce_y, linestyle="none", marker="s", ms=2.8,
              markerfacecolor="#c0392b", markeredgecolor="#c0392b",
              gid="ce", zorder=3)
    ax2r.set_ylabel("Coulombic efficiency (%)", fontsize=6.8, labelpad=3.8, color="#c0392b")
    ax2r.tick_params(axis="y", labelsize=6, pad=1.5, length=2.0, colors="#c0392b")
    ax2r.yaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
    ax2r.spines["top"].set_visible(False)

    # x limits covering all cycle points (retention and CE)
    xs_all = list(ret_x) + list(ce_x)
    if xs_all:
        xmin, xmax = min(xs_all), max(xs_all)
        xspan = xmax - xmin
        if xspan <= 0:
            xspan = max(1.0, abs(xmax) * 0.2)
        left = max(0.0, xmin - 0.05 * xspan)
        right = xmax + 0.05 * xspan
        ax2.set_xlim(left, right)
    else:
        ax2.set_xlim(0.0, 1.0)

    def set_ylim(ax, vals, pad_min=0.0):
        if vals:
            lo, hi = min(vals), max(vals)
            span = hi - lo
            if span <= 0:
                span = max(abs(hi) * 0.02, 1.0)
            pad = max(0.10 * span, pad_min)
            ax.set_ylim(lo - pad, hi + pad)
        else:
            ax.set_ylim(0.0, 1.0)

    set_ylim(ax2, ret_y, 0.5)
    set_ylim(ax2r, ce_y, 0.3)

    os.makedirs(out_dir, exist_ok=True)
    fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg")
    fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=300)
    plt.close(fig)


def write_fallback(out_dir, msg):
    os.makedirs(out_dir, exist_ok=True)
    try:
        plt.rcParams.update({
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
            "font.size": 6, "svg.fonttype": "none",
        })
        fig = plt.figure(figsize=(8.3 / 2.54, 3.0 / 2.54))
        fig.text(0.5, 0.5, "figure unavailable: input error", ha="center", va="center", fontsize=6)
        fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg")
        fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=300)
        plt.close(fig)
    except Exception:
        pass


def main(argv):
    if len(argv) < 4:
        return 0
    csv_path, req_path, out_dir = argv[1], argv[2], argv[3]
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(req_path, "r", encoding="utf-8-sig") as fh:
            req = json.load(fh)
        cycles, mode = load_data(csv_path, req)
        cyc_curves, half_caps, ret_pts, ce_pts, _ = compute_all(cycles, mode, req)
        render(req, cyc_curves, ret_pts, ce_pts, out_dir)
    except Exception as exc:
        write_fallback(out_dir, repr(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
