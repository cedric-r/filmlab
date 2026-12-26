"""filmlab — the shell: a header, a stack of screens, and the routes.

Five screens, in the order Darkrooms has them: Connect -> Film rolls ->
Develop -> Developing -> Lights on. Develop is a panel over the rolls rather
than a screen of its own, which is how Darkrooms does it and how it reads best:
you are still looking at the rolls while you choose what to do with them.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import bodies, theme
from . import __version__ as _VERSION
from .library import elapsed as printed_seconds, read_prints, scan
from .model import Roll, Source
from .screens.calibrate import CalibrateScreen, UnknownBodyDialog
from .screens.connect import ConnectScreen
from .screens.develop_panel import DevelopPanel
from .screens.developing import DevelopingScreen
from .screens.films import FilmsScreen
from .screens.lights import LightsScreen
from .screens.placeholder import PlaceholderScreen
from .screens.rolls import RollsScreen
from .screens.supply import SupplyScreen

#: the four screens in the stack, then the two routes that are not screens of their
#: own: `films` is a modal, and `develop` is a panel over the rolls
ROUTES = ("connect", "rolls", "supply", "developing", "lights", "films",
          "calibrate", "develop")
# every screen in the stack carries its own index; "develop" is the
# panel, which is not a screen at all and is opened over the rolls

class Aperture(QWidget):
    """The mark: an amber tile with a dark lens in it."""

    def __init__(self, size: int = 24, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.AMBER))
        p.drawRoundedRect(QRectF(0, 0, w, w), w * 0.30, w * 0.30)
        p.setBrush(QColor(theme.AMBER_INK))
        p.drawEllipse(QPointF(w / 2, w / 2), w * 0.26, w * 0.26)
        p.setBrush(QColor(theme.AMBER))
        p.drawEllipse(QPointF(w / 2, w / 2), w * 0.11, w * 0.11)
        p.end()


class Header(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(theme.HEADER_HEIGHT)
        self.setStyleSheet("border-bottom:1px solid #2b2a27;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 0, 20, 0)
        lay.setSpacing(10)
        lay.addWidget(mark_widget())
        word = QLabel("FILMLAB")
        word.setProperty("role", "wordmark")
        lay.addWidget(word)
        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setFixedHeight(18)
        sep.setStyleSheet("background:#2b2a27;")
        lay.addSpacing(2)
        lay.addWidget(sep)
        lay.addSpacing(2)
        self.source = QLabel("no source")
        self.source.setProperty("role", "faint")
        lay.addWidget(self.source)
        lay.addStretch(1)
        self.state = QLabel("")
        self.state.setProperty("role", "amber-label")
        lay.addWidget(self.state)

    def set_source(self, text: str):
        self.source.setText(text or "no source")

    def set_state(self, text: str):
        self.state.setText(text)


#: the mark. The .ico first: it holds 256 down to 16, so a taskbar or a title bar picks a crisp
#: size instead of scaling one bitmap down.
_ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = next((p for p in (_ASSETS / "filmlab.ico", _ASSETS / "logo.png") if p.is_file()), None)
LOGO_PNG = next((p for p in (_ASSETS / "logo.png", _ASSETS / "filmlab.ico") if p.is_file()), None)
#: how big the mark is in the header, in points
MARK = 28


def mark_widget(size: int = MARK) -> QWidget:
    """The application's mark, or the painted stand-in if the asset is not there.

    A missing asset must not stop the window opening -- and must not leave a hole in the
    chrome either, so the object drawn in code is the fallback rather than nothing.
    """
    if LOGO_PNG is not None:
        pixmap = QPixmap(str(LOGO_PNG))
        if not pixmap.isNull():
            label = QLabel()
            label.setFixedSize(size, size)
            label.setPixmap(pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
            label.setStyleSheet("background:transparent;")
            return label
    return Aperture(size)


class MainWindow(QMainWindow):
    def __init__(self, demo: bool = False, folder: str | None = None,
                 card: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"FilmLab {_VERSION}")
        if LOGO is not None:                # a missing asset must not stop the window opening
            self.setWindowIcon(QIcon(str(LOGO)))

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.header = Header()
        lay.addWidget(self.header)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        self.connect = ConnectScreen()
        self.rolls = RollsScreen()
        self.developing = DevelopingScreen()
        self.lights = LightsScreen()
        self.films = FilmsScreen()
        self.supply = SupplyScreen()
        self.calibrate = CalibrateScreen()
        for w in (self.connect, self.rolls, self.supply, self.developing, self.lights,
                  self.films, self.calibrate):
            self.stack.addWidget(w)

        self.connect.open_folder.connect(self.choose_folder)
        self.rolls.open_supply.connect(self.show_supply)
        # "Another source" is the same request as the connect screen's Open a folder, and
        # was wired to nothing at all: the button moved and no window opened
        self.rolls.another_source.connect(self.choose_folder)
        self.connect.supply.connect(self.show_supply)
        self.supply.browse.connect(self.open_films)
        self.films.picked.connect(self._pick_film)
        self.films.back.connect(self._leave_films)
        # Back goes where the supply was opened from. It went to the rolls whatever it
        # was, which from the first screen reads as being thrown into a develop that
        # was never asked for.
        self.supply.back.connect(self._leave_supply)
        self.rolls.develop_with.connect(self._develop)
        # the rolls to process are loaded: is their camera one this machine
        # has been taught? Asked here, before the prints are made
        self.rolls.develop_opened.connect(self._check_cameras)
        self.connect.calibrate.connect(self.show_calibrate)
        self.calibrate.back.connect(self._leave_calibrate)
        self.developing.back.connect(lambda: self.go("rolls"))
        self.developing.finished.connect(self._after_develop)
        self.lights.back.connect(lambda: self.go("rolls"))

        self.demo = demo
        self.source: Source | None = None
        if folder:
            self.open_source(folder)
        elif demo:
            self._load(*self._demo())
        else:
            self.go("connect")
        # where the supply's Back goes unless a screen says otherwise: the first screen,
        # which is where a card is picked up before anything is open
        self._supply_from = "connect"
        if card:                            # --card: straight to a card's supply
            self.supply.set_card(card)
            self.go("supply")

    # -- data -------------------------------------------------------------

    @staticmethod
    def _demo() -> tuple[Source, list[Roll]]:
        from . import demo as demo_mod
        return demo_mod.demo_source(), demo_mod.demo_rolls()

    def _load(self, source: Source, rolls: list[Roll],
              prints: dict | None = None, seconds: int | None = None,
              lights_rolls: list[Roll] | None = None):
        """A source and its rolls: what the rolls screen shows, and which of them the
        lights screen is about.

        A folder opened fresh has developed nothing yet, so it passes an empty list and
        lights on is empty until a run fills it; the demo passes nothing and shows the
        lot, which is what a demo is for.
        """
        self.source = source
        self.header.set_source(source.label)
        self.rolls.show_rolls(source, rolls, prints)
        self.lights.show_lights(rolls if lights_rolls is None else lights_rolls,
                                prints or {}, seconds)
        self.go("rolls")

    def open_source(self, root, dest: str | None = None) -> None:
        """Read a folder and show what is in it: its rolls, and any prints of them."""
        try:
            source, rolls, prints = scan(root, dest)
        except OSError:
            self.header.set_state("COULD NOT READ THAT FOLDER")
            return
        # lights on is about what a run just made, so a folder opened fresh has nothing
        # for it yet -- it was listing every roll in the folder, developed or not
        self._developed = []
        self._load(source, rolls, prints, printed_seconds(prints), lights_rolls=[])
        if not rolls:
            self.header.set_state("NO ROLLS IN THIS FOLDER")

    def open_films(self) -> None:
        """The shelf of films, as a chooser for the supply being composed."""
        self._films_from = ROUTES[self.stack.currentIndex()]
        self.go("films")

    def _leave_supply(self) -> None:
        """Back to wherever the supply was opened from: the first screen, or the rolls."""
        where = getattr(self, "_supply_from", "connect")
        self.go("connect" if where == "supply" else where)

    def _leave_films(self) -> None:
        self.go(getattr(self, "_films_from", "rolls"))

    def _pick_film(self, key: str) -> None:
        self.supply.set_film(key)
        self.go("supply")

    # -- the noise library -------------------------------------------------

    def _check_cameras(self, rolls) -> None:
        """The rolls to process are loaded: has the camera that shot them been measured?

        Asked when the panel opens rather than when the run starts, because the answer is
        something to do about *before* the prints are made. An unmeasured camera is not a fault
        and not a blocked develop: ignoring it prints exactly as FilmLab did before the chroma
        denoise existed, keeping the camera's own chroma noise -- which is what the two buttons
        are for, and why neither of them is a plain OK.
        """
        folders = [getattr(roll, "raws", "") for roll in rolls]
        missing = bodies.unknown_in([f for f in folders if f])
        if not missing:
            return
        dialog = UnknownBodyDialog(missing, self)
        dialog.exec()
        if dialog.chosen == "calibrate":
            self.show_calibrate(missing)

    def show_calibrate(self, cameras=()) -> None:
        """The noise library: what this machine has been taught, and how to teach it.

        Opened from the warning about a camera, or from the first screen for a photographer who
        would rather measure before there are rolls to develop, and Back goes wherever it was
        opened from."""
        self._calibrate_from = ROUTES[self.stack.currentIndex()]
        self.calibrate.set_camera(tuple(cameras[0]) if cameras else None)
        self.calibrate.refresh_library()
        self.go("calibrate")

    def _leave_calibrate(self) -> None:
        self.go(getattr(self, "_calibrate_from", "rolls"))

    def show_supply(self, where=None) -> None:
        """The film supply: the card the source came from, unless told otherwise.

        A demo has no card, so one is made in the temporary folder rather than the screen
        opening on nothing — a supply is two text files, and reading them is the screen.
        """
        if where is None and self.source is not None:
            where = self.source.path
        self._supply_from = ROUTES[self.stack.currentIndex()]
        if self.demo:
            # the demo's source is a path that exists nowhere, so a shot of this screen
            # would open on an empty state and prove nothing. The demo card is written to
            # the temporary folder instead, unless a real card was named.
            from .supply import find_ml
            if find_ml(where) is None:
                from .demo import demo_card
                where = demo_card()
        self.supply.set_card(where)
        self.go("supply")

    def choose_folder(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        root = QFileDialog.getExistingDirectory(self, "Open a folder of RAW files")
        if root:
            self.open_source(root)

    def _develop(self, rolls: list[Roll], settings: dict | None = None):
        settings = dict(settings or {})
        if not settings.get("out") and self.source is not None:
            settings["out"] = self.source.dest          # where the prints are to go
        self._developed = list(rolls)          # what lights on is about afterwards
        # remembered, because the run writes there and the screens read the folder that
        # was opened: prints written anywhere else were invisible to both
        where = str(settings.get("out") or "")
        self._out = where
        # and every folder this session has written to, not only the last: a roll developed
        # in an earlier run into a different folder was listed with nought prints beside a
        # caption that counted the rest
        outs = getattr(self, "_outs", None)
        if outs is None:
            outs = self._outs = []
        if where and where not in outs:
            outs.append(where)
        self.header.set_state(f"DEVELOPING {sum(r.frames for r in rolls)}")
        self.developing.start(rolls, settings)
        self.go("developing")

    def _after_develop(self, completed: bool) -> None:
        """A run has ended. Read the folder again: whatever landed is on disk.

        A run that was stopped has prints all the same, and they are the ones the
        screens should show, so both roads come through here.
        """
        self.reread()
        self.header.set_state("" if completed else "STOPPED")
        if completed:
            self.go("lights")

    def reread(self) -> None:
        """The source again, without moving off the screen being looked at."""
        if self.source is None:
            return
        try:
            source, rolls, prints = scan(self.source.path, self.source.dest)
        except OSError:
            return
        self.source = source
        # the roll objects are new after a read, so the ones this session developed are
        # matched by name and handed on: lights on is about them, not about the folder
        by_name = {r.folder: r for r in rolls}
        developed = [by_name[r.folder] for r in getattr(self, "_developed", [])
                     if r.folder in by_name]
        prints = self._prints_from_run(prints)
        self.rolls.show_rolls(source, rolls, prints)
        self.lights.show_lights(developed, prints, printed_seconds(prints))

    def _prints_from_run(self, prints: dict) -> dict:
        """Add the prints this session's run wrote, read from where it wrote them.

        The output folder is the panel's to say, and it need not be inside the folder
        that was opened -- his prints went to `Downloads` while the card was open. Only
        the folders this run wrote are read, so nothing else comes with them.
        """
        places = [w for w in getattr(self, "_outs", []) if w]
        if not places:
            where = getattr(self, "_out", "")
            places = [where] if where else []
        if not places:
            return prints
        out = dict(prints)
        for roll in getattr(self, "_developed", []):
            for where in places:
                folder = Path(where) / roll.folder
                try:
                    for name, entry in read_prints(folder).items():
                        out.setdefault(name, entry)
                except OSError:
                    continue
        return out

    # -- routing ----------------------------------------------------------

    def go(self, name: str):
        if name == "develop":
            # the panel is drawn over the rolls, so the rolls are what the stack shows
            self.rolls.open_develop()
            name = "rolls"
        self.stack.setCurrentIndex(ROUTES.index(name))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="filmlab", description="A desktop developer for film rolls.")
    ap.add_argument("--source", metavar="FOLDER",
                    help="open this folder of RAW files instead of the Connect screen")
    ap.add_argument("--demo", action="store_true",
                    help="show made-up rolls, so the screens have something in them")
    ap.add_argument("--shot", metavar="PNG",
                    help="render a screen to a PNG and exit (needs no window)")
    ap.add_argument("--screen", default="rolls", choices=ROUTES,
                    help="which screen --shot renders")
    ap.add_argument("--card", metavar="FOLDER",
                    help="open the film supply of this card, instead of a screen of rolls")
    ap.add_argument("--size", default="1440x900")
    ap.add_argument("folder", metavar="FOLDER", nargs="?",
                    help="a folder of RAW files to open, as --source does; a photograph "
                         "dropped on the app opens the folder it is in")
    args = ap.parse_args(argv)
    source = args.source or args.folder
    if source and Path(source).is_file():
        # a photograph dropped onto the app: the folder it is in is the source
        source = str(Path(source).parent)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("filmlab")
    app.setApplicationDisplayName("filmlab")
    app.setApplicationVersion(_VERSION)
    app.setStyleSheet(theme.stylesheet())

    win = MainWindow(demo=args.demo or (bool(args.shot) and not source),
                     folder=source, card=args.card)
    w, _, h = args.size.partition("x")
    win.resize(int(w), int(h))

    if args.shot:
        win.go(args.screen)
        if args.screen == "connect":
            win.header.set_source("")
            win.header.set_state("")
        if args.screen == "supply" and win.supply.card is None:
            # a shot needs a card to read, and the demo's is made in the temp folder
            from .demo import demo_card
            win.supply.set_card(demo_card())
        win.show()
        app.processEvents()
        # A frame's own preview is read in the background, so a shot taken at this
        # instant would show empty frames. Wait for them, but never for long: this is
        # also what proves a built app on another machine reads its own previews.
        import time as _time

        from . import preview as _preview

        began = _time.monotonic()
        while _preview.pending() and _time.monotonic() - began < 30:
            app.processEvents()
            _time.sleep(0.02)
        app.processEvents()
        win.grab().save(args.shot)
        return 0

    win.show()
    code = app.exec()
    from . import preview as _preview

    _preview.stop()                  # before the interpreter starts coming apart
    return code
