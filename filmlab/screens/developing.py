"""The lights go red — the develop itself, the one screen that is not amber.

Darkrooms' darkroom: the strips drying on the line, a print coming up in the
tray, and along the right a column that says which roll is in, which frame,
how long it has run, and which of the engine's stages it is on. `theme` keeps
the safelight reds (`SAFELIGHT`, `SAFELIGHT_DEEP`, `SAFELIGHT_BRIGHT`) for this
screen alone: everywhere else amber marks an action, and here the safelight
does, because the safelight *is* the darkroom.

The stages are filmlab's own, written down in mfilm's `ml-dev/DEVELOPING.md`
and in `engine/develop.py`: the raw path, the frame's balance, where it clips,
camera colour to sRGB, the scanner's key, the vignette, the glow, the film's
table, the grain and the file. They are named here as the darkroom names them —
plain verbs, not invented postures.

`start()` runs the develop on a `QThread`, one roll after another, and
`develop_roll`'s `on_frame` is the feed: the frame count, the clock, the
counters and the stage all come from it. Stop ends it between frames. Rendered
by `--shot` there is no run, so the screen shows a plausible mid-run state built
from the demo rolls.
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import theme

#: The engine's ten steps, in order, as the darkroom names them — the name that
#: goes on the chip and over the clock, then the line that says what the step
#: does. (`ml-dev/DEVELOPING.md`, and `engine/develop.py` for steps 5 to 10.)
STEPS: tuple[tuple[str, str], ...] = (
    ("Loading", "the picture area, the masked columns and the white balance"),
    ("Balancing", "the frame's own balance, from Canon's maker note"),
    ("Clipping", "where this frame's highlights blow out"),
    ("Converting", "the camera's matrix, to linear sRGB"),
    ("Exposing", "the frame keyed to the lab's scanner, 0.11"),
    ("Vignetting", "1 − 0.06x² − 0.06y² across the picture"),
    ("Glowing", "halation gathered on a quarter grid and spread"),
    ("Printing", "the film's table, read through the tetrahedron"),
    ("Graining", "a draw at every print pixel, spread into clumps"),
    ("Saving", "JPEG, quality 92, 4:2:0, sRGB"),
)

_CENTRE = int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)


class _Stopped(Exception):
    """Raised out of `on_frame` to break a develop that is being stopped."""


def _tabular(font: QFont) -> QFont:
    """Ask the face for tabular figures, so a clock and a counter do not jitter."""
    for make in (lambda: font.setFeature(QFont.Tag("tnum"), 1),
                 lambda: font.setFeature("tnum", 1)):
        try:
            make()
            break
        except Exception:  # noqa: BLE001 — an older Qt has no font features
            continue
    return font


def _clock(mm_ss: int) -> str:
    """`0:05`, `30:24` — minutes and seconds, the darkroom's clock."""
    minutes, seconds = divmod(max(0, int(mm_ss)), 60)
    return f"{minutes}:{seconds:02d}"


def _rgba(token: str, alpha: int) -> QColor:
    colour = QColor(token)
    colour.setAlpha(alpha)
    return colour


# --- the drying line ------------------------------------------------------


class DryingLine(QWidget):
    """The line the finished strips hang on: one slot for every frame of the roll.

    A strip holds four frames, and there are as many strips as the roll needs, so a
    two-frame roll hangs one short strip and a thirty-six frame roll hangs nine. The
    strips share the width and scale with it, which is the only way thirty-six frames fit
    on one line -- and the frames keep their shape as they scale.
    """

    SLOTS_PER_STRIP = 4

    def __init__(self, slots: int = 12, parent=None):
        super().__init__(parent)
        self._slots = max(1, int(slots or 1))
        self._pics: dict = {}          # frame number, less one, to its print
        self.setFixedHeight(120)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def set_frames(self, frames: int) -> None:
        """How many frames the roll on the line has. One slot each, no more and no less.

        Called when a roll is announced, and again when the run starts, so the line is
        drawn for the roll being developed rather than for a fixed twelve.
        """
        slots = max(1, int(frames or 0))
        if slots == self._slots:
            return
        self._slots = slots
        self._pics.clear()             # another roll is dry here now
        self.update()

    def _strips(self) -> list[int]:
        """The frames on each strip, in order: nine fours for thirty-six, and 4, 4, 2 for ten."""
        per = self.SLOTS_PER_STRIP
        return [min(per, self._slots - i * per)
                for i in range(math.ceil(self._slots / per))]

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        line_y = 15.0
        strips = self._strips()
        # one frame's width: the frames and the gaps between them have to fit the width,
        # and 70 is what a twelve-frame roll gets today, so its look is unchanged
        fgap, sgap = 0.08, 0.70
        spare = sum((k - 1) * fgap for k in strips) + (len(strips) - 1) * sgap
        u = min(70.0, max(8.0, (w - 40.0) / (self._slots + spare)))
        widths = [k * u + (k - 1) * u * fgap for k in strips]
        gap = u * sgap
        span = sum(widths) + (len(strips) - 1) * gap
        start = max(16.0, (w - span) / 2)

        # the line itself
        p.setPen(QPen(QColor(theme.HAIRLINE_STRONG), 1.4))
        p.drawLine(QPointF(8, line_y), QPointF(w - 8, line_y))

        # empty clips at the ends, so the line reads as a line and not a shelf
        p.setPen(Qt.PenStyle.NoPen)
        for fx in (0.06, 0.94):
            self._clip(p, w * fx, line_y)

        x, base = start, 0
        for k, sw in zip(strips, widths):
            self._strip(p, x, line_y + 9, u, base, k)
            if k > 1:                  # a clip at each end of a strip, as a strip has
                self._clip(p, x + sw * 0.28, line_y)
                self._clip(p, x + sw * 0.72, line_y)
            x += sw + gap
            base += k
        p.end()

    def _clip(self, p: QPainter, x: float, y: float):
        p.setBrush(QColor(theme.SURFACE_RAISED))
        p.setPen(QPen(QColor(theme.HAIRLINE_STRONG), 1))
        p.drawRoundedRect(QRectF(x - 5, y - 7, 10, 20), 2.5, 2.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.HAIRLINE_STRONG))
        p.drawRoundedRect(QRectF(x - 2.5, y - 4, 5, 6), 1.5, 1.5)

    def set_picture(self, frame_no: int, where) -> None:
        """A developed frame, to hang on the line in its own place.

        One slot a frame, so frame 1 is the first frame of the first strip. Read scaled:
        a Full size print is 21 megapixels and decoding one whole to draw it sixty pixels
        wide would stall the window.
        """
        slot = int(frame_no) - 1
        if slot < 0 or slot >= self._slots or slot in self._pics:
            return                          # the line holds this roll; the rest is not read
        reader = QImageReader(str(where))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            size.scale(160, 110, Qt.AspectRatioMode.KeepAspectRatio)
            reader.setScaledSize(size)
        picture = QPixmap.fromImage(reader.read())
        if picture.isNull():
            return
        self._pics[slot] = picture
        self.update()

    def clear(self) -> None:
        """Another roll: nothing is dry yet."""
        self._pics.clear()
        self.update()

    def _strip(self, p: QPainter, x: float, y: float, u: float, base: int, k: int):
        """One strip, k frames long, a frame being u wide.

        A frame is u wide and u/1.35 high -- the shape it has always had -- and the strip
        is the frame plus its perforations, so a long roll's strips are small rather than
        cut off.
        """
        fgap = u * 0.08
        w = k * u + (k - 1) * fgap
        cell = u / 1.35
        hole = cell * 0.1615
        h = cell + 2 * hole * 1.9

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.SURFACE))
        p.drawRect(QRectF(x, y, w, h))

        window = QRectF(x, y + hole * 1.9, w, cell)
        for i in range(k):
            r = QRectF(window.left() + i * (u + fgap), window.top(), u, cell)
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0.0, QColor(theme.SAFELIGHT).lighter(100 + ((base * 3 + i * 5) % 4) * 7))
            g.setColorAt(0.62, QColor(theme.SAFELIGHT_DEEP))
            g.setColorAt(1.0, QColor(theme.SAFELIGHT_DEEP))
            p.fillRect(r, g)
            bloom = QRadialGradient(QPointF(r.center().x(), r.center().y() - r.height() * 0.12),
                                    r.width() * 0.9)
            bloom.setColorAt(0.0, _rgba(theme.SAFELIGHT_BRIGHT, 120))
            bloom.setColorAt(1.0, _rgba(theme.SAFELIGHT_BRIGHT, 0))
            p.setBrush(bloom)
            p.drawRect(r)

            # and once that frame has been developed, it hangs here, drying
            picture = self._pics.get(base + i)
            if picture is not None:
                scale = min(r.width() / picture.width(), r.height() / picture.height())
                dw, dh = picture.width() * scale, picture.height() * scale
                p.drawPixmap(QRectF(r.left() + (r.width() - dw) / 2.0,
                                    r.top() + (r.height() - dh) / 2.0, dw, dh),
                             picture, QRectF(picture.rect()))

        # the perforations
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.HAIRLINE_STRONG))
        step = u * 0.2667
        nh = max(k * 3, int(w / step))
        hole_w = min(6.0, step * 0.6)
        for i in range(nh):
            hx = x + i * (w - hole_w) / nh
            p.drawRect(QRectF(hx, y + hole * 0.5, hole_w, hole))
            p.drawRect(QRectF(hx, y + h - hole * 1.5, hole_w, hole))


# --- the tray -------------------------------------------------------------


class Tray(QWidget):
    """The developer tray, and the print coming up in it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._emerged = 0.62          # how much of the print is up, from the top
        self._print = None            # the print a frame has made, if one has
        self._frame = 0
        self._of = 0

    def set_photo(self, pixmap=None, frame: int = 0, of: int = 0) -> None:
        """The print a frame has made: the tray shows it as it lands."""
        self._print = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        self._frame, self._of = int(frame), int(of)
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        pad = 16.0
        label_h = 34.0
        tray = QRectF(pad, pad, w - 2 * pad, h - pad - label_h - pad)
        if tray.width() <= 0 or tray.height() <= 0:
            p.end()
            return

        # a soft safelight bloom around the tray, the way the reference glows
        glow = QRadialGradient(tray.center(), max(tray.width(), tray.height()) * 0.60)
        glow.setColorAt(0.0, _rgba(theme.SAFELIGHT_BRIGHT, 46))
        glow.setColorAt(1.0, _rgba(theme.SAFELIGHT_BRIGHT, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawRect(self.rect())

        # the tray
        p.setBrush(QColor(theme.SURFACE))
        p.setPen(QPen(QColor(theme.HAIRLINE_STRONG), 1))
        p.drawRoundedRect(tray, theme.RADIUS_CONTROL, theme.RADIUS_CONTROL)

        # the bath: a little darker than the tray, so the tray has depth
        bath = tray.adjusted(12, 12, -12, -12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.SAFELIGHT_DEEP))
        p.drawRoundedRect(bath, 4, 4)

        # the print: 3:2, square corners — "a photograph is never framed or rounded"
        margin = 34.0
        pw = min(bath.width() - margin * 2, (bath.height() - margin * 2) * 1.5)
        ph = pw / 1.5
        print_rect = QRectF(0, 0, pw, ph)
        print_rect.moveCenter(bath.center())
        if self._print is not None:
            # the frame the run has just written, whole, inside the print's own shape:
            # the prints come up out of the developer as the roll goes on
            pm = self._print
            scale = min(print_rect.width() / pm.width(),
                        print_rect.height() / pm.height())
            w, h = pm.width() * scale, pm.height() * scale
            p.drawPixmap(QRectF(print_rect.left() + (print_rect.width() - w) / 2.0,
                                print_rect.top() + (print_rect.height() - h) / 2.0,
                                w, h), pm, QRectF(pm.rect()))
        else:
            self._photo(p, print_rect)

        # the developer line, where the print is still going under
        meniscus = print_rect.top() + print_rect.height() * self._emerged
        sub = QRectF(print_rect.left(), meniscus, print_rect.width(),
                     print_rect.bottom() - meniscus)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_rgba(theme.SAFELIGHT_DEEP, 214))
        p.drawRect(sub)
        # no rule across it: this is the surface of the developer, not a line drawn on
        # the photograph. The dimmed bath below and the gleam above are what say so.
        p.setBrush(Qt.BrushStyle.NoBrush)
        # a thin gleam just above the line, as the liquid catches the light
        gleam = QLinearGradient(QPointF(0, meniscus - 12), QPointF(0, meniscus))
        gleam.setColorAt(0.0, _rgba(theme.SAFELIGHT_BRIGHT, 0))
        gleam.setColorAt(1.0, _rgba(theme.SAFELIGHT_BRIGHT, 90))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gleam)
        p.drawRect(QRectF(print_rect.left(), meniscus - 12, print_rect.width(), 12))

        # the tray's name
        p.setFont(theme.font(11, 600, 1.8))
        p.setPen(QColor(theme.SAFELIGHT_BRIGHT))
        p.drawText(QRectF(0, h - label_h, w, label_h), _CENTRE, "DEVELOPER")
        p.end()

    def _photo(self, p: QPainter, r: QRectF):
        """An out-of-focus frame under the safelight: a warm field and a bloom."""
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0.0, QColor(theme.SAFELIGHT))
        g.setColorAt(0.60, QColor(theme.SAFELIGHT_DEEP))
        g.setColorAt(1.0, QColor(theme.SAFELIGHT_DEEP))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(r, g)

        def blob(cx: float, cy: float, rad: float, token: str, alpha: int):
            centre = QPointF(r.left() + r.width() * cx, r.top() + r.height() * cy)
            grad = QRadialGradient(centre, r.height() * rad)
            grad.setColorAt(0.0, _rgba(token, alpha))
            grad.setColorAt(1.0, _rgba(token, 0))
            p.setBrush(grad)
            p.drawRect(r)

        blob(0.42, 0.40, 0.48, theme.SAFELIGHT_BRIGHT, 150)  # the light itself
        blob(0.44, 0.44, 0.26, theme.INK, 46)
        blob(0.82, 0.74, 0.36, theme.SAFELIGHT_DEEP, 175)    # the shadow side
        blob(0.14, 0.86, 0.32, theme.SAFELIGHT_DEEP, 150)


# --- the clock ------------------------------------------------------------


class Clock(QWidget):
    """The dial of the run: a needle that steps round a frame at a time, and the time.

    The hand counts pictures, not seconds. A hand driven by the clock crept round while
    the frames came in bursts and said nothing about how much of the roll was done, which
    is the only thing being asked of it; the time has the middle, where it can be read as
    a number.
    """

    def __init__(self, size: int = 136, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._developed = 0
        self._total = 0
        self._elapsed = 0
        self._fraction = 0.0

    def set_progress(self, developed: int, total: int, elapsed: int = 0):
        """One step of the needle for each frame developed; the middle holds the time."""
        self._developed = max(0, int(developed))
        self._total = max(0, int(total))
        self._fraction = (self._developed / self._total) if self._total else 0.0
        self._elapsed = max(0, int(elapsed))
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 5

        for i in range(60):
            major = i % 5 == 0
            angle = 2 * math.pi * i / 60 - math.pi / 2
            inner = radius - (radius * 0.13 if major else radius * 0.065)
            pen = QPen(QColor(theme.SAFELIGHT_BRIGHT) if major else QColor(theme.SAFELIGHT),
                       1.8 if major else 1.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle)),
                       QPointF(cx + inner * math.cos(angle), cy + inner * math.sin(angle)))

        # the needle: one step for each frame developed, so it reads as how far
        # round the roll the run has got, and it does not move between frames
        ang = 2 * math.pi * self._fraction - math.pi / 2
        tip = QPointF(cx + radius * 0.80 * math.cos(ang), cy + radius * 0.80 * math.sin(ang))
        pen = QPen(QColor(theme.SAFELIGHT_BRIGHT), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx, cy), tip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.SAFELIGHT_BRIGHT))
        p.drawEllipse(tip, 3.6, 3.6)
        p.drawEllipse(QPointF(cx, cy), 3.0, 3.0)

        # and the time in the middle
        p.setFont(_tabular(theme.font(30, 600)))
        p.setPen(QColor(theme.INK))
        p.drawText(QRectF(0, cy - 32, w, 36),
                   int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom),
                   _clock(self._elapsed))
        p.setFont(theme.font(10, 600, 1.6))
        p.setPen(QColor(theme.SAFELIGHT_BRIGHT))
        p.drawText(QRectF(0, cy + 1, w, 18),
                   int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), "ELAPSED")
        p.end()


# --- the develop, off the GUI thread --------------------------------------


class _Developer(QThread):
    """One roll after another, on a thread, driving `develop_roll`'s `on_frame`."""

    progress = Signal(dict)
    done = Signal()

    def __init__(self, rolls, settings, parent=None):
        super().__init__(parent)
        self.rolls = list(rolls or [])
        self.settings = dict(settings or {})
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            self._develop()
        except _Stopped:
            pass
        except Exception as exc:  # noqa: BLE001 — a roll can fail; say so, do not die
            self.progress.emit({"error": f"{type(exc).__name__}: {exc}"})
            # The panel's one line is all anyone sees of this, and a windowed build has
            # no console to keep it; the parent's output is already pointed at the log in
            # that case, so the reason outlives the window.
            import traceback

            traceback.print_exc()
        finally:
            self.done.emit()

    def _develop(self):
        from ..engine.develop import SCAN_KEY, SCAN_KEY_DARKROOMS, Size, size_of
        from ..engine.table import shipped_or_none
        from ..folder import develop_one, worker_count

        s = self.settings
        # `Size.SMALL` is 0, so `s.get("size") or "full"` quietly developed at Full:
        # a size of zero is a size, not an absence. Found by timing the window against
        # the command line on the same roll: 80.7s against 5s, at sixteen times the
        # work a frame and enough memory that the window aborted in a paint.
        size = size_of(s["size"]) if s.get("size") is not None else Size.FULL
        quality = int(s.get("quality") or 92)
        key = str(s.get("key") or "darkrooms").lower()
        ev = float(s.get("ev", 0.0) or 0.0)
        stretch = bool(s.get("stretch", False))
        infer = bool(s.get("infer", True))
        scan_key = SCAN_KEY if key.startswith("mfilm") else SCAN_KEY_DARKROOMS
        tables = s.get("tables") or shipped_or_none()
        out_parent = Path(s.get("out") or ".")
        # the run's own job count if it was given one, else what the machine has
        jobs = int(s["jobs"]) if s.get("jobs") else worker_count(size)

        total = sum(int(getattr(r, "frames", 0) or 0) for r in self.rolls)
        began = time.monotonic()
        self.progress.emit({"total": total, "developed": 0, "workers": jobs})

        done = 0
        for i, roll in enumerate(self.rolls):
            if self._stop:
                break
            frames = int(getattr(roll, "frames", 0) or 0)
            self.progress.emit({
                "roll_index": i, "rolls_total": len(self.rolls),
                "caption": getattr(roll, "caption", "") or roll.stock.name,
                "film": roll.stock.name, "frames_in_roll": frames, "frame_no": 0})

            look = self._look(roll, s.get("films") or {})
            raws = self._raws(roll, s)
            # a roll on screen carries the camera's own record, and the record is
            # what names every frame; with no record there is nothing to develop
            raw_roll = getattr(roll, "record", None)
            if not isinstance(getattr(raw_roll, "frames", None), list):
                raw_roll = roll if isinstance(getattr(roll, "frames", None), list) else None

            if look is not None and raws is not None and raw_roll is not None:
                def on_frame(_roll, _exposure, _path, n, _of, _cached, base=done, at=began):
                    if self._stop:
                        raise _Stopped
                    # the worker writes the print itself, so by the time it is reported
                    # the picture exists and the tray can show it
                    self._emit(base + n, n, total, at, _path)

                develop_one(raw_roll, look, raws, out=out_parent, size=size,
                            tables=tables, scan_key=scan_key, quality=quality,
                            on_frame=on_frame, jobs=jobs, ev=ev, stretch=stretch, infer=infer,
                            stop=lambda: self._stop)
                done += frames
            else:
                # A roll we cannot walk frame by frame — no raw folder, or nothing
                # that names the frames. Step it through anyway, so the screen still
                # reads rather than sitting still.
                for n in range(1, frames + 1):
                    if self._stop:
                        break
                    time.sleep(0.12)
                    self._emit(done + n, n, total, began)
                done += frames

        self.progress.emit({"elapsed": int(time.monotonic() - began), "finished": True})

    def _emit(self, developed: int, frame_no: int, total: int, began: float,
              picture=None):
        elapsed = int(time.monotonic() - began)
        per_frame = elapsed / developed if developed else 0.0
        left = int(per_frame * max(total - developed, 0))
        stage = min(len(STEPS) - 1, int(developed / total * len(STEPS))) if total else 0
        state = {"developed": developed, "frame_no": frame_no,
                 "elapsed": elapsed, "left": left, "step": stage}
        if picture is not None:
            state["picture"] = str(picture)
        self.progress.emit(state)

    @staticmethod
    def _look(roll, overrides: dict):
        """The film's look: the panel's own choice, else the roll's stock."""
        from ..engine import load_stocks
        from ..folder import film_by_key
        stock = getattr(roll, "stock", None)
        want = overrides.get(getattr(roll, "folder", "") or "")
        for probe in (want, getattr(stock, "key", None), getattr(stock, "name", None)):
            if not probe:
                continue
            look = film_by_key(probe)
            if look is not None:
                return look
        name = (getattr(stock, "name", "") or "").strip().lower()
        if name:
            for look in load_stocks():
                if look.name.strip().lower() == name:
                    return look
        return None

    @staticmethod
    def _raws(roll, settings: dict):
        """Where this roll's RAWs are, if anywhere we can read them."""
        where = getattr(roll, "where", None)
        if where is not None:
            return Path(where).parent
        for probe in (getattr(roll, "raws", None), settings.get("raws"),
                      settings.get("folder")):
            if probe:
                return Path(probe)
        return None


# --- the screen -----------------------------------------------------------


class DevelopingScreen(QWidget):
    """The safelight, the drying line, the step readout and the parallel develop."""

    back = Signal()
    finished = Signal(bool)     # a run has ended: True if it ran the whole way

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rolls: list = []
        self._settings: dict = {}
        self._thread: _Developer | None = None
        self._finished = False
        # a run's own clock, so the screen moves from the moment Start is pressed
        # rather than from the first frame that happens to land
        self._began = 0.0
        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._tick)
        self._rolls_total = 0
        self._roll_index = 0
        self._total = 0
        self._developed = 0
        self._frame_no = 0
        self._step = 0
        self._workers = 0
        self._elapsed = 0
        self._left = 0
        self._build()

    # -- the safelight ----------------------------------------------------

    def paintEvent(self, _event):  # noqa: N802
        """The safelight itself: the dark ground, and the glow coming off the tray."""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SAFELIGHT_DEEP))
        centre = QPointF(self.width() * 0.34, self.height() * 0.56)
        glow = QRadialGradient(centre, max(self.width(), self.height()) * 0.66)
        glow.setColorAt(0.0, _rgba(theme.SAFELIGHT, 165))
        glow.setColorAt(1.0, _rgba(theme.SAFELIGHT, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawRect(self.rect())
        p.end()

    # -- the sheet --------------------------------------------------------

    def _sheet(self) -> str:
        t = theme
        return f"""
        QLabel#accent {{ color: {t.SAFELIGHT_BRIGHT}; font-size: 11px; font-weight: 600; }}
        QLabel#stepname {{ color: {t.INK}; font-size: 20px; font-weight: 600; }}
        QLabel#stepnote {{ color: {t.INK_MUTED}; font-size: 13px; }}
        QLabel#counter {{ color: {t.INK}; font-size: 25px; font-weight: 600; }}
        QLabel#counterlabel {{ color: {t.INK_FAINT}; font-size: 10px; font-weight: 600; }}
        QPushButton#stop {{
            background: transparent; color: {t.INK};
            border: 1px solid {t.SAFELIGHT_BRIGHT};
            border-radius: {t.RADIUS_CONTROL}px;
            padding: 0 22px; height: 40px; font-weight: 600;
        }}
        QPushButton#stop:hover {{ background: {t.SAFELIGHT}; }}
        """

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 18, 30, 18)
        root.setSpacing(0)

        self.drying = DryingLine()          # the roll tells it how long to be
        root.addWidget(self.drying)
        root.addSpacing(24)

        body = QHBoxLayout()
        body.setSpacing(40)
        self.tray = Tray()
        body.addWidget(self.tray, 1)

        column = QWidget()
        column.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        column.setFixedWidth(374)
        col = QVBoxLayout(column)
        col.setContentsMargins(0, 8, 0, 0)
        col.setSpacing(0)

        self.roll_cap = QLabel("")
        self.roll_cap.setObjectName("accent")
        self.roll_cap.setFont(theme.font(11, 600, 3.0))
        col.addWidget(self.roll_cap)
        col.addSpacing(9)

        self.film = QLabel("—")
        self.film.setProperty("role", "headline")
        col.addWidget(self.film)
        col.addSpacing(7)

        self.place = QLabel("")
        self.place.setProperty("role", "faint")
        col.addWidget(self.place)
        col.addSpacing(22)

        self.clock = Clock()
        col.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignLeft)
        col.addSpacing(24)

        self.step = QLabel("—")
        self.step.setObjectName("stepname")
        col.addWidget(self.step)
        col.addSpacing(6)

        self.note = QLabel("")
        self.note.setObjectName("stepnote")
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        col.addSpacing(28)

        counters = QHBoxLayout()
        counters.setSpacing(26)
        self.c_developed, self.v_developed = self._counter("0/0", "DEVELOPED")
        self.c_left, self.v_left = self._counter("0:00", "LEFT")
        self.c_workers, self.v_workers = self._counter("0", "AT ONCE")
        counters.addWidget(self.c_developed)
        counters.addWidget(self.c_left)
        counters.addWidget(self.c_workers)
        counters.addStretch(1)
        col.addLayout(counters)
        col.addSpacing(24)

        self.stop = QPushButton("■  Stop")
        self.stop.setObjectName("stop")
        self.stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop.clicked.connect(self.stop_run)
        col.addWidget(self.stop, 0, Qt.AlignmentFlag.AlignLeft)
        col.addStretch(1)

        body.addWidget(column, 0)
        root.addLayout(body, 1)

        root.addSpacing(18)
        chips = QHBoxLayout()
        chips.setSpacing(9)
        self._chips: list[QLabel] = []
        for i, (name, _note) in enumerate(STEPS):
            chip = QLabel(f"No. {i + 1:02d}  {name}")
            chip.setFont(theme.font(11, 600))
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._chips.append(chip)
            chips.addWidget(chip)
        chips.addStretch(1)
        root.addLayout(chips)

        self._highlight(self._step)
        self.setStyleSheet(self._sheet())

    def _counter(self, value: str, label: str) -> tuple[QWidget, QLabel]:
        box = QWidget()
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        num = QLabel(value)
        num.setObjectName("counter")
        num.setFont(_tabular(theme.font(25, 600)))
        cap = QLabel(label)
        cap.setObjectName("counterlabel")
        v.addWidget(num)
        v.addWidget(cap)
        return box, num

    # -- the state --------------------------------------------------------

    def _highlight(self, current: int):
        t = theme
        for i, chip in enumerate(self._chips):
            if i == current:
                chip.setStyleSheet(
                    f"color:{t.INK}; background:{t.SAFELIGHT_DEEP}; font-size:11px; font-weight:600;"
                    f"border:1px solid {t.SAFELIGHT_BRIGHT}; border-radius:{t.RADIUS_CONTROL}px;"
                    "padding:7px 12px;")
            else:
                chip.setStyleSheet(
                    f"color:{t.INK_FAINT}; background:transparent; font-size:11px; font-weight:600;"
                    f"border:1px solid {t.HAIRLINE_STRONG}; border-radius:{t.RADIUS_CONTROL}px;"
                    "padding:7px 12px;")

    def _set_step(self, index: int):
        self._step = max(0, min(len(STEPS) - 1, index))
        name, note = STEPS[self._step]
        self.step.setText(name)
        self.note.setText(f"Frame {self._frame_no:02d} · {note}")
        self._highlight(self._step)

    def _set_counters(self):
        self.v_developed.setText(f"{self._developed}/{self._total}")
        # no rate yet is not the same as no time left: until the first frame lands
        # there is nothing honest to say about how long the rest will take
        self.v_left.setText("—" if self._left is None else _clock(self._left))
        self.v_workers.setText(str(self._workers))
        self.clock.set_progress(self._developed, self._total, self._elapsed)

    def _tick(self) -> None:
        """One second of the run, whatever the frames are doing."""
        self._elapsed = max(0, int(time.monotonic() - self._began))
        self._set_counters()

    def _set_place(self, roll, frame_no: int):
        frames = int(getattr(roll, "frames", 0) or 0)
        self.place.setText(f"Frame {frame_no} of {frames} · "
                           f"roll {self._roll_index + 1} of {self._rolls_total}")

    # -- the run ----------------------------------------------------------

    def start(self, rolls, settings):
        """The rolls to develop and how — off the GUI thread, one roll at a time."""
        self.stop_thread()
        self._rolls = list(rolls or [])
        self._settings = dict(settings or {})
        self._rolls_total = len(self._rolls)
        self._total = sum(int(getattr(r, "frames", 0) or 0) for r in self._rolls)
        self._developed = 0
        self._frame_no = 0
        self._elapsed = 0
        self._left = None               # until a frame says how fast they come
        self._finished = False
        self._began = time.monotonic()
        self._ticker.start()
        self._set_step(0)
        # Nothing of the last run survives on the screen. The tray and the line are the
        # only two things here that hold a picture, and neither used to be emptied: a run
        # began with the previous run's print still in the tray, and said "roll 1 of 1"
        # from the run before.
        self._roll_index = 0
        self._workers = 0
        self._drying_roll = None        # no roll has reported yet: the first one clears
        self.tray.set_photo(None)
        self.drying.set_frames(int(getattr(self._rolls[0], "frames", 0) or 0)
                               if self._rolls else 0)
        self.drying.clear()
        if self._rolls:
            self._set_place(self._rolls[0], 0)
        self._set_counters()
        self._thread = _Developer(self._rolls, self._settings)
        self._thread.progress.connect(self._on_progress)
        self._thread.done.connect(self._on_done)
        self._thread.start()

    def stop_thread(self):
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.stop()
        self._ticker.stop()

    def stop_run(self):
        self.stop_thread()
        self.back.emit()

    def _on_progress(self, state: dict):
        if "caption" in state:
            self._roll_index = state.get("roll_index", self._roll_index)
            self._rolls_total = state.get("rolls_total", self._rolls_total)
            self.roll_cap.setText(state.get("caption", ""))
            self.film.setText(state.get("film", "—"))
        if "total" in state:
            self._total = state["total"]
        if "workers" in state:
            self._workers = state["workers"]
        if "developed" in state:
            self._developed = state["developed"]
        if "frame_no" in state:
            self._frame_no = state["frame_no"]
        if "elapsed" in state:
            self._elapsed = state["elapsed"]
        if "roll_index" in state and state["roll_index"] != getattr(self, "_drying_roll", None):
            self._drying_roll = state["roll_index"]
            # the line is the roll's own length: one slot a frame, and no fixed twelve
            self.drying.set_frames(state.get("frames_in_roll") or 0)
            self.drying.clear()                  # another roll on the line, nothing dry
            self.tray.set_photo(None)            # nor the last film's print in the tray
        if state.get("picture"):
            self.tray.set_photo(QPixmap(str(state["picture"])),
                                state.get("frame_no", 0), self._total)
            # and it hangs on the line, drying, as it comes out of the developer
            self.drying.set_picture(int(state.get("frame_no", 0)), state["picture"])
        if "left" in state:
            self._left = state["left"]
        if state.get("finished"):
            self._finished = state["finished"]
        if self._rolls:
            self._set_place(self._rolls[self._roll_index], self._frame_no)
        self._set_step(state.get("step", self._step))
        self._set_counters()

    def _on_done(self):
        self._ticker.stop()
        if self._finished:
            # it ran the whole way, so the counters are the run's own last word.
            # A run that was stopped keeps whatever it reached rather than
            # claiming frames it never wrote.
            self._developed = self._total
            self._left = 0
        self._set_counters()
        self.finished.emit(bool(self._finished))

    # -- the preview ------------------------------------------------------

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._rolls:
            self._preview()

    def _preview(self):
        """`--shot` has no run, so stand up a plausible mid-run from the demo rolls."""
        from ..demo import demo_rolls
        from ..folder import worker_count

        rolls = demo_rolls()
        self._rolls = rolls
        self._rolls_total = len(rolls)
        self._roll_index = 0
        self._total = sum(int(r.frames) for r in rolls)
        self._developed = 58
        self._frame_no = 1
        self._elapsed = 157
        self._left = 637
        try:
            self._workers = worker_count()
        except Exception:  # noqa: BLE001 — a preview must not fall over
            self._workers = 4
        roll = rolls[0]
        # the line is the roll's own length: the demo is a roll of nine, so the line is
        # nine slots, not the fixed twelve it used to be whatever the roll was
        self.drying.set_frames(int(getattr(roll, "frames", 0) or 0))
        self.drying.clear()
        self.roll_cap.setText(roll.caption)
        self.film.setText(roll.stock.name)
        self._set_place(roll, self._frame_no)
        self._set_step(5)
        self._set_counters()
