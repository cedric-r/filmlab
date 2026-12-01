#!/usr/bin/env python3
"""How much chroma the stage takes out -- measured, per ISO, on a flat ladder.

`docs/calibration.md` answers *does it work*: the print's chroma growth across the ladder falls
from x10.73 to x1.48. This answers the question that always comes next -- **how much**, and by what
-- because the profile alone does not settle it. Three things decide what happens to a frame:

* the **strength**, which is the profile's own number: how much noisier this ISO is than that
  body's base ISO, as `1 - 1/ratio`;
* the **reach**, which is not in the profile at all but a constant next to the stage (eight passes
  of a [1 2 1]/4 at full resolution, so a radius of about two pixels);
* the **gate**, which is measured from the frame being developed (six times its own luma noise),
  so a textured frame is cleaned less than a flat one.

So this tool reports what the stage does to the picture it acts on (the linear one, where the
calibration measures) and to the print (the one you see), with the luma beside both as the control
that must not move.

    tools/denoise-amount.py                  # the 6D wedge
    tools/denoise-amount.py FOLDER           # any folder of flat frames, one per ISO
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab import bodies, calibrate                                    # noqa: E402
from filmlab.engine import Shipment, load_stocks, noise                   # noqa: E402
from filmlab.engine.develop import Develop, SCAN_KEY_DARKROOMS, Size      # noqa: E402
from filmlab.engine.frame import Frame                                    # noqa: E402

WEDGE = Path.home() / "workspace" / "wedges" / "6D" / "raw"
BASE = Path.home() / "workspace" / "wedges" / "6D"


def flat_band(a) -> tuple[float, float]:
    """(chroma, luma) of the fine band, on the quiet fifth of the frame's windows."""
    import numpy as np

    rgb = np.asarray(a, dtype=np.float32)
    luma = noise.LUMA[0] * rgb[..., 0] + noise.LUMA[1] * rgb[..., 1] + noise.LUMA[2] * rgb[..., 2]
    chroma = max(noise.fine_band(rgb[..., 0] - rgb[..., 1], percentile=20.0),
                 noise.fine_band(rgb[..., 2] - rgb[..., 1], percentile=20.0))
    return chroma, noise.fine_band(luma, percentile=20.0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", default=None)
    args = ap.parse_args(argv)

    frames_folder = Path(args.folder) if args.folder else WEDGE
    if not frames_folder.is_dir():
        print(f"\n  no flat frames in {frames_folder}\n")
        return 0

    stocks = {s.key: s for s in load_stocks()}
    look = stocks["kodachrome25"]           # the finest grain in the catalogue: the worst case
    table = Shipment(ROOT / "verification" / "tables-shipped").of(look)
    size = Size.LARGE

    profile = bodies.for_frame(sorted(frames_folder.glob("*.CR2"))[0])
    if profile is None:
        tmp = tempfile.mkdtemp(prefix="filmlab-amount-")
        os.environ["FILMLAB_BODIES"] = tmp
        profile = calibrate.calibrate(frames_folder, verbose=False)
        if profile is None:
            print(f"\n  nothing measurable in {frames_folder}\n")
            return 0
        print(f"\n  (no profile installed, so one was measured from {frames_folder})")
    print(f"\n  {profile.model}, base ISO {profile.base_iso:.0f};  {look.name} at {Size(size).name}")
    print(f"  the reach measured here: {noise.REACH[0]}x{noise.REACH[1]} (factor x passes), "
          f"gate {noise.EDGE_SIGMAS:.0f}x the frame's own luma noise\n")
    print(f"  {'ISO':>6} {'strength':>8} | {'linear chroma':>17} {'off':>5} | "
          f"{'print chroma':>17} {'off':>5} | {'luma drift':>10}")

    per_iso = {}
    for raw in sorted(frames_folder.glob("*.CR2")):
        frame = Frame(raw)
        d0 = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS)
        iso = d0.frame_iso()
        if iso is None or iso in per_iso:
            continue
        plan = profile.plan(iso)
        if plan is None:
            per_iso[iso] = None
            continue
        lin = d0.linear(size)
        before, luma_before = flat_band(lin)
        edge = noise.EDGE_SIGMAS * noise.luma_band(lin)
        after, luma_after = flat_band(noise.denoise_chroma(
            lin, strength=plan[0], factor=plan[1], times=plan[2], edge=edge))
        p0 = flat_band(d0.picture(size))
        d1 = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS, body=profile)
        p1 = flat_band(d1.picture(size))
        per_iso[iso] = (before, after, p0[0], p1[0])
        strength = plan[0]
        print(f"  {iso:>6.0f} {strength:>8.3f} | {before:>8.2f} -> {after:>6.2f} "
              f"{100 * (1 - after / before):>4.0f}% | {p0[0]:>8.2f} -> {p1[0]:>6.2f} "
              f"{100 * (1 - p1[0] / p0[0]) if p0[0] else 0.0:>4.0f}% | "
              f"{100 * (luma_after - luma_before) / luma_before:>+9.2f}%")

    taken = [v for v in per_iso.values() if v]
    if taken:
        print(f"\n  over the ladder: the linear chroma falls by "
              f"{100 * (1 - sum(v[1] for v in taken) / sum(v[0] for v in taken)):.0f}% on average, "
              f"the print's by "
              f"{100 * (1 - sum(v[3] for v in taken) / sum(v[2] for v in taken)):.0f}%")
        print("  The line above is what the profile settles; the reach and the gate are the two")
        print("  things it does not carry, and both are fixed for every body and every film.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
