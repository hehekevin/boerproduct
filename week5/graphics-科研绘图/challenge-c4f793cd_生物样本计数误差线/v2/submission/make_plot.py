#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_plot.py -- biological sample dot/mean/error-bar plot (challenge-c4f793cd).

Usage:
    python -X utf8 make_plot.py <raw.csv> <design.json> <output_dir>

Writes <output_dir>/figure.svg (svg.fonttype='none'), figure.png (600 dpi),
caption.txt (English). Only matplotlib / numpy (and scipy if present) are used.

Rules implemented (exact contract):
  * technical replicates are averaged to each biological individual first
    (on log10 scale for scale="log");
  * paired=True: individuals missing any target group are dropped everywhere;
  * linear: arithmetic mean +/- SD (ddof=1) / SEM / 95% CI (t, df=n-1);
  * log: mean and error computed on log10 values then back-transformed
    (geometric mean, asymmetric error bars), plotted on a log y axis;
  * gid prefixes on data elements: pts / mean / err / pair.
"""
import csv
import json
import math
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator, LogLocator, NullFormatter

MISSING = {"", "na", "nan", "n/a", "null", "none", "."}
T_TABLE = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
    15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056,
    27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def t_crit_95(df):
    df = int(max(df, 1))
    try:
        from scipy.stats import t as _t
        return float(_t.ppf(0.975, df))
    except Exception:
        pass
    if df in T_TABLE:
        return T_TABLE[df]
    return 1.96 + 2.4 / df


def to_float(s):
    if s is None:
        return None
    t = str(s).strip()
    if t == "" or t.lower() in MISSING:
        return None
    try:
        v = float(t)
    except Exception:
        return None
    if not math.isfinite(v):
        return None
    return v


def resolve_col(header, name):
    if name is None:
        return None
    nm = str(name)
    if nm in header:
        return nm
    hs = {h.strip(): h for h in header}
    if nm.strip() in hs:
        return hs[nm.strip()]
    hl = {h.strip().lower(): h for h in header}
    if nm.strip().lower() in hl:
        return hl[nm.strip().lower()]
    return None


def fmt_num(v):
    if v == 0:
        return "0"
    av = abs(v)
    if 1e-2 <= av < 1e4:
        s = ("%.4g" % v)
        return s
    s = "%.0e" % v
    m, e = s.split("e")
    ei = int(e)
    return "%se%d" % (m, ei)


def wrap_label(name, max_chars):
    """Wrap at word boundaries; never break a word unless it alone exceeds 2*max_chars."""
    name = str(name).strip()
    if len(name) <= max_chars:
        return name
    words = name.split()
    lines, cur = [], ""
    for w in words:
        if len(w) > 2 * max_chars:
            if cur:
                lines.append(cur)
                cur = ""
            for i in range(0, len(w), max_chars):
                lines.append(w[i:i + max_chars])
            continue
        cand = (cur + " " + w).strip()
        if len(cand) <= max_chars or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > 3:
        lines = lines[:3]
        lines[-1] = lines[-1][:max(1, max_chars - 1)] + "."
    return "\n".join(lines) if lines else name


def load_data(raw_path, design):
    with open(raw_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        rows = list(reader)
    if not rows:
        raise ValueError("empty raw.csv")
    header = [h.strip() for h in rows[0]]
    cols = design.get("columns") or {}
    gcol = resolve_col(header, cols.get("group"))
    ucol = resolve_col(header, cols.get("unit"))
    vcol = resolve_col(header, cols.get("value"))
    if gcol is None or vcol is None:
        raise ValueError("missing group/value column: %r not in %r" % (cols, header))
    gi = header.index(gcol)
    ui = header.index(ucol) if ucol is not None else None
    vi = header.index(vcol)

    groups = [str(g).strip() for g in (design.get("groups") or [])]
    scale = str(design.get("scale", "linear")).strip().lower()
    is_log = scale == "log"

    ind = {g: {} for g in groups}
    dropped_nonpos = 0
    for ridx, r in enumerate(rows[1:]):
        if len(r) <= vi:
            continue
        g = r[gi].strip() if len(r) > gi else ""
        if g not in ind:
            continue
        u = r[ui].strip() if (ui is not None and len(r) > ui) else ""
        if u == "":
            u = "__row_%d" % ridx
        v = to_float(r[vi])
        if v is None:
            continue
        if is_log:
            if v <= 0:
                dropped_nonpos += 1
                continue
            tv = math.log10(v)
        else:
            tv = v
        ind[g].setdefault(u, []).append(tv)

    paired = bool(design.get("paired", False))
    if paired:
        common = None
        for g in groups:
            keys = set(ind[g].keys())
            common = keys if common is None else (common & keys)
        common = sorted(common or [])
        if common:
            ind = {g: {u: ind[g][u] for u in common} for g in groups}
        else:
            ind = {g: {} for g in groups}

    indiv = {}
    for g in groups:
        indiv[g] = {u: float(np.mean(vs)) for u, vs in ind[g].items() if vs}

    return groups, indiv, is_log, paired, dropped_nonpos


def compute_stats(groups, indiv, design, is_log):
    err_type = str(design.get("error_bar", "SEM")).strip().upper().replace(" ", "")
    if err_type in ("CI", "CI95", "95CI", "95%CI", "CI_95"):
        err_kind = "CI95"
    elif err_type == "SD":
        err_kind = "SD"
    else:
        err_kind = "SEM"

    stats = []
    for gi, g in enumerate(groups):
        units = sorted(indiv[g].keys())
        vals = np.array([indiv[g][u] for u in units], dtype=float)
        n = int(len(vals))
        if n == 0:
            stats.append({"group": g, "units": units, "vals": vals, "n": 0,
                          "center": None, "lo": None, "hi": None})
            continue
        center_a = float(np.mean(vals)) if n else None
        if n >= 2:
            sd = float(np.std(vals, ddof=1))
            sem = sd / math.sqrt(n)
            if err_kind == "SD":
                half = sd
            elif err_kind == "SEM":
                half = sem
            else:
                half = t_crit_95(n - 1) * sem
        else:
            half = 0.0
        if is_log:
            center = 10.0 ** center_a
            lo = 10.0 ** (center_a - half)
            hi = 10.0 ** (center_a + half)
        else:
            center = center_a
            lo = center_a - half
            hi = center_a + half
        stats.append({"group": g, "units": units, "vals": vals, "n": n,
                      "center": center, "lo": lo, "hi": hi})
    return stats, err_kind


def build_caption(design, stats, is_log, paired, err_kind, has_tech):
    unit = str(design.get("unit_name") or "independent samples").strip() or "independent samples"
    err_phrase = {
        "SD": "Data are shown as mean \u00b1 SD (sample standard deviation, n \u2212 1).",
        "SEM": "Data are shown as mean \u00b1 SEM (standard error of the mean).",
        "CI95": "Data are shown as mean with 95% CI (95% confidence interval from the t distribution, n \u2212 1 degrees of freedom).",
    }[err_kind]
    parts = []
    if is_log:
        parts.append(
            "Values were log10-transformed before averaging and back-transformed for display "
            "on a logarithmic y axis; horizontal lines show the geometric mean."
        )
        if err_kind == "SD":
            parts.append("Error bars show \u00b1 SD on the log10 scale, back-transformed to the original units (asymmetric).")
        elif err_kind == "SEM":
            parts.append("Error bars show \u00b1 SEM on the log10 scale, back-transformed to the original units (asymmetric).")
        else:
            parts.append("Error bars show the 95% CI of the log10-transformed values, back-transformed to the original units (asymmetric).")
    else:
        parts.append(err_phrase)
    parts.append(
        "Each point represents one biological individual (%s); n indicates the number of %s per group "
        "(n = %s)." % (unit, unit, ", ".join(str(s["n"]) for s in stats))
    )
    if has_tech:
        parts.append(
            "Each plotted value is the mean of technical replicates for that individual (%s)." % unit)
    else:
        parts.append("Each plotted value is a single measurement for that individual (%s)." % unit)
    if paired:
        parts.append(
            "Lines connect repeated measurements from the same individual (%s) across groups; "
            "any %s missing data in any of the target groups was excluded from all groups." % (unit, unit)
        )
    else:
        parts.append("Groups are independent (unpaired design), so no connecting lines are drawn.")
    return " ".join(parts) + "\n"


def render(design, stats, is_log, paired, out_dir):
    width_cm = float(design.get("width_cm", 8.3) or 8.3)
    width_cm = max(3.0, min(width_cm, 25.0))
    ng = max(1, len(stats))
    height_cm = min(7.8, max(4.4, width_cm * 0.60 + 1.0))

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
    })

    # margins (cm)
    char_cm = 0.125
    text_h_cm = 0.26
    left_cm = 1.30
    right_cm = 0.18
    top_cm = 0.62
    slot_cm = (width_cm - left_cm - right_cm) / max(ng, 1)
    max_chars = max(4, int(slot_cm * 0.95 / char_cm))
    wrapped = [wrap_label(s["group"], max_chars) for s in stats]
    w_cm = max((max(len(ln) for ln in w.split("\n")) for w in wrapped), default=1) * char_cm
    n_lines = max((len(w.split("\n")) for w in wrapped), default=1)
    h_cm = text_h_cm * n_lines
    rot = 0
    if w_cm > slot_cm * 0.95:
        rot = 90
        for ang in (30, 45, 60, 90):
            s_ = math.sin(math.radians(ang))
            c_ = math.cos(math.radians(ang))
            if w_cm * s_ + h_cm * c_ <= slot_cm * 0.95:
                rot = ang
                break
    if rot == 0:
        label_extent_cm = h_cm
    else:
        s_ = math.sin(math.radians(rot))
        c_ = math.cos(math.radians(rot))
        label_extent_cm = w_cm * s_ + h_cm * c_
    bottom_cm = 0.24 + label_extent_cm + 0.08
    if bottom_cm + top_cm > height_cm - 1.2:
        height_cm = bottom_cm + top_cm + 1.8

    fig = plt.figure(figsize=(width_cm / 2.54, height_cm / 2.54))
    ax_rect = [left_cm / width_cm, bottom_cm / height_cm,
               max(0.2, 1 - (left_cm + right_cm) / width_cm),
               max(0.2, 1 - (top_cm + bottom_cm) / height_cm)]
    ax = fig.add_axes(ax_rect)

    x_positions = np.arange(ng, dtype=float)
    jitter_span = 0.13
    rng = np.random.RandomState(20260101)

    # paired offsets shared by the same individual across groups
    paired_offsets = {}
    if paired:
        any_units = []
        for s in stats:
            if s["units"]:
                any_units = sorted(s["units"])
                break
        n_u = len(any_units)
        base = np.linspace(-jitter_span, jitter_span, n_u) if n_u > 1 else np.array([0.0])
        perm = rng.permutation(n_u) if n_u > 1 else np.array([0])
        for k, u in enumerate(any_units):
            paired_offsets[u] = float(base[perm[k] if n_u > 1 else 0])

    y_all = []
    # paired connecting lines first (below points)
    if paired:
        units_sorted = sorted(stats[0]["units"]) if stats and stats[0]["units"] else []
        for u in units_sorted:
            xs, ys = [], []
            for gi, s in enumerate(stats):
                if u in s["units"]:
                    idx = s["units"].index(u)
                    val = s["vals"][idx]
                    yv = 10.0 ** val if is_log else float(val)
                    xs.append(x_positions[gi] + paired_offsets.get(u, 0.0))
                    ys.append(yv)
            if len(xs) >= 2:
                safe = "".join(ch if ch.isalnum() else "_" for ch in str(u))[:24]
                ax.plot(xs, ys, color="#9A9A9A", lw=0.6, alpha=0.75, zorder=2,
                        solid_capstyle="round", gid="pair-%s" % (safe or "u"))

    for gi, s in enumerate(stats):
        x0 = x_positions[gi]
        n = s["n"]
        if n == 0:
            ax.text(x0, 0.5, "n = 0", transform=ax.get_xaxis_transform(),
                    ha="center", va="bottom", fontsize=7, clip_on=False)
            continue
        vals_a = s["vals"]
        y_vals = 10.0 ** vals_a if is_log else vals_a
        if paired:
            offsets = np.array([paired_offsets.get(u, 0.0) for u in s["units"]])
        else:
            base = np.linspace(-jitter_span, jitter_span, n) if n > 1 else np.array([0.0])
            perm = rng.permutation(n) if n > 1 else np.array([0])
            offsets = base[perm] if n > 1 else np.array([0.0])
        ax.scatter(x0 + offsets, y_vals, s=13, c="#3B6EA8", edgecolors="none",
                   zorder=3, gid="pts-%d" % (gi + 1), clip_on=True)
        y_all.extend([float(v) for v in np.asarray(y_vals, dtype=float)])

        # mean marker: short horizontal line
        ax.plot([x0 - 0.17, x0 + 0.17], [s["center"], s["center"]],
                color="#1A1A1A", lw=1.4, zorder=4, solid_capstyle="butt",
                gid="mean-%d" % (gi + 1))
        # error bar: vertical line
        ax.plot([x0, x0], [s["lo"], s["hi"]], color="#1A1A1A", lw=1.0,
                zorder=4, solid_capstyle="butt", gid="err-%d" % (gi + 1))
        y_all.extend([float(s["lo"]), float(s["hi"]), float(s["center"])])

        # n label near (above) each group
        ax.text(x0, 1.025, "n = %d" % n, transform=ax.get_xaxis_transform(),
                ha="center", va="bottom", fontsize=7, color="#1A1A1A", clip_on=False)

    if y_all:
        ymin = min(y_all)
        ymax = max(y_all)
        if is_log:
            ymin = max(ymin, 1e-12)
            ymax = max(ymax, ymin * 1.0001)
            lo_log = math.log10(ymin)
            hi_log = math.log10(ymax)
            span = hi_log - lo_log
            if span <= 0:
                span = 1.0
            ax.set_yscale("log")
            ax.set_ylim(10.0 ** (lo_log - 0.08 * span), 10.0 ** (hi_log + 0.10 * span))
            ax.yaxis.set_major_locator(LogLocator(base=10.0, subs=(1.0,),
                                                  numticks=max(3, int((height_cm - top_cm - bottom_cm) / 1.1))))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: fmt_num(v)))
            ax.yaxis.set_minor_locator(LogLocator(base=10.0, subs=tuple(np.arange(2, 10) * 0.1),
                                                  numticks=12))
            ax.yaxis.set_minor_formatter(NullFormatter())
        else:
            span = ymax - ymin
            if span <= 0:
                span = max(abs(ymax), 1.0)
            ax.set_ylim(ymin - 0.10 * span, ymax + 0.12 * span)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: fmt_num(v)))

    ax.set_xlim(-0.55, ng - 0.45)
    ax.set_xticks(x_positions)
    if rot:
        ax.set_xticklabels(wrapped, fontsize=7, rotation=rot,
                           ha="right" if rot < 90 else "center",
                           rotation_mode="anchor")
    else:
        ax.set_xticklabels(wrapped, fontsize=7)
    ax.tick_params(axis="x", pad=1.8, length=2.5)
    ax.tick_params(axis="y", pad=1.5, length=2.5)
    ax.set_ylabel(str(design.get("y_label", "") or ""), fontsize=7, labelpad=3.0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_facecolor("white")
    fig.patch.set_facecolor("white")

    os.makedirs(out_dir, exist_ok=True)
    fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg")
    fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=600)
    plt.close(fig)


def write_fallback(out_dir, msg):
    os.makedirs(out_dir, exist_ok=True)
    try:
        plt.rcParams.update({
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
            "font.size": 7, "svg.fonttype": "none",
        })
        fig = plt.figure(figsize=(8.3 / 2.54, 3.0 / 2.54))
        fig.text(0.5, 0.5, "figure unavailable: input error", ha="center", va="center", fontsize=7)
        fig.savefig(os.path.join(out_dir, "figure.svg"), format="svg")
        fig.savefig(os.path.join(out_dir, "figure.png"), format="png", dpi=600)
        plt.close(fig)
    except Exception:
        pass
    try:
        with open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8") as fh:
            fh.write("Figure could not be generated from the given input (%s).\n" % str(msg)[:200])
    except Exception:
        pass


def main(argv):
    if len(argv) < 4:
        out_dir = argv[3] if len(argv) > 3 else "."
        write_fallback(out_dir, "usage: make_plot.py <raw.csv> <design.json> <output_dir>")
        return 0
    raw_path, design_path, out_dir = argv[1], argv[2], argv[3]
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(design_path, "r", encoding="utf-8-sig") as fh:
            design = json.load(fh)
        groups, indiv, is_log, paired, _ = load_data(raw_path, design)
        stats, err_kind = compute_stats(groups, indiv, design, is_log)
        cols = design.get("columns") or {}
        has_tech = cols.get("technical") not in (None, "", "null", "None")
        caption = build_caption(design, stats, is_log, paired, err_kind, has_tech)
        with open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8") as fh:
            fh.write(caption)
        render(design, stats, is_log, paired, out_dir)
    except Exception as exc:
        write_fallback(out_dir, repr(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
