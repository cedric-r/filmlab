"""The command line, which needs no window.

    filmlab --films                                    the films, their keys and names
    filmlab --develop frame.CR2 --film portra400 --print full

The sizes are mfilm's own names -- **small**, **medium**, **large** -- plus
**full**: one to one, every pixel of the RAW, which is Darkrooms' "Full" and
which mfilm's camera cannot draw at all (see `engine/develop.py`).

The colour comes from the card's own `LOOKnn.LUT` if it is pointed at a card or
a copy of one (`--tables`), which is what the camera and Darkrooms develop with;
without them the film's table is mixed from its look, which is what the camera
does itself the first time it meets a film whose table is not on the card.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import __version__, ratings
from .bodies import for_frame
from .engine import Shipment
from .engine.table import shipped_or_none, load_stocks
from .engine.develop import (SCAN_KEY, SCAN_KEY_DARKROOMS, SIZE_BIN,  # noqa: F401
                             SIZE_NAMES, Develop, size_of)
from .engine.frame import Frame

DEFAULT_FILM = "portra400"


def find_film(what: str):
    """A film by its key, its name, or any part of either."""
    stocks = load_stocks()
    want = " ".join(str(what).split()).lower()
    for look in stocks:
        if look.key.lower() == want or look.name.lower() == want:
            return look
    for look in stocks:
        if want in look.key.lower() or want in look.name.lower() or want in look.brand.lower():
            return look
    return None


def list_films() -> int:
    stocks = load_stocks()
    width = max(len(s.key) for s in stocks)
    for s in stocks:
        print(f"  {s.key:<{width}}  {s.name}".rstrip()
              + (f"   {s.iso}" if s.iso else "") + ("   mono" if s.mono else ""))
    print(f"  {len(stocks)} films")
    return 0


def develop(photo, film, size="large", out=None, tables=None, quality=92,
            scan_key: float = SCAN_KEY_DARKROOMS, push: int = 0, stretch: bool = False) -> int:
    photo = Path(photo)
    if not photo.is_file():
        print(f"  no such file: {photo}")
        return 2
    look = find_film(film)
    if look is None:
        print(f"  no film {film!r} — filmlab --films lists them")
        return 2
    size = size_of(size)

    t0 = time.perf_counter()
    frame = Frame(photo)
    table = None
    own = tables
    tables = tables or shipped_or_none()
    if tables:
        shipment = Shipment(tables)
        table = shipment.of(look)
        print(f"  {len(shipment)} tables in {tables}"
              + ("  (the card's own)" if own else "  (the 68 filmlab ships)")
              + f"; "
              + (f"the card's own for {look.name}"
                 if look.key in shipment else
                 f"none for {look.name}, so mixed from its look"))
    else:
        print(f"  no tables anywhere, so {look.name} is mixed from its look")

    # this camera's own measurement, if the photographer has made one: the chroma
    # denoise is sized by it, and with no profile there is no denoise at all
    dev = Develop(frame, look, table, scan_key=scan_key, body=for_frame(photo), push=push, stretch=stretch)
    w, h = dev.print_size(size)
    print(f"  {photo.name}: {frame.name}, {look.name} ({look.iso})")
    print(f"  {SIZE_NAMES[size]}, bin {SIZE_BIN[size]}: {w}x{h}"
          + (f", push {push:+d}" if push else "") + (", auto levels" if stretch else ""))
    # a frame on its own has no roll and so no log: the rating, if any, is the person's own request
    for line in ratings.said(photo.name, push, photo, look, label="you asked for"):
        print(line)

    path = Path(out) if out else photo.with_name(
        f"{photo.stem}-{look.key}-{SIZE_NAMES[size].lower()}.jpg")
    if path.parent != Path(""):
        path.parent.mkdir(parents=True, exist_ok=True)
    # through save_jpeg: this path wrote the file itself, and every print from the
    # command line came out with no EXIF while a roll's prints carried the camera's
    dev.save_jpeg(path, size, quality)
    elapsed = time.perf_counter() - t0
    print(f"  wrote {path} ({path.stat().st_size // 1024} KB) in {elapsed:.1f}s")
    return 0


def process_folder(folder, out=None, film=None, size="full", tables=None,
                   scan_key: float = SCAN_KEY_DARKROOMS, quality: int = 92,
                   jobs: int | None = None, push: int | None = None, stretch: bool = False,
                   infer: bool = True) -> int:
    """A whole folder of photographs: every roll its records describe.

    `film` is only ever for frames no record names, because a record always knows
    its own. The prints go to `out` if it is given, and otherwise beside the
    folder -- one folder a roll, named as Darkrooms names them.
    """
    from .folder import process

    process(Path(folder), out=out, film=film, size=size, tables=tables,
            scan_key=scan_key, quality=quality, jobs=jobs, push=push, stretch=stretch,
            infer=infer)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="filmlab", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"filmlab {__version__}")
    ap.add_argument("--films", action="store_true", help="list the films and exit")
    ap.add_argument("--develop", metavar="CR2", help="develop a RAW and exit")
    ap.add_argument("--film", default=None,
                    help="which film, by key or name; a folder needs one only for a"
                         " frame no roll record names, and a frame alone needs it"
                         " (default portra400)")
    ap.add_argument("--print", dest="print_size", default=None,
                    choices=[n.lower() for n in SIZE_NAMES.values()],
                    help="the print's size (default large)")
    ap.add_argument("--out", metavar="JPG", help="where the JPEG goes")
    ap.add_argument("--tables", metavar="DIR",
                    help="a card's ML/DARKROOM, or a copy of one, holding LOOKnn.LUT")
    ap.add_argument("--quality", type=int, default=92, help="the JPEG's quality (92, as mfilm)")
    ap.add_argument("--jobs", type=int, default=None,
                    help="how many frames at once, one process each (default: as many as"
                         " the memory a frame needs allows, up to the cores; 1 is one at a time)")
    ap.add_argument("--push", type=int, default=None, metavar="STOPS",
                    help="a push (+) or a pull (-) in whole stops, -2 to +2, overriding the"
                         " roll's own: a roll's log says how it was shot, and this is for"
                         " measuring a frame at a rating its roll never had")
    ap.add_argument("--stretch", action="store_true",
                    help="auto levels: stretch the print to its own black and white points,"
                         " as a printer would set them (default: off, which is mfilm's"
                         " arithmetic byte for byte)")
    ap.add_argument("--no-infer", dest="infer", action="store_false", default=True,
                    help="do not give the frames no roll log names to the roll before them:"
                         " leave them loose (default: they join that roll and develop as it)")
    ap.add_argument("--key", choices=("darkrooms", "mfilm"), default="darkrooms",
                    help="which scanner key to develop with: the desktop's 0.105, or"
                         " mfilm's own 0.11 (default darkrooms)")
    # the calibration is the photographer's own camera, and needs no film, no size and no
    # window: it is handed its own folder and writing a profile is all it does
    if any(a.split("=", 1)[0] in ("--calibrate", "--bodies") for a in argv):
        from .calibrate import main as calibrate
        return calibrate(argv)

    args = ap.parse_args(argv)

    if args.films:
        return list_films()
    if args.develop:
        where = Path(args.develop)
        key = SCAN_KEY_DARKROOMS if args.key == "darkrooms" else SCAN_KEY
        if where.is_dir():
            return process_folder(where, out=args.out, film=args.film,
                                  size=args.print_size or "full", tables=args.tables,
                                  scan_key=key, quality=args.quality, jobs=args.jobs,
                                  push=args.push, stretch=args.stretch, infer=args.infer)
        return develop(args.develop, args.film or DEFAULT_FILM,
                       args.print_size or "large", out=args.out,
                       tables=args.tables, quality=args.quality, scan_key=key,
                       push=args.push or 0, stretch=args.stretch)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
