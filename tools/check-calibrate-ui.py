"""The noise library in the window: the warning, the two buttons, and the screen behind them.

The requirement this checks is one sentence long -- *when the rolls to process are loaded, say so
if the camera has not been measured, and offer to measure it* -- and every part of it can look
finished while doing nothing:

* a warning that never appears, because the panel's signal goes nowhere;
* a Calibrate button that opens nothing, because the screen has no route;
* a screen whose Build button is drawn and not connected;
* a library that is written and then not consulted, so a calibrated camera prints the same as an
  uncalibrated one.

So each of those is clicked or emitted here, and what the program did is what is asserted. The
dialog is replaced rather than shown, because a probe that waits for a modal is a probe that
hangs. The real measurement (ten frames, a minute of arithmetic) is not run here: what is
asserted is the command it would run, and `check-calibrate.py` runs the measurement itself.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")     # a probe, not a window

REPO = Path("/home/cedric/workspace/filmlab")
WEDGE = Path.home() / "workspace/wedges/6D/raw"
sys.path.insert(0, str(REPO))

FAILED: list[str] = []


def ok(cond, what):
    if not cond:
        FAILED.append(what)
        print(f"   FAIL {what}")


def note(what):
    print(f"   ..   {what}")


# the library this check writes to, so it can neither read nor disturb a real one
LIBRARY = Path(tempfile.mkdtemp(prefix="filmlab-library-"))
os.environ["FILMLAB_BODIES"] = str(LIBRARY)

from PySide6.QtWidgets import QApplication, QFileDialog          # noqa: E402

from filmlab import bodies, calibrate, theme                     # noqa: E402
from filmlab import app as app_module                            # noqa: E402
from filmlab.app import ROUTES, MainWindow                       # noqa: E402
from filmlab.screens.calibrate import (CalibrateScreen, UnknownBodyDialog,   # noqa: E402
                                       isos_said)

app = QApplication.instance() or QApplication(sys.argv[:1])
app.setStyleSheet(theme.stylesheet())

frames = sorted(WEDGE.glob("*.CR2")) if WEDGE.is_dir() else []
if not frames:
    print(f"  the wedge is not here ({WEDGE}), so there is nothing to read a camera from.")
    print("  this check needs the 6D ISO ladder: the ten flat frames of one camera.")
    raise SystemExit(0)

# --- the library's own two questions ----------------------------------------------
missing = bodies.unknown_in([WEDGE])
ok(len(missing) == 1, f"an empty library reports the camera as unknown (got {missing!r})")
ok(missing and missing[0][0] == "Canon EOS 6D", f"the camera is read from the frames: {missing!r}")
model, serial = missing[0]
ok(bodies.for_frame(frames[0]) is None, "for_frame finds no profile before one is written")

theirs = bodies.Profile(model=model, serial=serial, created="2026-11-30",
                        measured={"100": {"luma": 3.2, "rg": 6.7, "bg": 6.7, "rel": 0.0102,
                                          "frames": 1},
                                  "800": {"luma": 11.3, "rg": 17.5, "bg": 17.5, "rel": 0.0266,
                                          "frames": 1}})
theirs.save()
ok(bodies.unknown_in([WEDGE]) == [], "a written profile makes the camera known")
ok(bodies.for_frame(frames[0]) is not None, "and the develop path now finds it -- it is used")
plan = bodies.for_frame(frames[0]).plan(800)
ok(plan and plan[0] > 0, f"so a frame at ISO 800 is denoised at strength {plan and plan[0]:.2f}")
ok(bodies.for_frame(frames[0]).plan(100) is None, "and at base ISO nothing happens at all")
ok(len(bodies.all_profiles()) == 1, "the library holds exactly what was written")
ok(any(p.model == model for p in bodies.all_profiles()), "and lists it by name")
theirs.path().unlink()                                     # back to an empty library

# --- the warning -----------------------------------------------------------------
asked: list = []


class FakeDialog:
    """The dialog, replaced: what is asserted is what the window does with the answer."""

    answer = "ignore"

    def __init__(self, cameras, parent=None):
        asked.append((list(cameras), parent))
        self.chosen = ""

    def exec(self):
        self.chosen = FakeDialog.answer
        return 1


app_module.UnknownBodyDialog = FakeDialog

win = MainWindow(demo=True)
ok(len(win.rolls.rolls) > 0, "the demo window has rolls to develop")
roll = win.rolls.rolls[0]
roll.raws = str(WEDGE)

FakeDialog.answer = "ignore"
win.rolls.develop_opened.emit([roll])
ok(len(asked) == 1, "the panel opening asks about the camera")
ok(asked and asked[0][0] and asked[0][0][0][0] == "Canon EOS 6D",
   f"and the camera it asks about is the one in the rolls: {asked!r}")
ok(ROUTES[win.stack.currentIndex()] != "calibrate", "Ignoring stays on the rolls, with no denoise")

FakeDialog.answer = "calibrate"
asked.clear()
win.rolls.develop_opened.emit([roll])
ok(ROUTES[win.stack.currentIndex()] == "calibrate", "Calibrate goes to the noise library screen")
ok(win.calibrate.wanted and win.calibrate.wanted[0] == "Canon EOS 6D",
   "and the screen is told which camera was missing")

theirs.save()
asked.clear()
win.rolls.develop_opened.emit([roll])
ok(not asked, "a camera already measured asks nothing at all")
theirs.path().unlink()

# --- the screen ------------------------------------------------------------------
screen = CalibrateScreen()
ok(screen.build.isEnabled() is False, "Build is dead until shots are chosen")
ok(screen.choose.receivers("2clicked()") == 1, "the shots button has something on the other end")
ok(screen.build.receivers("2clicked()") == 1, "so has Build")
ok(screen.back_btn.receivers("2clicked()") == 1, "so has Back")
ok(len(screen.holdings.text()) > 0, "the empty library says what the emptiness means")

where = Path(tempfile.mkdtemp(prefix="shots-"))
qd = QFileDialog.getExistingDirectory
QFileDialog.getExistingDirectory = lambda *a, **k: str(WEDGE)
try:
    screen.choose.click()
finally:
    QFileDialog.getExistingDirectory = qd
ok(screen.shots_where == [WEDGE], f"choosing a folder takes it: {screen.shots_where}")
ok(screen.build.isEnabled(), "and with the wedge's ten frames Build comes alive")
ok("Canon EOS 6D" in screen.found.text(), f"the shots are named: {screen.found.text()!r}")
ok("25600" in screen.found.text(), "with the ISOs they were shot at")
ok(screen.ask.isHidden(), "and no mismatch is claimed when the camera is the right one")

screen.set_camera(("Canon EOS 5D Mark III", ""))
ok(not screen.ask.isHidden(), "shots from another camera than the one asked about are said so")
screen.set_shots(where)                       # an empty folder: nothing readable in it
ok("nothing readable" in screen.found.text(), f"an empty folder says so: {screen.found.text()!r}")
ok(screen.build.isEnabled() is False, "and Build stays dead")

# the command the screen spawns is not a string, it is a program: run it, or a wrong command
# looks exactly like a right one
library = Path(tempfile.mkdtemp(prefix="filmlab-ui-library-"))
env = dict(os.environ, FILMLAB_BODIES=str(library))
ran = subprocess.run(calibrate.command([WEDGE]), capture_output=True, text=True, env=env,
                     timeout=1800)
wrote = sorted(p.name for p in library.glob("*.json"))
ok(ran.returncode == 0 and bool(wrote),
   f"the command the screen runs really measures, in a process: exit {ran.returncode}, "
   f"wrote {wrote}")

argv = calibrate.command([WEDGE])
ok(argv[0].endswith("python") or "python" in Path(argv[0]).name,
   f"the measurement is run by python: {argv[0]!r}")
ok(argv[1:3] == ["-m", "filmlab.calibrate"], f"through the module's own entry: {argv[1:3]!r}")
ok(argv[-1] == str(WEDGE), "on the shots that were chosen")
ok(isos_said([100, 200, 400, 800]) == "100, 200, 400, 800", "ISOs as a person says them")
ok(isos_said([100, 200, 400, 800, 1600, 3200, 6400, 12800]) == "100–12800 (8 ISOs)",
   f"and as a range when there are too many: {isos_said([100, 200, 400, 800, 1600, 3200, 6400, 12800])!r}")

# --- the way in from the first screen --------------------------------------------
win2 = MainWindow()
win2.connect.library_btn.click()
ok(ROUTES[win2.stack.currentIndex()] == "calibrate", "the first screen reaches the library too")
ok(win2.calibrate.back_btn.receivers("2clicked()") == 1, "and Back is connected")
win2.calibrate.back_btn.click()
ok(ROUTES[win2.stack.currentIndex()] == "connect", "Back goes where it was opened from")
win2.go("rolls")                      # opened again from somewhere else entirely
win2.show_calibrate(None)
win2.calibrate.back_btn.click()
ok(ROUTES[win2.stack.currentIndex()] == "rolls",
   "and where it was opened from is remembered, not guessed")

print()
if FAILED:
    print(f"  {len(FAILED)} thing(s) wrong")
    raise SystemExit(1)
print("  all good: the warning appears for an unmeasured camera, Ignore means no denoise and")
print("  Calibrate reaches a screen that takes shots and builds the library that the develop")
print("  path then consults")
