"""A frame, from its RAW to a scene-linear picture: steps 1 to 4.

`pixel_linear()` in `fos_dev.c`, and everything that feeds it — which is most of
what could go wrong. The picture is built on the camera's print grid (720 × 480),
each print pixel the mean of the raw samples that fall in it, three colours
apart by the Bayer phase:

    a sample at raw (y, x) belongs to print pixel (row(y), col(x)) and to colour
    ((y ^ rphase) & 1) + (x & 1)           -- 0 red, 1 green, 2 blue

so a print pixel holds `er*ec` reds, `er*oc + or_*ec` greens and `or_*oc` blues,
counted per row and per column rather than per pixel (the counts only depend on
which raw rows and columns landed there, so the picture is one outer product).

Then, in this order:

1. **black**: the mean of the masked columns to the left of the picture. 2048 if
   the file has none, or if what it has is not believable.
2. **the frame's own white balance**: red/green and blue/green, or the daylight
   that makes the colour matrix's white neutral.
3. **where the frame clips**: the frame's own blown samples, from a histogram of
   the brightest ones two rows in sixteen. A frame's samples stop at a raw value
   that moves with ISO, so this cannot be a constant.
4. **camera colour to linear sRGB**: dcraw's route — `XYZ_CAM * RGB_XYZ`, each row
   normalised then inverted.

The white level *is* a constant, one per camera, and it is only a scale.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import raw as rawmod

PRINT_W, PRINT_H = 720, 480
NMAX = 256                      # the most samples one print pixel's colour can hold
WBINS = 1024
WPILE = 16
GRID_PRINT = PRINT_W * PRINT_H * 3

RGB_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                    [0.2126729, 0.7151522, 0.0721750],
                    [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)

#: XYZ -> camera, and the white level, per camera -- LibRaw's colordata.cpp and
#: mfilm's per-build constants. mfilm picks these when it is *built* (one binary
#: per camera); we pick them from the model the file names, falling back on the
#: sensor's size, so one filmlab develops any of them.
CAMERAS: dict[str, tuple[tuple, int]] = {
    "EOS 6D": (((7034, -804, -1014), (-4420, 12564, 2058), (-851, 1994, 5758)), 15490),
    "EOS 70D": (((7034, -804, -1014), (-4420, 12564, 2058), (-851, 1994, 5758)), 15303),
    "EOS 5D Mark III": (((6722, -635, -963), (-4287, 12460, 2028), (-908, 2162, 5668)), 15488),
    "EOS 5D Mark II": (((4716, 603, -830), (-7798, 15474, 2480), (-1496, 1937, 6651)), 15600),
    "EOS 7D": (((6844, -996, -856), (-3876, 11761, 2396), (-593, 1772, 6198)), 13584),
    "EOS 50D": (((4920, 616, -593), (-6493, 13964, 2784), (-1774, 3178, 7005)), 15763),
    "EOS 60D": (((6719, -994, -925), (-4408, 12426, 2211), (-887, 2129, 6051)), 12279),
    "EOS 500D": (((4763, 712, -646), (-6821, 14399, 2640), (-1921, 3276, 6561)), 13433),
    "EOS 550D": (((6941, -1164, -857), (-3825, 11597, 2534), (-416, 1540, 6039)), 15831),
    "EOS 600D": (((6461, -907, -882), (-4300, 12184, 2378), (-819, 1944, 5931)), 13584),
    "EOS 1100D": (((6444, -904, -893), (-4563, 12308, 2535), (-903, 2016, 6728)), 13584),
    "EOS 1300D": (((6939, -1016, -866), (-4428, 12473, 2177), (-1175, 2178, 6162)), 13584),
    "EOS 700D": (((0.6602e4, -0.0841e4, -0.0939e4), (-0.4472e4, 1.2458e4, 0.2247e4),
                  (-0.0975e4, 0.2039e4, 0.6148e4)), 15360),
    "EOS 100D": (((0.6602e4, -0.0841e4, -0.0939e4), (-0.4472e4, 1.2458e4, 0.2247e4),
                  (-0.0975e4, 0.2039e4, 0.6148e4)), 13583),
    "EOS 650D": (((0.6602e4, -0.0841e4, -0.0939e4), (-0.4472e4, 1.2458e4, 0.2247e4),
                  (-0.0975e4, 0.2039e4, 0.6148e4)), 13645),
}
#: the EOS M, 650D, 700D and 100D share a sensor, and mfilm's default build
DEFAULT_CAMERA = "EOS M"
CAMERAS["EOS M"] = (((0.6602e4, -0.0841e4, -0.0939e4), (-0.4472e4, 1.2458e4, 0.2247e4),
                     (-0.0975e4, 0.2039e4, 0.6148e4)), 13600)

#: sensors whose raw rows start on the other colour: `row_phase()` in fos_dev.c
ODD_PHASE = {(5792, 3804), (5344, 3516), (5360, 3516), (4832, 3228)}


def camera_for(model: str, size: tuple[int, int]) -> tuple[str, np.ndarray, int]:
    """(name, XYZ_CAM, WHITE_LEVEL) for the file's model, else by sensor size."""
    name = model.strip()
    if name in CAMERAS:
        pass
    else:
        for known in CAMERAS:
            if known.split(" ", 1)[-1] in name or name.endswith(known):
                name = known
                break
        else:
            name = DEFAULT_CAMERA
    grid, level = CAMERAS[name]
    return name, np.array(grid, dtype=np.float32) / 10000.0, level


@dataclass
class Geometry:
    """Which raw row and column feed which print pixel, and as which colour."""
    crop_l: int
    crop_t: int
    crop_w: int
    crop_h: int
    rphase: int
    portrait: bool
    rflip: bool
    cflip: bool
    ox0: int
    ow: int
    oh: int
    ob_l: int
    ob_r: int
    row_at: np.ndarray          # crop row -> its index along the print's rows
    col_at: np.ndarray          # crop col -> its index along the print's columns
    row_class: np.ndarray       # crop row -> 0 or 1, (y ^ rphase) & 1
    col_odd: np.ndarray         # crop col -> x & 1


class Frame:
    """One RAW, and everything steps 1-4 need from it."""

    def __init__(self, path, samples: np.ndarray | None = None, meta=None):
        if samples is None:
            samples, meta = rawmod.samples(path)
        self.path = Path(path)
        self.cfa = samples
        self.meta = meta
        self.print_w, self.print_h = PRINT_W, PRINT_H
        self.name, self.xyz_cam, self.white_level = camera_for(
            meta.model, (meta.raw_w, meta.raw_h))
        self.geom = self._geometry()
        self.black_sum, self.black_n = self._black()
        self.hist = self._whist()
        self._colour()

    # -- geometry ---------------------------------------------------------

    def _geometry(self) -> Geometry:
        m = self.meta
        # setup_maps(): the picture area and the masked columns, with mfilm's
        # fallbacks -- no usable sensor info, then the EOS M's proportions
        # scaled to this sensor; masked columns that make no sense, then
        # everything left of the picture, stopping twenty columns short of it
        # ("the picture area Canon names starts at 84, but light already
        # reaches column 72").
        crop_l, crop_t, crop_w, crop_h = m.crop_l, m.crop_t, m.crop_w, m.crop_h
        if (crop_l < 0 or crop_l + crop_w > m.raw_w or crop_t + crop_h > m.raw_h
                or crop_w < 64 or crop_h < 64):
            crop_l = m.raw_w * 84 // 5280
            crop_t = m.raw_h * 64 // 3528
            crop_w = m.raw_w - crop_l - m.raw_w * 12 // 5280
            crop_h = m.raw_h - crop_t - m.raw_h * 8 // 3528
            ob_l, ob_r = 0, crop_l - 12
        else:
            ob_l, ob_r = m.ob_l, m.ob_r
        if ob_r - ob_l < 16:
            ob_l, ob_r = 0, crop_l - 1
        if ob_r > crop_l - 20:
            ob_r = crop_l - 20
        portrait = m.portrait
        oh, ow = PRINT_H, (PRINT_H * PRINT_H // PRINT_W if portrait else PRINT_W)
        ox0 = (PRINT_W - ow) // 2
        rlen = ow if portrait else oh
        clen = oh if portrait else ow
        rphase = 1 if (m.raw_w, m.raw_h) in ODD_PHASE else 0
        rflip = m.orient in (6, 3)
        cflip = m.orient in (8, 3)

        rows = np.arange(crop_t, crop_t + crop_h) - crop_t
        row_at = (rows * rlen) // crop_h
        if rflip:
            row_at = rlen - 1 - row_at
        cols = np.arange(crop_l, crop_l + crop_w) - crop_l
        col_at = (cols * clen) // crop_w
        if cflip:
            col_at = clen - 1 - col_at
        row_class = (np.arange(crop_t, crop_t + crop_h) ^ rphase) & 1
        return Geometry(crop_l, crop_t, crop_w, crop_h, rphase, portrait,
                        rflip, cflip, ox0, ow, oh, ob_l, ob_r,
                        row_at.astype(np.int32), col_at.astype(np.int32),
                        row_class.astype(np.int32),
                        (np.arange(crop_l, crop_l + crop_w) & 1).astype(np.int32))

    def _canvas(self, print_row, print_col):
        """The flat index of a print pixel in the 720 × 480 canvas."""
        return print_row * PRINT_W + print_col

    def _mapping(self):
        """(flat print pixel index, colour) for every sample of the crop, as (row_px, col_px)."""
        g = self.geom
        if not g.portrait:
            pr, pc = g.row_at, g.col_at          # rows -> rows, cols -> cols
            row_is_col = False
        else:
            pr, pc = g.col_at, g.ox0 + g.row_at  # cols -> rows, rows -> cols
            row_is_col = True
        return pr, pc, row_is_col

    # -- steps 1 and 3 ----------------------------------------------------

    def _black(self):
        """Step 1: the mean of the masked columns left of the picture."""
        g = self.geom
        lo, hi = g.crop_t, g.crop_t + g.crop_h
        x0, x1 = g.ob_l + 4, g.ob_r - 4
        if x1 < x0:
            return 0, 0
        strip = self.cfa[lo:hi, x0:x1 + 1]
        return int(strip.sum(dtype=np.int64)), int(strip.size)

    def _whist(self) -> np.ndarray:
        """Step 3's counts: the brightest samples, two raw rows in sixteen."""
        g = self.geom
        bits = 14
        wbase = 1 << (bits - 1)
        wshift = bits - 11
        hist = np.zeros(3 * WBINS, dtype=np.int64)
        rows = [i for i in range(g.crop_t, g.crop_t + g.crop_h) if (i & 15) < 2]
        if not rows:
            return hist
        block = self.cfa[rows, g.crop_l:g.crop_l + g.crop_w].astype(np.int32)
        k = block - wbase
        ok = (k >= 0) & ((k >> wshift) < WBINS)
        cls = np.array([(r ^ g.rphase) & 1 for r in rows], dtype=np.int32)[:, None] + g.col_odd[None, :]
        for c in range(3):
            sel = ok & (cls == c)
            if sel.any():
                hist[c * WBINS:(c + 1) * WBINS] += np.bincount(
                    np.clip(k[sel] >> wshift, 0, WBINS - 1), minlength=WBINS)
        return hist

    @staticmethod
    def _pile(h):
        t = WBINS - 1
        while t >= 0 and h[t] < 3:
            t -= 1
        if t < 0:
            return -1, -1
        pile = int(h[max(0, t - 3):t + 1].sum())
        under = int(h[max(0, t - 11):max(0, t - 3)].sum())
        if pile < WPILE or pile < 2 * under:
            return -1, t
        acc, b = 0, t
        while b > t - 3 and b > 0:
            acc += int(h[b])
            if acc * 2 >= pile:
                break
            b -= 1
        return b, t

    def clip_at(self, black: float) -> int:
        """Step 3: where this frame's samples clip, 4096 = the white level."""
        pile, top = -1, -1
        for c in range(3):
            p, t = self._pile(self.hist[c * WBINS:(c + 1) * WBINS])
            if p >= 0 and (pile < 0 or p < pile):
                pile = p
            top = max(top, t)
        bin_ = pile if pile >= 0 else top + 1
        if bin_ < 0:
            return 4096
        wbase, wshift = 1 << 13, 3
        clip = int(((wbase + (bin_ << wshift)) - black) * 4096
                   / (self.white_level - black) + 0.5)
        if pile < 0 and clip < 4096:
            clip = 4096
        return 4096 if (clip < 2048 or clip > 6144) else clip

    # -- steps 2 and 4 ----------------------------------------------------

    def _colour(self):
        """Steps 2 and 4: the balance, the matrix, and the scaled integers.

        `setup_colour()` from here down. All float32, because mfilm's `float` is.
        """
        cam_rgb = (self.xyz_cam @ RGB_XYZ).astype(np.float32)
        sums = cam_rgb.sum(axis=1, dtype=np.float32)
        cam_rgb = (cam_rgb / sums[:, None]).astype(np.float32)
        pre = (np.float32(1.0) / sums).astype(np.float32)

        if self.meta.wb[1]:
            pre = np.array(self.meta.wb, dtype=np.float32)
            self.daylight = False
        else:
            self.daylight = True
        pre = (pre / pre[1]).astype(np.float32)

        black = np.float32(self.black_sum / self.black_n) if self.black_n else np.float32(2048)
        if not (0 <= black <= self.white_level / 2):
            black = np.float32(2048)
        self.black = float(black)
        self.black16 = int(black * np.float32(16) + np.float32(0.5))

        least = min(pre[0], pre[2])
        self.clip = self.clip_at(self.black)
        if least < 1:
            self.clip = int(np.float32(self.clip) * least)

        scale = np.float32(4096) * np.float32(16384) / (
            (np.float32(self.white_level) - black) * np.float32(16))
        self.pre = np.array([int(pre[c] * scale + np.float32(0.5)) for c in range(3)],
                            dtype=np.int64)

        inv = np.linalg.inv(cam_rgb.astype(np.float64)).astype(np.float32)
        self.mat = np.array([[int(inv[c][j] * np.float32(4096)
                                 + (np.float32(-0.5) if inv[c][j] < 0 else np.float32(0.5)))
                              for j in range(3)] for c in range(3)], dtype=np.int64)
        self.mul = np.array([4096, 4096, 4096], dtype=np.int64)

    # -- the picture ------------------------------------------------------

    def _sums(self, chunk=64):
        """The samples summed into the print grid, three colours a pixel."""
        g = self.geom
        # int32, not int64: a sample is at most the white level and there are at most 128
        # of them to a pixel, so a sum cannot approach 2^31 -- mfilm's C keeps the same
        # quantity in uint32 for the same reason.
        sums = np.zeros(PRINT_W * PRINT_H * 3, dtype=np.int32)
        pr, pc, row_is_col = self._mapping()
        crop = self.cfa[g.crop_t:g.crop_t + g.crop_h, g.crop_l:g.crop_l + g.crop_w]
        for start in range(0, g.crop_h, chunk):
            stop = min(start + chunk, g.crop_h)
            if not row_is_col:
                flat = self._canvas(pr[start:stop, None], pc[None, :])
            else:
                # a raw row is the print's *column* here and `pc` carries it,
                # already offset to where the picture sits in the canvas, while
                # the raw columns are the print's rows -- so the two broadcast
                # against each other rather than being crossed
                flat = self._canvas(pr[None, :], pc[start:stop, None])
            colour = (g.row_class[start:stop, None] + g.col_odd[None, :])
            idx = (3 * flat + colour).ravel()
            sums += np.bincount(idx, weights=crop[start:stop].ravel().astype(np.float64),
                                minlength=sums.size).astype(np.int32)
        return sums

    def _counts(self):
        """(er, or_) by print row and (ec, oc) by print column."""
        g = self.geom
        if not g.portrait:
            er = np.bincount(g.row_at, weights=(g.row_class == 0), minlength=PRINT_H)
            orf = np.bincount(g.row_at, weights=(g.row_class == 1), minlength=PRINT_H)
            ec = np.bincount(g.col_at, weights=(g.col_odd == 0), minlength=PRINT_W)
            oc = np.bincount(g.col_at, weights=(g.col_odd == 1), minlength=PRINT_W)
            return (er.astype(np.int64).reshape(PRINT_H, 1), orf.astype(np.int64).reshape(PRINT_H, 1),
                    ec.astype(np.int64).reshape(1, PRINT_W), oc.astype(np.int64).reshape(1, PRINT_W))
        # the raw rows are the print's columns, so the even-odd counts of the
        # rows are per *column* (as wide as the picture) and those of the columns
        # are per row (as tall as the canvas)
        er = np.bincount(g.row_at, weights=(g.row_class == 0), minlength=g.ow)
        orf = np.bincount(g.row_at, weights=(g.row_class == 1), minlength=g.ow)
        ec = np.bincount(g.col_at, weights=(g.col_odd == 0), minlength=PRINT_H)
        oc = np.bincount(g.col_at, weights=(g.col_odd == 1), minlength=PRINT_H)
        return (er.astype(np.int64).reshape(1, g.ow), orf.astype(np.int64).reshape(1, g.ow),
                ec.astype(np.int64).reshape(PRINT_H, 1), oc.astype(np.int64).reshape(PRINT_H, 1))

    def linear(self, sums=None) -> np.ndarray:
        """`pixel_linear()`: the picture, scene-linear sRGB, 4096 = 1.0.

        Shape (480, 720, 3), int32 -- exactly what `FOS_DUMP_LIN` writes.
        """
        g = self.geom
        sums = self._sums() if sums is None else sums
        er, orf, ec, oc = self._counts()
        n = [er * ec, er * oc + orf * ec, orf * oc]
        recip = np.zeros(NMAX, dtype=np.int64)
        recip[1:] = 65536 // np.arange(1, NMAX)

        cam = np.zeros((PRINT_H, g.ow, 3), dtype=np.int64)
        # the picture's own columns inside the 720-wide canvas the sums are laid
        # out in: all of it on a landscape frame, `ow` wide at `ox0` otherwise
        canvas = sums.reshape(PRINT_H, PRINT_W, 3)[:, g.ox0:g.ox0 + g.ow]
        for c in range(3):
            nc = n[c]
            safe = np.where((nc > 0) & (nc < NMAX), nc, 1)
            m = np.where(nc < NMAX, ((canvas[..., c] * recip[safe]) >> 12),
                         0) - self.black16
            v = np.where(m > 0, (np.maximum(m, 0).astype(np.int64) * self.pre[c]) >> 14, 0)
            cam[..., c] = np.clip(v, 0, self.clip)

        lin = np.zeros((PRINT_H, g.ow, 3), dtype=np.int64)
        for c in range(3):
            v = ((self.mat[c][0] * cam[..., 0] + self.mat[c][1] * cam[..., 1]
                  + self.mat[c][2] * cam[..., 2]) >> 12)
            v = np.clip(v, 0, self.clip)
            lin[..., c] = np.minimum((v * self.mul[c]) >> 12, 65535)

        if g.ow == PRINT_W:
            return lin
        out = np.zeros((PRINT_H, PRINT_W, 3), dtype=np.int64)
        out[:, g.ox0:g.ox0 + g.ow] = lin
        return out

    def cut(self, sums=None) -> np.ndarray:
        """`pixel_cut()`: where a colour reached the clip, for `FOS_DUMP_CUT`."""
        g = self.geom
        sums = self._sums() if sums is None else sums
        er, orf, ec, oc = self._counts()
        n = [er * ec, er * oc + orf * ec, orf * oc]
        recip = np.zeros(NMAX, dtype=np.int64)
        recip[1:] = 65536 // np.arange(1, NMAX)
        hit = np.zeros((PRINT_H, g.ow), dtype=bool)
        canvas = sums.reshape(PRINT_H, PRINT_W, 3)[:, g.ox0:g.ox0 + g.ow]
        for c in range(3):
            nc = n[c]
            safe = np.where((nc > 0) & (nc < NMAX), nc, 1)
            m = np.where(nc < NMAX, ((canvas[..., c] * recip[safe]) >> 12),
                         0) - self.black16
            hit |= (m > 0) & (((np.maximum(m, 0) * self.pre[c]) >> 14) >= self.clip)
        out = np.zeros((PRINT_H, PRINT_W), dtype=np.uint8)
        if g.ow == PRINT_W:
            out[:] = hit
        else:
            out[:, g.ox0:g.ox0 + g.ow] = hit
        return out

    def scanner(self, sums=None, target: float = 0.11) -> tuple[float, float]:
        """Step 5's measurement: the frame's key, and the EV that brings it to `target`.

        Not applied -- this is what the scanner *would* pick. `exposure()` puts
        the film stock's own offset on top.

        `target` is mfilm's own 0.11 by default, which is the arithmetic this
        engine is checked against byte for byte. `develop.SCAN_KEY_DARKROOMS` is
        0.105, which is what the desktop keys to, and the 4.5 per cent of
        exposure between them is the whole of the difference between mfilm's own
        print of a frame and Darkrooms'. See `develop.SCAN_KEY`.
        """
        lin = self.linear(sums)
        # the picture's own columns: on a portrait frame the canvas carries the
        # picture at `ox0` and what is either side is not the frame -- and as this
        # is a log mean, measuring over the padding reads a frame several stops
        # darker than it is
        g = self.geom
        l = ((871 * lin[..., 0] + 2929 * lin[..., 1] + 296 * lin[..., 2]) >> 12)
        l = l[:, g.ox0:g.ox0 + g.ow][::4, ::4]
        l = np.minimum(l, 4096)
        hist = np.bincount(l.ravel(), minlength=4097)[:4097]
        n = int(hist.sum())
        with np.errstate(divide="ignore"):
            acc = float((hist * np.log(np.arange(4097) / 4096.0 + 1e-4)).sum())
        key = float(np.exp(acc / n)) if n else target
        ev = float(np.log2(target / key))
        return key, min(max(ev, -2.0), 3.5)
