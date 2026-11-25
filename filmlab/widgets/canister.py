"""A film canister, drawn rather than photographed.

Both M-Film and Darkrooms draw their own cans: there is no lawful photograph of
ninety-odd different canisters, and a borrowed one would be a lie about what the
program ships. The rule here is the one latent already uses — **brand sets the
palette, kind sets the stripe** — and the name is fitted to the label band by
trying sizes from the largest down.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath)
from PySide6.QtWidgets import QSizePolicy, QWidget

# brand -> (label colour, ink on that label)
BRANDS: dict[str, tuple[str, str]] = {
    "kodak": ("#f2c400", "#2b2200"),
    "fuji": ("#2f9e4f", "#f2fff5"),
    "ilford": ("#232323", "#f0f0f0"),
    "agfa": ("#d5382b", "#fff3f1"),
    "lomography": ("#d81e5b", "#fff2f6"),
    "polaroid": ("#3f6fd8", "#f2f6ff"),
    "cinestill": ("#c8622a", "#fff4ec"),
    "rollei": ("#5a5f66", "#f4f6f8"),
}

# kind -> the stripe down the can
KINDS: dict[str, str] = {
    "neg": "#efece3",
    "slide": "#d9d2c2",
    "bw": "#c9c9c9",
    "cine": "#e8cdae",
    "xpro": "#e3c8d6",
    "print": "#ddd0bd",
}

BODY_LIGHT = QColor("#d8d3c8")
BODY_MID = QColor("#f4f1e8")
BODY_DARK = QColor("#8d887e")
CAP = QColor("#6f6a61")
CAP_HI = QColor("#a9a49a")


def _brand_colours(brand: str) -> tuple[str, str]:
    key = (brand or "").strip().lower().split()[0] if brand else ""
    for name, cols in BRANDS.items():
        if key.startswith(name):
            return cols
    return ("#b9b2a5", "#241f18")


class Canister(QWidget):
    """A can of film. Give it a stock; it draws the can."""

    def __init__(self, name: str = "", brand: str = "", iso: int = 0,
                 kind: str = "neg", parent: QWidget | None = None,
                 height: int = 96):
        super().__init__(parent)
        self._name = name
        self._brand = brand
        self._iso = int(iso or 0)
        self._kind = kind or "neg"
        self.setFixedSize(int(height * 0.66), height)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_stock(self, name: str, brand: str = "", iso: int = 0, kind: str = "neg"):
        self._name, self._brand, self._iso, self._kind = name, brand, iso or 0, kind or "neg"
        self.update()

    # -- painting ---------------------------------------------------------

    def paintEvent(self, _event):  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        pad = 2.0
        cap_h = h * 0.13
        body = QRectF(pad, cap_h * 0.55, w - 2 * pad, h - cap_h * 0.55 - pad)

        # the film's spool end, standing proud of the body
        cap = QRectF(body.left() + w * 0.17, pad, body.width() - w * 0.34, cap_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(CAP)
        p.drawRoundedRect(cap, 3, 3)
        p.setBrush(CAP_HI)
        p.drawRoundedRect(QRectF(cap.left(), cap.top(), cap.width(), cap.height() * 0.42), 3, 3)

        # the body, lit from the left like a cylinder
        path = QPainterPath()
        path.addRoundedRect(body, 4, 4)
        grad = QLinearGradient(body.left(), 0, body.right(), 0)
        grad.setColorAt(0.00, BODY_DARK)
        grad.setColorAt(0.18, BODY_LIGHT)
        grad.setColorAt(0.46, BODY_MID)
        grad.setColorAt(1.00, BODY_DARK)
        p.fillPath(path, grad)

        # the label band: brand colour, kind stripe at its left edge
        label = QColor(_brand_colours(self._brand)[0])
        ink = QColor(_brand_colours(self._brand)[1])
        band = QRectF(body.left() + 1, body.top() + h * 0.10, body.width() - 2, h * 0.60)
        p.setClipPath(path)
        p.fillRect(band, label)
        p.fillRect(QRectF(band.left(), band.top(), max(2.0, w * 0.045), band.height()),
                   QColor(KINDS.get(self._kind, KINDS["neg"])))

        inner = QRectF(band.left() + max(5.0, w * 0.10), band.top() + h * 0.04,
                       band.width() - max(10.0, w * 0.20), band.height() - h * 0.08)
        name_rect = QRectF(inner.left(), inner.top(), inner.width(), inner.height() * 0.58)
        iso_rect = QRectF(inner.left(), name_rect.bottom(), inner.width(),
                          inner.height() * 0.42)

        # the name, fitted from the largest size down
        text = self._name or "film"
        size = 11.0
        while size > 5.0:
            f = QFont(self.font())
            f.setPointSizeF(size)
            f.setWeight(QFont.Weight.Bold)
            if QFontMetrics(f).horizontalAdvance(text) <= name_rect.width():
                break
            size -= 0.5
        f = QFont(self.font())
        f.setPointSizeF(size)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, text)

        # the speed, under the name
        if self._iso:
            f2 = QFont(self.font())
            f2.setPointSizeF(max(5.5, size * 0.82))
            f2.setWeight(QFont.Weight.DemiBold)
            p.setFont(f2)
            p.setPen(ink)
            p.drawText(iso_rect, Qt.AlignmentFlag.AlignCenter, str(self._iso))

        p.setClipping(False)
        # a hairline round the whole thing, so it sits on the page
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor(0, 0, 0, 90))
        p.drawRoundedRect(body, 4, 4)
        p.end()
