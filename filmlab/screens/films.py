"""Choose a film — the search, the filters and the shelf of canisters.

In Darkrooms this is a modal over whatever you were doing: it dims the app,
takes the keyboard, and shows every stock the camera knows as a grid of cans you
can pick from. Here it is the same screen; ``--shot`` renders it as a page, so
it paints its own ground (the dim the modal would be drawn over) and stands the
modal on that.

The shelf is the engine's own catalogue, in the engine's own order
(``load_stocks()``), grouped the way the films are grouped there — colour,
slide, black-and-white, cine — and each can is drawn by ``widgets.canister``, so
brand sets the palette and kind sets the stripe, exactly as on the rolls screen.

One thing is worth marking, and it is not the obvious one. 63 of the 68 films
take their colour from a table baked from a ``.cube``; only five are mixed from
the look at develop time (``tools/check-tables.py`` decides this the one true
way: a shipped ``LOOKnn.LUT`` payload equal to ``build_table(look)`` is the
look-mixed one, and these five are the ones it finds). A badge saying "baked"
would therefore be on nearly every card and tell you nothing, so this screen
marks the five exceptions instead, under a footer that spells the split out.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from .. import theme
from ..engine import load_stocks
from ..model import short_name
from ..widgets.canister import Canister

#: the five films whose colour is mixed from the look, not read from a baked
#: table. Named here, from tools/check-tables.py, so the screen needs no card on
#: disk to know which cans are which.
MIXED_FROM_LOOK = frozenset({"superia400", "velvia50", "hp5", "trix400", "cinestill400t"})

#: the groups, in the order the pills read. The keys are ``Look.group``.
#: the groups, in the order the pills read. The keys are ``Look.group``, and the black
#: and white one is spelled `b&w` there. It was `bw`, so twenty-two films matched no
#: heading and were never drawn at all -- which is also why the footer counted 46 of 68.
GROUPS = (("colour", "Colour"), ("slide", "Slide"), ("b&w", "B&W"), ("cine", "Cine"))

CELL = 168            # a can and its caption, before the grid stretches
GAP = 8               # between cans across
ROWPITCH = 20         # between the rows of the shelf


def _rule(parent=None):
    """A hairline. The page groups with rules, not with boxes."""
    line = QFrame(parent)
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{theme.HAIRLINE};")
    return line


class ElidedLabel(QLabel):
    """A one-line label that gives up its tail rather than pushing the grid."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def resizeEvent(self, event):  # noqa: N802 (Qt name)
        self.setText(self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, max(0, self.width())))
        super().resizeEvent(event)


class Pill(QPushButton):
    """One of the filters. Checked is the active state, and active is amber."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(self.paint_state)

    def paint_state(self, _checked=False):
        if self.isChecked():
            edge, ink, hover = theme.AMBER, theme.AMBER, ""
        else:
            edge, ink = theme.HAIRLINE_STRONG, theme.INK_MUTED
            hover = f"QPushButton:hover{{border-color:{theme.INK_FAINT};}}"
        self.setStyleSheet(
            f"QPushButton{{background:transparent;color:{ink};"
            f"border:1px solid {edge};border-radius:15px;padding:0 14px;"
            f"height:30px;font-weight:600;}}{hover}")


class FilmCard(QWidget):
    """One stock on the shelf: its can, its name, and what it is.

    Clicking it chooses it. The card is a widget rather than a button because a button
    would draw itself: the can, the name and the badge are painted here, and the only
    thing a click does is say which film was picked.
    """

    clicked = Signal(str)

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt name)
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.stock.key)
        super().mouseReleaseEvent(event)

    def __init__(self, stock, parent=None):
        super().__init__(parent)
        self.stock = stock
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self.can = Canister(short_name(stock.name), stock.brand, stock.iso,
                            stock.kind, height=96)
        col.addWidget(self.can, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(12)

        # the name: 15px 600 in ink, which is the wordmark size. No role is a
        # film name, so it is set here from the tokens rather than borrowed.
        self.name = ElidedLabel(stock.name)
        self.name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.name.setStyleSheet(
            f"color:{theme.INK};font-size:15px;font-weight:600;background:transparent;")
        col.addWidget(self.name)
        col.addSpacing(3)

        meta = QLabel(f"{stock.brand.upper()} · ISO {stock.iso}")
        meta.setProperty("role", "label")
        meta.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(meta)

        self.badge = QLabel("NOT BAKED" if stock.key in MIXED_FROM_LOOK else "")
        self.badge.setProperty("role", "label")
        self.badge.setStyleSheet(
            f"color:{theme.INK_FAINT};border:1px solid {theme.HAIRLINE_STRONG};"
            f"border-radius:9px;padding:2px 8px;background:transparent;")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.badge.setVisible(bool(self.badge.text()))
        if self.badge.isVisible():
            col.addSpacing(8)
            col.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)

        col.addStretch(1)


class FilmsScreen(QWidget):
    """The search, the four filters and the grid of canisters."""

    back = Signal()
    picked = Signal(str)        # a film chosen: the key, as the shelf knows it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("films")
        # the dim the modal would be drawn over, painted as this page's ground
        self.setStyleSheet(f"QWidget#films{{background:{theme.GROUND};}}")

        self.stocks = load_stocks()
        self._group = None          # None is "All"
        self._query = ""
        self._cols = 0

        page = QVBoxLayout(self)
        page.setContentsMargins(40, 30, 40, 30)

        modal = QFrame()
        modal.setObjectName("modal")
        modal.setStyleSheet(
            f"QFrame#modal{{background:{theme.SURFACE};"
            f"border:1px solid {theme.HAIRLINE};border-radius:{theme.RADIUS_DIALOG}px;}}")
        inner = QVBoxLayout(modal)
        inner.setContentsMargins(28, 24, 28, 0)
        inner.setSpacing(0)
        page.addWidget(modal, 1)

        # -- title and the way back ---------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        title = QLabel("Choose a film")
        title.setProperty("role", "headline")
        head.addWidget(title)
        head.addStretch(1)
        cancel = QPushButton("← Back")
        cancel.setProperty("role", "link")
        cancel.clicked.connect(self.back.emit)
        head.addWidget(cancel, 0, Qt.AlignmentFlag.AlignVCenter)
        inner.addLayout(head)
        inner.addSpacing(18)

        # -- search --------------------------------------------------------
        self.search = QLineEdit()
        self.search.setPlaceholderText(f"Search {len(self.stocks)} films…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_query)
        inner.addWidget(self.search)
        inner.addSpacing(14)

        # -- the filters ----------------------------------------------------
        pills = QHBoxLayout()
        pills.setSpacing(8)
        self._pills = []
        for key, text in ((None, "All"),) + GROUPS:
            pill = Pill(text)
            pill.setChecked(key is None)
            self._pills.append(pill)
            pills.addWidget(pill)
        pills.addStretch(1)
        inner.addLayout(pills)
        inner.addSpacing(18)

        # -- the shelf ------------------------------------------------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        self.content = QVBoxLayout(host)
        self.content.setContentsMargins(0, 0, 14, 0)
        self.content.setSpacing(30)
        self.scroll.setWidget(host)
        inner.addWidget(self.scroll, 1)

        # -- the footer: what is in the shelf, and the one badge explained --
        foot = QFrame()
        foot.setStyleSheet(f"border-top:1px solid {theme.HAIRLINE};")
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(0, 14, 0, 16)
        self.shown = QLabel("")
        self.shown.setProperty("role", "faint")
        foot_lay.addWidget(self.shown)
        foot_lay.addStretch(1)
        baked = len(self.stocks) - len(MIXED_FROM_LOOK)
        legend = QLabel(f"{baked} baked · {len(MIXED_FROM_LOOK)} mixed from the look")
        legend.setProperty("role", "faint")
        foot_lay.addWidget(legend)
        inner.addWidget(foot)

        self._rebuild()

    # -- filtering ---------------------------------------------------------

    def _on_query(self, text):
        self._query = text.strip().lower()
        self._rebuild()

    def _on_group(self, key):
        self._group = key
        for pill, (k, _t) in zip(self._pills, ((None, "All"),) + GROUPS):
            pill.setChecked(k == key)
        self._rebuild()

    def _matches(self, stock):
        if self._group is not None and stock.group != self._group:
            return False
        if not self._query:
            return True
        hay = f"{stock.name} {stock.brand} {stock.key}".lower()
        return self._query in hay

    def _visible(self):
        out = []
        for key, text in GROUPS:
            items = [s for s in self.stocks if s.group == key and self._matches(s)]
            if items:
                out.append((key, text, items))
        return out

    # -- the grid ----------------------------------------------------------

    def _columns(self):
        avail = self.scroll.viewport().width()
        if avail < 240:                     # before the first layout
            avail = 1120
        return max(1, (avail + GAP) // (CELL + GAP))

    def resizeEvent(self, event):  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        if self._columns() != self._cols:
            self._rebuild()

    def _rebuild(self):
        while self.content.count():
            item = self.content.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        cols = self._columns()
        self._cols = cols
        groups = self._visible()

        if not groups:
            empty = QLabel("No film matches.")
            empty.setProperty("role", "lede")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.content.addWidget(empty)
            self.content.addStretch(1)
            self.shown.setText("0 films")
            return

        for _key, text, items in groups:
            block = QWidget()
            block.setStyleSheet("background:transparent;")
            bl = QVBoxLayout(block)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(0)

            label = QLabel(f"{text.upper()} · {len(items)}")
            label.setProperty("role", "label")
            bl.addWidget(label)
            bl.addSpacing(10)
            bl.addWidget(_rule())
            bl.addSpacing(16)

            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(GAP)
            grid.setVerticalSpacing(ROWPITCH)
            for i, stock in enumerate(items):
                card = FilmCard(stock)
                card.clicked.connect(self.picked.emit)
                grid.addWidget(card, i // cols, i % cols,
                               Qt.AlignmentFlag.AlignTop)
            for c in range(cols):
                grid.setColumnStretch(c, 1)
            bl.addLayout(grid)
            self.content.addWidget(block)

        self.content.addStretch(1)
        total = sum(len(items) for _k, _t, items in groups)
        self.shown.setText(f"{total} of {len(self.stocks)} films" if total != len(self.stocks)
                          else f"{total} films")
