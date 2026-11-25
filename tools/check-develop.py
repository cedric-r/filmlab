#!/usr/bin/env python3
"""The developed print, against mfilm's own — the check `DEVELOPING.md` sets.

mfilm's own limit for "the same picture", from `ml-dev/DEVELOPING.md`:

    the two pictures are reduced to 30 x 20 blocks of light, and compared
    block by block: plain dE2000, the mean and the worst block. The
    provisional limit is 1 on the mean and 3 at the worst block.

This develops mfilm's own sample frame with Portra 400, at mfilm's own **Large**
size (its pixels two by two, 2592 x 1728), and compares with the picture mfilm's
own developer made from it. It cannot be byte-identical, and should not be: mfilm
writes its JPEG with its own encoder, and so does this one. What is being checked
is that the two are the same picture.

Nothing here would be possible without the two things checked separately first —
`check-raw.py` (the raw path, byte for byte) and `check-tables.py` (the tables,
byte for byte). If those hold and this passes, the stages between them are right.

    tools/check-develop.py
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import Shipment, load_stocks                  # noqa: E402
from filmlab.engine.develop import Develop                        # noqa: E402
from filmlab.engine.frame import Frame                            # noqa: E402
from filmlab.engine.measure import compare                        # noqa: E402

VERIFY = ROOT / "verification"
RAW = VERIFY / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2"
WANT = VERIFY / "portra400-large.jpg"
FILM = "portra400"
LEVEL = 2                       # mfilm's Large: the sensor's pixels two by two
LIMIT = (1.0, 3.0)              # mean, worst block


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", default=str(RAW))
    ap.add_argument("--film", default=FILM)
    ap.add_argument("--level", type=int, default=LEVEL)
    ap.add_argument("--keep", help="write the print here instead of a temp file")
    args = ap.parse_args(argv)

    if not Path(args.photo).is_file() or not WANT.is_file():
        print("  no sample frame or oracle — run tools/mfilm-reference.py sync")
        return 1

    t0 = time.perf_counter()
    frame = Frame(args.photo)
    looks = {s.key: s for s in load_stocks()}
    if args.film not in looks:
        raise SystemExit(f"no film {args.film}")
    look = looks[args.film]
    shipment = Shipment(VERIFY / "tables-shipped")
    dev = Develop(frame, look, shipment.of(look))
    which = "the card's table" if look.key in shipment else "a table mixed from the look"
    print(f"  {frame.name}, {look.name}, {which}")
    print(f"  scanner key {dev.key:.4f}, {dev.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev.mul}")

    rgb = dev.picture(args.level)
    elapsed = time.perf_counter() - t0
    print(f"  developed {rgb.shape[1]}x{rgb.shape[0]} at level {args.level} in {elapsed:.1f}s")

    if args.keep:
        out = Path(args.keep)
    else:
        out = Path(tempfile.mkdtemp()) / "mine.jpg"
    Image.fromarray(rgb, "RGB").save(out, "JPEG", quality=92, subsampling=2)
    mine = np.asarray(Image.open(out).convert("RGB"))
    want = np.asarray(Image.open(WANT).convert("RGB"))
    if mine.shape != want.shape:
        print(f"  DIFFERS  {mine.shape} against mfilm's {want.shape}")
        return 1

    mean, worst = compare(mine, want, (30, 20))
    ok = mean <= LIMIT[0] and worst <= LIMIT[1]
    d = np.abs(mine.astype(np.int32) - want.astype(np.int32))
    print(f"  {'ok      ' if ok else 'DIFFERS '} dE2000 mean {mean:.3f}, worst block {worst:.3f} "
          f"(mfilm's limit: {LIMIT[0]:g} and {LIMIT[1]:g})")
    print(f"  {'        '} pixel difference max {d.max()}, mean {d.mean():.2f}, "
          f"from two different JPEG encoders")
    if args.keep:
        print(f"  wrote {out}")

    if ok:
        print("\nthe developed print is mfilm's picture")
        return 0
    print("\nthe developed print is not mfilm's picture")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
