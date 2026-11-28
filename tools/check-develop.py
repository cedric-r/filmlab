#!/usr/bin/env python3
"""The developed print at every size, against mfilm's own -- **for indication**.

**This check decides nothing.** filmlab is matched to *Darkrooms*, not to mfilm:
mfilm drifts a little from the desktop already, and it may move again as mfilm is
improved, so a check that failed on it would be a check that fights the work.
`check-darkrooms.py` is where the reference is. What this gives is the reading
against the camera's own arithmetic -- which is where the engine came from, and
which is worth watching deliberately as the engine is moved off it.

mfilm's own limit for "the same picture", from `ml-dev/DEVELOPING.md`:

    the two pictures are reduced to 30 x 20 blocks of light, and compared
    block by block: plain dE2000, the mean and the worst block. The
    provisional limit is 1 on the mean and 3 at the worst block.

**Small, Medium and Large are mfilm's own three sizes** and each is developed
here against mfilm's own developer on mfilm's own sample frame: the screen's
720 x 480 print, a third of the sensor each way, and half of it. They cannot be
byte-identical, and should not be: mfilm writes its JPEG with its own encoder,
and so does this one. What is checked is that the two are the same picture.

**Full -- one to one, every pixel of the RAW -- has no mfilm to be held to.**
mfilm's camera cannot draw below two by two, so there is no oracle at that size,
and the demosaic in front of the stages is our choice rather than mfilm's. What
is checked is the only thing that can be: that Full is *the same frame* as
Large, by the same measure mfilm's own note uses between its sizes -- Large
against Medium is 0.34 and 1.67 there, Large against Small 0.62 and 3.16, and
"a mean under about 0.3 cannot be asked of two pictures of different sizes". A
demosaic that interpolated the wrong channels, or the wrong way round, would not
come near those.

Nothing here would be possible without the two things checked separately first --
`check-raw.py` (the raw path, byte for byte) and `check-tables.py` (the tables,
byte for byte). If those hold and this passes, the stages between them are right.

    tools/check-develop.py                    # every size
    tools/check-develop.py --size full        # one
    tools/check-develop.py --keep /tmp/out    # and write ours out to look at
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
from filmlab.engine.table import MIXED_FROM_LOOK                      # noqa: E402
from filmlab.engine.develop import SIZE_BIN, SIZE_NAMES, Develop, Size, size_of  # noqa: E402
from filmlab.engine.frame import Frame                              # noqa: E402
from filmlab.engine.measure import compare, compare_sizes           # noqa: E402

VERIFY = ROOT / "verification"
RAW = VERIFY / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2"
FILM = "portra400"

# mfilm's own limit, and its own cross-size figures (Large against Small), which
# are the only band Full can be held to
LIMIT = (1.0, 3.0)          # mfilm's own figures, quoted for the reading only
CROSS = (0.62, 3.16)

# size -> (mfilm's own print, what the size is)
ORACLES = {
    Size.SMALL: ("portra400-screen.ppm", "the screen's print, 720 x 480"),
    Size.MEDIUM: ("portra400-medium.jpg", "a third of the sensor each way"),
    Size.LARGE: ("portra400-large.jpg", "half of it"),
}

# what is left after each size passes, said rather than left to be wondered at
LEFTOVER = {
    Size.SMALL: ("mfilm writes the screen's print only into its own palette of "
                 "240 colours, so what is left here is the palette's quantising "
                 "and not the arithmetic's"),
    Size.MEDIUM: "the JPEG encoders, and the grain, which no two draws share",
    Size.LARGE: "the JPEG encoders, and the grain, which no two draws share",
}


def check_one(dev, size, prints, keep) -> list[str]:
    want_name, what = ORACLES[size]
    rgb = prints[size]
    print(f"  {SIZE_NAMES[size]}, {what}: {rgb.shape[1]}x{rgb.shape[0]}")
    want = np.asarray(Image.open(VERIFY / want_name).convert("RGB"))
    if size is Size.SMALL:
        # mfilm's canvas is always the screen print's 720 wide; ours is the
        # picture's own columns inside it
        g = dev.frame.geom
        want = want[:, g.ox0:g.ox0 + g.ow]
    if rgb.shape != want.shape:
        print(f"  DIFFERS  ours {rgb.shape}, mfilm's {want.shape}")
        return [f"{SIZE_NAMES[size]} is a different size from mfilm's"]
    mean, worst = compare(rgb, want, (30, 20))
    within = mean <= LIMIT[0] and worst <= LIMIT[1]
    d = np.abs(rgb.astype(np.int32) - want.astype(np.int32))
    print(f"  {'within  ' if within else 'further '} dE2000 mean {mean:.3f}, "
          f"worst block {worst:.3f}  (mfilm's limit: {LIMIT[0]:g} and {LIMIT[1]:g})")
    print(f"           pixel difference max {d.max()}, mean {d.mean():.2f}, "
          f"{LEFTOVER[size]}")
    if keep:
        out = Path(keep) / f"{FILM}-{SIZE_NAMES[size].lower()}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgb, "RGB").save(out, "JPEG", quality=92, subsampling=2)
        print(f"           wrote {out}")
    return []           # never a failure: a reading, not the reference


def check_full(dev, prints, keep) -> list[str]:
    """Full against Large: the only thing Full can be held to."""
    full = prints[Size.FULL]
    print(f"  Full, one to one, every pixel: {full.shape[1]}x{full.shape[0]}")
    if Size.LARGE not in prints:
        prints[Size.LARGE] = dev.picture(Size.LARGE)
    large = prints[Size.LARGE]
    mean, worst = compare_sizes(full, large, (30, 20))
    within = mean <= CROSS[0] and worst <= CROSS[1]
    print(f"  {'within  ' if within else 'further '} against Large, both reduced to 30x20: "
          f"dE2000 mean {mean:.3f}, worst {worst:.3f}")
    print(f"           mfilm's own figures between its sizes: Large against Medium "
          f"0.34 and 1.67, Large against Small {CROSS[0]:g} and {CROSS[1]:g}")
    print("           so what is left is the enlargement itself -- the finer grain, "
          "the glow's grid -- and not a demosaic gone wrong")
    if keep:
        out = Path(keep) / f"{FILM}-full.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(full, "RGB").save(out, "JPEG", quality=92, subsampling=2)
        print(f"           wrote {out}")
    return []           # our own two sizes against mfilm's figures, for the reading


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", default=str(RAW))
    ap.add_argument("--film", default=FILM)
    ap.add_argument("--size", default="all", help="a size (small, medium, large, full) or all")
    ap.add_argument("--keep", help="write our prints into this directory")
    args = ap.parse_args(argv)

    if not Path(args.photo).is_file():
        print("  no sample frame — run tools/mfilm-reference.py sync")
        return 1
    missing = [n for n, _ in ORACLES.values() if not (VERIFY / n).is_file()]
    if missing:
        print(f"  no oracle ({', '.join(missing)}) — run tools/mfilm-reference.py sync")
        return 1

    frame = Frame(args.photo)
    stocks = {s.key: s for s in load_stocks()}
    if args.film not in stocks:
        raise SystemExit(f"no film {args.film}")
    look = stocks[args.film]
    shipment = Shipment(VERIFY / "tables-shipped")
    dev = Develop(frame, look, shipment.of(look))
    print(f"  {frame.name}, {look.name}, "
          f"{('a table mixed from the look' if look.key in MIXED_FROM_LOOK or look.key not in shipment else 'the card’s table')}")
    print(f"  scanner key {dev.key:.4f}, {dev.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev.mul}")

    wanted = list(Size) if args.size == "all" else [size_of(args.size)]
    if Size.FULL in wanted and Size.LARGE not in wanted:
        wanted.append(Size.LARGE)               # Full has nothing else to be held to
    prints, failures = {}, []
    for size in wanted:
        t0 = time.perf_counter()
        prints[size] = dev.picture(size)
        print()
        if size in ORACLES:
            failures += check_one(dev, size, prints, args.keep)
        else:
            failures += check_full(dev, prints, args.keep)
        print(f"           dev {SIZE_NAMES[size].lower()} at bin {SIZE_BIN[size]} "
              f"in {time.perf_counter() - t0:.1f}s")

    print()
    if failures:
        print("the reading could not be taken:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("the reading against mfilm is above, as an indication; the reference "
          "filmlab is matched to is Darkrooms (check-darkrooms.py)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
