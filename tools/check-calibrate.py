"""The calibration's own check: does the measurement measure, and does the profile behave?

The end-to-end test -- a folder of frames becoming a profile -- is the wedge on the 6D, run
below when it is here. What is checked without it is everything that would quietly go wrong:

  * the estimator, on arrays whose noise is known: a flat field at sigma 20 must come back as
    20, and a field with an edge in it must report the *floor* rather than the edge;
  * the profile's arithmetic: interpolation in log2 between measured ISOs, both ends held rather
    than extrapolated, base ISO left exactly alone, and the strength rising with the ratio;
  * the refusals: one ISO is not a curve, and a folder of files with no camera or ISO in them is
    not a measurement;
  * the round trip through the file, which is what a later run reads.

    check-calibrate.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab import calibrate                                                        # noqa: E402
from filmlab.bodies import Profile, load                                               # noqa: F401
from filmlab.engine import noise                                                      # noqa: E402

WEDGE = Path.home() / "workspace/wedges/6D/raw"
problems: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok      ' if ok else 'FAILED  '} {name:44} {detail}")
    if not ok:
        problems.append(name)


def main() -> int:
    rng = np.random.default_rng(4)
    print("\n  the estimator, on noise whose size is known")
    for sigma in (5.0, 20.0, 80.0):
        field = (np.full((1200, 1200), 1000.0, dtype=np.float32)
                 + rng.normal(0, sigma, (1200, 1200))).astype(np.float32)
        got = noise.fine_band(field)
        check(f"a flat field at sigma {sigma:.0f} reads {got:6.2f}", abs(got - sigma) < 0.06 * sigma,
              f"{100 * (got - sigma) / sigma:+.1f}% (a 3x3 box leaves sqrt(1-1/9) of it)")

    # A photograph is not one noise level: it has quiet places and busy ones, and the estimator
    # has to report the quiet ones. Building this test took four tries, and each failure was the
    # same lesson from a new side: a *constant* bright band is invisible to a high-pass measure
    # (the box explains it perfectly), and a *boundary* is only seen by a window that straddles
    # it -- so a field whose right-hand part is simply noisier is the construction that cannot
    # fool itself. Three quarters at sigma 200, one quarter at sigma 20: the median reports the
    # busy part and the quiet fifth reports the floor.
    field = np.empty((4000, 4000), dtype=np.float32)
    field[:, :1200] = 1000.0 + rng.normal(0, 20, (4000, 1200))
    field[:, 1200:] = 1000.0 + rng.normal(0, 200, (4000, 2800))
    at_50 = noise.fine_band(field, percentile=50.0)
    at_20 = noise.fine_band(field, percentile=20.0)
    check("a busy frame reports its quiet floor, not its busiest part",
          at_20 < 0.5 * at_50 and abs(at_20 - 18.9) < 6.0,
          f"20th percentile {at_20:6.2f} (the floor) against the median {at_50:6.2f} (the noise)")

    print("\n  the profile's arithmetic")
    profile = Profile(model="Test Body", measured={
        "100": {"luma": 4.0, "rg": 20.0, "bg": 19.0, "rel": 0.030, "frames": 2},
        "800": {"luma": 11.0, "rg": 54.0, "bg": 52.0, "rel": 0.081, "frames": 1},
        "12800": {"luma": 46.0, "rg": 222.0, "bg": 216.0, "rel": 0.334, "frames": 1}})
    check("base ISO is left exactly alone", profile.plan(100) is None)
    check("no ISO at all means no plan", profile.plan(None) is None)
    mid = profile.at(3200)
    expected = (0.081 + 0.334) / 2      # 3200 is the geometric mean of 800 and 12800,
                                        # so the log2 interpolation lands halfway
    check("an unmeasured ISO interpolates in log2 between its neighbours",
          abs(mid["rel"] - expected) < 0.02, f"rel {mid['rel']:.3f}, log2-interpolated {expected:.3f}")
    top = profile.at(102400)
    check("above the last measured ISO the top one is held, not extrapolated",
          top["rel"] == profile.measured["12800"]["rel"])
    strength = profile.plan(12800)[0]
    check("the strength rises with the ratio", 0.85 < strength < 0.95,
          f"1 - 1/(0.334/0.030) = {strength:.3f}")

    print("\n  the file it writes")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["FILMLAB_BODIES"] = tmp
        path = profile.save()
        back = load("Test Body")
        check("a saved profile loads again", back is not None and back.model == "Test Body",
              str(path.name))
        check("...with the same numbers", back is not None
              and back.measured["800"]["rel"] == profile.measured["800"]["rel"])
        data = json.loads(path.read_text())
        check("...as JSON a human can read", data["version"] == 1 and "measured" in data)

    print("\n  the refusals")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["FILMLAB_BODIES"] = tmp
        empty = Path(tmp) / "frames"
        empty.mkdir()
        check("an empty folder is not a measurement", calibrate.calibrate(empty, verbose=False) is None)
        junk = empty / "not-a-raw.CR2"
        junk.write_bytes(b"not a camera")
        check("a folder of files with no camera in them is not either",
              calibrate.calibrate(empty, verbose=False) is None)

    if WEDGE.is_dir():
        print("\n  end to end, on the 6D wedge (his own ten flat frames)")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["FILMLAB_BODIES"] = tmp
            got = calibrate.calibrate(WEDGE, verbose=False)
            check("a calendar of ten frames becomes a profile", got is not None
                  and len(got.measured) == 9, f"{len(got.measured) if got else 0} ISOs")
            if got:
                chroma = [got.measured[k]["rel"] for k in sorted(got.measured, key=float)]
                check("...whose chroma rises with ISO", all(b > a for a, b in zip(chroma, chroma[1:])),
                      f"{chroma[0]:.4f} -> {chroma[-1]:.4f}")
                check("...and whose base ISO is its lowest", got.base_iso == 100.0)
    else:
        print(f"\n  (the wedge is not here, so the end-to-end path is not run)")

    print()
    if problems:
        print(f"  {len(problems)} problem(s): " + "; ".join(problems))
        return 1
    print("  all good: the measurement measures, the profile interpolates and refuses, and the")
    print("  file it writes is the one a later run reads")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
