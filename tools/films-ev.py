"""Exposure or colour? Sweep the exposure on the two films that are furthest out.

Portra 400 reads 4.7 dE2000 against Darkrooms' own print at the gate's exposure and Tri-X 400
1.07. If a small exposure shift brings them in, the port's problem is the scanner key moving per
stock, which is one constant. If it does not, the problem is colour -- the stock's shipped table
against the one Darkrooms uses -- and Tri-X is the interesting case of the two, because Tri-X is
one of the five stocks whose table filmlab *mixes* from the look rather than shipping baked.

Run through the engine rather than the CLI, because the CLI has no exposure flag at all: only
`Develop(ev=...)` and the panel have one. That is itself worth fixing in the CLI.

Measured at Medium for speed, against Darkrooms' own Full print averaged down to that size with
a box filter. Resampling moves the numbers a little; it does not move which rung the minimum is
on.

    films-ev.py
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

W = Path('/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf')
OUT = W / '.ekko-tmp/films'
RAWS = W / '.ekko-tmp/card/100CANON'
REPO = Path('/home/cedric/workspace/filmlab')
sys.path.insert(0, str(REPO))

from filmlab.engine import Shipment, load_stocks                                  # noqa: E402
from filmlab.engine.develop import Develop, Size, SCAN_KEY_DARKROOMS              # noqa: E402
from filmlab.engine.frame import Frame                                            # noqa: E402
from filmlab.engine.measure import de2000, srgb_to_lab                            # noqa: E402
from filmlab.engine.table import SHIPPED                                          # noqa: E402

RUNGS = (-0.4, -0.2, 0.0, 0.2, 0.4)
LOOKS = {s.key: s for s in load_stocks()}
SHIPMENT = Shipment(SHIPPED)


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    bw, bh = w // 20, h // 15
    return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                     for y in range(0, 15 * bh, bh) for x in range(0, 20 * bw, bw)])


def run(frame_no: str, film: str, theirs: str) -> None:
    want = np.asarray(Image.open(OUT / theirs).convert('RGB'))
    h, w = want.shape[:2]
    want_small = np.asarray(Image.fromarray(want).resize((w // 3, h // 3), Image.BOX),
                            dtype=np.float32)
    frame = Frame(RAWS / f'IMG_{frame_no}.CR2')
    look = LOOKS[film]
    print(f"\n  {film}, frame {frame_no} — exposure swept at Medium against Darkrooms' own print")
    print(f"  {'EV':>6s} {'mean dE2000':>12s} {'worst block':>12s}")
    best = None
    for ev in RUNGS:
        dev = Develop(frame, look, SHIPMENT.of(look), scan_key=SCAN_KEY_DARKROOMS, ev=ev)
        mine = dev.picture(Size.MEDIUM).astype(np.float32)
        if mine.shape != want_small.shape:
            print(f"  {ev:+6.1f} different size: ours {mine.shape}, theirs {want_small.shape}")
            continue
        d = de2000(srgb_to_lab(blocks(mine)), srgb_to_lab(blocks(want_small)))
        print(f"  {ev:+6.1f} {d.mean():12.3f} {d.max():12.3f}")
        if best is None or float(d.mean()) < best[1]:
            best = (ev, float(d.mean()))
    if best:
        print(f"  best rung {best[0]:+.1f} EV at {best[1]:.3f} dE2000")


for number, film, theirs in (("7935", "portra400", "01_IMG_7935.jpg"),
                             ("7828", "trix400", "01_IMG_7828.jpg")):
    run(number, film, theirs)