"""Is our print less grainy than Darkrooms', and at which spatial scale?

Both folders hold the same twenty frames at 3648x5472, both as JPEG at quality 100 -- so
size and quality are not the explanation -- and yet ours is 13 MB a print against their
9.6 MB. More bytes at the same size and quality means more *entropy* in ours, which is not
the same thing as more grain: a blurred image with coarse grain over it can compress
smaller than a sharp one with fine noise.

So this measures the texture by frequency band, in the flattest parts of the frame, where
what is left is the processing and not the scene:

    band_fine    L - blur3            one to three pixels: sensor noise, demosaic
    band_grain   blur3 - blur7        three to seven pixels: where film grain lives
    band_coarse  blur7 - blur21       seven to twenty-one: clumping, halation

Predicted before running it: ours is the larger file, so our *fine* band should be the
larger, and the question is which way the *grain* band goes. Darkrooms' missing 'soften'
stage would leave its base smoother, and the same grain over a smoother base reads heavier.

    grain-compare.py THEIRS_DIR OURS_DIR [FRAMES...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

WINDOW = 512
PATCHES = 40


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    """A k by k box mean, from an integral image, with the edges reflected.

    The window a pixel gets is centred on it, which needs k // 2 of reflection at each
    edge; the integral image carries a zero row and column in front.
    """
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w]
             - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def luma(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


def flattest(L: np.ndarray, n: int = PATCHES) -> list[tuple[int, int]]:
    """Windows with the least *scene* in them, judged on a blur too coarse for grain."""
    coarse = box_mean(L, 51)
    gy = np.zeros_like(coarse)
    gx = np.zeros_like(coarse)
    gy[:, 1:-1] = coarse[:, 2:] - coarse[:, :-2]
    gx[1:-1, :] = coarse[2:, :] - coarse[:-2, :]
    busy = box_mean(np.abs(gy) + np.abs(gx), WINDOW // 4)
    h, w = L.shape
    ys = range(0, h - WINDOW, WINDOW // 2)
    xs = range(0, w - WINDOW, WINDOW // 2)
    scored = sorted(((float(busy[y + WINDOW // 2, x + WINDOW // 2]), y, x)
                     for y in ys for x in xs))
    return [(y, x) for _, y, x in scored[:n]]


def bands(L: np.ndarray, y: int, x: int) -> tuple[float, float, float]:
    a = L[y:y + WINDOW, x:x + WINDOW]
    b3, b7, b21 = box_mean(a, 3), box_mean(a, 7), box_mean(a, 21)
    fine = float(np.sqrt(np.mean((a - b3) ** 2)))
    grain = float(np.sqrt(np.mean((b3 - b7) ** 2)))
    coarse = float(np.sqrt(np.mean((b7 - b21) ** 2)))
    return fine, grain, coarse


def profile(L: np.ndarray, y: int, x: int) -> np.ndarray:
    """Mean power in radial frequency bins of a flat window, in cycles a pixel."""
    a = L[y:y + WINDOW, x:x + WINDOW]
    a = a - a.mean()
    win = np.outer(np.hanning(WINDOW), np.hanning(WINDOW)).astype(np.float32)
    f = np.abs(np.fft.rfft2(a * win)) ** 2
    fy = np.fft.fftfreq(WINDOW)[:, None]
    fx = np.fft.rfftfreq(WINDOW)[None, :]
    r = np.sqrt(fy ** 2 + fx ** 2)
    edges = [0.02, 0.05, 0.1, 0.2, 0.3, 0.5]
    return np.array([f[(r >= lo) & (r < hi)].mean() for lo, hi in zip(edges, edges[1:])])


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    theirs, ours = Path(argv[0]), Path(argv[1])
    names = argv[2:] or sorted(p.name for p in theirs.glob("*.jpg"))[:4]

    print(f"\n  {'frame':16s} {'fine theirs/ours':>17s} {'grain theirs/ours':>18s} "
          f"{'coarse theirs/ours':>19s}")
    ratios = {"fine": [], "grain": [], "coarse": []}
    prof_t, prof_o = [], []
    for name in names:
        a, b = theirs / name, ours / name
        if not (a.is_file() and b.is_file()):
            print(f"  {name:16s} missing on one side")
            continue
        Lt, Lo = luma(a), luma(b)
        # the window grid is the same on both: same frame, same size
        spots = flattest(Lt)
        tt = np.array([bands(Lt, y, x) for y, x in spots])
        oo = np.array([bands(Lo, y, x) for y, x in spots])
        mid = np.median(tt, axis=0), np.median(oo, axis=0)
        for i, key in enumerate(("fine", "grain", "coarse")):
            ratios[key].append(mid[0][i] / mid[1][i])
        print(f"  {name:16s} {mid[0][0]:7.3f}/{mid[1][0]:<8.3f} "
              f"{mid[0][1]:8.3f}/{mid[1][1]:<9.3f} {mid[0][2]:9.3f}/{mid[1][2]:<9.3f}")
        prof_t.append(np.median([profile(Lt, y, x) for y, x in spots[:12]], axis=0))
        prof_o.append(np.median([profile(Lo, y, x) for y, x in spots[:12]], axis=0))

    print()
    for key, vals in ratios.items():
        v = np.array(vals)
        print(f"  {key:7s}: theirs is {v.mean():.2f}x ours  "
              f"(per frame {', '.join(f'{x:.2f}' for x in v)})")
    print("\n  the spectrum of a flat window, mean power by band (cycles a pixel):")
    print(f"  {'':22s} {'.02-.05':>9s} {'.05-.1':>9s} {'.1-.2':>9s} {'.2-.3':>9s} {'.3-.5':>9s}")
    for who, prof in (("theirs", prof_t), ("ours", prof_o)):
        m = np.median(prof, axis=0)
        print(f"  {who:22s} " + " ".join(f"{x:9.4g}" for x in m))
    print(f"  {'ratio theirs/ours':22s} " +
          " ".join(f"{x:9.2f}" for x in (np.median(prof_t, axis=0) /
                                         np.median(prof_o, axis=0))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
