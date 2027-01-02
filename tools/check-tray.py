#!/usr/bin/env python3
"""The print comes up out of the developer: solid safelight red first, then the picture.

A landed print used to appear whole and at once, the instant its file was written. It is
a sheet under a red light: it starts as the blank sheet and rises through PRINT_COME_UP
seconds to the whole picture. This gives the tray a white print, samples it as it comes
up and asks that it is solid red at the start, part-way in the middle, the picture at the
end -- and that every new print starts the rise again.

    tools/check-tray.py [SHOTS]
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAILURES: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(what)


def pump(app, seconds: float) -> None:
    """Let the event loop run for that long, so the tray's own clock can advance."""
    end = time.monotonic() + seconds
    while True:
        app.processEvents()
        if time.monotonic() >= end:
            return
        time.sleep(0.01)


def main(argv: list[str]) -> int:
    from PySide6.QtGui import QColor, QImage, QPixmap
    from PySide6.QtWidgets import QApplication

    from filmlab import theme
    from filmlab.screens.developing import PRINT_COME_UP, Tray

    shots = Path(argv[0]) if argv else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    app = QApplication.instance() or QApplication([])
    tray = Tray()
    tray.resize(800, 600)
    tray.show()
    pump(app, 0.05)

    blank = QColor(theme.SAFELIGHT)
    white = QColor(255, 255, 255)
    pic = QImage(600, 400, QImage.Format.Format_RGB32)
    pic.fill(white)
    photo = QPixmap.fromImage(pic)

    # the middle of the widget is the middle of the print, above the developer line
    x, y = tray.width() // 2, tray.height() // 2

    def sample() -> QColor:
        return tray.grab().toImage().pixelColor(x, y)

    def how_far_up(c: QColor) -> float:
        """0 at the blank sheet, 1 at the white print."""
        span = white.red() - blank.red()
        return (c.red() - blank.red()) / span if span else 0.0

    check("the duration is a named, finite number of seconds",
          0.3 <= float(PRINT_COME_UP) <= 5.0, f"PRINT_COME_UP = {PRINT_COME_UP}")

    # 1. a print lands: the sheet is solid red, not the picture
    tray.set_photo(photo, 1, 20)
    app.processEvents()
    first = sample()
    check("a landed print starts as the solid safelight sheet",
          abs(first.red() - blank.red()) <= 2 and abs(first.green() - blank.green()) <= 2
          and abs(first.blue() - blank.blue()) <= 2,
          f"{first.name()} vs {blank.name()}")

    # 2. it comes up gradually: part-way at the middle, and rising all the while
    seen: list[tuple[float, int]] = []
    t0 = time.monotonic()
    while time.monotonic() - t0 < float(PRINT_COME_UP) * 0.78:
        pump(app, 0.05)
        seen.append((time.monotonic() - t0, sample().red()))
    mid = [r for (t, r) in seen if float(PRINT_COME_UP) * 0.3 <= t <= float(PRINT_COME_UP) * 0.75]
    check("part-way through the rise the picture is part-way up",
          bool(mid) and all(blank.red() + 3 < r < white.red() - 3 for r in mid),
          f"red channel at mid: {mid[:4]}")
    rising = all(b >= a for (a, b) in zip([r for _, r in seen], [r for _, r in seen][1:]))
    steps = len({r for _, r in seen})
    check("it rises rather than jumping",
          rising and steps >= 4, f"{steps} distinct values sampled, monotonic={rising}")

    # 3. and when the time is up it is the picture itself, and the timer has stopped
    pump(app, float(PRINT_COME_UP) * 0.30)
    last = sample()
    check("after PRINT_COME_UP the print is the whole picture",
          last.red() == white.red() and last.green() == white.green()
          and last.blue() == white.blue(), f"got {last.name()}")
    check("the clock stops when the print is up", not tray._up_timer.isActive(),
          f"fade at {getattr(tray, '_up', None)}")
    if shots:
        tray.grab().save(str(shots / "tray-up.png"))

    # 4. the next print starts over from the blank sheet
    tray.set_photo(photo, 2, 20)
    app.processEvents()
    again = sample()
    check("a new print starts again from the blank sheet",
          abs(again.red() - blank.red()) <= 2 and getattr(tray, "_up", 1.0) < 0.1,
          f"{again.name()}, fade {getattr(tray, '_up', None)}")

    # 5. no print is no print: the timer is not left running behind the field
    tray.set_photo(None)
    app.processEvents()
    check("no print clears it and stops the clock",
          tray._print is None and not tray._up_timer.isActive() and tray._up == 1.0)

    # 6. and the screen's own feed is what starts the rise: the progress state a frame
    #    makes as it lands (its `picture` path) puts the print in the tray at the sheet
    import tempfile
    from filmlab.screens.developing import DevelopingScreen

    screen = DevelopingScreen()
    screen.resize(1440, 900)
    screen.show()
    pump(app, 0.05)
    with tempfile.TemporaryDirectory(prefix="filmlab-tray-") as d:
        jpg = Path(d) / "01_frame.jpg"
        pic.save(str(jpg))
        screen._on_progress({"picture": str(jpg), "frame_no": 1, "developed": 1,
                             "elapsed": 1, "left": 0})
        app.processEvents()
        landed = screen.tray._print is not None
        at_sheet = getattr(screen.tray, "_up", 1.0) < 0.2
        check("a frame's progress state puts a blank sheet in the tray", landed and at_sheet,
              f"landed={landed} fade={getattr(screen.tray, '_up', None)}")
        pump(app, float(PRINT_COME_UP) + 0.2)
        check("and the screen's own tray comes up to the picture",
              getattr(screen.tray, "_up", 0.0) == 1.0,
              f"fade={getattr(screen.tray, '_up', None)}")

    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed: ' + ', '.join(FAILURES)}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    _code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(_code)
