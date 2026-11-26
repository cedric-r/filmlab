"""Develop — the panel over the rolls.

app.py's own note says it: Develop is not a screen of its own but a panel over the rolls,
which is how Darkrooms does it and how it reads best — you are still looking at the rolls
while you choose what to do with them. So this is a frame a `RollsScreen` puts against its
right edge, and it is the one place the engine's vocabulary belongs in the interface: the
size of a picture, the quality of a file, how many pictures at once.

What it carries is Darkrooms' own list, in its own order: the roll assignments, where the
pictures are saved, the picture's settings, the speed, and Start developing. The speed
caption is not a slogan — it is `folder.worker_count` asked for this size, with the cores
and the memory it read to decide.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import theme
from ..model import Roll

#: the sizes as Darkrooms names them, in the engine's own enum
SIZES = (("full", "Full size"), ("half", "Half size"))
QUALITIES = (100, 95, 92, 85)
STOPS = (-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0)


def _rule(parent_layout):
    line = QFrame()
    line.setProperty("role", "hairline-top")
    line.setFixedHeight(1)
    parent_layout.addWidget(line)


def _label(text: str, role: str = "label") -> QLabel:
    lab = QLabel(text)
    lab.setProperty("role", role)
    # always: a label that will not wrap reports its whole text as its minimum width, and
    # inside a scroll area that minimum becomes the panel's width, so every caption written
    # into the body would be clipped at the edge rather than wrapped
    lab.setWordWrap(True)
    return lab


class SettingRow(QWidget):
    """A name, a control, and a line of prose under it that says what it means."""

    def __init__(self, name: str, control: QWidget, note: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(12)
        name_label = _label(name)
        name_label.setFixedWidth(96)
        top.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(control, 1)
        lay.addLayout(top)
        if note:
            note_label = _label(note, "faint")
            note_label.setWordWrap(True)
            lay.addWidget(note_label)


class DevelopPanel(QFrame):
    """The develop settings for the rolls that have been picked."""

    started = Signal(list, dict)
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "rail")
        self.setObjectName("developPanel")
        self.rolls: list[Roll] = []
        self.dest = ""
        self.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 16, 22, 16)
        outer.setSpacing(10)

        head = QHBoxLayout()
        title = _label("Develop", "title")
        head.addWidget(title)
        head.addStretch(1)
        close = QPushButton("Close")
        close.setProperty("role", "link")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self._dismiss)
        head.addWidget(close)
        outer.addLayout(head)

        _rule(outer)

        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(0, 0, 8, 0)
        self.body.setSpacing(10)

        # -- the rolls, and which film each of them is ----------------------
        self.body.addWidget(_label("ROLLS"))
        self.assignments = QVBoxLayout()
        self.assignments.setSpacing(8)
        self.body.addLayout(self.assignments)
        self.body.addWidget(_label("A roll the camera wrote its log for already knows its "
                                   "film; the list is here because a log can be wrong.",
                                   "faint"))

        _rule(self.body)

        # -- where the pictures go ------------------------------------------
        self.body.addWidget(_label("SAVE IN"))
        save_row = QHBoxLayout()
        self.save_path = _label("", "lede")
        self.save_path.setWordWrap(True)
        save_row.addWidget(self.save_path, 1)
        choose = QPushButton("Choose…")
        choose.setCursor(Qt.CursorShape.PointingHandCursor)
        choose.clicked.connect(self._choose_folder)
        save_row.addWidget(choose, 0)
        self.body.addLayout(save_row)
        self.body.addWidget(_label("A folder named the way Darkrooms names it, "
                                   "beside the frames it came from.", "faint"))

        _rule(self.body)

        # -- the picture -----------------------------------------------------
        self.body.addWidget(_label("PICTURE"))

        self.size = QComboBox()
        for key, text in SIZES:
            self.size.addItem(text, key)
        self.body.addWidget(SettingRow("Size", self.size,
                                       "Full size is every pixel of the RAW. Half size is "
                                       "what Darkrooms calls half: fast, and softer."))

        self.quality = QComboBox()
        for q in QUALITIES:
            self.quality.addItem(f"{q}", q)
        self.quality.setCurrentIndex(QUALITIES.index(92))
        self.body.addWidget(SettingRow("JPEG quality", self.quality,
                                       "4:2:0, and 92 is a good place to stop."))

        self.exposure = QComboBox()
        for stop in STOPS:
            self.exposure.addItem("as the camera judged" if stop == 0 else f"{stop:+.1f} stops",
                                  stop)
        self.exposure.setCurrentIndex(STOPS.index(0.0))
        # a combo's minimum width is its longest item's, and a scroll area will not shrink
        # a child below its minimum: without this the body stays wide and nothing wraps
        for combo in (self.size, self.quality, self.exposure):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        self.body.addWidget(SettingRow("Exposure", self.exposure,
                                       "Brighter or darker than the camera judged a frame."))

        self.date_on = QCheckBox("Date on the picture")
        self.skip_done = QCheckBox("Skip pictures already developed")
        self.skip_done.setChecked(True)
        self.show_when_done = QCheckBox("Show the folder when done")
        self.show_when_done.setChecked(True)
        for box in (self.date_on, self.skip_done, self.show_when_done):
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            self.body.addWidget(box)

        _rule(self.body)

        # -- the speed -------------------------------------------------------
        self.body.addWidget(_label("SPEED"))
        speed_row = QHBoxLayout()
        speed_row.setSpacing(6)
        self._speed = "balanced"
        self._speed_buttons = {}
        for key, text in (("gentle", "Gentle"), ("balanced", "Balanced"), ("fast", "Fast")):
            b = QPushButton(text)
            b.setProperty("role", "tab")
            b.setCheckable(True)
            b.setChecked(key == "balanced")
            b.setProperty("active", "true" if key == "balanced" else "false")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_speed(k))
            self._speed_buttons[key] = b
            speed_row.addWidget(b)
        speed_row.addStretch(1)
        self.body.addLayout(speed_row)
        self.speed_note = _label("", "faint")
        self.speed_note.setWordWrap(True)
        self.body.addWidget(self.speed_note)

        self.body.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        _rule(outer)

        foot = QHBoxLayout()
        self.count = _label("", "lede")
        foot.addWidget(self.count)
        foot.addStretch(1)
        self.start = QPushButton("Start developing")
        self.start.setProperty("role", "primary")
        self.start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start.clicked.connect(lambda: self.started.emit(self.rolls, self._settings()))
        foot.addWidget(self.start)
        outer.addLayout(foot)

        self.size.currentIndexChanged.connect(self._refresh_speed)
        self._refresh_speed()

    # -- data -------------------------------------------------------------

    def open(self, rolls: list[Roll], dest: str = "") -> None:
        self.rolls = list(rolls)
        self.dest = dest
        while self.assignments.count():
            item = self.assignments.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        films = self._film_choices()
        for roll in self.rolls:
            self.assignments.addWidget(self._assignment_row(roll, films))
        self.save_path.setText(self.dest or "beside the frames")
        self.count.setText(f"{sum(r.frames for r in self.rolls)} pictures to develop")
        self.start.setEnabled(bool(self.rolls))
        self.show()
        self.raise_()

    def _film_choices(self):
        """The engine's own list of stocks, so the panel and the develop agree."""
        from ..engine import load_stocks
        films = load_stocks()
        return [(f.key, f.name) for f in films]

    def _assignment_row(self, roll: Roll, films) -> QWidget:
        row = QWidget()
        lay = QVBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        caption = _label(f"{roll.stock.name}  —  {roll.date}  ·  "
                         f"{roll.frames} photo{'s' if roll.frames != 1 else ''}  ·  "
                         f"{roll.folder}", "faint")
        caption.setWordWrap(True)
        lay.addWidget(caption)
        combo = QComboBox()
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(16)
        for key, name in films:
            combo.addItem(name, key)
        # the roll's own film first, if the engine knows it
        wanted = getattr(roll.stock, "key", "")
        index = combo.findData(wanted)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.setProperty("roll", roll.folder)
        lay.addWidget(combo)
        return row

    def _settings(self) -> dict:
        from ..engine.develop import Size
        size = Size.FULL if self.size.currentData() == "full" else Size.LARGE
        films = [c.currentData() for c in self.findChildren(QComboBox)
                 if c.property("roll")]
        return {
            "size": size,
            "quality": self.quality.currentData(),
            "key": "darkrooms",
            "exposure": self.exposure.currentData(),
            "date": self.date_on.isChecked(),
            "skip": self.skip_done.isChecked(),
            "show_folder": self.show_when_done.isChecked(),
            "speed": self._speed,
            "out": self.dest or None,
            "films": films,
        }

    # -- the little state -------------------------------------------------

    def _set_speed(self, key: str) -> None:
        self._speed = key
        for k, button in self._speed_buttons.items():
            button.setChecked(k == key)
            button.setProperty("active", "true" if k == key else "false")
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_speed()

    def _refresh_speed(self) -> None:
        """The caption is the machine's answer, not a promise: ask worker_count."""
        from ..engine.develop import Size
        from ..folder import worker_count
        size = Size.FULL if self.size.currentData() == "full" else Size.LARGE
        try:
            workers = worker_count(size)
        except Exception:                                       # noqa: BLE001
            workers = 1
        cores = os.cpu_count() or 1
        if self._speed == "gentle":
            workers = 1
        elif self._speed == "fast":
            workers = cores
        self.speed_note.setText(
            f"{workers} picture{'s' if workers != 1 else ''} at a time  ·  "
            f"{cores} cores  ·  the rest is memory, which is what decides the number")

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save the pictures in", self.dest)
        if chosen:
            self.dest = chosen
            self.save_path.setText(chosen)

    def _dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()
