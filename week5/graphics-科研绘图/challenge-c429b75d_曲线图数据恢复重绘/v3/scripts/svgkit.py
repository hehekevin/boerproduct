#!/usr/bin/env python3
"""svgkit — pure stdlib SVG builder + XML helpers for week5 challenges.

No third-party deps. Produces well-formed SVG 1.1 text with editable <text>
elements and real vector data objects (paths/polylines/rects).
"""
import math
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"


def esc(s):
    """XML-escape text content."""
    s = "" if s is None else str(s)
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;").replace("'", "&apos;"))


def fmt(v, nd=3):
    """Compact number formatting."""
    if v is None:
        return "0"
    s = f"{float(v):.{nd}f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


class SVG:
    def __init__(self, width, height, defs=None):
        self.w, self.h = float(width), float(height)
        self.parts = []
        if defs:
            self.parts.append(defs)

    def add(self, raw):
        self.parts.append(raw)
        return self

    # ---------- primitives ----------
    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, extra=""):
        self.add(f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(sw)}"{extra}/>')
        return self

    def line(self, x1, y1, x2, y2, stroke="#000", sw=1, extra=""):
        self.add(f'<line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" stroke="{stroke}" stroke-width="{fmt(sw)}"{extra}/>')
        return self

    def circle(self, cx, cy, r, fill="none", stroke="none", sw=1):
        self.add(f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(sw)}"/>')
        return self

    def polyline(self, pts, stroke="#000", sw=1.2, fill="none", extra=""):
        ps = " ".join(f"{fmt(x)},{fmt(y)}" for x, y in pts)
        self.add(f'<polyline points="{ps}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(sw)}"{extra}/>')
        return self

    def polygon(self, pts, fill="#888", stroke="none", sw=1, extra=""):
        ps = " ".join(f"{fmt(x)},{fmt(y)}" for x, y in pts)
        self.add(f'<polygon points="{ps}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(sw)}"{extra}/>')
        return self

    def path(self, d, fill="none", stroke="#000", sw=1, extra=""):
        self.add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(sw)}"{extra}/>')
        return self

    def text(self, x, y, s, size=10, anchor="start", fill="#000", family="Arial, Helvetica, sans-serif",
             weight="normal", rotate=None, extra=""):
        rot = f' transform="rotate({fmt(rotate)} {fmt(x)} {fmt(y)})"' if rotate is not None else ""
        self.add(f'<text x="{fmt(x)}" y="{fmt(y)}" font-family="{family}" font-size="{fmt(size)}" '
                 f'text-anchor="{anchor}" fill="{fill}" font-weight="{weight}"{rot}{extra}>{esc(s)}</text>')
        return self

    def group(self, inner, extra=""):
        self.add(f"<g{extra}>{inner}</g>")
        return self

    def arrowhead(self, x, y, angle_deg, size=6, color="#000"):
        a = math.radians(angle_deg)
        p1 = (x, y)
        p2 = (x - size * math.cos(a - 0.35), y - size * math.sin(a - 0.35))
        p3 = (x - size * math.cos(a + 0.35), y - size * math.sin(a + 0.35))
        return self.polygon([p1, p2, p3], fill=color, stroke=color, sw=0.5)

    def render(self, title=None):
        head = (f'<svg xmlns="{SVG_NS}" width="{fmt(self.w)}" height="{fmt(self.h)}" '
                f'viewBox="0 0 {fmt(self.w)} {fmt(self.h)}">')
        t = f"<title>{esc(title)}</title>" if title else ""
        return head + t + "".join(self.parts) + "</svg>"


def write_svg(path, svg, title=None):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(svg.render(title))
    return path


# ---------- SVG parsing helpers ----------

def parse_svg(path):
    """Return ElementTree root with namespace-agnostic tag access."""
    tree = ET.parse(path)
    return tree, tree.getroot()


def local(tag):
    return tag.split("}")[-1] if "}" in tag else tag


def iter_local(root, name):
    for el in root.iter():
        if local(el.tag) == name:
            yield el


def get_attr(el, name, default=None):
    """Attribute lookup tolerating namespace prefixes."""
    if name in el.attrib:
        return el.attrib[name]
    for k, v in el.attrib.items():
        if local(k) == name:
            return v
    return default


def svg_size(root):
    vb = get_attr(root, "viewBox")
    if vb:
        parts = re.split(r"[ ,]+", vb.strip())
        if len(parts) == 4:
            return float(parts[2]), float(parts[3])
    w = get_attr(root, "width", "0")
    h = get_attr(root, "height", "0")
    return float(re.sub(r"[^\d.]", "", w) or 0), float(re.sub(r"[^\d.]", "", h) or 0)


def nice_ticks(lo, hi, n=5):
    """Matplotlib-style nice tick values."""
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / max(1, n)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if raw <= step:
            break
    start = math.ceil(lo / step) * step
    ticks = []
    v = start
    while v <= hi + 1e-9:
        ticks.append(round(v, 10))
        v += step
    return ticks, step
