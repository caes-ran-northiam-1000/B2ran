from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap

from ..core.note_item import NoteItem
from ..theme.palette import surface
from ..view.note_delegate import THUMB_SIZE

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

Resolver = Callable[[NoteItem], "str | None"]


def _load_square(path: str, side: int) -> QImage | None:
    """Decode `path` downscaled, then centre-crop to side x side. Runs on a worker thread."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and min(size.width(), size.height()) > 0:
        scale = side / min(size.width(), size.height())
        if scale < 1.0:             # decode small instead of decoding huge and shrinking
            reader.setScaledSize(QSize(max(side, round(size.width() * scale)),
                                       max(side, round(size.height() * scale))))
    image = reader.read()
    if image.isNull():
        return None
    w, h = image.width(), image.height()
    s = min(w, h)
    image = image.copy((w - s) // 2, (h - s) // 2, s, s)
    if s != side:
        image = image.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image


class _Signals(QObject):
    loaded = Signal(str, int, object)       # path, side, QImage | None


class _Job(QRunnable):
    def __init__(self, path: str, side: int, signals: _Signals) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._path, self._side, self._signals = path, side, signals

    def run(self) -> None:
        try:
            image = _load_square(self._path, self._side)
        except Exception:                                  # noqa: BLE001 - corrupt files must not kill the pool
            image = None
        try:
            self._signals.loaded.emit(self._path, self._side, image)
        except RuntimeError:
            pass                                           # controller was deleted meanwhile


class ThumbnailController(QObject):
    """Async thumbnail loading and an LRU cache for the note delegate.

    The delegate calls `pixmap_for(note)` while painting. This returns a cached pixmap,
    or a neutral placeholder while a worker decodes the file (so the row doesn't
    reflow when the image arrives), or None for notes without a usable image.
    Cache keys are (path, pixel size); the cache doesn't watch files, so call
    `invalidate(path)` when an image changes on disk.
    """

    thumbnailReady = Signal(str)

    def __init__(self, panel: "NoteSidePanel", *, size: int = THUMB_SIZE, cache_size: int = 300,
                 threads: int = 2, resolver: Resolver | None = None, enable: bool = True) -> None:
        super().__init__(panel)
        self._panel = panel
        self._size = size
        self._max = max(10, cache_size)
        self._resolver: Resolver = resolver or (lambda note: note.thumbnail_path)
        self._cache: OrderedDict[tuple[str, int], QPixmap] = OrderedDict()
        self._pending: set[tuple[str, int]] = set()
        self._failed: set[tuple[str, int]] = set()
        self._placeholders: dict[tuple[int, int], QPixmap] = {}
        self._priority = 0

        self._signals = _Signals(self)
        self._signals.loaded.connect(self._on_loaded)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, threads))
        self._repaint = QTimer(self)
        self._repaint.setSingleShot(True)
        self._repaint.setInterval(40)
        self._repaint.timeout.connect(panel.view.viewport().update)

        panel.view.delegate.set_thumbnail_provider(self.pixmap_for)
        if enable and not panel.options.show_thumbnails:
            panel.set_options(panel.options.with_changes(show_thumbnails=True))

    # ---- API ----------------------------------------------------------
    def set_resolver(self, resolver: Resolver | None) -> None:
        """Choose which image a note shows (default: `note.thumbnail_path`)."""
        self._resolver = resolver or (lambda note: note.thumbnail_path)
        self.invalidate()

    def invalidate(self, path: str | None = None) -> None:
        if path is None:
            self._cache.clear()
            self._failed.clear()
        else:
            for store in (self._cache, self._failed):
                for key in [k for k in store if k[0] == path]:
                    if isinstance(store, dict):
                        del store[key]
                    else:
                        store.discard(key)
        self._panel.view.viewport().update()

    def pixmap_for(self, note: NoteItem) -> QPixmap | None:
        path = self._resolver(note)
        if not path:
            return None
        side = max(1, round(self._size * self._panel.devicePixelRatioF()))
        key = (path, side)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        if key in self._failed:
            return None
        if key not in self._pending:
            self._pending.add(key)
            self._priority += 1                 # newest request first: that's what is on screen
            self._pool.start(_Job(path, side, self._signals), self._priority)
        return self._placeholder(side)

    def uninstall(self) -> None:
        self._panel.view.delegate.set_thumbnail_provider(None)
        self._pool.clear()
        self._pool.waitForDone(1000)
        self._panel.view.viewport().update()
        self.deleteLater()

    # ---- internals ----------------------------------------------------
    def _placeholder(self, side: int) -> QPixmap:
        color = surface(self._panel.palette(), 0.10)
        key = (side, color.rgba())
        pm = self._placeholders.get(key)
        if pm is None:
            pm = QPixmap(side, side)
            pm.fill(color)
            self._placeholders[key] = pm
        return pm

    def _on_loaded(self, path: str, side: int, image) -> None:
        key = (path, side)
        self._pending.discard(key)
        if image is None or image.isNull():
            self._failed.add(key)
        else:
            self._cache[key] = QPixmap.fromImage(image)
            while len(self._cache) > self._max:
                self._cache.popitem(last=False)
        self.thumbnailReady.emit(path)
        self._repaint.start()


def install(panel: "NoteSidePanel", **options) -> ThumbnailController:
    existing = panel.findChild(ThumbnailController)
    return existing if existing is not None else ThumbnailController(panel, **options)
