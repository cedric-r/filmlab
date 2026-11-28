"""Grain in micrometres and in density: the units a film is actually specified in.

The band numbers this project has been quoting are print-scale pixels, which shift meaning
between a Large and a Full print and cannot be compared with anything outside the project.
Two published quantities can be, and both are computable from a print:

  * RMS granularity -- the standard deviation of density through a 48 µm circular aperture,
    reported in thousandths of a density unit (sigma_D x 1000). Negs/Spektrafilm's per-stock
    preset table is in exactly this unit, so a print's number can be put beside a film's.
  * the energy at each structure size, in micrometres (10-30, 30-100, 100-300, 300-1000 µm),
    which says where a renderer's texture actually lives.

Three decisions the numbers depend on, each learned the hard way:

  * AT A STATED DENSITY. Granularity is specified at a net density, conventionally about 1.0,
    and a density fluctuation is much larger in the shadows -- the same luminance step is a far
    bigger step in D where D is high -- so an RMS averaged over all tones is a statement about
    which tones were sampled. A first attempt here returned 1912 mD, which is what measuring
    granularity in near-black windows does. Windows are chosen with mean density in 0.8 to 1.2
    (widening only if the roll has none there) and the band actually used is reported.
  * THE SAME WINDOWS FOR EVERYONE, chosen from the *reference* folder (the first one given)
    for each frame, and reused for every renderer. Choosing per folder put each set in a
    different part of the photograph and the comparison was of tonality.
  * WHOLE PIXELS ARE TOO COARSE an edge for micrometry: the autocorrelation's half point is
    interpolated, and the band energies are used for structure size rather than a "decorrelation
    length", because a narrow-band autocorrelation oscillates instead of decaying.

Density needs no scale assumption: D = log10(1/L) for linear luminance L, and multiplying L by
any constant shifts log10 by a constant without touching its variance. Black is floored at
half a code, so the deepest shadow has a finite density.

    grain-in-um.py DIR [DIR ...] [--frames=N] [--mm=36.0] [--self-test]

`--mm` is the frame's long side in millimetres (36 on a 6D, either orientation); micrometres a
pixel come from the print's long side. The first folder is the reference for windows.

STATUS, 2026-11-27 — what this output is good for and what it is not.

  Good: the ratios between renderers. The same frames, the same windows chosen from the first
  folder, the same arithmetic, so a comparison between two prints is sound even where the scale
  is not. Run it on a set of prints and read the "each against the first folder" lines.

  Not yet good: the absolute mD and the comparison with a film's published preset. A flat
  mid-tone window of Darkrooms' own print reads 185 to 298 mD where the presets for high-speed
  black and white are 17 to 44; the pixel-level density sigma is 298 while every band together
  carries 89, so most of the variance is outside the grain scales; and a 7-px box mean of the
  high-passed field divides the sigma by 1.3 where white noise would divide by 7. So there is a
  bridge missing between a print's sRGB codes and a film's density granularity -- the scanning
  transfer, most likely, since the print is a display rendering of a density and not the density
  itself. Do not quote an absolute number from this tool until that bridge is found and the
  self-test extends to cover it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

WINDOW = 512
PATCHES = 24
GRAIN_PERIOD_PX = (2.0, 12.0)      # the grain band, now expressed in pixels then divided by µm
BANDS_UM = ((10, 30), (30, 100), (100, 300), (300, 1000))
APERTURE_UM = 48.0                 # the ISO/Kodak circular aperture for RMS granularity
DENSITY_BANDS = ((0.8, 1.2), (0.6, 1.4), (0.3, 2.0))
NUMBER = re.compile(r"IMG_(\d{4,})")


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def linear(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
        if a.max() > 255.0:                    # a 16-bit export: scale by the dtype, not the name
            a = a / 257.0
    a = a / 255.0                              # the sRGB transfer wants 0-1, not 0-255
    a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return 0.2126 * a[:, :, 0] + 0.7152 * a[:, :, 1] + 0.0722 * a[:, :, 2]


def density(L: np.ndarray) -> np.ndarray:
    floor = (0.5 / 255.0) / 12.92
    return np.log10(1.0 / np.maximum(L, floor)).astype(np.float32)


def windows(D: np.ndarray, band: tuple[float, float], n: int = PATCHES) -> list[tuple[int, int]]:
    """The flattest windows whose mean density sits in `band` — for the reference only."""
    coarse = box_mean(D, 51)
    busy = box_mean(np.abs(np.gradient(coarse)[0]) + np.abs(np.gradient(coarse)[1]), WINDOW // 4)
    h, w = D.shape
    scored = []
    for y in range(0, h - WINDOW, WINDOW // 2):
        for x in range(0, w - WINDOW, WINDOW // 2):
            m = float(D[y:y + WINDOW, x:x + WINDOW].mean())
            if band[0] <= m <= band[1]:
                # the whole window matters: a centre-only score passes a window that is
                # smooth where it is checked and full of photograph everywhere else
                scored.append((float(busy[y:y + WINDOW, x:x + WINDOW].mean()), y, x))
    scored.sort()
    return [(y, x) for _, y, x in scored[:n]]


def pick_windows(D_ref: np.ndarray) -> tuple[list[tuple[int, int]], tuple[float, float]]:
    for band in DENSITY_BANDS:
        spots = windows(D_ref, band)
        if spots:
            return spots, band
    return [], DENSITY_BANDS[-1]


def detrended(a: np.ndarray) -> np.ndarray:
    """The window with its own best-fit plane removed, so a tonal ramp is not texture."""
    h, w = a.shape
    ys, xs = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), ys.ravel() * 1e-3, xs.ravel() * 1e-3])
    coef, *_ = np.linalg.lstsq(A, a.ravel(), rcond=None)
    return (a.ravel() - A @ coef).reshape(h, w).astype(np.float32)


def aperture_rms_md(d: np.ndarray, um_per_px: float) -> float:
    """The density fluctuation about a local mean, sampled through the 48 µm aperture.

    `d` arrives detrended, which removes a tilt only. The local mean is removed here as a box
    mean at 128 px — above the aperture, well below the window — because an aperture RMS is
    defined as a fluctuation about the density it is sitting on, not about a plane.
    """
    local = box_mean(d, 128)
    d = d - local
    k = max(1, int(round(APERTURE_UM / um_per_px)))
    boxes = box_mean(d, k)[k // 2: -k // 2, k // 2: -k // 2]
    return float(np.std(boxes) * 1000.0)


def bandpass(d: np.ndarray, lo_um: float, hi_um: float, um_per_px: float) -> np.ndarray:
    h, w = d.shape
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    f = np.fft.fft2(d * win)
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    r = np.sqrt(fy ** 2 + fx ** 2)
    f_lo, f_hi = um_per_px / hi_um, um_per_px / lo_um
    g = np.real(np.fft.ifft2(f * ((r >= f_lo) & (r < f_hi))))
    return (g - g.mean()).astype(np.float32)


def grain_half_um(d: np.ndarray, um_per_px: float) -> float:
    """Radius at which the grain band's autocorrelation falls to half, interpolated."""
    lo_um, hi_um = GRAIN_PERIOD_PX[0] * um_per_px, GRAIN_PERIOD_PX[1] * um_per_px
    g = bandpass(d, lo_um, hi_um, um_per_px)
    h, w = g.shape
    f = np.fft.fft2(g)
    acf = np.real(np.fft.ifft2(f * np.conj(f)))
    acf = np.fft.fftshift(acf)
    acf /= acf[h // 2, w // 2]
    rad = np.sqrt(np.fft.fftshift(np.fft.fftfreq(h))[:, None] ** 2 +
                  np.fft.fftshift(np.fft.fftfreq(w))[None, :] ** 2) * WINDOW
    prev_edge, prev_val = None, None
    for edge in np.arange(0.5, 200.0, 0.5):
        sel = (rad >= edge - 0.25) & (rad < edge + 0.25)
        if not sel.any():
            continue
        v = float(np.median(acf[sel]))
        if v <= 0.5 and prev_val is not None and prev_val > 0.5:
            span = prev_val - v
            frac = (prev_val - 0.5) / span if span > 1e-9 else 0.0
            return float(prev_edge + frac * 0.5) * um_per_px
        prev_edge, prev_val = edge, v
    return 200.0 * um_per_px


def self_test() -> int:
    bad = 0
    rng = np.random.default_rng(20261127)
    sigma_d = 0.020
    d = rng.normal(0.0, sigma_d, size=(WINDOW, WINDOW)).astype(np.float32)
    for k in (5, 9):
        want = sigma_d * 1000.0 / k
        got = np.std(box_mean(d, k)[k // 2:-k // 2, k // 2:-k // 2]) * 1000.0
        ok = abs(got - want) / want < 0.10
        bad += 0 if ok else 1
        print(f"  {'ok   ' if ok else 'FAIL '} k={k}: known {want:.2f} mD, measured {got:.2f}")

    # a sinusoid of known wavelength must land in its own band, and be absent from a far one.
    # The window weights it down, so the check is a fraction of what the window leaves.
    period, um_per_px = 20.0, 1.0
    ys, xs = np.mgrid[0:WINDOW, 0:WINDOW]
    grat = np.cos(2 * np.pi * xs / period).astype(np.float32)
    win = np.outer(np.hanning(WINDOW), np.hanning(WINDOW)).astype(np.float32)
    wn = np.sqrt(np.mean(((grat - grat.mean()) * win) ** 2))
    inside = np.sqrt(np.mean(bandpass(grat, 15, 30, um_per_px) ** 2))
    outside = np.sqrt(np.mean(bandpass(grat, 300, 1000, um_per_px) ** 2))
    ok = inside > 0.9 * wn and outside < 0.02 * wn
    bad += 0 if ok else 1
    print(f"  {'ok   ' if ok else 'FAIL '} a {period:.0f} px sinusoid: {inside:.3f} of the "
          f"windowed {wn:.3f} in the band it belongs to, {outside:.4f} in 300-1000")
    return 0 if not bad else 1


def index(folder: Path) -> dict[str, Path]:
    found = {}
    for p in sorted(folder.glob("*")):
        m = NUMBER.search(p.name)
        if m and p.is_file() and "contact" not in p.name.lower():
            found.setdefault(m.group(1), p)
    return found


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    frames = next((int(a.split("=")[1]) for a in argv if a.startswith("--frames=")), 8)
    mm = next((float(a.split("=")[1]) for a in argv if a.startswith("--mm=")), 36.0)
    if "--self-test" in argv:
        print("\n  self-test")
        return self_test()
    if not args:
        print(__doc__)
        return 2

    folders = [Path(a) for a in args]
    idxs = [index(f) for f in folders]
    numbers = sorted(set.intersection(*(set(i) for i in idxs)))[:frames]
    if not numbers:
        print("  no shared frames")
        return 1

    print(f"\n  grain in the units a film is specified in — {len(numbers)} frames")
    print(f"  RMS granularity through a {APERTURE_UM:.0f} µm aperture, sigma_D x 1000, "
          f"measured at the reference's own density. Negs/Spektrafilm's presets are in this "
          f"unit: Tri-X 17 in D-76, 44 pushed · Delta 3200 19 · HP5+ 16 · Double-X 14 · "
          f"TMAX 100 8 · Acros 7\n")

    acc = {f: {"ap": [], "gh": [], "bands": []} for f in folders}
    used_bands: dict[Path, set] = {f: set() for f in folders}
    per_frame: dict[Path, int] = {f: 0 for f in folders}

    for number in numbers:
        ref_L = linear(idxs[0][number])
        ref_D = density(ref_L)
        spots, band = pick_windows(ref_D)
        if not spots:
            continue
        with Image.open(idxs[0][number]) as im:
            long_side = max(im.size)
        um_per_px = (mm * 1000.0) / long_side
        for folder, idx in zip(folders, idxs):
            if number not in idx:
                continue
            D = density(linear(idx[number]))
            ap, gh, bands = [], [], []
            for y, x in spots:
                d = detrended(D[y:y + WINDOW, x:x + WINDOW])
                ap.append(aperture_rms_md(d, um_per_px))
                gh.append(grain_half_um(d, um_per_px))
                bands.append([float(np.sqrt(np.mean(bandpass(d, lo, hi, um_per_px) ** 2)) * 1000.0)
                              for lo, hi in BANDS_UM])
            acc[folder]["ap"].append(float(np.median(ap)))
            acc[folder]["gh"].append(float(np.median(gh)))
            acc[folder]["bands"].append(np.median(np.array(bands), axis=0))
            used_bands[folder].add(band)
            per_frame[folder] += 1

    results = {}
    for folder in folders:
        if not acc[folder]["ap"]:
            print(f"  {folder.name[:24]:24s} nothing measured")
            continue
        m_ap = float(np.median(acc[folder]["ap"]))
        m_gh = float(np.median(acc[folder]["gh"]))
        m_bands = np.median(np.array(acc[folder]["bands"]), axis=0)
        results[folder] = (m_ap, m_gh, m_bands)
        rng = max(used_bands[folder])
        print(f"  {folder.name[:24]:24s} {per_frame[folder]} frames, "
              f"windows at density {rng[0]:.1f}-{rng[1]:.1f} "
              f"({um_per_px:.2f} µm a pixel, aperture {max(1, round(APERTURE_UM / um_per_px))} px)")
        print(f"      48 µm aperture RMS  {m_ap:6.1f} mD      grain half-width {m_gh:5.1f} µm")
        print("      energy by structure size: " +
              "  ".join(f"{lo}-{hi} µm {v:5.1f}" for (lo, hi), v in zip(BANDS_UM, m_bands)))

    if len(results) > 1:
        print("\n  and each against the first folder (the reference), per structure size:")
        ref = results[folders[0]]
        for folder in folders[1:]:
            if folder not in results:
                continue
            ratios = results[folder][2] / np.maximum(ref[2], 1e-9)
            print(f"  {folder.name[:24]:24s} aperture {results[folder][0] / ref[0]:5.2f}x   " +
                  "  ".join(f"{lo}-{hi} {v:5.2f}" for (lo, hi), v in zip(BANDS_UM, ratios)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))