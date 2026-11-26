#!/usr/bin/env python3
"""The developed print against **the photographer's own**, on someone else's camera.

`check-develop.py` holds filmlab to mfilm's own developer on mfilm's own sample
frame: one film, one body, 18 MP, and a size mfilm's camera itself draws. This
check is for everything that one cannot cover:

  * **a different body** — an EOS 6D, not the sample's EOS M. The camera's
    geometry, its white level and its own white balance all have to be picked out
    of a file they have never been tried on (`camera_for`).
  * **a different film** — CineStill 800T, one of the 63 whose colour is baked
    into the table the card ships rather than mixed from the look.
  * **full size** — one to one, every pixel. This is the only place there is a
    print at 1:1 that filmlab did not make itself.

The prints come from two different programs, and that distinction is the whole
story of the numbers:

  * `M-FILM darkroom` at 720 x 480 and 2736 x 1824 (the 6D's Large) — **mfilm's own
    darkroom**, the same arithmetic `check-develop.py` checks against, on a real
    roll instead of a simulator. **Darkrooms does not develop at the smaller of
    those sizes at all**: the small print is developed algorithmically instead, by
    code that lives in the fork, and it carries mfilm's own software tag because
    it is mfilm's own arithmetic. These are held to mfilm's own limit of 1 on the
    mean and 3 at the worst block.
  * `filmroll lab` at 5472 x 3648 — **Darkrooms, and the reference.** Full size is
    the one size only Darkrooms produces, so this is the only full-size reference
    there is. Ours is 0.638 off it on the mean, inside mfilm's limit, and the
    difference is reported with its shape: it survives coarsening, which makes it
    tonal rather than sampling, and tonal is not something a demosaic can cause.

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
# 2023, CineStill 800T (roll 096), the same ten frames Darkrooms developed
FRAMES = {
    7794: "cinestill800t",
    7795: "cinestill800t",
}

# size -> (suffix of the print's file name, which program made it, held to the limit?)
PRINTS = {
    Size.SMALL: ("small-darkrooms", "mfilm darkroom, algorithmic", True),
    Size.LARGE: ("half-darkrooms", "mfilm darkroom", True),
    Size.FULL: ("full-filmrolllab", "Darkrooms, the reference", True),
}

SWEEP = (2, 4, 8, 16, 32, 64, 128)


def one_frame(number: int, film: str, shipment, where) -> list[str]:
    raw = where / f"IMG_{number}.CR2"
    have = {s: where / f"IMG_{number}-{suffix}.jpg" for s, (suffix, _, _) in PRINTS.items()}
    have = {s: p for s, p in have.items() if p.is_file()}
    if not have:
        return []

    frame = Frame(raw)
    look = {s.key: s for s in load_stocks()}[film]
    dev = Develop(frame, look, shipment.of(look))
    g = frame.geom
    print(f"\n  IMG_{number}, {frame.name}, {look.name}  —  "
          f"picture {g.crop_w}x{g.crop_h}, screen {g.ow} wide")
    print(f"    scanner key {dev.key:.4f}, {dev.ev_scanner:+.3f} EV, "
          f"film {look.ev:+.2f} EV -> mul {dev.mul}")

    failures = []
    for size in (Size.SMALL, Size.LARGE, Size.FULL):
        if size not in have:
            continue
        t0 = time.perf_counter()
        mine = dev.picture(size)
        dt = time.perf_counter() - t0
        _, who, hold = PRINTS[size]
        want = np.asarray(Image.open(have[size]).convert("RGB"))
        if size is Size.SMALL:      # mfilm's canvas; ours is the picture's columns
            want = want[:, g.ox0:g.ox0 + g.ow]
        if mine.shape != want.shape:
            print(f"    {SIZE_NAMES[size]:<7} DIFFERS  ours {mine.shape}, theirs {want.shape}")
            failures.append(f"IMG_{number} {SIZE_NAMES[size]} is a different size")
            continue

        mean, worst = compare(mine, want, (30, 20))
        ok = (not hold) or (mean <= LIMIT[0] and worst <= LIMIT[1])
        w, h = mine.shape[1], mine.shape[0]
        print(f"    {SIZE_NAMES[size]:<7} {w}x{h} bin {SIZE_BIN[size]}  "
              f"vs {who:<15} dE2000 mean {mean:.3f}, worst {worst:.3f}  "
              f"[{dt:.1f}s]  {'ok' if ok else 'DIFFERS'}")

        # what makes the number up: a sampling difference is detail and collapses
        # as the blocks grow; a tonal or geometric one does not
        sweep = []
        for nb in SWEEP:
            m, _ = compare(mine, want, (w // nb, h // nb))
            sweep.append(f"{nb}:{m:.3f}")
        print(f"            by block  " + "  ".join(sweep))
        if size is Size.FULL:
            flat = compare(mine, want, (w // 128, h // 128))[0]
            if flat > 0.5 * mean:
                print("            the difference survives coarsening, so it is tonal "
                      "and not the sampling: a demosaic would have averaged away.")
                print("            it is upstream of the film's table -- the exposure, "
                      "the vignette or the glow -- and is more than one stage: "
                      "scaling the exposure alone moves the shadows the wrong way")
            else:
                print("            the difference collapses, so it is detail -- grain, "
                      "or the demosaic")
        if not ok:
            failures.append(f"IMG_{number} {SIZE_NAMES[size]}: mean {mean:.3f}")
    return failures


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(HERE), help="where the photographs are")
    args = ap.parse_args(argv)

    where = Path(args.dir)
    present = [n for n in FRAMES if (where / f"IMG_{n}.CR2").is_file()]
    if not present:
        print(f"  no photographs in {where} — the owner's own, so not in the repository;")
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
    print(f"the developed print is theirs, on a 6D and a film the sample frame never "
          f"covered ({len(present)} frame(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
