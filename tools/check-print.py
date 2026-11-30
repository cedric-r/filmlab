#!/usr/bin/env python3
"""The print, byte for byte, against hashes of prints taken before.

Everything else that looks at the print looks at a *distance* -- to mfilm's own
JPEGs, or to Darkrooms' -- and a distance hides a slip: a change that alters
nothing that matters and something that does reads as a small move, and a change
that alters nothing says the same thing. This is the one check that says the
arithmetic did not move *at all*, which is what a refactor has to be able to say.

It is exact and it is cheap, because the print path is integers and a fixed seed:
the grain is drawn from `seed`, the table is integer, and the one place a float
enters (mixing a look into a table) is float32, so the same input gives the same
bytes on any machine.

The frames are mfilm's own sample, which `mfilm-reference.py sync` fetches, and
three frames of the photographer's roll 096, which are not in the repository: IMG_7794
at Large and Full, and IMG_7796 -- the same body and the same film -- at Large and Full
so that the portrait path is covered too, since _full_linear transposes and flips a
portrait frame's picture and no landscape frame can reach that. Each is skipped when it
is not here, and copying them from the roll on the card is
`cp IMG_7794.CR2 IMG_7796.CR2 verification/darkrooms/`.

    tools/check-print.py            the hashes, and whether they are the ones
    tools/check-print.py --retake   print the lines to paste, after a change meant
                                    to alter the print
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

#: These pins are the arithmetic with **no profile**, so the library is emptied here rather than
#: left to whatever the photographer's own machine happens to hold. A check whose answer depends
#: on the machine it runs on is not a check: this file passed while a calibrated 6D profile sat in
#: `~/.config/filmlab/bodies`, because it developed without ever asking which body the frame was
#: (see `hash_of`). It now asks -- and asks with an empty library, so the answer is the same here
#: as on a machine that has just calibrated its own camera.
os.environ["FILMLAB_BODIES"] = tempfile.mkdtemp(prefix="filmlab-no-profile-")

from filmlab.bodies import for_frame                                  # noqa: E402
from filmlab.engine import Shipment, load_stocks                      # noqa: E402
from filmlab.engine.develop import Develop, SCAN_KEY_DARKROOMS, Size   # noqa: E402
from filmlab.engine.frame import Frame                                # noqa: E402

VERIFY = ROOT / "verification"
SAMPLE = VERIFY / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2"
PHOTOGRAPHS = VERIFY / "darkrooms"

#: (frame, film key, size) -> the sha256 of the print's RGB as uint8, first 16.
#: Taken 2026-11-26, at the desktop's scanner key, and **deliberately** not
#: re-taken since: the row-block refactor of `_finish` had to leave every one of
#: them alone, and it did.
# Retaken 2026-11-27, when two things changed at once and are worth telling apart: the four
# Portra 400 rows because that stock now takes its colour from its look, which is the table
# Darkrooms' own print matches (0.612 against the bake's 4.685 on IMG_7935), and the four
# CineStill 800T rows because the stock's own softness from films.py is now applied -- 0.8
# full-res pixels, so 0.35 at Large and 0.8 at Full. SMALL moved with the Portra rows and not
# with the softness, because the screen print is not softened at all but it is coloured.
#
# The soften went in on 2026-11-27 and came out again the same day, by decision: keep
# Darkrooms' numbers, apply no softening, and do not manufacture coarse grain to make up the
# difference. So every pin that the stage moved has gone back to exactly the value it had
# before the stage existed -- which is the proof that nothing else moved with it, and a
# stronger statement than a fresh retake would make. SMALL never moved and must not: the
# 720x480 print is `_picture_screen`, the camera's own screen path, which does not go through
# `_apply`. If a future change moves SMALL, the change is in the wrong place.

PRINTS = {
    ("SAMPLE.CR2", "portra400", "SMALL"): "ad4f9f2f78648196",
    ("SAMPLE.CR2", "portra400", "MEDIUM"): "c9fe5cdecc1f63df",
    ("SAMPLE.CR2", "portra400", "LARGE"): "c8e794c630e5df32",
    ("SAMPLE.CR2", "portra400", "FULL"): "9857977e004c27af",
    ("IMG_7794.CR2", "cinestill800t", "LARGE"): "e8867a2987112068",
    ("IMG_7794.CR2", "cinestill800t", "FULL"): "4ffa8fe3215e3d4a",
    #: the same roll, the same body, the same film, and the only portrait frame here:
    #: without it the one-to-one path's transpose and flips are never exercised
    ("IMG_7796.CR2", "cinestill800t", "LARGE"): "9dc42872f1dcda8e",
    ("IMG_7796.CR2", "cinestill800t", "FULL"): "8725071191abe547",
}


def hash_of(raw: Path, look, table, size: Size) -> str:
    #: The body is resolved from the frame's own tags, exactly as `folder.py` and `command.py`
    #: resolve it, so these pins cover the seam that decides whether the denoise runs at all --
    #: with an empty library that must be "not at all", byte for byte, and the hash says so.
    body = for_frame(raw)
    rgb = Develop(Frame(raw), look, table, scan_key=SCAN_KEY_DARKROOMS,
                  body=body).picture(size)
    return hashlib.sha256(rgb.tobytes()).hexdigest()[:16]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--retake", action="store_true",
                    help="print the lines to paste into PRINTS, and change nothing")
    args = ap.parse_args(argv)

    stocks = {s.key: s for s in load_stocks()}
    shipment = Shipment(VERIFY / "tables-shipped")
    bad, seen = 0, 0
    print()
    for (name, key, size_name), want in PRINTS.items():
        raw = (SAMPLE if name == "SAMPLE.CR2" else PHOTOGRAPHS / name)
        if not raw.is_file():
            print(f"  skip     {name:14} {size_name:7} not here")
            continue
        look = stocks[key]
        size = Size[size_name]
        got = hash_of(raw, look, shipment.of(look), size)
        seen += 1
        if args.retake:
            print(f'    ("{name}", "{key}", "{size_name}"): "{got}",')
            continue
        bad += got != want
        print(f"  {'ok      ' if got == want else 'CHANGED '} {name:14} {size_name:7} "
              f"{got}  {'' if got == want else 'was ' + want}")

    if args.retake:
        return 0
    if not seen:
        print("  no frames here, so nothing to check — the sample comes from")
        print("  `tools/mfilm-reference.py sync`, and IMG_7794 from the owner.")
        return 0
    print()
    if bad:
        print(f"the print has moved: {bad} of {seen}")
        return 1
    print(f"the print is the one it was, byte for byte ({seen} of {seen})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
