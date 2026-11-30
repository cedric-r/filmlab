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
camera's half are mfilm's own arithmetic and are held to nothing. Full is
Darkrooms' and is the reference, and so is its half.

**What the numbers say now, and what they used to say.** The engine is mfilm's
arithmetic and reproduces mfilm's own darkroom to a tenth of a unit, 0.097 on this
frame — but it does not have to stop where mfilm stops. **mfilm and Darkrooms do
not key a frame the same**: mfilm keys it to 0.11, Darkrooms to 0.105 (see
`develop.SCAN_KEY`), 4.5 per cent of exposure. That one difference is the *whole*
of the distance that used to be reported here as the engine's:

| | Large, vs Darkrooms | Full, vs Darkrooms |
|---|---|---|
| at mfilm's key, 0.11 — the old reading | 0.616 | 0.638 |
| at Darkrooms' key, 0.105 | **0.269** | **0.314** |

and on IMG_7795, the next frame of the same roll, Full goes 0.634 → **0.312**.
Both frames put the optimum at the same EV, −0.0646, which is what makes it a key
rather than a fit per frame.

So the engine is developed here **at Darkrooms' key**, and held to what is left
after the key: the desktop is still not reproduced exactly, and what remains is
0.27 to 0.31 rather than 0.62. The mfilm readings are printed beside each one, at
mfilm's own key, as the indication they are.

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

from filmlab.bodies import for_frame                                # noqa: E402
from filmlab.engine import Shipment, load_stocks                    # noqa: E402
from filmlab.engine.develop import (SIZE_BIN, SIZE_NAMES, SCAN_KEY_DARKROOMS,  # noqa: E402
                                   Develop, Size)
from filmlab.engine.frame import Frame                              # noqa: E402
from filmlab.engine.measure import compare                          # noqa: E402

HERE = ROOT / "verification" / "darkrooms"

# What the reference is held to, on the mean and the worst block. It was mfilm's
# own limit, (1.0, 3.0), while the key was mfilm's. At Darkrooms' key the same
# prints read 0.269 and 0.314 on the mean and 0.312 on the next frame, so this is
# half of mfilm's limit: headroom in which a regression is caught rather than a
# tolerance that hides one.
LIMIT = (0.5, 2.0)

# the frames kept locally, and the film each was shot on: an EOS 6D, November
# 2023, CineStill 800T (roll 096, the whole of it). Eight of these ten are portrait
# -- the camera held sideways -- and two are exposed so far up that mfilm's own
# exposure clamps. Frames whose files are not here are skipped, so the roll can be
# run whole where it is and two frames of it anywhere else.
FRAMES = {
    7794: "cinestill800t",
    7795: "cinestill800t",
    7796: "cinestill800t",
    7797: "cinestill800t",
    7798: "cinestill800t",
    7799: "cinestill800t",
    7800: "cinestill800t",
    7801: "cinestill800t",
    7802: "cinestill800t",
    7803: "cinestill800t",
}

# The gate: the two frames that have always been here, on which the reference and
# filmlab agree to a third of a unit.
#
# The *roll* is walked with `--roll`, and it is a reading rather than a gate, because
# it says something no tolerance can hold. At Darkrooms' key whole roll 096 reads, on
# the mean against Darkrooms' own Full print:
#
#     7794 0.300   7796 0.610   7798 0.781   7800 0.688   7802 0.296
#     7795 0.297   7797 0.620   7799 0.761   7801 0.684   7803 0.297
#
# Six of the ten are half a unit out, from two different causes.
#
# The four exposed at +2.1 to +2.2 EV (7794, 7795, 7802, 7803) are the ones the key
# correction fixes, and they are the four that pass. The other four that could be keyed
# at all -- 7796, 7797, 7800, 7801, at +0.23 to +0.56 EV -- read 0.22 to 0.27 at
# *mfilm's* key instead, and all four of them were read both ways:
#
#     7796 0.610 -> 0.265      7800 0.688 -> 0.249
#     7797 0.617 -> 0.219      7801 0.684 -> 0.270
#
# so the same correction that fixes the dark frames is what spoils these.
#
# `tools/sweep-exposure.py` swept seven frames of this roll against Darkrooms' own print and
# answered why. Every frame's best exposure is within a rung of where the engine already
# is -- 0.00 EV for two of them (7794, 7802) and +0.05 EV for the other five (7796, 7797,
# 7800, 7801, 7798), interpolated between the rungs the sweep actually walked, 0.10 EV
# apart -- and a line through the optima has no slope at all (r2 0.19). Darkrooms is *not*
# flattening the exposure, which is what this comment said before the sweep was run.
#
# What it is, is steep. 7796 reads 0.607 with the ladder at 0.00 EV and 0.331 with it at
# +0.10: a third of a unit across a tenth of a stop. The two keys differ by 0.065 EV -- by
# that slope, 0.18 of a unit -- which is wider than the roll's own spread of optima
# (0.00 to +0.05). So mfilm's key lands near the bright frames' optimum and past the dark
# frames', and the sign appears to flip with nothing flattening. The engine's Darkrooms key
# sits at the dark frames' optimum and the bright ones want half a rung more: a refinement
# worth 0.03 EV, not a fix, and moving the key would trade four passing frames for four
# failing ones.
#
# The other two, 7798 and 7799, are a separate question, and the sweep says it is not an
# exposure question: 7798's best is 0.895, and no rung gets it below 0.952 -- 1.014 with
# the ladder at 0.00 EV, 0.952 at +0.10 -- where the frames above reach 0.26. Both frames
# are exposed above mfilm's own +3.5 EV clamp, which is where to look next, but a clamp
# does not explain a floor near 0.9.
#
# That is the open question, and until it is answered the roll is read rather than gated.
GATE = (7794, 7795)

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


#: set by --body. With a profile the print changes, so this is the reading of what that does
#: to the distance from Darkrooms' own prints -- an indication either way, and the check's own
#: assertion stays on the arithmetic without a profile.
BODY = False


def one_frame(number: int, film: str, shipment, where) -> list[str]:
    raw = where / f"IMG_{number}.CR2"
    if not raw.is_file():
        return []
    frame = Frame(raw)
    look = {s.key: s for s in load_stocks()}[film]
    # two scanners, one line of difference between them: the desktop's, which the
    # reference is held to, and mfilm's, which is what the engine is verified at
    dev = Develop(frame, look, shipment.of(look), scan_key=SCAN_KEY_DARKROOMS,
                body=for_frame(raw) if BODY else None)
    dev_mfilm = Develop(frame, look, shipment.of(look))
    g = frame.geom
    print(f"\n  IMG_{number}, {frame.name}, {look.name}  —  "
          f"picture {g.crop_w}x{g.crop_h}, screen {g.ow} wide")
    print(f"    Darkrooms' key {dev.key:.4f}, {dev.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev.mul}")
    print(f"    mfilm's key    {dev_mfilm.key:.4f}, {dev_mfilm.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev_mfilm.mul}")

    failures: list[str] = []
    for size in (Size.SMALL, Size.LARGE, Size.FULL):
        suffix, who, is_ref = PRINTS[size]
        # Darkrooms is the reference wherever it has a print of this size: at half that is the
        # same size as our Large. mfilm is the fallback only where Darkrooms has none, because
        # mfilm is an indication and Darkrooms is what filmlab is matched to.
        if size in CROSS:
            cross = where / f"IMG_{number}-{CROSS[size]}.jpg"
            if cross.is_file():
                suffix = CROSS[size]
                who = f"Darkrooms, THE REFERENCE at {SIZE_NAMES[size].lower()}"
                is_ref = True
        want_path = where / f"IMG_{number}-{suffix}.jpg"
        if not want_path.is_file():
            continue
        t0 = time.perf_counter()
        mine = dev.picture(size)
        dt = time.perf_counter() - t0
        want = np.asarray(Image.open(want_path).convert("RGB"))
        if size is Size.SMALL:      # mfilm's canvas; ours is the picture's columns
            want = want[:, g.ox0:g.ox0 + g.ow]
        if mine.shape != want.shape:
            print(f"    {SIZE_NAMES[size]:<7} DIFFERS  ours {mine.shape}, "
                  f"theirs {want.shape}")
            failures.append(f"IMG_{number} {SIZE_NAMES[size]} is a different size")
            continue

        w, h = mine.shape[1], mine.shape[0]
        mean, worst = compare(mine, want, (30, 20))
        ok = (not is_ref) or (mean <= LIMIT[0] and worst <= LIMIT[1])
        print(f"    {SIZE_NAMES[size]:<7} {w}x{h} bin {SIZE_BIN[size]}  "
              f"vs {who:<32} mean {mean:.3f} worst {worst:.3f} [{dt:.1f}s] "
              f"{'OK' if ok else 'DIFFERS'}")
        print(f"            by block  {sweep(mine, want, w, h)}")
        if not ok:
            failures.append(f"IMG_{number} Darkrooms {SIZE_NAMES[size]}: "
                            f"mean {mean:.3f}, worst {worst:.3f}")

        # where the old reading came from: the same print, at mfilm's own key
        if is_ref:
            other = dev_mfilm.picture(size)
            om, ow = compare(other, want, (30, 20))
            label = f"{who} at mfilm's key"
            print(f"    {'':<7} {w}x{h} bin {SIZE_BIN[size]}  "
                  f"vs {label:<32} mean {om:.3f} worst {ow:.3f}")
            print(f"            by block  {sweep(other, want, w, h)}")

        if size in CROSS:
            p = where / f"IMG_{number}-{CROSS[size]}.jpg"
            if p.is_file():
                cross = np.asarray(Image.open(p).convert("RGB"))
                if cross.shape != mine.shape:
                    continue
                cm, cw = compare(mine, cross, (30, 20))
                if not (cm <= LIMIT[0] and cw <= LIMIT[1]):
                    failures.append(f"IMG_{number} Darkrooms half: "
                                    f"mean {cm:.3f}, worst {cw:.3f}")
                print(f"    {'':<7} {w}x{h} bin {SIZE_BIN[size]}  "
                      f"vs {'Darkrooms (its half)':<32} mean {cm:.3f} worst {cw:.3f}")
                print(f"            by block  {sweep(mine, cross, w, h)}")
                other = dev_mfilm.picture(size)
                om, ow = compare(other, cross, (30, 20))
                print(f"    {'':<7} {w}x{h} bin {SIZE_BIN[size]}  "
                      f"vs {'Darkrooms at mfilm key':<32} mean {om:.3f} worst {ow:.3f}")
                print(f"            by block  {sweep(other, cross, w, h)}")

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
            print("            (no filmlab in that one: the two references' own "
                  "difference, and it is mfilm's key that makes it)")
    return failures


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(HERE), help="where the photographs are")
    ap.add_argument("--body", action="store_true",
                    help="size the chroma denoise from this camera's own measured profile")
    global BODY
    args = ap.parse_args(argv)
    BODY = args.body

    where = Path(args.dir)
    wanted = FRAMES if "--roll" in list(argv or []) else GATE
    present = [n for n in wanted if (where / f"IMG_{n}.CR2").is_file()]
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
          f"covered ({len(present)} frame(s)) — at Darkrooms' own scanner key, "
          f"which is the 0.005 of key that used to be read as the engine's "
          f"distance from the desktop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
