"""The illustration on the waiting screen: a camera on a cable, lit amber.

Drawn for the same reason the canisters are — it has to be ours, and it has to
be cheap. Nothing here is downloaded."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath,
                           QRadialGradient)
from PySide6.QtWidgets import QSizePolicy, QWidget

BODY_TOP = QColor("#2b2926")
BODY_BOTTOM = QColor("#141312")
GLASS = QColor("#0a0a09")
AMBER = QColor("#eca834")


class CameraIllustration(QWidget):
    def __init__(self, parent: QWidget | None = None, width: int = 340):
        super().__init__(parent)
        self.setFixedSize(width, int(width * 0.60))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.PenStyle.NoPen)

        # the cable, out of the left side and away
        cable = QPainterPath()
        cable.moveTo(w * 0.16, h * 0.52)
        cable.cubicTo(w * -0.02, h * 0.60, w * 0.02, h * 0.98, w * 0.30, h * 0.99)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor("#3a3733"))
        pen = p.pen()
        pen.setWidthF(w * 0.022)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(cable)
        # the plug, and its amber tell-tale
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4a4641"))
        p.drawRoundedRect(QRectF(w * 0.12, h * 0.44, w * 0.07, h * 0.16), 3, 3)
        p.setBrush(AMBER)
        p.drawRoundedRect(QRectF(w * 0.125, h * 0.47, w * 0.06, h * 0.03), 2, 2)

        # the body
        body = QRectF(w * 0.20, h * 0.30, w * 0.64, h * 0.52)
        g = QLinearGradient(0, body.top(), 0, body.bottom())
        g.setColorAt(0.0, BODY_TOP)
        g.setColorAt(1.0, BODY_BOTTOM)
        p.setBrush(g)
        p.drawRoundedRect(body, w * 0.03, w * 0.03)

        # a hairline on the top edge, so it reads as metal
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawRoundedRect(QRectF(body.left(), body.top(), body.width(), 1.5), 1, 1)

        # the prism hump and the shutter
        hump = QPainterPath()
        hump.moveTo(body.left() + body.width() * 0.34, body.top())
        hump.lineTo(body.left() + body.width() * 0.40, body.top() - h * 0.13)
        hump.lineTo(body.left() + body.width() * 0.62, body.top() - h * 0.13)
        hump.lineTo(body.left() + body.width() * 0.68, body.top())
        hump.closeSubpath()
        p.setBrush(BODY_TOP)
        p.drawPath(hump)
        p.setBrush(QColor("#3b3834"))
        p.drawRoundedRect(QRectF(body.left() + body.width() * 0.08, body.top() - h * 0.045,
                                 body.width() * 0.13, h * 0.045), 3, 3)

        # the lens: rings, then the amber glow behind the glass
        cx, cy = body.center().x(), body.center().y() + h * 0.03
        r = body.height() * 0.44
        p.setBrush(QColor("#232120"))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(QColor("#141312"))
        p.drawEllipse(QPointF(cx, cy), r * 0.86, r * 0.86)
        glow = QRadialGradient(QPointF(cx - r * 0.12, cy - r * 0.12), r * 0.95)
        glow.setColorAt(0.0, QColor(236, 168, 52, 235))
        glow.setColorAt(0.45, QColor(150, 96, 22, 190))
        glow.setColorAt(1.0, QColor(20, 14, 6, 235))
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), r * 0.66, r * 0.66)
        p.setBrush(GLASS)
        p.drawEllipse(QPointF(cx, cy), r * 0.20, r * 0.20)

        # the live lamp on the shoulder
        p.setBrush(QColor(236, 168, 52, 60))
        p.drawEllipse(QPointF(body.right() - body.width() * 0.10, cy), r * 0.34, r * 0.34)
        p.setBrush(AMBER)
        p.drawEllipse(QPointF(body.right() - body.width() * 0.10, cy), r * 0.17, r * 0.17)
        p.end()
