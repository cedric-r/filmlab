"""Lights on — not built yet."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import theme


class LightsScreen(QWidget):
    """The contact sheets, the roll folders and the developed rolls."""

    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 40, 40, 40)
        title = QLabel("Lights on")
        title.setProperty("role", "headline")
        lay.addWidget(title)
        note = QLabel("The contact sheets, the roll folders and the developed rolls.")
        note.setProperty("role", "lede")
        lay.addWidget(note)
        lay.addStretch(1)
