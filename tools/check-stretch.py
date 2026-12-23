#!/usr/bin/env python3
"""Auto levels: the print's own black and white points stretched to the full range.

A print comes off filmlab with its whites at the finish table's own ceiling -- 238 on a real
frame, not 255 -- and a frame shot on a flat subject can sit in a band half that wide. A
printer sets the black point of the negative it was given and the white point of the same
negative, and that is all this stage is: `(v - black) * gain` on every channel through one
straight line, with the black and the gain taken from the picture's own luminance.

It is *not* mfilm's arithmetic and neither the camera nor the desktop has it, so it is off
unless asked for, and the claim this check makes first is that with it off the print is byte
for byte what it was before the stage existed -- a pin, not a tolerance.

    tools/check-stretch.py           # the identity, the mapping, the cap, and the flag
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# the stage is measured with no photographer's profile in play: the stretch is the print's own
os.environ["FILMLAB_BODIES"] = tempfile.mkdtemp(prefix="filmlab-stretch-nobody-")

import hashlib                                                        # noqa: E402
import shutil                                                        # noqa: E402
import subprocess                                                    # noqa: E402

import numpy as np                                                   # noqa: E402

from filmlab import folder                                           # noqa: E402
from filmlab.engine import Shipment, load_stocks                     # noqa: E402
from filmlab.engine.develop import (SCAN_KEY_DARKROOMS, STRETCH_CLIP,  # noqa: E402
                                    STRETCH_GAIN_MAX, Develop, Size)
from filmlab.engine.frame import Frame                               # noqa: E402

VERIFY = ROOT / "verification"
FRAME = VERIFY / "darkrooms" / "IMG_7794.CR2"
WEDGE = Path("/home/cedric/workspace/wedges/6D/raw/IMG_7522.CR2")
STOCKS = {s.key: s for s in load_stocks()}
SHIP = Shipment(VERIFY / "tables-shipped")

#: check-print.py's pin for this frame at Large, with no profile and no stretch: the stage is
#: off at the default, and this is the check that says so
PIN_LARGE = "e8867a2987112068"

good, bad = 0, 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global good, bad
    if ok:
        good += 1
    else:
        bad += 1
    print(f"  {'ok    ' if ok else 'FAILED'} {name}" + (f"   {detail}" if detail else ""))
    return ok


def luminance(img: np.ndarray) -> np.ndarray:
    a = img.astype(np.float64) / 255.0
    return (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]) * 255.0


def develop(raw, film="cinestill800t", **kw):
    look = STOCKS[film]
    return Develop(Frame(raw), look, SHIP.of(look), scan_key=SCAN_KEY_DARKROOMS, **kw)


def main() -> int:
    print("  ---- off is the print it always was ----")
    plain = develop(FRAME)
    off = develop(FRAME, stretch=False)
    a, b = plain.picture(Size.LARGE), off.picture(Size.LARGE)
    check("no stretch argument and stretch=False are the same call",
          np.array_equal(a, b))
    check(f"and IMG_7794 at Large is still the pinned print {PIN_LARGE}",
          hashlib.sha256(a.tobytes()).hexdigest().startswith(PIN_LARGE),
          hashlib.sha256(a.tobytes()).hexdigest()[:16])

    print("\n  ---- with it on, the levels are (black, gain) from the print's own luminance ----")
    on = develop(FRAME, stretch=True)
    small_off = plain.picture(Size.SMALL)
    small_on = on.picture(Size.SMALL)
    lo, gain = on.stretch_levels()
    y = luminance(small_off)
    p_lo, p_hi = np.percentile(y, [STRETCH_CLIP * 100.0, 100.0 - STRETCH_CLIP * 100.0])
    print(f"    black {lo:.3f} (the picture's own p{STRETCH_CLIP * 100:g} is {p_lo:.3f}), "
          f"gain {gain:.4f} (255 / ({p_hi:.2f} - {p_lo:.2f}))")
    check("the black point is the luminance below which STRETCH_CLIP of the picture lies",
          abs(lo - p_lo) < 1e-6, f"{lo:.4f} against {p_lo:.4f}")
    check("the gain takes that span's bright end to 255, or the cap, whichever is smaller",
          abs(gain - min(255.0 / (p_hi - p_lo), STRETCH_GAIN_MAX)) < 1e-9, f"{gain:.4f}")

    want = np.clip((small_off.astype(np.float32) - np.float32(lo)) * np.float32(gain)
                   + np.float32(0.5), 0, 255).astype(np.uint8)
    check("the screen print on is exactly clip(round((off - black) * gain))",
          np.array_equal(small_on, want))
    neutral = np.full((4, 4, 3), 120, np.uint8)
    carrier = develop(FRAME, stretch=True)
    carrier._levels = (lo, gain)
    g = carrier._stretched(neutral)
    check("a neutral pixel stays neutral (one scalar map, not a curve per channel)",
          bool((g[..., 0] == g[..., 1]).all() and (g[..., 1] == g[..., 2]).all()),
          f"120 -> {int(g[0, 0, 0])}")

    yy = luminance(small_on)
    q = np.percentile(yy, [0.1, 1, 50, 99, 99.9])
    print(f"    off: p0.1 {np.percentile(y, 0.1):>4.1f}  p50 {np.percentile(y, 50):>5.1f}  "
          f"p99 {np.percentile(y, 99):>5.1f}  p99.9 {np.percentile(y, 99.9):>5.1f}")
    print(f"    on:  p0.1 {q[0]:>4.1f}  p50 {q[2]:>5.1f}  p99 {q[3]:>5.1f}  p99.9 {q[4]:>5.1f}")
    # the map is one scalar line on each channel and the clipping is per channel, so the ends a
    # print reaches are its channels' own: a clipped channel takes its luminance down with it,
    # which is why the luminance percentiles above are reported and not asserted
    check("the print's brightest channel reaches 255", int(small_on.max()) == 255,
          f"off was {int(small_off.max())}")
    check("and its darkest reaches 0", int(small_on.min()) == 0, f"off was {int(small_off.min())}")
    check("the whites are within 2 of white on the luminance too (reported)", q[4] >= 253.0,
          f"{q[4]:.1f}")
    check("the median barely moves -- it is a stretch, not an exposure",
          abs(q[2] - np.percentile(y, 50)) < 3.0,
          f"{np.percentile(y, 50):.1f} -> {q[2]:.1f}")

    print("\n  ---- one set of levels for every size ----")
    fresh = develop(FRAME, stretch=True)
    fresh.picture(Size.SMALL)
    at_small = fresh.stretch_levels()
    fresh.picture(Size.LARGE)
    at_large = fresh.stretch_levels()
    check("Small and Large are cut by the same numbers, not each by its own",
          at_small == at_large, f"{at_small} against {at_large}")
    large_on = develop(FRAME, stretch=True).picture(Size.LARGE)
    check("and the Large print really did change",
          not np.array_equal(a, large_on))

    print("\n  ---- the cap, and nothing to stretch ----")
    flat = np.full((480, 720, 3), 100, np.uint8)
    band = np.clip(np.tile(np.linspace(98, 106, 720), (480, 1)), 0, 255)
    band = np.stack([band, band, band], axis=2).astype(np.uint8)
    ramp = np.tile(np.linspace(0, 255, 720), (480, 1))
    ramp = np.stack([ramp, ramp, ramp], axis=2).astype(np.uint8)
    d = develop(FRAME, stretch=True)
    check("a print with no spread at all is left alone", d._levels_of(flat) is None)
    got = d._levels_of(band)
    check(f"a narrow band is stretched no further than {STRETCH_GAIN_MAX:g}x",
          got is not None and abs(got[1] - STRETCH_GAIN_MAX) < 1e-6, f"{got}")
    got = d._levels_of(ramp)
    check("a print that already fills the range is left at gain 1 and black 0",
          got is not None and abs(got[1] - 1.0) < 0.01 and got[0] < 1.0, f"{got}")

    print("\n  ---- a flat frame is what the stage is for ----")
    if WEDGE.is_file():
        w = develop(WEDGE, "portra400", stretch=True)
        w_lo, w_gain = w.stretch_levels()
        wy = luminance(w.picture(Size.SMALL))
        print(f"    IMG_7522 (a flat target, Portra 400): black {w_lo:.2f}, gain {w_gain:.3f}; "
              f"p0.1 {np.percentile(wy, 0.1):.1f}  p99.9 {np.percentile(wy, 99.9):.1f}")
        check("a flat frame is stretched by more than 1.5x", w_gain > 1.5, f"{w_gain:.3f}")
        w_img = w.picture(Size.SMALL)
        check("and its print then reaches both ends",
              int(w_img.max()) == 255 and int(w_img.min()) == 0,
              f"max {int(w_img.max())} min {int(w_img.min())}")

    print("\n  ---- the flag reaches the CLI ----")
    out = Path(tempfile.mkdtemp(prefix="filmlab-stretch-cli-"))
    py = sys.executable
    r_off = subprocess.run([py, "-m", "filmlab", "--develop", str(FRAME), "--film", "cinestill800t",
                            "--print", "large", "--out", str(out / "off.jpg")],
                           capture_output=True, text=True, cwd=str(ROOT))
    r_on = subprocess.run([py, "-m", "filmlab", "--develop", str(FRAME), "--film", "cinestill800t",
                           "--print", "large", "--out", str(out / "on.jpg"), "--stretch"],
                          capture_output=True, text=True, cwd=str(ROOT))
    check("--develop --stretch runs", r_on.returncode == 0, r_on.stderr[-120:])
    check("and says so on its size line", "auto levels" in r_on.stdout, r_on.stdout.strip()[:90])
    check("the two files differ", (out / "off.jpg").read_bytes() != (out / "on.jpg").read_bytes(),
          f"{(out / 'off.jpg').stat().st_size} B against {(out / 'on.jpg').stat().st_size} B")
    r_plain = subprocess.run([py, "-m", "filmlab", "--develop", str(FRAME), "--film", "cinestill800t",
                              "--print", "large", "--out", str(out / "plain.jpg")],
                             capture_output=True, text=True, cwd=str(ROOT))
    check("and without the flag the file is the plain one, byte for byte",
          (out / "off.jpg").read_bytes() == (out / "plain.jpg").read_bytes())
    shutil.rmtree(out, ignore_errors=True)

    print("\n  ---- the flag reaches a worker ----")
    card = Path(tempfile.mkdtemp(prefix="filmlab-stretch-card-"))
    try:
        for n in (7794, 7795):
            shutil.copy(VERIFY / "darkrooms" / f"IMG_{n}.CR2", card / f"IMG_{n}.CR2")
        (card / "ROLL_042.TXT").write_text(
            "# ML film mode roll log (filmroll module)\nroll = 042\nfilm = cinestill800t\n"
            "exposures = 2\npush = 0\nloaded = 2026-12-06 09:00:00\n"
            "1 IMG_7794.CR2 09:01 f/2.8\n2 IMG_7795.CR2 09:02 f/2.8\n")
        plain_out = Path(tempfile.mkdtemp(prefix="filmlab-stretch-a-"))
        stretch_out = Path(tempfile.mkdtemp(prefix="filmlab-stretch-b-"))
        folder.process(card, out=plain_out, size=Size.SMALL, tables=VERIFY / "tables-shipped",
                       scan_key=SCAN_KEY_DARKROOMS, jobs=2)
        folder.process(card, out=stretch_out, size=Size.SMALL, tables=VERIFY / "tables-shipped",
                       scan_key=SCAN_KEY_DARKROOMS, jobs=2, stretch=True)
        a_prints = sorted(plain_out.rglob("*.jpg"))
        b_prints = sorted(stretch_out.rglob("*.jpg"))
        # the folder writes the prints and the contact sheet beside them, so the count is not 2
        check("a folder run with --stretch writes as many pictures as the plain run",
              len(b_prints) == len(a_prints) >= 2, f"{len(b_prints)} against {len(a_prints)}")
        if a_prints and b_prints:
            differed = sum(1 for x, y in zip(a_prints, b_prints) if x.read_bytes() != y.read_bytes())
            check("and the prints differ from the plain run's, which is what says the flag got there",
                  differed >= 2, f"{differed} of {len(a_prints)} files differ")
        shutil.rmtree(plain_out, ignore_errors=True)
        shutil.rmtree(stretch_out, ignore_errors=True)
    finally:
        shutil.rmtree(card, ignore_errors=True)

    print(f"\n  {'all good' if not bad else f'{bad} failed of {good + bad}'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
