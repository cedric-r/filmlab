#!/usr/bin/env python3
"""The raw path, byte for byte against mfilm's own dumps.

Steps 1 to 4 — black level, the frame's own white balance, where the frame
clips, and camera colour to linear sRGB — as `pixel_linear()` and `pixel_cut()`
in `fos_dev.c` produce them.

mfilm can write both out, and `tools/mfilm-reference.py sync` keeps what it
writes: `portra400-lin.raw` is three int32 a pixel at 720 × 480 (4096 = 1.0,
scene-linear sRGB, *before* the scanner and the film) and `portra400-cut.raw` is
a byte a pixel, 1 where a colour reached the frame's own clip. So the whole of
the raw path is checkable on its own, with no film in the way and nothing to
interpret: identical, or not.

Exact equality is the right standard here and not a wish. Everything on the path
is integer or float32 arithmetic that mfilm wrote down, and the three inputs it
reads out of the file — the picture area, the masked columns, the colour data —
are parsed here from the CR2's own TIFF rather than taken from a library's
opinion of them.

    tools/check-raw.py
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine.frame import Frame                       # noqa: E402

VERIFY = ROOT / "verification"
RAW = VERIFY / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2"
W, H = 720, 480


def load(name, dtype, shape):
    p = VERIFY / name
    if not p.is_file():
        return None
    return np.fromfile(p, dtype=dtype).reshape(shape)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photo", default=str(RAW))
    args = ap.parse_args(argv)

    if not Path(args.photo).is_file():
        print(f"  no sample RAW at {args.photo} — run tools/mfilm-reference.py sync")
        return 1

    t0 = time.perf_counter()
    frame = Frame(args.photo)
    want_lin = load("portra400-lin.raw", np.int32, (H, W, 3))
    want_cut = load("portra400-cut.raw", np.uint8, (H, W))
    if want_lin is None:
        print("  no dumps on disk — run tools/mfilm-reference.py sync")
        return 1

    got_lin = frame.linear().astype(np.int32)
    got_cut = frame.cut()
    took = time.perf_counter() - t0

    ok_lin = np.array_equal(got_lin, want_lin)
    ok_cut = np.array_equal(got_cut, want_cut)

    print(f"  {frame.name}, white level {frame.white_level}; raw "
          f"{frame.meta.raw_w}x{frame.meta.raw_h}, picture "
          f"{frame.geom.crop_l},{frame.geom.crop_t} "
          f"{frame.geom.crop_w}x{frame.geom.crop_h}, masked columns "
          f"{frame.geom.ob_l}..{frame.geom.ob_r}")
    print(f"  black {frame.black:.4f} ({frame.black16}/16) from "
          f"{frame.black_n} samples, clip {frame.clip}, "
          f"balance {'the frame' if not frame.daylight else 'daylight'} "
          f"{frame.meta.wb}")
    print(f"  {'ok      ' if ok_lin else 'DIFFERS '} linear picture  "
          f"{H}x{W}x3")
    print(f"  {'ok      ' if ok_cut else 'DIFFERS '} clip mask       "
          f"{int(got_cut.sum())} pixels")
    if not ok_lin:
        d = np.abs(got_lin - want_lin)
        print(f"             max|d| {d.max()}, differing {int((d.max(axis=2) > 0).sum())} pixels")
    if not ok_cut:
        print(f"             differs in {int((got_cut != want_cut).sum())} pixels")
    print(f"  {took:.2f}s")

    if ok_lin and ok_cut:
        print("\nthe raw path is identical to mfilm's, every pixel")
        return 0
    print("\nthe raw path does not match mfilm's")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
