"""Connect — waiting for a camera, or open a folder.

The first screen, and the only one with nothing in it yet: a camera on a cable
and one thing to do. In Darkrooms the camera is found by itself and this screen
is what you look at until it is; here the same, plus Open a folder for a card in
a reader or a plain folder of RAWs.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from PySide6.QtWidgets import QMessageBox

from ..widgets.camera import CameraIllustration


class ConnectScreen(QWidget):
    open_folder = Signal()
    supply = Signal()           # the film supply on a card, before any frames are opened
    calibrate = Signal()        # the noise library: a camera measured before any rolls are open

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
        self.why.setCursor(Qt.CursorShape.PointingHandCursor)
        self.why.clicked.connect(self._explain)
        row.addWidget(self.why)
        row.addStretch(1)
        lay.addLayout(row)

        # a card that has not been opened yet is the state the program starts in, so the
        # supply has to be reachable from here: it is written to a card before there are
        # any frames to develop.
        lay.addSpacing(18)
        supply_row = QHBoxLayout()
        supply_row.addStretch(1)
        self.supply_btn = QPushButton("The film supply on a card…")
        self.supply_btn.setProperty("role", "link")
        self.supply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.supply_btn.clicked.connect(self.supply.emit)
        supply_row.addWidget(self.supply_btn)
        supply_row.addStretch(1)
        lay.addLayout(supply_row)

        # and the noise library, for the photographer who would rather measure their camera
        # before there are rolls to develop -- which is the order the warning asks for anyway
        library_row = QHBoxLayout()
        library_row.addStretch(1)
        self.library_btn = QPushButton("The noise library…")
        self.library_btn.setProperty("role", "link")
        self.library_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.library_btn.clicked.connect(self.calibrate.emit)
        library_row.addWidget(self.library_btn)
        library_row.addStretch(1)
        lay.addLayout(library_row)

        lay.addStretch(4)

    def _explain(self) -> None:
        """What "Not showing up?" can honestly say.

        This program does not look for a camera: there is no code that opens a USB device,
        so no amount of plugging in will make one appear, and a help page about cables
        would be a lie with a helpful tone. A card in a reader appears as a drive, and that
        is the path that works.
        """
        QMessageBox.information(
            self, "Not showing up?",
            "FilmLab does not look for a camera over the cable yet, so nothing will "
            "appear however the camera is connected.\n\n"
            "A memory card in a reader is a drive on this machine, and Open a folder… "
            "opens it from there.")
