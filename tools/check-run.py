"""A roll through the window: the panel's decision, the run, and what lands.

Opens a folder the way the window does, takes the settings the Develop panel
builds, runs the develop on the window's own thread, and then reads the folder
back the way the screens read it. Nothing is mocked -- it is the app's own path --
and it runs under the offscreen platform, so it can be run headless.

    tools/check-run.py FOLDER [half|full|small|medium|large] [stop-after-seconds] [shots]

``stop-after-seconds`` exercises Stop: the run is broken off mid-roll. The prints
that land are real, so point this at a copy of a folder, never at a card you care
about. `shots` is a directory to write the three screens into.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# NB: no Qt at module scope. `multiprocessing` spawns by re-importing the parent's
# __main__, which is this file, so anything imported here is imported again by every
# worker -- and a worker that imports the window costs seconds before it develops
# anything. Importing the app inside main() is what keeps this a measurement of the
# app rather than of itself.

FAILURES: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(what)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    folder = Path(argv[0]).expanduser()
    size = (argv[1] if len(argv) > 1 else "half").lower()
    stop_after = float(argv[2]) if len(argv) > 2 else 0.0
    shots = Path(argv[3]) if len(argv) > 3 else None

    from PySide6.QtWidgets import QApplication

    from filmlab.app import MainWindow
    from filmlab.library import pictures, printed_under, scan

    app = QApplication.instance() or QApplication([])
    win = MainWindow(folder=str(folder))
    win.show()
    for _ in range(10):
        app.processEvents()

    rolls = win.rolls.rolls
    frames = sum(int(r.frames) for r in rolls)
    print(f"\n  {folder.name}: {len(rolls)} roll(s), {frames} frame(s), "
          f"developing at {size}{' then stopping' if stop_after else ''}")

    check("the window found rolls", bool(rolls))
    check("every roll knows where its RAW files are",
          all(getattr(r, "raws", "") for r in rolls))
    check("every roll carries the camera's record",
          all(getattr(r, "record", None) is not None for r in rolls))
    if not rolls:
        return 1

    win.rolls.set_selected(rolls)
    win.rolls.open_develop()
    panel = win.rolls.panel
    settings = dict(panel.settings())
    print(f"  the panel asked for: size={settings['size']!r} "
          f"quality={settings['quality']} key={settings['key']!r} "
          f"out={settings['out']!r} films={settings['films']!r}")

    ended: list[bool] = []
    win.developing.finished.connect(lambda ok: ended.append(ok))

    began = time.monotonic()
    if size in ("full", "half"):
        panel.started.emit(list(rolls), settings)          # the Start button's own signal
    else:
        settings["size"] = settings["size"].__class__[size.upper()]
        win.rolls.develop_with.emit(list(rolls), settings)

    stopped = False
    thread = win.developing._thread
    while thread is not None and thread.isRunning():
        app.processEvents()
        time.sleep(0.02)
        if stop_after and not stopped and time.monotonic() - began >= stop_after:
            stopped = True
            print(f"  stopping after {time.monotonic() - began:.1f}s")
            win.developing.stop_thread()
            if shots:
                shots.mkdir(parents=True, exist_ok=True)
                win.grab().save(str(shots / "developing-stopped.png"))
            thread = win.developing._thread
    for _ in range(40):
        app.processEvents()
        time.sleep(0.02)
    took = time.monotonic() - began

    print(f"  the run ended after {took:.1f}s; the screen said finished={ended[-1] if ended else None}")
    check("the run ended and said so", bool(ended))
    check("a stopped run does not claim it finished", bool(ended) and ended[-1] is (not stopped))

    # -- what is on disk now, read the way the screens read it -------------------------
    source, after, prints = scan(folder)
    under = printed_under(prints)
    for roll in after:
        entry = under.get(getattr(roll, "record", None) and roll.record.number)
        print(f"  {roll.folder}: {roll.frames}/{roll.total} frames, badge={roll.badge!r}, "
              f"prints on disk={len(pictures(roll, prints))}"
              + (f", sheet={entry['sheet'].name}" if entry and entry["sheet"] else ""))

    developed = [r for r in after if r.developed]
    landed = sum(len(pictures(r, prints)) for r in after)
    check("the folder describes what was developed", bool(developed))
    if stopped:
        check("a stopped run left some prints and not the rest", 0 < landed < frames,
              f"{landed} of {frames}")
    else:
        check("every frame the record names was printed", landed == frames,
              f"{landed} of {frames}")
    check("roll 096's prints are ours, with the record beside them",
          any(e["sheet"] for e in under.values()))

    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        for name in ("rolls", "lights"):
            win.go(name)
            for _ in range(5):
                app.processEvents()
            win.grab().save(str(shots / f"{name}.png"))
        print(f"  screens written to {shots}")

    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
