#!/usr/bin/env python3
"""Where the time in a develop actually is, by subtraction.

Three runs of the *real* code with one thing switched off each, so the differences
are the sections and nothing has been re-implemented in order to be measured:

    as it is                              the whole of it
    with the stock's grain at 0           no grain block (the `if not grain` is real)
    and the colour table stubbed too      no lookups either

What is left when both are off is the vignette, the glow and the position -- the
part that was never in question. The checksums of the three print the same picture
for the first two, which is how a stubbed run is known to be a subtraction and not
a different develop.

Both of the first two are seconds per frame of a *Full* develop, on a 6D frame, and
they are what they are *on this machine*: they are here to be compared with each
other and with themselves after a change, not to be quoted as the speed of filmlab.
Also note that cProfile does not agree with them -- it charges the attribute and call
overhead that numpy hides -- so a change measured with one instrument has to be
compared with the same instrument.

    tools/profile-stages.py                      the owner's IMG_7796, CineStill 800T
    tools/profile-stages.py RAW --film trix400   another frame, another stock
    tools/profile-stages.py RAW --size LARGE
    tools/profile-stages.py --whole              every stage of one develop instead:
                                                 the raw path and the print on one clock
"""

from __future__ import annotations

import argparse
import dataclasses
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import Shipment, load_stocks                        # noqa: E402
from filmlab.engine.develop import Develop, SCAN_KEY_DARKROOMS, Size     # noqa: E402
from filmlab.engine.frame import Frame                                  # noqa: E402
from filmlab.engine.table import Table                                  # noqa: E402

VERIFY = ROOT / "verification"
SAMPLE = VERIFY / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2"
DEFAULT_RAW = Path("/mnt/photos4/photos/mfilm/2/100CANON/IMG_7796.CR2")


#: every stage a Full develop goes through, wrapped so the ones nested inside others
#: show up separately -- `_demosaic` inside `_full_linear`, `_camera` and `_linear`
#: inside both -- and the unattributed remainder is then readable as the gap.
STAGES = ("_grid", "_counts", "_sums", "_camera", "_linear", "_expose",
          "_gather", "_finish", "_demosaic", "_full_linear")


def whole_frame(raw, look, size, table) -> int:
    """One develop with every stage timed, on one clock."""
    spent, calls = {}, {}

    def wrap(name):
        real = getattr(Develop, name)

        def watching(self, *a, **kw):
            t = time.perf_counter()
            try:
                return real(self, *a, **kw)
            finally:
                spent[name] = spent.get(name, 0.0) + time.perf_counter() - t
                calls[name] = calls.get(name, 0) + 1
        watching.__name__ = name
        setattr(Develop, name, watching)

    for name in STAGES:
        wrap(name)

    t = time.perf_counter()
    frame = Frame(raw)
    reading = time.perf_counter() - t
    t = time.perf_counter()
    develop = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS)
    setup = time.perf_counter() - t
    t = time.perf_counter()
    rgb = develop.picture(size)
    frame_s = time.perf_counter() - t

    print(f"\n  {raw.name}, {look.key}, {size.name}")
    print(f"    reading the CR2        {reading:6.2f}s")
    print(f"    the setup, glow field  {setup:6.2f}s")
    print(f"    picture()              {frame_s:6.2f}s   {rgb.shape}  "
          f"checksum {int(rgb[::97, ::97].sum()):,}")
    print()
    print(f"    {'stage':20} {'seconds':>8} {'of the frame':>13}  calls")
    for name, secs in sorted(spent.items(), key=lambda kv: -kv[1]):
        if secs >= 0.005:
            print(f"    {name:20} {secs:8.2f} {secs / frame_s:12.1%}  {calls[name]}")
    print(f"\n  peak RSS: "
          f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:,.0f} MB")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw", nargs="?", default=None, help=f"a CR2 (default {DEFAULT_RAW})")
    ap.add_argument("--film", default="cinestill800t", help="a key from stocks.json")
    ap.add_argument("--size", default="FULL", choices=[s.name for s in Size])
    ap.add_argument("--whole", action="store_true",
                    help="every stage of one develop, rather than the sections of _finish")
    args = ap.parse_args(argv)

    raw = Path(args.raw) if args.raw else (DEFAULT_RAW if DEFAULT_RAW.is_file() else SAMPLE)
    if not raw.is_file():
        print(f"  no frame at {raw}")
        return 2
    look = {s.key: s for s in load_stocks()}[args.film]
    size = Size[args.size]
    table = Shipment(VERIFY / "tables-shipped").of(look)
    if args.whole:
        return whole_frame(raw, look, size, table)

    spent = {"finish": 0.0}
    real_finish, real_apply = Develop._finish, Table.apply

    def timed(self, *a, **kw):
        t = time.perf_counter()
        try:
            return real_finish(self, *a, **kw)
        finally:
            spent["finish"] += time.perf_counter() - t

    Develop._finish = timed
    print(f"\n  {raw.name}, {args.film}, {args.size}")

    rows = []
    for label, grain, lookups in (("as it is", True, True),
                                  ("grain off", False, True),
                                  ("grain off, table stubbed", False, False)):
        spent["finish"] = 0.0
        if not lookups:
            Table.apply = lambda self, pos: np.zeros(pos.shape, dtype=np.float32)
        stock = look if grain else dataclasses.replace(look, grain=0.0)
        d = Develop(Frame(raw), stock, table, scan_key=SCAN_KEY_DARKROOMS)
        t = time.perf_counter()
        rgb = d.picture(size)
        rows.append((label, time.perf_counter() - t, spent["finish"]))
        Table.apply = real_apply
        print(f"    {label:26} frame {rows[-1][1]:6.2f}s   _finish {rows[-1][2]:6.2f}s   "
              f"checksum {int(rgb[::97, ::97].sum()):>12,}")

    (_, whole, fin), (_, _, fin_nog), (_, _, fin_stub) = rows
    print()
    print("    the vignette, the glow, the position   "
          f"{fin_stub:6.2f}s")
    print(f"    the colour table                       {fin_nog - fin_stub:6.2f}s")
    print(f"    the grain                              {fin - fin_nog:6.2f}s")
    print("                                           --------")
    print(f"    _finish                                {fin:6.2f}s   "
          f"of a {whole:.2f}s frame")
    print()
    print(f"  peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:,.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
