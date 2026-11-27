"""The drying line holds exactly the roll: one slot a frame, and not a fixed twelve.

It was three strips of four whatever was being developed, so a two-frame roll showed twelve
empty frames and a thirty-six frame roll showed the first twelve and read no more. This asks
the line for each roll length in turn, hands it a print for every frame of that roll, and
checks that every slot took one and that no slot beyond the roll exists.

    tools/check-drying.py PRINT [shots]

PRINT is any developed print, used for every slot; a small one keeps this quick.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAILURES: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(what)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    where = Path(argv[0]).expanduser()
    shots = Path(argv[1]) if len(argv) > 1 else None
    if not where.is_file():
        print(f"  no print at {where}")
        return 2

    from PySide6.QtWidgets import QApplication

    from filmlab.screens.developing import DryingLine

    app = QApplication.instance() or QApplication([])
    line = DryingLine()
    line.resize(1440, 120)
    line.show()
    for _ in range(5):
        app.processEvents()

    check("the line can be told how long the roll is",
          callable(getattr(line, "set_frames", None)),
          "no set_frames at all: the line is a fixed length")
    if not callable(getattr(line, "set_frames", None)):
        print(f"\n  {len(FAILURES)} failed: the line cannot hold a roll")
        return 1

    print()
    for n in (1, 2, 4, 5, 8, 10, 12, 36):
        line.set_frames(n)
        slots = getattr(line, "_slots", None)
        # every frame of the roll gets a print
        for k in range(1, n + 1):
            line.set_picture(k, where)
        filled = sorted(getattr(line, "_pics", {}))
        # and a frame past the end of the roll is not one of its frames
        line.set_picture(n + 1, where)
        after = sorted(getattr(line, "_pics", {}))
        strips = getattr(line, "_strips", lambda: [])()
        check(f"a {n} frame roll is {n} slot{'s' if n != 1 else ''}, all of them filled",
              slots == n and filled == list(range(n)) and after == filled,
              f"slots={slots} filled={len(filled)} after one beyond={len(after)} "
              f"strips={strips}")
        if shots and n in (10, 36):
            shots.mkdir(parents=True, exist_ok=True)
            for _ in range(5):
                app.processEvents()
            line.grab().save(str(shots / f"line-{n}-frames.png"))
    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    # A bare widget leaves Qt half-built at exit and the interpreter dies in its own
    # teardown -- `none_dealloc: refcount error in a C extension` -- *after* the assertions
    # have passed, which turns a passing check into a crash. The window harness and the
    # built app are both clean; this probe leaves before that can happen.
    _code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(_code)
