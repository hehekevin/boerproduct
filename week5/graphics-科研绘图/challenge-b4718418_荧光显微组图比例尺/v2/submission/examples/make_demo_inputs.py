#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_demo_inputs.py -- build tiny SYNTHETIC demo inputs for make_figure.py.

The demo data are made-up gaussian blobs, NOT real microscopy images and NOT the
public example. Usage:
    python make_demo_inputs.py <target_dir>
Writes <target_dir>/figure.json, ctrl.ome.tif (2-channel OME-TIFF) and
sirna.tif + sirna.json (2-channel plain TIFF with sidecar JSON metadata).
Needs only numpy + Pillow (same packages as make_figure.py).
"""
import json
import os
import sys

import numpy as np
from PIL import Image

W = H = 192
YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)


def blobs(specs, bg=40.0, noise=6.0, seed=0):
    rng = np.random.RandomState(seed)
    img = np.full((H, W), bg, dtype=np.float64)
    for cx, cy, sigma, amp in specs:
        img += amp * np.exp(-((XX - cx) ** 2 + (YY - cy) ** 2) / (2.0 * sigma ** 2))
    img += rng.normal(0.0, noise, size=(H, W))
    return np.clip(img, 0, 4095).astype(np.uint16)


def ome_xml(px_um, bits, channels):
    ch = "".join(
        '<Channel ID="Channel:0:%d" Name="%s" SamplesPerPixel="1" EmissionWavelength="%d"/>'
        % (i, name, em) for i, (name, em) in enumerate(channels))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
        '<Image ID="Image:0" Name="demo"><Pixels ID="Pixels:0" DimensionOrder="XYCZT" '
        'Type="uint16" SizeX="%d" SizeY="%d" SizeC="%d" SizeZ="1" SizeT="1" '
        'PhysicalSizeX="%s" PhysicalSizeXUnit="&#181;m" PhysicalSizeY="%s" '
        'PhysicalSizeYUnit="&#181;m" SignificantBits="%d">%s</Pixels></Image></OME>'
        % (W, H, len(channels), px_um, px_um, bits, ch))


def save_tiff(path, pages, description=None, dpi_meta=None):
    imgs = [Image.fromarray(p) for p in pages]
    kw = {}
    if description is not None:
        kw["tiffinfo"] = {270: description}
    if dpi_meta is not None:
        kw["dpi"] = dpi_meta
    imgs[0].save(path, save_all=True, append_images=imgs[1:], **kw)


def main(target):
    os.makedirs(target, exist_ok=True)
    channels = [("DAPI", 461), ("GFP", 519)]
    s1_c1 = blobs([(64, 96, 18, 1800), (130, 70, 14, 1200)], seed=1)
    s1_c2 = blobs([(96, 80, 20, 600)], bg=30.0, seed=2)
    s2_c1 = blobs([(70, 90, 16, 1500), (136, 76, 16, 1500)], seed=3)
    s2_c2 = blobs([(104, 86, 18, 240)], bg=30.0, seed=4)

    xml = ome_xml(0.16, 12, channels)
    os.makedirs(target, exist_ok=True)
    save_tiff(os.path.join(target, "ctrl.ome.tif"), [s1_c1, s1_c2], description=xml)
    sidecar = {
        "SizeX": W, "SizeY": H, "PhysicalSizeX": 0.32, "PhysicalSizeXUnit": "um",
        "SignificantBits": 14,
        "Channels": [{"Name": "DAPI", "EmissionWavelength": 461},
                     {"Name": "GFP", "EmissionWavelength": 519}],
    }
    json.dump(sidecar, open(os.path.join(target, "sirna.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    # sidecar is found by stem (sirna.tif -> sirna.json)
    save_tiff(os.path.join(target, "sirna.tif"), [s2_c1, s2_c2])
    fig = {"width_cm": 8.3,
           "samples": [{"name": "Control", "file": "ctrl.ome.tif"},
                       {"name": "siRNA", "file": "sirna.tif"}]}
    json.dump(fig, open(os.path.join(target, "figure.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("demo inputs written to", target)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "_demo_input")
    sys.exit(0)
