"""What a source folder holds: the rolls the camera recorded, and the prints
already made of them.

A source is a folder on a card, or a copy of one on disk. `ROLL_*.TXT`, written
by the camera beside the photographs, says which film was in the camera, how far
the roll got, and which file is which frame. A `.filmlab.json` (ours) or a
`.darkrooms.json` (Darkrooms') inside a folder of prints says which roll was
developed there -- `{"roll": "096|2026-11-23 15:47:26", "film": "cinestill800t"}`
-- and that roll id is the same one `rolls.Roll.record()` writes, so a folder of
prints can be matched to the record on the card by number alone. Nothing here has
to guess a name.

Nothing here develops anything, and nothing invents: a folder with no prints shows
rolls with no pictures, and each strip says which frames have one.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

from .engine import load_stocks
from .model import Roll, Source, Stock
from .rolls import MONTHS, Roll as Record, infer, is_roll_record, read_roll

#: what a developed picture looks like, and what records one
PRINT_SUFFIXES = (".jpg", ".jpeg", ".png")
RECORD_NAMES = (".filmlab.json", ".darkrooms.json")

_STOCKS: dict[str, Stock] | None = None


def _stocks() -> dict[str, Stock]:
    global _STOCKS
    if _STOCKS is None:
        _STOCKS = {look.key: Stock(key=look.key, name=look.name or look.key,
                                   brand=look.brand, iso=look.iso, kind=look.kind)
                   for look in load_stocks()}
    return _STOCKS


def stock_of(key: str) -> Stock:
    """The film a record names, or a plainly-named stand-in for one that is not ours.

    A card can hold a film this build has no look for. Its frames are still real
    and still worth showing, so the roll keeps its key as its name rather than
    being hidden -- but it is not dressed up as a film we know.
    """
    return _stocks().get(key, Stock(key=key, name=key, kind="neg"))


def _short(stock: Stock) -> str:
    """`CineStill800T`: how an output folder is named after its film."""
    return (stock.name or stock.key).replace(" ", "")


def _caption(record: Record) -> str:
    """`ROLL 096  ·  23 NOV 2026`, the way the camera's own log dates it."""
    when = record.loaded_at
    if when is None:
        return f"ROLL {record.number}"
    return (f"ROLL {record.number}  ·  "
            f"{when.day:02d} {MONTHS[when.month - 1].upper()} {when.year}")


def records(root) -> list[Record]:
    """Every roll record anywhere under a source, in the order they were loaded.

    A card keeps its records in `DCIM/100CANON` beside the photographs, and a copy
    on disk can sit at any depth, so this walks rather than looking in one place.
    """
    found = []
    for path in sorted(Path(root).rglob("*")):
        if is_roll_record(path):
            record = read_roll(path)
            if record is not None:
                found.append(record)
    found = sorted(found, key=lambda r: (r.loaded or "", r.number))
    # the frames no log names go to the roll they followed: the window counts them as
    # that roll's own, and the develop panel's own tick can turn the inference off
    return infer(found)


def _frame_number(path: Path) -> int:
    """`01_IMG_7794.jpg` is frame 1: the print's own number, then its name."""
    head = path.name.split("_", 1)[0]
    return int(head) if head.isdigit() else 0


def read_prints(root) -> dict[str, dict]:
    """Every folder of prints under a source, keyed by the folder's own name.

    A folder can hold prints from either program. Where they disagree about one
    folder, ours is the one that describes what we did.
    """
    root = Path(root)
    out: dict[str, dict] = {}
    for name in RECORD_NAMES:
        ours = name == RECORD_NAMES[0]
        for js in sorted(root.rglob(name)):
            folder = js.parent
            try:
                entry = json.loads(js.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(entry, dict):
                continue
            seen = out.get(folder.name)
            if seen is not None and seen["ours"] and not ours:
                continue
            try:
                prints = sorted(p for p in folder.iterdir()
                                if p.suffix.lower() in PRINT_SUFFIXES
                                and "contact" not in p.stem.lower())
                sheet = next((p for p in sorted(folder.glob("ROLL_*_contact.jpg"))
                              if p.is_file()), None)
            except OSError:
                continue
            if not prints and sheet is None:
                continue
            when = ""
            own = entry.get("filmlab")
            if isinstance(own, dict):
                when = str(own.get("at", ""))
            if not when:
                try:
                    when = dt.datetime.fromtimestamp(
                        js.stat().st_mtime).isoformat(timespec="seconds")
                except OSError:
                    when = ""
            out[folder.name] = {
                "folder": folder,
                "name": folder.name,
                "roll": str(entry.get("roll", "")),
                "number": str(entry.get("roll", "")).split("|", 1)[0].strip(),
                "film": str(entry.get("film", "")),
                "paths": prints,
                "sheet": sheet,
                "record": entry,
                "ours": ours,
                "at": when,
            }
    return out


def printed_under(prints: dict[str, dict]) -> dict[str, dict]:
    """The prints to show for each roll number, when two folders hold one roll.

    Both programs name an output folder after the day and the film, so a roll
    developed twice leaves two folders behind. Ours wins; then the newer one.
    """
    out: dict[str, dict] = {}
    for entry in prints.values():
        number = entry["number"]
        if not number:
            continue
        best = out.get(number)
        if best is None or (entry["ours"], entry["at"]) > (best["ours"], best["at"]):
            out[number] = entry
    return out


def raw_frames(roll: Roll) -> dict[int, Path]:
    """The roll's own RAWs by frame number, for drawing before it is developed.

    The camera's record names the file each exposure went into, and that is the only
    honest way to place a frame when part of the roll is on disk: two frames out of ten
    are not frames one and two (IMG_7796 is frame 3 of roll 096, not frame 2). With no
    record to go by, the folder in name order is the best that can be said, which is
    what a roll's own numbers do anyway.
    """
    from .preview import RAW_SUFFIXES

    folder = getattr(roll, "raws", "")
    if not folder:
        return {}
    folder = Path(folder)

    out: dict[int, Path] = {}
    for exposure in getattr(getattr(roll, "record", None), "frames", None) or []:
        number = int(getattr(exposure, "n", 0) or 0)
        name = str(getattr(exposure, "file", "") or "")
        if number and name:
            path = folder / name
            if path.is_file():
                out[number] = path
    if out:
        return out

    try:
        listed = sorted(p for p in folder.iterdir()
                        if p.is_file() and p.suffix.lower() in RAW_SUFFIXES)
    except OSError:
        return {}
    return {i: p for i, p in enumerate(listed, 1)}


def pictures(roll: Roll, prints: dict[str, dict]) -> list[Path]:
    """One picture a frame, for a strip to draw in place -- print, or the RAW itself.

    A frame keeps the picture the camera put inside it until its print exists, so a
    folder shows what is in it the moment it is opened rather than a row of empty
    frames, and each frame is replaced by the print as its roll is developed. The
    entries are in frame order and a frame with neither is None, which is the empty
    gradient a strip already knows how to draw.
    """
    frames = int(getattr(roll, "frames", 0) or 0)
    entry = prints.get(roll.folder)
    printed: list[Path] = []
    if entry:
        printed = sorted(entry["paths"], key=lambda p: (_frame_number(p), p.name))
        printed = printed[:frames] if frames else printed
    by_number = {_frame_number(p): p for p in printed}
    raws = raw_frames(roll)

    # A record with nothing shot is not a roll of every frame in the folder: a card that
    # says "0 exposures" is empty, which is how a roll that was loaded and never used
    # looks. Only frames with no record at all are counted off the folder.
    if frames or getattr(roll, "record", None) is not None:
        count = frames
    else:
        count = max([len(printed)] + list(raws) + [0])
    return [by_number.get(i) or raws.get(i) for i in range(1, count + 1)]


def elapsed(prints: dict[str, dict]) -> int | None:
    """How long the prints took, if their timestamps say: newest less oldest."""
    stamps = []
    for entry in printed_under(prints).values():
        for picture in entry["paths"]:
            try:
                stamps.append(picture.stat().st_mtime)
            except OSError:
                continue
    if len(stamps) < 2:
        return None
    return int(max(stamps) - min(stamps))


def scan(root, dest: str | None = None) -> tuple[Source, list[Roll], dict[str, dict]]:
    """Everything the window needs to show a folder: its rolls, and their prints.

    Returns the source, one `model.Roll` per record the camera wrote, and the
    prints by folder name -- which is what both the strips and the contact sheet
    look themselves up by.
    """
    root = Path(root)
    prints = read_prints(root)
    under = printed_under(prints)
    rolls: list[Roll] = []
    for record in records(root):
        stock = stock_of(record.film)
        entry = under.get(record.number)
        raw = 0
        if record.where is not None:
            for frame in record.frames:
                try:
                    raw += (record.where.parent / frame.file).stat().st_size
                except OSError:
                    continue
        rolls.append(Roll(
            stock=stock,
            folder=entry["name"] if entry else record.dated_name(_short(stock)),
            date=_caption(record),
            push=getattr(record, "push", 0),
            frames=len(record.frames),
            total=record.exposures,
            raw_bytes=raw,
            developed=entry is not None,
            # `No roll log` means no record at all; a finished roll carries no badge,
            # which is what Darkrooms' own cards do
            record=record,
            raws=str(record.where.parent) if record.where is not None else "",
            badge="Developed" if entry else ("" if record.rewound else "In the camera"),
        ))
    try:
        free = shutil.disk_usage(root).free // (1 << 30)
    except OSError:
        free = 0
    return (Source(label=root.name or str(root), path=str(root),
                   dest=dest or str(root), dest_free_gb=free),
            rolls, prints)
