from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPoint, Qt, Signal
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QAbstractItemView, QListView, QWidget

from ..core.enums import ScopeKind, SortMode
from ..core.options import PanelOptions
from ..core.protocols import Scope
from ..core.roles import NoteRole as R
from .empty_state import EmptyKind, EmptyStateOverlay
from .note_delegate import NoteDelegate

_MODEL_SIGNALS = ("rowsInserted", "rowsRemoved", "modelReset", "layoutChanged")

# (title, message, action text) for an empty list, by scope
_EMPTY_TEXT: dict[ScopeKind, tuple[str, str, str | None]] = {
    ScopeKind.TRASH: ("Trash is empty", "Deleted notes appear here.", None),
    ScopeKind.ARCHIVE: ("Nothing archived", "Archived notes appear here.", None),
    ScopeKind.PINNED: ("No pinned notes", "Pin a note to keep it at the top.", None),
}


class NoteListView(QListView):
    """List view with note-aware selection, context menu and empty-state overlay.

    Delete / rename / pin shortcuts live in `actions/shortcuts.py`, not here,
    so a host using only the view decides its own key bindings.
    """

    noteActivated = Signal(str)                 # double click or Enter
    selectionIdsChanged = Signal(list)          # list[str], in display order
    contextMenuRequested = Signal(list, QPoint) # ids (empty on blank area), global pos
    escapePressed = Signal()
    emptyActionRequested = Signal(object)       # EmptyKind

    def __init__(self, options: PanelOptions | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._options = options or PanelOptions()
        self._scope = Scope.all()
        self._loading = False
        self._error: str | None = None

        self._delegate = NoteDelegate(self._options, self)
        self.setItemDelegate(self._delegate)

        self._overlay = EmptyStateOverlay(self.viewport())
        self._overlay.actionClicked.connect(self.emptyActionRequested)

        self.setFrameShape(QListView.Shape.NoFrame)
        self.setUniformItemSizes(False)
        self.setWrapping(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setAutoScroll(True)

        self.doubleClicked.connect(self._on_double_clicked)
        self.apply_options(self._options)

    # ---- configuration ------------------------------------------------
    @property
    def delegate(self) -> NoteDelegate:
        return self._delegate

    def apply_options(self, options: PanelOptions) -> None:
        self._options = options
        self._delegate.set_options(options)
        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection if options.multi_select
            else QAbstractItemView.SelectionMode.SingleSelection
        )
        self.scheduleDelayedItemsLayout()
        self.viewport().update()

    def set_sort_mode(self, mode: SortMode) -> None:
        self._delegate.set_sort_mode(mode)
        self.viewport().update()

    def set_scope(self, scope: Scope) -> None:
        self._scope = scope
        self._update_overlay()

    def set_loading(self, loading: bool) -> None:
        self._loading = loading
        self._update_overlay()

    def set_error(self, message: str | None) -> None:
        self._error = message
        self._update_overlay()

    # ---- model wiring -------------------------------------------------
    def setModel(self, model) -> None:
        old = self.model()
        if old is not None:
            for name in _MODEL_SIGNALS:
                try:
                    getattr(old, name).disconnect(self._update_overlay)
                except (RuntimeError, TypeError):
                    pass
        super().setModel(model)
        if model is not None:
            for name in _MODEL_SIGNALS:
                getattr(model, name).connect(self._update_overlay)
            self.selectionModel().selectionChanged.connect(self._emit_selection)
        self._update_overlay()

    # ---- selection helpers --------------------------------------------
    def selected_ids(self) -> list[str]:
        sm = self.selectionModel()
        if sm is None:
            return []
        rows = sorted(sm.selectedIndexes(), key=lambda i: i.row())
        return [str(i.data(R.IdRole)) for i in rows]

    def current_id(self) -> str | None:
        idx = self.currentIndex()
        return str(idx.data(R.IdRole)) if idx.isValid() else None

    def _index_for_id(self, note_id: str) -> QModelIndex:
        model = self.model()
        if model is None:
            return QModelIndex()
        finder = getattr(model, "index_for_id", None)
        if finder is not None:
            return finder(note_id)
        hits = model.match(model.index(0, 0), R.IdRole, note_id, 1, Qt.MatchFlag.MatchExactly)
        return hits[0] if hits else QModelIndex()

    def select_ids(self, ids: list[str], scroll: bool = True) -> None:
        sm = self.selectionModel()
        if sm is None:
            return
        sm.clearSelection()
        first: QModelIndex | None = None
        for note_id in ids:
            idx = self._index_for_id(note_id)
            if idx.isValid():
                sm.select(idx, QItemSelectionModel.SelectionFlag.Select)
                if first is None:
                    first = idx
        if first is not None:
            sm.setCurrentIndex(first, QItemSelectionModel.SelectionFlag.NoUpdate)
            if scroll:
                self.scrollTo(first, QAbstractItemView.ScrollHint.EnsureVisible)

    def ensure_visible(self, note_id: str) -> None:
        idx = self._index_for_id(note_id)
        if idx.isValid():
            self.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)

    def _emit_selection(self, *_) -> None:
        self.selectionIdsChanged.emit(self.selected_ids())

    # ---- events -------------------------------------------------------
    def contextMenuEvent(self, event) -> None:
        idx = self.indexAt(event.pos())
        sm = self.selectionModel()
        if idx.isValid() and sm is not None and not sm.isSelected(idx):
            sm.select(idx, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            sm.setCurrentIndex(idx, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.contextMenuRequested.emit(self.selected_ids() if idx.isValid() else [], event.globalPos())
        event.accept()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            current = self.current_id()
            if current:
                self.noteActivated.emit(current)
                event.accept()
                return
        elif key == Qt.Key.Key_Escape:
            self.escapePressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            self.noteActivated.emit(str(index.data(R.IdRole)))

    # ---- empty-state overlay ------------------------------------------
    def _update_overlay(self, *_) -> None:
        model = self.model()
        if model is not None and model.rowCount() > 0:
            self._overlay.hide_state()
            return
        if self._loading:
            self._overlay.show_state(EmptyKind.LOADING)
        elif self._error is not None:
            self._overlay.show_state(EmptyKind.ERROR, message=self._error, action_text="Try again")
        elif getattr(model, "is_filtering", False):
            self._overlay.show_state(EmptyKind.NO_RESULTS)
        else:
            title, message, action = _EMPTY_TEXT.get(
                self._scope.kind, ("No notes yet", "Create a note to get started.", "New note"))
            self._overlay.show_state(EmptyKind.EMPTY, title=title, message=message, action_text=action)
