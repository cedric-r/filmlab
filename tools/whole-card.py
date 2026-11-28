"""Every frame of the card, against Darkrooms' own print of it.

The 2 folder turned out to hold Darkrooms' output for all 161 frames, so the question "does the
port hold across films" can be answered on the whole set rather than five frames: one develop a
frame by this engine at Darkrooms' key, medium size for speed, against the reference averaged
down to that size with a box filter.

Two columns come out: the colour distance at the exposure the gate uses, and the film the frame
belongs to from the folder it was printed into. A per-stock summary at the end says which stocks
are at the gate and which are not, and the worst frames get named so they can be swept for their
own exposure afterwards.

    whole-card.py [--limit=N]
"""
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

W = Path('/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf')
PRINTS = W / '.ekko-tmp/cardprints'
RAWS = W / '.ekko-tmp/card/100CANON'
REPO = Path('/home/cedric/workspace/filmlab')
sys.path.insert(0, str(REPO))

from filmlab.engine import Shipment, load_stocks                                  # noqa: E402
from filmlab.engine.develop import Develop, Size, SCAN_KEY_DARKROOMS              # noqa: E402
from filmlab.engine.frame import Frame                                            # noqa: E402
from filmlab.engine.measure import de2000, srgb_to_lab                            # noqa: E402
from filmlab.engine.table import SHIPPED                                          # noqa: E402

FILM_OF = {"neopan1600": "neopan1600", "cinestill800t": "cinestill800t",
           "portra400": "portra400", "tmaxp3200": "tmax3200", "trix400": "trix400"}
NUMBER = re.compile(r"IMG_(\d{4,})")
LOOKS = {s.key: s for s in load_stocks()}
SHIPMENT = Shipment(SHIPPED)


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    bw, bh = w // 20, h // 15
    return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                     for y in range(0, 15 * bh, bh) for x in range(0, 20 * bw, bw)])


def film_of(folder: str) -> str | None:
    for token, key in FILM_OF.items():
        if token in folder.replace(' ', '').lower():
            return key
    return None


def main(argv: list[str]) -> int:
    limit = next((int(a.split('=')[1]) for a in argv if a.startswith('--limit=')), 10 ** 6)
    rows = []
    for path in sorted(PRINTS.rglob('*_IMG_*.jpg')):
        folder = path.parent.name
        number = NUMBER.search(path.name).group(1)
        film = film_of(folder)
        raw = RAWS / f'IMG_{number}.CR2'
        if film is None or not raw.is_file():
            continue
        rows.append((number, film, folder, path, raw))
    rows = rows[:limit]
    print(f"\n  {len(rows)} frames of the card, each against Darkrooms' own print of itself")
    print(f"  medium size, Darkrooms' key, at the gate's exposure (+0.0 EV)\n")

    out = []
    for i, (number, film, folder, path, raw) in enumerate(rows, 1):
        try:
            want = np.asarray(Image.open(path).convert('RGB'))
            h, w = want.shape[:2]
            ref = np.asarray(Image.fromarray(want).resize((w // 3, h // 3), Image.BOX),
                             dtype=np.float32)
            look = LOOKS[film]
            fr = Frame(raw)
            mine = Develop(fr, look, SHIPMENT.of(look),
                           scan_key=SCAN_KEY_DARKROOMS).picture(Size.MEDIUM).astype(np.float32)
            if mine.shape != ref.shape:
                print(f"  {number} {film}: shape {mine.shape} vs {ref.shape}, skipped")
                continue
            d = de2000(srgb_to_lab(blocks(mine)), srgb_to_lab(blocks(ref)))
            out.append((number, film, float(d.mean()), float(d.max())))
        except Exception as exc:                                   # a bad frame must not stop the run
            print(f"  {number} {film}: {type(exc).__name__} {exc}")
            continue
        if i % 20 == 0:
            print(f"    ... {i} of {len(rows)}, this one {film} {out[-1][2]:.2f}"
                  if out else f"    ... {i} of {len(rows)}")

    tsv = W / '.ekko-tmp/whole-card.tsv'
    with tsv.open('w') as fh:
        fh.write("frame\tfilm\tmean\tworst\n")
        for r in out:
            fh.write(f"{r[0]}\t{r[1]}\t{r[2]:.4f}\t{r[3]:.4f}\n")
    print(f"\n  wrote {tsv.name}")

    print(f"\n  {'film':16s} {'n':>4s} {'median':>8s} {'p90':>8s} {'worst':>8s}")
    for film in sorted({r[1] for r in out}):
        d = np.array([r[2] for r in out if r[1] == film])
        print(f"  {film:16s} {len(d):4d} {np.median(d):8.3f} {np.percentile(d, 90):8.3f} "
              f"{d.max():8.3f}")
    all_d = np.array([r[2] for r in out])
    print(f"\n  all frames: median {np.median(all_d):.3f}, p90 {np.percentile(all_d, 90):.3f}, "
          f"worst {all_d.max():.3f}; {int((all_d <= 0.5).sum())} of {len(all_d)} at the gate")
    print("\n  the ten furthest out:")
    for number, film, mean, worst in sorted(out, key=lambda r: -r[2])[:10]:
        print(f"    IMG_{number}  {film:14s} mean {mean:.3f}  worst block {worst:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))