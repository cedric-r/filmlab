"""Up to three renderings of the same frames, measured against each other, frame by frame.

The material this is for: one set of raws, printed by filmlab, printed by Darkrooms, and
exported from DxO with a film applied. Frames are paired by the number in the file name --
IMG_7952 everywhere -- so the three do not have to use the same naming scheme, and each of
the three pairings gets the same numbers: the texture bands (fine 1-3 px, grain 3-7 px,
coarse 7-21 px), the level each print sits at, and a block dE2000 for tone.

    dxo-three-way.py DARKROOMS_DIR OURS_DIR [DXO_DIR] [--shots DIR] [--frames N]

The bands are the same measurement used throughout the grain work, in 0-255 luma levels, in
the flattest mid-tone windows of each frame; the colour distance is the same 30 by 20 block
grid the engine's own check uses. Files whose names carry no IMG_ number are skipped, and so
are contact sheets.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, "/home/cedric/workspace/filmlab")

WINDOW = 512
PATCHES = 12
NUMBER = re.compile(r"IMG_(\d{4,})")


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def load(path: Path) -> np.ndarray:
    """RGB, 8 bits, whatever the file held; contact sheets and the like are the caller's."""
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    if a.max() > 255:
        a = a / np.float32(257.0)
    return a


def windows(a: np.ndarray):
    """The flattest mid-tone windows of a print, judged on a blur too coarse for grain."""
    L = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    coarse = box_mean(L, 51)
    gy = np.zeros_like(coarse)
    gx = np.zeros_like(coarse)
    gy[:, 1:-1] = coarse[:, 2:] - coarse[:, :-2]
    gx[1:-1, :] = coarse[2:, :] - coarse[:-2, :]
    busy = box_mean(np.abs(gy) + np.abs(gx), WINDOW // 4)
    level = box_mean(L, WINDOW)
    h, w = L.shape
    ranked = sorted((float(busy[y + WINDOW // 2, x + WINDOW // 2]), y, x)
                    for y in range(0, h - WINDOW, WINDOW // 2)
                    for x in range(0, w - WINDOW, WINDOW // 2))
    over = [s for s in ranked if 100.0 <= float(level[s[1] + WINDOW // 2,
                                                      s[2] + WINDOW // 2]) <= 180.0]
    return [(y, x) for _, y, x in (over or ranked)[:PATCHES]]


def bands(a: np.ndarray, spots) -> tuple[float, float, float]:
    L = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    rows = []
    for y, x in spots:
        win = L[y:y + WINDOW, x:x + WINDOW]
        # each window's own ramp out, so the known tonal lift between programs cannot leak in
        yy, xx = np.mgrid[0:WINDOW, 0:WINDOW]
        A = np.column_stack([np.ones(WINDOW * WINDOW), yy.ravel() * 1e-3, xx.ravel() * 1e-3])
        coef, *_ = np.linalg.lstsq(A, win.ravel(), rcond=None)
        w = (win.ravel() - A @ coef).reshape(WINDOW, WINDOW).astype(np.float32)
        b3, b7, b21 = box_mean(w, 3), box_mean(w, 7), box_mean(w, 21)
        rows.append((float(np.sqrt(np.mean((w - b3) ** 2))),
                     float(np.sqrt(np.mean((b3 - b7) ** 2))),
                     float(np.sqrt(np.mean((b7 - b21) ** 2)))))
    return tuple(np.median(rows, axis=0))


def tone(a: np.ndarray, b: np.ndarray) -> float | None:
    try:
        from filmlab.engine.measure import de2000, srgb_to_lab
    except Exception:
        return None
    if a.shape != b.shape:
        return None
    h, w = a.shape[:2]
    bw, bh = w // 30, h // 20
    cells = [(y, x) for y in range(0, 20 * bh, bh) for x in range(0, 30 * bw, bw)]
    xa = np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0) for y, x in cells])
    xb = np.stack([b[y:y + bh, x:x + bw].reshape(-1, 3).mean(0) for y, x in cells])
    return float(de2000(srgb_to_lab(xa), srgb_to_lab(xb)).mean())


def index(folder: Path) -> dict[str, Path]:
    found = {}
    for p in sorted(folder.glob("*")):
        if not p.is_file() or "contact" in p.name.lower():
            continue
        m = NUMBER.search(p.name)
        if m:
            found.setdefault(m.group(1), p)
    return found


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    shots = None
    for a in argv:
        if a.startswith("--shots="):
            shots = Path(a.split("=", 1)[1])
    if len(args) < 2:
        print(__doc__)
        return 2
    dark, ours = Path(args[0]), Path(args[1])
    dxo = Path(args[2]) if len(args) > 2 else None

    sets = [("Darkrooms", index(dark)), ("filmlab", index(ours))]
    if dxo is not None:
        sets.append(("DxO", index(dxo)))
    for name, idx in sets:
        print(f"  {name:10s} {len(idx)} frame(s)  in {idx and next(iter(idx.values())).parent}")
    common = set(sets[0][1])
    for _, idx in sets[1:]:
        common &= set(idx)
    if not common:
        print("\n  no frame number appears in every set")
        return 2
    print(f"  {len(common)} frame(s) in all {len(sets)} sets")

    print(f"\n  {'frame':10s} {sets[0][0]:>20s} " +
          " ".join(f"{n:>26s}" for n, _ in sets[1:]))
    print(f"  {'':10s} {'fine  grain coarse':>20s} " +
          " ".join(f"{'fine  grain coarse   dE':>26s}" for _ in sets[1:]))
    for number in sorted(common):
        ref = load(sets[0][1][number])
        spots = windows(ref)
        rf, rg, rc = bands(ref, spots)
        line = f"  IMG_{number:8s} {rf:6.2f} {rg:6.2f} {rc:6.2f}   "
        for name, idx in sets[1:]:
            other = load(idx[number])
            f, g, c = bands(other, spots)
            d = tone(ref, other)
            line += (f" {f:6.2f} {g:6.2f} {c:6.2f} "
                     + (f"{d:5.2f}" if d is not None else "  n/a"))
        print(line)
    print("\n  bands are 0-255 luma levels in the flattest mid-tone windows of the "
          "Darkrooms print;\nd  is the block dE2000 of each against Darkrooms, "
          "where the two are the same size")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
