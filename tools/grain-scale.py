"""Where the two textures actually differ: their grain's size, ours, and the tone removed.

The first pass said ours carries far more energy fine (4.5x at 3-5 px, 20x at 2-3 px) and
theirs more coarse (1.5-2.6x at 10-50 px). The fine end cannot be anything but processing.
The coarse end needs care, because the two programs are also 0.3 dE2000 apart in *tone*, and
a smooth tone difference inside a flat window shows up as low-frequency power -- so each
window has its best-fit plane taken out of it first, which removes any ramp.

Then the radial profile, in fine bins, to find where each one's grain actually peaks: the
answer to "is their grain coarser than ours" is the peak's position, not the total energy.

    grain-scale.py THEIRS_DIR OURS_DIR [FRAMES...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

WINDOW = 512
PATCHES = 24


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    """A k by k box mean, from an integral image, with the edges reflected."""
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
    coarse = box_mean(L, 51)
    gy = np.zeros_like(coarse)
    gx = np.zeros_like(coarse)
    gy[:, 1:-1] = coarse[:, 2:] - coarse[:, :-2]
    gx[1:-1, :] = coarse[2:, :] - coarse[:-2, :]
    busy = box_mean(np.abs(gy) + np.abs(gx), WINDOW // 4)
    h, w = L.shape
    scored = sorted((float(busy[y + WINDOW // 2, x + WINDOW // 2]), y, x)
                    for y in range(0, h - WINDOW, WINDOW // 2)
                    for x in range(0, w - WINDOW, WINDOW // 2))
    return [(y, x) for _, y, x in scored[:n]]


def flat_plane(a: np.ndarray) -> np.ndarray:
    """The window with its best-fit plane taken out: no ramp survives this."""
    h, w = a.shape
    ys, xs = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), ys.ravel() * 1e-3, xs.ravel() * 1e-3])
    coef, *_ = np.linalg.lstsq(A, a.ravel(), rcond=None)
    return (a.ravel() - A @ coef).reshape(h, w).astype(np.float32)


def bands(a: np.ndarray) -> tuple[float, float, float]:
    b3, b7, b21 = box_mean(a, 3), box_mean(a, 7), box_mean(a, 21)
    return (float(np.sqrt(np.mean((a - b3) ** 2))),
            float(np.sqrt(np.mean((b3 - b7) ** 2))),
            float(np.sqrt(np.mean((b7 - b21) ** 2))))


def radial(a: np.ndarray, bins: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """Mean power against radial frequency, log-spaced from 0.004 to 0.5 cycles a pixel."""
    h = a.shape[0]
    win = np.outer(np.hanning(h), np.hanning(h)).astype(np.float32)
    f = np.abs(np.fft.rfft2(a * win)) ** 2
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.rfftfreq(h)[None, :]
    r = np.sqrt(fy ** 2 + fx ** 2)
    edges = np.geomspace(0.004, 0.5, bins + 1)
    centres = np.sqrt(edges[:-1] * edges[1:])
    power = np.array([f[(r >= lo) & (r < hi)].mean() for lo, hi in zip(edges, edges[1:])])
    return centres, power


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    theirs, ours = Path(argv[0]), Path(argv[1])
    names = argv[2:] or [p.name for p in sorted(theirs.glob("*.jpg"))
                          if "contact" not in p.name.lower()]
    shots = Path("/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf/.ekko-tmp/shots")

    print("\n  bands in the flattest windows, with each window's own ramp removed")
    print(f"  {'frame':16s} {'fine':>13s} {'grain':>13s} {'coarse':>13s}   (theirs / ours)")
    ratio = {"fine": [], "grain": [], "coarse": []}
    prof_t, prof_o, peaks = [], [], []
    crops_done = False
    for name in names:
        a, b = theirs / name, ours / name
        if not (a.is_file() and b.is_file()):
            print(f"  {name:16s} missing on one side")
            continue
        Lt, Lo = luma(a), luma(b)
        spots = flattest(Lt)
        wt = np.array([bands(flat_plane(Lt[y:y + WINDOW, x:x + WINDOW])) for y, x in spots])
        wo = np.array([bands(flat_plane(Lo[y:y + WINDOW, x:x + WINDOW])) for y, x in spots])
        mt, mo = np.median(wt, axis=0), np.median(wo, axis=0)
        for i, k in enumerate(("fine", "grain", "coarse")):
            ratio[k].append(mt[i] / mo[i])
        print(f"  {name:16s} {mt[0]:5.3f}/{mo[0]:<7.3f} {mt[1]:5.3f}/{mo[1]:<7.3f} "
              f"{mt[2]:5.3f}/{mo[2]:<7.3f}")
        pt = np.median([radial(flat_plane(Lt[y:y + WINDOW, x:x + WINDOW]))[1]
                        for y, x in spots[:8]], axis=0)
        po = np.median([radial(flat_plane(Lo[y:y + WINDOW, x:x + WINDOW]))[1]
                        for y, x in spots[:8]], axis=0)
        prof_t.append(pt)
        prof_o.append(po)
        centres = radial(np.zeros((WINDOW, WINDOW), dtype=np.float32))[0]
        band = (centres > 0.05) & (centres < 0.4)
        peaks.append((centres[band][np.argmax(pt[band])],
                      centres[band][np.argmax(po[band])]))
        # a pair of crops of one flat window, to look at, magnified by three: the
        # first frame only, and then the loop carries on to the rest of them
        if not crops_done:
            crops_done = True
            y, x = spots[0]
            for who, L in (("theirs", Lt), ("ours", Lo)):
                crop = L[y + 128:y + 128 + 170, x + 170:x + 170 + 256]
                crop = (np.clip(crop, 0, 255)).astype(np.uint8)
                im = Image.fromarray(crop).resize((256 * 3, 170 * 3), Image.NEAREST)
                shots.mkdir(parents=True, exist_ok=True)
                im.save(str(shots / f"grain-crop-{who}.png"))

    print()
    for k, v in ratio.items():
        v = np.array(v)
        print(f"  {k:7s}: theirs is {v.mean():.2f}x ours  "
              f"(range {v.min():.2f} to {v.max():.2f} over {len(v)} frames)")
    print("\n  where each grain peaks, in cycles a pixel (higher = finer, period = 1/f):")
    if peaks:
        import statistics as st
        print(f"  over {len(peaks)} frames: theirs peaks at "
              f"{st.median(t for t, _ in peaks):.3f} c/px, ours at "
              f"{st.median(o for _, o in peaks):.3f} c/px")
    mt, mo = np.median(prof_t, axis=0), np.median(prof_o, axis=0)
    print(f"\n  radial power, theirs over ours, from coarse to fine:")
    print("   ", "  ".join(f"{c:.3f}:{t/o:.2f}" for c, t, o in
                            zip(centres, mt, mo) if 0.02 < c < 0.45))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
