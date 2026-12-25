"""Develop — the panel over the rolls.

Develop is not a screen of its own, and app.py's own note says why: you are still
looking at the rolls while you choose what becomes of them. So this is a frame
laid over them rather than a route between them — a dimmed ground with the panel
in the middle of it, which is how Darkrooms shows it too. The panel is a child of
whatever is behind it, so the hook that shows it has to hand it the whole area it
is to dim.

What it carries is Darkrooms' own list in its own order: which film each roll is,
where the pictures are saved, what the picture is, how fast to go, and Start
developing. Every setting is the engine's vocabulary rather than a paraphrase of
it — `engine.develop.Size`, a JPEG quality, and the stock keys
`engine.load_stocks` hands out — so a choice made here means the same thing to
the run that acts on it. The speed is not a slogan either: the caption under
Gentle, Balanced and Fast is `folder.worker_count` asked for the size on show,
with the cores and the memory it read to answer.

`started` carries the rolls and a settings dict the develop run already
understands: `out` and `tables` (a `Path` or `None`), `size`, `quality`, `key`,
and `films` — a roll's own name to the film key chosen for it.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSlider, QVBoxLayout, QWidget)

from .. import theme
from ..model import Roll, human_bytes
from ..widgets.tick import Tick

#: the frame the reference screenshots were made from, so Full can say what it
#: means in pixels. Half is that frame with two sensor pixels to a print pixel —
#: the engine's `Size.LARGE`, and both halves of the sentence are true of it.
FRAME = (5184, 3456)
HALF = (FRAME[0] // 2, FRAME[1] // 2)

#: the two sizes the panel offers, as Darkrooms names them, against the engine's
#: own `Size`: Full is one to one and Half is half each way.
SIZES = (
    ("full", "Full size", f"{FRAME[0]} x {FRAME[1]}", "every pixel of the RAW"),
    ("half", "Half size", f"{HALF[0]} x {HALF[1]}", "half of it each way, and quicker"),
)

#: the exposure ladder, in stops, the camera's own judgement in the middle of it
STOPS = (2.0, 1.5, 1.0, 0.5, 0.0, -0.5, -1.0, -1.5, -2.0)

#: where the prints go when nothing has been chosen: beside the frames, which is
#: the engine's own default (`folder.process` with no `out`)
DEST_NONE = "Beside the frames they came from"

#: the panel is the one place a raised surface is allowed, and this is how wide
#: it gets before the window is too narrow for it
CARD_WIDTH = 640
CARD_MARGIN = 96

# -- the two controls Qt does not draw the way this design wants -------------

_COMBO_SHEET = theme.COMBO_SHEET

_SLIDER_SHEET = f"""
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{
    height: 4px;
    background: {theme.HAIRLINE};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    height: 4px;
    background: {theme.HAIRLINE_STRONG};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: {theme.AMBER};
}}
QSlider::handle:horizontal:hover {{ background: {theme.AMBER_HI}; }}
"""


def _label(text: str = "", role: str = "lede") -> QLabel:
    """A label in one of the theme's roles, wrapping rather than widening.

    Wrapping is not decoration: a label that will not wrap reports its whole text
    as its minimum width, and neither a scroll area nor the panel will shrink a
    child below its minimum, so one long caption would set the width of the card.
    """
    lab = QLabel(text)
    lab.setProperty("role", role)
    lab.setWordWrap(True)
    return lab


def _rule() -> QFrame:
    """A hairline. Grouping is done with these, never with a box."""
    line = QFrame()
    line.setProperty("role", "hairline-top")
    line.setFixedHeight(1)
    return line


def _combo(items: list[tuple], current=None) -> QComboBox:
    """A combo, with the item whose data is `current` selected.

    `current` is whatever the item's data is -- a stock's key, or a stop as a number -- and
    is compared as it is, so what is asked for is what gets selected. The exposure ladder
    was asked for `"0.0"` while its items carried `"+0.0"`, which found nothing and left
    it on its first item, `+2.0 stops`; every run from the panel came out two stops over
    until that was measured.
    """
    box = QComboBox()
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    box.setStyleSheet(_COMBO_SHEET)
    # a combo's minimum width is its longest item's, and that would be the width of the
    # panel: say how much of an item to measure instead
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(12)
    for key, name in items:
        box.addItem(name, key)
    if current is not None:
        index = box.findData(current)
        if index >= 0:
            box.setCurrentIndex(index)

    # the list it drops down: as wide as its longest item, elided rather than scrolled
    # sideways, and no bar across the bottom of it
    view = box.view()
    widest = max((box.fontMetrics().horizontalAdvance(box.itemText(i))
                  for i in range(box.count())), default=0)
    view.setMinimumWidth(widest + 30)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setTextElideMode(Qt.TextElideMode.ElideRight)
    return box


def machine() -> tuple[int, int | None]:
    """The cores and the memory the speed caption is allowed to name.

    Read the way `folder.worker_count` reads them, so the caption and the run
    cannot disagree about the machine they are both talking about.
    """
    cores = os.cpu_count() or 1
    try:
        with open("/proc/meminfo") as fh:
            total_mb = next(int(line.split()[1]) for line in fh
                            if line.startswith("MemTotal")) // 1024
    except (OSError, StopIteration, ValueError):
        return cores, None
    return cores, total_mb // 1024


def workers_for(size, speed: str, cores: int) -> int:
    """What Gentle, Balanced and Fast mean, in frames at a time.

    Balanced is the machine's own answer — `worker_count`, sized on the memory it
    read — and the other two are the two ends of it: one frame, or one a core.
    """
    if speed == "gentle":
        return 1
    if speed == "fast":
        return max(1, cores)
    from ..folder import worker_count
    try:
        return worker_count(size, cores)
    except (OSError, StopIteration, ValueError):
        return 1


def free_space(dest: str) -> str:
    """How much room the pictures have, read from the filesystem.

    A destination that is not there yet — which is every first run — is asked
    about at its nearest existing parent, because a folder that does not exist
    has the free space of the folder it will be made in.
    """
    where = Path(dest).expanduser() if dest else Path.cwd()
    while where != where.parent and not where.is_dir():
        where = where.parent
    try:
        return f"{human_bytes(shutil.disk_usage(where).free)} free"
    except OSError:
        return ""


def size_of(key: str):
    """The engine's own `Size` for what the panel is showing."""
    from ..engine.develop import Size
    return Size.FULL if key == "full" else Size.LARGE


def roll_id(roll: Roll) -> str:
    """What a roll is called when something has to name it.

    The roll has no number of its own in the model — that lives in the card's
    record — so its folder is what it is: `Nov1123 CineStill800T`, the name it
    will be developed into and the one the panel already shows for it.
    """
    return roll.folder or roll.caption


class TickRow(QWidget):
    """A drawn tick with a name beside it, and the line under it that says what
    the name means. The tick is `widgets.tick`, so it is the same 20-pixel amber
    square here as on a roll card, on every platform."""

    toggled = Signal(bool)

    def __init__(self, text: str, note: str = "", checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.tick = Tick(checked, 20)
        self.tick.toggled.connect(self.toggled.emit)
        lay.addWidget(self.tick, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 1, 0, 0)
        column.setSpacing(2)
        self.name = QLabel(text)
        column.addWidget(self.name)
        if note:
            column.addWidget(_label(note, "faint"))
        column.addStretch(1)
        lay.addLayout(column, 1)

    def isChecked(self) -> bool:  # noqa: N802 — Qt's own spelling
        return self.tick.isChecked()

    def setChecked(self, on: bool):  # noqa: N802 — Qt's own spelling
        self.tick.setChecked(on)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.tick.toggle()


class RollRow(QWidget):
    """One roll, and the film it is to be developed as.

    The caption beside the list is the roll's own — the film its log names, its
    number and date, how many pictures, and the folder they are in — so the
    assignment can be checked against something other than the list it came from.
    """

    def __init__(self, roll: Roll, films: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.roll = roll
        photos = f"{roll.frames} photo" + ("" if roll.frames == 1 else "s")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.film = _combo(films, roll.stock.key)
        self.film.setFixedWidth(196)
        lay.addWidget(self.film, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(_label(f"{roll.stock.name}  —  {roll.caption}  ·  "
                             f"{photos}  ·  {roll.folder}", "faint"),
                      1, Qt.AlignmentFlag.AlignVCenter)

    def film_key(self) -> str:
        return self.film.currentData()


class DevelopPanel(QWidget):
    """The develop settings for the rolls that were picked, over the rolls."""

    started = Signal(list, dict)
    closed = Signal()
    #: the rolls screen in the tree today listens for this one; the two are the
    #: same event, and the panel emits both so either hook can drop it in
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rolls: list[Roll] = []
        self.dest = ""
        self.tables: Path | None = None      # left to the card unless a hook sets one
        self._speed = "balanced"
        self._rows: list[RollRow] = []
        self.hide()
        # the panel is a translucent dim over what is behind it, so Qt must not
        # paint the sheet's ground under it first: the ground goes on in paint
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.addStretch(1)
        self.card = QFrame()
        self.card.setProperty("role", "card")
        middle.addWidget(self.card, 0, Qt.AlignmentFlag.AlignVCenter)
        middle.addStretch(1)
        outer.addLayout(middle)
        outer.addStretch(1)

        card = QVBoxLayout(self.card)
        card.setContentsMargins(26, 20, 26, 20)
        card.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(_label("Develop", "title"))
        head.addStretch(1)
        self.close_btn = QPushButton("Close")
        self.close_btn.setProperty("role", "link")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.dismiss)
        head.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        card.addLayout(head)
        card.addSpacing(14)
        card.addWidget(_rule())
        card.addSpacing(18)

        body = QWidget()
        body.setObjectName("developBody")
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(0, 0, 10, 0)   # room for the scrollbar
        self.body.setSpacing(0)
        self._build_body()
        self.body.addStretch(1)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        # a card that is a little too wide should squeeze, not grow a bar across the
        # bottom of the panel
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(body)
        # the card is the surface: nothing inside it may paint a ground of its own
        self.scroll.viewport().setStyleSheet("background: transparent;")
        card.addWidget(self.scroll, 1)

        card.addSpacing(18)
        card.addWidget(_rule())
        card.addSpacing(16)

        foot = QHBoxLayout()
        foot.setSpacing(14)
        self.count = _label("", "lede")
        foot.addWidget(self.count)
        foot.addStretch(1)
        self.start = QPushButton("Start developing")
        self.start.setProperty("role", "primary")
        self.start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start.clicked.connect(self._start)
        foot.addWidget(self.start)
        card.addLayout(foot)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # -- the panel, top to bottom -----------------------------------------

    def _build_body(self) -> None:
        self.body.addWidget(_label("FILM FOR EACH ROLL", "label"))
        self.body.addSpacing(12)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(10)
        self.body.addLayout(self.rows)
        self.body.addSpacing(20)
        self.body.addWidget(_rule())
        self.body.addSpacing(18)

        # -- where the prints go ------------------------------------------
        self.body.addWidget(_label("SAVE IN", "label"))
        self.body.addSpacing(10)
        save = QHBoxLayout()
        save.setSpacing(14)
        self.save_path = _label(DEST_NONE, "muted")
        save.addWidget(self.save_path, 1)
        change = QPushButton("Change…")
        change.setProperty("role", "link")
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.clicked.connect(self._choose)
        save.addWidget(change, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(save)
        self.body.addSpacing(6)
        self.free = _label("", "faint")
        self.body.addWidget(self.free)
        self.body.addWidget(_label("A folder a roll, named as the roll is.", "faint"))
        self.body.addSpacing(20)
        self.body.addWidget(_rule())
        self.body.addSpacing(18)

        # -- the picture ---------------------------------------------------
        self.body.addWidget(_label("PICTURE", "label"))
        self.body.addSpacing(14)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(16)
        row = 0

        names = _label("Size", "label")
        names.setFixedWidth(96)
        grid.addWidget(names, row, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        sizes = QVBoxLayout()
        sizes.setContentsMargins(0, 0, 0, 0)
        sizes.setSpacing(8)
        self._size_rows = {}
        for key, name, pixels, note in SIZES:
            tick_row = TickRow(name, f"{pixels}  ·  {note}", checked=key == "full")
            tick_row.toggled.connect(lambda on, k=key: self._set_size(k, on))
            self._size_rows[key] = tick_row
            sizes.addWidget(tick_row)
        grid.addLayout(sizes, row, 1)
        row += 1

        names = _label("JPEG quality", "label")
        names.setFixedWidth(96)
        grid.addWidget(names, row, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        quality = QVBoxLayout()
        quality.setContentsMargins(0, 0, 0, 0)
        quality.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(14)
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(0, 100)
        self.quality.setValue(92)
        self.quality.setSingleStep(1)
        self.quality.setPageStep(5)
        self.quality.setStyleSheet(_SLIDER_SHEET)
        self.quality.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quality.valueChanged.connect(self._quality_changed)
        line.addWidget(self.quality, 1)
        self.quality_value = _label("92", "lede")
        self.quality_value.setFixedWidth(28)
        self.quality_value.setAlignment(Qt.AlignmentFlag.AlignRight
                                        | Qt.AlignmentFlag.AlignVCenter)
        line.addWidget(self.quality_value, 0, Qt.AlignmentFlag.AlignVCenter)
        quality.addLayout(line)
        quality.addWidget(_label("The scale runs to 100. 4:4:4 at 95 is a good place "
                                 "to stop.", "faint"))
        grid.addLayout(quality, row, 1)
        row += 1

        names = _label("Exposure", "label")
        names.setFixedWidth(96)
        grid.addWidget(names, row, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        exposure = QVBoxLayout()
        exposure.setContentsMargins(0, 0, 0, 0)
        exposure.setSpacing(6)
        # the item's data is the stop itself, so "start in the middle" is an exact
        # lookup; as strings, "+0.0" was never found and the ladder silently sat on
        # +2.0 stops
        self.exposure = _combo([(stop,
                                 f"{stop:+.1f} stops" if stop else "as the camera judged")
                                for stop in STOPS], 0.0)
        self.exposure.setFixedWidth(196)
        line = QHBoxLayout()
        line.setSpacing(14)
        line.addWidget(self.exposure, 0)
        line.addStretch(1)
        exposure.addLayout(line)
        exposure.addWidget(_label("Brighter or darker than the camera judged.", "faint"))
        grid.addLayout(exposure, row, 1)
        self.body.addLayout(grid)
        self.body.addSpacing(18)

        self.date_on = TickRow("Date on the picture")
        self.skip_done = TickRow("Skip pictures already developed", checked=True)
        self.show_folder = TickRow("Show the folder when done", checked=True)
        # the printer's own judgement: the print's black and white points taken to the
        # full range. Off unless asked for, because with it off the print is mfilm's
        self.stretch = TickRow("Auto levels",
                               "Stretch the print to its own black and white points.")
        # a roll shot past the end of its own log: the extra frames are the roll's, and
        # develop with its film and rating, unless this is unticked
        self.infer = TickRow("Unlisted frames join the roll before them",
                             "Frames no roll log names are developed as the roll they followed.",
                             checked=True)
        for box in (self.date_on, self.skip_done, self.show_folder, self.stretch, self.infer):
            self.body.addWidget(box)
            self.body.addSpacing(10)
        self.body.addSpacing(8)
        self.body.addWidget(_rule())
        self.body.addSpacing(18)

        # -- how fast ------------------------------------------------------
        self.body.addWidget(_label("SPEED", "label"))
        self.body.addSpacing(14)
        speed = QHBoxLayout()
        speed.setSpacing(6)
        self._speed_buttons: dict[str, QPushButton] = {}
        for key, name in (("gentle", "Gentle"), ("balanced", "Balanced"), ("fast", "Fast")):
            button = QPushButton(name)
            button.setProperty("role", "tab")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self.set_speed(k))
            self._speed_buttons[key] = button
            speed.addWidget(button)
        speed.addStretch(1)
        self.body.addLayout(speed)
        self.body.addSpacing(10)
        self.speed_note = _label("", "faint")
        self.body.addWidget(self.speed_note)
        self.set_speed("balanced")

    # -- data -------------------------------------------------------------

    def open(self, rolls: list[Roll], dest: str = "") -> None:
        """Show over the rolls, with these selected.

        `dest` is where the prints go; the hook passes what the card's source
        said, and Change… replaces it. Everything else starts at its default.
        """
        self.rolls = list(rolls)
        self.dest = str(dest or "")
        self._fill_rows()
        self._show_dest()
        self.count.setText(f"{sum(r.frames for r in self.rolls)} pictures to develop")
        self.start.setEnabled(bool(self.rolls))
        self._refresh_speed()
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def dismiss(self) -> None:
        """Put the panel away — the way out, beside Start developing."""
        self.hide()
        self.closed.emit()
        self.dismissed.emit()

    def settings(self) -> dict:
        """What the develop run is asked for, in the engine's own terms."""
        return {
            "out": Path(self.dest) if self.dest else None,
            # the panel offers Darkrooms' two sizes. Half is half the sensor each
            # way, which is the engine's LARGE; it has no size called "half".
            "size": size_of("full" if self._size_key() == "full" else "large"),
            "quality": int(self.quality.value()),
            "key": "darkrooms",
            # the photographer's judgement, in stops, which the engine adds to the
            # film's own offset and the scanner's
            # by position: the ladder is STOPS, and its items carry the words a
            # photographer reads ("as the camera judged") rather than a number
            "ev": float(STOPS[self.exposure.currentIndex()]),
            "stretch": bool(self.stretch.isChecked()),
            "infer": bool(self.infer.isChecked()),
            "tables": Path(self.tables) if self.tables else None,
            "films": {roll_id(row.roll): row.film_key() for row in self._rows} or None,
        }

    # -- the rolls --------------------------------------------------------

    def _fill_rows(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows = []
        for roll in self.rolls:
            row = RollRow(roll, self._stocks())
            self.rows.addWidget(row)
            self._rows.append(row)

    def _stocks(self) -> list[tuple[str, str]]:
        """The engine's own list of films, so the panel and the develop agree on
        a key. If the table cannot be read, the rolls' own films will do."""
        try:
            from ..engine import load_stocks
            films = [(look.key, look.name) for look in load_stocks()]
        except (OSError, ValueError, KeyError):
            films = []
        have = {key for key, _ in films}
        for roll in self.rolls:
            if roll.stock.key not in have:
                films.append((roll.stock.key, roll.stock.name))
                have.add(roll.stock.key)
        return films

    # -- the little state -------------------------------------------------

    def _size_key(self) -> str:
        return "full" if self._size_rows["full"].isChecked() else "half"

    def _set_size(self, key: str, on: bool) -> None:
        """One size or the other: ticking one unticks the other."""
        if not on:
            self._size_rows[key].setChecked(True)
            return
        for other, row in self._size_rows.items():
            if other != key:
                row.setChecked(False)
        self._refresh_speed()

    def set_speed(self, key: str) -> None:
        self._speed = key
        for other, button in self._speed_buttons.items():
            button.setChecked(other == key)
            button.setProperty("active", "true" if other == key else "false")
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_speed()

    def _quality_changed(self, value: int) -> None:
        self.quality_value.setText(str(value))

    def _refresh_speed(self) -> None:
        """The caption is the machine's answer, not a promise: worker_count is
        asked for the size on show, and the cores and the memory it read are
        named beside it."""
        cores, memory = machine()
        planned = workers_for(size_of(self._size_key()), "balanced", cores)
        workers = workers_for(size_of(self._size_key()), self._speed, cores)
        caption = (f"{workers} picture" + ("" if workers == 1 else "s") + " at a time"
                   f"  ·  {cores} cores")
        if memory:
            caption += f"  ·  {memory} GB memory"
        if self._speed != "balanced" and planned != workers:
            caption += f"  ·  this size has room for {planned}"
        self.speed_note.setText(caption)

    # -- the two ways out -------------------------------------------------

    def _choose(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save the pictures in", self.dest)
        if chosen:
            self.dest = chosen
            self._show_dest()

    def _show_dest(self) -> None:
        """The folder the prints will go in, elided rather than widening the card.

        It is the whole path that is kept -- this is only what is written on the card --
        so a long path cannot push the panel into a horizontal scrollbar.
        """
        where = self.dest or DEST_NONE
        metrics = self.save_path.fontMetrics()
        self.save_path.setText(metrics.elidedText(where, Qt.TextElideMode.ElideMiddle, 216))
        self.save_path.setToolTip(where)
        self.free.setText(free_space(self.dest))

    def _start(self) -> None:
        if not self.rolls:
            return
        self.started.emit(list(self.rolls), self.settings())
        self.hide()

    def mousePressEvent(self, event):  # noqa: N802
        # a click on the dim ground, outside the panel, is a way out too
        if not self.card.geometry().contains(event.position().toPoint()):
            self.dismiss()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.card.setFixedWidth(max(360, min(CARD_WIDTH, self.width() - 2 * CARD_MARGIN)))
        self.card.setMaximumHeight(max(280, self.height() - 2 * CARD_MARGIN))

    # -- the dim ----------------------------------------------------------

    def paintEvent(self, _event):  # noqa: N802
        """The ground the panel sits on: the theme's own, held back so what is
        behind it — the rolls — still reads as being there."""
        p = QPainter(self)
        ground = QColor(theme.GROUND)
        ground.setAlphaF(0.72)
        p.fillRect(self.rect(), ground)
        p.end()
