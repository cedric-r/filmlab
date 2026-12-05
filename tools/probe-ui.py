"""The controls, clicked. Not rendered — clicked, and what came of it.

Every check that matters here is about a signal with nothing on the other end. A screen can
look finished and have buttons that move and do nothing, which is exactly what three of
them did:

* "Another source" on the rolls screen emitted into nothing;
* "Show in folder" on Lights on emitted into nothing, and had no folder to offer;
* the film shelf had no route in at all, so a whole screen was unreachable.

The dialogs are replaced rather than opened: a probe that waits for a file chooser is a
probe that hangs. What is asserted is what the program then did.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # a probe, not a window

REPO = Path('/home/cedric/workspace/filmlab')
sys.path.insert(0, str(REPO))

from PySide6.QtCore import QUrl                                   # noqa: E402
from PySide6.QtGui import QDesktopServices                        # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel   # noqa: E402

from filmlab import theme                                          # noqa: E402
from filmlab.app import ROUTES, MainWindow                         # noqa: E402
from filmlab.model import Roll, Stock                              # noqa: E402
from filmlab.screens.rolls import RollCard                          # noqa: E402

FAILED: list[str] = []


def ok(cond, what):
    if not cond:
        FAILED.append(what)
        print(f"   FAIL {what}")


app = QApplication.instance() or QApplication(sys.argv[:1])
app.setStyleSheet(theme.stylesheet())

# --- another source -------------------------------------------------------
elsewhere = Path(tempfile.mkdtemp(prefix="another-"))
(elsewhere / "100CANON").mkdir()
(elsewhere / "100CANON" / "ROLL_099.TXT").write_text(
    "film: portra400\nloaded: 2026-11-29 10:00:00\nholds: 36\n")
asked: list[str] = []


def chooser(_parent, _title, start="", *_a):
    asked.append(str(start))
    return str(elsewhere / "100CANON")


QFileDialog.getExistingDirectory = chooser
win = MainWindow(demo=True)
win.resize(1440, 900)
win.show()
app.processEvents()

win.rolls.rail.another.click()
app.processEvents()
ok(bool(asked), "Another source asks for a folder")
ok(win.source is not None and win.source.path == str(elsewhere / "100CANON"),
   f"and the source becomes that folder: {getattr(win.source, 'path', None)}")
ok(win.header.source.text() == "100CANON",
   f"and the header says so: {win.header.source.text()!r}")
ok(ROUTES[win.stack.currentIndex()] == "rolls", "and the rolls are what is shown")
print(f"  another source: asked, opened {elsewhere.name}, source now {win.source.path}")

# --- show in folder -------------------------------------------------------
prints = Path(tempfile.mkdtemp(prefix="prints-"))
from PIL import Image                                            # noqa: E402

for n, tone in (("01_IMG_7794.jpg", 60), ("02_IMG_7795.jpg", 200)):
    Image.new("L", (48, 72), tone).save(prints / n)
roll = Roll(stock=Stock("cinestill800t", "CineStill 800T", "CineStill", 800, "cine"),
            folder="Nov1129 CineStill800T", date="ROLL 108  ·  29 NOV 2026",
            frames=2, total=36, developed=True)

# a roll's card says how the roll was rated, and a roll at box speed says nothing about it
for rated, want in ((1, "push +1"), (-1, "pull -1"), (0, None)):
    card = RollCard(Roll(stock=Stock("portra400", "Kodak Portra 400", "Kodak", 400, "colour"),
                         folder="Dec1205 KodakPortra400", date="ROLL 042  ·  5 DEC 2026",
                         frames=1, total=36, push=rated))
    app.processEvents()
    said = [w.text() for w in card.findChildren(QLabel)
            if "push" in w.text() or "pull" in w.text()]
    if want:
        ok(any(want in s for s in said), f"a roll rated {rated:+d} says so on its card: {said}")
    else:
        ok(not said, f"a roll at box speed says nothing about a rating: {said}")
win.lights.show_lights([roll], {"Nov1129 CineStill800T": {
    "paths": [str(prints / "01_IMG_7794.jpg"), str(prints / "02_IMG_7795.jpg")],
    "number": None, "ours": True, "at": 0}})
win.go("lights")
app.processEvents()

opened: list[str] = []
QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toLocalFile()) or True)
win.lights.show_btn.click()
app.processEvents()
ok(bool(opened), "Show in folder opens something")
ok(Path(opened[0]) == prints if opened else False,
   f"and it is the folder the prints are in: {opened[:1]}")
print(f"  show in folder: {opened[:1]}")

# --- the shelf has a way in, and a film can be picked off it --------------
ok("films" in ROUTES, "the shelf is a route")
win.show_supply()
app.processEvents()
win.supply.browse.emit()
app.processEvents()
ok(ROUTES[win.stack.currentIndex()] == "films",
   f"the supply's link opens the shelf: {ROUTES[win.stack.currentIndex()]}")

before = win.supply.film.currentData()
cards = win.films.findChildren(type(win.supply))  # any widget; filtered below
from filmlab.screens.films import FilmCard                        # noqa: E402

cards = win.films.findChildren(FilmCard)
ok(len(cards) == 68, f"the shelf shows all 68 cans: {len(cards)}")
target = next((c for c in cards if c.stock.key == "hp5"), None)
ok(target is not None, "and hp5 is one of them")
if target is not None:
    target.clicked.emit(target.stock.key)          # the card's own signal, as a click sends
    app.processEvents()
    ok(win.supply.film.currentData() == "hp5",
       f"picking it sets the supply's film: {win.supply.film.currentData()}")
    ok(ROUTES[win.stack.currentIndex()] == "supply",
       f"and comes back to the supply: {ROUTES[win.stack.currentIndex()]}")
    print(f"  the shelf: picked hp5, supply went from {before} to {win.supply.film.currentData()}")

# --- and back, without picking anything ----------------------------------
win.films.back.emit()
app.processEvents()
ok(ROUTES[win.stack.currentIndex()] in ("supply", "rolls"),
   f"Back leaves the shelf for where it was opened from: {ROUTES[win.stack.currentIndex()]}")

# --- the gear is gone -----------------------------------------------------
from PySide6.QtWidgets import QMessageBox, QPushButton            # noqa: E402

gears = [b for b in win.findChildren(QPushButton) if b.text() == "⚙"]
ok(not gears, f"the header has no gear that does nothing: {len(gears)} found")

# --- nothing is drawn with nothing listening ------------------------------
# Qt counts the receivers of a signal, given as SIGNAL() text: a checkable pill reports on
# toggled and so is wired, a plain button must report on clicked.
dead = []
seen = []
for index in range(win.stack.count()):
    screen = win.stack.widget(index)
    if screen is None or screen in seen:
        continue
    seen.append(screen)
    for button in screen.findChildren(QPushButton):
        # a plain button is the kind that is wired straight to its own click. A subclass
        # reports through a signal of its own (the strips' Frames button is one), and a
        # checkable one reports on toggled and works.
        if type(button) is not QPushButton or button.isCheckable() or not button.text():
            continue
        if button.receivers("2clicked()") == 0:
            dead.append(f"{type(screen).__name__}: {button.text()!r}")
ok(not dead, f"every button that is drawn does something; these do not: {dead}")
print(f"  no button is drawn without a receiver on clicked ({len(dead)} found)")

# --- the home screen reaches the supply ----------------------------------
win.go("connect")
app.processEvents()
ok(hasattr(win.connect, "supply_btn"), "the first screen has a way to the film supply")
win.connect.supply_btn.click()
app.processEvents()
ok(ROUTES[win.stack.currentIndex()] == "supply",
   f"and it opens the supply: {ROUTES[win.stack.currentIndex()]}")
print(f"  home screen: the supply link opens {ROUTES[win.stack.currentIndex()]}")

# --- Back returns to where the screen was opened from ---------------------
win.go("connect")
app.processEvents()
win.connect.supply_btn.click()
app.processEvents()
win.supply.back.emit()
app.processEvents()
ok(ROUTES[win.stack.currentIndex()] == "connect",
   f"Back from the supply opened on the home screen returns home: "
   f"{ROUTES[win.stack.currentIndex()]}")

win.go("rolls")
app.processEvents()
win.show_supply()
app.processEvents()
win.supply.back.emit()
app.processEvents()
ok(ROUTES[win.stack.currentIndex()] == "rolls",
   f"and opened from the rolls it returns to the rolls: {ROUTES[win.stack.currentIndex()]}")
print("  Back: home -> supply -> home, and rolls -> supply -> rolls")

# --- and the one button that could only be honest ------------------------
said: list[str] = []
QMessageBox.information = staticmethod(
    lambda _parent, title, text, *a, **k: said.append(f"{title}: {text}") or None)
win.go("connect")
app.processEvents()
win.connect.why.click()
app.processEvents()
ok(bool(said), "Not showing up? says something")
ok(any("does not look for a camera" in line for line in said),
   f"and what it says is true: {said[:1]}")
print(f"  Not showing up?: {said[0][:96] if said else 'nothing'}")

if FAILED:
    print(f"\nprobe-ui: {len(FAILED)} failed")
    sys.exit(1)
print("\nprobe-ui: all good — every control that is drawn does something")