"""How much brighter is DxO than ours, in stops, and is it an exposure or a lift?

Cedric, looking at the DxO T-MAX 3200 prints against ours: "it seems to brighten the photos a
bit, maybe 1/3 or 2/3 stop". That is measurable, and it matters for reading the dE column I
quoted earlier -- a block dE2000 is L*, a*, b*, and a brightness offset alone produces a dE
of several units, so "close" and "dE 4 to 18" are not in conflict if the offset is the whole
of it.

The estimate: each print's sRGB codes are turned back into linear light, and the *median* of
the linear luma gives the mid-tone exposure. The ratio of two medians in log2 is stops. The
percentiles either side say what kind of difference it is: a *constant* stop gap at every
percentile is an exposure, and a gap that widens towards the shadows is a lift (a black point
or a contrast change). Darkrooms is measured the same way as a control -- our tone was fitted
to it, so it should read about zero.

    brightness-check.py OURS_DIR OTHER_DIR [...] [--frames=N]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

NUMBER = re.compile(r"IMG_(\d{4,})")
PERCENTILES = (1, 5, 25, 50, 75, 95, 99)


def to_linear(a: np.ndarray) -> np.ndarray:
    """sRGB codes (0-255) to linear light."""
    x = a.astype(np.float32) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_luma(path: Path, half: bool = True) -> np.ndarray:
    with Image.open(path) as im:
        if half:
            try:
                im.draft("RGB", (im.size[0] // 2, im.size[1] // 2))
            except Exception:
                pass
        a = np.asarray(im.convert("RGB"))
    if a.dtype == np.uint16 or a.max() > 255:
        a = a / np.float32(257.0)
    lin = to_linear(a.astype(np.float32))
    # Rec.709 weights on the *linear* values: the exposure of the light, not of the codes
    return (0.2126 * lin[:, :, 0] + 0.7152 * lin[:, :, 1] + 0.0722 * lin[:, :, 2]).ravel()


def index(folder: Path) -> dict[str, Path]:
    found = {}
    for p in sorted(folder.glob("*")):
        m = NUMBER.search(p.name)
        if m and p.is_file() and "contact" not in p.name.lower():
            found.setdefault(m.group(1), p)
    return found


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    limit = next((int(a.split("=")[1]) for a in argv if a.startswith("--frames=")), 10)
    if len(args) < 2:
        print(__doc__)
        return 2
    ours, others = Path(args[0]), [Path(a) for a in args[1:]]
    mine = index(ours)
    common = set(mine)
    sets = [(p.name, index(p)) for p in others]
    for _, idx in sets:
        common &= set(idx)
    numbers = sorted(common)[:limit]
    if not numbers:
        print("  no shared frames")
        return 1

    print(f"\n  {len(numbers)} frames, mid-tone exposure against ours, in stops")
    print(f"  ours: {ours.name}")
    headers = [n for n, _ in sets]
    print(f"\n  {'frame':11s} " + " ".join(f"{h[:20]:>22s}" for h in headers))
    print(f"  {'':11s} " + " ".join(f"{'median  p25   p95  spread':>22s}" for _ in headers))
    table = {h: np.zeros(len(PERCENTILES)) for h in headers}
    for number in numbers:
        base = linear_luma(mine[number])
        pb = np.percentile(base, PERCENTILES)
        line = f"  IMG_{number:7s}"
        for h, idx in sets:
            oth = np.percentile(linear_luma(idx[number]), PERCENTILES)
            stops = np.log2(oth / np.maximum(pb, 1e-9))
            table[h] += stops
            mid = stops[PERCENTILES.index(50)]
            line += (f" {mid:8.2f} {stops[PERCENTILES.index(25)]:5.2f} "
                     f"{stops[PERCENTILES.index(95)]:5.2f} "
                     f"{stops.max() - stops.min():6.2f}")
        print(line)
    print()
    for h in headers:
        m = table[h] / len(numbers)
        kind = ("an exposure: the same gap at every percentile" if m.max() - m.min() < 0.25
                else "a lift or contrast change: the gap widens towards the shadows")
        print(f"  {h}: median {m[PERCENTILES.index(50)]:+.2f} stops "
              f"(p25 {m[PERCENTILES.index(25)]:+.2f}, p95 {m[PERCENTILES.index(95)]:+.2f}) "
              f"-> {kind}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
