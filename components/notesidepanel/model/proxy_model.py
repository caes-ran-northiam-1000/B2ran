from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt, Signal

from ..core.enums import DateMode, ScopeKind, SortMode
from ..core.note_item import NoteItem
from ..core.options import PanelOptions
from ..core.protocols import Scope
from ..core.roles import NoteRole as R
from ..utils.text import fold
from .grouping import section_for

_DISPLAY = int(Qt.ItemDataRole.DisplayRole)


@dataclass(frozen=True, slots=True)
class NoteFilters:
    """Extra filters set from the filter menu (all optional, combined with AND)."""

    tag: str | None = None
    pinned_only: bool = False
    locked_only: bool = False
    attachments_only: bool = False
    date_from: datetime | None = None    # compared against `modified`
    date_to: datetime | None = None

    @property
    def active(self) -> bool:
        return bool(
            self.tag or self.pinned_only or self.locked_only
            or self.attachments_only or self.date_from or self.date_to
        )


def _note_from(model, row: int) -> NoteItem | None:
    getter = getattr(model, "note_at", None)
    if getter is not None:
        return getter(row)
    value = model.index(row, 0).data(R.NoteRole)
    return value if isinstance(value, NoteItem) else None


class NoteFilterProxyModel(QSortFilterProxyModel):
    """Scope + search + filters + sorting (pinned first) + section labels.

    Sorting is always requested ascending from Qt; direction is applied
    inside `lessThan` so that pinned notes can stay on top in both directions.
    """

    visibleCountChanged = Signal(int)
    queryChanged = Signal(str)

    def __init__(self, options: PanelOptions | None = None, parent=None) -> None:
        super().__init__(parent)
        self._query = ""
        self._tokens: tuple[str, ...] = ()
        self._scope = Scope.all()
        self._filters = NoteFilters()
        self._fold_cache: dict[str, list] = {}     # id -> [note, title_key, tags_key, body_key|None]
        self._last_count = -1
        self._now = datetime.now().astimezone()
        self._apply(options or PanelOptions())
        self.setDynamicSortFilter(True)
        self.sort(0, Qt.SortOrder.AscendingOrder)
        for sig in (self.rowsInserted, self.rowsRemoved, self.modelReset, self.layoutChanged):
            sig.connect(self._emit_count)

    # ---- configuration ------------------------------------------------
    def _apply(self, o: PanelOptions) -> None:
        self._sort_mode = o.default_sort
        self._descending = o.sort_descending
        self._pinned_first = o.pinned_first
        self._group = o.group_by_date
        self._search_body = o.search_in_body
        self._date_mode = o.date_mode

    def apply_options(self, options: PanelOptions) -> None:
        self._apply(options)
        self._refresh()

    def _refresh(self) -> None:
        self._now = datetime.now().astimezone()
        self.invalidate()

    def refresh_clock(self) -> None:
        """Call at midnight (or on window activation) so Today/Yesterday stay right."""
        self._refresh()

    def setSourceModel(self, model) -> None:
        self._fold_cache.clear()
        super().setSourceModel(model)
        if model is not None:
            model.modelReset.connect(self._fold_cache.clear)
        self.sort(0, Qt.SortOrder.AscendingOrder)
        self._emit_count()

    # ---- state setters ------------------------------------------------
    def set_query(self, text: str) -> None:
        text = text.strip()
        if text == self._query:
            return
        self._query = text
        self._tokens = tuple(fold(t) for t in text.split() if t)
        self.invalidateFilter()
        self.queryChanged.emit(text)

    def set_scope(self, scope: Scope) -> None:
        if scope != self._scope:
            self._scope = scope
            self.invalidateFilter()

    def set_filters(self, filters: NoteFilters) -> None:
        if filters != self._filters:
            self._filters = filters
            self.invalidateFilter()

    def clear_filters(self) -> None:
        self.set_filters(NoteFilters())

    def set_sort(self, mode: SortMode, descending: bool | None = None) -> None:
        if descending is None:
            descending = mode is not SortMode.TITLE
        if mode is self._sort_mode and descending == self._descending:
            return
        self._sort_mode, self._descending = mode, descending
        self._refresh()

    def set_pinned_first(self, value: bool) -> None:
        if value != self._pinned_first:
            self._pinned_first = value
            self._refresh()

    def set_group_by_date(self, value: bool) -> None:
        if value != self._group:
            self._group = value
            self._refresh()

    def set_search_in_body(self, value: bool) -> None:
        if value != self._search_body:
            self._search_body = value
            self.invalidateFilter()

    # ---- state getters ------------------------------------------------
    def query(self) -> str:
        return self._query

    def scope(self) -> Scope:
        return self._scope

    def filters(self) -> NoteFilters:
        return self._filters

    def sort_mode(self) -> SortMode:
        return self._sort_mode

    def is_descending(self) -> bool:
        return self._descending

    @property
    def is_filtering(self) -> bool:
        return bool(self._tokens) or self._filters.active

    # ---- lookup helpers -----------------------------------------------
    def note_at(self, index: QModelIndex) -> NoteItem | None:
        if not index.isValid():
            return None
        src = self.mapToSource(index)
        return _note_from(self.sourceModel(), src.row()) if src.isValid() else None

    def index_for_id(self, note_id: str) -> QModelIndex:
        src = self.sourceModel()
        row = src.row_of(note_id) if hasattr(src, "row_of") else -1
        if row < 0:
            return QModelIndex()
        return self.mapFromSource(src.index(row, 0))

    # ---- filtering ----------------------------------------------------
    def _entry(self, note: NoteItem) -> list:
        entry = self._fold_cache.get(note.id)
        if entry is None or entry[0] is not note:
            if len(self._fold_cache) > 2 * max(self.sourceModel().rowCount(), 50):
                self._fold_cache.clear()
            entry = [note, fold(note.display_title), fold(" ".join(note.tags)), None]
            self._fold_cache[note.id] = entry
        return entry

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        note = _note_from(self.sourceModel(), source_row)
        if note is None:
            return False
        return (
            self._accepts_scope(note)
            and self._accepts_filters(note)
            and self._accepts_query(note)
        )

    def _accepts_scope(self, note: NoteItem) -> bool:
        scope = self._scope
        kind = scope.kind
        if kind is ScopeKind.TRASH:
            return note.trashed
        if note.trashed:
            return False
        if kind is ScopeKind.ARCHIVE:
            return note.archived
        if note.archived:
            return False
        if kind is ScopeKind.PINNED:
            return note.pinned
        if kind is ScopeKind.NOTEBOOK:
            return note.notebook_id == scope.value
        if kind is ScopeKind.TAG:
            wanted = (scope.value or "").casefold()
            return any(t.casefold() == wanted for t in note.tags)
        return True     # ALL, RECENT (the provider decides what "recent" means)

    def _accepts_filters(self, note: NoteItem) -> bool:
        f = self._filters
        if not f.active:
            return True
        if f.tag and f.tag.casefold() not in {t.casefold() for t in note.tags}:
            return False
        if f.pinned_only and not note.pinned:
            return False
        if f.locked_only and not note.locked:
            return False
        if f.attachments_only and not note.has_attachments:
            return False
        if f.date_from or f.date_to:
            ts = note.modified.timestamp()
            if f.date_from and ts < f.date_from.timestamp():
                return False
            if f.date_to and ts > f.date_to.timestamp():
                return False
        return True

    def _accepts_query(self, note: NoteItem) -> bool:
        if not self._tokens:
            return True
        entry = self._entry(note)
        for tok in self._tokens:
            if tok in entry[1] or tok in entry[2]:
                continue
            if self._search_body:
                if entry[3] is None:
                    entry[3] = fold(note.body)
                if tok in entry[3]:
                    continue
            return False
        return True

    # ---- sorting ------------------------------------------------------
    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        src = self.sourceModel()
        a, b = _note_from(src, left.row()), _note_from(src, right.row())
        if a is None or b is None:
            return False
        mode = self._sort_mode
        # In manual mode the stored order is the truth, so pinning is ignored.
        if self._pinned_first and mode is not SortMode.MANUAL and a.pinned != b.pinned:
            return a.pinned
        if mode is SortMode.MANUAL:
            return (a.sort_order, a.id) < (b.sort_order, b.id)
        if mode is SortMode.TITLE:
            ka, kb = (self._entry(a)[1], a.id), (self._entry(b)[1], b.id)
        elif mode is SortMode.CREATED:
            ka, kb = (a.created.timestamp(), a.id), (b.created.timestamp(), b.id)
        else:
            ka, kb = (a.modified.timestamp(), a.id), (b.modified.timestamp(), b.id)
        return ka > kb if self._descending else ka < kb

    # ---- roles --------------------------------------------------------
    def data(self, index: QModelIndex, role: int = _DISPLAY):
        if role == R.SectionRole:
            note = self.note_at(index)
            if note is None:
                return ""
            return section_for(
                note, self._sort_mode, self._date_mode,
                self._pinned_first, self._group, self._now,
            )
        if role == R.SearchTermRole:
            return self._query
        return super().data(index, role)

    def _emit_count(self, *_) -> None:
        n = self.rowCount()
        if n != self._last_count:
            self._last_count = n
            self.visibleCountChanged.emit(n)
