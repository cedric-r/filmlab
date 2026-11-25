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

from .engine import Shipment, load_stocks
from .engine.develop import SIZE_BIN, SIZE_NAMES, Develop, size_of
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


def develop(photo, film, size="large", out=None, tables=None, quality=92) -> int:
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
    if tables:
        shipment = Shipment(tables)
        table = shipment.of(look)
        print(f"  {len(shipment)} tables in {tables}; "
              + (f"the card's own for {look.name}"
                 if look.key in shipment else
                 f"none for {look.name}, so mixed from its look"))
    else:
        print(f"  no --tables, so {look.name} is mixed from its look")

    dev = Develop(frame, look, table)
    w, h = dev.print_size(size)
    print(f"  {photo.name}: {frame.name}, {look.name} ({look.iso})")
    print(f"  {SIZE_NAMES[size]}, bin {SIZE_BIN[size]}: {w}x{h}")

    rgb = dev.picture(size)
    elapsed = time.perf_counter() - t0
    path = Path(out) if out else photo.with_name(
        f"{photo.stem}-{look.key}-{SIZE_NAMES[size].lower()}.jpg")
    if path.parent != Path(""):
        path.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    Image.fromarray(rgb, "RGB").save(path, "JPEG", quality=quality, subsampling=2)
    print(f"  wrote {path} ({path.stat().st_size // 1024} KB) in {elapsed:.1f}s")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="filmlab", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--films", action="store_true", help="list the films and exit")
    ap.add_argument("--develop", metavar="CR2", help="develop a RAW and exit")
    ap.add_argument("--film", default=DEFAULT_FILM,
                    help=f"which film, by key or name (default {DEFAULT_FILM})")
    ap.add_argument("--print", dest="print_size", default="large",
                    choices=[n.lower() for n in SIZE_NAMES.values()],
                    help="the print's size (default large)")
    ap.add_argument("--out", metavar="JPG", help="where the JPEG goes")
    ap.add_argument("--tables", metavar="DIR",
                    help="a card's ML/DARKROOM, or a copy of one, holding LOOKnn.LUT")
    ap.add_argument("--quality", type=int, default=92, help="the JPEG's quality (92, as mfilm)")
    args = ap.parse_args(argv)

    if args.films:
        return list_films()
    if args.develop:
        return develop(args.develop, args.film, args.print_size,
                       out=args.out, tables=args.tables, quality=args.quality)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
