"""What exposure each frame wants, against the photographer's own print.

A reading, not a gate. It finds the exposure at which filmlab's print comes closest to
Darkrooms' own on each frame of roll 096, and reports what that optimum does as the
frame's own key moves.

It exists because of a contradiction the gate cannot hold: the key correction that takes
the dark frames from 0.64 to 0.30 makes the bright ones worse by the same amount. No
single constant can do that in both directions, so the question is whether Darkrooms
*shifts* the exposure or *flattens* it -- and the answer is the shape of the optimum
against the frame's own scanner EV. A line with a slope is flattening; a plateau or a
kink at one end is a clamp.

Exposure is applied in the linear picture, before anything the size decides, so the
optimum is found at Large and the reference is Darkrooms' Full print brought down to
that size. Resampling moves the numbers a little; it does not move where the minimum is.

    tools/sweep-exposure.py [--size large] [--frames 7794,7796,...]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import load_stocks                       # noqa: E402
from filmlab.engine.develop import (SCAN_KEY_DARKROOMS, Develop, Size,  # noqa: E402
                                    size_of)
from filmlab.engine.frame import Frame                       # noqa: E402
from filmlab.engine.measure import compare                   # noqa: E402

HERE = ROOT / "verification" / "darkrooms"
FILM = "cinestill800t"

# coarse, then fine: the correction the key implies is a sixteenth of a stop, and a
# frame that wants more than the engine's clamp allows wants a lot more
COARSE = (-0.4, -0.2, -0.1, 0.0, 0.1, 0.2, 0.4, 0.8)
FINE_STEP = 0.05
FINE = 3


def want_for(number: int, size: Size, ours_shape) -> np.ndarray | None:
    """Darkrooms' Full print, brought to the size being compared."""
    full = HERE / f"IMG_{number}-full-filmrolllab.jpg"
    if not full.is_file():
        return None
    img = Image.open(full).convert("RGB")
    w, h = ours_shape[1], ours_shape[0]
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    return np.asarray(img)


def sweep(number: int, look, size: Size, offsets) -> tuple | None:
    raw = HERE / f"IMG_{number}.CR2"
    if not raw.is_file():
        return None
    frame = Frame(raw)
    key, scanner_ev = frame.scanner(frame._sums(), SCAN_KEY_DARKROOMS)
    rows = []
    want = None
    for off in offsets:
        rgb = Develop(Frame(raw), look, None, scan_key=SCAN_KEY_DARKROOMS,
                      ev=off).picture(size)
        if want is None:
            want = want_for(number, size, rgb.shape)
            if want is None or want.shape != rgb.shape:
                return None
        mean, worst = compare(rgb, want, (30, 20))
        rows.append((off, mean, worst))
    best = min(rows, key=lambda r: r[1])
    return key, scanner_ev, rows, best


def main(argv: list[str]) -> int:
    size = Size.LARGE
    wanted = None
    for i, a in enumerate(argv):
        if a == "--size" and i + 1 < len(argv):
            size = size_of(argv[i + 1])
        elif a == "--frames" and i + 1 < len(argv):
            wanted = [int(x) for x in argv[i + 1].split(",")]

    look = next(l for l in load_stocks() if l.key == FILM)
    numbers = wanted or [7794, 7796, 7797, 7800, 7801, 7802, 7798]
    print(f"\n  roll 096, {look.name}, swept at {Size(size).name} against Darkrooms' "
          f"own Full print\n")

    results = []
    for n in numbers:
        coarse = sweep(n, look, size, COARSE)
        if coarse is None:
            print(f"  IMG_{n}: its files are not here")
            continue
        key, sev, rows, (best_off, _, _) = coarse
        fine = sweep(n, look, size, tuple(best_off + i * FINE_STEP
                                          for i in range(-FINE, FINE + 1)))
        _, _, frows, (foff, fmean, fworst) = fine
        results.append((n, key, sev, foff, fmean))
        shape = "  ".join(f"{o:+.2f}:{m:5.3f}" for o, m, _ in rows)
        print(f"  IMG_{n}  key {key:.4f}  scanner {sev:+.3f} EV")
        print(f"    coarse   {shape}")
        print(f"    best     {foff:+.2f} EV  mean {fmean:.3f} worst {fworst:.3f}")
        print()

    if len(results) < 3:
        print("  not enough frames read to say anything about the shape")
        return 1

    x = np.array([r[2] for r in results])
    y = np.array([r[3] for r in results])
    slope, intercept = np.polyfit(x, y, 1)
    fit = intercept + slope * x
    ss_res = float(((y - fit) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum()) or 1.0
    print(f"  the exposure each frame wants, against its own scanner EV:")
    for n, key, sev, off, mean in results:
        print(f"    IMG_{n}  scanner {sev:+.3f} EV  wants {off:+.2f}  "
              f"so the correction is {off:+.3f}")
    print(f"\n  least squares: wants = {intercept:+.3f} {slope:+.3f} x scanner EV"
          f"   (r2 {1 - ss_res / ss_tot:.2f})")
    if slope < -0.1:
        print("  a negative slope: Darkrooms flattens the exposure rather than")
        print("  shifting it -- the frames it exposes hardest want less than its own")
        print("  key says, and the ones it exposes least want more.")
    elif abs(slope) <= 0.1:
        print("  no slope: the correction is the same on every frame, so the key is a")
        print("  constant and what the roll reads is something else entirely.")
    else:
        print("  a positive slope, which is the opposite of flattening -- look again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
