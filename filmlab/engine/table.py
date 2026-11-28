"""The film's colour as a table over Cineon code.

`fos_dev_table()` in `fos_dev.c` mixes one per film, 33³ entries of display sRGB,
indexed by the Cineon code of a scene-linear value. On the card they live in
`ML/DARKROOM/LOOKnn.LUT`:

    "FOL1" + uint32 look-hash (little-endian) + 33³ × 3 bytes of RGB

where the red axis runs fastest -- entry `i` is
`r = i % 33, g = (i / 33) % 33, b = i / 33²`.

Two ways to a table, and mfilm uses both:

* **mixed from the look** (`fos_dev_table`, `devtest -T`) -- the analytic model
  in `look.py`, which is what `verification/tables/` holds and what the port is
  checked against;
* **baked from a `.cube`** (`genfilms.bake`, `gentables.py`) -- the film's real
  colour, sampled through the LUT. Same file format, same header.

A lookup is tetrahedral, at grid positions in 1/256: `cineon.grid_position()`
gives the position, `Table.apply()` the colour.
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from . import cineon
from .look import Look, film_color, load_stocks

GRID = cineon.GRID
NGRID = cineon.NGRID
HEADER = 8
SIZE = HEADER + NGRID * 3
MAGIC = b"FOL1"
_R, _G, _B = 1, GRID, GRID * GRID
_RGB = _R + _G + _B


def grid_inputs() -> np.ndarray:
    """The 33³ grid points, as scene-linear sRGB, float32."""
    i = np.arange(NGRID)
    r = (i % GRID) / (GRID - 1)
    g = ((i // GRID) % GRID) / (GRID - 1)
    b = (i // (GRID * GRID)) / (GRID - 1)
    return cineon.decode(np.stack([r, g, b], -1))


def build_table(look: Look) -> bytes:
    """The table's 33³ × 3 bytes, mixed from the film's look."""
    rgb = film_color(look, grid_inputs())
    v = np.clip(rgb, 0, 1) * np.float32(255) + np.float32(0.5)
    return v.astype(np.uint8).tobytes()


def fol_header(look: Look) -> bytes:
    return MAGIC + struct.pack("<I", look.look_hash())


def fol_bytes(look: Look) -> bytes:
    """The whole file, as the card's `LOOKnn.LUT`."""
    return fol_header(look) + build_table(look)


def read_fol(path) -> tuple[int, bytes]:
    """(look-hash, payload) from a `LOOKnn.LUT`, refusing anything else."""
    blob = Path(path).read_bytes()
    if len(blob) != SIZE or blob[:4] != MAGIC:
        raise ValueError(f"{path}: not a FOL1 table of the right size")
    return struct.unpack("<I", blob[4:8])[0], blob[HEADER:]


def _corners(pr, pg, pb):
    """The four corners of the cell's tetrahedron, and their weights.

    `lut_apply()` in `fos_dev.c`, whose six cases are entered by `fr >= fg`
    and then by which of `fb`, `fr`, `fg` is least. The fourth corner is
    always the one at `R+G+B`.

    The six cases are the three fractions in order: with x >= y >= z the corner at
    `base` carries 256 - x, the one an axis along carries x - y, the one two axes
    along y - z, and the far corner z -- the weights mfilm's six branches produce,
    as differences rather than as eighteen nested where()s. Which axes they are is
    still the case, and it is read off the same comparisons in the same order, so a
    tie falls where mfilm's falls.

    Checked against the branch form over 4,008,200 grid positions -- random,
    all-equal, pairwise-equal, the extremes, and a million and a half forced ties --
    and the interpolated value agrees on every one.
    """
    fr, fg, fb = pr & 255, pg & 255, pb & 255
    x = np.maximum(np.maximum(fr, fg), fb)
    z = np.minimum(np.minimum(fr, fg), fb)
    y = fr + fg + fb - x - z                    # the middle one, without sorting again
    fr_ge_fg, fr_ge_fb, fg_ge_fb = fr >= fg, fr >= fb, fg >= fb
    fr_is_max = fr_ge_fg & fr_ge_fb
    fg_is_max = ~fr_is_max & fg_ge_fb
    o1 = np.where(fr_is_max, _R, np.where(fg_is_max, _G, _B))
    second = np.where(fr_is_max, np.where(fg_ge_fb, _G, _B),
                      np.where(fg_is_max, np.where(fr_ge_fb, _R, _B),
                               np.where(fr_ge_fg, _R, _G)))
    return o1, o1 + second, 256 - x, x - y, y - z, z


class Table:
    """One film's colour table, and the lookup through it."""

    def __init__(self, payload: bytes, look_hash: int | None = None):
        if len(payload) != NGRID * 3:
            raise ValueError("a table is 33^3 x 3 bytes")
        #: the bytes as they came, so a table can be compared or written back
        self.payload = payload
        self.lut = np.frombuffer(payload, dtype=np.uint8).reshape(NGRID, 3).astype(np.int32)
        self.look_hash = look_hash

    @classmethod
    def mixed(cls, look: Look) -> "Table":
        return cls(build_table(look), look.look_hash())

    @classmethod
    def load(cls, path, look: Look | None = None) -> "Table":
        h, payload = read_fol(path)
        if look is not None and h != look.look_hash():
            raise ValueError(f"{path}: the table is for another look")
        return cls(payload, h)

    def apply(self, pos: np.ndarray) -> np.ndarray:
        """The colour at grid positions in 1/256 (0..8191), tetrahedral.

        `pos` is `(..., 3)` of ints; the result is `(..., 3)` of display RGB
        0..255 as float. One rounding, and it is where `lut_apply()` puts it:
        `(sum + 128) >> 8`.
        """
        pos = np.asarray(pos, dtype=np.int32)
        pr, pg, pb = pos[..., 0], pos[..., 1], pos[..., 2]
        base = ((pb >> 8) * GRID + (pg >> 8)) * GRID + (pr >> 8)
        o1, o2, w0, w1, w2, w3 = _corners(pr, pg, pb)
        # the four corners gathered and added up in place: `np.take(..., axis=0)` is
        # `self.lut[base]`, and doing it into two buffers rather than building a fresh
        # array for each of the four gathers, their products and their sums
        acc = np.take(self.lut, base, axis=0)                  # (..., 3), the corner at base
        np.multiply(acc, w0[..., None], out=acc)
        corner = np.take(self.lut, base + o1, axis=0)
        np.multiply(corner, w1[..., None], out=corner)
        np.add(acc, corner, out=acc)
        np.take(self.lut, base + o2, axis=0, out=corner)
        np.multiply(corner, w2[..., None], out=corner)
        np.add(acc, corner, out=acc)
        np.take(self.lut, base + _RGB, axis=0, out=corner)
        np.multiply(corner, w3[..., None], out=corner)
        np.add(acc, corner, out=acc)
        # the one rounding, where `lut_apply()` puts it
        np.add(acc, 128, out=acc)
        np.right_shift(acc, 8, out=acc)
        return acc.astype(np.float32)

#: The 68 tables the card ships, carried inside this package: what the engine develops
#: with when a folder brings no card of its own. They are mfilm's own release asset
#: (`M-Film-0.2.4-tables.zip`), GPL-2.0 like the rest of this, and `Shipment` refuses any
#: whose film look hash does not match.
SHIPPED = Path(__file__).resolve().parent.parent / "tables"


def shipped_or_none() -> Path | None:
    """The shipped tables, if this installation carries them."""
    return SHIPPED if SHIPPED.is_dir() and any(SHIPPED.glob("*.LUT")) else None


#: The stocks Darkrooms develops from the plausible look rather than a `.cube`, so filmlab does
#: too. Portra 400 is the one measured case: its baked table reads 4.685 dE2000 against Darkrooms'
#: own print of IMG_7935 and the table mixed from its look reads 0.612, with the same per-stock
#: softness and exposure on both sides. Four of the five stocks that can be checked keep their
#: bake (Neopan 1600 0.997 against 3.714, T-MAX P3200 0.909 against 4.572), so this is the stock
#: where the two references disagree rather than a fault in the bake.
#:
#: The price, paid deliberately: mfilm ships the baked table, so a Portra print no longer matches
#: mfilm's own byte for byte. That is the mfilm identity given up on one stock, for the reference
#: Cedric chose.
MIXED_FROM_LOOK = frozenset({"portra400"})


class Shipment:
    """The tables as the card ships them: `LOOKnn.LUT`, by film key.

    These are **not** the look-mixed ones. 63 of the 68 films take their colour
    from a `.cube` baked into the table, and that is the colour the camera uses
    and, for all but the stocks in MIXED_FROM_LOOK, what Darkrooms uses too.
    So this is the set the engine develops with when it is there.

    Every table is checked against its film's look hash on the way in, so a
    table from another build is refused rather than quietly used for a picture.
    """

    def __init__(self, directory, stocks=None):
        self.dir = Path(directory)
        self.by_key: dict[str, Table] = {}
        self.missing: list[str] = []
        for i, look in enumerate(stocks if stocks is not None else load_stocks()):
            path = self.dir / f"LOOK{i:02d}.LUT"
            if path.is_file():
                self.by_key[look.key] = Table.load(path, look)
            else:
                self.missing.append(look.key)

    def __len__(self) -> int:
        return len(self.by_key)

    def __contains__(self, key: str) -> bool:
        return key in self.by_key

    def of(self, look: Look) -> Table:
        """The film's table: the card's if we have it, else mixed from its look.

        Mixing is not an invention -- it is what the camera does the first time
        it sees a film whose table is not on the card.

        Unless the stock is one Darkrooms develops from its look rather than a `.cube`, in which
        case we do the same, because Darkrooms is the reference. See MIXED_FROM_LOOK.
        """
        if look.key in MIXED_FROM_LOOK:
            return Table.mixed(look)
        table = self.by_key.get(look.key)
        return table if table is not None else Table.mixed(look)
