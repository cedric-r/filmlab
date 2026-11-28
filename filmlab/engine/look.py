"""The film's colour, as mfilm models it.

`fos_film_color()` in `fos_dev.c`: a logistic curve in log2 exposure about mid
grey, per channel, after a saturation move about luminance; for a black-and-white
stock, one curve on a channel mix; then the selective hue shifts.

This model is what a film's table is *mixed* from when its colour is its look
rather than a `.cube` — and it is exactly what makes the 68 tables mfilm ships
for the simulator. So it is checkable to the byte, and that is how it is
checked: `tools/check-tables.py` against `verification/tables/`.

Everything is float32 because mfilm works in `float`. Doing this in float64
gives tables that are right almost everywhere, which is worse than useless —
"almost" is the kind of difference that takes a week to find.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import cineon

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

#: red orange yellow green cyan blue magenta -- and the order `hues` indexes into
HUES = ("red", "orange", "yellow", "green", "cyan", "blue", "magenta")
REF = np.array([[1, 0, 0], [1, 0.5, 0], [1, 1, 0], [0, 1, 0],
                [0, 1, 1], [0, 0, 1], [1, 0, 1]], dtype=np.float32)

_PI = np.float32(math.pi)
_TWO_PI = np.float32(2 * math.pi)
# C: const float sigma = 35 * PI_F / 180;  -- a float at every step, so it is
# rounded twice, not once. One ulp here moves one byte of one table.
_SIGMA = np.float32(35) * np.float32(3.14159265) / np.float32(180)

#: how mfilm packs a look, and what its hash runs over
LOOK = struct.Struct("<ii ff 3f3f3f3f i" + "bbxxff" * 4 + "ff 3f ff i 3f")

STOCKS_JSON = Path(__file__).resolve().parent / "stocks.json"


def _tri(v):
    """A 3-vector, padded by repeating the first value -- `tri()` in genfilms.py."""
    v = tuple(v)
    return v + (v[0],) * (3 - len(v))


def _dot(rgb, w):
    w = np.asarray(w, dtype=np.float32)
    return (rgb[..., 0] * w[0] + rgb[..., 1] * w[1] + rgb[..., 2] * w[2]).astype(np.float32)


def _curve(x, slope, pivot, black, white):
    """The characteristic curve: logistic in log2 exposure around mid grey."""
    x = np.asarray(x, dtype=np.float32)
    xx = np.log2(np.maximum(x, np.float32(1e-6)) / np.float32(0.18)) - np.float32(pivot)
    black = np.float32(black)
    white = np.float32(white)
    k = np.float32(4) * np.float32(slope) / (white - black)
    return (black + (white - black) / (np.float32(1) + np.exp(-k * xx))).astype(np.float32)


def _wrap(a):
    a = np.fmod(a + _PI, _TWO_PI)
    a = np.where(a < 0, a + _TWO_PI, a)
    return (a - _PI).astype(np.float32)


def _hue_angles():
    y = _dot(REF, LUMA)
    return np.arctan2(((REF[:, 0] - y) / np.float32(1.5748)).astype(np.float32),
                      ((REF[:, 2] - y) / np.float32(1.8556)).astype(np.float32)).astype(np.float32)


ANGLES = _hue_angles()


def _shift_hues(hues, rgb):
    y = _dot(rgb, LUMA)
    cb = ((rgb[..., 2] - y) / np.float32(1.8556)).astype(np.float32)
    cr = ((rgb[..., 0] - y) / np.float32(1.5748)).astype(np.float32)
    h = np.arctan2(cr, cb).astype(np.float32)
    c = np.sqrt(cb * cb + cr * cr).astype(np.float32)
    gate = np.minimum(c / np.float32(0.04), np.float32(1))
    dh = np.zeros_like(h)
    cm = np.ones_like(h)
    for frm, to, amount, chroma in hues:
        hs = ANGLES[frm]
        d = _wrap(h - hs) / _SIGMA
        w = np.exp(np.float32(-0.5) * d * d) * gate
        if frm != to:
            dh = dh + w * np.float32(amount) * _wrap(ANGLES[to] - hs)
        cm = cm * (np.float32(1) + w * (np.float32(chroma) - np.float32(1)))
    h = h + dh
    c = c * cm
    cb = c * np.cos(h)
    cr = c * np.sin(h)
    out = np.empty_like(rgb)
    out[..., 0] = y + np.float32(1.5748) * cr
    out[..., 2] = y + np.float32(1.8556) * cb
    out[..., 1] = (y - LUMA[0] * out[..., 0] - LUMA[2] * out[..., 2]) / LUMA[1]
    return out


def film_color(look, lin):
    """A film's colour for scene-linear sRGB values (0.18 = mid grey).

    `lin` is `(..., 3)`, float32; the result is display sRGB 0..1, uncut -- the
    caller clips, as the table builder does.
    """
    lin = np.asarray(lin, dtype=np.float32)
    if look.mono:
        v = _curve(_dot(lin, look.mono_mix), look.contrast[0], look.pivot[0],
                   look.black[0], look.white[0])
        return np.stack([v, v, v], axis=-1).astype(np.float32)
    y = _dot(lin, LUMA)
    out = np.empty_like(lin)
    for c in range(3):
        lc = np.maximum(y + (lin[..., c] - y) * np.float32(look.sat), np.float32(0))
        out[..., c] = _curve(lc, look.contrast[c], look.pivot[c], look.black[c], look.white[c])
    if look.hues:
        out = _shift_hues(look.hues, out)
    return out.astype(np.float32)


@dataclass(frozen=True)
class Look:
    """One film's look: the numbers `fos_film_color` reads."""

    key: str
    balance: int = 5500
    slide: int = 0
    ev: float = 0.0
    sat: float = 1.0
    contrast: tuple = (0.0, 0.0, 0.0)
    pivot: tuple = (0.0, 0.0, 0.0)
    black: tuple = (0.0, 0.0, 0.0)
    white: tuple = (1.0, 1.0, 1.0)
    hues: tuple = ()                       # (from, to, amount, chroma), indices into HUES
    halation: float = 0.0
    hal_thr: float = 0.75
    hal_tint: tuple = (1.0, 0.28, 0.06)
    grain: float = 0.0
    grain_size: float = 1.0
    #: optical softness in full-res pixels. mfilm's `films.py` states it per stock and
    #: `filmluts.py` derives it for the rest; the generated C struct has no such field, so it is
    #: deliberately absent from `packed()` -- adding it there would change every look's hash and
    #: no shipped table would match.
    soft: float = field(default=0.0, compare=False, repr=False)
    mono: int = 0
    mono_mix: tuple = (0.0, 0.0, 0.0)
    name: str = field(default="", compare=False)
    brand: str = field(default="", compare=False)
    iso: int = field(default=0, compare=False)
    kind: str = field(default="neg", compare=False)
    group: str = field(default="", compare=False)

    def packed(self) -> bytes:
        """The look as mfilm packs it, byte for byte (`LOOK` in genfilms.py)."""
        args = [self.balance, self.slide, self.ev, self.sat]
        for v in (self.contrast, self.pivot, self.black, self.white):
            args += list(_tri(v))
        args.append(min(len(self.hues), 4))
        hues = list(self.hues[:4]) + [(0, 0, 0.0, 0.0)] * (4 - len(self.hues[:4]))
        for a, b, amount, chroma in hues:
            args += [int(a), int(b), float(amount), float(chroma)]
        args += [self.halation, self.hal_thr]
        args += list(_tri(self.hal_tint))
        args += [self.grain, self.grain_size, self.mono]
        args += list(_tri(self.mono_mix))
        return LOOK.pack(*args)

    def look_hash(self) -> int:
        """FNV-1a over the key and the packed look -- `look_hash()` in fos_dev.c.

        A table is only ours if this matches, so a look that changes cannot
        quietly reuse an old table.
        """
        h = 2166136261 ^ (cineon.GRID * 256 + cineon.LOOK_MODEL)
        for b in self.key.encode("ascii") + self.packed():
            h = ((h ^ b) * 16777619) & 0xFFFFFFFF
        return h


def _hues(raw):
    out = []
    for entry in raw:
        frm, to, amount, chroma = entry
        out.append((HUES.index(frm), HUES.index(to), float(amount), float(chroma)))
    return tuple(out)


def load_stocks(path=None) -> list[Look]:
    """The catalogue, in mfilm's own film order.

    The order is not ours to choose: it is the index in `LOOKnn.LUT`, and the
    built-in eight come first (the order of `builtin[]` in `fos_film.c`), then
    the rest in the order `films.py` inserts them.
    """
    blob = json.loads(Path(path or STOCKS_JSON).read_text(encoding="utf-8"))
    return [Look(key=s["key"],
                 balance=int(s["balance"]), slide=int(s["slide"]),
                 ev=float(s["ev"]), sat=float(s["sat"]),
                 contrast=tuple(s["contrast"]), pivot=tuple(s["pivot"]),
                 black=tuple(s["black"]), white=tuple(s["white"]),
                 hues=_hues(s["hues"]),
                 halation=float(s["halation"]), hal_thr=float(s["hal_thr"]),
                 hal_tint=tuple(s["hal_tint"]),
                 grain=float(s["grain"]), grain_size=float(s["grain_size"]),
                 soft=float(s.get("soft", 0.0)),
                 mono=int(s["mono"]), mono_mix=tuple(s["mono_mix"]),
                 name=s.get("name", ""), brand=s.get("brand", ""),
                 iso=int(s.get("iso", 0)), kind=s.get("kind", "neg"),
                 group=s.get("group", ""))
            for s in blob["stocks"]]
