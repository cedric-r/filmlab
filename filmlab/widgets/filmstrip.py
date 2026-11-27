"""A strip of frames, drawn: a roll's own prints on a card, and the contact
sheet at the end.

``pictures`` is one entry a frame, in order, and an entry may be None: a frame
whose picture is missing keeps the dim warm gradient, which is what a frame looks
like before the lights are on. Pictures are drawn to fill their frame, cropped
rather than letterboxed, and never rounded, framed or shadowed -- the same rule
the photographs keep everywhere else in the app.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

STRIP = QColor("#191713")          # the film base
HOLE = QColor("#4a453c")           # the perforations, lighter than the base
FRAME_TOP = QColor("#4a3d2c")
FRAME_BOTTOM = QColor("#241d15")
FRAME_BW_TOP = QColor("#4a4a4a")
FRAME_BW_BOTTOM = QColor("#212121")
PAPER = QColor("#e9e4d8")


def _as_pixmap(item) -> QPixmap | None:
    """A QPixmap from a QPixmap or a path, or None if there is nothing to draw.

    A frame that has not been developed yet is handed over as its RAW file, which Qt
    cannot open, so a RAW is asked for the preview the camera left inside it -- and it is
    *asked for*, not read: the reading happens on a background thread, because one CR2
    costs a third of a second and a roll can be 36 of them. Until a picture arrives this
    returns None and the frame keeps its gradient. See filmlab/preview.py.
    """
    if item is None:
        return None
    if isinstance(item, QPixmap):
        return item if not item.isNull() else None
    from ..preview import is_raw, thumb, warm

    # a RAW is asked for its preview and never handed to Qt, which would try to open
    # it as a TIFF, fail, and say so on every repaint
    if is_raw(item):
        warm([item])        # read it in the background if it is not cached yet
        return thumb(item)  # what is ready now; `ready` brings the rest in
    pm = QPixmap(str(item))
    return None if pm.isNull() else pm


def _fit(rect: QRectF, pm: QPixmap) -> QRectF:
    """The whole picture, as large as it goes inside a frame, centred.

    A photograph and a frame on the film are different shapes -- a strip's frame is wide
    and short, and a portrait frame is the other way up from a landscape photograph -- so
    the picture is fitted inside rather than cropped to fill. Cropping to fill shows the
    middle of a photograph and throws the rest away, which on a strip of ten frames is
    most of every picture on the roll.
    """
    pw, ph = float(pm.width()), float(pm.height())
    if pw <= 0 or ph <= 0 or rect.width() <= 0 or rect.height() <= 0:
        return QRectF(rect)
    scale = min(rect.width() / pw, rect.height() / ph)
    width, height = pw * scale, ph * scale
    return QRectF(rect.left() + (rect.width() - width) / 2.0,
                  rect.top() + (rect.height() - height) / 2.0, width, height)


class FilmStrip(QWidget):
    """Frames in a strip, with sprocket holes above and below."""

    def __init__(self, count: int = 9, mono: bool = False, height: int = 46,
                 paper: bool = False, pictures: list | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.count = max(1, count)
        self.mono = mono
        self.paper = paper
        self.pictures: list = []
        self._items: list = []
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # a frame's own preview is read off the GUI thread; repaint as each one lands
        from ..preview import loader

        loader().ready.connect(self._pictures_ready)
        self.set_pictures(pictures)

    def set_pictures(self, pictures: list | None) -> None:
        """One entry a frame, in order; an entry may be None for a frame with no print."""
        self._items = list(pictures or [])
        self._remap()

    def _pictures_ready(self) -> None:
        """A preview the background thread has finished reading: draw it now."""
        self._remap()

    def _remap(self) -> None:
        """Draw the previews that have arrived, and leave the rest as they were.

        Only the gaps are looked at: a roll of 36 frames would otherwise re-ask for all
        36 every time one picture landed.
        """
        if len(self.pictures) != len(self._items):
            self.pictures = [None] * len(self._items)
        for i, item in enumerate(self._items):
            if self.pictures[i] is None:
                self.pictures[i] = _as_pixmap(item)
        self.update()

    def has_pictures(self) -> bool:
        return any(pm is not None for pm in self.pictures)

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
            picture = self.pictures[i] if i < len(self.pictures) else None

            # the frame itself, always: a photograph sits in a frame on the film, and
            # the base is what shows around one that is not the frame's shape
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

            if picture is not None:
                p.drawPixmap(_fit(rect, picture), picture, QRectF(picture.rect()))
        p.end()
