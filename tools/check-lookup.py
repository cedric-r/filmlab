#!/usr/bin/env python3
"""The tetrahedral lookup, against a transliteration of mfilm's own.

`Table.apply` is the one stage that turns a picture into a print, and it is easy
to get subtly wrong in a way no other check would catch: the weights of the six
cases are terse, and a wrong one still returns *a* colour for every input. It
did. The `fr < fb < fg` case gave the fourth corner `fr` where `fos_dev.c` has
`fb`, which broke the weights' sum by `fr - fb` and made every print with blue
darkest too cool.

So this asserts two things, and both of them exactly:

* at the grid points, the lookup returns the table's own value;
* everywhere else, it agrees with a direct transliteration of `lut_apply()`.

    tools/check-lookup.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine.table import GRID, Table, read_fol        # noqa: E402

SHIPPED = ROOT / "verification" / "tables-shipped"
R, G, B = 1, GRID, GRID * GRID
TRIALS = 20000


def c_apply(lut, pr, pg, pb):
    """`lut_apply()`, in entry offsets rather than bytes.

    The C walks a flat byte pointer, so its `o1 = R = 3` is one *entry*: the
    entries are three bytes.
    """
    fr, fg, fb = pr & 255, pg & 255, pb & 255
    base = ((pb >> 8) * GRID + (pg >> 8)) * GRID + (pr >> 8)
    if fr >= fg:
        if fg >= fb:
            o1, o2, w0, w1, w2, w3 = R, R + G, 256 - fr, fr - fg, fg - fb, fb
        elif fr >= fb:
            o1, o2, w0, w1, w2, w3 = R, R + B, 256 - fr, fr - fb, fb - fg, fg
        else:
            o1, o2, w0, w1, w2, w3 = B, R + B, 256 - fb, fb - fr, fr - fg, fg
    else:
        if fb >= fg:
            o1, o2, w0, w1, w2, w3 = B, G + B, 256 - fb, fb - fg, fg - fr, fr
        elif fb >= fr:
            o1, o2, w0, w1, w2, w3 = G, G + B, 256 - fg, fg - fb, fb - fr, fr
        else:
            o1, o2, w0, w1, w2, w3 = G, R + G, 256 - fg, fg - fr, fr - fb, fb
    o3 = R + G + B
    return ((lut[base] * w0 + lut[base + o1] * w1 + lut[base + o2] * w2
             + lut[base + o3] * w3 + 128) >> 8)


def main() -> int:
    paths = sorted(SHIPPED.glob("*.LUT"))
    if not paths:
        print("  no shipped tables — run tools/mfilm-reference.py sync")
        return 1
    table = Table(read_fol(paths[0])[1])
    lut = table.lut

    # a grid position is 0..8191: cin_pos() caps there, and past the last cell a
    # tetrahedron's fourth corner would read off the end of the table
    rng = np.random.default_rng(7)
    pos = rng.integers(0, (GRID - 1) * 256, (TRIALS, 3))
    got = table.apply(pos).astype(np.int32)
    want = np.stack([c_apply(lut, int(p[0]), int(p[1]), int(p[2])) for p in pos])
    same = np.array_equal(got, want)
    worst = int(np.abs(got - want).max())
    print(f"  {'ok      ' if same else 'DIFFERS '} {TRIALS} positions, "
          f"worst {worst} level(s) against the C")

    gr = np.arange(GRID)
    rr, gg, bb = np.meshgrid(gr, gr, gr, indexing="ij")
    at = np.stack([np.minimum(rr.ravel() * 256, 8191),
                   np.minimum(gg.ravel() * 256, 8191),
                   np.minimum(bb.ravel() * 256, 8191)], -1)
    exact = np.array_equal(table.apply(at).astype(np.int32),
                           lut[(bb * GRID * GRID + gg * GRID + rr).ravel()])
    print(f"  {'ok      ' if exact else 'DIFFERS '} the 33^3 grid points return the table")

    if same and exact:
        print("\nthe lookup is mfilm's, and exact")
        return 0
    print("\nthe lookup is not mfilm's")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
