"""Crops to compare by eye: the same region of the same frame, 100 per cent, three ways.

Darkrooms' print, the print filmlab made before the soften, and the print it makes now. The
regions are the flattest ones the measurement picks, so what is in them is the processing
rather than the scene, and they are 100 per cent -- magnified, grain stops being grain and
becomes whatever the interpolation does.

    make-compare.py THEIRS BEFORE SOFTEN OUT

Each beside each one also gets a labelled three-panel sheet.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIN = 512
FRAMES = ("01_IMG_7952.jpg", "10_IMG_7961.jpg", "20_IMG_7971.jpg")
PANEL = 300


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def region(path: Path) -> tuple[int, int]:
    """The flattest 512 by 512 window that is also in the mid tones.

    Flattness on its own picks dark corners, and both programs add their grain by a weight
    against the print pixel's luma, so a dark corner is where grain is least visible. The
    candidates are ranked by how little is happening in them and then the first one whose
    own mean luma is between 100 and 180 is taken.
    """
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    L = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    del a
    coarse = box_mean(L, 51)
    gy = np.zeros_like(coarse)
    gx = np.zeros_like(coarse)
    gy[:, 1:-1] = coarse[:, 2:] - coarse[:, :-2]
    gx[1:-1, :] = coarse[2:, :] - coarse[:-2, :]
    busy = box_mean(np.abs(gy) + np.abs(gx), WIN // 4)
    level = box_mean(L, WIN)
    h, w = L.shape
    ranked = sorted((float(busy[y + WIN // 2, x + WIN // 2]), y, x)
                    for y in range(0, h - WIN, WIN // 2)
                    for x in range(0, w - WIN, WIN // 2))
    for _, y, x in ranked[:60]:
        if 100.0 <= float(level[y + WIN // 2, x + WIN // 2]) <= 180.0:
            return y, x
    return ranked[0][1], ranked[0][2]         # nothing mid: the flattest there is


def label(size: tuple[int, int], text: str) -> Image.Image:
    img = Image.new("RGB", (size[0], 34), (12, 12, 10))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=20)
    except TypeError:
        font = ImageFont.load_default()
    d.text((8, 7), text, fill=(236, 168, 52), font=font)
    return img


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(__doc__)
        return 2
    theirs, before, soften, out = (Path(a) for a in argv[:4])
    out.mkdir(parents=True, exist_ok=True)

    for name in FRAMES:
        paths = [("darkrooms", theirs / name),
                 ("filmlab before", before / name),
                 ("filmlab soften", soften / name)]
        if not all(p.is_file() for _, p in paths):
            print(f"  {name}: not all three are here, skipped")
            continue
        y, x = region(theirs / name)
        crops = []
        for who, p in paths:
            with Image.open(p) as im:
                crop = im.convert("RGB").crop((x, y, x + WIN, y + WIN))
            crop.save(out / f"{name[:-4]} {who}.jpg", quality=96)
            crops.append((who, crop))
        # and one sheet with the three beside each other, at 100 per cent -- resampling
        # them would average away the grain the sheet exists to show
        gap = 6
        sheet = Image.new("RGB", (3 * WIN + 4 * gap, WIN + 34 + 2 * gap), (18, 18, 16))
        for i, (who, crop) in enumerate(crops):
            px = gap + i * (WIN + gap)
            sheet.paste(crop, (px, 34 + gap))
            sheet.paste(label((WIN, 34), who), (px, gap))
        sheet.save(out / f"{name[:-4]} compare.png")
        print(f"  {name}: window at {x},{y}, three crops and one sheet")
    print(f"\n  written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
