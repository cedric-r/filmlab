"""The lights go red — not built yet."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import theme


class DevelopingScreen(QWidget):
    """The safelight, the drying line, the step readout and the parallel develop."""

    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 40, 40, 40)
        title = QLabel("The lights go red")
        title.setProperty("role", "headline")
        lay.addWidget(title)
        note = QLabel("The safelight, the drying line, the step readout and the parallel develop.")
        note.setProperty("role", "lede")
        lay.addWidget(note)
        lay.addStretch(1)


    def start(self, rolls, settings):
        """The rolls to develop and how: filled in by the real screen."""
        raise NotImplementedError
