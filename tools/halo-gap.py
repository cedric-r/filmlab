"""Where Darkrooms differs from us around a highlight, and how far that difference reaches.

The annulus-based "normalised neighbourhood level" was a dead end: weighting by a blur of the
bright mask leaves the bright pixels themselves in the average, and they are so bright that the
answer is 1.0 at every radius.

The direct question is sharper. Take the difference image between the two renders (they share a
pixel grid), remove its frame mean so the known global tone difference cannot be mistaken for a
halo, and ask what that difference averages in a shell at distance r from the bright set. If the
difference is the glow, it is large close to the light and gone far from it, and the radius at
which it halves is the glow's extra reach, in micrometres.

    halo-gap.py THEIRS OURS [--frames=N] [--mm=36.0]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

RADII_UM = (20, 40, 80, 160, 320, 640, 1280, 2560)
NUMBER = re.compile(r"IMG_(\d{4,})")
BRIGHT_FRACTION = 0.005
CORE_UM = 40.0                 # the shell starts outside a 40 µm core around the light


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    k = max(1, int(k))
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def level(path: Path) -> tuple[np.ndarray, float]:
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
        long_side = max(im.size)
    if a.max() > 255.0:
        a /= np.float32(257.0)
    return 0.2126 * a[:, :, 0] + 0.7152 * a[:, :, 1] + 0.0722 * a[:, :, 2], long_side


def index(folder: Path) -> dict[str, Path]:
    found = {}
    for p in sorted(folder.glob("*")):
        m = NUMBER.search(p.name)
        if m and p.is_file() and "contact" not in p.name.lower():
            found.setdefault(m.group(1), p)
    return found


def shells(d: np.ndarray, bright: np.ndarray, um_per_px: float) -> np.ndarray:
    """The mean difference in a shell at each radius from the bright set, in levels."""
    core = box_mean(bright.astype(np.float32), CORE_UM / um_per_px)
    out = []
    for r_um in RADII_UM:
        near = box_mean(bright.astype(np.float32), 2.0 * r_um / um_per_px)
        w = np.clip(near - core, 0.0, None)
        total = float(w.sum())
        out.append(float((d * w).sum() / total) if total > 100.0 else float("nan"))
    return np.array(out)


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    frames = next((int(a.split("=")[1]) for a in argv if a.startswith("--frames=")), 4)
    mm = next((float(a.split("=")[1]) for a in argv if a.startswith("--mm=")), 36.0)
    if len(args) < 2:
        print(__doc__)
        return 2
    theirs, ours = Path(args[0]), Path(args[1])
    it, io = index(theirs), index(ours)
    numbers = sorted(set(it) & set(io))[:frames]
    if not numbers:
        print("  no shared frames")
        return 1

    print(f"\n  how much brighter {theirs.name} is than {ours.name}, by distance from a "
          f"highlight")
    print(f"  levels of luma, frame mean removed; the bright set is its own top "
          f"{BRIGHT_FRACTION:.1%}, the shell starts {CORE_UM:.0f} µm out\n")
    print(f"  {'frame':16s} " + " ".join(f"{r:>6d}" for r in RADII_UM))
    print(f"  {'(µm out)':16s} " + " ".join(f"{'-':>6s}" for _ in RADII_UM))
    rows = []
    for number in numbers:
        Lt, long_side = level(it[number])
        Lo, _ = level(io[number])
        um_per_px = (mm * 1000.0) / long_side
        d = Lt - Lo
        d = d - d.mean()
        bright = Lt >= np.quantile(Lt, 1.0 - BRIGHT_FRACTION)
        s = shells(d, bright, um_per_px)
        rows.append(s)
        print(f"  IMG_{number:9s} " + " ".join(f"{v:6.2f}" for v in s))

    m = np.nanmedian(np.array(rows), axis=0)
    print(f"\n  {'median':16s} " + " ".join(f"{v:6.2f}" for v in m))
    half = None
    for i in range(1, len(RADII_UM)):
        if np.isfinite(m[i]) and m[i] <= 0.5 * m[0] <= m[i - 1]:
            span = m[i - 1] - m[i]
            frac = (m[i - 1] - 0.5 * m[0]) / span if span > 1e-9 else 0.0
            half = RADII_UM[i - 1] + frac * (RADII_UM[i] - RADII_UM[i - 1])
            break
    print(f"  the difference halves at {half:.0f} µm out" if half else
          "  the difference does not halve inside 2560 µm")
    print(f"  and its first value, {m[0]:.2f} levels, is the local extra around the light")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))