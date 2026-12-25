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
import multiprocessing as mp
import os
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import ratings
from .bodies import for_frame
from .engine import Shipment, load_stocks
from .engine.table import shipped_or_none
from .engine.develop import SIZE_NAMES, SCAN_KEY, SCAN_KEY_DARKROOMS, Develop, Size, size_of
from .engine.frame import Frame
from .rolls import MONTHS, Exposure, Roll, find_rolls, infer as infer_frames, loose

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


#: what one frame wants, in MB, measured rather than guessed
#: (`probe-parallel.py`, an EOS 6D frame of 5472x3648): Full is 2590, and the
#: smaller sizes are a fair multiple of the pixels. It is more than the machine
#: has cores for, so the worker count is sized on memory first.
PEAK_MB = {Size.FULL: 2590, Size.LARGE: 715, Size.MEDIUM: 420, Size.SMALL: 156}

#: what a worker loads once: the films, and the card's tables if there are any
_WORKER: dict = {}


def worker_count(size=Size.FULL, cpus: int | None = None) -> int:
    """How many frames at once: what the machine *has*, not what it offers.

    Eight cores and 2.5 GB a frame is four frames on a 24 GB machine, not eight,
    and a frame that does not fit is slower than a frame that waits. Falls back to
    half the cores where there is no `/proc/meminfo` to read, rather than to all
    of them.
    """
    cpus = cpus or os.cpu_count() or 1
    peak = PEAK_MB.get(size_of(size), 2572)
    try:
        with open("/proc/meminfo") as fh:
            available_mb = next(int(line.split()[1]) for line in fh
                                if line.startswith("MemAvailable")) // 1024
    except (OSError, StopIteration):
        return max(1, cpus // 2)
    return max(1, min(cpus, int(available_mb * 0.75 // peak)))


def _watch_our_parent(mine: int, every: float = 5.0) -> None:
    """Leave when the process that started us is gone.

    A worker is started by a process that can die without tidying up -- killed, or
    aborted by a library with a core dump -- and then the worker sits on its pipe
    for ever. Nothing develops for anybody once the parent has gone, so the worker
    checks who its parent is and leaves. On a system where an orphan is handed to
    init, the id changes and the check still holds.
    """
    import threading
    import time

    def watch() -> None:
        while True:
            time.sleep(every)
            try:
                if os.getppid() != mine:
                    os._exit(1)
            except Exception:  # noqa: BLE001 -- a watchdog that can raise is no watchdog
                return

    threading.Thread(target=watch, name="filmlab-parent-watch", daemon=True).start()


def _worker_init(tables, parent=None, ev: float = 0.0, stretch: bool = False) -> None:
    _WORKER["stocks"] = {s.key: s for s in load_stocks()}
    _WORKER["shipment"] = Shipment(tables) if tables else None
    _WORKER["ev"] = float(ev)
    _WORKER["stretch"] = bool(stretch)
    if parent:
        _watch_our_parent(int(parent))


def _worker_one(task) -> Path:
    """One frame, in a worker, writing its own JPEG.

    Nothing comes back but the path: a frame at Full is 2.5 GB and it does not go
    down a pipe to be saved in the parent.
    """
    raw, out, film_key, size_name, scan_key, quality, push = task
    look = _WORKER["stocks"][film_key]
    shipment = _WORKER["shipment"]
    table = shipment.of(look) if shipment is not None else None
    frame = Frame(raw)
    Develop(frame, look, table, scan_key=scan_key, body=for_frame(raw),
            ev=_WORKER.get("ev", 0.0), push=push, stretch=_WORKER.get("stretch", False)).save_jpeg(out, size_of(size_name), quality)
    return out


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
                  f"{film_name}   {day}   "
                  + (f"{len(frames)} frames (the log says {roll.exposures})"
                     if len(frames) > roll.exposures
                     else f"{len(frames)} of {roll.exposures} frames"),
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


def develop_roll(roll: Roll, look, raws: Path, into: Path, size=Size.FULL, tables=None,
                 scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
                 on_frame=None, overwrite: bool = False, jobs: int | None = None,
                 stop=None, ev: float = 0.0, push: int | None = None, stretch: bool = False) -> list[Path]:
    """Every frame the record names, into `into`, named as the record numbers it.

    Frames do not depend on each other, so with `jobs` above one they go round a
    pool, one frame a process; each writes its own JPEG and the parent is told as
    each lands. `on_frame` is called in the parent either way, with the frame and
    its place, so a window can show a roll going through without knowing which
    road it took.

    `stop` is a callable saying whether to abandon the rest. A frame already being
    developed is never interrupted -- no worker is killed -- so at most one frame
    per worker still lands after a stop, and whatever lands stays on disk.
    """
    from PIL import Image

    into.mkdir(parents=True, exist_ok=True)
    folder = Path(raws)
    jobs = worker_count(size) if jobs in (None, 0) else max(1, int(jobs))

    todo, written, cached = [], [], []
    for exposure in roll.frames:
        raw = folder / exposure.file
        out = into / frame_name(exposure)
        if not raw.is_file():
            print(f"    {exposure.n:02d}  {exposure.file}: not here")
            continue
        written.append(out)
        if out.is_file() and not overwrite:
            cached.append(exposure)
        else:
            todo.append((raw, out, look.key, SIZE_NAMES[size], scan_key, quality,
                         push if push is not None else roll.push))

    if cached and on_frame:
        for exposure in cached:
            on_frame(roll, exposure, into / frame_name(exposure), exposure.n,
                     len(roll.frames), True)

    if jobs > 1 and len(todo) > 1:
        # rawpy warns that a forked process using it can deadlock, OpenMP being on
        # in its build, and this engine's raw path goes through rawpy. A deadlock
        # is the worst kind of failure -- no error, no end -- so the workers are
        # spawned and each pays a second of start-up. The first call in a process
        # sets the method; a second one without `force` raises.
        try:
            mp.set_start_method("spawn", force=True)
        except RuntimeError:
            pass
        print(f"    {len(todo)} frame(s), {jobs} at a time")
        seen = 0
        with ProcessPoolExecutor(max_workers=jobs, initializer=_worker_init,
                                 initargs=(tables, os.getpid(), ev, stretch)) as pool:
            queue = list(todo)
            running: dict = {}

            def start_one() -> None:
                if queue:
                    running[pool.submit(_worker_one, queue.pop(0))] = True

            # only ever as many frames in flight as there are workers, so that a
            # run which is stopped still has something left to stop
            for _ in range(jobs):
                start_one()
            while running:
                landed, _ = wait(list(running), return_when=FIRST_COMPLETED)
                for future in landed:
                    running.pop(future, None)
                    try:
                        out = future.result()
                    except BrokenProcessPool as exc:
                        # A worker that dies takes the pool down, and the message for
                        # that ("a child process terminated abruptly") says nothing a
                        # person can act on. It is also the one failure the parent
                        # cannot see the reason for, since a worker's own words go to
                        # its stderr and a windowed build has none. So say what is
                        # known: how far it got, and the two reasons it happens.
                        raise RuntimeError(
                            f"the workers stopped after {seen} of {len(todo)} "
                            f"frame(s). A worker dying is usually memory at this "
                            f"size, or a crash on the frame it was given; what it "
                            f"printed, if anything, is in the log beside the run."
                        ) from exc
                    seen += 1
                    print(f"    {out.name}  [{seen}/{len(todo)}]")
                    if on_frame:
                        on_frame(roll, None, out, seen, len(todo), False)
                if stop is not None and stop():
                    for future in running:
                        future.cancel()          # the ones that have not begun
                    running.clear()
                    break
                while len(running) < jobs and queue:
                    start_one()
            if stop is not None and stop():
                print(f"    stopped: {len(queue)} frame(s) not started")
    else:
        shipment = Shipment(tables) if tables else None
        table = shipment.of(look) if shipment is not None else None
        # a rating past the maker's chart, or one the frames' own tags contradict, is said before
        # the run rather than after it: it changes how the frames are read
        for line in ratings.said(f"ROLL_{roll.number}", roll.push, Path(todo[0][0]), look):
            print(line)

        for i, (raw, out, _, _, _, _, push) in enumerate(todo, 1):
            if stop is not None and stop():
                print(f"    stopped: {len(todo) - i + 1} frame(s) not started")
                break
            frame = Frame(raw)
            # through save_jpeg, so this path writes the same file the workers do: it built
            # the image and saved it here, and every print from --develop came out with no
            # EXIF while a roll's prints had it
            Develop(frame, look, table, scan_key=scan_key, ev=ev, push=push, stretch=stretch,
                    body=for_frame(raw)).save_jpeg(out, size, quality)
            print(f"    {out.name}  [{i}/{len(todo)}]")
            if on_frame:
                on_frame(roll, None, out, i, len(todo), False)
    return written


def develop_one(roll: Roll, look, folder, into=None, out=None, *, size=Size.FULL,
                tables=None, scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
                on_frame=None, overwrite: bool = False,
                jobs: int | None = None, stop=None, ev: float = 0.0,
                push: int | None = None, stretch: bool = False,
                infer: bool = True) -> list[Path]:
    """One roll's record into a folder of its own, with the record and the sheet.

    `develop_roll` writes the pictures and nothing else. A folder of prints only
    describes itself once the `.filmlab.json` naming the roll and the contact sheet
    are lying beside them, which is what makes those prints findable again -- by
    this program, and by the window that has to show them. `process` does this for
    every roll it finds; a window that develops one roll at a time needs it too.
    """
    if not infer:
        # the window's tick can turn the inference off: back to the log's own list, and
        # only that, with the frame numbers the log gave them
        kept = [e for e in roll.frames if not getattr(e, "inferred", False)]
        if len(kept) != len(roll.frames):
            roll = replace(roll, frames=kept)
    if into is None:
        into = output_folder(roll, getattr(look, "short", None) or look.name.replace(" ", ""),
                             Path(out) if out else Path(folder).parent)
    paths: list[Path] = []
    try:
        paths = develop_roll(roll, look, Path(folder), into, size=size, push=push, tables=tables,
                             scan_key=scan_key, quality=quality, jobs=jobs,
                             on_frame=on_frame, overwrite=overwrite, stop=stop, ev=ev, stretch=stretch)
    finally:
        # Read the folder rather than the return value, and do it whatever happened:
        # a run cut short still leaves prints, and a folder of prints that nothing
        # describes is a folder nothing will ever find again. `into` is a fresh
        # name, so every picture in it belongs to this run.
        landed = sorted(p for p in into.glob("*.jpg") if "contact" not in p.stem.lower())
        if landed:
            record = roll.record(look.key)
            record["filmlab"] = {"print": SIZE_NAMES[size], "of": len(roll.frames),
                                 "written": len(landed),
                                 "at": dt.datetime.now().isoformat(timespec="seconds"),
                                 "key": "darkrooms" if scan_key == SCAN_KEY_DARKROOMS else "mfilm"}
            (into / ".filmlab.json").write_text(json.dumps(record, indent=2) + "\n")
            contact_sheet(landed, roll, look.name, into / roll.contact_name())
    return paths


def process(folder, out=None, film=None, size=Size.FULL, tables=None,
            scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
            on_frame=None, overwrite: bool = False, jobs: int | None = None,
            push: int | None = None, stretch: bool = False,
            infer: bool = True) -> int:
    """A whole folder: every roll its records describe, then anything loose.

    Returns the number of prints written. `film` only ever applies to frames no
    record names, because a record always knows its own.
    """
    folder = Path(folder)
    if not folder.is_dir():
        print(f"  not a folder: {folder}")
        return 0
    rolls = find_rolls(folder)
    if infer:
        # the frames no log names, given to the roll they followed: a roll shot past
        # the end of its own list still develops as that roll
        rolls = infer_frames(rolls)
    spread = loose(folder, rolls)
    own = tables_for(folder, tables)
    tables = own or shipped_or_none()
    size = size_of(size)
    if tables:
        shipment = Shipment(tables)
        print(f"  {len(shipment)} tables in {tables}"
              + ("  (the card's own)" if own else
                 "  (the 68 filmlab ships: this folder has no card)"))
    else:
        shipment = None
        print("  no tables anywhere, so each film is mixed from its look")

    def table_for(look):
        if shipment is None:
            return None
        return shipment.of(look)

    jobs = worker_count(size) if jobs in (None, 0) else max(1, int(jobs))
    print(f"  {folder}: {len(rolls)} roll(s), {len(spread)} frame(s) in no record"
          + (f", {jobs} frame(s) at a time" if jobs > 1 else ""))
    total = 0
    for roll in rolls:
        look = film_by_key(roll.film)
        if look is None:
            print(f"  ROLL_{roll.number}: film {roll.film!r} is not one of ours — skipped")
            continue
        into = output_folder(roll, getattr(look, "short", None) or look.name.replace(" ", ""),
                             Path(out) if out else folder.parent)
        added = sum(1 for e in roll.frames if getattr(e, "inferred", False))
        print(f"  ROLL_{roll.number}  {look.name}  {roll.loaded}  "
              f"{len(roll.frames)} frame(s)"
              + (f" ({added} not in its log)" if added else "")
              + f" -> {into.name}")
        paths = develop_one(roll, look, folder, into, size=size, push=push, tables=tables,
                            scan_key=scan_key, quality=quality, jobs=jobs,
                            on_frame=on_frame, overwrite=overwrite, stretch=stretch)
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
                total += len(develop_roll(roll, look, folder, into, size=size, push=push, tables=tables,
                                          scan_key=scan_key, quality=quality, jobs=jobs,
                                          on_frame=on_frame, overwrite=overwrite, stretch=stretch))
        else:
            print("  (give --film to develop those; a loose frame has no film of its own)")
    print(f"  {total} print(s)")
    return total
