"""What Lights on is handed, roll by roll: an entry, a count, and a sheet or none.

Reproduces his state -- a folder opened, a develop run from the panel with prints going
somewhere else, then the screen looked at -- and prints what the screen knows for every
roll, not just the one it happens to select. Renders the screen twice: as it opens, and
with a roll that has prints selected.

    tools/probe-lights.py FOLDER [OUT] [SHOTS]
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    folder = Path(argv[0]).expanduser()
    out = Path(argv[1]) if len(argv) > 1 else Path("/tmp/filmlab-lights-out")
    shots = Path(argv[2]) if len(argv) > 2 else None

    from PySide6.QtWidgets import QApplication

    from filmlab.app import MainWindow
    from filmlab.engine.develop import Size

    app = QApplication.instance() or QApplication([])
    win = MainWindow(folder=str(folder))
    win.show()
    for _ in range(10):
        app.processEvents()

    rolls = win.rolls.rolls
    usable = [r for r in rolls
              if getattr(r, "raws", "") and getattr(r, "record", None) is not None]
    print(f"\n  {folder.name}: {len(rolls)} rolls, {len(usable)} with a record and RAW files")
    for i, r in enumerate(usable[:4]):
        print(f"    [{i}] {r.folder}  {r.frames} frame(s)")

    # Develop the *second* roll, so the folder's first roll has no prints at all -- which
    # is his screen: the sheet empty, and the caption counting a roll it is not showing.
    out.mkdir(parents=True, exist_ok=True)
    victims = usable[:2] if len(usable) > 1 else usable[:1]
    settings = {"size": Size.SMALL, "quality": 92, "key": "darkrooms", "ev": 0.0,
                "out": str(out), "tables": None, "films": {}}
    print(f"\n  developing {[v.folder for v in victims]} at small into {out}")
    win.rolls.set_selected(list(victims))
    win.rolls.open_develop()
    ended: list[bool] = []
    win.developing.finished.connect(lambda ok: ended.append(ok))
    win.rolls.panel.started.emit(list(victims), settings)
    began = time.monotonic()
    while not ended and time.monotonic() - began < 300:
        app.processEvents()
        time.sleep(0.02)
    print(f"  run ended after {time.monotonic() - began:.1f}s, finished={ended}")
    landed = sorted(p.name for p in out.glob("*.jpg"))
    print(f"  prints on disk in {out.name}: {len(landed)}  {landed[:6]}")
    for _ in range(20):
        app.processEvents()

    if win.stack.currentIndex() != 3:
        win.go("lights")
    for _ in range(20):
        app.processEvents()

    lights = win.lights
    print(f"\n  {len(lights.rolls)} roll(s) listed, selection index {lights._current}")
    print(f"  prints the screen was handed: {sorted(lights._prints)}")
    print(f"  by roll number:               {sorted(lights._by_number)}")
    print()
    for i, roll in enumerate(lights.rolls):
        entry = lights._entry_for(roll)
        count = lights._count_for(roll)
        kind = "none" if entry is None else type(entry).__name__
        keys = sorted(entry) if isinstance(entry, dict) else ""
        pm = lights._sheet_pixmap(roll)
        print(f"  [{i}] {roll.folder[:34]:34s} count={count} entry={kind} {keys}")
        print(f"       sheet pixmap: {'None' if pm is None else f'{pm.width()}x{pm.height()}'}"
              f"{'   <- the empty composition is drawn' if pm is None else ''}")
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(shots / "lights-as-opened.png"))
        # and the same screen with a roll that has prints under it
        for i, roll in enumerate(lights.rolls):
            if lights._count_for(roll):
                lights._select(i)
                for _ in range(5):
                    app.processEvents()
                win.grab().save(str(shots / "lights-with-prints.png"))
                print(f"\n  selected [{i}] {roll.folder} ({lights._count_for(roll)} prints) "
                      f"and wrote lights-with-prints.png")
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
