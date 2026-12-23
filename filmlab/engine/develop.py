"""The develop: from the frame's linear picture to a print.

Steps 5 to 9 of mfilm's pipeline, as `fos_dev.c` does them, plus the file.

    5  the scanner's exposure -- the frame is keyed to `SCAN_KEY`, mfilm's 0.11,
       and the film stock's own offset is added on top
    6  the vignette -- 1 - 0.06x^2 - 0.06y^2 across the print
    7  halation -- the highlights' glow, gathered on a quarter-size grid from the
       *screen* print and spread two [1 2 1] passes each way
    8  the film's colour table, tetrahedral
    9  grain -- a draw at every print pixel, spread into clumps by the stock's
       `grain_size`, added strongest in the mid tones

The print's size is the one thing that varies, and there are four of them
(`Size`). mfilm's camera draws three: Small, its own 720 x 480 screen print,
Medium at three sensor pixels to a print pixel and Large at two. The exposure
and the glow are always measured at 720 x 480 and then applied to the bigger
grid, which is why a size costs nothing but the arithmetic of the enlargement.
Those three are mfilm's and are checked against mfilm's own prints.

**Full -- one to one, every pixel of the RAW -- is the fourth, and it is not
mfilm's.** mfilm's camera cannot draw below two by two: at two by two a print
pixel holds one red, two greens and a blue, which is what the whole design
assumes ("nothing to interpolate"). At one to one a site holds *one* sample of
*one* colour and the other two are empty, so Full needs a demosaic in front of
these stages -- a change to the sampling, not to the developing -- and that
demosaic is the one place in the engine with no mfilm to be right against.
See `_demosaic`.

**A push or a pull** is the roll's own, in whole stops: the print's toe comes down (a push) or up
(a pull) in proportion to the stops and falls away squared towards the highlights, and the grain's
strength rises by a factor that doubles at one stop and triples at two. Both are `fos_dev_push`'s
numbers, the second from Kodak's motion picture guidance and labelled a transfer to C-41 and black
and white. With no push both are the identity.
"""

from __future__ import annotations

import enum
import os

import numpy as np

from . import cineon, exif, noise
from .look import Look, film_color
from .table import Table

class Size(enum.IntEnum):
    """The print's sizes: mfilm's three, and one it has not got.

    mfilm's camera numbers its own three (`fos.h`, `FOS_SIZE_*`), and the order
    is kept here so the two can be read side by side. The sensor's pixels two by
    two is as far as the camera goes, and that is Darkrooms' smallest print too,
    so **Full** is below the size either of them draws.
    """

    SMALL = 0           # the screen's print: 720 x 480, the picture inside it
    MEDIUM = 1          # a third of the sensor each way
    LARGE = 2           # half of it: mfilm's biggest, Darkrooms' smallest
    FULL = 3            # one to one, every pixel of the RAW


# the raw samples to a print pixel each way. Small is not a bin at all -- the
# screen's print is frame.py's mapping of the crop onto 720 x 480 -- and the
# other two are mfilm's `big_bin()`: three, and two.
SIZE_BIN = {Size.SMALL: 0, Size.MEDIUM: 3, Size.LARGE: 2, Size.FULL: 1}
SIZE_NAMES = {Size.SMALL: "Small", Size.MEDIUM: "Medium", Size.LARGE: "Large",
              Size.FULL: "Full"}

#: A push or a pull: the same stage mfilm's camera runs, `fos_dev_push`, from the same numbers.
#:
#: `PUSH_TOE` is what a stop moves the bottom of the print by, per channel, before the 60: mfilm has
#: 0.04 red, 0.03 green and 0.02 blue, and a monochrome stock uses the green figure on all three so
#: its print stays neutral. `PUSH_GRAIN` is the grain's own rise per stop: Kodak's motion picture
#: guidance on ECN-2 gives additive granularity increases of about 10 to 12 units on stocks that sit
#: near 4 to 5, so **one stop doubles the grain and two triple it** -- a transfer to C-41 and to
#: black and white that both sides label untested. A pull has no source at all: it is the same
#: mechanism with half the factor and the sign reversed, and labelled an assumption on both sides.
PUSH_TOE = (0.04, 0.03, 0.02)
PUSH_GRAIN = 1.00


def push_tone(stops: int, mono: bool = False) -> np.ndarray | None:
    """A push's tone: a 3 x 256 table of the print's own levels, or None for no push at all.

    A push darkens the low half of the print, which is what a longer development's steeper toe
    does, and the change falls away squared towards the top, so nothing happens at 255 whatever
    the push. A pull is the same table with the sign of the stops, and gently.
    """
    if not stops:
        return None
    value = np.arange(256, dtype=np.float32)
    f = np.float32(1.0) - value / np.float32(255.0)
    tone = np.empty((3, 256), dtype=np.uint8)
    for ch in range(3):
        toe = PUSH_TOE[1] if mono else PUSH_TOE[ch]
        moved = np.float32(toe) * np.float32(stops) * np.float32(60.0) * f * f
        tone[ch] = np.clip(value - moved + np.float32(0.5), 0, 255).astype(np.uint8)
    return tone


def push_grain(stops: int) -> float:
    """The grain the push leaves: 1 with none, doubling at one stop and tripling at two."""
    if not stops:
        return 1.0
    return 1.0 + (PUSH_GRAIN if stops > 0 else PUSH_GRAIN * 0.5) * float(stops)


def size_of(what) -> Size:
    """A `Size`, from a `Size`, its name, or its number."""
    if isinstance(what, Size):
        return what
    if isinstance(what, str):
        return Size[what.strip().upper()]
    return Size(what)


GW, GH = 180, 120                       # the halation grid: the print's quarters

#: How many rows of the print `_finish` works at once. A trade, and measured both
#: times it has been measured, because the thing being traded changed.
#:
#: It was 4 while each pass was a row of its own and the block decided how many bytes
#: a pass had to hold: 64 rows is 5.6 MB an array, past the cache at Full, and four
#: frames at once paid forty seconds for that. Then the grain stopped blending each
#: draw row once for every print row that leans on it, and started blending the
#: window's rows once and applying the same taps down them -- so 2 * vx rows of every
#: block are now blended twice, once for this block and once for the next, and the
#: block size buys that fraction rather than the cache: 22/16 of the work at 16 rows
#: against 10/4 at four.
#:
#:   rows   _finish at Full   the grain in it
#:      4         8.33s             3.71s
#:     16         7.63s             3.22s
#:     64         8.07s             3.23s
#:
#: 16 sits between the two: little enough redundancy to be worth paying, little enough
#: of itself to stay in cache. All three print the same bytes from the same draws --
#: the row blend is recomputed, never approximated -- which `tools/check-print.py`
#: holds at whichever size this is.
BLOCK_ROWS = 16

# What the scanner brings the frame's key to, and **the two programs do not agree
# on it: this is all of their difference on a frame.** mfilm keys to 0.11 --
# proven by its own log, "key 0.0752, +0.549 EV", since log2(0.11 / 0.0752) is
# 0.549 to the digit -- and this engine is the arithmetic checked against mfilm,
# so 0.11 is the default and every exact check stays exact at it.
#
# Darkrooms keys to 0.105, 4.5 per cent of exposure lower. Measured against
# Darkrooms' own prints of the photographer's own frames, sweeping the exposure
# and nothing else: IMG_7794 reads 0.616 at mfilm's key and 0.269 at 0.1050 at
# Large, 0.638 and 0.314 at Full; IMG_7795 reads 0.634 and 0.312 at Full; and
# both frames put the optimum at the same EV, -0.0646. A key is the shape that
# fits: one exposure for a whole frame, the same at every print size, showing in
# the film's own table as a constant offset through the mid tones that fades to
# nothing in the shadows -- which is what this difference looks like, and what
# neither a density offset nor anything spatial looked like.
#
# The desktop's name for the term survives in its compiled code: `expose(slide,
# BASE_EV, scan_ev, ev, balance, balance_gains)` with SCAN_KEY, SCAN_RANGE and
# SLIDE_EV beside it -- and mfilm's own film table defines `slide` as "reversal
# film: no lab scanner exposure correction". Whether the 0.005 is the key or a
# base exposure cannot be told from a print, and needs a slide frame to settle;
# that it is one constant exposure, the same on two frames, can be.
SCAN_KEY = 0.11                         # mfilm's: the arithmetic the engine is verified at
SCAN_KEY_DARKROOMS = 0.105              # Darkrooms': what its own prints are matched at

#: Auto levels: the share of the print's own pixels allowed to clip at each end, and
#: the most it may stretch by. Off by default -- with no stretch the print is what
#: it was, byte for byte -- and it is not mfilm's arithmetic: neither the camera
#: nor the desktop has this stage.
STRETCH_CLIP = 0.001
STRETCH_GAIN_MAX = 4.0
GRAIN_TAP = np.array([
    [256, 256, 256, 256, 256, 256, 254, 252, 246, 242, 238, 236, 232, 228, 216, 206,
     200, 200, 192, 190, 182, 174, 172, 170, 166, 162, 156, 150, 144, 138, 134, 132,
     130, 130, 128, 126, 126, 126, 124, 122, 120, 118, 116, 112, 112, 108, 108, 104, 102],
    [0, 0, 0, 0, 0, 0, 1, 2, 5, 7, 9, 10, 12, 13, 19, 24,
     25, 25, 27, 29, 32, 36, 37, 37, 39, 42, 44, 45, 46, 47, 48, 48,
     50, 50, 50, 49, 49, 48, 48, 47, 46, 45, 45, 45, 45, 45, 45, 46, 47],
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1,
     3, 3, 4, 4, 4, 5, 5, 5, 5, 5, 6, 7, 9, 10, 11, 12,
     11, 11, 12, 13, 13, 14, 14, 15, 16, 17, 18, 19, 19, 20, 20, 21, 21],
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
     0, 0, 1, 0, 1, 0, 0, 1, 1, 0, 0, 1, 1, 2, 2, 2,
     2, 2, 2, 3, 3, 3, 4, 5, 6, 7, 7, 8, 8, 9, 9, 9, 9],
], dtype=np.int64)

GRAIN_W = np.array([0, 139, 223, 247, 253, 246, 203, 116, 0], dtype=np.int64)
GRAIN_GAIN = np.float32(1.7320508)      # sqrt 3: the lab's normalised normal from a flat draw
GRAIN_CLUMP_MAX = np.float32(1.5)
CIN_LOOKUP = None

# The demosaic's filters, over 8: Malvar, He and Cutler, "High-Quality Linear
# Interpolation for Demosaicing of Bayer-Patterned Color Images" (ICASSP 2004),
# Table 1. The layout they are set out for is this engine's: the site whose row
# and column parities are both even is red, both odd is blue, and the other two
# are green.
_MHC_G = np.array([                     # green, at a red or a blue site
    [0, 0, -1, 0, 0],
    [0, 0, 2, 0, 0],
    [-1, 2, 4, 2, -1],
    [0, 0, 2, 0, 0],
    [0, 0, -1, 0, 0],
], dtype=np.float64)

_MHC_RB_AT_G = np.array([               # red at a green in a red row: along the row
    [0, 0, 0.5, 0, 0],
    [0, -1, 0, -1, 0],
    [-1, 4, 5, 4, -1],
    [0, -1, 0, -1, 0],
    [0, 0, 0.5, 0, 0],
], dtype=np.float64)

_MHC_OPP_AT_RB = np.array([             # blue at a red site, red at a blue one
    [0, 0, -1.5, 0, 0],
    [0, 2, 0, 2, 0],
    [-1.5, 0, 6, 0, -1.5],
    [0, 2, 0, 2, 0],
    [0, 0, -1.5, 0, 0],
], dtype=np.float64)

# what each of the four kinds of site takes, by its (row parity, column parity):
# `None` is the site's own sample, which needs no filter, and the two greens of
# a green site turn on whether its row is a red one or a blue one
_DEMOSAIC = {
    (0, 0): {0: None, 1: _MHC_G, 2: _MHC_OPP_AT_RB},          # a red site
    (1, 1): {2: None, 1: _MHC_G, 0: _MHC_OPP_AT_RB},          # a blue site
    (0, 1): {1: None, 0: _MHC_RB_AT_G, 2: _MHC_RB_AT_G.T},    # green in a red row
    (1, 0): {1: None, 0: _MHC_RB_AT_G.T, 2: _MHC_RB_AT_G},    # green in a blue row
}


def cin_table():
    """`tables_ready()`: linear (4096 = 1.0) to a grid position, 1/256.

    4096 entries up to 1.0, then steps of 16 up to 16 -- so it is a lookup, not
    a logarithm, once per pixel per channel.
    """
    global CIN_LOOKUP
    if CIN_LOOKUP is None:
        n = 4096 + 3841
        lin = np.where(np.arange(n) < 4096,
                       np.arange(n) / 4096.0,
                       (4096 + (np.arange(n) - 4096) * 16) / 4096.0)
        CIN_LOOKUP = np.array([cineon.grid_position(int(v * 4096))
                               for v in lin], dtype=np.int32)
    return CIN_LOOKUP


def _sites(win, ys, xs, dy, dx):
    """The sites (`ys` + dy, `xs` + dx) of the padded window, as a strided view.

    `ys` and `xs` are every other row and every other column, so their neighbours are too,
    two over: a slice of a window padded by two. The padding is the window's own two edge
    rows and columns, which is the same rule the filters' clamp applies -- `x > 0 ? x - 1 :
    0` -- so the values are the ones the clamp would have produced, without a gather.
    """
    return win[ys[0] + dy + 2: ys[0] + dy + 2 + 2 * len(ys): 2,
               xs[0] + dx + 2: xs[0] + dx + 2 + 2 * len(xs): 2]


def cin_pos(lin):
    """The grid position of a linear value (0..65535, 4096 = 1.0)."""
    t = cin_table()
    i = np.where(lin < 4096, lin, np.where(lin > 65535, 4096 + 3840, 4096 + ((lin - 4096) >> 4)))
    return t[np.clip(i, 0, 4096 + 3840)]


def draw(seed, i, j, c):
    """`draw()`: the grain's lattice, one point at a time, in uint32 -- so `i` and
    `j` may be arrays.

    The wraparound is the point of it, and uint32 does it by itself: a step masked to the
    low 32 bits and an unmasked 32-bit step are the same number, because the mask and the
    wrap are the same keep-the-low-32. Half the bytes through every step, and 32-bit
    multiplies where the masked form needed 64-bit ones. Verified against the masked form
    on 8,388,608 pixels before it was written: identical.
    """
    i = np.asarray(i, dtype=np.uint32)
    j = np.asarray(j, dtype=np.uint32)
    # the two constants are above 2^31, so the scalar products are masked in Python rather
    # than left to a numpy scalar overflow; the arrays wrap silently, which is the point
    h = (np.uint32(seed & 0xFFFFFFFF)
         ^ (i * np.uint32(0x9E3779B1))
         ^ (j * np.uint32(0x85EBCA77))
         ^ np.uint32((c * 0xC2B2AE3D) & 0xFFFFFFFF))
    h = h ^ (h >> np.uint32(15))
    h = h * np.uint32(0x2545F491)
    h = h ^ (h >> np.uint32(13))
    h = h * np.uint32(0x9E3779B1)
    h = h ^ (h >> np.uint32(16))
    return (h >> np.uint32(16)).astype(np.int32) - 32768


def grain_clump(look: Look, w: int, ref: int) -> int:
    """The clump's sigma on a print `w` wide, in 1/256 of a pixel."""
    sigma = np.float32(look.grain_size) * np.float32(w) / np.float32(ref)
    sigma = min(sigma, GRAIN_CLUMP_MAX)
    return int(np.float32(256.0) * sigma + np.float32(0.5))


def grain_taps(sigma: int):
    k = min(max((sigma + 4) >> 3, 0), 48)               # `k = (sigma + 4) >> 3`, clamped
    return int(GRAIN_TAP[0][k]), int(GRAIN_TAP[1][k]), int(GRAIN_TAP[2][k]), int(GRAIN_TAP[3][k])


def grain_blur(q3, q2, q1, q0):
    return np.float32(65536.0) / np.float32(q3 * q3 + 2 * (q2 * q2 + q1 * q1 + q0 * q0))


def grain_strength(grain, w, w_half, q3, q2, q1, q0):
    s = int(np.float32(grain) * np.float32(255) * GRAIN_GAIN * np.float32(256)
            * grain_blur(q3, q2, q1, q0))
    return (s * (256 if w >= w_half else w * 256 // w_half)) >> 8


def grain_weight(l):
    """The weight the grain is added by at a print pixel's luma, 1/256."""
    i = np.clip(l >> 5, 0, 7)
    f = l & 31
    w0, w1 = GRAIN_W[i], GRAIN_W[i + 1]
    up = w1 >= w0
    return np.where(up, w0 + ((w1 - w0) * f >> 5), w0 - ((w0 - w1) * f >> 5))


#: The same weight, for all 256 lumas a print pixel can have. The function above is pure
#: and its argument is a byte, so the whole of it is 256 answers -- built here by calling
#: that function, so this is the same arithmetic evaluated once rather than a second
#: implementation of it, and a table lookup where there used to be about sixteen passes
#: over a full-width row.
GRAIN_WEIGHT = grain_weight(np.arange(256, dtype=np.int64)).astype(np.uint16)


#: How far a softening has to spread the light to reproduce Darkrooms' prints, in the print's
#: own pixels. Fitted, not transcribed: mfilm has no such stage, so there was nothing to
#: transcribe it from.
#:
#: Fitted against Darkrooms' own prints of all twenty frames of roll 107, scored where a
#: low-pass is responsible -- 0.1 cycles a pixel and finer -- as the RMS of log2(theirs over
#: ours) across the bands: 2.228 with no soften, 1.355 at 0.85, 1.295 at this value. Larger
#: than the linear-light arithmetic alone suggests, because the blur is in linear light and
#: the measurement is on the gamma-encoded print, where the same filter reads smaller.
#:
#: FILMLAB_SOFTEN_SIGMA moves it, so that the fit can sweep it without editing this file.
#:
#: The sigma a print uses is the stock's own `soft`, scaled to the size being drawn: mfilm
#: states it in full-res pixels, so Full uses it as written, Large (bin 2) halves it and Medium
#: (bin 3) takes a third. mfilm's camera applies no softness at all and the 720-wide screen print
#: is that path, so Small is not softened and its bytes are untouched by this.
#: FILMLAB_SOFTEN_SIGMA, set to anything at or above zero, overrides the stock for a sweep.
#:
#: Before this, one fitted number stood in for all 68 stocks, and was switched off.
#: OFF BY DECISION, 2026-11-27. Cedric's call, and the smaller one: keep Darkrooms' numbers,
#: do not apply its softening, and do NOT manufacture coarse grain to make up the difference.
#: DxO does not soften either, and the sharper fine end is the result people pay it for, so
#: this drops the one fitted number in the port and the engine goes back to being mfilm's
#: arithmetic throughout. The coarseness is deliberately not forced: mfilm's grain is what it
#: is and inventing 10-40 px structure it has not got would be a fit, not a transcription.
#: The cost is on the record: the fitted 1.15 took the 1-3 px band from 1.9 to 1.1 times
#: Darkrooms' and the colour match from 1.015 to 0.935 dE2000 on roll 107. At nought
#: `soften()` returns its input untouched, so the print is byte-identical to what it was
#: before the stage existed -- which the print check proves by asking for its old pins back.
SOFTEN_SIGMA = float(os.environ.get("FILMLAB_SOFTEN_SIGMA", "-1.0"))


def gaussian_taps(sigma: float) -> np.ndarray:
    """A normalised 1D Gaussian, wide enough to be nothing at its ends."""
    r = max(1, int(np.ceil(2.5 * np.float32(sigma))))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x * x) / np.float32(2.0 * sigma * sigma))
    return (k / k.sum()).astype(np.float32)


def soften(lin: np.ndarray, sigma: float = SOFTEN_SIGMA) -> np.ndarray:
    """Light spreading through the emulsion, one channel at a time.

    A channel at a time, padded by reflection, because at Full the three together are
    240 MB and a worker already peaks at 2.6 GB: this way the extra alive at once is one
    channel's worth, and a pixel at the edge keeps its own value. A Gaussian of sigma s
    multiplies the amplitude at f cycles a pixel by exp(-2 pi^2 s^2 f^2), so five pixels
    and coarser come through where they were.
    """
    if sigma <= 0:
        return lin
    k = gaussian_taps(sigma)
    r = (len(k) - 1) // 2
    out = np.empty_like(lin)
    for c in range(lin.shape[2]):
        # in float, because `lin` is mfilm's own integer arithmetic and a blur of integers
        # is a blur of its own rounding: the stage leaves integers behind it
        plane = lin[:, :, c].astype(np.float32)
        for axis in (1, 0):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r, r)
            p = np.pad(plane, pad, mode="edge")
            acc = np.zeros_like(plane)
            for i, kv in enumerate(k):
                sl = [slice(None), slice(None)]
                sl[axis] = slice(i, i + plane.shape[axis])
                acc += p[tuple(sl)] * kv
            plane = acc
        out[:, :, c] = np.floor(plane + np.float32(0.5))
    return out


def _vignette(n):
    t = (np.float32(2.0) * np.arange(n, dtype=np.float32) / np.float32(n - 1)
         - np.float32(1.0)).astype(np.float32)
    return (np.float32(0.06) * t * t * np.float32(4096)).astype(np.int32)


def _glow_pos(p, n):
    """`glow_pos()`: the cell and the weight of the next, in 1/8. `p` may be fractional."""
    t = (2 * np.asarray(p, dtype=np.float64) - 3)
    t = np.where(t < 0, t - 0.5, t + 0.5).astype(np.int64)
    cell = np.where(t < 0, 0, np.where((t >> 3) >= n - 1, n - 2, t >> 3))
    frac = np.where(t < 0, 0, np.where((t >> 3) >= n - 1, 8, t & 7))
    return cell.astype(np.int64), frac.astype(np.int64)


class Develop:
    """One frame, one film: the print.

    `level` is the enlargement the camera would use -- 2 for Large, 3 for Medium.
    """

    def __init__(self, frame, look: Look, table: Table | None = None, seed_frame: int = 1,
                 scan_key: float = SCAN_KEY, ev: float = 0.0,
                 denoise: tuple | None = None, body=None, push: int = 0,
                 stretch: bool = False):
        self.frame = frame
        self._exif_tags = None      # the camera's tags: read once, not once per size
        self.look = look
        self.soft_px = 0.0        # set per size in picture(); zero means no soften
        # (strength, factor, times) forced by a tool, and/or this camera's own measured
        # profile (`filmlab.bodies`). None for both is the arithmetic as it was, byte for byte.
        self.denoise = denoise
        self.body = body
        # the roll's own push or pull, in whole stops, clamped to the two the camera's setting has:
        # 0 is the arithmetic as it was, byte for byte
        self.push = max(-2, min(2, int(push or 0)))
        # auto levels: the print's own black and white points, stretched to the full range
        # as a printer would set them. False is the arithmetic as it was, byte for byte.
        self.stretch = bool(stretch)
        self._levels = None       # (black point, gain) from the screen print, measured once
        self.table = table if table is not None else Table.mixed(look)
        self.seed = (12345 + seed_frame * 7919) & 0xFFFFFFFF
        self.black16 = frame.black16
        self.clip = frame.clip
        self.pre = frame.pre
        self.mat = frame.mat

        # 5: the scanner's measurement is taken on the screen print, before the film
        self.sums_screen = frame._sums()
        # a plain float, never a np.float32: at the default this has to give the
        # same byte as `0.11` did before the parameter existed
        self.scan_key = float(scan_key)
        # the photographer's judgement, in stops, on top of the film's own offset and
        # the scanner's: +0.5 is half a stop brighter. Adding zero is exact, so this
        # changes nothing at the default and every byte-exact check is untouched.
        self.ev = float(ev)
        self.key, self.ev_scanner = frame.scanner(self.sums_screen, self.scan_key)
        k = np.float32(np.exp2(np.float32(self.ev_scanner) + np.float32(look.ev)
                               + np.float32(self.ev)))
        self.mul = int(k * np.float32(4096) + np.float32(0.5))
        self.thr = int(np.float32(look.hal_thr) * np.float32(4096))
        self.hal = [int(np.float32(look.halation) * np.float32(look.hal_tint[c]) * np.float32(256))
                    for c in range(3)] if look.halation > 0 else [0, 0, 0]

        # the screen print is frame.py's mapping (the crop scaled to 720x480);
        # the big print is a different mapping again (raw rows divided by the
        # level), so the two cannot share a helper
        #
        # `_expose` hands back the picture, so the 720-wide canvas the glow is
        # gathered on is put back here: on a portrait frame the picture is `ow`
        # wide at `ox0`, and `stage_glow` works over the whole canvas either way.
        screen = self._expose(self.sums_screen, *self.frame._counts(), 720, 480)
        g = frame.geom
        self._lin_screen = np.zeros((480, 720, 3), dtype=np.int64)
        self._lin_screen[:, g.ox0:g.ox0 + g.ow] = screen
        self.glow = self._gather(self._lin_screen) if look.halation > 0 else None

    # -- the sampling -----------------------------------------------------

    def _grid(self, level: int):
        """The row and column maps at an enlargement: each print pixel takes a
        block of `level` x `level` raw samples, which is mfilm's `a / f`."""
        g = self.frame.geom
        # a portrait print is the sensor turned (`rows_axis_x` in fos_dev.c): its
        # width is the crop's height, and a block of raw *rows* is a print
        # *column*. `frame.py` turns the screen print the same way (`_mapping`,
        # and its own portrait `_counts`). A sample's colour still comes from the
        # raw coordinates, whichever way its block is placed.
        bw = (g.crop_h if g.portrait else g.crop_w) // level
        bh = (g.crop_w if g.portrait else g.crop_h) // level
        rlen = bw if g.portrait else bh      # what the raw rows map onto
        clen = bh if g.portrait else bw      # and what the raw columns do
        rows = np.arange(g.crop_t, g.crop_t + g.crop_h) - g.crop_t
        row_ok = rows < rlen * level
        row_at = np.where(row_ok, rows // level, -1)
        if g.rflip:
            row_at = np.where(row_ok, rlen - 1 - row_at, -1)
        cols = np.arange(g.crop_l, g.crop_l + g.crop_w) - g.crop_l
        col_ok = cols < clen * level
        col_at = np.where(col_ok, cols // level, -1)
        if g.cflip:
            col_at = np.where(col_ok, clen - 1 - col_at, -1)
        row_class = (np.arange(g.crop_t, g.crop_t + g.crop_h) ^ g.rphase) & 1
        col_odd = np.arange(g.crop_l, g.crop_l + g.crop_w) & 1
        return (bw, bh, row_ok, row_at, rows, row_class, col_ok, col_at, cols, col_odd)

    def _counts(self, grid):
        bw, bh, row_ok, row_at, _, row_class, col_ok, col_at, _, col_odd = grid
        if not self.frame.geom.portrait:
            er = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 0), minlength=bh)[:bh]
            orf = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 1), minlength=bh)[:bh]
            ec = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 0), minlength=bw)[:bw]
            oc = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 1), minlength=bw)[:bw]
            return (er.astype(np.int64).reshape(bh, 1), orf.astype(np.int64).reshape(bh, 1),
                    ec.astype(np.int64).reshape(1, bw), oc.astype(np.int64).reshape(1, bw))
        # the raw rows are the print's columns here, so a colour and the axis it
        # is counted along exchange places -- what frame.py's own portrait
        # `_counts()` does for the screen print
        er = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 0), minlength=bw)[:bw]
        orf = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 1), minlength=bw)[:bw]
        ec = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 0), minlength=bh)[:bh]
        oc = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 1), minlength=bh)[:bh]
        return (er.astype(np.int64).reshape(1, bw), orf.astype(np.int64).reshape(1, bw),
                ec.astype(np.int64).reshape(bh, 1), oc.astype(np.int64).reshape(bh, 1))

    def _sums(self, grid, chunk=64):
        bw, bh, row_ok, row_at, _, _, col_ok, col_at, _, col_odd = grid
        g = self.frame.geom
        crop = self.frame.cfa[g.crop_t:g.crop_t + g.crop_h, g.crop_l:g.crop_l + g.crop_w]
        flat = np.zeros(bh * bw * 3, dtype=np.int64)
        for start in range(0, g.crop_h, chunk):
            stop = min(start + chunk, g.crop_h)
            ok = row_ok[start:stop]
            if not ok.any():
                continue
            ra = np.where(ok, row_at[start:stop], 0)
            block_ok = ok[:, None] & col_ok[None, :]
            colour = (((np.arange(g.crop_t + start, g.crop_t + stop) ^ g.rphase)[:, None] & 1)
                      + col_odd[None, :])
            if not g.portrait:
                idx = 3 * (ra[:, None] * bw + col_at[None, :]) + colour
            else:
                # the print's row comes from the raw columns, its column from the
                # raw rows: the block lands transposed
                idx = 3 * (col_at[None, :] * bw + ra[:, None]) + colour
            flat += np.bincount(idx[block_ok], weights=crop[start:stop][block_ok].astype(np.float64),
                                minlength=flat.size).astype(np.int64)
        return flat

    # -- 5: the exposure --------------------------------------------------

    def _camera(self, sums, n, scale=None):
        """`expose_cam()`: what the frame's own values are at each print pixel.

        `sums` is what the raw samples that fell in the pixel add up to, per
        channel, and `n` how many there were. A block average arrives with four
        or sixteen of them; an interpolated pixel arrives with 128 to the sample
        (`_full_linear`), which is what makes one road serve both.

        `scale` says every pixel has that many samples, which is the whole of the
        one-to-one path -- it hands in a broadcast of one number, with a zero stride
        to say so. Then the reciprocal is a constant, there is no count outside
        1..255 and no empty pixel, and the three guards that a varying count needs
        are dead. Asked for explicitly rather than inferred, so that a reader can
        see which of the two it is.
        """
        recip = np.zeros(256, dtype=np.int64)
        recip[1:] = 65536 // np.arange(1, 256)
        cam = np.zeros(sums.shape, dtype=np.int32)
        if scale is not None:
            # one count for the whole picture: the general path below with n = scale and
            # recip[scale], and without the guards that cannot fire. `maximum(m, 0)` makes
            # the m > 0 guard's zero by itself: a value floored at zero already is zero.
            r = np.int64(recip[scale])
            for c in range(3):
                m = ((sums[..., c] * r) >> 12) - self.black16
                v = (np.maximum(m, 0) * np.int64(self.pre[c])) >> 14
                cam[..., c] = np.clip(v, 0, self.clip)
            return cam   # 0..4697 measured; the C has uint16
        for c in range(3):
            nc = n[..., c]
            safe = np.clip(np.where((nc > 0) & (nc < 256), nc, 1), 0, 255)
            m = np.where(nc < 256, (sums[..., c] * recip[safe]) >> 12, 0) - self.black16
            v = np.where(m > 0, (np.maximum(m, 0) * self.pre[c]) >> 14, 0)
            cam[..., c] = np.clip(v, 0, self.clip)
        return cam

    def _linear(self, cam):
        """`expose_lin()`: the camera's own values to the frame's exposed
        scene-linear sRGB, where the film and the scanner's key are measured."""
        lin = np.zeros(cam.shape, dtype=np.int32)   # 0..18690 measured; the C has uint16
        for c in range(3):
            v = (self.mat[c][0] * cam[..., 0] + self.mat[c][1] * cam[..., 1]
                 + self.mat[c][2] * cam[..., 2]) >> 12
            v = np.clip(v, 0, self.clip)
            lin[..., c] = np.minimum((v * self.mul) >> 12, 65535)
        return lin

    def _expose(self, sums, er, orf, ec, oc, bw, bh):
        """The three sizes that take a block of raw samples to a print pixel.

        `bw` is the width of the *canvas* the sums were written into -- 720 for
        the screen print, whose picture sits at `ox0` inside it -- while the
        counts carry the picture's own width, so the canvas is cut to the picture
        here and the picture is what comes back.
        """
        n = np.stack([er * ec, er * oc + orf * ec, orf * oc], axis=2)
        canvas = sums.reshape(bh, bw, 3)
        w = n.shape[1]
        if w != bw:
            canvas = canvas[:, (bw - w) // 2:(bw - w) // 2 + w]
        return self._linear(self._camera(canvas, n))

    # -- 7: the glow ------------------------------------------------------

    def _gather(self, lin):
        """expose_lin's own gathering, then stage_glow's spreading."""
        l = (871 * lin[..., 0] + 2929 * lin[..., 1] + 296 * lin[..., 2]) >> 12
        over = np.maximum(l - self.thr, 0)
        # the cell's mean, as a reshape and a sum of the same 4 x 4 blocks: no loop over the
        # 21,600 cells, and identical integer arithmetic -- the print check is what says so
        blocks = over[:GH * 4, :GW * 4].reshape(GH, 4, GW, 4).sum(axis=(1, 3))
        grid = (blocks >> 4).astype(np.int64)
        # a [1 2 1] pass each way, twice: the edge sample stands in for the one
        # off the grid, which is `x > 0 ? x - 1 : 0` in stage_glow()
        for _ in range(2):
            left = np.concatenate([grid[:, :1], grid[:, :-1]], axis=1)
            right = np.concatenate([grid[:, 1:], grid[:, -1:]], axis=1)
            grid = (left + 2 * grid + right) >> 2
            up = np.concatenate([grid[:1, :], grid[:-1, :]], axis=0)
            down = np.concatenate([grid[1:, :], grid[-1:, :]], axis=0)
            grid = (up + 2 * grid + down) >> 2
        return grid

    # -- 6, 8, 9: the print ----------------------------------------------

    def _finish(self, lin, glow_grow, gx, fx, vig_x, vig_y):
        """finish_pos + finish_lut + finish_grain, `BLOCK_ROWS` rows at a time.

        One row at a time is the same arithmetic and eleven times the numpy call
        overhead -- 5472 rows of a 6D frame is 5472 round trips through a handful
        of calls on a 3648-wide row. Everything here is elementwise, a lookup or
        a shift, and no pixel's value depends on another's, so blocking the rows
        is grouping and nothing else, and the print is the same byte for byte.
        """
        look = self.look
        h, w = lin.shape[0], lin.shape[1]
        rgb = np.zeros((h, w, 3), dtype=np.uint8)

        # the clump and the strength are the print's own
        ref = min(self.frame.geom.crop_w, self.frame.geom.crop_h)
        w_half = (self.frame.geom.crop_w // 2) if not self.frame.geom.portrait \
            else (self.frame.geom.crop_h // 2)
        clump = grain_clump(look, w, ref)
        q3, q2, q1, q0 = grain_taps(clump)
        # the push's own two: the toe as a table of the print's levels, and the grain's rise. With
        # no push both are the identity and the print is what it was, byte for byte.
        tone = push_tone(self.push, look.mono)
        at = look.grain if not self.push else look.grain * push_grain(self.push)
        grain = grain_strength(at, w, w_half, q3, q2, q1, q0)
        nf = 1 if look.mono else 4
        vx = 3 if q0 else 2 if q1 else 1 if q2 else 0
        hal = np.array(self.hal)[None, None, :]

        # Everything below is int32, which is mfilm's own width for it. That is a fact about the
        # taps and not a hope: `grain_row` in fos_dev.c is `int h = q3 * w[x & 7]` and the comment
        # there is "the 8 bits off each keeps the products in 32", and the row about the pixel is
        # `int v` and `int k[4]`. So the bound is arithmetic. A draw runs -32768..32767, so the
        # first row is at most (q3 + 2 (q2 + q1 + q0)) * 32768, the second the same factor again off
        # the first's eighth, and the luma mix 887 + 512 of the second's. These are those, and they
        # are asserted because a wrap would be silent and would move the print by a little.
        _t = q3 + 2 * (q2 + q1 + q0)
        assert _t * 32768 < 2 ** 31, "the grain's first row can leave int32"
        assert _t * (_t * 32768 >> 8) < 2 ** 31, "the grain's row blend can leave int32"
        assert (_t * (_t * 32768 >> 8) >> 8) * (887 + 512) < 2 ** 31, "the shared draw can leave int32"

        draws = None
        if grain:
            xs = np.arange(-vx, w + vx, dtype=np.int64)
            draws = [draw(self.seed, xs[None, :], np.arange(-vx, h + vx, dtype=np.int64)[:, None], f)
                     for f in range(nf)]
            # taken once for the frame and reused for every block, because everything the grain
            # does is read-once arithmetic on values that are wanted for a moment: k is one draw's
            # two passes done, rb the window of row-blended draws under it, and the rest are the
            # steps of the mix and of the luma. Blocks are cut from these, never allocated, so
            # the cost of a pass is the pass and not the array it used to leave behind.
            k_buf = np.empty((nf, BLOCK_ROWS, w), dtype=np.int32)
            rb_buf = np.empty((BLOCK_ROWS + 2 * vx, w), dtype=np.int32)
            scratch = np.empty((BLOCK_ROWS, w), dtype=np.int32)
            scratch_row = np.empty(w, dtype=np.int32)
            luma = np.empty((BLOCK_ROWS, w), dtype=np.int32)
            work32 = np.empty((BLOCK_ROWS, w), dtype=np.int32)
            work64 = np.empty((BLOCK_ROWS, w), dtype=np.int64)

        for y0 in range(0, h, BLOCK_ROWS):
            y1 = min(y0 + BLOCK_ROWS, h)
            nb = y1 - y0
            vig = 4096 - vig_y[y0:y1, None] - vig_x[None, :]           # (nb, w)
            base = (lin[y0:y1] * vig[:, :, None]) >> 12                # (nb, w, 3)
            if glow_grow is not None:
                edge = glow_grow[y0:y1]
                glow = (edge[:, gx] * (8 - fx) + edge[:, gx + 1] * fx) >> 6
                own = ((871 * lin[y0:y1, :, 0] + 2929 * lin[y0:y1, :, 1]
                        + 296 * lin[y0:y1, :, 2]) >> 12) - self.thr
                glow = np.where(own > 0, np.maximum(glow - own, 0), glow)
                base = base + ((glow[:, :, None] * hal) >> 8)
            out = np.clip(self.table.apply(cin_pos(base)), 0, 255).astype(np.uint8)
            if tone is not None:
                # mfilm's `push_apply`: after the look, before the grain, the same site
                for ch in range(3):
                    out[..., ch] = tone[ch][out[..., ch]]

            if not grain:
                rgb[y0:y1] = out
                continue
            o = out.astype(np.int32)          # mfilm's `int`: 255 * 256 at the widest, in `l`
            lum = luma[:nb, :]
            w32 = work32[:nb, :]
            w64 = work64[:nb, :]
            # `grain_weight(l)`, the luma landing in its own buffer instead of in five of them
            np.multiply(o[..., 0], 54, out=lum)
            np.multiply(o[..., 1], 183, out=w32)
            np.add(lum, w32, out=lum)
            np.multiply(o[..., 2], 19, out=w32)
            np.add(lum, w32, out=lum)
            np.right_shift(lum, 8, out=lum)
            wgt = GRAIN_WEIGHT[lum]            # the same 256 answers, gathered once

            for fi in range(nf):
                # The window of draws this block leans on: print row i takes the rows about it,
                # so the block's rows y0..y1-1 want the draw rows y0..y1-1+2vx.
                win = draws[fi][y0:y1 + 2 * vx]                        # (nb+2vx, w+2vx)
                rb = rb_buf[:win.shape[0], :]
                # the row pass, once for each row of the window -- rather than once for each row
                # of the window that every print row leans on, which is the same row seven times
                for j in range(rb.shape[0]):
                    row = win[j]
                    np.multiply(row[vx:vx + w], q3, out=rb[j])
                    if q2:
                        np.add(row[vx - 1:vx - 1 + w], row[vx + 1:vx + 1 + w], out=scratch_row)
                        np.multiply(scratch_row, q2, out=scratch_row)
                        np.add(rb[j], scratch_row, out=rb[j])
                    if q1:
                        np.add(row[vx - 2:vx - 2 + w], row[vx + 2:vx + 2 + w], out=scratch_row)
                        np.multiply(scratch_row, q1, out=scratch_row)
                        np.add(rb[j], scratch_row, out=rb[j])
                    if q0:
                        np.add(row[vx - 3:vx - 3 + w], row[vx + 3:vx + 3 + w], out=scratch_row)
                        np.multiply(scratch_row, q0, out=scratch_row)
                        np.add(rb[j], scratch_row, out=rb[j])
                    np.right_shift(rb[j], 8, out=rb[j])                # the 8 bits that keep it in 32

                # and the same taps down the rows, on the blended window
                acc = k_buf[fi][:nb, :]
                scr = scratch[:nb, :]
                np.multiply(rb[vx:vx + nb], q3, out=acc)
                if q2:
                    np.add(rb[vx - 1:vx - 1 + nb], rb[vx + 1:vx + 1 + nb], out=scr)
                    np.multiply(scr, q2, out=scr)
                    np.add(acc, scr, out=acc)
                if q1:
                    np.add(rb[vx - 2:vx - 2 + nb], rb[vx + 2:vx + 2 + nb], out=scr)
                    np.multiply(scr, q1, out=scr)
                    np.add(acc, scr, out=acc)
                if q0:
                    np.add(rb[vx - 3:vx - 3 + nb], rb[vx + 3:vx + 3 + nb], out=scr)
                    np.multiply(scr, q0, out=scr)
                    np.add(acc, scr, out=acc)
                np.right_shift(acc, 8, out=acc)                        # the 8 bits again

            for ch in range(3):
                scr = scratch[:nb, :]
                if look.mono:
                    shared = k_buf[0][:nb, :]
                else:
                    # mfilm's `int shared = (k[0] * 887 + k[ch + 1] * 512) >> 10`, and the bound
                    # asserted above is what keeps it inside the 32 bits its own C uses
                    np.multiply(k_buf[0][:nb, :], 887, out=w32)
                    np.multiply(k_buf[ch + 1][:nb, :], 512, out=scr)
                    np.add(w32, scr, out=w32)
                    np.right_shift(w32, 10, out=w32)
                    shared = w32
                # mfilm's own two signed shifts, kept as they are: `(x >> 15) * wgt >> 16`
                # rounds a signed value toward minus infinity, which is a downward bias of
                # about half a level through the mid tones -- and it is what Darkrooms does
                # too. Rounding instead was tried and measured against Darkrooms' own print:
                # it moved the match away from Darkrooms (0.616 -> 0.695) *and* away from
                # mfilm, so the bias is shared and not a difference to close.
                #
                # mfilm's `(long) shared * grain >> 15` -- the one place its C goes wider than
                # int, and so the one place this does. Written as an int64 scalar so numpy widens
                # rather than quietly wrapping the int32 `shared`.
                np.multiply(shared, np.int64(grain), out=w64)
                np.right_shift(w64, 15, out=w64)
                np.multiply(w64, wgt, out=w64)
                np.right_shift(w64, 16, out=w64)
                np.add(o[..., ch], w64, out=w64)
                np.clip(w64, 0, 255, out=w64)
                rgb[y0:y1, :, ch] = w64.astype(np.uint8)
        return rgb

    @staticmethod
    def _filt(win, ys, xs, kern):
        """`kern`, over the sites (`ys`, `xs`) of `win`.

        The window's own edge stands in for what is off it -- `x > 0 ? x - 1 : 0`
        -- which is the rule the glow's own spreading uses, rather than reading
        whatever the sensor has beside the picture: those columns and rows are
        the masked ones the black level is measured from. That edge is already in
        `win`, which arrives padded by two, so a tap is a slice rather than a
        gather and no clamp is needed.
        """
        out = np.zeros((len(ys), len(xs)), dtype=np.float32)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                # a Python float, so that a float32 array times it stays float32: the
                # kernels themselves are float64 as the paper's table is written
                k = float(kern[dy + 2, dx + 2])
                if k == 0:
                    continue
                out += k * _sites(win, ys, xs, dy, dx)
        out /= 8.0
        return out

    def _demosaic(self) -> np.ndarray:
        """The picture area at one to one: red, green and blue at every site.

        Nothing in mfilm interpolates, and its comment says why -- at two by two
        "one of red, two of green, one of blue to a print pixel: nothing to
        interpolate". At one to one a site holds one sample of one colour, and
        the other two come from the sites around it.

        So this is the one choice in the engine that is ours, and it is
        Malvar, He and Cutler's linear filters: the green of a red or blue site
        from a 5 x 5, and the red and blue of the sites that have neither from
        the 5 x 5 that turns on whether the site's row is a red one or a blue
        one. It is the paper's own table, not an approximation of it, and it is
        linear, so it changes the *sampling* and nothing else: the exposure, the
        vignette, the glow, the film's table and the grain that follow are the
        same code at every size.
        """
        g = self.frame.geom
        # padded by two with the window's own edge, which is exactly what the filters'
        # clamp used to do tap by tap: with it, every tap below is a strided slice of this
        # rather than a gather of it, and nothing has to be allocated per tap
        # float32, and exact: the samples are uint16, the coefficients are dyadic, a tap
        # sum is about a million where float32 counts integers exactly to sixteen, and the
        # division below is by 8. The padding is the filters' clamp, as above.
        win = np.pad(self.frame.cfa[g.crop_t:g.crop_t + g.crop_h,
                                    g.crop_l:g.crop_l + g.crop_w],
                     2, mode="edge").astype(np.float32)
        out = np.empty((g.crop_h, g.crop_w, 3), dtype=np.float32)
        # a site's colour is ((y ^ rphase) & 1) + (x & 1): 0 red, 1 green twice
        # over, 2 blue, the way the rest of the engine reads it
        py0 = (g.crop_t ^ g.rphase) & 1
        px0 = g.crop_l & 1
        rows = np.arange(g.crop_h)
        cols = np.arange(g.crop_w)
        for py in (0, 1):
            for px in (0, 1):
                ys = rows[((py - py0) & 1)::2]
                xs = cols[((px - px0) & 1)::2]
                for ch, kern in _DEMOSAIC[py, px].items():
                    if kern is None:
                        val = _sites(win, ys, xs, 0, 0)
                    else:
                        val = self._filt(win, ys, xs, kern)
                    out[np.ix_(ys, xs, [ch])] = val[..., None]
        return out

    def _full_linear(self) -> np.ndarray:
        """The picture area at one to one, through the exposure every other size
        goes through.

        The interpolated values are fractions of a sample, so they go in at 128
        to the sample: `(v * 128) * (65536 // 128) >> 12` is `floor(v * 16)`,
        which is exactly what the block path's own `(sum * (65536 // n)) >> 12`
        gives a whole sum. Nothing else about the stage changes.
        """
        scale = 128
        dem = self._demosaic()
        g = self.frame.geom
        if g.portrait:
            # the print is the sensor turned, so a print row is a raw column. The
            # turn goes on the array rather than on a map because the filters have
            # to see the sensor's own sites; `rflip` is the flip on the raw rows,
            # which are this array's columns once it is transposed.
            dem = dem.transpose(1, 0, 2)
            if g.rflip:
                dem = dem[:, ::-1]
            if g.cflip:
                dem = dem[::-1, :]
            dem = np.ascontiguousarray(dem)
        # int32, not int64: the demosaic's own maximum is 19835 and the values go in at
        # 128 to the sample, so the largest sum is 2.5 million. The reciprocal table
        # `_camera` multiplies by is int64, so that product stays int64 regardless.
        # `dem` is the demosaic's own array and is done with here, so it is the scratch
        # rather than two more 479 MB ones. The floor is kept: values run to -1020 and
        # floor and truncation differ below zero.
        np.multiply(dem, scale, out=dem)
        np.floor(dem, out=dem)
        sums = dem.astype(np.int32)
        return self._linear(self._camera(sums, None, scale))

    def picture(self, size=Size.LARGE) -> np.ndarray:
        """The print, RGB, at one of the four sizes.

        `size` is a `Size`, its name, or its number. Small is the camera's own
        720 x 480 screen print and uses frame.py's mapping (the crop scaled onto
        that canvas) rather than a grid's integer division, so what comes back
        is the picture's own columns inside it; the other three are exactly the
        crop divided by the size's bin, and Full is the crop itself.
        """
        if SIZE_BIN[size_of(size)] == 0:
            # the camera's own screen print has no softening stage at all
            img = self._picture_screen()
        else:
            img = self._apply(self.linear(size))
        return self._stretched(img) if self.stretch else img

    def frame_iso(self) -> float | None:
        """The ISO the frame was shot at -- which is what a profile's curve is read at.

        The *camera's* ISO, not the film's: the profile is a property of the capture."""
        value = self.camera_tags().get(0x8827)
        if not value:
            return None
        v = value[1]
        if isinstance(v, (tuple, list)):
            v = v[0] if v else None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    def _denoise_plan(self, lin) -> tuple | None:
        """(strength, edge, factor, times), or None for no stage at all.

        Nothing here is invented. The strength comes from the photographer's own camera -- a
        `bodies.Profile` says how much noisier this ISO is than that camera's base ISO -- or from
        a tool that has asked for a setting by hand. The gate is measured from *this frame's* own
        luma noise rather than carried in the profile, so it needs no absolute units and cannot
        drift from the picture it is gating.

        A black-and-white stock never takes the stage: its print is grey by construction, there
        is nothing chromatic to clean, and leaving it alone keeps its bytes exactly where they
        were."""
        if self.look.mono:
            return None
        if self.denoise is not None:
            strength, factor, times = self.denoise
        elif self.body is not None:
            plan = self.body.plan(self.frame_iso())
            if plan is None:
                return None
            strength, factor, times = plan
        else:
            return None
        if strength <= 0.0:
            return None
        return strength, noise.EDGE_SIGMAS * noise.luma_band(lin), factor, times

    def linear(self, size=Size.LARGE) -> np.ndarray | None:
        """The exposed linear picture, before any of the stages.

        This is the seam `filmlab.calibrate` measures a camera's own noise on -- the same
        domain the denoise then acts in -- and `picture()` develops whatever it hands back,
        so a measurement and a print are of the same picture by construction.

        None for the screen print: the camera's own 720 x 480 preview is mfilm's arithmetic
        with no stages at all, and it keeps its own path.
        """
        size = size_of(size)
        bin = SIZE_BIN[size]
        if bin == 0:
            return None
        # mfilm's `soft` is in full-res pixels: a print 1/bin of the sensor takes 1/bin of it
        self.soft_px = (SOFTEN_SIGMA if SOFTEN_SIGMA >= 0.0 else self.look.soft / bin)
        if bin == 1:
            return self._full_linear()
        grid = self._grid(bin)
        return self._expose(self._sums(grid), *self._counts(grid), grid[0], grid[1])

    def print_size(self, size=Size.LARGE) -> tuple[int, int]:
        """What `picture()` comes back as, without developing anything."""
        g = self.frame.geom
        bin = SIZE_BIN[size_of(size)]
        w, h = (g.crop_h, g.crop_w) if g.portrait else (g.crop_w, g.crop_h)
        if bin == 0:
            return g.ow, 480
        if bin == 1:
            return w, h
        return w // bin, h // bin

    def _apply(self, lin: np.ndarray) -> np.ndarray:
        """6, 7, 8 and 9 -- the vignette, the glow, the film's table and the
        grain -- on a print of whatever size the exposure left behind."""
        # first the camera's own noise, if the photographer has calibrated it: chroma only,
        # because the grain the film adds is achromatic -- a black-and-white print measures
        # exactly zero on both colour differences -- so chromatic texture in a colour print
        # is the sensor's by construction, and taking it out removes nothing the film makes.
        # The luma is left alone: luma texture is what grain *is*.
        plan = self._denoise_plan(lin)
        if plan is not None:
            lin = noise.denoise_chroma(lin, *plan)

        # and before any of them, the light spreading through the emulsion. The grain is
        # added after this, so the grain itself is untouched.
        lin = soften(lin, self.soft_px)
        bh, bw = lin.shape[0], lin.shape[1]
        vig_x = _vignette(bw)
        vig_y = _vignette(bh)
        gx = fx = None
        grow = None
        if self.glow is not None:
            # the screen print's picture sits at `ox0` in the 720-wide canvas,
            # which is not column 0 on a portrait frame
            g = self.frame.geom
            p = ((np.arange(bw, dtype=np.float64) + 0.5) * (g.ow / bw)
                 + (g.ox0 if g.portrait else 0) - 0.5)
            gx, fx = _glow_pos(p, GW)
            p = (np.arange(bh, dtype=np.float64) + 0.5) * (480.0 / bh) - 0.5
            gy, fy = _glow_pos(p, GH)
            g0 = self.glow[gy]
            g1 = self.glow[np.minimum(gy + 1, GH - 1)]
            grow = g0 * (8 - fy)[:, None] + g1 * fy[:, None]
        return self._finish(lin, grow, gx, fx, vig_x, vig_y)

    def _picture_screen(self) -> np.ndarray:
        """The 720 x 480 print, as `stage_finish` finds it."""
        g = self.frame.geom
        w = g.ow
        # `_expose` cuts the 720-wide canvas down to the picture itself
        lin = self._expose(self.sums_screen, *self.frame._counts(), 720, 480)
        gx = fx = None
        grow = None
        if self.glow is not None:
            gx, fx = _glow_pos(np.arange(720), GW)
            gy, fy = _glow_pos(np.arange(480), GH)
            g0 = self.glow[gy]
            g1 = self.glow[np.minimum(gy + 1, GH - 1)]
            grow = g0 * (8 - fy)[:, None] + g1 * fy[:, None]
            gx, fx = gx[g.ox0:g.ox0 + w], fx[g.ox0:g.ox0 + w]
        return self._finish(lin, grow, gx, fx, _vignette(w), _vignette(480))

    def _levels_of(self, img: np.ndarray) -> tuple[float, float] | None:
        """(black point, gain) from a print's own luminance, or None if it has no spread.

        The black point is the luminance below which `STRETCH_CLIP` of the picture lies; the
        gain takes the bright end of that span to white, capped at `STRETCH_GAIN_MAX` so a
        frame with almost nothing in it cannot be wrung out into noise.
        """
        y = (0.2126 * img[..., 0].astype(np.float64) + 0.7152 * img[..., 1].astype(np.float64)
             + 0.0722 * img[..., 2].astype(np.float64))
        lo, hi = np.percentile(y, [STRETCH_CLIP * 100.0, 100.0 - STRETCH_CLIP * 100.0])
        if hi - lo < 1.0:
            return None
        return float(lo), float(min(255.0 / float(hi - lo), STRETCH_GAIN_MAX))

    def stretch_levels(self) -> tuple[float, float]:
        """The print's black point and gain -- the same numbers at every size.

        Measured on the 720 x 480 screen print, which is the size the scanner's key is
        measured on too: the picture's own histogram decides the levels once, and the
        Large and Full prints are cut by those numbers rather than by their own.
        """
        if self._levels is None:
            self._levels = self._levels_of(self._picture_screen()) or (0.0, 1.0)
        return self._levels

    def _stretched(self, img: np.ndarray) -> np.ndarray:
        """Auto levels: every channel through one straight line, `(v - black) * gain`."""
        if self._levels is None and img.shape[0] == 480:
            self._levels = self._levels_of(img) or (0.0, 1.0)
        lo, gain = self.stretch_levels()
        if lo == 0.0 and gain == 1.0:
            return img
        out = (img.astype(np.float32) - np.float32(lo)) * np.float32(gain)
        return np.clip(out + np.float32(0.5), 0, 255).astype(np.uint8)

    def save_jpeg(self, path, size=Size.LARGE, quality: int = 92):
        """The file mfilm writes: JPEG, quality 92, 4:2:0, sRGB -- with the camera's EXIF.

        A print with no metadata has forgotten when it was taken and with what lens. The tags
        come off the frame itself (``engine/exif.py``), read once per develop rather than once
        per size.
        """
        from PIL import Image

        rgb = self.picture(size)
        block = exif.for_print(self.camera_tags(), self.look.name,
                               rgb.shape[1], rgb.shape[0],
                               key=self.look.key, iso=self.look.iso,
                               push=self.push)
        Image.fromarray(rgb, "RGB").save(path, "JPEG", quality=quality, subsampling=2,
                                         exif=block)
        return rgb

    def camera_tags(self) -> dict:
        """What the camera wrote into this frame: make, model, dates, exposure, lens."""
        if self._exif_tags is None:
            self._exif_tags = exif.read(self.frame.path)
        return self._exif_tags
