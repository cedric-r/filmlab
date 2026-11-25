"""The selection tick. Drawn, not a platform checkbox, so it is the same
22-pixel amber square on Windows, macOS and Linux."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton

AMBER = QColor("#eca834")
AMBER_INK = QColor("#17110a")
EDGE = QColor("#3a3835")


class Tick(QAbstractButton):
    """A square that fills amber and takes a check when it is on."""

    def __init__(self, checked: bool = False, size: int = 22, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(lambda _: self.update())

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(AMBER)
            p.drawRoundedRect(box, 5, 5)
            path = QPainterPath()
            path.moveTo(box.left() + box.width() * 0.24, box.top() + box.height() * 0.52)
            path.lineTo(box.left() + box.width() * 0.43, box.top() + box.height() * 0.71)
            path.lineTo(box.left() + box.width() * 0.78, box.top() + box.height() * 0.30)
            pen = QPen(AMBER_INK)
            pen.setWidthF(max(2.0, box.width() * 0.12))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:
            p.setPen(QPen(EDGE, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, 5, 5)
        p.end()
