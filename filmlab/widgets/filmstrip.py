"""A strip of frames, drawn: the roll's thumbnail on a card, and the contact
sheet at the end. With no developed pictures to show it draws the frames as a
dim warm gradient, which is what a frame looks like before the lights are on."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

STRIP = QColor("#191713")          # the film base
HOLE = QColor("#4a453c")           # the perforations, lighter than the base
FRAME_TOP = QColor("#4a3d2c")
FRAME_BOTTOM = QColor("#241d15")
FRAME_BW_TOP = QColor("#4a4a4a")
FRAME_BW_BOTTOM = QColor("#212121")
PAPER = QColor("#e9e4d8")


class FilmStrip(QWidget):
    """Frames in a strip, with sprocket holes above and below."""

    def __init__(self, count: int = 9, mono: bool = False, height: int = 46,
                 paper: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.count = max(1, count)
        self.mono = mono
        self.paper = paper
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        if self.paper:                       # the contact sheet's paper border
            p.fillRect(QRectF(0, 0, w, h), PAPER)
            inner = QRectF(6, 6, w - 12, h - 12)
        else:
            p.fillRect(QRectF(0, 0, w, h), STRIP)
            inner = QRectF(0, 0, w, h)

        hole_h = inner.height() * 0.10
        hole_w = hole_h * 1.7
        window = QRectF(inner.left(), inner.top() + hole_h * 1.7,
                        inner.width(), inner.height() - hole_h * 3.4)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(HOLE)
        n = max(4, int(inner.width() // (hole_w * 2.1)))
        step = inner.width() / n
        for i in range(n):
            x = inner.left() + i * step + (step - hole_w) / 2
            p.drawRoundedRect(QRectF(x, inner.top() + hole_h * 0.35, hole_w, hole_h), 1.5, 1.5)
            p.drawRoundedRect(QRectF(x, inner.bottom() - hole_h * 1.35, hole_w, hole_h), 1.5, 1.5)

        gap = max(2.0, window.width() * 0.004)
        fw = (window.width() - gap * (self.count + 1)) / self.count
        for i in range(self.count):
            x = window.left() + gap + i * (fw + gap)
            rect = QRectF(x, window.top(), fw, window.height())
            g = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            if self.mono:
                g.setColorAt(0.0, FRAME_BW_TOP)
                g.setColorAt(1.0, FRAME_BW_BOTTOM)
            else:
                # a little variety, fixed by index so a redraw is identical
                shift = ((i * 37) % 7) / 7.0
                top = FRAME_TOP.lighter(int(100 + 18 * shift))
                g.setColorAt(0.0, top)
                g.setColorAt(1.0, FRAME_BOTTOM)
            p.fillRect(rect, g)
        p.end()
