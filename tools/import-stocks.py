#!/usr/bin/env python3
"""Turn mfilm's film table into `filmlab/engine/stocks.json`.

The engine must not retype mfilm's numbers -- it should read them. So this
imports `films.py` **from the pinned checkout** (`tools/mfilm-reference.py
sync` puts it there) and writes out each film's look the way mfilm packs it,
in mfilm's own film order.

The order is not ours to choose: it is the index in `LOOKnn.LUT`, and it is

    [key for key in builtin_keys()] + [key for key in FILMS if key not in builtin]

exactly as `genfilms.main()` builds the card's film file. `builtin_keys()` is
read out of `fos_film.c`, the same regex genfilms uses.

Run it again when the pin moves:

    tools/import-stocks.py            # reads verification/mfilm
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "verification" / "mfilm"
OUT = ROOT / "filmlab" / "engine" / "stocks.json"

HUES = ["red", "orange", "yellow", "green", "cyan", "blue", "magenta"]


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    # films.py imports filmluts from beside it
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def builtin_keys(work: Path) -> list[str]:
    """The films `fos_film.c` has built in, in its own order."""
    src = (work / "ml-dev" / "filmos" / "fos_film.c").read_text()
    table = src[src.index("static const struct fos_film builtin[]"):]
    return re.findall(r'\{ "(\w+)", "', table[:table.index("};")])


def tri(v):
    v = tuple(v)
    return list(v) + [v[0]] * (3 - len(v))


#: the stocks that state a softness of their own in films.py
STATED_SOFT = {"cinestill800t": 0.8, "ektar100": 0.5, "gold200": 0.7, "hp5": 0.7,
               "portra400": 0.7, "superia400": 0.7, "trix400": 0.6, "velvia50": 0.5}


def look_fields(f: dict) -> dict:
    """One film's look, exactly as genfilms.look_bytes() packs it."""
    hues = [(a, b, amt, ch) for a, b, amt, ch in f.get("hues", [])[:4]]
    mono = f.get("mono")
    return {
        "balance": int(f.get("balance", 5500)),
        "slide": int(bool(f.get("slide"))),
        "ev": f.get("ev", 0),
        "sat": f.get("sat", 1.0),
        "contrast": tri(f["contrast"]),
        "pivot": tri(f["pivot"]),
        "black": tri(f["black"]),
        "white": tri(f["white"]),
        "hues": hues,
        "halation": f.get("halation", 0),
        "hal_thr": f.get("hal_thr", 0.75),
        "hal_tint": list(f.get("hal_tint", (1.0, 0.28, 0.06))),
        "grain": f.get("grain", 0),
        "grain_size": f.get("grain_size", 1.0),
        # `soft` is not in the generated C, which is why it was missed for so long; the rule is
        # filmluts.py's `film()` (0.7, and 0.5 for a slide or an xpro) and the eight stated values
        # in films.py. See tools/soft-of-stocks.py for how the two were read.
        "soft": STATED_SOFT.get(f.get("key"),
                                0.5 if f.get("kind") in ("slide", "xpro") else 0.7),
        "mono": int(bool(mono)),
        "mono_mix": tri(mono or (0, 0, 0)),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=str(WORK), help="the pinned mfilm checkout")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)

    work = Path(args.work)
    films_py = work / "ml-dev" / "films" / "films.py"
    if not films_py.exists():
        raise SystemExit(f"{films_py} is not there — run tools/mfilm-reference.py sync")

    films = load_module(films_py, "mfilm_films")
    keys = builtin_keys(work)
    order = keys + [k for k in films.FILMS if k not in keys]

    masks = {}
    for key in order:
        f = films.FILMS[key]
        brand, _, name = f["name"].partition(" ")
        masks[key] = f

    stocks = []
    for key in order:
        f = films.FILMS[key]
        brand, _, name = f["name"].partition(" ")
        entry = {"key": key,
                 "name": f["name"],
                 "brand": brand,
                 "iso": int(f["iso"]),
                 "kind": f["kind"],
                 **look_fields(f)}
        stocks.append(entry)

    known = {"neg": "colour", "slide": "slide", "xpro": "slide",
             "bw": "b&w", "cine": "cine", "print": "print"}
    for e in stocks:
        e["group"] = known.get(e["kind"], e["kind"])

    blob = {"source": {
        "repo": "cedric-r/mfilm-canon-film-simulation",
        "files": ["ml-dev/films/films.py", "ml-dev/films/filmluts.py",
                  "ml-dev/filmos/fos_film.c"],
        "generator": "tools/import-stocks.py",
        "order": "the index in LOOKnn.LUT: the built-in eight, then films.py's own order",
    }, "stocks": stocks}

    Path(args.out).write_text(json.dumps(blob, indent=1) + "\n")
    hues = sum(len(e["hues"]) for e in stocks)
    print(f"{args.out}: {len(stocks)} films "
          f"({sum(1 for e in stocks if e['mono'])} mono, {hues} hue shifts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
