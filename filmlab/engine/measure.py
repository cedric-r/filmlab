"""Comparing two prints: sRGB to Lab, and dE2000.

mfilm's own check, from `ml-dev/DEVELOPING.md`: the two pictures are reduced to
30 × 20 blocks of light and compared block by block, "plain dE2000, the mean and
the worst block". The limit it sets for "the same picture" is **1 on the mean and
3 at the worst block** — and it is a limit and not equality because at that level
what is left is grain, the glow's grid, and the JPEG.

Plain CIEDE2000: no parametric weighting (kL = kC = kH = 1).
"""

from __future__ import annotations

import numpy as np

_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                 [0.2126729, 0.7151522, 0.0721750],
                 [0.0193339, 0.1191920, 0.9503041]], dtype=np.float64)
_WHITE = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)
_DELTA = 6.0 / 29.0


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """8-bit sRGB to CIE Lab (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = c @ _XYZ.T
    t = xyz / _WHITE
    f = np.where(t > _DELTA ** 3, np.cbrt(t), t / (3 * _DELTA ** 2) + 4.0 / 29.0)
    lab = np.empty_like(f)
    lab[..., 0] = 116 * f[..., 1] - 16
    lab[..., 1] = 500 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200 * (f[..., 1] - f[..., 2])
    return lab


def de2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Plain CIEDE2000 between two arrays of Lab, element by element."""
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]

    C1 = np.hypot(a1, b1)
    C2 = np.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25.0 ** 7)))
    a1p = (1 + G) * a1
    a2p = (1 + G) * a2
    C1p = np.hypot(a1p, b1)
    C2p = np.hypot(a2p, b2)

    def hue(ap, bp):
        h = np.degrees(np.arctan2(bp, ap))
        return np.mod(h, 360.0)

    h1p = hue(a1p, b1)
    h2p = hue(a2p, b2)

    dLp = L2 - L1
    dCp = C2p - C1p
    dhp = h2p - h1p
    dhp = np.where(dhp > 180, dhp - 360, np.where(dhp < -180, dhp + 360, dhp))
    dhp = np.where(C1p * C2p == 0, 0.0, dhp)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp / 2))

    Lbp = (L1 + L2) / 2
    Cbp = (C1p + C2p) / 2
    hsum = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hsum,
                   np.where(np.abs(h1p - h2p) > 180,
                            np.where(hsum < 360, hsum + 360, hsum - 360) / 2, hsum / 2))

    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp))
         + 0.32 * np.cos(np.radians(3 * hbp + 6)) - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dtheta = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25.0 ** 7))
    Sl = 1 + (0.015 * (Lbp - 50) ** 2) / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc

    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2
                   + Rt * (dCp / Sc) * (dHp / Sh))


def blocks(rgb: np.ndarray, shape=(30, 20)) -> np.ndarray:
    """A picture's mean colour over a grid of blocks -- "30 x 20 blocks of light"."""
    h, w = rgb.shape[0], rgb.shape[1]
    bh, bw = h // shape[1], w // shape[0]
    cut = rgb[:bh * shape[1], :bw * shape[0]].astype(np.float64)
    return cut.reshape(shape[1], bh, shape[0], bw, 3).mean(axis=(1, 3))


def compare(a: np.ndarray, b: np.ndarray, shape=(30, 20)) -> tuple[float, float]:
    """(mean, worst block) dE2000 between two prints of the same size."""
    if a.shape != b.shape:
        raise ValueError(f"the prints are different sizes: {a.shape} and {b.shape}")
    return compare_sizes(a, b, shape)


def compare_sizes(a: np.ndarray, b: np.ndarray, shape=(30, 20)) -> tuple[float, float]:
    """(mean, worst block) dE2000 between prints of any two sizes.

    Both are reduced to the same grid of blocks first, which is the only way two
    sizes can be compared at all. What is left in the difference is what the size
    itself changes -- the grain's clumps, the glow's grid, the enlargement --
    and `DEVELOPING.md` puts a floor under it: "a mean under about 0.3 cannot be
    asked of two pictures of different sizes".
    """
    la = srgb_to_lab(blocks(a, shape))
    lb = srgb_to_lab(blocks(b, shape))
    d = de2000(la, lb)
    return float(d.mean()), float(d.max())
