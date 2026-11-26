"""Developing a folder of photographs, the way Darkrooms does a roll.

`rolls.py` reads what the camera wrote; this turns it into prints. One roll in,
one folder out, named the way the desktop names its own -- `Nov1123
CineStill800T` -- holding `01_IMG_7794.jpg` and its like, a contact sheet called
`ROLL_096_contact.jpg`, and a `.filmlab.json` saying what was done.

Nothing here decides anything the engine does not already do: the size, the
scanner's key and the tables all come from the call, and `on_frame` is called as
each print lands so a window can show the roll going through.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np

from .engine import Shipment, load_stocks
from .engine.develop import SIZE_NAMES, SCAN_KEY, SCAN_KEY_DARKROOMS, Develop, Size, size_of
from .engine.frame import Frame
from .rolls import MONTHS, Exposure, Roll, find_rolls, loose

#: what a card keeps its tables in, and where a card root is from a DCIM folder
CARD_TABLES = ("ML/DARKROOM", "ML/DARKROOM/", "DARKROOM")

#: the contact sheet: how many across, and how big a cell is (the frames are
#: fitted inside, upright or lying), then the ground and the ink from `theme.py`
SHEET_ACROSS = 5
SHEET_CELL = 600
GROUND = (11, 11, 10)
INK = (236, 232, 225)
AMBER = (236, 168, 52)
HAIRLINE = (43, 42, 39)


def film_by_key(key: str):
    want = str(key).strip().lower()
    for look in load_stocks():
        if look.key.lower() == want:
            return look
    return None


def tables_for(folder, tables=None) -> Path | None:
    """A card's own tables, looked for where a card keeps them.

    Pointed at a card's `DCIM/100CANON` the tables are two levels up at
    `ML/DARKROOM`; pointed at a copy of one, they may be beside it. `--tables`
    settles it either way.
    """
    if tables:
        return Path(tables)
    folder = Path(folder)
    for base in (folder, folder.parent, folder.parent.parent):
        for name in CARD_TABLES:
            p = base / name
            if p.is_dir() and any(p.glob("*.LUT")):
                return p
    return None


def output_folder(roll: Roll, short: str, parent: Path) -> Path:
    """`Nov1123 CineStill800T`, and ` 2` beside it rather than on top of it."""
    name = roll.dated_name(short)
    out = Path(parent) / name
    n = 2
    while out.exists():
        out = Path(parent) / f"{name} {n}"
        n += 1
    return out


def frame_name(exposure) -> str:
    """`01_IMG_7794.jpg`: the roll's own number for the frame, then its file."""
    return f"{exposure.n:02d}_{exposure.stem}.jpg"


def find_font(size: int):
    """A face for the sheet's captions, or None to go without them."""
    from PIL import ImageFont
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/TTF/DejaVuSans.ttf"):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return None


def contact_sheet(paths: list[Path], roll: Roll, film_name: str, out: Path,
                  across: int = SHEET_ACROSS, cell: int = SHEET_CELL) -> Path:
    """The roll on one picture: the frames on the ground, in amber and hairlines.

    Darkrooms makes one of these per roll too, and calls it the same thing. Ours
    is the design system's: nothing framed, nothing rounded, a hairline between
    cells and the caption in the accent.
    """
    from PIL import Image, ImageDraw

    frames = [Image.open(p).convert("RGB") for p in paths]
    cols = max(1, min(across, len(frames)))
    rows = (len(frames) + cols - 1) // cols
    pad, gap = 24, 6
    caption = 64 if find_font(28) else 0
    width = pad * 2 + cols * cell + (cols - 1) * gap
    height = pad * 2 + caption + rows * cell + (rows - 1) * gap
    sheet = Image.new("RGB", (width, height), GROUND)
    draw = ImageDraw.Draw(sheet)

    font = find_font(28)
    small = find_font(20)
    if font:
        when = roll.loaded_at
        day = (f"{when.day} {MONTHS[when.month - 1]} {when.year}"
               if when else roll.loaded)
        draw.text((pad, pad), f"ROLL {roll.number}", font=font, fill=AMBER)
        draw.text((pad + 200, pad + 4),
                  f"{film_name}   {day}   {len(frames)} of {roll.exposures} frames",
                  font=small or font, fill=INK)

    for i, image in enumerate(frames):
        r, c = divmod(i, cols)
        x = pad + c * (cell + gap)
        y = pad + caption + r * (cell + gap)
        scale = min(cell / image.width, cell / image.height)
        w, h = max(1, int(image.width * scale)), max(1, int(image.height * scale))
        thumb = image.resize((w, h), Image.LANCZOS)
        ox, oy = x + (cell - w) // 2, y + (cell - h) // 2
        sheet.paste(thumb, (ox, oy))
        draw.rectangle([x, y, x + cell - 1, y + cell - 1], outline=HAIRLINE)
        if small:
            draw.text((x + 4, y + cell - 26), paths[i].stem.split("_")[-1],
                      font=small, fill=INK)

    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=90)
    return out


def develop_roll(roll: Roll, look, raws: Path, into: Path, size=Size.FULL, table=None,
                 scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
                 on_frame=None, overwrite: bool = False) -> list[Path]:
    """Every frame the record names, into `into`, named as the record numbers it."""
    from PIL import Image

    into.mkdir(parents=True, exist_ok=True)
    folder = Path(raws)
    written: list[Path] = []
    for i, exposure in enumerate(roll.frames, 1):
        raw = folder / exposure.file
        out = into / frame_name(exposure)
        if not raw.is_file():
            print(f"    {exposure.n:02d}  {exposure.file}: not here")
            continue
        if out.is_file() and not overwrite:
            if on_frame:
                on_frame(roll, exposure, out, i, len(roll.frames), True)
            written.append(out)
            continue
        frame = Frame(raw)
        rgb = Develop(frame, look, table, scan_key=scan_key).picture(size)
        Image.fromarray(rgb, "RGB").save(out, "JPEG", quality=quality, subsampling=2)
        written.append(out)
        if on_frame:
            on_frame(roll, exposure, out, i, len(roll.frames), False)
    return written


def process(folder, out=None, film=None, size=Size.FULL, tables=None,
            scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
            on_frame=None, overwrite: bool = False) -> int:
    """A whole folder: every roll its records describe, then anything loose.

    Returns the number of prints written. `film` only ever applies to frames no
    record names, because a record always knows its own.
    """
    folder = Path(folder)
    if not folder.is_dir():
        print(f"  not a folder: {folder}")
        return 0
    rolls = find_rolls(folder)
    spread = loose(folder, rolls)
    tables = tables_for(folder, tables)
    size = size_of(size)
    if tables:
        shipment = Shipment(tables)
        print(f"  the card's own tables: {len(shipment)} in {tables}")
    else:
        shipment = None
        print("  no card's tables here, so each film is mixed from its look")

    def table_for(look):
        if shipment is None:
            return None
        return shipment.of(look)

    print(f"  {folder}: {len(rolls)} roll(s), {len(spread)} frame(s) in no record")
    total = 0
    for roll in rolls:
        look = film_by_key(roll.film)
        if look is None:
            print(f"  ROLL_{roll.number}: film {roll.film!r} is not one of ours — skipped")
            continue
        into = output_folder(roll, getattr(look, "short", None) or look.name.replace(" ", ""),
                             Path(out) if out else folder.parent)
        print(f"  ROLL_{roll.number}  {look.name}  {roll.loaded}  "
              f"{len(roll.frames)} frame(s) -> {into.name}")
        paths = develop_roll(roll, look, folder, into, size=size, table=table_for(look),
                             scan_key=scan_key, quality=quality,
                             on_frame=on_frame, overwrite=overwrite)
        if paths:
            record = roll.record(look.key)
            record["filmlab"] = {"print": SIZE_NAMES[size], "of": len(roll.frames),
                                 "written": len(paths), "at": dt.datetime.now().isoformat(timespec="seconds"),
                                 "key": "darkrooms" if scan_key == SCAN_KEY_DARKROOMS else "mfilm"}
            (into / ".filmlab.json").write_text(json.dumps(record, indent=2) + "\n")
            contact_sheet(paths, roll, look.name, into / roll.contact_name())
        total += len(paths)

    if spread:
        print(f"  {len(spread)} frame(s) in no record: "
              + ", ".join(p.name for p in spread[:6]) + (" ..." if len(spread) > 6 else ""))
        if film:
            look = film_by_key(film)
            if look:
                when = dt.datetime.fromtimestamp(spread[0].stat().st_mtime)
                roll = Roll(number="000", film=look.key, exposures=len(spread),
                            loaded=when.strftime("%Y-%m-%d %H:%M:%S"))
                roll.frames = [Exposure(n=i, file=p.name)
                               for i, p in enumerate(spread, 1)]
                into = output_folder(roll, getattr(look, "short", None) or look.key,
                                     Path(out) if out else folder.parent)
                print(f"  loose, as {look.name} -> {into.name}")
                total += len(develop_roll(roll, look, folder, into, size=size, table=table_for(look),
                                          scan_key=scan_key, quality=quality,
                                          on_frame=on_frame, overwrite=overwrite))
        else:
            print("  (give --film to develop those; a loose frame has no film of its own)")
    print(f"  {total} print(s)")
    return total
