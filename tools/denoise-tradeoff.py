#!/usr/bin/env python3
"""The reach, as one curve: how far the chroma denoise reaches against what that costs.

Two measurements disagree about the same stage, and both are right:

  * on a *flat field* -- the wedge -- only the long reach flattens the camera's chroma noise
    (a two-pass full-resolution reach leaves the growth at x4.9 of x10.7; the coarse-grid reach
    takes it to x1.4);
  * on a *photograph* -- roll 107 at ISO 800 -- the long reach moves the print away from the
    reference developer's own print of it (0.288 -> 0.540 at Full, mean dE), because a very wide
    chroma blur also smooths colour structure that a flat card has none of.

So the reach is a choice with a measured cost on each side, and this prints the cost, per reach,
on the frame both checks already use. It is the reason the shipped reach is what it is, and it is
reproducible from the repository alone: the frame, the reference print and the tables all live in
`verification/`.

    tools/denoise-tradeoff.py            # IMG_7795, CineStill 800T, Full
    tools/denoise-tradeoff.py 7796       # another frame of the same roll

The `sigma` column is the standard deviation of the blur in pixels, so the extent of the mixing is
about twice that -- which is how the reaches are labelled in the handover.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import Shipment, load_stocks, noise                    # noqa: E402
from filmlab.engine.develop import Develop, SCAN_KEY_DARKROOMS, Size       # noqa: E402
from filmlab.engine.frame import Frame                                     # noqa: E402
from filmlab.engine.measure import compare                                 # noqa: E402

PHOTOGRAPHS = ROOT / "verification" / "darkrooms"

#: (factor, passes): the grid the plane is averaged onto, and how many [1 2 1]/4 passes follow it.
#: factor 1 is full resolution, which is what ships.
SETTINGS = [("off", None),
            ("1 x 2", (0.64, 1, 2)), ("1 x 4", (0.64, 1, 4)),
            ("1 x 8", (0.64, 1, 8)),            # <- REACH in filmlab/engine/noise.py
            ("1 x 16", (0.64, 1, 16)), ("1 x 32", (0.64, 1, 32)),
            ("4 x 4", (0.64, 4, 4)), ("8 x 4", (0.64, 8, 4))]


def sigma_px(factor: int, times: int) -> float:
    """The blur's standard deviation, in pixels of the full-resolution plane.

    A [1 2 1]/4 pass adds a variance of 1/2 per axis; averaging onto a `factor` grid adds
    (factor^2 - 1)/12 per axis and scales the passes by `factor`; and putting it back costs the
    two extra passes `smooth_large` runs. The extent of the mixing is about twice this."""
    if factor <= 1:
        return float(np.sqrt(times * 0.5))
    return float(np.sqrt((factor**2 - 1) / 12.0 + times * 0.5 * factor**2 + 1.0))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("number", nargs="?", default="7795", help="the frame's number, IMG_<number>")
    args = ap.parse_args(argv)

    raw = PHOTOGRAPHS / f"IMG_{args.number}.CR2"
    theirs = PHOTOGRAPHS / f"IMG_{args.number}-full-filmrolllab.jpg"
    if not raw.is_file() or not theirs.is_file():
        print(f"\n  need IMG_{args.number}.CR2 and its reference print, both in {PHOTOGRAPHS}\n")
        return 2

    stocks = {s.key: s for s in load_stocks()}
    look = stocks["cinestill800t"]
    dev = Develop(Frame(raw), look, Shipment(ROOT / "verification" / "tables-shipped").of(look),
                  scan_key=SCAN_KEY_DARKROOMS)
    reference = np.asarray(Image.open(theirs).convert("RGB"))

    print(f"\n  IMG_{args.number}, {look.name}, Full, against the reference developer's own print")
    print(f"  the reach that removes the camera's chroma noise costs this much on a real frame\n")
    print(f"  {'reach':>7} {'sigma':>7} {'mean dE':>9} {'worst block':>12} {'chroma fine':>12}")
    for name, setting in SETTINGS:
        dev.denoise = setting
        rgb = dev.picture(Size.FULL)
        mean, worst = compare(rgb, reference, (rgb.shape[1] // 8, rgb.shape[0] // 8))
        difference = rgb[:, :, 0].astype(np.float32) - rgb[:, :, 1].astype(np.float32)
        sigma = "--" if setting is None else f"{sigma_px(setting[1], setting[2]):.1f} px"
        print(f"  {name:>7} {sigma:>7} {mean:>9.3f} {worst:>12.3f} "
              f"{noise.fine_band(difference):>12.2f}")
    dev.denoise = None
    print("\n  A full-resolution reach is free -- it matches the reference a little better than no")
    print("  stage at all. Only the coarse-grid reach also flattens the 7-21 px band, and it pays")
    print("  for that in the worst block. `FILMLAB_REACH=long` selects it.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
