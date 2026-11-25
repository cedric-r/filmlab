#!/usr/bin/env python3
"""Every film's colour table, byte for byte against mfilm's own.

mfilm makes 68 `LOOKnn.LUT` with `devtest -T` (`fos_dev_table`: each mixed from
its film's look). This builds ours the same way and compares.

Exact is the standard, and it is achievable because the header carries an
FNV-1a hash over the look's own bytes: one wrong number in a look produces a
different hash, and the payload catches a wrong grid, curve, hue shift, clamp or
rounding. There is no tolerance to hide a mistake in.

Where a byte *does* differ, this does not wave it through. It recomputes that
one grid point in **float64** -- an independent implementation, not the
vectorised float32 one that produced the byte -- and requires the difference to
be a rounding knife-edge where **we** are the exact answer and mfilm's float32
went the other side of it. Anything else fails.

    tools/check-tables.py                     # against verification/tables
    tools/check-tables.py --only portra400    # one film, with the arithmetic shown
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine.look import LUMA, ANGLES, load_stocks          # noqa: E402
from filmlab.engine.table import GRID, fol_bytes                   # noqa: E402

TABLES = ROOT / "verification" / "tables"
#: how near an integer a value has to sit to be a knife-edge rather than a mistake
EDGE = 1e-4


def _wrap(a):
    a = math.fmod(a + math.pi, 2 * math.pi)
    if a < 0:
        a += 2 * math.pi
    return a - math.pi


def _curve(x, slope, pivot, black, white):
    xx = math.log2(max(x, 1e-6) / 0.18) - pivot
    k = 4 * slope / (white - black)
    return black + (white - black) / (1 + math.exp(-k * xx))


def exact_value(look, r, g, b):
    """The model at one grid point, in float64: the numbers mfilm's float32 approximates.

    Deliberately a second implementation. `look.film_color` is vectorised
    float32 and is what builds the table; if this shared it, agreeing with
    itself would prove nothing.
    """
    code = lambda v: (10 ** ((v * 1023 - 685) / 300) - 0.0108) / (1 - 0.0108)   # noqa: E731
    lin = [code(r / (GRID - 1)), code(g / (GRID - 1)), code(b / (GRID - 1))]

    if look.mono:
        v = _curve(sum(lin[c] * look.mono_mix[c] for c in range(3)),
                   look.contrast[0], look.pivot[0], look.black[0], look.white[0])
        return [v, v, v]

    y = sum(LUMA[c] * lin[c] for c in range(3))
    rgb = [_curve(max(y + (lin[c] - y) * look.sat, 0.0),
                  look.contrast[c], look.pivot[c], look.black[c], look.white[c])
           for c in range(3)]
    if not look.hues:
        return rgb

    y = sum(LUMA[c] * rgb[c] for c in range(3))
    cb, cr = (rgb[2] - y) / 1.8556, (rgb[0] - y) / 1.5748
    h, c = math.atan2(cr, cb), math.hypot(cb, cr)
    gate = min(c / 0.04, 1.0)
    dh, cm = 0.0, 1.0
    sigma = 35 * math.pi / 180
    for frm, to, amount, chroma in look.hues:
        hs = float(ANGLES[frm])
        d = _wrap(h - hs) / sigma
        w = math.exp(-0.5 * d * d) * gate
        if frm != to:
            dh += w * amount * _wrap(float(ANGLES[to]) - hs)
        cm *= 1 + w * (chroma - 1)
    h, c = h + dh, c * cm
    cb, cr = c * math.cos(h), c * math.sin(h)
    red = y + 1.5748 * cr
    blue = y + 1.8556 * cb
    green = (y - LUMA[0] * red - LUMA[2] * blue) / LUMA[1]
    return [red, green, blue]


def where(offset: int) -> tuple[int, int, int, int]:
    """A payload offset as (grid index, channel, r, g, b)."""
    i, c = divmod(offset - 8, 3)
    return i, c, i % GRID, (i // GRID) % GRID, i // (GRID * GRID)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tables", default=str(TABLES))
    ap.add_argument("--only", help="a film key")
    args = ap.parse_args(argv)

    tables = Path(args.tables)
    if not tables.is_dir():
        raise SystemExit(f"no oracle at {tables} — run tools/mfilm-reference.py sync")

    everything = load_stocks()
    stocks = [(i, s) for i, s in enumerate(everything)
              if args.only is None or s.key == args.only]
    if not stocks:
        raise SystemExit(f"no film {args.only}")

    failed, edges = 0, 0
    for index, look in stocks:
        want_path = tables / f"LOOK{index:02d}.LUT"
        if not want_path.exists():
            print(f"  MISSING  LOOK{index:02d} ({look.key})")
            failed += 1
            continue
        want = want_path.read_bytes()
        mine = fol_bytes(look)
        if mine == want:
            if args.only:
                print(f"  ok       LOOK{index:02d}  {look.key}  exact, {len(mine)} bytes")
            continue

        differ = [o for o in range(len(want)) if mine[o] != want[o]]
        problems = []
        for off in differ:
            if off < 8:
                problems.append((off, "the header's look hash differs — a wrong number in the look"))
                continue
            i, c, r, g, b = where(off)
            if abs(int(mine[off]) - int(want[off])) > 1:
                problems.append((off, f"differs by {abs(int(mine[off]) - int(want[off]))} levels"))
                continue
            v = exact_value(look, r, g, b)[c] * 255 + 0.5
            if abs(v - round(v)) > EDGE:
                problems.append((off, f"not a knife-edge: the exact value is {v:.6f}"))
                continue
            if int(min(max(v, 0.0), 255.5)) != mine[off]:
                problems.append((off, f"mfilm is the exact one here: {v:.6f} rounds to {int(v)}"))
                continue
            edges += 1
            if args.only:
                print(f"  edge     LOOK{index:02d}  {look.key}  at {off} "
                      f"(r{r} g{g} b{b}, channel {'RGB'[c]}): "
                      f"ours {mine[off]}, mfilm {want[off]}, exact {v:.7f} — ours")

        if problems:
            failed += 1
            print(f"  DIFFERS  LOOK{index:02d}  {look.key}: {len(differ)} bytes, "
                  f"{len(problems)} not explainable")
            for off, why in problems[:3]:
                print(f"             at {off}: {why}")
        elif args.only:
            print(f"  ok       LOOK{index:02d}  {look.key}: {len(differ)} byte(s) on a rounding "
                  f"knife-edge, all of them ours")

    total = len(stocks)
    print(f"\n{total - failed}/{total} tables match mfilm's"
          + (f", {edges} byte(s) of 737152 on a rounding knife-edge where ours is the exact value"
             if edges else ", byte for byte, with nothing to explain")
          + ("" if not failed else f" — {failed} do not"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
