"""The things the screens show. Deliberately plain: the engine fills these in."""

from __future__ import annotations

from dataclasses import dataclass, field


def human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n)} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} TB"


def short_name(name: str) -> str:
    """What goes on a canister: the film without brand, spaces or punctuation."""
    parts = name.split(" ", 1)
    tail = parts[1] if len(parts) > 1 else parts[0]
    keep = "".join(ch for ch in tail if ch.isalnum())
    return keep or name


@dataclass
class Stock:
    key: str
    name: str
    brand: str = ""
    iso: int = 0
    kind: str = "neg"

    @property
    def mono(self) -> bool:
        return self.kind == "bw"

    @property
    def process(self) -> str:
        return {"bw": "B&W", "slide": "E-6", "cine": "C-41"}.get(self.kind, "C-41")


@dataclass
class Roll:
    stock: Stock
    folder: str                 # "Nov1125 Portra400"
    date: str                   # "ROLL 105 · 25 NOV 2026", or a plain caption
    frames: int                 # exposures written
    total: int                  # the roll's capacity
    raw_bytes: int = 0
    badge: str = "No roll log"  # or "In the camera"
    push: int = 0               # whole stops the roll was rated off its box speed, -2 to +2
    loose: bool = False         # frames with no roll log beside them
    selected: bool = False
    developed: bool = False     # its prints are already on disk
    record: object = None       # the camera's own record of it, which names its frames
    raws: str = ""              # the folder the RAW files are in

    @property
    def caption(self) -> str:
        return self.date

    def meta(self) -> str:
        size = human_bytes(self.raw_bytes) if self.raw_bytes else ""
        bits = [f"{self.frames} exposures" if self.frames != 1 else "1 exposure"]
        if size:
            bits.append(size)
        bits += [self.stock.process, f"ISO {self.stock.iso}"]
        if self.push:
            # the roll's own rating, in the words the print's comment uses: a pull of one stop
            # is minus one, and says so
            bits.append(f"push {self.push:+d}" if self.push > 0 else f"pull {self.push:+d}")
        return "  ·  ".join(b for b in bits if b)


@dataclass
class Source:
    label: str                  # "100CANON"
    path: str
    dest: str = ""
    dest_free_gb: int = 0

    def stats(self, rolls: list[Roll]) -> list[tuple[str, str]]:
        photos = sum(r.frames for r in rolls)
        to_develop = sum(r.frames for r in rolls if not r.loose and not r.developed)
        raw = sum(r.raw_bytes for r in rolls)
        return [
            (str(len(rolls)), "rolls"),
            (str(photos), "photos"),
            (str(to_develop), "to develop"),
            (human_bytes(raw), "raw data"),
        ]

    def folder_example(self, rolls: list[Roll]) -> str:
        return rolls[0].folder if rolls else "Nov1125 Portra400"
