"""The developer screen must come up empty, and a new film must wipe the last one's print.

Both faults are in the same screenshot: a run that started with the *previous run's* print
still in the tray, and a roll that began with the *previous film's* last frame in it (roll
3 of 3, frame 0 of 4, showing a frame of roll 2).

They come from one place. `start()` resets the counters and the clock, but nothing hands the
tray or the drying line an empty state -- not when a run begins, and not when a roll begins.
And the clearing that does exist fires only when the roll *index* changes, which it does not
when a run begins again at roll one.

This drives the app's own path -- the panel's Start signal, the real develop, real prints --
and looks at the screen at the three moments that matter:

  * the instant Start is pressed a second time: nothing of the last run may be on screen;
  * the instant the next roll is announced, watched on the run's own progress signal so the
    screen has already handled that state when we look (no race): the last film's print must
    be gone;
  * and just afterwards, the new film's own frame must land in the tray, so the reset has
    not simply broken the feed.

    tools/check-reset.py FOLDER [shots]

Prints are written to $FILMLAB_CHECK_OUT if it is set, else to a fresh temporary directory.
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
# worker. The app is imported inside main() for that reason.

FAILURES: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(what)


def wait_for(app, until, seconds: float = 180.0) -> bool:
    """Pump the event loop until `until()` is true. Says whether it came true."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        app.processEvents()
        if until():
            return True
        time.sleep(0.02)
    return False


def settle(app, seconds: float = 1.5) -> None:
    """Let a stopped run's thread finish and its last signals land."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        app.processEvents()
        time.sleep(0.02)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    folder = Path(argv[0]).expanduser()
    shots = Path(argv[1]) if len(argv) > 1 else None

    from PySide6.QtWidgets import QApplication

    from filmlab.app import MainWindow
    from filmlab.engine.develop import Size

    app = QApplication.instance() or QApplication([])
    win = MainWindow(folder=str(folder))
    win.show()
    for _ in range(10):
        app.processEvents()

    screen = win.developing
    rolls = win.rolls.rolls
    usable = [r for r in rolls
              if getattr(r, "raws", "") and getattr(r, "record", None) is not None]
    print(f"\n  {folder.name}: {len(rolls)} roll(s), {len(usable)} with a record and RAW files")
    check("two rolls to work with", len(usable) >= 2, f"{len(usable)}")
    if len(usable) < 2:
        return 1
    first, second = usable[0], usable[1]

    out = os.environ.get("FILMLAB_CHECK_OUT") or None
    if out is None:
        import tempfile
        out = tempfile.mkdtemp(prefix="filmlab-reset-")
    Path(out).mkdir(parents=True, exist_ok=True)
    settings = {"size": Size.SMALL, "quality": 92, "key": "darkrooms", "ev": 0.0,
                "out": str(out), "tables": None, "films": {}}
    print(f"  at small size, prints to {out}")
    print(f"  {first.folder}: {first.frames} frames;  {second.folder}: {second.frames} frames")

    # -- run one: get a print in the tray, then stop ----------------------------------
    win.rolls.set_selected([first])
    win.rolls.open_develop()
    panel = win.rolls.panel
    began = time.monotonic()
    panel.started.emit([first], settings)          # the Start button's own signal
    got = wait_for(app, lambda: screen.tray._print is not None, 60)
    check("the first run put a print in the tray", got,
          f"after {time.monotonic() - began:.1f}s")
    # the line is as long as the roll the run is developing, which comes off the run's own
    # progress signal -- the signal says 2 frames for this roll
    slots = getattr(screen.drying, "_slots", None)
    check("the line is the roll's own length, not a fixed twelve",
          slots == int(first.frames), f"{slots} slots against the roll's {first.frames} frames")
    check("and hung that frame on the line", bool(screen.drying._pics),
          f"{len(screen.drying._pics)} hung")
    if screen._thread is not None and screen._thread.isRunning():
        screen.stop_thread()
    settle(app, 2.0)
    check("the stopped run left the screen showing what it made",
          screen.tray._print is not None)

    # -- run two: the instant Start is pressed ----------------------------------------
    began = time.monotonic()
    panel.started.emit([first, second], settings)
    check("Start leaves the tray empty", screen.tray._print is None)
    check("Start leaves the drying line empty", not screen.drying._pics,
          str(sorted(screen.drying._pics)))
    check("Start puts the counters back to nought",
          screen.v_developed.text().startswith("0/"), screen.v_developed.text())
    check("Start says which roll is on, not the last run's",
          "roll 1 of 2" in screen.place.text(), screen.place.text())

    # -- and the instant the next roll is announced -----------------------------------
    # Connected after the screen's own slot, so the screen has already handled this
    # state by the time we look: what we see is what the screen had at that moment.
    seen: dict = {}

    def watch(state: dict) -> None:
        if "caption" in state and state.get("roll_index") == 1 and "roll_two" not in seen:
            seen["roll_two"] = (state.get("caption"), screen.tray._print is None,
                                dict(screen.drying._pics))

    screen._thread.progress.connect(watch)
    announced = wait_for(app, lambda: "roll_two" in seen, 240)
    check("the second roll was announced", announced,
          f"after {time.monotonic() - began:.1f}s")
    if announced:
        caption, tray_empty, line = seen["roll_two"]
        print(f"    at that moment: film={caption!r} tray empty={tray_empty} "
              f"line={sorted(line)}")
        check("the new film wipes the last film's print", tray_empty)
        check("and the line with it", not line, str(sorted(line)))
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        for _ in range(5):
            app.processEvents()
        win.grab().save(str(shots / "developing-roll-change.png"))

    # -- and its own frames still arrive ----------------------------------------------
    landed = wait_for(app, lambda: screen.tray._print is not None, 60)
    check("the new film's own frame lands in the tray", landed)
    check("and hangs on the line", bool(screen.drying._pics),
          f"{len(screen.drying._pics)} hung")

    if screen._thread is not None and screen._thread.isRunning():
        screen.stop_thread()
    settle(app, 2.0)

    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
