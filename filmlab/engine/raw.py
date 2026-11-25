"""The RAW file: what mfilm takes out of a CR2, and the samples.

mfilm decodes the samples with its own lossless-JPEG decoder and reads three
things out of the file's TIFF (`parse_tiff` in `fos_dev.c`). We take the samples
from LibRaw (`rawpy`), which decodes the same stream, and parse the rest here —
because the geometry and *the frame's own white balance* have to be mfilm's
inputs, not a library's opinion of them. A RAW developer that silently picked
its own crop or its own balance would produce a different picture and no
diagnosis.

All three come through Canon's maker note:

    0x0112   orientation
    0x8769   EXIF
    0x927C   the maker note
      0x00E0   the sensor's picture area and its masked columns -- 26 bytes
      0x4001   Canon's colour data; red, green, green, blue from its 64th value

The white balance is used **only** if it looks like Canon's: the two greens
equal, green in 512..4096, red and blue each between a quarter and eight times
it. Otherwise the frame is developed as daylight and the log says so.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def _u16(b, o=0):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o=0):
    return struct.unpack_from("<I", b, o)[0]


def tiff_tag(buf: bytes, ifd: int, tag: int):
    """(value, count) for a tag in the IFD at `ifd`; (0, 0) when absent.

    `tiff_tag()` in `fos_dev.c`: a SHORT of one or two values is inline, and
    anything longer is an offset into the file.
    """
    if ifd <= 0 or ifd + 2 > len(buf):
        return 0, 0
    n = _u16(buf, ifd)
    for i in range(min(n, 400)):
        e = ifd + 2 + 12 * i
        if e + 12 > len(buf):
            break
        if _u16(buf, e) != tag:
            continue
        kind, count = _u16(buf, e + 2), _u32(buf, e + 4)
        if kind == 3 and count <= 2:
            return _u16(buf, e + 8), count
        return _u32(buf, e + 8), count
    return 0, 0


@dataclass(frozen=True)
class Meta:
    """What the file says, before a single sample is read."""
    raw_w: int
    raw_h: int
    orient: int
    crop_l: int
    crop_t: int
    crop_w: int
    crop_h: int
    ob_l: int
    ob_r: int
    wb: tuple[int, int, int]        # (0, 0, 0) when the frame has none we believe
    model: str = ""

    @property
    def portrait(self) -> bool:
        return self.orient in (6, 8)


def read_meta(path, sizes=None) -> Meta:
    """The file's own geometry. `sizes` may carry (raw_w, raw_h) from LibRaw."""
    buf = Path(path).read_bytes()
    if buf[:2] != b"II" or buf[8:10] != b"CR":
        raise ValueError(f"{path}: not a CR2")

    ifd0 = _u32(buf, 4)
    orient = tiff_tag(buf, ifd0, 0x0112)[0]
    orient = orient if 1 <= orient <= 8 else 1
    model = buf[tiff_tag(buf, ifd0, 0x0110)[0]:][:32].split(b"\0")[0].decode("ascii", "replace")

    exif = tiff_tag(buf, ifd0, 0x8769)[0]
    mn = tiff_tag(buf, exif, 0x927C)[0] if exif else 0

    # -1, not 0: a file with no sensor info has to be tellable from one whose
    # picture starts at column 0 -- mfilm sets crop_l = -1 for exactly this
    crop_l = -1
    crop_t = crop_w = crop_h = 0
    ob_l = ob_r = 0
    si, cnt = tiff_tag(buf, mn, 0x00E0) if mn else (0, 0)
    if si and cnt >= 13:
        s = buf[si:si + 26]
        crop_l, crop_t = _u16(s, 10), _u16(s, 12)
        crop_w = _u16(s, 14) - crop_l + 1
        crop_h = _u16(s, 16) - crop_t + 1
        ob_l, ob_r = _u16(s, 18), _u16(s, 22)

    wb = (0, 0, 0)
    cd, cnt = tiff_tag(buf, mn, 0x4001) if mn else (0, 0)
    if cd and cnt >= 67:
        w = buf[cd + 2 * 63: cd + 2 * 63 + 8]
        r, g, g2, b = _u16(w), _u16(w, 2), _u16(w, 4), _u16(w, 6)
        if g == g2 and 512 <= g <= 4096 and g // 4 <= r <= g * 8 and g // 4 <= b <= g * 8:
            wb = (r, g, b)

    raw_w = raw_h = 0
    if sizes is not None:
        raw_w, raw_h = sizes
    return Meta(raw_w=raw_w, raw_h=raw_h, orient=orient,
                crop_l=crop_l, crop_t=crop_t, crop_w=crop_w, crop_h=crop_h,
                ob_l=ob_l, ob_r=ob_r, wb=wb, model=model)


def samples(path) -> tuple[np.ndarray, Meta]:
    """The frame's samples, as the sensor holds them, and the file's own metadata."""
    import rawpy

    with rawpy.imread(str(path)) as raw:
        # a copy: raw_image is a view into LibRaw's own buffer, which the
        # context manager frees on the way out (a segfault, not an exception)
        cfa = np.array(raw.raw_image, dtype=np.uint16, copy=True)
        sizes = (raw.sizes.raw_width, raw.sizes.raw_height)
        meta = read_meta(path, sizes)
    if cfa.shape != (meta.raw_h, meta.raw_w):
        raise ValueError(f"{path}: the samples are {cfa.shape}, the file says "
                         f"{(meta.raw_h, meta.raw_w)}")
    return cfa, meta
