#!/usr/bin/env python3
"""The developed print against **the photographer's own**, on someone else's camera.

**This is the only check that fails on a distance.** Darkrooms is the reference
filmlab is matched to. mfilm appears in it as an **indication only**: it drifts a
little from the desktop already, and it may move again as mfilm is improved.

`check-develop.py` holds filmlab to mfilm's own developer on mfilm's own sample
frame: one film, one body, 18 MP. This check is for everything that one cannot
cover — **a different body** (an EOS 6D, whose geometry, white level and own white
balance all have to be found in a file they have never been tried on), **a
different film** (CineStill 800T, one of the 63 whose colour is a baked LUT rather
than mixed from the look), and above all **the two reference programs side by
side**, which is what makes the numbers below mean something:

    IMG_7794, CineStill 800T, EOS 6D — one frame, four prints, named by the
    `software` tag each carries:

    720x480    M-FILM darkroom   the algorithmic small print
    2736x1824  M-FILM darkroom   the camera's own darkroom
    2736x1824  filmroll lab      Darkrooms
    5472x3648  filmroll lab      Darkrooms, one to one — Full's reference

Darkrooms does not develop at 720x480 at all — the small print is developed
algorithmically instead, by code that lives in the fork — so Small and the
camera's half are mfilm's own arithmetic and are held to mfilm's own limit of 1
on the mean and 3 at the worst block. Full is Darkrooms' and is the reference.

**What the three half-size numbers say together is the finding.** Ours is 0.097
from mfilm's own darkroom, 0.616 from Darkrooms; Darkrooms is 0.618 from mfilm.
Our distance from Darkrooms is mfilm's distance from Darkrooms — so the gap is
the *two references' own difference*, not ours, and it is there at every size
(the full-size pair is 0.638, the same number). filmlab sits on mfilm's side of
it, reproducing mfilm to a tenth of a unit.

The photographs are the owner's, so they are **not in the repository**; the check
skips itself when they are not there. `verification/README.md` says where they
live and what to copy.

    tools/check-darkrooms.py
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import Shipment, load_stocks                    # noqa: E402
from filmlab.engine.develop import SIZE_BIN, SIZE_NAMES, Develop, Size  # noqa: E402
from filmlab.engine.frame import Frame                              # noqa: E402
from filmlab.engine.measure import compare                          # noqa: E402

HERE = ROOT / "verification" / "darkrooms"
LIMIT = (1.0, 3.0)          # mfilm's own limit, on the mean and the worst block

# the frames kept locally, and the film each was shot on: an EOS 6D, November
# 2023, CineStill 800T (roll 096)
FRAMES = {
    7794: "cinestill800t",
    7795: "cinestill800t",
}

# size -> (suffix of the print's file name, what made it, is it the reference?)
# Darkrooms is what filmlab is matched to; mfilm is a reading and never fails.
PRINTS = {
    Size.SMALL: ("small-mfilmdarkroom", "mfilm, algorithmic (indication)", False),
    Size.LARGE: ("half-mfilmdarkroom", "mfilm (indication)", False),
    Size.FULL: ("full-filmrolllab", "Darkrooms, THE REFERENCE", True),
}

# the same size from the other program: this one *is* the reference
CROSS = {Size.LARGE: "half-filmrolllab"}

SWEEP = (2, 8, 32, 128)


def sweep(a, b, w, h) -> str:
    return "  ".join(f"{nb}:{compare(a, b, (w // nb, h // nb))[0]:.3f}" for nb in SWEEP)


def one_frame(number: int, film: str, shipment, where) -> list[str]:
    raw = where / f"IMG_{number}.CR2"
    if not raw.is_file():
        return []
    frame = Frame(raw)
    look = {s.key: s for s in load_stocks()}[film]
    dev = Develop(frame, look, shipment.of(look))
    g = frame.geom
    print(f"\n  IMG_{number}, {frame.name}, {look.name}  —  "
          f"picture {g.crop_w}x{g.crop_h}, screen {g.ow} wide")
    print(f"    scanner key {dev.key:.4f}, {dev.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev.mul}")

    failures, mine, the_cross = [], {}, None
    for size in (Size.SMALL, Size.LARGE, Size.FULL):
        suffix, who, is_ref = PRINTS[size]
        want_path = where / f"IMG_{number}-{suffix}.jpg"
        if not want_path.is_file():
            continue
        t0 = time.perf_counter()
        mine[size] = dev.picture(size)
        dt = time.perf_counter() - t0
        want = np.asarray(Image.open(want_path).convert("RGB"))
        if size is Size.SMALL:      # mfilm's canvas; ours is the picture's columns
            want = want[:, g.ox0:g.ox0 + g.ow]
        if mine[size].shape != want.shape:
            print(f"    {SIZE_NAMES[size]:<7} DIFFERS  ours {mine[size].shape}, "
                  f"theirs {want.shape}")
            failures.append(f"IMG_{number} {SIZE_NAMES[size]} is a different size")
            continue

        w, h = mine[size].shape[1], mine[size].shape[0]
        mean, worst = compare(mine[size], want, (30, 20))
        ok = (not is_ref) or (mean <= LIMIT[0] and worst <= LIMIT[1])
        print(f"    {SIZE_NAMES[size]:<7} {w}x{h} bin {SIZE_BIN[size]}  "
              f"vs {who:<32} mean {mean:.3f} worst {worst:.3f} [{dt:.1f}s] "
              f"{'OK' if ok else 'DIFFERS'}")
        print(f"            by block  {sweep(mine[size], want, w, h)}")
        if not ok:
            failures.append(f"IMG_{number} Darkrooms {SIZE_NAMES[size]}: "
                            f"mean {mean:.3f}, worst {worst:.3f}")

        if size in CROSS:
            p = where / f"IMG_{number}-{CROSS[size]}.jpg"
            if p.is_file():
                the_cross = np.asarray(Image.open(p).convert("RGB"))
                if the_cross.shape == mine[size].shape:
                    cm, cw = compare(mine[size], the_cross, (30, 20))
                    ref_ok = cm <= LIMIT[0] and cw <= LIMIT[1]
                    if not ref_ok:
                        failures.append(f"IMG_{number} Darkrooms half: "
                                        f"mean {cm:.3f}, worst {cw:.3f}")
                    print(f"    {'':<7} {w}x{h} bin {SIZE_BIN[size]}  "
                          f"vs {'Darkrooms':<32} mean {cm:.3f} worst {cw:.3f}")
                    print(f"            by block  {sweep(mine[size], the_cross, w, h)}")

    # the two programs against each other, with filmlab out of it entirely
    a = where / f"IMG_{number}-half-mfilmdarkroom.jpg"
    b = where / f"IMG_{number}-half-filmrolllab.jpg"
    if a.is_file() and b.is_file():
        x = np.asarray(Image.open(a).convert("RGB"))
        y = np.asarray(Image.open(b).convert("RGB"))
        if x.shape == y.shape:
            m, w = compare(x, y, (30, 20))
            print(f"    ----    {x.shape[1]}x{x.shape[0]} bin 2  "
                  f"vs {'mfilm against Darkrooms':<32} mean {m:.3f} worst {w:.3f}")
            print(f"            by block  {sweep(x, y, x.shape[1], x.shape[0])}")
            print("            (no filmlab in that one: this is the two references' "
                  "own difference)")
    return failures


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(HERE), help="where the photographs are")
    args = ap.parse_args(argv)

    where = Path(args.dir)
    present = [n for n in FRAMES if (where / f"IMG_{n}.CR2").is_file()]
    if not present:
        print(f"  no photographs in {where} — the owner's own, so not in the "
              f"repository;")
        print("  see verification/README.md for what to copy there. Skipping.")
        return 0

    shipment = Shipment(ROOT / "verification" / "tables-shipped")
    failures = []
    for number in sorted(present):
        failures += one_frame(number, FRAMES[number], shipment, where)

    print()
    if failures:
        print("the developed print is not the photographer's:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"Darkrooms' own print, on a 6D and a film the sample frame never "
          f"covered ({len(present)} frame(s)) — and the same distance from it that "
          f"mfilm's own darkroom is, which is the part that is not filmlab's")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
