from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Sequence

from PySide6.QtCore import (
    QEvent, QObject, QPoint, QTemporaryDir, QTimer, Qt, QUrl, Signal,
)
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QWidget

from ..core.enums import ScopeKind, SortMode
from ..core.mime import decode_note_ids, has_note_ids
from ..core.note_item import NoteItem
from ..model.proxy_model import NoteFilters

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

_log = logging.getLogger(__name__)

TEXT_SUFFIXES = frozenset({".md", ".markdown", ".txt", ".text"})
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_Copy = Qt.DropAction.CopyAction


# ---- file export helpers ------------------------------------------------
def _safe_stem(title: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip(" .")[:80] or "Untitled"
    return f"{name}_" if name.upper() in _RESERVED else name


def _markdown(note: NoteItem) -> str:
    title, body = note.title.strip(), note.body.rstrip()
    if title and body:
        if body.lstrip().casefold().startswith(f"# {title}".casefold()):
            return body + "\n"
        return f"# {title}\n\n{body}\n"
    return f"{title or body}\n"


def _export_files(folder: Path, notes: Iterable[NoteItem]) -> list[Path]:
    used: dict[str, int] = {}
    out: list[Path] = []
    for note in notes:
        stem = _safe_stem(note.display_title)
        n = used.get(stem.casefold(), 0)
        used[stem.casefold()] = n + 1
        path = folder / (f"{stem}.md" if n == 0 else f"{stem} ({n + 1}).md")
        path.write_text(_markdown(note), encoding="utf-8")
        out.append(path)
    return out


def _local_files(mime) -> list[str]:
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []


class _DropLine(QWidget):
    """Thin insertion marker drawn over the list while reordering."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.palette().color(QPalette.ColorRole.Highlight))
        p.drawRoundedRect(self.rect(), 1.5, 1.5)


class DragDropController(QObject):
    """Drag-and-drop behaviour for a NoteSidePanel's list.

    * Reorder: drag notes inside the list while the sort is Manual. The new visible
      order goes to `provider.reorder(...)` (slot-refill semantics, so a filtered
      view only permutes its own slots). Without a provider, `reorderRequested` fires.
    * Import: local text/markdown files dropped on the list become notes (needs a
      provider). `filesDropped` always fires so you can handle other formats.
    * Export: dragging notes out to a file manager writes `.md` files into a temp
      folder and adds file URLs to the drag. Locked notes are never written.
    * Foreign notes: note ids dragged in from another list emit `notesDropped`.

    The panel's own MIME payload (see core.mime) is always present on drags, so
    hosts can accept drops in their sidebar with `NoteDropFilter`.
    """

    reorderRequested = Signal(list)     # new order of the visible ids (no provider)
    reorderRejected = Signal()          # a reorder drop while the sort isn't Manual
    filesDropped = Signal(list)         # local file paths
    filesImported = Signal(list)        # ids of notes created from files
    notesDropped = Signal(list)         # ids dragged in from another list

    def __init__(
        self, panel: "NoteSidePanel", *, reorder: bool = True, import_files: bool = True,
        builtin_import: bool = True, export_files: bool = True, accept_foreign_notes: bool = True,
        text_suffixes: Iterable[str] = TEXT_SUFFIXES, max_import_bytes: int = 2_000_000,
        max_import_files: int = 50, max_export_notes: int = 50,
    ) -> None:
        super().__init__(panel)
        self._panel = panel
        self._view = panel.view
        self._vp = self._view.viewport()
        self._reorder = reorder
        self._import = import_files
        self._builtin_import = builtin_import
        self._export = export_files
        self._foreign = accept_foreign_notes
        self._suffixes = frozenset(s.lower() for s in text_suffixes)
        self._max_bytes = max_import_bytes
        self._max_files = max_import_files
        self._max_export = max_export_notes
        self._slot_row = 0
        self._last_pos = QPoint()
        self._speed = 0
        self._counter = 0
        self._last_dir: Path | None = None
        self._tmp = QTemporaryDir()
        if not self._tmp.isValid():
            self._export = False

        self._line = _DropLine(self._vp)
        self._scroll = QTimer(self)
        self._scroll.setInterval(30)
        self._scroll.timeout.connect(self._autoscroll)

        self._view.setAcceptDrops(True)
        self._vp.setAcceptDrops(True)
        self._vp.installEventFilter(self)
        if self._export:
            panel.model.mime_hooks.append(self._on_mime)

    # ---- lifecycle ----------------------------------------------------
    def uninstall(self) -> None:
        self._vp.removeEventFilter(self)
        self._vp.setAcceptDrops(False)
        self._view.setAcceptDrops(False)
        hooks = self._panel.model.mime_hooks
        if self._on_mime in hooks:
            hooks.remove(self._on_mime)
        self._reset()
        self._cleanup_dir()
        self.deleteLater()

    def _cleanup_dir(self) -> None:
        if self._last_dir is not None:
            shutil.rmtree(self._last_dir, ignore_errors=True)
            self._last_dir = None

    # ---- drag out (export) --------------------------------------------
    def _on_mime(self, mime, ids: list[str]) -> None:
        notes = [n for n in self._panel.notes_for(ids) if not n.locked]
        if not notes or len(notes) > self._max_export:
            return
        try:
            self._cleanup_dir()
            self._counter += 1
            folder = Path(self._tmp.path()) / f"drag-{self._counter}"
            folder.mkdir(parents=True, exist_ok=True)
            self._last_dir = folder
            urls = [QUrl.fromLocalFile(str(p)) for p in _export_files(folder, notes)]
        except OSError:
            _log.exception("could not prepare files for drag-out")
            return
        if urls:
            mime.setUrls(urls)

    # ---- events -------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is not self._vp:
            return False
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            return self._drag_move(event)
        if kind == QEvent.Type.DragLeave:
            self._reset()
            return False
        if kind == QEvent.Type.Drop:
            return self._drop(event)
        return False

    def _is_own(self, event) -> bool:
        return event.source() in (self._view, self._vp)

    def _kind(self, event) -> str | None:
        mime = event.mimeData()
        if has_note_ids(mime):
            return "own" if self._is_own(event) else "foreign"
        if self._import and _local_files(mime):
            return "files"
        return None

    def _can_reorder(self) -> bool:
        return self._reorder and self._panel.proxy.sort_mode() is SortMode.MANUAL

    def _can_import(self) -> bool:
        if not self._builtin_import:
            return True
        return (self._panel.provider is not None
                and self._panel.scope.kind not in (ScopeKind.TRASH, ScopeKind.ARCHIVE))

    def _accept(self, event, ok: bool = True) -> None:
        if ok:
            event.setDropAction(_Copy)
            event.accept()
        else:
            event.ignore()

    def _drag_move(self, event) -> bool:
        kind = self._kind(event)
        if kind is None:
            self._reset()
            return False
        if kind == "own":
            self._accept(event)
            if self._can_reorder():
                pos = event.position().toPoint()
                self._last_pos = pos
                self._show_line(pos)
                self._autoscroll_from(pos)
            else:
                self._reset()
        elif kind == "foreign":
            self._accept(event, self._foreign)
        else:
            self._accept(event, self._can_import())
        return True

    def _drop(self, event) -> bool:
        kind = self._kind(event)
        if kind is None:
            return False
        mime = event.mimeData()
        if kind == "own":
            if not self._can_reorder():
                self._reset()
                self.reorderRejected.emit()
                self._accept(event)
                return True
            slot, _ = self._slot_for(event.position().toPoint())
            order = self._compute_order(decode_note_ids(mime), slot)
            self._reset()
            if order:
                self._apply_order(order)
            self._accept(event)
        elif kind == "foreign":
            self._reset()
            if self._foreign:
                self.notesDropped.emit(decode_note_ids(mime))
            self._accept(event, self._foreign)
        else:
            self._reset()
            paths = _local_files(mime)
            self._accept(event, self._can_import())
            self.filesDropped.emit(paths)
            if self._builtin_import and self._can_import():
                self._import_files(paths)
        return True

    # ---- reorder ------------------------------------------------------
    def _slot_for(self, pos: QPoint) -> tuple[int, int]:
        """(insertion row among the visible rows, y of the marker in viewport coordinates)."""
        proxy, view = self._panel.proxy, self._view
        n = proxy.rowCount()
        if n == 0:
            return 0, 0
        idx = view.indexAt(pos)
        if not idx.isValid():
            return n, view.visualRect(proxy.index(n - 1, 0)).bottom() + 1
        rect = view.visualRect(idx)
        below = pos.y() > rect.center().y()
        return idx.row() + (1 if below else 0), (rect.bottom() + 1 if below else rect.top())

    def _compute_order(self, ids: Sequence[str], slot_row: int) -> list[str] | None:
        visible = self._panel.visible_ids()
        wanted = set(ids)
        moving = [i for i in visible if i in wanted]
        if not moving:
            return None
        moving_set = set(moving)
        insert_at = sum(1 for i in visible[:slot_row] if i not in moving_set)
        rest = [i for i in visible if i not in moving_set]
        new = rest[:insert_at] + moving + rest[insert_at:]
        return None if new == visible else new

    def _apply_order(self, order: list[str]) -> None:
        panel = self._panel
        provider = panel.provider
        if provider is None:
            self.reorderRequested.emit(order)
            return
        try:
            provider.reorder(order)
        except Exception as exc:                        # noqa: BLE001 - provider code is foreign
            _log.exception("NoteProvider.reorder failed")
            panel.errorOccurred.emit(str(exc))
            return
        panel.reload()

    def _show_line(self, pos: QPoint) -> None:
        self._slot_row, y = self._slot_for(pos)
        y = max(1, min(int(y), self._vp.height() - 2))
        self._line.setGeometry(10, y - 1, max(0, self._vp.width() - 20), 3)
        self._line.show()
        self._line.raise_()

    def _autoscroll_from(self, pos: QPoint) -> None:
        edge, h = 32, self._vp.height()
        if pos.y() < edge:
            self._speed = -max(2, (edge - pos.y()) // 2)
        elif pos.y() > h - edge:
            self._speed = max(2, (pos.y() - (h - edge)) // 2)
        else:
            self._speed = 0
        if self._speed and not self._scroll.isActive():
            self._scroll.start()
        elif not self._speed:
            self._scroll.stop()

    def _autoscroll(self) -> None:
        bar = self._view.verticalScrollBar()
        bar.setValue(bar.value() + self._speed)
        self._show_line(self._last_pos)          # Qt sends no move events while the mouse is still

    def _reset(self) -> None:
        self._line.hide()
        self._scroll.stop()
        self._speed = 0

    # ---- import -------------------------------------------------------
    def _import_files(self, paths: list[str]) -> None:
        panel, provider = self._panel, self._panel.provider
        if provider is None:
            return
        created: list[str] = []
        for raw in paths[: self._max_files]:
            path = Path(raw)
            if path.suffix.lower() not in self._suffixes:
                continue
            try:
                if not path.is_file() or path.stat().st_size > self._max_bytes:
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                note = provider.create_note(panel.scope)
                note = provider.update_note(note.with_changes(title=path.stem, body=text)) or note
                created.append(note.id)
            except Exception as exc:                    # noqa: BLE001 - disk and provider errors
                _log.exception("could not import %s", path)
                panel.errorOccurred.emit(f"{path.name}: {exc}")
        if not created:
            return
        if panel.query():
            panel.set_query("")
        if panel.filters().active:
            panel.set_filters(NoteFilters())
        panel.reload()
        panel.select_ids(created)
        self.filesImported.emit(created)


class NoteDropFilter(QObject):
    """Let any widget accept notes dragged out of a NoteSidePanel (sidebar, tray, ...).

        tree_drop = NoteDropFilter(tree.viewport(), can_drop=lambda pos: tree.itemAt(pos) is not None)
        tree_drop.notesDropped.connect(lambda ids, pos: move(ids, tree.itemAt(pos)))

    For item views pass `view.viewport()`. The drop action is Copy; what the
    drop means (move, tag, ...) is up to the host.
    """

    notesDropped = Signal(list, QPoint)      # ids, position in the widget's coordinates

    def __init__(self, widget: QWidget, can_drop: Callable[[QPoint], bool] | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent or widget)
        self._can_drop = can_drop
        widget.setAcceptDrops(True)
        widget.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind not in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            return False
        mime = event.mimeData()
        if not has_note_ids(mime):
            return False
        pos = event.position().toPoint()
        ok = self._can_drop is None or self._can_drop(pos)
        if kind == QEvent.Type.Drop and ok:
            self.notesDropped.emit(decode_note_ids(mime), pos)
        if ok:
            event.setDropAction(_Copy)
            event.accept()
        else:
            event.ignore()
        return True


def install(panel: "NoteSidePanel", **options) -> DragDropController:
    existing = panel.findChild(DragDropController)
    return existing if existing is not None else DragDropController(panel, **options)
