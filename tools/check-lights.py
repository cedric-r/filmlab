"""Lights on: does it open on a roll that has prints, and does it say when a roll has none?

His screen: the caption counting fourteen prints, the sheet empty, and the roll selected the
one the run covered that has nothing under it. Two faults sit in that:

  * the screen opened on the first roll in the list whatever it held, so a list whose first
    roll was never developed showed the empty composition under a caption counting prints it
    was not showing;
  * the empty composition said nothing, so "this roll has not been printed" and "the sheet
    could not be made" looked exactly alike.

This hands the screen real print folders and rolls that have none, in the order his list has
them, and asks what it opened on and what it says. It needs a folder of prints made by an
earlier run (tools/probe-lights.py makes one), so it reads rather than develops.

    tools/check-lights.py FOLDER PRINTS_FOLDER [shots]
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
    if len(argv) < 2:
        print(__doc__)
        return 2
    folder, prints_folder = Path(argv[0]).expanduser(), Path(argv[1]).expanduser()
    shots = Path(argv[2]) if len(argv) > 2 else None

    from PySide6.QtWidgets import QApplication

    from filmlab.app import MainWindow
    from filmlab.library import read_prints

    app = QApplication.instance() or QApplication([])
    prints = read_prints(prints_folder)
    print(f"\n  {prints_folder.name}: prints for {len(prints)} folder(s) {sorted(prints)[:4]}")
    check("the prints folder holds something to work with", bool(prints))
    if not prints:
        return 1

    win = MainWindow(folder=str(folder))
    win.show()
    for _ in range(10):
        app.processEvents()

    rolls = win.rolls.rolls
    printed = [r for r in rolls if r.folder in prints]
    bare = [r for r in rolls if r.folder not in prints and int(r.frames)]
    print(f"  {len(rolls)} roll(s): {len(printed)} with prints, {len(bare)} without")
    check("a roll with prints and a roll without", bool(printed) and bool(bare))
    if not (printed and bare):
        return 1

    # his order: the roll that has nothing under it comes first in the list
    lights = win.lights
    lights.show_lights([bare[0], printed[0]], prints, 85)
    for _ in range(5):
        app.processEvents()
    print(f"\n  list = [{bare[0].folder} (no prints), {printed[0].folder} "
          f"({len(prints[printed[0].folder]['paths'])} prints)]")
    check("it opened on the roll that has prints, not the first in the list",
          lights._current == 1, f"index {lights._current}")
    check("and that roll's sheet is a real one",
          lights.sheet._pixmap is not None and not lights.sheet._pixmap.isNull())
    note = getattr(lights.sheet, "_note", None)
    check("with nothing to explain", note == "", repr(note))
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        win.go("lights")           # show_lights fills the widget; this brings it forward
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(shots / "lights-opens-on-prints.png"))

    # and the roll with nothing under it says so
    lights._select(0)
    for _ in range(5):
        app.processEvents()
    note = getattr(lights.sheet, "_note", None)
    check("a roll that was never printed says so on the sheet",
          note is not None and "not been printed" in note, repr(note))
    check("and it is not pretending to have a sheet", lights.sheet._pixmap is None)
    if shots:
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(shots / "lights-undeveloped-roll.png"))

    # a roll whose prints are there but whose sheet cannot be read is a failure of its
    # own, and said differently
    name = printed[0].folder
    broken = dict(prints[name])
    broken["sheet"] = Path("/nonexistent/ROLL_000_contact.jpg")
    lights.show_lights([printed[0]], {name: broken}, 85)
    for _ in range(5):
        app.processEvents()
    note = getattr(lights.sheet, "_note", None)
    check("prints with no sheet that can be read says that instead",
          note is not None and "no contact sheet" in note, repr(note))

    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
