"""Screens that are planned but not built. They say so, rather than pretending.

A stub that looks finished is worse than no stub: somebody will believe it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class PlaceholderScreen(QWidget):
    """A screen with its title, a plain note, and the way back."""

    back = Signal()

    def __init__(self, title: str, note: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 40)
        lay.addStretch(2)

        head = QLabel(title)
        head.setProperty("role", "display")
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(head)
        lay.addSpacing(14)

        body = QLabel(note)
        body.setProperty("role", "lede")
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(body)
        lay.addSpacing(26)

        row = QHBoxLayout()
        row.addStretch(1)
        b = QPushButton("← Back to the rolls")
        b.setProperty("role", "ghost")
        b.clicked.connect(self.back.emit)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(3)
