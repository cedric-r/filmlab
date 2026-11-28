"""Does the port hold across films, or only for T-MAX P3200?

The 3 folder is one stock. The 2 folder carries six (Neopan 1600 five rolls, CineStill 800T two,
T-MAX P3200 three, Tri-X 400, Delta 3200, Kodachrome 200) and Darkrooms' own Full prints for five
of them. So: one frame a stock, developed by this engine at Darkrooms' key, Full, quality 100,
measured against the print sitting in the folder.

Same metric as the gate: dE2000 over block means, 20 by 15 blocks, mean and worst block. The
gate's limit is 0.5 on the mean and 2.0 on the worst.
"""
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

W = Path('/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf')
OUT = W / '.ekko-tmp/films'
RAWS = W / '.ekko-tmp/card/100CANON'
REPO = Path('/home/cedric/workspace/filmlab')

import sys
sys.path.insert(0, str(REPO))
from filmlab.engine.measure import de2000, srgb_to_lab          # noqa: E402

CASES = [
    ("CineStill 800T", "01_IMG_7794.jpg", "cinestill800t", "7794"),
    ("Neopan 1600", "01_IMG_7804.jpg", "neopan1600", "7804"),
    ("Portra 400", "01_IMG_7935.jpg", "portra400", "7935"),
    ("T-MAX P3200", "01_IMG_7899.jpg", "tmax3200", "7899"),
    ("Tri-X 400", "01_IMG_7828.jpg", "trix400", "7828"),
]


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    bw, bh = w // 20, h // 15
    return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                     for y in range(0, 15 * bh, bh) for x in range(0, 20 * bw, bw)])


print("\n  five stocks, one frame each, Full, Darkrooms' key, against Darkrooms' own print")
print(f"  {'film':16s} {'frame':7s} {'mean dE2000':>12s} {'worst block':>12s}  verdict")
for label, theirs, film, number in CASES:
    want = OUT / theirs
    raw = RAWS / f"IMG_{number}.CR2"
    mine = OUT / f"ours_{number}.jpg"
    if not (want.is_file() and raw.is_file()):
        print(f"  {label:16s} {number:7s} missing: {'print' if not want.is_file() else 'raw'}")
        continue
    if not mine.is_file():
        subprocess.run([str(REPO / '.venv/bin/filmlab'), '--develop', str(raw), '--film', film,
                        '--print', 'full', '--key', 'darkrooms', '--quality', '100',
                        '--out', str(mine)], check=True, capture_output=True,
                       env={'QT_QPA_PLATFORM': 'offscreen', 'PATH': '/usr/bin:/bin'})
    a = np.asarray(Image.open(want).convert('RGB'), dtype=np.float32)
    b = np.asarray(Image.open(mine).convert('RGB'), dtype=np.float32)
    if a.shape != b.shape:
        print(f"  {label:16s} {number:7s} different size: theirs {a.shape}, ours {b.shape}")
        continue
    d = de2000(srgb_to_lab(blocks(a)), srgb_to_lab(blocks(b)))
    ok = d.mean() <= 0.5 and d.max() <= 2.0
    print(f"  {label:16s} {number:7s} {d.mean():12.3f} {d.max():12.3f}  "
          f"{'OK' if ok else 'DIFFERS'}")
print()