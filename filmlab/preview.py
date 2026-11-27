"""The picture the camera left inside a RAW, before anything is developed.

A frame's *print* only exists after a develop, so a folder opened for the first time has
no pictures to show at all -- and the only picture of a frame that exists at that point is
the one written into the file beside the sensor data. Canon puts a full-size JPEG preview
in there, and rawpy hands it out without developing anything, which is what makes a roll
visible the moment its folder is opened.

Nothing here is developed, colour-managed or measured: it is the camera's own JPEG, and it
is only for showing which frame is which. The print stays the thing that is dark.

**Reading a file is done off the GUI thread.** Opening one CR2 for its preview costs 175 to
300 ms, mostly in rawpy opening the file, and a roll is 36 frames -- nine seconds of frozen
window, and a card folder of 161 photographs would be worse. So the paint path never reads
anything: it draws what is ready and asks for the rest, and a `ready` signal repaints the
strip as each picture arrives. The work is cached by path and modification time, so a
screen redrawn, or a folder reopened, reads nothing at all.

QPixmap belongs to the GUI thread, so the cache holds QImages and the conversion happens
where the painting does.
"""

from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

#: What a camera writes. Anything else Qt opens itself and never reaches this module.
RAW_SUFFIXES = (".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".sr2", ".srf",
                ".raf", ".rw2", ".orf", ".pef", ".dng", ".raw", ".rwl")

SIZE = 420                                # plenty for a frame on a card

_IMAGES: dict[tuple, object] = {}          # a QImage, or False for "there is none"
_PIXMAPS: dict[tuple, object] = {}
_CACHE_MAX = 512


def is_raw(path) -> bool:
    """True for a file Qt will not open, so the preview inside it has to be asked for."""
    return Path(str(path)).suffix.lower() in RAW_SUFFIXES


def _key(path, size: int) -> tuple | None:
    path = Path(str(path))
    try:
        return (str(path), path.stat().st_mtime_ns, int(size))
    except OSError:
        return None


def image(path, size: int = SIZE):
    """The frame's own preview as a QImage, reading the file if it is not cached.

    Safe to call off the GUI thread, which is the point: this is the slow half.
    """
    key = _key(path, size)
    if key is None:
        return None
    if key in _IMAGES:
        return _IMAGES[key] or None
    found = _extract(Path(str(path)), size)
    if len(_IMAGES) >= _CACHE_MAX:
        _IMAGES.clear()
        _PIXMAPS.clear()
    _IMAGES[key] = found if found is not None else False
    return found


def thumb(path, size: int = SIZE):
    """A QPixmap for what is already cached, or None -- it never reads the file itself."""
    from PySide6.QtGui import QPixmap

    key = _key(path, size)
    if key is None:
        return None
    if key in _PIXMAPS:
        return _PIXMAPS[key] or None
    found = _IMAGES.get(key)
    if not found:                              # never asked for, or nothing in the file
        return None
    pixmap = QPixmap.fromImage(found)
    pixmap = None if pixmap.isNull() else pixmap
    _PIXMAPS[key] = pixmap if pixmap is not None else False
    return pixmap


class _Loader:
    """One background thread, reading previews in the order they are asked for.

    A plain object rather than a QThread of its own: it owns one, and `ready` is emitted
    from it so a widget can repaint without knowing anything about threads.
    """

    def __init__(self):
        from PySide6.QtCore import QObject, QThread, Signal

        self._lock = threading.Lock()
        self._queue: deque[str] = deque()
        self._asked: set[str] = set()
        self._thread: QThread | None = None
        self._stop = False

        outer = self

        class _Signal(QObject):
            ready = Signal()

        class _Thread(QThread):
            def run(self):
                while not outer._stop:
                    with outer._lock:
                        if not outer._queue:
                            return
                        path = outer._queue.popleft()
                    if image(path) is not None:
                        self.ready.emit()
                    # forgotten only once it has been read, so that `pending()` is
                    # true for as long as there is really something on the way
                    with outer._lock:
                        outer._asked.discard(path)

        self.signals = _Signal()
        self.ready = self.signals.ready
        self._thread_class = _Thread

    def ask(self, paths) -> None:
        """Queue paths to read. Called from the GUI thread, and cheap."""
        wanted = []
        with self._lock:
            for path in paths:
                text = str(path)
                if not is_raw(text) or _key(text, SIZE) in _IMAGES or text in self._asked:
                    continue
                self._asked.add(text)
                wanted.append(text)
            self._queue.extend(wanted)
        if wanted:
            self._start()

    def _start(self) -> None:
        if self._thread is not None:
            if self._thread.isRunning():
                return
            self._thread.wait(2000)
        self._thread = self._thread_class()
        self._thread.ready = self.ready
        self._thread.start()

    def pending(self) -> bool:
        with self._lock:
            return bool(self._queue) or bool(self._asked)

    def stop(self) -> None:
        self._stop = True
        with self._lock:
            self._queue.clear()
        if self._thread is not None:
            self._thread.wait(2000)


_LOADER: _Loader | None = None


def loader() -> _Loader:
    global _LOADER
    if _LOADER is None:
        _LOADER = _Loader()
    return _LOADER


def warm(paths) -> None:
    """Ask for these to be read in the background. Nothing happens on this thread."""
    loader().ask([p for p in (paths or []) if p])


def pending() -> bool:
    """True while there are previews still being read, for a caller that must wait."""
    return _LOADER is not None and _LOADER.pending()


def _extract(path: Path, size: int):
    """The camera's own JPEG, out of the RAW, with nothing developed, scaled down."""
    from PySide6.QtGui import QImage

    try:
        import rawpy
    except Exception:                    # noqa: BLE001 -- no reader, no previews
        return None
    try:
        with rawpy.imread(str(path)) as raw:
            found = raw.extract_thumb()
    except Exception:                    # noqa: BLE001 -- unreadable: a frame with none
        return None

    try:
        if found.format == rawpy.ThumbFormat.JPEG:
            picture = QImage()
            picture.loadFromData(bytes(found.data))
            return _scaled(picture, size)
        if found.format == rawpy.ThumbFormat.BITMAP:
            import numpy as np

            a = np.ascontiguousarray(np.asarray(found.data)[:, :, :3])
            h, w = a.shape[:2]
            return _scaled(QImage(a.data, w, h, 3 * w,
                                  QImage.Format.Format_RGB888).copy(), size)
    except Exception:                    # noqa: BLE001
        return None
    return None


def _scaled(picture, size: int):
    """Down to the size a frame is drawn at, here, so the GUI thread does not."""
    from PySide6.QtCore import Qt

    if picture.isNull():
        return None
    if picture.width() <= size and picture.height() <= size:
        return picture
    return picture.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
