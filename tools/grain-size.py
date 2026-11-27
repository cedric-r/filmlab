"""How big each one's grain is: the decorrelation length of the grain band, in pixels.

The spectrum ratio said theirs carries ~3x our energy between 8 and 40 px and we carry ~12x
theirs below 3 px, but a ratio of two spectra does not say how big either grain is. This
band-limits each window to the grain band only (0.08 to 0.45 cycles a pixel, which throws
away both the scene's structure and any blur), takes its autocorrelation, and reports the
distance over which it falls by half and to nothing: a short grain, and the sum of rubble.

    grain-size.py THEIRS_DIR OURS_DIR [FRAMES...]
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

WINDOW = 512
PATCHES = 24
LO, HI = 0.08, 0.45          # cycles a pixel: above the scene, below the sensor's finest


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


def grain_band(a: np.ndarray) -> np.ndarray:
    """The window with its ramp and its coarser structure gone, grain band only."""
    h, w = a.shape
    ys, xs = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), ys.ravel() * 1e-3, xs.ravel() * 1e-3])
    coef, *_ = np.linalg.lstsq(A, a.ravel(), rcond=None)
    a = (a.ravel() - A @ coef).reshape(h, w).astype(np.float32)
    win = np.outer(np.hanning(h), np.hanning(h)).astype(np.float32)
    f = np.fft.fft2(a * win)
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    r = np.sqrt(fy ** 2 + fx ** 2)
    return np.real(np.fft.ifft2(f * ((r >= LO) & (r < HI))))


def decorrelation(a: np.ndarray) -> tuple[float, float, float]:
    """Half-width, first zero, and RMS of the grain inside one window."""
    g = grain_band(a)
    g = g - g.mean()
    rms = float(np.sqrt(np.mean(g ** 2)))
    h, w = g.shape
    f = np.fft.fft2(g)
    acf = np.real(np.fft.ifft2(f * np.conj(f)))
    acf = np.fft.fftshift(acf)
    acf /= acf[h // 2, w // 2]
    fy = np.fft.fftshift(np.fft.fftfreq(h))[:, None]
    fx = np.fft.fftshift(np.fft.fftfreq(w))[None, :]
    rad = np.sqrt(fy ** 2 + fx ** 2) * WINDOW          # in pixels
    half = zero = None
    for edge in range(1, 120):
        sel = (rad >= edge - 1) & (rad < edge)
        if not sel.any():
            continue
        v = float(np.median(acf[sel]))
        if half is None and v <= 0.5:
            half = edge
        if zero is None and v <= 0.0:
            zero = edge
            break
    return float(half or 0), float(zero or 0), rms


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    theirs, ours = Path(argv[0]), Path(argv[1])
    names = argv[2:] or sorted(p.name for p in theirs.glob("*.jpg"))[:4]

    print(f"\n  {'frame':16s} {'theirs: half/zero/rms':>28s} {'ours: half/zero/rms':>28s}")
    acc = {"t": [], "o": []}
    for name in names:
        a, b = theirs / name, ours / name
        if not (a.is_file() and b.is_file()):
            print(f"  {name:16s} missing on one side")
            continue
        Lt, Lo = luma(a), luma(b)
        spots = flattest(Lt)
        tt = np.array([decorrelation(Lt[y:y + WINDOW, x:x + WINDOW]) for y, x in spots])
        oo = np.array([decorrelation(Lo[y:y + WINDOW, x:x + WINDOW]) for y, x in spots])
        mt, mo = np.median(tt, axis=0), np.median(oo, axis=0)
        acc["t"].append(mt)
        acc["o"].append(mo)
        print(f"  {name:16s} {mt[0]:8.0f}/{mt[1]:5.0f}/{mt[2]:7.3f} px   "
              f"{mo[0]:8.0f}/{mo[1]:5.0f}/{mo[2]:7.3f} px")
    if acc["t"]:
        mt = np.median(np.array(acc["t"]), axis=0)
        mo = np.median(np.array(acc["o"]), axis=0)
        print(f"\n  over all frames: theirs falls by half at {mt[0]:.0f} px and reaches zero at "
              f"{mt[1]:.0f} px, rms {mt[2]:.3f} luma levels")
        print(f"                   ours   falls by half at {mo[0]:.0f} px and reaches zero at "
              f"{mo[1]:.0f} px, rms {mo[2]:.3f} luma levels")
        print(f"  their grain is {mt[0] / mo[0]:.2f}x our grain's width, "
              f"and the grain's own strength is {mt[2] / mo[2]:.2f}x ours")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
