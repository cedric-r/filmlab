"""The noise library — what FilmLab has been taught about a camera, and how to teach it.

The screen exists because of one warning: the rolls to process are loaded, and the camera that
shot them is one FilmLab has never measured. That is not a fault and not a blocked develop — the
print simply keeps the camera's chroma noise, which is exactly what the program did before the
stage existed — so the warning offers the two honest things to do about it, and this is the one
that measures it.

**Why measure at all.** A sensor adds noise of its own, and the finer the film, the more of it
reaches the print: on the 6D the print's fine band grows x1.51 across ISO 100 to 25600 with
T-MAX P3200 but x8.52 with Kodachrome 25, against the sensor's own x14-17. The chroma half of
that is always the camera's, because film's own grain is grey — a black-and-white print measures
exactly zero on both colour differences at every ISO — so colour speckle in a colour print
cannot have come from the film. FilmLab takes that half out, and only for a camera it has
measured: a strength invented for a body nobody has taught it is the one kind of number this
project does not write.

**What it asks for.** One frame at each ISO you use, of a plain evenly lit surface. Nothing has
to be perfectly flat: the measurement reads the quiet windows of a frame, the ones an edge is
not in.

**How it runs.** In a process of its own (`calibrate.command`), so the window stays alive while
ten frames are read, and the calibrator's own output is what the screen shows, because that
output *is* the measurement.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from .. import bodies, calibrate


def _hairline() -> QFrame:
    line = QFrame()
    line.setProperty("role", "hairline-top")
    line.setFixedHeight(1)
    return line


def _label(text: str = "", role: str = "lede", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    return lab


def isos_said(isos) -> str:
    """The ISOs as a person says them, and as a range once there are too many to list: a
    photographer's ladder is a range, not a list of frames."""
    values = [float(i) for i in isos]
    if not values:
        return ""
    if len(values) <= 6:
        return ", ".join(f"{v:.0f}" for v in values)
    return f"{values[0]:.0f}–{values[-1]:.0f} ({len(values)} ISOs)"


class UnknownBodyDialog(QDialog):
    """The warning, and the two honest answers to it.

    A camera that has not been measured is not a fault: FilmLab develops exactly as it did
    before the stage existed and the print keeps the camera's chroma noise. That is what Ignore
    means, so it is written out as a choice rather than left to a close box.
    """

    def __init__(self, cameras, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("No noise profile for this camera")
        self.setModal(True)
        self.chosen = ""                       # "", "ignore" or "calibrate"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(10)
        lay.addWidget(_label("This camera has not been measured", "title"))
        said = ", ".join(bodies.label(c) for c in cameras)
        many = len(cameras) > 1
        lay.addWidget(_label(
            f"{said} {'have' if many else 'has'} no noise profile on this machine.\n\n"
            f"{'Their' if many else 'Its'} chroma noise will stay in the print — which is how "
            "FilmLab worked before the chroma denoise existed, so ignoring this breaks nothing. "
            f"Measuring {'them' if many else 'the camera'} takes one shoot: a plain surface, one "
            "frame per ISO.", "lede", wrap=True))
        lay.addSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.ignore = QPushButton("Ignore, and develop anyway")
        self.ignore.setProperty("role", "ghost")
        self.ignore.clicked.connect(self._ignore)
        row.addWidget(self.ignore)
        self.calibrate_btn = QPushButton("Calibrate this camera…")
        self.calibrate_btn.setProperty("role", "primary")
        self.calibrate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calibrate_btn.clicked.connect(self._calibrate)
        row.addWidget(self.calibrate_btn)
        lay.addLayout(row)

    def _ignore(self) -> None:
        self.chosen = "ignore"
        self.accept()

    def _calibrate(self) -> None:
        self.chosen = "calibrate"
        self.accept()


class CalibrateScreen(QWidget):
    """The library, the shots, and the measurement."""

    back = Signal()
    built = Signal(str)                 # a camera's own numbers have just been written

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.shots_where: list[Path] = []
        self.wanted: tuple[str, str] | None = None      # what the warning was about
        self.survey: dict = {}
        self.proc: QProcess | None = None
        self.library: list = []

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 30)
        root.setSpacing(0)

        root.addWidget(_label("The noise library", "headline"))
        root.addSpacing(10)
        root.addWidget(_label(
            "A camera adds noise of its own, and the finer the film, the more of it reaches the "
            "print. The chroma half of it is always the camera's — film's own grain is grey — so "
            "FilmLab takes it out. It does that for a camera it has measured and for no other: "
            "nothing here is guessed for a body nobody has taught it.", "lede", wrap=True))
        root.addSpacing(20)
        root.addWidget(_hairline())
        root.addSpacing(16)

        root.addWidget(_label("WHAT TO SHOOT", "label"))
        root.addSpacing(8)
        root.addWidget(_label(
            "A plain, evenly lit surface filling the frame — a wall, a sheet of paper, the sky on "
            "a flat day. One frame at each ISO you use, at the exposure the camera's own meter "
            "calls normal for that surface.", "lede", wrap=True))
        root.addSpacing(6)
        root.addWidget(_label(
            "Two ISOs are the minimum, because the strength is relative to the camera's own base "
            "ISO; six or eight across the range you actually use is plenty. A second frame at the "
            "same ISO is fine, and the measurement takes the median.", "lede", wrap=True))
        root.addSpacing(16)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.choose = QPushButton("Choose the shots…")
        self.choose.setProperty("role", "ghost")
        self.choose.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose.clicked.connect(self._choose)
        row.addWidget(self.choose)
        self.found = _label("", "faint", wrap=True)
        row.addWidget(self.found, 1)
        root.addLayout(row)

        self.ask = _label("", "muted", wrap=True)       # when the shots are another camera's
        self.ask.hide()
        root.addWidget(self.ask)

        root.addSpacing(14)
        self.build = QPushButton("Measure this camera")
        self.build.setProperty("role", "primary")
        self.build.setCursor(Qt.CursorShape.PointingHandCursor)
        self.build.setEnabled(False)
        self.build.clicked.connect(self._build)
        build_row = QHBoxLayout()
        build_row.addWidget(self.build)
        build_row.addStretch(1)
        root.addLayout(build_row)

        root.addSpacing(14)
        self.log = QPlainTextEdit()
        self.log.setProperty("role", "log")
        self.log.setReadOnly(True)
        self.log.setFixedHeight(180)
        self.log.hide()          # an empty box is not an empty state: it appears with the
        root.addWidget(self.log)  # first line the measurement has to say

        root.addSpacing(18)
        root.addWidget(_hairline())
        root.addSpacing(14)
        root.addWidget(_label("IN THE LIBRARY", "label"))
        root.addSpacing(8)
        self.holdings = _label("", "lede", wrap=True)
        root.addWidget(self.holdings)
        root.addStretch(1)

        foot = QHBoxLayout()
        self.back_btn = QPushButton("Back")
        self.back_btn.setProperty("role", "ghost")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self.back.emit)
        foot.addWidget(self.back_btn)
        foot.addStretch(1)
        root.addLayout(foot)

        self.refresh_library()

    # -- what is in the library -------------------------------------------
    def refresh_library(self) -> None:
        """The cameras this machine has been taught, in the plainest words available.

        The empty state says what the emptiness means rather than leaving a blank: this is the
        screen a photographer sees *because* nothing is in here."""
        self.library = sorted(bodies.all_profiles(), key=lambda p: p.created, reverse=True)
        if not self.library:
            self.holdings.setText(
                "Nothing yet. FilmLab ships no profile for anybody's camera and invents none, so "
                "the first calibration on this machine writes the first entry.")
            return
        said = []
        for profile in self.library:
            line = bodies.label((profile.model, profile.serial))
            isos = sorted(float(i) for i in profile.measured)
            line += f" — measured {profile.created}" + (f", ISO {isos_said(isos)}" if isos else "")
            if profile.base_chroma():
                line += f", base ISO {profile.base_iso:.0f}"
            said.append(line)
        self.holdings.setText("\n".join(said))

    # -- what the warning was about ---------------------------------------
    def set_camera(self, camera) -> None:
        self.wanted = camera
        self._mismatch()

    def _mismatch(self) -> None:
        """A screen reached because one camera is unmeasured should say when the shots are a
        different camera's: measuring those would not help the one that was asked about."""
        got = self.survey.get("cameras") or []
        if not self.wanted or not got:
            self.ask.hide()
            return
        if self.wanted[0] not in got:
            self.ask.setText(f"These shots are from {', '.join(got)}, and the camera that needed "
                             f"measuring is {self.wanted[0]}. Measuring them would not help it.")
            self.ask.show()
        else:
            self.ask.hide()

    # -- the shots ---------------------------------------------------------
    def set_shots(self, where) -> None:
        """The shots the photographer chose, described from their own tags and not yet read."""
        self.shots_where = [Path(where)]
        self.log.clear()
        self.survey = calibrate.survey(self.shots_where)
        readable = self.survey["read"]
        if not readable:
            self.found.setText("nothing readable in there — no camera and no ISO in any of them")
            self.build.setEnabled(False)
            self._mismatch()
            return
        isos = self.survey["isos"]
        self.found.setText(f"{readable} frame(s) of {', '.join(self.survey['cameras'])}"
                           + (f", ISO {isos_said(isos)}" if isos else ", no ISO in the tags"))
        enough = readable >= 2 and len(isos) >= 2
        self.build.setEnabled(enough)
        if not enough:
            self._say("Two ISOs at least: the strength is relative to the camera's own base ISO, "
                      "so one ISO measured would denoise nothing anywhere.")
        self._mismatch()

    def _choose(self) -> None:
        where = QFileDialog.getExistingDirectory(self, "Choose the shots to measure")
        if where:
            self.set_shots(where)

    # -- the measurement ---------------------------------------------------
    def _build(self) -> None:
        """Measure them, in a process of its own.

        Not on this thread and not in this process: ten frames at Large is a minute of
        arithmetic, and the rule everywhere else in this program is that the window keeps
        drawing while the engine works."""
        if not self.shots_where:
            return
        argv = calibrate.command(self.shots_where)
        self.build.setEnabled(False)
        self.build.setText("Measuring…")
        self._say(f"$ {' '.join(argv)}")
        proc = self.proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._built)
        proc.start(argv[0], argv[1:])

    def _read(self) -> None:
        if self.proc is None:
            return
        self._say(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace"),
                  newline=False)

    def _built(self, code: int, _status) -> None:
        self.build.setEnabled(True)
        self.build.setText("Measure this camera")
        self.refresh_library()
        if code == 0 and self.library:
            self._say("\nMeasured. From now on a develop of this camera's frames uses it: the "
                      "chroma noise comes out in proportion to how much noisier the frame's ISO "
                      "is than this camera's base ISO, and at base ISO nothing changes at all.")
            self.built.emit(bodies.label((self.library[0].model, self.library[0].serial)))
        else:
            self._say(f"\nThe calibration stopped with {code}. Nothing was written, and the "
                      f"library is unchanged.")

    # -- the log -----------------------------------------------------------
    def _say(self, text: str, newline: bool = True) -> None:
        if self.log.isHidden():
            self.log.show()
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text + ("\n" if newline else ""))
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()
