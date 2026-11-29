"""Lights on — the contact sheets, the roll folders and the developed rolls.

The last screen and the only one that is not about doing anything: the
developing is over, the prints exist, and this is where they are looked at. One
roll is up at a time — its contact sheet, drawn as the object it is, a strip of
film on paper — with the rolls that came out of the same run listed beside it and
their chips strung along the foot.

The house rules it keeps, so a later change does not quietly break the feel:

* the sheet is the object, not a picture: paper border, sprocket holes and the
  film's own edge markings, and nothing framed, rounded or shadowed;
* with no developed prints the sheet is drawn as its *composition* and the
  frames are left empty, because a contact sheet holding no photographs must not
  pretend to hold any — only the real thing, from ``folder.contact_sheet``, is
  shown as prints;
* amber is the current roll, the actions and the "developed" state, and nothing
  else.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QPainter, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from .. import theme
import sys

from ..library import printed_under
from ..model import Roll, short_name
from ..rolls import MONTHS
from ..widgets.canister import Canister
from ..widgets.filmstrip import PAPER, STRIP

#: how many frames of a roll sit on one line of its sheet, as ``folder.py`` does
SHEET_ACROSS = 5

#: the demo has no development clock under it; a stand-in rate only, so the
#: caption reads like the real one in ``--shot`` instead of being blank
DEMO_SECONDS_PER_PRINT = 8.65


# -- what the screen reads out of a roll ------------------------------------


def _roll_id(roll: Roll) -> str:
    """The roll's own number, off its caption when it has one, else its date."""
    m = re.search(r"ROLL\s+(\d+)", roll.date or "")
    if m:
        return m.group(1)
    m = re.search(r"(\d{3,})", roll.folder or "")
    return m.group(1) if m else "000"


def _loaded_iso(text: str) -> str:
    """A roll's date as the film is marked with it: ``2026-11-25``."""
    text = text or ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})", text)
    if m:
        month = m.group(2).title()
        if month in MONTHS:
            return f"{m.group(3)}-{MONTHS.index(month) + 1:02d}-{int(m.group(1)):02d}"
    return text.strip()


def film_edge(roll: Roll) -> str:
    """The line across the top of the sheet, as the film itself is marked."""
    return (f"ROLL {_roll_id(roll)} {roll.stock.name.upper()} "
            f"{roll.frames}/{roll.total} EXP LOADED {_loaded_iso(roll.date)}")


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


# -- small drawn parts ------------------------------------------------------


def _folder_pixmap(ink: str, size: int) -> QPixmap:
    """A folder, outlined — for the buttons that open one."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(ink), max(1.5, size * 0.10))
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    x, w = size * 0.16, size * 0.68
    y, h = size * 0.30, size * 0.46
    p.drawRoundedRect(QRectF(x, y, w, h), size * 0.10, size * 0.10)
    p.drawRoundedRect(QRectF(x, y - size * 0.16, w * 0.46, size * 0.22),
                      size * 0.06, size * 0.06)
    p.end()
    return pm


def _plus_pixmap(ink: str, size: int) -> QPixmap:
    """A plus — the mark for doing more."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(ink), max(1.6, size * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    c = size / 2
    arm = size * 0.30
    p.drawLine(int(c - arm), int(c), int(c + arm), int(c))
    p.drawLine(int(c), int(c - arm), int(c), int(c + arm))
    p.end()
    return pm


class FolderButton(QAbstractButton):
    """The little outlined square that opens a developed roll's folder."""

    def __init__(self, size: int = 38, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Open the folder")
        self._icon = _folder_pixmap(theme.INK_MUTED, int(size * 0.62))
        self._hover = False

    def enterEvent(self, _event):  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, _event):  # noqa: N802
        self._hover = False
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        box = QRectF(0.5, 0.5, w - 1, h - 1)
        edge = theme.AMBER if self._hover else theme.HAIRLINE_STRONG
        p.setBrush(QColor(theme.SURFACE_RAISED))
        p.setPen(QPen(QColor(edge), 1))
        p.drawRoundedRect(box, theme.RADIUS_CONTROL + 2, theme.RADIUS_CONTROL + 2)
        pm = self._icon
        x = (w - pm.width()) / 2
        y = (h - pm.height()) / 2
        p.drawPixmap(int(x), int(y), pm)
        p.end()


class RollChip(QFrame):
    """One roll in the foot's carousel: its folder name, and whether it is up."""

    picked = Signal(int)

    def __init__(self, roll: Roll, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("rollChip")
        self.setFixedSize(120, 60)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        name = QLabel(roll.folder)
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.addWidget(name)
        self.set_current(False)

    def set_current(self, on: bool):
        radius = self.height() // 2
        if on:
            self.setStyleSheet(
                f"#rollChip {{ background:{theme.AMBER}; border:none;"
                f" border-radius:{radius}px; }}"
                f"#rollChip QLabel {{ color:{theme.AMBER_INK}; background:transparent;"
                f" font-size:12px; font-weight:600; }}")
        else:
            self.setStyleSheet(
                f"#rollChip {{ background:transparent;"
                f" border:1px solid {theme.HAIRLINE}; border-radius:{radius}px; }}"
                f"#rollChip QLabel {{ color:{theme.INK_MUTED}; background:transparent;"
                f" font-size:12px; font-weight:500; }}")

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.index)


class DevelopedRow(QFrame):
    """One developed roll in the list: its can, its name, and its folder."""

    picked = Signal(int)
    open_folder = Signal(object)

    def __init__(self, roll: Roll, index: int, prints: int | None = None, parent=None):
        super().__init__(parent)
        self.roll = roll
        self.index = index
        self.setObjectName("developedRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(14)

        self.can = Canister(short_name(roll.stock.name), roll.stock.brand,
                            roll.stock.iso, roll.stock.kind, height=42)
        lay.addWidget(self.can, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(1)
        name = QLabel(roll.folder)
        name.setProperty("role", "title")
        col.addWidget(name)
        # the prints that exist, not the roll's exposures
        sub = QLabel(f"{_plural(roll.frames if prints is None else prints, 'print')}"
                     f"  ·  contact sheet")
        sub.setProperty("role", "muted")
        col.addWidget(sub)
        lay.addLayout(col, 1)

        self.button = FolderButton(38)
        self.button.clicked.connect(lambda: self.open_folder.emit(self.roll))
        lay.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_current(False)

    def set_current(self, on: bool):
        if on:
            self.setStyleSheet(
                f"#developedRow {{ background:{theme.SURFACE_RAISED};"
                f" border:1px solid {theme.HAIRLINE_STRONG};"
                f" border-radius:{theme.RADIUS_DIALOG}px; }}")
        else:
            self.setStyleSheet(
                f"#developedRow {{ background:{theme.SURFACE};"
                f" border:1px solid {theme.SURFACE};"
                f" border-radius:{theme.RADIUS_DIALOG}px; }}")

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.index)


class ContactSheet(QWidget):
    """The roll on paper: the film, its perforations and its edge markings.

    Given a roll it draws the sheet's composition; given a sheet image as well
    (the one ``folder.contact_sheet`` made) it shows that, and only that, because
    a photograph is drawn from a photograph and never faked.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._caption = ""
        self._frames = 0
        self._pixmap: QPixmap | None = None
        self._note = ""            # what the empty composition says, if it is drawn

    def set_roll(self, roll: Roll | None, pixmap: QPixmap | None = None,
                 note: str = "") -> None:
        """The roll, its sheet if there is one, and what to say if there is not."""
        self._pixmap = pixmap
        self._note = note or ""
        if roll is None:
            self._caption, self._frames = "", 0
        else:
            self._caption = film_edge(roll)
            self._frames = max(1, roll.frames)
        self.update()

    # -- painting ---------------------------------------------------------

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(theme.GROUND))
        if self._pixmap is not None and not self._pixmap.isNull():
            self._paint_prints(p)
        elif self._frames:
            self._paint_sheet(p)
        p.end()

    def _paint_prints(self, p: QPainter):
        """The sheet ``contact_sheet`` made, fitted and centred."""
        img = self._pixmap
        w, h = float(self.width()), float(self.height())
        pad = 18.0
        scale = min((w - 2 * pad) / img.width(), (h - 2 * pad) / img.height())
        dw, dh = img.width() * scale, img.height() * scale
        x, y = (w - dw) / 2, (h - dh) / 2
        p.drawPixmap(QRectF(x, y, dw, dh), img, QRectF(img.rect()))

    def _paint_sheet(self, p: QPainter):
        """The composition, with the frames left empty."""
        w, h = float(self.width()), float(self.height())
        frames = self._frames
        cols = max(1, min(SHEET_ACROSS, frames))
        rows = math.ceil(frames / cols)

        # the whole sheet, in units of one frame's height
        cell, cgap = 1.5, 0.06
        hpad, vtop, vbot = 0.22, 0.18, 0.46
        header, sprocket, rowgap = 0.46, 0.15, 0.16
        film_w = cols * cell + (cols - 1) * cgap
        sheet_w = 2 * hpad + film_w
        sheet_h = (vtop + vbot + header + rows * (2 * sprocket + 1)
                   + (rows - 1) * rowgap)
        top = 6.0
        unit = min((w - 4) / sheet_w, (h - top - 8) / sheet_h)
        if unit <= 0:
            return
        sw, sh = sheet_w * unit, sheet_h * unit
        ox, oy = (w - sw) / 2, top

        # the paper the strip is laid on
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PAPER)
        p.drawRoundedRect(QRectF(ox, oy, sw, sh), 5, 5)

        film = QRectF(ox + hpad * unit, oy + vtop * unit,
                      sw - 2 * hpad * unit, sh - (vtop + vbot) * unit)
        p.setBrush(STRIP)
        p.drawRect(film)

        # the film's own edge markings, along the top of the strip
        p.setPen(PAPER)
        font = theme.font(8, 500)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        p.setFont(font)
        hr = QRectF(film.left() + 0.14 * unit, film.top() + 0.04 * unit,
                    film.width() - 0.28 * unit, header * unit - 0.06 * unit)
        p.drawText(hr, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self._caption)

        # the rows, each a strip of frames with its perforations top and bottom
        hole = sprocket * unit
        fw, gap = cell * unit, cgap * unit
        band = cols * fw + (cols - 1) * gap
        x0 = film.left() + (film.width() - band) / 2
        top0 = film.top() + header * unit
        for r in range(rows):
            ry = top0 + r * (2 * hole + unit + rowgap * unit)
            self._sprockets(p, x0, ry, band, hole)
            self._sprockets(p, x0, ry + hole + unit, band, hole)
            for c in range(cols):
                self._frame(p, QRectF(x0 + c * (fw + gap), ry + hole, fw, unit))

        # and why the frames are empty, on the paper's own foot. Without this an
        # undeveloped roll and a sheet that failed to be made look the same.
        if self._note:
            p.setPen(QColor(theme.GROUND))
            font = theme.font(9, 500)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
            p.setFont(font)
            p.drawText(QRectF(ox + hpad * unit, film.bottom() + 0.06 * unit,
                              sw - 2 * hpad * unit, (vbot - 0.12) * unit),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       self._note)

    def _sprockets(self, p: QPainter, x0: float, y: float, width: float, hole: float):
        hw = hole * 1.4
        n = max(4, int(round(width / (hw * 1.8))))
        step = width / n
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PAPER)
        for i in range(n):
            hx = x0 + i * step + (step - hw) / 2
            p.drawRoundedRect(QRectF(hx, y + hole * 0.13, hw, hole * 0.74), 1.5, 1.5)

    def _frame(self, p: QPainter, rect: QRectF):
        """Where a photograph would go: an empty window, and no picture in it."""
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.SURFACE_RAISED))
        p.drawRect(rect)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.HAIRLINE), 1))
        p.drawRect(rect)


# -- the screen -------------------------------------------------------------


class LightsScreen(QWidget):
    """The contact sheets, the roll folders and the developed rolls."""

    back = Signal()
    show_in_folder = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rolls: list[Roll] = []
        self._prints: dict = {}
        self._elapsed: int | None = None
        self._current = 0
        self._rows: list[DevelopedRow] = []
        self._chips: list[RollChip] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(0)

        main = QHBoxLayout()
        main.setSpacing(28)
        self.sheet = ContactSheet()
        main.addWidget(self.sheet, 1)
        main.addWidget(self._side(), 0)
        root.addLayout(main, 1)

        root.addSpacing(18)
        root.addLayout(self._foot())

        # the window fills this in. With no source opened nothing has been
        # developed, and a screen that invented rolls to fill the space would be
        # claiming prints that are not there.
        self.show_lights([])

    def _side(self) -> QWidget:
        holder = QWidget()
        holder.setFixedWidth(396)
        side = QVBoxLayout(holder)
        side.setContentsMargins(0, 4, 0, 0)
        side.setSpacing(0)

        dev = QLabel("DEVELOPED")
        dev.setProperty("role", "amber-label")
        side.addWidget(dev)
        side.addSpacing(10)
        title = QLabel("Lights on")
        title.setProperty("role", "display")
        side.addWidget(title)
        side.addSpacing(8)
        self.caption = QLabel("")
        self.caption.setProperty("role", "lede")
        side.addWidget(self.caption)
        side.addSpacing(22)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self.rows_layout = QVBoxLayout(host)
        self.rows_layout.setContentsMargins(0, 0, 8, 0)
        self.rows_layout.setSpacing(10)
        self.rows_layout.addStretch(1)
        self.scroll.setWidget(host)
        side.addWidget(self.scroll, 1)
        return holder

    def _foot(self) -> QHBoxLayout:
        foot = QHBoxLayout()
        foot.setSpacing(12)

        self.carousel = QScrollArea()
        self.carousel.setWidgetResizable(False)
        self.carousel.setFrameShape(QFrame.Shape.NoFrame)
        self.carousel.setFixedHeight(74)
        self.carousel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.carousel.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        strip = QWidget()
        self.chips_layout = QHBoxLayout(strip)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(8)
        self.carousel.setWidget(strip)
        self._strip = strip
        foot.addWidget(self.carousel, 1)

        self.show_btn = QPushButton("Show in folder")
        self.show_btn.setProperty("role", "ghost")
        self.show_btn.setIcon(QIcon(_folder_pixmap(theme.INK_MUTED, 18)))
        self.show_btn.setIconSize(QSize(18, 18))
        self.show_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_btn.clicked.connect(lambda: self._open_folder())
        foot.addWidget(self.show_btn)

        more = QPushButton("Develop more")
        more.setProperty("role", "primary")
        more.setIcon(QIcon(_plus_pixmap(theme.AMBER_INK, 16)))
        more.setIconSize(QSize(16, 16))
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(self.back.emit)
        foot.addWidget(more)
        return foot

    # -- data --------------------------------------------------------------

    def show_lights(self, rolls: list[Roll], prints: dict | None = None,
                    elapsed: int | None = None):
        """The developed rolls, and where their prints are.

        ``prints`` maps a roll's folder name to its developed prints — a list of
        image paths, a path to a finished contact sheet, or a dict of the two
        with the ``rolls.Roll`` record and the film's name. Left out, the sheet
        is drawn as its composition with the frames empty.
        """
        self.rolls = list(rolls)
        self._prints = dict(prints) if prints else {}
        # by roll number, which is how a roll is identified when its print folder is not
        # named after it: Darkrooms' are `large - X` and `small - X`
        self._by_number = printed_under(self._prints)
        self._elapsed = elapsed
        self._build_rows()
        self._build_chips()
        self._refresh_caption()
        # Open on a roll that has prints, when any of them has: a list whose first roll was
        # never developed opened on that roll, so the screen showed an empty sheet under a
        # caption counting the prints it was not showing. His choice wins when it has prints.
        opening = self._current
        if not (0 <= opening < len(self.rolls) and self._count_for(self.rolls[opening])):
            for i, roll in enumerate(self.rolls):
                if self._count_for(roll):
                    opening = i
                    break
        self._select(min(opening, len(self.rolls) - 1) if self.rolls else 0)

    def _folder_for(self, roll: Roll | None = None) -> str:
        """The folder a roll's prints are in, taken from the prints themselves.

        Not from the roll's name: the run may have written somewhere the opened folder was
        not, which is how a folder full of prints came to be invisible to this screen.
        """
        if roll is None:
            roll = self.rolls[self._current] if self.rolls else None
        entry = self._entry_for(roll) if roll is not None else None
        if not entry:
            return ""
        paths = entry.get("paths") if isinstance(entry, dict) else entry
        if isinstance(paths, str):
            paths = [paths]
        first = next((p for p in (paths or ()) if p), "")
        return str(Path(first).parent) if first else ""

    def _open_folder(self, roll: Roll | None = None) -> None:
        """Show the prints where they are, in whatever the desktop uses for folders."""
        where = self._folder_for(roll)
        if where and Path(where).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(where))

    def _entry_for(self, roll: Roll) -> dict | None:
        """This roll's prints, whatever its print folder happens to be called.

        The app names a folder of prints after the roll, and Darkrooms names its
        `large - X` and `small - X`, so a roll is looked up by its own number as well as
        by name. Looking up the name alone left the sheet empty and the caption saying
        "0 prints" while the list beside it knew better.
        """
        for key in (roll.folder, getattr(roll, "number", None)):
            if key and key in self._prints:
                return self._prints[key]
        return self._by_number.get(_roll_id(roll))

    def _count_for(self, roll: Roll) -> int:
        """How many prints there are for this roll, which is not its exposures."""
        entry = self._entry_for(roll)
        if not entry:
            return 0
        paths = entry.get("paths") if isinstance(entry, dict) else entry
        try:
            return len(list(paths or ()))
        except TypeError:
            return 0

    def _refresh_caption(self):
        # how many prints there are, not how many exposures the roll holds: a roll with
        # two of its ten developed says two
        prints = sum(self._count_for(r) for r in self.rolls)
        seconds = (self._elapsed if self._elapsed is not None
                   else round(prints * DEMO_SECONDS_PER_PRINT))
        self.caption.setText(f"{_plural(prints, 'print')} in {_clock(seconds)}"
                             f"  ·  {_plural(len(self.rolls), 'roll')}")

    def _build_rows(self):
        while self.rows_layout.count() > 1:
            item = self.rows_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rows = []
        for i, roll in enumerate(self.rolls):
            row = DevelopedRow(roll, i, self._count_for(roll))
            row.picked.connect(self._select)
            row.open_folder.connect(lambda roll: self._open_folder(roll))
            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
            self._rows.append(row)

    def _build_chips(self):
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._chips = []
        for i, roll in enumerate(self.rolls):
            chip = RollChip(roll, i)
            chip.picked.connect(self._select)
            self.chips_layout.addWidget(chip)
            self._chips.append(chip)
        self._strip.adjustSize()

    def _select(self, index: int):
        if not self.rolls:
            return
        index = max(0, min(index, len(self.rolls) - 1))
        self._current = index
        roll = self.rolls[index]
        pixmap = self._sheet_pixmap(roll)
        if pixmap is not None:
            note = ""
        elif self._count_for(roll):
            note = "no contact sheet could be made from these prints"
        else:
            note = "nothing developed yet · this roll has not been printed"
        self.sheet.set_roll(roll, pixmap, note)
        for i, row in enumerate(self._rows):
            row.set_current(i == index)
        for i, chip in enumerate(self._chips):
            chip.set_current(i == index)
        if 0 <= index < len(self._chips):
            self.carousel.ensureWidgetVisible(self._chips[index], 8, 0)

    def _sheet_pixmap(self, roll: Roll) -> QPixmap | None:
        """The sheet ``contact_sheet`` made for a roll, or None for none yet."""
        entry = self._entry_for(roll)
        if not entry:
            return None
        sheet = paths = record = None
        film = roll.stock.name
        if isinstance(entry, dict):
            sheet = entry.get("sheet")
            paths = entry.get("paths")
            # the entry's `record` is the json the folder carries, and the entry's
            # `film` is the engine's key: neither is what contact_sheet wants
            record = entry.get("record")
        elif isinstance(entry, (str, Path)):
            sheet = entry
        else:
            paths = list(entry)
        if sheet is None and paths:
            try:
                import tempfile

                from ..folder import contact_sheet
                from ..rolls import Roll as RollRecord
                out = Path(tempfile.gettempdir()) / f"filmlab-sheet-{abs(hash(roll.folder))}.jpg"
                if not isinstance(record, RollRecord):
                    record = RollRecord(number=_roll_id(roll), film=roll.stock.key,
                                        exposures=roll.total)
                contact_sheet([Path(x) for x in paths], record, film, out)
                sheet = out
            except Exception as exc:  # no prints worth showing beats a screen that dies
                # but never silently: a sheet that could not be made used to be
                # indistinguishable from a roll that has nothing to show
                sheet = None
                if sys.stderr is not None:
                    print(f"filmlab: no contact sheet for {roll.folder}: "
                          f"{type(exc).__name__}: {exc}", file=sys.stderr)
        if sheet:
            pixmap = QPixmap(str(sheet))
            if not pixmap.isNull():
                return pixmap
        return None
