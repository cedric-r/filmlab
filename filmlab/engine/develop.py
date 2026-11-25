"""The develop: from the frame's linear picture to a print.

Steps 5 to 9 of mfilm's pipeline, as `fos_dev.c` does them, plus the file.

    5  the scanner's exposure -- the frame is keyed so its average lands at 0.11,
       and the film stock's own offset is added on top
    6  the vignette -- 1 - 0.06x^2 - 0.06y^2 across the print
    7  halation -- the highlights' glow, gathered on a quarter-size grid from the
       *screen* print and spread two [1 2 1] passes each way
    8  the film's colour table, tetrahedral
    9  grain -- a draw at every print pixel, spread into clumps by the stock's
       `grain_size`, added strongest in the mid tones

The print's size is the one thing that varies. mfilm's camera can only draw
**Large** (its pixels two by two, 2592x1728 on an 18 MP frame) or Medium (three
by three); the exposure and the glow are always measured at 720x480 and then
applied to the bigger grid, which is why the size costs nothing but the
arithmetic of the enlargement. `Develop.picture(level)` takes the level directly:
2 is Large, 3 is Medium.

**Level 1 -- every pixel of the RAW -- is not this pipeline**, and that is worth
knowing. At two by two a print pixel holds one red, two greens and a blue, which
is what the whole design assumes ("nothing to interpolate"); at one to one it
holds *one* sample, one colour, and the other two channels are empty. mfilm
stops at 2 for that reason. A full-size develop needs a demosaic in front of
these stages -- a change to the sampling, not to the developing.
"""

from __future__ import annotations

import numpy as np

from . import cineon
from .look import Look, film_color
from .table import Table

GW, GH = 180, 120                       # the halation grid: the print's quarters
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

    def __init__(self, frame, look: Look, table: Table | None = None, seed_frame: int = 1):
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
        self.key, self.ev_scanner = frame.scanner(self.sums_screen)
        k = np.float32(np.exp2(np.float32(self.ev_scanner) + np.float32(look.ev)))
        self.mul = int(k * np.float32(4096) + np.float32(0.5))
        self.thr = int(np.float32(look.hal_thr) * np.float32(4096))
        self.hal = [int(np.float32(look.halation) * np.float32(look.hal_tint[c]) * np.float32(256))
                    for c in range(3)] if look.halation > 0 else [0, 0, 0]

        # the screen print is frame.py's mapping (the crop scaled to 720x480);
        # the big print is a different mapping again (raw rows divided by the
        # level), so the two cannot share a helper
        self._lin_screen = self._expose(self.sums_screen, *self.frame._counts(),
                                        720, 480)
        self.glow = self._gather(self._lin_screen) if look.halation > 0 else None

    # -- the sampling -----------------------------------------------------

    def _grid(self, level: int):
        """The row and column maps at an enlargement: each print pixel takes a
        block of `level` x `level` raw samples, which is mfilm's `a / f`."""
        g = self.frame.geom
        m = self.frame.meta
        if g.portrait:
            raise NotImplementedError("portrait frames: the big print's geometry is not ported yet")
        bw = g.crop_w // level
        bh = g.crop_h // level
        rows = np.arange(g.crop_t, g.crop_t + g.crop_h) - g.crop_t
        row_ok = rows < bh * level
        row_at = np.where(row_ok, rows // level, -1)
        if g.rflip:
            row_at = np.where(row_ok, bh - 1 - row_at, -1)
        cols = np.arange(g.crop_l, g.crop_l + g.crop_w) - g.crop_l
        col_ok = cols < bw * level
        col_at = np.where(col_ok, cols // level, -1)
        if g.cflip:
            col_at = np.where(col_ok, bw - 1 - col_at, -1)
        row_class = (np.arange(g.crop_t, g.crop_t + g.crop_h) ^ g.rphase) & 1
        col_odd = np.arange(g.crop_l, g.crop_l + g.crop_w) & 1
        return (bw, bh, row_ok, row_at, rows, row_class, col_ok, col_at, cols, col_odd)

    def _counts(self, grid):
        bw, bh, row_ok, row_at, _, row_class, col_ok, col_at, _, col_odd = grid
        er = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 0), minlength=bh)[:bh]
        orf = np.bincount(row_at[row_ok], weights=(row_class[row_ok] == 1), minlength=bh)[:bh]
        ec = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 0), minlength=bw)[:bw]
        oc = np.bincount(col_at[col_ok], weights=(col_odd[col_ok] == 1), minlength=bw)[:bw]
        return (er.astype(np.int64).reshape(bh, 1), orf.astype(np.int64).reshape(bh, 1),
                ec.astype(np.int64).reshape(1, bw), oc.astype(np.int64).reshape(1, bw))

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
            idx = (3 * (ra[:, None] * bw + col_at[None, :])
                   + ((np.arange(g.crop_t + start, g.crop_t + stop) ^ g.rphase)[:, None] & 1)
                   + col_odd[None, :])
            flat += np.bincount(idx[block_ok], weights=crop[start:stop][block_ok].astype(np.float64),
                                minlength=flat.size).astype(np.int64)
        return flat

    # -- 5: the exposure --------------------------------------------------

    def _expose(self, sums, er, orf, ec, oc, bw, bh):
        n = [er * ec, er * oc + orf * ec, orf * oc]
        recip = np.zeros(256, dtype=np.int64)
        recip[1:] = 65536 // np.arange(1, 256)
        s = sums.reshape(bh, bw, 3)
        cam = np.zeros((bh, bw, 3), dtype=np.int64)
        for c in range(3):
            nc = n[c]
            safe = np.clip(np.where((nc > 0) & (nc < 256), nc, 1), 0, 255)
            m = np.where(nc < 256, (s[..., c] * recip[safe]) >> 12, 0) - self.black16
            v = np.where(m > 0, (np.maximum(m, 0) * self.pre[c]) >> 14, 0)
            cam[..., c] = np.clip(v, 0, self.clip)
        lin = np.zeros((bh, bw, 3), dtype=np.int64)
        for c in range(3):
            v = (self.mat[c][0] * cam[..., 0] + self.mat[c][1] * cam[..., 1]
                 + self.mat[c][2] * cam[..., 2]) >> 12
            v = np.clip(v, 0, self.clip)
            lin[..., c] = np.minimum((v * self.mul) >> 12, 65535)
        return lin.astype(np.int64)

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
        """finish_pos + finish_lut + finish_grain, over a whole row at a time."""
        look = self.look
        h, w = lin.shape[0], lin.shape[1]
        rgb = np.zeros((h, w, 3), dtype=np.uint8)
        pos = np.zeros((w, 3), dtype=np.int32)

        # the clump and the strength are the print's own
        ref = min(self.frame.geom.crop_w, self.frame.geom.crop_h)
        w_half = (self.frame.geom.crop_w // 2) if not self.frame.geom.portrait \
            else (self.frame.geom.crop_h // 2)
        clump = grain_clump(look, w, ref)
        q3, q2, q1, q0 = grain_taps(clump)
        grain = grain_strength(look.grain, w, w_half, q3, q2, q1, q0)
        nf = 1 if look.mono else 4
        vx = 3 if q0 else 2 if q1 else 1 if q2 else 0

        draws = None
        if grain:
            xs = np.arange(-vx, w + vx, dtype=np.int64)
            draws = [draw(self.seed, xs[None, :], np.arange(-vx, h + vx, dtype=np.int64)[:, None], f)
                     for f in range(nf)]

        for y in range(h):
            vig = 4096 - int(vig_y[y]) - vig_x                 # (w,)
            base = (lin[y] * vig[:, None]) >> 12
            if glow_grow is not None:
                a, f = gx, fx
                glow = (glow_grow[y][a] * (8 - f) + glow_grow[y][a + 1] * f) >> 6
                own = ((871 * lin[y, :, 0] + 2929 * lin[y, :, 1] + 296 * lin[y, :, 2]) >> 12) - self.thr
                glow = np.where(own > 0, np.maximum(glow - own, 0), glow)
                base = base + (((glow[:, None] * np.array(self.hal)[None, :]) >> 8))
            pos[:] = cin_pos(base)
            rgb[y] = np.clip(self.table.apply(pos), 0, 255).astype(np.uint8)

            if not grain:
                continue
            o = rgb[y].astype(np.int64)
            l = (o[:, 0] * 54 + o[:, 1] * 183 + o[:, 2] * 19) >> 8
            wgt = grain_weight(l)
            k = []
            for fi in range(nf):
                d = draws[fi][y:y + 2 * vx + 1]                       # (2vx+1, w+2vx)
                rows = np.zeros((2 * vx + 1, w), dtype=np.int64)
                for r in range(2 * vx + 1):
                    hrow = q3 * d[r][vx:vx + w]
                    if q2:
                        hrow = hrow + q2 * (d[r][vx - 1:vx - 1 + w] + d[r][vx + 1:vx + 1 + w])
                    if q1:
                        hrow = hrow + q1 * (d[r][vx - 2:vx - 2 + w] + d[r][vx + 2:vx + 2 + w])
                    if q0:
                        hrow = hrow + q0 * (d[r][vx - 3:vx - 3 + w] + d[r][vx + 3:vx + 3 + w])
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
                v = o[:, ch] + (((shared * grain) >> 15) * wgt >> 16)
                rgb[y, :, ch] = np.clip(v, 0, 255).astype(np.uint8)
        return rgb

    def picture(self, level: int = 2) -> np.ndarray:
        """The print, RGB, `level` raw samples to a print pixel each way.

        `level=0` is the camera's own 720 x 480 screen print, which uses
        frame.py's mapping (the crop scaled to the print) rather than a big
        grid's integer division.
        """
        if level == 0:
            return self._picture_screen()
        grid = self._grid(level)
        bw, bh = grid[0], grid[1]
        sums = self._sums(grid)
        lin = self._expose(sums, *self._counts(grid), bw, bh)

        vig_x = _vignette(bw)
        vig_y = _vignette(bh)
        gx = fx = None
        grow = None
        if self.glow is not None:
            p = (np.arange(bw, dtype=np.float64) + 0.5) * (720.0 / bw) - 0.5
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
        lin = self._expose(self.sums_screen, *self.frame._counts(), 720, 480)
        lin = lin[:, g.ox0:g.ox0 + w]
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

    def save_jpeg(self, path, level: int = 2, quality: int = 92):
        """The file mfilm writes: JPEG, quality 92, 4:2:0, sRGB."""
        from PIL import Image
        rgb = self.picture(level)
        Image.fromarray(rgb, "RGB").save(path, "JPEG", quality=quality, subsampling=2)
        return rgb
