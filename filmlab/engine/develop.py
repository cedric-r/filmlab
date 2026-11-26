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
"""

from __future__ import annotations

import enum

import numpy as np

from . import cineon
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


def size_of(what) -> Size:
    """A `Size`, from a `Size`, its name, or its number."""
    if isinstance(what, Size):
        return what
    if isinstance(what, str):
        return Size[what.strip().upper()]
    return Size(what)


GW, GH = 180, 120                       # the halation grid: the print's quarters

#: How many rows of the print `_finish` works at once -- a *cache* size, and one
#: that was measured rather than reasoned about. The guess going in was that the
#: per-row loop was numpy call overhead; it is not (82,000 calls at a couple of
#: microseconds is 0.15s of a Full frame's 11). What the block really sets is how
#: much of itself a pass has to keep in hand, and at Full that is the resource in
#: short supply: 64 rows is 5.6 MB an array, past the cache, and four frames at
#: once pay 40 seconds for it. Four rows is 350 KB and is inside it.
#:
#:   64 rows   172.6s four at a time   186.5s one at a time
#:   16 rows   140.3s
#:    4 rows   131.1s                   180.2s
#:   one row   131.2s                   193.7s
#:
#: All of those print the same bytes, which `tools/check-print.py` holds.
BLOCK_ROWS = 4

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


def cin_pos(lin):
    """The grid position of a linear value (0..65535, 4096 = 1.0)."""
    t = cin_table()
    i = np.where(lin < 4096, lin, np.where(lin > 65535, 4096 + 3840, 4096 + ((lin - 4096) >> 4)))
    return t[np.clip(i, 0, 4096 + 3840)]


def draw(seed, i, j, c):
    """`draw()`: the grain's lattice, one point at a time, as uint32 -- so `i` and
    `j` may be arrays."""
    i = np.asarray(i, dtype=np.int64)
    j = np.asarray(j, dtype=np.int64)
    # 32-bit wraparound is the point of it, so every step is masked
    h = (np.int64(seed) ^ (i * 0x9E3779B1) ^ (j * 0x85EBCA77)
         ^ (np.int64(c) * 0xC2B2AE3D)) & 0xFFFFFFFF
    h = (h ^ (h >> 15)) & 0xFFFFFFFF
    h = (h * 0x2545F491) & 0xFFFFFFFF
    h = (h ^ (h >> 13)) & 0xFFFFFFFF
    h = (h * 0x9E3779B1) & 0xFFFFFFFF
    h = (h ^ (h >> 16)) & 0xFFFFFFFF
    return (h >> 16).astype(np.int32) - 32768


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
                 scan_key: float = SCAN_KEY):
        self.frame = frame
        self.look = look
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
        self.key, self.ev_scanner = frame.scanner(self.sums_screen, self.scan_key)
        k = np.float32(np.exp2(np.float32(self.ev_scanner) + np.float32(look.ev)))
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

    def _camera(self, sums, n):
        """`expose_cam()`: what the frame's own values are at each print pixel.

        `sums` is what the raw samples that fell in the pixel add up to, per
        channel, and `n` how many there were. A block average arrives with four
        or sixteen of them; an interpolated pixel arrives with 128 to the sample
        (`_full_linear`), which is what makes one road serve both.
        """
        recip = np.zeros(256, dtype=np.int64)
        recip[1:] = 65536 // np.arange(1, 256)
        cam = np.zeros(sums.shape, dtype=np.int64)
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
        lin = np.zeros(cam.shape, dtype=np.int64)
        for c in range(3):
            v = (self.mat[c][0] * cam[..., 0] + self.mat[c][1] * cam[..., 1]
                 + self.mat[c][2] * cam[..., 2]) >> 12
            v = np.clip(v, 0, self.clip)
            lin[..., c] = np.minimum((v * self.mul) >> 12, 65535)
        return lin.astype(np.int64)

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
        grid = np.zeros((GH, GW), dtype=np.int64)
        for cy in range(GH):
            for cx in range(GW):
                grid[cy, cx] = over[cy * 4:(cy + 1) * 4, cx * 4:(cx + 1) * 4].sum()
        grid >>= 4                                   # the cell's mean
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
        grain = grain_strength(look.grain, w, w_half, q3, q2, q1, q0)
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

            if not grain:
                rgb[y0:y1] = out
                continue
            o = out.astype(np.int32)          # mfilm's `int`: 255 * 256 at the widest, in `l`
            l = (o[..., 0] * 54 + o[..., 1] * 183 + o[..., 2] * 19) >> 8
            wgt = grain_weight(l)
            k = []
            for fi in range(nf):
                # the tap rows about this block: output row i wants the window
                # [i, i + 2vx], so row r of it is `d[r:r + nb]`
                d = draws[fi][y0:y1 + 2 * vx]                          # (nb+2vx, w+2vx)
                rows = np.zeros((2 * vx + 1, nb, w), dtype=np.int32)
                for r in range(2 * vx + 1):
                    hrow = q3 * d[r:r + nb][:, vx:vx + w]
                    if q2:
                        hrow = hrow + q2 * (d[r:r + nb][:, vx - 1:vx - 1 + w]
                                            + d[r:r + nb][:, vx + 1:vx + 1 + w])
                    if q1:
                        hrow = hrow + q1 * (d[r:r + nb][:, vx - 2:vx - 2 + w]
                                            + d[r:r + nb][:, vx + 2:vx + 2 + w])
                    if q0:
                        hrow = hrow + q0 * (d[r:r + nb][:, vx - 3:vx - 3 + w]
                                            + d[r:r + nb][:, vx + 3:vx + 3 + w])
                    rows[r] = hrow >> 8
                v = q3 * rows[vx]
                if q2:
                    v = v + q2 * (rows[vx - 1] + rows[vx + 1])
                if q1:
                    v = v + q1 * (rows[vx - 2] + rows[vx + 2])
                if q0:
                    v = v + q0 * (rows[vx - 3] + rows[vx + 3])
                k.append(v >> 8)
            for ch in range(3):
                shared = k[0] if look.mono else (k[0] * 887 + k[ch + 1] * 512) >> 10
                # mfilm's own two signed shifts, kept as they are: `(x >> 15) * wgt >> 16`
                # rounds a signed value toward minus infinity, which is a downward bias of
                # about half a level through the mid tones -- and it is what Darkrooms does
                # too. Rounding instead was tried and measured against Darkrooms' own print:
                # it moved the match away from Darkrooms (0.616 -> 0.695) *and* away from
                # mfilm, so the bias is shared and not a difference to close.
                # mfilm's `(long) shared * grain >> 15` -- the one place its C goes wider than
                # int, and so the one place this does. Written as an int64 scalar so numpy widens
                # rather than quietly wrapping the int32 `shared`.
                v = o[..., ch] + (((shared * np.int64(grain)) >> 15) * wgt >> 16)
                rgb[y0:y1, :, ch] = np.clip(v, 0, 255).astype(np.uint8)
        return rgb

    @staticmethod
    def _filt(win, ys, xs, kern):
        """`kern`, over the sites (`ys`, `xs`) of `win`.

        The window's own edge stands in for what is off it -- `x > 0 ? x - 1 : 0`
        -- which is the rule the glow's own spreading uses, rather than reading
        whatever the sensor has beside the picture: those columns and rows are
        the masked ones the black level is measured from.
        """
        h, w = win.shape
        out = np.zeros((len(ys), len(xs)), dtype=np.float64)
        for dy in range(-2, 3):
            yy = np.clip(ys + dy, 0, h - 1)
            for dx in range(-2, 3):
                k = kern[dy + 2, dx + 2]
                if k == 0:
                    continue
                out += k * win[np.ix_(yy, np.clip(xs + dx, 0, w - 1))]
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
        win = self.frame.cfa[g.crop_t:g.crop_t + g.crop_h,
                             g.crop_l:g.crop_l + g.crop_w].astype(np.float64)
        out = np.empty((g.crop_h, g.crop_w, 3), dtype=np.float64)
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
                        val = win[np.ix_(ys, xs)]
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
        sums = np.floor(dem * scale).astype(np.int64)
        return self._linear(self._camera(sums, np.broadcast_to(np.int64(scale), sums.shape)))

    def picture(self, size=Size.LARGE) -> np.ndarray:
        """The print, RGB, at one of the four sizes.

        `size` is a `Size`, its name, or its number. Small is the camera's own
        720 x 480 screen print and uses frame.py's mapping (the crop scaled onto
        that canvas) rather than a grid's integer division, so what comes back
        is the picture's own columns inside it; the other three are exactly the
        crop divided by the size's bin, and Full is the crop itself.
        """
        size = size_of(size)
        bin = SIZE_BIN[size]
        if bin == 0:
            return self._picture_screen()
        if bin == 1:
            lin = self._full_linear()
        else:
            grid = self._grid(bin)
            lin = self._expose(self._sums(grid), *self._counts(grid), grid[0], grid[1])
        return self._apply(lin)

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

    def save_jpeg(self, path, size=Size.LARGE, quality: int = 92):
        """The file mfilm writes: JPEG, quality 92, 4:2:0, sRGB."""
        from PIL import Image
        rgb = self.picture(size)
        Image.fromarray(rgb, "RGB").save(path, "JPEG", quality=quality, subsampling=2)
        return rgb
