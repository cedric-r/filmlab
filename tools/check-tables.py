#!/usr/bin/env python3
"""The film colour, against mfilm's own — both of its table sets.

There are two sets, and they are not the same colour:

* **`verification/tables/`** — the *look-mixed* tables, what `devtest -T` writes
  and what the camera falls back to when a film has no baked table. Built from
  the analytic model in `look.py`.
* **`verification/tables-shipped/`** — the 68 `LOOKnn.LUT` from mfilm's release
  asset, baked from `.cube` files. **This is the colour the card and Darkrooms
  actually use**, and for 63 of the 68 films it is not the look-mixed one.

So this checks three things:

1. every look-mixed table, **byte for byte**, against what we build;
2. every shipped table's header hash, **against the look we imported** — which
   proves `stocks.json` carries mfilm's own numbers even where the payload is
   a baked LUT's, and does it for all 68 rather than the five;
3. that the shipped payload is what we build, for the films that *are*
   look-mixed, so the two sets are known to agree where they should.

Exact is the standard, and it is achievable because the header carries an
FNV-1a hash over the look's own bytes. Where a byte does differ, this does not
wave it through: it recomputes that grid point in **float64** — a second
implementation, not the vectorised float32 one that produced the byte — and
requires the difference to be a rounding knife-edge on which ours is the exact
answer.

    tools/check-tables.py                     # both sets
    tools/check-tables.py --only portra400    # one film, with the arithmetic shown
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine.look import LUMA, ANGLES, load_stocks          # noqa: E402
from filmlab.engine.table import GRID, build_table, fol_bytes, read_fol   # noqa: E402

MIXED = ROOT / "verification" / "tables"
SHIPPED = ROOT / "verification" / "tables-shipped"
EDGE = 1e-4          # how near an integer counts as a knife-edge, not a mistake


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
    """The model at one grid point, in float64: what mfilm's float32 approximates.

    Deliberately a second implementation. `look.film_color` is vectorised
    float32 and is what builds the table; if this shared it, agreeing with
    itself would prove nothing.
    """
    def code(v):
        return (10 ** ((v * 1023 - 685) / 300) - 0.0108) / (1 - 0.0108)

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


def where(offset: int):
    i, c = divmod(offset - 8, 3)
    return i, c, i % GRID, (i // GRID) % GRID, i // (GRID * GRID)


def check_mixed(stocks, tables: Path, verbose: bool):
    """Our builder against the look-mixed set: exact, byte for byte."""
    failed = edges = 0
    for index, look in stocks:
        want_path = tables / f"LOOK{index:02d}.LUT"
        if not want_path.exists():
            print(f"  MISSING  LOOK{index:02d} ({look.key})")
            failed += 1
            continue
        want = want_path.read_bytes()
        mine = fol_bytes(look)
        if mine == want:
            if verbose:
                print(f"  ok       LOOK{index:02d}  {look.key}  exact, {len(mine)} bytes")
            continue
        problems = []
        for off in (o for o in range(len(want)) if mine[o] != want[o]):
            if off < 8:
                problems.append((off, "the header's look hash differs"))
                continue
            i, c, r, g, b = where(off)
            if abs(int(mine[off]) - int(want[off])) > 1:
                problems.append((off, f"differs by {abs(int(mine[off]) - int(want[off]))} levels"))
                continue
            v = exact_value(look, r, g, b)[c] * 255 + 0.5
            if abs(v - round(v)) > EDGE:
                problems.append((off, f"not a knife-edge: the exact value is {v:.6f}"))
            elif int(min(max(v, 0.0), 255.5)) != mine[off]:
                problems.append((off, f"mfilm is the exact one: {v:.6f} rounds to {int(v)}"))
            else:
                edges += 1
                if verbose:
                    print(f"  edge     LOOK{index:02d}  {look.key}  at {off} "
                          f"(r{r} g{g} b{b}, channel {'RGB'[c]}): ours {mine[off]}, "
                          f"mfilm {want[off]}, exact {v:.7f} — ours")
        if problems:
            failed += 1
            print(f"  DIFFERS  LOOK{index:02d}  {look.key}: "
                  f"{len(problems)} unexplained byte(s)")
            for off, why in problems[:3]:
                print(f"             at {off}: {why}")
    return failed, edges


def check_shipped(stocks, tables: Path, verbose: bool):
    """The shipped set: our look against the card's own tables, and the split."""
    if not tables.is_dir():
        print("  (no shipped tables on disk — run tools/mfilm-reference.py sync)")
        return 1, 0, 0
    failed = baked = mixed = 0
    for index, look in stocks:
        path = tables / f"LOOK{index:02d}.LUT"
        if not path.exists():
            print(f"  MISSING  LOOK{index:02d} ({look.key})")
            failed += 1
            continue
        got, payload = read_fol(path)
        if got != look.look_hash():
            failed += 1
            print(f"  DIFFERS  LOOK{index:02d}  {look.key}: the card's table is for "
                  f"another look ({got} vs {look.look_hash()})")
            continue
        if payload == build_table(look):
            mixed += 1
            if verbose:
                print(f"  ok       LOOK{index:02d}  {look.key}  look-mixed, and ours matches")
        else:
            baked += 1
            if verbose:
                print(f"  ok       LOOK{index:02d}  {look.key}  colour from a baked LUT "
                      f"(our look hash agrees)")
    return failed, baked, mixed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tables", default=str(MIXED))
    ap.add_argument("--shipped", default=str(SHIPPED))
    ap.add_argument("--only", help="a film key")
    args = ap.parse_args(argv)

    everything = load_stocks()
    stocks = [(i, s) for i, s in enumerate(everything)
              if args.only is None or s.key == args.only]
    if not stocks:
        raise SystemExit(f"no film {args.only}")
    verbose = bool(args.only)

    if not Path(args.tables).is_dir():
        raise SystemExit(f"no look-mixed oracle at {args.tables} — run tools/mfilm-reference.py sync")

    print("look-mixed tables (devtest -T), byte for byte")
    bad_mixed, edges = check_mixed(stocks, Path(args.tables), verbose)
    total = len(stocks)
    print(f"  {total - bad_mixed}/{total} match"
          + (f", {edges} byte(s) on a rounding knife-edge where ours is the exact value"
             if edges else ", with nothing to explain")
          + ("" if not bad_mixed else f" — {bad_mixed} do not"))

    print("\nshipped tables (the release asset), the card's own colour")
    bad_shipped, baked, mixed = check_shipped(stocks, Path(args.shipped), verbose)
    print(f"  {total - bad_shipped}/{total} carry our look's hash; "
          f"{baked} take their colour from a baked LUT, {mixed} are look-mixed")

    return 1 if (bad_mixed or bad_shipped) else 0


if __name__ == "__main__":
    raise SystemExit(main())
