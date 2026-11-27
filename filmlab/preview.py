"""The picture the camera left inside a RAW, before anything is developed.

A frame's *print* only exists after a develop, so a folder opened for the first time has
no pictures to show at all -- and the only picture of a frame that exists at that point is
the one written into the file beside the sensor data. Canon puts a full-size JPEG preview
in there, and rawpy hands it out without developing anything, which is what makes a roll
visible the moment its folder is opened.

Nothing here is developed, colour-managed or measured: it is the camera's own JPEG, and it
is only for showing which frame is which. The print stays the thing that is dark.

**The reading happens in worker processes, not on a thread.** Measured on a folder of
sixteen frames with the interface asking for a tick every 20 ms: the ninetieth-percentile
gap was **226 ms** and the worst 252, which is rawpy holding the interpreter for most of
each read. One frame costs 175-300 ms that way, and a card of 152 photographs froze the
window for the better part of a minute. So the reads go to a small pool of processes -- the
same machinery, and the same `spawn`, as the develop uses -- and only small PNGs come back
to be turned into pictures here.

Three other things keep this cheap:

  * the paint path never reads anything. It draws what is ready and asks for the rest.
  * `ready` is emitted **once per poll**, not once per picture: a strip of 36 frames
    otherwise redraws 36 times while a roll loads.
  * a thumbnail is written to a cache beside the app's own data, keyed by path and
    modification time, so reopening a folder -- or restarting filmlab -- shows the whole
    roll at once instead of reading it again.

QPixmap belongs to the GUI thread, so the in-memory cache holds QImages and the conversion
happens where the painting does.
"""

from __future__ import annotations

import atexit
import hashlib
import io
import os
import threading
from pathlib import Path

# Qt is imported where it is used and not before: a worker process imports this module to
# get `_read_one`, and a worker has no use for Qt's GUI library at all.

#: What a camera writes. Anything else Qt opens itself and never reaches this module.
RAW_SUFFIXES = (".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".sr2", ".srf",
                ".raf", ".rw2", ".orf", ".pef", ".dng", ".raw", ".rwl")

SIZE = 420                                # plenty for a frame on a card
_WORKERS = 4
_POLL_MS = 60
_CACHE_MAX = 512

_IMAGES: dict[tuple, object] = {}          # a QImage, or False for "there is none"
_PIXMAPS: dict[tuple, object] = {}


_SIGNALS = None


def loader():
    """Something whose `ready` a widget can connect to and repaint on.

    Emitted once for a batch of previews, never once a picture.
    """
    global _SIGNALS
    if _SIGNALS is None:
        from PySide6.QtCore import QObject, Signal

        class _Ready(QObject):
            ready = Signal()

        _SIGNALS = _Ready()
    return _SIGNALS


def is_raw(path) -> bool:
    """True for a file Qt will not open, so the preview inside it has to be asked for."""
    return Path(str(path)).suffix.lower() in RAW_SUFFIXES


def _key(path, size: int = SIZE) -> tuple | None:
    path = Path(str(path))
    try:
        return (str(path), path.stat().st_mtime_ns, int(size))
    except OSError:
        return None


def thumb(path, size: int = SIZE):
    """A QPixmap for what is already cached, or None -- it never reads anything itself."""
    from PySide6.QtGui import QPixmap

    key = _key(path, size)
    if key is None:
        return None
    if key in _PIXMAPS:
        return _PIXMAPS[key] or None
    found = _IMAGES.get(key)
    if not found:
        return None
    pixmap = QPixmap.fromImage(found)
    pixmap = None if pixmap.isNull() else pixmap
    _PIXMAPS[key] = pixmap if pixmap is not None else False
    return pixmap


def image(path, size: int = SIZE):
    """The frame's own preview as a QImage, reading it here and now.

    For a caller that is not the window -- a check, or something with no event loop. The
    window uses `warm()` and never waits.
    """
    key = _key(path, size)
    if key is None:
        return None
    if key in _IMAGES:
        return _IMAGES[key] or None
    found = _from_disk(key)
    if found is None:
        data = _read_one(str(path), int(size))
        found = _decode(data)
        if data is not None:
            _to_disk(key, data)
    _remember(key, found)
    return found


def warm(paths) -> None:
    """Ask for these to be read in the background. Returns at once."""
    _reader().ask([p for p in (paths or []) if p and is_raw(p)])


def pending() -> bool:
    """True while there are previews still being read, for a caller that must wait."""
    return _READER is not None and _READER.pending()


def stop() -> None:
    """Stop the reading: the pool goes, the pictures already read stay cached."""
    if _READER is not None:
        _READER.stop()


def _remember(key: tuple, found) -> None:
    if len(_IMAGES) >= _CACHE_MAX:
        _IMAGES.clear()
        _PIXMAPS.clear()
    _IMAGES[key] = found if found is not None else False


# --- the pictures themselves, in another process --------------------------------------


def _read_one(path: str, size: int) -> bytes | None:
    """One frame's preview, as PNG bytes. Runs in a worker: nothing of the app is needed."""
    try:
        import rawpy
    except Exception:                      # noqa: BLE001 -- no reader, no previews
        return None
    try:
        with rawpy.imread(path) as raw:
            found = raw.extract_thumb()
    except Exception:                      # noqa: BLE001 -- unreadable: a frame with none
        return None

    try:
        from PIL import Image

        if found.format == rawpy.ThumbFormat.JPEG:
            picture = Image.open(io.BytesIO(bytes(found.data)))
        elif found.format == rawpy.ThumbFormat.BITMAP:
            picture = Image.fromarray(found.data)
        else:
            return None
        picture = picture.convert("RGB")
        picture.thumbnail((size, size), Image.LANCZOS)
        out = io.BytesIO()
        picture.save(out, "PNG")
        return out.getvalue()
    except Exception:                      # noqa: BLE001
        return None


def _decode(data) -> object:
    from PySide6.QtGui import QImage

    if not data:
        return None
    picture = QImage()
    picture.loadFromData(bytes(data))
    return None if picture.isNull() else picture


# --- the cache beside the app's own data ----------------------------------------------


def _cache_dir() -> Path | None:
    base = (os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
            or os.path.join(Path.home(), ".cache"))
    path = Path(base) / "filmlab" / "previews"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return path


def _cache_file(key: tuple) -> Path | None:
    folder = _cache_dir()
    if folder is None:
        return None
    digest = hashlib.sha1(repr(key).encode("utf-8", "replace")).hexdigest()
    return folder / (digest + ".png")


def _from_disk(key: tuple):
    where = _cache_file(key)
    if where is None:
        return None
    try:
        return _decode(where.read_bytes())
    except OSError:
        return None


def _to_disk(key: tuple, data) -> None:
    where = _cache_file(key)
    if where is None or not data:
        return
    try:
        where.write_bytes(bytes(data))
    except OSError:
        pass


# --- the reader ------------------------------------------------------------------------


class _Reader:
    """Reads previews in other processes and hands the pictures back to this one."""

    def __init__(self):
        from PySide6.QtCore import QTimer

        self._pool = None
        self._unavailable = False
        self._in_flight: dict = {}
        self._asked: set = set()
        self._timer = QTimer()
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._collect)

    def ask(self, paths) -> None:
        wanted: list[tuple] = []
        landed = False
        for path in paths:
            key = _key(path)
            if key is None or key in _IMAGES or key in self._asked:
                continue
            found = _from_disk(key)
            if found is not None:              # shown at once, from a previous visit
                _remember(key, found)
                landed = True
                continue
            wanted.append((key, str(path)))
        if landed:
            loader().ready.emit()
        if not wanted:
            return
        pool = self._pool_or_none()
        if pool is None:
            return
        for key, text in wanted:
            self._asked.add(key)
            self._in_flight[pool.submit(_read_one, text, SIZE)] = key
        if not self._timer.isActive():
            self._timer.start()

    def _collect(self) -> None:
        landed = 0
        for future, key in list(self._in_flight.items()):
            if not future.done():
                continue
            del self._in_flight[future]
            self._asked.discard(key)
            try:
                data = future.result()
            except Exception:                  # noqa: BLE001 -- a worker that died
                data = None
            found = _decode(data)
            if found is not None:
                _to_disk(key, data)
                landed += 1
            _remember(key, found)              # a failure is remembered as one
        if landed:
            loader().ready.emit()              # once a poll, not once a picture
        if not self._in_flight and not self._asked:
            self._timer.stop()
            self._close_pool()

    def pending(self) -> bool:
        return bool(self._in_flight) or bool(self._asked)

    def stop(self) -> None:
        self._close_pool()
        self._in_flight.clear()
        self._asked.clear()
        self._timer.stop()

    def _close_pool(self) -> None:
        """Let the workers go as soon as there is nothing for them to do.

        Left standing they were still there at finalisation, and the interpreter came
        apart with them: `bool_dealloc: deallocating True or False`, at garbage
        collection, after the run had already printed its numbers. The develop never sees
        this because its pool lives inside a `with` and is long gone before the app is.
        """
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

    def _pool_or_none(self):
        """The worker pool, or None if this machine will not have one."""
        if self._unavailable:
            return None
        if self._pool is not None:
            return self._pool
        try:
            import multiprocessing as mp

            from concurrent.futures import ProcessPoolExecutor

            try:
                mp.set_start_method("spawn", force=True)
            except RuntimeError:               # already set, which is what we want
                pass
            self._pool = ProcessPoolExecutor(
                max_workers=max(1, min(_WORKERS, os.cpu_count() or 2)))
        except Exception:                      # noqa: BLE001 -- no pool, no previews
            self._unavailable = True
            return None
        return self._pool


_READER: _Reader | None = None


def _reader() -> _Reader:
    """The reader, made on first use.

    Its timer has to belong to the thread that will run it, which is the window's, and
    that thread does not exist at the moment this module is imported.
    """
    global _READER
    if _READER is None:
        _READER = _Reader()
        # shut the reading down while the interpreter is still in one piece: left to
        # itself the pool is torn down while finalisation is already under way, which
        # has produced a refcount crash in the C extensions
        atexit.register(_READER.stop)
    return _READER
