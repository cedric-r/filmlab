"""Connect — waiting for a camera, or open a folder.

The first screen, and the only one with nothing in it yet: a camera on a cable
and one thing to do. In Darkrooms the camera is found by itself and this screen
is what you look at until it is; here the same, plus Open a folder for a card in
a reader or a plain folder of RAWs.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..widgets.camera import CameraIllustration


class ConnectScreen(QWidget):
    open_folder = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 40)
        lay.addStretch(3)

        self.camera = CameraIllustration(self, width=340)
        lay.addWidget(self.camera, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(34)

        title = QLabel("Waiting for your camera…")
        title.setProperty("role", "display")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addSpacing(12)

        lede = QLabel("Plug the camera in with its USB cable and switch it on.\n"
                      "A memory card in a reader works too.")
        lede.setProperty("role", "lede")
        lede.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lede)
        lay.addSpacing(26)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.open_btn = QPushButton("Open a folder…")
        self.open_btn.setProperty("role", "ghost")
        self.open_btn.clicked.connect(self.open_folder.emit)
        row.addWidget(self.open_btn)
        self.why = QPushButton("Not showing up?")
        self.why.setProperty("role", "link")
        row.addWidget(self.why)
        row.addStretch(1)
        lay.addLayout(row)

        lay.addStretch(4)
