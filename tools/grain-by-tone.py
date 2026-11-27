"""Grain against tone: the band RMS in each slice of the tonal range.

Every band measurement in this work has been taken in the *flattest mid-tone* windows, on
purpose, so that what is measured is processing and not scene. That choice has a blind spot
which the crops just showed: filmlab's grain is added by a weight against the print pixel's
luma -- mfilm's `GRAIN_W = {0,139,223,247,253,246,203,116,0}` sampled over the range, so it
is nothing at either end and strongest in the middle -- and Darkrooms' print of a dark
ceiling is heavily grained where ours is clean. A mid-tone window cannot see that.

So this buckets the *flat* pixels of each frame by their own local luma and reports the fine
band in each bucket, for the three renderings. Flatness is judged on the 51 px blur's
gradient -- too coarse for grain -- and only the flattest 40 per cent of pixels are used, so
the scene contributes a common offset rather than the difference.

    grain-by-tone.py DARKROOMS_DIR OURS_DIR DXO_DIR [FRAMES...]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

NUMBER = re.compile(r"IMG_(\d{4,})")
BUCKETS = [(0, 32), (32, 64), (64, 96), (96, 128), (128, 160), (160, 192),
           (192, 224), (224, 256)]


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def luma(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    if a.max() > 255:
        a /= np.float32(257.0)
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


def profile(L: np.ndarray) -> list[float]:
    """The fine band's RMS in each tonal bucket, over the flat parts of the frame."""
    coarse = box_mean(L, 51)
    gy = np.zeros_like(coarse)
    gx = np.zeros_like(coarse)
    gy[:, 1:-1] = coarse[:, 2:] - coarse[:, :-2]
    gx[1:-1, :] = coarse[2:, :] - coarse[:-2, :]
    busy = np.abs(gy) + np.abs(gx)
    cut = np.percentile(busy, 40)              # the flattest 40 per cent of the frame
    flat = busy <= cut
    level = box_mean(L, 15)
    fine = L - box_mean(L, 3)
    out = []
    for lo, hi in BUCKETS:
        sel = flat & (level >= lo) & (level < hi)
        out.append(float(np.sqrt(np.mean(fine[sel] ** 2))) if sel.sum() > 20000 else float("nan"))
    return out


def index(folder: Path) -> dict[str, Path]:
    found = {}
    for p in sorted(folder.glob("*")):
        m = NUMBER.search(p.name)
        if m and p.is_file() and "contact" not in p.name.lower():
            found.setdefault(m.group(1), p)
    return found


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    # The columns are the folders that were passed, in the order they were passed, because
    # passing them in a different order is exactly what a role-based header gets wrong.
    sets = [(Path(p).name[:12], index(Path(p))) for p in argv[:3]]
    names = argv[3:]
    common = set(sets[0][1])
    for _, idx in sets[1:]:
        common &= set(idx)
    numbers = names or sorted(common)[:8]
    numbers = [n for n in numbers if all(n in idx for _, idx in sets)]

    print(f"\n  the fine band (1-3 px), in 0-255 levels, by the pixel's own tone")
    print(f"  {len(numbers)} frames: {', '.join('IMG_' + n for n in numbers)}")
    print("\n  luma     " + "".join(f"{n:>12s}" for n, _ in sets))
    acc = {n: [] for n, _ in sets}
    for number in numbers:
        for name, idx in sets:
            acc[name].append(profile(luma(idx[number])))
    med = {n: np.nanmedian(np.array(v), axis=0) for n, v in acc.items()}
    for i, (lo, hi) in enumerate(BUCKETS):
        print(f"  {lo:3d}-{hi - 1:3d}  " +
              "".join(f"{med[n][i]:12.2f}" for n, _ in sets))
    print(f"\n  and the same as a ratio to {sets[0][0]}:")
    for i, (lo, hi) in enumerate(BUCKETS):
        row = ""
        for name, _ in sets[1:]:
            row += f"{med[name][i] / med[sets[0][0]][i]:12.2f}"
        print(f"  {lo:3d}-{hi - 1:3d}  {row}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
