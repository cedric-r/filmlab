"""A folder of RAW files, and the rolls the camera wrote into it.

M-Film's camera keeps a roll log beside the photographs, one file per roll, and it
is plain text:

    # ML film mode roll log (filmroll module)
    roll = 096
    film = cinestill800t
    exposures = 36
    loaded = 2026-11-23 15:47:26

    1  IMG_7794.CR2  2026-11-23 15:47:36  f/2.8
    2  IMG_7795.CR2  2026-11-23 15:47:38  f/2.8
    ...
    # rewound 2026-11-23 15:48:54 after 10 of 36 frames

`film` is the stock's key in our own `stocks.json`, so the file says which film a
frame was shot on; and each line's number is the frame's place on the roll, which
is what Darkrooms' own output is named after (`01_IMG_7794.jpg`). A folder of RAW
files and its `ROLL_*.TXT` therefore describes the whole roll without asking
anybody anything.

The card a camera writes has this in its `DCIM/100CANON` beside the photographs,
but nothing here needs a card: a copy on disk reads the same.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

#: the header every record starts with, and the word a rewound line starts with
HEADER = "# ML film mode roll log"
REWOUND = "# rewound"

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass
class Exposure:
    """One frame of a roll: its place, its file, and what the camera noted."""

    n: int
    file: str
    at: str = ""
    aperture: str = ""
    #: named by no roll log: it followed this roll's last listed frame and was given to
    #: the roll anyway (see `infer`), so a caller can tell it from the log's own list
    inferred: bool = False

    @property
    def stem(self) -> str:
        return Path(self.file).stem


@dataclass
class Roll:
    """One record, and where it was read from."""

    number: str
    film: str
    exposures: int = 36
    push: int = 0               # whole stops, -2 to +2: the roll was pushed (+) or pulled (-)
    loaded: str = ""
    frames: list[Exposure] = field(default_factory=list)
    rewound: str = ""
    where: Path | None = None

    @property
    def is_empty(self) -> bool:
        return not self.frames

    @property
    def loaded_at(self) -> dt.datetime | None:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return dt.datetime.strptime(self.loaded.strip(), fmt)
            except ValueError:
                continue
        return None

    def dated_name(self, stock_short: str) -> str:
        """`Done the way Darkrooms names its own output folder`: Nov1123 CineStill800T.

        `<Mon><MM><DD>` of the day the roll was loaded -- the month twice over,
        which is what the folders on the owner's disk do -- then the film's short
        name. Falls back to the roll's number when there is no date to read.
        """
        when = self.loaded_at
        stamp = (f"{MONTHS[when.month - 1]}{when.month:02d}{when.day:02d}"
                 if when else f"roll{self.number}")
        return f"{stamp} {stock_short}"

    def contact_name(self) -> str:
        return f"ROLL_{self.number}_contact.jpg"

    def record(self, film_key: str | None = None) -> dict:
        """What goes in `.filmlab.json`: Darkrooms' own two keys, and ours -- the roll's push."""
        return {"roll": f"{self.number}|{self.loaded}".rstrip("|"),
                "film": film_key or self.film,
                "push": self.push}


def read_roll(path) -> Roll | None:
    """A `Roll` from one record, or None if the file is not one."""
    path = Path(path)
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return None
    head: dict[str, str] = {}
    frames: list[Exposure] = []
    rewound = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.startswith(REWOUND):
                rewound = line[len(REWOUND):].strip()
            continue
        if "=" in line and not line[0].isdigit():
            k, _, v = line.partition("=")
            head[k.strip().lower()] = v.strip()
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            frames.append(Exposure(n=int(parts[0]), file=parts[1],
                                   at=parts[2] if len(parts) > 2 else "",
                                   aperture=parts[3] if len(parts) > 3 else ""))
    if "roll" not in head or "film" not in head:
        return None
    try:
        exposures = int(head.get("exposures", len(frames) or 36))
    except ValueError:
        exposures = len(frames) or 36
    # `push = <stops>` is the line the camera writes on the card when the roll is rated off its box
    # speed. It is the roll's own, so it stays with the roll: a roll developed weeks later develops
    # as it was shot.
    try:
        push = int(head.get("push", 0))
    except ValueError:
        push = 0
    return Roll(number=head["roll"], film=head["film"], exposures=exposures,
                push=max(-2, min(2, push)),
                loaded=head.get("loaded", ""), frames=frames, rewound=rewound,
                where=path)


def is_roll_record(path) -> bool:
    p = Path(path)
    return (p.is_file() and p.stem.upper().startswith("ROLL_")
            and p.suffix.lower() in (".txt", ".log"))


def find_rolls(folder) -> list[Roll]:
    """Every record in a folder, in the order the rolls were loaded."""
    folder = Path(folder)
    rolls = [r for p in sorted(folder.iterdir())
             if is_roll_record(p) and (r := read_roll(p)) is not None]
    return sorted(rolls, key=lambda r: (r.loaded or "", r.number))


def frames_of(rolls: list[Roll]) -> set[str]:
    """Every file name the records name."""
    return {e.file for r in rolls for e in r.frames}


def loose(folder, rolls: list[Roll] | None = None) -> list[Path]:
    """The RAW files no record names: shots the camera never wrote a roll for.

    A frame that is loose has no film of its own, so nothing here can develop it
    without being told which film it was.
    """
    folder = Path(folder)
    named = frames_of(rolls if rolls is not None else find_rolls(folder))
    return sorted(p for p in folder.iterdir()
                  if p.suffix.upper() in (".CR2", ".RAW", ".DNG") and p.name not in named)


def frame_number(path) -> int | None:
    """The number the camera gave a file: `IMG_7794.CR2` is 7794."""
    m = re.search(r"(\d+)$", Path(path).stem)
    return int(m.group(1)) if m else None


def infer(rolls: list[Roll]) -> list[Roll]:
    """Give the frames no roll log names to the roll they followed, as that roll's own.

    A roll shot past the end of its log -- more exposures on the card than the log lists --
    leaves files that no record names. They lie after the roll's last listed frame and before
    the next roll's first one, so they belong to that roll: its film, its rating, its folder.
    A frame before the first roll has no roll to belong to and stays loose, and a hole in the
    middle of a roll's list is left alone rather than renumbered.

    Each frame added is marked `inferred`, so a caller that wants the log's own list back can
    drop them again (the develop panel has a tick that does exactly that).
    """
    by_dir: dict[Path, list[Roll]] = {}
    for r in rolls:
        if r.where is not None:
            by_dir.setdefault(Path(r.where).parent, []).append(r)

    for folder, group in by_dir.items():
        group = sorted(group, key=lambda r: (r.loaded or "", r.number))
        found = frames_of(group)
        spare = [(n, p) for p in loose(folder, group)
                 if (n := frame_number(p)) is not None]
        for i, roll in enumerate(group):
            nums = [n for e in roll.frames if (n := frame_number(e.file)) is not None]
            if not nums:
                continue
            hi = max(nums)
            # the first listed frame of the next roll that lists any: the ruler the gap is
            # measured against. No next roll at all, and everything after this one is its own.
            nxt = None
            for later in group[i + 1:]:
                later_nums = [n for e in later.frames
                              if (n := frame_number(e.file)) is not None]
                if later_nums:
                    nxt = min(later_nums)
                    break
            if nxt is not None and nxt <= hi:
                continue            # the numbering went backwards: no gap can be measured
            for n, p in sorted(spare):
                if p.name in found:
                    continue
                if hi < n and (nxt is None or n < nxt):
                    roll.frames.append(Exposure(n=len(roll.frames) + 1, file=p.name,
                                                inferred=True))
                    found.add(p.name)
    return rolls
