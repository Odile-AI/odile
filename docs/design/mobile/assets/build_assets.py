#!/usr/bin/python3
"""Build the two Odile Mobile assets the website icon set does not carry.

The rest of the phone icon set is `web/`'s own files, copied byte for byte
(BRAND.md §Name and mark: one warm-graded rendition at every size). This adds
only what a phone needs and the website did not:

  icon-maskable-512.png  the same 512 master, scaled into the 80 % safe circle
                         on opaque --paper, so an Android launcher crop never
                         cuts the face.
  icon-64.png            the 512 master downsampled once (the plugin's
                         favicon-64 slot; the website set stops at 32).
  avatar-placeholder.png a quiet paper medallion for an agent with no picture:
                         --card fill, one 2 px --edge ring at 512, no glyph
                         and no second artwork.

    /usr/bin/python3 docs/design/mobile/assets/build_assets.py
    /usr/bin/python3 docs/design/mobile/assets/build_assets.py --check

Deterministic: the same source, crop, grade and resample as tools/icon_build.py.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = ROOT / "web" / "icon-source.jpg"

CARD = (242, 233, 212, 255)   # --card #F2E9D4
EDGE = (121, 114, 99, 255)    # --edge composited on card, #797263
PAPER = (234, 223, 196, 255)  # --paper #EADFC4


def _derive_module():
    path = ROOT / "tools" / "icon_build.py"
    spec = importlib.util.spec_from_file_location("odile_icon_build", path)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def build() -> dict[str, bytes]:
    mod = _derive_module()
    master = mod.derive(Image.open(SOURCE))

    files: dict[str, bytes] = {}

    # Maskable: the painting at 75 % of the canvas (384 px) centred on paper.
    # 384 px clears the 80 % safe circle (409.6 px) with 12.8 px of paper at
    # the circle's edge; the painting's outer corners may be cropped, the face
    # cannot.
    maskable = Image.new("RGBA", (512, 512), PAPER)
    plate = master.resize((384, 384), Image.Resampling.LANCZOS).convert("RGBA")
    maskable.alpha_composite(plate, ((512 - 384) // 2, (512 - 384) // 2))
    buf = io.BytesIO()
    maskable.convert("RGB").save(buf, "PNG", optimize=True)
    files["icon-maskable-512.png"] = buf.getvalue()

    # The 64 px tab entry, one downsample of the 512 master.
    buf = io.BytesIO()
    master.resize((64, 64), Image.Resampling.LANCZOS).save(buf, "PNG", optimize=True)
    files["icon-64.png"] = buf.getvalue()

    # Avatar placeholder: a paper medallion, no glyph.
    placeholder = Image.new("RGBA", (512, 512), CARD)
    draw = ImageDraw.Draw(placeholder)
    draw.ellipse((4, 4, 507, 507), outline=EDGE, width=4)
    buf = io.BytesIO()
    placeholder.convert("RGB").save(buf, "PNG", optimize=True)
    files["avatar-placeholder.png"] = buf.getvalue()

    return files


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="compare, write nothing")
    args = ap.parse_args()
    files = build()
    bad = 0
    for name, data in files.items():
        path = HERE / name
        if args.check:
            ok = path.exists() and path.read_bytes() == data
            print(f"{'same' if ok else 'DIFF'}  {name}  {len(data):,} B  {hashlib.sha256(data).hexdigest()}")
            bad += 0 if ok else 1
        else:
            path.write_bytes(data)
            print(f"wrote {name}  {len(data):,} B  {hashlib.sha256(data).hexdigest()}")
    if args.check and bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
