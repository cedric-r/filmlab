"""The camera's own EXIF, carried onto the print.

A developed print with no metadata is a photograph that has forgotten when it was taken, with
what lens, at what exposure. The camera wrote all of it into the CR2 — a CR2 is a TIFF, and
the tags are in its IFDs — so the print carries them: :func:`read` takes them off the frame and
:func:`for_print` lays them into an EXIF payload that Pillow writes into the JPEG.

Two decisions worth stating, because a reader will notice them and should not have to guess:

* **Orientation is not copied.** A portrait frame is stored sideways with Orientation 6 or 8,
  and our print is already turned, so copying the tag would make every viewer turn it again.
  The prints carry no Orientation tag at all, which is what Darkrooms' prints do too.
* **The dimensions are ours, not the frame's.** ``PixelXDimension`` and ``PixelYDimension`` in
  a CR2 describe the sensor's picture; a Full print is that, a Large print is half of it and a
  Small print is the camera's own 720. They are written as the print's actual size, because a
  print that says 5472x3648 while being 2736x1824 is lying about itself.

Everything else is the camera's: make, model, both dates to the sub-second, exposure time,
aperture, ISO, program, metering, flash, focal length, lens and its serial, body serial, white
balance and the rest of the shooting parameters. ``ImageDescription`` carries the film — the
one thing the photograph is actually made of — and ``Software`` carries this program's name,
which is the one tag deliberately not the camera's.

Not copied, and why: the maker note (Canon's, meaningless anywhere but on the camera), the
XMP packet (it describes the RAW), ``UserComment``, the Interop IFD, the focal-plane
resolutions (sensor geometry), and strip offsets (they point into the frame). GPS is copied
only where there is a fix; these bodies carry a GPS IFD with nothing in it but a version.
"""

from __future__ import annotations

import struct
from pathlib import Path

#: the EXIF pointer tag, the only one this module writes itself
EXIF_IFD = 0x8769
GPS_IFD = 0x8825

# TIFF field types
BYTE, ASCII, SHORT, LONG, RATIONAL, SBYTE, UNDEFINED, SSHORT, SLONG, SRATIONAL = (
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10)

_UNIT = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, SBYTE: 1, UNDEFINED: 1,
         SSHORT: 2, SLONG: 4, SRATIONAL: 8}

#: reader names, for the two IFDs, so a dump is readable
NAMES = {
    0x010D: "DocumentName", 0x010E: "ImageDescription", 0x010F: "Make", 0x0110: "Model",
    0x0112: "Orientation", 0x011A: "XResolution", 0x011B: "YResolution",
    0x0128: "ResolutionUnit", 0x0131: "Software", 0x0132: "DateTime", 0x013B: "Artist",
    0x8298: "Copyright",
    0x829A: "ExposureTime", 0x829D: "FNumber", 0x8822: "ExposureProgram",
    0x8827: "ISOSpeedRatings", 0x8830: "SensitivityType", 0x8832: "RecommendedExposureIndex",
    0x9000: "ExifVersion", 0x9003: "DateTimeOriginal", 0x9004: "DateTimeDigitized",
    0x9010: "OffsetTime", 0x9011: "OffsetTimeOriginal", 0x9012: "OffsetTimeDigitized",
    0x9101: "ComponentsConfiguration", 0x9102: "CompressedBitsPerPixel",
    0x9201: "ShutterSpeedValue", 0x9202: "ApertureValue", 0x9203: "BrightnessValue",
    0x9204: "ExposureBiasValue", 0x9205: "MaxApertureValue", 0x9207: "MeteringMode",
    0x9208: "LightSource", 0x9209: "Flash", 0x920A: "FocalLength",
    0x9214: "SubjectArea", 0x927C: "MakerNote", 0x9286: "UserComment",
    0x9290: "SubSecTime", 0x9291: "SubSecTimeOriginal", 0x9292: "SubSecTimeDigitized",
    0xA000: "FlashpixVersion", 0xA001: "ColorSpace", 0xA002: "PixelXDimension",
    0xA003: "PixelYDimension", 0xA005: "InteropIFD", 0xA20E: "FocalPlaneXResolution",
    0xA20F: "FocalPlaneYResolution", 0xA210: "FocalPlaneResolutionUnit",
    0xA217: "SensingMethod", 0xA300: "FileSource", 0xA301: "SceneType",
    0xA401: "CustomRendered", 0xA402: "ExposureMode", 0xA403: "WhiteBalance",
    0xA405: "FocalLengthIn35mmFilm", 0xA406: "SceneCaptureType", 0xA407: "GainControl",
    0xA408: "Contrast", 0xA409: "Saturation", 0xA40A: "Sharpness",
    0xA40C: "SubjectDistanceRange", 0xA430: "CameraOwnerName", 0xA431: "BodySerialNumber",
    0xA432: "LensSpecification", 0xA433: "LensMake", 0xA434: "LensModel",
    0xA435: "LensSerialNumber",
}

#: world knowable photographically: copied as they are
_COPIED_0 = (0x010F, 0x0110, 0x0132, 0x013B, 0x8298)
_COPIED_E = (
    0x829A, 0x829D, 0x8822, 0x8827, 0x8830, 0x9003, 0x9004, 0x9010, 0x9011, 0x9012,
    0x9201, 0x9202, 0x9203, 0x9204, 0x9205, 0x9207, 0x9208, 0x9209, 0x920A, 0x9214,
    0x9290, 0x9291, 0x9292, 0xA217, 0xA300, 0xA301, 0xA401, 0xA402, 0xA403, 0xA405,
    0xA406, 0xA407, 0xA408, 0xA409, 0xA40A, 0xA40C, 0xA430, 0xA431, 0xA432, 0xA433,
    0xA434, 0xA435,
)

# the GPS tags that describe a fix; the version alone says nothing
_GPS_FIX = (0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0006, 0x0007, 0x001D)


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _ifd(buf: bytes, at: int) -> dict[int, tuple[int, object]]:
    """One IFD, decoded: tag -> (type, value).

    Values longer than four bytes live at an offset from the start of the TIFF header, which
    is the first byte of a CR2. Pointing that base at IFD0 instead shifts every one of them,
    which reads as plausible nonsense: a Make of '6D' rather than 'Canon'.
    """
    out: dict[int, tuple[int, object]] = {}
    if at <= 0 or at + 2 > len(buf):
        return out
    count = _u16(buf, at)
    for i in range(min(count, 512)):
        e = at + 2 + 12 * i
        if e + 12 > len(buf):
            break
        tag, kind, n = _u16(buf, e), _u16(buf, e + 2), _u32(buf, e + 4)
        unit = _UNIT.get(kind)
        if unit is None:
            continue
        size = unit * n
        raw = buf[e + 8:e + 8 + size] if size <= 4 else buf[_u32(buf, e + 8):_u32(buf, e + 8) + size]
        if len(raw) < size:
            continue
        out[tag] = (kind, _decode(kind, n, raw))
    return out


def _decode(kind: int, n: int, raw: bytes):
    if kind == ASCII:
        return raw.split(b"\x00")[0].decode("ascii", "replace")
    if kind in (BYTE, UNDEFINED):
        return raw
    if kind == SHORT:
        return struct.unpack(f"<{n}H", raw)
    if kind == SSHORT:
        return struct.unpack(f"<{n}h", raw)
    if kind == LONG:
        return struct.unpack(f"<{n}I", raw)
    if kind == SLONG:
        return struct.unpack(f"<{n}i", raw)
    if kind in (RATIONAL, SRATIONAL):
        fmt = "II" if kind == RATIONAL else "ii"
        return tuple(struct.unpack_from("<" + fmt, raw, 8 * i) for i in range(n))
    return raw


def _encode(kind: int, value):
    """The bytes of a value, and how many of them there are."""
    if kind == ASCII:
        text = str(value).encode("ascii", "replace") + b"\x00"
        return text, len(text)
    if kind in (BYTE, UNDEFINED):
        data = bytes(value)
        return data, len(data)
    if kind in (SHORT, SSHORT, LONG, SLONG):
        values = value if isinstance(value, (tuple, list)) else (value,)
        fmt = {SHORT: "H", SSHORT: "h", LONG: "I", SLONG: "i"}[kind]
        return struct.pack(f"<{len(values)}{fmt}", *values), len(values)
    if kind in (RATIONAL, SRATIONAL):
        fmt = "II" if kind == RATIONAL else "ii"
        pairs = value if isinstance(value, (tuple, list)) and value and isinstance(
            value[0], (tuple, list)) else (value,)
        return b"".join(struct.pack("<" + fmt, *p) for p in pairs), len(pairs)
    raise ValueError(f"field type {kind} is not written")


def read(path, prefix: int = 4 << 20) -> dict[int, tuple[int, object]]:
    """The camera's tags from a CR2: IFD0 and the Exif IFD, merged, GPS if it has a fix.

    Only the head of the file is read — the IFDs and their values live in the first
    kilobytes — and anything pointing past what was read is taken to be absent, which no
    photograph this program develops has.
    """
    raw = Path(path).read_bytes()[:prefix]
    if raw[:2] not in (b"II", b"MM"):
        return {}
    if _u16(raw, 2) != 42:
        return {}
    ifd0 = _ifd(raw, _u32(raw, 4))
    tags: dict[int, tuple[int, object]] = dict(ifd0)
    pointer = ifd0.get(EXIF_IFD)
    if pointer:
        tags.update(_ifd(raw, pointer[1][0]))
    gps = ifd0.get(GPS_IFD)
    if gps:
        fix = _ifd(raw, gps[1][0])
        for tag in _GPS_FIX:
            if tag in fix:
                tags[tag] = fix[tag]
    return tags


#: EXIF's free-text field, and the two Windows ones that show as Tags and Title
USER_COMMENT = 0x9286
XP_KEYWORDS = 0x9C9E


def _utf16(text: str) -> bytes:
    """The XP tags are UTF-16LE with a terminator, and their type is bytes."""
    return text.encode("utf-16-le") + b"\x00\x00"


def _print_entries(tags, film: str, width: int, height: int, software: str,
                   key: str, iso: int, push: int = 0):
    """What goes on the print: the camera's photographic tags, and ours where they differ."""
    ifd0: list[tuple[int, int, object]] = []
    exif: list[tuple[int, int, object]] = []

    for tag in _COPIED_0:
        if tag in tags:
            kind, value = tags[tag]
            if kind == ASCII and not str(value).strip():
                continue                      # an empty Artist says nothing
            ifd0.append((tag, kind, value))

    exif.append((0x9000, UNDEFINED, b"0230"))          # ExifVersion
    exif.append((0xA000, UNDEFINED, b"0100"))          # FlashpixVersion
    exif.append((0x9101, UNDEFINED, b"\x01\x02\x03\x00"))   # YCbCr components
    exif.append((0xA001, SHORT, 1))                    # a JPEG of this print is sRGB
    for tag in _COPIED_E:
        if tag in tags:
            kind, value = tags[tag]
            if kind == ASCII and not str(value).strip():
                continue
            exif.append((tag, kind, value))

    # the print's own size, not the sensor's
    size_kind = SHORT if max(width, height) <= 0xFFFF else LONG
    exif.append((0xA002, size_kind, width))
    exif.append((0xA003, size_kind, height))

    ifd0.append((0x010E, ASCII, film))                 # what this photograph is made of
    ifd0.append((0x0131, ASCII, software))
    if key:
        # the film again, where a viewer with no description column will still show it: the
        # key is in here too, so a program can look the stock up rather than read a name
        said = f"Film: {film} ({key})" + (f", ISO {iso}" if iso else "")
        if push:
            # the roll's rating beside the box speed, so a print developed at a rating says
            # which: a pushed frame opened a year later explains itself
            said += f", push {push:+d}" if push > 0 else f", pull {push:+d}"
        ifd0.append((XP_KEYWORDS, BYTE, _utf16(film)))
        exif.append((USER_COMMENT, UNDEFINED, b"ASCII\x00\x00\x00" + said.encode("ascii", "replace")))
    return ifd0, exif


def build(ifd0: list[tuple[int, int, object]], exif: list[tuple[int, int, object]]) -> bytes:
    """A TIFF block an EXIF reader accepts: header, IFD0, the Exif IFD, then the values."""
    ifd0 = sorted(ifd0)
    exif = sorted(exif)
    ifd0_len = 2 + 12 * (len(ifd0) + 1) + 4            # + the pointer to the Exif IFD
    exif_len = 2 + 12 * len(exif) + 4
    ifd0_at = 8
    exif_at = ifd0_at + ifd0_len
    data_at = exif_at + exif_len

    blob = bytearray()
    data_offset: dict[int, int] = {}                   # id(entry) -> offset

    def lay(out: list[tuple[int, int, object]]) -> None:
        for entry in out:
            kind, value = entry[1], entry[2]
            payload, _count = _encode(kind, value)
            if len(payload) > 4:
                while (data_at + len(blob)) % 2:       # values are word aligned
                    blob.append(0)
                data_offset[id(entry)] = data_at + len(blob)
                blob.extend(payload)

    lay(ifd0)
    lay(exif)

    def table(entries, next_at: int) -> bytes:
        b = bytearray(struct.pack("<H", len(entries)))
        for entry in entries:
            tag, kind, value = entry
            payload, count = _encode(kind, value)
            if len(payload) <= 4:
                field = payload + b"\x00" * (4 - len(payload))
                b += struct.pack("<HHI", tag, kind, count) + field
            else:
                b += struct.pack("<HHI", tag, kind, count) + struct.pack(
                    "<I", data_offset[id(entry)])
        return bytes(b) + struct.pack("<I", next_at)

    out = bytearray(b"II" + struct.pack("<H", 42) + struct.pack("<I", ifd0_at))
    out += table(ifd0 + [(EXIF_IFD, LONG, exif_at)], 0)
    out += table(exif, 0)
    out += blob
    return bytes(out)


def for_print(tags, film: str, width: int, height: int, software: str = "filmlab",
              key: str = "", iso: int = 0, push: int = 0) -> bytes:
    """The APP1 block for a print of ``width`` by ``height``, made of the camera's ``tags``.

    ``b"Exif\0\0"`` is part of it: Pillow is handed raw bytes for a JPEG, and without the
    marker it writes nothing at all -- the save succeeds and the print has no metadata, which
    is the sort of failure that only a read-back finds.
    """
    ifd0, exif = _print_entries(tags, film, width, height, software, key, iso, push)
    return b"Exif\x00\x00" + build(ifd0, exif)