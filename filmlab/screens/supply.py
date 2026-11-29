"""The film supply — what film the card says is there, and the order that puts it there.

The camera's Ultra film mode loads only the film the card names, and every can once.
Two files carry that, both in ``ML`` at the card's root: ``FILMSUP.TXT`` is ours to
write, ``FILMSUP.USE`` is the camera's record of what has been spent and ours only to
delete. :mod:`filmlab.supply` holds the grammar and the arithmetic; this screen is the
place a photographer meets them.

Three things the screen is built to say out loud, because silence here costs film:

* **a card with no supply is a valid state, not a fault.** The shelf then lists every
  film, which is how every card behaves until one is written. The screen says so
  instead of showing an empty list and a disabled button.
* **a line the camera will pass over is quoted**, with its line number and the reason.
  A film that is not in the supply is otherwise simply absent, and nothing explains it.
  The one that bites is a can size the chip cannot offer: the camera keeps 1 to 99, the
  shelf offers 36, 24 and 12, so a film at 20 is listed and cannot be loaded.
* **every action that deletes names what it deletes, before it does it** — the ledger
  included. Writing an order deletes the spent record as its second step, and the line
  beside the button says so rather than leaving it to be discovered.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import theme
from ..engine import load_stocks
from ..supply import (MAX_CANS, ML, SIZES, Supply, SupplyError, TXT, USE, catalogue,
                      delete, forget, read, write)

#: the order column, against a left side that takes what is left of the window
COLUMN = 396


def _micro(text: str) -> QLabel:
    """The 11px uppercase caption a control sits under."""
    label = QLabel(text)
    label.setProperty("role", "label")
    return label


def _rule(parent=None) -> QFrame:
    """A hairline. This design groups with rules, not with boxes."""
    line = QFrame(parent)
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{theme.HAIRLINE};")
    return line


class Pill(QPushButton):
    """A size, one of three. Checked is the active state, and active is amber."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        self.paint_state()

    def paint_state(self):
        if self.isChecked():
            edge, ink = theme.AMBER, theme.AMBER
        else:
            edge, ink = theme.HAIRLINE_STRONG, theme.INK_MUTED
        self.setStyleSheet(
            f"QPushButton{{background:transparent;color:{ink};border:1px solid {edge};"
            f"border-radius:17px;padding:0 16px;font-weight:600;}}"
            f"QPushButton:hover{{border-color:{theme.INK_FAINT};}}")


class Row(QWidget):
    """One line of something on the left: a name, what it is, and a figure."""

    def __init__(self, name: str, detail: str, figure: str, spent: bool = False, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 13, 0, 13)
        lay.setSpacing(16)

        col = QVBoxLayout()
        col.setSpacing(3)
        title = QLabel(name)
        title.setStyleSheet(f"color:{theme.INK};font-size:16px;font-weight:600;")
        col.addWidget(title)
        sub = QLabel(detail)
        sub.setProperty("role", "faint")
        col.addWidget(sub)
        lay.addLayout(col, 1)

        value = QLabel(figure)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value.setStyleSheet(
            f"color:{theme.INK_FAINT if spent else theme.INK};font-size:15px;font-weight:600;")
        lay.addWidget(value, 0)


class OrderRow(QWidget):
    """One line of the order being composed, with the way to take it out."""

    removed = Signal(str, int)

    def __init__(self, key: str, exposures: int, cans: int, name: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(10)

        col = QVBoxLayout()
        col.setSpacing(2)
        title = QLabel(name)
        title.setStyleSheet(f"color:{theme.INK};font-size:14px;font-weight:600;")
        col.addWidget(title)
        sub = QLabel(f"{key} · {exposures} exposures")
        sub.setProperty("role", "faint")
        col.addWidget(sub)
        lay.addLayout(col, 1)

        count = QLabel(f"{cans} can" + ("" if cans == 1 else "s"))
        count.setStyleSheet(f"color:{theme.INK_MUTED};font-size:14px;")
        lay.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)

        remove = QPushButton("✕")
        remove.setProperty("role", "link")
        remove.setFixedWidth(26)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.clicked.connect(lambda: self.removed.emit(key, exposures))
        lay.addWidget(remove, 0, Qt.AlignmentFlag.AlignVCenter)


class SupplyScreen(QWidget):
    """What the card says, and the order that changes it."""

    back = Signal()
    browse = Signal()          # show the shelf, to choose a film off it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.card: Path | None = None
        self.supply = Supply()
        self.order: list[tuple[str, int, int]] = []
        self.stocks = load_stocks()
        self._names = catalogue()
        self._size = SIZES[0]

        page = QVBoxLayout(self)
        page.setContentsMargins(40, 30, 40, 26)
        page.setSpacing(0)

        # -- the head ------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        title = QLabel("Film supply")
        title.setProperty("role", "headline")
        head.addWidget(title)

        self.where = QLabel("no card")
        self.where.setProperty("role", "faint")
        head.addWidget(self.where, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)

        self.choose = QPushButton("Choose a card…")
        self.choose.setProperty("role", "link")
        self.choose.clicked.connect(self.pick_card)
        head.addWidget(self.choose, 0, Qt.AlignmentFlag.AlignVCenter)

        back = QPushButton("← Back")
        back.setProperty("role", "link")
        back.clicked.connect(self.back.emit)
        head.addWidget(back, 0, Qt.AlignmentFlag.AlignVCenter)
        page.addLayout(head)
        page.addSpacing(10)

        lede = QLabel(
            "Ultra film mode loads only the film the card names, and every can once. "
            "The card is the record: nothing is remembered here.")
        lede.setProperty("role", "lede")
        lede.setWordWrap(True)
        page.addWidget(lede)
        page.addSpacing(18)
        page.addWidget(_rule())
        page.addSpacing(18)

        body = QHBoxLayout()
        body.setSpacing(40)
        page.addLayout(body, 1)

        # -- the left side: what is on the card ----------------------------
        left = QVBoxLayout()
        left.setSpacing(0)
        caption = QLabel("ON THIS CARD")
        caption.setProperty("role", "label")
        left.addWidget(caption)
        left.addSpacing(10)
        left.addWidget(_rule())
        left.addSpacing(4)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        self.rows = QVBoxLayout(host)
        self.rows.setContentsMargins(0, 0, 12, 0)
        self.rows.setSpacing(0)
        self.scroll.setWidget(host)
        left.addWidget(self.scroll, 1)

        self.notes = QVBoxLayout()
        self.notes.setSpacing(4)
        left.addLayout(self.notes)

        left.addSpacing(6)
        self.spent = QLabel("")
        self.spent.setProperty("role", "faint")
        self.spent.setWordWrap(True)
        left.addWidget(self.spent)
        self.forget = QPushButton("Forget what has been spent")
        self.forget.setProperty("role", "link")
        self.forget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.forget.clicked.connect(self.forget_spent)
        left.addWidget(self.forget, 0, Qt.AlignmentFlag.AlignLeft)
        body.addLayout(left, 1)

        # -- the right side: the order -------------------------------------
        rail = QVBoxLayout()
        rail.setSpacing(0)
        new = QLabel("A NEW ORDER")
        new.setProperty("role", "label")
        rail.addWidget(new)
        rail.addSpacing(10)
        rail.addWidget(_rule())
        rail.addSpacing(14)

        film_head = QHBoxLayout()
        film_head.setSpacing(0)
        film_head.addWidget(_micro("FILM"))
        film_head.addStretch(1)
        shelf = QPushButton("From the shelf…")
        shelf.setProperty("role", "link")
        shelf.setCursor(Qt.CursorShape.PointingHandCursor)
        shelf.clicked.connect(self.browse.emit)
        film_head.addWidget(shelf, 0, Qt.AlignmentFlag.AlignVCenter)
        rail.addLayout(film_head)
        rail.addSpacing(6)
        self.film = QComboBox()
        self.film.setCursor(Qt.CursorShape.PointingHandCursor)
        self.film.setStyleSheet(theme.COMBO_SHEET)
        self.film.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.film.setMinimumContentsLength(14)
        for stock in self.stocks:
            self.film.addItem(stock.name, stock.key)
        rail.addWidget(self.film)
        rail.addSpacing(12)

        rail.addWidget(_micro("SIZE"))
        rail.addSpacing(6)
        sizes = QHBoxLayout()
        sizes.setSpacing(8)
        self.pills = []
        for size in SIZES:
            pill = Pill(f"{size}")
            pill.toggled.connect(self._on_size)
            self.pills.append(pill)
            sizes.addWidget(pill)
        self.pills[0].setChecked(True)
        sizes.addStretch(1)
        rail.addLayout(sizes)
        rail.addSpacing(12)

        rail.addWidget(_micro("CANS"))
        rail.addSpacing(6)
        # a line edit with a number in it. A QSpinBox was tried first: Qt gave its
        # internal editor a width of one pixel under this sheet, so the control was a
        # blank box that still held a value. This design has no spin box anywhere else,
        # and a typed number needs no styling of its own.
        self.count = QLineEdit("1")
        self.count.setValidator(QIntValidator(1, MAX_CANS, self))
        self.count.setMaximumWidth(132)
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rail.addWidget(self.count)
        rail.addSpacing(12)

        add = QPushButton("Add to the order")
        add.setProperty("role", "ghost")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add)
        rail.addWidget(add)
        rail.addSpacing(18)

        self.total = QLabel("")
        self.total.setProperty("role", "label")
        rail.addWidget(self.total)
        rail.addSpacing(8)
        rail.addWidget(_rule())

        self.order_scroll = QScrollArea()
        self.order_scroll.setWidgetResizable(True)
        self.order_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.order_scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        order_host = QWidget()
        order_host.setStyleSheet("background:transparent;")
        self.order_rows = QVBoxLayout(order_host)
        self.order_rows.setContentsMargins(0, 0, 12, 0)
        self.order_rows.setSpacing(0)
        self.order_scroll.setWidget(order_host)
        self.order_scroll.setMinimumHeight(120)
        rail.addWidget(self.order_scroll, 1)
        rail.addSpacing(10)

        self.write = QPushButton("Write to the card")
        self.write.setProperty("role", "primary")
        self.write.setCursor(Qt.CursorShape.PointingHandCursor)
        self.write.clicked.connect(self.write_card)
        rail.addWidget(self.write)
        rail.addSpacing(8)

        self.how = QLabel(f"writes {ML}/{TXT}, then deletes {ML}/{USE}")
        self.how.setProperty("role", "faint")
        self.how.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        rail.addWidget(self.how)
        rail.addSpacing(12)

        self.trash = QPushButton("Delete the supply")
        self.trash.setProperty("role", "link")
        self.trash.clicked.connect(self.delete_supply)
        rail.addWidget(self.trash, 0, Qt.AlignmentFlag.AlignHCenter)
        rail.addSpacing(10)

        self.state = QLabel("")
        self.state.setProperty("role", "faint")
        self.state.setWordWrap(True)
        self.state.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        rail.addWidget(self.state)

        rail_host = QWidget()
        rail_host.setFixedWidth(COLUMN)
        rail_host.setLayout(rail)
        rail.setContentsMargins(0, 0, 0, 0)
        body.addWidget(rail_host, 0)

        self.reload()

    # -- the card ---------------------------------------------------------

    def set_card(self, path):
        """Point the screen at a card, or at nothing."""
        self.card = None if path in (None, "") else Path(path)
        self.order = []
        self._report("")
        self.reload()

    def pick_card(self):
        start = str(self.card) if self.card else ""
        root = QFileDialog.getExistingDirectory(self, "Choose the card", start)
        if root:
            self.set_card(root)

    def reload(self):
        """Read the card again. Everything on the left comes from these two files."""
        self.supply = read(self.card) if self.card is not None else Supply()
        self.where.setText(str(self.card) if self.card is not None else "no card")
        self._fill_rows()
        self._fill_notes()
        self._fill_foot()
        self._rebuild_order()

    # -- the left side ----------------------------------------------------

    def _clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _say(self, text: str, role: str = "lede"):
        line = QLabel(text)
        line.setProperty("role", role)
        line.setWordWrap(True)
        line.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.rows.addWidget(line)

    def _fill_rows(self):
        self._clear(self.rows)
        if self.card is None:
            self._say("No card. Choose one, or open a folder of frames, and the film it "
                      "carries will be read from it.")
            self.rows.addStretch(1)
            return
        ml = self.supply.card is not None and (self.supply.cans or self.supply.present)
        if not self.supply.present:
            if ml:
                self._say("This card has a list and no cans on it.")
            else:
                self._say("No supply on this card.")
            note = QLabel(
                "The shelf on the camera will list every film, which is how a card behaves "
                "until a supply is written. That is a valid state, not a fault.")
            note.setProperty("role", "muted")
            note.setWordWrap(True)
            self.rows.addSpacing(8)
            self.rows.addWidget(note)
            self.rows.addStretch(1)
            return

        for can in self.supply.cans:
            name = self._names.get(can.key, can.key)
            figure = (f"{can.left} of {can.cans} left" if can.used else
                      f"{can.cans} can" + ("" if can.cans == 1 else "s"))
            detail = f"{can.key} · {can.exposures} exposures"
            if can.exposures not in SIZES:
                detail += " · no size the shelf can offer"
            self.rows.addWidget(Row(name, detail, figure, spent=can.left == 0))
            self.rows.addWidget(_rule())
        self.rows.addStretch(1)

    def _fill_notes(self):
        self._clear(self.notes)
        if self.supply.notes:
            heading = QLabel("WHAT THE CAMERA WILL PASS OVER")
            heading.setProperty("role", "label")
            self.notes.addSpacing(14)
            self.notes.addWidget(heading)
            self.notes.addSpacing(6)
        for note in self.supply.notes:
            line = QLabel("· " + note)
            line.setStyleSheet(f"color:{theme.ERROR_INK};font-size:12px;")
            line.setWordWrap(True)
            self.notes.addWidget(line)

    def _fill_foot(self):
        if self.card is None or not self.supply.present:
            self.spent.setText("")
        elif self.supply.use_present and self.supply.spent:
            line = "the camera has taken"
            self.spent.setText(f"{self.supply.total_left} of {self.supply.total_cans} cans "
                               f"left; {line} {self.supply.spent}.")
        else:
            self.spent.setText(f"{self.supply.total_left} of {self.supply.total_cans} cans "
                               f"left; the camera has taken none.")
        self.forget.setVisible(self.supply.use_present)

    # -- the order --------------------------------------------------------

    def set_film(self, key: str):
        """Choose a film in the combo, as if it had been picked there."""
        index = self.film.findData(key)
        if index >= 0:
            self.film.setCurrentIndex(index)

    def _on_size(self, checked=False):
        """One size at a time. A pill that is clicked goes on and takes the others off.

        They are individually checkable buttons, so without this two could be lit at once
        and the size written would be whichever came last in the row.
        """
        chosen = self.sender()
        if checked:
            for other in self.pills:
                if other is not chosen and other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
        if not any(pill.isChecked() for pill in self.pills):
            # clicking the lit pill would otherwise leave no size chosen at all, and the
            # order would be written at whatever size was last touched
            keep = next(p for p in self.pills if int(p.text()) == self._size)
            keep.setChecked(True)
        for pill in self.pills:
            pill.paint_state()
        for pill in self.pills:
            if pill.isChecked():
                self._size = int(pill.text())

    def add(self):
        key = self.film.currentData()
        if key is None:
            return
        try:
            cans = max(1, min(MAX_CANS, int(self.count.text() or "1")))
        except ValueError:
            cans = 1
        self.count.setText(str(cans))
        exposures = self._size
        for index, (k, e, _c) in enumerate(self.order):
            if (k, e) == (key, exposures):
                self.order[index] = (k, e, cans)      # the camera keeps one line a pair
                break
        else:
            self.order.append((key, exposures, cans))
        self._rebuild_order()

    def remove(self, key: str, exposures: int):
        self.order = [(k, e, c) for (k, e, c) in self.order if (k, e) != (key, exposures)]
        self._rebuild_order()

    def _rebuild_order(self):
        self._clear(self.order_rows)
        if not self.order:
            empty = QLabel("Nothing yet. The order is what will be written to the card.")
            empty.setProperty("role", "faint")
            empty.setWordWrap(True)
            self.order_rows.addWidget(empty)
        for key, exposures, cans in self.order:
            row = OrderRow(key, exposures, cans, self._names.get(key, key))
            row.removed.connect(self.remove)
            self.order_rows.addWidget(row)
            self.order_rows.addWidget(_rule())
        self.order_rows.addStretch(1)

        films = len(self.order)
        total = sum(c for _k, _e, c in self.order)
        self.total.setText(f"{total} can{'' if total == 1 else 's'}"
                           + (f" · {films} line{'' if films == 1 else 's'}" if films else ""))
        self.total.setVisible(total > 0)
        can_write = self.card is not None and bool(self.order)
        self.write.setEnabled(can_write)
        # the caption under the button stays up whether or not there is an order: it is
        # the only place the deletion of the spent record is said before it happens, and
        # hiding it until the order exists hides it from exactly the person composing one
        self.how.setVisible(self.card is not None)
        self.trash.setVisible(bool(self.card is not None
                                   and (self.supply.present or self.supply.use_present)))

    # -- the three actions ------------------------------------------------

    def write_card(self):
        """A new order: the list, then the spent record, in that order."""
        if self.card is None:
            return
        try:
            made = write(self.card, self.order)
        except SupplyError as error:
            self._report(str(error), failed=True)
            return
        said = f"Wrote {ML}/{TXT}: {made.lines} lines, {made.cans} cans."
        if made.forgot is not None:
            said += f" Took {ML}/{USE} off the card."
        self.order = []                 # it is on the card now, and the card is the record
        self.reload()
        self._report(said)

    def forget_spent(self):
        if self.card is None:
            return
        ask = (f"Delete {ML}/{USE} from this card?\n\n"
               f"That is the camera's record of what has been spent. Deleting it gives every "
               f"can in the supply back, and the camera will charge them again as it loads "
               f"them.")
        if QMessageBox.question(self, "Forget what has been spent", ask) != QMessageBox.StandardButton.Yes:
            return
        try:
            gone = forget(self.card)
        except SupplyError as error:
            self._report(str(error), failed=True)
            return
        self.reload()
        self._report(f"Took {gone.parent.name}/{gone.name} off the card." if gone
                     else f"There was no {ML}/{USE} on this card to take.")

    def delete_supply(self):
        if self.card is None:
            return
        ask = (f"Delete the supply from this card?\n\n"
               f"Takes {ML}/{TXT} off first, then {ML}/{USE}.\n\n"
               f"The camera will go back to listing every film, and what it has spent will "
               f"be forgotten with the list.")
        if QMessageBox.question(self, "Delete the supply", ask) != QMessageBox.StandardButton.Yes:
            return
        try:
            gone = delete(self.card)
        except SupplyError as error:
            self._report(str(error), failed=True)
            return
        self.reload()
        self._report(f"Deleted {gone}." if gone else "There was no supply on this card.")

    def _report(self, text: str, failed: bool = False):
        self.state.setText(text)
        self.state.setStyleSheet(
            f"color:{theme.ERROR_INK if failed else theme.INK_MUTED};font-size:12px;")