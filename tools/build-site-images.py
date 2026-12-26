#!/usr/bin/env python3
"""Build the web page's images from what the repository already has.

Nothing here is a new picture: the screenshots come from ``docs/screens/``, the mark from
``filmlab/assets/logo.png``, and the photographs are prints this program developed, kept in
``site/img`` already. What this does is size them for a page — a 5472-pixel print is 11 MB and
no use in a browser.

Run from the repository root:

    ./.venv/bin/python tools/build-site-images.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "img"

#: screen, and the width to serve it at. The application's own screenshots are 1440 wide.
SCREENS = ("waiting", "choosing", "darkroom", "prints", "emulsions", "calibrate")
SCREEN_W = 1180

#: the photographs, size and quality. Portrait frames from roll 107.
PHOTOS = ("photo-house", "photo-doorway", "photo-hall", "photo-station")
PHOTO_W = 1080
PHOTO_Q = 82


def save_png(im: Image.Image, path: Path) -> int:
    im.save(path, "PNG", optimize=True)
    return path.stat().st_size


def save_jpeg(im: Image.Image, path: Path, width: int, quality: int) -> int:
    im = im.convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(path, "JPEG", quality=quality, optimize=True, progressive=True)
    return path.stat().st_size


def main() -> int:
    SITE.mkdir(parents=True, exist_ok=True)
    total = 0

    mark_src = ROOT / "filmlab" / "assets" / "logo.png"
    with Image.open(mark_src) as im:
        im = im.convert("RGBA")
        size = min(im.width, 512)
        mark = im.resize((size, round(im.height * size / im.width)), Image.LANCZOS)
        total += save_png(mark, SITE / "mark.png")
        print(f"  mark.png            {mark.size[0]}x{mark.size[1]}")

    for name in SCREENS:
        source = ROOT / "docs" / "screens" / f"{name}.png"
        if not source.is_file():
            print(f"  {name}: not in docs/screens, skipped")
            continue
        with Image.open(source) as im:
            im = im.convert("RGB")
            if im.width > SCREEN_W:
                im = im.resize((SCREEN_W, round(im.height * SCREEN_W / im.width)),
                               Image.LANCZOS)
            total += save_jpeg(im, SITE / f"screen-{name}.jpg", SCREEN_W, 88)
            print(f"  screen-{name}.jpg  {im.size[0]}x{im.size[1]}")

    for name in PHOTOS:
        target = SITE / f"{name}.jpg"
        if not target.is_file():
            print(f"  {name}.jpg: not here yet (a print has to be placed first)")
            continue
        with Image.open(target) as im:
            size = save_jpeg(im, target, PHOTO_W, PHOTO_Q)
        total += size
        print(f"  {name}.jpg         {size // 1024} KB")

    print(f"  site/img total: {total // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())