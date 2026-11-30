"""Film rolls — the source on the left, the rolls in the middle.

This is the screen the app is mostly used from, so it does the most work: it
says where the pictures are coming from, how many there are, which are going to
be developed, and it lets single rolls be picked out of the pile.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .develop_panel import DevelopPanel
from ..model import Roll, Source, short_name
from ..widgets.canister import Canister
from ..library import pictures as printed_pictures
from ..widgets.filmstrip import FilmStrip
from ..widgets.tick import Tick


class FolderGlyph(QWidget):
    """The little folder on the source card."""

    def __init__(self, size: int = 34, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2a2723"))
        p.drawRoundedRect(QRectF(0, 0, w, w), 8, 8)
        p.setBrush(QColor("#eca834"))
        p.drawRoundedRect(QRectF(w * 0.26, w * 0.38, w * 0.48, w * 0.32), 2.5, 2.5)
        p.drawRoundedRect(QRectF(w * 0.26, w * 0.28, w * 0.20, w * 0.12), 2, 2)
        p.end()


class SourceRail(QFrame):
    """Where the pictures come from, and where the prints will go."""

    another_source = Signal()
    open_supply = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "rail")
        self.setFixedWidth(264)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(FolderGlyph(), 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.label = QLabel("—")
        self.label.setProperty("role", "title")
        names.addWidget(self.label)
        self.path = QLabel("")
        self.path.setProperty("role", "faint")
        self.path.setWordWrap(True)
        names.addWidget(self.path)
        head.addLayout(names, 1)
        lay.addLayout(head)
        lay.addSpacing(18)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self._values: list[QLabel] = []
        self._names: list[QLabel] = []
        for i in range(4):
            v = QLabel("0")
            v.setProperty("role", "title")
            n = QLabel("")
            n.setProperty("role", "label")
            cell = QVBoxLayout()
            cell.setSpacing(0)
            cell.addWidget(v)
            cell.addWidget(n)
            self.grid.addLayout(cell, i // 2, i % 2)
            self._values.append(v)
            self._names.append(n)
        lay.addLayout(self.grid)
        lay.addSpacing(20)

        self.another = QPushButton("⟳  Another source")
        self.another.setProperty("role", "ghost")
        self.another.clicked.connect(self.another_source.emit)
        lay.addWidget(self.another)

        # the film supply is the other thing done to a card, so it belongs beside the
        # source rather than in a menu: what films the card says it carries is what the
        # shelf on the camera will let be loaded.
        lay.addSpacing(6)
        self.supply_link = QPushButton("The film supply")
        self.supply_link.setProperty("role", "link")
        self.supply_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.supply_link.clicked.connect(self.open_supply.emit)
        lay.addWidget(self.supply_link)

        lay.addSpacing(24)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet("background:#2b2a27;")
        lay.addWidget(rule)
        lay.addSpacing(16)

        save = QLabel("SAVE PICTURES IN")
        save.setProperty("role", "label")
        lay.addWidget(save)
        lay.addSpacing(8)
        self.dest = QLabel("")
        self.dest.setProperty("role", "muted")
        self.dest.setStyleSheet(
            "border:1px solid #3a3835;border-radius:6px;padding:9px 12px;color:#ece8e1;")
        self.dest.setWordWrap(True)
        lay.addWidget(self.dest)
        lay.addSpacing(10)
        self.free = QLabel("")
        self.free.setProperty("role", "faint")
        lay.addWidget(self.free)
        self.like = QLabel("")
        self.like.setProperty("role", "faint")
        self.like.setWordWrap(True)
        lay.addWidget(self.like)
        lay.addStretch(1)

    def show_source(self, source: Source, rolls: list[Roll]):
        self.label.setText(source.label)
        self.path.setText(source.path)
        for (value, name), v_lab, n_lab in zip(source.stats(rolls), self._values, self._names):
            v_lab.setText(value)
            n_lab.setText(name.upper())
        self.dest.setText(source.dest or "—")
        self.free.setText(f"{source.dest_free_gb} GB free" if source.dest_free_gb else "")
        self.like.setText(f"Folders like {source.folder_example(rolls)}")


class RollCard(QFrame):
    """One roll: its can, its film, its frames, and whether it is picked."""

    toggled = Signal(bool)

    def __init__(self, roll: Roll, parent=None, pictures: list | None = None):
        super().__init__(parent)
        self.roll = roll
        self.setProperty("role", "card")
        self.setProperty("selected", "true" if roll.selected else "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 18, 14)
        outer.setSpacing(16)

        self.can = Canister(short_name(roll.stock.name), roll.stock.brand,
                            roll.stock.iso, roll.stock.kind)
        outer.addWidget(self.can, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        caption = QLabel(roll.caption)
        caption.setProperty("role", "muted")
        col.addWidget(caption)
        title = QLabel(roll.stock.name)
        title.setProperty("role", "title")
        col.addWidget(title)
        meta = QLabel(roll.meta())
        meta.setProperty("role", "faint")
        col.addWidget(meta)
        col.addSpacing(10)
        self.strip = FilmStrip(roll.frames, mono=roll.stock.mono, height=46,
                              pictures=pictures)
        col.addWidget(self.strip)
        outer.addLayout(col, 1)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.badge = QLabel(roll.badge)
        self.badge.setProperty("role", "faint")
        self.badge.setStyleSheet(
            "border:1px solid #3a3835;border-radius:11px;padding:3px 10px;")
        self.badge.setVisible(bool(roll.badge))     # nothing worth saying, no pill
        right.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignRight)
        right.addStretch(1)
        frames = QPushButton("Frames ⌄")
        frames.setProperty("role", "link")
        frames.setCursor(Qt.CursorShape.PointingHandCursor)
        # it said Frames and did nothing, one of these on every roll. What a chevron beside a
        # strip of photographs means is that the strip folds away, so that is what it does.
        frames.clicked.connect(self._toggle_frames)
        self._frames_btn = frames
        right.addWidget(frames, 0, Qt.AlignmentFlag.AlignRight)
        self.tick = Tick(roll.selected)
        self.tick.toggled.connect(self._on_tick)
        right.addWidget(self.tick, 0, Qt.AlignmentFlag.AlignRight)
        outer.addLayout(right, 0)

    def _toggle_frames(self):
        """Fold the strip away, or bring it back."""
        self._frames_open = not getattr(self, "_frames_open", True)
        self.strip.setVisible(self._frames_open)
        self._frames_btn.setText("Frames ⌄" if self._frames_open else "Frames ⌃")

    def _on_tick(self, on: bool):
        self.roll.selected = on
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.toggled.emit(on)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.tick.toggle()


class RollsScreen(QWidget):
    """The rolls, and the two things that can be done with them."""

    develop_requested = Signal(list)
    develop_with = Signal(list, dict)
    develop_opened = Signal(list)      # the panel is open for these rolls: whose camera?
    another_source = Signal()
    open_supply = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rolls: list[Roll] = []
        self.prints: dict = {}
        self._tab = "to"        # the tabs start on what is still to develop
        self.source = Source("—", "")

        root = QHBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 0)
        root.setSpacing(22)

        self.rail = SourceRail()
        self.rail.another_source.connect(self.another_source.emit)
        self.rail.open_supply.connect(self.open_supply.emit)
        root.addWidget(self.rail, 0)

        right = QVBoxLayout()
        right.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(6)
        h1 = QLabel("Film rolls")
        h1.setProperty("role", "headline")
        head.addWidget(h1)
        head.addStretch(1)
        self._tabs = {}
        for key, text in (("to", "To develop"), ("all", "All"), ("done", "Developed")):
            b = QPushButton(text)
            b.setProperty("role", "tab")
            b.setCheckable(True)
            b.setChecked(key == "to")
            b.setProperty("active", "true" if key == "to" else "false")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._select_tab(k))
            self._tabs[key] = b
            head.addWidget(b)
        head.addSpacing(14)
        allbtn = QPushButton("Select all")
        allbtn.setProperty("role", "link")
        allbtn.clicked.connect(self.select_all)
        head.addWidget(allbtn)
        right.addLayout(head)
        right.addSpacing(16)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.host = QWidget()
        self.cards_layout = QVBoxLayout(self.host)
        self.cards_layout.setContentsMargins(0, 0, 12, 0)
        self.cards_layout.setSpacing(14)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(self.host)
        right.addWidget(self.scroll, 1)

        bar = QFrame()
        bar.setFixedHeight(64)
        bar.setStyleSheet("border-top:1px solid #2b2a27;")
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(0, 12, 0, 12)
        self.count = QLabel("")
        self.count.setProperty("role", "lede")
        bar_lay.addWidget(self.count)
        self.to_develop = QLabel("")
        self.to_develop.setProperty("role", "faint")
        bar_lay.addSpacing(10)
        bar_lay.addWidget(self.to_develop)
        bar_lay.addStretch(1)
        clear = QPushButton("Clear")
        clear.setProperty("role", "link")
        clear.clicked.connect(lambda: self.set_selected([]))
        bar_lay.addWidget(clear)
        self.develop_btn = QPushButton("Develop…")
        self.develop_btn.setProperty("role", "primary")
        self.develop_btn.clicked.connect(self.open_develop)
        bar_lay.addWidget(self.develop_btn)
        right.addWidget(bar)

        root.addLayout(right, 1)

        # the Develop panel: not a screen, a frame over the rolls, so it is a child
        # here and is placed against the right edge rather than laid out
        self.panel = DevelopPanel(self)
        self.panel.started.connect(self.develop_with.emit)
        self.panel.closed.connect(self._refresh_bar)

    # -- the develop panel ------------------------------------------------

    def open_develop(self) -> None:
        """Open the panel for whatever is ticked, or for everything if nothing is."""
        if not self.selected():
            self.set_selected(self.rolls)
        chosen = list(self.selected())
        self.panel.open(chosen, self.source.dest)
        # the panel is up for rolls whose camera may be one this machine has never measured:
        # the window is told, and it asks
        self.develop_opened.emit(chosen)

    def close_develop(self) -> None:
        self.panel.hide()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        width = min(470, max(360, self.width() // 3))
        self.panel.setGeometry(self.width() - width, 0, width, self.height())
        self.panel.raise_()

    # -- data -------------------------------------------------------------

    # the panel hands its decision back through this, so the window can start the run
    develop_with = Signal(list, dict)

    def show_rolls(self, source: Source, rolls: list[Roll],
                   prints: dict | None = None):
        self.source, self.rolls = source, rolls
        self.prints = dict(prints or {})
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._cards: list[RollCard] = []
        for roll in rolls:
            card = RollCard(roll, pictures=self.pictures_for(roll))
            card.toggled.connect(lambda _=False: self._refresh_bar())
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)
            self._cards.append(card)
        self.rail.show_source(source, rolls)
        self._refresh_bar()
        self._apply_tab()

    def pictures_for(self, roll: Roll) -> list:
        """One entry a frame: this roll's own prints, where it has them."""
        return printed_pictures(roll, getattr(self, "prints", {}))

    def set_prints(self, prints: dict | None = None) -> None:
        """More prints than when the screen was built, so the strips catch up."""
        self.prints = dict(prints or {})
        for card in getattr(self, "_cards", []):
            card.strip.set_pictures(self.pictures_for(card.roll))

    def selected(self) -> list[Roll]:
        return [r for r in self.rolls if r.selected]

    def set_selected(self, rolls: list[Roll]):
        want = {id(r) for r in rolls}
        for card in getattr(self, "_cards", []):
            if (id(card.roll) in want) != card.tick.isChecked():
                card.tick.toggle()
        self._refresh_bar()

    def select_all(self):
        for card in getattr(self, "_cards", []):
            if not card.tick.isChecked():
                card.tick.setChecked(True)
                card._on_tick(True)
        self._refresh_bar()

    def _select_tab(self, key: str):
        self._tab = key
        for k, b in self._tabs.items():
            b.setChecked(k == key)
            b.setProperty("active", "true" if k == key else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._apply_tab()
        self._apply_tab()

    def _apply_tab(self) -> None:
        """Show only what the tab is about: what is left, or what is done."""
        for card in getattr(self, "_cards", []):
            done = bool(getattr(card.roll, "developed", False))
            card.setVisible(self._tab == "all"
                            or (done if self._tab == "done" else not done))

    def _refresh_bar(self):
        picked = self.selected()
        rolls = len(self.rolls)
        photos = sum(r.frames for r in self.rolls)
        self.count.setText(f"{rolls} roll{'s' if rolls != 1 else ''}  ·  "
                           f"{photos} photo{'s' if photos != 1 else ''}")
        self.to_develop.setText(f"{sum(r.frames for r in picked)} to develop"
                                if picked else "")
        self.develop_btn.setText(f"Develop {len(picked)}…" if picked else "Develop…")
        self.develop_btn.setEnabled(bool(picked))
