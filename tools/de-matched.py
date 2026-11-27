"""The colour distance after matching exposure, because a block dE cannot see the difference.

A dE2000 over block means is L*, a*, b*. A rendering that is one stop brighter differs in L*
by six to twelve everywhere and reads as a dE of five to eighteen -- which is exactly what I
quoted for DxO against Darkrooms, and exactly what Cedric's "it is close, but DxO brightens a
bit" says is the wrong conclusion. So: the mid-tone exposure is measured in linear light,
that factor is taken out of the renderings, and the dE is taken again. What is left is colour.

    de-matched.py OURS_DIR OTHER_DIR [--frames=N]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, "/home/cedric/workspace/filmlab")
from filmlab.engine.measure import de2000, srgb_to_lab          # noqa: E402

NUMBER = re.compile(r"IMG_(\d{4,})")


def to_linear(a: np.ndarray) -> np.ndarray:
    x = a.astype(np.float32) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def load(path: Path):
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    if a.max() > 255:
        a /= np.float32(257.0)
    return a


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    bw, bh = w // 30, h // 20
    return np.stack([a[y:y + bh, x:x + bw].reshape(-1, 3).mean(0)
                     for y in range(0, 20 * bh, bh)
                     for x in range(0, 30 * bw, bw)])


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
    ours, other = Path(args[0]), Path(args[1])
    mine, theirs = index(ours), index(other)
    numbers = sorted(set(mine) & set(theirs))[:limit]

    rows = []
    for number in numbers:
        a, b = load(mine[number]), load(theirs[number])
        raw = {}
        for label, arr in (("ours", a), ("theirs", b)):
            lin = to_linear(arr)
            luma = 0.2126 * lin[:, :, 0] + 0.7152 * lin[:, :, 1] + 0.0722 * lin[:, :, 2]
            raw[label] = (lin, float(np.median(luma)))
        stops = float(np.log2(raw["theirs"][1] / max(raw["ours"][1], 1e-9)))
        before = float(de2000(srgb_to_lab(blocks(a)), srgb_to_lab(blocks(b))).mean())
        # take the exposure out of theirs, then back to codes and to dE again
        lin = raw["theirs"][0] / (2.0 ** stops)
        codes = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
        matched = np.clip(codes * 255.0, 0, 255)
        after = float(de2000(srgb_to_lab(blocks(a)), srgb_to_lab(blocks(matched))).mean())
        rows.append((number, stops, before, after))
        print(f"  IMG_{number:8s} {stops:+5.2f} stops   dE as printed {before:5.2f}   "
              f"dE exposure-matched {after:5.2f}")

    s = np.array([[r[1], r[2], r[3]] for r in rows])
    print(f"\n  over {len(rows)} frames: DxO is {s[:, 0].mean():+.2f} stops brighter than ours")
    print(f"  dE2000 as printed:        {s[:, 1].mean():5.2f}  "
          f"(range {s[:, 1].min():.2f} to {s[:, 1].max():.2f})")
    print(f"  dE2000 exposure-matched:  {s[:, 2].mean():5.2f}  "
          f"(range {s[:, 2].min():.2f} to {s[:, 2].max():.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
