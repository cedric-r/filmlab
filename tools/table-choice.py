"""Which table matches Darkrooms, per stock: the shipped bake or the one mixed from the look?

Portra 400 answers emphatically for the mix -- 4.685 dE shipped against 0.612 mixed on the same
frame -- which means the release's baked table for that stock is not the one Darkrooms develops
with, whatever the other 62 are. That is a question the project answered once, wholesale ("63 of
68 ship baked"), when it had no Darkrooms print to check against. Now it has five.

One frame a stock, medium, Darkrooms' key, the gate's metric, both tables.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

W = Path('/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf')
RAWS = W / '.ekko-tmp/card/100CANON'
PRINTS = W / '.ekko-tmp/cardprints'
REPO = Path('/home/cedric/workspace/filmlab')
sys.path.insert(0, str(REPO))

from filmlab.engine import Shipment, load_stocks                                  # noqa: E402
from filmlab.engine.develop import Develop, Size, SCAN_KEY_DARKROOMS              # noqa: E402
from filmlab.engine.frame import Frame                                            # noqa: E402
from filmlab.engine.measure import de2000, srgb_to_lab                            # noqa: E402
from filmlab.engine.table import SHIPPED, Table                                   # noqa: E402

CASES = [
    ("cinestill800t", "7794", "Nov1123 CineStill800T/01_IMG_7794.jpg"),
    ("neopan1600", "7804", "Nov1123 Neopan1600/01_IMG_7804.jpg"),
    ("portra400", "7935", "Nov1125 Portra400/01_IMG_7935.jpg"),
    ("tmax3200", "7899", "Nov1125 TMAXP3200 2/01_IMG_7899.jpg"),
    ("trix400", "7828", "Nov1125 TriX400/01_IMG_7828.jpg"),
]
LOOKS = {s.key: s for s in load_stocks()}
SHIPMENT = Shipment(SHIPPED)


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    bw, bh = w // 20, h // 15
    return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                     for y in range(0, 15 * bh, bh) for x in range(0, 20 * bw, bw)])


print("\n  which table, per stock, against Darkrooms' own print (medium, darkrooms' key)")
print(f"  {'film':15s} {'frame':7s} {'shipped bake':>13s} {'look-mixed':>11s}   the one Darkrooms matches")
for film, number, rel in CASES:
    want = np.asarray(Image.open(PRINTS / rel).convert('RGB'))
    h, w = want.shape[:2]
    ref = np.asarray(Image.fromarray(want).resize((w // 3, h // 3), Image.BOX), dtype=np.float32)
    look = LOOKS[film]
    fr = Frame(RAWS / f'IMG_{number}.CR2')
    scores = {}
    for label, table in (("shipped", SHIPMENT.of(look)), ("mixed", Table.mixed(look))):
        mine = Develop(fr, look, table, scan_key=SCAN_KEY_DARKROOMS).picture(Size.MEDIUM).astype(np.float32)
        scores[label] = float(de2000(srgb_to_lab(blocks(mine)), srgb_to_lab(blocks(ref))).mean())
    winner = "shipped" if scores["shipped"] <= scores["mixed"] else "mixed"
    print(f"  {film:15s} {number:7s} {scores['shipped']:13.3f} {scores['mixed']:11.3f}   {winner}")