"""Sweep the glow's cell and score it against Darkrooms' own print, on two frames.

The score is the halo gap: after removing the frame's mean difference, how much brighter is the
neighbourhood of a highlight in one than the other, by distance. Zero everywhere is the fit.
The frame's colour distance is reported beside it, because narrowing the glow concentrates the
light and must not be allowed to wreck the tone that took a day to match.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

W = Path('/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf')
K = W / '.ekko-tmp/kat3'
REPO = Path('/home/cedric/workspace/filmlab')
THEIRS = K / 'Nov1127 TMAXP3200'
RAWS = K / 'raw'
FRAMES = ('7952', '7953')


def find(folder: Path, number: str) -> Path:
    """The print of a frame, whatever prefix or suffix its folder gives it."""
    hits = sorted(folder.glob(f'*IMG_{number}*.jpg'))
    return hits[0] if hits else folder / f'IMG_{number}.jpg'


def develop(step: int, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    if all((out / f'IMG_{n}.jpg').is_file() for n in FRAMES):
        print(f'  step {step}: already developed')
        return
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', FILMLAB_GLOW_STEP=str(step))
    for number in FRAMES:
        found = list(RAWS.glob(f'*{number}*.CR2'))
        if not found:
            print(f'  no raw for {number}')
            return
        subprocess.run([str(REPO / '.venv/bin/filmlab'), '--develop', str(found[0]),
                        '--film', 'tmax3200', '--print', 'full', '--key', 'darkrooms',
                        '--quality', '100', '--out', str(out / f'IMG_{number}.jpg')],
                       env=env, check=True, capture_output=True)


def luma(path: Path):
    with Image.open(path) as im:
        a = np.asarray(im.convert('RGB'), dtype=np.float32)
        long_side = max(im.size)
    return 0.2126 * a[:, :, 0] + 0.7152 * a[:, :, 1] + 0.0722 * a[:, :, 2], long_side


def gap(theirs: Path, ours: Path) -> float:
    """The halo gap's peak magnitude, in levels — the number a fit drives to zero."""
    sys.path.insert(0, str(W))
    import importlib.util
    spec = importlib.util.spec_from_file_location('hg', W / 'halo-gap.py')
    hg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hg)
    out = []
    for number in FRAMES:
        Lt, long_side = luma(find(theirs, number))
        Lo, _ = luma(find(ours, number))
        d = Lt - Lo
        d = d - d.mean()
        bright = Lt >= np.quantile(Lt, 1.0 - 0.005)
        out.append(hg.shells(d, bright, (36.0 * 1000.0) / long_side))
    return float(np.nanmax(np.abs(np.nanmedian(np.array(out), axis=0))))


def colour_distance(ours: Path) -> float:
    """Block dE2000 on one frame against Darkrooms' own print of it."""
    sys.path.insert(0, str(REPO))
    from filmlab.engine.measure import de2000, srgb_to_lab
    with Image.open(find(THEIRS, '7952')) as im:
        a = np.asarray(im.convert('RGB'), dtype=np.float32)
    with Image.open(find(ours, '7952')) as im:
        b = np.asarray(im.convert('RGB'), dtype=np.float32)

    def blocks(a):
        h, w = a.shape[:2]
        bw, bh = w // 20, h // 15
        return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                         for y in range(0, 15 * bh, bh) for x in range(0, 20 * bw, bw)])
    return float(de2000(srgb_to_lab(blocks(a)), srgb_to_lab(blocks(b))).mean())


print(f"\n  the glow's cell, swept on IMG_{FRAMES[0]} and {FRAMES[1]} at Full, quality 100")
print(f"  halo gap is the peak of |Darkrooms - ours| around a highlight, in levels; 0 is a fit")
print(f"\n  {'cell (screen px)':>16s} {'cell at Full':>13s} {'halo gap':>10s} {'dE2000':>8s}")
best = None
for step in (4, 3, 2):
    out = K / f'glow-{step}'
    develop(step, out)
    if not (out / f'IMG_{FRAMES[0]}.jpg').is_file():
        print(f"  {step:16d} could not develop")
        continue
    g = gap(K / 'Nov1127 TMAXP3200', out)
    de = colour_distance(out)
    print(f"  {step:16d} {step * 50.0:11.0f} µm {g:10.2f} {de:8.2f}")
    if best is None or g < best[1]:
        best = (step, g, de)
print(f"\n  the fit is step {best[0]} (a {best[0] * 50} µm cell at Full): halo gap {best[1]:.2f}, "
      f"colour {best[2]:.2f} dE2000")