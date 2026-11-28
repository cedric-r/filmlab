"""How the two DxO-side renders and filmlab compare on a flat field, ISO by ISO.

The samples in ~/workspace/wedges/6D are not film prints and were never meant to be: they are
one scene, a flat brown card, shot at ISO 100 through 25600, rendered twice over --

  dxo/ and dxo-named/   DxO's own render, 16-bit, 5472x3648 (the files say _unprocessed)
  tiff/                 rawpy's render, 16-bit, 5496x3670, gamma (2.222, 4.5), AHD, and
                        with fbdd_noise_reduction off and median_filter_passes 0, i.e. no
                        noise reduction at all (tiff/provenance.json says all of this)

-- so they cannot be compared to a film print for *look*. What they can be compared on is
grain on a flat field, where every bit of texture is noise or grain and there is no scene to
confound it: that is the axis this working thread is on, and on that axis DxO's render is a
third reference beside Darkrooms.

filmlab's side is its own print of the same raws, at Full, Darkrooms' key, quality 100, with
`tmax3200` -- the stock of the roll he compared -- so its grain is a *fixed* film grain and
should be flat across the ladder, where the sensor's noise climbs with ISO.

    wedge-compare.py [SHOTS]
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
WEDGE = Path("/home/cedric/workspace/wedges/6D")
OURS = Path("/tmp/wedge")
WIN = 512
PATCHES = 8
LADDER = [("IMG_7522", 100), ("IMG_7523", 200), ("IMG_7524", 400), ("IMG_7525", 400),
          ("IMG_7526", 800), ("IMG_7527", 1600), ("IMG_7528", 3200), ("IMG_7529", 6400),
          ("IMG_7530", 12800), ("IMG_7531", 25600)]


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def as_levels(a: np.ndarray) -> np.ndarray:
    """To 0..255 levels, by what the array holds rather than what the file claims.

    PIL hands these 16-bit TIFFs back as uint8 already; dividing by 257 on the strength of
    the bit depth in the tags made a level of 126 read as 0.49.
    """
    a = np.asarray(a, dtype=np.float32)
    if a.dtype == np.uint16 or a.max() > 255:
        a = a / np.float32(257.0)
    return a


def luma(path: Path) -> np.ndarray:
    """A centre crop's luma, in 0..255 levels."""
    with Image.open(path) as im:
        w, h = im.size
        box = (max(0, w // 2 - 1200), max(0, h // 2 - 1200),
               min(w, w // 2 + 1200), min(h, h // 2 + 1200))
        a = as_levels(np.asarray(im.convert("RGB").crop(box)))
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


def bands(L: np.ndarray) -> tuple[float, float, float]:
    """Fine, grain and coarse RMS in a flat field's windows, and its level."""
    h, w = L.shape
    ys = np.linspace(WIN, h - 2 * WIN, max(1, PATCHES // 2)).astype(int)
    xs = np.linspace(WIN, w - 2 * WIN, 2).astype(int)
    rows = []
    for y in ys:
        for x in xs:
            a = L[y:y + WIN, x:x + WIN]
            b3, b7, b21 = box_mean(a, 3), box_mean(a, 7), box_mean(a, 21)
            rows.append((float(np.sqrt(np.mean((a - b3) ** 2))),
                         float(np.sqrt(np.mean((b3 - b7) ** 2))),
                         float(np.sqrt(np.mean((b7 - b21) ** 2)))))
    return tuple(np.median(rows, axis=0))


def main(argv: list[str]) -> int:
    shots = Path(argv[0]) if argv else None
    print(f"\n  {'iso':>6s} | {'DxO':>22s} | {'rawpy, no NR':>22s} | {'filmlab':>22s}")
    print(f"  {'':>6s} | {'level  fine grain coarse':>22s} | "
          f"{'level  fine grain coarse':>22s} | {'level  fine grain coarse':>22s}")
    for name, iso in LADDER:
        cells = []
        for path in (WEDGE / "dxo-named" / f"{name}_iso{iso}.tif",
                     WEDGE / "tiff" / f"{name}_iso{iso}.tif",
                     OURS / f"{name}.jpg"):
            if not path.is_file():
                cells.append(None)
                continue
            L = luma(path)
            f, g, c = bands(L)
            cells.append((float(L.mean()), f, g, c))
        line = f"  {iso:>6d} |"
        for cell in cells:
            line += ("              (missing) |" if cell is None else
                     f" {cell[0]:6.1f} {cell[1]:5.2f} {cell[2]:5.2f} {cell[3]:6.2f} |")
        print(line)
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        for name, iso in (("IMG_7526", 800), ("IMG_7531", 25600)):
            panels = []
            for label, path in ((f"DxO iso{iso}", WEDGE / "dxo-named" / f"{name}_iso{iso}.tif"),
                                (f"rawpy iso{iso}", WEDGE / "tiff" / f"{name}_iso{iso}.tif"),
                                (f"filmlab iso{iso}", OURS / f"{name}.jpg")):
                if not path.is_file():
                    continue
                with Image.open(path) as im:
                    w, h = im.size
                    box = (w // 2, h // 2, w // 2 + WIN, h // 2 + WIN)
                    arr = as_levels(np.asarray(im.convert("RGB").crop(box)))
                crop = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
                crop.save(shots / f"wedge-{iso}-{label.split()[0]}.jpg", quality=96)
                panels.append((label, crop))
            if panels:
                gap, ph = 6, WIN + 34
                sheet = Image.new("RGB", (len(panels) * WIN + (len(panels) + 1) * gap, ph + gap),
                                  (18, 18, 16))
                from PIL import ImageDraw
                d = ImageDraw.Draw(sheet)
                for i, (label, crop) in enumerate(panels):
                    px = gap + i * (WIN + gap)
                    sheet.paste(crop, (px, gap + 34))
                    d.text((px + 8, gap + 10), label, fill=(236, 168, 52))
                sheet.save(shots / f"wedge-{iso}-sheet.png")
        print(f"\n  crops and sheets written to {shots}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
