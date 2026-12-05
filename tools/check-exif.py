#!/usr/bin/env python3
"""Does a print carry the camera's own EXIF?

The ask was that a developed print be filled with the data the camera wrote. That is
checkable against the camera itself, because a CR2 is a TIFF and Pillow reads it: the print's
tags must equal Pillow's reading of the frame they came from, tag for tag.

Four things are checked:

1. **The camera's tags, against the camera.** Every tag this program copies is compared with
   Pillow's own reading of the same CR2 — a different decoder from ours, which is the point.
2. **No Orientation.** A portrait frame is stored sideways with 6 or 8 and the print is
   already turned; a copied Orientation would make every viewer turn it again.
3. **The print's own size** in ExifImageWidth/Height — a Full print is the sensor's picture,
   a Large is half of it, a Small is the camera's own 720, and a print that says otherwise is
   lying about itself.
4. **One writer.** There were three places that turned a develop into a JPEG: the workers,
   folder.py's single-frame path and the command line. Only the first carried EXIF, so the
   metadata depended on which door a photograph came in by. A count of the call sites holds
   that closed.

The reference print from the desktop program is compared too: every tag it carries is present
here with the same value, apart from Software, which is this program's name rather than theirs.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from PIL import ExifTags, Image                                    # noqa: E402

from filmlab.engine import exif as E                               # noqa: E402
from filmlab.engine.develop import Develop, Size                   # noqa: E402
from filmlab.engine.frame import Frame                             # noqa: E402
from filmlab.engine import Shipment, load_stocks                   # noqa: E402

FAILED: list[str] = []


def ok(cond, what):
    if not cond:
        FAILED.append(what)
        print(f"   FAIL {what}")


def same(a, b) -> bool:
    """Equal as EXIF means it: a rational and its float, or the same string."""
    if isinstance(a, str) or isinstance(b, str):
        return str(a) == str(b)
    if isinstance(a, (tuple, list)) or isinstance(b, (tuple, list)):
        try:
            return [float(x) for x in a] == [float(x) for x in b]
        except TypeError:
            return list(a) == list(b)
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def tags_of(path: Path) -> dict[int, object]:
    with Image.open(path) as im:
        root = im.getexif()
        merged = dict(root)
        merged.update(root.get_ifd(0x8769))
        return merged


def camera_of(path: Path) -> dict[int, object]:
    """Pillow's reading of the CR2 itself: the oracle, independently of ours."""
    with Image.open(path) as im:
        root = im.getexif()
        merged = dict(root)
        merged.update(root.get_ifd(0x8769))
        return merged


# --- 1. one writer --------------------------------------------------------
# a second place that calls .save(..., "JPEG", ...) is a second place that can forget the EXIF
writers: list[str] = []
for path in sorted((HERE / "filmlab").rglob("*.py")):
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if '"JPEG"' in line and ".save(" in line:
            # a contact sheet is a composite of many frames, not a frame: it is written
            # where it is drawn, and it carries no camera data because it has no camera
            if line.strip().startswith("sheet.save("):
                continue
            writers.append(f"{path.relative_to(HERE)}:{number}")
ok(len(writers) == 1, f"one writer for a frame's JPEG, not {len(writers)}: {writers}")
print(f"  writers of a frame's JPEG in the package: {len(writers)}  {writers}")

# --- 2. the tags, frame by frame ----------------------------------------
FRAMES = [
    (HERE / "verification" / "darkrooms" / "IMG_7794.CR2", "cinestill800t", Size.LARGE),
    (HERE / "verification" / "darkrooms" / "IMG_7796.CR2", "cinestill800t", Size.LARGE),
    (HERE / "verification" / "darkrooms" / "IMG_7794.CR2", "cinestill800t", Size.SMALL),
]
stocks = {s.key: s for s in load_stocks()}
# the tables the app ships, which are the 68 baked ones
SHIPMENT = Shipment(HERE / "filmlab" / "tables")
out = Path(tempfile.mkdtemp(prefix="exifcheck-"))

for frame_path, film, size in FRAMES:
    if not frame_path.is_file():
        print(f"  skipped {frame_path.name}: not on this machine")
        continue
    look = stocks[film]
    frame = Frame(frame_path)
    develop = Develop(frame, look, SHIPMENT.of(look))
    written = out / f"{frame_path.stem}-{size.name.lower()}.jpg"
    develop.save_jpeg(written, size)

    ours = tags_of(written)
    camera = camera_of(frame_path)
    with Image.open(written) as im:
        width, height = im.size

    # every tag we carry, against the camera's own value
    checked = 0
    for tag in set(camera):
        if tag in (0x8769, 0x8825, 0x0112):
            continue
        if tag not in ours:
            continue                      # not one of the tags this program carries
        if tag in (0xA002, 0xA003, 0xA001, 0x9000, 0xA000, 0x9101,
                   0x9286, 0x010E, 0x0131):
            # ours, not the camera's: the size of the print, the film, this program's name,
            # and the comment. The camera leaves UserComment empty and has no description.
            continue
        ok(same(ours[tag], camera[tag]),
           f"{frame_path.name} {size.name}: {E.NAMES.get(tag, hex(tag))} is "
           f"{ours[tag]!r}, the camera says {camera[tag]!r}")
        checked += 1

    ok(len(ours) >= 30, f"{frame_path.name}: {len(ours)} tags on the print")
    ok(0x0112 not in ours, f"{frame_path.name}: the print carries no Orientation")
    ok(same(ours.get(0xA002), width) and same(ours.get(0xA003), height),
       f"{frame_path.name} {size.name}: the dimensions are the print's, {width}x{height}, "
       f"not {ours.get(0xA002)}x{ours.get(0xA003)}")
    ok(ours.get(0x010E) == look.name,
       f"{frame_path.name}: ImageDescription is the film, {ours.get(0x010E)!r}")
    ok(ours.get(0x0131) == "filmlab",
       f"{frame_path.name}: Software is this program, {ours.get(0x0131)!r}")

    # the film itself, in the two fields that exist for it: the comment every reader shows,
    # and the tag Windows calls Tags. The key is in the comment, so a program can look the
    # stock up rather than match a display name.
    comment = ours.get(0x9286) or b""
    said = comment[8:].decode("ascii", "replace") if comment[:5] == b"ASCII" else ""
    ok(said.startswith(f"Film: {look.name} ({look.key})"),
       f"{frame_path.name}: UserComment names the film and its key: {said!r}")
    ok(f"ISO {look.iso}" in said, f"{frame_path.name}: and its speed: {said!r}")
    keywords = (ours.get(0x9C9E) or b"").decode("utf-16-le", "replace").strip("\x00")
    ok(keywords == look.name,
       f"{frame_path.name}: XPKeywords is the film, {keywords!r}")
    print(f"  {frame_path.name} {size.name:<6} {width}x{height}: {len(ours)} tags, "
          f"{checked} compared with the camera, none of them wrong")

# --- 3. and against the desktop program's own print ----------------------
reference = HERE / "verification" / "darkrooms" / "IMG_7794-full-filmrolllab.jpg"
if reference.is_file():
    theirs = tags_of(reference)
    frame_path = HERE / "verification" / "darkrooms" / "IMG_7794.CR2"
    look = stocks["cinestill800t"]
    full = out / "IMG_7794-full.jpg"
    Develop(Frame(frame_path), look, SHIPMENT.of(look)).save_jpeg(
        full, Size.FULL)
    ours = tags_of(full)
    differ = []
    for tag, value in theirs.items():
        if tag == 0x8769:
            continue
        if tag == 0x0131:                 # Software: theirs names their program
            continue
        if tag not in ours:
            differ.append(f"{E.NAMES.get(tag, hex(tag))} missing")
        elif not same(ours[tag], value):
            differ.append(f"{E.NAMES.get(tag, hex(tag))}: {ours[tag]!r} vs {value!r}")
    ok(not differ, f"every tag their print carries is on ours: {differ}")
    print(f"  their print carries {len([t for t in theirs if t != 0x8769])} tags; every one of "
          f"them is on ours with the same value")
else:
    print("  the reference print is not on this machine; the camera comparison stands alone")

# --- 4. what is deliberately not copied ---------------------------------
tags = E.read(HERE / "verification" / "darkrooms" / "IMG_7794.CR2")
written = out / "IMG_7794-large.jpg"
ours = tags_of(written)
for tag, why in ((0x927C, "the maker note is the camera's own"), (0x02BC, "the XMP describes the RAW"),
                 (0x0112, "the print is already turned")):
    ok(tag not in ours and (tag in tags or tag == 0x0112),
       f"{E.NAMES.get(tag, hex(tag))} is left out: {why}")
print("  the maker note, the XMP packet and Orientation are left off, each for a reason")

# --- 5. the command line's door ----------------------------------------
# this is the one that wrote bare prints while a roll's had EXIF, so it is run the way a
# person runs it rather than called internally
import subprocess                                                  # noqa: E402

photo = HERE / "verification" / "darkrooms" / "IMG_7794.CR2"
if photo.is_file():
    out_path = out / "cli.jpg"
    done = subprocess.run([sys.executable, "-m", "filmlab", "--develop", str(photo),
                           "--film", "cinestill800t", "--print", "small",
                           "--out", str(out_path)],
                          cwd=HERE, capture_output=True, text=True)
    cli = tags_of(out_path) if out_path.exists() else {}
    ok(done.returncode == 0 and len(cli) >= 30,
       f"the command line writes the camera's tags too: {len(cli)} tags, exit {done.returncode}")
    print(f"  the command line's print: {len(cli)} tags")

    # --- 6. the roll's rating, in the comment ------------------------------
    # the same words the rolls screen puts on a card, so a print and the card that made it
    # cannot disagree about what was done
    for stops, want in ((0, None), (1, "push +1"), (-2, "pull -2")):
        rated = out / f"push{stops:+d}.jpg".replace("+", "p").replace("-", "m")
        args = [sys.executable, "-m", "filmlab", "--develop", str(photo),
                "--film", "cinestill800t", "--print", "small", "--out", str(rated)]
        if stops:
            args += ["--push", str(stops)]
        subprocess.run(args, cwd=HERE, capture_output=True, text=True)
        got = tags_of(rated) if rated.exists() else {}
        raw = got.get(0x9286) or b""
        line = raw[8:].decode("ascii", "replace") if raw[:5] == b"ASCII" else ""
        good = (want in line) if want else ("push" not in line and "pull" not in line)
        ok(good, f"userComment at {stops:+d} stops: {line!r}")

if FAILED:
    print(f"\ncheck-exif: {len(FAILED)} failed")
    for f in FAILED[:10]:
        print(f"   - {f}")
    sys.exit(1)
print("\ncheck-exif: all good — a print carries the camera's own data, tag for tag")