from __future__ import annotations

from typing import Callable, Iterable, Sequence

from PySide6.QtCore import QAbstractListModel, QMimeData, QModelIndex, Qt, Signal

from ..core.mime import MIME_TYPE, encode_note_ids
from ..core.note_item import NoteItem
from ..core.roles import NoteRole as R
from .snippet import build_snippet

_DISPLAY = int(Qt.ItemDataRole.DisplayRole)
_EDIT = int(Qt.ItemDataRole.EditRole)
_TOOLTIP = int(Qt.ItemDataRole.ToolTipRole)


class NoteListModel(QAbstractListModel):
    """Flat list model over NoteItem. Ids must be unique.

    The model never talks to storage. Inline renames are applied
    optimistically and announced through `titleEdited`; the host persists
    them and may push the saved note back with `update_note()`.
    """

    titleEdited = Signal(str, str)      # note_id, new title
    countChanged = Signal(int)

    def __init__(self, notes: Iterable[NoteItem] = (), parent=None) -> None:
        super().__init__(parent)
        self._notes: list[NoteItem] = []
        self._rows: dict[str, int] = {}
        self._snippets: dict[str, str] = {}
        self.mime_hooks: list[Callable[[QMimeData, list[str]], None]] = []
        initial = list(notes)
        self._validate_unique_ids(initial)
        if initial:
            self._notes = initial
            self._reindex()

    # ---- lookup -------------------------------------------------------
    def note_at(self, row: int) -> NoteItem | None:
        return self._notes[row] if 0 <= row < len(self._notes) else None

    def note_by_id(self, note_id: str) -> NoteItem | None:
        row = self._rows.get(note_id)
        return self._notes[row] if row is not None else None

    def row_of(self, note_id: str) -> int:
        return self._rows.get(note_id, -1)

    def notes(self) -> list[NoteItem]:
        return list(self._notes)

    def ids(self) -> list[str]:
        return [n.id for n in self._notes]

    @staticmethod
    def _validate_unique_ids(notes: Iterable[NoteItem]) -> None:
        seen: set[str] = set()
        for note in notes:
            if not isinstance(note, NoteItem):
                raise TypeError("notes must contain only NoteItem instances")
            if not note.id:
                raise ValueError("note ids must be non-empty")
            if note.id in seen:
                raise ValueError(f"duplicate note id: {note.id!r}")
            seen.add(note.id)

    def _reindex(self) -> None:
        self._rows = {n.id: i for i, n in enumerate(self._notes)}

    # ---- mutation -----------------------------------------------------
    def set_notes(self, notes: Iterable[NoteItem]) -> None:
        incoming = list(notes)
        self._validate_unique_ids(incoming)
        self.beginResetModel()
        self._notes = incoming
        self._snippets.clear()
        self._reindex()
        self.endResetModel()
        self.countChanged.emit(len(self._notes))

    def add_note(self, note: NoteItem, row: int | None = None) -> None:
        if note.id in self._rows:
            self.update_note(note)
            return
        row = len(self._notes) if row is None else max(0, min(row, len(self._notes)))
        self.beginInsertRows(QModelIndex(), row, row)
        self._notes.insert(row, note)
        self._reindex()
        self.endInsertRows()
        self.countChanged.emit(len(self._notes))

    def update_note(self, note: NoteItem) -> None:
        row = self._rows.get(note.id)
        if row is None:
            self.add_note(note)
            return
        self._notes[row] = note
        self._snippets.pop(note.id, None)
        idx = self.index(row, 0)
        self.dataChanged.emit(idx, idx)

    def update_notes(self, notes: Iterable[NoteItem]) -> None:
        for note in notes:
            self.update_note(note)

    def remove_notes(self, note_ids: Sequence[str]) -> None:
        rows = sorted({self._rows[i] for i in note_ids if i in self._rows})
        if not rows:
            return
        runs: list[list[int]] = []
        for row in rows:
            if runs and row == runs[-1][1] + 1:
                runs[-1][1] = row
            else:
                runs.append([row, row])
        for first, last in reversed(runs):
            self.beginRemoveRows(QModelIndex(), first, last)
            for n in self._notes[first:last + 1]:
                self._snippets.pop(n.id, None)
            del self._notes[first:last + 1]
            self._reindex()
            self.endRemoveRows()
        self.countChanged.emit(len(self._notes))

    # ---- Qt model API -------------------------------------------------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._notes)

    def _snippet(self, note: NoteItem) -> str:
        cached = self._snippets.get(note.id)
        if cached is None:
            cached = build_snippet(note.body, note.title)
            self._snippets[note.id] = cached
        return cached

    def data(self, index: QModelIndex, role: int = _DISPLAY):
        if not index.isValid() or not 0 <= index.row() < len(self._notes):
            return None
        note = self._notes[index.row()]
        if role in (_DISPLAY, _EDIT, _TOOLTIP, R.TitleRole):
            return note.display_title
        if role == R.NoteRole:
            return note
        if role == R.IdRole:
            return note.id
        if role == R.SnippetRole:
            return self._snippet(note)
        if role == R.BodyRole:
            return note.body
        if role == R.CreatedRole:
            return note.created
        if role == R.ModifiedRole:
            return note.modified
        if role == R.PinnedRole:
            return note.pinned
        if role == R.LockedRole:
            return note.locked
        if role == R.AttachmentRole:
            return note.has_attachments
        if role == R.ChecklistRole:
            return (note.checklist_done, note.checklist_total)
        if role == R.SyncStateRole:
            return note.sync_state
        if role == R.TagsRole:
            return note.tags
        if role == R.ColorRole:
            return note.color
        if role == R.IconRole:
            return note.icon
        if role == R.ThumbnailRole:
            return note.thumbnail_path
        if role == R.SortOrderRole:
            return note.sort_order
        return None

    def setData(self, index: QModelIndex, value, role: int = _EDIT) -> bool:
        if (not index.isValid() or not 0 <= index.row() < len(self._notes)
                or role not in (_EDIT, R.TitleRole)):
            return False
        note = self._notes[index.row()]
        title = str(value).strip()
        if title == note.title or title == note.display_title:
            return False
        self._notes[index.row()] = note.with_changes(title=title)
        self._snippets.pop(note.id, None)
        self.dataChanged.emit(index, index)
        self.titleEdited.emit(note.id, title)
        return True

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return super().flags(index)
        return (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsEditable
        )

    # ---- drag support -------------------------------------------------
    def supportedDragActions(self):
        return Qt.DropAction.CopyAction | Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:
        return [MIME_TYPE, "text/plain"]

    def mimeData(self, indexes):
        ids: list[str] = []
        for idx in indexes:
            if idx.isValid():
                note_id = self._notes[idx.row()].id
                if note_id not in ids:
                    ids.append(note_id)
        mime = encode_note_ids(ids)
        for hook in tuple(self.mime_hooks):
            hook(mime, ids)
        return mime
