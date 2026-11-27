"""Is the extra coarse structure theirs grain, or theirs glow?

Theirs carries 2.4 to 3.4 times our energy between 11 and 40 px. Two things could put it
there and they are quite different to fix:

  * a coarse grain clump -- grain, but bloomed into bigger blobs than ours, in which case it
    is in every flat window whatever is around it, mid-tones included;
  * the halation glow -- a bloom around *highlights*, in which case the extra energy appears
    only in windows that have something bright nearby and vanishes in dark, even ones.

So each flat window is scored by how bright its surroundings are (the 51 px blur's maximum
within about 64 px of it) and the coarse-band ratio is reported for the dark half and the
bright half separately.

    grain-whose.py THEIRS_DIR OURS_DIR [FRAMES...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

WIN = 256
NEIGHBOUR = 64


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
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


def flat(a: np.ndarray) -> np.ndarray:
    h, w = a.shape
    ys, xs = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), ys.ravel() * 1e-3, xs.ravel() * 1e-3])
    coef, *_ = np.linalg.lstsq(A, a.ravel(), rcond=None)
    return (a.ravel() - A @ coef).reshape(h, w).astype(np.float32)


def coarse_rms(a: np.ndarray) -> float:
    """RMS of the 7 to 21 px band -- above the grain, below the scene."""
    b7, b21 = box_mean(a, 7), box_mean(a, 21)
    return float(np.sqrt(np.mean((b7 - b21) ** 2)))


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    theirs, ours = Path(argv[0]), Path(argv[1])
    names = argv[2:] or sorted(p.name for p in theirs.glob("*.jpg"))[:2]

    for name in names:
        a, b = theirs / name, ours / name
        if not (a.is_file() and b.is_file()):
            continue
        Lt, Lo = luma(a), luma(b)
        coarse = box_mean(Lt, 51)                  # how bright it is, 51 px at a time
        around = box_mean(coarse, 2 * NEIGHBOUR + 1)
        h, w = Lt.shape
        rows = []
        detail = box_mean(np.abs(Lt - box_mean(Lt, 51)), WIN)
        for y in range(0, h - WIN, WIN // 2):
            for x in range(0, w - WIN, WIN // 2):
                cy, cx = y + WIN // 2, x + WIN // 2
                # skip windows with anything much happening in them
                if detail[cy, cx] > 8.0:
                    continue
                rt = coarse_rms(flat(Lt[y:y + WIN, x:x + WIN]))
                ro = coarse_rms(flat(Lo[y:y + WIN, x:x + WIN]))
                if ro < 0.05:
                    continue
                rows.append((float(around[cy, cx]), rt / ro, rt, ro))
        if len(rows) < 40:
            print(f"\n  {name}: only {len(rows)} flat windows, too few to split")
            continue
        rows.sort()
        half = len(rows) // 2
        print(f"\n  {name}: {len(rows)} flat windows")
        for label, part in (("around nothing bright", rows[:half]),
                            ("around something bright", rows[half:])):
            arr = np.array([r[1] for r in part])
            print(f"    {label:24s} coarse band theirs/ours: median {np.median(arr):.2f}x "
                  f"(quartiles {np.percentile(arr, 25):.2f} to {np.percentile(arr, 75):.2f}, "
                  f"{len(part)} windows)")
        bright = np.array([r[0] for r in rows])
        print(f"    neighbourhood brightness spans {bright.min():.1f} to {bright.max():.1f} "
              f"luma levels, all the windows between {rows[0][2]:.2f} and {rows[-1][2]:.2f} "
              f"coarse rms (theirs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
